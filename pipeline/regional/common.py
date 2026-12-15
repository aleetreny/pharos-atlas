"""Shared utilities for resumable regional primary lighthouse ingestion and normalization.

Writable scope: pipeline/regional/, data/raw/regional/, data/processed/regional/, research/regional.md.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlencode

import requests

REPO_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = REPO_ROOT / "data" / "raw" / "regional"
OUT_DIR = REPO_ROOT / "data" / "processed" / "regional"
GLOBAL_STATIONS_PATH = REPO_ROOT / "data" / "processed" / "global" / "stations.parquet"
RESEARCH_DOC = REPO_ROOT / "research" / "regional.md"

USER_AGENT = "PharosAtlas/0.1 (historical research; https://github.com/aleetreny/pharos-atlas)"
MAX_DISK_BUDGET_BYTES = 650 * 1024 * 1024  # Hard 650 MB limit across data/{raw,processed}/regional/
SAFE_FETCH_LIMIT_BYTES = 600 * 1024 * 1024  # Leave 50 MB headroom for processed parquet outputs

# Strict license tier registry — every regional source is classified explicitly
LICENSE_REGISTRY: dict[str, dict[str, str]] = {
    "kr_khoa_lndmrk": {
        "license": "KOGL-Unrestricted (data.go.kr 이용허락범위 제한 없음)",
        "license_tier": "public_domain_cc0",
        "license_url": "https://www.data.go.kr/ugs/selectPortalPolicyView.do",
        "source_role": "operational_official",
        "authority": "Korea Hydrographic and Oceanographic Agency (KHOA / MOF)",
        "continent_region": "Asia",
    },
    "kr_khoa_litflt": {
        "license": "KOGL-Unrestricted (data.go.kr 이용허락범위 제한 없음)",
        "license_tier": "public_domain_cc0",
        "license_url": "https://www.data.go.kr/ugs/selectPortalPolicyView.do",
        "source_role": "operational_official",
        "authority": "Korea Hydrographic and Oceanographic Agency (KHOA / MOF)",
        "continent_region": "Asia",
    },
    "kr_mof_busan": {
        "license": "KOGL-Unrestricted (data.go.kr 이용허락범위 제한 없음)",
        "license_tier": "public_domain_cc0",
        "license_url": "https://www.data.go.kr/ugs/selectPortalPolicyView.do",
        "source_role": "operational_official",
        "authority": "Busan Regional Office of Oceans and Fisheries (MOF)",
        "continent_region": "Asia",
    },
    "br_ibge_bc250": {
        "license": "IBGE Open Public Cartography (Fees=NONE; AccessConstraints=NONE; attribution)",
        "license_tier": "permissive_attribution",
        "license_url": "https://geoservicos.ibge.gov.br/geoserver/wfs?service=WFS&version=2.0.0&request=GetCapabilities",
        "source_role": "national_cartographic_official",
        "authority": "Instituto Brasileiro de Geografia e Estatística (IBGE)",
        "continent_region": "Latin America",
    },
    "tw_motcmpb": {
        "license": "Taiwan-OGDL-1.0 (政府網站資料開放宣告; CC-BY-4.0 compatible)",
        "license_tier": "permissive_attribution",
        "license_url": "https://www.motcmpb.gov.tw/Lighthouse?siteId=1&nodeId=50091",
        "source_role": "operational_and_historical_official",
        "authority": "Maritime and Port Bureau, MOTC (Taiwan)",
        "continent_region": "Asia",
    },
    "jp_jcg_supplements": {
        "license": "Japan-PDL-1.0 (公共データ利用規約 第1.0版; CC-BY-4.0 compatible)",
        "license_tier": "permissive_attribution",
        "license_url": "https://www.kaiho.mlit.go.jp/questions/post-1.html",
        "source_role": "operational_official",
        "authority": "Japan Coast Guard (Hydrographic and Oceanographic Department)",
        "continent_region": "Asia",
    },
    "jp_jcg_meiji": {
        "license": "Japan-PDL-1.0 (公共データ利用規約 第1.0版; CC-BY-4.0 compatible)",
        "license_tier": "permissive_attribution",
        "license_url": "https://www.kaiho.mlit.go.jp/questions/post-1.html",
        "source_role": "historical_official",
        "authority": "Japan Coast Guard (Maritime Traffic Department)",
        "continent_region": "Asia",
    },
    "co_dimar": {
        "license": "DIMAR Datos Abiertos (Public Open Access; attribution to DIMAR)",
        "license_tier": "permissive_attribution",
        "license_url": "https://ide.dimar.mil.co/serveridem/rest/services/DATOSABIERTOS",
        "source_role": "operational_official",
        "authority": "Dirección General Marítima de Colombia (DIMAR)",
        "continent_region": "Latin America",
    },
    "ar_shn_wfs": {
        "license": "SHN Geoportal Open WFS (IDERA / Datos Abiertos Argentina; © SHN attribution)",
        "license_tier": "permissive_attribution",
        "license_url": "https://geoportal.shn.gob.ar/geoserver/wfs?service=WFS&version=2.0.0&request=GetCapabilities",
        "source_role": "operational_and_historical_official",
        "authority": "Servicio de Hidrografía Naval (SHN Argentina)",
        "continent_region": "Latin America",
    },
    "ma_equipement": {
        "license": "ODC-ODbL-1.0 (data.gov.ma ShareAlike Open Database License)",
        "license_tier": "sharealike_odbl",
        "license_url": "https://data.gov.ma/fr/datasets/liste-des-phares-au-royaume-du-maroc",
        "source_role": "operational_and_historical_official",
        "authority": "Ministère de l'Équipement et de l'Eau (Maroc)",
        "continent_region": "Africa",
    },
    "in_dgll": {
        "license": "Government of India DGLL Public Portal (All Rights Reserved — reference/research only)",
        "license_tier": "restricted_reference",
        "license_url": "https://www.dgll.nic.in/",
        "source_role": "operational_and_historical_official",
        "authority": "Directorate General of Lighthouses and Lightships (DGLL India)",
        "continent_region": "Asia",
    },
    "tr_kegm": {
        "license": "KEGM Official Public Portal (unspecified/copyright — reference/research only)",
        "license_tier": "restricted_reference",
        "license_url": "https://www.kiyiemniyeti.gov.tr/seyir_yardimcilari",
        "source_role": "operational_and_historical_official",
        "authority": "Directorate General of Coastal Safety (KEGM Turkey)",
        "continent_region": "Asia",
    },
    "uy_sohma": {
        "license": "SOHMA 2021 Todos los Derechos Reservados (official reference only)",
        "license_tier": "restricted_reference",
        "license_url": "https://sohma.armada.mil.uy/index.php/servicios/publicaciones-nauticas",
        "source_role": "operational_and_historical_official",
        "authority": "Servicio de Oceanografía, Hidrografía y Meteorología de la Armada (SOHMA Uruguay)",
        "continent_region": "Latin America",
    },
    "ec_inocar": {
        "license": "Public ArcGIS FeatureServer (SUTPLA / INOCAR 2024; license unspecified — reference only)",
        "license_tier": "restricted_reference",
        "license_url": "https://services9.arcgis.com/jqcbmuzMxQR7OuE2/arcgis/rest/services/AYUDAS_INOCAR_24/FeatureServer/12",
        "source_role": "operational_official",
        "authority": "INOCAR / SUTPLA (Ecuador)",
        "continent_region": "Latin America",
    },
}

PERMISSIVE_TIERS = {"public_domain_cc0", "permissive_attribution"}

# Canonical schema columns for data/processed/regional/stations.parquet
CANONICAL_COLUMNS = [
    "source",
    "source_id",
    "continent_region",
    "country",
    "name",
    "name_local",
    "lat",
    "lon",
    "station_type",
    "status",
    "adm_id",
    "national_id",
    "region",
    "focal_height_m",
    "tower_height_m",
    "nominal_range_nm",
    "geographic_range_nm",
    "light_characteristic",
    "structure_desc",
    "fresnel_order",
    "optic_focal_mm",
    "optic_maker",
    "optic_type",
    # Strictly separated temporal fields — NEVER equate construction/establishment/repair with first lighting
    "year_first_lit",
    "year_tower_built",
    "year_station_established",
    "year_first_construction",
    "year_install_or_repair",
    "year_modernized",
    "date_semantics",
    "date_evidence_quote",
    # Strict per-row and per-field license provenance
    "license",
    "license_tier",
    "license_url",
    "source_role",
    "vintage_date",
    "url",
    "raw_file",
    "raw_sha256",
]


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


def dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def total_regional_bytes() -> int:
    return dir_size_bytes(RAW_DIR) + dir_size_bytes(OUT_DIR)


def check_disk_budget(limit_bytes: int = SAFE_FETCH_LIMIT_BYTES) -> None:
    used = total_regional_bytes()
    if used >= limit_bytes:
        raise RuntimeError(
            f"Regional disk budget guard triggered: {used / (1024*1024):.1f} MB >= {limit_bytes / (1024*1024):.1f} MB"
        )


def write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.part")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def fetch_file(
    rel_path: str,
    url: str,
    license_id: str,
    *,
    license_tier: str,
    session: requests.Session | None = None,
    validate_fn: Callable[[bytes], None] | None = None,
    timeout: int = 60,
    attempts: int = 3,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    allow_html: bool = False,
    max_file_bytes: int = 25 * 1024 * 1024,
) -> Path:
    """Download a single resource atomically with SHA-256 verification, resume cache, and disk budget guard."""
    path = RAW_DIR / rel_path
    meta_path = path.with_name(path.name + ".meta.json")
    full_url = f"{url}?{urlencode(params)}" if params else url

    if path.exists() and meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta.get("sha256") == file_sha256(path) and path.stat().st_size > 0:
                return path
        except Exception:
            pass

    check_disk_budget()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.part")
    sess = session or make_session()

    for attempt in range(attempts):
        try:
            with sess.get(url, params=params, headers=headers, timeout=timeout, stream=True) as resp:
                resp.raise_for_status()
                written = 0
                with tmp.open("wb") as out:
                    for chunk in resp.iter_content(chunk_size=1 << 16):
                        if chunk:
                            written += len(chunk)
                            if written > max_file_bytes:
                                raise ValueError(f"File exceeds max_file_bytes ({max_file_bytes}): {rel_path}")
                            out.write(chunk)
                content_type = resp.headers.get("content-type", "")
                final_url = resp.url
                status_code = resp.status_code

            size = tmp.stat().st_size
            if size == 0:
                raise ValueError(f"Empty response for {rel_path}")

            head = tmp.read_bytes()[:256]
            if not allow_html and not rel_path.endswith((".html", ".htm", ".php", ".asp")):
                stripped = head.strip().lower()
                if stripped.startswith((b"<!doctype html", b"<html")):
                    raise ValueError(f"Unexpected HTML payload for non-HTML target {rel_path}")

            if validate_fn is not None:
                validate_fn(tmp.read_bytes())

            sha_hex = file_sha256(tmp)
            tmp.replace(path)
            write_json_atomic(
                meta_path,
                {
                    "path": str(path.relative_to(REPO_ROOT)),
                    "url": full_url,
                    "final_url": final_url,
                    "http_status": status_code,
                    "content_type": content_type,
                    "license": license_id,
                    "license_tier": license_tier,
                    "bytes": size,
                    "fetched_utc": datetime.now(timezone.utc).isoformat(),
                    "sha256": sha_hex,
                },
            )
            return path
        except Exception as exc:
            tmp.unlink(missing_ok=True)
            if attempt + 1 == attempts:
                raise RuntimeError(f"Failed fetching {rel_path} ({full_url}): {exc}") from exc
            time.sleep(1.5 * (2**attempt))

    raise RuntimeError(f"Unreachable fetch failure for {rel_path}")


def _require_json_keys(b: bytes, keys: tuple[str, ...]) -> None:
    d = json.loads(b)
    if isinstance(d, dict) and d.get("error"):
        raise ValueError(f"API error: {d['error']}")
    for k in keys:
        if k not in d:
            raise ValueError(f"JSON missing key {k}")


def fetch_arcgis_layer(
    rel_dir: str,
    layer_url: str,
    license_id: str,
    *,
    license_tier: str,
    session: requests.Session | None = None,
    where: str = "1=1",
    out_fields: str = "*",
    out_sr: int = 4326,
    page_size: int = 1000,
    timeout: int = 60,
) -> list[Path]:
    """Resumably download all features from an ArcGIS REST FeatureServer/MapServer layer as JSON pages."""
    sess = session or make_session()
    base = layer_url.rstrip("/")
    fetch_file(
        f"{rel_dir}/layer_meta.json",
        f"{base}?f=json",
        license_id,
        license_tier=license_tier,
        session=sess,
        validate_fn=lambda b: _require_json_keys(b, ("name",)),
        timeout=timeout,
    )
    count_path = fetch_file(
        f"{rel_dir}/count.json",
        f"{base}/query",
        license_id,
        license_tier=license_tier,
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
            license_tier=license_tier,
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
        time.sleep(0.15)

    write_json_atomic(
        RAW_DIR / rel_dir / "index.json",
        {
            "layer_url": base,
            "where": where,
            "expected_count": total,
            "pages": [str(p.relative_to(REPO_ROOT)) for p in pages],
            "license": license_id,
            "license_tier": license_tier,
        },
    )
    return pages


def fetch_wfs_geojson(
    rel_path: str,
    wfs_url: str,
    type_name: str,
    license_id: str,
    *,
    license_tier: str,
    session: requests.Session | None = None,
    count: int = 5000,
    srs_name: str = "EPSG:4326",
    timeout: int = 90,
) -> Path:
    """Download a GeoServer WFS 2.0 layer as WGS-84 GeoJSON with SHA-256 verification."""
    params = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": type_name,
        "outputFormat": "application/json",
        "srsName": srs_name,
        "count": str(count),
    }
    return fetch_file(
        rel_path,
        wfs_url,
        license_id,
        license_tier=license_tier,
        session=session,
        params=params,
        validate_fn=lambda b: _require_json_keys(b, ("features",)),
        timeout=timeout,
    )


def parse_dms_value(text: str | None) -> float | None:
    """Parse DMS/DM coordinate strings including Indian '14o 17'8.44\" N', Korean '35-12-52.2N', Taiwan '26° 21.947' N'."""
    if text is None:
        return None
    s = str(text).strip()
    if not s:
        return None
    # Normalize unicode quotes/degrees and comma decimals
    s_norm = (
        s.replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u2032", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2033", '"')
        .replace("º", "°")
        .replace("˚", "°")
    )
    s_norm = re.sub(r"(\d),(\d)", r"\1.\2", s_norm)
    # Handle hyphen-separated DMS like '35-12-52.2N' or '129-13-29.1E'
    m_hyp = re.match(r"^\s*(\d{1,3})-(\d{1,2})(?:-(\d{1,2}(?:\.\d+)?))?\s*([NSEW])\s*$", s_norm, re.I)
    if m_hyp:
        deg = float(m_hyp.group(1))
        mins = float(m_hyp.group(2))
        secs = float(m_hyp.group(3)) if m_hyp.group(3) else 0.0
        hemi = m_hyp.group(4).upper()
        if mins >= 60.0 or secs >= 60.0:
            return None
        dd = deg + mins / 60.0 + secs / 3600.0
        if hemi in ("S", "W"):
            dd = -dd
        return round(dd, 6) if abs(dd) <= 180.0 else None

    # Detect hemisphere (N/S/E/W or Chinese 北/南/東/西 or Spanish O=Oeste)
    hemi = None
    if "北緯" in s_norm or "北纬" in s_norm:
        hemi = "N"
    elif "南緯" in s_norm or "南纬" in s_norm:
        hemi = "S"
    elif "東經" in s_norm or "东经" in s_norm:
        hemi = "E"
    elif "西經" in s_norm or "西经" in s_norm:
        hemi = "W"
    else:
        m_h = re.search(r"([NSEWO])\s*$", s_norm, re.I)
        if not m_h:
            m_h = re.search(r"^\s*([NSEWO])\b", s_norm, re.I)
        if m_h:
            hemi = m_h.group(1).upper()

    # Replace '14o ' degree typo used in DGLL PDFs (e.g. "14o 17'8.44\" N")
    s_clean = re.sub(r"(?<=\d)[oO](?=\s|\d|')", "°", s_norm)
    nums = re.findall(r"-?\d+(?:\.\d+)?", s_clean)
    if not nums:
        return None
    vals = [float(x) for x in nums]
    sign = -1.0 if vals[0] < 0 else 1.0
    deg = abs(vals[0])
    if len(vals) == 1:
        dd = deg
    elif len(vals) == 2:
        if vals[1] >= 60.0:
            return None
        dd = deg + vals[1] / 60.0
    else:
        if vals[1] >= 60.0 or vals[2] >= 60.0:
            return None
        dd = deg + vals[1] / 60.0 + vals[2] / 3600.0

    if hemi in ("S", "W", "O"):
        sign = -1.0
    elif hemi in ("N", "E"):
        sign = 1.0

    dd = sign * dd
    if abs(dd) > 180.0:
        return None
    return round(dd, 6)


