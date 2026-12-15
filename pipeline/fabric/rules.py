"""Closed vocabularies for the subject of each claim. No visual labels here."""

import re
from collections import defaultdict
from itertools import combinations

# Each subtype has at most one parent. A common family is NOT enough for agreement.
PARENT = {
    "steel": "metal", "aluminium": "metal", "iron": "metal",
    "cast_iron": "iron", "wrought_iron": "iron",
    "granite": "stone", "limestone": "stone", "sandstone": "stone",
    "brownstone": "sandstone", "basalt": "stone",
    "reinforced_concrete": "concrete",
}
MATERIAL = {
    "brick": "brick", "red brick": "brick", "yellow brick": "brick",
    "wood": "wood", "wooden": "wood", "wood frame": "wood",
    "steel": "steel", "steel plate": "steel", "steel plates": "steel",
    "iron": "iron", "cast iron": "cast_iron", "cast iron plate": "cast_iron",
    "cast iron plates": "cast_iron", "wrought iron": "wrought_iron",
    "metal": "metal", "aluminum": "aluminium", "aluminium": "aluminium",
    "granite": "granite", "granite blocks": "granite", "granite block": "granite",
    "concrete": "concrete", "concrete block": "concrete",
    "reinforced concrete": "reinforced_concrete",
    "stone": "stone", "dressed stone": "stone", "fieldstone": "stone",
    "rubble stone": "stone", "rubblestone": "stone",
    "limestone": "limestone", "sandstone": "sandstone",
    "brownstone": "brownstone", "basalt": "basalt",
    "fiberglass": "fibreglass", "fibreglass": "fibreglass",
}
SYSTEM = {
    "framework": "open_framework", "skeleton": "open_framework",
    "skeletal": "open_framework", "lattice": "open_framework",
    "masonry": "masonry", "wood frame": "wood_frame",
}
# In NPS and USCG tower MARKINGS only. Architectural Style is often a keeper's house.
STYLE = re.compile(
    r'(?:(?:WHITE|UNPAINTED) )?"?(ART DECO|ART MODERNE|GOTHIC|ITALIANATE)"?'
    r'(?: TOWER(?: (?:ON|O N)(?: ITALIANATE DWELLING)?| WITH BLACK LANTERN)?'
    r'| W/LANTERN| WITHOUT LANTERN)?', re.I,
)
WORDS = {
    "white", "yellow", "gray", "grey", "green", "blue", "red", "black",
    "dark", "light", "orange", "brown", "unpainted", "buff", "colored",
    "round", "square", "circular", "octagonal", "pentagonal", "hexagonal",
    "rectangular", "cylindrical", "conical", "polygonal", "triangular",
    "truncated", "tapered", "tapering", "pyramidal", "four", "three",
    "sided", "tripod", "tubular", "quadrangular", "striped",
}
TERMS = re.compile(r"\b(?:" + "|".join(sorted(MATERIAL.keys() | SYSTEM.keys(), key=lambda x: (-len(x), x))) + r")\b")
UNSAFE = re.compile(
    r"\b(?:old|formerly|former|original|previous|temporary|disused|abandoned|"
    r"ruins?|replaced|destroyed|dismantled|replica|newer|towers|wreck|buoy|"
    r"beacons?|two|twin|imitation|faux|painted to resemble)\b", re.I,
)


def ancestors(value):
    chain = [value]
    while value in PARENT:
        value = PARENT[value]
        chain.append(value)
    return chain


def compatible(a, b):
    return a in ancestors(b) or b in ancestors(a)


def construction(text):
    """Entire single-material inventory field, never a token within a sentence."""
    t = re.sub(r"\bw o o d\b", "wood", text.casefold().strip(" ."))
    claims = {}
    if t in MATERIAL:
        claims["material"] = MATERIAL[t]
    if t in SYSTEM:
        claims["structural_system"] = SYSTEM[t]
    return claims


def tower_phrase(text):
    """Only a single affirmative, adjectival tower phrase. Ignore everything after tower."""
    if UNSAFE.search(text) or len(re.findall(r"\btower\b", text, re.I)) != 1:
        return {}
    # No transfer across a clause, noun, preposition or potentially ambiguous colour.
    head = re.split(r"\btower\b", text.casefold())[0].strip()
    head = re.sub(r"^(?:(?:(?:tr|nr|ng|nw|nb|sg|krw) )?on |atop of )", "", head)
    if re.search(r"\b(?:stone|brick|metal|iron|concrete)[ -](?:colou?red|colou?r|red|gray|grey|brown|like|painted)\b", head):
        return {}
    head = re.sub(r"[,\s-]+", " ", head).strip()
    if not head or not set(TERMS.sub(" ", head).split()) <= WORDS:
        return {}
    claims = {}
    for term in TERMS.findall(head):
        for attr, value in construction(term).items():
            if attr in claims:
                return {}
            claims[attr] = value
    if "material" in claims and "structural_system" in claims:
        if claims["structural_system"] == "open_framework" and ancestors(claims["material"])[-1] in {"brick", "stone", "concrete"}:
            return {}
    return claims


def inventory_fields(material, markings, relation, shape):
    """Report a style only if explicitly present in the tower's own markings."""
    claims = {}
    if not shape or re.search(r"\b(?:house|dwelling|building only|pole|mast|post|lantern only|front|rear|towers)\b", shape, re.I):
        return claims
    if relation.casefold() == "separate":
        claims.update(construction(material))
    if m := STYLE.fullmatch(markings.strip()):
        claims["style"] = m[1].casefold().replace(" ", "_")
    return claims


def check_only(text, relation):
    """Possible materials may prompt review but cannot supply positive evidence."""
    if relation.casefold() not in {"separate", "attached"}:
        return ""
    parts = re.split(r"/| and | with ", text.casefold().replace(" w/", "/"))
    values = set()
    for component in parts:
        part = component.strip().removesuffix(" lining")
        if part in {"stucco", "stuccoed"}:
            continue
        value = construction(part).get("material")
        if value is None:
            return ""
        values.add(value)
    return "|".join(sorted(values))


def adjudicate(rows):
    """Reject every plausible conflicting assertion for a station and attribute.

    A rejected/weak link never votes. Compatible parent and subtype remain separate
    observations. Incompatible broad classes across system/material are also held.
    """
    stations = defaultdict(lambda: defaultdict(list))
    checks = defaultdict(list)
    for row in rows:
        if not row["reason"]:
            stations[row["station_id"]][row["attribute"]].append(row)
        elif row["reason"] == "component_not_isolated":
            checks[row["station_id"]].append(row)
    for station, groups in stations.items():
        for claims in groups.values():
            vals = {c["value"] for c in claims}
            if any(not compatible(a, b) for a, b in combinations(vals, 2)):
                for c in claims:
                    c["reason"] = "conflicting_values"
        materials = groups.get("material", [])
        systems = groups.get("structural_system", [])
        for check in checks[station]:
            if any(not any(compatible(x, c["value"]) for x in check["value"].split("|"))
                   for c in materials):
                check["reason"] = "check_mixed_field"
                for c in materials:
                    c["reason"] = c["reason"] or "check_mixed_field"
        for m in materials:
            family = ancestors(m["value"])[-1]
            if any(
                (s["value"] == "open_framework" and family in {"brick", "concrete", "stone"})
                or (s["value"] == "masonry" and family in {"metal", "wood", "fibreglass"})
                or (s["value"] == "wood_frame" and family != "wood")
                for s in systems
            ):
                for c in materials + systems:
                    c["reason"] = c["reason"] or "check_material_vs_system"
