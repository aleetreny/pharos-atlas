"""Shared constants, hashing helpers, and read-only loaders for pipeline.usdates."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW_USDATES = ROOT / "data" / "raw" / "usdates"
PROC_USDATES = ROOT / "data" / "processed" / "usdates"
PIPELINE_DIR = Path(__file__).resolve().parent

# Read-only reference paths (NEVER modified by pipeline.usdates)
RELEASE_GLOBAL = ROOT / "data" / "processed" / "reference_040" / "global"
STATIONS_PATH = RELEASE_GLOBAL / "stations.parquet"
MEMBERSHIP_PATH = RELEASE_GLOBAL / "membership.parquet"
PHAROS_GLOBAL_PATH = RELEASE_GLOBAL / "PharosGlobal.parquet"
EVENT_CLAIMS_PATH = RELEASE_GLOBAL / "event_claims.parquet"
CHRONICLE_PROJECTION_PATH = ROOT / "research" / "validation" / "chronicle_projection.csv"

RAW_CHRONICLES = ROOT / "data" / "raw" / "chronicles"
RAW_HISTORY = ROOT / "data" / "raw" / "history"
RAW_ARCHIVES_VOLUMES = ROOT / "data" / "raw" / "archives" / "volumes"

USER_AGENT = "PharosAtlasResearch/1.0 (academic lighthouse chronology audit; respects robots.txt and HTTP 403)"
MAX_NEW_DOWNLOAD_BYTES = 350 * 1024 * 1024  # strict 350 MB ceiling

VALID_EVENT_TYPES = ("first_lit", "fresnel_conversion")

US_STATE_NAME_TO_ABBR = {
    "alabama": "AL",
    "alaska": "AK",
    "california": "CA",
    "connecticut": "CT",
    "delaware": "DE",
    "florida": "FL",
    "georgia": "GA",
    "hawaii": "HI",
    "illinois": "IL",
    "indiana": "IN",
    "louisiana": "LA",
    "maine": "ME",
    "maryland": "MD",
    "massachusetts": "MA",
    "michigan": "MI",
    "minnesota": "MN",
    "mississippi": "MS",
    "new hampshire": "NH",
    "new jersey": "NJ",
    "new york": "NY",
    "north carolina": "NC",
    "ohio": "OH",
    "oregon": "OR",
    "pennsylvania": "PA",
    "puerto rico": "PR",
    "rhode island": "RI",
    "south carolina": "SC",
    "texas": "TX",
    "vermont": "VT",
    "virginia": "VA",
    "washington": "WA",
    "wisconsin": "WI",
    "virgin islands": "VI",
    "guam": "GU",
}
US_STATE_ABBR_TO_NAME = {v: k.title() for k, v in US_STATE_NAME_TO_ABBR.items()}

# Bounding boxes (lat_min, lat_max, lon_min, lon_max) with generous coastal buffer
US_STATE_BBOX = {
    "AK": (51.0, 72.0, -180.0, -129.0),
    "AL": (30.0, 31.2, -88.6, -87.3),
    "CA": (32.4, 42.1, -124.7, -116.8),
    "CT": (40.9, 41.6, -73.8, -71.7),
    "DE": (38.4, 39.9, -75.8, -74.9),
    "FL": (24.3, 31.1, -87.8, -79.8),
    "GA": (30.6, 32.3, -81.7, -80.6),
    "HI": (18.8, 22.4, -160.5, -154.7),
    "IL": (41.5, 42.6, -88.0, -87.3),
    "IN": (41.5, 41.9, -87.6, -86.6),
    "LA": (28.8, 30.6, -94.0, -88.7),
    "MA": (41.1, 42.9, -71.3, -69.8),
    "MD": (37.8, 39.7, -77.3, -75.0),
    "ME": (42.9, 45.3, -71.0, -66.8),
    "MI": (41.6, 48.4, -90.5, -82.1),
    "MN": (46.6, 48.2, -92.3, -89.4),
    "MS": (30.0, 30.6, -89.7, -88.3),
    "NC": (33.7, 36.6, -78.7, -75.3),
    "NH": (42.8, 43.2, -71.0, -70.5),
    "NJ": (38.8, 40.9, -75.7, -73.8),
    "NY": (40.4, 44.5, -79.9, -71.7),
    "OH": (41.3, 42.1, -83.6, -80.4),
    "OR": (41.9, 46.4, -124.8, -123.3),
    "PA": (39.7, 42.3, -80.6, -74.8),
    "PR": (17.8, 18.6, -68.0, -65.1),
    "RI": (41.0, 41.9, -71.9, -71.0),
    "SC": (32.0, 34.0, -81.0, -78.4),
    "TX": (25.8, 30.0, -97.6, -93.6),
    "VA": (36.5, 39.0, -77.5, -75.1),
    "VT": (43.5, 45.1, -73.5, -72.9),
    "WA": (46.1, 49.1, -124.9, -122.0),
    "WI": (42.4, 47.2, -92.2, -86.6),
    "VI": (17.6, 18.5, -65.2, -64.4),
}


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def clean_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def load_release_reference() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Load read-only release reference tables."""
    stations = pd.read_parquet(STATIONS_PATH)
    membership = pd.read_parquet(MEMBERSHIP_PATH)
    event_claims = pd.read_parquet(EVENT_CLAIMS_PATH)
    chronicle_proj = pd.read_csv(CHRONICLE_PROJECTION_PATH)
    return stations, membership, event_claims, chronicle_proj


def representative_entity_map(membership: pd.DataFrame) -> dict[str, str]:
    reps = membership[membership["representative"].astype(bool)]
    return dict(zip(reps["station_id"], reps["entity_id"]))


def existing_federal_keys(
    stations: pd.DataFrame, event_claims: pd.DataFrame, chronicle_proj: pd.DataFrame
) -> dict[str, set]:
    """Return existing claim/fact keys so we NEVER repeat prior 42 claims or 32+ projected facts."""
    claim_triples = set(
        zip(
            event_claims["station_id"].astype(str),
            event_claims["event_type"].astype(str),
            event_claims["event_year"].astype(int),
        )
    )
    claim_station_types = set(
        zip(
            event_claims["station_id"].astype(str),
            event_claims["event_type"].astype(str),
        )
    )
    projected_station_types: set[tuple[str, str]] = set()
    # Projected facts from chronicle_projection.csv
    proj_map = {
        "explicit_first_exhibition": "first_lit",
        "explicit_optic_replacement": "fresnel_conversion",
    }
    for _, r in chronicle_proj.iterrows():
        et = proj_map.get(str(r["assessment"]))
        if et:
            projected_station_types.add((str(r["station_id"]), et))
    # Also include any US/territory station already dated in stations.parquet (e.g., Cape Hatteras)
    us_terr = stations[stations["country"].isin(["US", "PR", "VI", "GU", "AS", "MP", "UM"])]
    for _, r in us_terr.iterrows():
        sid = str(r["station_id"])
        if pd.notna(r["year_first_lit"]):
            projected_station_types.add((sid, "first_lit"))
        if pd.notna(r["year_fresnel_upgrade"]):
            projected_station_types.add((sid, "fresnel_conversion"))
    return {
        "claim_triples": claim_triples,
        "claim_station_types": claim_station_types,
        "projected_station_types": projected_station_types,
    }
