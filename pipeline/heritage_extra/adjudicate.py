"""Collision detection, baseline comparison, station gating, and rights-tier partitioning."""

from __future__ import annotations

import statistics
from collections import defaultdict
from itertools import combinations
from typing import Any

from .context import ReleaseContext
from .schema import (
    PERMISSIVE_TIERS,
    materials_compatible,
)


def height_conflict(a: float, b: float) -> bool:
    """Exact height discrepancy rule from pipeline/physical.py:104."""
    med = 0.5 * (a + b)
    return abs(a - b) > max(2.0, 0.1 * med)


def height_spread_conflict(vals: list[float]) -> bool:
    if len(vals) < 2:
        return False
    med = statistics.median(vals)
    return (max(vals) - min(vals)) > max(2.0, 0.1 * med)


def shapes_compatible(a: str, b: str) -> tuple[bool, str]:
    """Return (compatible, relation_or_conflict_kind)."""
    if a == b:
        return True, "exact"
    # 'tower' is a generic parent label compatible with specific tower shapes
    specific_tower = {
        "round or cylindrical",
        "conical",
        "square or rectangular",
        "polygonal",
        "pyramidal",
    }
    if (a == "tower" and b in specific_tower) or (b == "tower" and a in specific_tower):
        return True, "generic_parent_tower"
    # 'skeletal' is structural form, orthogonal to geometric cross-section
    if (a == "skeletal" and b in specific_tower) or (
        b == "skeletal" and a in specific_tower
    ):
        return False, "orthogonal_axis_vs_skeletal"
    # Conical vs round or cylindrical (tapered vs straight cylinder)
    if {a, b} == {"conical", "round or cylindrical"}:
        return False, "shape_conical_vs_cylindrical"
    return False, "shape_mismatch"


