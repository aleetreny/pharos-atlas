"""Deterministic normalizer for the unseen holdout AtoN reserve.

Reads strictly from data/raw/holdout_aids/ and NEVER touches release files,
predictions, model weights, NGA, OSM, Wikimedia/Wikidata, or ARLHS.
Preserves original classes, explicit support vs. function semantics, per-row
license/URL/SHA-256 provenance, and performs ZERO inference from height or range.
"""

from __future__ import annotations

import json
import math
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd

from pipeline.holdout_aids.common import (
    ALLOWED_LICENSE_TIERS,
    ALLOWED_STATION_TYPES,
    DISK_BUDGET_BYTES,
    EXCLUDED_COUNTRIES,
    OUT_DIR,
    OUTPUT_COLUMNS,
    RAW_DIR,
    decode_ee_nma_micro_minutes,
    dir_bytes,
    relpath,
    sha256_file,
    utc_now_iso,
    write_json,
)
from pipeline.holdout_aids.fetch import SOURCES

# Explicit deterministic lookup for all 27 Estonian NMA TypeName values:
# TypeName -> (station_type, support_type, function_type, is_leading_mark)
# NOTE: Type=10 (Tuletorn) is mapped to station_type='lighthouse' even when it also
# serves as a leading mark (n=21); support_type='lighthouse_tower' and
# function_type='leading_*' / is_leading_mark=True separate structure from role.
EE_TYPENAME_MAP: dict[str, tuple[str, str, str, bool]] = {
    "Tuletorn": ("lighthouse", "lighthouse_tower", "general_light", False),
    "Tuletorn, sihi ülemine": ("lighthouse", "lighthouse_tower", "leading_rear", True),
    "Tuletorn, sihi alumine": ("lighthouse", "lighthouse_tower", "leading_front", True),
    "Tuletorn, sihi alumine/ülemine": (
        "lighthouse",
        "lighthouse_tower",
        "leading_front_and_rear",
        True,
    ),
    "Tulepaak": ("beacon", "lighted_beacon", "general_light", False),
    "Tulepaak, sihi alumine": ("leading_light", "lighted_beacon", "leading_front", True),
    "Tulepaak, sihi ülemine": ("leading_light", "lighted_beacon", "leading_rear", True),
    "Päevamärk": ("beacon", "daymark_beacon", "daymark", False),
    "Päevamärk, sihi ülemine": ("beacon", "daymark_beacon", "leading_rear", True),
    "Päevamärk, sihi alumine": ("beacon", "daymark_beacon", "leading_front", True),
    "Parema külje poi": ("buoy", "buoy", "lateral_starboard", False),
    "Vasaku külje poi": ("buoy", "buoy", "lateral_port", False),
    "Põhjapoi": ("buoy", "buoy", "cardinal_north", False),
    "Idapoi": ("buoy", "buoy", "cardinal_east", False),
    "Lõunapoi": ("buoy", "buoy", "cardinal_south", False),
    "Läänepoi": ("buoy", "buoy", "cardinal_west", False),
    "Teljepoi": ("buoy", "buoy", "safe_water", False),
    "Eraldiasuva ohu poi": ("buoy", "buoy", "isolated_danger", False),
    "Eriotstarbeline poi": ("buoy", "buoy", "special_purpose", False),
    "Parema külje tooder": ("buoy", "spar_buoy", "lateral_starboard", False),
    "Vasaku külje tooder": ("buoy", "spar_buoy", "lateral_port", False),
    "Põhjatooder": ("buoy", "spar_buoy", "cardinal_north", False),
    "Idatooder": ("buoy", "spar_buoy", "cardinal_east", False),
    "Lõunatooder": ("buoy", "spar_buoy", "cardinal_south", False),
    "Läänetooder": ("buoy", "spar_buoy", "cardinal_west", False),
    "Teljetooder": ("buoy", "spar_buoy", "safe_water", False),
    "Eraldiasuva ohu tooder": ("buoy", "spar_buoy", "isolated_danger", False),
    "Eriotstarbeline tooder": ("buoy", "spar_buoy", "special_purpose", False),
}

