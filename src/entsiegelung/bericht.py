"""Schritt 9: Die Ergebnisse als gedruckter Bericht für Leser ohne den Code: A4-Seiten in HTML
und CSS, von Chrome auf der Windows-Seite als PDF gedruckt (wie beim ÖPNV-Projekt).

Roter Faden: Wie Leipzig heute aussieht (Versiegelung, Hitze, Grünlücken) → was hilft
(Hitzemodell) → wo anfangen (Kandidaten, Nutzen, zehn Steckbriefe, 1000 Bäume) → wie sicher das
ist. Jede Überschrift ist schon die Antwort, die Methode steht dort, wo sie gebraucht wird.

Die Abbildungen entstehen dafür ein zweites Mal ohne Kopf und mit größerer Schrift (plots.REPORT,
Ablage results/report/, nicht im Repo; --abbildungen zeichnet sie neu, rund zwei Minuten).
Überschrift, Lesehilfe und Kacheln setzt die Seite selbst. Alle Zahlen kommen aus den Tabellen in
results/tables und results/katalog. Nach dem Drucken meldet eine Prüfung jede Seite, deren Text in
die Fußzeile läuft.

    python -m entsiegelung.bericht "/mnt/c/Users/PC/Desktop/Projekte/Entsiegelung/Entsiegelungspotenziale_Leipzig_2026-11.pdf"
"""

import argparse
import base64
import html
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import geopandas as gpd
import pandas as pd
import rasterio

from entsiegelung import (baeume, bedeckung, config, gruenluecken, hitze, hitzemodell, kandidaten, nutzen,
                          plots, steckbriefe, titelbild, vergleich)

CHROME = "/mnt/c/Program Files/Google/Chrome/Application/chrome.exe"
CHROME_PROFILE = r"C:\Users\PC\AppData\Local\Temp\entsiegelung-bericht-chrome"  # getrennt vom offenen Chrome
TITEL = "Entsiegelungspotenziale der Leipziger Ortsteile 2025"
UNTERTITEL = ("Versiegelung, Hitze und Grün in allen 63 Ortsteilen: wo es sich am meisten lohnt, Asphalt "
              "aufzubrechen und Bäume zu pflanzen")
AUTOR, AUSGABE = "Fyn Knorn", "November 2026"
REIHE, REIHE_NR = "Leipzig in Daten", 3  # gemeinsames Titelblatt aller Berichte, je Bericht ein Foto
SIGNET = plots.REPORT_DIR / "signet.png"  # Zeichen der Reihe: Leipzig mit seinen 63 Ortsteilen
REPO = "github.com/FynKnorn/leipzig-entsiegelung"
KOEPFE = plots.REPORT_DIR / "koepfe.json"  # was die Abbildungen ohne Kopf weglassen

UEBERLAUF = """<script>
addEventListener("load", () => {
  for (const page of document.querySelectorAll(".page")) {
    const end = page.querySelector("footer, .by");
    const foot = end ? end.getBoundingClientRect().top : page.getBoundingClientRect().bottom;
    let bottom = 0;
    for (const el of page.children)
      if (el !== end) bottom = Math.max(bottom, el.getBoundingClientRect().bottom);
    if (bottom > foot - 4) page.dataset.overflow = Math.round((bottom - foot + 4) / 3.78);
  }
});
</script>"""

