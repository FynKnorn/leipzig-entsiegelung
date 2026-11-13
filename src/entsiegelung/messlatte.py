"""Schritt 3: Die Messlatte. Wie oft liegt die Faustregel aus Schritt 1 an den Prüfpunkten richtig?

Die Faustregel braucht kein Training: Gebäude und Wasser aus der Stadtgrundkarte, Bäume über die
Höhe, Grün über das Infrarot (Schwelle je Kachel an der Stadtgrundkarte geeicht), der Rest ist grau.
Hier wird sie Punkt für Punkt in voller Schärfe (20 cm) ausgerechnet und mit der Antwort von Hand
verglichen. Das Modell in Schritt 4 muss diese Zahlen schlagen.

Hauptprüfung: versiegelt (Gebäude, versiegelt, teilversiegelt) gegen unversiegelt (Rasen, offener
Boden, Bäume, Wasser), nur an den 300 Testpunkten, ohne „weiß nicht“. Die Regel kennt keinen
offenen Boden: Was nicht grün ist, zählt bei ihr als versiegelt. Und unter einem kahlen Baum sieht
sie den Boden nicht, alles über 2,5 m zählt bei ihr als Baum, also unversiegelt.

    python -m entsiegelung.messlatte          # rechnen (rund 3 Minuten), Tabelle, Zahlen, Abbildung
    python -m entsiegelung.messlatte bild     # nur Zahlen und Abbildung aus der fertigen Tabelle
"""

import logging
import sys
import textwrap

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from matplotlib.patches import Patch

from entsiegelung import config, dsgk, geosn, labels, plots, probe, punkte

logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)

TABELLE = config.TABLES_DIR / "messlatte_punkte.csv"

# Antworten von Hand und Klassen der Regel auf zwei Stufen: versiegelt ja/nein und fein
HAND_GROB = {"gebaeude": "versiegelt", "versiegelt": "versiegelt", "teilversiegelt": "versiegelt",
             "gruen": "unversiegelt", "boden": "unversiegelt", "baum": "unversiegelt",
             "wasser": "unversiegelt"}
REGEL_GROB = {"gebaeude": "versiegelt", "grau": "versiegelt", "gruen": "unversiegelt",
              "baum": "unversiegelt", "wasser": "unversiegelt"}
HAND_FEIN = {"gebaeude": "gebaeude", "versiegelt": "grau", "teilversiegelt": "grau",
             "boden": "grau", "gruen": "gruen", "baum": "baum", "wasser": "wasser"}


