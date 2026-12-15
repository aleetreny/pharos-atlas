"""Reconcile claims, direct category pages, licensed thumbnail pool and model outputs."""

from collections import defaultdict
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
import pandas as pd

from .commons import names, pairs
from .sources import RAW, OUT, sha, write
from .triage import inventory, pool, license_ok


def paginated(pages):
    cursor = ""
    seen = set()
    while cursor is not None:
        if cursor not in pages or cursor in seen:
            raise ValueError("Gap or loop in Commons continuation")
        seen.add(cursor)
        cursor = pages[cursor]
    if set(pages) != seen:
        raise ValueError("Unreachable category response")


def check_sources(table):
    wanted = {(q, t) for t, links in names().items() for q, _ in links}
    direct = table[table.origin.eq("P18")]
    if set(zip(direct.qid, direct.requested_title)) != wanted:
        raise ValueError("Incomplete P18 set")
    claims = defaultdict(set)
    for q, c in pairs(373):
        claims["Category:" + c].add(q)
    pages = defaultdict(dict)
    links = set()
    for meta in sorted((RAW / "commons/categories").glob("*.meta.json")):
        m = json.loads(meta.read_bytes())
        p = meta.with_name(meta.name.removesuffix(".meta.json"))
        if sha(p) != m["sha256"]:
            raise ValueError(p)
        args = parse_qs(urlsplit(m["url"]).query)
        c = args["cmtitle"][0]
        cursor = args.get("cmcontinue", [""])[0]
        if c not in claims or cursor in pages[c] or args["cmtype"] != ["file"]:
            raise ValueError("Unknown or repeated category page")
        page = json.loads(p.read_bytes())
        pages[c][cursor] = (
            page["continue"]["cmcontinue"] if "continue" in page else None
        )
        for row in page["query"]["categorymembers"]:
            links.update((q, row["title"]) for q in claims[c])
    if set(claims) != set(pages):
        raise ValueError("Missing category")
    for seq in pages.values():
        paginated(seq)
    cat = table[table.origin.eq("P373")]
    if links != set(zip(cat.qid, cat.requested_title)):
        raise ValueError("Unresolved file metadata")
    return dict(
        categories=len(pages),
        category_pages=sum(map(len, pages.values())),
        category_claims=sum(map(len, claims.values())),
        category_qids=len(set().union(*claims.values())),
    )


def check_gallery(review, hashes, selected):
    kept = review.loc[review.decision.eq("no_obvious_defect"), "sha1"]
    if (
        not review.sha1.is_unique
        or not review.sha1.map(hashes).eq(review.thumb_sha256).all()
        or not selected.sha1.is_unique
        or set(kept) != set(selected.sha1)
        or not selected.gallery_decision.eq("no_obvious_defect").all()
        or not selected.image_rank.eq(
            selected.groupby("station_id").cumcount() + 1
        ).all()
    ):
        raise ValueError("Changed thumbnails or inconsistent editorial shortlist")
    return review.decision.value_counts().to_dict()


def dated_alternatives(
    trial,
    hashes,
    eligible,
    alignment,
    selected,
    *,
    sampling="one additional direct P373 file at each uncovered dated mapped station in 0.5.1",
):
    """Score the frozen visual vetoes before using them to curate the shortlist."""
    keys = ["sha1", "qid", "station_id"]
    cohort = trial.merge(
        eligible.loc[eligible.origin.eq("P373"), ["sha1", "qid", "rank"]],
        on=["sha1", "qid", "rank"],
        validate="1:1",
    ).merge(
        alignment[keys + ["before_gallery", "development", "reviewed", "chromatic"]],
        on=keys,
        validate="1:1",
    )
    if (
        len(cohort) != len(trial)
        or not cohort.station_id.is_unique
        or not cohort.sha1.map(hashes).eq(cohort.thumb_sha256).all()
        or cohort.development.any()
        or cohort.reviewed.any()
        or not cohort.decision.isin(
            [
                "no_obvious_defect",
                "reject_scale",
                "reject_crop",
                "reject_quality",
                "reject_subject",
                "reject_light",
            ]
        ).all()
    ):
        raise ValueError("Unverified recovery trial")
    ok = cohort.decision.eq("no_obvious_defect")
    model = cohort.before_gallery
    # Several rounds can cover the same station. Judge each submission by its own file.
    actual = selected[selected.sha1.isin(cohort.sha1)]
    expected = cohort[model & ok]
    if (
        set(zip(actual.station_id, actual.sha1))
        != set(zip(expected.station_id, expected.sha1))
        or not expected.chromatic.all()
    ):
        raise ValueError("Unreviewed substitution for a dated station")
    return dict(
        n=len(cohort),
        preselected=int(model.sum()),
        accepted=len(expected),
        rejected_by_review=int((model & ~ok).sum()),
        rejected_by_model_only=int((~model & ok).sum()),
        rejected_by_both=int((~model & ~ok).sum()),
        vote_counts=cohort.decision.value_counts().to_dict(),
        human_review=False,
        sampling=sampling,
    )


