"""Conservative Place-of-Loss parser for 19th-century Irish maritime casualties (ie_nms_wiid).

Strictly parses ONLY the explicit `location_desc` (WIID `Place of Loss`) field.
NEVER reads `vessel_name`, `voyage_from`, `voyage_to`, or narrative `description_snippet`.
Explicitly detects and rejects:
  - Unknown / missing / lost-at-sea records
  - Voyage / route / between-ports / en-route statements
  - Refuge ports ("at sea - put into <port>", "towed into", "washed ashore")
  - Source uncertainty markers ("?", "(?)", "(probably)", "(supposed)")
  - Bare Irish county names or county-town homonyms ("Cork", "Wexford, near", "Dublin, off")
  - Coarse seas / channels / national coast ("Irish Sea", "South Coast of Ireland, off")
  - Explicit foreign / GB-mainland / overseas locations
  - Alternative conflicting "A or B" clauses
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from pipeline.irish_places.config import (
    ALL_IRISH_COUNTIES,
    COMPASS_BEARINGS_DEG,
    IRISH_COUNTY_ALIASES,
    MAX_OFFSHORE_DIRECTED_OFFSET_KM,
    MAX_OFFSHORE_UNDIRECTED_OFFSET_KM,
)
from pipeline.irish_places.gazetteer import normalize_toponym

# Embedded DMS coordinate stripper (used ONLY for anti-leakage held-out validation on pre-located records)
RE_EMBEDDED_DMS = re.compile(
    r"(?:c\.?\s*)?\b\d{1,2}\s*[°º]?\s*\d{1,2}(?:\.\d+)?\s*['’]?\s*(?:\d{1,2}(?:\.\d+)?\s*[\"”]?)?\s*[NS]\.?\s*[,/]?\s*"
    r"(?:long\.?\s*)?\d{1,3}\s*[°º]?\s*\d{1,2}(?:\.\d+)?\s*['’]?\s*(?:\d{1,2}(?:\.\d+)?\s*[\"”]?)?\s*[EW]\.?(?:\s*PA\b)?\.?",
    re.I,
)

# Pure coordinate-only location_desc (e.g. "c.55º 40' N., long. 9º 30' W." or "c.49º N., Long. 8º 50' W.")
RE_COORD_ONLY = re.compile(
    r"^(?:c\.?\s*|ca\.?\s*|approx\.?\s*)?\d{1,2}\s*[°º]\s*(?:\d{1,2}\s*['’]?\s*)?[NS]\.?\s*,?\s*(?:long\.?\s*)?\d{1,3}\s*[°º]\s*(?:\d{1,2}\s*['’]?\s*)?[EW]\.?\s*$",
    re.I,
)

RE_UNKNOWN = re.compile(
    r"^(?:unknown|not\s+known|not\s+stated|n/?a|missing(?:\s*/\s*not\s+heard\s+of)?|not\s+heard\s+of|"
    r"never\s+heard\s+of|lost\s+at\s+sea|foundered\s+at\s+sea|abandoned\s+at\s+sea|run\s+down\s+at\s+sea|"
    r"at\s+sea|offshore|off\s+shore|irish\s+waters|path\s+of\s+the\s+transatlantic\s+steamships|\?+|\-+|)$",
    re.I,
)

RE_SOURCE_UNCERTAINTY = re.compile(
    r"\?|\(\s*(?:probably|supposed|not\s+identified|unidentified|doubtful|uncertain|possibly)\s*\)|\b(?:probably|supposed\s+near)\b",
    re.I,
)

RE_NAUTICAL_Q = re.compile(r"\(\s*nautical\s*\?\s*\)|nautical\s*\(\s*\?\s*\)", re.I)

RE_VOYAGE_OR_ROUTE = re.compile(
    r"\b(?:en\s+route|on\s+route|bound\s+(?:for|to|from)|sailed\s+from|on\s+(?:a\s+)?voyage|"
    r"on\s+passage|voyage\s+from|passage\s+from|homeward\s+bound|outward\s+bound|transatlantic|"
    r"missing\s*/\s*not\s+heard|not\s+heard\s+of|overdue)\b",
    re.I,
)

RE_REFUGE_OR_AT_SEA = re.compile(
    r"\b(?:at\s+sea\s*[-–,]?\s*put\s+into|put\s+into|towed\s+(?:in)?to|brought\s+(?:in)?to|"
    r"carried\s+into|taken\s+into|arrived\s+at|made\s+for|ran\s+for|bore\s+up\s+for|"
    r"washed\s+ashore|wreckage\s+(?:found|washed)|abandoned\s+at\s+sea|foundered\s+at\s+sea|lost\s+at\s+sea)\b",
    re.I,
)

# Harmless parenthetical notes that do NOT alter the primary loss place (stripped AFTER checking refuge/uncertainty!)
RE_HARMLESS_PAREN = re.compile(
    r"\(\s*(?:stranded|on\s+shore|ashore|grounded|aground|struck(?:\s+on)?|leaky|total\s+loss|"
    r"later\s+towed\s+to\s+[^)]+|towed\s+(?:in)?to\s+[^)]+|wreckage\s+(?:found|washed)[^)]*|"
    r"pieces\s+of\s+wreckage[^)]*|check\s+co-?or[^)]*|have\s+put\s+down[^)]*|nautical\??|[nsew]|in|off)\s*\)",
    re.I,
)

# Explicit foreign / Great Britain mainland / overseas places (carefully excluding Irish homonyms: India Bank, River Barrow, Baltimore Cork, Newport Mayo, Bangor Down, Milford Donegal)
RE_FOREIGN_EXPLICIT = re.compile(
    r"\b(?:england|wales|scotland|isle\s+of\s+man|great\s+britain|united\s+kingdom|"
    r"liverpool|holyhead|anglesey|cornwall|devon|devonshire|lancashire|cumberland|cheshire|"
    r"ayrshire|argyll|galloway|kintyre|hebrides|orkney|shetland|islay|arran|bishops?\s+rock|"
    r"scilly|isles?\s+of\s+scilly|lundy|bardsey|smalls|south\s+stack|goodwin\s+sands?|"
    r"milford\s+haven|cardiff|swansea|bristol|plymouth|falmouth|penzance|land'?s\s+end|lizard|"
    r"whitehaven|workington|maryport|fleetwood|preston|garston|birkenhead|chester|exeter|"
    r"glasgow|greenock|troon|ardrossan|ayr|stranraer|campbeltown|oban|aberdeen|dundee|leith|"
    r"london|dover|portsmouth|southampton|isle\s+of\s+wight|hull|sunderland|newcastle\s+on\s+tyne|shields|"
    r"mersey|solway|firth\s+of\s+clyde|firth\s+of\s+forth|river\s+tyne|river\s+humber|river\s+thames|"
    r"english\s+channel|bristol\s+channel|north\s+sea|bay\s+of\s+biscay|mediterranean|gibraltar|"
    r"france|french\s+coast|brittany|normandy|ushant|cherbourg|le\s+havre|bordeaux|nantes|calais|boulogne|"
    r"spain|spanish\s+coast|cadiz|bilbao|corunna|finisterre|portugal|lisbon|oporto|st\.?\s*ubes|setubal|"
    r"holland|netherlands|belgium|antwerp|rotterdam|germany|hamburg|bremen|memel|danzig|baltic|"
    r"norway|sweden|denmark|iceland|greenland|russia|archangel|cronstadt|italy|sicily|catania|naples|genoa|leghorn|greece|turkey|"
    r"america|united\s+states|u\.?\s*s\.?\s*a?\.?(?!\w)|new\s+york|boston|philadelphia|savannah|charleston|new\s+orleans|"
    r"canada|nova\s+scotia|new\s+brunswick|quebec|montreal|halifax|cape\s+breton|newfoundland|grand\s+banks|labrador|st\.?\s*lawrence|"
    r"west\s+indies|cuba|jamaica|barbados|trinidad|bermuda|bahamas|st\.?\s*croix|haiti|demerara|"
    r"brazil|argentina|chile|peru|cape\s+horn|falkland|australia|melbourne|sydney|new\s+zealand|"
    r"africa|cape\s+of\s+good\s+hope|azores|madeira|canary\s+islands|cape\s+verde|china|japan|ceylon|calcutta|bombay)\b",
    re.I,
)

# Broad sea / ocean / national coast terms
COARSE_SEA_AND_COAST_SET: frozenset[str] = frozenset({
    "irish sea", "irish channel", "saint georges channel", "st georges channel", "georges channel",
    "north channel", "celtic sea", "atlantic", "atlantic ocean", "north atlantic",
    "coast of ireland", "irish coast", "ireland", "the coast of ireland",
    "south coast of ireland", "east coast of ireland", "west coast of ireland", "north coast of ireland",
    "southwest coast of ireland", "south west coast of ireland",
    "southeast coast of ireland", "south east coast of ireland",
    "northwest coast of ireland", "north west coast of ireland",
    "northeast coast of ireland", "north east coast of ireland",
    "south of ireland", "east of ireland", "west of ireland", "north of ireland",
    "off ireland", "off coast of ireland", "off the coast of ireland",
    "coast", "off coast", "offshore", "at sea", "irish waters",
})

RE_STRIP_SEA_PREFIX = re.compile(
    r"^(?:irish\s+sea|st\.?\s*george'?s?\s+channel|saint\s+george'?s?\s+channel|north\s+channel|celtic\s+sea|atlantic(?:\s+ocean)?)\s*[,;]\s*",
    re.I,
)

# County token regex: "Co Wexford", "Co. Cork", "County Donegal", "(Co. Clare)"
_COUNTY_PATTERN_NAMES = "|".join(sorted((re.escape(k) for k in IRISH_COUNTY_ALIASES), key=len, reverse=True))
RE_EXPLICIT_CO = re.compile(
    rf"(?:\(\s*)?\b(?:co\.?|county)\s+({_COUNTY_PATTERN_NAMES})\b(?:\s+co\.?)?(?:\s*\))?",
    re.I,
)

# Bare county coast phrases like "Wexford coast", "coast of Co. Wexford", "Donegal coast"
RE_COUNTY_COAST = re.compile(
    rf"^(?:off\s+)?(?:the\s+)?(?:coast\s+of\s+)?(?:(?:co\.?|county)\s+)?({_COUNTY_PATTERN_NAMES})(?:\s+(?:coast|shore|co\.?))?(?:\s*,?\s*(?:off|near|coast|coast\s+of|on\s+the\s+coast|off\s+the\s+coast))?$",
    re.I,
)

# Compass bearing pattern (32-point, longest tokens first)
_BEARING_TOKENS = sorted(COMPASS_BEARINGS_DEG.keys(), key=len, reverse=True)
_BEARING_ALT = "|".join(re.escape(b) for b in _BEARING_TOKENS)

# Distance expression (handles ranges "2-3 miles", "2 to 3 miles", fractions "0.75 mile", "1/2 mile", "½ mile", "6M", "25m", "2.5 cables", "200 yards", "16km")
_NUM_EXPR = r"(?:\d+(?:\.\d+)?|\d+\s*[½¼¾]|\d+\s+\d+/\d+|\d+/\d+|[½¼¾]|one|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty|thirty|forty|fifty)"
_WORD_NUMS: dict[str, float] = {
    "one": 1.0, "two": 2.0, "three": 3.0, "four": 4.0, "five": 5.0,
    "six": 6.0, "seven": 7.0, "eight": 8.0, "nine": 9.0, "ten": 10.0,
    "twelve": 12.0, "fifteen": 15.0, "twenty": 20.0, "thirty": 30.0,
    "forty": 40.0, "fifty": 50.0,
}

RE_DIST_BEARING = re.compile(
    rf"(?:(?P<approx>c\.?|ca\.?|circa\.?|approx\.?|approximately|about|around|nearly|within|over|under)\s*)?"
    rf"(?P<v1>{_NUM_EXPR})(?:\s*(?:-|–|to|or)\s*(?P<v2>{_NUM_EXPR}))?\s*"
    rf"(?P<unit>nautical\s+miles?|statute\s+miles?|miles?|mile|M|m|leagues?|league|km|kilometres?|kilometers?|yards?|yds?\.?|cables?(?:'?s?\s+length)?|cable(?:'?s?\s+length)?)\b"
    rf"(?:\s*(?:to\s+the\s+)?(?P<bearing>{_BEARING_ALT})\b(?:\s*(?:of|from|off|by))?)?"
    rf"(?:\s*(?P<post>of|from|off|out\s+at\s+sea|out|inside|outside|below|above|down\s+the\s+river|up\s+the\s+river)\b)?",
    re.I,
)

# Standalone directional / proximity modifier without numeric distance
RE_CARDINAL_SIDE_OF = re.compile(
    rf"\b(?:to\s+the\s+)?(?P<bearing>{_BEARING_ALT})\b\s*(?:of|side(?:\s+of)?|end(?:\s+of)?|point(?:\s+of)?|part(?:\s+of)?|coast(?:\s+of)?|shore(?:\s+of)?)\b",
    re.I,
)

# Generic structural / sub-feature modifiers that can legitimately anchor to a named coastal parent harbour/island/point
GENERIC_SUBFEATURE_MODIFIERS: frozenset[str] = frozenset({
    "pier", "east pier", "west pier", "north pier", "south pier", "new pier", "old pier",
    "breakwater", "east breakwater", "west breakwater", "north breakwater", "south breakwater",
    "quay", "wharf", "jetty", "slip", "slipway", "dock", "basin", "wall",
    "north wall", "south wall", "east wall", "west wall", "great north wall", "great south wall",
    "harbor", "harbour", "port", "roads", "roadstead", "anchorage", "berth", "channel",
    "beach", "strand", "shore", "on shore", "ashore", "sands", "sandbank", "bar", "reef", "rock", "rocks", "shoal", "shoals", "spit", "ledge", "cliff", "cliffs",
    "entrance", "entrance to", "mouth", "mouth of", "harbor entrance", "west entrance", "east entrance", "north entrance", "south entrance",
    "lighthouse", "light", "lightship", "light vessel", "beacon", "buoy", "coastguard station", "watch house", "custom house",
    "north side", "south side", "east side", "west side", "north end", "south end", "east end", "west end",
    "inside", "outside", "off", "near", "opposite", "abreast", "below", "above", "head", "point",
    "low water mark", "below the low water mark", "at the low water mark", "near the low water mark", "middle",
})


def strip_embedded_dms(text: str) -> str:
    """Remove printed DMS coordinates from held-out validation strings to prevent coordinate leakage."""
    if not text:
        return ""
    s = RE_EMBEDDED_DMS.sub(" ", str(text))
    s = re.sub(r"\s+", " ", s).strip(" ,.;:/-")
    return s


def _parse_num_token(tok: str) -> float | None:
    t = tok.strip().lower()
    if t in _WORD_NUMS:
        return _WORD_NUMS[t]
    frac_map = {"½": 0.5, "¼": 0.25, "¾": 0.75}
    if t in frac_map:
        return frac_map[t]
    m_mix = re.match(r"^(\d+)\s*([½¼¾])$", t)
    if m_mix:
        return float(m_mix.group(1)) + frac_map[m_mix.group(2)]
    m_mix2 = re.match(r"^(\d+)\s+(\d+)/(\d+)$", t)
    if m_mix2 and float(m_mix2.group(3)) != 0:
        return float(m_mix2.group(1)) + float(m_mix2.group(2)) / float(m_mix2.group(3))
    m_fr = re.match(r"^(\d+)/(\d+)$", t)
    if m_fr and float(m_fr.group(2)) != 0:
        return float(m_fr.group(1)) / float(m_fr.group(2))
    try:
        return float(t)
    except ValueError:
        return None


def _unit_to_meters(unit_raw: str, val_mid: float, full_text: str) -> tuple[float, str, bool]:
    """Convert historical distance unit to meters. Returns (meters_per_unit, canonical_unit, has_mile_unit_ambiguity)."""
    u = unit_raw.strip()
    ul = u.lower().rstrip(".")
    if ul.startswith("nautical"):
        return 1852.0, "nautical_mile", False
    if ul.startswith("statute"):
        return 1609.344, "statute_mile", False
    if ul.startswith("mile") or u == "M":
        return 1852.0, "mile_maritime", True
    if u == "m":
        # Empirical WIID check: lowercase 'm' in "25m off", "25m SE", "56m W of" is 19th-c. miles; ">=80m" (e.g. "170m east", "500m SE") is modern meters.
        if val_mid < 80.0 and re.search(rf"\b\d+(?:\.\d+)?\s*m\.?\s+(?:off|from|{_BEARING_ALT})\b", full_text, re.I):
            return 1852.0, "mile_maritime_abbrev_m", True
        return 1.0, "meter", False
    if ul.startswith("league"):
        return 5556.0, "league", True
    if ul.startswith("km") or ul.startswith("kilo"):
        return 1000.0, "km", False
    if ul.startswith("y"):
        return 0.9144, "yard", False
    if ul.startswith("cable"):
        return 185.2, "cable", False
    return 1852.0, ul, True


def _expand_cardinal_abbrevs(text: str) -> str:
    """Safely expand WIID cardinal abbreviations without corrupting possessives like Bullen's Bay."""
    s = text
    s = re.sub(r"(?<![\'’A-Za-z])\bN\.?\s+Bull\b", "North Bull", s)
    s = re.sub(r"(?<![\'’A-Za-z])\bS\.?\s+Bull\b", "South Bull", s)
    s = re.sub(r"(?<![\'’A-Za-z])\bS\.?\s+Bay\b", "South Bay", s)
    s = re.sub(r"(?<![\'’A-Za-z])\bN\.?\s+Bay\b", "North Bay", s)
    s = re.sub(r"(?<![\'’A-Za-z])\bE\.?\s+Pier\b", "East Pier", s, flags=re.I)
    s = re.sub(r"(?<![\'’A-Za-z])\bW\.?\s+Pier\b", "West Pier", s, flags=re.I)
    s = re.sub(r"(?<![\'’A-Za-z])\bN\.?\s+Wall\b", "North Wall", s)
    s = re.sub(r"(?<![\'’A-Za-z])\bS\.?\s+Wall\b", "South Wall", s)
    s = re.sub(r"(?<![\'’A-Za-z])\bE\.?\s+Breakwater\b", "East Breakwater", s, flags=re.I)
    s = re.sub(r"(?<![\'’A-Za-z])\bW\.?\s+Breakwater\b", "West Breakwater", s, flags=re.I)
    s = re.sub(r"(?<![\'’A-Za-z])\bS\.?\s+Arklow\b", "South Arklow", s)
    s = re.sub(r"(?<![\'’A-Za-z])\bN\.?\s+Arklow\b", "North Arklow", s)
    s = re.sub(r"(?<![\'’A-Za-z])\bS\.?\s+Wexford\s+Bay\b", "South Bay", s)
    return s


