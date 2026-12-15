"""Cross-provider classifier with neighbourhood features and a separate aggregate-only challenge."""

from pathlib import Path
import json

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.model_selection import LeaveOneGroupOut

from .chronology import coords
from .support import features, labelled, POSITIVE, NEGATIVE
from .classify import measures
from .sources import sha, write, OUT
from .transfer import DEST

MODEL = dict(
    n_estimators=320,
    max_features=0.65,
    min_samples_leaf=4,
    class_weight="balanced",
    random_state=61007,
    n_jobs=4,
)


def neighbourhood(d):
    """Relative to the rest of the hydrographic inventory, never to known labels."""
    valid = d.dropna(subset=["lat", "lon"]).reset_index(drop=True)
    tree = cKDTree(coords(valid))
    dist, ids = tree.query(tree.data, k=min(17, len(valid)))
    # Mask self by index, including identical positions in a multilight station.
    dist[ids == np.arange(len(valid))[:, None]] = np.inf
    x = {}
    for m in [750, 5000]:
        nearby = dist <= m
        x[f"neighbors_{m}"] = nearby.sum(1)
        for k in ["focal_m", "range_nm"]:
            vals = valid[k].to_numpy(dtype=float, na_value=np.nan)
            maxima = np.max(
                np.where(nearby & np.isfinite(vals[ids]), vals[ids], 0), axis=1
            )
            x[f"{k}_delta_{m}"] = np.log1p(np.clip(vals, 0, 200)) - np.log1p(
                np.clip(maxima, 0, 200)
            )
    out = pd.DataFrame(x, index=d.dropna(subset=["lat", "lon"]).index).reindex(d.index)
    return out.fillna(-9.0)


def score(t):
    def metric(col):
        return measures(t.positive.to_numpy(bool), t[col].to_numpy(bool))

    return {k: metric(k) for k in ["admitted", "structure_only", "context", "no_qid"]}


def evaluate(t):
    out = score(t)
    out["by_provider"] = {s: score(q) for s, q in t.groupby("source")}
    out["no_identifier"] = score(t[t.qid.isna()])
    out["no_buoys"] = score(t[~t.station_type.eq("buoy")])
    return out


def challenge(d, train, paths):
    # Separate validation only. Do not write restricted labels, IDs, positions or record-level predictions.
    a, b = map(pd.read_parquet, paths)
    # The Spanish major-light bucket depends on height and range. Do not use as ground truth.
    e = a[
        a.source.eq("es_hngis") | (a.source.eq("es_ihm") & a.station_type.eq("buoy"))
    ].copy()
    e.loc[e.source.eq("es_hngis"), "station_type"] = "lighthouse"
    # Generic operational lights from Turkey can include minor harbour aids.
    r = b[~b.source.eq("tr_kegm") | b.station_type.eq("historic_lighthouse")]
    all_refs = pd.concat([e, r], ignore_index=True)
    test = labelled(d, all_refs)
    if not set(test.station_type) <= POSITIVE | NEGATIVE or set(train.source) & set(
        test.source
    ):
        raise ValueError("Source overlap")
    return test.loc[~test.index.isin(train.index)]


def build():
    paths = [
        OUT / "classified.parquet",
        OUT / "global/registers.parquet",
        OUT / "national/stations.parquet",
        OUT / "regional/stations_restricted_reference.parquet",
    ]
    d, ref = map(pd.read_parquet, paths[:2])
    train = labelled(d, ref)
    x = features(d)
    full = x.join(neighbourhood(d))
    predictions = d[["id", "record_id", "qid"]].copy()
    predictions["admitted"] = d["class"].isin(["linked", "coastal_candidate"])
    y = train.positive.to_numpy(bool)
    for key, v in [
        ("structure_only", x),
        ("context", full),
        ("no_qid", full.drop(columns="qid")),
    ]:
        array = v.to_numpy(float)
        ix = d.index.get_indexer(train.index)
        prob = (
            ExtraTreesClassifier(**MODEL).fit(array[ix], y).predict_proba(array)[:, 1]
        )
        prob[ix] = np.nan
        for keep, held in LeaveOneGroupOut().split(ix, y, train.source):
            model = ExtraTreesClassifier(**MODEL).fit(array[ix[keep]], y[keep])
            prob[ix[held]] = model.predict_proba(array[ix[held]])[:, 1]
        if not np.isfinite(prob).all():
            raise ValueError("Incomplete prediction")
        predictions[key + "_prob"] = prob
        predictions[key] = prob >= 0.5
    predictions["held_out_provider"] = d.index.isin(train.index)
    p = DEST / "contextual.parquet"
    predictions.to_parquet(p, index=False, compression="zstd")
    seen = train.join(predictions)
    test = challenge(d, train, paths[2:]).join(predictions)
    # Audit the 75 m rule using unambiguous matches within 25 m as a sensitivity.
    report = dict(
        inputs={
            str(p): sha(p)
            for p in paths
            + [Path("pipeline/contextual.py"), Path("pipeline/support.py")]
        },
        sha256=sha(p),
        model=MODEL,
        threshold=0.5,
        features=list(full.columns),
        gate="research_only",
        provider=evaluate(seen),
        external=evaluate(test),
        external_25m=evaluate(test[test.m < 25]),
    )
    write(DEST / "contextual.json", report)
    print(
        json.dumps(
            {
                s: {k: r["f1"] for k, r in report[s].items() if "f1" in r}
                for s in ("provider", "external", "external_25m")
            }
        )
    )


if __name__ == "__main__":
    build()
