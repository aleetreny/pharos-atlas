"""Audit definition and coverage after unblinding. No model selection or row export."""

import json
from pathlib import Path

import pandas as pd

from .roles import distances, paired, purge, scores, nearest
from .sources import OUT, sha, write
from .transfer import DEST


def spatial_support(h, d, sites, compared):
    """Count all reference rows, before matching. Nearness is neither identity nor class."""
    t = h.dropna(subset=["lat", "lon"]).copy()
    if len(t) != len(h) or t.duplicated(["source", "source_id"]).any():
        raise ValueError("Incomplete reserve")
    t["raw_m"] = nearest(t, d.dropna(subset=["lat", "lon"]))[1]
    t["map_m"] = nearest(t, sites[sites.count_default & sites.has_coordinates])[1]
    keys = ["source", "source_id"]
    t["paired"] = pd.MultiIndex.from_frame(t[keys]).isin(
        pd.MultiIndex.from_frame(compared[keys])
    )
    if int(t.paired.sum()) != len(compared):
        raise ValueError("Unrecognised reference keys")

    def coverage(g):
        return dict(
            records=len(g),
            paired=int(g.paired.sum()),
            raw_within_m={
                str(r): int(g.raw_m.lt(r).sum()) for r in (25, 75, 150, 1000)
            },
            map_within_m={
                str(r): int(g.map_m.lt(r).sum()) for r in (25, 75, 150, 1000)
            },
        )

    remote = t[t.station_type.eq("lighthouse") & t.map_m.gt(1000)]
    codes = d[d.admiralty.notna() & ~d.admiralty.duplicated(keep=False)]
    linked = remote.merge(
        codes[["admiralty", "class", "lat", "lon"]],
        how="inner",
        left_on="admiralty_id_raw",
        right_on="admiralty",
        validate="m:1",
        suffixes=("", "_list"),
    )
    from .chronology import coords
    import numpy as np

    delta = np.linalg.norm(
        coords(linked)
        - coords(linked[["lat_list", "lon_list"]].set_axis(["lat", "lon"], axis=1)),
        axis=1,
    )
    return dict(
        interpretation="proximity_only",
        by_type={k: coverage(g) for k, g in t.groupby("station_type")},
        maritime_by_type={
            k: coverage(g) for k, g in t[t.is_maritime_aton].groupby("station_type")
        },
        remote_lighthouses=dict(
            total=len(remote),
            unique_list_code=len(linked),
            by_class=linked["class"].value_counts().to_dict(),
            code_over_1km=int((delta > 1000).sum()),
            code_over_5km=int((delta > 5000).sum()),
        ),
    )


def compare():
    refs = OUT / "holdout_aids/aids.parquet"
    stations = OUT / "global/stations.parquet"
    raw = OUT / "classified.parquet"
    projected = OUT / "reviewed/global/stations.parquet"
    paths = [
        Path("pipeline/role_holdout.py"),
        refs,
        raw,
        stations,
        projected,
        DEST / "roles.parquet",
        DEST / "roles.json",
    ]
    report = json.loads((DEST / "roles.json").read_bytes())
    if not report["holdout_requested"] or report["inputs"][str(refs)] != sha(refs):
        raise ValueError("Wrong holdout")
    h = pd.read_parquet(refs)
    d = pd.read_parquet(raw)
    pred = pd.read_parquet(DEST / "roles.parquet")
    train = pred[pred.held_out_provider]
    official = pd.read_parquet(OUT / "global/registers.parquet")
    train_check, _ = paired(distances(d, official), 75)
    if not train.index.equals(train_check.index) or not d.id.equals(pred.id):
        raise ValueError("Changed folds or query order")
    candidates, _ = paired(distances(d, h), 75)
    clean = purge(candidates, train_check, d)
    obs = clean.join(pred[["admitted", "role", "anonymous", "proposed"]]).join(
        d[["qid", "weak_label"]]
    )
    if scores(obs, bootstrap=True) != report["radii"]["75"]["novel_external"]["total"]:
        raise ValueError("Changed reference comparison")
    grouped = obs.groupby("source").positive
    mixed = obs[grouped.transform("nunique").eq(2)]
    series = obs[obs.positive & obs.is_leading_mark.fillna(False)]
    y = obs.loc[~obs.index.isin(series.index)]
    # Compare against all core positions, including non-representative points.
    sites = pd.read_parquet(stations, columns=["lat", "lon"]).dropna()
    positive = h[h.station_type.eq("lighthouse")].dropna(subset=["lat", "lon"]).copy()
    _, positive["d_m"], _ = nearest(positive, sites)
    positive["unseen"] = positive.d_m.gt(1000)
    return {
        "gate": "diagnostic_only",
        "inputs": {str(p): sha(p) for p in paths},
        "spatial_support": spatial_support(h, d, pd.read_parquet(projected), clean),
        "coverage": {
            k: dict(
                available=len(g),
                compared=int(obs.source.eq(k).sum()),
                declared_lighthouses=int(positive.source.eq(k).sum()),
                beyond_one_km=int((positive.source.eq(k) & positive.unseen).sum()),
            )
            for k, g in h.groupby("source")
        },
        "mixed_class_sources": scores(mixed, bootstrap=True),
        "without_weak_training_label": scores(obs[obs.weak_label.lt(0)]),
        "without_lighthouse_leading_role": scores(y),
        "lighthouses_also_used_for_leading": scores(series),
        "without_earlier_nz_chronicles": scores(obs[~obs.source.eq("nz_mnz")]),
    }


if __name__ == "__main__":
    result = compare()
    write(DEST / "holdout.json", result)
    print(result["coverage"])
    for k, v in result.items():
        if isinstance(v, dict) and "n" in v:
            print(k, v["n"], v["positive"], v["admitted"])
