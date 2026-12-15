"""Tower blocks only. Reuse the existing station links, but verify field ownership."""

import re
import subprocess
from pathlib import Path

import pandas as pd

from pipeline.chronicles.common import html_to_lines
from pipeline.chronicles.extract import US_STATE_NAME_TO_CODE
from .rules import check_only, inventory_fields


def name_key(name):
    name = re.sub(r"\b(?:light|lighthouse|station)\b", "", name.casefold())
    return re.sub("[^a-z0-9]", "", name)


def tower_block(page, index):
    """pdftotext -layout. Ignore all columns except the one headed Existing Historic Tower."""
    starts = [m.start() for m in re.finditer(r"(?m)^[ \t]*Location:", page)] + [len(page)]
    lines = page[starts[index - 1]:starts[index]].splitlines()
    anchors = [(i, line.index("Year Existing Historic Tower")) for i, line in enumerate(lines)
               if "Year Existing Historic Tower Constructed:" in line]
    if len(anchors) != 1:
        return {}, "missing_tower_block"
    start, col = anchors[0]
    if re.search(r"Is there a Newer Tower\?\s*Y\s*E\s*S", " ".join(lines), re.I):
        return {}, "newer_tower"
    fields = {}
    for i, line in enumerate(lines[start + 1:start + 17], start + 2):
        if abs(len(line) - len(line.lstrip()) - col) > 3:
            continue
        text = re.split(r"  +", line.strip(), maxsplit=1)[0]
        if text.startswith(("Original Optic:", "Tower Height:", "Is there", "Current Use:")):
            break
        if text.startswith("Is the Light Operational?"):
            fields["operational"] = (i, text.partition("?")[2].strip())
        else:
            key, _, value = text.partition(":")
            if key in ("Construction Materials", "Markings/Patterns", "Shape", "Relationship to Other Structures"):
                if key in fields:
                    return {}, "multiple_fields"
                fields[key] = (i, value.strip())
    if fields.get("operational", (0, ""))[1] != "YES":
        return {}, "not_explicitly_operational"
    # Leave multiline or truncated material aside. Markings have their own fullmatch.
    if "Construction Materials" in fields:
        i = fields["Construction Materials"][0]
        if fields.get("Markings/Patterns", (-1, ""))[0] != i + 1:
            del fields["Construction Materials"]
    i, marks = fields.get("Markings/Patterns", (0, ""))
    if marks.endswith(" WITHOUT") and i < len(lines) and re.match(r"^\s*LANTERN(?:\s{2,}|$)", lines[i]):
        fields["Markings/Patterns"] = (i, marks + " LANTERN")
    return fields, ""


def nps_links(ctx, inv, links):
    """Keep existing NPS IDs. Check for disagreement with a second exact USCG key."""
    us = ctx.us.copy()
    us["key"] = us.name.map(name_key)
    keys = ["region", "key"]
    us = us[us.groupby(keys).station_id.transform("nunique").eq(1)]
    us = us[us.structure_type.eq("LT HOUSE") & us.status.eq("listed") & us.aid_subtype.eq("FX")]
    us = us[(us.entity_id == us.light_id) | (us.accepted.eq(True) &
            us.evidence.isin(["catalog", "both", "admiralty"]) & us.meters.le(100))]
    us = us.sort_values("record_id").drop_duplicates(keys)
    candidates = inv.assign(region=inv.region.map(US_STATE_NAME_TO_CODE), key=inv.name.map(name_key))
    candidates = candidates.drop_duplicates(keys, keep=False).reset_index().merge(
        us[keys + ["station_id", "record_id"]], on=keys, validate="1:1"
    ).set_index("inventory_id")
    linked = ctx.stations.dropna(subset=["nps_inventory_id"])
    if not linked.nps_inventory_id.is_unique:
        raise ValueError("Non-unique NPS station links")
    known = dict(zip(linked.nps_inventory_id, linked.index))
    ctx.stats["nps94_station_links"] = len(linked)
    ctx.stats["nps94_navcen_exact_candidates"] = len(candidates)
    for ref, item in inv.iterrows():
        station = known.get(ref)
        alt = candidates.loc[ref] if ref in candidates.index else None
        if item.multiple or (station and alt is not None and station != alt.station_id):
            ctx.skip("nps94", "multiple_or_conflicting_link")
            continue
        if station is None:
            if (alt is None or alt.station_id in linked.index or len(alt.key) < 5
                    or (ref in links.index and pd.notna(links.loc[ref].entity_id))):
                ctx.skip("nps94", "no_unique_link")
                continue
            station = alt.station_id
            basis = "NPS94+NAVCEN:" + alt.record_id
        elif ref == "NPS94-284-1" and station == "wd:Q2508238":
            basis = "Hatteras_review"
        else:
            link = links.loc[ref]
            if (not link.same_name or link.entity_id != station
                    or not (station == "us_nps_nrhp:" + link.source_id or link.m <= 125)):
                ctx.skip("nps94", "link")
                continue
            basis = "NPS94+NRHP:" + link.source_id
        row = ctx.stations.loc[station]
        if name_key(item["name"]) != name_key(row["name"]) or row.country != "US":
            ctx.skip("nps94", "name_or_country")
            continue
        yield ref, station, basis


