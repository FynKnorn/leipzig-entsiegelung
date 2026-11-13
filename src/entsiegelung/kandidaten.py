"""Schritt 7a: Kandidatenflächen für den Katalog.

Wo ließe sich Boden entsiegeln? Gesucht sind Flächen, die versiegelt sind, aber kein Gebäude und
keine Fahrbahn. Fünf Arten, jede aus offenen Daten abgegrenzt:

- Schulen und Kitas: Gelände aus OpenStreetMap (amenity=school/kindergarten)
- Plätze: Plätze und Marktplätze der Stadtgrundkarte, Plätze und Fußgängerzonen aus OSM
- Parkplätze: ebenerdige Parkplätze aus OSM und Stadtgrundkarte, dazu Stellplätze der
  Stadtgrundkarte außerhalb des Straßenraums. Parkstreifen am Straßenrand (gut die Hälfte der
  Stellplätze, dazu schmale oder lang gestreckte Parkreihen an einer Straße) gehören nicht dazu, sie kommen beim
  Optimierer „1000 Bäume“ dran.
- Brachen: OSM landuse=brownfield
- Höfe im Blockinneren: Baublöcke (Flächen zwischen Straßen, Gleisen und Gewässern der
  Stadtgrundkarte) von 0,2 bis 5 ha, deren Rand zu mindestens 50 % bebaut ist; Kandidat ist alles
  im Block außer den Gebäuden und einem 10-m-Streifen am Blockrand (Gehweg, Vorgarten, Einfahrt).
  Lose Bebauung (Platte, Eigenheime) fällt damit heraus.

Überlappen sich Flächen, gilt die erste Art in ARTEN, damit keine Fläche doppelt zählt.
Sportplätze und Laufbahnen (OSM) werden herausgeschnitten: die entsiegelt niemand. Liegt eine
Fläche zu mindestens einem Viertel auf einer Baustelle oder über einer Tiefgarage (OSM), bekommt
sie einen Hinweis und keinen Steckbrief (Schritt 7c).

Dann zählt die 20-cm-Karte aus Schritt 5 (mit Wasser-Korrektur und Baumkronen) je Fläche, wie
viele m² versiegelt, teilversiegelt, grün usw. sind. Entsiegelbar = versiegelt + teilversiegelt.
In den Katalog kommt eine Fläche ab MIN_M2 entsiegelbarer Fläche.

Ergebnis: data/processed/kandidaten.parquet (Umrisse und Zahlen), results/tables/kandidaten_arten.csv,
Abbildung results/figures/kandidaten.png

    python -m entsiegelung.kandidaten           # abgrenzen, messen (rund 10 min), Karte
    python -m entsiegelung.kandidaten karte     # nur die Karte neu
"""

import sys
import time

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from rasterio import features
from rasterio.transform import Affine, array_bounds

from entsiegelung import bedeckung, config, dsgk, osm

ZIEL = config.DATA_DIR / "processed" / "kandidaten.parquet"
TABELLE = config.TABLES_DIR / "kandidaten_arten.csv"

ARTEN = {  # Reihenfolge = Vorrang bei Überlappung; Name und Farbe für Tabellen und Karten
    "schule": ("Schulen und Kitas", "#2a78d6"),
    "platz": ("Plätze", "#b03a8c"),
    "parkplatz": ("Parkplätze", "#eb6834"),
    "brache": ("Brachen", "#7a6650"),
    "hof": ("Höfe im Blockinneren", "#c9a227"),
}
MIN_M2 = 200                  # so viel entsiegelbare Fläche braucht ein Kandidat (etwa 8 Stellplätze)
BLOCK_HA = (0.2, 5.0)         # Größe der Baublöcke für Höfe
RAND_BEBAUT = 0.5             # Anteil des Blockrands, der bebaut sein muss
RAND_M = 4                    # so nah muss ein Gebäude am Blockrand stehen
INNEN_M = 10                  # Streifen am Blockrand, der nicht zum Hof zählt
SPLITTER_M2 = 100             # kleinere Reste eines Hofs nach dem Ausschneiden fallen weg
NEBENGEBAEUDE = {"Garage", "Gartenhaus", "Schuppen", "Treibhaus, Gewaechshaus", "Stall",
                 "Umformer, Transformatorenstation"}  # zählen nicht als Blockrand
