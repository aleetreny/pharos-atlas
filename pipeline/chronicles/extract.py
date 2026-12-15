"""High-precision chronological event, Fresnel conversion, and co-intervention extractor.

Parses 8 official historical lighthouse chronicle corpora into:
- data/processed/chronicles/stations_chronicles_raw.parquet (pre-concordance)
- data/processed/chronicles/chronicle_events_raw.parquet (pre-concordance)

Strict rules:
- Never fabricate years from centuries/decades or infer Fresnel installation from undated fields.
- Separate station establishment/daymark, first lighting, original tower, subsequent rebuilt tower(s),
  and first Fresnel conversion vs original Fresnel installation.
- Guard against unlit/never-kindled/washed-away-before-lit/proposed dates, Fresnel invention-history
  sentences (1822), transferred-lens manufacture years, and modern removal/automation of a Fresnel lens.
- Record minimal exact verbatim evidence snippets (<= 240 chars) and co-intervention flags within +-1 year.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

import pandas as pd

from .common import (
    PROC_DIR,
    RAW_DIR,
    ROOT,
    clip_evidence,
    html_to_lines,
    parse_lat_lon_from_text,
    sha256_file,
    slugify,
)

# --- Regex constants for high-precision historical event parsing ---

MONTH_RE = (
    r"(?:Jan(?:uary|\.)?|Feb(?:ruary|\.)?|Mar(?:ch|\.)?|Apr(?:il|\.)?|May|"
    r"Jun(?:e|\.)?|Jul(?:y|\.)?|Aug(?:ust|\.)?|Sep(?:t(?:ember|\.)?|\.)?|"
    r"Oct(?:ober|\.)?|Nov(?:ember|\.)?|Dec(?:ember|\.)?)"
)

DATE_PATTERNS = [
    re.compile(rf"\b(\d{{1,2}}(?:st|nd|rd|th)?\s+{MONTH_RE}\s*,?\s*(\d{{4}}))\b", re.I),
    re.compile(rf"\b({MONTH_RE}\s+\d{{1,2}}(?:st|nd|rd|th)?\s*,?\s*(\d{{4}}))\b", re.I),
    re.compile(rf"\b({MONTH_RE}\s*,?\s*(\d{{4}}))\b", re.I),
]

YEAR_RE = re.compile(
    r"(?<![\$£\d])(?<!No\.\s)(?<!order\s)(?<!LB)\b(1[1-9]\d{2}|20[0-2]\d)\b"
    r"(?!['’]?s\b)"
    r"(?!\s*(?:feet|ft\b|metres|meters|m\b|mm\b|inches|in\b|miles|nm\b|km\b|yards|yd\b|"
    r"tons|tonnes|candela|candlepower|cp\b|watts|w\b|volts|pounds|dollars|stones|steps|acres|gallons|lbs))",
    re.I,
)

UNLIT_OR_PROPOSAL_GUARD = re.compile(
    r"\b(?:never\s+(?:lit|lighted|kindled|exhibited|completed|built|used|illuminated)|"
    r"was\s+not\s+(?:lit|lighted|kindled|exhibited|completed|built)|"
    r"not\s+(?:lit|lighted|exhibited)\s+until|"
    r"washed\s+away\s+before|destroyed\s+before|collapsed\s+before|swept\s+away\s+before|"
    r"proposed|petitioned|requested|appropriat(?:ed|ion)|authorized|sanction\s+was\s+obtained|"
    r"attempts?\s+were\s+made|plans?\s+(?:for|to)|contract\s+was\s+let|"
    r"letters?\s+patent|patent\s+charter|granted\s+a\s+patent|act\s+of\s+parliament|"
    r"deeded|purchased\s+the\s+land|land\s+was\s+(?:purchased|acquired|ceded)|"
    r"alternative\s+structure|subsidiary\s+light|modernis(?:ed|ation)|moderniz(?:ed|ation)|"
    r"helicopter|landing\s+pad|fort\s+or\s+battery|battery\s+which\s+surrounds|"
    r"shipwreck|wrecked|sank|lost\s+(?:near|off|on))\b",
    re.I,
)

DAYMARK_RE = re.compile(
    r"\b(?:day\s*mark(?:er)?|unlit\s+(?:beacon|tower|daymark)|unlighted\s+(?:beacon|tower)|"
    r"non-?lighted\s+beacon|unilluminated\s+beacon)\b",
    re.I,
)

FIRST_LIT_STRONG_RE = re.compile(
    r"\b(?:first\s+(?:lit|lighted|illuminated|exhibited|shone|kindled|put\s+into\s+(?:operation|service)|activated)|"
    r"(?:light|beacon|lantern|lamp)\s+(?:was\s+)?(?:first\s+)?(?:lit|lighted|illuminated|exhibited|kindled|established|activated|turned\s+on)|"
    r"(?:originally|initially)\s+(?:lit|lighted|illuminated|exhibited|commissioned|opened|established)|"
    r"first\s+(?:permanent\s+)?(?:[\w'\-]+\s+){0,3}(?:lighthouse|light\s+station|light\s+tower|tower|beacon)(?:,\s*|\s+(?:was\s+)?)(?:lit|lighted|illuminated|exhibited|completed\s+and\s+lit|built\s+and\s+lit|erected\s+and\s+lit)|"
    r"station\s+was\s+(?:first\s+)?(?:lit|lighted|commissioned|opened)|"
    r"went\s+into\s+(?:service|operation)|placed\s+(?:in|into)\s+(?:service|operation)|"
    r"began\s+operating|commenced\s+operating|light\s+first\s+shone|light\s+shone\s+for\s+the\s+first\s+time)\b",
    re.I,
)

SUBSEQUENT_TOWER_RE = re.compile(
    r"\b(?:(?:second|third|fourth|fifth|new|present|current|replacement|existing|subsequent|permanent|next|later|final\s+wooden)\s+"
    r"(?:[\w'\-]+\s+){0,3}(?:lighthouse|light\s+tower|tower|structure|station)(?:,\s*|\s+(?:was\s+|were\s+)?)"
    r"(?:built|constructed|erected|completed|finished|lit|lighted|illuminated|exhibited|opened|commissioned|replaced|put\s+into|dates\s+from)|"
    r"new\s+towers?\s+(?:were|was)\s+(?:built|completed|erected|lit|lighted|constructed)|"
    r"(?:rebuilt|reconstructed|replaced\s+(?:the\s+)?(?:original|first|second|third|old|earlier|previous|wooden|brick|iron|stone)?\s*(?:lighthouse|tower|structure)|"
    r"replaced\s+by\s+(?:a\s+|the\s+)?(?:new|second|third|fourth|present|current|granite|stone|brick|iron|cast[- ]iron|concrete|steel|skeletal|wooden)?\s*(?:lighthouse|tower|structure)|"
    r"tower\s+was\s+(?:rebuilt|replaced|reconstructed)))\b",
    re.I,
)

TOWER_BUILT_ORIGINAL_RE = re.compile(
    r"\b(?:(?:original|first)\s+(?:[\w'\-]+\s+){0,4}(?:lighthouse|light\s+tower|tower|beacon|structure)(?:,\s*|\s+(?:was\s+)?)"
    r"(?:built|constructed|erected|completed|finished)|"
    r"(?:lighthouse|tower)\s+was\s+(?:originally\s+)?(?:built|constructed|erected|completed))\b",
    re.I,
)

TOWER_RELOCATED_RE = re.compile(
    r"\b(?:relocat(?:ed|ion)|moved\s+(?:back|inland|to\s+a\s+new|from|the\s+lighthouse|the\s+tower|\d)|"
    r"shifted\s+(?:back|inland)|reposition(?:ed|ing)|disassembled\s+and\s+(?:moved|re-?erected)|"
    r"dismantled\s+and\s+(?:moved|re-?erected))\b",
    re.I,
)

TOWER_HEIGHTENED_RE = re.compile(
    r"\b(?:heightened|raised\s+(?:by|to|the\s+tower|the\s+focal|in\s+height)|"
    r"extended\s+(?:in\s+height|upward|by\s+\d)|increased\s+(?:in\s+height|the\s+height)|"
    r"added\s+\d+\s*(?:feet|ft|metres|meters)\s+to|new\s+lantern(?:\s+room)?\s+(?:was\s+)?(?:installed|added|built|erected))\b",
    re.I,
)

FRESNEL_VOCAB_RE = re.compile(
    r"\b(?:fresnel|diopt(?:r)?ic|catadiopt(?:r)?ic|hyper[- ]?radial|meso[- ]?radial|"
    r"bivalve\s+(?:fresnel\s+)?(?:lens|optic)|lenticular|holophotal|"
    r"(?:first|second|third|fourth|fifth|sixth|1st|2nd|3rd|3\.5(?:th)?|3-?1/2|4th|5th|6th)[- ]+order\s+"
    r"(?:(?:fixed|flashing|revolving|occulting|fresnel|diopt(?:r)?ic|catadiopt(?:r)?ic|bivalve|clamshell)\s+)*(?:lens|optic|apparatus|light)|"
    r"(?:chance\s+brothers?|henry[- ]?lepaute|barbier(?:,\s*b[eé]nard)?|barbier\s*(?:&|and)\s*fenestre|sautter|cookson)\s+(?:lens|optic|apparatus|lantern))\b",
    re.I,
)

# Guard against general history of Augustin Fresnel inventing the lens in 1822 or legislative proposals/orders
FRESNEL_INVENTION_OR_PROPOSAL_GUARD = re.compile(
    r"\b(?:augustin(?:\s+jean)?\s+fresnel|french\s+physicist|invented\s+(?:the\s+)?(?:fresnel|lens)|"
    r"revolutionized\s+the\s+lighting|congress.{0,120}ordered\s+the\s+fresnel|all\s+newly\s+constructed\s+lighthouses|"
    r"all\s+new\s+lighthouses,?\s+beginning\s+with|wanted\s+to\s+replace|report\s+recommended|"
    r"reported\s+as\s+one\s+of|which\s+require\s+to\s+be|recommended\s+that|sanction\s+was\s+obtained|"
    r"appropriat(?:ed|ion)|approved\s+\$)\b",
    re.I,
)

# Detect Fresnel-to-Fresnel lens swap (NOT a first conversion from pre-Fresnel optics)
FRESNEL_TO_FRESNEL_SWAP_RE = re.compile(
    r"\b(?:to\s+replace|replaced|replacing)\s+(?:the\s+|an?\s+|its\s+)?(?:original\s+|first,?\s+temporary\s+|earlier\s+|old\s+)?"
    r"(?:first|second|third|fourth|fifth|sixth|1st|2nd|3rd|3\.5(?:th)?|4th|5th|6th)[- ]+order\b",
    re.I,
)

# Guard against removal/retirement/modern replacement/automation/repair of an existing Fresnel lens
FRESNEL_REMOVAL_OR_MODERN_GUARD = re.compile(
    r"\b(?:(?:fresnel|diopt(?:r)?ic|catadiopt(?:r)?ic|(?:first|second|third|fourth|fifth|sixth|1st|2nd|3rd|4th|5th|6th)[- ]+order)\s+"
    r"(?:(?:fresnel|diopt(?:r)?ic|catadiopt(?:r)?ic)\s+)?(?:lens|optic|apparatus)\s+(?:and\s+(?:the\s+)?[\w\s]{1,25}\s+)?(?:was\s+|were\s+)?"
    r"(?:removed|replaced|deactivated|extinguished|dismantled|damaged|destroyed|loaned|transferred|taken\s+out|retired|automated|electrified|repaired|restored|cracked|broken|shattered|stolen|moved\s+to|sealed)|"
    r"(?:removed|dismantled|replaced|retired|automated|loaned|donated|took)\s+(?:the\s+|its\s+)?(?:\w+\s+){0,5}(?:fresnel|diopt(?:r)?ic|(?:first|second|third|fourth|fifth|sixth|1st|2nd|3rd|4th|5th|6th)[- ]+order)\s+(?:lens|optic)|"
    r"(?:replaced|superseded)\s+by\s+(?:an?\s+)?(?:much\s+smaller\s+)?(?:modern|led|vrb|dcb|aero[- ]?beacon|rotating\s+beacon|acrylic|plastic|300\s*mm|190\s*mm|250\s*mm|solar|dalen|vega)|"
    r"sealed\s+beam|gearless\s+pedestal|decommissioned|fled\s+from|repaired\s+and\s+restored|was\s+relit\s+with|"
    r"on\s+display\s+(?:at|in)|exhibited\s+(?:at|in)\s+(?:the\s+)?museum|museum\s+in|lens\s+was\s+made\s+by|manufactured\s+by)\b",
    re.I,
)

FRESNEL_INSTALL_VERB_RE = re.compile(
    r"\b(?:install(?:ed|ation)?|fitted|equipped|upgraded|converted|refitted|"
    r"replaced\s+(?:the\s+)?(?:original\s+|old\s+|earlier\s+)?(?:oil\s+)?(?:lamps?|reflectors?|parabolic|argand|lewis|winslow|spider|catoptric|coal|candles)|"
    r"received|placed|mounted|introduced|lit\s+with|illuminated\s+(?:on\s+[^.,;]{1,30}\s+)?(?:as\s+a\s+[^.,;]{1,35}\s+)?with|"
    r"exhibited\s+(?:a|an|its|through)|had\s+a\s+(?:first|second|third|fourth|fifth|sixth|1st|2nd|3rd|4th|5th|6th)[- ]+order|"
    r"new\s+(?:(?:\w+\s+){0,3})(?:fresnel|diopt(?:r)?ic|catadiopt(?:r)?ic|hyper[- ]?radial)|"
    r"changed\s+to\s+(?:a\s+)?(?:\w+\s+){0,2}(?:fresnel|diopt(?:r)?ic|catadiopt(?:r)?ic)|"
    r"with\s+a\s+(?:state-of-the-art\s+)?(?:revolving\s+|fixed\s+|flashing\s+)?(?:first|second|third|fourth|fifth|sixth|1st|2nd|3rd|4th|5th|6th)[- ]+order)\b",
    re.I,
)

PRE_FRESNEL_OPTIC_RE = re.compile(
    r"\b(?:parabolic\s+reflector|reflectors?|argand|lewis\s+lamp|winslow\s+lamp|spider\s+lamp|"
    r"catoptric|coal\s+(?:fire|brazier|beacon)|candles?|oil\s+lamps?\s+and\s+reflectors?)\b",
    re.I,
)

# Preceding context before a year that means the year refers to an OLD structure or lens manufacture date, NOT Fresnel install date
PRIOR_OR_MFR_YEAR_PREFIX_RE = re.compile(
    r"(?:built\s+in|constructed\s+in|erected\s+in|established\s+in|replacing\s+the|original|from|since|made\s+in|manufactured\s+in|paris,?\s*france,?|an?\s+)\s*$",
    re.I,
)

FOG_SIGNAL_RE = re.compile(
    r"\b(?:fog\s+(?:signal|bell|horn|whistle|siren|trumpet|gun|cannon|detector|station|building)|"
    r"diaphone|daboll\s+trumpet|reed\s+horn|tyfon|nautophone|explosive\s+(?:fog\s+)?signal|"
    r"steam\s+(?:whistle|siren)|compressed[- ]air\s+(?:siren|whistle|horn|diaphone)|"
    r"bell\s+tower\s+(?:was\s+)?(?:built|erected|added|installed))\b",
    re.I,
)

FOG_REMOVAL_GUARD = re.compile(
    r"\b(?:fog\s+(?:signal|bell|horn|whistle|siren)\s+was\s+(?:discontinued|removed|deactivated|silenced|automated)|"
    r"(?:discontinued|removed|silenced)\s+(?:the\s+)?fog\s+(?:signal|bell|horn|whistle|siren))\b",
    re.I,
)

FUEL_CHANGE_RE = re.compile(
    r"\b(?:(?:converted|changed|switched|upgraded|transitioned)\s+(?:from\s+[\w\s]+?\s+)?to\s+"
    r"(?:lard\s+oil|kerosene|mineral\s+oil|paraffin|colza|petroleum|incandescent\s+oil\s+vapor|iov|gas|acetylene|coal\s+gas|electricity|electric|solar|vaporised\s+paraffin)|"
    r"(?:electrified|electrification|converted\s+to\s+electric(?:ity)?|electric\s+(?:light|lamp|power)\s+(?:was\s+)?installed)|"
    r"(?:kerosene|mineral\s+oil|lard\s+oil|paraffin\s+vapour?|incandescent\s+oil\s+vapor|acetylene|wigham\s+gas)\s+(?:replaced|was\s+introduced|began\s+to\s+be\s+used|was\s+installed|was\s+substituted))\b",
    re.I,
)

CHARACTERISTIC_CHANGE_RE = re.compile(
    r"\b(?:characteristic\s+(?:was\s+)?(?:changed|altered)|"
    r"changed\s+from\s+(?:a\s+)?(?:fixed|flashing|revolving|white|red|occulting)\s+(?:light\s+)?to|"
    r"(?:made|converted\s+to)\s+(?:a\s+)?(?:flashing|revolving|occulting|group[- ]flashing|alternating)\s+light|"
    r"red\s+sector\s+(?:was\s+)?(?:added|installed)|"
    r"revolved\s+giving\s+a\s+flashing)\b",
    re.I,
)

AUTOMATED_RE = re.compile(
    r"\b(?:automated|automation|unmanned|demanned|de-?staffed|keepers?\s+(?:were\s+)?(?:withdrawn|removed|left)|"
    r"converted\s+to\s+automatic(?:\s+operation)?)\b",
    re.I,
)

DEACTIVATED_RE = re.compile(
    r"\b(?:deactivated|discontinued|decommissioned|extinguished\s+(?:permanently|for\s+good)|"
    r"permanently\s+(?:extinguished|closed|shut\s+down)|taken\s+out\s+of\s+service)\b",
    re.I,
)

DESTROYED_RE = re.compile(
    r"\b(?:destroyed\s+by|washed\s+away|swept\s+away|burned\s+down|collapsed|demolished|toppled|blown\s+up)\b",
    re.I,
)

FRESNEL_ORDER_PATTERNS = [
    (re.compile(r"\bhyper[- ]?radial\b", re.I), "hyper-radial"),
    (re.compile(r"\bmeso[- ]?radial\b", re.I), "mesoradial"),
    (re.compile(r"\bbivalve\b", re.I), "bivalve"),
    (re.compile(r"\b(?:3\.5(?:th)?|3-?1/2|three[- ]and[- ]a[- ]half|third[- ]and[- ]a[- ]half)\b", re.I), "3.5th"),
    (re.compile(r"\b(?:1st|first)[- ]+order\b", re.I), "1st"),
    (re.compile(r"\b(?:2nd|second)[- ]+order\b", re.I), "2nd"),
    (re.compile(r"\b(?:3rd|third)[- ]+order\b", re.I), "3rd"),
    (re.compile(r"\b(?:4th|fourth)[- ]+order\b", re.I), "4th"),
    (re.compile(r"\b(?:5th|fifth)[- ]+order\b", re.I), "5th"),
    (re.compile(r"\b(?:6th|sixth)[- ]+order\b", re.I), "6th"),
]

FRESNEL_MFR_PATTERNS = [
    (re.compile(r"\bchance\s+brothers?\b|\bchance\s+of\s+birmingham\b", re.I), "Chance Brothers"),
    (re.compile(r"\bhenry[- ]?lepaute\b|\blepaute\b", re.I), "Henry-Lepaute"),
    (re.compile(r"\bbarbier\s*(?:&|and)\s*fenestre\b", re.I), "Barbier & Fenestre"),
    (re.compile(r"\bbarbier(?:,\s*b[eé]nard(?:\s*(?:&|and)\s*turenne)?)?\b|\bbbt\b", re.I), "Barbier, Benard & Turenne"),
    (re.compile(r"\bsautter(?:[- ]?lemonnier|[- ]?harl[eé])?\b", re.I), "Sautter"),
    (re.compile(r"\bcookson\b", re.I), "Cookson"),
    (re.compile(r"\bmacbeth[- ]?evans\b", re.I), "Macbeth-Evans"),
]

US_STATE_NAME_TO_CODE = {
    "ALABAMA": "AL", "ALASKA": "AK", "CALIFORNIA": "CA", "CONNECTICUT": "CT",
    "DELAWARE": "DE", "FLORIDA": "FL", "GEORGIA": "GA", "HAWAII": "HI",
    "ILLINOIS": "IL", "INDIANA": "IN", "LOUISIANA": "LA", "MAINE": "ME",
    "MARYLAND": "MD", "MASSACHUSETTS": "MA", "MICHIGAN": "MI", "MINNESOTA": "MN",
    "MISSISSIPPI": "MS", "NEW HAMPSHIRE": "NH", "NEW JERSEY": "NJ", "NEW YORK": "NY",
    "NORTH CAROLINA": "NC", "OHIO": "OH", "OREGON": "OR", "PENNSYLVANIA": "PA",
    "PUERTO RICO": "PR", "RHODE ISLAND": "RI", "SOUTH CAROLINA": "SC", "TEXAS": "TX",
    "VERMONT": "VT", "VIRGINIA": "VA", "WASHINGTON": "WA", "WISCONSIN": "WI",
}


def extract_fresnel_order(text: str | None) -> str | None:
    if not text:
        return None
    for rx, label in FRESNEL_ORDER_PATTERNS:
        if rx.search(text):
            return label
    return None


def extract_fresnel_manufacturer(text: str | None) -> str | None:
    if not text:
        return None
    for rx, label in FRESNEL_MFR_PATTERNS:
        if rx.search(text):
            return label
    return None


def split_sentences(text: str) -> list[str]:
    """Split historical prose into clean sentences preserving common abbreviations."""
    t = re.sub(r"\s+", " ", text).strip()
    if not t:
        return []
    prot = re.sub(
        r"\b(St|Ft|Mt|Mr|Mrs|Ms|Dr|Capt|Lt|Gen|Col|Rev|Jan|Feb|Mar|Apr|Aug|Sept|Sep|Oct|Nov|Dec|No|Nos|Co|Ltd|Messrs|c|ca|vs|U\.S|U\.S\.C\.G|Va|Mass|Md|Del|Conn|Pa|Me|Fla|Calif|Mich|Wis|Minn|Wash|Ore|Tex|Ga|Ala|Miss|La|Ind|Ill|Vt)\.",
        r"\1<DOT>",
        t,
    )
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"“‘(])", prot)
    return [p.replace("<DOT>", ".").strip() for p in parts if p.strip()]


def extract_dates_in_clause(clause: str) -> list[tuple[int, str, str, int]]:
    """Return list of (year, raw_date_str, precision, char_pos) sorted by char_pos."""
    found: list[tuple[int, str, str, int]] = []
    occupied: list[tuple[int, int]] = []

    for idx, rx in enumerate(DATE_PATTERNS):
        prec = "day" if idx < 2 else "month"
        for m in rx.finditer(clause):
            yr = int(m.group(2))
            if 1100 <= yr <= 2026:
                span = m.span()
                if not any(not (span[1] <= a or span[0] >= b) for a, b in occupied):
                    occupied.append(span)
                    found.append((yr, m.group(1).strip(), prec, span[0]))

    for m in YEAR_RE.finditer(clause):
        span = m.span()
        if any(not (span[1] <= a or span[0] >= b) for a, b in occupied):
            continue
        yr = int(m.group(1))
        if 1100 <= yr <= 2026:
            occupied.append(span)
            found.append((yr, m.group(1), "year", span[0]))

    found.sort(key=lambda x: x[3])
    return found


def pick_nearest_date(
    clause: str,
    trigger_pos: int,
    dates: list[tuple[int, str, str, int]],
    *,
    exclude_prior_mfr: bool = False,
) -> tuple[int, str, str] | None:
    if not dates:
        return None
    cand = dates
    if exclude_prior_mfr:
        filtered = []
        for yr, raw, prec, pos in dates:
            prefix = clause[max(0, pos - 30) : pos]
            # Reject years attached to "an 1887 Henry-Lepaute lens" or "replacing the 1826" or "built in 1828"
            suffix = clause[pos + len(raw) : pos + len(raw) + 30]
            if PRIOR_OR_MFR_YEAR_PREFIX_RE.search(prefix):
                # Allow "The 1867 tower had a first order Fresnel lens"
                if not re.search(r"\bthe\s+$", prefix, re.I):
                    continue
            if re.match(r"^\s+(?:henry[- ]?lepaute|barbier|chance|sautter|fresnel)\b", suffix, re.I) and re.search(r"\ban?\s+$", prefix, re.I):
                continue
            filtered.append((yr, raw, prec, pos))
        if not filtered:
            return None
        cand = filtered
    best = min(cand, key=lambda d: abs(d[3] - trigger_pos))
    return best[0], best[1], best[2]


def parse_height_m(val: str | None) -> float | None:
    if not val:
        return None
    s = val.lower().replace(",", "")
    m_m = re.search(r"(\d+(?:\.\d+)?)\s*(?:m\b|metres|meters)", s)
    if m_m:
        v = float(m_m.group(1))
        return round(v, 2) if 1.0 <= v <= 250.0 else None
    m_ft = re.search(r"(\d+(?:\.\d+)?)\s*(?:'|-?\s*feet|-?\s*foot|\bft\b)", s)
    if m_ft:
        v = float(m_ft.group(1)) * 0.3048
        return round(v, 2) if 1.0 <= v <= 250.0 else None
    return None


def parse_range_nm(val: str | None) -> float | None:
    if not val:
        return None
    s = val.lower().replace(",", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:nm|nautical\s+miles?|miles?)?\b", s)
    if m:
        v = float(m.group(1))
        return round(v, 2) if 1.0 <= v <= 60.0 else None
    return None


def parse_first_year(val: str | None, *, min_yr: int = 1100, max_yr: int = 2026) -> tuple[int | None, str | None, str | None]:
    if not val:
        return None, None, None
    dates = extract_dates_in_clause(val)
    for yr, raw, prec, _ in dates:
        if min_yr <= yr <= max_yr:
            return yr, raw, prec
    return None, None, None


def extract_events_from_narrative(
    paragraphs: list[str],
    *,
    method_tag: str = "narrative_prose",
    year_station_hint: int | None = None,
) -> list[dict[str, Any]]:
    """Extract dated historical events with clause-level year binding and negation guards."""
    events: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, int]] = set()

    def add_evt(
        etype: str,
        yr: int,
        raw_date: str,
        prec: str,
        quote: str,
        *,
        optic_order: str | None = None,
        optic_mfr: str | None = None,
        confidence: str = "high",
        extra_tag: str | None = None,
    ) -> None:
        key = (etype, yr)
        if key in seen_keys:
            return
        seen_keys.add(key)
        events.append(
            {
                "event_type": etype,
                "event_year": yr,
                "event_date_raw": raw_date,
                "event_precision": prec,
                "optic_order": optic_order,
                "optic_manufacturer": optic_mfr,
                "evidence_quote": clip_evidence(quote, 240),
                "extraction_method": method_tag,
                "confidence": confidence,
                "_extra_tag": extra_tag,
            }
        )

    for para in paragraphs:
        para = re.sub(r"^\s*[\*•\-–—]+\s*", "", para).strip()
        if not para:
            continue
        bullet_prefix_yr = None
        bullet_prefix_raw = None
        m_pre = re.match(r"^(1[5-9]\d{2}|20[0-2]\d)\s*[:–—-]\s+(.*)$", para)
        if m_pre:
            bullet_prefix_yr = int(m_pre.group(1))
            bullet_prefix_raw = m_pre.group(1)

        for sent in split_sentences(para):
            if len(sent) < 8:
                continue
            clauses = re.split(r";\s+|,\s+(?=(?:but|however|while|whereas)\s)", sent)
            for c_idx, clause in enumerate(clauses):
                dates = extract_dates_in_clause(clause)
                if not dates and c_idx == 0 and bullet_prefix_yr is not None:
                    dates = [(bullet_prefix_yr, bullet_prefix_raw or str(bullet_prefix_yr), "year", 0)]
                if not dates:
                    continue

                is_guarded = bool(UNLIT_OR_PROPOSAL_GUARD.search(clause))

                # 1. Daymark only
                m_dm = DAYMARK_RE.search(clause)
                if m_dm:
                    d = pick_nearest_date(clause, m_dm.start(), dates)
                    if d and not re.search(r"replaced\s+(?:by|with)\s+(?:a\s+)?(?:twin\s+)?light", clause, re.I):
                        add_evt("daymark_only", d[0], d[1], d[2], sent, confidence="high")
                    elif d and dates[0][0] != dates[-1][0]:
                        add_evt("daymark_only", dates[0][0], dates[0][1], dates[0][2], sent, confidence="high")

                # 2. Subsequent / rebuilt / replacement tower
                m_sub = SUBSEQUENT_TOWER_RE.search(clause)
                if m_sub and not re.search(r"\b(?:never\s+(?:built|completed|lit)|proposed|washed\s+away\s+before|appropriat|approved\s+\$)\b", clause, re.I):
                    d = pick_nearest_date(clause, m_sub.start(), dates)
                    if d:
                        add_evt("tower_rebuilt_or_replaced", d[0], d[1], d[2], sent, confidence="high")

                # 3. First lighting (strictly guarded)
                first_lit_here: tuple[int, str, str] | None = None
                m_fl = FIRST_LIT_STRONG_RE.search(clause)
                if m_fl and not is_guarded and not m_sub:
                    if not re.search(r"\b(?:second|third|fourth|present|current|replacement|new\s+(?:fixed|flashing|revolving|temporary))\s+(?:[\w'\-]+\s+){0,3}(?:tower|lighthouse|light)\b", clause, re.I):
                        if m_dm and len(dates) >= 2:
                            d = (dates[-1][0], dates[-1][1], dates[-1][2])
                        else:
                            d = pick_nearest_date(clause, m_fl.start(), dates)
                        if d:
                            first_lit_here = d
                            add_evt("first_lit", d[0], d[1], d[2], sent, confidence="high")
                elif re.search(r"replaced\s+by\s+(?:a\s+|the\s+)?(?:twin\s+)?lights?\b", clause, re.I) and not is_guarded:
                    d = (dates[-1][0], dates[-1][1], dates[-1][2])
                    first_lit_here = d
                    add_evt("first_lit", d[0], d[1], d[2], sent, confidence="high")

                # 4. Original tower built
                m_orig = TOWER_BUILT_ORIGINAL_RE.search(clause)
                if m_orig and not is_guarded and not m_sub:
                    d = pick_nearest_date(clause, m_orig.start(), dates)
                    if d:
                        add_evt("tower_built_original", d[0], d[1], d[2], sent, confidence="medium")

                # 5. Tower relocated
                m_rel = TOWER_RELOCATED_RE.search(clause)
                if m_rel:
                    d = pick_nearest_date(clause, m_rel.start(), dates)
                    if d:
                        add_evt("tower_relocated", d[0], d[1], d[2], sent, confidence="high")

                # 6. Tower heightened / raised / new lantern room
                m_h = TOWER_HEIGHTENED_RE.search(clause)
                if m_h:
                    d = pick_nearest_date(clause, m_h.start(), dates)
                    if d:
                        add_evt("tower_heightened", d[0], d[1], d[2], sent, confidence="high")

                # 7. Fresnel / dioptric / catadioptric installation (strictly guarded!)
                m_fr = FRESNEL_VOCAB_RE.search(clause)
                if (
                    m_fr
                    and not FRESNEL_INVENTION_OR_PROPOSAL_GUARD.search(clause)
                    and not FRESNEL_REMOVAL_OR_MODERN_GUARD.search(clause)
                ):
                    if not (AUTOMATED_RE.search(clause) and not FRESNEL_INSTALL_VERB_RE.search(clause)):
                        d = pick_nearest_date(clause, m_fr.start(), dates, exclude_prior_mfr=True)
                        # If this clause explicitly establishes first_lit with a Fresnel/dioptric apparatus, bind to first_lit year
                        if d is None and first_lit_here is not None and first_lit_here[0] >= 1823:
                            d = first_lit_here
                        if d and d[0] >= 1823:
                            order = extract_fresnel_order(clause) or extract_fresnel_order(sent)
                            mfr = extract_fresnel_manufacturer(clause) or extract_fresnel_manufacturer(sent)
                            explicit_conv = bool(
                                PRE_FRESNEL_OPTIC_RE.search(clause)
                                or re.search(r"\b(?:replaced\s+(?:the\s+)?(?:original\s+|old\s+)?(?:oil|lamps?|reflectors?|argand|lewis|winslow|spider|catoptric|parabolic)|upgraded\s+to|converted\s+to\s+(?:a\s+)?(?:fresnel|diopt)|refitted\s+with)\b", clause, re.I)
                            )
                            is_f2f_swap = bool(FRESNEL_TO_FRESNEL_SWAP_RE.search(clause))
                            has_install_verb = bool(FRESNEL_INSTALL_VERB_RE.search(clause)) or (first_lit_here is not None)
                            if explicit_conv or has_install_verb or bullet_prefix_yr == d[0]:
                                conf = "high" if (explicit_conv or has_install_verb) else "medium"
                                if is_f2f_swap:
                                    etype = "fresnel_upgrade_subsequent"
                                    etag = "fresnel_to_fresnel_swap"
                                else:
                                    etype = "fresnel_conversion" if explicit_conv else "fresnel_candidate"
                                    etag = "explicit_pre_fresnel_replacement" if explicit_conv else None
                                add_evt(
                                    etype,
                                    d[0],
                                    d[1],
                                    d[2],
                                    sent,
                                    optic_order=order,
                                    optic_mfr=mfr,
                                    confidence=conf,
                                    extra_tag=etag,
                                )

                # 8. Fog signal added/upgraded
                m_fog = FOG_SIGNAL_RE.search(clause)
                if m_fog and not FOG_REMOVAL_GUARD.search(clause) and not (
                    AUTOMATED_RE.search(clause)
                    and not re.search(r"\b(?:installed|added|established|built|erected|replaced|upgraded)\b", clause, re.I)
                ):
                    if re.search(r"\b(?:installed|added|established|built|erected|equipped|replaced|upgraded|changed|fitted|placed|mounted|set\s+up|began|operational)\b", clause, re.I):
                        d = pick_nearest_date(clause, m_fog.start(), dates)
                        if d:
                            add_evt("fog_signal_added_or_upgraded", d[0], d[1], d[2], sent, confidence="high")

                # 9. Fuel / illuminant change
                m_fuel = FUEL_CHANGE_RE.search(clause)
                if m_fuel:
                    d = pick_nearest_date(clause, m_fuel.start(), dates)
                    if d:
                        add_evt("fuel_or_illuminant_change", d[0], d[1], d[2], sent, confidence="high")

                # 10. Characteristic change
                m_char = CHARACTERISTIC_CHANGE_RE.search(clause)
                if m_char:
                    d = pick_nearest_date(clause, m_char.start(), dates)
                    if d:
                        add_evt("characteristic_change", d[0], d[1], d[2], sent, confidence="high")

                # 11. Automated
                m_auto = AUTOMATED_RE.search(clause)
                if m_auto:
                    d = pick_nearest_date(clause, m_auto.start(), dates)
                    if d and d[0] >= 1900:
                        add_evt("automated", d[0], d[1], d[2], sent, confidence="high")

                # 12. Deactivated / Destroyed
                m_deact = DEACTIVATED_RE.search(clause)
                if m_deact:
                    d = pick_nearest_date(clause, m_deact.start(), dates)
                    if d:
                        add_evt("deactivated", d[0], d[1], d[2], sent, confidence="high")
                m_dest = DESTROYED_RE.search(clause)
                if m_dest and not re.search(r"\bship|vessel|boat|wreck\b", clause, re.I):
                    d = pick_nearest_date(clause, m_dest.start(), dates)
                    if d:
                        add_evt("destroyed_or_discontinued", d[0], d[1], d[2], sent, confidence="medium")

    return events


def synthesize_station_chronology(
    *,
    chronicle_id: str,
    source: str,
    source_station_id: str,
    source_url: str,
    archive_url: str | None,
    raw_file: str,
    raw_sha256: str,
    license_id: str,
    open_redistribution_ok: bool,
    source_attribution: str | None,
    station_name: str,
    station_kind: str,
    region_or_state: str | None,
    country: str,
    lat: float | None,
    lon: float | None,
    tower_height_m: float | None,
    focal_height_m: float | None,
    nominal_range_nm: float | None,
    structured: dict[str, Any],
    narrative_paragraphs: list[str],
    narrative_method: str = "narrative_prose",
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Combine structured metadata fields + narrative events into canonical station + event rows."""
    raw_events = extract_events_from_narrative(
        narrative_paragraphs,
        method_tag=narrative_method,
        year_station_hint=structured.get("year_station_established"),
    )

    quality_flags: list[str] = []
    if source_attribution:
        quality_flags.append("third_party_note_attributed")

    def add_struct_event(etype: str, yr: int | None, raw_str: str | None, prec: str | None, quote: str, optic_order: str | None = None) -> None:
        if yr is None:
            return
        raw_events.append(
            {
                "event_type": etype,
                "event_year": int(yr),
                "event_date_raw": raw_str or str(yr),
                "event_precision": prec or "year",
                "optic_order": optic_order,
                "optic_manufacturer": None,
                "evidence_quote": clip_evidence(quote, 240),
                "extraction_method": "structured_field",
                "confidence": "high",
                "_extra_tag": "structured",
            }
        )

    s_est_yr = structured.get("year_station_established")
    s_first_lit_yr = structured.get("year_first_lit")
    s_cur_tower_yr = structured.get("year_current_tower_lit")
    s_built_yr = structured.get("year_built_box")
    s_auto_yr = structured.get("year_automated")
    s_deact_yr = structured.get("year_deactivated")
    s_elec_yr = structured.get("year_electrified")
    s_fresnel_yr = structured.get("year_fresnel_structured")
    s_fresnel_order = structured.get("fresnel_order_structured")
    s_fresnel_mentioned = bool(structured.get("fresnel_mentioned_structured"))

    # Guard: in USCG Historian, "First Lit" sometimes records the rebuilt/current tower when Station Established is much earlier
    daymark_years_pre = {e["event_year"] for e in raw_events if e["event_type"] == "daymark_only"}
    if s_est_yr is not None and s_first_lit_yr is not None and s_first_lit_yr > s_est_yr + 3 and s_est_yr not in daymark_years_pre:
        quality_flags.append(f"first_lit_field_refers_to_rebuilt_tower:{s_first_lit_yr}")
        if s_cur_tower_yr is None:
            s_cur_tower_yr = s_first_lit_yr
            structured["ev_current_tower"] = structured.get("ev_first_lit")
        s_first_lit_yr = None

    if s_est_yr:
        add_struct_event("station_established", s_est_yr, structured.get("raw_station_established"), structured.get("prec_station_established"), structured.get("ev_station_established", f"Station Established: {s_est_yr}"))
    if s_first_lit_yr:
        add_struct_event("first_lit", s_first_lit_yr, structured.get("raw_first_lit"), structured.get("prec_first_lit"), structured.get("ev_first_lit", f"First Lit: {s_first_lit_yr}"))
    if s_auto_yr:
        add_struct_event("automated", s_auto_yr, structured.get("raw_automated"), structured.get("prec_automated"), structured.get("ev_automated", f"Automated: {s_auto_yr}"))
    if s_deact_yr:
        add_struct_event("deactivated", s_deact_yr, structured.get("raw_deactivated"), structured.get("prec_deactivated"), structured.get("ev_deactivated", f"Deactivated: {s_deact_yr}"))
    if s_elec_yr:
        add_struct_event("fuel_or_illuminant_change", s_elec_yr, str(s_elec_yr), "year", structured.get("ev_electrified", f"Electrified: {s_elec_yr}"))

    # --- 1. Determine year_first_lit conservatively ---
    daymark_years = sorted({e["event_year"] for e in raw_events if e["event_type"] == "daymark_only"})
    narr_first_lit = sorted(
        [e for e in raw_events if e["event_type"] == "first_lit" and e["extraction_method"] != "structured_field"],
        key=lambda e: e["event_year"],
    )
    narr_orig_built = sorted(
        [e for e in raw_events if e["event_type"] == "tower_built_original"],
        key=lambda e: e["event_year"],
    )
    narr_rebuilds = sorted(
        [e for e in raw_events if e["event_type"] == "tower_rebuilt_or_replaced"],
        key=lambda e: e["event_year"],
    )

    year_first_lit: int | None = None
    date_first_lit_raw: str | None = None
    first_lit_basis: str = "missing"
    evidence_first_lit: str | None = None
    has_internal_conflict = False

    if s_first_lit_yr is not None:
        year_first_lit = int(s_first_lit_yr)
        date_first_lit_raw = structured.get("raw_first_lit") or str(year_first_lit)
        first_lit_basis = "explicit_first_lit_field"
        evidence_first_lit = clip_evidence(structured.get("ev_first_lit") or f"First Lit: {date_first_lit_raw}", 240)
        if narr_first_lit and narr_first_lit[0]["event_year"] < year_first_lit - 1:
            quality_flags.append(f"earlier_narrative_light:{narr_first_lit[0]['event_year']}")
    elif s_est_yr is not None:
        if s_est_yr in daymark_years:
            quality_flags.append("daymark_preceded_first_lit")
            has_internal_conflict = True
            later_fl = [e for e in narr_first_lit if e["event_year"] > s_est_yr]
            if later_fl:
                e0 = later_fl[0]
                year_first_lit = e0["event_year"]
                date_first_lit_raw = e0["event_date_raw"]
                first_lit_basis = "explicit_first_lit_narrative_over_daymark"
                evidence_first_lit = e0["evidence_quote"]
            else:
                first_lit_basis = "daymark_only_first_lit_ambiguous"
        elif narr_first_lit and abs(narr_first_lit[0]["event_year"] - s_est_yr) <= 2:
            e0 = narr_first_lit[0]
            year_first_lit = e0["event_year"]
            date_first_lit_raw = e0["event_date_raw"]
            first_lit_basis = "structured_and_narrative_confirmed"
            evidence_first_lit = e0["evidence_quote"]
        elif s_cur_tower_yr is not None and s_cur_tower_yr == s_est_yr:
            year_first_lit = int(s_cur_tower_yr)
            date_first_lit_raw = structured.get("raw_current_tower") or str(year_first_lit)
            first_lit_basis = "station_established_equals_current_tower_first_lit"
            evidence_first_lit = clip_evidence(
                structured.get("ev_current_tower") or f"Station Established: {s_est_yr}; Current Tower First Lit: {s_cur_tower_yr}",
                240,
            )
        elif narr_first_lit and narr_first_lit[0]["event_year"] < s_est_yr:
            e0 = narr_first_lit[0]
            year_first_lit = e0["event_year"]
            date_first_lit_raw = e0["event_date_raw"]
            first_lit_basis = "explicit_first_lit_narrative"
            evidence_first_lit = e0["evidence_quote"]
            if s_est_yr - year_first_lit >= 2:
                quality_flags.append(f"structured_established_later_than_first_lit:{s_est_yr}")
        else:
            year_first_lit = int(s_est_yr)
            date_first_lit_raw = structured.get("raw_station_established") or str(year_first_lit)
            first_lit_basis = "station_established_structured"
            evidence_first_lit = clip_evidence(structured.get("ev_station_established") or f"Station Established: {s_est_yr}", 240)
            if s_cur_tower_yr is not None and s_cur_tower_yr < s_est_yr:
                has_internal_conflict = True
                quality_flags.append(f"current_tower_lt_established:{s_cur_tower_yr}<{s_est_yr}")
    elif narr_first_lit or narr_orig_built:
        # Compare earliest explicit first_lit vs earlier original_tower_built AND vs structured Built box (Trinity House)
        cand_fl = narr_first_lit[0] if narr_first_lit else None
        cand_orig = narr_orig_built[0] if narr_orig_built else None
        earliest_narr_yr = min(x["event_year"] for x in [cand_fl, cand_orig] if x is not None)
        if s_built_yr is not None and s_built_yr < earliest_narr_yr - 2:
            # Structured Built (e.g. Trinity House 1874) is strictly earlier than any narrative modernisation/alteration!
            year_first_lit = int(s_built_yr)
            date_first_lit_raw = str(s_built_yr)
            first_lit_basis = "structured_built_single_tower"
            evidence_first_lit = clip_evidence(structured.get("ev_built_box") or f"Built: {s_built_yr}", 240)
            quality_flags.append(f"narrative_lighting_later_than_built:{earliest_narr_yr}")
        elif cand_fl and cand_orig and cand_orig["event_year"] < cand_fl["event_year"] - 2:
            e0 = cand_orig
            year_first_lit = e0["event_year"]
            date_first_lit_raw = e0["event_date_raw"]
            first_lit_basis = "original_tower_completed_narrative"
            evidence_first_lit = e0["evidence_quote"]
            quality_flags.append("first_lit_from_earlier_original_tower_completion")
        elif cand_fl:
            e0 = cand_fl
            year_first_lit = e0["event_year"]
            date_first_lit_raw = e0["event_date_raw"]
            first_lit_basis = "explicit_first_lit_narrative"
            evidence_first_lit = e0["evidence_quote"]
        else:
            e0 = cand_orig
            year_first_lit = e0["event_year"]
            date_first_lit_raw = e0["event_date_raw"]
            first_lit_basis = "original_tower_completed_narrative"
            evidence_first_lit = e0["evidence_quote"]
            quality_flags.append("first_lit_from_original_tower_built")
    elif s_built_yr is not None:
        year_first_lit = int(s_built_yr)
        date_first_lit_raw = str(s_built_yr)
        first_lit_basis = "structured_built_single_tower"
        evidence_first_lit = clip_evidence(structured.get("ev_built_box") or f"Built: {s_built_yr}", 240)

    if year_first_lit is not None and not any(e["event_type"] == "first_lit" and e["event_year"] == year_first_lit for e in raw_events):
        raw_events.append(
            {
                "event_type": "first_lit",
                "event_year": year_first_lit,
                "event_date_raw": date_first_lit_raw or str(year_first_lit),
                "event_precision": "year",
                "optic_order": None,
                "optic_manufacturer": None,
                "evidence_quote": evidence_first_lit,
                "extraction_method": "structured_field" if "structured" in first_lit_basis or "field" in first_lit_basis else narrative_method,
                "confidence": "high" if first_lit_basis in {"explicit_first_lit_field", "structured_and_narrative_confirmed", "station_established_equals_current_tower_first_lit", "explicit_first_lit_narrative", "explicit_first_lit_narrative_over_daymark"} else "medium",
                "_extra_tag": first_lit_basis,
            }
        )

    # --- 2. Determine original tower built vs subsequent/rebuilt tower(s) ---
    anchor_first = year_first_lit or s_est_yr
    year_first_tower_built: int | None = None
    if narr_orig_built:
        year_first_tower_built = narr_orig_built[0]["event_year"]
    elif s_built_yr is not None and (anchor_first is None or abs(s_built_yr - anchor_first) <= 2):
        year_first_tower_built = int(s_built_yr)

    sub_tower_map: dict[int, str] = {}
    for e in narr_rebuilds:
        yr = e["event_year"]
        if anchor_first is None or yr > anchor_first + 1:
            sub_tower_map.setdefault(yr, e["evidence_quote"] or "")

    year_current_or_last_tower_lit: int | None = None
    if s_cur_tower_yr is not None:
        year_current_or_last_tower_lit = int(s_cur_tower_yr)
        if anchor_first is not None and s_cur_tower_yr > anchor_first + 1:
            ev_txt = clip_evidence(structured.get("ev_current_tower") or f"Year Current/Last Tower(s) First Lit: {s_cur_tower_yr}", 240) or ""
            sub_tower_map.setdefault(int(s_cur_tower_yr), ev_txt)
            if not any(e["event_type"] == "tower_rebuilt_or_replaced" and e["event_year"] == int(s_cur_tower_yr) for e in raw_events):
                add_struct_event("tower_rebuilt_or_replaced", int(s_cur_tower_yr), structured.get("raw_current_tower"), structured.get("prec_current_tower"), ev_txt)
    elif s_built_yr is not None:
        year_current_or_last_tower_lit = int(s_built_yr)
        if anchor_first is not None and s_built_yr > anchor_first + 1:
            ev_txt = clip_evidence(structured.get("ev_built_box") or f"Built: {s_built_yr}", 240) or ""
            sub_tower_map.setdefault(int(s_built_yr), ev_txt)
            if not any(e["event_type"] == "tower_rebuilt_or_replaced" and e["event_year"] == int(s_built_yr) for e in raw_events):
                add_struct_event("tower_rebuilt_or_replaced", int(s_built_yr), str(s_built_yr), "year", ev_txt)

    subsequent_tower_years = sorted(sub_tower_map.keys())
    if year_current_or_last_tower_lit is None and subsequent_tower_years:
        year_current_or_last_tower_lit = subsequent_tower_years[-1]
    elif year_current_or_last_tower_lit is None and year_first_lit is not None:
        year_current_or_last_tower_lit = year_first_lit

    has_subsequent_tower = len(subsequent_tower_years) > 0
    evidence_subsequent_tower: str | None = None
    if subsequent_tower_years:
        evidence_subsequent_tower = clip_evidence(sub_tower_map[subsequent_tower_years[-1]], 240)

    # --- 3. Determine First Fresnel Installation & True Fresnel Conversion ---
    fresnel_events = sorted(
        [e for e in raw_events if e["event_type"] in ("fresnel_conversion", "fresnel_candidate") and e["event_year"] >= 1823],
        key=lambda e: e["event_year"],
    )
    if s_fresnel_yr is not None and s_fresnel_yr >= 1823:
        if not any(e["event_year"] == s_fresnel_yr for e in fresnel_events):
            fresnel_events.append(
                {
                    "event_type": "fresnel_candidate",
                    "event_year": int(s_fresnel_yr),
                    "event_date_raw": str(s_fresnel_yr),
                    "event_precision": "year",
                    "optic_order": s_fresnel_order,
                    "optic_manufacturer": None,
                    "evidence_quote": clip_evidence(structured.get("ev_fresnel_structured") or f"Original Lens: {s_fresnel_yr}", 240),
                    "extraction_method": "structured_field",
                    "confidence": "high",
                    "_extra_tag": "structured",
                }
            )
            fresnel_events.sort(key=lambda e: e["event_year"])

    full_text_all = " ".join(narrative_paragraphs)
    fresnel_order_first = None
    fresnel_manufacturer = None
    for fe in fresnel_events:
        if fe.get("optic_order") and not fresnel_order_first:
            fresnel_order_first = fe["optic_order"]
        if fe.get("optic_manufacturer") and not fresnel_manufacturer:
            fresnel_manufacturer = fe["optic_manufacturer"]
    if not fresnel_order_first:
        fresnel_order_first = s_fresnel_order or extract_fresnel_order(full_text_all)
    if not fresnel_manufacturer:
        fresnel_manufacturer = extract_fresnel_manufacturer(full_text_all)

    year_fresnel_first_installed: int | None = None
    year_fresnel_upgrade: int | None = None
    fresnel_install_type: str = "none_stated"
    evidence_fresnel: str | None = None

    orig_fresnel_in_text = bool(
        re.search(
            r"\b(?:original\s+(?:\w+\s+){0,3}(?:fresnel|diopt(?:r)?ic|catadiopt(?:r)?ic)|"
            r"(?:fresnel|diopt(?:r)?ic|catadiopt(?:r)?ic)\s+(?:lens|optic|apparatus)\s+was\s+original|"
            r"built\s+with\s+a\s+(?:\w+\s+){0,3}(?:fresnel|diopt(?:r)?ic))\b",
            full_text_all,
            re.I,
        )
    )

    if fresnel_events:
        fe0 = fresnel_events[0]
        yf = int(fe0["event_year"])
        year_fresnel_first_installed = yf
        evidence_fresnel = fe0["evidence_quote"]

        is_at_first_light = anchor_first is not None and abs(yf - anchor_first) <= 1
        has_new_tower_window = any(abs(sy - yf) <= 1 for sy in subsequent_tower_years) or bool(
            re.search(
                r"\b(?:new\s+(?:brick|stone|granite|iron|concrete|wooden)?\s*(?:tower|lighthouse)|rebuilt|replacement\s+tower|present\s+tower|the\s+18\d{2}\s+tower\s+had)\b",
                evidence_fresnel or "",
                re.I,
            )
        )

        if is_at_first_light:
            fresnel_install_type = "original_with_first_light"
            year_fresnel_upgrade = None
            fe0["event_type"] = "fresnel_original"
        elif anchor_first is not None and yf > anchor_first + 1:
            fresnel_install_type = "conversion_with_new_tower" if has_new_tower_window else "conversion_existing_station"
            year_fresnel_upgrade = yf
            fe0["event_type"] = "fresnel_conversion"
        elif fe0.get("_extra_tag") == "explicit_pre_fresnel_replacement":
            fresnel_install_type = "conversion_with_new_tower" if has_new_tower_window else "conversion_existing_station"
            year_fresnel_upgrade = yf
            fe0["event_type"] = "fresnel_conversion"
        else:
            fresnel_install_type = "fresnel_dated_first_lit_unknown"
            year_fresnel_upgrade = None
            fe0["event_type"] = "fresnel_original"

        for fe_later in fresnel_events[1:]:
            fe_later["event_type"] = "fresnel_upgrade_subsequent"

        if fe0 not in raw_events:
            raw_events.append(fe0)
    elif orig_fresnel_in_text and anchor_first is not None and anchor_first >= 1823 and not has_subsequent_tower:
        year_fresnel_first_installed = int(anchor_first)
        fresnel_install_type = "original_with_first_light"
        ev_m = next((s for p in narrative_paragraphs for s in split_sentences(p) if FRESNEL_VOCAB_RE.search(s)), None)
        evidence_fresnel = clip_evidence(ev_m or structured.get("ev_fresnel_structured"), 240)
        raw_events.append(
            {
                "event_type": "fresnel_original",
                "event_year": year_fresnel_first_installed,
                "event_date_raw": str(year_fresnel_first_installed),
                "event_precision": "year",
                "optic_order": fresnel_order_first,
                "optic_manufacturer": fresnel_manufacturer,
                "evidence_quote": evidence_fresnel,
                "extraction_method": narrative_method,
                "confidence": "medium",
                "_extra_tag": "original_fresnel_with_single_tower",
            }
        )
    elif s_fresnel_mentioned or FRESNEL_VOCAB_RE.search(full_text_all):
        sub_f_evts = [e for e in raw_events if e["event_type"] == "fresnel_upgrade_subsequent"]
        if sub_f_evts:
            fresnel_install_type = "subsequent_fresnel_change_first_undated"
            evidence_fresnel = sub_f_evts[0]["evidence_quote"]
        else:
            fresnel_install_type = "fresnel_undated"
            ev_m = next((s for p in narrative_paragraphs for s in split_sentences(p) if FRESNEL_VOCAB_RE.search(s)), None)
            evidence_fresnel = clip_evidence(ev_m or structured.get("ev_fresnel_structured"), 240)

    for e in raw_events:
        if e["event_type"] == "fresnel_candidate":
            e["event_type"] = "fresnel_upgrade_subsequent"

    # --- 4. Co-intervention flags within +-1 year of Fresnel installation ---
    co_new_tower = False
    co_height = False
    co_reloc = False
    co_fog = False
    co_fuel = False
    co_char = False
    co_summary_parts: list[str] = []
    co_ev_snippets: list[str] = []

    ref_fresnel_yr = year_fresnel_upgrade if year_fresnel_upgrade is not None else year_fresnel_first_installed
    if ref_fresnel_yr is not None:
        yf = ref_fresnel_yr
        ev_f_txt = evidence_fresnel or ""

        for e in raw_events:
            ey = e["event_year"]
            if abs(ey - yf) > 1:
                continue
            et = e["event_type"]
            if et == "tower_rebuilt_or_replaced":
                co_new_tower = True
                co_summary_parts.append(f"new_tower:{ey}")
                if e.get("evidence_quote"):
                    co_ev_snippets.append(e["evidence_quote"])
            elif et == "tower_heightened":
                co_height = True
                co_summary_parts.append(f"height_change:{ey}")
                if e.get("evidence_quote"):
                    co_ev_snippets.append(e["evidence_quote"])
            elif et == "tower_relocated":
                co_reloc = True
                co_summary_parts.append(f"relocation:{ey}")
                if e.get("evidence_quote"):
                    co_ev_snippets.append(e["evidence_quote"])
            elif et == "fog_signal_added_or_upgraded":
                co_fog = True
                co_summary_parts.append(f"fog_signal:{ey}")
                if e.get("evidence_quote"):
                    co_ev_snippets.append(e["evidence_quote"])
            elif et == "fuel_or_illuminant_change":
                co_fuel = True
                co_summary_parts.append(f"fuel_change:{ey}")
                if e.get("evidence_quote"):
                    co_ev_snippets.append(e["evidence_quote"])
            elif et == "characteristic_change":
                co_char = True
                co_summary_parts.append(f"characteristic_change:{ey}")
                if e.get("evidence_quote"):
                    co_ev_snippets.append(e["evidence_quote"])

        # Same-sentence clause checks ONLY on the clause containing yf (avoids blaming a 25-yr-later fuel change in the same sentence!)
        f_clauses = re.split(r";\s+|\band\s+in\s+(?:1[89]\d{2}|20\d{2})\b|,\s+(?=(?:but|however|while|and\s+in\s+\d{4})\b)", ev_f_txt, flags=re.I)
        ev_f_local = next((fc for fc in f_clauses if str(yf) in fc), ev_f_txt)

        if not co_new_tower and re.search(
            r"\b(?:new\s+(?:brick|stone|granite|iron|concrete|wooden)?\s*(?:tower|lighthouse)|rebuilt|replacement\s+tower|present\s+tower|the\s+18\d{2}\s+tower\s+had)\b",
            ev_f_local,
            re.I,
        ):
            if fresnel_install_type != "original_with_first_light":
                co_new_tower = True
                co_summary_parts.append(f"new_tower_clause:{yf}")
        if not co_height and TOWER_HEIGHTENED_RE.search(ev_f_local):
            co_height = True
            co_summary_parts.append(f"height_change_clause:{yf}")
        if not co_reloc and TOWER_RELOCATED_RE.search(ev_f_local):
            co_reloc = True
            co_summary_parts.append(f"relocation_clause:{yf}")
        if not co_fog and FOG_SIGNAL_RE.search(ev_f_local) and not FOG_REMOVAL_GUARD.search(ev_f_local):
            co_fog = True
            co_summary_parts.append(f"fog_signal_clause:{yf}")
        if not co_fuel and FUEL_CHANGE_RE.search(ev_f_local):
            co_fuel = True
            co_summary_parts.append(f"fuel_change_clause:{yf}")
        if not co_char and CHARACTERISTIC_CHANGE_RE.search(ev_f_local):
            co_char = True
            co_summary_parts.append(f"characteristic_change_clause:{yf}")

    co_summary_parts = sorted(set(co_summary_parts))
    pure_fresnel_candidate = bool(
        year_fresnel_upgrade is not None
        and fresnel_install_type == "conversion_existing_station"
        and not co_new_tower
        and not co_height
        and not co_reloc
    )
    evidence_co = clip_evidence(" | ".join(dict.fromkeys(co_ev_snippets)), 240) if co_ev_snippets else None

    auto_years = sorted({e["event_year"] for e in raw_events if e["event_type"] == "automated"})
    deact_years = sorted({e["event_year"] for e in raw_events if e["event_type"] == "deactivated"})
    year_automated = auto_years[0] if auto_years else None
    year_deactivated = deact_years[0] if deact_years else None

    has_struct = bool(s_est_yr or s_first_lit_yr or s_cur_tower_yr or s_built_yr)
    has_narr = len(narrative_paragraphs) > 0 and any(e["extraction_method"] != "structured_field" for e in raw_events)
    if has_struct and has_narr:
        tier = "A_structured_plus_narrative"
    elif has_narr:
        tier = "B_explicit_narrative"
    elif has_struct:
        tier = "C_structured_only"
    else:
        tier = "D_partial_or_ambiguous"

    event_rows: list[dict[str, Any]] = []
    dedup_e: set[tuple[str, int, str]] = set()
    active_co_str = "|".join(co_summary_parts) if co_summary_parts else None
    for idx, e in enumerate(sorted(raw_events, key=lambda x: (x["event_year"], x["event_type"]))):
        dk = (e["event_type"], e["event_year"], e["extraction_method"])
        if dk in dedup_e:
            continue
        dedup_e.add(dk)
        is_fresnel_evt = e["event_type"] in ("fresnel_conversion", "fresnel_original") and e["event_year"] == ref_fresnel_yr
        event_rows.append(
            {
                "event_id": f"{chronicle_id}#{e['event_type']}:{e['event_year']}:{idx}",
                "chronicle_id": chronicle_id,
                "source": source,
                "source_url": source_url,
                "archive_url": archive_url,
                "license": license_id,
                "open_redistribution_ok": open_redistribution_ok,
                "station_name": station_name,
                "country": country,
                "region_or_state": region_or_state,
                "event_type": e["event_type"],
                "event_year": int(e["event_year"]),
                "event_date_raw": e["event_date_raw"],
                "event_precision": e["event_precision"],
                "optic_order": e.get("optic_order"),
                "optic_manufacturer": e.get("optic_manufacturer"),
                "co_intervention_flags": active_co_str if is_fresnel_evt else None,
                "evidence_quote": e["evidence_quote"],
                "extraction_method": e["extraction_method"],
                "confidence": e["confidence"],
            }
        )

    station_row = {
        "chronicle_id": chronicle_id,
        "source": source,
        "source_station_id": source_station_id,
        "source_url": source_url,
        "archive_url": archive_url,
        "raw_file": raw_file,
        "raw_sha256": raw_sha256,
        "license": license_id,
        "open_redistribution_ok": open_redistribution_ok,
        "source_attribution": source_attribution,
        "station_name": station_name,
        "station_kind": station_kind,
        "region_or_state": region_or_state,
        "country": country,
        "lat": lat,
        "lon": lon,
        "tower_height_m": tower_height_m,
        "focal_height_m": focal_height_m,
        "nominal_range_nm": nominal_range_nm,
        "year_station_established": int(s_est_yr) if s_est_yr is not None else None,
        "year_first_lit": int(year_first_lit) if year_first_lit is not None else None,
        "date_first_lit_raw": date_first_lit_raw,
        "first_lit_basis": first_lit_basis,
        "year_first_tower_built": int(year_first_tower_built) if year_first_tower_built is not None else None,
        "year_current_or_last_tower_lit": int(year_current_or_last_tower_lit) if year_current_or_last_tower_lit is not None else None,
        "subsequent_tower_years": json.dumps(subsequent_tower_years),
        "has_subsequent_tower": has_subsequent_tower,
        "tower_rebuild_count": len(subsequent_tower_years),
        "year_fresnel_first_installed": int(year_fresnel_first_installed) if year_fresnel_first_installed is not None else None,
        "year_fresnel_upgrade": int(year_fresnel_upgrade) if year_fresnel_upgrade is not None else None,
        "fresnel_install_type": fresnel_install_type,
        "fresnel_order_first": fresnel_order_first,
        "fresnel_manufacturer": fresnel_manufacturer,
        "year_automated": int(year_automated) if year_automated is not None else None,
        "year_deactivated": int(year_deactivated) if year_deactivated is not None else None,
        "co_new_tower_at_fresnel": co_new_tower,
        "co_height_change_at_fresnel": co_height,
        "co_relocation_at_fresnel": co_reloc,
        "co_fog_signal_at_fresnel": co_fog,
        "co_fuel_change_at_fresnel": co_fuel,
        "co_characteristic_change_at_fresnel": co_char,
        "pure_fresnel_conversion_candidate": pure_fresnel_candidate,
        "co_intervention_summary": "|".join(co_summary_parts) if co_summary_parts else "none_detected",
        "evidence_first_lit": evidence_first_lit,
        "evidence_subsequent_tower": evidence_subsequent_tower,
        "evidence_fresnel": evidence_fresnel,
        "evidence_co_interventions": evidence_co,
        "extraction_quality_tier": tier,
        "has_internal_date_conflict": has_internal_conflict,
        "quality_flags": ";".join(sorted(set(quality_flags))) if quality_flags else None,
        "n_events": len(event_rows),
    }
    return station_row, event_rows


