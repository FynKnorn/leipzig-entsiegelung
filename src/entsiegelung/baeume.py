"""Schritt 7d: Optimierer „1000 Bäume“.

Wo bringen die nächsten 1000 Stadtbäume am meisten? Standorte sind 10-m-Zellen
- in einer Kandidatenfläche aus 7a (ohne Hinweis auf Baustelle oder Tiefgarage) oder in einem
  Parkstreifen am oder im Straßenraum,
- zu mindestens 50 % Asphalt, Pflaster oder Schotter, höchstens 10 % unter Baumkronen und
  höchstens 20 % Gebäude.
Ein Baum je Zelle, also etwa 10 m Abstand, wie bei Straßenbäumen üblich.

Ein Baum hat nach 20 bis 30 Jahren eine Krone von 50 m² (wie in 7c), dazu wird seine
Baumscheibe von BAUMSCHEIBE m² entsiegelt. Die Wirkung kommt aus dem linearen Hitzemodell (6b):
im eigenen 100-m-Feld und, viel kleiner, in den 7 × 7 Feldern drumherum.

Nutzen = Abkühlung mal Einwohner, aber nur in Feldern, die mittags heißer sind als der
Stadt-Median, und nur, bis sie ihn erreichen. Sonst zählte Kühlung auch dort, wo niemand sie braucht.

Gierig: Baum für Baum der Standort mit dem größten zusätzlichen Nutzen. Gegenproben:
- gleich viele je Ortsteil (15 oder 16), dort jeweils die besten Standorte
- Zufall: 1000 Standorte aus allen möglichen, Mittel aus 100 Ziehungen

Ergebnis: results/katalog/baeume.csv (die 1000 Standorte mit Koordinaten),
results/tables/baeume_vergleich.csv und baeume_ortsteile.csv, Abbildung results/figures/baeume.png

    python -m entsiegelung.baeume          # rechnen (rund 1 min) und Abbildung
"""

import heapq
import sys

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio import features

from entsiegelung import bedeckung, config, hitze, hitzemodell, kandidaten, nutzen, steckbriefe

ANZAHL = 1000
KRONE = steckbriefe.KRONE_JE_BAUM   # m² Krone je Baum
BAUMSCHEIBE = 6                     # m² entsiegelt je Baum
GRAU_AB, KRONE_BIS, GEBAEUDE_BIS = 50, 10, 20   # Prozent einer 10-m-Zelle
ZUFALL = 100                        # Ziehungen für die Gegenprobe
R = hitzemodell.UMKREIS // 2
ORTE = {**{a: n for a, (n, _) in kandidaten.ARTEN.items()}, "parkstreifen": "Parkstreifen"}
LISTE = steckbriefe.ORDNER / "baeume.csv"
VERGLEICH = config.TABLES_DIR / "baeume_vergleich.csv"
JE_ORTSTEIL = config.TABLES_DIR / "baeume_ortsteile.csv"


def standorte() -> tuple[pd.DataFrame, rasterio.Affine]:
    """Alle möglichen Baumstandorte (10-m-Zellen) mit Feld, Ortsteil und Art der Fläche."""
    with rasterio.open(bedeckung.ANTEILE) as r:
        a = r.read().astype(np.int16)
        namen = list(r.descriptions)
        t = r.transform
    b = {n: a[i] for i, n in enumerate(namen)}
    passt = (b["gebaeude"] != 255) & (b["versiegelt"] + b["teilversiegelt"] >= GRAU_AB) & \
            (b["baumkrone"] <= KRONE_BIS) & (b["gebaeude"] <= GEBAEUDE_BIS)

    k = gpd.read_parquet(kandidaten.ZIEL)
    k = k[k["hinweis"] == ""]
    nummer = {o: i for i, o in enumerate(ORTE, 1)}
    formen = [(g, nummer["parkstreifen"]) for g in kandidaten.parkstreifen().geometry]
    formen += [(g, nummer[art]) for g, art in zip(k.geometry, k["art"])]  # Flächen aus 7a gehen vor
    art = features.rasterize(formen, out_shape=passt.shape, transform=t, dtype=np.uint8)
    ot = bedeckung._ortsteil_raster(bedeckung.ortsteile(), t, passt.shape)
    zeile, spalte = np.nonzero(passt & (art > 0) & (ot > 0))
    df = pd.DataFrame({"zeile": zeile, "spalte": spalte, "fz": zeile // 10, "fs": spalte // 10,
                       "ortsteil_nr": ot[zeile, spalte], "ort": np.array(list(ORTE))[art[zeile, spalte] - 1],
                       "grau": (b["versiegelt"] + b["teilversiegelt"])[zeile, spalte]})
    return df.sort_values("grau", ascending=False).reset_index(drop=True), t


