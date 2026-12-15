"""Shared constants, schema definitions, paths, and provenance helpers for holdout_aids."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = REPO_ROOT / "data" / "raw" / "holdout_aids"
OUT_DIR = REPO_ROOT / "data" / "processed" / "holdout_aids"
DISK_BUDGET_BYTES = 650 * 1024 * 1024  # 650 MiB strict cap across raw + processed

USER_AGENT = "PharosAtlas-Research/1.0 (academic open-data holdout catalog; polite fetch)"

# Countries already present in data/raw/{national,regional,vintages} (verified 2026-12-15).
# Strictly excluded from this unseen transfer holdout reserve.
EXCLUDED_COUNTRIES: frozenset[str] = frozenset(
    {
        "AR",  # national/ar_shn, regional/ar_shn_wfs
        "AU",  # national/au_amsa, auslights
        "BR",  # regional/br_ibge_bc250
        "CA",  # national/ca_ccg_notmar, ca_parks_heritage
        "CL",  # national/cl_cmn
        "CO",  # regional/co_dimar
        "DE",  # national/de_bsh
        "EC",  # regional/ec_inocar
        "ES",  # national/es_hngis, es_ihm
        "FI",  # vintages/fi_vayla
        "FR",  # national/flan, fr_merimee, vintages/fr_shom_balisage
        "GB",  # national/lan, uk_hes_scotland
        "UK",  # alias guard for GB
        "GR",  # national/gr_hnhs
        "IE",  # national/ie_irishlights
        "IN",  # regional/in_dgll
        "JP",  # national/jp_tokokai, regional/jp_jcg
        "KR",  # regional/kr_khoa, kr_mof_busan
        "MA",  # regional/ma_equipement
        "NL",  # vintages/nl_rws
        "NO",  # national/no_kystverket
        "SE",  # national/se_fyrwiki
        "TR",  # regional/tr_kegm
        "TW",  # regional/tw_motcmpb
        "US",  # national/us_nps_nrhp, us_uslhs_lenses, vintages/uscg_weekly, uscg
        "UY",  # regional/uy_sohma
    }
)

FORBIDDEN_SOURCE_TOKENS: tuple[str, ...] = (
    "nga",
    "osm",
    "openstreetmap",
    "wikimedia",
    "wikidata",
    "wikipedia",
    "arlhs",
    "marlin",
    "uscg",
)

ALLOWED_STATION_TYPES: frozenset[str] = frozenset(
    {
        "lighthouse",
        "buoy",
        "beacon",
        "leading_light",
        "port_light",
        "unknown",
    }
)

ALLOWED_LICENSE_TIERS: frozenset[str] = frozenset(
    {
        "permissive_attribution",
        "non_commercial_attribution",
    }
)

REQUIRED_COLUMNS: tuple[str, ...] = (
    "source",
    "source_id",
    "country",
    "lat",
    "lon",
    "name",
    "original_type",
    "station_type",
    "license",
    "source_url",
    "raw_sha256",
)

OUTPUT_COLUMNS: tuple[str, ...] = (
    "source",
    "source_id",
    "country",
    "lat",
    "lon",
    "name",
    "name_local",
    "original_type",
    "original_type_code",
    "original_subtype",
    "station_type",
    "support_type",
    "function_type",
    "is_lit",
    "is_leading_mark",
    "is_inland",
    "is_maritime_aton",
    "source_has_negatives",
    "status",
    "light_characteristic",
    "admiralty_id_raw",
    "harbour_or_region",
    "authority",
    "license",
    "license_tier",
    "license_url",
    "catalog_url",
    "source_url",
    "raw_file",
    "raw_layer",
    "raw_sha256",
    "fetched_utc",
    "notes",
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def relpath(path: Path) -> str:
    return path.resolve().relative_to(REPO_ROOT).as_posix()


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def dir_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def decode_ee_nma_micro_minutes(raw_value: str | int | float) -> float:
    """Decode Estonian NMA XML coordinates stored as degrees * 60,000,000 (1e-6 arc-minute)."""
    return int(str(raw_value).strip()) / 60_000_000.0
