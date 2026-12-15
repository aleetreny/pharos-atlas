"""Read-only loaders, integrity checks, and prior-veto registries for photo_extra."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
PKG = Path(__file__).resolve().parent

RELEASE = ROOT / "data/processed/release"
VALIDATION = ROOT / "research/validation"
THUMBS = ROOT / "data/raw/commons/thumbs"
WIKIDATA = ROOT / "data/processed/wikidata.parquet"
COMMONS_P18 = ROOT / "data/processed/commons.parquet"
COMMONS_P373 = ROOT / "data/processed/commons_p373.parquet"

RAW_OUT = ROOT / "data/raw/photo_extra"
PROC_OUT = ROOT / "data/processed/photo_extra"
LOCAL_OUT = ROOT / "_local/photo_extra"

DECISION_CODES = (
    "no_obvious_defect",
    "reject_crop",
    "reject_scale",
    "reject_light",
    "reject_subject",
    "reject_quality",
)

LINK_STATUS_CODES = (
    "p18_direct_verified",
    "p18_direct_generic_title",
    "p18_direct_mismatch_or_risk",
    "p373_title_corroborated",
    "p373_ambiguous_identity",
    "not_evaluated_superseded_by_p18",
)

ATTRIBUTION_COLS = [
    "requested_title",
    "title",
    "descriptionurl",
    "url",
    "thumburl",
    "mime",
    "width",
    "height",
    "DateTimeOriginal",
    "Credit",
    "Artist",
    "LicenseShortName",
    "UsageTerms",
    "LicenseUrl",
    "Copyrighted",
    "Restrictions",
    "Attribution",
]

RELEASE_FILES_USED = [
    "manifest.json",
    "global/stations.parquet",
    "global/station_assets.parquet",
    "hybrid/hero_candidates.parquet",
    "hybrid/shortlist.parquet",
    "hybrid/triage.parquet",
    "hybrid/media_coverage.json",
]

VALIDATION_FILES_USED = [
    "gallery.csv",
    "dated_alternatives.csv",
    "recovery_053.csv",
    "recovery_054.csv",
    "recovery_056.csv",
    "recovery_057_targets.csv",
    "triage_development.csv",
    "photo_review.csv",
    "fine_review.csv",
    "blind_pairs.csv",
    "blind_photo.csv",
    "blind_tint.csv",
]

PROCESSED_AUX_USED = [
    "data/processed/wikidata.parquet",
    "data/processed/commons.parquet",
    "data/processed/commons_p373.parquet",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def verify_release_anchors() -> dict[str, str]:
    """Verify every release 0.5.6 file we read matches data/processed/release/SHA256SUMS."""
    sums_path = RELEASE / "SHA256SUMS"
    expected: dict[str, str] = {}
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, rel = line.split("  ", 1)
        expected[rel] = digest
    manifest = json.loads((RELEASE / "manifest.json").read_bytes())
    if manifest.get("schema_version") != "0.5.6":
        raise ValueError(
            f"Expected release 0.5.6, got {manifest.get('schema_version')!r}"
        )
    verified: dict[str, str] = {}
    for rel in RELEASE_FILES_USED:
        if rel not in expected:
            raise KeyError(f"Missing {rel} in release SHA256SUMS")
        actual = sha256_file(RELEASE / rel)
        if actual != expected[rel]:
            raise ValueError(
                f"Release integrity mismatch for {rel}: {actual} != {expected[rel]}"
            )
        verified[f"data/processed/release/{rel}"] = actual
    verified["data/processed/release/SHA256SUMS"] = sha256_file(sums_path)
    return verified


def load_prior_vetoes() -> dict[str, Any]:
    """Collect every explicit prior editorial veto across all validation tables without lifting any."""
    reasons: dict[str, list[str]] = defaultdict(list)

    def add(sha1: str, tag: str) -> None:
        if tag not in reasons[sha1]:
            reasons[sha1].append(tag)

    for fname in (
        "gallery.csv",
        "dated_alternatives.csv",
        "recovery_053.csv",
        "recovery_054.csv",
        "recovery_056.csv",
    ):
        df = pd.read_csv(VALIDATION / fname, dtype=str)
        stem = fname[:-4]
        for r in df[df.decision != "no_obvious_defect"].itertuples():
            add(r.sha1, f"{stem}:{r.decision}")

    for fname, col in (
        ("triage_development.csv", "commons_sha1"),
        ("photo_review.csv", "sha1"),
        ("fine_review.csv", "sha1"),
    ):
        df = pd.read_csv(VALIDATION / fname)
        stem = fname[:-4]
        for r in df.itertuples():
            s = getattr(r, col)
            if int(r.exterior_candidate) == 0:
                add(s, f"{stem}:exterior_candidate=0")
            if int(r.visibly_monochrome) == 1:
                add(s, f"{stem}:visibly_monochrome=1")

    bp = pd.read_csv(VALIDATION / "blind_pairs.csv")
    bph = pd.read_csv(VALIDATION / "blind_photo.csv")
    bt = pd.read_csv(VALIDATION / "blind_tint.csv")
    bpm = bp.merge(
        bph[["case", "exterior_candidate", "visibly_monochrome"]],
        left_on="photo_id",
        right_on="case",
        validate="1:1",
    ).merge(
        bt[["case", "colour_evident"]],
        left_on="tint_id",
        right_on="case",
        validate="1:1",
    )
    if len(bpm) != len(bp):
        raise ValueError("Failed to join blind_pairs with blind_photo/blind_tint")
    for r in bpm.itertuples():
        if int(r.exterior_candidate) == 0:
            add(r.sha1, "blind_photo:exterior_candidate=0")
        if int(r.visibly_monochrome) == 1:
            add(r.sha1, "blind_photo:visibly_monochrome=1")
        if int(r.colour_evident) == 0:
            add(r.sha1, "blind_tint:colour_evident=0")

    prior_nod_sources: dict[str, list[str]] = defaultdict(list)
    for fname in (
        "dated_alternatives.csv",
        "recovery_053.csv",
        "recovery_054.csv",
        "recovery_056.csv",
    ):
        df = pd.read_csv(VALIDATION / fname, dtype=str)
        stem = fname[:-4]
        for s in df.loc[df.decision == "no_obvious_defect", "sha1"]:
            prior_nod_sources[s].append(stem)

    bp_all = set(bpm.sha1)
    bp_pass = set(
        bpm.loc[
            (bpm.exterior_candidate == 1)
            & (bpm.visibly_monochrome == 0)
            & (bpm.colour_evident == 1),
            "sha1",
        ]
    )

    return {
        "veto_reasons": {k: sorted(v) for k, v in reasons.items()},
        "prior_nod_sources": {k: sorted(v) for k, v in prior_nod_sources.items()},
        "blind_pairs_all": bp_all,
        "blind_pairs_pass": bp_pass,
    }


def load_thumb_meta(sha1: str) -> dict[str, Any]:
    """Read and cryptographically verify a local thumbnail against its .img.meta.json."""
    img_path = THUMBS / f"{sha1}.img"
    meta_path = THUMBS / f"{sha1}.img.meta.json"
    if not img_path.exists() or not meta_path.exists():
        raise FileNotFoundError(f"Missing local thumbnail or metadata for {sha1}")
    meta = json.loads(meta_path.read_bytes())
    actual_sha256 = sha256_file(img_path)
    actual_bytes = img_path.stat().st_size
    if actual_sha256 != meta["sha256"]:
        raise ValueError(
            f"Thumbnail SHA-256 mismatch for {sha1}: {actual_sha256} != {meta['sha256']}"
        )
    if actual_bytes != int(meta["bytes"]):
        raise ValueError(
            f"Thumbnail size mismatch for {sha1}: {actual_bytes} != {meta['bytes']}"
        )
    return {
        "thumb_sha256": actual_sha256,
        "thumb_bytes": actual_bytes,
        "thumb_fetched_utc": str(meta.get("fetched_utc", "")),
        "meta_url": str(meta.get("url", "")),
        "meta_license": str(meta.get("license", "")),
    }


def load_wikidata_categories() -> tuple[dict[str, list[str]], set[str], dict[str, str]]:
    """Return (qid -> sorted P373 categories, categories shared across >1 QID, qid -> wd_name)."""
    wd = pd.read_parquet(WIKIDATA, columns=["source_id", "name", "category"])
    qid_cats: dict[str, list[str]] = {}
    cat_qids: dict[str, set[str]] = defaultdict(set)
    qid_name: dict[str, str] = {}
    for r in wd.itertuples():
        qid = str(r.source_id)
        qid_name[qid] = "" if pd.isna(r.name) else str(r.name)
        vals: list[str] = []
        raw_cat = r.category
        if raw_cat is not None:
            items = (
                raw_cat
                if (
                    hasattr(raw_cat, "__iter__")
                    and not isinstance(raw_cat, (str, bytes))
                )
                else [raw_cat]
            )
            for c in items:
                if pd.notna(c) and str(c).strip():
                    cs = str(c).strip()
                    vals.append(cs)
                    cat_qids[cs].add(qid)
        qid_cats[qid] = sorted(set(vals))
    shared = {c for c, qs in cat_qids.items() if len(qs) > 1}
    return qid_cats, shared, qid_name


def load_release_tables() -> dict[str, pd.DataFrame]:
    return {
        "stations": pd.read_parquet(RELEASE / "global/stations.parquet"),
        "station_assets": pd.read_parquet(RELEASE / "global/station_assets.parquet"),
        "heroes": pd.read_parquet(RELEASE / "hybrid/hero_candidates.parquet"),
        "triage": pd.read_parquet(RELEASE / "hybrid/triage.parquet"),
    }


def load_recovery_057_sha1s() -> set[str]:
    df = pd.read_csv(VALIDATION / "recovery_057_targets.csv", dtype=str)
    return set(df.sha1)


def license_ok_series(df: pd.DataFrame) -> pd.Series:
    return (
        (
            df.LicenseShortName.isin(["Public domain", "CC0"])
            | (
                df.LicenseShortName.str.startswith("CC BY", na=False)
                & df.LicenseUrl.str.startswith(("http://", "https://"), na=False)
            )
        )
        & df.Artist.fillna("").str.strip().ne("")
        & df.Restrictions.fillna("").eq("")
        & df.descriptionurl.notna()
        & df.url.notna()
        & df.thumburl.notna()
        & df.UsageTerms.fillna("").str.strip().ne("")
    )


def all_vetoed_thumb_sha256s(veto_sha1s: set[str]) -> set[str]:
    """Read recorded .img.meta.json sha256 for every vetoed sha1 present in thumbs/."""
    out: set[str] = set()
    for s in veto_sha1s:
        mp = THUMBS / f"{s}.img.meta.json"
        if mp.exists():
            out.add(json.loads(mp.read_bytes())["sha256"])
    return out