# =============================================================================
# SOURCE-SPECIFIC PARSERS
# =============================================================================


def _read_meta(raw_path: Path) -> dict[str, Any]:
    meta_path = raw_path.with_name(raw_path.name + ".meta.json")
    if meta_path.exists():
        return json.loads(meta_path.read_text(encoding="utf-8"))
    return {}


def parse_uscg_historian_wayback() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Universal line-block parser for all 32 USCG Historian's Office state/PR HTML pages.

    Handles both <blockquote>-wrapped states (CA/AK/CT/DE) and flat <p>/<hr> states (MA/ME/MI/VA),
    capturing ALL structured fields ('Station Established', 'Date Built', 'Year Current Tower First Lit',
    'First Lit', 'Lens', 'Original Lens/Optic') AND full 'Historical Information' narratives.
    """
    stations, events = [], []
    base = RAW_DIR / "uscg_historian_wayback"
    if not base.exists():
        return stations, events

    field_key_re = re.compile(
        r"^(Lighthouse Name|Name of Lighthouse|Location|Address|Station Authorized|Station Established|Date Built|Year Built|"
        r"Year Current\s*/?\s*(?:Last\s+)?Tower(?:\(s\)|s)?\s+First\s+Lit|"
        r"Year\s+(?:Last|Present|Current)\s+Tower\s+First\s+Lit|First\s+Lit|Operational\??|Automated\??|"
        r"Deactivated|Status|Foundation Materials?|Construction Materials?|Type of Structure|Tower Shape|"
        r"Height|Tower Height|Markings(?:\s*/\s*Pattern)?|Characteristics?|Relationship to Other Structures?|"
        r"Original Lens|Original Optic|Present Optic|Current Optic|Lens|Range|Foghorn|Fog Signal|"
        r"Rear Range Light|Front Range Light|Appropriation|First Keeper|Current Use)\s*[:?]\s*(.*)$",
        re.I,
    )
    start_anchor_re = re.compile(
        r"^(?:Station Established|Date Built|Year Current\s*/?\s*(?:Last\s+)?Tower(?:\(s\)|s)?\s+First\s+Lit)\s*[:?]",
        re.I,
    )
    skip_title_re = re.compile(
        r"^(?:Return to|Back to|Click here|More Information|Historic Light Station|Information|& Photography|"
        r"Photographs?:?|Photo(?:s|graph)?\s+(?:Courtesy|of)|Note:|Keepers?:?|Sources?:?|Historical\s+Information|"
        r"Historic\s+Tower(?:\s+with\b.*)?|Original\s+Tower.*|Current\s+Tower.*|"
        r"Security Levels|Contact Webmaster|Coast Guard|Historian's|Office|USCG Home|Skip Navigation|"
        r"\d{1,2}\s*°.*|\d+\s+miles\s+.*|"
        r"ALABAMA|ALASKA|CALIFORNIA|CONNECTICUT|DELAWARE|FLORIDA|GEORGIA|HAWAII|ILLINOIS|INDIANA|"
        r"LOUISIANA|MAINE|MARYLAND|MASSACHUSETTS|MICHIGAN|MINNESOTA|MISSISSIPPI|NEW HAMPSHIRE|"
        r"NEW JERSEY|NEW YORK|NORTH CAROLINA|OHIO|OREGON|PENNSYLVANIA|PUERTO RICO|RHODE ISLAND|"
        r"SOUTH CAROLINA|TEXAS|VERMONT|VIRGINIA|WASHINGTON|WISCONSIN)$",
        re.I,
    )

    for html_path in sorted(base.glob("LH*.html")):
        state = html_path.stem[2:].upper()
        country = "PR" if state == "PR" else "US"
        meta = _read_meta(html_path)
        raw_html = html_path.read_text(encoding="utf-8", errors="replace")
        raw_sha = meta.get("sha256") or sha256_file(html_path)
        canonical_url = meta.get("canonical_url") or f"http://www.uscg.mil/history/weblighthouses/LH{state}.asp"
        archive_url = meta.get("archive_url")
        license_id = meta.get("license") or "U.S. Federal Government work (USCG Historian's Office via Wayback Machine)"

        lines = html_to_lines(raw_html, drop_nav=False)
        page_attrib = None
        for ln in lines[:80]:
            if re.search(r"provided\s+through\s+the\s+courtesy\s+of|historical\s+information.{0,30}courtesy\s+of", ln, re.I):
                page_attrib = clip_evidence(ln, 200)
                break

        # Find every station's anchor line ("Station Established:" or "Date Built:")
        # Deduplicate clusters where both appear within 4 lines of each other
        anchors: list[int] = []
        for idx, ln in enumerate(lines):
            if start_anchor_re.match(ln):
                if not anchors or idx - anchors[-1] > 6:
                    anchors.append(idx)

        # For each anchor, walk back up to 7 lines to include Name/Location/Address + the station heading line
        starts: list[tuple[int, int]] = []  # (block_start_idx, anchor_idx)
        for a_idx in anchors:
            b_start = a_idx
            for back in range(1, 8):
                j = a_idx - back
                if j < 0:
                    break
                ln = lines[j]
                if re.match(r"^(?:Lighthouse Name|Name of Lighthouse|Location|Address|Station Authorized|Rear Range Light|Front Range Light)\s*:", ln, re.I):
                    b_start = j
                elif re.match(r"^(?:Photographs?:|Keepers?:|Sources?:|Historical Information)", ln, re.I):
                    break
                elif field_key_re.match(ln):
                    break
                elif skip_title_re.match(ln):
                    continue
                else:
                    if len(ln) <= 130:
                        b_start = j
                        if back <= 3 and j - 1 >= 0 and not skip_title_re.match(lines[j - 1]) and not field_key_re.match(lines[j - 1]) and len(lines[j - 1]) <= 90:
                            if "," in ln or ";" in ln or "/" in ln or re.match(r"^(?:ENTRANCE|RELOCATED|SOUTH|NORTH|EAST|WEST|MOUTH|OFF|\d+\s+MILES)\b", ln, re.I):
                                if re.search(r"\b(?:LIGHT|STATION|POINT|ISLAND|CAPE|HARBOR|HEAD|SHOAL|REEF|LEDGES?|ROCKS?|BAY|RIVER|CHANNEL|KEY|PASS|SOUND|BREAKWATER|ENTRANCE)\b", lines[j - 1], re.I):
                                    b_start = j - 1
                    break
            if starts and b_start <= starts[-1][0]:
                b_start = a_idx
            starts.append((b_start, a_idx))

        seen_ids: set[str] = set()
        for k, (b_start, a_idx) in enumerate(starts):
            b_end = starts[k + 1][0] if k + 1 < len(starts) else len(lines)
            block = lines[b_start:b_end]
            if not block:
                continue

            kv: dict[str, str] = {}
            hist_lines: list[str] = []
            title_candidates: list[str] = []
            in_hist = False
            in_photos = False
            seen_first_field = False
            station_attrib = page_attrib

            for ln in block:
                if re.match(r"^(?:Photographs?:?|Photos?:?|Keepers?:?|Sources?:?|Back to|Return to|Privacy Policy)\s*$", ln, re.I) or re.match(r"^Keepers?:\s*$", ln, re.I):
                    in_photos = True
                    in_hist = False
                    continue
                if re.match(r"^Historical\s+Information\s*:?\s*(.*)$", ln, re.I):
                    in_hist = True
                    in_photos = False
                    rest = re.sub(r"^Historical\s+Information\s*:?\s*", "", ln, flags=re.I).strip()
                    if rest:
                        hist_lines.append(rest)
                    continue
                if in_photos:
                    continue
                if re.search(r"(?:researched\s+and\s+drafted\s+by|courtesy\s+of|submitted\s+by|compiled\s+by)\s+.{4,140}", ln, re.I):
                    station_attrib = clip_evidence(ln, 200)
                    continue
                if in_hist:
                    # Stop if footer/USCG disclaimer starts
                    if re.match(r"^(?:Privacy Policy|U\.S\. Department of Homeland|DHS Office|WhiteHouse\.gov|Accessibility|FOIA)\b", ln, re.I):
                        break
                    hist_lines.append(ln)
                    continue
                m_kv = field_key_re.match(ln)
                if m_kv:
                    seen_first_field = True
                    k_norm = re.sub(r"\s+", " ", m_kv.group(1)).strip().lower().rstrip("?")
                    v_clean = m_kv.group(2).strip()
                    if v_clean and k_norm not in kv:
                        kv[k_norm] = v_clean
                elif not seen_first_field and not skip_title_re.match(ln):
                    title_candidates.append(ln)

            # Pick cleanest station name
            station_name = ""
            if kv.get("lighthouse name"):
                station_name = kv["lighthouse name"]
            elif kv.get("name of lighthouse"):
                station_name = kv["name of lighthouse"]
            elif title_candidates:
                station_name = title_candidates[0]
                if len(title_candidates) >= 2 and re.match(r"^(?:LIGHT(?:HOUSE|S)?|STATION|RANGE LIGHTS?)$", title_candidates[1], re.I):
                    station_name = f"{title_candidates[0]} {title_candidates[1]}"
            station_name = re.sub(r"^\d{4}\s+", "", station_name)
            station_name = re.sub(r"\s+", " ", station_name).strip(" :-*")
            if not station_name or len(station_name) < 3:
                continue
            uscg_lat, uscg_lon = parse_lat_lon_from_text(" ".join(block[:8]))
            if station_name.isupper():
                station_name = station_name.title()
                station_name = re.sub(r"\b(Of|The|And|At|In|On|To|By|De|La|Del)\b", lambda m: m.group(0).lower(), station_name)
                station_name = station_name[0].upper() + station_name[1:]

            est_raw = kv.get("station established")
            date_built_raw = kv.get("date built") or kv.get("year built")
            fl_raw = kv.get("first lit")
            cur_raw = next((v for k_n, v in kv.items() if "tower" in k_n and "first lit" in k_n), None)
            auto_raw = kv.get("automated")
            deact_raw = kv.get("deactivated")
            status_raw = kv.get("status")
            lens_raw = kv.get("original lens") or kv.get("original optic") or kv.get("lens")
            optic_raw = kv.get("original optic") or kv.get("present optic") or kv.get("current optic")
            height_raw = kv.get("tower height") or kv.get("height")
            range_raw = kv.get("range")

            est_yr, est_d, est_p = parse_first_year(est_raw, min_yr=1700)
            fl_yr, fl_d, fl_p = parse_first_year(fl_raw, min_yr=1700)
            cur_yr, cur_d, cur_p = parse_first_year(cur_raw, min_yr=1700)

            # Handle Virginia/Maryland "Date Built: Original tower - 1828, current tower - 1895" or "Date Built: 1829"
            if date_built_raw and est_yr is None:
                db_dates = extract_dates_in_clause(date_built_raw)
                if db_dates:
                    est_yr, est_d, est_p = db_dates[0][0], db_dates[0][1], db_dates[0][2]
                    est_raw = f"Date Built: {date_built_raw}"
                    if len(db_dates) >= 2 and cur_yr is None and db_dates[-1][0] > est_yr + 1:
                        cur_yr, cur_d, cur_p = db_dates[-1][0], db_dates[-1][1], db_dates[-1][2]
                        cur_raw = f"Date Built: {date_built_raw}"

            auto_yr, auto_d, auto_p = (
                parse_first_year(auto_raw, min_yr=1900)
                if auto_raw and not re.match(r"^(?:no|n/a|none)\b", auto_raw, re.I)
                else (None, None, None)
            )
            deact_yr, deact_d, deact_p = (
                parse_first_year(deact_raw, min_yr=1750)
                if deact_raw and not re.match(r"^(?:no|n/a|none)\b", deact_raw, re.I)
                else (None, None, None)
            )
            if deact_yr is None and status_raw and re.search(r"\b(?:dismantled|deactivated|discontinued|destroyed)\b", status_raw, re.I):
                deact_yr, deact_d, deact_p = parse_first_year(status_raw, min_yr=1750)

            # If Lens: field contains rich prose sentences (like LHVA Assateague: "The 1867 tower had a first order Fresnel lens..."), feed it to narrative parser!
            extra_prose = []
            if kv.get("lens") and len(kv["lens"]) > 35 and re.search(r"\b18\d{2}|19\d{2}\b", kv["lens"]):
                extra_prose.append(kv["lens"])
            if kv.get("original lens") and len(kv["original lens"]) > 35 and re.search(r"\b18\d{2}|19\d{2}\b", kv["original lens"]):
                extra_prose.append(kv["original lens"])

            lens_combo = " ; ".join(dict.fromkeys(x for x in [lens_raw, optic_raw] if x))
            fresnel_mentioned_struct = bool(FRESNEL_VOCAB_RE.search(lens_combo))
            fresnel_order_struct = extract_fresnel_order(lens_combo)
            fresnel_yr_struct = None
            if lens_raw and re.fullmatch(r"\s*(18[2-9]\d|19\d{2})\s*", lens_raw) and fresnel_mentioned_struct:
                fresnel_yr_struct = int(lens_raw.strip())

            slug = slugify(station_name)
            cid = f"uscg_wb:{state}:{slug}"
            if cid in seen_ids:
                k_i = 2
                while f"{cid}_{k_i}" in seen_ids:
                    k_i += 1
                cid = f"{cid}_{k_i}"
            seen_ids.add(cid)

            is_lightship = bool(re.search(r"\blight\s*ship\b|\blight\s*vessel\b", station_name, re.I))
            open_ok = station_attrib is None

            structured = {
                "year_station_established": est_yr,
                "raw_station_established": est_d,
                "prec_station_established": est_p,
                "ev_station_established": (est_raw if (est_raw and est_raw.startswith("Date Built:")) else f"Station Established: {est_raw}") if est_raw else None,
                "year_first_lit": fl_yr,
                "raw_first_lit": fl_d,
                "prec_first_lit": fl_p,
                "ev_first_lit": f"First Lit: {fl_raw}" if fl_raw else None,
                "year_current_tower_lit": cur_yr,
                "raw_current_tower": cur_d,
                "prec_current_tower": cur_p,
                "ev_current_tower": f"Year Current/Last Tower(s) First Lit: {cur_raw}" if cur_raw else None,
                "year_automated": auto_yr,
                "raw_automated": auto_d,
                "prec_automated": auto_p,
                "ev_automated": f"Automated: {auto_raw}" if auto_raw else None,
                "year_deactivated": deact_yr,
                "raw_deactivated": deact_d,
                "prec_deactivated": deact_p,
                "ev_deactivated": f"Deactivated: {deact_raw or status_raw}" if (deact_raw or status_raw) else None,
                "fresnel_mentioned_structured": fresnel_mentioned_struct,
                "fresnel_order_structured": fresnel_order_struct,
                "year_fresnel_structured": fresnel_yr_struct,
                "ev_fresnel_structured": f"Original Lens/Optic: {lens_combo}" if lens_combo else None,
            }

            st_row, ev_rows = synthesize_station_chronology(
                chronicle_id=cid,
                source="uscg_historian_wayback",
                source_station_id=f"{state}:{slug}",
                source_url=canonical_url,
                archive_url=archive_url,
                raw_file=str(html_path.relative_to(ROOT)),
                raw_sha256=raw_sha,
                license_id=license_id,
                open_redistribution_ok=open_ok,
                source_attribution=station_attrib,
                station_name=station_name,
                station_kind="lightvessel" if is_lightship else "lighthouse",
                region_or_state=state,
                country=country,
                lat=uscg_lat,
                lon=uscg_lon,
                tower_height_m=parse_height_m(height_raw),
                focal_height_m=None,
                nominal_range_nm=parse_range_nm(range_raw),
                structured=structured,
                narrative_paragraphs=extra_prose + hist_lines,
                narrative_method="narrative_bullet",
            )
            stations.append(st_row)
            events.extend(ev_rows)

    return stations, events


def parse_uscg_cg232() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse Project Gutenberg #48617: U.S. Coast Guard 'Historically Famous Lighthouses' (CG-232)."""
    stations, events = [], []
    txt_path = RAW_DIR / "uscg_cg232_gutenberg" / "pg48617.txt"
    if not txt_path.exists():
        return stations, events
    meta = _read_meta(txt_path)
    raw_sha = meta.get("sha256") or sha256_file(txt_path)
    raw = txt_path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")

    start_idx = raw.find("_ALASKA_")
    end_idx = raw.find("_BIBLIOGRAPHY_")
    if end_idx < 0:
        end_idx = raw.find("*** END OF THE PROJECT GUTENBERG")
    if start_idx < 0:
        return stations, events
    body = raw[start_idx:end_idx]

    state_rx = re.compile(r"^_([A-Z][A-Z ]+)_\s*$", re.M)
    matches = list(state_rx.finditer(body))
    seen: set[str] = set()
    for i, m in enumerate(matches):
        st_name = m.group(1).strip().upper()
        st_code = US_STATE_NAME_TO_CODE.get(st_name)
        if not st_code:
            continue
        seg = body[m.end() : matches[i + 1].start() if i + 1 < len(matches) else len(body)]
        lines = [ln.strip() for ln in seg.splitlines()]
        title_parts = []
        body_start = 0
        for idx, ln in enumerate(lines):
            if not ln:
                if title_parts:
                    body_start = idx + 1
                    break
                continue
            if ln.startswith("[") or not ln.isupper():
                body_start = idx
                break
            title_parts.append(ln)
            body_start = idx + 1
        if not title_parts:
            continue
        raw_title = re.sub(r"\s+", " ", " ".join(title_parts)).strip()
        clean_title = raw_title.split(",")[0].strip().title()
        clean_title = re.sub(r"\b(Of|The|And|At|In|On)\b", lambda mm: mm.group(0).lower(), clean_title)
        clean_title = clean_title[0].upper() + clean_title[1:]
        if "Standard Rock" in clean_title:
            clean_title = clean_title.replace("Standard Rock", "Stannard Rock")
        if "Boon Island" in clean_title and st_code == "LA":
            st_code = "ME"
        if "cape hatteras" in clean_title.lower():
            continue

        paras = [
            re.sub(r"\s+", " ", p).strip()
            for p in "\n".join(lines[body_start:]).split("\n\n")
            if p.strip() and not p.strip().startswith("[Illustration")
        ]
        slug = slugify(clean_title)
        cid = f"uscg_cg232:{st_code}:{slug}"
        if cid in seen:
            continue
        seen.add(cid)

        st_row, ev_rows = synthesize_station_chronology(
            chronicle_id=cid,
            source="uscg_cg232_gutenberg",
            source_station_id=f"{st_code}:{slug}",
            source_url=meta.get("canonical_url") or "https://www.gutenberg.org/ebooks/48617",
            archive_url=None,
            raw_file=str(txt_path.relative_to(ROOT)),
            raw_sha256=raw_sha,
            license_id=meta.get("license") or "Public Domain (U.S. Coast Guard CG-232 via Project Gutenberg #48617)",
            open_redistribution_ok=True,
            source_attribution=None,
            station_name=clean_title,
            station_kind="lighthouse",
            region_or_state=st_code,
            country="PR" if st_code == "PR" else "US",
            lat=None,
            lon=None,
            tower_height_m=None,
            focal_height_m=None,
            nominal_range_nm=None,
            structured={},
            narrative_paragraphs=paras,
            narrative_method="narrative_prose",
        )
        stations.append(st_row)
        events.extend(ev_rows)
    return stations, events