def nps(ctx):
    # The prior material field uses first regex hit across a two-column layout,
    # which can be a newer tower or keeper's quarters. Re-read only the PDF text.
    path = Path("data/raw/history/us1994.pdf")
    meta = ctx.meta(path)
    if meta["sha256"] != "076c74b6a8645a90c7cf0b47e022555065671ad6bd11cac0cb1a0e3a34a516eb":
        raise ValueError("Review NPS layout")
    pages = subprocess.check_output(["pdftotext", "-layout", str(path), "-"]).decode().split("\f")
    ctx.stats["pdftotext"] = subprocess.check_output(["pdftotext", "-v"], stderr=subprocess.STDOUT).decode().splitlines()[0]
    inv = ctx.table("history/nps_inventory").set_index("inventory_id")
    links = ctx.table("history/nps_links").set_index("inventory_id")
    if not inv.index.is_unique or not links.index.is_unique:
        raise ValueError("Duplicate NPS inventory ID")
    ctx.stats["nps94_inventory"] = len(inv)
    for ref, station, basis in nps_links(ctx, inv, links):
        _, n, index = ref.split("-")
        fields, reason = tower_block(pages[int(n) - 1], int(index))
        if reason:
            ctx.skip("nps94", reason)
            continue
        material = "Construction Materials"
        markings = "Markings/Patterns"
        claims = inventory_fields(*(fields.get(k, (None, ""))[1] for k in
                                   (material, markings, "Relationship to Other Structures", "Shape")))
        side = check_only(fields.get(material, (None, ""))[1],
                          fields.get("Relationship to Other Structures", (None, ""))[1])
        if side and "material" not in claims:
            claims["material"] = side
        else:
            side = ""
        if not claims:
            ctx.skip("nps94", "no_unambiguous_field")
        for attr, value in claims.items():
            key = markings if attr == "style" else material
            line, evidence = fields[key]
            ctx.add(station, "nps94", ref, attr, value, evidence, path,
                    f"PDF p.{n}, Location #{index}, line +{line - 1}, {key}", basis,
                    url=meta["url"] + "#page=" + n,
                    reason="component_not_isolated" if attr == "material" and side else "")


FIELD = re.compile(r"^(Station Established|Year (?:Current(?:/Last)?|Present) Tower(?:\(s\))? First Lit|Operational|Deactivated|"
                   r"Construction Materials?|Tower Shape|Markings(?:/Pattern)?|Relationship to Other Structures?)"
                   r"\s*[:?]\s*(.*)$", re.I)


