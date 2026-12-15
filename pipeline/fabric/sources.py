"""Offline adapters. Every hydrographic statement is checked against its raw field."""

import csv
import json
import re
from pathlib import Path

import pandas as pd

from pipeline.chronicles.common import html_to_lines
from .rules import tower_phrase


def light_reason(r):
    if r.source == "nga" and (r.delete_flag != "N" or r.removal != "N"):
        return "nga_delete_or_removal_flag"
    if r.source == "uscg" and (r.status != "listed" or r.aid_subtype != "FX"):
        return "not_listed_fixed"
    if r.source == "uscg" and r.structure_type in {"SPINDLE", "BUILDING", "NAVAID POLE"}:
        return "check_structure_type"
    if r.entity_id != r.light_id:
        if (pd.isna(r.accepted) or not r.accepted or r.conflict or r.floating_replacement
                or r.evidence not in {"admiralty", "catalog", "both"} or not r.meters <= 100):
            return "uncertain_light_link"
    if re.search(r"\b(?:deactivated|removed|replaced|destroyed|discontinued|temporary|extinguished|"
                 r"ruins?|disused|wreck|buoy|daybeacon|warning|old tower|former)\b",
                 f"{r.name} {r.remarks}", re.I):
        return "check_service_or_subject"
    return ""


def marlin_rows(path, indices):
    """Read the one-line Marlin seed incrementally, retaining only the selected fields."""
    rows = {}
    decoder = json.JSONDecoder()
    prefix = '{"ngalol":['
    with path.open(encoding="utf-8") as file:
        if file.read(len(prefix)) != prefix:
            raise ValueError("Marlin layout changed")
        tail = ""
        i = 0
        for block in iter(lambda: file.read(256 * 1024), ""):
            data = tail + block
            pos = 0
            while pos < len(data):
                if data[pos] == ",":
                    pos += 1
                try:
                    row, pos = decoder.raw_decode(data, pos)
                except json.JSONDecodeError:
                    break  # Read the rest of this record in the next block.
                if i in indices:
                    rows[i] = {k: row[k] for k in ("structure", "deleteFlag", "removeFromList")}
                i += 1
            tail = data[pos:]
            if len(tail) > 256 * 1024:
                raise ValueError("Unexpected Marlin record")
    if tail.strip() != "]}" or rows.keys() != indices:
        raise ValueError("Missing or malformed Marlin records")
    return rows


def hydro(ctx):
    lights = ctx.table("global/lights", columns=[
        "source", "region", "name", "record_id", "row_number", "raw_file", "license",
        "source_id", "entity_id", "light_id", "structure", "remarks", "status",
        "aid_subtype", "structure_type", "llen_uid", "accepted", "conflict", "evidence",
        "floating_replacement", "meters", "delete_flag", "removal",
    ])
    if not lights.record_id.is_unique or not set(lights.entity_id) <= ctx.members.keys():
        raise ValueError("Missing or duplicate hydrographic identity")
    ctx.stats["hydro_rows"] = lights.source.value_counts().to_dict()
    ctx.stats["hydro_stations"] = lights.entity_id.map(ctx.members).nunique()
    us = lights[lights.source.eq("uscg")].copy()
    us["station_id"] = us.entity_id.map(ctx.members)
    ctx.us = us
    ambiguous = us.groupby(["name", "region"]).station_id.transform("nunique").gt(1)
    for station in us[ambiguous].station_id:
        ctx.blocked[station] = "duplicate_state_light_name"
    for file, group in lights.groupby("raw_file"):
        path = Path("data/raw") / file
        meta = ctx.meta(path)
        nga = file == "nga/marlin.json"
        expected = ("nga", "NGA Marlin historical", "NGA Marlin seed (historical)") if nga else ("uscg", "USCG NAVCEN", "USCG")
        if set(group.source) != {expected[0]} or set(group.license) != {expected[1]} or meta["license"] != expected[2]:
            raise ValueError(f"Unexpected hydrographic source {path}")
        raw = marlin_rows(path, set(group.row_number)) if nga else json.loads(path.read_bytes())["features"]
        for r in group.itertuples():
            i = r.row_number
            if nga:
                original = raw[i]
                desc = original["structure"]
                locator = f"ngalol[{i}].structure / {r.source_id}"
                if (r.delete_flag, r.removal) != (original["deleteFlag"], original["removeFromList"]):
                    raise ValueError(locator)
            else:
                original = raw[i]["properties"]
                desc = original["STRUCTURE_REMARK"]
                locator = f"features[{i}].properties.STRUCTURE_REMARK / LLEN_UID {r.llen_uid}"
                if r.llen_uid != str(original["LLEN_UID"]):
                    raise ValueError(locator)
            if desc != (None if pd.isna(r.structure) else r.structure):
                raise ValueError(f"Stale structure at {locator}")
            claims = tower_phrase(desc or "")
            if not claims:
                ctx.skip(r.source, "no_unambiguous_phrase")
                continue
            for attr, value in claims.items():
                ctx.add(r.entity_id, r.source, r.record_id, attr, value, desc.strip(), path,
                        locator, "self" if r.entity_id == r.light_id else r.evidence,
                        reason=light_reason(r), flag=r.delete_flag if nga else "")
        del raw


