"""Deterministic, anti-conflation extraction helpers for 19th-century inquiry texts.

Strict rules aligned with ``research/validation/passage_review.md``:
1. Never conflate departure, sighting, anchor, rescue, discovery, refloating,
   report, or inquiry times with the casualty/impact time.
2. Never treat nautical/legal 'clear' ('keep clear', 'drifted clear', 'clear that')
   as meteorological clear weather.
3. Never treat fog-signal equipment ('fog horn', 'fog whistle', 'fog bell') or
   negations ('no fog', 'fog cleared') as fog at the incident.
4. Never infer 'night' or 'day' from bare clock times (e.g., '3 a.m.'); keep
   ``light_regime_explicit`` strictly lexical and store clock buckets separately.
5. Keep all unknown values as ``None`` (never default-fill causes or dates).
"""

from __future__ import annotations

import hashlib
import re
from datetime import date
from typing import Any

MONTHS = {
    "jan": 1, "january": 1, "jany": 1,
    "feb": 2, "february": 2, "feby": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4, "aprl": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8, "augt": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "octr": 10,
    "nov": 11, "november": 11, "novr": 11,
    "dec": 12, "december": 12, "decr": 12,
}
MONTH_PAT = r"(?:Jan(?:uary|\.|y\.)?|Feb(?:ruary|\.|y\.)?|Mar(?:ch|\.)?|Apr(?:il|\.)?|May|June?|July?|Aug(?:ust|\.|t\.)?|Sept(?:ember|\.)?|Sep\.?|Oct(?:ober|\.|r\.)?|Nov(?:ember|\.|r\.)?|Dec(?:ember|\.|r\.)?)"

RE_DATE_DMY = re.compile(
    rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:day\s+of\s+|of\s+)?({MONTH_PAT})[.,]?(?:\s+(\d{{4}}))?\b",
    re.I,
)
RE_DATE_MDY = re.compile(
    rf"\b({MONTH_PAT})[.,]?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:[,\s]+(\d{{4}}))?\b",
    re.I,
)
RE_ORDINAL_DAY_ONLY = re.compile(
    r"\b(?:on|of)\s+the\s+(?:(?:morning|afternoon|evening|night)\s+of\s+the\s+)?(\d{1,2})(?:st|nd|rd|th)\b",
    re.I,
)

# Clock times (explicit AM/PM including OCR 'a.ni.'/'a.rn.'/'p m.', midnight/noon, or unambiguous HH.MM)
RE_CLOCK_AMPM = re.compile(
    r"\b(?:about\s+|at\s+about\s+|at\s+|near\s+|towards\s+|around\s+|shortly\s+(?:after|before)\s+|soon\s+after\s+)?"
    r"(\d{1,2})(?:\s*[.:]\s*(\d{2}))?\s*(?:o['’]clock\s*(?:in\s+the\s+)?)?"
    r"([ap])\s*\.?\s*(?:m|ni|rn)\b\.?",
    re.I,
)
RE_CLOCK_MIDNIGHT_NOON = re.compile(r"\b(midnight|mid-night|noon|midday|mid-day)\b", re.I)
RE_CLOCK_HALF_PAST = re.compile(
    r"\b(half[\s-]+past|a\s+quarter\s+(?:past|to))\s+"
    r"(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\d{1,2})"
    r"(?:\s*o['’]clock)?(?:\s*([ap])\s*\.?\s*m\.?)?\b",
    re.I,
)
RE_CLOCK_OCLOCK = re.compile(
    r"\b(?:about|at|at\s+about)\s+(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\d{1,2})"
    r"\s*o['’]clock\b(?:\s*(?:in\s+the\s+)?(morning|afternoon|evening|night)|(?:\s*([ap])\s*\.?\s*m\.?))?",
    re.I,
)
RE_CLOCK_BARE_HM = re.compile(
    r"\b(?:at\s+about|at)\s+(\d{1,2})\.(\d{2})\b(?!\s*(?:a|p)\s*\.?\s*m|feet|ft|fathom|ton|knot|mile|inch|%|per\s+cent|s\.|d\.)",
    re.I,
)

WORD_TO_HOUR = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
}

