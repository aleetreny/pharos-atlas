"""Normalize newly fetched 2026 official hydrographic catalogs (SHOM, Finland FTIA, Netherlands RWS)
and audit USCG GeoJSON currency against official 2026-12-09 Weekly Light List PDFs.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd

from .fetch import FI_WFS_BASE, NL_WFS_BASE, OUT_DIR, RAW_DIR, sha256_file, write_json

# IHO S-57 LITCHR codebook (standard)
S57_LITCHR = {
    1: "F",
    2: "Fl",
    3: "LFl",
    4: "Q",
    5: "VQ",
    6: "UQ",
    7: "Iso",
    8: "Oc",
    9: "IQ",
    10: "IVQ",
    11: "IUQ",
    12: "Mo",
    13: "FFl",
    14: "FlLFl",
    15: "OcFl",
    16: "FLFl",
    17: "AlOc",
    18: "AlLFl",
    19: "AlFl",
    20: "AlGr",
    25: "Q+LFl",
    26: "VQ+LFl",
    27: "UQ+LFl",
    28: "Al",
    29: "AlFFl",
}

S57_COLOUR = {
    "1": "W",
    "2": "Bk",
    "3": "R",
    "4": "G",
    "5": "Bu",
    "6": "Y",
    "7": "Gy",
    "8": "Br",
    "9": "Am",
    "10": "Vi",
    "11": "Or",
    "12": "Mg",
    "13": "Pk",
}

# SHOM S-57 STATUS codes (IHO S-57)
S57_STATUS_EXTINGUISHED = {"11"}

FI_SECTOR_COLOUR = {
    "v": "W",
    "p": "R",
    "vi": "G",
    "k": "Y",
    "s": "Bu",
    "o": "Or",
}

NL_COLOUR = {
    "Wit": "W",
    "Rood": "R",
    "Groen": "G",
    "Geel": "Y",
    "Amber": "Am",
    "Blauw": "Bu",
    "Geen": "Dark",
}

NL_CHAR_CODE = {
    "F (fixed)": "F",
    "Fl (flashing)": "Fl",
    "LFl (long-flashing)": "LFl",
    "Iso (isophased)": "Iso",
    "OC (occulting)": "Oc",
    "Q (quick-flashing)": "Q",
    "VQ (very quick-flashing)": "VQ",
    "UQ (ultra quick-flashing)": "UQ",
    "Mo (Morse code)": "Mo",
}


def _to_float(val: Any) -> float | None:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        if math.isnan(val) or math.isinf(val):
            return None
        return float(val)
    s = str(val).strip().replace(",", ".")
    if not s or s in {"#", "-", "N.V.T.", "GEEN", "None", "nan"}:
        return None
    try:
        v = float(s)
        return None if (math.isnan(v) or math.isinf(v)) else v
    except ValueError:
        return None


def _clean_str(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, float) and math.isnan(val):
        return None
    s = str(val).strip()
    if not s or s.lower() in {"none", "nan", "#", "-", "n.v.t.", "niet toegewezen"}:
        return None
    return s


def _s57_colors(raw: Any) -> list[str]:
    s = _clean_str(raw)
    if not s:
        return []
    out: list[str] = []
    for tok in re.split(r"[,;\s]+", s):
        tok = tok.strip()
        if tok in S57_COLOUR and S57_COLOUR[tok] not in out:
            out.append(S57_COLOUR[tok])
    return out


def _s57_light_char(litchr: Any, colour: Any, siggrp: Any, sigper: Any) -> str | None:
    lc_num = _to_float(litchr)
    base = S57_LITCHR.get(int(lc_num)) if lc_num is not None else None
    if not base:
        return None
    grp = _clean_str(siggrp)
    if grp and grp != "(1)":
        base = f"{base}{grp}"
    cols = "".join(_s57_colors(colour))
    per = _to_float(sigper)
    parts = [base]
    if cols:
        parts.append(cols)
    if per is not None and per > 0:
        per_str = f"{per:g}s"
        parts.append(per_str)
    return " ".join(parts)


def _fr_territory_iso2(lat: float, lon: float) -> str:
    """Assign ISO-3166-1 alpha-2 territory code for French EEZ points (deterministic bounding boxes)."""
    if 41.0 <= lat <= 51.6 and -6.0 <= lon <= 10.5:
        return "FR"
    if 46.5 <= lat <= 47.5 and -57.0 <= lon <= -55.5:
        return "PM"  # Saint-Pierre-et-Miquelon
    if 15.5 <= lat <= 18.2 and -63.5 <= lon <= -60.5:
        return "GP"  # Guadeloupe / St Martin / St Barthelemy
    if 14.0 <= lat <= 15.1 and -61.5 <= lon <= -60.5:
        return "MQ"  # Martinique
    if 2.0 <= lat <= 6.5 and -55.0 <= lon <= -51.0:
        return "GF"  # French Guiana
    if -22.0 <= lat <= -20.5 and 54.5 <= lon <= 56.5:
        return "RE"  # Reunion
    if -13.5 <= lat <= -12.3 and 44.5 <= lon <= 45.6:
        return "YT"  # Mayotte
    if -23.5 <= lat <= -18.0 and 162.0 <= lon <= 169.0:
        return "NC"  # New Caledonia
    if -15.0 <= lat <= -12.5 and -179.0 <= lon <= -175.0:
        return "WF"  # Wallis & Futuna
    if -28.0 <= lat <= -7.0 and -156.0 <= lon <= -134.0:
        return "PF"  # French Polynesia
    if lat <= -35.0:
        return "TF"  # TAAF
    return "FR"


def normalize_shom() -> tuple[list[dict], list[dict]]:
    """Normalize SHOM BALISAGE.7z (2026-06-17, Licence Ouverte 2.0)."""
    archive = RAW_DIR / "fr_shom_balisage/BALISAGE.7z"
    archive_sha = sha256_file(archive)
    shape_dir = RAW_DIR / "fr_shom_balisage/extracted/BALISAGE/SHAPE"
    lic = "Licence Ouverte / Open Licence v2.0 (Etalab / SHOM Balisage 2026-06-17)"
    lic_tier = "permissive_attribution"

    lights_gdf = gpd.read_file(shape_dir / "LIGHTS.shp")
    lights_by_id: dict[str, dict] = {}
    for row in lights_gdf.itertuples(index=False):
        lid = _clean_str(row.inspireId)
        if not lid:
            continue
        geom = row.geometry
        lat = float(geom.y) if geom is not None and not geom.is_empty else None
        lon = float(geom.x) if geom is not None and not geom.is_empty else None
        lights_by_id[lid] = {
            "inspireId": lid,
            "lat": lat,
            "lon": lon,
            "valnmr": _to_float(row.VALNMR),
            "sectr1": _to_float(row.SECTR1),
            "sectr2": _to_float(row.SECTR2),
            "litchr": _to_float(row.LITCHR),
            "colour": _clean_str(row.COLOUR),
            "siggrp": _clean_str(row.SIGGRP),
            "sigper": _to_float(row.SIGPER),
            "sigseq": _clean_str(row.SIGSEQ),
            "height": _to_float(row.HEIGHT),
            "status": _clean_str(row.STATUS),
            "catlit": _clean_str(row.CATLIT),
            "inform": _clean_str(row.INFORM) or _clean_str(row.NINFOM),
        }

    # Map parent shapefile -> station_type
    parent_type_map = {
        "LNDMRK.shp": "landmark_or_lighthouse",
        "BCNCAR.shp": "beacon_cardinal",
        "BCNISD.shp": "beacon_isolated_danger",
        "BCNLAT.shp": "beacon_lateral",
        "BCNSPP.shp": "beacon_special",
        "BOYCAR.shp": "buoy",
        "BOYINB.shp": "buoy",
        "BOYISD.shp": "buoy",
        "BOYLAT.shp": "buoy",
        "BOYSAW.shp": "buoy",
        "BOYSPP.shp": "buoy",
        "DAYMAR.shp": "daymark_lighted",
        "FORSTC.shp": "fortified_structure",
        "MORFAC.shp": "mooring_facility",
        "OFSPLF.shp": "offshore_platform",
        "PILPNT.shp": "pile_lighted",
        "PYLONS.shp": "pylon_lighted",
        "SILTNK.shp": "silo_or_tank",
        "NEWOBJ.shp": "other_aid",
    }

    stations: list[dict] = []
    sectors_out: list[dict] = []
    used_light_ids: set[str] = set()

    for shp_name, base_type in parent_type_map.items():
        shp_path = shape_dir / shp_name
        if not shp_path.exists():
            continue
        gdf = gpd.read_file(shp_path)
        if "lights" not in gdf.columns:
            continue
        lit = gdf[gdf["lights"].notna()]
        for _, r in lit.iterrows():
            raw_lids = [x.strip() for x in str(r["lights"]).split(",") if x.strip()]
            child_lights = [lights_by_id[lid] for lid in raw_lids if lid in lights_by_id]
            if not child_lights:
                continue
            used_light_ids.update(raw_lids)

            geom = r.geometry
            lat = float(geom.y) if geom is not None and not geom.is_empty else child_lights[0]["lat"]
            lon = float(geom.x) if geom is not None and not geom.is_empty else child_lights[0]["lon"]
            if lat is None or lon is None:
                continue

            pid = _clean_str(r.get("inspireId")) or raw_lids[0]
            name = _clean_str(r.get("OBJNAM")) or _clean_str(r.get("NOBJNM")) or _clean_str(r.get("NINFOM")) or _clean_str(r.get("INFORM"))
            numald = _clean_str(r.get("numald"))

            # Determine refined station type
            st_type = base_type
            if shp_name == "LNDMRK.shp":
                functn = _clean_str(r.get("FUNCTN")) or ""
                catlmk = _clean_str(r.get("CATLMK")) or ""
                if "33" in functn.split(","):
                    st_type = "lighthouse"
                elif "17" in catlmk.split(","):
                    st_type = "tower_lighted"

            # Aggregate heights, ranges, characteristics, status, sectors from child lights
            focal_vals = [cl["height"] for cl in child_lights if cl["height"] is not None]
            range_vals = [cl["valnmr"] for cl in child_lights if cl["valnmr"] is not None]
            # Primary light = highest range, preferring non-fixed main light over auxiliary fixed light, then focal height
            primary_cl = max(
                child_lights,
                key=lambda c: (
                    c["valnmr"] if c["valnmr"] is not None else -1.0,
                    0 if c["litchr"] == 1.0 else 1,
                    c["height"] if c["height"] is not None else -1.0,
                ),
            )
            all_chars = []
            union_cols: list[str] = []
            for cl in child_lights:
                for col_c in _s57_colors(cl["colour"]):
                    if col_c not in union_cols:
                        union_cols.append(col_c)
                ch = _s57_light_char(cl["litchr"], cl["colour"], cl["siggrp"], cl["sigper"])
                if ch and ch not in all_chars:
                    all_chars.append(ch)
            # If the structure has multiple colored sectors with the same rhythm/period, attach the full color set
            primary_char = _s57_light_char(
                primary_cl["litchr"],
                ",".join(
                    k for k, v in S57_COLOUR.items() if v in union_cols
                ) if len(union_cols) > 1 and any(cl["sectr1"] is not None for cl in child_lights) else primary_cl["colour"],
                primary_cl["siggrp"],
                primary_cl["sigper"],
            ) or (all_chars[0] if all_chars else None)

            # Check extinguished status
            parent_status_codes = set((_clean_str(r.get("STATUS")) or "").split(","))
            child_status_codes = [set((cl["status"] or "").split(",")) for cl in child_lights]
            all_extinguished = bool(parent_status_codes & S57_STATUS_EXTINGUISHED) or (
                all(bool(sc & S57_STATUS_EXTINGUISHED) for sc in child_status_codes)
            )
            status = "extinguished" if all_extinguished else "active"

            # Extract structured sectors
            sec_list = []
            for idx, cl in enumerate(child_lights):
                if cl["sectr1"] is not None and cl["sectr2"] is not None:
                    cols = _s57_colors(cl["colour"])
                    col_code = "/".join(cols) if cols else None
                    sec_rec = {
                        "source": "fr_shom_balisage",
                        "source_id": f"SHOM_{pid}",
                        "sector_idx": idx,
                        "start_deg": cl["sectr1"],
                        "end_deg": cl["sectr2"],
                        "color": col_code,
                        "range_nm": cl["valnmr"],
                        "characteristic": _s57_light_char(cl["litchr"], cl["colour"], cl["siggrp"], cl["sigper"]),
                        "license_tier": lic_tier,
                    }
                    sectors_out.append(sec_rec)
                    sec_list.append({
                        "start": cl["sectr1"],
                        "end": cl["sectr2"],
                        "color": col_code,
                        "range_nm": cl["valnmr"],
                    })

            # Structure description from S-57 fields
            struct_parts = [f"s57_class={shp_name[:-4]}"]
            if _clean_str(r.get("COLOUR")):
                struct_parts.append("colour=" + "/".join(_s57_colors(r.get("COLOUR"))))
            if _clean_str(r.get("COLPAT")):
                struct_parts.append(f"colpat={_clean_str(r.get('COLPAT'))}")
            if _clean_str(r.get("NATCON")):
                struct_parts.append(f"natcon={_clean_str(r.get('NATCON'))}")
            if _clean_str(r.get("fogsig")):
                struct_parts.append("has_fogsig=1")
            if _clean_str(r.get("rtpbcn")):
                struct_parts.append("has_racon=1")

            stations.append(
                {
                    "source": "fr_shom_balisage",
                    "source_id": f"SHOM_{pid}",
                    "name": name,
                    "lat": round(lat, 6),
                    "lon": round(lon, 6),
                    "country": _fr_territory_iso2(lat, lon),
                    "station_type": st_type,
                    "status": status,
                    "adm_id": None,
                    "national_id": numald or pid,
                    "focal_height_m": max(focal_vals) if focal_vals else _to_float(r.get("HEIGHT")),
                    "tower_height_m": _to_float(r.get("VERLEN")),
                    "nominal_range_nm": max(range_vals) if range_vals else None,
                    "light_characteristic": primary_char,
                    "all_characteristics": " | ".join(all_chars) if all_chars else None,
                    "sector_count": len(sec_list),
                    "sectors_json": json.dumps(sec_list) if sec_list else None,
                    "has_fog_signal": bool(_clean_str(r.get("fogsig"))),
                    "has_racon": bool(_clean_str(r.get("rtpbcn"))),
                    "structure_desc": "; ".join(struct_parts),
                    "year_reference_raw": None,
                    "date_semantics": "Active S-57 hydrographic snapshot (SHOM 2026-06-17; no historical construction dates)",
                    "vintage_date": "2026-06-17",
                    "license": lic,
                    "license_tier": lic_tier,
                    "url": "https://www.data.gouv.fr/fr/datasets/balisage-maritime-aides-a-la-navigation/",
                    "raw_file": str(archive),
                    "raw_sha256": archive_sha,
                }
            )

    # Also keep orphan lights (rare: 4/6452) so zero data is lost
    for lid, cl in lights_by_id.items():
        if lid in used_light_ids or cl["lat"] is None or cl["lon"] is None:
            continue
        sec_list = []
        if cl["sectr1"] is not None and cl["sectr2"] is not None:
            col_code = "/".join(_s57_colors(cl["colour"])) or None
            sectors_out.append({
                "source": "fr_shom_balisage",
                "source_id": f"SHOM_ORPHAN_{lid}",
                "sector_idx": 0,
                "start_deg": cl["sectr1"],
                "end_deg": cl["sectr2"],
                "color": col_code,
                "range_nm": cl["valnmr"],
                "characteristic": _s57_light_char(cl["litchr"], cl["colour"], cl["siggrp"], cl["sigper"]),
                "license_tier": lic_tier,
            })
            sec_list.append({"start": cl["sectr1"], "end": cl["sectr2"], "color": col_code, "range_nm": cl["valnmr"]})
        stations.append({
            "source": "fr_shom_balisage",
            "source_id": f"SHOM_ORPHAN_{lid}",
            "name": cl["inform"],
            "lat": round(cl["lat"], 6),
            "lon": round(cl["lon"], 6),
            "country": _fr_territory_iso2(cl["lat"], cl["lon"]),
            "station_type": "light_orphan",
            "status": "extinguished" if "11" in (cl["status"] or "").split(",") else "active",
            "adm_id": None,
            "national_id": lid,
            "focal_height_m": cl["height"],
            "tower_height_m": None,
            "nominal_range_nm": cl["valnmr"],
            "light_characteristic": _s57_light_char(cl["litchr"], cl["colour"], cl["siggrp"], cl["sigper"]),
            "all_characteristics": _s57_light_char(cl["litchr"], cl["colour"], cl["siggrp"], cl["sigper"]),
            "sector_count": len(sec_list),
            "sectors_json": json.dumps(sec_list) if sec_list else None,
            "has_fog_signal": False,
            "has_racon": False,
            "structure_desc": "s57_class=LIGHTS_ORPHAN",
            "year_reference_raw": None,
            "date_semantics": "Active S-57 hydrographic snapshot (SHOM 2026-06-17; no historical construction dates)",
            "vintage_date": "2026-06-17",
            "license": lic,
            "license_tier": lic_tier,
            "url": "https://www.data.gouv.fr/fr/datasets/balisage-maritime-aides-a-la-navigation/",
            "raw_file": str(archive),
            "raw_sha256": archive_sha,
        })

    return stations, sectors_out


def normalize_finland() -> tuple[list[dict], list[dict]]:
    """Normalize Finland Väylävirasto WFS (live 2026-12-15, CC-BY-4.0)."""
    fi_dir = RAW_DIR / "fi_vayla"
    lic = "CC-BY-4.0 (Väylävirasto / Finnish Transport Infrastructure Agency)"
    lic_tier = "permissive_attribution"

    t_path = fi_dir / "turvalaitteet_lit_p00.geojson"
    t_sha = sha256_file(t_path)
    t_feats = json.loads(t_path.read_bytes())["features"]

    loistot_by_tl: dict[str, list[dict]] = {}
    for p in sorted(fi_dir.glob("loistot_uusi_p*.geojson")):
        for f in json.loads(p.read_bytes())["features"]:
            pr = f["properties"]
            tl = _clean_str(pr.get("turvalaitenumero"))
            if tl:
                loistot_by_tl.setdefault(tl, []).append(pr)

    sectors_by_tl: dict[str, list[dict]] = {}
    for p in sorted(fi_dir.glob("valosektorit_uusi_p*.geojson")):
        for f in json.loads(p.read_bytes())["features"]:
            pr = f["properties"]
            tl = _clean_str(pr.get("tlnumero"))
            if tl:
                sectors_by_tl.setdefault(tl, []).append(pr)

    fi_type_map = {
        "Merimajakka": "lighthouse",
        "Tunnusmajakka": "lighthouse",
        "Sektoriloisto": "sector_light",
        "Suuntaloisto": "directional_light",
        "Apuloisto": "auxiliary_light",
        "Linjamerkki": "leading_light",
        "Reunamerkki": "edge_mark_lighted",
        "Poiju": "buoy",
        "Viitta": "spar_buoy",
        "Tutkamerkki": "radar_mark_lighted",
        "Kummeli": "cairn_lighted",
    }

    # Note on toimintatilakoodi: 1 = active/in use (4547); 2 = planned/temporary (133); 4 = removed/discontinued (157); 0 = unknown (9)
    stations: list[dict] = []
    sectors_out: list[dict] = []
    vintage_date = "2026-12-15"

    for f in t_feats:
        pr = f["properties"]
        geom = f.get("geometry") or {}
        coords = geom.get("coordinates")
        if not coords:
            continue
        if geom.get("type") == "MultiPoint":
            lon, lat = float(coords[0][0]), float(coords[0][1])
        elif geom.get("type") == "Point":
            lon, lat = float(coords[0]), float(coords[1])
        else:
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue

        tl = _clean_str(pr.get("turvalaitenumero")) or str(pr.get("id"))
        if pr.get("irrotus_pvm"):
            vintage_date = str(pr["irrotus_pvm"])[:10]
        name_fi = _clean_str(pr.get("nimifi"))
        name_sv = _clean_str(pr.get("nimisv"))
        if name_fi and name_sv and name_fi.lower() != name_sv.lower():
            name = f"{name_fi} / {name_sv}"
        else:
            name = name_fi or name_sv

        raw_type = _clean_str(pr.get("turvalaitetyyppifi")) or "other"
        st_type = fi_type_map.get(raw_type, "other_aid")
        # Preserve raw Finnish toimintatilakoodi without guessing unverified codebook labels:
        # 1 = active/in use (4,547/4,847); 2, 4, 0 kept explicitly as unverified raw status codes.
        code = pr.get("toimintatilakoodi")
        if code == 1:
            status = "active"
        elif code in (2, 4):
            status = f"fi_status_code_{int(code)}_unverified"
        else:
            status = "unknown"

        lights = loistot_by_tl.get(tl, [])
        # Prefer primary light ('Pääloisto') then highest optical range
        primary_l = None
        if lights:
            primary_l = max(
                lights,
                key=lambda x: (
                    1 if (x.get("laatu") == "Pääloisto") else 0,
                    _to_float(x.get("optinenkanto")) or -1.0,
                    _to_float(x.get("korkeusvedesta")) or -1.0,
                ),
            )
        focal_vals = [_to_float(x.get("korkeusvedesta")) for x in lights if _to_float(x.get("korkeusvedesta")) is not None]
        tower_vals = [_to_float(x.get("korkeusmaasta")) for x in lights if _to_float(x.get("korkeusmaasta")) is not None]
        opt_ranges = [_to_float(x.get("optinenkanto")) for x in lights if _to_float(x.get("optinenkanto")) is not None]

        # Normalize English characteristic + colors from sectors
        secs = sectors_by_tl.get(tl, [])
        sec_colors: list[str] = []
        sec_list = []
        for idx, s in enumerate(secs):
            a1 = _to_float(s.get("alkukulma"))
            a2 = _to_float(s.get("loppukulma"))
            col = FI_SECTOR_COLOUR.get((_clean_str(s.get("vari")) or "").lower())
            if col and col not in sec_colors:
                sec_colors.append(col)
            if a1 is not None and a2 is not None:
                # Full 0..360 is all-around, not directional sector, still record sector row
                sectors_out.append({
                    "source": "fi_vayla",
                    "source_id": f"FI_VAYLA_{tl}",
                    "sector_idx": idx,
                    "start_deg": a1,
                    "end_deg": a2,
                    "color": col,
                    "range_nm": max(opt_ranges) if opt_ranges else None,
                    "characteristic": _clean_str(primary_l.get("viralvalotunnuse")) if primary_l else None,
                    "license_tier": lic_tier,
                })
                sec_list.append({"start": a1, "end": a2, "color": col})

        # Count true directional sectors (exclude single 0-360 all-around)
        directional_secs = [s for s in sec_list if not (s["start"] == 0.0 and s["end"] == 360.0)]

        char_en = _clean_str(primary_l.get("viralvalotunnuse")) if primary_l else None
        if char_en and sec_colors and not re.search(r"\b[WRGYB]+\b", char_en):
            # Insert color letters after rhythm/group token
            char_full = f"{char_en} {''.join(sec_colors)}"
        else:
            char_full = char_en

        all_chars = []
        for x in lights:
            c_en = _clean_str(x.get("viralvalotunnuse"))
            c_ex = _clean_str(x.get("tarkkavalotunnus"))
            if c_en:
                all_chars.append(f"{c_en} [{c_ex}]" if c_ex else c_en)

        stations.append({
            "source": "fi_vayla",
            "source_id": f"FI_VAYLA_{tl}",
            "name": name,
            "lat": round(lat, 6),
            "lon": round(lon, 6),
            "country": "FI",
            "station_type": st_type,
            "status": status,
            "adm_id": None,
            "national_id": tl,
            "focal_height_m": max(focal_vals) if focal_vals else None,
            "tower_height_m": max(tower_vals) if tower_vals else None,
            "nominal_range_nm": max(opt_ranges) if opt_ranges else None,
            "light_characteristic": char_full,
            "all_characteristics": " | ".join(all_chars) if all_chars else None,
            "sector_count": len(directional_secs),
            "sectors_json": json.dumps(directional_secs) if directional_secs else None,
            "has_fog_signal": False,
            "has_racon": bool(_clean_str(pr.get("tutkamajakoiden_tiedot"))),
            "structure_desc": _clean_str(pr.get("paivatunnusten_tiedot")) or raw_type,
            "year_reference_raw": _clean_str(pr.get("rakennusvuodet")),
            "date_semantics": "rakennusvuodet lists construction/modification years on structure (not audited as year_first_lit)",
            "vintage_date": vintage_date,
            "license": lic,
            "license_tier": lic_tier,
            "url": FI_WFS_BASE,
            "raw_file": str(t_path),
            "raw_sha256": t_sha,
        })

    return stations, sectors_out


def normalize_netherlands() -> tuple[list[dict], list[dict]]:
    """Normalize Netherlands Rijkswaterstaat fixed marks/lights WFS (live 2026-12-15, CC0-1.0)."""
    nl_dir = RAW_DIR / "nl_rws"
    lic = "CC0-1.0 / Public Domain (Rijkswaterstaat Vaarweg Markeringen, Fees=NONE)"
    lic_tier = "public_domain_cc0"

    p0 = nl_dir / "vaarweg_markering_vast_detail_p00.geojson"
    p0_sha = sha256_file(p0)

    nl_type_map = {
        "Lichttoren (vuurtoren)": "lighthouse",
        "Sectorlicht": "sector_light",
        "Lichtopstand": "light_structure",
        "Havenlicht": "harbor_light",
        "Lichtenlijn": "leading_light",
        "Geleidelicht": "leading_light",
        "Oeverlicht": "bank_light",
        "Stuurlicht": "directional_light",
        "Mistlichten": "fog_light",
        "Sperlicht": "barrage_light",
        "Verkeerssein": "traffic_signal",
        "Bermverlichting": "bank_lighting",
        "Bordverlichting": "board_lighting",
        "Aanstraalverlichting": "floodlight",
        "Kribbaken": "groyne_beacon",
    }

    stations: list[dict] = []
    sectors_out: list[dict] = []
    seen_ids: set[str] = set()

    for p in sorted(nl_dir.glob("vaarweg_markering_vast_detail_p*.geojson")):
        feats = json.loads(p.read_bytes())["features"]
        for f in feats:
            pr = f["properties"]
            # Keep only lighted marks, lighthouses, sector lights, or explicitly decommissioned marks
            sign_kar_raw = _clean_str(pr.get("sign_kar"))
            naut_funct = _clean_str(pr.get("naut_funct")) or "unknown"
            opgeheven = _clean_str(pr.get("opgeheven"))
            is_lit = sign_kar_raw is not None or naut_funct in {
                "Lichttoren (vuurtoren)",
                "Sectorlicht",
                "Lichtopstand",
                "Havenlicht",
                "Lichtenlijn",
                "Geleidelicht",
                "Stuurlicht",
            }
            if not is_lit and not opgeheven:
                continue

            lon = _to_float(pr.get("x_wgs84"))
            lat = _to_float(pr.get("y_wgs84"))
            if lat is None or lon is None:
                geom = f.get("geometry") or {}
                coords = geom.get("coordinates")
                if geom.get("type") == "Point" and coords:
                    lon, lat = float(coords[0]), float(coords[1])
            if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
                continue

            fid = str(f.get("id") or pr.get("s57_id") or pr.get("benam_cod"))
            if fid in seen_ids:
                continue
            seen_ids.add(fid)

            # Build IALA characteristic
            base_k = NL_CHAR_CODE.get(sign_kar_raw or "")
            grp = _clean_str(pr.get("sign_groep"))
            per = _to_float(pr.get("sign_perio"))
            col = NL_COLOUR.get(_clean_str(pr.get("licht_kl")) or "")
            char_str = None
            if base_k:
                cparts = [f"{base_k}{grp}" if (grp and grp != "(1)") else base_k]
                if col:
                    cparts.append(col)
                if per is not None and per > 0:
                    cparts.append(f"{per:g}s")
                char_str = " ".join(cparts)

            # Parse up to 16 sector bearings (licht_1_g .. licht_16_g)
            raw_pts: list[tuple[float, str]] = []
            for idx in range(1, 17):
                g_key = f"licht_{idx}_g" if idx != 11 else "licht_11g"
                k_key = f"licht_{idx}_k" if idx < 10 else f"licht_{idx}_1"
                # Handle RWS schema naming quirk (licht_10_1 .. licht_16_1)
                col_val = _clean_str(pr.get(k_key)) or _clean_str(pr.get(f"licht_{idx}_k"))
                deg_val = _to_float(pr.get(g_key))
                if col_val and col_val in NL_COLOUR and deg_val is not None:
                    raw_pts.append((deg_val, NL_COLOUR[col_val]))

            sec_list = []
            if len(raw_pts) >= 2:
                for i in range(len(raw_pts)):
                    start_d, c_code = raw_pts[i]
                    end_d = raw_pts[(i + 1) % len(raw_pts)][0]
                    if c_code == "Dark":
                        continue
                    sectors_out.append({
                        "source": "nl_rws",
                        "source_id": f"NL_RWS_{fid}",
                        "sector_idx": len(sec_list),
                        "start_deg": start_d,
                        "end_deg": end_d,
                        "color": c_code,
                        "range_nm": None,
                        "characteristic": char_str,
                        "license_tier": lic_tier,
                    })
                    sec_list.append({"start": start_d, "end": end_d, "color": c_code})

            # Country: NL mainland vs Bonaire/Saba/Sint Eustatius (BQ)
            # Audited official GIS bug in RWS WFS: 6 Caribbean Netherlands lighthouses store West longitude as positive (+62..+69 deg E).
            raw_name = _clean_str(pr.get("benaming")) or ""
            carib_sign_fixed = False
            if (
                10.0 <= lat <= 19.0
                and 62.0 <= lon <= 70.0
                and any(k in raw_name.lower() for k in ("bonaire", "bonarie", "eustatius", "saba"))
            ):
                lon = -abs(lon)
                carib_sign_fixed = True
            country = "BQ" if (10.0 <= lat <= 19.0 and -70.0 <= lon <= -62.0) else "NL"
            focal = _to_float(pr.get("licht_hgt"))
            if focal == 0.0:
                focal = None
            tower_h = _to_float(pr.get("obj_hoogte"))
            if tower_h == 0.0:
                tower_h = None

            licht_nr = _clean_str(pr.get("licht_nr"))
            if licht_nr and licht_nr.upper() in {"GEEN", "N.V.T."}:
                licht_nr = None

            status = "decommissioned" if opgeheven else "active"
            struct_parts = [f"naut_funct={naut_funct}"]
            if _clean_str(pr.get("obj_kleur")):
                struct_parts.append(f"color={_clean_str(pr.get('obj_kleur'))}")
            if _clean_str(pr.get("v_toptek")):
                struct_parts.append(f"topmark={_clean_str(pr.get('v_toptek'))}")
            if opgeheven:
                struct_parts.append(f"opgeheven={opgeheven}")
            if carib_sign_fixed:
                struct_parts.append("carib_west_lon_sign_fixed=1")

            stations.append({
                "source": "nl_rws",
                "source_id": f"NL_RWS_{fid}",
                "name": _clean_str(pr.get("benaming")) or _clean_str(pr.get("vaarwater")),
                "lat": round(lat, 6),
                "lon": round(lon, 6),
                "country": country,
                "station_type": nl_type_map.get(naut_funct, "fixed_aid"),
                "status": status,
                "adm_id": None,
                "national_id": licht_nr or _clean_str(pr.get("benam_cod")) or fid,
                "focal_height_m": focal,
                "tower_height_m": tower_h,
                "nominal_range_nm": None,
                "light_characteristic": char_str,
                "all_characteristics": char_str,
                "sector_count": len(sec_list),
                "sectors_json": json.dumps(sec_list) if sec_list else None,
                "has_fog_signal": naut_funct == "Nautofoon",
                "has_racon": bool(_clean_str(pr.get("racon_code"))),
                "structure_desc": "; ".join(struct_parts),
                "year_reference_raw": _clean_str(pr.get("inbedrijf")),
                "date_semantics": "inbedrijf = administrative commissioning/GIS record date (not audited as historical year_first_lit)",
                "vintage_date": "2026-12-15",
                "license": lic,
                "license_tier": lic_tier,
                "url": NL_WFS_BASE,
                "raw_file": str(p0),
                "raw_sha256": p0_sha,
            })

    return stations, sectors_out


def audit_uscg_vintage() -> dict:
    """Audit USCG GeoJSON currency vs official 2026-12-09 Weekly Light List PDFs."""
    uscg_dir = Path("data/raw/uscg")
    vol_stats: dict[int, dict[str, Any]] = {}
    all_mod: list[int] = []
    all_rev: list[int] = []
    total_rows = 0
    inactive_rows = 0

    for p in sorted(uscg_dir.glob("lightListD*.geojson")):
        feats = json.loads(p.read_bytes())["features"]
        for f in feats:
            pr = f["properties"]
            vol = int(pr["VOLUME_NUMBER"])
            st = vol_stats.setdefault(vol, {"rows": 0, "inactive": 0, "max_mod": 0, "max_rev": 0})
            st["rows"] += 1
            total_rows += 1
            if str(pr.get("INACTIVE")) != "0":
                st["inactive"] += 1
                inactive_rows += 1
            m = int(pr.get("MODIFIED_DATE") or 0)
            r = int(pr.get("DISTRICT_REVISION_DATE") or 0)
            if m > st["max_mod"]:
                st["max_mod"] = m
            if r > st["max_rev"]:
                st["max_rev"] = r
            if m:
                all_mod.append(m)
            if r:
                all_rev.append(r)

    # Check the 748 USCG rows in data/processed/global/lights.parquet against the 2026-12-09 Weekly Light List PDFs
    lights = pd.read_parquet("data/processed/global/lights.parquet")
    uscg_lights = lights[lights["source"] == "uscg"].copy()
    pdf_info: list[dict] = []
    pdf_llnrs_by_vol: dict[int, set[str]] = {}
    for vol, pdf_path in enumerate(sorted((RAW_DIR / "uscg_weekly").glob("v*WeeklyChanges.pdf")), start=1):
        # Extract first page header and all LLNR numbers appearing in the PDF
        p1 = subprocess.check_output(["pdftotext", "-f", "1", "-l", "1", str(pdf_path), "-"], text=True, errors="ignore")
        header_line = next((line.strip() for line in p1.splitlines() if line.strip()), "")
        date_m = re.search(r"(\d{2}/\d{2}/\d{4})", p1)
        pages_out = subprocess.check_output(["pdfinfo", str(pdf_path)], text=True, errors="ignore")
        pages_m = re.search(r"Pages:\s+(\d+)", pages_out)
        # Full text LLNR extraction with -layout (leftmost column LLNR)
        full_txt = subprocess.check_output(["pdftotext", "-layout", str(pdf_path), "-"], text=True, errors="ignore")
        llnrs = set(re.findall(r"(?m)^\s*(\d{1,5}(?:\.\d+)?)(?:\s{2,}|\s*$)", full_txt))
        pdf_llnrs_by_vol[vol] = llnrs
        pdf_info.append({
            "volume": vol,
            "file": pdf_path.name,
            "sha256": sha256_file(pdf_path),
            "pages": int(pages_m.group(1)) if pages_m else None,
            "header": header_line[:120],
            "printed_date": date_m.group(1) if date_m else None,
            "parsed_standalone_llnrs": len(llnrs),
        })

    # Match USCG lights.parquet source_id ("vol-llnr") against weekly PDF LLNRs
    matched_in_pdf = 0
    for r in uscg_lights.itertuples(index=False):
        vol = int(r.volume)
        llnr = str(r.source_id).split("-", 1)[1]
        if llnr in pdf_llnrs_by_vol.get(vol, set()):
            matched_in_pdf += 1

    fmt_ts = lambda ms: datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat() if ms else None
    return {
        "geojson_total_rows": total_rows,
        "geojson_inactive_rows": inactive_rows,
        "geojson_max_modified_utc": fmt_ts(max(all_mod)) if all_mod else None,
        "geojson_max_district_revision_utc": fmt_ts(max(all_rev)) if all_rev else None,
        "by_volume": {
            str(v): {
                "rows": d["rows"],
                "inactive": d["inactive"],
                "max_modified_utc": fmt_ts(d["max_mod"]),
                "max_district_revision_utc": fmt_ts(d["max_rev"]),
            }
            for v, d in sorted(vol_stats.items())
        },
        "lights_parquet_uscg_rows": len(uscg_lights),
        "lights_parquet_uscg_status_counts": uscg_lights["status"].value_counts(dropna=False).to_dict(),
        "lights_parquet_uscg_llnr_found_in_weekly_pdf": matched_in_pdf,
        "weekly_pdfs": pdf_info,
        "legacy_xml_status": "HTTP 403 (awselb/2.0); retired after NAVCEN MSI GeoJSON migration",
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    shom_st, shom_sec = normalize_shom()
    fi_st, fi_sec = normalize_finland()
    nl_st, nl_sec = normalize_netherlands()

    df_st = pd.DataFrame(shom_st + fi_st + nl_st)
    df_sec = pd.DataFrame(shom_sec + fi_sec + nl_sec)

    st_path = OUT_DIR / "new_catalogs.parquet"
    sec_path = OUT_DIR / "new_sectors.parquet"
    df_st.to_parquet(st_path, index=False, compression="zstd")
    df_sec.to_parquet(sec_path, index=False, compression="zstd")

    uscg_audit = audit_uscg_vintage()
    write_json(OUT_DIR / "uscg_vintage_audit.json", uscg_audit)

    summary = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "new_catalogs_rows": len(df_st),
        "new_sectors_rows": len(df_sec),
        "by_source": {},
    }
    for src, grp in df_st.groupby("source"):
        summary["by_source"][str(src)] = {
            "rows": int(len(grp)),
            "countries": grp["country"].value_counts().to_dict(),
            "status_counts": grp["status"].value_counts().to_dict(),
            "station_types_top": grp["station_type"].value_counts().head(8).to_dict(),
            "with_name": int(grp["name"].notna().sum()),
            "with_focal_m": int(grp["focal_height_m"].notna().sum()),
            "with_range_nm": int(grp["nominal_range_nm"].notna().sum()),
            "with_characteristic": int(grp["light_characteristic"].notna().sum()),
            "with_directional_sectors": int((grp["sector_count"] > 0).sum()),
            "total_sector_rows": int((df_sec["source"] == src).sum()),
            "vintage_date": str(grp["vintage_date"].iloc[0]),
            "license": str(grp["license"].iloc[0]),
            "license_tier": str(grp["license_tier"].iloc[0]),
        }
    write_json(OUT_DIR / "new_catalogs_summary.json", summary)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(
        f"USCG audit: geojson_max_modified={uscg_audit['geojson_max_modified_utc']}, "
        f"uscg_lights={uscg_audit['lights_parquet_uscg_rows']}, "
        f"matched_in_2026_12_09_pdf={uscg_audit['lights_parquet_uscg_llnr_found_in_weekly_pdf']}",
        flush=True,
    )


if __name__ == "__main__":
    main()
