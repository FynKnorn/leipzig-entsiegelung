"""Schritt 7c: Auswahl und 10 Steckbriefe.

Auswahl nach derselben Regel wie bei der Kognitiven Karte: Die Arten sind nicht vergleichbar
(ein Schulhof ist kein Parkplatz), also gibt es kein Ranking über alle Arten. Je Art zwei:
- die stärkste Fläche: der größte Nutzen für Menschen (Grad × Menschen aus Schritt 7b)
- ein Schnellgewinn: der größte Nutzen unter den Flächen bis SCHNELL_M2 entsiegelbar, also
  wenig Umbau für viel Wirkung (je m² gerechnet gewännen winzige Flächen um 250 m²)
Flächen mit Hinweis (Baustelle, Tiefgarage darunter, Schritt 7a) kommen nicht in die Auswahl,
ebenso Flächen, deren Freifläche nicht überwiegend versiegelt ist (unter UEBERWIEGEND %): Dort
wären die versiegelten Teile meist Wege durch Grün, und die abzubauen ist nicht die Idee.

Je Steckbrief eine Markdown-Seite und ein Bild: Luftbild (GeoSN, Kartendienst WMS, März 2025)
und die Bodenbedeckung aus Schritt 5, beide mit dem Umriss. Die Straße kommt von Nominatim
(OpenStreetMap). Luftbilder und Adressen werden zwischengespeichert.

Ergebnis in results/katalog/: katalog.csv (alle Flächen mit Kennzahlen), README.md (die
Steckbriefe als Liste), steckbriefe/<Kürzel>.md und .png

    python -m entsiegelung.steckbriefe
"""

import io
import json
import sys
import time

import geopandas as gpd
import numpy as np
import pandas as pd
import requests

from entsiegelung import bedeckung, config, kandidaten, nutzen

ORDNER = config.RESULTS_DIR / "katalog"
STECKBRIEFE = ORDNER / "steckbriefe"
CACHE = config.INTERIM_DIR / "steckbriefe"
WMS = "https://geodienste.sachsen.de/wms_geosn_dop-rgb/guest"
NOMINATIM = "https://nominatim.openstreetmap.org/reverse"
KOPF = {"User-Agent": "leipzig-entsiegelung (research script)"}

SCHNELL_M2 = 1000
UEBERWIEGEND = kandidaten.UEBERWIEGEND  # Prozent der Freifläche, die versiegelt sein müssen
KRONE_JE_BAUM = 50        # m² Krone eines Stadtbaums nach 20 bis 30 Jahren (etwa 8 m Durchmesser)
RAND = 40                 # Meter um die Fläche im Bild
KUERZEL = {"schule": "S", "platz": "PL", "parkplatz": "PP", "brache": "B", "hof": "H"}
EINZAHL = {"schule": "Schulgelände", "platz": "Platz", "parkplatz": "Parkplatz", "brache": "Brache",
           "hof": "Hof im Blockinneren"}
VORBEHALT = {
    "schule": "Ein Schulhof braucht feste Flächen für Pausen, Sport und die Feuerwehr. Entsiegeln heißt "
              "hier eher Beete, Baumscheiben und wasserdurchlässiges Pflaster als Rasen überall.",
    "platz": "Märkte, Feste und die Feuerwehr brauchen feste Flächen, und unter Plätzen liegen oft "
             "Leitungen. Realistisch sind Baumgruppen und Beete am Rand, nicht der ganze Platz.",
    "parkplatz": "Wem der Parkplatz gehört, steht in keinen offenen Daten; oft sind es Supermärkte oder "
                 "Wohnungsgesellschaften. Stellplätze fallen weg oder werden mit Rasengitter und Bäumen umgebaut.",
    "brache": "Brachen sind oft Bauland. Ob hier gebaut werden soll, zeigen erst die Pläne der Stadt "
              "(Prüfung in Schritt 8).",
    "hof": "Höfe gehören meist privaten Eigentümern; die Stadt kann nur mit Förderung und Beratung helfen. "
           "Mülltonnen, Fahrräder und die Feuerwehrzufahrt brauchen weiter Platz.",
}


def de(x: float, n: int = 0) -> str:
    from entsiegelung import plots
    return plots.de(x, n).replace("-", "−")


