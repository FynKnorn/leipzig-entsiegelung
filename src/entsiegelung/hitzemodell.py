"""Schritt 6b: Was heizt, was kühlt? Ein Hitzemodell aus Bodenbedeckung und Landsat.

Je 100-m-Feld (so fein misst das Wärmeband von Landsat wirklich) erklärt das Modell die mittlere
Abweichung der Oberflächentemperatur vom Stadt-Median (Schritt 6a) durch die Bodenbedeckung aus
Schritt 5: Anteile von Gebäuden, Asphalt und Pflaster, Schotter, Rasen, offenem Boden, Bäumen,
Wasser und Baumkronen, im Feld selbst und im Umkreis (7 × 7 Felder, also 700 m Kantenlänge).

Zwei Modelle, beide räumlich getrennt geprüft (ganze 2-km-Kacheln zurückgehalten):
- linear: jede Fläche hat ihre typische Temperatur, ein Feld ist die Mischung; leicht zu erklären
- Gradient Boosting: darf Schwellen und Wechselwirkungen lernen; Gegenprobe

Szenarien: Wie ändert sich die Oberflächentemperatur, wenn auf einem Feld 1.000 m² Asphalt zu
Rasen werden (entsiegeln), dazu Bäume wachsen (entsiegeln und pflanzen) oder nur Bäume über dem
Asphalt stehen (pflanzen)?

    python -m entsiegelung.hitzemodell     # Modell, Prüfung, Szenarien, Abbildung (rund 1 min)
"""

import sys

import numpy as np
import pandas as pd
import rasterio
from scipy.ndimage import uniform_filter
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import LinearRegression
from sklearn.model_selection import GroupKFold

from entsiegelung import bedeckung, config, hitze

FELD = 10                    # 10 × 10 Zellen à 10 m = ein 100-m-Feld
UMKREIS = 7                  # Felder je Seite für den Umkreis
KACHEL = 2000                # Meter; räumlich getrennte Prüfung nach GeoSN-Kacheln
FALTEN = 5
BODEN = ["gebaeude", "versiegelt", "teilversiegelt", "gruen", "boden", "baum", "wasser"]
FELD_MERKMALE = BODEN + ["baumkrone"]
UMKREIS_MERKMALE = [f"umkreis_{k}" for k in FELD_MERKMALE if k != "gruen"]  # Rasen ist Bezug
MERKMALE = FELD_MERKMALE + UMKREIS_MERKMALE
TABELLE = config.TABLES_DIR / "hitzemodell.csv"
SZENARIO_TABELLE = config.TABLES_DIR / "hitzemodell_szenarien.csv"
FLAECHE = 0.1                # 1.000 m² sind 10 % eines 100-m-Feldes

# Szenarien: Änderung der Anteile auf einem Feld (Boden bleibt in Summe 100 %)
SZENARIEN = {
    "entsiegeln": {"versiegelt": -FLAECHE, "gruen": +FLAECHE},
    "entsiegeln und pflanzen": {"versiegelt": -FLAECHE, "gruen": +FLAECHE, "baumkrone": +FLAECHE},
    "Bäume über Asphalt": {"baumkrone": +FLAECHE},
}


