"""Time-aligned external test. Never tune the coastal exposure count on this sample."""

from collections import Counter
from pathlib import Path
from functools import lru_cache
import json
from pyproj import Transformer

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from .dea_fetch import anchors, read, COAST, NOTICE, SOURCE, EARTH, point
from .sources import OUT, RAW, sha, write

ROOT = OUT / "research_only/dea"
YEARS = np.arange(2017, 2026)
PROTOCOL = Path("research/coast_au_protocol.md")
RADII = (100, 250, 500)


def sen(years, y):
    i, j = np.triu_indices(len(years), 1)
    return float(np.median((y[j] - y[i]) / (years[j] - years[i])))


def compare(s2, dist):
    """Compare only observed common dates, without filling missing years."""
    x = np.asarray(s2, float)
    t = np.asarray(dist, float)
    if t.shape != (3, len(YEARS)) or x.shape != YEARS.shape:
        raise ValueError("Expected three points and the same calendar")
    keep = np.isfinite(x) & (np.isfinite(t).sum(axis=0) >= 2)
    if keep.sum() < 7 or keep[:3].sum() < 2 or keep[-3:].sum() < 2:
        return None
    y = np.nanmedian(t[:, keep], axis=0)
    years = YEARS[keep]
    x = x[keep]

    def shift(a):
        return float(np.median(a[years >= 2023]) - np.median(a[years <= 2019]))

    return dict(
        n_years=len(years),
        years=years.tolist(),
        sentinel_m=x.tolist(),
        landsat_offset_m=y.tolist(),
        sentinel_sen=sen(years, x),
        landsat_sen=sen(years, y),
        sentinel_shift=shift(x),
        landsat_shift=shift(y),
    )


def observation(f, anchor):
    v = f["properties"]
    geom = f["geometry"]
    if (
        geom["type"] != "MultiPoint"
        or len(geom["coordinates"]) != 1
        or v["dist_2025"] != 0
    ):
        raise ValueError("Geometry or baseline changed")
    lon, lat = geom["coordinates"][0]
    dist = EARTH.inv(*anchor, lon, lat)[2]
    if not np.isfinite(dist) or dist > 1500:
        raise ValueError("Wrong axis order or bbox")
    if dist > 500:
        return None
    excluded = {int(s) for s in (v["outl_time"] or "").split()}
    offsets = [None if year in excluded else v[f"dist_{year}"] for year in YEARS]
    return dict(
        uid=v["uid"],
        compartment=v["id_primary"],
        distance_m=dist,
        quality=v["certainty"],
        long_term=v["rate_time"],
        excluded_years=sorted(excluded),
        offsets_m=offsets,
    )


@lru_cache
def inverse(epsg):
    return Transformer.from_crs(epsg, 4326, always_xy=True)


def projected(s, files):
    # The land-cover vectors are grid offsets in the native UTM of each scene.
    # The geodesic approximation is used only to choose an oversized download box.
    grids = set()
    for year in (2023, 2024, 2025):
        p = RAW / f"coast/lc{year}" / (s.Index.replace(":", "_") + ".npz")
        files.append(p)
        with np.load(p, allow_pickle=False) as z:
            m = json.loads(str(z["meta"]))
        if (
            m["site_id"] != s.Index
            or m["year"] != year
            or not 32749 <= m["epsg"] <= 32756
        ):
            raise ValueError("Unexpected Sentinel-2 window")
        grids.add((m["epsg"], *m["xy"]))
    if len(grids) != 1:
        raise ValueError("Median across different projections")
    epsg, x, y = grids.pop()
    project = inverse(epsg)
    if EARTH.inv(*project.transform(x, y), s.lon, s.lat)[2] > 0.1:
        raise ValueError("Sentinel-2 position changed")
    pos = project.transform(x + s.east_m, y + s.north_m)
    change = EARTH.inv(*pos, *point(s))[2]
    if not np.isfinite(change) or change > 80:
        raise ValueError("WFS box no longer guarantees a 500 m buffer")
    return pos, change


def assemble():
    sites, land = anchors()
    files = [
        PROTOCOL,
        COAST / "coast.parquet",
        COAST / "annual.parquet",
        Path("pipeline/dea.py"),
        Path("pipeline/dea_fetch.py"),
    ]
    series = land.pivot(index="site_id", columns="year", values="signed_m").reindex(
        columns=YEARS
    )
    support = []
    records = []
    n = 0
    for s in sites.itertuples():
        path, features = read(s)
        files.append(path)
        n += len(features)
        p, adjustment = projected(s, files)
        nearby = sorted(
            (z for f in features if (z := observation(f, p)) is not None),
            key=lambda z: (z["distance_m"], z["uid"]),
        )
        if len(nearby) != len(set(d["uid"] for d in nearby)):
            raise ValueError("Nonunique point within site")
        good = [d for d in nearby if d["quality"] == "good"]
        closest = good[:3]
        for i, d in enumerate(closest):
            support.append(dict(site_id=s.Index, rank=i + 1, **d))
        for radius in RADII:
            eligible = sum(d["distance_m"] <= radius for d in good)
            row = dict(
                site_id=s.Index,
                radius_m=radius,
                grid_correction_m=adjustment,
                check_position=bool(s.check_position),
                review_count=s.review_count,
                approach_flag=s.approach_flag,
                points=sum(d["distance_m"] <= radius for d in nearby),
                good_points=eligible,
                status="too_few_points",
            )
            if eligible >= 3:
                m = compare(
                    series.loc[s.Index].values, [d["offsets_m"] for d in closest]
                )
                if m:
                    if not all(np.isfinite(d["long_term"]) for d in closest):
                        raise ValueError("Missing historical rate")
                    row.update(
                        status="paired",
                        compartment=closest[0]["compartment"],
                        long_term=float(np.median([d["long_term"] for d in closest])),
                        **m,
                    )
                else:
                    row["status"] = "too_few_common_years"
            records.append(row)
    return pd.DataFrame(records), pd.DataFrame(support), files, n


