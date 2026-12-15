"""Permissive official hydrographic, heritage, and curated archive extractors (offline only)."""

from __future__ import annotations

import csv
import json
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd

from pipeline.chronicles.extract import US_STATE_NAME_TO_CODE
from pipeline.fabric.inventory import name_key as nps_name_key
from pipeline.fabric.rules import tower_phrase as fabric_tower_phrase

from .context import (
    PROC,
    RAW,
    RELEASE,
    LinkHit,
    ReleaseContext,
    clean_cjk,
    clean_name,
    directional_conflict,
)
from .schema import (
    CANONICAL_COLORS,
    FI_BOARD_SHAPES,
    FI_COLOUR,
    FI_PATTERN,
    FI_SHAPE,
    KYST_LANDEMERKE,
    KYST_TILSTAND,
    KYST_UNDERBYGG,
    NL_COLOUR,
    NZ_TOWER_TYPE_MATERIAL,
    S57_CATLMK_ALLOWED,
    S57_COLOUR,
    S57_COLPAT,
    S57_NATCON_MATERIAL,
    S57_NATCON_SYSTEM,
    make_claim,
    parse_fresnel_order,
)

# Generous bounding boxes for province/state gating when heritage records lack coordinates
CA_PROV_BBOX = {
    "British Columbia": (48.0, 60.1, -139.1, -114.0),
    "Alberta": (48.9, 60.1, -120.1, -109.9),
    "Saskatchewan": (48.9, 60.1, -110.1, -101.3),
    "Manitoba": (48.9, 60.1, -102.1, -88.9),
    "Ontario": (41.6, 56.9, -95.2, -74.3),
    "Quebec": (44.9, 62.6, -79.8, -57.0),
    "Québec": (44.9, 62.6, -79.8, -57.0),
    "New Brunswick": (44.5, 48.1, -69.1, -63.7),
    "Nova Scotia": (43.3, 47.1, -66.5, -59.6),
    "Prince Edward Island": (45.9, 47.1, -64.5, -61.9),
    "Newfoundland and Labrador": (46.5, 60.4, -67.8, -52.5),
    "Yukon": (59.9, 69.7, -141.1, -123.8),
    "Northwest Territories": (59.9, 78.8, -136.5, -101.9),
    "Nunavut": (51.5, 83.2, -120.7, -61.0),
}

EN_COLOR_WORDS = {
    "white": "white",
    "red": "red",
    "black": "black",
    "gray": "gray",
    "grey": "gray",
    "green": "green",
    "yellow": "yellow",
    "orange": "orange",
    "blue": "blue",
    "brown": "brown",
}

EN_UNSAFE_HEAD = re.compile(
    r"\b(?:old|former|formerly|original|previous|temporary|disused|abandoned|"
    r"ruins?|replaced|destroyed|dismantled|replica|towers|two|twin|buoy|beacon|"
    r"lantern|light|daymark|panel|board|cupola|dome|gallery|roof)\b",
    re.IGNORECASE,
)

NPS_SHAPE_MAP = {
    "round": "round or cylindrical",
    "circular": "round or cylindrical",
    "cylindrical": "round or cylindrical",
    "conical": "conical",
    "square": "square or rectangular",
    "rectangular": "square or rectangular",
    "octagonal": "polygonal",
    "hexagonal": "polygonal",
    "pentagonal": "polygonal",
    "triangular": "polygonal",
    "polygonal": "polygonal",
    "pyramidal": "pyramidal",
    "skeletal": "skeletal",
    "skeleton": "skeletal",
    "square pyramidal": "pyramidal",
    "octagonal pyramidal": "pyramidal",
    "square skeletal": "skeletal",
    "square skeleton": "skeletal",
    "round conical": "conical",
    "cylindrical/conical": "conical",
    "truncated conical": "conical",
}

NPS_STYLE_RE = re.compile(
    r'^(?:(?:WHITE|UNPAINTED|RED|BLACK|BROWN|GRAY|GREY) )?"?(ART DECO|ART MODERNE|GOTHIC|ITALIANATE|VICTORIAN)"?'
    r"(?: TOWER| W/LANTERN| WITHOUT LANTERN)?$",
    re.IGNORECASE,
)


def parse_ccg_head(desc: str) -> dict[str, Any]:
    """Conservative parser for CCG Description column BEFORE '|' and BEFORE 'tower'.

    Never reads anything after 'tower' for base color (prevents lantern/daymark color leakage).
    """
    if not desc or pd.isna(desc):
        return {}
    first = str(desc).partition("|")[0].strip()
    if not first or len(re.findall(r"\btower\b", first, re.IGNORECASE)) != 1:
        return {}
    if re.search(
        r"\b(?:old|former|replaced|destroyed|towers|two|twin|buoy|beacon)\b",
        first,
        re.IGNORECASE,
    ):
        return {}
    head, tail = re.split(r"\btower\b", first, maxsplit=1, flags=re.IGNORECASE)
    head_l = head.casefold().strip()
    # Strip leading daymark prefix
    head_l = re.sub(r"^(?:a |an )", "", head_l)
    if EN_UNSAFE_HEAD.search(head_l):
        return {}
    if "," in head_l and re.search(r"\b(?:on|atop|over|above|with)\b", head_l):
        return {}
    tokens = re.findall(r"[a-z]+", head_l)
    if not tokens:
        return {}
    out: dict[str, Any] = {}
    colors = [EN_COLOR_WORDS[t] for t in tokens if t in EN_COLOR_WORDS]
    colors_dedup = list(dict.fromkeys(colors))
    if len(colors_dedup) == 1:
        out["base_color"] = colors_dedup[0]
    elif len(colors_dedup) >= 2:
        out["color_sequence"] = "/".join(colors_dedup)

    # Shape in head
    tset = set(tokens)
    if tset & {"skeleton", "skeletal", "framework", "lattice", "tripod"}:
        out["shape"] = "skeletal"
    elif tset & {"pyramidal"}:
        out["shape"] = "pyramidal"
    elif tset & {"conical"}:
        out["shape"] = "conical"
    elif tset & {"octagonal", "hexagonal", "pentagonal", "polygonal", "triangular"}:
        out["shape"] = "polygonal"
    elif tset & {"round", "circular", "cylindrical"}:
        out["shape"] = "round or cylindrical"
    elif tset & {"square", "rectangular", "quadrangular"}:
        out["shape"] = "square or rectangular"

    # Pattern immediately after 'tower' ONLY before any comma mentioning daymark/lantern/board/top/slat
    tail_first = re.split(r"[.;]", tail, maxsplit=1)[0].strip()
    if tail_first and not re.search(
        r"\b(?:daymark|lantern|board|panel|slat|topmark|gallery|house|dwelling|building)\b",
        tail_first,
        re.IGNORECASE,
    ):
        tl = tail_first.casefold()
        if re.search(r"\b(?:horizontal bands?|horizontal stripes?)\b", tl):
            out["pattern"] = "horizontal bands"
        elif re.search(r"\bvertical stripes?\b", tl):
            out["pattern"] = "vertical stripes"
        elif re.search(r"\b(?:diagonal|spiral)\b", tl):
            out["pattern"] = "diagonal or spiral"
        elif re.search(r"\bchecker(?:ed|board)?\b", tl):
            out["pattern"] = "checkerboard"
        elif re.search(r"\bbands?\b", tl) and not re.search(
            r"\b(?:at top|near top|top band|lower|upper)\b", tl
        ):
            out["pattern"] = "horizontal bands"
    return out


def _drop_multilingual_collisions(
    hits: list[tuple[Any, LinkHit]],
) -> list[tuple[Any, LinkHit]]:
    """Enforce 1-to-1 injectivity for newly added multilingual links within a single source."""
    counts = Counter(
        h.station_id
        for _, h in hits
        if h.identity_tier in ("corroborated_multilingual", "corroborated_region_name")
    )
    taken_by_strong = {
        h.station_id
        for _, h in hits
        if h.identity_tier in ("direct_key", "release_link")
    }
    out = []
    for item, h in hits:
        if (
            h.identity_tier in ("corroborated_multilingual", "corroborated_region_name")
        ) and (counts[h.station_id] > 1 or h.station_id in taken_by_strong):
            continue
        out.append((item, h))
    return out


def _parse_iso_date(val: Any) -> tuple[str | None, int | None, str | None]:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None, None, None
    s = str(val).strip()
    if not s or s in ("#", "None", "nan"):
        return None, None, None
    m = re.match(r"^(\d{4})[-/](\d{2})[-/](\d{2})", s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1500 <= y <= 2027 and 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}", y, "day"
    m = re.match(r"^(\d{2})\.(\d{2})\.(\d{4})", s)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1500 <= y <= 2027 and 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}", y, "day"
    m = re.match(r"^(\d{4})[-/](\d{2})[-/]?$", s)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
        if 1500 <= y <= 2027 and 1 <= mo <= 12:
            return f"{y:04d}-{mo:02d}", y, "month"
    m = re.match(r"^(\d{4})$", s)
    if m:
        y = int(m.group(1))
        if 1500 <= y <= 2027:
            return None, y, "year"
    return None, None, None


def extract_fi_vayla(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """Väylävirasto (Finland, CC-BY-4.0) turvalaitteet_lit_p00.geojson."""
    path = RAW / "vintages/fi_vayla/turvalaitteet_lit_p00.geojson"
    meta = ctx.verify_meta(path)
    digest = meta["sha256"]
    feats = json.loads(path.read_bytes())["features"]
    lic = "CC-BY-4.0 (Väylävirasto / Finnish Transport Infrastructure Agency)"
    lic_url = "https://creativecommons.org/licenses/by/4.0/"
    attr_txt = "Väylävirasto (Finnish Transport Infrastructure Agency), CC BY 4.0"
    cat_url = meta.get("url", "https://avoinapi.vaylapilvi.fi/vaylatiedot/ows")

    reg_sub = ctx.registers[ctx.registers["source"].eq("fi_vayla")].set_index(
        "source_id"
    )
    matched: list[tuple[tuple[int, dict[str, Any], str], LinkHit]] = []
    for i, feat in enumerate(feats):
        p = feat["properties"]
        tno = str(p.get("turvalaitenumero") or "").strip()
        if not tno:
            continue
        sid_key = f"FI_VAYLA_{tno}"
        rtype = str(p.get("turvalaitetyyppifi") or "").strip()
        if rtype.casefold() in ("poiju", "viitta", "kummeli"):
            continue
        rrow = reg_sub.loc[sid_key] if sid_key in reg_sub.index else None
        lat = float(rrow["lat"]) if rrow is not None and pd.notna(rrow["lat"]) else None
        lon = float(rrow["lon"]) if rrow is not None and pd.notna(rrow["lon"]) else None
        if lat is None:
            geom = feat.get("geometry") or {}
            coords_g = geom.get("coordinates")
            if isinstance(coords_g, list) and len(coords_g) >= 2:
                lon, lat = float(coords_g[0]), float(coords_g[1])
        names = [x for x in (p.get("nimifi"), p.get("nimisv")) if x and str(x).strip()]
        hit, _ = ctx.link_record(
            source="fi_vayla",
            source_id=sid_key,
            names=names,
            lat=lat,
            lon=lon,
            allowed_countries={"FI", "AX"},
            station_type=rtype,
            max_name_dist_m=150.0,
            min_gap_m=80.0,
        )
        if hit:
            matched.append(((i, p, sid_key), hit))

    matched = _drop_multilingual_collisions(matched)
    claims: list[dict[str, Any]] = []
    fi_color_by_station: dict[str, str] = {}

    for (i, p, sid_key), hit in matched:
        row = ctx.map_by_id[hit.station_id]
        country = row["country"]
        rtype = str(p.get("turvalaitetyyppifi") or "").strip()
        rrow = reg_sub.loc[sid_key] if sid_key in reg_sub.index else None
        base_kw = {
            "station_id": hit.station_id,
            "entity_id": hit.entity_id,
            "country": country,
            "source": "fi_vayla",
            "source_kind": "official_hydrographic",
            "source_record_id": sid_key,
            "source_station_type": rtype,
            "identity_tier": hit.identity_tier,
            "identity_basis": hit.identity_basis,
            "identity_evidence": hit.identity_evidence,
            "identity_distance_m": hit.distance_m,
            "identity_next_gap_m": hit.next_gap_m,
            "license": lic,
            "license_url": lic_url,
            "rights_tier": "permissive_attribution",
            "attribution": attr_txt,
            "source_url": cat_url,
            "raw_file": str(path),
            "raw_sha256": digest,
        }

        # Official category
        if rtype:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="structure_category_official",
                    value=rtype,
                    raw_value=rtype,
                    semantic_scope="fi_vayla_aid_type_official",
                    locator=f"features[{i}].properties.turvalaitetyyppifi",
                )
            )

        # Owner
        owner = str(p.get("omistajafi") or p.get("omistaja") or "").strip()
        if owner:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="owner_or_operator",
                    value=owner,
                    raw_value=owner,
                    semantic_scope="fi_vayla_registered_owner",
                    locator=f"features[{i}].properties.omistaja",
                )
            )

        # These elevations locate a mark or a lamp, never the top of the tower.
        hm = None
        h_raw = None
        h_loc = None
        height_field = "daymark_above_ground_m"
        pt = str(p.get("paivatunnusten_tiedot") or "")
        mh = re.search(r"Korkeus maasta \(m\):\s*([0-9]+(?:[.,][0-9]+)?)", pt)
        if mh:
            val = float(mh.group(1).replace(",", "."))
            if 0.5 <= val <= 200.0:
                hm, h_raw = val, f"Korkeus maasta (m): {mh.group(1)}"
                h_loc = f"features[{i}].properties.paivatunnusten_tiedot"
        if hm is None:
            text = str(p.get("loistojen_tiedot") or "")
            values = re.findall(r"Korkeus maasta:\s*([0-9]+(?:[.,][0-9]+)?)", text)
            if len(values) == 1:
                val = float(values[0].replace(",", "."))
                if 0.5 <= val <= 200.0:
                    height_field = "lamp_above_ground_m"
                    hm, h_raw = val, f"Korkeus maasta: {values[0]}"
                    h_loc = f"features[{i}].properties.loistojen_tiedot"
        if hm is not None:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute=height_field,
                    value=f"{hm:.2f}".rstrip("0").rstrip("."),
                    value_num=hm,
                    value_unit="m",
                    value_precision="exact",
                    raw_value=h_raw,
                    semantic_scope=height_field,
                    locator=h_loc,
                )
            )

        # Daymark color, pattern, shape (STRICTLY from paivatunnusten_tiedot, NEVER valosektorien_tiedot)
        mv = re.search(r"Väri:\s*([^,\n]+)", pt)
        if mv:
            raw_c = mv.group(1).strip()
            parts = [x.strip().casefold() for x in raw_c.split("/") if x.strip()]
            mapped = [FI_COLOUR.get(x) for x in parts]
            if len(parts) == 1 and mapped[0]:
                fi_color_by_station[hit.station_id] = mapped[0]
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="structure_base_color",
                        value=mapped[0],
                        raw_value=f"Väri: {raw_c}",
                        semantic_scope="fi_vayla_daymark_color_single",
                        color_source_guard="structure_or_daymark_field",
                        locator=f"features[{i}].properties.paivatunnusten_tiedot[Väri]",
                    )
                )
            elif len(parts) > 1 and all(mapped):
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="structure_color_sequence",
                        value="/".join(mapped),
                        raw_value=f"Väri: {raw_c}",
                        semantic_scope="fi_vayla_daymark_color_sequence",
                        color_source_guard="structure_or_daymark_field",
                        locator=f"features[{i}].properties.paivatunnusten_tiedot[Väri]",
                        notes="Official ordered multi-color daymark; primary single base color not guessed.",
                    )
                )

        mpat = re.search(r"Väritys:\s*([^,\n]+)", pt)
        if mpat:
            raw_p = mpat.group(1).strip()
            pat_val = FI_PATTERN.get(raw_p.casefold())
            if pat_val:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="structure_color_pattern",
                        value=pat_val,
                        raw_value=f"Väritys: {raw_p}",
                        semantic_scope="fi_vayla_daymark_pattern",
                        color_source_guard="structure_or_daymark_field",
                        locator=f"features[{i}].properties.paivatunnusten_tiedot[Väritys]",
                    )
                )

        msh = re.search(r"Muoto:\s*([^,\n]+)", pt)
        if msh:
            raw_s = msh.group(1).strip()
            sl = raw_s.casefold()
            if sl in FI_SHAPE:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="structure_shape",
                        value=FI_SHAPE[sl],
                        raw_value=f"Muoto: {raw_s}",
                        semantic_scope="fi_vayla_daymark_structure_shape",
                        locator=f"features[{i}].properties.paivatunnusten_tiedot[Muoto]",
                    )
                )
            elif sl in FI_BOARD_SHAPES:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="structure_shape",
                        value=raw_s,
                        raw_value=f"Muoto: {raw_s}",
                        semantic_scope="fi_vayla_daymark_board_shape_not_tower",
                        locator=f"features[{i}].properties.paivatunnusten_tiedot[Muoto]",
                        status="candidate",
                        quarantine_reason="daymark_board_not_tower",
                        baseline_relation="uncompared_candidate",
                    )
                )

        # Construction / modification years (rakennusvuodet)
        rv = str(p.get("rakennusvuodet") or "").strip()
        if rv:
            yrs = sorted(
                {int(y) for y in re.findall(r"\b(1[6-9]\d\d|20[0-2]\d)\b", rv)}
            )
            if len(yrs) == 1 and re.fullmatch(r"\d{4}", rv):
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="construction_year_official",
                        value=str(yrs[0]),
                        value_int=yrs[0],
                        value_unit="year",
                        value_precision="year",
                        raw_value=rv,
                        semantic_scope="fi_vayla_rakennusvuodet_single_not_first_lit",
                        temporal_guard="construction_or_modification",
                        locator=f"features[{i}].properties.rakennusvuodet",
                        notes="Official Väylävirasto single construction year; NOT canonical first lighting.",
                    )
                )
            elif len(yrs) >= 1:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="construction_year_tokens",
                        value="|".join(str(y) for y in yrs),
                        value_unit="year",
                        value_precision="multi_year",
                        raw_value=rv,
                        semantic_scope="fi_vayla_rakennusvuodet_multiple_not_first_lit",
                        temporal_guard="construction_or_modification",
                        locator=f"features[{i}].properties.rakennusvuodet",
                        notes="Multiple construction/rebuild/modification years recorded by Väylävirasto; never collapsed to one year.",
                    )
                )

    ctx.validation_stats["fi_vayla_linked_stations"] = len(matched)
    return claims


