"""Schritt 5c: Grünlücken. Wer wohnt ohne Grün oder Baumschatten in der Nähe?

Regel nach der Weltgesundheitsorganisation (WHO Europa 2016, „Urban green spaces and health“):
Jeder soll eine Grünfläche von mindestens 0,5 ha in höchstens 300 m Luftlinie haben.

- Eine Grünfläche muss öffentlich sein: Park, Grünanlage, Spielplatz oder Wald laut
  OpenStreetMap (ohne private Gärten) oder Park und Baumbestand laut Stadtgrundkarte. Zählt man
  jeden grünen Hinterhof und jede Baumreihe mit, hängt das Grün fast überall zusammen, und kaum
  jemand hätte eine Lücke (0,1 %, erster Versuch).
- Und sie muss wirklich grün sein: Eine 10-m-Zelle zählt, wenn laut Luftbild (Schritt 5b)
  mindestens die Hälfte davon Rasen, Wiese, Beet, Baum oder Baumkrone ist. Gepflasterte Plätze
  in einem Park zählen also nicht. Zusammenhängende Zellen (auch über Ecken) ab 0,5 ha.
- Wo die Menschen wohnen, sagt der Zensus 2022 in 100-m-Zellen. Gemessen wird von der Mitte
  jeder Zelle bis zur nächsten Grünfläche.
- Dazu als zweites Maß: wie viel vom Boden im Umkreis von 300 m grün oder beschattet ist.

Ergebnis: results/tables/gruenluecken_ortsteile.csv (je Ortsteil Einwohner, davon in einer
Grünlücke, Grün im Umkreis) und data/interim/leipzig/gruen_umkreis.parquet (je Zensus-Zelle).

    python -m entsiegelung.gruenluecken
"""

import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from scipy import ndimage, signal

from rasterio import features

from entsiegelung import bedeckung, config, dsgk, osm

ZENSUS = config.RAW_DIR / "zensus" / "zensus2022_100m.parquet"
ZELLEN = bedeckung.LEIPZIG / "gruen_umkreis.parquet"
TABELLE = config.TABLES_DIR / "gruenluecken_ortsteile.csv"

GRUEN_AB = 50        # Prozent einer 10-m-Zelle, ab dem sie als grün zählt
FLAECHE_AB = 50      # 10-m-Zellen, also 0,5 ha
UMKREIS = 300        # Meter
OEFFENTLICH_DSGK = [("freizeit", {"Park, Parkanlage"}), ("vegetation", {"Baumbestand"})]


def oeffentlich(transform, form) -> np.ndarray:
    """Öffentliches Grün laut OpenStreetMap und Stadtgrundkarte im 10-m-Raster."""
    flaechen = list(osm.flaechen("gruen").geometry)
    for ebene, arten in OEFFENTLICH_DSGK:
        df = dsgk.ebene(ebene)
        flaechen += list(df[df["art"].isin(arten)].geometry)
    return features.rasterize(flaechen, out_shape=form, transform=transform).astype(bool)


def gruenflaechen() -> tuple[np.ndarray, np.ndarray, rasterio.Affine]:
    """Öffentliche Grünflächen ab 0,5 ha (ja/nein) und Anteil grün oder beschattet je 10-m-Zelle."""
    with rasterio.open(bedeckung.ANTEILE) as ds:
        band = ds.descriptions.index("gruen_oder_schatten") + 1
        anteil = ds.read(band).astype(np.float32)
        transform = ds.transform
    anteil[anteil == 255] = np.nan  # nicht gerechnet
    gruen = (np.nan_to_num(anteil) >= GRUEN_AB) & oeffentlich(transform, anteil.shape)
    nummer, n = ndimage.label(gruen, structure=np.ones((3, 3)))
    groesse = np.bincount(nummer.ravel(), minlength=n + 1)
    groesse[0] = 0
    return groesse[nummer] >= FLAECHE_AB, anteil, transform


def zensus() -> gpd.GeoDataFrame:
    """Einwohner je 100-m-Zelle, Mittelpunkt im Koordinatensystem der Luftbilder."""
    z = pd.read_parquet(ZENSUS)
    punkte = gpd.points_from_xy(z["x"], z["y"], crs="EPSG:3035")
    return gpd.GeoDataFrame(z[["cell", "residents"]], geometry=punkte).to_crs(config.CRS)


