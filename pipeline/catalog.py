"""Assemble an evidence-preserving research catalog, separate from sidecar joins."""

import unicodedata, re, json
import numpy as np
import pandas as pd
import geopandas as gpd
import shapely as sh
from scipy.spatial import cKDTree
from rapidfuzz.fuzz import token_set_ratio
from .chronology import coords
from .sources import OUT, fetch, write, sha
from .classify import measures

NE = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/ca96624a56bd078437bca8184e78163e5039ad19/geojson/ne_10m_admin_0_countries.geojson"
AVAILABLE = {
    "us_nps_nrhp",
    "cl_cmn",
    "no_kystverket",
    "ie_irishlights",
    "fr_merimee",
    "ca_parks_heritage",
    "uk_hes_scotland",
    "ca_ccg_notmar",
    "flan_fr",
}
TYPES = {
    "historic_lighthouse",
    "lighthouse_station",
    "heritage_lighthouse",
    "listed_lighthouse_scotland",
    "lighthouse",
}
BASE = OUT / "global"
RESEARCH = OUT / "research_only"


def geocode(df):
    p = fetch(
        "geo/ne_10m_admin_0_countries.geojson", NE, "Natural Earth PD", "features"
    )
    if sha(p) != "239eec57ac17f100a11e2536cffc56752c318b50ae765b0918ff7aab4ce8f255":
        raise ValueError("Natural Earth version")
    nat = gpd.read_file(p, columns=["ISO_A2_EH", "CONTINENT"]).explode(
        ignore_index=True
    )
    nat = nat[nat.ISO_A2_EH.str.fullmatch("[A-Z]{2}")].reset_index(drop=True)
    # Only an approximate nearest-coast label, not a maritime jurisdiction.
    df["country_basis"] = np.where(df.country.notna(), "source", "unknown")
    x = df[df.lat.notna() & df.country.isna()]
    points = sh.points(x.lon, x.lat)
    (i, j), dist = sh.STRtree(nat.geometry.array).query_nearest(
        points, max_distance=0.25, return_distance=True, all_matches=False
    )
    z = pd.DataFrame({"i": x.index[i], "iso": nat.ISO_A2_EH.to_numpy()[j]})
    z = z.drop_duplicates().drop_duplicates("i", keep=False)
    df.loc[z.i, "country"] = z.iso.values
    df.loc[z.i, "country_basis"] = "nearest_0.25deg"
    # Overseas polygons may share a country code but lie on another continent.
    area = nat.to_crs(6933).area
    major = nat.loc[area.groupby(nat.ISO_A2_EH).idxmax()]
    df["continent"] = df.country.map(dict(zip(major.ISO_A2_EH, major.CONTINENT)))
    valid = df[df.lat.notna()]
    i, j = sh.STRtree(nat.geometry.array).query_nearest(
        sh.points(valid.lon, valid.lat), max_distance=0.25, all_matches=False
    )
    df.loc[valid.index[i], "continent"] = nat.CONTINENT.to_numpy()[j]


def nearest(left, right):
    r = right.dropna(subset=["lat", "lon"])
    l = left.dropna(subset=["lat", "lon"])
    dist, idx = cKDTree(coords(r)).query(coords(l), k=2)
    return pd.DataFrame(
        dict(
            i=l.index,
            j=r.index.to_numpy()[idx[:, 0]],
            m=dist[:, 0],
            gap=dist[:, 1] - dist[:, 0],
        )
    )


def clean(s):
    if pd.isna(s):
        return ""
    s = unicodedata.normalize("NFKD", s.casefold())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(
        r"\b(?:phare|de|du|des|la|le|light|lighthouse|station|faro|farol|fyr|tower|historic|and|the|island|cabo|cape|point|pointe|of)\b",
        " ",
        s,
    )
    return " ".join(re.findall(r"\w+", s))


