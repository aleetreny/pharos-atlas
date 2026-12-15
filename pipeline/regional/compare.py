"""Conservative geographic + name + Admiralty ID cross-match of regional primary catalogs
against data/processed/global/stations.parquet (strictly READ-ONLY on global stations).

Strict methodological guarantees:
1. NEVER confirm identity by spatial proximity alone. Any regional point within <= 500 m of a
   global station without Admiralty ID or corroborated name agreement is quarantined as
   'proximity_only_unverified' with identity_confirmed=False.
2. NEVER inflate 'new coverage' counts with proximity-only quarantined records (e.g., cross-script
   CJK/Hangul vs Latin names at the same point). Headline 'strict_new_spatial_coverage' requires
   valid coordinates, no confirmed match, AND nearest global station > 1,000 m away.
3. Preserve strict license separation (permissive vs ODbL vs restricted_reference) in both
   the row-level parquet and summary JSON metrics.
4. NEVER modify data/processed/global/stations.parquet.
"""
from __future__ import annotations

import json
import math
import re
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from .common import (
    GLOBAL_STATIONS_PATH,
    OUT_DIR,
    PERMISSIVE_TIERS,
    REPO_ROOT,
    file_sha256,
    normalize_admiralty,
    write_json_atomic,
)

EARTH_RADIUS_M = 6_371_008.8

# Multilingual generic nautical/geographic stop-words stripped before distinctive-token matching
STOP_TOKENS = {
    # English
    "light", "lights", "lighthouse", "beacon", "buoy", "tower", "station", "aid", "dgps", "navtex",
    "vts", "racon", "ais", "fog", "bell", "horn", "point", "pt", "cape", "head", "island", "is",
    "isle", "islet", "rock", "rocks", "reef", "shoal", "bank", "harbor", "harbour", "port", "bay",
    "cove", "channel", "river", "entrance", "approach", "breakwater", "pier", "jetty", "wharf",
    "mole", "quay", "dock", "north", "south", "east", "west", "front", "rear", "upper", "lower",
    "inner", "outer", "main", "new", "old", "no", "nr", "number", "range", "leading", "sector",
    "the", "and", "of", "at", "in", "on", "cum", "repeater",
    # Spanish / Portuguese
    "faro", "farol", "farolete", "baliza", "boya", "boia", "luz", "luces", "dique", "muelle",
    "puerto", "porto", "cabo", "punta", "ponta", "isla", "ilha", "islote", "ilheu", "roca",
    "arrecife", "banco", "bahia", "baia", "canal", "rio", "boca", "barra", "escollera", "molhe",
    "espigon", "norte", "sur", "sul", "este", "leste", "oeste", "enfilacion", "enfilada", "sector",
    "sectores", "senal", "sinal", "de", "del", "da", "do", "das", "dos", "la", "las", "los", "el",
    "san", "santa", "santo", "sao", "st", "saint",
    # French (Morocco)
    "phare", "feu", "feux", "balise", "bouee", "cap", "pointe", "ile", "ras", "sidi", "du", "des", "le", "les",
    # Turkish (KEGM)
    "feneri", "fener", "fenerleri", "burnu", "burun", "adasi", "ada", "liman", "limani", "mendirek",
    "ana", "tali", "isikli", "samandirasi", "samandira", "batik", "gemi", "bal", "bar", "bb", "men",
    "kuzey", "guney", "dogu", "bati", "on", "arka", "istikamet", "gecit", "bogazi", "korfezi", "iskele",
    # Japanese / Korean romanized generics
    "ko", "saki", "zaki", "misaki", "hana", "bana", "shima", "jima", "to", "bohatei", "todai",
    "toudai", "hang", "do", "mal", "dan", "deungdae", "lighthouse",
}

TURKISH_FOLD = str.maketrans({
    "İ": "I", "ı": "i", "Ş": "S", "ş": "s", "Ğ": "G", "ğ": "g",
    "Ç": "C", "ç": "c", "Ö": "O", "ö": "o", "Ü": "U", "ü": "u",
})


def _is_missing(val: Any) -> bool:
    if val is None:
        return True
    try:
        res = pd.isna(val)
        return bool(res) if isinstance(res, (bool, np.bool_)) else False
    except (TypeError, ValueError):
        return False


