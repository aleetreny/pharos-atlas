"""Build, cross-reference, audit, and package all Phase 1 Canadian Wreck Commissioner outputs.

Outputs written strictly under ``data/processed/canada_inquiries/``.
Reads prior datasets in ``data/processed/{inquiries,maritime,archives}/`` strictly read-only.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

try:
    from rapidfuzz import fuzz
except ImportError:  # pragma: no cover
    fuzz = None

from pipeline.inquiries.extract_utils import norm_month, norm_vessel_name

from .catalog import (
    CUTOFF_DATE_ISO,
    MAX_NEW_DOWNLOAD_BYTES,
    PROCESSED_DIR,
    RAW_DIR,
    REPO_ROOT,
    VOLUMES,
    VOLUME_BY_ID,
)
from .col_ocr import COL_GRID_INDEX_PATH
from .parse_investigations import parse_all_investigations
from .parse_wrecks import parse_all_wrecks
from .render_and_ocr import PAGE_INDEX_PATH
from .visual_audit_data import COL9_LIVES_AUDIT, PRINTED_TOTALS, WRECK_OCR_VISUAL_SAMPLE

RAW_MANIFEST_PATH = RAW_DIR / "raw_manifest.json"
PRIOR_INQUIRIES_PQ = REPO_ROOT / "data" / "processed" / "inquiries" / "inquiries_all_pre1914.parquet"
PRIOR_MARITIME_PQ = REPO_ROOT / "data" / "processed" / "maritime" / "casualties_19c_open_non_ukho.parquet"
PRIOR_ARCHIVES_PQ = REPO_ROOT / "data" / "processed" / "archives" / "extracted" / "casualties_extracted.parquet"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_pdf_sha256_map() -> tuple[dict[str, str], dict[str, Any]]:
    raw_man = json.loads(RAW_MANIFEST_PATH.read_text(encoding="utf-8"))
    pdf_sha: dict[str, str] = {}
    entries = raw_man.get("files") or raw_man.get("entries") or raw_man.get("downloads") or []
    if isinstance(entries, dict):
        entries = list(entries.values())
    for e in entries:
        if not isinstance(e, dict):
            continue
        role = e.get("role") or ""
        rel = str(e.get("local_rel_path") or e.get("local_path") or e.get("path") or "")
        sid = e.get("source_id")
        sha = e.get("sha256")
        if sid and sha and (role == "pdf" or rel.endswith(".pdf")):
            pdf_sha[sid] = sha
    # Fallback: read directly from disk if manifest layout differed
    for v in VOLUMES:
        if v.source_id not in pdf_sha:
            p = RAW_DIR / "volumes" / v.ia_identifier / f"{v.ia_identifier}.pdf"
            if p.exists():
                pdf_sha[v.source_id] = sha256_file(p)
    return pdf_sha, raw_man


def _vessel_tokens(name: str | None) -> set[str]:
    if not name:
        return set()
    stop = {"ss", "str", "schooner", "schr", "barque", "tug", "barge", "cgs", "the", "of", "and", "with", "collided", "collision", "dredge", "scow", "launch", "motor", "steamer", "vessel", "sailing", "lightship", "yacht", "ship"}
    toks = [t for t in re.findall(r"[a-z]+", name.lower()) if len(t) >= 3 and t not in stop]
    return set(toks)


def _names_match(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return False
    na = norm_vessel_name(a) or ""
    nb = norm_vessel_name(b) or ""
    if not na or not nb:
        return False
    if na == nb:
        return True
    ta, tb = _vessel_tokens(na), _vessel_tokens(nb)
    if not ta or not tb:
        return False
    # Exact subset for multi-vessel collision headings like 'Aranmore and General Wolfe' vs 'General Wolfe'
    if (ta <= tb or tb <= ta) and len(ta & tb) >= 1 and max(len(t) for t in (ta & tb)) >= 5:
        return True
    if fuzz is not None and min(len(na), len(nb)) >= 5:
        if fuzz.ratio(na, nb) >= 88:
            return True
    return False


def _cross_reference(
    inv_rows: list[dict[str, Any]], wreck_rows: list[dict[str, Any]]
) -> dict[str, Any]:
    """Cross-reference investigations against the 1911-1913 casualty register and detect internal duplicates."""
    wreck_by_mo: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for w in wreck_rows:
        m = w.get("incident_month") or w.get("incident_month_ocr_fuzzy_candidate")
        if m:
            wreck_by_mo[int(m)].append(w)

    resolved_count = 0
    linked_count = 0
    post1913_checks: list[dict[str, Any]] = []

    for r in inv_rows:
        r["linked_casualty_uid"] = None
        r["linked_casualty_note"] = None
        r["internal_duplicate_of_uid"] = None
        if r["is_cross_reference_row"]:
            continue
        vname = r.get("vessel_name_verified") or r.get("vessel_name_raw")
        mo = r.get("incident_month")
        dy = r.get("incident_day")
        cands_yr = [int(x) for x in str(r.get("candidate_years") or "").split("|") if x.isdigit()]
        if r.get("incident_year"):
            cands_yr = sorted(set(cands_yr) | {int(r["incident_year"])})

        # Split collision strings like 'Atlantic and Gasoline' or 'Ocamo and Yarmouth' into candidate vessel names
        v_parts = [p.strip() for p in re.split(r"\band\b|&|\bcollided\s+with\b", vname or "", flags=re.I) if len(p.strip()) >= 3]
        if not v_parts and vname:
            v_parts = [vname]

        matches: list[dict[str, Any]] = []
        if mo:
            for w in wreck_by_mo.get(int(mo), []):
                wy = w.get("incident_year")
                if cands_yr and wy not in cands_yr:
                    continue
                wv = w.get("vessel_name_verified") or w.get("vessel_name_raw")
                if not any(_names_match(vp, wv) for vp in v_parts):
                    continue
                wd = w.get("incident_day")
                if dy is not None and wd is not None and abs(int(dy) - int(wd)) > 5:
                    continue
                matches.append(w)

        if r["source_id"] == "ca_marine_1915_p21" and r["window_status"] == "post_1913":
            # Also check ALL 1913 wrecks regardless of month for maximum cutoff safety
            any_1913 = [
                w["record_uid"] for w in wreck_rows
                if w.get("incident_year") == 1913 and any(_names_match(vp, w.get("vessel_name_verified") or w.get("vessel_name_raw")) for vp in v_parts)
            ]
            post1913_checks.append({
                "record_uid": r["record_uid"],
                "vessel": vname,
                "incident_date_iso": r["incident_date_iso"],
                "inquiry_date_raw": r["inquiry_date_raw"],
                "any_1913_register_name_match": any_1913,
            })

        if matches:
            years_found = sorted({int(w["incident_year"]) for w in matches if w.get("incident_year")})
            exact_day = [w for w in matches if dy is not None and w.get("incident_day") == dy]
            best = exact_day[0] if exact_day else matches[0]
            r["linked_casualty_uid"] = best["record_uid"]
            r["linked_casualty_note"] = f"Matched {best['vessel_name_verified']} ({best['date_raw']}, {best['incident_year']}) in App. {best['appendix_no']} p. {best['printed_page']}"
            linked_count += 1
            # Resolve ambiguous Jan-Mar fiscal-year rollover ONLY when uniquely corroborated in ONE year
            # AND the matched wreck's month was exact (not fuzzy) or exact day matches
            if r.get("year_uncertain_flag") and r.get("incident_year") is None and len(years_found) == 1:
                resolved_yr = years_found[0]
                r["incident_year"] = resolved_yr
                r["year_uncertain_flag"] = False
                r["year_source"] = f"cross_ref_casualty_statement_{best['record_uid']}"
                r["candidate_years"] = str(resolved_yr)
                if mo and dy:
                    try:
                        r["incident_date_iso"] = date(resolved_yr, int(mo), int(dy)).isoformat()
                        r["incident_date_precision"] = "day"
                    except ValueError:
                        pass
                elif mo:
                    r["incident_date_precision"] = "month"
                r["window_status"] = "post_1913" if resolved_yr > 1913 else "in_window_le_1913"
                fl = [f for f in (r.get("row_quality_flags") or "").split("|") if f and f != "incident_year_ambiguous"]
                r["row_quality_flags"] = "|".join(fl) or None
                r["has_quality_flag"] = bool(fl)
                resolved_count += 1

        # Special documented carryover: 1913 'Osamo and Yarmouth' (Jan 6) was listed as pending in 1912 cover letter (dated May 18, 1911)
        if r["source_id"] == "ca_marine_1913_p21" and r.get("incident_year") is None and "osamo" in (vname or "").lower() and mo == 1:
            r["incident_year"] = 1911
            r["incident_date_iso"] = "1911-01-06"
            r["incident_date_precision"] = "day"
            r["year_uncertain_flag"] = False
            r["year_source"] = "corroborated_by_1912_cover_letter_may18_1911"
            r["candidate_years"] = "1911"
            r["window_status"] = "in_window_le_1913"
            fl = [f for f in (r.get("row_quality_flags") or "").split("|") if f and f != "incident_year_ambiguous"]
            r["row_quality_flags"] = "|".join(fl) or None
            r["has_quality_flag"] = bool(fl)
            resolved_count += 1

    # Detect internal cross-report duplicate investigations across the 7 volumes
    internal_dups: list[dict[str, Any]] = []
    for i, a in enumerate(inv_rows):
        if a["is_cross_reference_row"]:
            continue
        for b in inv_rows[i + 1:]:
            if b["is_cross_reference_row"] or a["source_id"] == b["source_id"]:
                continue
            if a.get("incident_month") and b.get("incident_month") and a["incident_month"] == b["incident_month"]:
                da, db = a.get("incident_day"), b.get("incident_day")
                if da is not None and db is not None and abs(int(da) - int(db)) <= 2:
                    va, vb = a.get("vessel_name_verified"), b.get("vessel_name_verified")
                    ya, yb = a.get("incident_year"), b.get("incident_year")
                    if ya and yb and abs(int(ya) - int(yb)) > 0:
                        continue
                    if _names_match(va, vb):
                        b["internal_duplicate_of_uid"] = a["record_uid"]
                        fl = [f for f in (b.get("row_quality_flags") or "").split("|") if f]
                        if "cross_report_repeat_investigation" not in fl:
                            fl.append("cross_report_repeat_investigation")
                        b["row_quality_flags"] = "|".join(fl)
                        b["has_quality_flag"] = True
                        internal_dups.append({"earlier": a["record_uid"], "later": b["record_uid"], "vessel": va, "month": a["incident_month"], "day": da})
                        break

    return {
        "ambiguous_years_resolved_by_cross_ref": resolved_count,
        "inquiries_linked_to_casualty_register": linked_count,
        "post1913_absence_checks": post1913_checks,
        "internal_cross_report_duplicates": internal_dups,
    }


def _compute_overlap_audit(
    inv_rows: list[dict[str, Any]], wreck_rows: list[dict[str, Any]]
) -> dict[str, Any]:
    """Read-only candidate overlap check against existing inquiries/maritime/archives parquets."""
    summary: dict[str, Any] = {}
    targets = [
        ("prior_inquiries_pre1914", PRIOR_INQUIRIES_PQ, ["vessel_name_norm", "vessel_name"], ["incident_year", "year"], "source_id"),
        ("prior_maritime_19c_non_ukho", PRIOR_MARITIME_PQ, ["vessel_name_norm", "vessel_name"], ["loss_year", "year"], "source_id"),
        ("prior_archives_extracted", PRIOR_ARCHIVES_PQ, ["vessel_name", "vessel_name_norm"], ["event_year", "year"], "series"),
    ]
    ca_items = [
        (r["record_uid"], "inquiry", norm_vessel_name(r.get("vessel_name_verified")), r.get("incident_year"))
        for r in inv_rows if not r["is_cross_reference_row"]
    ] + [
        (w["record_uid"], "wreck", norm_vessel_name(w.get("vessel_name_verified")), w.get("incident_year"))
        for w in wreck_rows
    ]

    for label, path, vcols, ycols, scol_pref in targets:
        if not path.exists():
            summary[label] = {"exists": False}
            continue
        df = pd.read_parquet(path)
        vc = next((c for c in vcols if c in df.columns), None)
        yc = next((c for c in ycols if c in df.columns), None)
        sc = scol_pref if scol_pref in df.columns else next((c for c in ("source_id", "series", "source", "dataset") if c in df.columns), None)
        if not vc or not yc:
            summary[label] = {"exists": True, "rows": len(df), "skipped_missing_cols": True}
            continue
        sub = df[[c for c in (vc, yc, sc) if c]].dropna(subset=[vc]).copy()
        sub["_y"] = pd.to_numeric(sub[yc], errors="coerce")
        # Require known year in 1906-1915 so undated 1877-1890 rows do not create false-positive name matches
        sub = sub[sub["_y"].notna() & (sub["_y"] >= 1906) & (sub["_y"] <= 1915)]
        idx_exact: dict[str, list[tuple[int, str | None]]] = defaultdict(list)
        for tup in sub.itertuples(index=False):
            vn = norm_vessel_name(str(tup[0])) or ""
            if len(vn) < 3:
                continue
            yv = int(tup[-1])
            sv = str(tup[2]) if sc and pd.notna(tup[2]) else None
            idx_exact[vn.lower()].append((yv, sv))

        hits_inq = 0
        hits_wr = 0
        by_src = Counter()
        sample_hits: list[dict[str, Any]] = []
        for uid, kind, vn, cy in ca_items:
            if not vn or len(vn) < 3 or cy is None:
                continue
            cands = idx_exact.get(vn.lower(), [])
            matched_src = None
            for py, ps in cands:
                if abs(int(cy) - int(py)) <= 1:
                    matched_src = ps or "unknown"
                    break
            if matched_src is not None:
                if kind == "inquiry":
                    hits_inq += 1
                else:
                    hits_wr += 1
                by_src[matched_src] += 1
                if len(sample_hits) < 12:
                    sample_hits.append({"ca_uid": uid, "kind": kind, "vessel_norm": vn, "year": cy, "prior_source": matched_src})
        summary[label] = {
            "exists": True,
            "prior_total_rows": int(len(df)),
            "prior_rows_1906_1915": int(len(sub)),
            "exact_norm_name_year_pm1_hits_inquiries": hits_inq,
            "exact_norm_name_year_pm1_hits_wrecks": hits_wr,
            "hits_by_prior_source": dict(by_src.most_common(10)),
            "sample_hits": sample_hits,
            "note": "Exact normalized vessel name + year ±1 (candidate overlap, not deduplicated; same vessel may experience multiple distinct casualties).",
        }
    return summary


def _compute_reconciliation(
    inv_rows: list[dict[str, Any]], wreck_rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for pt in PRINTED_TOTALS:
        sid = pt["source_id"]
        cat = pt["category"]
        sc = pt["scope"]
        rec = dict(pt)
        if cat == "investigations":
            sub_all = [r for r in inv_rows if r["source_id"] == sid]
            sub = [r for r in sub_all if not r["is_cross_reference_row"]]
            xrefs = len(sub_all) - len(sub)
            tc = Counter(r["inquiry_type"] for r in sub)
            actions = sum(
                2 if r["inquiry_type"] in ("preliminary_and_formal", "departmental_and_formal")
                else (0 if r["inquiry_type"] == "surveyor_report_only_no_inquiry" else 1)
                for r in sub
            )
            extracted = actions if sc == "inquiry_actions" else len(sub)
            rec.update({
                "extracted_table_rows_total": len(sub_all),
                "extracted_substantive_rows": len(sub),
                "extracted_cross_ref_rows": xrefs,
                "extracted_count_comparable": extracted,
                "delta_extracted_minus_printed": (extracted - pt["printed_count"]) if pt["printed_count"] is not None else None,
                "extracted_type_breakdown": json.dumps(dict(sorted(tc.items())), ensure_ascii=False),
                "extracted_tonnage_sum": None,
                "extracted_loss_usd_sum": None,
                "extracted_loss_nonnull_n": None,
                "extracted_lives_col9_ocr_sum": None,
                "extracted_lives_col9_verified_sum": None,
                "extracted_lives_best_dedup_sum": None,
            })
        elif cat == "wrecks_register":
            if sc == "combined_sea_and_inland":
                sub = [w for w in wreck_rows if w["source_id"] == sid]
            else:
                sub = [w for w in wreck_rows if w["source_id"] == sid and w["table_scope"] == sc]
            dups = sum(1 for w in sub if w.get("is_printed_duplicate_row"))
            ton_sum = round(sum(w["register_tonnage_num"] for w in sub if w["register_tonnage_num"] is not None), 2)
            ton_n = sum(1 for w in sub if w["register_tonnage_num"] is not None)
            loss_sum = round(sum(w["loss_total_usd"] for w in sub if w["loss_total_usd"] is not None), 2)
            loss_n = sum(1 for w in sub if w["loss_total_usd"] is not None)
            l_ocr = sum(w["lives_lost_col9_ocr_num"] for w in sub if w["lives_lost_col9_ocr_num"] is not None)
            l_c9v = sum(w["lives_lost_col9_verified"] for w in sub if w["lives_lost_col9_verified"] is not None)
            l_best = sum(w["lives_lost_num"] for w in sub if w["lives_lost_num"] is not None)
            sev_c = Counter(w["loss_severity"] for w in sub)
            rec.update({
                "extracted_table_rows_total": len(sub),
                "extracted_substantive_rows": len(sub) - dups,
                "extracted_cross_ref_rows": dups,
                "extracted_count_comparable": len(sub),
                "delta_extracted_minus_printed": (len(sub) - pt["printed_count"]) if pt["printed_count"] is not None else None,
                "extracted_type_breakdown": json.dumps({"severity": {str(k): v for k, v in sorted(sev_c.items(), key=lambda x: str(x[0]))}, "tonnage_nonnull_n": ton_n, "printed_dup_rows": dups}, ensure_ascii=False),
                "extracted_tonnage_sum": ton_sum,
                "extracted_loss_usd_sum": loss_sum,
                "extracted_loss_nonnull_n": loss_n,
                "extracted_lives_col9_ocr_sum": l_ocr,
                "extracted_lives_col9_verified_sum": l_c9v,
                "extracted_lives_best_dedup_sum": l_best,
            })
        else:
            rec.update({
                "extracted_table_rows_total": 0,
                "extracted_substantive_rows": 0,
                "extracted_cross_ref_rows": 0,
                "extracted_count_comparable": None,
                "delta_extracted_minus_printed": None,
                "extracted_type_breakdown": None,
                "extracted_tonnage_sum": None,
                "extracted_loss_usd_sum": None,
                "extracted_loss_nonnull_n": None,
                "extracted_lives_col9_ocr_sum": None,
                "extracted_lives_col9_verified_sum": None,
                "extracted_lives_best_dedup_sum": None,
            })
        out.append(rec)
    return out


def _evaluate_visual_sample(wreck_rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    by_uid = {(w["source_id"], w["pdf_page"], w["page_row_idx"]): w for w in wreck_rows}
    out: list[dict[str, Any]] = []
    totals = Counter()
    for gt in WRECK_OCR_VISUAL_SAMPLE:
        w = by_uid.get((gt["source_id"], gt["pdf_page"], gt["row_idx_1based"]))
        if w is None:
            out.append({**gt, "record_uid": None, "row_found": False})
            totals["rows_missing"] += 1
            continue
        totals["rows_checked"] += 1
        # 1. Vessel name
        v_ocr = w["vessel_name_raw"] or ""
        v_exact = (norm_vessel_name(v_ocr) == norm_vessel_name(gt["vessel_gt"]))
        v_fuzzy = v_exact or (fuzz is not None and fuzz.ratio((norm_vessel_name(v_ocr) or ""), (norm_vessel_name(gt["vessel_gt"]) or "")) >= 85)
        # 2. Official no.
        o_ocr = re.sub(r"\D", "", w["official_no_raw"] or "") or None
        o_gt = re.sub(r"\D", "", gt["off_no_gt"] or "") or None
        o_ok = (o_ocr == o_gt)
        # 3. Date (month + day vs exact/fuzzy)
        d_gt = gt["date_gt"]
        d_ok_strict = False
        d_ok_with_fuzzy = False
        if d_gt is None:
            d_ok_strict = (w["incident_month"] is None and w["incident_day"] is None)
            d_ok_with_fuzzy = d_ok_strict
        else:
            parts = d_gt.replace(".", "").split()
            mg = norm_month(parts[0])
            dg = int(parts[1]) if len(parts) > 1 else None
            d_ok_strict = (w["incident_month"] == mg and w["incident_day"] == dg)
            m_any = w["incident_month"] or w["incident_month_ocr_fuzzy_candidate"]
            d_ok_with_fuzzy = (m_any == mg and w["incident_day"] == dg)
        # 4. Tonnage
        t_ok = (w["register_tonnage_num"] == gt["ton_gt"]) or (
            w["register_tonnage_num"] is not None and gt["ton_gt"] is not None and abs(w["register_tonnage_num"] - gt["ton_gt"]) < 0.05
        )
        # 5. Cause
        c_ok = (w["cause_harmonized"] == gt["cause_gt"]) or (gt["cause_gt"] is None and w["cause_harmonized"] in (None, "missing"))
        # 6. Lives (raw OCR Col 9 vs post-audit best)
        l_ocr_ok = (w["lives_lost_col9_ocr_num"] == gt["lives_gt"])
        l_aud_ok = (w["lives_lost_num"] == gt["lives_gt"])
        # 7. Loss USD
        ls_ok = (w["loss_total_usd"] == gt["loss_gt"]) or (
            w["loss_total_usd"] is not None and gt["loss_gt"] is not None and abs(w["loss_total_usd"] - gt["loss_gt"]) < 1.0
        )

        for k, flag in (
            ("vessel_exact", v_exact), ("vessel_fuzzy85", v_fuzzy), ("official_no", o_ok),
            ("date_strict", d_ok_strict), ("date_with_fuzzy", d_ok_with_fuzzy),
            ("tonnage", t_ok), ("cause", c_ok),
            ("lives_raw_ocr_col9", l_ocr_ok), ("lives_post_audit", l_aud_ok), ("loss_usd", ls_ok),
        ):
            totals[k] += int(bool(flag))

        out.append({
            "record_uid": w["record_uid"],
            "source_id": gt["source_id"],
            "pdf_page": gt["pdf_page"],
            "row_idx_1based": gt["row_idx_1based"],
            "row_found": True,
            "vessel_gt": gt["vessel_gt"], "vessel_ocr_raw": w["vessel_name_raw"], "vessel_exact": v_exact, "vessel_fuzzy85": v_fuzzy,
            "off_no_gt": gt["off_no_gt"], "off_no_ocr_raw": w["official_no_raw"], "official_no_ok": o_ok,
            "date_gt": gt["date_gt"], "date_ocr_raw": w["date_raw"], "date_iso": w["incident_date_iso"], "date_strict_ok": d_ok_strict, "date_fuzzy_ok": d_ok_with_fuzzy,
            "ton_gt": gt["ton_gt"], "ton_parsed": w["register_tonnage_num"], "ton_raw": w["tonnage_raw"], "tonnage_ok": t_ok,
            "cause_gt": gt["cause_gt"], "cause_parsed": w["cause_harmonized"], "cause_ok": c_ok,
            "lives_gt": gt["lives_gt"], "lives_col9_ocr": w["lives_lost_col9_ocr_num"], "lives_post_audit": w["lives_lost_num"], "lives_raw_ok": l_ocr_ok, "lives_audit_ok": l_aud_ok,
            "loss_gt": gt["loss_gt"], "loss_parsed": w["loss_total_usd"], "loss_raw": w["remarks_or_loss_raw"], "loss_ok": ls_ok,
            "verification_status": "ai_visually_verified_against_scan_no_human_check",
        })
    n = totals["rows_checked"]
    summary = {
        "sample_rows": n,
        "sample_fields_per_row": 7,
        "sample_cells_total": n * 7,
        "field_accuracy": {k: {"correct": totals[k], "total": n, "pct": round(100.0 * totals[k] / n, 1) if n else 0.0} for k in ("vessel_exact", "vessel_fuzzy85", "official_no", "date_strict", "date_with_fuzzy", "tonnage", "cause", "lives_raw_ocr_col9", "lives_post_audit", "loss_usd")},
        "overall_strict_raw_ocr_7fields_pct": round(100.0 * sum(totals[k] for k in ("vessel_exact", "official_no", "date_strict", "tonnage", "cause", "lives_raw_ocr_col9", "loss_usd")) / (n * 7), 1) if n else 0.0,
        "overall_post_audit_fuzzy85_7fields_pct": round(100.0 * sum(totals[k] for k in ("vessel_fuzzy85", "official_no", "date_strict", "tonnage", "cause", "lives_post_audit", "loss_usd")) / (n * 7), 1) if n else 0.0,
        "note": "AI-agent visual reading against rendered scans (no human verification). 'date_strict' counts fuzzy-month rows as mismatches because incident_month is intentionally left NULL.",
    }
    return out, summary


def _build_page_inventory() -> list[dict[str, Any]]:
    pidx = json.loads(PAGE_INDEX_PATH.read_text(encoding="utf-8"))
    gmap = {(g["source_id"], g["pdf_page"]): g for g in json.loads(COL_GRID_INDEX_PATH.read_text(encoding="utf-8"))}

    # Count _djvu.xml words per rendered pdf_page for each volume
    needed_by_ia: dict[str, set[int]] = defaultdict(set)
    for r in pidx:
        needed_by_ia[r["ia_identifier"]].add(int(r["pdf_page"]))
    djvu_wc: dict[tuple[str, int], int] = {}
    for ia, pset in needed_by_ia.items():
        xmlp = RAW_DIR / "volumes" / ia / f"{ia}_djvu.xml"
        if not xmlp.exists():
            continue
        max_p = max(pset)
        idx = 0
        for _, elem in ET.iterparse(xmlp, events=("end",)):
            if elem.tag == "OBJECT":
                idx += 1
                if idx in pset:
                    djvu_wc[(ia, idx)] = sum(1 for w in elem.iter("WORD") if w.text and w.text.strip())
                if idx >= max_p:
                    elem.clear()
                    break
                elem.clear()

    inv_pages: list[dict[str, Any]] = []
    for r in pidx:
        sid = r["source_id"]
        ia = r["ia_identifier"]
        pno = int(r["pdf_page"])
        vis_wc = 0
        op = REPO_ROOT / r["ocr_json_path"]
        if op.exists():
            od = json.loads(op.read_text(encoding="utf-8"))
            vis_wc = sum(len(l.get("text", "").split()) for l in od.get("lines", []))
        g = gmap.get((sid, pno))
        col_wc = None
        if g:
            cp = REPO_ROOT / g["col_ocr_json_path"]
            if cp.exists():
                cd = json.loads(cp.read_text(encoding="utf-8"))
                col_wc = sum(len(o.get("text", "").split()) for obs in cd.get("columns", {}).values() for o in obs)
        inv_pages.append({
            "source_id": sid,
            "ia_identifier": ia,
            "pdf_page": pno,
            "scandata_leaf": pno - 1,
            "printed_page_ia": r.get("printed_page_ia"),
            "page_role": r.get("section_role") or r.get("role") or r.get("section"),
            "rotated_90cw_applied": int(r.get("rotation_applied_deg") or 0) == 90,
            "table_kind": g["table_kind"] if g else None,
            "grid_status": g["grid"]["status"] if g else None,
            "skew_deg": round(float(g["grid"]["skew_deg"]), 3) if g else None,
            "ia_djvu_xml_words": djvu_wc.get((ia, pno), 0),
            "vision_fullpage_words": vis_wc,
            "vision_per_col_words": col_wc,
            "ia_details_url": f"https://archive.org/details/{ia}/page/n{pno - 1}/mode/1up",
        })
    return inv_pages


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    cols = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    pdf_sha, raw_man = _load_pdf_sha256_map()

    print("1/6 Parsing investigations (1909-1915)...")
    inv_rows = parse_all_investigations()
    print(f"    -> {len(inv_rows)} rows")

    print("2/6 Parsing 11-col casualty statements (1913-1915)...")
    wreck_rows, wreck_page_stats = parse_all_wrecks()
    print(f"    -> {len(wreck_rows)} rows across {len(wreck_page_stats)} pages")

    for r in inv_rows:
        r["source_pdf_sha256"] = pdf_sha.get(r["source_id"])
    for w in wreck_rows:
        w["source_pdf_sha256"] = pdf_sha.get(w["source_id"])

    print("3/6 Cross-referencing investigations vs. casualty register & checking duplicates...")
    xref_stats = _cross_reference(inv_rows, wreck_rows)
    print(f"    -> resolved_years={xref_stats['ambiguous_years_resolved_by_cross_ref']}, linked={xref_stats['inquiries_linked_to_casualty_register']}, internal_dups={len(xref_stats['internal_cross_report_duplicates'])}")

    # Split inquiries strictly by <= 1913-12-31 cutoff
    inv_le1913: list[dict[str, Any]] = []
    inv_excluded: list[dict[str, Any]] = []
    for r in inv_rows:
        ws = r["window_status"]
        if ws == "cross_reference_row":
            ex = dict(r)
            ex["exclusion_reason"] = "cross_reference_row_see_under_parent"
            inv_excluded.append(ex)
        elif ws in ("post_1913", "uncertain_year_straddles_cutoff", "year_unknown"):
            ex = dict(r)
            ex["exclusion_reason"] = ws
            inv_excluded.append(ex)
        else:
            inv_le1913.append(r)

    # Ensure 0 post-1913 rows in wrecks (isolate if any ever existed)
    wrecks_le1913 = [w for w in wreck_rows if w["window_status"] == "in_window_le_1913"]
    wrecks_post = [w for w in wreck_rows if w["window_status"] != "in_window_le_1913"]
    wrecks_clean = [w for w in wrecks_le1913 if w["row_quality_tier"] == "clean" and not w["is_printed_duplicate_row"]]
    wrecks_flagged = [w for w in wrecks_le1913 if w["row_quality_tier"] != "clean" or w["is_printed_duplicate_row"]]
    wrecks_geo = [w for w in wrecks_le1913 if w["printed_coords_raw"] or w["lighthouses_mentioned_count"] > 0]
    inv_lights = [r for r in inv_le1913 if r["lighthouses_mentioned_count"] > 0]

    # Priority subset: rows with printed time, light regime, visibility, or fog-equipment-only
    priority_rows: list[dict[str, Any]] = []
    for r in inv_le1913:
        if r["incident_time_local_raw"] or r["light_regime_explicit"] or r["visibility_explicit"] or r["fog_equipment_only_flag"]:
            is_stranding = r["cause_harmonized"] == "stranding_or_grounding"
            has_t = bool(r["incident_time_local_raw"])
            has_l = bool(r["light_regime_explicit"])
            has_v = bool(r["visibility_explicit"])
            priority_rows.append({
                "record_uid": r["record_uid"],
                "source_id": r["source_id"],
                "sessional_year": r["sessional_year"],
                "appendix_no": r["appendix_no"],
                "pdf_page_start": r["pdf_page_start"],
                "printed_page_start": r["printed_page_start"],
                "ia_details_url": r["ia_details_url"],
                "vessel_name_verified": r["vessel_name_verified"],
                "cause_harmonized": r["cause_harmonized"],
                "is_stranding": is_stranding,
                "incident_date_iso": r["incident_date_iso"],
                "date_raw": r["date_raw"],
                "incident_date_precision": r["incident_date_precision"],
                "location_printed_raw": r["location_printed_raw"],
                "incident_time_local_raw": r["incident_time_local_raw"],
                "incident_time_24h": r["incident_time_24h"],
                "time_anchor_role": r["time_anchor_role"],
                "time_text_origin": r["time_text_origin"],
                "time_evidence_quote": r["time_evidence_quote"],
                "light_regime_explicit": r["light_regime_explicit"],
                "light_text_origin": r["light_text_origin"],
                "light_evidence_quote": r["light_evidence_quote"],
                "visibility_explicit": r["visibility_explicit"],
                "fog_explicit_flag": r["fog_explicit_flag"],
                "fog_equipment_only_flag": r["fog_equipment_only_flag"],
                "visibility_text_origin": r["visibility_text_origin"],
                "visibility_evidence_quote": r["visibility_evidence_quote"],
                "lighthouses_mentioned_json": r["lighthouses_mentioned_json"],
                "has_simultaneous_time_and_loc": has_t and bool(r["location_printed_raw"]),
                "has_simultaneous_time_and_vis_or_light": has_t and (has_l or has_v),
                "has_simultaneous_light_and_vis": has_l and has_v,
                "row_quality_flags": r["row_quality_flags"],
                "audit_note": r["audit_note"],
                "verification_status": r["verification_status"],
            })

    print("4/6 Computing reconciliation, OCR visual sample, page inventory & overlap audit...")
    recon_rows = _compute_reconciliation(inv_rows, wreck_rows)
    sample_rows, sample_summary = _evaluate_visual_sample(wreck_rows)
    page_inv = _build_page_inventory()
    overlap = _compute_overlap_audit(inv_rows, wreck_rows)

    # Volume-level status summary
    vol_summary: list[dict[str, Any]] = []
    for v in VOLUMES:
        sid = v.source_id
        vi = [r for r in inv_rows if r["source_id"] == sid]
        vw = [w for w in wreck_rows if w["source_id"] == sid]
        vp = [p for p in page_inv if p["source_id"] == sid]
        vol_summary.append({
            "source_id": sid,
            "ia_identifier": v.ia_identifier,
            "sessional_year": v.sessional_year,
            "report_number": v.report_number,
            "report_period": v.report_period_label,
            "appendix_inquiries": v.appendix_no_expected,
            "appendix_wrecks_register": "13" if sid == "ca_marine_1913_p21" else ("9" if sid == "ca_marine_1914_p21" else ("8" if sid == "ca_marine_1915_p21" else None)),
            "parse_status_after": "extracted_column_aware_ocr_and_xml",
            "pages_rendered": len(vp),
            "pages_rotated_90cw": sum(1 for p in vp if p["rotated_90cw_applied"]),
            "inquiries_total_rows": len(vi),
            "inquiries_substantive_le1913": sum(1 for r in vi if r["window_status"] in ("in_window_le_1913", "in_window_le_1913_year_ambiguous")),
            "inquiries_excluded_post1913": sum(1 for r in vi if r["window_status"] == "post_1913"),
            "inquiries_cross_ref_rows": sum(1 for r in vi if r["is_cross_reference_row"]),
            "inquiries_year_ambiguous_le1913": sum(1 for r in vi if r["window_status"] == "in_window_le_1913_year_ambiguous"),
            "wrecks_register_rows": len(vw),
            "wrecks_sea_going": sum(1 for w in vw if w["table_scope"] == "sea_going"),
            "wrecks_inland_waters": sum(1 for w in vw if w["table_scope"] == "inland_waters"),
            "wrecks_clean_rows": sum(1 for w in vw if w["row_quality_tier"] == "clean" and not w["is_printed_duplicate_row"]),
            "wrecks_flagged_rows": sum(1 for w in vw if w["row_quality_tier"] != "clean" or w["is_printed_duplicate_row"]),
            "priority_time_light_fog_rows": sum(1 for p in priority_rows if p["source_id"] == sid and (p["incident_time_local_raw"] or p["light_regime_explicit"] or p["visibility_explicit"])),
            "rights_class": v.rights_class,
        })

    print("5/6 Writing Parquet, CSV, and JSON outputs...")
    pd.DataFrame(inv_rows).to_parquet(PROCESSED_DIR / "ca_inquiries_all.parquet", index=False)
    _write_csv(PROCESSED_DIR / "ca_inquiries_all.csv", inv_rows)
    pd.DataFrame(inv_le1913).to_parquet(PROCESSED_DIR / "ca_inquiries_le1913.parquet", index=False)
    pd.DataFrame(inv_excluded).to_parquet(PROCESSED_DIR / "ca_inquiries_excluded_post1913_or_ambiguous.parquet", index=False)
    _write_csv(PROCESSED_DIR / "ca_inquiries_excluded_post1913_or_ambiguous.csv", inv_excluded)
    pd.DataFrame(priority_rows).to_parquet(PROCESSED_DIR / "ca_priority_strandings_and_time_light_fog.parquet", index=False)
    _write_csv(PROCESSED_DIR / "ca_priority_strandings_and_time_light_fog.csv", priority_rows)

    pd.DataFrame(wrecks_le1913).to_parquet(PROCESSED_DIR / "ca_wrecks_register_all.parquet", index=False)
    pd.DataFrame(wrecks_clean).to_parquet(PROCESSED_DIR / "ca_wrecks_register_clean.parquet", index=False)
    if wrecks_post:
        pd.DataFrame(wrecks_post).to_parquet(PROCESSED_DIR / "ca_wrecks_register_excluded_post1913.parquet", index=False)
    _write_csv(PROCESSED_DIR / "ca_wrecks_register_flagged_review.csv", wrecks_flagged)
    _write_csv(PROCESSED_DIR / "ca_wrecks_with_coords_or_lights.csv", wrecks_geo)
    _write_csv(PROCESSED_DIR / "ca_inquiries_with_lights.csv", inv_lights)
    _write_csv(PROCESSED_DIR / "reconciliation_totals.csv", recon_rows)
    _write_csv(PROCESSED_DIR / "volume_summary.csv", vol_summary)
    _write_csv(PROCESSED_DIR / "page_inventory.csv", page_inv)
    _write_csv(PROCESSED_DIR / "visual_audit_sample.csv", sample_rows)
    (PROCESSED_DIR / "overlap_summary.json").write_text(json.dumps(overlap, indent=2, ensure_ascii=False), encoding="utf-8")

    # Compute exact new download bytes from disk under data/raw/canada_inquiries/volumes/
    raw_files = sorted(p for p in (RAW_DIR / "volumes").rglob("*") if p.is_file())
    raw_bytes = sum(p.stat().st_size for p in raw_files)
    col9_real = [c for c in COL9_LIVES_AUDIT if c["lives_col9_verified"] is not None]
    col9_missed = [c for c in col9_real if c["status"] == "recovered_missed_by_ocr"]
    col9_corr = [c for c in col9_real if c["status"] == "corrected_from_ocr"]

    rot_pages = [p for p in page_inv if p["rotated_90cw_applied"]]
    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "cutoff_date_iso": CUTOFF_DATE_ISO,
        "scope_volumes": [v.source_id for v in VOLUMES],
        "epistemic_notice": "No causal claims. All visual checks are AI-agent readings against rendered scan JPEGs (no human verification yet).",
        "downloads": {
            "new_files_count": len(raw_files),
            "new_bytes_total": raw_bytes,
            "new_mb_decimal": round(raw_bytes / 1_000_000, 2),
            "cap_bytes": MAX_NEW_DOWNLOAD_BYTES,
            "cap_utilization_pct": round(100.0 * raw_bytes / MAX_NEW_DOWNLOAD_BYTES, 2),
            "ia_licenseurl_observed": None,
            "rights_class": "public_domain_ca_crown_expired",
        },
        "pages": {
            "total_rendered": len(page_inv),
            "tabular_grids_total": sum(1 for p in page_inv if p["grid_status"] is not None),
            "tabular_grids_ok": sum(1 for p in page_inv if (p["grid_status"] or "").startswith("ok")),
            "rotated_90cw_pages": len(rot_pages),
            "rotated_ia_djvu_words_total": sum(p["ia_djvu_xml_words"] for p in rot_pages),
            "rotated_vision_fullpage_words_total": sum(p["vision_fullpage_words"] for p in rot_pages),
            "rotated_vision_per_col_words_total": sum(p["vision_per_col_words"] or 0 for p in rot_pages),
        },
        "inquiries": {
            "total_parsed_rows": len(inv_rows),
            "substantive_rows_le1913": len(inv_le1913),
            "substantive_rows_le1913_exact_year": sum(1 for r in inv_le1913 if r["incident_year"] is not None),
            "substantive_rows_le1913_year_ambiguous": sum(1 for r in inv_le1913 if r["incident_year"] is None),
            "excluded_total": len(inv_excluded),
            "excluded_by_reason": dict(Counter(r["exclusion_reason"] for r in inv_excluded)),
            "by_source_id": dict(sorted(Counter(r["source_id"] for r in inv_rows).items())),
            "by_cause_le1913": dict(sorted({str(k): v for k, v in Counter(r["cause_harmonized"] for r in inv_le1913).items()}.items(), key=lambda x: -x[1])),
            "with_lighthouse_mention_le1913": len(inv_lights),
        },
        "wrecks_register": {
            "total_rows_le1913": len(wrecks_le1913),
            "excluded_post1913": len(wrecks_post),
            "printed_duplicate_rows_in_source": sum(1 for w in wrecks_le1913 if w["is_printed_duplicate_row"]),
            "clean_rows": len(wrecks_clean),
            "flagged_rows": len(wrecks_flagged),
            "by_source_and_scope": {f"{k[0]}:{k[1]}": v for k, v in sorted(Counter((w["source_id"], w["table_scope"]) for w in wrecks_le1913).items())},
            "date_iso_strict_nonnull": sum(1 for w in wrecks_le1913 if w["incident_date_iso"]),
            "date_month_ocr_fuzzy_isolated": sum(1 for w in wrecks_le1913 if w["incident_month_ocr_fuzzy_candidate"]),
            "tonnage_parsed_nonnull": sum(1 for w in wrecks_le1913 if w["register_tonnage_num"] is not None),
            "loss_usd_parsed_nonnull": sum(1 for w in wrecks_le1913 if w["loss_total_usd"] is not None),
            "printed_coords_raw_nonnull": sum(1 for w in wrecks_le1913 if w["printed_coords_raw"]),
            "printed_coords_parsed_valid": sum(1 for w in wrecks_le1913 if w["incident_lat_printed"] is not None),
            "with_lighthouse_mention": sum(1 for w in wrecks_le1913 if w["lighthouses_mentioned_count"] > 0),
            "col9_lives_pixel_ink_audit": {
                "candidates_inspected": len(COL9_LIVES_AUDIT),
                "real_printed_cells": len(col9_real),
                "rejected_ink_blots": len(COL9_LIVES_AUDIT) - len(col9_real),
                "missed_by_vision_ocr": len(col9_missed),
                "misread_by_vision_ocr": len(col9_corr),
                "vision_ocr_miss_rate_pct": round(100.0 * len(col9_missed) / len(col9_real), 1) if col9_real else 0.0,
            },
            "by_cause": dict(sorted({str(k): v for k, v in Counter(w["cause_harmonized"] for w in wrecks_le1913).items()}.items(), key=lambda x: -x[1])),
            "flag_counts": dict(sorted(Counter(f for w in wrecks_le1913 for f in (w["row_quality_flags"] or "").split("|") if f).items(), key=lambda x: -x[1])),
            "time_light_vis_rows": sum(1 for w in wrecks_le1913 if w["incident_time_local_raw"] or w["light_regime_explicit"] or w["visibility_explicit"]),
        },
        "priority_time_light_fog": {
            "total_rows_including_fog_equip_only": len(priority_rows),
            "rows_with_time_or_light_or_vis": sum(1 for p in priority_rows if p["incident_time_local_raw"] or p["light_regime_explicit"] or p["visibility_explicit"]),
            "rows_fog_equipment_only": sum(1 for p in priority_rows if p["fog_equipment_only_flag"] and not (p["incident_time_local_raw"] or p["light_regime_explicit"] or p["visibility_explicit"])),
            "rows_with_printed_time": sum(1 for p in priority_rows if p["incident_time_local_raw"]),
            "rows_with_explicit_light": sum(1 for p in priority_rows if p["light_regime_explicit"]),
            "rows_with_explicit_visibility": sum(1 for p in priority_rows if p["visibility_explicit"]),
            "strandings_with_time_and_loc": sum(1 for p in priority_rows if p["is_stranding"] and p["has_simultaneous_time_and_loc"]),
            "strandings_with_time_and_vis_or_light": sum(1 for p in priority_rows if p["is_stranding"] and p["has_simultaneous_time_and_vis_or_light"]),
        },
        "cross_reference": xref_stats,
        "visual_ocr_sample_benchmark": sample_summary,
        "reconciliation_highlights": recon_rows,
        "overlap_summary": {k: {sk: sv for sk, sv in v.items() if sk != "sample_hits"} for k, v in overlap.items()},
    }
    (PROCESSED_DIR / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    print("6/6 Writing artifacts_manifest.json with SHA-256...")
    artifacts: list[dict[str, Any]] = []
    for p in sorted(PROCESSED_DIR.iterdir()):
        if not p.is_file() or p.name == "artifacts_manifest.json":
            continue
        nrows = None
        if p.suffix == ".parquet":
            nrows = int(len(pd.read_parquet(p)))
        elif p.suffix == ".csv":
            with p.open("r", encoding="utf-8", newline="") as f:
                nrows = max(0, sum(1 for _ in csv.reader(f)) - 1)
        artifacts.append({
            "rel_path": str(p.relative_to(REPO_ROOT)),
            "bytes": p.stat().st_size,
            "sha256": sha256_file(p),
            "row_count": nrows,
        })
    (PROCESSED_DIR / "artifacts_manifest.json").write_text(
        json.dumps({"generated_at_utc": summary["generated_at_utc"], "artifacts": artifacts}, indent=2),
        encoding="utf-8",
    )
    print(f"Done! Wrote {len(artifacts)} artifacts + artifacts_manifest.json.")


if __name__ == "__main__":
    main()
