"""Deterministic structured table & case-log extractor over published 19th-century OCR.

Reads ONLY local cached per-volume published OCR pages produced by `pipeline.archives.indexer`
(from Internet Archive _djvu.xml / _hocr / _djvu.txt or embedded PDF text layers).
NEVER fabricates values and NEVER calls any VLM or third-party OCR API.

Outputs under `data/processed/archives/extracted/`:
  - `casualties_extracted.parquet`          (vessel-level, case-log, and hazard-level records)
  - `lighthouses_fresnel_extracted.parquet` (19th-c. lighthouse & Fresnel lens upgrade records)
  - `uk_bot_annual_series.parquet`          (official Board of Trade annual wrecks & traffic tables)
  - `table65_us_stranding_places.parquet`   (USLSS 10-year place-by-place stranding counts)
  - `arithmetic_checks_raw.parquet`         (all vertical, horizontal & accounting-identity checks)
  - `extraction_summary.json`               (counts & SHA-256 digests)
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
from pathlib import Path
from typing import Any

import pandas as pd

from pipeline.archives.config import (
    PROCESSED_ARCHIVES_DIR,
    ensure_dirs,
    sha256_file,
    to_repo_relative,
    write_json,
)
from pipeline.archives.geocode import parse_dms_value
from pipeline.archives.validate import (
    check_accounting_identity,
    check_horizontal_sum,
    check_vertical_sum,
    parse_strict_int,
)

MONTH_MAP: dict[str, int] = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

# Exact historical USLSS district-to-state mappings verified from official Organization tables:
# 12-district scheme (FY 1876-1900; e.g. FY 1888 p17) and 13-district scheme (FY 1901+; e.g. FY 1902 p15,
# when District 3 split Rhode Island from Long Island, shifting Districts 4-12 -> 5-13).
USLSS_DISTRICT_STATES_12: dict[int, tuple[str, ...]] = {
    1: ("ME", "NH"),
    2: ("MA",),
    3: ("RI", "NY"),
    4: ("NJ",),
    5: ("DE", "MD", "VA"),
    6: ("NC", "VA"),
    7: ("SC", "GA", "FL"),
    8: ("TX", "LA", "MS", "AL", "FL"),
    9: ("NY", "PA", "OH", "KY"),
    10: ("MI", "MN", "WI"),
    11: ("MI", "WI", "IL", "IN"),
    12: ("CA", "OR", "WA"),
}

USLSS_DISTRICT_STATES_13: dict[int, tuple[str, ...]] = {
    1: ("ME", "NH"),
    2: ("MA",),
    3: ("RI", "NY"),
    4: ("NY",),
    5: ("NJ",),
    6: ("DE", "MD", "VA"),
    7: ("VA", "NC"),
    8: ("SC", "GA", "FL"),
    9: ("TX", "LA", "MS", "AL", "FL"),
    10: ("NY", "PA", "OH", "KY"),
    11: ("MI", "MN", "WI"),
    12: ("MI", "WI", "IL", "IN"),
    13: ("CA", "OR", "WA"),
}

USLSS_DISTRICT_ORD_MAP: dict[str, int] = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6,
    "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10, "eleventh": 11,
    "twelfth": 12, "thirteenth": 13,
}

RE_US_STATE_NAME = re.compile(
    r"(?<!Lake\s)\b(Maine|New\s+Hampshire|Massachusetts|Rhode\s+Island|Connecticut|New\s+York|New\s+Jersey|Delaware|Maryland|Virginia|North\s+Carolina|South\s+Carolina|Georgia|Florida|Alabama|Mississippi|Louisiana|Texas|Ohio(?!\s+River\b)|Michigan|Indiana|Illinois|Wisconsin|Minnesota|California|Oregon|Washington|Alaska|Kentucky|Pennsylvania)\b",
    re.I,
)

RE_MONTH_DAY_START = re.compile(
    r"^(Jan\.?|Feb\.?|Mar\.?|Apr\.?|May|June?|July?|Aug\.?|Sept?\.?|Oct\.?|Nov\.?|Dec\.?)\s+(\d{1,2})\b\.?\s*(.*)$",
    re.I,
)
RE_FULL_MONTH_ENTRY = re.compile(
    r"^(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})(?:,\s*(18\d{2}|190\d))?\s*[.,]?\s*[—–-]+\s*(.+)$",
    re.I,
)
RE_RIG = re.compile(
    r"\b(Sc\.|Sch\.|Schooner|Str\.|Steamer|S\.S\.|St\.?\s*V\.|Bk\.|Bkn\.|Bark|Barque|Barkentine|Brig|Bgt\.|Brigantine|Ship|Slp\.|Sip\.|Sloop|Barge|Tug|Scow|Yacht|Smack|Ketch|Cutter|Yawl|Sailboat|Small\s+boat|Open\s+[Bb]oat|Fish-?boat|Rowboat|Steamship|Steam-?tug)(?!\w)",
    re.I,
)
RE_YEAR_STANDALONE = re.compile(r"^\s*(18\d{2}|190\d|191\d)\s*[.:;]?\s*$")
RE_DISTRICT_HDR = re.compile(r"(?i)DISTRICT\s+(?:NO\.?|N[Oo]\.?|X[Oo]\.?)\s*(\d{1,2})\b")
RE_TABULAR_CAUSE = re.compile(
    r"(?i)\b(stranded|stranding|went\s+ashore|ran\s+ashore|ashore|aground|grounded|capsized|foundered|sunk|sank|collided|collision|leaking|sprung\s+a\s+leak|waterlogged|dismasted|(?:fire|burned|burnt)(?!\s+(?:island|isl\.?|point|ledge|beach|head|rock|inlet|station)\b)|dragged\s+(?:her\s+)?anchors?|parted\s+(?:her\s+)?cables?|missed\s+stays|wrecked|abandoned|struck\s+(?:a\s+)?(?:rock|reef|shoal|bar|ledge|pier)|disabled|ice)\b"
)
# Narrative and multi-field US rows contain named islands and truncated labels.
# In the Indian register a standalone "Fire." is also a printed category.
RE_CAUSE_EXTRACT = re.compile(RE_TABULAR_CAUSE.pattern.replace(
    "(?:fire|burned|burnt)",
    r"(?:(?<=\bon )fire|(?<=\bby )fire|(?<=\bcaught )fire|(?<=\btook )fire|burned|burnt)",
))
RE_WEATHER_EXTRACT = re.compile(
    r"(?i)\b(dense\s+fog|thick\s+fog|heavy\s+fog|foggy|fog|thick\s+weather|hazy|mist|snow-?storm|snow|blizzard|hurricane|heavy\s+gale|gale|storm|squall|high\s+wind|fresh\s+breeze|strong\s+wind|heavy\s+sea|rough\s+sea|calm|clear|fine\s+weather)\b"
)
RE_FOG_FLAG = re.compile(r"(?i)\b(fog|foggy|thick\s+weather|thick\s+fog|dense\s+fog|mist|haze|hazy)\b")
RE_TIME_EXTRACT = re.compile(
    r"(?i)\b(\d{1,2}(?::\d{2})?\s*(?:o'?clock\s+(?:in\s+the\s+)?(?:morning|afternoon|evening|night)|a\.?\s*m\.?|p\.?\s*m\.?)|during\s+the\s+night|at\s+night|in\s+the\s+night|midnight|after\s+dark|before\s+day(?:light|break)?|darkness|dark\s+night|at\s+daylight|in\s+daylight|daytime|at\s+noon|forenoon|afternoon|dusk|twilight|dawn|sunrise|sunset)\b"
)
RE_DMS_PAIR = re.compile(
    r"([1-7]\d\s*[°ºo]\s*\d{1,2}\s*['’′]?\s*(?:\d{1,2}\s*[\"”″']?)?\s*[NS]?)"
    r"[\s|;,/]+"
    r"(\d{1,3}\s*[°ºo]\s*\d{1,2}\s*['’′]?\s*(?:\d{1,2}\s*[\"”″']?)?\s*[EWO]?)",
    re.I,
)
# Space-separated DD MM SS  DDD MM SS pairs (used in 1870s Canadian/Admiralty/US Light Lists without ° signs)
RE_DMS_SPACED_PAIR = re.compile(
    r"\b([2-6]\d\s+[0-5]\d\s+[0-5]\d)\s*[|,;\s]+\s*(\d{1,3}\s+[0-5]\d\s+[0-5]\d)\b"
)
RE_FRESNEL = re.compile(
    r"(?i)\b((?:1st|2d|2nd|3d|3rd|4th|5th|6th|first|second|third|fourth|fifth|sixth|3½|3\s*1/2)\s*[-\s]*order(?:\s+fresnel)?|fresnel|dioptric|catadioptric|catoptric|reflectors?|lens\s+lantern|steamer\s+lens|1er\s+ordre|2e\s+ordre|3e\s+ordre|4e\s+ordre|5e\s+ordre|6e\s+ordre|primer\s+orden|segundo\s+orden|tercer\s+orden|cuarto\s+orden|quinto\s+orden|sexto\s+orden|lenticulaire|fanal\s+sid[eé]ral)\b"
)
RE_LIGHT_CHAR = re.compile(
    r"\b(F\.\s*v\.\s*F\.|F\.\s*W\.|F\.\s*R\.|Fl\.\s*W\.|Fl\.\s*R\.|F\.\s*and\s*Fl\.|Fixed\s+white|Fixed\s+red|Flashing\s+white|Flashing\s+red|Revolving|Fixed\s+varied\s+by\s+flashes|Occulting|Intermittent|Feu\s+fixe|Feu\s+tournant|Feu\s+[àa]\s+[ée]clipses|Feu\s+scintillant|Luz\s+fija|Giratoria)\b",
    re.I,
)
RE_FOG_SIGNAL_TXT = re.compile(
    r"(?i)\b((?:steam|hot-air|daboll)\s+(?:whistle|siren|trumpet|fog-?signal)|fog\s*(?:bell|whistle|horn|siren|trumpet|signal|gun)|bell\s+struck\s+by\s+machinery|whistling\s+buoy|cloche\s+de\s+brume|sir[eè]ne)\b"
)


def classify_night_day(time_str: str | None) -> str:
    """Deterministically classify extracted time/light phrase into night / day / twilight / unknown."""
    if not time_str:
        return "unknown"
    low = time_str.lower()
    if any(k in low for k in ("night", "midnight", "after dark", "before day", "darkness", "dark")):
        return "night"
    if any(k in low for k in ("noon", "afternoon", "forenoon", "daylight", "daytime")):
        return "day"
    if any(k in low for k in ("dusk", "twilight", "dawn", "sunrise", "sunset")):
        return "twilight"
    m = re.search(r"(\d{1,2})(?::\d{2})?\s*(a\.?\s*m\.?|p\.?\s*m\.?|o'?clock\s+(?:in\s+the\s+)?(morning|afternoon|evening|night))", low)
    if m:
        hr = int(m.group(1))
        ampm = m.group(2)
        if "p" in ampm or "afternoon" in ampm or "evening" in ampm:
            if hr == 12 or 1 <= hr <= 5:
                return "day"
            if 6 <= hr <= 11:
                return "night"
        elif "a" in ampm or "morning" in ampm:
            if hr == 12 or 1 <= hr <= 5:
                return "night"
            if 6 <= hr <= 11:
                return "day"
    return "unknown"


def normalize_fresnel_order(raw: str | None) -> tuple[str | None, str | None]:
    """Return (standardized_order, optical_system) from raw optical text."""
    if not raw:
        return None, None
    low = raw.lower()
    if any(k in low for k in ("catoptric", "reflector")):
        return "reflector_catoptric", "catoptric_reflector"
    if "lens lantern" in low or "steamer lens" in low:
        return "lens_lantern", "fresnel_dioptric"
    if "fanal" in low:
        return "harbor_fanal", "fresnel_dioptric"
    for pat, order in [
        (r"(?:1st|first|1er|primer)", "1st"),
        (r"(?:2d|2nd|second|2e|segundo)", "2nd"),
        (r"(?:3½|3\s*1/2)", "3.5th"),
        (r"(?:3d|3rd|third|3e|tercer)", "3rd"),
        (r"(?:4th|fourth|4e|cuarto)", "4th"),
        (r"(?:5th|fifth|5e|quinto)", "5th"),
        (r"(?:6th|sixth|6e|sexto)", "6th"),
    ]:
        if re.search(pat, low):
            return order, "fresnel_dioptric"
    if any(k in low for k in ("fresnel", "dioptric", "catadioptric", "lenticulaire")):
        return "fresnel_unspecified_order", "fresnel_dioptric"
    return None, None


def format_uslss_district_hint(dnum: int, use_13_districts: bool = False) -> str:
    """Format an exact USLSS district hint preserving all historical constituent states (never collapsing multi-state districts)."""
    mapping = USLSS_DISTRICT_STATES_13 if use_13_districts else USLSS_DISTRICT_STATES_12
    states = mapping.get(dnum)
    if not states:
        return f"District {dnum}"
    return f"District {dnum} ({', '.join(states)})"


def detect_uslss_fiscal_year(pages: list[dict[str, Any]], fallback_target_year: str) -> int:
    """Read the exact Fiscal Year Ending June 30 directly from USLSS front-matter cover OCR, with fallback."""
    for pg in pages[:15]:
        text = " ".join(pg.get("text", "").upper().split())
        m = re.search(r"FISCAL\s+[A-Z]{3,5}\s+END(?:ING|ED|INO)\s+JUNE\s+30,?\s*(18[789]\d|190\d|191\d)", text)
        if m and ("OPERATIONS" in text or "ANNUAL REPORT" in text or "LIFE-SAVING" in text or "LIFE SAVING" in text):
            return int(m.group(1))
    m_fb = re.search(r"(18\d{2}|190\d|191\d)", str(fallback_target_year))
    if not m_fb:
        raise ValueError(f"Cannot determine USLSS fiscal year from {fallback_target_year!r}")
    return int(m_fb.group(1))


def detect_uslss_13_district_scheme(pages: list[dict[str, Any]], fy: int) -> bool:
    """Return True if the USLSS report uses the post-1900 13-district numbering scheme."""
    if fy >= 1901:
        return True
    for pg in pages[:20]:
        if "thirteenth district" in pg.get("text", "").lower():
            return True
    return False


_WORD_NUMS_UNITS: dict[str, int] = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19,
}
_WORD_NUMS_TENS: dict[str, int] = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}


def _parse_english_cardinal(tok: str) -> int | None:
    s = tok.strip().lower()
    if s.isdigit():
        v = int(s)
        return v if 0 <= v <= 500 else None
    if s in _WORD_NUMS_UNITS:
        return _WORD_NUMS_UNITS[s]
    if s in _WORD_NUMS_TENS:
        return _WORD_NUMS_TENS[s]
    parts = re.split(r"[-\s]+", s)
    if len(parts) == 2 and parts[0] in _WORD_NUMS_TENS and parts[1] in _WORD_NUMS_UNITS and _WORD_NUMS_UNITS[parts[1]] < 10:
        return _WORD_NUMS_TENS[parts[0]] + _WORD_NUMS_UNITS[parts[1]]
    return None


_CARDINAL_PAT = (
    r"(?:\d{1,3}|"
    r"(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)[-\s]+(?:one|two|three|four|five|six|seven|eight|nine)|"
    r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|"
    r"nineteen|eighteen|seventeen|sixteen|fifteen|fourteen|thirteen|twelve|eleven|ten|"
    r"nine|eight|seven|six|five|four|three|two|one)"
)
_PERSON_NOUN_PAT = r"(?:persons?|men|women|children|boys?|girls?|sailors?|seamen|passengers?|lives?|hands|souls|fishermen|occupants|surfmen|members?\s+of\s+the\s+crew)"
_RE_HYPOTHETICAL_OR_NEG = re.compile(
    r"(?i)\b(?:would\s+(?:certainly\s+|soon\s+|in\s+all\s+probability\s+|undoubtedly\s+)?have|"
    r"must\s+(?:soon\s+)?have|might\s+have|could\s+have|in\s+(?:imminent\s+)?danger\s+of|"
    r"nearly\s+(?:perished|drowned)|almost\s+(?:perished|drowned)|apparently\s+drowned|"
    r"erroneous|report\s+at\s+first\s+made|but\s+for\s+(?:the\s+)?(?:timely|prompt)|"
    r"narrowly\s+escaped|saved\s+from\s+drowning|rescued\s+from\s+drowning)\b"
)
_RE_VESSEL_OR_GEAR_LOST = re.compile(
    r"(?i)\b(?:vessel|schooner|sloop|boat|brig|bark|ship|steamer|barge|yacht|tug|scow|cargo|"
    r"rudder|sails?|masts?|anchors?|boom|spars?|rigging|effects|clothing|baggage|way|bearing|"
    r"reckoning|sight|control|deck-?load|bowsprit|canvas|dory|skiff|nets?|gear)\b"
)


def extract_uslss_lives_lost(body: str) -> int | None:
    """Conservatively extract explicit lives lost (integer >= 0) from USLSS narrative prose.

    Parses both Arabic digits and English cardinal number words while strictly rejecting
    hypotheticals ("would have drowned"), erroneous reports, vessel/gear losses, and vague
    quantifiers ("several", "entire crew") so ambiguous passages remain None.
    """
    if not body:
        return None
    clean_body = re.sub(r"([A-Za-z]+)-\s+([a-z]+)", r"\1\2", body)
    sentences = [s.strip() for s in re.split(r"[.!?]+", clean_body) if s.strip()]

    found_positive: list[int] = []
    has_any_death_signal = False
    has_explicit_zero = False

    re_num_person_lost = re.compile(
        rf"(?i)\b({_CARDINAL_PAT})\s+{_PERSON_NOUN_PAT}\s+(?:were\s+|was\s+|who\s+were\s+|who\s+was\s+|having\s+been\s+)?(?:lost|drowned|perished)\b"
    )
    re_num_of_group_lost = re.compile(
        rf"(?i)\b({_CARDINAL_PAT})\s+of\s+(?:whom|them|the\s+crew|her\s+crew|the\s+men|the\s+persons|the\s+number|the\s+passengers|the\s+occupants|the\s+party|the\s+sailors)\s+(?:were\s+|was\s+)?(?:lost|drowned|perished)\b"
    )
    re_standalone_person_lost = re.compile(
        rf"(?i)(?:^|[,;]\s*(?:while|and|but|of\s+whom)?\s*)\b({_CARDINAL_PAT})\s+(?:was|were)\s+(?:lost|drowned|perished)\b"
    )
    re_single_person_drowned = re.compile(
        r"(?i)\b(?:a|an|one)\s+(?:man|woman|boy|girl|child|sailor|seaman|passenger|person|fisherman|surfman|member\s+of\s+the\s+crew)\s+(?:[^,;]{0,40}?\b)?(?:was\s+|had\s+(?:just\s+)?been\s+)?(?:drowned|perished)\b"
    )
    re_explicit_zero = re.compile(
        r"(?i)\b(?:no\s+(?:lives?\s+(?:were\s+)?lost|loss\s+of\s+life|one\s+(?:was\s+)?(?:lost|drowned|perished))|"
        r"none\s+(?:of\s+(?:the\s+(?:crew|men|persons|passengers)\s+)?)?(?:were\s+|was\s+)?(?:lost|drowned|perished)|"
        r"without\s+loss\s+of\s+life|"
        r"all\s+(?:hands|on\s+board|the\s+crew|persons\s+on\s+board|occupants)\s+(?:were\s+)?(?:saved|rescued|landed\s+safely|brought\s+safely))\b"
    )
    re_death_context = re.compile(
        r"(?i)\b(?:drowned|perished|loss\s+of\s+life|lives?\s+(?:were\s+)?lost|life\s+was\s+lost|corpse|dead\s+body|body\s+of\s+a\s+(?:man|woman|boy|girl|sailor)|exception\s+of\s+(?:one|two|three|\d+))\b"
    )
    re_human_ctx = re.compile(r"(?i)\b(?:persons?\s+on\s+board|men\s+on\s+board|crew\s+of|souls|occupants|passengers|sailors|seamen|on\s+board)\b")

    prev_had_human_ctx = False
    for sent in sentences:
        if _RE_HYPOTHETICAL_OR_NEG.search(sent):
            prev_had_human_ctx = bool(re_human_ctx.search(sent))
            continue

        # Remove expressly negated clauses only. A second clause can still report a loss.
        if re_death_context.search(re_explicit_zero.sub(" ",sent)):
            has_any_death_signal = True

        matched_here = False
        m1 = re_num_person_lost.search(sent)
        if m1:
            n = _parse_english_cardinal(m1.group(1))
            if n is not None and n > 0:
                found_positive.append(n)
                matched_here = True

        if not matched_here:
            m2 = re_num_of_group_lost.search(sent)
            if m2:
                n = _parse_english_cardinal(m2.group(1))
                if n is not None and n > 0:
                    found_positive.append(n)
                    matched_here = True

        if not matched_here and (prev_had_human_ctx or re_human_ctx.search(sent)) and not _RE_VESSEL_OR_GEAR_LOST.search(sent):
            m3 = re_standalone_person_lost.search(sent)
            if m3:
                n = _parse_english_cardinal(m3.group(1))
                if n is not None and n > 0:
                    found_positive.append(n)
                    matched_here = True

        if not matched_here and re_single_person_drowned.search(sent):
            found_positive.append(1)
            matched_here = True

        if not matched_here and re_explicit_zero.search(sent):
            has_explicit_zero = True

        prev_had_human_ctx = bool(re_human_ctx.search(sent))

    if found_positive:
        return found_positive[0] if len(set(found_positive))==1 and not has_explicit_zero else None
    if has_explicit_zero and not has_any_death_signal:
        return 0
    return None


def _extract_numeric_tokens_strict(line: str) -> list[tuple[str, int]]:
    """Extract strictly-parsed whole-token integers from a table row without slicing corrupted OCR tokens."""
    # Rejoin ALL split thousands commas (including multi-comma millions like "46, 194, 614" -> "46,194,614")
    norm = re.sub(r"(\d),\s+(?=\d{3}\b)", r"\1,", line)
    norm = re.sub(r"\$\s+(\d)", r"$\1", norm)
    out: list[tuple[str, int]] = []
    for raw_tok in re.split(r"[\s|]+", norm.strip()):
        tok = raw_tok.strip("()[]{}.,;:*†‡")
        if not tok:
            continue
        val = parse_strict_int(tok)
        if val is not None:
            out.append((tok, val))
    return out


def extract_uslss_district_summaries(
    pages: list[dict[str, Any]],
    vol: dict[str, Any],
    pilot_pages: set[int],
) -> list[dict[str, Any]]:
    """Extract USLSS District/General Summary accounting blocks and validate 3 exact identities."""
    checks: list[dict[str, Any]] = []
    vid = vol["volume_id"]
    for pg in pages[:60]:  # District & general summaries live in front report section
        pno = int(pg["pdf_page"])
        lines = pg["text"].splitlines()
        block_name = "District_or_General_Summary"
        block_vals: dict[str, tuple[int, str]] = {}

        def flush_block(page_num: int, ppage: str | None) -> None:
            nonlocal block_vals
            if not block_vals:
                return
            in_p = page_num in pilot_pages
            # Identity 1: vessels + cargoes == total_property
            if all(k in block_vals for k in ("value_vessels", "value_cargoes", "total_property")):
                v1, r1 = block_vals["value_vessels"]
                v2, r2 = block_vals["value_cargoes"]
                vt, rt = block_vals["total_property"]
                chk = check_accounting_identity("vessels_plus_cargoes_eq_total", [v1, v2], vt, [r1, r2, rt])
                chk.update(
                    {
                        "volume_id": vid, "series": vol["series"], "country": vol["country"],
                        "pdf_page": page_num, "printed_page": ppage, "in_pilot_100": in_p,
                        "table_label": block_name, "column_label": "property_usd",
                        "raw_evidence": f"vessels={r1} + cargoes={r2} vs total={rt}",
                    }
                )
                checks.append(chk)
            # Identity 2: saved + lost == total_property
            if all(k in block_vals for k in ("value_saved", "value_lost", "total_property")):
                v1, r1 = block_vals["value_saved"]
                v2, r2 = block_vals["value_lost"]
                vt, rt = block_vals["total_property"]
                chk = check_accounting_identity("saved_plus_lost_eq_total", [v1, v2], vt, [r1, r2, rt])
                chk.update(
                    {
                        "volume_id": vid, "series": vol["series"], "country": vol["country"],
                        "pdf_page": page_num, "printed_page": ppage, "in_pilot_100": in_p,
                        "table_label": block_name, "column_label": "property_saved_lost_usd",
                        "raw_evidence": f"saved={r1} + lost={r2} vs total={rt}",
                    }
                )
                checks.append(chk)
            # Identity 3: persons_saved + persons_lost == persons_on_board
            if all(k in block_vals for k in ("persons_saved", "persons_lost", "persons_on_board")):
                v1, r1 = block_vals["persons_saved"]
                v2, r2 = block_vals["persons_lost"]
                vt, rt = block_vals["persons_on_board"]
                chk = check_accounting_identity("persons_saved_plus_lost_eq_on_board", [v1, v2], vt, [r1, r2, rt])
                chk.update(
                    {
                        "volume_id": vid, "series": vol["series"], "country": vol["country"],
                        "pdf_page": page_num, "printed_page": ppage, "in_pilot_100": in_p,
                        "table_label": block_name, "column_label": "persons_count",
                        "raw_evidence": f"saved={r1} + lost={r2} vs on_board={rt}",
                    }
                )
                checks.append(chk)
            block_vals = {}

        for ln in lines:
            low = ln.lower()
            m_d = re.search(r"district\s+(?:no\.?|xo\.?|n[o0]\.?)\s*(\d{1,2})", low)
            if m_d or "general summary" in low or "recapitulation" in low:
                flush_block(pno, pg.get("printed_page"))
                block_name = ln.strip()[:80]
                continue
            # Extract rightmost value token after '|' or whitespace
            parts = [p.strip() for p in ln.split("|") if p.strip()]
            if not parts:
                continue
            val_tok = parts[-1].split()[-1] if parts[-1].split() else ""
            # Handle split comma amounts like "$156, 990" and OCR "$ -> 8" like "8212,126"
            m_amt = re.search(r"(\$?\s*\d{1,4}(?:,\s*\d{3})+|\$?\d+)\s*$", parts[-1])
            raw_tok = m_amt.group(1).strip() if m_amt else val_tok
            val = parse_strict_int(raw_tok)
            if val is None:
                continue
            if "value of vessels" in low and "total value of property" not in low:
                block_vals["value_vessels"] = (val, raw_tok)
            elif "value of cargoes" in low and "total value of property" not in low:
                block_vals["value_cargoes"] = (val, raw_tok)
            elif "total value of property" in low:
                block_vals["total_property"] = (val, raw_tok)
            elif "value of property saved" in low:
                block_vals["value_saved"] = (val, raw_tok)
            elif "value of property lost" in low or "value of properly lost" in low:
                block_vals["value_lost"] = (val, raw_tok)
            elif "persons on board" in low or "persons on vessels" in low or "lives imperiled" in low or "persons involved" in low:
                block_vals["persons_on_board"] = (val, raw_tok)
            elif "persons saved" in low or "lives saved" in low:
                block_vals["persons_saved"] = (val, raw_tok)
            elif "persons lost" in low or "lives lost" in low:
                block_vals["persons_lost"] = (val, raw_tok)
        flush_block(pno, pg.get("printed_page"))
    return checks


def extract_uslss_table_of_wrecks(
    pages: list[dict[str, Any]],
    vol: dict[str, Any],
    pilot_pages: set[int],
) -> list[dict[str, Any]]:
    """Extract vessel-level casualty rows from USLSS 'Table of Wrecks' / 'Table of Casualties'."""
    rows: list[dict[str, Any]] = []
    vid = vol["volume_id"]
    fy = detect_uslss_fiscal_year(pages, vol["target_year"])
    use_13 = detect_uslss_13_district_scheme(pages, fy)
    cur_district: str = ""
    in_table_section = False

    for pg in pages:
        pno = int(pg["pdf_page"])
        if pg.get("detected_table_type") == "toc_or_index":
            continue
        text = pg["text"]
        low = text.lower()
        top_low = " ".join(text.splitlines()[:8]).lower()

        # Never trigger on front-matter Table of Contents, narrative summary, or Services of Crews section
        if "table of contents" in top_low or "table of coi" in top_low:
            continue
        if pno >= 60 and "services of life-saving crews" not in top_low and "nature of casualty and service" not in top_low:
            if any(
                k in low
                for k in (
                    "within the field of operations",
                    "life-saving service.— table",
                    "life saving service.— table",
                    "life-saving service. — table",
                    "table of casualties, season",
                    "table of wrecks",
                    "table of weecks",
                    "table of wbecks",
                )
            ):
                # Require genuine section header in top portion (not an incidental body mention)
                if (
                    "within the field of operations" in low
                    or "life-saving service.— table" in top_low
                    or "life saving service.— table" in top_low
                    or "life-saving service. — table" in top_low
                    or "table of casualties" in top_low
                    or "table of wrecks" in top_low
                    or "table of weecks" in top_low
                    or "table of wbecks" in top_low
                ):
                    in_table_section = True
        if any(k in top_low for k in ("wreck statistics", "table 1.—", "table 1. —", "list of places on the coasts", "wrecks, casualties, and collisions at home")):
            in_table_section = False
        if not in_table_section:
            continue

        m_dist = RE_DISTRICT_HDR.search(text)
        if m_dist:
            dnum = int(m_dist.group(1))
            cur_district = format_uslss_district_hint(dnum, use_13_districts=use_13)

        lines = text.splitlines()
        for ln in lines:
            if RE_YEAR_STANDALONE.match(ln.replace("|", " ")):
                continue
            clean_ln = re.sub(r"\s*\|\s*", " | ", ln).strip()
            m_dt = RE_MONTH_DAY_START.match(clean_ln.replace("|", " ").strip())
            if not m_dt:
                continue
            mon_str = m_dt.group(1).rstrip(".").lower()
            mon = MONTH_MAP.get(mon_str)
            day = int(m_dt.group(2))
            if not mon or not (1 <= day <= 31):
                continue
            rest = m_dt.group(3).strip()
            # Must contain either a vessel rig or location pipe to avoid narrative dates
            m_rig = RE_RIG.search(rest)
            if not m_rig and "|" not in clean_ln:
                continue

            # USLSS fiscal year runs July 1 (fy-1) through June 30 (fy)
            ev_year = (fy - 1) if mon >= 7 else fy

            vessel_rig = m_rig.group(1).strip() if m_rig else None
            location = ""
            vessel_name = None
            tonnage = None
            if m_rig:
                before_rig = rest[: m_rig.start()].strip(" |.,;-")
                after_rig = rest[m_rig.end():].strip(" |.,;-")
                # Strip station number digits right before rig (e.g. "Brown's Ledges 5")
                before_rig = re.sub(r"\s+\d{1,2}\s*$", "", before_rig).strip(" |.,;-")
                # Prefer station column if separated by pipe in 1902 format
                segs = [s.strip(" .") for s in before_rig.split("|") if s.strip(" .")]
                if len(segs) >= 2 and re.search(r"(?i)miles?|yards?|of\s+station", segs[0]):
                    location = f"{segs[1]} ({segs[0]})"
                else:
                    location = " ".join(segs) if segs else before_rig
                # Vessel name is up to first comma or double-dot or pipe
                v_parts = re.split(r"[|,]|\.\s*\.", after_rig, maxsplit=1)
                vessel_name = v_parts[0].strip(" .|")[:70] if v_parts else None
                # Trailing tonnage integer if present at end of line
                m_ton = re.search(r"\b(\d{1,2},\d{3}|\d{1,4})\s*$", after_rig)
                if m_ton:
                    tval = parse_strict_int(m_ton.group(1))
                    if tval and 1 <= tval <= 15000:
                        tonnage = tval
            else:
                segs = [s.strip(" .") for s in clean_ln.split("|") if s.strip(" .")]
                if len(segs) >= 2:
                    location = re.sub(RE_MONTH_DAY_START, "", segs[0]).strip(" .,;")
                    if not location and len(segs) >= 2:
                        location = segs[1]

            # Explicit state printed on the row takes precedence over carried-over district
            row_state = cur_district or None
            if location:
                m_st_loc = RE_US_STATE_NAME.search(location)
                if m_st_loc:
                    row_state = m_st_loc.group(1)

            # A truncated place ("west of Fire") or ship name is not evidence of a fire.
            m_cause = next((m for m in RE_CAUSE_EXTRACT.finditer(rest)
                            if m[1].casefold() not in {"fire", "burnt", "burned", "ice"}
                            or not any(re.search(r"\b" + re.escape(m[1]) + r"\b", field or "", re.I)
                                       for field in (location, vessel_name))), None)
            m_wx = RE_WEATHER_EXTRACT.search(rest)
            m_tm = RE_TIME_EXTRACT.search(rest)
            rows.append(
                {
                    "source_volume_id": vid,
                    "series": vol["series"],
                    "country": vol["country"],
                    "record_type": "uslss_table_of_wrecks",
                    "pdf_page": pno,
                    "printed_page": pg.get("printed_page"),
                    "ocr_source": pg["ocr_source"],
                    "in_pilot_100": pno in pilot_pages,
                    "event_year": ev_year,
                    "event_month": mon,
                    "event_day": day,
                    "date_raw": f"{m_dt.group(1)} {day}, {ev_year}",
                    "location_or_station": location[:140] if location else None,
                    "state_or_district": row_state,
                    "vessel_name": vessel_name,
                    "vessel_rig": vessel_rig,
                    "tonnage": tonnage,
                    "cause_or_nature": m_cause.group(1).lower() if m_cause else None,
                    "weather_fog_wind": m_wx.group(1).lower() if m_wx else None,
                    "fog_flag": bool(RE_FOG_FLAG.search(rest)),
                    "time_or_darkness": m_tm.group(1) if m_tm else None,
                    "night_or_day_flag": classify_night_day(m_tm.group(1) if m_tm else None),
                    "lives_lost": None,
                    "property_loss": None,
                    "raw_ocr_line": clean_ln[:240],
                }
            )
    return rows


_RE_DISTRICT_ONLY_LOC = re.compile(
    r"(?i)^(?:(?:station\s+)?(?:no\.?\s*\d+[,\s]*)?)?(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|thirteenth|1st|2nd|3rd|\d{1,2}th)\s+district\b"
)


def _is_district_or_station_num_only(text: str | None) -> bool:
    """Return True if a candidate location is merely a USLSS district or station number, not a toponym."""
    if not text:
        return True
    s = re.sub(r"\s+", " ", text).strip(" ,.;:-()")
    if not s or len(s) < 3:
        return True
    if _RE_DISTRICT_ONLY_LOC.match(s):
        return True
    if re.search(r"(?i)\b(?:district|life-?saving\s+service)\b", s):
        return True
    if re.match(r"(?i)^stations?\s+nos?\.?\s*\d+(?:\s*(?:and|&|,)\s*\d+)*$", s):
        return True
    return False


def _extract_uslss_service_location_and_state(
    parse_body: str,
    use_13_districts: bool,
) -> tuple[str | None, str | None]:
    """Extract clean station or incident place and state/district hint from a USLSS service-log entry."""
    loc: str | None = None
    state_hint: str | None = None

    # 1. Explicit named station before "Station (Nth District)" (1884-1902 format, fixes B6)
    m_named_st = re.search(
        r"\b(?:the\s+)?([A-Z][A-Za-z'.-]+(?:\s+(?:[A-Z][A-Za-z'.-]+|of|de|au|du|la|des)){0,4})\s+Station\s*\(([^)]{3,65})\)(?:\s*,\s*(?:coast\s+of\s+)?([A-Z][A-Za-z\s]{2,25}))?",
        parse_body,
    )
    if m_named_st:
        cand_st = m_named_st.group(1).strip(" ,.;:-")
        # Strip leading noise words like "Life-Saving" or "The"
        cand_st = re.sub(r"(?i)^(?:The|Life-?Saving|Crew\s+of\s+(?:the\s+)?|Keeper\s+of\s+(?:the\s+)?)\s+", "", cand_st).strip()
        paren_inner = m_named_st.group(2).strip()
        after_paren = (m_named_st.group(3) or "").strip()
        if cand_st and not _is_district_or_station_num_only(cand_st) and cand_st.lower() not in ("life-saving", "life saving", "the", "nearest", "adjacent"):
            loc = cand_st
        elif not _is_district_or_station_num_only(paren_inner):
            loc = paren_inner
        for probe in (after_paren, paren_inner):
            ms = RE_US_STATE_NAME.search(probe)
            if ms:
                state_hint = ms.group(1)
                break

    # 2. Parenthetical place after numbered Station No. X (only when parentheses contain a real place, NOT a District!)
    if not loc:
        m_paren = re.search(
            r"Station\s+(?:No\.?\s*\d+[^.(;]{0,45})?\(([^)]{3,70})\)",
            parse_body,
            re.I,
        )
        if m_paren:
            inner = m_paren.group(1).strip()
            if not _is_district_or_station_num_only(inner):
                loc = inner
                ms = RE_US_STATE_NAME.search(loc)
                if ms:
                    state_hint = ms.group(1)

    # 3. Explicit incident-site maritime feature after casualty verb (e.g., "stranded on Brown's Ledge", "ashore on Corson's Inlet Bar")
    if not loc:
        m_site = re.search(
            r"\b(?:stranded|ashore|aground|grounded|wrecked|capsized|foundered|struck|beached|disabled)\b[^.]{0,65}?\b(?:on|at|near|off|in)\s+(?:the\s+)?([A-Z][A-Za-z'.-]+(?:\s+[A-Z][A-Za-z'.-]+){0,3}\s+(?:Point|Cape|Island|Beach|Inlet|Harbor|Harbour|Bar|Shoal|Shoals|Reef|Bay|Head|Neck|River|Ledge|Ledges|Sound|Light|Pier|Breakwater|Cove|Channel|Bank|Spit|Rocks?))\b",
            parse_body,
        )
        if m_site and not _is_district_or_station_num_only(m_site.group(1)):
            cand = m_site.group(1).strip()
            if not re.match(r"(?i)^(?:The|A|An|This|That|Her|His|Their)\b", cand):
                loc = cand

    # 4. Explicit "<Place>, <US State>" (excluding District names AND vessel home ports "schooner X, of <Port>, <State>")
    if not loc:
        for m_ps in re.finditer(
            r"\b([A-Z][A-Za-z'.-]+(?:\s+[A-Z][A-Za-z'.-]+){0,3})\s*,\s*(?:coast\s+of\s+)?(Maine|New\s+Hampshire|Massachusetts|Rhode\s+Island|Connecticut|New\s+York|New\s+Jersey|Delaware|Maryland|Virginia|North\s+Carolina|South\s+Carolina|Georgia|Florida|Alabama|Mississippi|Louisiana|Texas|Ohio|Michigan|Indiana|Illinois|Wisconsin|Minnesota|California|Oregon|Washington|Alaska|Kentucky|Pennsylvania)\b",
            parse_body,
        ):
            place_part = m_ps.group(1).strip()
            st_part = m_ps.group(2).strip()
            if _is_district_or_station_num_only(place_part):
                if not state_hint:
                    state_hint = st_part
                continue
            # Skip vessel home-port clauses like "the schooner D. M. French, of Barnstable, Massachusetts"
            prefix = parse_body[max(0, m_ps.start() - 45) : m_ps.start()]
            if re.search(r"(?i)(?:schooner|steamer|sloop|bark|brig|ship|barge|yacht|tug|vessel|scow|boat)[^.]{0,35},\s*of\s+$", prefix):
                continue
            loc = f"{place_part}, {st_part}"
            state_hint = st_part
            break

    # 5. Fallback named coastal feature anywhere in entry (excluding District names and determiners)
    if not loc:
        m_st = re.search(
            r"\b([A-Z][A-Za-z'.-]+(?:\s+[A-Z][A-Za-z'.-]+){0,2}\s+(?:Point|Cape|Island|Beach|Inlet|Harbor|Harbour|Bar|Shoal|Shoals|Reef|Bay|Head|Neck|River|Ledge|Ledges|Sound|Light))\b",
            parse_body,
        )
        if m_st and not _is_district_or_station_num_only(m_st.group(1)):
            if not re.match(r"(?i)^(?:The|A|An|This|That|Her|His|Their)\b", m_st.group(1)):
                loc = m_st.group(1).strip()

    # Resolve state_hint: explicit state in loc -> explicit state near Station/District -> multi-state District hint
    if loc and not state_hint:
        ms_loc = RE_US_STATE_NAME.search(loc)
        if ms_loc:
            state_hint = ms_loc.group(1)
    if not state_hint:
        m_sd = re.search(
            r"(?i)(?:District|coast\s+of|harbor\s+of|beach\s+at)\s*[,.]?\s*(Maine|New\s+Hampshire|Massachusetts|Rhode\s+Island|Connecticut|New\s+York|New\s+Jersey|Delaware|Maryland|Virginia|North\s+Carolina|South\s+Carolina|Georgia|Florida|Alabama|Mississippi|Louisiana|Texas|Ohio(?!\s+River\b)|Michigan|Indiana|Illinois|Wisconsin|Minnesota|California|Oregon|Washington|Alaska|Kentucky|Pennsylvania)\b",
            parse_body[:350],
        )
        if m_sd:
            state_hint = m_sd.group(1)
    if not state_hint:
        m_d = re.search(
            r"\b(First|Second|Third|Fourth|Fifth|Sixth|Seventh|Eighth|Ninth|Tenth|Eleventh|Twelfth|Thirteenth)\s+District\b",
            parse_body,
            re.I,
        )
        if m_d:
            dnum = USLSS_DISTRICT_ORD_MAP[m_d.group(1).lower()]
            state_hint = format_uslss_district_hint(dnum, use_13_districts=use_13_districts)
    if not state_hint:
        # Final fallback: non-home-port state mention in first 300 chars
        for ms_any in RE_US_STATE_NAME.finditer(parse_body[:300]):
            prefix = parse_body[max(0, ms_any.start() - 55) : ms_any.start()]
            if re.search(r"(?i)(?:schooner|steamer|sloop|bark|brig|ship|barge|yacht|tug|vessel|scow|boat)[^.]{0,35},\s*of\s+[A-Z][^,]{0,25},\s*$", prefix):
                continue
            state_hint = ms_any.group(1)
            break

    return loc, state_hint


def extract_uslss_services_log(
    pages: list[dict[str, Any]],
    vol: dict[str, Any],
    pilot_pages: set[int],
) -> list[dict[str, Any]]:
    """Extract chronological dated disaster entries from USLSS 'Services of Life-Saving Crews' (rich time/night/fog/cause)."""
    rows: list[dict[str, Any]] = []
    vid = vol["volume_id"]
    fy = detect_uslss_fiscal_year(pages, vol["target_year"])
    use_13 = detect_uslss_13_district_scheme(pages, fy)

    # Concatenate contiguous service-log entries; track active fiscal year across prior-year Supplements
    entries: list[tuple[int, str | None, str, int, int, int | None, int, str]] = []
    cur_entry: list[str] = []
    cur_meta: tuple[int, str | None, str, int, int, int | None, int] | None = None
    active_fy = fy

    def flush_entry() -> None:
        nonlocal cur_entry, cur_meta
        if cur_meta and cur_entry:
            entries.append((*cur_meta, " ".join(cur_entry)))
        cur_entry = []
        cur_meta = None

    for pg in pages:
        pno = int(pg["pdf_page"])
        txt = pg["text"]
        low = txt.lower()
        top_norm = " ".join(txt.splitlines()[:10]).upper()
        # Detect Supplement for prior fiscal year vs main Services fiscal year header
        if pno >= 25:
            m_supp = re.search(r"SUPPLEMENT\s+TO\s+STATEMENT\s+OF\s+SERVICES.{0,80}?JUNE\s+30,?\s*(18\d{2}|190\d)", top_norm)
            if m_supp:
                flush_entry()
                active_fy = int(m_supp.group(1))
            elif re.search(r"(?:SERVICES|SEEVICES)\s+OF\s+LIFE-?SAVING\s+CREWS.{0,60}?JUNE\s+30,?\s*(18\d{2}|190\d)", top_norm) and "SUPPLEMENT" not in top_norm:
                flush_entry()
                active_fy = int(re.search(r"JUNE\s+30,?\s*(18\d{2}|190\d)", top_norm).group(1))

        # Stop once Table of Wrecks/Casualties or Wreck Statistics starts
        if any(k in low for k in ("table 1.—", "table 1. —", "list of places on the coasts", "within the field of operations")):
            flush_entry()
            break
        for ln in txt.splitlines():
            clean = re.sub(r"\s*\|\s*", " ", ln).strip()
            m = RE_FULL_MONTH_ENTRY.match(clean)
            # Also match 1890s-1900s tabular "Services of crews" entries starting with Month Day + vessel/station
            m_tab = None
            if not m and ("services of crews" in low or "services of life-saving crews" in low or "nature of casualty and service" in low):
                m_tab = RE_MONTH_DAY_START.match(clean)
            if m:
                flush_entry()
                mon = MONTH_MAP[m.group(1).lower()]
                day = int(m.group(2))
                explicit_yr = int(m.group(3)) if m.group(3) else None
                if 1 <= day <= 31:
                    cur_meta = (pno, pg.get("printed_page"), pg["ocr_source"], mon, day, explicit_yr, active_fy)
                    cur_entry = [m.group(4).strip()]
            elif m_tab and len(m_tab.group(3).strip()) >= 12:
                flush_entry()
                mon = MONTH_MAP.get(m_tab.group(1).rstrip(".").lower(), 0)
                day = int(m_tab.group(2))
                if 1 <= mon <= 12 and 1 <= day <= 31:
                    cur_meta = (pno, pg.get("printed_page"), pg["ocr_source"], mon, day, None, active_fy)
                    cur_entry = [m_tab.group(3).strip()]
            elif cur_meta is not None:
                if len(cur_entry) < 18 and not re.match(r"^(?:UNITED STATES LIFE|SERVICES OF (?:LIFE|CREWS))", clean, re.I):
                    cur_entry.append(clean)
    flush_entry()

    # Only keep if volume actually has a genuine service log (>=15 chronological dated entries)
    if len(entries) < 15:
        return []

    for pno, ppage, ocr_src, mon, day, explicit_yr, entry_fy, body in entries:
        # Fiscal year ends June 30: July-Dec belong to fy-1, Jan-June to fy
        expected_yr = (entry_fy - 1) if mon >= 7 else entry_fy
        if explicit_yr is not None and abs(explicit_yr - expected_yr) <= 1:
            ev_year = explicit_yr
        else:
            ev_year = expected_yr

        parse_body = re.sub(r"([A-Za-z]+)-\s+([a-z]+)", r"\1\2", body)
        m_tm = RE_TIME_EXTRACT.search(parse_body)
        m_wx = RE_WEATHER_EXTRACT.search(parse_body)
        m_cause = RE_CAUSE_EXTRACT.search(parse_body)
        m_v = re.search(
            r"\b(schooner|steamer|steamship|bark|barque|brig|ship|sloop|barge|tug|scow|yacht|smack|sailboat|boat|vessel)\s+([A-Z][A-Za-z0-9.'-]+(?:\s+[A-Z][A-Za-z0-9.'-]+){0,2})",
            parse_body,
        )
        loc, state_hint = _extract_uslss_service_location_and_state(parse_body, use_13_districts=use_13)
        lives_lost = extract_uslss_lives_lost(parse_body)

        rows.append(
            {
                "source_volume_id": vid,
                "series": vol["series"],
                "country": vol["country"],
                "record_type": "uslss_services_case_log",
                "pdf_page": pno,
                "printed_page": ppage,
                "ocr_source": ocr_src,
                "in_pilot_100": pno in pilot_pages,
                "event_year": ev_year,
                "event_month": mon,
                "event_day": day,
                "date_raw": f"{ev_year}-{mon:02d}-{day:02d}",
                "location_or_station": loc[:140] if loc else None,
                "state_or_district": state_hint,
                "vessel_name": m_v.group(2).strip(" ,.") if m_v else None,
                "vessel_rig": m_v.group(1).lower() if m_v else None,
                "tonnage": None,
                "cause_or_nature": m_cause.group(1).lower() if m_cause else None,
                "weather_fog_wind": m_wx.group(1).lower() if m_wx else None,
                "fog_flag": bool(RE_FOG_FLAG.search(parse_body)),
                "time_or_darkness": m_tm.group(1) if m_tm else None,
                "night_or_day_flag": classify_night_day(m_tm.group(1) if m_tm else None),
                "lives_lost": lives_lost,
                "property_loss": None,
                "raw_ocr_line": body[:240],
            }
        )
    return rows


def extract_uslss_table65(
    pages: list[dict[str, Any]],
    vol: dict[str, Any],
    pilot_pages: set[int],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract USLSS Table 65/66/67 10-year place-by-place stranding counts & horizontal sum checks."""
    places: list[dict[str, Any]] = []
    checks: list[dict[str, Any]] = []
    vid = vol["volume_id"]
    cur_coast = "ATLANTIC_GULF"
    re_t65_hdr = re.compile(r"(?i)list\s+of\s+places.*stranded|table\s+(?:6[567]|q'?6|c6|<i6|\(3\(5)")

    for pg in pages:
        pno = int(pg["pdf_page"])
        low = pg["text"].lower()
        if "list of places" not in low or "stranded" not in low:
            continue

        lines = pg["text"].splitlines()
        # Activate extraction only after seeing the Table 65/66/67 header line on this page
        # (prevents Table 64 above Table 65 on the same page from contaminating coast_section with FOREIGN — fixes B9)
        in_list_on_page = False
        for ln in lines:
            clean = re.sub(r"\s*\|\s*", " | ", ln).strip()
            clow = clean.lower()
            if not clean:
                continue

            if "list of places" in clow and "stranded" in clow:
                in_list_on_page = True
                if "foreign" in clow:
                    cur_coast = "FOREIGN"
                elif "atlantic" in clow or "gulf coast" in clow:
                    cur_coast = "ATLANTIC_GULF"
                elif "pacific" in clow:
                    cur_coast = "PACIFIC"
                elif "lake" in clow:
                    cur_coast = "GREAT_LAKES"
                elif "coasts of the united" in clow or "coast of the united" in clow:
                    if cur_coast == "FOREIGN":
                        cur_coast = "ATLANTIC_GULF"
                continue

            if not in_list_on_page:
                continue

            # Update coast_section from inline subheaders inside Table 65/66/67
            if re.match(r"(?i)^(?:at\s+sea\s+and\s+in\s+)?foreign\s+waters\b", clow):
                cur_coast = "FOREIGN"
                continue
            if re.match(r"(?i)^atlantic\s+and\s+gulf\s+coast", clow):
                cur_coast = "ATLANTIC_GULF"
                continue
            if re.match(r"(?i)^pacific\s+coast\b", clow):
                cur_coast = "PACIFIC"
                continue
            if re.match(r"(?i)^(?:[a-z]{4,6}\s+)?lak[eb]s?(?:\s+coasts?)?\b", clow):
                cur_coast = "GREAT_LAKES"
                continue

            if re_t65_hdr.search(clow) and "fiscal" not in clow and not re.search(r"\d+\s+\d+\s+\d+", clean):
                if "foreign" in clow:
                    cur_coast = "FOREIGN"
                continue

            if re.match(r"(?i)^(table|fiscal|name\s+of\s+place|united\s+states|atlantic|pacific|great|foreign|at\s+sea|index\b|total\b|summary\b|continued|\d{1,3}\s*$)", clean):
                continue

            # Split place prefix from trailing counts
            m = re.match(r"^([A-Z][A-Za-z0-9'().,\s/-]{3,65}?)\s*(?:\||\s{2,})(.+)$", clean)
            if not m:
                continue
            place = m.group(1).strip(" .|,-")
            # Reject unmatched closing-paren OCR fragments (e.g. "Creek)") or <4 alphabetic characters
            if place.count(")") > place.count("("):
                place = place.rstrip(")").strip(" .|,-")
            alpha_only = re.sub(r"[^A-Za-z]", "", place)
            if len(place) < 4 or len(alpha_only) < 4:
                continue
            tail = m.group(2)
            nums = [v for _, v in _extract_numeric_tokens_strict(tail) if 0 <= v <= 500]
            if not nums:
                continue
            places.append(
                {
                    "source_volume_id": vid,
                    "target_year": vol["target_year"],
                    "coast_section": cur_coast,
                    "pdf_page": pno,
                    "printed_page": pg.get("printed_page"),
                    "in_pilot_100": pno in pilot_pages,
                    "place_name": place,
                    "n_numeric_cells": len(nums),
                    "printed_last_number": nums[-1],
                    "sum_preceding_numbers": sum(nums[:-1]) if len(nums) >= 2 else nums[0],
                    "raw_ocr_line": clean[:200],
                }
            )
            if len(nums) >= 3 and nums[-1] >= 2:
                chk = check_horizontal_sum(nums[:-1], nums[-1], [str(x) for x in nums])
                chk.update(
                    {
                        "volume_id": vid, "series": vol["series"], "country": vol["country"],
                        "pdf_page": pno, "printed_page": pg.get("printed_page"),
                        "in_pilot_100": pno in pilot_pages,
                        "table_label": f"Table_65_Stranding_Places_{cur_coast}",
                        "column_label": place[:50],
                        "raw_evidence": clean[:180],
                    }
                )
                checks.append(chk)
    return places, checks


