"""Shared utilities for resumable national/historical lighthouse ingestion and normalization."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlencode

import requests

REPO_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = REPO_ROOT / "data" / "raw" / "national"
OUT_DIR = REPO_ROOT / "data" / "processed" / "national"
RESEARCH_DOC = REPO_ROOT / "research" / "national.md"

USER_AGENT = "PharosAtlas/0.1 (historical research; https://github.com/aleetreny/pharos-atlas)"

# Canonical schema columns required for data/processed/national/stations.parquet
REQUIRED_COLUMNS = [
    "source",
    "source_id",
    "name",
    "lat",
    "lon",
    "country",
    "year_first_lit",
    "year_tower_built",
    "year_fresnel_upgrade",
    "license",
    "url",
]

OPTIONAL_COLUMNS = [
    'year_first_construction',
    'year_lens_made',
    'year_lens_mention',
    'year_station_candidate',
    'conversion_evidence_line',
    "date_semantics",
    "station_type",
    "status",
    "adm_id",
    "national_id",
    "region",
    "focal_height_m",
    "tower_height_m",
    "nominal_range_nm",
    "light_characteristic",
    "fresnel_order",
    "optic_type",
    "structure_desc",
    "raw_units_note",
    "raw_file",
    "raw_sha256",
]

ALL_COLUMNS = REQUIRED_COLUMNS + OPTIONAL_COLUMNS


def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT})
    return s


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def file_md5(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.part")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def read_meta(path: Path) -> dict[str, Any] | None:
    meta_path = path.with_name(path.name + ".meta.json")
    if meta_path.exists():
        return json.loads(meta_path.read_text(encoding="utf-8"))
    return None


def fetch_file(
    rel_path: str,
    url: str,
    license_id: str,
    *,
    session: requests.Session | None = None,
    expected_md5: str | None = None,
    validate_fn: Callable[[bytes], None] | None = None,
    timeout: int = 120,
    attempts: int = 4,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    allow_html: bool = False,
) -> Path:
    """Download a single resource atomically with SHA-256 verification and resume cache."""
    path = RAW_DIR / rel_path
    meta_path = path.with_name(path.name + ".meta.json")
    full_url = f"{url}?{urlencode(params)}" if params else url

    if path.exists() and meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta.get("url") == full_url and meta.get("sha256") == file_sha256(path):
            if expected_md5 and meta.get("md5") != expected_md5:
                raise ValueError(f"Cached MD5 mismatch for {rel_path}")
            return path

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.part")
    sess = session or make_session()

    for attempt in range(attempts):
        try:
            with sess.get(url, params=params, headers=headers, timeout=timeout, stream=True) as resp:
                resp.raise_for_status()
                with tmp.open("wb") as out:
                    for chunk in resp.iter_content(chunk_size=1 << 16):
                        if chunk:
                            out.write(chunk)

            size = tmp.stat().st_size
            if size == 0:
                raise ValueError(f"Empty response for {rel_path}")

            head = tmp.read_bytes()[:256]
            if not allow_html and not rel_path.endswith((".html", ".htm", ".php", ".asp")):
                stripped = head.strip().lower()
                if stripped.startswith((b"<!doctype html", b"<html")):
                    raise ValueError(f"Received unexpected HTML for {rel_path}")

            if validate_fn is not None:
                validate_fn(tmp.read_bytes())

            md5_hex = file_md5(tmp)
            if expected_md5 and md5_hex != expected_md5:
                raise ValueError(f"MD5 mismatch for {rel_path}: got {md5_hex}, expected {expected_md5}")

            sha_hex = file_sha256(tmp)
            tmp.replace(path)
            write_json_atomic(
                meta_path,
                {
                    "path": str(path.relative_to(REPO_ROOT)),
                    "url": full_url,
                    "license": license_id,
                    "bytes": size,
                    "fetched_utc": datetime.now(timezone.utc).isoformat(),
                    "sha256": sha_hex,
                    "md5": md5_hex,
                },
            )
            return path
        except Exception as exc:
            tmp.unlink(missing_ok=True)
            if attempt + 1 == attempts:
                raise RuntimeError(f"Failed fetching {rel_path} ({full_url}): {exc}") from exc
            time.sleep(2 * (2**attempt))

    raise RuntimeError(f"Unreachable fetch failure for {rel_path}")


def fetch_arcgis_layer(
    rel_dir: str,
    layer_url: str,
    license_id: str,
    *,
    session: requests.Session | None = None,
    where: str = "1=1",
    out_fields: str = "*",
    out_sr: int = 4326,
    page_size: int = 1000,
    timeout: int = 120,
) -> list[Path]:
    """Resumably download all features from an ArcGIS REST MapServer/FeatureServer layer as JSON pages."""
    sess = session or make_session()
    base = layer_url.rstrip("/")
    meta_file = fetch_file(
        f"{rel_dir}/layer_meta.json",
        f"{base}?f=json",
        license_id,
        session=sess,
        validate_fn=lambda b: _require_json_keys(b, ("name",)),
        timeout=timeout,
    )
    _ = meta_file

    count_path = fetch_file(
        f"{rel_dir}/count.json",
        f"{base}/query",
        license_id,
        session=sess,
        params={"where": where, "returnCountOnly": "true", "f": "json"},
        validate_fn=lambda b: _require_json_keys(b, ("count",)),
        timeout=timeout,
    )
    total = int(json.loads(count_path.read_text(encoding="utf-8"))["count"])
    pages: list[Path] = []
    offset = 0
    page_idx = 0
    while offset < total or (total == 0 and page_idx == 0):
        page_path = fetch_file(
            f"{rel_dir}/page_{page_idx:04d}.json",
            f"{base}/query",
            license_id,
            session=sess,
            params={
                "where": where,
                "outFields": out_fields,
                "outSR": str(out_sr),
                "returnGeometry": "true",
                "resultOffset": str(offset),
                "resultRecordCount": str(page_size),
                "f": "json",
            },
            validate_fn=lambda b: _require_json_keys(b, ("features",)),
            timeout=timeout,
        )
        data = json.loads(page_path.read_text(encoding="utf-8"))
        feats = data.get("features", [])
        pages.append(page_path)
        if not feats:
            break
        offset += len(feats)
        page_idx += 1
        if len(feats) < page_size and not data.get("exceededTransferLimit"):
            break
        time.sleep(0.2)

    write_json_atomic(
        RAW_DIR / rel_dir / "index.json",
        {
            "layer_url": base,
            "where": where,
            "expected_count": total,
            "pages": [str(p.relative_to(REPO_ROOT)) for p in pages],
            "license": license_id,
        },
    )
    return pages


def fetch_wfs_pages(
    rel_dir: str,
    wfs_url: str,
    type_name: str,
    license_id: str,
    *,
    session: requests.Session | None = None,
    output_format: str | None = "application/json",
    page_size: int = 1000,
    max_pages: int = 100,
    timeout: int = 120,
    extra_params: dict[str, str] | None = None,
) -> list[Path]:
    """Resumably download all features from a WFS 2.0 endpoint using startIndex/count pagination."""
    sess = session or make_session()
    pages: list[Path] = []
    ext = "json" if (output_format and "json" in output_format.lower()) else "xml"

    for page_idx in range(max_pages):
        start_index = page_idx * page_size
        params: dict[str, str] = {
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": type_name,
            "count": str(page_size),
        }
        if start_index > 0:
            params["startIndex"] = str(start_index)
        if output_format:
            params["outputFormat"] = output_format
        if extra_params:
            params.update(extra_params)

        def _validate(b: bytes) -> None:
            if ext == "json":
                d = json.loads(b)
                if "features" not in d:
                    raise ValueError(f"WFS JSON missing features: {list(d.keys())[:5]}")
            else:
                if b"FeatureCollection" not in b[:2000]:
                    raise ValueError("WFS XML missing FeatureCollection")

        p = fetch_file(
            f"{rel_dir}/page_{page_idx:04d}.{ext}",
            wfs_url,
            license_id,
            session=sess,
            params=params,
            validate_fn=_validate,
            timeout=timeout,
        )
        pages.append(p)
        if ext == "json":
            n = len(json.loads(p.read_text(encoding="utf-8")).get("features", []))
        else:
            txt = p.read_text(encoding="utf-8", errors="ignore")
            m = re.search(r'numberReturned="(\d+)"', txt[:1500])
            n = int(m.group(1)) if m else len(re.findall(r"<wfs:member\b", txt))
        if n < page_size:
            break
        time.sleep(0.2)

    write_json_atomic(
        RAW_DIR / rel_dir / "index.json",
        {
            "wfs_url": wfs_url,
            "type_name": type_name,
            "output_format": output_format,
            "pages": [str(p.relative_to(REPO_ROOT)) for p in pages],
            "license": license_id,
        },
    )
    return pages


def _require_json_keys(b: bytes, keys: tuple[str, ...]) -> None:
    d = json.loads(b)
    if isinstance(d, dict) and d.get("error"):
        raise ValueError(f"API error: {d['error']}")
    for k in keys:
        if k not in d:
            raise ValueError(f"JSON missing key {k}")


def parse_dms_value(text: str | None) -> float | None:
    """Parse DMS or DM coordinate strings like '43 23.521 N', '58° 44,5 N', '44°38\\'12.3\"W'."""
    if text is None:
        return None
    s = str(text).strip()
    if not s:
        return None
    # Replace comma decimal separator when followed by digits
    s_norm = re.sub(r"(\d),(\d)", r"\1.\2", s)
    # Detect hemisphere (including Swedish Ö / O for East, V for West)
    hemi = None
    m_h = re.search(r"([NSEWÖOV])\s*$", s_norm, re.I)
    if not m_h:
        m_h = re.search(r"^\s*([NSEWÖOV])\b", s_norm, re.I)
    if m_h:
        hemi = m_h.group(1).upper()

    nums = re.findall(r"-?\d+(?:\.\d+)?", s_norm)
    if not nums:
        return None

    vals = [float(x) for x in nums]
    sign = -1.0 if vals[0] < 0 else 1.0
    deg = abs(vals[0])
    if len(vals) == 1:
        dd = deg
    elif len(vals) == 2:
        dd = deg + vals[1] / 60.0
    else:
        dd = deg + vals[1] / 60.0 + vals[2] / 3600.0

    if hemi in ("S", "W", "V"):
        sign = -1.0
    elif hemi in ("N", "E", "O", "Ö"):
        sign = 1.0

    dd = sign * dd
    if abs(dd) > 180.0:
        return None
    return round(dd, 6)