# Explicit deterministic lookup for Northland Regional Council RegimeClassification:
# RegimeClassification -> (station_type, support_type, function_type, is_leading, is_lit, is_maritime_aton)
# NOTE: Classes saying only "mark" without buoy/beacon are mapped to station_type='unknown'
# and support_type='unknown' rather than guessing from free-text RegimeName.
NZ_NRC_MAP: dict[str, tuple[str, str, str, bool, bool | None, bool]] = {
    "Starboard beacon": ("beacon", "beacon", "lateral_starboard", False, None, True),
    "Port beacon": ("beacon", "beacon", "lateral_port", False, None, True),
    "Light beacon": ("beacon", "lighted_beacon", "general_light", False, True, True),
    "Starboard buoy": ("buoy", "buoy", "lateral_starboard", False, None, True),
    "Port buoy": ("buoy", "buoy", "lateral_port", False, None, True),
    "Five knot buoy": ("buoy", "buoy", "speed_or_special_mark", False, None, True),
    "Leading light mark": ("leading_light", "unknown", "leading", True, True, True),
    "Sector light": ("unknown", "unknown", "sector_light", False, True, True),
    "North cardinal mark": ("unknown", "unknown", "cardinal_north", False, None, True),
    "East cardinal mark": ("unknown", "unknown", "cardinal_east", False, None, True),
    "South cardinal mark": ("unknown", "unknown", "cardinal_south", False, None, True),
    "West cardinal mark": ("unknown", "unknown", "cardinal_west", False, None, True),
    "Isolated danger mark": ("unknown", "unknown", "isolated_danger", False, None, True),
    "Special mark": ("unknown", "unknown", "special_purpose", False, None, True),
    "Preferred channel to port": (
        "unknown",
        "unknown",
        "lateral_preferred_channel_port",
        False,
        None,
        True,
    ),
    "Ski lane": ("unknown", "unknown", "regulatory_zone_marker", False, None, False),
    "Information sign large": ("unknown", "sign", "regulatory_sign", False, False, False),
    "Information sign small": ("unknown", "sign", "regulatory_sign", False, False, False),
    "Speed sign": ("unknown", "sign", "regulatory_sign", False, False, False),
}

# Environment Canterbury Type_of_asset -> (station_type, support_type, is_maritime_aton)
NZ_ECAN_MAP: dict[str, tuple[str, str, bool]] = {
    "Buoy": ("buoy", "buoy", True),
    "Post": ("beacon", "pile_or_post", True),
    "Shore/bank Sign": ("unknown", "sign", False),
    "Shore/bank Sign,Post": ("unknown", "mixed", False),
    "Post,Buoy": ("unknown", "mixed", True),
    "Buoy,Shore/bank Sign,Post": ("unknown", "mixed", True),
}

ADMIRALTY_RE = re.compile(r"\b([A-NP-Z]\d{4}(?:\.\d+)?)\b")


def _clean(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, float) and math.isnan(val):
        return None
    s = str(val).strip()
    return s if s else None


def _load_meta(path: Path) -> dict[str, Any]:
    return json.loads(path.with_name(path.name + ".meta.json").read_text(encoding="utf-8"))


def _xml_text(elem: ET.Element, tag: str) -> str | None:
    child = elem.find(f"{{*}}{tag}")
    if child is None:
        child = elem.find(tag)
    if child is None or child.text is None:
        return None
    s = child.text.strip()
    return s if s else None


def _xml_child_count(elem: ET.Element, tag: str) -> int:
    child = elem.find(f"{{*}}{tag}")
    if child is None:
        child = elem.find(tag)
    return len(child) if child is not None else 0


def parse_ee_nma() -> list[dict[str, Any]]:
    cfg = SOURCES["ee_nma"]
    xml_path = RAW_DIR / "ee_nma" / "nma_atons.xml"
    meta = _load_meta(xml_path)
    digest = sha256_file(xml_path)
    root = ET.parse(xml_path).getroot()
    navs = root.find(".//{*}Navimarks")
    if navs is None:
        navs = root.find(".//Navimarks")
    if navs is None:
        raise RuntimeError("EE NMA XML missing Navimarks element")

    rows: list[dict[str, Any]] = []
    seen_ids: dict[str, int] = {}
    for idx, item in enumerate(navs):
        est_no = _xml_text(item, "EstNo") or f"row_{idx}"
        seen_ids[est_no] = seen_ids.get(est_no, 0) + 1
        sid = est_no if seen_ids[est_no] == 1 else f"{est_no}#{seen_ids[est_no]}"

        lat = decode_ee_nma_micro_minutes(_xml_text(item, "Latitude") or "")
        lon = decode_ee_nma_micro_minutes(_xml_text(item, "Longitude") or "")
        type_name = _xml_text(item, "TypeName")
        type_code = _xml_text(item, "Type")
        cls_code = _xml_text(item, "Class")
        if type_name not in EE_TYPENAME_MAP:
            raise KeyError(f"Unmapped EE NMA TypeName: {type_name!r}")
        st, sup, fn, is_lead = EE_TYPENAME_MAP[type_name]
        if _xml_child_count(item, "LeadingLines") > 0:
            is_lead = True

        light_char = _xml_text(item, "LightChar")
        light_active = _xml_text(item, "LightActive")
        has_sectors = _xml_child_count(item, "LightSectors") > 0
        # Presence of a published light characteristic or active light flag
        is_lit: bool | None = bool(light_char) or light_active in ("1", "3") or has_sectors

        inland_flag = (_xml_text(item, "Inlandwater") or "").lower() == "t"
        serv_region = _xml_text(item, "ServRegion")
        harbour = _xml_text(item, "Harbour")
        locode = _xml_text(item, "Locode")
        region_str = " | ".join(x for x in (serv_region, harbour, locode) if x) or None
        status_code = _xml_text(item, "Status")
        season = _xml_text(item, "Season")
        name = _xml_text(item, "Name")

        note_parts = [f"Class={cls_code}", f"Type={type_code}", f"LightActive={light_active}"]
        if season:
            note_parts.append(f"Season={season}")
        if st == "lighthouse" and is_lead:
            note_parts.append("Official Tuletorn serving as leading mark")
        if type_code == "20" and light_char:
            note_parts.append("Official Paevamark with LightChar present; kept as beacon")
        if harbour or locode:
            note_parts.append("Has Harbour/Locode tag; not promoted to port_light")

        rows.append(
            {
                "source": "ee_nma",
                "source_id": sid,
                "country": "EE",
                "lat": lat,
                "lon": lon,
                "name": name,
                "name_local": name,
                "original_type": type_name,
                "original_type_code": f"class={cls_code};type={type_code}",
                "original_subtype": f"importance={_xml_text(item, 'Importance')}",
                "station_type": st,
                "support_type": sup,
                "function_type": fn,
                "is_lit": is_lit,
                "is_leading_mark": is_lead,
                "is_inland": inland_flag,
                "is_maritime_aton": not inland_flag,
                "source_has_negatives": True,
                "status": f"code_{status_code}" if status_code is not None else None,
                "light_characteristic": light_char,
                "admiralty_id_raw": None,
                "harbour_or_region": region_str,
                "authority": cfg["authority"],
                "license": cfg["license"],
                "license_tier": cfg["license_tier"],
                "license_url": cfg["license_url"],
                "catalog_url": cfg["catalog_url"],
                "source_url": meta["url"],
                "raw_file": relpath(xml_path),
                "raw_layer": "Navimarks",
                "raw_sha256": digest,
                "fetched_utc": meta["fetched_utc"],
                "notes": "; ".join(note_parts),
            }
        )
    return rows