@dataclass
class ParsedClause:
    raw_clause: str
    cleaned_clause: str
    pre_rejection_reason: str | None = None
    county_hints: list[str] = field(default_factory=list)
    place_segments: list[str] = field(default_factory=list)
    generic_modifiers: list[str] = field(default_factory=list)
    spatial_relation: str = "at_or_on_feature"
    offset_distance_min_m: float | None = None
    offset_distance_max_m: float | None = None
    offset_distance_mid_m: float | None = None
    offset_unit_raw: str | None = None
    offset_has_unit_ambiguity: bool = False
    offset_bearing_raw: str | None = None
    offset_bearing_deg: float | None = None
    offset_bearing_half_arc_deg: float | None = None
    offset_anchor_raw: str | None = None
    has_lighthouse_cue: bool = False
    has_bar_cue: bool = False
    has_entrance_cue: bool = False
    evidence_notes: list[str] = field(default_factory=list)


@dataclass
class ParsedLocation:
    raw_location: str
    pre_rejection_reason: str | None
    clauses: list[ParsedClause]
    is_slash_multi: bool
    evidence_notes: list[str] = field(default_factory=list)


def _is_between_route(text: str) -> tuple[bool, str]:
    """Detect voyage/corridor 'between A and B' or 'A to B'.
    Returns (is_route_reject, remaining_primary_text_if_local_feature_before_between).
    """
    low = text.lower().strip()
    # Case 1: "<Specific hazard>, between <A> and <B>" -> keep ONLY <Specific hazard> if it's a real local feature (not a county/sea!)
    m_pref = re.match(r"^([^,;]+?)\s*,\s*between\s+.+\s+and\s+.+$", text, re.I)
    if m_pref:
        head = m_pref.group(1).strip()
        hn = normalize_toponym(head)
        if hn and hn not in COARSE_SEA_AND_COAST_SET and hn not in ALL_IRISH_COUNTIES and not re.search(r"\b(?:and|to)\b", hn):
            return False, head
        return True, ""

    # Case 2: Any other "between" (e.g. "Wexford and Dublin, between", "between X and Y", "X to Y, between")
    if re.search(r"\bbetween\b", low):
        return True, ""

    # Case 3: "A for B" (e.g. "Baltimore for Belfast")
    if re.search(r"\b[A-Za-z]{3,}\s+for\s+[A-Za-z]{3,}\b", text) and not re.search(r"\b(?:running\s+for|sheltering)\b", low):
        return True, ""

    # Case 4: "A to B" voyage/stretch corridor (excluding legitimate spatial phrases: entrance to, approach to, near to, close to, next to, opposite to, adjacent to, leading to, to the N/S/E/W)
    if re.search(r"\bto\b", low):
        sanitized = re.sub(
            r"\b(?:entrance|approaches?|approach|near|close|next|opposite|adjacent|leading|going|running|belonging|adjacent|attached|parallel)\s+to\b|\bto\s+the\s+(?:[nsew]{1,3}|north|south|east|west|left|right|seaward|landward|concrete|pier|wall|lighthouse|shore)\b|\b\d+(?:\.\d+)?\s+to\s+\d+(?:\.\d+)?\b",
            " ",
            low,
        )
        if re.search(r"\b[a-z]{3,}\s+to\s+(?:the\s+)?[a-z]{3,}\b", sanitized):
            return True, ""

    return False, text


