"""Schritt 1: Was steckt in einer Kachel? Luftbild, Infrarot und Höhe für 2 × 2 km Südvorstadt.

Eine erste Faustregel ganz ohne Training teilt den Boden schon grob ein:
    Gebäude laut Stadtgrundkarte                         → Gebäude
    Gewässer laut Stadtgrundkarte                        → Wasser
    sonst mehr als 2,5 m über dem Boden                  → Bäume und Sträucher
    sonst grün                                           → Rasen, Wiese, Beete
    alles andere                                         → grau am Boden (oder offener Boden)
„Grün“ heißt: Pflanzen werfen nahes Infrarot stark zurück, Rot kaum (NDVI über der Schwelle).
Die Schwelle wird nicht geraten, sondern an der Stadtgrundkarte geeicht: Sie trennt bekannte
Grünflächen und bekannte Straßen (jeweils ohne Bäume darüber) am besten. Bäume erkennt die Regel
an der Höhe, nicht an der Farbe: Die Luftbilder sind vom März, die Laubbäume also kahl.
Das ist die Messlatte, die das Modell in Schritt 4 schlagen muss.

    python -m entsiegelung.probe
"""

import logging

import numpy as np
import matplotlib.pyplot as plt
import rasterio
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch, Rectangle
from rasterio import features
from rasterio.enums import Resampling
from rasterio.windows import Window

from entsiegelung import config, dsgk, geosn, plots

logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)

HOCH_M = 2.5        # ab dieser Höhe über dem Boden: Gebäude oder Baum
FLACH_M = 1.0       # fürs Eichen der Schwelle nur Pixel, über denen nichts steht
ORDNUNG = ["gebaeude", "baum", "gruen", "grau", "wasser"]


def ndvi(rot: np.ndarray, nir: np.ndarray) -> np.ndarray:
    rot, nir = rot.astype("float32"), nir.astype("float32")
    return (nir - rot) / np.maximum(nir + rot, 1)


def faustregel(rot, nir, hoehe, gebaeude, wasser, schwelle: float) -> np.ndarray:
    """Klassennummer je Pixel (Reihenfolge wie ORDNUNG)."""
    klasse = np.full(rot.shape, ORDNUNG.index("grau"), "uint8")
    klasse[ndvi(rot, nir) > schwelle] = ORDNUNG.index("gruen")
    klasse[hoehe > HOCH_M] = ORDNUNG.index("baum")
    klasse[wasser] = ORDNUNG.index("wasser")
    klasse[gebaeude] = ORDNUNG.index("gebaeude")
    return klasse


def maske(ebene: str, transform, form) -> np.ndarray:
    """Flächen einer Ebene der Stadtgrundkarte als Pixelmaske."""
    links, oben = transform.c, transform.f
    unten, rechts = oben + transform.e * form[0], links + transform.a * form[1]
    flaechen = dsgk.ebene(ebene).cx[links:rechts, unten:oben].geometry
    if flaechen.empty:
        return np.zeros(form, bool)
    return features.rasterize(flaechen, out_shape=form, transform=transform).astype(bool)


def eichen(nd: np.ndarray, hoehe: np.ndarray, masken: dict) -> tuple[float, float, float]:
    """Grün-Schwelle, die bekannte Grünflächen und Straßen am besten trennt (beide Trefferquoten
    gleich gewichtet). Zurück: Schwelle, Treffer auf Grün, Treffer auf Straßen."""
    flach = hoehe < FLACH_M
    gruen = nd[masken["freizeit"] & flach]
    grau = nd[(masken["strasse"] | masken["verkehrsanlage"]) & flach]
    treffer = {s: ((gruen > s).mean(), (grau <= s).mean()) for s in np.arange(-0.3, 0.5, 0.01)}
    schwelle = max(treffer, key=lambda s: sum(treffer[s]))
    return round(float(schwelle), 2), *treffer[schwelle]