# USLSS multi-metric tables (1-3 per coast section) mix vessels, tonnage, dollars, and lives;
# their rightmost column is NOT a horizontal sum of preceding columns (fixes B10 false negatives).
_USLSS_MULTI_METRIC_TABLES: set[int] = {1, 2, 3, 14, 15, 16, 27, 28, 29, 40, 41, 42, 52, 53, 54}


def extract_uslss_monthly_cross_table_checks(
    pages: list[dict[str, Any]],
    vol: dict[str, Any],
    pilot_pages: set[int],
) -> list[dict[str, Any]]:
    """Audit horizontal row sums on homogeneous USLSS Tables 4-64 (monthly/regional/class cross-tabs)."""
    checks: list[dict[str, Any]] = []
    vid = vol["volume_id"]
    re_tbl_hdr = re.compile(r"(?i)\b(?:table|tablk|tablb|able)\s+([1-5]?\d|6[0-4])\b")
    re_tot = re.compile(r"(?i)^\s*(total(?:\s+of\s+class\s*\d|\s+losses\s+to\s+(?:vessels|cargoes)|\s+insurance\s+on\s+(?:vessels|cargoes))?|aggregate)\b(.*)$")
    re_decimal = re.compile(r"\d+\.\s*\d{2}\b")
    re_ratio = re.compile(r"(?i)\bas\s+1\s+to\b")

    for pg in pages:
        pno = int(pg["pdf_page"])
        txt = pg["text"]
        low = txt.lower()
        # Skip Table 65/66/67 (handled by extract_uslss_table65) and non-abstract pages
        if "table 65" in low or "list of places" in low or "places where american" in low:
            continue
        if not ("abstract of returns" in low or "disasters to vessels" in low or re_tbl_hdr.search(txt)):
            continue
        cur_table = "USLSS_Abstract_Table"
        cur_table_num: int | None = None
        cur_is_heterogeneous = False

        # Detect whether page header itself describes heterogeneous multi-metric columns
        page_has_months = sum(1 for m in ("july", "aug", "sept", "oct", "nov", "dec", "jan", "feb") if m in low) >= 4
        for ln in txt.splitlines():
            clean = re.sub(r"\s*\|\s*", " ", ln).strip()
            clow = clean.lower()
            m_h = re_tbl_hdr.search(clean)
            if m_h and ("abstract" in clow or "disaster" in clow or "vessel" in clow or "summary" in clow):
                tnum = int(m_h.group(1))
                cur_table_num = tnum
                cur_table = f"USLSS_Table_{tnum}"
                cur_is_heterogeneous = (
                    tnum in _USLSS_MULTI_METRIC_TABLES
                    or "tonnage" in clow
                    or "value of vessels" in clow
                    or "insurance" in clow
                    or "distinguishing the number of vessels" in clow
                )
                continue
            if any(k in clow for k in ("tonnage of vessels", "value of vessels", "value of cargoes", "vessels insured", "lives lost", "persons on board")) and not page_has_months:
                if "total losses" not in clow and "total insurance" not in clow and "aggregate" not in clow:
                    cur_is_heterogeneous = True

            m_t = re_tot.match(clean)
            if not m_t:
                continue
            label = m_t.group(1).strip()
            tail = m_t.group(2).strip()
            # Exclude narrative sentences ("Total value of...", "Total number of...") and ratios/decimals
            if re.match(r"(?i)^(?:value|number|amount|loss|tonnage|expenditure|available|life|lives|persons|property|vessels)\b", tail):
                continue
            if re_ratio.search(clean) or re_decimal.search(tail):
                continue

            is_regional_dollar_agg = bool(
                re.match(r"(?i)^(?:aggregate|total\s+losses\s+to\s+(?:vessels|cargoes)|total\s+insurance\s+on\s+(?:vessels|cargoes))$", label)
            )
            if cur_is_heterogeneous and not is_regional_dollar_agg:
                continue

            toks = _extract_numeric_tokens_strict(tail)
            vals = [v for _, v in toks]
            raws = [t for t, _ in toks]
            if not is_regional_dollar_agg and cur_table_num is None and not page_has_months and "class" not in label.lower():
                # Skip unlabeled summary rows that mix vessels/tonnage/crew
                continue
            if is_regional_dollar_agg and len(vals) >= 4 and max(vals) < 1000:
                continue

            # Check for OCR alphanumeric corruption inside the numeric row (e.g. '33ft', 'lfi', 'I2S', '32&')
            corrupt_cells = [
                tok for tok in re.split(r"\s+", tail)
                if tok and not re.match(r"^[.\-—_:,|*]+$", tok)
                and parse_strict_int(tok) is None
                and re.search(r"[0-9]", tok)
            ]
            max_bound = 200_000_000 if is_regional_dollar_agg else 500_000
            if len(vals) >= 3 and vals[-1] >= 2 and vals[-1] <= max_bound:
                chk = check_horizontal_sum(vals[:-1], vals[-1], raws)
                if not chk["exact_match"] and corrupt_cells:
                    chk["diagnosis"] = "ocr_alphanumeric_corruption"
                chk.update(
                    {
                        "check_kind": "uslss_monthly_total_row_sum",
                        "volume_id": vid, "series": vol["series"], "country": vol["country"],
                        "pdf_page": pno, "printed_page": pg.get("printed_page"),
                        "in_pilot_100": pno in pilot_pages,
                        "table_label": cur_table,
                        "column_label": label[:40],
                        "raw_evidence": clean[:180],
                    }
                )
                checks.append(chk)
            elif len(vals) >= 2 and corrupt_cells:
                # Anti-survivorship: record Total row where printed total itself was corrupted (e.g. '33ft')
                checks.append(
                    {
                        "check_kind": "uslss_monthly_total_row_sum",
                        "n_components": len(vals),
                        "computed_sum": sum(vals),
                        "printed_total": 0,
                        "abs_diff": sum(vals),
                        "rel_error": 1.0,
                        "exact_match": False,
                        "within_1pct": False,
                        "diagnosis": "ocr_alphanumeric_corruption",
                        "volume_id": vid, "series": vol["series"], "country": vol["country"],
                        "pdf_page": pno, "printed_page": pg.get("printed_page"),
                        "in_pilot_100": pno in pilot_pages,
                        "table_label": cur_table,
                        "column_label": label[:40],
                        "raw_evidence": clean[:180],
                    }
                )
    return checks


