"""Open local Irish/NI maritime gazetteer builder + GSHHG full-res coastline index.

Zero external downloads, zero source duplication, zero OSM/Wikimedia/Wikipedia/Wikidata/UKHO:
  1. Primary base: data/processed/archives/geocoded/maritime_gazetteer.parquet filtered strictly to
     source IN ('geonames', 'geonames_alt') and country_code IN ('IE', 'GB') [CC BY 4.0, GeoNames].
     Wikidata rows (wikidata_q39715*) are explicitly excluded.
  2. Metadata enrichment from the exact same upstream local GeoNames dumps
     (data/raw/archives/gazetteers/geonames_IE.zip, geonames_GB.zip [CC BY 4.0]):
       - official county admin2_code
       - full English/historical/Irish alternate names for Irish/NI features
       - coastal hydrographic/tidal/rock features omitted from maritime_gazetteer (e.g. FLTT, DCKY, coastal HLL)
  3. Secondary authoritative maritime aids: data/processed/lights.parquet filtered strictly to
     source == 'nga' and region containing 'IRELAND' [US Public Domain, NGA List of Lights Pub. 114].
  4. Coastline geometry: data/raw/coast/gshhg-shp-2.3.7.zip (GSHHS_f_L1) [LGPLv3 / Open],
     strictly filtered to the Island of Ireland + Irish islands, projected to EPSG:2157 (ITM).
"""

from __future__ import annotations

import io
import math
import re
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import pyproj
from shapely.geometry import Point
from shapely.ops import unary_union
from shapely.prepared import prep
import shapely

from pipeline.irish_places.config import (
    ALLOWED_COASTAL_RELIEF_CODES,
    ALLOWED_COASTAL_SETTLEMENT_CODES,
    ALLOWED_MARITIME_HYDRO_CODES,
    ALLOWED_TIDAL_RIVER_CODES,
    FEATURE_BASE_EXTENT_M,
    FEATURE_PRIORITY,
    GB_NIR_ADMIN2_TO_COUNTY,
    GEONAMES_GB_ZIP,
    GEONAMES_IE_ZIP,
    GSHHG_ZIP_PATH,
    IE_ADMIN2_TO_COUNTY,
    MARITIME_GAZETTEER_PATH,
    MAX_COAST_OFFSHORE_FEATURE_KM,
    MAX_COAST_ONLAND_HILL_ROCK_KM,
    MAX_COAST_ONLAND_MARITIME_KM,
    MAX_COAST_ONLAND_PPL_MAJOR_KM,
    MAX_COAST_ONLAND_PPL_MINOR_KM,
    NAMED_FEATURE_EXTENT_OVERRIDES_M,
    NGA_LIGHTS_PATH,
    PROCESSED_OUT_DIR,
    RAW_OUT_DIR,
    ensure_dirs,
    sha256_file,
    to_repo_relative,
    write_json,
)