def parse_nps_gov() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse curated official NPS.gov single-station lighthouse pages (excluding Cape Hatteras)."""
    stations, events = [], []
    pages_dir = RAW_DIR / "nps_gov" / "pages"
    if not pages_dir.exists():
        return stations, events

    nps_park_state = {
        "acad": "ME", "apis": "WI", "asis": "VA", "bisc": "FL", "boha": "MA",
        "cabr": "CA", "caco": "MA", "caha": "NC", "calo": "NC", "came": "VA",
        "drto": "FL", "fiis": "NY", "fopu": "GA", "gate": "NJ", "goga": "CA",
        "guis": "MS", "gwmp": "VA", "isro": "MI", "kala": "HI", "piro": "MI",
        "pore": "CA", "slbe": "MI",
    }
    slug_state_hints = {
        "alcatraz": "CA", "point_bonita": "CA", "point_reyes": "CA", "point_loma": "CA",
        "bodie": "NC", "ocracoke": "NC", "cape_lookout": "NC", "cape_henry": "VA",
        "assateague": "VA", "old_point_comfort": "VA", "jonespoint": "VA",
        "fowey_rocks": "FL", "dry_tortugas": "FL", "sandy_hook": "NJ", "navesink": "NJ",
        "robbins_reef": "NJ", "fire_island": "NY", "three_sisters": "MA",
        "cockspur": "GA", "concord_point": "MD", "thomas_point": "MD", "fort_washington": "MD",
        "ship_island": "MS", "shipisland": "MS", "isle_royale": "MI", "passage_island": "MI",
        "rock_harbor": "MI", "rock_of_ages": "MI", "au_sable": "MI", "ausable": "MI",
        "south_manitou": "MI", "michigan_island": "WI", "raspberry_island": "WI",
        "cattle_point": "WA", "admiralty_head": "WA",
    }
    multi_station_pages = {
        "acad_learn_historyculture_lighthouses",
        "apis_learn_historyculture_lighthouses",
        "boha_learn_historyculture_lighthouses",
        "caha_learn_historyculture_lightstations",
        "gate_learn_historyculture_lighthousekeepers",
        "isro_learn_historyculture_lighthouses",
        "articles_000_navesink_lighthouse_and_robbins_reef_lighthouse_lighting_the_way_through_new_york_bay_teaching_with_historic_places",
    }

    for html_path in sorted(pages_dir.glob("*.html")):
        slug = html_path.stem
        if "hatteras" in slug.lower() or "chls" in slug.lower():
            continue
        if slug in multi_station_pages:
            continue

        meta = _read_meta(html_path)
        raw_html = html_path.read_text(encoding="utf-8", errors="replace")
        raw_sha = meta.get("sha256") or sha256_file(html_path)
        canonical_url = meta.get("canonical_url") or ""
        license_id = meta.get("license") or "Public Domain (U.S. National Park Service, 17 U.S.C. 105)"

        h1_m = re.search(r"<h1[^>]*>(.*?)</h1>", raw_html, flags=re.S | re.I)
        title_m = re.search(r"<title[^>]*>(.*?)</title>", raw_html, flags=re.S | re.I)
        raw_title = html.unescape(re.sub(r"<[^>]+>", " ", (h1_m.group(1) if h1_m else (title_m.group(1) if title_m else slug))))
        raw_title = re.sub(r"\s+", " ", raw_title).strip()
        station_name = re.sub(r"\s*(?:\(U\.S\. National Park Service\)|-\s*.*$)", "", raw_title).strip()
        station_name = re.sub(r"^(?:History of (?:the )?|The |A Visit to |Civil War and (?:the )?|Stories:\s*)", "", station_name, flags=re.I).strip()
        if not station_name or len(station_name) < 4 or "hatteras" in station_name.lower():
            continue

        name_overrides = {
            "slbe_learn_historyculture_lighthousehistory": "South Manitou Island Lighthouse",
            "kala_learn_historyculture_lighthouse": "Molokai Lighthouse",
            "pore_learn_historyculture_stories_maritime_lighthouse": "Point Reyes Lighthouse",
            "calo_learn_historyculture_civil_war_lighthouse": "Cape Lookout Lighthouse",
            "drto_learn_historyculture_lighthouses": "Dry Tortugas Lighthouse (Loggerhead Key)",
            "orgs_1635_dry_tortugas_lighthouse": "Dry Tortugas Lighthouse (Loggerhead Key)",
            "cabr_learn_historyculture_the_lighthouses_of_cabrillo_national_monument": "Old Point Loma Lighthouse",
            "came_cape_henry_lighthouses": "Cape Henry Lighthouse",
            "fiis_learn_historyculture_first_fire_island_lighthouse": "Fire Island Lighthouse",
            "thingstodo_ebey_s_reserve_fort_casey_admiralty_head_lighthouse": "Admiralty Head Lighthouse",
        }
        station_name = name_overrides.get(slug, station_name)

        main_m = re.search(r"<main[^>]*>(.*?)</main>", raw_html, flags=re.S | re.I)
        body_html = main_m.group(1) if main_m else raw_html
        lines = html_to_lines(body_html)
        paras = [
            ln for ln in lines
            if len(ln) >= 35
            and not re.match(r"^(?:Official websites use|A \.gov website|Secure \.gov|Share sensitive|Skip to|National Park Service|Last updated:|Contact Us|Experience Your America|Download the NPS|Looking for U\.S\.|Related Articles|Tags:)", ln, re.I)
        ]
        if not paras:
            continue

        state = nps_park_state.get(slug.split("_")[0])
        if not state:
            for key, st_code in slug_state_hints.items():
                if key in slug.lower():
                    state = st_code
                    break

        cid = f"nps_gov:{slug}"
        st_row, ev_rows = synthesize_station_chronology(
            chronicle_id=cid,
            source="nps_gov",
            source_station_id=slug,
            source_url=canonical_url,
            archive_url=None,
            raw_file=str(html_path.relative_to(ROOT)),
            raw_sha256=raw_sha,
            license_id=license_id,
            open_redistribution_ok=True,
            source_attribution=None,
            station_name=station_name,
            station_kind="lighthouse",
            region_or_state=state,
            country="US",
            lat=None,
            lon=None,
            tower_height_m=None,
            focal_height_m=None,
            nominal_range_nm=None,
            structured={},
            narrative_paragraphs=paras,
            narrative_method="narrative_prose",
        )
        stations.append(st_row)
        events.extend(ev_rows)
    return stations, events


def parse_trinity_house() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse all official Trinity House lighthouse & lightvessel pages."""
    stations, events = [], []
    pages_dir = RAW_DIR / "trinity_house" / "pages"
    if not pages_dir.exists():
        return stations, events

    country_override = {
        "alderney_lighthouse": "GG",
        "casquets_lighthouse": "GG",
        "hanois_lighthouse": "GG",
        "sark_lighthouse": "GG",
        "europa_point_lighthouse": "GI",
    }

    for html_path in sorted(pages_dir.glob("*.html")):
        slug = html_path.stem
        meta = _read_meta(html_path)
        raw_html = html_path.read_text(encoding="utf-8", errors="replace")
        raw_sha = meta.get("sha256") or sha256_file(html_path)
        canonical_url = meta.get("canonical_url") or f"https://www.trinityhouse.co.uk/lighthouses-and-lightvessels/{slug.replace('_', '-')}"
        license_id = meta.get("license") or "Trinity House website (non-commercial research reference)"

        main_m = re.search(r"<main[^>]*>(.*?)</main>", raw_html, flags=re.S | re.I)
        if not main_m:
            continue
        lines = html_to_lines(main_m.group(1))
        if not lines:
            continue

        h1_m = re.search(r"<h1[^>]*>(.*?)</h1>", main_m.group(1), flags=re.S | re.I)
        station_name = html.unescape(re.sub(r"<[^>]+>", " ", h1_m.group(1))).strip() if h1_m else lines[0]
        station_name = re.sub(r"\s+", " ", station_name).strip()
        is_lv = "lightvessel" in slug or "lightvessel" in station_name.lower()

        kv_labels = {
            "built", "height of tower", "height of light above mean high water",
            "automated", "electrified", "optic", "character", "intensity",
            "range of light", "region",
        }
        kv: dict[str, str] = {}
        paras: list[str] = []
        stop_idx = next((idx for idx, ln in enumerate(lines) if ln in ("Not for navigation purposes", "All lighthouses", "Related pages")), len(lines))
        body_lines = lines[:stop_idx]
        i = 0
        while i < len(body_lines):
            ln = body_lines[i]
            low = ln.lower()
            if low in kv_labels and i + 1 < len(body_lines):
                kv[low] = body_lines[i + 1]
                i += 2
                continue
            m_in = re.match(r"^(Built|Automated|Electrified|Height of Tower|Height of light above Mean High Water|Optic|Range of light|Region)\s+(.+)$", ln, re.I)
            if m_in:
                kv[m_in.group(1).lower()] = m_in.group(2).strip()
                i += 1
                continue
            if len(ln) >= 35 and not ln.startswith(("©", "Image by", "Photo by")):
                paras.append(ln)
            elif re.search(r"\b1[6-9]\d{2}\b", ln) and re.search(r"Tower|Lighthouse|Beacon", ln, re.I):
                paras.append(ln)
            i += 1

        built_yr, _, _ = parse_first_year(kv.get("built"), min_yr=1500)
        auto_yr, auto_d, auto_p = parse_first_year(kv.get("automated"), min_yr=1900)
        elec_yr, _, _ = parse_first_year(kv.get("electrified"), min_yr=1850)
        optic_str = kv.get("optic") or ""

        structured = {
            "year_built_box": built_yr,
            "ev_built_box": f"Built: {kv.get('built')}" if kv.get("built") else None,
            "year_automated": auto_yr,
            "raw_automated": auto_d,
            "prec_automated": auto_p,
            "ev_automated": f"Automated: {kv.get('automated')}" if kv.get("automated") else None,
            "year_electrified": elec_yr,
            "ev_electrified": f"Electrified: {kv.get('electrified')}" if kv.get("electrified") else None,
            "fresnel_mentioned_structured": bool(FRESNEL_VOCAB_RE.search(optic_str)),
            "fresnel_order_structured": extract_fresnel_order(optic_str),
            "ev_fresnel_structured": f"Optic: {optic_str}" if optic_str else None,
        }

        st_row, ev_rows = synthesize_station_chronology(
            chronicle_id=f"trinity_house:{slug}",
            source="trinity_house",
            source_station_id=slug,
            source_url=canonical_url,
            archive_url=None,
            raw_file=str(html_path.relative_to(ROOT)),
            raw_sha256=raw_sha,
            license_id=license_id,
            open_redistribution_ok=False,
            source_attribution="Corporation of Trinity House",
            station_name=station_name,
            station_kind="lightvessel" if is_lv else "lighthouse",
            region_or_state=kv.get("region"),
            country=country_override.get(slug, "GB"),
            lat=None,
            lon=None,
            tower_height_m=parse_height_m(kv.get("height of tower")),
            focal_height_m=parse_height_m(kv.get("height of light above mean high water")),
            nominal_range_nm=parse_range_nm(kv.get("range of light")),
            structured=structured,
            narrative_paragraphs=paras,
            narrative_method="narrative_prose",
        )
        stations.append(st_row)
        events.extend(ev_rows)
    return stations, events


