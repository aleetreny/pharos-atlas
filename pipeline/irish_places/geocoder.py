"""Conservative Irish maritime geocoder with Reference vs. Casualty separation and spatial uncertainty modeling.

Every input record receives:
  - Explicit `geocode_status` ('accepted' | 'rejected') and structured `rejection_reason`
  - Separate Reference Toponym fields (`ref_*`) and Casualty Position fields (`casualty_*`)
  - Explicit `spatial_relation`, `casualty_position_basis`, `position_equals_reference`
  - Physically grounded `uncertainty_radius_m` and `uncertainty_tier`
  - Full candidate audit trail (`candidates` list) with every considered gazetteer entry, county/coast checks, and ambiguity spread
"""

from __future__ import annotations

import json
import math
import re
from difflib import SequenceMatcher
from typing import Any

import numpy as np
import pandas as pd
import pyproj

from pipeline.irish_places.config import (
    ALL_IRISH_COUNTIES,
    COARSE_BARE_WATERBODIES,
    MAX_ACCEPTED_UNCERTAINTY_M,
    MAX_AMBIGUITY_CLUSTER_KM,
    MAX_SLASH_AGREEMENT_KM,
)
from pipeline.irish_places.gazetteer import (
    ORTHOGRAPHIC_STEM_EQUIVALENTS,
    IrelandCoastline,
    is_in_island_of_ireland_waters,
    normalize_toponym,
)
from pipeline.irish_places.parser import (
    GENERIC_SUBFEATURE_MODIFIERS,
    ParsedClause,
    ParsedLocation,
    parse_place_of_loss,
)

GEOD = pyproj.Geod(ellps="WGS84")

# Irish-language geographic cues used strictly to recognize bilingual slash pairs like "Carraig na Madraí / Dog Rock"
_IRISH_LANG_CUE_RE = re.compile(
    r"\b(?:carraig|carrig|tra|trá|inis|inish|ceann|cuan|loch|baile|dun|dún|rinn|oilean|oileán|poll|port|cnoc|sliabh|beann|gob|leac|bun|abhainn|na|an)\b",
    re.I,
)

# Structural sub-feature cues (e.g., pier, breakwater, fort, slip, coastguard station)
_SUBSTRUCTURE_CUE_RE = re.compile(
    r"\b(?:pier|quay|wharf|jetty|breakwater|basin|dock|slip|slipway|wall|fort|castle|tower|"
    r"lighthouse|lightship|light\s+vessel|beacon|buoy|coastguard|watch\s*house|custom\s*house|"
    r"beach|strand|rocks?|reef|ledge|spit|shoals?|entrance|mouth|harbou?r|roads?|anchorage|creek|channel)\b",
    re.I,
)

# Suffixes that can be safely stripped to match a named coastal feature (NEVER stripped down to a bare county!)
_STRIP_STRUCT_SUFFIX_RE = re.compile(
    r"\s+(?:harbor|harbour|pier|quay|wharf|jetty|breakwater|fort|castle|station|coastguard\s+station|"
    r"watch\s+house|beach|strand|cliff|cliffs|rocks?|reef|reefs|point\s+fort|lighthouse|lightship|light\s+vessel|light|buoy|beacon|roads|roadstead|sound|channel|town|village)$",
    re.I,
)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def project_geodesic(lat: float, lon: float, bearing_deg: float, distance_m: float) -> tuple[float, float]:
    lon2, lat2, _ = GEOD.fwd(lon, lat, bearing_deg, distance_m)
    return round(float(lat2), 6), round(float(lon2), 6)


def _uncertainty_tier(u_m: float) -> str:
    if u_m <= 2000.0:
        return "high_precision_lt2km"
    if u_m <= 5000.0:
        return "moderate_local_2_5km"
    if u_m <= MAX_ACCEPTED_UNCERTAINTY_M:
        return "coarse_coastal_5_12km"
    return "exceeds_limit_gt12.5km"


