"""Flächen aus OpenStreetMap, wo die Stadtgrundkarte Lücken hat.

- Äcker (landuse=farmland): Die Stadtgrundkarte kennt in ganz Leipzig nur 18 Ackerflächen,
  deshalb fehlte offener Boden in den schwachen Labels fast ganz, und das U-Net hielt kahle Äcker
  für Wasser (Fehlerbilder in Schritt 4).
- Wasser (natural=water, waterway=riverbank, landuse=reservoir/basin): In der Stadtgrundkarte
  fehlen einzelne Teiche und Becken (Schritt 5b).
- Öffentliches Grün (Parks, Gärten, Spielplätze, Wald, Gebüsch, ohne access=private): Die
  Stadtgrundkarte kennt nur 117 Parks (Schritt 5c, Grünlücken).
- Kandidatenflächen für den Katalog (Schritt 7a): Schul- und Kitagelände, Plätze und
  Fußgängerzonen, Brachen, ebenerdige Parkplätze. Hier bleiben Name und einige Merkmale dabei.
- Für die Auswahl (Schritt 7c): Sportplätze und Laufbahnen, Baustellen, Tiefgaragen.

Lizenz: © OpenStreetMap-Mitwirkende, Open Database License (ODbL).

    python -m entsiegelung.osm acker     # Äcker im Raum Leipzig über die Overpass-API laden
    python -m entsiegelung.osm wasser    # Gewässerflächen ebenso
    python -m entsiegelung.osm gruen     # öffentliches Grün ebenso
    python -m entsiegelung.osm schule    # ebenso: schule, platz, brache, parkplatz, sport,
                                         # baustelle, tiefgarage
"""

import functools
import sys
import time

import geopandas as gpd
import requests
from shapely.geometry import LineString, Polygon
from shapely.ops import polygonize

from entsiegelung import config

# drei Server: der nächste springt ein, wenn der erste überlastet ist (502/504)
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter",
            "https://overpass.kumi.systems/api/interpreter"]
BOX = (51.23, 12.23, 51.45, 12.55)  # Süd, West, Nord, Ost: ganz Leipzig mit Rand
ZIEL = config.RAW_DIR / "osm"
FILTER = {
    "acker": ['["landuse"="farmland"]'],
    "wasser": ['["natural"="water"]', '["waterway"="riverbank"]', '["landuse"~"^(reservoir|basin)$"]'],
    # öffentlich zugängliches Grün, ohne private Gärten (Schritt 5c)
    "gruen": [f + '["access"!~"^(private|no)$"]' for f in (
        '["leisure"~"^(park|garden|nature_reserve|recreation_ground|playground|dog_park)$"]',
        '["landuse"~"^(forest|recreation_ground|village_green)$"]',
        '["natural"~"^(wood|scrub|heath)$"]')],
    # Schritt 7a: Kandidatenflächen
    "schule": ['["amenity"~"^(school|kindergarten)$"]'],
    "platz": ['["place"="square"]', '["highway"="pedestrian"]["area"="yes"]'],
    "brache": ['["landuse"="brownfield"]'],
    "parkplatz": ['["amenity"="parking"]["parking"!~"^(multi-storey|underground|rooftop)$"]'],
    # Schritt 7c: was nicht entsiegelt werden soll oder wo keine großen Bäume wachsen
    "sport": ['["leisure"~"^(pitch|track)$"]'],
    "baustelle": ['["landuse"="construction"]'],
    "tiefgarage": ['["amenity"="parking"]["parking"="underground"]'],
}
MERKMALE = ["name", "amenity", "parking", "access", "place", "highway", "landuse"]  # bleiben erhalten


def _flaechen(element: dict) -> list:
    """Polygone aus einem Weg (geschlossen) oder einer Multipolygon-Relation (äußere Ringe)."""
    if element["type"] == "way":
        punkte = [(p["lon"], p["lat"]) for p in element.get("geometry", [])]
        return [Polygon(punkte)] if len(punkte) >= 4 and punkte[0] == punkte[-1] else []
    linien = [LineString([(p["lon"], p["lat"]) for p in m["geometry"]])
              for m in element.get("members", [])
              if m.get("role") == "outer" and len(m.get("geometry", [])) >= 2]
    return list(polygonize(linien))


def laden(name: str = "acker") -> gpd.GeoDataFrame:
    """Flächen einer Art (siehe FILTER) über die Overpass-API holen und als Parquet ablegen."""
    s, w, n, o = BOX
    teile = "".join(f"{typ}{f}({s},{w},{n},{o});" for f in FILTER[name] for typ in ("way", "relation"))
    abfrage = f"[out:json][timeout:180];({teile});out geom;"
    for versuch, server in enumerate(OVERPASS * 2):
        antwort = requests.post(server, data={"data": abfrage}, timeout=240,
                                headers={"User-Agent": "leipzig-entsiegelung (research script)"})
        if antwort.ok or versuch == 2 * len(OVERPASS) - 1:
            break
        time.sleep(20)
    antwort.raise_for_status()
    zeilen = [{**{m: e.get("tags", {}).get(m) for m in MERKMALE}, "geometry": f}
              for e in antwort.json()["elements"] for f in _flaechen(e)]
    df = gpd.GeoDataFrame(zeilen, geometry="geometry", crs="EPSG:4326").to_crs(config.CRS)
    df = df.dropna(axis=1, how="all")
    df = df[df.is_valid & (df.area > 100)].reset_index(drop=True)
    ZIEL.mkdir(parents=True, exist_ok=True)
    pfad = ZIEL / f"{name}.parquet"
    df.to_parquet(pfad, compression="zstd")
    print(f"{len(df)} Flächen ({name}), {df.area.sum() / 1e6:.1f} km²: {pfad}")
    return df


@functools.cache
def flaechen(name: str) -> gpd.GeoDataFrame:
    pfad = ZIEL / f"{name}.parquet"
    return gpd.read_parquet(pfad) if pfad.exists() else laden(name)


def acker() -> gpd.GeoDataFrame:
    return flaechen("acker")


def wasser() -> gpd.GeoDataFrame:
    return flaechen("wasser")


if __name__ == "__main__":
    laden(sys.argv[1]) if sys.argv[1:] and sys.argv[1] in FILTER else sys.exit(__doc__)