def auc(scores, trend):
    finite = np.isfinite(scores) & np.isfinite(trend)
    pos = scores[finite & (trend < 0)]
    neg = scores[finite & (trend >= 0)]
    if not pos.size or not neg.size:
        return None
    delta = pos[:, None] - neg
    return float((np.sum(delta > 0) + 0.5 * np.sum(delta == 0)) / delta.size)


def metrics(x, y, q):
    a, b = rankdata(x), rankdata(y)
    rho = float(np.corrcoef(a, b)[0, 1]) if np.ptp(a) > 0 and np.ptp(b) > 0 else None
    return dict(
        median_absolute_error=float(np.median(abs(x - y))), spearman=rho, auc=auc(q, y)
    )


def evaluate(df):
    if df.empty:
        return dict(n=0)
    x = df.sentinel_sen.to_numpy(float)
    y = df.landsat_sen.to_numpy(float)
    q = df.review_count.to_numpy(float, na_value=np.nan)
    earlier = df.long_term.to_numpy(float)
    valid = np.isfinite(q)
    nonzero = (x != 0) & (y != 0)
    score = metrics(x, y, q)
    # Two locations lack a sediment compartment ID. Keep a single residual
    # block in the resampling only. Never assign one from a nearby point.
    blocks = df.compartment.fillna("unknown")
    groups = {k: np.flatnonzero(blocks.values == k) for k in sorted(set(blocks))}
    out = dict(
        n=len(df),
        compartments=df.compartment.nunique(),
        unassigned=int(df.compartment.isna().sum()),
        **score,
        median_absolute_shift_error=float(
            (df.sentinel_shift - df.landsat_shift).abs().median()
        ),
        common_nonties=int(nonzero.sum()),
        sign_match=int(((x * y) > 0).sum()),
        n_scored=int(valid.sum()),
        retreat_scored=int((valid & (y < 0)).sum()),
        long_term_auc=auc(q, earlier),
        by_score={
            str(int(k)): dict(
                n=int((q == k).sum()), retreat=int(((q == k) & (y < 0)).sum())
            )
            for k in np.unique(q[valid])
        },
    )
    if len(groups) < 2:
        return out
    indices = list(groups.values())
    rng = np.random.default_rng(20261215)
    values = []
    for row in rng.integers(len(indices), size=(2000, len(indices))):
        i = np.concatenate([indices[k] for k in row])
        values.append(metrics(x[i], y[i], q[i]))
    out["bootstrap"] = {}
    for k in score:
        v = [r[k] for r in values if r[k] is not None]
        out["bootstrap"][k] = dict(
            n=len(v), p025_p975=np.quantile(v, [0.025, 0.975]).tolist() if v else None
        )
    out["omit_one"] = {}
    for k in groups:
        keep = blocks.values != k
        out["omit_one"][k] = metrics(x[keep], y[keep], q[keep])
    return out


def alternative_positions(files):
    """Post hoc. Keep the nine raster windows fixed and move the origin to the listed aid."""
    from .coast.measure import land_cover
    from .coast.summary import temporal

    src = COAST / "station_map.parquet"
    files.extend(
        [src, Path("pipeline/coast/measure.py"), Path("pipeline/coast/summary.py")]
    )
    alias = pd.read_parquet(src)
    sites, land = anchors()
    ref = land.set_index(["site_id", "year"]).signed_m
    records = []
    for r in alias[alias.site_id.isin(sites.index)].itertuples():
        obs = []
        for year in YEARS:
            path = RAW / f"coast/lc{year}" / f"{r.site_id}.npz"
            files.append(path)
            with np.load(path, allow_pickle=False) as w:
                meta = json.loads(str(w["meta"]))
                z = w["z"]
            if meta["site_id"] != r.site_id or meta["year"] != year:
                raise ValueError("Unexpected land-cover window")
            base = land_cover("lc", z, meta)
            if (base["status"] == "land") != ((r.site_id, year) in ref.index) or (
                base["status"] == "land"
                and not np.isclose(
                    base["signed_m"], ref.loc[r.site_id, year], rtol=0, atol=1e-6
                )
            ):
                raise ValueError(
                    "Sentinel-2 window does not reproduce original distance"
                )
            xy = inverse(meta["epsg"]).transform(r.lon, r.lat, direction="INVERSE")
            obs.append(land_cover("lc", z, dict(meta, lat=r.lat, lon=r.lon, xy=xy)))
        series = temporal(
            *(
                np.array([[v.get(key, np.nan) for v in obs]])
                for key in ("signed_m", "east_m", "north_m")
            )
        )
        s = sites.loc[r.site_id]
        records.append(
            dict(
                site_id=r.site_id,
                aid_id=r.id,
                offset_m=r.meters,
                original_sen=s.sen_m_yr,
                original_shift=s.shift_m,
                statuses=[v["status"] for v in obs],
                alternative_m=[v.get("signed_m") for v in obs],
                alternative_ok=series["series_ok"][0],
                alternative_sen=series["sen_m_yr"][0],
                alternative_shift=series["shift_m"][0],
            )
        )
    return pd.DataFrame(records).sort_values(["site_id", "aid_id"])


