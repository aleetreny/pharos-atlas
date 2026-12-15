"""Shared configuration, HTTP politeness, SHA-256 hashing, and disk-budget guards for pipeline/archives."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

REPO_ROOT = Path(__file__).resolve().parents[2]
PIPELINE_DIR = REPO_ROOT / "pipeline" / "archives"
RAW_ARCHIVES_DIR = REPO_ROOT / "data" / "raw" / "archives"
PROCESSED_ARCHIVES_DIR = REPO_ROOT / "data" / "processed" / "archives"
RESEARCH_DOC_PATH = REPO_ROOT / "research" / "archives.md"

# Local operational disk-usage guard from the initial download task (configurable, not a repo-wide mandate).
MAX_TOTAL_BYTES = int(os.environ.get("PHAROS_ARCHIVES_MAX_BYTES", str(6 * 1024 * 1024 * 1024)))
SAFETY_CEILING_BYTES = int(os.environ.get("PHAROS_ARCHIVES_SAFETY_BYTES", str(int(5.6 * 1024 * 1024 * 1024))))

USER_AGENT = (
    "PharosAtlas-HistoricalArchives/1.0 "
    "(Academic Historical Maritime Safety & Optics Research; polite-rate-limited)"
)


def find_poppler_bin(name: str) -> str:
    """Resolve a Poppler CLI binary (pdfinfo, pdftotext, pdftoppm) portably via PATH with common fallbacks."""
    found = shutil.which(name)
    if found:
        return found
    for prefix in ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"):
        cand = Path(prefix) / name
        if cand.exists():
            return str(cand)
    return name


def to_repo_relative(path: Path | str | None) -> str | None:
    """Serialize a repository path as a portable POSIX relative path when inside REPO_ROOT."""
    if path is None:
        return None
    p = Path(path)
    if not p.is_absolute():
        return p.as_posix()
    try:
        return p.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        s = p.as_posix()
        for marker in ("data/raw/archives/", "data/processed/archives/", "pipeline/archives/"):
            idx = s.find(marker)
            if idx != -1:
                return s[idx:]
        return s


def resolve_repo_path(path: Path | str | None) -> Path | None:
    """Resolve a portable repo-relative (or legacy absolute) path against REPO_ROOT."""
    if path is None:
        return None
    s = str(path).strip()
    if not s or s.lower() == "none":
        return None
    p = Path(s)
    if not p.is_absolute():
        return REPO_ROOT / p
    if p.exists():
        return p
    # Gracefully rebase legacy hardcoded absolute paths onto the active REPO_ROOT
    posix = p.as_posix()
    for marker in ("data/raw/archives/", "data/processed/archives/", "pipeline/archives/"):
        idx = posix.find(marker)
        if idx != -1:
            return REPO_ROOT / posix[idx:]
    return p


def ensure_dirs() -> None:
    """Create allowed raw/processed subdirectories if missing."""
    for sub in ("catalogs", "volumes", "pages_pilot_100", "gazetteers"):
        (RAW_ARCHIVES_DIR / sub).mkdir(parents=True, exist_ok=True)
    for sub in ("index", "pilot_100", "extracted", "validation", "geocoded", "manifests"):
        (PROCESSED_ARCHIVES_DIR / sub).mkdir(parents=True, exist_ok=True)


def build_session(
    backoff_factor: float = 1.0,
    total_retries: int = 3,
    extra_headers: dict[str, str] | None = None,
) -> requests.Session:
    """Create a polite requests.Session with retry on transient 5xx/429 errors (never bypassing 403/blocks)."""
    session = requests.Session()
    retry = Retry(
        total=total_retries,
        read=total_retries,
        connect=total_retries,
        backoff_factor=backoff_factor,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("HEAD", "GET"),
        respect_retry_after_header=True,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/plain, application/xml, text/xml, */*",
    }
    if extra_headers:
        headers.update(extra_headers)
    session.headers.update(headers)
    return session


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Compute hex SHA-256 digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(data: bytes) -> str:
    """Compute hex SHA-256 digest of in-memory bytes."""
    return hashlib.sha256(data).hexdigest()


def compute_archives_disk_usage() -> dict[str, int]:
    """Measure exact bytes used in data/raw/archives and data/processed/archives."""
    raw_bytes = sum(
        p.stat().st_size for p in RAW_ARCHIVES_DIR.rglob("*") if p.is_file()
    ) if RAW_ARCHIVES_DIR.exists() else 0
    proc_bytes = sum(
        p.stat().st_size for p in PROCESSED_ARCHIVES_DIR.rglob("*") if p.is_file()
    ) if PROCESSED_ARCHIVES_DIR.exists() else 0
    return {
        "raw_bytes": raw_bytes,
        "processed_bytes": proc_bytes,
        "total_bytes": raw_bytes + proc_bytes,
        "remaining_to_safety_bytes": max(0, SAFETY_CEILING_BYTES - (raw_bytes + proc_bytes)),
        "remaining_to_hard_cap_bytes": max(0, MAX_TOTAL_BYTES - (raw_bytes + proc_bytes)),
    }


def assert_within_budget(additional_bytes: int = 0) -> None:
    """Raise RuntimeError if adding `additional_bytes` would exceed SAFETY_CEILING_BYTES."""
    usage = compute_archives_disk_usage()
    projected = usage["total_bytes"] + additional_bytes
    if projected > SAFETY_CEILING_BYTES:
        raise RuntimeError(
            f"Disk budget guard triggered: projected {projected:,} bytes exceeds "
            f"safety ceiling {SAFETY_CEILING_BYTES:,} bytes (hard limit {MAX_TOTAL_BYTES:,})."
        )


def polite_sleep(seconds: float = 0.35) -> None:
    """Respectful pause between external archive HTTP calls."""
    if seconds > 0:
        time.sleep(seconds)


def write_json(path: Path, payload: Any) -> str:
    """Write deterministic UTF-8 JSON and return its SHA-256."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=False) + "\n"
    path.write_text(text, encoding="utf-8")
    return sha256_file(path)