def valid_lat_lon(lat: Any, lon: Any) -> tuple[float | None, float | None]:
    """Validate WGS84 decimal degrees and reject null-island (0,0) or out-of-range values."""
    try:
        if lat is None or lon is None:
            return None, None
        la = float(lat)
        lo = float(lon)
    except (TypeError, ValueError):
        return None, None
    if la != la or lo != lo:  # NaN
        return None, None
    if not (-90.0 <= la <= 90.0 and -180.0 <= lo <= 180.0):
        return None, None
    if abs(la) < 1e-6 and abs(lo) < 1e-6:
        return None, None
    return round(la, 6), round(lo, 6)


def clean_year(val: Any, min_year: int = 1, max_year: int = 2026) -> int | None:
    """Extract a validated calendar year without inventing values."""
    if val is None:
        return None
    s = str(val).strip()
    if not s or s.lower() in ("nan", "none", "null", "n/a", "nd", "-", "unknown"):
        return None
    # If exact integer/float representation
    try:
        f = float(s)
        if f == f and min_year <= int(round(f)) <= max_year and abs(f - round(f)) < 1e-6:
            return int(round(f))
    except ValueError:
        pass
    m = re.search(r"\b(1\d{3}|20[0-2]\d)\b", s)
    if m:
        yr = int(m.group(1))
        if min_year <= yr <= max_year:
            return yr
    return None


def feet_to_meters(val: float | None) -> float | None:
    if val is None:
        return None
    return round(float(val) * 0.3048, 2)


def km_to_nm(val: float | None) -> float | None:
    if val is None:
        return None
    return round(float(val) / 1.852, 2)


def collect_raw_hashes() -> list[dict[str, Any]]:
    """Return sorted inventory of all raw files with SHA-256 hashes from .meta.json files."""
    rows: list[dict[str, Any]] = []
    if not RAW_DIR.exists():
        return rows
    for meta_path in sorted(RAW_DIR.rglob("*.meta.json")):
        m = json.loads(meta_path.read_text(encoding="utf-8"))
        rows.append(m)
    return rows
