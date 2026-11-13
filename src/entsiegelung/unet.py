"""Schritt 4: Ein U-Net lernt aus den schwachen Labels, was im Luftbild versiegelt ist.

Das Modell sieht je Pixel (20 cm) fünf Kanäle: Rot, Grün, Blau, nahes Infrarot und die Höhe über
dem Boden (Oberflächen- minus Geländemodell, 1 m, auf 5 × 5 Pixel verteilt wie bei den Labels).
Es lernt nur aus den schwachen Labels der 8 Trainingskacheln; „unklar“ zählt nicht. Die 100
Validierungspunkte von Hand zeigen während des Trainings, ob es vorangeht. Die 4 Testkacheln
und ihre 300 Punkte sieht das Modell erst ganz am Ende. Jeder Ausschnitt wird zufällig gedreht,
gespiegelt und heller oder dunkler gemacht, damit Schatten das Modell weniger verwirren.

Lauf 1 (40 Epochen) war an den Validierungspunkten nach etwa 8 Epochen am besten, deshalb
seit Lauf 2 nur noch 15.

Aufbau: U-Net mit ResNet-34 als Encoder, auf ImageNet vortrainiert (segmentation_models_pytorch).
Gerechnet wird auf Kaggle, weil der Laptop keine GPU hat. Das Notebook
notebooks/4.0-unet-kaggle.ipynb ruft nur die Funktionen hier auf; die Luftbilder holt es selbst
bei GeoSN, hochgeladen werden nur Code, Labels und Prüfpunkte.

    python -m entsiegelung.unet paket     # ZIP und Notebook für Kaggle auf den Desktop legen
"""

import random
import shutil
import sys
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio

from entsiegelung import config, geosn

try:
    import torch
except ImportError:  # auf dem Laptop gibt es kein PyTorch, dort wird nur das Paket gebaut
    torch = None

KANAELE = ["Rot", "Grün", "Blau", "Infrarot", "Höhe"]
HOEHE_STUFE = 0.1             # Höhe in 10-cm-Stufen als ganze Zahl, also bis 25,5 m
KLASSEN = config.KLASSEN[1:]  # was das Modell vorhersagt (ohne „unklar“)
IGNORIEREN = 255              # so steht „unklar“ im Training, zählt nicht
VERSIEGELT = {"gebaeude", "versiegelt", "teilversiegelt"}  # Hauptprüfung: versiegelt ja/nein
LABELS = config.INTERIM_DIR / "labels" / "schwach"
NOTEBOOK = config.ROOT / "notebooks" / "4.0-unet-kaggle.ipynb"
DESKTOP = Path("/mnt/c/Users/PC/Desktop/Projekte/Entsiegelung")


# --- Daten -----------------------------------------------------------------------------------

def stapel(kachel: str, aufraeumen: bool = False) -> np.ndarray:
    """Die fünf Kanäle einer Kachel als uint8-Feld (5, 10000, 10000), rund 500 MB."""
    with rasterio.open(geosn.tif_im_zip(geosn.laden("dop", kachel))) as dop:
        assert dop.dtypes[0] == "uint8" and dop.count == 4
        bild = np.empty((5, dop.height, dop.width), np.uint8)
        dop.read(out=bild[:4])
    bild[4] = hoehe(kachel).repeat(5, axis=0).repeat(5, axis=1)  # 1 m auf 5 × 5 Luftbild-Pixel
    if aufraeumen:  # auf Kaggle: ZIPs gleich wieder löschen, die Kachel liegt ja im Speicher
        for produkt in ("dop", "dom", "dgm"):
            geosn.laden(produkt, kachel).unlink()
    return bild


def hoehe(kachel: str) -> np.ndarray:
    """Höhe über dem Boden (Oberflächen- minus Geländemodell), 1 m, in 10-cm-Stufen bis 25,5 m."""
    with rasterio.open(geosn.tif_im_zip(geosn.laden("dom", kachel))) as dom, \
            rasterio.open(geosn.tif_im_zip(geosn.laden("dgm", kachel))) as dgm:
        h = dom.read(1) - dgm.read(1)
    return np.clip(np.round(h / HOEHE_STUFE), 0, 255).astype(np.uint8)


def label(kachel: str) -> np.ndarray:
    """Schwaches Label einer Kachel mit Klassen 0–6; „unklar“ (0) wird zu 255."""
    with rasterio.open(LABELS / f"{kachel}.tif") as ds:
        lab = ds.read(1)
    lab -= 1  # uint8: 0 - 1 läuft über auf 255 = IGNORIEREN
    return lab


