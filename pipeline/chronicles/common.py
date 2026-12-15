"""Shared utilities for polite, resumable, SHA-256-verified chronicles ingestion and parsing."""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data" / "raw" / "chronicles"
PROC_DIR = ROOT / "data" / "processed" / "chronicles"
PHAROS_GLOBAL_PATH = ROOT / "data" / "processed" / "global" / "PharosGlobal.parquet"
RESEARCH_MD_PATH = ROOT / "research" / "chronicles.md"

# Hard safety cap strictly below the 1 GB raw corpus limit.
MAX_RAW_BYTES = 950 * 1024 * 1024
UA = "PharosAtlas/0.1 (historical research; https://github.com/aleetreny/pharos-atlas)"

_LAST_HOST_TS: dict[str, float] = {}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json_atomic(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.part")
    tmp.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(
        {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.8,*/*;q=0.5",
            "Accept-Language": "en-US,en;q=0.9",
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
    fetch_url: str,
    *,
    canonical_url: str,
    license_id: str,
    archive_url: str | None = None,
    delay_s: float = 0.35,
    timeout: int = 30,
    attempts: int = 3,
    expect_json: bool = False,
) -> tuple[Path | None, dict[str, Any]]:
    """Download a resource with per-file SHA-256 verification and hard size cap.

    Returns (path_or_None, metadata_dict). Never bypasses 403/401/451 blocks.
    """
    path = RAW_DIR / rel_path
    meta_path = path.with_name(path.name + ".meta.json")
    if path.exists() and meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta.get("sha256") == sha256_file(path) and meta.get("fetch_url") == fetch_url:
            return path, meta

    current_bytes = dir_size_bytes(RAW_DIR)
    if current_bytes >= MAX_RAW_BYTES:
        raise RuntimeError(f"Raw chronicles size cap reached ({current_bytes} bytes)")

    path.parent.mkdir(parents=True, exist_ok=True)
    last_err = ""
    last_status = None
    for attempt in range(attempts):
        _polite_wait(fetch_url, delay_s)
        try:
            resp = session.get(fetch_url, timeout=timeout, allow_redirects=True)
            last_status = resp.status_code
            if resp.status_code in (401, 403, 404, 410, 451):
                return None, {
                    "path": str(path.relative_to(ROOT)),
                    "canonical_url": canonical_url,
                    "fetch_url": fetch_url,
                    "archive_url": archive_url,
                    "license": license_id,
                    "http_status": resp.status_code,
                    "error": f"HTTP {resp.status_code}",
                    "fetched_utc": datetime.now(timezone.utc).isoformat(),
                }
            if resp.status_code != 200:
                last_err = f"HTTP {resp.status_code}"
                time.sleep(1.5 * (2**attempt))
                continue
            content = resp.content
            if not content:
                last_err = "Empty response"
                time.sleep(1.5 * (2**attempt))
                continue
            if current_bytes + len(content) > MAX_RAW_BYTES:
                raise RuntimeError("Raw chronicles size cap would be exceeded")
            if expect_json:
                json.loads(content.decode("utf-8", errors="strict"))
            tmp = path.with_name(f"{path.name}.{os.getpid()}.part")
            tmp.write_bytes(content)
            tmp.replace(path)
            meta = {
                "path": str(path.relative_to(ROOT)),
                "canonical_url": canonical_url,
                "fetch_url": fetch_url,
                "resolved_url": resp.url,
                "archive_url": archive_url,
                "license": license_id,
                "http_status": 200,
                "bytes": len(content),
                "fetched_utc": datetime.now(timezone.utc).isoformat(),
                "sha256": sha256_file(path),
            }
            write_json_atomic(meta_path, meta)
            return path, meta
        except (requests.RequestException, ValueError, UnicodeDecodeError) as exc:
            last_err = f"{type(exc).__name__}: {str(exc)[:160]}"
            time.sleep(1.5 * (2**attempt))

    return None, {
        "path": str(path.relative_to(ROOT)),
        "canonical_url": canonical_url,
        "fetch_url": fetch_url,
        "archive_url": archive_url,
        "license": license_id,
        "http_status": last_status,
        "error": last_err,
        "fetched_utc": datetime.now(timezone.utc).isoformat(),
    }


def html_to_lines(raw_html: str, *, drop_nav: bool = True) -> list[str]:
    """Convert HTML to clean non-empty text lines preserving HTML block/break structure only."""
    cleaned = re.sub(r"<!--.*?-->", " ", raw_html, flags=re.S)
    tags = r"script|style|noscript|svg|iframe"
    if drop_nav:
        tags += r"|nav|header|footer"
    cleaned = re.sub(rf"<({tags})\b[^>]*>.*?</\1>", " ", cleaned, flags=re.S | re.I)
    # Collapse source-code line wraps BEFORE turning HTML block/break tags into newlines.
    cleaned = re.sub(r"[\r\n\t]+", " ", cleaned)
    cleaned = re.sub(
        r"</?(?:p|br|div|li|h[1-6]|tr|td|th|dt|dd|section|article|blockquote|hr)\b[^>]*>",
        "\n",
        cleaned,
        flags=re.I,
    )
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = cleaned.replace("\xa0", " ").replace("\u200b", "")
    out: list[str] = []
    for ln in cleaned.splitlines():
        s = re.sub(r"\s+", " ", ln).strip()
        if s:
            out.append(s)
    return out


def clip_evidence(text: str | None, max_len: int = 240) -> str | None:
    """Return minimal exact verbatim snippet capped at max_len characters."""
    if not text:
        return None
    s = re.sub(r"\s+", " ", text).strip()
    if not s:
        return None
    if len(s) <= max_len:
        return s
    cut = s[: max_len - 1].rsplit(" ", 1)[0]
    if len(cut) < max_len // 2:
        cut = s[: max_len - 1]
    return cut.rstrip(" ,;:") + "…"


def slugify(text: str) -> str:
    s = unicodedata.normalize("NFKD", text.casefold())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s or "unnamed"


def parse_dms_value(deg: str, mins: str | None, secs: str | None, hemi: str) -> float | None:
    try:
        d = float(deg)
        m = float(mins) if mins else 0.0
        s = float(secs) if secs else 0.0
    except ValueError:
        return None
    val = d + m / 60.0 + s / 3600.0
    h = hemi.strip().upper()
    if h in ("S", "SOUTH", "W", "WEST"):
        val = -abs(val)
    return val


def parse_lat_lon_from_text(text: str) -> tuple[float | None, float | None]:
    """Parse WGS-84 latitude/longitude in DM or DMS formats from official lighthouse pages."""
    t = text.replace("’", "'").replace("‘", "'").replace("″", '"').replace("“", '"').replace("”", '"').replace("′", "'")
    # Format 1: 51°23.358' North 09°36.178' West  OR  56°26.065'N 002°23.230'W
    lat_m = re.search(
        r"(?:latitude\s*[:=]?\s*)?(\d{1,2})\s*°\s*(\d{1,2}(?:\.\d+)?)\s*'?\s*(?:(\d{1,2}(?:\.\d+)?)\s*\"?\s*)?\s*(North|South|[NS])\b",
        t,
        flags=re.I,
    )
    lon_m = re.search(
        r"(?:longitude\s*[:=]?\s*)?(\d{1,3})\s*°\s*(\d{1,2}(?:\.\d+)?)\s*'?\s*(?:(\d{1,2}(?:\.\d+)?)\s*\"?\s*)?\s*(East|West|[EW])\b",
        t,
        flags=re.I,
    )
    if lat_m and lon_m:
        lat = parse_dms_value(lat_m.group(1), lat_m.group(2), lat_m.group(3), lat_m.group(4))
        lon = parse_dms_value(lon_m.group(1), lon_m.group(2), lon_m.group(3), lon_m.group(4))
        if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
            return round(lat, 6), round(lon, 6)
    return None, None


def clean_station_name_for_match(name: str | None) -> str:
    """Normalize lighthouse name for conservative concordance matching."""
    if not name:
        return ""
    s = unicodedata.normalize("NFKD", str(name).casefold())
    s = "".join(c for c in s if not unicodedata.combining(c))
    # Remove parenthetical state/county qualifiers like "(Antrim)" only in secondary clean; keep tokens first
    s = s.replace("&", " and ")
    s = re.sub(r"['’`]", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    stop = {
        "lighthouse",
        "lighthouses",
        "lightstation",
        "light",
        "station",
        "historic",
        "tower",
        "beacon",
        "phare",
        "faro",
        "the",
        "of",
        "at",
        "in",
        "on",
        "and",
        "old",
        "new",
    }
    toks = [tok for tok in s.split() if tok not in stop]
    return " ".join(toks)
