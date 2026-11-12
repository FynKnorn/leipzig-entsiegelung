"""Ausmal-Seite: Ausschnitte (je 100 × 100 m) von Hand korrigieren.

Für später: Geprüft wird an den Zufallspunkten (punkte.py). Diese Seite dient dazu, gezielt
Stellen nachzubessern, an denen das Modell danebenliegt. Die Auslosung unten war der erste Plan.

Die Ausschnitte kommen aus den Kacheln in config.TRAINING und config.TEST:
    Test       5 je Testkachel, zufällig in der Stadt verteilt; so ist die spätere Prüfung ehrlich
               (sie sieht die Stadt, wie sie ist, nicht nur die schwierigen Stellen)
    Training   2 bis 3 je Trainingskachel, zufällig, aber mit Häusern drin (mindestens 5 % Gebäude),
               weil es um die bebaute Stadt geht
Die Liste steht in references/ausschnitte.csv, die fertigen Handlabels in references/handlabels/
(kleine PNG-Dateien, eine Klassennummer je Pixel). Beides ist eigene Arbeit und deshalb im Repo.

Die Seite zum Ausmalen startet ein kleiner Server in WSL; Chrome unter Windows erreicht ihn über
http://localhost:8765. Vorbelegt ist jeder Ausschnitt mit den schwachen Labels.

    python -m entsiegelung.ausmalen auswahl    # Ausschnitte auslosen (einmal, fester Zufall)
    python -m entsiegelung.ausmalen            # Server starten, dann Chrome öffnen
"""

import io
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import shapely
from PIL import Image
from pyproj import Transformer
from rasterio.windows import Window

from entsiegelung import config, geosn, labels, plots

GROESSE = 512                      # Pixel je Seite, 512 × 20 cm ≈ 100 m
LISTE = config.ROOT / "references" / "ausschnitte.csv"
HAND = config.ROOT / "references" / "handlabels"
SEITE = Path(__file__).with_name("ausmalen.html")
PORT = 8765
JE_TESTKACHEL = 5
JE_TRAININGSKACHEL = {"3165688": 3, "3165690": 3, "3105688": 3, "3125688": 3}  # sonst 2


def stadtgrenze():
    ot = gpd.read_file(config.RAW_DIR / "ortsteile" / "ortsteile.json")
    return shapely.union_all(ot.geometry.values)


def auswahl(seed: int = 2026) -> pd.DataFrame:
    """Ausschnitte auslosen: Mitte in der Stadt, ohne Überlappung."""
    zufall = np.random.default_rng(seed)
    grenze = stadtgrenze()
    zeilen = []
    for satz, kacheln in (("test", config.TEST), ("training", config.TRAINING)):
        for kachel in kacheln:
            anzahl = JE_TESTKACHEL if satz == "test" else JE_TRAININGSKACHEL.get(kachel, 2)
            with rasterio.open(labels.ZIEL / f"{kachel}.tif") as lab:
                gewaehlt = []
                while len(gewaehlt) < anzahl:
                    x, y = (int(v) for v in zufall.integers(0, lab.width - GROESSE, 2))
                    mitte = lab.transform * (x + GROESSE / 2, y + GROESSE / 2)
                    if not grenze.contains(shapely.Point(mitte)):
                        continue
                    if any(abs(x - a) < GROESSE and abs(y - b) < GROESSE for a, b in gewaehlt):
                        continue
                    if satz == "training":
                        stueck = lab.read(1, window=Window(x, y, GROESSE, GROESSE))
                        if (stueck == labels.NR["gebaeude"]).mean() < 0.05:
                            continue
                    gewaehlt.append((x, y))
                    links, oben = lab.transform * (x, y)
                    zeilen.append({"satz": satz, "kachel": kachel, "x": x, "y": y,
                                   "links": round(links, 1), "oben": round(oben, 1)})
    df = pd.DataFrame(zeilen)
    df.insert(0, "id", [f"{s[:2]}{n:02d}" for s, n in  # te01 … te20, tr01 … tr20
                        zip(df["satz"], df.groupby("satz").cumcount() + 1)])
    LISTE.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(LISTE, index=False)
    print(df.groupby(["satz", "kachel"]).size().to_string())
    return df


# ---------- Server ----------

def _fenster(zeile) -> Window:
    return Window(int(zeile["x"]), int(zeile["y"]), GROESSE, GROESSE)


def bild_png(zeile, art: str) -> bytes:
    """Luftbild (Echtfarben) oder Infrarot (Pflanzen rot) als PNG, Kontrast je Ausschnitt."""
    with rasterio.open(geosn.tif_im_zip(geosn.laden("dop", zeile["kachel"]))) as dop:
        kanaele = [1, 2, 3] if art == "rgb" else [4, 1, 2]
        bild = dop.read(kanaele, window=_fenster(zeile)).transpose(1, 2, 0).astype("float32")
    unten, oben = np.percentile(bild, [1, 99.5])
    bild = (np.clip((bild - unten) / max(oben - unten, 1), 0, 1) * 255).astype("uint8")
    puffer = io.BytesIO()
    Image.fromarray(bild).save(puffer, "PNG")
    return puffer.getvalue()


