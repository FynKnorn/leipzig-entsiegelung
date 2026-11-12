# Entsiegeln und pflanzen: Wo wird Leipzig kühler?

Wo könnte Leipzig Asphalt und Pflaster aufbrechen und Bäume pflanzen, damit es im Sommer kühler wird und Regen versickert statt in den Kanal zu laufen? Das Projekt erkennt versiegelte Flächen auf den offenen Luftbildern Sachsens (20 cm je Pixel, mit Infrarot) per Bildsegmentierung, schätzt mit einem Hitzemodell, was Entsiegeln und Pflanzen bringt, und stellt daraus einen Katalog konkreter Flächen zusammen: Parkplätze, Schulhöfe, Höfe, Brachen. Am Ende steht ein PDF-Bericht für Laien.

Leipzig misst die Versiegelung schon selbst (Forschungsprojekt UrbanGreenEye, Daten nicht offen). Dieses Projekt fragt deshalb nicht nur „wie viel“, sondern vor allem „wo zuerst und mit welchem Nutzen“. Es ist unabhängig und nicht im Auftrag der Stadt entstanden.

<details>
<summary>English summary</summary>

Where could Leipzig remove asphalt and paving and plant trees to cool the city and let rain soak in? The project segments sealed surfaces in Saxony's open 20 cm aerial images (RGB + near infrared), estimates the cooling effect of unsealing and planting with a heat model (Landsat surface temperature), and builds a catalogue of concrete sites (car parks, schoolyards, courtyards, brownfields), published as a plain-language PDF report in German. Status: step 2 of 10 (weak labels from the city base map and infrared, a browser page for correcting 40 sample squares by hand).

</details>

![Probekachel Südvorstadt: Luftbild, Infrarot, Höhe und eine erste Faustregel](results/figures/probe_suedvorstadt.png)

## Stand

Schritt 2 läuft: Schwache Labels für 12 Kacheln (8 Training, 4 Test) sind fertig, dazu eine Ausmal-Seite, auf der 40 Ausschnitte von je 100 × 100 m von Hand korrigiert werden. Das Ausmalen steht noch aus.

![Schwache Labels in der Südvorstadt: Luftbild neben Label](results/figures/labels_schwach_3165688.png)

Schritt 1 fertig: Alle Daten sind offen und automatisch ladbar. Die Luftbilder für Leipzig sind vom 9. März 2025, also ohne Laub; Bäume erkennt man deshalb an der Höhe, nicht an der Farbe. Eine Faustregel ohne Training (Infrarot, Höhe, Gebäude aus der Stadtgrundkarte) trifft auf der Probekachel 92 % der bekannten Grünflächen und 94 % der Straßen. Sie ist die Messlatte für das Modell.

## Labels

Ein Label sagt je Pixel (20 cm), was am Boden ist: Gebäude, versiegelt (Asphalt, Beton, Platten, Pflaster), teilversiegelt (Schotter, Kies, Rasengitter, Gleisbett), Rasen und Wiese, offener Boden, Bäume, Wasser. Weil die Laubbäume im März kahl sind, zählt unter einem kahlen Baum der Boden darunter; „Bäume“ heißt nur, dass man den Boden nicht sieht (Nadelbäume, Hecken). Die Baumkronen kommen später aus der Höhe.

**Schwach** heißt: Ein Pixel bekommt nur dann eine Klasse, wenn Stadtgrundkarte und Luftbild zusammenpassen, sonst bleibt es unklar und zählt beim Training nicht. So ist rund die Hälfte des Bodens gelabelt. Höfe, Gewerbeflächen und Gehwege, über die die Karte nichts sagt, soll das Modell selbst lernen. Zwei Schwellen fürs Infrarot werden je Kachel an der Karte geeicht: Grün trennt bekannte Grünflächen von Straßen, „immergrün“ liegt über 90 % der kahlen Laubbäume der Karte (im März: Nadelbäume im Median 0,19, Laubbäume 0,07).

**Von Hand** werden 40 Ausschnitte korrigiert: 20 zufällig in den 4 Testkacheln (für eine ehrliche Prüfung) und 20 in den 8 Trainingskacheln (mit Häusern drin). Testkacheln teilen keine Kante mit Trainingskacheln.

| Satz | Kacheln (je 2 × 2 km) |
|---|---|
| Training | Südvorstadt, Zentrum, Grünau-Mitte, Plagwitz, Gohlis-Nord, Messe/Seehausen, Paunsdorf, Lützschena-Stahmeln |
| Test | Probstheida/Lößnig, Leutzsch/Wahren, Schönefeld-Ost, Holzhausen |

## Fahrplan

