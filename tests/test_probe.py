import numpy as np

from entsiegelung import geosn, probe


def test_ndvi_pflanze_positiv_asphalt_negativ():
    rot = np.array([40, 120])
    nir = np.array([160, 90])  # Pflanze wirft viel Infrarot zurück, Asphalt kaum
    wert = probe.ndvi(rot, nir)
    assert wert[0] > 0.5 and wert[1] < 0


def test_faustregel_reihenfolge():
    """Gebäude schlägt Höhe, Höhe schlägt Farbe, Rest ist grau."""
    rot, nir = np.array([40, 40, 40, 120]), np.array([160, 160, 160, 90])
    hoehe = np.array([10.0, 10.0, 0.0, 0.0])
    gebaeude = np.array([True, False, False, False])
    klasse = probe.faustregel(rot, nir, hoehe, gebaeude, np.zeros(4, bool), schwelle=0.0)
    assert [probe.ORDNUNG[k] for k in klasse] == ["gebaeude", "baum", "gruen", "grau"]


def test_dateiname(monkeypatch):
    monkeypatch.setattr(geosn, "kacheln", lambda: {"dop": {
        "datei": "dop20rgbi_33$Rechtswert$_$Hochwert$_2_sn_tiff.zip", "share": "x", "kacheln": []}})
    assert geosn.dateiname("dop", "3165688") == "dop20rgbi_33316_5688_2_sn_tiff.zip"