CSS = """
@font-face { font-family: Inter; font-weight: 400; src: url(data:font/ttf;base64,{400}); }
@font-face { font-family: Inter; font-weight: 500; src: url(data:font/ttf;base64,{500}); }
@font-face { font-family: Inter; font-weight: 600; src: url(data:font/ttf;base64,{600}); }
@font-face { font-family: Inter; font-weight: 700; src: url(data:font/ttf;base64,{700}); }
:root { --ink: #0b0b0b; --secondary: #52514e; --muted: #898781; --line: #e8e7e1;
        --tile: #f6f5f2; --blue: #2a78d6; --orange: #eb6834; --green: #1f6b45; --navy: #17447e; }
@page { size: A4; margin: 0; }
* { box-sizing: border-box; }
html, body { margin: 0; }
body { font: 400 9pt/1.5 Inter, sans-serif; color: var(--ink); background: #dcdad3;
       -webkit-print-color-adjust: exact; print-color-adjust: exact; font-feature-settings: "cv11" 1; }
@media screen { .page { margin: 6mm auto; box-shadow: 0 1mm 4mm rgba(0,0,0,.12); } }
.page { width: 210mm; height: 297mm; padding: 13mm 16mm 0; position: relative;
        overflow: hidden; background: #fff; break-after: page; }
.kicker { display: flex; gap: 2.2mm; font: 600 8.4pt Inter; letter-spacing: .1em;
          text-transform: uppercase; color: var(--navy); }
.kicker .right { margin-left: auto; font-weight: 500; opacity: .7; }
h1 { font: 700 20pt/1.12 Inter; letter-spacing: -.025em; margin: 4.5mm 0 3mm; }
h2 { font: 600 11pt/1.3 Inter; margin: 0 0 2mm; }
h3 { font: 600 8pt/1.3 Inter; letter-spacing: .06em; text-transform: uppercase;
     color: var(--secondary); margin: 0 0 1.8mm; }
p { margin: 0 0 2.6mm; }
p, li, td, .tile span { text-wrap: pretty; }
h1, h2, .lead { text-wrap: balance; }
.lead { font-size: 10pt; line-height: 1.55; color: var(--secondary); margin: 0 0 4mm; }
.tiles { display: grid; gap: 3mm; margin: 4mm 0; }
.tile { background: var(--tile); border-radius: 2.5mm; padding: 2.6mm 3.6mm 2.4mm; }
.tile b { display: block; font: 600 14pt/1.15 Inter; letter-spacing: -.01em; }
.tile span { display: block; font-size: 7.4pt; line-height: 1.35; color: var(--secondary); margin-top: 1mm; }
figure { margin: 3mm 0 0; }
figure img { display: block; max-width: 100%; max-height: var(--fig, 150mm); margin: 0 auto; }
figcaption { font-size: 6pt; line-height: 1.4; color: var(--muted); margin-top: 1.5mm; }
h1.fig { margin-bottom: 2.5mm; }
/* Steckbriefe (die Vorschläge) leicht abgesetzt: grüner Balken oben, grüne Dachzeile, grün getönte Kacheln */
.steckbriefe::before { content: ""; position: absolute; left: 0; right: 0; top: 0; height: 2.2mm;
                       background: var(--green); }
.steckbriefe .kicker { color: var(--green); }
.steckbriefe .tile { background: #edf5ef; }
.unter { font-size: 12pt; line-height: 1.38; color: var(--secondary); margin: -1mm 0 3mm; text-wrap: balance; }
.how { font-size: 8.4pt; line-height: 1.5; color: var(--secondary); margin: 0; }
.cols { column-count: 2; column-gap: 8mm; margin-top: 4mm; font-size: 8.5pt; line-height: 1.55; }
.cols > * { break-inside: avoid; }
.cols h3 { break-after: avoid; margin-top: 3.5mm; }
.cols > h3:first-child { margin-top: 0; }
.text { font-size: 8.6pt; line-height: 1.55; }
.text h3 { margin-top: 5mm; }
ul { margin: 0 0 2.6mm; padding-left: 4mm; }
li { margin-bottom: 1.8mm; }
table { width: 100%; border-collapse: collapse; margin: 2mm 0 4mm; font-size: 8pt; }
th { font: 600 6.5pt/1.3 Inter; letter-spacing: .05em; text-transform: uppercase;
     color: var(--muted); text-align: left; padding: 0 1.5mm 1.5mm; vertical-align: bottom; }
td { padding: 1.7mm 1.5mm 1.6mm; border-top: .25mm solid var(--line); vertical-align: top; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
th.num { white-space: normal; }
td b { font-weight: 600; }
a { color: var(--blue); text-decoration: none; }
.note { background: var(--tile); border-radius: 2.5mm; padding: 3mm 4mm; font-size: 8.3pt;
        line-height: 1.55; margin: 3mm 0; }
.note b { font-weight: 600; }
.halves { display: grid; grid-template-columns: 1fr 1fr; gap: 0 6mm; }
.small { font-size: 7.3pt; line-height: 1.5; color: var(--muted); }
.profil table { font-size: 8.1pt; margin-top: 3mm; }
.profil td:first-child { width: 31mm; font-weight: 600; }
.profil td { padding: 1.5mm 1.5mm 1.4mm; line-height: 1.45; }
.anhang table { font-size: 6.8pt; margin: 1mm 0; }
.anhang td { padding: .85mm 1mm .8mm; }
.anhang th { padding: 0 1mm 1.2mm; }
.halves { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
.technik td:last-child { white-space: nowrap; }
.pill { display: inline-block; font: 600 6.8pt/1 Inter; padding: 1.1mm 2mm 1mm; border-radius: 5mm;
        white-space: nowrap; background: var(--tile); color: var(--secondary); }
.pill.stark { background: #e3eefb; color: #1d5fae; }
.pill.schnell { background: #e2f4ec; color: #0d7a52; }
footer { position: absolute; left: 16mm; right: 16mm; bottom: 8mm; display: flex;
         justify-content: space-between; font-size: 6.8pt; color: var(--muted);
         border-top: .25mm solid var(--line); padding-top: 2mm; }
code { font: 500 7.6pt "Cascadia Mono", Consolas, monospace; background: var(--tile);
       padding: 0 1mm; border-radius: 1mm; }
.cover { padding: 0; }
.cover .bild { height: 150mm; background: center / cover no-repeat; position: relative; }
.cover .nennung { position: absolute; right: 4mm; bottom: 2.5mm; font-size: 6pt; color: rgba(255,255,255,.9);
                  text-shadow: 0 0 2px rgba(0,0,0,.7); }
.cover .balken { height: 2.2mm; background: var(--navy); }
.cover .text { padding: 11mm 18mm 0; }
.cover .reihe { display: flex; align-items: center; gap: 3mm; font: 600 8.4pt Inter; letter-spacing: .1em;
                text-transform: uppercase; color: var(--navy); margin-bottom: 9mm; }
.cover .reihe img { height: 9mm; }
.cover .reihe small { font: 500 8.4pt Inter; letter-spacing: .1em; opacity: .7; }
.cover h1 { font: 700 29pt/1.1 Inter; letter-spacing: -.025em; margin: 0 0 4.5mm; }
.cover .subtitle { font-size: 12pt; line-height: 1.45; color: var(--secondary); max-width: 160mm; margin: 0; }
.cover .autor { margin-top: 6mm; font-size: 10pt; color: var(--secondary); }
.cover .autor b { color: var(--ink); font-weight: 600; }
.meta { position: absolute; left: 18mm; right: 18mm; bottom: 13mm; display: grid;
        grid-template-columns: 1fr 1fr 1fr; gap: 6mm; font-size: 7.4pt; line-height: 1.5;
        border-top: .3mm solid var(--ink); padding-top: 3mm; color: var(--secondary); }
.meta b { display: block; font: 600 6.4pt Inter; letter-spacing: .06em; text-transform: uppercase;
          color: var(--muted); margin-bottom: .6mm; }
.inhalt .about { column-count: 3; column-gap: 7mm; font-size: 8.2pt; line-height: 1.55; margin-top: 8mm;
                 border-top: .3mm solid var(--ink); padding-top: 4mm; color: var(--secondary); }
.inhalt .about p { break-inside: avoid; margin: 0 0 2mm; }
.inhalt .about b { color: var(--ink); }
.inhalt .zitat { position: absolute; left: 16mm; right: 16mm; bottom: 20mm; font-size: 7.8pt; line-height: 1.55;
                 color: var(--secondary); border-top: .25mm solid var(--line); padding-top: 3mm; }
.inhalt .zitat b { font: 600 6.6pt Inter; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); }
.toc { margin-top: 6mm; }
.toc > h2 { padding-bottom: 2.5mm; border-bottom: .5mm solid var(--ink); margin: 0; }
.toc .flow { column-count: 2; column-gap: 10mm; }
.toc h3 { break-after: avoid; margin: 3mm 0 1.2mm; }
.toc .entry { break-inside: avoid; display: grid; grid-template-columns: 11mm 1fr; padding: .7mm 0 .6mm;
              border-top: .25mm solid var(--line); line-height: 1.35; }
.toc .p { font: 600 9pt/1.35 Inter; color: var(--muted); font-variant-numeric: tabular-nums; }
.toc .name { font-size: 9.2pt; font-weight: 500; }
.toc .what { display: block; color: var(--secondary); font-size: 7.7pt; font-weight: 400; margin-top: .4mm; }
.by { position: absolute; left: 16mm; right: 16mm; bottom: 12mm; font-size: 8pt; line-height: 1.6;
      color: var(--secondary); border-top: .25mm solid var(--line); padding-top: 3mm; }
.by b { color: var(--ink); }
"""

# Schlüssel, Teil, Titel im Inhalt, worum es geht, Seiten
KAPITEL = [
    ("versiegelung", "Wie Leipzig heute aussieht", "Versiegelte Flächen in Leipzig", "die ganze Stadt aus dem Luftbild", 1),
    ("messung", "Wie Leipzig heute aussieht", "Messverfahren und Genauigkeit", "Bildauswertung, Prüfpunkte und warum andere mehr zählen", 1),
    ("ortsteile", "Wie Leipzig heute aussieht", "Versiegelung und Hitze der Ortsteile", "von fast grün bis fast ganz grau", 1),
    ("hitze", "Wie Leipzig heute aussieht", "Oberflächentemperatur im Sommer", "21 Sommertage aus dem Satelliten", 1),
    ("gruen", "Wie Leipzig heute aussieht", "Erreichbarkeit von Grünflächen", "Grünlücken nach dem Maßstab der WHO", 1),
    ("hitzemodell", "Was hilft", "Einfluss der Bodenbedeckung auf die Hitze", "das Hitzemodell und ein Beispiel mit 1.000 m²", 1),
    ("kandidaten", "Wo anfangen", "Entsiegelbare Flächen nach Art", "wo sich Boden entsiegeln ließe, was nicht zählt", 1),
    ("nutzen", "Wo anfangen", "Nutzen der Flächen", "Kühlnutzen, Menschen in der Nähe, Regen", 1),
    ("auswahl", "Wo anfangen", "Auswahl der Steckbriefe", "die Auswahlregel und alle zehn im Überblick", 1),
    ("steckbriefe", "Wo anfangen", "Steckbriefe S1 bis H2", "je eine Seite: Befund, Vorschlag, Nutzen", 10),
    ("baeume", "Wo anfangen", "Standorte für 1000 neue Bäume", "wohin sie am meisten bringen, mit Gegenprobe", 1),
    ("grenzen", "Einordnung", "Grenzen der Auswertung", "Genauigkeit, Annahmen, was fehlt", 1),
    ("technik", "Einordnung", "Technik und Daten", "Rechenweg, Quellen, Lizenzen", 1),
    ("anhang", "Anhang", "Alle 63 Ortsteile auf einen Blick", "Versiegelung, Hitze, Grün, Kandidaten, Bäume", 1),
]


def de(x: float, n: int = 0) -> str:
    return plots.de(x, n).replace("-", "−")


