"""Digitale Stadtgrundkarte Leipzig (DSGK, 1:1.000): die Ebenen, die wir brauchen, als kleine
Parquet-Dateien.

Die Stadt gibt die Karte als ein GeoPackage von 2,1 GB heraus (ZIP 656 MB). Wir behalten nur
Umrisse und die eine Spalte, die sagt, was die Fläche ist (Codes in Klartext übersetzt), in 2D.
Danach kann das große GeoPackage weg.

Lizenz: Datenlizenz Deutschland – Namensnennung – Version 2.0, Quelle: Stadt Leipzig,
Amt für Geoinformation und Bodenordnung.

    python -m entsiegelung.dsgk     # laden, auspacken, Ebenen schreiben, GeoPackage löschen
"""

import functools
import warnings
import zipfile

import geopandas as gpd
import pyogrio
import requests
import shapely

from entsiegelung import config

URL = ("https://geodaten.leipzig.de/open_data/organisationseinheit/"
       "Amt_fuer_Geoinformation_und_Bodenordnung/Stadtgrundkarte/GeoPackage/"
       "DSGK2025mH_GPKG25833_7837_NON_TILED.zip")
ROH = config.RAW_DIR / "dsgk"
ZIEL = config.INTERIM_DIR / "dsgk"

# Name der Ausgabe: (Ebene im GeoPackage, Spalte mit der Art, Werteliste dazu)
EBENEN = {
    "gebaeude": ("GK_Gebaeude", "gebaeudefunktion", "GK_Gebaeudefunktion_Leipzig_tbl"),
    "verkehrsanlage": ("GK_Strassenverkehrsanlage", "art", "GK_Art_Strassenverkehrsanlage_tbl"),
    "strasse": ("GK_Strasse", "widmung", "GK_Widmung_Strasse_tbl"),
    "weg": ("GK_WegPfadSteig", "befestigung", "GK_Befestigung_WegPfadSteig_tbl"),
    "vegetation": ("GK_Vegetationsmerkmal_f", "bewuchs", "GK_Bewuchs_Vegetationsmerkmal_f_tbl"),
    "baum": ("GK_Vegetationsmerkmal_p", "bewuchs", "GK_Bewuchs_Vegetationsmerkmal_p_tbl"),
    "freizeit": ("GK_SportFreizeitUndErholungsflaeche_f", "funktion",
                 "GK_Funktion_SportFreizeitUndErholungsflaeche_f_tbl"),
    "gewaesser": ("GK_Gewaesser", "funktion", "GK_Funktion_Gewaesser_tbl"),
    "bahn": ("GK_Bahnverkehrsanlage_f", "art", "GK_Art_Bahnverkehrsanlage_f_tbl"),
}
ZUSATZ = {"baum": ["kronendurchmesser", "baumhoehe"]}  # bei Einzelbäumen auch die Krone behalten


def _geopackage():
    """GeoPackage auspacken (ZIP vorher laden, falls es fehlt)."""
    gpkg = ROH / "dsgk.gpkg"
    if gpkg.exists():
        return gpkg
    archiv = ROH / "dsgk_gpkg.zip"
    if not archiv.exists():
        ROH.mkdir(parents=True, exist_ok=True)
        with requests.get(URL, stream=True, timeout=120) as antwort, open(archiv, "wb") as datei:
            antwort.raise_for_status()
            for stueck in antwort.iter_content(1 << 20):
                datei.write(stueck)
    with zipfile.ZipFile(archiv) as z:
        name = next(n for n in z.namelist() if n.endswith(".gpkg"))
        with z.open(name) as quelle, open(gpkg, "wb") as ziel:
            while stueck := quelle.read(1 << 24):
                ziel.write(stueck)
    return gpkg


def _werteliste(gpkg, tabelle: str) -> dict:
    df = pyogrio.read_dataframe(gpkg, layer=tabelle)
    code, text = df.columns[-2], df.columns[-1]
    return dict(zip(df[code].astype(str), df[text]))


@functools.cache  # jede Ebene nur einmal lesen, auch wenn viele Kacheln sie brauchen
def ebene(name: str) -> gpd.GeoDataFrame:
    return gpd.read_parquet(ZIEL / f"{name}.parquet")


def main() -> None:
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    gpkg = _geopackage()
    ZIEL.mkdir(parents=True, exist_ok=True)
    for name, (layer, spalte, tabelle) in EBENEN.items():
        spalten = [spalte] + ZUSATZ.get(name, [])
        df = pyogrio.read_dataframe(gpkg, layer=layer, columns=spalten)
        df[spalte] = df[spalte].astype(str).map(_werteliste(gpkg, tabelle)).fillna("unbekannt")
        df = df.rename(columns={spalte: "art"})
        df["geometry"] = shapely.force_2d(df.geometry.values)
        df = df[~df.geometry.is_empty & df.geometry.notna()].set_crs(config.CRS, allow_override=True)
        pfad = ZIEL / f"{name}.parquet"
        df.to_parquet(pfad, compression="zstd")
        print(f"{name:15s} {len(df):>7} Objekte  {pfad.stat().st_size / 1e6:5.1f} MB  "
              f"häufigste Arten: {', '.join(df['art'].value_counts().index[:3])}")
    gpkg.unlink()  # 2,1 GB, alles Nötige steht jetzt in den Parquet-Dateien


if __name__ == "__main__":
    main()
