# Entsiegeln und pflanzen: Wo wird Leipzig kühler?

Wo könnte Leipzig Asphalt und Pflaster aufbrechen und Bäume pflanzen, damit es im Sommer kühler wird und Regen versickert statt in den Kanal zu laufen? Das Projekt erkennt versiegelte Flächen auf den offenen Luftbildern Sachsens (20 cm je Pixel, mit Infrarot) per Bildsegmentierung, schätzt mit einem Hitzemodell, was Entsiegeln und Pflanzen bringt, und stellt daraus einen Katalog konkreter Flächen zusammen: Parkplätze, Schulhöfe, Höfe, Brachen. Am Ende steht ein PDF-Bericht für Laien.

Leipzig misst die Versiegelung schon selbst (Forschungsprojekt UrbanGreenEye, Daten nicht offen). Dieses Projekt fragt deshalb nicht nur „wie viel“, sondern vor allem „wo zuerst und mit welchem Nutzen“. Es ist unabhängig und nicht im Auftrag der Stadt entstanden.

<details>
<summary>English summary</summary>

Where could Leipzig remove asphalt and paving and plant trees to cool the city and let rain soak in? The project segments sealed surfaces in Saxony's open 20 cm aerial images (RGB + near infrared), estimates the cooling effect of unsealing and planting with a heat model (Landsat surface temperature), and builds a catalogue of concrete sites (car parks, schoolyards, courtyards, brownfields), published as a plain-language PDF report in German. Status: step 6 of 10 done. A U-Net trained only on weak labels gets 91 % of 282 hand-checked test points right (rule of thumb: 88 %). Applied to all of Leipzig, it finds 26.1 % of the city sealed (the city's own 2017 survey: 26.2 %), from 9 % to 88 % by district, with 19 % under tree canopy. 98,000 residents (16 %) have no public park or forest of at least 0.5 ha within 300 m (WHO benchmark). A heat model built on 21 cloud-free Landsat summer scenes explains 84 % of the variation in midday surface temperature per 100 m cell (linear, spatial cross-validation; gradient boosting 86 %); replacing 1,000 m² of asphalt with lawn and trees cools a 100 m cell by about 0.7 °C.

</details>

![Probekachel Südvorstadt: Luftbild, Infrarot, Höhe und eine erste Faustregel](results/figures/probe_suedvorstadt.png)

## Stand

Bericht (Entwurf vor der Prüfung von Hand): `python -m entsiegelung.bericht <ziel.pdf>` druckt 25 Seiten über Chrome, mit dem Titelblatt der Reihe „Leipzig in Daten“ (Foto von Wikimedia Commons, `python -m entsiegelung.titelbild`), von der Versiegelung über Hitze und Grünlücken bis zu den zehn Steckbriefen und den 1000 Bäumen, mit allen 63 Ortsteilen im Anhang.

Schritt 7 fertig: **Katalog und 1000 Bäume.** Kandidaten sind Schul- und Kitagelände, Plätze, Parkplätze, Brachen und Höfe im Blockinneren (aus OpenStreetMap und Stadtgrundkarte), ohne Fahrbahnen, Gebäude, Sportplätze und Parkstreifen; Flächen auf Baustellen oder über Tiefgaragen bekommen einen Hinweis. Vermessen mit der 20-cm-Karte aus Schritt 5 sind das **2.591 Flächen mit zusammen 472 ha Asphalt, Pflaster und Schotter**, davon 269 ha auf Parkplätzen. Für jede Fläche rechnet das Hitzemodell aus Schritt 6, was Rasen und Bäume (Kronen über der halben Freifläche) bringen: der **Kühlnutzen** ist Abkühlung mal Einwohner. Höfe bringen je Hektar fünfmal so viel wie Parkplätze, weil dort viel mehr Menschen wohnen. Der [Katalog](results/katalog/README.md) hat zehn Steckbriefe, je Art die stärkste Fläche und einen Schnellgewinn bis 1.000 m², nur Flächen, die überwiegend versiegelt sind. Der Optimierer „1000 Bäume“ setzt Baum für Baum auf versiegelte 10-m-Zellen (Kandidatenflächen und Parkstreifen): **klug verteilt bringen sie 1,5-mal so viel Kühlnutzen wie gleich viele je Ortsteil und fast fünfmal so viel wie zufällig verteilt** ([Liste der Standorte](results/katalog/baeume.csv)).

![Kandidatenflächen in ganz Leipzig](results/figures/kandidaten.png)

![Nutzen je Kandidatenfläche](results/figures/nutzen.png)

![Optimierer 1000 Bäume](results/figures/baeume.png)