def _parse_single_clause(raw_clause: str, inherited_counties: list[str] | None = None) -> ParsedClause:
    clause = re.sub(r"\s+", " ", raw_clause).strip(" ,.;:-")
    out = ParsedClause(raw_clause=raw_clause, cleaned_clause=clause)

    if not clause or RE_UNKNOWN.match(clause):
        out.pre_rejection_reason = "unknown_or_missing_location"
        return out

    if RE_COORD_ONLY.match(clause):
        out.pre_rejection_reason = "offshore_distance_exceeds_limit"
        out.evidence_notes.append("raw_open_ocean_dms_only")
        return out

    # Check explicit source uncertainty (ignoring '(nautical?)')
    clause_no_naut_q = RE_NAUTICAL_Q.sub("nautical", clause)
    if RE_SOURCE_UNCERTAINTY.search(clause_no_naut_q):
        out.pre_rejection_reason = "source_uncertainty_marker"
        out.evidence_notes.append("explicit_uncertainty_marker_in_source")
        return out

    # Check voyage / route phrases before stripping parentheticals
    if RE_VOYAGE_OR_ROUTE.search(clause_no_naut_q):
        out.pre_rejection_reason = "voyage_or_route_not_loss_site"
        return out

    # Check refuge port / washed ashore on the main text BEFORE stripping trailing harmless parentheticals
    # Note: strip harmless trailing "(later towed to ...)" / "(wreckage found ...)" ONLY if preceded by a non-empty place
    clause_main = RE_HARMLESS_PAREN.sub(" ", clause_no_naut_q)
    clause_main = re.sub(r"\s+", " ", clause_main).strip(" ,.;:-")
    if not clause_main:
        out.pre_rejection_reason = "unknown_or_missing_location"
        return out

    if RE_REFUGE_OR_AT_SEA.search(clause_main):
        out.pre_rejection_reason = "refuge_port_or_at_sea"
        return out

    # Check "between A and B" or "A to B" route/corridor
    is_route, clause_main = _is_between_route(clause_main)
    if is_route:
        out.pre_rejection_reason = "voyage_or_route_not_loss_site"
        return out

    # Check alternative "A or B" places (excluding numeric "2 or 3 miles")
    no_num_or = re.sub(r"\b\d+(?:\.\d+)?\s+or\s+\d+(?:\.\d+)?\b", " ", clause_main, flags=re.I)
    if re.search(r"\bor\b", no_num_or, re.I):
        out.pre_rejection_reason = "conflicting_alternative_locations"
        out.evidence_notes.append("alternative_or_places")
        return out

    # Check explicit foreign / GB-mainland / overseas territory (careful not to trigger on "India Bank"!)
    foreign_check_str = re.sub(r"\bindia\s+bank\b", " ", clause_main, flags=re.I)
    if RE_FOREIGN_EXPLICIT.search(foreign_check_str):
        out.pre_rejection_reason = "non_irish_or_distant_location"
        return out

    # Unwrap parenthetical synonyms/counties like "Queenstown (Cobh)" or "(Co. Louth)"
    # Keep county inside parens, and for "(Cobh)" keep Cobh as alternate segment
    paren_extras: list[str] = []
    def _unwrap_paren(m: re.Match[str]) -> str:
        inner = m.group(1).strip()
        if not inner:
            return " "
        if RE_EXPLICIT_CO.search(inner):
            return f", {inner}, "
        # If it looks like a short place alias like "(Cobh)" or "(Queenstown)", emit as comma-separated segment
        if len(inner.split()) <= 3 and re.match(r"^[A-Za-z\s'\-\.]+$", inner):
            paren_extras.append(inner)
            return " "
        return " "

    clause_main = re.sub(r"\(([^)]*)\)", _unwrap_paren, clause_main)
    clause_main = _expand_cardinal_abbrevs(clause_main)
    clause_main = re.sub(r"\s+", " ", clause_main).strip(" ,.;:-")
    out.cleaned_clause = clause_main

    # Check coarse sea / national coast BEFORE stripping sea prefix
    norm_full = normalize_toponym(clause_main)
    norm_full_no_off = re.sub(r"^(?:off|near)\s+|(?:\s+(?:off|near))$", "", norm_full).strip()
    if norm_full in COARSE_SEA_AND_COAST_SET or norm_full_no_off in COARSE_SEA_AND_COAST_SET:
        out.pre_rejection_reason = "coarse_sea_or_national_coast"
        return out

    # Strip leading broad sea context if followed by a specific place ("Irish Sea, circa. 20 miles E of Lambay")
    clause_main = RE_STRIP_SEA_PREFIX.sub("", clause_main).strip(" ,.;:-")

    # Check bare county / county coast ("Cork", "Wexford, near", "Dublin, off", "Wexford coast", "Co Wexford")
    if RE_COUNTY_COAST.match(clause_main):
        out.pre_rejection_reason = "county_or_county_homonym_only"
        return out

    # Extract explicit "Co <X>" / "County <X>" county hints and remove them from the clause
    counties: list[str] = []
    for m_co in RE_EXPLICIT_CO.finditer(clause_main):
        cname = IRISH_COUNTY_ALIASES.get(re.sub(r"\s+", " ", m_co.group(1).lower()).strip())
        if cname and cname not in counties:
            counties.append(cname)
    clause_no_co = RE_EXPLICIT_CO.sub(",", clause_main)

    # Check if clause mentions lighthouse/lightship/bar/entrance cues
    if re.search(r"\b(?:lighthouse|light\s*house|light\s*ship|light\s*vessel|lt\.?\s*ho\.?|beacon|light)\b", clause_no_co, re.I):
        out.has_lighthouse_cue = True
    if re.search(r"\bbar\b", clause_no_co, re.I):
        out.has_bar_cue = True
    if re.search(r"\b(?:entrance|mouth)\b", clause_no_co, re.I):
        out.has_entrance_cue = True

    # Extract distance + optional bearing offset(s)
    m_db = RE_DIST_BEARING.search(clause_no_co)
    if m_db:
        v1 = _parse_num_token(m_db.group("v1"))
        v2 = _parse_num_token(m_db.group("v2")) if m_db.group("v2") else v1
        if v1 is not None and v2 is not None:
            vmin, vmax = min(v1, v2), max(v1, v2)
            vmid = 0.5 * (vmin + vmax)
            u_raw = m_db.group("unit")
            scale_m, u_canon, u_ambig = _unit_to_meters(u_raw, vmid, clause_no_co)
            out.offset_distance_min_m = round(vmin * scale_m, 1)
            out.offset_distance_max_m = round(vmax * scale_m, 1)
            out.offset_distance_mid_m = round(vmid * scale_m, 1)
            out.offset_unit_raw = f"{u_raw} ({u_canon})"
            out.offset_has_unit_ambiguity = u_ambig

            b_raw = m_db.group("bearing")
            if b_raw:
                b_norm = re.sub(r"\s+", " ", b_raw.lower().replace("-", " ")).strip()
                if b_norm in COMPASS_BEARINGS_DEG:
                    deg, half_arc = COMPASS_BEARINGS_DEG[b_norm]
                    out.offset_bearing_raw = b_raw.strip()
                    out.offset_bearing_deg = deg
                    out.offset_bearing_half_arc_deg = half_arc
            out.spatial_relation = "directed_distance_offset" if out.offset_bearing_deg is not None else "undirected_distance_offset"

            # Check hard offshore distance cutoff immediately!
            d_mid_km = out.offset_distance_mid_m / 1000.0
            d_max_km = out.offset_distance_max_m / 1000.0
            if out.offset_bearing_deg is not None:
                if d_mid_km > MAX_OFFSHORE_DIRECTED_OFFSET_KM or d_max_km > MAX_OFFSHORE_DIRECTED_OFFSET_KM + 2.0:
                    out.pre_rejection_reason = "offshore_distance_exceeds_limit"
                    out.evidence_notes.append(f"directed_offset_{d_mid_km:.2f}km_gt_{MAX_OFFSHORE_DIRECTED_OFFSET_KM}km")
                    return out
            else:
                if d_mid_km > MAX_OFFSHORE_UNDIRECTED_OFFSET_KM or d_max_km > MAX_OFFSHORE_UNDIRECTED_OFFSET_KM + 1.5:
                    out.pre_rejection_reason = "offshore_distance_exceeds_limit"
                    out.evidence_notes.append(f"undirected_offset_{d_mid_km:.2f}km_gt_{MAX_OFFSHORE_UNDIRECTED_OFFSET_KM}km")
                    return out

            # Capture explicit offset anchor immediately following "of"/"from" within the same comma-clause,
            # OR immediately preceding "<Place>, <dist> <bearing> of," when followed by a comma + another place!
            # e.g. "Ben Head, near, 4 miles S of Drogheda Bar" -> offset_anchor_raw = "Drogheda Bar"
            # e.g. "Loop Head, 3 miles NE of, Ross Point" -> offset_anchor_raw = "Loop Head"
            tail_after_match = clause_no_co[m_db.end() :]
            m_tail_anchor = re.match(r"^\s*([^,;]+)", tail_after_match)
            matched_text = m_db.group(0)
            if m_tail_anchor and re.search(r"\b(?:of|from)\s*$", matched_text, re.I):
                cand_anchor = m_tail_anchor.group(1).strip(" .;-")
                if cand_anchor and len(cand_anchor) >= 3:
                    out.offset_anchor_raw = cand_anchor
            elif re.search(r"\b(?:of|from)\s*$", matched_text, re.I):
                head_before_match = clause_no_co[: m_db.start()].strip(" ,.;:-")
                if head_before_match:
                    prev_seg = [s.strip() for s in re.split(r"[,;]+", head_before_match) if s.strip()][-1]
                    if prev_seg and len(prev_seg) >= 3:
                        out.offset_anchor_raw = prev_seg

            # Remove the matched distance+bearing phrase so clean place tokens remain
            clause_no_co = clause_no_co[: m_db.start()] + "," + clause_no_co[m_db.end() :]

    # Reject unbounded "offshore" / "off shore" (mar adentro without an explicit small distance <= limit)
    if out.spatial_relation == "at_or_on_feature" and re.search(r"\boff\s*shore\b", clause_no_co, re.I):
        out.pre_rejection_reason = "offshore_distance_exceeds_limit"
        out.evidence_notes.append("unbounded_offshore_qualifier")
        return out

    # If no numeric distance, detect non-numeric proximity / directional relations
    if out.spatial_relation == "at_or_on_feature":
        m_side = RE_CARDINAL_SIDE_OF.search(clause_no_co)
        if m_side:
            b_norm = re.sub(r"\s+", " ", m_side.group("bearing").lower().replace("-", " ")).strip()
            if b_norm in COMPASS_BEARINGS_DEG:
                out.offset_bearing_raw = m_side.group("bearing").strip()
                out.offset_bearing_deg, out.offset_bearing_half_arc_deg = COMPASS_BEARINGS_DEG[b_norm]
            out.spatial_relation = "cardinal_side_or_off"
            clause_no_co = clause_no_co[: m_side.start()] + "," + clause_no_co[m_side.end() :]
        elif re.search(r"(?:,\s*off\b|\boff\s+the\b|^off\s+)", clause_no_co, re.I):
            out.spatial_relation = "cardinal_side_or_off"
        elif re.search(r"(?:,\s*near\b|\bnear\s+|\bvicinity\s+of\b|\bclose\s+to\b|\boutside\b|\bopposite\b|\babreast\b|\bbelow\b|\babove\b)", clause_no_co, re.I):
            out.spatial_relation = "near_or_vicinity"
        elif out.has_bar_cue or out.has_entrance_cue:
            out.spatial_relation = "harbour_entrance_or_bar"

    # Split remaining clause into comma/semicolon segments
    raw_segs = [s.strip(" .;-") for s in re.split(r"[,;]+", clause_no_co) if s.strip(" .;-")]
    raw_segs.extend(paren_extras)

    # Clean leading/trailing prepositions from each segment and separate county prefixes & generic modifiers
    place_segs: list[str] = []
    generic_mods: list[str] = []
    leading_prep_re = re.compile(
        r"^(?:off\s+the\s+|off\s+|near\s+the\s+|near\s+|close\s+to\s+(?:the\s+)?|outside\s+(?:the\s+)?|"
        r"inside\s+(?:the\s+)?|in\s+the\s+|in\s+|at\s+the\s+|at\s+|on\s+the\s+|on\s+|"
        r"opposite\s+(?:the\s+)?|abreast\s+(?:of\s+)?(?:the\s+)?|beside\s+(?:the\s+)?|"
        r"below\s+(?:the\s+)?|above\s+(?:the\s+)?|entrance\s+to\s+(?:the\s+)?|mouth\s+of\s+(?:the\s+)?|"
        r"approach(?:es)?\s+to\s+(?:the\s+)?|bar\s+of\s+(?:the\s+)?|rocks?\s+(?:near|at|off)\s+(?:the\s+)?|"
        r"beach\s+(?:off|at|near)\s+(?:the\s+)?|coast\s+of\s+(?:the\s+)?|of\s+the\s+|of\s+|from\s+(?:the\s+)?)+",
        re.I,
    )
    trailing_prep_re = re.compile(
        r"(?:\s+(?:off|near|outside|inside|in|on|at|of|from|ashore|on\s+shore|stranded|grounded|bar))+$",
        re.I,
    )

    for idx, seg in enumerate(raw_segs):
        seg_clean = seg.strip(" .;-")
        if not seg_clean:
            continue
        # Remove purely generic descriptive filler like "on a rock", "in a small bay", "a gravel beach"
        if re.fullmatch(r"(?:on\s+a\s+rock|on\s+the\s+rocks?|on\s+rocks?|in\s+a\s+small\s+bay|a\s+gravel\s+beach|on\s+the\s+coast|off\s+the\s+coast|off\s+shore|offshore|the\s+coast|coast|of|from|off|near)", seg_clean, re.I):
            generic_mods.append(normalize_toponym(seg_clean))
            continue

        seg_norm_raw = normalize_toponym(seg_clean)
        # If the segment is literally a bare Irish county name:
        if seg_norm_raw in IRISH_COUNTY_ALIASES:
            cname = IRISH_COUNTY_ALIASES[seg_norm_raw]
            if cname not in counties:
                counties.append(cname)
            out.evidence_notes.append(f"bare_county_token:{cname}")
            continue

        # Check if segment is purely a generic modifier (e.g. "E Pier", "harbour entrance", "beach", "off", "near")
        if seg_norm_raw in GENERIC_SUBFEATURE_MODIFIERS:
            generic_mods.append(seg_norm_raw)
            continue

        # Strip leading prepositions (preserving "Bar" when attached to a named place like "Wexford Bar", "Drogheda Bar")
        stripped = leading_prep_re.sub("", seg_clean).strip(" .;-")
        # Strip trailing bare prepositions (NOT "bar"!)
        stripped = re.sub(r"(?:\s+(?:off|near|outside|inside|in|on|at|of|from|ashore|stranded|grounded))+$", "", stripped, flags=re.I).strip(" .;-")
        sn = normalize_toponym(stripped)
        if not sn:
            continue
        if sn in COARSE_SEA_AND_COAST_SET:
            continue
        if sn in IRISH_COUNTY_ALIASES:
            cname = IRISH_COUNTY_ALIASES[sn]
            if cname not in counties:
                counties.append(cname)
            continue
        if sn in GENERIC_SUBFEATURE_MODIFIERS:
            generic_mods.append(sn)
            continue

        # Also handle "X Harbour, West entrance" / "X Bay" / "X Lighthouse" cleanly
        if stripped not in place_segs:
            place_segs.append(stripped)

    if inherited_counties:
        for ic in inherited_counties:
            if ic not in counties:
                counties.append(ic)

    out.county_hints = counties
    out.place_segments = place_segs
    out.generic_modifiers = generic_mods

    # Final anti-county-imputation check: if NO specific place segments remain, reject!
    if not place_segs:
        if counties:
            out.pre_rejection_reason = "county_or_county_homonym_only"
        else:
            out.pre_rejection_reason = "unknown_or_missing_location"
        return out

    return out