def messen() -> gpd.GeoDataFrame:
    """Je bewohnte Zensus-Zelle: Weg zur nächsten Grünfläche und Grün im Umkreis."""
    flaechen, anteil, transform = gruenflaechen()
    abstand = ndimage.distance_transform_edt(~flaechen) * transform.a  # Meter

    r = UMKREIS / transform.a
    yy, xx = np.mgrid[-int(r):int(r) + 1, -int(r):int(r) + 1]
    scheibe = (xx ** 2 + yy ** 2 <= r ** 2).astype(np.float32)
    gerechnet = ~np.isnan(anteil)
    summe = signal.fftconvolve(np.nan_to_num(anteil), scheibe, mode="same")
    zahl = signal.fftconvolve(gerechnet.astype(np.float32), scheibe, mode="same")
    umkreis = summe / np.maximum(zahl, 1)

    z = zensus()
    zeile, spalte = rasterio.transform.rowcol(transform, z.geometry.x.values, z.geometry.y.values)
    zeile, spalte = np.asarray(zeile), np.asarray(spalte)
    drin = (zeile >= 0) & (zeile < anteil.shape[0]) & (spalte >= 0) & (spalte < anteil.shape[1])
    z = z[drin].copy()
    zeile, spalte = zeile[drin], spalte[drin]
    z["weg_gruen_m"] = abstand[zeile, spalte].round()
    z["gruen_umkreis"] = umkreis[zeile, spalte].round(1)
    z["luecke"] = z["weg_gruen_m"] > UMKREIS

    ot = bedeckung.ortsteile()
    z = gpd.sjoin(z, ot[["OT", "Name", "geometry"]], how="inner", predicate="within")
    z = z.drop(columns="index_right")
    z.to_parquet(ZELLEN)
    return z


def je_ortsteil(z: gpd.GeoDataFrame) -> pd.DataFrame:
    gewicht = z["residents"]
    g = z.assign(in_luecke=gewicht * z["luecke"], gruen_x=gewicht * z["gruen_umkreis"])
    tab = g.groupby(["OT", "Name"]).agg(einwohner=("residents", "sum"),
                                        in_luecke=("in_luecke", "sum"),
                                        gruen_x=("gruen_x", "sum")).reset_index()
    summe = tab.drop(columns=["OT", "Name"]).sum().to_frame().T.assign(OT="00-99", Name="Leipzig")
    tab = pd.concat([tab, summe[tab.columns]], ignore_index=True)
    tab["anteil_luecke"] = 100 * tab["in_luecke"] / tab["einwohner"]
    tab["gruen_umkreis"] = tab["gruen_x"] / tab["einwohner"]
    tab = tab.drop(columns="gruen_x")
    tab.round(1).to_csv(TABELLE, index=False)
    return tab


