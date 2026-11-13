"""Schritt 4: U-Net gegen Faustregel an denselben Testpunkten.

Beide werden an den 282 Testpunkten gemessen, die Fyn von Hand beantwortet hat (ohne „weiß
nicht“). Weil beide dieselben Punkte sehen, zählt der gepaarte Vergleich: An wie vielen Punkten
liegt nur das Modell richtig, an wie vielen nur die Regel? Ob der Unterschied mehr als Zufall
ist, sagt der exakte McNemar-Test (Vorzeichentest auf genau diese Punkte).

    python -m entsiegelung.vergleich [lauf]    # Zahlen und Abbildung (Standard: unet-2)
"""

import logging
import sys
from math import comb

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from entsiegelung import config, plots, unet

logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)

ZEILEN = [("gebaeude", "Gebäude"), ("versiegelt", "Asphalt, Pflaster"),
          ("teilversiegelt", "Schotter, Gleisbett"), ("gruen", "Rasen, Wiese"),
          ("baum", "Baum"), ("boden", "offener Boden"), ("wasser", "Wasser")]


def tabelle(lauf: str) -> pd.DataFrame:
    """Testpunkte mit Antwort von Hand und je einer Spalte „richtig?“ für Modell und Regel."""
    t = pd.read_csv(config.TABLES_DIR / f"{lauf}_punkte.csv", dtype={"kachel": str})
    t = t[(t["satz"] == "test") & t["hand"].isin(unet.KLASSEN)].copy()
    t["v_hand"] = t["hand"].isin(unet.VERSIEGELT)
    t["v_modell"] = t["modell"].isin(unet.VERSIEGELT)
    t["v_regel"] = t["regel"].isin({"gebaeude", "grau"})
    t["ok_modell"], t["ok_regel"] = t["v_modell"] == t["v_hand"], t["v_regel"] == t["v_hand"]
    return t


def mcnemar(nur_a: int, nur_b: int) -> float:
    """Exakter zweiseitiger Test: Wie wahrscheinlich ist so ein Ungleichgewicht durch Zufall?"""
    n = nur_a + nur_b
    return min(1.0, 2 * sum(comb(n, k) for k in range(min(nur_a, nur_b) + 1)) / 2 ** n)


def kennzahlen(t: pd.DataFrame) -> dict:
    nur_m, nur_r = int((t.ok_modell & ~t.ok_regel).sum()), int((~t.ok_modell & t.ok_regel).sum())
    asphalt = t[t["hand"] == "versiegelt"]
    return {"n": len(t), "modell": t.ok_modell.mean(), "regel": t.ok_regel.mean(),
            "asphalt_m": asphalt.ok_modell.mean(), "asphalt_r": asphalt.ok_regel.mean(),
            "findet_m": t[t.v_hand].v_modell.mean(), "findet_r": t[t.v_hand].v_regel.mean(),
            "nur_modell": nur_m, "nur_regel": nur_r, "p": mcnemar(nur_m, nur_r)}