# Impact / casualty verbs vs non-incident verbs
RE_IMPACT_STRANDING = re.compile(
    r"\b(?:(?<!sea\s)(?<!wave\s)(?<!lightning\s)struck(?!\s+by\s+a\s+(?:heavy\s+|tremendous\s+|huge\s+)?(?:sea|wave|squall|gale|lightning)|\s+the\s+[A-Z][a-z]+\s+on\s+the\s+(?:port|starboard)\s+bow,\s+giving|\s+(?:three|two|one)\s+blows|\s+a\s+(?:heavy\s+)?sea)(?:\s+(?:heavily|violently|hard|twice|aft|forward|upon|on|the\s+(?:ground|rocks?|reef|shoal|sand|sands|bank|ledge|bar|beach|bottom|pier|breakwater|iceberg|land|shore|coast)))?|"
    r"stranded|grounded|took\s+the\s+(?:ground|beach|rocks?)|touched\s+(?:the\s+)?(?:ground|bottom|on|upon|lightly)|"
    r"went\s+(?:ashore|on\s+shore|on\s+the\s+(?:rocks?|sands?|shoal|beach|reef|bank|bar|land)|aground)|"
    r"ran\s+(?:ashore|on\s+shore|aground|on\s+(?:the\s+)?(?:rocks?|sands?|shoal|beach|reef|bank|bar|a\s+rock|a\s+reef|a\s+shoal|the\s+land)|upon\s+(?:the\s+|a\s+)?(?:rocks?|reef|shoal|sands?|bank))|"
    r"drove\s+(?:ashore|on\s+shore|on\s+the\s+rocks?)|was\s+driven\s+(?:ashore|on\s+shore|on)|"
    r"came\s+(?:ashore|on\s+shore|aground)|bumped|got\s+aground|got\s+(?:ashore|on\s+shore)|was\s+beached|beached\s+her|"
    r"became\s+fixed|went\s+to\s+pieces\s+on|lost\s+(?:on|near|off)|wrecked\s+(?:on|near|off))\b",
    re.I,
)
RE_IMPACT_SEA_GUARD = re.compile(
    r"\b(?:(?:heavy|tremendous|great|huge|green)?\s*(?:sea|wave)\s+struck|"
    r"struck\s+by\s+(?:a\s+)?(?:heavy|tremendous|great|huge)?\s*(?:sea|wave|squall|lightning)|"
    r"struck\s+(?:three|two|one)\s+blows|"
    r"(?:life[\s-]?boat|port\s+boat|starboard\s+boat|boat|gig|dinghy|jolly[\s-]?boat)\s+(?:was|waa|were)?\s*capsized)\b",
    re.I,
)
RE_IMPACT_COLLISION = re.compile(
    r"\b(?:collided|came\s+into\s+collision|collision\s+(?:occurred|took\s+place|ensued|happened)|"
    r"ran\s+into\s+(?:her|the\s+(?:barque|brig|schooner|steamer|ship|vessel|ketch|smack|cutter|s\.s\.))|"
    r"ran\s+down|struck\s+(?:her|the\s+(?:port|starboard)\s+(?:bow|side|quarter|amidships)|by\s+the))\b",
    re.I,
)
RE_IMPACT_LOSS = re.compile(
    r"\b(?:foundered|went\s+down|sank|capsized|upset|turned\s+(?:over|bottom\s+up)|"
    r"blew\s+up|exploded|explosion\s+(?:occurred|took\s+place)|"
    r"fire\s+broke\s+out|took\s+fire|caught\s+fire|was\s+burnt|dismasted|"
    r"lost\s+her\s+(?:rudder|propeller|masts?)|shaft\s+broke|parted\s+her\s+(?:cables?|chains?|moorings?))\b",
    re.I,
)
RE_ABANDON = re.compile(
    r"\b(?:abandoned|abandoned\s+her|left\s+the\s+(?:ship|vessel)|abandonment)\b", re.I
)
RE_NON_INCIDENT_TIME = re.compile(
    r"\b(?:sailed|left\s+(?:the\s+port|the\s+harbour|the\s+docks?|[A-Z])|got\s+under\s+way|"
    r"weighed\s+anchor|anchored|came\s+to\s+anchor|let\s+go\s+(?:the\s+|her\s+)?anchor|"
    r"sighted|passed|abreast|abeam|bore|bearing|altered\s+(?:the\s+)?course|set\s+(?:a\s+|the\s+)?course|"
    r"changed\s+(?:the\s+)?course|steered|proceeded|started|boarded|pilot\s+(?:left|came|boarded|was\s+discharged)|"
    r"went\s+below|turned\s+in|relieved|watch\s+(?:was\s+changed|came\s+on)|came\s+on\s+deck|called\s+the\s+master|"
    r"cast\s+of\s+the\s+lead|sounded|soundings?|reduced\s+(?:speed|to)|eased|slowed|half\s+speed|full\s+speed|"
    r"stopped\s+(?:the\s+)?engines?|ordered\s+stand[\s-]?by|all\s+hands\s+came|"
    r"rescued|picked\s+up|saved|taken\s+off|lifeboat|life-boat|boats?\s+(?:arrived|reached|left|put\s+off|landed)|"
    r"reached\s+(?:the\s+)?shore|landed|tug\s+(?:arrived|came|took)|assistance\s+arrived|"
    r"got\s+off|floated|refloated|broke\s+up|towed\s+into|arrived\s+at|high\s+water|low\s+water|"
    r"discovered|observed\s+by|reported\s+at|telegram|inquiry\s+(?:held|opened|sat|adjourned)|"
    r"court\s+(?:sat|met|adjourned)|signalled|rockets?\s+(?:were\s+)?fired|pumps?\s+were|"
    r"water\s+was\s+found|commenced\s+to\s+leak|furl|reefed|shortened\s+sail|wore\s+ship|tacked|hove\s+to|"
    r"kept\s+on|continued\s+on|continued\s+till|continued\s+until|put\s+her\s+on\s+a\s+[NSEW]|made\s+fast|dropped\s+anchor|shifted|coarse|visible\s+till)\b",
    re.I,
)

