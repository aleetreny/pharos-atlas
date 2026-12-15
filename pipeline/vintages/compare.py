"""Massive auditable contrast of data/processed/global/lights.parquet by light_id
against newly ingested 2026 official hydrographic catalogs and existing national coordinate catalogs.

Core methodological principles:
1. Never assume identity or active currency ("vigencia") from spatial proximity alone.
   Proximity-only matches (<= 250 m without Admiralty ID, name, or multi-field optical corroboration)
   are explicitly quarantined as 'proximity_only_unverified' with identity_confirmed=False.
2. Strictly separate license tiers ('public_domain_cc0', 'permissive_attribution',
   'noncommercial_or_sharealike', 'restricted_reference') and emit permissive-only contrast columns
   alongside all-operational contrast columns.
3. Quantify position drift, focal height, nominal range, IALA characteristics, explicit light sectors,
   vigencia/operational status, and genuinely unseen official national references.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from .fetch import OUT_DIR, write_json

EARTH_RADIUS_M = 6_371_008.8

# Strict license tier classification and source role registry
SOURCE_META: dict[str, dict[str, str]] = {
    # 3 NEW official 2026 operational hydrographic catalogs (ingested in pipeline/vintages)
    "fr_shom_balisage": {"role": "operational_official", "license_tier": "permissive_attribution", "vintage": "2026-06-17", "origin": "vintages_new"},
    "fi_vayla": {"role": "operational_official", "license_tier": "permissive_attribution", "vintage": "2026-12-15", "origin": "vintages_new"},
    "nl_rws": {"role": "operational_official", "license_tier": "public_domain_cc0", "vintage": "2026-12-15", "origin": "vintages_new"},
    # Existing national operational official catalogs (data/processed/national/stations.parquet)
    "ca_ccg_notmar": {"role": "operational_official", "license_tier": "permissive_attribution", "vintage": "2026-12", "origin": "national_existing"},
    "no_kystverket": {"role": "operational_official", "license_tier": "permissive_attribution", "vintage": "2026-12", "origin": "national_existing"},
    "de_bsh": {"role": "operational_official", "license_tier": "permissive_attribution", "vintage": "2026-12", "origin": "national_existing"},
    "au_amsa": {"role": "operational_official", "license_tier": "permissive_attribution", "vintage": "2026-12", "origin": "national_existing"},
    "ie_irishlights": {"role": "operational_official", "license_tier": "permissive_attribution", "vintage": "2026-12", "origin": "national_existing"},
    "ar_shn": {"role": "operational_official", "license_tier": "permissive_attribution", "vintage": "Pub.H-539", "origin": "national_existing"},
    "es_ihm": {"role": "operational_official", "license_tier": "noncommercial_or_sharealike", "vintage": "2026-12", "origin": "national_existing"},
    # Secondary / wiki / NGO / historical / heritage (NEVER mixed into operational vigencia)
    "se_fyrwiki": {"role": "secondary_wiki", "license_tier": "noncommercial_or_sharealike", "vintage": "2026-12", "origin": "national_existing"},
    "flan_fr": {"role": "historical_archive", "license_tier": "permissive_attribution", "vintage": "1775-1929", "origin": "national_existing"},
    "lan_uk_ew": {"role": "historical_archive", "license_tier": "noncommercial_or_sharealike", "vintage": "1514-1911", "origin": "national_existing"},
    "es_hngis": {"role": "historical_archive", "license_tier": "noncommercial_or_sharealike", "vintage": "1600-2015", "origin": "national_existing"},
    "uk_hes_scotland": {"role": "heritage_monument", "license_tier": "permissive_attribution", "vintage": "2026", "origin": "national_existing"},
    "us_nps_nrhp": {"role": "heritage_monument", "license_tier": "public_domain_cc0", "vintage": "2026", "origin": "national_existing"},
    "fr_merimee": {"role": "heritage_monument", "license_tier": "permissive_attribution", "vintage": "2026", "origin": "national_existing"},
    "us_uslhs_lenses": {"role": "ngo_lens_registry", "license_tier": "restricted_reference", "vintage": "2026", "origin": "national_existing"},
    "cl_cmn": {"role": "heritage_monument", "license_tier": "public_domain_cc0", "vintage": "2025", "origin": "national_existing"},
}

PERMISSIVE_TIERS = {"public_domain_cc0", "permissive_attribution"}

# Generic nautical stop-words stripped for distinctive-token comparison
STOP_TOKENS = {
    "light", "lights", "lighthouse", "beacon", "buoy", "tower", "station", "aid",
    "faro", "farol", "baliza", "boya", "luz", "luces", "dique", "muelle", "puerto", "cabo", "punta", "isla",
    "phare", "feu", "feux", "balise", "bouee", "tourelle", "cap", "pointe", "ile", "port", "jetee", "mole", "digue",
    "fyr", "fyrtorn", "lykt", "lykte", "baken", "boye", "stasjon", "odde", "nes", "holme", "skjaer", "oy",
    "majakka", "loisto", "sektoriloisto", "linjamerkki", "reunamerkki", "poiju", "viitta", "saari", "luoto", "niemi",
    "vuurtoren", "lichttoren", "lichtopstand", "havenlicht", "oeverlicht", "sectorlicht", "lichtenlijn", "licht", "haven",
    "leuchtturm", "leuchtfeuer", "feuer", "tonne", "bake", "mole", "hafen", "unterfeuer", "oberfeuer", "richtfeuer",
    "point", "pt", "cape", "head", "island", "is", "isle", "islet", "rock", "rocks", "reef", "shoal", "bank",
    "harbor", "harbour", "port", "bay", "cove", "channel", "river", "entrance", "approach", "breakwater", "pier",
    "jetty", "wharf", "mole", "quay", "dock", "north", "south", "east", "west", "n", "s", "e", "w", "ne", "nw", "se", "sw",
    "front", "rear", "upper", "lower", "inner", "outer", "main", "new", "old", "no", "nr", "number", "range", "leading",
    "direction", "directional", "sector", "racon", "ais", "fog", "bell", "horn", "whistle", "wharf", "headland",
    "de", "del", "la", "las", "los", "el", "du", "des", "le", "les", "d", "l", "of", "the", "and", "et", "en", "au", "aux", "st", "saint", "sainte", "san", "santa",
}

# Mapping NGA geopolitical region prefixes to operational national catalog coverage
NGA_COVERED_REGION_PREFIXES: dict[str, tuple[str, str]] = {
    "CANADA": ("CA", "ca_ccg_notmar"),
    "NEWFOUNDLAND": ("CA", "ca_ccg_notmar"),
    "LABRADOR": ("CA", "ca_ccg_notmar"),
    "NOVA SCOTIA": ("CA", "ca_ccg_notmar"),
    "GULF OF ST. LAWRENCE": ("CA", "ca_ccg_notmar"),
    "ST. LAWRENCE": ("CA", "ca_ccg_notmar"),
    "HUDSON": ("CA", "ca_ccg_notmar"),
    "BRITISH COLUMBIA": ("CA", "ca_ccg_notmar"),
    "NORWAY": ("NO", "no_kystverket"),
    "SVALBARD": ("SJ", "no_kystverket"),
    "JAN MAYEN": ("SJ", "no_kystverket"),
    "SPAIN": ("ES", "es_ihm"),
    "BALEARIC": ("ES", "es_ihm"),
    "CANARY ISLANDS": ("ES", "es_ihm"),
    "CEUTA": ("ES", "es_ihm"),
    "MELILLA": ("ES", "es_ihm"),
    "GERMANY": ("DE", "de_bsh"),
    "AUSTRALIA": ("AU", "au_amsa"),
    "TASMANIA": ("AU", "au_amsa"),
    "IRELAND": ("IE", "ie_irishlights"),
    "FRANCE": ("FR", "fr_shom_balisage"),
    "CORSICA": ("FR", "fr_shom_balisage"),
    "GUADELOUPE": ("GP", "fr_shom_balisage"),
    "MARTINIQUE": ("MQ", "fr_shom_balisage"),
    "FRENCH GUIANA": ("GF", "fr_shom_balisage"),
    "REUNION": ("RE", "fr_shom_balisage"),
    "MAYOTTE": ("YT", "fr_shom_balisage"),
    "NEW CALEDONIA": ("NC", "fr_shom_balisage"),
    "FRENCH POLYNESIA": ("PF", "fr_shom_balisage"),
    "SOCIETY ISLANDS": ("PF", "fr_shom_balisage"),
    "TUAMOTU": ("PF", "fr_shom_balisage"),
    "MARQUESAS": ("PF", "fr_shom_balisage"),
    "ST. PIERRE": ("PM", "fr_shom_balisage"),
    "WALLIS": ("WF", "fr_shom_balisage"),
    "FINLAND": ("FI", "fi_vayla"),
    "ALAND": ("FI", "fi_vayla"),
    "NETHERLANDS": ("NL", "nl_rws"),
    "BONAIRE": ("BQ", "nl_rws"),
    "ST. EUSTATIUS": ("BQ", "nl_rws"),
    "ARGENTINA": ("AR", "ar_shn"),
}


def _is_missing(val: Any) -> bool:
    if val is None:
        return True
    try:
        res = pd.isna(val)
        return bool(res) if isinstance(res, (bool, np.bool_)) else False
    except (TypeError, ValueError):
        return False


def normalize_admiralty(val: Any) -> str | None:
    if _is_missing(val):
        return None
    s = re.sub(r"\s+", "", str(val).strip().upper())
    # Strip leading "INT " or "ADM " if present
    s = re.sub(r"^(?:INT|ADM)", "", s)
    s = re.sub(r"\.0+$|(?<=\.\d)0+$", "", s)
    if not s or not re.match(r"^[A-Z]\d{3,5}(?:\.\d+)?$", s):
        return None
    return s


def normalize_name(val: Any) -> str:
    if _is_missing(val):
        return ""
    s = str(val).strip()
    if "|" in s:
        s = s.split("|", 1)[0].strip()
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii").lower()
    s = re.sub(r"^[\-\.\*\s]+", "", s)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return " ".join(s.split())


def significant_tokens(norm_name: str) -> set[str]:
    if not norm_name:
        return set()
    return {t for t in norm_name.split() if len(t) >= 3 and t not in STOP_TOKENS and not t.isdigit()}


def name_similarity(a_raw: Any, b_raw: Any) -> tuple[float, float, int]:
    """Return (best_seq_ratio, sig_token_jaccard, shared_sig_tokens) handling bilingual 'A / B' names."""
    if _is_missing(a_raw) or _is_missing(b_raw):
        return 0.0, 0.0, 0
    a_variants = [normalize_name(x) for x in re.split(r"[/|]", str(a_raw)) if normalize_name(x)]
    b_variants = [normalize_name(x) for x in re.split(r"[/|]", str(b_raw)) if normalize_name(x)]
    if not a_variants or not b_variants:
        return 0.0, 0.0, 0

    best_seq = 0.0
    best_jacc = 0.0
    best_shared = 0
    for av in a_variants:
        ta = significant_tokens(av)
        av_core = " ".join(sorted(ta)) if ta else av
        for bv in b_variants:
            tb = significant_tokens(bv)
            bv_core = " ".join(sorted(tb)) if tb else bv
            seq_full = SequenceMatcher(None, av, bv).ratio()
            seq_core = SequenceMatcher(None, av_core, bv_core).ratio() if (ta and tb) else 0.0
            # Prefix/substring boost for strong multi-char distinctive tokens (e.g., 'torbjornskjaer' vs 'torbjornskjaer fyr')
            sub_boost = 0.0
            if ta and tb:
                shared = len(ta & tb)
                union = len(ta | tb)
                jacc = shared / union if union else 0.0
                # Also check prefix/fuzzy match between distinctive tokens (len >= 5)
                if shared == 0:
                    for xa in ta:
                        if len(xa) >= 5:
                            for xb in tb:
                                if len(xb) >= 5 and (xa in xb or xb in xa or SequenceMatcher(None, xa, xb).ratio() >= 0.84):
                                    shared = 1
                                    jacc = max(jacc, 1.0 / max(len(ta), len(tb)))
                                    sub_boost = 0.78
                                    break
                else:
                    if ta <= tb or tb <= ta:
                        sub_boost = 0.85 if any(len(t) >= 5 for t in (ta & tb)) else 0.76
                best_jacc = max(best_jacc, jacc)
                best_shared = max(best_shared, shared)
            best_seq = max(best_seq, seq_full, seq_core, sub_boost)
    return round(best_seq, 4), round(best_jacc, 4), best_shared


def parse_iala_signature(char_raw: Any, remarks_raw: Any = None) -> dict[str, Any]:
    """Parse normalized IALA rhythm class, group, period (seconds), and color set."""
    txt = "" if _is_missing(char_raw) else str(char_raw)
    rem = "" if _is_missing(remarks_raw) else str(remarks_raw)
    if not txt.strip():
        return {"rhythm": None, "group": None, "period_s": None, "colors": ""}

    # Take first line / primary signal before ';' or ' | '
    first = re.split(r"[\n;|]", txt.strip())[0]
    full_clean = " ".join(txt.split())

    # Rhythm class (order matters: longer tokens first; handles glued colors like 'FlW', 'IsoR', and FI typo 'FI (2)')
    rhythm = None
    rhythm_patterns = [
        (r"\bAl\.?\s*(?:Fl|Oc|Iso|LFl|F)", "Al"),
        (r"\bVQ\s*\+\s*LFl", "VQ+LFl"),
        (r"\bQ\s*\+\s*LFl", "Q+LFl"),
        (r"\bF\.?\s*Fl", "FFl"),
        (r"\bL\.?\s*Fl", "LFl"),
        (r"\bFl\s*LFl", "FlLFl"),
        (r"\bU\.?\s*Q(?![a-z])", "UQ"),
        (r"\bV\.?\s*Q(?![a-z])", "VQ"),
        (r"\bI\.?\s*Q(?![a-z])", "IQ"),
        (r"\bIso(?![a-z])", "Iso"),
        (r"\bOc(?![a-z])", "Oc"),
        (r"\bMo(?![a-z])", "Mo"),
        (r"\bFl(?![a-z])", "Fl"),
        (r"\bFI(?=\s*(?:\(|\d|[WRGYB]))", "Fl"),
        (r"\bAl(?![a-z])", "Al"),
        (r"\bQ(?![a-z])", "Q"),
        (r"\bF(?:\.|(?=\s|$|[WRGYB]|\())", "F"),
        # Spanish / Norwegian abbreviations
        (r"\bGp\.?\s*D(?:\.|(?=\s|[BRVA]))", "Fl"),
        (r"\bD(?:es)?(?:\.|(?=\s|[BRVA]))", "Fl"),
        (r"\bGp\.?\s*Oc", "Oc"),
    ]
    for pat, code in rhythm_patterns:
        if re.search(pat, first, re.I if code not in {"Fl", "F", "Q"} else 0):
            rhythm = code
            break
    if rhythm is None:
        if re.search(r"\bfl(?![a-z])", first, re.I):
            rhythm = "Fl"
        elif re.search(r"\bF\.?\b", first):
            rhythm = "F"

    # Group e.g. (2), (2+1), (3), (A)
    grp_m = re.search(r"\(([0-9A-Za-z\+]+)\)", first)
    group = f"({grp_m.group(1)})" if grp_m else None

    # Period in seconds
    period_s = None
    per_m = re.search(r"(?:period\s*)?(\d+(?:[.,]\d+)?)\s*s\b", full_clean, re.I)
    if per_m:
        try:
            period_s = float(per_m.group(1).replace(",", "."))
        except ValueError:
            period_s = None

    # Colors from characteristic string (handles both spaced 'Fl W' and glued 'FlW', 'Oc(2)WRG')
    colors: set[str] = set()
    # Strip known rhythm prefixes before extracting glued color letters
    stripped = re.sub(
        r"\b(?:Dir\.?|Al\.?|VQ\+LFl|Q\+LFl|F\.?Fl|L\.?Fl|FlLFl|UQ|VQ|IQ|Iso|Oc|Mo|Fl|FI|Q|F)(?=\.|(?:\s|$|[WRGYB]|\())",
        " ",
        first,
    )
    for m in re.finditer(r"(?<![A-Za-z])([WRGYB]{1,4})(?:\.|(?=\s|$|\d|\())", stripped):
        tok = m.group(1)
        for ch in tok:
            if ch in {"W", "R", "G", "Y", "B"}:
                colors.add("Bu" if ch == "B" else ch)
    for ch in ("W", "R", "G", "Y"):
        if re.search(rf"(?<![A-Za-z]){ch}\.", first):
            colors.add(ch)
    if not colors and re.search(r"\b(?:Des|GpD|GpOc|Ct|G\.?Ct)\b", first):
        for sp, en in (("B", "W"), ("R", "R"), ("V", "G"), ("A", "Y")):
            if re.search(rf"(?<![A-Za-z]){sp}(?![A-Za-z])", first):
                colors.add(en)
    if not colors and rem:
        for ch in ("W", "R", "G", "Y"):
            if re.search(rf"(?<![A-Za-z]){ch}\.\s*\d{{1,3}}°", rem):
                colors.add(ch)

    return {
        "rhythm": rhythm,
        "group": group,
        "period_s": period_s,
        "colors": "".join(sorted(colors)),
    }


def extract_text_sectors(remarks_raw: Any) -> list[tuple[float, float, str | None]]:
    """Extract explicit bearing arcs (start_deg, end_deg, color_hint) from NGA/USCG/national text remarks."""
    if _is_missing(remarks_raw):
        return []
    txt = str(remarks_raw)
    arcs: list[tuple[float, float, str | None]] = []
    # Match patterns like "W. 045°-120°", "R. 120°30'-205°", "010°-195°", "from 045° to 180°"
    pat = re.compile(
        r"(?:([WRGY]|White|Red|Green|Yellow|Obscured|Visible)\.?\s*(?:from\s*)?)?"
        r"(\d{1,3}(?:\.\d+)?)°(?:\s*(\d{1,2})')?\s*(?:-|–|to)\s*"
        r"(\d{1,3}(?:\.\d+)?)°(?:\s*(\d{1,2})')?",
        re.I,
    )
    col_map = {"w": "W", "white": "W", "r": "R", "red": "R", "g": "G", "green": "G", "y": "Y", "yellow": "Y"}
    for m in pat.finditer(txt):
        hint = (m.group(1) or "").lower()
        if hint == "obscured":
            continue
        a1 = float(m.group(2)) + (float(m.group(3)) / 60.0 if m.group(3) else 0.0)
        a2 = float(m.group(4)) + (float(m.group(5)) / 60.0 if m.group(5) else 0.0)
        if 0.0 <= a1 <= 360.0 and 0.0 <= a2 <= 360.0:
            arcs.append((round(a1, 2), round(a2, 2), col_map.get(hint)))
    return arcs


def latlon_to_ecef(lat_deg: np.ndarray, lon_deg: np.ndarray) -> np.ndarray:
    lat = np.radians(lat_deg)
    lon = np.radians(lon_deg)
    cl = np.cos(lat)
    return np.column_stack([
        EARTH_RADIUS_M * cl * np.cos(lon),
        EARTH_RADIUS_M * cl * np.sin(lon),
        EARTH_RADIUS_M * np.sin(lat),
    ])


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def load_reference_universe() -> pd.DataFrame:
    """Load and unify the 3 new 2026 catalogs + all coordinate-bearing national/stations.parquet records."""
    new_df = pd.read_parquet(OUT_DIR / "new_catalogs.parquet")
    nat_df = pd.read_parquet("data/processed/national/stations.parquet")
    nat_df = nat_df[nat_df["lat"].notna() & nat_df["lon"].notna()].copy()

    # Standardize national/stations.parquet into the unified comparison schema
    nat_std = pd.DataFrame({
        "source": nat_df["source"].astype(str),
        "source_id": nat_df["source_id"].astype(str),
        "name": nat_df["name"],
        "lat": nat_df["lat"].astype(float),
        "lon": nat_df["lon"].astype(float),
        "country": nat_df["country"],
        "station_type": nat_df["station_type"],
        "status": nat_df["status"],
        "adm_id": nat_df["adm_id"],
        "national_id": nat_df["national_id"],
        "focal_height_m": nat_df["focal_height_m"],
        "tower_height_m": nat_df["tower_height_m"],
        "nominal_range_nm": nat_df["nominal_range_nm"],
        "light_characteristic": nat_df["light_characteristic"],
        "sector_count": nat_df["structure_desc"].fillna("").apply(lambda s: len(extract_text_sectors(s))),
        "sectors_json": None,
        "structure_desc": nat_df["structure_desc"],
        "license": nat_df["license"],
        "raw_file": nat_df["raw_file"],
        "raw_sha256": nat_df["raw_sha256"],
    })

    new_std = pd.DataFrame({
        "source": new_df["source"].astype(str),
        "source_id": new_df["source_id"].astype(str),
        "name": new_df["name"],
        "lat": new_df["lat"].astype(float),
        "lon": new_df["lon"].astype(float),
        "country": new_df["country"],
        "station_type": new_df["station_type"],
        "status": new_df["status"],
        "adm_id": new_df["adm_id"],
        "national_id": new_df["national_id"],
        "focal_height_m": new_df["focal_height_m"],
        "tower_height_m": new_df["tower_height_m"],
        "nominal_range_nm": new_df["nominal_range_nm"],
        "light_characteristic": new_df["light_characteristic"],
        "sector_count": new_df["sector_count"].fillna(0).astype(int),
        "sectors_json": new_df["sectors_json"],
        "structure_desc": new_df["structure_desc"],
        "license": new_df["license"],
        "raw_file": new_df["raw_file"],
        "raw_sha256": new_df["raw_sha256"],
    })

    ref = pd.concat([new_std, nat_std], ignore_index=True)
    ref["role"] = ref["source"].map(lambda s: SOURCE_META[s]["role"])
    ref["license_tier"] = ref["source"].map(lambda s: SOURCE_META[s]["license_tier"])
    ref["vintage"] = ref["source"].map(lambda s: SOURCE_META[s]["vintage"])
    ref["origin"] = ref["source"].map(lambda s: SOURCE_META[s]["origin"])
    ref["adm_norm"] = ref["adm_id"].map(normalize_admiralty)
    # Pre-parse IALA signatures for fast matching/diffing
    sigs = [parse_iala_signature(c, sd) for c, sd in zip(ref["light_characteristic"], ref["structure_desc"])]
    ref["sig_rhythm"] = [s["rhythm"] for s in sigs]
    ref["sig_group"] = [s["group"] for s in sigs]
    ref["sig_period_s"] = [s["period_s"] for s in sigs]
    ref["sig_colors"] = [s["colors"] for s in sigs]
    ref["has_structured_sector_layer"] = ref["source"].isin({"fr_shom_balisage", "fi_vayla", "nl_rws"})
    return ref


def covered_jurisdiction(row_source: str, region: Any) -> tuple[str | None, str | None]:
    """Identify if a light_id falls inside a jurisdiction covered by an operational 2026 catalog."""
    if row_source == "uscg":
        return "US", "uscg_navcen_2026"
    reg = "" if _is_missing(region) else str(region).upper().strip()
    if not reg:
        return None, None
    for prefix, (iso2, catalog_src) in NGA_COVERED_REGION_PREFIXES.items():
        if prefix in reg:
            return iso2, catalog_src
    return None, None


def classify_match(
    *,
    adm_match: bool,
    dist_m: float,
    second_gap_m: float,
    name_seq: float,
    sig_jacc: float,
    shared_sig_tok: int,
    g_sig: dict[str, Any],
    r_sig: dict[str, Any],
    g_focal: float | None,
    r_focal: float | None,
    g_range: float | None,
    r_range: float | None,
    tie_competing_name: bool,
) -> tuple[str, bool, float]:
    """Strict Anti-Proximity-Fallacy classification. Returns (match_tier, identity_confirmed, rank_score)."""
    # 1. Admiralty exact ID
    if adm_match:
        if dist_m <= 2000.0:
            return "corroborated_admiralty", True, 100.0 - min(dist_m / 200.0, 10.0)
        return "admiralty_id_far_mismatch", False, 20.0

    # Check optical signature corroboration (rhythm + period + secondary physical anchor)
    rhythm_eq = bool(g_sig["rhythm"] and r_sig["rhythm"] and g_sig["rhythm"] == r_sig["rhythm"])
    period_eq = (
        g_sig["period_s"] is not None
        and r_sig["period_s"] is not None
        and abs(g_sig["period_s"] - r_sig["period_s"]) <= 0.5
    )
    color_overlap = bool(set(g_sig["colors"]) & set(r_sig["colors"])) if (g_sig["colors"] and r_sig["colors"]) else False
    focal_near = (
        g_focal is not None and r_focal is not None and abs(g_focal - r_focal) <= max(3.0, 0.15 * max(g_focal, r_focal))
    )
    range_near = g_range is not None and r_range is not None and abs(g_range - r_range) <= 2.0
    strong_optical = rhythm_eq and (period_eq or g_sig["rhythm"] == "F") and (color_overlap or focal_near or range_near)

    # 2. Name + position corroboration
    strong_name = (name_seq >= 0.72) or (sig_jacc >= 0.50 and shared_sig_tok >= 1)
    very_strong_name = (name_seq >= 0.85) or (sig_jacc >= 0.75 and shared_sig_tok >= 1)

    if dist_m <= 500.0 and strong_name:
        if tie_competing_name and second_gap_m < 50.0 and name_seq < 0.85:
            return "ambiguous_multi_candidate", False, 15.0
        if second_gap_m >= 50.0 or very_strong_name or strong_optical:
            score = 80.0 + 10.0 * name_seq - min(dist_m / 100.0, 5.0) + (3.0 if strong_optical else 0.0)
            return "corroborated_name_position", True, score
        return "ambiguous_multi_candidate", False, 15.0

    if 500.0 < dist_m <= 1500.0 and very_strong_name and second_gap_m >= 250.0:
        score = 72.0 + 8.0 * name_seq - min(dist_m / 300.0, 5.0)
        return "corroborated_name_position", True, score

    # 3. Optical signature corroboration at very close isolated position (essential when S-57 OBJNAM is missing, e.g. SHOM)
    if dist_m <= 150.0 and strong_optical and second_gap_m >= 80.0:
        score = 68.0 - min(dist_m / 30.0, 5.0) + (2.0 if focal_near else 0.0) + (2.0 if range_near else 0.0)
        return "corroborated_optical_signature", True, score

    # 4. Quarantine proximity-only (<= 250 m without corroboration) — NEVER confirmed identity!
    if dist_m <= 250.0:
        if second_gap_m < 50.0:
            return "ambiguous_multi_candidate", False, 10.0
        return "proximity_only_unverified", False, 12.0 - min(dist_m / 50.0, 5.0)

    return "no_match", False, 0.0


def evaluate_char_agreement(g_sig: dict[str, Any], r_sig: dict[str, Any]) -> tuple[bool | None, float | None, bool | None, str]:
    gr = None if _is_missing(g_sig.get("rhythm")) else str(g_sig["rhythm"])
    rr = None if _is_missing(r_sig.get("rhythm")) else str(r_sig["rhythm"])
    gp = None if _is_missing(g_sig.get("period_s")) else float(g_sig["period_s"])
    rp = None if _is_missing(r_sig.get("period_s")) else float(r_sig["period_s"])
    gc = "" if _is_missing(g_sig.get("colors")) else str(g_sig["colors"])
    rc = "" if _is_missing(r_sig.get("colors")) else str(r_sig["colors"])

    rhythm_match: bool | None = (gr == rr) if (gr and rr) else None
    period_diff: float | None = round(rp - gp, 2) if (gp is not None and rp is not None) else None
    colors_match: bool | None = (gc == rc) if (gc and rc) else None

    if rhythm_match is None and period_diff is None and colors_match is None:
        return None, None, None, "insufficient_data"
    p_ok = True if period_diff is None else abs(period_diff) <= 0.5
    r_ok = True if rhythm_match is None else rhythm_match
    c_ok = True if colors_match is None else colors_match
    if r_ok and p_ok and c_ok:
        return rhythm_match, period_diff, colors_match, "agree"
    if r_ok and p_ok and not c_ok:
        return rhythm_match, period_diff, colors_match, "color_diff_only"
    return rhythm_match, period_diff, colors_match, "rhythm_or_period_diff"


def normalize_operational_status(status_raw: Any) -> str:
    s = "" if _is_missing(status_raw) else str(status_raw).strip().lower()
    if s in {"active", "operativ", "listed", "active_or_historical"}:
        return "active"
    if s in {"extinguished", "decommissioned", "extinct_or_historical"}:
        return "inactive_or_extinguished"
    if s.startswith("fi_status_code_"):
        return "unverified_source_status_code"
    return "unknown"


def _drift_bucket(dist_m: float | None) -> str | None:
    if dist_m is None or (isinstance(dist_m, float) and math.isnan(dist_m)):
        return None
    if dist_m <= 25.0:
        return "<=25m"
    if dist_m <= 100.0:
        return "25-100m"
    if dist_m <= 500.0:
        return "100-500m"
    if dist_m <= 2000.0:
        return "500-2000m"
    return ">2000m"


def build_unseen_references(
    ref: pd.DataFrame,
    matched_ref_keys: set[tuple[str, str]],
) -> pd.DataFrame:
    """Identify official active national references not corroborated to data/processed/global/lights.parquet,
    and cross-check against the full 42,994-row raw NGA Marlin snapshot (read-only).
    """
    op_ref = ref[ref["role"] == "operational_official"].copy()
    op_ref["is_matched_global_lights"] = [
        (src, sid) in matched_ref_keys for src, sid in zip(op_ref["source"], op_ref["source_id"])
    ]
    unseen = op_ref[~op_ref["is_matched_global_lights"]].copy()

    # Read raw 42,994-row NGA Marlin snapshot (read-only) to check if unseen national aid was merely filtered out
    raw_marlin = json.loads(Path("data/raw/nga/marlin.json").read_bytes())["ngalol"]
    m_lats: list[float] = []
    m_lons: list[float] = []
    m_adms: set[str] = set()
    dms_re = re.compile(r"""(\d+)°(\d+)'([\d.]+)"([NS])\s+(\d+)°(\d+)'([\d.]+)"([EW])""")
    for r in raw_marlin:
        _, _, adm = (r.get("featureNumber") or "").partition("\n")
        an = normalize_admiralty(adm)
        if an:
            m_adms.add(an)
        pm = dms_re.fullmatch((r.get("position") or "").strip())
        if pm:
            lat = (float(pm[1]) + float(pm[2]) / 60 + float(pm[3]) / 3600) * (-1 if pm[4] == "S" else 1)
            lon = (float(pm[5]) + float(pm[6]) / 60 + float(pm[7]) / 3600) * (-1 if pm[8] == "W" else 1)
            m_lats.append(lat)
            m_lons.append(lon)

    m_tree = cKDTree(latlon_to_ecef(np.array(m_lats), np.array(m_lons)))
    u_xyz = latlon_to_ecef(unseen["lat"].to_numpy(), unseen["lon"].to_numpy())
    dists, _ = m_tree.query(u_xyz, k=1)

    adm_in_raw = unseen["adm_norm"].isin(m_adms)
    near_raw_250m = dists <= 250.0
    unseen["nearest_raw_marlin_m"] = np.round(dists, 1)
    unseen["adm_present_in_raw_marlin"] = adm_in_raw.to_numpy()
    unseen["raw_marlin_relation"] = np.where(
        adm_in_raw,
        "in_raw_marlin_by_admiralty_filtered_out",
        np.where(
            near_raw_250m,
            "near_raw_marlin_250m_unverified",
            "absent_from_raw_marlin_2022",
        ),
    )

    major_types = {
        "lighthouse",
        "lighthouse_station",
        "lighthouse_or_major_light",
        "lighthouse_or_tower",
        "tower_lighted",
        "sector_light",
        "minor_lighthouse",
        "landmark_or_lighthouse",
    }
    unseen["is_major_lighthouse_candidate"] = (
        unseen["station_type"].isin(major_types)
        | (unseen["nominal_range_nm"].fillna(0) >= 10.0)
        | (unseen["focal_height_m"].fillna(0) >= 15.0)
    ) & (~unseen["station_type"].isin({"buoy", "spar_buoy", "buoy_(lighted)"}))

    cols = [
        "source",
        "source_id",
        "origin",
        "vintage",
        "country",
        "name",
        "lat",
        "lon",
        "station_type",
        "status",
        "adm_id",
        "national_id",
        "focal_height_m",
        "tower_height_m",
        "nominal_range_nm",
        "light_characteristic",
        "sector_count",
        "is_major_lighthouse_candidate",
        "nearest_raw_marlin_m",
        "adm_present_in_raw_marlin",
        "raw_marlin_relation",
        "license",
        "license_tier",
    ]
    return unseen[cols].reset_index(drop=True)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    lights = pd.read_parquet("data/processed/global/lights.parquet")
    assert lights["light_id"].is_unique, "lights.parquet light_id must be unique"

    ref = load_reference_universe()
    print(f"Loaded lights={len(lights):,}, reference_universe={len(ref):,} across {ref['source'].nunique()} sources", flush=True)

    # Precompute light signatures & text sectors
    g_adms = [normalize_admiralty(v) for v in lights["admiralty"]]
    g_sigs = [parse_iala_signature(c, r) for c, r in zip(lights["characteristic"], lights["remarks"])]
    g_text_secs = [extract_text_sectors(r) for r in lights["remarks"]]
    g_lats = lights["lat"].to_numpy(dtype=float)
    g_lons = lights["lon"].to_numpy(dtype=float)
    g_valid_coord = np.isfinite(g_lats) & np.isfinite(g_lons)

    # Index reference records by source (ECEF KDTree + Admiralty dictionary)
    source_indices: dict[str, dict[str, Any]] = {}
    for src, grp in ref.groupby("source", sort=True):
        grp_reset = grp.reset_index(drop=True)
        xyz = latlon_to_ecef(grp_reset["lat"].to_numpy(), grp_reset["lon"].to_numpy())
        tree = cKDTree(xyz)
        adm_map: dict[str, list[int]] = {}
        for idx, a in enumerate(grp_reset["adm_norm"]):
            if a:
                adm_map.setdefault(a, []).append(idx)
        source_indices[str(src)] = {
            "df": grp_reset,
            "tree": tree,
            "adm_map": adm_map,
            "role": SOURCE_META[str(src)]["role"],
            "license_tier": SOURCE_META[str(src)]["license_tier"],
        }

    # Query all lights against every source
    g_xyz = np.zeros((len(lights), 3), dtype=float)
    g_xyz[g_valid_coord] = latlon_to_ecef(g_lats[g_valid_coord], g_lons[g_valid_coord])

    candidate_rows: list[dict[str, Any]] = []
    # Keep best match per light_id across 3 clean buckets:
    # (a) permissive operational only, (b) all operational (adds es_ihm), (c) secondary/historical
    best_perm_op: dict[int, dict[str, Any]] = {}
    best_all_op: dict[int, dict[str, Any]] = {}
    best_hist_sec: dict[int, dict[str, Any]] = {}
    matched_ref_keys: set[tuple[str, str]] = set()

    SEARCH_RADIUS_M = 1550.0  # Chord distance upper bound for 1,500 m geodesic

    for src, sinfo in source_indices.items():
        sdf = sinfo["df"]
        tree: cKDTree = sinfo["tree"]
        adm_map: dict[str, list[int]] = sinfo["adm_map"]
        role = sinfo["role"]
        lic_tier = sinfo["license_tier"]

        # Vectorized spatial radius search for all valid-coord lights
        valid_idxs = np.nonzero(g_valid_coord)[0]
        neighbors_list = tree.query_ball_point(g_xyz[valid_idxs], r=SEARCH_RADIUS_M)
        spatial_map = {int(g_i): neigh for g_i, neigh in zip(valid_idxs, neighbors_list) if neigh}

        # Evaluate lights that have either spatial neighbors OR Admiralty ID match in this source
        eval_indices = set(spatial_map.keys())
        if adm_map:
            for g_i, ga in enumerate(g_adms):
                if ga and ga in adm_map:
                    eval_indices.add(g_i)

        for g_i in sorted(eval_indices):
            g_lat = float(g_lats[g_i]) if g_valid_coord[g_i] else None
            g_lon = float(g_lons[g_i]) if g_valid_coord[g_i] else None
            ga = g_adms[g_i]
            g_name = lights["name"].iat[g_i]
            g_focal = None if pd.isna(lights["focal_m"].iat[g_i]) else float(lights["focal_m"].iat[g_i])
            g_range = None if pd.isna(lights["range_nm"].iat[g_i]) else float(lights["range_nm"].iat[g_i])
            gsig = g_sigs[g_i]

            cand_ids = set(spatial_map.get(g_i, []))
            adm_hits = set(adm_map.get(ga, [])) if ga else set()
            cand_ids.update(adm_hits)
            if not cand_ids:
                continue

            # Score all candidates in this source to determine best & isolation gap
            scored = []
            for r_i in cand_ids:
                r_lat = float(sdf["lat"].iat[r_i])
                r_lon = float(sdf["lon"].iat[r_i])
                dist = haversine_m(g_lat, g_lon, r_lat, r_lon) if (g_lat is not None and g_lon is not None) else 9_999_999.0
                n_seq, s_jacc, s_cnt = name_similarity(g_name, sdf["name"].iat[r_i])
                scored.append((r_i, r_i in adm_hits, dist, n_seq, s_jacc, s_cnt))

            # Sort by (adm_hit desc, strong_name_near desc, distance asc)
            scored.sort(key=lambda x: (not x[1], -(1 if (x[2] <= 500 and x[3] >= 0.72) else 0), x[2], -x[3]))
            best_r_i, is_adm, dist_m, n_seq, s_jacc, s_cnt = scored[0]

            # Compute second-best spatial gap among OTHER candidates in this source
            other_dists = [x[2] for x in scored[1:]]
            second_gap_m = (min(other_dists) - dist_m) if other_dists else 99999.0
            tie_competing = any(abs(x[2] - dist_m) < 50.0 and abs(x[3] - n_seq) < 0.08 for x in scored[1:])

            r_focal = None if pd.isna(sdf["focal_height_m"].iat[best_r_i]) else float(sdf["focal_height_m"].iat[best_r_i])
            r_range = None if pd.isna(sdf["nominal_range_nm"].iat[best_r_i]) else float(sdf["nominal_range_nm"].iat[best_r_i])
            rsig = {
                "rhythm": None if _is_missing(sdf["sig_rhythm"].iat[best_r_i]) else str(sdf["sig_rhythm"].iat[best_r_i]),
                "group": None if _is_missing(sdf["sig_group"].iat[best_r_i]) else str(sdf["sig_group"].iat[best_r_i]),
                "period_s": None if _is_missing(sdf["sig_period_s"].iat[best_r_i]) else float(sdf["sig_period_s"].iat[best_r_i]),
                "colors": "" if _is_missing(sdf["sig_colors"].iat[best_r_i]) else str(sdf["sig_colors"].iat[best_r_i]),
            }

            tier, confirmed, rank_score = classify_match(
                adm_match=is_adm,
                dist_m=dist_m,
                second_gap_m=second_gap_m,
                name_seq=n_seq,
                sig_jacc=s_jacc,
                shared_sig_tok=s_cnt,
                g_sig=gsig,
                r_sig=rsig,
                g_focal=g_focal,
                r_focal=r_focal,
                g_range=g_range,
                r_range=r_range,
                tie_competing_name=tie_competing,
            )
            if tier == "no_match":
                continue

            rhythm_m, per_diff, col_m, char_agr = evaluate_char_agreement(gsig, rsig)
            rec = {
                "light_id": lights["light_id"].iat[g_i],
                "global_source": lights["source"].iat[g_i],
                "ref_source": src,
                "ref_source_id": sdf["source_id"].iat[best_r_i],
                "ref_origin": sdf["origin"].iat[best_r_i],
                "ref_role": role,
                "ref_vintage": sdf["vintage"].iat[best_r_i],
                "ref_country": sdf["country"].iat[best_r_i],
                "ref_name": sdf["name"].iat[best_r_i],
                "ref_station_type": sdf["station_type"].iat[best_r_i],
                "ref_status": sdf["status"].iat[best_r_i],
                "ref_op_status_norm": normalize_operational_status(sdf["status"].iat[best_r_i]),
                "ref_license": sdf["license"].iat[best_r_i],
                "ref_license_tier": lic_tier,
                "match_tier": tier,
                "identity_confirmed": confirmed,
                "rank_score": round(rank_score, 3),
                "distance_m": round(dist_m, 2) if dist_m < 9_000_000 else None,
                "second_gap_m": round(second_gap_m, 2) if second_gap_m < 90000 else None,
                "dlat_deg": round(float(sdf["lat"].iat[best_r_i]) - g_lat, 6) if g_lat is not None else None,
                "dlon_deg": round(float(sdf["lon"].iat[best_r_i]) - g_lon, 6) if g_lon is not None else None,
                "name_similarity": n_seq,
                "sig_token_jaccard": s_jacc,
                "focal_diff_m": round(r_focal - g_focal, 2) if (confirmed and g_focal is not None and r_focal is not None) else None,
                "range_diff_nm": round(r_range - g_range, 2) if (confirmed and g_range is not None and r_range is not None) else None,
                "ref_focal_m": r_focal,
                "ref_range_nm": r_range,
                "ref_characteristic": sdf["light_characteristic"].iat[best_r_i],
                "char_rhythm_match": rhythm_m if confirmed else None,
                "char_period_diff_s": per_diff if confirmed else None,
                "char_colors_match": col_m if confirmed else None,
                "char_agreement": char_agr if confirmed else None,
                "ref_sector_count": int(sdf["sector_count"].iat[best_r_i]),
                "ref_has_structured_sectors": bool(sdf["has_structured_sector_layer"].iat[best_r_i]),
            }
            candidate_rows.append(rec)

            if confirmed and role == "operational_official":
                matched_ref_keys.add((src, str(sdf["source_id"].iat[best_r_i])))

            # Track best per bucket (strictly separating license tiers & roles)
            def _better(new_r: dict, old_r: dict | None) -> bool:
                if old_r is None:
                    return True
                # Confirmed always beats unconfirmed; then higher rank_score; prefer new 2026 catalogs on near-tie
                k_new = (int(new_r["identity_confirmed"]), new_r["rank_score"], 1 if new_r["ref_origin"] == "vintages_new" else 0)
                k_old = (int(old_r["identity_confirmed"]), old_r["rank_score"], 1 if old_r["ref_origin"] == "vintages_new" else 0)
                return k_new > k_old

            if role == "operational_official":
                if _better(rec, best_all_op.get(g_i)):
                    best_all_op[g_i] = rec
                if lic_tier in PERMISSIVE_TIERS and _better(rec, best_perm_op.get(g_i)):
                    best_perm_op[g_i] = rec
            else:
                if _better(rec, best_hist_sec.get(g_i)):
                    best_hist_sec[g_i] = rec

    # Build the 1:1 light_id contrast table (EXACTLY 11,088 rows!)
    diff_rows: list[dict[str, Any]] = []
    for g_i in range(len(lights)):
        row = lights.iloc[g_i]
        lid = str(row["light_id"])
        g_src = str(row["source"])
        cov_iso, cov_cat = covered_jurisdiction(g_src, row["region"])
        g_arcs = g_text_secs[g_i]
        g_has_sec = len(g_arcs) > 0 or bool(
            re.search(r"\bsector|obscured|visible\s+\d", str(row["remarks"] or ""), re.I)
        )

        op = best_all_op.get(g_i)
        perm = best_perm_op.get(g_i)
        hs = best_hist_sec.get(g_i)

        # Vigencia status (honest, never inflated by proximity-only!)
        if g_src == "uscg":
            if str(row["status"]) == "listed":
                vigencia = "uscg_geojson_active_2026_12_13"
            else:
                vigencia = "uscg_geojson_inactive_or_unknown_2026_12_13"
        elif op is not None:
            if op["identity_confirmed"]:
                ns = op["ref_op_status_norm"]
                if ns == "active":
                    vigencia = "confirmed_active_corroborated"
                elif ns == "inactive_or_extinguished":
                    vigencia = "confirmed_extinguished_or_decommissioned"
                elif ns == "unverified_source_status_code":
                    vigencia = "corroborated_nonstandard_status_code"
                else:
                    vigencia = "corroborated_status_unknown"
            elif op["match_tier"] == "proximity_only_unverified":
                vigencia = "proximity_only_unverified"
            elif op["match_tier"] == "ambiguous_multi_candidate":
                vigencia = "ambiguous_multi_candidate"
            elif op["match_tier"] == "admiralty_id_far_mismatch":
                vigencia = "admiralty_id_far_mismatch"
            else:
                vigencia = "unmatched_in_covered_jurisdiction" if cov_cat else "outside_operational_coverage"
        else:
            vigencia = "unmatched_in_covered_jurisdiction" if cov_cat else "outside_operational_coverage"

        # Sector comparison status (only on corroborated operational matches)
        sec_status = "no_corroborated_op_match"
        sec_count_diff = None
        if op is not None and op["identity_confirmed"]:
            nat_sc = op["ref_sector_count"]
            if not op["ref_has_structured_sectors"] and nat_sc == 0:
                sec_status = "nat_source_lacks_sector_layer"
            elif g_has_sec and nat_sc > 0:
                sec_status = "both_have_sectors"
                sec_count_diff = nat_sc - len(g_arcs)
            elif (not g_has_sec) and nat_sc > 0:
                sec_status = "nat_adds_structured_sectors"
                sec_count_diff = nat_sc
            elif g_has_sec and nat_sc == 0:
                sec_status = "global_only_text_sectors"
                sec_count_diff = -len(g_arcs)
            else:
                sec_status = "neither_sectored"
                sec_count_diff = 0

        diff_rows.append({
            "light_id": lid,
            "entity_id": row["entity_id"],
            "global_source": g_src,
            "global_volume": int(row["volume"]),
            "global_admiralty": g_adms[g_i],
            "global_name": row["name"],
            "global_region": row["region"],
            "global_lat": None if pd.isna(row["lat"]) else float(row["lat"]),
            "global_lon": None if pd.isna(row["lon"]) else float(row["lon"]),
            "global_focal_m": None if pd.isna(row["focal_m"]) else float(row["focal_m"]),
            "global_range_nm": None if pd.isna(row["range_nm"]) else float(row["range_nm"]),
            "global_characteristic": row["characteristic"],
            "global_notice": None if pd.isna(row["notice"]) else int(row["notice"]),
            "global_status": row["status"],
            "global_has_text_sectors": g_has_sec,
            "global_text_sector_arcs": len(g_arcs),
            "covered_jurisdiction_iso2": cov_iso,
            "covered_operational_catalog": cov_cat,
            "vigencia_status": vigencia,
            # Permissive-only operational contrast (PD/CC0/CC-BY/OGL/NLOD/LOv2/GeoNutzV ONLY)
            "perm_ref_source": perm["ref_source"] if perm else None,
            "perm_ref_source_id": perm["ref_source_id"] if perm else None,
            "perm_ref_license_tier": perm["ref_license_tier"] if perm else None,
            "perm_match_tier": perm["match_tier"] if perm else "no_match",
            "perm_identity_confirmed": bool(perm["identity_confirmed"]) if perm else False,
            "perm_distance_m": perm["distance_m"] if perm else None,
            "perm_focal_diff_m": perm["focal_diff_m"] if perm else None,
            "perm_range_diff_nm": perm["range_diff_nm"] if perm else None,
            "perm_char_agreement": perm["char_agreement"] if perm else None,
            "perm_ref_sector_count": perm["ref_sector_count"] if perm else None,
            # All-operational contrast (includes es_ihm non-commercial, explicitly tagged)
            "op_ref_source": op["ref_source"] if op else None,
            "op_ref_source_id": op["ref_source_id"] if op else None,
            "op_ref_origin": op["ref_origin"] if op else None,
            "op_ref_vintage": op["ref_vintage"] if op else None,
            "op_ref_license": op["ref_license"] if op else None,
            "op_ref_license_tier": op["ref_license_tier"] if op else None,
            "op_ref_name": op["ref_name"] if op else None,
            "op_ref_station_type": op["ref_station_type"] if op else None,
            "op_ref_status": op["ref_status"] if op else None,
            "op_match_tier": op["match_tier"] if op else "no_match",
            "op_identity_confirmed": bool(op["identity_confirmed"]) if op else False,
            "op_distance_m": op["distance_m"] if op else None,
            "op_pos_drift_bucket": _drift_bucket(op["distance_m"]) if (op and op["identity_confirmed"]) else None,
            "op_dlat_deg": op["dlat_deg"] if (op and op["identity_confirmed"]) else None,
            "op_dlon_deg": op["dlon_deg"] if (op and op["identity_confirmed"]) else None,
            "op_name_similarity": op["name_similarity"] if op else None,
            "op_focal_diff_m": op["focal_diff_m"] if op else None,
            "op_range_diff_nm": op["range_diff_nm"] if op else None,
            "op_ref_characteristic": op["ref_characteristic"] if op else None,
            "op_char_rhythm_match": op["char_rhythm_match"] if op else None,
            "op_char_period_diff_s": op["char_period_diff_s"] if op else None,
            "op_char_colors_match": op["char_colors_match"] if op else None,
            "op_char_agreement": op["char_agreement"] if op else None,
            "op_ref_sector_count": op["ref_sector_count"] if op else None,
            "sector_comparison_status": sec_status,
            "sector_count_diff": sec_count_diff,
            # Historical / secondary / heritage cross-check (strictly segregated)
            "hist_sec_source": hs["ref_source"] if hs else None,
            "hist_sec_source_id": hs["ref_source_id"] if hs else None,
            "hist_sec_license_tier": hs["ref_license_tier"] if hs else None,
            "hist_sec_match_tier": hs["match_tier"] if hs else "no_match",
            "hist_sec_identity_confirmed": bool(hs["identity_confirmed"]) if hs else False,
            "hist_sec_distance_m": hs["distance_m"] if hs else None,
        })

    df_diffs = pd.DataFrame(diff_rows)
    df_cands = pd.DataFrame(candidate_rows)
    df_unseen = build_unseen_references(ref, matched_ref_keys)

    df_diffs.to_parquet(OUT_DIR / "light_diffs_by_id.parquet", index=False, compression="zstd")
    df_cands.to_parquet(OUT_DIR / "light_source_matches.parquet", index=False, compression="zstd")
    df_unseen.to_parquet(OUT_DIR / "unseen_national_references.parquet", index=False, compression="zstd")

    # Compute comprehensive audited metrics
    nga_df = df_diffs[df_diffs["global_source"] == "nga"]
    op_conf = df_diffs[df_diffs["op_identity_confirmed"]]
    perm_conf = df_diffs[df_diffs["perm_identity_confirmed"]]

    def _quantiles(series: pd.Series) -> dict[str, float | None]:
        s = series.dropna()
        if len(s) == 0:
            return {"n": 0, "p50": None, "p90": None, "p95": None, "max": None}
        return {
            "n": int(len(s)),
            "mean": round(float(s.mean()), 2),
            "p50": round(float(s.median()), 2),
            "p90": round(float(s.quantile(0.90)), 2),
            "p95": round(float(s.quantile(0.95)), 2),
            "max": round(float(s.max()), 2),
        }

    # Per-source corroborated operational diff summary
    by_op_source: dict[str, Any] = {}
    for src, grp in op_conf.groupby("op_ref_source"):
        fd = grp["op_focal_diff_m"].dropna()
        rd = grp["op_range_diff_nm"].dropna()
        by_op_source[str(src)] = {
            "license_tier": str(grp["op_ref_license_tier"].iloc[0]),
            "origin": str(grp["op_ref_origin"].iloc[0]),
            "corroborated_lights": int(len(grp)),
            "by_tier": grp["op_match_tier"].value_counts().to_dict(),
            "vigencia": grp["vigencia_status"].value_counts().to_dict(),
            "pos_distance_m": _quantiles(grp["op_distance_m"]),
            "pos_gt_50m": int((grp["op_distance_m"] > 50).sum()),
            "pos_gt_200m": int((grp["op_distance_m"] > 200).sum()),
            "focal_abs_diff_m": _quantiles(fd.abs()),
            "focal_gt_2m": int((fd.abs() > 2.0).sum()),
            "range_abs_diff_nm": _quantiles(rd.abs()),
            "range_gt_2nm": int((rd.abs() > 2.0).sum()),
            "char_agreement": grp["op_char_agreement"].value_counts(dropna=False).to_dict(),
            "sector_status": grp["sector_comparison_status"].value_counts().to_dict(),
        }

    # Unseen summary by source & license_tier
    unseen_by_source: dict[str, Any] = {}
    for src, grp in df_unseen.groupby("source"):
        unseen_by_source[str(src)] = {
            "license_tier": str(grp["license_tier"].iloc[0]),
            "origin": str(grp["origin"].iloc[0]),
            "total_unseen_in_lights_parquet": int(len(grp)),
            "major_lighthouse_candidates": int(grp["is_major_lighthouse_candidate"].sum()),
            "raw_marlin_relation": grp["raw_marlin_relation"].value_counts().to_dict(),
            "major_absent_from_raw_marlin_2022": int(
                (grp["is_major_lighthouse_candidate"] & (grp["raw_marlin_relation"] == "absent_from_raw_marlin_2022")).sum()
            ),
            "with_directional_sectors": int((grp["sector_count"] > 0).sum()),
        }

    # Covered NGA jurisdictions match rate breakdown
    nga_covered = nga_df[nga_df["covered_operational_catalog"].notna()]
    cov_breakdown = {}
    for cat, grp in nga_covered.groupby("covered_operational_catalog"):
        cov_breakdown[str(cat)] = {
            "nga_lights_in_jurisdiction": int(len(grp)),
            "vigencia_counts": grp["vigencia_status"].value_counts().to_dict(),
            "corroborated_rate_pct": round(100.0 * float(grp["op_identity_confirmed"].mean()), 2),
        }

    metrics = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "global_lights_total": int(len(df_diffs)),
        "global_lights_by_source": df_diffs["global_source"].value_counts().to_dict(),
        "reference_universe_total": int(len(ref)),
        "reference_universe_by_origin": ref["origin"].value_counts().to_dict(),
        "reference_universe_by_license_tier": ref["license_tier"].value_counts().to_dict(),
        "vigencia_overall": df_diffs["vigencia_status"].value_counts().to_dict(),
        "nga_only_vigencia": nga_df["vigencia_status"].value_counts().to_dict(),
        "nga_covered_jurisdictions_total": int(len(nga_covered)),
        "nga_covered_by_catalog": cov_breakdown,
        "op_match_tiers_all": df_diffs["op_match_tier"].value_counts().to_dict(),
        "perm_match_tiers_only": df_diffs["perm_match_tier"].value_counts().to_dict(),
        "corroborated_operational_all_n": int(len(op_conf)),
        "corroborated_operational_permissive_only_n": int(len(perm_conf)),
        "quarantined_proximity_only_n": int((df_diffs["op_match_tier"] == "proximity_only_unverified").sum()),
        "quarantined_ambiguous_n": int((df_diffs["op_match_tier"] == "ambiguous_multi_candidate").sum()),
        "admiralty_far_mismatch_n": int((df_diffs["op_match_tier"] == "admiralty_id_far_mismatch").sum()),
        "hist_or_sec_corroborated_n": int(df_diffs["hist_sec_identity_confirmed"].sum()),
        "diffs_corroborated_operational": {
            "pos_distance_m": _quantiles(op_conf["op_distance_m"]),
            "pos_drift_buckets": op_conf["op_pos_drift_bucket"].value_counts().to_dict(),
            "focal_abs_diff_m": _quantiles(op_conf["op_focal_diff_m"].abs()),
            "focal_gt_2m": int((op_conf["op_focal_diff_m"].abs() > 2.0).sum()),
            "range_abs_diff_nm": _quantiles(op_conf["op_range_diff_nm"].abs()),
            "range_gt_2nm": int((op_conf["op_range_diff_nm"].abs() > 2.0).sum()),
            "char_agreement": op_conf["op_char_agreement"].value_counts(dropna=False).to_dict(),
            "sector_comparison_status": op_conf["sector_comparison_status"].value_counts().to_dict(),
        },
        "diffs_corroborated_permissive_only": {
            "n": int(len(perm_conf)),
            "pos_distance_m": _quantiles(perm_conf["perm_distance_m"]),
            "focal_abs_diff_m": _quantiles(perm_conf["perm_focal_diff_m"].abs()),
            "range_abs_diff_nm": _quantiles(perm_conf["perm_range_diff_nm"].abs()),
            "char_agreement": perm_conf["perm_char_agreement"].value_counts(dropna=False).to_dict(),
        },
        "by_operational_source": by_op_source,
        "unseen_national_references_total": int(len(df_unseen)),
        "unseen_major_lighthouse_candidates_total": int(df_unseen["is_major_lighthouse_candidate"].sum()),
        "unseen_major_absent_from_raw_marlin_2022": int(
            (df_unseen["is_major_lighthouse_candidate"] & (df_unseen["raw_marlin_relation"] == "absent_from_raw_marlin_2022")).sum()
        ),
        "unseen_by_license_tier": df_unseen["license_tier"].value_counts().to_dict(),
        "unseen_by_source": unseen_by_source,
    }
    write_json(OUT_DIR / "vintages_metrics.json", metrics)
    print("\n=== VINTAGES CONTRAST SUMMARY ===")
    print(json.dumps({
        "global_lights_total": metrics["global_lights_total"],
        "vigencia_overall": metrics["vigencia_overall"],
        "corroborated_operational_all_n": metrics["corroborated_operational_all_n"],
        "corroborated_operational_permissive_only_n": metrics["corroborated_operational_permissive_only_n"],
        "quarantined_proximity_only_n": metrics["quarantined_proximity_only_n"],
        "quarantined_ambiguous_n": metrics["quarantined_ambiguous_n"],
        "admiralty_far_mismatch_n": metrics["admiralty_far_mismatch_n"],
        "diffs_corroborated_operational": metrics["diffs_corroborated_operational"],
        "unseen_national_references_total": metrics["unseen_national_references_total"],
        "unseen_major_lighthouse_candidates_total": metrics["unseen_major_lighthouse_candidates_total"],
        "unseen_major_absent_from_raw_marlin_2022": metrics["unseen_major_absent_from_raw_marlin_2022"],
    }, indent=2))


if __name__ == "__main__":
    main()
