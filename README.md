# Entsiegeln und pflanzen: Wo wird Leipzig kühler?

Wo könnte Leipzig Asphalt und Pflaster aufbrechen und Bäume pflanzen, damit es im Sommer kühler wird und Regen versickert statt in den Kanal zu laufen? Das Projekt erkennt versiegelte Flächen auf den offenen Luftbildern Sachsens (20 cm je Pixel, mit Infrarot) per Bildsegmentierung, schätzt mit einem Hitzemodell, was Entsiegeln und Pflanzen bringt, und stellt daraus einen Katalog konkreter Flächen zusammen: Parkplätze, Schulhöfe, Höfe, Brachen. Am Ende steht ein PDF-Bericht für Laien.

Leipzig misst die Versiegelung schon selbst (Forschungsprojekt UrbanGreenEye, Daten nicht offen). Dieses Projekt fragt deshalb nicht nur „wie viel“, sondern vor allem „wo zuerst und mit welchem Nutzen“. Es ist unabhängig und nicht im Auftrag der Stadt entstanden.

<details>
<summary>English summary</summary>

Where could Leipzig remove asphalt and paving and plant trees to cool the city and let rain soak in? The project segments sealed surfaces in Saxony's open 20 cm aerial images (RGB + near infrared), estimates the cooling effect of unsealing and planting with a heat model (Landsat surface temperature), and builds a catalogue of concrete sites (car parks, schoolyards, courtyards, brownfields), published as a plain-language PDF report in German. Status: step 1 of 10 (data access and a first rule-based baseline).

</details>

![Probekachel Südvorstadt: Luftbild, Infrarot, Höhe und eine erste Faustregel](results/figures/probe_suedvorstadt.png)

## Stand

Schritt 1 fertig: Alle Daten sind offen und automatisch ladbar. Die Luftbilder für Leipzig sind vom 9. März 2025, also ohne Laub; Bäume erkennt man deshalb an der Höhe, nicht an der Farbe. Eine Faustregel ohne Training (Infrarot, Höhe, Gebäude aus der Stadtgrundkarte) trifft auf der Probekachel 92 % der bekannten Grünflächen und 94 % der Straßen. Sie ist die Messlatte für das Modell.

## Fahrplan

| | Schritt | Stand |
|---|---|---|
| 1 | Daten holen und prüfen: Luftbilder, Höhenmodelle, Stadtgrundkarte; Probekachel, Faustregel | fertig |
| 2 | Labels: schwache Labels aus Stadtgrundkarte und Faustregel, Ausmal-Seite, rund 40 Kacheln von Hand, Test-Ortsteile getrennt | |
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
pytest                                 # Tests
```

## Daten

| Was | Quelle | Lizenz |
|---|---|---|
| Luftbilder DOP20, 4 Kanäle (Rot, Grün, Blau, nahes Infrarot), Befliegung 9. März 2025 | [GeoSN, Batch-Download](https://www.geodaten.sachsen.de/batch-download-4719.html), geladen 12.11.2026 | dl-de/by-2-0, Quelle: GeoSN |
| Digitales Oberflächen- und Geländemodell, 1 m | GeoSN, wie oben | dl-de/by-2-0, Quelle: GeoSN |
| Digitale Stadtgrundkarte 1:1.000 (Gebäude, Straßen, Parkplätze, Wege, Einzelbäume, Grünflächen, Gewässer) | [Stadt Leipzig, Open Data](https://opendata.leipzig.de/dataset/digitale-stadtgrundkarte-leipzig-dsgk-5), Auszug vom 4.11.2026, geladen 12.11.2026 | dl-de/by-2-0, Quelle: Stadt Leipzig |

Eine Luftbild-Kachel (2 × 2 km) hat 360 MB, ganz Leipzig rund 42 GB. Die Kacheln werden deshalb später einzeln geladen, gerechnet und wieder gelöscht; gespeichert bleiben nur die Ergebnisse. Daten liegen in `data/` und sind nicht im Repo.

## Aufbau

Nach [Cookiecutter Data Science](https://cookiecutter-data-science.drivendata.org/).

| Ordner | Inhalt |
|---|---|
| `src/entsiegelung/` | Code: `geosn.py` (Daten aus Sachsen), `dsgk.py` (Stadtgrundkarte), `probe.py` (Probekachel und Faustregel), `plots.py` (Stil der Abbildungen) |
| `tests/` | Tests |
| `notebooks/` | Notebooks zum Ausprobieren |
| `data/` | Daten (nicht im Repo) |
| `results/` | Abbildungen und Tabellen |