def wirkung() -> tuple[float, float]:
    """Abkühlung eines Baums im eigenen Feld und in jedem der 49 Felder des Umkreises (°C, negativ)."""
    _, lin = hitzemodell.szenarien(hitzemodell.felder())
    eigen = (lin["baumkrone"] * KRONE + (lin["gruen"] - lin["versiegelt"]) * BAUMSCHEIBE) / 1e4
    umkreis = (lin["umkreis_baumkrone"] * KRONE - lin["umkreis_versiegelt"] * BAUMSCHEIBE) / 1e4 / hitzemodell.UMKREIS ** 2
    return eigen, umkreis


class Stadt:
    """Einwohner und Resthitze je 100-m-Feld; bewertet, was ein Baum noch bringt."""

    def __init__(self, menschen: np.ndarray, hitze_feld: np.ndarray, eigen: float, umkreis: float):
        self.menschen, self.eigen, self.umkreis = menschen, eigen, umkreis
        self.rest = np.clip(np.nan_to_num(hitze_feld), 0, None)  # Grad bis zum Median
        self.h, self.w = menschen.shape

    def _fenster(self, fz: int, fs: int):
        z0, z1, s0, s1 = max(fz - R, 0), min(fz + R + 1, self.h), max(fs - R, 0), min(fs + R + 1, self.w)
        d = np.full((z1 - z0, s1 - s0), -self.umkreis)
        d[fz - z0, fs - s0] -= self.eigen
        return (slice(z0, z1), slice(s0, s1)), d  # d: Abkühlung je Feld, positiv

    def wert(self, fz: int, fs: int) -> float:
        f, d = self._fenster(fz, fs)
        return float((self.menschen[f] * np.minimum(d, self.rest[f])).sum())

    def pflanzen(self, fz: int, fs: int) -> float:
        f, d = self._fenster(fz, fs)
        gewinn = np.minimum(d, self.rest[f])
        self.rest[f] -= gewinn
        return float((self.menschen[f] * gewinn).sum())


def _neu(menschen, hitze_feld, eigen, umkreis) -> Stadt:
    return Stadt(menschen, hitze_feld, eigen, umkreis)


def gierig(df: pd.DataFrame, stadt: Stadt, n: int) -> list:
    """Baum für Baum das Feld mit dem größten zusätzlichen Nutzen (träge Neubewertung: Werte sinken nur)."""
    frei = df.groupby(["fz", "fs"]).indices  # Feld → Zeilen in df, schon nach Grauanteil sortiert
    belegt = {f: 0 for f in frei}
    stapel = [(-stadt.wert(*f), f) for f in frei]
    heapq.heapify(stapel)
    wahl = []
    while stapel and len(wahl) < n:
        alt, f = heapq.heappop(stapel)
        neu = stadt.wert(*f)
        if stapel and neu < -stapel[0][0] - 1e-12:
            heapq.heappush(stapel, (-neu, f))
            continue
        stadt.pflanzen(*f)
        wahl.append(frei[f][belegt[f]])
        belegt[f] += 1
        if belegt[f] < len(frei[f]):
            heapq.heappush(stapel, (-stadt.wert(*f), f))
    return wahl


def bewerten(df: pd.DataFrame, wahl, stadt: Stadt) -> float:
    return sum(stadt.pflanzen(fz, fs) for fz, fs in df.loc[wahl, ["fz", "fs"]].to_numpy())


def gleich_je_ortsteil(df: pd.DataFrame, menschen, hitze_feld, eigen, umkreis) -> list:
    ot = bedeckung.ortsteile()
    nrs = ot["nr"].to_numpy()
    basis, extra = divmod(ANZAHL, len(nrs))
    groesse = ot.set_index("nr").geometry.area  # Rest an die größten Ortsteile, schlicht und nachprüfbar
    quote = pd.Series(basis, index=nrs)
    quote[groesse.sort_values(ascending=False).index[:extra]] += 1
    wahl = []
    for nr, q in quote.items():
        teil = df[df["ortsteil_nr"] == nr]
        if len(teil):
            ids = gierig(teil, _neu(menschen, hitze_feld, eigen, umkreis), q)
            wahl += list(teil.index[ids])
    return wahl


