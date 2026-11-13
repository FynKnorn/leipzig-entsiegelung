import pandas as pd
import pytest

from entsiegelung import messlatte


def test_wilson_umschliesst_trefferquote():
    unten, oben = messlatte.wilson(247, 282)
    assert unten < 247 / 282 < oben
    assert unten == pytest.approx(0.832, abs=0.002) and oben == pytest.approx(0.909, abs=0.002)


def test_auswerten_zaehlt_baum_ueber_asphalt_als_fehler():
    tab = pd.DataFrame({"id": ["a", "b", "c", "d"], "satz": "test", "kachel": "1",
                        "hand": ["versiegelt", "versiegelt", "gruen", "weiss_nicht"],
                        "regel": ["grau", "baum", "baum", "grau"]})
    k = messlatte.auswerten(tab)
    assert k["n"] == 3  # „weiß nicht“ zählt nicht
    assert k["trefferquote"] == pytest.approx(2 / 3)
    assert k["findet_versiegelt"] == 0.5 and k["findet_unversiegelt"] == 1.0
