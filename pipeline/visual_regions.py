"""Paired source comparisons with resampling of complete countries or descriptions."""

import json
import numpy as np
import pandas as pd
from .encyclopedia import REVIEW, ASSETS, read, CORE
from .sources import OUT

DRAWS = 4000


def contributions(y, pred):
    truth = y.fillna("unknown")
    prediction = pred.fillna("unknown")
    if not y.index.equals(pred.index):
        raise ValueError("Prediction order changed")
    known = truth.ne("unknown")
    return np.column_stack(
        (known, prediction.ne("unknown"), known & truth.eq(prediction))
    ).astype(np.int64)


def f1(values):
    a, b, c = np.moveaxis(values, -1, 0)
    return np.divide(2 * c, a + b, out=np.full(a.shape, np.nan), where=(a + b) > 0)


def compare(label, group, left, right, gold, cluster, seed):
    # Use the same multinomial draw for each arm and every attribute.
    if (
        not all(v.index.equals(gold.index) for v in [left, right, cluster])
        or cluster.isna().any()
    ):
        raise ValueError("Incomplete or unordered pairs")
    codes, keys = pd.factorize(cluster, sort=True)
    n = len(keys)
    weights = np.random.default_rng(seed).multinomial(n, np.full(n, 1 / n), size=DRAWS)
    for attribute in CORE:
        counts = np.stack(
            [
                contributions(gold[attribute], model[attribute])
                for model in [left, right]
            ],
            axis=1,
        )
        grouped = np.zeros((n, 2, 3), dtype=np.int64)
        np.add.at(grouped, codes, counts)
        actual = grouped.sum(axis=0)
        fl, fr = f1(actual)
        boot = f1((weights @ grouped.reshape(n, 6)).reshape(DRAWS, 2, 3))
        delta = boot[:, 0] - boot[:, 1]
        valid = np.isfinite(delta)
        low, high = (np.nan, np.nan)
        if n >= 10 and valid.sum() >= DRAWS * 0.95:
            low, high = np.quantile(delta[valid], [0.025, 0.975])
        yield dict(
            comparison=label,
            region=group,
            attribute=attribute,
            rows=len(gold),
            clusters=n,
            evidence=actual[0, 0],
            left_called=actual[0, 1],
            left_tp=actual[0, 2],
            right_called=actual[1, 1],
            right_tp=actual[1, 2],
            left_f1=fl,
            right_f1=fr,
            delta_f1=fl - fr,
            valid_draws=valid.sum(),
            delta_p025=low,
            delta_p975=high,
        )


def build():
    paired = pd.read_csv(REVIEW / "paired.csv")
    text = pd.read_csv(REVIEW / "text_review.csv")
    hold = pd.read_csv(REVIEW / "text_holdout.csv")
    descriptions = pd.read_parquet(ASSETS / "structures.parquet")
    volume = pd.read_parquet(
        OUT / "lights.parquet", columns=["record_id", "source", "volume"]
    )
    descriptions = descriptions.merge(volume, on="record_id", validate="1:1")
    rename = {k: "ref_" + k for k in CORE}
    p = paired.merge(
        text.rename(columns=rename), on=["sha1", "record_id"], validate="1:1"
    ).merge(descriptions, on="record_id", validate="1:1")
    membership = pd.read_parquet(
        OUT / "global/membership.parquet", columns=["entity_id", "station_id"]
    )
    stations = pd.read_parquet(
        OUT / "global/stations.parquet", columns=["station_id", "country", "continent"]
    )
    p = (
        p.assign(entity_id="wd:" + p.qid)
        .merge(membership, on="entity_id", validate="1:1")
        .merge(stations, on="station_id", validate="1:1")
    )
    vlm = pd.DataFrame.from_dict(read("paired"), orient="index")[list(CORE)].add_prefix(
        "image_"
    )
    p = p.merge(vlm, left_on="sha1", right_index=True, validate="1:1").sort_values(
        "sha1"
    )
    h = (
        hold.rename(columns=rename)
        .merge(descriptions, on=["record_id", "key"], validate="1:1")
        .sort_values("key")
    )
    if (
        len(p) != 500
        or len(h) != 200
        or not h.key.is_unique
        or set(h.key) & set(p.key)
        or not (p.stratum == p.source + p.volume.astype(str)).all()
    ):
        raise ValueError("Broken validation groups")
    p["country"] = p.country.fillna("unknown")
    p["continent"] = p.continent.fillna("unknown")
    baseline = json.loads((ASSETS / "comparison.json").read_bytes())
    result = []
    for name, rows, region, block, a, b, original in [
        (
            "llm_vs_vlm",
            p,
            "continent",
            "country",
            "llm_",
            "image_",
            [baseline["raw_llm"], baseline["photo_vs_text"]],
        ),
        (
            "policy_vs_llm",
            h,
            "source",
            "key",
            "",
            "llm_",
            [baseline["holdout"]["guarded"], baseline["holdout"]["raw_llm"]],
        ),
    ]:
        for idx, (group, x) in enumerate(
            [("all", rows), *rows.groupby(region, sort=True)]
        ):

            def fields(prefix):
                return x[[prefix + k for k in CORE]].rename(
                    columns=lambda k: k[len(prefix) :]
                )

            metrics = list(
                compare(
                    name,
                    group,
                    fields(a),
                    fields(b),
                    fields("ref_"),
                    x[block],
                    20261215 + idx,
                )
            )
            if group == "all":
                for r in metrics:
                    for arm, stats in zip(["left", "right"], original):
                        ref = stats[r["attribute"]]
                        if (
                            r[arm + "_tp"] != ref["tp"]
                            or r[arm + "_called"] != ref["called"]
                            or r["evidence"] != ref["evidence"]
                        ):
                            raise ValueError("Disagrees with frozen evaluation")
            result.extend(metrics)
    table = pd.DataFrame(result)
    table.to_csv(ASSETS / "regional_comparison.csv", index=False, float_format="%.9f")
    print(
        table[
            table.region.isin(["all", "Europe", "Asia", "North America", "nga", "uscg"])
        ][
            [
                "region",
                "attribute",
                "rows",
                "clusters",
                "left_f1",
                "right_f1",
                "delta_p025",
                "delta_p975",
            ]
        ]
        .round(3)
        .to_string(index=False)
    )


if __name__ == "__main__":
    build()
