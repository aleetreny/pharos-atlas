"""Normalize all cached regional primary lighthouse sources (Asia, Africa, Latin America)
into canonical Parquet tables with strict license separation and strict date semantics.

Key scientific invariants:
1. NEVER equate construction, establishment, operational installation/repair, or ENC survey dates
   with first lighting ('year_first_lit'). Only populate 'year_first_lit' when the primary text
   explicitly and unambiguously states first lighting / initial entry into light service, AND
   record the verbatim 'date_evidence_quote' and 'date_semantics'.
2. NEVER invent coordinates or dates; missing values stay explicitly NULL.
3. Enforce strict license separation both via per-row columns ('license', 'license_tier',
   'license_url') and disjoint license-stratified Parquet outputs plus 'license_schema.json'.
"""
from __future__ import annotations

import html as html_lib
import io
import json
import math
import os
import re
import subprocess
import tempfile
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import openpyxl
import pandas as pd
from shapely.geometry import Point

from .common import (
    CANONICAL_COLUMNS,
    LICENSE_REGISTRY,
    OUT_DIR,
    PERMISSIVE_TIERS,
    RAW_DIR,
    REPO_ROOT,
    clean_text,
    clean_year,
    collect_raw_hashes,
    dir_size_bytes,
    file_sha256,
    normalize_admiralty,
    parse_dms_value,
    total_regional_bytes,
    valid_lat_lon,
    write_json_atomic,
)

# S-57 Korean KHOA code lookups (standard IHO S-57 attribute enums)
S57_COLOURS = {
    "CLR001": "white", "CLR002": "black", "CLR003": "red", "CLR004": "green",
    "CLR005": "blue", "CLR006": "yellow", "CLR007": "grey", "CLR008": "brown",
    "CLR009": "amber", "CLR010": "violet", "CLR011": "orange", "CLR012": "magenta",
    "CLR013": "pink", "CLR020": "red/white",
}
S57_NATCON = {
    "NTN001": "masonry", "NTN002": "concreted", "NTN003": "loose_boulders",
    "NTN004": "hard_surfaced", "NTN005": "unsurfaced", "NTN006": "wooden",
    "NTN007": "metal", "NTN008": "glass_reinforced_plastic",
}
S57_CATLMK = {
    "CLK001": "cairn", "CLK003": "chimney", "CLK007": "flagstaff",
    "CLK009": "monument", "CLK017": "tower", "CLK019": "mast",
}


def _meta_info(path: Path) -> tuple[str, str, str]:
    """Return (rel_path, sha256, url) from cached .meta.json (computing hash fallback if absent)."""
    rel = str(path.relative_to(REPO_ROOT))
    mp = path.with_name(path.name + ".meta.json")
    if mp.exists():
        m = json.loads(mp.read_text(encoding="utf-8"))
        return rel, str(m.get("sha256", "")), str(m.get("final_url") or m.get("url") or "")
    return rel, file_sha256(path), ""


def _base_record(source: str, source_id: str, country: str, raw_path: Path, url: str | None = None) -> dict[str, Any]:
    lmeta = LICENSE_REGISTRY[source]
    rel, sha, meta_url = _meta_info(raw_path)
    rec = {col: None for col in CANONICAL_COLUMNS}
    rec.update({
        "source": source,
        "source_id": str(source_id),
        "continent_region": lmeta["continent_region"],
        "country": country,
        "license": lmeta["license"],
        "license_tier": lmeta["license_tier"],
        "license_url": lmeta["license_url"],
        "source_role": lmeta["source_role"],
        "url": url or meta_url or lmeta["license_url"],
        "raw_file": rel,
        "raw_sha256": sha,
    })
    return rec


def _pdftotext(path: Path, layout: bool = True) -> str:
    cmd = ["pdftotext"] + (["-layout"] if layout else []) + [str(path), "-"]
    return subprocess.check_output(cmd, text=True, errors="ignore")


def _extract_float(pattern: str, text: str) -> float | None:
    m = re.search(pattern, text, re.I)
    if not m:
        return None
    s = m.group(1).replace(",", ".")
    try:
        v = float(s)
        return round(v, 2) if v == v and v > 0 else None
    except ValueError:
        return None