| | Schritt | Stand |
|---|---|---|
| 1 | Daten holen und prüfen: Luftbilder, Höhenmodelle, Stadtgrundkarte; Probekachel, Faustregel | fertig |
| 2 | Labels: schwache Labels aus Stadtgrundkarte und Faustregel, Ausmal-Seite, 40 Ausschnitte von Hand, Testkacheln räumlich getrennt | läuft: Labels und Seite fertig, Ausmalen offen |
| 3 | Faustregel als Grundlinie: Genauigkeit je Klasse auf den Handlabels | |
| 4 | Modell (U-Net) auf Kaggle trainieren, Vergleich mit der Faustregel, Fehlerbilder | |
| 5 | Ganz Leipzig: Versiegelung, Baumkronen, Grün je Ortsteil, Grünlücken; Abgleich mit 26 % (Stadt) und 49 % (CORRECTIV) | |
| 6 | Hitzemodell aus Landsat-Sommerszenen, Szenarien „entsiegeln“ und „pflanzen“ | |
| 7 | Katalog mit 10 Steckbriefen, Optimierer „1000 Bäume“ | |
| 8 | Prüfung von Hand: Zufallspunkte, Schreibtisch-Check, Feldcheck der Top 5 | |
| 9 | Schaubilder und PDF-Bericht | |
| 10 | Optional: Transfer nach Berlin, Abgleich mit Bürger-Thermometern (Sensor-Projekt) | |

## Einrichten

```bash
conda env create -f environment.yml
conda activate leipzig-entsiegelung
```

Nach Änderungen an `environment.yml`:

```bash
conda env update -f environment.yml --prune
```

## Befehle

```bash
python -m entsiegelung.geosn kacheln   # welche 2-km-Kacheln zu Leipzig gehören (116)
python -m entsiegelung.geosn probe     # Probekachel laden: Luftbild, Oberflächen- und Geländemodell
python -m entsiegelung.dsgk            # Stadtgrundkarte laden, nötige Ebenen als Parquet (84 MB)
python -m entsiegelung.probe           # Abbildung der Probekachel mit Faustregel
python -m entsiegelung.labels alle     # 12 Kacheln laden, schwache Labels rechnen (je ~4 min)
python -m entsiegelung.labels vorschau # Abbildung: Luftbild neben schwachem Label
python -m entsiegelung.ausmalen auswahl  # 40 Ausschnitte auslosen (references/ausschnitte.csv)
python -m entsiegelung.ausmalen        # Ausmal-Seite starten, dann http://localhost:8765 in Chrome
pytest                                 # Tests
```

## Daten

| Was | Quelle | Lizenz |
|---|---|---|
| Luftbilder DOP20, 4 Kanäle (Rot, Grün, Blau, nahes Infrarot), Befliegung 9. März 2025 | [GeoSN, Batch-Download](https://www.geodaten.sachsen.de/batch-download-4719.html), geladen 12.11.2026 | dl-de/by-2-0, Quelle: GeoSN |
| Digitales Oberflächen- und Geländemodell, 1 m | GeoSN, wie oben | dl-de/by-2-0, Quelle: GeoSN |
| Digitale Stadtgrundkarte 1:1.000 (Gebäude, Straßen, Parkplätze, Wege, Einzelbäume, Grünflächen, Gewässer) | [Stadt Leipzig, Open Data](https://opendata.leipzig.de/dataset/digitale-stadtgrundkarte-leipzig-dsgk-5), Auszug vom 4.11.2026, geladen 12.11.2026 | dl-de/by-2-0, Quelle: Stadt Leipzig |

| Ortsteile | [Stadt Leipzig, Statistik](https://static.leipzig.de/fileadmin/mediendatenbank/leipzig-de/Stadt/02.1_Dez1_Allgemeine_Verwaltung/12_Statistik_und_Wahlen/Geodaten/Ortsteile_Leipzig_UTM33N.json), geladen 12.11.2026 | dl-de/by-2-0, Quelle: Stadt Leipzig |

Eine Luftbild-Kachel (2 × 2 km) hat 360 MB, ganz Leipzig rund 42 GB. Die Kacheln werden deshalb später einzeln geladen, gerechnet und wieder gelöscht; gespeichert bleiben nur die Ergebnisse. Daten liegen in `data/` und sind nicht im Repo.

## Aufbau

Nach [Cookiecutter Data Science](https://cookiecutter-data-science.drivendata.org/).

| Ordner | Inhalt |
|---|---|
| `src/entsiegelung/` | Code: `geosn.py` (Daten aus Sachsen), `dsgk.py` (Stadtgrundkarte), `probe.py` (Probekachel und Faustregel), `labels.py` (schwache Labels), `labelbilder.py` (Abbildungen dazu), `ausmalen.py` und `ausmalen.html` (Ausmal-Seite), `plots.py` (Stil der Abbildungen) |
| `tests/` | Tests |
| `notebooks/` | Notebooks zum Ausprobieren |
| `references/` | Eigene Arbeit: Liste der 40 Ausschnitte, Handlabels (PNG, eine Klassennummer je Pixel) |
| `data/` | Daten (nicht im Repo) |
| `results/` | Abbildungen und Tabellen |