PARKSTREIFEN = {"street_side", "lane", "on_kerb", "half_on_kerb", "shoulder"}
STREIFEN_BREITE = 7           # schmaler und an einer Straße: Parkstreifen, kein Parkplatz
STREIFEN_LAENGE = (8, 20)     # mehr als 8-mal so lang wie breit, schmaler als 20 m, an einer Straße:
                              # Parkreihe am oder im Straßenraum (zwei Reihen Querparker und Fahrgasse)
STREIFEN = 2000               # so viele Pixelzeilen auf einmal rastern (Speicher)
KLASSEN = bedeckung.KLASSEN   # gebaeude … wasser, Nummern 1–7
HINWEISE = {"baustelle": "Baustelle laut OpenStreetMap", "tiefgarage": "Tiefgarage darunter"}
UEBERLAPP = 0.25              # ab diesem Anteil der Fläche gilt ein Hinweis
UEBERWIEGEND = 50             # Prozent der Freifläche, die für einen Steckbrief versiegelt sein müssen


def _verschmelzen(teile: gpd.GeoDataFrame, spalten: list) -> gpd.GeoDataFrame:
    """Überlappende oder sich berührende Flächen zu einer machen; Merkmale von der Teilfläche
    mit der größten Überdeckung (bei Schulen die Schule vor der Kita)."""
    ganz = shapely.union_all(teile.geometry.buffer(0.5).values)
    df = gpd.GeoDataFrame(geometry=[ganz], crs=config.CRS).explode(index_parts=False)
    df = df.set_geometry(df.buffer(-0.5)).reset_index(drop=True)
    df = df[~df.is_empty]
    if spalten:
        paar = gpd.sjoin(df, teile[spalten + ["geometry"]], predicate="intersects").reset_index()
        paar["rang"] = teile.geometry.area.reindex(paar["index_right"]).to_numpy()
        if "amenity" in paar:
            paar["rang"] += np.where(paar["amenity"] == "school", 1e9, 0)
        paar = paar.sort_values("rang", ascending=False).drop_duplicates("index")
        df = df.join(paar.set_index("index")[spalten])
    return df


def schulen() -> gpd.GeoDataFrame:
    df = _verschmelzen(osm.flaechen("schule"), ["name", "amenity"])
    df["zusatz"] = df["amenity"].map({"school": "Schule", "kindergarten": "Kita"})
    return df.drop(columns="amenity")


def plaetze() -> gpd.GeoDataFrame:
    stadt = dsgk.ebene("verkehrsanlage")
    stadt = stadt[stadt["art"].isin({"Platz", "Marktplatz"})].assign(name=None, highway=None)
    teile = pd.concat([osm.flaechen("platz"), stadt], ignore_index=True)
    df = _verschmelzen(teile, ["name", "highway"])
    df["zusatz"] = np.where(df["highway"] == "pedestrian", "Fußgängerzone", "Platz")
    return df.drop(columns="highway")


def _im_strassenraum(df: gpd.GeoDataFrame) -> np.ndarray:
    raum = dsgk.ebene("strasse").sindex
    return np.isin(np.arange(len(df)), raum.query(df.representative_point(), predicate="within")[0])


def _parkflaechen() -> tuple[gpd.GeoDataFrame, np.ndarray]:
    """Parkflächen außerhalb des Straßenraums, verschmolzen, und welche davon Parkreihen an der Straße sind."""
    vo = osm.flaechen("parkplatz")
    vo = vo[~vo["parking"].isin(PARKSTREIFEN)].reset_index(drop=True)
    vo = vo[~_im_strassenraum(vo)]
    anlagen = dsgk.ebene("verkehrsanlage")
    platz = anlagen[anlagen["art"] == "Parkplatz"].reset_index(drop=True)
    stell = anlagen[anlagen["art"] == "Stellplatz"].reset_index(drop=True)
    stell = stell[~_im_strassenraum(stell)]
    teile = pd.concat([vo, platz.assign(name=None, access=None), stell.assign(name=None, access=None)],
                      ignore_index=True)
    df = _verschmelzen(teile, ["name", "access"]).reset_index(drop=True)
    # Parkstreifen, die die Stadtgrundkarte nicht zum Straßenraum zählt (Mittelstreifen, Buchten)
    breite = 2 * df.area / df.length
    gestreckt = df.length ** 2 / (4 * df.area)  # Länge durch Breite, bei einem Rechteck ungefähr
    raum = dsgk.ebene("strasse").sindex
    an_strasse = np.isin(np.arange(len(df)), raum.query(df.geometry.buffer(1), predicate="intersects")[0])
    streifen = ((breite < STREIFEN_BREITE)
                | ((gestreckt > STREIFEN_LAENGE[0]) & (breite < STREIFEN_LAENGE[1]))) & an_strasse
    return df, streifen.to_numpy()


