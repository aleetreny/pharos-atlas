"""Compare short Sentinel-2 waterline trends with independently mapped USGS historical rates."""

import json
from pathlib import Path
import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.metrics import roc_auc_score
import shapely
from .sources import OUT, fetch, sha, write

DOI = "https://doi.org/10.5066/P14MTEZ3"
ITEM = "https://www.sciencebase.gov/catalog/item/6978fe92d4be0269295224a5?format=json"
NOTICE = "U.S. Geological Survey, Henderson et al. (2026), National Shoreline Change, CC0 1.0. Not for navigation."
ROOT = OUT / "research_only/usgs"
IN = OUT / "coast"


def read_usgs():
    meta = fetch("usgs/item.json", ITEM, "USGS", "files")
    name = "National_Shoreline_Change_Rates_LT.zip"
    (file,) = [v for v in json.loads(meta.read_bytes())["files"] if v["name"] == name]
    if (
        not file["published"]
        or file["size"] != 10063056
        or not file["publishedS3Uri"].startswith(
            "https://prod-is-usgs-sb-prod-publish.s3.amazonaws.com/"
        )
    ):
        raise ValueError("Changed USGS item")
    path = fetch("usgs/" + name, file["publishedS3Uri"], "USGS")
    t = gpd.read_file(path)
    if (
        path.stat().st_size != file["size"]
        or not t.USAorder.is_unique
        or len(t) != 133113
        or not t.geom_type.eq("LineString").all()
    ):
        raise ValueError("Invalid USGS archive")
    if not np.isfinite(t[["LCI90", "LRR"]]).all().all() or (t.LCI90 < 0).any():
        raise ValueError("Missing rates or interval")
    return t, [meta, path]


def link(t, sites):
    rows = []
    for zone, s in sites.groupby("zone"):
        epsg = 32600 + int(zone)
        lines = (
            t.cx[s.lon.min() - 1 : s.lon.max() + 1, s.lat.min() - 1 : s.lat.max() + 1]
            .to_crs(epsg)
            .reset_index(drop=True)
        )
        if not len(lines):
            continue
        origin = gpd.GeoSeries(gpd.points_from_xy(s.lon, s.lat), crs=4326).to_crs(epsg)
        points = shapely.points(
            origin.x.values + s.east_m.values, origin.y.values + s.north_m.values
        )
        left, right = lines.sindex.query(points, predicate="dwithin", distance=500)
        l = lines.iloc[right]
        a = s.iloc[left]
        ends = shapely.get_point(l.geometry.values, -1)
        starts = shapely.get_point(l.geometry.values, 0)
        direction = np.degrees(
            np.arctan2(
                shapely.get_x(ends) - shapely.get_x(starts),
                shapely.get_y(ends) - shapely.get_y(starts),
            )
        )
        water = np.degrees(np.arctan2(a.east_m.values, a.north_m.values))
        delta = np.abs((direction - water + 90) % 180 - 90)
        w = l[
            ["USAorder", "LRR", "LCI90", "DateRange", "BIAS_appli", "State", "PubLink"]
        ].copy()
        w["site_id"] = a.index.to_numpy()
        w["gap_m"] = shapely.distance(points[left], l.geometry.values)
        w["axis_gap_deg"] = delta
        rows.append(w)
    pairs = pd.concat(rows).sort_values(["site_id", "USAorder"]).reset_index(drop=True)
    if pairs.duplicated(["site_id", "USAorder"]).any():
        raise ValueError("Duplicate comparison")
    return pairs


def summarize(pairs, sites, radius):
    z = pairs[(pairs.gap_m <= radius) & (pairs.axis_gap_deg <= 30)].copy()
    z["retreat90"] = z.LRR + z.LCI90 < 0
    z["advance90"] = z.LRR - z.LCI90 > 0
    z["end"] = z.DateRange.str.extract(r"-(\d{4})$")[0].astype("Int64")
    s = (
        z.groupby("site_id")
        .agg(
            transects=("USAorder", "size"),
            min_gap_m=("gap_m", "min"),
            long_rate_m_yr=("LRR", "median"),
            retreat_share=("retreat90", "mean"),
            advance_share=("advance90", "mean"),
            last_year=("end", "max"),
        )
        .join(sites)
    )
    s["radius_m"] = radius
    s = s[s.transects >= 3].copy()
    s["nonoverlap"] = s.last_year.lt(2017).fillna(False)
    return s.reset_index()