def parse_lv_lja() -> tuple[list[dict[str, Any]], dict[str, int]]:
    cfg = SOURCES["lv_lja"]
    zip_path = RAW_DIR / "lv_lja" / "ajd_2026.zip"
    meta = _load_meta(zip_path)
    digest = sha256_file(zip_path)
    exdir = RAW_DIR / "lv_lja" / "extracted"
    if not (exdir / "90000LIGHTS(P).shp").exists():
        exdir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(exdir)

    # Load slave maritime LIGHTS(P) (excluding air obstruction and flood lights)
    lights_raw = gpd.read_file(exdir / "90000LIGHTS(P).shp")
    air_mask = lights_raw["CATLIT"].astype(str).str.contains("air obstruction", case=False, na=False)
    flood_mask = lights_raw["CATLIT"].astype(str).str.contains("flood light", case=False, na=False)
    lights_mar = lights_raw[~(air_mask | flood_mask)].copy()
    stats = {
        "lv_lights_total": int(len(lights_raw)),
        "lv_lights_excluded_air_obstruction": int(air_mask.sum()),
        "lv_lights_excluded_flood": int(flood_mask.sum()),
        "lv_lights_maritime_slave": int(len(lights_mar)),
        "lv_lights_attached_to_master": 0,
    }

    def attach_lights(geom_proj: Any) -> dict[str, Any]:
        if lights_mar.empty:
            return {"is_lit": False, "catlits": [], "char": None, "count": 0}
        dists = lights_mar.geometry.distance(geom_proj)
        hits = lights_mar[dists < 5.0]
        if hits.empty:
            return {"is_lit": False, "catlits": [], "char": None, "count": 0}
        catlits = sorted({_clean(x) for x in hits["CATLIT"] if _clean(x)})
        chars = []
        for _, lr in hits.iterrows():
            parts = [
                _clean(lr.get("LITCHR")),
                _clean(lr.get("SIGGRP")),
                _clean(lr.get("COLOUR")),
                (f"{lr['SIGPER']}s" if _clean(lr.get("SIGPER")) else None),
            ]
            s = " ".join(p for p in parts if p)
            if s and s not in chars:
                chars.append(s)
        return {
            "is_lit": True,
            "catlits": catlits,
            "char": " | ".join(chars) if chars else None,
            "count": int(len(hits)),
        }

    def make_row(
        sid: str,
        lat: float,
        lon: float,
        name: str | None,
        name_local: str | None,
        orig_type: str,
        orig_code: str,
        orig_sub: str | None,
        st: str,
        sup: str,
        fn: str,
        is_lit: bool,
        is_lead: bool,
        status: str | None,
        lchar: str | None,
        layer: str,
        notes: str,
    ) -> dict[str, Any]:
        adm = None
        if name:
            m = ADMIRALTY_RE.search(name)
            if m:
                adm = m.group(1)
        return {
            "source": "lv_lja",
            "source_id": sid,
            "country": "LV",
            "lat": float(lat),
            "lon": float(lon),
            "name": name,
            "name_local": name_local,
            "original_type": orig_type,
            "original_type_code": orig_code,
            "original_subtype": orig_sub,
            "station_type": st,
            "support_type": sup,
            "function_type": fn,
            "is_lit": is_lit,
            "is_leading_mark": is_lead,
            "is_inland": False,
            "is_maritime_aton": True,
            "source_has_negatives": True,
            "status": status,
            "light_characteristic": lchar,
            "admiralty_id_raw": adm,
            "harbour_or_region": None,
            "authority": cfg["authority"],
            "license": cfg["license"],
            "license_tier": cfg["license_tier"],
            "license_url": cfg["license_url"],
            "catalog_url": cfg["catalog_url"],
            "source_url": meta["url"],
            "raw_file": relpath(zip_path),
            "raw_layer": layer,
            "raw_sha256": digest,
            "fetched_utc": meta["fetched_utc"],
            "notes": notes,
        }

    rows: list[dict[str, Any]] = []
    matched_light_indices: set[Any] = set()

    def record_light_hits(geom_proj: Any) -> dict[str, Any]:
        dists = lights_mar.geometry.distance(geom_proj)
        hit_idx = lights_mar[dists < 5.0].index.tolist()
        matched_light_indices.update(hit_idx)
        return attach_lights(geom_proj)

    # 1. LNDMRK(P): strictly CATLMK == 'tower' AND FUNCTN contains 'light support'
    # Excludes non-tower light-support masts (e.g. 'Skiing hil' mast) and telecom/radar/wind towers.
    lnd = gpd.read_file(exdir / "90000LNDMRK(P).shp")
    lnd_wgs = lnd.to_crs(4326)
    lnd_kept = 0
    lnd_skipped_non_tower = 0
    for i, r in lnd.iterrows():
        functn = (_clean(r.get("FUNCTN")) or "").lower()
        catlmk = (_clean(r.get("CATLMK")) or "").lower()
        if "light support" not in functn:
            continue
        if catlmk != "tower":
            lnd_skipped_non_tower += 1
            continue
        lnd_kept += 1
        li = record_light_hits(r.geometry)
        pt = lnd_wgs.loc[i].geometry
        is_lead = any("leading" in c.lower() for c in li["catlits"])
        rows.append(
            make_row(
                sid=f"LNDMRK:{_clean(r.get('FOID')) or i}",
                lat=pt.y,
                lon=pt.x,
                name=_clean(r.get("OBJNAM")),
                name_local=_clean(r.get("NOBJNM")),
                orig_type=f"S-57 LNDMRK | CATLMK={_clean(r.get('CATLMK'))} | FUNCTN={_clean(r.get('FUNCTN'))}",
                orig_code="LNDMRK",
                orig_sub=_clean(r.get("CONVIS")),
                st="lighthouse",
                sup="lighthouse_tower",
                fn="leading" if is_lead else "light_support",
                is_lit=li["is_lit"],
                is_lead=is_lead,
                status=_clean(r.get("STATUS")),
                lchar=li["char"],
                layer="90000LNDMRK(P).shp",
                notes=f"1:90k ENC-derived; attached_lights={li['count']}; CATLIT={li['catlits']}",
            )
        )
    stats["lv_lndmrk_light_support_tower"] = lnd_kept
    stats["lv_lndmrk_light_support_non_tower_excluded"] = lnd_skipped_non_tower

    # 2. BCNSPP(P)
    bcn = gpd.read_file(exdir / "90000BCNSPP(P).shp")
    bcn_wgs = bcn.to_crs(4326)
    for i, r in bcn.iterrows():
        li = record_light_hits(r.geometry)
        pt = bcn_wgs.loc[i].geometry
        catspm = _clean(r.get("CATSPM")) or ""
        bcnshp = _clean(r.get("BCNSHP")) or ""
        is_lead = "leading" in catspm.lower() or any("leading" in c.lower() for c in li["catlits"])
        sup = bcnshp.lower().replace(" ", "_") if bcnshp else "beacon"
        fn = "leading" if is_lead else (catspm.lower().replace(" ", "_") or "special_purpose")
        st = "leading_light" if (is_lead and li["is_lit"]) else "beacon"
        rows.append(
            make_row(
                sid=f"BCNSPP:{_clean(r.get('FOID')) or i}",
                lat=pt.y,
                lon=pt.x,
                name=_clean(r.get("OBJNAM")),
                name_local=_clean(r.get("NOBJNM")),
                orig_type=f"S-57 BCNSPP | CATSPM={catspm} | BCNSHP={bcnshp}",
                orig_code="BCNSPP",
                orig_sub=bcnshp or None,
                st=st,
                sup=sup,
                fn=fn,
                is_lit=li["is_lit"],
                is_lead=is_lead,
                status=_clean(r.get("STATUS")),
                lchar=li["char"],
                layer="90000BCNSPP(P).shp",
                notes=f"1:90k ENC-derived; attached_lights={li['count']}; CATLIT={li['catlits']}",
            )
        )

    # 3. Buoys (BOYCAR, BOYISD, BOYLAT, BOYSAW, BOYSPP)
    # Normalize S-57 cardinal/lateral strings to match EE/NZ canonical function_type tokens
    s57_fn_map = {
        "north cardinal mark": "cardinal_north",
        "east cardinal mark": "cardinal_east",
        "south cardinal mark": "cardinal_south",
        "west cardinal mark": "cardinal_west",
        "port-hand lateral mark": "lateral_port",
        "starboard-hand lateral mark": "lateral_starboard",
        "odas (ocean-data-acquisition-system)": "special_purpose_odas",
    }
    buoy_specs = [
        ("90000BOYCAR(P).shp", "BOYCAR", "CATCAM", "cardinal"),
        ("90000BOYISD(P).shp", "BOYISD", None, "isolated_danger"),
        ("90000BOYLAT(P).shp", "BOYLAT", "CATLAM", "lateral"),
        ("90000BOYSAW(P).shp", "BOYSAW", None, "safe_water"),
        ("90000BOYSPP(P).shp", "BOYSPP", "CATSPM", "special_purpose"),
    ]
    for fname, code, cat_col, default_fn in buoy_specs:
        p = exdir / fname
        if not p.exists():
            continue
        gdf = gpd.read_file(p)
        gw = gdf.to_crs(4326)
        for i, r in gdf.iterrows():
            li = record_light_hits(r.geometry)
            pt = gw.loc[i].geometry
            cat_val = _clean(r.get(cat_col)) if cat_col and cat_col in gdf.columns else None
            boyshp = _clean(r.get("BOYSHP"))
            sup = "spar_buoy" if (boyshp and "spar" in boyshp.lower()) else "buoy"
            cat_key = cat_val.lower() if cat_val else None
            fn = s57_fn_map.get(cat_key, cat_key.replace(" ", "_")) if cat_key else default_fn
            orig_t = f"S-57 {code}" + (f" | {cat_col}={cat_val}" if cat_val else "") + (f" | BOYSHP={boyshp}" if boyshp else "")
            rows.append(
                make_row(
                    sid=f"{code}:{_clean(r.get('FOID')) or i}",
                    lat=pt.y,
                    lon=pt.x,
                    name=_clean(r.get("OBJNAM")),
                    name_local=_clean(r.get("NOBJNM")),
                    orig_type=orig_t,
                    orig_code=code,
                    orig_sub=boyshp,
                    st="buoy",
                    sup=sup,
                    fn=fn,
                    is_lit=li["is_lit"],
                    is_lead=False,
                    status=_clean(r.get("STATUS")),
                    lchar=li["char"],
                    layer=fname,
                    notes=f"1:90k ENC-derived; attached_lights={li['count']}",
                )
            )

    # 4. PILPNT(P) only if carrying a maritime light
    pp = gpd.read_file(exdir / "90000PILPNT(P).shp")
    pp_wgs = pp.to_crs(4326)
    for i, r in pp.iterrows():
        li = record_light_hits(r.geometry)
        if not li["is_lit"]:
            continue
        pt = pp_wgs.loc[i].geometry
        rows.append(
            make_row(
                sid=f"PILPNT:{_clean(r.get('FOID')) or i}",
                lat=pt.y,
                lon=pt.x,
                name=_clean(r.get("OBJNAM")),
                name_local=_clean(r.get("NOBJNM")),
                orig_type=f"S-57 PILPNT (lit) | CATPLE={_clean(r.get('CATPLE'))}",
                orig_code="PILPNT",
                orig_sub=_clean(r.get("CATPLE")),
                st="beacon",
                sup="pile",
                fn="light_support",
                is_lit=True,
                is_lead=any("leading" in c.lower() for c in li["catlits"]),
                status=None,
                lchar=li["char"],
                layer="90000PILPNT(P).shp",
                notes=f"1:90k ENC-derived lighted pile; attached_lights={li['count']}; CATLIT={li['catlits']}",
            )
        )

    # 5. Any unattached maritime LIGHTS(P) emitted as support_type='unknown'
    unattached = 0
    lights_wgs = lights_mar.to_crs(4326)
    for i, r in lights_mar.iterrows():
        if i in matched_light_indices:
            continue
        unattached += 1
        pt = lights_wgs.loc[i].geometry
        catlit = _clean(r.get("CATLIT"))
        is_lead = bool(catlit and "leading" in catlit.lower())
        rows.append(
            make_row(
                sid=f"LIGHTS:{_clean(r.get('FOID')) or i}",
                lat=pt.y,
                lon=pt.x,
                name=_clean(r.get("OBJNAM")),
                name_local=_clean(r.get("NOBJNM")),
                orig_type=f"S-57 LIGHTS | CATLIT={catlit}",
                orig_code="LIGHTS",
                orig_sub=catlit,
                st="leading_light" if is_lead else "unknown",
                sup="unknown",
                fn=catlit.lower() if catlit else "light",
                is_lit=True,
                is_lead=is_lead,
                status=_clean(r.get("STATUS")),
                lchar=_clean(r.get("LITCHR")),
                layer="90000LIGHTS(P).shp",
                notes="1:90k ENC-derived unattached LIGHTS feature (>5 m from master support)",
            )
        )

    stats["lv_lights_attached_to_master"] = len(matched_light_indices)
    stats["lv_lights_unattached_emitted"] = unattached
    return rows, stats