# Deliberately literal reviewed excerpts. No recognition of a material mentioned
# elsewhere in the same narrative. The scanner verifies field, row and substring.
MERIMEE = {
    "PA00135278": ("granite", "La tour en granit, légèrement tronconique"),
    "PA13000042": ("stone", "Le phare est une tour-colonne légèrement tronconique, en maçonnerie de pierres apparentes"),
    "PA2B000014": ("stone", "une tour cylindrique en maçonnerie de pierres"),
    "PA33000113": ("brick", "une tour carrée en briques avec chaînage d'angle et soubassement en pierre"),
    "PA33000123": ("masonry", "une tour carrée en maçonnerie avec chaînage d'angle en pierres"),
    "PA66000035": ("metal", "une tourelle métallique construite sur un socle hexagonal, en pierre de taille"),
    "PA44000049": ("granite", "La tour, légèrement tronconique, est bâtie en pierre de taille de granit"),
    "PA27000079": ("granite", "La tour tronconique est construite au centre, selon un plan octogonal, en granite et pierre de taille"),
    "PA30000089": ("stone", "la tour carrée en maçonnerie de pierre apparente"),
    "PA13000064": ("reinforced_concrete", "Le fût est construit en béton armé"),
    "PA27000083": ("stone", "La tour, en pierre de taille et haute de 14 mètres"),
    "PA76000090": ("concrete", "sous forme d'une tour octogonale en béton"),
    "PA44000050": ("granite", "la tour cylindrique est construite en maçonnerie de pierre de taille de granit"),
    "PA29000085": ("concrete", "La mise en oeuvre de la tour emploie un nouveau procédé de coulée du béton"),
    "PA97500011": ("metal", "le phare fut entièrement recouvert d'une chemise de béton. La tour métallique reste visible à l'intérieur"),
    "PA17000092": ("stone", "Le phare est une tour carrée en pierre de taille, à l'architecture d'ordre classique"),
}

NATIONAL = {
    "fr_merimee": "Licence Ouverte 2.0 (Etalab / Ministère de la Culture POP Mérimée)",
    "no_kystverket": "NLOD-2.0 (Kystverket Navigasjonsinstallasjoner - Lys)",
    "ca_ccg_notmar": "Open Government Licence - Canada (Canadian Coast Guard List of Lights)",
}


def norwegian(path, group):
    features = json.loads(path.read_bytes())["features"]
    by_id = {f["attributes"]["objectid"]: (i, f["attributes"]) for i, f in enumerate(features)}
    for r in group.itertuples():
        i, data = by_id[int(r.source_id.removeprefix("KYST_"))]
        phrase = data["underbygg_type"]
        value = {"Støpejernstårn": "cast_iron", "Stein tårn": "stone"}.get(phrase)
        if value and data["nfs_status"] == "Operativ" and data["sjomerke_nr"] == r.national_id:
            yield r, "material", value, phrase, f"features[{i}].attributes.underbygg_type / {r.source_id}"