# Fog equipment mask (NOT meteorological fog)
RE_FOG_EQUIP = re.compile(
    r"\bfog[\s-]*(?:signals?|horns?|whistles?|bells?|guns?|alarms?|sirens?|trumpets?|stations?|apparatus)\b",
    re.I,
)
RE_FOG_NEGATION = re.compile(
    r"\b(?:no\s+fog|not\s+(?:a\s+)?fog(?:gy)?|without\s+fog|free\s+from\s+fog|"
    r"fog\s+(?:had\s+)?(?:cleared(?:\s+off|\s+away|\s+up)?|lifted|dispersed|passed\s+away|disappeared)|"
    r"clear\s+of\s+(?:the\s+)?fog|out\s+of\s+(?:the\s+)?fog)\b",
    re.I,
)
RE_VIS_FOG_DENSE = re.compile(
    r"\b(?:dense|thick|heavy|impenetrable|very\s+thick|very\s+dense|intense|complete)\s+(?:and\s+dark\s+)?fog\b",
    re.I,
)
RE_VIS_FOG = re.compile(r"\b(?:fog[\s-]?banks?|foggy|fog)\b", re.I)
RE_VIS_THICK_WEATHER = re.compile(
    r"\b(?:very\s+thick\s+weather|thick\s+weather|"
    r"thick\s+and\s+(?:hazy|misty|rainy|dirty|dark|squally|foggy|gloomy|drizzly)|"
    r"weather\s+(?:was|being|became|grew|turned|came\s+on|set\s+in|continued|remained)\s+(?:very\s+|exceedingly\s+|extremely\s+|dark\s+and\s+)?thick|"
    r"thick\s+with\s+(?:rain|snow|mist|haze|drizzle|sleet|fog)|"
    r"(?:dark|dirty|rainy|hazy)\s+and\s+thick|came\s+on\s+(?:very\s+)?thick)\b",
    re.I,
)
RE_VIS_MIST_HAZE = re.compile(
    r"\b(?:(?:thick|dense|heavy|slight|some|dark)\s+(?:haze|mist)|"
    r"(?:hazy|misty)\s+(?:weather|atmosphere|night|morning|evening|horizon|and\s+(?:dark|rainy|thick|calm|fine))|"
    r"weather\s+(?:was|being|became|continued|remained)\s+(?:very\s+|somewhat\s+|rather\s+|slightly\s+|dark\s+and\s+|fine\s+and\s+)?(?:hazy|misty)|"
    r"haze\s+(?:over|on|hanging|about)|(?:mist|haze)\s+(?:prevailed|came\s+on|set\s+in|hung|was\s+hanging)|"
    r"scotch\s+mist|very\s+(?:hazy|misty)|somewhat\s+(?:hazy|hazj|misty)|thick\s+drizzling\s+rain|drizzling\s+rain)\b",
    re.I,
)
RE_VIS_RAIN_SNOW = re.compile(
    r"\b(?:blinding\s+(?:snow|rain)|heavy\s+snow(?:storm|squall)?|thick\s+snow|driving\s+snow|"
    r"snow[\s-]*(?:storm|squalls?|showers?)|sleet\s+and\s+snow|snow\s+and\s+sleet|"
    r"heavy\s+(?:rain\s+squalls?|squalls?\s+of\s+(?:rain|snow|sleet)))\b",
    re.I,
)
# Strictly meteorological 'clear' (excludes nautical 'keep clear', 'clear of', legal 'clear that')
RE_VIS_CLEAR = re.compile(
    r"\b(?:"
    r"fine\s+and\s+clear|clear\s+and\s+fine|"
    r"clear\s+(?:weather|sky|atmosphere|horizon|night|morning|evening|afternoon|daylight|day|starlight|moonlight|moonlit|overhead)|"
    r"(?:weather|atmosphere|night|sky|morning|evening)\s+(?:was|being|continued|became|remained|then|appeared)\s+"
    r"(?:very\s+|quite\s+|perfectly\s+|remarkably\s+|exceedingly\s+|tolerably\s+|fairly\s+|"
    r"fine\s+and\s+|dark\s+and\s+|dark\s+but\s+|bright\s+and\s+|calm\s+and\s+|cold\s+and\s+|"
    r"fine,?\s+calm,?\s+and\s+)?clear\b|"
    r"dark\s+(?:and|but)\s+clear|clear\s+and\s+(?:dark|bright|calm|starlight|moonlight|cold|frosty)|"
    r"(?:clear|bright)\s+starlight|(?:clear|bright)\s+moonlight|"
    r"perfectly\s+clear\s+(?:weather|night|sky|atmosphere|day)|"
    r"clear,?\s+fine\s+weather|clear,?\s+calm|calm,?\s+clear|calm\s+and\s+clear|"
    r"starlight\s+night|moonlight\s+night|moonlit\s+night|clear\s+and\s+unclouded|sky\s+was\s+clear"
    r")\b",
    re.I,
)
RE_CLEAR_NAUTICAL_GUARD = re.compile(
    r"\b(?:clear\s+(?:of|the|her|that|it|from|water|berth|way|out|away|up|evidence|to|whether)|"
    r"(?:keep|kept|got|get|go|went|steered?|stand|stood|drift(?:ed)?|work(?:ed)?|pilot(?:ed)?|swing|swung|all|pass(?:ed)?|run|ran|hauled?|foul\s+or|made|make)\s+clear)\b",
    re.I,
)