def parse_irish_lights() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse all 64 official Commissioners of Irish Lights lighthouse pages."""
    stations, events = [], []
    pages_dir = RAW_DIR / "irish_lights" / "pages"
    if not pages_dir.exists():
        return stations, events

    ni_slugs = {
        "black_head_antrim", "chaine_memorial", "donaghadee", "green_island",
        "haulbowline", "maidens", "mew_island", "rathlin_east", "rathlin_west",
        "rue_point", "st_john_s_point_down", "st_johns_point_down", "strangford",
    }

    for html_path in sorted(pages_dir.glob("*.html")):
        slug = html_path.stem
        meta = _read_meta(html_path)
        raw_html = html_path.read_text(encoding="utf-8", errors="replace")
        raw_sha = meta.get("sha256") or sha256_file(html_path)
        canonical_url = meta.get("canonical_url") or f"https://www.irishlights.ie/tourism/our-lighthouses/{slug}.aspx"
        license_id = meta.get("license") or "Commissioners of Irish Lights website (public information)"

        lines = html_to_lines(raw_html)
        pos_idx = next((i for i, ln in enumerate(lines) if ln == "Position:"), None)
        if pos_idx is None:
            continue

        station_name = lines[pos_idx - 1] if pos_idx >= 1 else slug.replace("_", " ").title()
        if station_name.lower() in ("aids to navigation", "our lighthouses"):
            station_name = lines[pos_idx - 2] if pos_idx >= 2 else slug.replace("_", " ").title()

        kv: dict[str, str] = {}
        start_narr = pos_idx
        il_labels = {"position:", "sectors:", "height of tower:", "height of light mhws:", "character:", "range:", "radar beacon:", "ais:"}
        i = pos_idx
        while i < min(len(lines), pos_idx + 30):
            low = lines[i].lower()
            if low in il_labels:
                if i + 1 < len(lines) and lines[i + 1].lower() not in il_labels:
                    kv[low.rstrip(":")] = lines[i + 1]
                    i += 2
                else:
                    i += 1
                start_narr = i
                continue
            if low == "aids to navigation":
                i += 1
                start_narr = i
                continue
            break

        lat, lon = parse_lat_lon_from_text(kv.get("position", ""))
        paras = []
        for ln in lines[start_narr:]:
            if re.match(r"^(?:Privacy & Cookies|Commissioners of Irish Lights\s*©|©\s*Commissioners|Site by|Related Links|Downloads|Quick Links|Bookmarks)", ln, re.I):
                break
            if re.match(r"^(?:It is also one of twelve|With aspects to appeal|Great Lighthouses of Ireland is)", ln, re.I):
                continue
            if len(ln) >= 30:
                paras.append(ln)

        country = "GB" if (slug in ni_slugs or "(antrim)" in station_name.lower() or "(down)" in station_name.lower()) else "IE"
        st_row, ev_rows = synthesize_station_chronology(
            chronicle_id=f"irish_lights:{slug}",
            source="irish_lights",
            source_station_id=slug,
            source_url=canonical_url,
            archive_url=None,
            raw_file=str(html_path.relative_to(ROOT)),
            raw_sha256=raw_sha,
            license_id=license_id,
            open_redistribution_ok=True,
            source_attribution="Commissioners of Irish Lights",
            station_name=station_name,
            station_kind="lighthouse",
            region_or_state="Northern Ireland" if country == "GB" else "Ireland",
            country=country,
            lat=lat,
            lon=lon,
            tower_height_m=parse_height_m(kv.get("height of tower")),
            focal_height_m=parse_height_m(kv.get("height of light mhws")),
            nominal_range_nm=parse_range_nm(kv.get("range")),
            structured={},
            narrative_paragraphs=paras,
            narrative_method="narrative_prose",
        )
        stations.append(st_row)
        events.extend(ev_rows)
    return stations, events


def parse_nlb_wayback() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse Northern Lighthouse Board (Scotland & Isle of Man) pages archived on Wayback Machine."""
    stations, events = [], []
    pages_dir = RAW_DIR / "nlb_wayback" / "pages"
    if not pages_dir.exists():
        return stations, events

    iom_slugs = {"chicken_rock", "douglas_head", "langness", "maughold_head", "point_of_ayre", "winkles", "calf_of_man", "bahama_bank"}

    for html_path in sorted(pages_dir.glob("*.html")):
        slug = html_path.stem
        meta = _read_meta(html_path)
        raw_html = html_path.read_text(encoding="utf-8", errors="replace")
        raw_sha = meta.get("sha256") or sha256_file(html_path)
        canonical_url = meta.get("canonical_url") or f"https://www.nlb.org.uk/lighthouses/{slug.replace('_', '-')}/"
        archive_url = meta.get("archive_url")
        license_id = meta.get("license") or "Northern Lighthouse Board website via Wayback Machine"

        lines = html_to_lines(raw_html)
        if not lines:
            continue
        h1_m = re.search(r"<h1[^>]*>(.*?)</h1>", raw_html, flags=re.S | re.I)
        station_name = html.unescape(re.sub(r"<[^>]+>", " ", h1_m.group(1))).strip() if h1_m else slug.replace("_", " ").title()
        station_name = re.sub(r"\s*[-|]\s*Northern Lighthouse Board.*$", "", station_name, flags=re.I).strip()
        if not station_name:
            station_name = slug.replace("_", " ").title()

        det_idx = next((i for i, ln in enumerate(lines) if ln == "Details"), None)
        kv: dict[str, str] = {}
        if det_idx is not None:
            nlb_labels = {"year established", "engineer", "position", "character", "elevation", "range", "structure", "public access"}
            i = det_idx + 1
            while i < min(len(lines), det_idx + 35):
                low = lines[i].lower()
                if low.startswith("see more nlb"):
                    break
                if low in nlb_labels:
                    vals = []
                    i += 1
                    while i < len(lines) and lines[i].lower() not in nlb_labels and not lines[i].lower().startswith("see more nlb"):
                        vals.append(lines[i])
                        i += 1
                    kv[low] = " ".join(vals).strip()
                    continue
                i += 1

        lat, lon = parse_lat_lon_from_text(kv.get("position", ""))
        est_yr, est_d, est_p = parse_first_year(kv.get("year established"), min_yr=1600)

        hist_start = next((i + 1 for i, ln in enumerate(lines) if ln == "History"), 0)
        hist_end = det_idx if det_idx is not None else len(lines)
        paras = [
            ln for ln in lines[hist_start:hist_end]
            if len(ln) >= 30 and not re.match(r"^(?:Skip to content|Find out more|©)", ln, re.I)
        ]

        structured = {
            "year_station_established": est_yr,
            "raw_station_established": est_d,
            "prec_station_established": est_p,
            "ev_station_established": f"Year Established: {kv.get('year established')}" if kv.get("year established") else None,
        }

        country = "IM" if slug in iom_slugs else "GB"
        st_row, ev_rows = synthesize_station_chronology(
            chronicle_id=f"nlb_wb:{slug}",
            source="nlb_wayback",
            source_station_id=slug,
            source_url=canonical_url,
            archive_url=archive_url,
            raw_file=str(html_path.relative_to(ROOT)),
            raw_sha256=raw_sha,
            license_id=license_id,
            open_redistribution_ok=False,
            source_attribution="Northern Lighthouse Board",
            station_name=station_name,
            station_kind="lighthouse",
            region_or_state="Isle of Man" if country == "IM" else "Scotland",
            country=country,
            lat=lat,
            lon=lon,
            tower_height_m=parse_height_m(kv.get("structure")),
            focal_height_m=parse_height_m(kv.get("elevation")),
            nominal_range_nm=parse_range_nm(kv.get("range")),
            structured=structured,
            narrative_paragraphs=paras,
            narrative_method="narrative_prose",
        )
        stations.append(st_row)
        events.extend(ev_rows)
    return stations, events


