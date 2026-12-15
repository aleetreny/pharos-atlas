"""Build deterministic, verified album_local complement artifacts from release 0.5.6."""

from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .common import (
    ADMITTED_DECISIONS,
    ALBUM_LOCAL_VERSION,
    ATTRIBUTION_COLS,
    COMMONS_P18,
    COMMONS_P373,
    DECISION_CODES,
    LINK_STATUS_CODES,
    MAX_CAMERA_GAP_M,
    PHOTO_EXTRA_DIR,
    PHOTO_OPTIONS_FIELDS,
    PKG,
    PROC_OUT,
    RELEASE,
    ROOT,
    SCHEMA_VERSION,
    SUBJECT_NOTES,
    THUMBS,
    VALIDATION,
    VALIDATION_FILES_USED,
    VISUAL_REASON_CODES,
    all_vetoed_thumb_sha256s,
    geodesic_m,
    license_ok,
    license_ok_series,
    load_atlas_extra_exclusions,
    load_cached_commons_coordinates,
    load_frozen_exclusions,
    load_prior_vetoes,
    load_recovery_057_sha1s,
    load_release_tables,
    load_thumb_meta,
    load_wikidata_categories,
    read_csv_no_na,
    sha256_file,
    verify_release_anchors,
    web_credit_ok_row,
    web_url,
    write_json_atomic,
)

RELEASE_VERSION = "0.5.6"

ELIGIBLE_LINK_STATUSES = (
    "p18_direct_verified",
    "p18_direct_generic_title",
    "p373_title_corroborated",
)
AMBIGUOUS_LINK_STATUSES = (
    "p18_direct_mismatch_or_risk",
    "p373_ambiguous_identity",
)
DECISION_RANK = {"exterior": 0, "context": 1, "archive": 2}
LINK_RANK = {
    "p18_direct_verified": 0,
    "p18_direct_generic_title": 1,
    "p373_title_corroborated": 2,
}

BROAD_P373_RE = re.compile(
    r"^(lighthouses|lights|beacons|phares|faros|faróis|fari|leuchttürme|leuchtfeuer|"
    r"fyrtårn|majakat|latarnie|маяки|svjetionici|φάροι)\s+"
    r"(in|of|de|del|della|des|du|en|i|na|im|am|on|at)\b",
    re.IGNORECASE,
)

AVAILABLE_SCHEMA = pa.schema(
    [
        ("station_id", pa.string()),
        ("qid", pa.string()),
        ("origin", pa.string()),
        ("sha1", pa.string()),
        ("thumb_sha256", pa.string()),
        ("requested_title", pa.string()),
        ("title", pa.string()),
        ("descriptionurl", pa.string()),
        ("url", pa.string()),
        ("thumburl", pa.string()),
        ("mime", pa.string()),
        ("width", pa.int64()),
        ("height", pa.int64()),
        ("DateTimeOriginal", pa.string()),
        ("Credit", pa.string()),
        ("Artist", pa.string()),
        ("LicenseShortName", pa.string()),
        ("UsageTerms", pa.string()),
        ("LicenseUrl", pa.string()),
        ("Copyrighted", pa.string()),
        ("Restrictions", pa.string()),
        ("Attribution", pa.string()),
        ("decision", pa.string()),
        ("reviewer", pa.string()),
        ("previously_queued", pa.bool_()),
        ("link_status", pa.string()),
        ("link_note", pa.string()),
        ("subject_note", pa.string()),
        ("camera_gap_m", pa.float64()),
        ("cohort", pa.string()),
        ("review_id", pa.string()),
        ("is_hero", pa.bool_()),
        ("human_validated", pa.bool_()),
        ("fallback_p18", pa.bool_()),
        ("identity_confirmed", pa.bool_()),
    ]
)

assert [f.name for f in AVAILABLE_SCHEMA] == PHOTO_OPTIONS_FIELDS

# Inline image bytes opened during the offline AI visual review session (for transparency).
REVIEW_BUDGET_RECORD = {
    "prior_session_p001_p600_preserved": 600,
    "compact_contact_sheets_count": 31,
    "compact_contact_sheets_images": 755,
    "compact_contact_sheets_cell_px": 180,
    "compact_contact_sheets_jpeg_quality": 65,
    "compact_contact_sheets_bytes": 3764668,
    "zoom_sheets_count": 14,
    "zoom_sheets_images": 210,
    "zoom_sheets_cell_px": 320,
    "zoom_sheets_jpeg_quality": 62,
    "zoom_sheets_bytes": 2688217,
    "total_inline_raw_bytes": 6452885,
    "original_300px_sheets_opened": 0,
    "post_audit_reclassifications": {
        "P757": "archive/vintage_photo -> reject/reject_illustration_or_stamp (1879 print, not photograph)",
        "C293": "archive/vintage_photo -> context/monochrome_modern (2018-08-04 Own work modern monochrome)",
    },
}