def parse_is_lmi() -> list[dict[str, Any]]:
    cfg = SOURCES["is_lmi"]
    gj_path = RAW_DIR / "is_lmi" / "is50v_mannvirki_6510.geojson"
    meta = _load_meta(gj_path)
    digest = sha256_file(gj_path)
    fc = json.loads(gj_path.read_text(encoding="utf-8"))

    rows: list[dict[str, Any]] = []
    for feat in fc.get("features", []):
        props = feat.get("properties", {})
        lon, lat = feat["geometry"]["coordinates"][:2]
        name = _clean(props.get("nafnfitju"))
        ath = _clean(props.get("ath"))
        adm = None
        if ath:
            m = ADMIRALTY_RE.search(ath)
            if m:
                adm = m.group(1)
        sid = _clean(props.get("uuid")) or str(props.get("objectid"))
        rows.append(
            {
                "source": "is_lmi",
                "source_id": sid,
                "country": "IS",
                "lat": float(lat),
                "lon": float(lon),
                "name": name,
                "name_local": name,
                "original_type": "IS_50V mannvirki=6510 (Viti)",
                "original_type_code": f"fitjuflokkur={props.get('fitjuflokkur')};mannvirki={props.get('mannvirki')}",
                "original_subtype": f"virkni={props.get('virkni')}",
                "station_type": "lighthouse",
                "support_type": "viti_unspecified",
                "function_type": "navigation_light_viti",
                "is_lit": None,
                "is_leading_mark": None,
                "is_inland": False,
                "is_maritime_aton": True,
                "source_has_negatives": False,
                "status": f"virkni_{props.get('virkni')}",
                "light_characteristic": None,
                "admiralty_id_raw": adm,
                "harbour_or_region": None,
                "authority": cfg["authority"],
                "license": cfg["license"],
                "license_tier": cfg["license_tier"],
                "license_url": cfg["license_url"],
                "catalog_url": cfg["catalog_url"],
                "source_url": meta["url"],
                "raw_file": relpath(gj_path),
                "raw_layer": "IS_50V:mannvirki_punktar",
                "raw_sha256": digest,
                "fetched_utc": meta["fetched_utc"],
                "notes": (
                    f"Positive-only topographic registry (no buoys/beacons); "
                    f"Icelandic 'viti' may encompass minor coastal lights as well as major lighthouses. "
                    f"ath={ath!r}; dataset={_clean(props.get('gagnasafn'))}"
                ),
            }
        )
    return rows


