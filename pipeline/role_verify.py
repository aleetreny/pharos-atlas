"""Verify the diagnostic layer against local source receipts without training again."""

import json
from pathlib import Path

import pandas as pd

from .roles import EXTERNAL, MIN_GAP, BACK_GAP, PURGE, CUTOFF, scores
from .sources import OUT, sha
from .transfer import DEST


def validate_roles(side):
    t = side / "transfer"
    control = json.loads((t / "report.json").read_bytes())
    roles = json.loads((t / "roles.json").read_bytes())
    osm = json.loads((side / "odbl/roles.json").read_bytes())
    holdout = json.loads((t / "holdout.json").read_bytes())
    public = pd.read_parquet(t / "pairs.parquet")
    private = pd.read_parquet(DEST / "pairs.parquet")
    if (
        control["status"] != "historical_control_only"
        or sha(DEST / "pairs.parquet") != control["full_control_sha256"]
        or len(private) - len(public) != control["rows_local_only"]
        or not public.equals(
            private[~private.source.isin(EXTERNAL)].reset_index(drop=True)
        )
        or any(sha(OUT / (k + ".parquet")) != h for k, h in control["inputs"].items())
    ):
        raise ValueError("Unverified redistributable subset")
    if (
        roles["gate"] != "research_only"
        or not roles["holdout_requested"]
        or holdout["gate"] != "diagnostic_only"
        or osm["gate"] != "diagnostic_only"
        or any(
            sha(Path(p)) != h
            for doc in (roles, osm, holdout)
            for p, h in doc["inputs"].items()
        )
        or sha(t / "roles.parquet") != roles["scores_sha256"]
        or roles["scores_sha256"] != osm["inputs"][str(DEST / "roles.parquet")]
        or any("odbl" in p for p in roles["inputs"])
        or roles["thresholds_m"]
        != dict(forward_gap=MIN_GAP, reverse_gap=BACK_GAP, purge=PURGE)
        or roles["cutoff"] != CUTOFF
    ):
        raise ValueError("Stale or contaminated role diagnostics")
    d = pd.read_parquet(t / "roles.parquet")
    g = d[d.held_out_provider]
    primary = roles["radii"]["75"]
    original = pd.read_parquet(OUT / "classified.parquet", columns=["id", "class"])
    if (
        not d.id.is_unique
        or not d.id.equals(original.id)
        or not d.admitted.eq(
            original["class"].isin(["linked", "coastal_candidate"])
        ).all()
        or d[["role", "anonymous", "proposed", "admitted", "held_out_provider"]]
        .isna()
        .any()
        .any()
        or not d.crossfit_positive.notna().equals(d.held_out_provider)
        or not d.source.notna().equals(d.held_out_provider)
        or d.source.isin(EXTERNAL).any()
        or not g.reverse_gap_m.gt(BACK_GAP).all()
        or not g.separation_m.lt(75).all()
        or not g.source.value_counts().to_dict()
        == {k: f["n"] for k, f in primary["folds"].items()}
        or any(
            f["nearest_train_m"] <= PURGE or f["shared_qids"]
            for f in primary["folds"].values()
        )
    ):
        raise ValueError("Role coverage or exclusion failure")
    for model in ("role", "anonymous"):
        if not d[model + "_score"].between(0, 1).all() or not d[model].equals(
            d[model + "_score"].ge(CUTOFF)
        ):
            raise ValueError("Prediction inconsistency")
    check = scores(g, target="crossfit_positive")
    for name in ("admitted", "role", "anonymous", "proposed"):
        if not check[name].items() <= primary["provider"]["total"][name].items():
            raise ValueError("Different fold scores")
