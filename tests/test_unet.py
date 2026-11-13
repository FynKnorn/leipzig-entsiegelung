import numpy as np
import pandas as pd

from entsiegelung import unet


def test_fenster_decken_kachel_lueckenlos_ab():
    for n, fenster, rand in [(10000, 1024, 128), (1500, 512, 64), (512, 512, 64)]:
        gedeckt = np.zeros(n, int)
        for s in unet._fenster_starts(n, fenster, rand):
            a, b = unet._mitte(s, n, fenster, rand)
            assert 0 <= s and s + fenster <= n
            gedeckt[s + a:s + b] += 1
        assert gedeckt.min() >= 1


def test_trefferquoten_ohne_weiss_nicht():
    hand = pd.Series(["versiegelt", "gruen", "weiss_nicht", "gebaeude"])
    vorh = pd.Series(["teilversiegelt", "gruen", "gruen", "baum"])
    q = unet.trefferquoten(hand, vorh)
    assert q["n"] == 3
    assert q["grob"] == 2 / 3 and q["fein"] == 1 / 3
    assert q["findet_versiegelt"] == 0.5
