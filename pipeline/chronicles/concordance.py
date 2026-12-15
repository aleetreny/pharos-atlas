"""Conservative concordance of historical chronicles against PharosGlobal.parquet and multi-source consensus.

Produces:
- data/processed/chronicles/stations_chronicles.parquet (enriched with conservative entity_id links)
- data/processed/chronicles/chronicle_events.parquet (event-level table with stable entity_id)
- data/processed/chronicles/entity_chronology_consensus.parquet (per-entity_id reconciled chronology + P571 audit)
- data/processed/chronicles/chronicles_metrics.json (complete measured counts and audit diagnostics)

Strict anti-false-merge rules:
- Never force uncertain matches: ambiguous multi-site or multi-QID matches leave entity_id = NULL
  and record candidate_entity_ids for transparent review.
- State/region spatial bounding-box blocking prevents cross-state homonym collisions (e.g., Barbers Point HI vs NY).
- Directional/range/old-new token guards prevent matching Front vs Rear, East vs West, or Old vs New towers.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from typing import Any

import numpy as np
import pandas as pd
from rapidfuzz.fuzz import ratio, token_sort_ratio
from scipy.spatial import cKDTree

from .common import PHAROS_GLOBAL_PATH, PROC_DIR, clip_evidence, write_json_atomic

# Conservative geographic bounding boxes (lat_min, lat_max, lon_min, lon_max) with offshore buffer
US_STATE_BBOX: dict[str, tuple[float, float, float, float]] = {
    "AL": (29.8, 31.3, -88.7, -87.2),
    "AK": (51.0, 71.8, -179.9, -129.5),
    "CA": (32.3, 42.3, -125.0, -116.8),
    "CT": (40.8, 42.1, -73.9, -71.6),
    "DE": (38.3, 39.95, -75.9, -74.8),
    "FL": (24.2, 31.2, -87.9, -79.7),
    "GA": (30.5, 32.4, -82.0, -80.5),
    "HI": (18.6, 22.6, -160.8, -154.5),
    "IL": (41.4, 42.7, -88.2, -87.1),
    "IN": (41.4, 42.1, -87.7, -86.5),
    "LA": (28.6, 30.8, -94.2, -88.6),
    "ME": (42.8, 45.4, -71.2, -66.7),
    "MD": (37.8, 39.8, -77.6, -74.9),
    "MA": (41.0, 43.0, -71.5, -69.6),
    "MI": (41.6, 48.5, -90.6, -82.1),
    "MN": (46.5, 48.3, -92.5, -89.3),
    "MS": (29.9, 30.8, -89.8, -88.2),
    "NH": (42.7, 43.3, -71.1, -70.4),
    "NJ": (38.7, 41.2, -75.7, -73.7),
    "NY": (40.3, 45.2, -79.9, -71.7),
    "NC": (33.6, 36.7, -78.8, -75.2),
    "OH": (41.2, 42.2, -83.7, -80.4),
    "OR": (41.9, 46.4, -124.9, -123.3),
    "PA": (39.7, 42.4, -80.7, -74.7),
    "PR": (17.7, 18.7, -68.1, -65.1),
    "RI": (41.0, 42.0, -72.0, -70.9),
    "SC": (31.9, 34.0, -81.2, -78.4),
    "TX": (25.8, 30.2, -97.8, -93.6),
    "VT": (43.4, 45.2, -73.6, -72.9),
    "VA": (36.4, 39.1, -77.6, -75.0),
    "WA": (46.0, 49.2, -125.0, -121.8),
    "WI": (42.3, 47.3, -92.3, -86.6),
}

DIRECTIONAL_TOKENS = {
    "north", "south", "east", "west", "northeast", "northwest", "southeast", "southwest",
    "front", "rear", "upper", "lower", "inner", "outer", "high", "low", "old", "new",
    "middle", "main", "breakwater", "pierhead", "pier", "range", "lightvessel", "lightship",
}

STOP_WORDS = {
    "lighthouse", "lighthouses", "lightstation", "light", "lights", "station", "stations",
    "historic", "tower", "beacon", "phare", "faro", "the", "of", "at", "in", "on", "and",
    "harbor", "harbour",
}


def sphere_xyz(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    la = np.deg2rad(lat)
    lo = np.deg2rad(lon)
    return np.column_stack((np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la))) * 6371000.0


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371000.0 * math.asin(min(1.0, math.sqrt(a)))


def normalize_name(name: str | None, *, strip_parens: bool = True) -> str:
    if not name or pd.isna(name):
        return ""
    s = unicodedata.normalize("NFKD", str(name).casefold())
    s = "".join(c for c in s if not unicodedata.combining(c))
    if strip_parens:
        s = re.sub(r"\([^)]*\)", " ", s)
    s = s.replace("&", " and ")
    s = re.sub(r"['’`\"]", "", s)
    # Normalize common US/UK lighthouse spelling variants
    s = re.sub(r"\bst\.?\b", "saint", s)
    s = re.sub(r"\bpt\.?\b", "point", s)
    s = re.sub(r"\bmt\.?\b", "mount", s)
    s = re.sub(r"\bft\.?\b", "fort", s)
    s = re.sub(r"\bharbour\b", "harbor", s)
    s = re.sub(r"\bisl\.?\b", "island", s)
    s = re.sub(r"\blight\s+house\b", "lighthouse", s)
    s = re.sub(r"\blight\s+station\b", "lightstation", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    toks = [t for t in s.split() if t not in STOP_WORDS]
    return " ".join(toks)


def extract_name_variants(name: str | None) -> list[str]:
    """Return primary cleaned name plus parenthetical/slash aliases for USCG/MNZ names."""
    if not name:
        return []
    variants = []
    p1 = normalize_name(name, strip_parens=True)
    if p1:
        variants.append(p1)
    # Extract parenthetical aliases like "Black Rock Harbor (Fayerweather Island) Light"
    for m in re.finditer(r"\(([^)]{3,60})\)", name):
        inner = m.group(1)
        # Skip county/state qualifiers like (Antrim), (Clare), (Mayo), (Old & New)
        if re.fullmatch(r"(?:antrim|clare|mayo|sligo|down|cork|kerry|donegal|old\s*&\s*new|s|old|new)", inner.strip(), re.I):
            continue
        inner = re.sub(r"^a\.?k\.?a\.?\s+", "", inner.strip(), flags=re.I)
        v = normalize_name(inner, strip_parens=False)
        if v and v not in variants:
            variants.append(v)
    # Split slash aliases like 'Mobile Bay / "Middle Bay" Light'
    if "/" in name:
        for part in name.split("/"):
            v = normalize_name(part, strip_parens=True)
            if v and len(v) >= 4 and v not in variants:
                variants.append(v)
    # Also variant dropping trailing "harbor" already handled, plus keeping "point"/"island" vs stripping only when >2 tokens
    return variants


def directional_signature(name: str | None) -> set[str]:
    if not name:
        return set()
    s = unicodedata.normalize("NFKD", str(name).casefold())
    s = "".join(c for c in s if not unicodedata.combining(c))
    toks = set(re.findall(r"[a-z]+", s))
    return toks & DIRECTIONAL_TOKENS


def directional_conflict(src_name: str, pg_name: str, src_kind: str) -> bool:
    """Return True if two lighthouse names have contradictory directional/type qualifiers."""
    s_dir = directional_signature(src_name)
    p_dir = directional_signature(pg_name)
    # Never match a lightvessel to a non-lightvessel or vice versa
    s_lv = src_kind == "lightvessel" or bool(s_dir & {"lightvessel", "lightship"})
    p_lv = bool(p_dir & {"lightvessel", "lightship"})
    if s_lv != p_lv:
        return True
    opposite_pairs = [
        ("north", "south"), ("east", "west"), ("front", "rear"),
        ("upper", "lower"), ("inner", "outer"), ("high", "low"),
        ("old", "new"), ("northeast", "southwest"), ("northwest", "southeast"),
    ]
    for a, b in opposite_pairs:
        if (a in s_dir and b in p_dir and b not in s_dir and a not in p_dir) or (
            b in s_dir and a in p_dir and a not in s_dir and b not in p_dir
        ):
            return True
    return False


def name_similarity(src_name: str, pg_name: str) -> tuple[float, bool]:
    """Conservative name similarity returning (score 0..100, exact_match_bool)."""
    s_vars = extract_name_variants(src_name)
    p_vars = extract_name_variants(pg_name)
    if not s_vars or not p_vars:
        return 0.0, False

    best = 0.0
    exact = False
    for sv in s_vars:
        for pv in p_vars:
            if not sv or not pv:
                continue
            if sv == pv and len(sv) >= 4:
                return 100.0, True
            sc = 0.5 * ratio(sv, pv) + 0.5 * token_sort_ratio(sv, pv)
            # Check strict subset only when shorter has >= 2 distinct tokens and >= 8 chars
            st, pt = set(sv.split()), set(pv.split())
            if len(st) >= 2 and len(pt) >= 2:
                if (st < pt or pt < st) and min(len(sv), len(pv)) >= 8:
                    # Slight boost only when non-overlapping extra word is geographic qualifier (island/point/head/cape/rock/shoal/reef/bay/river)
                    diff = st ^ pt
                    geo_q = {"island", "point", "head", "cape", "rock", "rocks", "shoal", "shoals", "reef", "bay", "river", "channel", "cove", "bar", "ledge", "inlet", "sound", "pass", "spit", "bluff", "neck"}
                    if diff <= geo_q:
                        sc = max(sc, 93.0)
            if sc > best:
                best = sc
    return round(best, 2), exact


def cluster_colocated(cands: pd.DataFrame, radius_m: float = 800.0) -> list[pd.DataFrame]:
    """Group candidate PharosGlobal rows within radius_m of each other into physical site clusters."""
    if len(cands) <= 1:
        return [cands] if len(cands) == 1 else []
    clusters: list[list[int]] = []
    coords_list = list(zip(cands["lat"].tolist(), cands["lon"].tolist()))
    for idx in range(len(cands)):
        la, lo = coords_list[idx]
        placed = False
        if pd.notna(la) and pd.notna(lo):
            for cl in clusters:
                cla, clo = coords_list[cl[0]]
                if pd.notna(cla) and pd.notna(clo) and haversine_m(la, lo, cla, clo) <= radius_m:
                    cl.append(idx)
                    placed = True
                    break
        if not placed:
            clusters.append([idx])
    return [cands.iloc[cl] for cl in clusters]


def resolve_single_cluster(
    cluster: pd.DataFrame,
    src_name: str,
    src_first_lit: int | None,
) -> tuple[pd.Series | None, list[str], str]:
    """Select canonical entity from a single co-located cluster (<=800m).

    - Unique wikidata entity -> select it (record co-located non-wikidata IDs transparently).
    - Multiple wikidata entities -> ONLY select if 'old'/'new' explicitly selects one; else ambiguous!
    - Zero wikidata entities -> select only if exactly 1 entity in cluster.
    """
    wd_rows = cluster[cluster["cohort"] == "wikidata"]
    other_ids = cluster[cluster["cohort"] != "wikidata"]["entity_id"].tolist()

    if len(wd_rows) == 1:
        return wd_rows.iloc[0], other_ids, "unique_wikidata"
    if len(wd_rows) > 1:
        # Check if explicit "old" or "new" in src_name picks a unique wikidata row
        s_dir = directional_signature(src_name)
        if "old" in s_dir and "new" not in s_dir:
            sub = wd_rows[wd_rows["name"].str.contains(r"\bold\b", case=False, na=False)]
            if len(sub) == 1:
                rem = [x for x in cluster["entity_id"].tolist() if x != sub.iloc[0]["entity_id"]]
                return sub.iloc[0], rem, "old_new_disambiguated"
        elif "new" in s_dir and "old" not in s_dir:
            sub = wd_rows[wd_rows["name"].str.contains(r"\bnew\b", case=False, na=False)]
            if len(sub) == 1:
                rem = [x for x in cluster["entity_id"].tolist() if x != sub.iloc[0]["entity_id"]]
                return sub.iloc[0], rem, "old_new_disambiguated"
        return None, cluster["entity_id"].tolist(), "ambiguous_multi_qid_same_site"
    if len(cluster) == 1:
        return cluster.iloc[0], [], "unique_non_wikidata"
    # Multiple non-wikidata candidates at same site -> prefer coastal_candidate if unique
    coastal = cluster[cluster["cohort"] == "coastal_candidate"]
    if len(coastal) == 1:
        rem = [x for x in cluster["entity_id"].tolist() if x != coastal.iloc[0]["entity_id"]]
        return coastal.iloc[0], rem, "unique_coastal_candidate"
    return None, cluster["entity_id"].tolist(), "ambiguous_multi_non_wd"


def build_region_pool(pg: pd.DataFrame, country: str, region: str | None, source: str) -> pd.DataFrame:
    """Restrict PharosGlobal search pool strictly by country + geographic bounding box."""
    if source == "irish_lights":
        return pg[
            pg["country"].isin(["IE", "GB"])
            & ((~pg["has_coordinates"]) | (pg["lat"].between(51.0, 55.6) & pg["lon"].between(-10.8, -5.2)))
        ]
    if source == "nlb_wayback":
        return pg[
            pg["country"].isin(["GB", "IM"])
            & ((~pg["has_coordinates"]) | (pg["lat"] >= 53.9))
        ]
    if source == "trinity_house":
        if country in ("GG", "JE", "GI"):
            return pg[pg["country"].isin([country, "GB"])]
        return pg[pg["country"].isin(["GB", "GG", "JE", "GI"]) & ((~pg["has_coordinates"]) | (pg["lat"] <= 55.9))]
    if source == "vic_heritage_au":
        return pg[pg["country"].eq("AU") & ((~pg["has_coordinates"]) | (pg["lat"].between(-39.5, -33.8) & pg["lon"].between(140.5, 150.5)))]
    if source == "maritime_nz":
        return pg[pg["country"].eq("NZ")]
    if country in ("US", "PR"):
        sub = pg[pg["country"].isin(["US", "PR"])]
        if region and region in US_STATE_BBOX:
            la0, la1, lo0, lo1 = US_STATE_BBOX[region]
            return sub[(~sub["has_coordinates"]) | (sub["lat"].between(la0, la1) & sub["lon"].between(lo0, lo1))]
        return sub
    return pg[pg["country"].eq(country)]


def match_chronicles_to_pharos(st_df: pd.DataFrame, pg: pd.DataFrame) -> pd.DataFrame:
    """Perform conservative linkage of every chronicle row to PharosGlobal.parquet."""
    pg = pg.copy()
    pg_valid = pg[pg["has_coordinates"]].reset_index(drop=True)
    global_tree = cKDTree(sphere_xyz(pg_valid["lat"].to_numpy(), pg_valid["lon"].to_numpy()))

    # Pre-cache region pools
    pool_cache: dict[tuple[str, str | None, str], pd.DataFrame] = {}

    results: list[dict[str, Any]] = []
    for _, row in st_df.iterrows():
        src = row["source"]
        country = row["country"]
        region = row["region_or_state"]
        sname = row["station_name"]
        skind = row["station_kind"]
        lat = row["lat"]
        lon = row["lon"]
        s_fl = int(row["year_first_lit"]) if pd.notna(row["year_first_lit"]) else None

        cache_key = (country, region, src)
        if cache_key not in pool_cache:
            pool_cache[cache_key] = build_region_pool(pg, country, region, src)
        pool = pool_cache[cache_key]

        rec: dict[str, Any] = {
            "entity_id": None,
            "match_status": "unmatched",
            "match_method": None,
            "match_distance_m": None,
            "match_second_gap_m": None,
            "match_name_similarity": None,
            "colocated_entity_ids": None,
            "candidate_entity_ids": None,
            "pharos_name": None,
            "pharos_country": None,
            "pharos_p571": None,
        }

        # --- TRACK 1: Source provides explicit WGS-84 coordinates ---
        if pd.notna(lat) and pd.notna(lon):
            max_r = 3200.0 if src == "maritime_nz" else 2000.0
            q_xyz = sphere_xyz(np.array([float(lat)]), np.array([float(lon)]))[0]
            idxs = global_tree.query_ball_point(q_xyz, r=max_r)
            if idxs:
                near = pg_valid.iloc[idxs].copy()
                near["dist_m"] = [haversine_m(float(lat), float(lon), la, lo) for la, lo in zip(near["lat"], near["lon"])]
                # Restrict to valid country set for the source
                allowed_countries = set(pool["country"].dropna().unique())
                if allowed_countries:
                    near = near[near["country"].isin(allowed_countries)]
                if len(near):
                    sims, exacts, conflicts = [], [], []
                    for pn in near["name"]:
                        sc, ex = name_similarity(sname, pn)
                        sims.append(sc)
                        exacts.append(ex)
                        conflicts.append(directional_conflict(sname, pn, skind))
                    near["sim"] = sims
                    near["exact"] = exacts
                    near["dir_conflict"] = conflicts
                    near = near[~near["dir_conflict"]].sort_values(["dist_m", "sim"], ascending=[True, False])

                    if len(near):
                        clusters = cluster_colocated(near, radius_m=800.0)
                        # Score each cluster by (exact, best_sim >= 75, min_dist)
                        scored = []
                        for cl in clusters:
                            best_sim = float(cl["sim"].max())
                            min_d = float(cl["dist_m"].min())
                            has_ex = bool(cl["exact"].any())
                            scored.append((cl, min_d, best_sim, has_ex))
                        # Prefer cluster with strong name match within max_r, else closest
                        name_good = [x for x in scored if x[2] >= 75.0 or x[3]]
                        if name_good:
                            name_good.sort(key=lambda x: (-int(x[3]), -x[2], x[1]))
                            best_cl, min_d, best_sim, has_ex = name_good[0]
                            others_dist = [x[1] for x in scored if x[0] is not best_cl]
                            gap_m = round(min(others_dist) - min_d, 1) if others_dist else None
                            chosen, extra_ids, res_tag = resolve_single_cluster(best_cl, sname, s_fl)
                            if chosen is not None and (min_d <= 1500.0 or (src == "maritime_nz" and min_d <= 3000.0)):
                                if gap_m is None or gap_m >= 200.0 or best_sim >= 88.0:
                                    rec.update(
                                        entity_id=chosen["entity_id"],
                                        match_status="matched_high",
                                        match_method="coord_plus_name",
                                        match_distance_m=round(min_d, 1),
                                        match_second_gap_m=gap_m,
                                        match_name_similarity=best_sim,
                                        colocated_entity_ids=json.dumps(extra_ids) if extra_ids else None,
                                        pharos_name=chosen["name"],
                                        pharos_country=chosen["country"],
                                        pharos_p571=int(chosen["p571"]) if pd.notna(chosen["p571"]) else None,
                                    )
                                else:
                                    rec.update(
                                        match_status="ambiguous_review",
                                        match_method="coord_close_competitor",
                                        match_distance_m=round(min_d, 1),
                                        match_second_gap_m=gap_m,
                                        match_name_similarity=best_sim,
                                        candidate_entity_ids=json.dumps(near["entity_id"].head(5).tolist()),
                                    )
                            else:
                                rec.update(
                                    match_status=res_tag if chosen is None else "ambiguous_review",
                                    match_method="coord_plus_name",
                                    match_distance_m=round(min_d, 1),
                                    match_name_similarity=best_sim,
                                    candidate_entity_ids=json.dumps(extra_ids[:5] if extra_ids else best_cl["entity_id"].head(5).tolist()),
                                )
                        else:
                            # No strong name match: allow ONLY ultra-close isolated match (<=120m, next site >350m, sim >= 50)
                            scored.sort(key=lambda x: x[1])
                            best_cl, min_d, best_sim, _ = scored[0]
                            others_dist = [x[1] for x in scored[1:]]
                            gap_m = round(min(others_dist) - min_d, 1) if others_dist else None
                            if min_d <= 120.0 and best_sim >= 50.0 and (gap_m is None or gap_m >= 350.0):
                                chosen, extra_ids, res_tag = resolve_single_cluster(best_cl, sname, s_fl)
                                if chosen is not None:
                                    rec.update(
                                        entity_id=chosen["entity_id"],
                                        match_status="matched_high",
                                        match_method="coord_exact_close",
                                        match_distance_m=round(min_d, 1),
                                        match_second_gap_m=gap_m,
                                        match_name_similarity=best_sim,
                                        colocated_entity_ids=json.dumps(extra_ids) if extra_ids else None,
                                        pharos_name=chosen["name"],
                                        pharos_country=chosen["country"],
                                        pharos_p571=int(chosen["p571"]) if pd.notna(chosen["p571"]) else None,
                                    )
                                else:
                                    rec.update(
                                        match_status=res_tag,
                                        match_distance_m=round(min_d, 1),
                                        match_name_similarity=best_sim,
                                        candidate_entity_ids=json.dumps(extra_ids[:5]),
                                    )
                            else:
                                rec.update(
                                    match_status="ambiguous_review" if min_d <= 500.0 else "unmatched",
                                    match_distance_m=round(min_d, 1),
                                    match_name_similarity=best_sim,
                                    candidate_entity_ids=json.dumps(best_cl["entity_id"].head(3).tolist()) if min_d <= 500.0 else None,
                                )

        # --- TRACK 2: Name + State/Region blocking (when no coordinates or Track 1 found nothing in range) ---
        if rec["match_status"] == "unmatched" and pd.isna(lat) and len(pool):
            s_vars = extract_name_variants(sname)
            if s_vars and max(len(v) for v in s_vars) >= 4:
                scored_rows = []
                for p_idx, prow in pool.iterrows():
                    pn = prow["name"]
                    if directional_conflict(sname, pn, skind):
                        continue
                    sc, ex = name_similarity(sname, pn)
                    if ex or sc >= 84.0:
                        scored_rows.append((p_idx, sc, ex))

                if scored_rows:
                    scored_rows.sort(key=lambda x: (-int(x[2]), -x[1]))
                    top_ex = scored_rows[0][2]
                    top_sc = scored_rows[0][1]

                    # Keep candidates within 6 points of top score (or all exact matches if top is exact)
                    if top_ex:
                        top_ids = [r[0] for r in scored_rows if r[2]]
                    else:
                        top_ids = [r[0] for r in scored_rows if r[1] >= max(84.0, top_sc - 6.0)]

                    cand_df = pool.loc[top_ids].copy()
                    sc_map = {r[0]: r[1] for r in scored_rows}
                    cand_df["sim"] = [sc_map[i] for i in cand_df.index]
                    clusters = cluster_colocated(cand_df, radius_m=800.0)

                    # Compute margin over 2nd best distinct physical site
                    second_site_sc = 0.0
                    if len(clusters) > 1:
                        second_site_sc = max(float(cl["sim"].max()) for cl in clusters[1:])
                    else:
                        other_rows = [r[1] for r in scored_rows if r[0] not in top_ids]
                        second_site_sc = max(other_rows) if other_rows else 0.0

                    if len(clusters) == 1:
                        best_cl = clusters[0]
                        chosen, extra_ids, res_tag = resolve_single_cluster(best_cl, sname, s_fl)
                        if chosen is not None:
                            if top_ex:
                                rec.update(
                                    entity_id=chosen["entity_id"],
                                    match_status="matched_high",
                                    match_method="region_exact_name",
                                    match_name_similarity=100.0,
                                    colocated_entity_ids=json.dumps(extra_ids) if extra_ids else None,
                                    pharos_name=chosen["name"],
                                    pharos_country=chosen["country"],
                                    pharos_p571=int(chosen["p571"]) if pd.notna(chosen["p571"]) else None,
                                )
                            elif top_sc >= 88.0 and (top_sc - second_site_sc) >= 8.0:
                                rec.update(
                                    entity_id=chosen["entity_id"],
                                    match_status="matched_medium",
                                    match_method="region_fuzzy_unique",
                                    match_name_similarity=top_sc,
                                    colocated_entity_ids=json.dumps(extra_ids) if extra_ids else None,
                                    pharos_name=chosen["name"],
                                    pharos_country=chosen["country"],
                                    pharos_p571=int(chosen["p571"]) if pd.notna(chosen["p571"]) else None,
                                )
                            else:
                                rec.update(
                                    match_status="ambiguous_review",
                                    match_method="region_low_margin",
                                    match_name_similarity=top_sc,
                                    candidate_entity_ids=json.dumps(best_cl["entity_id"].head(5).tolist()),
                                )
                        else:
                            rec.update(
                                match_status=res_tag,
                                match_method="region_exact_name" if top_ex else "region_fuzzy",
                                match_name_similarity=top_sc,
                                candidate_entity_ids=json.dumps(extra_ids[:6]),
                            )
                    else:
                        # Multiple distinct physical sites in same state/region match the name -> NEVER guess!
                        rec.update(
                            match_status="ambiguous_multi_site",
                            match_method="region_name_collision",
                            match_name_similarity=top_sc,
                            candidate_entity_ids=json.dumps(cand_df["entity_id"].head(6).tolist()),
                        )

        results.append(rec)

    res_df = pd.DataFrame(results, index=st_df.index)
    out = pd.concat([st_df, res_df], axis=1)

    # Conservative 1-to-1 within-source injectivity guard (prevents homonym collisions like Sand Point Baraga vs Escanaba)
    single_entry_sources = {
        "uscg_historian_wayback",
        "uscg_cg232_gutenberg",
        "trinity_house",
        "irish_lights",
        "nlb_wayback",
        "maritime_nz",
    }
    linked_mask = out["entity_id"].notna() & out["source"].isin(single_entry_sources)
    for (src_k, eid_k), grp in out[linked_mask].groupby(["source", "entity_id"]):
        if len(grp) <= 1:
            continue
        same_region = grp["region_or_state"].nunique(dropna=False) == 1
        fl_vals = grp["year_first_lit"].dropna().astype(int).unique()
        disagree_year = len(fl_vals) > 1
        if same_region or disagree_year:
            idxs = grp.index
            out.loc[idxs, "candidate_entity_ids"] = json.dumps([eid_k])
            out.loc[idxs, "entity_id"] = None
            out.loc[idxs, "match_status"] = "ambiguous_same_source_collision"
            out.loc[idxs, "match_method"] = "quarantined_same_source_duplicate"
            out.loc[idxs, "pharos_name"] = None
            out.loc[idxs, "pharos_country"] = None
            out.loc[idxs, "pharos_p571"] = None

    out["pharos_p571"] = pd.array(out["pharos_p571"], dtype="Int16")
    return out


def build_entity_consensus(matched_df: pd.DataFrame, pg: pd.DataFrame) -> pd.DataFrame:
    """Reconcile multi-source chronicles per stable PharosGlobal entity_id + compute P571 audit."""
    linked = matched_df[matched_df["entity_id"].notna()].copy()
    if linked.empty:
        return pd.DataFrame()

    pg_map = pg.set_index("entity_id")[["name", "country", "lat", "lon", "p571", "cohort"]].to_dict("index")

    basis_rank = {
        "explicit_first_lit_field": 1,
        "structured_and_narrative_confirmed": 2,
        "explicit_first_lit_narrative_over_daymark": 2,
        "station_established_equals_current_tower_first_lit": 3,
        "explicit_first_lit_narrative": 3,
        "station_established_structured": 4,
        "original_tower_completed_narrative": 5,
        "structured_built_single_tower": 6,
    }

    rows: list[dict[str, Any]] = []
    for eid, grp in linked.groupby("entity_id", sort=True):
        pinfo = pg_map.get(eid, {})
        sources = sorted(grp["source"].unique().tolist())
        urls = sorted(grp["source_url"].dropna().unique().tolist())
        open_ok = bool(grp["open_redistribution_ok"].all())

        # 1. Reconcile year_first_lit (prefer highest-basis explicit lighting evidence; never average conflicts!)
        fl_sub = grp[grp["year_first_lit"].notna()].copy()
        year_first_lit = None
        fl_agreement = "missing"
        fl_sources = None
        ev_fl = None
        if len(fl_sub):
            fl_sub["_rank"] = fl_sub["first_lit_basis"].map(lambda b: basis_rank.get(b, 9))
            fl_sub = fl_sub.sort_values(["_rank", "year_first_lit"])
            yrs = sorted(fl_sub["year_first_lit"].astype(int).unique().tolist())
            # Prefer earliest explicit year if multiple sources disagree only because one describes a later rebuild
            best_row = fl_sub.iloc[0]
            # If another source has an earlier explicit/structured year by >=2 yrs and best_row is single-tower/built, prefer the earlier station-level source
            if len(yrs) > 1 and int(best_row["year_first_lit"]) > yrs[0]:
                earlier_rows = fl_sub[fl_sub["year_first_lit"].astype(int) == yrs[0]]
                if int(earlier_rows.iloc[0]["_rank"]) <= 4:
                    best_row = earlier_rows.iloc[0]
            year_first_lit = int(best_row["year_first_lit"])
            ev_fl = best_row["evidence_first_lit"]
            fl_sources = json.dumps(
                [{"source": r["source"], "year": int(r["year_first_lit"]), "basis": r["first_lit_basis"]} for _, r in fl_sub.iterrows()]
            )
            if len(fl_sub) == 1:
                fl_agreement = "single_source"
            elif len(yrs) == 1:
                fl_agreement = "exact_agree"
            elif yrs[-1] - yrs[0] <= 1:
                fl_agreement = "within_1yr"
            else:
                fl_agreement = "conflict_flagged"

        # 2. Union subsequent/rebuilt tower years strictly > year_first_lit + 1
        sub_yrs_set: set[int] = set()
        ev_sub = None
        for _, r in grp.iterrows():
            for y in json.loads(r["subsequent_tower_years"]):
                if year_first_lit is None or int(y) > year_first_lit + 1:
                    sub_yrs_set.add(int(y))
            if pd.notna(r["evidence_subsequent_tower"]) and not ev_sub:
                ev_sub = r["evidence_subsequent_tower"]
        sub_yrs = sorted(sub_yrs_set)
        latest_sub = sub_yrs[-1] if sub_yrs else None

        # 3. Reconcile Fresnel installation / conversion
        fr_sub = grp[grp["year_fresnel_first_installed"].notna()].copy()
        year_fr_first = None
        year_fr_upg = None
        fr_type = "none_stated"
        fr_order = None
        fr_agree = "missing"
        ev_fr = None
        co_new = False
        co_h = False
        co_rel = False
        co_fog = False
        co_fuel = False
        co_char = False
        pure_cand = False

        if len(fr_sub):
            fr_sub = fr_sub.sort_values("year_fresnel_first_installed")
            best_fr = fr_sub.iloc[0]
            year_fr_first = int(best_fr["year_fresnel_first_installed"])
            ev_fr = best_fr["evidence_fresnel"]
            fr_order = next((x for x in fr_sub["fresnel_order_first"] if pd.notna(x)), None)
            # Determine upgrade status using reconciled year_first_lit
            if year_first_lit is not None and year_fr_first > year_first_lit + 1:
                year_fr_upg = year_fr_first
                # Combine co-interventions across rows agreeing within +-1 yr of year_fr_first
                same_fr = fr_sub[fr_sub["year_fresnel_first_installed"].astype(int).sub(year_fr_first).abs() <= 1]
                co_new = bool(same_fr["co_new_tower_at_fresnel"].any()) or any(abs(sy - year_fr_first) <= 1 for sy in sub_yrs)
                co_h = bool(same_fr["co_height_change_at_fresnel"].any())
                co_rel = bool(same_fr["co_relocation_at_fresnel"].any())
                co_fog = bool(same_fr["co_fog_signal_at_fresnel"].any())
                co_fuel = bool(same_fr["co_fuel_change_at_fresnel"].any())
                co_char = bool(same_fr["co_characteristic_change_at_fresnel"].any())
                fr_type = "conversion_with_new_tower" if co_new else "conversion_existing_station"
                pure_cand = not any([co_new, co_h, co_rel, co_fog, co_fuel, co_char]) and bool(same_fr["pure_fresnel_conversion_candidate"].all())
            elif year_first_lit is not None and abs(year_fr_first - year_first_lit) <= 1:
                fr_type = "original_with_first_light"
                year_fr_upg = None
            else:
                fr_type = str(best_fr["fresnel_install_type"])
                year_fr_upg = int(best_fr["year_fresnel_upgrade"]) if pd.notna(best_fr["year_fresnel_upgrade"]) else None
                pure_cand = bool(best_fr["pure_fresnel_conversion_candidate"])

            fyrs = sorted(fr_sub["year_fresnel_first_installed"].astype(int).unique().tolist())
            if len(fr_sub) == 1:
                fr_agree = "single_source"
            elif len(fyrs) == 1:
                fr_agree = "exact_agree"
            elif fyrs[-1] - fyrs[0] <= 1:
                fr_agree = "within_1yr"
            else:
                fr_agree = "conflict_flagged"
        else:
            # Check undated Fresnel mention
            if (grp["fresnel_install_type"] != "none_stated").any():
                fr_type = str(grp[grp["fresnel_install_type"] != "none_stated"].iloc[0]["fresnel_install_type"])
                fr_order = next((x for x in grp["fresnel_order_first"] if pd.notna(x)), None)
                ev_fr = next((x for x in grp["evidence_fresnel"] if pd.notna(x)), None)

        # 4. P571 audit (Wikidata rebuilt-tower bias verification!)
        p571_raw = pinfo.get("p571")
        p571 = int(p571_raw) if pd.notna(p571_raw) else None
        p571_diff = (p571 - year_first_lit) if (p571 is not None and year_first_lit is not None) else None
        p571_eq_sub = bool(
            p571 is not None
            and year_first_lit is not None
            and p571 > year_first_lit + 1
            and any(abs(p571 - sy) <= 1 for sy in sub_yrs)
        )

        best_match_status = "matched_high" if (grp["match_status"] == "matched_high").any() else "matched_medium"

        rows.append(
            {
                "entity_id": eid,
                "pharos_name": pinfo.get("name"),
                "country": pinfo.get("country"),
                "pharos_cohort": pinfo.get("cohort"),
                "lat": pinfo.get("lat"),
                "lon": pinfo.get("lon"),
                "pharos_p571": p571,
                "n_chronicles": len(grp),
                "n_sources": len(sources),
                "sources_list": "|".join(sources),
                "best_match_status": best_match_status,
                "open_redistribution_ok": open_ok,
                "year_first_lit": year_first_lit,
                "year_first_lit_agreement": fl_agreement,
                "year_first_lit_sources": fl_sources,
                "evidence_first_lit": clip_evidence(ev_fl, 240),
                "year_subsequent_tower_latest": latest_sub,
                "subsequent_tower_years_all": json.dumps(sub_yrs),
                "has_subsequent_tower": len(sub_yrs) > 0,
                "evidence_subsequent_tower": clip_evidence(ev_sub, 240),
                "year_fresnel_first_installed": year_fr_first,
                "year_fresnel_upgrade": year_fr_upg,
                "fresnel_install_type": fr_type,
                "fresnel_order_first": fr_order,
                "fresnel_agreement": fr_agree,
                "evidence_fresnel": clip_evidence(ev_fr, 240),
                "co_new_tower_at_fresnel": co_new,
                "co_height_change_at_fresnel": co_h,
                "co_relocation_at_fresnel": co_rel,
                "co_fog_signal_at_fresnel": co_fog,
                "co_fuel_change_at_fresnel": co_fuel,
                "co_characteristic_change_at_fresnel": co_char,
                "pure_fresnel_conversion_candidate": pure_cand,
                "p571_minus_first_lit": p571_diff,
                "p571_later_than_first_lit": bool(p571_diff is not None and p571_diff > 1),
                "p571_equals_subsequent_tower": p571_eq_sub,
                "source_urls": json.dumps(urls),
            }
        )

    cons = pd.DataFrame(rows)
    for col in [
        "pharos_p571",
        "year_first_lit",
        "year_subsequent_tower_latest",
        "year_fresnel_first_installed",
        "year_fresnel_upgrade",
        "p571_minus_first_lit",
    ]:
        if col in cons.columns:
            cons[col] = pd.array(cons[col], dtype="Int16")
    return cons


def run_concordance() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    st_raw = pd.read_parquet(PROC_DIR / "stations_chronicles_raw.parquet")
    ev_raw = pd.read_parquet(PROC_DIR / "chronicle_events_raw.parquet")
    pg = pd.read_parquet(PHAROS_GLOBAL_PATH)

    matched = match_chronicles_to_pharos(st_raw, pg)

    # Propagate conservative entity_id + match_status to event-level table
    link_cols = matched[["chronicle_id", "entity_id", "match_status"]].drop_duplicates("chronicle_id")
    events = ev_raw.merge(link_cols, on="chronicle_id", how="left")

    from .semantics import reviewed
    matched, events = reviewed(matched, events)
    consensus = build_entity_consensus(matched, pg)

    matched.to_parquet(PROC_DIR / "stations_chronicles.parquet", index=False, compression="zstd")
    events.to_parquet(PROC_DIR / "chronicle_events.parquet", index=False, compression="zstd")
    consensus.to_parquet(PROC_DIR / "entity_chronology_consensus.parquet", index=False, compression="zstd")

    # Compute comprehensive audit metrics
    p571_comp = consensus[consensus["pharos_p571"].notna() & consensus["year_first_lit"].notna()]
    metrics: dict[str, Any] = {
        "total_chronicles": int(len(matched)),
        "total_events": int(len(events)),
        "unique_matched_entities": int(len(consensus)),
        "match_status_counts": matched["match_status"].value_counts().to_dict(),
        "match_method_counts": matched["match_method"].value_counts(dropna=True).to_dict(),
        "by_source": {},
        "event_type_counts": events["event_type"].value_counts().to_dict(),
        "fresnel_install_type_chronicles": matched["fresnel_install_type"].value_counts().to_dict(),
        "consensus_summary": {
            "entities_total": int(len(consensus)),
            "entities_with_first_lit": int(consensus["year_first_lit"].notna().sum()),
            "entities_with_subsequent_tower": int(consensus["has_subsequent_tower"].sum()),
            "entities_with_fresnel_dated": int(consensus["year_fresnel_first_installed"].notna().sum()),
            "entities_with_fresnel_upgrade": int(consensus["year_fresnel_upgrade"].notna().sum()),
            "entities_pure_fresnel_conversion_candidate": int(consensus["pure_fresnel_conversion_candidate"].sum()),
            "entities_fresnel_upgrade_with_new_tower": int((consensus["year_fresnel_upgrade"].notna() & consensus["co_new_tower_at_fresnel"]).sum()),
            "entities_fresnel_upgrade_with_fog_signal": int((consensus["year_fresnel_upgrade"].notna() & consensus["co_fog_signal_at_fresnel"]).sum()),
            "entities_fresnel_upgrade_with_height_change": int((consensus["year_fresnel_upgrade"].notna() & consensus["co_height_change_at_fresnel"]).sum()),
            "entities_fresnel_upgrade_with_fuel_change": int((consensus["year_fresnel_upgrade"].notna() & consensus["co_fuel_change_at_fresnel"]).sum()),
            "entities_fresnel_upgrade_with_relocation": int((consensus["year_fresnel_upgrade"].notna() & consensus["co_relocation_at_fresnel"]).sum()),
            "entities_multi_source": int((consensus["n_sources"] >= 2).sum()),
            "first_lit_agreement_counts": consensus["year_first_lit_agreement"].value_counts().to_dict(),
            "fresnel_agreement_counts": consensus["fresnel_agreement"].value_counts().to_dict(),
            "open_redistribution_ok_entities": int(consensus["open_redistribution_ok"].sum()),
        },
        "p571_bias_audit": {
            "compared_entities": int(len(p571_comp)),
            "p571_exact_equal_first_lit": int((p571_comp["p571_minus_first_lit"] == 0).sum()),
            "p571_later_by_gt_1yr": int((p571_comp["p571_minus_first_lit"] > 1).sum()),
            "p571_earlier_by_gt_1yr": int((p571_comp["p571_minus_first_lit"] < -1).sum()),
            "p571_later_rate_pct": round(100.0 * (p571_comp["p571_minus_first_lit"] > 1).mean(), 2) if len(p571_comp) else 0.0,
            "p571_equals_subsequent_tower": int(p571_comp["p571_equals_subsequent_tower"].sum()),
            "median_positive_shift_yr": float(p571_comp.loc[p571_comp["p571_minus_first_lit"] > 1, "p571_minus_first_lit"].median()) if (p571_comp["p571_minus_first_lit"] > 1).any() else 0.0,
            "max_positive_shift_yr": int(p571_comp["p571_minus_first_lit"].max()) if len(p571_comp) else 0,
        },
        "by_country_consensus": consensus.groupby("country").agg(
            entities=("entity_id", "count"),
            first_lit=("year_first_lit", lambda s: int(s.notna().sum())),
            subsequent_tower=("has_subsequent_tower", "sum"),
            fresnel_dated=("year_fresnel_first_installed", lambda s: int(s.notna().sum())),
            fresnel_upgrade=("year_fresnel_upgrade", lambda s: int(s.notna().sum())),
            pure_fresnel=("pure_fresnel_conversion_candidate", "sum"),
        ).to_dict("index"),
    }

    for src, g in matched.groupby("source"):
        metrics["by_source"][src] = {
            "chronicles": int(len(g)),
            "matched": int(g["entity_id"].notna().sum()),
            "matched_high": int((g["match_status"] == "matched_high").sum()),
            "matched_medium": int((g["match_status"] == "matched_medium").sum()),
            "ambiguous": int(g["match_status"].str.startswith("ambiguous").sum()),
            "unmatched": int((g["match_status"] == "unmatched").sum()),
            "with_first_lit": int(g["year_first_lit"].notna().sum()),
            "with_subsequent_tower": int(g["has_subsequent_tower"].sum()),
            "with_fresnel_dated": int(g["year_fresnel_first_installed"].notna().sum()),
            "with_fresnel_upgrade": int(g["year_fresnel_upgrade"].notna().sum()),
            "pure_fresnel_candidates": int(g["pure_fresnel_conversion_candidate"].sum()),
        }

    write_json_atomic(PROC_DIR / "chronicles_metrics.json", metrics)
    return matched, events, consensus, metrics


if __name__ == "__main__":
    matched, events, consensus, metrics = run_concordance()
    print(json.dumps(metrics["consensus_summary"], indent=2))
    print(json.dumps(metrics["p571_bias_audit"], indent=2))
