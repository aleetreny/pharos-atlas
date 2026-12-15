"""Build and verify data/processed/usdates/events.parquet, summary.json, and manifest.json."""

from __future__ import annotations

import json
import re
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from .audit_uscg_rights import (
    ENTRY_CREDIT_RE,
    PAGE_WIDE_PATTERNS,
    audit_all_uscg_pages,
    html_to_text,
    split_html_entries,
)
from .common import (
    MAX_NEW_DOWNLOAD_BYTES,
    PROC_USDATES,
    RAW_USDATES,
    ROOT,
    VALID_EVENT_TYPES,
    clean_whitespace,
    existing_federal_keys,
    load_release_reference,
    representative_entity_map,
    sha256_file,
    sha256_text,
)
from .curated_events import CURATED_EVENTS

REQUIRED_COLUMNS = [
    "station_id",
    "entity_id",
    "event_type",
    "event_year",
    "source",
    "source_id",
    "source_url",
    "license",
    "evidence_sha256",
    "raw_sha256",
    "evidence",
    "open_redistribution_ok",
    "accepted",
    "reason",
]

EXTRA_COLUMNS = [
    "station_name",
    "state",
    "event_date_raw",
    "optic_order",
    "co_intervention_note",
    "match_basis",
    "match_distance_m",
    "raw_path",
    "printed_page",
    "pdf_page",
    "verification_method",
    "third_party_flag",
    "review_note",
]

ALL_COLUMNS = REQUIRED_COLUMNS + EXTRA_COLUMNS


def _pdf_page_count(path: Path) -> int:
    out = subprocess.check_output(["pdfinfo", str(path)], text=True)
    m = re.search(r"^Pages:\s+(\d+)", out, re.M)
    if not m:
        raise RuntimeError(f"Could not read page count via pdfinfo for {path}")
    return int(m.group(1))


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def _verify_uscg_clean(raw_path: Path, anchor: str, source_id: str) -> None:
    raw = raw_path.read_text(encoding="utf-8", errors="replace")
    full_txt = html_to_text(raw)
    for label, rx in PAGE_WIDE_PATTERNS:
        if rx.search(full_txt):
            raise AssertionError(
                f"{source_id}: accepted USCG row lies on page-wide third-party page ({label})"
            )
    entries = split_html_entries(raw)
    needle = clean_whitespace(anchor)
    matched = [e for e in entries if needle in e["body"]]
    if not matched:
        raise AssertionError(
            f"{source_id}: could not locate evidence inside any <hr> entry of {raw_path.name}"
        )
    for e in matched:
        mc = ENTRY_CREDIT_RE.search(e["body"])
        if mc:
            raise AssertionError(
                f"{source_id}: accepted USCG entry contains third-party credit: {mc.group(0)!r}"
            )


