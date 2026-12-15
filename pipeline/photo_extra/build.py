"""Build deterministic, verified photo_extra complement artifacts from release 0.5.6."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from PIL import Image

from .common import (
    ATTRIBUTION_COLS,
    COMMONS_P18,
    COMMONS_P373,
    DECISION_CODES,
    LINK_STATUS_CODES,
    PKG,
    PROC_OUT,
    PROCESSED_AUX_USED,
    RAW_OUT,
    RELEASE,
    ROOT,
    THUMBS,
    VALIDATION,
    VALIDATION_FILES_USED,
    all_vetoed_thumb_sha256s,
    license_ok_series,
    load_prior_vetoes,
    load_recovery_057_sha1s,
    load_release_tables,
    load_thumb_meta,
    sha256_file,
    verify_release_anchors,
    write_json_atomic,
)

PHOTO_EXTRA_VERSION = "0.1.0"
SCHEMA_VERSION = "photo_extra-0.1.0"
RELEASE_VERSION = "0.5.6"

SUBJECT_NOTE_CODES = (
    "",
    "tower",
    "house",
    "beacon",
    "caisson",
    "skeletal",
    "ruin",
    "monument",
    "range",
)

AVAILABLE_LINK_STATUSES = (
    "p18_direct_verified",
    "p18_direct_generic_title",
    "p373_title_corroborated",
)

AMBIGUOUS_LINK_STATUSES = (
    "p18_direct_mismatch_or_risk",
    "p373_ambiguous_identity",
)

COHORT_ORDER = (
    "A_fallback_p18",
    "B1_p18_reviewed_pass",
    "B2_p18_blind_pass",
    "C1_p18_top8_ge50",
    "C2_p18_top8_30_50",
    "D_p18_dated_rem",
    "E_p18_chromF_top0_ge80",
    "F_p373_prior_nod",
    "G_p373_top0_ge60",
)

GAIN_CLASS_ORDER = (
    "fallback_p18_visually_validated",
    "new_p18_direct",
    "new_p373_title_corroborated",
)


def _pil_mode_only(sha1: str) -> str:
    with Image.open(THUMBS / f"{sha1}.img") as im:
        return im.mode


def _parse_bool_col(series: pd.Series, name: str) -> pd.Series:
    mapping = {"True": True, "False": False}
    if not series.isin(mapping).all():
        bad = sorted(set(series) - set(mapping))
        raise ValueError(f"Non-boolean values in {name}: {bad[:10]}")
    return series.map(mapping).astype(bool)


def _write_parquet_atomic(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    table = pa.Table.from_pandas(df, preserve_index=False)
    pq.write_table(
        table, tmp, compression="zstd", compression_level=6, use_dictionary=True
    )
    tmp.replace(path)


def _write_text_atomic(text: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _pct(num: int, den: int) -> float:
    return round(100.0 * num / den, 4) if den else 0.0


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def _verify_commons_single_qid(
    sha1_to_qid: dict[str, str], sha1_to_triage: pd.DataFrame
) -> None:
    cols = ["sha1", "qid", "Artist", "LicenseShortName", "LicenseUrl"]
    c18 = pd.read_parquet(COMMONS_P18, columns=cols)
    c373 = pd.read_parquet(COMMONS_P373, columns=cols)
    target = set(sha1_to_qid.keys())
    c_all = pd.concat(
        [c18[c18.sha1.isin(target)], c373[c373.sha1.isin(target)]], ignore_index=True
    )
    missing = target - set(c_all.sha1)
    if missing:
        raise ValueError(
            f"Queued sha1 missing from commons+commons_p373: {sorted(missing)[:5]}"
        )
    for sha1, g in c_all.groupby("sha1", sort=False):
        qids = set(g.qid.astype(str))
        if len(qids) != 1 or next(iter(qids)) != sha1_to_qid[sha1]:
            raise ValueError(
                f"QID mismatch/multi-QID for {sha1}: {qids} vs {sha1_to_qid[sha1]}"
            )
        for col in ("Artist", "LicenseShortName", "LicenseUrl"):
            vals = set(g[col].fillna("").astype(str))
            if len(vals) != 1:
                raise ValueError(
                    f"Inconsistent {col} across commons rows for {sha1}: {vals}"
                )
            tval = (
                ""
                if pd.isna(sha1_to_triage.loc[sha1, col])
                else str(sha1_to_triage.loc[sha1, col])
            )
            if next(iter(vals)) != tval:
                raise ValueError(
                    f"{col} differs from triage for {sha1}: {vals} vs {tval!r}"
                )


def _compute_selection_pool_stats(
    triage: pd.DataFrame,
    map_ids: set[str],
    hero_stations: set[str],
    assets_map: pd.DataFrame,
    vetoed_sha1s: set[str],
    bp_pass: set[str],
    prior_nod_sha1s: set[str],
    queued_sha1s: set[str],
    available_station_ids: set[str],
    ambiguous_station_ids: set[str],
) -> tuple[dict[str, dict[str, int]], dict[str, Any]]:
    """Compute exact 1-channel PIL 'L' exclusions for D/E/F and remaining unqueued pool stats."""
    nh = triage[
        triage.station_id.isin(map_ids) & ~triage.station_id.isin(hero_stations)
    ].copy()
    nh = nh.merge(
        assets_map[["station_id", "dated_first_light", "dated_tower"]],
        on="station_id",
        validate="m:1",
    )
    nh["is_dated"] = nh.dated_first_light | nh.dated_tower
    nh["has_prior_veto"] = nh.sha1.isin(vetoed_sha1s)
    nh["bp_pass"] = nh.sha1.isin(bp_pass)
    nh["has_prior_nod"] = nh.sha1.isin(prior_nod_sha1s)

    fb_stations = set(nh.loc[nh.fallback_p18, "station_id"])
    unv = nh[~nh.has_prior_veto & ~nh.station_id.isin(fb_stations)].copy()

    # Reproduce seen_p18_stations through C2 to measure exact D/E/F L-mode exclusions
    seen_p18 = set(fb_stations)
    for mask in (
        (unv.origin == "P18") & unv.reviewed,
        (unv.origin == "P18") & unv.bp_pass,
        (unv.origin == "P18")
        & unv.chromatic
        & (unv.top == 8)
        & (unv.joint_score >= 0.50),
        (unv.origin == "P18")
        & unv.chromatic
        & (unv.top == 8)
        & (unv.joint_score >= 0.30)
        & (unv.joint_score < 0.50),
    ):
        seen_p18.update(unv.loc[mask, "station_id"])

    l_exclusions: dict[str, dict[str, int]] = {}
    l_union_sha1s: set[str] = set()
    for label, sub, update_p18 in (
        (
            "D_p18_dated_rem",
            unv[
                (unv.origin == "P18") & unv.is_dated & ~unv.station_id.isin(seen_p18)
            ].copy(),
            True,
        ),
        (
            "E_p18_chromF_top0_ge80",
            None,
            True,
        ),
        (
            "F_p373_prior_nod",
            unv[(unv.origin == "P373") & unv.has_prior_nod].copy(),
            False,
        ),
    ):
        if label == "E_p18_chromF_top0_ge80":
            sub = unv[
                (unv.origin == "P18")
                & ~unv.chromatic
                & (unv.top == 0)
                & (unv.joint_score >= 0.80)
                & ~unv.station_id.isin(seen_p18)
            ].copy()
        assert sub is not None
        modes = sub.sha1.map(_pil_mode_only)
        l_mask = modes == "L"
        l_union_sha1s.update(sub.loc[l_mask, "sha1"])
        kept = sub[~l_mask]
        l_only_stations = set(sub.loc[l_mask, "station_id"]) - set(kept.station_id)
        l_exclusions[label] = {
            "candidate_rows_before_l_filter": len(sub),
            "candidate_unique_stations_before_l_filter": int(sub.station_id.nunique()),
            "excluded_pil_mode_L_rows": int(l_mask.sum()),
            "excluded_pil_mode_L_only_stations": len(l_only_stations),
            "remaining_rows_after_l_filter": len(kept),
            "remaining_unique_stations_after_l_filter": int(kept.station_id.nunique()),
        }
        if update_p18:
            seen_p18.update(kept.station_id)
    l_exclusions["_distinct_pil_mode_L_sha1_union"] = {"rows": len(l_union_sha1s)}

    rem = unv[~unv.sha1.isin(queued_sha1s)].copy()
    rem_unserved = rem[
        ~rem.station_id.isin(available_station_ids)
        & ~rem.station_id.isin(ambiguous_station_ids)
    ]

    def bucket_counts(frame: pd.DataFrame) -> dict[str, int]:
        out: dict[str, int] = {}
        for (orig, chrom, top), g in frame.groupby(
            ["origin", "chromatic", "top"], sort=True
        ):
            out[f"{orig}_chrom{int(bool(chrom))}_top{int(top)}"] = len(g)
        return out

    rem_stats = {
        "rows_total": len(rem),
        "unique_stations_total": int(rem.station_id.nunique()),
        "rows_at_still_unserved_stations": len(rem_unserved),
        "unique_still_unserved_stations": int(rem_unserved.station_id.nunique()),
        "by_origin_rows": {
            str(k): int(v) for k, v in rem.origin.value_counts().sort_index().items()
        },
        "by_origin_unique_stations": {
            str(k): int(rem.loc[rem.origin == k, "station_id"].nunique())
            for k in sorted(rem.origin.unique())
        },
        "by_origin_chromatic_top_rows": bucket_counts(rem),
        "p18_chromF_top8_ge80_rows": int(
            (
                (rem.origin == "P18")
                & ~rem.chromatic
                & (rem.top == 8)
                & (rem.joint_score >= 0.80)
            ).sum()
        ),
        "p18_chromT_top8_lt30_rows": int(
            (
                (rem.origin == "P18")
                & rem.chromatic
                & (rem.top == 8)
                & (rem.joint_score < 0.30)
            ).sum()
        ),
        "p18_other_top_rows": int(
            ((rem.origin == "P18") & ~rem.top.isin([0, 8])).sum()
        ),
        "p373_chromT_top0_lt60_rows": int(
            (
                (rem.origin == "P373")
                & rem.chromatic
                & (rem.top == 0)
                & (rem.joint_score < 0.60)
            ).sum()
        ),
        "p373_chromT_top0_ge60_second_file_rows": int(
            (
                (rem.origin == "P373")
                & rem.chromatic
                & (rem.top == 0)
                & (rem.joint_score >= 0.60)
            ).sum()
        ),
        "p373_top8_rows": int(((rem.origin == "P373") & (rem.top == 8)).sum()),
        "p373_other_rows": int(
            (
                (rem.origin == "P373")
                & ~((rem.chromatic & (rem.top == 0)) | (rem.top == 8))
            ).sum()
        ),
    }
    return l_exclusions, rem_stats


def _build_notice(summary: dict[str, Any]) -> str:
    avail_n = summary["published_counts"]["available_rows"]
    amb_n = summary["published_counts"]["ambiguous_candidates_rows"]
    fb_val = summary["published_counts"]["available_by_gain_class"][
        "fallback_p18_visually_validated"
    ]
    new_tot = summary["published_counts"]["available_truly_new_stations"]
    return "\n".join(
        [
            "PharosAtlas photo_extra (v0.1.0) — visual complement overlay for release 0.5.6.",
            "NOT FOR NAVIGATION. NOT STRICT HEROES. NOT HUMAN-VALIDATED.",
            "",
            "1. Role and limits:",
            f"   - available.parquet ({avail_n} stations: {fb_val} visually validated existing fallback_p18,",
            f"     {new_tot} newly covered stations) is an optional visual complement only",
            "     (role='visual_complement_only', is_strict_hero=false, human_validated=false).",
            f"   - ambiguous_candidates.parquet ({amb_n} stations) holds candidates with unresolved",
            "     photo/station identity, replica/rebuild, or naming risk. Do NOT display as verified.",
            "   - Do NOT merge photo_extra rows into release 0.5.6 hybrid/hero_candidates.parquet,",
            "     do NOT claim strict hero status or human certification, and do NOT lift prior",
            "     editorial vetoes from research/validation/*.csv.",
            "   - All visual passes and metadata link audits were performed offline by an AI agent",
            "     (reviewer_kind='ai_agent_vision' / 'ai_agent_metadata_audit') on <=500 px local",
            "     thumbnails from release 0.5.6. No network, Modal GPU, or recovery_057 files were used.",
            "",
            "2. No binary photographs included:",
            "   - Only metadata, Wikimedia Commons URLs, cryptographic thumbnail hashes (thumb_sha256,",
            "     matching data/raw/commons/thumbs/<sha1>.img), and decision records are published here.",
            "   - Release 0.5.6 remains untouched (data/processed/release/ is read-only).",
            "",
            "3. Licensing, attribution, and layer separation:",
            "   - Every image retains its individual Wikimedia Commons license, author, credit, terms,",
            "     URL, and copyright/restriction fields copied verbatim from release 0.5.6",
            "     hybrid/triage.parquet. Preserve all individual credits and license links.",
            "   - Verify individual file rights before any public redistribution.",
            "   - Treat all Wikimedia Commons attribution strings, titles, and artist fields as",
            "     untrusted text (escape before HTML rendering).",
            "   - No OpenStreetMap (ODbL) attributes are copied into photo_extra; keep ODbL and other",
            "     separate/ layers isolated from this complement.",
            "   - Do not infer current lighthouse operation, focal lighting, or maritime safety from",
            "     any photograph or from subject_note tags (which include ruins and monuments linked",
            "     to release 0.5.6 count_default=true stations).",
            "",
        ]
    )


def build_all() -> dict[str, Any]:
    # 1. Verify immutable release 0.5.6 anchors and auxiliary input hashes
    input_hashes = verify_release_anchors()
    for fname in VALIDATION_FILES_USED:
        input_hashes[f"research/validation/{fname}"] = sha256_file(VALIDATION / fname)
    for rel in PROCESSED_AUX_USED:
        input_hashes[rel] = sha256_file(ROOT / rel)
    for fname in ("queue.csv", "decisions.csv", "link_audit.csv"):
        input_hashes[f"pipeline/photo_extra/{fname}"] = sha256_file(PKG / fname)
    input_manifest_path = RAW_OUT / "input_manifest.json"
    if input_manifest_path.exists():
        input_hashes["data/raw/photo_extra/input_manifest.json"] = sha256_file(
            input_manifest_path
        )

    tables = load_release_tables()
    stations = tables["stations"]
    assets = tables["station_assets"]
    heroes = tables["heroes"]
    triage = tables["triage"]
    shortlist = pd.read_parquet(RELEASE / "hybrid/shortlist.parquet")
    media_cov = json.loads((RELEASE / "hybrid/media_coverage.json").read_bytes())

    map_assets = assets[assets.count_default & assets.has_coordinates].copy()
    map_ids = set(map_assets.station_id)
    if len(map_ids) != 14744:
        raise ValueError(f"Expected 14744 mapped stations, got {len(map_ids)}")

    hero_stations = set(heroes.station_id)
    hero_mapped = int(heroes.station_id.isin(map_ids).sum())
    hero_count_ids = set(
        heroes[["station_id"]]
        .merge(stations[["station_id", "count_id"]], on="station_id", validate="m:1")
        .count_id
    )

    if not triage.sha1.is_unique:
        raise ValueError("Duplicate sha1 in release triage.parquet")
    if not triage.license_complete.all() or not license_ok_series(triage).all():
        raise ValueError("Incomplete license in release triage.parquet")

    r57_sha1s = load_recovery_057_sha1s()
    prior = load_prior_vetoes()
    veto_reasons = prior["veto_reasons"]
    vetoed_sha1s = set(veto_reasons.keys())
    vetoed_sha256s = all_vetoed_thumb_sha256s(vetoed_sha1s)
    prior_nod_map = prior["prior_nod_sources"]
    bp_all = prior["blind_pairs_all"]
    bp_pass = prior["blind_pairs_pass"]

    # 2. Load frozen decision CSVs strictly without coercing Namibia 'NA' to NaN
    q = pd.read_csv(PKG / "queue.csv", dtype=str, keep_default_na=False)
    d = pd.read_csv(PKG / "decisions.csv", dtype=str, keep_default_na=False)
    la = pd.read_csv(PKG / "link_audit.csv", dtype=str, keep_default_na=False)

    if len(q) != 1086 or len(d) != 1086:
        raise ValueError(
            f"Expected 1086 rows in queue/decisions, got {len(q)} / {len(d)}"
        )
    if not q.review_id.is_unique or not q.sha1.is_unique:
        raise ValueError("Duplicate review_id or sha1 in queue.csv")
    if set(q.review_id) != set(d.review_id):
        raise ValueError("review_id mismatch between queue.csv and decisions.csv")
    if not q.cohort.isin(COHORT_ORDER).all():
        raise ValueError(f"Unknown cohort values: {set(q.cohort) - set(COHORT_ORDER)}")
    if not d.visual_decision.isin(DECISION_CODES).all():
        raise ValueError(
            f"Unknown visual_decision: {set(d.visual_decision) - set(DECISION_CODES)}"
        )
    if not d.subject_note.isin(SUBJECT_NOTE_CODES).all():
        raise ValueError(
            f"Unknown subject_note: {set(d.subject_note) - set(SUBJECT_NOTE_CODES)}"
        )
    if set(d.reviewer_kind) != {"ai_agent_vision"}:
        raise ValueError(
            f"Unexpected reviewer_kind in decisions.csv: {set(d.reviewer_kind)}"
        )
    if set(d.human_validated) != {"False"}:
        raise ValueError(
            f"Unexpected human_validated in decisions.csv: {set(d.human_validated)}"
        )

    q["zoom_check_key"] = q.review_id
    d_zoom = _parse_bool_col(d.zoom_inspected, "decisions.zoom_inspected")
    d = d.assign(zoom_inspected=d_zoom)

    # Check 1:1 identity consistency between queue and decisions
    qd = q.merge(d, on="review_id", suffixes=("", "_dec"), validate="1:1")
    for col in ("cohort", "station_id", "qid", "sha1", "thumb_sha256"):
        if not (qd[col] == qd[f"{col}_dec"]).all():
            raise ValueError(
                f"Column {col} mismatch between queue.csv and decisions.csv"
            )

    nod_mask = qd.visual_decision == "no_obvious_defect"
    if not qd.loc[nod_mask, "zoom_inspected"].all():
        raise ValueError("Every no_obvious_defect row must have zoom_inspected=True")
    if (qd.loc[nod_mask, "subject_note"] == "").any():
        raise ValueError("Every no_obvious_defect row must carry a subject_note")
    if (qd.loc[~nod_mask, "subject_note"] != "").any():
        raise ValueError("Rejected rows must have empty subject_note")

    # Verify link_audit.csv matches all no_obvious_defect rows 1:1
    if not la.review_id.is_unique or set(la.review_id) != set(
        qd.loc[nod_mask, "review_id"]
    ):
        raise ValueError("link_audit.csv must match no_obvious_defect review_ids 1:1")
    if not la.link_status.isin(LINK_STATUS_CODES).all():
        raise ValueError(
            f"Unknown link_status: {set(la.link_status) - set(LINK_STATUS_CODES)}"
        )
    if set(la.reviewer_kind) != {"ai_agent_metadata_audit"}:
        raise ValueError(
            f"Unexpected reviewer_kind in link_audit.csv: {set(la.reviewer_kind)}"
        )
    if set(la.human_validated) != {"False"}:
        raise ValueError(
            f"Unexpected human_validated in link_audit.csv: {set(la.human_validated)}"
        )

    qdl = qd.merge(
        la[
            [
                "review_id",
                "station_id",
                "sha1",
                "origin",
                "link_status",
                "link_note",
                "reviewer_kind",
            ]
        ].rename(columns={"reviewer_kind": "link_reviewer_kind"}),
        on="review_id",
        how="left",
        suffixes=("", "_la"),
        validate="1:1",
    )
    for col in ("station_id", "sha1", "origin"):
        sub = qdl[qdl[f"{col}_la"].notna()]
        if not (sub[col] == sub[f"{col}_la"]).all():
            raise ValueError(
                f"Column {col} mismatch between queue.csv and link_audit.csv"
            )
    qdl["link_status"] = qdl["link_status"].fillna("")
    qdl["link_note"] = qdl["link_note"].fillna("")
    qdl["link_reviewer_kind"] = qdl["link_reviewer_kind"].fillna("")

    # 3. Cryptographically re-verify every queued thumbnail on disk & join verbatim release 0.5.6 columns
    triage_idx = triage.set_index("sha1")
    if not triage_idx.index.is_unique:
        raise ValueError("Duplicate sha1 in release triage.parquet index")
    if set(qdl.sha1) - set(triage_idx.index):
        raise ValueError("Queued sha1 missing from release triage.parquet")
    if set(qdl.sha1) & r57_sha1s:
        raise ValueError("recovery_057 sha1 leaked into queue")
    if set(qdl.sha1) & set(shortlist.sha1) or set(qdl.station_id) & set(
        shortlist.station_id
    ):
        raise ValueError("Queued row overlaps release shortlist.parquet")

    disk_sha256: list[str] = []
    disk_bytes: list[int] = []
    disk_fetched: list[str] = []
    for r in qdl[["sha1", "thumb_sha256", "thumb_bytes"]].itertuples(index=False):
        meta = load_thumb_meta(r.sha1)
        if meta["thumb_sha256"] != r.thumb_sha256:
            raise ValueError(f"Disk thumb_sha256 differs from queue.csv for {r.sha1}")
        if meta["thumb_bytes"] != int(r.thumb_bytes):
            raise ValueError(f"Disk thumb_bytes differs from queue.csv for {r.sha1}")
        if meta["meta_license"] != str(triage_idx.loc[r.sha1, "LicenseShortName"]):
            raise ValueError(f"Meta license mismatch vs triage for {r.sha1}")
        disk_sha256.append(meta["thumb_sha256"])
        disk_bytes.append(meta["thumb_bytes"])
        disk_fetched.append(meta["thumb_fetched_utc"])

    _verify_commons_single_qid(dict(zip(qdl.sha1, qdl.qid)), triage_idx)

    # Pull authoritative release 0.5.6 fields directly from Parquet (never via CSV)
    triage_cols = [
        "sha1",
        "station_id",
        "qid",
        "origin",
        "category_only",
        "fallback_p18",
        "license_complete",
        "p_exterior",
        "joint_score",
        "top",
        "chromatic",
        "reviewed",
        "development",
        "gallery_decision",
        "before_gallery",
        *ATTRIBUTION_COLS,
    ]
    base = qdl[
        [
            "review_id",
            "cohort",
            "sha1",
            "station_id",
            "qid",
            "origin",
            "wd_name",
            "wikidata_p373_categories",
            "wikidata_p373_any_shared",
            "wikidata_p373_shared_names",
            "pil_mode",
            "thumb_w",
            "thumb_h",
            "exif_orientation",
            "pass1_label",
            "zoom_inspected",
            "visual_decision",
            "subject_note",
            "reviewer_kind",
            "link_status",
            "link_note",
            "link_reviewer_kind",
        ]
    ].copy()
    base["thumb_sha256"] = disk_sha256
    base["thumb_bytes"] = pd.Series(disk_bytes, dtype="int64")
    base["thumb_fetched_utc"] = disk_fetched
    base["thumb_relpath"] = [f"data/raw/commons/thumbs/{s}.img" for s in base.sha1]
    base["thumb_w"] = base["thumb_w"].astype("int64")
    base["thumb_h"] = base["thumb_h"].astype("int64")
    base["exif_orientation"] = base["exif_orientation"].astype("int64")
    base["wikidata_p373_any_shared"] = _parse_bool_col(
        base.wikidata_p373_any_shared, "wikidata_p373_any_shared"
    )

    df = base.merge(
        triage[triage_cols], on="sha1", suffixes=("", "_tr"), validate="1:1"
    )
    for col in ("station_id", "qid", "origin"):
        if not (df[col] == df[f"{col}_tr"]).all():
            raise ValueError(f"Column {col} mismatch vs release triage.parquet")
        df = df.drop(columns=[f"{col}_tr"])

    df = df.rename(columns={"chromatic": "chromatic_pipeline", "top": "siglip_top"})

    st_cols = [
        "station_id",
        "name",
        "country",
        "continent",
        "lat",
        "lon",
        "count_id",
        "count_default",
        "has_coordinates",
        "code_conflict",
        "year_first_lit",
        "year_tower_built",
    ]
    df = df.merge(
        stations[st_cols].rename(columns={"name": "station_name"}),
        on="station_id",
        validate="m:1",
    )
    sa_cols = [
        "station_id",
        "count_default",
        "has_coordinates",
        "dated_first_light",
        "dated_tower",
        "dated_fresnel",
        "example_light_id",
        "listed_example_light_id",
    ]
    df = df.merge(
        assets[sa_cols], on="station_id", suffixes=("", "_sa"), validate="m:1"
    )
    if not (
        df.count_default
        & df.count_default_sa
        & df.has_coordinates
        & df.has_coordinates_sa
    ).all():
        raise ValueError("Found row outside count_default=True & has_coordinates=True")
    df = df.drop(columns=["count_default_sa", "has_coordinates_sa"])
    if df.station_id.isin(hero_stations).any():
        raise ValueError("Queued row overlaps hero_candidates.station_id")
    if df.count_id.isin(hero_count_ids).any():
        raise ValueError("Queued row overlaps hero_candidates.count_id")
    if df.code_conflict.any():
        raise ValueError("Unexpected code_conflict=True in queued rows")

    # Verify all 277 mapped fallback_p18 stations are present exactly once
    expected_fb = set(
        triage.loc[triage.fallback_p18 & triage.station_id.isin(map_ids), "sha1"]
    )
    if len(expected_fb) != 277 or set(df.loc[df.fallback_p18, "sha1"]) != expected_fb:
        raise ValueError("fallback_p18 mapped cohort mismatch")

    # Recompute prior veto and provenance flags fresh from validation CSVs
    df["prior_veto_sources"] = df.sha1.map(lambda s: "|".join(veto_reasons.get(s, [])))
    df["has_prior_veto"] = df.prior_veto_sources.ne("")
    df["in_blind_pairs"] = df.sha1.isin(bp_all)
    df["prior_nod_sources"] = df.sha1.map(lambda s: "|".join(prior_nod_map.get(s, [])))
    df["has_prior_nod"] = df.prior_nod_sources.ne("")
    df["has_example_light"] = df.example_light_id.notna()
    df["has_listed_example_light"] = df.listed_example_light_id.notna()

    # Check queue.csv veto agreement and byte-level non-leakage
    q_veto = _parse_bool_col(
        q.set_index("review_id").loc[df.review_id, "has_prior_veto"],
        "queue.has_prior_veto",
    ).values
    if not (df.has_prior_veto.values == q_veto).all():
        raise ValueError("Recomputed has_prior_veto differs from queue.csv")
    if (df.has_prior_veto & (df.visual_decision == "no_obvious_defect")).any():
        raise ValueError(
            "Prior-vetoed row cannot carry visual_decision=no_obvious_defect"
        )
    if (~df.has_prior_veto & df.thumb_sha256.isin(vetoed_sha256s)).any():
        raise ValueError("Unvetoed row shares thumb_sha256 with a prior-vetoed file")

    # Ensure every clean OK row is non-L (in fact RGB) and check P373 category rules
    ok = df[~df.has_prior_veto & (df.visual_decision == "no_obvious_defect")].copy()
    if (ok.pil_mode == "L").any():
        raise ValueError("1-channel PIL mode 'L' image passed no_obvious_defect")
    if not ok.thumb_sha256.is_unique:
        raise ValueError("Duplicate thumb_sha256 among no_obvious_defect rows")

    # Guard & version columns
    df["role"] = "visual_complement_only"
    df["is_strict_hero"] = False
    df["human_validated"] = False
    df["release_version"] = RELEASE_VERSION
    df["photo_extra_version"] = PHOTO_EXTRA_VERSION
    df["schema_version"] = SCHEMA_VERSION

    # 4. Select winners for available.parquet (at most 1 per station_id)
    avail_pool = df[
        ~df.has_prior_veto
        & (df.visual_decision == "no_obvious_defect")
        & df.link_status.isin(AVAILABLE_LINK_STATUSES)
    ].copy()

    # Enforce strict P373 / P18 consistency with link_status
    p373_avail = avail_pool[avail_pool.origin == "P373"]
    if not (p373_avail.link_status == "p373_title_corroborated").all():
        raise ValueError("P373 row in available pool without p373_title_corroborated")
    if not p373_avail.category_only.all():
        raise ValueError("P373 row has category_only=False")
    if p373_avail.wikidata_p373_any_shared.any():
        raise ValueError(
            "P373 row in available pool uses a shared Wikidata P373 category"
        )
    p18_avail = avail_pool[avail_pool.origin == "P18"]
    if not p18_avail.link_status.isin(
        ["p18_direct_verified", "p18_direct_generic_title"]
    ).all():
        raise ValueError("P18 row in available pool has unexpected link_status")
    if p18_avail.category_only.any():
        raise ValueError("P18 row has category_only=True")

    avail_pool["_rank_origin"] = (avail_pool.origin != "P18").astype(int)
    avail_pool["_rank_nod"] = (~avail_pool.has_prior_nod).astype(int)
    avail_pool = avail_pool.sort_values(
        ["_rank_origin", "_rank_nod", "joint_score", "sha1"],
        ascending=[True, True, False, True],
    )
    available = (
        avail_pool.drop_duplicates("station_id", keep="first")
        .drop(columns=["_rank_origin", "_rank_nod"])
        .copy()
    )
    available = available.sort_values(["station_id"], ascending=[True]).reset_index(
        drop=True
    )

    # Check that every not_evaluated_superseded_by_p18 row really has a P18 winner in available
    p18_winner_stations = set(available.loc[available.origin == "P18", "station_id"])
    sup_rows = df[df.link_status == "not_evaluated_superseded_by_p18"]
    if not sup_rows.station_id.isin(p18_winner_stations).all():
        raise ValueError(
            "not_evaluated_superseded_by_p18 row lacks a P18 winner in available.parquet"
        )

    available["gain_class"] = [
        "fallback_p18_visually_validated"
        if fb
        else ("new_p18_direct" if orig == "P18" else "new_p373_title_corroborated")
        for fb, orig in zip(available.fallback_p18, available.origin)
    ]
    available["is_truly_new_station"] = (
        available.gain_class != "fallback_p18_visually_validated"
    )

    # Verify zero fallback_p18 station accidentally tagged new_*
    fb_stations = set(df.loc[df.fallback_p18, "station_id"])
    if (available.station_id.isin(fb_stations) & available.is_truly_new_station).any():
        raise ValueError("fallback_p18 station marked as truly new")
    if not available.count_id.is_unique:
        raise ValueError("Duplicate count_id in available.parquet")
    if (
        not available.station_id.is_unique
        or not available.sha1.is_unique
        or not available.thumb_sha256.is_unique
    ):
        raise ValueError("Duplicate station_id/sha1/thumb_sha256 in available.parquet")

    # 5. Select separate ambiguous candidates (at most 1 per unserved station_id)
    avail_stations = set(available.station_id)
    amb_pool = df[
        ~df.has_prior_veto
        & (df.visual_decision == "no_obvious_defect")
        & df.link_status.isin(AMBIGUOUS_LINK_STATUSES)
        & ~df.station_id.isin(avail_stations)
    ].copy()
    amb_pool["_rank_origin"] = (amb_pool.origin != "P18").astype(int)
    amb_pool["_rank_nod"] = (~amb_pool.has_prior_nod).astype(int)
    amb_pool = amb_pool.sort_values(
        ["_rank_origin", "_rank_nod", "joint_score", "sha1"],
        ascending=[True, True, False, True],
    )
    ambiguous = (
        amb_pool.drop_duplicates("station_id", keep="first")
        .drop(columns=["_rank_origin", "_rank_nod"])
        .copy()
    )
    ambiguous = ambiguous.sort_values(["station_id"], ascending=[True]).reset_index(
        drop=True
    )
    ambiguous["candidate_origin_class"] = [
        "fallback_p18_station_risk"
        if fb
        else ("new_p18_station_risk" if orig == "P18" else "new_p373_ambiguous")
        for fb, orig in zip(ambiguous.fallback_p18, ambiguous.origin)
    ]
    ambiguous["is_truly_new_station"] = ~ambiguous.fallback_p18
    ambiguous["candidate_status"] = "held_ambiguous_do_not_auto_display"
    ambiguous["ambiguity_reason"] = ambiguous["link_note"]

    if (
        not ambiguous.station_id.is_unique
        or not ambiguous.sha1.is_unique
        or not ambiguous.thumb_sha256.is_unique
    ):
        raise ValueError("Duplicate identifier in ambiguous_candidates.parquet")

    # 6. Annotate publish_bucket across all 1,086 reviewed rows
    avail_rids = set(available.review_id)
    amb_rids = set(ambiguous.review_id)
    gain_by_rid = dict(zip(available.review_id, available.gain_class))
    amb_cls_by_rid = dict(zip(ambiguous.review_id, ambiguous.candidate_origin_class))

    buckets: list[str] = []
    for r in df[
        ["review_id", "has_prior_veto", "visual_decision", "station_id"]
    ].itertuples(index=False):
        if r.has_prior_veto:
            buckets.append("prior_veto_excluded")
        elif r.visual_decision != "no_obvious_defect":
            buckets.append("rejected_visual")
        elif r.review_id in avail_rids:
            buckets.append("available")
        elif r.review_id in amb_rids:
            buckets.append("ambiguous_candidate")
        elif r.station_id in avail_stations:
            buckets.append("superseded_by_station_winner")
        else:
            buckets.append("superseded_by_ambiguous_winner")

    reviewed = df.copy()
    reviewed["publish_bucket"] = buckets
    reviewed["gain_class"] = reviewed.review_id.map(
        lambda rid: gain_by_rid.get(rid, "")
    )
    reviewed["candidate_origin_class"] = reviewed.review_id.map(
        lambda rid: amb_cls_by_rid.get(rid, "")
    )
    cohort_rank = {c: i for i, c in enumerate(COHORT_ORDER)}
    reviewed["_cr"] = reviewed.cohort.map(cohort_rank)
    reviewed = (
        reviewed.sort_values(["_cr", "review_id"])
        .drop(columns=["_cr"])
        .reset_index(drop=True)
    )

    # Check exact partition of 1,086 reviewed rows
    if (reviewed.publish_bucket == "superseded_by_ambiguous_winner").any():
        raise ValueError("Unexpected superseded_by_ambiguous_winner row")

    # Canonical column order for published Parquet tables
    shared_cols = [
        "station_id",
        "qid",
        "count_id",
        "count_default",
        "has_coordinates",
        "station_name",
        "wd_name",
        "country",
        "continent",
        "lat",
        "lon",
        "year_first_lit",
        "year_tower_built",
        "dated_first_light",
        "dated_tower",
        "dated_fresnel",
        "has_example_light",
        "has_listed_example_light",
        "example_light_id",
        "listed_example_light_id",
        "role",
        "is_strict_hero",
        "human_validated",
        "reviewer_kind",
        "link_reviewer_kind",
        "release_version",
        "photo_extra_version",
        "schema_version",
        "review_id",
        "cohort",
        "origin",
        "category_only",
        "fallback_p18",
        "pass1_label",
        "zoom_inspected",
        "visual_decision",
        "subject_note",
        "link_status",
        "link_note",
        "wikidata_p373_categories",
        "wikidata_p373_any_shared",
        "in_blind_pairs",
        "development",
        "reviewed",
        "has_prior_nod",
        "prior_nod_sources",
        "chromatic_pipeline",
        "siglip_top",
        "joint_score",
        "p_exterior",
        "sha1",
        "thumb_sha256",
        "thumb_bytes",
        "thumb_fetched_utc",
        "thumb_relpath",
        "thumb_w",
        "thumb_h",
        "exif_orientation",
        "pil_mode",
        "license_complete",
        *ATTRIBUTION_COLS,
    ]
    avail_cols = [
        "station_id",
        "gain_class",
        "is_truly_new_station",
        *[c for c in shared_cols if c != "station_id"],
    ]
    amb_cols = [
        "station_id",
        "candidate_status",
        "candidate_origin_class",
        "is_truly_new_station",
        "ambiguity_reason",
        *[c for c in shared_cols if c != "station_id"],
    ]
    rev_cols = [
        "review_id",
        "cohort",
        "publish_bucket",
        "gain_class",
        "candidate_origin_class",
        "has_prior_veto",
        "prior_veto_sources",
        *[c for c in shared_cols if c not in ("review_id", "cohort")],
    ]

    available_out = available[avail_cols].copy()
    ambiguous_out = ambiguous[amb_cols].copy()
    reviewed_out = reviewed[rev_cols].copy()

    # Check closest pair distance among available stations (audit spatial proximity)
    coords = list(
        zip(
            available_out.review_id,
            available_out.station_id,
            available_out.station_name,
            available_out.lat,
            available_out.lon,
        )
    )
    min_pair = None
    close_pairs_150m: list[dict[str, Any]] = []
    for i in range(len(coords)):
        ri, si, ni, la1, lo1 = coords[i]
        for j in range(i + 1, len(coords)):
            rj, sj, nj, la2, lo2 = coords[j]
            if abs(la1 - la2) > 0.01:
                continue
            dist = _haversine_m(la1, lo1, la2, lo2)
            if min_pair is None or dist < min_pair["distance_m"]:
                min_pair = {
                    "a": [ri, si, ni],
                    "b": [rj, sj, nj],
                    "distance_m": round(dist, 2),
                }
            if dist < 150.0:
                close_pairs_150m.append(
                    {"a": [ri, si, ni], "b": [rj, sj, nj], "distance_m": round(dist, 2)}
                )

    # 7. Compute complete gain metrics and pool statistics
    l_exclusions, rem_pool = _compute_selection_pool_stats(
        triage=triage,
        map_ids=map_ids,
        hero_stations=hero_stations,
        assets_map=map_assets,
        vetoed_sha1s=vetoed_sha1s,
        bp_pass=bp_pass,
        prior_nod_sha1s=set(prior_nod_map.keys()),
        queued_sha1s=set(reviewed_out.sha1),
        available_station_ids=avail_stations,
        ambiguous_station_ids=set(ambiguous_out.station_id),
    )

    truly_new = available_out[available_out.is_truly_new_station]
    fb_val_df = available_out[~available_out.is_truly_new_station]
    map_n = len(map_ids)
    hero_plus_fb_056 = hero_mapped + 277
    hero_plus_all_avail = hero_mapped + len(available_out)
    hero_plus_strict_new = hero_mapped + len(truly_new)

    def subset_gain(mask_col: str) -> dict[str, Any]:
        sub_ids = set(map_assets.loc[map_assets[mask_col].astype(bool), "station_id"])
        univ = len(sub_ids)
        h = int(heroes.station_id.isin(sub_ids).sum())
        fb056 = int((triage.fallback_p18 & triage.station_id.isin(sub_ids)).sum())
        fbv = int(fb_val_df.station_id.isin(sub_ids).sum())
        tn = int(truly_new.station_id.isin(sub_ids).sum())
        tn_p18 = int(
            available_out.loc[
                available_out.gain_class == "new_p18_direct", "station_id"
            ]
            .isin(sub_ids)
            .sum()
        )
        tn_p373 = int(
            available_out.loc[
                available_out.gain_class == "new_p373_title_corroborated", "station_id"
            ]
            .isin(sub_ids)
            .sum()
        )
        return {
            "universe": univ,
            "release_056_hero": h,
            "release_056_hero_pct": _pct(h, univ),
            "release_056_fallback_p18_uncurated": fb056,
            "release_056_hero_plus_fallback_p18": h + fb056,
            "release_056_hero_plus_fallback_p18_pct": _pct(h + fb056, univ),
            "fallback_p18_visually_validated": fbv,
            "new_p18_direct": tn_p18,
            "new_p373_title_corroborated": tn_p373,
            "truly_new_total": tn,
            "available_total": fbv + tn,
            "hero_plus_available_total": h + fbv + tn,
            "hero_plus_available_pct": _pct(h + fbv + tn, univ),
            "hero_plus_056_fallback_plus_truly_new": h + fb056 + tn,
            "hero_plus_056_fallback_plus_truly_new_pct": _pct(h + fb056 + tn, univ),
        }

    map_assets["has_example_light"] = map_assets.example_light_id.notna()
    map_assets["has_listed_example_light"] = map_assets.listed_example_light_id.notna()
    map_assets["is_dated_either"] = (
        map_assets.dated_first_light | map_assets.dated_tower
    )

    cohort_table: dict[str, dict[str, int]] = {}
    for c in COHORT_ORDER:
        g = reviewed_out[reviewed_out.cohort == c]
        cohort_table[c] = {
            "queued_rows": len(g),
            "unique_stations": int(g.station_id.nunique()),
            "prior_veto_rows": int(g.has_prior_veto.sum()),
            "unvetoed_rows": int((~g.has_prior_veto).sum()),
            "zoom_inspected": int(g.zoom_inspected.sum()),
            "no_obvious_defect": int((g.visual_decision == "no_obvious_defect").sum()),
            "reject_crop": int((g.visual_decision == "reject_crop").sum()),
            "reject_scale": int((g.visual_decision == "reject_scale").sum()),
            "reject_light": int((g.visual_decision == "reject_light").sum()),
            "reject_quality": int((g.visual_decision == "reject_quality").sum()),
            "reject_subject": int((g.visual_decision == "reject_subject").sum()),
            "published_available": int((g.publish_bucket == "available").sum()),
            "published_ambiguous": int(
                (g.publish_bucket == "ambiguous_candidate").sum()
            ),
            "superseded_by_station_winner": int(
                (g.publish_bucket == "superseded_by_station_winner").sum()
            ),
        }

    p1_p2: dict[str, dict[str, int]] = {}
    ct = pd.crosstab(reviewed_out.pass1_label, reviewed_out.visual_decision)
    for idx in sorted(ct.index):
        p1_p2[str(idx)] = {
            str(col): int(ct.loc[idx, col]) for col in sorted(ct.columns)
        }

    fb_rev = reviewed_out[reviewed_out.fallback_p18]
    fb_disposition = {
        "total_mapped_fallback_p18": len(fb_rev),
        "prior_veto_excluded_in_blind_pairs": int(fb_rev.has_prior_veto.sum()),
        "unvetoed_total": int((~fb_rev.has_prior_veto).sum()),
        "unvetoed_rejected_visual": int(
            (
                ~fb_rev.has_prior_veto & (fb_rev.visual_decision != "no_obvious_defect")
            ).sum()
        ),
        "unvetoed_rejected_by_reason": {
            str(k): int(v)
            for k, v in fb_rev.loc[
                ~fb_rev.has_prior_veto
                & (fb_rev.visual_decision != "no_obvious_defect"),
                "visual_decision",
            ]
            .value_counts()
            .sort_index()
            .items()
        },
        "all_rejected_by_reason_incl_prior_veto": {
            str(k): int(v)
            for k, v in fb_rev.loc[
                fb_rev.visual_decision != "no_obvious_defect", "visual_decision"
            ]
            .value_counts()
            .sort_index()
            .items()
        },
        "visual_no_obvious_defect": int(
            (fb_rev.visual_decision == "no_obvious_defect").sum()
        ),
        "held_ambiguous_station_risk": int(
            (fb_rev.publish_bucket == "ambiguous_candidate").sum()
        ),
        "published_available_validated": int(
            (fb_rev.publish_bucket == "available").sum()
        ),
        "published_available_verified_link": int(
            (
                (fb_rev.publish_bucket == "available")
                & (fb_rev.link_status == "p18_direct_verified")
            ).sum()
        ),
        "published_available_generic_title": int(
            (
                (fb_rev.publish_bucket == "available")
                & (fb_rev.link_status == "p18_direct_generic_title")
            ).sum()
        ),
        "pass_rate_of_277_pct": _pct(
            int((fb_rev.publish_bucket == "available").sum()), 277
        ),
        "pass_rate_of_266_unvetoed_pct": _pct(
            int((fb_rev.publish_bucket == "available").sum()), 266
        ),
        "in_blind_pairs_total": int(fb_rev.in_blind_pairs.sum()),
        "prior_veto_review_ids": sorted(
            fb_rev.loc[fb_rev.has_prior_veto, "review_id"].tolist()
        ),
    }

    country_counts = available_out.country.fillna("<NULL>").value_counts()
    top_countries = [
        {"country": str(k), "count": int(v)} for k, v in country_counts.head(20).items()
    ]
    country_counts_new = truly_new.country.fillna("<NULL>").value_counts()
    top_countries_new = [
        {"country": str(k), "count": int(v)}
        for k, v in country_counts_new.head(20).items()
    ]

    small_thumbs = available_out[
        available_out[["thumb_w", "thumb_h"]].max(axis=1) < 400
    ]
    small_thumbs_list = [
        {
            "review_id": str(r.review_id),
            "station_id": str(r.station_id),
            "station_name": str(r.station_name),
            "thumb_w": int(r.thumb_w),
            "thumb_h": int(r.thumb_h),
            "width": int(r.width),
            "height": int(r.height),
        }
        for r in small_thumbs.itertuples(index=False)
    ]

    summary: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "photo_extra_version": PHOTO_EXTRA_VERSION,
        "release_version": RELEASE_VERSION,
        "role": "visual_complement_only",
        "is_strict_hero": False,
        "human_validated": False,
        "network_used": False,
        "modal_used": False,
        "recovery_057_overlap": 0,
        "prior_vetoes_lifted": 0,
        "prior_veto_distinct_sha1_global": len(vetoed_sha1s),
        "local_thumbs_total_files": len(list(THUMBS.glob("*.img"))),
        "release_triage_rows": len(triage),
        "release_thumbs_excluded_after_encoding": int(
            media_cov.get("excluded_after_encoding", -1)
        ),
        "release_thumbs_excluded_ambiguous_encoded": int(
            media_cov.get("excluded_ambiguous_encoded", -1)
        ),
        "release_thumbs_digest": str(media_cov.get("thumbs_digest", "")),
        "baseline_release_056": {
            "mapped_stations": map_n,
            "strict_hero_total": len(heroes),
            "strict_hero_mapped": hero_mapped,
            "strict_hero_mapped_pct": _pct(hero_mapped, map_n),
            "fallback_p18_total": int(triage.fallback_p18.sum()),
            "fallback_p18_mapped": 277,
            "hero_plus_fallback_p18_mapped": hero_plus_fb_056,
            "hero_plus_fallback_p18_mapped_pct": _pct(hero_plus_fb_056, map_n),
        },
        "review_counts": {
            "queued_rows": len(reviewed_out),
            "queued_unique_stations": int(reviewed_out.station_id.nunique()),
            "queued_prior_veto_rows": int(reviewed_out.has_prior_veto.sum()),
            "queued_unvetoed_rows": int((~reviewed_out.has_prior_veto).sum()),
            "pass1_contact_sheets_inspected": 48,
            "pass2_zoom_sheets_inspected": 72,
            "pass2_zoom_images_inspected": int(reviewed_out.zoom_inspected.sum()),
            "visual_decision_counts": {
                k: int((reviewed_out.visual_decision == k).sum())
                for k in DECISION_CODES
            },
            "link_status_counts_on_nod": {
                k: int((reviewed_out.link_status == k).sum()) for k in LINK_STATUS_CODES
            },
            "publish_bucket_counts": {
                str(k): int(v)
                for k, v in reviewed_out.publish_bucket.value_counts()
                .sort_index()
                .items()
            },
            "pass1_to_pass2_matrix": p1_p2,
            "by_cohort": cohort_table,
            "pil_mode_L_exclusions_in_selection": l_exclusions,
        },
        "published_counts": {
            "available_rows": len(available_out),
            "available_unique_stations": int(available_out.station_id.nunique()),
            "available_by_gain_class": {
                k: int((available_out.gain_class == k).sum()) for k in GAIN_CLASS_ORDER
            },
            "available_truly_new_stations": len(truly_new),
            "available_by_origin": {
                str(k): int(v)
                for k, v in available_out.origin.value_counts().sort_index().items()
            },
            "available_by_link_status": {
                k: int((available_out.link_status == k).sum())
                for k in AVAILABLE_LINK_STATUSES
            },
            "available_by_gain_class_and_link_status": {
                f"{gc}__{ls}": int(
                    (
                        (available_out.gain_class == gc)
                        & (available_out.link_status == ls)
                    ).sum()
                )
                for gc in GAIN_CLASS_ORDER
                for ls in AVAILABLE_LINK_STATUSES
                if (
                    (available_out.gain_class == gc) & (available_out.link_status == ls)
                ).any()
            },
            "available_by_subject_note": {
                str(k): int(v)
                for k, v in available_out.subject_note.value_counts()
                .sort_index()
                .items()
            },
            "available_by_license": {
                str(k): int(v)
                for k, v in available_out.LicenseShortName.value_counts()
                .sort_index()
                .items()
            },
            "available_by_continent": {
                str(k): int(v)
                for k, v in available_out.continent.fillna("<NULL>")
                .value_counts()
                .sort_index()
                .items()
            },
            "available_distinct_countries_nonnull": int(
                available_out.country.dropna().nunique()
            ),
            "available_null_country_rows": int(available_out.country.isna().sum()),
            "available_top20_countries": top_countries,
            "truly_new_top20_countries": top_countries_new,
            "available_in_blind_pairs": int(available_out.in_blind_pairs.sum()),
            "available_in_development": int(available_out.development.sum()),
            "available_chromatic_pipeline_false_rescued": int(
                (~available_out.chromatic_pipeline).sum()
            ),
            "available_siglip_top8_rescued": int((available_out.siglip_top == 8).sum()),
            "available_siglip_top0": int((available_out.siglip_top == 0).sum()),
            "available_siglip_other_top": int(
                (~available_out.siglip_top.isin([0, 8])).sum()
            ),
            "available_small_native_thumbs_lt400": small_thumbs_list,
            "available_closest_station_pair": min_pair,
            "available_pairs_within_150m": close_pairs_150m,
            "ambiguous_candidates_rows": len(ambiguous_out),
            "ambiguous_candidates_by_origin_class": {
                str(k): int(v)
                for k, v in ambiguous_out.candidate_origin_class.value_counts()
                .sort_index()
                .items()
            },
            "ambiguous_candidates_by_link_status": {
                k: int((ambiguous_out.link_status == k).sum())
                for k in AMBIGUOUS_LINK_STATUSES
            },
            "ambiguous_candidates_truly_new_stations": int(
                ambiguous_out.is_truly_new_station.sum()
            ),
            "ambiguous_candidates_in_blind_pairs": int(
                ambiguous_out.in_blind_pairs.sum()
            ),
            "ambiguous_candidates_in_development": int(ambiguous_out.development.sum()),
        },
        "coverage_gain_mapped": {
            "mapped_stations": map_n,
            "hero_056_only": hero_mapped,
            "hero_056_only_pct": _pct(hero_mapped, map_n),
            "hero_056_plus_uncurated_fallback_p18": hero_plus_fb_056,
            "hero_056_plus_uncurated_fallback_p18_pct": _pct(hero_plus_fb_056, map_n),
            "hero_056_plus_all_available_validated": hero_plus_all_avail,
            "hero_056_plus_all_available_validated_pct": _pct(
                hero_plus_all_avail, map_n
            ),
            "hero_056_plus_strict_link_available": hero_mapped
            + int(
                available_out.link_status.isin(
                    ["p18_direct_verified", "p373_title_corroborated"]
                ).sum()
            ),
            "hero_056_plus_strict_link_available_pct": _pct(
                hero_mapped
                + int(
                    available_out.link_status.isin(
                        ["p18_direct_verified", "p373_title_corroborated"]
                    ).sum()
                ),
                map_n,
            ),
            "hero_056_plus_truly_new_only": hero_plus_strict_new,
            "hero_056_plus_truly_new_only_pct": _pct(hero_plus_strict_new, map_n),
            "hero_056_plus_uncurated_fallback_p18_plus_truly_new": hero_plus_fb_056
            + len(truly_new),
            "hero_056_plus_uncurated_fallback_p18_plus_truly_new_pct": _pct(
                hero_plus_fb_056 + len(truly_new), map_n
            ),
            "relative_lift_over_2515_heroes_all_available_pct": _pct(
                len(available_out), hero_mapped
            ),
            "relative_lift_over_2515_heroes_truly_new_pct": _pct(
                len(truly_new), hero_mapped
            ),
            "relative_lift_over_2792_hero_plus_fb_truly_new_pct": _pct(
                len(truly_new), hero_plus_fb_056
            ),
            "net_delta_vs_2792_if_dropping_154_unvalidated_fb": len(truly_new)
            - (277 - len(fb_val_df)),
            "subsets": {
                "dated_first_light": subset_gain("dated_first_light"),
                "dated_tower": subset_gain("dated_tower"),
                "dated_either": subset_gain("is_dated_either"),
                "dated_fresnel": subset_gain("dated_fresnel"),
                "has_example_light": subset_gain("has_example_light"),
                "has_listed_example_light": subset_gain("has_listed_example_light"),
            },
        },
        "fallback_p18_disposition": fb_disposition,
        "remaining_unqueued_unvetoed_truly_new_pool": rem_pool,
        "tie_break_rule": [
            "origin == 'P18' before 'P373'",
            "P373 requires link_status == 'p373_title_corroborated' and wikidata_p373_any_shared == False",
            "has_prior_nod == True (dated_alternatives/recovery_053/054/056) before False",
            "joint_score DESC",
            "sha1 ASC",
        ],
        "input_hashes": dict(sorted(input_hashes.items())),
    }

    # 8. Write all artifacts deterministically (no wall-clock timestamps)
    PROC_OUT.mkdir(parents=True, exist_ok=True)
    _write_parquet_atomic(available_out, PROC_OUT / "available.parquet")
    _write_parquet_atomic(ambiguous_out, PROC_OUT / "ambiguous_candidates.parquet")
    _write_parquet_atomic(reviewed_out, PROC_OUT / "reviewed_all.parquet")
    write_json_atomic(PROC_OUT / "summary.json", summary)
    _write_text_atomic(_build_notice(summary), PROC_OUT / "NOTICE.txt")

    payload_files = [
        "NOTICE.txt",
        "ambiguous_candidates.parquet",
        "available.parquet",
        "reviewed_all.parquet",
        "summary.json",
    ]
    file_entries: dict[str, dict[str, Any]] = {}
    for fname in payload_files:
        p = PROC_OUT / fname
        file_entries[fname] = {
            "bytes": int(p.stat().st_size),
            "sha256": sha256_file(p),
        }

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "photo_extra_version": PHOTO_EXTRA_VERSION,
        "release_version": RELEASE_VERSION,
        "role": "visual_complement_only",
        "release_ready": False,
        "is_strict_hero": False,
        "human_validated": False,
        "not_for_navigation": True,
        "network_used": False,
        "modal_used": False,
        "prior_vetoes_lifted": 0,
        "table_rows": {
            "available.parquet": len(available_out),
            "ambiguous_candidates.parquet": len(ambiguous_out),
            "reviewed_all.parquet": len(reviewed_out),
        },
        "files": file_entries,
        "release_056_sha256sums": input_hashes["data/processed/release/SHA256SUMS"],
        "release_056_manifest_sha256": input_hashes[
            "data/processed/release/manifest.json"
        ],
        "release_056_triage_sha256": input_hashes[
            "data/processed/release/hybrid/triage.parquet"
        ],
        "release_056_thumbs_digest": str(media_cov.get("thumbs_digest", "")),
        "decision_inputs": {
            "pipeline/photo_extra/queue.csv": input_hashes[
                "pipeline/photo_extra/queue.csv"
            ],
            "pipeline/photo_extra/decisions.csv": input_hashes[
                "pipeline/photo_extra/decisions.csv"
            ],
            "pipeline/photo_extra/link_audit.csv": input_hashes[
                "pipeline/photo_extra/link_audit.csv"
            ],
        },
    }
    write_json_atomic(PROC_OUT / "manifest.json", manifest)

    sum_files = sorted([*payload_files, "manifest.json"])
    sums_lines = [f"{sha256_file(PROC_OUT / fname)}  {fname}" for fname in sum_files]
    _write_text_atomic("\n".join(sums_lines) + "\n", PROC_OUT / "SHA256SUMS")

    print(
        f"Built photo_extra {PHOTO_EXTRA_VERSION} -> {PROC_OUT}\n"
        f"  available.parquet:            {len(available_out)} rows "
        f"(fb_val={summary['published_counts']['available_by_gain_class']['fallback_p18_visually_validated']}, "
        f"new_p18={summary['published_counts']['available_by_gain_class']['new_p18_direct']}, "
        f"new_p373={summary['published_counts']['available_by_gain_class']['new_p373_title_corroborated']})\n"
        f"  ambiguous_candidates.parquet: {len(ambiguous_out)} rows\n"
        f"  reviewed_all.parquet:         {len(reviewed_out)} rows\n"
        f"  prior_vetoes_lifted:          0\n"
        f"  closest available pair (m):   {min_pair}"
    )
    return summary


if __name__ == "__main__":
    build_all()