def extract_ca_ccg_notmar(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """Canadian Coast Guard List of Lights (OGL-Canada) via release registers.parquet."""
    sub = ctx.registers[ctx.registers["source"].eq("ca_ccg_notmar")].copy()
    matched = []
    for r in sub.itertuples():
        hit, _ = ctx.link_record(
            source="ca_ccg_notmar",
            source_id=str(r.source_id),
            names=[str(r.name)] if pd.notna(r.name) else [],
            lat=None if pd.isna(r.lat) else float(r.lat),
            lon=None if pd.isna(r.lon) else float(r.lon),
            allowed_countries={"CA"},
            adm_id=None if pd.isna(r.adm_id) else str(r.adm_id),
            station_type=None if pd.isna(r.station_type) else str(r.station_type),
            max_name_dist_m=120.0,
            max_adm_dist_m=250.0,
            min_gap_m=80.0,
        )
        if hit:
            matched.append((r, hit))
    matched = _drop_multilingual_collisions(matched)
    claims: list[dict[str, Any]] = []
    lic = "Open Government Licence - Canada (Canadian Coast Guard List of Lights)"
    lic_url = "https://open.canada.ca/en/open-government-licence-canada"
    attr_txt = "Canadian Coast Guard, List of Lights, Open Government Licence – Canada"

    for r, hit in matched:
        country = ctx.map_by_id[hit.station_id]["country"]
        base_kw = {
            "station_id": hit.station_id,
            "entity_id": hit.entity_id,
            "country": country,
            "source": "ca_ccg_notmar",
            "source_kind": "official_hydrographic",
            "source_record_id": str(r.source_id),
            "source_station_type": None
            if pd.isna(r.station_type)
            else str(r.station_type),
            "identity_tier": hit.identity_tier,
            "identity_basis": hit.identity_basis,
            "identity_evidence": hit.identity_evidence,
            "identity_distance_m": hit.distance_m,
            "identity_next_gap_m": hit.next_gap_m,
            "license": lic,
            "license_url": lic_url,
            "rights_tier": "permissive_attribution",
            "attribution": attr_txt,
            "source_url": str(r.url),
            "raw_file": str(r.raw_file),
            "raw_sha256": str(r.raw_sha256),
        }
        if pd.notna(r.tower_height_m) and 0.5 <= float(r.tower_height_m) <= 200.0:
            hm = float(r.tower_height_m)
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="tower_height_m",
                    value=f"{hm:.2f}".rstrip("0").rstrip("."),
                    value_num=hm,
                    value_unit="m",
                    value_precision="exact",
                    raw_value=f"Structure Height={hm} m ({r.national_id})",
                    semantic_scope="structure_height_above_ground_m",
                    locator=f"{r.national_id} / Structure Height",
                )
            )
        sdesc = "" if pd.isna(r.structure_desc) else str(r.structure_desc)
        head_only = sdesc.partition("|")[0].strip()
        if head_only:
            parsed = parse_ccg_head(sdesc)
            if "base_color" in parsed:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="structure_base_color",
                        value=parsed["base_color"],
                        raw_value=head_only,
                        semantic_scope="ccg_tower_head_color_before_tower_noun",
                        color_source_guard="structure_or_daymark_field",
                        locator=f"{r.national_id} / Description[before_tower]",
                    )
                )
            elif "color_sequence" in parsed:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="structure_color_sequence",
                        value=parsed["color_sequence"],
                        raw_value=head_only,
                        semantic_scope="ccg_tower_head_multicolor_before_tower_noun",
                        color_source_guard="structure_or_daymark_field",
                        locator=f"{r.national_id} / Description[before_tower]",
                    )
                )
            if "shape" in parsed:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="structure_shape",
                        value=parsed["shape"],
                        raw_value=head_only,
                        semantic_scope="ccg_tower_head_shape",
                        locator=f"{r.national_id} / Description[before_tower]",
                    )
                )
            if "pattern" in parsed:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="structure_color_pattern",
                        value=parsed["pattern"],
                        raw_value=head_only,
                        semantic_scope="ccg_tower_tail_pattern_no_daymark_or_lantern",
                        color_source_guard="structure_or_daymark_field",
                        locator=f"{r.national_id} / Description[after_tower]",
                    )
                )
            # Reuse fabric's strict tower_phrase for material & structural_system
            fab = fabric_tower_phrase(head_only)
            for fattr, fval in fab.items():
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute=fattr,
                        value=fval,
                        raw_value=head_only,
                        semantic_scope="ccg_tower_phrase_material_or_system",
                        locator=f"{r.national_id} / Description[fabric_tower_phrase]",
                    )
                )
    ctx.validation_stats["ca_ccg_notmar_linked_stations"] = len(matched)
    return claims


def extract_no_kystverket(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """Norwegian Coastal Administration Kystverket (NLOD-2.0) raw JSON + registers."""
    sub = ctx.registers[ctx.registers["source"].eq("no_kystverket")].set_index(
        "source_id"
    )
    raw_by_oid: dict[int, tuple[str, str, int, dict[str, Any]]] = {}
    for p in sorted((RAW / "national/no_kystverket/lys").glob("*.json")):
        if p.name.endswith(".meta.json"):
            continue
        meta = ctx.verify_meta(p)
        digest = meta["sha256"]
        for i, feat in enumerate(json.loads(p.read_bytes()).get("features", [])):
            a = feat.get("attributes") or feat.get("properties") or {}
            oid = a.get("objectid")
            if oid is not None:
                raw_by_oid[int(oid)] = (str(p), digest, i, a)

    matched = []
    for sid_key, r in sub.iterrows():
        hit, _ = ctx.link_record(
            source="no_kystverket",
            source_id=str(sid_key),
            names=[str(r["name"])] if pd.notna(r["name"]) else [],
            lat=None if pd.isna(r["lat"]) else float(r["lat"]),
            lon=None if pd.isna(r["lon"]) else float(r["lon"]),
            allowed_countries={"NO", "SJ"},
            station_type=None if pd.isna(r["station_type"]) else str(r["station_type"]),
            max_name_dist_m=150.0,
            min_gap_m=80.0,
        )
        if hit:
            matched.append(((str(sid_key), r), hit))
    matched = _drop_multilingual_collisions(matched)

    lic = "NLOD-2.0 (Kystverket Navigasjonsinstallasjoner - Lys)"
    lic_url = "https://data.norge.no/nlod/en/2.0"
    attr_txt = "Contains data under the Norwegian licence for Open Government data (NLOD) distributed by Kystverket"
    claims: list[dict[str, Any]] = []

    for (sid_key, r), hit in matched:
        oid = int(sid_key.removeprefix("KYST_"))
        raw_info = raw_by_oid.get(oid)
        if not raw_info:
            continue
        rfile, rsha, idx, a = raw_info
        klasse = str(a.get("klasse") or "").strip()
        country = ctx.map_by_id[hit.station_id]["country"]
        base_kw = {
            "station_id": hit.station_id,
            "entity_id": hit.entity_id,
            "country": country,
            "source": "no_kystverket",
            "source_kind": "official_hydrographic",
            "source_record_id": sid_key,
            "source_station_type": klasse or str(r.station_type or ""),
            "identity_tier": hit.identity_tier,
            "identity_basis": hit.identity_basis,
            "identity_evidence": hit.identity_evidence,
            "identity_distance_m": hit.distance_m,
            "identity_next_gap_m": hit.next_gap_m,
            "license": lic,
            "license_url": lic_url,
            "rights_tier": "permissive_attribution",
            "attribution": attr_txt,
            "source_url": str(r.url),
            "raw_file": rfile,
            "raw_sha256": rsha,
        }
        if klasse:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="structure_category_official",
                    value=klasse,
                    raw_value=klasse,
                    semantic_scope="kystverket_official_klasse",
                    locator=f"features[{idx}].attributes.klasse",
                )
            )
        bh = a.get("byggehoyde")
        if bh is not None and not pd.isna(bh):
            try:
                hm = float(bh)
                if 0.5 <= hm <= 200.0:
                    claims.append(
                        make_claim(
                            **base_kw,
                            attribute="tower_height_m",
                            value=f"{hm:.2f}".rstrip("0").rstrip("."),
                            value_num=hm,
                            value_unit="m",
                            value_precision="exact",
                            raw_value=f"byggehoyde={bh}",
                            semantic_scope="structure_height_above_ground_m",
                            locator=f"features[{idx}].attributes.byggehoyde",
                        )
                    )
            except (TypeError, ValueError):
                pass
        lo = str(a.get("linse_orden") or "").strip()
        fo = parse_fresnel_order(lo)
        if fo:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="fresnel_order",
                    value=fo,
                    raw_value=lo,
                    semantic_scope="kystverket_listed_lens_order_current",
                    locator=f"features[{idx}].attributes.linse_orden",
                )
            )
        lt = str(a.get("linse_type") or "").strip()
        if lt and lt.casefold() not in ("udefinert", "ingen", "ukjent"):
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="optic_type_official",
                    value=lt,
                    raw_value=lt,
                    semantic_scope="kystverket_listed_lens_type",
                    locator=f"features[{idx}].attributes.linse_type",
                )
            )
        # Only assign underbygg_type material/system for FS/FL (major/minor lighthouses)
        if klasse.startswith(("FS", "FL")):
            ub = str(a.get("underbygg_type") or "").strip()
            if ub in KYST_UNDERBYGG:
                mat, sys_, sh = KYST_UNDERBYGG[ub]
                if mat:
                    claims.append(
                        make_claim(
                            **base_kw,
                            attribute="material",
                            value=mat,
                            raw_value=ub,
                            semantic_scope="kystverket_substructure_material",
                            locator=f"features[{idx}].attributes.underbygg_type",
                        )
                    )
                if sys_:
                    claims.append(
                        make_claim(
                            **base_kw,
                            attribute="structural_system",
                            value=sys_,
                            raw_value=ub,
                            semantic_scope="kystverket_substructure_system",
                            locator=f"features[{idx}].attributes.underbygg_type",
                        )
                    )
                if sh:
                    claims.append(
                        make_claim(
                            **base_kw,
                            attribute="structure_shape",
                            value=sh,
                            raw_value=ub,
                            semantic_scope="kystverket_substructure_shape",
                            locator=f"features[{idx}].attributes.underbygg_type",
                        )
                    )
        lm = str(a.get("landemerke_type") or "").strip()
        if lm in KYST_LANDEMERKE:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="structure_shape",
                    value=KYST_LANDEMERKE[lm],
                    raw_value=lm,
                    semantic_scope="kystverket_landmark_type",
                    locator=f"features[{idx}].attributes.landemerke_type",
                )
            )
        bt = str(a.get("bygg_tilstand") or "").strip()
        if bt in KYST_TILSTAND:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="structure_condition",
                    value=KYST_TILSTAND[bt],
                    raw_value=bt,
                    semantic_scope="kystverket_reported_building_condition",
                    locator=f"features[{idx}].attributes.bygg_tilstand",
                )
            )
    ctx.validation_stats["no_kystverket_linked_stations"] = len(matched)
    return claims


def _emit_s57_landmark_claims(
    claims: list[dict[str, Any]],
    base_kw: dict[str, Any],
    loc_prefix: str,
    *,
    verlen: Any,
    colour: Any,
    colpat: Any,
    natcon: Any,
    catlmk: Any,
    status_val: Any = None,
) -> None:
    if verlen is not None and not pd.isna(verlen):
        try:
            hm = float(verlen)
            if 0.5 <= hm <= 200.0:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="tower_height_m",
                        value=f"{hm:.2f}".rstrip("0").rstrip("."),
                        value_num=hm,
                        value_unit="m",
                        value_precision="exact",
                        raw_value=f"VERLEN={verlen}",
                        semantic_scope="s57_verlen_vertical_length_m",
                        locator=f"{loc_prefix}.VERLEN",
                    )
                )
        except (TypeError, ValueError):
            pass

    c_raw = (
        ""
        if colour is None or (isinstance(colour, float) and pd.isna(colour))
        else str(colour).strip()
    )
    if c_raw:
        codes = [x.strip() for x in c_raw.split(",") if x.strip()]
        # Support either numeric S-57 codes (SHOM/BSH) or S-57 English names (LV_LJA)
        mapped = []
        for x in codes:
            xl = x.casefold()
            if x in S57_COLOUR:
                mapped.append(S57_COLOUR[x])
            elif xl == "grey":
                mapped.append("gray")
            elif xl in CANONICAL_COLORS:
                mapped.append(xl)
            else:
                mapped.append(None)
        if len(codes) == 1 and mapped[0] in CANONICAL_COLORS:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="structure_base_color",
                    value=mapped[0],
                    raw_value=f"COLOUR={c_raw}",
                    raw_term_id=c_raw,
                    semantic_scope="s57_landmark_structure_color_single",
                    color_source_guard="structure_or_daymark_field",
                    locator=f"{loc_prefix}.COLOUR",
                )
            )
        elif len(codes) > 1 and all(mapped):
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="structure_color_sequence",
                    value="/".join(mapped),
                    raw_value=f"COLOUR={c_raw}",
                    raw_term_id=c_raw,
                    semantic_scope="s57_landmark_structure_color_sequence",
                    color_source_guard="structure_or_daymark_field",
                    locator=f"{loc_prefix}.COLOUR",
                )
            )

    cp_raw = (
        ""
        if colpat is None or (isinstance(colpat, float) and pd.isna(colpat))
        else str(colpat).strip()
    )
    if cp_raw:
        first_cp = cp_raw.split(",")[0].strip()
        pv = S57_COLPAT.get(first_cp)
        if pv is None:
            fl = first_cp.casefold()
            pv = {
                "horizontal stripes": "horizontal bands",
                "vertical stripes": "vertical stripes",
                "diagonal stripes": "diagonal or spiral",
                "squared": "checkerboard",
                "border stripe": "border stripe",
            }.get(fl)
        if pv:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="structure_color_pattern",
                    value=pv,
                    raw_value=f"COLPAT={cp_raw}",
                    raw_term_id=cp_raw,
                    semantic_scope="s57_landmark_color_pattern",
                    color_source_guard="structure_or_daymark_field",
                    locator=f"{loc_prefix}.COLPAT",
                )
            )

    nc_raw = (
        ""
        if natcon is None or (isinstance(natcon, float) and pd.isna(natcon))
        else str(natcon).strip()
    )
    if nc_raw and "," not in nc_raw:
        if nc_raw in S57_NATCON_MATERIAL:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="material",
                    value=S57_NATCON_MATERIAL[nc_raw],
                    raw_value=f"NATCON={nc_raw}",
                    raw_term_id=nc_raw,
                    semantic_scope="s57_landmark_natcon",
                    locator=f"{loc_prefix}.NATCON",
                )
            )
        elif nc_raw in S57_NATCON_SYSTEM:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="structural_system",
                    value=S57_NATCON_SYSTEM[nc_raw],
                    raw_value=f"NATCON={nc_raw}",
                    raw_term_id=nc_raw,
                    semantic_scope="s57_landmark_natcon",
                    locator=f"{loc_prefix}.NATCON",
                )
            )
        elif nc_raw.casefold() in ("metal", "concrete", "wood", "masonry"):
            if nc_raw.casefold() == "masonry":
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="structural_system",
                        value="masonry",
                        raw_value=f"NATCON={nc_raw}",
                        semantic_scope="s57_landmark_natcon",
                        locator=f"{loc_prefix}.NATCON",
                    )
                )
            else:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="material",
                        value=nc_raw.casefold(),
                        raw_value=f"NATCON={nc_raw}",
                        semantic_scope="s57_landmark_natcon",
                        locator=f"{loc_prefix}.NATCON",
                    )
                )

    if (
        status_val is not None
        and not pd.isna(status_val)
        and "11" in str(status_val).split(",")
    ):
        claims.append(
            make_claim(
                **base_kw,
                attribute="service_status_official",
                value="extinguished",
                raw_value=f"STATUS={status_val}",
                semantic_scope="s57_status_11_extinguished",
                locator=f"{loc_prefix}.STATUS",
            )
        )


