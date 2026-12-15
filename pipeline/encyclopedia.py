"""Model outputs, auditable lexical constraints and a separate Commons retrieval index."""

import json, re
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from .attributes import CORE
from .paired import ROOT, THUMB, multichromatic
from .sources import OUT, write


REVIEW = Path("research/validation")
ASSETS = OUT / "hybrid"


def read(prefix):
    items = {}
    signatures = []
    for path in sorted(ROOT.glob(prefix + "-*.json")):
        data = json.loads(path.read_bytes())
        if set(items) & data["items"].keys():
            raise ValueError("Overlapping jobs")
        items.update(data["items"])
        signatures.append(data.get("models", data.get("model")))
    if len({str(s) for s in signatures}) != 1:
        raise ValueError("Missing or mixed checkpoints")
    return items


def lexical(text):
    # Never infer a property from an associated building or a navigation board.
    text = text.lower().replace("grey", "gray").replace("octoganal", "octagonal")
    s = re.split(r";|\n|\b(?:day(?:mark|board)|topmark)\b", text)[0]
    primary = re.split(r"\b(?:attached|with|on (?:a )?(?:building|dwelling))\b", s)[0]
    primary = re.sub(
        r"(?:\b\w+[ -])?(?:lantern|cupola|gallery|top|base|roof|daymark)s?\b.*",
        "",
        primary,
    )
    primary = (
        primary.split(",")[0]
        if re.search(r"tower|house|hut|structure", primary.split(",")[0])
        else primary
    )
    labels = CORE["base"][1:]
    names = re.findall(r"\b(?:" + "|".join(labels) + r")\b", primary)
    color = names[0] if len(set(names)) == 1 else "unknown"
    patterns = [
        r"\b(?:bands?|horizontal(?:ly)?|bands?|lower half)\b",
        r"vertical(?:ly)?",
        r"spiral|diagonal",
        r"checker|chequer",
        r"diamond",
        r"stripe|striped",
    ]
    forms = [
        r"\b(?:round|cylind\w*)\b",
        r"con(?:ic(?:al)?|e)\b",
        r"square|rectangular|four.sided",
        r"polygon|octagon|hexagon|triang|\b(?:six|eight).sided",
        r"skelet|framework|lattice|open.work",
        r"pyramid",
        r"\b(?:house|hut|building|dwelling)\b",
    ]

    def choose(field, tests, string, order):
        valid = [CORE[field][i] for i in order if re.search(tests[i - 1], string)]
        return valid[0] if valid else "unknown"

    shape_body = re.split(r"\b(?:tower|structure|mast|pole|column|post)\b", primary)[0]
    if "daymark" in text and re.search(r"\bdaymark", text.split(",")[0]):
        return dict.fromkeys(CORE, "unknown")
    if "lantern" in s and not re.search(
        r"tower|structure|column|building|mast|hut|house|beacon|pier|post|pole|pedestal",
        s,
    ):
        return dict.fromkeys(CORE, "unknown")
    return dict(
        base=color,
        pattern=choose("pattern", patterns, s, (4, 3, 2, 5, 1, 6)),
        shape=choose("shape", forms, shape_body, (5, 6, 2, 4, 3, 1, 7)),
    )


def evaluate(gold, pred, fields):
    res = {}
    for var in fields:
        y = gold[var].fillna("unknown")
        p = pred[var].fillna("unknown")
        if not y.index.equals(p.index):
            raise ValueError("Misaligned evaluation")
        yes = y.ne("unknown")
        called = p.ne("unknown")
        tp = int((yes & y.eq(p)).sum())
        res[var] = dict(
            n=len(y),
            evidence=int(yes.sum()),
            called=int(called.sum()),
            tp=tp,
            precision=tp / max(1, int(called.sum())),
            recall=tp / max(1, int(yes.sum())),
            f1=2 * tp / max(1, int(yes.sum() + called.sum())),
            accuracy=float(y.eq(p).mean()),
        )
    return res


