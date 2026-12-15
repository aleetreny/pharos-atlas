"""Pre-specified alternatives for triage. Never use held-out fine attributes to train the ranking."""

import json
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import GroupKFold
from .classify import measures
from .sources import OUT, write
from .encyclopedia import read, REVIEW, ASSETS


def train(features, labels, groups):
    X, Z = features
    y = np.asarray(labels)
    full = np.zeros(len(X))
    models = []

    def fit(idx, test):
        scaler = StandardScaler().fit(X[idx])
        a = np.hstack((scaler.transform(X), 8 * Z))
        model = LogisticRegression(C=0.3, random_state=31, max_iter=1000).fit(
            a[idx], y[idx]
        )
        score = model.predict_proba(a[test])[:, 1]
        return score, dict(
            mean=scaler.mean_.tolist(),
            std=scaler.scale_.tolist(),
            intercept=float(model.intercept_[0]),
            coef=model.coef_[0].tolist(),
            dino_multiplier=8,
        )

    for tr, te in GroupKFold(5).split(X[: len(y)], y, groups):
        full[te], model = fit(tr, te)
        models.append(model)
    full[len(y) :], model = fit(np.arange(len(y)), np.arange(len(y), len(X)))
    return full, model, models


def scores(raw):
    prior = pd.read_csv(REVIEW / "triage_development.csv").rename(
        columns={"commons_sha1": "sha1"}
    )
    blind = pd.read_csv(REVIEW / "photo_review.csv")
    training = pd.concat((prior, blind), ignore_index=True)
    if not training.sha1.is_unique:
        raise ValueError("Label collision")
    files = training.sha1.tolist() + sorted(raw.keys() - set(training.sha1))
    groups = pd.read_csv(REVIEW / "train_groups.csv")
    if not groups.sha1.equals(training.sha1) or groups.station_id.isna().any():
        raise ValueError("Training set changed")
    assoc = groups.station_id
    features = (
        np.asarray([raw[x]["logits"] for x in files]),
        np.asarray([raw[x]["embedding"] for x in files]),
    )
    y = training.exterior_candidate
    p, model, folds = train(features, y, assoc.to_numpy())
    report = {
        str(t): measures(y, p[: len(y)] >= t)
        for t in (0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9)
    }
    model.update(
        n=len(training),
        validation="grouped out of fold development only",
        metrics=report,
    )
    return pd.Series(p, index=files), model


def build():
    p, model = scores(read("enc"))
    write(ASSETS / "joint_calibration.json", model)
    p.rename("joint_score").rename_axis("sha1").reset_index().to_parquet(
        ASSETS / "joint_score.parquet", index=False
    )
    print(model["metrics"])


if __name__ == "__main__":
    build()