def adjudicate_claims(
    ctx: ReleaseContext, raw_claims: list[dict[str, Any]]
) -> dict[str, list[dict[str, Any]]]:
    """Gate, cross-check, deduplicate, and partition claims into separate tables.

    Returns dict with keys:
      usable_permissive, usable_sharealike, usable_odbl,
      usable_noncommercial, usable_restricted, candidates, conflicts
    """
    # Deduplicate exact identical claim_id
    dedup: dict[str, dict[str, Any]] = {}
    for c in raw_claims:
        cid = c["claim_id"]
        if cid not in dedup:
            dedup[cid] = dict(c)
    claims = list(dedup.values())

    candidates: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    active: list[dict[str, Any]] = []

    # Step 1: Filter already-non-usable and apply station-level gates
    for c in claims:
        sid = c["station_id"]
        eid = c["entity_id"]
        if sid not in ctx.map_ids:
            continue
        if c["status"] == "candidate":
            candidates.append(c)
            continue
        if c["status"] == "conflict":
            conflicts.append(c)
            continue
        # For current-state material/system claims, follow fabric's P576 end-event gate
        allow_ended = not (
            c["attribute"] in ("material", "structural_system")
            and c["source"]
            in (
                "ca_ccg_notmar",
                "no_kystverket",
                "fr_shom_balisage",
                "de_bsh",
                "ee_nma",
                "lv_lja",
                "nz_mnz",
                "tw_motcmpb",
                "osm_odbl",
            )
        )
        gate = ctx.station_gate_reason(sid, eid, allow_ended=allow_ended)
        if gate is not None:
            c["status"] = "candidate"
            c["quarantine_reason"] = gate
            c["baseline_relation"] = "uncompared_candidate"
            candidates.append(c)
            continue
        active.append(c)

    # Step 2: Internal P729 vs P576 temporal ordering check (P576 < P729 -> conflict)
    p729_by_st: dict[str, list[dict[str, Any]]] = defaultdict(list)
    p576_by_st: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in active:
        if c["attribute"] == "service_entry_p729" and c["value_int"] is not None:
            p729_by_st[c["station_id"]].append(c)
        elif (
            c["attribute"] == "dissolved_or_abolished_p576"
            and c["value_int"] is not None
        ):
            p576_by_st[c["station_id"]].append(c)

    for sid in set(p729_by_st) & set(p576_by_st):
        for c7 in p729_by_st[sid]:
            for c5 in p576_by_st[sid]:
                if c5["value_int"] < c7["value_int"]:
                    detail = f"p576={c5['value_int']};p729={c7['value_int']}"
                    for cc in (c7, c5):
                        cc["status"] = "conflict"
                        cc["quarantine_reason"] = "p576_before_p729"
                        cc["baseline_relation"] = "conflicts_release"
                        cc["conflict_detail"] = detail

    # Step 3: Baseline comparison (per-claim vs release 0.5.6)
    for c in active:
        if c["status"] != "usable":
            continue
        sid = c["station_id"]
        attr = c["attribute"]
        val = c["value"]

        if attr == "tower_height_m" and c["value_num"] is not None:
            bh = ctx.base_heights.get(sid)
            if bh:
                all_h = bh + [c["value_num"]]
                if height_spread_conflict(all_h):
                    c["status"] = "conflict"
                    c["quarantine_reason"] = "height_conflicts_release"
                    c["baseline_relation"] = "conflicts_release"
                    c["conflict_detail"] = (
                        f"release_median={statistics.median(bh):.2f}m;new={c['value_num']:.2f}m;source={c['source']}"
                    )
                else:
                    c["baseline_relation"] = "corroborates_release"
            else:
                c["baseline_relation"] = "new_vs_all_release"

        elif attr in ("structure_base_color", "item_color"):
            bc = ctx.base_colors.get(sid)
            if bc:
                if val in bc and len(bc) == 1:
                    c["baseline_relation"] = "corroborates_release"
                elif val not in bc:
                    c["status"] = "conflict"
                    c["quarantine_reason"] = "color_conflicts_release_base"
                    c["baseline_relation"] = "conflicts_release"
                    c["conflict_detail"] = (
                        f"release_base={sorted(bc)};new_{attr}={val};source={c['source']}"
                    )
                else:
                    c["baseline_relation"] = "corroborates_release"
            else:
                c["baseline_relation"] = "new_vs_all_release"

        elif attr == "structure_color_pattern":
            bp = ctx.base_patterns.get(sid)
            if bp:
                if val in bp:
                    c["baseline_relation"] = "corroborates_release"
                elif val == "solid" and bp:
                    c["status"] = "conflict"
                    c["quarantine_reason"] = "pattern_conflicts_release"
                    c["baseline_relation"] = "conflicts_release"
                    c["conflict_detail"] = f"release_pattern={sorted(bp)};new={val}"
                elif "other pattern" in bp and val != "other pattern":
                    c["baseline_relation"] = "refines_release"
                else:
                    c["status"] = "conflict"
                    c["quarantine_reason"] = "pattern_conflicts_release"
                    c["baseline_relation"] = "conflicts_release"
                    c["conflict_detail"] = f"release_pattern={sorted(bp)};new={val}"
            else:
                c["baseline_relation"] = "new_vs_all_release"

        elif attr in ("structure_shape", "item_shape"):
            bs = ctx.base_shapes.get(sid)
            if bs:
                incompat = []
                for bval in sorted(bs):
                    ok, kind = shapes_compatible(val, bval)
                    if not ok:
                        incompat.append((bval, kind))
                if incompat:
                    c["status"] = "conflict"
                    c["quarantine_reason"] = incompat[0][1]
                    c["baseline_relation"] = "conflicts_release"
                    c["conflict_detail"] = (
                        f"release_shape={sorted(bs)};new_{attr}={val};kind={incompat[0][1]}"
                    )
                else:
                    c["baseline_relation"] = "corroborates_release"
            else:
                if attr == "item_shape" and sid in ctx.dc_by_prop["P1419"]:
                    c["baseline_relation"] = "new_vs_core_present_in_aux"
                else:
                    c["baseline_relation"] = "new_vs_all_release"

        elif attr == "material":
            fm = ctx.fab_materials.get(sid)
            if fm:
                if all(materials_compatible(val, m) for m in fm):
                    if val in fm:
                        c["baseline_relation"] = "corroborates_release"
                    else:
                        c["baseline_relation"] = "refines_release"
                else:
                    c["status"] = "conflict"
                    c["quarantine_reason"] = "material_conflicts_release_fabric"
                    c["baseline_relation"] = "conflicts_release"
                    c["conflict_detail"] = f"release_fabric={sorted(fm)};new={val}"
            elif sid in ctx.dc_by_prop["P186"]:
                c["baseline_relation"] = "new_vs_core_present_in_aux"
            else:
                c["baseline_relation"] = "new_vs_all_release"

        elif attr == "structural_system":
            fs = ctx.fab_systems.get(sid)
            if fs:
                if val in fs:
                    c["baseline_relation"] = "corroborates_release"
                else:
                    c["status"] = "conflict"
                    c["quarantine_reason"] = "system_conflicts_release_fabric"
                    c["baseline_relation"] = "conflicts_release"
                    c["conflict_detail"] = f"release_fabric={sorted(fs)};new={val}"
            else:
                c["baseline_relation"] = "new_vs_all_release"

        elif attr == "architectural_style":
            fst = ctx.fab_styles.get(sid)
            if fst:
                if val in fst:
                    c["baseline_relation"] = "corroborates_release"
                else:
                    c["status"] = "conflict"
                    c["quarantine_reason"] = "style_conflicts_release_fabric"
                    c["baseline_relation"] = "conflicts_release"
                    c["conflict_detail"] = f"release_fabric={sorted(fst)};new={val}"
            elif sid in ctx.dc_by_prop["P149"]:
                c["baseline_relation"] = "new_vs_core_present_in_aux"
            else:
                c["baseline_relation"] = "new_vs_all_release"

        elif attr == "fresnel_order":
            if sid in ctx.dc_by_prop["P9597"]:
                c["baseline_relation"] = "new_vs_core_present_in_aux"
            else:
                c["baseline_relation"] = "new_vs_all_release"

        elif attr == "tower_built_year" and c["value_int"] is not None:
            bt = ctx.base_tower_built.get(sid)
            if bt is not None:
                if abs(bt - c["value_int"]) == 0:
                    c["baseline_relation"] = "corroborates_release"
                else:
                    c["status"] = "conflict"
                    c["quarantine_reason"] = "tower_built_conflicts_release"
                    c["baseline_relation"] = "conflicts_release"
                    c["conflict_detail"] = (
                        f"release_tower_built={bt};new={c['value_int']};source={c['source']}"
                    )
            else:
                c["baseline_relation"] = "new_vs_all_release"

        elif attr == "station_established_year" and c["value_int"] is not None:
            be = ctx.base_established.get(sid)
            if be is not None:
                if be == c["value_int"]:
                    c["baseline_relation"] = "corroborates_release"
                else:
                    c["status"] = "conflict"
                    c["quarantine_reason"] = "station_established_conflicts_release"
                    c["baseline_relation"] = "conflicts_release"
                    c["conflict_detail"] = (
                        f"release_established={be};new={c['value_int']};source={c['source']}"
                    )
            else:
                c["baseline_relation"] = "new_vs_all_release"

        elif attr in ("service_entry_p729", "dissolved_or_abolished_p576"):
            prop = "P729" if attr == "service_entry_p729" else "P576"
            if sid in ctx.sc_by_prop[prop]:
                c["baseline_relation"] = "new_vs_core_present_in_aux"
            else:
                c["baseline_relation"] = "new_vs_all_release"

        elif attr in (
            "heritage_register_id",
            "heritage_protection_status",
            "heritage_designation_date",
        ):
            # Release has no structured heritage_register_id / protection_status / designation_date tables,
            # though registers.parquet holds raw NRHP/HES/Merimee rows. Mark new_vs_all_release (or aux if in registers/nps).
            c["baseline_relation"] = "new_vs_all_release"

        else:
            c["baseline_relation"] = "new_vs_all_release"

    # Step 4: Cross-source collision detection within the SAME rights partition group
    # (Importantly, a restricted/secondary/ODbL source must NOT contaminate/evict a permissive official claim!
    #  We adjudicate permissive claims among themselves first, then check each separated tier against permissive + itself.)
    perm_active = [
        c
        for c in active
        if c["status"] == "usable" and c["rights_tier"] in PERMISSIVE_TIERS
    ]
    _resolve_group_collisions(perm_active, "cross_source_permissive")

    # Separate other tiers and check against surviving permissive + within tier
    perm_surv = [c for c in perm_active if c["status"] == "usable"]
    perm_by_st: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in perm_surv:
        perm_by_st[c["station_id"]].append(c)

    other_active = [
        c
        for c in active
        if c["status"] == "usable" and c["rights_tier"] not in PERMISSIVE_TIERS
    ]
    _check_against_permissive(other_active, perm_by_st)
    for tier in ("sharealike", "odbl", "noncommercial", "restricted_reference"):
        tier_claims = [
            c
            for c in other_active
            if c["status"] == "usable" and c["rights_tier"] == tier
        ]
        _resolve_group_collisions(tier_claims, f"cross_source_{tier}")

    # Step 5: Collect partitioned outputs
    buckets: dict[str, list[dict[str, Any]]] = {
        "usable_permissive": [],
        "usable_sharealike": [],
        "usable_odbl": [],
        "usable_noncommercial": [],
        "usable_restricted": [],
        "candidates": candidates,
        "conflicts": conflicts,
    }
    for c in active:
        if c["status"] == "conflict":
            buckets["conflicts"].append(c)
        elif c["status"] == "candidate":
            buckets["candidates"].append(c)
        else:
            rt = c["rights_tier"]
            if rt in PERMISSIVE_TIERS:
                buckets["usable_permissive"].append(c)
            elif rt == "sharealike":
                buckets["usable_sharealike"].append(c)
            elif rt == "odbl":
                buckets["usable_odbl"].append(c)
            elif rt == "noncommercial":
                buckets["usable_noncommercial"].append(c)
            else:
                buckets["usable_restricted"].append(c)
    return buckets