def _make_uk_bot_row(
    vid: str,
    pno: int,
    printed_page: str | None,
    table_kind: str,
    year: int | None,
    raw_ocr_line: str,
    **metrics: int | None,
) -> dict[str, Any]:
    """Build a non-overloaded UK Board of Trade annual series row with table-specific columns (fixes B5)."""
    row: dict[str, Any] = {
        "source_volume_id": vid,
        "pdf_page": pno,
        "printed_page": printed_page,
        "table_kind": table_kind,
        "year": year,
        # Fleet & vessels-totally-lost columns (None for tonnage entered/cleared & lives lost)
        "sailing_vessels": None,
        "sailing_tons": None,
        "steam_vessels": None,
        "steam_tons": None,
        "total_vessels": None,
        "total_tons": None,
        "sailing_men": None,
        "steam_men": None,
        "total_men": None,
        # Shipping tonnage entered & cleared columns
        "entered_british_tons": None,
        "entered_foreign_tons": None,
        "entered_total_tons": None,
        "cleared_british_tons": None,
        "cleared_foreign_tons": None,
        "cleared_total_tons": None,
        "total_british_tons": None,
        "total_foreign_tons": None,
        "total_entered_cleared_tons": None,
        # Lives lost at sea columns
        "sailing_crew_lost": None,
        "sailing_passengers_lost": None,
        "sailing_lives_lost": None,
        "steam_crew_lost": None,
        "steam_passengers_lost": None,
        "steam_lives_lost": None,
        "total_crew_lost": None,
        "total_passengers_lost": None,
        "total_lives_lost": None,
        "raw_ocr_line": raw_ocr_line[:220],
    }
    row.update(metrics)
    return row