def parkplaetze() -> gpd.GeoDataFrame:
    df, streifen = _parkflaechen()
    df = df[~streifen].reset_index(drop=True)
    df["zusatz"] = df["access"].map({"private": "privat", "customers": "für Kunden",
                                     "permissive": "geduldet", "yes": "öffentlich"}).fillna("")
    return df.drop(columns="access")


def parkstreifen() -> gpd.GeoDataFrame:
    """Parkstreifen und Parkreihen am oder im Straßenraum: Standorte für Straßenbäume (Schritt 7d).
    Stellplätze der Stadtgrundkarte im Straßenraum, Parkstreifen aus OSM und die Parkreihen, die
    parkplaetze() aussortiert."""
    df, streifen = _parkflaechen()
    stell = dsgk.ebene("verkehrsanlage")
    stell = stell[stell["art"] == "Stellplatz"].reset_index(drop=True)
    vo = osm.flaechen("parkplatz")
    teile = [df.geometry[streifen], stell.geometry[_im_strassenraum(stell)],
             vo.geometry[vo["parking"].isin(PARKSTREIFEN)]]
    return gpd.GeoDataFrame(geometry=pd.concat(teile, ignore_index=True), crs=config.CRS)


def brachen() -> gpd.GeoDataFrame:
    df = _verschmelzen(osm.flaechen("brache"), ["name"])
    df["zusatz"] = ""
    return df


def hoefe(stadt) -> gpd.GeoDataFrame:
    """Blockinneres der Baublöcke mit geschlossenem Rand, ohne die Gebäude."""
    trenner = pd.concat([dsgk.ebene(n).geometry for n in ("strasse", "bahn", "gewaesser")])
    trenner = shapely.union_all(trenner.buffer(0.5).values)
    bl = gpd.GeoDataFrame(geometry=[stadt.difference(trenner)], crs=config.CRS)
    bl = bl.explode(index_parts=False).reset_index(drop=True)
    bl = bl[(bl.area >= BLOCK_HA[0] * 1e4) & (bl.area <= BLOCK_HA[1] * 1e4)].reset_index(drop=True)

    geb = dsgk.ebene("gebaeude")
    paar = gpd.sjoin(geb, bl, predicate="intersects")
    haupt = paar[~paar["art"].isin(NEBENGEBAEUDE)]
    puffer = gpd.GeoDataFrame({"block": haupt["index_right"].to_numpy()},
                              geometry=haupt.buffer(RAND_M).to_numpy(), crs=config.CRS).dissolve("block")
    rand = bl.exterior.loc[puffer.index]
    anteil = pd.Series(0.0, index=bl.index)
    anteil.loc[puffer.index] = rand.intersection(puffer.geometry).length / rand.length
    bl["zusatz"] = (anteil * 100).round().astype(int).astype(str) + " % Blockrand bebaut"
    bl = bl[anteil >= RAND_BEBAUT].copy()
    aussen = bl.exterior.buffer(INNEN_M)

    alle = gpd.GeoDataFrame({"block": paar["index_right"].to_numpy()}, geometry=paar.geometry.to_numpy(),
                            crs=config.CRS)
    alle = alle[alle["block"].isin(bl.index)].dissolve("block")
    bl.loc[alle.index, "geometry"] = bl.loc[alle.index].difference(alle.geometry)
    bl["geometry"] = bl.geometry.difference(aussen)
    bl["name"] = None
    teile = bl.explode(index_parts=True)
    teile = teile[teile.area >= SPLITTER_M2]
    return teile.dissolve(level=0, aggfunc="first").reset_index(drop=True)