def parse_maritime_nz() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse all 23 official Maritime New Zealand lighthouse chronicles."""
    stations, events = [], []
    pages_dir = RAW_DIR / "maritime_nz" / "pages"
    if not pages_dir.exists():
        return stations, events

    for html_path in sorted(pages_dir.glob("*.html")):
        slug = html_path.stem
        meta = _read_meta(html_path)
        raw_html = html_path.read_text(encoding="utf-8", errors="replace")
        raw_sha = meta.get("sha256") or sha256_file(html_path)
        canonical_url = meta.get("canonical_url") or ""
        license_id = meta.get("license") or "Maritime New Zealand Crown copyright"

        lines = html_to_lines(raw_html)
        h1_m = re.search(r"<h1[^>]*>(.*?)</h1>", raw_html, flags=re.S | re.I)
        station_name = html.unescape(re.sub(r"<[^>]+>", " ", h1_m.group(1))).strip() if h1_m else slug.replace("_", " ").title()
        primary_name = station_name.split("/")[0].strip()
        if not primary_name.lower().endswith("lighthouse"):
            primary_name = primary_name + " Lighthouse"

        feat_idx = next((i for i, ln in enumerate(lines) if ln.lower() == "lighthouse feature:"), None)
        kv: dict[str, str] = {}
        mnz_labels = {
            "location:", "elevation:", "construction:", "tower height:", "light configuration:",
            "light flash character:", "power source:", "range:", "date light first lit:",
            "automated:", "demanned:",
        }
        after_kv_idx = feat_idx or 0
        if feat_idx is not None:
            i = feat_idx + 1
            while i < min(len(lines), feat_idx + 40):
                low = lines[i].lower()
                if low in mnz_labels and i + 1 < len(lines):
                    kv[low.rstrip(":")] = lines[i + 1]
                    i += 2
                    after_kv_idx = i
                    continue
                if low == "details":
                    i += 1
                    continue
                if kv:
                    break
                i += 1

        lat, lon = parse_lat_lon_from_text(kv.get("location", ""))
        fl_yr, fl_d, fl_p = parse_first_year(kv.get("date light first lit"), min_yr=1850)
        auto_yr, auto_d, auto_p = parse_first_year(kv.get("automated") or kv.get("demanned"), min_yr=1900)
        lcfg = kv.get("light configuration") or ""

        ov_idx = next((i for i, ln in enumerate(lines) if ln == "Lighthouse overview"), None)
        hist_idx = next((i for i, ln in enumerate(lines) if ln.startswith("History of ")), after_kv_idx)
        paras: list[str] = []
        if ov_idx is not None and feat_idx is not None and ov_idx < feat_idx:
            paras.extend(ln for ln in lines[ov_idx + 1 : feat_idx] if len(ln) >= 25)
        for ln in lines[hist_idx + 1 :]:
            if re.match(r"^(?:Last updated:|Print|Share|Related content|Find .* on the map|Visit )", ln, re.I):
                break
            if len(ln) >= 25:
                paras.append(ln)

        structured = {
            "year_first_lit": fl_yr,
            "raw_first_lit": fl_d,
            "prec_first_lit": fl_p,
            "ev_first_lit": f"Date light first lit: {kv.get('date light first lit')}" if kv.get("date light first lit") else None,
            "year_automated": auto_yr,
            "raw_automated": auto_d,
            "prec_automated": auto_p,
            "ev_automated": f"Automated: {kv.get('automated') or kv.get('demanned')}" if (kv.get("automated") or kv.get("demanned")) else None,
            "fresnel_mentioned_structured": bool(FRESNEL_VOCAB_RE.search(lcfg)),
            "fresnel_order_structured": extract_fresnel_order(lcfg),
            "ev_fresnel_structured": f"Light configuration: {lcfg}" if lcfg else None,
        }

        st_row, ev_rows = synthesize_station_chronology(
            chronicle_id=f"maritime_nz:{slug}",
            source="maritime_nz",
            source_station_id=slug,
            source_url=canonical_url,
            archive_url=None,
            raw_file=str(html_path.relative_to(ROOT)),
            raw_sha256=raw_sha,
            license_id=license_id,
            open_redistribution_ok=False,
            source_attribution="Maritime New Zealand",
            station_name=primary_name,
            station_kind="lighthouse",
            region_or_state="New Zealand",
            country="NZ",
            lat=lat,
            lon=lon,
            tower_height_m=parse_height_m(kv.get("tower height")),
            focal_height_m=parse_height_m(kv.get("elevation")),
            nominal_range_nm=parse_range_nm(kv.get("range")),
            structured=structured,
            narrative_paragraphs=paras,
            narrative_method="narrative_prose",
        )
        stations.append(st_row)
        events.extend(ev_rows)
    return stations, events


def parse_vic_heritage_au() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse Victorian Heritage Database REST JSON records (Victoria, Australia)."""
    stations, events = [], []
    places_dir = RAW_DIR / "vic_heritage_au" / "places"
    if not places_dir.exists():
        return stations, events

    non_station_re = re.compile(
        r"\b(?:quarry|cottage|quarters|road|track|reserve|jetty|tramway|cemetery|shed|store|house|hotel|bridge|school|hall|environs|precinct|ruins\s+of\s+keeper)\b",
        re.I,
    )

    for jpath in sorted(places_dir.glob("place_*.json")):
        if jpath.name.endswith(".meta.json"):
            continue
        meta = _read_meta(jpath)
        d = json.loads(jpath.read_text(encoding="utf-8"))
        pid = d.get("id")
        name = (d.get("name") or "").strip()
        if not pid or not name:
            continue
        if non_station_re.search(name) and not re.search(r"light\s*station$", name, re.I):
            continue
        if name.isupper():
            name = name.title()

        lat = float(d["latitude"]) if d.get("latitude") not in (None, "") else None
        lon = float(d["longitude"]) if d.get("longitude") not in (None, "") else None

        paras: list[str] = []
        for field in ("significance", "historical_notes", "heritage_inventory_description"):
            val = d.get(field)
            if isinstance(val, str) and val.strip():
                paras.extend(ln for ln in html_to_lines(val, drop_nav=False) if len(ln) >= 25)
        for desc in (d.get("descriptions") or []):
            if isinstance(desc, dict) and desc.get("description"):
                paras.extend(ln for ln in html_to_lines(str(desc["description"]), drop_nav=False) if len(ln) >= 25)

        constr_yr = None
        constr = d.get("construction")
        if isinstance(constr, dict) and constr:
            yrs = [parse_first_year(str(v), min_yr=1800)[0] for v in constr.values()]
            yrs = [y for y in yrs if y is not None]
            if yrs:
                constr_yr = min(yrs)

        structured = {
            "year_built_box": constr_yr,
            "ev_built_box": f"VHD construction: {constr}" if constr_yr else None,
        }

        st_row, ev_rows = synthesize_station_chronology(
            chronicle_id=f"vic_heritage_au:{pid}",
            source="vic_heritage_au",
            source_station_id=str(pid),
            source_url=meta.get("canonical_url") or f"https://vhd.heritagecouncil.vic.gov.au/places/{pid}",
            archive_url=None,
            raw_file=str(jpath.relative_to(ROOT)),
            raw_sha256=meta.get("sha256") or sha256_file(jpath),
            license_id=meta.get("license") or "Victorian Heritage Database public API",
            open_redistribution_ok=True,
            source_attribution="Heritage Council of Victoria",
            station_name=name,
            station_kind="lighthouse",
            region_or_state="VIC",
            country="AU",
            lat=lat,
            lon=lon,
            tower_height_m=None,
            focal_height_m=None,
            nominal_range_nm=None,
            structured=structured,
            narrative_paragraphs=paras,
            narrative_method="narrative_prose",
        )
        # Skip empty VHD overlay stubs with zero dated events
        if st_row["n_events"] == 0:
            continue
        stations.append(st_row)
        events.extend(ev_rows)
    return stations, events