def _flag_pair(group: list[dict[str, Any]], reason: str, detail: str) -> None:
    for c in group:
        if c["status"] == "usable":
            c["status"] = "conflict"
            c["quarantine_reason"] = reason
            c["conflict_detail"] = detail


def _resolve_group_collisions(group_claims: list[dict[str, Any]], tag: str) -> None:
    by_st: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in group_claims:
        if c["status"] == "usable":
            by_st[c["station_id"]].append(c)

    for items in by_st.values():
        # Heights
        hs = [
            c
            for c in items
            if c["attribute"] == "tower_height_m" and c["value_num"] is not None
        ]
        if len(hs) > 1 and height_spread_conflict([c["value_num"] for c in hs]):
            vals = sorted({(c["source"], c["value_num"]) for c in hs})
            _flag_pair(hs, f"{tag}_height_conflict", f"values={vals}")

        # Single colors (both structure_base_color and item_color)
        cols = [
            c for c in items if c["attribute"] in ("structure_base_color", "item_color")
        ]
        if len({c["value"] for c in cols}) > 1:
            vals = sorted({(c["source"], c["attribute"], c["value"]) for c in cols})
            _flag_pair(cols, f"{tag}_color_conflict", f"values={vals}")

        # Single shapes (both structure_shape and item_shape)
        shs = [c for c in items if c["attribute"] in ("structure_shape", "item_shape")]
        for a, b in combinations(shs, 2):
            ok, kind = shapes_compatible(a["value"], b["value"])
            if not ok:
                vals = sorted({(c["source"], c["attribute"], c["value"]) for c in shs})
                _flag_pair(shs, f"{tag}_{kind}", f"values={vals}")
                break

        # Patterns
        pats = [c for c in items if c["attribute"] == "structure_color_pattern"]
        pvals = {c["value"] for c in pats if c["value"] != "other pattern"}
        if len(pvals) > 1:
            vals = sorted({(c["source"], c["value"]) for c in pats})
            _flag_pair(pats, f"{tag}_pattern_conflict", f"values={vals}")

        # Materials
        mats = [c for c in items if c["attribute"] == "material"]
        for a, b in combinations(mats, 2):
            if not materials_compatible(a["value"], b["value"]):
                vals = sorted({(c["source"], c["value"]) for c in mats})
                _flag_pair(mats, f"{tag}_material_conflict", f"values={vals}")
                break

        # Structural systems
        syss = [c for c in items if c["attribute"] == "structural_system"]
        if len({c["value"] for c in syss}) > 1:
            vals = sorted({(c["source"], c["value"]) for c in syss})
            _flag_pair(syss, f"{tag}_system_conflict", f"values={vals}")

        # Styles
        stys = [c for c in items if c["attribute"] == "architectural_style"]
        if len({c["value"] for c in stys}) > 1:
            vals = sorted({(c["source"], c["value"]) for c in stys})
            _flag_pair(stys, f"{tag}_style_conflict", f"values={vals}")

        # Single-value years of identical semantics
        for yattr in (
            "tower_built_year",
            "station_established_year",
            "construction_year_official",
            "service_automated_year",
            "service_demanned_year",
        ):
            ys = [
                c
                for c in items
                if c["attribute"] == yattr and c["value_int"] is not None
            ]
            if len({c["value_int"] for c in ys}) > 1:
                vals = sorted({(c["source"], c["value_int"]) for c in ys})
                _flag_pair(ys, f"{tag}_{yattr}_conflict", f"values={vals}")


