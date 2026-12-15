"""Historical maritime gazetteer builder, 19th-c. DMS/meridian coordinate parser, and deterministic geocoder.

Authoritative open gazetteer sources (ZERO invented coordinates):
  1. Direct printed Lat/Lon DMS coordinates parsed from 19th-c. lighthouse catalogs, with exact
     historical prime-meridian conversion:
       - Greenwich (0.0 deg)
       - Paris Observatory (+2 deg 20' 14.025" E = +2.3372291667 deg)
       - San Fernando / Cadiz (-6 deg 12' 20" W = -6.2055555556 deg)
       - Ferro / El Hierro (-17 deg 39' 46" W = -17.6627777778 deg)
  2. GeoNames official country dumps (CC BY 4.0) for US, GB, IE, CA, FR, ES, IN filtered to
     maritime, coastal, hydrographic, lighthouse, coast-guard/lifesaving, and populated features.
  3. Wikidata SPARQL (CC0) lighthouses (Q39715) across the target maritime regions.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import unicodedata
import zipfile
from pathlib import Path
from typing import Any

import pandas as pd

from pipeline.archives.config import (
    PROCESSED_ARCHIVES_DIR,
    RAW_ARCHIVES_DIR,
    assert_within_budget,
    build_session,
    ensure_dirs,
    polite_sleep,
    sha256_file,
    to_repo_relative,
    write_json,
)

# Exact historical prime meridian offsets relative to WGS84/Greenwich (degrees East positive)
PRIME_MERIDIAN_OFFSETS_DEG: dict[str, float] = {
    "greenwich": 0.0,
    "paris": 2.0 + 20.0 / 60.0 + 14.025 / 3600.0,  # +2.3372291667 deg E
    "cadiz": -(6.0 + 12.0 / 60.0 + 20.0 / 3600.0),  # -6.2055555556 deg W (San Fernando)
    "san_fernando": -(6.0 + 12.0 / 60.0 + 20.0 / 3600.0),
    "ferro": -(17.0 + 39.0 / 60.0 + 46.0 / 3600.0),
}

# GeoNames feature codes prioritized for 19th-century maritime & coastal geocoding
MARITIME_FEATURE_CODES: set[str] = {
    # Navigation / structures
    "LTHSE", "BCN", "CGLS", "PIER", "WHRF", "BRKW", "JET", "MOLE", "DOCK", "DOCKS", "NVB",
    # Coastal topography / hazards
    "CAPE", "HDLD", "PT", "PTS", "PROM", "SPIT", "PEN", "CLF", "BLF",
    "ISL", "ISLS", "ISLF", "ISLT", "ATOL", "KEY", "KEYS", "CAY", "CAYS",
    "RF", "RFS", "RFSU", "SHOL", "SHOLU", "BAR", "BNK", "BNKU", "RK", "RKS", "RKFL", "LDG", "LDGU", "SCKR",
    "BCH", "BCHS", "CST", "SHOR", "STRN", "SAND",
    # Water bodies / harbors
    "BAY", "BAYS", "COVE", "GULF", "BIGHT", "INLT", "SD", "STRT", "CHN", "CHNM", "CHNN",
    "HBR", "HBRX", "ANCH", "RDST", "ESTY", "MTH", "ENTR", "PASS", "NARR", "LGN", "LK", "STM", "STMM", "PRT",
    # Populated places (coastal towns/ports)
    "PPL", "PPLA", "PPLA2", "PPLA3", "PPLA4", "PPLC", "PPLG", "PPLL", "PPLQ", "PPLS", "PPLX",
    # Historical / localities
    "AREA", "LCTY", "RSTN", "STN", "FT", "MILB",
}

FEATURE_PRIORITY: dict[str, int] = {
    "LTHSE": 100, "CGLS": 98, "BCN": 95,
    "CAPE": 90, "HDLD": 90, "PT": 88, "PTS": 88, "SPIT": 86,
    "RF": 85, "RFS": 85, "SHOL": 85, "SHOLU": 85, "BAR": 84, "BNK": 84, "RK": 83, "RKS": 83,
    "ISL": 82, "ISLS": 82, "ISLT": 80, "KEY": 80, "BCH": 80, "INLT": 80,
    "HBR": 78, "BAY": 76, "COVE": 75, "SD": 75, "STRT": 75, "CHN": 74, "ANCH": 74, "RDST": 74,
    "PPLC": 70, "PPLA": 68, "PPLA2": 66, "PPL": 64, "PPLX": 60, "PPLL": 58,
    "STM": 50, "LK": 50, "LCTY": 45, "AREA": 40,
}

# Historical 19th-century US & Canadian state/province abbreviations -> GeoNames admin1 code
US_STATE_MAP: dict[str, str] = {
    "me": "ME", "maine": "ME", "n h": "NH", "nh": "NH", "new hampshire": "NH",
    "mass": "MA", "ma": "MA", "massachusetts": "MA", "r i": "RI", "ri": "RI", "rhode island": "RI",
    "conn": "CT", "ct": "CT", "connecticut": "CT", "n y": "NY", "ny": "NY", "new york": "NY",
    "n j": "NJ", "nj": "NJ", "new jersey": "NJ", "pa": "PA", "penn": "PA", "pennsylvania": "PA",
    "del": "DE", "de": "DE", "delaware": "DE", "md": "MD", "maryland": "MD",
    "va": "VA", "virginia": "VA", "n c": "NC", "nc": "NC", "north carolina": "NC",
    "s c": "SC", "sc": "SC", "south carolina": "SC", "ga": "GA", "georgia": "GA",
    "fla": "FL", "fl": "FL", "florida": "FL", "ala": "AL", "al": "AL", "alabama": "AL",
    "miss": "MS", "ms": "MS", "mississippi": "MS", "la": "LA", "louisiana": "LA",
    "tex": "TX", "tx": "TX", "texas": "TX",
    "ohio": "OH", "oh": "OH", "mich": "MI", "mi": "MI", "michigan": "MI",
    "ind": "IN", "in": "IN", "indiana": "IN", "ill": "IL", "il": "IL", "illinois": "IL",
    "wis": "WI", "wi": "WI", "wisconsin": "WI", "minn": "MN", "mn": "MN", "minnesota": "MN",
    "cal": "CA", "calif": "CA", "ca": "CA", "california": "CA",
    "oreg": "OR", "ore": "OR", "or": "OR", "oregon": "OR",
    "wash": "WA", "wa": "WA", "w t": "WA", "washington": "WA", "alaska": "AK", "ak": "AK",
    "ky": "KY", "kentucky": "KY",
    "d c": "DC", "dc": "DC", "vt": "VT", "vermont": "VT",
}

# Landlocked US interior states (excluded from fallback Tier-2 maritime geocoding unless explicitly stated).
# Note: KY is intentionally excluded from this set because Louisville (Falls of the Ohio) hosted an official USLSS station.
US_INLAND_ONLY_STATES: set[str] = {
    "AR", "AZ", "CO", "IA", "ID", "KS", "MO", "MT", "ND", "NE", "NM", "NV", "OK", "SD", "UT", "WV", "WY",
}

# 12-district historical USLSS fallback map when a bare district label lacks explicit state codes
USLSS_DISTRICT_FALLBACK_STATES: dict[int, tuple[str, ...]] = {
    1: ("ME", "NH"),
    2: ("MA",),
    3: ("RI", "NY"),
    4: ("NJ",),
    5: ("DE", "MD", "VA"),
    6: ("NC", "VA"),
    7: ("SC", "GA", "FL"),
    8: ("TX", "LA", "MS", "AL", "FL"),
    9: ("NY", "PA", "OH", "KY"),
    10: ("MI", "MN", "WI"),
    11: ("MI", "WI", "IL", "IN"),
    12: ("CA", "OR", "WA"),
    13: ("CA", "OR", "WA"),
}

_ORD_TO_DIST_NUM: dict[str, int] = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6,
    "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10, "eleventh": 11,
    "twelfth": 12, "thirteenth": 13,
}


def _clean_str(val: Any) -> str:
    """Safely convert scalar values to clean strings, turning None/NaN/'nan' into '' (fixes B2)."""
    if val is None:
        return ""
    if isinstance(val, float) and pd.isna(val):
        return ""
    try:
        if pd.isna(val):
            return ""
    except (TypeError, ValueError):
        pass
    s = str(val).strip()
    if s.lower() in ("nan", "none", "null", "<na>"):
        return ""
    return s

CA_PROV_MAP: dict[str, str] = {
    "n s": "07", "ns": "07", "nova scotia": "07",
    "n b": "04", "nb": "04", "new brunswick": "04",
    "p e i": "09", "pei": "09", "prince edward island": "09",
    "que": "10", "pq": "10", "p q": "10", "quebec": "10",
    "ont": "08", "ontario": "08",
    "b c": "02", "bc": "02", "british columbia": "02",
    "nfld": "05", "newfoundland": "05",
    "man": "03", "manitoba": "03",
}

GEONAMES_COUNTRIES = ("US", "GB", "IE", "CA", "FR", "ES", "IN")

# DMS regex supporting 19th-c. OCR variants: 41° 28' 15", 41 28 15 N, 41° 28.5'
RE_DMS = re.compile(
    r"(?P<hemi_pre>[NSEW])?\s*"
    r"(?P<deg>\d{1,3})\s*[°ºo\"”\s]\s*"
    r"(?P<min>\d{1,2})(?:\.(?P<min_dec>\d+))?\s*['’′`\s]?"
    r"(?:\s*(?P<sec>\d{1,2})(?:\.(?P<sec_dec>\d+))?\s*[\"”″']?)?"
    r"\s*(?P<hemi_post>[NSEW])?",
    re.I,
)


def parse_dms_value(
    raw: str,
    axis: str,  # "lat" or "lon"
    default_hemi: str | None = None,
    prime_meridian: str = "greenwich",
) -> float | None:
    """Parse a 19th-century DMS string into WGS84 decimal degrees with meridian conversion."""
    if not raw or not raw.strip():
        return None
    cleaned = raw.replace("O", "0").replace("l", "1") if re.search(r"\d", raw) else raw
    m = RE_DMS.search(cleaned.strip())
    if not m:
        return None
    deg = int(m.group("deg"))
    minute = float(m.group("min") + ("." + m.group("min_dec") if m.group("min_dec") else ""))
    sec = float(m.group("sec") + ("." + m.group("sec_dec") if m.group("sec_dec") else "")) if m.group("sec") else 0.0
    if minute >= 60.0 or sec >= 60.0:
        return None
    val = deg + minute / 60.0 + sec / 3600.0

    hemi = (m.group("hemi_post") or m.group("hemi_pre") or default_hemi or "").upper()
    # Handle French 'Ouest' / uppercase 'O' (ONLY when prime_meridian == 'paris' for bare 'O'; fixes B8)
    if axis == "lon":
        if re.search(r"\bOuest\.?\b", raw, re.I):
            hemi = "W"
        elif prime_meridian.lower() == "paris" and re.search(r"(?:^|[\s'\"”″’])O\.?\s*$", raw.strip()):
            hemi = "W"

    if axis == "lat":
        if val > 90.0:
            return None
        if hemi == "S":
            val = -val
        elif hemi not in ("N", ""):
            return None
        return round(val, 6)
    else:
        if val > 180.0:
            return None
        if hemi == "W":
            val = -val
        elif hemi not in ("E", ""):
            return None
        offset = PRIME_MERIDIAN_OFFSETS_DEG.get(prime_meridian.lower(), 0.0)
        val_wgs = val + offset
        if val_wgs > 180.0:
            val_wgs -= 360.0
        elif val_wgs < -180.0:
            val_wgs += 360.0
        return round(val_wgs, 6)


def normalize_place_name(text: str) -> str:
    """Normalize a 19th-century maritime place/station name for deterministic gazetteer lookup."""
    if not text:
        return ""
    s = unicodedata.normalize("NFKD", text)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    # Expand common 19th-c. maritime abbreviations
    repl = [
        (r"\bpt\.?\b", "point"),
        (r"\bmt\.?\b", "mount"),
        (r"\bst\.?\b", "saint"),
        (r"\bft\.?\b", "fort"),
        (r"\bisl\.?\b", "island"),
        (r"\bid\.?\b", "island"),
        (r"\bhbr\.?\b", "harbor"),
        (r"\bharbour\b", "harbor"),
        (r"\bsta\.?\b", "station"),
        (r"\blight-?house\b", "lighthouse"),
        (r"\blight-?station\b", "light"),
        (r"\blife-?saving\s+station\b", ""),
        # Require French/Spanish prepositions so English names like "Faro Creek" are never stripped (fixes B9)
        (r"\b(?:phare|fanal|feu)\s+(?:de\s+la\s+|de\s+l'|du\s+|des\s+|de\s+|d')", ""),
        (r"\bfaro\s+(?:de\s+las?\s+|de\s+los\s+|del\s+|de\s+)", ""),
    ]
    for pat, sub in repl:
        s = re.sub(pat, sub, s)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def extract_place_and_admin(raw_location: str, country_hint: str) -> tuple[str, str | None, str | None]:
    """Extract clean place phrase, optional admin1 code, and optional distance/bearing prefix."""
    if not raw_location:
        return "", None, None
    s = re.sub(r"\s+", " ", raw_location).strip(" ,.;:-")
    dist_bearing = None
    # Strip leading distance/bearing clauses like "2 miles east of Cape Hatteras, N. C." or "Off Sandy Hook"
    m_dist = re.match(
        r"(?i)^((?:about\s+|near\s+|off\s+|\d+(?:[./]\d+)?\s*(?:miles?|mi\.?|yards?|yds\.?|leagues?|km)\s*(?:northeast|northwest|southeast|southwest|northerly|southerly|easterly|westerly|north|south|east|west|[NSEW]{1,3})\b\s*(?:of|from|by|off)?\s*)+)(.+)$",
        s,
    )
    if m_dist and len(m_dist.group(2).strip()) >= 3:
        dist_bearing = m_dist.group(1).strip()
        s = m_dist.group(2).strip()

    # Detect trailing US state or Canadian province abbreviation (including "coast of <State>")
    admin1 = None
    parts = [p.strip() for p in re.split(r"[,;]", s) if p.strip()]
    if len(parts) >= 2:
        tail_raw = re.sub(r"(?i)^(?:coast\s+of|off\s+the\s+coast\s+of|off|near|state\s+of)\s+", "", parts[-1]).strip()
        tail_norm = re.sub(r"[^a-z\s]", " ", tail_raw.lower())
        tail_norm = re.sub(r"\s+", " ", tail_norm).strip()
        if country_hint in ("US", "US_CA"):
            if tail_norm in US_STATE_MAP:
                admin1 = US_STATE_MAP[tail_norm]
                s = ", ".join(parts[:-1])
        if admin1 is None and country_hint in ("CA", "CA_UK", "US_CA"):
            if tail_norm in CA_PROV_MAP:
                admin1 = CA_PROV_MAP[tail_norm]
                s = ", ".join(parts[:-1])
    if admin1 is None and country_hint in ("US", "US_CA"):
        # Also catch trailing state abbreviation without comma (e.g. "Bar Harbor, Mount Desert Me")
        m_tail_st = re.search(r"\s+(Me|Mass|Conn|Fla|Cal|Calif|Mich|Wis|Minn|Tex|Oreg|Wash|Del|Va|Md|Ga|Ala|Miss|Ind|Ill|Ohio|Maine|Massachusetts|Virginia|Florida|Michigan|Wisconsin|California|Oregon|Washington|New\s+York|New\s+Jersey|Rhode\s+Island|North\s+Carolina|South\s+Carolina|New\s+Hampshire)\.?\s*$", s)
        if m_tail_st:
            tn = re.sub(r"\s+", " ", m_tail_st.group(1).lower()).strip()
            if tn in US_STATE_MAP and m_tail_st.start() >= 4:
                admin1 = US_STATE_MAP[tn]
                s = s[: m_tail_st.start()].strip(" ,.;:-")

    # Remove parenthetical notes
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" ,.;:-")
    return s, admin1, dist_bearing


def build_gazetteer(force_redownload: bool = False, from_cache: bool = False) -> dict[str, Any]:
    """Compile maritime_gazetteer.parquet from GeoNames CC-BY dumps + Wikidata CC0 lighthouses.

    When `from_cache=True`, strictly reads existing cached files under `data/raw/archives/gazetteers/`
    with zero network requests and zero writes to `data/raw/`.
    """
    ensure_dirs()
    gaz_raw_dir = RAW_ARCHIVES_DIR / "gazetteers"
    out_pq = PROCESSED_ARCHIVES_DIR / "geocoded" / "maritime_gazetteer.parquet"
    out_pq.parent.mkdir(parents=True, exist_ok=True)

    session = None if from_cache else build_session(backoff_factor=1.0, total_retries=3)
    records: list[dict[str, Any]] = []
    source_hashes: dict[str, dict[str, Any]] = {}

    # 1. GeoNames country dumps (CC BY 4.0)
    for cc in GEONAMES_COUNTRIES:
        zip_path = gaz_raw_dir / f"geonames_{cc}.zip"
        url = f"https://download.geonames.org/export/dump/{cc}.zip"
        if from_cache:
            if not zip_path.exists() or zip_path.stat().st_size == 0:
                raise FileNotFoundError(f"Missing cached GeoNames dump: {zip_path}")
        elif force_redownload or not zip_path.exists() or zip_path.stat().st_size == 0:
            gaz_raw_dir.mkdir(parents=True, exist_ok=True)
            assert_within_budget(100 * 1024 * 1024)
            print(f"Downloading GeoNames {cc}.zip...", flush=True)
            with session.get(url, stream=True, timeout=120) as r:
                r.raise_for_status()
                tmp = zip_path.with_suffix(".zip.part")
                with tmp.open("wb") as fh:
                    for chunk in r.iter_content(chunk_size=256 * 1024):
                        if chunk:
                            fh.write(chunk)
                tmp.replace(zip_path)
            polite_sleep(0.3)

        source_hashes[f"geonames_{cc}"] = {
            "url": url,
            "path": to_repo_relative(zip_path),
            "size_bytes": zip_path.stat().st_size,
            "sha256": sha256_file(zip_path),
            "license": "CC BY 4.0 (GeoNames)",
        }

        with zipfile.ZipFile(zip_path) as zf:
            txt_name = f"{cc}.txt"
            with zf.open(txt_name) as raw_fh:
                text_fh = io.TextIOWrapper(raw_fh, encoding="utf-8", errors="replace")
                for line in text_fh:
                    cols = line.rstrip("\n").split("\t")
                    if len(cols) < 15:
                        continue
                    fcode = cols[7]
                    if fcode not in MARITIME_FEATURE_CODES:
                        continue
                    try:
                        lat = float(cols[4])
                        lon = float(cols[5])
                    except ValueError:
                        continue
                    pop = int(cols[14]) if cols[14].isdigit() else 0
                    # Keep ALL maritime/coastal/lighthouse features; for inland PPL in huge US/IN dumps keep all named PPLs too (fast in parquet)
                    name = cols[1]
                    asciiname = cols[2] or name
                    norm = normalize_place_name(asciiname)
                    if not norm:
                        continue
                    prio = FEATURE_PRIORITY.get(fcode, 30)
                    if fcode.startswith("PPL") and pop >= 5000:
                        prio += 8
                    records.append(
                        {
                            "gazetteer_id": f"geonames:{cols[0]}",
                            "source": "geonames",
                            "name": name,
                            "norm_name": norm,
                            "country_code": cc,
                            "admin1_code": cols[10],
                            "feature_class": cols[6],
                            "feature_code": fcode,
                            "priority": prio,
                            "population": pop,
                            "lat": round(lat, 6),
                            "lon": round(lon, 6),
                        }
                    )
                    # Also add up to 2 English/historical alternate names for lighthouses & capes
                    if fcode in ("LTHSE", "CGLS", "CAPE", "HDLD", "PT", "ISL", "BAY", "HBR", "SHOL", "RF") and cols[3]:
                        seen_alt = {norm}
                        for alt in cols[3].split(",")[:4]:
                            anorm = normalize_place_name(alt)
                            if anorm and anorm not in seen_alt and len(anorm) >= 4:
                                seen_alt.add(anorm)
                                records.append(
                                    {
                                        "gazetteer_id": f"geonames:{cols[0]}",
                                        "source": "geonames_alt",
                                        "name": alt.strip(),
                                        "norm_name": anorm,
                                        "country_code": cc,
                                        "admin1_code": cols[10],
                                        "feature_class": cols[6],
                                        "feature_code": fcode,
                                        "priority": max(10, prio - 4),
                                        "population": pop,
                                        "lat": round(lat, 6),
                                        "lon": round(lon, 6),
                                    }
                                )

    # 2. Wikidata SPARQL CC0 lighthouses (Q39715)
    wd_path = gaz_raw_dir / "wikidata_lighthouses_q39715.json"
    wd_query = """
    SELECT ?item ?itemLabel ?coord ?countryCode WHERE {
      ?item wdt:P31/wdt:P279* wd:Q39715 ;
            wdt:P625 ?coord .
      OPTIONAL { ?item wdt:P17/wdt:P297 ?countryCode . }
      SERVICE wikibase:label { bd:serviceParam wikibase:language "en,fr,es" . }
    }
    """
    if from_cache:
        if not wd_path.exists() or wd_path.stat().st_size == 0:
            raise FileNotFoundError(f"Missing cached Wikidata Q39715 dump: {wd_path}")
    elif force_redownload or not wd_path.exists() or wd_path.stat().st_size == 0:
        gaz_raw_dir.mkdir(parents=True, exist_ok=True)
        print("Querying Wikidata SPARQL for Q39715 lighthouses (CC0)...", flush=True)
        r = session.get(
            "https://query.wikidata.org/sparql",
            params={"query": wd_query, "format": "json"},
            timeout=90,
        )
        r.raise_for_status()
        wd_path.write_bytes(r.content)

    source_hashes["wikidata_q39715"] = {
        "url": "https://query.wikidata.org/sparql",
        "path": to_repo_relative(wd_path),
        "size_bytes": wd_path.stat().st_size,
        "sha256": sha256_file(wd_path),
        "license": "CC0 (Wikidata)",
    }

    wd_data = json.loads(wd_path.read_text(encoding="utf-8"))
    point_re = re.compile(r"Point\(\s*([-+]?\d+(?:\.\d+)?)\s+([-+]?\d+(?:\.\d+)?)\s*\)", re.I)
    for b in wd_data.get("results", {}).get("bindings", []):
        label = b.get("itemLabel", {}).get("value", "")
        coord_s = b.get("coord", {}).get("value", "")
        m = point_re.search(coord_s)
        if not label or not m or label.startswith("Q"):
            continue
        lon, lat = float(m.group(1)), float(m.group(2))
        qid = b["item"]["value"].rsplit("/", 1)[-1]
        cc = b.get("countryCode", {}).get("value", "")
        norm = normalize_place_name(label)
        if not norm:
            continue
        records.append(
            {
                "gazetteer_id": f"wikidata:{qid}",
                "source": "wikidata_q39715",
                "name": label,
                "norm_name": norm,
                "country_code": cc,
                "admin1_code": "",
                "feature_class": "S",
                "feature_code": "LTHSE",
                "priority": 105,
                "population": 0,
                "lat": round(lat, 6),
                "lon": round(lon, 6),
            }
        )
        # Also add stripped suffix version (e.g. "cape hatteras lighthouse" -> "cape hatteras")
        stripped = re.sub(r"\s+(?:lighthouse|light\s+station|light|phare|faro)$", "", norm).strip()
        if stripped and stripped != norm and len(stripped) >= 4:
            records.append(
                {
                    "gazetteer_id": f"wikidata:{qid}",
                    "source": "wikidata_q39715_stem",
                    "name": label,
                    "norm_name": stripped,
                    "country_code": cc,
                    "admin1_code": "",
                    "feature_class": "S",
                    "feature_code": "LTHSE",
                    "priority": 102,
                    "population": 0,
                    "lat": round(lat, 6),
                    "lon": round(lon, 6),
                }
            )

    gdf = pd.DataFrame(records)
    # Deduplicate keeping highest priority per (norm_name, country_code, admin1_code, gazetteer_id) (fixes B13)
    gdf = gdf.sort_values(by=["priority", "population"], ascending=[False, False])
    n_before_dedup = len(gdf)
    gdf = gdf.drop_duplicates(
        subset=["norm_name", "country_code", "admin1_code", "gazetteer_id"],
        keep="first",
    ).reset_index(drop=True)
    n_dupes_removed = n_before_dedup - len(gdf)
    gdf.to_parquet(out_pq, index=False)

    manifest = {
        "gazetteer_parquet": to_repo_relative(out_pq),
        "gazetteer_sha256": sha256_file(out_pq),
        "total_indexed_entries": len(gdf),
        "duplicates_removed": n_dupes_removed,
        "unique_normalized_names": int(gdf["norm_name"].nunique()),
        "entries_by_source": gdf["source"].value_counts().to_dict(),
        "entries_by_country": gdf["country_code"].value_counts().head(15).to_dict(),
        "raw_sources": source_hashes,
    }
    write_json(PROCESSED_ARCHIVES_DIR / "geocoded" / "gazetteer_manifest.json", manifest)
    return manifest


_FOREIGN_COVERED_COUNTRY_PATTERNS: list[tuple[re.Pattern[str], list[str]]] = [
    (re.compile(r"(?i)\b(?:canada|nova\s+scotia|n\.?\s*s\.?|new\s+brunswick|n\.?\s*b\.?|prince\s+edward|p\.?\s*e\.?\s*i\.?|quebec|ontario|british\s+columbia|b\.?\s*c\.?|newfoundland|cape\s+breton|magdalen\s+islands?|bay\s+of\s+fundy|gulf\s+of\s+s(?:t\.?|aint)\s+lawrence|straits?\s+of\s+canso|labrador)\b"), ["CA"]),
    (re.compile(r"(?i)\b(?:england|fn-?land|scotland|wales|great\s+britain|united\s+kingdom|hebrides|orkney|shetland|isle\s+of\s+(?:wight|man)|cornwall|devon|kent|norfolk|suffolk)\b"), ["GB"]),
    (re.compile(r"(?i)\b(?:ireland|irish\s+coast)\b"), ["IE"]),
    (re.compile(r"(?i)\b(?:france|french\s+coast|brittany|normandy|gironde|mediterranean.*france)\b"), ["FR"]),
    (re.compile(r"(?i)\b(?:spain|spanish\s+coast|balearic|canary\s+islands?|galicia|cadiz)\b"), ["ES"]),
    (re.compile(r"(?i)\b(?:british\s+india|hindostan|bay\s+of\s+bengal|malabar|coromandel|bombay|calcutta|madras)\b"), ["IN"]),
]

_FOREIGN_UNCOVERED_TERRITORY_RE = re.compile(
    r"(?i)\b(?:bahamas|west\s+indies|cuba|jamaica|porto\s+rico|puerto\s+rico|bermuda|mexico|mexican|"
    r"central\s+america|honduras|nicaragua|guatemala|costa\s+rica|panama|colombia|venezuela|guiana|"
    r"brazil|uruguay|argentin|patagonia|falkland|chile|chili|peru|ecuador|south\s+america|"
    r"africa|south\s+africa|cape\s+colony|algoa|congo|madagascar|mauritius|azores|madeira|cape\s+verde|"
    r"australia|tasmania|new\s+zealand|china|japan|east\s+indies|java|sumatra|borneo|macassar|philippine|singapore|ceylon|siam|"
    r"germany|prussia|denmark|norway|sweden|russia|italy|sicily|austria|trieste|greece|turkey|portugal|holland|netherlands|belgium|"
    r"san\s+domingo|santo\s+domingo|hayti|haiti|guadeloupe|martinique|tobago|trinidad|barbados|antigua|turks\s+island|st\.?\s*thomas|curacao|aruba|st\.?\s*kitts|nassau)\b"
)


def infer_foreign_country_filter(place_name: str) -> list[str]:
    """Return covered non-US GeoNames country code(s) for a Table 65/66/67 FOREIGN entry, or [] if uncovered (fixes B9)."""
    s = _clean_str(place_name)
    if not s:
        return []
    if _FOREIGN_UNCOVERED_TERRITORY_RE.search(s):
        return []
    for pat, ccs in _FOREIGN_COVERED_COUNTRY_PATTERNS:
        if pat.search(s):
            return ccs
    return []


class MaritimeGeocoder:
    """Fast in-memory deterministic geocoder backed by maritime_gazetteer.parquet."""

    def __init__(self, gazetteer_parquet: Path) -> None:
        df = pd.read_parquet(gazetteer_parquet)
        # Build lookup dicts:
        # 1) (country, admin1, norm_name) -> list of top rows (up to 5)
        # 2) (country, norm_name) -> list of top rows (up to 8)
        # 3) global lighthouse (norm_name) -> list of top LTHSE/CGLS rows (up to 5)
        self.by_cc_admin: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
        self.by_cc: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self.by_global_lh: dict[str, list[dict[str, Any]]] = {}

        for row in df.to_dict(orient="records"):
            cc = _clean_str(row.get("country_code"))
            adm = _clean_str(row.get("admin1_code"))
            nm = _clean_str(row.get("norm_name"))
            if not nm:
                continue
            if cc and adm:
                k3 = (cc, adm, nm)
                lst3 = self.by_cc_admin.setdefault(k3, [])
                if len(lst3) < 5:
                    lst3.append(row)
            if cc:
                k2 = (cc, nm)
                lst = self.by_cc.setdefault(k2, [])
                if len(lst) < 8:
                    lst.append(row)
            if row["feature_code"] in ("LTHSE", "CGLS"):
                lst_g = self.by_global_lh.setdefault(nm, [])
                if len(lst_g) < 5:
                    lst_g.append(row)

    @staticmethod
    def _candidate_countries(country_hint: str) -> list[str]:
        mapping = {
            "US": ["US"],
            "UK": ["GB", "IE"],
            "UK_IE": ["IE", "GB"],
            "IE": ["IE", "GB"],
            "CA": ["CA"],
            "CA_UK": ["CA", "GB"],
            "US_CA": ["US", "CA"],
            "FR": ["FR"],
            "ES": ["ES"],
            "IN": ["IN"],
            "GLOBAL": ["GB", "US", "FR", "CA", "ES", "IE", "IN"],
            "FOREIGN_NON_US": ["CA", "GB", "IE", "FR", "ES", "IN"],
        }
        return mapping.get(country_hint, [country_hint] if len(country_hint) == 2 else [])

    @staticmethod
    def _parse_admin1_candidates(state_or_admin_hint: str | None) -> list[str]:
        """Parse single-state or multi-state USLSS district hint into canonical admin1 codes (fixes B3)."""
        raw = _clean_str(state_or_admin_hint)
        if not raw:
            return []
        # 1. Explicit parenthesized state list e.g. "District 3 (RI, NY)" or "District 9 (NY, PA, OH, KY)"
        m_paren = re.search(r"\(([^)]+)\)", raw)
        if m_paren:
            found: list[str] = []
            for tok in re.split(r"[,;/]+", m_paren.group(1)):
                t = re.sub(r"[^a-z\s]", " ", tok.lower())
                t = re.sub(r"\s+", " ", t).strip()
                code = US_STATE_MAP.get(t) or CA_PROV_MAP.get(t)
                if code and code not in found:
                    found.append(code)
            if found:
                return found

        # 2. Bare district label e.g. "District 3", "Third District", "District 9"
        m_dnum = re.search(r"(?i)\bdistrict\s+(?:no\.?\s*)?(\d{1,2})\b", raw)
        if m_dnum:
            dnum = int(m_dnum.group(1))
            if dnum in USLSS_DISTRICT_FALLBACK_STATES:
                return list(USLSS_DISTRICT_FALLBACK_STATES[dnum])
        m_dord = re.search(
            r"(?i)\b(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|thirteenth)\s+district\b",
            raw,
        )
        if m_dord:
            dnum = _ORD_TO_DIST_NUM[m_dord.group(1).lower()]
            return list(USLSS_DISTRICT_FALLBACK_STATES[dnum])

        # 3. Comma/slash-separated list of states/provinces or single state
        found_list: list[str] = []
        for seg in re.split(r"[,;/]+", raw):
            sh = re.sub(r"[^a-z\s]", " ", seg.lower())
            sh = re.sub(r"\s+", " ", sh).strip()
            code = US_STATE_MAP.get(sh) or CA_PROV_MAP.get(sh)
            if code and code not in found_list:
                found_list.append(code)
        return found_list

    @staticmethod
    def _name_variants(clean_place: str, is_lighthouse: bool = False) -> list[str]:
        norm = normalize_place_name(clean_place)
        if not norm or len(norm) < 3:
            return []
        variants = [norm]
        # Strip trailing generic words like "station", "bar", "shoals", "beach" as controlled fallback
        for suffix in (" station", " life saving", " harbor", " harbour", " bar", " reef", " shoal", " shoals", " beach", " inlet", " island", " point", " head", " light"):
            if norm.endswith(suffix) and len(norm) - len(suffix) >= 4:
                variants.append(norm[: -len(suffix)].strip())
        if is_lighthouse:
            variants.append(f"{norm} lighthouse")
            variants.append(f"{norm} light")
        # Also if comma-separated sub-clauses exist, try first and last clause
        if "," in clean_place:
            for part in clean_place.split(","):
                pn = normalize_place_name(part)
                if pn and len(pn) >= 4 and pn not in variants:
                    variants.append(pn)
        # If prefix carries vessel-name bleed before a 2-word coastal feature (e.g. "goldsmith burnt island"),
        # also test the final 2 tokens when the last token is a maritime landform
        toks = norm.split()
        if len(toks) >= 3 and toks[-1] in {"island", "point", "cape", "bay", "harbor", "beach", "inlet", "shoal", "shoals", "reef", "bar", "head", "neck", "rock", "rocks", "ledge", "sound", "river", "channel", "bank", "light"}:
            tail2 = " ".join(toks[-2:])
            if len(tail2) >= 6 and tail2 not in variants:
                variants.append(tail2)
        stop_names = {
            "index", "total", "light", "lights", "summary", "table", "continued", "coast", "river", "creek",
            "harbor", "harbour", "beach", "island", "point", "shoal", "shoals", "reef", "bar", "bay",
            "north", "south", "east", "west", "united states", "atlantic", "pacific", "lake", "ocean",
            "sea", "channel", "strait", "sound", "inlet", "cape", "head", "rock", "rocks", "station",
            "district", "nan", "none", "null", "france", "england", "ireland", "spain", "canada", "india",
        }
        return list(dict.fromkeys(v for v in variants if v and v not in stop_names))

    @staticmethod
    def _empty_result(method: str, dist_bearing: str | None = None) -> dict[str, Any]:
        return {
            "lat": None,
            "lon": None,
            "coord_source": None,
            "match_method": method,
            "match_confidence": 0.0,
            "matched_gazetteer_name": None,
            "matched_gazetteer_id": None,
            "matched_feature_code": None,
            "distance_bearing_raw": dist_bearing,
        }

    def geocode(
        self,
        raw_location: str | None,
        country_hint: str,
        state_or_admin_hint: str | None = None,
        is_lighthouse: bool = False,
        explicit_countries: list[str] | None = None,
    ) -> dict[str, Any]:
        """Deterministically geocode a place string; returns unmatched/unmatched_ambiguous rather than guessing."""
        raw_loc = _clean_str(raw_location)
        if not raw_loc:
            return self._empty_result("unmatched_empty")

        clean_place, parsed_admin, dist_bearing = extract_place_and_admin(raw_loc, country_hint)
        # Explicit state printed inside the location itself strictly overrides carried-over district hints (fixes B3)
        if parsed_admin:
            admin1_candidates = [parsed_admin]
        else:
            admin1_candidates = self._parse_admin1_candidates(state_or_admin_hint)

        countries = explicit_countries if explicit_countries is not None else self._candidate_countries(country_hint)
        if not countries:
            return self._empty_result("unmatched_out_of_gazetteer_coverage", dist_bearing)

        variants = self._name_variants(clean_place, is_lighthouse=is_lighthouse)
        if not variants:
            return self._empty_result("unmatched_empty", dist_bearing)

        saw_ambiguous = False

        # Tier 1: Exact country + single-state OR multi-state USLSS district match (fixes B3)
        if admin1_candidates:
            for cc in countries:
                for vi, var in enumerate(variants):
                    cand_hits: list[dict[str, Any]] = []
                    for adm in admin1_candidates:
                        cand_hits.extend(self.by_cc_admin.get((cc, adm, var), []))
                    if not cand_hits:
                        continue
                    cand_hits.sort(key=lambda h: (int(h["priority"]), int(h["population"])), reverse=True)
                    best = cand_hits[0]
                    distinct_places = len({(round(h["lat"], 1), round(h["lon"], 1)) for h in cand_hits})
                    distinct_states = {str(h["admin1_code"]) for h in cand_hits}

                    if len(admin1_candidates) == 1:
                        conf = (0.96 if vi == 0 else 0.86) - (0.06 if distinct_places > 1 else 0.0)
                        return {
                            "lat": best["lat"],
                            "lon": best["lon"],
                            "coord_source": best["source"],
                            "match_method": "exact_country_admin1" if vi == 0 else "variant_country_admin1",
                            "match_confidence": round(conf, 3),
                            "matched_gazetteer_name": best["name"],
                            "matched_gazetteer_id": best["gazetteer_id"],
                            "matched_feature_code": best["feature_code"],
                            "distance_bearing_raw": dist_bearing,
                        }

                    # Multi-state district: accept if all hits are in one state/place, or if top port/lighthouse clearly dominates
                    if len(distinct_states) == 1 or distinct_places == 1:
                        conf = (0.94 if vi == 0 else 0.84) - (0.06 if distinct_places > 1 else 0.0)
                        return {
                            "lat": best["lat"],
                            "lon": best["lon"],
                            "coord_source": best["source"],
                            "match_method": "exact_country_admin1" if vi == 0 else "variant_country_admin1",
                            "match_confidence": round(conf, 3),
                            "matched_gazetteer_name": best["name"],
                            "matched_gazetteer_id": best["gazetteer_id"],
                            "matched_feature_code": best["feature_code"],
                            "distance_bearing_raw": dist_bearing,
                        }

                    other_state_hits = [h for h in cand_hits[1:] if str(h["admin1_code"]) != str(best["admin1_code"])]
                    other_max_prio = max(int(h["priority"]) for h in other_state_hits)
                    other_max_pop = max(int(h["population"]) for h in other_state_hits)
                    best_is_unique_lh = best["feature_code"] in ("LTHSE", "CGLS") and all(
                        h["feature_code"] not in ("LTHSE", "CGLS") for h in other_state_hits
                    )
                    best_is_dominant_port = (
                        int(best["priority"]) >= other_max_prio + 8
                        and int(best["population"]) >= max(10000, 10 * max(1, other_max_pop))
                    )
                    if best_is_unique_lh or best_is_dominant_port:
                        conf = 0.90 if vi == 0 else 0.80
                        return {
                            "lat": best["lat"],
                            "lon": best["lon"],
                            "coord_source": best["source"],
                            "match_method": "exact_country_admin1" if vi == 0 else "variant_country_admin1",
                            "match_confidence": conf,
                            "matched_gazetteer_name": best["name"],
                            "matched_gazetteer_id": best["gazetteer_id"],
                            "matched_feature_code": best["feature_code"],
                            "distance_bearing_raw": dist_bearing,
                        }
                    saw_ambiguous = True

            # Strict containment: when state/district is known, NEVER fall through to unrelated states (prevents Blue Point -> AR, Long Island -> NC, Miller -> SD)
            return self._empty_result("unmatched_ambiguous" if saw_ambiguous else "unmatched", dist_bearing)

        # Tier 2: Country-scoped match ONLY when no admin1/district hint exists; strictly reject multi-region homonyms for ALL vi >= 0 (fixes B3)
        for cc in countries:
            for vi, var in enumerate(variants):
                hits = self.by_cc.get((cc, var))
                if not hits:
                    continue
                if cc == "US" and not is_lighthouse:
                    hits = [h for h in hits if str(h.get("admin1_code") or "") not in US_INLAND_ONLY_STATES]
                    if not hits:
                        continue
                best = hits[0]
                distinct_places = len({(round(h["lat"], 1), round(h["lon"], 1)) for h in hits})
                if distinct_places > 1:
                    lh_hits = [h for h in hits if h["feature_code"] in ("LTHSE", "CGLS")]
                    distinct_lh_places = len({(round(h["lat"], 1), round(h["lon"], 1)) for h in lh_hits})
                    if best["feature_code"] in ("LTHSE", "CGLS") and distinct_lh_places == 1:
                        pass
                    else:
                        saw_ambiguous = True
                        continue
                conf = 0.90 if vi == 0 else 0.78
                return {
                    "lat": best["lat"],
                    "lon": best["lon"],
                    "coord_source": best["source"],
                    "match_method": "exact_country_maritime" if vi == 0 else "variant_country_maritime",
                    "match_confidence": round(conf, 3),
                    "matched_gazetteer_name": best["name"],
                    "matched_gazetteer_id": best["gazetteer_id"],
                    "matched_feature_code": best["feature_code"],
                    "distance_bearing_raw": dist_bearing,
                }

        # Tier 3: Global lighthouse match (only for lighthouse catalogs like Findlay 1861; require unambiguous match)
        if is_lighthouse or country_hint == "GLOBAL":
            for vi, var in enumerate(variants[:2]):
                hits = self.by_global_lh.get(var)
                if hits:
                    distinct_places = len({(round(h["lat"], 1), round(h["lon"], 1)) for h in hits})
                    if distinct_places > 1:
                        saw_ambiguous = True
                        continue
                    best = hits[0]
                    return {
                        "lat": best["lat"],
                        "lon": best["lon"],
                        "coord_source": best["source"],
                        "match_method": "global_lighthouse_exact" if vi == 0 else "global_lighthouse_variant",
                        "match_confidence": 0.85 if vi == 0 else 0.72,
                        "matched_gazetteer_name": best["name"],
                        "matched_gazetteer_id": best["gazetteer_id"],
                        "matched_feature_code": best["feature_code"],
                        "distance_bearing_raw": dist_bearing,
                    }

        return self._empty_result("unmatched_ambiguous" if saw_ambiguous else "unmatched", dist_bearing)


def run_geocode_extracted(from_cache: bool = True) -> dict[str, Any]:
    """Geocode all extracted casualty and lighthouse/Fresnel tables using printed coords + maritime gazetteer."""
    ensure_dirs()
    gaz_pq = PROCESSED_ARCHIVES_DIR / "geocoded" / "maritime_gazetteer.parquet"
    if not gaz_pq.exists():
        build_gazetteer(from_cache=from_cache)
    geocoder = MaritimeGeocoder(gaz_pq)

    ext_dir = PROCESSED_ARCHIVES_DIR / "extracted"
    out_dir = PROCESSED_ARCHIVES_DIR / "geocoded"
    summary: dict[str, Any] = {}

    # 1. Geocode casualty records (prefer printed lat/lon when present, e.g. India Waters register)
    cas_pq = ext_dir / "casualties_extracted.parquet"
    if cas_pq.exists():
        cdf = pd.read_parquet(cas_pq)
        geo_rows = []
        for row in cdf.to_dict(orient="records"):
            plat = row.get("printed_lat_wgs84")
            plon = row.get("printed_lon_wgs84")
            if pd.notna(plat) and pd.notna(plon):
                geo_rows.append(
                    {
                        "lat": round(float(plat), 6),
                        "lon": round(float(plon), 6),
                        "coord_source": "printed_table_dms_greenwich",
                        "match_method": "printed_table_dms",
                        "match_confidence": 0.99,
                        "matched_gazetteer_name": _clean_str(row.get("location_or_station")) or None,
                        "matched_gazetteer_id": None,
                        "matched_feature_code": "WRECK_POS",
                        "distance_bearing_raw": None,
                    }
                )
                continue
            loc = _clean_str(row.get("location_or_station"))
            cc = _clean_str(row.get("country")) or "US"
            st = _clean_str(row.get("state_or_district"))
            res = geocoder.geocode(loc, country_hint=cc, state_or_admin_hint=st, is_lighthouse=False)
            geo_rows.append(res)
        gdf_add = pd.DataFrame(geo_rows)
        out_cdf = pd.concat([cdf.reset_index(drop=True), gdf_add], axis=1)
        out_cas_pq = out_dir / "casualties_geocoded.parquet"
        out_cdf.to_parquet(out_cas_pq, index=False)

        n_tot = len(out_cdf)
        n_with_loc = int((out_cdf["location_or_station"].fillna("").str.len() >= 3).sum())
        n_geo = int(out_cdf["lat"].notna().sum())
        by_series = (
            out_cdf.groupby("series")
            .agg(
                rows=("lat", "size"),
                with_location=("location_or_station", lambda s: int((s.fillna("").str.len() >= 3).sum())),
                geocoded=("lat", lambda s: int(s.notna().sum())),
                mean_conf=("match_confidence", lambda s: round(float(s[s > 0].mean()), 3) if (s > 0).any() else 0.0),
            )
            .reset_index()
            .to_dict(orient="records")
        )
        summary["casualties"] = {
            "path": to_repo_relative(out_cas_pq),
            "sha256": sha256_file(out_cas_pq),
            "total_rows": n_tot,
            "rows_with_location_field": n_with_loc,
            "rows_geocoded": n_geo,
            "geocode_rate_all": round(n_geo / max(1, n_tot), 4),
            "geocode_rate_given_location": round(n_geo / max(1, n_with_loc), 4),
            "by_method": out_cdf["match_method"].value_counts().to_dict(),
            "by_series": by_series,
        }

    # 2. Geocode lighthouse / Fresnel records (prefer printed table lat/lon first, then gazetteer)
    lh_pq = ext_dir / "lighthouses_fresnel_extracted.parquet"
    if lh_pq.exists():
        ldf = pd.read_parquet(lh_pq)
        geo_rows = []
        for row in ldf.to_dict(orient="records"):
            plat = row.get("printed_lat_wgs84")
            plon = row.get("printed_lon_wgs84")
            if pd.notna(plat) and pd.notna(plon):
                geo_rows.append(
                    {
                        "lat": round(float(plat), 6),
                        "lon": round(float(plon), 6),
                        "coord_source": f"printed_table_dms_{_clean_str(row.get('prime_meridian')) or 'greenwich'}",
                        "match_method": "printed_table_dms",
                        "match_confidence": 0.99,
                        "matched_gazetteer_name": _clean_str(row.get("station_name")) or None,
                        "matched_gazetteer_id": None,
                        "matched_feature_code": "LTHSE",
                        "distance_bearing_raw": None,
                    }
                )
            else:
                st_name = _clean_str(row.get("station_name"))
                cc = _clean_str(row.get("country")) or "GLOBAL"
                adm = _clean_str(row.get("state_or_region"))
                geo_rows.append(geocoder.geocode(st_name, country_hint=cc, state_or_admin_hint=adm, is_lighthouse=True))

        gdf_add = pd.DataFrame(geo_rows)
        out_ldf = pd.concat([ldf.reset_index(drop=True), gdf_add], axis=1)
        out_lh_pq = out_dir / "lighthouses_fresnel_geocoded.parquet"
        out_ldf.to_parquet(out_lh_pq, index=False)

        n_tot = len(out_ldf)
        n_geo = int(out_ldf["lat"].notna().sum())
        n_dms = int((out_ldf["match_method"] == "printed_table_dms").sum())
        by_series = (
            out_ldf.groupby("series")
            .agg(
                rows=("lat", "size"),
                printed_dms=("match_method", lambda s: int((s == "printed_table_dms").sum())),
                gazetteer_matched=("match_method", lambda s: int((~s.isin(["printed_table_dms", "unmatched", "unmatched_empty", "unmatched_ambiguous", "unmatched_out_of_gazetteer_coverage"])).sum())),
                geocoded_total=("lat", lambda s: int(s.notna().sum())),
            )
            .reset_index()
            .to_dict(orient="records")
        )
        summary["lighthouses_fresnel"] = {
            "path": to_repo_relative(out_lh_pq),
            "sha256": sha256_file(out_lh_pq),
            "total_rows": n_tot,
            "rows_geocoded": n_geo,
            "rows_from_printed_dms": n_dms,
            "rows_from_gazetteer": n_geo - n_dms,
            "geocode_rate": round(n_geo / max(1, n_tot), 4),
            "by_method": out_ldf["match_method"].value_counts().to_dict(),
            "by_series": by_series,
        }

    # 3. Geocode USLSS Table 65 10-year coastal stranding hazard register
    t65_pq = ext_dir / "table65_us_stranding_places.parquet"
    if t65_pq.exists():
        tdf = pd.read_parquet(t65_pq)
        geo_rows = []
        for row in tdf.to_dict(orient="records"):
            pname = _clean_str(row.get("place_name"))
            csec = _clean_str(row.get("coast_section")) or "ATLANTIC_GULF"
            if csec == "FOREIGN":
                # Restrict FOREIGN places strictly to covered non-US countries; never fall back into US (fixes B9)
                ccs = infer_foreign_country_filter(pname)
                geo_rows.append(
                    geocoder.geocode(
                        pname,
                        country_hint="FOREIGN_NON_US",
                        state_or_admin_hint=None,
                        is_lighthouse=False,
                        explicit_countries=ccs,
                    )
                )
            else:
                geo_rows.append(geocoder.geocode(pname, country_hint="US", state_or_admin_hint=None, is_lighthouse=False))
        gdf_add = pd.DataFrame(geo_rows)
        out_tdf = pd.concat([tdf.reset_index(drop=True), gdf_add], axis=1)
        out_t65_pq = out_dir / "table65_us_stranding_places_geocoded.parquet"
        out_tdf.to_parquet(out_t65_pq, index=False)

        n_tot = len(out_tdf)
        n_geo = int(out_tdf["lat"].notna().sum())
        by_coast = (
            out_tdf.groupby("coast_section")
            .agg(
                rows=("lat", "size"),
                geocoded=("lat", lambda s: int(s.notna().sum())),
                mean_conf=("match_confidence", lambda s: round(float(s[s > 0].mean()), 3) if (s > 0).any() else 0.0),
            )
            .reset_index()
            .to_dict(orient="records")
        )
        summary["table65_us_stranding_places"] = {
            "path": to_repo_relative(out_t65_pq),
            "sha256": sha256_file(out_t65_pq),
            "total_rows": n_tot,
            "rows_geocoded": n_geo,
            "geocode_rate": round(n_geo / max(1, n_tot), 4),
            "by_method": out_tdf["match_method"].value_counts().to_dict(),
            "by_coast_section": by_coast,
        }

    sum_path = out_dir / "geocoding_summary.json"
    summary["summary_sha256"] = write_json(sum_path, summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Build maritime gazetteer and geocode extracted 19th-c. archive tables.")
    parser.add_argument("--build-gazetteer-only", action="store_true", help="Only build maritime_gazetteer.parquet.")
    parser.add_argument("--from-cache", action="store_true", help="Offline mode: read only cached raw gazetteer files without network calls.")
    parser.add_argument("--force-redownload", action="store_true", help="Re-download raw GeoNames/Wikidata dumps.")
    args = parser.parse_args()
    if args.build_gazetteer_only:
        res = build_gazetteer(force_redownload=args.force_redownload, from_cache=args.from_cache)
    else:
        res = run_geocode_extracted(from_cache=args.from_cache)
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