def structures():
    texts = json.loads((OUT / "structures.json").read_bytes())
    raw = read("text-v2")
    if set(texts) != set(raw):
        raise ValueError("Incomplete text coverage")
    vetted = {k: lexical(texts[k]) for k in raw}
    keys = pd.read_parquet(OUT / "structure_keys.parquet")
    d = keys.merge(
        pd.DataFrame.from_dict(vetted, orient="index"),
        left_on="key",
        right_index=True,
        validate="m:1",
    )
    d = d.merge(
        pd.DataFrame.from_dict(raw, orient="index").add_prefix("llm_"),
        left_on="key",
        right_index=True,
        validate="m:1",
    )
    # Only Marlin's explicit terminal semicolon height is in feet.
    ft = pd.to_numeric(
        d.key.map(texts).str.extract(r";\s*([0-9]+)\.?\s*(?:\n|$)", expand=False),
        errors="coerce",
    )
    d["tower_m"] = np.round(
        ft.where(d.record_id.str.startswith("nga:") & ft.between(1, 650)) * 0.3048, 3
    )
    # The LLM is accepted only with explicit lexical corroboration. Keep both readings.
    for var in CORE:
        ok = d[var].eq(d["llm_" + var])
        d[var + "_basis"] = np.select(
            [ok & d[var].ne("unknown"), d[var].eq("unknown")],
            ["corroborated", "abstain"],
            default="lexical_only",
        )
        d[var] = d["llm_" + var].where(ok, d[var])
    d["llm_agrees"] = np.logical_and.reduce(
        [d[var].eq(d["llm_" + var]) for var in CORE]
    )
    d.to_parquet(ASSETS / "structures.parquet", index=False, compression="zstd")
    review = pd.read_csv(REVIEW / "text_review.csv").set_index("record_id")
    pred = d.set_index("record_id").loc[review.index]
    results = {
        "records": len(d),
        "distinct": len(raw),
        "raw_llm": evaluate(
            review,
            pred.rename(columns={k: "policy_" + k for k in CORE}).rename(
                columns={"llm_" + k: k for k in CORE}
            ),
            CORE,
        ),
        "guarded": evaluate(review, pred, CORE),
    }
    hold = pd.read_csv(REVIEW / "text_holdout.csv").set_index("record_id")
    test = d.set_index("record_id").loc[hold.index]
    if not test.key.equals(hold.key) or set(test.key) & set(pred.key):
        raise ValueError("Holdout leakage")
    results["holdout"] = {
        "raw_llm": evaluate(
            hold, test[["llm_" + k for k in CORE]].rename(columns=lambda k: k[4:]), CORE
        ),
        "guarded": evaluate(hold, test, CORE),
    }
    known = d[list(CORE)].ne("unknown").any(axis=1)
    results["agreements_including_abstentions"] = int(d.llm_agrees.sum())
    results["mutual_abstentions"] = int((d.llm_agrees & ~known).sum())
    results["corroborated_rows"] = int((d.llm_agrees & known).sum())
    vl = read("paired")
    sample = pd.read_csv(REVIEW / "paired.csv").set_index("sha1")
    if set(vl) != set(sample.index):
        raise ValueError("Incomplete VLM")
    photo = pd.DataFrame.from_dict(vl, orient="index").reindex(sample.index)
    if photo.loc[~sample.chromatic, "base"].notna().any():
        raise ValueError("Color inferred despite veto")
    reviewed = review.reset_index().set_index("sha1").reindex(sample.index)
    results["photo_vs_text"] = evaluate(reviewed, photo, CORE)
    available = pd.Series(
        [multichromatic((THUMB / (k + ".img")).read_bytes()) for k in sample.index],
        index=sample.index,
    )
    results["modified_vetoes"] = int((~available).sum())
    if (REVIEW / "photo_review.csv").exists():
        check = pd.read_csv(REVIEW / "photo_review.csv").set_index("sha1")
        if len(check) == 500 and set(check.index) == set(sample.index):
            check = check.reindex(sample.index)
            mono = check.visibly_monochrome.eq(1)
            results["review_mono"] = int(mono.sum())
            results["unvetoed_mono"] = int(photo.loc[mono, "base"].count())
            results["remaining_mono"] = int((mono & available).sum())
            results["vlm_original"] = evaluate(check, photo, CORE)
            photo.loc[~available | mono, "base"] = None
            results["vlm_vs_photo"] = evaluate(check, photo, CORE)
    photo.loc[~available, "base"] = None
    results["colour_vetoes"] = int((~sample.chromatic).sum())
    photo.index.name = "sha1"
    photo.reset_index().to_parquet(ASSETS / "validation_photos.parquet", index=False)
    write(ASSETS / "comparison.json", results)
    return d


