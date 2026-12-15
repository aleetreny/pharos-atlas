"""Parse the Wreck Commissioner investigation/inquiry tables across all 7 volumes (1909-1915).

Volume layouts:
- 1909 (Appendix 17, pdf pp. 215-236, pr. 205-226): Cover list (22 cases: 21 held in CA +
  Mongolian-Hurona in Great Britain) + 19 attached full verbatim judgments (3 listed without
  attached judgment text: Basutoland, Martha-Eureka, Mongolian-Hurona).
- 1910 (Appendix 16, pdf p. 216, pr. 208): 4-col table (Date | Name of Vessels | File Number | Occurred at).
- 1911 (Appendix 16, pdf pp. 219-221, pr. 216-218): 3-col table (Name of Ship | Where registered | Remarks).
- 1912 (Appendix 14, pdf pp. 213-214, pr. 205-206): 5-col table (Date | Name | Registered port | Where happened | Investigation).
- 1913 (Appendix 12, pdf pp. 196-198, pr. 188-190): 6-col rotated table (Date | Name | Registered port | Where happened | Investigation | Result).
- 1914 (Appendix 9,  pdf pp. 191-195, pr. 183-187): 3-col table (Name of Ship | Registered Port | Remarks).
- 1915 (Appendix 8,  pdf pp. 183-186, pr. 175-178): 3-col table (Name of Ship | Registered Port and No. | Remarks).

Strict guarantees:
1. Per-column 2D-deskewed RGB Vision OCR crops for 1910-1915 (0 cross-column merges).
2. Explicit separation of event_text_raw, inquiry_procedure_text_raw, and deliberation_finding_text_raw.
3. Separate incident_date vs. inquiry_date; zero blind guessing of fiscal-year rollover (Jan-Mar
   rows without explicit printed year keep incident_year=None and candidate_years='YYYY|YYYY+1'
   unless resolved strictly by printed inquiry date or cross-reference to the calendar-year
   Statement of Wrecks and Casualties).
4. Strict <= 1913-12-31 cutoff: 1915 Jan-Mar rows without confirmed 1913 year are isolated
   with window_status='post_1913' or 'uncertain_year_straddles_cutoff'.
5. Cross-reference rows ('See under Bendu') are flagged is_cross_reference_row=True.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

from pipeline.inquiries.extract_utils import (
    classify_clock_role,
    extract_clock_mentions,
    extract_light_regime,
    extract_lighthouses,
    extract_visibility,
    harmonize_cause,
    norm_month,
    norm_vessel_name,
    parse_all_dates,
    split_sentences,
    stable_hash,
)

from .catalog import CUTOFF_DATE_ISO, PRIOR_INQUIRIES_RAW_DIR, REPO_ROOT, VOLUME_BY_ID
from .col_ocr import COL_GRID_INDEX_PATH
from .parse_wrecks import (
    DITTO_RE,
    FUZZY_MONTH_MAP,
    MONTH_START_RE,
    YEAR_ONLY_RE,
    _extract_lights_any,
    _group_col_obs,
    strip_dot_leaders,
)
from .render_and_ocr import PAGE_INDEX_PATH
from .visual_audit_data import AUDIT_1909_CASES, AUDIT_1910_ROWS, AUDIT_INQ_1911_1915

RE_INQUIRY_SENT = re.compile(
    r"(?:\b(?:(?:a|an)\s+)?(?:prelimin[ae]ry\s+(?:inquir|enquir|in-\s*\(luir|inf\(uir)(?:y|ies)|"
    r"prelimi\s+[lr]ary\s+(?:inquir|enquir)(?:y|ies)|preliminary\s+held|"
    r"[fp]?or[mn]?a[ld]\s+investigat(?:ion|a)|[fp]?or[mn]?a[ld]\s+inquir(?:y|ies)|"
    r"departmental\s+(?:inquir|enquir)(?:y|ies)|departmental\s+investigation|"
    r"(?:inquir|enquir)(?:y|ies)\s+(?:was|were|held)|"
    r"investigation\s+(?:was|were|ensued|opened|commenced|begun|held)|"
    r"vestigation\s+was\s+held|no\s+other\s+inquiry|no\s+formal\s+investigation|"
    r"preliminary\s+and\s+formal|report\s+of\s+surveyor)\b)",
    re.I,
)
RE_FINDING_START = re.compile(
    r"(?:\b(?:[FP]?['’`]?inding\s*[\.:,—\-]+|The\s+(?:decision|decison|conclusion)\s+arrived\s+at|"
    r"Decision\s*[,\s]+arrived\s+at|No\s+official\s+finding|Finding\s+of\s+(?:the\s+)?court|"
    r"Masters?\s+and\s+(?:crew|officers?|chief)|Masters?\s+of\s+both\s+vessels|"
    r"Master\s+(?:was\s+|of\s+|exonerated)|Master\s+and\s+chief|"
    r"Pilot\s+was\s+found|Pilot\s+found|"
    r"Captain\s+.{0,40}\b(?:exonerated|censured|cautioned|reprimanded|suspended|fined)|"
    r"Formal\s+investigation\s+(?:was\s+)?(?:not\s+recommended|could\s+not\s+be\s+held|unnecessary|not\s+considered|not\s+found|recommended,\s+but)|"
    r"This\s+matter\s+was\s+subsequently\s+referred|The\s+captain\s+and\s+officers?\s+were\s+exonerated|"
    r"No\s+one\s+to\s+blame|No\s+blame\s+was\s+attached|No\s+negligence\s+was\s+attributed|"
    r"Accident\s+(?:found\s+due|due\s+to)|Stranding\s+caused\s+by|"
    r"Both\s+masters?\s+.{0,30}\b(?:censured|cautioned|exonerated|found)|"
    r"Investigation\s+not\s+yet\s+completed|Not\s+yet\s+completed|Case\s+is\s+still\s+pending|"
    r"The\s+two\s+captains\s+were\s+exonerated)\b)",
    re.I,
)
RE_HYPOTHETICAL_CLEAR = re.compile(
    r"\b(?:even\s+had\s+the\s+weather\s+been\s+clear|if\s+the\s+weather\s+had\s+been\s+clear|"
    r"had\s+it\s+been\s+clear|clear\s+of\s+the|clear\s+to\s+the\s+court|quite\s+clear\s+that|"
    r"very\s+clear\s+(?:from|that)|is\s+clear\s+and\s+i\s+think)\b",
    re.I,
)
RE_DUSK_PLACE = re.compile(r"\bDusk\s*,\s*B\.?\s*C\.?", re.I)
RE_PROV_ABBREV_SPLIT = re.compile(
    r"(\b(?:N\.S\.|B\.C\.|C\.B\.|N\.B\.|P\.Q\.|P\.E\.I\.|Ont\.|Que\.|U\.S\.A\.|G\.B\.))\s+"
    r"(?=(?:A\s+)?(?:Preliminary|Formal|Departmental|Finding|The\s+decision|The\s+conclusion|"
    r"Master|Both\s+masters|Captain|Pilot|No\s+one|No\s+official|Inquiry|Investigation|Accident|Stranding|This\s+matter|Fishing\s+boat|Schooner))",
)


def _load_page_maps() -> tuple[dict[tuple[str, int], dict[str, Any]], dict[tuple[str, int], dict[str, Any]]]:
    grids = json.loads(COL_GRID_INDEX_PATH.read_text(encoding="utf-8"))
    gmap = {(g["source_id"], g["pdf_page"]): g for g in grids}
    pidx = json.loads(PAGE_INDEX_PATH.read_text(encoding="utf-8"))
    pmap = {(r["source_id"], r["pdf_page"]): r for r in pidx}
    return gmap, pmap


def _safe_visibility(text: str | None) -> dict[str, Any]:
    if not text:
        return {"visibility_explicit": None, "fog_explicit_flag": None, "quote": None, "fog_equipment_only": False}
    masked = RE_HYPOTHETICAL_CLEAR.sub(" [HYPOTHETICAL_OR_LEGAL] ", text)
    res = extract_visibility(masked)
    # Catch explicit non-fog visual obscuration like 'smoke obscuring range lights astern' (1915 Kenora)
    if not res["visibility_explicit"]:
        ms = re.search(r"[^.;]*\bsmoke\s+obscuring\b[^.;]*", text, re.I)
        if ms:
            return {
                "visibility_explicit": "smoke_obscuring_lights",
                "fog_explicit_flag": False,
                "quote": ms.group(0).strip(),
                "fog_equipment_only": False,
            }
    return res


def _safe_cause(text: str | None, require_explicit_verb: bool = False) -> str | None:
    """Harmonize cause without triggering stranding from bare place names like 'McKays Beach' or 'Red Island Reefs'."""
    if not text:
        return None
    low = text.lower()
    if re.search(r"\b(?:nearly\s+run\s+down|nearly\s+collided|contrav?ention\s+of\s+rules|contrarention\s+of\s+rules)\b", low):
        if not re.search(r"\b(?:struck\s+bottom|grounded|stranded)\b", low):
            return "navigation_rule_contravention_no_collision"
    if re.search(r"\bcollid(?:ed|ing|es)\b|\bcollision\b|(?:^|[\s\.\,])(?:c['’`]|[\(\[]['’`]?|['’`])ollid(?:ed|er)|\bcame\s+in\s+contact\b", low):
        return "collision"
    if re.search(r"\b(?:c['’`]?apsiz|c['’`]?apsiv)", low):
        return "capsized"
    if re.search(r"\b(?:cirounded|stranded|grounded|went\s+ashore|ran\s+ashore|\bashore\b|struck\s+(?:a\s+)?(?:rock|ledge|reef|shoal|bar|bottom|castor\s+ledge)|struck\s+on\s+seal\s+island|touched\s+(?:bottom|between\s+buoys))\b", low):
        return "stranding_or_grounding"
    if re.search(r"\b(?:not\s+since\s+been\s+heard\s+of|missing)\b", low):
        return "missing"
    if re.search(r"\b(?:sunk|sank|foundered)\b", low):
        return "foundered_or_sank"
    if re.search(r"\b(?:broke\s+away\s+from\s+her\s+moorings|struck\s+an\s+object|struck\s+off|damaged)\b", low):
        return "damage_or_other_casualty"
    if require_explicit_verb:
        # Only accept explicit casualty terms (never bare 'Beach' or 'Reefs' in 1910 Occurred At column)
        if re.search(r"\b(?:collid|collision|wrecked|burnt|burned|fire|ice|leak|lost)\b", low):
            return harmonize_cause(text)
        return None
    # Mask bare place-name 'Beach' / 'Reef(s)' before calling harmonize_cause when no casualty verb is nearby
    masked = re.sub(r"\b(?:Beach|Reefs?)\b", "[PLACE]", text, flags=re.I)
    return harmonize_cause(masked)


def _dehyphen(text: str) -> str:
    t = re.sub(r"-\s+([a-z])", r"\1", text)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _split_remarks_3part(remarks: str | None) -> tuple[str | None, str | None, str | None]:
    """Split a 1911/1914/1915 Remarks cell into (event_text, inquiry_procedure_text, deliberation_finding_text)."""
    if not remarks:
        return None, None, None
    # First split after Canadian provincial/country abbreviations (N.S., B.C., C.B., etc.)
    chunks = RE_PROV_ABBREV_SPLIT.sub(lambda m: m.group(1) + "\x1f", remarks).split("\x1f")
    sents: list[str] = []
    for ch in chunks:
        sents.extend(split_sentences(ch))
    if not sents:
        return remarks, None, None
    ev: list[str] = []
    proc: list[str] = []
    find: list[str] = []
    mode = "event"
    for s in sents:
        s = s.strip()
        if not s:
            continue
        mf = RE_FINDING_START.search(s)
        mi = RE_INQUIRY_SENT.search(s)
        if mode == "finding":
            find.append(s)
            continue
        # If in event mode and an inquiry marker starts mid-sentence, keep prefix strictly in event!
        if mode == "event" and mi and mi.start() > 3 and (mf is None or mi.start() <= mf.start()):
            ev.append(s[:mi.start()].strip(" ,.;•"))
            s = s[mi.start():].strip()
            mode = "proc"
            mf = RE_FINDING_START.search(s)
            mi = RE_INQUIRY_SENT.search(s)
        if mf and (mf.start() <= 10 or (mi is None) or (mf.start() < mi.start())):
            mode = "finding"
            if mf.start() > 10:
                head = s[:mf.start()].strip(" ,.;•")
                if RE_INQUIRY_SENT.search(head):
                    proc.append(head)
                else:
                    ev.append(head)
                find.append(s[mf.start():].strip())
            else:
                find.append(s)
        elif mi:
            m_and_dec = re.search(
                r"[,;.]?\s*(?:and\s+)?(?:the\s+(?:decision|decison|conclusion)\s+arrived\s+at|"
                r"master\s+and\s+crew\s+exonerated|"
                r"formal\s+investigation\s+(?:was\s+)?(?:not\s+recommended|unnecessary|could\s+not|not\s+considered|not\s+found)|"
                r"result\s+did\s+not\s+justify|therefore,?\s+no\s+formal|"
                r"in\s+face\s+of\s+evidence|and\s+by\s+evidence\s+adduced|"
                r"brought\s+out\s+that|captain\s+[^.]{0,30}(?:exonerated|censured|cautioned)|"
                r"and\s+no\s+blame|no\s+one\s+to\s+blame|f?['’`]?inding\s*[\.:—\-]+)",
                s[mi.start():],
                re.I,
            )
            if m_and_dec and m_and_dec.start() > 0:
                cut = mi.start() + m_and_dec.start()
                if s[:cut].strip(" ,.;"):
                    proc.append(s[:cut].strip(" ,.;"))
                find.append(s[cut:].strip(" ,.;"))
                mode = "finding"
            else:
                proc.append(s)
                mode = "proc"
        else:
            if mode == "event":
                ev.append(s)
            elif mode == "proc":
                find.append(s)
                mode = "finding"
    return (
        " ".join(x for x in ev if x).strip() or None,
        " ".join(x for x in proc if x).strip() or None,
        " ".join(x for x in find if x).strip() or None,
    )


def _classify_inquiry_type(text: str | None) -> str:
    if not text:
        return "unspecified"
    low = text.lower()
    if "no other inquiry was held" in low or ("report of surveyor" in low and "no other inquiry" in low):
        return "surveyor_report_only_no_inquiry"
    # Mask negative clauses mentioning 'formal investigation' so they don't count as held!
    masked = re.sub(
        r"(?:facts\s+not\s+warranting\s+(?:a\s+)?formal\s+investigation|"
        r"no\s+jurisdiction\s+to\s+hold\s+(?:a\s+)?formal\s+investigation|"
        r"formal\s+investigation\s+(?:was\s+)?(?:not\s+(?:held|recommended|considered\s+necessary|found\s+necessary)|"
        r"unnecessary|could\s+not\s+be\s+held|has\s+not\s+been\s+held|to\s+be\s+held\s+later|"
        r"was\s+recommended\s+but\s+(?:has\s+not\s+been|could\s+not\s+be)\s+held|"
        r"recommended,?\s+but\s+(?:has\s+not\s+been|could\s+not\s+be)\s+held)|"
        r"did\s+not\s+justify\s+a\s+formal\s+investigation|"
        r"therefore,?\s+no\s+formal\s+investigation|"
        r"\bno\s+forma[l\]]\s+investigation\b)",
        " [NO_FORMAL] ",
        low,
    )
    if re.search(r"\b(?:p['’`]?r[eo]l|frel)[\.,]?\s*(?:and|&)\s*[fp]?orm[ae][ld]\b", masked):
        return "preliminary_and_formal"
    has_d = bool(re.search(r"\bdepartmental\b", masked))
    has_p = bool(re.search(r"\bprelimin[ae]ry|\bprelimi\s+[lr]ary|\bp['’`]?r[eo]l\b|\bfrel\b", masked))
    has_f = bool(
        re.search(
            r"\b[fp]?or[mn]?a[ld]\s+investigat|\b[fp]?or[mn]?a[ld]\s+inquir|"
            r"\b[fp]orm[ae][ld]\s*,\s*(?:c['’`]?[au]pt|cmdr|comm)|"
            r"\bformal\s*by\b|\b[fp]?or[mn]?a[ld]\s+investigation\s+(?:was|held|ensued|opened|commenced|begun)|"
            r"\bformal\s+ensued\b",
            masked,
        )
    )
    if has_d and has_f:
        return "departmental_and_formal"
    if has_d:
        return "departmental"
    if has_p and has_f:
        return "preliminary_and_formal"
    if has_f:
        return "formal"
    if has_p:
        return "preliminary"
    if "no jurisdiction" in low:
        return "preliminary_or_no_jurisdiction"
    return "unspecified"


def _extract_attributes_separated(
    event_text: str | None, finding_text: str | None, proc_text: str | None = None
) -> dict[str, Any]:
    """Extract time, light, visibility, and lighthouses keeping event vs. finding provenance separate."""
    ev_vis = _safe_visibility(event_text)
    fi_vis = _safe_visibility(finding_text)
    ev_lt = extract_light_regime(RE_DUSK_PLACE.sub(" [PLACE] ", event_text or ""))
    fi_lt = extract_light_regime(RE_DUSK_PLACE.sub(" [PLACE] ", finding_text or ""))

    # Time extraction strictly anchored (never from procedure/inquiry text!)
    time_raw = None
    time_24h = None
    time_mer = None
    time_bucket = None
    time_role = None
    time_quote = None
    time_origin = None
    non_inc: list[dict[str, Any]] = []

    for origin, blob in (("event_statement", event_text), ("finding_statement", finding_text)):
        if not blob:
            continue
        for sent in split_sentences(blob):
            for m in extract_clock_mentions(sent):
                role = classify_clock_role(sent, m, allow_abandon_as_primary=False)
                if role in ("incident_stranding", "incident_collision", "incident_loss"):
                    if time_raw is None:
                        time_raw = m["raw"]
                        time_24h = m["time_24h"]
                        time_mer = m["meridiem_known"]
                        time_bucket = m["bucket"]
                        time_role = role
                        time_quote = sent[:260]
                        time_origin = origin
                else:
                    non_inc.append({"raw": m["raw"], "role": role, "origin": origin})

    # Visibility (prefer event_statement; record finding_statement if only in finding)
    vis_val = None
    vis_fog = None
    vis_quote = None
    vis_origin = None
    fog_equip_only = bool(ev_vis["fog_equipment_only"] or fi_vis["fog_equipment_only"])
    if ev_vis["visibility_explicit"] and fi_vis["visibility_explicit"]:
        vis_val = ev_vis["visibility_explicit"] if ev_vis["visibility_explicit"] == fi_vis["visibility_explicit"] else "mixed_or_changing"
        vis_fog = ev_vis["fog_explicit_flag"] if ev_vis["fog_explicit_flag"] == fi_vis["fog_explicit_flag"] else None
        vis_quote = f"{ev_vis['quote']} || {fi_vis['quote']}"
        vis_origin = "both_event_and_finding"
        fog_equip_only = False
    elif ev_vis["visibility_explicit"]:
        vis_val, vis_fog, vis_quote, vis_origin = ev_vis["visibility_explicit"], ev_vis["fog_explicit_flag"], ev_vis["quote"], "event_statement"
        fog_equip_only = False
    elif fi_vis["visibility_explicit"]:
        vis_val, vis_fog, vis_quote, vis_origin = fi_vis["visibility_explicit"], fi_vis["fog_explicit_flag"], fi_vis["quote"], "finding_statement"
        fog_equip_only = False

    # Light regime (strictly lexical)
    lt_val = None
    lt_quote = None
    lt_origin = None
    lt_tod = ev_lt["tod_phrase"] or fi_lt["tod_phrase"]
    if ev_lt["light_regime_explicit"] and fi_lt["light_regime_explicit"]:
        lt_val = ev_lt["light_regime_explicit"] if ev_lt["light_regime_explicit"] == fi_lt["light_regime_explicit"] else "mixed_or_changing"
        lt_quote = f"{ev_lt['quote']} || {fi_lt['quote']}"
        lt_origin = "both_event_and_finding"
    elif ev_lt["light_regime_explicit"]:
        lt_val, lt_quote, lt_origin = ev_lt["light_regime_explicit"], ev_lt["quote"], "event_statement"
    elif fi_lt["light_regime_explicit"]:
        lt_val, lt_quote, lt_origin = fi_lt["light_regime_explicit"], fi_lt["quote"], "finding_statement"

    lhs = _extract_lights_any(" ".join(x for x in (event_text, finding_text) if x))
    return {
        "incident_time_local_raw": time_raw,
        "incident_time_24h": time_24h,
        "time_meridiem_known": time_mer,
        "clock_period_bucket": time_bucket,
        "time_anchor_role": time_role,
        "time_evidence_quote": time_quote,
        "time_text_origin": time_origin,
        "non_incident_times_count": len(non_inc),
        "non_incident_times_json": json.dumps(non_inc[:20], ensure_ascii=False) if non_inc else None,
        "light_regime_explicit": lt_val,
        "light_tod_phrase": lt_tod,
        "light_evidence_quote": lt_quote,
        "light_text_origin": lt_origin,
        "visibility_explicit": vis_val,
        "fog_explicit_flag": vis_fog,
        "visibility_evidence_quote": vis_quote,
        "visibility_text_origin": vis_origin,
        "fog_equipment_only_flag": fog_equip_only,
        "lighthouses_mentioned_json": json.dumps(lhs, ensure_ascii=False) if lhs else None,
        "lighthouses_mentioned_count": len(lhs),
    }


def _resolve_fy_date(
    mo: int | None,
    day: int | None,
    explicit_year: int | None,
    fy_start_year: int,
    allow_jan_mar_default: bool = False,
    note_label: str = "",
) -> dict[str, Any]:
    """Never blindly assign Jan-Mar across a fiscal-year rollover without checking ambiguity."""
    if explicit_year is not None:
        iso = None
        if mo and day:
            try:
                iso = date(explicit_year, mo, day).isoformat()
            except ValueError:
                pass
        return {
            "incident_year": explicit_year,
            "incident_month": mo,
            "incident_day": day,
            "incident_date_iso": iso,
            "incident_date_precision": "day" if iso else ("month" if mo else "year"),
            "year_source": "explicit_printed",
            "candidate_years": str(explicit_year),
            "year_uncertain_flag": False,
        }
    if mo is None:
        return {
            "incident_year": None,
            "incident_month": None,
            "incident_day": None,
            "incident_date_iso": None,
            "incident_date_precision": "none",
            "year_source": "missing",
            "candidate_years": f"{fy_start_year}|{fy_start_year+1}",
            "year_uncertain_flag": True,
        }
    if 4 <= mo <= 12:
        yr = fy_start_year
        iso = None
        if day:
            try:
                iso = date(yr, mo, day).isoformat()
            except ValueError:
                pass
        return {
            "incident_year": yr,
            "incident_month": mo,
            "incident_day": day,
            "incident_date_iso": iso,
            "incident_date_precision": "day" if iso else "month",
            "year_source": f"table_period_{note_label}_apr_dec",
            "candidate_years": str(yr),
            "year_uncertain_flag": False,
        }
    # Jan-Mar: fiscal-year tables routinely contain BOTH carryovers from Jan-Mar of fy_start_year
    # (e.g. Bruce Mar 1911 in FY 1911-12) AND new casualties from Jan-Mar of fy_start_year+1!
    if allow_jan_mar_default:
        yr = fy_start_year + 1
        iso = None
        if day:
            try:
                iso = date(yr, mo, day).isoformat()
            except ValueError:
                pass
        return {
            "incident_year": yr,
            "incident_month": mo,
            "incident_day": day,
            "incident_date_iso": iso,
            "incident_date_precision": "day" if iso else "month",
            "year_source": f"table_period_{note_label}_jan_mar",
            "candidate_years": str(yr),
            "year_uncertain_flag": False,
        }
    return {
        "incident_year": None,
        "incident_month": mo,
        "incident_day": day,
        "incident_date_iso": None,
        "incident_date_precision": "month_day_year_ambiguous" if day else "month_year_ambiguous",
        "year_source": "ambiguous_jan_mar_fy_rollover",
        "candidate_years": f"{fy_start_year}|{fy_start_year+1}",
        "year_uncertain_flag": True,
    }


def _extract_location_from_event(event_text: str | None) -> str | None:
    if not event_text:
        return None
    # Typical: "On May 16, collided off Little Hope, N.S." or "Stranded—Wrangle Narrows, Alaska."
    m = re.search(
        r"\b(?:stranded|grounded|collided(?:\s+with\s+[^,.;]{2,35})?|foundered|sank|sunk|wrecked|burnt|burned|"
        r"capsized|went\s+ashore|ran\s+ashore|struck|touched|damaged|abandoned|lost|broke\s+away\s+from\s+her\s+moorings|"
        r"took\s+fire|caused\s+damages?\s+to\s+[^,.;]+?)\s+(?:(?:at|near|off|in|on|below|above|inside|outside|opposite|between|about)\s+)(.+?)(?:\.|$)",
        event_text,
        re.I,
    )
    if m:
        loc = m.group(1).strip(" .,;")
        # Trim trailing ", and ..." or "on entering..."
        loc = re.sub(r",?\s+(?:and\s+(?:was|upon|subsequently|one|two|\d)|on\s+entering|while\s+|during\s+).*$", "", loc, flags=re.I).strip(" .,;")
        if len(loc) >= 3:
            return loc
    # Dash pattern in 1913-inv: "Stranded—Wrangle Narrows, Alaska."
    m2 = re.match(
        r"^(?:Stranded|Grounded|Collided|Wrecked|Foundered|Sank|Capsized|Burnt|Touched|Damaged)\s*[\-—–:]+\s*(.+?)$",
        event_text.strip(),
        re.I,
    )
    if m2:
        return m2.group(1).strip(" .,;")
    # Special "On January 13, on Trinity ledge, bay of Fundy. Stranded..."
    m3 = re.search(r",\s+(?:on|at|near|off|in)\s+([A-Z][^.;]{3,80})", event_text)
    if m3:
        return m3.group(1).strip(" .,;")
    return None


def _base_record(
    sid: str,
    appendix_no: str,
    layout: str,
    pdf_start: int,
    pdf_end: int,
    pr_start: str | None,
    pr_end: str | None,
    seq_idx: int,
    vessel_raw: str | None,
    reg_port_raw: str | None,
    file_no_raw: str | None,
    event_text: str | None,
    proc_text: str | None,
    finding_text: str | None,
    dinfo: dict[str, Any],
    date_raw: str | None,
    inq_date_raw: str | None,
    inq_date_iso: str | None,
    inq_place_raw: str | None,
    location_raw: str | None,
    cause_harm: str | None,
    attrs: dict[str, Any],
    is_xref: bool = False,
    ocr_engine: str = "apple_vision_accurate_langcorr_per_col",
    verification_status: str = "extracted_vision_ocr_unverified",
    flags: list[str] | None = None,
    inquiry_type_override: str | None = None,
    vessel_verified: str | None = None,
    audit_note: str | None = None,
) -> dict[str, Any]:
    vol = VOLUME_BY_ID[sid]
    uid = f"{sid}:inq:{seq_idx:03d}"
    iy = dinfo.get("incident_year")
    iso = dinfo.get("incident_date_iso")
    cands = str(dinfo.get("candidate_years") or "")
    if is_xref:
        wstat = "cross_reference_row"
    elif iy is not None and iy > 1913:
        wstat = "post_1913"
    elif iso is not None and iso > CUTOFF_DATE_ISO:
        wstat = "post_1913"
    elif iy is None and "1914" in cands:
        wstat = "uncertain_year_straddles_cutoff"
    elif iy is None:
        wstat = "in_window_le_1913_year_ambiguous" if ("1914" not in cands and cands) else "year_unknown"
    else:
        wstat = "in_window_le_1913"

    fl = list(flags or [])
    if dinfo.get("year_uncertain_flag") and not is_xref:
        fl.append("incident_year_ambiguous")
    if is_xref:
        fl.append("cross_reference_row")
    v_eff = vessel_verified or vessel_raw
    inq_type = inquiry_type_override if inquiry_type_override is not None else (
        "cross_reference" if is_xref else _classify_inquiry_type(" ".join(x for x in (proc_text, finding_text) if x))
    )

    return {
        "record_uid": uid,
        "record_kind": "formal_or_preliminary_inquiry",
        "source_id": sid,
        "ia_identifier": vol.ia_identifier,
        "sessional_year": vol.sessional_year,
        "appendix_no": appendix_no,
        "table_layout": layout,
        "pdf_page_start": pdf_start,
        "pdf_page_end": pdf_end,
        "scandata_leaf_start": pdf_start - 1,
        "printed_page_start": pr_start,
        "printed_page_end": pr_end,
        "source_pdf_rel": f"data/raw/canada_inquiries/volumes/{vol.ia_identifier}/{vol.ia_identifier}.pdf",
        "ia_details_url": f"https://archive.org/details/{vol.ia_identifier}/page/n{pdf_start - 1}/mode/1up",
        "rights_class": vol.rights_class,
        "record_sha256": stable_hash(sid, pdf_start, seq_idx, vessel_raw, date_raw, event_text),
        "vessel_name_raw": vessel_raw,
        "vessel_name_verified": v_eff,
        "vessel_name_norm": norm_vessel_name(v_eff),
        "registered_port_raw": reg_port_raw,
        "file_number_raw": file_no_raw,
        "date_raw": date_raw,
        **dinfo,
        "window_status": wstat,
        "inquiry_type": inq_type,
        "inquiry_date_raw": inq_date_raw,
        "inquiry_date_iso": inq_date_iso,
        "inquiry_place_raw": inq_place_raw,
        "location_printed_raw": location_raw,
        "cause_harmonized": cause_harm,
        "is_cross_reference_row": is_xref,
        "event_text_raw": event_text,
        "inquiry_procedure_text_raw": proc_text,
        "deliberation_finding_text_raw": finding_text,
        **attrs,
        "ocr_engine": ocr_engine,
        "row_quality_flags": "|".join(fl) if fl else None,
        "has_quality_flag": bool(fl),
        "audit_note": audit_note,
        "verification_status": verification_status,
    }


def _parse_inquiry_date_and_place(proc_text: str | None, fy_start_year: int) -> tuple[str | None, str | None, str | None]:
    if not proc_text:
        return None, None, None
    dates = parse_all_dates(proc_text)
    inq_raw = None
    inq_iso = None
    if dates:
        # Prefer last date if multiple (e.g. preliminary then formal), or first if only one
        d0 = dates[-1]
        inq_raw = "; ".join(d["raw"] for d in dates)
        yr = d0["year"]
        if yr is None:
            yr = fy_start_year if d0["month"] >= 4 else fy_start_year + 1
        try:
            inq_iso = date(yr, d0["month"], d0["day"]).isoformat()
        except ValueError:
            inq_iso = None
    mp = re.search(r"\bheld\s+(?:at|in)\s+([A-Z][A-Za-z.\s']+?)(?:\s+on\b|\s+by\b|\s+before\b|,)", proc_text)
    place = mp.group(1).strip(" .,") if mp else None
    return inq_raw, inq_iso, place


# ---------------------------------------------------------------------------
# 1910: Appendix 16 (4-col, pdf p. 216, printed p. 208)
# ---------------------------------------------------------------------------
def parse_1910(gmap: dict, pmap: dict) -> list[dict[str, Any]]:
    sid, pno = "ca_marine_1910_p21", 216
    g = gmap[(sid, pno)]
    prec = pmap[(sid, pno)]
    cols_raw = json.loads((REPO_ROOT / g["col_ocr_json_path"]).read_text(encoding="utf-8"))["columns"]
    # Keep per-column raw OCR line list for matching raw text via file number / y-position
    col_lines = [_group_col_obs(cols_raw.get(str(ci), []), ci, 0.595, 0.93, y_tol=0.0065) for ci in range(4)]

    rows: list[dict[str, Any]] = []
    for seq, iso_str, d_pr, v_pr, fn_pr, occ_pr in AUDIT_1910_ROWS:
        yr, mo, dy = (int(p) for p in iso_str.split("-"))
        is_ditto = "[ditto]" in d_pr
        # Locate closest OCR line in Col 2 matching file number digits (to preserve OCR raw vessel/date)
        fn_digits = re.sub(r"\D", "", fn_pr or "")
        match_y = None
        for l in col_lines[2]:
            if fn_digits and fn_digits in re.sub(r"\D", "", l["clean"]):
                match_y = l["yc"]
                break
        v_ocr = v_pr
        d_ocr = d_pr
        if match_y is not None:
            near_v = " ".join(l["clean"] for l in col_lines[1] if abs(l["yc"] - match_y) <= 0.008).strip()
            near_d = " ".join(l["text"] for l in col_lines[0] if abs(l["yc"] - match_y) <= 0.008).strip()
            if near_v:
                v_ocr = near_v
            if near_d:
                d_ocr = near_d

        dinfo = {
            "incident_year": yr,
            "incident_month": mo,
            "incident_day": dy,
            "incident_date_iso": iso_str,
            "incident_date_precision": "day",
            "year_source": "printed_year_subheader_verified",
            "candidate_years": str(yr),
            "year_uncertain_flag": False,
        }
        # STRICT: do NOT tag stranding from bare 'Beach' / 'Reefs' place names!
        cause = _safe_cause(occ_pr, require_explicit_verb=True)
        attrs = _extract_attributes_separated(occ_pr, None)
        note = "AI-visually verified against 1910v44i11p21_0659/p216.jpg (pr. 208)."
        if is_ditto:
            note += f" Printed date uses ditto mark ({d_pr}); raw Col 0 OCR={d_ocr!r}."
        if occ_pr and any(w in occ_pr.lower() for w in ("beach", "reef")) and cause is None:
            note += " Place name contains Beach/Reef without explicit casualty verb; cause kept NULL."
        rows.append(
            _base_record(
                sid, "16", "4col_list_1910", pno, pno, prec.get("printed_page_ia"), prec.get("printed_page_ia"),
                seq, v_ocr, None, fn_pr, occ_pr, "Held by Capt. Spain (1908-09 cover list)", None,
                dinfo, d_pr, None, None, None, occ_pr, cause, attrs,
                inquiry_type_override="unspecified",
                vessel_verified=v_pr,
                ocr_engine="apple_vision_per_col_plus_ai_visual_audit",
                verification_status="ai_visually_verified_against_scan",
                audit_note=note,
            )
        )
    return rows


# ---------------------------------------------------------------------------
# Generic 3-col parser: 1911 (pp. 219-221), 1914 (pp. 191-195), 1915 (pp. 183-186)
# Uses IA _djvu.xml word bboxes for Col 2 (Remarks) — vastly cleaner prose and
# exact hanging-indent row starts on these upright pages — paired with per-column
# Vision OCR for Col 0 & Col 1 (with _djvu.xml fallback when Col 0 OCR drops a name).
# ---------------------------------------------------------------------------
def _load_djvu_page_words(ia_id: str, pdf_pages: set[int]) -> dict[int, list[dict[str, Any]]]:
    xmlp = REPO_ROOT / "data" / "raw" / "canada_inquiries" / "volumes" / ia_id / f"{ia_id}_djvu.xml"
    out: dict[int, list[dict[str, Any]]] = {}
    if not xmlp.exists():
        return out
    max_p = max(pdf_pages)
    idx = 0
    for _, elem in ET.iterparse(xmlp, events=("end",)):
        if elem.tag == "OBJECT":
            idx += 1
            if idx in pdf_pages:
                W = max(1, int(elem.attrib.get("width", 1)))
                H = max(1, int(elem.attrib.get("height", 1)))
                lines_out: list[dict[str, Any]] = []
                for li in elem.iter("LINE"):
                    words: list[tuple[float, float, float, float, str]] = []
                    for w in li.iter("WORD"):
                        t = (w.text or "").strip()
                        if not t:
                            continue
                        parts = [int(v) for v in w.attrib.get("coords", "0,0,0,0").split(",")[:4]]
                        x0, y1, x1, y0 = parts[0] / W, parts[1] / H, parts[2] / W, parts[3] / H
                        words.append((x0, y0, x1, y1, t))
                    if words:
                        lines_out.append({
                            "x0": min(z[0] for z in words),
                            "y0": min(z[1] for z in words),
                            "x1": max(z[2] for z in words),
                            "y1": max(z[3] for z in words),
                            "yc": 0.5 * (min(z[1] for z in words) + max(z[3] for z in words)),
                            "words": words,
                            "text": " ".join(z[4] for z in words),
                        })
                out[idx] = lines_out
            if idx >= max_p:
                elem.clear()
                break
            elem.clear()
    return out


def parse_3col_table(
    sid: str, appendix_no: str, layout: str, pdf_pages: list[int], fy_start_year: int,
    gmap: dict, pmap: dict, default_y_start: float = 0.195,
) -> list[dict[str, Any]]:
    ia_id = VOLUME_BY_ID[sid].ia_identifier
    djvu_pages = _load_djvu_page_words(ia_id, set(pdf_pages))
    rows: list[dict[str, Any]] = []
    for pno in pdf_pages:
        g = gmap[(sid, pno)]
        prec = pmap[(sid, pno)]
        cols_raw = json.loads((REPO_ROOT / g["col_ocr_json_path"]).read_text(encoding="utf-8"))["columns"]
        rules = g["grid"]["rule_x_mid"]  # [r0, r1]
        r0, r1 = float(rules[0]), float(rules[1])
        orig_ocr = json.loads((REPO_ROOT / prec["ocr_json_path"]).read_text(encoding="utf-8"))
        hdr_ys = [
            l["y1"] for l in orig_ocr.get("lines", [])
            if 0.12 <= l["y0"] <= 0.215 and len(l["text"].strip()) <= 35
            and any(k in l["text"].lower() for k in ("name of ship", "names of ship", "where", "registered", "remarks"))
        ]
        y_start = (max(hdr_ys) + 0.012) if hdr_ys else default_y_start
        y_start = max(0.16, min(0.228, y_start))
        y_end = 0.945

        col_lines = [_group_col_obs(cols_raw.get(str(ci), []), ci, y_start, y_end, y_tol=0.0065) for ci in range(3)]

        # Build clean Col 2 lines (and Col 0/1 fallback lines) from _djvu.xml using exact rule x-boundaries
        dlines = djvu_pages.get(pno, [])
        dj_c0: list[dict[str, Any]] = []
        dj_c1: list[dict[str, Any]] = []
        dj_c2: list[dict[str, Any]] = []
        for dl in dlines:
            if not (y_start <= dl["yc"] <= y_end):
                continue
            # Filter footer signature marks like '21-12'
            if re.fullmatch(r"21\s*[\-—–]\s*1\d.*", dl["text"].strip()):
                continue
            w0, w1, w2 = [], [], []
            for x0, y0, x1, y1, tok in dl["words"]:
                # Ignore pure dot leaders
                if re.fullmatch(r"[\.,•·_]+", tok):
                    continue
                xc = 0.5 * (x0 + x1)
                # Handle fused token straddling r0 (e.g. 'TraverseOttawa,')
                if x0 < r0 - 0.004 and x1 > r0 + 0.015:
                    m_fuse = re.search(r"([a-z])([A-Z][a-z]+)", tok)
                    if m_fuse:
                        w0.append((x0, y0, r0, y1, tok[:m_fuse.start() + 1]))
                        w1.append((r0, y0, x1, y1, tok[m_fuse.start() + 1:]))
                        continue
                if xc < r0 - 0.002:
                    w0.append((x0, y0, x1, y1, tok))
                elif xc < r1 - 0.003:
                    w1.append((x0, y0, x1, y1, tok))
                else:
                    w2.append((x0, y0, x1, y1, tok))
            for bucket, ws in ((dj_c0, w0), (dj_c1, w1), (dj_c2, w2)):
                if ws:
                    txt = strip_dot_leaders(" ".join(z[4] for z in ws))
                    if txt:
                        bucket.append({
                            "x0": ws[0][0], "y0": min(z[1] for z in ws),
                            "y1": max(z[3] for z in ws), "yc": 0.5 * (min(z[1] for z in ws) + max(z[3] for z in ws)),
                            "text": " ".join(z[4] for z in ws), "clean": txt,
                        })

        dj_c2.sort(key=lambda z: (z["yc"], z["x0"]))
        # Merge adjacent _djvu.xml fragments on the same horizontal line (e.g. '(' and 'n June 19' on 1911 p221)
        merged_c2: list[dict[str, Any]] = []
        for l in dj_c2:
            if merged_c2 and abs(l["yc"] - merged_c2[-1]["yc"]) <= 0.005:
                prev_m = merged_c2[-1]
                prev_m["x0"] = min(prev_m["x0"], l["x0"])
                prev_m["y0"] = min(prev_m["y0"], l["y0"])
                prev_m["y1"] = max(prev_m["y1"], l["y1"])
                prev_m["yc"] = 0.5 * (prev_m["y0"] + prev_m["y1"])
                prev_m["text"] = (prev_m["text"] + " " + l["text"]).strip()
                prev_m["clean"] = strip_dot_leaders(prev_m["text"])
            else:
                merged_c2.append(dict(l))
        dj_c2 = merged_c2

        # Normalize leading rule-touching 'On' OCR artifacts only for anchor detection (keep raw text verbatim)
        re_entry_start = re.compile(
            r"^(?:[\(\[\|lIi'’`]\s*On\b|[\(\[]\s*n\b|On\s|In\s|See\s+under\b|See\s+[\"'])",
        )
        re_month_start = re.compile(
            r"^(?:[\(\[]\s*n\s+)?(?:Jan|Feb|Mar|Apr|Ajiril|May|June|July|Aug|Sept|Oct|Nov|Dec)\b",
        )
        flush_xs = [l["x0"] for l in dj_c2 if re_entry_start.match(l["clean"]) and l["x0"] >= r1 + 0.003]
        if len(flush_xs) < 3:
            flush_xs = [l["x0"] for l in dj_c2 if (re_entry_start.match(l["clean"]) or re_month_start.match(l["clean"])) and l["x0"] >= r1 + 0.003]
        left_margin = sorted(flush_xs)[min(1, len(flush_xs) - 1)] if flush_xs else (r1 + 0.004)
        anchors: list[float] = []
        for idx_l, l in enumerate(dj_c2):
            cl = l["clean"]
            is_flush = (l["x0"] - left_margin) <= 0.018
            if is_flush and re_entry_start.match(cl):
                anchors.append(l["yc"])
            elif is_flush and re_month_start.match(cl) and (sid == "ca_marine_1911_p21" and pno == 221):
                if idx_l == 0 or re.search(r"[\.\!\?\"'”]$", dj_c2[idx_l - 1]["clean"]):
                    anchors.append(l["yc"])
            elif is_flush and any(abs(v["yc"] - l["yc"]) <= 0.009 for v in (dj_c0 or col_lines[0])):
                if idx_l == 0 or re.search(r"[\.\!\?\"'”]$", dj_c2[idx_l - 1]["clean"]):
                    anchors.append(l["yc"])
        # For 1911 p221 (where ABBYY clipped leading 'On' against rule r1), also anchor any flush-left Col 0 ship name
        if sid == "ca_marine_1911_p21" and pno == 221:
            c0_all = sorted(dj_c0, key=lambda z: z["yc"])
            if c0_all:
                c0_left = min(z["x0"] for z in c0_all)
                for v in c0_all:
                    if (v["x0"] - c0_left) <= 0.008 and not any(abs(v["yc"] - ay) <= 0.018 for ay in anchors):
                        # Pair with the first Col 2 line at or just below v["yc"] (within 0.014)
                        cands2 = [l["yc"] for l in dj_c2 if -0.008 <= (l["yc"] - v["yc"]) <= 0.015]
                        anchors.append(min(cands2) if cands2 else v["yc"])
        anchors.sort()
        dedup: list[float] = []
        for ay in anchors:
            if not dedup or (ay - dedup[-1]) >= 0.013:
                dedup.append(ay)

        for k, ay in enumerate(dedup):
            ry0 = y_start if k == 0 else ay - 0.0052
            ry1 = y_end if k == len(dedup) - 1 else dedup[k + 1] - 0.0052
            # Col 0 & Col 1 from per-column Vision OCR, falling back to _djvu.xml when empty
            vc0 = [l for l in col_lines[0] if ry0 <= l["yc"] < ry1 and l["clean"]]
            vc1 = [l for l in col_lines[1] if ry0 <= l["yc"] < ry1 and l["clean"]]
            dc0 = [l for l in dj_c0 if ry0 <= l["yc"] < ry1]
            dc1 = [l for l in dj_c1 if ry0 <= l["yc"] < ry1]
            dc2 = [l for l in dj_c2 if ry0 <= l["yc"] < ry1]
            v_ocr = _dehyphen(strip_dot_leaders(" ".join(l["clean"] for l in vc0))) or None
            v_dj = _dehyphen(strip_dot_leaders(" ".join(l["clean"] for l in dc0))) or None
            v_raw = v_ocr or v_dj
            rp_raw = _dehyphen(strip_dot_leaders(" ".join(l["clean"] for l in (vc1 if vc1 else dc1)))) or None
            rem_raw = _dehyphen(strip_dot_leaders(" ".join(l["clean"] for l in dc2))) or None
            if not v_raw and not rem_raw:
                continue
            # Prefer clean _djvu.xml vessel name when Vision OCR had Cyrillic/garbled italic or dropped words (1911/1915)
            v_ver = v_dj if (v_dj and v_ocr and (any(ord(c) > 127 for c in v_ocr) or len(v_ocr) < len(v_dj) * 0.65)) else (v_raw or v_dj)
            if v_ocr is None and v_dj:
                v_ver = v_dj

            is_xref = bool(rem_raw and re.match(r"^See\s+(?:under\b|[\"'])", rem_raw, re.I))
            ev_txt, proc_txt, find_txt = _split_remarks_3part(rem_raw) if not is_xref else (rem_raw, None, None)

            dates_ev = parse_all_dates(ev_txt or "") if not is_xref else []
            date_raw = None
            mo = day = exp_yr = None
            if dates_ev:
                d0 = dates_ev[0]
                date_raw, mo, day, exp_yr = d0["raw"], d0["month"], d0["day"], d0["year"]
            elif not is_xref:
                mm = re.search(
                    r"\b(?:In|On)\s+(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\b\.?(?:[,\s]+(\d{4}))?",
                    ev_txt or "",
                    re.I,
                )
                if mm:
                    date_raw = mm.group(0)
                    mo = norm_month(mm.group(1))
                    exp_yr = int(mm.group(2)) if mm.group(2) else None

            inq_raw, inq_iso, inq_place = _parse_inquiry_date_and_place(proc_txt, fy_start_year) if not is_xref else (None, None, None)
            if is_xref:
                dinfo = {
                    "incident_year": None, "incident_month": None, "incident_day": None,
                    "incident_date_iso": None, "incident_date_precision": "none",
                    "year_source": "cross_reference_row", "candidate_years": "", "year_uncertain_flag": False,
                }
            else:
                dinfo = _resolve_fy_date(mo, day, exp_yr, fy_start_year, allow_jan_mar_default=False, note_label=f"fy{fy_start_year}_{fy_start_year+1}")
                # Check explicit constraint from inquiry date in same FY
                if dinfo["year_uncertain_flag"] and inq_iso and mo and 1 <= mo <= 3:
                    inq_y = int(inq_iso[:4])
                    inq_m = int(inq_iso[5:7])
                    # An Apr-Dec inquiry in fy_start_year proves a Jan-Mar casualty occurred in fy_start_year!
                    # (e.g. 1915 Mastodon Jan 28, inq April 25, 1913 -> 1913-01-28; 1914 Monitor Mar 26, inq June 20 -> 1912-03-26)
                    if inq_y == fy_start_year and inq_m >= 4:
                        dinfo = _resolve_fy_date(mo, day, fy_start_year, fy_start_year)
                        dinfo["year_source"] = f"constrained_by_apr_dec_inquiry_in_{fy_start_year}"
                    elif inq_y == fy_start_year + 1 and inq_m <= 3 and inq_m >= mo:
                        # A Jan-Mar inquiry held within FY fy_start_year-(fy_start_year+1) on a Jan-Mar casualty of same quarter
                        # (e.g. 1915 Cobequid Jan 13 inq Feb 19-20 -> 1914-01-13; Vadso Feb 3 inq Feb 20 -> 1914-02-03; City of Sydney Mar 17 inq Mar 23-24 -> 1914-03-17)
                        dinfo = _resolve_fy_date(mo, day, fy_start_year + 1, fy_start_year)
                        dinfo["year_source"] = f"constrained_by_same_quarter_fy_inquiry_{fy_start_year+1}"

            loc = _extract_location_from_event(ev_txt) if not is_xref else None
            cause = _safe_cause((ev_txt or "") + " " + (v_ver or "")) if not is_xref else None
            attrs = _extract_attributes_separated(ev_txt, find_txt, proc_txt) if not is_xref else _extract_attributes_separated(None, None)
            rows.append(
                _base_record(
                    sid, appendix_no, layout, pno, pno, prec.get("printed_page_ia"), prec.get("printed_page_ia"),
                    len(rows) + 1, v_raw, rp_raw, None, ev_txt, proc_txt, find_txt,
                    dinfo, date_raw, inq_raw, inq_iso, inq_place, loc, cause, attrs, is_xref=is_xref,
                    vessel_verified=v_ver,
                    ocr_engine="ia_djvu_xml_col2_plus_vision_per_col_01",
                )
            )
    return rows


# ---------------------------------------------------------------------------
# 1912 (5-col, pp. 213-214) and 1913 (6-col rotated, pp. 196-198)
# ---------------------------------------------------------------------------
def parse_5or6_col(
    sid: str, appendix_no: str, layout: str, n_cols: int, pdf_pages: list[int],
    fy_start_year: int, gmap: dict, pmap: dict,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for pno in pdf_pages:
        g = gmap[(sid, pno)]
        prec = pmap[(sid, pno)]
        cols_raw = json.loads((REPO_ROOT / g["col_ocr_json_path"]).read_text(encoding="utf-8"))["columns"]
        orig_ocr = json.loads((REPO_ROOT / prec["ocr_json_path"]).read_text(encoding="utf-8"))
        hdr_ys = [
            l["y1"] for l in orig_ocr.get("lines", [])
            if 0.12 <= l["y0"] <= 0.195 and len(l["text"].strip()) <= 32
            and any(k in l["text"].lower() for k in ("date of", "name of ship", "registered port", "where casualty", "investigation", "result"))
        ]
        y_start = (max(hdr_ys) + 0.015) if len(hdr_ys) >= 2 else 0.04
        if len(hdr_ys) >= 2:
            y_start = max(0.16, min(0.215, y_start))
        y_end = 0.945

        col_lines = [_group_col_obs(cols_raw.get(str(ci), []), ci, y_start, y_end, y_tol=0.006) for ci in range(n_cols)]
        # Stop ONLY before the all-caps signature 'L. A. DEMERS' on 1912 p214 (NOT 'by Capt. Demers' in Trym!)
        if sid == "ca_marine_1912_p21" and pno == 214:
            for l in col_lines[n_cols - 1]:
                if re.search(r"L\.\s*A\.\s*DEMERS", l["clean"]):
                    y_end = l["y0"] - 0.01
                    break
            col_lines = [[l for l in cl if l["yc"] <= y_end] for cl in col_lines]

        anchors: list[float] = []
        for l in col_lines[0]:
            cl = re.sub(r"^[•·\*\.:\s]+", "", l["clean"]).strip()
            ft = re.sub(r"[^a-z]", "", cl.split()[0].lower()) if cl.split() else ""
            if cl and (MONTH_START_RE.match(cl) or ft in FUZZY_MONTH_MAP or re.search(r"\d{1,2}", cl)):
                anchors.append(l["yc"])
        # Corroborate with flush-left Col 1 ship names in case a date was dropped
        for l in col_lines[1]:
            if l["clean"] and l["x0"] < 0.15 and not any(abs(l["yc"] - ay) <= 0.012 for ay in anchors):
                if re.match(r"^[A-Z]", l["clean"]) and not re.match(r"^(?:Launch|Wolfe|Olaf|garry|ward|stad|unna|City|Gaut|Prince|Charlotte|ners|and\b)", l["clean"]):
                    if any(abs(r3["yc"] - l["yc"]) <= 0.010 for r3 in col_lines[3]):
                        anchors.append(l["yc"])
        anchors.sort()
        dedup: list[float] = []
        for ay in anchors:
            if not dedup or (ay - dedup[-1]) >= 0.0105:
                dedup.append(ay)

        for k, ay in enumerate(dedup):
            ry0 = y_start if k == 0 else max(ay - 0.0058, 0.5 * (dedup[k - 1] + ay))
            ry1 = y_end if k == len(dedup) - 1 else max(dedup[k + 1] - 0.0058, 0.5 * (ay + dedup[k + 1]))
            rc = [[l for l in col_lines[ci] if ry0 <= l["yc"] < ry1] for ci in range(n_cols)]
            d_raw = strip_dot_leaders(" ".join(l["text"] for l in rc[0])) or None
            v_raw = _dehyphen(strip_dot_leaders(" ".join(l["clean"] for l in rc[1] if l["clean"]))) or None
            rp_raw = _dehyphen(strip_dot_leaders(" ".join(l["clean"] for l in rc[2] if l["clean"]))) or None
            ev_raw = _dehyphen(strip_dot_leaders(" ".join(l["clean"] for l in rc[3] if l["clean"]))) or None
            inv_raw = _dehyphen(strip_dot_leaders(" ".join(l["clean"] for l in rc[4] if l["clean"]))) or None
            res_raw = _dehyphen(strip_dot_leaders(" ".join(l["clean"] for l in rc[5] if l["clean"]))) if n_cols == 6 else None
            if not v_raw and not ev_raw:
                continue

            mo = day = None
            rflags: list[str] = []
            if d_raw:
                d_cl = re.sub(r"^[•·\*\.:\s]+", "", d_raw).strip()
                mm = MONTH_START_RE.match(d_cl)
                if mm:
                    mo = norm_month(mm.group(1))
                    md = re.match(r"^(\d{1,2})\b", d_cl[mm.end():].strip(" .,"))
                    if md and 1 <= int(md.group(1)) <= 31:
                        day = int(md.group(1))
                else:
                    rflags.append("date_month_ocr_fuzzy_or_unparsed")

            dinfo = _resolve_fy_date(mo, day, None, fy_start_year, allow_jan_mar_default=False, note_label=f"fy{fy_start_year}_{fy_start_year+1}")
            loc = _extract_location_from_event(ev_raw)
            cause = _safe_cause(ev_raw)
            attrs = _extract_attributes_separated(ev_raw, res_raw, inv_raw)
            # Classify inquiry_type STRICTLY from Col 4 (inv_raw), never from Col 5 Result!
            itype = _classify_inquiry_type(inv_raw)
            rows.append(
                _base_record(
                    sid, appendix_no, layout, pno, pno, prec.get("printed_page_ia"), prec.get("printed_page_ia"),
                    len(rows) + 1, v_raw, rp_raw, None, ev_raw, inv_raw, res_raw,
                    dinfo, d_raw, None, None, None, loc, cause, attrs,
                    inquiry_type_override=itype,
                    flags=rflags,
                )
            )
    return rows


# ---------------------------------------------------------------------------
# 1909: Appendix 17 full verbatim judgments (pdf pp. 215-236, pr. 205-226)
# ---------------------------------------------------------------------------
# Exact visually verified case list and judgment boundaries in 1909v43i12p21_0579 _djvu.xml
CASES_1909: list[tuple[str, str, int, int, str]] = [
    ("SS. Mary", "judgment", 218, 219, r"SS\.\s*['’]?\s*MARY"),
    ("C.P.R. SS. Montrose", "judgment", 219, 220, r"SS\.\s*[\*‘'■]+\s*MONTROSE"),
    ("S.S. Lurline", "judgment", 220, 221, r"S\.S\.\s*['’]?\s*LURLINE"),
    ("S.S. Montreal", "judgment", 222, 222, r"S\.S\.\s*['’]?\s*MONTREAL"),
    ("C.G.S. Montcalm", "judgment", 222, 223, r"JUDGMENT\s+re\s+STRANDING\s+OF\s+THE\s+C\.G\.S\.\s*['’]?\s*MONTCALM"),
    ("SS. Mount Temple", "judgment", 223, 224, r"DECISION\s+OF\s+THE\s+COMMISSIONER.*MOUNT\s+TEMPLE"),
    ("SS. Yarmouth", "judgment", 224, 224, r"JUDGMENT\s+re\s+STRANDING\s+OF\s+THE\s+SS\.\s*['’]?\s*YARMOUTH"),
    ("SS. Kildona", "judgment", 224, 225, r"IN\s+THE\s+MATTER\s+O[FP]\s+THE\s+FORMAL.*KILDONA"),
    ("SS. Basutoland", "listed_no_judgment_printed", 215, 215, ""),
    ("SS. Lansdowne", "judgment", 225, 225, r"FINDING\s+IN\s+ST.*LANSDOWNE"),
    ("S.S. Coban", "judgment", 225, 226, r"S\.S\.\s*['’]?\s*CO[BH]AN\s+CASUALTY"),
    ("SS. Cassandra and John Lambert", "judgment", 226, 227, r"SS\.\s*['’]?\s*CASSANDRA.*JOHN\s+LAMBERT"),
    ("SS. Martha and Eureka", "listed_no_judgment_printed", 215, 215, ""),
    ("SS. Prescott and Havana", "judgment", 228, 229, r"SS\.?\s+PRESCOTT\s+AND\s+HA[VY]A"),
    ("SS. Senlac and Rosalind", "judgment", 229, 230, r"JUDGMENT\s+IN\s+THE\s*['’]?\s*ROSALIND.*SEN\s*LAC"),
    ("SS. Prince George and Barque Lowwood", "judgment", 230, 232, r"SS\.\s*['’]?\s*PRI[NK]CE\s+GEORGE.*LOWWOOD"),
    ("SS. Imperial and Barge Germaine", "judgment", 232, 233, r"JUDGMENT\s+[imn]+\s+IMPERIAL\s+AND\s+GERMAINE"),
    ("SS. Mongolian and Hurona", "listed_held_in_great_britain", 215, 215, ""),
    ("SS. Charmer and Tartar", "judgment", 233, 233, r"SS\.\s*['’]?\s*CHARMER[\-\s]*TARTAR"),
    ("SS. Norwalk and Barge Jett", "judgment", 233, 234, r"SS\.\s*['’]?\s*NORWALK.*JETT"),
    ("SS. Jessie Hume and Corinne", "judgment", 235, 236, r"SS\.\s*['’]?\s*JESSIE\s+HUME.*COR"),
    ("C.G.S. Vigilant and Nettie B.", "judgment", 236, 236, r"REFERE[NX]CE\s*['’]?\s*NETTIE\s*B"),
]

RE_DELIB_PARA = re.compile(
    r"^(?:The\s+court\s+(?:is|considers|therefore|finds\s+that|cannot\s+exonerate|desires\s+to|takes\s+into|"
    r"is\s+unable|censures|exonerates|recommends|is,?\s+therefore|in\s+this\s+case\s+is\s+of\s+opinion)|"
    r"In\s+(?:my|the)\s+opinion|My\s+opinion\s+is|On\s+the\s+foregoing\s+grounds|"
    r"Taking\s+all\s+the\s+above|As\s+far\s+as\s+the\s+court|At\s+the\s+same\s+time\s+the\s+court|"
    r"The\s+master\s+of\s+the\s+John\s+Lambert\s+does\s+not|We\s+deem\s+it\s+our\s+duty|"
    r"In\s+this\s+matter\s+there\s+having|There\s+is\s+no\s+doubt\s+that\s+the\s+fault|"
    r"Captain\s+\w+\s+and\s+his\s+officers\s+are\s+therefore\s+exonerated|"
    r"From\s+the\s+foregoing\s+facts|The\s+court\s+therefore|The\s+latter\s+I\s+am\s+inclined|"
    r"If\s+this\s+be\s+not\s+the\s+cause|\([1-8]\)|(?:First|Second|Third|Fourth|Fifth)\.\s*—)",
    re.I,
)


def _load_1909_paragraphs() -> list[tuple[int, str]]:
    """Return list of (pdf_page, paragraph_text) from 1909 _djvu.xml for pp. 218-236, stripping running headers."""
    ia = VOLUME_BY_ID["ca_marine_1909_p21"].ia_identifier
    xmlp = REPO_ROOT / "data" / "raw" / "canada_inquiries" / "volumes" / ia / f"{ia}_djvu.xml"
    paras: list[tuple[int, str]] = []
    idx = 0
    for _, elem in ET.iterparse(xmlp, events=("end",)):
        if elem.tag == "OBJECT":
            idx += 1
            if 218 <= idx <= 236:
                for p in elem.iter("PARAGRAPH"):
                    words = [w.text.strip() for w in p.iter("WORD") if w.text and w.text.strip()]
                    txt = re.sub(r"\s+", " ", " ".join(words)).strip()
                    if not txt:
                        continue
                    if re.fullmatch(r"\d{3}", txt):
                        continue
                    if re.match(r"^(?:8-9\s+EDWARD\s+VII|.*SESSIONAL\s+PAPER|.*S\"HSSIONAL\s+PAPER|.*MARINE\s+A[NX2f]D|.*AR1NE\s+AND|.*IN?VESTIGATIO|.*XVESTIGATIO|.*IXVESTIGATIO|.*EISTIGATIO|WIRELESS\s+TELEGRAPH\s+STATIONS|21[—\-]\s*1\d.*)$", txt, re.I):
                        continue
                    paras.append((idx, txt))
            elif idx > 236:
                elem.clear()
                break
            elem.clear()
    return paras


def parse_1909(pmap: dict) -> list[dict[str, Any]]:
    sid = "ca_marine_1909_p21"
    paras = _load_1909_paragraphs()
    # Find starting paragraph index for each judgment
    j_starts: list[tuple[int, int]] = []  # (case_idx, para_idx)
    for ci, (_, kind, p0, p1, pat) in enumerate(CASES_1909):
        if kind != "judgment":
            continue
        found = None
        # Also allow 2 consecutive paragraphs to match (e.g. Mount Temple title splits across 2 lines)
        for pi, (pg, txt) in enumerate(paras):
            if p0 <= pg <= p1:
                comb = txt + " " + (paras[pi + 1][1] if pi + 1 < len(paras) else "")
                if re.search(pat, txt, re.I) or (ci == 5 and re.search(pat, comb, re.I)):
                    found = pi
                    break
        if found is None:
            raise RuntimeError(f"Could not locate 1909 judgment heading for {CASES_1909[ci][0]} ({pat})")
        j_starts.append((ci, found))
    j_starts.sort(key=lambda x: x[1])
    span_by_ci: dict[int, tuple[int, int]] = {}
    for pos, (ci, pi) in enumerate(j_starts):
        end_pi = j_starts[pos + 1][1] if pos + 1 < len(j_starts) else len(paras)
        span_by_ci[ci] = (pi, end_pi)

    rows: list[dict[str, Any]] = []
    for ci, (vessel_label, kind, p0, p1, _) in enumerate(CASES_1909):
        if kind != "judgment":
            note = (
                "Listed in Appendix No. 17 cover letter (p. 205); investigation held in Great Britain (no judgment attached)."
                if kind == "listed_held_in_great_britain"
                else "Listed in Appendix No. 17 cover letter (p. 205), but no judgment text is printed in Appendix No. 17."
            )
            dinfo = {
                "incident_year": None, "incident_month": None, "incident_day": None,
                "incident_date_iso": None, "incident_date_precision": "none",
                "year_source": "cover_list_only", "candidate_years": "1907|1908", "year_uncertain_flag": True,
            }
            cause = "collision" if kind != "listed_no_judgment_printed" or "Martha" in vessel_label else None
            rows.append(
                _base_record(
                    sid, "17", kind, 215, 215, "205", "205", ci + 1,
                    vessel_label, None, None, note, note, None, dinfo, None,
                    None, None, "Great Britain" if "great_britain" in kind else None,
                    None, cause, _extract_attributes_separated(None, None),
                    ocr_engine="ia_djvu_xml_verified",
                    flags=[kind],
                )
            )
            continue

        pi0, pi1 = span_by_ci[ci]
        block = [paras[k][1] for k in range(pi0 + 1, pi1)]
        # Drop trailing signature lines ('O. G. V. SPAIN', 'Wreck Commissioner', 'We concur', assessor lines)
        body: list[str] = []
        for t in block:
            if re.match(r"^(?:[O0]\.?,?\s*G\.?\s*[VY]\.?\s*SPA[IL]N|Wrec[hkc]l?\s+Commiss|We\s+concur|I\s+co[hn]dur|\(Sgd\.?\)|Assessors?\.?$|Commissioner\.?$|mers\.?$|James\s+(?:J\.\s*)?[ER]ile|ARC.*Reid|Charles\s+A\.\s+Raymond|W\.\s+A\.\s+Wiggins|WiLBROD|Neil\s+Hall|A\.\s+Hawkett|Superintendent\s+of\s+Pilots|Master\s+Mariner|Branch\s+Pilot)", t, re.I):
                continue
            # Also skip second line of Mount Temple heading
            if ci == 5 and re.match(r"^SS\.\s*[\*■'\s]+MOUNT\s+TEMPLE", t, re.I):
                continue
            body.append(_dehyphen(t))

        ev_paras: list[str] = []
        delib_paras: list[str] = []
        for idx_b, t in enumerate(body):
            # Coban (1) (2) (3) are factual; (4)-(8) are findings/recommendations
            if "Coban" in vessel_label and re.match(r"^\([123]\)", t):
                ev_paras.append(t)
            elif "Lansdowne" in vessel_label and idx_b <= 2:
                ev_paras.append(t)
            elif RE_DELIB_PARA.match(t) and not re.match(r"^The\s+court,?\s+(?:after\s+reviewing|on\s+the\s+termination|having\s+carefully)", t, re.I):
                delib_paras.append(t)
            elif idx_b > 0 and delib_paras and not re.match(r"^(?:When\s+the\s+captain|While\s+this\s+second|The\s+facts\s+of|Tuesday\s+morning|James\s+Ross|The\s+result\s+was|The\s+collision\s+occurred|The\s+first\s+indication|The\s+two\s+men|At\s+about\s+5)", t, re.I):
                delib_paras.append(t)
            else:
                ev_paras.append(t)

        ev_txt = "\n".join(ev_paras).strip() or None
        delib_txt = "\n".join(delib_paras).strip() or None
        full_txt = "\n".join(body)
        # Extract inquiry procedure sentences from full_txt if present
        proc_sents = [s for s in split_sentences(full_txt) if RE_INQUIRY_SENT.search(s)]
        proc_txt = " ".join(proc_sents[:2]).strip() or "Formal investigation (Appendix No. 17 judgment)"

        # Extract dates from event text (full year required unless "last" / relative to fall 1906)
        dates = parse_all_dates(ev_txt or full_txt)
        date_raw = None
        dinfo = {
            "incident_year": None, "incident_month": None, "incident_day": None,
            "incident_date_iso": None, "incident_date_precision": "none",
            "year_source": "undated_in_judgment", "candidate_years": "1907|1908", "year_uncertain_flag": True,
        }
        # Prefer explicit 4-digit year 1906-1908
        for d0 in dates:
            if d0["year"] in (1906, 1907, 1908):
                # Skip "In the fall of 1906" / "1884" / "1905"
                if "Sovereign" in (ev_txt or "") and d0["year"] == 1906:
                    continue
                date_raw = d0["raw"]
                dinfo = _resolve_fy_date(d0["month"], d0["day"], d0["year"], 1907)
                break
        if dinfo["incident_year"] is None and dates:
            # e.g. 'March 28' (Mary, after fall 1906), '24 May' (Cassandra, 'May last' = 1907), '2nd July last' (Prescott = 1907)
            d0 = dates[0]
            date_raw = d0["raw"]
            if "1906" in full_txt and d0["month"] == 3 and "Mary" in vessel_label:
                dinfo = _resolve_fy_date(3, 28, 1907, 1907)
                dinfo["year_source"] = "following_fall_1906_in_text"
                dinfo["incident_date_precision"] = "day_range_28_or_29"
            elif "last" in (ev_txt or "") and d0["month"] in (5, 7) and any(k in vessel_label for k in ("Cassandra", "Prescott")):
                dinfo = _resolve_fy_date(d0["month"], d0["day"], 1907, 1907)
                dinfo["year_source"] = "relative_last_in_1907_08_report"
            else:
                dinfo = _resolve_fy_date(d0["month"], d0["day"], None, 1907)

        # Normalize cause
        if "Cassandra" in vessel_label:
            cause = "navigation_rule_contravention_no_collision"
        elif any(k in vessel_label for k in ("Mary",)):
            cause = "ice"
        elif any(k in vessel_label for k in ("Prescott", "Senlac", "Prince George", "Imperial", "Charmer", "Norwalk", "Jessie Hume", "Vigilant")):
            cause = "collision"
        else:
            cause = "stranding_or_grounding"

        loc = _extract_location_from_event(ev_txt)
        attrs = _extract_attributes_separated(ev_txt, delib_txt, proc_txt)
        rec = _base_record(
            sid, "17", "full_judgment_narrative_1909", p0, p1,
            str(p0 - 10), str(p1 - 10), ci + 1,
            vessel_label, None, None, ev_txt, proc_txt, delib_txt,
            dinfo, date_raw, None, None, None, loc, cause, attrs,
            ocr_engine="ia_djvu_xml",
        )
        # Apply AI-visual audit layer (preserving event_text_raw / deliberation_finding_text_raw verbatim!)
        aud = AUDIT_1909_CASES.get(ci + 1)
        if aud:
            extra_fl = list(aud.get("extra_flags") or [])
            for k_a, v_a in aud.items():
                if k_a == "extra_flags":
                    continue
                rec[k_a] = v_a
            fl_set = [f for f in (rec["row_quality_flags"] or "").split("|") if f and f != "incident_year_ambiguous"]
            if rec.get("year_uncertain_flag"):
                fl_set.append("incident_year_ambiguous")
            fl_set.extend(extra_fl)
            rec["row_quality_flags"] = "|".join(dict.fromkeys(fl_set)) or None
            rec["has_quality_flag"] = bool(fl_set)
            rec["window_status"] = "in_window_le_1913" if rec.get("incident_year") is not None else "in_window_le_1913_year_ambiguous"
            rec["verification_status"] = "ai_visually_verified_against_scan"
            rec["ocr_engine"] = "ia_djvu_xml_plus_ai_visual_audit"
        rows.append(rec)
    return rows


def parse_all_investigations() -> list[dict[str, Any]]:
    gmap, pmap = _load_page_maps()
    out: list[dict[str, Any]] = []
    out.extend(parse_1909(pmap))
    out.extend(parse_1910(gmap, pmap))
    out.extend(parse_3col_table("ca_marine_1911_p21", "16", "3col_remarks_1911", [219, 220, 221], 1909, gmap, pmap))
    out.extend(parse_5or6_col("ca_marine_1912_p21", "14", "5col_list_1912", 5, [213, 214], 1910, gmap, pmap))
    out.extend(parse_5or6_col("ca_marine_1913_p21", "12", "6col_rotated_1913", 6, [196, 197, 198], 1911, gmap, pmap))
    out.extend(parse_3col_table("ca_marine_1914_p21", "9", "3col_remarks_1914", [191, 192, 193, 194, 195], 1912, gmap, pmap))
    out.extend(parse_3col_table("ca_marine_1915_p21", "8", "3col_remarks_1915", [183, 184, 185, 186], 1913, gmap, pmap))
    # Apply targeted AI-visual audit notes/fixes for 1911-1915 OCR glitches (raw OCR fields untouched!)
    for rec in out:
        aud = AUDIT_INQ_1911_1915.get(rec["record_uid"])
        if not aud:
            continue
        for k_a, v_a in aud.items():
            rec[k_a] = v_a
        if "vessel_name_verified" in aud:
            rec["vessel_name_norm"] = norm_vessel_name(rec["vessel_name_verified"])
        if rec.get("incident_year") is not None:
            rec["year_uncertain_flag"] = False
            rec["candidate_years"] = str(rec["incident_year"])
            if not rec["is_cross_reference_row"]:
                rec["window_status"] = "post_1913" if rec["incident_year"] > 1913 else "in_window_le_1913"
            fl = [f for f in (rec["row_quality_flags"] or "").split("|") if f and f not in ("incident_year_ambiguous", "date_month_ocr_fuzzy_or_unparsed")]
            rec["row_quality_flags"] = "|".join(fl) or None
            rec["has_quality_flag"] = bool(fl)
        rec["verification_status"] = "ai_visually_verified_against_scan"
    return out


if __name__ == "__main__":
    rows = parse_all_investigations()
    print(f"Total investigation rows: {len(rows)}")
    print("By source_id:", dict(Counter(r["source_id"] for r in rows)))
    print("By (source_id, window_status):", dict(sorted(Counter((r["source_id"], r["window_status"]) for r in rows).items())))
    print("By (source_id, inquiry_type):", dict(sorted(Counter((r["source_id"], r["inquiry_type"]) for r in rows if not r["is_cross_reference_row"]).items())))
    print("Cross-ref rows:", sum(1 for r in rows if r["is_cross_reference_row"]))
    print("\n--- Rows with time OR light OR visibility ---")
    for r in rows:
        if r["incident_time_local_raw"] or r["light_regime_explicit"] or r["visibility_explicit"]:
            print(
                f"  {r['record_uid']} | {r['vessel_name_raw'][:32]:32s} | {r['cause_harmonized']} | "
                f"date={r['incident_date_iso'] or r['date_raw']} | t={r['incident_time_24h'] or r['incident_time_local_raw']} ({r['time_text_origin']}) | "
                f"lt={r['light_regime_explicit']} ({r['light_text_origin']}) | vis={r['visibility_explicit']} ({r['visibility_text_origin']}) | "
                f"loc={str(r['location_printed_raw'])[:35]}"
            )