# Normalized historical Irish spelling / orthographic variants mapped transparently to canonical gazetteer forms.
# Every target MUST resolve to an existing open gazetteer entry (zero invented coordinates!).
ORTHOGRAPHIC_STEM_EQUIVALENTS: dict[str, str] = {
    "north bull": "north bull island",
    "tusker rock": "tuskar rock",
    "tusker": "tuskar rock",
    "tuskar": "tuskar rock",
    "tacumshane": "tacumshin lake",
    "tachumshane": "tacumshin lake",
    "ballyteigue": "ballyteige bay",
    "ballyteigue bay": "ballyteige bay",
    "ballyteigue burrow": "ballyteige burrow",
    "ballyteigue lough": "ballyteige lough",
    "broadhaven": "broadhaven bay",
    "broad haven": "broadhaven bay",
    "sheephaven": "sheep haven",
    "sheephaven bay": "sheep haven",
    "malbay": "mal bay",
    "berehaven": "bear haven",
    "bere island": "bear island",
    "saltees": "saltee islands",
    "blaskets": "blasket islands",
    "skelligs": "skellig islands",
    "hook tower": "hook head",
    "hook lighthouse": "hook head",
    "arklow banks": "arklow bank",
    "blackwater banks": "blackwater bank",
    "kish": "kish bank",
    "codling": "codling bank",
    "lucifer bank": "lucifer shoals",
    "lucifer": "lucifer shoals",
    "lucifer shoal": "lucifer shoals",
    "glassgorman bank": "glassgorman banks",
    "glassgorman": "glassgorman banks",
    "coningbeg": "coningbeg rock",
    "coningmore": "coningmore rocks",
    "barrels rock": "barrels rocks",
    "barrels": "barrels rocks",
    "fastnet": "fastnet rock",
    "daunt rock": "daunt rock",
    "daunts rock": "daunt rock",
    "lambay": "lambay island",
    "dursey": "dursey island",
    "valentia": "valentia island",
    "valencia": "valentia island",
    "rutland": "rutland island",
    "mulroy": "mulroy bay",
    "copeland": "copeland island",
    "copelands": "copeland island",
    "rathlin o birne": "rathlin obirne island",
    "rathlin obirne": "rathlin obirne island",
    "baginbun": "baginbun head",
    "keeragh": "keeragh islands",
    "magilligan": "magilligan point",
    "sheeps head": "sheeps head",
    "poor head": "power head",
    "rossbehy": "rossbeigh",
    "dun laogaire": "dun laoghaire",
    "kingstown": "dun laoghaire",
    "kingstown harbor": "dun laoghaire harbor",
    "queenstown": "cobh",
    "queenstown harbor": "cork harbor",
    "clogher head": "clogherhead",
    "clogher": "clogherhead",
    "calf rock": "the calf",
    "bull rock": "the bull rock",
    "pigeon house": "pigeon house harbor",
    "roches point": "roches point",
    "roche point": "roches point",
    "carnsore": "carnsore point",
    "mizen": "mizen head",
    "loop": "loop head",
    "slyne": "slyne head",
    "galley": "galley head",
    "old head": "old head of kinsale",
    "baily": "baily lighthouse",
    "baily light": "baily lighthouse",
    "bailey lighthouse": "baily lighthouse",
    "bailey": "baily lighthouse",
    "poolbeg": "poolbeg lighthouse",
    "poolbeg light": "poolbeg lighthouse",
    "inishowen": "inishowen head",
    "aranmore": "aranmore",
    "arranmore": "aranmore",
    "aran": "aran islands",
    "arran": "aran islands",
    "skellig": "skellig islands",
    "blasket": "blasket islands",
    "tory": "tory island",
    "achill": "achill island",
    "sherkin": "sherkin island",
    "whiddy": "whiddy island",
    "rockabill": "rockabill",
    "muglins": "muglins",
    "maidens": "the maidens",
    "ranghley": "raghly",
    "skull": "schull",
    "howth head": "howth head",
    "wicklow head": "wicklow head",
    "bray head": "bray head",
    "cahore": "cahore point",
    "helvick": "helvick head",
    "ballyheigue": "ballyheige",
    "ballyheigue bay": "ballyheige bay",
    "connigbeg": "coningbeg rock",
    "coningbeg lightship": "coningbeg light vessel historical",
    "connigbeg lightship": "coningbeg light vessel historical",
    "lucifer lightship": "lucifer shoals light vessel historical",
    "daunt rock lightship": "daunt rock light vessel historical",
    "daunt lightship": "daunt rock light vessel historical",
    "kish lightship": "kish bank light vessel",
    "kish bank lightship": "kish bank light vessel",
    "codling lightship": "codling bank light vessel",
    "codling bank lightship": "codling bank light vessel",
    "barrels lightship": "barrels light vessel historical",
    "south arklow lightship": "south arklow light vessel historical",
    "s arklow lightship": "south arklow light vessel historical",
    "arklow lightship": "arklow bank",
    "arklow light vessel": "arklow bank",
    "arklow bank lightship": "arklow bank",
    "arklow bank light vessel": "arklow bank",
}

_COASTAL_RELIEF_CUE_RE = re.compile(
    r"\b(?:rock|rocks|head|point|cliff|cliffs|island|isle|cape|promontory|peninsula|stack|crag|torr|ben|bray|howth|bull|calf|cow|skellig|blasket)\b",
    re.I,
)


def normalize_toponym(text: str) -> str:
    """Deterministic ASCII-folded normalization for Irish maritime place names."""
    if not text:
        return ""
    s = unicodedata.normalize("NFKD", str(text))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    # Preserve possessives cleanly without creating dangling 's' tokens ("Sheep's Head" -> "sheeps head", "Roche's" -> "roches", "O'Birne" -> "obirne")
    s = s.replace("’", "'").replace("‘", "'").replace("`", "'")
    s = re.sub(r"([A-Za-z])'([A-Za-z])", r"\1\2", s)
    s = s.lower()
    repl = [
        (r"\bharbour\b", "harbor"),
        (r"\bhbr\.?\b", "harbor"),
        (r"\bst\.?\b", "saint"),
        (r"\bpt\.?\b", "point"),
        (r"\bhd\.?\b", "head"),
        (r"\bisl\.?\b", "island"),
        (r"\bis\.?\b", "island"),
        (r"\bmt\.?\b", "mount"),
        (r"\bft\.?\b", "fort"),
        (r"\blt\.?\s*ho\.?\b", "lighthouse"),
        (r"\blight-?house\b", "lighthouse"),
        (r"\blight-?ship\b", "lightship"),
        (r"\blight-?vessel\b", "light vessel"),
        (r"\b(?:the)\s+", "the "),
    ]
    for pat, sub in repl:
        s = re.sub(pat, sub, s)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def is_in_island_of_ireland_waters(lat: float, lon: float) -> bool:
    """Return True iff point lies in the Island of Ireland / Irish coastal waters (excluding GB mainland, Scotland, Wales, IoM)."""
    if not (50.8 <= lat <= 55.58 and -11.1 <= lon <= -5.20):
        return False
    # Exclude Scottish islands & Kintyre in the NE corner (North Channel midline):
    # Rathlin Island is at (55.30, -6.20), Fair Head (55.22, -6.15), Torr Head (55.20, -6.06),
    # Maidens (54.93, -5.73), Copeland (54.68, -5.53), Donaghadee (54.64, -5.54), St John's Point Down (54.23, -5.66).
    # Mull of Kintyre is (55.31, -5.80), Sanda (55.28, -5.58), Islay (55.65, -6.2), Isle of Man (54.2, -4.6), Wales (51.8, -5.3).
    if lat > 55.48:  # North of Inishtrahull (55.44) -> excludes Islay/Jura
        return False
    # Diagonal separating Rathlin/Antrim from Kintyre/Sanda/Galloway
    if lat > 55.15 and lon > -5.92:
        return False
    if lat > 54.85 and lon > -5.58:
        return False
    # Exclude Wales Pembrokeshire & Bardsey in SE corner (Tuskar Rock is at lon -6.21, Arklow Bank -5.93, Kish -5.92, Codling -5.74)
    if lat < 53.5 and lon > -5.50:
        return False
    return True