def punkte_laden() -> pd.DataFrame:
    """Die 400 Prüfpunkte mit der Antwort von Hand (Spalte „hand“)."""
    pkt = pd.read_csv(config.ROOT / "references" / "punkte.csv", dtype={"kachel": str})
    antw = pd.read_csv(config.ROOT / "references" / "punkte_antworten.csv")[["id", "klasse"]]
    return pkt.merge(antw.rename(columns={"klasse": "hand"}), on="id", how="left")


class Ausschnitte:
    """Zufällige Ausschnitte aus den Trainingskacheln, zufällig gedreht und gespiegelt.

    Ein Ausschnitt muss zu mindestens 5 % ein Label haben, sonst lernt das Modell dort nichts.
    """

    def __init__(self, bilder: list, labels: list, anzahl: int, groesse: int = 512):
        self.bilder, self.labels, self.anzahl, self.groesse = bilder, labels, anzahl, groesse

    def __len__(self) -> int:
        return self.anzahl

    def __getitem__(self, i: int):
        g = self.groesse
        for _ in range(20):
            k = random.randrange(len(self.bilder))
            _, h, w = self.bilder[k].shape
            y, x = random.randrange(h - g + 1), random.randrange(w - g + 1)
            lab = self.labels[k][y:y + g, x:x + g]
            if (lab != IGNORIEREN).mean() >= 0.05:
                break
        bild = self.bilder[k][:, y:y + g, x:x + g]
        dreh = random.randrange(4)
        bild, lab = np.rot90(bild, dreh, axes=(1, 2)), np.rot90(lab, dreh)
        if random.random() < 0.5:
            bild, lab = bild[:, :, ::-1], lab[:, ::-1]
        return torch.from_numpy(bild.copy()), torch.from_numpy(lab.copy())


def normwerte(bilder: list) -> tuple[list, list]:
    """Mittelwert und Streuung je Kanal aus jedem 25. Pixel der Trainingskacheln."""
    probe = np.concatenate([b[:, ::25, ::25].reshape(len(KANAELE), -1) for b in bilder], axis=1)
    return probe.mean(axis=1).tolist(), probe.std(axis=1).tolist()


def klassengewichte(labels: list) -> np.ndarray:
    """Seltene Klassen zählen mehr: Gewicht = 1 / Wurzel(Anteil), im Mittel 1, höchstens 10."""
    zahl = sum(np.bincount(lab[::5, ::5].ravel(), minlength=256)[:len(KLASSEN)] for lab in labels)
    anteil = zahl / zahl.sum()
    gewicht = np.where(anteil > 0, 1 / np.sqrt(np.maximum(anteil, 1e-9)), 0)
    gewicht = gewicht / gewicht[anteil > 0].mean()
    for k, a, w in zip(KLASSEN, anteil, gewicht):
        print(f"  {k:15s} {a:6.1%} der Label-Pixel, Gewicht {w:.2f}")
    return np.minimum(gewicht, 10)


# --- Modell ----------------------------------------------------------------------------------

def modell(gewichte: str | None = "imagenet"):
    """U-Net mit ResNet-34; die erste Schicht bekommt 5 statt 3 Eingänge."""
    import segmentation_models_pytorch as smp
    return smp.Unet("resnet34", encoder_weights=gewichte, in_channels=len(KANAELE),
                    classes=len(KLASSEN))


def laden(pfad: Path, geraet: str | None = None):
    """Gespeichertes Modell (modell.pt) wieder zusammensetzen, dazu seine Normwerte."""
    geraet = geraet or ("cuda" if torch.cuda.is_available() else "cpu")
    stand = torch.load(pfad, map_location=geraet)
    netz = modell(gewichte=None)
    netz.load_state_dict({k: v.float() if v.is_floating_point() else v
                          for k, v in stand["zustand"].items()})
    return netz.to(geraet).eval(), (stand["mittel"], stand["streuung"])


def _normierer(norm: tuple, geraet: str):
    mittel = torch.tensor(norm[0], device=geraet).view(1, -1, 1, 1)
    streuung = torch.tensor(norm[1], device=geraet).view(1, -1, 1, 1)
    return lambda x: (x.to(geraet, non_blocking=True).float() - mittel) / streuung