Schritt 6 fertig: **Hitzekarte und Hitzemodell.** Grundlage sind 21 wolkenfreie Sommertage 2018–2025 (Landsat 8 und 9, Oberflächentemperatur gegen 12 Uhr; von 49 Sommerszenen nur die, auf denen mindestens 90 % des Stadtgebiets klar sind), jede Szene als Abweichung vom Stadt-Median, damit heiße und milde Tage gleich zählen. Am heißesten ist der Boden in Zentrum-Ost (+4,5 °C im Mittel), Plagwitz (+3,3) und Neulindenau (+3,1), am kühlsten in Connewitz mit dem Auwald (−4,2). **86.000 Menschen (14 %) wohnen in 100-m-Zellen, deren Boden mittags mehr als 3 Grad über dem Median liegt.** Das Hitzemodell erklärt die Karte je 100-m-Feld (so fein misst das Wärmeband wirklich) aus der Bodenbedeckung von Schritt 5, im Feld und im Umkreis von 7 × 7 Feldern, geprüft an zurückgehaltenen 2-km-Kacheln: Das lineare Modell erklärt 84 % der Unterschiede (mittlerer Fehler 0,9 °C), Gradient Boosting als Gegenprobe 86 % (0,9 °C); nur mit dem Mittelwert läge man 2,4 °C daneben. Ein Feld ganz aus Dächern wäre 4,1 Grad wärmer als der Median, Asphalt und Pflaster +2,3, Rasen ±0, Rasen unter Bäumen −4,4, Wasser −6,7. **Szenarien für 1.000 m² (etwa 40 Stellplätze) auf einem 100-m-Feld: Asphalt wird Rasen −0,2 °C, Rasen mit Bäumen −0,7 °C, nur Bäume über dem Asphalt −0,5 °C** (Boosting: −0,2, −0,6, −0,4). Dazu wird es rundherum etwas kühler: die 48 Nachbarfelder im Umkreis von 350 m zusammen um noch einmal 0,9 bis 1,5 Grad, also je Feld nur 0,02 bis 0,03. Dieser Teil schwankt je nach Modellvariante und zählt im Katalog nur als Zusatz. Wichtig: Gemessen ist die Oberfläche gegen Mittag, nicht die Lufttemperatur.

![Hitzekarte: Oberflächentemperatur mittags im Sommer, Abweichung vom Stadt-Median](results/figures/leipzig_hitze.png)

![Hitzemodell: was heizt, was kühlt, was 1.000 m² bringen](results/figures/hitzemodell.png)

Schritt 5 fertig: Das Modell aus Lauf 2 hat auf Kaggle alle 116 Kacheln gerechnet (67 s je Kachel, gut 2 Stunden; an den Testpunkten wieder 91 % richtig). **26,1 % von Leipzig sind versiegelt** (Gebäude 11,9 %, Asphalt, Beton, Pflaster 12,7 %, Schotter und Gleisbett 1,4 %), von 9 % in Hartmannsdorf-Knautnaundorf bis 88 % im Zentrum; 19 der 63 Ortsteile sind zu mehr als der Hälfte versiegelt. 19 % der Stadt liegen unter Baumkronen (aus der Höhe über dem Boden; 91 % der 74.000 einzeln aufgemessenen Bäume der Stadtgrundkarte in 12 Kacheln haben im Umkreis von 1 m eine Krone). Vorher korrigiert: Das Modell hält dunklen Waldboden unter kahlen Bäumen, Kunstrasen und tiefe Schatten für Wasser (1.159 ha). Wasser zählt deshalb nur, wo Stadtgrundkarte oder OpenStreetMap ein Gewässer kennen; sonst bekommt der Pixel die häufigste andere Bodenklasse seiner 10-m-Zelle.

Abgleich: Die Stadt kam 2017 mit den Wasserwerken auf 26,2 % (Luftbild, ganzes Stadtgebiet, mit Gebäuden), fast genau unser Wert. CORRECTIV nennt im Städtevergleich 31,2 % (Sentinel-2, 10 m, Mai 2024) und auf einer Leipzig-Seite 49,2 % ohne Angabe der Methode; die Deutsche Umwelthilfe 44,9 %, aber nur für Siedlungs- und Verkehrsfläche. Die großen Unterschiede kommen also vor allem daher, was gezählt wird und worauf man es bezieht ([Tabelle](results/tables/abgleich_versiegelung.csv)).

![Versiegelung in 10-m-Zellen, ganz Leipzig](results/figures/leipzig_versiegelung.png)

Grünlücken: **98.000 Menschen (16 %) haben keinen öffentlichen Park und keinen Wald ab 0,5 ha in 300 m Luftlinie** (Maßstab der WHO; Einwohner aus dem Zensus 2022, Parks aus OpenStreetMap und Stadtgrundkarte, gezählt nur, wo das Luftbild auch Grün oder Baumschatten zeigt). Die meisten in Altlindenau (9.000, 52 %) und Eutritzsch (8.500, 58 %); 9 Ortsteile haben keine Lücke. Zwei Arten von Lücken: dichte Altbauviertel mit wenig Grün überhaupt (Altlindenau, Zentrum-Süd, Plagwitz: 30 % grün oder beschattet im 300-m-Umkreis) und Ortsteile am Stadtrand mit viel privatem Grün, aber ohne Park (Lindenthal: 69 %). Zählt man jeden grünen Hof mit, hätte fast niemand eine Lücke (0,1 %).

