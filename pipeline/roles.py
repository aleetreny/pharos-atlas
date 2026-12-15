"""Separate official support and use, then validate across independent catalogues.

Run from the project root. Never make canonical admission decisions from this file.
"""

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from scipy.special import expit
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import precision_recall_fscore_support

from .chronology import coords
from .contextual import neighbourhood
from .support import features, POSITIVE, NEGATIVE
from .transfer import FLOATING

RADII = [75, 25, 150]
MIN_GAP = 100
BACK_GAP = 10
PURGE = 1000
CUTOFF = 0.5
SEED = 127133
REPS = 1000
CLASSES = POSITIVE | NEGATIVE | {"minor_light"}
EXTERNAL = {"co_dimar", "br_ibge_bc250", "ar_shn_wfs"}
SITE = ["source", "source_id"]
QID_FEATURES = ["qid", "linked_major", "linked_tower"]


def nearest(a, b):
    """Indices in b. Include unlabelled rows; equal-distance alternatives fail the gap test."""
    if not len(a) or not len(b):
        raise ValueError("Empty index")
    distance, ids = cKDTree(coords(b)).query(coords(a), k=2)
    return (
        b.index.to_numpy()[ids[:, 0]],
        distance[:, 0],
        distance[:, 1] - distance[:, 0],
    )


def distances(aids, official):
    """Measure both separations before filtering on either type or catalogue admission."""
    if (
        not aids.index.is_unique
        or not official.index.is_unique
        or official.duplicated(SITE).any()
    ):
        raise ValueError("Nonunique inputs")
    a = aids.dropna(subset=["lat", "lon"])
    ref = official.dropna(subset=["lat", "lon"]).copy()
    if not ref.lat.between(-90, 90).all() or not ref.lon.between(-180, 180).all():
        raise ValueError("Invalid coordinate")
    ref["j"], ref["dist_m"], ref["gap_m"] = nearest(ref, a)
    parts = []
    for _, v in ref.groupby("source", sort=True):
        assigned = a.loc[v.j.unique()]
        i, _, gap = nearest(assigned, v)
        back = pd.DataFrame({"reverse": i, "reverse_gap_m": gap}, index=assigned.index)
        parts.append(v.join(back, on="j", validate="many_to_one"))
    return pd.concat(parts).sort_index()


def paired(ref, radius):
    """Return at most one reference per aid, never use the assigned aid's features to label it."""
    v = ref[
        ref.station_type.isin(CLASSES) & ref.dist_m.lt(radius) & ref.gap_m.gt(MIN_GAP)
    ]
    back = v[v.reverse == v.index]
    clear = back[back.reverse_gap_m.gt(BACK_GAP)]
    unique = clear[~clear.j.duplicated(keep=False)].copy()
    stats = dict(
        forward=len(v),
        reverse=len(back),
        separated=len(clear),
        single_source=len(unique),
    )
    unique["positive"] = unique.station_type.isin(POSITIVE)
    # A tower on a breakwater can carry a port light. Sensitivity only.
    name = (
        unique.name.fillna("")
        + " "
        + unique.get("name_local", pd.Series("", index=unique.index)).fillna("")
    )
    unique["breakwater"] = unique.source.isin(
        ["kr_mof_busan", "jp_jcg_supplements"]
    ) & name.str.contains("防波堤|방파제")
    unique["functional"] = unique.positive & ~unique.breakwater
    return unique.set_index("j", verify_integrity=True).sort_index(), stats