def screen_gallery(ranked, review):
    """Freeze the top three before applying editorial vetoes. Never backfill unseen files."""
    ordered = ranked.loc[ranked.candidate].sort_values(
        ["category_only", "joint_score", "sha1"], ascending=[True, False, True]
    )
    pool = ordered.groupby("station_id").head(3)
    codes = {
        "no_obvious_defect",
        "reject_crop",
        "reject_scale",
        "reject_light",
        "reject_subject",
        "reject_quality",
    }
    if (
        not review.sha1.is_unique
        or not pool.sha1.is_unique
        or set(pool.sha1) != set(review.sha1)
        or not review.decision.isin(codes).all()
    ):
        raise ValueError("Gallery review does not cover the frozen shortlist")
    ranked["gallery_decision"] = ranked.sha1.map(
        review.set_index("sha1").decision
    ).fillna("not_screened")
    ranked["before_gallery"] = ranked.candidate
    ranked["candidate"] &= ranked.gallery_decision.eq("no_obvious_defect")
    picks = ranked.loc[pool.index].loc[lambda x: x.candidate].copy()
    picks["image_rank"] = 1 + picks.groupby("station_id").cumcount()
    return picks


def index(extend=None):
    raw = read("enc")
    fields = list(raw)
    logits = np.asarray([raw[x]["logits"] for x in fields])
    z = np.asarray([raw[x]["embedding"] for x in fields], dtype=np.float32)
    if z.shape != (len(fields), 1024) or not np.allclose(
        np.linalg.norm(z, axis=1), 1, atol=1e-5
    ):
        raise ValueError("Invalid embeddings")
    train = pd.read_csv(REVIEW / "triage_development.csv")
    dev = [fields.index(x) for x in train.commons_sha1]
    scale = StandardScaler().fit(logits[dev])
    clf = LogisticRegression(C=0.3, random_state=31, max_iter=500).fit(
        scale.transform(logits[dev]), train.exterior_candidate
    )
    p = clf.predict_proba(scale.transform(logits))[:, 1]
    model = {
        "labels": json.loads(next(ROOT.glob("enc-*.json")).read_text())["labels"],
        "mean": scale.mean_.tolist(),
        "std": scale.scale_.tolist(),
        "coefficients": clf.coef_.tolist(),
        "intercept": clf.intercept_.tolist(),
        "fit_rows": len(dev),
    }
    rows = pd.DataFrame(
        dict(
            sha1=fields,
            row_id=np.arange(len(z)),
            p_exterior=p,
            top=logits.argmax(1),
            scores=list(logits),
        )
    )
    from .triage import inventory, license_ok

    mappings = pd.read_parquet(OUT / "global/membership.parquet")
    mappings["qid"] = mappings.entity_id.str.removeprefix("wd:")
    commons = inventory()
    # A category alone cannot disambiguate a file associated with multiple objects.
    c = (
        commons[commons.sha1.isin(fields)]
        .sort_values(["origin", "requested_title"])
        .drop_duplicates(["sha1", "qid"])
    )
    c = c[c.groupby("sha1").qid.transform("size").eq(1)].merge(
        mappings[["qid", "station_id"]], on="qid", validate="m:1"
    )
    ranked = rows.merge(c, on="sha1", validate="1:1")
    ranked["category_only"] = ranked.origin.eq("P373")
    ranked["chromatic"] = [
        multichromatic((THUMB / (k + ".img")).read_bytes()) for k in ranked.sha1
    ]
    ranked["development"] = ranked.sha1.isin(train.commons_sha1)
    ranked["license_complete"] = license_ok(ranked)
    from .triage_audit import scores

    joint, parameters = scores(raw)
    parameters.update(
        threshold=0.80,
        category_threshold=0.90,
        training_scores="grouped OOF",
        test_file="fine_audit.json",
    )
    write(ASSETS / "joint_calibration.json", parameters)
    joint.rename("joint_score").rename_axis("sha1").reset_index().to_parquet(
        ASSETS / "joint_score.parquet", index=False
    )
    ranked["joint_score"] = ranked.sha1.map(joint)
    if ranked.joint_score.isna().any():
        raise ValueError("Unscored photo")
    ranked["candidate"] = (
        ranked.joint_score.ge(np.where(ranked.category_only, 0.9, 0.80))
        & ranked.chromatic
        & ranked.license_complete
        & ~ranked.top.isin([2, 3, 4, 5, 6, 7, 9])
    )
    if (REVIEW / "photo_review.csv").exists():
        check = pd.read_csv(REVIEW / "photo_review.csv")
        if len(check) == 500 and check.sha1.is_unique:
            pair = check.merge(ranked[~ranked.development], on="sha1")
            model["test_rows"] = len(pair)
            if len(pair):
                from .classify import measures

                model["triage_test"] = measures(
                    pair.exterior_candidate, pair.p_exterior.ge(0.75)
                )
    review = pd.concat(
        [
            train.rename(columns={"commons_sha1": "sha1"}),
            pd.read_csv(REVIEW / "photo_review.csv"),
            pd.read_csv(REVIEW / "fine_review.csv"),
        ]
    )
    if review.sha1.nunique() != 900:
        raise ValueError("Review overlap")
    ranked["reviewed"] = ranked.sha1.isin(review.sha1)
    veto = review.loc[
        review.exterior_candidate.eq(0) | review.visibly_monochrome.eq(1), "sha1"
    ]
    ranked.loc[ranked.sha1.isin(veto), "candidate"] = False
    if extend:
        from .recovery import extend_gallery

        extend_gallery(ranked, extend)
    picks = screen_gallery(ranked, pd.read_csv(REVIEW / "gallery.csv"))
    ranked.to_parquet(ASSETS / "triage.parquet", index=False)
    picks.drop(columns=["scores", "row_id"]).to_parquet(
        ASSETS / "shortlist.parquet", index=False
    )
    hero = picks[picks.image_rank.eq(1)].reset_index(drop=True)
    model["category_only_primary"] = int(hero.category_only.sum())
    model["shortlist"] = int(picks.image_rank.le(3).sum())
    vectors = z[hero.row_id]
    hero["embedding_row"] = hero.index
    np.save(ASSETS / "dinov2.npy", vectors, allow_pickle=False)
    hero.drop(columns=["scores", "row_id"]).to_parquet(
        ASSETS / "hero_candidates.parquet", index=False
    )
    knn = []
    for off in range(0, len(hero), 256):
        scores = vectors[off : off + 256] @ vectors.T
        for i, s in enumerate(scores, off):
            s[i] = -np.inf
            for rank, j in enumerate(
                np.argsort(-s, kind="stable")[: min(10, len(hero) - 1)], 1
            ):
                knn.append(
                    (hero.qid[i], hero.qid[j], rank, float(np.clip(s[j], -1, 1)))
                )
    pd.DataFrame(knn, columns=["qid", "neighbor", "rank", "cosine"]).to_parquet(
        ASSETS / "knn.parquet", index=False
    )
    model.update(
        encoded=len(fields),
        linked=len(ranked),
        hero_candidates=len(hero),
        links=len(knn),
    )
    write(ASSETS / "calibration.json", model)
    print(model["encoded"], model["hero_candidates"], model["links"])