def recovery_test(frame, aligned, train, hashes):
    """Measure the P373 decision before the visual veto, once per unserved site."""
    from .classify import measures

    keys = ["station_id", "sha1"]
    trial = frame.merge(
        aligned[keys + ["before_gallery", "category_only", "reviewed"]],
        on=keys,
        how="left",
        validate="1:1",
    )
    if (
        not trial.station_id.is_unique
        or not trial.sha1.is_unique
        or trial.before_gallery.isna().any()
        or not trial.category_only.all()
        or trial.reviewed.any()
        or trial.sha1.isin(train.sha1).any()
        or not train.sha1.map(hashes).notna().all()
        or not trial.sha1.map(hashes).eq(trial.thumb_sha256).all()
    ):
        raise ValueError("Unverified station trial")
    prior_site = trial.station_id.isin(train.station_id)
    prior_bytes = trial.thumb_sha256.isin(train.sha1.map(hashes))
    fresh = trial[~(prior_site | prior_bytes)]

    def evaluate(g):
        if g.empty:
            return None
        ok = g.decision.eq("no_obvious_defect")
        result = measures(ok, g.before_gallery)
        result["tn"] = int((~ok & ~g.before_gallery).sum())
        result["countries"] = int(g.country.nunique())
        return result

    return dict(
        reference="independent AI photo review, no human labels or identity confirmation",
        decision="before_gallery, category threshold 0.90 and fixed vetoes",
        all=evaluate(trial),
        training_station_overlap=int(prior_site.sum()),
        training_byte_overlap=int(prior_bytes.sum()),
        unseen=evaluate(fresh),
        unseen_by_stratum={name: evaluate(g) for name, g in fresh.groupby("stratum")},
    )


