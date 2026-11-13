"""Schritt 2: Schwache Labels, also eine erste Einteilung des Bodens ohne Handarbeit.

Ein Label sagt je Pixel (20 cm), was am Boden ist. Weil die Luftbilder vom März sind und die
Laubbäume kahl, zählt unter einem kahlen Baum der Boden darunter; „Bäume“ heißt nur: Hier sieht man
den Boden nicht (Nadelbäume, dichte Hecken). Die Baumkronen kommen später aus der Höhe.

Schwach heißt: Ein Pixel bekommt nur dann eine Klasse, wenn Stadtgrundkarte und Luftbild
zusammenpassen. Alles andere bleibt „unklar“ und zählt beim Training nicht. Das Modell soll dann
lernen, wie Asphalt, Rasen oder Dach aussehen, und das auf Höfe, Gewerbeflächen und Brachen
übertragen, über die die Karte nichts sagt.

    Gebäude          Grundriss der Stadtgrundkarte (Rand ±1 m bleibt unklar: Dächer kippen im
                     Luftbild etwas zur Seite)
    Wasser           Gewässer der Stadtgrundkarte, nicht grün
    Bäume            höher als 2,5 m und grüner als 90 % der kahlen Laubbäume (Nadelbaum, Efeu)
    Rasen, Wiese     grün (Infrarot deutlich über der Schwelle aus Schritt 1 und mindestens
                     10 Stufen über Rot; im tiefen Schatten ist das Verhältnis verrauscht)
    versiegelt       nicht grün, auf Straße, Stellplatz, Parkplatz, Platz der Stadtgrundkarte
    teilversiegelt   nicht grün, im Gleisbett
    offener Boden    auf Acker (Stadtgrundkarte oder OpenStreetMap) alles, was nicht klar grün ist
    unklar           alles andere und Werte nahe der Schwelle

    python -m entsiegelung.labels schwach [kachel]    # Label-Datei für eine Kachel schreiben
    python -m entsiegelung.labels alle [neu]          # alle 12 Kacheln (neu: vorhandene überschreiben)
    python -m entsiegelung.labels vorschau [kachel]   # Abbildung: Luftbild neben Label
"""

import sys

import numpy as np
import rasterio
from rasterio import features
from rasterio.enums import Resampling
from rasterio.windows import Window

from entsiegelung import config, dsgk, geosn, osm, probe

KLASSEN = config.KLASSEN  # 0 = unklar, wird beim Training ignoriert
NR = {k: i for i, k in enumerate(KLASSEN)}
RAND = 0.05          # Abstand zur Grün-Schwelle, in dem ein Pixel unklar bleibt
ABSTAND = 10         # Grün nur, wenn Infrarot so viele Stufen über Rot liegt (gegen Schatten)
BLOCK = 2000         # so viele Pixel (400 m) auf einmal, damit der Speicher reicht
ZIEL = config.INTERIM_DIR / "labels" / "schwach"

# Flächen der Stadtgrundkarte: (Ebene, Arten oder None für alle, Puffer in m; negativ = schrumpfen)
VERSIEGELT = [("strasse", None, -0.5),
              ("verkehrsanlage", {"Stellplatz", "Parkplatz", "Platz", "Marktplatz"}, -0.5)]
TEILVERSIEGELT = [("bahn", {"Gleisbett"}, -0.5)]
BODEN = [("vegetation", {"Landwirtschaft, Ackerland, Gruenland"}, -1.0)]


def _flaechen(teile, links, unten, rechts, oben):
    """Umrisse aus der Stadtgrundkarte im Ausschnitt, gepuffert."""
    stuecke = []
    for ebene, arten, puffer in teile:
        df = dsgk.ebene(ebene).cx[links:rechts, unten:oben]
        if arten is not None:
            df = df[df["art"].isin(arten)]
        stuecke += list(df.geometry.buffer(puffer))
    return [g for g in stuecke if not g.is_empty]


def _raster(geometrien, transform, form) -> np.ndarray:
    geometrien = [g for g in geometrien if not g.is_empty]  # kleine Flächen verschwinden beim Schrumpfen
    if not geometrien:
        return np.zeros(form, bool)
    return features.rasterize(geometrien, out_shape=form, transform=transform).astype(bool)


def schwach(rot, nir, hoehe, karte: dict, schwelle: float, immergruen: float) -> np.ndarray:
    """Klassennummer je Pixel aus Luftbild, Höhe und den Masken der Stadtgrundkarte."""
    nd = probe.ndvi(rot, nir)
    gruen, grau, hoch = nd > schwelle + RAND, nd < schwelle - RAND, hoehe > probe.HOCH_M
    gruen &= nir.astype("int16") - rot >= ABSTAND  # im Schatten sind beide klein: unklar
    label = np.zeros(rot.shape, "uint8")
    label[grau & karte["versiegelt"]] = NR["versiegelt"]
    label[grau & karte["teilversiegelt"]] = NR["teilversiegelt"]
    # Auf dem Acker gibt es nur Pflanzen oder Erde: was dort nicht klar grün ist, ist Boden (kahle
    # Äcker liegen im März beim Grünwert oft genau im unsicheren Band um die Schwelle)
    label[~gruen & ~hoch & karte["boden"]] = NR["boden"]
    label[gruen & ~hoch] = NR["gruen"]
    # Hoch und grünlich kann auch ein kahler Laubbaum sein (Rinde schimmert im Infrarot leicht
    # grün): Bäume nur, wenn grüner als fast alle kahlen Laubbäume, sonst bleibt es unklar
    label[hoch & (nd > immergruen)] = NR["baum"]
    label[karte["wasser"] & ~gruen] = NR["wasser"]
    label[karte["gebaeude_rand"]] = NR["unklar"]
    label[karte["gebaeude"]] = NR["gebaeude"]
    return label


