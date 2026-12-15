"""End-to-end deterministic runner for conservative Irish WIID (1800-1913) place geocoding."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from pipeline.irish_places.config import (
    CASUALTIES_19C_PATH,
    CASUALTIES_OPEN_ALL_PATH,
    MAX_NEW_BYTES,
    PROCESSED_OUT_DIR,
    RAW_OUT_DIR,
    dir_size_bytes,
    ensure_dirs,
    sha256_file,
    to_repo_relative,
    write_json,
)
from pipeline.irish_places.gazetteer import build_irish_maritime_gazetteer
from pipeline.irish_places.geocoder import IrishMaritimeGeocoder
from pipeline.irish_places.manual_audit import grade_manual_audit_sample
from pipeline.irish_places.validate import export_stratified_manual_audit_sample, run_heldout_validation


def run_all() -> dict[str, Any]:
    t0 = time.time()
    ensure_dirs()

    # 1. Build clean local IE/NI maritime gazetteer + GSHHG coastline index
    gaz_df, coast, source_manifest = build_irish_maritime_gazetteer()
    geo = IrishMaritimeGeocoder(gaz_df, coast)

    # 2. Load read-only target universe: canonical open non-UKHO ie_nms_wiid 1800-1913 WITHOUT valid coordinates
    c19 = pd.read_parquet(CASUALTIES_19C_PATH)
    target = c19[
        (c19["source_id"] == "ie_nms_wiid")
        & (c19["is_canonical_open_non_ukho"] == True)
        & (c19["has_valid_coords"] == False)
    ].copy().reset_index(drop=True)

    # Verify target universe integrity (strictly read-only, zero UKHO, open permissive, unique record_uid)
    assert len(target) > 0, "Target universe is empty"
    assert target["record_uid"].is_unique, "Duplicate record_uid in target universe"
    assert (~target["is_ukho_derived"]).all(), "UKHO contamination in target universe"
    assert (target["license_class"] == "open_permissive").all(), "Non-open-permissive row in target universe"
    assert (target["is_1800_1913"] == True).all(), "Out-of-period row in target universe"

    # Run conservative geocoder STRICTLY on location_desc (Place of Loss)
    res_df, cand_df = geo.geocode_dataframe(target[["record_uid", "location_desc"]], location_col="location_desc")
    assert len(res_df) == len(target), f"Row count mismatch: {len(res_df)} != {len(target)}"
    assert (res_df["record_uid"].values == target["record_uid"].values).all(), "record_uid alignment mismatch"

    # Attach non-mutating traceable join metadata (loss_year, loss_date_precision, cause_harmonized, source_record_id)
    meta_cols = ["record_uid", "source_record_id", "loss_year", "loss_date_precision", "cause_harmonized", "has_fog_mention", "has_storm_gale_mention", "is_night_mentioned"]
    full_out = target[meta_cols].merge(res_df, on="record_uid", how="inner")
    assert len(full_out) == len(target)

    accepted_df = full_out[full_out["geocode_status"] == "accepted"].copy().reset_index(drop=True)
    rejected_df = full_out[full_out["geocode_status"] == "rejected"].copy().reset_index(drop=True)

    # Persist separate traceable output artifacts (ZERO alteration of upstream maritime files!)
    p_all = PROCESSED_OUT_DIR / "irish_places_geocoded.parquet"
    p_acc = PROCESSED_OUT_DIR / "irish_places_accepted.parquet"
    p_rej = PROCESSED_OUT_DIR / "irish_places_rejected.parquet"
    p_cands = PROCESSED_OUT_DIR / "irish_places_candidates.parquet"

    full_out.to_parquet(p_all, index=False)
    accepted_df.to_parquet(p_acc, index=False)
    rejected_df.to_parquet(p_rej, index=False)
    cand_df.to_parquet(p_cands, index=False)

    # 3. Out-of-sample held-out coordinate validation + stratified manual audit sample export & grading
    _, heldout_summary = run_heldout_validation(geo)
    audit_sample_df = export_stratified_manual_audit_sample(target, res_df)
    _, manual_audit_summary = grade_manual_audit_sample()

    # 4. Aggregate metrics
    n_tot = int(len(full_out))
    n_acc = int(len(accepted_df))
    n_rej = int(len(rejected_df))
    metrics: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "elapsed_seconds": round(time.time() - t0, 2),
        "input_dataset": {
            "path": to_repo_relative(CASUALTIES_19C_PATH),
            "sha256": sha256_file(CASUALTIES_19C_PATH),
            "universe_filter": "source_id == 'ie_nms_wiid' & is_canonical_open_non_ukho == True & has_valid_coords == False (1800-1913)",
            "target_rows": n_tot,
            "unique_location_desc": int(target["location_desc"].nunique()),
        },
        "causal_eligibility_claim": False,
        "causal_eligibility_note": "Strictly descriptive place-name geocoding of documentary loss locations; NOT sufficient for causal identification (reference-toponym proxies, 2-12.5 km uncertainty vs 3D DEM shadows, missing night/fog covariates, Ashenfelter spike, no traffic denominator).",
        "results": {
            "accepted_rows": n_acc,
            "accepted_rate": round(n_acc / n_tot, 4),
            "rejected_rows": n_rej,
            "rejected_rate": round(n_rej / n_tot, 4),
            "candidate_audit_rows": int(len(cand_df)),
            "manual_audit_sample_rows": int(len(audit_sample_df)),
            "accepted_by_uncertainty_tier": accepted_df["uncertainty_tier"].value_counts().to_dict(),
            "accepted_by_spatial_relation": accepted_df["spatial_relation"].value_counts().to_dict(),
            "accepted_by_position_basis": accepted_df["casualty_position_basis"].value_counts().to_dict(),
            "accepted_position_equals_reference": accepted_df["position_equals_reference"].value_counts().to_dict(),
            "accepted_by_gazetteer_source": accepted_df["ref_gazetteer_source"].value_counts().to_dict(),
            "accepted_by_gazetteer_license": accepted_df["ref_gazetteer_license"].value_counts().to_dict(),
            "accepted_by_match_variant_type": accepted_df["match_variant_type"].value_counts().to_dict(),
            "accepted_by_feature_code_top15": accepted_df["ref_feature_code"].value_counts().head(15).to_dict(),
            "accepted_by_county": accepted_df["ref_county"].value_counts().to_dict(),
            "accepted_uncertainty_m_summary": {
                "min": round(float(accepted_df["uncertainty_radius_m"].min()), 1),
                "p25": round(float(accepted_df["uncertainty_radius_m"].quantile(0.25)), 1),
                "median": round(float(accepted_df["uncertainty_radius_m"].median()), 1),
                "p75": round(float(accepted_df["uncertainty_radius_m"].quantile(0.75)), 1),
                "p90": round(float(accepted_df["uncertainty_radius_m"].quantile(0.90)), 1),
                "max": round(float(accepted_df["uncertainty_radius_m"].max()), 1),
            },
            "rejected_by_reason": rejected_df["rejection_reason"].value_counts().to_dict(),
            "accepted_by_decade": (
                accepted_df["loss_year"].dropna().astype(int).floordiv(10).mul(10).astype(str).value_counts().sort_index().to_dict()
            ),
            "target_by_decade": (
                full_out["loss_year"].dropna().astype(int).floordiv(10).mul(10).astype(str).value_counts().sort_index().to_dict()
            ),
        },
        "heldout_validation_highlights": {
            k: {sk: sv for sk, sv in v.items() if sk not in ("rejection_reasons", "false_accept_examples")}
            for k, v in heldout_summary["pools"].items()
        },
        "manual_audit_highlights": {
            "total_audited": manual_audit_summary["total_audited"],
            "accepted_audited": manual_audit_summary["accepted_audited"],
            "rejected_audited": manual_audit_summary["rejected_audited"],
        },
    }
    write_json(PROCESSED_OUT_DIR / "irish_places_metrics.json", metrics)

    # 5. Artifacts SHA-256 manifest + strict 450 MB budget check
    artifact_files = sorted([p for p in PROCESSED_OUT_DIR.glob("*") if p.is_file() and p.name != "artifacts_manifest.json"])
    raw_files = sorted([p for p in RAW_OUT_DIR.glob("*") if p.is_file()])
    entries = []
    for f in raw_files + artifact_files:
        entries.append({
            "path": to_repo_relative(f),
            "size_bytes": f.stat().st_size,
            "sha256": sha256_file(f),
        })
    raw_bytes = dir_size_bytes(RAW_OUT_DIR)
    proc_bytes = dir_size_bytes(PROCESSED_OUT_DIR)
    total_bytes = raw_bytes + proc_bytes
    assert total_bytes <= MAX_NEW_BYTES, f"Budget exceeded: {total_bytes} > {MAX_NEW_BYTES}"

    manifest = {
        "generated_at_utc": metrics["generated_at_utc"],
        "budget_cap_bytes": MAX_NEW_BYTES,
        "raw_dir_bytes": raw_bytes,
        "processed_dir_bytes": proc_bytes,
        "total_new_data_bytes": total_bytes,
        "total_new_data_mb": round(total_bytes / (1024 * 1024), 3),
        "budget_utilization_pct": round(100.0 * total_bytes / MAX_NEW_BYTES, 4),
        "files": entries,
    }
    write_json(PROCESSED_OUT_DIR / "artifacts_manifest.json", manifest)

    print(f"=== irish_places pipeline complete in {metrics['elapsed_seconds']:.2f}s ===")
    print(f"Target unlocated canonical ie_nms_wiid (1800-1913): {n_tot}")
    print(f"  Accepted: {n_acc} ({100*n_acc/n_tot:.2f}%) | Rejected: {n_rej} ({100*n_rej/n_tot:.2f}%)")
    print(f"  Total new data size: {manifest['total_new_data_mb']:.3f} MB ({manifest['budget_utilization_pct']:.3f}% of 450 MB cap)")
    return metrics


if __name__ == "__main__":
    run_all()