def design(d, structures):
    """Raw NGA/USCG inputs and, separately, availability of linkage to Wikidata."""
    x = features(d).join(neighbourhood(d))
    source = structures.set_index("record_id", verify_integrity=True).reindex(
        d.record_id
    )
    source.index = d.index
    h = source.tower_m
    x["height_na"] = h.isna()
    x["height"] = np.log1p(h.clip(0, 100).fillna(0))
    x["masonry_form"] = source["shape"].isin(
        ["conical", "polygonal", "round or cylindrical", "house"]
    )
    x["skeletal"] = source["shape"].eq("skeletal").fillna(False)
    x["high_support"] = h.ge(12).fillna(False)
    x["substantial"] = h.ge(8).fillna(False) & d.range_nm.ge(10).fillna(False)
    x["high_range"] = d.range_nm.gt(10).fillna(False)
    x["low_range"] = d.range_nm.le(6).fillna(False)
    x["short_low"] = d.focal_m.le(12).fillna(False) & x.low_range
    x["isolated_major"] = x.high_range & x.neighbors_750.eq(0)
    x["linked_major"] = x.high_range & d.qid.notna()
    x["linked_tower"] = x.tower.eq(1) & d.qid.notna()
    x["auxiliary"] = d.racon.notna() | d.sound.notna()
    n = d.name.fillna("")
    st = d.structure.fillna("")
    x["wharf"] = n.str.contains(
        r"(?i)\b(?:quay|breakwater|pier|wharf|jetty|dock|jetties|mole|berth|marina|basin)\b"
    )
    x["air"] = n.str.contains(r"(?i)\b(?:air|aero|aviation|airport|aeronautical)\b")
    x["range_role"] = n.str.contains(
        r"(?i)\b(?:leading|alignment|rear|front|range|enfilation)\b"
    )
    x["panel"] = st.str.contains(
        r"(?i)\b(?:daymarks?|dayboards?|triang\w*|trapezoid\w*|boards?|diamonds?)\b"
    )
    x["lateral_mark"] = st.str.contains(
        r"(?i)\b(?:topmarks?|starboard|port hand|cardinal|isolated danger|lateral)\b"
    )
    x["leading_panel"] = x.range_role & x.panel
    x["lens_housing"] = st.str.contains(
        r"(?i)\b(?:lantern|gallery|dwelling|keeper|balcony|dome)\b"
    )
    x["numbered"] = n.str.contains(r"(?i)\b(?:no\.?|number)\s*\d|\s\d+[A-Z]?\.?$")
    x["rhythm"] = d.characteristic.fillna("").str.contains(r"(?i)\b(?:fl|lfl|oc|iso)\b")
    x["multiple_flash"] = d.characteristic.fillna("").str.contains(r"\([2-9]")
    x = x.astype(float)
    if not np.isfinite(x).all().all():
        raise ValueError("Nonfinite feature")
    return x


def proposed(d, structures, admitted):
    """Exploratory rule selected on known providers, evaluated without subsequent tuning."""

    def word(text, pattern):
        return text.str.contains(r"(?i)\b(?:" + pattern + r")\b")

    h = structures.set_index("record_id", verify_integrity=True).tower_m.reindex(
        d.record_id
    )
    h.index = d.index
    height = h.fillna(-1)
    n, st = d.name.fillna(""), d.structure.fillna("")
    r = d.range_nm.fillna(-1)
    tower = word(st, "tower|lighthouse|house|pagoda|obelisk|dwelling|pyramid")
    layout = word(n, "leading|rear|front|range|alignment")
    other = d.aid_subtype.eq("FL").fillna(False) | word(
        n + " " + st,
        "daybeacon|buoy|lightvessel|lightship|lightfloat|aviation|aeronautical|aero|air|airport|platform|bridge|oil|flare|crane|derrick",
    )
    minor = word(
        st,
        "isolated danger|topmark|cardinal|starboard|port hand|dayboard|trapezoid|trapezoidal|triangular|stake|post|pile|pole|mast|spar|daymark|pylon|skeleton|framework|metal column",
    )
    home = word(st, "lantern|keeper|house|dwelling|gallery|masonry|brick")
    flag = word(
        st, "topmark|cardinal|isolated danger|dayboard|triangular|trapezoidal|daymark"
    ) | word(n, "buoy|aeronautical|aviation")
    heavy = (r >= 12) | (d.focal_m.fillna(-1) >= 16) | (height >= 12) | home
    linked = d.qid.notna() & ~layout & ~word(st, "topmark|cardinal|isolated danger")
    major = ~minor & ~layout & heavy & admitted
    substantial = tower & (height >= 10) & (r >= 14) & ~flag
    traditional = home & tower & ~flag & (r >= 10)
    mole = ~flag & (height >= 7) & tower & word(n, "breakwater") & word(st, "concrete")
    return (~other & (linked | major | substantial | traditional)) | mole