def valid_lat_lon(lat: Any, lon: Any) -> tuple[float | None, float | None]:
    """Validate WGS-84 decimal degrees and reject null-island (0,0) or NaN/out-of-range."""
    try:
        if lat is None or lon is None:
            return None, None
        la = float(lat)
        lo = float(lon)
    except (TypeError, ValueError):
        return None, None
    if la != la or lo != lo:
        return None, None
    if not (-90.0 <= la <= 90.0 and -180.0 <= lo <= 180.0):
        return None, None
    if abs(la) < 1e-6 and abs(lo) < 1e-6:
        return None, None
    return round(la, 6), round(lo, 6)


def clean_year(val: Any, min_year: int = 1400, max_year: int = 2026) -> int | None:
    """Validate a 4-digit calendar year without inventing values."""
    if val is None:
        return None
    s = str(val).strip()
    if not s or s.lower() in ("nan", "none", "null", "n/a", "nd", "-", "unknown"):
        return None
    try:
        f = float(s)
        if f == f and abs(f - round(f)) < 1e-6:
            yr = int(round(f))
            return yr if min_year <= yr <= max_year else None
    except ValueError:
        pass
    m = re.search(r"\b(1[4-9]\d{2}|20[0-2]\d)\b", s)
    if m:
        yr = int(m.group(1))
        return yr if min_year <= yr <= max_year else None
    return None