# Explicit lexical light regime (never from bare clock times)
RE_LIGHT_NIGHT = re.compile(
    r"\b(?:at\s+night|in\s+the\s+night|during\s+the\s+night|that\s+night|on\s+the\s+night\s+of|"
    r"dark\s+(?:and|but|night|weather|morning|evening)|pitch\s+dark|very\s+dark|quite\s+dark|"
    r"darkness|after\s+dark|before\s+daylight|before\s+daybreak|midnight|mid-night|"
    r"starlight|moonlight|moonlit|clear\s+night|thick\s+night|foggy\s+night|hazy\s+night|night[\s-]?time)\b",
    re.I,
)
RE_LIGHT_NIGHT_EXCLUDE = re.compile(
    r"\b(?:previous\s+night|next\s+night|following\s+night|last\s+night|all\s+night|"
    r"throughout\s+the\s+night|every\s+night|lights?\s+at\s+night|at\s+night\s+time\s+when\s+approaching|"
    r"by\s+night\s+as\s+well\s+as|of\s+the\s+previous\s+night)\b",
    re.I,
)
RE_LIGHT_DAY = re.compile(
    r"\b(?:broad\s+daylight|in\s+daylight|during\s+daylight|in\s+the\s+daytime|daytime|"
    r"in\s+the\s+day[\s-]?time|clear\s+daylight|clear\s+day|bright\s+day|midday|mid-day|at\s+noon|"
    r"about\s+noon|in\s+broad\s+day|open\s+daylight)\b",
    re.I,
)
RE_LIGHT_DAY_EXCLUDE = re.compile(
    r"\b(?:wait(?:ed|ing)?\s+for\s+daylight|until\s+daylight|till\s+daylight|before\s+daylight|"
    r"at\s+daylight\s+(?:next|the\s+next|the\s+following)|next\s+day|following\s+day|daylight\s+came|"
    r"(?:at|about|till|until|by|before|after)\s+noon\s+(?:of|on|the\s+vessel|the\s+ship|she\s+was|an\s+observation|they))\b",
    re.I,
)
RE_LIGHT_TWILIGHT = re.compile(
    r"\b(?:twilight|at\s+dusk|about\s+dusk|in\s+the\s+dusk|at\s+dawn|about\s+dawn|"
    r"at\s+daybreak|about\s+daybreak|just\s+after\s+daybreak|getting\s+dusk|growing\s+dusk)\b",
    re.I,
)
RE_TOD_PHRASE = re.compile(
    r"\b(early\s+in\s+the\s+morning|early\s+morning|in\s+the\s+morning|in\s+the\s+forenoon|"
    r"in\s+the\s+afternoon|in\s+the\s+evening|late\s+in\s+the\s+evening)\b",
    re.I,
)

# Printed DMS coordinates (allow ', long.' / OCR degree variants)
RE_DMS_PAIR = re.compile(
    r"(?:lat(?:itude)?\.?\s*)(\d{1,2})\s*[°ºo]\s*(\d{1,2})?\s*['’]?\s*(?:(\d{1,2})\s*[\"”])?\s*([NS])\.?"
    r"[\s,;]{1,12}"
    r"(?:lon(?:g(?:itude)?)?\.?\s*)(\d{1,3})\s*[°ºo]\s*(\d{1,2})?\s*['’]?\s*(?:(\d{1,2})\s*[\"”])?\s*([EW])\.?",
    re.I,
)

# Lighthouses / beacons / lightships mentioned
RE_LIGHTHOUSE = re.compile(
    r"\b([A-Z][A-Za-z'\-]+(?:\s+[A-Z][A-Za-z'\-]+){0,2}\s+"
    r"(?:Light[\s-]?house|Light[\s-]?ship|Light[\s-]?vessel|Light|Beacon))\b"
)
LIGHT_STOP = {
    "Green Light", "Red Light", "White Light", "Masthead Light", "Side Light",
    "Stern Light", "Anchor Light", "Bow Light", "Bright Light", "Port Light",
    "Starboard Light", "Fixed Light", "Revolving Light", "Flashing Light",
    "Leading Light", "Mast Light", "Signal Light", "Flare Light", "Blue Light",
    "The Light", "A Light", "Her Light", "This Light", "That Light", "Same Light",
    "First Light", "Second Light", "Upper Light", "Lower Light", "High Light",
    "Low Light", "Red Side Light", "Green Side Light", "White Bright Light",
    "Coloured Light", "Flash Light", "Riding Light", "Electric Light",
}


def clean_text(text: str) -> str:
    """De-hyphenate line breaks and collapse whitespace without altering numbers/words."""
    t = text.replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"-\s*\n\s*([a-z])", r"\1", t)
    t = re.sub(r"[ \t\f\v]+", " ", t)
    t = re.sub(r"\n+", " ", t)
    return t.strip()


def split_sentences(text: str) -> list[str]:
    """Split English maritime inquiry narrative into sentences, protecting abbreviations."""
    if not text:
        return []
    # Protect common abbreviations
    protected = text
    abbrs = [
        r"\bs\.\s*s\.", r"\bS\.\s*S\.", r"\ba\.\s*m\.", r"\bp\.\s*m\.",
        r"\bA\.\s*M\.", r"\bP\.\s*M\.", r"\bR\.\s*N\.", r"\bN\.\s*A\.",
        r"\bR\.\s*N\.\s*R\.", r"\bR\.\s*D\.", r"\bEsq\.", r"\bCapt\.",
        r"\bMr\.", r"\bMrs\.", r"\bMessrs\.", r"\bDr\.", r"\bSt\.",
        r"\bNo\.", r"\bNos\.", r"\bLtd\.", r"\bCo\.", r"\bJan\.", r"\bFeb\.",
        r"\bMar\.", r"\bApr\.", r"\bAug\.", r"\bSept\.", r"\bSep\.",
        r"\bOct\.", r"\bNov\.", r"\bDec\.", r"\bLat\.", r"\bLong\.",
        r"\blat\.", r"\blong\.", r"\bN\.E\.", r"\bN\.W\.", r"\bS\.E\.",
        r"\bS\.W\.", r"\bN\.N\.E\.", r"\bN\.N\.W\.", r"\bS\.S\.E\.",
        r"\bS\.S\.W\.", r"\bE\.N\.E\.", r"\bE\.S\.E\.", r"\bW\.N\.W\.",
        r"\bW\.S\.W\.", r"\bN\.B\.", r"\bN\.S\.", r"\bB\.C\.", r"\bC\.B\.",
        r"\bN\.S\.W\.", r"\bN\.Z\.", r"\bU\.S\.", r"\bH\.M\.S\.",
        r"\bsec\.", r"\bp\.", r"\bpp\.", r"\bviz\.", r"\betc\.", r"\b&c\.",
    ]
    token = "\u2060"
    for pat in abbrs:
        protected = re.sub(pat, lambda m: m.group(0).replace(".", token), protected)
    # Restore sentence-ending period on compass points and a.m./p.m. when followed by a sentence starter
    protected = re.sub(
        rf"((?:[ap]{token}m|[NSEW]{token}[NSEW](?:{token}[NSEW])?|s{token}s|S{token}S)){token}(?=\s+(?:The|She|At|On|In|About|Shortly|Soon|About|A|It|He|They|After|Before|During|When|Whilst|While|Meanwhile|However|Ultimately|Just|This|That|No|All|From)\b)",
        r"\1.",
        protected,
    )
    # Protect single-letter initials followed by space + capital letter (e.g. "H. Harris")
    protected = re.sub(r"\b([A-Z])\.(?=\s+[A-Z])", rf"\1{token}", protected)
    # Protect decimal/time dots
    protected = re.sub(r"(\d)\.(\d)", rf"\1{token}\2", protected)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z\"'‘“(\d])", protected)
    return [p.replace(token, ".").strip() for p in parts if p.strip()]