def parse_nz_mnz() -> list[dict[str, Any]]:
    cfg = SOURCES["nz_mnz"]
    gj_path = RAW_DIR / "nz_mnz" / "lighthouses.geojson"
    meta = _load_meta(gj_path)
    digest = sha256_file(gj_path)
    fc = json.loads(gj_path.read_text(encoding="utf-8"))

    rows: list[dict[str, Any]] = []
    for feat in fc.get("features", []):
        p = feat.get("properties", {})
        lon, lat = feat["geometry"]["coordinates"][:2]
        light_type = _clean(p.get("LightType"))
        if light_type != "Lighthouse":
            raise ValueError(f"Unexpected MNZ LightType: {light_type!r}")
        sid = _clean(p.get("GlobalID")) or str(p.get("OBJECTID_1"))
        rows.append(
            {
                "source": "nz_mnz",
                "source_id": sid,
                "country": "NZ",
                "lat": float(lat),
                "lon": float(lon),
                "name": _clean(p.get("Location")),
                "name_local": _clean(p.get("Location")),
                "original_type": light_type,
                "original_type_code": _clean(p.get("Site_Type")),
                "original_subtype": _clean(p.get("Tower_Type")),
                "station_type": "lighthouse",
                "support_type": "lighthouse_tower",
                "function_type": "coastal_lighthouse",
                "is_lit": True,
                "is_leading_mark": False,
                "is_inland": False,
                "is_maritime_aton": True,
                "source_has_negatives": False,
                "status": "active",
                "light_characteristic": _clean(p.get("LightFlashCharacter")),
                "admiralty_id_raw": None,
                "harbour_or_region": "New Zealand (national network)",
                "authority": cfg["authority"],
                "license": cfg["license"],
                "license_tier": cfg["license_tier"],
                "license_url": cfg["license_url"],
                "catalog_url": cfg["catalog_url"],
                "source_url": meta["url"],
                "raw_file": relpath(gj_path),
                "raw_layer": "Lighthouses_view/0",
                "raw_sha256": digest,
                "fetched_utc": meta["fetched_utc"],
                "notes": (
                    f"Positive-only Maritime NZ owned/operated coastal lighthouses; "
                    f"Tower_Type={_clean(p.get('Tower_Type'))}; "
                    f"LightConfiguration={_clean(p.get('LightConfiguration'))}; "
                    f"DateLightFirstLit={p.get('DateLightFirstLit')}"
                ),
            }
        )
    return rows


