"""Pfade und feste Einstellungen an einer Stelle."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Auf Kaggle liegen die Daten in einem beschreibbaren Ordner außerhalb des Pakets
DATA_DIR = Path(os.environ.get("ENTSIEGELUNG_DATEN", ROOT / "data"))
RAW_DIR = DATA_DIR / "raw"          # unverändert heruntergeladen
INTERIM_DIR = DATA_DIR / "interim"  # Zwischenstände
RESULTS_DIR = ROOT / "results"
FIGURES_DIR = RESULTS_DIR / "figures"
TABLES_DIR = RESULTS_DIR / "tables"

# Koordinatensystem aller Geodaten: UTM Zone 33N (ETRS89), wie die Luftbilder aus Sachsen
CRS = "EPSG:25833"

# Klassennummern in den Label-Dateien (0 = unklar, wird beim Training ignoriert)
KLASSEN = ["unklar", "gebaeude", "versiegelt", "teilversiegelt", "gruen", "boden", "baum", "wasser"]

# Amtlicher Gemeindeschlüssel der Stadt Leipzig
AGS_LEIPZIG = "14713000"

# Probekachel für Schritt 1: Südvorstadt und Zentrum-Süd (2 × 2 km, untere linke Ecke in km)
PROBEKACHEL = "3165688"

# Schritt 2: Kacheln für Labels, je eine Mischung aus Stadttypen. Testkacheln teilen keine Kante
# mit einer Trainingskachel, damit die Prüfung räumlich getrennt ist (nur Ecken berühren sich).
TRAINING = {
    "3165688": "Südvorstadt, Zentrum-Süd: Gründerzeit, Park",
    "3165690": "Zentrum, Zentrum-West: Innenstadt",
    "3105688": "Schönau, Grünau-Mitte: Plattenbau",
    "3125688": "Kleinzschocher, Neulindenau, Plagwitz: Gewerbe, Kanal, Brachen",
    "3165694": "Gohlis-Nord, Eutritzsch: Villen, Gartenstadt",
    "3185696": "Seehausen, Wiederitzsch, Mockau-Nord: Messe, Gewerbe, Felder",
    "3225690": "Paunsdorf, Engelsdorf, Mölkau: Einkaufszentrum, Platte, Eigenheime",
    "3105696": "Lützschena-Stahmeln: Dorf, Felder, Auwald",
}
TEST = {
    "3185686": "Probstheida, Marienbrunn, Lößnig: Platte, Gartenstadt, Friedhof",
    "3125692": "Leutzsch, Wahren: Altbau, Gewerbe, Auwald, Kleingärten",
    "3205692": "Schönefeld-Ost, Schönefeld-Abtnaundorf: Platte, Gewerbe",
    "3225686": "Holzhausen: Eigenheime, Dorfkern, Felder",
}