def normalize_latin_name(val: Any) -> str:
    if _is_missing(val):
        return ""
    s = str(val).strip().translate(TURKISH_FOLD)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii").lower()
    s = re.sub(r"^[\-\.\*\s]+", "", s)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return " ".join(s.split())


def extract_cjk_hangul(val: Any) -> str:
    if _is_missing(val):
        return ""
    chars = re.findall(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]+", str(val))
    s = "".join(chars)
    for stop in ("防波堤灯台", "防波堤燈塔", "방파제등대", "등부표", "등표", "등대", "灯台", "燈塔", "灯標", "灯浮標", "照射灯", "導灯"):
        s = s.replace(stop, "")
    return s.strip()


def split_name_variants(raw: Any) -> list[str]:
    if _is_missing(raw):
        return []
    s = str(raw).strip()
    variants: list[str] = [s]
    # Extract parenthetical/bracketed aliases (e.g. "Ras Spartel (Cabo Espartel)")
    for grp in re.findall(r"[\(\[]([^\)\]]+)[\)\]]", s):
        variants.append(grp)
    stripped = re.sub(r"[\(\[][^\)\]]+[\)\]]", " ", s)
    if stripped.strip() and stripped.strip() != s:
        variants.append(stripped.strip())
    out: list[str] = []
    for v in variants:
        for part in re.split(r"[/|;]", v):
            n = normalize_latin_name(part)
            if n and n not in out:
                out.append(n)
    return out


def sig_tokens(norm: str) -> set[str]:
    if not norm:
        return set()
    return {t for t in norm.split() if len(t) >= 3 and t not in STOP_TOKENS and not t.isdigit()}


def name_similarity(a_names: list[Any], b_raw: Any) -> tuple[float, float, int, bool]:
    """Return (best_seq_ratio, best_sig_jaccard, max_shared_sig_tokens, exact_distinct_substring)."""
    if _is_missing(b_raw):
        return 0.0, 0.0, 0, False

    a_vars: list[str] = []
    a_cjk: list[str] = []
    for a in a_names:
        if not _is_missing(a):
            for v in split_name_variants(a):
                if v not in a_vars:
                    a_vars.append(v)
            c = extract_cjk_hangul(a)
            if c and c not in a_cjk:
                a_cjk.append(c)

    b_vars = split_name_variants(b_raw)
    b_cjk = extract_cjk_hangul(b_raw)

    best_seq = 0.0
    best_jacc = 0.0
    best_shared = 0
    best_sub = False

    # Check CJK/Hangul match when both sides have non-Latin script
    if a_cjk and b_cjk and len(b_cjk) >= 2:
        for ac in a_cjk:
            if len(ac) < 2:
                continue
            r = SequenceMatcher(None, ac, b_cjk).ratio()
            if r > best_seq:
                best_seq = r
            if ac == b_cjk or (len(ac) >= 2 and len(b_cjk) >= 2 and (ac in b_cjk or b_cjk in ac)):
                best_sub = True
                best_shared = max(best_shared, 1)
                best_jacc = max(best_jacc, r)

    for av in a_vars:
        ta = sig_tokens(av)
        av_core = " ".join(sorted(ta)) if ta else av
        for bv in b_vars:
            tb = sig_tokens(bv)
            bv_core = " ".join(sorted(tb)) if tb else bv
            if not av_core or not bv_core:
                continue
            seq_full = SequenceMatcher(None, av, bv).ratio()
            seq_core = SequenceMatcher(None, av_core, bv_core).ratio() if (ta and tb) else 0.0
            seq = max(seq_full, seq_core)
            shared = len(ta & tb)
            jacc = shared / len(ta | tb) if (ta and tb) else 0.0
            sub = False
            if ta and tb:
                for tok_a in ta:
                    if len(tok_a) >= 5 and any(tok_a in tok_b or tok_b in tok_a for tok_b in tb if len(tok_b) >= 5):
                        sub = True
                        break
            if seq > best_seq:
                best_seq = seq
            if jacc > best_jacc:
                best_jacc = jacc
            if shared > best_shared:
                best_shared = shared
            if sub:
                best_sub = True

    return round(best_seq, 4), round(best_jacc, 4), best_shared, best_sub


