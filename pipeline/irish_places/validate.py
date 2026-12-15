"""Out-of-sample held-out coordinate validation and stratified manual audit export for irish_places.

STRICT ANTI-LEAKAGE RULES:
  1. Held-out coordinates (`lat`, `lon`) from `casualties_open_non_ukho.parquet` are NEVER accessed by the geocoder.
  2. Any embedded printed DMS coordinate substring in `location_desc` is stripped via `strip_embedded_dms()`
     BEFORE calling `IrishMaritimeGeocoder.geocode_dataframe()`.
  3. All error metrics, uncertainty calibration rates, and negative-control false-accept rates are reported
     directly from real outputs without cherry-picking or inflating quality.
"""

from __future__ import annotations

import re
from typing import Any

import numpy as np
import pandas as pd

from pipeline.irish_places.config import (
    CASUALTIES_OPEN_ALL_PATH,
    PROCESSED_OUT_DIR,
    write_json,
)
from pipeline.irish_places.gazetteer import is_in_island_of_ireland_waters
from pipeline.irish_places.geocoder import IrishMaritimeGeocoder, haversine_km
from pipeline.irish_places.parser import strip_embedded_dms

RE_HAS_DMS = re.compile(r"\d{1,2}\s+\d{1,2}\s+\d{1,2}|\d{1,2}\s*[°º]")


def _summarize_error_pool(df_eval: pd.DataFrame, label: str) -> dict[str, Any]:
    n_total = int(len(df_eval))
    acc = df_eval[df_eval["geocode_status"] == "accepted"]
    rej = df_eval[df_eval["geocode_status"] == "rejected"]
    n_acc = int(len(acc))
    summary: dict[str, Any] = {
        "pool": label,
        "n_total": n_total,
        "n_accepted": n_acc,
        "n_rejected": int(len(rej)),
        "accept_rate": round(n_acc / n_total, 4) if n_total else 0.0,
        "rejection_reasons": rej["rejection_reason"].value_counts().to_dict(),
    }
    if n_acc > 0:
        errs = acc["err_casualty_km"].to_numpy(dtype=float)
        ref_errs = acc["err_ref_km"].to_numpy(dtype=float)
        within_u = acc["within_modeled_uncertainty"].to_numpy(dtype=bool)
        summary.update({
            "err_casualty_km_median": round(float(np.median(errs)), 3),
            "err_casualty_km_mean": round(float(np.mean(errs)), 3),
            "err_casualty_km_p75": round(float(np.percentile(errs, 75)), 3),
            "err_casualty_km_p90": round(float(np.percentile(errs, 90)), 3),
            "err_casualty_km_max": round(float(np.max(errs)), 3),
            "err_ref_km_median": round(float(np.median(ref_errs)), 3),
            "err_ref_km_mean": round(float(np.mean(ref_errs)), 3),
            "pct_within_2km": round(float(np.mean(errs <= 2.0)), 4),
            "pct_within_5km": round(float(np.mean(errs <= 5.0)), 4),
            "pct_within_10km": round(float(np.mean(errs <= 10.0)), 4),
            "pct_gt_15km_outlier": round(float(np.mean(errs > 15.0)), 4),
            "n_gt_15km_outlier": int(np.sum(errs > 15.0)),
            "within_modeled_uncertainty_rate": round(float(np.mean(within_u)), 4),
            "n_within_modeled_uncertainty": int(np.sum(within_u)),
        })
        # Breakdown by uncertainty_tier
        tier_stats: dict[str, Any] = {}
        for tier, grp in acc.groupby("uncertainty_tier"):
            ge = grp["err_casualty_km"].to_numpy(dtype=float)
            gu = grp["within_modeled_uncertainty"].to_numpy(dtype=bool)
            tier_stats[str(tier)] = {
                "n": int(len(grp)),
                "median_err_km": round(float(np.median(ge)), 3),
                "p90_err_km": round(float(np.percentile(ge, 90)), 3),
                "within_modeled_u_rate": round(float(np.mean(gu)), 4),
                "mean_modeled_u_m": round(float(grp["uncertainty_radius_m"].mean()), 1),
            }
        summary["by_uncertainty_tier"] = tier_stats

        # Breakdown by casualty_position_basis (directly tests bearing projection vs ref!)
        basis_stats: dict[str, Any] = {}
        for basis, grp in acc.groupby("casualty_position_basis"):
            ge = grp["err_casualty_km"].to_numpy(dtype=float)
            gre = grp["err_ref_km"].to_numpy(dtype=float)
            gu = grp["within_modeled_uncertainty"].to_numpy(dtype=bool)
            basis_stats[str(basis)] = {
                "n": int(len(grp)),
                "median_casualty_err_km": round(float(np.median(ge)), 3),
                "median_ref_err_km": round(float(np.median(gre)), 3),
                "within_modeled_u_rate": round(float(np.mean(gu)), 4),
            }
        summary["by_position_basis"] = basis_stats
    return summary


