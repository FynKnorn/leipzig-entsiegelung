"""Schritt 5: Ganz Leipzig. Das Modell aus Lauf 2 rechnet alle 116 Kacheln.

Teil a läuft auf Kaggle: notebooks/5.0-leipzig-kaggle.ipynb holt Kachel für Kachel Luftbild und
Höhen bei GeoSN, sagt die Klassen vorher und löscht die Luftbilder gleich wieder. Zusammen wären
es rund 45 GB, so viel Platz gibt es auf Kaggle nicht. Übrig bleiben je Kachel die Klassenkarte
(20 cm, rund 3–4 MB) und die Höhe über dem Boden (1 m), aus der später die Baumkronen kommen.

    python -m entsiegelung.stadt paket     # ZIP (Code, Modell, Prüfpunkte) und Notebook für Kaggle
"""

import sys
import time
from pathlib import Path

from entsiegelung import config, unet

MODELL = config.ROOT / "models" / "unet-2" / "modell.pt"
NOTEBOOK = config.ROOT / "notebooks" / "5.0-leipzig-kaggle.ipynb"
# Probelauf: eine Testkachel aus Schritt 4 (muss dasselbe ergeben) und eine neue im Auwald
PROBE = ["3125692", "3145686"]


def vorhersagen(netz, norm_werte: tuple, ziel: Path, kacheln: list) -> list:
    """Klassenkarte und Höhe je Kachel nach ziel; was dort schon liegt, wird übersprungen.

    Klappt das Laden einer Kachel dreimal nicht, geht es mit der nächsten weiter. Scheitern drei
    Kacheln hintereinander, ist wohl der GeoSN-Server weg; dann hört die Schleife auf, statt
    stundenlang GPU-Zeit zu verbrauchen. Zurück kommen die Kacheln, die fehlen; dann die Zelle
    später einfach noch einmal laufen lassen.
    """
    schon = {p.stem for p in (ziel / "vorhersage").glob("*.tif")}
    offen = [k for k in kacheln if k not in schon]
    fehlt, start = [], time.time()
    for i, kachel in enumerate(offen, 1):
        for versuch in range(3):
            try:
                bild = unet.stapel(kachel, aufraeumen=True)
                break
            except Exception as fehler:  # meist ein abgebrochener Download bei GeoSN
                print(f"  {kachel}: {fehler}, neuer Versuch in einer Minute", flush=True)
                time.sleep(60)
        else:
            fehlt.append(kachel)
            if i >= 3 and fehlt[-3:] == offen[i - 3:i]:
                print("GeoSN antwortet nicht, Abbruch. Später noch einmal laufen lassen.")
                fehlt += offen[i:]
                break
            continue
        unet.hoehe_schreiben(kachel, bild[4, ::5, ::5], ziel / "hoehe")
        unet.karte_schreiben(kachel, unet.karte(netz, bild, norm_werte), ziel / "vorhersage")
        je = (time.time() - start) / i
        print(f"{i}/{len(offen)} {kachel} fertig, {je:.0f} s je Kachel, "
              f"noch etwa {(len(offen) - i) * je / 60:.0f} min", flush=True)
    if fehlt:
        print("Fehlen noch:", fehlt)
    return fehlt


def main(argv: list[str]) -> None:
    befehl = argv[0] if argv else "paket"
    if befehl == "paket":
        unet.paket("kaggle-leipzig.zip", NOTEBOOK, mit=[MODELL])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