def stats(d):
    x, y = d.long_rate_m_yr, d.sen_m_yr
    use = (x != 0) & (y != 0)
    robust = d.retreat_share.gt(0.5) | d.advance_share.gt(0.5)
    z = d.dropna(subset=["review_count"])
    y_obs = z.long_rate_m_yr.lt(0)
    return dict(
        n=len(x),
        grid_cells=d.groupby(["cell_x", "cell_y"]).ngroups,
        historical_negative=int((x < 0).sum()),
        recent_negative=int((y < 0).sum()),
        recent_flat=int((y == 0).sum()),
        both_negative=int(((x < 0) & (y < 0)).sum()),
        signed=int(use.sum()),
        same=int((np.sign(x[use]) == np.sign(y[use])).sum()),
        rho=float(spearmanr(x, y).statistic)
        if x.nunique() > 1 and y.nunique() > 1
        else None,
        majority_interval_excludes_zero=int(robust.sum()),
        robust_signed=int((use & robust).sum()),
        robust_same=int(((np.sign(x) == np.sign(y)) & use & robust).sum()),
        scored=len(z),
        scored_negative=int(y_obs.sum()),
        auc=float(roc_auc_score(y_obs, z.review_count))
        if y_obs.nunique() == 2
        else None,
    )


def sensitivity(sites, pairs):
    # One comparison per cluster sharing a USGS line. Otherwise nearby lights reuse evidence.
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import connected_components

    m = pairs[
        (pairs.gap_m <= 250)
        & (pairs.axis_gap_deg <= 30)
        & pairs.site_id.isin(sites.site_id)
    ]
    i = pd.Index(sites.site_id).get_indexer(m.site_id)
    j = pd.factorize(m.USAorder)[0]
    links = csr_matrix((np.ones(len(i)), (i, j)))
    groups = connected_components(links @ links.T, directed=False)[1]
    unique = (
        sites.assign(group=groups)
        .sort_values(["min_gap_m", "site_id"])
        .drop_duplicates("group")
    )
    remove = []
    for _, g in unique.groupby(["cell_x", "cell_y"]):
        remove.append(stats(unique.drop(g.index)))
    return dict(
        disjoint=stats(unique),
        excluding_position_flags=stats(unique[~unique.check_position]),
        leave_cell_out={
            k: [
                min(t[k] for t in remove if t[k] is not None),
                max(t[k] for t in remove if t[k] is not None),
            ]
            for k in ["rho", "auc"]
        },
        counts_above_30m=int(unique.shift_m.abs().gt(30).sum()),
    )


def build():
    t, inputs = read_usgs()
    inputs.extend([IN / "coast.parquet", IN / "annual.parquet"])
    a = pd.read_parquet(inputs[-1])
    ref = a[(a.source == "lc") & (a.status == "land") & a.year.between(2023, 2025)]
    anchors = ref.groupby("site_id")[["east_m", "north_m"]].median()
    d = pd.read_parquet(inputs[-2])
    s = d[
        d.country.eq("US")
        & d.series_ok
        & d.lon.between(-125, -66)
        & d.lat.between(24, 50)
    ]
    s = s[["lat", "lon", "sen_m_yr", "review_count", "shift_m", "check_position"]].join(
        anchors
    )
    if s[["east_m", "north_m", "sen_m_yr"]].isna().any().any() or s.empty:
        raise ValueError("Missing land series")
    s["zone"] = np.floor((s.lon + 180) / 6).astype(int) + 1
    s["cell_x"] = np.floor(s.lon).astype(int)
    s["cell_y"] = np.floor(s.lat).astype(int)
    pairs = link(t, s)
    result = pd.concat(
        [summarize(pairs, s, r) for r in [100, 250, 500]], ignore_index=True
    )
    summary = {
        str(r): dict(all=stats(v), nonoverlap=stats(v[v.nonoverlap]))
        for r, v in result.groupby("radius_m")
    }
    ROOT.mkdir(parents=True, exist_ok=True)
    pairs.to_parquet(ROOT / "pairs.parquet", index=False, compression="zstd")
    result.to_parquet(ROOT / "sites.parquet", index=False, compression="zstd")
    report = dict(
        doi=DOI,
        source=NOTICE,
        inputs={str(p): sha(p) for p in inputs},
        code=sha(Path(__file__)),
        transects=len(t),
        series=len(s),
        links=len(pairs),
        matched_transects=pairs.USAorder.nunique(),
        primary_m=250,
        max_degrees=30,
        min_transects=3,
        radii=summary,
        posthoc=sensitivity(result[result.radius_m.eq(250)], pairs),
        calibrated=False,
        outputs={k: sha(ROOT / (k + ".parquet")) for k in ["pairs", "sites"]},
    )
    write(ROOT / "report.json", report)
    print(summary)


if __name__ == "__main__":
    build()