def laden(kachel: str, ausschnitt: tuple[int, int, int]):
    """Luftbild auf 1 m verkleinert, Höhe über Boden (1 m) und ein Ausschnitt in voller Schärfe."""
    with rasterio.open(geosn.tif_im_zip(geosn.laden("dop", kachel))) as dop:
        meter = dop.read(out_shape=(dop.count, dop.height // 5, dop.width // 5),
                         resampling=Resampling.average)
        x, y, groesse = ausschnitt  # Pixel des 1-m-Rasters, von oben links
        fenster = Window(x * 5, y * 5, groesse * 5, groesse * 5)
        scharf = dop.read(window=fenster)
        t_meter = dop.transform * dop.transform.scale(5, 5)
        t_scharf = dop.window_transform(fenster)
    with rasterio.open(geosn.tif_im_zip(geosn.laden("dom", kachel))) as dom, \
            rasterio.open(geosn.tif_im_zip(geosn.laden("dgm", kachel))) as dgm:
        hoehe = dom.read(1) - dgm.read(1)
    masken = {e: maske(e, t_meter, hoehe.shape)
              for e in ("gebaeude", "gewaesser", "freizeit", "strasse", "verkehrsanlage")}
    masken_scharf = {e: maske(e, t_scharf, scharf.shape[1:]) for e in ("gebaeude", "gewaesser")}
    return meter, hoehe, scharf, masken, masken_scharf


def rgb(bild: np.ndarray) -> np.ndarray:
    """Echtfarben mit leichter Streckung, damit das Bild nicht flau wirkt."""
    farben = bild[:3].transpose(1, 2, 0).astype("float32")
    unten, oben = np.percentile(farben, [1, 99])
    return np.clip((farben - unten) / (oben - unten), 0, 1)


def abbildung(kachel: str = config.PROBEKACHEL, ausschnitt=(1060, 700, 200)) -> None:
    meter, hoehe, scharf, masken, masken_scharf = laden(kachel, ausschnitt)
    nd = ndvi(meter[0], meter[3])
    schwelle, treffer_gruen, treffer_grau = eichen(nd, hoehe, masken)
    klasse = faustregel(meter[0], meter[3], hoehe, masken["gebaeude"], masken["gewaesser"], schwelle)
    x0, y0, g = ausschnitt
    hoehe_scharf = np.kron(hoehe[y0:y0 + g, x0:x0 + g], np.ones((5, 5)))
    klasse_scharf = faustregel(scharf[0], scharf[3], hoehe_scharf, masken_scharf["gebaeude"],
                               masken_scharf["gewaesser"], schwelle)
    anteil = {k: (klasse == i).mean() for i, k in enumerate(ORDNUNG)}
    grau_vom_boden = anteil["grau"] / (1 - anteil["gebaeude"])
    print(f"Schwelle {schwelle}, Treffer Grün {treffer_gruen:.3f}, Straßen {treffer_grau:.3f}")
    print({k: round(v, 3) for k, v in anteil.items()}, "grau vom Boden:", round(grau_vom_boden, 3))

    # Maße in Zoll: drei quadratische Bilder je Zeile, Kopf darüber, Legende darunter
    breite, rand, luecke, titelraum = 14.0, 0.45, 0.35, 0.42
    seite = (breite - 2 * rand - 2 * luecke) / 3
    kopf, fuss = 3.45, 1.0
    hoehe_fig = kopf + 2 * (seite + titelraum) + luecke + fuss
    plots.use_style()
    fig = plt.figure(figsize=(breite, hoehe_fig))
    unten = plots.title_block(
        fig, "Schritt 1 · Probekachel Südvorstadt, 2 × 2 km",
        f"Ohne Training trennen Infrarot und Höhe schon grob Grün von Grau: "
        f"{plots.de(grau_vom_boden * 100)} % des Bodens neben den Häusern sind grau",
        "Oben die drei Zutaten aus den offenen Daten Sachsens: das Luftbild vom 9. März 2025, das "
        "Infrarot (je grüner, desto mehr Pflanze) und die Höhe über dem Boden (Dächer, Baumkronen). "
        "Unten eine erste Faustregel daraus, mit den Gebäuden aus der Stadtgrundkarte; rechts ein "
        "Ausschnitt von 200 × 200 m (schwarzes Kästchen) in voller Schärfe, 20 cm je Pixel. "
        "Die Faustregel ist die Messlatte für das Modell in Schritt 4.", x=rand / breite)
    plots.tiles(fig, [(f"{plots.de(anteil['gebaeude'] * 100)} %", "Gebäude"),
                      (f"{plots.de(anteil['baum'] * 100)} %", "Bäume und Sträucher"),
                      (f"{plots.de(anteil['gruen'] * 100)} %", "Rasen, Wiese, Beete"),
                      (f"{plots.de(anteil['grau'] * 100)} %", "grau am Boden"),
                      (f"{plots.de(treffer_gruen * 100)} / {plots.de(treffer_grau * 100)} %",
                       "Regel trifft bekanntes Grün / Straßen")],
                x0=rand / breite, y=unten - 0.02, width=1 - 2 * rand / breite, height=0.055)
    farben = ListedColormap([plots.KLASSEN[k][0] for k in ORDNUNG])
    klassen_opt = {"cmap": farben, "vmin": -0.5, "vmax": 4.5, "interpolation": "nearest"}
    zeilen = [
        [("Luftbild", rgb(meter), {}),
         ("Infrarot: je grüner, desto mehr Pflanze", np.clip(nd, -0.3, 0.4),
          {"cmap": "Greens", "vmin": -0.3, "vmax": 0.4}),
         ("Höhe über dem Boden: je dunkler, desto höher", np.clip(hoehe, 0, 25),
          {"cmap": "Greys", "vmin": 0, "vmax": 25})],
        [("Faustregel für die ganze Kachel", klasse, klassen_opt),
         ("Ausschnitt in voller Schärfe", rgb(scharf), {}),
         ("Faustregel im Ausschnitt", klasse_scharf, klassen_opt)]]
    for zeile, inhalte in enumerate(zeilen):
        oben_zoll = fuss + (1 - zeile) * (seite + titelraum + luecke)
        for spalte, (titel, bild, opt) in enumerate(inhalte):
            ax = fig.add_axes([(rand + spalte * (seite + luecke)) / breite, oben_zoll / hoehe_fig,
                               seite / breite, seite / hoehe_fig])
            ax.imshow(bild, **opt)
            ax.set_title(titel, loc="left", fontsize=10.5, fontweight=600, pad=7)
            ax.set_xticks([]), ax.set_yticks([])
            for kante in ax.spines.values():
                kante.set_color(plots.GRID)
            if spalte == 0:
                ax.add_patch(Rectangle((x0, y0), g, g, fill=False, ec=plots.INK, lw=1.3))
    fig.legend(handles=[Patch(color=plots.KLASSEN[k][0], label=plots.KLASSEN[k][1]) for k in ORDNUNG],
               loc="lower left", bbox_to_anchor=(rand / breite, 0.38 / hoehe_fig), ncol=5,
               fontsize=9, handlelength=1.2, columnspacing=1.6)
    fig.text(rand / breite, 0.12 / hoehe_fig,
             plots.CREDIT_GEOSN + ". Gebäude, Gewässer, Grünflächen und Straßen: Stadtgrundkarte, "
             "Stadt Leipzig, dl-de/by-2-0", fontsize=7.5, color=plots.MUTED)
    print(plots.save(fig, "probe_suedvorstadt"))


if __name__ == "__main__":
    abbildung()