def build_events_dataframe() -> tuple[pd.DataFrame, dict[str, str], dict[str, Any]]:
    stations, membership, event_claims, chronicle_proj = load_release_reference()
    rep_map = representative_entity_map(membership)
    valid_sids = set(stations["station_id"].astype(str))
    existing = existing_federal_keys(stations, event_claims, chronicle_proj)

    raw_hash_cache: dict[str, str] = {}
    doc_text_cache: dict[tuple[str, str], str] = {}
    pdf_pages_cache: dict[str, int] = {}

    rows: list[dict[str, Any]] = []
    seen_source_ids: set[str] = set()
    seen_accepted_pairs: set[tuple[str, str]] = set()

    for rec in CURATED_EVENTS:
        sid_key = rec["source_id"]
        if not sid_key or sid_key in seen_source_ids:
            raise ValueError(f"Missing or duplicate source_id: {sid_key!r}")
        seen_source_ids.add(sid_key)

        et = rec["event_type"]
        if et not in VALID_EVENT_TYPES:
            raise ValueError(f"{sid_key}: invalid event_type {et!r}")

        raw_rel = rec["raw_path"]
        raw_abs = ROOT / raw_rel
        if not raw_abs.is_file():
            raise FileNotFoundError(f"{sid_key}: missing raw file {raw_abs}")

        if raw_rel not in raw_hash_cache:
            raw_hash_cache[raw_rel] = sha256_file(raw_abs)
        raw_sha = raw_hash_cache[raw_rel]

        evidence = rec["evidence"]
        if not isinstance(evidence, str) or not evidence.strip():
            raise ValueError(f"{sid_key}: empty evidence")
        ev_sha = sha256_text(evidence)

        mode = rec["verify_mode"]
        anchors = rec["verbatim_anchors"] or [evidence]
        if mode in ("html", "txt"):
            ck = (raw_rel, mode)
            if ck not in doc_text_cache:
                raw_txt = raw_abs.read_text(encoding="utf-8", errors="replace")
                doc_text_cache[ck] = html_to_text(raw_txt) if mode == "html" else clean_whitespace(raw_txt)
            norm_doc = doc_text_cache[ck]
            for anc in anchors:
                if clean_whitespace(anc) not in norm_doc:
                    raise AssertionError(
                        f"{sid_key}: verbatim anchor not found in {raw_rel} (mode={mode}):\n  {anc!r}"
                    )
        elif mode == "pdf_scan_visual":
            if raw_abs.suffix.lower() != ".pdf":
                raise ValueError(f"{sid_key}: pdf_scan_visual requires .pdf raw_path, got {raw_rel}")
            if not rec["printed_page"] or rec["pdf_page"] is None:
                raise ValueError(f"{sid_key}: pdf_scan_visual requires printed_page and pdf_page")
            if raw_rel not in pdf_pages_cache:
                pdf_pages_cache[raw_rel] = _pdf_page_count(raw_abs)
            pp = int(rec["pdf_page"])
            if not (1 <= pp <= pdf_pages_cache[raw_rel]):
                raise ValueError(
                    f"{sid_key}: pdf_page {pp} out of range 1..{pdf_pages_cache[raw_rel]}"
                )
        else:
            raise ValueError(f"{sid_key}: unknown verify_mode {mode!r}")

        station_id = rec["station_id"]
        entity_id: str | None = None
        if station_id is not None:
            if station_id not in valid_sids:
                raise ValueError(f"{sid_key}: station_id {station_id!r} not in stations.parquet")
            if station_id not in rep_map:
                raise ValueError(f"{sid_key}: station_id {station_id!r} has no representative in membership.parquet")
            entity_id = rep_map[station_id]

        accepted = bool(rec["accepted"])
        open_ok = bool(rec["open_redistribution_ok"])
        third_party = bool(rec["third_party_flag"])
        event_year = int(rec["event_year"]) if rec["event_year"] is not None else None

        if accepted:
            if not open_ok or third_party:
                raise AssertionError(f"{sid_key}: accepted row must be open_redistribution_ok=True and non-third-party")
            if station_id is None or entity_id is None:
                raise AssertionError(f"{sid_key}: accepted row must have valid station_id and entity_id")
            if event_year is None or not (1716 <= event_year <= 1980):
                raise AssertionError(f"{sid_key}: accepted event_year {event_year} out of plausible range")
            pair = (station_id, et)
            if pair in seen_accepted_pairs:
                raise AssertionError(f"{sid_key}: duplicate accepted (station_id, event_type) = {pair}")
            seen_accepted_pairs.add(pair)
            if pair in existing["claim_station_types"]:
                raise AssertionError(f"{sid_key}: overlaps existing 42 event_claims pair {pair}")
            if pair in existing["projected_station_types"]:
                raise AssertionError(f"{sid_key}: overlaps existing projected release pair {pair}")
            if (station_id, et, event_year) in existing["claim_triples"]:
                raise AssertionError(f"{sid_key}: overlaps existing claim triple {(station_id, et, event_year)}")
            if rec["source"] == "uscg_historian_wayback":
                _verify_uscg_clean(raw_abs, anchors[0], sid_key)

        rows.append(
            {
                "station_id": station_id,
                "entity_id": entity_id,
                "event_type": et,
                "event_year": event_year,
                "source": rec["source"],
                "source_id": sid_key,
                "source_url": rec["source_url"],
                "license": rec["license"],
                "evidence_sha256": ev_sha,
                "raw_sha256": raw_sha,
                "evidence": evidence,
                "open_redistribution_ok": open_ok,
                "accepted": accepted,
                "reason": rec["reason"],
                "station_name": rec["station_name"],
                "state": rec["state"],
                "event_date_raw": rec["event_date_raw"],
                "optic_order": rec["optic_order"],
                "co_intervention_note": rec["co_intervention_note"],
                "match_basis": rec["match_basis"],
                "match_distance_m": float(rec["match_distance_m"]) if rec["match_distance_m"] is not None else None,
                "raw_path": raw_rel,
                "printed_page": rec["printed_page"],
                "pdf_page": int(rec["pdf_page"]) if rec["pdf_page"] is not None else None,
                "verification_method": mode,
                "third_party_flag": third_party,
                "review_note": rec["review_note"],
            }
        )

    df = pd.DataFrame(rows, columns=ALL_COLUMNS)
    # Sort deterministically: accepted first, then event_type, event_year, station_name, source_id
    df = df.sort_values(
        by=["accepted", "event_type", "event_year", "station_name", "source_id"],
        ascending=[False, True, True, True, True],
        na_position="last",
    ).reset_index(drop=True)

    # Enforce explicit nullable Arrow-friendly dtypes
    str_cols = [
        "station_id", "entity_id", "event_type", "source", "source_id", "source_url",
        "license", "evidence_sha256", "raw_sha256", "evidence", "reason",
        "station_name", "state", "event_date_raw", "optic_order",
        "co_intervention_note", "match_basis", "raw_path", "printed_page",
        "verification_method", "review_note",
    ]
    for c in str_cols:
        df[c] = df[c].astype("string")
    df["event_year"] = df["event_year"].astype("Int64")
    df["pdf_page"] = df["pdf_page"].astype("Int64")
    df["match_distance_m"] = df["match_distance_m"].astype("float64")
    df["open_redistribution_ok"] = df["open_redistribution_ok"].astype("bool")
    df["accepted"] = df["accepted"].astype("bool")
    df["third_party_flag"] = df["third_party_flag"].astype("bool")

    uscg_audit = audit_all_uscg_pages()
    return df, raw_hash_cache, uscg_audit