def run_heldout_validation(geo: IrishMaritimeGeocoder) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Evaluate geocoder out-of-sample on held-out open non-UKHO ie_nms_wiid records WITH coordinates."""
    call = pd.read_parquet(CASUALTIES_OPEN_ALL_PATH)
    wc = call[
        (call["source_id"] == "ie_nms_wiid")
        & (call["is_canonical_open_non_ukho"] == True)
        & (call["has_valid_coords"] == True)
    ].copy()

    # Tag validation pools strictly by metadata (zero peeking at geocoder output)
    wc["in_ie_waters"] = [
        is_in_island_of_ireland_waters(float(la), float(lo))
        for la, lo in zip(wc["lat"].to_numpy(), wc["lon"].to_numpy())
    ]
    wc["has_embedded_dms"] = wc["location_desc"].fillna("").astype(str).str.contains(RE_HAS_DMS)
    wc["is_unknown_loc"] = wc["location_desc"].fillna("").astype(str).str.strip().str.lower().isin(["", "unknown", "not known"])
    wc["is_clean_coord"] = (~wc["has_third_party_aggregator_ref"]) & (wc["position_uncertainty_class"] != "approximate_gt1km")
    wc["is_coarse_ocean_control"] = (wc["position_uncertainty_class"] == "approximate_gt1km") | (~wc["in_ie_waters"])

    # Anti-leakage: strip embedded DMS strings before running text geocoder!
    wc["location_desc_stripped"] = [strip_embedded_dms(s) for s in wc["location_desc"].fillna("").astype(str)]

    res_df, _ = geo.geocode_dataframe(wc[["record_uid", "location_desc_stripped"]], location_col="location_desc_stripped")
    merged = wc[[
        "record_uid", "loss_year", "is_1800_1913", "vessel_name", "lat", "lon",
        "coord_source_raw", "position_uncertainty_class", "has_third_party_aggregator_ref",
        "location_desc", "location_desc_stripped", "in_ie_waters", "has_embedded_dms",
        "is_unknown_loc", "is_clean_coord", "is_coarse_ocean_control",
    ]].rename(columns={"lat": "truth_lat", "lon": "truth_lon"}).merge(res_df, on="record_uid", how="left")

    # Compute geodesic errors for accepted predictions
    err_cas = []
    err_ref = []
    within_u = []
    for row in merged.to_dict(orient="records"):
        if row["geocode_status"] == "accepted":
            ec = haversine_km(float(row["truth_lat"]), float(row["truth_lon"]), float(row["casualty_lat"]), float(row["casualty_lon"]))
            er = haversine_km(float(row["truth_lat"]), float(row["truth_lon"]), float(row["ref_lat"]), float(row["ref_lon"]))
            err_cas.append(round(ec, 3))
            err_ref.append(round(er, 3))
            within_u.append(bool(ec * 1000.0 <= float(row["uncertainty_radius_m"])))
        else:
            err_cas.append(np.nan)
            err_ref.append(np.nan)
            within_u.append(None)

    merged["err_casualty_km"] = err_cas
    merged["err_ref_km"] = err_ref
    merged["within_modeled_uncertainty"] = within_u

    # Define honest evaluation pools
    p_19c_nodms = merged[(merged["is_1800_1913"] == True) & merged["is_clean_coord"] & merged["in_ie_waters"] & (~merged["is_unknown_loc"]) & (~merged["has_embedded_dms"])]
    p_19c_all = merged[(merged["is_1800_1913"] == True) & merged["is_clean_coord"] & merged["in_ie_waters"] & (~merged["is_unknown_loc"])]
    p_allyr_nodms = merged[merged["is_clean_coord"] & merged["in_ie_waters"] & (~merged["is_unknown_loc"]) & (~merged["has_embedded_dms"])]
    p_allyr_all = merged[merged["is_clean_coord"] & merged["in_ie_waters"] & (~merged["is_unknown_loc"])]
    p_neg_coarse = merged[merged["position_uncertainty_class"] == "approximate_gt1km"]
    p_neg_outside_ie = merged[(~merged["in_ie_waters"]) & (~merged["is_unknown_loc"])]

    # Collect worst outliers (> 15 km error) in clean coastal pools for transparent error diagnosis
    outliers_df = p_allyr_all[(p_allyr_all["geocode_status"] == "accepted") & (p_allyr_all["err_casualty_km"] > 15.0)].sort_values("err_casualty_km", ascending=False)
    outliers_list = [
        {
            "record_uid": r["record_uid"],
            "loss_year": None if pd.isna(r["loss_year"]) else int(r["loss_year"]),
            "location_desc": r["location_desc"],
            "ref_gazetteer_name": r["ref_gazetteer_name"],
            "spatial_relation": r["spatial_relation"],
            "truth_lat": round(float(r["truth_lat"]), 4),
            "truth_lon": round(float(r["truth_lon"]), 4),
            "casualty_lat": round(float(r["casualty_lat"]), 4),
            "casualty_lon": round(float(r["casualty_lon"]), 4),
            "err_casualty_km": float(r["err_casualty_km"]),
            "uncertainty_radius_m": float(r["uncertainty_radius_m"]),
            "coord_source_raw": r["coord_source_raw"],
        }
        for r in outliers_df.head(25).to_dict(orient="records")
    ]

    summary = {
        "anti_leakage_protocol": {
            "embedded_dms_stripped_before_geocoding": True,
            "truth_coords_hidden_from_geocoder": True,
            "third_party_aggregators_excluded_from_clean_pools": True,
        },
        "pools": {
            "in_period_1800_1913_clean_coastal_no_dms": _summarize_error_pool(p_19c_nodms, "1800-1913 clean coastal (no embedded DMS)"),
            "in_period_1800_1913_clean_coastal_all_dms_stripped": _summarize_error_pool(p_19c_all, "1800-1913 clean coastal (all non-Unknown, DMS stripped)"),
            "all_years_clean_coastal_no_dms": _summarize_error_pool(p_allyr_nodms, "All-years clean coastal (no embedded DMS)"),
            "all_years_clean_coastal_all_dms_stripped": _summarize_error_pool(p_allyr_all, "All-years clean coastal (all non-Unknown, DMS stripped)"),
            "negative_control_coarse_degree_grid": {
                "n_total": int(len(p_neg_coarse)),
                "n_rejected": int((p_neg_coarse["geocode_status"] == "rejected").sum()),
                "n_false_accepted": int((p_neg_coarse["geocode_status"] == "accepted").sum()),
                "rejection_rate": round(float((p_neg_coarse["geocode_status"] == "rejected").mean()), 4) if len(p_neg_coarse) else 0.0,
                "false_accept_examples": p_neg_coarse[p_neg_coarse["geocode_status"] == "accepted"][["record_uid", "location_desc", "ref_gazetteer_name", "err_casualty_km"]].head(10).to_dict(orient="records"),
            },
            "negative_control_outside_ireland_waters": {
                "n_total": int(len(p_neg_outside_ie)),
                "n_rejected": int((p_neg_outside_ie["geocode_status"] == "rejected").sum()),
                "n_false_accepted": int((p_neg_outside_ie["geocode_status"] == "accepted").sum()),
                "rejection_rate": round(float((p_neg_outside_ie["geocode_status"] == "rejected").mean()), 4) if len(p_neg_outside_ie) else 0.0,
                "false_accept_examples": p_neg_outside_ie[p_neg_outside_ie["geocode_status"] == "accepted"][["record_uid", "location_desc", "ref_gazetteer_name", "err_casualty_km"]].head(10).to_dict(orient="records"),
            },
        },
        "clean_coastal_outliers_gt_15km": outliers_list,
    }

    merged.to_parquet(PROCESSED_OUT_DIR / "heldout_validation_results.parquet", index=False)
    write_json(PROCESSED_OUT_DIR / "heldout_validation_summary.json", summary)
    return merged, summary


def export_stratified_manual_audit_sample(
    target_meta: pd.DataFrame,
    res_df: pd.DataFrame,
    seed: int = 20261215,
) -> pd.DataFrame:
    """Export a deterministic stratified sample (n=120) for honest record-by-record manual audit."""
    full = target_meta[["record_uid", "loss_year", "vessel_name", "cause_harmonized", "description_snippet", "record_sources_raw"]].merge(
        res_df, on="record_uid", how="inner"
    )

    strata: list[tuple[str, pd.Series, int]] = [
        ("acc_high_precision_lt2km", (full["geocode_status"] == "accepted") & (full["uncertainty_tier"] == "high_precision_lt2km") & (full["casualty_position_basis"] != "projected_bearing_distance"), 20),
        ("acc_moderate_local_2_5km", (full["geocode_status"] == "accepted") & (full["uncertainty_tier"] == "moderate_local_2_5km") & (full["casualty_position_basis"] != "projected_bearing_distance"), 25),
        ("acc_coarse_coastal_5_12km", (full["geocode_status"] == "accepted") & (full["uncertainty_tier"] == "coarse_coastal_5_12km") & (full["casualty_position_basis"] != "projected_bearing_distance"), 20),
        ("acc_projected_bearing_distance", (full["geocode_status"] == "accepted") & (full["casualty_position_basis"] == "projected_bearing_distance"), 15),
        ("rej_policy_nonloss_or_offshore", (full["geocode_status"] == "rejected") & (full["rejection_reason"].isin(["county_or_county_homonym_only", "voyage_or_route_not_loss_site", "offshore_distance_exceeds_limit", "coarse_sea_or_national_coast", "refuge_port_or_at_sea", "non_irish_or_distant_location"])), 15),
        ("rej_ambiguity_or_coarse_waterbody", (full["geocode_status"] == "rejected") & (full["rejection_reason"].isin(["ambiguous_multiple_candidates", "conflicting_alternative_locations", "county_or_context_mismatch", "coarse_broad_waterbody_or_river", "uncertainty_exceeds_limit"])), 15),
        ("rej_unmatched_inland_or_conflict", (full["geocode_status"] == "rejected") & (full["rejection_reason"].isin(["unmatched_in_gazetteer", "inland_feature_rejected", "projected_position_inland_conflict", "source_uncertainty_marker"])), 10),
    ]

    parts: list[pd.DataFrame] = []
    rng = np.random.default_rng(seed)
    for stratum_name, mask, k in strata:
        pool = full[mask].sort_values("record_uid").reset_index(drop=True)
        n_take = min(k, len(pool))
        if n_take == 0:
            continue
        idx = sorted(rng.choice(len(pool), size=n_take, replace=False).tolist())
        sub = pool.iloc[idx].copy()
        sub.insert(0, "audit_stratum", stratum_name)
        parts.append(sub)

    sample_df = pd.concat(parts, ignore_index=True)
    export_cols = [
        "audit_stratum", "record_uid", "loss_year", "vessel_name", "location_desc_raw",
        "geocode_status", "rejection_reason", "ref_toponym_raw", "ref_gazetteer_name",
        "ref_gazetteer_id", "ref_gazetteer_source", "ref_feature_code", "ref_county",
        "ref_lat", "ref_lon", "match_variant_type", "spatial_relation",
        "casualty_position_basis", "position_equals_reference",
        "casualty_lat", "casualty_lon", "uncertainty_radius_m", "uncertainty_tier",
        "description_snippet",
    ]
    sample_df = sample_df[export_cols]
    sample_df.to_csv(PROCESSED_OUT_DIR / "manual_audit_sample.csv", index=False)
    return sample_df