def norm_month(raw: str) -> int | None:
    key = re.sub(r"[^a-z]", "", raw.lower())
    return MONTHS.get(key)


def parse_single_date(text: str, default_year: int | None = None) -> tuple[str | None, str | None, int | None, int | None, int | None]:
    """Return (iso_or_none, raw_match, year, month, day) for the first valid date."""
    candidates: list[tuple[int, str, int | None, int, int]] = []
    for m in RE_DATE_DMY.finditer(text):
        d = int(m.group(1))
        mo = norm_month(m.group(2))
        yr = int(m.group(3)) if m.group(3) else None
        if mo and 1 <= d <= 31 and (yr is None or 1750 <= yr <= 1925):
            candidates.append((m.start(), m.group(0), yr, mo, d))
    for m in RE_DATE_MDY.finditer(text):
        mo = norm_month(m.group(1))
        d = int(m.group(2))
        yr = int(m.group(3)) if m.group(3) else None
        if mo and 1 <= d <= 31 and (yr is None or 1750 <= yr <= 1925):
            candidates.append((m.start(), m.group(0), yr, mo, d))
    if not candidates:
        return None, None, None, None, None
    candidates.sort(key=lambda x: x[0])
    _, raw, yr, mo, d = candidates[0]
    y_use = yr if yr is not None else default_year
    if y_use is not None:
        try:
            iso = date(y_use, mo, d).isoformat()
        except ValueError:
            iso = None
    else:
        iso = None
    return iso, raw, y_use, mo, d


def parse_all_dates(text: str) -> list[dict[str, Any]]:
    """Return all valid date mentions in ``text`` ordered by position."""
    out: list[dict[str, Any]] = []
    seen_spans: set[tuple[int, int]] = set()
    for kind, pat in (("dmy", RE_DATE_DMY), ("mdy", RE_DATE_MDY)):
        for m in pat.finditer(text):
            if kind == "dmy":
                d, mo_s, yr_s = int(m.group(1)), m.group(2), m.group(3)
            else:
                mo_s, d, yr_s = m.group(1), int(m.group(2)), m.group(3)
            mo = norm_month(mo_s)
            yr = int(yr_s) if yr_s else None
            if not mo or not (1 <= d <= 31):
                continue
            if yr is not None and not (1750 <= yr <= 1925):
                continue
            span = (m.start(), m.end())
            if any(not (span[1] <= s[0] or span[0] >= s[1]) for s in seen_spans):
                continue
            seen_spans.add(span)
            out.append({"start": m.start(), "end": m.end(), "raw": m.group(0), "year": yr, "month": mo, "day": d})
    out.sort(key=lambda x: x["start"])
    return out


def _to_24h(hour: int, minute: int, meridiem: str | None) -> str | None:
    if not (0 <= minute <= 59):
        return None
    if meridiem is None:
        return None
    mer = meridiem.lower()
    if not (1 <= hour <= 12):
        return None
    if mer == "a":
        h24 = 0 if hour == 12 else hour
    elif mer == "p":
        h24 = 12 if hour == 12 else hour + 12
    else:
        return None
    return f"{h24:02d}:{minute:02d}"