def rechnen():
    df, t = standorte()
    with rasterio.open(hitze.KARTE) as r:
        mittel = r.read(1)
    menschen = nutzen.menschen_je_feld(hitze.einwohner(mittel))
    hitze_feld = hitzemodell._block(mittel.astype("float32"))
    eigen, umkreis = wirkung()
    stadt = lambda: _neu(menschen, hitze_feld, eigen, umkreis)  # noqa: E731

    opt = gierig(df, stadt(), ANZAHL)
    gleich = gleich_je_ortsteil(df, menschen, hitze_feld, eigen, umkreis)
    rng = np.random.default_rng(0)
    zufall = [bewerten(df, rng.choice(len(df), ANZAHL, replace=False), stadt()) for _ in range(ZUFALL)]

    heiss = hitze_feld > hitze.HEISS
    zeilen = []
    for name, wahl in [("Optimierer", opt), ("gleich viele je Ortsteil", gleich)]:
        w = df.loc[wahl]
        zeilen.append({"strategie": name, "baeume": len(w), "grad_menschen": bewerten(df, wahl, stadt()),
                       "nur_eigenes_feld": bewerten(df, wahl, _neu(menschen, hitze_feld, eigen, 0.0)),
                       "in_heissen_feldern": int(heiss[w["fz"], w["fs"]].sum()),
                       "ortsteile": w["ortsteil_nr"].nunique(), "felder": len(w.groupby(["fz", "fs"]))})
    zeilen.append({"strategie": "Zufall (Mittel)", "baeume": ANZAHL, "grad_menschen": float(np.mean(zufall)),
                   "zufall_min": float(np.min(zufall)), "zufall_max": float(np.max(zufall))})
    vergleich = pd.DataFrame(zeilen).round(1)

    w = df.loc[opt].copy()
    x = t.c + (w["spalte"] + 0.5) * t.a
    y = t.f + (w["zeile"] + 0.5) * t.e
    punkte = gpd.GeoDataFrame(w, geometry=gpd.points_from_xy(x, y), crs=config.CRS)
    ot = bedeckung.ortsteile().set_index("nr")
    punkte["ortsteil"] = ot.loc[punkte["ortsteil_nr"], "Name"].to_numpy()
    punkte["flaeche"] = punkte["ort"].map(ORTE)
    punkte["hitze_c"] = hitze_feld[punkte["fz"], punkte["fs"]].round(1)
    punkte["rang"] = np.arange(1, len(punkte) + 1)
    ll = punkte.to_crs("EPSG:4326")
    punkte["lat"], punkte["lon"] = ll.geometry.y.round(6), ll.geometry.x.round(6)
    return df, punkte, vergleich, hitze_feld, t