if __name__ == "__main__":
    import sys

    ASSETS.mkdir(exist_ok=True)
    if "index" in sys.argv:
        index(
            extend=sys.argv[sys.argv.index("--extend-gallery") + 1]
            if "--extend-gallery" in sys.argv
            else None
        )
    if "structures" in sys.argv:
        structures()
    if "details" in sys.argv:
        from .attributes import DETAIL

        detail = read("detail")
        pairs = read("paired")
        if detail.keys() & pairs.keys():
            raise ValueError("Repeated VLM images")
        hero = pd.read_parquet(ASSETS / "hero_candidates.parquet")
        x = pd.DataFrame.from_dict(detail | pairs, orient="index").reindex(hero.sha1)
        out = hero[["qid", "sha1"]].copy()
        for k, vocab in DETAIL.items():
            if not x[k].dropna().isin(vocab).all():
                raise ValueError(k)
            out[k] = x[k].values
        out["scored"] = x.material.notna().values
        out.to_parquet(ASSETS / "detail_hypotheses.parquet", index=False)
        fine = pd.read_csv(REVIEW / "fine_review.csv").set_index("sha1")
        out["reviewed_fine"] = out.sha1.isin(fine.index)
        for k in DETAIL:
            out[k] = out[k].where(out[k].eq(out.sha1.map(fine[k])), "unknown")
        out["basis"] = "agreement_only_visible_features"
        out["has_adjudication"] = out[list(DETAIL)].ne("unknown").any(axis=1)
        out["basis"] = out.basis.where(out.has_adjudication, "withheld")
        write(
            ASSETS / "detail_coverage.json",
            dict(
                heroes=len(out),
                inferred=int(out.scored.sum()),
                reviewed=int(out.reviewed_fine.sum()),
                admitted=int(out.has_adjudication.sum()),
                by_attribute=out[list(DETAIL)].ne("unknown").sum().to_dict(),
                independent_test_of_final_adjudication=False,
            ),
        )
        out.to_parquet(ASSETS / "details.parquet", index=False)
        from .triage_audit import retrieval, evaluate_fine

        evaluate_fine()
        retrieval()
        print(out.scored.value_counts())