def extract_uk_bot_statistical_tables(
    pages: list[dict[str, Any]],
    vol: dict[str, Any],
    pilot_pages: set[int],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract UK Board of Trade Statistical Abstract Wrecks (No. 121/122) & Shipping Traffic tables + arithmetic checks."""
    series_rows: list[dict[str, Any]] = []
    checks: list[dict[str, Any]] = []
    vid = vol["volume_id"]

    for pg in pages:
        pno = int(pg["pdf_page"])
        txt = pg["text"]
        low = txt.lower()
        is_wrecks_page = ("totally lost" in low and "sailing" in low and "steam" in low) or ("passengers" in low and "crew" in low and "wrecks" in low)
        is_shipping_page = ("entered" in low and "cleared" in low and "british" in low and "foreign" in low and "tons" in low)
        is_fleet_page = (
            ("sailing" in low and "steam" in low and "employed" in low and "tons" in low)
            and ("home" in low or "foreign" in low or "trades" in low)
            and not is_wrecks_page
        )
        if not (is_wrecks_page or is_shipping_page or is_fleet_page):
            continue

        section = (
            "bot_wrecks_vessels_lost" if "totally lost" in low
            else ("bot_wrecks_lives_lost" if "passengers" in low and "crew" in low
                  else ("bot_shipping_tonnage" if is_shipping_page else "bot_registered_fleet_employed"))
        )
        for ln in txt.splitlines():
            clean = re.sub(r"\s*\|\s*", " ", ln).strip()
            # Match rows starting or ending with a 4-digit year 1854-1914
            m_yr_start = re.match(r"^(18[5-9]\d|19[01]\d)[}\])]?\b(.*)$", clean)
            m_yr_end = re.search(r"^(.*)\b(18[5-9]\d|19[01]\d)\s*[}|)\]]*$", clean)
            yr: int | None = None
            if m_yr_start:
                yr = int(m_yr_start.group(1))
                body = m_yr_start.group(2)
            elif m_yr_end and not re.search(r"(?i)\b(?:to|from|years?|table|no\.)\b", clean):
                yr = int(m_yr_end.group(2))
                body = m_yr_end.group(1)
            elif section == "bot_registered_fleet_employed":
                # Facing-page continuation tables (e.g. UK Statistical Abstract 1875-1891 p. 623) omit year on right page
                body = clean
            else:
                continue

            toks = _extract_numeric_tokens_strict(body)
            vals = [v for _, v in toks]
            raws = [t for t, _ in toks]

            if section == "bot_wrecks_vessels_lost" and len(vals) == 5:
                # Anti-survivorship check: record OCR corruption when 1 of 6 cells has non-numeric garbage (e.g. 156,15&, 10/,038)
                corrupt_toks = re.findall(r"\b\d+[A-Za-z&/.,]+\d*\b", body)
                if corrupt_toks:
                    checks.append(
                        {
                            "check_kind": "identity:sailing_plus_steam_tons",
                            "n_components": 2,
                            "computed_sum": 0,
                            "printed_total": vals[-1],
                            "abs_diff": vals[-1],
                            "rel_error": 1.0,
                            "exact_match": False,
                            "within_1pct": False,
                            "diagnosis": "ocr_alphanumeric_corruption",
                            "volume_id": vid, "series": vol["series"], "country": vol["country"],
                            "pdf_page": pno, "printed_page": pg.get("printed_page"),
                            "in_pilot_100": pno in pilot_pages,
                            "table_label": f"BoT_Wrecks_TotallyLost_{yr}",
                            "column_label": "sailing_plus_steam_tons",
                            "raw_evidence": clean[:180],
                        }
                    )
            if section == "bot_wrecks_vessels_lost" and len(vals) == 6:
                # Sailing_V, Sailing_Tons, Steam_V, Steam_Tons, Total_V, Total_Tons
                sv, st, stv, stt, tv, tt = vals
                series_rows.append(
                    _make_uk_bot_row(
                        vid, pno, pg.get("printed_page"), "uk_bot_vessels_totally_lost", yr, clean,
                        sailing_vessels=sv, sailing_tons=st,
                        steam_vessels=stv, steam_tons=stt,
                        total_vessels=tv, total_tons=tt,
                    )
                )
                for lbl, parts, tot, rtoks in [
                    ("sailing_plus_steam_vessels", [sv, stv], tv, [raws[0], raws[2], raws[4]]),
                    ("sailing_plus_steam_tons", [st, stt], tt, [raws[1], raws[3], raws[5]]),
                ]:
                    chk = check_accounting_identity(lbl, parts, tot, rtoks)
                    chk.update(
                        {
                            "volume_id": vid, "series": vol["series"], "country": vol["country"],
                            "pdf_page": pno, "printed_page": pg.get("printed_page"),
                            "in_pilot_100": pno in pilot_pages,
                            "table_label": f"BoT_Wrecks_TotallyLost_{yr}", "column_label": lbl,
                            "raw_evidence": clean[:180],
                        }
                    )
                    checks.append(chk)
            elif section == "bot_wrecks_lives_lost" and len(vals) == 9:
                # Sail(crew, pass, tot), Steam(crew, pass, tot), All(crew, pass, tot)
                sc, sp, stot, stc, stp, sttot, tc, tp, ttot = vals
                series_rows.append(
                    _make_uk_bot_row(
                        vid, pno, pg.get("printed_page"), "uk_bot_lives_lost_at_sea", yr, clean,
                        sailing_crew_lost=sc, sailing_passengers_lost=sp, sailing_lives_lost=stot,
                        steam_crew_lost=stc, steam_passengers_lost=stp, steam_lives_lost=sttot,
                        total_crew_lost=tc, total_passengers_lost=tp, total_lives_lost=ttot,
                    )
                )
                for lbl, parts, tot in [
                    ("sailing_crew_plus_pass", [sc, sp], stot),
                    ("steam_crew_plus_pass", [stc, stp], sttot),
                    ("total_crew_plus_pass", [tc, tp], ttot),
                    ("sailing_plus_steam_lives", [stot, sttot], ttot),
                ]:
                    chk = check_accounting_identity(lbl, parts, tot, raws)
                    chk.update(
                        {
                            "volume_id": vid, "series": vol["series"], "country": vol["country"],
                            "pdf_page": pno, "printed_page": pg.get("printed_page"),
                            "in_pilot_100": pno in pilot_pages,
                            "table_label": f"BoT_LivesLost_{yr}", "column_label": lbl,
                            "raw_evidence": clean[:180],
                        }
                    )
                    checks.append(chk)
            elif section == "bot_shipping_tonnage" and len(vals) == 9:
                # Entered(Brit, For, Tot), Cleared(Brit, For, Tot), Total(Brit, For, Tot)
                eb, ef, et, cb, cf, ct, tb, tf, tt = vals
                if min(et, ct, tt) < 10000:
                    continue
                series_rows.append(
                    _make_uk_bot_row(
                        vid, pno, pg.get("printed_page"), "uk_bot_shipping_tonnage_entered_cleared", yr, clean,
                        entered_british_tons=eb, entered_foreign_tons=ef, entered_total_tons=et,
                        cleared_british_tons=cb, cleared_foreign_tons=cf, cleared_total_tons=ct,
                        total_british_tons=tb, total_foreign_tons=tf, total_entered_cleared_tons=tt,
                    )
                )
                for lbl, parts, tot in [
                    ("entered_brit_plus_for", [eb, ef], et),
                    ("cleared_brit_plus_for", [cb, cf], ct),
                    ("entered_plus_cleared_total", [et, ct], tt),
                ]:
                    chk = check_accounting_identity(lbl, parts, tot, raws)
                    chk.update(
                        {
                            "volume_id": vid, "series": vol["series"], "country": vol["country"],
                            "pdf_page": pno, "printed_page": pg.get("printed_page"),
                            "in_pilot_100": pno in pilot_pages,
                            "table_label": f"BoT_ShippingTonnage_{yr}", "column_label": lbl,
                            "raw_evidence": clean[:180],
                        }
                    )
                    checks.append(chk)
            elif section == "bot_registered_fleet_employed":
                # 9-column table: Sail(V, Tons, Men), Steam(V, Tons, Men), Total(V, Tons, Men)
                # Strip official footnote asterisk '*' ONLY at start of numeric cells when auditing clean vessels/tons
                body_fn = re.sub(r"(?:^|\s)\*(\d)", r" \1", body)
                ftoks = _extract_numeric_tokens_strict(body_fn)
                fvals = [v for _, v in ftoks]
                fraws = [t for t, _ in ftoks]
                if len(fvals) == 9:
                    sv, st, sm, stv, stt, stm, tv, tt, tm = fvals
                    if min(st, tt) < 50000 or min(sv, tv) < 100:
                        continue
                    if yr is not None:
                        series_rows.append(
                            _make_uk_bot_row(
                                vid, pno, pg.get("printed_page"), "uk_bot_registered_fleet_employed", yr, clean,
                                sailing_vessels=sv, sailing_tons=st, sailing_men=sm,
                                steam_vessels=stv, steam_tons=stt, steam_men=stm,
                                total_vessels=tv, total_tons=tt, total_men=tm,
                            )
                        )
                    for lbl, parts, tot, rtoks in [
                        ("fleet_sailing_plus_steam_vessels", [sv, stv], tv, [fraws[0], fraws[3], fraws[6]]),
                        ("fleet_sailing_plus_steam_tons", [st, stt], tt, [fraws[1], fraws[4], fraws[7]]),
                        ("fleet_sailing_plus_steam_men", [sm, stm], tm, [fraws[2], fraws[5], fraws[8]]),
                    ]:
                        chk = check_accounting_identity(lbl, parts, tot, rtoks)
                        chk.update(
                            {
                                "volume_id": vid, "series": vol["series"], "country": vol["country"],
                                "pdf_page": pno, "printed_page": pg.get("printed_page"),
                                "in_pilot_100": pno in pilot_pages,
                                "table_label": f"BoT_RegisteredFleet_{yr or 'facing'}", "column_label": lbl,
                                "raw_evidence": clean[:180],
                            }
                        )
                        checks.append(chk)
    return series_rows, checks


def extract_ireland_canada_india_casualties(
    pages: list[dict[str, Any]],
    vol: dict[str, Any],
    pilot_pages: set[int],
) -> list[dict[str, Any]]:
    """Extract vessel-level casualty rows from UK/Ireland BoT Return, Canada Marine & Fisheries, and India Waters Returns."""
    rows: list[dict[str, Any]] = []
    vid = vol["volume_id"]
    series = vol["series"]
    m_fy = re.search(r"(18\d{2}|190\d)", vol["target_year"])
    default_yr = int(m_fy.group(1)) if m_fy else 1880
    cur_year = default_yr

    if series == "uk_bot_parliamentary_wrecks":
        # op1249491-1001 Ireland 1864-66
        for pg in pages:
            pno = int(pg["pdf_page"])
            for ln in pg["text"].splitlines():
                clean = re.sub(r"\s*\|\s*", " | ", ln).strip()
                m_yr = re.match(r"^(1\s*8\s*6\s*[456])\s*:", clean)
                if m_yr:
                    cur_year = int(re.sub(r"\s+", "", m_yr.group(1)))
                    continue
                m_d = re.search(r"\b(\d{1,2})\s+(Jan|Feb|Mar|March|Apr|May|June|July|Aug|Sept|Oct|Nov|Dec|Deo)\.?\s*[-•.]?\s*(.+)$", clean, re.I)
                if not m_d:
                    continue
                day = int(m_d.group(1))
                mon_k = m_d.group(2).lower().replace("deo", "dec")
                mon = MONTH_MAP.get(mon_k[:3])
                prefix = clean[: m_d.start()].strip(" |-")
                place_tail = m_d.group(3).strip(" |-")
                place = place_tail.split("|")[0].strip(" -.,")
                vessel = prefix.split("|")[0].strip(" -.*")
                if len(vessel) >= 3 and mon:
                    m_cause_ie = RE_CAUSE_EXTRACT.search(clean)
                    rows.append(
                        {
                            "source_volume_id": vid, "series": series, "country": "IE",
                            "record_type": "uk_bot_ireland_parliamentary_return",
                            "pdf_page": pno, "printed_page": pg.get("printed_page"),
                            "ocr_source": pg["ocr_source"], "in_pilot_100": pno in pilot_pages,
                            "event_year": cur_year, "event_month": mon, "event_day": day if 1 <= day <= 31 else None,
                            "date_raw": f"{day} {m_d.group(2)} {cur_year}",
                            "location_or_station": place[:120], "state_or_district": "Ireland",
                            "vessel_name": vessel[:70], "vessel_rig": None, "tonnage": None,
                            "cause_or_nature": m_cause_ie.group(1).lower() if m_cause_ie else None,
                            "weather_fog_wind": None, "fog_flag": False,
                            "time_or_darkness": None, "night_or_day_flag": "unknown",
                            "lives_lost": None, "property_loss": None,
                            "raw_ocr_line": clean[:240],
                        }
                    )
        return rows

    if series == "uk_rnli_lifeboat_wreck_register":
        # Dedicated parser for the official UK 1852-1855 Register of Shipwrecks printed in
        # The Life-Boat (right-hand pages carry Cause, Wind Force Beaufort 0-12, Wind Direction,
        # Exact Coastal Site, and Lives/Remarks).
        re_rnli_cause = re.compile(
            r"(?i)^(total\s+wreck|tot[fi]l\s+wreck|stranded|stnnded|stnded|stnoded|straode\w*|foundered|f'?tandered|fcandered|collision|colli\w*|sunk|sank|soak|ashore|abandoned|ahaadoaed|dismasted|leaky|burnt|fire)\b"
        )
        re_wind_dir = re.compile(r"\b([NSEW](?:\.?[NSEW]\.?){0,2}(?:\s*by\s*[NSEW])?)\b")
        cur_yr_uk = 1852
        for pg in pages:
            pno = int(pg["pdf_page"])
            txt = pg["text"]
            low = txt.lower()
            m_yr = re.search(r"year\s+(185[0-6])", low)
            if m_yr:
                cur_yr_uk = int(m_yr.group(1))
            if not (("seas of the united kingdom" in low or "seas op the united kingdom" in low) and ("foree" in low or "force" in low or "site of wreck" in low or "remarks" in low or "stranded" in low)):
                continue
            for ln in txt.splitlines():
                clean = re.sub(r"\s*\|\s*", " | ", ln).strip(" .,^'")
                if len(clean) < 15:
                    continue
                m_c = re_rnli_cause.match(clean)
                if not m_c:
                    continue
                raw_c = m_c.group(1).lower()
                if "strand" in raw_c or "stnn" in raw_c or "stnd" in raw_c or "stno" in raw_c or "strao" in raw_c or "ashore" in raw_c:
                    norm_c = "stranded"
                elif "total" in raw_c or "tot" in raw_c:
                    norm_c = "total_wreck"
                elif "found" in raw_c or "tander" in raw_c or "cander" in raw_c:
                    norm_c = "foundered"
                elif "colli" in raw_c:
                    norm_c = "collision"
                elif "aband" in raw_c or "ahaad" in raw_c:
                    norm_c = "abandoned"
                elif "sunk" in raw_c or "sank" in raw_c or "soak" in raw_c:
                    norm_c = "sunk"
                else:
                    norm_c = raw_c

                segs = [s.strip(" .;-") for s in clean.split("|") if s.strip(" .;-")]
                if len(segs) < 2:
                    continue
                site_seg = segs[-1]
                # Extract first sentence/clause as site name (before "; " or ". Got" / ". Much" / ". Drove" / ". Sunk")
                site_clean = re.split(r"[;.]\s*(?:Got|Much|Drove|Sunk|Broken|Crew|Contact|Filled|Total|Discharged|Damaged|43|master|abandoned)", site_seg, maxsplit=1, flags=re.I)[0].strip(" .,-")
                # Check middle segments for Beaufort wind force & direction
                wx_parts = []
                for mid in segs[1:-1]:
                    if re.match(r"^\d{1,2}$", mid) and 0 <= int(mid) <= 12:
                        wx_parts.append(f"wind_force_{mid}")
                    elif re_wind_dir.search(mid):
                        wx_parts.append(f"wind_{mid}")
                if not wx_parts and re.search(r"\b(\d{1,2})\s+([NSEW][.NSEW]{1,5})\b", " ".join(segs[1:-1])):
                    m_w = re.search(r"\b(\d{1,2})\s+([NSEW][.NSEW]{1,5})\b", " ".join(segs[1:-1]))
                    if m_w:
                        wx_parts.append(f"wind_force_{m_w.group(1)}_{m_w.group(2)}")

                if len(site_clean) < 4 or site_clean.lower() in ("total wreck", "sunk"):
                    continue
                rows.append(
                    {
                        "source_volume_id": vid, "series": series, "country": "UK",
                        "record_type": "uk_1852_rnli_wreck_register",
                        "pdf_page": pno, "printed_page": pg.get("printed_page"),
                        "ocr_source": pg["ocr_source"], "in_pilot_100": pno in pilot_pages,
                        "event_year": cur_yr_uk, "event_month": None, "event_day": None,
                        "date_raw": str(cur_yr_uk),
                        "location_or_station": site_clean[:120], "state_or_district": None,
                        "printed_lat_wgs84": None, "printed_lon_wgs84": None,
                        "vessel_name": None, "vessel_rig": None, "tonnage": None,
                        "cause_or_nature": norm_c,
                        "weather_fog_wind": "; ".join(wx_parts) if wx_parts else None,
                        "fog_flag": bool(RE_FOG_FLAG.search(clean)),
                        "time_or_darkness": None, "night_or_day_flag": "unknown",
                        "lives_lost": None, "property_loss": None,
                        "raw_ocr_line": clean[:240],
                    }
                )
        return rows

    if series == "india_wrecks_casualties":
        # Dedicated parser for Government of India Return of Wrecks & Casualties (1878-1883):
        # Right-hand pages explicitly tabulate: Daylight vs Darkness (with "Do."), Position/Lat-Lon,
        # General Locality, Nature & Cause (Stranding/Foundering/Collision/Fire), Lives lost.
        re_india_loc = re.compile(
            r"(?i)\b(Hooghly\s+River|Sandheads|Malabar\s+Coast|Coromandel\s+Coast|Burma\s+Coast|Sind\s+Coast|Ceylon\s+Coast|Orissa\s+Coast|Konkan\s+Coast|Kattywar\s+Coast|Kathiawar\s+Coast|Cutch\s+Coast|Gulf\s+of\s+Cambay|Gulf\s+of\s+Man[aá]r|Gulf\s+of\s+Cutch|Bay\s+of\s+Bengal|Arabian\s+Sea|Calcutta|Bombay|Madras|Karachi|Rangoon|Chittagong|Calicut|Trincomalee|Colombo|Galle|Aden|False\s+Point|Saugor\s+Island|Moulmein|Akyab|Bassein|Cocanada|Masulipatam|Negapatam|Tuticorin|Cochin|Mangalore|Karwar|Surat|Broach|Porbandar|Mandvi)\b"
        )
        re_india_latlon = re.compile(
            r"(?i)lat(?:itude)?\.?\s*(\d{1,2})\s*[°ºo]?\s*(\d{1,2})\s*['’′]?\s*([NS])?[^0-9]{1,25}long(?:itude)?\.?\s*(\d{2,3})\s*[°ºo]?\s*(\d{1,2})\s*['’′]?\s*([EW])?"
        )
        cur_yr_in = default_yr
        for pg in pages:
            pno = int(pg["pdf_page"])
            txt = pg["text"]
            low = txt.lower()
            m_hy = re.search(r"during\s+the\s+year\s+(18[78]\d)", low)
            if m_hy:
                cur_yr_in = int(m_hy.group(1))
            if not (("daylight" in low and "darkness" in low) or ("nature of disaster" in low and "general locality" in low)):
                continue
            last_light: str | None = None
            lines = txt.splitlines()
            for idx_ln, ln in enumerate(lines):
                clean = re.sub(r"\s*\|\s*", " | ", ln).strip()
                if len(clean) < 16 or re.match(r"(?i)^(?:during\s+the\s+year|whether\s+w|occurred\s+at|daylight\s+or)", clean) or "position of wreck" in clean.lower():
                    continue
                # Check if row starts a new disaster entry (has cause OR daylight/darkness OR explicit lat/lon)
                m_day = re.match(r"(?i)^(daylight|darkn[eé]ss|do\.?|not\s+reported|not\s+stated|unknown)(?=\s|\||\.|$)", clean)
                m_cause = RE_TABULAR_CAUSE.search(clean)
                m_ll_coord = re_india_latlon.search(clean)
                if not (m_day or (m_cause and "|" in clean) or m_ll_coord):
                    continue
                # Grab 1-2 continuation lines for multi-line wrapped India cells
                block = clean
                for off in (1, 2):
                    if idx_ln + off < len(lines):
                        nxt = re.sub(r"\s*\|\s*", " | ", lines[idx_ln + off]).strip()
                        if nxt and not re.match(r"(?i)^(daylight|darkn[eé]ss|do\.?|not\s+reported)(?=\s|\||\.|$)", nxt) and not RE_TABULAR_CAUSE.search(nxt):
                            block += " " + nxt
                        else:
                            break
                # Determine daylight vs darkness (propagating Do. strictly within the page)
                time_raw = None
                nd_flag = "unknown"
                if m_day:
                    tok = m_day.group(1).lower()
                    if tok.startswith("day"):
                        last_light = "day"
                        time_raw = "Daylight"
                        nd_flag = "day"
                    elif tok.startswith("dark"):
                        last_light = "night"
                        time_raw = "Darkness"
                        nd_flag = "night"
                    elif tok.startswith("do") and last_light in ("day", "night"):
                        time_raw = f"Do. ({'Daylight' if last_light == 'day' else 'Darkness'})"
                        nd_flag = last_light
                    else:
                        last_light = None
                        time_raw = m_day.group(1)

                m_c_blk = RE_TABULAR_CAUSE.search(block)
                m_wx_blk = RE_WEATHER_EXTRACT.search(block)
                m_loc_blk = re_india_loc.search(block)
                m_ll_blk = re_india_latlon.search(block)
                plat_in, plon_in = None, None
                if m_ll_blk:
                    deg_la, min_la, h_la = int(m_ll_blk.group(1)), int(m_ll_blk.group(2)), (m_ll_blk.group(3) or "N").upper()
                    deg_lo, min_lo, h_lo = int(m_ll_blk.group(4)), int(m_ll_blk.group(5)), (m_ll_blk.group(6) or "E").upper()
                    if min_la < 60 and min_lo < 60 and 0 <= deg_la <= 30 and 50 <= deg_lo <= 105:
                        plat_in = round((deg_la + min_la / 60.0) * (-1 if h_la == "S" else 1), 6)
                        plon_in = round((deg_lo + min_lo / 60.0) * (-1 if h_lo == "W" else 1), 6)
                loc = m_loc_blk.group(1).strip() if m_loc_blk else None
                if not loc:
                    segs = [s.strip(" .") for s in clean.split("|") if s.strip(" .")]
                    if len(segs) >= 3:
                        loc = segs[2][:100]

                lives_lost = None
                if re.search(r"(?i)\b(?:none\s+lost|no\s+lives?\s+lost|all\s+saved)\b", block):
                    lives_lost = 0
                else:
                    m_lv = re.search(r"(?i)\b(\d{1,3})\s+(?:lost|drowned|lives\s+lost)\b", block)
                    if m_lv:
                        lives_lost = int(m_lv.group(1))

                if not (m_c_blk or loc or nd_flag in ("day", "night") or plat_in is not None):
                    continue
                rows.append(
                    {
                        "source_volume_id": vid, "series": series, "country": "IN",
                        "record_type": "india_waters_casualty_register",
                        "pdf_page": pno, "printed_page": pg.get("printed_page"),
                        "ocr_source": pg["ocr_source"], "in_pilot_100": pno in pilot_pages,
                        "event_year": cur_yr_in, "event_month": None, "event_day": None,
                        "date_raw": str(cur_yr_in),
                        "location_or_station": loc, "state_or_district": None,
                        "printed_lat_wgs84": plat_in, "printed_lon_wgs84": plon_in,
                        "vessel_name": None, "vessel_rig": None, "tonnage": None,
                        "cause_or_nature": m_c_blk.group(1).lower() if m_c_blk else None,
                        "weather_fog_wind": m_wx_blk.group(1).lower() if m_wx_blk else ("stress of weather" if "stress of weather" in block.lower() else None),
                        "fog_flag": bool(RE_FOG_FLAG.search(block)),
                        "time_or_darkness": time_raw,
                        "night_or_day_flag": nd_flag,
                        "lives_lost": lives_lost, "property_loss": None,
                        "raw_ocr_line": block[:240],
                    }
                )
        return rows

    # Canada Marine & Fisheries Wrecks & Casualties
    in_wreck_section = False
    for pg in pages:
        pno = int(pg["pdf_page"])
        txt = pg["text"]
        low = txt.lower()
        if series == "canada_marine_fisheries":
            if any(k in low for k in ("steam vessels inspected", "boilers and machinery", "steamboat inspection")):
                in_wreck_section = False
                continue
            if any(k in low for k in ("statement of wrecks and casualties", "wrecks and casualties", "list of casualties")):
                in_wreck_section = True
            elif any(k in low for k in ("appendix no.", "meteorological service", "list of lights")) and "wreck" not in low:
                in_wreck_section = False
            if not in_wreck_section:
                continue

        for ln in txt.splitlines():
            clean = re.sub(r"\s*\|\s*", " | ", ln).strip()
            if len(clean) < 18:
                continue
            # Match date patterns like "Oct. 14, 1899", "14th Oct. 1878", "July 3"
            m_d1 = re.search(r"\b(Jan|Feb|Mar|Apr|May|June|July|Aug|Sept?|Oct|Nov|Dec)\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:[,\s]+(18\d{2}|190\d))?\b", clean, re.I)
            m_d2 = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(Jan|Feb|Mar|Apr|May|June|July|Aug|Sept?|Oct|Nov|Dec)\.?(?:[,\s]+(18\d{2}|190\d))?\b", clean, re.I)
            if not (m_d1 or m_d2):
                continue
            if m_d1:
                mon = MONTH_MAP.get(m_d1.group(1).lower()[:3])
                day = int(m_d1.group(2))
                yr = int(m_d1.group(3)) if m_d1.group(3) else cur_year
            else:
                day = int(m_d2.group(1))
                mon = MONTH_MAP.get(m_d2.group(2).lower()[:3])
                yr = int(m_d2.group(3)) if m_d2.group(3) else cur_year
            if not mon or not (1 <= day <= 31):
                continue

            m_cause = RE_CAUSE_EXTRACT.search(clean)
            m_rig = RE_RIG.search(clean)
            m_wx = RE_WEATHER_EXTRACT.search(clean)
            m_tm = RE_TIME_EXTRACT.search(clean)
            if not (m_cause or m_rig or "|" in clean):
                continue

            segs = [s.strip(" .") for s in clean.split("|") if s.strip(" .")]
            vessel_name = segs[0][:65] if segs else None
            # Find segment looking like a place/coast/port/river
            loc = None
            for sg in segs[1:]:
                if re.search(r"(?i)\b(?:cape|point|island|bay|harbour|harbor|river|strait|bank|shoal|reef|rock|bar|channel|off\s+|near\s+|n\.?\s*s\.?|n\.?\s*b\.?|p\.?\s*e\.?\s*i\.?|que|ont|b\.?\s*c\.?|sandheads|hooghly|calcutta|bombay|madras|karachi|rangoon|chittagong|false\s+point|saugor|aden|ceylon|galle|colombo|coromandel|malabar|orissa|bengal)\b", sg):
                    loc = sg[:120]
                    break
            if not loc and len(segs) >= 3:
                loc = segs[2][:120]

            # Tonnage candidate (between 10 and 12000)
            ton = None
            for _, v in _extract_numeric_tokens_strict(clean):
                if 15 <= v <= 12000 and v not in (yr, day):
                    ton = v
                    break

            rows.append(
                {
                    "source_volume_id": vid, "series": series, "country": vol["country"],
                    "record_type": f"{series}_casualty_row",
                    "pdf_page": pno, "printed_page": pg.get("printed_page"),
                    "ocr_source": pg["ocr_source"], "in_pilot_100": pno in pilot_pages,
                    "event_year": yr, "event_month": mon, "event_day": day,
                    "date_raw": f"{yr}-{mon:02d}-{day:02d}",
                    "location_or_station": loc, "state_or_district": None,
                    "vessel_name": vessel_name, "vessel_rig": m_rig.group(1) if m_rig else None,
                    "tonnage": ton,
                    "cause_or_nature": m_cause.group(1).lower() if m_cause else None,
                    "weather_fog_wind": m_wx.group(1).lower() if m_wx else None,
                    "fog_flag": bool(RE_FOG_FLAG.search(clean)),
                    "time_or_darkness": m_tm.group(1) if m_tm else None,
                    "night_or_day_flag": classify_night_day(m_tm.group(1) if m_tm else None),
                    "lives_lost": None, "property_loss": None,
                    "raw_ocr_line": clean[:240],
                }
            )
    return rows


def extract_uslhb_light_changes(
    pages: list[dict[str, Any]],
    vol: dict[str, Any],
    pilot_pages: set[int],
) -> list[dict[str, Any]]:
    """Extract day-level 'NEW LIGHTS ESTABLISHED' and 'CHANGES IN LIGHTS' events from US Light-House Board reports."""
    rows: list[dict[str, Any]] = []
    vid = vol["volume_id"]
    in_section = False
    section_kind = ""
    re_entry = re.compile(
        r"^([A-Z][A-Za-z0-9'().,\s/-]{4,95}?(?:light-?station|beacon\s+light|range\s+(?:front|rear)?\s*(?:beacon\s+)?light|post\s+light|light-?vessel|light|buoy)[^—–-]{0,55}?)\s*[—–-]+\s*(.+)$",
        re.I,
    )
    for pg in pages[:90]:
        pno = int(pg["pdf_page"])
        txt = pg["text"]
        low = txt.lower()
        if "new lights established" in low or "lights established" in low:
            in_section = True
            section_kind = "new_light_established"
        elif "changes in lights" in low or "changes in characteristics" in low:
            in_section = True
            section_kind = "change_in_light"
        elif any(k in low for k in ("new works authorized", "appropriations", "first district.", "estimates for")):
            if in_section and "changes in lights" not in low:
                in_section = False
        if not in_section:
            continue

        lines = txt.splitlines()
        i = 0
        while i < len(lines):
            ln = re.sub(r"\s*\|\s*", " ", lines[i]).strip()
            # Join 1-2 wrapped continuation lines until period + year or next heading
            block = ln
            j = i + 1
            while j < len(lines) and j < i + 4:
                nxt = re.sub(r"\s*\|\s*", " ", lines[j]).strip()
                if not nxt or re.match(r"^(?:1\d{3}\.|REPORT\s+OF|CHANGES\s+IN|NEW\s+LIGHTS)", nxt, re.I):
                    break
                if re.search(r"(?:18\d{2}|190\d)\.\s*$", block):
                    break
                block += " " + nxt
                j += 1
            m = re_entry.match(block)
            if m and re.search(r"\b(18\d{2}|190\d)\b", m.group(2)):
                left = m.group(1).strip(" .,-")
                right = m.group(2).strip()
                parts = [p.strip(" .") for p in left.split(",") if p.strip(" .")]
                station = parts[0][:90] if parts else left[:90]
                # Reject wrapped sentence fragments starting with lowercase or generic verbs/prepositions (fixes B11)
                if (
                    len(station) < 4
                    or not station[0].isupper()
                    or re.match(r"(?i)^(?:changed|front\s+light\s+changed|rear\s+light\s+changed|light\s+changed|the\s+|a\s+|an\s+|to\s+|from\s+|on\s+|at\s+|in\s+|by\s+|for\s+|with\s+|table|report|changes|new\s+lights)", station)
                ):
                    i += 1
                    continue
                state_reg = parts[-1][:50] if len(parts) >= 2 else None
                m_f = RE_FRESNEL.search(right)
                fres_ord, opt_sys = normalize_fresnel_order(m_f.group(1) if m_f else None)
                m_ch = RE_LIGHT_CHAR.search(right)
                m_fog = RE_FOG_SIGNAL_TXT.search(block)
                yrs = [int(y) for y in re.findall(r"\b(18\d{2}|190\d)\b", right)]
                yr_ev = yrs[-1] if yrs else None
                rows.append(
                    {
                        "source_volume_id": vid,
                        "series": vol["series"],
                        "country": "US",
                        "target_year": vol["target_year"],
                        "pdf_page": pno,
                        "printed_page": pg.get("printed_page"),
                        "ocr_source": pg["ocr_source"],
                        "in_pilot_100": pno in pilot_pages,
                        "station_name": station,
                        "state_or_region": state_reg,
                        "raw_lat": None,
                        "raw_lon": None,
                        "prime_meridian": "greenwich",
                        "printed_lat_wgs84": None,
                        "printed_lon_wgs84": None,
                        "fresnel_order": fres_ord,
                        "optical_system": opt_sys,
                        "light_characteristic": m_ch.group(1) if m_ch else section_kind,
                        "focal_height_value": None,
                        "focal_height_unit": None,
                        "nominal_range_nm": None,
                        "year_established": yr_ev if section_kind == "new_light_established" else None,
                        "year_refitted_or_rebuilt": yr_ev if section_kind == "change_in_light" else None,
                        "fog_signal": m_fog.group(1) if m_fog else None,
                        "raw_ocr_line": block[:240],
                    }
                )
                i = j
            else:
                i += 1
    return rows


def extract_findlay_1861(
    pages: list[dict[str, Any]],
    vol: dict[str, Any],
    pilot_pages: set[int],
) -> list[dict[str, Any]]:
    """Extract global 1861 lighthouses from Findlay (cihm_47776): stacked DD MM.m Lat/Lon, Fresnel 1a-6b vs @ reflector, height, range, year."""
    rows: list[dict[str, Any]] = []
    vid = vol["volume_id"]
    re_lat_dm = re.compile(r"(?<![A-Za-z0-9$§£%])(\d{1,2})\s+([0-5]\d(?:\.\d)?)\b")
    re_lon_dm = re.compile(r"(?<![A-Za-z0-9$§£%])(\d{1,3})[.\s]+([0-5]\d(?:\.\d)?)\b")
    re_app = re.compile(r"\|\s*(@|la|lb|[1-6][ab]|[1-6]a|[1-6]b)\s*\|", re.I)

    # Known Southern/Eastern/Western regional headings in Findlay 1861 (handles OCR drift like "Lat. S" -> "Lat. 8" or "Lat. N")
    re_south_east = re.compile(
        r"(?i)\b(?:australia|victoria\s+and|new\s+[s8]\.?\s*wales|new\s+south\s+wales|tasmania|new\s+zealand|table\s+bay|cape\s+of\s+good\s+hope|south\s+coast\s*&\s*isles|cape\s+colony|simon.?s\s+bay|bass\s+strait)\b"
    )
    re_south_west = re.compile(
        r"(?i)\b(?:south\s+america|brazil|rio\s+de\s+plata|patagonia|falkland|chile|chili|peru|monte\s*video|buenos\s+ayres)\b"
    )
    re_north_east = re.compile(
        r"(?i)\b(?:red\s+sea|india|malabar\s+coast|str\.?\s*of\s+malacca|philippine|china|kamchatka|ceylon|syria|egypt|algeria|algieria)\b"
    )
    re_north_west = re.compile(
        r"(?i)\b(?:british\s+america|newfoundland|gulf\s+of\s+st|new\s+brunswick|nova\s+scotia|united\s+states|united\s+8tat|west\s+indies|north\s+america|california|ireland|england|scotland|tierra\s+firme)\b"
    )
    re_continuation_station = re.compile(
        r"(?i)^(?:name|one\s+|ono\s+|oue\s+|qone\s+|two\s+|three\s+|four\s+|\d+\s*,\s*(?:one|two|three)\s+|a\s+(?:br|fixed|rev|bright|red|green|white)\b|upp\.|low\.|fixed\s+|rev\.|flashing\s+|bright\s+|red\s+|green\s+|white\s+|lat\.|long\.|table|building|proposed|system|on\s+the|at\s+the|in\s+\d|\d+$)"
    )
    re_light_desc_station = re.compile(
        r"(?i)\b(?:fixed\s+(?:red|bright|white|green)|rev\.?\s*(?:br|lt|it|light)|br\.?\s*rev\.?\s*light|onefixedred)\b"
    )

    cur_region = "GLOBAL"
    lat_hemi = "N"
    lon_hemi = "W"
    for pg in pages[30:]:
        pno = int(pg["pdf_page"])
        if pg.get("detected_table_type") == "toc_or_index":
            break
        lines = pg["text"].splitlines()
        hdr_txt = " ".join(lines[:10])
        if "index to the lighthouses" in hdr_txt.lower():
            break

        # Determine page hemisphere from explicit headers (case-insensitive + OCR "Lat. 8." for "Lat. S.")
        # and authoritative regional headings (prevents OCR "Lat. N." on South America p150 from inverting Chile/Argentina!)
        if re_south_west.search(hdr_txt):
            lat_hemi, lon_hemi = "S", "W"
        elif re_south_east.search(hdr_txt) and not re_north_east.search(hdr_txt.split("LIGHTHOUSES")[0]):
            lat_hemi, lon_hemi = "S", "E"
        elif re_north_west.search(hdr_txt):
            lat_hemi = "N"
            lon_hemi = "E" if re.search(r"(?i)long\.?\s*e\b", hdr_txt) else "W"
        elif re_north_east.search(hdr_txt):
            lat_hemi, lon_hemi = "N", "E"
        else:
            if re.search(r"(?i)lat\.?\s*[s8]\.?\b", hdr_txt):
                lat_hemi = "S"
            elif re.search(r"(?i)lat\.?\s*n\.?\b", hdr_txt):
                lat_hemi = "N"
            if re.search(r"(?i)long\.?\s*e\.?\b", hdr_txt):
                lon_hemi = "E"
            elif re.search(r"(?i)long\.?\s*w\.?\b", hdr_txt):
                lon_hemi = "W"

        m_reg = re.search(r"\b([A-Z][A-Z0-9\s.,&]{3,35}?)\s*\|\s*LIGHTHOUSES", hdr_txt)
        if m_reg:
            cur_region = re.sub(r"^\d+\s+", "", m_reg.group(1)).strip(" .,")

        i = 0
        while i < len(lines):
            ln = lines[i]
            clean = re.sub(r"\s*\|\s*", " | ", ln).strip()
            # Update inline hemisphere when a mid-page regional subheading occurs (e.g. Philippines -> Australia on p117)
            if len(clean) <= 45 and "|" not in clean:
                if re_south_east.search(clean):
                    lat_hemi, lon_hemi = "S", "E"
                    cur_region = clean.strip(" .,")
                    i += 1
                    continue
                if re_south_west.search(clean):
                    lat_hemi, lon_hemi = "S", "W"
                    cur_region = clean.strip(" .,")
                    i += 1
                    continue
                if re_north_east.search(clean):
                    lat_hemi, lon_hemi = "N", "E"
                    cur_region = clean.strip(" .,")
                    i += 1
                    continue
                if re_north_west.search(clean):
                    lat_hemi = "N"
                    lon_hemi = "W"
                    cur_region = clean.strip(" .,")
                    i += 1
                    continue

            segs = [s.strip(" .[](){}") for s in clean.split("|") if s.strip(" .[](){}")]
            if len(segs) < 3:
                i += 1
                continue
            station = segs[0]
            # Reject light-characteristic continuation lines and pure-numeric/garbage prefixes
            if (
                len(station) < 3
                or len(re.sub(r"[^A-Za-z]", "", station)) < 3
                or re_continuation_station.match(station)
                or re_light_desc_station.search(station)
            ):
                i += 1
                continue
            m_la = re_lat_dm.search(segs[1])
            if not m_la:
                i += 1
                continue
            deg_la, min_la = int(m_la.group(1)), float(m_la.group(2))
            if deg_la > 75 or min_la >= 60:
                i += 1
                continue
            lat_wgs: float | None = round((deg_la + min_la / 60.0) * (-1 if lat_hemi == "S" else 1), 6)

            # Check next line for stacked longitude DD MM.m and optical details; consume i+1 so it is NEVER re-parsed as a phantom row (fixes B4)
            nxt = re.sub(r"\s*\|\s*", " | ", lines[i + 1]).strip() if i + 1 < len(lines) else ""
            lon_wgs = None
            raw_lon = None
            consumed_next = False
            nxt_segs = [s.strip(" .[](){}") for s in nxt.split("|") if s.strip(" .[](){}")]
            for cand_s in nxt_segs[:3]:
                m_lo = re_lon_dm.search(cand_s)
                if m_lo:
                    deg_lo, min_lo = int(m_lo.group(1)), float(m_lo.group(2))
                    if deg_lo <= 180 and min_lo < 60:
                        lon_wgs = round((deg_lo + min_lo / 60.0) * (-1 if lon_hemi == "W" else 1), 6)
                        raw_lon = cand_s
                        consumed_next = True
                        break
            if not consumed_next and nxt_segs and (re_continuation_station.match(nxt_segs[0]) or re_light_desc_station.search(nxt_segs[0])):
                consumed_next = True

            # Reject OCR-truncated single-digit latitude outliers outside known regional bands (do not emit bogus equatorial coords!)
            reg_up = cur_region.upper()
            lat_plausible = True
            if any(k in reg_up for k in ("ENGLAND", "SCOTLAND", "IRELAND", "WALES", "FRANCE", "BELGIUM", "HOLLAND", "NETHERLANDS", "GERMANY", "DENMARK", "NORWAY", "SWEDEN", "RUSSIA", "PRUSSIA", "WHITE SEA", "FINLAND", "BALTIC", "SPAIN", "PORTUGAL", "ITALY", "GREECE", "MEDITERRANEAN", "BRITISH AMERICA", "NOVA SCOTIA", "NEW BRUNSWICK", "NEWFOUNDLAND", "ST. LAWRENCE")):
                if lat_wgs is not None and lat_wgs < 34.0:
                    lat_plausible = False
            elif any(k in reg_up for k in ("UNITED STATES", "UNITED 8TAT", "NORTH AMERICA", "CALIFORNIA")):
                if lat_wgs is not None and lat_wgs < 23.0:
                    lat_plausible = False
            elif any(k in reg_up for k in ("AUSTRALIA", "VICTORIA", "BASS STRAIT", "TASMANIA", "NEW ZEALAND", "TABLE BAY", "SIMON")):
                if lat_wgs is not None and lat_wgs > -10.0:
                    lat_plausible = False
            elif "CHINA" in reg_up:
                if lat_wgs is not None and not (15.0 <= lat_wgs <= 45.0):
                    lat_plausible = False
            if not lat_plausible:
                lat_wgs, lon_wgs = None, None

            ctx = clean + (" " + nxt if consumed_next else "")
            fres_order, opt_sys = None, None
            m_ap = re_app.search(ctx)
            if m_ap:
                code = m_ap.group(1).lower().replace("la", "1a").replace("lb", "1b")
                if code == "@":
                    fres_order, opt_sys = "reflector_catoptric", "catoptric_reflector"
                elif code[0] in "123456":
                    ord_map = {"1": "1st", "2": "2nd", "3": "3rd", "4": "4th", "5": "5th", "6": "6th"}
                    fres_order, opt_sys = ord_map[code[0]], "fresnel_dioptric"

            yrs = sorted({int(y) for y in re.findall(r"\b(1[678]\d{2})\b", ctx) if 1600 <= int(y) <= 1862})
            tail_nums = [v for _, v in _extract_numeric_tokens_strict(" ".join(segs[2:])) if v <= 600 and v not in yrs]
            focal_ft = tail_nums[0] if len(tail_nums) >= 2 and 10 <= tail_nums[0] <= 600 else None
            range_nm = float(tail_nums[1]) if len(tail_nums) >= 2 and 1 <= tail_nums[1] <= 35 else None
            m_ch = RE_LIGHT_CHAR.search(ctx)

            rows.append(
                {
                    "source_volume_id": vid,
                    "series": vol["series"],
                    "country": "GLOBAL",
                    "target_year": vol["target_year"],
                    "pdf_page": pno,
                    "printed_page": pg.get("printed_page"),
                    "ocr_source": pg["ocr_source"],
                    "in_pilot_100": pno in pilot_pages,
                    "station_name": station[:90],
                    "state_or_region": cur_region,
                    "raw_lat": segs[1][:25],
                    "raw_lon": raw_lon[:25] if raw_lon else None,
                    "prime_meridian": "greenwich",
                    "printed_lat_wgs84": lat_wgs,
                    "printed_lon_wgs84": lon_wgs,
                    "fresnel_order": fres_order,
                    "optical_system": opt_sys,
                    "light_characteristic": m_ch.group(1) if m_ch else None,
                    "focal_height_value": focal_ft,
                    "focal_height_unit": "ft" if focal_ft is not None else None,
                    "nominal_range_nm": range_nm,
                    "year_established": yrs[0] if yrs else None,
                    "year_refitted_or_rebuilt": yrs[1] if len(yrs) >= 2 else None,
                    "fog_signal": None,
                    "raw_ocr_line": (f"{clean} // {nxt}" if consumed_next else clean)[:240],
                }
            )
            i += 2 if consumed_next else 1
    return rows


def extract_france_enpc_phares(
    pages: list[dict[str, Any]],
    vol: dict[str, Any],
    pilot_pages: set[int],
) -> list[dict[str, Any]]:
    """Extract multi-line French ENPC Description sommaire des phares entries (Paris meridian -> WGS84)."""
    rows: list[dict[str, Any]] = []
    vid = vol["volume_id"]
    re_lat_lon_fr = re.compile(
        r"Lat\.?\s*([45]\d\s*[°ºo\"”]\s*\d{1,2}\s*['’′]?\s*(?:\d{1,2}\s*[\"”″']?)?)"
        r"[^0-9]{1,25}Long\.?\s*(\d{1,2}\s*[°ºo\"”]\s*\d{1,2}\s*['’′]?\s*(?:\d{1,2}\s*[\"”″']?)?\s*[EO0]?)",
        re.I,
    )
    re_hdr_fr = re.compile(
        r"^(?:\([^)]{1,4}\)\s*|\d+[°º]?\s*)?((?:DEUX\s+|TROIS\s+)?(?:PHARES?|FEUX?|FANAL|FANAUX)\s+[A-ZÉÈÊÀÂÎÔÙÇ'’\s-]{3,80})",
    )
    for pg in pages:
        pno = int(pg["pdf_page"])
        lines = pg["text"].splitlines()
        for idx, ln in enumerate(lines):
            clean = re.sub(r"\s*\|\s*", " ", ln).strip()
            m_ll = re_lat_lon_fr.search(clean)
            if not m_ll:
                continue
            raw_lat = m_ll.group(1).strip()
            raw_lon = m_ll.group(2).strip()
            # In French 1830-1861 catalogs, 'E.' marks East of Paris (Mediterranean/Corsica), 'O.' or OCR '0.' marks West of Paris
            is_east = bool(re.search(r"\bE\.?\s*$", raw_lon))
            hemi_lon = "E" if is_east else "W"
            raw_lon_clean = re.sub(r"\s*[EO0]\.?\s*$", "", raw_lon).strip()
            lat_wgs = parse_dms_value(raw_lat, "lat", default_hemi="N", prime_meridian="paris")
            lon_wgs = parse_dms_value(raw_lon_clean, "lon", default_hemi=hemi_lon, prime_meridian="paris")
            if lat_wgs is None or lon_wgs is None or not (41.0 <= lat_wgs <= 52.0) or not (-6.5 <= lon_wgs <= 10.5):
                continue

            # Look backwards up to 8 lines for PHARE/FEU/FANAL heading and forward 2 lines for Allumé/brume notes
            win_back = [re.sub(r"\s*\|\s*", " ", lines[k]).strip() for k in range(max(0, idx - 8), idx)]
            win_fwd = [re.sub(r"\s*\|\s*", " ", lines[k]).strip() for k in range(idx + 1, min(len(lines), idx + 4))]
            station = None
            for cand in reversed(win_back):
                mh = re_hdr_fr.match(cand)
                if mh:
                    station = mh.group(1).strip(" .,-")
                    break
            if not station:
                # Fallback: uppercase line immediately preceding
                for cand in reversed(win_back):
                    if len(cand) >= 6 and sum(1 for c in cand if c.isupper()) >= len(cand) * 0.55 and not cand.startswith(("DÉPARTEMENT", "DEPARTEMENT", "OBSERVATIONS")):
                        station = cand.strip(" .,-")
                        break
            if not station:
                continue

            ctx = " ".join(win_back[-5:] + [clean] + win_fwd[:2])
            m_f = RE_FRESNEL.search(ctx)
            fres_order, opt_sys = normalize_fresnel_order(m_f.group(1) if m_f else None)
            # Also catch shorthand "[0-1.]", "[0-2.]", "[0-3.]", "[0-4.]", "[3° ordre. D.]", "[Y" ordre. D.]" printed in 1836/1861 ENPC
            if not fres_order:
                m_o = re.search(r"\[[O0]\s*[-.]\s*([1-4])", ctx)
                m_o2 = re.search(r"(?i)\b([1-6])\s*[eé°º\"'r]+\s*ordre\b", ctx)
                if m_o:
                    fres_order = {"1": "1st", "2": "2nd", "3": "3rd", "4": "4th"}[m_o.group(1)]
                    opt_sys = "fresnel_dioptric"
                elif m_o2:
                    fres_order = {"1": "1st", "2": "2nd", "3": "3rd", "4": "4th", "5": "5th", "6": "6th"}[m_o2.group(1)]
                    opt_sys = "fresnel_dioptric"
                elif re.search(r"(?i)\bordre\s*\.\s*D\.", ctx):
                    fres_order, opt_sys = "fresnel_unspecified_order", "fresnel_dioptric"
                elif "fanal" in station.lower():
                    fres_order, opt_sys = "harbor_fanal", "fresnel_dioptric"

            m_ch = RE_LIGHT_CHAR.search(ctx)
            m_el = re.search(r"(?i)[eé]l[eé]vation\s+(\d{1,3})\s*(?:m|ni)", ctx)
            focal_m = int(m_el.group(1)) if m_el else None
            m_pt = re.search(r"(?i)port[eé]e[,:\s]+(\d{1,2})\s*(?:l\.|I\.|1\.|milles?|mil\.|m\.)", ctx)
            range_nm = None
            if m_pt:
                rv = int(m_pt.group(1))
                # Pre-1850 French catalogs report lieues marines (1 lieue = 3 NM); 1861 reports milles marins
                if "mil" in m_pt.group(0).lower() or "1861" in vol["target_year"]:
                    range_nm = float(rv)
                elif rv <= 10:
                    range_nm = float(rv * 3)
            m_yr = re.search(r"(?i)allum[eé][^0-9]{0,30}(18\d{2}|17\d{2})", ctx)
            yr_lit = int(m_yr.group(1)) if m_yr else None
            fog_sig = "cloche de brume" if re.search(r"(?i)brume.*cloche|cloche.*brume|sir[eè]ne", ctx) else None

            rows.append(
                {
                    "source_volume_id": vid,
                    "series": vol["series"],
                    "country": "FR",
                    "target_year": vol["target_year"],
                    "pdf_page": pno,
                    "printed_page": pg.get("printed_page"),
                    "ocr_source": pg["ocr_source"],
                    "in_pilot_100": pno in pilot_pages,
                    "station_name": station[:90],
                    "state_or_region": "France",
                    "raw_lat": raw_lat,
                    "raw_lon": raw_lon,
                    "prime_meridian": "paris",
                    "printed_lat_wgs84": lat_wgs,
                    "printed_lon_wgs84": lon_wgs,
                    "fresnel_order": fres_order,
                    "optical_system": opt_sys,
                    "light_characteristic": m_ch.group(1) if m_ch else None,
                    "focal_height_value": focal_m,
                    "focal_height_unit": "m" if focal_m is not None else None,
                    "nominal_range_nm": range_nm,
                    "year_established": yr_lit,
                    "year_refitted_or_rebuilt": None,
                    "fog_signal": fog_sig,
                    "raw_ocr_line": f"{station} | {clean}"[:240],
                }
            )
    return rows


_RE_PROSE_STATION_START = re.compile(
    r"(?i)^(?:the\s+|a\s+|an\s+|of\s+|in\s+|by\s+|to\s+|for\s+|with\s+|which\s+|where\s+|when\s+|that\s+|this\s+|these\s+|those\s+|and\s+|or\s+|are\s+|is\s+|was\s+|were\s+|from\s+|on\s+|at\s+|as\s+|if\s+|it\s+|we\s+|there\s+|here\s+|all\s+|each\s+|some\s+|any\s+|no\s+|not\s+|but\s+|however\b|although\b|table\b|page\b|note\b|number\b|name\s+of\b|latitude\b|longitude\b|order\b|ord\.|height\b|miles\b|total\b|fixed\b|vixed\b|revolving\b|flashing\b|round\b|octagonal\b|square\b|hexagonal\b|white\b|red\b|black\b|first\b|second\b|third\b|fourth\b|fifth\b|sixth\b|d\.\s*\d|reflector|catoptric|dioptric|fresnel|water\s+level|centre\s+d'|maintenance\b|equal\s+to\b|light\s+is\b|upperpart|wooden\s+tripod|tripod\s+beacon|iron\s+tower|brick\s+tower|stone\s+tower|scotland\s*[—–-]|ireland\s*[—–-]|england\s*[—–-])"
)
_RE_PROSE_VERBS = re.compile(
    r"(?i)\b(?:is|was|were|are|have|has|had|been|being|would|could|should|must|may|might|appear|considered|maintained|although|however|notwithstanding|supplied|diverges|escaping|hoisted|elevated|numbered|shown\s+from|visible\s+all)\b"
)


def _is_valid_catalog_station_name(station: str, has_dms: bool) -> bool:
    """Validate that an extracted station name is a genuine catalog toponym, not prose or OCR digit garbage (B11)."""
    s = station.strip(" .|,-()[]{}")
    if len(s) < 3 or len(s) > 75:
        return False
    alpha = re.sub(r"[^A-Za-z]", "", s)
    if len(alpha) < 3:
        return False
    if len(alpha) / max(1, len(re.sub(r"\s+", "", s))) < 0.50:
        return False
    if not s[0].isupper():
        return False
    if _RE_PROSE_STATION_START.match(s):
        return False
    if not has_dms:
        if len(s.split()) > 6:
            return False
        if _RE_PROSE_VERBS.search(s):
            return False
    return True


def _validate_regional_dms(lat: float | None, lon: float | None, country: str) -> tuple[float | None, float | None]:
    """Reject out-of-region OCR-corrupted DMS coordinates rather than emitting misplaced points (e.g. missing tens digit)."""
    if lat is None or lon is None:
        return None, None
    bounds: dict[str, tuple[float, float, float, float]] = {
        "US": (18.0, 72.0, -180.0, -64.0),
        "CA": (41.0, 70.0, -142.0, -50.0),
        "US_CA": (15.0, 70.0, -142.0, -50.0),
        "CA_UK": (41.0, 62.0, -142.0, -50.0),
        "FR": (41.0, 52.0, -6.5, 10.5),
        "CN": (18.0, 42.0, 105.0, 126.0),
        "UK": (49.0, 62.0, -11.0, 3.0),
        "ES": (27.0, 44.5, -19.0, 5.0),
    }
    if country in bounds:
        lat_lo, lat_hi, lon_lo, lon_hi = bounds[country]
        if not (lat_lo <= lat <= lat_hi and lon_lo <= lon <= lon_hi):
            return None, None
    return lat, lon


def extract_lighthouses_and_fresnel(
    pages: list[dict[str, Any]],
    vol: dict[str, Any],
    pilot_pages: set[int],
    dms_only: bool = False,
) -> list[dict[str, Any]]:
    """Extract 19th-c. tabular lighthouse & Fresnel lens records with DMS meridian conversion (anti-prose B11)."""
    rows: list[dict[str, Any]] = []
    vid = vol["volume_id"]
    series = vol["series"]
    country = vol["country"]
    # Prime meridian by archive origin
    if series in ("france_etat_des_phares", "france_commission_des_phares", "spain_coulier_phares"):
        meridian = "paris"
        default_lon_hemi = "W"
    elif series == "spain_plan_alumbrado_1847_1858":
        meridian = "san_fernando"
        default_lon_hemi = "W"
    elif country in ("US", "CA", "US_CA", "CA_UK"):
        meridian = "greenwich"
        default_lon_hemi = "W"
    elif country in ("CN", "IN"):
        meridian = "greenwich"
        default_lon_hemi = "E"
    else:
        meridian = "greenwich"
        default_lon_hemi = "W"

    cur_region: str = ""
    for pg in pages:
        pno = int(pg["pdf_page"])
        if pg.get("detected_table_type") == "toc_or_index":
            continue
        txt = pg["text"]
        low = txt.lower()
        # Skip front-matter abbreviations/legend pages and boiler-inspection tables
        if pno <= 12 and any(k in low for k in ("abbreviations and explanations", "order, or class of apparatus", "order or class of apparatus", "first order lens apparatus", "first-order lens apparatus")):
            continue
        if series == "canada_marine_fisheries" and any(k in low for k in ("steam vessels inspected", "boilers and machinery", "steamboat inspection")):
            continue

        page_is_light_list_table = bool(
            pg.get("is_genuine_table")
            and (
                series in ("us_light_list", "canada_light_list", "uk_admiralty_lights", "china_customs_lights")
                or any(k in low for k in ("latitude", "longitude", "list of lights", "name of light", "height of light"))
            )
        )
        lines = txt.splitlines()
        for ln_idx, ln in enumerate(lines):
            clean = re.sub(r"\s*\|\s*", " | ", ln).strip()
            if len(clean) < 10:
                continue
            # Track state / department / coast heading
            if re.match(r"^(?:[A-Z\s.,-]{5,45}|(?:FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH|ELEVENTH|TWELFTH)\s+DISTRICT.*)$", clean.replace("|", "").strip()):
                if not re.search(r"\d{2,}", clean):
                    cur_region = clean.replace("|", "").strip()[:60]
                    continue

            m_coord = RE_DMS_PAIR.search(clean)
            if not m_coord and page_is_light_list_table:
                m_coord = RE_DMS_SPACED_PAIR.search(clean)
            m_fres = RE_FRESNEL.search(clean)
            m_char = RE_LIGHT_CHAR.search(clean)

            pipe_cells = [c.strip() for c in clean.split("|") if c.strip()]
            is_strict_tabular_fresnel = (
                not dms_only
                and m_fres is not None
                and page_is_light_list_table
                and len(pipe_cells) >= 4
                and bool(re.search(r"\b\d{2,4}\b", clean))
            )
            if not m_coord and not is_strict_tabular_fresnel:
                continue

            # Combine with immediately following continuation line (often holds Fresnel order/year/range)
            ctx = clean
            if ln_idx + 1 < len(lines):
                nxt = re.sub(r"\s*\|\s*", " | ", lines[ln_idx + 1]).strip()
                if nxt and not RE_DMS_PAIR.search(nxt):
                    ctx = clean + " " + nxt

            raw_lat, raw_lon, lat_wgs, lon_wgs = None, None, None, None
            if m_coord:
                raw_lat = m_coord.group(1).strip()
                raw_lon = m_coord.group(2).strip()
                lat_wgs = parse_dms_value(raw_lat, "lat", default_hemi="N", prime_meridian=meridian)
                lon_wgs = parse_dms_value(raw_lon, "lon", default_hemi=default_lon_hemi, prime_meridian=meridian)
                lat_wgs, lon_wgs = _validate_regional_dms(lat_wgs, lon_wgs, country)
                # If raw DMS failed parsing or regional bounds, do not invent coordinates; skip unless row has valid station + optical spec
                if (lat_wgs is None or lon_wgs is None) and not is_strict_tabular_fresnel:
                    continue

            # Station name: text before coordinate or first pipe segment
            if m_coord:
                prefix = clean[: m_coord.start()].strip(" |.,;-")
                segs = [s.strip(" .") for s in prefix.split("|") if s.strip(" .")]
                segs_txt = [s for s in segs if not re.match(r"^\d{1,4}[a-z)]?$", s)]
                station = segs_txt[0] if segs_txt else prefix
            else:
                segs = [s.strip(" .") for s in clean.split("|") if s.strip(" .")]
                segs_txt = [s for s in segs if not re.match(r"^\d{1,4}[a-z)]?$", s)]
                station = segs_txt[0] if segs_txt else clean[:60]

            station = re.sub(r"^\d{1,4}[)\].]?\s+", "", station).strip(" .|,-")[:90]
            if not _is_valid_catalog_station_name(station, has_dms=bool(m_coord and lat_wgs is not None and lon_wgs is not None)):
                continue

            m_f_ctx = RE_FRESNEL.search(ctx)
            fres_order, opt_sys = normalize_fresnel_order(m_f_ctx.group(1) if m_f_ctx else None)
            m_ch_ctx = RE_LIGHT_CHAR.search(ctx)
            m_fog_ctx = RE_FOG_SIGNAL_TXT.search(ctx)

            # Years established / refitted (4-digit years 1650..1914)
            yrs = [int(y) for y in re.findall(r"\b(1[678]\d{2}|190\d|191[0-4])\b", ctx)]
            yrs = sorted(set(yrs))
            year_est = yrs[0] if yrs else None
            year_refit = yrs[1] if len(yrs) >= 2 else None

            # Focal height and nominal range
            focal_val = None
            focal_unit = None
            m_ht = re.search(r"\b(\d{1,3})\s*(?:ft\.?|feet|m[eè]tres|m\.|pies)\b", ctx, re.I)
            if m_ht:
                focal_val = int(m_ht.group(1))
                focal_unit = "m" if "m" in m_ht.group(0).lower() else "ft"

            range_nm = None
            m_rng = re.search(r"\b(\d{1,2})\s*(?:miles?|milles?|millas|n\.?\s*m\.?|lieues?)\b", ctx, re.I)
            if m_rng:
                rv = int(m_rng.group(1))
                if 1 <= rv <= 40:
                    range_nm = round(rv * 3.0, 1) if "lieue" in m_rng.group(0).lower() else float(rv)

            rows.append(
                {
                    "source_volume_id": vid,
                    "series": series,
                    "country": country,
                    "target_year": vol["target_year"],
                    "pdf_page": pno,
                    "printed_page": pg.get("printed_page"),
                    "ocr_source": pg["ocr_source"],
                    "in_pilot_100": pno in pilot_pages,
                    "station_name": station,
                    "state_or_region": cur_region or None,
                    "raw_lat": raw_lat,
                    "raw_lon": raw_lon,
                    "prime_meridian": meridian,
                    "printed_lat_wgs84": lat_wgs,
                    "printed_lon_wgs84": lon_wgs,
                    "fresnel_order": fres_order,
                    "optical_system": opt_sys,
                    "light_characteristic": m_ch_ctx.group(1) if m_ch_ctx else None,
                    "focal_height_value": focal_val,
                    "focal_height_unit": focal_unit,
                    "nominal_range_nm": range_nm,
                    "year_established": year_est,
                    "year_refitted_or_rebuilt": year_refit,
                    "fog_signal": m_fog_ctx.group(1) if m_fog_ctx else None,
                    "raw_ocr_line": clean[:240],
                }
            )
    return rows


def extract_generic_vertical_subtotal_checks(
    pages: list[dict[str, Any]],
    vol: dict[str, Any],
    pilot_pages: set[int],
) -> list[dict[str, Any]]:
    """Audit vertical column sums on homogeneous multi-column tabular pages with printed Total / Aggregate rows (B10)."""
    checks: list[dict[str, Any]] = []
    vid = vol["volume_id"]
    re_tot_line = re.compile(r"(?i)^\s*(?:total(?:\s+of\s+class\s*\d|\s+of\s+[A-Z][A-Za-z\s]{2,25})?|grand\s+total|aggregate|totaux)\b")
    re_key_value_tot = re.compile(
        r"(?i)^\s*total\s+(?:value|va&ie|number|amount|property|vessels|cargoes|lives|persons|local|customs|excise|losses|insurance|expenditure|tonnage)\b"
    )
    re_decimal = re.compile(r"\d+\.\s*\d{2}\b")
    re_ratio = re.compile(r"(?i)\bas\s+1\s+to\b")

    for pg in pages:
        pno = int(pg["pdf_page"])
        if not pg.get("has_subtotal_or_total_row") or not pg.get("is_genuine_table"):
            continue
        lines = pg["text"].splitlines()
        top_hdr = " ".join(lines[:4]).lower()
        # Skip multi-page continuation pages where upper detail rows live on the preceding page
        if "continued" in top_hdr:
            continue
        # Skip key-value USLSS district summary pages (already audited cleanly by extract_uslss_district_summaries)
        page_low = pg["text"].lower()
        if "value of vessels" in page_low and "value of cargoes" in page_low and "total value of property" in page_low:
            continue

        # Scan for homogeneous multi-column Total lines preceded by >=3 contiguous exact-width detail rows
        for i, ln in enumerate(lines):
            clean_tot = re.sub(r"\s*\|\s*", " ", ln).strip()
            if not re_tot_line.match(clean_tot):
                continue
            if re_key_value_tot.match(clean_tot) or re_decimal.search(clean_tot) or re_ratio.search(clean_tot):
                continue
            # Reject side-by-side double-panel total rows (e.g. "Total Customs ... Total")
            if len(re.findall(r"(?i)\btotal\b", clean_tot)) > 1:
                continue
            tot_toks = _extract_numeric_tokens_strict(clean_tot)
            # Strip class number if "Total of Class 1 ..."
            if re.match(r"(?i)^total\s+of\s+class\s+\d", clean_tot) and tot_toks:
                tot_toks = tot_toks[1:]
            if not tot_toks:
                continue
            tot_vals = [v for _, v in tot_toks]
            tot_raws = [t for t, _ in tot_toks]
            ncols = len(tot_vals)
            # Require multi-column tables (2..12 numeric cols); single-column blocks are frequently key-value lists
            if ncols < 2 or ncols > 12:
                continue

            tot_has_dollar = ["$" in rt for rt in tot_raws]
            detail_rows: list[list[int]] = []
            skipped_numeric_lines = 0
            for j in range(i - 1, max(-1, i - 20), -1):
                prev = re.sub(r"\s*\|\s*", " ", lines[j]).strip()
                if not prev:
                    continue
                if re_tot_line.match(prev) or re.match(r"(?i)^(?:table\s+\d|class\s+\d|summary|recapitulation|district\s+no|nature\s+of\s+casualt|months?\.?\s*$|number\s+of\s+|value\s+of\s+|lives\s+)", prev):
                    break
                if re_decimal.search(prev) or re_ratio.search(prev):
                    break
                dtoks = _extract_numeric_tokens_strict(prev)
                # Strip leading year token if row begins with 18XX/190X
                if dtoks and re.match(r"^(18\d{2}|190\d)\b", prev) and len(dtoks) == ncols + 1:
                    dtoks = dtoks[1:]
                if len(dtoks) == ncols:
                    # Enforce unit homogeneity for currency columns ($ vs count)
                    if any(tot_has_dollar[k] and ("$" not in dtoks[k][0] and dtoks[k][1] < 100) for k in range(ncols)):
                        break
                    detail_rows.append([v for _, v in dtoks])
                elif len(dtoks) >= 2:
                    skipped_numeric_lines += 1
                    break
                elif len(detail_rows) >= 3 and len(dtoks) == 0:
                    break

            # Require a contiguous exact-width block (>=3 detail rows, zero width-mismatch skips)
            if len(detail_rows) < 3 or skipped_numeric_lines > 0:
                continue
            # Also skip false blocks where detail rows are clearly years or page numbers rather than summands
            if all(1800 <= r[-1] <= 1920 for r in detail_rows) and tot_vals[-1] < 2500:
                continue
            # Check up to 3 rightmost columns (typically the key count/value/total columns)
            for col_idx in range(max(0, ncols - 3), ncols):
                printed_tot = tot_vals[col_idx]
                if printed_tot <= 0:
                    continue
                col_vals = [r[col_idx] for r in detail_rows]
                chk = check_vertical_sum(col_vals, printed_tot, [tot_raws[col_idx]])
                chk.update(
                    {
                        "volume_id": vid, "series": vol["series"], "country": vol["country"],
                        "pdf_page": pno, "printed_page": pg.get("printed_page"),
                        "in_pilot_100": pno in pilot_pages,
                        "table_label": clean_tot[:60],
                        "column_label": f"col_{col_idx + 1}_of_{ncols}",
                        "raw_evidence": f"n_rows={len(detail_rows)} | total_line={clean_tot[:140]}",
                    }
                )
                checks.append(chk)
    return checks


def run_extraction() -> dict[str, Any]:
    """Run all deterministic published-OCR extractors across all indexed volumes."""
    ensure_dirs()
    manifest = json.loads((PROCESSED_ARCHIVES_DIR / "manifests" / "download_manifest.json").read_text(encoding="utf-8"))
    volumes = [v for v in manifest["volumes"] if v.get("pdf_path")]

    pilot_pq = PROCESSED_ARCHIVES_DIR / "pilot_100" / "pilot_100_manifest.parquet"
    pilot_map: dict[str, set[int]] = {}
    if pilot_pq.exists():
        pdf = pd.read_parquet(pilot_pq)
        for vid, grp in pdf.groupby("volume_id"):
            pilot_map[str(vid)] = {int(x) for x in grp["pdf_page"].tolist()}

    per_vol_dir = PROCESSED_ARCHIVES_DIR / "index" / "per_volume"
    all_casualties: list[dict[str, Any]] = []
    all_lighthouses: list[dict[str, Any]] = []
    all_uk_bot_series: list[dict[str, Any]] = []
    all_table65: list[dict[str, Any]] = []
    all_checks: list[dict[str, Any]] = []
    excluded_duplicates: list[dict[str, str]] = []

    # Narrative/monograph/testimony volumes without structured station tables (B11)
    non_catalog_lh_volumes = {"papersonthecompa00unitiala"}
    non_catalog_lh_series = {"uk_parliament_lighthouses", "france_commission_des_phares"}

    for idx, vol in enumerate(volumes, 1):
        vid = vol["volume_id"]
        cache_path = per_vol_dir / f"{vid}_pages.jsonl.gz"
        if not cache_path.exists():
            continue
        pages: list[dict[str, Any]] = []
        with gzip.open(cache_path, "rt", encoding="utf-8") as gz:
            for line in gz:
                pages.append(json.loads(line))
        ppages = pilot_map.get(vid, set())
        series = vol["series"]
        dup_of = vol.get("duplicate_of")
        print(f"[{idx}/{len(volumes)}] Extracting {vid} ({series}, {len(pages)} pages)...", flush=True)

        if series == "uslss_annual_report":
            all_checks.extend(extract_uslss_district_summaries(pages, vol, ppages))
            all_checks.extend(extract_uslss_monthly_cross_table_checks(pages, vol, ppages))
            t65_places, t65_checks = extract_uslss_table65(pages, vol, ppages)
            all_checks.extend(t65_checks)
            if dup_of:
                excluded_duplicates.append(
                    {
                        "volume_id": vid,
                        "duplicate_of": str(dup_of),
                        "series": series,
                        "target_year": str(vol.get("target_year", "")),
                        "reason": "Duplicate digitization of same fiscal year; excluded from casualty/Table 65 data tables while retaining OCR arithmetic QC checks.",
                    }
                )
            else:
                all_casualties.extend(extract_uslss_table_of_wrecks(pages, vol, ppages))
                all_casualties.extend(extract_uslss_services_log(pages, vol, ppages))
                all_table65.extend(t65_places)

        if series == "uk_bot_statistical_abstract":
            bot_rows, bot_checks = extract_uk_bot_statistical_tables(pages, vol, ppages)
            all_uk_bot_series.extend(bot_rows)
            all_checks.extend(bot_checks)

        if series in ("uk_bot_parliamentary_wrecks", "uk_rnli_lifeboat_wreck_register", "canada_marine_fisheries", "india_wrecks_casualties"):
            all_casualties.extend(extract_ireland_canada_india_casualties(pages, vol, ppages))

        if vol["pillar"] in ("lighthouses_fresnel", "both"):
            if series == "france_etat_des_phares":
                all_lighthouses.extend(extract_france_enpc_phares(pages, vol, ppages))
            elif series == "global_findlay_lighthouses":
                all_lighthouses.extend(extract_findlay_1861(pages, vol, ppages))
            elif series == "us_lighthouse_board":
                if vid not in non_catalog_lh_volumes:
                    all_lighthouses.extend(extract_uslhb_light_changes(pages, vol, ppages))
                    all_lighthouses.extend(extract_lighthouses_and_fresnel(pages, vol, ppages, dms_only=True))
            elif series not in non_catalog_lh_series and vid not in non_catalog_lh_volumes:
                all_lighthouses.extend(extract_lighthouses_and_fresnel(pages, vol, ppages))

        # Generic vertical column-sum subtotal audit on every homogeneous multi-column tabular page with Total row
        all_checks.extend(extract_generic_vertical_subtotal_checks(pages, vol, ppages))

    # Deduplicate exact (source_volume_id, pdf_page, raw_ocr_line) collisions if any exist across views
    if all_casualties:
        seen_cas_keys: set[tuple[str, int, str]] = set()
        dedup_cas: list[dict[str, Any]] = []
        for r in all_casualties:
            key = (str(r["source_volume_id"]), int(r["pdf_page"]), str(r["raw_ocr_line"]))
            if key in seen_cas_keys:
                continue
            seen_cas_keys.add(key)
            dedup_cas.append(r)
        all_casualties = dedup_cas

    out_dir = PROCESSED_ARCHIVES_DIR / "extracted"
    out_dir.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {}

    def _save_pq(rows: list[dict[str, Any]], fname: str) -> dict[str, Any]:
        p = out_dir / fname
        df = pd.DataFrame(rows)
        df.to_parquet(p, index=False)
        return {"path": to_repo_relative(p), "rows": len(df), "sha256": sha256_file(p)}

    summary["casualties_extracted"] = _save_pq(all_casualties, "casualties_extracted.parquet")
    summary["lighthouses_fresnel_extracted"] = _save_pq(all_lighthouses, "lighthouses_fresnel_extracted.parquet")
    summary["uk_bot_annual_series"] = _save_pq(all_uk_bot_series, "uk_bot_annual_series.parquet")
    summary["table65_us_stranding_places"] = _save_pq(all_table65, "table65_us_stranding_places.parquet")
    summary["arithmetic_checks_raw"] = _save_pq(all_checks, "arithmetic_checks_raw.parquet")
    summary["excluded_duplicate_volumes"] = excluded_duplicates

    if all_casualties:
        cdf = pd.DataFrame(all_casualties)
        summary["casualties_by_series_and_type"] = (
            cdf.groupby(["series", "record_type"]).size().reset_index(name="rows").to_dict(orient="records")
        )
    if all_lighthouses:
        ldf = pd.DataFrame(all_lighthouses)
        summary["lighthouses_by_series"] = ldf["series"].value_counts().to_dict()
        summary["lighthouses_fresnel_orders"] = ldf["fresnel_order"].value_counts(dropna=True).to_dict()
    if all_checks:
        kdf = pd.DataFrame(all_checks)
        summary["checks_total"] = len(kdf)
        summary["checks_exact_matches"] = int(kdf["exact_match"].sum())
        summary["checks_exact_rate"] = round(float(kdf["exact_match"].mean()), 4)

    summary["summary_sha256"] = write_json(out_dir / "extraction_summary.json", summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract structured tables & arithmetic checks from published OCR.")
    parser.parse_args()
    res = run_extraction()
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