def grad(x: float) -> str:
    """Temperaturabweichung mit Vorzeichen; was auf 0,0 rundet, bekommt ±."""
    x = round(float(x), 1)
    return "±0,0" if x == 0 else ("+" if x > 0 else "") + de(x, 1)


def _schrift_css() -> str:
    css = CSS
    for gewicht in (400, 500, 600, 700):
        daten = base64.b64encode((plots.FONT_DIR / f"Inter-{gewicht}.ttf").read_bytes()).decode()
        css = css.replace("{%d}" % gewicht, daten)
    return css


# ---------------------------------------------------------------- Abbildungen ohne Kopf

def _hitzekarte() -> None:
    with rasterio.open(hitze.KARTE) as r:
        mittel = r.read(1)
    hitze.karte_zeichnen(mittel, hitze.je_ortsteil(mittel))


def _gruenkarte() -> None:
    z = gpd.read_parquet(gruenluecken.ZELLEN)
    gruenluecken.karte_zeichnen(z, gruenluecken.je_ortsteil(z))


def _steckbrief_bilder() -> None:
    k, w = steckbriefe.daten()
    for i, r in w.iterrows():
        steckbriefe.bild_zeichnen(r, k.geometry.loc[i])


ABBILDUNGEN = {
    "versiegelung": lambda: bedeckung.karte_zeichnen(
        bedeckung.anteile(pd.read_csv(bedeckung.TABELLE, dtype={"OT": str}))),
    "hitze": _hitzekarte,
    "gruen": _gruenkarte,
    "hitzemodell": lambda: hitzemodell.main([]),
    "kandidaten": lambda: kandidaten.main(["karte"]),
    "nutzen": lambda: nutzen.main(["bild"]),
    "baeume": lambda: baeume.main([]),
    "steckbriefe": _steckbrief_bilder,
}


def abbildungen_zeichnen(gruppen: list[str] | None = None) -> None:
    """Abbildungen ohne Kopf nach results/report/ zeichnen; was sie weglassen, kommt nach koepfe.json."""
    koepfe = json.loads(KOEPFE.read_text(encoding="utf-8")) if KOEPFE.exists() else {}
    plots.REPORT = {}
    try:
        for name in gruppen or ABBILDUNGEN:
            ABBILDUNGEN[name]()
        koepfe.update(plots.REPORT)
        KOEPFE.write_text(json.dumps(koepfe, ensure_ascii=False, indent=1), encoding="utf-8")
    finally:
        plots.REPORT = None


# ---------------------------------------------------------------- Bausteine

def _kacheln(eintraege: list, klasse: str = "") -> str:
    zellen = "".join(f"<div class=tile><b>{wert}</b><span>{text}</span></div>" for wert, text in eintraege)
    return f'<div class="tiles {klasse}" style="grid-template-columns: repeat({len(eintraege)}, 1fr)">{zellen}</div>'


def _tabelle(kopf: list, zeilen: list, zahlen: tuple = ()) -> str:
    """Eine Tabelle; die Spalten in `zahlen` stehen rechtsbündig."""
    def zellen(tag, zeile):
        return "".join(f'<{tag}{" class=num" if i in zahlen else ""}>{z}</{tag}>' for i, z in enumerate(zeile))
    koerper = "".join(f"<tr>{zellen('td', z)}</tr>" for z in zeilen)
    return f"<table><tr>{zellen('th', kopf)}</tr>{koerper}</table>"


def _kopf(f: "Fakten", name: str, kacheln: bool = True) -> str:
    k = f.koepfe[name]
    lesehilfe = re.sub(r"\s*\((?:aus |von )?Schritt \d+[a-z]?\)", "", k["lesehilfe"])
    lesehilfe = re.sub(r"\s+(?:aus|von) Schritt \d+[a-z]?", "", lesehilfe)
    zellen = _kacheln([(w, t) for w, t in k["kacheln"]]) if kacheln and k["kacheln"] else ""
    return (f'<p class="unter">{html.escape(k["titel"])}</p>'
            f'<p class="how">{html.escape(lesehilfe)}</p>{zellen}')


def _bild(f: "Fakten", name: str, hoehe: int = 150) -> str:
    import io

    from PIL import Image
    puffer = io.BytesIO()
    Image.open(plots.REPORT_DIR / f"{name}.png").convert("RGB").save(puffer, "JPEG", quality=90, subsampling=0)
    daten = base64.b64encode(puffer.getvalue()).decode()
    return (f'<figure style="--fig: {hoehe}mm"><img src="data:image/jpeg;base64,{daten}">'
            f'<figcaption>{html.escape(f.koepfe[name].get("quellen", ""))}</figcaption></figure>')


class Fakten:
    """Die Tabellen und die Zahlen, die der Text daraus braucht."""

    def __init__(self) -> None:
        t = config.TABLES_DIR
        bed = bedeckung.anteile(pd.read_csv(bedeckung.TABELLE, dtype={"OT": str}))
        self.stadt = bed[bed["Name"] == "Leipzig"].iloc[0]
        self.ot = bed[bed["Name"] != "Leipzig"].set_index("Name")
        self.abgleich = pd.read_csv(t / "abgleich_versiegelung.csv")
        h = pd.read_csv(t / "hitze_ortsteile.csv", dtype={"OT": str})
        self.hitze_stadt, self.hitze = h[h["Name"] == "Leipzig"].iloc[0], h[h["Name"] != "Leipzig"].set_index("Name")
        g = pd.read_csv(t / "gruenluecken_ortsteile.csv", dtype={"OT": str})
        self.gruen_stadt, self.gruen = g[g["Name"] == "Leipzig"].iloc[0], g[g["Name"] != "Leipzig"].set_index("Name")
        m = pd.read_csv(t / "hitzemodell.csv")
        self.guete = m[m["art"] == "guete"].set_index("modell")
        self.koef = m[m["art"] == "linear"].set_index("merkmal")["koeffizient_c"]
        self.szen = pd.read_csv(t / "hitzemodell_szenarien.csv").set_index("szenario")
        self.kand = pd.read_csv(t / "kandidaten_arten.csv").set_index("art")
        self.nutzen = pd.read_csv(t / "nutzen_arten.csv").set_index("art")
        self.vergleich = pd.read_csv(t / "baeume_vergleich.csv").set_index("strategie")
        self.baeume = pd.read_csv(steckbriefe.ORDNER / "baeume.csv")
        self.genau = vergleich.kennzahlen(vergleich.tabelle("unet-2"))
        self.katalog, self.wahl = steckbriefe.daten()
        self.szenen = int(pd.read_csv(hitze.SZENEN)["genutzt"].sum())
        self.koepfe = json.loads(KOEPFE.read_text(encoding="utf-8"))


def _seite(f: Fakten, key: str, inhalt: str, bei: dict, titel: str | None = None, nr: int | None = None) -> str:
    teil, name = next((teil, name) for k, teil, name, *_ in KAPITEL if k == key)
    kopf = (f'<span>{titel}</span><span class="right">{teil}</span></div>' if titel
            else f'<span>{teil}</span></div><h1>{name}</h1>')
    return (f'<section class="page {key}"><div class="kicker">{kopf}{inhalt}'
            f"<footer><span>{TITEL} · Luftbild März 2025</span><span>{nr or bei[key]}</span></footer></section>")


# ---------------------------------------------------------------- Seiten

def _signet() -> str:
    """Zeichen der Reihe: Umriss Leipzigs mit seinen 63 Ortsteilen, dunkelblau mit weißen Grenzen."""
    if not SIGNET.exists():
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(3, 3))
        gpd.read_file(bedeckung.ORTSTEILE).plot(ax=ax, color="#17447e", edgecolor="white", linewidth=0.35)
        ax.set_axis_off()
        SIGNET.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(SIGNET, dpi=200, transparent=True, bbox_inches="tight", pad_inches=0)
        plt.close(fig)
    return base64.b64encode(SIGNET.read_bytes()).decode()