def purge(candidates, held, d):
    """Keep complete countries, shared QIDs and near neighbours on the test side only."""
    if not len(held):
        return candidates.copy()
    t = d.loc[held.index]
    c = d.loc[candidates.index]
    m = cKDTree(coords(t)).query(coords(c))[0]
    return candidates.loc[
        ~candidates.source.isin(held.source)
        & ~candidates.country.isin(held.country)
        & ~c.qid.isin(t.qid.dropna())
        & (m > PURGE)
    ]


def fit(x, y):
    """Fold-specific continuous scaling. Export unscaled coefficients for direct scoring."""
    scale = x.std(ddof=0).clip(lower=1)
    X = x / scale
    model = LogisticRegression(alpha=2.0, max_iter=1200, random_state=SEED).fit(X, y)
    if model.n_iter_[0] >= model.max_iter:
        raise ValueError("No convergence")
    w = model.coef_[0] / scale.to_numpy()
    b = float(model.intercept_[0])
    if not np.allclose(expit(x.values @ w + b), model.predict_proba(X)[:, 1]):
        raise ValueError("Coefficient conversion")
    return w, b


def crossfit(x, d, train):
    rows = d[["id", "record_id"]].copy()
    rows["admitted"] = d["class"].isin(["linked", "coastal_candidate"])
    rows["held_out_provider"] = rows.index.isin(train.index)
    models = {}
    folds = {}
    for key, z in [("role", x), ("anonymous", x.drop(columns=QID_FEATURES))]:
        w, b = fit(z.loc[train.index], train.positive)
        models[key] = dict(weights=dict(zip(z.columns, w)), intercept=b)
        rows[key + "_full"] = expit(z.to_numpy() @ w + b)
        p = rows[key + "_full"].copy()
        p.loc[train.index] = np.nan
        for name, hold in train.groupby("source"):
            tr = purge(train, hold, d)
            if (
                not len(tr)
                or tr.positive.nunique() != 2
                or p.loc[hold.index].notna().any()
            ):
                raise ValueError("Invalid fold")
            w, b = fit(z.loc[tr.index], tr.positive)
            p.loc[hold.index] = expit(z.loc[hold.index].to_numpy() @ w + b)
            folds[name] = dict(
                n=len(hold),
                train=len(tr),
                purged=len(train) - len(hold) - len(tr),
                nearest_train_m=float(
                    cKDTree(coords(d.loc[tr.index]))
                    .query(coords(d.loc[hold.index]))[0]
                    .min()
                ),
                shared_qids=int(
                    d.loc[tr.index, "qid"].isin(d.loc[hold.index, "qid"].dropna()).sum()
                ),
            )
        if not np.isfinite(p).all():
            raise ValueError("Unscored examples")
        rows[key + "_score"] = p
        rows[key] = p.ge(CUTOFF)
    return rows, models, folds


