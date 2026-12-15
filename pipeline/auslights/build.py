"""Build verified data/processed/auslights/events.parquet, events_audit.csv, and summary.json.

Strictly enforces:
  - Raw SHA-256 hash-lock for every cited document (no silent drift).
  - Verbatim substring check of `evidence` (modulo whitespace normalization) against
    the referenced document page.
  - Zero accepted rows (and zero cited prose) from non-permissive documents.
  - Strict (station_id, entity_id) verification against reference_040/global/stations.parquet
    and membership.parquet (read-only).
  - Deterministic atomic writes under data/processed/auslights/ only.
"""

from __future__ import annotations

import json
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .audit_data import AUDIT_ENTRIES, EXPECTED_RAW_SHA256
from .common import (
    MAX_RAW_BYTES,
    PROC_DIR,
    RAW_DIR,
    ROOT,
    dir_size_bytes,
    normalize_whitespace,
    sha256_file,
    sha256_text,
    write_json_atomic,
)
from .extract import load_all_documents
from .match import ReleaseIndex, haversine_km

VALID_EVENT_TYPES = {"first_lit", "fresnel_conversion"}


def _write_parquet_atomic(path: Path, df: pd.DataFrame, schema: pa.Schema) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pandas(df, schema=schema, preserve_index=False, safe=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.part")
    pq.write_table(table, tmp, compression="zstd")
    tmp.replace(path)


EVENTS_SCHEMA = pa.schema(
    [
        # Required core columns (exact names from task spec)
        ("station_id", pa.string()),
        ("entity_id", pa.string()),
        ("event_type", pa.string()),
        ("event_year", pa.int16()),
        ("source", pa.string()),
        ("source_id", pa.string()),
        ("source_url", pa.string()),
        ("license", pa.string()),
        ("evidence_sha256", pa.string()),
        ("raw_sha256", pa.string()),
        ("evidence", pa.string()),  # local-only verbatim excerpt
        ("open_redistribution_ok", pa.bool_()),
        ("accepted", pa.bool_()),
        ("reason", pa.string()),
        # Extra audit & provenance columns
        ("claim_id", pa.string()),
        ("event_date", pa.string()),
        ("station_name", pa.string()),
        ("matched_name", pa.string()),
        ("state", pa.string()),
        ("page_num", pa.int32()),
        ("doc_lat", pa.float64()),
        ("doc_lon", pa.float64()),
        ("distance_km", pa.float64()),
        ("match_method", pa.string()),
        ("is_subject_record", pa.bool_()),
        ("episode_verified", pa.bool_()),
        ("identity_status", pa.string()),
        ("candidate_station_ids", pa.string()),
        ("lens_from", pa.string()),
        ("lens_to", pa.string()),
        ("fresnel_order", pa.string()),
        ("co_interventions", pa.string()),
        ("raw_file", pa.string()),
        ("release_p571", pa.int16()),
        ("p571_comparison", pa.string()),
        ("notes", pa.string()),
    ]
)


def build_events() -> dict[str, Any]:
    docs_list = load_all_documents()
    docs = {d["doc_id"]: d for d in docs_list}
    rel = ReleaseIndex()

    seen_claim_ids: set[str] = set()
    rows: list[dict[str, Any]] = []

    for entry in AUDIT_ENTRIES:
        if entry.claim_id in seen_claim_ids:
            raise ValueError(f"Duplicate claim_id: {entry.claim_id}")
        seen_claim_ids.add(entry.claim_id)

        if entry.event_type not in VALID_EVENT_TYPES:
            raise ValueError(f"Invalid event_type for {entry.claim_id}: {entry.event_type}")

        if entry.doc_id not in docs:
            raise KeyError(f"doc_id not loaded for {entry.claim_id}: {entry.doc_id}")
        doc = docs[entry.doc_id]

        # Strict prohibition on citing or copying prose from non-permissive documents.
        if not bool(doc.get("open_redistribution_ok")):
            raise ValueError(
                f"Audit entry {entry.claim_id} references non-permissive doc {entry.doc_id} "
                f"({doc.get('license')}); prose reproduction is forbidden."
            )

        # Verify raw file SHA-256 against lock table (must be full 64-hex digest).
        expected_sha = EXPECTED_RAW_SHA256.get(entry.doc_id, "")
        if len(expected_sha) != 64:
            raise ValueError(
                f"EXPECTED_RAW_SHA256[{entry.doc_id!r}] must be a full 64-hex SHA-256 "
                f"(got {expected_sha!r}; actual is {doc['raw_sha256']})"
            )
        actual_sha = sha256_file(ROOT / doc["raw_path"])
        if actual_sha != expected_sha or actual_sha != doc["raw_sha256"]:
            raise ValueError(
                f"SHA-256 drift on {entry.doc_id} ({doc['raw_path']}): "
                f"expected={expected_sha}, actual={actual_sha}"
            )

        # Verify verbatim evidence substring exists on the cited page.
        pages = doc["pages"]
        if entry.page_num < 1 or entry.page_num > len(pages):
            raise IndexError(
                f"page_num {entry.page_num} out of range (1..{len(pages)}) for {entry.claim_id}"
            )
        page_flat = normalize_whitespace(pages[entry.page_num - 1])
        ev_flat = normalize_whitespace(entry.evidence)
        if not ev_flat:
            raise ValueError(f"Empty evidence for {entry.claim_id}")
        if ev_flat not in page_flat:
            raise ValueError(
                f"Verbatim evidence mismatch for {entry.claim_id} on {entry.doc_id} p.{entry.page_num}:\n"
                f"  needle: {ev_flat!r}"
            )

        # Semantic / policy consistency checks.
        if entry.accepted:
            if not entry.is_subject_record:
                raise ValueError(f"Accepted row {entry.claim_id} must be a subject record")
            if not entry.episode_verified:
                raise ValueError(f"Accepted row {entry.claim_id} must have episode_verified=True")
            if not entry.station_id or not entry.entity_id:
                raise ValueError(f"Accepted row {entry.claim_id} must have station_id and entity_id")

        if (entry.station_id is None) != (entry.entity_id is None):
            raise ValueError(
                f"station_id and entity_id must both be null or both set ({entry.claim_id})"
            )

        # Verify release station pair if populated.
        matched_name: str | None = None
        release_p571: int | None = None
        p571_cmp = "na_unmatched"
        st_lat: float | None = None
        st_lon: float | None = None
        if entry.station_id is not None and entry.entity_id is not None:
            rec = rel.verify_pair(
                entry.station_id,
                entry.entity_id,
                require_clean_for_accept=entry.accepted,
            )
            matched_name = rec.name
            release_p571 = rec.p571
            st_lat, st_lon = rec.lat, rec.lon
            if entry.event_type != "first_lit":
                p571_cmp = "na_not_first_lit"
            elif release_p571 is None:
                p571_cmp = "p571_missing"
            elif release_p571 == entry.event_year:
                p571_cmp = "match"
            else:
                p571_cmp = "mismatch"
        elif entry.candidate_station_ids:
            # Verify every listed candidate station_id actually exists in stations.parquet.
            for cid in entry.candidate_station_ids.split("|"):
                rel.get(cid)

        # Reference coordinates: doc's own coordinates, or AMSA ATON cache when doc lacks coords.
        ref_lat = doc.get("lat")
        ref_lon = doc.get("lon")
        if (ref_lat is None or ref_lon is None) and entry.aton_code:
            aton = rel.aton_by_code.get(entry.aton_code.upper())
            if aton is None:
                raise KeyError(f"AMSA ATON code not found: {entry.aton_code} ({entry.claim_id})")
            ref_lat, ref_lon = aton["lat"], aton["lon"]

        dist_km: float | None = None
        if ref_lat is not None and ref_lon is not None and st_lat is not None and st_lon is not None:
            dist_km = round(haversine_km(float(ref_lat), float(ref_lon), st_lat, st_lon), 3)

        rows.append(
            {
                "station_id": entry.station_id,
                "entity_id": entry.entity_id,
                "event_type": entry.event_type,
                "event_year": int(entry.event_year),
                "source": doc["source"],
                "source_id": str(doc["source_id"]),
                "source_url": doc["source_url"],
                "license": doc["license"],
                "evidence_sha256": sha256_text(ev_flat),
                "raw_sha256": actual_sha,
                "evidence": ev_flat,
                "open_redistribution_ok": True,
                "accepted": bool(entry.accepted),
                "reason": entry.reason,
                "claim_id": entry.claim_id,
                "event_date": entry.event_date,
                "station_name": entry.station_name,
                "matched_name": matched_name,
                "state": entry.state,
                "page_num": int(entry.page_num),
                "doc_lat": float(ref_lat) if ref_lat is not None else None,
                "doc_lon": float(ref_lon) if ref_lon is not None else None,
                "distance_km": dist_km,
                "match_method": entry.match_method,
                "is_subject_record": bool(entry.is_subject_record),
                "episode_verified": bool(entry.episode_verified),
                "identity_status": entry.identity_status,
                "candidate_station_ids": entry.candidate_station_ids,
                "lens_from": entry.lens_from,
                "lens_to": entry.lens_to,
                "fresnel_order": entry.fresnel_order,
                "co_interventions": entry.co_interventions,
                "raw_file": doc["raw_path"],
                "release_p571": release_p571,
                "p571_comparison": p571_cmp,
                "notes": entry.notes,
            }
        )

    df = pd.DataFrame(rows)
    df["event_year"] = df["event_year"].astype("Int16")
    df["page_num"] = df["page_num"].astype("Int32")
    df["release_p571"] = df["release_p571"].astype("Int16")
    df["open_redistribution_ok"] = df["open_redistribution_ok"].astype(bool)
    df["accepted"] = df["accepted"].astype(bool)
    df["is_subject_record"] = df["is_subject_record"].astype(bool)
    df["episode_verified"] = df["episode_verified"].astype(bool)

    # Cross-row invariants on accepted rows.
    acc = df[df["accepted"]]
    fl_by_station = acc[acc["event_type"] == "first_lit"].groupby("station_id")["event_year"].nunique()
    if (fl_by_station > 1).any():
        bad = fl_by_station[fl_by_station > 1].to_dict()
        raise ValueError(f"Conflicting accepted first_lit years for same station: {bad}")
    fc_by_station = acc[acc["event_type"] == "fresnel_conversion"].groupby("station_id")["event_year"].min()
    fl_min = acc[acc["event_type"] == "first_lit"].groupby("station_id")["event_year"].min()
    for sid in set(fc_by_station.index) & set(fl_min.index):
        if int(fl_min[sid]) >= int(fc_by_station[sid]):
            raise ValueError(
                f"Invariant violated for {sid}: first_lit ({fl_min[sid]}) >= fresnel_conversion ({fc_by_station[sid]})"
            )

    parquet_path = PROC_DIR / "events.parquet"
    csv_path = PROC_DIR / "events_audit.csv"
    _write_parquet_atomic(parquet_path, df, EVENTS_SCHEMA)
    tmp_csv = csv_path.with_name(f"{csv_path.name}.{os.getpid()}.part")
    df.to_csv(tmp_csv, index=False)
    tmp_csv.replace(csv_path)

    raw_bytes = dir_size_bytes(RAW_DIR)
    restricted_docs = [
        {
            "doc_id": d["doc_id"],
            "source": d["source"],
            "source_id": d["source_id"],
            "title": d["title"],
            "raw_file": d["raw_path"],
            "raw_sha256": d["raw_sha256"],
            "license": d["license"],
            "open_redistribution_ok": False,
        }
        for d in docs_list
        if not d.get("open_redistribution_ok")
    ]

    acc_fl = acc[acc["event_type"] == "first_lit"]
    acc_fc = acc[acc["event_type"] == "fresnel_conversion"]
    iso_verified = df[(~df["accepted"]) & df["episode_verified"]]

    summary: dict[str, Any] = {
        "built_utc": datetime.now(timezone.utc).isoformat(),
        "raw_dir_bytes": raw_bytes,
        "raw_dir_mib": round(raw_bytes / (1024 * 1024), 3),
        "raw_dir_mb_decimal": round(raw_bytes / 1_000_000, 3),
        "hard_cap_bytes": MAX_RAW_BYTES,
        "under_450mb_limit": raw_bytes < 450_000_000,
        "documents_indexed": len(docs_list),
        "documents_by_source": dict(sorted(Counter(d["source"] for d in docs_list).items())),
        "documents_permissive": sum(1 for d in docs_list if d.get("open_redistribution_ok")),
        "documents_restricted_excluded": restricted_docs,
        "release_context": rel.au_summary(),
        "events_parquet": {
            "path": str(parquet_path.relative_to(ROOT)),
            "bytes": parquet_path.stat().st_size,
            "sha256": sha256_file(parquet_path),
            "total_rows": int(len(df)),
            "columns": list(df.columns),
        },
        "counts": {
            "total_rows": int(len(df)),
            "accepted_total": int(len(acc)),
            "accepted_first_lit_rows": int(len(acc_fl)),
            "accepted_first_lit_unique_stations": int(acc_fl["station_id"].nunique()),
            "accepted_fresnel_conversion_rows": int(len(acc_fc)),
            "accepted_fresnel_conversion_unique_stations": int(acc_fc["station_id"].nunique()),
            "rejected_or_isolated_total": int((~df["accepted"]).sum()),
            "isolated_episode_verified_identity_blocked": int(len(iso_verified)),
            "by_event_type_and_accepted": {
                f"{et}|accepted={bool(ac)}": int(cnt)
                for (et, ac), cnt in sorted(df.groupby(["event_type", "accepted"]).size().items())
            },
            "by_source_and_accepted": {
                f"{src}|accepted={bool(ac)}": int(cnt)
                for (src, ac), cnt in sorted(df.groupby(["source", "accepted"]).size().items())
            },
            "by_reason": dict(sorted(Counter(df["reason"]).items(), key=lambda kv: (-kv[1], kv[0]))),
            "accepted_first_lit_p571_comparison_unique_stations": dict(
                sorted(
                    Counter(
                        acc_fl.drop_duplicates("station_id")["p571_comparison"]
                    ).items()
                )
            ),
            "accepted_first_lit_by_state_unique_stations": dict(
                sorted(Counter(acc_fl.drop_duplicates("station_id")["state"]).items())
            ),
        },
        "accepted_rows": [
            {
                "claim_id": str(r["claim_id"]),
                "station_id": str(r["station_id"]),
                "entity_id": str(r["entity_id"]),
                "station_name": str(r["station_name"]),
                "matched_name": None if pd.isna(r["matched_name"]) else str(r["matched_name"]),
                "state": str(r["state"]),
                "event_type": str(r["event_type"]),
                "event_year": int(r["event_year"]),
                "event_date": None if pd.isna(r["event_date"]) else str(r["event_date"]),
                "source": str(r["source"]),
                "source_id": str(r["source_id"]),
                "page_num": int(r["page_num"]),
                "distance_km": None if pd.isna(r["distance_km"]) else float(r["distance_km"]),
                "match_method": str(r["match_method"]),
                "release_p571": None if pd.isna(r["release_p571"]) else int(r["release_p571"]),
                "p571_comparison": str(r["p571_comparison"]),
                "co_interventions": None if pd.isna(r["co_interventions"]) else str(r["co_interventions"]),
            }
            for _, r in acc.iterrows()
        ],
        "isolated_episode_verified_rows": [
            {
                "claim_id": str(r["claim_id"]),
                "station_name": str(r["station_name"]),
                "state": str(r["state"]),
                "event_type": str(r["event_type"]),
                "event_year": int(r["event_year"]),
                "event_date": None if pd.isna(r["event_date"]) else str(r["event_date"]),
                "source": str(r["source"]),
                "source_id": str(r["source_id"]),
                "page_num": int(r["page_num"]),
                "candidate_station_ids": None if pd.isna(r["candidate_station_ids"]) else str(r["candidate_station_ids"]),
                "identity_status": str(r["identity_status"]),
                "reason": str(r["reason"]),
            }
            for _, r in iso_verified.iterrows()
        ],
    }

    write_json_atomic(PROC_DIR / "summary.json", summary)
    return summary


if __name__ == "__main__":
    out = build_events()
    print(json.dumps({k: out[k] for k in ("raw_dir_bytes", "raw_dir_mib", "documents_indexed", "events_parquet", "counts")}, indent=2))