def normalize_admiralty(val: Any) -> str | None:
    """Normalize Admiralty List of Lights numbers like 'F 0726', 'G.1046,3', 'G-0668' -> 'F0726', 'G1046.3', 'G0668'."""
    if val is None:
        return None
    s = str(val).strip().upper()
    if not s or s in ("NAN", "NONE", "NULL", "-", "N/A"):
        return None
    s = re.sub(r"^(?:INT\.?|ADM\.?|A\.?L\.?O\.?L\.?)\s*", "", s)
    # Convert 'G.1046,3' or 'G-0668' -> 'G1046.3', 'G0668'
    s = re.sub(r"^([A-Z])[\s\-\.]+(\d)", r"\1\2", s)
    s = s.replace(",", ".")
    s = re.sub(r"\s+", "", s)
    s = re.sub(r"\.0+$|(?<=\.\d)0+$", "", s)
    m = re.search(r"\b([A-Z]\d{3,5}(?:\.\d+)?)\b", s)
    return m.group(1) if m else None


def clean_text(val: Any) -> str | None:
    if val is None:
        return None
    s = re.sub(r"\s+", " ", str(val)).strip()
    if not s or s.lower() in ("nan", "none", "null", "-"):
        return None
    return s


def strip_accents_lower(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()


def collect_raw_hashes() -> list[dict[str, Any]]:
    """Return sorted inventory of all cached raw files with SHA-256 hashes from .meta.json files."""
    rows: list[dict[str, Any]] = []
    if not RAW_DIR.exists():
        return rows
    for meta_path in sorted(RAW_DIR.rglob("*.meta.json")):
        rows.append(json.loads(meta_path.read_text(encoding="utf-8")))
    return rows
