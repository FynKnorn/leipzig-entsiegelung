"""Schritt 7b: Was bringt jede Kandidatenfläche?

Szenario für jede Fläche aus 7a (ab 200 m² entsiegelbar): Aller Asphalt, Beton, Pflaster und
Schotter wird Rasen, und es wachsen Bäume, bis die Hälfte der Freifläche (alles außer Gebäuden)
unter Kronen liegt; wo schon Kronen sind, entsprechend weniger. Das ist ein Ziel nach 20 bis 30
Jahren, kein Zustand am Tag nach dem Umbau.

Kennzahlen je Fläche:
- heiss_c: wie heiß die Fläche heute ist (Abweichung vom Stadt-Median, Schritt 6a)
- kuehlung_c: so viel kühler wird die Oberfläche im 100-m-Feld, in dem die Fläche liegt
  (lineares Hitzemodell aus 6b, im Feld und mit dem kleinen Umkreis-Anteil)
- grad_menschen: Abkühlung mal Einwohner, summiert über alle Felder, die etwas abbekommen
  (das Feld selbst und 7 × 7 Felder drumherum). Der Umkreis-Anteil ist unsicher (Schritt 6b).
- einwohner_300m: Menschen, deren Zensus-Zelle höchstens 300 m entfernt liegt; davon
  heiss_300m (Zelle mittags mehr als 3 Grad über dem Median) und luecke_300m (ohne Park in 300 m)
- regen_m3: Regen pro Jahr, der versickert statt in den Kanal zu laufen. Grobe Annahme:
  NIEDERSCHLAG mm im Jahr, vom Asphalt und Pflaster laufen 85 % ab, vom Schotter 50 %, vom Rasen 10 %.

Ergebnis: data/processed/katalog.parquet, results/tables/nutzen_arten.csv,
Abbildung results/figures/nutzen.png

    python -m entsiegelung.nutzen          # rechnen (rund 10 s) und Abbildung
    python -m entsiegelung.nutzen bild     # nur die Abbildung neu
"""

import sys

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import shapely
from rasterio import features
from rasterio.transform import Affine

from entsiegelung import bedeckung, config, gruenluecken, hitze, hitzemodell, kandidaten

ZIEL = config.DATA_DIR / "processed" / "katalog.parquet"
TABELLE = config.TABLES_DIR / "nutzen_arten.csv"

KRONE_ZIEL = 0.5          # Anteil der Freifläche unter Baumkronen nach dem Umbau
NIEDERSCHLAG = 0.52       # Meter Regen im Jahr, grob für Leipzig
ABFLUSS = {"versiegelt": 0.85, "teilversiegelt": 0.5, "gruen": 0.1}
UMKREIS_M = 300
FELD = 100                # Meter, Feld des Hitzemodells
R = hitzemodell.UMKREIS // 2  # 3 Felder je Seite