def auswaehlen(k: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Je Art die stärkste Fläche und einen Schnellgewinn."""
    k = k.copy()
    k["rang"] = k.groupby("art")["grad_menschen"].rank(ascending=False, method="first").astype(int)
    frei = k[(k["hinweis"] == "") & (k["anteil_versiegelt"] >= UEBERWIEGEND)]
    wahl = []
    for art in kandidaten.ARTEN:
        t = frei[frei["art"] == art]
        stark = t.nlargest(1, "grad_menschen").assign(kuerzel=f"{KUERZEL[art]}1", grund="stark")
        klein = t[(t["entsiegelbar_m2"] <= SCHNELL_M2) & ~t.index.isin(stark.index)]
        schnell = klein.nlargest(1, "grad_menschen").assign(kuerzel=f"{KUERZEL[art]}2", grund="schnell",
                                                    von=len(klein))
        wahl += [stark, schnell]
    return pd.concat(wahl)


def _cache(name: str) -> dict:
    pfad = CACHE / name
    return json.loads(pfad.read_text()) if pfad.exists() else {}


def strasse(lat: float, lon: float) -> str:
    """Straße am Punkt laut Nominatim (höchstens eine Anfrage je Sekunde)."""
    cache = _cache("adressen.json")
    schluessel = f"{lat:.5f},{lon:.5f}"
    if schluessel not in cache:
        r = requests.get(NOMINATIM, params={"lat": lat, "lon": lon, "format": "jsonv2", "zoom": 17,
                                            "addressdetails": 1}, headers=KOPF, timeout=30)
        r.raise_for_status()
        a = r.json().get("address", {})
        cache[schluessel] = a.get("road") or a.get("pedestrian") or a.get("square") or ""
        CACHE.mkdir(parents=True, exist_ok=True)
        (CACHE / "adressen.json").write_text(json.dumps(cache, ensure_ascii=False, indent=1))
        time.sleep(1.1)
    return cache[schluessel]


def _fenster(geom) -> tuple:
    """Quadratischer Ausschnitt um die Fläche, mindestens 200 m."""
    x0, y0, x1, y1 = geom.bounds
    seite = max(x1 - x0, y1 - y0, 200 - 2 * RAND) + 2 * RAND
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return cx - seite / 2, cy - seite / 2, cx + seite / 2, cy + seite / 2


def luftbild(kuerzel: str, fenster: tuple) -> np.ndarray:
    from PIL import Image
    pfad = CACHE / f"luftbild_{kuerzel}_{'_'.join(f'{v:.0f}' for v in fenster)}.jpg"
    if not pfad.exists():
        r = requests.get(WMS, params={
            "SERVICE": "WMS", "REQUEST": "GetMap", "VERSION": "1.3.0", "LAYERS": "sn_dop_020", "STYLES": "",
            "CRS": config.CRS, "BBOX": ",".join(f"{v:.1f}" for v in fenster), "WIDTH": 1200, "HEIGHT": 1200,
            "FORMAT": "image/jpeg"}, headers=KOPF, timeout=60)
        r.raise_for_status()
        CACHE.mkdir(parents=True, exist_ok=True)
        Image.open(io.BytesIO(r.content)).convert("RGB").save(pfad, quality=88)
    return np.asarray(Image.open(pfad))


def bodenbedeckung(fenster: tuple) -> np.ndarray:
    """Klassen im Ausschnitt nach der Wasser-Korrektur aus Schritt 5, in 40 cm (reicht fürs Bild)."""
    x0, y0, x1, y1 = fenster
    breite, hoehe = round((x1 - x0) / 0.2), round((y1 - y0) / 0.2)
    bild = np.zeros((hoehe, breite), np.uint8)
    kacheln = {f"{int(x // 2000) * 2}{int(y // 2000) * 2}" for x in (x0, x1) for y in (y0, y1)}
    for kachel in sorted(kacheln):
        if not (bedeckung.VORHERSAGE / f"{kachel}.tif").exists():
            continue
        klasse, _, _, t = bedeckung.bedeckung(kachel)
        spalte, zeile = round((x0 - t.c) / 0.2), round((t.f - y1) / 0.2)  # Ausschnitt in Kachel-Pixeln
        z0, z1 = max(zeile, 0), min(zeile + hoehe, klasse.shape[0])
        s0, s1 = max(spalte, 0), min(spalte + breite, klasse.shape[1])
        if z0 < z1 and s0 < s1:
            bild[z0 - zeile:z1 - zeile, s0 - spalte:s1 - spalte] = klasse[z0:z1, s0:s1]
    return bild[::2, ::2]


def bild_zeichnen(r: pd.Series, geom) -> "Path":
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    from matplotlib.patches import Patch

    from entsiegelung import plots

    fenster = _fenster(geom)
    ausdehnung = (fenster[0], fenster[2], fenster[1], fenster[3])
    farbe = kandidaten.ARTEN[r["art"]][1]
    plots.use_style()
    fig = plt.figure(figsize=(12, 9.6))
    unten = plots.title_block(
        fig, f"Steckbrief {r['kuerzel']} · {kandidaten.ARTEN[r['art']][0]} · {r['ortsteil']}", r["titel"],
        f"Links das Luftbild vom März 2025, rechts die Bodenbedeckung aus dem Modell (Schritt 5); "
        f"umrandet die Fläche. {r['befund_kurz']}", width=95)
    plots.tiles(fig, [
        (f"{de(r['entsiegelbar_m2'], 0)} m²", "entsiegelbar"),
        (de(r["baeume"]) if r["baeume"] else "–", "neue Bäume, etwa"),
        (f"{de(r['kuehlung_c'], 1)} °C", "im 100-m-Feld, mittags"),
        (de(r["einwohner_300m"]), "Menschen in 300 m"),
        (f"{de(round(r['regen_m3'], -1))} m³", "Regen pro Jahr versickert"),
    ], x0=0.03, y=unten - 0.015, width=0.94, height=0.065)

    oben = unten - 0.11
    groesse = 0.465 * 12 / 9.6   # quadratisch: Breite 0,465 der Abbildung
    umriss = gpd.GeoSeries([geom], crs=config.CRS)
    for i, (titel, bild) in enumerate([("Luftbild", luftbild(r["kuerzel"], fenster)),
                                        ("Bodenbedeckung", bodenbedeckung(fenster))]):
        ax = fig.add_axes([0.03 + i * 0.485, oben - groesse, 0.465, groesse])
        if bild.ndim == 3:
            ax.imshow(bild, extent=ausdehnung)
            umriss.boundary.plot(ax=ax, color="#ffffff", linewidth=3.2)
        else:
            farben = ["#ffffff"] + [plots.KLASSEN[n][0] for n in bedeckung.KLASSEN]
            ax.imshow(bild, cmap=ListedColormap(farben), vmin=0, vmax=7, extent=ausdehnung,
                      interpolation="nearest")
        umriss.boundary.plot(ax=ax, color=farbe if bild.ndim == 2 else plots.INK, linewidth=1.6)
        ax.set_xlabel("")
        ax.set_ylabel("")
        ax.set_xlim(fenster[0], fenster[2])
        ax.set_ylim(fenster[1], fenster[3])
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_aspect("equal")
        for s in ax.spines.values():
            s.set_visible(False)
        ax.set_title(titel, loc="left", fontsize=9.5, color=plots.SECONDARY)
    fig.legend(handles=[Patch(color=plots.KLASSEN[n][0], label=plots.KLASSEN[n][1].split(":")[0])
                        for n in bedeckung.KLASSEN],
               loc="upper right", bbox_to_anchor=(0.985, oben - groesse - 0.008), ncol=7, fontsize=7.5,
               frameon=False, handlelength=1, columnspacing=1)
    fig.text(0.03, oben - groesse - 0.022, f"Ausschnitt {de(fenster[2] - fenster[0])} × {de(fenster[2] - fenster[0])} m",
             fontsize=8, color=plots.SECONDARY)
    fig.text(0.03, oben - groesse - 0.055 if plots.REPORT is None else 0.005, plots.CREDIT_GEOSN + ". Flächen: © OpenStreetMap-Mitwirkende, ODbL, und "
             "Stadtgrundkarte Leipzig, dl-de/by-2-0", fontsize=6.5, color=plots.MUTED)
    if plots.REPORT is not None:
        return plots.save(fig, f"steckbrief_{r['kuerzel']}")
    STECKBRIEFE.mkdir(parents=True, exist_ok=True)
    pfad = STECKBRIEFE / f"{r['kuerzel']}.png"
    fig.savefig(pfad)
    plt.close(fig)
    return pfad


def _texte(r: pd.Series, k: pd.DataFrame) -> dict:
    """Titel, Befund und die Gründe der Auswahl in Worten."""
    frei = r["gemessen_m2"] - r["gebaeude_m2"]
    name = r["name"] if isinstance(r["name"], str) and r["name"] else ""
    titel = name or f"{EINZAHL[r['art']]}{', ' + r['strasse'] if r['strasse'] else ''}"
    befund = (f"{de(frei)} m² ohne Gebäude, davon {de(r['entsiegelbar_m2'])} m² Asphalt, Pflaster oder "
              f"Schotter ({de(r['anteil_versiegelt'])} %); Baumkronen über {de(r['krone_m2'])} m². "
              f"Mittags im Sommer {'+' if r['heiss_c'] >= 0 else ''}{de(r['heiss_c'], 1)} Grad gegenüber dem "
              "Stadt-Median")
    n_art = int((k["art"] == r["art"]).sum())
    if r["grund"] == "stark":
        grund = (f"stärkste Fläche ihrer Art: Rang 1 von {de(n_art)} nach Kühlnutzen "
                 "(ohne Baustellen, Tiefgaragen und Flächen, die nicht überwiegend versiegelt sind)")
    else:
        grund = (f"Schnellgewinn: größter Nutzen unter den {de(r['von'])} Flächen bis {de(SCHNELL_M2)} m² "
                 f"(Rang {de(r['rang'])} von {de(n_art)} nach Nutzen insgesamt)")
    kurz = (f"{de(r['entsiegelbar_m2'])} von {de(frei)} m² sind versiegelt, "
            f"{de(r['heiss_c'], 1).replace('−', 'minus ') if r['heiss_c'] < 0 else '+' + de(r['heiss_c'], 1)} Grad "
            "mittags gegenüber dem Stadt-Median.")
    return {"titel": titel, "befund": befund, "grund_text": grund, "befund_kurz": kurz}


def zeilen(r: pd.Series, link=lambda text, url: f"[{text}]({url})") -> list:
    """Die Zeilen eines Steckbriefs (für die Markdown-Seite und den Bericht)."""
    lat, lon = r["lat"], r["lon"]
    baeume = (f"Platz für etwa {de(r['baeume'])} Bäume, deren Kronen nach 20 bis 30 Jahren die Hälfte der "
              "Freifläche beschatten" if r["baeume"] else "Bäume stehen hier schon genug")
    zeilen = [
        ("Befund", r["befund"]),
        ("Vorschlag", f"{de(r['entsiegelbar_m2'])} m² entsiegeln: Rasen, Beete oder wasserdurchlässiger Belag; {baeume}"),
        ("Kühlung", f"Oberfläche im 100-m-Feld mittags {de(r['kuehlung_c'], 1)} °C; Kühlnutzen "
                    f"{de(r['grad_menschen'])} (Abkühlung mal Einwohner; davon {de(100 * r['anteil_umkreis'])} % "
                    "aus dem unsicheren Umkreis-Anteil)"),
        ("Menschen", f"{de(r['einwohner_300m'])} wohnen in 300 m, davon {de(r['heiss_300m'])} in heißen Zellen "
                     f"(über +3 Grad) und {de(r['luecke_300m'])} ohne Park in 300 m"),
        ("Regen", f"etwa {de(round(r['regen_m3'], -1))} m³ im Jahr versickern statt in den Kanal zu laufen (grob)"),
        ("Warum ausgewählt", r["grund_text"]),
        ("Vorbehalte", VORBEHALT[r["art"]]),
        ("Geprüft", "noch nicht: Schreibtisch-Check mit Straßenfotos und Plänen der Stadt, dann Besuch vor Ort"),
        ("Wo", f"{r['ortsteil']}{', ' + r['strasse'] if r['strasse'] else ''} · "
               + link("OpenStreetMap", f"https://www.openstreetmap.org/?mlat={lat:.5f}&mlon={lon:.5f}#map=18/{lat:.5f}/{lon:.5f}")
               + " · " + link("Straßenfotos (Mapillary)", f"https://www.mapillary.com/app/?lat={lat:.5f}&lng={lon:.5f}&z=17")),
    ]
    return zeilen


def seite(r: pd.Series) -> str:
    tabelle = "\n".join(f"| **{a}** | {b} |" for a, b in zeilen(r))
    return (f"# {r['kuerzel']} · {r['titel']}\n\n"
            f"[Alle Steckbriefe](../README.md) · {kandidaten.ARTEN[r['art']][0]} · `{r['art']}-{r['nr']:04d}`\n\n"
            f"![{r['kuerzel']}: Luftbild und Bodenbedeckung]({r['kuerzel']}.png)\n\n| | |\n|---|---|\n{tabelle}\n")


def liste(w: pd.DataFrame) -> str:
    kopf = ("# Katalog: 10 Steckbriefe\n\n"
            "Je Art die stärkste Fläche (größter Kühlnutzen: Abkühlung mal Einwohner) und ein Schnellgewinn (größter Nutzen "
            f"unter den Flächen bis {de(SCHNELL_M2)} m²). Nur Flächen, die überwiegend versiegelt sind. Die Arten werden nicht gegeneinander gerankt. Alle Flächen mit "
            "Kennzahlen stehen in [katalog.csv](katalog.csv).\n\n"
            "| | Fläche | Ortsteil | entsiegelbar | Menschen in 300 m | Kühlung im Feld | warum |\n"
            "|---|---|---|---:|---:|---:|---|\n")
    zeilen = [f"| [{r['kuerzel']}](steckbriefe/{r['kuerzel']}.md) | {r['titel']} | {r['ortsteil']} | "
              f"{de(r['entsiegelbar_m2'])} m² | {de(r['einwohner_300m'])} | {de(r['kuehlung_c'], 1)} °C | "
              f"{'stärkste' if r['grund'] == 'stark' else 'Schnellgewinn'} |" for _, r in w.iterrows()]
    return kopf + "\n".join(zeilen) + "\n"


def daten() -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    """Alle Flächen des Katalogs und die zehn ausgewählten mit ihren Texten."""
    k = gpd.read_parquet(nutzen.ZIEL)
    k["nr"] = k.groupby("art").cumcount() + 1
    k["baeume"] = (k["neue_krone_m2"] / KRONE_JE_BAUM).round().astype(int)
    punkt = k.representative_point().to_crs("EPSG:4326")
    k["lat"], k["lon"] = punkt.y.round(5), punkt.x.round(5)
    w = auswaehlen(k)
    w["strasse"] = [strasse(r["lat"], r["lon"]) for _, r in w.iterrows()]
    w = w.join(pd.DataFrame([_texte(r, k) for _, r in w.iterrows()], index=w.index))
    return k, w


def main(argv: list[str]) -> None:
    if argv:
        sys.exit(__doc__)
    k, w = daten()
    ORDNER.mkdir(parents=True, exist_ok=True)
    spalten = ["art", "nr", "name", "zusatz", "ortsteil", "hinweis", "lat", "lon", "gemessen_m2", "gebaeude_m2",
               "entsiegelbar_m2", "anteil_versiegelt", "krone_m2", "neue_krone_m2", "baeume", "heiss_c",
               "kuehlung_c", "grad_menschen", "anteil_umkreis", "einwohner_300m", "heiss_300m", "luecke_300m",
               "regen_m3"]
    k.sort_values(["art", "grad_menschen"], ascending=[True, False])[spalten].to_csv(ORDNER / "katalog.csv",
                                                                                   index=False)
    STECKBRIEFE.mkdir(parents=True, exist_ok=True)
    for i, r in w.iterrows():
        (STECKBRIEFE / f"{r['kuerzel']}.md").write_text(seite(r))
        bild_zeichnen(r, k.geometry.loc[i])
        print(f"{r['kuerzel']:4} {r['titel'][:45]:45} {r['ortsteil']:22} {r['entsiegelbar_m2']:8.0f} m² "
              f"{r['einwohner_300m']:6} Menschen {r['kuehlung_c']:5.2f} °C")
    (ORDNER / "README.md").write_text(liste(w))
    print(f"{len(k)} Flächen im Katalog, {(k['hinweis'] != '').sum()} mit Hinweis: {ORDNER}")


if __name__ == "__main__":
    main(sys.argv[1:])