def evaluate_fine():
    from .attributes import DETAIL
    from .encyclopedia import evaluate
    from .paired import THUMB, multichromatic

    sample = pd.read_csv(REVIEW / "fine_sample.csv")
    ref = pd.read_csv(REVIEW / "fine_review.csv")
    if not ref.sha1.equals(sample.sha1) or len(ref) != 300 or not ref.sha1.is_unique:
        raise ValueError("Changed visual reference")
    train = set(pd.read_csv(REVIEW / "triage_development.csv").commons_sha1) | set(
        pd.read_csv(REVIEW / "photo_review.csv").sha1
    )
    if train & set(sample.sha1):
        raise ValueError("Non-independent images")
    fine = pd.read_csv(REVIEW / "fine_groups.csv")
    if (
        not fine.sha1.equals(sample.sha1)
        or fine.station_id.nunique() != 300
        or set(fine.station_id)
        & set(pd.read_csv(REVIEW / "train_groups.csv").station_id)
    ):
        raise ValueError("Non-independent stations")
    raw = read("enc")
    gold = ref.set_index("sha1")
    predicted = pd.DataFrame.from_dict(read("detail"), orient="index").loc[gold.index]
    for k, vocab in DETAIL.items():
        if not gold[k].isin(vocab).all() or not predicted[k].isin(vocab).all():
            raise ValueError(k)
    t = (
        pd.read_parquet(ASSETS / "joint_score.parquet")
        .set_index("sha1")
        .loc[gold.index]
    )
    model = json.loads((ASSETS / "calibration.json").read_bytes())
    z = (np.array([raw[k]["logits"] for k in gold.index]) - model["mean"]) / model[
        "std"
    ]
    t["basic"] = 1 / (
        1 + np.exp(-(z @ np.array(model["coefficients"][0]) + model["intercept"][0]))
    )
    t["chromatic"] = [
        multichromatic((THUMB / (k + ".img")).read_bytes()) for k in gold.index
    ]
    t["top"] = [np.argmax(raw[k]["logits"]) for k in gold.index]
    y = gold.exterior_candidate.eq(1)
    mono = gold.visibly_monochrome.eq(1)
    valid = ~mono & y
    report = {
        "siglip": measures(y, t.basic.ge(0.75)),
        "joint": measures(y, t.joint_score.ge(0.8)),
        "monochrome": int(mono.sum()),
        "unvetoed": int((t.chromatic & mono).sum()),
        "false_veto": int((valid & ~t.chromatic).sum()),
        "fine": evaluate(gold, predicted, DETAIL),
        "fine_daylight": evaluate(gold[valid], predicted[valid], DETAIL),
    }
    gate = t.chromatic & ~t.top.isin([2, 3, 4, 5, 6, 7, 9])
    for key, positive in [
        ("basic_selected", t.basic.ge(0.75)),
        ("joint_selected", t.joint_score.ge(0.8)),
    ]:
        report[key] = measures(valid, gate & positive)
    write(ASSETS / "fine_audit.json", report)
    return report


def retrieval():
    # Diagnostic only. Compare to the expected concordance of a random known candidate.
    # Never condition the image ranking on the text attributes used to measure it.
    a = pd.read_parquet(ASSETS / "hero_candidates.parquet")[["qid", "station_id"]]
    b = pd.read_parquet(
        OUT / "global/stations.parquet", columns=["station_id", "country"]
    )
    a = a.merge(b, on="station_id", validate="1:1")
    links = pd.read_parquet(
        OUT / "global/lights.parquet", columns=["record_id", "entity_id"]
    ).merge(
        pd.read_parquet(
            OUT / "global/membership.parquet", columns=["entity_id", "station_id"]
        ),
        on="entity_id",
        validate="m:1",
    )
    links = links.merge(
        pd.read_parquet(ASSETS / "structures.parquet"), on="record_id", validate="m:1"
    )
    nn = pd.read_parquet(ASSETS / "knn.parquet")
    report = {}
    for attr in ["shape", "pattern", "base"]:
        facts = (
            links[links[attr].notna() & links[attr].ne("unknown")]
            .groupby("station_id")[attr]
            .agg(["first", "nunique"])
        )
        facts = facts[facts["nunique"] == 1]
        labels = a.merge(facts, on="station_id").set_index("qid")
        x = nn[nn.qid.isin(labels.index) & nn.neighbor.isin(labels.index)].copy()
        x["same"] = x.qid.map(labels["first"]) == x.neighbor.map(labels["first"])
        x["country"] = x.neighbor.map(labels.country)
        x["label"] = x.qid.map(labels["first"])
        x["within"] = x.country.eq(x.qid.map(labels.country)).astype(int)
        size = labels.groupby("country").size()
        counts = labels.groupby(["country", "first"]).size()
        x["den"] = x.country.map(size) - x.within
        x["num"] = (
            counts.reindex(
                pd.MultiIndex.from_frame(x[["country", "label"]]), fill_value=0
            ).to_numpy()
            - x.within
        )
        x = x[x.den.gt(0)]
        if not x.num.between(0, x.den).all():
            raise ValueError("Invalid retrieval control")
        x["expected"] = x.num / x.den
        report[attr] = {}
        for k in (1, 3, 10):
            v = x[x["rank"].le(k)]
            if v.empty:
                continue
            t = v.groupby("qid")[["same", "expected"]].mean().astype(float)
            report[attr][k] = dict(
                sources=len(t),
                pairs=len(v),
                eligible=len(labels),
                match=float(t.same.mean()),
                country_matched=float(t.expected.mean()),
            )
    write(ASSETS / "retrieval_audit.json", report)
    return report