def _parse_dgll_dms(text: str | None, *, is_lat: bool | None = None) -> float | None:
    """Parse DGLL Master Ledger DMS/DM strings, safely handling Indian PDF typography quirks:
    - Unicode degree substitutes: '〫' (U+302B), 'ᵒ' (U+1D52), 'º', '˚', '\u030a', '\uf0b0', '`', 'o'/'O', '*'
    - Unicode minute/second quotes: '´' (U+00B4), '˝' (U+02DD), '‟' (U+201F)
    - Superscript '0' degree typo in pdftotext: '120 54.87'N', '930 56.10'E', or fused '22029 3"N' / '87051 54"E' / '10011.9'N'
    - Decimal minutes with quote/space typos: '10°.00'.65\" N', '19° 27. 40', N', '130 13 .4' N'
    - Strictly rejects invalid minutes/seconds >= 60 (upstream clerk typos remain None; never guessed).
    """
    if not text:
        return None
    s = (
        str(text)
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u2032", "'")
        .replace("\u00b4", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2033", '"')
        .replace("\u201f", '"')
        .replace("\u02dd", "'")
        .replace("\u302b", "°")
        .replace("\u1d52", "°")
        .replace("\u030a", "°")
        .replace("\uf0b0", "°")
        .replace("\u00ba", "°")
        .replace("\u02da", "°")
        .replace("`", "°")
        .replace("º", "°")
        .replace("˚", "°")
        .replace("*", "°")
        .strip()
    )
    # Fix '14o 17'8.44" N' -> '14° 17'8.44" N'
    s = re.sub(r"(?<=\d)[oO](?=[\s\d'.])", "°", s)
    # Fix spaces around decimal point in minutes/seconds: '27. 40' or '13 .4' -> '27.40', '13.4'
    s = re.sub(r"(\d)\s*\.\s*(\d)", r"\1.\2", s)
    # Remove stray commas between numbers and hemisphere
    s = re.sub(r",", " ", s)
    m_h = re.search(r"([NSEW])", s, re.I)
    hemi = m_h.group(1).upper() if m_h else ("N" if is_lat is True else ("E" if is_lat is False else None))

    # Special typo pattern: "10°.00'.65\" N" -> decimal minutes 00.65' (only when dot is explicit!)
    m_typo = re.search(r"(\d{1,3})\s*°\s*\.?\s*(\d{1,2})\s*'\s*\.(\d{1,3})\s*\"?", s)
    if m_typo:
        deg = float(m_typo.group(1))
        mins = float(f"{m_typo.group(2)}.{m_typo.group(3)}")
        if mins < 60.0:
            dd = deg + mins / 60.0
            if hemi in ("S", "W"):
                dd = -dd
            return round(dd, 6)

    # Handle superscript-0 rendered as trailing '0' on degrees (spaced '120 54.87'N' OR fused '22029 3"N', '87051 54"E', '8006'E', '10011.9'N')
    raw_toks = re.findall(r"\d+(?:\.\d+)?", s)
    if not raw_toks:
        return None
    if "°" not in s:
        t0 = raw_toks[0]
        m_fused = re.match(r"^(\d{1,2})0(\d{1,2}(?:\.\d+)?)$", t0)
        if m_fused:
            d_cand = float(m_fused.group(1))
            m_cand = float(m_fused.group(2))
            deg_ok = (
                (is_lat is True and 5.0 <= d_cand <= 26.0)
                or (is_lat is False and 66.0 <= d_cand <= 96.0)
            )
            if deg_ok and m_cand < 60.0 and len(raw_toks) <= 2:
                raw_toks = [m_fused.group(1), m_fused.group(2)] + raw_toks[1:]

    nums = [float(x) for x in raw_toks]
    deg = nums[0]
    if is_lat is True and deg >= 50.0 and deg == int(deg) and int(deg) % 10 == 0 and 5.0 <= deg / 10.0 <= 26.0:
        deg = deg / 10.0
    elif is_lat is False and deg >= 600.0 and deg == int(deg) and int(deg) % 10 == 0 and 66.0 <= deg / 10.0 <= 96.0:
        deg = deg / 10.0

    if len(nums) == 1:
        dd = deg
    elif len(nums) == 2:
        if nums[1] >= 60.0:
            return None
        dd = deg + nums[1] / 60.0
    else:
        if nums[1] >= 60.0 or nums[2] >= 60.0:
            return None
        dd = deg + nums[1] / 60.0 + nums[2] / 3600.0

    if hemi in ("S", "W"):
        dd = -dd
    return round(dd, 6) if abs(dd) <= 180.0 else None


def _load_country_locator():
    """Load read-only Natural Earth 10m countries (WGS-84 + projected EPSG:3857 for clean distance)."""
    ne_path = REPO_ROOT / "data" / "raw" / "geo" / "ne_10m_admin_0_countries.geojson"
    if not ne_path.exists():
        return None
    gdf = gpd.read_file(ne_path)
    col = "ISO_A2_EH" if "ISO_A2_EH" in gdf.columns else "ISO_A2"
    gdf = gdf[[col, "geometry"]].rename(columns={col: "iso2"})
    gdf_m = gdf.to_crs(epsg=3857)
    return (gdf, gdf_m)


def _locate_country_iso2(lat: float, lon: float, ne_pair) -> str | None:
    if ne_pair is None:
        return None
    ne_gdf, ne_m = ne_pair
    pt = Point(lon, lat)
    hits = ne_gdf[ne_gdf.geometry.contains(pt)]
    if len(hits) > 0:
        iso = str(hits.iloc[0]["iso2"])
        if len(iso) == 2 and iso != "-99":
            return iso
    # Projected distance fallback (~80 km buffer for offshore islands/reefs/buoys)
    pt_m = gpd.GeoSeries([pt], crs="EPSG:4326").to_crs(epsg=3857).iloc[0]
    dists = ne_m.geometry.distance(pt_m)
    idx_min = int(dists.idxmin())
    if float(dists.iloc[idx_min]) <= 80_000.0:
        iso = str(ne_gdf.iloc[idx_min]["iso2"])
        if len(iso) == 2 and iso != "-99":
            return iso
    return None


# ---------------------------------------------------------------------------
# 1. BRAZIL — IBGE BC250 2025 WFS
# ---------------------------------------------------------------------------
def ibge_mark(name: str | None) -> str:
    """BC250 groups both classes under 'Farol ou farolete'. Never label by range."""
    if name and re.match(r"^farolete\b", name, re.I):
        return "minor_light"
    if name and re.match(r"^farol\b", name, re.I):
        return "lighthouse"
    return "farol_or_farolete"


def parse_br_ibge_bc250() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    p = RAW_DIR / "br_ibge_bc250" / "bc250_2025_hdv_sinalizacao_p.geojson"
    data = json.loads(p.read_text(encoding="utf-8"))
    rows: list[dict[str, Any]] = []
    for feat in data.get("features", []):
        props = feat.get("properties") or {}
        geom = feat.get("geometry") or {}
        coords = geom.get("coordinates") or [None, None]
        lat, lon = valid_lat_lon(coords[1], coords[0])
        fid = feat.get("id") or f"ibge_{len(rows)+1}"
        name = clean_text(props.get("nome"))
        rec = _base_record("br_ibge_bc250", str(fid), "BR", p)
        rec["name"] = name or f"IBGE Sinalizacao {fid}"
        rec["name_local"] = name
        rec["lat"], rec["lon"] = lat, lon
        rec["station_type"] = ibge_mark(name)
        op = clean_text(props.get("operacional"))
        rec["status"] = "active" if op == "Sim" else ("inactive" if op == "Não" else "unknown")
        rec["structure_desc"] = clean_text(props.get("tiposinal"))
        rec["date_semantics"] = "no_historical_date_in_source"
        rec["vintage_date"] = "2025"
        rows.append(rec)
    return rows, {"raw_features": len(data.get("features", [])), "named": sum(1 for r in rows if r["name_local"])}


# ---------------------------------------------------------------------------
# 2. COLOMBIA — DIMAR DATOSABIERTOS (Public + Private)
# ---------------------------------------------------------------------------
def parse_co_dimar() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    tipo_map = {
        "FARO": "lighthouse",
        "LUZ DE SECTORES": "sector_light",
        "BALIZA": "beacon",
        "ENFILACIÓN": "range_light",
        "ENFILACION": "range_light",
        "SEÑAL PUERTO": "port_light",
        "SENAL PUERTO": "port_light",
        "BOYA": "buoy",
        "BOYA AMARRE": "mooring_buoy",
        "RACON": "racon",
        "ESPEQUE": "spar_buoy",
    }
    rows: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    for sub, ownership in (("publica", "public"), ("privada", "private")):
        sub_dir = RAW_DIR / "co_dimar" / sub
        for pf in sorted(sub_dir.glob("page_*.json")):
            data = json.loads(pf.read_text(encoding="utf-8"))
            for feat in data.get("features", []):
                a = feat.get("attributes") or {}
                g = feat.get("geometry") or {}
                lat, lon = valid_lat_lon(g.get("y"), g.get("x"))
                if lat is None:
                    lat = parse_dms_value(a.get("Latitud"))
                    lon = parse_dms_value(a.get("Longitud_") or a.get("Longitud"))
                    lat, lon = valid_lat_lon(lat, lon)
                oid = a.get("OBJECTID")
                code = clean_text(a.get("Codigo"))
                sid = f"co_{ownership}_{code or oid}"
                rec = _base_record("co_dimar", sid, "CO", pf)
                name = clean_text(a.get("Nombre"))
                rec["name"] = name or sid
                rec["name_local"] = name
                rec["lat"], rec["lon"] = lat, lon
                raw_tipo = (clean_text(a.get("Tipo")) or "").upper()
                rec["station_type"] = tipo_map.get(raw_tipo, "aid_to_navigation")
                counts[rec["station_type"]] += 1
                rec["status"] = "active" if (a.get("Disponibilidad") or 0) > 0 else "unknown"
                rec["national_id"] = code
                rec["region"] = clean_text(a.get("Ubicacion"))
                alc = a.get("Alcance")
                if alc is not None and isinstance(alc, (int, float)) and 0 < float(alc) <= 60:
                    rec["nominal_range_nm"] = round(float(alc), 2)
                alt = a.get("Altitud")
                if alt is not None and isinstance(alt, (int, float)) and 0 < float(alt) <= 500:
                    rec["focal_height_m"] = round(float(alt), 2)
                desc = clean_text(a.get("Descripcion"))
                obs = clean_text(a.get("Observaciones"))
                rec["structure_desc"] = desc or obs
                # CRITICAL: Fecha_Ins_Cons_Rep is installation/construction/repair timestamp -> NEVER year_first_lit!
                ts = a.get("Fecha_Ins_Cons_Rep")
                if isinstance(ts, (int, float)) and ts > 0:
                    try:
                        dt = datetime.fromtimestamp(ts / 1000.0, tz=timezone.utc)
                        if 1900 <= dt.year <= 2026:
                            rec["year_install_or_repair"] = dt.year
                            rec["date_semantics"] = "dimar_fecha_ins_cons_rep_not_first_lit"
                            rec["date_evidence_quote"] = f"Fecha_Ins_Cons_Rep={dt.strftime('%Y-%m-%d')} ({ownership})"
                    except Exception:
                        pass
                if not rec["date_semantics"]:
                    rec["date_semantics"] = "no_historical_date_in_source"
                # Vintage from last_edited_date
                led = a.get("last_edited_date")
                if isinstance(led, (int, float)) and led > 0:
                    try:
                        rec["vintage_date"] = datetime.fromtimestamp(led / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
                    except Exception:
                        rec["vintage_date"] = "2025-2026"
                else:
                    rec["vintage_date"] = "2025-2026"
                rows.append(rec)
    return rows, {"total": len(rows), "by_type": dict(counts)}


# ---------------------------------------------------------------------------
# 3. ECUADOR — INOCAR / SUTPLA (AYUDAS_INOCAR_24)
# ---------------------------------------------------------------------------
def parse_ec_inocar() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    fam_map = {
        "FARO": "lighthouse",
        "LUZ DE SECTOR": "sector_light",
        "BALIZA": "beacon",
        "ENFILADA": "range_light",
        "BOYA": "buoy",
        "REFLECTOR DE RADAR": "radar_reflector",
        "MARCA AUXILIAR": "auxiliary_mark",
    }
    rows: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    sub_dir = RAW_DIR / "ec_inocar" / "ayudas_inocar_24"
    for pf in sorted(sub_dir.glob("page_*.json")):
        data = json.loads(pf.read_text(encoding="utf-8"))
        for feat in data.get("features", []):
            a = feat.get("attributes") or {}
            g = feat.get("geometry") or {}
            lat, lon = valid_lat_lon(a.get("LATITUD"), a.get("LONGITUD"))
            if lat is None:
                lat, lon = valid_lat_lon(g.get("y"), g.get("x"))
            oid = a.get("OBJECTID")
            sid = f"ec_inocar_{oid}"
            rec = _base_record("ec_inocar", sid, "EC", pf)
            name = clean_text(a.get("NOMBRE"))
            rec["name"] = name or sid
            rec["name_local"] = name
            rec["lat"], rec["lon"] = lat, lon
            raw_fam = (clean_text(a.get("FAMILIA")) or "").upper()
            rec["station_type"] = fam_map.get(raw_fam, "aid_to_navigation")
            counts[rec["station_type"]] += 1
            rec["status"] = "active"
            prov = clean_text(a.get("PROVINCIA"))
            ubic = clean_text(a.get("UBICACION"))
            rec["region"] = f"{prov} - {ubic}" if (prov and ubic) else (prov or ubic)
            rec["structure_desc"] = clean_text(a.get("CARTAS"))
            rec["date_semantics"] = "no_historical_date_in_source"
            rec["vintage_date"] = "2024"
            rows.append(rec)
    return rows, {"total": len(rows), "by_type": dict(counts)}


# ---------------------------------------------------------------------------
# 4. ARGENTINA — SHN GEOPORTAL WFS (SHN:faros — 73 official lighthouses)
# ---------------------------------------------------------------------------
def extract_ar_shn_dates(historia: str | None) -> dict[str, Any]:
    """Strictly separate first lighting ('librado/puesto al servicio') from construction dates in SHN Spanish prose."""
    out: dict[str, Any] = {
        "year_first_lit": None,
        "year_tower_built": None,
        "year_first_construction": None,
        "year_modernized": None,
        "date_semantics": "no_historical_date_in_source",
        "date_evidence_quote": None,
        "optic_maker": None,
    }
    if not historia:
        return out
    h = re.sub(r"\s+", " ", historia).strip()
    if re.search(r"Barbier[\s,]+B[ée]rnard\s*&\s*Turenne|Barbier[\s,]+B[ée]nard", h, re.I):
        out["optic_maker"] = "Barbier, Bénard & Turenne (Paris)"

    sents = re.split(r"(?<=[.;])\s+", h)
    first_lit_hits: list[tuple[int, str]] = []
    const_hits: list[tuple[int, str]] = []
    mod_hits: list[tuple[int, str]] = []

    lit_verb_re = re.compile(
        r"(?:librad[oa]\s+al\s+servicio|se\s+libr[óo]\s+al\s+servicio|liberado\s+al\s+servicio|"
        r"puest[oa]\s+en\s+servicio|entr[óo]\s+en\s+servicio|encendid[oa]\s+por\s+primera\s+vez|"
        r"comenz[óo]\s+a\s+funcionar|inici[óo]\s+su\s+servicio|fue\s+inaugurad[oa])",
        re.I,
    )
    const_verb_re = re.compile(
        r"(?:construcci[óo]n|construid[oa]|construy[óo]|levantad[oa]|erigid[oa]|trabajos\s+se\s+iniciaron|comenz[óo]\s+a\s+construirse)",
        re.I,
    )
    mod_verb_re = re.compile(r"(?:reemplaz|renovaci[óo]n|reparaci[óo]n|moderniz|transform[óo]\s+en)", re.I)

    last_year_seen: int | None = None
    for s in sents:
        yrs_in_sent = [int(y) for y in re.findall(r"\b(18\d{2}|19\d{2}|20[0-2]\d)\b", s)]
        # Check unambiguous first-lighting / service entry
        m_lit = lit_verb_re.search(s)
        if m_lit:
            # Find year closest to the lighting verb (prefer year right after or in same clause)
            after_txt = s[m_lit.start():]
            m_after = re.search(r"\b(18\d{2}|19\d{2}|20[0-2]\d)\b", after_txt)
            yr = None
            if m_after:
                yr = int(m_after.group(1))
            elif re.search(r"(?:del\s+mismo\s+a[ñn]o|de\s+ese\s+a[ñn]o|al\s+a[ñn]o\s+siguiente)", after_txt, re.I):
                if yrs_in_sent:
                    yr = yrs_in_sent[-1] + (1 if "siguiente" in after_txt.lower() else 0)
                elif last_year_seen:
                    yr = last_year_seen + (1 if "siguiente" in after_txt.lower() else 0)
            elif yrs_in_sent:
                # Clause like "el 1 de enero de 1892 fue librado al servicio"
                before_txt = s[:m_lit.start()]
                b_yrs = [int(y) for y in re.findall(r"\b(18\d{2}|19\d{2}|20[0-2]\d)\b", before_txt)]
                if b_yrs:
                    yr = b_yrs[-1]
            if yr and 1800 <= yr <= 2026:
                # Avoid attributing replacement-tower lighting if sentence explicitly says replacement
                if re.search(r"nuevo\s+faro|reemplazo|reemplazar\s+al\s+faro", s, re.I) and first_lit_hits:
                    mod_hits.append((yr, s[:180]))
                else:
                    first_lit_hits.append((yr, s[:180]))
        elif const_verb_re.search(s) and yrs_in_sent:
            # Exclude planning/law-authorization sentences unless actual construction/building
            if not re.search(r"(?:ley|orden[óo]|estudios|proyect[óo]|decidi[óo]|solicit[óo]|aprobada|pensada|antecedentes)", s, re.I):
                const_hits.append((yrs_in_sent[-1], s[:180]))
            elif re.search(r"se\s+iniciaron|comenz[óo]|termin[óo]|finalizaron", s, re.I):
                const_hits.append((yrs_in_sent[-1], s[:180]))
        elif mod_verb_re.search(s) and yrs_in_sent:
            mod_hits.append((yrs_in_sent[0], s[:180]))

        if yrs_in_sent:
            last_year_seen = yrs_in_sent[-1]

    quotes: list[str] = []
    sem_parts: list[str] = []
    if first_lit_hits:
        first_lit_hits.sort(key=lambda x: x[0])
        out["year_first_lit"] = first_lit_hits[0][0]
        quotes.append(first_lit_hits[0][1])
        sem_parts.append("shn_unambiguous_librado_o_puesto_en_servicio")
        if len(first_lit_hits) > 1 and first_lit_hits[-1][0] > first_lit_hits[0][0]:
            out["year_tower_built"] = first_lit_hits[-1][0]
            sem_parts.append("later_replacement_tower_noted")
    if const_hits:
        const_hits.sort(key=lambda x: x[0])
        if out["year_tower_built"] is None:
            out["year_tower_built"] = const_hits[0][0]
        if not quotes:
            quotes.append(const_hits[0][1])
        sem_parts.append("shn_construction_date_separate_from_first_lit")
    if mod_hits:
        mod_hits.sort(key=lambda x: x[0])
        out["year_modernized"] = mod_hits[0][0]

    if sem_parts:
        out["date_semantics"] = "; ".join(sem_parts)
        out["date_evidence_quote"] = " | ".join(quotes)[:260]
    return out


def parse_ar_shn_wfs() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    p = RAW_DIR / "ar_shn_wfs" / "shn_faros.geojson"
    data = json.loads(p.read_text(encoding="utf-8"))
    rows: list[dict[str, Any]] = []
    for feat in data.get("features", []):
        props = feat.get("properties") or {}
        geom = feat.get("geometry") or {}
        coords = geom.get("coordinates") or [None, None]
        lat, lon = valid_lat_lon(coords[1], coords[0])
        country = "AQ" if (lat is not None and lat <= -60.0) else "AR"
        fid = feat.get("id") or f"shn_{len(rows)+1}"
        rec = _base_record("ar_shn_wfs", str(fid), country, p)
        name = clean_text(props.get("OBJNAM"))
        rec["name"] = name or str(fid)
        rec["name_local"] = name
        rec["lat"], rec["lon"] = lat, lon
        rec["station_type"] = "lighthouse"
        sin_serv = props.get("SinServicio")
        rec["status"] = "inactive" if (sin_serv is True or (name and name.lower().startswith("ex faro"))) else "active"
        rec["adm_id"] = normalize_admiralty(props.get("NROINTERNACIONAL"))
        rec["light_characteristic"] = clean_text(props.get("NOCTURNA"))
        diurna = clean_text(props.get("DIURNA"))
        rec["structure_desc"] = diurna
        desc_tec = clean_text(props.get("DESCRIPTECNICA")) or ""
        rec["nominal_range_nm"] = _extract_float(r"alcance\s+nominal[^0-9]{0,15}(\d+(?:[.,]\d+)?)\s*milla", desc_tec)
        rec["focal_height_m"] = _extract_float(r"elevaci[óo]n[^0-9]{0,35}(\d+(?:[.,]\d+)?)\s*metro", desc_tec)
        if diurna:
            rec["tower_height_m"] = _extract_float(r"altura[^0-9]{0,12}(\d+(?:[.,]\d+)?)\s*m", diurna)
        dinfo = extract_ar_shn_dates(props.get("HISTORIA"))
        for k, v in dinfo.items():
            if v is not None:
                rec[k] = v
        rec["vintage_date"] = "2026-12"
        rows.append(rec)
    return rows, {
        "total": len(rows),
        "with_first_lit": sum(1 for r in rows if r["year_first_lit"] is not None),
        "with_tower_built": sum(1 for r in rows if r["year_tower_built"] is not None),
        "with_adm_id": sum(1 for r in rows if r["adm_id"] is not None),
    }


# ---------------------------------------------------------------------------
# 5. URUGUAY — SOHMA LAMINA 59 (2021 PDF)
# ---------------------------------------------------------------------------
def parse_uy_sohma() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    p = RAW_DIR / "uy_sohma" / "LAMINA_59_FAROS_DEL_URUGUAY_2021.pdf"
    txt = _pdftotext(p, layout=False)
    blocks = re.split(r"(?=N°\s*LISTA\s*DE\s*FAROS\s+\d+)", txt)
    rows: list[dict[str, Any]] = []
    for blk in blocks:
        m_nat = re.search(r"N°\s*LISTA\s*DE\s*FAROS\s+(\d+)", blk)
        if not m_nat:
            continue
        nat_id = m_nat.group(1)
        m_adm = re.search(r"N°\s*INTERNACIONAL\s+([A-Z]\s*-?\s*\d+(?:\.\d+)?)", blk)
        adm_id = normalize_admiralty(m_adm.group(1)) if m_adm else None
        m_lat = re.search(r"POSICI[ÓO]N:\s*([0-9°º'’.\s]+[NS])", blk)
        m_lon = re.search(r"([0-9]{2,3}°\s*[0-9]+(?:\.[0-9]+)?['’]\s*[EW])", blk)
        lat, lon = valid_lat_lon(
            parse_dms_value(m_lat.group(1)) if m_lat else None,
            parse_dms_value(m_lon.group(1)) if m_lon else None,
        )
        # Note: Cerro de Montevideo = 148 m confirms ALTURA in Lamina 59 is elevation/focal height above sea level!
        focal_m = _extract_float(r"ALTURA:\s*(\d+(?:[.,]\d+)?)\s*metro", blk)
        # Parse dual or single range (e.g., "B-23 Millas náuticas\nR-4 Millas náuticas" -> white 23 NM)
        m_rng_w = re.search(r"ALCANCE:\s*(?:B\s*-\s*)?(\d+(?:[.,]\d+)?)\s*Milla", blk, re.I)
        range_nm = float(m_rng_w.group(1).replace(",", ".")) if m_rng_w else None

        # STRICT DATE SEMANTICS: SOHMA Lamina 59 says "CONSTRUCCIÓN: Año YYYY" (or Original/Actual) -> NEVER year_first_lit!
        m_orig = re.search(r"Original\s+A[ñn]o\s+(\d{4})", blk, re.I)
        m_act = re.search(r"Actual\s+A[ñn]o\s+(\d{4})", blk, re.I)
        m_const = re.search(r"CONSTRUCCI[ÓO]N:\s*A[ñn]o\s+(\d{4})", blk, re.I)

        rec = _base_record("uy_sohma", f"uy_sohma_{nat_id}", "UY", p)
        rec["name"] = f"Faro Uruguay N° {nat_id}" + (f" ({adm_id})" if adm_id else "")
        rec["national_id"] = nat_id
        rec["adm_id"] = adm_id
        rec["lat"], rec["lon"] = lat, lon
        rec["station_type"] = "lighthouse"
        rec["status"] = "active"
        rec["focal_height_m"] = focal_m
        rec["nominal_range_nm"] = range_nm
        if m_orig and m_act:
            rec["year_first_construction"] = clean_year(m_orig.group(1))
            rec["year_tower_built"] = clean_year(m_act.group(1))
            rec["date_semantics"] = "sohma_construccion_original_and_actual_not_first_lit"
            rec["date_evidence_quote"] = f"CONSTRUCCIÓN: Original Año {m_orig.group(1)} / Actual Año {m_act.group(1)}"
        elif m_const:
            rec["year_tower_built"] = clean_year(m_const.group(1))
            rec["date_semantics"] = "sohma_construccion_not_first_lit"
            rec["date_evidence_quote"] = f"CONSTRUCCIÓN: Año {m_const.group(1)}"
        else:
            rec["date_semantics"] = "no_historical_date_in_source"
        rec["vintage_date"] = "2021"
        rows.append(rec)
    return rows, {"total": len(rows), "with_adm_id": sum(1 for r in rows if r["adm_id"])}


# ---------------------------------------------------------------------------
# 6. MOROCCO — Ministère de l'Équipement et de l'Eau (data.gov.ma XLSX, ODbL)
# ---------------------------------------------------------------------------
def parse_ma_equipement() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    p = RAW_DIR / "ma_equipement" / "phares-vf.xlsx"
    wb = openpyxl.load_workbook(p, data_only=True)
    ws = wb["Phares"]
    rows: list[dict[str, Any]] = []
    for idx, r in enumerate(ws.iter_rows(min_row=8, values_only=True), start=1):
        name = clean_text(r[0]) if len(r) > 0 else None
        if not name:
            continue
        reg = clean_text(r[1])
        prov = clean_text(r[2])
        ville = clean_text(r[3])
        raw_date = r[4]
        ptype = clean_text(r[5])
        char = clean_text(r[6])
        raw_rng = r[7]

        rec = _base_record("ma_equipement", f"ma_eq_{idx:03d}", "MA", p)
        rec["name"] = name
        rec["name_local"] = name
        # Official Excel contains NO coordinates -> explicitly NULL (zero invention!)
        rec["lat"], rec["lon"] = None, None
        rec["station_type"] = "major_lighthouse" if (ptype and "atterrissage" in ptype.lower()) else "lighthouse"
        rec["status"] = "active"
        rec["region"] = " / ".join(x for x in (reg, prov, ville) if x)
        rec["light_characteristic"] = char
        rec["structure_desc"] = f"Type: {ptype}" if ptype else None
        # Range: numeric or "W.16 R.12 G.11" -> white range
        if isinstance(raw_rng, (int, float)) and raw_rng > 0:
            rec["nominal_range_nm"] = round(float(raw_rng), 2)
        elif raw_rng is not None:
            m_w = re.search(r"W\.?\s*(\d+(?:\.\d+)?)", str(raw_rng), re.I)
            if m_w:
                rec["nominal_range_nm"] = round(float(m_w.group(1)), 2)

        yr = clean_year(raw_date, min_year=1700, max_year=2026)
        if yr is not None:
            # Operational 'Date de mise en service' without site-history prose mixes original lights (Cap Spartel 1864)
            # and replacement towers (Cap Boujdour 1956) -> store in year_station_established, NOT year_first_lit!
            rec["year_station_established"] = yr
            rec["date_semantics"] = "morocco_date_de_mise_en_service_operational_not_verified_first_lit"
            rec["date_evidence_quote"] = f"Date de mise en service={raw_date}"
        else:
            rec["date_semantics"] = "source_marked_NS_non_specifie"
        rec["vintage_date"] = "2024"
        rows.append(rec)
    return rows, {"total": len(rows), "with_commissioning_year": sum(1 for r in rows if r["year_station_established"])}


# ---------------------------------------------------------------------------
# 7. SOUTH KOREA — KHOA ENC Shapefiles (15130184 + 15130182) & Busan MOF CSV (15144073)
# ---------------------------------------------------------------------------
def parse_kr_khoa_and_busan(ne_gdf=None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    stats: dict[str, Any] = {}

    # 7a. KHOA 15130184 VI_LNDMRK_P.shp (EPSG:5179 -> EPSG:4326)
    p_lnd = RAW_DIR / "kr_khoa" / "khoa_15130184_lndmrk_20250811.zip"
    with tempfile.TemporaryDirectory() as td:
        with zipfile.ZipFile(p_lnd) as zf:
            for member in zf.namelist():
                fn = member.replace("\\", "/").split("/")[-1]
                if fn:
                    (Path(td) / fn).write_bytes(zf.read(member))
        shp = next(Path(td).glob("*.shp"))
        gdf = gpd.read_file(shp)
        if gdf.crs is not None:
            gdf = gdf.to_crs(epsg=4326)
        raw_n = len(gdf)

        # Keep strictly light-support structures (S-57 FUNCTN=33 -> FNN033) or explicit lighthouse names
        def _is_light_struct(row) -> bool:
            fn = str(row.get("functn") or "")
            if "FNN033" in fn:
                return True
            nm = f"{row.get('objnam') or ''} {row.get('nobjnm') or ''}".lower()
            return any(k in nm for k in ("등대", "lighthouse", "light"))

        mask = gdf.apply(_is_light_struct, axis=1)
        gdf_l = gdf[mask].copy()
        filtered_n = len(gdf_l)

        # Deduplicate multi-scale ENC cells (prefer highest enclev: 6 > 5 > 4 > 3 > 1, then named rows)
        gdf_l["_enclev_num"] = pd.to_numeric(gdf_l["enclev"], errors="coerce").fillna(0)
        gdf_l["_has_name"] = gdf_l["objnam"].notna().astype(int) + gdf_l["nobjnm"].notna().astype(int)
        gdf_l = gdf_l.sort_values(["_enclev_num", "_has_name"], ascending=[False, False])

        kept_pts: list[tuple[float, float, str]] = []
        lnd_cc_counts: Counter[str] = Counter()
        for _, row in gdf_l.iterrows():
            geom = row.geometry
            if geom is None or geom.is_empty:
                continue
            lat, lon = valid_lat_lon(geom.y, geom.x)
            if lat is None:
                continue
            en_name = clean_text(row.get("objnam"))
            ko_name = clean_text(row.get("nobjnm"))
            nm_key = (en_name or ko_name or "").lower()
            # Spatial dedupe across ENC usage bands (within ~40 m = 0.00036 deg)
            is_dup = False
            for klat, klon, knm in kept_pts:
                if abs(lat - klat) < 0.0004 and abs(lon - klon) < 0.00045:
                    if not nm_key or not knm or nm_key == knm:
                        is_dup = True
                        break
            if is_dup:
                continue
            kept_pts.append((lat, lon, nm_key))

            objnum = clean_text(row.get("objnum")) or clean_text(row.get("gid"))
            # KHOA Band-1/2 overview ENCs cover neighboring East & SE Asia (KP, JP, CN, ID, PH, MY, RU, TH, TW, VN, etc.)
            cc = _locate_country_iso2(lat, lon, ne_gdf) or "XX"
            lnd_cc_counts[cc] += 1
            rec = _base_record("kr_khoa_lndmrk", f"kr_khoa_{objnum}", cc, p_lnd)
            rec["name"] = en_name or ko_name or f"KHOA Light Support {objnum}"
            rec["name_local"] = ko_name
            rec["lat"], rec["lon"] = lat, lon
            rec["station_type"] = "lighthouse_or_tower"
            rec["status"] = "active"
            rec["national_id"] = objnum
            # Tower vertical length (verlen in meters) & height/elevation
            vl = row.get("verlen")
            if vl is not None and not pd.isna(vl):
                try:
                    v = float(vl)
                    if 0 < v <= 200:
                        rec["tower_height_m"] = round(v, 2)
                except ValueError:
                    pass
            el = row.get("elevat")
            if el is not None and not pd.isna(el):
                try:
                    v = float(el)
                    if 0 < v <= 500:
                        rec["focal_height_m"] = round(v, 2)
                except ValueError:
                    pass
            desc_parts = []
            c_code = clean_text(row.get("colour"))
            n_code = clean_text(row.get("natcon"))
            k_code = clean_text(row.get("catlmk"))
            if c_code:
                desc_parts.append(f"colour={S57_COLOURS.get(c_code, c_code)}")
            if n_code:
                desc_parts.append(f"material={S57_NATCON.get(n_code, n_code)}")
            if k_code:
                desc_parts.append(f"cat={S57_CATLMK.get(k_code, k_code)}")
            rec["structure_desc"] = "; ".join(desc_parts) if desc_parts else None
            # sordat is ENC survey/NTM date -> NEVER populate historical year_* fields!
            rec["date_semantics"] = "enc_survey_date_excluded_not_historical"
            rec["vintage_date"] = "2025-08-11"
            rows.append(rec)

        stats["kr_khoa_lndmrk"] = {
            "raw_s57_features": raw_n,
            "light_support_filtered": filtered_n,
            "multiscale_enc_deduped": len(kept_pts),
            "by_country": dict(lnd_cc_counts),
        }

    # 7b. KHOA 15130182 VI_LITFLT_P.shp (lightfloats / ODAS)
    p_flt = RAW_DIR / "kr_khoa" / "khoa_15130182_litflt_20250811.zip"
    with tempfile.TemporaryDirectory() as td:
        with zipfile.ZipFile(p_flt) as zf:
            for member in zf.namelist():
                fn = member.replace("\\", "/").split("/")[-1]
                if fn:
                    (Path(td) / fn).write_bytes(zf.read(member))
        shp = next(Path(td).glob("*.shp"))
        gdf2 = gpd.read_file(shp)
        if gdf2.crs is not None:
            gdf2 = gdf2.to_crs(epsg=4326)
        n_flt = 0
        for _, row in gdf2.iterrows():
            geom = row.geometry
            if geom is None or geom.is_empty:
                continue
            lat, lon = valid_lat_lon(geom.y, geom.x)
            objnum = clean_text(row.get("objnum")) or clean_text(row.get("gid"))
            rec = _base_record("kr_khoa_litflt", f"kr_litflt_{objnum}", "KR", p_flt)
            en_name = clean_text(row.get("objnam"))
            ko_name = clean_text(row.get("nobjnm"))
            rec["name"] = en_name or ko_name or f"KHOA Lightfloat {objnum}"
            rec["name_local"] = ko_name
            rec["lat"], rec["lon"] = lat, lon
            rec["station_type"] = "lightfloat_or_odas"
            rec["status"] = "active"
            rec["national_id"] = objnum
            rec["structure_desc"] = clean_text(row.get("inform"))
            rec["date_semantics"] = "enc_survey_date_excluded_not_historical"
            rec["vintage_date"] = "2025-08-11"
            rows.append(rec)
            n_flt += 1
        stats["kr_khoa_litflt"] = {"total": n_flt}

    # 7c. Busan Regional MOF CSV (15144073)
    p_bus = RAW_DIR / "kr_mof_busan" / "mof_busan_15144073_aton_20250623.csv"
    raw_bytes = p_bus.read_bytes()
    df_b = None
    for enc in ("utf-8-sig", "cp949", "euc-kr"):
        try:
            df_b = pd.read_csv(io.BytesIO(raw_bytes), encoding=enc)
            break
        except Exception:
            pass
    assert df_b is not None, "Could not decode Busan MOF CSV"
    b_types: Counter[str] = Counter()
    for _, row in df_b.iterrows():
        seq = clean_text(row.get("순번"))
        nm = clean_text(row.get("이름"))
        use = clean_text(row.get("사용 유무"))
        addr = clean_text(row.get("주소"))
        pos = clean_text(row.get("위치")) or ""
        lat = lon = None
        parts = [x.strip() for x in pos.split(",")]
        if len(parts) == 2:
            lat, lon = valid_lat_lon(parse_dms_value(parts[0]), parse_dms_value(parts[1]))
        rec = _base_record("kr_mof_busan", f"kr_busan_{seq}", "KR", p_bus)
        rec["name"] = nm or f"Busan AtoN {seq}"
        rec["name_local"] = nm
        rec["lat"], rec["lon"] = lat, lon
        if nm and "등부표" in nm:
            st = "buoy"
        elif nm and "등대" in nm:
            st = "lighthouse"
        elif nm and "등주" in nm:
            st = "lighted_pillar_beacon"
        elif nm and "등표" in nm:
            st = "beacon"
        elif nm and "부표" in nm:
            st = "buoy"
        else:
            st = "aid_to_navigation"
        rec["station_type"] = st
        b_types[st] += 1
        rec["status"] = "active" if use == "Y" else ("inactive" if use == "N" else "unknown")
        rec["national_id"] = seq
        rec["region"] = addr
        rec["date_semantics"] = "no_historical_date_in_source"
        rec["vintage_date"] = "2025-06-23"
        rows.append(rec)
    stats["kr_mof_busan"] = {"total": len(df_b), "by_type": dict(b_types)}
    return rows, stats


# ---------------------------------------------------------------------------
# 8. TAIWAN — MOTCMPB (36 official lighthouses)
# ---------------------------------------------------------------------------
def extract_tw_dates(hist: str) -> dict[str, Any]:
    """Strictly separate original lighting ('點燈啟用' without rebuild prefix) vs construction ('完工'/'建造') vs rebuild."""
    out: dict[str, Any] = {
        "year_first_lit": None,
        "year_tower_built": None,
        "year_first_construction": None,
        "year_station_established": None,
        "year_modernized": None,
        "date_semantics": "no_historical_date_in_source",
        "date_evidence_quote": None,
    }
    if not hist:
        return out
    sents = re.split(r"[。；]", hist)
    lit_cands: list[tuple[int, str]] = []
    built_cands: list[tuple[int, str]] = []
    orig_const_cands: list[tuple[int, str]] = []
    est_cands: list[tuple[int, str]] = []
    mod_cands: list[tuple[int, str]] = []

    rebuild_ctx_re = re.compile(r"重建|另建|改建|遷建|移建|修復|重新|新塔|整修")
    non_lh_re = re.compile(r"船難|觸礁|失事|古蹟|歷史建築|開放供民眾|參觀|颱風|炸除|炸毀|炸燬|停運|停止運轉|關閉")

    for s in sents:
        s = s.strip()
        if not s:
            continue
        # Match year phrases like "西元1935年(日昭和10年)5月1日點燈啟用" or "西元1883 (清光緒9年) ...建造"
        for m in re.finditer(r"(?:西元)?(1[789]\d{2}|20[0-2]\d)\s*(?:年)?(?:\s*\([^\)]{1,18}\)\s*(?:年)?)?(?:\s*\d{1,2}月(?:\d{1,2}日)?)?([^，。；]{0,28})", s):
            yr = int(m.group(1))
            tail = m.group(2)
            clause = s[max(0, m.start() - 20):min(len(s), m.end() + 15)]
            if non_lh_re.search(tail) and not re.search(r"點燈|發光|啟用|完工|建造|興建|設立|創建|始建", tail):
                continue
            is_rebuild = bool(rebuild_ctx_re.search(clause))
            if re.search(r"點燈|發光|放光|啟用", tail):
                if is_rebuild:
                    mod_cands.append((yr, clause.strip()))
                    if re.search(r"重建|另建|改建|遷建|移建|新塔", clause):
                        built_cands.append((yr, clause.strip()))
                else:
                    lit_cands.append((yr, clause.strip()))
                    if "完工" in tail:
                        built_cands.append((yr, clause.strip()))
            elif re.search(r"始建|創建", clause):
                orig_const_cands.append((yr, clause.strip()))
            elif re.search(r"完工|建造|興建|落成|建置", tail):
                if is_rebuild:
                    built_cands.append((yr, clause.strip()))
                else:
                    built_cands.append((yr, clause.strip()))
            elif re.search(r"設立|建立", tail):
                est_cands.append((yr, clause.strip()))

    # Also catch prefix pattern "創建於西元1796年" / "始建於西元1778年"
    for m in re.finditer(r"(?:創建於|始建於)\s*(?:西元)?(1[789]\d{2}|20[0-2]\d)\s*年", hist):
        orig_const_cands.append((int(m.group(1)), m.group(0)))

    quotes: list[str] = []
    sems: list[str] = []
    earliest_any_const = min([x[0] for x in (orig_const_cands + built_cands)], default=None)

    if lit_cands:
        lit_cands.sort(key=lambda x: x[0])
        # Anti-rebuilt-tower guard: only assign year_first_lit if NO earlier tower construction exists >2 yrs prior
        if earliest_any_const is None or lit_cands[0][0] <= earliest_any_const + 2:
            out["year_first_lit"] = lit_cands[0][0]
            quotes.append(lit_cands[0][1])
            sems.append("motcmpb_unambiguous_first_lighting")
        else:
            mod_cands.append(lit_cands[0])
            sems.append("motcmpb_later_lighting_excluded_from_first_lit")

    if orig_const_cands:
        orig_const_cands.sort(key=lambda x: x[0])
        out["year_first_construction"] = orig_const_cands[0][0]
        quotes.append(orig_const_cands[0][1])
        sems.append("motcmpb_original_predecessor_construction")

    if built_cands:
        built_cands.sort(key=lambda x: x[0])
        out["year_tower_built"] = built_cands[-1][0]  # latest built/rebuilt tower if multiple
        if len(built_cands) > 1 and out["year_first_construction"] is None:
            out["year_first_construction"] = built_cands[0][0]
        if not quotes:
            quotes.append(built_cands[-1][1])
        sems.append("motcmpb_tower_construction_not_first_lit")

    if est_cands and out["year_first_lit"] is None:
        est_cands.sort(key=lambda x: x[0])
        out["year_station_established"] = est_cands[0][0]
        if not quotes:
            quotes.append(est_cands[0][1])
        sems.append("motcmpb_established_not_first_lit")

    if mod_cands:
        mod_cands.sort(key=lambda x: x[0])
        out["year_modernized"] = mod_cands[-1][0]

    if sems:
        out["date_semantics"] = "; ".join(dict.fromkeys(sems))
        out["date_evidence_quote"] = " | ".join(dict.fromkeys(quotes))[:260]
    return out


def parse_tw_motcmpb() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    tw_dir = RAW_DIR / "tw_motcmpb"
    for f in sorted(tw_dir.glob("detail_*.html")):
        lid = f.stem.replace("detail_", "")
        h = html_lib.unescape(f.read_text(encoding="utf-8", errors="ignore"))
        t = re.sub(r"<[^>]+>", "\n", re.sub(r"<script[^>]*>.*?</script>|<style[^>]*>.*?</style>", " ", h, flags=re.S | re.I))
        lines = [l.strip() for l in t.splitlines() if l.strip()]
        title = lines[0].split("—")[0].strip() if lines else lid

        def _val_after(label: str) -> str | None:
            for i, l in enumerate(lines):
                if l.startswith(label):
                    # Strip optional parenthetical qualifiers like "(WGS84)" before colon
                    rem = re.sub(r"^\([^)]*\)", "", l[len(label):]).strip(":： ")
                    if rem:
                        return rem
                    if i + 1 < len(lines):
                        return lines[i + 1]
            return None

        raw_lat = _val_after("北緯")
        raw_lon = _val_after("東經")
        # Fix MOTCMPB typo "120° 21'.991" -> "120° 21.991'"
        if raw_lat:
            raw_lat = re.sub(r"(\d+)'\.(\d+)", r"\1.\2'", raw_lat) + " N"
        if raw_lon:
            raw_lon = re.sub(r"(\d+)'\.(\d+)", r"\1.\2'", raw_lon) + " E"
        lat, lon = valid_lat_lon(parse_dms_value(raw_lat), parse_dms_value(raw_lon))

        idx_lat = next((i for i, l in enumerate(lines) if "北緯" in l), -1)
        idx_start = next((i for i, l in enumerate(lines) if "噗浪" in l), max(0, idx_lat - 10))
        hist = " ".join(lines[idx_start + 1:idx_lat]) if idx_lat > idx_start else ""

        rec = _base_record("tw_motcmpb", f"tw_motcmpb_{lid}", "TW", f)
        rec["name"] = title
        rec["name_local"] = title
        rec["lat"], rec["lon"] = lat, lon
        rec["station_type"] = "beacon" if "燈杆" in title else "lighthouse"
        rec["status"] = "inactive" if ("關閉" in hist and "高美" in title) else "active"
        rec["light_characteristic"] = clean_text(_val_after("燈質"))
        rec["focal_height_m"] = _extract_float(r"(\d+(?:\.\d+)?)\s*公尺", _val_after("燈高") or "")
        rec["nominal_range_nm"] = _extract_float(r"(\d+(?:\.\d+)?)\s*浬", _val_after("公稱光程") or "")
        struct = clean_text(_val_after("構造及高度"))
        rec["structure_desc"] = struct
        if struct:
            rec["tower_height_m"] = _extract_float(r"(\d+(?:\.\d+)?)\s*公尺", struct)
        rec["region"] = clean_text(_val_after("地址"))

        dinfo = extract_tw_dates(hist)
        for k, v in dinfo.items():
            if v is not None:
                rec[k] = v
        rec["vintage_date"] = "2026-12"
        rows.append(rec)

    return rows, {
        "total": len(rows),
        "with_coords": sum(1 for r in rows if r["lat"] is not None),
        "with_first_lit": sum(1 for r in rows if r["year_first_lit"] is not None),
        "with_tower_built": sum(1 for r in rows if r["year_tower_built"] is not None),
    }


# ---------------------------------------------------------------------------
# 9. JAPAN — JCG List of Lights Supplements (Vol. 1 & 2, 2025-2026) + Meiji 64
# ---------------------------------------------------------------------------
def parse_jp_jcg(ne_gdf: gpd.GeoDataFrame | None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    # 9a. Supplements Vol 1 & Vol 2 — deduplicate by (vol, aid_no) keeping latest vintage_date
    sup_dir = RAW_DIR / "jp_jcg" / "supplements"
    latest_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    raw_entries = 0

    for pdf in sorted(sup_dir.glob("*.pdf")):
        m_fn = re.search(r"(\d{4})_([12])-(\d+)", pdf.name)
        vol = m_fn.group(2) if m_fn else "1"
        txt = _pdftotext(pdf, layout=True)
        m_dt = re.search(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日\s*発行", txt)
        issue_date = f"{int(m_dt.group(1)):04d}-{int(m_dt.group(2)):02d}-{int(m_dt.group(3)):02d}" if m_dt else "2026"

        lines = txt.splitlines()
        i = 0
        while i < len(lines):
            ln = lines[i]
            # Match start of an entry: leading index integer + 4-digit (optional .digit) aid number + name
            m_hdr = re.match(r"^\s*(\d{1,4})\s+(\d{4}(?:\.\d+)?)\s+(.+?)\s*$", ln)
            if not m_hdr:
                i += 1
                continue
            aid_no = m_hdr.group(2)
            name_part = m_hdr.group(3).strip()
            # Gather continuation lines until next entry header or page footer
            block_lines = [ln]
            j = i + 1
            while j < len(lines):
                nxt = lines[j]
                if re.match(r"^\s*\d{1,4}\s+\d{4}(?:\.\d+)?\s+\S", nxt):
                    break
                if re.match(r"^\s*\d+\s*号－\d+", nxt) or "索引番号" in nxt or "灯台表第" in nxt:
                    break
                block_lines.append(nxt)
                j += 1
            i = j
            raw_entries += 1
            blk = "\n".join(block_lines)

            # Parse lat & lon (e.g. "43 13.0N" and "140 19.6E")
            m_lat = re.search(r"\b(\d{1,2}\s+\d{1,2}(?:\.\d+)?[NS])\b", blk)
            m_lon = re.search(r"\b(\d{2,3}\s+\d{1,2}(?:\.\d+)?[EW])\b", blk)
            lat, lon = valid_lat_lon(
                parse_dms_value(m_lat.group(1)) if m_lat else None,
                parse_dms_value(m_lon.group(1)) if m_lon else None,
            )

            # Parse Admiralty ID (appears in Vol. 2 on line 2, e.g. "M4334", "F2554")
            adm_id = None
            if len(block_lines) > 1:
                m_adm = re.match(r"^\s*([A-Z]\d{4}(?:\.\d+)?)\b", block_lines[1])
                if m_adm:
                    adm_id = normalize_admiralty(m_adm.group(1))

            # Characteristic (IALA ASCII pattern right after lat)
            char_val = None
            m_ch = re.search(
                r"[NS]\s+((?:Fl|Iso|Oc|LFl|Q|VQ|UQ|F|Mo|Al|FFl)(?:\s*\([^)]+\))?(?:\s+[WRGBY]+)?(?:\s+\d+(?:\.\d+)?s)?)",
                blk,
            )
            if m_ch:
                char_val = clean_text(m_ch.group(1))

            # Status from 備考
            status = "active"
            if "廃止" in blk or "削除" in blk:
                status = "decommissioned"
            elif "新設" in blk:
                status = "active_newly_established"

            # Focal height & range on the lat line (numeric columns after char)
            focal_m = range_nm = tower_m = None
            if m_lat:
                lat_line = next((l for l in block_lines if m_lat.group(1) in l), "")
                after_lat = lat_line[lat_line.find(m_lat.group(1)) + len(m_lat.group(1)):]
                # Remove characteristic token first
                if char_val and char_val in after_lat:
                    after_lat = after_lat[after_lat.find(char_val) + len(char_val):]
                nums = re.findall(r"\b(\d+(?:\.\d+)?)\b", after_lat)
                if len(nums) >= 2:
                    f_cand, r_cand = float(nums[0]), float(nums[1])
                    if 0 < f_cand <= 400:
                        focal_m = round(f_cand, 2)
                    if 0 < r_cand <= 50:
                        range_nm = round(r_cand, 2)
                elif len(nums) == 1:
                    # Buoy often has blank focal height and single range column
                    r_cand = float(nums[0])
                    if 0 < r_cand <= 50:
                        range_nm = round(r_cand, 2)

            if m_lon:
                lon_line = next((l for l in block_lines if m_lon.group(1) in l), "")
                # Tower height appears near right column on lon line (e.g. "5", "4.7", "19")
                m_th = re.search(r"\s{4,}(\d+(?:\.\d+)?)\s*(?:$|[^\d°])", lon_line[lon_line.find(m_lon.group(1)) + len(m_lon.group(1)):])
                if m_th:
                    tv = float(m_th.group(1))
                    if 0.5 <= tv <= 150:
                        tower_m = round(tv, 2)

            # Separate Japanese local name vs Romaji if both present on line 1
            m_split = re.match(r"^([^\x00-\x7f]+)\s+([A-Za-z0-9].*)$", name_part)
            if m_split:
                name_local = m_split.group(1).strip()
                name_en = m_split.group(2).strip()
            else:
                name_local = name_part if re.search(r"[^\x00-\x7f]", name_part) else None
                name_en = name_part

            # Classify station type
            low_n = name_part.lower()
            if "灯浮標" in name_part or "buoy" in low_n:
                st = "buoy"
            elif "灯台" in name_part or "lighthouse" in low_n:
                st = "lighthouse"
            elif "灯標" in name_part or "beacon" in low_n:
                st = "beacon"
            elif "導灯" in name_part or "leading" in low_n:
                st = "range_light"
            elif "照射灯" in name_part:
                st = "sector_light"
            else:
                st = "light_aid"

            # Country: Vol 1 = JP; Vol 2 = spatial lookup via Natural Earth (never mislabel KR/PH/CN as JP!)
            if vol == "1":
                country = "JP"
            else:
                country = _locate_country_iso2(lat, lon, ne_gdf) if lat is not None else None
                if not country:
                    country = "JP" if (adm_id and adm_id.startswith("M") and lat and lat > 24 and lon and lon > 129) else "XX"

            key = (vol, aid_no)
            prev = latest_by_key.get(key)
            if prev is not None and prev["vintage_date"] > issue_date:
                continue

            rec = _base_record("jp_jcg_supplements", f"jp_jcg_v{vol}_{aid_no}", country, pdf)
            rec["name"] = name_en
            rec["name_local"] = name_local
            rec["lat"], rec["lon"] = lat, lon
            rec["station_type"] = st
            rec["status"] = status
            rec["adm_id"] = adm_id
            rec["national_id"] = f"V{vol}-{aid_no}"
            rec["focal_height_m"] = focal_m
            rec["tower_height_m"] = tower_m
            rec["nominal_range_nm"] = range_nm
            rec["light_characteristic"] = char_val
            rec["date_semantics"] = "jcg_supplement_notice_date_not_first_lit"
            rec["vintage_date"] = issue_date
            latest_by_key[key] = rec

    sup_rows = list(latest_by_key.values())
    rows.extend(sup_rows)

    # 9b. JCG Meiji-Era Surviving Lighthouses (64 historic lighthouses)
    p_meiji = RAW_DIR / "jp_jcg" / "meiji_top.html"
    h_m = p_meiji.read_text(encoding="utf-8", errors="ignore")
    tr_list = re.findall(r"<tr[^>]*>(.*?)</tr>", h_m, re.S | re.I)
    cur_kanku = None
    meiji_n = 0
    for tr in tr_list[1:]:
        cells = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c)).strip() for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.S | re.I)]
        if len(cells) >= 3 and "管区" in cells[0]:
            cur_kanku = cells[0]
            name_jp = cells[1]
            loc_jp = cells[2]
        elif len(cells) >= 2 and cells[0]:
            name_jp = cells[0]
            loc_jp = cells[1]
        else:
            continue
        if not name_jp or name_jp == "標識名":
            continue
        meiji_n += 1
        rec = _base_record("jp_jcg_meiji", f"jp_meiji_{meiji_n:03d}", "JP", p_meiji)
        rec["name"] = name_jp
        rec["name_local"] = name_jp
        rec["lat"], rec["lon"] = None, None
        rec["station_type"] = "historic_lighthouse"
        rec["status"] = "active"
        rec["region"] = f"{cur_kanku} / {loc_jp}" if cur_kanku else loc_jp
        # Meiji era is 1868-1912 -> do NOT invent an exact year!
        rec["date_semantics"] = "meiji_era_1868_1912_exact_year_not_tabulated"
        rec["date_evidence_quote"] = f"明治期灯台一覧 ({cur_kanku}, {loc_jp})"
        rec["vintage_date"] = "2026"
        rows.append(rec)

    return rows, {
        "supplements_raw_entries": raw_entries,
        "supplements_deduped": len(sup_rows),
        "supplements_by_country": dict(Counter(r["country"] for r in sup_rows)),
        "meiji_historic": meiji_n,
    }


# ---------------------------------------------------------------------------
# 10. INDIA — DGLL (211 HTML pages + Official Master Ledger PDFs across 9 Directorates)
# ---------------------------------------------------------------------------
def extract_dgll_dates(html_prose: str, ledger_text: str) -> dict[str, Any]:
    """Strictly separate DGLL multi-generation history (first lighting) vs predecessor construction vs Master Ledger Date of commissioning.

    Anti-contamination guards:
    - Rejects decade/century expressions ('1800's', '1860‟s', '1950s').
    - Never equates 'constructed'/'built'/'erected' or 'provided'/'established' with 'year_first_lit'.
    - Rejects replacement-tower commissioning sentences ('new light', 'new lighthouse', 'replacing', 'present tower', etc.)
      and checks the full HTML narrative for any earlier operational light/tower (>4 yrs earlier) so a replacement
      commissioning date can NEVER pollute 'year_first_lit'.
    """
    out: dict[str, Any] = {
        "year_first_lit": None,
        "year_tower_built": None,
        "year_station_established": None,
        "year_first_construction": None,
        "year_modernized": None,
        "date_semantics": "no_historical_date_in_source",
        "date_evidence_quote": None,
    }
    quotes: list[str] = []
    sems: list[str] = []
    yr_re = r"\b(1[789]\d{2}|20[0-2]\d)(?!\s*['’‟\"]?s\b)"

    # A. Check Master Ledger PDF 'Date of commissioning' (often current tower, e.g. Chennai 10-01-1977!)
    ledger_comm_yr: int | None = None
    ledger_comm_quote: str | None = None
    if ledger_text:
        lines = ledger_text.splitlines()
        for i, ln in enumerate(lines):
            low = ln.lower()
            if "date of commissioning" in low or re.search(r"^\s*\d{2}\.\s*commissioned", low):
                win = " | ".join(l.strip() for l in lines[max(0, i - 2):min(len(lines), i + 2)] if l.strip())
                if any(bad in win.lower() for bad in ("dgps", "radar", "solar", "battery", "engine", "racon", "nais", "generator", "ups")):
                    continue
                m_yr = re.search(yr_re, win)
                if m_yr:
                    ledger_comm_yr = int(m_yr.group(1))
                    ledger_comm_quote = re.sub(r"\s+", " ", win)[:180]
                    break
        m_estd = re.search(rf"\bEstd\.?\s*[:\-]?\s*{yr_re}", ledger_text[:600], re.I)
        if m_estd:
            eyr = int(m_estd.group(1))
            out["year_station_established"] = eyr
            quotes.append(m_estd.group(0))
            sems.append("dgll_ledger_estd_not_assumed_first_lit")

    # B. Parse HTML historical prose for explicit first-lighting vs predecessor construction vs rebuild
    first_lit_hits: list[tuple[int, str]] = []
    built_hits: list[tuple[int, str]] = []
    first_const_hits: list[tuple[int, str]] = []
    est_hits: list[tuple[int, str]] = []
    earlier_operational_yrs: list[int] = []
    earliest_pred_yr: int | None = None

    replace_guard_re = re.compile(
        r"(?:new\s+(?:tower|light|lighthouse)|present\s+(?:tower|light|lighthouse)|rebuilt|replaced|replacing|"
        r"earlier\s+(?:light|occulting|tower)|previous\s+(?:light|tower)|in\s+place\s+of|moderniz|dgps|radar|solar|4th|3rd|2nd)",
        re.I,
    )

    if html_prose:
        # Explicit multi-generation pattern (e.g. "1st Lighthouse (1796) :- ... functioned")
        m_1st = re.search(rf"1st\s+light\s*house\s*\(?\s*{yr_re}\s*\)?", html_prose, re.I)
        if m_1st:
            yr1 = int(m_1st.group(1))
            earliest_pred_yr = yr1
            win1 = html_prose[max(0, m_1st.start() - 10):m_1st.end() + 90].strip()
            if re.search(r"function|lit|exhibit|illuminat|commission", win1, re.I):
                first_lit_hits.append((yr1, win1))
            else:
                first_const_hits.append((yr1, win1))

        sents = re.split(r"(?<=[.!?])\s+", html_prose)
        for s in sents:
            low_s = s.lower()
            # Skip non-lighthouse historical/monument prose
            if re.search(r"\b(?:nawab|raja|king|serfoji|temple|monument|battle|chola|british\s+captured|conquered|shipyard|vessel)\b", low_s) and not re.search(r"light\s*house|beacon|lantern|wick\s+lamp|light\s+was|beamed\s+light", low_s):
                continue

            # Track any earlier operational predecessor light/tower year in this station's narrative
            # (excluding unlit flagstaffs and demolished unlit beacons like Khanderi 1852)
            if (
                re.search(r"\b(?:old\s+light\s*house|earlier\s+light|wick\s+lamp|oil\s+lamp|lighted\s+beacon|flashing\s+light|occulting\s+light|trestle\s+tower|steel\s+mast|first\s+light\s*house)\b", low_s)
                and not re.search(r"\b(?:demolished\s+immediately|flagstaff)\b", low_s)
            ):
                for ym in re.finditer(yr_re, s):
                    earlier_operational_yrs.append(int(ym.group(1)))

            # 1) Explicit UNAMBIGUOUS first-lighting phrases (lighting verb REQUIRED!)
            m_fl = re.search(
                rf"(?:first\s+(?:light\s*house|light|beacon)[^.]{{0,55}}?(?:exhibit(?:ed|ing)|illuminated|lit\b|functioned|beamed\s+light|commissioned)[^.]{{0,35}}?{yr_re}|"
                rf"(?:light\s*house|light)[^.]{{0,45}}?(?:first\s+beamed\s+light|put\s+in\s*to\s+service|commissioned\s+in\s*to\s+service|"
                rf"exhibit(?:ed|ing)\s+(?:a\s+)?light|first\s+lit|was\s+lit\s+on|lit\s+on|illuminated\s+(?:with|on)|light\s+since)[^.]{{0,40}}?{yr_re}|"
                rf"lighted\s+beacon\s+existed[^.]{{0,45}}?since\s+{yr_re}|"
                rf"initially\s+in\s+{yr_re}[^.]{{0,90}}?(?:wick\s+lamp|oil\s+lamp|lantern)[^.]{{0,60}}?exhibited)",
                s, re.I,
            )
            if m_fl:
                yr = int(next(g for g in m_fl.groups() if g is not None))
                if not replace_guard_re.search(s) and not re.search(r"\baround\b|\bcirca\b", low_s):
                    first_lit_hits.append((yr, s[:190]))
                elif replace_guard_re.search(s):
                    built_hits.append((yr, s[:190]))

            # 2) Explicit predecessor construction ("first lighthouse/beacon was constructed/built/erected in YEAR") -> year_first_construction
            m_fc = re.search(
                rf"(?:first|old)\s+(?:light\s*house|beacon|tower)[^.]{{0,55}}?(?:constructed|built|erected)[^.]{{0,35}}?{yr_re}",
                s, re.I,
            )
            if m_fc and not re.search(r"\baround\b", low_s):
                first_const_hits.append((int(m_fc.group(1)), s[:190]))

            # 3) Explicit establishment/provision without lighting verb -> year_station_established
            m_es = re.search(
                rf"(?:first\s+(?:light\s*house|beacon)[^.]{{0,45}}?(?:established|provided)[^.]{{0,25}}?{yr_re}|"
                rf"established\s+(?:the\s+)?first\s+(?:light\s*house|beacon)[^.]{{0,30}}?{yr_re})",
                s, re.I,
            )
            if m_es:
                est_hits.append((int(m_es.group(1) or m_es.group(2)), s[:190]))

            # 4) General tower construction/completion -> year_tower_built
            m_bt = re.search(
                rf"(?:tower|light\s*house)[^.]{{0,45}}?(?:was\s+built|was\s+constructed|constructed|completed|erected)[^.]{{0,35}}?{yr_re}",
                s, re.I,
            )
            if m_bt:
                built_hits.append((int(m_bt.group(1)), s[:190]))

    earliest_any_op = min(earlier_operational_yrs, default=None)
    if first_const_hits:
        first_const_hits.sort(key=lambda x: x[0])
        out["year_first_construction"] = first_const_hits[0][0]
        if earliest_pred_yr is None or first_const_hits[0][0] < earliest_pred_yr:
            earliest_pred_yr = first_const_hits[0][0]

    if first_lit_hits:
        first_lit_hits.sort(key=lambda x: x[0])
        cand_yr, cand_q = first_lit_hits[0]
        # Cross-prose anti-rebuilt-tower guard: reject if an earlier operational light/tower exists >4 years prior!
        if (earliest_any_op is None or cand_yr <= earliest_any_op + 4) and (
            out["year_first_construction"] is None or cand_yr <= out["year_first_construction"] + 4
        ):
            out["year_first_lit"] = cand_yr
            quotes.append(cand_q)
            sems.append("dgll_html_explicit_first_lighting")
        else:
            out["year_modernized"] = cand_yr
            sems.append("dgll_html_later_commissioning_excluded_earlier_predecessor_exists")
            quotes.append(cand_q)

    if out["year_first_construction"] is not None:
        if not quotes:
            quotes.append(first_const_hits[0][1])
        sems.append("dgll_html_first_predecessor_construction_not_first_lit")

    if est_hits and out["year_first_lit"] is None:
        est_hits.sort(key=lambda x: x[0])
        out["year_station_established"] = est_hits[0][0]
        if not quotes:
            quotes.append(est_hits[0][1])
        sems.append("dgll_html_established_or_provided_not_first_lit")

    if built_hits:
        built_hits.sort(key=lambda x: x[0])
        out["year_tower_built"] = built_hits[-1][0]
        if not quotes:
            quotes.append(built_hits[-1][1])
        sems.append("dgll_html_tower_built")

    if ledger_comm_yr is not None:
        if (earliest_pred_yr is not None and ledger_comm_yr > earliest_pred_yr) or (
            out["year_first_lit"] is not None and ledger_comm_yr > out["year_first_lit"] + 2
        ):
            if out["year_tower_built"] is None:
                out["year_tower_built"] = ledger_comm_yr
            sems.append("dgll_ledger_commissioning_current_rebuilt_tower")
        else:
            if out["year_station_established"] is None:
                out["year_station_established"] = ledger_comm_yr
            sems.append("dgll_ledger_date_of_commissioning_not_assumed_first_lit")
        if ledger_comm_quote:
            quotes.append(ledger_comm_quote)

    if sems:
        out["date_semantics"] = "; ".join(dict.fromkeys(sems))
        out["date_evidence_quote"] = " | ".join(dict.fromkeys(quotes))[:260]
    return out


def parse_in_dgll() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    idx_path = RAW_DIR / "in_dgll" / "index.json"
    idx_data = json.loads(idx_path.read_text(encoding="utf-8"))
    rows: list[dict[str, Any]] = []
    pdf_parsed = 0
    pdf_text_empty = 0

    for item in idx_data.get("stations", []):
        if item.get("error") or not item.get("html_path"):
            continue
        slug = item["slug"]
        h_path = REPO_ROOT / item["html_path"]
        p_path = (REPO_ROOT / item["pdf_path"]) if item.get("pdf_path") else None

        # Parse HTML prose & fallback coordinates
        h_raw = html_lib.unescape(h_path.read_text(encoding="utf-8", errors="ignore"))
        body = re.sub(r"<script[^>]*>.*?</script>|<style[^>]*>.*?</style>", " ", h_raw, flags=re.S | re.I)
        txt = re.sub(r"<[^>]+>", "\n", body)
        lines = [l.strip() for l in txt.splitlines() if l.strip()]
        title = lines[0].split("|")[0].strip() if lines else slug
        s_i = next((i for i, l in enumerate(lines) if l == "DGLL Light House Location"), 0)
        e_i = next((i for i, l in enumerate(lines) if l in ("Useful Links", "Attached", "Pause") and i > s_i), min(len(lines), s_i + 30))
        region = lines[s_i + 1] if s_i + 1 < len(lines) else None
        prose = " ".join(lines[s_i + 2:e_i])

        # Parse Master Ledger PDF (primary authoritative technical sheet!)
        ledger_txt = ""
        if p_path and p_path.exists():
            try:
                ledger_txt = _pdftotext(p_path, layout=True)
                if len(ledger_txt.strip()) > 80:
                    pdf_parsed += 1
                else:
                    pdf_text_empty += 1
            except Exception:
                pdf_text_empty += 1

        # Extract coordinates (Master Ledger preferred, HTML fallback)
        lat = lon = None
        deg_chars = r"[°ºoO˚\u302b\u1d52\u030a\uf0b0\*\`']"
        q_chars = r"['’\u2032\u00b4\u02dd]"
        dq_chars = r"[\"”\u2033\u201f\u02dd']"
        for src_txt in (ledger_txt[:3500], prose):
            if not src_txt:
                continue
            m_lat = re.search(
                rf"Lat(?:itude)?\s*[,:.\-\s]{{0,4}}(?:[NS]\s*)?([0-9]{{1,5}}\s*{deg_chars}?\s*\.?\s*[0-9]{{0,2}}(?:\s*\.\s*[0-9]+)?{q_chars}?\s*\.?\s*[0-9]*(?:\s*\.\s*[0-9]+)?{dq_chars}?\s*,?\s*[NS]?)",
                src_txt, re.I,
            )
            m_lon = re.search(
                rf"Lon(?:g(?:itude)?)?\s*[,:.\-\s]{{0,4}}(?:[EW]\s*)?([0-9]{{2,5}}\s*{deg_chars}?\s*\.?\s*[0-9]{{0,2}}(?:\s*\.\s*[0-9]+)?{q_chars}?\s*\.?\s*[0-9]*(?:\s*\.\s*[0-9]+)?{dq_chars}?\s*,?\s*[EW]?)",
                src_txt, re.I,
            )
            if not (m_lat and m_lon):
                m_pos = re.search(r"Position(.{0,260})", src_txt, re.I | re.S)
                if m_pos:
                    pb = m_pos.group(1)
                    m_lat = re.search(
                        rf"([0-9]{{1,3}}\s*{deg_chars}\s*[0-9]{{1,2}}(?:\s*\.\s*[0-9]+)?{q_chars}?\s*\.?\s*[0-9]*(?:\s*\.\s*[0-9]+)?{dq_chars}?\s*,?\s*N)",
                        pb, re.I,
                    )
                    m_lon = re.search(
                        rf"([0-9]{{2,3}}\s*{deg_chars}\s*[0-9]{{1,2}}(?:\s*\.\s*[0-9]+)?{q_chars}?\s*\.?\s*[0-9]*(?:\s*\.\s*[0-9]+)?{dq_chars}?\s*,?\s*E)",
                        pb, re.I,
                    )
            if m_lat and m_lon:
                la = _parse_dgll_dms(m_lat.group(1), is_lat=True)
                lo = _parse_dgll_dms(m_lon.group(1), is_lat=False)
                # Bounds check for India (incl. Andaman & Nicobar, Lakshadweep: lat 5..25.5 N, lon 67..95.5 E)
                if la is not None and lo is not None and 5.0 <= la <= 25.5 and 67.0 <= lo <= 95.5:
                    lat, lon = valid_lat_lon(la, lo)
                    break

        adm_id = None
        focal_m = tower_m = lum_nm = geo_nm = None
        char_val = struct_desc = fresnel_ord = optic_type = optic_maker = None
        optic_mm = None

        if ledger_txt:
            m_adm = re.search(r"(?:A\.?\s*L\.?\s*O\.?\s*L\.?|ALOL)[^\nA-Z0-9]{0,20}([A-Z]?\s*[-]?\s*\d{3,5}(?:\.\d+)?)", ledger_txt[:2500], re.I)
            if m_adm:
                raw_a = re.sub(r"[\s\-]+", "", m_adm.group(1).upper())
                if raw_a[0].isdigit():
                    raw_a = "F" + raw_a  # India falls in Admiralty Vol. F
                adm_id = normalize_admiralty(raw_a)

            focal_m = _extract_float(r"Elevation[^\d\n]{0,30}(\d+(?:\.\d+)?)\s*(?:m|mtr|meter)", ledger_txt[:3000])
            m_ch = re.search(r"Characteristic\s*[:\-]?\s*([^\n]{3,90})", ledger_txt[:3500], re.I)
            if m_ch:
                char_val = clean_text(m_ch.group(1))

            # Ranges (look around "Range in miles")
            m_rng_blk = re.search(r"(?:Range\s+in\s+miles|Luminous).{0,260}", ledger_txt[:4000], re.I | re.S)
            if m_rng_blk:
                rb = m_rng_blk.group(0)
                lum_nm = _extract_float(r"Luminous[^\d\n]{0,30}(\d+(?:\.\d+)?)\s*NM", rb) or _extract_float(r"(\d+(?:\.\d+)?)\s*NM", rb)
                geo_nm = _extract_float(r"Geographical[^\d\n]{0,30}(\d+(?:\.\d+)?)\s*NM", rb)
                if lum_nm and lum_nm > 60:
                    lum_nm = None
                if geo_nm and geo_nm > 60:
                    geo_nm = None

            # Tower Type / Height / Colour Scheme
            m_tw = re.search(r"(?:L\.?\s*H\.?\s*Tower|Lighthouse\s+Tower).{0,500}", ledger_txt[:5000], re.I | re.S)
            if m_tw:
                tb = m_tw.group(0)
                tower_m = _extract_float(r"Height[^\d\n]{0,25}(\d+(?:\.\d+)?)\s*(?:m|mtr)", tb)
                m_tt = re.search(r"Type\s*[:\-]?\s*([^\n]{3,70})", tb, re.I)
                m_cc = re.search(r"Colou?r\s+Scheme\s*[:\-]?\s*([^\n]{3,70})", tb, re.I)
                parts = [clean_text(m_tt.group(1)) if m_tt else None, clean_text(m_cc.group(1)) if m_cc else None]
                struct_desc = "; ".join(x for x in parts if x) or None

            # Optical equipment (Fresnel order, focal length mm, manufacturer!)
            m_op = re.search(r"Optical\s+equipment.{0,700}", ledger_txt[:6500], re.I | re.S)
            if m_op:
                ob = m_op.group(0)
                m_opt = re.search(r"Optic\s*[:\-]?\s*([^\n]{3,80})", ob, re.I)
                m_mk = re.search(r"Make\s*[:\-]?\s*([^\n]{3,70})", ob, re.I)
                m_sz = re.search(r"Size\s*[:\-]?\s*([^\n]{2,70})", ob, re.I)
                optic_type = clean_text(m_opt.group(1)) if m_opt else None
                optic_maker = clean_text(m_mk.group(1)) if m_mk else None
                sz_txt = (clean_text(m_sz.group(1)) if m_sz else "") + " " + (optic_type or "")
                m_ord = re.search(r"\b(1st|2nd|3rd|4th|5th|6th|first|second|third|fourth|fifth|sixth)\s*order\b", sz_txt, re.I)
                if m_ord:
                    fresnel_ord = m_ord.group(1).lower()
                m_mm = re.search(r"\b(\d{3,4})\s*mm\b", sz_txt, re.I)
                if m_mm:
                    mm_v = float(m_mm.group(1))
                    if 100 <= mm_v <= 1500:
                        optic_mm = mm_v

        ref_path = p_path if (p_path and p_path.exists()) else h_path
        rec = _base_record("in_dgll", slug, "IN", ref_path, url=item["url"])
        rec["name"] = clean_text(title) or slug
        rec["name_local"] = rec["name"]
        rec["lat"], rec["lon"] = lat, lon
        low_t = rec["name"].lower()
        if "vts" in low_t and "lighthouse" not in low_t:
            rec["station_type"] = "vts_or_radar_station"
        elif "dgps" in low_t and "lighthouse" not in low_t:
            rec["station_type"] = "dgps_station"
        elif "navtex" in low_t and "lighthouse" not in low_t:
            rec["station_type"] = "navtex_station"
        else:
            rec["station_type"] = "lighthouse"
        rec["status"] = "active"
        rec["adm_id"] = adm_id
        rec["region"] = clean_text(region)
        rec["focal_height_m"] = focal_m
        rec["tower_height_m"] = tower_m
        rec["nominal_range_nm"] = lum_nm
        rec["geographic_range_nm"] = geo_nm
        rec["light_characteristic"] = char_val
        rec["structure_desc"] = struct_desc
        rec["fresnel_order"] = fresnel_ord
        rec["optic_focal_mm"] = optic_mm
        rec["optic_maker"] = optic_maker
        rec["optic_type"] = optic_type

        dinfo = extract_dgll_dates(prose, ledger_txt)
        for k, v in dinfo.items():
            if v is not None:
                rec[k] = v
        rec["vintage_date"] = "2022-2025"
        rows.append(rec)

    return rows, {
        "total": len(rows),
        "pdf_parsed": pdf_parsed,
        "pdf_text_empty_or_missing": pdf_text_empty,
        "with_coords": sum(1 for r in rows if r["lat"] is not None),
        "with_adm_id": sum(1 for r in rows if r["adm_id"] is not None),
        "with_fresnel_order": sum(1 for r in rows if r["fresnel_order"] is not None),
        "with_optic_focal_mm": sum(1 for r in rows if r["optic_focal_mm"] is not None),
        "with_first_lit": sum(1 for r in rows if r["year_first_lit"] is not None),
        "with_established": sum(1 for r in rows if r["year_station_established"] is not None),
    }


# ---------------------------------------------------------------------------
# 11. TURKEY — KEGM (Directorate General of Coastal Safety)
# ---------------------------------------------------------------------------
def extract_tr_kegm_dates(desc: str) -> dict[str, Any]:
    """Strictly separate Turkish construction verbs ('yapılmıştır'/'inşa edilmiştir') vs establishment ('tesis edilmiştir') vs first lighting."""
    out: dict[str, Any] = {
        "year_first_lit": None,
        "year_tower_built": None,
        "year_station_established": None,
        "year_modernized": None,
        "optic_focal_mm": None,
        "date_semantics": "no_historical_date_in_source",
        "date_evidence_quote": None,
    }
    if not desc:
        return out
    m_mm = re.search(r"odak\s+uzakl[ıi][ğg][ıi]\s+(\d{3,4})\s*mm", desc, re.I)
    if m_mm:
        out["optic_focal_mm"] = float(m_mm.group(1))

    sents = re.split(r"(?<=[.!?])\s+", desc)
    lit_hits: list[tuple[int, str]] = []
    built_hits: list[tuple[int, str]] = []
    est_hits: list[tuple[int, str]] = []
    mod_hits: list[tuple[int, str]] = []

    for s in sents:
        # Exclude shipwreck / Ottoman accident anecdotes ("1755 yıllarında ... karaya oturmuş") or earthquakes
        if re.search(r"karaya\s+otur|batm[ıi][şs]|kalyon|kaza|deprem", s, re.I) and not re.search(r"yap[ıi]lm[ıi][şs]|in[şs]a\s+edil|hizmete\s+gir|tesis\s+edil|yak[ıi]lm[ıi][şs]|yanmaya", s, re.I):
            continue
        yrs = [int(y) for y in re.findall(r"\b(1[6789]\d{2}|20[0-2]\d)\b", s)]
        if not yrs:
            continue
        if re.search(r"moderniz|elektrik|g[üu]ne[şs]\s+enerj|yenilen|onar[ıi]m|otomatik|asetilen", s, re.I) and not re.search(r"in[şs]a\s+edil|yap[ıi]lm[ıi][şs]|tesis\s+edil", s, re.I):
            mod_hits.append((yrs[0], s[:180]))
            continue
        if re.search(r"hizmete\s+(?:girmi[şs]|a[çc][ıi]lm[ıi][şs]|sunulmu[şs])|faaliyete\s+ge[çc]mi[şs]|yanmaya\s+ba[şs]lam[ıi][şs]|ilk\s+kez\s+yak[ıi]lm[ıi][şs]", s, re.I):
            lit_hits.append((yrs[0], s[:180]))
        elif re.search(r"yap[ıi]lm[ıi][şs]|yap[ıi]lan|yapt[ıi]r[ıi]lm[ıi][şs]|yapt[ıi]r[ıi]lan|in[şs]a\s+edil(?:mi[şs]|en)", s, re.I):
            built_hits.append((yrs[0], s[:180]))
        elif re.search(r"tesis\s+edil(?:mi[şs]|en)|kurul(?:mu[şs]|an)|fenerler\s+[iİ]daresi", s, re.I):
            est_hits.append((yrs[0], s[:180]))

    quotes: list[str] = []
    sems: list[str] = []
    if lit_hits:
        lit_hits.sort(key=lambda x: x[0])
        out["year_first_lit"] = lit_hits[0][0]
        quotes.append(lit_hits[0][1])
        sems.append("kegm_explicit_hizmete_girmistir_or_first_lit")
    if built_hits:
        built_hits.sort(key=lambda x: x[0])
        out["year_tower_built"] = built_hits[0][0]
        if not quotes:
            quotes.append(built_hits[0][1])
        sems.append("kegm_construction_yapilmistir_not_first_lit")
    if est_hits and out["year_first_lit"] is None:
        est_hits.sort(key=lambda x: x[0])
        out["year_station_established"] = est_hits[0][0]
        if not quotes:
            quotes.append(est_hits[0][1])
        sems.append("kegm_tesis_edilmistir_established_not_first_lit")
    if mod_hits:
        mod_hits.sort(key=lambda x: x[0])
        out["year_modernized"] = mod_hits[-1][0]
    if sems:
        out["date_semantics"] = "; ".join(sems)
        out["date_evidence_quote"] = " | ".join(quotes)[:260]
    return out


def parse_tr_kegm() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    idx_path = RAW_DIR / "tr_kegm" / "index.json"
    idx_data = json.loads(idx_path.read_text(encoding="utf-8"))
    tarihi_set = set(idx_data.get("tarihi_ids", []))
    # Also parse Tarihi Fenerler IDs directly from cached Place_1 tab pages
    for pf in sorted((RAW_DIR / "tr_kegm").glob("list_p1_*.html")):
        ph = pf.read_text(encoding="utf-8", errors="ignore")
        m_p1 = re.search(r'id=["\']Place_1["\'](.*?)id=["\']Place_3["\']', ph, re.S)
        if m_p1:
            tarihi_set.update(int(x) for x in re.findall(r"/yer-detay/(\d+)/", m_p1.group(1)))
    urls_map = idx_data.get("urls", {})
    rows: list[dict[str, Any]] = []

    for f in sorted((RAW_DIR / "tr_kegm" / "detail").glob("yer_*.html")):
        sid_int = int(f.stem.replace("yer_", ""))
        h = html_lib.unescape(f.read_text(encoding="utf-8", errors="ignore"))
        m_add = re.search(r'AddMarker\(\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*"([^"]+)"\s*\)', h)
        name = clean_text(m_add.group(1)) if m_add else None
        lat = lon = None
        if m_add:
            lat, lon = valid_lat_lon(m_add.group(2), m_add.group(3))
        if not name:
            mt = re.search(r"<title[^>]*>(.*?)</title>", h[:3000], re.S | re.I)
            name = clean_text(mt.group(1).split("|")[0]) if mt else f"KEGM {sid_int}"

        # Parse Özellikler table pairs
        props: dict[str, str] = {}
        for tr_m in re.finditer(r'<td\s+class="title"[^>]*>(.*?)</td>\s*<td[^>]*>(.*?)</td>', h, re.S | re.I):
            k = clean_text(re.sub(r"<[^>]+>", " ", tr_m.group(1)))
            v = clean_text(re.sub(r"<[^>]+>", " ", tr_m.group(2)))
            if k and v:
                props[k] = v

        # Description prose
        m_desc = re.search(r'class="PlaceDescription[^"]*"[^>]*>(.*?)</div>', h, re.S | re.I)
        desc = clean_text(re.sub(r"<[^>]+>", " ", m_desc.group(1))) if m_desc else ""

        rec = _base_record("tr_kegm", f"tr_kegm_{sid_int}", "TR", f, url=urls_map.get(str(sid_int)))
        rec["name"] = name
        rec["name_local"] = name
        rec["lat"], rec["lon"] = lat, lon
        low_n = (name or "").lower()
        if "şamandıra" in low_n or "samandira" in low_n:
            rec["station_type"] = "buoy"
        elif "istikamet" in low_n:
            rec["station_type"] = "range_light"
        elif sid_int in tarihi_set:
            rec["station_type"] = "historic_lighthouse"
        else:
            rec["station_type"] = "lighthouse"
        rec["status"] = "active"
        rec["national_id"] = str(sid_int)
        rec["region"] = props.get("Bakım Teknisyenliği")
        rec["light_characteristic"] = props.get("Karakteri")
        rec["structure_desc"] = props.get("Balisajı")
        # Focal height (Denizden Yükseklik) & Tower height (Yerden Yükseklik)
        rec["focal_height_m"] = _extract_float(r"(\d+(?:[.,]\d+)?)", props.get("Denizden Yükseklik") or "")
        rec["tower_height_m"] = _extract_float(r"(\d+(?:[.,]\d+)?)", props.get("Yerden Yükseklik") or "")
        # Range (e.g. "20 mil" or "Beyaz 10 Mil- Kırmızı 7 Mil")
        rng_s = props.get("Görünüş mesafesi") or ""
        rec["nominal_range_nm"] = _extract_float(r"Beyaz[^\d]{0,10}(\d+(?:[.,]\d+)?)", rng_s) or _extract_float(r"(\d+(?:[.,]\d+)?)", rng_s)

        dinfo = extract_tr_kegm_dates(desc)
        for k, v in dinfo.items():
            if v is not None:
                rec[k] = v
        rec["vintage_date"] = "2026-12"
        rows.append(rec)

    return rows, {
        "total": len(rows),
        "tarihi_tagged": sum(1 for r in rows if r["station_type"] == "historic_lighthouse"),
        "with_coords": sum(1 for r in rows if r["lat"] is not None),
        "with_first_lit": sum(1 for r in rows if r["year_first_lit"] is not None),
        "with_tower_built": sum(1 for r in rows if r["year_tower_built"] is not None),
    }


def normalize_all() -> tuple[pd.DataFrame, dict[str, Any]]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ne_gdf = _load_country_locator()

    all_rows: list[dict[str, Any]] = []
    source_stats: dict[str, Any] = {}

    for label, fn in [
        ("br_ibge_bc250", parse_br_ibge_bc250),
        ("co_dimar", parse_co_dimar),
        ("ec_inocar", parse_ec_inocar),
        ("ar_shn_wfs", parse_ar_shn_wfs),
        ("uy_sohma", parse_uy_sohma),
        ("ma_equipement", parse_ma_equipement),
        ("kr_khoa_and_busan", lambda: parse_kr_khoa_and_busan(ne_gdf)),
        ("tw_motcmpb", parse_tw_motcmpb),
        ("jp_jcg", lambda: parse_jp_jcg(ne_gdf)),
        ("in_dgll", parse_in_dgll),
        ("tr_kegm", parse_tr_kegm),
    ]:
        rows, st = fn()
        all_rows.extend(rows)
        source_stats[label] = st
        print(f"[normalize] {label}: {len(rows)} rows -> {st}", flush=True)

    df = pd.DataFrame(all_rows, columns=CANONICAL_COLUMNS)

    # Enforce strict nullable integer dtypes on all year columns & float64 on coordinates/measurements
    int_cols = [
        "year_first_lit",
        "year_tower_built",
        "year_station_established",
        "year_first_construction",
        "year_install_or_repair",
        "year_modernized",
    ]
    for c in int_cols:
        df[c] = pd.array(df[c], dtype="Int64")

    float_cols = ["lat", "lon", "focal_height_m", "tower_height_m", "nominal_range_nm", "geographic_range_nm", "optic_focal_mm"]
    for c in float_cols:
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")

    # Sort deterministically
    df = df.sort_values(["continent_region", "country", "source", "source_id"]).reset_index(drop=True)

    # Write unified parquet + strictly separated license-tier parquets
    p_all = OUT_DIR / "stations.parquet"
    df.to_parquet(p_all, index=False)

    df_perm = df[df["license_tier"].isin(PERMISSIVE_TIERS)].reset_index(drop=True)
    df_odbl = df[df["license_tier"] == "sharealike_odbl"].reset_index(drop=True)
    df_rest = df[df["license_tier"] == "restricted_reference"].reset_index(drop=True)

    p_perm = OUT_DIR / "stations_permissive.parquet"
    p_odbl = OUT_DIR / "stations_sharealike_odbl.parquet"
    p_rest = OUT_DIR / "stations_restricted_reference.parquet"
    df_perm.to_parquet(p_perm, index=False)
    df_odbl.to_parquet(p_odbl, index=False)
    df_rest.to_parquet(p_rest, index=False)

    # Per-field & per-source license provenance contract
    license_schema = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "separation_policy": {
            "per_source_disjoint_files": {
                "stations_permissive.parquet": sorted(df_perm["source"].unique().tolist()),
                "stations_sharealike_odbl.parquet": sorted(df_odbl["source"].unique().tolist()),
                "stations_restricted_reference.parquet": sorted(df_rest["source"].unique().tolist()),
            },
            "per_row_columns": ["license", "license_tier", "license_url", "source", "raw_file", "raw_sha256"],
            "field_level_license_inheritance": (
                "Every attribute cell in a row inherits the exact license and license_tier of its single primary source; "
                "zero cross-license field blending occurs inside stations.parquet."
            ),
        },
        "sources": LICENSE_REGISTRY,
    }
    write_json_atomic(OUT_DIR / "license_schema.json", license_schema)

    # Refresh raw_manifest.json with all cached files
    manifest = collect_raw_hashes()
    write_json_atomic(OUT_DIR / "raw_manifest.json", manifest)

    # Compute audited metrics
    by_source: dict[str, Any] = {}
    for src, grp in df.groupby("source", sort=True):
        by_source[str(src)] = {
            "rows": int(len(grp)),
            "continent_region": str(grp["continent_region"].iloc[0]),
            "countries": {str(k): int(v) for k, v in grp["country"].value_counts().items()},
            "license": str(grp["license"].iloc[0]),
            "license_tier": str(grp["license_tier"].iloc[0]),
            "with_coords": int(grp["lat"].notna().sum()),
            "with_adm_id": int(grp["adm_id"].notna().sum()),
            "with_focal_m": int(grp["focal_height_m"].notna().sum()),
            "with_tower_m": int(grp["tower_height_m"].notna().sum()),
            "with_range_nm": int(grp["nominal_range_nm"].notna().sum()),
            "with_characteristic": int(grp["light_characteristic"].notna().sum()),
            "with_fresnel_order": int(grp["fresnel_order"].notna().sum()),
            "with_optic_focal_mm": int(grp["optic_focal_mm"].notna().sum()),
            "with_year_first_lit": int(grp["year_first_lit"].notna().sum()),
            "with_year_tower_built": int(grp["year_tower_built"].notna().sum()),
            "with_year_station_established": int(grp["year_station_established"].notna().sum()),
            "with_year_first_construction": int(grp["year_first_construction"].notna().sum()),
            "with_year_install_or_repair": int(grp["year_install_or_repair"].notna().sum()),
            "station_types": {str(k): int(v) for k, v in grp["station_type"].value_counts().items()},
        }

    metrics = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "total_rows": int(len(df)),
        "source_count": int(df["source"].nunique()),
        "country_count": int(df["country"].nunique()),
        "countries": {str(k): int(v) for k, v in df["country"].value_counts().items()},
        "by_continent_region": {str(k): int(v) for k, v in df["continent_region"].value_counts().items()},
        "by_license_tier": {str(k): int(v) for k, v in df["license_tier"].value_counts().items()},
        "with_coords": int(df["lat"].notna().sum()),
        "with_adm_id": int(df["adm_id"].notna().sum()),
        "with_year_first_lit": int(df["year_first_lit"].notna().sum()),
        "with_year_tower_built": int(df["year_tower_built"].notna().sum()),
        "with_year_station_established": int(df["year_station_established"].notna().sum()),
        "with_year_first_construction": int(df["year_first_construction"].notna().sum()),
        "with_year_install_or_repair": int(df["year_install_or_repair"].notna().sum()),
        "with_year_modernized": int(df["year_modernized"].notna().sum()),
        "with_fresnel_order": int(df["fresnel_order"].notna().sum()),
        "with_optic_focal_mm": int(df["optic_focal_mm"].notna().sum()),
        "raw_files_cached": len(manifest),
        "raw_bytes": dir_size_bytes(RAW_DIR),
        "processed_bytes": dir_size_bytes(OUT_DIR),
        "total_regional_bytes": total_regional_bytes(),
        "source_parser_stats": source_stats,
        "by_source": by_source,
        "processed_artifacts_sha256": {
            p.name: {"bytes": p.stat().st_size, "sha256": file_sha256(p)}
            for p in (p_all, p_perm, p_odbl, p_rest)
        },
    }
    write_json_atomic(OUT_DIR / "normalization_metrics.json", metrics)
    return df, metrics


def main() -> None:
    df, metrics = normalize_all()
    print(
        f"[normalize] DONE: {len(df)} rows across {metrics['source_count']} sources & {metrics['country_count']} countries "
        f"(coords={metrics['with_coords']}, first_lit={metrics['with_year_first_lit']}, "
        f"tower_built={metrics['with_year_tower_built']}, est={metrics['with_year_station_established']}, "
        f"fresnel_ord={metrics['with_fresnel_order']}, total_disk={metrics['total_regional_bytes']/(1024*1024):.2f} MB)",
        flush=True,
    )


if __name__ == "__main__":
    main()
