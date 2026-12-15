"""Harmonize downloaded open maritime casualty/shipwreck registries into a unified schema.

Preserves complete lineage, license/copyleft/restriction status, strict UKHO
provenance isolation, event-vs-discovery date separation, cause, time-of-day/night,
visibility/weather mentions, position coordinates, and position uncertainty.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import math
import re
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import Transformer

from pipeline.maritime.sources import PROCESSED_DIR, RAW_DIR, SOURCES

SCHEMA_COLS: list[str] = [
    # Lineage & provenance
    "record_uid",
    "source_id",
    "source_name",
    "source_record_id",
    "source_subprovider",
    "source_url",
    "raw_file",
    "raw_sha256",
    "ingested_at",
    # License & isolation flags
    "license",
    "license_class",
    "open_redistribution_ok",
    "is_restricted_source",
    "is_ukho_derived",
    "ukho_evidence",
    "ukho_ref_id",
    "has_third_party_aggregator_ref",
    "third_party_aggregator_ref",
    # Record nature
    "record_category",  # "wreck_physical" | "casualty_documentary" | "obstruction_or_other" | "wreck_or_casualty"
    "vessel_name",
    "vessel_name_norm",
    "vessel_type",
    "tonnage",
    "flag_or_nationality",
    "voyage_from",
    "voyage_to",
    "lives_lost",
    # Event vs discovery dates
    "loss_date_raw",
    "loss_year",
    "loss_month",
    "loss_day",
    "loss_date_precision",  # "day" | "month" | "year" | "decade" | "century" | "period" | "unknown"
    "loss_century_hint",
    "date_type",  # "event_loss" | "event_century_only" | "discovery_or_survey_only" | "unknown"
    "discovery_date_raw",
    "discovery_year",
    "build_year",
    "is_1800_1913",
    "is_strict_19c_1801_1900",
    # Cause, time of day, visibility / weather
    "cause_raw",
    "cause_harmonized",
    "time_of_day_raw",
    "is_night_mentioned",
    "is_day_mentioned",
    "visibility_weather_raw",
    "has_fog_mention",
    "has_storm_gale_mention",
    # Position & uncertainty
    "lat",
    "lon",
    "has_valid_coords",
    "coord_crs_raw",
    "coord_source_raw",
    "position_precision_raw",
    "position_uncertainty_class",  # "exact_surveyed_lt100m" | "moderate_100m_1km" | "approximate_gt1km" | "named_place_centroid" | "unlocated" | "unknown"
    "position_uncertainty_m_est",
    "location_desc",
    "country_iso2",
    "sea_or_region",
    # Evidence / citations (kept compact)
    "record_sources_raw",
    "description_snippet",
]

# ---------- Helpers ----------

RE_UKHO = re.compile(
    r"\bUKHO\b|U\.?K\.?\s*Hydrographic|United\s+Kingdom\s+Hydrographic|Admiralty\s+Wreck|HO\s+Wreck\s+(?:No|Num|Number|List)",
    re.I,
)
RE_THIRD_PARTY = re.compile(r"\b(wrecksite\.eu|uboat\.net|wikipedia|wikidata|openstreetmap)\b", re.I)
RE_NON_ALNUM = re.compile(r"[^a-z0-9]+")
RE_VESSEL_PREFIX = re.compile(r"^(?:ss|s\.s\.|hms|h\.m\.s\.|hm|mv|m\.v\.|sv|s\.v\.|ps|rms|uss|hmcs|barque|brig|schooner|ship|steamer|sloop|ketch|smack|brigantine|trawler|tug|bark)\s+", re.I)

MONTH_MAP = {
    "jan": 1, "january": 1, "janv": 1, "janvier": 1,
    "feb": 2, "february": 2, "fev": 2, "fév": 2, "fevrier": 2, "février": 2,
    "mar": 3, "march": 3, "mars": 3,
    "apr": 4, "april": 4, "avr": 4, "avril": 4,
    "may": 5, "mai": 5,
    "jun": 6, "june": 6, "juin": 6,
    "jul": 7, "july": 7, "juil": 7, "juillet": 7,
    "aug": 8, "august": 8, "aout": 8, "août": 8,
    "sep": 9, "sept": 9, "september": 9, "septembre": 9,
    "oct": 10, "october": 10, "octobre": 10,
    "nov": 11, "november": 11, "novembre": 11,
    "dec": 12, "december": 12, "decembre": 12, "déc": 12, "décembre": 12,
}


def clean_str(val: Any, max_len: int | None = None) -> str | None:
    if val is None:
        return None
    if isinstance(val, float) and math.isnan(val):
        return None
    s = str(val).strip()
    if not s or s.lower() in ("nan", "none", "null", "n/a", "na", "unknown", "inconnues", "inconnu"):
        return None
    s = re.sub(r"\s+", " ", s)
    if max_len and len(s) > max_len:
        s = s[: max_len - 1].rstrip() + "…"
    return s


def raw_str(val: Any, max_len: int | None = None) -> str | None:
    """Keep 'Unknown' / 'Inconnues' when raw text matters, only drop blank/NaN."""
    if val is None:
        return None
    if isinstance(val, float) and math.isnan(val):
        return None
    s = re.sub(r"\s+", " ", str(val).strip())
    if not s or s.lower() in ("nan", "none", "null"):
        return None
    if max_len and len(s) > max_len:
        s = s[: max_len - 1].rstrip() + "…"
    return s


GENERIC_VESSEL_NAMES = {
    "unknown",
    "unidentified",
    "unidentified wreck",
    "unidentified vessel",
    "unknown wreck",
    "unknown vessel",
    "name unknown",
    "name not known",
    "no name",
    "not known",
    "not recorded",
    "not stated",
    "unnamed",
    "unnamed wreck",
    "unnamed vessel",
    "wreck",
    "obstruction",
    "foul",
    "foul ground",
    "foul area",
    "snag",
    "rock",
    "submerged",
    "submerged wreck",
    "submerged obstruction",
    "vessel",
    "ship",
    "boat",
    "craft",
    "n a",
    "na",
    "none",
    "nil",
    "missing",
    "schooner",
    "brig",
    "sloop",
    "steamer",
    "barque",
    "smack",
    "ketch",
    "barge",
    "tug",
    "trawler",
    "fishing vessel",
    "fishing boat",
}


def norm_vessel_name(name: str | None) -> str | None:
    if not name:
        return None
    s = name.strip()
    # Strip trailing year suffix like "Stronza - 1875" or "(1888)" or ": location"
    s = re.sub(r"\s*[-–]\s*(?:1[5-9]\d{2}|20[0-2]\d)\s*$", "", s)
    s = re.sub(r"\s*\((?:1[5-9]\d{2}|20[0-2]\d|[^)]*UKHO[^)]*)\)\s*", " ", s, flags=re.I)
    s = re.sub(r"\s*\[[^\]]*\]\s*", " ", s)
    s = s.lower()
    s = RE_VESSEL_PREFIX.sub("", s)
    s = RE_NON_ALNUM.sub(" ", s).strip()
    if not s or len(s) <= 2 or s in GENERIC_VESSEL_NAMES:
        return None
    if s.startswith(("unidentified ", "unknown ", "unnamed ", "name unknown")):
        return None
    return s


def to_float(val: Any) -> float | None:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        if math.isnan(float(val)) or math.isinf(float(val)):
            return None
        return float(val)
    s = str(val).strip().replace(",", "")
    if not s or s.lower() in ("nan", "none", "null", "n/a"):
        return None
    try:
        v = float(s)
        return None if (math.isnan(v) or math.isinf(v)) else v
    except ValueError:
        return None


def to_int(val: Any) -> int | None:
    v = to_float(val)
    if v is None:
        return None
    return int(round(v))


def valid_lat_lon(lat: float | None, lon: float | None) -> tuple[float | None, float | None, bool]:
    if lat is None or lon is None:
        return None, None, False
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None, None, False
    # Reject null-island (0, 0) placeholders
    if abs(lat) < 1e-6 and abs(lon) < 1e-6:
        return None, None, False
    return round(lat, 6), round(lon, 6), True


def parse_date_string(text: str | None) -> tuple[int | None, int | None, int | None, str, int | None]:
    """Return (year, month, day, precision, century_hint) from diverse date strings."""
    if not text:
        return None, None, None, "unknown", None
    s = str(text).strip()
    if not s or s.lower() in ("nan", "none", "null", "n/a", "unknown", "0"):
        return None, None, None, "unknown", None

    # ISO YYYY-MM-DD or YYYY/MM/DD
    m = re.match(r"^(1[0-9]{3}|20[0-2][0-9])[-/\.](\d{1,2})[-/\.](\d{1,2})(?:\b|T|\s)", s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return y, mo, d, "day", (y - 1) // 100 + 1

    # DD/MM/YYYY or DD.MM.YYYY or DD-MM-YYYY (European / UK / Irish convention)
    m = re.match(r"^(\d{1,2})[/\.\-](\d{1,2})[/\.\-](1[0-9]{3}|20[0-2][0-9])\b", s)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= b <= 12 and 1 <= a <= 31:
            return y, b, a, "day", (y - 1) // 100 + 1
        if 1 <= a <= 12 and 1 <= b <= 31:
            return y, a, b, "day", (y - 1) // 100 + 1

    # YYYY/MM or YYYY-MM
    m = re.match(r"^(1[0-9]{3}|20[0-2][0-9])[-/](\d{1,2})$", s)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
        if 1 <= mo <= 12:
            return y, mo, None, "month", (y - 1) // 100 + 1

    # DD Mon YYYY (e.g. 28 Dec 1894, 13 nov. 1887)
    m = re.search(
        r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-zéûôà]+)\.?,?\s+(1[0-9]{3}|20[0-2][0-9])\b",
        s,
    )
    if m and m.group(2).lower() in MONTH_MAP:
        d, mo, y = int(m.group(1)), MONTH_MAP[m.group(2).lower()], int(m.group(3))
        if 1 <= d <= 31:
            return y, mo, d, "day", (y - 1) // 100 + 1

    # Mon DD, YYYY (e.g. Oct 12, 1885)
    m = re.search(
        r"\b([A-Za-zéûôà]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(1[0-9]{3}|20[0-2][0-9])\b",
        s,
    )
    if m and m.group(1).lower() in MONTH_MAP:
        mo, d, y = MONTH_MAP[m.group(1).lower()], int(m.group(2)), int(m.group(3))
        if 1 <= d <= 31:
            return y, mo, d, "day", (y - 1) // 100 + 1

    # Mon YYYY
    m = re.search(r"\b([A-Za-zéûôà]+)\.?\s+(1[0-9]{3}|20[0-2][0-9])\b", s)
    if m and m.group(1).lower() in MONTH_MAP:
        mo, y = MONTH_MAP[m.group(1).lower()], int(m.group(2))
        return y, mo, None, "month", (y - 1) // 100 + 1

    # Decade e.g. 1880s
    m = re.search(r"\b(1[5-9]\d0)s\b", s)
    if m:
        y = int(m.group(1))
        return None, None, None, "decade", (y - 1) // 100 + 1

    # Pure 4-digit year (1400-2026)
    m = re.search(r"(?<!\d)(1[4-9]\d{2}|20[0-2]\d)(?!\d)", s)
    if m:
        y = int(m.group(1))
        if 1400 <= y <= 2026:
            return y, None, None, "year", (y - 1) // 100 + 1

    # Century string e.g. "19th Century"
    m = re.search(r"\b(1[5-9]|20)(?:th|st|nd|rd)\s*cent", s, re.I)
    if m:
        c = int(m.group(1))
        return None, None, None, "century", c

    if re.search(r"post[\s\-]*medieval|modern|medieval", s, re.I):
        return None, None, None, "period", None

    return None, None, None, "unknown", None


def harmonize_cause(cause_text: str | None, extra_text: str | None = None) -> str:
    """Deterministic cause taxonomy from raw cause + brief context text."""
    blob = " ".join(x for x in (cause_text, extra_text) if x).lower()
    if not blob:
        return "unknown"
    # Prefix-safe matching (leading \b only on stems, no trailing \b that breaks -ed/-ing inflections)
    if re.search(r"\b(torpedo\w*|submarine\w*|u-?boat\w*|mined\b|mine\b|enemy\b|war\b|bomb\w*|shell\w*|sunk by|sank by|sous-marin|torpill\w*|guerre\b)", blob):
        return "war_or_enemy_action"
    if re.search(r"\b(collid\w*|collision\w*|run down\b|rammed\b|struck by\b|abordage\w*|éperonn\w*|eperonn\w*)", blob):
        return "collision"
    if re.search(r"\b(fire\b|fires\b|burnt\b|burned\b|burning\b|explos\w*|exploded\b|incendie\w*|brûl\w*)", blob):
        return "fire_or_explosion"
    if re.search(r"\b(strand\w*|ashore\b|aground\b|ground(?:ed|ing)\b|reef\w*|rocks?\b|shoal\w*|bar\b|wrecked on|went ashore|ran ashore|struck rock|struck reef|beach\w*|échou\w*|echou\w*|rocher\w*|récif\w*)", blob):
        return "stranding_or_grounding"
    if re.search(r"\b(ice\b|iceberg\w*|floe\w*|glace\w*)", blob):
        return "ice"
    if re.search(r"\b(capsiz\w*|overturn\w*|chavir\w*)", blob):
        return "capsized"
    if re.search(r"\b(founder\w*|sprung a leak|sprang a leak|leak\w*|swamp\w*|waterlog\w*|sank\b|sunk\b|coulé\w*|coule\b|voie d'eau)", blob):
        return "foundered_or_sank"
    if re.search(r"\b(gale\w*|storm\w*|hurricane\w*|cyclone\w*|tempest\w*|stress of weather|heavy sea\w*|squall\w*|tempête\w*|tempete\w*|ouragan\w*)", blob):
        return "storm_or_weather"
    if re.search(r"\b(scuttl\w*|abandon\w*|hulk\w*|broken up\b|dismantl\w*|sunk as\b|target\b|deliberat\w*|sabord\w*)", blob):
        return "scuttled_or_abandoned"
    if re.search(r"\b(missing\b|unheard\b|disappear\w*|overdue\b)", blob):
        return "missing"
    if re.search(r"\b(wreck\w*|lost\b|total loss\b|naufrag\w*)", blob):
        return "wrecked_unspecified"
    return "other_or_unspecified"


RE_TIME_CLOCK = re.compile(r"\b(\d{1,2}[:.]\d{2}\s*(?:a\.?m\.?|p\.?m\.?|hrs|h)?|\d{1,2}\s*(?:a\.?m\.?|p\.?m\.?)|midnight|noon|dawn|dusk|daybreak|daylight|nightfall|at night|during the night|in the night|darkness|la nuit|de nuit)\b", re.I)
RE_NIGHT = re.compile(r"\b(at night|during the night|in the night|midnight|darkness|dark night|nightfall|overnight|nuit|([89]|10|11)\s*p\.?m\.?|([1-5])\s*a\.?m\.?)\b", re.I)
RE_DAY = re.compile(r"\b(daylight|broad daylight|noon|midday|morning|afternoon|en plein jour|(1[01])\s*a\.?m\.?|([1-5])\s*p\.?m\.?)\b", re.I)
RE_FOG = re.compile(r"\b(fog|foggy|dense fog|thick fog|mist|haze|thick weather|poor visibility|brouillard|brume)\b", re.I)
RE_STORM = re.compile(r"\b(gale|storm|hurricane|cyclone|tempest|squall|blizzard|heavy sea|rough sea|stress of weather|tempête|tempete|ouragan)\b", re.I)


def extract_env_signals(text: str | None) -> tuple[str | None, bool, bool, str | None, bool, bool]:
    if not text:
        return None, False, False, None, False, False
    t_matches = [m.group(0) for m in RE_TIME_CLOCK.finditer(text)]
    time_raw = "; ".join(dict.fromkeys(m.strip() for m in t_matches))[:120] if t_matches else None
    is_night = bool(RE_NIGHT.search(text))
    is_day = bool(RE_DAY.search(text))
    has_fog = bool(RE_FOG.search(text))
    has_storm = bool(RE_STORM.search(text))
    wx_hits = []
    for rx in (RE_FOG, RE_STORM):
        for m in rx.finditer(text):
            wx_hits.append(m.group(0).strip().lower())
    wx_raw = "; ".join(dict.fromkeys(wx_hits))[:120] if wx_hits else None
    return time_raw, is_night, is_day, wx_raw, has_fog, has_storm


def detect_ukho(texts: list[Any], ukho_no: Any = None) -> tuple[bool, str | None, str | None]:
    ref_id = clean_str(ukho_no)
    if ref_id and ref_id != "0":
        return True, f"UKHO_no={ref_id}", ref_id
    hits = []
    for t in texts:
        s = raw_str(t)
        if not s:
            continue
        m = RE_UKHO.search(s)
        if m:
            hits.append(m.group(0))
            if not ref_id:
                m2 = re.search(r"UKHO\s*(?:No\.?|#|:)?\s*(\d{3,6})", s, re.I)
                if m2:
                    ref_id = m2.group(1)
    if hits:
        return True, "; ".join(dict.fromkeys(hits))[:120], ref_id
    return False, None, None


def detect_third_party(texts: list[Any]) -> tuple[bool, str | None]:
    hits = []
    for t in texts:
        s = raw_str(t)
        if not s:
            continue
        for m in RE_THIRD_PARTY.finditer(s):
            hits.append(m.group(1).lower())
    if hits:
        return True, "; ".join(dict.fromkeys(hits))[:120]
    return False, None


def classify_uncertainty(prec_raw: str | None, has_coords: bool, default_class: str = "unknown", default_m: float | None = None) -> tuple[str, float | None]:
    if not has_coords:
        return "unlocated", None
    if not prec_raw:
        return default_class, default_m
    p = prec_raw.lower()
    if any(k in p for k in ("nearest 1m", "nearest 10m", "high", "multibeam", "exact", "surveyed", "verified=yes", "accurate")):
        return "exact_surveyed_lt100m", 50.0
    if any(k in p for k in ("nearest 100m", "med", "reasonable", "converted from a latitude")):
        return "moderate_100m_1km", 250.0
    if any(k in p for k in ("nearest 1km", "low", "approx", "general location", "verified=no", "unverified")):
        return "approximate_gt1km", 1500.0
    if any(k in p for k in ("centre of a maritime named", "named location", "place of loss", "parish", "county")):
        return "named_place_centroid", 3000.0
    # Numeric meters (e.g. SHOM precis_loc or EMODnet loc_prec)
    m = re.match(r"^(\d+(?:\.\d+)?)\s*m?$", p)
    if m:
        val = float(m.group(1))
        if val <= 0:
            return default_class, default_m
        if val <= 100:
            return "exact_surveyed_lt100m", val
        if val <= 1000:
            return "moderate_100m_1km", val
        return "approximate_gt1km", val
    return default_class, default_m


def make_row(base_meta: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
    row = {col: None for col in SCHEMA_COLS}
    row.update(
        {
            "source_id": base_meta["source_id"],
            "source_name": base_meta["source_name"],
            "raw_file": base_meta["raw_file"],
            "raw_sha256": base_meta.get("sha256"),
            "ingested_at": base_meta.get("downloaded_at"),
            "license": base_meta["license"],
            "license_class": base_meta["license_class"],
            "open_redistribution_ok": bool(base_meta["open_redistribution_ok"]),
            "is_restricted_source": bool(base_meta["is_restricted_source"]),
            "is_ukho_derived": False,
            "has_third_party_aggregator_ref": False,
            "is_1800_1913": False,
            "is_strict_19c_1801_1900": False,
            "is_night_mentioned": False,
            "is_day_mentioned": False,
            "has_fog_mention": False,
            "has_storm_gale_mention": False,
            "has_valid_coords": False,
        }
    )
    row.update(kwargs)
    ly = row.get("loss_year")
    if ly is not None:
        row["is_1800_1913"] = 1800 <= int(ly) <= 1913
        row["is_strict_19c_1801_1900"] = 1801 <= int(ly) <= 1900
    else:
        row["is_1800_1913"] = False
        row["is_strict_19c_1801_1900"] = False
    if row["vessel_name"] and not row["vessel_name_norm"]:
        row["vessel_name_norm"] = norm_vessel_name(row["vessel_name"])
    row["record_uid"] = f"{row['source_id']}:{row['source_record_id']}"
    return row


# ---------- Source-specific parsers ----------

def parse_ie_nms_wiid(meta: dict[str, Any]) -> list[dict[str, Any]]:
    path = RAW_DIR / "ie_nms_wiid.csv"
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig", errors="replace") as f:
        for idx, r in enumerate(csv.DictReader(f), start=1):
            rec_id = raw_str(r.get("Wreck No")) or str(idx)
            vname = raw_str(r.get("Wreck Name"))
            desc = raw_str(r.get("Description"), 350)
            date_raw = raw_str(r.get("Date of Loss"))
            yr_only = to_int(r.get("Date_of_Loss_Year_Only"))
            ly, lm, ld, prec, cent = parse_date_string(date_raw)
            if ly is None and yr_only and 1400 <= yr_only <= 2026:
                ly, prec, cent = yr_only, "year", (yr_only - 1) // 100 + 1
            date_type = "event_loss" if ly is not None else ("event_century_only" if cent else "unknown")

            lat, lon, ok_coord = valid_lat_lon(to_float(r.get("DD_Lat")), to_float(r.get("DD_Long")))
            coord_src = raw_str(r.get("Source of Co-ordinate"))
            rec_src = raw_str(r.get("Record Source"), 250)
            is_ukho, ukho_ev, ukho_id = detect_ukho([coord_src, rec_src, desc])
            tp_flag, tp_ref = detect_third_party([coord_src, rec_src])

            u_cls, u_m = classify_uncertainty(
                coord_src, ok_coord, default_class="moderate_100m_1km" if ok_coord else "unlocated", default_m=500.0 if ok_coord else None
            )
            # Detect coarse whole-degree / open-ocean Lloyd's List coordinates (e.g., 54.0 N, -16.0 W)
            if ok_coord and lat is not None and lon is not None:
                is_whole_deg = (abs(lat - round(lat)) < 1e-4 and abs(lon - round(lon)) < 1e-4) or (
                    abs(lat * 2 - round(lat * 2)) < 1e-4 and abs(lon * 2 - round(lon * 2)) < 1e-4 and "lloyd" in (coord_src or "").lower()
                )
                if is_whole_deg:
                    u_cls, u_m = "approximate_gt1km", 55000.0
                    coord_src = f"{coord_src} [coarse degree grid]" if coord_src else "coarse degree grid"
            t_raw, is_n, is_d, wx_raw, has_fog, has_storm = extract_env_signals(desc)
            cause_h = harmonize_cause(None, desc)

            rows.append(
                make_row(
                    meta,
                    source_record_id=rec_id,
                    source_subprovider="NMS Ireland WIID",
                    source_url=meta["url"],
                    is_ukho_derived=is_ukho,
                    ukho_evidence=ukho_ev,
                    ukho_ref_id=ukho_id,
                    has_third_party_aggregator_ref=tp_flag,
                    third_party_aggregator_ref=tp_ref,
                    record_category="wreck_physical" if ok_coord else "casualty_documentary",
                    vessel_name=vname,
                    vessel_type=raw_str(r.get("Classification")),
                    loss_date_raw=date_raw or (str(yr_only) if yr_only else None),
                    loss_year=ly,
                    loss_month=lm,
                    loss_day=ld,
                    loss_date_precision=prec,
                    loss_century_hint=cent,
                    date_type=date_type,
                    cause_harmonized=cause_h,
                    time_of_day_raw=t_raw,
                    is_night_mentioned=is_n,
                    is_day_mentioned=is_d,
                    visibility_weather_raw=wx_raw,
                    has_fog_mention=has_fog,
                    has_storm_gale_mention=has_storm,
                    lat=lat,
                    lon=lon,
                    has_valid_coords=ok_coord,
                    coord_crs_raw="EPSG:4326",
                    coord_source_raw=coord_src,
                    position_precision_raw=coord_src,
                    position_uncertainty_class=u_cls,
                    position_uncertainty_m_est=u_m,
                    location_desc=raw_str(r.get("Place of Loss"), 200),
                    country_iso2="IE",
                    sea_or_region="Irish Waters",
                    record_sources_raw=rec_src,
                    description_snippet=desc,
                )
            )
    return rows


def parse_ie_infomar(meta: dict[str, Any]) -> list[dict[str, Any]]:
    gdf = gpd.read_file(f"zip://{RAW_DIR / 'ie_infomar_shipwrecks.zip'}")
    rows: list[dict[str, Any]] = []
    for idx, r in gdf.iterrows():
        rec_id = raw_str(r.get("shipwk_id")) or str(idx)
        d_raw = raw_str(r.get("date_loss"))
        ly, lm, ld, prec, cent = parse_date_string(d_raw)
        lat_v = to_float(r.get("latitude"))
        lon_v = to_float(r.get("longitude"))
        if (lat_v is None or lon_v is None) and r.geometry is not None and not r.geometry.is_empty:
            lon_v, lat_v = r.geometry.x, r.geometry.y
        lat, lon, ok_coord = valid_lat_lon(lat_v, lon_v)
        comm = raw_str(r.get("comments"), 350)
        is_ukho, ukho_ev, ukho_id = detect_ukho([comm, r.get("gsi_ref"), r.get("nms_ref")])
        t_raw, is_n, is_d, wx_raw, has_fog, has_storm = extract_env_signals(comm)
        rows.append(
            make_row(
                meta,
                source_record_id=rec_id,
                source_subprovider="GSI / Marine Institute INFOMAR",
                source_url=raw_str(r.get("url_pdf")) or meta["url"],
                is_ukho_derived=is_ukho,
                ukho_evidence=ukho_ev,
                ukho_ref_id=ukho_id,
                record_category="wreck_physical",
                vessel_name=raw_str(r.get("vesselname")),
                vessel_type=raw_str(r.get("vesseltype")),
                loss_date_raw=d_raw,
                loss_year=ly,
                loss_month=lm,
                loss_day=ld,
                loss_date_precision=prec,
                loss_century_hint=cent,
                date_type="event_loss" if ly else "unknown",
                cause_harmonized=harmonize_cause(None, comm),
                time_of_day_raw=t_raw,
                is_night_mentioned=is_n,
                is_day_mentioned=is_d,
                visibility_weather_raw=wx_raw,
                has_fog_mention=has_fog,
                has_storm_gale_mention=has_storm,
                lat=lat,
                lon=lon,
                has_valid_coords=ok_coord,
                coord_crs_raw="EPSG:4326",
                coord_source_raw=f"INFOMAR multibeam survey {raw_str(r.get('survey_id')) or ''}".strip(),
                position_precision_raw="Multibeam seabed survey",
                position_uncertainty_class="exact_surveyed_lt100m" if ok_coord else "unlocated",
                position_uncertainty_m_est=25.0 if ok_coord else None,
                country_iso2="IE",
                sea_or_region="Irish Waters",
                record_sources_raw=raw_str(r.get("nms_ref")),
                description_snippet=comm,
            )
        )
    return rows


def parse_ni_marine_losses(meta: dict[str, Any]) -> list[dict[str, Any]]:
    data = json.loads((RAW_DIR / "ni_dfc_marine_losses.json").read_text("utf-8"))
    rows: list[dict[str, Any]] = []
    for f in data.get("features", []):
        a = f.get("attributes") or {}
        g = f.get("geometry") or {}
        rec_id = raw_str(a.get("Number")) or str(a.get("OBJECTID"))
        d_raw = raw_str(a.get("Date_of_Lo"))
        ly, lm, ld, prec, cent = parse_date_string(d_raw)
        lat, lon, ok_coord = valid_lat_lon(to_float(g.get("y")), to_float(g.get("x")))
        how = raw_str(a.get("How_Lost"))
        place = raw_str(a.get("Place_of_L"), 200)
        area = raw_str(a.get("Area"))
        is_ukho, ukho_ev, ukho_id = detect_ukho([how, place, a.get("Name")])
        t_raw, is_n, is_d, wx_raw, has_fog, has_storm = extract_env_signals(how)
        acc = raw_str(a.get("Accurate_P")) or "Named maritime loss location (Irish Grid approx)"
        u_cls, u_m = classify_uncertainty(acc, ok_coord, default_class="named_place_centroid", default_m=3000.0)
        rows.append(
            make_row(
                meta,
                source_record_id=rec_id,
                source_subprovider="DfC HED Northern Ireland (Marine Losses)",
                source_url=meta["url"],
                is_ukho_derived=is_ukho,
                ukho_evidence=ukho_ev,
                ukho_ref_id=ukho_id,
                record_category="casualty_documentary",
                vessel_name=raw_str(a.get("Name")),
                vessel_type=raw_str(a.get("Type_of_Ve")),
                voyage_from=raw_str(a.get("Port_of_or")),
                loss_date_raw=d_raw,
                loss_year=ly,
                loss_month=lm,
                loss_day=ld,
                loss_date_precision=prec,
                loss_century_hint=cent,
                date_type="event_loss" if ly else ("event_century_only" if cent else "unknown"),
                cause_raw=how,
                cause_harmonized=harmonize_cause(how),
                time_of_day_raw=t_raw,
                is_night_mentioned=is_n,
                is_day_mentioned=is_d,
                visibility_weather_raw=wx_raw,
                has_fog_mention=has_fog,
                has_storm_gale_mention=has_storm,
                lat=lat,
                lon=lon,
                has_valid_coords=ok_coord,
                coord_crs_raw="EPSG:29902 -> EPSG:4326",
                coord_source_raw="DfC HED Irish Grid",
                position_precision_raw=acc,
                position_uncertainty_class=u_cls,
                position_uncertainty_m_est=u_m,
                location_desc=place or area,
                country_iso2="GB",
                sea_or_region=area or "Northern Ireland Waters",
                description_snippet=raw_str(f"Cargo: {a.get('Cargo')}; {how or ''}", 350) if clean_str(a.get("Cargo")) else how,
            )
        )
    return rows


def parse_ni_known_wrecks(meta: dict[str, Any]) -> list[dict[str, Any]]:
    data = json.loads((RAW_DIR / "ni_dfc_known_wrecks.json").read_text("utf-8"))
    rows: list[dict[str, Any]] = []
    for f in data.get("features", []):
        a = f.get("attributes") or {}
        g = f.get("geometry") or {}
        rec_id = str(a.get("OBJECTID"))
        d_raw = raw_str(a.get("Date_lost"))
        ly, lm, ld, prec, cent = parse_date_string(d_raw)
        lat_v = to_float(a.get("Y_Coord")) or to_float(g.get("y"))
        lon_v = to_float(a.get("X_Coord")) or to_float(g.get("x"))
        lat, lon, ok_coord = valid_lat_lon(lat_v, lon_v)
        how = raw_str(a.get("How_lost"))
        notes = raw_str(a.get("Notes"), 300)
        ref = raw_str(a.get("Ref"))
        pos_n = raw_str(a.get("Position_n"))
        pos_q = raw_str(a.get("Position_q"))
        is_ukho, ukho_ev, ukho_id = detect_ukho([ref, pos_n, a.get("Condit_not"), notes], ukho_no=a.get("UKHO_no"))
        t_raw, is_n, is_d, wx_raw, has_fog, has_storm = extract_env_signals(" ".join(x for x in (how, notes) if x))
        u_cls, u_m = classify_uncertainty(pos_q or pos_n, ok_coord, default_class="moderate_100m_1km", default_m=300.0)
        rows.append(
            make_row(
                meta,
                source_record_id=rec_id,
                source_subprovider="DfC HED Northern Ireland (Known Wrecks)",
                source_url=meta["url"],
                is_ukho_derived=is_ukho,
                ukho_evidence=ukho_ev,
                ukho_ref_id=ukho_id,
                record_category="wreck_physical",
                vessel_name=raw_str(a.get("Name")),
                vessel_type=raw_str(a.get("Type")),
                flag_or_nationality=raw_str(a.get("Nation")),
                loss_date_raw=d_raw,
                loss_year=ly,
                loss_month=lm,
                loss_day=ld,
                loss_date_precision=prec,
                loss_century_hint=cent,
                date_type="event_loss" if ly else "unknown",
                cause_raw=how,
                cause_harmonized=harmonize_cause(how, notes),
                time_of_day_raw=t_raw,
                is_night_mentioned=is_n,
                is_day_mentioned=is_d,
                visibility_weather_raw=wx_raw,
                has_fog_mention=has_fog,
                has_storm_gale_mention=has_storm,
                lat=lat,
                lon=lon,
                has_valid_coords=ok_coord,
                coord_crs_raw="EPSG:4326",
                coord_source_raw=pos_n,
                position_precision_raw=pos_q,
                position_uncertainty_class=u_cls,
                position_uncertainty_m_est=u_m,
                country_iso2="GB",
                sea_or_region="Northern Ireland Waters",
                record_sources_raw=ref,
                description_snippet=notes or raw_str(a.get("Condition"), 300),
            )
        )
    return rows


def parse_gb_scot_canmore(meta: dict[str, Any]) -> list[dict[str, Any]]:
    gdf = gpd.read_file(f"zip://{RAW_DIR / 'gb_scot_canmore_points.zip'}", layer="Canmore_Maritime")
    # Vectorized OSGB36 (EPSG:27700) -> WGS84 (EPSG:4326) transformation
    tr = Transformer.from_crs("EPSG:27700", "EPSG:4326", always_xy=True)
    xs = gdf["XCOORD"].to_numpy(dtype=float, na_value=np.nan)
    ys = gdf["YCOORD"].to_numpy(dtype=float, na_value=np.nan)
    lons, lats = tr.transform(xs, ys)

    rows: list[dict[str, Any]] = []
    for idx, r in enumerate(gdf.drop(columns="geometry").itertuples(index=False)):
        rec_id = str(getattr(r, "CANMOREID", idx))
        nmrs = raw_str(getattr(r, "NMRSNAME", None))
        alt = raw_str(getattr(r, "ALTNAME", None))
        sitetype = raw_str(getattr(r, "SITETYPE", None)) or ""
        form = (raw_str(getattr(r, "FORM", None)) or "").upper()
        acc = raw_str(getattr(r, "ACCURACY", None))
        url = raw_str(getattr(r, "URL", None)) or meta["url"]

        # Skip pure aircraft unless maritime vessel also listed
        if "AIRCRAFT" in sitetype.upper() and not any(k in sitetype.upper() for k in ("CRAFT (", "SHIP", "BOAT", "SCHOONER", "BRIG", "SLOOP", "BARQUE", "STEAM", "TRAWLER", "VESSEL")):
            continue

        # Split NMRSNAME "VESSEL NAME: LOCATION"
        vname = nmrs
        loc_desc = None
        if nmrs and ":" in nmrs:
            parts = nmrs.split(":", 1)
            vname = parts[0].strip()
            loc_desc = parts[1].strip()
        if not loc_desc:
            loc_desc = raw_str(getattr(r, "PARISH", None)) or raw_str(getattr(r, "COUNCIL", None))

        # Parse exact year from SITETYPE e.g. "STEAMSHIP (19TH CENTURY)-(1896)" else century
        yr_matches = re.findall(r"\((1[5-9]\d{2}|20[0-2]\d)\)", sitetype)
        ly = int(yr_matches[0]) if yr_matches else None
        lm = ld = None
        if ly is not None:
            prec = "year"
            cent = (ly - 1) // 100 + 1
            date_type = "event_loss"
        else:
            m_c = re.search(r"\b(1[5-9]|20)(?:TH|ST|ND|RD)\s+CENTURY\b", sitetype, re.I)
            cent = int(m_c.group(1)) if m_c else None
            prec = "century" if cent else "unknown"
            date_type = "event_century_only" if cent else "unknown"

        lat, lon, ok_coord = valid_lat_lon(
            None if np.isnan(lats[idx]) else float(lats[idx]),
            None if np.isnan(lons[idx]) else float(lons[idx]),
        )
        is_ukho, ukho_ev, ukho_id = detect_ukho([nmrs, alt, sitetype])
        u_cls, u_m = classify_uncertainty(acc, ok_coord, default_class="approximate_gt1km", default_m=1000.0)

        if form == "WRK":
            cat = "wreck_physical"
        elif form == "CAS":
            cat = "casualty_documentary"
        elif form == "OBS":
            cat = "obstruction_or_other"
        else:
            cat = "wreck_or_casualty"

        vtype = re.sub(r"\s*\([^)]*\)", "", sitetype.split(",")[0]).strip() if sitetype else None

        rows.append(
            make_row(
                meta,
                source_record_id=rec_id,
                source_subprovider="HES Canmore NRHE Maritime",
                source_url=url,
                is_ukho_derived=is_ukho,
                ukho_evidence=ukho_ev,
                ukho_ref_id=ukho_id,
                record_category=cat,
                vessel_name=vname,
                vessel_type=vtype,
                loss_date_raw=sitetype[:120] if sitetype else None,
                loss_year=ly,
                loss_month=lm,
                loss_day=ld,
                loss_date_precision=prec,
                loss_century_hint=cent,
                date_type=date_type,
                cause_harmonized="unknown",
                lat=lat,
                lon=lon,
                has_valid_coords=ok_coord,
                coord_crs_raw="EPSG:27700 -> EPSG:4326",
                coord_source_raw=raw_str(getattr(r, "GRIDREF", None)),
                position_precision_raw=acc,
                position_uncertainty_class=u_cls,
                position_uncertainty_m_est=u_m,
                location_desc=loc_desc,
                country_iso2="GB",
                sea_or_region=raw_str(getattr(r, "COUNCIL", None)) or "Scotland Waters",
                description_snippet=raw_str(f"FORM={form}; SITETYPE={sitetype}; ALT={alt or ''}", 300),
            )
        )
    return rows


def parse_gb_wales_coflein(meta: dict[str, Any]) -> list[dict[str, Any]]:
    data = json.loads((RAW_DIR / "gb_wales_coflein_maritime.json").read_text("utf-8"))
    rows: list[dict[str, Any]] = []
    wreck_types = {"WRECK", "HULK", "SHIPWRECK", "VESSEL", "CRAFT", "BOAT", "SCHOONER", "BRIG", "BARQUE", "SLOOP", "STEAMSHIP", "SMACK", "KETCH"}
    for f in data.get("features", []):
        a = f.get("attributes") or {}
        st = (raw_str(a.get("site_type")) or "").upper()
        if not any(wt in st for wt in wreck_types):
            continue
        rec_id = raw_str(a.get("nprn")) or str(a.get("FID"))
        name = raw_str(a.get("name"))
        period = raw_str(a.get("period"))
        evidence = raw_str(a.get("evidence"))
        loc_note = raw_str(a.get("location"))
        lat, lon, ok_coord = valid_lat_lon(to_float(a.get("lat")), to_float(a.get("long")))
        is_ukho, ukho_ev, ukho_id = detect_ukho([name, loc_note])

        # Try exact year from name if present, else period
        ly, lm, ld, prec, cent = parse_date_string(name)
        if ly is None:
            ly, lm, ld, prec, cent = parse_date_string(period)
        date_type = "event_loss" if ly else ("event_century_only" if cent else "unknown")

        u_cls, u_m = classify_uncertainty(loc_note, ok_coord, default_class="named_place_centroid", default_m=2000.0)
        cat = "wreck_physical" if (evidence or "").lower() == "wreck" else "casualty_documentary"

        rows.append(
            make_row(
                meta,
                source_record_id=rec_id,
                source_subprovider="RCAHMW Coflein NMRW Maritime",
                source_url=raw_str(a.get("url_en")) or meta["url"],
                is_ukho_derived=is_ukho,
                ukho_evidence=ukho_ev,
                ukho_ref_id=ukho_id,
                record_category=cat,
                vessel_name=name,
                vessel_type=st.title(),
                loss_date_raw=period,
                loss_year=ly,
                loss_month=lm,
                loss_day=ld,
                loss_date_precision=prec,
                loss_century_hint=cent,
                date_type=date_type,
                cause_harmonized="unknown",
                lat=lat,
                lon=lon,
                has_valid_coords=ok_coord,
                coord_crs_raw="EPSG:4326 (OSGB NGR)",
                coord_source_raw=raw_str(a.get("osgb_ngr")),
                position_precision_raw=loc_note,
                position_uncertainty_class=u_cls,
                position_uncertainty_m_est=u_m,
                location_desc=raw_str(a.get("community")) or raw_str(a.get("unitary_au")) or raw_str(a.get("old_county")),
                country_iso2="GB",
                sea_or_region=raw_str(a.get("unitary_au")) or "Welsh Waters",
                description_snippet=raw_str(f"Evidence={evidence}; Period={period}; {loc_note or ''}", 300),
            )
        )
    return rows


def parse_gb_he_nhle(meta: dict[str, Any]) -> list[dict[str, Any]]:
    data = json.loads((RAW_DIR / "gb_he_nhle_protected_wrecks.json").read_text("utf-8"))
    rows: list[dict[str, Any]] = []
    for f in data.get("features", []):
        a = f.get("attributes") or {}
        rec_id = raw_str(a.get("ListEntry")) or str(a.get("OBJECTID"))
        name = raw_str(a.get("Name"))
        lat, lon, ok_coord = valid_lat_lon(to_float(a.get("Latitude")), to_float(a.get("Longitude")))
        ly, lm, ld, prec, cent = parse_date_string(name)
        rows.append(
            make_row(
                meta,
                source_record_id=rec_id,
                source_subprovider="Historic England NHLE Protected Wrecks",
                source_url=raw_str(a.get("hyperlink")) or meta["url"],
                record_category="wreck_physical",
                vessel_name=name,
                vessel_type="Protected Wreck Site",
                loss_date_raw=str(ly) if ly else None,
                loss_year=ly,
                loss_month=lm,
                loss_day=ld,
                loss_date_precision=prec,
                loss_century_hint=cent,
                date_type="event_loss" if ly else "unknown",
                cause_harmonized="unknown",
                lat=lat,
                lon=lon,
                has_valid_coords=ok_coord,
                coord_crs_raw="EPSG:4326",
                coord_source_raw=raw_str(a.get("NGR")),
                position_precision_raw=raw_str(a.get("CaptureScale")) or "Designated protection zone centroid",
                position_uncertainty_class="exact_surveyed_lt100m" if ok_coord else "unlocated",
                position_uncertainty_m_est=100.0 if ok_coord else None,
                country_iso2="GB",
                sea_or_region="England Waters",
                description_snippet=raw_str(f"NHLE Protected Wreck {rec_id}; CaptureScale={a.get('CaptureScale')}", 300),
            )
        )
    return rows


COUNTRY_ISO_MAP = {
    "united kingdom": "GB",
    "ireland": "IE",
    "france": "FR",
    "italy": "IT",
    "croatia": "HR",
    "greece": "GR",
    "turkey": "TR",
    "spain": "ES",
    "montenegro": "ME",
    "israel": "IL",
    "netherlands": "NL",
    "belgium": "BE",
    "denmark": "DK",
    "norway": "NO",
    "sweden": "SE",
    "germany": "DE",
    "portugal": "PT",
    "malta": "MT",
    "cyprus": "CY",
}


def parse_eu_emodnet(meta: dict[str, Any]) -> list[dict[str, Any]]:
    data = json.loads((RAW_DIR / "eu_emodnet_heritageshipwrecks.geojson").read_text("utf-8"))
    rows: list[dict[str, Any]] = []
    for idx, f in enumerate(data.get("features", []), start=1):
        p = f.get("properties") or {}
        geom = f.get("geometry") or {}
        coords = geom.get("coordinates") if geom.get("type") == "Point" else None
        lon_v = to_float(coords[0]) if coords and len(coords) >= 2 else None
        lat_v = to_float(coords[1]) if coords and len(coords) >= 2 else None
        lat, lon, ok_coord = valid_lat_lon(lat_v, lon_v)

        src_inf = raw_str(p.get("source_inf")) or ""
        ref = raw_str(p.get("reference"))
        sink_ctx = raw_str(p.get("sink_context"), 350)
        obj_desc = raw_str(p.get("obj_desc"), 250)
        sink_yr_raw = raw_str(p.get("sink_yr"))
        dating_raw = raw_str(p.get("dating"))
        period_raw = raw_str(p.get("period"))

        # License propagation: SHOM rows are CC-BY-SA-4.0 (copyleft/isolated!)
        is_shom = "shom" in src_inf.lower()
        row_lic = "CC-BY-SA-4.0 (SHOM via EMODnet)" if is_shom else "CC-BY-4.0 / EMODnet Heritage"
        row_lic_cls = "open_copyleft_sharealike" if is_shom else "open_permissive"
        row_restricted = is_shom

        is_ukho, ukho_ev, ukho_id = detect_ukho([src_inf, ref, sink_ctx, obj_desc, p.get("name")])
        tp_flag, tp_ref = detect_third_party([src_inf, ref, p.get("website1"), p.get("website2")])

        # Parse loss date strictly from sink_yr -> sink_context -> period
        ly, lm, ld, prec, cent = parse_date_string(sink_yr_raw)
        if ly is None and sink_ctx:
            m_ctx = re.search(
                r"(?:sunk|lost|wrecked|coulé|coule|échoué|echoue|naufrage|torpill|le)\s+(?:on\s+|in\s+|le\s+)?(\d{1,2}[/\.\-]\d{1,2}[/\.\-](?:1[5-9]\d{2}|20[0-2]\d)|\d{1,2}\s+[A-Za-zéûôà]+\s+(?:1[5-9]\d{2}|20[0-2]\d)|[A-Za-zéûôà]+\s+(?:1[5-9]\d{2}|20[0-2]\d)|(?:1[5-9]\d{2}|20[0-2]\d))",
                sink_ctx,
                re.I,
            )
            if m_ctx:
                ly, lm, ld, prec, cent = parse_date_string(m_ctx.group(1))
        if ly is None:
            _, _, _, p_prec, p_cent = parse_date_string(period_raw)
            if p_cent:
                prec, cent = p_prec, p_cent
        date_type = "event_loss" if ly else ("event_century_only" if cent else "unknown")

        # Separate discovery year if mentioned in sink_context ("Discovered ... 1989")
        disc_yr = None
        if sink_ctx:
            md = re.search(r"(?:discovered|found|located|découvert|repéré)\s+[^.;]{0,30}?\b(1[89]\d{2}|20[0-2]\d)\b", sink_ctx, re.I)
            if md:
                disc_yr = int(md.group(1))

        build_yr = None
        if dating_raw and re.fullmatch(r"1[5-9]\d{2}|20[0-2]\d", dating_raw.strip()):
            build_yr = int(dating_raw.strip())

        t_raw, is_n, is_d, wx_raw, has_fog, has_storm = extract_env_signals(sink_ctx)
        loc_prec = to_float(p.get("loc_prec"))
        prec_str = f"{loc_prec:.0f}m" if (loc_prec is not None and loc_prec > 0) else raw_str(p.get("point_info"))
        u_cls, u_m = classify_uncertainty(prec_str, ok_coord, default_class="moderate_100m_1km", default_m=500.0)

        ctry = (raw_str(p.get("country")) or "").lower()
        iso2 = COUNTRY_ISO_MAP.get(ctry)

        rows.append(
            make_row(
                meta,
                source_record_id=raw_str(p.get("source_id")) or str(f.get("id") or idx),
                source_subprovider=src_inf or "EMODnet Heritage",
                source_url=raw_str(p.get("website1")) or meta["url"],
                license=row_lic,
                license_class=row_lic_cls,
                is_restricted_source=row_restricted,
                is_ukho_derived=is_ukho,
                ukho_evidence=ukho_ev,
                ukho_ref_id=ukho_id,
                has_third_party_aggregator_ref=tp_flag,
                third_party_aggregator_ref=tp_ref,
                record_category="wreck_physical",
                vessel_name=raw_str(p.get("name")),
                vessel_type=clean_str(p.get("obj_type")),
                tonnage=to_float(p.get("est_tonnag")) if (to_float(p.get("est_tonnag")) or 0) > 0 else None,
                voyage_from=clean_str(p.get("place_orig")),
                voyage_to=clean_str(p.get("place_dest")),
                loss_date_raw=sink_yr_raw if clean_str(sink_yr_raw) else (period_raw if clean_str(period_raw) else None),
                loss_year=ly,
                loss_month=lm,
                loss_day=ld,
                loss_date_precision=prec,
                loss_century_hint=cent,
                date_type=date_type,
                discovery_year=disc_yr,
                build_year=build_yr,
                cause_raw=sink_ctx[:150] if sink_ctx else None,
                cause_harmonized=harmonize_cause(sink_ctx, obj_desc),
                time_of_day_raw=t_raw,
                is_night_mentioned=is_n,
                is_day_mentioned=is_d,
                visibility_weather_raw=wx_raw,
                has_fog_mention=has_fog,
                has_storm_gale_mention=has_storm,
                lat=lat,
                lon=lon,
                has_valid_coords=ok_coord,
                coord_crs_raw="EPSG:4326",
                coord_source_raw=src_inf or None,
                position_precision_raw=prec_str,
                position_uncertainty_class=u_cls,
                position_uncertainty_m_est=u_m,
                country_iso2=iso2,
                sea_or_region=raw_str(p.get("country")),
                record_sources_raw=ref,
                description_snippet=sink_ctx or obj_desc,
            )
        )
    return rows


def parse_fr_shom(meta: dict[str, Any]) -> list[dict[str, Any]]:
    data = json.loads((RAW_DIR / "fr_shom_wrecks.geojson").read_text("utf-8"))
    rows: list[dict[str, Any]] = []
    for idx, f in enumerate(data.get("features", []), start=1):
        p = f.get("properties") or {}
        rec_id = raw_str(p.get("inspireid")) or str(p.get("pgid") or idx)
        lat, lon, ok_coord = valid_lat_lon(to_float(p.get("latitude")), to_float(p.get("longitude")))
        circ = raw_str(p.get("circ_nauf"), 350)
        c_bat = raw_str(p.get("caract_bat"), 200)
        c_obj = raw_str(p.get("caract_obj"), 250)
        nom = raw_str(p.get("nom"))

        # Parse loss date from circ_nauf (NOT from survey note in caract_obj!)
        ly = lm = ld = cent = None
        prec = "unknown"
        if circ and circ.lower() not in ("inconnues", "inconnu"):
            # Look for dd/mm/yyyy or dd month yyyy or 4-digit year in circ_nauf
            m = re.search(r"\b(\d{1,2}/\d{1,2}/(?:1[5-9]\d{2}|20[0-2]\d)|\d{1,2}\s+[A-Za-zéûôà]+\s+(?:1[5-9]\d{2}|20[0-2]\d)|(?:1[5-9]\d{2}|20[0-2]\d))\b", circ)
            if m:
                ly, lm, ld, prec, cent = parse_date_string(m.group(1))
        date_type = "event_loss" if ly else "unknown"

        # Separate detection/survey year from caract_obj ("1ère det ... 1978")
        disc_yr = None
        if c_obj:
            md = re.search(r"(?:1[èe]re\s+det|détect|detect|découvert|sondage)[^.;]{0,30}?\b(1[89]\d{2}|20[0-2]\d)\b", c_obj, re.I)
            if md:
                disc_yr = int(md.group(1))

        is_ukho, ukho_ev, ukho_id = detect_ukho([circ, c_obj, c_bat, nom])
        t_raw, is_n, is_d, wx_raw, has_fog, has_storm = extract_env_signals(circ)
        ploc = to_float(p.get("precis_loc"))
        prec_str = f"{ploc:.0f}m" if (ploc is not None and ploc > 0) else None
        u_cls, u_m = classify_uncertainty(prec_str, ok_coord, default_class="exact_surveyed_lt100m", default_m=50.0)

        rows.append(
            make_row(
                meta,
                source_record_id=rec_id,
                source_subprovider="SHOM France (EPAVES_BDD_WFS)",
                source_url=meta["url"],
                is_ukho_derived=is_ukho,
                ukho_evidence=ukho_ev,
                ukho_ref_id=ukho_id,
                record_category="wreck_physical",
                vessel_name=nom,
                vessel_type=raw_str(p.get("type_obj")),
                loss_date_raw=circ[:120] if (ly and circ) else None,
                loss_year=ly,
                loss_month=lm,
                loss_day=ld,
                loss_date_precision=prec,
                loss_century_hint=cent,
                date_type=date_type,
                discovery_year=disc_yr,
                cause_raw=circ[:150] if circ and circ.lower() not in ("inconnues", "inconnu") else None,
                cause_harmonized=harmonize_cause(circ),
                time_of_day_raw=t_raw,
                is_night_mentioned=is_n,
                is_day_mentioned=is_d,
                visibility_weather_raw=wx_raw,
                has_fog_mention=has_fog,
                has_storm_gale_mention=has_storm,
                lat=lat,
                lon=lon,
                has_valid_coords=ok_coord,
                coord_crs_raw="EPSG:4326",
                coord_source_raw="SHOM hydrographic database",
                position_precision_raw=prec_str,
                position_uncertainty_class=u_cls,
                position_uncertainty_m_est=u_m,
                country_iso2="FR",
                sea_or_region="French Maritime Zone",
                description_snippet=circ or c_obj,
            )
        )
    return rows


def parse_nl_rce_mass(meta: dict[str, Any]) -> list[dict[str, Any]]:
    data = json.loads((RAW_DIR / "nl_rce_mass_list.json").read_text("utf-8"))
    lic_href = data.get("detected_license_href") or "https://creativecommons.org/licenses/by-sa/4.0/"
    rows: list[dict[str, Any]] = []
    for it in data.get("items", []):
        if str(it.get("type") or "").lower() not in ("wreck", "site", "other"):
            continue
        rec_id = str(it.get("id"))
        lat, lon, ok_coord = valid_lat_lon(to_float(it.get("lat")), to_float(it.get("lon")))
        ly = to_int(it.get("lastyear"))
        ly_end = to_int(it.get("lastyearend"))
        # If lastyearend exists and differs from lastyear by >5 yrs, it's a date range, not exact year
        if ly is not None and ly_end is not None and abs(ly_end - ly) > 5:
            prec = "period"
            cent = (ly - 1) // 100 + 1 if ly > 0 else None
            ly_clean = None
            date_type = "event_century_only" if cent else "unknown"
        elif ly is not None and 1400 <= ly <= 2026:
            prec = "year"
            cent = (ly - 1) // 100 + 1
            ly_clean = ly
            date_type = "event_loss"
        else:
            prec = "unknown"
            cent = None
            ly_clean = None
            date_type = "unknown"

        disc_raw = raw_str(it.get("discovery"))
        disc_yr = to_int(disc_raw) if disc_raw and re.fullmatch(r"\d{4}", disc_raw) else None
        if date_type == "unknown" and disc_yr:
            date_type = "discovery_or_survey_only"
        build_yr = to_int(it.get("firstyear"))
        if build_yr is not None and not (1400 <= build_yr <= 2026):
            build_yr = None

        loc = raw_str(it.get("location"), 200)
        iso2 = None
        if loc:
            ll = loc.lower()
            if "netherlands" in ll:
                iso2 = "NL"
            elif "united kingdom" in ll or "england" in ll or "scotland" in ll or "wales" in ll:
                iso2 = "GB"
            elif "australia" in ll:
                iso2 = "AU"
            elif "south africa" in ll:
                iso2 = "ZA"
            elif "indonesia" in ll:
                iso2 = "ID"
            elif "belgium" in ll:
                iso2 = "BE"
            elif "france" in ll:
                iso2 = "FR"
            elif "ireland" in ll:
                iso2 = "IE"
            elif "united states" in ll:
                iso2 = "US"

        rows.append(
            make_row(
                meta,
                source_record_id=rec_id,
                source_subprovider="RCE Netherlands MaSS",
                source_url=f"https://mass.cultureelerfgoed.nl/{it.get('code')}" if it.get("code") else meta["url"],
                license=f"CC-BY-SA-4.0 ({lic_href})",
                license_class="open_copyleft_sharealike",
                is_restricted_source=True,
                record_category="wreck_physical" if it.get("type") == "wreck" else "wreck_or_casualty",
                vessel_name=raw_str(it.get("name")),
                vessel_type=raw_str(it.get("subtype")),
                loss_date_raw=f"{ly}..{ly_end}" if (ly and ly_end) else (str(ly) if ly else None),
                loss_year=ly_clean,
                loss_date_precision=prec,
                loss_century_hint=cent,
                date_type=date_type,
                discovery_date_raw=disc_raw,
                discovery_year=disc_yr,
                build_year=build_yr,
                cause_harmonized="unknown",
                lat=lat,
                lon=lon,
                has_valid_coords=ok_coord,
                coord_crs_raw="EPSG:4326",
                position_uncertainty_class="moderate_100m_1km" if ok_coord else "unlocated",
                position_uncertainty_m_est=500.0 if ok_coord else None,
                location_desc=loc,
                country_iso2=iso2,
                sea_or_region=loc,
            )
        )
    return rows


def parse_ca_ns(meta: dict[str, Any]) -> list[dict[str, Any]]:
    data = json.loads((RAW_DIR / "ca_ns_shipwrecks_geo.json").read_text("utf-8"))
    rows: list[dict[str, Any]] = []
    for f in data.get("features", []):
        a = f.get("attributes") or {}
        g = f.get("geometry") or {}
        rec_id = str(a.get("OBJECTID"))
        d_raw = raw_str(a.get("Date_of_Wreck"))
        ly, lm, ld, prec, cent = parse_date_string(d_raw)
        lat_v = to_float(a.get("Latitude"))
        lon_v = to_float(a.get("Longitude"))
        if (lat_v is None or lon_v is None) and g:
            lat_v, lon_v = to_float(g.get("y")), to_float(g.get("x"))
        lat, lon, ok_coord = valid_lat_lon(lat_v, lon_v)

        ev = raw_str(a.get("Event"))
        nat = raw_str(a.get("Nature_of_Event"))
        cause = raw_str(a.get("Cause_of_Event"))
        story = raw_str(a.get("Story"), 300)
        desc = raw_str(a.get("Description"), 250)
        rem = raw_str(a.get("Remarks"), 200)
        cause_combined = "; ".join(x for x in (nat, cause, ev) if x and x.lower() != "unknown") or None
        full_txt = " ".join(x for x in (cause_combined, story, desc, rem) if x)
        t_raw, is_n, is_d, wx_raw, has_fog, has_storm = extract_env_signals(full_txt)
        is_ukho, ukho_ev, ukho_id = detect_ukho([story, desc, rem, a.get("Details")])

        build_yr = to_int(a.get("Construction_Date"))
        if build_yr is not None and not (1600 <= build_yr <= 2026):
            build_yr = None

        rows.append(
            make_row(
                meta,
                source_record_id=rec_id,
                source_subprovider="Nova Scotia Maritime Museum of the Atlantic",
                source_url=meta["url"],
                is_ukho_derived=is_ukho,
                ukho_evidence=ukho_ev,
                ukho_ref_id=ukho_id,
                record_category="casualty_documentary",
                vessel_name=raw_str(a.get("Vessel_Name")),
                vessel_type=raw_str(a.get("Vessel_Type")) or raw_str(a.get("Rig")),
                tonnage=to_float(a.get("Tonage")),
                voyage_from=raw_str(a.get("Voyage_from")),
                voyage_to=raw_str(a.get("Voyage_To")),
                lives_lost=to_int(a.get("Lives_Lost")),
                loss_date_raw=d_raw,
                loss_year=ly,
                loss_month=lm,
                loss_day=ld,
                loss_date_precision=prec,
                loss_century_hint=cent,
                date_type="event_loss" if ly else "unknown",
                build_year=build_yr,
                cause_raw=cause_combined,
                cause_harmonized=harmonize_cause(cause_combined, story or desc),
                time_of_day_raw=t_raw,
                is_night_mentioned=is_n,
                is_day_mentioned=is_d,
                visibility_weather_raw=wx_raw,
                has_fog_mention=has_fog,
                has_storm_gale_mention=has_storm,
                lat=lat,
                lon=lon,
                has_valid_coords=ok_coord,
                coord_crs_raw="EPSG:4326",
                coord_source_raw="Nova Scotia Marine Heritage GIS",
                position_precision_raw="Named coastal locality / museum geocoded point",
                position_uncertainty_class="named_place_centroid" if ok_coord else "unlocated",
                position_uncertainty_m_est=2000.0 if ok_coord else None,
                location_desc=raw_str(a.get("Location_of_wreck"), 200),
                country_iso2="CA",
                sea_or_region="Nova Scotia / NW Atlantic",
                description_snippet=story or desc or rem,
            )
        )
    return rows


RE_NOAA_EVENT_DATE = re.compile(
    r"(?:SUNK|WRECKED|LOST|FOUNDERED|BURNED|BURNT|STRANDED|CAPSIZED|WENT\s+DOWN|AGROUND|COLLIDED)\s+(?:IN\s+|ON\s+|NEAR\s+[^.;]{1,35}?\s+(?:IN|ON)\s+)?(\d{1,2}/\d{1,2}/(?:1[789]\d{2}|20[0-2]\d)|[A-Z]{3,9}\.?\s+\d{1,2},?\s+(?:1[789]\d{2}|20[0-2]\d)|[A-Z]{3,9}\.?\s+(?:1[789]\d{2}|20[0-2]\d)|(?:1[789]\d{2}|20[0-2]\d))",
    re.I,
)
RE_NOAA_SURVEY_YR = re.compile(r"\b(?:H|FE|OPR|LNM|BP|CL|WD)\d+[^\n]{0,15}?(?:19\d{2}|20[0-2]\d|/(\d{2})\b)")


def parse_us_noaa_mc(meta: dict[str, Any]) -> list[dict[str, Any]]:
    p_mc = RAW_DIR / "us_noaa_mc_wreckobstruction.zip"
    gdf = gpd.read_file(f"/vsizip/{p_mc}/WrecksAndObstructions/WrecksAndObstructions.gdb")
    rows: list[dict[str, Any]] = []
    for idx, r in enumerate(gdf.drop(columns="geometry").itertuples(index=False)):
        rec_num = getattr(r, "record", None)
        rec_id = str(int(rec_num)) if (rec_num is not None and not pd.isna(rec_num)) else str(idx)
        vterm = raw_str(getattr(r, "vesselTerms", None))
        hist = raw_str(getattr(r, "history", None))
        ys = to_int(getattr(r, "yearSunk", None))
        if ys is not None and not (1600 <= ys <= 2026):
            ys = None

        ly, lm, ld, prec, cent = (ys, None, None, "year", (ys - 1) // 100 + 1) if ys else (None, None, None, "unknown", None)
        loss_raw = str(ys) if ys else None
        if ly is None and hist:
            m_ev = RE_NOAA_EVENT_DATE.search(hist)
            if m_ev:
                loss_raw = m_ev.group(1)
                ly, lm, ld, prec, cent = parse_date_string(loss_raw)

        # Extract survey/discovery year strictly separate from event loss year
        disc_yr = None
        if hist:
            m_ent = re.search(r"\b(1[89]\d{2}|20[0-2]\d)\b", hist)
            if m_ent:
                cand = int(m_ent.group(1))
                if ly is None or cand != ly:
                    disc_yr = cand

        if ly is not None:
            date_type = "event_loss"
        elif disc_yr is not None:
            date_type = "discovery_or_survey_only"
        else:
            date_type = "unknown"

        lat, lon, ok_coord = valid_lat_lon(
            to_float(getattr(r, "latitudeDD", None)),
            to_float(getattr(r, "longitudeDD", None)),
        )
        pq = raw_str(getattr(r, "positionQuality", None))
        ps = raw_str(getattr(r, "positionSource", None))
        u_cls, u_m = classify_uncertainty(pq, ok_coord, default_class="moderate_100m_1km", default_m=500.0)
        is_ukho, ukho_ev, ukho_id = detect_ukho([hist, ps])
        t_raw, is_n, is_d, wx_raw, has_fog, has_storm = extract_env_signals(hist)

        is_obstr = bool(vterm and "OBSTRUCTION" in vterm.upper())
        cat = "obstruction_or_other" if is_obstr else "wreck_physical"

        rows.append(
            make_row(
                meta,
                source_record_id=rec_id,
                source_subprovider="NOAA OCS AWOIS / MarineCadastre",
                source_url=meta["url"],
                is_ukho_derived=is_ukho,
                ukho_evidence=ukho_ev,
                ukho_ref_id=ukho_id,
                record_category=cat,
                vessel_name=vterm,
                loss_date_raw=loss_raw,
                loss_year=ly,
                loss_month=lm,
                loss_day=ld,
                loss_date_precision=prec,
                loss_century_hint=cent,
                date_type=date_type,
                discovery_year=disc_yr,
                cause_harmonized=harmonize_cause(None, hist) if not is_obstr else "other_or_unspecified",
                time_of_day_raw=t_raw,
                is_night_mentioned=is_n,
                is_day_mentioned=is_d,
                visibility_weather_raw=wx_raw,
                has_fog_mention=has_fog,
                has_storm_gale_mention=has_storm,
                lat=lat,
                lon=lon,
                has_valid_coords=ok_coord,
                coord_crs_raw="EPSG:4269 (NAD83)",
                coord_source_raw=ps,
                position_precision_raw=f"GP_QUALITY={pq or 'unknown'}; GP_SOURCE={ps or 'unknown'}",
                position_uncertainty_class=u_cls,
                position_uncertainty_m_est=u_m,
                location_desc=f"NOAA Chart {raw_str(getattr(r, 'chart', None))}" if raw_str(getattr(r, "chart", None)) else None,
                country_iso2="US",
                sea_or_region=f"US Coastal Waters (Area {raw_str(getattr(r, 'areaIdentifier', None)) or '?'})",
                description_snippet=raw_str(hist, 350),
            )
        )
    return rows


def parse_us_mi_mupc(meta: dict[str, Any]) -> list[dict[str, Any]]:
    data = json.loads((RAW_DIR / "us_mi_mupc_shipwrecks.json").read_text("utf-8"))
    rows: list[dict[str, Any]] = []
    for f in data.get("features", []):
        a = f.get("attributes") or {}
        g = f.get("geometry") or {}
        rec_id = str(a.get("OBJECTID") or a.get("F__OBJECTID"))
        yr = to_int(a.get("LostYR"))
        mmdd = raw_str(a.get("LostMMDD"))
        d_raw = f"{yr}-{mmdd}" if (yr and mmdd) else (str(yr) if yr else None)
        ly, lm, ld, prec, cent = parse_date_string(d_raw)
        if ly is None and yr and 1600 <= yr <= 2026:
            ly, prec, cent = yr, "year", (yr - 1) // 100 + 1

        lat_v = to_float(a.get("LatitudeDecimalDegrees")) or to_float(g.get("y"))
        lon_v = to_float(a.get("LongitudeDecimalDegrees")) or to_float(g.get("x"))
        lat, lon, ok_coord = valid_lat_lon(lat_v, lon_v)

        ver = raw_str(a.get("Verified"))
        prec_raw = f"Verified={ver}" if ver else "MUPC Great Lakes point"
        u_cls, u_m = classify_uncertainty(prec_raw, ok_coord, default_class="moderate_100m_1km", default_m=250.0)
        loss_t = raw_str(a.get("LossType"))
        desc = raw_str(a.get("Description"), 350)
        t_raw, is_n, is_d, wx_raw, has_fog, has_storm = extract_env_signals(desc)
        build_yr = to_int(a.get("Built"))
        if build_yr is not None and not (1600 <= build_yr <= 2026):
            build_yr = None

        rows.append(
            make_row(
                meta,
                source_record_id=rec_id,
                source_subprovider="Michigan DNR / MUPC",
                source_url=meta["url"],
                record_category="wreck_physical",
                vessel_name=raw_str(a.get("Vessel")),
                vessel_type=raw_str(a.get("VesselType")),
                tonnage=to_float(a.get("Gross")),
                lives_lost=to_int(a.get("LivesLost")),
                loss_date_raw=d_raw,
                loss_year=ly,
                loss_month=lm,
                loss_day=ld,
                loss_date_precision=prec,
                loss_century_hint=cent,
                date_type="event_loss" if ly else "unknown",
                build_year=build_yr,
                cause_raw=loss_t,
                cause_harmonized=harmonize_cause(loss_t, desc),
                time_of_day_raw=t_raw,
                is_night_mentioned=is_n,
                is_day_mentioned=is_d,
                visibility_weather_raw=wx_raw,
                has_fog_mention=has_fog,
                has_storm_gale_mention=has_storm,
                lat=lat,
                lon=lon,
                has_valid_coords=ok_coord,
                coord_crs_raw="EPSG:4326",
                coord_source_raw="Michigan DNR / MUPC",
                position_precision_raw=prec_raw,
                position_uncertainty_class=u_cls,
                position_uncertainty_m_est=u_m,
                location_desc=raw_str(a.get("Location")),
                country_iso2="US",
                sea_or_region=f"Lake {raw_str(a.get('Lake'))}" if raw_str(a.get("Lake")) else "Great Lakes (Michigan)",
                description_snippet=desc,
            )
        )
    return rows


def parse_au_wa(meta: dict[str, Any], filename: str, subprov: str) -> list[dict[str, Any]]:
    data = json.loads((RAW_DIR / filename).read_text("utf-8"))
    rows: list[dict[str, Any]] = []
    for f in data.get("features", []):
        a = f.get("attributes") or {}
        g = f.get("geometry") or {}
        if str(a.get("type_of_si") or "").lower() == "aircraft":
            continue
        rec_id = raw_str(a.get("unique_n") or a.get("unique_num")) or str(a.get("objectid") or a.get("oid") or a.get("ogc_fid"))
        rec_id = re.sub(r"\.0$", "", rec_id)
        d_raw = raw_str(a.get("when_lost"))
        ly, lm, ld, prec, cent = parse_date_string(d_raw)

        # Discovery / inspection date (explicitly separated from event loss date!)
        disc_raw = raw_str(a.get("when_found")) or raw_str(a.get("found_rewa")) or raw_str(a.get("date_inspe"))
        disc_yr = None
        if disc_raw:
            m_dy = re.search(r"\b(1[789]\d{2}|20[0-2]\d)\b", disc_raw)
            if m_dy:
                disc_yr = int(m_dy.group(1))
        date_type = "event_loss" if ly else ("discovery_or_survey_only" if disc_yr else "unknown")

        lat_v = to_float(a.get("lat")) or to_float(a.get("latmax_dec")) or to_float(g.get("y"))
        lon_v = to_float(a.get("long")) or to_float(a.get("lonmax_dec")) or to_float(g.get("x"))
        lat, lon, ok_coord = valid_lat_lon(lat_v, lon_v)

        sinking = raw_str(a.get("sinking"))
        sunk_code = raw_str(a.get("sunk_code"))
        sources_txt = raw_str(a.get("sources"), 250)
        pos_i = raw_str(a.get("position_i")) or raw_str(a.get("position"))
        is_ukho, ukho_ev, ukho_id = detect_ukho([sources_txt, pos_i])
        t_raw, is_n, is_d, wx_raw, has_fog, has_storm = extract_env_signals(" ".join(x for x in (sinking, sources_txt) if x))
        u_cls, u_m = classify_uncertainty(pos_i, ok_coord, default_class="moderate_100m_1km", default_m=500.0)
        build_yr = to_int(a.get("when_built"))
        if build_yr is not None and not (1600 <= build_yr <= 2026):
            build_yr = None

        rows.append(
            make_row(
                meta,
                source_record_id=rec_id,
                source_subprovider=subprov,
                source_url=raw_str(a.get("url")) or meta["url"],
                is_ukho_derived=is_ukho,
                ukho_evidence=ukho_ev,
                ukho_ref_id=ukho_id,
                record_category="wreck_physical" if (disc_yr or raw_str(a.get("date_inspe"))) else "wreck_or_casualty",
                vessel_name=raw_str(a.get("name")),
                vessel_type=raw_str(a.get("rig")) or raw_str(a.get("type_of_si")),
                tonnage=to_float(a.get("tona")) if (to_float(a.get("tona")) or 0) > 0 else None,
                flag_or_nationality=raw_str(a.get("country_bu")),
                voyage_from=raw_str(a.get("port_from")),
                voyage_to=raw_str(a.get("port_to")),
                lives_lost=to_int(a.get("deaths")),
                loss_date_raw=d_raw,
                loss_year=ly,
                loss_month=lm,
                loss_day=ld,
                loss_date_precision=prec,
                loss_century_hint=cent,
                date_type=date_type,
                discovery_date_raw=disc_raw,
                discovery_year=disc_yr,
                build_year=build_yr,
                cause_raw=sinking or sunk_code,
                cause_harmonized=harmonize_cause(sinking or sunk_code, sources_txt),
                time_of_day_raw=t_raw,
                is_night_mentioned=is_n,
                is_day_mentioned=is_d,
                visibility_weather_raw=wx_raw,
                has_fog_mention=has_fog,
                has_storm_gale_mention=has_storm,
                lat=lat,
                lon=lon,
                has_valid_coords=ok_coord,
                coord_crs_raw="EPSG:4326",
                coord_source_raw="WA Museum SLIP",
                position_precision_raw=pos_i,
                position_uncertainty_class=u_cls,
                position_uncertainty_m_est=u_m,
                location_desc=raw_str(a.get("where_lost"), 200),
                country_iso2="AU",
                sea_or_region=raw_str(a.get("region")) or "Western Australia Waters",
                record_sources_raw=sources_txt,
                description_snippet=raw_str(f"Sinking: {sinking or ''}; Protected: {a.get('protected') or ''}", 300),
            )
        )
    return rows


def parse_au_vic_vhd(meta: dict[str, Any]) -> list[dict[str, Any]]:
    """Victorian Heritage Database public list endpoint (names & locations only; detail route 404)."""
    data = json.loads((RAW_DIR / "au_vic_vhd_shipwrecks.json").read_text("utf-8"))
    rows: list[dict[str, Any]] = []
    for it in data.get("items", []):
        rec_id = str(it.get("id"))
        name = raw_str(it.get("name"))
        loc = raw_str(it.get("sw_location"), 200)
        ly, lm, ld, prec, cent = parse_date_string(name)
        rows.append(
            make_row(
                meta,
                source_record_id=rec_id,
                source_subprovider="Heritage Council of Victoria VHD API",
                source_url=raw_str(it.get("url")) or meta["url"],
                record_category="wreck_or_casualty",
                vessel_name=name,
                loss_year=ly,
                loss_month=lm,
                loss_day=ld,
                loss_date_precision=prec,
                loss_century_hint=cent,
                date_type="event_loss" if ly else "unknown",
                cause_harmonized="unknown",
                lat=None,
                lon=None,
                has_valid_coords=False,
                position_uncertainty_class="unlocated",
                location_desc=loc,
                country_iso2="AU",
                sea_or_region="Victoria Waters (Australia)",
                description_snippet=raw_str(f"VHR={it.get('vhr_number')}; Authority={it.get('heritage_authority_name')}", 250),
            )
        )
    return rows


def run_harmonize() -> pd.DataFrame:
    manifest = json.loads((PROCESSED_DIR / "raw_manifest.json").read_text("utf-8"))
    meta_by_id = {m["source_id"]: m for m in manifest["sources"]}

    all_rows: list[dict[str, Any]] = []
    parsers = [
        ("ie_nms_wiid", lambda m: parse_ie_nms_wiid(m)),
        ("ie_infomar", lambda m: parse_ie_infomar(m)),
        ("ni_dfc_marine_losses", lambda m: parse_ni_marine_losses(m)),
        ("ni_dfc_known_wrecks", lambda m: parse_ni_known_wrecks(m)),
        ("gb_scot_canmore", lambda m: parse_gb_scot_canmore(m)),
        ("gb_wales_coflein", lambda m: parse_gb_wales_coflein(m)),
        ("gb_he_nhle_wrecks", lambda m: parse_gb_he_nhle(m)),
        ("eu_emodnet_heritage", lambda m: parse_eu_emodnet(m)),
        ("fr_shom_wrecks", lambda m: parse_fr_shom(m)),
        ("nl_rce_mass", lambda m: parse_nl_rce_mass(m)),
        ("ca_ns_shipwrecks", lambda m: parse_ca_ns(m)),
        ("us_noaa_mc_wrecks", lambda m: parse_us_noaa_mc(m)),
        ("us_mi_mupc", lambda m: parse_us_mi_mupc(m)),
        ("au_wa_museum", lambda m: parse_au_wa(m, "au_wa_museum_wam022.json", "WA Museum WAM-022")),
        ("au_wa_museum_wam002", lambda m: parse_au_wa(m, "au_wa_museum_wam002.json", "WA Museum WAM-002")),
        ("au_vic_vhd", lambda m: parse_au_vic_vhd(m)),
    ]

    for sid, fn in parsers:
        m = meta_by_id.get(sid)
        if not m or m.get("status") not in ("ok", "cached"):
            print(f"[SKIP] {sid}: not downloaded")
            continue
        recs = fn(m)
        print(
            f"[HARMONIZE] {sid:22s}: total={len(recs):6d} | "
            f"coords={sum(r['has_valid_coords'] for r in recs):6d} | "
            f"1800-1913={sum(r['is_1800_1913'] for r in recs):5d} | "
            f"ukho={sum(r['is_ukho_derived'] for r in recs):4d} | "
            f"restr={sum(r['is_restricted_source'] for r in recs):4d}"
        )
        all_rows.extend(recs)

    df = pd.DataFrame(all_rows, columns=SCHEMA_COLS)

    # Ensure clean nullable dtypes for Parquet
    int_cols = ["loss_year", "loss_month", "loss_day", "loss_century_hint", "discovery_year", "build_year", "lives_lost"]
    for c in int_cols:
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("Int64")
    float_cols = ["lat", "lon", "tonnage", "position_uncertainty_m_est"]
    for c in float_cols:
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")
    bool_cols = [
        "open_redistribution_ok",
        "is_restricted_source",
        "is_ukho_derived",
        "has_third_party_aggregator_ref",
        "is_1800_1913",
        "is_strict_19c_1801_1900",
        "is_night_mentioned",
        "is_day_mentioned",
        "has_fog_mention",
        "has_storm_gale_mention",
        "has_valid_coords",
    ]
    for c in bool_cols:
        df[c] = df[c].fillna(False).astype(bool)

    # Guarantee unique record_uid
    if df["record_uid"].duplicated().any():
        dup_seq = df.groupby("record_uid").cumcount()
        mask = dup_seq > 0
        df.loc[mask, "record_uid"] = df.loc[mask, "record_uid"] + "#" + dup_seq[mask].astype(str)

    out_all = PROCESSED_DIR / "casualties_all_raw_harmonized.parquet"
    df.to_parquet(out_all, index=False)
    print(f"Wrote {out_all} ({len(df):,} rows)")
    return df


if __name__ == "__main__":
    run_harmonize()
