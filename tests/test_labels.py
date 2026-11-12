import numpy as np

from entsiegelung import labels


def _karte(n, **an):
    leer = {k: np.zeros(n, bool) for k in
            ("gebaeude", "gebaeude_rand", "wasser", "versiegelt", "teilversiegelt", "boden")}
    return {**leer, **{k: np.array(v, bool) for k, v in an.items()}}


def test_schwache_labels():
    """Je Pixel ein Fall: Haus, Straße, Rasen, Nadelbaum, kahler Baum, Rand am Haus, Hof ohne Karte."""
    rot = np.array([40, 120, 40, 30, 70, 120, 120])
    nir = np.array([160, 90, 160, 200, 90, 90, 90])
    hoehe = np.array([15.0, 0, 0, 12, 12, 0, 0])
    karte = _karte(7, gebaeude=[1, 0, 0, 0, 0, 0, 0], gebaeude_rand=[1, 0, 0, 0, 0, 1, 0],
                   versiegelt=[0, 1, 0, 0, 0, 1, 0])
    label = labels.schwach(rot, nir, hoehe, karte, schwelle=0.0, immergruen=0.6)
    assert [labels.KLASSEN[k] for k in label] == [
        "gebaeude", "versiegelt", "gruen", "baum", "unklar", "unklar", "unklar"]