def historian_block(lines, name):
    """Exact unique heading and local structured record. Never use a narrative mention."""
    starts = [i for i, line in enumerate(lines) if line.casefold() == name.casefold()]
    if len(starts) != 1:
        return {}, "heading"
    start = starts[0]
    # The upstream flag misses e.g. page-end credits in Alaska and California.
    if any(re.search(r"(?:historical information|history).*?(?:on|of) this page.*?(?:by|courtesy)", ln, re.I)
           for ln in lines):
        return {}, "page_credit"
    for offset, line in enumerate(lines[start + 1:], 1):
        if offset > 4 and re.match(r"^(?:location|lighthouse name|address):", line, re.I):
            break
        if re.search(r"courtesy|volunteer|researched|submitted by|provided by|compiled by|copyright|written by|drafted by", line, re.I):
            return {}, "block_credit"
    if re.search(r"\b(?:old|former|original|twin|lights|towers|destroyed)\b", name, re.I):
        return {}, "ambiguous_heading"
    fields = {}
    for i, line in enumerate(lines[start + 1:start + 22], start + 2):
        if re.match(r"(?:historical|photograph|keepers|sources|original (?:lens|optic)|foghorn|"
                    r".*\b(?:lights?|lighthouse)(?: station)?$)", line, re.I):
            break
        match = FIELD.fullmatch(line)
        if not match:
            continue
        key = match[1].casefold()
        if key.startswith("year "):
            key = "tower"
        elif key.startswith("markings"):
            key = "markings"
        else:
            key = key.removesuffix("s")
        if key in fields:
            return {}, "multiple_fields"
        fields[key] = (i, match[2].strip())
    if not re.fullmatch(r"\d{4}", fields.get("tower", (0, ""))[1]):
        return {}, "no_single_current_tower_field"
    if fields.get("operational", (0, ""))[1].lower().strip(".") != "yes":
        return {}, "not_explicitly_operational"
    if fields.get("deactivated", (0, ""))[1].lower() not in {"", "none", "n/a", "no"}:
        return {}, "deactivation_mentioned"
    if "station established" not in fields:
        return {}, "incomplete_block"
    return fields, ""


def historian(ctx):
    raw = ctx.table("chronicles/stations_chronicles")
    records = raw[raw.source.eq("uscg_historian_wayback")]
    ctx.stats["historian_inventory"] = len(records)
    for file, group in records.groupby("raw_file", sort=True):
        path = Path(file)
        meta = ctx.meta(path)
        lines = html_to_lines(path.read_text(errors="replace"), drop_nav=False)
        for r in group.itertuples():
            if (pd.isna(r.open_redistribution_ok) or not r.open_redistribution_ok
                    or pd.notna(r.source_attribution) or r.license != meta["license"]
                    or not r.license.startswith("U.S. Federal Government work")):
                ctx.skip("historian", "restricted_or_attributed")
                continue
            if (r.match_status != "matched_high" or r.match_method != "region_exact_name"
                    or r.station_kind != "lighthouse" or r.raw_sha256 != meta["sha256"]
                    or r.archive_url != meta["archive_url"] or path.stem != "LH" + r.region_or_state
                    or name_key(r.station_name) != name_key(r.pharos_name)):
                ctx.skip("historian", "link")
                continue
            fields, reason = historian_block(lines, r.station_name)
            if reason:
                ctx.skip("historian", reason)
                continue
            claims = inventory_fields(*(fields.get(k, (None, ""))[1] for k in
                                       ("construction material", "markings", "relationship to other structure", "tower shape")))
            side = check_only(fields.get("construction material", (None, ""))[1],
                              fields.get("relationship to other structure", (None, ""))[1])
            if side and "material" not in claims:
                claims["material"] = side
            else:
                side = ""
            if not claims:
                ctx.skip("historian", "no_unambiguous_field")
            for attr, value in claims.items():
                key = "markings" if attr == "style" else "construction material"
                i, evidence = fields[key]
                ctx.add(r.entity_id, "historian", r.chronicle_id, attr, value, evidence, path,
                        f"{r.station_name} / html_to_lines[{i - 1}] / {key}", r.match_method,
                        url=r.archive_url, reason="component_not_isolated" if attr == "material" and side else "")
