"""Schritt 5b: Was bedeckt den Boden, je Ortsteil und in ganz Leipzig?

Grundlage sind die Vorhersagen aus Teil a (Kaggle, Modell aus Lauf 2) und die Höhe über dem
Boden. Zwei Korrekturen, bevor gezählt wird:

- Wasser gibt es nur, wo die Stadtgrundkarte oder OpenStreetMap ein Gewässer kennen (mit 1 m
  Spielraum). Woanders ist es meist dunkler Waldboden unter kahlen Bäumen, seltener Kunstrasen
  oder tiefer Schatten. Solche Pixel bekommen die häufigste andere Bodenklasse ihrer 10-m-Zelle
  (versiegelt, teilversiegelt, Grün, Boden oder Bäume), ohne jede andere Klasse offenen Boden.
- Baumkronen sind eine eigene Ebene über dem Boden: höher als 2,5 m und kein Gebäude (weder laut
  Modell noch laut Stadtgrundkarte, dort mit 1 m Rand). Im März sind die Laubbäume kahl, das
  Modell sieht also den Boden darunter, und der zählt bei der Versiegelung.

Ergebnis:
- results/tables/bedeckung_ortsteile.csv: Hektar je Klasse und Baumkronen für die 63 Ortsteile
  und ganz Leipzig, dazu wie viel Wasser umgedeutet wurde
- data/interim/leipzig/anteile_10m.tif: Anteil je Band in 10-m-Zellen (Prozent, 255 = nicht
  gerechnet), Bänder wie BAENDER; für Grünlücken und Hitzemodell

    python -m entsiegelung.bedeckung auspacken <zip>   # Ausgabe von Kaggle an ihren Platz legen
    python -m entsiegelung.bedeckung                   # auswerten, Abgleich, Karte (rund 8 min)
"""

import itertools
import sys
import time
import zipfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio import features
from rasterio.transform import array_bounds, from_origin

from entsiegelung import config, labels, osm, unet

LEIPZIG = config.INTERIM_DIR / "leipzig"
VORHERSAGE = LEIPZIG / "vorhersage"
HOEHE = LEIPZIG / "hoehe"
ANTEILE = LEIPZIG / "anteile_10m.tif"
TABELLE = config.TABLES_DIR / "bedeckung_ortsteile.csv"
ORTSTEILE = config.RAW_DIR / "ortsteile" / "ortsteile.json"

KLASSEN = config.KLASSEN[1:]               # gebaeude … wasser, im GeoTIFF die Nummern 1–7
NR = {k: i for i, k in enumerate(config.KLASSEN)}
KRONE_AB = 2.5                             # Meter über dem Boden
PIXEL_HA = 0.2 * 0.2 / 10_000              # Fläche eines 20-cm-Pixels in Hektar
ZELLE = 50                                 # 50 Pixel à 20 cm = 10 m
# Bänder im 10-m-Raster: die Klassen, Baumkronen und „grün oder beschattet“ (Rasen, Bäume oder Krone)
BAENDER = KLASSEN + ["baumkrone", "gruen_oder_schatten"]
BODENKLASSEN = ["versiegelt", "teilversiegelt", "gruen", "boden", "baum"]  # Ersatz für falsches Wasser


def ortsteile() -> gpd.GeoDataFrame:
    """Die 63 Ortsteile, Nummer 1–63 in der Reihenfolge der amtlichen Kennziffer."""
    ot = gpd.read_file(ORTSTEILE).to_crs(config.CRS).sort_values("OT").reset_index(drop=True)
    ot["nr"] = np.arange(1, len(ot) + 1)
    return ot[["nr", "OT", "Name", "geometry"]]