def extract_fr_shom(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """SHOM Balisage 2026-06-17 (Licence Ouverte 2.0) — LNDMRK only (excluding windmotors CATLMK=19)."""
    shp = next((RAW / "vintages/fr_shom_balisage").rglob("LNDMRK.shp"))
    digest = ctx.track(shp)
    g = gpd.read_file(shp)
    if g.crs and g.crs.to_epsg() != 4326:
        g = g.to_crs(4326)
    g["lon_g"] = g.geometry.x
    g["lat_g"] = g.geometry.y
    fr_countries = {"FR", "GP", "MQ", "GF", "RE", "YT", "PM", "NC", "PF", "WF", "TF"}
    lic = "Licence Ouverte / Open Licence v2.0 (Etalab / SHOM Balisage 2026-06-17)"
    lic_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    attr_txt = "SHOM — Balisage maritime (2026-06-17), Licence Ouverte 2.0"
    cat_url = "https://data.shom.fr/"

    matched = []
    for i, r in enumerate(g.itertuples()):
        fn = str(r.FUNCTN or "")
        if "33" not in [x.strip() for x in fn.split(",")]:
            continue
        cm = str(r.CATLMK or "").strip()
        cm_codes = {x.strip() for x in cm.split(",") if x.strip()}
        if "19" in cm_codes or (cm_codes and not (cm_codes & S57_CATLMK_ALLOWED)):
            continue
        iid = str(r.inspireId).strip()
        sid_key = f"SHOM_{iid}"
        nm = "" if pd.isna(r.OBJNAM) else str(r.OBJNAM).strip()
        stype = "tower_light_support" if "17" in cm_codes else "light_support"
        hit, _ = ctx.link_record(
            source="fr_shom_balisage",
            source_id=sid_key,
            names=[nm] if nm else [],
            lat=None if pd.isna(r.lat_g) else float(r.lat_g),
            lon=None if pd.isna(r.lon_g) else float(r.lon_g),
            allowed_countries=fr_countries,
            station_type=stype,
            max_name_dist_m=150.0,
            min_gap_m=80.0,
        )
        if hit:
            matched.append(((i, r, sid_key, stype, cm), hit))
    matched = _drop_multilingual_collisions(matched)
    claims: list[dict[str, Any]] = []
    for (i, r, sid_key, stype, cm), hit in matched:
        base_kw = {
            "station_id": hit.station_id,
            "entity_id": hit.entity_id,
            "country": ctx.map_by_id[hit.station_id]["country"],
            "source": "fr_shom_balisage",
            "source_kind": "official_hydrographic",
            "source_record_id": sid_key,
            "source_station_type": stype,
            "identity_tier": hit.identity_tier,
            "identity_basis": hit.identity_basis,
            "identity_evidence": hit.identity_evidence,
            "identity_distance_m": hit.distance_m,
            "identity_next_gap_m": hit.next_gap_m,
            "license": lic,
            "license_url": lic_url,
            "rights_tier": "permissive_attribution",
            "attribution": attr_txt,
            "source_url": cat_url,
            "raw_file": str(shp),
            "raw_sha256": digest,
        }
        _emit_s57_landmark_claims(
            claims,
            base_kw,
            f"LNDMRK[{i}] ({r.inspireId})",
            verlen=r.VERLEN,
            colour=r.COLOUR,
            colpat=r.COLPAT,
            natcon=r.NATCON,
            catlmk=cm,
            status_val=r.STATUS,
        )
    ctx.validation_stats["fr_shom_linked_stations"] = len(matched)
    return claims


def extract_de_bsh(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """German BSH S-57 LNDMRK (GeoNutzV), FUNCTN 33, excluding windmotors."""
    sub = ctx.registers[ctx.registers["source"].eq("de_bsh")].set_index("source_id")
    raw_by_lnam: dict[str, tuple[str, str, int, dict[str, Any]]] = {}
    for p in sorted((RAW / "national/de_bsh/lndmrk").glob("*.json")):
        if p.name.endswith(".meta.json"):
            continue
        meta = ctx.verify_meta(p)
        digest = meta["sha256"]
        for i, feat in enumerate(json.loads(p.read_bytes()).get("features", [])):
            pr = feat.get("properties") or {}
            lnam = str(pr.get("lnam") or "").strip()
            if lnam:
                # Prefer highest-detail band (larger scamin / smaller scale number)
                prev = raw_by_lnam.get(lnam)
                if prev is None or (
                    pr.get("verlen") is not None and prev[3].get("verlen") is None
                ):
                    raw_by_lnam[lnam] = (str(p), digest, i, pr)

    matched = []
    for sid_key, r in sub.iterrows():
        hit, _ = ctx.link_record(
            source="de_bsh",
            source_id=str(sid_key),
            names=[str(r["name"])] if pd.notna(r["name"]) else [],
            lat=None if pd.isna(r["lat"]) else float(r["lat"]),
            lon=None if pd.isna(r["lon"]) else float(r["lon"]),
            allowed_countries={"DE"},
            station_type=None if pd.isna(r["station_type"]) else str(r["station_type"]),
            max_name_dist_m=150.0,
            min_gap_m=80.0,
        )
        if hit:
            matched.append(((str(sid_key), r), hit))
    matched = _drop_multilingual_collisions(matched)
    lic = "GeoNutzV (© BSH — Bundesamt für Seeschifffahrt und Hydrographie, Seezeichen nach S-57)"
    lic_url = "https://www.gesetze-im-internet.de/geonutzv/BJNR054700013.html"
    attr_txt = (
        "© Bundesamt für Seeschifffahrt und Hydrographie (BSH), Datenlizenz GeoNutzV"
    )
    claims: list[dict[str, Any]] = []
    for (sid_key, r), hit in matched:
        lnam = sid_key.removeprefix("BSH_")
        info = raw_by_lnam.get(lnam)
        if not info:
            continue
        rfile, rsha, idx, pr = info
        cm = str(pr.get("catlmk") or "").strip()
        cm_codes = {x.strip() for x in cm.split(",") if x.strip()}
        if "19" in cm_codes:
            continue
        base_kw = {
            "station_id": hit.station_id,
            "entity_id": hit.entity_id,
            "country": ctx.map_by_id[hit.station_id]["country"],
            "source": "de_bsh",
            "source_kind": "official_hydrographic",
            "source_record_id": sid_key,
            "source_station_type": None
            if pd.isna(r.station_type)
            else str(r.station_type),
            "identity_tier": hit.identity_tier,
            "identity_basis": hit.identity_basis,
            "identity_evidence": hit.identity_evidence,
            "identity_distance_m": hit.distance_m,
            "identity_next_gap_m": hit.next_gap_m,
            "license": lic,
            "license_url": lic_url,
            "rights_tier": "permissive_attribution",
            "attribution": attr_txt,
            "source_url": str(r.url),
            "raw_file": rfile,
            "raw_sha256": rsha,
        }
        _emit_s57_landmark_claims(
            claims,
            base_kw,
            f"features[{idx}].properties ({lnam})",
            verlen=pr.get("verlen"),
            colour=pr.get("colour"),
            colpat=pr.get("colpat"),
            natcon=pr.get("natcon"),
            catlmk=cm,
            status_val=pr.get("status"),
        )
    ctx.validation_stats["de_bsh_linked_stations"] = len(matched)
    return claims


def extract_nl_rws(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """Rijkswaterstaat (Netherlands, CC0-1.0) — object color & decommissioning date only."""
    sub = ctx.registers[ctx.registers["source"].eq("nl_rws")].copy()
    matched = []
    for r in sub.itertuples():
        st_type = "" if pd.isna(r.station_type) else str(r.station_type)
        if st_type not in ("lighthouse", "sector_light", "leading_light", "port_light"):
            continue
        hit, _ = ctx.link_record(
            source="nl_rws",
            source_id=str(r.source_id),
            names=[str(r.name)] if pd.notna(r.name) else [],
            lat=None if pd.isna(r.lat) else float(r.lat),
            lon=None if pd.isna(r.lon) else float(r.lon),
            allowed_countries={"NL", "BQ"},
            station_type=st_type,
            max_name_dist_m=150.0,
            min_gap_m=80.0,
        )
        if hit:
            matched.append((r, hit))
    matched = _drop_multilingual_collisions(matched)
    if not matched:
        return []
    raw_by_id: dict[str, tuple[str, str, int, dict[str, Any]]] = {}
    for p in sorted((RAW / "vintages/nl_rws").glob("*.geojson")):
        if p.name.endswith(".meta.json"):
            continue
        meta = ctx.verify_meta(p)
        digest = meta["sha256"]
        for i, feat in enumerate(json.loads(p.read_bytes()).get("features", [])):
            fid = str(feat.get("id") or "")
            if fid:
                raw_by_id[fid] = (str(p), digest, i, feat.get("properties") or {})
    lic = "CC0-1.0 / Public Domain (Rijkswaterstaat Vaarweg Markeringen)"
    lic_url = "https://creativecommons.org/publicdomain/zero/1.0/"
    attr_txt = "Rijkswaterstaat (Ministerie van Infrastructuur en Waterstaat), CC0 1.0"
    claims: list[dict[str, Any]] = []
    for r, hit in matched:
        fid = str(r.source_id).removeprefix("NL_RWS_")
        info = raw_by_id.get(fid)
        if not info:
            continue
        rfile, rsha, idx, pr = info
        base_kw = {
            "station_id": hit.station_id,
            "entity_id": hit.entity_id,
            "country": ctx.map_by_id[hit.station_id]["country"],
            "source": "nl_rws",
            "source_kind": "official_hydrographic",
            "source_record_id": str(r.source_id),
            "source_station_type": str(r.station_type),
            "identity_tier": hit.identity_tier,
            "identity_basis": hit.identity_basis,
            "identity_evidence": hit.identity_evidence,
            "identity_distance_m": hit.distance_m,
            "identity_next_gap_m": hit.next_gap_m,
            "license": lic,
            "license_url": lic_url,
            "rights_tier": "cc0",
            "attribution": attr_txt,
            "source_url": str(r.url),
            "raw_file": rfile,
            "raw_sha256": rsha,
        }
        ok = str(pr.get("obj_kleur") or "").strip()
        if ok and ok != "#":
            parts = [x.strip().casefold() for x in re.split(r"[/,]", ok) if x.strip()]
            mapped = [NL_COLOUR.get(x) for x in parts]
            if len(parts) == 1 and mapped[0]:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="structure_base_color",
                        value=mapped[0],
                        raw_value=f"obj_kleur={ok}",
                        semantic_scope="nl_rws_object_color_single",
                        color_source_guard="structure_or_daymark_field",
                        locator=f"features[{idx}].properties.obj_kleur",
                    )
                )
            elif len(parts) > 1 and all(mapped):
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="structure_color_sequence",
                        value="/".join(mapped),
                        raw_value=f"obj_kleur={ok}",
                        semantic_scope="nl_rws_object_color_sequence",
                        color_source_guard="structure_or_daymark_field",
                        locator=f"features[{idx}].properties.obj_kleur",
                    )
                )
        opg = str(pr.get("opgeheven") or "").strip()
        if opg and opg != "#":
            vdate, yr, prec = _parse_iso_date(opg)
            if yr:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="service_deactivated_year",
                        value=vdate or str(yr),
                        value_int=yr,
                        value_date=vdate,
                        value_unit="iso_date" if vdate else "year",
                        value_precision=prec,
                        raw_value=f"opgeheven={opg}",
                        semantic_scope="nl_rws_opgeheven_decommissioned_date",
                        temporal_guard="lifecycle_operation_event",
                        locator=f"features[{idx}].properties.opgeheven",
                    )
                )
    ctx.validation_stats["nl_rws_linked_stations"] = len(matched)
    return claims


def extract_fr_merimee(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """French POP Mérimée Monuments Historiques (Licence Ouverte 2.0)."""
    csv_path = RAW / "national/fr_merimee/merimee.csv"
    meta = ctx.verify_meta(csv_path)
    digest = meta["sha256"]
    sub = ctx.registers[ctx.registers["source"].eq("fr_merimee")].set_index("source_id")
    wanted = {str(k).removeprefix("MERIMEE_") for k in sub.index}
    raw_rows: dict[str, tuple[int, dict[str, str]]] = {}
    with csv_path.open(encoding="utf-8-sig", newline="") as f:
        for i, row in enumerate(csv.DictReader(f, delimiter="|")):
            ref = row.get("Reference", "").strip()
            if ref in wanted:
                raw_rows[ref] = (i, row)

    matched = []
    fr_ctrys = {"FR", "GP", "MQ", "PM", "RE"}
    for sid_key, r in sub.iterrows():
        ref = str(sid_key).removeprefix("MERIMEE_")
        # Documented manual exception from pipeline/fabric/sources.py: PA17000092 -> wd:Q3378425
        if ref == "PA17000092" and "wd:Q3378425" in ctx.map_ids:
            hit = LinkHit(
                "wd:Q3378425",
                "wd:Q3378425",
                "release_link",
                "fabric_commune_review",
                "PA17000092;commune=Saint-Georges-de-Didonne;m=23.1",
                23.1,
                2715.6,
            )
            matched.append(((str(sid_key), ref, r), hit))
            continue
        names = [str(r["name"])] if pd.notna(r["name"]) else []
        if ref in raw_rows:
            comm = raw_rows[ref][1].get("Commune_forme_index", "").strip()
            if comm:
                names.append(comm)
        hit, _ = ctx.link_record(
            source="fr_merimee",
            source_id=str(sid_key),
            names=names,
            lat=None if pd.isna(r["lat"]) else float(r["lat"]),
            lon=None if pd.isna(r["lon"]) else float(r["lon"]),
            allowed_countries=fr_ctrys,
            station_type="historic_lighthouse",
            max_name_dist_m=150.0,
            min_gap_m=80.0,
        )
        if hit:
            matched.append(((str(sid_key), ref, r), hit))
    matched = _drop_multilingual_collisions(matched)

    lic = "Licence Ouverte 2.0 (Etalab / Ministère de la Culture POP Mérimée)"
    lic_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    attr_txt = (
        "Ministère de la Culture (France), base Mérimée / POP, Licence Ouverte 2.0"
    )
    claims: list[dict[str, Any]] = []
    for (sid_key, ref, r), hit in matched:
        if ref not in raw_rows:
            continue
        idx, mrow = raw_rows[ref]
        url = f"https://pop.culture.gouv.fr/notice/merimee/{ref}"
        base_kw = {
            "station_id": hit.station_id,
            "entity_id": hit.entity_id,
            "country": ctx.map_by_id[hit.station_id]["country"],
            "source": "fr_merimee",
            "source_kind": "official_heritage",
            "source_record_id": sid_key,
            "source_station_type": "historic_lighthouse",
            "identity_tier": hit.identity_tier,
            "identity_basis": hit.identity_basis,
            "identity_evidence": hit.identity_evidence,
            "identity_distance_m": hit.distance_m,
            "identity_next_gap_m": hit.next_gap_m,
            "license": lic,
            "license_url": lic_url,
            "rights_tier": "permissive_attribution",
            "attribution": attr_txt,
            "source_url": url,
            "raw_file": str(csv_path),
            "raw_sha256": digest,
        }
        claims.append(
            make_claim(
                **base_kw,
                attribute="heritage_register_id",
                value=f"MERIMEE:{ref}",
                raw_value=ref,
                raw_term_id=ref,
                semantic_scope="fr_merimee_reference_id",
                locator=f"record[{idx}].Reference",
            )
        )
        dpro = mrow.get("Date_et_typologie_de_la_protection", "").strip()
        if dpro:
            if "classé MH" in dpro:
                status_str = "classé MH"
            elif "inscrit MH" in dpro:
                status_str = "inscrit MH"
            else:
                status_str = dpro[:80]
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="heritage_protection_status",
                    value=status_str,
                    raw_value=dpro,
                    semantic_scope="fr_monument_historique_protection_level",
                    locator=f"record[{idx}].Date_et_typologie_de_la_protection",
                )
            )
            # Extract earliest protection date token (YYYY/MM/DD or YYYY)
            dates_found = re.findall(r"(\d{4}(?:/\d{2}/\d{2})?)", dpro)
            if dates_found:
                earliest = min(dates_found)
                vdate, yr, prec = _parse_iso_date(earliest)
                if yr:
                    claims.append(
                        make_claim(
                            **base_kw,
                            attribute="heritage_designation_date",
                            value=vdate or str(yr),
                            value_int=yr,
                            value_date=vdate,
                            value_unit="iso_date" if vdate else "year",
                            value_precision=prec,
                            raw_value=dpro,
                            semantic_scope="fr_mh_legal_protection_date_not_construction",
                            temporal_guard="designation_date_not_first_lit",
                            locator=f"record[{idx}].Date_et_typologie_de_la_protection",
                        )
                    )
        aut = mrow.get("Auteur_de_l_edifice", "").strip()
        if aut:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="architect_or_engineer",
                    value=aut,
                    raw_value=aut,
                    semantic_scope="fr_merimee_attributed_architect_or_engineer",
                    locator=f"record[{idx}].Auteur_de_l_edifice",
                )
            )
        dat = mrow.get("Datation_de_l_edifice", "").strip()
        if dat:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="heritage_datation_raw",
                    value=dat,
                    raw_value=dat,
                    semantic_scope="fr_merimee_datation_unresolved_tower_episodes",
                    temporal_guard="unparsed_or_heritage_datation",
                    locator=f"record[{idx}].Datation_de_l_edifice",
                    notes="Building or site episodes; unresolved tower identity. Never equated to first_lit.",
                )
            )
            yrs = sorted(
                {int(y) for y in re.findall(r"\b(1[5-9]\d\d|20[0-2]\d)\b", dat)}
            )
            if yrs:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="construction_year_tokens",
                        value="|".join(str(y) for y in yrs),
                        value_unit="year",
                        value_precision="year" if len(yrs) == 1 else "multi_year",
                        raw_value=dat,
                        semantic_scope="fr_merimee_datation_year_tokens_unresolved_tower",
                        temporal_guard="unparsed_or_heritage_datation",
                        locator=f"record[{idx}].Datation_de_l_edifice",
                    )
                )
        sie = mrow.get("Siecle_de_la_campagne_principale_de_construction", "").strip()
        if sie:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="construction_century",
                    value=sie,
                    raw_value=sie,
                    value_precision="century",
                    semantic_scope="fr_merimee_main_campaign_century",
                    temporal_guard="unparsed_or_heritage_datation",
                    locator=f"record[{idx}].Siecle_de_la_campagne_principale_de_construction",
                )
            )
        stat = mrow.get("Statut_juridique_de_l_edifice", "").strip()
        if stat:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="owner_or_operator",
                    value=stat,
                    raw_value=stat,
                    semantic_scope="fr_merimee_legal_ownership_status",
                    locator=f"record[{idx}].Statut_juridique_de_l_edifice",
                )
            )
        etat = mrow.get("etat_de_conservation", "").strip()
        if etat:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="service_status_official",
                    value=etat,
                    raw_value=etat,
                    semantic_scope="fr_merimee_conservation_or_use_state",
                    locator=f"record[{idx}].etat_de_conservation",
                )
            )
    ctx.validation_stats["fr_merimee_linked_stations"] = len(matched)
    return claims


