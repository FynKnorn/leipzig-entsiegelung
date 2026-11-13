# Entsiegeln und pflanzen: Wo wird Leipzig kühler?

Wo könnte Leipzig Asphalt und Pflaster aufbrechen und Bäume pflanzen, damit es im Sommer kühler wird und Regen versickert statt in den Kanal zu laufen? Das Projekt erkennt versiegelte Flächen auf den offenen Luftbildern Sachsens (20 cm je Pixel, mit Infrarot) per Bildsegmentierung, schätzt mit einem Hitzemodell, was Entsiegeln und Pflanzen bringt, und stellt daraus einen Katalog konkreter Flächen zusammen: Parkplätze, Schulhöfe, Höfe, Brachen. Am Ende steht ein PDF-Bericht für Laien.

Leipzig misst die Versiegelung schon selbst (Forschungsprojekt UrbanGreenEye, Daten nicht offen). Dieses Projekt fragt deshalb nicht nur „wie viel“, sondern vor allem „wo zuerst und mit welchem Nutzen“. Es ist unabhängig und nicht im Auftrag der Stadt entstanden.

<details>
<summary>English summary</summary>

Where could Leipzig remove asphalt and paving and plant trees to cool the city and let rain soak in? The project segments sealed surfaces in Saxony's open 20 cm aerial images (RGB + near infrared), estimates the cooling effect of unsealing and planting with a heat model (Landsat surface temperature), and builds a catalogue of concrete sites (car parks, schoolyards, courtyards, brownfields), published as a plain-language PDF report in German. Status: step 3 of 10 done (weak labels from the city base map and infrared, 400 random check points labelled by hand in a small browser quiz; a training-free rule of thumb gets 88 % of the test points right as sealed or not, the baseline the model has to beat).

</details>

![Probekachel Südvorstadt: Luftbild, Infrarot, Höhe und eine erste Faustregel](results/figures/probe_suedvorstadt.png)

## Stand

Schritt 4 fertig: Ein U-Net (ResNet-34 als Encoder, fünf Kanäle: Rot, Grün, Blau, Infrarot und Höhe über dem Boden) lernt auf Kaggle nur aus den schwachen Labels der 8 Trainingskacheln; die Luftbilder holt das Notebook selbst bei GeoSN. An den 282 Testpunkten liegt es zu 91 % richtig (Faustregel 88 %) und findet 81 % des Versiegelten statt 71 %. Den größten Sprung macht es bei Asphalt und Pflaster (84 statt 63 %), bei Schotter und Gleisbett liegt es dagegen öfter daneben (4 statt 7 von 11 Punkten). Gepaart gezählt liegt an 18 Punkten nur das Modell richtig, an 9 nur die Regel; das kann mit 12 % Wahrscheinlichkeit noch Zufall sein (exakter McNemar-Test). Zwei Läufe kommen auf dieselbe Quote: Lauf 1 (40 Epochen) und Lauf 2 (15 Epochen, Schatten-Regel und Äcker aus OpenStreetMap in den Labels, zufällige Helligkeit beim Training). Weiter geht es mit Lauf 2. Die Fehlerbilder zeigen, wo es hakt: Schotter (auch ein Solarpark), Gartenlauben in Kleingärten und tiefe Schatten; Waldboden im Auwald hält das Modell für Wasser.

![U-Net gegen Faustregel an 282 Prüfpunkten](results/figures/vergleich_unet-2.png)

Fehlerbilder: [versiegelt verwechselt](results/figures/fehler_versiegelt_unet-2.png), [fälschlich Wasser](results/figures/fehler_wasser_unet-2.png).

Schritt 3 fertig: Die Faustregel aus Schritt 1 liegt an 88 % der 282 Testpunkte richtig, wenn es nur um versiegelt oder nicht geht (95-%-Spanne 83 bis 91 %; an den 98 Validierungspunkten mit mehr Innenstadt 80 %). Sie findet 97 % des Unversiegelten, aber nur 71 % des Versiegelten und schätzt deshalb 28 % statt 37 % Versiegelung. Hauptgrund: Über 2,5 m nennt sie alles Baum, auch Straßenbäume über Asphalt (18 von 105 versiegelten Punkten); außerdem liegt die Grün-Schwelle im März fast bei null. Diese Zahlen muss das Modell in Schritt 4 schlagen. Nebenbei: Die schwachen Labels decken 57 % der Testpunkte ab und liegen dort zu 96 % richtig (versiegelt oder nicht); Asphalt und Schotter abseits der Karte bleiben meist unklar (39 von 60 Punkten), das muss das Modell selbst lernen.