def bedeckung(kachel: str, ordner: Path = VORHERSAGE, hoehen: Path = HOEHE):
    """Klasse je Pixel (1–7) nach der Wasser-Korrektur, Baumkronen, wo Wasser umgedeutet wurde
    (alles 20 cm) und die Lage der Kachel."""
    with rasterio.open(ordner / f"{kachel}.tif") as ds:
        klasse, transform = ds.read(1), ds.transform
    box = array_bounds(*klasse.shape, transform)  # links, unten, rechts, oben
    form = klasse.shape

    links, unten, rechts, oben = box
    gewaesser = labels._flaechen([("gewaesser", None, 1.0)], *box)
    gewaesser += list(osm.wasser().cx[links:rechts, unten:oben].geometry.buffer(1.0))
    falsch = (klasse == NR["wasser"]) & ~labels._raster(gewaesser, transform, form)
    _umdeuten(klasse, falsch)

    with rasterio.open(hoehen / f"{kachel}.tif") as ds:
        hoch = ds.read(1) > round(KRONE_AB / unet.HOEHE_STUFE)
    krone = hoch.repeat(5, axis=0).repeat(5, axis=1)
    krone &= klasse != NR["gebaeude"]
    krone &= ~labels._raster(labels._flaechen([("gebaeude", None, 1.0)], *box), transform, form)
    return klasse, krone, falsch, transform


def _umdeuten(klasse: np.ndarray, falsch: np.ndarray) -> None:
    """Falsches Wasser bekommt die häufigste Bodenklasse seiner 10-m-Zelle, sonst offenen Boden."""
    n = klasse.shape[0] // ZELLE
    nrs = np.array([NR[k] for k in BODENKLASSEN], np.uint8)
    zahl = np.stack([(klasse == k).reshape(n, ZELLE, n, ZELLE).sum(axis=(1, 3), dtype=np.int32)
                     for k in nrs])
    wahl = np.where(zahl.max(axis=0) > 0, nrs[zahl.argmax(axis=0)], NR["boden"]).astype(np.uint8)
    klasse[falsch] = wahl.repeat(ZELLE, axis=0).repeat(ZELLE, axis=1)[falsch]


def _ortsteil_raster(ot: gpd.GeoDataFrame, transform, form) -> np.ndarray:
    """Nummer des Ortsteils je Pixel, 0 außerhalb von Leipzig."""
    links, unten, rechts, oben = array_bounds(*form, transform)
    teil = ot.cx[links:rechts, unten:oben]
    if teil.empty:
        return np.zeros(form, np.uint8)
    return features.rasterize(zip(teil.geometry, teil["nr"]), out_shape=form, transform=transform,
                              dtype=np.uint8)


