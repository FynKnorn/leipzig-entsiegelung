"""Schritt 4: Fehlerbilder, also wo das U-Net an den Testpunkten danebenliegt und warum.

Je Fehler zwei Ausschnitte von 40 × 40 m um den Prüfpunkt: das Luftbild und die Karte des
Modells. Der Kreis in der Mitte ist der Punkt, den Fyn von Hand beantwortet hat.

    python -m entsiegelung.fehler [lauf]     # Abbildungen für einen Lauf (Standard: unet-1)
"""

import logging
import sys

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch
from rasterio.windows import Window

from entsiegelung import config, geosn, plots, probe, unet

logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)

HALB = 100  # Pixel je Seite um den Punkt: 2 × 100 × 20 cm = 40 m
NAMEN = {"gebaeude": "Gebäude", "versiegelt": "versiegelt", "teilversiegelt": "Schotter",
         "gruen": "Grün", "boden": "Boden", "baum": "Baum", "wasser": "Wasser", "grau": "grau"}
# Was die Wasser-Fehlerbilder je Lauf zeigen (in Lauf 2 kennt das Modell Äcker aus OSM als Boden)
WASSER_TITEL = {
    "unet-1": "Kahle Äcker und Waldboden hält das Modell für Wasser, weil es offenen Boden kaum kennt",
    "unet-2": "Äcker erkennt das Modell jetzt als Boden, Waldboden im Auwald hält es noch für Wasser",
}
FARBEN = ListedColormap([plots.KLASSEN[k][0] for k in config.KLASSEN])


def fehler(lauf: str) -> pd.DataFrame:
    """Testpunkte, an denen das Modell danebenliegt, in zwei Gruppen."""
    t = pd.read_csv(config.TABLES_DIR / f"{lauf}_punkte.csv", dtype={"kachel": str})
    t = t[(t["satz"] == "test") & t["hand"].isin(unet.KLASSEN)].copy()
    grob = t["hand"].isin(unet.VERSIEGELT) != t["modell"].isin(unet.VERSIEGELT)
    t["gruppe"] = np.select([grob, (t["modell"] == "wasser") & (t["hand"] != "wasser")],
                            ["versiegelt", "wasser"], "")
    return t[t["gruppe"] != ""].sort_values(["gruppe", "hand", "modell"])


def ausschnitte(p, lauf: str) -> tuple[np.ndarray, np.ndarray]:
    """Luftbild (RGB) und Modellkarte um einen Punkt."""
    fenster = Window(p.px - HALB, p.py - HALB, 2 * HALB, 2 * HALB)
    with rasterio.open(geosn.tif_im_zip(geosn.laden("dop", p.kachel))) as dop:
        bild = probe.rgb(dop.read(window=fenster, boundless=True))
    with rasterio.open(config.INTERIM_DIR / "vorhersage" / lauf / f"{p.kachel}.tif") as ds:
        karte = ds.read(1, window=fenster, boundless=True)
    return bild, karte


def abbildung(tab: pd.DataFrame, lauf: str, name: str, titel: str, erklaerung: str) -> None:
    """Je Fehler Luftbild und Modellkarte nebeneinander, vier Paare je Zeile."""
    je_zeile = 4
    zeilen = -(-len(tab) // je_zeile)
    breite, fuss, luecke, abstand = 14.0, 0.6, 0.06, 0.22
    spalten = je_zeile * 2
    bild_zoll = 0.94 * breite / (spalten + (spalten - 1) * luecke)  # Breite eines Ausschnitts
    raster_zoll = zeilen * bild_zoll * (1 + abstand) - abstand * bild_zoll + 0.25
    plots.use_style()
    kicker = f"Schritt 4 · Fehlerbilder des U-Nets ({lauf})"
    # Höhe des Kopfes erst ausmessen, damit die Ausschnitte ohne Lücken untereinander passen
    probe_fig = plt.figure(figsize=(breite, 10))
    kopf = (1 - plots.title_block(probe_fig, kicker, titel, erklaerung, x=0.03)) * 10
    plt.close(probe_fig)
    hoehe = kopf + raster_zoll + fuss
    fig = plt.figure(figsize=(breite, hoehe))
    unten = plots.title_block(fig, kicker, titel, erklaerung, x=0.03)
    raster = fig.add_gridspec(zeilen, spalten, left=0.03, right=0.97, top=unten - 0.25 / hoehe,
                              bottom=fuss / hoehe, wspace=luecke, hspace=abstand)
    for i, p in enumerate(tab.itertuples()):
        bild, karte = ausschnitte(p, lauf)
        z, s = divmod(i, je_zeile)
        for j, (inhalt, text) in enumerate([
                (bild, f"{p.id} · von Hand: {NAMEN[p.hand]}"),
                (karte, f"Modell: {NAMEN[p.modell]} · Regel: {NAMEN.get(p.regel, p.regel)}")]):
            ax = fig.add_subplot(raster[z, 2 * s + j])
            if inhalt.ndim == 3:
                ax.imshow(inhalt)
            else:
                ax.imshow(inhalt, cmap=FARBEN, vmin=-0.5, vmax=len(config.KLASSEN) - 0.5,
                          interpolation="nearest")
            ax.scatter([HALB], [HALB], s=70, facecolor="none", edgecolor="white", linewidth=2.6)
            ax.scatter([HALB], [HALB], s=70, facecolor="none", edgecolor=plots.INK, linewidth=1.1)
            ax.set_title(text, fontsize=7.5, color=plots.SECONDARY, loc="left", pad=3)
            ax.set_xticks([]), ax.set_yticks([])
            for rand in ax.spines.values():
                rand.set_visible(False)
    fig.legend(handles=[Patch(color=plots.KLASSEN[k][0], label=NAMEN[k]) for k in unet.KLASSEN],
               loc="lower left", bbox_to_anchor=(0.03, 0), ncol=len(unet.KLASSEN), fontsize=8.5,
               handlelength=1.2, columnspacing=1.6)
    fig.text(0.97, 0.005, plots.CREDIT_GEOSN, fontsize=6.5, color=plots.MUTED, ha="right")
    print(plots.save(fig, name))


def main(argv: list[str]) -> None:
    lauf = argv[0] if argv else "unet-2"
    tab = fehler(lauf)
    v, w = tab[tab["gruppe"] == "versiegelt"], tab[tab["gruppe"] == "wasser"]
    abbildung(v, lauf, f"fehler_versiegelt_{lauf}",
              "Die Verwechslungen häufen sich bei Schotter, in Kleingärten und in tiefen Schatten",
              f"Alle {len(v)} Testpunkte, an denen das Modell versiegelt und unversiegelt verwechselt. "
              "Je Testpunkt links das Luftbild (40 × 40 m, März 2025), rechts die Karte des "
              "Modells. Der Kreis ist der Punkt, den Fyn von Hand beantwortet hat.")
    abbildung(w, lauf, f"fehler_wasser_{lauf}",
              WASSER_TITEL.get(lauf, "Wo das Modell fälschlich Wasser sieht"),
              f"Weitere {len(w)} Testpunkte, an denen das Modell fälschlich Wasser sieht. Je "
              "Testpunkt links das Luftbild (40 × 40 m, März 2025), rechts die Karte des Modells. "
              "Der Kreis ist der Punkt, den Fyn von Hand beantwortet hat.")


if __name__ == "__main__":
    main(sys.argv[1:])
