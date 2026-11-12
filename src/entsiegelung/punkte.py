"""Schritt 2: Punkte-Quiz. Zufällige Punkte anschauen und sagen, was darunter am Boden ist.

So prüft man üblicherweise, wie gut eine Karte aus Luftbildern stimmt: Punkte zufällig verteilen,
jeden von Hand ansehen, daraus Trefferquoten je Klasse. Ein Punkt dauert 2 bis 3 Sekunden.
    Test         300 Punkte, 75 je Testkachel: daran werden Faustregel und Modell bewertet
    Validierung  100 Punkte in den Trainingskacheln: zum Einstellen des Modells, damit der Test
                 dafür nicht verbraucht wird
Rein zufällig verteilt (nur innerhalb der Stadtgrenze), also ohne Vorauswahl: Die Antworten
schätzen nebenbei auch ehrlich, wie viel Boden in den Testkacheln versiegelt ist.

Punkte stehen in references/punkte.csv, Antworten in references/punkte_antworten.csv. Die Seite
läuft als kleiner Server in WSL, Chrome erreicht ihn unter http://localhost:8765.

    python -m entsiegelung.punkte auswahl    # Punkte auslosen (einmal, fester Zufall)
    python -m entsiegelung.punkte            # Quiz starten, dann Chrome öffnen
"""

import csv
import datetime as dt
import functools
import io
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
import shapely
from PIL import Image
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.windows import Window

from entsiegelung import ausmalen, config, geosn, labels, plots

PUNKTE = config.ROOT / "references" / "punkte.csv"
ANTWORTEN = config.ROOT / "references" / "punkte_antworten.csv"
SEITE = Path(__file__).with_name("punkte.html")
PORT = 8765
JE_TESTKACHEL = 75
VALIDIERUNG = 100
RAND = 256  # Pixel Abstand zum Kachelrand, damit um jeden Punkt 100 m Bild passen
# Tasten wie auf der Seite; 0 = weiß nicht (zählt nicht)
TASTEN = {"gebaeude": "1", "versiegelt": "2", "teilversiegelt": "3", "gruen": "4", "boden": "5",
          "baum": "6", "wasser": "7"}


def auswahl(seed: int = 2026) -> pd.DataFrame:
    zufall = np.random.default_rng(seed)
    grenze = ausmalen.stadtgrenze()
    trainings = list(config.TRAINING)
    anzahl = {k: JE_TESTKACHEL for k in config.TEST}
    for i in range(VALIDIERUNG):  # 100 Punkte reihum auf die 8 Trainingskacheln
        anzahl[trainings[i % len(trainings)]] = anzahl.get(trainings[i % len(trainings)], 0) + 1
    zeilen = []
    for kachel, n in anzahl.items():
        with rasterio.open(labels.ZIEL / f"{kachel}.tif") as lab:
            t, breite, hoehe = lab.transform, lab.width, lab.height
        gefunden = 0
        while gefunden < n:
            px, py = (int(v) for v in zufall.integers(RAND, [breite - RAND, hoehe - RAND]))
            x, y = t * (px + 0.5, py + 0.5)
            if grenze.contains(shapely.Point(x, y)):
                zeilen.append({"satz": "test" if kachel in config.TEST else "validierung",
                               "kachel": kachel, "px": px, "py": py,
                               "x": round(x, 1), "y": round(y, 1)})
                gefunden += 1
    df = pd.DataFrame(zeilen).sample(frac=1, random_state=seed).reset_index(drop=True)  # gemischt
    lon, lat = Transformer.from_crs(config.CRS, "EPSG:4326", always_xy=True).transform(
        df["x"].values, df["y"].values)
    df["lat"], df["lon"] = np.round(lat, 6), np.round(lon, 6)
    df.insert(0, "id", [f"p{i + 1:03d}" for i in range(len(df))])
    PUNKTE.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(PUNKTE, index=False)
    print(df.groupby(["satz", "kachel"]).size().to_string())
    return df


# ---------- Server ----------