def extract_clock_mentions(sentence: str) -> list[dict[str, Any]]:
    """Extract all valid clock-time mentions inside a single sentence."""
    mentions: list[dict[str, Any]] = []
    used: list[tuple[int, int]] = []

    def overlaps(a: int, b: int) -> bool:
        return any(not (b <= s or a >= e) for s, e in used)

    # 1. Explicit AM/PM
    for m in RE_CLOCK_AMPM.finditer(sentence):
        h = int(m.group(1))
        mi = int(m.group(2)) if m.group(2) else 0
        mer = m.group(3).lower()
        t24 = _to_24h(h, mi, mer)
        if t24 and not overlaps(m.start(), m.end()):
            used.append((m.start(), m.end()))
            mentions.append({
                "raw": m.group(0).strip(),
                "time_24h": t24,
                "meridiem_known": True,
                "start": m.start(),
                "end": m.end(),
                "bucket": "morning_00_11" if mer == "a" else "afternoon_evening_12_23",
            })

    # 2. Half past / quarter past / quarter to
    for m in RE_CLOCK_HALF_PAST.finditer(sentence):
        if overlaps(m.start(), m.end()):
            continue
        qual = m.group(1).lower()
        hw = m.group(2).lower()
        h = WORD_TO_HOUR.get(hw) or (int(hw) if hw.isdigit() else None)
        if not h or not (1 <= h <= 12):
            continue
        if "half" in qual:
            mi = 30
        elif "past" in qual:
            mi = 15
        else:
            mi = 45
            h = 12 if h == 1 else h - 1
        mer = m.group(3).lower() if m.group(3) else None
        t24 = _to_24h(h, mi, mer)
        used.append((m.start(), m.end()))
        mentions.append({
            "raw": m.group(0).strip(),
            "time_24h": t24,
            "meridiem_known": mer is not None,
            "start": m.start(),
            "end": m.end(),
            "bucket": ("morning_00_11" if mer == "a" else "afternoon_evening_12_23") if mer else "meridiem_unknown",
        })

    # 3. o'clock (without already-matched a.m./p.m.)
    for m in RE_CLOCK_OCLOCK.finditer(sentence):
        if overlaps(m.start(), m.end()):
            continue
        hw = m.group(1).lower()
        h = WORD_TO_HOUR.get(hw) or (int(hw) if hw.isdigit() else None)
        if not h or not (1 <= h <= 12):
            continue
        word_tod = (m.group(2) or "").lower()
        mer = (m.group(3) or "").lower() or None
        if not mer:
            if word_tod == "morning":
                mer = "a"
            elif word_tod in ("afternoon", "evening"):
                mer = "p"
            elif word_tod == "night":
                mer = "p" if h >= 6 else "a"
        t24 = _to_24h(h, 0, mer)
        used.append((m.start(), m.end()))
        mentions.append({
            "raw": m.group(0).strip(),
            "time_24h": t24,
            "meridiem_known": mer is not None,
            "start": m.start(),
            "end": m.end(),
            "bucket": ("morning_00_11" if mer == "a" else "afternoon_evening_12_23") if mer else "meridiem_unknown",
        })

    # 4. Midnight / noon
    for m in RE_CLOCK_MIDNIGHT_NOON.finditer(sentence):
        if overlaps(m.start(), m.end()):
            continue
        w = m.group(1).lower()
        is_mid = "night" in w
        used.append((m.start(), m.end()))
        mentions.append({
            "raw": m.group(0).strip(),
            "time_24h": "00:00" if is_mid else "12:00",
            "meridiem_known": True,
            "start": m.start(),
            "end": m.end(),
            "bucket": "midnight_00" if is_mid else "noon_12",
        })

    # 5. Bare "at 4.15" (meridiem unknown — never guess AM/PM!)
    for m in RE_CLOCK_BARE_HM.finditer(sentence):
        if overlaps(m.start(), m.end()):
            continue
        h, mi = int(m.group(1)), int(m.group(2))
        if 1 <= h <= 12 and 0 <= mi <= 59:
            used.append((m.start(), m.end()))
            mentions.append({
                "raw": m.group(0).strip(),
                "time_24h": None,
                "meridiem_known": False,
                "start": m.start(),
                "end": m.end(),
                "bucket": "meridiem_unknown",
            })

    mentions.sort(key=lambda x: x["start"])
    return mentions