def linkage(left, right):
    m = nearest(left, right)
    m["entity_id"] = right.entity_id.loc[m.j].values
    m["similarity"] = [
        token_set_ratio(clean(a), clean(b))
        for a, b in zip(left.name.loc[m.i], right.name.loc[m.j])
    ]
    m["pass_link"] = (m.gap > 80) & ((m.m <= 35) | ((m.m < 250) & (m.similarity >= 80)))
    return m.set_index("i")


def add_national(df, national):
    reliable = national.station_type.isin(TYPES)
    reliable |= (
        national.source.eq("flan_fr")
        & national.name.str.match(r"(?i)^phare\b")
        & ~national.name.str.contains(r"(?i)jet[ée]e|port |m[ôo]le|digue")
    )
    reliable |= (
        national.source.eq("ca_ccg_notmar")
        & national.station_type.eq("lighthouse_or_tower")
        & national.nominal_range_nm.ge(12)
        & national.tower_height_m.ge(7)
    )
    n = national[
        reliable & national.source.isin(AVAILABLE) & national.lat.notna()
    ].copy()
    links = []
    for src, rows in n.groupby("source", sort=True):
        z = linkage(rows, df)
        z.loc[
            z.pass_link
            & z[z.pass_link]
            .entity_id.duplicated(False)
            .reindex(z.index, fill_value=False),
            "pass_link",
        ] = False
        added = rows.loc[z[z.m > 400].index].copy()
        # A heritage register can hold several structures on a single property.
        if len(added) > 1:
            pairs = cKDTree(coords(added)).query_pairs(200)
            remove = {i for pair in pairs for i in pair}
            added = added.iloc[[i for i in range(len(added)) if i not in remove]]
        added["entity_id"] = src + ":" + added.source_id
        added["cohort"] = "national_candidate"
        added["tower_height_m"] = added.tower_height_m.where(
            added.tower_height_m.between(0.5, 200)
        )
        added["focal_m"] = added.focal_height_m
        added["range_nm"] = added.nominal_range_nm
        df = pd.concat([df, added.reindex(columns=df.columns)], ignore_index=True)
        z["join_type"] = np.select(
            [z.pass_link, z.index.isin(added.index)],
            ["matched", "new"],
            default="review",
        )
        z.loc[added.index, "entity_id"] = added.entity_id
        z.loc[z.join_type.eq("review"), "entity_id"] = None
        z.loc[added.index, ["m", "gap", "similarity"]] = np.nan
        links.append(rows.join(z.drop(columns=["j", "pass_link"])))
    linked = pd.concat(links, ignore_index=True)
    linked.to_parquet(BASE / "national_links.parquet", index=False, compression="zstd")
    return df


def diagnostic(d, wd, osm):
    """Independent source-label comparisons. Exclude overlapping hand-coded training rules."""
    for key, source, negative, positive, folder in [
        (
            "osm",
            osm,
            osm.kind.str.startswith("buoy_", na=False),
            osm.tower & osm.kind.eq("light_major"),
            OUT / "odbl",
        ),
        (
            "national",
            d,
            d.station_type.str.startswith("buoy", na=False),
            d.station_type.isin(TYPES),
            RESEARCH,
        ),
    ]:
        aid = pd.read_parquet(OUT / "classified.parquet")
        rows = source[negative | positive]
        match = nearest(rows, aid)
        x = (
            match[(match.m < 75) & (match.gap > 100)]
            .sort_values("m")
            .drop_duplicates("j")
        )
        x["label"] = positive.loc[x.i].astype(int).values
        pred = aid.loc[x.j].reset_index(drop=True)
        # Use held-out scores everywhere a weak training label existed.
        prob = pred.held_out.where(pred.weak_label >= 0, pred.score)
        cut = pred.cutoff.fillna(aid.cutoff.median())
        x["pred"] = (prob >= cut).values
        x["id"] = pred.id.values
        x["ref"] = source.loc[x.i, "osm_id" if key == "osm" else "source_id"].values
        x["ref_source"] = key if key == "osm" else source.loc[x.i, "source"].values
        x["region"] = pred.region.values
        x.drop(columns=["i", "j"]).to_parquet(
            folder / (key + "_validation.parquet"), index=False
        )
        scores = measures(x.label, x.pred)
        print(key, scores)
        write(folder / (key + "_validation.json"), scores)
    ol = osm[osm.wikidata.isin(wd.source_id)].merge(
        wd[["source_id", "lat", "lon"]],
        left_on="wikidata",
        right_on="source_id",
        suffixes=("", "_wd"),
    )
    ol["distance_m"] = np.linalg.norm(
        coords(ol)
        - coords(
            ol[["lat_wd", "lon_wd"]].rename(columns={"lat_wd": "lat", "lon_wd": "lon"})
        ),
        axis=1,
    )
    ol[["osm_id", "wikidata", "distance_m"]].to_parquet(
        OUT / "odbl" / "qid_links.parquet", index=False
    )