def run_extraction() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Run all 8 source extractors and persist raw extracted station & event tables."""
    parsers = [
        parse_uscg_historian_wayback,
        parse_uscg_cg232,
        parse_nps_gov,
        parse_trinity_house,
        parse_irish_lights,
        parse_nlb_wayback,
        parse_maritime_nz,
        parse_vic_heritage_au,
    ]
    all_stations: list[dict[str, Any]] = []
    all_events: list[dict[str, Any]] = []
    for fn in parsers:
        st, ev = fn()
        print(f"[extract] {fn.__name__}: {len(st)} stations, {len(ev)} dated events", flush=True)
        all_stations.extend(st)
        all_events.extend(ev)

    st_df = pd.DataFrame(all_stations)
    ev_df = pd.DataFrame(all_events)

    int_cols = [
        "year_station_established",
        "year_first_lit",
        "year_first_tower_built",
        "year_current_or_last_tower_lit",
        "tower_rebuild_count",
        "year_fresnel_first_installed",
        "year_fresnel_upgrade",
        "year_automated",
        "year_deactivated",
        "n_events",
    ]
    for col in int_cols:
        if col in st_df.columns:
            st_df[col] = pd.array(st_df[col], dtype="Int16")

    if "event_year" in ev_df.columns:
        ev_df["event_year"] = pd.array(ev_df["event_year"], dtype="Int16")

    PROC_DIR.mkdir(parents=True, exist_ok=True)
    st_df.to_parquet(PROC_DIR / "stations_chronicles_raw.parquet", index=False, compression="zstd")
    ev_df.to_parquet(PROC_DIR / "chronicle_events_raw.parquet", index=False, compression="zstd")
    return st_df, ev_df


if __name__ == "__main__":
    run_extraction()