def main() -> None:
    PROC_USDATES.mkdir(parents=True, exist_ok=True)
    df, raw_hash_cache, uscg_audit = build_events_dataframe()

    out_parquet = PROC_USDATES / "events.parquet"
    df.to_parquet(out_parquet, index=False)
    parquet_sha = sha256_file(out_parquet)

    acc = df[df["accepted"]]
    quar = df[~df["accepted"]]
    raw_bytes = _dir_size_bytes(RAW_USDATES)
    if raw_bytes >= MAX_NEW_DOWNLOAD_BYTES:
        raise AssertionError(f"data/raw/usdates exceeds 350 MB cap: {raw_bytes}")

    # Load blocked probes from fetch_manifest.json if present
    blocked_probes = []
    fm_path = RAW_USDATES / "fetch_manifest.json"
    if fm_path.exists():
        blocked_probes = json.loads(fm_path.read_text()).get("blocked_probes", [])

    # Baseline counts (read-only)
    stations, _, event_claims, chronicle_proj = load_release_reference()
    us_st = stations[stations["country"].isin(["US", "PR", "VI", "GU", "AS", "MP", "UM"])]
    baseline = {
        "us_territory_stations": int(len(us_st)),
        "us_only_stations": int((stations["country"] == "US").sum()),
        "release_event_claims_rows": int(len(event_claims)),
        "chronicle_projection_rows": int(len(chronicle_proj)),
        "release_stations_with_year_first_lit": int(us_st["year_first_lit"].notna().sum()),
        "release_stations_with_year_fresnel_upgrade": int(us_st["year_fresnel_upgrade"].notna().sum()),
    }

    summary = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "events_parquet": str(out_parquet.relative_to(ROOT)),
        "events_parquet_sha256": parquet_sha,
        "events_parquet_bytes": out_parquet.stat().st_size,
        "new_raw_downloads_bytes": raw_bytes,
        "new_raw_downloads_mb": round(raw_bytes / (1024 * 1024), 2),
        "new_raw_downloads_cap_mb": 350.0,
        "baseline_release": baseline,
        "counts": {
            "total_rows": int(len(df)),
            "accepted_rows": int(len(acc)),
            "quarantined_rows": int(len(quar)),
            "accepted_unique_stations": int(acc["station_id"].nunique()),
            "accepted_by_event_type": {str(k): int(v) for k, v in acc["event_type"].value_counts().sort_index().items()},
            "quarantined_by_event_type": {str(k): int(v) for k, v in quar["event_type"].value_counts().sort_index().items()},
            "accepted_by_source": {str(k): int(v) for k, v in acc["source"].value_counts().sort_index().items()},
            "quarantined_by_source": {str(k): int(v) for k, v in quar["source"].value_counts().sort_index().items()},
            "accepted_by_verification_method": {str(k): int(v) for k, v in acc["verification_method"].value_counts().sort_index().items()},
            "accepted_by_state": {str(k): int(v) for k, v in acc["state"].value_counts().sort_index().items()},
            "quarantined_by_reason": dict(sorted(Counter(quar["reason"].tolist()).items())),
            "quarantined_third_party_rows": int(quar["third_party_flag"].sum()),
            "open_redistribution_ok_true": int(df["open_redistribution_ok"].sum()),
            "open_redistribution_ok_false": int((~df["open_redistribution_ok"]).sum()),
            "accepted_year_min": int(acc["event_year"].min()),
            "accepted_year_max": int(acc["event_year"].max()),
        },
        "uscg_historian_rights_audit": {
            "total_uscg_html_pages": uscg_audit["total_uscg_html_pages"],
            "page_wide_third_party_count": len(uscg_audit["page_wide_third_party_pages"]),
            "page_wide_third_party_pages": uscg_audit["page_wide_third_party_pages"],
            "mixed_entry_level_count": len(uscg_audit["mixed_entry_level_pages"]),
            "mixed_entry_level_pages": uscg_audit["mixed_entry_level_pages"],
            "clean_no_text_credit_count": len(uscg_audit["clean_no_text_credit_pages"]),
            "clean_no_text_credit_pages": uscg_audit["clean_no_text_credit_pages"],
            "approx_total_hr_blocks": uscg_audit["approx_total_blocks"],
            "approx_blocks_with_entry_credit": uscg_audit["approx_blocks_with_entry_credit"],
            "legacy_uscg_claim_count": uscg_audit["legacy_uscg_claim_count"],
            "legacy_uscg_claim_counts": uscg_audit["legacy_uscg_claim_counts"],
            "legacy_uscg_claims": uscg_audit["legacy_uscg_claims"],
        },
        "blocked_probes": blocked_probes,
    }

    summary_path = PROC_USDATES / "summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    manifest = {
        "generated_utc": summary["generated_utc"],
        "outputs": {
            str(out_parquet.relative_to(ROOT)): {
                "sha256": parquet_sha,
                "bytes": out_parquet.stat().st_size,
            },
            str(summary_path.relative_to(ROOT)): {
                "sha256": sha256_file(summary_path),
                "bytes": summary_path.stat().st_size,
            },
        },
        "referenced_raw_inputs": {
            rel: {
                "sha256": sha,
                "bytes": (ROOT / rel).stat().st_size,
            }
            for rel, sha in sorted(raw_hash_cache.items())
        },
    }
    manifest_path = PROC_USDATES / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"Wrote {out_parquet} ({len(df)} rows: {len(acc)} accepted, {len(quar)} quarantined)")
    print(f"  accepted by event_type: {summary['counts']['accepted_by_event_type']}")
    print(f"  accepted by source:     {summary['counts']['accepted_by_source']}")
    print(f"  accepted by verify:     {summary['counts']['accepted_by_verification_method']}")
    print(f"  accepted unique stations: {summary['counts']['accepted_unique_stations']}")
    print(f"  USCG legacy audit (30): {summary['uscg_historian_rights_audit']['legacy_uscg_claim_counts']}")
    print(f"  new raw downloads:      {summary['new_raw_downloads_mb']} MB / 350.0 MB")
    print(f"  events.parquet sha256:  {parquet_sha}")


if __name__ == "__main__":
    main()