class IrishMaritimeGeocoder:
    """Deterministic, conservative geocoder backed by the local open IE/NI maritime gazetteer + GSHHG coastline."""

    def __init__(self, gazetteer_df: pd.DataFrame, coast: IrelandCoastline) -> None:
        self.coast = coast
        self.by_norm_coastal: dict[str, list[dict[str, Any]]] = {}
        self.by_norm_inland: dict[str, list[dict[str, Any]]] = {}
        self.by_gid: dict[str, dict[str, Any]] = {}

        for row in gazetteer_df.to_dict(orient="records"):
            nm = str(row["norm_name"])
            if not nm:
                continue
            row["valid_county_set"] = frozenset(c for c in str(row.get("valid_counties") or "").split("|") if c)
            if row["gazetteer_id"] not in self.by_gid:
                self.by_gid[row["gazetteer_id"]] = row
            if bool(row["is_coastal_eligible"]):
                self.by_norm_coastal.setdefault(nm, []).append(row)
                # Also index without leading "the " for marine features ("The Maidens" -> "maidens", "The Bull Rock" -> "bull rock", "The Skerries" -> "skerries")
                if nm.startswith("the ") and len(nm) > 7:
                    bare = nm[4:]
                    self.by_norm_coastal.setdefault(bare, []).append(row)
            else:
                self.by_norm_inland.setdefault(nm, []).append(row)

    def _lookup_coastal_raw(
        self,
        phrase_raw: str,
        prefer_lighthouse: bool = False,
    ) -> tuple[list[dict[str, Any]], str, str, bool]:
        """Look up coastal candidates for a single normalized phrase.
        Returns (candidates, matched_key, variant_type, found_inland_only).
        """
        q = normalize_toponym(phrase_raw)
        if not q or len(q) < 3 or q in ALL_IRISH_COUNTIES:
            return [], q, "none", False

        # 1. Exact coastal lookup
        hits = self.by_norm_coastal.get(q)
        if hits:
            return list(hits), q, "exact", False

        # 2. Explicit historical Irish orthographic / lightship equivalent map
        if q in ORTHOGRAPHIC_STEM_EQUIVALENTS:
            mapped = ORTHOGRAPHIC_STEM_EQUIVALENTS[q]
            hits = self.by_norm_coastal.get(mapped)
            if hits:
                return list(hits), mapped, "historical_orthography_map", False

        # 3. Clean singular/plural maritime generic normalization (rock<->rocks, bank<->banks, island<->islands, shoal<->shoals, sand<->sands)
        morph_variants: list[tuple[str, str]] = []
        if q.startswith("the "):
            morph_variants.append((q[4:], "article_strip"))
        else:
            morph_variants.append((f"the {q}", "article_add"))
        for sing, plur in [("rock", "rocks"), ("bank", "banks"), ("island", "islands"), ("shoal", "shoals"), ("sand", "sands"), ("head", "heads"), ("point", "points")]:
            if q.endswith(f" {plur}"):
                morph_variants.append((q[: -len(plur)] + sing, "morph_singular"))
            elif q.endswith(f" {sing}"):
                morph_variants.append((q[: -len(sing)] + plur, "morph_plural"))
        # Handle "X bay" <-> "X" only for compound-space fixes ("broad haven" vs "broadhaven", "clogher head" vs "clogherhead")
        nospace = q.replace(" ", "")
        if nospace != q and len(nospace) >= 6:
            morph_variants.append((nospace, "compound_join"))
        if q.endswith(" harbor"):
            # Try "<X> bay" only if "<X> harbor" wasn't found? No! Harbor != Bay unless same name; handle harbor-suffix strip below!
            pass

        for mv, vtype in morph_variants:
            if mv in ALL_IRISH_COUNTIES:
                continue
            hits = self.by_norm_coastal.get(mv)
            if hits:
                return list(hits), mv, vtype, False
            if mv in ORTHOGRAPHIC_STEM_EQUIVALENTS:
                mapped = ORTHOGRAPHIC_STEM_EQUIVALENTS[mv]
                hits = self.by_norm_coastal.get(mapped)
                if hits:
                    return list(hits), mapped, f"{vtype}+orthography", False

        # 4. Explicit "<X> bar" -> ONLY match hydrographic "<X> harbor" / "<X> harbor entrance" (NEVER bare county or inland town PPL!)
        if q.endswith(" bar"):
            stem = q[:-4].strip()
            if stem and len(stem) >= 4:
                for hydro_cand in (f"{stem} harbor entrance", f"{stem} harbor"):
                    hits = [
                        r for r in self.by_norm_coastal.get(hydro_cand, [])
                        if r["feature_code"] in ("BAR", "ENTR", "HBR", "ESTY", "BAY") and float(r["feature_extent_m"]) <= 7500.0
                    ]
                    if hits:
                        return hits, hydro_cand, "harbour_mouth_bar_proxy", False

        # 5. Strip explicit human-structure / coastal-part suffix ("Arklow Harbor" -> "Arklow", "Knockalla Point Fort" -> "Knockalla Point", "Kilronan Pier" -> "Kilronan")
        # STRICT GUARD 1: NEVER strip down to a bare Irish county name!
        # STRICT GUARD 2: NEVER strip "lighthouse"/"lightship"/"light"/"buoy"/"beacon" down to a PPL town (lighthouses sit on outer rocks/headlands/bars, not town centers)!
        # STRICT GUARD 3: A "lightship"/"light vessel" query must NEVER resolve to an on-land shore light!
        m_suf = _STRIP_STRUCT_SUFFIX_RE.search(q)
        if m_suf:
            suffix_txt = m_suf.group(0).strip().lower()
            is_lightship_suffix = bool(re.fullmatch(r"(?:lightship|light\s+vessel)", suffix_txt))
            is_nav_aid_suffix = bool(re.fullmatch(r"(?:lighthouse|lightship|light\s+vessel|light|buoy|beacon)", suffix_txt))
            stem = q[: m_suf.start()].strip()
            if stem and len(stem) >= 4 and stem not in ALL_IRISH_COUNTIES and stem not in COARSE_BARE_WATERBODIES:
                # If query ended in lighthouse/lightship/light, first check "<stem> lighthouse" or "<stem> light"
                if prefer_lighthouse or is_nav_aid_suffix:
                    lh_cands = (f"{stem} light vessel", f"{stem} light vessel historical") if is_lightship_suffix else (f"{stem} lighthouse", f"{stem} light", f"{stem} light vessel")
                    for lh_cand in lh_cands:
                        hits = self.by_norm_coastal.get(lh_cand)
                        if hits:
                            if is_lightship_suffix:
                                hits = [r for r in hits if not bool(r["on_land_gshhg"])]
                            if hits:
                                return list(hits), lh_cand, "lighthouse_suffix_norm", False
                hits = self.by_norm_coastal.get(stem)
                if not hits and stem in ORTHOGRAPHIC_STEM_EQUIVALENTS:
                    hits = self.by_norm_coastal.get(ORTHOGRAPHIC_STEM_EQUIVALENTS[stem])
                if hits:
                    if is_lightship_suffix:
                        compact = [r for r in hits if not bool(r["on_land_gshhg"]) and r["feature_code"] in {"BNK", "SHOL", "RK", "RKS", "BCN", "LTHSE"} and float(r["feature_extent_m"]) <= 11500.0]
                    elif is_nav_aid_suffix:
                        # Only allow stripping lighthouse/buoy onto rocks/headlands/islands/banks/bars (NEVER PPL towns!)
                        allowed_aid_hosts = {"RK", "RKS", "RF", "RFS", "CAPE", "HDLD", "PT", "PTS", "ISL", "ISLT", "BNK", "SHOL", "BAR", "ENTR", "LTHSE", "BCN"}
                        compact = [r for r in hits if r["feature_code"] in allowed_aid_hosts and float(r["feature_extent_m"]) <= 7500.0]
                    else:
                        # Only allow subfeature strip onto compact localized features (extent <= 5000 m), NOT huge bays!
                        compact = [r for r in hits if float(r["feature_extent_m"]) <= 5000.0]
                    if compact:
                        return compact, stem, "subfeature_parent_strip", False

        # 6. Check if the exact phrase exists ONLY inland (for transparent inland_feature_rejected reason!)
        if q in self.by_norm_inland:
            return [], q, "inland_only", True

        return [], q, "none", False

    def _cluster_and_pick(
        self,
        candidates: list[dict[str, Any]],
        prefer_lighthouse: bool,
        query_norm: str,
    ) -> tuple[dict[str, Any] | None, list[dict[str, Any]], float, bool]:
        """Deduplicate by gazetteer_id, cluster spatially (<= 3.0 km), and detect ambiguity.
        Returns (chosen_candidate_or_None, scored_candidates, max_cluster_spread_km, is_ambiguous).
        """
        if not candidates:
            return None, [], 0.0, False

        # Deduplicate by gazetteer_id keeping highest priority entry
        by_id: dict[str, dict[str, Any]] = {}
        for c in candidates:
            gid = c["gazetteer_id"]
            if gid not in by_id or c["priority"] > by_id[gid]["priority"]:
                by_id[gid] = c
        uniq = list(by_id.values())

        # Score candidates deterministically by maritime relevance + query-cue alignment
        wants_bay = bool(re.search(r"\b(?:bay|lough|haven|estuary)\b", query_norm))
        wants_hbr = bool(re.search(r"\b(?:harbor|port|pier|quay|dock|bar|entrance)\b", query_norm))
        wants_rock_pt = bool(re.search(r"\b(?:rock|rocks|reef|point|head|cape|island|islands|bank|shoal|spit)\b", query_norm))

        def _score(r: dict[str, Any]) -> tuple[float, int, int]:
            sc = float(r["priority"])
            fc = r["feature_code"]
            if prefer_lighthouse and fc in ("LTHSE", "BCN"):
                sc += 25.0
            elif not prefer_lighthouse and r["source"] == "nga_pub114_lights" and fc in ("LTHSE", "BCN"):
                # Don't let an NGA lighthouse silently override a GeoNames rock/headland/town unless lighthouse was mentioned
                sc -= 12.0
            if wants_bay and fc in ("BAY", "INLT", "ESTY", "HBR"):
                sc += 12.0
            if wants_hbr and fc in ("HBR", "PRT", "BAR", "ENTR", "PIER", "DOCK", "DCKY"):
                sc += 12.0
            if wants_rock_pt and fc in ("RK", "RKS", "RF", "CAPE", "HDLD", "PT", "ISL", "ISLS", "BNK", "SHOL", "FLTT"):
                sc += 10.0
            if r["source"].startswith("geonames_maritime_gazetteer") and not r["source"].endswith("_alt"):
                sc += 4.0
            return (sc, int(r["population"]), -float(r["dist_to_ocean_coast_km"]))

        uniq.sort(key=_score, reverse=True)
        top = uniq[0]

        # Compute max pairwise distance from top candidate to all other candidates
        dists_from_top = [haversine_km(top["lat"], top["lon"], c["lat"], c["lon"]) for c in uniq]
        max_spread_km = max(dists_from_top) if dists_from_top else 0.0

        # Check if ALL candidates belong to one physical feature site:
        # Normally <= MAX_AMBIGUITY_CLUSTER_KM (3.0 km), OR for a large single named bank/bay/island sharing the same county
        # (e.g. Kish Bank BNK centroid vs Kish Bank LTHSE at north end of the same 11 km bank in Co Dublin!),
        # within 1.25 * max_extent_km of the feature itself!
        far_candidates = []
        for c, d in zip(uniq, dists_from_top):
            same_county = bool(top["valid_county_set"] & c["valid_county_set"])
            same_feature_tol_km = max(
                MAX_AMBIGUITY_CLUSTER_KM,
                1.25 * max(float(top["feature_extent_m"]), float(c["feature_extent_m"])) / 1000.0 if same_county else MAX_AMBIGUITY_CLUSTER_KM,
            )
            # Only allow the extended tolerance for genuinely extended marine features (BNK/SHOL/BAY/HBR/ISL/ISLS/INLT/ESTY/LTHSE/BCN),
            # NEVER for two separate PPL villages in the same county (like Kilmore village vs Kilmore Quay or Ballina vs Ballina Mayo)!
            is_extended_marine_pair = same_county and (
                {top["feature_code"], c["feature_code"]} <= {"BNK", "SHOL", "LTHSE", "BCN", "BAY", "HBR", "INLT", "ESTY", "ISL", "ISLS", "RK", "RKS", "CAPE", "PT"}
                and max(float(top["feature_extent_m"]), float(c["feature_extent_m"])) >= 3500.0
            )
            tol_km = same_feature_tol_km if is_extended_marine_pair else MAX_AMBIGUITY_CLUSTER_KM
            if d > tol_km:
                far_candidates.append(c)

        if far_candidates:
            # Genuine multi-site spatial ambiguity (e.g. Blackrock Dublin vs Cork vs Louth; Greencastle Donegal vs Down)
            return None, uniq, round(max_spread_km, 3), True

        return top, uniq, round(max_spread_km, 3), False

    def _resolve_clause(self, clause: ParsedClause) -> dict[str, Any]:
        """Resolve a single parsed clause to either a validated reference candidate or a structured rejection."""
        if clause.pre_rejection_reason:
            return {
                "ok": False,
                "rejection_reason": clause.pre_rejection_reason,
                "candidates_log": [],
                "clause": clause,
            }

        seg_results: list[dict[str, Any]] = []
        all_candidates_log: list[dict[str, Any]] = []
        any_inland_only = False
        any_county_mismatch = False

        for seg_raw in clause.place_segments:
            cands, matched_key, vtype, inland_only = self._lookup_coastal_raw(
                seg_raw, prefer_lighthouse=clause.has_lighthouse_cue
            )
            if inland_only:
                any_inland_only = True
            cands_before_county = list(cands)
            county_filtered_out = False
            if cands and clause.county_hints:
                req_counties = set(clause.county_hints)
                cands_co = [c for c in cands if c["valid_county_set"] & req_counties]
                if cands_co:
                    cands = cands_co
                else:
                    county_filtered_out = True
                    any_county_mismatch = True
                    cands = []

            for c in (cands if cands else cands_before_county[:5]):
                all_candidates_log.append({
                    "segment_raw": seg_raw,
                    "matched_key": matched_key,
                    "variant_type": vtype,
                    "gazetteer_id": c["gazetteer_id"],
                    "gazetteer_name": c["name"],
                    "source": c["source"],
                    "license": c["license"],
                    "feature_code": c["feature_code"],
                    "county_effective": c["county_effective"],
                    "valid_counties": c["valid_counties"],
                    "lat": c["lat"],
                    "lon": c["lon"],
                    "dist_to_ocean_coast_km": c["dist_to_ocean_coast_km"],
                    "feature_extent_m": c["feature_extent_m"],
                    "passed_county_filter": not county_filtered_out,
                })

            seg_results.append({
                "seg_raw": seg_raw,
                "seg_norm": normalize_toponym(seg_raw),
                "matched_key": matched_key,
                "variant_type": vtype,
                "candidates": cands,
                "had_pre_county_hits": len(cands_before_county) > 0,
                "county_filtered_out": county_filtered_out,
                "inland_only": inland_only,
            })

        # Separate resolved vs unresolved segments
        resolved_segs = [s for s in seg_results if s["candidates"]]
        unresolved_segs = [s for s in seg_results if not s["candidates"]]

        if not resolved_segs:
            if any(s["seg_norm"] in COARSE_BARE_WATERBODIES for s in seg_results):
                rej = "coarse_broad_waterbody_or_river"
            elif any_county_mismatch:
                rej = "county_or_context_mismatch"
            elif any_inland_only:
                rej = "inland_feature_rejected"
            else:
                rej = "unmatched_in_gazetteer"
            return {"ok": False, "rejection_reason": rej, "candidates_log": all_candidates_log, "clause": clause}

        # Step 1: Resolve unambiguous parent anchors first (useful to disambiguate multi-site child segments like "Haulbowline" in "Carlingford Lough" or "Blackrock Lighthouse" in "Sligo Bay")
        resolved_clusters: list[dict[str, Any]] = []
        for s in resolved_segs:
            chosen, uniq, spread_km, is_ambig = self._cluster_and_pick(
                s["candidates"], prefer_lighthouse=clause.has_lighthouse_cue, query_norm=s["seg_norm"]
            )
            resolved_clusters.append({
                **s,
                "chosen": chosen,
                "uniq": uniq,
                "spread_km": spread_km,
                "is_ambig": is_ambig,
            })

        # Use any unambiguous segment as a spatial context anchor to disambiguate ambiguous sibling segments
        unambig_anchors = [r for r in resolved_clusters if not r["is_ambig"] and r["chosen"] is not None]
        if unambig_anchors:
            for r in resolved_clusters:
                if r["is_ambig"]:
                    # Try filtering ambiguous segment candidates to those spatially consistent with an unambiguous parent/sibling anchor
                    best_anchor = max(unambig_anchors, key=lambda x: float(x["chosen"]["feature_extent_m"]))
                    anch = best_anchor["chosen"]
                    max_dist_km = max(20.0, 1.8 * float(anch["feature_extent_m"]) / 1000.0)
                    near_cands = [
                        c for c in r["candidates"]
                        if haversine_km(c["lat"], c["lon"], anch["lat"], anch["lon"]) <= max_dist_km
                    ]
                    if near_cands:
                        chosen, uniq, spread_km, is_ambig = self._cluster_and_pick(
                            near_cands, prefer_lighthouse=clause.has_lighthouse_cue, query_norm=r["seg_norm"]
                        )
                        r["chosen"] = chosen
                        r["uniq"] = uniq
                        r["spread_km"] = spread_km
                        r["is_ambig"] = is_ambig
                        r["disambiguated_by_anchor"] = anch["name"]

        # Re-check surviving unambiguous segments
        valid_resolved = [r for r in resolved_clusters if not r["is_ambig"] and r["chosen"] is not None]
        if not valid_resolved:
            return {
                "ok": False,
                "rejection_reason": "ambiguous_multiple_candidates",
                "candidates_log": all_candidates_log,
                "ambiguity_spread_km": max((r["spread_km"] for r in resolved_clusters), default=0.0),
                "clause": clause,
            }

        # Verify spatial consistency across ALL resolved segments in the same comma-clause!
        # E.g. "Dublin, River Liffey, N Bull" -> all within ~5 km; if two resolved segments disagree by > max(25 km, 2*max_extent), reject!
        if len(valid_resolved) >= 2:
            # Pick most specific (smallest extent) and check distance to every other resolved segment
            valid_resolved.sort(key=lambda r: (float(r["chosen"]["feature_extent_m"]), -float(r["chosen"]["priority"])))
            primary = valid_resolved[0]
            for other in valid_resolved[1:]:
                d_pair = haversine_km(
                    primary["chosen"]["lat"], primary["chosen"]["lon"],
                    other["chosen"]["lat"], other["chosen"]["lon"],
                )
                allow_km = max(22.0, 1.8 * max(float(primary["chosen"]["feature_extent_m"]), float(other["chosen"]["feature_extent_m"])) / 1000.0)
                if d_pair > allow_km:
                    return {
                        "ok": False,
                        "rejection_reason": "county_or_context_mismatch",
                        "candidates_log": all_candidates_log,
                        "context_conflict_km": round(d_pair, 2),
                        "clause": clause,
                    }
        else:
            primary = valid_resolved[0]

        chosen = primary["chosen"]
        ref_extent_m = float(chosen["feature_extent_m"])

        # STRICT ANTI-FALLBACK CHECK when an unresolved named segment exists alongside a resolved segment!
        subfeature_downgrade = False
        if unresolved_segs:
            # First check if any unresolved segment failed specifically due to county mismatch (e.g. "Dundalk, N Bull" where N Bull failed Louth!)
            if any(u["county_filtered_out"] for u in unresolved_segs):
                return {
                    "ok": False,
                    "rejection_reason": "county_or_context_mismatch",
                    "candidates_log": all_candidates_log,
                    "clause": clause,
                }
            # Never fall back from an unrecognized named micro-toponym onto a broad bay/estuary/lough (> 4,000 m)!
            if ref_extent_m > 4000.0:
                return {
                    "ok": False,
                    "rejection_reason": "unmatched_in_gazetteer",
                    "candidates_log": all_candidates_log,
                    "clause": clause,
                }
            # Allow anchoring to a compact harbour/town/island (<= 3,500 m) ONLY if EVERY unresolved segment has a clear sub-structure cue
            # (e.g., "Millrace breakwater", "Alexandra Basin", "Coastguard Station", "E Pier")
            if ref_extent_m <= 3500.0 and all(_SUBSTRUCTURE_CUE_RE.search(u["seg_raw"]) for u in unresolved_segs):
                subfeature_downgrade = True
            else:
                # Unrecognized named proper toponym (e.g. "Trawaginnaun", "Rostoonstown") -> DO NOT silently snap to a neighbouring town!
                return {
                    "ok": False,
                    "rejection_reason": "unmatched_in_gazetteer",
                    "candidates_log": all_candidates_log,
                    "clause": clause,
                }

        # Check bare coarse regional waterbody / river rejection!
        if chosen["norm_name"] in COARSE_BARE_WATERBODIES or ref_extent_m > MAX_ACCEPTED_UNCERTAINTY_M:
            return {
                "ok": False,
                "rejection_reason": "coarse_broad_waterbody_or_river",
                "candidates_log": all_candidates_log,
                "rejected_candidate": chosen,
                "clause": clause,
            }

        # Determine final spatial relation
        spatial_rel = clause.spatial_relation
        if primary["variant_type"] == "harbour_mouth_bar_proxy":
            spatial_rel = "harbour_entrance_or_bar"
        elif (primary["variant_type"] == "subfeature_parent_strip" or subfeature_downgrade or clause.generic_modifiers) and spatial_rel == "at_or_on_feature":
            if any(m in ("bar", "entrance", "entrance to", "mouth", "mouth of", "harbor entrance", "west entrance", "east entrance", "north entrance", "south entrance") for m in clause.generic_modifiers):
                spatial_rel = "harbour_entrance_or_bar"
            else:
                spatial_rel = "subfeature_of_reference"

        return {
            "ok": True,
            "chosen": chosen,
            "ref_toponym_raw": primary["seg_raw"],
            "ref_toponym_norm": primary["seg_norm"],
            "match_variant_type": primary["variant_type"],
            "spatial_relation": spatial_rel,
            "cluster_candidate_count": len(primary["uniq"]),
            "cluster_spread_km": primary["spread_km"],
            "disambiguated_by_anchor": primary.get("disambiguated_by_anchor"),
            "candidates_log": all_candidates_log,
            "clause": clause,
        }

    def geocode_one(self, record_uid: str, raw_location: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Conservatively geocode one `location_desc` (`Place of Loss`) string.
        Returns (result_row, candidate_audit_rows).
        """
        parsed: ParsedLocation = parse_place_of_loss(raw_location)
        cand_rows_out: list[dict[str, Any]] = []

        def _make_reject(reason: str, extra: dict[str, Any] | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
            row: dict[str, Any] = {
                "record_uid": record_uid,
                "location_desc_raw": raw_location,
                "geocode_status": "rejected",
                "rejection_reason": reason,
                "is_slash_multi": parsed.is_slash_multi,
                "parsed_counties": "|".join(sorted({c for cl in parsed.clauses for c in cl.county_hints})) if parsed.clauses else "",
                "parsed_segments": " | ".join(s for cl in parsed.clauses for s in cl.place_segments) if parsed.clauses else "",
                "ref_toponym_raw": None,
                "ref_toponym_norm": None,
                "ref_gazetteer_id": None,
                "ref_gazetteer_source": None,
                "ref_gazetteer_license": None,
                "ref_gazetteer_name": None,
                "ref_feature_class": None,
                "ref_feature_code": None,
                "ref_county": None,
                "ref_lat": np.nan,
                "ref_lon": np.nan,
                "ref_on_land_gshhg": None,
                "ref_dist_to_ocean_coast_km": np.nan,
                "ref_feature_extent_m": np.nan,
                "match_variant_type": None,
                "spatial_relation": parsed.clauses[0].spatial_relation if len(parsed.clauses) == 1 else None,
                "offset_distance_min_m": parsed.clauses[0].offset_distance_min_m if len(parsed.clauses) == 1 else np.nan,
                "offset_distance_max_m": parsed.clauses[0].offset_distance_max_m if len(parsed.clauses) == 1 else np.nan,
                "offset_distance_mid_m": parsed.clauses[0].offset_distance_mid_m if len(parsed.clauses) == 1 else np.nan,
                "offset_unit_raw": parsed.clauses[0].offset_unit_raw if len(parsed.clauses) == 1 else None,
                "offset_bearing_raw": parsed.clauses[0].offset_bearing_raw if len(parsed.clauses) == 1 else None,
                "offset_bearing_deg": parsed.clauses[0].offset_bearing_deg if len(parsed.clauses) == 1 else np.nan,
                "offset_bearing_half_arc_deg": parsed.clauses[0].offset_bearing_half_arc_deg if len(parsed.clauses) == 1 else np.nan,
                "casualty_position_basis": None,
                "position_equals_reference": None,
                "casualty_lat": np.nan,
                "casualty_lon": np.nan,
                "casualty_on_land_gshhg": None,
                "casualty_dist_to_ocean_coast_km": np.nan,
                "uncertainty_ref_m": np.nan,
                "uncertainty_relation_m": np.nan,
                "uncertainty_slash_m": np.nan,
                "uncertainty_radius_m": np.nan,
                "uncertainty_tier": None,
                "candidate_count": len(cand_rows_out),
                "slash_spread_km": np.nan,
                "evidence_json": json.dumps({
                    "parser_notes": parsed.evidence_notes,
                    "clause_notes": [cl.evidence_notes for cl in parsed.clauses],
                    **(extra or {}),
                }, ensure_ascii=False),
            }
            return row, cand_rows_out

        # Global pre-rejection
        if parsed.pre_rejection_reason:
            return _make_reject(parsed.pre_rejection_reason)

        # Resolve each clause
        clause_res = [self._resolve_clause(cl) for cl in parsed.clauses]
        for idx, cr in enumerate(clause_res):
            for c in cr["candidates_log"]:
                cand_rows_out.append({
                    "record_uid": record_uid,
                    "clause_idx": idx,
                    "clause_ok": cr["ok"],
                    "clause_rejection_reason": cr.get("rejection_reason"),
                    **c,
                })

        ok_clauses = [cr for cr in clause_res if cr["ok"]]
        fail_clauses = [cr for cr in clause_res if not cr["ok"]]

        if not ok_clauses:
            # Prefer specific diagnostic rejection reason over generic unmatched
            priority_rej = [
                "offshore_distance_exceeds_limit",
                "voyage_or_route_not_loss_site",
                "refuge_port_or_at_sea",
                "source_uncertainty_marker",
                "non_irish_or_distant_location",
                "coarse_sea_or_national_coast",
                "county_or_county_homonym_only",
                "coarse_broad_waterbody_or_river",
                "ambiguous_multiple_candidates",
                "county_or_context_mismatch",
                "inland_feature_rejected",
                "unmatched_in_gazetteer",
                "unknown_or_missing_location",
            ]
            fail_reasons = [f["rejection_reason"] for f in fail_clauses]
            chosen_rej = next((r for r in priority_rej if r in fail_reasons), fail_reasons[0])
            return _make_reject(chosen_rej, {"clause_rejections": fail_reasons})

        # Handle multi-slash agreement / conflict validation
        slash_spread_km = 0.0
        if parsed.is_slash_multi:
            if len(ok_clauses) >= 2:
                # Compute max pairwise distance across all resolved slash clauses
                max_d = 0.0
                for i in range(len(ok_clauses)):
                    for j in range(i + 1, len(ok_clauses)):
                        d_ij = haversine_km(
                            ok_clauses[i]["chosen"]["lat"], ok_clauses[i]["chosen"]["lon"],
                            ok_clauses[j]["chosen"]["lat"], ok_clauses[j]["chosen"]["lon"],
                        )
                        max_d = max(max_d, d_ij)
                slash_spread_km = round(max_d, 3)
                if slash_spread_km > MAX_SLASH_AGREEMENT_KM:
                    return _make_reject(
                        "conflicting_alternative_locations",
                        {
                            "slash_spread_km": slash_spread_km,
                            "slash_places": [
                                {"raw": oc["ref_toponym_raw"], "gaz": oc["chosen"]["name"], "lat": oc["chosen"]["lat"], "lon": oc["chosen"]["lon"]}
                                for oc in ok_clauses
                            ],
                        },
                    )
                # Clauses agree spatially (<= 5 km) -> pick the most specific clause
                winner = min(ok_clauses, key=lambda oc: (float(oc["chosen"]["feature_extent_m"]), -float(oc["chosen"]["priority"])))
            else:
                # Exactly 1 slash clause resolved and >=1 failed: accept ONLY if every failed clause is clearly a spelling variant,
                # Irish-language parallel, or generic sub-modifier (NOT a distinct unresolved place name!).
                winner = ok_clauses[0]
                w_norm = winner["ref_toponym_norm"]
                w_gaz_norm = normalize_toponym(winner["chosen"]["name"])
                for fc in fail_clauses:
                    fc_cl: ParsedClause = fc["clause"]
                    fc_norm = normalize_toponym(fc_cl.cleaned_clause)
                    # Check if failed clause was a conflicting county or broad waterbody far away
                    if fc["rejection_reason"] in ("county_or_context_mismatch", "coarse_broad_waterbody_or_river"):
                        # If coarse_broad_waterbody_or_river is actually the parent bay of winner (e.g. "Limerick Harbour/Shannon Estuary"), check distance!
                        rej_c = fc.get("rejected_candidate")
                        if rej_c is not None:
                            d_parent = haversine_km(winner["chosen"]["lat"], winner["chosen"]["lon"], rej_c["lat"], rej_c["lon"])
                            if d_parent <= max(15.0, float(rej_c["feature_extent_m"]) / 1000.0):
                                continue
                        return _make_reject("conflicting_alternative_locations", {"failed_slash_reason": fc["rejection_reason"], "failed_slash_text": fc_cl.raw_clause})
                    # Check if it's a pure generic modifier ("S Shoals", "entrance", "off")
                    if fc_norm in GENERIC_SUBFEATURE_MODIFIERS or re.fullmatch(r"(?:[nsew]\s+)?(?:shoals?|rocks?|reef|pier|entrance|bar|off|near)", fc_norm):
                        continue
                    # Check high orthographic similarity (spelling variant like "Rossbeigh" vs "Rossbehy", "Poor Head" vs "Power Head")
                    sim1 = SequenceMatcher(None, w_norm, fc_norm).ratio()
                    sim2 = SequenceMatcher(None, w_gaz_norm, fc_norm).ratio()
                    if max(sim1, sim2) >= 0.72:
                        continue
                    # Check Irish-language parallel (e.g., "Carraig na Madraí / Dog Rock, Bere Island")
                    if _IRISH_LANG_CUE_RE.search(fc_cl.raw_clause):
                        continue
                    # Otherwise cannot confirm co-location -> reject conservatively!
                    return _make_reject(
                        "conflicting_alternative_locations",
                        {"unresolved_slash_clause": fc_cl.raw_clause, "resolved_clause": winner["ref_toponym_raw"]},
                    )
        else:
            winner = ok_clauses[0]

        chosen = winner["chosen"]
        cl: ParsedClause = winner["clause"]
        ref_lat = float(chosen["lat"])
        ref_lon = float(chosen["lon"])
        ref_extent_m = float(chosen["feature_extent_m"])
        spatial_rel = winner["spatial_relation"]

        # Compute Casualty Position (distinct from Reference Toponym!) and Physical Uncertainty Model
        u_slash_m = round(0.5 * slash_spread_km * 1000.0, 1) if slash_spread_km > 0 else 0.0
        u_rel_m = 0.0
        cas_lat, cas_lon = ref_lat, ref_lon
        cas_on_land = bool(chosen["on_land_gshhg"])
        cas_dist_coast_km = float(chosen["dist_to_ocean_coast_km"])
        pos_basis = "reference_feature_centroid"
        pos_eq_ref = True

        # Guard directed_distance_offset projection against projecting from a NON-anchor segment!
        # E.g. "Ben Head, near, 4 miles S of Drogheda Bar": offset_anchor_raw="Drogheda Bar", chosen="Benhead" -> DO NOT project 4 miles S from Benhead!
        # E.g. "Dundalk, 0.75 mile WNW of the middle buoy": offset_anchor_raw="the middle buoy" (unresolved!), chosen="Dundalk" -> DO NOT project from Dundalk!
        if spatial_rel == "directed_distance_offset" and cl.offset_anchor_raw:
            anch_norm = normalize_toponym(re.sub(r"^(?:the)\s+", "", cl.offset_anchor_raw, flags=re.I))
            chosen_norms = {
                winner["ref_toponym_norm"],
                normalize_toponym(chosen["name"]),
                normalize_toponym(re.sub(r"^(?:the)\s+", "", chosen["name"], flags=re.I)),
            }
            anchor_matches_chosen = bool(
                anch_norm in chosen_norms
                or any(anch_norm and (anch_norm in cn or cn in anch_norm) for cn in chosen_norms if len(cn) >= 4)
            )
            if not anchor_matches_chosen:
                # Check if the explicit offset_anchor_raw itself was a DIFFERENT resolved segment (like "Drogheda Bar" in "Ben Head, near, 4 miles S of Drogheda Bar"):
                # If so, chosen ("Benhead") IS already the stated casualty location (do NOT project from Benhead, treat as near_or_vicinity!).
                # If offset_anchor_raw was an UNRESOLVED local object ("the middle buoy", "the Coastguard Station"), treat as undirected_distance_offset around chosen!
                anch_cands, _, _, _ = self._lookup_coastal_raw(cl.offset_anchor_raw, prefer_lighthouse=cl.has_lighthouse_cue)
                if anch_cands:
                    spatial_rel = "near_or_vicinity"
                else:
                    spatial_rel = "undirected_distance_offset"

        if spatial_rel == "directed_distance_offset" and cl.offset_distance_mid_m is not None and cl.offset_bearing_deg is not None:
            proj_lat, proj_lon = project_geodesic(ref_lat, ref_lon, cl.offset_bearing_deg, cl.offset_distance_mid_m)
            if not is_in_island_of_ireland_waters(proj_lat, proj_lon):
                return _make_reject("offshore_distance_exceeds_limit", {"projected_out_of_ie_waters": [proj_lat, proj_lon]})
            p_on_land, p_dist_km = self.coast.point_metrics(proj_lat, proj_lon)
            # Physical land/sea consistency check: reject if bearing points deep inland (> 3.0 km on land)
            if p_on_land and p_dist_km > 3.0:
                return _make_reject(
                    "projected_position_inland_conflict",
                    {
                        "ref_name": chosen["name"],
                        "bearing_deg": cl.offset_bearing_deg,
                        "distance_m": cl.offset_distance_mid_m,
                        "projected_lat": proj_lat,
                        "projected_lon": proj_lon,
                        "projected_inland_km": round(p_dist_km, 2),
                    },
                )
            cas_lat, cas_lon = proj_lat, proj_lon
            cas_on_land, cas_dist_coast_km = p_on_land, round(p_dist_km, 3)
            pos_basis = "projected_bearing_distance"
            pos_eq_ref = False

            d_min = cl.offset_distance_min_m or cl.offset_distance_mid_m
            d_max = cl.offset_distance_max_m or cl.offset_distance_mid_m
            d_mid = cl.offset_distance_mid_m
            half_arc = cl.offset_bearing_half_arc_deg or 22.5
            u_radial = 0.5 * (d_max - d_min) + (0.15 if cl.offset_has_unit_ambiguity else 0.05) * d_mid + 500.0
            u_arc = d_mid * math.sin(math.radians(half_arc))
            u_rel_m = round(math.hypot(u_radial, u_arc), 1)

        elif spatial_rel == "undirected_distance_offset" and cl.offset_distance_mid_m is not None:
            d_max = cl.offset_distance_max_m or cl.offset_distance_mid_m
            d_mid = cl.offset_distance_mid_m
            pos_basis = "reference_with_radial_uncertainty"
            pos_eq_ref = True
            u_rel_m = round(d_max + (0.15 if cl.offset_has_unit_ambiguity else 0.05) * d_mid, 1)

        elif spatial_rel == "cardinal_side_or_off":
            pos_basis = "reference_with_radial_uncertainty"
            pos_eq_ref = True
            u_rel_m = 4500.0

        elif spatial_rel == "near_or_vicinity":
            pos_basis = "reference_with_radial_uncertainty"
            pos_eq_ref = True
            u_rel_m = 3500.0

        elif spatial_rel == "harbour_entrance_or_bar":
            pos_basis = "reference_feature_centroid"
            pos_eq_ref = True
            u_rel_m = 0.0 if chosen["feature_code"] in ("BAR", "ENTR") else 1500.0

        elif spatial_rel == "subfeature_of_reference":
            pos_basis = "reference_feature_centroid"
            pos_eq_ref = True
            u_rel_m = 1000.0

        else:  # at_or_on_feature
            pos_basis = "reference_feature_centroid"
            pos_eq_ref = True
            u_rel_m = 0.0

        total_u_m = round(ref_extent_m + u_rel_m + u_slash_m, 1)
        if total_u_m > MAX_ACCEPTED_UNCERTAINTY_M:
            return _make_reject(
                "uncertainty_exceeds_limit",
                {
                    "ref_name": chosen["name"],
                    "ref_extent_m": ref_extent_m,
                    "u_rel_m": u_rel_m,
                    "u_slash_m": u_slash_m,
                    "total_uncertainty_m": total_u_m,
                },
            )

        res_row = {
            "record_uid": record_uid,
            "location_desc_raw": raw_location,
            "geocode_status": "accepted",
            "rejection_reason": None,
            "is_slash_multi": parsed.is_slash_multi,
            "parsed_counties": "|".join(cl.county_hints),
            "parsed_segments": " | ".join(cl.place_segments),
            "ref_toponym_raw": winner["ref_toponym_raw"],
            "ref_toponym_norm": winner["ref_toponym_norm"],
            "ref_gazetteer_id": chosen["gazetteer_id"],
            "ref_gazetteer_source": chosen["source"],
            "ref_gazetteer_license": chosen["license"],
            "ref_gazetteer_name": chosen["name"],
            "ref_feature_class": chosen["feature_class"],
            "ref_feature_code": chosen["feature_code"],
            "ref_county": chosen["county_effective"],
            "ref_lat": ref_lat,
            "ref_lon": ref_lon,
            "ref_on_land_gshhg": bool(chosen["on_land_gshhg"]),
            "ref_dist_to_ocean_coast_km": float(chosen["dist_to_ocean_coast_km"]),
            "ref_feature_extent_m": ref_extent_m,
            "match_variant_type": winner["match_variant_type"],
            "spatial_relation": spatial_rel,
            "offset_distance_min_m": cl.offset_distance_min_m if cl.offset_distance_min_m is not None else np.nan,
            "offset_distance_max_m": cl.offset_distance_max_m if cl.offset_distance_max_m is not None else np.nan,
            "offset_distance_mid_m": cl.offset_distance_mid_m if cl.offset_distance_mid_m is not None else np.nan,
            "offset_unit_raw": cl.offset_unit_raw,
            "offset_bearing_raw": cl.offset_bearing_raw,
            "offset_bearing_deg": cl.offset_bearing_deg if cl.offset_bearing_deg is not None else np.nan,
            "offset_bearing_half_arc_deg": cl.offset_bearing_half_arc_deg if cl.offset_bearing_half_arc_deg is not None else np.nan,
            "casualty_position_basis": pos_basis,
            "position_equals_reference": pos_eq_ref,
            "casualty_lat": cas_lat,
            "casualty_lon": cas_lon,
            "casualty_on_land_gshhg": cas_on_land,
            "casualty_dist_to_ocean_coast_km": cas_dist_coast_km,
            "uncertainty_ref_m": ref_extent_m,
            "uncertainty_relation_m": u_rel_m,
            "uncertainty_slash_m": u_slash_m,
            "uncertainty_radius_m": total_u_m,
            "uncertainty_tier": _uncertainty_tier(total_u_m),
            "candidate_count": len(cand_rows_out),
            "slash_spread_km": slash_spread_km if parsed.is_slash_multi else np.nan,
            "evidence_json": json.dumps({
                "cluster_candidate_count": winner["cluster_candidate_count"],
                "cluster_spread_km": winner["cluster_spread_km"],
                "disambiguated_by_anchor": winner["disambiguated_by_anchor"],
                "generic_modifiers": cl.generic_modifiers,
                "parser_notes": cl.evidence_notes,
            }, ensure_ascii=False),
        }
        return res_row, cand_rows_out

    def geocode_dataframe(self, df: pd.DataFrame, location_col: str = "location_desc") -> tuple[pd.DataFrame, pd.DataFrame]:
        """Run conservative geocoding over a DataFrame keyed by `record_uid`."""
        res_rows: list[dict[str, Any]] = []
        cand_rows: list[dict[str, Any]] = []
        for uid, loc in zip(df["record_uid"].astype(str), df[location_col].fillna("").astype(str)):
            r, cands = self.geocode_one(uid, loc)
            res_rows.append(r)
            cand_rows.extend(cands)
        res_df = pd.DataFrame(res_rows)
        cand_df = pd.DataFrame(cand_rows) if cand_rows else pd.DataFrame(
            columns=["record_uid", "clause_idx", "clause_ok", "clause_rejection_reason", "segment_raw", "matched_key", "variant_type", "gazetteer_id", "gazetteer_name", "source", "license", "feature_code", "county_effective", "valid_counties", "lat", "lon", "dist_to_ocean_coast_km", "feature_extent_m", "passed_county_filter"]
        )
        return res_df, cand_df