def parse_place_of_loss(raw_location: str) -> ParsedLocation:
    """Parse WIID `location_desc` (`Place of Loss`) into structured clauses with conservative pre-rejection."""
    text = re.sub(r"\s+", " ", str(raw_location or "")).strip()
    if not text or RE_UNKNOWN.match(text):
        return ParsedLocation(raw_location=text, pre_rejection_reason="unknown_or_missing_location", clauses=[], is_slash_multi=False)

    # Check whole-string missing/unknown
    if re.fullmatch(r"missing\s*/\s*not\s+heard\s+of", text, re.I):
        return ParsedLocation(raw_location=text, pre_rejection_reason="unknown_or_missing_location", clauses=[], is_slash_multi=False)

    # Check slash splitting (ignore numeric fractions like 1/2 or 3/4!)
    # Replace numeric fractions temporarily before splitting on '/'
    parts_raw = [p.strip() for p in re.split(r"(?<!\d)/(?!\d)", text) if p.strip()]
    is_slash = len(parts_raw) > 1

    # Pre-scan shared explicit county tokens across slash clauses ("Rossbeigh/ Rossbehy, Co Kerry" -> kerry)
    shared_counties: list[str] = []
    if is_slash:
        for p in parts_raw:
            for m_co in RE_EXPLICIT_CO.finditer(p):
                cname = IRISH_COUNTY_ALIASES.get(re.sub(r"\s+", " ", m_co.group(1).lower()).strip())
                if cname and cname not in shared_counties:
                    shared_counties.append(cname)
        # Only share county across slash clauses if ALL explicit counties agree (if 2 different counties, do NOT share!)
        if len(shared_counties) != 1:
            shared_counties = []

    clauses = [_parse_single_clause(p, inherited_counties=shared_counties if is_slash else None) for p in parts_raw]

    if not is_slash:
        return ParsedLocation(
            raw_location=text,
            pre_rejection_reason=clauses[0].pre_rejection_reason if clauses else "unknown_or_missing_location",
            clauses=clauses,
            is_slash_multi=False,
        )

    # Multi-slash triage: if ANY clause is a hard global reject like offshore distance > limit, route, foreign, or uncertainty
    hard_rejects = {
        "offshore_distance_exceeds_limit",
        "voyage_or_route_not_loss_site",
        "source_uncertainty_marker",
        "non_irish_or_distant_location",
    }
    for cl in clauses:
        if cl.pre_rejection_reason in hard_rejects:
            return ParsedLocation(
                raw_location=text,
                pre_rejection_reason=cl.pre_rejection_reason,
                clauses=clauses,
                is_slash_multi=True,
                evidence_notes=[f"slash_clause_hard_reject:{cl.pre_rejection_reason}"],
            )

    # If ALL clauses were pre-rejected, bubble up the first rejection reason
    if all(cl.pre_rejection_reason is not None for cl in clauses):
        return ParsedLocation(
            raw_location=text,
            pre_rejection_reason=clauses[0].pre_rejection_reason,
            clauses=clauses,
            is_slash_multi=True,
        )

    return ParsedLocation(
        raw_location=text,
        pre_rejection_reason=None,
        clauses=clauses,
        is_slash_multi=True,
    )