def classify_clock_role(sentence: str, mention: dict[str, Any], allow_abandon_as_primary: bool = False) -> str:
    """Classify whether a clock mention anchors the casualty impact or a non-incident action."""
    s_idx = mention["start"]
    e_idx = mention["end"]
    left_full = sentence[max(0, s_idx - 160):s_idx]
    # Reject ranges ending at timestamp ("till 8 p.m.") UNLESS immediately followed by ", when" + impact
    right_peek = sentence[e_idx:min(len(sentence), e_idx + 100)]
    if re.search(r"\b(?:till|until|to)\s+$", left_full, re.I):
        if not re.match(r"^\s*,?\s*when\s+.{0,60}\b(?:struck|stranded|grounded|ran\s+ashore|went\s+ashore|ran\s+on|went\s+on|took\s+the\s+ground|touched|collided|came\s+into\s+collision|sank|foundered|capsized)\b", right_peek, re.I):
            return "non_incident_interval_end"

    left = left_full
    right = sentence[e_idx:min(len(sentence), e_idx + 200)]
    # Stop at strong clause boundaries
    for sep in (";", ", but ", "—"):
        if sep in left:
            left = left.rsplit(sep, 1)[1]
        if sep in right:
            right = right.split(sep, 1)[0]
    clause = f"{left}{mention['raw']}{right}"
    clause_guarded = RE_IMPACT_SEA_GUARD.sub(" [NON_STRAND_GUARD] ", clause)

    # Position of mention inside clause_guarded (approximate via mention raw)
    m_pos = clause_guarded.find(mention["raw"])
    if m_pos < 0:
        m_pos = len(left)
    m_end = m_pos + len(mention["raw"])

    imp_matches: list[tuple[str, re.Match[str]]] = []
    for kind, pat in (
        ("incident_stranding", RE_IMPACT_STRANDING),
        ("incident_collision", RE_IMPACT_COLLISION),
        ("incident_loss", RE_IMPACT_LOSS),
    ):
        for mm in pat.finditer(clause_guarded):
            imp_matches.append((kind, mm))

    non_matches = list(RE_NON_INCIDENT_TIME.finditer(clause_guarded))
    aband_matches = list(RE_ABANDON.finditer(clause_guarded))

    if imp_matches:
        def dist(mm: re.Match[str]) -> int:
            if mm.end() <= m_pos:
                return m_pos - mm.end()
            if mm.start() >= m_end:
                return mm.start() - m_end
            return 0

        best_kind, best_imp = min(imp_matches, key=lambda kv: dist(kv[1]))
        min_imp = dist(best_imp)
        min_non = min((dist(nm) for nm in non_matches), default=9999)

        # Text strictly between the timestamp and the impact verb
        b0 = min(m_end, best_imp.end()) if best_imp.start() < m_pos else m_end
        b1 = m_pos if best_imp.start() < m_pos else best_imp.start()
        between = clause_guarded[b0:b1] if b0 < b1 else ""

        # Reject "At 6 a.m. ... till/until she struck" (forward anticipation, not impact time)
        if best_imp.start() >= m_end and re.search(r"\b(?:till|until|before\s+she|and\s+subsequently|next\s+day|following\s+day|hours?\s+later|hours?\s+after)\b", between, re.I):
            return "non_incident_earlier_step"
        # Reject if a rescue/nav verb is explicitly closer than the impact verb
        # Exception: 'till <time>, when she struck' directly anchors the end of the run to impact
        is_till_when = bool(re.search(r"\b(?:till|until)\s+$", left_full, re.I) and re.match(r"^\s*,?\s*when\b", right_peek, re.I))
        if not is_till_when and non_matches and min_non + 5 < min_imp:
            return "non_incident_closer_verb"
        # Reject immediate high-water/floated/rescued/departure attachment
        near = clause_guarded[max(0, m_pos - 35):m_end + 50]
        if re.search(r"\b(?:floated|refloated|got\s+off|high\s+water|low\s+water|rescued|picked\s+up|lifeboat|inquiry|sailed|left\s+[A-Z]|departed|anchored|sighted|passed|abeam|abreast|broke\s+up|discovered|reported|visible\s+till|last\s+seen)\b", near, re.I) and min_non <= min_imp:
            return "non_incident_rescue_or_nav"
        # Reject if too far apart without being the subject of the clause
        if min_imp > 150:
            return "unanchored_clock"
        return best_kind

    if aband_matches:
        return "incident_abandonment" if allow_abandon_as_primary else "abandonment_secondary"
    if non_matches:
        return "non_incident_nav_or_rescue"
    return "unanchored_clock"


def extract_visibility(text: str) -> dict[str, Any]:
    """Extract explicit meteorological visibility/fog from text, guarding equipment & nautical 'clear'."""
    if not text:
        return {"visibility_explicit": None, "fog_explicit_flag": None, "quote": None, "fog_equipment_only": False}

    had_equip = bool(RE_FOG_EQUIP.search(text))
    masked = RE_FOG_EQUIP.sub(" [FOG_DEVICE] ", text)
    # Remove negations of fog before checking fog patterns
    neg_matches = list(RE_FOG_NEGATION.finditer(masked))
    masked_no_neg = RE_FOG_NEGATION.sub(" [NO_FOG] ", masked)

    reduced_kind: str | None = None
    reduced_quote: str | None = None
    for kind, pat in (
        ("fog_dense", RE_VIS_FOG_DENSE),
        ("fog", RE_VIS_FOG),
        ("thick_weather", RE_VIS_THICK_WEATHER),
        ("mist_or_haze", RE_VIS_MIST_HAZE),
        ("rain_or_snow_obscured", RE_VIS_RAIN_SNOW),
    ):
        m = pat.search(masked_no_neg)
        if m:
            reduced_kind = kind
            s = max(0, m.start() - 50)
            e = min(len(masked_no_neg), m.end() + 70)
            reduced_quote = masked_no_neg[s:e].strip()
            break

    clear_quote: str | None = None
    for m in RE_VIS_CLEAR.finditer(masked):
        # Double-check local window isn't nautical/legal 'clear'
        s0 = max(0, m.start() - 25)
        e0 = min(len(masked), m.end() + 25)
        if RE_CLEAR_NAUTICAL_GUARD.search(masked[s0:e0]):
            continue
        s = max(0, m.start() - 50)
        e = min(len(masked), m.end() + 70)
        clear_quote = masked[s:e].strip()
        break

    if reduced_kind and clear_quote:
        return {
            "visibility_explicit": "mixed_or_changing",
            "fog_explicit_flag": None,
            "quote": f"{reduced_quote} || {clear_quote}",
            "fog_equipment_only": False,
        }
    if reduced_kind:
        is_fog_like = reduced_kind in ("fog_dense", "fog", "thick_weather", "mist_or_haze")
        return {
            "visibility_explicit": reduced_kind,
            "fog_explicit_flag": True if is_fog_like else False,
            "quote": reduced_quote,
            "fog_equipment_only": False,
        }
    if clear_quote:
        return {
            "visibility_explicit": "clear",
            "fog_explicit_flag": False,
            "quote": clear_quote,
            "fog_equipment_only": False,
        }
    if neg_matches:
        m = neg_matches[0]
        return {
            "visibility_explicit": "no_fog_stated",
            "fog_explicit_flag": False,
            "quote": masked[max(0, m.start() - 40):min(len(masked), m.end() + 60)].strip(),
            "fog_equipment_only": False,
        }
    return {
        "visibility_explicit": None,
        "fog_explicit_flag": None,
        "quote": None,
        "fog_equipment_only": had_equip,
    }