@functools.lru_cache(maxsize=None)
def _streckung(kachel: str, art: str) -> tuple[float, float]:
    """Helligkeit je Kachel einmal festlegen, damit gleiche Flächen überall gleich aussehen."""
    with rasterio.open(geosn.tif_im_zip(geosn.laden("dop", kachel))) as dop:
        grob = dop.read(_kanaele(art), out_shape=(3, dop.height // 20, dop.width // 20),
                        resampling=Resampling.average)
    unten, oben = np.percentile(grob, [1, 99.5])
    return float(unten), float(oben)


def _kanaele(art: str) -> list[int]:
    return [1, 2, 3] if art == "rgb" else [4, 1, 2]  # Infrarot: Pflanzen erscheinen rot


def bild_png(zeile, art: str, weite: int) -> bytes:
    """Bildausschnitt um den Punkt, weite × weite Pixel (256 = 51 m, 512 = 102 m)."""
    with rasterio.open(geosn.tif_im_zip(geosn.laden("dop", zeile["kachel"]))) as dop:
        fenster = Window(int(zeile["px"]) - weite // 2, int(zeile["py"]) - weite // 2, weite, weite)
        bild = dop.read(_kanaele(art), window=fenster).transpose(1, 2, 0).astype("float32")
    unten, oben = _streckung(zeile["kachel"], art)
    bild = (np.clip((bild - unten) / (oben - unten), 0, 1) * 255).astype("uint8")
    puffer = io.BytesIO()
    Image.fromarray(bild).save(puffer, "PNG")
    return puffer.getvalue()


def antworten_lesen() -> dict:
    if not ANTWORTEN.exists():
        return {}
    with open(ANTWORTEN, newline="") as datei:
        return {z["id"]: z for z in csv.DictReader(datei)}


def antwort_schreiben(punkt: str, klasse: str) -> None:
    alle = antworten_lesen()
    alle[punkt] = {"id": punkt, "klasse": klasse,
                   "zeitpunkt": dt.datetime.now().isoformat(timespec="seconds")}
    with open(ANTWORTEN, "w", newline="") as datei:
        schreiber = csv.DictWriter(datei, ["id", "klasse", "zeitpunkt"])
        schreiber.writeheader()
        schreiber.writerows(sorted(alle.values(), key=lambda z: z["id"]))


class Handler(BaseHTTPRequestHandler):
    punkte: pd.DataFrame = None

    def _senden(self, inhalt: bytes, typ: str, status: int = 200):
        self.send_response(status)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(inhalt)))
        self.send_header("Cache-Control", "no-store" if typ != "image/png" else "max-age=3600")
        self.end_headers()
        self.wfile.write(inhalt)

    def _zeile(self, punkt: str):
        treffer = self.punkte[self.punkte["id"] == punkt]
        return None if treffer.empty else treffer.iloc[0]

    def do_GET(self):
        pfad, _, frage = self.path.partition("?")
        teile = pfad.strip("/").split("/")
        if teile == [""]:
            return self._senden(SEITE.read_bytes(), "text/html; charset=utf-8")
        if teile == ["liste"]:
            antworten = antworten_lesen()
            info = {
                "punkte": [{"id": r["id"], "satz": r["satz"], "kachel": r["kachel"],
                            "lat": r["lat"], "lon": r["lon"],
                            "antwort": antworten.get(r["id"], {}).get("klasse")}
                           for r in self.punkte.to_dict("records")],
                "klassen": [{"name": k, "text": plots.KLASSEN[k][1], "farbe": plots.KLASSEN[k][0],
                             "taste": TASTEN[k]} for k in TASTEN],
                "orte": {**config.TRAINING, **config.TEST}}
            return self._senden(json.dumps(info).encode(), "application/json")
        if len(teile) == 2 and teile[0] in ("rgb", "cir") and (z := self._zeile(teile[1])) is not None:
            weite = 512 if "weite=512" in frage else 256
            return self._senden(bild_png(z, teile[0], weite), "image/png")
        self._senden(b"nicht gefunden", "text/plain", 404)

    def do_POST(self):
        teile = self.path.strip("/").split("/")
        if len(teile) == 2 and teile[0] == "antwort" and self._zeile(teile[1]) is not None:
            klasse = self.rfile.read(int(self.headers["Content-Length"])).decode()
            if klasse in TASTEN or klasse in ("weiss_nicht", ""):
                antwort_schreiben(teile[1], klasse)
                return self._senden(b"ok", "text/plain")
        self._senden(b"fehler", "text/plain", 400)

    def log_message(self, *args):
        pass


def starten() -> None:
    Handler.punkte = pd.read_csv(PUNKTE, dtype={"kachel": str})
    fertig = sum(1 for a in antworten_lesen().values() if a["klasse"])
    print(f"Punkte-Quiz läuft: http://localhost:{PORT}  ({fertig} von {len(Handler.punkte)} beantwortet)")
    print("Beenden mit Strg+C")
    try:
        ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    if sys.argv[1:] == ["auswahl"]:
        auswahl()
    elif not sys.argv[1:]:
        starten()
    else:
        sys.exit(__doc__)
