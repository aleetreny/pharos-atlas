"""Run the frozen station-class experiment. Only aggregate external references."""

from pathlib import Path
import argparse
import pandas as pd

from .roles import (
    RADII,
    CUTOFF,
    EXTERNAL,
    MIN_GAP,
    BACK_GAP,
    PURGE,
    SEED,
    REPS,
    distances,
    paired,
    design,
    crossfit,
    proposed,
    purge,
    assess,
    labelled_scores,
    diagnostic,
)
from .sources import OUT, sha, write
from .transfer import DEST


def test_panel(ref, d, train, pred, radius):
    pairs, stats = paired(ref, radius)
    isolated = purge(pairs, train, d)
    if isolated.index.isin(train.index).any():
        raise ValueError("Training member in external test")
    return dict(
        filters=stats,
        excluded_seen_country_or_neighbour=len(pairs) - len(isolated),
        **assess(labelled_scores(isolated, pred, d), bootstrap=(radius == 75)),
    )


def build(holdout=False):
    paths = {
        k: OUT / (k + ".parquet")
        for k in (
            "classified",
            "hybrid/structures",
            "global/registers",
            "vintages/new_catalogs",
            "regional/stations_permissive",
            "research_only/transfer/pairs",
        )
    }
    if holdout:
        paths["holdout_aids/aids"] = OUT / "holdout_aids/aids.parquet"
    docs = [
        Path("pipeline") / (name + ".py")
        for name in (
            "roles",
            "role_audit",
            "support",
            "contextual",
            "chronology",
            "transfer",
        )
    ]
    docs.append(Path("research/validation/transfer_protocol.md"))
    hashes = {str(p): sha(p) for p in [*paths.values(), *docs]}

    def data(k):
        return pd.read_parquet(paths[k])

    d = data("classified")
    if not d.id.is_unique:
        raise ValueError("Ambiguous primary")
    structures = data("hybrid/structures")
    x = design(d, structures)
    proposal = proposed(d, structures, d["class"].isin(["linked", "coastal_candidate"]))
    regs = data("global/registers")
    regional = data("regional/stations_permissive")
    private = regional[regional.source.isin(EXTERNAL)]
    if set(private.source) != EXTERNAL or set(regs.source) & EXTERNAL:
        raise ValueError("Wrong register partition")
    local = data("research_only/transfer/pairs")
    original = pd.concat([data("vintages/new_catalogs"), regional], ignore_index=True)
    report = dict(
        inputs=hashes,
        gate="research_only",
        seed=SEED,
        replicates=REPS,
        cutoff=CUTOFF,
        thresholds_m=dict(forward_gap=MIN_GAP, reverse_gap=BACK_GAP, purge=PURGE),
        radii={},
        holdout_requested=holdout,
    )
    matched = distances(d, regs)
    known = distances(d, private)
    if holdout:
        h = data("holdout_aids/aids")
        if any(
            k not in h
            for k in [
                "lat",
                "lon",
                "source",
                "source_id",
                "station_type",
                "country",
                "original_type",
                "name",
                "license",
                "source_url",
                "raw_sha256",
            ]
        ):
            raise ValueError("Incomplete provenance")
        if (
            h[["source", "source_id", "country", "license", "source_url", "raw_sha256"]]
            .isna()
            .any()
            .any()
            or not h.raw_sha256.str.fullmatch("[a-f0-9]{64}").all()
        ):
            raise ValueError("Missing source evidence")
        if (
            set(h.source) & (EXTERNAL | set(regs.source))
            or h.country.isin(["XX", "ZZ"]).any()
        ):
            raise ValueError("Unseen, named jurisdictions required")
        unseen = distances(d, h)
    for radius in RADII:
        train, stats = paired(matched, radius)
        if (
            not set(train.source).issubset(set(regs.source))
            or train.country.isna().any()
        ):
            raise ValueError("Unclassified jurisdiction")
        pred, models, folds = crossfit(x, d, train)
        pred["proposed"] = proposal
        results = dict(
            filters=stats,
            folds=folds,
            provider=assess(labelled_scores(train, pred, d), bootstrap=(radius == 75)),
            prior_external=test_panel(known, d, train, pred, radius),
        )
        if holdout:
            results["novel_external"] = test_panel(unseen, d, train, pred, radius)
        report["radii"][radius] = results
        if radius == 75:
            report["models"] = models
            report["admission_audit"] = diagnostic(d, original, pred, local)
            pred["source"] = train.source
            pred["separation_m"] = train.dist_m
            pred["reverse_gap_m"] = train.reverse_gap_m
            pred["reference_type"] = train.station_type
            pred["reference_id"] = train.source_id
            pred["crossfit_positive"] = train.positive
            pred["port_sensitivity"] = train.functional
            scores = DEST / "roles.parquet"
            pred.to_parquet(scores, index=False, compression="zstd")
            report["scores_sha256"] = sha(scores)
            print(report["admission_audit"], flush=True)
        for k in ("provider", "prior_external", "novel_external"):
            if k in results:
                print(radius, k, results[k]["total"], flush=True)
    write(DEST / "roles.json", report)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--holdout", action="store_true")
    build(p.parse_args().holdout)
