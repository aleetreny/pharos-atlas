"""Parse the 11-column rotated 'Statement of Wrecks and Casualties' tables (1913-1915).

Reads per-column 1.5x RGB Apple Vision OCR JSONs produced by ``col_ocr.py``
(``_local/canada_inquiries/col_ocr/<ia_id>/p<NNN>.json``), where each of the 11
columns was cropped strictly between the detected deskewed vertical ink rules,
making cross-column word merges structurally impossible (0 straddles).

Full-width page headers and mid-page INLAND divider coordinates are read from
the un-expanded Vision OCR JSONs (``_local/canada_inquiries/vision_ocr/``).
"""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

from pipeline.inquiries.extract_utils import (
    extract_clock_mentions,
    extract_light_regime,
    extract_lighthouses,
    extract_printed_coords,
    extract_visibility,
    harmonize_cause,
    norm_month,
    norm_vessel_name,
    stable_hash,
)

from .catalog import CUTOFF_DATE_ISO, REPO_ROOT, VOLUME_BY_ID
from .col_ocr import COL_GRID_INDEX_PATH
from .render_and_ocr import PAGE_INDEX_PATH
from .visual_audit_data import COL9_LIVES_AUDIT, WRECK_CELL_NOTES

MONTH_START_RE = re.compile(
    r"^(Jan(?:uary|y)?|Feb(?:ruary|y)?|Mar(?:ch)?|Apr(?:il)?|Apl|May|June?|July?|"
    r"Aug(?:ust|t)?|Sept?(?:ember)?|Oct(?:ober|r)?|Nov(?:ember|r)?|Dec(?:ember|r)?)\b\.?",
    re.I,
)
DITTO_RE = re.compile(r'^(?:["\u201c\u201d\u201e\u2033\'\u2019]{1,2}|,,|\bii\b|\bll\b)\s*(\d{1,2}|—|-)?\b', re.I)
YEAR_ONLY_RE = re.compile(r"^(190\d|191\d)\.?$")
RE_NON_ASCII_SUSPECT = re.compile(r"[^\x00-\x7F°º¼½¾·•–—‘’“”éèêàâçôîïùûÉÀ]")

# High-precision OCR month confusions on faded scans.
# STRICT RULE: These NEVER populate incident_month or incident_date_iso; they are stored
# strictly in incident_month_ocr_fuzzy_candidate with flag 'date_month_ocr_fuzzy'.
FUZZY_MONTH_MAP: dict[str, int] = {
    "jan": 1, "jany": 1, "jam": 1, "tan": 1, "fan": 1,
    "feb": 2, "feby": 2, "feh": 2, "fcb": 2, "teb": 2, "leb": 2, "lch": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4, "aprl": 4, "apri": 4, "apt": 4,
    "may": 5, "mav": 5,
    "jun": 6, "june": 6, "jume": 6, "juno": 6, "tune": 6, "jame": 6, "jino": 6,
    "jul": 7, "july": 7, "jaly": 7, "duly": 7, "tuly": 7, "iuly": 7, "luly": 7, "jnly": 7, "inly": 7,
    "aug": 8, "ang": 8, "avg": 8, "augt": 8,
    "sep": 9, "sept": 9, "scpt": 9, "sepl": 9, "sopt": 9, "sopl": 9, "sppl": 9, "september": 9,
    "oct": 10, "oet": 10, "ort": 10, "octr": 10, "octoher": 10,
    "nov": 11, "nor": 11, "nuv": 11, "nos": 11, "novr": 11, "norember": 11,
    "dec": 12, "dee": 12, "der": 12, "dre": 12, "dect": 12, "decr": 12,
}

RE_ALT_COORDS = re.compile(
    r"(?:Lat\.?\s*)?(\d{1,2})\s*[°ºo'’·.:]\s*(\d{1,2}(?:[¼½¾])?)?\s*['’]?\s*([NS])\.?"
    r"[\s,;]{1,12}"
    r"(?:Lon(?:g)?\.?\s*|Lg\.?\s*|Log\.?\s*)?(\d{1,3})\s*[°ºo'’·.:]\s*(\d{1,2}(?:[¼½¾])?)?\s*['’]?\s*([EW])\.?",
    re.I,
)
RE_LON_LAT = re.compile(
    r"(?:Lon(?:g)?|Lg|Log)\.?\s*(\d{1,3})\s*[°ºo'’·.:]?\s*(\d{1,2})?\s*['’]?\s*([EW])\.?"
    r"[\s,;]{1,12}"
    r"Lat\.?\s*(\d{1,2})\s*[°ºo'’·.:]?\s*(\d{1,2})?\s*['’]?\s*([NS])\.?",
    re.I,
)
RE_LATLON_NO_HEMI = re.compile(
    r"Lat\.?\s*\d{1,2}\s*[°ºo'’·.:]\s*\d{0,2}.*?(?:Lon(?:g)?|Lg|Log)\.?\s*\d{1,3}\s*[°ºo'’·.:]\s*\d{0,2}",
    re.I,
)
# Also detect printed lighthouse/lightship/light references (including lowercase 'light' after Proper Noun)
RE_LIGHT_LOCAL = re.compile(
    r"\b([A-Z][A-Za-z'\-]+(?:\s+[A-Z][A-Za-z'\-]+){0,3}\s+"
    r"(?:light[\s-]?house|light[\s-]?ship|light[\s-]?vessel|range\s+lights?|light))\b",
    re.I,
)
LIGHT_EXCLUDE = {
    "no light", "green light", "red light", "white light", "masthead light",
    "side light", "stern light", "anchor light", "bow light", "port light",
    "starboard light", "fixed light", "flashing light", "revolving light",
    "in the light", "of the light", "by the light", "to the light",
    "blue light", "flare light", "signal light", "the light", "a light",
    "electric light", "slight light", "light damage", "light wind", "light breeze",
}

VOLUME_WRECK_META: dict[str, dict[str, Any]] = {
    "ca_marine_1913_p21": {
        "appendix_no": "13",
        "calendar_year": 1911,
        "pdf_start": 199,
        "pdf_end": 222,
        "inland_split_page": 219,  # printed p. 211
        "header_typo_pages": {
            218: (
                "Printed header reads 'December 31, 1912' in 45th Annual Report (dated April 1912); "
                "verified printer typo for 1911 (p. 214 prints December 31, 1911)."
            ),
        },
        "dec1_typo_note": "Sea-going table headers on pp. 191-209 print 'December 1, 1911' (printer typo for December 31, 1911; DM summary p. 23 and p. 214 confirm year ending December 31, 1911, and rows through Dec. 24-31 appear).",
    },
    "ca_marine_1914_p21": {
        "appendix_no": "9",
        "calendar_year": 1912,
        "pdf_start": 196,
        "pdf_end": 217,
        "inland_split_page": 213,  # printed p. 205
        "header_typo_pages": {},
        "dec1_typo_note": "Sea-going table headers print 'December 1, 1912' (printer typo for December 31, 1912; cover letter p. 182 confirms January 1 to December 31, 1912, and rows through Dec. 25-31 appear).",
    },
    "ca_marine_1915_p21": {
        "appendix_no": "8",
        "calendar_year": 1913,
        "pdf_start": 187,
        "pdf_end": 208,
        "inland_split_page": 203,  # printed p. 195
        "header_typo_pages": {},
        "dec1_typo_note": None,
    },
}


