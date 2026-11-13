import numpy as np
import pandas as pd

from entsiegelung import hitze, hitzemodell


def test_celsius_skala_und_wolken():
    roh = np.array([0, 44000, 44000], dtype="uint16")
    qa = np.array([1, 21824, 21824 | (1 << 3)], dtype="uint16")  # Füllwert, klar, Wolke
    t = hitze.celsius(roh, qa)
    assert np.isnan(t[0]) and np.isnan(t[2])
    assert abs(t[1] - (44000 * 0.00341802 + 149.0 - 273.15)) < 1e-3  # rund 26,2 °C


def test_block_mittel_ohne_nan():
    x = np.full((20, 20), 2.0)
    x[:10, :10] = np.nan
    x[:5, :10] = 4.0
    b = hitzemodell._block(x)
    assert b.shape == (2, 2) and b[0, 0] == 4.0 and b[1, 1] == 2.0


def test_szenario_aendert_umkreis_um_ein_49stel():
    tab = pd.DataFrame({"versiegelt": [0.5], "gruen": [0.2], "baumkrone": [0.1],
                        "umkreis_versiegelt": [0.3], "umkreis_baumkrone": [0.2]})
    neu = hitzemodell._veraendert(tab, hitzemodell.SZENARIEN["entsiegeln und pflanzen"])
    assert np.isclose(neu["versiegelt"][0], 0.4) and np.isclose(neu["gruen"][0], 0.3)
    assert np.isclose(neu["umkreis_versiegelt"][0], 0.3 - 0.1 / 49)
    assert np.isclose(neu["umkreis_baumkrone"][0], 0.2 + 0.1 / 49)
