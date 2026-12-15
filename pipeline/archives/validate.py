"""Arithmetic subtotal validator, OCR-error diagnostician, and covariate availability auditor.

Evaluates REAL published OCR extractions (zero fabricated values, zero VLM calls) across:
  1. Vertical column-sum checks: sum(detail_rows[col]) == printed_total[col]
  2. Horizontal row-sum checks: sum(period_or_category_cells) == printed_row_total
  3. Accounting-identity checks:
       - value_vessels + value_cargoes == total_property
       - value_saved + value_lost == total_property
       - persons_saved + persons_lost == persons_on_board
Routes every table/page deterministically to `published_ocr_verified` vs `route_to_vlm_olmocr2`
for downstream Wave 4 GPU processing, and measures exact empirical covariate availability.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

import pandas as pd

from pipeline.archives.config import (
    PROCESSED_ARCHIVES_DIR,
    ensure_dirs,
    sha256_file,
    to_repo_relative,
    write_json,
)

RE_STRICT_INT = re.compile(r"^\$?\s*(\d{1,4}(?:,\s*\d{3})+|\d+)\s*$")
RE_DOLLAR_AS_8 = re.compile(r"^8(\d{2,3},\s*\d{3})$")


def parse_strict_int(token: str) -> int | None:
    """Strictly parse a printed integer or dollar amount from published OCR without guessing/fixing."""
    if not token:
        return None
    s = token.strip().strip(".,;:*†‡()")
    m = RE_STRICT_INT.match(s)
    if not m:
        return None
    digits = re.sub(r"[,\s]", "", m.group(1))
    try:
        return int(digits)
    except ValueError:
        return None


def diagnose_mismatch(
    computed: int,
    printed: int,
    raw_tokens: list[str] | None = None,
) -> str:
    """Classify the likely OCR failure mode when computed != printed."""
    diff = abs(computed - printed)
    if diff == 0:
        return "exact_match"
    if raw_tokens:
        for tok in raw_tokens:
            if RE_DOLLAR_AS_8.match(tok.strip()):
                return "ocr_dollar_sign_read_as_8"
            if re.search(r"[A-Za-z]", tok) and re.search(r"\d", tok):
                return "ocr_alphanumeric_corruption"
    # Check single-digit magnitude jump (e.g., extra leading/trailing digit or $ -> 8)
    if printed > 0 and (diff % 100000 == 0 or abs(computed - printed) in (800000, 8000000, 80000)):
        return "ocr_leading_digit_or_currency_artifact"
    rel = diff / max(1, abs(printed))
    if rel <= 0.02:
        return "minor_digit_substitution_le_2pct"
    if computed < printed:
        return "missing_or_unparsed_detail_rows"
    return "overcount_or_column_shift"


def check_vertical_sum(
    detail_values: list[int],
    printed_total: int,
    raw_tokens: list[str] | None = None,
) -> dict[str, Any]:
    """Reconcile sum(detail_values) against printed_total."""
    computed = sum(detail_values)
    abs_diff = abs(computed - printed_total)
    rel_err = round(abs_diff / max(1, abs(printed_total)), 6)
    exact = abs_diff == 0
    return {
        "check_kind": "vertical_column_sum",
        "n_components": len(detail_values),
        "computed_sum": computed,
        "printed_total": printed_total,
        "abs_diff": abs_diff,
        "rel_error": rel_err,
        "exact_match": exact,
        "within_1pct": rel_err <= 0.01,
        "diagnosis": diagnose_mismatch(computed, printed_total, raw_tokens),
    }


def check_horizontal_sum(
    row_values: list[int],
    printed_row_total: int,
    raw_tokens: list[str] | None = None,
) -> dict[str, Any]:
    """Reconcile sum(row_values) against rightmost printed_row_total."""
    computed = sum(row_values)
    abs_diff = abs(computed - printed_row_total)
    rel_err = round(abs_diff / max(1, abs(printed_row_total)), 6)
    exact = abs_diff == 0
    return {
        "check_kind": "horizontal_row_sum",
        "n_components": len(row_values),
        "computed_sum": computed,
        "printed_total": printed_row_total,
        "abs_diff": abs_diff,
        "rel_error": rel_err,
        "exact_match": exact,
        "within_1pct": rel_err <= 0.01,
        "diagnosis": diagnose_mismatch(computed, printed_row_total, raw_tokens),
    }


def check_accounting_identity(
    identity_name: str,
    parts: list[int],
    printed_total: int,
    raw_tokens: list[str] | None = None,
) -> dict[str, Any]:
    """Reconcile a known 2- or N-part accounting identity (e.g. saved + lost == total)."""
    computed = sum(parts)
    abs_diff = abs(computed - printed_total)
    rel_err = round(abs_diff / max(1, abs(printed_total)), 6)
    exact = abs_diff == 0
    return {
        "check_kind": f"identity:{identity_name}",
        "n_components": len(parts),
        "computed_sum": computed,
        "printed_total": printed_total,
        "abs_diff": abs_diff,
        "rel_error": rel_err,
        "exact_match": exact,
        "within_1pct": rel_err <= 0.01,
        "diagnosis": diagnose_mismatch(computed, printed_total, raw_tokens),
    }


def compute_covariate_availability(
    casualties_df: pd.DataFrame,
    lighthouses_df: pd.DataFrame,
    pilot_df: pd.DataFrame,
) -> dict[str, Any]:
    """Measure exact empirical covariate availability overall, by series, and on the 100+ page pilot."""
    cov: dict[str, Any] = {}

    if not casualties_df.empty:
        def _rate(series_df: pd.DataFrame, col: str) -> float:
            if col not in series_df.columns or len(series_df) == 0:
                return 0.0
            s = series_df[col]
            if s.dtype == bool:
                return round(float(s.mean()), 4)
            return round(float((s.notna() & (s.astype(str).str.strip() != "") & (s.astype(str).str.lower() != "unknown")).mean()), 4)

        cas_cols = [
            "event_year",
            "event_month",
            "event_day",
            "time_or_darkness",
            "night_or_day_flag",
            "weather_fog_wind",
            "fog_flag",
            "cause_or_nature",
            "location_or_station",
            "vessel_name",
            "vessel_rig",
            "tonnage",
            "lives_lost",
            "property_loss",
        ]
        overall_cas = {"total_rows": len(casualties_df)}
        for c in cas_cols:
            overall_cas[c] = _rate(casualties_df, c)

        # Joint Triple-Difference readiness: date + night/day + weather/fog + cause + location
        has_date_v = casualties_df["event_year"].notna() & casualties_df["event_month"].notna()
        has_nd = casualties_df["night_or_day_flag"].isin(["night", "day"]) if "night_or_day_flag" in casualties_df.columns else pd.Series(False, index=casualties_df.index)
        has_wx = casualties_df["weather_fog_wind"].notna() & (casualties_df["weather_fog_wind"].astype(str).str.strip() != "")
        has_cause = casualties_df["cause_or_nature"].notna() & (casualties_df["cause_or_nature"].astype(str).str.strip() != "")
        has_loc = casualties_df["location_or_station"].notna() & (casualties_df["location_or_station"].astype(str).str.strip().str.len() >= 3)
        overall_cas["joint_ddd_all_5_fields"] = round(float((has_date_v & has_nd & has_wx & has_cause & has_loc).mean()), 4)
        overall_cas["joint_date_cause_location"] = round(float((has_date_v & has_cause & has_loc).mean()), 4)

        by_src = []
        for (series, rtype), grp in casualties_df.groupby(["series", "record_type"], dropna=False):
            row = {"series": series, "record_type": rtype, "rows": len(grp)}
            for c in cas_cols:
                row[c] = _rate(grp, c)
            hd = grp["event_year"].notna() & grp["event_month"].notna()
            hnd = grp["night_or_day_flag"].isin(["night", "day"]) if "night_or_day_flag" in grp.columns else pd.Series(False, index=grp.index)
            hwx = grp["weather_fog_wind"].notna() & (grp["weather_fog_wind"].astype(str).str.strip() != "")
            hc = grp["cause_or_nature"].notna() & (grp["cause_or_nature"].astype(str).str.strip() != "")
            hl = grp["location_or_station"].notna() & (grp["location_or_station"].astype(str).str.strip().str.len() >= 3)
            row["joint_ddd_all_5_fields"] = round(float((hd & hnd & hwx & hc & hl).mean()), 4)
            row["joint_date_cause_location"] = round(float((hd & hc & hl).mean()), 4)
            by_src.append(row)

        cov["casualties"] = {"overall": overall_cas, "by_series_and_type": by_src}

    if not lighthouses_df.empty:
        lh_cols = [
            "station_name",
            "printed_lat_wgs84",
            "printed_lon_wgs84",
            "fresnel_order",
            "optical_system",
            "light_characteristic",
            "focal_height_value",
            "nominal_range_nm",
            "year_established",
            "year_refitted_or_rebuilt",
            "fog_signal",
        ]

        def _lrate(df_: pd.DataFrame, col: str) -> float:
            if col not in df_.columns or len(df_) == 0:
                return 0.0
            s = df_[col]
            if s.dtype == bool:
                return round(float(s.mean()), 4)
            return round(float((s.notna() & (s.astype(str).str.strip() != "")).mean()), 4)

        overall_lh = {"total_rows": len(lighthouses_df)}
        for c in lh_cols:
            overall_lh[c] = _lrate(lighthouses_df, c)

        by_lh = []
        for series, grp in lighthouses_df.groupby("series", dropna=False):
            row = {"series": series, "rows": len(grp)}
            for c in lh_cols:
                row[c] = _lrate(grp, c)
            by_lh.append(row)
        cov["lighthouses_fresnel"] = {"overall": overall_lh, "by_series": by_lh}

    if not pilot_df.empty:
        flag_cols = [
            "is_genuine_table",
            "has_subtotal_or_total_row",
            "has_date",
            "has_time_or_darkness",
            "has_weather_fog_wind",
            "has_cause",
            "has_vessel_info",
            "has_location_or_station",
            "has_lives_metric",
            "has_value_or_tonnage",
            "has_printed_coords",
            "has_fresnel_order",
            "has_year_lit_or_refitted",
            "has_focal_height_or_range",
            "has_fog_signal",
        ]
        p_summary = {"pilot_pages": len(pilot_df)}
        for c in flag_cols:
            if c in pilot_df.columns:
                p_summary[c] = round(float(pilot_df[c].astype(bool).mean()), 4)
        p_by_stratum = []
        for st, grp in pilot_df.groupby("pilot_stratum", dropna=False):
            row = {"pilot_stratum": st, "pages": len(grp)}
            for c in flag_cols:
                if c in grp.columns:
                    row[c] = round(float(grp[c].astype(bool).mean()), 4)
            p_by_stratum.append(row)
        cov["pilot_100_page_level"] = {"overall": p_summary, "by_stratum": p_by_stratum}

    return cov


def run_validation() -> dict[str, Any]:
    """Run arithmetic subtotal validation, VLM routing diagnostics, and covariate availability audit."""
    ensure_dirs()
    ext_dir = PROCESSED_ARCHIVES_DIR / "extracted"
    val_dir = PROCESSED_ARCHIVES_DIR / "validation"
    val_dir.mkdir(parents=True, exist_ok=True)

    checks_pq = ext_dir / "arithmetic_checks_raw.parquet"
    cas_pq = ext_dir / "casualties_extracted.parquet"
    lh_pq = ext_dir / "lighthouses_fresnel_extracted.parquet"
    pilot_pq = PROCESSED_ARCHIVES_DIR / "pilot_100" / "pilot_100_manifest.parquet"

    checks_df = pd.read_parquet(checks_pq) if checks_pq.exists() else pd.DataFrame()
    cas_df = pd.read_parquet(cas_pq) if cas_pq.exists() else pd.DataFrame()
    lh_df = pd.read_parquet(lh_pq) if lh_pq.exists() else pd.DataFrame()
    pilot_df = pd.read_parquet(pilot_pq) if pilot_pq.exists() else pd.DataFrame()

    # Summarize arithmetic validation overall, by check_kind, by series, and on pilot_100 pages
    val_summary: dict[str, Any] = {}
    if not checks_df.empty:
        checks_out_pq = val_dir / "arithmetic_validation_checks.parquet"
        checks_df.to_parquet(checks_out_pq, index=False)

        # Page-level VLM routing table
        page_agg = (
            checks_df.groupby(["volume_id", "series", "country", "pdf_page", "printed_page", "in_pilot_100"], dropna=False)
            .agg(
                total_checks=("exact_match", "count"),
                exact_matches=("exact_match", "sum"),
                within_1pct_matches=("within_1pct", "sum"),
                max_rel_error=("rel_error", "max"),
            )
            .reset_index()
        )
        page_agg["exact_match_rate"] = (page_agg["exact_matches"] / page_agg["total_checks"]).round(4)
        page_agg["routing_decision"] = page_agg["exact_match_rate"].apply(
            lambda r: "published_ocr_verified" if r >= 0.95 else ("published_ocr_partial_review" if r >= 0.50 else "route_to_vlm_olmocr2")
        )
        routing_pq = val_dir / "vlm_ocr_routing_manifest.parquet"
        page_agg.to_parquet(routing_pq, index=False)

        pilot_checks = checks_df[checks_df["in_pilot_100"] == True]
        id_checks = checks_df[checks_df["check_kind"].str.startswith("identity:", na=False)]
        val_summary["arithmetic_validation"] = {
            "checks_parquet": to_repo_relative(checks_out_pq),
            "checks_parquet_sha256": sha256_file(checks_out_pq),
            "routing_parquet": to_repo_relative(routing_pq),
            "routing_parquet_sha256": sha256_file(routing_pq),
            "total_checks": int(len(checks_df)),
            "exact_matches": int(checks_df["exact_match"].sum()),
            "exact_match_rate": round(float(checks_df["exact_match"].mean()), 4),
            "within_1pct_matches": int(checks_df["within_1pct"].sum()),
            "within_1pct_rate": round(float(checks_df["within_1pct"].mean()), 4),
            "structured_identity_checks_total": int(len(id_checks)),
            "structured_identity_exact_matches": int(id_checks["exact_match"].sum()) if not id_checks.empty else 0,
            "structured_identity_exact_rate": round(float(id_checks["exact_match"].mean()), 4) if not id_checks.empty else 0.0,
            "pages_audited": int(len(page_agg)),
            "pages_by_routing": page_agg["routing_decision"].value_counts().to_dict(),
            "pilot_100_checks_total": int(len(pilot_checks)),
            "pilot_100_exact_matches": int(pilot_checks["exact_match"].sum()) if not pilot_checks.empty else 0,
            "pilot_100_exact_match_rate": round(float(pilot_checks["exact_match"].mean()), 4) if not pilot_checks.empty else 0.0,
            "by_check_kind": (
                checks_df.groupby("check_kind")
                .agg(
                    checks=("exact_match", "count"),
                    exact_matches=("exact_match", "sum"),
                    exact_rate=("exact_match", "mean"),
                    within_1pct_rate=("within_1pct", "mean"),
                )
                .reset_index()
                .assign(
                    exact_rate=lambda d: d["exact_rate"].round(4),
                    within_1pct_rate=lambda d: d["within_1pct_rate"].round(4),
                )
                .to_dict(orient="records")
            ),
            "by_series": (
                checks_df.groupby("series")
                .agg(
                    checks=("exact_match", "count"),
                    exact_matches=("exact_match", "sum"),
                    exact_rate=("exact_match", "mean"),
                    within_1pct_rate=("within_1pct", "mean"),
                )
                .reset_index()
                .assign(
                    exact_rate=lambda d: d["exact_rate"].round(4),
                    within_1pct_rate=lambda d: d["within_1pct_rate"].round(4),
                )
                .to_dict(orient="records")
            ),
            "failure_diagnosis_counts": checks_df[checks_df["exact_match"] == False]["diagnosis"].value_counts().to_dict(),
        }
    else:
        val_summary["arithmetic_validation"] = {"total_checks": 0}

    val_summary["covariate_availability"] = compute_covariate_availability(cas_df, lh_df, pilot_df)

    report_path = val_dir / "validation_and_covariates_report.json"
    val_summary["report_sha256"] = write_json(report_path, val_summary)
    return val_summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run arithmetic subtotal validation and covariate availability audit.")
    parser.parse_args()
    res = run_validation()
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