def strip_dot_leaders(text: str) -> str:
    t = text.replace("\u2026", " ")
    t = re.sub(r"(?:\s*\.){2,}", " ", t)
    t = re.sub(r"\s*[•·]{2,}\s*", " ", t)
    t = re.sub(r"^\s*[\.,;:\-–—•·\|\(\)\[\]]+\s*$", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _group_col_obs(obs_list: list[dict[str, Any]], col_idx: int, y_min: float, y_max: float, y_tol: float = 0.0085) -> list[dict[str, Any]]:
    """Cluster per-column Vision observations into visual text lines, rejecting rotated signature marks."""
    kept: list[dict[str, Any]] = []
    for o in obs_list:
        y0, y1 = float(o["y0"]), float(o["y1"])
        x0, x1 = float(o["x0"]), float(o["x1"])
        yc = 0.5 * (y0 + y1)
        if not (y_min <= yc <= y_max):
            continue
        bh = y1 - y0
        if bh > 0.045:
            # Rotated signature mark like '21—12½' or vertical running header
            continue
        txt = o["text"].strip()
        if not txt:
            continue
        if col_idx == 0 and re.fullmatch(r"21\s*[\-—–]\s*1\d.*", txt):
            continue
        kept.append({"text": txt, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "yc": yc, "conf": float(o.get("confidence", 0.0))})
    kept.sort(key=lambda w: (w["yc"], w["x0"]))
    if not kept:
        return []
    groups: list[list[dict[str, Any]]] = []
    cur = [kept[0]]
    cur_y = kept[0]["yc"]
    for w in kept[1:]:
        if abs(w["yc"] - cur_y) <= y_tol:
            cur.append(w)
            cur_y = sum(z["yc"] for z in cur) / len(cur)
        else:
            groups.append(cur)
            cur = [w]
            cur_y = w["yc"]
    groups.append(cur)
    out: list[dict[str, Any]] = []
    for grp in groups:
        grp.sort(key=lambda z: z["x0"])
        raw_txt = " ".join(z["text"] for z in grp)
        clean_txt = strip_dot_leaders(raw_txt)
        out.append(
            {
                "text": raw_txt,
                "clean": clean_txt,
                "y0": min(z["y0"] for z in grp),
                "y1": max(z["y1"] for z in grp),
                "yc": sum(z["yc"] for z in grp) / len(grp),
                "x0": min(z["x0"] for z in grp),
                "x1": max(z["x1"] for z in grp),
                "conf": sum(z["conf"] for z in grp) / len(grp),
            }
        )
    return out


def _detect_header_and_divider(
    orig_ocr: dict[str, Any], is_split_page: bool, sid: str = "", pno: int = 0
) -> tuple[float, str, float | None]:
    lines = orig_ocr.get("lines", [])
    title_lines = [
        l for l in lines
        if l["y0"] < 0.145 and l["x0"] < 0.80 and (l["y1"] - l["y0"]) < 0.045
        and len(l["text"].strip()) >= 18
        and any(k in l["text"].lower() for k in (
            "statement of", "wrecks and casualt", "reported as having",
            "canadian waters", "continued", "concluded", "sea-going vessels",
            "inland waters", "appendix",
        ))
    ]
    title_lines.sort(key=lambda l: (l["y0"], l["x0"]))
    header_text = " ".join(l["text"].strip() for l in title_lines).strip()

    col_hdr_kws = (
        "date of", "dates of", "casualty.", "name of ship", "off. no", "official no",
        "registered", "how rigged", "tonnage", "port sailed", "port bound",
        "place where", "particulars", "lives lost", "remarks", "total or partial",
        "steam or", "iron or",
    )
    col_hdr_lines = [
        l for l in lines
        if 0.12 <= l["y0"] <= 0.305 and l["x0"] < 0.85 and len(l["text"].strip()) <= 38
        and "master," not in l["text"].lower()
        and any(k in l["text"].lower() for k in col_hdr_kws)
    ]
    # Odd pages (other than opening pages 1913 p199 and 1915 p187) carry no column headers
    if len(col_hdr_lines) >= 3:
        y_body_start = max(0.24, min(0.34, max(l["y1"] for l in col_hdr_lines) + 0.012))
    elif title_lines:
        y_body_start = max(0.11, min(0.24, max(l["y1"] for l in title_lines) + 0.025))
    else:
        y_body_start = 0.025
    if sid == "ca_marine_1913_p21" and pno == 214:
        # Avoid cutting off top row Nanoose (y=0.309, blank date)
        y_body_start = min(y_body_start, 0.295)

    divider_y: float | None = None
    if is_split_page:
        for l in lines:
            if l["x0"] < 0.70 and 0.12 <= l["y0"] <= 0.85 and "inland" in l["text"].lower():
                divider_y = 0.5 * (l["y0"] + l["y1"])
                break
    return y_body_start, header_text, divider_y


def _is_official_no_line(clean: str) -> bool:
    s = re.sub(r"[\s,\.\-:;']", "", clean)
    return s.isdigit() and 4 <= len(s) <= 7


def _is_col0_date_candidate(line: dict[str, Any]) -> bool:
    cl = line["clean"]
    if not cl or YEAR_ONLY_RE.match(cl):
        return False
    if MONTH_START_RE.match(cl):
        return True
    first_alpha = re.sub(r"[^a-z]", "", cl.split()[0].lower()) if cl.split() else ""
    if first_alpha in FUZZY_MONTH_MAP and len(first_alpha) >= 2:
        return True
    if DITTO_RE.match(line["text"].strip()) and re.search(r"\d{1,2}", cl):
        return True
    if re.fullmatch(r"\d{1,2}", cl) and 1 <= int(cl) <= 31:
        return True
    return False


def _detect_row_anchors(col_lines: list[list[dict[str, Any]]], y_min: float, y_max: float) -> tuple[list[float], list[tuple[float, int]]]:
    """Detect row starts using Col 0 dates/dittos + Col 1 left-flush vessel names corroborated by other cols."""
    c0 = [l for l in col_lines[0] if y_min <= l["yc"] <= y_max]
    c1 = [l for l in col_lines[1] if y_min <= l["yc"] <= y_max]

    year_markers: list[tuple[float, int]] = []
    anchors: list[float] = []
    # Collect non-empty line y positions across columns 2,3,4,5,6,7,8,10
    other_ys: list[float] = [
        l["yc"] for ci in (2, 3, 4, 5, 6, 7, 8, 10) for l in col_lines[ci] if y_min <= l["yc"] <= y_max and l["clean"]
    ]

    for l in c0:
        m_yr = YEAR_ONLY_RE.match(l["clean"])
        if m_yr:
            year_markers.append((l["yc"], int(m_yr.group(1))))
        elif _is_col0_date_candidate(l):
            # Guard against stray punctuation/digits or rotated signature marks ('21-13½' -> '30')
            aligned = sum(1 for oy in other_ys if abs(oy - l["yc"]) <= 0.012)
            aligned_c1 = any(abs(v["yc"] - l["yc"]) <= 0.014 and v["clean"] for v in c1)
            is_bare_digit = bool(re.fullmatch(r"\d{1,2}", l["clean"]))
            if is_bare_digit:
                if aligned_c1 or aligned >= 3:
                    anchors.append(l["yc"])
            elif MONTH_START_RE.match(l["clean"]) or aligned_c1 or aligned >= 2:
                anchors.append(l["yc"])

    # Also detect Col 1 vessel names missing a Col 0 date (e.g. Trade Wind on 1913 p222, Sechelt on 1913 p216)
    for idx_l, l in enumerate(c1):
        cl = l["clean"]
        if not cl or _is_official_no_line(cl):
            continue
        if len(re.sub(r"[^A-Za-z]", "", cl)) < 2:
            continue
        if any(abs(l["yc"] - ay) <= 0.0125 for ay in anchors):
            continue
        # Reject indented/hyphen-wrapped continuation of previous ship name (e.g. 'Mildred H. Coch-' / 'ran.')
        if idx_l > 0:
            prev = c1[idx_l - 1]
            dy_p = l["yc"] - prev["yc"]
            if dy_p < 0.028 and prev["clean"] and not _is_official_no_line(prev["clean"]):
                if prev["clean"].endswith("-") or cl[0].islower() or (l["x0"] - prev["x0"]) > 0.08:
                    continue
                # If tightly packed (0.0125..0.025) with NO intervening official no., only allow as new row
                # when previous raw line ends cleanly with '.' (before dot-leader stripping, e.g. 'Queen City..')
                if dy_p < 0.025 and not prev["text"].rstrip().endswith("."):
                    continue
        aligned_others = sum(1 for oy in other_ys if abs(oy - l["yc"]) <= 0.011)
        # x0 is normalized inside Col 1 strip [0, 1]; flush-left ship names have x0 < 0.30
        if aligned_others >= 2 and l["x0"] < 0.30:
            anchors.append(l["yc"])

    # Recover faint vessel rows where OCR caught the official number (line 2) but dropped line 1 (e.g. Energy 88,536)
    for l in c1:
        if _is_official_no_line(l["clean"]):
            est_y = l["yc"] - 0.0165
            if est_y >= y_min and not any(abs(est_y - ay) <= 0.020 or abs(l["yc"] - ay) <= 0.020 for ay in anchors):
                aligned_others = sum(1 for oy in other_ys if abs(oy - est_y) <= 0.014)
                if aligned_others >= 3:
                    anchors.append(est_y)

    anchors.sort()
    dedup: list[float] = []
    for ay in anchors:
        if not dedup or (ay - dedup[-1]) >= 0.0135:
            dedup.append(ay)
    return dedup, year_markers


def _parse_date_col(
    raw_lines: list[dict[str, Any]],
    active_year: int,
    year_source: str,
    prev_month: int | None,
) -> tuple[dict[str, Any], int | None, list[str]]:
    raw_text = " ".join(l["text"] for l in raw_lines).strip()
    clean = strip_dot_leaders(raw_text)
    dflags: list[str] = []
    if not clean:
        return {
            "date_raw": raw_text or None,
            "incident_year": active_year,
            "incident_month": None,
            "incident_month_ocr_fuzzy_candidate": None,
            "incident_day": None,
            "incident_date_iso": None,
            "incident_date_precision": "year_from_table_header_only",
            "date_ditto_resolved": False,
            "year_source": year_source,
        }, prev_month, ["missing_date"]

    if RE_NON_ASCII_SUSPECT.search(raw_text):
        dflags.append("non_ascii_ocr_char")

    # Strip leading decorative specks/bullets (never strip ditto quotes!)
    clean_lead = re.sub(r"^[•·\*\.:\s]+", "", clean).strip()
    ditto = False
    mo: int | None = None
    mo_fuzzy: int | None = None
    day: int | None = None
    m_mo = MONTH_START_RE.match(clean_lead)
    if m_mo:
        tok_m = m_mo.group(1)
        mo = 4 if tok_m.lower() == "apl" else norm_month(tok_m)
        rest = clean_lead[m_mo.end():].strip(" .,-–—")
        md = re.match(r"^(\d{1,2})\b", rest)
        if md and 1 <= int(md.group(1)) <= 31:
            day = int(md.group(1))
    else:
        # Check ditto BEFORE fuzzy month so '"' / ',,' doesn't confuse
        mdit = DITTO_RE.match(raw_text.strip())
        first_tok = clean_lead.split()[0] if clean_lead.split() else ""
        first_alpha = re.sub(r"[^a-z]", "", first_tok.lower())
        if mdit and prev_month is not None and not first_alpha.startswith(("jan", "feb", "mar", "apr", "apl", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")):
            ditto = True
            mo = prev_month
            if mdit.group(1) and mdit.group(1).isdigit() and 1 <= int(mdit.group(1)) <= 31:
                day = int(mdit.group(1))
            else:
                md = re.search(r"\b(\d{1,2})\b", clean_lead)
                if md and 1 <= int(md.group(1)) <= 31:
                    day = int(md.group(1))
        elif first_alpha in FUZZY_MONTH_MAP:
            # Strict isolation: keep incident_month=None and incident_date_iso=None!
            mo_fuzzy = FUZZY_MONTH_MAP[first_alpha]
            dflags.append("date_month_ocr_fuzzy")
            rest = clean_lead[len(first_tok):].strip(" .,-–—")
            md = re.match(r"^(\d{1,2})\b", rest)
            if md and 1 <= int(md.group(1)) <= 31:
                day = int(md.group(1))
        elif re.fullmatch(r"\d{1,2}", clean_lead) and prev_month is not None and 1 <= int(clean_lead) <= 31:
            ditto = True
            mo = prev_month
            day = int(clean_lead)
            dflags.append("date_bare_day_inherited_prev_month")
        else:
            dflags.append("date_unparsed")

    myr = re.search(r"\b(190\d|191\d)\b", clean_lead)
    if myr:
        yr = int(myr.group(1))
        ysrc = "explicit_printed_cell"
    else:
        yr = active_year
        ysrc = year_source

    iso = None
    prec = "year_from_table_header_only"
    if mo and day:
        try:
            iso = date(yr, mo, day).isoformat()
            prec = "day"
        except ValueError:
            prec = "invalid_calendar_day"
            dflags.append("invalid_calendar_day")
    elif mo:
        prec = "month"
    elif mo_fuzzy is not None:
        prec = "month_ocr_fuzzy_unverified"

    # Do NOT propagate an unverified fuzzy month into prev_month for downstream dittos
    next_prev = mo if mo is not None else (None if (mo_fuzzy is not None or "date_unparsed" in dflags) else prev_month)
    return {
        "date_raw": raw_text,
        "incident_year": yr,
        "incident_month": mo,
        "incident_month_ocr_fuzzy_candidate": mo_fuzzy,
        "incident_day": day,
        "incident_date_iso": iso,
        "incident_date_precision": prec,
        "date_ditto_resolved": ditto,
        "year_source": ysrc,
    }, next_prev, dflags


def _parse_vessel_col(lines: list[dict[str, Any]]) -> tuple[str | None, str | None, str | None]:
    if not lines:
        return None, None, None
    raw_all = " | ".join(l["text"] for l in lines)
    name_parts: list[str] = []
    off_no: str | None = None
    for l in lines:
        cl = l["clean"]
        if not cl:
            continue
        if _is_official_no_line(cl):
            off_no = re.sub(r"\s+", "", cl).rstrip(".,")
        else:
            if name_parts and name_parts[-1].endswith("-"):
                name_parts[-1] = name_parts[-1][:-1] + cl
            else:
                name_parts.append(cl)
    vname = " ".join(name_parts).strip(" .,") or None
    if vname and not off_no:
        m = re.search(r"\s+(\d{2,3}[,\s]\d{3}|\d{5,6})$", vname)
        if m:
            off_no = re.sub(r"\s+", "", m.group(1))
            vname = vname[:m.start()].strip(" .,")
    return raw_all, vname, off_no


def _parse_tonnage(raw: str | None) -> tuple[float | None, bool, bool]:
    """Parse register tonnage strictly without guessing garbled letters (like 'S'->'5'/'8').

    Returns (value_or_none, is_suspect, decimal_space_inferred).
    Values > 25,000 tons net (larger than any 1911-1913 vessel in these registers, e.g.
    missing-decimal '191025' for '1910.25' or '208715' for '2087.15') return (None, True, False)
    so corrupt digits NEVER pollute sums.
    """
    if not raw:
        return None, False, False
    cl = strip_dot_leaders(raw).strip()
    if not cl:
        return None, False, False
    # Strip trailing period or colon left by dot leader / rule artifact
    s_raw = cl.rstrip(".,")
    dec_space = False
    # Normalize mid-dot / bullet / apostrophe decimal separators (standard Canadian print style '99·05')
    s_raw = s_raw.replace("·", ".").replace("•", ".").replace("'", ".").replace("’", ".")
    # Catch Vision OCR dropping a decimal mid-dot into a space: '955 11' -> '955.11', '705 21' -> '705.21'
    if re.fullmatch(r"\d{1,4}\s+\d{2}", s_raw):
        s = re.sub(r"\s+", ".", s_raw)
        dec_space = True
    else:
        s = s_raw.replace(" ", "")
    # Handle hyphen/colon-separated decimal like '98-32' or '99-05' -> '98.32'
    if re.fullmatch(r"\d{1,4}[\-:]\d{2}", s):
        s = re.sub(r"[\-:]", ".", s)
    # Handle comma decimal '1202,81' or '2348,98'
    if re.fullmatch(r"\d{1,4},\d{2}", s):
        s = s.replace(",", ".")
    # Handle thousands separator misread as dot: '2.747' or '1.348.97' -> '2747' or '1348.97'
    if re.fullmatch(r"\d{1,2}\.\d{3}", s):
        s = s.replace(".", "")
    elif re.fullmatch(r"\d{1,2}\.\d{3}\.\d{1,2}", s):
        parts = s.split(".")
        s = parts[0] + parts[1] + "." + parts[2]
    else:
        s = s.replace(",", "")
    if re.fullmatch(r"\d+(?:\.\d{1,2})?", s):
        val = float(s)
        if 0 < val <= 25000:
            # Also reject 5-digit integers missing a mid-dot decimal where value > 15,000 (e.g. '24408')
            if val > 15000 and "," not in raw and "." not in s_raw:
                return None, True, False
            return val, False, dec_space
        return None, True, False
    return None, True, False


def _parse_coords_any(place_raw: str | None) -> tuple[float | None, float | None, str | None, str]:
    if not place_raw:
        return None, None, None, "none"
    lat, lon, raw = extract_printed_coords(place_raw)
    if lat is not None and lon is not None:
        return lat, lon, raw, "ok"

    def _min(s: str | None) -> float:
        if not s:
            return 0.0
        frac = 0.0
        if s.endswith("¼"):
            frac, s = 0.25, s[:-1]
        elif s.endswith("½"):
            frac, s = 0.5, s[:-1]
        elif s.endswith("¾"):
            frac, s = 0.75, s[:-1]
        return (int(s) if s.isdigit() else 0) + frac

    for pat, swapped in ((RE_ALT_COORDS, False), (RE_LON_LAT, True)):
        m = pat.search(place_raw)
        if not m:
            continue
        if not swapped:
            ld, lm, lh, od, om, oh = int(m.group(1)), _min(m.group(2)), m.group(3).upper(), int(m.group(4)), _min(m.group(5)), m.group(6).upper()
        else:
            od, om, oh, ld, lm, lh = int(m.group(1)), _min(m.group(2)), m.group(3).upper(), int(m.group(4)), _min(m.group(5)), m.group(6).upper()
        if ld <= 90 and od <= 180 and lm < 60 and om < 60:
            lat = round((ld + lm / 60.0) * (1 if lh == "N" else -1), 5)
            lon = round((od + om / 60.0) * (1 if oh == "E" else -1), 5)
            return lat, lon, m.group(0).strip(), "ok"
        return None, None, m.group(0).strip(), "invalid_minutes"
    mh = RE_LATLON_NO_HEMI.search(place_raw)
    if mh:
        return None, None, mh.group(0).strip(), "missing_hemisphere"
    return None, None, None, "none"


def _extract_lights_any(text: str | None) -> list[str]:
    if not text:
        return []
    found = list(extract_lighthouses(text))
    seen = {f.lower() for f in found}
    for m in RE_LIGHT_LOCAL.finditer(text):
        cand = re.sub(r"\s+", " ", m.group(1)).strip()
        low = cand.lower()
        if any(ex in low for ex in LIGHT_EXCLUDE):
            continue
        if low.startswith(("near ", "off ", "of ", "by ", "at ", "to ", "from ")):
            cand = cand.split(" ", 1)[1]
            low = cand.lower()
        if len(cand) >= 8 and low not in seen:
            seen.add(low)
            found.append(cand)
    return found


def _parse_money(text: str) -> float | None:
    s = re.sub(r"[^0-9.,]", "", text).rstrip(".,")
    if not s:
        return None
    if re.search(r",\d{3}(?:$|,|\.)", s):
        s = s.replace(",", "")
    elif re.fullmatch(r"\d+,\d{2}", s):
        s = s.replace(",", ".")
    elif re.fullmatch(r"\d{1,3}\.\d{3}", s):
        s = s.replace(".", "")
    else:
        s = s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def _parse_loss_col(
    raw_lines: list[dict[str, Any]], prev_severity: str | None
) -> tuple[dict[str, Any], str | None, list[str]]:
    raw_all = " ".join(l["text"] for l in raw_lines).strip()
    cl = strip_dot_leaders(raw_all)
    lflags: list[str] = []
    if not cl:
        return {
            "remarks_or_loss_raw": raw_all or None,
            "loss_severity": None,
            "loss_ship_usd": None,
            "loss_cargo_usd": None,
            "loss_total_usd": None,
            "loss_ditto_resolved": False,
        }, prev_severity, lflags

    if re.fullmatch(r'["\u201c\u201d\u201e\u2033\'\u2019]{1,2}|,,', cl, re.I) and prev_severity is not None:
        return {
            "remarks_or_loss_raw": raw_all,
            "loss_severity": prev_severity,
            "loss_ship_usd": None,
            "loss_cargo_usd": None,
            "loss_total_usd": None,
            "loss_ditto_resolved": True,
        }, prev_severity, lflags

    low = cl.lower()
    sev: str | None = None
    if "no loss" in low or "no damage" in low or re.fullmatch(r"none\.?", low):
        sev = "no_loss_or_no_damage"
    elif any(k in low for k in ("slight", "trifling", "light damage", "little damage")):
        sev = "slight_or_trifling_damage"
    elif re.search(r"\btotal\b", low):
        sev = "total"
    elif re.search(r"\bp['’]?art(?:ial)?\b", low):
        sev = "partial"
    elif re.search(r"\b(?:lart|lant)\b", low):
        lflags.append("loss_severity_ocr_garbled")

    # STRICT RULE: Require an explicit '$' sign before accepting ANY dollar figure!
    # Prevents OCR '$500' -> '8500' or '$3,000' -> '83,000' from corrupting totals.
    ship_usd: float | None = None
    cargo_usd: float | None = None
    tot_usd: float | None = None
    ms = re.search(r"(?:ship|vessel|hull|\bs\.?)\s*[:,;]?\s*\$\s*([0-9][0-9,\.]*)", cl, re.I)
    mc = re.search(r"(?:cargo|\bc\.?)\s*[:,;]?\s*\$\s*([0-9][0-9,\.]*)", cl, re.I)
    if ms:
        ship_usd = _parse_money(ms.group(1))
    if mc:
        cargo_usd = _parse_money(mc.group(1))

    # Flag '$->8' or '$->S' OCR artifact (e.g. 'Total, 83,000.', 'C. 8500.', 'Cargo, S100.')
    if re.search(r"(?:total|part|partial|lart|lant|ship|cargo|\bs\.|\bc\.)[,:;\s]+[8S]\d{2,3}(?:,\d{3})?\b", cl, re.I):
        lflags.append("loss_dollar_sign_missing_suspect")
    elif re.search(r"(?:ship|cargo|\bs\.|\bc\.)[,:;\s]+\d{3,4}(?:,\d{3})?\b", cl, re.I):
        lflags.append("loss_amount_without_dollar_sign")

    all_dollars = re.findall(r"\$\s*([0-9][0-9,\.]*)", cl)
    if ship_usd is not None and cargo_usd is not None:
        tot_usd = round(ship_usd + cargo_usd, 2)
    elif ship_usd is not None and "cargo" not in low and not re.search(r"\bc\.\s*(?:\$|[8S]?\d)", low):
        tot_usd = ship_usd
    elif cargo_usd is not None and ship_usd is None and len(all_dollars) == 2 and re.search(r"\b(?:total|part(?:ial)?)\b", low):
        # e.g. 'Total, $10,000. Cargo, $1,600.' (1915 Jennie C.) where both figures have explicit '$'
        vals = [_parse_money(x) for x in all_dollars]
        if all(v is not None for v in vals):
            tot_usd = round(sum(v for v in vals if v is not None), 2)
    elif ship_usd is None and cargo_usd is None:
        if len(all_dollars) == 1:
            tot_usd = _parse_money(all_dollars[0])

    return {
        "remarks_or_loss_raw": raw_all,
        "loss_severity": sev,
        "loss_ship_usd": ship_usd,
        "loss_cargo_usd": cargo_usd,
        "loss_total_usd": tot_usd,
        "loss_ditto_resolved": False,
    }, (sev if sev is not None else prev_severity), lflags


def _harmonize_wreck_cause(nature_raw: str | None, part_raw: str | None) -> tuple[str | None, bool]:
    """Conservative cause harmonization for 11-col Particulars cells; returns (cause, minor_ocr_punct_flag)."""
    blob = nature_raw or part_raw or ""
    if not blob:
        return None, False
    # Strip leading master-only lines
    base = harmonize_cause(blob)
    if base is not None:
        return base, False
    low = blob.lower()
    # Unambiguous minor leading-quote/paren OCR artifacts on 'Collided' / 'Foundered'
    if re.search(r"(?:^|[\s\.\,])(?:c['’`]|[\(\[]['’`]?|['’`])ollid(?:ed|er)", low):
        return "collision", True
    if re.search(r"(?:^|[\s\.\,])f['’`]oundered", low):
        return "foundered_or_sank", True
    if re.search(r"\bcame\s+in\s+contact\b", low):
        return "collision", False
    if re.search(r"\b(?:ran\s+on\s+(?:a\s+)?reef|struck\s+(?:a\s+)?(?:rock|ledge|reef|shoal|bar|bottom)|touched\s+bottom|strande[d\}])\b", low):
        return "stranding_or_grounding", False
    if re.search(r"\b(?:sunk|sank|waterlogged|filled\s+with\s+water)\b", low):
        return "foundered_or_sank", False
    if re.search(r"\b(?:sprang|sprung)\s+(?:a\s+)?l[ea]n?k\b|\bhull\s+leaking\b|\bleaking\b|\bcabin\s+flood", low):
        return "leak_or_flooding", False
    if re.search(r"\b(?:loss\s+of\s+(?:sails|spars|anchors|rudder|masts|boats|propeller|deck\s+load|part\s+of\s+deck)|sails?\s+(?:torn|lost|split|blown)|dismasted|masts?\s+(?:cut|broken|lost)|rudder\s+(?:broken|lost|post\s+broken)|tail\s+shaft\s+broken|shaft\s+broken|propeller\s+(?:damaged|lost|broken)|steam\s+pipe\s+damaged|wheel\s+chain\s+parted|rigging\s+(?:parted|carried\s+away)|anchor\s+cable\s+parted|bulwarks\s+carried\s+away|deck\s+(?:cargo|load|fittings)\s+(?:swept|carried)\s+away|badly\s+strained|stern\s+damaged|slide\s+rod\s+broken|watercocks\s+carried\s+away|valve\s+spindle\s+broken|rods\s+broken|listed\s+to|heavy\s+list|struck\s+(?:sunken\s+)?logs?|tree\s+fell|rolled\s+over|carried\s+away\s+by\s+current|tow\s+line\s+parted)\b", low):
        return "damage_or_other_casualty", False
    if re.search(r"\b(?:last\s+seen|missing|not\s+heard\s+of)\b", low):
        return "missing", False
    return None, False


def _split_particulars_and_master(lines: list[dict[str, Any]]) -> tuple[str | None, str | None]:
    cleaned = [l["clean"] for l in lines if l["clean"]]
    if not cleaned:
        return None, None
    master_parts: list[str] = []
    nature_parts = list(cleaned)
    while len(nature_parts) >= 2:
        last = nature_parts[-1].strip()
        if re.match(r"^(?:Mt\.|Mast(?:er)?\.?)\s+[A-Z]", last) or re.match(
            r"^(?:[A-Z]\.\s*){1,3}[A-Z][a-z']+(?:\s+[A-Z][a-z']+)?\.?$", last
        ) or re.match(
            r"^(?:Jas|Wm|Chas|Chs|Edm|Edw|Geo|Thos|Jos|Robt|Alex|Capt|John|Henry|Frank|Arthur|Albert|Oliver|David|Peter|Walter|Samuel|Daniel|Charles|James|William|George|Thomas|Robert)\.?[\s,]+[A-Z]",
            last,
        ):
            master_parts.insert(0, nature_parts.pop())
        else:
            break
    nature = " ".join(nature_parts).strip() or None
    master = " ".join(master_parts).strip() or None
    return nature, master


def parse_all_wrecks() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    grids = json.loads(COL_GRID_INDEX_PATH.read_text(encoding="utf-8"))
    grid_by_key = {(g["source_id"], g["pdf_page"]): g for g in grids}
    pidx = json.loads(PAGE_INDEX_PATH.read_text(encoding="utf-8"))
    pidx_by_key = {(r["source_id"], r["pdf_page"]): r for r in pidx}

    rows: list[dict[str, Any]] = []
    page_stats: list[dict[str, Any]] = []

    for sid, vmeta in VOLUME_WRECK_META.items():
        vol = VOLUME_BY_ID[sid]
        cal_year = vmeta["calendar_year"]
        app_no = vmeta["appendix_no"]
        pdf_rel = f"data/raw/canada_inquiries/volumes/{vol.ia_identifier}/{vol.ia_identifier}.pdf"

        for pno in range(vmeta["pdf_start"], vmeta["pdf_end"] + 1):
            g = grid_by_key[(sid, pno)]
            prec = pidx_by_key[(sid, pno)]
            orig_ocr = json.loads((REPO_ROOT / prec["ocr_json_path"]).read_text(encoding="utf-8"))
            col_payload = json.loads((REPO_ROOT / g["col_ocr_json_path"]).read_text(encoding="utf-8"))
            columns_raw = col_payload["columns"]

            is_split = pno == vmeta["inland_split_page"]
            y_body_start, header_text, divider_y = _detect_header_and_divider(orig_ocr, is_split, sid=sid, pno=pno)
            y_body_end = 0.96

            col_lines = [
                _group_col_obs(columns_raw.get(str(ci), []), ci, y_body_start, y_body_end, y_tol=0.0085)
                for ci in range(11)
            ]

            if pno < vmeta["inland_split_page"]:
                bands = [("sea_going", y_body_start, y_body_end)]
            elif is_split and divider_y is not None:
                bands = [
                    ("sea_going", y_body_start, divider_y - 0.020),
                    ("inland_waters", divider_y + 0.024, y_body_end),
                ]
            else:
                bands = [("inland_waters", y_body_start, y_body_end)]

            page_row_count = 0
            for scope, by0, by1 in bands:
                anchors, year_markers = _detect_row_anchors(col_lines, by0, by1)
                active_year = cal_year
                year_source = (
                    "table_header_typo_corrected_from_cover_letter"
                    if pno in vmeta["header_typo_pages"]
                    else "table_header_calendar_year"
                )
                prev_month: int | None = None
                prev_sev: str | None = None

                for k, ay in enumerate(anchors):
                    for yy, yv in year_markers:
                        if yy < ay and (k == 0 or yy > anchors[k - 1]):
                            active_year = yv
                            year_source = "printed_year_subheader"

                    # Tight upward margin (-0.0085) prevents 3rd line of prior row's rig column from bleeding down;
                    # use midpoint when two rows are squeezed closely together (e.g. Queen City & Sechelt on 1913 p216).
                    ry0 = by0 if k == 0 else max(ay - 0.0085, 0.5 * (anchors[k - 1] + ay))
                    ry1 = by1 if k == len(anchors) - 1 else max(anchors[k + 1] - 0.0085, 0.5 * (ay + anchors[k + 1]))
                    row_cols = [
                        [
                            l for l in col_lines[ci]
                            if ry0 <= l["yc"] < ry1 and not (ci == 0 and YEAR_ONLY_RE.match(l["clean"]))
                        ]
                        for ci in range(11)
                    ]

                    dinfo, prev_month, dflags = _parse_date_col(row_cols[0], active_year, year_source, prev_month)
                    v_raw_all, v_name, off_no = _parse_vessel_col(row_cols[1])
                    age_raw = strip_dot_leaders(" ".join(l["text"] for l in row_cols[2])) or None
                    age_years = None
                    if age_raw:
                        age_compact = re.sub(r"\s+", "", age_raw) if re.fullmatch(r"\d\s\d", age_raw.strip()) else age_raw.strip()
                        if age_compact.isdigit() and 0 <= int(age_compact) <= 120:
                            age_years = int(age_compact)
                    reg_port_raw = strip_dot_leaders(" ".join(l["text"] for l in row_cols[3])) or None
                    rig_raw_all = " | ".join(l["clean"] for l in row_cols[4] if l["clean"]) or None
                    ton_raw = strip_dot_leaders(" ".join(l["text"] for l in row_cols[5])) or None
                    ton_num, ton_suspect, ton_dec_space = _parse_tonnage(ton_raw)
                    voyage_raw = " | ".join(l["clean"] for l in row_cols[6] if l["clean"]) or None
                    place_raw = " ".join(l["clean"] for l in row_cols[7] if l["clean"]) or None
                    if place_raw:
                        place_raw = re.sub(r"-\s+([a-z])", r"\1", place_raw)
                    part_raw_all = " | ".join(l["clean"] for l in row_cols[8] if l["clean"]) or None
                    nature_raw, master_raw = _split_particulars_and_master(row_cols[8])
                    if nature_raw:
                        nature_raw = re.sub(r"-\s+([a-z])", r"\1", nature_raw)
                    lives_raw = strip_dot_leaders(" ".join(l["text"] for l in row_cols[9])) or None
                    lives_ocr_num = None
                    if lives_raw:
                        ml = re.search(r"\b(\d{1,4})\b", lives_raw)
                        if ml:
                            lives_ocr_num = int(ml.group(1))
                    # Check Col 8 Particulars for embedded 'N lives lost' (1913 frequently prints lives in Col 8)
                    lives_c8_num = None
                    if part_raw_all:
                        mc8 = re.search(r"\b(\d{1,3})[\s|]+lives?\s+lost\b", part_raw_all, re.I)
                        if mc8:
                            lives_c8_num = int(mc8.group(1))
                        elif re.search(r"\b1\s+life\s+lost\b", part_raw_all, re.I):
                            lives_c8_num = 1
                    # Match exhaustive pixel-ink + visual montage Col 9 audit
                    lives_c9_ver = lives_ocr_num
                    lives_src = "col9_ocr_unverified" if lives_ocr_num is not None else None
                    lives_audit_note = None
                    v_low_cmp = (v_name or "").lower()
                    for ca in COL9_LIVES_AUDIT:
                        if ca["source_id"] == sid and ca["pdf_page"] == pno:
                            if abs(ay - ca["y_approx"]) <= 0.032 or (ca["vessel_hint"] in v_low_cmp and abs(ay - ca["y_approx"]) <= 0.06):
                                lives_c9_ver = ca["lives_col9_verified"]
                                lives_src = None if lives_c9_ver is None else f"col9_visual_{ca['status']}"
                                lives_audit_note = ca["note"]
                                break
                    if lives_c9_ver is not None:
                        lives_best = lives_c9_ver
                    elif lives_c8_num is not None:
                        lives_best = lives_c8_num
                        lives_src = "col8_particulars_text_only"
                    else:
                        lives_best = None

                    linfo, prev_sev, lflags = _parse_loss_col(row_cols[10], prev_sev)

                    # Guard against stray bleed-through ink rows (e.g. stray '10' above 1914 p217 Rapids Prince)
                    non_empty_core = sum(
                        1 for x in (v_name, age_raw, reg_port_raw, rig_raw_all, ton_raw, voyage_raw, place_raw, part_raw_all, linfo["remarks_or_loss_raw"])
                        if x
                    )
                    if not v_name and non_empty_core <= 2:
                        continue

                    lat, lon, coords_raw, coords_status = _parse_coords_any(place_raw)
                    cause_harm, cause_ocr_punct = _harmonize_wreck_cause(nature_raw, part_raw_all)
                    # Note: place/nature can still trigger extract_visibility on words like 'Fog', none expected in 11-col
                    vis = extract_visibility(part_raw_all or "")
                    light = extract_light_regime(part_raw_all or "")
                    clocks = extract_clock_mentions(part_raw_all or "")
                    lhs = _extract_lights_any(place_raw)
                    combined_event = " | ".join(x for x in (nature_raw, place_raw, linfo["remarks_or_loss_raw"]) if x)

                    flags = list(dflags) + list(lflags)
                    if v_name and RE_NON_ASCII_SUSPECT.search(v_name) and "non_ascii_ocr_char" not in flags:
                        flags.append("non_ascii_ocr_char")
                    if not v_name:
                        flags.append("missing_vessel_name")
                    if ton_suspect:
                        flags.append("tonnage_parse_suspect")
                    if ton_dec_space:
                        flags.append("tonnage_decimal_space_inferred")
                    if cause_ocr_punct:
                        flags.append("ocr_cause_minor_punct")
                    if voyage_raw and re.match(r"^\d", voyage_raw) and not re.match(r"^\d+\s*miles", voyage_raw, re.I):
                        flags.append("voyage_starts_with_digit_possible_rule_overflow")
                    if rig_raw_all and re.search(r"\b\d+$", rig_raw_all):
                        flags.append("rig_ends_with_digit_possible_rule_overflow")
                    if not g["grid"]["status"].startswith("ok"):
                        flags.append("grid_low_confidence")
                    if pno in vmeta["header_typo_pages"]:
                        flags.append("printed_header_year_typo_1912_for_1911")
                    if coords_status == "missing_hemisphere":
                        flags.append("coords_missing_hemisphere")
                    elif coords_status == "invalid_minutes":
                        flags.append("coords_invalid_minutes_or_printer_typo")
                    if lives_src and "printer_anomaly" in lives_src:
                        flags.append("lives_col9_printer_anomaly_verified")

                    # Apply visually verified row notes (never overwriting raw OCR fields!)
                    v_name_ver = v_name
                    is_dup_print = False
                    cell_notes: list[str] = [n for n in (lives_audit_note,) if n]
                    ver_status = "ai_visually_verified_col9_only" if lives_audit_note else "extracted_vision_ocr_unverified"
                    for (nsid, npno, nkey), ndata in WRECK_CELL_NOTES.items():
                        if nsid == sid and npno == pno:
                            matched = False
                            if nkey.startswith("y="):
                                matched = abs(ay - float(nkey[2:])) <= 0.032 and (not v_name or nkey == "y=0.11")
                            elif nkey in v_low_cmp:
                                matched = True
                            if matched:
                                if "vessel_name_verified" in ndata:
                                    v_name_ver = ndata["vessel_name_verified"]
                                if ndata.get("is_printed_duplicate_row"):
                                    is_dup_print = True
                                    flags.append("printed_duplicate_row_in_source")
                                if ndata.get("audit_note"):
                                    cell_notes.append(ndata["audit_note"])
                                ver_status = "ai_visually_verified_against_scan"

                    all_confs = [l["conf"] for rc in row_cols for l in rc]
                    mean_conf = round(sum(all_confs) / len(all_confs), 4) if all_confs else 0.0
                    if mean_conf < 0.85:
                        flags.append("ocr_mean_conf_below_085")

                    page_row_count += 1
                    row_uid = f"{sid}:wreck:p{pno:03d}:r{page_row_count:02d}"
                    rec_hash = stable_hash(sid, pno, page_row_count, v_raw_all, dinfo["date_raw"], place_raw, part_raw_all)
                    iy = dinfo["incident_year"]
                    iso = dinfo["incident_date_iso"]
                    wstat = "post_1913" if ((iy is not None and iy > 1913) or (iso is not None and iso > CUTOFF_DATE_ISO)) else "in_window_le_1913"
                    qtier = "clean" if not flags else "flagged_needs_review"

                    rows.append(
                        {
                            "record_uid": row_uid,
                            "record_kind": "casualty_register_row",
                            "source_id": sid,
                            "ia_identifier": vol.ia_identifier,
                            "sessional_year": vol.sessional_year,
                            "appendix_no": app_no,
                            "table_scope": scope,
                            "pdf_page": pno,
                            "scandata_leaf": pno - 1,
                            "printed_page": prec.get("printed_page_ia"),
                            "page_row_idx": page_row_count,
                            "row_y_norm": round(ay, 4),
                            "source_pdf_rel": pdf_rel,
                            "ia_details_url": f"https://archive.org/details/{vol.ia_identifier}/page/n{pno - 1}/mode/1up",
                            "rights_class": vol.rights_class,
                            "printed_header_raw": header_text or None,
                            "printer_typo_note": vmeta["header_typo_pages"].get(pno),
                            "is_printed_duplicate_row": is_dup_print,
                            "record_sha256": rec_hash,
                            **dinfo,
                            "window_status": wstat,
                            "vessel_cell_raw": v_raw_all,
                            "vessel_name_raw": v_name,
                            "vessel_name_verified": v_name_ver,
                            "vessel_name_norm": norm_vessel_name(v_name_ver),
                            "official_no_raw": off_no,
                            "age_raw": age_raw,
                            "age_years": age_years,
                            "registered_port_raw": reg_port_raw,
                            "rig_material_propulsion_raw": rig_raw_all,
                            "tonnage_raw": ton_raw,
                            "register_tonnage_num": ton_num,
                            "voyage_raw": voyage_raw,
                            "place_raw": place_raw,
                            "incident_lat_printed": lat,
                            "incident_lon_printed": lon,
                            "printed_coords_raw": coords_raw,
                            "particulars_cell_raw": part_raw_all,
                            "casualty_nature_raw": nature_raw,
                            "master_name_raw": master_raw,
                            "cause_harmonized": cause_harm,
                            "lives_lost_raw": lives_raw,
                            "lives_lost_col9_ocr_num": lives_ocr_num,
                            "lives_lost_col9_verified": lives_c9_ver,
                            "lives_lost_col8_text_num": lives_c8_num,
                            "lives_lost_num": lives_best,
                            "lives_lost_source": lives_src,
                            **linfo,
                            "incident_time_local_raw": clocks[0]["raw"] if clocks else None,
                            "incident_time_24h": clocks[0]["time_24h"] if clocks else None,
                            "light_regime_explicit": light["light_regime_explicit"],
                            "light_evidence_quote": light["quote"],
                            "visibility_explicit": vis["visibility_explicit"],
                            "fog_explicit_flag": vis["fog_explicit_flag"],
                            "visibility_evidence_quote": vis["quote"],
                            "fog_equipment_only_flag": vis["fog_equipment_only"],
                            "lighthouses_mentioned_json": json.dumps(lhs, ensure_ascii=False) if lhs else None,
                            "lighthouses_mentioned_count": len(lhs),
                            "event_text_raw": combined_event or None,
                            "deliberation_finding_text_raw": None,
                            "ocr_engine": "apple_vision_accurate_langcorr_per_col_1.5x",
                            "ocr_mean_conf": mean_conf,
                            "grid_status": g["grid"]["status"],
                            "row_quality_flags": "|".join(flags) if flags else None,
                            "has_quality_flag": bool(flags),
                            "row_quality_tier": qtier,
                            "audit_note": " | ".join(cell_notes) if cell_notes else None,
                            "verification_status": ver_status,
                        }
                    )

            page_stats.append(
                {
                    "source_id": sid,
                    "pdf_page": pno,
                    "printed_page": prec.get("printed_page_ia"),
                    "table_kind": g["table_kind"],
                    "y_body_start": round(y_body_start, 4),
                    "divider_y": round(divider_y, 4) if divider_y is not None else None,
                    "gutter_straddles": 0,  # structurally impossible in per-column cropped OCR
                    "grid_status": g["grid"]["status"],
                    "skew_deg": g["grid"]["skew_deg"],
                    "rows_extracted": page_row_count,
                    "header_text_raw": header_text[:180],
                }
            )
    return rows, page_stats


if __name__ == "__main__":
    rows, stats = parse_all_wrecks()
    print(f"Total wreck rows: {len(rows)} across {len(stats)} pages")
    print("By (source_id, scope):", dict(sorted(Counter((r["source_id"], r["table_scope"]) for r in rows).items())))
    fc = Counter()
    for r in rows:
        if r["row_quality_flags"]:
            for f in r["row_quality_flags"].split("|"):
                fc[f] += 1
    print("Flags:", dict(fc))
    print("Non-null rig:", sum(1 for r in rows if r["rig_material_propulsion_raw"]), "/", len(rows))
    print("Non-null date_raw:", sum(1 for r in rows if r["date_raw"]), "/", len(rows))
    print("Non-null date_iso:", sum(1 for r in rows if r["incident_date_iso"]), "/", len(rows))
    print("Non-null tonnage_num:", sum(1 for r in rows if r["register_tonnage_num"] is not None), "/", len(rows))
    print("Coords printed:", sum(1 for r in rows if r["printed_coords_raw"]), "parsed:", sum(1 for r in rows if r["incident_lat_printed"] is not None))
    print("Lighthouses mentioned:", sum(1 for r in rows if r["lighthouses_mentioned_count"] > 0))
    print("Cause breakdown:", dict(Counter(r["cause_harmonized"] for r in rows)))
