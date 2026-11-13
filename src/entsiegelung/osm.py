"""Flächen aus OpenStreetMap, wo die Stadtgrundkarte Lücken hat.

Bisher nur Äcker (landuse=farmland): Die Stadtgrundkarte kennt in ganz Leipzig nur 18 Ackerflächen,
deshalb fehlte offener Boden in den schwachen Labels fast ganz, und das U-Net hielt kahle Äcker
für Wasser (Fehlerbilder in Schritt 4).

Lizenz: © OpenStreetMap-Mitwirkende, Open Database License (ODbL).

    python -m entsiegelung.osm      # Äcker im Raum Leipzig über die Overpass-API laden
"""

import functools
import sys

import geopandas as gpd
import requests
from shapely.geometry import LineString, Polygon
from shapely.ops import polygonize

from entsiegelung import config

OVERPASS = "https://overpass-api.de/api/interpreter"
BOX = (51.23, 12.23, 51.45, 12.55)  # Süd, West, Nord, Ost: ganz Leipzig mit Rand
ZIEL = config.RAW_DIR / "osm"
ACKER = ZIEL / "acker.parquet"


def _flaechen(element: dict) -> list:
    """Polygone aus einem Weg (geschlossen) oder einer Multipolygon-Relation (äußere Ringe)."""
    if element["type"] == "way":
        punkte = [(p["lon"], p["lat"]) for p in element.get("geometry", [])]
        return [Polygon(punkte)] if len(punkte) >= 4 and punkte[0] == punkte[-1] else []
    linien = [LineString([(p["lon"], p["lat"]) for p in m["geometry"]])
              for m in element.get("members", [])
              if m.get("role") == "outer" and len(m.get("geometry", [])) >= 2]
    return list(polygonize(linien))


def laden() -> gpd.GeoDataFrame:
    """Äcker über die Overpass-API holen und als Parquet ablegen."""
    s, w, n, o = BOX
    abfrage = (f'[out:json][timeout:180];(way["landuse"="farmland"]({s},{w},{n},{o});'
               f'relation["landuse"="farmland"]({s},{w},{n},{o}););out geom;')
    antwort = requests.post(OVERPASS, data={"data": abfrage}, timeout=240,
                            headers={"User-Agent": "leipzig-entsiegelung (research script)"})
    antwort.raise_for_status()
    flaechen = [f for e in antwort.json()["elements"] for f in _flaechen(e)]
    df = gpd.GeoDataFrame(geometry=flaechen, crs="EPSG:4326").to_crs(config.CRS)
    df = df[df.is_valid & (df.area > 100)].reset_index(drop=True)
    ZIEL.mkdir(parents=True, exist_ok=True)
    df.to_parquet(ACKER, compression="zstd")
    print(f"{len(df)} Äcker, {df.area.sum() / 1e6:.1f} km²: {ACKER}")
    return df


@functools.cache
def acker() -> gpd.GeoDataFrame:
    return gpd.read_parquet(ACKER) if ACKER.exists() else laden()


if __name__ == "__main__":
    laden() if not sys.argv[1:] else sys.exit(__doc__)
