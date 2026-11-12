"""Pfade und feste Einstellungen an einer Stelle."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"          # unverändert heruntergeladen
INTERIM_DIR = DATA_DIR / "interim"  # Zwischenstände
RESULTS_DIR = ROOT / "results"
FIGURES_DIR = RESULTS_DIR / "figures"
TABLES_DIR = RESULTS_DIR / "tables"

# Koordinatensystem aller Geodaten: UTM Zone 33N (ETRS89), wie die Luftbilder aus Sachsen
CRS = "EPSG:25833"

# Amtlicher Gemeindeschlüssel der Stadt Leipzig
AGS_LEIPZIG = "14713000"

# Probekachel für Schritt 1: Südvorstadt und Zentrum-Süd (2 × 2 km, untere linke Ecke in km)
PROBEKACHEL = "3165688"