def _ohne(df: gpd.GeoDataFrame, vorher: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Was eine frühere Art schon belegt, aus den Flächen herausschneiden."""
    if vorher.empty:
        return df
    links, rechts = vorher.sindex.query(df.geometry, predicate="intersects")
    df = df.copy()
    for i in np.unique(links):
        df.iloc[i, df.columns.get_loc("geometry")] = df.geometry.iloc[i].difference(
            shapely.union_all(vorher.geometry.iloc[rechts[links == i]].values))
    return df[~df.is_empty]


def _hinweise(df: gpd.GeoDataFrame) -> list:
    """Baustelle oder Tiefgarage, wenn sie mindestens ein Viertel der Fläche bedecken."""
    texte = [[] for _ in range(len(df))]
    for ebene, text in HINWEISE.items():
        andere = osm.flaechen(ebene)
        links, rechts = andere.sindex.query(df.geometry, predicate="intersects")
        for i in np.unique(links):
            g = df.geometry.iloc[i]
            teil = shapely.union_all(andere.geometry.iloc[rechts[links == i]].values).intersection(g)
            if teil.area >= UEBERLAPP * g.area:
                texte[i].append(text)
    return ["; ".join(t) for t in texte]


def abgrenzen() -> gpd.GeoDataFrame:
    ot = bedeckung.ortsteile()
    stadt = shapely.union_all(ot.geometry.values)
    machen = {"schule": schulen, "platz": plaetze, "parkplatz": parkplaetze, "brache": brachen,
              "hof": lambda: hoefe(stadt)}
    stuecke = []
    for art, f in machen.items():
        t = time.time()
        df = f().assign(art=art)
        df = df[df.representative_point().within(stadt)]
        vorher = pd.concat(stuecke) if stuecke else gpd.GeoDataFrame(geometry=[], crs=config.CRS)
        df = _ohne(df, vorher)
        print(f"{ARTEN[art][0]}: {len(df)} Flächen, {df.area.sum() / 1e4:,.0f} ha ({time.time() - t:.0f} s)")
        stuecke.append(df[["art", "name", "zusatz", "geometry"]])
    df = pd.concat(stuecke, ignore_index=True)  # ein Hof, den ein Gebäude teilt, bleibt ein Kandidat
    df = _ohne(df, osm.flaechen("sport"))
    df = df[df.area >= 50].reset_index(drop=True)
    df["hinweis"] = _hinweise(df)
    lage = gpd.sjoin(gpd.GeoDataFrame(geometry=df.representative_point(), crs=config.CRS),
                     ot[["Name", "geometry"]], predicate="within")
    df["ortsteil"] = lage["Name"].groupby(level=0).first()
    return df


def messen(df: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """m² je Klasse und Baumkronen je Fläche aus der 20-cm-Karte."""
    zahl = np.zeros((len(df) + 1, 16), np.int64)  # Fläche × (Klasse · 2 + Krone)
    nummer = np.arange(1, len(df) + 1)
    start = time.time()
    kacheln = bedeckung.kacheln_vorhanden()
    for k, kachel in enumerate(kacheln, 1):
        x, y = int(kachel[:3]) * 1000, int(kachel[3:]) * 1000
        drin = df.sindex.query(shapely.box(x, y, x + 2000, y + 2000), predicate="intersects")
        if len(drin) == 0:
            continue
        klasse, krone, _, transform = bedeckung.bedeckung(kachel)
        formen = list(zip(df.geometry.iloc[drin], nummer[drin]))
        for r0 in range(0, klasse.shape[0], STREIFEN):
            kl, kr = klasse[r0:r0 + STREIFEN], krone[r0:r0 + STREIFEN]
            ids = features.rasterize(formen, out_shape=kl.shape, transform=transform * Affine.translation(0, r0),
                                     dtype=np.int32)
            sel = ids > 0
            code = ids[sel].astype(np.int64) * 16 + kl[sel] * 2 + kr[sel]
            zahl += np.bincount(code, minlength=zahl.size).reshape(zahl.shape)
        if k % 10 == 0:
            print(f"  {k}/{len(kacheln)} Kacheln, {time.time() - start:.0f} s", flush=True)

    m2 = zahl[1:].reshape(len(df), 8, 2) * 0.2 * 0.2
    df = df.copy()
    for i, name in enumerate(KLASSEN, 1):
        df[f"{name}_m2"] = m2[:, i].sum(axis=1).round(1)
    df["krone_m2"] = m2[:, :, 1].sum(axis=1).round(1)
    df["gemessen_m2"] = m2.sum(axis=(1, 2)).round(1)
    df["entsiegelbar_m2"] = df["versiegelt_m2"] + df["teilversiegelt_m2"]
    frei = (df["gemessen_m2"] - df["gebaeude_m2"]).clip(lower=1)
    df["anteil_versiegelt"] = (100 * df["entsiegelbar_m2"] / frei).round(1)
    return df


def zusammenfassen(df: gpd.GeoDataFrame) -> pd.DataFrame:
    k = df[df["entsiegelbar_m2"] >= MIN_M2]
    tab = k.groupby("art").agg(flaechen=("art", "size"), entsiegelbar_ha=("entsiegelbar_m2", "sum"),
                               median_m2=("entsiegelbar_m2", "median"),
                               anteil_versiegelt=("anteil_versiegelt", "median"))
    tab = tab.reindex(list(ARTEN)).reset_index()
    tab["entsiegelbar_ha"] = (tab["entsiegelbar_ha"] / 1e4).round(1)
    tab.insert(1, "name", [ARTEN[a][0] for a in tab["art"]])
    summe = {"art": "alle", "name": "zusammen", "flaechen": tab["flaechen"].sum(),
             "entsiegelbar_ha": tab["entsiegelbar_ha"].sum(), "median_m2": k["entsiegelbar_m2"].median(),
             "anteil_versiegelt": k["anteil_versiegelt"].median()}
    return pd.concat([tab, pd.DataFrame([summe])], ignore_index=True).round(1)


def karte_zeichnen(df: gpd.GeoDataFrame, tab: pd.DataFrame) -> "Path":
    """Stadtkarte aller Kandidaten (Punkte nach Größe) und ein Ausschnitt mit den Umrissen."""
    import matplotlib.pyplot as plt
    import rasterio
    from matplotlib.colors import ListedColormap
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch, Rectangle

    from entsiegelung import plots

    k = df[df["entsiegelbar_m2"] >= MIN_M2]
    ot = bedeckung.ortsteile()
    gesamt = tab.iloc[-1]
    plots.use_style()
    fig = plt.figure(figsize=(12, 11.5))
    unten = plots.title_block(
        fig, "Schritt 7a · Kandidatenflächen, ganz Leipzig",
        f"{plots.de(gesamt['flaechen'])} Flächen mit zusammen {plots.de(gesamt['entsiegelbar_ha'])} ha "
        "Asphalt, Pflaster und Schotter, die kein Gebäude und keine Fahrbahn sind",
        f"Jeder Punkt ist eine Fläche mit mindestens {MIN_M2} m² versiegeltem Boden laut 20-cm-Karte, "
        "je größer, desto mehr. Abgegrenzt aus OpenStreetMap und Stadtgrundkarte; überlappen sich zwei "
        "Arten, zählt die Fläche nur einmal. Rechts ein Ausschnitt mit den echten Umrissen über der "
        "Bodenbedeckung (orange: versiegelt).", width=95)
    zeile = tab.set_index("art")
    plots.tiles(fig, [(f"{plots.de(zeile.loc[a, 'entsiegelbar_ha'])} ha",
                       f"{ARTEN[a][0]} ({plots.de(zeile.loc[a, 'flaechen'])})") for a in ARTEN],
                x0=0.03, y=unten - 0.015, width=0.94, height=0.06)

    hoehe = unten - 0.12
    ax = fig.add_axes([0.03, 0.035, 0.56, hoehe])
    ot.plot(ax=ax, color="#f1f0eb", edgecolor="#ffffff", linewidth=0.5)
    ot.dissolve().boundary.plot(ax=ax, color=plots.AXIS, linewidth=0.8)
    p = k.representative_point()
    groesse = np.clip(k["entsiegelbar_m2"] / 250, 1.5, 120)
    for art in reversed(list(ARTEN)):  # Höfe zuerst, kleine Arten oben drauf
        m = (k["art"] == art).to_numpy()
        ax.scatter(p.x[m], p.y[m], s=groesse[m], color=ARTEN[art][1], alpha=0.75, linewidths=0)
    x0, y0, x1, y1 = ot.total_bounds
    ax.set_xlim(x0 - 300, x1 + 300)
    ax.set_ylim(y0 - 300, y1 + 300)
    ax.set_aspect("equal")
    ax.set_axis_off()

    # Ausschnitt: Probekachel Südvorstadt, Mitte 1,2 km × 1,2 km
    kachel = config.PROBEKACHEL
    klasse, _, _, transform = bedeckung.bedeckung(kachel)
    klasse = klasse[::5, ::5]  # 1 m reicht fürs Bild
    links, unten_m, rechts, oben_m = array_bounds(*klasse.shape, transform * Affine.scale(5))
    ausschnitt = (links + 400, unten_m + 400, links + 1600, unten_m + 1600)
    ax.add_patch(Rectangle(ausschnitt[:2], 1200, 1200, fill=False, ec=plots.INK, lw=1))
    farben = ["#ffffff"] + [plots.KLASSEN[n][0] for n in KLASSEN]
    farben = [f if i in (0, 2, 3) else "#ecebe6" if i != 1 else "#c9c7c0" for i, f in enumerate(farben)]
    az = fig.add_axes([0.61, 0.035 + hoehe - 0.42, 0.36, 0.42])
    az.imshow(klasse, cmap=ListedColormap(farben), vmin=0, vmax=7, extent=(links, rechts, unten_m, oben_m),
              interpolation="nearest", alpha=0.6)
    z = df.cx[ausschnitt[0]:ausschnitt[2], ausschnitt[1]:ausschnitt[3]]
    for art, (name, farbe) in ARTEN.items():
        t = z[z["art"] == art].explode(index_parts=False)
        if len(t):  # nur Außenkanten, Gebäude im Hof nicht umranden
            gpd.GeoSeries(shapely.get_exterior_ring(t.geometry.values)).plot(ax=az, color=farbe, linewidth=1.2)
    az.set_xlabel("")
    az.set_ylabel("")
    az.set_xlim(ausschnitt[0], ausschnitt[2])
    az.set_ylim(ausschnitt[1], ausschnitt[3])
    az.set_xticks([])
    az.set_yticks([])
    for s in az.spines.values():
        s.set_color(plots.INK)
    az.set_title("Ausschnitt Südvorstadt, 1,2 × 1,2 km", fontsize=9, loc="left", color=plots.SECONDARY)

    griffe = [Line2D([], [], marker="o", ls="", color=f, label=n, markersize=7) for n, f in ARTEN.values()]
    griffe += [Patch(color=plots.ORANGE, alpha=0.6, label="Ausschnitt: versiegelt"),
               Patch(color="#f2b679", alpha=0.6, label="Ausschnitt: teilversiegelt")]
    fig.legend(handles=griffe, loc="upper left", bbox_to_anchor=(0.61, 0.035 + hoehe - 0.45),
               fontsize=8.5, frameon=False)
    fig.text(0.03, 0.01, "Flächen: © OpenStreetMap-Mitwirkende, ODbL, und Stadtgrundkarte Leipzig, "
             "dl-de/by-2-0. " + plots.CREDIT_GEOSN, fontsize=6.5, color=plots.MUTED)
    return plots.save(fig, "kandidaten")


def main(argv: list[str]) -> None:
    if argv == ["karte"]:
        df = gpd.read_parquet(ZIEL)
    elif not argv:
        df = messen(abgrenzen())
        ZIEL.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(ZIEL, compression="zstd")
    else:
        sys.exit(__doc__)
    tab = zusammenfassen(df)
    tab.to_csv(TABELLE, index=False)
    print(tab.to_string(index=False))
    print("Abbildung:", karte_zeichnen(df, tab))


if __name__ == "__main__":
    main(sys.argv[1:])