def _write_parquet_atomic(
    df: pd.DataFrame, path: Path, schema: pa.Schema | None = None
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    table = pa.Table.from_pandas(df, schema=schema, preserve_index=False)
    pq.write_table(
        table, tmp, compression="zstd", compression_level=6, use_dictionary=True
    )
    tmp.replace(path)


def _write_text_atomic(text: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _parse_bool_col(series: pd.Series, name: str) -> pd.Series:
    mapping = {"True": True, "False": False}
    if not series.isin(mapping).all():
        bad = sorted(set(series) - set(mapping))
        raise ValueError(f"Non-boolean values in {name}: {bad[:10]}")
    return series.map(mapping).astype(bool)


def _pct(num: int, den: int) -> float:
    return round(100.0 * num / den, 4) if den else 0.0


def _build_atlas_credit_case_ok(row: dict[str, Any]) -> bool:
    """Enforce exact case-sensitive LicenseUrl check from web/tools/build_atlas.py."""
    if not web_credit_ok_row(row):
        return False
    lic = str(row.get("LicenseShortName") or "").strip()
    lurl = web_url(row.get("LicenseUrl"))
    if not lurl and lic not in ("CC0", "Public domain"):
        return False
    w = row.get("width")
    h = row.get("height")
    return not (
        w is None or h is None or pd.isna(w) or pd.isna(h) or int(w) <= 0 or int(h) <= 0
    )


def _verify_commons_single_qid(sha1_to_qid: dict[str, str]) -> None:
    cols = ["sha1", "qid"]
    c18 = pd.read_parquet(COMMONS_P18, columns=cols)
    c373 = pd.read_parquet(COMMONS_P373, columns=cols)
    target = set(sha1_to_qid)
    c_all = pd.concat(
        [c18[c18.sha1.isin(target)], c373[c373.sha1.isin(target)]],
        ignore_index=True,
    )
    missing = target - set(c_all.sha1)
    if missing:
        raise ValueError(
            f"Queued sha1 missing from commons+commons_p373: {sorted(missing)[:5]}"
        )
    for sha1, grp in c_all.groupby("sha1", sort=False):
        qids = set(grp.qid.astype(str))
        if len(qids) != 1 or next(iter(qids)) != sha1_to_qid[sha1]:
            raise ValueError(
                f"QID mismatch/multi-QID for {sha1}: {qids} vs {sha1_to_qid[sha1]}"
            )


def _spatial_neighbors(
    df_a: pd.DataFrame, df_b: pd.DataFrame, *, same: bool, thresh_m: float
) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    if df_a.empty or df_b.empty:
        return hits
    la = np.radians(df_a["lat"].to_numpy(float))
    loa = np.radians(df_a["lon"].to_numpy(float))
    lb = np.radians(df_b["lat"].to_numpy(float))
    lob = np.radians(df_b["lon"].to_numpy(float))
    a_ids = df_a["station_id"].tolist()
    b_ids = df_b["station_id"].tolist()
    a_names = df_a["name"].fillna("").astype(str).tolist()
    b_names = df_b["name"].fillna("").astype(str).tolist()
    a_lat = df_a["lat"].to_numpy(float)
    a_lon = df_a["lon"].to_numpy(float)
    b_lat = df_b["lat"].to_numpy(float)
    b_lon = df_b["lon"].to_numpy(float)
    for i in range(len(df_a)):
        dlat = np.abs(lb - la[i]) * 6371000.0
        dlon = np.abs(lob - loa[i]) * 6371000.0 * max(0.05, math.cos(la[i]))
        cand = np.where((dlat <= thresh_m * 1.5) & (dlon <= thresh_m * 1.5))[0]
        for j in cand:
            if same and j <= i:
                continue
            if a_ids[i] == b_ids[j]:
                continue
            dist = geodesic_m(a_lon[i], a_lat[i], b_lon[j], b_lat[j])
            if dist <= thresh_m:
                hits.append(
                    {
                        "distance_m": round(float(dist), 1),
                        "station_id": a_ids[i],
                        "station_name": a_names[i],
                        "other_station_id": b_ids[j],
                        "other_station_name": b_names[j],
                    }
                )
    hits.sort(key=lambda x: (x["distance_m"], x["station_id"], x["other_station_id"]))
    return hits


def _nullable_str(val: Any) -> str | None:
    if val is None or (isinstance(val, float) and pd.isna(val)) or pd.isna(val):
        return None
    return str(val)


def _build_notice(summary: dict[str, Any]) -> str:
    pub = summary["published_counts"]
    by_dec = pub["available_by_decision"]
    by_orig = pub["available_by_origin"]
    return (
        f"PharosAtlas album_local (v{ALBUM_LOCAL_VERSION}) — offline visual rescue overlay for release {RELEASE_VERSION}.\n"
        "NOT FOR NAVIGATION. NOT STRICT HEROES. NOT HUMAN-VALIDATED.\n\n"
        "1. Role and limits:\n"
        f"   - available.parquet ({pub['available_rows']} unique stations: "
        f"exterior={by_dec.get('exterior', 0)}, context={by_dec.get('context', 0)}, "
        f"archive={by_dec.get('archive', 0)}; P18={by_orig.get('P18', 0)}, P373={by_orig.get('P373', 0)}) "
        "is an optional visual complement only\n"
        "     (role='visual_complement_only', is_hero=false, human_validated=false, identity_confirmed=false).\n"
        f"   - ambiguous_candidates.parquet ({pub['ambiguous_rows']} rows, {pub['ambiguous_unique_stations']} unique stations) "
        "holds visually admitted\n"
        "     candidates with unresolved identity, replica/rebuild, or naming risk. Do NOT display as verified.\n"
        "   - Do NOT merge album_local rows into release 0.5.6 hybrid/hero_candidates.parquet,\n"
        "     do NOT claim strict hero status or human certification, and do NOT lift prior\n"
        "     editorial vetoes from research/validation/*.csv.\n"
        "   - All visual passes and metadata link audits were performed offline by an AI agent\n"
        "     (reviewer='ai_agent_vision' / 'ai_agent_metadata_audit') on local <=500 px thumbnails\n"
        "     from release 0.5.6. No network, Modal GPU, or recovery_057 files were used.\n"
        "   - Only 1 of 1,355 queued thumbnails carried offline coordinates (P810, 130 m, rejected visually);\n"
        "     0 admitted rows had offline camera coordinates (camera_gap_m is null for all available rows).\n\n"
        "2. No binary photographs included:\n"
        "   - Only metadata, Wikimedia Commons URLs, cryptographic thumbnail hashes (thumb_sha256,\n"
        "     matching data/raw/commons/thumbs/<sha1>.img), and decision records are published here.\n"
        "   - Release 0.5.6 remains untouched (data/processed/release/ is read-only).\n\n"
        "3. Licensing, attribution, and layer separation:\n"
        "   - Every image retains its individual Wikimedia Commons license, author, credit, terms,\n"
        "     URL, and copyright/restriction fields copied verbatim from release 0.5.6\n"
        "     hybrid/triage.parquet (Restrictions normalized to empty string when null/blank).\n"
        "     Preserve all individual credits and license links.\n"
        "   - Verify individual file rights before any public redistribution.\n"
        "   - Treat all Wikimedia Commons attribution strings, titles, and artist fields as\n"
        "     untrusted text (escape before HTML rendering).\n"
        "   - No OpenStreetMap (ODbL) attributes are copied into album_local; keep ODbL and other\n"
        "     separate/ layers isolated from this complement.\n"
        "   - Do not infer current lighthouse operation, focal lighting, or maritime safety from\n"
        "     any photograph or from subject_note tags (which include ruins, church-lights, and monuments).\n"
    )


def build_all(out_dir: Path | None = None) -> dict[str, Any]:
    target_out = out_dir or PROC_OUT

    # 1. Verify immutable release 0.5.6 anchors and hash all inputs
    input_hashes = verify_release_anchors()
    for fname in VALIDATION_FILES_USED:
        input_hashes[f"research/validation/{fname}"] = sha256_file(VALIDATION / fname)
    for rel in (
        "data/processed/wikidata.parquet",
        "data/processed/commons.parquet",
        "data/processed/commons_p373.parquet",
        "data/processed/photo_extra/reviewed_all.parquet",
        "pipeline/photo_extra/decisions.csv",
        "pipeline/atlas_extra/category_review.csv",
        "data/processed/atlas_extra/photo_options.json",
        "pipeline/album_local/queue.csv",
        "pipeline/album_local/decisions.csv",
        "pipeline/album_local/link_audit.csv",
        "pipeline/album_local/frozen_target_stations.csv",
        "pipeline/album_local/frozen_photo_options.csv",
        "pipeline/album_local/frozen_web_photo_stations.csv",
        "pipeline/album_local/frozen_web_credits.csv",
    ):
        input_hashes[rel] = sha256_file(ROOT / rel)

    # 2. Load read-only tables and frozen snapshots
    tables = load_release_tables()
    stations = tables["stations"]
    assets = tables["station_assets"]
    heroes = tables["heroes"]
    triage = tables["triage"]
    shortlist = pd.read_parquet(RELEASE / "hybrid/shortlist.parquet")
    media_cov = json.loads((RELEASE / "hybrid/media_coverage.json").read_bytes())
    pe_all = pd.read_parquet(PHOTO_EXTRA_DIR / "reviewed_all.parquet")

    frozen = load_frozen_exclusions()
    ae_excl = load_atlas_extra_exclusions()
    prior = load_prior_vetoes()
    vetoed_sha1s = set(prior["veto_reasons"])
    vetoed_sha256s = all_vetoed_thumb_sha256s(vetoed_sha1s)
    prior_nod = prior["prior_nod_sources"]
    r57_sha1s = load_recovery_057_sha1s()

    q = read_csv_no_na(PKG / "queue.csv")
    dec = read_csv_no_na(PKG / "decisions.csv")
    la = read_csv_no_na(PKG / "link_audit.csv")

    # 3. Validate frozen CSV integrity and 1:1 linkage
    if len(q) != 1355:
        raise ValueError(f"Expected 1355 rows in queue.csv, got {len(q)}")
    if len(dec) != len(q):
        raise ValueError(
            f"decisions.csv length {len(dec)} != queue.csv length {len(q)}"
        )
    if (
        not q.review_id.is_unique
        or not q.sha1.is_unique
        or not q.thumb_sha256.is_unique
    ):
        raise ValueError("Duplicate review_id/sha1/thumb_sha256 in queue.csv")
    if set(dec.review_id) != set(q.review_id) or not dec.review_id.is_unique:
        raise ValueError("decisions.csv review_id set mismatch with queue.csv")

    dec_key_cols = [
        "review_id",
        "cohort",
        "station_id",
        "qid",
        "origin",
        "sha1",
        "thumb_sha256",
    ]
    chk = q[dec_key_cols].merge(
        dec, on="review_id", suffixes=("_q", "_d"), validate="1:1"
    )
    for col in dec_key_cols[1:]:
        if (chk[f"{col}_q"] != chk[f"{col}_d"]).any():
            raise ValueError(f"decisions.csv mismatch on column {col}")

    if not dec.decision.isin(DECISION_CODES).all():
        raise ValueError(
            f"Invalid decision values: {set(dec.decision) - set(DECISION_CODES)}"
        )
    if not dec.visual_reason.isin(VISUAL_REASON_CODES).all():
        raise ValueError(
            f"Invalid visual_reason values: {set(dec.visual_reason) - set(VISUAL_REASON_CODES)}"
        )
    if not dec.subject_note.isin(SUBJECT_NOTES).all():
        raise ValueError(
            f"Invalid subject_note values: {set(dec.subject_note) - set(SUBJECT_NOTES)}"
        )
    if not dec.pass1_code.isin({"E", "C", "A", "K", "R"}).all():
        raise ValueError("Invalid pass1_code in decisions.csv")
    zoom_bool = _parse_bool_col(dec.zoom_inspected, "zoom_inspected")
    if ((dec.pass1_code == "K") != zoom_bool).any():
        raise ValueError("zoom_inspected must be True iff pass1_code == 'K'")
    if not dec.loc[zoom_bool, "pass2_code"].isin({"E", "C", "A", "R"}).all():
        raise ValueError("Missing or invalid pass2_code for zoom_inspected=True rows")
    if (dec.loc[~zoom_bool, "pass2_code"] != "").any():
        raise ValueError("Unexpected pass2_code for zoom_inspected=False rows")
    if _parse_bool_col(dec.human_validated, "decisions.human_validated").any():
        raise ValueError("decisions.csv must have human_validated=False")
    if (dec.reviewer != "ai_agent_vision").any():
        raise ValueError("decisions.csv reviewer must be 'ai_agent_vision'")
    is_rej = dec.decision == "reject"
    if (dec.loc[is_rej, "subject_note"] != "").any():
        raise ValueError("Rejected rows must have empty subject_note")
    if (~dec.loc[is_rej, "visual_reason"].str.startswith("reject_")).any():
        raise ValueError("Rejected rows must have reject_* visual_reason")
    if dec.loc[~is_rej, "visual_reason"].str.startswith("reject_").any():
        raise ValueError("Admitted rows must not have reject_* visual_reason")

    admitted_rids = set(dec.loc[~is_rej, "review_id"])
    if not la.review_id.is_unique or set(la.review_id) != admitted_rids:
        raise ValueError("link_audit.csv must match admitted (non-reject) rows 1:1")
    la_chk = q[["review_id", "station_id", "qid", "sha1", "origin"]].merge(
        la, on="review_id", suffixes=("_q", "_l"), validate="1:1"
    )
    for col in ("station_id", "qid", "sha1", "origin"):
        if (la_chk[f"{col}_q"] != la_chk[f"{col}_l"]).any():
            raise ValueError(f"link_audit.csv mismatch on column {col}")
    if not la.link_status.isin(LINK_STATUS_CODES).all():
        raise ValueError(
            f"Invalid link_status: {set(la.link_status) - set(LINK_STATUS_CODES)}"
        )
    if (la.link_status == "not_evaluated_visual_reject").any():
        raise ValueError(
            "link_audit.csv contains not_evaluated_visual_reject on admitted row"
        )
    if (la.link_note.str.strip() == "").any():
        raise ValueError("Empty link_note in link_audit.csv")
    if _parse_bool_col(la.human_validated, "link_audit.human_validated").any():
        raise ValueError("link_audit.csv must have human_validated=False")
    if (la.reviewer != "ai_agent_metadata_audit").any():
        raise ValueError("link_audit.csv reviewer must be 'ai_agent_metadata_audit'")

    # 4. Enforce zero overlap with all exclusion registries and verify target universe
    st_cid = stations.set_index("station_id")["count_id"].to_dict()
    served_sids = (
        set(heroes.station_id)
        | set(shortlist.station_id)
        | frozen["web_photo_sids"]
        | frozen["photo_options_sids"]
    )
    served_cids = {st_cid[s] for s in served_sids if s in st_cid}

    hero_sha256s = {
        json.loads((THUMBS / f"{s}.img.meta.json").read_bytes())["sha256"]
        for s in heroes.sha1
        if (THUMBS / f"{s}.img.meta.json").exists()
    }
    excluded_sha1s = (
        vetoed_sha1s
        | r57_sha1s
        | set(heroes.sha1)
        | set(shortlist.sha1)
        | frozen["photo_options_sha1s"]
        | frozen["web_credit_sha1s"]
        | set(pe_all.sha1)
        | ae_excl["category_review_all_sha1s"]
        | ae_excl["distance_exclusion_sha1s"]
    )
    excluded_sha256s = (
        vetoed_sha256s
        | hero_sha256s
        | frozen["photo_options_sha256s"]
        | set(pe_all.thumb_sha256.dropna())
    )

    if not q.station_id.isin(frozen["target_sids"]).all():
        raise ValueError("Queue contains station_id outside frozen_target_stations.csv")
    if q.station_id.isin(served_sids).any():
        raise ValueError(
            "Queue overlaps served/hero/shortlist/photo_options station_id"
        )
    if q.sha1.isin(excluded_sha1s).any():
        raise ValueError("Queue overlaps vetoed/r57/served/reviewed sha1")
    if q.thumb_sha256.isin(excluded_sha256s).any():
        raise ValueError("Queue overlaps vetoed/served/reviewed thumb_sha256")

    # Cryptographically verify every local thumbnail against .img.meta.json and queue.csv
    verified_thumb_bytes = 0
    for r in q.itertuples():
        meta = load_thumb_meta(r.sha1)
        if meta["thumb_sha256"] != r.thumb_sha256:
            raise ValueError(f"thumb_sha256 mismatch for {r.review_id} ({r.sha1})")
        verified_thumb_bytes += int(meta["thumb_bytes"])

    # Verify single QID per sha1 in commons + commons_p373, and exclusive Wikidata P373
    _verify_commons_single_qid(dict(zip(q.sha1, q.qid)))
    qid_cats, shared_cats, qid_name = load_wikidata_categories()

    # 5. Join verbatim release 0.5.6 triage & station & asset attributes
    tr_sub = triage[triage.sha1.isin(set(q.sha1))].copy()
    if len(tr_sub) != len(q):
        raise ValueError(f"triage join size mismatch: {len(tr_sub)} != {len(q)}")
    if (
        not tr_sub.license_complete.all()
        or not license_ok(tr_sub).all()
        or not license_ok_series(tr_sub).all()
    ):
        raise ValueError("Incomplete or disallowed license in triage subset")
    if not all(_build_atlas_credit_case_ok(row) for row in tr_sub.to_dict("records")):
        raise ValueError("Row failed strict build_atlas.py credit check")

    base_q_cols = [
        "review_id",
        "cohort",
        "station_id",
        "qid",
        "origin",
        "sha1",
        "thumb_sha256",
        "thumb_bytes",
        "thumb_fetched_utc",
        "recovery_subdirs",
        "pil_mode",
        "thumb_w",
        "thumb_h",
        "exif_orientation",
        "camera_gap_m",
        "camera_gap_source",
        "has_prior_nod",
        "prior_nod_sources",
        "wikidata_p373_categories",
        "wikidata_p373_any_shared",
    ]
    triage_keep = [
        "sha1",
        *ATTRIBUTION_COLS,
        "station_id",
        "qid",
        "origin",
        "p_exterior",
        "top",
        "chromatic",
        "joint_score",
        "license_complete",
        "fallback_p18",
    ]
    df = (
        q[base_q_cols]
        .merge(tr_sub[triage_keep], on="sha1", suffixes=("", "_tr"), validate="1:1")
        .merge(
            stations[
                [
                    "station_id",
                    "name",
                    "country",
                    "count_id",
                    "code_conflict",
                    "lat",
                    "lon",
                    "members",
                ]
            ].rename(columns={"name": "station_name"}),
            on="station_id",
            how="left",
            validate="m:1",
        )
        .merge(
            assets[
                [
                    "station_id",
                    "count_default",
                    "has_coordinates",
                    "dated_first_light",
                    "dated_tower",
                    "example_light_id",
                    "listed_example_light_id",
                ]
            ],
            on="station_id",
            how="left",
            validate="m:1",
        )
        .merge(
            dec[
                [
                    "review_id",
                    "pass1_code",
                    "pass1_reason",
                    "zoom_inspected",
                    "pass2_code",
                    "pass2_reason",
                    "decision",
                    "visual_reason",
                    "subject_note",
                    "reviewer",
                    "human_validated",
                ]
            ],
            on="review_id",
            validate="1:1",
        )
        .merge(
            la[["review_id", "link_status", "link_note"]],
            on="review_id",
            how="left",
            validate="1:1",
        )
    )

    for col in ("station_id", "qid", "origin"):
        if (df[col].astype(str) != df[f"{col}_tr"].astype(str)).any():
            raise ValueError(f"Queue vs triage mismatch on {col}")
        df = df.drop(columns=[f"{col}_tr"])

    if not df.count_default.all() or not df.has_coordinates.all():
        raise ValueError("Row lacks count_default=True or has_coordinates=True")
    if df.code_conflict.any():
        raise ValueError("Unexpected code_conflict=True in album_local")
    if df.count_id.isin(served_cids).any():
        raise ValueError("Row shares count_id with already-served station")
    if df.fallback_p18.any():
        raise ValueError("Unexpected fallback_p18=True in album_local")

    # Verify offline camera_gap_m matches queue.csv and cached Commons coordinates
    coord_cache = load_cached_commons_coordinates()
    df["camera_gap_m"] = pd.to_numeric(df["camera_gap_m"], errors="coerce").astype(
        "float64"
    )
    for r in df.itertuples():
        if r.title in coord_cache:
            clat, clon = coord_cache[r.title]
            expected_gap = geodesic_m(float(r.lon), float(r.lat), clon, clat)
            if (
                pd.isna(r.camera_gap_m)
                or abs(float(r.camera_gap_m) - expected_gap) > 1.0
            ):
                raise ValueError(
                    f"Cached Commons coordinate gap mismatch for {r.review_id}: "
                    f"{r.camera_gap_m} vs {expected_gap}"
                )

    df["has_prior_nod"] = _parse_bool_col(df["has_prior_nod"], "has_prior_nod")
    df["zoom_inspected"] = _parse_bool_col(df["zoom_inspected"], "zoom_inspected")
    df["human_validated"] = False
    df["is_hero"] = False
    df["identity_confirmed"] = False
    df["previously_queued"] = df["has_prior_nod"].astype(bool)
    df["fallback_p18"] = df["fallback_p18"].astype(bool)
    df["thumb_bytes"] = df["thumb_bytes"].astype(int)
    df["thumb_w"] = df["thumb_w"].astype(int)
    df["thumb_h"] = df["thumb_h"].astype(int)
    df["exif_orientation"] = df["exif_orientation"].astype(int)
    df["width"] = df["width"].astype("int64")
    df["height"] = df["height"].astype("int64")
    df["is_dated"] = (
        df["dated_first_light"].fillna(False) | df["dated_tower"].fillna(False)
    ).astype(bool)
    df["has_example_light"] = df["example_light_id"].notna()
    df["has_listed_example_light"] = df["listed_example_light_id"].notna()
    df["wd_name"] = df["qid"].map(lambda qid: qid_name.get(str(qid), ""))

    # Verify P373 exclusivity & no broad regional category on corroborated P373 rows
    for r in df.loc[df.origin == "P373"].itertuples():
        cats = qid_cats.get(str(r.qid), [])
        if any(c in shared_cats for c in cats):
            raise ValueError(f"Shared Wikidata P373 category on {r.review_id}: {cats}")
        if r.link_status == "p373_title_corroborated" and any(
            BROAD_P373_RE.search(c) for c in cats
        ):
            raise ValueError(
                f"Broad regional P373 category on corroborated {r.review_id}: {cats}"
            )

    # Verify link_status / origin coherence
    p18_rows = df.loc[(df.decision != "reject") & (df.origin == "P18")]
    p373_rows = df.loc[(df.decision != "reject") & (df.origin == "P373")]
    if not p18_rows.link_status.isin(
        {
            "p18_direct_verified",
            "p18_direct_generic_title",
            "p18_direct_mismatch_or_risk",
        }
    ).all():
        raise ValueError("Invalid link_status for P18 row")
    if not p373_rows.link_status.isin(
        {
            "p373_title_corroborated",
            "p373_ambiguous_identity",
            "not_evaluated_superseded_by_p18",
        }
    ).all():
        raise ValueError("Invalid link_status for P373 row")

    # Verify every not_evaluated_superseded_by_p18 actually has a valid P18 of equal/better tier
    valid_p18 = df.loc[
        df.link_status.isin({"p18_direct_verified", "p18_direct_generic_title"})
    ]
    best_p18_rank = (
        valid_p18.assign(_rk=valid_p18.decision.map(DECISION_RANK))
        .groupby("station_id")["_rk"]
        .min()
        .to_dict()
    )
    for r in df.loc[df.link_status == "not_evaluated_superseded_by_p18"].itertuples():
        if (
            r.station_id not in best_p18_rank
            or best_p18_rank[r.station_id] > DECISION_RANK[r.decision]
        ):
            raise ValueError(
                f"{r.review_id} marked not_evaluated_superseded_by_p18 without equal/better valid P18"
            )

    # Verify prior_nod_sources matches live validation files
    for r in df.loc[df.has_prior_nod].itertuples():
        if r.sha1 not in prior_nod:
            raise ValueError(
                f"{r.review_id} flagged has_prior_nod but absent from validation tables"
            )

    # Fill link_status/link_note for visually rejected rows in reviewed_all
    df["link_status_full"] = df["link_status"].fillna("not_evaluated_visual_reject")
    df["link_note_full"] = df["link_note"].fillna("")

    # Normalize Restrictions to "" when null/blank (matching atlas_extra/photo_options.parquet)
    df["Restrictions"] = df["Restrictions"].map(
        lambda v: "" if (v is None or pd.isna(v)) else str(v).strip()
    )
    if (df["Restrictions"] != "").any():
        raise ValueError("Non-empty Restrictions found")

    # 6. Partition into publish_bucket and select 1 row per station_id for available.parquet
    df["far_camera_gap"] = df["camera_gap_m"].gt(MAX_CAMERA_GAP_M).fillna(False)

    elig_mask = (
        df["decision"].isin(ADMITTED_DECISIONS)
        & df["link_status"].isin(ELIGIBLE_LINK_STATUSES)
        & ~df["far_camera_gap"]
    )
    elig = df.loc[elig_mask].copy()
    elig["_dec_rank"] = elig["decision"].map(DECISION_RANK)
    elig["_orig_rank"] = (elig["origin"] != "P18").astype(int)
    elig["_ls_rank"] = elig["link_status"].map(LINK_RANK)
    elig["_nod_rank"] = (~elig["has_prior_nod"]).astype(int)
    elig = elig.sort_values(
        [
            "station_id",
            "_dec_rank",
            "_orig_rank",
            "_ls_rank",
            "_nod_rank",
            "joint_score",
            "sha1",
        ],
        ascending=[True, True, True, True, True, False, True],
    )
    winner_rids = set(elig.drop_duplicates("station_id", keep="first")["review_id"])

    def _bucket(row: Any) -> str:
        if row.decision == "reject":
            return "rejected_visual"
        if row.link_status in AMBIGUOUS_LINK_STATUSES:
            return "ambiguous_candidate"
        if row.link_status == "not_evaluated_superseded_by_p18":
            return "superseded_by_p18"
        if row.far_camera_gap:
            return "excluded_distance"
        if row.review_id in winner_rids:
            return "available"
        return "alternate_not_selected"

    df["publish_bucket"] = [_bucket(r) for r in df.itertuples()]
    df["selected_for_available"] = df["publish_bucket"] == "available"

    df["country"] = df["country"].map(lambda v: "" if pd.isna(v) else str(v))
    df["station_name"] = df["station_name"].map(lambda v: "" if pd.isna(v) else str(v))

    # Build available.parquet (exact 35 PHOTO_OPTIONS_FIELDS, sorted by station_id)
    avail_src = (
        df.loc[df["publish_bucket"] == "available"].sort_values("station_id").copy()
    )
    if not avail_src.station_id.is_unique:
        raise ValueError("Duplicate station_id in available.parquet")
    if not avail_src.count_id.is_unique:
        raise ValueError("Duplicate count_id in available.parquet")
    if not avail_src.sha1.is_unique or not avail_src.thumb_sha256.is_unique:
        raise ValueError("Duplicate sha1 or thumb_sha256 in available.parquet")
    if not avail_src.decision.isin(ADMITTED_DECISIONS).all():
        raise ValueError("Invalid decision in available.parquet")

    avail_data: dict[str, Any] = {}
    str_fields = {f.name for f in AVAILABLE_SCHEMA if pa.types.is_string(f.type)}
    for col in PHOTO_OPTIONS_FIELDS:
        if col in str_fields:
            avail_data[col] = [_nullable_str(v) for v in avail_src[col].tolist()]
        elif col in ("width", "height"):
            avail_data[col] = avail_src[col].astype("int64").tolist()
        elif col == "camera_gap_m":
            avail_data[col] = avail_src[col].astype("float64").tolist()
        else:
            avail_data[col] = avail_src[col].astype(bool).tolist()
    available_out = pd.DataFrame(avail_data)

    # Build reviewed_all.parquet and ambiguous_candidates.parquet
    df["link_status"] = df["link_status_full"]
    df["link_note"] = df["link_note_full"]
    df = df.drop(columns=["link_status_full", "link_note_full"])

    reviewed_cols = [
        *PHOTO_OPTIONS_FIELDS,
        "visual_reason",
        "publish_bucket",
        "selected_for_available",
        "pass1_code",
        "pass1_reason",
        "zoom_inspected",
        "pass2_code",
        "pass2_reason",
        "has_prior_nod",
        "prior_nod_sources",
        "recovery_subdirs",
        "camera_gap_source",
        "far_camera_gap",
        "wikidata_p373_categories",
        "count_id",
        "count_default",
        "has_coordinates",
        "country",
        "station_name",
        "wd_name",
        "lat",
        "lon",
        "is_dated",
        "dated_first_light",
        "dated_tower",
        "has_example_light",
        "has_listed_example_light",
        "p_exterior",
        "top",
        "chromatic",
        "joint_score",
        "license_complete",
        "pil_mode",
        "thumb_w",
        "thumb_h",
        "thumb_bytes",
        "exif_orientation",
    ]
    reviewed_out = df[reviewed_cols].sort_values("review_id").reset_index(drop=True)
    ambiguous_out = (
        reviewed_out.loc[reviewed_out["publish_bucket"] == "ambiguous_candidate"]
        .sort_values(["station_id", "review_id"])
        .reset_index(drop=True)
    )

    # 7. Spatial proximity diagnostics (using release 0.5.6 station coordinates)
    avail_st = stations[stations.station_id.isin(set(avail_src.station_id))].copy()
    served_st = stations[
        stations.station_id.isin(served_sids)
        & stations.lat.notna()
        & stations.lon.notna()
    ].copy()
    near_self = _spatial_neighbors(avail_st, avail_st, same=True, thresh_m=50.0)
    near_served = _spatial_neighbors(avail_st, served_st, same=False, thresh_m=50.0)

    def _subset_counts(sub_df: pd.DataFrame) -> dict[str, int]:
        return {
            "total": len(sub_df),
            "exterior": int((sub_df.decision == "exterior").sum()),
            "context": int((sub_df.decision == "context").sum()),
            "archive": int((sub_df.decision == "archive").sum()),
        }

    p373_upgrades = (
        avail_src.loc[
            avail_src.cohort == "C5_with_p18",
            ["review_id", "station_id", "decision", "title"],
        ]
        .sort_values("review_id")
        .to_dict("records")
    )
    by_country_top = {
        (k if k else "<offshore_empty>"): int(v)
        for k, v in avail_src.country.fillna("")
        .astype(str)
        .value_counts()
        .head(20)
        .items()
    }
    frozen_web_photo_n = len(frozen["web_photo_sids"])
    frozen_target_n = len(frozen["target_sids"])
    frozen_lights_total_n = (
        14612  # frozen_web_snapshot.json counts.lights_total (3,185 + 108 + 11,319)
    )
    frozen_po_non_exterior_in_lights_n = (
        frozen_lights_total_n - frozen_web_photo_n - frozen_target_n
    )
    if frozen_po_non_exterior_in_lights_n != 108:
        raise ValueError(
            f"Unexpected frozen snapshot delta: {frozen_po_non_exterior_in_lights_n}"
        )

    summary: dict[str, Any] = {
        "album_local_version": ALBUM_LOCAL_VERSION,
        "schema_version": SCHEMA_VERSION,
        "release_version": RELEASE_VERSION,
        "role": "visual_complement_only",
        "release_ready": False,
        "is_hero": False,
        "human_validated": False,
        "identity_confirmed": False,
        "not_for_navigation": True,
        "network_used": False,
        "modal_used": False,
        "prior_vetoes_lifted": 0,
        "max_camera_gap_m": MAX_CAMERA_GAP_M,
        "queue_counts": {
            "queued_rows": len(df),
            "queued_unique_stations": int(df.station_id.nunique()),
            "queued_p18_rows": int((df.origin == "P18").sum()),
            "queued_p373_rows": int((df.origin == "P373").sum()),
            "verified_local_thumbs_bytes": int(verified_thumb_bytes),
            "queued_with_offline_camera_gap": int(df.camera_gap_m.notna().sum()),
            "zoom_inspected_rows": int(df.zoom_inspected.sum()),
        },
        "visual_review_counts": {
            "pass1_codes": {
                str(k): int(v) for k, v in sorted(df.pass1_code.value_counts().items())
            },
            "final_decisions": {
                str(k): int(v) for k, v in sorted(df.decision.value_counts().items())
            },
            "visual_reasons": {
                str(k): int(v)
                for k, v in sorted(df.visual_reason.value_counts().items())
            },
            "by_origin_and_decision": {
                f"{o}|{d}": int(n)
                for (o, d), n in sorted(
                    df.groupby(["origin", "decision"]).size().items()
                )
            },
            "by_cohort_and_decision": {
                f"{c}|{d}": int(n)
                for (c, d), n in sorted(
                    df.groupby(["cohort", "decision"]).size().items()
                )
            },
        },
        "link_audit_counts": {
            "admitted_audited_rows": len(la),
            "by_link_status": {
                str(k): int(v) for k, v in sorted(la.link_status.value_counts().items())
            },
            "by_origin_and_link_status": {
                f"{o}|{s}": int(n)
                for (o, s), n in sorted(
                    la.groupby(["origin", "link_status"]).size().items()
                )
            },
        },
        "published_counts": {
            "publish_buckets": {
                str(k): int(v)
                for k, v in sorted(reviewed_out.publish_bucket.value_counts().items())
            },
            "available_rows": len(available_out),
            "available_unique_stations": int(available_out.station_id.nunique()),
            "available_by_decision": {
                str(k): int(v)
                for k, v in sorted(available_out.decision.value_counts().items())
            },
            "available_by_origin": {
                str(k): int(v)
                for k, v in sorted(available_out.origin.value_counts().items())
            },
            "available_by_origin_and_decision": {
                f"{o}|{d}": int(n)
                for (o, d), n in sorted(
                    available_out.groupby(["origin", "decision"]).size().items()
                )
            },
            "available_by_link_status": {
                str(k): int(v)
                for k, v in sorted(available_out.link_status.value_counts().items())
            },
            "available_by_cohort": {
                str(k): int(v)
                for k, v in sorted(available_out.cohort.value_counts().items())
            },
            "available_by_subject_note": {
                str(k): int(v)
                for k, v in sorted(available_out.subject_note.value_counts().items())
            },
            "available_by_license": {
                str(k): int(v)
                for k, v in sorted(
                    available_out.LicenseShortName.value_counts().items()
                )
            },
            "available_by_country_top20": by_country_top,
            "available_offshore_empty_country": int((avail_src.country == "").sum()),
            "available_previously_queued_prior_nod": int(
                available_out.previously_queued.sum()
            ),
            "available_with_camera_gap": int(available_out.camera_gap_m.notna().sum()),
            "available_c5_p373_winners": p373_upgrades,
            "ambiguous_rows": len(ambiguous_out),
            "ambiguous_unique_stations": int(ambiguous_out.station_id.nunique()),
            "excluded_distance_rows": int(
                (reviewed_out.publish_bucket == "excluded_distance").sum()
            ),
            "reviewed_all_rows": len(reviewed_out),
            "subsets": {
                "dated_either": _subset_counts(avail_src.loc[avail_src.is_dated]),
                "dated_first_light": _subset_counts(
                    avail_src.loc[avail_src.dated_first_light.fillna(False)]
                ),
                "dated_tower": _subset_counts(
                    avail_src.loc[avail_src.dated_tower.fillna(False)]
                ),
                "has_example_light": _subset_counts(
                    avail_src.loc[avail_src.has_example_light]
                ),
                "has_listed_example_light": _subset_counts(
                    avail_src.loc[avail_src.has_listed_example_light]
                ),
            },
        },
        "coverage_lift_vs_frozen_web_snapshot": {
            "frozen_lights_total": frozen_lights_total_n,
            "frozen_web_photo_stations": frozen_web_photo_n,
            "frozen_photo_options_in_web_without_photo": frozen_po_non_exterior_in_lights_n,
            "frozen_target_stations_without_photo_excl_photo_options": frozen_target_n,
            "added_total": len(available_out),
            "added_exterior": int((available_out.decision == "exterior").sum()),
            "added_context": int((available_out.decision == "context").sum()),
            "added_archive": int((available_out.decision == "archive").sum()),
            "combined_with_all_tiers_excl_po_ctx_arc": frozen_web_photo_n
            + len(available_out),
            "combined_all_tiers_excl_po_ctx_arc_pct_of_14612": _pct(
                frozen_web_photo_n + len(available_out), frozen_lights_total_n
            ),
            "combined_with_exterior_only": frozen_web_photo_n
            + int((available_out.decision == "exterior").sum()),
            "combined_exterior_only_pct_of_14612": _pct(
                frozen_web_photo_n + int((available_out.decision == "exterior").sum()),
                frozen_lights_total_n,
            ),
            "combined_including_108_po_ctx_arc_and_all_tiers": frozen_web_photo_n
            + frozen_po_non_exterior_in_lights_n
            + len(available_out),
            "combined_including_108_po_ctx_arc_pct_of_14612": _pct(
                frozen_web_photo_n
                + frozen_po_non_exterior_in_lights_n
                + len(available_out),
                frozen_lights_total_n,
            ),
            "share_of_frozen_targets_filled_pct": _pct(
                len(available_out), frozen_target_n
            ),
            "relative_lift_over_frozen_web_photos_pct": _pct(
                len(available_out), frozen_web_photo_n
            ),
        },
        "tie_break_rule": [
            "decision tier: exterior (0) < context (1) < archive (2)",
            "origin: P18 (0) < P373 (1)",
            "link_status: p18_direct_verified (0) < p18_direct_generic_title (1) < p373_title_corroborated (2)",
            "has_prior_nod: True (0) < False (1)",
            "joint_score DESC",
            "sha1 ASC",
        ],
        "spatial_diagnostics_within_50m": {
            "within_available": near_self,
            "available_vs_served": near_served,
        },
        "review_budget": REVIEW_BUDGET_RECORD,
        "input_hashes": dict(sorted(input_hashes.items())),
    }

    # 8. Write all artifacts deterministically (no wall-clock timestamps)
    target_out.mkdir(parents=True, exist_ok=True)
    _write_parquet_atomic(
        available_out, target_out / "available.parquet", schema=AVAILABLE_SCHEMA
    )
    _write_parquet_atomic(ambiguous_out, target_out / "ambiguous_candidates.parquet")
    _write_parquet_atomic(reviewed_out, target_out / "reviewed_all.parquet")
    write_json_atomic(target_out / "summary.json", summary)
    _write_text_atomic(_build_notice(summary), target_out / "NOTICE.txt")

    payload_files = [
        "NOTICE.txt",
        "ambiguous_candidates.parquet",
        "available.parquet",
        "reviewed_all.parquet",
        "summary.json",
    ]
    file_entries: dict[str, dict[str, Any]] = {}
    for fname in payload_files:
        p = target_out / fname
        file_entries[fname] = {
            "bytes": int(p.stat().st_size),
            "sha256": sha256_file(p),
        }

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "album_local_version": ALBUM_LOCAL_VERSION,
        "release_version": RELEASE_VERSION,
        "role": "visual_complement_only",
        "release_ready": False,
        "is_hero": False,
        "is_strict_hero": False,
        "human_validated": False,
        "identity_confirmed": False,
        "not_for_navigation": True,
        "network_used": False,
        "modal_used": False,
        "prior_vetoes_lifted": 0,
        "max_camera_gap_m": MAX_CAMERA_GAP_M,
        "table_rows": {
            "available.parquet": len(available_out),
            "ambiguous_candidates.parquet": len(ambiguous_out),
            "reviewed_all.parquet": len(reviewed_out),
        },
        "available_columns": PHOTO_OPTIONS_FIELDS,
        "files": file_entries,
        "release_056_sha256sums": input_hashes["data/processed/release/SHA256SUMS"],
        "release_056_manifest_sha256": input_hashes[
            "data/processed/release/manifest.json"
        ],
        "release_056_triage_sha256": input_hashes[
            "data/processed/release/hybrid/triage.parquet"
        ],
        "release_056_thumbs_digest": str(media_cov.get("thumbs_digest", "")),
        "atlas_extra_photo_options_json_sha256": input_hashes[
            "data/processed/atlas_extra/photo_options.json"
        ],
        "decision_inputs": {
            rel: input_hashes[rel]
            for rel in (
                "pipeline/album_local/queue.csv",
                "pipeline/album_local/decisions.csv",
                "pipeline/album_local/link_audit.csv",
                "pipeline/album_local/frozen_target_stations.csv",
                "pipeline/album_local/frozen_photo_options.csv",
                "pipeline/album_local/frozen_web_photo_stations.csv",
                "pipeline/album_local/frozen_web_credits.csv",
            )
        },
    }
    write_json_atomic(target_out / "manifest.json", manifest)

    sum_files = sorted([*payload_files, "manifest.json"])
    sums_lines = [f"{sha256_file(target_out / fname)}  {fname}" for fname in sum_files]
    _write_text_atomic("\n".join(sums_lines) + "\n", target_out / "SHA256SUMS")

    by_dec = summary["published_counts"]["available_by_decision"]
    print(
        f"Built album_local {ALBUM_LOCAL_VERSION} -> {target_out}\n"
        f"  available.parquet:            {len(available_out)} rows "
        f"(exterior={by_dec.get('exterior', 0)}, context={by_dec.get('context', 0)}, "
        f"archive={by_dec.get('archive', 0)})\n"
        f"  ambiguous_candidates.parquet: {len(ambiguous_out)} rows\n"
        f"  reviewed_all.parquet:         {len(reviewed_out)} rows\n"
        f"  prior_vetoes_lifted:          0\n"
        f"  verified local thumbs:        {verified_thumb_bytes:,} bytes"
    )
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description="Build album_local verified Parquet package."
    )
    ap.add_argument("--out-dir", type=Path, default=None)
    args = ap.parse_args()
    build_all(args.out_dir)