def label_roh(zeile, schwach: bool = False) -> tuple[bytes, bool]:
    """Klassennummern als rohe Bytes (512 × 512): Handlabel, falls schon gemalt, sonst schwach."""
    pfad = HAND / f"{zeile['id']}.png"
    if pfad.exists() and not schwach:
        return np.asarray(Image.open(pfad), "uint8").tobytes(), True
    with rasterio.open(labels.ZIEL / f"{zeile['kachel']}.tif") as lab:
        return lab.read(1, window=_fenster(zeile)).tobytes(), False


def label_speichern(zeile, roh: bytes) -> None:
    werte = np.frombuffer(roh, "uint8").reshape(GROESSE, GROESSE)
    if werte.max() >= len(labels.KLASSEN):
        raise ValueError("unbekannte Klasse")
    bild = Image.fromarray(werte, "P")
    palette = []
    for k in labels.KLASSEN:
        farbe = plots.KLASSEN[k][0].lstrip("#")
        palette += [int(farbe[i:i + 2], 16) for i in (0, 2, 4)]
    bild.putpalette(palette)
    HAND.mkdir(parents=True, exist_ok=True)
    bild.save(HAND / f"{zeile['id']}.png", optimize=True)


def _klassen_fuer_seite() -> list[dict]:
    tasten = {"gebaeude": "1", "versiegelt": "2", "teilversiegelt": "3", "gruen": "4",
              "boden": "5", "baum": "6", "wasser": "7", "unklar": "0"}
    return [{"nr": labels.NR[k], "name": plots.KLASSEN[k][1], "farbe": plots.KLASSEN[k][0],
             "taste": tasten[k]} for k in labels.KLASSEN[1:] + ["unklar"]]


class Handler(BaseHTTPRequestHandler):
    liste: pd.DataFrame = None

    def _senden(self, inhalt: bytes, typ: str, status: int = 200, kopf: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(inhalt)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (kopf or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(inhalt)

    def _zeile(self, teil: str):
        treffer = self.liste[self.liste["id"] == teil]
        return None if treffer.empty else treffer.iloc[0]

    def do_GET(self):
        teile = self.path.split("?")[0].strip("/").split("/")
        if teile == [""]:
            return self._senden(SEITE.read_bytes(), "text/html; charset=utf-8")
        if teile == ["liste"]:
            mitte = self.liste[["links", "oben"]].to_numpy() + [GROESSE * 0.1, -GROESSE * 0.1]
            lon, lat = Transformer.from_crs(config.CRS, "EPSG:4326", always_xy=True).transform(
                mitte[:, 0], mitte[:, 1])  # Mitte des Ausschnitts für den Google-Maps-Knopf
            eintraege = [{**{k: (v.item() if hasattr(v, "item") else v) for k, v in r.items()},
                          "fertig": (HAND / f"{r['id']}.png").exists(),
                          "lat": round(float(la), 6), "lon": round(float(lo), 6)}
                         for r, la, lo in zip(self.liste.to_dict("records"), lat, lon)]
            info = {"ausschnitte": eintraege, "klassen": _klassen_fuer_seite(),
                    "groesse": GROESSE, "orte": {**config.TRAINING, **config.TEST}}
            return self._senden(json.dumps(info).encode(), "application/json")
        if len(teile) == 2 and (zeile := self._zeile(teile[1])) is not None:
            if teile[0] in ("rgb", "cir"):
                return self._senden(bild_png(zeile, teile[0]), "image/png")
            if teile[0] == "label":
                roh, hand = label_roh(zeile, schwach="schwach=1" in self.path)
                return self._senden(roh, "application/octet-stream", kopf={"X-Hand": str(hand)})
        self._senden(b"nicht gefunden", "text/plain", 404)

    def do_POST(self):
        teile = self.path.strip("/").split("/")
        if len(teile) == 2 and teile[0] == "label" and (zeile := self._zeile(teile[1])) is not None:
            roh = self.rfile.read(int(self.headers["Content-Length"]))
            if len(roh) == GROESSE * GROESSE:
                label_speichern(zeile, roh)
                return self._senden(b"ok", "text/plain")
        self._senden(b"fehler", "text/plain", 400)

    def log_message(self, *args):  # keine Zeile je Anfrage im Terminal
        pass


def starten() -> None:
    Handler.liste = pd.read_csv(LISTE, dtype={"kachel": str})
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    fertig = sum((HAND / f"{i}.png").exists() for i in Handler.liste["id"])
    print(f"Ausmal-Seite läuft: http://localhost:{PORT}  ({fertig} von {len(Handler.liste)} fertig)")
    print("Beenden mit Strg+C")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    if sys.argv[1:] == ["auswahl"]:
        auswahl()
    elif not sys.argv[1:]:
        starten()
    else:
        sys.exit(__doc__)