def deckblatt(f: Fakten, bei: dict) -> str:
    bild = base64.b64encode(titelbild.titelbild().read_bytes()).decode()
    return f"""<section class="page cover">
  <div class="bild" style="background-image: url(data:image/jpeg;base64,{bild})">
    <div class="nennung">{titelbild.NENNUNG}</div></div>
  <div class="balken"></div>
  <div class="text">
    <div class="reihe"><img src="data:image/png;base64,{_signet()}"><span>{REIHE} <small>· Nr. {REIHE_NR}</small></span></div>
    <h1>{TITEL.replace(" Leipziger", "<br>Leipziger")}</h1>
    <p class="subtitle">{UNTERTITEL}</p>
    <div class="autor"><b>{AUTOR}</b> · Master Data Science, Universität Leipzig</div>
  </div>
  <div class="meta"><div><b>Ausgabe</b>{AUSGABE}</div>
    <div><b>Daten</b>Luftbilder des GeoSN (März 2025), Landsat, Zensus 2022, OpenStreetMap</div>
    <div><b>Projekt</b>unabhängiges Studienprojekt</div></div>
</section>"""


def inhalt_seite(f: Fakten, bei: dict) -> str:
    teile = list(dict.fromkeys(teil for _, teil, *_ in KAPITEL))

    def seiten(key, n):
        return f"{bei[key]}–{bei[key] + n - 1}" if n > 1 else str(bei[key])
    fluss = "".join(f"<h3>{teil}</h3>" + "".join(
        f'<div class="entry"><span class="p">{seiten(key, n)}</span><span class="name">{name}'
        f'<span class="what">{was}</span></span></div>' for key, t, name, was, n in KAPITEL if t == teil)
        for teil in teile)
    return f"""<section class="page inhalt">
  <div class="kicker"><span>Versiegelung, Hitze und Grün in Leipzig</span><span class="right">Bericht</span></div>
  <h1>Inhalt</h1>
  <div class="toc" style="margin-top: 0; border-top: .5mm solid var(--ink)"><div class="flow">{fluss}</div></div>
  <div class="about">
    <p><b>Was gerechnet wird.</b> Für ganz Leipzig in 20 cm Auflösung, was den Boden bedeckt. Dazu
    eine Hitzekarte aus dem Satelliten, ein Modell, was heizt und was kühlt, und daraus ein Katalog
    von {de(len(f.katalog))} Flächen, wo sich Entsiegeln lohnt, mit zehn Steckbriefen und 1000
    Baumstandorten.</p>
    <p><b>Woher die Zahlen kommen.</b> Aus den Luftbildern und Höhenmodellen des Landesamts für
    Geobasisinformation Sachsen, der Stadtgrundkarte Leipzig, dem Zensus 2022, Landsat und
    OpenStreetMap. Alle Daten sind offen, der Rechenweg steht auf Seite {bei["technik"]}.</p>
    <p><b>Was der Bericht nicht ist.</b> Ein unabhängiges Studienprojekt, nicht im Auftrag der Stadt.
    Er zeigt, wo es sich lohnen könnte, nicht, wem eine Fläche gehört oder was ein Umbau kostet
    (Seite {bei["grenzen"]}).</p>
  </div>
  <div class="zitat"><b>Zitiervorschlag</b><br>Knorn, F. (2026): {TITEL}. {UNTERTITEL}. Bericht, Leipzig.
  Code und alle Tabellen: {REPO}.<br><br><b>Titelbild</b><br>{titelbild.TITEL}. Foto: {titelbild.AUTOR},
  Wikimedia Commons ({titelbild.SEITE}), Lizenz CC BY-SA 3.0, für diesen Bericht zugeschnitten.</div>
  <footer><span>{TITEL} · Luftbild März 2025</span><span>2</span></footer>
</section>"""


def versiegelung_seite(f: Fakten, bei: dict) -> str:
    s = f.stadt
    return _seite(f, "versiegelung", f"""
  {_kopf(f, "leipzig_versiegelung")}
  {_bild(f, "leipzig_versiegelung", 140)}
  <div class="cols">
    <h3>Was als versiegelt zählt</h3>
    <p>Alles, wo Regen nicht in den Boden kann oder nur schlecht: Dächer ({de(s["gebaeude"], 1)} % der
    Stadt), Asphalt, Beton, Platten und Pflaster ({de(s["versiegelt"], 1)} %) und teilversiegelte Flächen
    wie Schotter, Kies, Rasengitter und Gleisbett ({de(s["teilversiegelt"], 1)} %). Zusammen sind das
    <b>{de(s["versiegelt_gesamt"], 1)} %</b> der Stadtfläche.</p>
    <h3>Bäume über dem Asphalt</h3>
    <p>{de(s["baumkrone"])} % der Stadt liegen unter Baumkronen. Das Luftbild ist vom März, die Laubbäume
    sind kahl, und man sieht den Boden darunter. Ein Parkplatz unter Bäumen zählt deshalb als versiegelt,
    wie er es für den Regen auch ist. Die Kronen kommen aus der Höhe über dem Boden.</p>
  </div>""", bei)


def messung_seite(f: Fakten, bei: dict) -> str:
    g = f.genau
    zeilen = [[html.escape(r["quelle"]), f"{de(r['prozent'], 1)} %", html.escape(r["was_zaehlt"])]
              for _, r in f.abgleich.iterrows()]
    return _seite(f, "messung", f"""
  <p class="unter">Die Bodenkarte entsteht durch automatische Bildauswertung und liegt an
  {de(100 * g['modell'])} % der Prüfpunkte richtig</p>
  <p class="lead">Die Luftbilder Sachsens zeigen jeden Ort in Leipzig mit 20 cm Auflösung, in Farbe und
  im Infrarot. Ein neuronales Netz (U-Net) ordnet jedes Pixel einer von sieben Klassen zu. Ob es das gut
  macht, zeigen 400 Punkte, die von Hand auf dem Luftbild eingeordnet wurden.</p>
  {_kacheln([(f"{de(100 * g['modell'])} %", "der Prüfpunkte richtig (versiegelt ja oder nein)"),
             (f"{de(100 * g['regel'])} %", "mit einer einfachen Faustregel ohne Modell"),
             ("7", "Klassen: Gebäude, versiegelt, teilversiegelt, Rasen, Boden, Bäume, Wasser"),
             ("116", "Kacheln à 2 × 2 km, ganz Leipzig")])}
  <div class="cols">
    <h3>Wie die Auswertung lernt</h3>
    <p>Niemand hat Leipzig Pixel für Pixel ausgemalt. Das Modell lernt aus „schwachen“ Beispielen: Wo die
    Stadtgrundkarte eine Straße kennt und das Infrarot kein Grün zeigt, ist es versiegelt; wo sie eine
    Wiese kennt und das Infrarot Grün zeigt, ist es Rasen. Wo beide sich widersprechen, bleibt das
    Pixel offen. Dazu kommt die Höhe über dem Boden aus dem Oberflächenmodell, damit Bäume und Dächer
    nicht mit Wiesen und Plätzen verwechselt werden.</p>
    <h3>Wie es geprüft wurde</h3>
    <p>400 zufällige Punkte, von Hand eingeordnet, in vier Kacheln, die das Modell nie gesehen hat. Dort
    liegt es an {de(100 * g['modell'])} % richtig, eine Faustregel aus Infrarot und Höhe an
    {de(100 * g['regel'])} %. Wo das Modell sich irrt: bei Schotter, in Kleingärten, in tiefen Schatten
    und bei dunklem Waldboden, den es für Wasser hält. Wasser zählt deshalb nur, wo Karten ein Gewässer
    kennen.</p>
    <h3>Warum andere Zahlen höher sind</h3>
    <p>Die Stadt kam 2017 auf fast denselben Wert. Höhere Zahlen messen etwas anderes: nur die bebaute
    Fläche statt der ganzen Stadt, oder Satellitenbilder mit 10 m Auflösung, in denen Asphalt und Grün in
    einem Pixel verschwimmen.</p>
  </div>
  {_tabelle(["Quelle", "versiegelt", "was gezählt wird"], zeilen, (1,))}
  """, bei)