def extract_uk_hes(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """Historic Environment Scotland Listed Buildings (OGL-UK-3.0)."""
    zp = RAW / "national/uk_hes_scotland/lb_scotland.zip"
    meta = ctx.verify_meta(zp)
    digest = meta["sha256"]
    sub = ctx.registers[ctx.registers["source"].eq("uk_hes_scotland")].copy()
    matched = []
    for r in sub.itertuples():
        if pd.notna(r.station_type) and "ancillary" in str(r.station_type).casefold():
            continue
        hit, _ = ctx.link_record(
            source="uk_hes_scotland",
            source_id=str(r.source_id),
            names=[str(r.name)] if pd.notna(r.name) else [],
            lat=None if pd.isna(r.lat) else float(r.lat),
            lon=None if pd.isna(r.lon) else float(r.lon),
            allowed_countries={"GB"},
            station_type=None if pd.isna(r.station_type) else str(r.station_type),
            max_name_dist_m=150.0,
            min_gap_m=80.0,
        )
        if hit:
            matched.append((r, hit))
    matched = _drop_multilingual_collisions(matched)
    if not matched:
        return []
    g = gpd.read_file(f"zip://{zp}", layer="Listed_Buildings", ignore_geometry=True)
    g["sid_key"] = (
        "HES_"
        + g["DES_REF"].astype(str)
        + "_"
        + g["ENT_REF"].astype(str)
        + "_"
        + g["ENT_SEQ"].astype(str)
    )
    g_map = g.set_index("sid_key").to_dict("index")

    lic = "OGL-UK-3.0 (Historic Environment Scotland Listed Buildings)"
    lic_url = (
        "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/"
    )
    attr_txt = "Contains Historic Environment Scotland and Ordnance Survey data © Crown copyright and database right (OGL v3.0)"
    claims: list[dict[str, Any]] = []
    for r, hit in matched:
        hrow = g_map.get(str(r.source_id))
        if not hrow:
            continue
        dref = str(hrow.get("DES_REF") or "").strip()
        link_url = str(hrow.get("LINK") or r.url)
        base_kw = {
            "station_id": hit.station_id,
            "entity_id": hit.entity_id,
            "country": ctx.map_by_id[hit.station_id]["country"],
            "source": "uk_hes_scotland",
            "source_kind": "official_heritage",
            "source_record_id": str(r.source_id),
            "source_station_type": "listed_lighthouse_scotland",
            "identity_tier": hit.identity_tier,
            "identity_basis": hit.identity_basis,
            "identity_evidence": hit.identity_evidence,
            "identity_distance_m": hit.distance_m,
            "identity_next_gap_m": hit.next_gap_m,
            "license": lic,
            "license_url": lic_url,
            "rights_tier": "permissive_attribution",
            "attribution": attr_txt,
            "source_url": link_url,
            "raw_file": str(zp),
            "raw_sha256": digest,
        }
        if dref:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="heritage_register_id",
                    value=f"HES:{dref}",
                    raw_value=dref,
                    raw_term_id=dref,
                    semantic_scope="uk_hes_listed_building_ref",
                    locator=f"Listed_Buildings / DES_REF={dref}",
                )
            )
        cat = str(hrow.get("CATEGORY") or "").strip()
        if cat in ("A", "B", "C", "C(S)"):
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="heritage_protection_status",
                    value=f"Listed Building Category {cat}",
                    raw_value=f"CATEGORY={cat}",
                    semantic_scope="uk_hes_listed_building_category",
                    locator=f"Listed_Buildings / DES_REF={dref} / CATEGORY",
                )
            )
        vdate, yr, prec = _parse_iso_date(hrow.get("DESIGNATED"))
        if yr:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="heritage_designation_date",
                    value=vdate or str(yr),
                    value_int=yr,
                    value_date=vdate,
                    value_unit="iso_date" if vdate else "year",
                    value_precision=prec,
                    raw_value=str(hrow.get("DESIGNATED")),
                    semantic_scope="uk_hes_listing_date_not_construction",
                    temporal_guard="designation_date_not_first_lit",
                    locator=f"Listed_Buildings / DES_REF={dref} / DESIGNATED",
                )
            )
    ctx.validation_stats["uk_hes_linked_stations"] = len(matched)
    return claims


def extract_us_nrhp(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """US National Register of Historic Places (Public Domain)."""
    sub = ctx.registers[ctx.registers["source"].eq("us_nps_nrhp")].copy()
    matched = []
    us_ctrys = {"US", "MP", "FM", "VI", "PR", "GU", "AS", "UM"}
    for r in sub.itertuples():
        hit, _ = ctx.link_record(
            source="us_nps_nrhp",
            source_id=str(r.source_id),
            names=[str(r.name)] if pd.notna(r.name) else [],
            lat=None if pd.isna(r.lat) else float(r.lat),
            lon=None if pd.isna(r.lon) else float(r.lon),
            allowed_countries=us_ctrys,
            station_type="historic_lighthouse",
            max_name_dist_m=150.0,
            min_gap_m=80.0,
        )
        if hit:
            matched.append((r, hit))
    matched = _drop_multilingual_collisions(matched)
    if not matched:
        return []
    wanted = {str(r.source_id).removeprefix("NRHP_") for r, _ in matched}
    raw_map: dict[str, tuple[str, str, int, dict[str, Any]]] = {}
    for p in sorted((RAW / "national/us_nps_nrhp/points").glob("*.json")):
        if p.name.endswith(".meta.json"):
            continue
        meta = ctx.verify_meta(p)
        digest = meta["sha256"]
        for i, feat in enumerate(json.loads(p.read_bytes()).get("features", [])):
            a = feat.get("attributes") or feat.get("properties") or {}
            ref = str(a.get("NRIS_Refnum") or "").strip()
            if ref in wanted and ref not in raw_map:
                raw_map[ref] = (str(p), digest, i, a)

    lic = "Public Domain (U.S. National Park Service NRHP, 17 U.S.C. § 105)"
    lic_url = "https://www.nps.gov/subjects/nationalregister/data-downloads.htm"
    attr_txt = "U.S. National Park Service, National Register of Historic Places (Public Domain)"
    claims: list[dict[str, Any]] = []
    for r, hit in matched:
        ref = str(r.source_id).removeprefix("NRHP_")
        info = raw_map.get(ref)
        if not info:
            continue
        rfile, rsha, idx, a = info
        url = str(a.get("NARA_URL") or r.url)
        base_kw = {
            "station_id": hit.station_id,
            "entity_id": hit.entity_id,
            "country": ctx.map_by_id[hit.station_id]["country"],
            "source": "us_nps_nrhp",
            "source_kind": "official_heritage",
            "source_record_id": str(r.source_id),
            "source_station_type": str(a.get("ResType") or "historic_lighthouse"),
            "identity_tier": hit.identity_tier,
            "identity_basis": hit.identity_basis,
            "identity_evidence": hit.identity_evidence,
            "identity_distance_m": hit.distance_m,
            "identity_next_gap_m": hit.next_gap_m,
            "license": lic,
            "license_url": lic_url,
            "rights_tier": "public_domain",
            "attribution": attr_txt,
            "source_url": url,
            "raw_file": rfile,
            "raw_sha256": rsha,
        }
        claims.append(
            make_claim(
                **base_kw,
                attribute="heritage_register_id",
                value=f"NRHP:{ref}",
                raw_value=ref,
                raw_term_id=ref,
                semantic_scope="us_nrhp_reference_number",
                locator=f"features[{idx}].attributes.NRIS_Refnum",
            )
        )
        is_nhl = str(a.get("Is_NHL") or "").strip().casefold() in (
            "true",
            "yes",
            "1",
            "y",
            "x",
        )
        st_lbl = str(a.get("STATUS") or "Listed").strip()
        prot = "National Historic Landmark (NHL)" if is_nhl else f"NRHP {st_lbl}"
        claims.append(
            make_claim(
                **base_kw,
                attribute="heritage_protection_status",
                value=prot,
                raw_value=f"STATUS={st_lbl}; Is_NHL={a.get('Is_NHL')}",
                semantic_scope="us_nrhp_or_nhl_status",
                locator=f"features[{idx}].attributes.STATUS",
            )
        )
        vdate, yr, prec = _parse_iso_date(a.get("CertDate"))
        if yr:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="heritage_designation_date",
                    value=vdate or str(yr),
                    value_int=yr,
                    value_date=vdate,
                    value_unit="iso_date" if vdate else "year",
                    value_precision=prec,
                    raw_value=str(a.get("CertDate")),
                    semantic_scope="us_nrhp_certification_date_not_construction",
                    temporal_guard="designation_date_not_first_lit",
                    locator=f"features[{idx}].attributes.CertDate",
                )
            )
    ctx.validation_stats["us_nps_nrhp_linked_stations"] = len(matched)
    return claims


def _parse_nps94_block_full(
    page: str, index: int
) -> tuple[dict[str, tuple[int, str]], str]:
    """Column-safe parser for NPS 1994 Inventory tower block (extends pipeline.fabric.inventory)."""
    starts = [m.start() for m in re.finditer(r"(?m)^[ \t]*Location:", page)] + [
        len(page)
    ]
    if index - 1 >= len(starts) - 1:
        return {}, "missing_location_block"
    lines = page[starts[index - 1] : starts[index]].splitlines()
    anchors = [
        (i, line.index("Year Existing Historic Tower"))
        for i, line in enumerate(lines)
        if "Year Existing Historic Tower Constructed:" in line
    ]
    if len(anchors) != 1:
        return {}, "missing_tower_block"
    start, col = anchors[0]
    joined = " ".join(lines)
    if re.search(r"Is there a Newer Tower\?\s*Y\s*E\s*S", joined, re.IGNORECASE):
        return {}, "nps94_newer_tower_exists"
    fields: dict[str, tuple[int, str]] = {}
    for i, line in enumerate(lines[start : min(len(lines), start + 26)], start + 1):
        if abs(len(line) - len(line.lstrip()) - col) > 3:
            continue
        text = re.split(r"  +", line.strip(), maxsplit=1)[0]
        if text.startswith("Current Use:"):
            break
        if text.startswith("Is the Light Operational?"):
            fields["operational"] = (i, text.partition("?")[2].strip())
        elif ":" in text:
            k, _, v = text.partition(":")
            k = k.strip()
            if (
                k
                in (
                    "Year Existing Historic Tower Constructed",
                    "Construction Materials",
                    "Markings/Patterns",
                    "Shape",
                    "Relationship to Other Structures",
                    "Tower Height",
                    "Original Optic",
                )
                and k not in fields
            ):
                fields[k] = (i, v.strip())
    return fields, ""


def extract_nps94(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """NPS 1994 Inventory of Historic Light Stations (Public Domain fields only)."""
    pdf = RAW / "history/us1994.pdf"
    meta = ctx.verify_meta(pdf)
    digest = meta["sha256"]
    if digest != "076c74b6a8645a90c7cf0b47e022555065671ad6bd11cac0cb1a0e3a34a516eb":
        raise ValueError("NPS 1994 PDF SHA-256 changed")
    pages = (
        subprocess.check_output(["pdftotext", "-layout", str(pdf), "-"])
        .decode("utf-8", errors="replace")
        .split("\f")
    )
    inv = pd.read_parquet(RELEASE / "separate/history/nps_inventory.parquet").set_index(
        "inventory_id"
    )
    links = pd.read_parquet(RELEASE / "separate/history/nps_links.parquet").set_index(
        "inventory_id"
    )

    # Build strict USCG NAVCEN candidate index (same method as pipeline/fabric/inventory.py)
    us = ctx.lights[ctx.lights["source"].eq("uscg")].copy()
    us["station_id"] = us["entity_id"].map(ctx.entity_to_station)
    us["key"] = us["name"].map(nps_name_key)
    us = us[us["station_id"].isin(ctx.map_ids)]
    us = us[
        us["structure_type"].eq("LT HOUSE")
        & us["status"].eq("listed")
        & us["aid_subtype"].eq("FX")
    ]
    us = us[
        (us["entity_id"] == us["light_id"])
        | (
            us["accepted"].eq(True)
            & us["evidence"].isin(["catalog", "both", "admiralty"])
            & us["meters"].le(100)
        )
    ]
    us = us[us.groupby(["region", "key"])["station_id"].transform("nunique").eq(1)]
    us = us.sort_values("record_id").drop_duplicates(["region", "key"])
    nav_map = {(r.region, r.key): (r.station_id, r.record_id) for r in us.itertuples()}

    linked_st = ctx.map_stations.dropna(subset=["nps_inventory_id"]).set_index(
        "nps_inventory_id"
    )
    known = dict(zip(linked_st.index, linked_st["station_id"]))
    inv_keys = Counter(
        (US_STATE_NAME_TO_CODE.get(str(r.region).upper()), nps_name_key(r.name))
        for r in inv.itertuples()
    )

    lic = "Public Domain (NPS 1994 Inventory of Historic Light Stations, factual fields only)"
    lic_url = meta.get(
        "url",
        "https://www.npshistory.com/publications/historic-light-stations-1994.pdf",
    )
    attr_txt = "U.S. National Park Service, Inventory of Historic Light Stations (1994), Public Domain"
    claims: list[dict[str, Any]] = []
    n_linked = 0

    for ref, item in inv.iterrows():
        if bool(item["multiple"]):
            continue
        st_code = US_STATE_NAME_TO_CODE.get(str(item["region"]).upper())
        nk = nps_name_key(item["name"])
        sid = known.get(ref)
        alt = (
            nav_map.get((st_code, nk))
            if inv_keys[(st_code, nk)] == 1 and len(nk) >= 5
            else None
        )
        if sid and alt and sid != alt[0]:
            continue
        basis = ""
        dist_m = None
        if sid is None:
            if alt is None or alt[0] in set(known.values()):
                continue
            sid = alt[0]
            basis = f"nps94+navcen:{alt[1]}"
        elif ref == "NPS94-284-1" and sid == "wd:Q2508238":
            basis = "nps94_hatteras_review"
        else:
            if ref not in links.index:
                continue
            lr = links.loc[ref]
            if not bool(lr["same_name"]) or lr["entity_id"] != sid:
                continue
            if sid != "us_nps_nrhp:" + str(lr["source_id"]) and (
                pd.isna(lr["m"]) or float(lr["m"]) > 125.0
            ):
                continue
            dist_m = None if pd.isna(lr["m"]) else float(lr["m"])
            basis = f"nps94+nrhp:{lr['source_id']}"

        if sid not in ctx.map_ids:
            continue
        srow = ctx.map_by_id[sid]
        if nps_name_key(srow["name"]) != nk or srow["country"] != "US":
            continue
        n_linked += 1
        _, pno_s, idx_s = str(ref).split("-")
        pno, bidx = int(pno_s), int(idx_s)
        fields, reason = _parse_nps94_block_full(pages[pno - 1], bidx)
        op_state = fields.get("operational", (0, ""))[1].upper() if fields else ""
        base_kw = {
            "station_id": sid,
            "entity_id": srow["entity_id"],
            "country": "US",
            "source": "nps94",
            "source_kind": "official_heritage",
            "source_record_id": str(ref),
            "source_station_type": "historic_lighthouse",
            "identity_tier": "release_link"
            if "nrhp" in basis or "hatteras" in basis
            else "corroborated_region_name",
            "identity_basis": basis,
            "identity_evidence": f"{basis};state={st_code};key={nk}",
            "identity_distance_m": dist_m,
            "license": lic,
            "license_url": lic_url,
            "rights_tier": "public_domain",
            "attribution": attr_txt,
            "source_url": f"{lic_url}#page={pno}",
            "raw_file": str(pdf),
            "raw_sha256": digest,
        }
        # Station established (even if newer tower exists — station-level fact!)
        if pd.notna(item["year_station_established"]):
            ye = int(item["year_station_established"])
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="station_established_year",
                    value=str(ye),
                    value_int=ye,
                    value_unit="year",
                    value_precision="year",
                    raw_value=str(item["station_raw"] or ye),
                    semantic_scope="nps94_station_established_not_first_lit",
                    temporal_guard="establishment_not_first_lit",
                    locator=f"PDF p.{pno}, Location #{bidx}, Year Station Established",
                )
            )
        if reason:
            continue
        note_op = f"nps94_operational_1994={op_state}" if op_state else None
        # Tower built
        if (
            pd.notna(item["year_tower_built"])
            and "Year Existing Historic Tower Constructed" in fields
        ):
            yt = int(item["year_tower_built"])
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="tower_built_year",
                    value=str(yt),
                    value_int=yt,
                    value_unit="year",
                    value_precision="year",
                    raw_value=fields["Year Existing Historic Tower Constructed"][1]
                    or str(yt),
                    semantic_scope="nps94_existing_historic_tower_constructed_1994",
                    temporal_guard="construction_or_modification",
                    locator=f"PDF p.{pno}, Location #{bidx}, Year Existing Historic Tower Constructed",
                    notes=note_op,
                )
            )
        # Tower height (ft -> m)
        if "Tower Height" in fields:
            lno, htxt = fields["Tower Height"]
            mh = re.fullmatch(
                r"(\d+(?:\.\d+)?)\s*(?:ft\.?|feet|')?", htxt.strip(), re.IGNORECASE
            )
            if mh:
                ft = float(mh.group(1))
                hm = round(ft * 0.3048, 3)
                if 0.5 <= hm <= 200.0:
                    claims.append(
                        make_claim(
                            **base_kw,
                            attribute="tower_height_m",
                            value=f"{hm:.2f}".rstrip("0").rstrip("."),
                            value_num=hm,
                            value_unit="m",
                            value_precision="ft_converted",
                            raw_value=f"{htxt} ft",
                            semantic_scope="nps94_existing_tower_height_ft_converted",
                            locator=f"PDF p.{pno}, Location #{bidx}, line {lno}, Tower Height",
                            notes=note_op,
                        )
                    )
        # Shape
        if "Shape" in fields:
            lno, stxt = fields["Shape"]
            sl = re.sub(r"\s+", " ", stxt.casefold().strip(" ."))
            mapped_sh = NPS_SHAPE_MAP.get(sl)
            if mapped_sh:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="structure_shape",
                        value=mapped_sh,
                        raw_value=stxt,
                        semantic_scope="nps94_existing_tower_shape",
                        locator=f"PDF p.{pno}, Location #{bidx}, line {lno}, Shape",
                        notes=note_op,
                    )
                )
        # Single clean color or style from Markings/Patterns (tower block only!)
        if "Markings/Patterns" in fields:
            lno, mtxt = fields["Markings/Patterns"]
            ml = mtxt.casefold().strip(" .")
            if ml in EN_COLOR_WORDS:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="structure_base_color",
                        value=EN_COLOR_WORDS[ml],
                        raw_value=mtxt,
                        semantic_scope="nps94_tower_markings_single_color",
                        color_source_guard="structure_or_daymark_field",
                        locator=f"PDF p.{pno}, Location #{bidx}, line {lno}, Markings/Patterns",
                        notes=note_op,
                    )
                )
            ms = NPS_STYLE_RE.fullmatch(mtxt.strip())
            if ms and ms.group(1).casefold() != "victorian":
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="architectural_style",
                        value=ms.group(1).casefold().replace(" ", "_"),
                        raw_value=mtxt,
                        semantic_scope="nps94_tower_markings_style",
                        locator=f"PDF p.{pno}, Location #{bidx}, line {lno}, Markings/Patterns",
                        notes=note_op,
                    )
                )
        # Original optic & year
        if "Original Optic" in fields:
            lno, otxt = fields["Original Optic"]
            if otxt and otxt.upper() not in ("UNKNOWN", "N/A", "NONE"):
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="original_optic_raw",
                        value=otxt,
                        raw_value=otxt,
                        semantic_scope="nps94_original_optic_text",
                        locator=f"PDF p.{pno}, Location #{bidx}, line {lno}, Original Optic",
                    )
                )
                fo = parse_fresnel_order(otxt)
                if (
                    fo
                    and "fresnel" in otxt.casefold()
                    or (fo and "order" in otxt.casefold())
                ):
                    claims.append(
                        make_claim(
                            **base_kw,
                            attribute="fresnel_order",
                            value=fo,
                            raw_value=otxt,
                            semantic_scope="nps94_original_optic_order_historical",
                            locator=f"PDF p.{pno}, Location #{bidx}, line {lno}, Original Optic",
                            notes="Historical original optic order in NPS 1994 inventory; may differ from current optic.",
                        )
                    )
                odates = re.findall(r"\((1[6-9]\d\d)\)", otxt)
                if len(odates) == 1:
                    yo = int(odates[0])
                    if yo <= 1994:
                        claims.append(
                            make_claim(
                                **base_kw,
                                attribute="optic_original_year",
                                value=str(yo),
                                value_int=yo,
                                value_unit="year",
                                value_precision="year",
                                raw_value=otxt,
                                semantic_scope="nps94_original_optic_parenthetical_year_not_first_lit",
                                temporal_guard="optic_event_not_first_lit",
                                locator=f"PDF p.{pno}, Location #{bidx}, line {lno}, Original Optic",
                                notes="Parenthetical year on NPS 1994 Original Optic field; not guaranteed to be installation vs manufacture vs first_lit.",
                            )
                        )
    ctx.validation_stats["nps94_linked_stations"] = n_linked
    return claims


