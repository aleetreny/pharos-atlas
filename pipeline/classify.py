"""Weak supervision for review queues, independent of OSM. Preserve abstentions."""

import json
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import precision_recall_fscore_support
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from .sources import OUT, write


def measures(y, p):
    a, b, c, _ = precision_recall_fscore_support(
        y, p, average="binary", zero_division=0
    )
    return dict(
        n=len(y),
        positive=int(np.sum(y)),
        tp=int(np.sum(y & p)),
        fp=int(np.sum(~y & p)),
        fn=int(np.sum(y & ~p)),
        precision=float(a),
        recall=float(b),
        f1=float(c),
    )


def evidence(d):
    desc = d.structure.fillna("")
    name = d.name.fillna("")
    afloat = d.aid_subtype.eq("FL") | name.str.contains(
        r"\b(?:buoy|lightvessel|lightship|lightfloat)\b", case=False
    )
    structure = desc.str.contains(
        r"\b(?:tower|lighthouse|house|campanile|castle|cupola|fort|pyramid|pagoda|obelisk)\b",
        case=False,
    )
    minor = desc.str.contains(
        r"\b(?:post|stake|pile|dayboard|dolphin|pole|spar|mast|beacon|topmark|buoy|tripod)\b",
        case=False,
    )
    warning = name.str.contains(
        r"\b(?:directional|rear|front|range|leading|airport|platform|pier|jetty|beacon|racon|oil|bridge|aero|breakwater|buoy)\b",
        case=False,
    )
    short = d.range_nm.fillna(0).le(6) & d.focal_m.fillna(0).le(12)
    verified_link = (
        d.qid.notna()
        & d.evidence.isin(["both", "admiralty", "catalog"])
        & d.meters.le(250)
    )
    positive = verified_link & ~afloat & ~(minor & ~structure & short)
    negative = afloat | ((minor | warning) & short & d.qid.isna() & ~structure)
    weak = pd.Series(np.where(positive, 1, np.where(negative, 0, -1)), index=d.index)
    return weak, structure, afloat, warning, minor


def build():
    d = pd.read_parquet(OUT / "stations.parquet")
    from .optics.catalog import recover_heights
    from .sources import RAW

    d["height_recovered"] = False
    recover_heights(d, RAW / "nga/marlin.json")
    y, tower, afloat, warning, minor = evidence(d)
    x = pd.DataFrame(
        {
            "structure": d.structure.fillna("")
            .str.lower()
            .str.replace(r"\d+", "", regex=True),
            "height": d.focal_m.clip(upper=120).fillna(-1),
            "range": d.range_nm.clip(upper=35).fillna(-1),
            "height_missing": d.focal_m.isna().astype(int),
            "range_missing": d.range_nm.isna().astype(int),
        }
    )

    def fit(idx):
        prep = ColumnTransformer(
            [
                (
                    "txt",
                    TfidfVectorizer(ngram_range=(1, 2), min_df=4, sublinear_tf=True),
                    "structure",
                ),
                (
                    "num",
                    StandardScaler(),
                    ["height", "range", "height_missing", "range_missing"],
                ),
            ]
        )
        return make_pipeline(
            prep,
            LogisticRegression(
                alpha=0.5, class_weight="balanced", max_iter=1000, random_state=17
            ),
        ).fit(x.iloc[idx], y.iloc[idx])

    use = np.where(y >= 0)[0]
    grids = (np.floor(d.lat.iloc[use]) * 360 + np.floor(d.lon.iloc[use])).astype(int)
    held = np.full(len(d), np.nan)
    folds = np.full(len(d), -1)
    for i, (train, test) in enumerate(GroupKFold(5).split(use, groups=grids)):
        ids = use[test]
        model = fit(use[train])
        # Fit the threshold inside each training fold on distinct geographic cells.
        train_ids = use[train]
        fit_ids, cal_ids = next(
            GroupKFold(4).split(train_ids, groups=grids.iloc[train])
        )
        inner = fit(train_ids[fit_ids])
        cal = inner.predict_proba(x.iloc[train_ids[cal_ids]])[:, 1]
        target = y.iloc[train_ids[cal_ids]].eq(1).to_numpy()
        threshold = max(
            np.arange(0.50, 0.96, 0.025), key=lambda p: measures(target, cal >= p)["f1"]
        )
        d.loc[ids, "cutoff"] = threshold
        held[ids] = model.predict_proba(x.iloc[ids])[:, 1]
        folds[ids] = i
    final = fit(use)
    p = final.predict_proba(x)[:, 1]
    # Exclude sites unusable as physical towers, keep doubtful matches in the review table.
    major = (d.range_nm.ge(12) & d.focal_m.ge(10)) | (
        tower & d.range_nm.ge(8) & d.focal_m.ge(7)
    )
    industrial = d.structure.fillna("").str.contains(
        r"\b(?:radio|antenna|isolated danger|cardinal|chimney|crane|aerial|platform|derrick|pipeline|flare|oil|buoy|port \(A|starboard \(A)\b",
        case=False,
    )
    incompatible = (
        industrial
        | afloat
        | warning
        | ((~tower) & minor)
        | d.range_nm.gt(60)
        | d.focal_m.gt(600)
    )
    optical = ~d.characteristic.fillna("").str.match(r"^\s*(?:$|[A-Z]{1,3}\s*\([-• ])")
    candidate = (p >= max(0.8, d.cutoff.median())) & major & optical & ~incompatible
    d["score"] = p
    d["class"] = np.select(
        [afloat, d.qid.notna(), candidate, (p < 0.2) | incompatible],
        ["floating", "linked", "coastal_candidate", "other_aid"],
        default="review",
    )
    d["weak_label"] = y
    d["fold"] = folds
    d["held_out"] = held
    metrics = {
        "labels": "proxy only; not gold labels",
        "n_by_class": d["class"].value_counts().to_dict(),
    }
    for name, mask in {
        "all": y.ge(0),
        "fixed": y.ge(0) & ~afloat,
        "nga": y.ge(0) & d.source.eq("nga"),
        "uscg": y.ge(0) & d.source.eq("uscg"),
    }.items():
        metrics[name] = measures(
            y[mask].eq(1).to_numpy(), held[mask] >= d.loc[mask, "cutoff"].to_numpy()
        )
    features = final.steps[0][1].get_feature_names_out().tolist()
    model = final.steps[1][1]
    prep = final.steps[0][1].named_transformers_
    write(
        OUT / "classification_model.json",
        dict(
            features=features,
            coefficients=model.coef_[0].tolist(),
            intercept=model.intercept_[0],
            idf=prep["txt"].idf_.tolist(),
            mean=prep["num"].mean_.tolist(),
            scale=prep["num"].scale_.tolist(),
        ),
    )
    write(OUT / "classification.json", metrics)
    d.to_parquet(OUT / "classified.parquet", index=False, compression="zstd")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    build()
