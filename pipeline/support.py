"""Portable diagnostic for disagreement between official support classes and catalogue decisions."""

import numpy as np
import pandas as pd
from pathlib import Path
from scipy.special import expit
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold, LeaveOneGroupOut
from sklearn.preprocessing import StandardScaler
from .catalog import nearest, TYPES
from .classify import measures
from .sources import OUT, sha, write
from .transfer import FLOATING, FIXED, DEST

POSITIVE = TYPES | {"tower_light_support"}
NEGATIVE = FIXED | FLOATING | {"buoy_(lighted)", "beacon_(lighted)", "lightship"}
# The function of a support and the historical status of the station can disagree.
TERMS = {
    "float": r"buoy|lightvessel|lightship|lightfloat",
    "minor": r"post|stake|pile|dayboard|pole|spar|mast|beacon|topmark|tripod|dolphin",
    "port": r"pier|breakwater|harbou?r|jetty|jetee|mole|quay|wharf|dock|marina|entrance|head",
    "range": r"range|leading|front|rear|directional|upper|lower",
    "industry": r"platform|crane|oil|tank|pipeline|chimney|derrick|flare|antenna",
    "mark": r"isolated danger|cardinal|port hand|starboard|lateral",
    "tower": r"tower|lighthouse|pagoda|cupola|belfry|castle|obelisk|house|pyramid|fort",
    "narrow": r"pipe|pole|framework|skeleton|skeletal|mast|lattice|pylon",
    "form": r"conical|round|cylindrical|stone|masonry|brick|octagonal|lantern|dwelling",
    "day": r"bands?|stripes?|checkered|chequered|spiral",
    "lateral_colour": r"red|green",
    "minor_mark": r"yellow|black",
    "coast": r"island|cape|point|isle|rock|cabo|cap|pointe|headland",
}


def features(d):
    text = d.name.fillna("") + " " + d.structure.fillna("")
    x = {
        name: text.str.contains(r"(?i)\b(?:" + pattern + r")\b")
        for name, pattern in TERMS.items()
    }
    for name, series, top in [
        ("range_nm", d.range_nm, 40),
        ("focal_m", d.focal_m, 120),
    ]:
        x[name] = np.log1p(series.clip(0, top).fillna(0))
        x[name + "_na"] = series.isna()
    x["qid"] = d.qid.notna()
    x["many_colours"] = d.characteristic.str.contains(r"[WRG]{2,}", na=False)
    x["sectors"] = d.remarks.str.contains(r"[°^]", na=False)
    x["floating_subtype"] = d.aid_subtype.eq("FL").fillna(False)
    return pd.DataFrame(x).astype(float)


def labelled(d, sources):
    r = sources[sources.station_type.isin(POSITIVE | NEGATIVE)]
    m = nearest(r, d)
    m = m[m.m.lt(75) & m.gap.gt(100)].join(
        r[["source", "source_id", "country", "station_type"]], on="i"
    )
    m["positive"] = m.station_type.isin(POSITIVE)
    # Keep only a single independent provider for each labelled point, including across folds.
    ok = m.groupby("j").source.transform("nunique").eq(1) & m.groupby(
        "j"
    ).positive.transform("nunique").eq(1)
    return (
        m[ok].sort_values(["m", "i"]).drop_duplicates("j").set_index("j").sort_index()
    )


def fit(x, y):
    scale = StandardScaler().fit(x)
    model = LogisticRegression(alpha=2.0, max_iter=1000).fit(scale.transform(x), y)
    w = model.coef_[0] / scale.scale_
    b = float(model.intercept_[0] - scale.mean_ @ w)
    if not np.allclose(
        expit(x.values @ w + b), model.predict_proba(scale.transform(x))[:, 1]
    ):
        raise ValueError("Coefficient conversion")
    return w, b


def crossfit(x, y, groups, splitter):
    p = np.full(len(x), np.nan)
    for train, test in splitter.split(x, y, groups):
        if set(groups[train]) & set(groups[test]) or np.isfinite(p[test]).any():
            raise ValueError("Contaminated fold")
        w, b = fit(x.iloc[train], y[train])
        p[test] = expit(x.values[test] @ w + b)
    if not np.isfinite(p).all():
        raise ValueError("Incomplete crossfit")
    return p


def build():
    DEST.mkdir(exist_ok=True, parents=True)
    paths = [OUT / "classified.parquet", OUT / "global/registers.parquet"]
    d, source = map(pd.read_parquet, paths)
    matches = labelled(d, source)
    x = features(d)
    v = x.loc[matches.index]
    y = matches.positive.to_numpy(dtype=bool)
    group = matches.source.to_numpy()
    g = d.loc[matches.index]
    cell = np.floor(g.lat.values) * 360 + np.floor(g.lon.values)
    by_grid = crossfit(v, y, cell, GroupKFold(5))
    by_source = crossfit(v, y, group, LeaveOneGroupOut())
    no_qid = crossfit(v.drop(columns="qid"), y, group, LeaveOneGroupOut())
    w, b = fit(v, y)
    scores = d[["id", "record_id"]].copy()
    scores["score"] = expit(x.values @ w + b)
    scores.loc[matches.index, "score"] = by_source
    scores["evaluation"] = np.where(
        scores.index.isin(matches.index), "held_out_provider", "extrapolation"
    )
    scores["source_class"] = matches.station_type
    scores["source"] = matches.source
    scores["source_id"] = matches.source_id
    scores["separation_m"] = matches.m
    # After error analysis: explicit channel/range descriptions are not evidence of a major light.
    # Do not discard a separately documented tower when a secondary signal helps an alignment.
    channel = d.name.fillna("").str.contains(
        r"(?i)\b(?:leading|range|rear|front|buoy|jetty|jetee|wharf|quay|breakwater)\b"
    ) | d.structure.fillna("").str.contains(
        r"(?i)\b(?:buoy|cardinal|isolated danger|daymark|trapezoidal|triangular)\b"
    )
    scores["recheck"] = channel | x.floating_subtype.eq(1)
    scores["guarded"] = scores.score.ge(0.5) & ~scores.recheck
    scores.to_parquet(DEST / "support.parquet", index=False, compression="zstd")
    scenarios = dict(
        core=g["class"].isin(["linked", "coastal_candidate"]).to_numpy(),
        geo=by_grid >= 0.5,
        provider=by_source >= 0.5,
        provider_without_qid=no_qid >= 0.5,
        posthoc_guard=scores.loc[matches.index, "guarded"].to_numpy(dtype=bool),
    )

    def results(mask):
        return {k: measures(y[mask], p[mask]) for k, p in scenarios.items()}

    full = results(np.ones(len(y), bool))
    summary = dict(
        inputs={str(p): sha(p) for p in paths},
        scores_sha256=sha(DEST / "support.parquet"),
        positive=sorted(POSITIVE),
        negative=sorted(NEGATIVE),
        coefficients=dict(zip(x.columns, w)),
        intercept=b,
        all=full,
        without_qid=results(~v.qid.values.astype(bool)),
        by_provider={k: results(group == k) for k in sorted(set(group))},
        terms=TERMS,
        code_sha256=sha(Path(__file__)),
        gate="research_only",
    )
    write(DEST / "support.json", summary)
    print(full)


if __name__ == "__main__":
    build()