def _feldraster() -> tuple[Affine, tuple[int, int]]:
    with rasterio.open(bedeckung.ANTEILE) as r:
        t = r.transform
        return Affine(FELD, 0, t.c, 0, -FELD, t.f), (r.height // 10, r.width // 10)


def szenario(k: pd.DataFrame) -> pd.DataFrame:
    """Änderung der Bodenanteile je Fläche in m²: was Rasen wird, wie viel Krone dazukommt."""
    frei = (k["gemessen_m2"] - k["gebaeude_m2"]).clip(lower=0)
    return pd.DataFrame({
        "versiegelt": -k["versiegelt_m2"],
        "teilversiegelt": -k["teilversiegelt_m2"],
        "gruen": k["entsiegelbar_m2"],
        "baumkrone": (KRONE_ZIEL * frei - k["krone_m2"]).clip(lower=0).clip(upper=k["entsiegelbar_m2"]),
    }, index=k.index)


def _feldanteile(geom, transform: Affine, form) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Welche 100-m-Felder eine Fläche berührt und welcher Anteil von ihr in jedem liegt."""
    x0, y0, x1, y1 = geom.bounds
    inv = ~transform
    c0, r0 = (int(np.floor(v)) for v in inv * (x0, y1))
    c1, r1 = (int(np.floor(v)) for v in inv * (x1, y0))
    rr, cc = np.mgrid[max(r0, 0):min(r1, form[0] - 1) + 1, max(c0, 0):min(c1, form[1] - 1) + 1]
    rr, cc = rr.ravel(), cc.ravel()
    xs, ys = transform.c + cc * FELD, transform.f - rr * FELD
    kaesten = shapely.box(xs, ys - FELD, xs + FELD, ys)
    a = shapely.area(shapely.intersection(kaesten, geom))
    ok = a > 0
    return rr[ok], cc[ok], a[ok] / a.sum()


def kuehlung(k: gpd.GeoDataFrame, aenderung: pd.DataFrame, menschen: np.ndarray) -> pd.DataFrame:
    """Abkühlung im eigenen Feld und Abkühlung × Einwohner über Feld und Umkreis (lineares Modell)."""
    tab = hitzemodell.felder()
    _, lin = hitzemodell.szenarien(tab)
    eigen = {b: lin[b] for b in aenderung.columns}
    umkreis = {b: lin.get(f"umkreis_{b}", 0.0) / hitzemodell.UMKREIS ** 2 for b in aenderung.columns}
    transform, form = _feldraster()
    feld_c, grad_menschen, umkreis_anteil = [], [], []
    for geom, (_, d) in zip(k.geometry, aenderung.iterrows()):
        rr, cc, w = _feldanteile(geom, transform, form)
        anteil = np.outer(w, d.to_numpy()) / FELD ** 2   # Felder × Bänder, Änderung als Anteil 0–1
        dt_eigen = anteil @ np.array([eigen[b] for b in aenderung.columns])
        dt_umkreis = anteil @ np.array([umkreis[b] for b in aenderung.columns])
        # Umkreis-Anteil auf alle Felder im 7 × 7-Fenster jedes betroffenen Feldes verteilen
        r0, c0 = max(rr.min() - R, 0), max(cc.min() - R, 0)
        r1, c1 = min(rr.max() + R, form[0] - 1), min(cc.max() + R, form[1] - 1)
        dt = np.zeros((r1 - r0 + 1, c1 - c0 + 1))
        for r, c, u in zip(rr, cc, dt_umkreis):
            dt[max(r - R, 0) - r0:r + R + 1 - r0, max(c - R, 0) - c0:c + R + 1 - c0] += u
        nur_umkreis = dt.copy()
        dt[rr - r0, cc - c0] += dt_eigen
        pop = menschen[r0:r1 + 1, c0:c1 + 1]
        feld_c.append(float(dt[rr - r0, cc - c0].min()))
        gm = -(dt * pop).sum()
        grad_menschen.append(gm)
        umkreis_anteil.append(-(nur_umkreis * pop).sum() / gm if gm > 0 else np.nan)
    return pd.DataFrame({"kuehlung_c": np.round(feld_c, 2), "grad_menschen": np.round(grad_menschen),
                         "anteil_umkreis": np.round(umkreis_anteil, 2)}, index=k.index)


def menschen_je_feld(z: pd.DataFrame) -> np.ndarray:
    transform, form = _feldraster()
    zeile, spalte = rasterio.transform.rowcol(transform, z.geometry.x, z.geometry.y)
    zeile, spalte = np.asarray(zeile), np.asarray(spalte)
    ok = (zeile >= 0) & (zeile < form[0]) & (spalte >= 0) & (spalte < form[1])
    m = np.zeros(form)
    np.add.at(m, (zeile[ok], spalte[ok]), z["residents"].to_numpy()[ok])
    return m


def umkreis_einwohner(k: gpd.GeoDataFrame, z: gpd.GeoDataFrame) -> pd.DataFrame:
    """Einwohner in 300 m, davon in heißen Zellen und in Grünlücken."""
    zi, ki = k.sindex.query(z.geometry, predicate="dwithin", distance=UMKREIS_M)
    paar = pd.DataFrame({"k": k.index.to_numpy()[ki], "ein": z["residents"].to_numpy()[zi],
                         "heiss": z["heiss"].to_numpy()[zi], "luecke": z["luecke"].to_numpy()[zi]})
    paar["heiss"] *= paar["ein"]
    paar["luecke"] *= paar["ein"]
    s = paar.groupby("k")[["ein", "heiss", "luecke"]].sum()
    s.columns = ["einwohner_300m", "heiss_300m", "luecke_300m"]
    return s.reindex(k.index, fill_value=0).astype(int)


def heute_heiss(k: gpd.GeoDataFrame, mittel: np.ndarray) -> pd.Series:
    g = hitze.raster()
    nr = features.rasterize(zip(k.geometry, np.arange(1, len(k) + 1)), out_shape=mittel.shape,
                            transform=g["transform"], dtype=np.int32)
    ok = (nr > 0) & np.isfinite(mittel)
    summe = np.bincount(nr[ok], weights=mittel[ok], minlength=len(k) + 1)[1:]
    zahl = np.bincount(nr[ok], minlength=len(k) + 1)[1:]
    with np.errstate(invalid="ignore", divide="ignore"):
        return pd.Series(np.round(summe / zahl, 1), index=k.index)


def rechnen() -> gpd.GeoDataFrame:
    k = gpd.read_parquet(kandidaten.ZIEL)
    k = k[k["entsiegelbar_m2"] >= kandidaten.MIN_M2].reset_index(drop=True)
    with rasterio.open(hitze.KARTE) as r:
        mittel = r.read(1)
    z = hitze.einwohner(mittel)
    luecke = gpd.read_parquet(gruenluecken.ZELLEN)[["cell", "luecke"]]
    z = z.merge(luecke, on="cell", how="left")
    z["luecke"] = z["luecke"].fillna(False).astype(bool)
    z["heiss"] = z["abweichung_c"] > hitze.HEISS

    aenderung = szenario(k)
    k["neue_krone_m2"] = aenderung["baumkrone"].round()
    k["heiss_c"] = heute_heiss(k, mittel)
    k = k.join(kuehlung(k, aenderung, menschen_je_feld(z)))
    k = k.join(umkreis_einwohner(k, z))
    k["regen_m3"] = (NIEDERSCHLAG * (k["versiegelt_m2"] * (ABFLUSS["versiegelt"] - ABFLUSS["gruen"])
                                     + k["teilversiegelt_m2"] * (ABFLUSS["teilversiegelt"] - ABFLUSS["gruen"]))).round()
    ZIEL.parent.mkdir(parents=True, exist_ok=True)
    k.to_parquet(ZIEL, compression="zstd")
    return k


def zusammenfassen(k: pd.DataFrame) -> pd.DataFrame:
    tab = k.groupby("art").agg(
        flaechen=("art", "size"), entsiegelbar_ha=("entsiegelbar_m2", "sum"),
        regen_tsd_m3=("regen_m3", "sum"), grad_menschen=("grad_menschen", "sum"),
        median_kuehlung_c=("kuehlung_c", "median"), median_einwohner_300m=("einwohner_300m", "median"),
        median_heiss_c=("heiss_c", "median"), anteil_umkreis=("anteil_umkreis", "median"))
    tab = tab.reindex(list(kandidaten.ARTEN)).reset_index()
    tab["entsiegelbar_ha"] /= 1e4
    tab["regen_tsd_m3"] /= 1e3
    tab.insert(1, "name", [kandidaten.ARTEN[a][0] for a in tab["art"]])
    return tab.round(2)


def bild_zeichnen(k: pd.DataFrame) -> "Path":
    """Je Art: Größe gegen Nutzen für Menschen; die stärksten beschriftet."""
    import matplotlib.pyplot as plt

    from entsiegelung import plots

    plots.use_style()
    fig = plt.figure(figsize=(12, 10.5))
    gesamt_regen = k["regen_m3"].sum()
    je_ha = k.groupby("art")["grad_menschen"].sum() / k.groupby("art")["entsiegelbar_m2"].sum() * 1e4
    faktor = je_ha["hof"] / je_ha["parkplatz"]
    unten = plots.title_block(
        fig, "Schritt 7b · Nutzen je Kandidatenfläche",
        "Parkplätze haben die meiste Fläche, Höfe im Blockinneren bringen den Menschen am meisten: "
        f"je Hektar {plots.de(faktor)}-mal so viel",
        "Jeder Punkt ist eine Fläche. Nach rechts: wie viel Asphalt, Pflaster und Schotter entsiegelt "
        "werden könnten. Nach oben: Kühlnutzen, also Abkühlung mal Einwohner, wenn dort Rasen und Bäume wachsen "
        "(lineares Hitzemodell, Oberfläche mittags im Sommer); ganz unten liegen Flächen ohne Anwohner "
        "in der Nähe. Farbe: wie heiß die Fläche heute ist. Nummern: die drei stärksten je Art, die überwiegend "
        "versiegelt sind und nicht auf einer Baustelle oder über einer Tiefgarage liegen.", width=95)
    plots.tiles(fig, [
        (plots.de(len(k)), "Flächen ab 200 m² entsiegelbar"),
        (f"{plots.de(k['entsiegelbar_m2'].sum() / 1e4)} ha", "entsiegelbar zusammen"),
        (f"{plots.de(gesamt_regen / 1e6, 1)} Mio. m³", "Regen pro Jahr, der versickern könnte (grob)"),
        (f"{plots.de(k['kuehlung_c'].median(), 1).replace('-', '−')} °C", "Abkühlung im 100-m-Feld, Median"),
    ], x0=0.03, y=unten - 0.015, width=0.94, height=0.06)

    oben = unten - 0.11
    arten = list(kandidaten.ARTEN)
    breite, abstand, luecke = 0.3, 0.025, 0.06
    hoehe = (oben - 0.08 - luecke) / 2
    for i, art in enumerate(arten):
        zeile, spalte = divmod(i, 3)
        ax = fig.add_axes([0.06 + spalte * (breite + abstand), oben - (zeile + 1) * hoehe - zeile * luecke,
                           breite - 0.03, hoehe - 0.03])
        t = k[k["art"] == art]
        punkte = ax.scatter(t["entsiegelbar_m2"], t["grad_menschen"].clip(lower=1), c=t["heiss_c"],
                            cmap="RdYlBu_r", vmin=-4, vmax=4, s=12, alpha=0.8, linewidths=0)
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xlim(150, 2e5)
        ax.set_ylim(1, k["grad_menschen"].max() * 2)
        ax.set_title(f"{kandidaten.ARTEN[art][0]} ({len(t)})", loc="left", fontsize=10.5, fontweight=600,
                     color=kandidaten.ARTEN[art][1])
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        for s in ("left", "bottom"):
            ax.spines[s].set_color(plots.AXIS)
        ax.tick_params(colors=plots.SECONDARY, labelsize=8)
        ax.grid(color=plots.GRID, linewidth=0.6)
        ax.set_axisbelow(True)
        namen = []
        frei = t[(t["hinweis"] == "") & (t["anteil_versiegelt"] >= kandidaten.UEBERWIEGEND)]
        for n, (_, r) in enumerate(frei.nlargest(3, "grad_menschen").iterrows(), 1):
            name = r["name"] if isinstance(r["name"], str) and r["name"] else f"in {r['ortsteil']}"
            namen.append(f"{n}  {name if len(name) <= 36 else name[:35] + '…'}")
            ax.annotate(str(n), (r["entsiegelbar_m2"], r["grad_menschen"]),
                        xytext={1: (4, 3), 2: (4, -10), 3: (-9, 3)}[n], textcoords="offset points",
                        fontsize=8, fontweight=700, color=plots.INK)
        ax.text(0.02, 0.98, "\n".join(namen), transform=ax.transAxes, va="top", fontsize=7.5,
                color=plots.INK, linespacing=1.5)
        if spalte == 0:
            ax.set_ylabel("Kühlnutzen", fontsize=8.5, color=plots.SECONDARY)
        if zeile == 1 or i == 2:
            ax.set_xlabel("entsiegelbar, m²", fontsize=8.5, color=plots.SECONDARY)
    leg = fig.add_axes([0.06 + 2 * (breite + abstand), oben - 2 * hoehe - luecke + hoehe * 0.55,
                        breite - 0.06, 0.018])
    fig.colorbar(punkte, cax=leg, orientation="horizontal")
    leg.set_title("heute: Grad über dem Stadt-Median, mittags", fontsize=8.5, loc="left", color=plots.SECONDARY)
    leg.tick_params(labelsize=8, colors=plots.SECONDARY)
    fig.text(0.03, 0.012, "Einwohner: Zensus 2022, dl-de/by-2-0. Temperatur: Landsat 8/9, USGS. "
             "Flächen: © OpenStreetMap-Mitwirkende, ODbL, und Stadtgrundkarte Leipzig, dl-de/by-2-0. "
             + plots.CREDIT_GEOSN, fontsize=6.5, color=plots.MUTED)
    return plots.save(fig, "nutzen")


def main(argv: list[str]) -> None:
    if argv == ["bild"]:
        k = gpd.read_parquet(ZIEL)
    elif not argv:
        k = rechnen()
    else:
        sys.exit(__doc__)
    tab = zusammenfassen(k)
    tab.to_csv(TABELLE, index=False)
    print(tab.to_string(index=False))
    print("Abbildung:", bild_zeichnen(k))


if __name__ == "__main__":
    main(sys.argv[1:])