def abbildung(t: pd.DataFrame, lauf: str) -> None:
    k = kennzahlen(t)
    pz = lambda x: plots.de(x * 100)  # noqa: E731
    breite, hoehe = 14.0, 8.4
    plots.use_style()
    fig = plt.figure(figsize=(breite, hoehe))
    unten = plots.title_block(
        fig, f"Schritt 4 · U-Net gegen Faustregel an {k['n']} Prüfpunkten",
        f"Das U-Net erkennt {pz(k['asphalt_m'])} statt {pz(k['asphalt_r'])} % der Asphalt- und "
        f"Pflasterstellen, bei Schotter und Gleisbett liegt es aber öfter daneben",
        "Beide sagen an denselben Testpunkten, ob dort versiegelt ist; verglichen wird mit Fyns "
        "Antwort von Hand. Links die Trefferquote je Antwort von Hand: je weiter rechts, desto "
        "öfter richtig. Rechts der versiegelte Anteil je Testkachel: der Strich ist der Wert von "
        "Hand, die Punkte die Schätzungen.", x=0.03)
    plots.tiles(fig, [
        (f"{pz(k['modell'])} statt {pz(k['regel'])} %", "richtig: versiegelt oder nicht"),
        (f"{pz(k['asphalt_m'])} statt {pz(k['asphalt_r'])} %", "der Asphalt- und Pflasterstellen erkannt"),
        (f"{pz(k['findet_m'])} statt {pz(k['findet_r'])} %", "des Versiegelten insgesamt gefunden"),
        (f"{k['nur_modell']} zu {k['nur_regel']}",
         f"Punkte, an denen nur einer richtig liegt (p = {plots.de(k['p'], 2)})"),
    ], x0=0.03, y=unten - 0.035, width=0.94, height=0.085)

    oben = unten - 0.17
    links = fig.add_axes([0.17, 0.09, 0.40, oben - 0.13])
    zeilen = [(c, n) for c, n in ZEILEN if (t["hand"] == c).any()]
    for i, (klasse, name) in enumerate(zeilen):
        g = t[t["hand"] == klasse]
        m, r = g.ok_modell.mean() * 100, g.ok_regel.mean() * 100
        links.plot([r, m], [i, i], color=plots.GRID, linewidth=5, solid_capstyle="round", zorder=1)
        links.scatter([r], [i], s=90, color=plots.MUTED, zorder=2)
        links.scatter([m], [i], s=90, color=plots.BLUE, zorder=3)
        if round(m) == round(r):  # gleich gut: ein Punkt, eine Beschriftung
            links.text(m + 4, i, f"beide {m:.0f} %", color=plots.SECONDARY, va="center", fontsize=9)
        else:
            weit_links = m < r
            links.text(m + (-4 if weit_links else 4), i, f"{m:.0f} %", color=plots.BLUE,
                       fontweight=600, va="center", ha="right" if weit_links else "left", fontsize=9)
            links.text(r + (4 if weit_links else -4), i, f"{r:.0f} %", color=plots.MUTED,
                       va="center", ha="left" if weit_links else "right", fontsize=9)
        links.text(-3, i, f"{name}", ha="right", va="center", fontsize=9.5,
                   fontweight=600 if klasse in unet.VERSIEGELT else 400, transform=links.transData)
        links.text(-3, i + 0.32, f"{len(g)} Punkte", ha="right", va="center", fontsize=7.5,
                   color=plots.MUTED)
    links.set_xlim(0, 115)
    links.set_ylim(len(zeilen) - 0.4, -0.8)
    links.set_yticks([])
    links.set_xticks([0, 25, 50, 75, 100], ["0 %", "25 %", "50 %", "75 %", "100 %"], fontsize=8.5,
                     color=plots.SECONDARY)
    links.axhline(2.5, color=plots.AXIS, linewidth=0.8)
    links.text(0, -0.45, "versiegelt laut Hand", fontsize=8, color=plots.SECONDARY)
    links.text(0, 2.75, "unversiegelt laut Hand", fontsize=8, color=plots.SECONDARY, va="top")
    links.set_title("Wie oft richtig, je Antwort von Hand", loc="left", fontsize=11,
                    fontweight=600, pad=8)

    rechts = fig.add_axes([0.70, 0.09, 0.27, oben - 0.13])
    kacheln = list(config.TEST)
    for i, kachel in enumerate(kacheln):
        g = t[t["kachel"] == kachel]
        h, r, m = (g.v_hand.mean() * 100, g.v_regel.mean() * 100, g.v_modell.mean() * 100)
        rechts.plot([min(h, r, m), max(h, r, m)], [i, i], color=plots.GRID, linewidth=1.2, zorder=1)
        rechts.scatter([r], [i], s=80, color=plots.MUTED, zorder=2)
        rechts.scatter([m], [i], s=80, color=plots.BLUE, zorder=3)
        rechts.plot([h, h], [i - 0.25, i + 0.25], color=plots.INK, linewidth=2.2, zorder=4)
        rechts.text(-2, i, config.TEST[kachel].split(",")[0].split(":")[0], ha="right",
                    va="center", fontsize=9.5)
        rechts.text(-2, i + 0.3, f"{len(g)} Punkte", ha="right", va="center", fontsize=7.5,
                    color=plots.MUTED)
    rechts.set_xlim(0, 80)
    rechts.set_ylim(len(kacheln) - 0.4, -0.9)
    rechts.set_yticks([])
    rechts.set_xticks([0, 20, 40, 60, 80], ["0 %", "20 %", "40 %", "60 %", "80 %"], fontsize=8.5,
                      color=plots.SECONDARY)
    rechts.set_title("Versiegelter Anteil je Testkachel", loc="left", fontsize=11, fontweight=600,
                     pad=8)
    for ax in (links, rechts):
        for seite in ("top", "right", "left"):
            ax.spines[seite].set_visible(False)
        ax.spines["bottom"].set_color(plots.AXIS)
        ax.tick_params(axis="x", length=0)

    fig.legend(handles=[
        plt.Line2D([], [], marker="o", linestyle="", markersize=9, color=plots.BLUE,
                   label=f"U-Net ({lauf})"),
        plt.Line2D([], [], marker="o", linestyle="", markersize=9, color=plots.MUTED,
                   label="Faustregel aus Schritt 3"),
        plt.Line2D([], [], marker="|", linestyle="", markersize=12, markeredgewidth=2.2,
                   color=plots.INK, label="von Hand (nur rechts)")],
        loc="lower left", bbox_to_anchor=(0.03, 0.0), ncol=3, fontsize=9, handletextpad=0.4,
        columnspacing=1.8)
    print(plots.save(fig, f"vergleich_{lauf}"))


def main(argv: list[str]) -> None:
    lauf = argv[0] if argv else "unet-2"
    t = tabelle(lauf)
    k = kennzahlen(t)
    print(f"{lauf}: {k['modell']:.1%} richtig (Regel {k['regel']:.1%}), nur Modell richtig "
          f"{k['nur_modell']}, nur Regel {k['nur_regel']}, p = {k['p']:.3f}")
    abbildung(t, lauf)


if __name__ == "__main__":
    main(sys.argv[1:])