def karte(transform, form) -> dict:
    """Alle Masken der Stadtgrundkarte für einen Ausschnitt."""
    links, oben = transform.c, transform.f
    rechts, unten = links + transform.a * form[1], oben + transform.e * form[0]
    box = (links - 5, unten - 5, rechts + 5, oben + 5)
    haeuser = dsgk.ebene("gebaeude").cx[box[0]:box[2], box[1]:box[3]].geometry
    return {
        "gebaeude": _raster(list(haeuser.buffer(-1.0)), transform, form),
        "gebaeude_rand": _raster(list(haeuser.buffer(1.0)), transform, form),
        "wasser": _raster(_flaechen([("gewaesser", None, -1.0)], *box), transform, form),
        "versiegelt": _raster(_flaechen(VERSIEGELT, *box), transform, form),
        "teilversiegelt": _raster(_flaechen(TEILVERSIEGELT, *box), transform, form),
        "boden": _raster(_flaechen(BODEN, *box)
                         + list(osm.acker().cx[box[0]:box[2], box[1]:box[3]].geometry.buffer(-1.0)),
                         transform, form),
    }


def schwellen_der_kachel(kachel: str) -> tuple[float, float]:
    """Zwei Schwellen fürs Infrarot, beide an der Stadtgrundkarte dieser Kachel geeicht:
    Grün (wie in Schritt 1) und immergrün = grüner als 90 % der kahlen Laubbäume (Einzelbäume
    der Karte, an denen das Höhenmodell eine Krone sieht). Im März sind Nadelbäume im Median
    0,19, Laubbäume 0,07 (Probekachel)."""
    meter, hoehe, _, masken, _ = probe.laden(kachel, (0, 0, 1))
    nd = probe.ndvi(meter[0], meter[3])
    schwelle = probe.eichen(nd, hoehe, masken)[0]
    with rasterio.open(geosn.tif_im_zip(geosn.laden("dom", kachel))) as dom:
        t, links, unten, rechts, oben = dom.transform, *dom.bounds
    laub = dsgk.ebene("baum").cx[links:rechts, unten:oben]
    laub = laub[laub["art"] == "Laubbaum, einzeln aufgemessen"]
    spalte, zeile = ~t * (laub.geometry.x.values, laub.geometry.y.values)
    zeile, spalte = zeile.astype(int).clip(0, nd.shape[0] - 1), spalte.astype(int).clip(0, nd.shape[1] - 1)
    krone = hoehe[zeile, spalte] > probe.HOCH_M
    immergruen = float(np.percentile(nd[zeile, spalte][krone], 90)) if krone.sum() >= 30 else 0.2
    return schwelle, round(max(immergruen, schwelle + RAND), 2)


def kachel_schreiben(kachel: str = config.PROBEKACHEL) -> tuple:
    """Label-Datei (GeoTIFF, eine Zahl je Pixel) für eine ganze Kachel, Block für Block."""
    schwelle, immergruen = schwellen_der_kachel(kachel)
    ZIEL.mkdir(parents=True, exist_ok=True)
    pfad = ZIEL / f"{kachel}.tif"
    with rasterio.open(geosn.tif_im_zip(geosn.laden("dop", kachel))) as dop, \
            rasterio.open(geosn.tif_im_zip(geosn.laden("dom", kachel))) as dom, \
            rasterio.open(geosn.tif_im_zip(geosn.laden("dgm", kachel))) as dgm:
        hoehe = dom.read(1) - dgm.read(1)  # 1 m je Pixel, eine Zelle = 5 × 5 Luftbild-Pixel
        profil = dict(driver="GTiff", width=dop.width, height=dop.height, count=1, dtype="uint8",
                      crs=dop.crs, transform=dop.transform, compress="deflate", tiled=True,
                      blockxsize=512, blockysize=512, nodata=None)
        zaehler = np.zeros(len(KLASSEN), "int64")
        with rasterio.open(pfad, "w", **profil) as aus:
            for y in range(0, dop.height, BLOCK):
                for x in range(0, dop.width, BLOCK):
                    fenster = Window(x, y, min(BLOCK, dop.width - x), min(BLOCK, dop.height - y))
                    bild = dop.read([1, 4], window=fenster)
                    h = np.kron(hoehe[y // 5:(y + fenster.height) // 5,
                                      x // 5:(x + fenster.width) // 5], np.ones((5, 5), "float32"))
                    masken = karte(dop.window_transform(fenster), bild.shape[1:])
                    label = schwach(bild[0], bild[1], h, masken, schwelle, immergruen)
                    aus.write(label, 1, window=fenster)
                    zaehler += np.bincount(label.ravel(), minlength=len(KLASSEN))
    anteile = zaehler / zaehler.sum()
    print(f"{kachel}: Schwellen grün {schwelle}, immergrün {immergruen}, " +
          ", ".join(f"{k} {a:.1%}" for k, a in zip(KLASSEN, anteile)))
    return pfad, schwelle, immergruen


def main(argv: list[str]) -> None:
    befehl = argv[0] if argv else "schwach"
    kachel = argv[1] if len(argv) > 1 else config.PROBEKACHEL
    if befehl == "schwach":
        kachel_schreiben(kachel)
    elif befehl == "alle":  # alle Kacheln aus config.TRAINING und config.TEST laden und rechnen
        for k in {**config.TRAINING, **config.TEST}:
            if "neu" in argv[1:] or not (ZIEL / f"{k}.tif").exists():
                kachel_schreiben(k)
    elif befehl == "vorschau":
        from entsiegelung import labelbilder
        labelbilder.vorschau(kachel)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