def build():
    a = OUT / "hybrid"
    t = inventory()
    info = check_sources(t)
    eligible = pool()
    choices = pd.read_parquet(a / "hero_candidates.parquet")
    alignment = pd.read_parquet(a / "triage.parquet")
    selected = pd.read_parquet(a / "shortlist.parquet")
    hashes = {}
    for p in sorted((RAW / "commons/thumbs").glob("*.img")):
        digest = sha(p)
        if digest != json.loads(p.with_suffix(".img.meta.json").read_bytes())["sha256"]:
            raise ValueError(p)
        hashes[p.stem] = digest
    enc = set()
    for p in sorted((OUT / "vision").glob("enc-*.json")):
        result = json.loads(p.read_bytes())
        if result["errors"] or enc.intersection(result["items"]):
            raise ValueError(p)
        enc.update(result["items"])
    if enc != hashes.keys() or not set(alignment.sha1) <= enc:
        raise ValueError("Pending or unknown thumbnails")
    ambiguity = set(t.groupby("sha1").qid.nunique().loc[lambda x: x > 1].index)
    if (
        not license_ok(selected).all()
        or not selected.sha1.isin(eligible.sha1).all()
        or t[t.sha1.isin(selected.sha1)]
        .groupby("sha1")[["Artist", "LicenseShortName", "LicenseUrl"]]
        .nunique(dropna=False)
        .gt(1)
        .any()
        .any()
        or selected.sha1.isin(ambiguity).any()
        or not set(selected.sha1) <= enc
        or not choices.station_id.is_unique
        or not selected.groupby("station_id").size().between(1, 3).all()
        or set(choices.sha1) != set(selected.loc[selected.image_rank.eq(1), "sha1"])
    ):
        raise ValueError("Unsafe shortlist")
    available = eligible[eligible.sha1.isin(enc)]
    gallery_path = Path("research/validation/gallery.csv")
    info["gallery_decisions"] = check_gallery(
        pd.read_csv(gallery_path), hashes, selected
    )
    trial_path = gallery_path.with_name("dated_alternatives.csv")
    info["dated_alternatives"] = dated_alternatives(
        pd.read_csv(trial_path), hashes, eligible, alignment, selected
    )
    from .recovery import DATE_FRAME, ROUNDS, paths as round_paths, valid_stratum

    earlier = set(pd.read_csv(trial_path).sha1)
    files = []
    trials = []
    for name, (size, sampling) in ROUNDS.items():
        target_file, vote_file = round_paths(name)
        targets = pd.read_csv(target_file, keep_default_na=False, na_values=[""])
        votes = pd.read_csv(vote_file)
        if (
            len(targets) != size
            or not targets.sha1.equals(votes.sha1)
            or targets.sha1.isin(earlier).any()
            or not valid_stratum(name, targets)
        ):
            raise ValueError("Changed recovery frame")
        earlier.update(targets.sha1)
        files.extend((target_file, vote_file))
        trial = targets.merge(votes, on="sha1", validate="one_to_one")
        if name in {"recovery_056", "recovery_057"}:
            trials.append(trial.assign(stratum=name))
        info[name] = dated_alternatives(
            trial, hashes, eligible, alignment, selected, sampling=sampling
        )
        info[name]["subgroups"] = {
            key: dict(
                n=int(trial[key].sum()),
                selected=int((trial[key] & trial.sha1.isin(selected.sha1)).sum()),
            )
            for key in ("dated_first_light", "tower", "listed", "playable")
            if key in trial
        }
    groups = Path("research/validation/train_groups.csv")
    info["station_recovery_test"] = recovery_test(
        pd.concat(trials, ignore_index=True), alignment, pd.read_csv(groups), hashes
    )
    paths = [
        groups,
        *files,
        DATE_FRAME,
        Path("pipeline/recovery.py"),
        trial_path,
        gallery_path,
        OUT / "commons.parquet",
        OUT / "commons_p373.parquet",
        a / "triage.parquet",
        Path("pipeline/media_coverage.py"),
        Path("pipeline/triage.py"),
        Path("pipeline/encyclopedia.py"),
    ]
    info.update(
        by_origin={
            k: dict(
                links=len(g),
                titles=g.requested_title.nunique(),
                qids=g.qid.nunique(),
                files=g.sha1.nunique(),
                missing=int(g.sha1.isna().sum()),
            )
            for k, g in t.groupby("origin")
        },
        unique_titles=t.requested_title.nunique(),
        distinct_files=t.sha1.nunique(),
        multi_qid_files=len(ambiguity),
        eligible_files=len(eligible),
        eligible_qids=eligible.qid.nunique(),
        eligible_encoded=len(available),
        covered_qids=available.qid.nunique(),
        pending_files=len(eligible) - len(available),
        excluded_after_encoding=len(enc) - len(available),
        excluded_ambiguous_encoded=len(ambiguity & enc),
        eligible_by_origin=eligible.origin.value_counts().to_dict(),
        encoded_by_origin=available.origin.value_counts().to_dict(),
        target_station_count=int(choices.station_id.nunique()),
        first_choice_missing=int(
            (~eligible.sha1.isin(enc) & eligible["rank"].eq(0)).sum()
        ),
        encoded=len(enc),
        aligned=len(alignment),
        shortlist=len(selected),
        heroes=len(choices),
        by_hero_origin=choices.origin.value_counts().to_dict(),
        image_credits_checked="metadata_only",
        category_scope="direct_files_only",
        human_review=False,
        input_hashes={str(p): sha(p) for p in paths},
        thumbs_digest=hashlib.sha256(
            json.dumps(hashes, sort_keys=True).encode()
        ).hexdigest(),
        assets={
            name: sha(a / name)
            for name in (
                "hero_candidates.parquet",
                "knn.parquet",
                "dinov2.npy",
                "shortlist.parquet",
                "details.parquet",
                "retrieval_audit.json",
                "calibration.json",
                "detail_coverage.json",
            )
        },
    )
    write(a / "media_coverage.json", info)
    print({k: v for k, v in info.items() if k not in {"assets", "input_hashes"}})


if __name__ == "__main__":
    build()
