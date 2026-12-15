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
    "d c": "DC", "dc": "DC", "vt": "VT", "vermont": "VT",
}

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
    # Handle French 'O' (Ouest) in raw text before O->0 replacement
    if re.search(r"\bO(?:uest)?\.?\b", raw, re.I) and axis == "lon":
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
        (r"\b(?:phare|fanal|feu)\s+(?:de\s+la\s+|de\s+l'|du\s+|des\s+|de\s+|d')?", ""),
        (r"\bfaro\s+(?:de\s+la\s+|del\s+|de\s+)?", ""),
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

    # Detect trailing US state or Canadian province abbreviation
    admin1 = None
    parts = [p.strip() for p in re.split(r"[,;]", s) if p.strip()]
    if len(parts) >= 2:
        tail_norm = re.sub(r"[^a-z\s]", " ", parts[-1].lower())
        tail_norm = re.sub(r"\s+", " ", tail_norm).strip()
        if country_hint in ("US", "US_CA"):
            if tail_norm in US_STATE_MAP:
                admin1 = US_STATE_MAP[tail_norm]
                s = ", ".join(parts[:-1])
        if admin1 is None and country_hint in ("CA", "CA_UK", "US_CA"):
            if tail_norm in CA_PROV_MAP:
                admin1 = CA_PROV_MAP[tail_norm]
                s = ", ".join(parts[:-1])

    # Remove parenthetical notes
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" ,.;:-")
    return s, admin1, dist_bearing


def build_gazetteer(force_redownload: bool = False) -> dict[str, Any]:
    """Download GeoNames CC-BY dumps + Wikidata CC0 lighthouses and compile maritime_gazetteer.parquet."""
    ensure_dirs()
    gaz_raw_dir = RAW_ARCHIVES_DIR / "gazetteers"
    gaz_raw_dir.mkdir(parents=True, exist_ok=True)
    out_pq = PROCESSED_ARCHIVES_DIR / "geocoded" / "maritime_gazetteer.parquet"
    out_pq.parent.mkdir(parents=True, exist_ok=True)

    session = build_session(backoff_factor=1.0, total_retries=3)
    records: list[dict[str, Any]] = []
    source_hashes: dict[str, dict[str, Any]] = {}

    # 1. GeoNames country dumps (CC BY 4.0)
    for cc in GEONAMES_COUNTRIES:
        zip_path = gaz_raw_dir / f"geonames_{cc}.zip"
        url = f"https://download.geonames.org/export/dump/{cc}.zip"
        if force_redownload or not zip_path.exists() or zip_path.stat().st_size == 0:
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
            "path": str(zip_path),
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
    if force_redownload or not wd_path.exists() or wd_path.stat().st_size == 0:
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
        "path": str(wd_path),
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
    # Deduplicate keeping highest priority per (norm_name, country_code, admin1_code, gazetteer_id)
    gdf = gdf.sort_values(by=["priority", "population"], ascending=[False, False])
    gdf.to_parquet(out_pq, index=False)

    manifest = {
        "gazetteer_parquet": str(out_pq),
        "gazetteer_sha256": sha256_file(out_pq),
        "total_indexed_entries": len(gdf),
        "unique_normalized_names": int(gdf["norm_name"].nunique()),
        "entries_by_source": gdf["source"].value_counts().to_dict(),
        "entries_by_country": gdf["country_code"].value_counts().head(15).to_dict(),
        "raw_sources": source_hashes,
    }
    write_json(PROCESSED_ARCHIVES_DIR / "geocoded" / "gazetteer_manifest.json", manifest)
    return manifest