def canadian(path, group):
    rows = re.findall(r"<tr\b[^>]*>(.*?)</tr>", path.read_text(), re.I | re.S)
    for r in group.itertuples():
        phrase = r.structure_desc.partition("|")[0].strip()
        claims = tower_phrase(phrase)
        if claims:
            label = r.national_id.split("-", 1)[1]
            found = [i for i, row in enumerate(rows) if phrase in row and html_to_lines(row)[:1] == [label]]
            if len(found) == 1:
                for attr, value in claims.items():
                    yield r, attr, value, phrase, f"tr[{found[0]}] / {r.national_id} / Description"


def french(path, group):
    links = {r.national_id: r for r in group.itertuples() if r.national_id in MERIMEE}
    if set(links) != set(MERIMEE):
        raise ValueError("Recheck Mérimée links")
    with path.open(encoding="utf-8") as stream:
        for i, row in enumerate(csv.DictReader(stream, delimiter="|")):
            key = row["Reference"]
            if key not in links:
                continue
            value, phrase = MERIMEE[key]
            if row["Historique"].count(phrase) != 1:
                raise ValueError(f"Recheck tower excerpt {key}")
            attr = "structural_system" if value == "masonry" else "material"
            r = links.pop(key)
            locator = f"record[{i}] / {key} / Historique"
            if key == "PA17000092":
                if row["Commune_forme_index"] != "Saint-Georges-de-Didonne":
                    raise ValueError("Check registered commune")
                yield r, "style", "classical", phrase, locator
            yield r, attr, value, phrase, locator
    if links:
        raise ValueError("Missing Mérimée records")


def national(ctx):
    links = ctx.table("global/national_links")
    for source, read in (("no_kystverket", norwegian), ("ca_ccg_notmar", canadian), ("fr_merimee", french)):
        data = links[links.source.eq(source)]
        ctx.stats[source + "_inventory"] = len(data)
        for file, group in data.groupby("raw_file"):
            path = Path(file)
            meta = ctx.meta(path)
            if (set(group.license) != {NATIONAL[source]} or meta["license"] != NATIONAL[source]
                    or set(group.raw_sha256) != {meta["sha256"]}):
                raise ValueError(f"Source or licence drift: {file}")
            # Phare du Port is named after the registered commune in the global table.
            municipal = (group.source_id.eq("MERIMEE_PA17000092") & group.entity_id.eq("wd:Q3378425")
                         & group.m.le(25) & group.gap.ge(2500))
            if municipal.any() and ctx.stations.loc["wd:Q3378425", "name"] != "Phare de Saint-Georges-de-Didonne":
                raise ValueError("Manual municipality match changed")
            linked = group[group.join_type.eq("matched") & group.m.le(100) & (group.similarity.ge(90) | municipal)]
            ctx.skip(source, "link", len(group) - len(linked))
            seen = set()
            for r, attr, value, phrase, locator in read(path, linked):
                seen.add(r.source_id)
                basis = "commune_review" if r.national_id == "PA17000092" else "national_links:matched"
                ctx.add(r.entity_id, source, r.source_id, attr, value, phrase, path,
                        locator, basis, url=r.url)
            ctx.skip(source, "no_unambiguous_field", len(linked) - len(seen))


def item_context(ctx):
    """CC0 sanity check only. Truthy Wikidata claims have no qualifiers here."""
    seen = set()
    for prop, attr in (("149", "style"), ("186", "material")):
        for prefix in ("", "extra_"):
            path = Path(f"data/raw/wikidata/{prefix}{prop}.json")
            if ctx.meta(path)["license"] != "CC0":
                raise ValueError("Unknown item licence")
            for i, row in enumerate(json.loads(path.read_bytes())["results"]["bindings"]):
                qid, obj = (row[k]["value"].split("/")[-1] for k in ("id", "v"))
                key = qid, prop, obj
                if key in seen:
                    continue
                seen.add(key)
                ctx.add("wd:" + qid, "wikidata", f"{qid}:P{prop}:{obj}", attr, obj,
                        f"{qid} wdt:P{prop} {obj}", path, f"results.bindings[{i}]", "qid",
                        url=f"https://www.wikidata.org/wiki/{qid}#P{prop}",
                        reason="item_without_tower_qualifiers")