def odbl(df):
    # Keep even the link decisions strictly on the ODbL side.
    x = pd.read_parquet(OUT / "odbl/seamarks.parquet")
    x = x[x.tower | x.kind.eq("light_major")].copy()
    m = linkage(x, df)
    x = x.join(m)
    known = x.wikidata.isin(df.qid.dropna())
    stated = "wd:" + x.wikidata
    exact = known & stated.eq(x.entity_id) & x.m.lt(300)
    x["resolution"] = np.select(
        [exact, known, x.pass_link, x.m.lt(300)],
        ["qid+position", "qid_review", "position", "position_review"],
        default="unmatched",
    )
    x["nearest_id"] = x.entity_id
    x.loc[~x.resolution.isin(["position", "qid+position"]), "entity_id"] = None
    x["added_id"] = pd.Series(index=x.index, dtype="str")
    tags = x.tags.map(json.loads)
    reject = tags.map(
        lambda t: any(
            t.get(k) in ("yes", "true", "1")
            for k in ["demolished", "abandoned", "disused", "ruins", "historic:ruins"]
        )
    )
    available = x[
        x.resolution.eq("unmatched") & x.tower & ~reject & x.lat.notna()
    ].copy()
    close = cKDTree(coords(available)).query_pairs(75)
    review = {i for pair in close for i in pair}
    keep = available.iloc[[i for i in range(len(available)) if i not in review]]
    x.loc[keep.index, "added_id"] = "osm:" + keep.osm_id
    x.to_parquet(OUT / "odbl/tower_links.parquet", index=False, compression="zstd")
    report = dict(
        resolution=x.resolution.value_counts().to_dict(),
        additional_candidates=len(keep),
        with_name=int(keep.name.notna().sum()),
        unnamed=int(keep.name.isna().sum()),
        near_osm_pair=len(review),
        license="ODbL-1.0 © OpenStreetMap contributors",
    )
    print(report)
    write(OUT / "odbl/coverage.json", report)


def dates(n, wd):
    d = n[
        n.year_first_lit.notna()
        | n.year_station_candidate.notna()
        | n.year_first_construction.notna()
    ]
    m = linkage(d, wd)
    x = d.join(m)
    x["p571"] = x.entity_id.map(wd.set_index("entity_id").p571)
    x["comparison_year"] = x.year_first_lit.fillna(x.year_first_construction).fillna(
        x.year_station_candidate
    )
    x["diff"] = x.p571 - x.comparison_year
    x.to_parquet(RESEARCH / "date_comparisons.parquet", index=False)
    report = []
    for src, g in x[x.p571.notna()].groupby("source"):
        for radius in (100, 250, 1000):
            t = g[(g.m <= radius) & (g.similarity >= 78) & (g.gap > 100)]
            if len(t):
                report.append(
                    dict(
                        source=src,
                        radius=radius,
                        n=len(t),
                        unequal=int((t["diff"] != 0).sum()),
                        later=int((t["diff"] > 0).sum()),
                        median=float(t["diff"].median()),
                    )
                )
    write(RESEARCH / "dates.json", report)
    print(report)