![Messlatte: die Faustregel an 282 Prüfpunkten](results/figures/messlatte_faustregel.png)

Schritt 2 fertig: Schwache Labels für 12 Kacheln (8 Training, 4 Test) und 400 von Hand beantwortete Zufallspunkte (24 Minuten, 5 % „weiß nicht“). Erster Befund: In den vier Testkacheln sind rund 37 % des Bodens versiegelt (Gebäude 16 %, versiegelt 17 %, teilversiegelt 4 %; ± 6 Prozentpunkte, 282 Punkte).

![Schwache Labels in der Südvorstadt: Luftbild neben Label](results/figures/labels_schwach_3165688.png)

Schritt 1 fertig: Alle Daten sind offen und automatisch ladbar. Die Luftbilder für Leipzig sind vom 9. März 2025, also ohne Laub; Bäume erkennt man deshalb an der Höhe, nicht an der Farbe. Eine Faustregel ohne Training (Infrarot, Höhe, Gebäude aus der Stadtgrundkarte) trifft auf der Probekachel 92 % der bekannten Grünflächen und 94 % der Straßen. Sie ist die Messlatte für das Modell.

## Labels

Ein Label sagt je Pixel (20 cm), was am Boden ist: Gebäude, versiegelt (Asphalt, Beton, Platten, Pflaster), teilversiegelt (Schotter, Kies, Rasengitter, Gleisbett), Rasen und Wiese, offener Boden, Bäume, Wasser. Weil die Laubbäume im März kahl sind, zählt unter einem kahlen Baum der Boden darunter; „Bäume“ heißt nur, dass man den Boden nicht sieht (Nadelbäume, Hecken). Die Baumkronen kommen später aus der Höhe.

**Schwach** heißt: Ein Pixel bekommt nur dann eine Klasse, wenn Stadtgrundkarte und Luftbild zusammenpassen, sonst bleibt es unklar und zählt beim Training nicht. So ist rund die Hälfte des Bodens gelabelt. Höfe, Gewerbeflächen und Gehwege, über die die Karte nichts sagt, soll das Modell selbst lernen. Zwei Schwellen fürs Infrarot werden je Kachel an der Karte geeicht: Grün trennt bekannte Grünflächen von Straßen, „immergrün“ liegt über 90 % der kahlen Laubbäume der Karte (im März: Nadelbäume im Median 0,19, Laubbäume 0,07). Seit Schritt 4 gilt zusätzlich: Grün nur, wenn das Infrarot mindestens 10 Stufen über Rot liegt (im tiefen Schatten ist das Verhältnis verrauscht), und Äcker kommen auch aus OpenStreetMap, weil die Stadtgrundkarte nur 18 kennt; auf einem Acker ist alles offener Boden, was nicht klar grün ist.

**Von Hand** wird nicht ganze Fläche ausgemalt (auf 20 cm im März ist vieles nur zu schätzen), sondern an Zufallspunkten gefragt: Was liegt unter dem Kreuz am Boden? So prüft man üblicherweise, wie gut eine Karte aus Luftbildern stimmt. 300 Punkte liegen in den 4 Testkacheln (daran werden Faustregel und Modell bewertet), 100 in den Trainingskacheln (zum Einstellen des Modells). Weil die Punkte rein zufällig liegen, schätzen sie nebenbei auch, wie viel Boden versiegelt ist. Testkacheln teilen keine Kante mit Trainingskacheln. Das Modell lernt nur aus den schwachen Labels; wo es danach danebenliegt, lassen sich mit der Ausmal-Seite gezielt Stellen nachbessern.

| Satz | Kacheln (je 2 × 2 km) |
|---|---|
| Training | Südvorstadt, Zentrum, Grünau-Mitte, Plagwitz, Gohlis-Nord, Messe/Seehausen, Paunsdorf, Lützschena-Stahmeln |
| Test | Probstheida/Lößnig, Leutzsch/Wahren, Schönefeld-Ost, Holzhausen |

## Fahrplan