def flag_sensitivity(paired):
    """Exploratory only. Report every annual deletion and all usable local Landsat points."""
    sites, _ = anchors()
    flagged = paired[paired.approach_flag.fillna(False)].set_index("site_id")
    out = {}
    for r in sites.loc[flagged.index].itertuples():
        row = flagged.loc[r.Index]
        pos, _ = projected(r, [])
        _, features = read(r)
        good = [
            v
            for f in features
            if (v := observation(f, pos)) is not None and v["quality"] == "good"
        ]
        single = []
        for v in good:
            x = np.array(v["offsets_m"], float)
            valid = np.isfinite(x) & np.isin(YEARS, row.years)
            if valid.sum() >= 7 and valid[:3].sum() >= 2 and valid[-3:].sum() >= 2:
                single.append(
                    dict(
                        uid=v["uid"],
                        distance_m=v["distance_m"],
                        slope=sen(YEARS[valid], x[valid]),
                    )
                )
        drops = []
        y = np.asarray(row.years)
        for year in y:
            i = y != year
            if i.sum() < 7 or sum(i & (y <= 2019)) < 2 or sum(i & (y >= 2023)) < 2:
                continue
            item = {"omit": int(year)}
            for key, values in [
                ("sentinel", row.sentinel_m),
                ("landsat", row.landsat_offset_m),
            ]:
                x = np.asarray(values)
                item[key + "_sen"] = sen(y[i], x[i])
                item[key + "_shift"] = float(
                    np.median(x[i & (y >= 2023)]) - np.median(x[i & (y <= 2019)])
                )
            drops.append(item)
        out[r.Index] = dict(
            omit_year=drops, individual_points=sorted(single, key=lambda v: v["uid"])
        )
    return out


def build():
    t, p, files, n = assemble()
    t["review_count"] = t.review_count.astype("Int8")
    t["approach_flag"] = t.approach_flag.astype("boolean")
    t["n_years"] = t.n_years.astype("Int8")
    s = t[t.status.eq("paired")]
    report = dict(
        source=SOURCE,
        attribution=NOTICE,
        calibrated=False,
        gate="external_comparison_only",
        baseline=2025,
        years=YEARS.tolist(),
        anchor_sites=t.site_id.nunique(),
        max_grid_correction_m=float(t.grid_correction_m.max()),
        returned=n,
        primary_radius_m=250,
        tests={},
    )
    for r in RADII:
        d = s[s.radius_m.eq(r)]
        pairs = p[p.site_id.isin(d.site_id)]
        report["tests"][str(r)] = dict(
            status=dict(Counter(t.loc[t.radius_m.eq(r), "status"])),
            distinct_uids=pairs.uid.nunique(),
            repeat_uses=len(pairs) - pairs.uid.nunique(),
            all=evaluate(d),
            no_position_alert=evaluate(d[~d.check_position]),
        )
    primary = s[s.radius_m.eq(250)]
    used = p[p.site_id.isin(primary.site_id)]
    shared = used.loc[used.uid.duplicated(keep=False), "site_id"]
    alt = alternative_positions(files)
    report["posthoc"] = dict(
        no_shared_point=evaluate(primary[~primary.site_id.isin(shared)]),
        flags=flag_sensitivity(primary),
        alternative_origins=len(alt),
        alternative_valid=int(alt.alternative_ok.sum()),
        alternative_sign_reversals=int(
            (alt.original_sen * alt.alternative_sen < 0).sum()
        ),
    )
    report["inputs"] = {str(f): sha(f) for f in dict.fromkeys(files)}
    ROOT.mkdir(parents=True, exist_ok=True)
    report["outputs"] = {}
    for name, frame in [
        ("sites.parquet", t),
        ("points.parquet", p),
        ("origins.parquet", alt),
    ]:
        frame.to_parquet(ROOT / name, index=False, compression="zstd")
        report["outputs"][name] = sha(ROOT / name)
    write(ROOT / "report.json", report)
    print({k: v["status"] for k, v in report["tests"].items()})


if __name__ == "__main__":
    build()