def build():
    BASE.mkdir(parents=True, exist_ok=True)
    RESEARCH.mkdir(parents=True, exist_ok=True)
    wd = pd.read_parquet(OUT / "wikidata.parquet")
    wd["entity_id"] = "wd:" + wd.source_id
    wd["cohort"] = "wikidata"
    wd["qid"] = wd.source_id
    wd["tower_height_m"] = wd.height_m.where(wd.height_m.between(0.5, 200))
    wd["license"] = "CC0-1.0"
    h = pd.read_parquet(OUT / "classified.parquet")
    h = h[h["class"].isin(["coastal_candidate", "linked"])].copy()
    h["entity_id"] = ("wd:" + h.qid).fillna(h.id)
    h["cohort"] = "coastal_candidate"
    h["license"] = h.source.map({"nga": "NGA Marlin historical", "uscg": "USCG NAVCEN"})
    h["light_id"] = h.source + ":" + h.source_id
    if h.record_id.duplicated().any():
        raise ValueError("Repeated source records")
    h.to_parquet(BASE / "lights.parquet", index=False, compression="zstd")
    cols = "entity_id source source_id cohort name lat lon country qid admiralty nga_id uscg_id arlhs_id p571 tower_height_m range_nm focal_m license".split()
    df = pd.concat(
        [wd.reindex(columns=cols), h[h.qid.isna()].reindex(columns=cols)],
        ignore_index=True,
    )
    n = pd.read_parquet(OUT / "national/stations.parquet")
    df = add_national(df, n)
    for var in ("year_first_lit", "year_fresnel_upgrade", "year_tower_built"):
        df[var] = pd.array([None] * len(df), dtype="Int16")
    attr = pd.read_parquet(BASE / "national_links.parquet").dropna(subset="entity_id")
    for var in ("year_first_lit", "year_fresnel_upgrade", "year_tower_built"):
        values = (
            attr.dropna(subset=var)
            .groupby("entity_id")[var]
            .agg(lambda r: r.iloc[0] if r.nunique() == 1 else None)
        )
        df[var] = df.entity_id.map(values).astype("Int16")
    geocode(df)
    if not df.entity_id.is_unique or df.entity_id.isna().any():
        raise ValueError("Nonunique key")
    if not h.entity_id.isin(df.entity_id).all():
        raise ValueError("Broken light link")
    df["name"] = (
        df.name.fillna(df.entity_id).str.replace(r"\s+", " ", regex=True).str.strip()
    )
    df["has_coordinates"] = df.lon.between(-180, 180) & df.lat.between(-90, 90)
    df["p571"] = df.p571.astype("Int16")
    geom = sh.points(df.lon, df.lat, handle_nan="skip")
    geom[~df.has_coordinates.to_numpy()] = None
    geo = gpd.GeoDataFrame(df, geometry=geom, crs=4326)
    geo.to_parquet(BASE / "PharosGlobal.parquet", compression="zstd", index=False)
    table = (
        df.groupby(["continent", "country", "cohort"], dropna=False)
        .size()
        .rename("entities")
        .reset_index()
    )
    table.to_csv(BASE / "coverage.csv", index=False)
    report = dict(
        rows=len(df),
        coords=int(df.has_coordinates.sum()),
        countries=int(df.country.nunique()),
        sweden=int(df.country.eq("SE").sum()),
        unknown_country=int(df.country.isna().sum()),
        cohorts=df.cohort.value_counts().to_dict(),
        continents=df.continent.fillna("unknown").value_counts().to_dict(),
        wd_arlhs=int(wd.arlhs_id.notna().sum()),
    )
    print(report)
    write(BASE / "coverage.json", report)
    diagnostic(n, wd, pd.read_parquet(OUT / "odbl/seamarks.parquet"))
    odbl(df)
    dates(n, wd)


if __name__ == "__main__":
    build()