| | Schritt | Stand |
|---|---|---|
| 1 | Daten holen und prüfen: Luftbilder, Höhenmodelle, Stadtgrundkarte; Probekachel, Faustregel | fertig |
| 2 | Labels: schwache Labels aus Stadtgrundkarte und Faustregel, 400 Prüfpunkte von Hand, Testkacheln räumlich getrennt | fertig |
| 3 | Faustregel als Grundlinie: Genauigkeit je Klasse an den Prüfpunkten | fertig |
| 4 | Modell (U-Net) auf Kaggle trainieren, Vergleich mit der Faustregel, Fehlerbilder | fertig |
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
python -m entsiegelung.punkte auswahl  # 400 Prüfpunkte auslosen (references/punkte.csv)
python -m entsiegelung.punkte          # Punkte-Quiz starten, dann http://localhost:8765 in Chrome
python -m entsiegelung.ausmalen        # für später: Ausmal-Seite, um gezielt Stellen nachzubessern
python -m entsiegelung.messlatte       # Faustregel an den Prüfpunkten messen (~3 min), Tabelle und Abbildung
python -m entsiegelung.osm            # Äcker aus OpenStreetMap laden (für die Labels)
python -m entsiegelung.unet paket     # ZIP und Notebook für Kaggle auf den Desktop legen
python -m entsiegelung.vergleich      # U-Net gegen Faustregel an den Testpunkten, Abbildung
python -m entsiegelung.fehler         # Fehlerbilder: Luftbild und Modellkarte um falsche Punkte
pytest                                 # Tests
```

## Daten

| Was | Quelle | Lizenz |
|---|---|---|
| Luftbilder DOP20, 4 Kanäle (Rot, Grün, Blau, nahes Infrarot), Befliegung 9. März 2025 | [GeoSN, Batch-Download](https://www.geodaten.sachsen.de/batch-download-4719.html), geladen 12.11.2026 | dl-de/by-2-0, Quelle: GeoSN |
| Digitales Oberflächen- und Geländemodell, 1 m | GeoSN, wie oben | dl-de/by-2-0, Quelle: GeoSN |
| Digitale Stadtgrundkarte 1:1.000 (Gebäude, Straßen, Parkplätze, Wege, Einzelbäume, Grünflächen, Gewässer) | [Stadt Leipzig, Open Data](https://opendata.leipzig.de/dataset/digitale-stadtgrundkarte-leipzig-dsgk-5), Auszug vom 4.11.2026, geladen 12.11.2026 | dl-de/by-2-0, Quelle: Stadt Leipzig |
| Äcker (landuse=farmland) | [OpenStreetMap](https://www.openstreetmap.org) über die Overpass-API, geladen 13.11.2026 | ODbL, © OpenStreetMap-Mitwirkende |
| Ortsteile | [Stadt Leipzig, Statistik](https://static.leipzig.de/fileadmin/mediendatenbank/leipzig-de/Stadt/02.1_Dez1_Allgemeine_Verwaltung/12_Statistik_und_Wahlen/Geodaten/Ortsteile_Leipzig_UTM33N.json), geladen 12.11.2026 | dl-de/by-2-0, Quelle: Stadt Leipzig |

Eine Luftbild-Kachel (2 × 2 km) hat 360 MB, ganz Leipzig rund 42 GB. Die Kacheln werden deshalb später einzeln geladen, gerechnet und wieder gelöscht; gespeichert bleiben nur die Ergebnisse. Daten liegen in `data/` und sind nicht im Repo.

## Aufbau

Nach [Cookiecutter Data Science](https://cookiecutter-data-science.drivendata.org/).

| Ordner | Inhalt |
|---|---|
| `src/entsiegelung/` | Code: `geosn.py` (Daten aus Sachsen), `dsgk.py` (Stadtgrundkarte), `probe.py` (Probekachel und Faustregel), `labels.py` (schwache Labels), `labelbilder.py` (Abbildungen dazu), `punkte.py` und `punkte.html` (Punkte-Quiz), `ausmalen.py` und `ausmalen.html` (Ausmal-Seite für später), `messlatte.py` (Faustregel an den Prüfpunkten), `osm.py` (Äcker aus OpenStreetMap), `unet.py` (Modell, Training und Vorhersage für Kaggle), `vergleich.py` (Modell gegen Faustregel), `fehler.py` (Fehlerbilder), `plots.py` (Stil der Abbildungen) |
| `tests/` | Tests |
| `notebooks/` | `4.0-unet-kaggle.ipynb`: das Kaggle-Notebook (lädt die Luftbilder, trainiert, sagt vorher) |
| `models/` | Trainierte Modelle (nicht im Repo, 49 MB je Lauf) |
| `references/` | Eigene Arbeit: Prüfpunkte und Antworten dazu |
| `data/` | Daten (nicht im Repo) |
| `results/` | Abbildungen und Tabellen |
