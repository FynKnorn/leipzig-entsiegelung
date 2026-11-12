"""Offene Geodaten aus Sachsen (GeoSN) laden: Luftbilder, Höhenmodelle, 3D-Gebäude.

GeoSN verteilt alles in Kacheln von 2 × 2 km über eine öffentliche Cloud. Welche Kacheln zu
Leipzig gehören, steht in der Seite „Batch-Download“ (geodaten.sachsen.de) als Liste je Gemeinde.
Die Dateien bleiben als ZIP liegen; rasterio liest das GeoTIFF direkt aus dem ZIP, so liegt
nichts doppelt auf der Platte.

Lizenz: Datenlizenz Deutschland – Namensnennung – Version 2.0, Quelle: GeoSN.

    python -m entsiegelung.geosn kacheln        # Kachelliste für Leipzig holen
    python -m entsiegelung.geosn probe          # Probekachel laden (Luftbild, DOM, DGM)
"""

import json
import sys
import zipfile
from pathlib import Path

import requests

from entsiegelung import config

BATCH_SEITE = "https://www.geodaten.sachsen.de/batch-download-4719.html"
CLOUD = "https://geocloud.landesvermessung.sachsen.de/public.php/dav/files"
ZIEL = config.RAW_DIR / "geosn"

# Kurzname: Produkt-Schlüssel auf der Batch-Seite
PRODUKTE = {
    "dop": "DOP_RGBI",       # Luftbild 20 cm, 4 Kanäle: Rot, Grün, Blau, nahes Infrarot
    "dom": "DOM1_TIFF_2km",  # Oberflächenmodell 1 m: Höhe von Dächern, Bäumen, Boden
    "dgm": "DGM1_TIFF_2km",  # Geländemodell 1 m: Höhe des nackten Bodens
    "lod2": "LoD2_Shape",    # 3D-Gebäude mit Dachformen
}


def _batch_config() -> dict:
    """Produkte und Kachellisten aus der Batch-Seite lesen (sie stehen dort als JSON)."""
    html = requests.get(BATCH_SEITE, timeout=60, headers={"User-Agent": "Mozilla/5.0"}).text
    teile = {}
    for zeile in html.splitlines():
        zeile = zeile.strip()
        for name in ("products", "mapping"):
            prefix = f"batchConfig.{name}="
            if zeile.startswith(prefix):
                teile[name] = json.loads(zeile[len(prefix):].rstrip(";"))
    return teile


def kacheln(neu: bool = False) -> dict:
    """Je Produkt die Kacheln, die Leipzig berühren, und wie die Datei heißt.

    Die Seite speichert je Gemeinde 1-km-Zellen als Läufe: (Startzelle, Anzahl), Zellnummer =
    Rechtswert in km (3 Ziffern) und Hochwert in km (4 Ziffern), ein Lauf zählt nach Norden.
    Daraus werden die 2-km-Kacheln (Ecken auf geraden km), ohne die, die es nicht gibt.
    """
    cache = ZIEL / "kacheln_leipzig.json"
    if cache.exists() and not neu:
        return json.loads(cache.read_text())
    cfg = _batch_config()
    laeufe = cfg["mapping"][config.AGS_LEIPZIG]["grid_id"]
    zellen = [start + i for start, anzahl in zip(laeufe[::2], laeufe[1::2]) for i in range(anzahl)]
    zweier = sorted({f"{x // 2 * 2}{y // 2 * 2}" for x, y in ((z // 10000, z % 10000) for z in zellen)})
    ergebnis = {}
    for kurz, schluessel in PRODUKTE.items():
        produkt = cfg["products"][schluessel]
        fehlt = set(produkt.get("computed_not_existing", []))
        ergebnis[kurz] = {
            "share": produkt["share_id"],
            "datei": produkt["filename"],
            "kacheln": [k for k in zweier if int(k) not in fehlt],
        }
    ZIEL.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(ergebnis, indent=1))
    return ergebnis


def dateiname(produkt: str, kachel: str) -> str:
    vorlage = kacheln()[produkt]["datei"]
    return (vorlage.replace("$Rechtswert$", kachel[:3]).replace("$Hochwert$", kachel[3:])
            .replace("$Kachelnummer$", kachel))


def laden(produkt: str, kachel: str) -> Path:
    """Eine Kachel als ZIP laden (bleibt liegen, wird nicht noch einmal geladen)."""
    name = dateiname(produkt, kachel)
    pfad = ZIEL / produkt / name
    if pfad.exists():
        return pfad
    pfad.parent.mkdir(parents=True, exist_ok=True)
    url = f"{CLOUD}/{kacheln()[produkt]['share']}/{name}"
    teil = pfad.with_suffix(".teil")
    with requests.get(url, stream=True, timeout=120) as antwort:
        antwort.raise_for_status()
        gesamt = int(antwort.headers.get("Content-Length", 0))
        geladen = 0
        with open(teil, "wb") as datei:
            for stueck in antwort.iter_content(chunk_size=1 << 20):
                datei.write(stueck)
                geladen += len(stueck)
                if gesamt:
                    print(f"\r  {name}: {geladen / gesamt:5.0%} von {gesamt / 1e6:,.0f} MB", end="")
    print()
    teil.rename(pfad)
    return pfad


def tif_im_zip(pfad: Path) -> str:
    """Pfad, unter dem rasterio das GeoTIFF direkt im ZIP öffnet."""
    with zipfile.ZipFile(pfad) as z:
        tif = next(n for n in z.namelist() if n.lower().endswith((".tif", ".tiff")))
    return f"zip://{pfad}!{tif}"


def main(argv: list[str]) -> None:
    befehl = argv[0] if argv else "probe"
    if befehl == "kacheln":
        for produkt, info in kacheln(neu=True).items():
            print(f"{produkt}: {len(info['kacheln'])} Kacheln")
    elif befehl == "probe":
        kachel = argv[1] if len(argv) > 1 else config.PROBEKACHEL
        for produkt in ("dop", "dom", "dgm"):
            print(laden(produkt, kachel))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