![Grünlücken: wer keinen Park oder Wald in 300 m hat](results/figures/leipzig_gruenluecken.png)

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
| 5 | Ganz Leipzig: Versiegelung, Baumkronen, Grün je Ortsteil, Grünlücken; Abgleich mit Stadt (26 %), CORRECTIV und Umwelthilfe | fertig |
| 6 | Hitzemodell aus Landsat-Sommerszenen, Szenarien „entsiegeln“ und „pflanzen“ | fertig |
| 7 | Katalog mit 10 Steckbriefen, Optimierer „1000 Bäume“ | fertig |
| 8 | Prüfung von Hand: Zufallspunkte, Schreibtisch-Check, Feldcheck der Top 5 | |
| 9 | Schaubilder und PDF-Bericht | Entwurf |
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
python -m entsiegelung.osm acker      # Äcker aus OpenStreetMap laden (für die Labels); ebenso wasser, gruen
python -m entsiegelung.unet paket     # ZIP und Notebook für Kaggle auf den Desktop legen
python -m entsiegelung.vergleich      # U-Net gegen Faustregel an den Testpunkten, Abbildung
python -m entsiegelung.fehler         # Fehlerbilder: Luftbild und Modellkarte um falsche Punkte
python -m entsiegelung.stadt paket    # ZIP und Notebook 5.0 für Kaggle: alle 116 Kacheln vorhersagen (~2 h GPU)
python -m entsiegelung.bedeckung auspacken <zip>  # Kaggle-Ausgabe nach data/interim/leipzig
python -m entsiegelung.bedeckung      # je Ortsteil auswerten, Abgleich, Karte (~8 min)
python -m entsiegelung.gruenluecken   # Grünlücken je Zensus-Zelle und Ortsteil, Karte
python -m entsiegelung.hitze laden    # Landsat-Sommerszenen 2018–2025 laden (~10 min)
python -m entsiegelung.hitze          # Hitzekarte, je Ortsteil, Abbildung
python -m entsiegelung.hitzemodell    # Hitzemodell, Prüfung, Szenarien, Abbildung (~1 min)
pytest                                 # Tests
```

## Daten

| Was | Quelle | Lizenz |
|---|---|---|
| Luftbilder DOP20, 4 Kanäle (Rot, Grün, Blau, nahes Infrarot), Befliegung 9. März 2025 | [GeoSN, Batch-Download](https://www.geodaten.sachsen.de/batch-download-4719.html), geladen 12.11.2026 | dl-de/by-2-0, Quelle: GeoSN |
| Digitales Oberflächen- und Geländemodell, 1 m | GeoSN, wie oben | dl-de/by-2-0, Quelle: GeoSN |
| Digitale Stadtgrundkarte 1:1.000 (Gebäude, Straßen, Parkplätze, Wege, Einzelbäume, Grünflächen, Gewässer) | [Stadt Leipzig, Open Data](https://opendata.leipzig.de/dataset/digitale-stadtgrundkarte-leipzig-dsgk-5), Auszug vom 4.11.2026, geladen 12.11.2026 | dl-de/by-2-0, Quelle: Stadt Leipzig |
| Äcker, Gewässer, öffentliches Grün (Parks, Gärten, Spielplätze, Wald; ohne private Flächen) | [OpenStreetMap](https://www.openstreetmap.org) über die Overpass-API, geladen 13.11.2026 | ODbL, © OpenStreetMap-Mitwirkende |
| Ortsteile | [Stadt Leipzig, Statistik](https://static.leipzig.de/fileadmin/mediendatenbank/leipzig-de/Stadt/02.1_Dez1_Allgemeine_Verwaltung/12_Statistik_und_Wahlen/Geodaten/Ortsteile_Leipzig_UTM33N.json), geladen 12.11.2026 | dl-de/by-2-0, Quelle: Stadt Leipzig |
| Einwohner in 100-m-Zellen, Zensus 2022 | [Destatis, Gitterdaten](https://www.destatis.de/static/DE/zensus/gitterdaten/Zensus2022_Bevoelkerungszahl.zip), geladen 5.11.2026 | dl-de/by-2-0, Statistische Ämter des Bundes und der Länder |
| Oberflächentemperatur Landsat 8 und 9, Collection 2 Level 2 (Band ST_B10, 30 m; Wärmeband misst auf 100 m), 21 klare Sommerszenen 2018–2025 | [USGS](https://www.usgs.gov/landsat-missions/landsat-collection-2-level-2-science-products) über den [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com/dataset/landsat-c2-l2), geladen 13.11.2026 | gemeinfrei, Quelle: U.S. Geological Survey |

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