def parse_nz_ecan() -> list[dict[str, Any]]:
    cfg = SOURCES["nz_ecan"]
    gj_path = RAW_DIR / "nz_ecan" / "maritime_markers.geojson"
    meta = _load_meta(gj_path)
    digest = sha256_file(gj_path)
    fc = json.loads(gj_path.read_text(encoding="utf-8"))

    rows: list[dict[str, Any]] = []
    for feat in fc.get("features", []):
        p = feat.get("properties", {})
        lon, lat = feat["geometry"]["coordinates"][:2]
        toa = _clean(p.get("Type_of_asset"))
        purpose = _clean(p.get("Purpose_of_asset"))
        if toa not in NZ_ECAN_MAP:
            raise KeyError(f"Unmapped ECan Type_of_asset: {toa!r}")
        st, sup, is_mar = NZ_ECAN_MAP[toa]
        # Keep verbatim Purpose_of_asset in original_subtype; use clean canonical function token here.
        if purpose:
            p_norm = re.sub(r"\s+", " ", purpose.replace('"', "").strip().lower()).replace("resrve", "reserve")
            fn = "lateral_port" if p_norm == "port mark" else (
                "lateral_starboard" if p_norm == "starboard mark" else f"bylaw:{p_norm}"
            )
        else:
            fn = "unspecified"
        oid = p.get("OBJECTID")
        asset_no = _clean(p.get("Asset_number"))
        sid = f"{oid}:{asset_no}" if asset_no else str(oid)
        rows.append(
            {
                "source": "nz_ecan",
                "source_id": sid,
                "country": "NZ",
                "lat": float(lat),
                "lon": float(lon),
                "name": asset_no,
                "name_local": asset_no,
                "original_type": toa,
                "original_type_code": None,
                "original_subtype": purpose,
                "station_type": st,
                "support_type": sup,
                "function_type": fn,
                "is_lit": None,
                "is_leading_mark": False,
                "is_inland": None,
                "is_maritime_aton": is_mar,
                "source_has_negatives": True,
                "status": None,
                "light_characteristic": None,
                "admiralty_id_raw": None,
                "harbour_or_region": "Canterbury, NZ",
                "authority": cfg["authority"],
                "license": cfg["license"],
                "license_tier": cfg["license_tier"],
                "license_url": cfg["license_url"],
                "catalog_url": cfg["catalog_url"],
                "source_url": meta["url"],
                "raw_file": relpath(gj_path),
                "raw_layer": "Public/Harbours/MapServer/0",
                "raw_sha256": digest,
                "fetched_utc": meta["fetched_utc"],
                "notes": (
                    "Regional harbourmaster maritime markers (negatives only; includes both coastal "
                    "and inland lake/river markers where Purpose indicates e.g. 'danger dam'); "
                    f"Purpose_of_asset={purpose!r}"
                ),
            }
        )
    return rows