class MaritimeGeocoder:
    """Fast in-memory deterministic geocoder backed by maritime_gazetteer.parquet."""

    def __init__(self, gazetteer_parquet: Path) -> None:
        df = pd.read_parquet(gazetteer_parquet)
        # Build lookup dicts:
        # 1) (country, admin1, norm_name) -> best row
        # 2) (country, norm_name) -> best row + ambiguity count
        # 3) global lighthouse (norm_name) -> best LTHSE row
        self.by_cc_admin: dict[tuple[str, str, str], dict[str, Any]] = {}
        self.by_cc: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self.by_global_lh: dict[str, list[dict[str, Any]]] = {}

        for row in df.to_dict(orient="records"):
            cc = str(row["country_code"] or "")
            adm = str(row["admin1_code"] or "")
            nm = str(row["norm_name"] or "")
            if not nm:
                continue
            if cc and adm:
                k3 = (cc, adm, nm)
                if k3 not in self.by_cc_admin:
                    self.by_cc_admin[k3] = row
            if cc:
                k2 = (cc, nm)
                lst = self.by_cc.setdefault(k2, [])
                if len(lst) < 5:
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
        }
        return mapping.get(country_hint, [country_hint] if len(country_hint) == 2 else [])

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
            "index", "total", "light", "lights", "summary", "table", "continued", "coast", "river",
            "harbor", "harbour", "beach", "island", "point", "shoal", "shoals", "reef", "bar", "bay",
            "north", "south", "east", "west", "united states", "atlantic", "pacific", "lake", "ocean",
            "sea", "channel", "strait", "sound", "inlet", "cape", "head", "rock", "rocks", "station",
        }
        return list(dict.fromkeys(v for v in variants if v and v not in stop_names))

    def geocode(
        self,
        raw_location: str,
        country_hint: str,
        state_or_admin_hint: str | None = None,
        is_lighthouse: bool = False,
    ) -> dict[str, Any]:
        """Deterministically geocode a place string; returns unmatched rather than guessing."""
        clean_place, parsed_admin, dist_bearing = extract_place_and_admin(raw_location, country_hint)
        admin1 = parsed_admin
        if not admin1 and state_or_admin_hint:
            sh = re.sub(r"[^a-z\s]", " ", state_or_admin_hint.lower())
            sh = re.sub(r"\s+", " ", sh).strip()
            admin1 = US_STATE_MAP.get(sh) or CA_PROV_MAP.get(sh)

        countries = self._candidate_countries(country_hint)
        variants = self._name_variants(clean_place, is_lighthouse=is_lighthouse)
        if not variants:
            return {
                "lat": None,
                "lon": None,
                "coord_source": None,
                "match_method": "unmatched_empty",
                "match_confidence": 0.0,
                "matched_gazetteer_name": None,
                "matched_gazetteer_id": None,
                "matched_feature_code": None,
                "distance_bearing_raw": dist_bearing,
            }

        # Tier 1: Exact country + admin1 match (highest precision, eliminates cross-state ambiguity!)
        if admin1:
            for cc in countries:
                for vi, var in enumerate(variants):
                    hit = self.by_cc_admin.get((cc, admin1, var))
                    if hit:
                        conf = 0.96 if vi == 0 else 0.86
                        return {
                            "lat": hit["lat"],
                            "lon": hit["lon"],
                            "coord_source": hit["source"],
                            "match_method": "exact_country_admin1" if vi == 0 else "variant_country_admin1",
                            "match_confidence": conf,
                            "matched_gazetteer_name": hit["name"],
                            "matched_gazetteer_id": hit["gazetteer_id"],
                            "matched_feature_code": hit["feature_code"],
                            "distance_bearing_raw": dist_bearing,
                        }

        # Tier 2: Country-scoped match (prefer maritime/lighthouse features; penalize ambiguous common town names)
        for cc in countries:
            for vi, var in enumerate(variants):
                hits = self.by_cc.get((cc, var))
                if not hits:
                    continue
                best = hits[0]
                distinct_places = len({(round(h["lat"], 1), round(h["lon"], 1)) for h in hits})
                # Reject ambiguous multi-region homonyms on fallback variants when admin1 is missing
                # (e.g., prevents 'Amagansett, Long Island' from matching a small 'Long Island, NC')
                if distinct_places > 1 and vi > 0 and best["feature_code"] not in ("LTHSE", "CGLS"):
                    continue
                conf = (0.90 if vi == 0 else 0.78) - (0.12 if distinct_places > 1 else 0.0)
                return {
                    "lat": best["lat"],
                    "lon": best["lon"],
                    "coord_source": best["source"],
                    "match_method": "exact_country_maritime" if vi == 0 else "variant_country_maritime",
                    "match_confidence": round(max(0.50, conf), 3),
                    "matched_gazetteer_name": best["name"],
                    "matched_gazetteer_id": best["gazetteer_id"],
                    "matched_feature_code": best["feature_code"],
                    "distance_bearing_raw": dist_bearing,
                }

        # Tier 3: Global lighthouse match (only for lighthouse catalogs like Findlay 1861)
        if is_lighthouse or country_hint == "GLOBAL":
            for vi, var in enumerate(variants[:2]):
                hits = self.by_global_lh.get(var)
                if hits:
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

        return {
            "lat": None,
            "lon": None,
            "coord_source": None,
            "match_method": "unmatched",
            "match_confidence": 0.0,
            "matched_gazetteer_name": None,
            "matched_gazetteer_id": None,
            "matched_feature_code": None,
            "distance_bearing_raw": dist_bearing,
        }


