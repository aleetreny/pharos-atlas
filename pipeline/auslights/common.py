"""Shared constants, SHA-256 helpers, polite cached HTTP fetcher, and hard size cap."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data" / "raw" / "auslights"
PROC_DIR = ROOT / "data" / "processed" / "auslights"
RESEARCH_MD_PATH = ROOT / "research" / "auslights.md"

# Read-only external inputs (NEVER modified by this pipeline).
RELEASE_STATIONS_PATH = ROOT / "data" / "processed" / "reference_040" / "global" / "stations.parquet"
RELEASE_MEMBERSHIP_PATH = ROOT / "data" / "processed" / "reference_040" / "global" / "membership.parquet"
CHRONICLES_VIC_CACHE_DIR = ROOT / "data" / "raw" / "chronicles" / "vic_heritage_au" / "places"
AMSA_ATON_CACHE_PATH = ROOT / "data" / "raw" / "national" / "au_amsa" / "aton" / "page_0000.json"

# Hard safety cap strictly below the 450 MB selective download limit.
MAX_RAW_BYTES = 420 * 1024 * 1024
UA = "PharosAtlas/0.1 (academic lighthouse chronology research; https://github.com/aleetreny/pharos-atlas)"

_LAST_HOST_TS: dict[str, float] = {}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def write_json_atomic(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.part")
    tmp.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(
        {
            "User-Agent": UA,
            "Accept": "application/json,text/html,application/xml,application/pdf;q=0.9,*/*;q=0.5",
            "Accept-Language": "en-AU,en;q=0.9",
        }
    )
    return s


def _polite_wait(url: str, delay_s: float) -> None:
    host = urlparse(url).netloc.lower()
    now = time.monotonic()
    last = _LAST_HOST_TS.get(host, 0.0)
    wait = delay_s - (now - last)
    if wait > 0:
        time.sleep(wait)
    _LAST_HOST_TS[host] = time.monotonic()


def fetch_cached(
    session: requests.Session,
    rel_path: str,
    url: str,
    *,
    license_id: str,
    delay_s: float = 0.4,
    timeout: int = 60,
    attempts: int = 3,
    expect_pdf: bool = False,
    expect_json: bool = False,
) -> tuple[Path | None, dict[str, Any]]:
    """Polite, resumable, SHA-256-verified fetch that respects 401/403/451 blocks and hard byte cap."""
    path = RAW_DIR / rel_path
    meta_path = path.with_name(path.name + ".meta.json")
    if path.exists() and meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta.get("sha256") == sha256_file(path) and meta.get("url") == url:
            return path, meta

    current_bytes = dir_size_bytes(RAW_DIR)
    if current_bytes >= MAX_RAW_BYTES:
        raise RuntimeError(f"Raw auslights size cap reached ({current_bytes} bytes >= {MAX_RAW_BYTES})")

    path.parent.mkdir(parents=True, exist_ok=True)
    last_err = ""
    last_status: int | None = None

    for attempt in range(attempts):
        _polite_wait(url, delay_s)
        try:
            resp = session.get(url, timeout=timeout, allow_redirects=True)
            last_status = resp.status_code
            if resp.status_code in (401, 403, 404, 410, 451):
                return None, {
                    "path": str(path.relative_to(ROOT)),
                    "url": url,
                    "resolved_url": resp.url,
                    "license": license_id,
                    "http_status": resp.status_code,
                    "error": f"HTTP {resp.status_code} (not bypassed)",
                    "fetched_utc": datetime.now(timezone.utc).isoformat(),
                }
            if resp.status_code >= 500 or resp.status_code == 429:
                last_err = f"HTTP {resp.status_code}"
                time.sleep(min(8.0, 1.5 * (attempt + 1)))
                continue
            resp.raise_for_status()
            content = resp.content
            if current_bytes + len(content) > MAX_RAW_BYTES:
                raise RuntimeError(
                    f"Download of {rel_path} ({len(content)} B) would exceed hard cap {MAX_RAW_BYTES} B"
                )
            if expect_pdf and not content.startswith(b"%PDF"):
                last_err = f"Expected PDF header, got {content[:24]!r}"
                continue
            if expect_json:
                json.loads(content.decode("utf-8"))
            tmp = path.with_name(f"{path.name}.{os.getpid()}.part")
            tmp.write_bytes(content)
            tmp.replace(path)
            digest = sha256_bytes(content)
            meta = {
                "path": str(path.relative_to(ROOT)),
                "url": url,
                "resolved_url": resp.url,
                "license": license_id,
                "http_status": resp.status_code,
                "content_type": resp.headers.get("content-type", ""),
                "bytes": len(content),
                "sha256": digest,
                "fetched_utc": datetime.now(timezone.utc).isoformat(),
            }
            write_json_atomic(meta_path, meta)
            return path, meta
        except Exception as exc:
            last_err = f"{type(exc).__name__}: {exc}"
            time.sleep(min(8.0, 1.5 * (attempt + 1)))

    return None, {
        "path": str(path.relative_to(ROOT)),
        "url": url,
        "license": license_id,
        "http_status": last_status,
        "error": last_err,
        "fetched_utc": datetime.now(timezone.utc).isoformat(),
    }


def normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def strip_html(html_text: str) -> str:
    s = re.sub(r"<script[^>]*>.*?</script>", " ", html_text, flags=re.S | re.I)
    s = re.sub(r"<style[^>]*>.*?</style>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<(br|p|div|li|tr|h[1-6])[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    import html as _html

    s = _html.unescape(s)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in s.splitlines()]
    return "\n".join(ln for ln in lines if ln)