def _um_punkte(bilder: dict, pkt: pd.DataFrame, groesse: int = 512):
    """Je Punkt ein Ausschnitt drumherum und wo der Punkt darin liegt."""
    stuecke, lage = [], []
    for p in pkt.itertuples():
        b = bilder[p.kachel]
        y0 = min(max(p.py - groesse // 2, 0), b.shape[1] - groesse)
        x0 = min(max(p.px - groesse // 2, 0), b.shape[2] - groesse)
        stuecke.append(b[:, y0:y0 + groesse, x0:x0 + groesse])
        lage.append((p.py - y0, p.px - x0))
    return np.stack(stuecke), lage


def _klassen_an(netz, stuecke: np.ndarray, lage: list, norm, geraet: str, batch: int = 8) -> list:
    netz.eval()
    aus = []
    with torch.no_grad(), torch.autocast(geraet, dtype=torch.float16, enabled=geraet == "cuda"):
        for i in range(0, len(stuecke), batch):
            k = netz(norm(torch.from_numpy(stuecke[i:i + batch]))).argmax(1).cpu().numpy()
            aus += [KLASSEN[k[j, y, x]] for j, (y, x) in enumerate(lage[i:i + batch])]
    return aus


def trefferquoten(hand: pd.Series, vorhersage: pd.Series) -> dict:
    """Wie oft stimmt die Vorhersage mit der Antwort von Hand? Punkte mit „weiß nicht“ fallen raus."""
    ok = hand.isin(KLASSEN)
    h, v = hand[ok], vorhersage[ok]
    hv, vv = h.isin(VERSIEGELT), v.isin(VERSIEGELT)
    return {"n": int(ok.sum()), "grob": float((hv == vv).mean()), "fein": float((h == v).mean()),
            "findet_versiegelt": float((hv & vv).sum() / hv.sum()),
            "anteil_hand": float(hv.mean()), "anteil_modell": float(vv.mean())}


def _helligkeit(bild, geraet: str):
    """Zufällig heller oder dunkler: ganzes Bild 0,7- bis 1,3-fach, je Kanal ±5 %, Höhe bleibt."""
    x = bild.to(geraet, non_blocking=True).float()
    faktor = (torch.empty(len(x), 1, 1, 1, device=geraet).uniform_(0.7, 1.3)
              * torch.empty(len(x), 4, 1, 1, device=geraet).uniform_(0.95, 1.05))
    x[:, :4] = (x[:, :4] * faktor).clamp(0, 255)
    return x


def trainieren(bilder: dict, labels: dict, punkte: pd.DataFrame, epochen: int = 15,
               je_epoche: int = 2000, batch: int = 16, groesse: int = 512, lr: float = 1e-3,
               arbeiter: int = 4, gewichte: str | None = "imagenet"):
    """Training auf den Trainingskacheln; nach jeder Epoche Blick auf die Validierungspunkte."""
    geraet = "cuda" if torch.cuda.is_available() else "cpu"
    namen = list(labels)
    norm_werte = normwerte([bilder[k] for k in namen])
    print("Klassen in den schwachen Labels:")
    gewicht = torch.tensor(klassengewichte([labels[k] for k in namen]), dtype=torch.float32)
    netz = modell(gewichte).to(geraet)
    norm = _normierer(norm_werte, geraet)

    val = punkte[(punkte["satz"] == "validierung") & punkte["kachel"].isin(namen)]
    val_stuecke, val_lage = _um_punkte(bilder, val)

    lader = torch.utils.data.DataLoader(
        Ausschnitte([bilder[k] for k in namen], [labels[k] for k in namen], je_epoche, groesse),
        batch_size=batch, num_workers=arbeiter, drop_last=True, pin_memory=geraet == "cuda",
        persistent_workers=arbeiter > 0)
    opt = torch.optim.AdamW(netz.parameters(), lr=lr, weight_decay=1e-4)
    plan = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=lr, total_steps=epochen * len(lader),
                                               pct_start=0.05)
    verlust_fn = torch.nn.CrossEntropyLoss(weight=gewicht.to(geraet), ignore_index=IGNORIEREN)
    skalierer = torch.amp.GradScaler(enabled=geraet == "cuda")

    verlauf = []
    for epoche in range(1, epochen + 1):
        netz.train()
        start, summe = time.time(), 0.0
        for bild, lab in lader:
            with torch.autocast(geraet, dtype=torch.float16, enabled=geraet == "cuda"):
                verlust = verlust_fn(netz(norm(_helligkeit(bild, geraet))),
                                     lab.to(geraet, non_blocking=True).long())
            opt.zero_grad(set_to_none=True)
            skalierer.scale(verlust).backward()
            skalierer.step(opt)
            skalierer.update()
            plan.step()
            summe += verlust.item()
        vorh = _klassen_an(netz, val_stuecke, val_lage, norm, geraet)
        q = trefferquoten(val["hand"].reset_index(drop=True), pd.Series(vorh))
        verlauf.append({"epoche": epoche, "verlust": summe / len(lader), "val_grob": q["grob"],
                        "val_fein": q["fein"], "sekunden": time.time() - start})
        print(f"Epoche {epoche:2d}/{epochen}: Verlust {summe / len(lader):.3f}, "
              f"Validierung {q['grob']:.0%} versiegelt ja/nein, {q['fein']:.0%} Klasse "
              f"({q['n']} Punkte), {time.time() - start:.0f} s", flush=True)
    return netz, pd.DataFrame(verlauf), norm_werte


# --- Vorhersage ------------------------------------------------------------------------------

def _fenster_starts(n: int, fenster: int, rand: int) -> list:
    """Startpunkte überlappender Fenster; vom Fenster zählt nur die Mitte ohne Rand."""
    return list(range(0, n - fenster, fenster - 2 * rand)) + [n - fenster]


def _mitte(start: int, n: int, fenster: int, rand: int) -> tuple[int, int]:
    """Welcher Teil eines Fensters gilt: am Kachelrand bis zum Rand, sonst ohne Saum."""
    return (rand if start > 0 else 0), fenster - (rand if start + fenster < n else 0)


def karte(netz, bild: np.ndarray, norm_werte: tuple, fenster: int = 1024, rand: int = 128,
          batch: int = 4) -> np.ndarray:
    """Klasse je Pixel für eine ganze Kachel (0–6), Fenster für Fenster."""
    geraet = next(netz.parameters()).device.type
    norm = _normierer(norm_werte, geraet)
    _, h, w = bild.shape
    orte = [(y, x) for y in _fenster_starts(h, fenster, rand) for x in _fenster_starts(w, fenster, rand)]
    aus = np.zeros((h, w), np.uint8)
    netz.eval()
    with torch.no_grad(), torch.autocast(geraet, dtype=torch.float16, enabled=geraet == "cuda"):
        for i in range(0, len(orte), batch):
            teil = orte[i:i + batch]
            eingabe = np.stack([bild[:, y:y + fenster, x:x + fenster] for y, x in teil])
            klassen = netz(norm(torch.from_numpy(eingabe))).argmax(1).to(torch.uint8).cpu().numpy()
            for (y, x), k in zip(teil, klassen):
                y0, y1 = _mitte(y, h, fenster, rand)
                x0, x1 = _mitte(x, w, fenster, rand)
                aus[y + y0:y + y1, x + x0:x + x1] = k[y0:y1, x0:x1]
    return aus


def profil(kachel: str, aufloesung: float = 0.2) -> dict:
    """GeoTIFF-Profil einer 2-km-Kachel aus ihrem Namen (untere linke Ecke in km), wie die Labels."""
    from rasterio.transform import from_origin
    n = round(2000 / aufloesung)
    ecke = from_origin(int(kachel[:3]) * 1000, (int(kachel[3:]) + 2) * 1000, aufloesung, aufloesung)
    return {"driver": "GTiff", "dtype": "uint8", "nodata": None, "width": n, "height": n,
            "count": 1, "crs": config.CRS, "transform": ecke, "tiled": True,
            "blockxsize": 512, "blockysize": 512, "compress": "deflate"}


def karte_schreiben(kachel: str, klassen: np.ndarray, ziel: Path) -> Path:
    """Als GeoTIFF im Raster der Labels, Klassennummern wie dort (1–7, 0 bleibt frei)."""
    ziel.mkdir(parents=True, exist_ok=True)
    pfad = ziel / f"{kachel}.tif"
    with rasterio.open(pfad, "w", **profil(kachel)) as aus:
        aus.write(klassen + 1, 1)
    return pfad


def hoehe_schreiben(kachel: str, hoehe_1m: np.ndarray, ziel: Path) -> Path:
    """Höhe über dem Boden, 1 m, in 10-cm-Stufen (für die Baumkronen)."""
    ziel.mkdir(parents=True, exist_ok=True)
    pfad = ziel / f"{kachel}.tif"
    with rasterio.open(pfad, "w", **profil(kachel, 1.0)) as aus:
        aus.write(hoehe_1m, 1)
    return pfad


def an_punkten(ordner: Path, punkte: pd.DataFrame) -> pd.DataFrame:
    """Klasse der Vorhersage an jedem Prüfpunkt, dazu Antwort von Hand und Faustregel."""
    teile = []
    for kachel, g in punkte.groupby("kachel"):
        with rasterio.open(ordner / f"{kachel}.tif") as ds:
            k = ds.read(1)[g["py"].values, g["px"].values]
        teile.append(g.assign(modell=np.array(config.KLASSEN)[k]))
    tab = pd.concat(teile).sort_values("id")
    regel = config.TABLES_DIR / "messlatte_punkte.csv"
    if regel.exists():
        tab = tab.merge(pd.read_csv(regel)[["id", "regel"]], on="id", how="left")
    return tab


def vergleich(tab: pd.DataFrame) -> None:
    """Modell gegen Faustregel an den Testpunkten, wie in Schritt 3 gemessen."""
    t = tab[tab["satz"] == "test"].reset_index(drop=True)
    m = trefferquoten(t["hand"], t["modell"])
    print(f"Testpunkte: {m['n']}")
    print(f"  Modell:     {m['grob']:.0%} richtig (versiegelt ja/nein), {m['fein']:.0%} richtige "
          f"Klasse, findet {m['findet_versiegelt']:.0%} des Versiegelten, schätzt "
          f"{m['anteil_modell']:.0%} versiegelt (von Hand {m['anteil_hand']:.0%})")
    if "regel" in t:
        # die Faustregel kennt nur „grau“ für alles Versiegelte außer Gebäuden
        regel = t["regel"].replace({"grau": "versiegelt"})
        r = trefferquoten(t["hand"], regel)
        print(f"  Faustregel: {r['grob']:.0%} richtig, findet {r['findet_versiegelt']:.0%} des "
              f"Versiegelten, schätzt {r['anteil_modell']:.0%} versiegelt")


def speichern(netz, norm_werte: tuple, verlauf: pd.DataFrame, ziel: Path) -> None:
    """Gewichte (halbe Genauigkeit, rund 50 MB), Normwerte und Trainingsverlauf."""
    ziel.mkdir(parents=True, exist_ok=True)
    zustand = {k: v.half() if v.is_floating_point() else v for k, v in netz.state_dict().items()}
    torch.save({"zustand": zustand, "mittel": norm_werte[0], "streuung": norm_werte[1],
                "kanaele": KANAELE, "klassen": KLASSEN, "encoder": "resnet34"}, ziel / "modell.pt")
    verlauf.to_csv(ziel / "verlauf.csv", index=False)


# --- Kaggle ----------------------------------------------------------------------------------

def kaggle_einrichten(quelle: Path) -> None:
    """Auf Kaggle: Labels und Kachelliste aus dem Paket dorthin legen, wo der Code sie sucht."""
    labels = quelle / "data" / "interim" / "labels" / "schwach"
    if labels.exists() and not LABELS.exists():  # nur im Paket für das Training dabei
        LABELS.parent.mkdir(parents=True, exist_ok=True)
        LABELS.symlink_to(labels)
    geosn.ZIEL.mkdir(parents=True, exist_ok=True)
    shutil.copy(quelle / "data" / "raw" / "geosn" / "kacheln_leipzig.json", geosn.ZIEL)


def paket(name: str = "kaggle-entsiegelung.zip", notebook: Path = NOTEBOOK, mit: list = (),
          ziel: Path = DESKTOP) -> Path:
    """ZIP für Kaggle (Code, Prüfpunkte, Kachelliste und was in „mit“ steht) plus Notebook."""
    dateien = sorted((config.ROOT / "src" / "entsiegelung").glob("*.py"))
    dateien += [config.ROOT / "references" / n for n in ("punkte.csv", "punkte_antworten.csv")]
    dateien += [config.TABLES_DIR / "messlatte_punkte.csv", geosn.ZIEL / "kacheln_leipzig.json"]
    dateien += list(mit)
    ziel.mkdir(parents=True, exist_ok=True)
    zip_pfad = ziel / name
    with zipfile.ZipFile(zip_pfad, "w", zipfile.ZIP_DEFLATED) as z:
        for d in dateien:
            z.write(d, d.relative_to(config.ROOT).as_posix())
    shutil.copy(notebook, ziel)
    print(f"{len(dateien)} Dateien, {zip_pfad.stat().st_size / 1e6:.0f} MB: {zip_pfad}")
    print(f"Notebook: {ziel / notebook.name}")
    return zip_pfad


def main(argv: list[str]) -> None:
    befehl = argv[0] if argv else "paket"
    if befehl == "paket":  # Training: dazu die Labels der 12 Kacheln
        paket(mit=[LABELS / f"{k}.tif" for k in {**config.TRAINING, **config.TEST}])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
