"""Window filtering, intra-corpus deduplication, existing-corpus overlap check, and audit."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from .catalog import MAX_TOTAL_DECIMAL_BYTES
from .download import PROCESSED_DIR, RAW_DIR, REPO_ROOT, dir_size_bytes, sha256_file
from .extract_utils import norm_vessel_name

MARITIME_19C_PATH = REPO_ROOT / "data" / "processed" / "maritime" / "casualties_19c_open_non_ukho.parquet"
ARCHIVES_CAS_PATH = REPO_ROOT / "data" / "processed" / "archives" / "extracted" / "casualties_extracted.parquet"

# Priority when choosing canonical representative in a duplicate cluster (higher wins)
SOURCE_KIND_RANK = {
    "official_inquiry_formal_report": 3,
    "official_inquiry_digest_full_narrative": 2,
    "official_inquiry_summary_periodical": 1,
}


def _primary_vessel_token(vnorm: str | None) -> str | None:
    if not vnorm:
        return None
    # For collision pairs like "dinorah and dorunda", take first distinct ship name >= 3 chars
    parts = [p.strip() for p in vnorm.split(" and ") if len(p.strip()) >= 3]
    if parts:
        return parts[0]
    return vnorm if len(vnorm) >= 3 else None


def _all_vessel_tokens(vnorm: str | None) -> list[str]:
    if not vnorm:
        return []
    parts = [p.strip() for p in vnorm.split(" and ") if len(p.strip()) >= 3]
    return parts or ([vnorm] if len(vnorm) >= 3 else [])


def _load_existing_keys() -> tuple[dict[tuple[str, int], list[str]], dict[tuple[str, int], list[str]]]:
    """Build (vessel_name_norm, year) -> sample IDs index for existing local corpora (read-only)."""
    mar_idx: dict[tuple[str, int], list[str]] = defaultdict(list)
    if MARITIME_19C_PATH.exists():
        dfm = pd.read_parquet(
            MARITIME_19C_PATH,
            columns=["record_uid", "source_id", "vessel_name_norm", "loss_year"],
        )
        for uid, sid, vn, yr in zip(dfm["record_uid"], dfm["source_id"], dfm["vessel_name_norm"], dfm["loss_year"]):
            if pd.isna(vn) or pd.isna(yr):
                continue
            key = (str(vn).strip().lower(), int(yr))
            if len(key[0]) >= 3 and len(mar_idx[key]) < 3:
                mar_idx[key].append(f"{sid}:{uid}")

    arc_idx: dict[tuple[str, int], list[str]] = defaultdict(list)
    if ARCHIVES_CAS_PATH.exists():
        dfa = pd.read_parquet(
            ARCHIVES_CAS_PATH,
            columns=["source_volume_id", "vessel_name", "event_year"],
        )
        for vid, vn, yr in zip(dfa["source_volume_id"], dfa["vessel_name"], dfa["event_year"]):
            if pd.isna(vn) or pd.isna(yr):
                continue
            vnn = norm_vessel_name(str(vn))
            if vnn and len(vnn) >= 3:
                key = (vnn, int(yr))
                if len(arc_idx[key]) < 3:
                    arc_idx[key].append(str(vid))
    return mar_idx, arc_idx


def _assign_clusters(records: list[dict[str, Any]]) -> None:
    """Conservative union-find deduplication across pre-1914 records.

    Matches ONLY on:
    1. Same (section_kind='home', official_inquiry_no) when length >= 2 and same/adjacent year.
    2. Same exact (primary_vessel_token, incident_date_iso) with vessel name length >= 4.
    3. Cross-source Rothery <-> Nautical Magazine: same (vessel_token, inquiry_year) AND
       either matching inquiry_date_iso or matching (incident_year, incident_month).
    """
    n = len(records)
    parent = list(range(n))
    reasons: dict[int, str] = {}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int, reason: str) -> None:
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        parent[rb] = ra
        reasons.setdefault(ra, reason)
        reasons.setdefault(rb, reason)

    by_inq_no: dict[str, list[int]] = defaultdict(list)
    by_v_date: dict[tuple[str, str], list[int]] = defaultdict(list)
    by_v_inqdate: dict[tuple[str, str], list[int]] = defaultdict(list)
    by_v_ym: dict[tuple[str, int, int], list[int]] = defaultdict(list)

    for i, r in enumerate(records):
        ino = r.get("official_inquiry_no")
        if ino and str(ino).isdigit() and r.get("section_kind") == "home" and r.get("source_id") != "uk_bot_rothery_1882":
            by_inq_no[str(ino)].append(i)
        toks = _all_vessel_tokens(r.get("vessel_name_norm"))
        idate = r.get("incident_date_iso")
        qdate = r.get("inquiry_date_iso")
        iyr = r.get("incident_year")
        imo = r.get("incident_month")
        for t in toks:
            if len(t) >= 4:
                if idate:
                    by_v_date[(t, idate)].append(i)
                if qdate:
                    by_v_inqdate[(t, qdate)].append(i)
                if iyr and imo:
                    by_v_ym[(t, int(iyr), int(imo))].append(i)

    # Rule 1: same official BoT home inquiry number (verify vessel name shares first 3 chars to avoid OCR digit collision)
    for ino, idxs in by_inq_no.items():
        if len(idxs) > 1:
            base = idxs[0]
            bv = _primary_vessel_token(records[base].get("vessel_name_norm")) or ""
            for j in idxs[1:]:
                jv = _primary_vessel_token(records[j].get("vessel_name_norm")) or ""
                if len(bv) >= 3 and len(jv) >= 3 and bv[:3] == jv[:3]:
                    union(base, j, "same_official_inquiry_no_and_vessel_prefix")

    # Rule 2: exact vessel token + exact incident date
    for _, idxs in by_v_date.items():
        if len(idxs) > 1:
            for j in idxs[1:]:
                union(idxs[0], j, "same_vessel_and_incident_date")

    # Rule 3: exact vessel token + exact inquiry date
    for _, idxs in by_v_inqdate.items():
        if len(idxs) > 1:
            for j in idxs[1:]:
                union(idxs[0], j, "same_vessel_and_inquiry_date")

    # Rule 4: cross-series Rothery <-> NM on exact vessel token + incident year/month
    for _, idxs in by_v_ym.items():
        if len(idxs) > 1:
            series_set = {records[k]["series"] for k in idxs}
            if "uk_bot_rothery_digest" in series_set and len(series_set) > 1:
                for j in idxs[1:]:
                    if records[j]["series"] != records[idxs[0]]["series"]:
                        union(idxs[0], j, "cross_series_vessel_year_month")

    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(i)

    for root, members in groups.items():
        cid = f"INQ_C{root + 1:05d}"
        # Pick canonical: highest source_kind rank, then has incident_time, then has visibility, then narrative_chars
        members_sorted = sorted(
            members,
            key=lambda k: (
                SOURCE_KIND_RANK.get(records[k]["source_kind"], 0),
                1 if records[k].get("incident_time_local_raw") else 0,
                1 if records[k].get("visibility_explicit") else 0,
                1 if records[k].get("incident_date_iso") else 0,
                records[k].get("narrative_chars") or 0,
            ),
            reverse=True,
        )
        canon = members_sorted[0]
        is_cross = len({records[k]["source_id"] for k in members}) > 1
        linked_bot_nos = sorted(
            {str(records[k]["official_inquiry_no"]) for k in members if records[k].get("official_inquiry_no")}
        )
        linked_nos_str = ",".join(linked_bot_nos) if linked_bot_nos else None
        for k in members:
            records[k]["dedup_cluster_id"] = cid
            records[k]["dedup_cluster_size"] = len(members)
            records[k]["is_canonical_in_cluster"] = (k == canon)
            records[k]["is_cross_source_dup"] = is_cross and len(members) > 1
            records[k]["dedup_reason"] = reasons.get(k) if len(members) > 1 else "singleton"
            records[k]["linked_official_inquiry_nos"] = linked_nos_str


def _is_clear_or_fog(vis: Any) -> bool:
    if vis is None or (isinstance(vis, float) and pd.isna(vis)):
        return False
    return str(vis) in ("fog_dense", "fog", "thick_weather", "mist_or_haze", "clear", "no_fog_stated")


def _compute_flags(r: dict[str, Any]) -> None:
    has_time = bool(r.get("incident_time_local_raw"))
    has_time_24h = bool(r.get("incident_time_24h"))
    has_loc = bool(r.get("location_printed_raw")) or (
        r.get("incident_lat_printed") is not None and r.get("incident_lon_printed") is not None
    )
    has_vis_any = bool(r.get("visibility_explicit"))
    has_vis_fog_or_clear = _is_clear_or_fog(r.get("visibility_explicit"))
    has_light = r.get("light_regime_explicit") in ("night", "day", "twilight")
    r["has_incident_time"] = has_time
    r["has_incident_time_24h"] = has_time_24h
    r["has_printed_location_or_coords"] = has_loc
    r["has_printed_coords"] = (
        r.get("incident_lat_printed") is not None and r.get("incident_lon_printed") is not None
    )
    r["has_visibility_explicit"] = has_vis_any
    r["has_fog_or_clear_explicit"] = has_vis_fog_or_clear
    r["has_light_regime_explicit"] = has_light
    r["is_simultaneous_time_loc_vis"] = bool(has_time and has_loc and has_vis_any)
    r["is_simultaneous_time24_loc_fog_or_clear"] = bool(has_time_24h and has_loc and has_vis_fog_or_clear)
    r["is_simultaneous_time_loc_vis_light"] = bool(has_time and has_loc and has_vis_fog_or_clear and has_light)


def run_dedupe_and_audit(all_records: list[dict[str, Any]], vol_status: list[dict[str, Any]]) -> dict[str, Any]:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    # Split strictly on incident_year <= 1913 (unknown year kept in pre1914 only if inquiry_year <= 1913)
    pre1914: list[dict[str, Any]] = []
    post1913: list[dict[str, Any]] = []
    for r in all_records:
        iy = r.get("incident_year")
        qy = r.get("inquiry_year")
        if (iy is not None and int(iy) > 1913) or (iy is None and qy is not None and int(qy) > 1913):
            r["window_status"] = "excluded_post_1913"
            post1913.append(r)
        elif iy is not None and int(iy) < 1800:
            r["window_status"] = "excluded_pre_1800"
            post1913.append(r)
        else:
            r["window_status"] = "in_window_1800_1913" if iy is not None else "in_window_by_inquiry_year_only"
            pre1914.append(r)

    _assign_clusters(pre1914)

    # Cross-check overlap with existing local processed datasets (read-only!)
    mar_idx, arc_idx = _load_existing_keys()
    for r in pre1914:
        toks = _all_vessel_tokens(r.get("vessel_name_norm"))
        yr = r.get("incident_year") or r.get("inquiry_year")
        m_hits: list[str] = []
        a_hits: list[str] = []
        if yr is not None:
            for t in toks:
                if len(t) >= 4:
                    for dy in (0, -1, 1):
                        if (t, int(yr) + dy) in mar_idx:
                            m_hits.extend(mar_idx[(t, int(yr) + dy)])
                        if (t, int(yr) + dy) in arc_idx:
                            a_hits.extend(arc_idx[(t, int(yr) + dy)])
        m_uniq = sorted(set(m_hits))[:5]
        a_uniq = sorted(set(a_hits))[:5]
        r["overlap_existing_maritime_flag"] = bool(m_uniq)
        r["overlap_existing_maritime_refs"] = json.dumps(m_uniq) if m_uniq else None
        r["overlap_existing_archives_flag"] = bool(a_uniq)
        r["overlap_existing_archives_refs"] = json.dumps(a_uniq) if a_uniq else None
        _compute_flags(r)

    df_all = pd.DataFrame(pre1914)
    df_post = pd.DataFrame(post1913)
    df_vol = pd.DataFrame(vol_status)

    # Enforce explicit nullable dtypes for key integer/float/bool columns
    for col in ("incident_year", "incident_month", "incident_day", "inquiry_year", "page_start", "page_end", "dedup_cluster_size", "non_incident_times_count", "lighthouses_mentioned_count", "narrative_chars"):
        if col in df_all.columns:
            df_all[col] = pd.array(df_all[col], dtype="Int64")
    for col in ("incident_lat_printed", "incident_lon_printed"):
        if col in df_all.columns:
            df_all[col] = pd.to_numeric(df_all[col], errors="coerce")
    for col in ("fog_explicit_flag", "time_meridiem_known"):
        if col in df_all.columns:
            df_all[col] = pd.array(df_all[col], dtype="boolean")

    df_canon = df_all[df_all["is_canonical_in_cluster"] == True].copy()  # noqa: E712
    df_rothery = df_all[df_all["source_id"] == "uk_bot_rothery_1882"].copy()
    df_simul = df_canon[df_canon["is_simultaneous_time_loc_vis"] == True].copy()  # noqa: E712

    p_all = PROCESSED_DIR / "inquiries_all_pre1914.parquet"
    p_canon = PROCESSED_DIR / "inquiries_canonical_pre1914.parquet"
    p_roth = PROCESSED_DIR / "inquiries_rothery_1876_1880.parquet"
    p_simul = PROCESSED_DIR / "inquiries_simultaneous_time_loc_vis.parquet"
    p_simul_csv = PROCESSED_DIR / "inquiries_simultaneous_time_loc_vis.csv"
    p_audit_csv = PROCESSED_DIR / "inquiries_with_incident_time_audit.csv"
    p_post = PROCESSED_DIR / "excluded_out_of_window.parquet"
    p_vol = PROCESSED_DIR / "volume_parse_status.csv"

    df_all.to_parquet(p_all, index=False)
    df_canon.to_parquet(p_canon, index=False)
    df_rothery.to_parquet(p_roth, index=False)
    df_simul.to_parquet(p_simul, index=False)
    df_simul.to_csv(p_simul_csv, index=False)
    audit_cols = [
        "record_uid", "source_id", "vessel_name_raw", "incident_date_iso", "incident_date_precision",
        "inquiry_date_iso", "incident_time_local_raw", "incident_time_24h", "time_meridiem_known",
        "time_anchor_role", "light_regime_explicit", "visibility_explicit", "fog_explicit_flag",
        "visibility_scope", "narrative_visibility_hint", "location_printed_raw",
        "incident_lat_printed", "incident_lon_printed", "cause_harmonized",
        "is_simultaneous_time_loc_vis", "verification_status", "linked_official_inquiry_nos",
        "source_url", "time_evidence_quote", "visibility_evidence_quote",
    ]
    df_canon[df_canon["has_incident_time"] == True][audit_cols].to_csv(p_audit_csv, index=False)  # noqa: E712
    df_post.to_parquet(p_post, index=False)
    df_vol.to_csv(p_vol, index=False)

    # Source summary CSV
    ss_rows = []
    for sid, g in df_all.groupby("source_id", sort=True):
        gc = g[g["is_canonical_in_cluster"] == True]  # noqa: E712
        ss_rows.append({
            "source_id": sid,
            "series": g["series"].iloc[0],
            "source_kind": g["source_kind"].iloc[0],
            "rows_raw": int(len(g)),
            "rows_canonical": int(len(gc)),
            "has_incident_date": int(g["incident_date_iso"].notna().sum()),
            "has_inquiry_date": int(g["inquiry_date_iso"].notna().sum()),
            "has_incident_time": int(g["has_incident_time"].sum()),
            "has_incident_time_24h": int(g["has_incident_time_24h"].sum()),
            "clock_non_incident_only": int((g["time_anchor_status"] == "clock_present_non_incident_only").sum()),
            "has_location_or_coords": int(g["has_printed_location_or_coords"].sum()),
            "has_printed_coords": int(g["has_printed_coords"].sum()),
            "has_visibility_explicit": int(g["has_visibility_explicit"].sum()),
            "fog_or_thick_or_haze": int((g["fog_explicit_flag"] == True).sum()),  # noqa: E712
            "clear_or_no_fog": int(g["visibility_explicit"].isin(["clear", "no_fog_stated"]).sum()),
            "has_light_explicit": int(g["has_light_regime_explicit"].sum()),
            "simul_time_loc_vis": int(g["is_simultaneous_time_loc_vis"].sum()),
            "simul_time24_loc_fog_or_clear": int(g["is_simultaneous_time24_loc_fog_or_clear"].sum()),
            "simul_time_loc_vis_light": int(g["is_simultaneous_time_loc_vis_light"].sum()),
            "overlap_maritime": int(g["overlap_existing_maritime_flag"].sum()),
            "overlap_archives": int(g["overlap_existing_archives_flag"].sum()),
        })
    df_ss = pd.DataFrame(ss_rows)
    p_ss = PROCESSED_DIR / "source_summary.csv"
    df_ss.to_csv(p_ss, index=False)

    # Light x visibility cross-tab on canonical simultaneous rows
    def _crosstab_dict(df_sub: pd.DataFrame) -> dict[str, dict[str, int]]:
        if df_sub.empty:
            return {}
        ct = pd.crosstab(
            df_sub["light_regime_explicit"].fillna("null"),
            df_sub["visibility_explicit"].fillna("null"),
        )
        return {str(r): {str(c): int(ct.loc[r, c]) for c in ct.columns} for r in ct.index}

    summary = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rows_total_parsed_all_windows": int(len(all_records)),
        "rows_excluded_out_of_window": int(len(df_post)),
        "rows_pre1914_raw": int(len(df_all)),
        "rows_pre1914_canonical": int(len(df_canon)),
        "duplicate_rows_collapsed": int(len(df_all) - len(df_canon)),
        "cross_source_clusters": int(df_all[df_all["is_cross_source_dup"] == True]["dedup_cluster_id"].nunique()),  # noqa: E712
        "rothery_rows": int(len(df_rothery)),
        "rothery_linked_to_bot_no": int(df_rothery["linked_official_inquiry_nos"].notna().sum()),
        "canonical_counts": {
            "has_incident_date_iso": int(df_canon["incident_date_iso"].notna().sum()),
            "has_inquiry_date_iso": int(df_canon["inquiry_date_iso"].notna().sum()),
            "has_incident_time": int(df_canon["has_incident_time"].sum()),
            "has_incident_time_24h": int(df_canon["has_incident_time_24h"].sum()),
            "clock_present_non_incident_only": int((df_canon["time_anchor_status"] == "clock_present_non_incident_only").sum()),
            "total_non_incident_times_excluded": int(df_canon["non_incident_times_count"].sum()),
            "has_printed_location_or_coords": int(df_canon["has_printed_location_or_coords"].sum()),
            "has_printed_coords": int(df_canon["has_printed_coords"].sum()),
            "has_visibility_explicit": int(df_canon["has_visibility_explicit"].sum()),
            "fog_explicit_true": int((df_canon["fog_explicit_flag"] == True).sum()),  # noqa: E712
            "fog_equipment_only_guarded": int(df_canon["fog_equipment_only_flag"].sum()),
            "has_light_regime_explicit": int(df_canon["has_light_regime_explicit"].sum()),
            "has_lighthouse_mentioned": int((df_canon["lighthouses_mentioned_count"] > 0).sum()),
            "simultaneous_time_loc_vis": int(len(df_simul)),
            "simultaneous_time24_loc_fog_or_clear": int(df_canon["is_simultaneous_time24_loc_fog_or_clear"].sum()),
            "simultaneous_time_loc_vis_light": int(df_canon["is_simultaneous_time_loc_vis_light"].sum()),
            "simultaneous_stranding_only": int(((df_canon["is_simultaneous_time_loc_vis"]) & (df_canon["cause_harmonized"] == "stranding_or_grounding")).sum()),
            "overlap_existing_maritime": int(df_canon["overlap_existing_maritime_flag"].sum()),
            "overlap_existing_archives": int(df_canon["overlap_existing_archives_flag"].sum()),
            "novel_not_in_maritime_or_archives": int((~(df_canon["overlap_existing_maritime_flag"] | df_canon["overlap_existing_archives_flag"])).sum()),
        },
        "canonical_visibility_breakdown": {
            str(k): int(v) for k, v in df_canon["visibility_explicit"].fillna("null").value_counts().items()
        },
        "canonical_cause_breakdown": {
            str(k): int(v) for k, v in df_canon["cause_harmonized"].fillna("null").value_counts().items()
        },
        "canonical_light_breakdown": {
            str(k): int(v) for k, v in df_canon["light_regime_explicit"].fillna("null").value_counts().items()
        },
        "simultaneous_light_x_visibility": _crosstab_dict(df_simul),
        "raw_bytes": dir_size_bytes(RAW_DIR),
        "processed_bytes_before_manifest": dir_size_bytes(PROCESSED_DIR),
        "budget_cap_bytes": MAX_TOTAL_DECIMAL_BYTES,
    }
    p_sum = PROCESSED_DIR / "inquiries_summary.json"
    p_sum.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Artifacts manifest with SHA-256 of every processed file
    art_files = []
    for p in sorted(PROCESSED_DIR.iterdir()):
        if p.is_file() and p.name != "artifacts_manifest.json":
            art_files.append({
                "path": str(p.relative_to(REPO_ROOT)),
                "bytes": p.stat().st_size,
                "sha256": sha256_file(p),
            })
    total_raw = dir_size_bytes(RAW_DIR)
    total_proc = sum(f["bytes"] for f in art_files)
    manifest = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "raw_bytes": total_raw,
        "processed_bytes": total_proc,
        "combined_bytes": total_raw + total_proc,
        "budget_cap_bytes": MAX_TOTAL_DECIMAL_BYTES,
        "within_budget": (total_raw + total_proc) <= MAX_TOTAL_DECIMAL_BYTES,
        "artifacts": art_files,
    }
    (PROCESSED_DIR / "artifacts_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return summary
