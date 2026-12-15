"""Audit definition and coverage after unblinding. No model selection or row export."""

import json
from pathlib import Path

import pandas as pd

from .roles import distances, paired, purge, scores, nearest
from .sources import OUT, sha, write
from .transfer import DEST


def compare():
    refs = OUT / "holdout_aids/aids.parquet"
    stations = OUT / "global/stations.parquet"
    raw = OUT / "classified.parquet"
    paths = [
        Path("pipeline/role_holdout.py"),
        refs,
        raw,
        stations,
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