def extract_uscg_heights(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """USCG NAVCEN GeoJSON (Public Domain) STRUCTURE_HEIGHT & TOWER_HEIGHT with focal-plane guard."""
    us = ctx.lights[ctx.lights["source"].eq("uscg")].copy()
    us["station_id"] = us["entity_id"].map(ctx.entity_to_station)
    us = us[
        us["station_id"].isin(ctx.map_ids)
        & us["status"].eq("listed")
        & us["aid_subtype"].eq("FX")
    ]
    # Require strong light-to-station link (same rule as pipeline/fabric/sources.py)
    strong = (us["entity_id"] == us["light_id"]) | (
        us["accepted"].eq(True)
        & ~us["conflict"].fillna(False).astype(bool)
        & ~us["floating_replacement"].fillna(False).astype(bool)
        & us["evidence"].isin(["admiralty", "catalog", "both"])
        & us["meters"].le(100)
    )
    us = us[strong]
    lic = "Public Domain (USCG NAVCEN Light List, 17 U.S.C. § 105)"
    lic_url = "https://www.navcen.uscg.gov/light-lists"
    attr_txt = "U.S. Coast Guard Navigation Center (NAVCEN), Light List GeoJSON (Public Domain)"
    claims: list[dict[str, Any]] = []

    for rf, grp in us.groupby("raw_file"):
        p = RAW / rf
        meta = ctx.verify_meta(p)
        digest = meta["sha256"]
        url = meta.get("url", lic_url)
        feats = json.loads(p.read_bytes())["features"]
        for r in grp.itertuples():
            pr = feats[int(r.row_number)]["properties"]
            srow = ctx.map_by_id[r.station_id]
            stype = str(pr.get("STRUCTURE_TYPE") or "").strip()
            base_kw = {
                "station_id": r.station_id,
                "entity_id": r.entity_id,
                "country": srow["country"],
                "source": "uscg_navcen",
                "source_kind": "official_hydrographic",
                "source_record_id": str(r.record_id),
                "source_station_type": stype or None,
                "identity_tier": "direct_key",
                "identity_basis": "self"
                if r.entity_id == r.light_id
                else f"light:{r.evidence}",
                "identity_evidence": f"LLEN_UID={r.llen_uid};m={0.0 if pd.isna(r.meters) else float(r.meters):.1f}",
                "identity_distance_m": 0.0 if pd.isna(r.meters) else float(r.meters),
                "license": lic,
                "license_url": lic_url,
                "rights_tier": "public_domain",
                "attribution": attr_txt,
                "source_url": url,
                "raw_file": str(p),
                "raw_sha256": digest,
            }
            if stype and stype.upper() not in ("NONE", "OTHER"):
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="structure_category_official",
                        value=stype,
                        raw_value=stype,
                        semantic_scope="uscg_structure_type_code",
                        locator=f"features[{r.row_number}].properties.STRUCTURE_TYPE",
                    )
                )
            fp_ft = pd.to_numeric(pr.get("LIGHT_FOCAL_PLANE"), errors="coerce")
            th_ft = pd.to_numeric(pr.get("TOWER_HEIGHT"), errors="coerce")
            sh_ft = pd.to_numeric(pr.get("STRUCTURE_HEIGHT"), errors="coerce")
            shu = str(pr.get("STRUCTURE_HEIGHT_UNIT") or "").strip().upper()
            emitted_usable_h = False
            if pd.notna(th_ft) and th_ft > 0:
                hm = round(float(th_ft) * 0.3048, 3)
                if 0.5 <= hm <= 200.0:
                    eq_fp = pd.notna(fp_ft) and abs(float(th_ft) - float(fp_ft)) <= 1.0
                    if eq_fp:
                        claims.append(
                            make_claim(
                                **base_kw,
                                attribute="tower_height_m",
                                value=f"{hm:.2f}".rstrip("0").rstrip("."),
                                value_num=hm,
                                value_unit="m",
                                value_precision="ft_converted",
                                raw_value=f"TOWER_HEIGHT={th_ft} (fp={fp_ft})",
                                semantic_scope="uscg_tower_height_equals_focal_ambiguous",
                                locator=f"features[{r.row_number}].properties.TOWER_HEIGHT",
                                status="candidate",
                                quarantine_reason="uscg_height_equals_focal_plane",
                                baseline_relation="uncompared_candidate",
                            )
                        )
                    else:
                        claims.append(
                            make_claim(
                                **base_kw,
                                attribute="tower_height_m",
                                value=f"{hm:.2f}".rstrip("0").rstrip("."),
                                value_num=hm,
                                value_unit="m",
                                value_precision="ft_converted",
                                raw_value=f"TOWER_HEIGHT={th_ft} ft (fp={fp_ft})",
                                semantic_scope=(
                                    "uscg_tower_height_ft_distinct_from_focal"
                                    if pd.notna(fp_ft)
                                    else "uscg_tower_height_ft_focal_absent"
                                ),
                                locator=f"features[{r.row_number}].properties.TOWER_HEIGHT",
                                notes=(
                                    "Verified distinct from LIGHT_FOCAL_PLANE (>1 ft difference)."
                                    if pd.notna(fp_ft)
                                    else "LIGHT_FOCAL_PLANE absent in USCG feature; TOWER_HEIGHT not directly compared against focal plane."
                                ),
                            )
                        )
                        emitted_usable_h = True
            if not emitted_usable_h and pd.notna(sh_ft) and sh_ft > 0 and shu == "FT":
                hm = round(float(sh_ft) * 0.3048, 3)
                if 0.5 <= hm <= 200.0:
                    eq_fp = pd.notna(fp_ft) and abs(float(sh_ft) - float(fp_ft)) <= 1.0
                    if eq_fp:
                        claims.append(
                            make_claim(
                                **base_kw,
                                attribute="tower_height_m",
                                value=f"{hm:.2f}".rstrip("0").rstrip("."),
                                value_num=hm,
                                value_unit="m",
                                value_precision="ft_converted",
                                raw_value=f"STRUCTURE_HEIGHT={sh_ft} FT (fp={fp_ft})",
                                semantic_scope="uscg_structure_height_equals_focal_ambiguous",
                                locator=f"features[{r.row_number}].properties.STRUCTURE_HEIGHT",
                                status="candidate",
                                quarantine_reason="uscg_height_equals_focal_plane",
                                baseline_relation="uncompared_candidate",
                                notes="STRUCTURE_HEIGHT matches LIGHT_FOCAL_PLANE within 1 ft; cannot separate tower height from focal plane above water.",
                            )
                        )
                    else:
                        claims.append(
                            make_claim(
                                **base_kw,
                                attribute="tower_height_m",
                                value=f"{hm:.2f}".rstrip("0").rstrip("."),
                                value_num=hm,
                                value_unit="m",
                                value_precision="ft_converted",
                                raw_value=f"STRUCTURE_HEIGHT={sh_ft} FT (fp={fp_ft})",
                                semantic_scope=(
                                    "uscg_structure_height_ft_distinct_from_focal"
                                    if pd.notna(fp_ft)
                                    else "uscg_structure_height_ft_focal_absent"
                                ),
                                locator=f"features[{r.row_number}].properties.STRUCTURE_HEIGHT",
                                notes=(
                                    "Verified distinct from LIGHT_FOCAL_PLANE (>1 ft difference)."
                                    if pd.notna(fp_ft)
                                    else "LIGHT_FOCAL_PLANE absent in USCG feature; STRUCTURE_HEIGHT not directly compared against focal plane."
                                ),
                            )
                        )
    return claims


def extract_ca_parks_heritage(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """Parks Canada Federal Heritage Designations 2026 (OGL-Canada) — strict unique name + province bbox."""
    csv_path = RAW / "national/ca_parks_heritage/federal_heritage_designations_2026.csv"
    meta = ctx.verify_meta(csv_path)
    digest = meta["sha256"]
    lic = (
        "Open Government Licence - Canada (Parks Canada Federal Heritage Designations)"
    )
    lic_url = "https://open.canada.ca/en/open-government-licence-canada"
    attr_txt = "Parks Canada, Directory of Federal Heritage Designations (2026), Open Government Licence – Canada"
    cat_url = meta.get(
        "url",
        "https://open.canada.ca/data/dataset/49d5ba7d-d860-40d9-9183-892979e4acbe",
    )

    rows = []
    with csv_path.open(encoding="utf-8-sig", errors="replace", newline="") as f:
        for i, r in enumerate(csv.DictReader(f)):
            dt = r.get("Designation type", "").strip()
            dn = r.get("Designation name", "").strip()
            if (
                "lighthouse" in dt.casefold()
                or "lighthouse" in dn.casefold()
                or r.get("Heritage Lighthouse Number", "").strip()
            ):
                if dn.casefold().startswith(
                    ("construction of ", "first ", "battle of ", "wreck of ")
                ):
                    continue
                rows.append((i, r))

    ca_st = ctx.map_stations[ctx.map_stations["country"].eq("CA")].copy()
    name_to_sids: dict[str, list[str]] = defaultdict(list)
    for r in ca_st.itertuples():
        for cn in ctx.station_names_clean[r.station_id]:
            if len(cn) >= 5:
                name_to_sids[cn].append(r.station_id)
    # Count unique clean names among rows (deduplicating same physical lighthouse holding both NHS and Heritage Lighthouse rows)
    key_provs = defaultdict(set)
    for _, r in rows:
        cn = clean_name(r.get("Designation name", ""))
        prov = r.get("Province or territory", "").strip()
        if cn:
            key_provs[cn].add(prov)

    claims: list[dict[str, Any]] = []
    linked_sids = set()
    for i, r in rows:
        fhd_id = r.get(
            "Directory of Federal Heritage Designations Identifier", ""
        ).strip()
        dn = r.get("Designation name", "").strip()
        prov = r.get("Province or territory", "").strip()
        cn = clean_name(dn)
        if (
            not fhd_id
            or len(cn) < 5
            or prov not in CA_PROV_BBOX
            or len(key_provs[cn]) > 1
        ):
            continue
        lat_min, lat_max, lon_min, lon_max = CA_PROV_BBOX[prov]
        cands = []
        for sid in name_to_sids.get(cn, []):
            sr = ctx.map_by_id[sid]
            if (
                lat_min <= sr["lat"] <= lat_max and lon_min <= sr["lon"] <= lon_max
            ) and (not directional_conflict(dn, sr["name"])):
                cands.append(sid)
        cands = sorted(set(cands))
        if len(cands) != 1:
            continue
        sid = cands[0]
        linked_sids.add(sid)
        sr = ctx.map_by_id[sid]
        base_kw = {
            "station_id": sid,
            "entity_id": sr["entity_id"],
            "country": "CA",
            "source": "ca_parks_heritage",
            "source_kind": "official_heritage",
            "source_record_id": f"CA_FHD_{fhd_id}",
            "source_station_type": r.get("Designation type", "").strip()
            or "heritage_lighthouse",
            "identity_tier": "corroborated_region_name",
            "identity_basis": "ca_province_bbox+unique_exact_name",
            "identity_evidence": f"prov={prov};key={cn};fhd={fhd_id}",
            "license": lic,
            "license_url": lic_url,
            "rights_tier": "permissive_attribution",
            "attribution": attr_txt,
            "source_url": cat_url,
            "raw_file": str(csv_path),
            "raw_sha256": digest,
        }
        claims.append(
            make_claim(
                **base_kw,
                attribute="heritage_register_id",
                value=f"CA_FHD:{fhd_id}",
                raw_value=fhd_id,
                raw_term_id=fhd_id,
                semantic_scope="parks_canada_fhd_id",
                locator=f"row[{i}].FHD_ID",
            )
        )
        hln = r.get("Heritage Lighthouse Number", "").strip()
        if hln:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="heritage_register_id",
                    value=f"CA_HLN:{hln}",
                    raw_value=hln,
                    raw_term_id=hln,
                    semantic_scope="parks_canada_heritage_lighthouse_number",
                    locator=f"row[{i}].Heritage Lighthouse Number",
                )
            )
        dtype = r.get("Designation type", "").strip()
        if dtype:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="heritage_protection_status",
                    value=dtype,
                    raw_value=f"{dtype} ({r.get('Designation statute', '').strip()})",
                    semantic_scope="parks_canada_designation_type",
                    locator=f"row[{i}].Designation type",
                )
            )
        vdate, yr, prec = _parse_iso_date(r.get("Designation date"))
        if yr:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="heritage_designation_date",
                    value=vdate or str(yr),
                    value_int=yr,
                    value_date=vdate,
                    value_unit="iso_date" if vdate else "year",
                    value_precision=prec,
                    raw_value=r.get("Designation date", "").strip(),
                    semantic_scope="parks_canada_designation_date_not_construction",
                    temporal_guard="designation_date_not_first_lit",
                    locator=f"row[{i}].Designation date",
                )
            )
        cs_raw = r.get("Construction start date", "").strip()
        ce_raw = r.get("Construction end date", "").strip()
        cs_yrs = re.findall(r"\b(1[6-9]\d\d|20[0-2]\d)\b", cs_raw)
        ce_yrs = re.findall(r"\b(1[6-9]\d\d|20[0-2]\d)\b", ce_raw)
        if len(ce_yrs) == 1 and re.fullmatch(r"\d{4}", ce_raw):
            yc = int(ce_yrs[0])
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="tower_built_year",
                    value=str(yc),
                    value_int=yc,
                    value_unit="year",
                    value_precision="year",
                    raw_value=f"start={cs_raw}; end={ce_raw}",
                    semantic_scope="parks_canada_construction_end_year_designated_structure",
                    temporal_guard="construction_or_modification",
                    locator=f"row[{i}].Construction end date",
                    notes="Construction end date of designated heritage structure; may be a successor tower.",
                )
            )
        if (
            len(cs_yrs) == 1
            and re.fullmatch(r"\d{4}", cs_raw)
            and (not ce_yrs or cs_yrs[0] != ce_yrs[0])
        ):
            ys = int(cs_yrs[0])
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="construction_start_year",
                    value=str(ys),
                    value_int=ys,
                    value_unit="year",
                    value_precision="year",
                    raw_value=cs_raw,
                    semantic_scope="parks_canada_construction_start_year",
                    temporal_guard="construction_or_modification",
                    locator=f"row[{i}].Construction start date",
                )
            )
        cust = r.get("Custodian", "").strip()
        if cust:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="owner_or_operator",
                    value=cust,
                    raw_value=cust,
                    semantic_scope="parks_canada_custodian",
                    locator=f"row[{i}].Custodian",
                )
            )
        arch = r.get("Associated Persons/Organizations/Architect/Builder", "").strip()
        if arch:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="architect_or_engineer",
                    value=arch,
                    raw_value=arch,
                    semantic_scope="parks_canada_associated_architect_or_builder",
                    locator=f"row[{i}].Associated Persons/Organizations/Architect/Builder",
                )
            )
    ctx.validation_stats["ca_parks_heritage_linked_stations"] = len(linked_sids)
    return claims