@dataclass
class IrelandCoastline:
    """Full-resolution GSHHG v2.3.7 Island of Ireland shoreline in EPSG:2157 (Irish Transverse Mercator)."""

    land_m: Any
    coast_m: Any
    prep_land: Any
    to_itm: pyproj.Transformer
    to_wgs: pyproj.Transformer
    polygon_count: int

    def point_metrics(self, lat: float, lon: float) -> tuple[bool, float]:
        """Return (is_on_land, unsigned_dist_to_ocean_coast_km)."""
        x, y = self.to_itm.transform(lon, lat)
        pt = Point(x, y)
        on_land = bool(self.prep_land.contains(pt))
        dist_km = float(pt.distance(self.coast_m)) / 1000.0
        return on_land, dist_km

    def batch_metrics(self, lats: np.ndarray, lons: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Vectorized (is_on_land, unsigned_dist_to_ocean_coast_km) using shapely 2 array ops."""
        xs, ys = self.to_itm.transform(lons, lats)
        pts = shapely.points(xs, ys)
        on_land = shapely.contains(self.land_m, pts)
        dist_km = shapely.distance(pts, self.coast_m) / 1000.0
        return on_land, dist_km


def load_ireland_coastline() -> IrelandCoastline:
    """Load GSHHS_f_L1 Island of Ireland + Irish offshore islands from local GSHHG zip."""
    gdf = gpd.read_file(
        f"zip://{GSHHG_ZIP_PATH}!GSHHS_shp/f/GSHHS_f_L1.shp",
        bbox=(-11.0, 51.0, -5.2, 55.6),
    )
    # Exclude Great Britain mainland (maxx > -4.5) and Scottish islands (Islay/Arran/Sanda)
    keep_rows = []
    for geom in gdf.geometry:
        minx, miny, maxx, maxy = geom.bounds
        if maxx > -5.30:  # GB mainland, Isle of Man, Wales, Arran
            continue
        cx = 0.5 * (minx + maxx)
        cy = 0.5 * (miny + maxy)
        if not is_in_island_of_ireland_waters(cy, cx):
            continue
        keep_rows.append(geom)

    land_wgs = unary_union(keep_rows)
    to_itm = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:2157", always_xy=True)
    to_wgs = pyproj.Transformer.from_crs("EPSG:2157", "EPSG:4326", always_xy=True)

    def _proj_coords(coords: np.ndarray) -> np.ndarray:
        x, y = to_itm.transform(coords[:, 0], coords[:, 1])
        return np.column_stack([x, y])

    land_m = shapely.transform(land_wgs, _proj_coords)
    coast_m = land_m.boundary
    return IrelandCoastline(
        land_m=land_m,
        coast_m=coast_m,
        prep_land=prep(land_m),
        to_itm=to_itm,
        to_wgs=to_wgs,
        polygon_count=len(keep_rows),
    )


def _infer_nir_county(admin2_code: str, lat: float, lon: float) -> str:
    if admin2_code in GB_NIR_ADMIN2_TO_COUNTY:
        return GB_NIR_ADMIN2_TO_COUNTY[admin2_code]
    if admin2_code == "N09000004":  # Causeway Coast & Glens
        return "antrim" if lon >= -6.65 else "derry"
    if admin2_code in ("N09000003", "N09000007"):  # Belfast / Lisburn
        return "antrim" if lat >= 54.59 else "down"
    return ""


def _parse_nga_irish_entries(coast: IrelandCoastline) -> list[dict[str, Any]]:
    """Extract clean named Irish/NI maritime aids from local NGA Pub 114 (Public Domain)."""
    lights = pd.read_parquet(NGA_LIGHTS_PATH)
    nga = lights[
        (lights["source"] == "nga")
        & (lights["region"].fillna("").str.contains("IRELAND", case=False))
        & (lights["lat"].notna())
        & (lights["lon"].notna())
    ].copy()
    # Deduplicate by source_id (multiple light sectors share the same tower/aid)
    nga = nga.drop_duplicates(subset=["source_id"], keep="first")

    entries: list[dict[str, Any]] = []
    generic_skip_re = re.compile(
        r"^(?:racon|rear|front|e\.?\s*side|w\.?\s*side|n\.?\s*side|s\.?\s*side|pier|jetty|breakwater|wharf|quay|head|elbow|inner|outer|no\.?\s*\d+|buoy|beacon|light|range|approach|entrance|sector|dolphin|pile)",
        re.I,
    )
    for row in nga.to_dict(orient="records"):
        lat = float(row["lat"])
        lon = float(row["lon"])
        if not is_in_island_of_ireland_waters(lat, lon):
            continue
        raw_name = str(row.get("name") or "").replace("\n", " ").strip()
        raw_loc = str(row.get("locality") or "").replace("\n", " ").strip().rstrip(":")
        if raw_loc.lower() in ("nan", "none"):
            raw_loc = ""
        clean_name = re.sub(r"^-+", "", raw_name).strip(" .")
        if not clean_name or clean_name.upper() == "RACON":
            continue

        # Take primary leading clause before comma or range descriptor
        primary_clause = re.split(r",|;", clean_name)[0].strip(" .")
        primary_clause = re.sub(r"\s+(?:Range|Aviation\s+Light)$", "", primary_clause, flags=re.I).strip()

        candidate_specs: list[tuple[str, str, int]] = []  # (name, fcode, prio)
        fcode_base = "BCN" if re.search(r"\b(?:buoy|pile|beacon|lightship|light\s+vessel)\b", clean_name, re.I) else "LTHSE"
        explicit_geo_suffix_re = re.compile(
            r"\b(?:rock|rocks|point|head|island|islands|isle|bank|shoal|shoals|reef|reefs|bar|pier|quay|breakwater|harbor|harbour|bay|lough|sound|channel|spit|lighthouse|light|buoy|beacon|pile|fort|castle)\b",
            re.I,
        )
        minor_harbour_aid_re = re.compile(
            r"\b(?:pier|quay|wharf|jetty|breakwater|dock|basin|berth|corner|slip|slipway|dolphin|buoy|pile|range)\b",
            re.I,
        )
        if primary_clause and not generic_skip_re.match(primary_clause) and len(primary_clause) >= 4:
            if not re.search(r"\b\d+\s*(?:meters?|km|miles?)\b", primary_clause, re.I):
                is_minor_aid = bool(minor_harbour_aid_re.search(clean_name))
                # Only synthesize "<Name> Lighthouse" / "<Name> Light" for real standalone lighthouses/rock/headland lights,
                # NEVER for pier-head / quay / breakwater / dockyard lights (fixes Carlingford W. pier vs Haulbowline!).
                if not is_minor_aid and not re.search(r"\b(?:lighthouse|light|beacon|bank)\b", primary_clause, re.I):
                    candidate_specs.append((f"{primary_clause} Lighthouse", fcode_base, FEATURE_PRIORITY.get(fcode_base, 95)))
                    candidate_specs.append((f"{primary_clause} Light", fcode_base, FEATURE_PRIORITY.get(fcode_base, 95) - 1))
                elif is_minor_aid and re.search(r"\bpier\b", clean_name, re.I) and not re.search(r"\bpier\b", primary_clause, re.I):
                    candidate_specs.append((f"{primary_clause} Pier", "PIER", FEATURE_PRIORITY.get("PIER", 92)))
                elif is_minor_aid and re.search(r"\bbreakwater\b", clean_name, re.I) and not re.search(r"\bbreakwater\b", primary_clause, re.I):
                    candidate_specs.append((f"{primary_clause} Breakwater", "BRKW", FEATURE_PRIORITY.get("BRKW", 92)))
                # Index the bare primary clause ONLY if it is a named hydrographic/coastal landmark (not a bare town name like "Youghal" or "Blackrock"),
                # or for iconic light-only names like Baily / Poolbeg / Rockabill / Inishtrahull / Aranmore / Fastnet / Tuskar
                bare_lower = primary_clause.lower()
                iconic_light_only = bare_lower in {"baily", "poolbeg", "rockabill", "inishtrahull", "aranmore", "fastnet", "tuskar"}
                if (explicit_geo_suffix_re.search(primary_clause) and not (is_minor_aid and bare_lower not in {"greenore pier", "rosslare pier"})) or iconic_light_only:
                    bare_prio = FEATURE_PRIORITY.get(fcode_base, 95) if re.search(r"\b(?:lighthouse|light|buoy|beacon|pile|pier|quay|breakwater)\b", primary_clause, re.I) or iconic_light_only else 63
                    candidate_specs.append((primary_clause, fcode_base, bare_prio))
                elif re.search(r"\bpier\b", primary_clause, re.I):
                    candidate_specs.append((primary_clause, "PIER", FEATURE_PRIORITY.get("PIER", 92)))
                # If locality is explicit (e.g., CARLINGFORD LOUGH: -Haulbowline), index locality-qualified form too
                if raw_loc and len(raw_loc.split()) <= 3 and primary_clause.lower() not in raw_loc.lower() and not is_minor_aid:
                    loc_clean = re.sub(r"\s*\([^)]*\)", "", raw_loc).strip().title()
                    if loc_clean:
                        candidate_specs.append((f"{loc_clean} {primary_clause}", fcode_base, 94))

        # Explicit locality-qualified harbour entrance / bar aids (honest BAR extent = 1800 m!)
        if raw_loc:
            loc_title = re.sub(r"\s*\([^)]*\)", "", raw_loc).strip().title()
            if re.search(r"\b(?:harbor|harbour)\s+entrance\b", raw_loc, re.I):
                candidate_specs.append((loc_title, "ENTR", FEATURE_PRIORITY.get("ENTR", 88)))
                m_bar = re.match(r"^([A-Za-z\s]+?)\s+harbou?r\s+entrance$", loc_title, re.I)
                if m_bar:
                    candidate_specs.append((f"{m_bar.group(1).strip()} Bar", "BAR", FEATURE_PRIORITY.get("BAR", 88)))
            if re.search(r"\bpier\b", clean_name, re.I) and not re.search(r"\bharbou?r\b", raw_loc, re.I):
                if len(loc_title.split()) <= 2:
                    candidate_specs.append((f"{loc_title} Pier", "PIER", FEATURE_PRIORITY.get("PIER", 92)))
            if "dundalk pile" in clean_name.lower():
                candidate_specs.append(("Dundalk Bar", "BAR", FEATURE_PRIORITY.get("BAR", 88)))
                candidate_specs.append(("Dundalk Lighthouse", "LTHSE", FEATURE_PRIORITY.get("LTHSE", 100)))

        if not candidate_specs:
            continue

        seen_local: set[str] = set()
        for cname, fcode, prio in candidate_specs:
            norm = normalize_toponym(cname)
            if not norm or len(norm) < 4 or norm in seen_local:
                continue
            seen_local.add(norm)
            entries.append({
                "gazetteer_id": f"nga:{row['source_id']}",
                "source": "nga_pub114_lights",
                "license": "US Public Domain (NGA List of Lights Pub. 114)",
                "name": cname,
                "norm_name": norm,
                "country_code": "IE",
                "admin1_code": "",
                "admin2_code": "",
                "county": "",
                "feature_class": "H" if fcode in ("BAR", "ENTR") else "S",
                "feature_code": fcode,
                "priority": prio,
                "population": 0,
                "lat": round(lat, 6),
                "lon": round(lon, 6),
                "in_maritime_gazetteer_base": False,
            })
    return entries


def build_irish_maritime_gazetteer() -> tuple[pd.DataFrame, IrelandCoastline, dict[str, Any]]:
    """Build and persist the open local IE/NI maritime gazetteer with GSHHG coastal metrics and counties."""
    ensure_dirs()
    coast = load_ireland_coastline()

    # 1. Verify and read base maritime_gazetteer.parquet (strictly excluding Wikidata!)
    mg = pd.read_parquet(MARITIME_GAZETTEER_PATH)
    mg_gn = mg[
        (mg["country_code"].isin(["IE", "GB"]))
        & (mg["source"].isin(["geonames", "geonames_alt"]))
    ].copy()
    base_geoname_ids: set[str] = set(mg_gn["gazetteer_id"].astype(str))
    excluded_wikidata_rows = int(
        mg[(mg["country_code"].isin(["IE", "GB"])) & (~mg["source"].isin(["geonames", "geonames_alt"]))].shape[0]
    )

    # 2. Enrich from the exact same upstream local GeoNames CC BY 4.0 zips (admin2_code, full alt names, coastal features)
    gn_cols = [
        "geonameid", "name", "asciiname", "alternatenames", "lat", "lon",
        "feature_class", "feature_code", "country_code", "cc2", "admin1_code",
        "admin2_code", "admin3_code", "admin4_code", "population", "elevation",
        "dem", "timezone", "modification_date",
    ]
    raw_rows: list[dict[str, Any]] = []
    for cc, zpath in [("IE", GEONAMES_IE_ZIP), ("GB", GEONAMES_GB_ZIP)]:
        with zipfile.ZipFile(zpath) as zf:
            with zf.open(f"{cc}.txt") as fh:
                df_raw = pd.read_csv(
                    io.TextIOWrapper(fh, encoding="utf-8", errors="replace"),
                    sep="\t", header=None, names=gn_cols, dtype=str, keep_default_na=False,
                )
        df_raw["lat_f"] = pd.to_numeric(df_raw["lat"], errors="coerce")
        df_raw["lon_f"] = pd.to_numeric(df_raw["lon"], errors="coerce")
        df_raw = df_raw[df_raw["lat_f"].notna() & df_raw["lon_f"].notna()]

        # Strict Island of Ireland marine scope; exclude administrative area centroids (feature_class == 'A')
        df_raw = df_raw[df_raw["feature_class"] != "A"]
        mask_ie_waters = [
            is_in_island_of_ireland_waters(float(la), float(lo))
            for la, lo in zip(df_raw["lat_f"].to_numpy(), df_raw["lon_f"].to_numpy())
        ]
        df_raw = df_raw[mask_ie_waters].copy()

        # Restrict to genuine maritime/hydrographic/coastal-settlement/coastal-relief/tidal-river feature codes
        allowed_all = (
            ALLOWED_MARITIME_HYDRO_CODES
            | ALLOWED_COASTAL_SETTLEMENT_CODES
            | ALLOWED_COASTAL_RELIEF_CODES
            | ALLOWED_TIDAL_RIVER_CODES
        )
        df_raw = df_raw[df_raw["feature_code"].isin(allowed_all)].copy()
        if cc == "GB":
            # Keep only Northern Ireland and IE/GB border features (exclude Scottish/Welsh stray features)
            df_raw = df_raw[df_raw["admin1_code"].isin(["NIR", "00", ""])].copy()

        for row in df_raw.to_dict(orient="records"):
            lat = float(row["lat_f"])
            lon = float(row["lon_f"])
            fcode = row["feature_code"]
            name = row["name"]
            asciiname = row["asciiname"] or name
            if fcode in ALLOWED_COASTAL_RELIEF_CODES and not _COASTAL_RELIEF_CUE_RE.search(f"{name} {asciiname}"):
                continue
            gid = f"geonames:{row['geonameid']}"
            in_base = gid in base_geoname_ids
            pop = int(row["population"]) if str(row["population"]).isdigit() else 0
            adm2 = row["admin2_code"]
            if cc == "IE":
                county = IE_ADMIN2_TO_COUNTY.get(adm2, "")
            else:
                county = _infer_nir_county(adm2, lat, lon)
            prio = FEATURE_PRIORITY.get(fcode, 45)
            if fcode.startswith("PPL") and pop >= 5000:
                prio += 6

            # Primary name (and ascii name if distinct after normalization)
            seen_norms: set[str] = set()
            for cand_name, is_alt in [(name, False), (asciiname, False)]:
                nn = normalize_toponym(cand_name)
                if not nn or nn in seen_norms:
                    continue
                seen_norms.add(nn)
                raw_rows.append({
                    "gazetteer_id": gid,
                    "source": "geonames_maritime_gazetteer" if in_base else "geonames_ie_gb_enrichment",
                    "license": "CC-BY-4.0 (GeoNames)",
                    "name": cand_name,
                    "norm_name": nn,
                    "country_code": cc,
                    "admin1_code": row["admin1_code"],
                    "admin2_code": adm2,
                    "county": county,
                    "feature_class": row["feature_class"],
                    "feature_code": fcode,
                    "priority": prio,
                    "population": pop,
                    "lat": round(lat, 6),
                    "lon": round(lon, 6),
                    "in_maritime_gazetteer_base": in_base,
                })

            # Alternate names (Latin-script English/Irish/historical variants only)
            alts = row["alternatenames"]
            if alts:
                for alt in alts.split(","):
                    alt_s = alt.strip()
                    if not alt_s or len(alt_s) < 3:
                        continue
                    # Skip non-Latin script alternates (Cyrillic/Greek/Arabic/CJK)
                    if not re.search(r"[A-Za-z]", alt_s):
                        continue
                    if any(ord(ch) > 0x024F for ch in alt_s if ch.isalpha()):
                        continue
                    an = normalize_toponym(alt_s)
                    if not an or len(an) < 3 or an in seen_norms:
                        continue
                    seen_norms.add(an)
                    raw_rows.append({
                        "gazetteer_id": gid,
                        "source": "geonames_maritime_gazetteer_alt" if in_base else "geonames_ie_gb_enrichment_alt",
                        "license": "CC-BY-4.0 (GeoNames)",
                        "name": alt_s,
                        "norm_name": an,
                        "country_code": cc,
                        "admin1_code": row["admin1_code"],
                        "admin2_code": adm2,
                        "county": county,
                        "feature_class": row["feature_class"],
                        "feature_code": fcode,
                        "priority": max(20, prio - 3),
                        "population": pop,
                        "lat": round(lat, 6),
                        "lon": round(lon, 6),
                        "in_maritime_gazetteer_base": in_base,
                    })

    # 3. Append NGA Pub 114 Ireland maritime lights (US Public Domain)
    nga_rows = _parse_nga_irish_entries(coast)
    all_rows = raw_rows + nga_rows
    gdf = pd.DataFrame(all_rows)

    # 4. Compute GSHHS_f_L1 ocean coastline distance for unique coordinates (fast vectorized!)
    unique_coords = gdf[["lat", "lon"]].drop_duplicates().reset_index(drop=True)
    on_land, dist_km = coast.batch_metrics(
        unique_coords["lat"].to_numpy(dtype=float),
        unique_coords["lon"].to_numpy(dtype=float),
    )
    unique_coords["on_land_gshhg"] = on_land
    unique_coords["dist_to_ocean_coast_km"] = np.round(dist_km, 3)
    gdf = gdf.merge(unique_coords, on=["lat", "lon"], how="left")

    # 5. Apply strict coastal/maritime physical eligibility filter (eliminates deep inland homonyms like Dungarvan Kilkenny or Youghal Tipperary!)
    def _is_coastal_eligible(df_in: pd.DataFrame) -> pd.Series:
        on_l = df_in["on_land_gshhg"].to_numpy(dtype=bool)
        d_km = df_in["dist_to_ocean_coast_km"].to_numpy(dtype=float)
        fc = df_in["feature_code"].to_numpy()
        pop = df_in["population"].to_numpy(dtype=int)

        elig = np.zeros(len(df_in), dtype=bool)
        # Offshore features
        elig |= (~on_l) & (d_km <= MAX_COAST_OFFSHORE_FEATURE_KM)
        # On-land hydrographic / maritime / coastal landforms
        is_mar = np.isin(fc, list(ALLOWED_MARITIME_HYDRO_CODES))
        elig |= on_l & is_mar & (d_km <= MAX_COAST_ONLAND_MARITIME_KM)
        # On-land tidal rivers
        is_riv = np.isin(fc, list(ALLOWED_TIDAL_RIVER_CODES))
        elig |= on_l & is_riv & (d_km <= MAX_COAST_ONLAND_PPL_MAJOR_KM)
        # On-land coastal settlements / forts / castles
        is_set = np.isin(fc, list(ALLOWED_COASTAL_SETTLEMENT_CODES))
        is_major_ppl = np.isin(fc, ["PPLC", "PPLA", "PPLA2"]) | (pop >= 5000)
        elig |= on_l & is_set & is_major_ppl & (d_km <= MAX_COAST_ONLAND_PPL_MAJOR_KM)
        elig |= on_l & is_set & (~is_major_ppl) & (d_km <= MAX_COAST_ONLAND_PPL_MINOR_KM)
        # On-land coastal rocks/headland hills (HLL/MT)
        is_rel = np.isin(fc, list(ALLOWED_COASTAL_RELIEF_CODES))
        elig |= on_l & is_rel & (d_km <= MAX_COAST_ONLAND_HILL_ROCK_KM)
        return pd.Series(elig, index=df_in.index)

    gdf["is_coastal_eligible"] = _is_coastal_eligible(gdf)

    # 6. Compute nearby_counties (within 15 km) & fill missing county for offshore/border/NGA entries using nearest county-tagged coastal anchor
    county_anchors = gdf[
        (gdf["county"] != "") & (gdf["is_coastal_eligible"]) & (gdf["gazetteer_id"].str.startswith("geonames:"))
    ][["lat", "lon", "county"]].drop_duplicates().reset_index(drop=True)
    ax, ay = coast.to_itm.transform(county_anchors["lon"].to_numpy(), county_anchors["lat"].to_numpy())
    anchor_xy = np.column_stack([ax, ay])
    anchor_counties = county_anchors["county"].to_numpy()

    # For each unique (lat, lon) in gdf, find nearest county and all counties within 15 km (border bays/banks!)
    ux, uy = coast.to_itm.transform(unique_coords["lon"].to_numpy(), unique_coords["lat"].to_numpy())
    uxy = np.column_stack([ux, uy])
    # Chunked pairwise distance to keep memory tiny
    nearest_county_list: list[str] = []
    nearby_counties_list: list[str] = []
    chunk_size = 1024
    for start in range(0, len(uxy), chunk_size):
        sub = uxy[start : start + chunk_size]
        # Squared Euclidean distance in ITM meters
        d2 = np.sum((sub[:, None, :] - anchor_xy[None, :, :]) ** 2, axis=2)
        min_idx = np.argmin(d2, axis=1)
        min_d = np.sqrt(d2[np.arange(len(sub)), min_idx])
        within_10km = d2 <= (10_000.0 ** 2)
        for i in range(len(sub)):
            nc = str(anchor_counties[min_idx[i]]) if min_d[i] <= 30_000.0 else ""
            nearest_county_list.append(nc)
            near_set = sorted(set(anchor_counties[within_10km[i]].tolist()))
            if nc and nc not in near_set:
                near_set.append(nc)
                near_set.sort()
            nearby_counties_list.append("|".join(near_set))

    unique_coords["nearest_county_inferred"] = nearest_county_list
    unique_coords["nearby_counties_10km"] = nearby_counties_list
    gdf = gdf.merge(
        unique_coords[["lat", "lon", "nearest_county_inferred", "nearby_counties_10km"]],
        on=["lat", "lon"],
        how="left",
    )
    # Use official GeoNames admin2 county where present; otherwise nearest coastal county for offshore/border/NGA features
    gdf["county_effective"] = np.where(gdf["county"] != "", gdf["county"], gdf["nearest_county_inferred"])
    # Ensure official county is always included in nearby_counties_10km
    def _merge_counties(c_eff: str, c_near: str) -> str:
        s = set(x for x in str(c_near).split("|") if x)
        if c_eff:
            s.add(c_eff)
        return "|".join(sorted(s))

    gdf["valid_counties"] = [
        _merge_counties(ce, cn) for ce, cn in zip(gdf["county_effective"], gdf["nearby_counties_10km"])
    ]

    # 7. Attach honest intrinsic spatial extent (meters)
    def _extent_m(norm_name: str, fcode: str) -> float:
        if norm_name in NAMED_FEATURE_EXTENT_OVERRIDES_M:
            return NAMED_FEATURE_EXTENT_OVERRIDES_M[norm_name]
        return FEATURE_BASE_EXTENT_M.get(fcode, 2500.0)

    gdf["feature_extent_m"] = [
        _extent_m(nm, fc) for nm, fc in zip(gdf["norm_name"], gdf["feature_code"])
    ]

    # 8. Deduplicate keeping highest priority per (norm_name, gazetteer_id)
    gdf = gdf.sort_values(
        by=["is_coastal_eligible", "priority", "population", "in_maritime_gazetteer_base"],
        ascending=[False, False, False, False],
    )
    gdf = gdf.drop_duplicates(subset=["norm_name", "gazetteer_id"], keep="first").reset_index(drop=True)

    # Persist gazetteer parquet + read-only provenance manifest
    gaz_out = PROCESSED_OUT_DIR / "irish_gazetteer_ie_ni.parquet"
    gdf.to_parquet(gaz_out, index=False)

    source_manifest = {
        "policy": {
            "zero_osm": True,
            "zero_wikimedia_wikipedia_wikidata": True,
            "zero_ukho": True,
            "zero_external_per_record_geocoding_api": True,
            "zero_source_duplication": True,
            "wikidata_rows_excluded_from_maritime_gazetteer": excluded_wikidata_rows,
        },
        "upstream_local_inputs_read_only": {
            "maritime_gazetteer": {
                "path": to_repo_relative(MARITIME_GAZETTEER_PATH),
                "sha256": sha256_file(MARITIME_GAZETTEER_PATH),
                "license": "CC-BY-4.0 (GeoNames subset only; Wikidata Q39715 rows strictly excluded)",
            },
            "geonames_IE": {
                "path": to_repo_relative(GEONAMES_IE_ZIP),
                "sha256": sha256_file(GEONAMES_IE_ZIP),
                "license": "CC-BY-4.0 (GeoNames — same upstream dump as maritime_gazetteer, read-only for admin2_code/alts/coastal features)",
            },
            "geonames_GB": {
                "path": to_repo_relative(GEONAMES_GB_ZIP),
                "sha256": sha256_file(GEONAMES_GB_ZIP),
                "license": "CC-BY-4.0 (GeoNames — same upstream dump as maritime_gazetteer, NIR/border loughs only)",
            },
            "nga_pub114_lights": {
                "path": to_repo_relative(NGA_LIGHTS_PATH),
                "sha256": sha256_file(NGA_LIGHTS_PATH),
                "license": "US Public Domain (NGA List of Lights Pub. 114, filtered to source=='nga' and Ireland regions)",
            },
            "gshhg_coastline": {
                "path": to_repo_relative(GSHHG_ZIP_PATH),
                "sha256": sha256_file(GSHHG_ZIP_PATH),
                "license": "LGPLv3 / Open (NOAA/SOEST GSHHG v2.3.7 GSHHS_f_L1)",
            },
        },
        "built_gazetteer_summary": {
            "path": to_repo_relative(gaz_out),
            "sha256": sha256_file(gaz_out),
            "total_rows": int(len(gdf)),
            "coastal_eligible_rows": int(gdf["is_coastal_eligible"].sum()),
            "inland_non_eligible_rows": int((~gdf["is_coastal_eligible"]).sum()),
            "unique_gazetteer_ids": int(gdf["gazetteer_id"].nunique()),
            "unique_norm_names_coastal": int(gdf[gdf["is_coastal_eligible"]]["norm_name"].nunique()),
            "rows_by_source": gdf["source"].value_counts().to_dict(),
            "rows_by_license": gdf["license"].value_counts().to_dict(),
            "gshhg_ireland_polygons": coast.polygon_count,
        },
    }
    write_json(RAW_OUT_DIR / "source_manifest.json", source_manifest)
    return gdf, coast, source_manifest


if __name__ == "__main__":
    gdf, coast, manifest = build_irish_maritime_gazetteer()
    print(f"Built Irish maritime gazetteer: {len(gdf)} rows ({gdf['is_coastal_eligible'].sum()} coastal eligible)")
    print("By source:", manifest["built_gazetteer_summary"]["rows_by_source"])
    print("By license:", manifest["built_gazetteer_summary"]["rows_by_license"])
