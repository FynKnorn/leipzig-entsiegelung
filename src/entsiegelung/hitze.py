"""Schritt 6a: Wie heiß werden Leipzigs Oberflächen an Sommertagen?

Landsat 8 und 9 messen bei jedem Überflug (gegen 12 Uhr MESZ) die Wärmestrahlung des Bodens.
Die USGS rechnet daraus die Oberflächentemperatur (Collection 2, Level 2, Band ST_B10), also die
Temperatur von Dächern, Asphalt, Rasen und Baumkronen, nicht der Luft. Das Wärmeband misst auf
100 m, geliefert wird es auf 30 m.

Wir nehmen alle Sommerszenen (Juni bis August) 2018–2025, auf denen Leipzig fast wolkenfrei ist,
und ziehen von jeder Szene ihren Stadt-Median ab. So zählt nicht, ob es ein heißer oder ein milder
Tag war, sondern wie viel wärmer oder kühler ein Ort als der Rest der Stadt ist. Der Mittelwert
dieser Abweichungen über alle Szenen ist die Hitzekarte.

Daten: Landsat Collection 2 Level 2, U.S. Geological Survey (gemeinfrei), abgerufen über den
Microsoft Planetary Computer (ohne Konto).

    python -m entsiegelung.hitze laden   # Szenen suchen, Leipzig-Ausschnitte laden (rund 10 min)
    python -m entsiegelung.hitze         # Hitzekarte rechnen, je Ortsteil auswerten, zeichnen
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
import requests
from rasterio import features
from rasterio.vrt import WarpedVRT
from rasterio.warp import Resampling, transform_bounds
from rasterio.windows import from_bounds

from entsiegelung import bedeckung, config

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
TOKEN = "https://planetarycomputer.microsoft.com/api/sas/v1/token/landsat-c2-l2"
ZIEL = config.RAW_DIR / "landsat"
SZENEN = ZIEL / "szenen.csv"
KARTE = bedeckung.LEIPZIG / "hitze_10m.tif"
TABELLE = config.TABLES_DIR / "hitze_ortsteile.csv"

JAHRE = range(2018, 2026)
MONATE = ("06", "07", "08")
KLAR_AB = 0.9                    # Anteil des Stadtgebiets ohne Wolken, Schatten und Schnee
HEISS = 3                        # Grad über dem Stadt-Median: „heiß“
MIN_SZENEN = 5                   # so viele klare Blicke braucht ein Ort für die Karte
SKALA, VERSATZ = 0.00341802, 149.0 - 273.15   # ST_B10: Rohwert → Grad Celsius
# QA_PIXEL: Bit 0 Füllwert, 1 Wolke (erweitert), 2 Zirrus, 3 Wolke, 4 Wolkenschatten, 5 Schnee
SCHLECHT = sum(1 << b for b in (0, 1, 2, 3, 4, 5))


def raster() -> dict:
    """Das 10-m-Raster aus Schritt 5, auf das alles gelegt wird."""
    with rasterio.open(bedeckung.ANTEILE) as r:
        return {"crs": r.crs, "transform": r.transform, "width": r.width, "height": r.height}


def stadtmaske(g: dict) -> np.ndarray:
    ot = bedeckung.ortsteile()
    return features.rasterize(ot.geometry, out_shape=(g["height"], g["width"]),
                              transform=g["transform"]).astype(bool)


def celsius(roh: np.ndarray, qa: np.ndarray) -> np.ndarray:
    """Oberflächentemperatur in °C, NaN wo Wolken, Schatten, Schnee oder kein Wert."""
    t = roh.astype("float32") * SKALA + VERSATZ
    t[(roh == 0) | ((qa & SCHLECHT) != 0)] = np.nan
    return t


def suchen() -> list[dict]:
    """Alle Landsat-8/9-Szenen über Leipzig im Sommer, Wolken laut Katalog unter 40 %."""
    antwort = requests.post(STAC, timeout=60, json={
        "collections": ["landsat-c2-l2"],
        "intersects": {"type": "Point", "coordinates": [12.37, 51.34]},
        "datetime": f"{JAHRE[0]}-06-01/{JAHRE[-1]}-08-31", "limit": 500,
        "query": {"eo:cloud_cover": {"lt": 40}, "platform": {"in": ["landsat-8", "landsat-9"]}}})
    antwort.raise_for_status()
    return [s for s in antwort.json()["features"] if s["properties"]["datetime"][5:7] in MONATE]


def _ausschnitt(href: str, g: dict) -> tuple[np.ndarray, dict]:
    """Nur das Leipziger Rechteck aus einem Cloud-optimierten GeoTIFF lesen (Szenen-Projektion)."""
    links, unten, rechts, oben = rasterio.transform.array_bounds(g["height"], g["width"], g["transform"])
    with rasterio.open(href) as src:
        box = transform_bounds(g["crs"], src.crs, links - 300, unten - 300, rechts + 300, oben + 300)
        fenster = from_bounds(*box, transform=src.transform).round_offsets().round_lengths()
        daten = src.read(1, window=fenster)
        profil = {"crs": src.crs, "transform": src.window_transform(fenster)}
    return daten, profil


def laden() -> pd.DataFrame:
    """Leipzig-Ausschnitte aller Sommerszenen holen, die klaren behalten (Rohwerte, 2 Bänder)."""
    ZIEL.mkdir(parents=True, exist_ok=True)
    g = raster()
    stadt = stadtmaske(g)
    token = requests.get(TOKEN, timeout=60).json()["token"]
    zeilen = []
    for s in sorted(suchen(), key=lambda s: s["properties"]["datetime"]):
        datei = ZIEL / f"{s['id']}.tif"
        if not datei.exists():
            st, profil = _ausschnitt(f"{s['assets']['lwir11']['href']}?{token}", g)
            qa, _ = _ausschnitt(f"{s['assets']['qa_pixel']['href']}?{token}", g)
            with rasterio.open(datei, "w", driver="GTiff", width=st.shape[1], height=st.shape[0],
                               count=2, dtype="uint16", compress="deflate", predictor=2, **profil) as dst:
                dst.write(np.stack([st, qa]))
                dst.descriptions = ("ST_B10", "QA_PIXEL")
        t = auf_raster(datei, g)
        klar = float(np.isfinite(t[stadt]).mean())
        p = s["properties"]
        zeilen.append({"szene": s["id"], "zeit_utc": p["datetime"][:16], "satellit": p["platform"],
                       "klar": round(klar, 3), "median_c": round(float(np.nanmedian(t[stadt])), 2)
                       if klar > 0.05 else np.nan})
        print(f"{s['id']}  klar {klar:4.0%}  Median {zeilen[-1]['median_c']} °C")
        if klar < KLAR_AB:
            datei.unlink()  # nur die klaren Szenen behalten, Speicher sparen
    tab = pd.DataFrame(zeilen)
    tab["genutzt"] = tab["klar"] >= KLAR_AB
    tab.to_csv(SZENEN, index=False)
    return tab


def auf_raster(datei: Path, g: dict) -> np.ndarray:
    """Eine geladene Szene auf das 10-m-Raster legen (nächster Nachbar, also 30-m-Blöcke), in °C."""
    with rasterio.open(datei) as src:
        werte = []
        for band in (1, 2):
            with WarpedVRT(src, crs=g["crs"], transform=g["transform"], width=g["width"],
                           height=g["height"], resampling=Resampling.nearest,
                           nodata=0) as vrt:
                werte.append(vrt.read(band))
    return celsius(*werte)


def karte() -> tuple[np.ndarray, np.ndarray]:
    """Mittlere Abweichung vom Stadt-Median je 10-m-Zelle und Zahl der klaren Blicke."""
    g = raster()
    stadt = stadtmaske(g)
    tab = pd.read_csv(SZENEN)
    summe = np.zeros((g["height"], g["width"]), "float32")
    anzahl = np.zeros_like(summe, dtype="uint8")
    for szene in tab.loc[tab["genutzt"], "szene"]:
        t = auf_raster(ZIEL / f"{szene}.tif", g)
        abw = t - np.nanmedian(t[stadt])
        ok = np.isfinite(abw)
        summe[ok] += abw[ok]
        anzahl += ok
    mittel = np.where(anzahl >= MIN_SZENEN, summe / np.maximum(anzahl, 1), np.nan).astype("float32")
    with rasterio.open(KARTE, "w", driver="GTiff", count=2, dtype="float32", compress="deflate",
                       predictor=3, tiled=True, nodata=np.nan, **g) as dst:
        dst.write(np.stack([mittel, anzahl.astype("float32")]))
        dst.descriptions = ("abweichung_c", "klare_szenen")
    return mittel, anzahl


def einwohner(mittel: np.ndarray) -> pd.DataFrame:
    """Zensus-Zellen (100 m) mit der mittleren Abweichung im 100-m-Quadrat um ihren Mittelpunkt."""
    from scipy.ndimage import uniform_filter

    from entsiegelung import gruenluecken

    g = raster()
    ok = np.isfinite(mittel)
    s = uniform_filter(np.where(ok, mittel, 0), 10)
    n = uniform_filter(ok.astype("float32"), 10)
    z = gruenluecken.zensus()
    zeile, spalte = rasterio.transform.rowcol(g["transform"], z.geometry.x, z.geometry.y)
    zeile, spalte = np.asarray(zeile), np.asarray(spalte)
    drin = (zeile >= 0) & (zeile < g["height"]) & (spalte >= 0) & (spalte < g["width"])
    z = z[drin].copy()
    zeile, spalte = zeile[drin], spalte[drin]
    with np.errstate(invalid="ignore", divide="ignore"):
        z["abweichung_c"] = np.where(n[zeile, spalte] > 0.5, s[zeile, spalte] / n[zeile, spalte], np.nan)
    z["nr"] = bedeckung._ortsteil_raster(bedeckung.ortsteile(), g["transform"],
                                         (g["height"], g["width"]))[zeile, spalte]
    return z[z["nr"] > 0]


def je_ortsteil(mittel: np.ndarray) -> pd.DataFrame:
    """Mittlere Abweichung je Ortsteil, Anteil heißer Fläche (mehr als 3 Grad über dem Median) und
    wie viele Menschen in heißen 100-m-Zellen wohnen."""
    g = raster()
    ot = bedeckung.ortsteile()
    nr = bedeckung._ortsteil_raster(ot, g["transform"], (g["height"], g["width"]))
    z = einwohner(mittel)
    z["heiss"] = z["residents"] * (z["abweichung_c"] > HEISS)
    zeilen = []
    for nummer, o in [(o["nr"], o) for _, o in ot.iterrows()] + [(None, {"OT": "", "Name": "Leipzig"})]:
        drin = (nr > 0) if nummer is None else (nr == nummer)
        w = mittel[drin & np.isfinite(mittel)]
        zz = z if nummer is None else z[z["nr"] == nummer]
        zeilen.append({"OT": o["OT"], "Name": o["Name"], "abweichung_c": w.mean(),
                       "heiss_anteil": (w > HEISS).mean() * 100, "einwohner": zz["residents"].sum(),
                       "einwohner_heiss": zz["heiss"].sum()})
    tab = pd.DataFrame(zeilen).round(2)
    tab.to_csv(TABELLE, index=False)
    return tab


def karte_zeichnen(mittel: np.ndarray, tab: pd.DataFrame) -> Path:
    """Hitzekarte: Abweichung vom Stadt-Median, Ortsteilgrenzen, Kacheln."""
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap

    from entsiegelung import plots

    g = raster()
    links, unten_m, rechts, oben_m = rasterio.transform.array_bounds(g["height"], g["width"], g["transform"])
    ot = bedeckung.ortsteile()
    szenen = pd.read_csv(SZENEN)
    n = int(szenen["genutzt"].sum())
    stadt = tab[tab["Name"] == "Leipzig"].iloc[0]
    teile = tab[tab["Name"] != "Leipzig"].sort_values("abweichung_c", ascending=False)
    heiss, kuehl = teile.iloc[0], teile.iloc[-1]
    farben = LinearSegmentedColormap.from_list(
        "hitze", ["#1d4f91", "#5b9bd5", "#cfe3f3", "#f7f6f2", "#f9c9a8", plots.ORANGE, "#9b2a12"])

    plots.use_style()
    fig = plt.figure(figsize=(10, 12.4))
    kopf = plots.title_block(
        fig, "Schritt 6 · Hitze an der Oberfläche, ganz Leipzig",
        f"Mittags im Sommer ist der Boden in {heiss['Name']} "
        f"{plots.de(heiss['abweichung_c'], 1)} Grad heißer als der Stadt-Median, in {kuehl['Name']} "
        f"{plots.de(-kuehl['abweichung_c'], 1)} Grad kühler",
        f"Farbe: wie viel wärmer (rot) oder kühler (blau) die Oberfläche als der Median der ganzen Stadt "
        f"ist, gemittelt über {n} wolkenfreie Sommertage 2018–2025, jeweils gegen 12 Uhr. Gemessen ist "
        "die Temperatur von Dächern, Asphalt, Rasen und Baumkronen, nicht der Luft; das Wärmeband von "
        "Landsat sieht Flächen ab etwa 100 m.", width=70)
    plots.tiles(fig, [
        (str(n), "wolkenfreie Sommertage 2018–2025"),
        (f"+{plots.de(heiss['abweichung_c'], 1)} °C", f"{heiss['Name']}, heißester Ortsteil"),
        (f"−{plots.de(-kuehl['abweichung_c'], 1)} °C", f"{kuehl['Name']}, kühlster Ortsteil"),
        (f"{plots.de(round(stadt['einwohner_heiss'], -3))}", f"Menschen wohnen in Zellen über +{HEISS} °C"),
    ], x0=0.03, y=kopf - 0.02, width=0.94, height=0.065)

    ax = fig.add_axes([0.03, 0.05, 0.94, kopf - 0.14])
    stadtgebiet = stadtmaske(g)
    bild = ax.imshow(np.ma.masked_where(~stadtgebiet | ~np.isfinite(mittel), mittel), cmap=farben,
                     vmin=-8, vmax=8, extent=(links, rechts, unten_m, oben_m), interpolation="nearest")
    ot.boundary.plot(ax=ax, color=plots.SECONDARY, linewidth=0.3, alpha=0.6)
    ot.dissolve().boundary.plot(ax=ax, color=plots.SECONDARY, linewidth=0.9)
    for _, o in ot[ot["Name"].isin([heiss["Name"], kuehl["Name"]])].iterrows():
        p = o.geometry.representative_point()
        ax.annotate(o["Name"], (p.x, p.y), fontsize=8.5, fontweight=600, ha="center", va="center",
                    color=plots.INK, bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="none", alpha=0.85))
    x0, y0, x1, y1 = ot.total_bounds
    ax.set_xlim(x0 - 300, x1 + 300)
    ax.set_ylim(y0 - 300, y1 + 300)
    ax.set_axis_off()
    leiste = fig.add_axes([0.62, 0.075, 0.3, 0.012])
    cb = fig.colorbar(bild, cax=leiste, orientation="horizontal", ticks=[-8, -4, 0, 4, 8])
    cb.ax.set_xticklabels(["−8", "−4", "Stadt-Median", "+4", "+8 °C"], fontsize=8)
    cb.outline.set_visible(False)
    fig.text(0.03, 0.012, "Oberflächentemperatur: Landsat 8 und 9, Collection 2 Level 2, U.S. Geological "
             "Survey (gemeinfrei), über Microsoft Planetary Computer. Einwohner: Zensus 2022, Statistische "
             "Ämter des Bundes und der Länder, dl-de/by-2-0. Ortsteile: Stadt Leipzig, dl-de/by-2-0",
             fontsize=6.5, color=plots.MUTED, wrap=True)
    return plots.save(fig, "leipzig_hitze")


def main(argv: list[str]) -> None:
    if argv == ["laden"]:
        tab = laden()
        print(f"{tab['genutzt'].sum()} von {len(tab)} Sommerszenen klar genug (≥ {KLAR_AB:.0%} des Stadtgebiets)")
        return
    if argv:
        sys.exit(__doc__)
    mittel, anzahl = karte()
    tab = je_ortsteil(mittel)
    print(tab.sort_values("abweichung_c", ascending=False).head(8).to_string(index=False))
    print(tab.tail(1).to_string(index=False))
    print("Abbildung:", karte_zeichnen(mittel, tab))


if __name__ == "__main__":
    main(sys.argv[1:])