def ortsteile_seite(f: Fakten, bei: dict) -> str:
    o = f.ot.join(f.hitze["abweichung_c"])
    def tabelle(teil):
        return _tabelle(["Ortsteil", "versiegelt", "Baumkronen", "Hitze mittags"],
                        [[n, f"{de(r['versiegelt_gesamt'])} %", f"{de(r['baumkrone'])} %",
                          f"{grad(r['abweichung_c'])} °C"]
                         for n, r in teil.iterrows()], (1, 2, 3))
    sortiert = o.sort_values("versiegelt_gesamt", ascending=False)
    oben, unten = sortiert.iloc[0], sortiert.iloc[-1]
    korr = o["versiegelt_gesamt"].corr(o["abweichung_c"])
    aus = sortiert.head(12)["abweichung_c"].idxmin()
    return _seite(f, "ortsteile", f"""
  <p class="unter">Wo es grau ist, wird es auch heiß</p>
  <p class="lead">Je mehr ein Ortsteil versiegelt ist, desto heißer wird sein Boden im Sommer (Korrelation
  {de(korr, 2)}). Es gibt Ausnahmen: {aus} ist zu {de(o.loc[aus, "versiegelt_gesamt"])} % versiegelt, aber nur
  {de(o.loc[aus, "abweichung_c"], 1)} Grad wärmer als üblich. Alle 63 Ortsteile stehen im Anhang (Seite {bei["anhang"]}).</p>
  <div class="halves">
    <div><h3>Am meisten versiegelt</h3>{tabelle(sortiert.head(12))}</div>
    <div><h3>Am wenigsten versiegelt</h3>{tabelle(sortiert.tail(12).iloc[::-1])}</div>
  </div>
  <div class="note"><b>So liest man die Tabelle.</b> „Versiegelt“ ist der Anteil der Ortsteilfläche aus
  Dächern, Asphalt, Pflaster und Schotter. „Baumkronen“ ist der Anteil unter Kronen, auch über dem
  Asphalt. „Hitze mittags“ ist, wie viel wärmer der Boden an klaren Sommertagen gegen Mittag im Mittel
  ist als an einem typischen Ort in Leipzig (Seite {bei["hitze"]}).</div>""", bei)


def hitze_seite(f: Fakten, bei: dict) -> str:
    return _seite(f, "hitze", f"""
  {_kopf(f, "leipzig_hitze")}
  {_bild(f, "leipzig_hitze", 135)}
  <div class="cols">
    <h3>Woher die Hitzekarte kommt</h3>
    <p>Die Landsat-Satelliten messen im Wärmeband, wie heiß der Boden ist. Genutzt sind {f.szenen}
    wolkenfreie Sommertage aus 2018 bis 2025, alle gegen 12 Uhr Ortszeit. Weil manche Tage heißer sind
    als andere, zählt für jeden Tag nur, wie viel wärmer oder kühler ein Ort ist als ein typischer Ort in
    Leipzig an diesem Tag (der Median). Rot heißt also: hier ist es fast immer wärmer als üblich.</p>
    <h3>Boden, nicht Luft</h3>
    <p>Gemessen ist die Oberfläche, nicht die Luft, in der wir stehen. Asphalt in der Sonne wird viel
    heißer als die Luft darüber, Rasen im Schatten kaum. Die Unterschiede in der Lufttemperatur sind
    kleiner, folgen aber demselben Muster. Für die Frage, wo Grün am meisten kühlt, reicht der Boden.</p>
  </div>""", bei)


def gruen_seite(f: Fakten, bei: dict) -> str:
    return _seite(f, "gruen", f"""
  {_kopf(f, "leipzig_gruenluecken")}
  {_bild(f, "leipzig_gruenluecken", 140)}
  <div class="cols">
    <h3>Der Maßstab</h3>
    <p>Die Weltgesundheitsorganisation empfiehlt, dass jeder Mensch eine öffentliche Grünfläche von
    mindestens einem halben Hektar in 300 m Luftlinie hat. Gezählt sind Parks, Grünanlagen und Wald aus
    OpenStreetMap und der Stadtgrundkarte, aber nur, wo das Luftbild auch wirklich Grün oder Baumschatten
    zeigt. Private Gärten und Höfe zählen nicht.</p>
    <h3>Zwei Arten von Lücken</h3>
    <p>In dichten Altbauvierteln fehlt Grün überhaupt; dort hilft jeder entsiegelte Hof. Am Stadtrand gibt
    es viel privates Grün, aber keinen Park; dort fehlt eher ein öffentlicher Ort als Grün. Zählte man
    jeden grünen Hof mit, hätte fast niemand eine Lücke.</p>
  </div>""", bei)


def hitzemodell_seite(f: Fakten, bei: dict) -> str:
    sz = f.szen.loc["entsiegeln und pflanzen"]
    return _seite(f, "hitzemodell", f"""
  {_kopf(f, "hitzemodell")}
  {_bild(f, "hitzemodell", 125)}
  <div class="cols">
    <h3>Wie das Modell rechnet</h3>
    <p>Für jedes Feld von 100 × 100 m (so fein misst der Satellit die Wärme) kennt das Modell, wie viel
    davon Dach, Asphalt, Rasen, Bäume oder Wasser ist, im Feld selbst und im Umkreis. Daraus schätzt es
    die Hitze. Geprüft an Teilen der Stadt, die es beim Lernen nicht gesehen hat, erklärt es
    {de(100 * f.guete.loc["linear", "r2"])} % der Unterschiede, im Mittel liegt es
    {de(f.guete.loc["linear", "mae_c"], 1)} Grad daneben.</p>
    <h3>Was ein Umbau bringt</h3>
    <p>Werden auf einem Feld 1.000 m² Asphalt (etwa 40 Stellplätze) zu Rasen mit Bäumen, wird der Boden
    dort im Mittel {de(-sz["feld_linear_c"], 1)} Grad kühler. Ringsum kühlt es auch ein wenig, auf allen
    48 Nachbarfeldern zusammen noch einmal etwa {de(-sz["umkreis_linear_c"], 1)} Grad, also je Feld nur
    einige Hundertstel. Dieser Teil schwankt je nach Modell und ist der unsicherste Teil der Rechnung.</p>
    <h3>Der Kühlnutzen</h3>
    <p>Damit lässt sich für jede Fläche rechnen, was sie den Menschen bringt: die Abkühlung auf jedem Feld
    mal die Zahl der Menschen, die dort wohnen, zusammengezählt. Wenn es für 100 Menschen ein Grad kühler
    wird, ist der <b>Kühlnutzen</b> 100. So zählt eine Fläche mitten im Wohnviertel mehr als eine gleich
    große im Gewerbegebiet.</p>
  </div>""", bei)