def _block(x: np.ndarray) -> np.ndarray:
    """Mittel über 10 × 10 Zellen, NaN zählt nicht mit."""
    h, w = x.shape[-2:]
    b = x.reshape(*x.shape[:-2], h // FELD, FELD, w // FELD, FELD)
    with np.errstate(invalid="ignore"):
        return np.nanmean(b, axis=(-3, -1))


def felder() -> pd.DataFrame:
    """Eine Zeile je 100-m-Feld in Leipzig: Anteile (0–1), Umkreis, gemessene Abweichung in °C."""
    with rasterio.open(bedeckung.ANTEILE) as r:
        a = r.read().astype("float32")
        namen = list(r.descriptions)
        g = {"crs": r.crs, "transform": r.transform, "width": r.width, "height": r.height}
    with rasterio.open(hitze.KARTE) as r:
        t = r.read(1)
    gueltig = a[0] != 255
    a[:, ~gueltig] = np.nan
    a /= 100
    stadt = hitze.stadtmaske(g)
    anteile = {k: _block(a[namen.index(k)]) for k in FELD_MERKMALE}
    ok = (_block(gueltig.astype("float32")) >= 0.9) & (_block(stadt.astype("float32")) >= 0.5) & \
         (_block(np.isfinite(t).astype("float32")) >= 0.8)
    tab = pd.DataFrame({k: v[ok] for k, v in anteile.items()})
    for k, v in anteile.items():
        if f"umkreis_{k}" in UMKREIS_MERKMALE:
            tab[f"umkreis_{k}"] = _umkreis(v, ok)[ok]
    tab["abweichung_c"] = _block(t)[ok]
    zeile, spalte = np.nonzero(ok)
    x0, y0 = g["transform"].c, g["transform"].f
    tab["x"] = x0 + (spalte + 0.5) * FELD * 10
    tab["y"] = y0 - (zeile + 0.5) * FELD * 10
    tab["kachel"] = (tab["x"] // KACHEL).astype(int) * 1000 + (tab["y"] // KACHEL).astype(int)
    return tab


def _umkreis(v: np.ndarray, ok: np.ndarray) -> np.ndarray:
    """Mittel über 7 × 7 Felder, nur über gültige Felder."""
    w = (ok & np.isfinite(v)).astype("float32")
    s = uniform_filter(np.where(w > 0, v, 0), UMKREIS, mode="constant")
    n = uniform_filter(w, UMKREIS, mode="constant")
    with np.errstate(invalid="ignore", divide="ignore"):
        return s / n


def modelle() -> dict:
    return {
        "linear": LinearRegression(fit_intercept=False),  # Bodenanteile summieren sich zu 1
        "boosting": HistGradientBoostingRegressor(max_iter=400, learning_rate=0.05,
                                                  min_samples_leaf=40, random_state=0),
    }


def pruefen(tab: pd.DataFrame) -> pd.DataFrame:
    """Räumlich getrennte Kreuzvalidierung: Vorhersage für jede Kachel aus Modellen ohne sie."""
    X, y = tab[MERKMALE].to_numpy(), tab["abweichung_c"].to_numpy()
    tab = tab.copy()
    for name, modell in modelle().items():
        tab[f"vorhersage_{name}"] = np.nan
        for lern, test in GroupKFold(FALTEN).split(X, y, tab["kachel"]):
            modell.fit(X[lern], y[lern])
            tab.iloc[test, tab.columns.get_loc(f"vorhersage_{name}")] = modell.predict(X[test])
    return tab


def guete(tab: pd.DataFrame) -> pd.DataFrame:
    y = tab["abweichung_c"]
    zeilen = [{"modell": "Mittelwert", "r2": 0.0, "mae_c": (y - y.mean()).abs().mean()}]
    for name in modelle():
        f = y - tab[f"vorhersage_{name}"]
        zeilen.append({"modell": name, "r2": 1 - (f ** 2).sum() / ((y - y.mean()) ** 2).sum(),
                       "mae_c": f.abs().mean()})
    return pd.DataFrame(zeilen).round(3)


def _veraendert(tab: pd.DataFrame, aenderung: dict) -> pd.DataFrame:
    """Dieselben Felder nach der Änderung; der Umkreis ändert sich um ein 49stel mit."""
    neu = tab.copy()
    for k, d in aenderung.items():
        neu[k] = neu[k] + d
        if f"umkreis_{k}" in neu:
            neu[f"umkreis_{k}"] = neu[f"umkreis_{k}"] + d / UMKREIS ** 2
    return neu


def szenarien(tab: pd.DataFrame) -> pd.DataFrame:
    """Abkühlung je Szenario auf Feldern, wo es geht (mindestens 1.000 m² Asphalt, wenig Krone).

    feld_c: Änderung auf dem Feld selbst; umkreis_c: Summe der Änderung auf den 48 Nachbarfeldern
    (nur linear, dort exakt: 48 × Koeffizient × Änderung / 49).
    """
    X = tab[MERKMALE]
    passend = (tab["versiegelt"] >= FLAECHE) & (tab["baumkrone"] <= 1 - FLAECHE)
    fit = {n: m.fit(X.to_numpy(), tab["abweichung_c"].to_numpy()) for n, m in modelle().items()}
    lin = pd.Series(fit["linear"].coef_, index=MERKMALE)
    zeilen = []
    for name, aenderung in SZENARIEN.items():
        vorher, nachher = X[passend], _veraendert(tab, aenderung)[MERKMALE][passend]
        zeile = {"szenario": name, "felder": int(passend.sum())}
        for n, m in fit.items():
            zeile[f"feld_{n}_c"] = float((m.predict(nachher.to_numpy()) - m.predict(vorher.to_numpy())).mean())
        zeile["umkreis_linear_c"] = sum(lin.get(f"umkreis_{k}", 0) * d for k, d in aenderung.items()) \
            * (UMKREIS ** 2 - 1) / UMKREIS ** 2
        zeilen.append(zeile)
    return pd.DataFrame(zeilen).round(3), lin


# Flächen fürs Bild: Name, Anteile eines Feldes ganz aus dieser Fläche, Farbe aus plots.KLASSEN
FLAECHEN = [
    ("Dächer", {"gebaeude": 1}, "gebaeude"),
    ("Schotter, Gleisbett", {"teilversiegelt": 1}, "teilversiegelt"),
    ("Asphalt, Pflaster", {"versiegelt": 1}, "versiegelt"),
    ("Rasen, Wiese", {"gruen": 1}, "gruen"),
    ("offener Boden", {"boden": 1}, "boden"),
    ("Asphalt unter Bäumen", {"versiegelt": 1, "baumkrone": 1}, "baum"),
    ("Rasen unter Bäumen", {"gruen": 1, "baumkrone": 1}, "baum"),
    ("Wasser", {"wasser": 1}, "wasser"),
]
NAMEN = {"entsiegeln": "Entsiegeln:\nAsphalt wird Rasen",
         "entsiegeln und pflanzen": "Entsiegeln und pflanzen:\nRasen mit Bäumen",
         "Bäume über Asphalt": "Nur pflanzen:\nBäume über dem Asphalt"}


def bild_zeichnen(tab: pd.DataFrame, g: pd.DataFrame, sz: pd.DataFrame, lin: pd.Series) -> "Path":
    """Links: wie warm ein Feld ganz aus einer Fläche wäre. Rechts: was 1.000 m² bringen."""
    import matplotlib.pyplot as plt

    from entsiegelung import plots

    # ein Feld ganz aus einer Fläche, Umkreis wie im Mittel der Stadt
    umkreis = float(sum(lin[k] * tab[k].mean() for k in UMKREIS_MERKMALE))
    werte = [umkreis + sum(lin[k] * v for k, v in a.items()) for _, a, _ in FLAECHEN]
    lin_g, boost_g = g.set_index("modell").loc["linear"], g.set_index("modell").loc["boosting"]
    pflanzen = sz.set_index("szenario").loc["entsiegeln und pflanzen"]

    plots.use_style()
    fig = plt.figure(figsize=(11, 7.6))
    kopf = plots.title_block(
        fig, "Schritt 6 · Hitzemodell",
        f"1.000 m² Asphalt raus, Rasen und Bäume rein: Das 100-m-Feld wird mittags "
        f"{plots.de(-pflanzen['feld_linear_c'], 1)} Grad kühler",
        "Das Modell erklärt die Hitzekarte je 100-m-Feld aus der Bodenbedeckung von Schritt 5. Links: "
        "Wie warm ein Feld ganz aus einer Fläche wäre, verglichen mit dem Stadt-Median. Rechts: Was "
        "1.000 m² (etwa 40 Stellplätze) auf einem Feld bringen, im Mittel über alle Felder mit so viel "
        "Asphalt. Balken: lineares Modell, Punkt: Gradient Boosting als Gegenprobe. Oberfläche, nicht Luft.",
        width=92)
    plots.tiles(fig, [
        (f"{plots.de(lin_g['r2'] * 100)} %", "der Unterschiede erklärt das lineare Modell"),
        (f"{plots.de(boost_g['r2'] * 100)} %", "Gradient Boosting, als Gegenprobe"),
        (f"{plots.de(lin_g['mae_c'], 1)} °C", "mittlerer Fehler je Feld (linear)"),
        (plots.de(len(tab)), "Felder à 100 m, geprüft an fremden Kacheln"),
    ], x0=0.03, y=kopf - 0.02, width=0.94, height=0.085)

    hoehe = kopf - 0.26
    ax = fig.add_axes([0.2, 0.08, 0.3, hoehe])
    y = np.arange(len(FLAECHEN))[::-1]
    ax.barh(y, werte, color=[plots.KLASSEN[f][0] for *_, f in FLAECHEN], height=0.62)
    for yy, w in zip(y, werte):
        zahl = "±0" if abs(w) < 0.05 else ("+" if w > 0 else "−") + plots.de(abs(w), 1)
        ax.text(w + (0.25 if w >= 0 else -0.25), yy, zahl,
                va="center", ha="left" if w >= 0 else "right", fontsize=9, fontweight=600)
    ax.set_yticks(y, [n for n, *_ in FLAECHEN], fontsize=9.5)
    ax.axvline(0, color=plots.AXIS, linewidth=1)
    ax.set_xlim(-9, 7)
    ax.set_xticks([-8, -4, 0, 4])
    ax.set_xticklabels(["−8", "−4", "0", "+4 °C"], fontsize=8.5, color=plots.SECONDARY)
    ax.set_title("Ein Feld ganz aus …", loc="left", fontsize=10.5, fontweight=600, pad=10)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(plots.AXIS)
    ax.tick_params(length=0)

    ax = fig.add_axes([0.62, 0.08, 0.3, hoehe])
    y = np.arange(len(sz))[::-1]
    ax.barh(y, sz["feld_linear_c"], color=plots.BLUE, height=0.55)
    ax.scatter(sz["feld_boosting_c"], y, color=plots.INK, s=28, zorder=3)
    for yy, (_, z) in zip(y, sz.iterrows()):
        ax.text(z["feld_linear_c"] - 0.04, yy, "−" + plots.de(-z["feld_linear_c"], 1) + " °C",
                va="center", ha="right", fontsize=9, fontweight=600)
    ax.set_yticks(y, [NAMEN[n] for n in sz["szenario"]], fontsize=9.5)
    ax.yaxis.tick_right()
    ax.axvline(0, color=plots.AXIS, linewidth=1)
    ax.set_xlim(-1.05, 0)
    ax.set_xticks([-1, -0.5, 0])
    ax.set_xticklabels(["−1", "−0,5", "0 °C"], fontsize=8.5, color=plots.SECONDARY)
    ax.set_title("1.000 m² auf einem 100-m-Feld", loc="left", fontsize=10.5, fontweight=600, pad=10)
    for s in ("top", "left", "right"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(plots.AXIS)
    ax.tick_params(length=0)

    fig.text(0.03, 0.012, "Oberflächentemperatur: Landsat 8 und 9, U.S. Geological Survey (gemeinfrei). "
             "Bodenbedeckung: eigenes U-Net auf Luftbildern; " + plots.CREDIT_GEOSN,
             fontsize=6.5, color=plots.MUTED, wrap=True)
    return plots.save(fig, "hitzemodell")


def main(argv: list[str]) -> None:
    if argv:
        sys.exit(__doc__)
    tab = felder()
    print(f"{len(tab):,} Felder à 100 m, Abweichung im Mittel {tab['abweichung_c'].mean():+.2f} °C, "
          f"Spanne {tab['abweichung_c'].quantile(0.01):+.1f} bis {tab['abweichung_c'].quantile(0.99):+.1f} °C")
    tab = pruefen(tab)
    g = guete(tab)
    print(g.to_string(index=False))
    sz, lin = szenarien(tab)
    print("\nLinear, typische Abweichung einer Fläche ganz aus … (°C):")
    print(lin.round(2).to_string())
    print()
    print(sz.to_string(index=False))
    pd.concat([g.assign(art="guete"), lin.rename("koeffizient_c").reset_index()
               .rename(columns={"index": "merkmal"}).assign(art="linear")]).to_csv(TABELLE, index=False)
    sz.to_csv(SZENARIO_TABELLE, index=False)
    print("Abbildung:", bild_zeichnen(tab, g, sz, lin))


if __name__ == "__main__":
    main(sys.argv[1:])