def _check_against_permissive(
    other_claims: list[dict[str, Any]], perm_by_st: dict[str, list[dict[str, Any]]]
) -> None:
    """Quarantine separated-tier claims that contradict surviving permissive claims (never evicting permissive)."""
    for c in other_claims:
        if c["status"] != "usable":
            continue
        pitems = perm_by_st.get(c["station_id"], [])
        if not pitems:
            continue
        attr = c["attribute"]
        if attr == "tower_height_m" and c["value_num"] is not None:
            phs = [
                p["value_num"]
                for p in pitems
                if p["attribute"] == "tower_height_m" and p["value_num"] is not None
            ]
            if phs and height_spread_conflict(phs + [c["value_num"]]):
                c["status"] = "conflict"
                c["quarantine_reason"] = "conflicts_permissive_height"
                c["conflict_detail"] = (
                    f"permissive={phs};other={c['value_num']} ({c['source']})"
                )
        elif attr in ("structure_base_color", "item_color"):
            pcols = {
                p["value"]
                for p in pitems
                if p["attribute"] in ("structure_base_color", "item_color")
            }
            if pcols and c["value"] not in pcols:
                c["status"] = "conflict"
                c["quarantine_reason"] = "conflicts_permissive_color"
                c["conflict_detail"] = (
                    f"permissive={sorted(pcols)};other={c['value']} ({c['source']})"
                )
        elif attr == "material":
            pmats = {p["value"] for p in pitems if p["attribute"] == "material"}
            if pmats and any(not materials_compatible(c["value"], m) for m in pmats):
                c["status"] = "conflict"
                c["quarantine_reason"] = "conflicts_permissive_material"
                c["conflict_detail"] = (
                    f"permissive={sorted(pmats)};other={c['value']} ({c['source']})"
                )
        elif (
            attr in ("tower_built_year", "station_established_year")
            and c["value_int"] is not None
        ):
            pyrs = {
                p["value_int"]
                for p in pitems
                if p["attribute"] == attr and p["value_int"] is not None
            }
            if pyrs and c["value_int"] not in pyrs:
                c["status"] = "conflict"
                c["quarantine_reason"] = f"conflicts_permissive_{attr}"
                c["conflict_detail"] = (
                    f"permissive={sorted(pyrs)};other={c['value_int']} ({c['source']})"
                )