def kandidaten_seite(f: Fakten, bei: dict) -> str:
    k = f.kand
    zeilen = [[kandidaten.ARTEN[a][0], de(k.loc[a, "flaechen"]), f"{de(k.loc[a, 'entsiegelbar_ha'])} ha",
               f"{de(k.loc[a, 'anteil_versiegelt'])} %"] for a in kandidaten.ARTEN]
    hinweise = (f.katalog["hinweis"] != "").sum()
    return _seite(f, "kandidaten", f"""
  {_kopf(f, "kandidaten", kacheln=False)}
  {_bild(f, "kandidaten", 132)}
  <div class="halves" style="margin-top: 3mm">
    <div class="text">
      <h3 style="margin-top: 0">Fünf Arten</h3>
      {_tabelle(["Art", "Flächen", "entsiegelbar", "versiegelt (Median)"], zeilen, (1, 2, 3))}
      <p class="small">Entsiegelbar heißt: Asphalt, Pflaster oder Schotter, kein Gebäude. Gezählt ab
      {kandidaten.MIN_M2} m² je Fläche, etwa acht Stellplätze.</p>
    </div>
    <div class="text">
      <h3 style="margin-top: 0">Was nicht zählt</h3>
      <ul>
        <li><b>Fahrbahnen und Gebäude</b>: Straßen braucht der Verkehr, Dächer lassen sich begrünen,
        aber nicht entsiegeln.</li>
        <li><b>Parkstreifen am Straßenrand</b>: Dort passt kein Park, aber ein Baum. Sie sind
        Standorte für die 1000 Bäume (Seite {bei["baeume"]}).</li>
        <li><b>Sportplätze und Laufbahnen</b>, auch auf Schulhöfen: Die entsiegelt niemand.</li>
        <li><b>Baustellen und Tiefgaragen</b>: {hinweise} Flächen tragen einen Hinweis und bekommen
        keinen Steckbrief.</li>
        <li><b>Gehweg und Vorgarten</b>: Bei den Höfen zählt nur, was mindestens 10 m hinter dem
        Blockrand liegt.</li>
      </ul>
    </div>
  </div>""", bei)


def nutzen_seite(f: Fakten, bei: dict) -> str:
    n = f.nutzen
    zeilen = [[kandidaten.ARTEN[a][0], de(n.loc[a, "grad_menschen"]),
               de(n.loc[a, "grad_menschen"] / n.loc[a, "entsiegelbar_ha"]),
               de(n.loc[a, "median_einwohner_300m"]), f"{de(n.loc[a, 'regen_tsd_m3'])} Tsd. m³"]
              for a in kandidaten.ARTEN]
    return _seite(f, "nutzen", f"""
  {_kopf(f, "nutzen")}
  {_bild(f, "nutzen", 118)}
  {_tabelle(["Art", "Kühlnutzen zusammen", "je Hektar", "Menschen in 300 m (Median)", "Regen pro Jahr"], zeilen,
            (1, 2, 3, 4))}
  <div class="note"><b>Was angenommen ist.</b> Auf jeder Fläche wird aller Asphalt und Schotter zu Rasen
  oder Beeten, und es wachsen Bäume, bis nach 20 bis 30 Jahren die Hälfte der Freifläche im Schatten liegt.
  Für den Regen: rund {de(1000 * nutzen.NIEDERSCHLAG)} mm im Jahr, von Asphalt und Pflaster laufen
  {de(100 * nutzen.ABFLUSS["versiegelt"])} % in den Kanal, von Schotter {de(100 * nutzen.ABFLUSS["teilversiegelt"])} %,
  vom Rasen {de(100 * nutzen.ABFLUSS["gruen"])} %. Das ist grob gerechnet und zeigt die Größenordnung, nicht
  den Wert für eine bestimmte Fläche.</div>""", bei)


def auswahl_seite(f: Fakten, bei: dict) -> str:
    zeilen = [[f"<b>{r['kuerzel']}</b>", html.escape(r["titel"]), r["ortsteil"], f"{de(r['entsiegelbar_m2'])} m²",
               de(r["einwohner_300m"]), f"{de(r['kuehlung_c'], 1)} °C",
               f'<span class="pill {r["grund"]}">{"stärkste" if r["grund"] == "stark" else "Schnellgewinn"}</span>']
              for _, r in f.wahl.iterrows()]
    hinweis = (f.katalog["hinweis"] != "").sum()
    nicht = ((f.katalog["hinweis"] == "") & (f.katalog["anteil_versiegelt"] < steckbriefe.UEBERWIEGEND)).sum()
    return _seite(f, "auswahl", f"""
  <p class="unter">Je Art die stärkste Fläche und ein Schnellgewinn</p>
  <p class="lead">Ein Schulhof ist kein Parkplatz, und ein Hof gehört anderen Leuten als ein Platz. Die
  fünf Arten werden deshalb nicht gegeneinander gerankt. Jede Art bekommt zwei Steckbriefe.</p>
  <div class="halves">
    <div class="note" style="margin-top: 0"><b>Die stärkste Fläche</b> ist die mit dem größten Kühlnutzen
    ihrer Art: viel Asphalt, viele Menschen ringsum, heißer Boden.</div>
    <div class="note" style="margin-top: 0"><b>Der Schnellgewinn</b> ist die mit dem größten Kühlnutzen unter
    den kleinen Flächen bis {de(steckbriefe.SCHNELL_M2)} m²: wenig Umbau, schnell gemacht, trotzdem spürbar.</div>
  </div>
  {_tabelle(["", "Fläche", "Ortsteil", "entsiegelbar", "Menschen in 300 m", "Kühlung im Feld", ""], zeilen, (3, 4, 5))}
  <div class="text">
    <h3>Wer nicht in Frage kam</h3>
    <p>{de(hinweis)} Flächen auf Baustellen oder über Tiefgaragen und {de(nicht)} Flächen, die nicht
    überwiegend versiegelt sind. Dort wären die versiegelten Teile meist Wege durch Grün,
    und die abzubauen ist nicht die Idee. So fiel zum Beispiel der Augustusplatz heraus (Tiefgarage) und eine
    große Brache in der Südvorstadt, die nur zu einem Sechstel versiegelt ist.</p>
    <h3>Was ein Steckbrief zeigt</h3>
    <p>Das Luftbild vom März 2025 neben der Bodenbedeckung aus dem Modell, beide mit dem Umriss der Fläche.
    Darunter: was dort heute ist, was vorgeschlagen wird, was es bringt, warum die Fläche ausgewählt
    wurde und was dagegen sprechen könnte. Geprüft vor Ort ist noch keiner der zehn; das ist der nächste
    Schritt des Projekts.</p>
    <p>Alle {de(len(f.katalog))} Flächen mit ihren Kennzahlen stehen in <code>results/katalog/katalog.csv</code>.</p>
  </div>""", bei)


def steckbrief_seite(f: Fakten, r: pd.Series, nr: int, bei: dict) -> str:
    name = f"steckbrief_{r['kuerzel']}"
    zeilen = [(a, b) for a, b in steckbriefe.zeilen(r, link=lambda t, u: f'<a href="{u}">{t}</a>')
              if a not in ("Befund", "Regen")]
    tabelle = "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in zeilen)
    return _seite(f, "steckbriefe", f"""
  <h1 class="fig">{html.escape(r["titel"])}</h1>
  <p class="how">{html.escape(r["befund"])}.</p>
  {_kacheln([(w, t) for w, t in f.koepfe[name]["kacheln"]])}
  {_bild(f, name, 112)}
  <div class="profil"><table>{tabelle}</table></div>""", bei,
        titel=f"Steckbrief {r['kuerzel']} · {kandidaten.ARTEN[r['art']][0]} · {r['ortsteil']}", nr=nr)


