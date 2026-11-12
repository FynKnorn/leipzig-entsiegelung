"""Abbildungen zu Schritt 2: Luftbild neben Label, damit man sieht, was die Labels taugen."""

import numpy as np
import matplotlib.pyplot as plt
import rasterio
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch
from rasterio.windows import Window

from entsiegelung import geosn, labels, plots, probe

GROESSE = 512  # Ausschnitt in Pixeln: 512 × 20 cm ≈ 100 m


def bunte_ausschnitte(label_pfad, anzahl: int = 3) -> list[tuple[int, int]]:
    """Ausschnitte, in denen möglichst viele Klassen vorkommen, weit auseinander."""
    with rasterio.open(label_pfad) as src:
        grob = src.read(1, out_shape=(src.height // 8, src.width // 8))
    g = GROESSE // 8
    kandidaten = []
    for y in range(0, grob.shape[0] - g, g):
        for x in range(0, grob.shape[1] - g, g):
            anteile = np.bincount(grob[y:y + g, x:x + g].ravel(), minlength=len(labels.KLASSEN))
            anteile = anteile[1:] / anteile.sum()  # ohne „unklar“
            vielfalt = -(anteile[anteile > 0] * np.log(anteile[anteile > 0])).sum()
            kandidaten.append((vielfalt, x * 8, y * 8))
    gewaehlt = []
    for _, x, y in sorted(kandidaten, reverse=True):
        if all(abs(x - a) + abs(y - b) > 3000 for a, b in gewaehlt):
            gewaehlt.append((x, y))
        if len(gewaehlt) == anzahl:
            break
    return gewaehlt


def vorschau(kachel: str) -> None:
    label_pfad = labels.ZIEL / f"{kachel}.tif"
    if not label_pfad.exists():
        labels.kachel_schreiben(kachel)
    stellen = bunte_ausschnitte(label_pfad)
    plots.use_style()
    breite, rand, luecke = 11.0, 0.45, 0.3
    seite = (breite - 2 * rand - luecke) / 2
    kopf, fuss = 2.3, 1.2
    hoehe_fig = kopf + len(stellen) * (seite + luecke) + fuss
    fig = plt.figure(figsize=(breite, hoehe_fig))
    plots.title_block(
        fig, f"Schritt 2 · Schwache Labels, Kachel {kachel}",
        "Wo Karte und Luftbild übereinstimmen, gibt es ein Label, sonst bleibt es unklar",
        "Links das Luftbild in voller Schärfe (100 × 100 m), rechts die schwachen Labels: "
        "Gebäude und Straßen aus der Stadtgrundkarte, Grün aus dem Infrarot. Hellgrau bleibt, "
        "worüber die Karte nichts sagt; genau das soll das Modell später selbst erkennen.",
        x=rand / breite, width=95)
    farben = ListedColormap([plots.KLASSEN[k][0] for k in labels.KLASSEN])
    with rasterio.open(geosn.tif_im_zip(geosn.laden("dop", kachel))) as dop, \
            rasterio.open(label_pfad) as lab:
        for zeile, (x, y) in enumerate(stellen):
            fenster = Window(x, y, GROESSE, GROESSE)
            bilder = [(probe.rgb(dop.read(window=fenster)), {}),
                      (lab.read(1, window=fenster), {"cmap": farben, "vmin": -0.5,
                                                      "vmax": len(labels.KLASSEN) - 0.5,
                                                      "interpolation": "nearest"})]
            unten = fuss + (len(stellen) - 1 - zeile) * (seite + luecke)
            for spalte, (bild, opt) in enumerate(bilder):
                ax = fig.add_axes([(rand + spalte * (seite + luecke)) / breite, unten / hoehe_fig,
                                   seite / breite, seite / hoehe_fig])
                ax.imshow(bild, **opt)
                ax.set_xticks([]), ax.set_yticks([])
                for kante in ax.spines.values():
                    kante.set_color(plots.GRID)
    fig.legend(handles=[Patch(color=plots.KLASSEN[k][0], label=plots.KLASSEN[k][1])
                        for k in labels.KLASSEN[1:] + ["unklar"]],
               loc="lower left", bbox_to_anchor=(rand / breite, 0.3 / hoehe_fig), ncol=3,
               fontsize=8.5, handlelength=1.2, columnspacing=1.4)
    fig.text(rand / breite, 0.1 / hoehe_fig, plots.CREDIT_GEOSN + ". Stadtgrundkarte: Stadt "
             "Leipzig, dl-de/by-2-0", fontsize=7.5, color=plots.MUTED)
    print(plots.save(fig, f"labels_schwach_{kachel}"))