def _in_flaeche(ebene: str, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Liegt jeder Punkt in einer Fläche dieser Ebene der Stadtgrundkarte?"""
    pkt = gpd.GeoDataFrame(geometry=gpd.points_from_xy(x, y), crs=config.CRS)
    flaechen = dsgk.ebene(ebene).cx[x.min() - 1:x.max() + 1, y.min() - 1:y.max() + 1]
    treffer = gpd.sjoin(pkt, flaechen[["geometry"]], predicate="within").index
    return np.isin(np.arange(len(pkt)), treffer)


def _werte(pfad, x, y, band: int = 1) -> np.ndarray:
    with rasterio.open(pfad) as ds:
        return np.array([v[0] for v in ds.sample(zip(x, y), indexes=band)])


def regel_an_punkten() -> pd.DataFrame:
    """Je Punkt: Antwort von Hand, Klasse der Faustregel, schwaches Label und die Zutaten."""
    pkt = pd.read_csv(punkte.PUNKTE, dtype={"kachel": str})
    antw = pd.read_csv(punkte.ANTWORTEN)[["id", "klasse"]].rename(columns={"klasse": "hand"})
    pkt = pkt.merge(antw, on="id", how="left")
    teile = []
    for kachel, g in pkt.groupby("kachel"):
        print(f"Kachel {kachel}: {len(g)} Punkte", flush=True)
        g = g.copy()
        x, y = g["x"].values, g["y"].values
        schwelle = labels.schwellen_der_kachel(kachel)[0]
        dop = geosn.tif_im_zip(geosn.laden("dop", kachel))
        rot, nir = _werte(dop, x, y, 1), _werte(dop, x, y, 4)
        hoehe = (_werte(geosn.tif_im_zip(geosn.laden("dom", kachel)), x, y)
                 - _werte(geosn.tif_im_zip(geosn.laden("dgm", kachel)), x, y))
        gebaeude, wasser = _in_flaeche("gebaeude", x, y), _in_flaeche("gewaesser", x, y)
        nr = probe.faustregel(rot, nir, hoehe, gebaeude, wasser, schwelle)
        g["regel"] = np.array(probe.ORDNUNG)[nr]
        g["schwelle"], g["ndvi"], g["hoehe"] = schwelle, probe.ndvi(rot, nir).round(3), hoehe.round(2)
        schwach = labels.ZIEL / f"{kachel}.tif"
        g["schwach"] = (np.array(labels.KLASSEN)[_werte(schwach, x, y)] if schwach.exists()
                        else "fehlt")
        teile.append(g)
    tab = pd.concat(teile).sort_values("id")
    config.TABLES_DIR.mkdir(parents=True, exist_ok=True)
    spalten = ["id", "satz", "kachel", "hand", "regel", "schwach", "ndvi", "hoehe", "schwelle"]
    tab[spalten].to_csv(TABELLE, index=False)
    return tab[spalten]


def wilson(treffer: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95-%-Spanne für eine Trefferquote aus n Punkten (Wilson, auch bei kleinem n brauchbar)."""
    if n == 0:
        return float("nan"), float("nan")
    p = treffer / n
    mitte, breite = p + z * z / (2 * n), z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (mitte - breite) / (1 + z * z / n), (mitte + breite) / (1 + z * z / n)


def auswerten(tab: pd.DataFrame, satz: str = "test") -> dict:
    """Kennzahlen der Hauptprüfung (versiegelt ja/nein) und der feinen Klassen."""
    t = tab[(tab["satz"] == satz) & tab["hand"].isin(HAND_GROB)].copy()
    t["hand_grob"], t["regel_grob"] = t["hand"].map(HAND_GROB), t["regel"].map(REGEL_GROB)
    t["hand_fein"] = t["hand"].map(HAND_FEIN)
    n, richtig = len(t), int((t["hand_grob"] == t["regel_grob"]).sum())
    v_hand, v_regel = t["hand_grob"] == "versiegelt", t["regel_grob"] == "versiegelt"
    return {
        "n": n,
        "trefferquote": richtig / n, "spanne": wilson(richtig, n),
        # Wie viel des Versiegelten findet die Regel? Und stimmt, was sie versiegelt nennt?
        "findet_versiegelt": (v_hand & v_regel).sum() / v_hand.sum(),
        "stimmt_versiegelt": (v_hand & v_regel).sum() / v_regel.sum(),
        "findet_unversiegelt": (~v_hand & ~v_regel).sum() / (~v_hand).sum(),
        "anteil_hand": v_hand.mean(), "anteil_regel": v_regel.mean(),
        "fein_trefferquote": (t["hand_fein"] == t["regel"]).mean(),
        "kreuztabelle": pd.crosstab(t["hand"], t["regel"], margins=True, margins_name="Summe"),
        "je_kachel": t.assign(ok=t["hand_grob"] == t["regel_grob"])
                      .groupby("kachel").agg(n=("ok", "size"), trefferquote=("ok", "mean"),
                                             anteil_hand=("hand_grob", lambda s: (s == "versiegelt").mean()),
                                             anteil_regel=("regel_grob", lambda s: (s == "versiegelt").mean())),
    }


def schwach_auswerten(tab: pd.DataFrame, satz: str = "test") -> tuple[float, float]:
    """Nebenbei: Wie viele Punkte deckt das schwache Label ab, und wie oft stimmt es dort?"""
    t = tab[(tab["satz"] == satz) & tab["hand"].isin(HAND_GROB)]
    belegt = t[~t["schwach"].isin(["unklar", "fehlt"])]
    return len(belegt) / len(t), (belegt["schwach"] == belegt["hand"]).mean()


def zeigen(tab: pd.DataFrame) -> None:
    for satz in ("test", "validierung"):
        k = auswerten(tab, satz)
        print(f"\n== {satz}: {k['n']} Punkte ==")
        print(f"versiegelt ja/nein richtig: {k['trefferquote']:.1%} "
              f"(95 %: {k['spanne'][0]:.1%} bis {k['spanne'][1]:.1%})")
        print(f"findet {k['findet_versiegelt']:.1%} des Versiegelten, davon stimmen "
              f"{k['stimmt_versiegelt']:.1%}; findet {k['findet_unversiegelt']:.1%} des Unversiegelten")
        print(f"versiegelter Anteil: von Hand {k['anteil_hand']:.1%}, Regel {k['anteil_regel']:.1%}")
        print(f"fünf Klassen richtig: {k['fein_trefferquote']:.1%}")
        abdeckung, stimmt = schwach_auswerten(tab, satz)
        print(f"schwaches Label: deckt {abdeckung:.1%} der Punkte, stimmt dort zu {stimmt:.1%}")
        if satz == "test":
            print(k["kreuztabelle"].to_string())
            print(k["je_kachel"].round(3).to_string())


ZEILEN = [("gebaeude", "Gebäude"), ("versiegelt", "versiegelt"), ("teilversiegelt", "teilversiegelt"),
          ("gruen", "Rasen, Wiese, Beete"), ("baum", "Bäume und Sträucher"),
          ("boden", "offener Boden"), ("wasser", "Wasser")]
LINKS, RECHTS = ["grau", "gebaeude"], ["gruen", "baum", "wasser"]  # von der Mitte nach außen


def abbildung(tab: pd.DataFrame) -> None:
    k = auswerten(tab)
    kreuz = k["kreuztabelle"]
    v_hand = [z for z, _ in ZEILEN if HAND_GROB[z] == "versiegelt"]
    unter_baum = int(kreuz.loc[v_hand, "baum"].sum())
    n_versiegelt = int(kreuz.loc[v_hand, "Summe"].sum())

    breite, rand = 14.0, 0.45
    hoehe_fig = 9.4
    plots.use_style()
    fig = plt.figure(figsize=(breite, hoehe_fig))
    x0 = rand / breite
    unten = plots.title_block(
        fig, f"Schritt 3 · Messlatte: die Faustregel an {k['n']} Prüfpunkten",
        f"Die Faustregel liegt an {plots.de(k['trefferquote'] * 100)} % der Punkte richtig, "
        f"übersieht aber mehr als jede vierte versiegelte Stelle",
        "Jeder Balken links sammelt eine Antwort von Hand, etwa alle Punkte, an denen im Luftbild "
        "Asphalt oder Pflaster zu sehen war. Nach links geht, was die Faustregel dort versiegelt "
        "nennt, nach rechts, was sie unversiegelt nennt. Bei den oberen drei Balken ist also alles "
        "rechts der Mittellinie übersehen, bei den unteren vier alles links ein Fehlalarm. Rechts "
        "der versiegelte Anteil je Testkachel, von Hand und laut Faustregel.", x=x0)
    plots.tiles(fig, [
        (f"{plots.de(k['trefferquote'] * 100)} %", "richtig: versiegelt oder nicht"),
        (f"{plots.de(k['findet_versiegelt'] * 100)} %", "des Versiegelten gefunden"),
        (f"{plots.de(k['findet_unversiegelt'] * 100)} %", "des Unversiegelten gefunden"),
        (f"{plots.de(k['anteil_regel'] * 100)} statt {plots.de(k['anteil_hand'] * 100)} %",
         "versiegelt laut Regel / von Hand"),
        (f"{unter_baum} von {n_versiegelt}", "versiegelte Punkte, die die Regel Baum nennt")],
        x0=x0, y=unten - 0.015, width=1 - 2 * x0, height=0.075)

    # Links: Antwort von Hand gegen Faustregel, versiegelt nach links, unversiegelt nach rechts
    ax = fig.add_axes([x0 + 0.12, 0.17, 0.40, unten - 0.30])
    for i, (hand, name) in enumerate(ZEILEN):
        y = i + (1.0 if HAND_GROB[hand] == "unversiegelt" else 0)
        for seite, klassen in ((-1, LINKS), (1, RECHTS)):
            start = 0
            for regel in klassen:
                n = int(kreuz.loc[hand, regel]) if regel in kreuz.columns else 0
                if n == 0:
                    continue
                ax.barh(y, seite * n, left=seite * start, height=0.66,
                        color=plots.KLASSEN[regel][0], edgecolor=plots.SURFACE, linewidth=1.5)
                if n >= 4:
                    hell = regel in ("gruen", "grau")
                    ax.text(seite * (start + n / 2), y, str(n), ha="center", va="center",
                            fontsize=8.5, color=plots.INK if hell else "white", fontweight=600)
                start += n
        ax.text(-48, y - 0.08, name, ha="right", va="center", fontsize=10)
        ax.text(-48, y + 0.3, f"{int(kreuz.loc[hand, 'Summe'])} Punkte", ha="right",
                va="center", fontsize=7.5, color=plots.MUTED)
    ax.axvline(0, color=plots.INK, lw=1)
    ax.set_xlim(-45, 108)
    ax.set_ylim(len(ZEILEN) + 0.5, -1.4)
    ax.set_yticks([])
    ax.set_xticks(range(-40, 101, 20), [str(abs(t)) for t in range(-40, 101, 20)])
    ax.tick_params(axis="x", colors=plots.MUTED, labelsize=8, length=0)
    ax.grid(axis="x", color=plots.GRID, lw=0.8)
    ax.set_axisbelow(True)
    for kante in ax.spines.values():
        kante.set_visible(False)
    ax.text(-2, -0.95, "← Regel sagt versiegelt", ha="right", fontsize=9, fontweight=600)
    ax.text(2, -0.95, "Regel sagt unversiegelt →", ha="left", fontsize=9, fontweight=600)
    for y, text in ((-0.75, "VON HAND VERSIEGELT"), (3.25, "VON HAND UNVERSIEGELT")):
        ax.text(-48, y, text, ha="right", va="center", fontsize=7.5, fontweight=600,
                color=plots.BLUE)
    ax.set_xlabel("Anzahl Punkte", fontsize=8.5, color=plots.MUTED)
    ax.legend(handles=[Patch(color=plots.KLASSEN[r][0], label=t) for r, t in
                       (("gebaeude", "Gebäude (Stadtgrundkarte)"), ("grau", "grau am Boden"),
                        ("gruen", "grün (Infrarot)"), ("baum", "Baum (über 2,5 m)"),
                        ("wasser", "Wasser (Stadtgrundkarte)"))],
              title="Die Faustregel sagt:", title_fontsize=8.5, alignment="left", ncol=5,
              loc="upper left", bbox_to_anchor=(-0.3, -0.1), fontsize=8.5, handlelength=1.1,
              columnspacing=1.4)

    # Rechts: versiegelter Anteil je Testkachel, von Hand (mit 95-%-Spanne) und laut Regel
    ax2 = fig.add_axes([0.77, 0.36, 0.20, unten - 0.52])
    kacheln = k["je_kachel"]
    reihen = [(config.TEST[c].split(":")[0], r) for c, r in kacheln.iterrows()]
    reihen.append(("alle vier", pd.Series({"n": k["n"], "anteil_hand": k["anteil_hand"],
                                           "anteil_regel": k["anteil_regel"]})))
    for i, (name, r) in enumerate(reihen):
        lo, hi = wilson(round(r["anteil_hand"] * r["n"]), int(r["n"]))
        ax2.plot([lo * 100, hi * 100], [i, i], color=plots.AXIS, lw=5, solid_capstyle="round")
        ax2.plot([r["anteil_regel"] * 100, r["anteil_hand"] * 100], [i, i], color=plots.INK, lw=1)
        ax2.scatter(r["anteil_hand"] * 100, i, s=60, color=plots.INK, zorder=3,
                    edgecolor=plots.SURFACE, linewidth=1.5)
        ax2.scatter(r["anteil_regel"] * 100, i, s=60, color=plots.ORANGE, zorder=3,
                    edgecolor=plots.SURFACE, linewidth=1.5)
        ax2.text(-3, i, name, ha="right", va="center", fontsize=9,
                 fontweight=600 if name == "alle vier" else 400)
        if name == "alle vier":
            # Regel links neben ihren Punkt, Hand rechts neben das Ende der Spanne
            ax2.text(r["anteil_regel"] * 100 - 2.5, i, f"{plots.de(r['anteil_regel'] * 100)} %",
                     ha="right", va="center", fontsize=8.5, fontweight=600)
            ax2.text(hi * 100 + 2, i, f"{plots.de(r['anteil_hand'] * 100)} %", ha="left",
                     va="center", fontsize=8.5, fontweight=600)
    ax2.set_xlim(0, 100)
    ax2.set_ylim(len(reihen) - 0.4, -0.9)
    ax2.set_yticks([])
    ax2.set_xticks(range(0, 101, 25), [f"{t} %" for t in range(0, 101, 25)])
    ax2.tick_params(axis="x", colors=plots.MUTED, labelsize=8, length=0)
    ax2.grid(axis="x", color=plots.GRID, lw=0.8)
    for kante in ax2.spines.values():
        kante.set_visible(False)
    ax2.set_title("Versiegelter Anteil je Testkachel", loc="left", fontsize=10.5, fontweight=600,
                  pad=22, x=-0.75)
    ax2.legend(handles=[plt.Line2D([], [], marker="o", ls="", color=plots.INK, label="von Hand"),
                        plt.Line2D([], [], marker="o", ls="", color=plots.ORANGE,
                                   label="laut Faustregel"),
                        plt.Line2D([], [], color=plots.AXIS, lw=5, label="95-%-Spanne von Hand")],
               loc="lower left", bbox_to_anchor=(-0.75, 1.0), ncol=3, fontsize=8, handlelength=1.4,
               columnspacing=1.2, borderaxespad=0.2)
    fig.text(0.62, 0.17, textwrap.fill(
             "Woran es liegt: Über 2,5 m nennt die Regel alles Baum, auch Straßenbäume über "
             "Asphalt und Pflaster und Gebäude, die nicht in der Stadtgrundkarte stehen; den Boden "
             "darunter sieht sie nicht. Und die Grün-Schwelle liegt im März fast bei null, schon "
             "leicht grünliches Pflaster zählt als Rasen. Offenen Boden kennt die Regel nicht, sie "
             "nennt ihn grau, also versiegelt.", 68), fontsize=8.5, color=plots.SECONDARY,
             va="bottom", linespacing=1.5)
    fig.text(x0, 0.03, f"{k['n']} Testpunkte in vier Testkacheln, ohne „weiß nicht“. "
             + plots.CREDIT_GEOSN + ". Stadtgrundkarte: Stadt Leipzig, dl-de/by-2-0",
             fontsize=7.5, color=plots.MUTED)
    print(plots.save(fig, "messlatte_faustregel"))


if __name__ == "__main__":
    if sys.argv[1:] == ["bild"]:
        tabelle = pd.read_csv(TABELLE, dtype={"kachel": str})
    elif not sys.argv[1:]:
        tabelle = regel_an_punkten()
    else:
        sys.exit(__doc__)
    zeigen(tabelle)
    abbildung(tabelle)