def baeume_seite(f: Fakten, bei: dict) -> str:
    v = f.vergleich
    opt = v.loc["Optimierer"]
    return _seite(f, "baeume", f"""
  {_kopf(f, "baeume")}
  {_bild(f, "baeume", 118)}
  <div class="cols">
    <h3>Wie der Optimierer wählt</h3>
    <p>Möglich ist jede versiegelte Zelle von 10 × 10 m auf einer der Kandidatenflächen oder in einem
    Parkstreifen, in der noch kein Baum steht. Der Optimierer setzt Baum für Baum dorthin, wo die Krone
    (50 m² nach 20 bis 30 Jahren) laut Hitzemodell den größten Kühlnutzen bringt. Kühlung zählt nur dort,
    wo der Boden heißer ist als an einem typischen Ort in Leipzig, und nur, bis er es nicht mehr ist.</p>
    <h3>Die Gegenprobe</h3>
    <p>Gleichmäßig auf alle 63 Ortsteile verteilt, dort jeweils an die besten Stellen, und rein zufällig
    verteilt. Rechnet man nur mit dem eigenen Feld, ohne den unsicheren Umkreis, bleibt der Optimierer
    vorn: {de(opt["nur_eigenes_feld"] / v.loc["gleich viele je Ortsteil", "nur_eigenes_feld"], 1)}-mal so viel wie
    gleichmäßig verteilt.</p>
    <h3>Was das heißt</h3>
    <p>Die Bäume landen vor allem in den dichten, heißen Altbauvierteln und in Höfen. Ein Baum in einem
    Parkstreifen kostet etwa einen Stellplatz, ein Baum im Hof braucht die Zustimmung der Eigentümer.
    Die Liste aller 1000 Standorte mit Koordinaten steht in <code>results/katalog/baeume.csv</code>.</p>
  </div>""", bei)


def grenzen_seite(f: Fakten, bei: dict) -> str:
    return _seite(f, "grenzen", f"""
  <p class="unter">Gut genug, um zu zeigen, wo es sich lohnt; nicht genug, um gleich zu bauen</p>
  <p class="lead">Der Bericht soll Orte finden, an denen sich ein genauerer Blick lohnt. Für einen Umbau
  braucht es mehr: Eigentum, Leitungen im Boden, Kosten und die Pläne der Stadt.</p>
  <div class="cols">
    <h3>Die Karte des Bodens</h3>
    <ul>
      <li>An {de(100 * f.genau["modell"])} % der Prüfpunkte richtig. Schwächen: Schotter, Kleingärten,
      tiefe Schatten, dunkler Waldboden.</li>
      <li>Ein Luftbild, ein Tag: 9. März 2025. Was danach gebaut oder entsiegelt wurde, fehlt.</li>
      <li>Unter kahlen Bäumen sieht das Modell den Boden. Unter immergrünen Bäumen nicht.</li>
    </ul>
    <h3>Die Hitze</h3>
    <ul>
      <li>Gemessen ist der Boden gegen Mittag, nicht die Luft und nicht die Nacht.</li>
      <li>Der Satellit sieht 100-m-Felder; was in einem Hof passiert, verschwimmt mit den Dächern ringsum.</li>
      <li>Das Hitzemodell erklärt {de(100 * f.guete.loc["linear", "r2"])} % der Unterschiede. Der Teil,
      der um eine Fläche herum kühlt, ist unsicher und macht beim Kühlnutzen oft mehr als die Hälfte aus.
      Die Rangfolge innerhalb einer Art hängt kaum daran: Mit halb so viel Umkreis-Wirkung bleiben je Art
      7 bis 10 der 10 stärksten Flächen dieselben.</li>
    </ul>
    <h3>Die Annahmen</h3>
    <ul>
      <li>Ein Baum hat nach 20 bis 30 Jahren eine Krone von 50 m², etwa 8 m Durchmesser.</li>
      <li>Nach dem Umbau liegt die Hälfte der Freifläche im Schatten.</li>
      <li>Der Regen ist grob über feste Abflussanteile gerechnet.</li>
    </ul>
    <h3>Was fehlt</h3>
    <ul>
      <li><b>Eigentum</b>: Wem eine Fläche gehört, steht in keinen offenen Daten. Der Katalog nennt Art
      und Lage, nicht, wer etwas tun müsste.</li>
      <li><b>Leitungen, Feuerwehrzufahrten, Denkmalschutz, Kosten</b>: nicht berücksichtigt.</li>
      <li><b>Die Pläne der Stadt</b>: Leipzig misst die Versiegelung selbst (Projekt UrbanGreenEye) und hat
      eigene Programme. Diese Daten sind nicht offen; der Katalog ist ein Blick von außen.</li>
      <li><b>Die Prüfung vor Ort</b>: Die zehn Steckbriefe sind noch nicht am Schreibtisch mit Straßenfotos
      und Plänen und nicht vor Ort geprüft. Das ist der nächste Schritt.</li>
    </ul>
  </div>""", bei)


def technik_seite(f: Fakten, bei: dict) -> str:
    schritte = [
        ("Daten holen", "<code>entsiegelung.geosn</code>, <code>.dsgk</code>, <code>.osm</code>",
         "116 Luftbild-Kacheln mit Höhenmodellen, Stadtgrundkarte, OpenStreetMap"),
        ("Lernen", "<code>entsiegelung.labels</code>, <code>.unet</code>",
         "schwache Labels, U-Net (ResNet-34, 5 Kanäle) auf Kaggle trainiert"),
        ("Prüfen", "<code>entsiegelung.punkte</code>, <code>.vergleich</code>",
         "400 Punkte von Hand, Vergleich mit der Faustregel"),
        ("Ganz Leipzig", "<code>entsiegelung.stadt</code>, <code>.bedeckung</code>",
         "Vorhersage für alle Kacheln, Wasser-Korrektur, Baumkronen, Anteile in 10 m"),
        ("Grün und Hitze", "<code>entsiegelung.gruenluecken</code>, <code>.hitze</code>, <code>.hitzemodell</code>",
         "Grünlücken, Landsat-Sommertage, lineares Modell und Gradient Boosting"),
        ("Katalog", "<code>entsiegelung.kandidaten</code>, <code>.nutzen</code>, <code>.steckbriefe</code>",
         "Kandidatenflächen, Kühlnutzen, Auswahl und Steckbriefe"),
        ("1000 Bäume", "<code>entsiegelung.baeume</code>", "gieriger Optimierer mit Gegenproben"),
        ("Bericht", "<code>entsiegelung.bericht</code>", "diese Seiten, gedruckt mit Chrome"),
    ]
    quellen = [
        ("Luftbilder (DOP20), Oberflächen- und Geländemodell", "Landesamt für Geobasisinformation Sachsen (GeoSN)", "dl-de/by-2-0"),
        ("Stadtgrundkarte, Ortsteile", "Stadt Leipzig", "dl-de/by-2-0"),
        ("Einwohner im 100-m-Raster", "Zensus 2022, Statistische Ämter des Bundes und der Länder", "dl-de/by-2-0"),
        ("Oberflächentemperatur", "Landsat 8 und 9, USGS, über den Microsoft Planetary Computer", "gemeinfrei"),
        ("Parks, Schulen, Parkplätze, Brachen, Baustellen", "© OpenStreetMap-Mitwirkende", "ODbL"),
        ("Straßennamen", "Nominatim (OpenStreetMap)", "ODbL"),
        ("Titelbild (zugeschnitten)", f"{titelbild.AUTOR}, Wikimedia Commons (Link auf Seite 2)", "CC BY-SA 3.0"),
    ]
    return _seite(f, "technik", f"""
  <p class="unter">Alles aus offenen Daten, jeder Schritt mit einem Befehl nachzurechnen</p>
  <p class="lead">Der Code ist ein Python-Paket, jede Stufe ein Modul. Wer die Daten lädt, kann jede Zahl in
  diesem Bericht nachrechnen. Das Training lief auf einer kostenlosen Grafikkarte bei Kaggle, alles andere
  auf einem Laptop.</p>
  <h3>Rechenweg</h3>
  {_tabelle(["Stufe", "Modul", "was passiert"], [list(s) for s in schritte])}
  <h3>Daten und Lizenzen</h3>
  {_tabelle(["Was", "Von wem", "Lizenz"], [list(q) for q in quellen])}
  <p class="small">Code und Tabellen: {REPO}. Alle Rechnungen auf dem Stand der Luftbilder vom 9. März 2025;
  Landsat-Sommertage 2018 bis 2025.</p>""", bei)