def zeichnen(df, punkte, vergleich, t) -> "Path":
    import matplotlib.pyplot as plt

    from entsiegelung import plots

    with rasterio.open(hitze.KARTE) as r:
        mittel = r.read(1)
        b = r.bounds
    mittel[~hitze.stadtmaske(hitze.raster())] = np.nan  # nur Leipzig
    ot = bedeckung.ortsteile()
    v = vergleich.set_index("strategie")
    opt, gleich, zuf = (v.loc[s, "grad_menschen"] for s in ("Optimierer", "gleich viele je Ortsteil", "Zufall (Mittel)"))
    top = punkte["ortsteil"].value_counts()
    plots.use_style()
    fig = plt.figure(figsize=(12, 10.6))
    unten = plots.title_block(
        fig, "Schritt 7d · Optimierer „1000 Bäume“",
        f"Klug verteilt bringen 1000 Bäume {plots.de(opt / gleich, 1)}-mal so viel Kühlung für die "
        f"Menschen wie gleich viele je Ortsteil und {plots.de(opt / zuf, 1)}-mal so viel wie zufällig verteilt",
        "Jeder Punkt ist ein Baum auf einer versiegelten 10-m-Zelle: in einem Parkstreifen, auf einem Parkplatz, "
        "Schulhof, Platz oder Hof. Gewählt Baum für Baum dort, wo seine Krone (50 m² nach 20 bis 30 Jahren) "
        "am meisten Menschen abkühlt, laut Hitzemodell; Kühlung zählt nur in Feldern, die heißer sind als der "
        "Stadt-Median. Hintergrund: Oberfläche mittags im Sommer, rot heißer als der Median.", width=95)
    plots.tiles(fig, [
        (plots.de(len(df)), "mögliche Standorte"),
        (f"{plots.de(v.loc['Optimierer', 'in_heissen_feldern'])}", "der 1000 Bäume in Feldern über +3 °C"),
        (plots.de(v.loc["Optimierer", "ortsteile"]), "Ortsteile bekommen Bäume"),
        (f"{plots.de(100 * (1 - v.loc['Optimierer', 'nur_eigenes_feld'] / opt))} %", "des Nutzens aus dem Umkreis (unsicher)"),
    ], x0=0.03, y=unten - 0.015, width=0.94, height=0.065)

    oben = unten - 0.1
    ax = fig.add_axes([0.03, 0.03, 0.6, oben - 0.03])
    ax.imshow(np.ma.masked_invalid(mittel), cmap="RdYlBu_r", vmin=-6, vmax=6, alpha=0.45,
              extent=(b.left, b.right, b.bottom, b.top), interpolation="nearest")
    ot.boundary.plot(ax=ax, color="#ffffff", linewidth=0.5)
    ot.dissolve().boundary.plot(ax=ax, color=plots.SECONDARY, linewidth=0.8)
    ax.scatter(punkte.geometry.x, punkte.geometry.y, s=6, color="#1f6b45", linewidths=0)
    x0, y0, x1, y1 = ot.total_bounds
    ax.set_xlim(x0 - 300, x1 + 300)
    ax.set_ylim(y0 - 300, y1 + 300)
    ax.set_aspect("equal")
    ax.set_axis_off()

    ab = fig.add_axes([0.68, oben - 0.2, 0.29, 0.17])
    namen = ["Optimierer", "gleich viele\nje Ortsteil", "Zufall"]
    werte = [opt, gleich, zuf]
    ab.barh(namen[::-1], werte[::-1], color=["#c3c2b7", "#c3c2b7", "#1f6b45"], height=0.6)
    for i, wert in enumerate(werte[::-1]):
        ab.text(wert, i, f"  {plots.de(wert)}", va="center", fontsize=9)
    ab.set_xlim(0, opt * 1.3)
    ab.set_xticks([])
    for s in ab.spines.values():
        s.set_visible(False)
    ab.tick_params(left=False, labelsize=9)
    ab.set_title("Kühlnutzen (Abkühlung mal Einwohner)", loc="left", fontsize=9.5, color=plots.SECONDARY)

    tb = fig.add_axes([0.68, 0.05, 0.29, oben - 0.32])
    tb.set_axis_off()
    tb.set_title("Wo die meisten Bäume hinkommen", loc="left", fontsize=9.5, color=plots.SECONDARY)
    orte = punkte["flaeche"].value_counts()
    zeilen = list(top.head(10).items()) + [(None, None), ("Auf welchen Flächen", None)] + list(orte.items())
    for i, (name, n) in enumerate(zeilen):
        y = 1 - i * 0.052
        if n is None:
            tb.text(0, y, name or "", va="top", fontsize=9.5, color=plots.SECONDARY, transform=tb.transAxes)
            continue
        tb.text(0.1, y, plots.de(n), va="top", ha="right", fontsize=9, transform=tb.transAxes)
        tb.text(0.14, y, name, va="top", fontsize=9, transform=tb.transAxes)
    fig.text(0.03, 0.008, "Temperatur: Landsat 8/9, USGS. Einwohner: Zensus 2022, dl-de/by-2-0. Flächen: © OpenStreetMap-"
             "Mitwirkende, ODbL, und Stadtgrundkarte Leipzig, dl-de/by-2-0. " + plots.CREDIT_GEOSN,
             fontsize=6.5, color=plots.MUTED)
    return plots.save(fig, "baeume")


def main(argv: list[str]) -> None:
    if argv:
        sys.exit(__doc__)
    df, punkte, vergleich, hitze_feld, t = rechnen()
    vergleich.to_csv(VERGLEICH, index=False)
    spalten = ["rang", "ortsteil", "flaeche", "hitze_c", "lat", "lon"]
    LISTE.parent.mkdir(parents=True, exist_ok=True)
    punkte[spalten].to_csv(LISTE, index=False)
    je_ot = punkte.groupby("ortsteil").size().rename("baeume").sort_values(ascending=False)
    je_ot.to_csv(JE_ORTSTEIL)
    print(f"{len(df)} mögliche Standorte")
    print(vergleich.to_string(index=False))
    print(je_ot.head(10).to_string())
    print(punkte["flaeche"].value_counts().to_string())
    print("Abbildung:", zeichnen(df, punkte, vergleich, t))


if __name__ == "__main__":
    main(sys.argv[1:])