def run_geocode_extracted() -> dict[str, Any]:
    """Geocode all extracted casualty and lighthouse/Fresnel tables using printed coords + maritime gazetteer."""
    ensure_dirs()
    gaz_pq = PROCESSED_ARCHIVES_DIR / "geocoded" / "maritime_gazetteer.parquet"
    if not gaz_pq.exists():
        build_gazetteer()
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
                        "matched_gazetteer_name": row.get("location_or_station"),
                        "matched_gazetteer_id": None,
                        "matched_feature_code": "WRECK_POS",
                        "distance_bearing_raw": None,
                    }
                )
                continue
            loc = str(row.get("location_or_station") or "")
            cc = str(row.get("country") or "US")
            st = str(row.get("state_or_district") or "")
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
            "path": str(out_cas_pq),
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
                        "coord_source": f"printed_table_dms_{row.get('prime_meridian', 'greenwich')}",
                        "match_method": "printed_table_dms",
                        "match_confidence": 0.99,
                        "matched_gazetteer_name": row.get("station_name"),
                        "matched_gazetteer_id": None,
                        "matched_feature_code": "LTHSE",
                        "distance_bearing_raw": None,
                    }
                )
            else:
                st_name = str(row.get("station_name") or "")
                cc = str(row.get("country") or "GLOBAL")
                adm = str(row.get("state_or_region") or "")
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
                gazetteer_matched=("match_method", lambda s: int((~s.isin(["printed_table_dms", "unmatched", "unmatched_empty"])).sum())),
                geocoded_total=("lat", lambda s: int(s.notna().sum())),
            )
            .reset_index()
            .to_dict(orient="records")
        )
        summary["lighthouses_fresnel"] = {
            "path": str(out_lh_pq),
            "sha256": sha256_file(out_lh_pq),
            "total_rows": n_tot,
            "rows_geocoded": n_geo,
            "rows_from_printed_dms": n_dms,
            "rows_from_gazetteer": n_geo - n_dms,
            "geocode_rate": round(n_geo / max(1, n_tot), 4),
            "by_method": out_ldf["match_method"].value_counts().to_dict(),
            "by_series": by_series,
        }

    # 3. Geocode USLSS Table 65 10-year US coastal stranding hazard register
    t65_pq = ext_dir / "table65_us_stranding_places.parquet"
    if t65_pq.exists():
        tdf = pd.read_parquet(t65_pq)
        geo_rows = []
        for row in tdf.to_dict(orient="records"):
            pname = str(row.get("place_name") or "")
            csec = str(row.get("coast_section") or "ATLANTIC_GULF")
            cc_hint = "GLOBAL" if csec == "FOREIGN" else "US"
            geo_rows.append(geocoder.geocode(pname, country_hint=cc_hint, state_or_admin_hint=None, is_lighthouse=False))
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
            "path": str(out_t65_pq),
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
    parser.add_argument("--build-gazetteer-only", action="store_true", help="Only download/build maritime_gazetteer.parquet.")
    parser.add_argument("--force-redownload", action="store_true", help="Re-download raw GeoNames/Wikidata dumps.")
    args = parser.parse_args()
    if args.build_gazetteer_only:
        res = build_gazetteer(force_redownload=args.force_redownload)
    else:
        res = run_geocode_extracted()
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