def extract_light_regime(text: str) -> dict[str, Any]:
    """Extract strictly lexical day/night/twilight cues (never from bare clock times)."""
    if not text:
        return {"light_regime_explicit": None, "quote": None, "tod_phrase": None}
    masked_n = RE_LIGHT_NIGHT_EXCLUDE.sub(" ", text)
    masked_d = RE_LIGHT_DAY_EXCLUDE.sub(" ", text)
    mn = RE_LIGHT_NIGHT.search(masked_n)
    md = RE_LIGHT_DAY.search(masked_d)
    mt = RE_LIGHT_TWILIGHT.search(text)
    mtod = RE_TOD_PHRASE.search(text)

    hits: list[tuple[str, re.Match[str], str]] = []
    if mn:
        hits.append(("night", mn, masked_n))
    if md:
        hits.append(("day", md, masked_d))
    if mt:
        hits.append(("twilight", mt, text))

    tod = mtod.group(1) if mtod else None
    if len(hits) == 0:
        return {"light_regime_explicit": None, "quote": None, "tod_phrase": tod}
    labels = {h[0] for h in hits}
    if len(labels) > 1:
        quotes = [h[2][max(0, h[1].start() - 35):min(len(h[2]), h[1].end() + 45)].strip() for h in hits]
        return {"light_regime_explicit": "mixed_or_changing", "quote": " || ".join(quotes), "tod_phrase": tod}
    lbl, m, src = hits[0]
    q = src[max(0, m.start() - 45):min(len(src), m.end() + 65)].strip()
    return {"light_regime_explicit": lbl, "quote": q, "tod_phrase": tod}


def extract_printed_coords(text: str) -> tuple[float | None, float | None, str | None]:
    """Extract explicitly printed DMS lat/lon pair (WGS84 approximation from Greenwich)."""
    m = RE_DMS_PAIR.search(text)
    if not m:
        return None, None, None
    ld, lm, ls, lh = int(m.group(1)), int(m.group(2) or 0), int(m.group(3) or 0), m.group(4).upper()
    od, om, os_, oh = int(m.group(5)), int(m.group(6) or 0), int(m.group(7) or 0), m.group(8).upper()
    if ld > 90 or od > 180 or lm >= 60 or om >= 60 or ls >= 60 or os_ >= 60:
        return None, None, None
    lat = round((ld + lm / 60.0 + ls / 3600.0) * (1 if lh == "N" else -1), 5)
    lon = round((od + om / 60.0 + os_ / 3600.0) * (1 if oh == "E" else -1), 5)
    return lat, lon, m.group(0).strip()


def extract_lighthouses(text: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for m in RE_LIGHTHOUSE.finditer(text):
        cand = re.sub(r"\s+", " ", m.group(1)).strip()
        if cand in LIGHT_STOP or any(cand.endswith(" " + s) for s in LIGHT_STOP):
            continue
        low = cand.lower()
        if low.startswith(("the ", "a ", "an ", "her ", "his ", "its ", "their ", "our ", "that ", "this ")):
            cand = cand.split(" ", 1)[1]
            low = cand.lower()
        if cand in LIGHT_STOP or len(cand) < 8:
            continue
        if low not in seen:
            seen.add(low)
            found.append(cand)
    return found[:8]


def harmonize_cause(raw: str | None) -> str | None:
    """Map explicit cause label to controlled vocabulary; return None when unstated."""
    if not raw:
        return None
    s = raw.lower()
    if any(k in s for k in ("collision", "collid", "run down", "ran down", "ran into")):
        return "collision"
    if any(k in s for k in ("strand", "ground", "ashore", "on shore", "beach", "rocks", "reef", "shoal", "sand", "took the ground", "touched the ground", "aground")):
        return "stranding_or_grounding"
    if any(k in s for k in ("founder", "sank", "went down")):
        return "foundered_or_sank"
    if "capsize" in s or "upset" in s or "overturn" in s:
        return "capsized"
    if any(k in s for k in ("abandon", "waterlogged", "water-logged", "derelict")):
        return "abandoned"
    if any(k in s for k in ("fire", "burnt", "burned", "explo", "spontaneous combustion")):
        return "fire_or_explosion"
    if "missing" in s or "not heard of" in s or "never heard of" in s:
        return "missing"
    if "iceberg" in s or "struck ice" in s or "ice" in s.split():
        return "ice"
    if any(k in s for k in ("dismast", "boiler", "shaft", "machinery", "steering", "loss of life", "washed overboard", "man overboard", "damage", "leaky", "leak", "heavy weather", "gale")):
        return "damage_or_other_casualty"
    if "wreck" in s or "lost" in s or "loss" in s:
        return "loss_or_wreck_unspecified"
    return None


def norm_vessel_name(name: str | None) -> str | None:
    if not name:
        return None
    s = name.lower()
    # Strip vessel prefix/suffix like s.s., h.m.s., r.m.s.
    s = re.sub(r"\b(?:s\.?\s*s\.?|r\.?\s*m\.?\s*s\.?|h\.?\s*m\.?\s*s\.?|8\.8\.|b\.8\.|steamship|steamer|barque|brig|schooner|ship|ketch|smack|cutter|tug|yacht|brigantine|barquentine|sloop)\b", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    return s or None


def stable_hash(*parts: Any) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(str(p or "").encode("utf-8"))
        h.update(b"\x1f")
    return h.hexdigest()