def _anteile(klasse: np.ndarray, krone: np.ndarray) -> np.ndarray:
    """Anteil je Band (siehe BAENDER) in 10-m-Zellen, ganze Prozent."""
    n = klasse.shape[0] // ZELLE
    aus = np.empty((len(BAENDER), n, n), np.uint8)
    flaeche = ZELLE * ZELLE
    gruen = np.isin(klasse, [NR["gruen"], NR["baum"]]) | krone
    masken = itertools.chain((klasse == k for k in range(1, len(KLASSEN) + 1)), (krone, gruen))
    for i, maske in enumerate(masken):
        zahl = maske.reshape(n, ZELLE, n, ZELLE).sum(axis=(1, 3), dtype=np.int32)
        aus[i] = (zahl * 100 + flaeche // 2) // flaeche
    return aus


def kacheln_vorhanden(ordner: Path = VORHERSAGE) -> list:
    return sorted(p.stem for p in ordner.glob("*.tif"))


def auswerten(ordner: Path = VORHERSAGE, hoehen: Path = HOEHE) -> pd.DataFrame:
    """Alle gerechneten Kacheln: Hektar je Ortsteil und Klasse, dazu das 10-m-Raster."""
    kacheln = kacheln_vorhanden(ordner)
    ot = ortsteile()
    zaehler = np.zeros((len(ot) + 1, len(KLASSEN) + 1, 2), np.int64)  # Ortsteil × Klasse × Krone
    umgedeutet = np.zeros(len(ot) + 1, np.int64)

    # 10-m-Raster über alle Kacheln (Namen = untere linke Ecke in km, 2 km groß)
    xs, ys = [int(k[:3]) for k in kacheln], [int(k[3:]) for k in kacheln]
    west, nord = min(xs) * 1000, (max(ys) + 2) * 1000
    breite, hoehe = (max(xs) + 2 - min(xs)) * 100, (max(ys) + 2 - min(ys)) * 100
    mosaik = np.full((len(BAENDER), hoehe, breite), 255, np.uint8)

    start = time.time()
    for i, kachel in enumerate(kacheln, 1):
        klasse, krone, falsch, transform = bedeckung(kachel, ordner, hoehen)
        otr = _ortsteil_raster(ot, transform, klasse.shape)
        index = (otr.astype(np.uint16) * (len(KLASSEN) + 1) + klasse) * 2 + krone
        zaehler += np.bincount(index.ravel(), minlength=zaehler.size).reshape(zaehler.shape)
        umgedeutet += np.bincount(otr[falsch], minlength=len(umgedeutet))
        zeile, spalte = (nord - (int(kachel[3:]) + 2) * 1000) // 10, (int(kachel[:3]) * 1000 - west) // 10
        mosaik[:, zeile:zeile + 200, spalte:spalte + 200] = _anteile(klasse, krone)
        print(f"\r{i}/{len(kacheln)} Kacheln, {(time.time() - start) / i:.0f} s je Kachel", end="")
    print()

    profil = {"driver": "GTiff", "dtype": "uint8", "nodata": 255, "width": breite, "height": hoehe,
              "count": len(mosaik), "crs": config.CRS, "transform": from_origin(west, nord, 10, 10),
              "tiled": True, "blockxsize": 256, "blockysize": 256, "compress": "deflate"}
    ANTEILE.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(ANTEILE, "w", **profil) as aus:
        aus.write(mosaik)
        aus.descriptions = tuple(BAENDER)

    tab = pd.DataFrame({"OT": ["--"] + list(ot["OT"]), "Name": ["außerhalb"] + list(ot["Name"])})
    tab["flaeche_ha"] = [np.nan] + list(ot.geometry.area / 10_000)
    tab["gerechnet_ha"] = zaehler.sum(axis=(1, 2)) * PIXEL_HA
    for k in KLASSEN:
        tab[f"{k}_ha"] = zaehler[:, NR[k]].sum(axis=1) * PIXEL_HA
    tab["baumkrone_ha"] = zaehler[:, :, 1].sum(axis=1) * PIXEL_HA
    # was ein Satellit im Mai nicht sieht: Versiegeltes unter belaubten Kronen
    grau = [NR[k] for k in ("gebaeude", "versiegelt", "teilversiegelt")]
    tab["versiegelt_unter_krone_ha"] = zaehler[:, grau, 1].sum(axis=1) * PIXEL_HA
    tab["wasser_umgedeutet_ha"] = umgedeutet * PIXEL_HA
    tab = tab.iloc[1:].reset_index(drop=True)  # außerhalb von Leipzig zählt nicht
    summe = tab.drop(columns=["OT", "Name"]).sum().to_frame().T.assign(OT="00-99", Name="Leipzig")
    tab = pd.concat([tab, summe[tab.columns]], ignore_index=True)
    config.TABLES_DIR.mkdir(parents=True, exist_ok=True)
    tab.round(2).to_csv(TABELLE, index=False)
    return tab


def anteile(tab: pd.DataFrame) -> pd.DataFrame:
    """Anteile an der gerechneten Fläche in Prozent; „versiegelt“ wie in den Prüfungen von
    Schritt 3 und 4 mit Gebäuden und teilversiegelt."""
    a = tab[["OT", "Name"]].copy()
    a["abgedeckt"] = 100 * tab["gerechnet_ha"] / tab["flaeche_ha"]
    for k in KLASSEN + ["baumkrone"]:
        a[k] = 100 * tab[f"{k}_ha"] / tab["gerechnet_ha"]
    a["versiegelt_gesamt"] = a["gebaeude"] + a["versiegelt"] + a["teilversiegelt"]
    a["versiegelt_ohne_teil"] = a["gebaeude"] + a["versiegelt"]
    a["versiegelt_von_oben"] = a["versiegelt_gesamt"] - 100 * tab["versiegelt_unter_krone_ha"] / tab["gerechnet_ha"]
    return a


# Andere Zahlen zur Versiegelung von Leipzig, alle auf das ganze Stadtgebiet bezogen, außer DUH
QUELLEN = [
    ("Stadt Leipzig mit Wasserwerken", 26.2, "Luftbild 2017, ganzes Stadtgebiet, mit Gebäuden und "
     "teilversiegelt (77,99 km² von 297,8 km²)",
     "https://www.l-iz.de/politik/leipzig/2023/03/eine-klima-und-wasserfrage-viertel-leipziger-stadtgebiet-schon-versiegelt-522324"),
    ("CORRECTIV, Vergleich der Städte", 31.2, "Sentinel-2 (10 m), Mai 2024, betonierte und "
     "asphaltierte Fläche; belaubte Bäume verdecken Asphalt",
     "https://correctiv.org/aktuelles/2024/10/01/zwischen-asphalt-und-beton-versiegelung-deutscher-staedte-nimmt-zu"),
    ("Deutsche Umwelthilfe, Hitze-Check", 44.9, "nur Siedlungs- und Verkehrsfläche, nicht das ganze "
     "Stadtgebiet (2024 und 2025)",
     "https://www.duh.de/fileadmin/user_upload/download/Pressemitteilungen/Kommunal/Hitze-Check_2025/Methodik_Hitzecheck.pdf"),
    ("CORRECTIV, Versiegelungsmonitor", 49.2, "Satellit, Stadtfläche; Sensor, Jahr und Umgang mit "
     "Gebäuden nennt die Seite nicht", "https://correctiv.org/?p=196027"),
]


def abgleich(a: pd.DataFrame) -> pd.DataFrame:
    """Unsere Zahl für ganz Leipzig in drei Lesarten neben den anderen Quellen."""
    stadt = a[a["Name"] == "Leipzig"].iloc[0]
    eigene = [
        ("Dieses Projekt: alles Versiegelte", stadt["versiegelt_gesamt"],
         "Luftbild März 2025 (20 cm), Gebäude, versiegelt und teilversiegelt"),
        ("Dieses Projekt: ohne teilversiegelt", stadt["versiegelt_ohne_teil"],
         "ohne Schotter, Kies, Rasengitter, Gleisbett"),
        ("Dieses Projekt: wie von oben im Mai", stadt["versiegelt_von_oben"],
         "ohne Versiegeltes unter Baumkronen, die im Mai belaubt sind"),
    ]
    tab = pd.DataFrame([(n, w, e, "") for n, w, e in eigene] + QUELLEN,
                       columns=["quelle", "prozent", "was_zaehlt", "link"])
    tab.round(1).to_csv(config.TABLES_DIR / "abgleich_versiegelung.csv", index=False)
    return tab


def karte_zeichnen(a: pd.DataFrame) -> Path:
    """Versiegelter Anteil in 10-m-Zellen über ganz Leipzig, dazu die Kennzahlen."""
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap

    from entsiegelung import plots

    with rasterio.open(ANTEILE) as ds:
        b = ds.read()
        transform, form = ds.transform, (ds.height, ds.width)
    grau = b[:3].astype(np.int16).sum(axis=0).clip(0, 100).astype(float)
    ot = ortsteile()
    stadtgebiet = features.rasterize(ot.geometry, out_shape=form, transform=transform).astype(bool)
    grau[b[0] == 255] = np.nan
    grau = np.ma.masked_where(~stadtgebiet, grau)

    stadt = a[a["Name"] == "Leipzig"].iloc[0]
    teile = a[(a["Name"] != "Leipzig") & (a["abgedeckt"] > 99)]
    hoch, tief = teile.loc[teile["versiegelt_gesamt"].idxmax()], teile.loc[teile["versiegelt_gesamt"].idxmin()]
    pz = lambda x: plots.de(x)  # noqa: E731
    im = lambda name: ("im " if name.startswith("Zentrum") else "in ") + name  # noqa: E731

    plots.use_style()
    fig = plt.figure(figsize=(10, 12))
    unten = plots.title_block(
        fig, "Schritt 5 · Versiegelung aus dem Luftbild, ganz Leipzig",
        f"{pz(stadt['versiegelt_gesamt'])} % von Leipzig sind versiegelt, von {pz(tief['versiegelt_gesamt'])} % "
        f"{im(tief['Name'])} bis {pz(hoch['versiegelt_gesamt'])} % {im(hoch['Name'])}",
        "Jede Zelle ist 10 × 10 m groß. Je dunkler, desto mehr ist dort versiegelt: Gebäude, Asphalt, "
        "Pflaster, Schotter. Ausgewertet hat das Modell aus Schritt 4 das Luftbild vom März 2025 "
        "auf 20 cm genau. Dünne Linien: Grenzen der 63 Ortsteile.", width=70)
    n_haelfte = int((teile["versiegelt_gesamt"] > 50).sum())
    plots.tiles(fig, [
        (f"{pz(stadt['versiegelt_gesamt'])} %", "versiegelt, mit Gebäuden und Schotter"),
        (f"{pz(stadt['gebaeude'])} %", "davon Gebäude"),
        (f"{pz(stadt['baumkrone'])} %", "unter Baumkronen"),
        (f"{n_haelfte} von {len(teile)}", "Ortsteilen zu mehr als der Hälfte versiegelt"),
    ], x0=0.03, y=unten - 0.02, width=0.94, height=0.065)

    ax = fig.add_axes([0.03, 0.04, 0.94, unten - 0.13])
    farben = LinearSegmentedColormap.from_list("grau", ["#fdf6ef", "#f6c9a8", plots.ORANGE, "#7a2c0c"])
    farben.set_bad((0, 0, 0, 0))  # außerhalb der Stadt durchsichtig
    links, unten_m, rechts, oben_m = array_bounds(*form, transform)
    bild = ax.imshow(grau, cmap=farben, vmin=0, vmax=100, extent=(links, rechts, unten_m, oben_m),
                     interpolation="antialiased")
    fehlt = np.ma.masked_where(~(stadtgebiet & np.isnan(grau.filled(0))), np.ones(form))
    if fehlt.count():  # im Stadtgebiet, aber nicht gerechnet
        ax.imshow(fehlt, cmap=LinearSegmentedColormap.from_list("fehlt", [plots.GRID] * 2),
                  extent=(links, rechts, unten_m, oben_m))
    ot.boundary.plot(ax=ax, color=plots.MUTED, linewidth=0.35)
    ot.dissolve().boundary.plot(ax=ax, color=plots.SECONDARY, linewidth=0.9)
    x0, y0, x1, y1 = ot.total_bounds
    ax.set_xlim(x0 - 300, x1 + 300)
    ax.set_ylim(y0 - 300, y1 + 300)
    ax.set_axis_off()
    leiste = fig.add_axes([0.70, 0.065, 0.22, 0.012])
    fig.colorbar(bild, cax=leiste, orientation="horizontal", ticks=[0, 50, 100])
    leiste.set_xticklabels(["0 %", "50 %", "100 % versiegelt"], fontsize=8, color=plots.SECONDARY)
    leiste.tick_params(length=0)
    leiste.set_frame_on(False)
    fig.text(0.03, 0.012, plots.CREDIT_GEOSN + ". Ortsteile und Stadtgrundkarte: Stadt Leipzig, "
             "dl-de/by-2-0. Gewässer zusätzlich: © OpenStreetMap-Mitwirkende, ODbL",
             fontsize=6.5, color=plots.MUTED)
    return plots.save(fig, "leipzig_versiegelung")


def auspacken(zip_pfad: Path) -> None:
    """Die Ausgabe des Kaggle-Laufs (vorhersage/, hoehe/, punkte_modell.csv) an ihren Platz legen."""
    zahl = 0
    with zipfile.ZipFile(zip_pfad) as z:
        for name in z.namelist():
            teile = Path(name).parts
            if len(teile) >= 2 and teile[-2] in ("vorhersage", "hoehe") and name.endswith(".tif"):
                ziel = LEIPZIG / teile[-2] / teile[-1]
            elif teile and teile[-1] == "punkte_modell.csv":
                ziel = config.TABLES_DIR / "unet-2_leipzig_punkte.csv"
            else:
                continue
            ziel.parent.mkdir(parents=True, exist_ok=True)
            ziel.unlink(missing_ok=True)
            ziel.write_bytes(z.read(name))
            zahl += 1
    print(f"{zahl} Dateien ausgepackt, {len(kacheln_vorhanden())} Kacheln vorhergesagt, "
          f"{len(kacheln_vorhanden(HOEHE))} mit Höhe")


def main(argv: list[str]) -> None:
    befehl = argv[0] if argv else "auswerten"
    if befehl == "auspacken" and len(argv) == 2:
        auspacken(Path(argv[1]))
    elif befehl == "auswerten":
        a = anteile(auswerten())
        print(f"{a.iloc[-1]['abgedeckt']:.1f} % der Stadtfläche gerechnet, "
              f"Baumkronen {a.iloc[-1]['baumkrone']:.1f} %")
        print(abgleich(a)[["quelle", "prozent"]].round(1).to_string(index=False))
        print("Abbildung:", karte_zeichnen(a))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