def latlon_to_xyz(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    lat_r = np.radians(lat)
    lon_r = np.radians(lon)
    c = np.cos(lat_r)
    return np.column_stack([c * np.cos(lon_r), c * np.sin(lon_r), np.sin(lat_r)])


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def country_compatible(reg_c: str | None, glob_c: str | None) -> bool:
    if not reg_c or not glob_c:
        return True
    if reg_c == glob_c:
        return True
    # Known maritime border / disputed territory overlaps (never invent country, just allow candidate lookup)
    pairs = {("MA", "EH"), ("EH", "MA"), ("AR", "AQ"), ("AQ", "AR"), ("AR", "FK"), ("FK", "AR"), ("TW", "CN"), ("CN", "TW")}
    return (reg_c, glob_c) in pairs


def run_crossmatch(
    regional_path: Path = OUT_DIR / "stations.parquet",
    global_path: Path = GLOBAL_STATIONS_PATH,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    global_sha_before = file_sha256(global_path)
    reg_df = pd.read_parquet(regional_path)
    glob_df = pd.read_parquet(global_path)

    # Prepare global lookup structures (READ-ONLY)
    glob_df = glob_df.copy()
    glob_df["_adm_norm"] = glob_df["admiralty"].map(normalize_admiralty)
    adm_to_indices: dict[str, list[int]] = {}
    for idx, adm in enumerate(glob_df["_adm_norm"]):
        if adm:
            adm_to_indices.setdefault(adm, []).append(idx)

    # Global coordinate KD-tree
    has_g_coord = glob_df["lat"].notna() & glob_df["lon"].notna()
    coord_glob_indices = np.where(has_g_coord.to_numpy())[0]
    g_lats = glob_df.loc[has_g_coord, "lat"].to_numpy(dtype=float)
    g_lons = glob_df.loc[has_g_coord, "lon"].to_numpy(dtype=float)
    g_xyz = latlon_to_xyz(g_lats, g_lons)
    tree = cKDTree(g_xyz)

    # Country -> global indices for no-coord regional records
    country_to_glob: dict[str, list[int]] = {}
    for idx, c in enumerate(glob_df["country"]):
        if not _is_missing(c):
            country_to_glob.setdefault(str(c), []).append(idx)

    # Chord radius for 5 km search
    chord_5km = 2.0 * math.sin(5000.0 / (2.0 * EARTH_RADIUS_M))

    out_rows: list[dict[str, Any]] = []
    for r in reg_df.to_dict(orient="records"):
        src = r["source"]
        sid = r["source_id"]
        rcountry = r["country"]
        rnames = [r.get("name"), r.get("name_local")]
        rlat = r.get("lat")
        rlon = r.get("lon")
        has_rcoord = (not _is_missing(rlat)) and (not _is_missing(rlon))
        radm = normalize_admiralty(r.get("adm_id"))

        match_status = "unmatched_new_coverage"
        identity_confirmed = False
        corroboration_basis = "none"
        matched_gidx: int | None = None
        matched_dist_m: float | None = None
        matched_seq: float | None = None
        matched_jacc: float | None = None
        matched_shared: int = 0
        adm_matched = False
        nearest_global_m: float | None = None
        nearest_global_id: str | None = None
        candidates_within_500m = 0

        # 1. Check Admiralty ID first (strongest external key, still requires spatial/country check!)
        if radm and radm in adm_to_indices:
            adm_cands = adm_to_indices[radm]
            scored_adm: list[tuple[float, int, float]] = []
            for gi in adm_cands:
                grow = glob_df.iloc[gi]
                if has_rcoord and not _is_missing(grow["lat"]) and not _is_missing(grow["lon"]):
                    d_m = haversine_m(float(rlat), float(rlon), float(grow["lat"]), float(grow["lon"]))
                else:
                    d_m = -1.0
                seq, jacc, shared, _ = name_similarity(rnames, grow["name"])
                scored_adm.append((d_m if d_m >= 0 else 0.0, gi, seq))
            scored_adm.sort(key=lambda x: (x[0], -x[2]))
            best_d, best_gi, best_seq = scored_adm[0]
            grow = glob_df.iloc[best_gi]
            if has_rcoord and not _is_missing(grow["lat"]) and not _is_missing(grow["lon"]):
                actual_d = haversine_m(float(rlat), float(rlon), float(grow["lat"]), float(grow["lon"]))
                if actual_d <= 2500.0:
                    match_status = "corroborated_admiralty"
                    identity_confirmed = True
                    corroboration_basis = "admiralty_id_and_position"
                    matched_gidx = best_gi
                    matched_dist_m = round(actual_d, 2)
                    seq, jacc, shared, _ = name_similarity(rnames, grow["name"])
                    matched_seq, matched_jacc, matched_shared = seq, jacc, shared
                    adm_matched = True
                else:
                    match_status = "admiralty_id_far_mismatch"
                    identity_confirmed = False
                    corroboration_basis = "quarantined_admiralty_gt_2500m"
                    matched_gidx = best_gi
                    matched_dist_m = round(actual_d, 2)
                    seq, jacc, shared, _ = name_similarity(rnames, grow["name"])
                    matched_seq, matched_jacc, matched_shared = seq, jacc, shared
            elif country_compatible(rcountry, None if _is_missing(grow["country"]) else str(grow["country"])):
                match_status = "corroborated_admiralty"
                identity_confirmed = True
                corroboration_basis = "admiralty_id_same_country_no_coord"
                matched_gidx = best_gi
                seq, jacc, shared, _ = name_similarity(rnames, grow["name"])
                matched_seq, matched_jacc, matched_shared = seq, jacc, shared
                adm_matched = True

        # 2. Spatial + Name corroboration when regional record has coordinates
        if has_rcoord:
            q_xyz = latlon_to_xyz(np.array([float(rlat)]), np.array([float(rlon)]))[0]
            # Always record nearest global station (even > 5 km) for distance auditing
            d_chord_1, idx_1 = tree.query(q_xyz, k=1)
            gi_near = int(coord_glob_indices[int(idx_1)])
            nearest_global_m = round(
                haversine_m(float(rlat), float(rlon), float(glob_df.iloc[gi_near]["lat"]), float(glob_df.iloc[gi_near]["lon"])),
                2,
            )
            nearest_global_id = str(glob_df.iloc[gi_near]["station_id"])

            ball_idxs = tree.query_ball_point(q_xyz, r=chord_5km)
            cands: list[dict[str, Any]] = []
            for bi in ball_idxs:
                gi = int(coord_glob_indices[bi])
                grow = glob_df.iloc[gi]
                d_m = haversine_m(float(rlat), float(rlon), float(grow["lat"]), float(grow["lon"]))
                if d_m <= 500.0:
                    candidates_within_500m += 1
                seq, jacc, shared, sub = name_similarity(rnames, grow["name"])
                name_ok = (shared >= 1 and seq >= 0.72) or (seq >= 0.84) or (sub and seq >= 0.60)
                cands.append({
                    "gi": gi,
                    "d_m": d_m,
                    "seq": seq,
                    "jacc": jacc,
                    "shared": shared,
                    "sub": sub,
                    "name_ok": name_ok,
                    "same_c": country_compatible(rcountry, None if _is_missing(grow["country"]) else str(grow["country"])),
                })

            if not identity_confirmed and match_status != "admiralty_id_far_mismatch":
                # Filter name-corroborated candidates within conservative spatial bounds
                valid_named = [
                    c for c in cands
                    if c["name_ok"] and (c["d_m"] <= 1500.0 or (c["d_m"] <= 5000.0 and c["seq"] >= 0.88 and c["shared"] >= 1 and c["same_c"]))
                ]
                if len(valid_named) == 1:
                    c0 = valid_named[0]
                    # Check no equally close competing candidate with similar name
                    other_close = [c for c in cands if c["gi"] != c0["gi"] and c["d_m"] <= 500.0 and c["seq"] >= c0["seq"] - 0.12]
                    if other_close and c0["d_m"] > 150.0:
                        match_status = "ambiguous_multi_candidate"
                        identity_confirmed = False
                        corroboration_basis = "quarantined_competing_neighbors"
                    else:
                        match_status = "corroborated_name_position"
                        identity_confirmed = True
                        corroboration_basis = "name_and_position"
                        matched_gidx = c0["gi"]
                        matched_dist_m = round(c0["d_m"], 2)
                        matched_seq = c0["seq"]
                        matched_jacc = c0["jacc"]
                        matched_shared = c0["shared"]
                elif len(valid_named) > 1:
                    valid_named.sort(key=lambda c: (-c["seq"], c["d_m"]))
                    c0, c1 = valid_named[0], valid_named[1]
                    if (c0["seq"] - c1["seq"] >= 0.15 and c0["d_m"] <= c1["d_m"] + 300.0) or (c0["d_m"] <= 150.0 and c1["d_m"] >= 600.0):
                        match_status = "corroborated_name_position"
                        identity_confirmed = True
                        corroboration_basis = "name_and_position_dominant"
                        matched_gidx = c0["gi"]
                        matched_dist_m = round(c0["d_m"], 2)
                        matched_seq = c0["seq"]
                        matched_jacc = c0["jacc"]
                        matched_shared = c0["shared"]
                    else:
                        match_status = "ambiguous_multi_candidate"
                        identity_confirmed = False
                        corroboration_basis = "quarantined_multi_name_match"
                else:
                    # NO name corroboration — enforce strict anti-proximity-only quarantine!
                    if candidates_within_500m >= 1:
                        match_status = "proximity_only_unverified"
                        identity_confirmed = False
                        corroboration_basis = "quarantined_proximity_only_le_500m"
                    else:
                        match_status = "unmatched_new_coverage"
                        identity_confirmed = False
                        corroboration_basis = "none"

        # 3. No-coordinate regional records (e.g. Morocco Excel, Japan Meiji table): strict same-country unique name match ONLY
        elif not identity_confirmed:
            pool: list[int] = []
            for c_code in ([rcountry] + (["EH"] if rcountry == "MA" else [])):
                pool.extend(country_to_glob.get(c_code, []))
            scored_nc: list[tuple[float, float, int, bool, int]] = []
            for gi in pool:
                seq, jacc, shared, sub = name_similarity(rnames, glob_df.iloc[gi]["name"])
                if seq >= 0.78 and (shared >= 1 or sub):
                    scored_nc.append((seq, jacc, shared, sub, gi))
            scored_nc.sort(key=lambda x: (-x[0], -x[1], -x[2]))
            if scored_nc:
                top_seq, top_jacc, top_shared, top_sub, top_gi = scored_nc[0]
                second_seq = scored_nc[1][0] if len(scored_nc) > 1 else 0.0
                if top_seq >= 0.86 and (top_shared >= 1 or top_sub) and (top_seq - second_seq >= 0.10):
                    match_status = "corroborated_name_only_no_coords"
                    identity_confirmed = True
                    corroboration_basis = "name_only_no_coords_same_country_unique"
                    matched_gidx = top_gi
                    matched_seq = top_seq
                    matched_jacc = top_jacc
                    matched_shared = top_shared
                else:
                    match_status = "ambiguous_name_no_coords"
                    identity_confirmed = False
                    corroboration_basis = "quarantined_no_coords_ambiguous"
            else:
                match_status = "unmatched_no_coords"
                identity_confirmed = False
                corroboration_basis = "none"

        # Compute concrete scientific enrichment gains ONLY on identity_confirmed pairs
        g_station_id = None
        g_name = None
        g_country = None
        g_p571 = None
        g_first_lit = None
        g_tower_built = None
        adds_first_lit = False
        adds_tower_built = False
        adds_established_or_const = False
        adds_fresnel = False
        p571_diff_first_lit = None

        if identity_confirmed and matched_gidx is not None:
            grow = glob_df.iloc[matched_gidx]
            g_station_id = str(grow["station_id"])
            g_name = None if _is_missing(grow["name"]) else str(grow["name"])
            g_country = None if _is_missing(grow["country"]) else str(grow["country"])
            g_p571 = None if _is_missing(grow["p571"]) else int(grow["p571"])
            g_first_lit = None if _is_missing(grow["year_first_lit"]) else int(grow["year_first_lit"])
            g_tower_built = None if _is_missing(grow["year_tower_built"]) else int(grow["year_tower_built"])

            if not _is_missing(r.get("year_first_lit")) and g_first_lit is None:
                adds_first_lit = True
            if not _is_missing(r.get("year_tower_built")) and g_tower_built is None:
                adds_tower_built = True
            if (not _is_missing(r.get("year_station_established")) or not _is_missing(r.get("year_first_construction"))) and g_first_lit is None:
                adds_established_or_const = True
            if not _is_missing(r.get("fresnel_order")) or not _is_missing(r.get("optic_focal_mm")):
                adds_fresnel = True
            if not _is_missing(r.get("year_first_lit")) and g_p571 is not None:
                p571_diff_first_lit = int(g_p571) - int(r["year_first_lit"])

        # Strict new spatial coverage: valid coords, NOT confirmed, NOT quarantined, AND > 1,000 m from ANY global station
        strict_new_spatial = bool(
            has_rcoord
            and not identity_confirmed
            and match_status == "unmatched_new_coverage"
            and nearest_global_m is not None
            and nearest_global_m > 1000.0
        )

        out_rows.append({
            "source": src,
            "source_id": sid,
            "continent_region": r["continent_region"],
            "country": rcountry,
            "name": r.get("name"),
            "name_local": r.get("name_local"),
            "station_type": r.get("station_type"),
            "lat": rlat,
            "lon": rlon,
            "license": r["license"],
            "license_tier": r["license_tier"],
            "is_permissive": r["license_tier"] in PERMISSIVE_TIERS,
            "match_status": match_status,
            "identity_confirmed": identity_confirmed,
            "corroboration_basis": corroboration_basis,
            "admiralty_matched": adm_matched,
            "global_station_id": g_station_id,
            "global_name": g_name,
            "global_country": g_country,
            "matched_distance_m": matched_dist_m,
            "name_seq_ratio": matched_seq,
            "name_token_jaccard": matched_jacc,
            "name_shared_tokens": matched_shared,
            "nearest_global_distance_m": nearest_global_m,
            "nearest_global_station_id": nearest_global_id,
            "global_candidates_within_500m": candidates_within_500m,
            "strict_new_spatial_coverage": strict_new_spatial,
            "regional_year_first_lit": r.get("year_first_lit"),
            "regional_year_tower_built": r.get("year_tower_built"),
            "regional_year_station_established": r.get("year_station_established"),
            "regional_fresnel_order": r.get("fresnel_order"),
            "global_p571": g_p571,
            "p571_minus_regional_first_lit": p571_diff_first_lit,
            "adds_first_lit_to_global": adds_first_lit,
            "adds_tower_built_to_global": adds_tower_built,
            "adds_established_or_const_to_global": adds_established_or_const,
            "adds_fresnel_to_global": adds_fresnel,
        })

    cm_df = pd.DataFrame(out_rows)
    for col in ("regional_year_first_lit", "regional_year_tower_built", "regional_year_station_established", "global_p571", "p571_minus_regional_first_lit"):
        cm_df[col] = pd.array(cm_df[col], dtype="Int64")

    out_pq = OUT_DIR / "global_station_crossmatch.parquet"
    cm_df.to_parquet(out_pq, index=False)

    # Verify global stations.parquet was NEVER modified
    global_sha_after = file_sha256(global_path)
    assert global_sha_before == global_sha_after, "CRITICAL: global stations.parquet hash changed!"

    # Build comprehensive audited summary
    confirmed_df = cm_df[cm_df["identity_confirmed"]]
    by_source: dict[str, Any] = {}
    for src, grp in cm_df.groupby("source", sort=True):
        c_grp = grp[grp["identity_confirmed"]]
        by_source[str(src)] = {
            "total": int(len(grp)),
            "license_tier": str(grp["license_tier"].iloc[0]),
            "continent_region": str(grp["continent_region"].iloc[0]),
            "status_counts": {str(k): int(v) for k, v in grp["match_status"].value_counts().items()},
            "identity_confirmed": int(len(c_grp)),
            "unique_global_stations_matched": int(c_grp["global_station_id"].nunique()),
            "proximity_only_quarantined": int((grp["match_status"] == "proximity_only_unverified").sum()),
            "ambiguous_quarantined": int(grp["match_status"].isin(["ambiguous_multi_candidate", "ambiguous_name_no_coords", "admiralty_id_far_mismatch"]).sum()),
            "strict_new_spatial_coverage": int(grp["strict_new_spatial_coverage"].sum()),
            "strict_new_major_lighthouses": int((grp["strict_new_spatial_coverage"] & grp["station_type"].isin(["lighthouse", "lighthouse_or_tower", "major_lighthouse", "historic_lighthouse", "sector_light"])).sum()),
            "adds_first_lit_to_global": int(grp["adds_first_lit_to_global"].sum()),
            "adds_tower_built_to_global": int(grp["adds_tower_built_to_global"].sum()),
            "adds_fresnel_to_global": int(grp["adds_fresnel_to_global"].sum()),
            "median_matched_distance_m": (
                round(float(c_grp["matched_distance_m"].dropna().median()), 2)
                if c_grp["matched_distance_m"].notna().any()
                else None
            ),
        }

    # P571 vs first_lit bias check on confirmed matches!
    p571_comp = cm_df[cm_df["p571_minus_regional_first_lit"].notna()]
    p571_audit = {
        "n_comparable": int(len(p571_comp)),
        "exact_match": int((p571_comp["p571_minus_regional_first_lit"] == 0).sum()),
        "p571_later_than_first_lit": int((p571_comp["p571_minus_regional_first_lit"] > 0).sum()),
        "p571_earlier_than_first_lit": int((p571_comp["p571_minus_regional_first_lit"] < 0).sum()),
        "median_diff_years": round(float(p571_comp["p571_minus_regional_first_lit"].median()), 2) if len(p571_comp) else None,
        "max_positive_lag_years": int(p571_comp["p571_minus_regional_first_lit"].max()) if len(p571_comp) else None,
    }

    summary = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "global_stations_path": str(global_path.relative_to(REPO_ROOT)),
        "global_stations_sha256": global_sha_after,
        "global_stations_rows": int(len(glob_df)),
        "regional_rows_evaluated": int(len(cm_df)),
        "status_counts": {str(k): int(v) for k, v in cm_df["match_status"].value_counts().items()},
        "identity_confirmed_total": int(len(confirmed_df)),
        "identity_confirmed_permissive": int(cm_df[cm_df["identity_confirmed"] & cm_df["is_permissive"]].shape[0]),
        "unique_global_stations_matched_total": int(confirmed_df["global_station_id"].nunique()),
        "unique_global_stations_matched_permissive": int(cm_df[cm_df["identity_confirmed"] & cm_df["is_permissive"]]["global_station_id"].nunique()),
        "proximity_only_quarantined": int((cm_df["match_status"] == "proximity_only_unverified").sum()),
        "strict_new_spatial_coverage_total": int(cm_df["strict_new_spatial_coverage"].sum()),
        "strict_new_spatial_coverage_permissive": int((cm_df["strict_new_spatial_coverage"] & cm_df["is_permissive"]).sum()),
        "strict_new_major_lighthouses_total": int(
            (cm_df["strict_new_spatial_coverage"] & cm_df["station_type"].isin(["lighthouse", "lighthouse_or_tower", "major_lighthouse", "historic_lighthouse", "sector_light"])).sum()
        ),
        "adds_first_lit_to_global_total": int(cm_df["adds_first_lit_to_global"].sum()),
        "adds_tower_built_to_global_total": int(cm_df["adds_tower_built_to_global"].sum()),
        "adds_fresnel_to_global_total": int(cm_df["adds_fresnel_to_global"].sum()),
        "by_license_tier": {
            str(tier): {
                "total": int(len(g)),
                "identity_confirmed": int(g["identity_confirmed"].sum()),
                "strict_new_spatial_coverage": int(g["strict_new_spatial_coverage"].sum()),
            }
            for tier, g in cm_df.groupby("license_tier", sort=True)
        },
        "by_continent_region": {
            str(cont): {
                "total": int(len(g)),
                "identity_confirmed": int(g["identity_confirmed"].sum()),
                "strict_new_spatial_coverage": int(g["strict_new_spatial_coverage"].sum()),
            }
            for cont, g in cm_df.groupby("continent_region", sort=True)
        },
        "p571_vs_regional_first_lit_audit": p571_audit,
        "by_source": by_source,
    }
    write_json_atomic(OUT_DIR / "crossmatch_summary.json", summary)
    return cm_df, summary


def main() -> None:
    cm_df, summary = run_crossmatch()
    print(
        f"[compare] Evaluated {len(cm_df)} regional records against {summary['global_stations_rows']} global stations: "
        f"confirmed={summary['identity_confirmed_total']} (unique global={summary['unique_global_stations_matched_total']}), "
        f"proximity_quarantined={summary['proximity_only_quarantined']}, "
        f"strict_new_spatial={summary['strict_new_spatial_coverage_total']} "
        f"(major_lighthouses={summary['strict_new_major_lighthouses_total']})",
        flush=True,
    )


if __name__ == "__main__":
    main()
