"""Titelbild des Berichts: die Holzbrücke am Teich im Johannapark, von Wikimedia Commons, auf das
Format des Titelblatts zugeschnitten (gemeinsames Titelblatt der Reihe „Leipzig in Daten“, wie bei
den anderen Berichten).

Das Foto liegt nicht im Repo. Dieses Modul lädt das Original nach data/raw/titelbild/ und schreibt
den Zuschnitt nach results/report/titelbild.jpg (beides nicht im Repo).

Foto: Frank Vincentz, „Leipzig - Johannapark - Teich 08 ies“, Wikimedia Commons, Lizenz CC BY-SA 3.0.
Für den Bericht zugeschnitten; die Nennung steht im Bild, auf Seite 2 und bei den Datenquellen.

    python -m entsiegelung.titelbild
"""

from pathlib import Path

import requests
from PIL import Image, ImageOps

from entsiegelung import config, plots

URL = "https://upload.wikimedia.org/wikipedia/commons/2/29/Leipzig_-_Johannapark_-_Teich_08_ies.jpg"
SEITE = "commons.wikimedia.org/wiki/File:Leipzig_-_Johannapark_-_Teich_08_ies.jpg"
NENNUNG = "Foto: Frank Vincentz, CC BY-SA 3.0, Wikimedia Commons"
AUTOR, TITEL = "Frank Vincentz", "Holzbrücke am Teich im Johannapark"
ORIGINAL = config.RAW_DIR / "titelbild" / "johannapark_bruecke.jpg"
ZIEL = plots.REPORT_DIR / "titelbild.jpg"
SEITENVERHAELTNIS = 1.4  # Bildfläche auf dem Titelblatt: 210 × 150 mm
BREITE = 2400            # Pixel, reicht für den Druck in voller Seitenbreite


def laden() -> Path:
    if not ORIGINAL.exists():
        ORIGINAL.parent.mkdir(parents=True, exist_ok=True)
        antwort = requests.get(URL, headers={"User-Agent": "leipzig-entsiegelung (Studienprojekt)"}, timeout=120)
        if antwort.status_code == 429:
            raise SystemExit("Wikimedia meldet zu viele Abrufe (429). In ein paar Minuten noch einmal versuchen.")
        antwort.raise_for_status()
        ORIGINAL.write_bytes(antwort.content)
    return ORIGINAL


def zuschnitt(bild: Image.Image, anteil_x: float = .5, anteil_y: float = .5) -> Image.Image:
    """Auf das Seitenverhältnis des Titelblatts zuschneiden; die Anteile legen fest, wo der
    Ausschnitt liegt (0 = links bzw. oben, 1 = rechts bzw. unten)."""
    bild = ImageOps.exif_transpose(bild).convert("RGB")  # Drehung aus den Kameradaten anwenden
    w, h = bild.size
    if w / h > SEITENVERHAELTNIS:
        b = int(h * SEITENVERHAELTNIS)
        x0 = int((w - b) * anteil_x)
        bild = bild.crop((x0, 0, x0 + b, h))
    else:
        hh = int(w / SEITENVERHAELTNIS)
        y0 = int((h - hh) * anteil_y)
        bild = bild.crop((0, y0, w, y0 + hh))
    return bild.resize((BREITE, int(BREITE / SEITENVERHAELTNIS)), Image.LANCZOS)


def titelbild() -> Path:
    """Zugeschnittenes Titelbild; wird nur beim ersten Mal erzeugt."""
    if not ZIEL.exists():
        ZIEL.parent.mkdir(parents=True, exist_ok=True)
        zuschnitt(Image.open(laden()), anteil_x=.6).save(ZIEL, quality=90)
    return ZIEL


def main() -> None:
    if ZIEL.exists():
        ZIEL.unlink()  # beim direkten Aufruf immer neu zuschneiden
    print(titelbild().relative_to(config.ROOT))


if __name__ == "__main__":
    main()
