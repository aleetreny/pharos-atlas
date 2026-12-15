"""Wikidata CC0 extractors from cached local JSON snapshots only (zero network queries)."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from .context import RAW, ReleaseContext
from .schema import (
    WD_P462_MAP,
    WD_P1419_EXCLUDED,
    WD_P1419_MAP,
    make_claim,
)

WD_LIC = "CC0-1.0"
WD_LIC_URL = "https://creativecommons.org/publicdomain/zero/1.0/"
WD_ATTR = "Wikidata contributors (CC0 1.0)"
UNIT_TO_M = {"Q11573": 1.0, "Q3710": 0.3048}


def _iter_wd_bindings(
    ctx: ReleaseContext, prop: str
) -> list[tuple[Path, str, int, dict[str, Any]]]:
    out = []
    for prefix in ("", "extra_"):
        p = RAW / "wikidata" / f"{prefix}{prop}.json"
        if not p.exists():
            continue
        meta = ctx.verify_meta(p)
        if meta.get("license") != "CC0":
            raise ValueError(
                f"Unexpected Wikidata license in {p}: {meta.get('license')}"
            )
        digest = meta["sha256"]
        bindings = json.loads(p.read_bytes())["results"]["bindings"]
        for i, row in enumerate(bindings):
            out.append((p, digest, i, row))
    return out


def _map_entity(
    ctx: ReleaseContext, qid: str
) -> tuple[str, str, str | None, str | None] | None:
    eid = "wd:" + qid
    sid = ctx.entity_to_station.get(eid)
    if not sid or sid not in ctx.map_ids:
        return None
    row = ctx.map_by_id[sid]
    return sid, eid, row["country"], None


def extract_p462(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """Extract Wikidata P462 (color) — NOT present in release design_claims.parquet."""
    by_qid: dict[str, list[tuple[str, str, str, int]]] = defaultdict(list)
    seen: set[tuple[str, str]] = set()
    for p, digest, i, row in _iter_wd_bindings(ctx, "462"):
        qid = row["id"]["value"].split("/")[-1]
        val_qid = row["v"]["value"].split("/")[-1]
        if not (val_qid.startswith("Q") and val_qid[1:].isdigit()):
            continue
        if (qid, val_qid) in seen:
            continue
        seen.add((qid, val_qid))
        by_qid[qid].append((val_qid, str(p), digest, i))

    claims: list[dict[str, Any]] = []
    for qid in sorted(by_qid):
        mapped = _map_entity(ctx, qid)
        if not mapped:
            continue
        sid, eid, country, _ = mapped
        items = sorted(by_qid[qid], key=lambda x: x[0])
        url = f"https://www.wikidata.org/wiki/{qid}#P462"
        ev = f"qid={qid};rep={ctx.entity_is_rep.get(eid, False)}"

        if len(items) == 1:
            val_qid, rfile, rsha, idx = items[0]
            color = WD_P462_MAP.get(val_qid)
            if color is None:
                claims.append(
                    make_claim(
                        station_id=sid,
                        entity_id=eid,
                        country=country,
                        attribute="item_color",
                        value=val_qid,
                        raw_value=f"{qid} wdt:P462 {val_qid}",
                        raw_term_id=val_qid,
                        semantic_scope="wikidata_p462_unverified_color_qid",
                        color_source_guard="wikidata_item_unqualified",
                        source="wikidata_p462",
                        source_kind="crowdsourced_kb",
                        source_record_id=f"{qid}:P462:{val_qid}",
                        source_station_type="Q39715",
                        identity_tier="direct_key",
                        identity_basis="qid",
                        identity_evidence=ev,
                        license=WD_LIC,
                        license_url=WD_LIC_URL,
                        rights_tier="cc0",
                        attribution=WD_ATTR,
                        source_url=url,
                        raw_file=rfile,
                        raw_sha256=rsha,
                        locator=f"results.bindings[{idx}]",
                        status="candidate",
                        quarantine_reason="unverified_color_qid",
                        baseline_relation="uncompared_candidate",
                        notes="QID not in verified single-color mapping; no external lookup performed.",
                    )
                )
            else:
                claims.append(
                    make_claim(
                        station_id=sid,
                        entity_id=eid,
                        country=country,
                        attribute="item_color",
                        value=color,
                        raw_value=f"{qid} wdt:P462 {val_qid}",
                        raw_term_id=val_qid,
                        semantic_scope="wikidata_item_color_without_component_qualifier",
                        color_source_guard="wikidata_item_unqualified",
                        source="wikidata_p462",
                        source_kind="crowdsourced_kb",
                        source_record_id=f"{qid}:P462:{val_qid}",
                        source_station_type="Q39715",
                        identity_tier="direct_key",
                        identity_basis="qid",
                        identity_evidence=ev,
                        license=WD_LIC,
                        license_url=WD_LIC_URL,
                        rights_tier="cc0",
                        attribution=WD_ATTR,
                        source_url=url,
                        raw_file=rfile,
                        raw_sha256=rsha,
                        locator=f"results.bindings[{idx}]",
                        notes="Single-valued P462 truthy claim; item-level without tower/lantern qualifier. Not replacing structures.base.",
                    )
                )
        else:
            # Multi-valued P462: never guess primary base color
            qids = [x[0] for x in items]
            mapped_vals = [WD_P462_MAP.get(q, q) for q in qids]
            _, rfile, rsha, idx = items[0]
            claims.append(
                make_claim(
                    station_id=sid,
                    entity_id=eid,
                    country=country,
                    attribute="item_color",
                    value="|".join(sorted(mapped_vals)),
                    raw_value=f"{qid} wdt:P462 {','.join(qids)}",
                    raw_term_id="|".join(qids),
                    semantic_scope="wikidata_p462_multivalued_unordered_set",
                    color_source_guard="wikidata_item_unqualified",
                    source="wikidata_p462",
                    source_kind="crowdsourced_kb",
                    source_record_id=f"{qid}:P462:multi:{len(qids)}",
                    source_station_type="Q39715",
                    identity_tier="direct_key",
                    identity_basis="qid",
                    identity_evidence=ev,
                    license=WD_LIC,
                    license_url=WD_LIC_URL,
                    rights_tier="cc0",
                    attribution=WD_ATTR,
                    source_url=url,
                    raw_file=rfile,
                    raw_sha256=rsha,
                    locator=f"results.bindings[{idx}] (+{len(items) - 1})",
                    status="candidate",
                    quarantine_reason="multivalued_color_without_primary",
                    baseline_relation="uncompared_candidate",
                    notes="Multiple P462 values without primary/pattern ordering; cannot assign single base color.",
                )
            )
    return claims


def extract_p1419(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """Extract normalized Wikidata P1419 (shape), excluding multi-valued & bad senses."""
    dt_path = RAW / "wikidata/design_terms.json"
    ctx.track(dt_path)
    dt = {
        r["id"]["value"].split("/")[-1]: r.get("en", {}).get("value", "")
        for r in json.loads(dt_path.read_bytes())["results"]["bindings"]
    }
    by_qid: dict[str, list[tuple[str, str, str, int]]] = defaultdict(list)
    seen: set[tuple[str, str]] = set()
    for p, digest, i, row in _iter_wd_bindings(ctx, "1419"):
        qid = row["id"]["value"].split("/")[-1]
        val_qid = row["v"]["value"].split("/")[-1]
        if not (val_qid.startswith("Q") and val_qid[1:].isdigit()):
            continue
        if (qid, val_qid) in seen:
            continue
        seen.add((qid, val_qid))
        by_qid[qid].append((val_qid, str(p), digest, i))

    claims: list[dict[str, Any]] = []
    for qid in sorted(by_qid):
        mapped = _map_entity(ctx, qid)
        if not mapped:
            continue
        sid, eid, country, _ = mapped
        items = sorted(by_qid[qid], key=lambda x: x[0])
        url = f"https://www.wikidata.org/wiki/{qid}#P1419"
        ev = f"qid={qid};rep={ctx.entity_is_rep.get(eid, False)}"
        in_dc = sid in ctx.dc_by_prop["P1419"]

        if len(items) == 1:
            val_qid, rfile, rsha, idx = items[0]
            label = dt.get(val_qid, val_qid)
            if val_qid in WD_P1419_EXCLUDED:
                claims.append(
                    make_claim(
                        station_id=sid,
                        entity_id=eid,
                        country=country,
                        attribute="item_shape",
                        value=val_qid,
                        raw_value=f"{val_qid} ({label})",
                        raw_term_id=val_qid,
                        semantic_scope="wikidata_p1419_excluded_term",
                        source="wikidata_p1419",
                        source_kind="crowdsourced_kb",
                        source_record_id=f"{qid}:P1419:{val_qid}",
                        source_station_type="Q39715",
                        identity_tier="direct_key",
                        identity_basis="qid",
                        identity_evidence=ev,
                        license=WD_LIC,
                        license_url=WD_LIC_URL,
                        rights_tier="cc0",
                        attribution=WD_ATTR,
                        source_url=url,
                        raw_file=rfile,
                        raw_sha256=rsha,
                        locator=f"results.bindings[{idx}]",
                        status="candidate",
                        quarantine_reason=WD_P1419_EXCLUDED[val_qid],
                        baseline_relation="uncompared_candidate",
                    )
                )
                continue
            shape = WD_P1419_MAP.get(val_qid)
            if shape is None:
                claims.append(
                    make_claim(
                        station_id=sid,
                        entity_id=eid,
                        country=country,
                        attribute="item_shape",
                        value=val_qid,
                        raw_value=f"{val_qid} ({label})",
                        raw_term_id=val_qid,
                        semantic_scope="wikidata_p1419_unmapped_term",
                        source="wikidata_p1419",
                        source_kind="crowdsourced_kb",
                        source_record_id=f"{qid}:P1419:{val_qid}",
                        source_station_type="Q39715",
                        identity_tier="direct_key",
                        identity_basis="qid",
                        identity_evidence=ev,
                        license=WD_LIC,
                        license_url=WD_LIC_URL,
                        rights_tier="cc0",
                        attribution=WD_ATTR,
                        source_url=url,
                        raw_file=rfile,
                        raw_sha256=rsha,
                        locator=f"results.bindings[{idx}]",
                        status="candidate",
                        quarantine_reason="unmapped_shape_qid",
                        baseline_relation="uncompared_candidate",
                    )
                )
                continue
            note = f"Normalized from Wikidata P1419 {val_qid} ({label}); item-level geometry without component qualifier."
            if in_dc:
                note += " Raw QID already stored in release design_claims.parquet."
            claims.append(
                make_claim(
                    station_id=sid,
                    entity_id=eid,
                    country=country,
                    attribute="item_shape",
                    value=shape,
                    raw_value=f"{val_qid} ({label})",
                    raw_term_id=val_qid,
                    semantic_scope="wikidata_item_shape_without_component_qualifier",
                    source="wikidata_p1419",
                    source_kind="crowdsourced_kb",
                    source_record_id=f"{qid}:P1419:{val_qid}",
                    source_station_type="Q39715",
                    identity_tier="direct_key",
                    identity_basis="qid",
                    identity_evidence=ev,
                    license=WD_LIC,
                    license_url=WD_LIC_URL,
                    rights_tier="cc0",
                    attribution=WD_ATTR,
                    source_url=url,
                    raw_file=rfile,
                    raw_sha256=rsha,
                    locator=f"results.bindings[{idx}]",
                    baseline_relation="new_vs_core_present_in_aux"
                    if in_dc
                    else "new_vs_all_release",
                    notes=note,
                )
            )
        else:
            qids = [x[0] for x in items]
            labels = [dt.get(q, q) for q in qids]
            _, rfile, rsha, idx = items[0]
            claims.append(
                make_claim(
                    station_id=sid,
                    entity_id=eid,
                    country=country,
                    attribute="item_shape",
                    value="|".join(sorted(set(labels))),
                    raw_value=", ".join(f"{q} ({l})" for q, l in zip(qids, labels)),
                    raw_term_id="|".join(qids),
                    semantic_scope="wikidata_p1419_multivalued",
                    source="wikidata_p1419",
                    source_kind="crowdsourced_kb",
                    source_record_id=f"{qid}:P1419:multi:{len(qids)}",
                    source_station_type="Q39715",
                    identity_tier="direct_key",
                    identity_basis="qid",
                    identity_evidence=ev,
                    license=WD_LIC,
                    license_url=WD_LIC_URL,
                    rights_tier="cc0",
                    attribution=WD_ATTR,
                    source_url=url,
                    raw_file=rfile,
                    raw_sha256=rsha,
                    locator=f"results.bindings[{idx}] (+{len(items) - 1})",
                    status="candidate",
                    quarantine_reason="multivalued_shape",
                    baseline_relation="uncompared_candidate",
                )
            )
    return claims


def _parse_wd_time(val: str, prec: int) -> tuple[int | None, str | None, str]:
    m = re.match(r"^\+?(\d{4})-(\d{2})-(\d{2})T", val)
    if not m:
        return None, None, "other"
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if prec >= 11 and mo >= 1 and d >= 1:
        return y, f"{y:04d}-{mo:02d}-{d:02d}", "day"
    if prec == 10 and mo >= 1:
        return y, f"{y:04d}-{mo:02d}", "month"
    if prec == 9:
        return y, None, "year"
    if prec == 8:
        return None, None, "decade"
    if prec == 7:
        return None, None, "century"
    return None, None, f"prec_{prec}"


def extract_service_dates(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """Extract separate P729 (service entry) and P576 (dissolved/abolished) lifecycle declarations.

    Strictly separate from canonical first_lit. Raw rows exist in release service_claims.parquet;
    we tag baseline_relation='new_vs_core_present_in_aux' so net increments are never inflated,
    while adding precision-typed ISO dates, P729-vs-P576 consistency checks, and P571/first_lit notes.
    """
    claims: list[dict[str, Any]] = []
    for prop, attr, scope, tguard in [
        (
            "729",
            "service_entry_p729",
            "wikidata_p729_service_entry_not_first_lit",
            "service_entry_not_first_lit",
        ),
        (
            "576",
            "dissolved_or_abolished_p576",
            "wikidata_p576_dissolved_or_abolished",
            "dissolution_or_end",
        ),
    ]:
        p = RAW / f"wikidata/event_{prop}.json"
        meta = ctx.verify_meta(p)
        digest = meta["sha256"]
        bindings = json.loads(p.read_bytes())["results"]["bindings"]
        by_qid: dict[str, list[tuple[str, int, int]]] = defaultdict(list)
        seen: set[tuple[str, str, int]] = set()
        for i, row in enumerate(bindings):
            qid = row["id"]["value"].split("/")[-1]
            tv = row["v"]["value"]
            pr = int(row["precision"]["value"])
            if (qid, tv, pr) in seen:
                continue
            seen.add((qid, tv, pr))
            by_qid[qid].append((tv, pr, i))

        for qid in sorted(by_qid):
            mapped = _map_entity(ctx, qid)
            if not mapped:
                continue
            sid, eid, country, _ = mapped
            items = sorted(by_qid[qid], key=lambda x: (x[0], -x[1]))
            # Deduplicate same exact calendar date or year+same value (keep highest precision if exact same date)
            parsed = [(tv, pr, idx, *_parse_wd_time(tv, pr)) for tv, pr, idx in items]
            valid_years = {x[3] for x in parsed if x[3] is not None}
            url = f"https://www.wikidata.org/wiki/{qid}#P{prop}"
            ev = f"qid={qid};rep={ctx.entity_is_rep.get(eid, False)}"
            in_sc = sid in ctx.sc_by_prop[f"P{prop}"]

            if not valid_years:
                tv, pr, idx, _, _, plabel = parsed[0]
                claims.append(
                    make_claim(
                        station_id=sid,
                        entity_id=eid,
                        country=country,
                        attribute=attr,
                        value=tv[:10],
                        raw_value=f"{tv} (prec={pr})",
                        raw_term_id=f"P{prop}",
                        value_precision=plabel,
                        semantic_scope=scope,
                        temporal_guard=tguard,
                        source=f"wikidata_p{prop}",
                        source_kind="crowdsourced_kb",
                        source_record_id=f"{qid}:P{prop}:coarse",
                        source_station_type="Q39715",
                        identity_tier="direct_key",
                        identity_basis="qid",
                        identity_evidence=ev,
                        license=WD_LIC,
                        license_url=WD_LIC_URL,
                        rights_tier="cc0",
                        attribution=WD_ATTR,
                        source_url=url,
                        raw_file=str(p),
                        raw_sha256=digest,
                        locator=f"results.bindings[{idx}]",
                        status="candidate",
                        quarantine_reason="coarse_date_precision_below_year",
                        baseline_relation="uncompared_candidate",
                    )
                )
                continue

            if len(valid_years) > 1:
                tv, pr, idx, _, _, _ = parsed[0]
                yrs_str = "|".join(str(y) for y in sorted(valid_years))
                claims.append(
                    make_claim(
                        station_id=sid,
                        entity_id=eid,
                        country=country,
                        attribute=attr,
                        value=yrs_str,
                        raw_value="; ".join(f"{x[0]} (p{x[1]})" for x in parsed),
                        raw_term_id=f"P{prop}",
                        value_precision="multi_year",
                        semantic_scope=scope,
                        temporal_guard=tguard,
                        source=f"wikidata_p{prop}",
                        source_kind="crowdsourced_kb",
                        source_record_id=f"{qid}:P{prop}:multi",
                        source_station_type="Q39715",
                        identity_tier="direct_key",
                        identity_basis="qid",
                        identity_evidence=ev,
                        license=WD_LIC,
                        license_url=WD_LIC_URL,
                        rights_tier="cc0",
                        attribution=WD_ATTR,
                        source_url=url,
                        raw_file=str(p),
                        raw_sha256=digest,
                        locator=f"results.bindings[{idx}] (+{len(parsed) - 1})",
                        status="candidate",
                        quarantine_reason=f"multivalued_p{prop}_years",
                        baseline_relation="uncompared_candidate",
                        notes=f"Multiple distinct P{prop} years (e.g. successive towers or re-commissionings); kept separate.",
                    )
                )
                continue

            # Single unique year; pick highest precision entry (if two distinct dates in same year, quarantine)
            yr = next(iter(valid_years))
            same_yr = [x for x in parsed if x[3] == yr]
            day_dates = {x[4] for x in same_yr if x[5] == "day" and x[4]}
            month_dates = {x[4] for x in same_yr if x[5] == "month" and x[4]}
            if len(day_dates) > 1 or len(month_dates) > 1:
                best = same_yr[0]
                vdate, plabel = None, "year"
                val_s = str(yr)
            else:
                best = max(same_yr, key=lambda x: x[1])
                vdate, plabel = best[4], best[5]
                val_s = vdate if vdate else str(yr)
            tv, pr, idx = best[0], best[1], best[2]

            note_parts = []
            if prop == "729":
                note_parts.append(
                    "Service entry (P729) is NOT equivalent to first lighting; may refer to a successor tower."
                )
                p571 = ctx.base_p571.get(sid)
                if p571 is not None:
                    note_parts.append(
                        f"p571={p571} ({'matches' if p571 == yr else f'diff={yr - p571:+d}y'})"
                    )
                fl = ctx.base_first_lit.get(sid)
                if fl is not None:
                    note_parts.append(
                        f"release_first_lit={fl} ({'matches' if fl == yr else f'diff={yr - fl:+d}y'})"
                    )
            else:
                note_parts.append(
                    "Dissolved/abolished/demolished date (P576); separate from service entry P729."
                )
            if in_sc:
                note_parts.append(
                    "Raw claim present in release service_claims.parquet."
                )

            claims.append(
                make_claim(
                    station_id=sid,
                    entity_id=eid,
                    country=country,
                    attribute=attr,
                    value=val_s,
                    value_int=yr,
                    value_date=vdate,
                    value_unit="iso_date" if vdate else "year",
                    value_precision=plabel,
                    raw_value=f"{tv} (prec={pr})",
                    raw_term_id=f"P{prop}",
                    semantic_scope=scope,
                    temporal_guard=tguard,
                    source=f"wikidata_p{prop}",
                    source_kind="crowdsourced_kb",
                    source_record_id=f"{qid}:P{prop}:{val_s}",
                    source_station_type="Q39715",
                    identity_tier="direct_key",
                    identity_basis="qid",
                    identity_evidence=ev,
                    license=WD_LIC,
                    license_url=WD_LIC_URL,
                    rights_tier="cc0",
                    attribution=WD_ATTR,
                    source_url=url,
                    raw_file=str(p),
                    raw_sha256=digest,
                    locator=f"results.bindings[{idx}]",
                    baseline_relation="new_vs_core_present_in_aux"
                    if in_sc
                    else "new_vs_all_release",
                    notes="; ".join(note_parts),
                )
            )
    return claims


def extract_p2048_multivalued(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """Surface multi-valued P2048 heights that pipeline.registry.single() dropped (25 stations)."""
    by_qid: dict[str, list[tuple[float, str, str, str, int]]] = defaultdict(list)
    seen: set[tuple[str, float]] = set()
    for p, digest, i, row in _iter_wd_bindings(ctx, "2048_units"):
        qid = row["id"]["value"].split("/")[-1]
        u = row["unit"]["value"].split("/")[-1]
        if u not in UNIT_TO_M:
            continue
        raw_num = row["v"]["value"]
        hm = round(float(raw_num) * UNIT_TO_M[u], 4)
        if not (0.5 <= hm <= 200.0) or (qid, hm) in seen:
            continue
        seen.add((qid, hm))
        by_qid[qid].append((hm, f"{raw_num} ({u})", str(p), digest, i))

    claims: list[dict[str, Any]] = []
    for qid in sorted(by_qid):
        items = sorted(by_qid[qid], key=lambda x: x[0])
        if len(items) <= 1:
            continue
        mapped = _map_entity(ctx, qid)
        if not mapped:
            continue
        sid, eid, country, _ = mapped
        vals = [x[0] for x in items]
        med = sorted(vals)[len(vals) // 2]
        spread = max(vals) - min(vals)
        tol = max(2.0, 0.1 * med)
        exceeds = spread > tol
        _, _, rfile, rsha, idx = items[0]
        claims.append(
            make_claim(
                station_id=sid,
                entity_id=eid,
                country=country,
                attribute="tower_height_m",
                value="|".join(f"{v:.2f}" for v in vals),
                value_unit="m",
                value_precision="multi_value",
                raw_value="; ".join(x[1] for x in items),
                raw_term_id="P2048",
                semantic_scope="wikidata_p2048_multivalued_height",
                source="wikidata_p2048",
                source_kind="crowdsourced_kb",
                source_record_id=f"{qid}:P2048:multi",
                source_station_type="Q39715",
                identity_tier="direct_key",
                identity_basis="qid",
                identity_evidence=f"qid={qid};rep={ctx.entity_is_rep.get(eid, False)}",
                license=WD_LIC,
                license_url=WD_LIC_URL,
                rights_tier="cc0",
                attribution=WD_ATTR,
                source_url=f"https://www.wikidata.org/wiki/{qid}#P2048",
                raw_file=rfile,
                raw_sha256=rsha,
                locator=f"results.bindings[{idx}] (+{len(items) - 1})",
                status="conflict" if exceeds else "candidate",
                quarantine_reason="p2048_spread_exceeds_tolerance"
                if exceeds
                else "multivalued_p2048_within_tolerance",
                baseline_relation="uncompared_candidate",
                conflict_detail=f"spread_m={spread:.3f};tol_m={tol:.3f};values={vals}"
                if exceeds
                else None,
                notes="Dropped by release single-value selector in pipeline/registry.py.",
            )
        )
    return claims
