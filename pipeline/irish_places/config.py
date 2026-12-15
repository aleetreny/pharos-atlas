"""Configuration, constants, county maps, and spatial uncertainty parameters for irish_places."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]

# Read-only upstream inputs (NEVER modified by this package)
CASUALTIES_19C_PATH = REPO_ROOT / "data/processed/maritime/casualties_19c_open_non_ukho.parquet"
CASUALTIES_OPEN_ALL_PATH = REPO_ROOT / "data/processed/maritime/casualties_open_non_ukho.parquet"
MARITIME_GAZETTEER_PATH = REPO_ROOT / "data/processed/archives/geocoded/maritime_gazetteer.parquet"
GEONAMES_IE_ZIP = REPO_ROOT / "data/raw/archives/gazetteers/geonames_IE.zip"
GEONAMES_GB_ZIP = REPO_ROOT / "data/raw/archives/gazetteers/geonames_GB.zip"
NGA_LIGHTS_PATH = REPO_ROOT / "data/processed/lights.parquet"
GSHHG_ZIP_PATH = REPO_ROOT / "data/raw/coast/gshhg-shp-2.3.7.zip"

# Allowed output directories ONLY
RAW_OUT_DIR = REPO_ROOT / "data/raw/irish_places"
PROCESSED_OUT_DIR = REPO_ROOT / "data/processed/irish_places"
RESEARCH_DOC_PATH = REPO_ROOT / "research/irish_places.md"

# Strict budget cap (bytes): 450 MB
MAX_NEW_BYTES = 450 * 1024 * 1024

# Geographic envelope for the Island of Ireland and coastal waters (excludes GB mainland / Scotland / Wales / IoM)
IE_BBOX = (-11.0, 51.0, -5.2, 55.55)  # (min_lon, min_lat, max_lon, max_lat)

# Hard conservative limits
MAX_OFFSHORE_DIRECTED_OFFSET_KM = 10.0  # Reject directed offsets > 10 km (~5.4 NM) as mar adentro
MAX_OFFSHORE_UNDIRECTED_OFFSET_KM = 6.0  # Reject undirected distance rings > 6 km (~3.2 NM)
MAX_ACCEPTED_UNCERTAINTY_M = 12_500.0  # Reject broad features / combined uncertainty > 12.5 km
MAX_AMBIGUITY_CLUSTER_KM = 3.0  # Distinct gazetteer candidates > 3.0 km apart are ambiguous
MAX_SLASH_AGREEMENT_KM = 5.0  # Slash-separated alternative clauses > 5.0 km apart are conflicting
MAX_COAST_OFFSHORE_FEATURE_KM = 25.0  # Max offshore distance for named marine banks/rocks/islands
MAX_COAST_ONLAND_MARITIME_KM = 12.0  # Max inland distance from GSHHG ocean shore for hydrographic/harbour features
MAX_COAST_ONLAND_PPL_MAJOR_KM = 10.0  # Max inland distance for tidal river ports / county-level towns (pop>=5000)
MAX_COAST_ONLAND_PPL_MINOR_KM = 5.0  # Max inland distance for small coastal settlements / localities
MAX_COAST_ONLAND_HILL_ROCK_KM = 2.0  # Max inland distance for coastal headlands/rocks coded HLL/MT

# GeoNames IE admin2_code -> canonical lowercase county name (including legacy codes 07=Dublin, 16=Limerick, 27=Waterford)
IE_ADMIN2_TO_COUNTY: dict[str, str] = {
    "01": "carlow",
    "02": "cavan",
    "03": "clare",
    "04": "cork",
    "32": "cork",
    "06": "donegal",
    "07": "dublin",
    "33": "dublin",
    "34": "dublin",
    "35": "dublin",
    "39": "dublin",
    "10": "galway",
    "36": "galway",
    "11": "kerry",
    "12": "kildare",
    "13": "kilkenny",
    "14": "leitrim",
    "15": "laois",
    "16": "limerick",
    "42": "limerick",
    "18": "longford",
    "19": "louth",
    "20": "mayo",
    "21": "meath",
    "22": "monaghan",
    "23": "offaly",
    "24": "roscommon",
    "25": "sligo",
    "26": "tipperary",
    "27": "waterford",
    "44": "waterford",
    "29": "westmeath",
    "30": "wexford",
    "31": "wicklow",
}

# Northern Ireland (GB.NIR) council admin2_code -> historic Irish county
GB_NIR_ADMIN2_TO_COUNTY: dict[str, str] = {
    "N09000001": "antrim",
    "N09000008": "antrim",
    "N09000005": "derry",
    "N09000010": "down",
    "N09000011": "down",
    "N09000002": "armagh",
    "N09000006": "fermanagh",
    "N09000009": "tyrone",
    # Split councils resolved spatially in gazetteer.py:
    # N09000004 (Causeway Coast & Glens): lon >= -6.65 -> antrim, else derry
    # N09000003 (Belfast) / N09000007 (Lisburn): lat >= 54.59 -> antrim, else down
}

# All 32 historic Irish counties (canonical lowercase) + historical spelling aliases
IRISH_COUNTY_ALIASES: dict[str, str] = {
    "antrim": "antrim",
    "armagh": "armagh",
    "carlow": "carlow",
    "cavan": "cavan",
    "clare": "clare",
    "cork": "cork",
    "derry": "derry",
    "londonderry": "derry",
    "donegal": "donegal",
    "down": "down",
    "dublin": "dublin",
    "fermanagh": "fermanagh",
    "galway": "galway",
    "kerry": "kerry",
    "kildare": "kildare",
    "kilkenny": "kilkenny",
    "laois": "laois",
    "leix": "laois",
    "queens county": "laois",
    "leitrim": "leitrim",
    "limerick": "limerick",
    "longford": "longford",
    "louth": "louth",
    "mayo": "mayo",
    "meath": "meath",
    "monaghan": "monaghan",
    "offaly": "offaly",
    "kings county": "offaly",
    "roscommon": "roscommon",
    "sligo": "sligo",
    "tipperary": "tipperary",
    "tyrone": "tyrone",
    "waterford": "waterford",
    "westmeath": "westmeath",
    "wexford": "wexford",
    "wicklow": "wicklow",
}

ALL_IRISH_COUNTIES: frozenset[str] = frozenset(IRISH_COUNTY_ALIASES.values())

# Allowed maritime / coastal GeoNames feature codes (strictly excluding A/* admin centroids and non-maritime venues)
ALLOWED_MARITIME_HYDRO_CODES: frozenset[str] = frozenset({
    # Navigation & harbour structures
    "LTHSE", "BCN", "CGLS", "PIER", "WHRF", "BRKW", "JET", "MOLE", "DOCK", "DCKY", "QUAY", "SLIP", "NVB", "PRT",
    # Hydrographic coastal waters & hazards
    "HBR", "HBRX", "ANCH", "RDST", "BAY", "BAYS", "COVE", "INLT", "ESTY", "MTH", "ENTR", "PASS", "NARR",
    "SD", "STRT", "CHN", "CHNM", "CHNN", "BAR", "BNK", "BNKU", "SHOL", "SHOLU", "RF", "RFS", "RFSU",
    "FLTT", "LGN",
    # Coastal landforms
    "CAPE", "HDLD", "PT", "PTS", "PROM", "SPIT", "PEN", "CLF", "BLF",
    "ISL", "ISLS", "ISLT", "ISLF", "RK", "RKS", "RKFL", "LDG", "LDGU", "SCKR",
    "BCH", "BCHS", "CST", "SHOR", "STRN", "SAND",
})

ALLOWED_COASTAL_SETTLEMENT_CODES: frozenset[str] = frozenset({
    "PPL", "PPLA", "PPLA2", "PPLA3", "PPLA4", "PPLC", "PPLG", "PPLL", "PPLQ", "PPLS", "PPLX",
    "LCTY", "FT", "CSTL", "RUIN",
})

ALLOWED_COASTAL_RELIEF_CODES: frozenset[str] = frozenset({"HLL", "MT"})
ALLOWED_TIDAL_RIVER_CODES: frozenset[str] = frozenset({"STM", "STMM"})

# Intrinsic feature half-extent in meters (honest spatial footprint of the named reference feature itself)
FEATURE_BASE_EXTENT_M: dict[str, float] = {
    # Point-like aids and harbour structures
    "LTHSE": 350.0, "BCN": 400.0, "CGLS": 400.0, "NVB": 400.0,
    "PIER": 350.0, "WHRF": 350.0, "BRKW": 450.0, "JET": 350.0, "MOLE": 450.0,
    "DOCK": 450.0, "DCKY": 500.0, "QUAY": 350.0, "SLIP": 300.0,
    # Rocks, reefs, islets
    "RK": 750.0, "RKS": 1000.0, "RKFL": 1000.0, "RF": 1200.0, "RFS": 1200.0, "RFSU": 1200.0,
    "LDG": 1000.0, "LDGU": 1000.0, "SCKR": 1000.0, "ISLT": 750.0,
    # Headlands, capes, points, coves, forts, bars
    "CAPE": 1500.0, "HDLD": 1500.0, "PT": 1200.0, "PTS": 1400.0, "PROM": 1500.0,
    "SPIT": 1500.0, "CLF": 1500.0, "BLF": 1500.0, "COVE": 1200.0,
    "FT": 600.0, "CSTL": 600.0, "RUIN": 600.0, "HLL": 1000.0, "MT": 1500.0,
    "BAR": 1800.0, "ENTR": 1500.0, "MTH": 1500.0,
    # Beaches, islands, harbours, settlements
    "BCH": 2000.0, "BCHS": 2500.0, "SAND": 2000.0, "SHOR": 2500.0, "STRN": 2000.0, "CST": 3500.0,
    "FLTT": 2500.0, "ISL": 2000.0, "ISLS": 3500.0, "ISLF": 2000.0, "PEN": 4500.0,
    "HBR": 2200.0, "HBRX": 2200.0, "PRT": 1500.0, "ANCH": 2000.0, "RDST": 2500.0,
    "PPLC": 3500.0, "PPLA": 3000.0, "PPLA2": 3000.0, "PPLA3": 2500.0, "PPLA4": 2200.0,
    "PPL": 2200.0, "PPLX": 1800.0, "PPLL": 2000.0, "PPLQ": 2000.0, "PPLS": 2200.0, "LCTY": 2200.0,
    # Channels, sounds, banks, shoals, bays, inlets
    "CHN": 2500.0, "CHNM": 2500.0, "CHNN": 2500.0, "SD": 3500.0, "STRT": 4000.0,
    "PASS": 2000.0, "NARR": 1500.0, "LGN": 3000.0,
    "SHOL": 4000.0, "SHOLU": 4000.0, "BNK": 5500.0, "BNKU": 5500.0,
    "BAY": 4500.0, "BAYS": 5000.0, "INLT": 4500.0, "ESTY": 5500.0,
    "STM": 4000.0, "STMM": 2000.0,
}

# Physically calibrated spatial half-extents (meters) for named major Irish banks, bays, islands, and loughs.
# Features > MAX_ACCEPTED_UNCERTAINTY_M (12,500 m) are explicitly classified as coarse/broad and rejected when bare!
NAMED_FEATURE_EXTENT_OVERRIDES_M: dict[str, float] = {
    # Major named offshore sandbanks (physical half-length along axis)
    "arklow bank": 11500.0,
    "blackwater bank": 7500.0,
    "kish bank": 5500.0,
    "codling bank": 7000.0,
    "long bank": 4500.0,
    "lucifer shoals": 3000.0,
    "glassgorman banks": 4000.0,
    "india bank": 3500.0,
    "burford bank": 2500.0,
    "holdens bed": 2000.0,
    "north bull island": 2500.0,
    "south bull": 2200.0,
    # Compact bays, harbours & loughs (accepted with honest extent uncertainty)
    "dublin bay": 5500.0,
    "cork harbor": 4500.0,
    "waterford harbor": 5000.0,
    "wexford harbor": 3500.0,
    "wexford bay": 4500.0,
    "rosslare bay": 4500.0,
    "south bay": 4500.0,
    "tramore bay": 3000.0,
    "dundalk bay": 8000.0,
    "carlingford lough": 7500.0,
    "sligo bay": 6000.0,
    "killala bay": 5500.0,
    "broadhaven bay": 5500.0,
    "blacksod bay": 7500.0,
    "sheep haven": 5500.0,
    "mulroy bay": 6500.0,
    "ballyteige bay": 5500.0,
    "brandon bay": 5500.0,
    "tralee bay": 6500.0,
    "mal bay": 8000.0,
    "ballycotton bay": 4000.0,
    "youghal bay": 4000.0,
    "dungarvan harbor": 3500.0,
    "courtmacsherry bay": 4000.0,
    "clonakilty bay": 3500.0,
    "roscarbery bay": 3000.0,
    "dunmanus bay": 10000.0,
    "roaringwater bay": 6500.0,
    "bear haven": 4500.0,
    "kinvarra bay": 4000.0,
    "liscannor bay": 4000.0,
    "river liffey": 3000.0,
    # Larger Irish islands (physical half-length)
    "achill island": 9000.0,
    "valentia island": 5500.0,
    "aran islands": 11000.0,
    "inishmore": 6500.0,
    "inishmaan": 2500.0,
    "inisheer": 2000.0,
    "clare island": 3500.0,
    "inishbofin": 3000.0,
    "aranmore": 3500.0,
    "arranmore": 3500.0,
    "tory island": 2500.0,
    "rathlin island": 4500.0,
    "clear island": 2800.0,
    "cape clear island": 2800.0,
    "saltee islands": 2500.0,
    "blasket islands": 5000.0,
    "great blasket island": 3000.0,
    "skellig islands": 2000.0,
    "lambay island": 1500.0,
    "irelands eye": 800.0,
    "sherkin island": 2500.0,
    "whiddy island": 2500.0,
    "dursey island": 3000.0,
    "bere island": 4500.0,
    "bear island": 4500.0,
    # Broad regional mega-bays, long sea loughs, and multi-county estuaries (> 12,500 m -> rejected when bare!)
    "galway bay": 22000.0,
    "donegal bay": 22000.0,
    "dingle bay": 18000.0,
    "bantry bay": 17000.0,
    "clew bay": 14000.0,
    "lough swilly": 17000.0,
    "lough foyle": 14000.0,
    "belfast lough": 13500.0,
    "kenmare river": 18000.0,
    "kenmare bay": 18000.0,
    "river shannon": 40000.0,
    "shannon estuary": 35000.0,
    "shannon": 40000.0,
    "river suir": 18000.0,
    "river barrow": 18000.0,
    "river blackwater": 18000.0,
    "river boyne": 14000.0,
    "river foyle": 15000.0,
    "river lee": 14000.0,
    "river slaney": 15000.0,
    "river moy": 14000.0,
    "river erne": 16000.0,
    "river fergus": 13500.0,
    "river bandon": 13500.0,
    "newry river": 13000.0,
}

# Explicit set of coarse/broad regional waterbodies/rivers that MUST be rejected when named bare without a sub-place
COARSE_BARE_WATERBODIES: frozenset[str] = frozenset(
    k for k, v in NAMED_FEATURE_EXTENT_OVERRIDES_M.items() if v > MAX_ACCEPTED_UNCERTAINTY_M
)

# Priority weights by feature code (strongly preferring maritime hazards/lighthouses/harbours over generic localities)
FEATURE_PRIORITY: dict[str, int] = {
    "LTHSE": 100, "BCN": 96, "CGLS": 96, "PIER": 92, "BRKW": 92, "QUAY": 90, "WHRF": 90, "SLIP": 88,
    "RK": 90, "RKS": 90, "RF": 90, "RFS": 90, "SHOL": 88, "BNK": 88, "BAR": 88, "ENTR": 88,
    "CAPE": 88, "HDLD": 88, "PT": 86, "PTS": 86, "PROM": 86, "SPIT": 85, "CLF": 84,
    "ISL": 84, "ISLS": 83, "ISLT": 83, "FLTT": 82, "BCH": 82, "COVE": 82, "HBR": 84, "HBRX": 82, "PRT": 82,
    "ANCH": 80, "RDST": 80, "BAY": 78, "INLT": 78, "ESTY": 76, "SD": 78, "STRT": 76, "CHN": 76, "CHNM": 76,
    "PEN": 74, "DOCK": 82, "DCKY": 82, "FT": 76, "CSTL": 72, "HLL": 70, "MT": 70,
    "PPLC": 68, "PPLA": 66, "PPLA2": 66, "PPL": 64, "PPLX": 60, "PPLL": 58, "LCTY": 52, "RUIN": 50,
    "STM": 48, "STMM": 68,
}

# 32-point maritime compass azimuths (degrees clockwise from true North) and angular half-sector uncertainty
COMPASS_BEARINGS_DEG: dict[str, tuple[float, float]] = {
    # 4 cardinal (half-arc = 22.5 deg for 8-point reporting precision)
    "n": (0.0, 22.5), "north": (0.0, 22.5), "northerly": (0.0, 22.5),
    "e": (90.0, 22.5), "east": (90.0, 22.5), "easterly": (90.0, 22.5),
    "s": (180.0, 22.5), "south": (180.0, 22.5), "southerly": (180.0, 22.5),
    "w": (270.0, 22.5), "west": (270.0, 22.5), "westerly": (270.0, 22.5),
    # 4 intercardinal (8-point: half-arc = 22.5 deg)
    "ne": (45.0, 22.5), "northeast": (45.0, 22.5), "north east": (45.0, 22.5),
    "se": (135.0, 22.5), "southeast": (135.0, 22.5), "south east": (135.0, 22.5),
    "sw": (225.0, 22.5), "southwest": (225.0, 22.5), "south west": (225.0, 22.5),
    "nw": (315.0, 22.5), "northwest": (315.0, 22.5), "north west": (315.0, 22.5),
    # 8 secondary intercardinal (16-point: half-arc = 11.25 deg)
    "nne": (22.5, 11.25), "ene": (67.5, 11.25), "ese": (112.5, 11.25), "sse": (157.5, 11.25),
    "ssw": (202.5, 11.25), "wsw": (247.5, 11.25), "wnw": (292.5, 11.25), "nnw": (337.5, 11.25),
    # 16 quarter-winds / "by" points (32-point: half-arc = 5.625 deg)
    "n by e": (11.25, 5.625), "ne by n": (33.75, 5.625), "ne by e": (56.25, 5.625), "e by n": (78.75, 5.625),
    "e by s": (101.25, 5.625), "se by e": (123.75, 5.625), "se by s": (146.25, 5.625), "s by e": (168.75, 5.625),
    "s by w": (191.25, 5.625), "sw by s": (213.75, 5.625), "sw by w": (236.25, 5.625), "w by s": (258.75, 5.625),
    "w by n": (281.25, 5.625), "nw by w": (303.75, 5.625), "nw by n": (326.25, 5.625), "n by w": (348.75, 5.625),
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_dirs() -> None:
    RAW_OUT_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_OUT_DIR.mkdir(parents=True, exist_ok=True)


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=False) + "\n", encoding="utf-8")


def to_repo_relative(path: Path) -> str:
    return str(path.resolve().relative_to(REPO_ROOT.resolve()))


def dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