def scores(v, target="positive", bootstrap=False):
    if not len(v):
        return {"n": 0}
    y = v[target].to_numpy(bool)
    result = dict(n=len(v), positive=int(sum(y)))
    if bootstrap:
        cells = pd.factorize(list_cells(v))[0]
        groups = cells.max() + 1
        result["cells"] = int(groups)
        rng = np.random.default_rng(SEED)
        weights = rng.multinomial(groups, np.full(groups, 1 / groups), size=REPS)
    for col in ["admitted", "role", "anonymous", "proposed"]:
        p = v[col].to_numpy(bool)
        a, b, c, _ = precision_recall_fscore_support(
            y, p, average="binary", zero_division=0
        )
        metrics = dict(
            tp=int(sum(y & p)),
            fp=int(sum(~y & p)),
            fn=int(sum(y & ~p)),
            precision=float(a),
            recall=float(b),
            f1=float(c) if y.any() else None,
        )
        if bootstrap and y.any():
            tp, n, chosen = [
                weights @ np.bincount(cells, weights=t) for t in (y & p, y, p)
            ]
            valid = n > 0
            metrics["n_reps"] = int(valid.sum())
            metrics["f1_cell_interval"] = np.percentile(
                2 * tp[valid] / (n[valid] + chosen[valid]), [2.5, 97.5]
            ).tolist()
        result[col] = metrics
    return result


def list_cells(t):
    return np.floor(t.lat.to_numpy()) * 360 + np.floor(t.lon.to_numpy())


def assess(t, bootstrap=True):
    return dict(
        total=scores(t, bootstrap=bootstrap),
        port_function=scores(t, "functional"),
        without_qid=scores(t[t.qid.isna()]),
        vs_float=scores(
            t[
                t.positive
                | t.station_type.isin(FLOATING | {"buoy_(lighted)", "lightship"})
            ]
        ),
        by_provider={k: scores(v) for k, v in t.groupby("source")},
    )


def labelled_scores(matches, pred, d):
    return (
        matches[["source", "country", "station_type", "positive", "functional"]]
        .join(pred[["admitted", "role", "anonymous", "proposed"]])
        .join(d[["qid", "lat", "lon"]])
    )


def diagnostic(d, official, pred, previous):
    """Apply two changes independently to the original 75 m comparison, keeping its denominator."""
    keys = previous[~previous.seen].copy()
    z = keys.merge(
        official[SITE + ["name", "name_local", "station_type"]],
        on=SITE,
        suffixes=("", "_new"),
        validate="one_to_one",
    )
    if len(z) != len(keys):
        raise ValueError("Missing baseline references")
    matches = distances(d, official)
    rev = matches[SITE + ["j", "reverse", "reverse_gap_m"]].copy()
    rev["other_closer"] = rev.reverse.ne(rev.index)
    rev["hydro_id"] = rev.j.map(d.id)
    z = z.merge(rev, on=SITE, validate="one_to_one")
    if not z.id.eq(z.hydro_id).all():
        raise ValueError("Changed frozen baseline")
    z = z.merge(
        pred[["id", "admitted", "role", "anonymous"]], on="id", validate="one_to_one"
    )
    if not z.core.eq(z.admitted).all():
        raise ValueError("Changed end to end")

    # Only admission is comparable here. Never report in-sample performance of the new model.
    def counts(v):
        y = v.positive.to_numpy(bool)
        p = v.admitted.to_numpy(bool)
        tp, fp, fn = map(lambda a: int(a.sum()), [p & y, p & ~y, ~p & y])
        return dict(n=len(v), tp=tp, fp=fp, fn=fn, f1=2 * tp / max(1, 2 * tp + fp + fn))

    result = dict(frozen=counts(z), closer_reference=counts(z[z.other_closer]))
    same = z[~z.other_closer & z.reverse_gap_m.gt(BACK_GAP)].copy()
    result["reciprocal"] = counts(same)
    result["mixed_before"] = counts(z[z.source.eq("br_ibge_bc250")])
    for kind, part in [("typed", z), ("reciprocal_typed", same)]:
        subset = part[~part.station_type_new.eq("farol_or_farolete")].copy()
        subset.loc[subset.source.eq("br_ibge_bc250"), "positive"] = (
            subset.station_type_new.eq("lighthouse")
        )
        result[kind] = counts(subset)
    return result