def extract_asia_pacific_registers(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """Permissive regional registers: kr_khoa_lndmrk, tw_motcmpb, jp_jcg_supplements, jp_jcg_meiji, cl_cmn."""
    claims: list[dict[str, Any]] = []

    # 1. kr_khoa_lndmrk (KOGL-Unrestricted) — tower_height_m
    kr = ctx.registers[ctx.registers["source"].eq("kr_khoa_lndmrk")].copy()
    matched = []
    for r in kr.itertuples():
        if pd.isna(r.tower_height_m):
            continue
        hit, _ = ctx.link_record(
            source="kr_khoa_lndmrk",
            source_id=str(r.source_id),
            names=[x for x in (r.name, r.name_local) if pd.notna(x) and str(x).strip()],
            lat=None if pd.isna(r.lat) else float(r.lat),
            lon=None if pd.isna(r.lon) else float(r.lon),
            allowed_countries=None if pd.isna(r.country) else {str(r.country)},
            station_type="landmark_or_tower",
            max_name_dist_m=150.0,
            min_gap_m=80.0,
        )
        if hit:
            matched.append((r, hit))
    matched = _drop_multilingual_collisions(matched)
    for r, hit in matched:
        hm = float(r.tower_height_m)
        if 0.5 <= hm <= 200.0:
            claims.append(
                make_claim(
                    station_id=hit.station_id,
                    entity_id=hit.entity_id,
                    country=ctx.map_by_id[hit.station_id]["country"],
                    attribute="tower_height_m",
                    value=f"{hm:.2f}".rstrip("0").rstrip("."),
                    value_num=hm,
                    value_unit="m",
                    value_precision="exact",
                    raw_value=f"verlen={hm}",
                    semantic_scope="s57_verlen_vertical_length_m",
                    source="kr_khoa_lndmrk",
                    source_kind="official_hydrographic",
                    source_record_id=str(r.source_id),
                    source_station_type="landmark_or_tower",
                    identity_tier=hit.identity_tier,
                    identity_basis=hit.identity_basis,
                    identity_evidence=hit.identity_evidence,
                    identity_distance_m=hit.distance_m,
                    identity_next_gap_m=hit.next_gap_m,
                    license=str(r.license),
                    rights_tier="public_domain",
                    attribution="KHOA / Ministry of Oceans and Fisheries (Korea), KOGL unrestricted",
                    source_url=str(r.url),
                    raw_file=str(r.raw_file),
                    raw_sha256=str(r.raw_sha256),
                    locator=f"{r.source_id} / verlen",
                )
            )

    # 2. tw_motcmpb (Taiwan-OGDL-1.0, CC-BY-4.0 compatible) — matched via zh Wikidata labels + <=250m
    tw = ctx.registers[ctx.registers["source"].eq("tw_motcmpb")].copy()
    matched_tw = []
    for r in tw.itertuples():
        names = [x for x in (r.name, r.name_local) if pd.notna(x) and str(x).strip()]
        hit, _ = ctx.link_record(
            source="tw_motcmpb",
            source_id=str(r.source_id),
            names=names,
            lat=None if pd.isna(r.lat) else float(r.lat),
            lon=None if pd.isna(r.lon) else float(r.lon),
            allowed_countries={"TW", "CN", "XX"},
            station_type="lighthouse",
            max_cjk_dist_m=250.0,
            min_gap_m=80.0,
        )
        if hit:
            matched_tw.append((r, hit))
    matched_tw = _drop_multilingual_collisions(matched_tw)
    for r, hit in matched_tw:
        base_kw = {
            "station_id": hit.station_id,
            "entity_id": hit.entity_id,
            "country": ctx.map_by_id[hit.station_id]["country"],
            "source": "tw_motcmpb",
            "source_kind": "official_hydrographic",
            "source_record_id": str(r.source_id),
            "source_station_type": "lighthouse",
            "identity_tier": hit.identity_tier,
            "identity_basis": hit.identity_basis,
            "identity_evidence": hit.identity_evidence,
            "identity_distance_m": hit.distance_m,
            "identity_next_gap_m": hit.next_gap_m,
            "license": str(r.license),
            "license_url": "https://data.gov.tw/license",
            "rights_tier": "permissive_attribution",
            "attribution": "Maritime and Port Bureau, MOTC (Taiwan), OGDL-1.0",
            "source_url": str(r.url),
            "raw_file": str(r.raw_file),
            "raw_sha256": str(r.raw_sha256),
        }
        if pd.notna(r.tower_height_m) and 0.5 <= float(r.tower_height_m) <= 200.0:
            hm = float(r.tower_height_m)
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="tower_height_m",
                    value=f"{hm:.2f}".rstrip("0").rstrip("."),
                    value_num=hm,
                    value_unit="m",
                    value_precision="exact",
                    raw_value=f"{hm} m",
                    semantic_scope="structure_height_above_ground_m",
                    locator=f"{r.source_id} / 塔高",
                )
            )
        if pd.notna(r.reported_year_tower_built):
            yt = int(r.reported_year_tower_built)
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="tower_built_year",
                    value=str(yt),
                    value_int=yt,
                    value_unit="year",
                    value_precision="year",
                    raw_value=str(yt),
                    semantic_scope="motcmpb_reported_tower_built_year",
                    temporal_guard="construction_or_modification",
                    locator=f"{r.source_id} / reported_year_tower_built",
                )
            )
        if pd.notna(r.reported_year_first_construction):
            yc = int(r.reported_year_first_construction)
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="first_construction_year_reported",
                    value=str(yc),
                    value_int=yc,
                    value_unit="year",
                    value_precision="year",
                    raw_value=str(yc),
                    semantic_scope="motcmpb_reported_first_construction_year",
                    temporal_guard="construction_or_modification",
                    locator=f"{r.source_id} / reported_year_first_construction",
                )
            )
        if pd.notna(r.reported_year_station_established):
            ye = int(r.reported_year_station_established)
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="station_established_year",
                    value=str(ye),
                    value_int=ye,
                    value_unit="year",
                    value_precision="year",
                    raw_value=str(ye),
                    semantic_scope="motcmpb_reported_station_established_year",
                    temporal_guard="establishment_not_first_lit",
                    locator=f"{r.source_id} / reported_year_station_established",
                )
            )
        if pd.notna(r.reported_year_first_lit):
            yf = int(r.reported_year_first_lit)
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="tower_lighting_reported_date",
                    value=str(yf),
                    value_int=yf,
                    value_unit="year",
                    value_precision="year",
                    raw_value=str(yf),
                    semantic_scope="motcmpb_reported_lighting_year_unverified",
                    temporal_guard="reported_lighting_unverified_as_first_lit",
                    locator=f"{r.source_id} / reported_year_first_lit",
                )
            )
        sd = "" if pd.isna(r.structure_desc) else str(r.structure_desc).strip()
        if sd:
            mats = []
            for zh, mv in [
                ("鋼筋混凝土", "reinforced_concrete"),
                ("混凝土", "concrete"),
                ("鋼架", "steel"),
                ("鐵", "iron"),
                ("磚", "brick"),
                ("石", "stone"),
            ]:
                if zh in sd and not any(
                    mv == "concrete" and "reinforced_concrete" in mats for _ in [0]
                ):
                    mats.append(mv)
            if len(mats) == 1:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="material",
                        value=mats[0],
                        raw_value=sd,
                        semantic_scope="motcmpb_structure_material",
                        locator=f"{r.source_id} / 外觀",
                    )
                )
            for zh, sv in [
                ("八角", "polygonal"),
                ("六角", "polygonal"),
                ("圓", "round or cylindrical"),
                ("方錐", "pyramidal"),
                ("方形", "square or rectangular"),
                ("錐", "conical"),
            ]:
                if zh in sd:
                    claims.append(
                        make_claim(
                            **base_kw,
                            attribute="structure_shape",
                            value=sv,
                            raw_value=sd,
                            semantic_scope="motcmpb_structure_shape",
                            locator=f"{r.source_id} / 外觀",
                        )
                    )
                    break

    # 3. jp_jcg_supplements (Japan-PDL-1.0)
    jp = ctx.registers[ctx.registers["source"].eq("jp_jcg_supplements")].copy()
    matched_jp = []
    for r in jp.itertuples():
        if pd.isna(r.tower_height_m):
            continue
        hit, _ = ctx.link_record(
            source="jp_jcg_supplements",
            source_id=str(r.source_id),
            names=[x for x in (r.name, r.name_local) if pd.notna(x) and str(x).strip()],
            lat=None if pd.isna(r.lat) else float(r.lat),
            lon=None if pd.isna(r.lon) else float(r.lon),
            adm_id=None if pd.isna(r.adm_id) else str(r.adm_id),
            station_type=None if pd.isna(r.station_type) else str(r.station_type),
            max_adm_dist_m=250.0,
            max_name_dist_m=150.0,
            min_gap_m=80.0,
        )
        if hit:
            matched_jp.append((r, hit))
    matched_jp = _drop_multilingual_collisions(matched_jp)
    for r, hit in matched_jp:
        hm = float(r.tower_height_m)
        if 0.5 <= hm <= 200.0:
            claims.append(
                make_claim(
                    station_id=hit.station_id,
                    entity_id=hit.entity_id,
                    country=ctx.map_by_id[hit.station_id]["country"],
                    attribute="tower_height_m",
                    value=f"{hm:.2f}".rstrip("0").rstrip("."),
                    value_num=hm,
                    value_unit="m",
                    value_precision="exact",
                    raw_value=f"{hm} m",
                    semantic_scope="structure_height_above_ground_m",
                    source="jp_jcg_supplements",
                    source_kind="official_hydrographic",
                    source_record_id=str(r.source_id),
                    source_station_type=str(r.station_type or ""),
                    identity_tier=hit.identity_tier,
                    identity_basis=hit.identity_basis,
                    identity_evidence=hit.identity_evidence,
                    identity_distance_m=hit.distance_m,
                    identity_next_gap_m=hit.next_gap_m,
                    license="Japan-PDL-1.0 (公共データ利用規約 第1.0版)",
                    license_url="https://www.kaiho.mlit.go.jp/questions/post-1.html",
                    rights_tier="permissive_attribution",
                    attribution="Japan Coast Guard (海上保安庁), PDL-1.0",
                    source_url=str(r.url),
                    raw_file=str(r.raw_file),
                    raw_sha256=str(r.raw_sha256),
                    locator=f"{r.source_id} / tower_height_m",
                )
            )

    # 4. jp_jcg_meiji (64 Meiji-era historic lighthouses, Japan-PDL-1.0) — exact unique CJK label in JP
    jpm = ctx.registers[ctx.registers["source"].eq("jp_jcg_meiji")].copy()
    jp_cjk_map: dict[str, list[str]] = defaultdict(list)
    for r in ctx.map_stations[ctx.map_stations["country"].eq("JP")].itertuples():
        for c in ctx.station_cjk[r.station_id]:
            jp_cjk_map[c].append(r.station_id)
    jpm_cjk_cnt = Counter(
        clean_cjk(r.name_local if pd.notna(r.name_local) else r.name)
        for r in jpm.itertuples()
    )
    for r in jpm.itertuples():
        nm = str(r.name_local if pd.notna(r.name_local) else r.name).strip()
        ck = clean_cjk(nm)
        if len(ck) < 2 or jpm_cjk_cnt[ck] != 1:
            continue
        cands = sorted(set(jp_cjk_map.get(ck, [])))
        if len(cands) != 1:
            continue
        sid = cands[0]
        sr = ctx.map_by_id[sid]
        claims.append(
            make_claim(
                station_id=sid,
                entity_id=sr["entity_id"],
                country="JP",
                attribute="heritage_protection_status",
                value="Meiji-era Historic Lighthouse (JCG, 1868–1912)",
                raw_value=nm,
                semantic_scope="jcg_meiji_era_lighthouse_list",
                source="jp_jcg_meiji",
                source_kind="official_heritage",
                source_record_id=str(r.source_id),
                source_station_type="historic_lighthouse",
                identity_tier="corroborated_region_name",
                identity_basis="jp_unique_exact_ja_label",
                identity_evidence=f"ja={ck}",
                license="Japan-PDL-1.0 (公共データ利用規約 第1.0版)",
                license_url="https://www.kaiho.mlit.go.jp/questions/post-1.html",
                rights_tier="permissive_attribution",
                attribution="Japan Coast Guard (海上保安庁), Meiji Lighthouses list, PDL-1.0",
                source_url=str(r.url),
                raw_file=str(r.raw_file),
                raw_sha256=str(r.raw_sha256),
                locator=f"{r.source_id} / {nm}",
                notes="Indicates Meiji-era designation (1868–1912) without assigning an exact calendar year.",
            )
        )

    # 5. cl_cmn (CC0-1.0)
    cl = ctx.registers[ctx.registers["source"].eq("cl_cmn")].copy()
    for r in cl.itertuples():
        hit, _ = ctx.link_record(
            source="cl_cmn",
            source_id=str(r.source_id),
            names=[str(r.name)] if pd.notna(r.name) else [],
            lat=None if pd.isna(r.lat) else float(r.lat),
            lon=None if pd.isna(r.lon) else float(r.lon),
            allowed_countries={"CL"},
            station_type="historic_lighthouse",
            max_name_dist_m=150.0,
            min_gap_m=80.0,
        )
        if not hit:
            continue
        base_kw = {
            "station_id": hit.station_id,
            "entity_id": hit.entity_id,
            "country": "CL",
            "source": "cl_cmn",
            "source_kind": "official_heritage",
            "source_record_id": str(r.source_id),
            "source_station_type": "historic_lighthouse",
            "identity_tier": hit.identity_tier,
            "identity_basis": hit.identity_basis,
            "identity_evidence": hit.identity_evidence,
            "identity_distance_m": hit.distance_m,
            "identity_next_gap_m": hit.next_gap_m,
            "license": "CC0-1.0 (Consejo de Monumentos Nacionales de Chile)",
            "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
            "rights_tier": "cc0",
            "attribution": "Consejo de Monumentos Nacionales de Chile, CC0 1.0",
            "source_url": str(r.url),
            "raw_file": str(r.raw_file),
            "raw_sha256": str(r.raw_sha256),
        }
        claims.append(
            make_claim(
                **base_kw,
                attribute="heritage_register_id",
                value=f"CL_CMN:{r.national_id}",
                raw_value=str(r.national_id),
                raw_term_id=str(r.national_id),
                semantic_scope="cl_cmn_monument_id",
                locator=f"{r.source_id}",
            )
        )
        claims.append(
            make_claim(
                **base_kw,
                attribute="heritage_protection_status",
                value="Monumento Histórico (Chile)",
                raw_value=str(r.structure_desc or r.national_id),
                semantic_scope="cl_cmn_designation_type",
                locator=f"{r.source_id}",
            )
        )
        md = re.search(r"(\d{2}\.\d{2}\.\d{4})", str(r.structure_desc or ""))
        if md:
            vdate, yr, prec = _parse_iso_date(md.group(1))
            if yr:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="heritage_designation_date",
                        value=vdate or str(yr),
                        value_int=yr,
                        value_date=vdate,
                        value_unit="iso_date" if vdate else "year",
                        value_precision=prec,
                        raw_value=md.group(1),
                        semantic_scope="cl_cmn_decree_date_not_construction",
                        temporal_guard="designation_date_not_first_lit",
                        locator=f"{r.source_id} / Decreto",
                    )
                )
    ctx.validation_stats["tw_motcmpb_linked_stations"] = len(matched_tw)
    ctx.validation_stats["kr_khoa_linked_stations"] = len(matched)
    return claims


def extract_jcg_history(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """Curated JCG historical lighting dates not promoted to first_lit (Japan-PDL-1.0)."""
    jp = RELEASE / "separate/history/jcg.parquet"
    df = pd.read_parquet(jp)
    ctx.track(jp)
    lock = Path("research/validation/jcg_sources.csv")
    ctx.track(lock)
    refs = pd.read_csv(lock).set_index("sha256").filename
    claims: list[dict[str, Any]] = []
    for i, r in enumerate(df.itertuples()):
        if r.decision == "first_service" or pd.isna(r.candidate_station_id):
            continue
        sid = str(r.candidate_station_id)
        if sid not in ctx.map_ids:
            continue
        sr = ctx.map_by_id[sid]
        base_kw = {
            "station_id": sid,
            "entity_id": sr["entity_id"],
            "country": sr["country"],
            "source": "jcg_history",
            "source_kind": "official_archive_curated",
            "source_record_id": f"JCG_{r.number}",
            "source_station_type": "historic_lighthouse",
            "identity_tier": "release_link",
            "identity_basis": "release_jcg_parquet",
            "identity_evidence": f"jcg_number={r.number};decision={r.decision}",
            "license": str(r.license),
            "license_url": None if pd.isna(r.license_url) else str(r.license_url),
            "rights_tier": "permissive_attribution",
            "attribution": "Japan Coast Guard (海上保安庁), PDL-1.0; transcribed and linked by PharosAtlas",
            "source_url": str(r.source_url),
            "raw_file": str(RAW / "meiji" / refs[r.raw_sha256])
            if pd.notna(r.raw_sha256)
            else str(jp),
            "raw_sha256": str(r.raw_sha256)
            if pd.notna(r.raw_sha256)
            else ctx.track(jp),
            "locator": f"jcg[{i}] / PDF p.{r.source_pdf_page} / #{r.number} / {r.decision}"
            if pd.notna(r.source_pdf_page)
            else f"jcg[{i}] / {refs[r.raw_sha256]} / #{r.number} / {r.decision}",
        }
        if ctx.track(Path(base_kw["raw_file"])) != base_kw["raw_sha256"]:
            raise ValueError("Inconsistent JCG source")
        if r.decision == "lighting_only" and pd.notna(r.lighting_date):
            vdate, yr, prec = _parse_iso_date(r.lighting_date)
            if yr:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="tower_lighting_reported_date",
                        value=vdate or str(yr),
                        value_int=yr,
                        value_date=vdate,
                        value_unit="iso_date" if vdate else "year",
                        value_precision=prec,
                        raw_value=f"{r.lighting_label} ({r.lighting_date})",
                        semantic_scope="jcg_printed_lighting_date_not_verified_first_service",
                        temporal_guard="reported_lighting_unverified_as_first_lit",
                        notes="Printed JCG guide lighting date; retained separate from first_lit (decision=lighting_only).",
                    )
                )
        elif r.decision in (
            "earlier_traditional_light",
            "earlier_wooden_tower",
        ) and pd.notna(r.lighting_date):
            vdate, yr, prec = _parse_iso_date(r.lighting_date)
            if yr:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="replacement_tower_lit_year",
                        value=vdate or str(yr),
                        value_int=yr,
                        value_date=vdate,
                        value_unit="iso_date" if vdate else "year",
                        value_precision=prec,
                        raw_value=f"{r.lighting_label} ({r.lighting_date})",
                        semantic_scope=f"jcg_{r.decision}_not_first_service",
                        temporal_guard="replacement_tower_lighting_not_first_lit",
                        notes=f"Preceded by {r.decision}; NOT station first lighting.",
                    )
                )
        elif r.decision == "calendar_review" and pd.notna(r.lighting_label):
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="tower_lighting_reported_date",
                    value=str(r.lighting_label),
                    raw_value=str(r.lighting_label),
                    value_precision="lunisolar_era_label",
                    semantic_scope="jcg_pre_1873_japanese_era_date_unconverted",
                    temporal_guard="reported_lighting_unverified_as_first_lit",
                    status="candidate",
                    quarantine_reason="pre_1873_calendar_review",
                    baseline_relation="uncompared_candidate",
                    notes="Pre-1873 Gregorian calendar reform date; unconverted era label.",
                )
            )
    return claims