def parse_nz_nrc() -> list[dict[str, Any]]:
    cfg = SOURCES["nz_nrc"]
    gj_path = RAW_DIR / "nz_nrc" / "navigation_markers.geojson"
    meta = _load_meta(gj_path)
    digest = sha256_file(gj_path)
    fc = json.loads(gj_path.read_text(encoding="utf-8"))

    rows: list[dict[str, Any]] = []
    for feat in fc.get("features", []):
        p = feat.get("properties", {})
        geom = feat.get("geometry")
        if geom is None or not geom.get("coordinates"):
            continue
        lon, lat = geom["coordinates"][:2]
        rc = _clean(p.get("RegimeClassification"))
        if rc not in NZ_NRC_MAP:
            raise KeyError(f"Unmapped NRC RegimeClassification: {rc!r}")
        st, sup, fn, is_lead, is_lit, is_mar = NZ_NRC_MAP[rc]
        oid = p.get("OBJECTID")
        iris_id = _clean(p.get("IRISID"))
        sid = f"{oid}:{iris_id}" if iris_id else str(oid)
        name = _clean(p.get("RegimeName"))
        note = "Non-commercial AGOL license (excluded from aids_permissive.parquet)"
        if iris_id:
            note += f"; IRISID={iris_id}"
        if sup == "unknown" and is_mar:
            note += "; RegimeClassification specifies function only without buoy vs beacon support"
        rows.append(
            {
                "source": "nz_nrc",
                "source_id": sid,
                "country": "NZ",
                "lat": float(lat),
                "lon": float(lon),
                "name": name,
                "name_local": name,
                "original_type": rc,
                "original_type_code": _clean(p.get("RegimeID")),
                "original_subtype": iris_id,
                "station_type": st,
                "support_type": sup,
                "function_type": fn,
                "is_lit": is_lit,
                "is_leading_mark": is_lead,
                "is_inland": None,
                "is_maritime_aton": is_mar,
                "source_has_negatives": True,
                "status": None,
                "light_characteristic": None,
                "admiralty_id_raw": None,
                "harbour_or_region": "Northland, NZ",
                "authority": cfg["authority"],
                "license": cfg["license"],
                "license_tier": cfg["license_tier"],
                "license_url": cfg["license_url"],
                "catalog_url": cfg["catalog_url"],
                "source_url": meta["url"],
                "raw_file": relpath(gj_path),
                "raw_layer": "Navigation_Markers/0",
                "raw_sha256": digest,
                "fetched_utc": meta["fetched_utc"],
                "notes": note,
            }
        )
    return rows


