"""Evaluate the locked sample without admitting any new product labels."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .attributes import CORE, DETAIL
from .blind_pairs import (
    DEST,
    REVIEW,
    FREEZE,
    lock,
    read_stage,
    readings,
    verify_packets,
)
from .sources import OUT, sha, write
from .visual_regions import compare

VISUAL = CORE | DETAIL
SEED = 20261215


def measures(truth, pred):
    if not truth.index.equals(pred.index) or truth.isna().any() or pred.isna().any():
        raise ValueError("Mismatched roles or missing output")
    observed = truth.ne("unknown")
    calls = pred.ne("unknown")
    evidence = int(observed.sum())
    total = int(calls.sum())
    hits = int((observed & pred.eq(truth)).sum())
    return dict(
        n=len(truth),
        evidence=evidence,
        called=total,
        tp=hits,
        precision=hits / total if total else None,
        recall=hits / evidence if evidence else None,
        f1=2 * hits / (evidence + total) if evidence + total else None,
        unsubstantiated=int((calls & ~observed).sum()),
    )


def gated(visual, margins, floor):
    if not visual.index.equals(margins.index) or not visual.columns.equals(
        margins.columns
    ):
        raise ValueError("Unaligned logits")
    return visual.where(margins.ge(floor), "unknown")


def predictions(d):
    model = {}
    for stage in ("pilot", "body", "colour"):
        model[stage] = read_stage(stage, d)

    def concat(key):
        body = pd.DataFrame.from_dict(
            model["pilot"][key] | model["body"][key], orient="index"
        )
        colour = pd.DataFrame.from_dict(model["colour"][key], orient="index")
        if len(body) != 500 or not set(colour.index) <= set(body.index):
            raise ValueError("Sample mismatch")
        return (
            body.join(colour, validate="1:1")
            .loc[d.sha1, list(VISUAL)]
            .reset_index(drop=True)
        )

    visual = concat("items").fillna("unknown")
    margins = concat("margins")
    colour = margins.base.notna()
    if (~colour & visual.base.ne("unknown")).any() or margins.drop(
        columns="base"
    ).isna().any().any():
        raise ValueError("Incomplete pass or veto violation")
    return visual, margins, colour


def inputs(d, folder):
    evidence = {}
    for role in ("text", "photo", "tint"):
        src = REVIEW if role == "tint" else folder
        v = readings(role, folder=src)
        evidence[role] = v.loc[d[role + "_id"]].reset_index(drop=True)
    text = evidence["text"]
    photo = evidence["photo"]
    tint = evidence["tint"].colour_evident.eq("1")
    q = (
        pd.read_parquet(OUT / "release/hybrid/structures.parquet")
        .set_index("record_id")
        .loc[d.record_id]
        .reset_index(drop=True)
    )
    if not q.key.equals(d.key):
        raise ValueError("Record and text key diverge")
    raw = q[["llm_" + k for k in CORE]].rename(columns=lambda s: s.removeprefix("llm_"))
    tri = (
        pd.read_parquet(OUT / "hybrid/triage.parquet")
        .set_index("sha1")
        .loc[d.sha1]
        .reset_index(drop=True)
    )
    if (
        tri.reviewed.any()
        or tri.development.any()
        or not tri.station_id.equals(d.station_id)
        or not tri.origin.eq("P18").all()
        or not tri.license_complete.all()
    ):
        raise ValueError("Selection overlaps fitting or invalid media")
    visual, margins, colour = predictions(d)
    if not colour.equals(tint & tri.chromatic):
        raise ValueError("Colour screen mismatch")
    return text, photo, tint, raw, q[list(CORE)], tri, visual, margins, colour


def proximity(d):
    """Post-selection sensitivity. Keep the locked sample unchanged."""
    from sklearn.neighbors import BallTree

    prior = pd.concat(
        [pd.read_csv(REVIEW / name) for name in ["train_groups.csv", "fine_groups.csv"]]
    )
    inventory = pd.read_parquet(
        OUT / "release/global/stations.parquet",
        columns=["station_id", "count_id", "lat", "lon", "has_coordinates"],
    ).set_index("station_id")
    old = inventory.loc[inventory.index.isin(prior.station_id)]
    picked = inventory.loc[d.station_id]
    if set(old.count_id) & set(picked.count_id):
        raise ValueError("Same counting group across samples")
    coords = old.loc[old.has_coordinates, ["lat", "lon"]]
    t = BallTree(np.radians(coords), metric="haversine")
    dist, _ = t.query(np.radians(picked[["lat", "lon"]]))
    metres = pd.Series(dist[:, 0] * 6371008.8, index=d.index)
    return metres, dict(
        prior_mapped=len(old),
        prior_with_position=len(coords),
        nearest_m=float(metres.min()),
        inside_1km=int(metres.le(1000).sum()),
    )


def evaluate(d, folder):
    text, photo, tint, raw, policy, tri, visual, margins, colour = inputs(d, folder)
    mono = photo.visibly_monochrome.eq("1")
    yes = photo.exterior_candidate.eq("1")
    distances, spatial = proximity(d)
    populations = {
        "all": d.index,
        "nga": d.index[d.stratum.str.startswith("nga")],
        "uscg": d.index[d.stratum.str.startswith("uscg")],
        "exterior": d.index[yes],
        "exploratory_over_1km": d.index[distances.gt(1000)],
    }
    if len(populations["nga"]) + len(populations["uscg"]) != len(d):
        raise ValueError("Unknown source")
    report = dict(
        n=len(d),
        countries=d.country.nunique(),
        reader="ai_only" if folder == REVIEW else "external_unverified",
        proximity=spatial,
        used_for_training=False,
        public_attributes_added=0,
        colour=dict(
            evident=int(tint.sum()),
            chromatic=int(tri.chromatic.sum()),
            passes=int(colour.sum()),
            mono=int(mono.sum()),
            mono_and_evident=int((mono & tint).sum()),
            mono_passes=int((mono & colour).sum()),
            mono_called=int((mono & visual.base.ne("unknown")).sum()),
            called_without_pass=int((~colour & visual.base.ne("unknown")).sum()),
        ),
        groups={},
    )
    rows = []
    for group, idx in populations.items():

        def metrics(truth, method, fields):
            return {k: measures(truth.loc[idx, k], method.loc[idx, k]) for k in fields}

        if not len(idx):
            continue
        by_model = dict(
            n=len(idx),
            countries=d.loc[idx, "country"].nunique(),
            llm_text=metrics(text, raw, CORE),
            policy_text=metrics(text, policy, CORE),
            vlm_text=metrics(text, visual, CORE),
            vlm_photo=metrics(photo, visual, VISUAL),
        )
        for threshold in (2, 4):
            by_model[f"vlm_margin_{threshold}"] = metrics(
                photo, gated(visual, margins, threshold), DETAIL
            )
        by_model["triage"] = measures(
            yes.loc[idx].map({True: "yes", False: "unknown"}),
            tri.before_gallery.loc[idx].map({True: "yes", False: "unknown"}),
        )
        report["groups"][group] = by_model
        for name, left, right in (
            ("llm_vs_vlm", raw, visual),
            ("policy_vs_llm", policy, raw),
        ):
            rows.extend(
                compare(
                    name,
                    group,
                    left.loc[idx],
                    right.loc[idx],
                    text.loc[idx],
                    d.loc[idx, "country"],
                    SEED,
                )
            )
    return report, pd.DataFrame(rows)


def score(folder=REVIEW):
    # Additional readers can be evaluated in a private directory without replacing the frozen AI control.
    dest = DEST if folder == REVIEW else folder / "results"
    if folder != REVIEW and not folder.resolve().is_relative_to(
        (DEST / "readers").resolve()
    ):
        raise ValueError(
            "Additional reader packets must remain under the local readers directory"
        )
    d = lock()
    verify_packets(d)
    report, rows = evaluate(d, folder)
    dest.mkdir(exist_ok=True, parents=True)
    contrasts = dest / "contrasts.csv"
    rows.to_csv(contrasts, index=False, float_format="%.10g")
    files = [
        FREEZE,
        REVIEW / "blind_protocol.md",
        REVIEW / "blind_tint.csv",
        folder / "blind_text.csv",
        folder / "blind_photo.csv",
        DEST / "tasks.json",
        OUT / "vision/paired-02.json",
        OUT / "release/hybrid/structures.parquet",
        OUT / "release/global/stations.parquet",
        REVIEW / "train_groups.csv",
        REVIEW / "fine_groups.csv",
        OUT / "hybrid/triage.parquet",
        *(DEST / (k + ".json") for k in ("pilot", "body", "colour")),
        *(
            Path("pipeline") / (k + ".py")
            for k in (
                "blind_score",
                "blind_pairs",
                "attributes",
                "visual_regions",
                "paired",
            )
        ),
    ]
    report["input_sha256"] = {str(k): sha(k) for k in files}
    report["contrasts_sha256"] = sha(contrasts)
    write(dest / "evaluation.json", report)
    print(report["reader"], report["colour"])
    print(
        rows[rows.region.eq("all")][
            ["comparison", "attribute", "delta_f1", "delta_p025", "delta_p975"]
        ].to_string(index=False)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reader-directory", type=Path, default=REVIEW)
    score(parser.parse_args().reader_directory)