def extract_flan_census(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """F-LAN France (Litvine & Dunn 2021, CC-BY-4.0) — census snapshots (excluding 1825 plan column)."""
    fp = PROC / "national/flan_panel.parquet"
    df = pd.read_parquet(fp)
    raw_csv = RAW / "national/flan/F-LAN_DATASET.csv"
    raw_sha = ctx.verify_meta(raw_csv)["sha256"] if raw_csv.exists() else ctx.track(fp)
    # Exclude duplicate/missing ID_FLAN per research/designs.md
    id_counts = df["ID_FLAN"].dropna().astype(str).value_counts()
    uniq_ids = set(id_counts[id_counts == 1].index)
    panel = {
        str(r.ID_FLAN): r
        for r in df.itertuples()
        if pd.notna(r.ID_FLAN) and str(r.ID_FLAN) in uniq_ids
    }

    sub = ctx.registers[ctx.registers["source"].eq("flan_fr")].copy()
    matched = []
    for r in sub.itertuples():
        fid = str(r.source_id).removeprefix("FLAN_")
        if fid not in panel:
            continue
        hit, _ = ctx.link_record(
            source="flan_fr",
            source_id=str(r.source_id),
            names=[str(r.name)] if pd.notna(r.name) else [],
            lat=None if pd.isna(r.lat) else float(r.lat),
            lon=None if pd.isna(r.lon) else float(r.lon),
            allowed_countries={"FR"},
            station_type="lighthouse",
            max_name_dist_m=150.0,
            min_gap_m=80.0,
        )
        if hit:
            matched.append(((fid, r, panel[fid]), hit))
    matched = _drop_multilingual_collisions(matched)

    lic = "CC-BY-4.0 (F-LAN, Litvine & Dunn 2021; DOI 10.5281/zenodo.4597013)"
    lic_url = "https://creativecommons.org/licenses/by/4.0/"
    attr_txt = (
        "Litvine, A. D., & Dunn, O. B. (2021), F-LAN dataset, Zenodo 4597013, CC BY 4.0"
    )
    census_years = [
        1775,
        1800,
        1837,
        1846,
        1863,
        1872,
        1929,
    ]  # 1825 intentionally excluded (contains plans)
    claims: list[dict[str, Any]] = []
    for (fid, r, pr), hit in matched:
        seen_yrs = []
        lent_yrs = []
        latest_type = None
        for y in census_years:
            tv = getattr(pr, f"TYPE_{y}", None)
            fv = getattr(pr, f"FUEL_{y}", None) if y not in (1837, 1846) else None
            hv = (
                getattr(pr, f"HEIGHT_FROM_HIGH_SEA_LEVEL_M_{y}", None)
                if y >= 1837
                else None
            )
            vv = (
                getattr(pr, f"VISIBILITY_{y}_KM", None)
                if y <= 1872
                else getattr(pr, "VISIBILITY_1929_50PC_M", None)
            )
            present = any(
                x is not None and not pd.isna(x) and str(x).strip() != ""
                for x in (tv, fv, hv, vv)
            )
            if present:
                seen_yrs.append(y)
            if tv is not None and not pd.isna(tv) and str(tv).strip():
                latest_type = f"{y}:{str(tv).strip()}"
                if y >= 1837 and "lenticular" in str(tv).casefold():
                    lent_yrs.append(y)
        base_kw = {
            "station_id": hit.station_id,
            "entity_id": hit.entity_id,
            "country": "FR",
            "source": "flan_fr",
            "source_kind": "academic_dataset",
            "source_record_id": str(r.source_id),
            "source_station_type": "historical_census_light",
            "identity_tier": hit.identity_tier,
            "identity_basis": hit.identity_basis,
            "identity_evidence": hit.identity_evidence,
            "identity_distance_m": hit.distance_m,
            "identity_next_gap_m": hit.next_gap_m,
            "license": lic,
            "license_url": lic_url,
            "rights_tier": "permissive_attribution",
            "attribution": attr_txt,
            "source_url": "https://zenodo.org/records/4597013",
            "raw_file": str(raw_csv),
            "raw_sha256": raw_sha,
        }
        if seen_yrs:
            y0 = min(seen_yrs)
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="census_first_seen_year",
                    value=str(y0),
                    value_int=y0,
                    value_unit="year",
                    value_precision="census_wave",
                    raw_value=f"ID_FLAN={fid}; waves={','.join(map(str, seen_yrs))}",
                    semantic_scope="flan_earliest_census_wave_excl_1825_not_first_lit",
                    temporal_guard="census_observation_not_first_lit",
                    locator=f"ID_FLAN={fid}",
                    notes="Cross-sectional census wave (1825 excluded because it includes plans). NOT a first_lit date.",
                )
            )
        if lent_yrs:
            yl = min(lent_yrs)
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="census_first_lenticular_year",
                    value=str(yl),
                    value_int=yl,
                    value_unit="year",
                    value_precision="census_wave",
                    raw_value=f"ID_FLAN={fid}; lenticular_waves={','.join(map(str, lent_yrs))}",
                    semantic_scope="flan_earliest_lenticular_wave_excl_1825",
                    temporal_guard="census_observation_not_first_lit",
                    locator=f"ID_FLAN={fid} / TYPE_{yl}",
                    notes="Earliest census wave recording lenticular optic (1825 excluded); NOT exact installation year.",
                )
            )
        if latest_type:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="census_optic_type",
                    value=latest_type,
                    raw_value=f"ID_FLAN={fid}; {latest_type}",
                    semantic_scope="flan_latest_recorded_census_optic_type",
                    locator=f"ID_FLAN={fid}",
                )
            )
    ctx.validation_stats["flan_fr_linked_stations"] = len(matched)
    return claims


def extract_aus_heritage_and_curated(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """Curated non-first_lit auslights events (CC-BY-4.0), QLD QHR XML (CC-BY-4.0), VIC VHD (CC-BY)."""
    claims: list[dict[str, Any]] = []

    # 1. auslights curated verified_unique non-first_lit rows
    au_p = PROC / "auslights/events.parquet"
    if au_p.exists():
        au = pd.read_parquet(au_p)
        reason_map = {
            "built_date_only_no_explicit_first_lit": (
                "tower_built_year",
                "construction_or_modification",
                "auslights_built_date_only",
            ),
            "completed_date_only_no_explicit_first_lit": (
                "tower_built_year",
                "construction_or_modification",
                "auslights_completed_date_only",
            ),
            "constructed_date_only_no_explicit_first_lit": (
                "tower_built_year",
                "construction_or_modification",
                "auslights_constructed_date_only",
            ),
            "built_date_only_and_replaced_1854_lightship": (
                "tower_built_year",
                "construction_or_modification",
                "auslights_built_date_replaced_lightship",
            ),
            "erected_only_and_prior_1854_timber_light": (
                "tower_built_year",
                "construction_or_modification",
                "auslights_erected_date_prior_timber",
            ),
            "built_date_only_and_relocated_1871": (
                "tower_built_year",
                "construction_or_modification",
                "auslights_built_date_relocated",
            ),
            "original_fresnel_installation_not_conversion": (
                "optic_original_year",
                "optic_event_not_first_lit",
                "auslights_original_fresnel_installation",
            ),
            "fresnel_to_fresnel_replacement": (
                "optic_replacement_year",
                "optic_event_not_first_lit",
                "auslights_fresnel_to_fresnel_replacement",
            ),
            "replacement_tower_second_light_not_station_first_lit": (
                "replacement_tower_lit_year",
                "replacement_tower_lighting_not_first_lit",
                "auslights_replacement_tower_lit",
            ),
            "opened_date_only_no_explicit_first_lit": (
                "opening_year_reported",
                "opening_or_commission_not_first_lit",
                "auslights_opened_date_only",
            ),
        }
        for i, r in enumerate(au.itertuples()):
            if bool(r.accepted) or not bool(r.open_redistribution_ok):
                continue
            if str(r.identity_status) != "verified_unique":
                continue
            spec = reason_map.get(str(r.reason))
            if not spec or pd.isna(r.event_year) or pd.isna(r.station_id):
                continue
            sid = str(r.station_id)
            if sid not in ctx.map_ids:
                continue
            sr = ctx.map_by_id[sid]
            attr, tguard, scope = spec
            yr = int(r.event_year)
            claims.append(
                make_claim(
                    station_id=sid,
                    entity_id=str(r.entity_id),
                    country=sr["country"],
                    attribute=attr,
                    value=str(yr),
                    value_int=yr,
                    value_unit="year",
                    value_precision="year",
                    raw_value=f"{r.event_type}={yr} ({r.reason})",
                    semantic_scope=scope,
                    temporal_guard=tguard,
                    source="auslights_curated",
                    source_kind="official_archive_curated",
                    source_record_id=f"AUS:{r.source}:{r.source_id}:{attr}:{yr}",
                    source_station_type="historic_lighthouse",
                    identity_tier="release_link",
                    identity_basis="auslights_verified_unique",
                    identity_evidence=f"source={r.source};source_id={r.source_id}",
                    license=str(r.license),
                    license_url="https://creativecommons.org/licenses/by/4.0/",
                    rights_tier="permissive_attribution",
                    attribution=str(r.license),
                    source_url=str(r.source_url),
                    raw_file=str(r.raw_file)
                    if hasattr(r, "raw_file") and pd.notna(r.raw_file)
                    else str(au_p),
                    raw_sha256=str(r.raw_sha256)
                    if pd.notna(r.raw_sha256)
                    else ctx.track(au_p),
                    locator=f"auslights/events[{i}] ({r.source_id})",
                    notes="Audited in pipeline/auslights; reclassified to its true non-first_lit/non-upgrade semantics.",
                )
            )

    # 2. QLD QHR XML (CC-BY-4.0) — unique clean name within QLD bbox
    qp = RAW / "auslights/qld_qhr/heritage-register-2025.xml"
    if qp.exists():
        qsha = ctx.track(qp)
        ns = {"q": "https://data.qld.gov.au/dataset/the-queensland-heritage-register"}
        root = ET.parse(qp).getroot()
        qld_st = ctx.map_stations[
            ctx.map_stations["country"].eq("AU")
            & ctx.map_stations["lat"].between(-29.2, -9.0)
            & ctx.map_stations["lon"].between(138.0, 154.0)
        ]
        q_idx: dict[str, list[str]] = defaultdict(list)
        for r in qld_st.itertuples():
            for cn in ctx.station_names_clean[r.station_id]:
                if len(cn) >= 5:
                    q_idx[cn].append(r.station_id)
        for i, el in enumerate(root):
            nm = (el.findtext("q:name", "", ns) or "").strip()
            if (
                "lighthouse" not in nm.casefold()
                and "lightstation" not in nm.casefold()
            ):
                continue
            if (
                "lighthouses" in nm.casefold()
            ):  # Skip multi-tower site group (e.g. Woody Island)
                continue
            cn = clean_name(re.sub(r"\([^)]*\)", "", nm))
            cands = sorted(set(q_idx.get(cn, [])))
            if len(cands) != 1:
                continue
            sid = cands[0]
            sr = ctx.map_by_id[sid]
            if directional_conflict(nm, sr["name"]):
                continue
            pref = (el.findtext("q:place_ref", "", ns) or "").strip()
            edate = (el.findtext("q:register_entry_date", "", ns) or "").strip()
            if not pref:
                continue
            base_kw = {
                "station_id": sid,
                "entity_id": sr["entity_id"],
                "country": "AU",
                "source": "qld_qhr",
                "source_kind": "official_heritage",
                "source_record_id": f"QHR_{pref}",
                "source_station_type": "historic_lighthouse",
                "identity_tier": "corroborated_region_name",
                "identity_basis": "qld_bbox+unique_exact_name",
                "identity_evidence": f"qhr={pref};key={cn}",
                "license": "CC-BY-4.0 (Queensland Heritage Register / data.qld.gov.au)",
                "license_url": "https://creativecommons.org/licenses/by/4.0/",
                "rights_tier": "permissive_attribution",
                "attribution": "© State of Queensland (Department of Environment, Tourism, Science and Innovation), Queensland Heritage Register, CC BY 4.0",
                "source_url": f"https://apps.des.qld.gov.au/heritage-register/detail/?id={pref}",
                "raw_file": str(qp),
                "raw_sha256": qsha,
            }
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="heritage_register_id",
                    value=f"QHR:{pref}",
                    raw_value=pref,
                    raw_term_id=pref,
                    semantic_scope="qld_qhr_place_ref",
                    locator=f"place[{i}].place_ref",
                )
            )
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="heritage_protection_status",
                    value="Queensland Heritage Register",
                    raw_value=nm,
                    semantic_scope="qld_qhr_listed_place",
                    locator=f"place[{i}].name",
                )
            )
            vdate, yr, prec = _parse_iso_date(edate)
            if yr:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="heritage_designation_date",
                        value=vdate or str(yr),
                        value_int=yr,
                        value_date=vdate,
                        value_unit="iso_date" if vdate else "year",
                        value_precision=prec,
                        raw_value=edate,
                        semantic_scope="qld_qhr_register_entry_date_not_construction",
                        temporal_guard="designation_date_not_first_lit",
                        locator=f"place[{i}].register_entry_date",
                    )
                )

    # 3. VIC VHD JSON (CC-BY) — coord + exact name
    vp_dir = RAW / "auslights/vic_vhd/places"
    if vp_dir.exists():
        for p in sorted(vp_dir.glob("*.json")):
            if p.name.endswith(".meta.json"):
                continue
            d = json.loads(p.read_bytes())
            nm = str(d.get("name") or "").strip()
            vhr = str(d.get("vhr_number") or "").strip()
            if not vhr or (
                "lighthouse" not in nm.casefold()
                and "lightstation" not in nm.casefold()
            ):
                continue
            lat = pd.to_numeric(d.get("latitude"), errors="coerce")
            lon = pd.to_numeric(d.get("longitude"), errors="coerce")
            hit, _ = ctx.link_record(
                source="vic_vhd",
                source_id=f"VHR_{vhr}",
                names=[nm],
                lat=None if pd.isna(lat) else float(lat),
                lon=None if pd.isna(lon) else float(lon),
                allowed_countries={"AU"},
                station_type="historic_lighthouse",
                max_name_dist_m=200.0,
                min_gap_m=80.0,
            )
            if not hit:
                continue
            sha_v = ctx.track(p)
            base_kw = {
                "station_id": hit.station_id,
                "entity_id": hit.entity_id,
                "country": "AU",
                "source": "vic_vhd",
                "source_kind": "official_heritage",
                "source_record_id": f"VHR_{vhr}",
                "source_station_type": "historic_lighthouse",
                "identity_tier": hit.identity_tier,
                "identity_basis": hit.identity_basis,
                "identity_evidence": hit.identity_evidence,
                "identity_distance_m": hit.distance_m,
                "identity_next_gap_m": hit.next_gap_m,
                "license": "CC-BY-4.0 (Victorian Heritage Database / Heritage Council of Victoria)",
                "license_url": "https://creativecommons.org/licenses/by/4.0/",
                "rights_tier": "permissive_attribution",
                "attribution": "Heritage Council of Victoria, Victorian Heritage Database, CC BY",
                "source_url": f"https://vhd.heritagecouncil.vic.gov.au/places/{d.get('id')}",
                "raw_file": str(p),
                "raw_sha256": sha_v,
            }
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="heritage_register_id",
                    value=f"VHR:{vhr}",
                    raw_value=vhr,
                    raw_term_id=vhr,
                    semantic_scope="vic_vhr_number",
                    locator="vhr_number",
                )
            )
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="heritage_protection_status",
                    value=f"Victorian Heritage Register ({d.get('status', 'Registered')})",
                    raw_value=f"{vhr} / {d.get('status')}",
                    semantic_scope="vic_vhr_status",
                    locator="status",
                )
            )
            vdate, yr, prec = _parse_iso_date(d.get("registered_on"))
            if yr:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="heritage_designation_date",
                        value=vdate or str(yr),
                        value_int=yr,
                        value_date=vdate,
                        value_unit="iso_date" if vdate else "year",
                        value_precision=prec,
                        raw_value=str(d.get("registered_on")),
                        semantic_scope="vic_vhr_registration_date_not_construction",
                        temporal_guard="designation_date_not_first_lit",
                        locator="registered_on",
                    )
                )
    return claims