def build_all() -> dict[str, Any]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    lv_rows, lv_stats = parse_lv_lja()
    all_rows = (
        parse_ee_nma()
        + lv_rows
        + parse_is_lmi()
        + parse_nz_mnz()
        + parse_nz_ecan()
        + parse_nz_nrc()
    )
    df = pd.DataFrame(all_rows, columns=list(OUTPUT_COLUMNS))

    # Enforce strict column dtypes (nullable booleans & string/float)
    df["lat"] = df["lat"].astype("float64")
    df["lon"] = df["lon"].astype("float64")
    for bcol in ("is_lit", "is_leading_mark", "is_inland", "is_maritime_aton", "source_has_negatives"):
        df[bcol] = df[bcol].astype("boolean")

    # Deterministic ordering
    df = df.sort_values(["country", "source", "source_id"], kind="mergesort").reset_index(drop=True)

    # Hard runtime invariant assertions
    bad_countries = set(df["country"].unique()) & set(EXCLUDED_COUNTRIES)
    if bad_countries:
        raise AssertionError(f"Excluded countries leaked: {bad_countries}")
    bad_types = set(df["station_type"].unique()) - set(ALLOWED_STATION_TYPES)
    if bad_types:
        raise AssertionError(f"Invalid station_type values: {bad_types}")
    bad_tiers = set(df["license_tier"].unique()) - set(ALLOWED_LICENSE_TIERS)
    if bad_tiers:
        raise AssertionError(f"Invalid license_tier values: {bad_tiers}")
    dups = int(df.duplicated(subset=["source", "source_id"]).sum())
    if dups:
        raise AssertionError(f"Found {dups} duplicate (source, source_id) keys")

    aids_path = OUT_DIR / "aids.parquet"
    perm_path = OUT_DIR / "aids_permissive.parquet"
    df.to_parquet(aids_path, index=False, compression="zstd")
    df_perm = df[df["license_tier"] == "permissive_attribution"].reset_index(drop=True)
    df_perm.to_parquet(perm_path, index=False, compression="zstd")

    total_bytes = dir_bytes(RAW_DIR) + dir_bytes(OUT_DIR)
    if total_bytes > DISK_BUDGET_BYTES:
        raise RuntimeError(f"Disk budget exceeded: {total_bytes} > {DISK_BUDGET_BYTES}")

    summary = {
        "generated_utc": utc_now_iso(),
        "total_rows": int(len(df)),
        "permissive_rows": int(len(df_perm)),
        "countries": sorted(df["country"].unique().tolist()),
        "sources": sorted(df["source"].unique().tolist()),
        "by_source": df.groupby(["country", "source", "license_tier", "source_has_negatives"])
        .size()
        .reset_index(name="rows")
        .to_dict(orient="records"),
        "by_station_type": df["station_type"].value_counts().sort_index().to_dict(),
        "by_station_type_permissive": df_perm["station_type"].value_counts().sort_index().to_dict(),
        "by_source_and_station_type": (
            df.pivot_table(index="source", columns="station_type", values="source_id", aggfunc="count", fill_value=0)
            .sort_index()
            .to_dict(orient="index")
        ),
        "by_country_and_station_type": (
            df.pivot_table(index="country", columns="station_type", values="source_id", aggfunc="count", fill_value=0)
            .sort_index()
            .to_dict(orient="index")
        ),
        "by_support_type": df["support_type"].value_counts().sort_index().to_dict(),
        "by_function_type": df["function_type"].value_counts().sort_index().to_dict(),
        "is_inland_counts": {str(k): int(v) for k, v in df["is_inland"].value_counts(dropna=False).items()},
        "is_maritime_aton_counts": {
            str(k): int(v) for k, v in df["is_maritime_aton"].value_counts(dropna=False).items()
        },
        "is_lit_counts": {str(k): int(v) for k, v in df["is_lit"].value_counts(dropna=False).items()},
        "is_leading_mark_counts": {
            str(k): int(v) for k, v in df["is_leading_mark"].value_counts(dropna=False).items()
        },
        "lv_s57_stats": lv_stats,
        "aids_parquet_sha256": sha256_file(aids_path),
        "aids_permissive_parquet_sha256": sha256_file(perm_path),
        "raw_dir_bytes": dir_bytes(RAW_DIR),
        "processed_dir_bytes": dir_bytes(OUT_DIR),
        "total_additional_bytes": dir_bytes(RAW_DIR) + dir_bytes(OUT_DIR),
        "disk_budget_bytes": DISK_BUDGET_BYTES,
    }
    write_json(OUT_DIR / "summary.json", summary)
    return summary


def main() -> None:
    s = build_all()
    print(
        f"Built aids.parquet ({s['total_rows']} rows) and "
        f"aids_permissive.parquet ({s['permissive_rows']} rows); "
        f"disk={s['total_additional_bytes'] / 1e6:.2f} MB / 650 MB."
    )
    print("By station_type:", s["by_station_type"])
    print("LV S-57 stats:", s["lv_s57_stats"])


if __name__ == "__main__":
    main()