def karte_zeichnen(z: gpd.GeoDataFrame, tab: pd.DataFrame) -> Path:
    """Öffentliche Grünflächen und wo Menschen ohne eine davon in 300 m wohnen."""
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    from matplotlib.patches import Patch
    from shapely.geometry import box

    from entsiegelung import plots

    flaechen, _, transform = gruenflaechen()
    links, unten_m, rechts, oben_m = rasterio.transform.array_bounds(*flaechen.shape, transform)
    zellen = pd.read_parquet(ZENSUS)
    zellen = gpd.GeoDataFrame(zellen[["cell"]], crs="EPSG:3035", geometry=[
        box(x - 50, y - 50, x + 50, y + 50) for x, y in zip(zellen["x"], zellen["y"])]).to_crs(config.CRS)
    zellen = zellen.merge(z[["cell", "luecke"]], on="cell")
    stadt = tab[tab["Name"] == "Leipzig"].iloc[0]
    teile = tab[tab["Name"] != "Leipzig"].sort_values("in_luecke", ascending=False)
    erst, zweit = teile.iloc[0], teile.iloc[1]
    ot = bedeckung.ortsteile()
    tausend = lambda x: plots.de(round(x, -3) / 1000)  # noqa: E731

    plots.use_style()
    fig = plt.figure(figsize=(10, 12))
    unten = plots.title_block(
        fig, "Schritt 5 · Grünlücken, ganz Leipzig",
        f"{tausend(stadt['in_luecke'])}.000 Menschen haben keinen Park und keinen Wald in 300 m, "
        f"die meisten in {erst['Name']} und {zweit['Name']}",
        "Orange: 100-m-Zellen des Zensus 2022, in denen Menschen wohnen, aber keine öffentliche "
        "Grünfläche ab 0,5 ha in 300 m Luftlinie liegt (Maßstab der WHO). Grün: Parks, Grünanlagen "
        "und Wald, soweit sie laut Luftbild wirklich grün oder beschattet sind. Grau: bewohnt und "
        "versorgt.", width=70)
    plots.tiles(fig, [
        (f"{plots.de(stadt['anteil_luecke'])} %", "der Menschen ohne Park oder Wald in 300 m"),
        (plots.de(erst["in_luecke"]), f"davon allein in {erst['Name']}"),
        (f"{plots.de(stadt['gruen_umkreis'])} %", "grün oder beschattet im Umkreis, im Mittel"),
        (f"{int((teile['in_luecke'] == 0).sum())} von {len(teile)}", "Ortsteilen ganz ohne Lücke"),
    ], x0=0.03, y=unten - 0.02, width=0.94, height=0.065)

    ax = fig.add_axes([0.03, 0.04, 0.94, unten - 0.13])
    stadtgebiet = features.rasterize(ot.geometry, out_shape=flaechen.shape, transform=transform).astype(bool)
    ax.imshow(np.ma.masked_where(~(flaechen & stadtgebiet), flaechen), cmap=ListedColormap(["#8fcf8a"]),
              extent=(links, rechts, unten_m, oben_m), interpolation="nearest")
    zellen[~zellen["luecke"]].plot(ax=ax, color="#d6d4cc", linewidth=0)
    zellen[zellen["luecke"]].plot(ax=ax, color=plots.ORANGE, linewidth=0)
    ot.boundary.plot(ax=ax, color=plots.MUTED, linewidth=0.35)
    ot.dissolve().boundary.plot(ax=ax, color=plots.SECONDARY, linewidth=0.9)
    x0, y0, x1, y1 = ot.total_bounds
    ax.set_xlim(x0 - 300, x1 + 300)
    ax.set_ylim(y0 - 300, y1 + 300)
    ax.set_axis_off()
    ax.legend(handles=[Patch(color=plots.ORANGE, label="bewohnt, kein Park oder Wald in 300 m"),
                       Patch(color="#d6d4cc", label="bewohnt, versorgt"),
                       Patch(color="#8fcf8a", label="öffentliche Grünfläche ab 0,5 ha")],
              loc="lower right", fontsize=8.5, frameon=True, facecolor=plots.SURFACE,
              edgecolor="none", framealpha=0.95)
    fig.text(0.03, 0.012, "Einwohner: Zensus 2022, Statistische Ämter des Bundes und der Länder, "
             "dl-de/by-2-0. " + plots.CREDIT_GEOSN + ". Parks und Wald: © OpenStreetMap-Mitwirkende, "
             "ODbL, und Stadtgrundkarte Leipzig, dl-de/by-2-0", fontsize=6.5, color=plots.MUTED, wrap=True)
    return plots.save(fig, "leipzig_gruenluecken")


def main(argv: list[str]) -> None:
    if argv:
        sys.exit(__doc__)
    z = messen()
    tab = je_ortsteil(z)
    stadt = tab.iloc[-1]
    print(f"{stadt['in_luecke']:,.0f} von {stadt['einwohner']:,.0f} Menschen ({stadt['anteil_luecke']:.1f} %) "
          f"haben keine öffentliche Grünfläche ab 0,5 ha in 300 m; im Umkreis sind im Mittel "
          f"{stadt['gruen_umkreis']:.0f} % grün oder beschattet")
    print(tab.sort_values("anteil_luecke", ascending=False).head(10)
          [["Name", "einwohner", "anteil_luecke", "gruen_umkreis"]].round(1).to_string(index=False))
    print("Abbildung:", karte_zeichnen(z, tab))


if __name__ == "__main__":
    main(sys.argv[1:])