def extract_open_holdout_official(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """Permissive official catalogs cached in data/raw/holdout_aids/ (NZ MNZ, EE NMA, LV LJA).

    Note: these catalogs are also used as a blind holdout for the role classifier; we only read
    their architectural/historical fields for already-existing map stations, never for classification.
    """
    claims: list[dict[str, Any]] = []
    hnote = "Source cached under holdout_aids role benchmark; read strictly for architecture/history, never for classification."

    # 1. NZ Maritime New Zealand (CC-BY-3.0-NZ)
    nzp = RAW / "holdout_aids/nz_mnz/lighthouses.geojson"
    if nzp.exists():
        meta = ctx.verify_meta(nzp)
        digest = meta["sha256"]
        feats = json.loads(nzp.read_bytes())["features"]
        matched = []
        for i, feat in enumerate(feats):
            pr = feat["properties"]
            gc = feat["geometry"]["coordinates"]
            nm = str(pr.get("Location") or "").strip()
            hit, _ = ctx.link_record(
                source="nz_mnz",
                source_id=f"NZ_MNZ_{pr.get('OBJECTID_1')}",
                names=[nm, re.sub(r"\([^)]*\)", "", nm).strip()],
                lat=float(gc[1]),
                lon=float(gc[0]),
                allowed_countries={"NZ"},
                station_type="lighthouse",
                max_name_dist_m=200.0,
                min_gap_m=80.0,
            )
            if hit:
                matched.append(((i, pr), hit))
        matched = _drop_multilingual_collisions(matched)
        lic = "CC-BY-3.0-NZ (Maritime New Zealand)"
        lic_url = "https://creativecommons.org/licenses/by/3.0/nz/"
        attr_txt = "Maritime New Zealand, Lighthouses dataset, CC BY 3.0 NZ"
        for (i, pr), hit in matched:
            base_kw = {
                "station_id": hit.station_id,
                "entity_id": hit.entity_id,
                "country": "NZ",
                "source": "nz_mnz",
                "source_kind": "official_hydrographic",
                "source_record_id": f"NZ_MNZ_{pr.get('OBJECTID_1')}",
                "source_station_type": "Lighthouse",
                "identity_tier": hit.identity_tier,
                "identity_basis": hit.identity_basis,
                "identity_evidence": hit.identity_evidence,
                "identity_distance_m": hit.distance_m,
                "identity_next_gap_m": hit.next_gap_m,
                "license": lic,
                "license_url": lic_url,
                "rights_tier": "permissive_attribution",
                "attribution": attr_txt,
                "source_url": meta.get("url", "https://www.maritimenz.govt.nz/"),
                "raw_file": str(nzp),
                "raw_sha256": digest,
            }
            th = pd.to_numeric(pr.get("Tower_Height"), errors="coerce")
            if pd.notna(th) and 0.5 <= float(th) <= 200.0:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="tower_height_m",
                        value=f"{float(th):.2f}".rstrip("0").rstrip("."),
                        value_num=float(th),
                        value_unit="m",
                        value_precision="exact",
                        raw_value=f"Tower_Height={pr.get('Tower_Height')}",
                        semantic_scope="structure_height_above_ground_m",
                        locator=f"features[{i}].properties.Tower_Height",
                        notes=hnote,
                    )
                )
            tt = str(pr.get("Tower_Type") or "").strip()
            if tt in NZ_TOWER_TYPE_MATERIAL:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="material",
                        value=NZ_TOWER_TYPE_MATERIAL[tt],
                        raw_value=f"Tower_Type={tt}",
                        semantic_scope="nz_mnz_tower_type_material",
                        locator=f"features[{i}].properties.Tower_Type",
                        notes=hnote,
                    )
                )
            hpt = str(pr.get("HPT_Listed") or "").strip()
            if hpt and hpt.casefold() not in ("no", "none", "n/a"):
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="heritage_protection_status",
                        value=f"NZ {hpt}",
                        raw_value=f"HPT_Listed={hpt}",
                        semantic_scope="nz_mnz_heritage_listing",
                        locator=f"features[{i}].properties.HPT_Listed",
                        notes=hnote,
                    )
                )
            for col, attr, scope in [
                ("Automated", "service_automated_year", "nz_mnz_automated_year"),
                ("Demanned", "service_demanned_year", "nz_mnz_demanned_year"),
            ]:
                yv = pd.to_numeric(pr.get(col), errors="coerce")
                if pd.notna(yv) and 1850 <= int(yv) <= 2026:
                    claims.append(
                        make_claim(
                            **base_kw,
                            attribute=attr,
                            value=str(int(yv)),
                            value_int=int(yv),
                            value_unit="year",
                            value_precision="year",
                            raw_value=f"{col}={pr.get(col)}",
                            semantic_scope=scope,
                            temporal_guard="lifecycle_operation_event",
                            locator=f"features[{i}].properties.{col}",
                            notes=hnote,
                        )
                    )
            dl = pd.to_numeric(pr.get("DateLightFirstLit"), errors="coerce")
            if pd.notna(dl) and 1800 <= int(dl) <= 2026:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="tower_lighting_reported_date",
                        value=str(int(dl)),
                        value_int=int(dl),
                        value_unit="year",
                        value_precision="year",
                        raw_value=f"DateLightFirstLit={pr.get('DateLightFirstLit')}",
                        semantic_scope="nz_mnz_reported_date_light_first_lit_unverified",
                        temporal_guard="reported_lighting_unverified_as_first_lit",
                        locator=f"features[{i}].properties.DateLightFirstLit",
                        notes=hnote,
                    )
                )
            lc = str(pr.get("LightConfiguration") or "").strip()
            if lc:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="optic_type_official",
                        value=lc,
                        raw_value=lc,
                        semantic_scope="nz_mnz_current_light_configuration",
                        locator=f"features[{i}].properties.LightConfiguration",
                        notes=hnote,
                    )
                )
            pa = str(pr.get("PublicAccess_Y_N") or "").strip()
            if pa.casefold() in ("yes", "no"):
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="public_access",
                        value=pa.casefold(),
                        raw_value=f"PublicAccess_Y_N={pa}",
                        semantic_scope="nz_mnz_public_access",
                        locator=f"features[{i}].properties.PublicAccess_Y_N",
                        notes=hnote,
                    )
                )
        ctx.validation_stats["nz_mnz_linked_stations"] = len(matched)

    # 2. EE NMA (Estonian Transport Administration, CC-BY-4.0) — Type 10 Tuletorn & 11 Tulepaak
    eep = RAW / "holdout_aids/ee_nma/nma_atons.xml"
    if eep.exists():
        meta = ctx.verify_meta(eep)
        digest = meta["sha256"]
        root = ET.parse(eep).getroot()
        matched_ee = []
        seen_est = set()
        for idx, el in enumerate(root.iter()):
            if not any(c.tag.endswith("EstNo") for c in el):
                continue
            t = {c.tag.split("}")[-1]: (c.text.strip() if c.text else None) for c in el}
            if t.get("Type") not in ("10", "11"):
                continue
            estno = t.get("EstNo")
            if not estno or estno in seen_est:
                continue
            seen_est.add(estno)
            try:
                lat = float(t["Latitude"]) / 60_000_000.0
                lon = float(t["Longitude"]) / 60_000_000.0
            except (TypeError, ValueError, KeyError):
                continue
            nm = t.get("Name") or ""
            hit, _ = ctx.link_record(
                source="ee_nma",
                source_id=f"EE_NMA_{estno}",
                names=[nm],
                lat=lat,
                lon=lon,
                allowed_countries={"EE"},
                station_type="lighthouse" if t["Type"] == "10" else "leading_light",
                max_name_dist_m=150.0,
                min_gap_m=80.0,
            )
            if hit:
                matched_ee.append(((idx, t, estno), hit))
        matched_ee = _drop_multilingual_collisions(matched_ee)
        lic = "CC-BY-4.0 (Transpordiamet / Estonian Transport Administration; historical geoportaal note CC BY-SA 3.0 documented in holdout_aids)"
        lic_url = "https://creativecommons.org/licenses/by/4.0/"
        attr_txt = "Transpordiamet (Estonian Transport Administration), Navigatsioonimärkide andmekogu, CC BY 4.0"
        for (idx, t, estno), hit in matched_ee:
            base_kw = {
                "station_id": hit.station_id,
                "entity_id": hit.entity_id,
                "country": "EE",
                "source": "ee_nma",
                "source_kind": "official_hydrographic",
                "source_record_id": f"EE_NMA_{estno}",
                "source_station_type": t.get("TypeName"),
                "identity_tier": hit.identity_tier,
                "identity_basis": hit.identity_basis,
                "identity_evidence": hit.identity_evidence,
                "identity_distance_m": hit.distance_m,
                "identity_next_gap_m": hit.next_gap_m,
                "license": lic,
                "license_url": lic_url,
                "rights_tier": "permissive_attribution",
                "attribution": attr_txt,
                "source_url": "https://avaandmed.eesti.ee/datasets/navigatsioonimargid",
                "raw_file": str(eep),
                "raw_sha256": digest,
            }
            rh = pd.to_numeric(t.get("Rel_height"), errors="coerce")
            if pd.notna(rh) and 0.5 <= float(rh) <= 200.0:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="tower_height_m",
                        value=f"{float(rh):.2f}".rstrip("0").rstrip("."),
                        value_num=float(rh),
                        value_unit="m",
                        value_precision="exact",
                        raw_value=f"Rel_height={t.get('Rel_height')}",
                        semantic_scope="ee_nma_rel_height_above_ground_m",
                        locator=f"EstNo={estno} / Rel_height",
                        notes=hnote,
                    )
                )
            desc = t.get("Description") or ""
            dl = desc.casefold()
            # Unambiguous single Estonian tower material noun (skip if mixed like 'kivialusel' with metal)
            if t.get("Type") == "10" and desc:
                emats = []
                for pat, mv in [
                    (r"\braudbetoon(?:torn|ist)?\b", "reinforced_concrete"),
                    (r"\bbetoon(?:torn|ist)?\b", "concrete"),
                    (r"\bmalm(?:torn|ist)?\b", "cast_iron"),
                    (r"\bmetall(?:torn|ist)?\b", "metal"),
                    (r"\bteras(?:torn|ist)?\b", "steel"),
                    (r"\btellis(?:torn|test)?\b", "brick"),
                    (r"\bkivi(?:torn|st)?\b", "stone"),
                    (r"\bpuit(?:torn|ist)?\b", "wood"),
                ]:
                    if re.search(pat, dl):
                        if mv == "concrete" and "reinforced_concrete" in emats:
                            continue
                        emats.append(mv)
                if len(emats) == 1:
                    claims.append(
                        make_claim(
                            **base_kw,
                            attribute="material",
                            value=emats[0],
                            raw_value=desc,
                            semantic_scope="ee_nma_description_tower_material",
                            locator=f"EstNo={estno} / Description",
                            notes=hnote,
                        )
                    )
                for pat, sv in [
                    (r"silindrikujulin", "round or cylindrical"),
                    (r"koonilin", "conical"),
                    (r"kaheksatahul", "polygonal"),
                    (r"kuuetahul", "polygonal"),
                    (r"neljatahul", "square or rectangular"),
                    (r"püramiidaal|püramiid", "pyramidal"),
                    (r"sõrestik", "skeletal"),
                ]:
                    if re.search(pat, dl):
                        claims.append(
                            make_claim(
                                **base_kw,
                                attribute="structure_shape",
                                value=sv,
                                raw_value=desc,
                                semantic_scope="ee_nma_description_tower_shape",
                                locator=f"EstNo={estno} / Description",
                                notes=hnote,
                            )
                        )
                        break
            holder = t.get("HolderName")
            if holder:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="owner_or_operator",
                        value=holder,
                        raw_value=holder,
                        semantic_scope="ee_nma_holder_name",
                        locator=f"EstNo={estno} / HolderName",
                        notes=hnote,
                    )
                )
        ctx.validation_stats["ee_nma_linked_stations"] = len(matched_ee)

    # 3. LV LJA (Latvian Maritime Administration, CC-BY-4.0) — S-57 LNDMRK tower light supports
    lv_shps = list((RAW / "holdout_aids/lv_lja/extracted").rglob("*LNDMRK*.shp"))
    if lv_shps:
        lvs = lv_shps[0]
        digest = ctx.track(lvs)
        g = gpd.read_file(lvs)
        if g.crs and g.crs.to_epsg() != 4326:
            g = g.to_crs(4326)
        g["lon_g"] = g.geometry.x
        g["lat_g"] = g.geometry.y
        matched_lv = []
        for i, r in enumerate(g.itertuples()):
            if str(r.CATLMK or "").strip().casefold() != "tower":
                continue
            if "light support" not in str(r.FUNCTN or "").casefold():
                continue
            nm = str(r.OBJNAM or "").strip()
            ma = re.search(r"\b([A-Z]\d{4}(?:\.\d+)?)\b", nm)
            adm = ma.group(1) if ma else None
            hit, _ = ctx.link_record(
                source="lv_lja",
                source_id=f"LV_{r.FOID}",
                names=[re.sub(r"\([^)]*\)", "", nm).strip(), str(r.NOBJNM or "")],
                lat=float(r.lat_g),
                lon=float(r.lon_g),
                allowed_countries={"LV"},
                adm_id=adm,
                station_type="lighthouse",
                max_adm_dist_m=250.0,
                max_name_dist_m=150.0,
                min_gap_m=80.0,
            )
            if hit:
                matched_lv.append(((i, r), hit))
        matched_lv = _drop_multilingual_collisions(matched_lv)
        lic = "CC-BY-4.0 (VSIA Latvijas Jūras administrācija, ajd_2026)"
        lic_url = "https://creativecommons.org/licenses/by/4.0/"
        attr_txt = "VSIA Latvijas Jūras administrācija (Maritime Administration of Latvia), CC BY 4.0"
        for (i, r), hit in matched_lv:
            base_kw = {
                "station_id": hit.station_id,
                "entity_id": hit.entity_id,
                "country": "LV",
                "source": "lv_lja",
                "source_kind": "official_hydrographic",
                "source_record_id": f"LV_{r.FOID}",
                "source_station_type": "lighthouse",
                "identity_tier": hit.identity_tier,
                "identity_basis": hit.identity_basis,
                "identity_evidence": hit.identity_evidence,
                "identity_distance_m": hit.distance_m,
                "identity_next_gap_m": hit.next_gap_m,
                "license": lic,
                "license_url": lic_url,
                "rights_tier": "permissive_attribution",
                "attribution": attr_txt,
                "source_url": "https://data.gov.lv/",
                "raw_file": str(lvs),
                "raw_sha256": digest,
                "notes": hnote,
            }
            _emit_s57_landmark_claims(
                claims,
                base_kw,
                f"LNDMRK[{i}] ({r.FOID})",
                verlen=r.VERLEN,
                colour=r.COLOUR,
                colpat=r.COLPAT,
                natcon=r.NATCON,
                catlmk="17",
                status_val=r.STATUS,
            )
        ctx.validation_stats["lv_lja_linked_stations"] = len(matched_lv)

    return claims


def extract_pd_chronicles_candidates(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """Unreviewed narrative facts from Public Domain chronicles (nps_gov excl. cabr, uscg_cg232).

    Kept strictly as status='candidate' (unreviewed_chronicle_narrative) per research/chronicles.md.
    """
    cp = PROC / "chronicles/stations_chronicles.parquet"
    if not cp.exists():
        return []
    df = pd.read_parquet(cp)
    claims: list[dict[str, Any]] = []
    for i, r in enumerate(df.itertuples()):
        if r.source not in ("nps_gov", "uscg_cg232_gutenberg"):
            continue
        if (
            r.match_status != "matched_high"
            or not bool(r.open_redistribution_ok)
            or pd.isna(r.entity_id)
        ):
            continue
        # Exclude cabr page quarantined for third-party acknowledgment in research/usdates.md
        if "cabr_learn_historyculture" in str(r.raw_file or ""):
            continue
        sid = ctx.entity_to_station.get(str(r.entity_id))
        if not sid or sid not in ctx.map_ids:
            continue
        sr = ctx.map_by_id[sid]
        base_kw = {
            "station_id": sid,
            "entity_id": str(r.entity_id),
            "country": sr["country"],
            "source": f"chronicle_{r.source}",
            "source_kind": "official_archive_curated",
            "source_record_id": str(r.chronicle_id),
            "source_station_type": str(r.station_kind or "lighthouse"),
            "identity_tier": "release_link",
            "identity_basis": f"chronicle:{r.match_method}",
            "identity_evidence": f"chronicle_id={r.chronicle_id};m={0.0 if pd.isna(r.match_distance_m) else float(r.match_distance_m):.1f}",
            "identity_distance_m": None
            if pd.isna(r.match_distance_m)
            else float(r.match_distance_m),
            "license": str(r.license),
            "rights_tier": "public_domain",
            "attribution": str(r.license),
            "source_url": str(r.source_url or r.archive_url or ""),
            "raw_file": str(r.raw_file),
            "raw_sha256": str(r.raw_sha256),
            "status": "candidate",
            "quarantine_reason": "unreviewed_chronicle_narrative",
            "baseline_relation": "uncompared_candidate",
            "notes": "Regex-extracted narrative hint from pipeline/chronicles; requires individual passage review before promotion.",
        }
        for col, attr, scope, tguard in [
            (
                "year_automated",
                "service_automated_year",
                "chronicle_narrative_automated_candidate",
                "lifecycle_operation_event",
            ),
            (
                "year_deactivated",
                "service_deactivated_year",
                "chronicle_narrative_deactivated_candidate",
                "lifecycle_operation_event",
            ),
        ]:
            v = getattr(r, col, None)
            if v is not None and not pd.isna(v) and 1700 <= int(v) <= 2026:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute=attr,
                        value=str(int(v)),
                        value_int=int(v),
                        value_unit="year",
                        value_precision="year",
                        raw_value=f"{col}={int(v)}",
                        semantic_scope=scope,
                        temporal_guard=tguard,
                        locator=f"stations_chronicles[{i}].{col}",
                    )
                )
        fo = parse_fresnel_order(getattr(r, "fresnel_order_first", None))
        if fo:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="fresnel_order",
                    value=fo,
                    raw_value=str(r.fresnel_order_first),
                    semantic_scope="chronicle_narrative_fresnel_order_candidate",
                    locator=f"stations_chronicles[{i}].fresnel_order_first",
                )
            )
        fm = getattr(r, "fresnel_manufacturer", None)
        if fm is not None and not pd.isna(fm) and str(fm).strip():
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="optic_maker",
                    value=str(fm).strip(),
                    raw_value=str(fm).strip(),
                    semantic_scope="chronicle_narrative_optic_maker_candidate",
                    locator=f"stations_chronicles[{i}].fresnel_manufacturer",
                )
            )
    return claims