def anhang_seite(f: Fakten, bei: dict) -> str:
    kat = f.katalog.groupby("ortsteil")["entsiegelbar_m2"].sum() / 1e4
    bm = f.baeume.groupby("ortsteil").size()
    o = f.ot.join(f.hitze["abweichung_c"]).join(f.gruen["anteil_luecke"])
    o["kat"], o["bm"] = kat.reindex(o.index).fillna(0), bm.reindex(o.index).fillna(0)
    o = o.sort_index()
    def tabelle(teil):
        return _tabelle(["Ortsteil", "ver&shy;siegelt", "Kronen", "Hitze °C", "ohne Park", "Kandi&shy;daten ha", "Bäume"],
                        [[n.replace("-", "-&#8203;"), f"{de(r['versiegelt_gesamt'])} %", f"{de(r['baumkrone'])} %",
                          grad(r["abweichung_c"]),
                          f"{de(r['anteil_luecke'])} %", de(r["kat"], 1), de(r["bm"]) if r["bm"] else "–"]
                         for n, r in teil.iterrows()], (1, 2, 3, 4, 5, 6))
    halb = (len(o) + 1) // 2
    return _seite(f, "anhang", f"""
  <p class="unter">Versiegelung, Hitze, Grün, Kandidaten und Bäume je Ortsteil</p>
  <p class="how">Versiegelt: Anteil der Fläche. Kronen: Anteil unter Baumkronen. Hitze: Boden mittags im
  Sommer, Grad über oder unter einem typischen Ort in Leipzig. Ohne Park: Anteil der Einwohner ohne
  öffentliche Grünfläche in 300 m. Kandidaten: entsiegelbare Fläche im Katalog. Bäume: Standorte der 1000
  Bäume des Optimierers.</p>
  <div class="halves">{tabelle(o.iloc[:halb])}{tabelle(o.iloc[halb:])}</div>""", bei)


SEITEN = {"versiegelung": versiegelung_seite, "messung": messung_seite, "ortsteile": ortsteile_seite,
          "hitze": hitze_seite, "gruen": gruen_seite, "hitzemodell": hitzemodell_seite,
          "kandidaten": kandidaten_seite, "nutzen": nutzen_seite, "auswahl": auswahl_seite,
          "baeume": baeume_seite, "grenzen": grenzen_seite, "technik": technik_seite, "anhang": anhang_seite}


def _bindestriche(seite: str) -> str:
    """In Titeln und Untertiteln Wörter mit Bindestrich nicht trennen („Stadt-Median“, „SGB-II-Quote“)."""
    def h1(m: re.Match) -> str:
        return re.sub(r">([^<>]*)<", lambda t: ">" + re.sub(
            r"(\S*\w-\w\S*)", r'<span style="white-space: nowrap">\1</span>', t[1]) + "<", m[0])
    return re.sub(r"<h1[^>]*>.*?</h1>|<p class=\"unter\">.*?</p>", h1, seite, flags=re.S)


def _kleben(seite: str) -> str:
    """Geschützte Leerzeichen, damit keine Zeile mit „%“, „m²“ oder „°C“ beginnt (nur im Text)."""
    def text(m: re.Match) -> str:
        t = m.group()
        t = re.sub(r"(\d) (%|m²|m³|°C|Grad|ha|mm|cm|m\b|km|Menschen|Flächen|Bäume|Jahren)", "\\1\u00a0\\2", t)
        t = re.sub(r"(?<=\d\.) (?=\w)|(?<=\d) (?=bis\b)", "\u00a0", t)  # „jeder 4. Weg“, „10 bis 20“
        return re.sub(r"\b(Seite|S\.|von|bis|ab) (\d)", "\\1\u00a0\\2", t)
    return re.sub(r">[^<>]+<", text, seite)


def dokument(f: Fakten) -> str:
    bei, nr = {}, 3
    for key, *_, n in KAPITEL:
        bei[key], nr = nr, nr + n
    seiten = [deckblatt(f, bei), inhalt_seite(f, bei)]
    for key, *_ in KAPITEL:
        if key == "steckbriefe":
            seiten += [steckbrief_seite(f, r, bei[key] + i, bei) for i, (_, r) in enumerate(f.wahl.iterrows())]
        else:
            seiten.append(SEITEN[key](f, bei))
    return (f'<!doctype html><html lang="de"><head><meta charset="utf-8"><title>{TITEL}</title>'
            f"<style>{_schrift_css()}</style>{UEBERLAUF}</head><body>{''.join(_bindestriche(_kleben(s)) for s in seiten)}</body></html>")


def _windows(pfad: Path) -> str:
    return subprocess.run(["wslpath", "-w", str(pfad)], capture_output=True, text=True, check=True).stdout.strip()


def drucken(seite: str, ziel: Path, bildschirm: Path | None = None) -> None:
    """Druckt das HTML mit Chrome (headless). Das HTML liegt neben dem Ziel, wo die Windows-Seite es
    lesen kann; das Ziel sollte deshalb unter /mnt/c liegen. Mit `bildschirm` zusätzlich ein PNG aller Seiten."""
    ziel.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ziel.parent, prefix=".bericht-") as ordner:
        quelle = Path(ordner) / "bericht.html"
        quelle.write_text(seite, encoding="utf-8")
        entwurf = Path(ordner) / "bericht.pdf"
        chrome = [CHROME, "--headless", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={CHROME_PROFILE}"]
        subprocess.run([*chrome, "--no-pdf-header-footer", f"--print-to-pdf={_windows(entwurf)}", _windows(quelle)],
                       check=True, capture_output=True, timeout=180)
        if not entwurf.exists():
            raise SystemExit("Chrome hat kein PDF geschrieben.")
        shutil.move(entwurf, ziel)
        dom = subprocess.run([*chrome, "--dump-dom", "--virtual-time-budget=5000", _windows(quelle)],
                             capture_output=True, timeout=180).stdout
        teile = dom.decode("utf-8", "replace").split('<section class="page')[1:]
        for nummer, teil in enumerate(teile, start=1):
            ueber = re.match(r'[^>]*data-overflow="(\d+)"', teil)
            if ueber:
                print(f"Seite {nummer} läuft {ueber.group(1)} mm in die Fußzeile.")
        if bildschirm is not None:
            bild = Path(ordner) / "seiten.png"
            subprocess.run([*chrome, "--force-device-scale-factor=1", f"--window-size=840,{len(teile) * 1168 + 30}",
                            f"--screenshot={_windows(bild)}", _windows(quelle)], check=True, capture_output=True,
                           timeout=180)
            shutil.move(bild, bildschirm)
    print(f"{ziel} ({len(teile)} Seiten, {ziel.stat().st_size // 1024} KB)")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Die Ergebnisse als PDF-Bericht drucken")
    parser.add_argument("ziel", type=Path, help="PDF-Datei, am besten unter /mnt/c")
    parser.add_argument("--bildschirm", type=Path, help="zusätzlich ein PNG aller Seiten")
    parser.add_argument("--abbildungen", nargs="*", choices=list(ABBILDUNGEN), metavar="GRUPPE",
                        help=f"Abbildungen neu zeichnen, ohne Angabe alle ({', '.join(ABBILDUNGEN)})")
    args = parser.parse_args(argv)
    if args.abbildungen is not None or not KOEPFE.exists():
        abbildungen_zeichnen(args.abbildungen)
    drucken(dokument(Fakten()), args.ziel, args.bildschirm)


if __name__ == "__main__":
    main()
