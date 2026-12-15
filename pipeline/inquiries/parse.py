"""Parsers for downloaded pre-1914 formal inquiry volumes.

Implemented extractors:
1. ``parse_rothery_1882`` — Full-narrative official UK Board of Trade Wreck
   Commissioner judgments (1876-1880), with DjVuXML scan-page alignment.
2. ``parse_nautical_magazine`` — Numbered UK Board of Trade Official Inquiries at
   Home & Abroad (1877-1892, 9 volumes; 1876 has 0 entries).
3. ``parse_standalone_dwc_or_titanic`` — Standalone formal investigation reports
   (UK *Titanic* 1912; Canada Dominion Wreck Commissioner Sessional Papers 277 &
   278 of 1914 — the two 1914 cases are cleanly isolated into post-1913 output).

Note on Canada Dept. of Marine & Fisheries Annual Reports (1909-1915, 7 volumes):
Their Wreck Commissioner appendices are printed as rotated landscape tables or
multi-column layouts where vessel names detach from narrative rows in IA's
``_djvu.txt`` OCR. Rather than mis-pairing columns, we record those downloaded
volumes transparently in the inventory as ``pending_column_aware_ocr`` and do not
emit unaligned rows.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from typing import Any

from .catalog import SOURCES, SourceSpec
from .download import RAW_DIR, REPO_ROOT
from .extract_utils import (
    MONTH_PAT,
    RE_DATE_DMY,
    RE_DATE_MDY,
    RE_IMPACT_COLLISION,
    RE_IMPACT_LOSS,
    RE_IMPACT_SEA_GUARD,
    RE_IMPACT_STRANDING,
    RE_ORDINAL_DAY_ONLY,
    classify_clock_role,
    clean_text,
    extract_clock_mentions,
    extract_light_regime,
    extract_lighthouses,
    extract_printed_coords,
    extract_visibility,
    harmonize_cause,
    norm_month,
    norm_vessel_name,
    parse_all_dates,
    parse_single_date,
    split_sentences,
    stable_hash,
)

# Running-header / footer cleaners for Nautical Magazine OCR
RE_NM_NOISE_LINE = re.compile(
    r"^\s*(?:Digitized\s+by\s+Google|Google|OUR\s+OFFICIAL\s+LOG\.?|"
    r"[\d$S§]{1,4}\s+OUR\s+OFFICIAL\s+LOG\.?|OUR\s+OFFICIAL\s+LOG\.?\s+[\d$S§]{1,4}|"
    r"THE\s+NAUTICAL\s+MAGAZINE\.?.*|\d{1,4}\s*)\s*$",
    re.I,
)
RE_NM_INQUIRY_HELD = re.compile(
    r"\bInquiry\s+held\s+(?:at|by|on|in|before)\b", re.I
)
RE_NM_SECTION_HDR = re.compile(
    r"\bOfficial\s+Inquir(?:ies|y)\s+(at\s+Home|Abroad)(?:[,\s]+(\d{4}))?", re.I
)


def _load_manifest_map() -> dict[str, dict[str, Any]]:
    mp = RAW_DIR / "raw_manifest.json"
    data = json.loads(mp.read_text(encoding="utf-8"))
    return {v["source_id"]: v for v in data["volumes"]}


def _file_info(ventry: dict[str, Any], role: str) -> dict[str, Any] | None:
    for f in ventry.get("files", []):
        if f.get("role") == role and f.get("status") in ("cached", "downloaded"):
            return f
    return None


def _rothery_pages_from_djvu_xml(xml_path: Path) -> list[tuple[int, str]]:
    """Extract (1-based scan page index, plain page text) from IA DjVuXML."""
    pages: list[tuple[int, str]] = []
    page_idx = 0
    # Stream-parse to stay fast and low-memory
    lines: list[str] = []
    cur_line: list[str] = []
    in_page = False
    for event, elem in ET.iterparse(str(xml_path), events=("start", "end")):
        tag = elem.tag
        if event == "start" and tag == "OBJECT":
            page_idx += 1
            in_page = True
            lines = []
        elif event == "start" and tag == "LINE" and in_page:
            cur_line = []
        elif event == "end" and tag == "WORD" and in_page:
            if elem.text:
                cur_line.append(elem.text)
            elem.clear()
        elif event == "end" and tag == "LINE" and in_page:
            if cur_line:
                lines.append(" ".join(cur_line))
            cur_line = []
            elem.clear()
        elif event == "end" and tag == "OBJECT":
            pages.append((page_idx, "\n".join(lines)))
            in_page = False
            elem.clear()
    return pages


def _extract_location_from_sentence(sentence: str) -> str | None:
    """Extract a verbatim printed location phrase anchored to a casualty verb."""
    pats = [
        r"(?:stranded|grounded|went\s+ashore|ran\s+ashore|ran\s+aground|got\s+aground|"
        r"went\s+on\s+shore|ran\s+on\s+shore|went\s+on|ran\s+on|ran\s+upon|drove\s+ashore|"
        r"driven\s+ashore|took\s+the\s+ground|touched\s+(?:the\s+ground\s+)?|beached|"
        r"struck(?:\s+heavily|\s+hard)?|wrecked|lost|foundered|sank|abandoned|capsized|"
        r"collided|came\s+into\s+collision|in\s+collision\s+with\s+[^,;.]{2,60}|"
        r"collision\s+(?:occurred|took\s+place))\s+"
        r"((?:about\s+\d[\d\s/\-\.]*(?:miles?|cables?|yards?)\s+[NSEW\.by\s]{1,10}\s+of\s+)?"
        r"(?:on|upon|near|off|at|in|inside|outside|below|above|between|close\s+to|adjacent\s+to|within|entering|leaving|opposite|abreast\s+of)\s+"
        r"(?:the\s+)?[A-Z0-9][^.;\n]{2,110})",
    ]
    for pat in pats:
        m = re.search(pat, sentence, re.I)
        if m:
            loc = m.group(1).strip()
            # Trim trailing date clause (", on the 5th of January" or ", June 22, 1892")
            loc = re.sub(
                rf",?\s+(?:on\s+(?:the\s+|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)?"
                rf"(?:\d{{1,2}}(?:st|nd|rd|th)?\s+of\s+|{MONTH_PAT})|{MONTH_PAT}\s+\d{{1,2}}).*$",
                "",
                loc,
                flags=re.I,
            ).strip(" ,;:-")
            # Trim trailing subordinate clause
            loc = re.sub(
                r",?\s+(?:and\s+(?:became|subsequently|ultimately|was|were|remained|shortly|had|the\s+crew|all\s+hands)|"
                r"where\s+she|while\s+|whilst\s+|when\s+|whereby|during\s+a|in\s+a\s+(?:thick|dense|heavy)\s+fog|"
                r"at\s+about\s+\d|about\s+\d|at\s+\d|where\s+her|with\s+loss\s+of|the\s+vessel|the\s+master).*$",
                "",
                loc,
                flags=re.I,
            ).strip(" ,;:-")
            if len(loc) >= 4:
                return loc[:160]
    return None


def _parse_inquiry_header_date(line: str) -> tuple[str | None, str | None, int | None, int | None, int | None]:
    # Extract the LAST year mentioned and first valid day+month on the 'Inquiry held' line
    ym = re.findall(r"\b(18[6-9]\d|19[01]\d)\b", line)
    default_yr = int(ym[-1]) if ym else None
    iso, raw, yr, mo, dy = parse_single_date(line, default_year=default_yr)
    return iso, line.strip()[:140], yr or default_yr, mo, dy


def parse_rothery_1882(spec: SourceSpec, ventry: dict[str, Any], *, narratives: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Parse Rothery & Squarey (1882) Board of Trade Wreck Commissioner Digest."""
    xml_info = _file_info(ventry, "djvu_xml")
    txt_info = _file_info(ventry, "djvu_txt")
    if xml_info:
        pages = _rothery_pages_from_djvu_xml(REPO_ROOT / xml_info["path"])
        src_sha = xml_info["sha256"]
        src_rel = xml_info["path"]
    elif txt_info:
        raw_t = (REPO_ROOT / txt_info["path"]).read_text(encoding="utf-8", errors="replace")
        pages = [(1, raw_t)]
        src_sha = txt_info["sha256"]
        src_rel = txt_info["path"]
    else:
        return []

    # Build concatenated text with exact character-offset -> scan-page index map
    chunks: list[str] = []
    page_spans: list[tuple[int, int, int]] = []  # (start_char, end_char, scan_page)
    cursor = 0
    for pno, ptxt in pages:
        # Remove top running header lines like "WRECK COMMISSIONERS' JUDGMENTS." or standalone page number
        kept_lines = []
        raw_lines = ptxt.splitlines()
        for idx, ln in enumerate(raw_lines):
            s = ln.strip()
            if idx <= 2 and (re.fullmatch(r"\d{1,3}", s) or "Digitized by Google" in s):
                continue
            if idx >= len(raw_lines) - 2 and ("Digitized by Google" in s or s == "Google"):
                continue
            kept_lines.append(ln)
        body = "\n".join(kept_lines) + "\n\n"
        start = cursor
        chunks.append(body)
        cursor += len(body)
        page_spans.append((start, cursor, pno))
    full_text = "".join(chunks)

    def char_to_page(pos: int) -> int:
        # Binary search
        lo, hi = 0, len(page_spans) - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            s, e, p = page_spans[mid]
            if pos < s:
                hi = mid - 1
            elif pos >= e:
                lo = mid + 1
            else:
                return p
        return page_spans[-1][2] if page_spans else 1

    # Locate all "Inquiry held ..." headers (after the front-matter index)
    inq_matches = list(re.finditer(r"(?m)^\s*[IT1]n[gq]uiry\s+h[eo]ld\b[^\n]{5,140}", full_text))
    records: list[dict[str, Any]] = []
    for i, m in enumerate(inq_matches):
        # Skip front matter if before first real judgment ("DIGEST")
        if m.start() < 20000:
            continue
        # Look backwards up to 4 non-empty lines for vessel name + cause header
        prev_block = full_text[max(0, m.start() - 320):m.start()]
        prev_lines = [ln.strip() for ln in prev_block.splitlines() if ln.strip()]
        vessel_line = prev_lines[-1] if len(prev_lines) >= 1 else ""
        cause_line = prev_lines[-2] if len(prev_lines) >= 2 else ""
        # Check if vessel_line looks like an uppercase quoted ship title; sometimes wrapped
        if len(prev_lines) >= 3 and len(vessel_line) < 6 and vessel_line.upper() in ("S.S.", "8.8.", "S.S"):
            vessel_line = prev_lines[-2] + " " + vessel_line
            cause_line = prev_lines[-3]

        # Clean header start position for previous case boundary
        case_end = inq_matches[i + 1].start() - 180 if i + 1 < len(inq_matches) else len(full_text)
        # Trim case_end at blank line before next case's cause/vessel header
        if i + 1 < len(inq_matches):
            nxt_prev = full_text[max(m.end(), inq_matches[i + 1].start() - 320):inq_matches[i + 1].start()]
            # Drop last 2 non-empty lines belonging to next case
            nlines = nxt_prev.splitlines(keepends=True)
            dropped = 0
            cut = len(nlines)
            for k in range(len(nlines) - 1, -1, -1):
                if nlines[k].strip():
                    dropped += 1
                    cut = k
                    if dropped >= 2:
                        break
            case_end = max(m.end(), inq_matches[i + 1].start() - 320) + sum(len(x) for x in nlines[:cut])

        inquiry_line = m.group(0).strip()
        raw_body = full_text[m.end():case_end]
        # Strip leading Assessors line
        body_no_assess = re.sub(r"^\s*Asses[sb]ors\s*:[^\n]*\n?", "", raw_body, count=1, flags=re.I)
        # Stop at index/appendix if last case
        body_clean = clean_text(body_no_assess)
        # Cap runaway tail on last case
        if i == len(inq_matches) - 1:
            idx_m = re.search(r"\bINDEX\s+OF\b|\bAPPENDIX\b|\bLONDON\s*:\s*PRINTED\b", body_clean)
            if idx_m:
                body_clean = body_clean[:idx_m.start()].strip()

        if narratives is not None:
            narratives[f"{spec.source_id}#{i+1:03d}"] = body_clean

        page_start = char_to_page(m.start())
        page_end = char_to_page(max(m.start(), case_end - 1))

        # Parse inquiry date
        inq_iso, inq_raw, inq_yr, inq_mo, inq_dy = _parse_inquiry_header_date(inquiry_line)
        # Clean vessel name (strip stray OCR quotation marks around ship titles)
        vessel_raw = re.sub(r"^[\"'‘“«*<•.,'\-~\s]+|[\"'’”»*>.,\s]+$", "", vessel_line).strip()
        vessel_raw = re.sub(r'["\'‘“’”«»]', "", vessel_raw)
        vessel_raw = re.sub(r"\s+", " ", vessel_raw).strip()
        # Keep cause header only if it contains a maritime casualty keyword or em-dash
        cause_raw = cause_line.strip(" .") if ("—" in cause_line or "--" in cause_line or harmonize_cause(cause_line)) else None
        if cause_raw and len(cause_raw) > 140:
            cause_raw = None
        cause_harm = harmonize_cause(cause_raw)

        sentences = split_sentences(body_clean)
        # Identify impact/casualty sentences (excluding 'struck by a sea' and 'lifeboat capsized')
        impact_idxs = []
        for idx, s in enumerate(sentences):
            if re.search(r"\b(?:The\s+Court\s+(?:considered|found|held|suspended|cancelled|was\s+of\s+opinion))\b", s):
                continue
            sg = RE_IMPACT_SEA_GUARD.sub(" ", s)
            if RE_IMPACT_STRANDING.search(sg) or RE_IMPACT_COLLISION.search(sg) or RE_IMPACT_LOSS.search(sg):
                impact_idxs.append(idx)

        # Extract incident date: scan sentences sequentially tracking last known (year, month) from voyage context
        last_yr: int | None = None
        last_mo: int | None = None
        inc_iso: str | None = None
        inc_raw: str | None = None
        inc_yr: int | None = None
        inc_mo: int | None = None
        inc_dy: int | None = None
        inc_date_prec: str | None = None
        voyage_dep_date: str | None = None
        is_aband_case = (cause_harm == "abandoned")

        for idx, s in enumerate(sentences[:25]):
            dates = parse_all_dates(s)
            is_dep = bool(re.search(r"\b(?:left|sailed\s+from|departed\s+from|put\s+to\s+sea|cleared\s+from)\b", s, re.I))
            is_imp = idx in impact_idxs or (is_aband_case and bool(re.search(r"\babandoned\b", s, re.I)))
            for dt in dates:
                if dt["year"] is not None:
                    # Reject inquiry year/date mismatch (e.g. build year isn't a day-month-year usually)
                    if re.search(rf"\bbuilt\b.{{0,25}}{re.escape(dt['raw'])}", s, re.I):
                        continue
                    last_yr = dt["year"]
                last_mo = dt["month"]
                if is_dep and voyage_dep_date is None and last_yr:
                    try:
                        voyage_dep_date = date(last_yr, dt["month"], dt["day"]).isoformat()
                    except ValueError:
                        pass
                if is_imp and inc_iso is None:
                    y_use = dt["year"] or last_yr
                    if y_use is not None:
                        try:
                            cand_d = date(y_use, dt["month"], dt["day"])
                            # Must not be after inquiry date
                            if inq_iso and cand_d.isoformat() > inq_iso:
                                continue
                            # Skip if this exact date immediately follows 'left'/'sailed' and not the impact
                            before = s[max(0, dt["start"] - 45):dt["start"]]
                            if re.search(r"\b(?:left|sailed|built|registered)\b", before, re.I) and not re.search(r"\b(?:struck|stranded|grounded|collided|sank|foundered|lost|abandoned|wrecked|ashore)\b", before, re.I):
                                continue
                            inc_iso = cand_d.isoformat()
                            inc_raw = dt["raw"]
                            inc_yr, inc_mo, inc_dy = y_use, dt["month"], dt["day"]
                            inc_date_prec = "day_exact" if dt["year"] else "day_resolved_from_voyage_context"
                        except ValueError:
                            pass
            # Also check ordinal day-only ("on the 6th") inside an impact sentence or immediately preceding it
            if inc_iso is None and last_yr and last_mo:
                mo_ord = RE_ORDINAL_DAY_ONLY.search(s)
                if mo_ord:
                    dy_cand = int(mo_ord.group(1))
                    if 1 <= dy_cand <= 31:
                        # Only accept on an impact sentence (not random earlier passage)
                        if is_imp:
                            try:
                                cand_d = date(last_yr, last_mo, dy_cand)
                                if not (inq_iso and cand_d.isoformat() > inq_iso):
                                    inc_iso = cand_d.isoformat()
                                    inc_raw = mo_ord.group(0)
                                    inc_yr, inc_mo, inc_dy = last_yr, last_mo, dy_cand
                                    inc_date_prec = "day_resolved_from_voyage_context"
                            except ValueError:
                                pass

        # If no date was in the exact impact sentence, check if the very sentence immediately preceding
        # the first impact sentence gives a dated narrative transition (not departure)
        if inc_iso is None and impact_idxs:
            fi = impact_idxs[0]
            # Find most recent non-departure date before fi
            for j in range(fi - 1, max(-1, fi - 4), -1):
                s = sentences[j]
                if re.search(r"\b(?:left|sailed\s+from|departed|built)\b", s, re.I):
                    continue
                dts = parse_all_dates(s)
                if dts:
                    dt = dts[-1]
                    y_use = dt["year"] or last_yr
                    if y_use:
                        try:
                            cand_d = date(y_use, dt["month"], dt["day"])
                            if not (inq_iso and cand_d.isoformat() > inq_iso):
                                inc_iso = cand_d.isoformat()
                                inc_raw = dt["raw"]
                                inc_yr, inc_mo, inc_dy = y_use, dt["month"], dt["day"]
                                inc_date_prec = "day_from_preceding_sentence"
                                break
                        except ValueError:
                            pass
                mo_ord = RE_ORDINAL_DAY_ONLY.search(s)
                if mo_ord and last_yr and last_mo:
                    dy_cand = int(mo_ord.group(1))
                    try:
                        cand_d = date(last_yr, last_mo, dy_cand)
                        if not (inq_iso and cand_d.isoformat() > inq_iso):
                            inc_iso = cand_d.isoformat()
                            inc_raw = mo_ord.group(0)
                            inc_yr, inc_mo, inc_dy = last_yr, last_mo, dy_cand
                            inc_date_prec = "day_from_preceding_sentence"
                            break
                    except ValueError:
                        pass

        # If year still unknown, leave inc_iso None; do NOT copy inquiry year as incident year
        # Extract clock times strictly anchored to impact
        accepted_time: dict[str, Any] | None = None
        accepted_role: str | None = None
        accepted_sent_idx: int | None = None
        excluded_times: list[dict[str, str]] = []

        for idx, s in enumerate(sentences[:30]):
            mentions = extract_clock_mentions(s)
            for ment in mentions:
                role = classify_clock_role(s, ment, allow_abandon_as_primary=is_aband_case)
                if role in ("incident_stranding", "incident_collision", "incident_loss", "incident_abandonment"):
                    if accepted_time is None:
                        accepted_time = ment
                        accepted_role = role
                        accepted_sent_idx = idx
                    else:
                        # Prefer a meridiem-known time if the first was meridiem-unknown and same sentence
                        if not accepted_time["meridiem_known"] and ment["meridiem_known"] and idx == accepted_sent_idx:
                            excluded_times.append({"raw": accepted_time["raw"], "role": "superseded_meridiem_unknown"})
                            accepted_time = ment
                            accepted_role = role
                        else:
                            excluded_times.append({"raw": ment["raw"], "role": f"secondary_{role}"})
                else:
                    excluded_times.append({"raw": ment["raw"], "role": role})

        # Center time_evidence_quote cleanly on accepted_time and preserve time_status
        if accepted_time and accepted_sent_idx is not None:
            time_status = "anchored_incident_impact" if accepted_role != "incident_abandonment" else "anchored_abandonment"
            sa = sentences[accepted_sent_idx]
            qs = max(0, accepted_time["start"] - 140)
            qe = min(len(sa), accepted_time["end"] + 260)
            time_quote = sa[qs:qe].strip()
        elif excluded_times:
            time_status = "clock_present_non_incident_only"
            time_quote = None
        else:
            time_status = "no_clock_mention"
            time_quote = None

        # Anchor window for visibility & light:
        # First check strict +-1 sentence; if absent, check broader narrative context [anchor-4 : anchor+2]
        # and record exact scope ('incident_sentence_pm1' vs 'incident_context_window').
        anchor_idx = accepted_sent_idx if accepted_sent_idx is not None else (impact_idxs[0] if impact_idxs else None)
        if anchor_idx is not None:
            tight_text = " ".join(sentences[max(0, anchor_idx - 1):min(len(sentences), anchor_idx + 2)])
            vis = extract_visibility(tight_text)
            if vis["visibility_explicit"] is not None:
                vis_scope = "incident_sentence_pm1"
            else:
                ctx_start = max(0, anchor_idx - 4)
                ctx_text = " ".join(sentences[ctx_start:min(len(sentences), anchor_idx + 2)])
                # Avoid reaching across a full Court-finding header into unrelated commentary
                vis_ctx = extract_visibility(ctx_text)
                if vis_ctx["visibility_explicit"] is not None:
                    vis = vis_ctx
                    vis_scope = "incident_context_window"
                else:
                    vis_scope = None
            # Extract lexical light strictly from the immediate clause around accepted_time when available
            # (prevents 'At noon of the 8th' noon-sights from leaking into a 9 p.m. stranding)
            if accepted_sent_idx is not None and accepted_time is not None:
                sent_a = sentences[accepted_sent_idx]
                ls = max(0, accepted_time["start"] - 90)
                le = min(len(sent_a), accepted_time["end"] + 160)
                light = extract_light_regime(sent_a[ls:le])
                if light["light_regime_explicit"] is None:
                    # Also reject 'noon' from adjacent sentence if it wasn't the incident clause
                    light = extract_light_regime(re.sub(r"\b(?:at|about)\s+noon\b", " ", sent_a, flags=re.I))
            else:
                light = extract_light_regime(sentences[anchor_idx])
        else:
            vis = {"visibility_explicit": None, "fog_explicit_flag": None, "quote": None, "fog_equipment_only": False}
            vis_scope = None
            light = {"light_regime_explicit": None, "quote": None, "tod_phrase": None}

        # Narrative-wide visibility hint (separate from strict incident-window visibility!)
        vis_all = extract_visibility(" ".join(sentences[:25]))
        narrative_vis_hint = vis_all["visibility_explicit"] if vis["visibility_explicit"] is None else None

        # Printed location & printed coordinates
        lat_p, lon_p, coord_raw = extract_printed_coords(body_clean[:5000])
        loc_raw: str | None = None
        cand_idxs: list[int] = []
        if anchor_idx is not None:
            cand_idxs.extend([anchor_idx, max(0, anchor_idx - 1), min(len(sentences) - 1, anchor_idx + 1)])
        cand_idxs.extend(impact_idxs[:4])
        seen_ci: set[int] = set()
        for idx in cand_idxs:
            if idx in seen_ci or not (0 <= idx < len(sentences)):
                continue
            seen_ci.add(idx)
            loc_raw = _extract_location_from_sentence(sentences[idx])
            if loc_raw:
                break
        if loc_raw is None and anchor_idx is not None:
            # Look for explicit positional anchor in the anchor window ("when 35 miles ... of Gibraltar", "off Point Lynas", "below the Mucking Light")
            loc_win = " ".join(sentences[max(0, anchor_idx - 2):min(len(sentences), anchor_idx + 2)])
            ml = re.search(
                r"\bwhen\s+((?:about\s+)?(?:a\s+mile|\d[\d\s/\-\.]*\s*miles?)\s+[A-Za-z.\s]{1,20}\s+of\s+[A-Z][A-Za-z'\-\s]{2,45}|"
                r"(?:about\s+)?(?:a\s+mile(?:\s+and\s+a-?half)?|\d[\d\s/\-\.]*\s*miles?)\s+['\"]?(?:b|f)?elow\s+the\s+[A-Z][A-Za-z'\-\s]{2,40}|"
                r"(?:off|near|abreast\s+of|in\s+the\s+vicinity\s+of|between)\s+(?:the\s+)?[A-Z][A-Za-z'\-\s]{2,50})",
                loc_win,
            )
            if ml:
                loc_raw = ml.group(1).strip(" ,;:-")[:160]
        if loc_raw is None and cause_raw:
            # Sometimes cause header itself names a harbour/place: "Stranding— Arbroath Harbour— Steering Gear"
            parts = [p.strip() for p in re.split(r"—|--", cause_raw) if p.strip()]
            for p in parts[1:]:
                if re.search(r"\b(?:Harbour|Bay|Head|Point|Island|Rocks?|Sands?|Shoal|River|Strait|Channel|Coast|Bank|Reef|Cape|Bar|Sound|Loch|Firth|Lighthouse|Lightship)\b", p):
                    loc_raw = p
                    break

        lights_mentioned = extract_lighthouses(body_clean[:5000])
        # Fallback cause from body if header didn't yield one
        if cause_harm is None and impact_idxs:
            cause_harm = harmonize_cause(sentences[impact_idxs[0]])

        snippet = (sentences[anchor_idx][:500] if anchor_idx is not None else body_clean[:500])
        rec_sha = stable_hash(spec.source_id, i + 1, vessel_raw, inquiry_line, body_clean[:800])
        page_url = f"https://archive.org/details/{spec.ia_identifier}/page/n{max(0, page_start - 1)}/mode/1up"

        records.append({
            "record_uid": f"{spec.source_id}#{i+1:03d}",
            "source_id": spec.source_id,
            "series": spec.series,
            "source_kind": spec.source_kind,
            "jurisdiction": spec.jurisdiction,
            "ia_identifier": spec.ia_identifier,
            "source_url": page_url,
            "source_file_rel": src_rel,
            "source_file_sha256": src_sha,
            "record_sha256": rec_sha,
            "page_start": page_start,
            "page_end": page_end,
            "official_inquiry_no": None,
            "section_kind": "home_wreck_commissioner",
            "rights_class": spec.rights_class,
            "rights_statement": spec.rights_statement,
            "vessel_name_raw": vessel_raw or None,
            "vessel_name_norm": norm_vessel_name(vessel_raw),
            "incident_date_raw": inc_raw,
            "incident_date_iso": inc_iso,
            "incident_year": inc_yr,
            "incident_month": inc_mo,
            "incident_day": inc_dy,
            "incident_date_precision": inc_date_prec,
            "voyage_departure_date_iso": voyage_dep_date,
            "inquiry_date_raw": inq_raw,
            "inquiry_date_iso": inq_iso,
            "inquiry_year": inq_yr,
            "inquiry_court_place": "London (Wreck Commissioner's Court)" if inq_raw else None,
            "incident_time_local_raw": accepted_time["raw"] if accepted_time else None,
            "incident_time_24h": accepted_time["time_24h"] if accepted_time else None,
            "time_meridiem_known": bool(accepted_time["meridiem_known"]) if accepted_time else None,
            "clock_period_bucket": accepted_time["bucket"] if accepted_time else None,
            "time_anchor_role": accepted_role,
            "time_anchor_status": time_status,
            "time_evidence_quote": time_quote,
            "non_incident_times_excluded_json": json.dumps(excluded_times[:12], ensure_ascii=False) if excluded_times else None,
            "non_incident_times_count": len(excluded_times),
            "light_regime_explicit": light["light_regime_explicit"],
            "light_tod_phrase": light["tod_phrase"],
            "light_evidence_quote": light["quote"],
            "visibility_explicit": vis["visibility_explicit"],
            "fog_explicit_flag": vis["fog_explicit_flag"],
            "visibility_scope": vis_scope,
            "visibility_evidence_quote": vis["quote"],
            "fog_equipment_only_flag": bool(vis["fog_equipment_only"]),
            "narrative_visibility_hint": narrative_vis_hint,
            "location_printed_raw": loc_raw,
            "incident_lat_printed": lat_p,
            "incident_lon_printed": lon_p,
            "printed_coords_raw": coord_raw,
            "cause_raw": cause_raw,
            "cause_harmonized": cause_harm,
            "lighthouses_mentioned_json": json.dumps(lights_mentioned, ensure_ascii=False) if lights_mentioned else None,
            "lighthouses_mentioned_count": len(lights_mentioned),
            "verification_status": "extracted_ocr_unverified",
            "evidence_snippet": snippet,
            "narrative_chars": len(body_clean),
        })
    return records


def parse_nautical_magazine(spec: SourceSpec, ventry: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse numbered & unnumbered Official Inquiries at Home/Abroad in Nautical Magazine."""
    txt_info = _file_info(ventry, "djvu_txt")
    if not txt_info:
        return []
    raw_t = (REPO_ROOT / txt_info["path"]).read_text(encoding="utf-8", errors="replace")
    src_sha = txt_info["sha256"]
    src_rel = txt_info["path"]

    # Strip running headers/footers line by line
    lines = [ln for ln in raw_t.splitlines() if not RE_NM_NOISE_LINE.match(ln)]
    joined = "\n".join(lines)

    # Track section headers (Home vs Abroad) positions
    sec_events = [(m.start(), "home" if "home" in m.group(1).lower() else "abroad") for m in RE_NM_SECTION_HDR.finditer(joined)]

    def section_at(pos: int) -> str:
        cur = "unknown"
        for sp, sk in sec_events:
            if sp <= pos:
                cur = sk
            else:
                break
        return cur

    # Split into blank-line separated paragraphs
    paras: list[tuple[int, str]] = []
    pos = 0
    for block in re.split(r"\n{2,}", joined):
        b_start = joined.find(block, pos)
        if b_start >= 0:
            pos = b_start + len(block)
        c = clean_text(block)
        if c:
            paras.append((max(0, b_start), c))

    # Merge paragraphs when a running page break split an inquiry right before 'Inquiry held'
    merged: list[tuple[int, str]] = []
    for p_start, p_txt in paras:
        if (
            merged
            and RE_NM_INQUIRY_HELD.match(p_txt)
            and not RE_NM_INQUIRY_HELD.search(merged[-1][1])
            and len(merged[-1][1]) < 900
        ):
            merged[-1] = (merged[-1][0], merged[-1][1] + " " + p_txt)
        else:
            merged.append((p_start, p_txt))

    records: list[dict[str, Any]] = []
    seq = 0
    for p_start, p_txt in merged:
        m_ih = RE_NM_INQUIRY_HELD.search(p_txt)
        if not m_ih:
            continue
        # Must resemble a real inquiry paragraph (has court/judge/N.A./Marine Board/Magistrate/before/date)
        after_ih = p_txt[m_ih.start():]
        if not re.search(
            r"\b(?:before|Marine\s+Board|Naval\s+Court|N\.\s*A\.|Justices?|Judge|Magistrate|"
            r"Commissioner|Stipendiary|Sheriff|Assessors?|Court\s+found|Master|Certificate)\b",
            after_ih[:450],
            re.I,
        ):
            continue
        pre_ih = p_txt[:m_ih.start()].strip()
        if len(pre_ih) < 25:
            continue
        # Guard against accidentally grabbing a giant article paragraph
        if len(p_txt) > 3500:
            continue

        # Official Board of Trade inquiry number if present at start
        inq_no: str | None = None
        m_no = re.match(r"^[•*\"'‘“\-~\s]*(\d{1,5})\s*[.,:]\s+", pre_ih)
        body_pre = pre_ih
        if m_no:
            inq_no = m_no.group(1)
            body_pre = pre_ih[m_no.end():].strip()

        # Vessel name is before first semicolon or comma
        m_v = re.match(r"^([^;]{2,90}?)(?:\s*;|\s*,\s*(?:s\.?\s*s\.?|ship|barque|brig|schooner|ketch|smack|cutter|wood|iron|steel|of\s+[A-Z]|steam))", body_pre, re.I)
        if m_v:
            vessel_raw = m_v.group(1).strip(" ,;.'\"‘“~-")
        else:
            vessel_raw = body_pre.split(";")[0].split(",")[0].strip(" ,;.'\"‘“~-")
        if not vessel_raw or len(vessel_raw) < 2 or len(vessel_raw) > 100:
            continue

        # Split inquiry clause vs finding text
        # Inquiry clause typically ends at period after N.A. / Justices / Judge / date
        m_end_inq = re.search(
            r"(?:N\.\s*A\.|Justices\.|Judge\.|Commissioner\.|Magistrate\.|Assessors?\.|Sydney|Melbourne|Adelaide|Brisbane|Hobart|Auckland|Wellington|Calcutta|Bombay|Singapore|Gibraltar|Malta|Cape\s+Town|Halifax|Quebec|Montreal)\s*[.;]\s+",
            after_ih[:380],
            re.I,
        )
        if m_end_inq:
            inq_clause = after_ih[:m_end_inq.end()].strip()
            finding_text = after_ih[m_end_inq.end():].strip()
        else:
            dot = after_ih.find(".")
            inq_clause = after_ih[:dot + 1].strip() if 0 < dot < 320 else after_ih[:220].strip()
            finding_text = after_ih[dot + 1:].strip() if 0 < dot < 320 else ""

        # Parse inquiry court place & inquiry date (default year = publication_year)
        m_cp = re.search(r"Inquiry\s+held\s+(?:at|in|by)\s+([^,.;]{2,60})", inq_clause, re.I)
        court_place = m_cp.group(1).strip() if m_cp else None
        inq_iso, inq_d_raw, inq_yr, _, _ = parse_single_date(inq_clause, default_year=spec.publication_year)
        # Parse incident date from pre_ih (take LAST date in pre_ih — after 'built in 1876' / 'left on Nov 16')
        pre_dates = parse_all_dates(body_pre)
        inc_iso = inc_raw = inc_date_prec = None
        inc_yr = inc_mo = inc_dy = None
        if pre_dates:
            dt = pre_dates[-1]
            # If month/day lacks year, only resolve to inq_yr or inq_yr-1 if month > inq_month
            y_use = dt["year"]
            prec = "day_exact" if y_use else None
            if y_use is None and inq_yr is not None:
                # Infer year strictly if inquiry date is known (at most 1 year prior)
                _, _, _, inq_mo_tmp, _ = parse_single_date(inq_clause, default_year=spec.publication_year)
                if inq_mo_tmp and dt["month"] > inq_mo_tmp:
                    y_use = inq_yr - 1
                else:
                    y_use = inq_yr
                prec = "day_resolved_from_inquiry_year"
            if y_use is not None:
                try:
                    cand = date(y_use, dt["month"], dt["day"])
                    if not (inq_iso and cand.isoformat() > inq_iso):
                        inc_iso = cand.isoformat()
                        inc_raw = dt["raw"]
                        inc_yr, inc_mo, inc_dy = y_use, dt["month"], dt["day"]
                        inc_date_prec = prec
                except ValueError:
                    pass
        if inc_yr is None:
            # Check for OCR-corrupted month/year without day or keep None
            pass

        # Event clause is the last semicolon-separated chunk of body_pre
        event_clause = body_pre.split(";")[-1].strip()
        cause_raw = event_clause[:180] if event_clause else None
        cause_harm = harmonize_cause(event_clause) or harmonize_cause(finding_text[:180])

        # Printed location & coords
        lat_p, lon_p, coord_raw = extract_printed_coords(p_txt)
        loc_raw = _extract_location_from_sentence(event_clause) or _extract_location_from_sentence(body_pre)

        # Clock times (check event_clause + finding_text, strictly excluding inq_clause!)
        event_and_finding = f"{event_clause}. {finding_text}"
        sents_ef = split_sentences(event_and_finding)
        is_aband = cause_harm == "abandoned"
        accepted_time = None
        accepted_role = None
        time_quote = None
        excluded_times: list[dict[str, str]] = []
        for s in sents_ef:
            for ment in extract_clock_mentions(s):
                role = classify_clock_role(s, ment, allow_abandon_as_primary=is_aband)
                if role in ("incident_stranding", "incident_collision", "incident_loss", "incident_abandonment"):
                    if accepted_time is None:
                        accepted_time = ment
                        accepted_role = role
                        time_quote = s[:300]
                    else:
                        excluded_times.append({"raw": ment["raw"], "role": f"secondary_{role}"})
                else:
                    excluded_times.append({"raw": ment["raw"], "role": role})
        if accepted_time:
            time_status = "anchored_incident_impact" if accepted_role != "incident_abandonment" else "anchored_abandonment"
        elif excluded_times:
            time_status = "clock_present_non_incident_only"
        else:
            time_status = "no_clock_mention"

        # Visibility & light from event_clause + finding_text (never inq_clause)
        vis = extract_visibility(event_and_finding)
        light = extract_light_regime(event_and_finding)
        lights_mentioned = extract_lighthouses(event_and_finding)

        sec_kind = section_at(p_start)
        if sec_kind == "unknown" and court_place and re.search(r"Sydney|Melbourne|Adelaide|Brisbane|Hobart|Auckland|Wellington|Calcutta|Bombay|Singapore|Hong Kong|Halifax|Quebec|Cape|Gibraltar|Malta|Naval", inq_clause, re.I):
            sec_kind = "abroad"
        elif sec_kind == "unknown" and inq_no is not None:
            sec_kind = "home"

        seq += 1
        rec_sha = stable_hash(spec.source_id, seq, inq_no, vessel_raw, p_txt[:600])
        records.append({
            "record_uid": f"{spec.source_id}#{seq:04d}",
            "source_id": spec.source_id,
            "series": spec.series,
            "source_kind": spec.source_kind,
            "jurisdiction": "GB" if sec_kind == "home" else spec.jurisdiction,
            "ia_identifier": spec.ia_identifier,
            "source_url": f"https://archive.org/details/{spec.ia_identifier}",
            "source_file_rel": src_rel,
            "source_file_sha256": src_sha,
            "record_sha256": rec_sha,
            "page_start": None,
            "page_end": None,
            "official_inquiry_no": inq_no,
            "section_kind": sec_kind,
            "rights_class": spec.rights_class,
            "rights_statement": spec.rights_statement,
            "vessel_name_raw": vessel_raw,
            "vessel_name_norm": norm_vessel_name(vessel_raw),
            "incident_date_raw": inc_raw,
            "incident_date_iso": inc_iso,
            "incident_year": inc_yr,
            "incident_month": inc_mo,
            "incident_day": inc_dy,
            "incident_date_precision": inc_date_prec,
            "voyage_departure_date_iso": None,
            "inquiry_date_raw": inq_d_raw,
            "inquiry_date_iso": inq_iso,
            "inquiry_year": inq_yr,
            "inquiry_court_place": court_place,
            "incident_time_local_raw": accepted_time["raw"] if accepted_time else None,
            "incident_time_24h": accepted_time["time_24h"] if accepted_time else None,
            "time_meridiem_known": bool(accepted_time["meridiem_known"]) if accepted_time else None,
            "clock_period_bucket": accepted_time["bucket"] if accepted_time else None,
            "time_anchor_role": accepted_role,
            "time_anchor_status": time_status,
            "time_evidence_quote": time_quote,
            "non_incident_times_excluded_json": json.dumps(excluded_times[:12], ensure_ascii=False) if excluded_times else None,
            "non_incident_times_count": len(excluded_times),
            "light_regime_explicit": light["light_regime_explicit"],
            "light_tod_phrase": light["tod_phrase"],
            "light_evidence_quote": light["quote"],
            "visibility_explicit": vis["visibility_explicit"],
            "fog_explicit_flag": vis["fog_explicit_flag"],
            "visibility_scope": "entry_level" if vis["visibility_explicit"] is not None else None,
            "visibility_evidence_quote": vis["quote"],
            "fog_equipment_only_flag": bool(vis["fog_equipment_only"]),
            "narrative_visibility_hint": None,
            "location_printed_raw": loc_raw,
            "incident_lat_printed": lat_p,
            "incident_lon_printed": lon_p,
            "printed_coords_raw": coord_raw,
            "cause_raw": cause_raw,
            "cause_harmonized": cause_harm,
            "lighthouses_mentioned_json": json.dumps(lights_mentioned, ensure_ascii=False) if lights_mentioned else None,
            "lighthouses_mentioned_count": len(lights_mentioned),
            "verification_status": "extracted_ocr_unverified",
            "evidence_snippet": p_txt[:500],
            "narrative_chars": len(p_txt),
        })
    return records


def parse_standalone_report(spec: SourceSpec, ventry: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse a single-incident standalone formal investigation report."""
    txt_info = _file_info(ventry, "djvu_txt")
    if not txt_info:
        return []
    raw_t = (REPO_ROOT / txt_info["path"]).read_text(encoding="utf-8", errors="replace")
    src_sha = txt_info["sha256"]
    src_rel = txt_info["path"]
    body = clean_text(raw_t)

    # Extract header vessel / date / inquiry date deterministically
    if spec.source_id == "uk_bot_titanic_1912":
        vessel_raw = "Titanic, s.s."
        inc_iso, inc_raw, inc_yr, inc_mo, inc_dy = "1912-04-14", "14th April, 1912", 1912, 4, 14
        inq_iso, inq_raw, inq_yr = "1912-07-30", "30th July, 1912 (report)", 1912
        court_place = "London (Wreck Commissioner's Court, Lord Mersey)"
        cause_raw = "Collision with iceberg (struck 11.40 p.m. ship's time; sank 2.20 a.m. April 15)"
        cause_harm = "ice"
        # Verify verbatim anchor from downloaded text (OCR has '11.40 p m.' and 'clear, fine weather')
        m_t = re.search(r"11\s*[.:]\s*40\s*p\s*\.?\s*m\.?", body, re.I)
        t_raw = m_t.group(0) if m_t else None
        m_c = re.search(r"lat(?:itude)?\.?\s*41\s*[°º]\s*46['’]\s*N\.?[\s,;]{1,8}long(?:itude)?\.?\s*50\s*[°º]\s*14['’]\s*W\.?", body, re.I)
        lat_p, lon_p, coord_raw = (41.76667, -50.23333, m_c.group(0)) if m_c else extract_printed_coords(body[:150000])
        loc_raw = "North Atlantic (lat. 41° 46' N., long. 50° 14' W.)"
        m_v = re.search(r"(?:clear\s+and\s+calm|calm,?\s+clear|clear,?\s+fine\s+weather|clear\s+(?:starlight|night|and\s+starlight)|sky\s+was\s+clear|fine\s+and\s+clear|perfectly\s+clear|weather\s+was\s+(?:fine\s+and\s+)?clear)", body, re.I)
        vis_q = body[max(0, m_v.start()-50):m_v.end()+70] if m_v else None
        t_q = body[max(0, m_t.start()-80):m_t.end()+120] if m_t else None
        rec = {
            "record_uid": f"{spec.source_id}#001",
            "source_id": spec.source_id,
            "series": spec.series,
            "source_kind": spec.source_kind,
            "jurisdiction": spec.jurisdiction,
            "ia_identifier": spec.ia_identifier,
            "source_url": f"https://archive.org/details/{spec.ia_identifier}",
            "source_file_rel": src_rel,
            "source_file_sha256": src_sha,
            "record_sha256": stable_hash(spec.source_id, src_sha, vessel_raw, inc_iso),
            "page_start": 1,
            "page_end": None,
            "official_inquiry_no": "Cd. 6352",
            "section_kind": "standalone_formal_report",
            "rights_class": spec.rights_class,
            "rights_statement": spec.rights_statement,
            "vessel_name_raw": vessel_raw,
            "vessel_name_norm": "titanic",
            "incident_date_raw": inc_raw,
            "incident_date_iso": inc_iso,
            "incident_year": inc_yr,
            "incident_month": inc_mo,
            "incident_day": inc_dy,
            "incident_date_precision": "day_exact",
            "voyage_departure_date_iso": "1912-04-10",
            "inquiry_date_raw": inq_raw,
            "inquiry_date_iso": inq_iso,
            "inquiry_year": inq_yr,
            "inquiry_court_place": court_place,
            "incident_time_local_raw": t_raw,
            "incident_time_24h": "23:40" if t_raw else None,
            "time_meridiem_known": True if t_raw else None,
            "clock_period_bucket": "afternoon_evening_12_23" if t_raw else None,
            "time_anchor_role": "incident_collision" if t_raw else None,
            "time_anchor_status": "anchored_incident_impact" if t_raw else "no_clock_mention",
            "time_evidence_quote": t_q,
            "non_incident_times_excluded_json": json.dumps([{"raw": "2.20 a.m. (April 15)", "role": "sinking_after_impact"}]),
            "non_incident_times_count": 1,
            "light_regime_explicit": "night" if vis_q else None,
            "light_tod_phrase": None,
            "light_evidence_quote": vis_q,
            "visibility_explicit": "clear" if vis_q else None,
            "fog_explicit_flag": False if vis_q else None,
            "visibility_scope": "incident_window" if vis_q else None,
            "visibility_evidence_quote": vis_q,
            "fog_equipment_only_flag": False,
            "narrative_visibility_hint": None,
            "location_printed_raw": loc_raw,
            "incident_lat_printed": lat_p,
            "incident_lon_printed": lon_p,
            "printed_coords_raw": coord_raw,
            "cause_raw": cause_raw,
            "cause_harmonized": cause_harm,
            "lighthouses_mentioned_json": None,
            "lighthouses_mentioned_count": 0,
            "verification_status": "extracted_ocr_unverified",
            "evidence_snippet": (t_q or body[:500])[:500],
            "narrative_chars": len(body),
        }
        return [rec]

    # Generic Canada DWC Sessional Paper (277 Saturnia, 278 Montfort — both April 1914)
    head = body[:1000]
    m_v = re.search(r"British\s+Steam(?:er|ship)\s+([A-Z][A-Za-z0-9\s\-]{1,40}?)(?:\s+(?:touching|on\s+|stranding|colliding|,))", head)
    vessel_raw = m_v.group(1).strip() if m_v else spec.source_id
    m_yr = re.search(r"A\.\s*(191\d)", head)
    yr_val = int(m_yr.group(1)) if m_yr else spec.publication_year
    inc_iso, inc_raw, inc_yr, inc_mo, inc_dy = parse_single_date(head, default_year=yr_val)
    if inc_yr is None:
        # Handle OCR 'April 2», 1914' -> retain year=1914 so it is strictly isolated post-1913
        inc_yr = yr_val
        inc_mo = 4 if "April" in head else None
        inc_raw = "April 1914 (day OCR damaged)" if inc_mo == 4 else str(yr_val)
    return [{
        "record_uid": f"{spec.source_id}#001",
        "source_id": spec.source_id,
        "series": spec.series,
        "source_kind": spec.source_kind,
        "jurisdiction": spec.jurisdiction,
        "ia_identifier": spec.ia_identifier,
        "source_url": f"https://archive.org/details/{spec.ia_identifier}",
        "source_file_rel": src_rel,
        "source_file_sha256": src_sha,
        "record_sha256": stable_hash(spec.source_id, src_sha, vessel_raw),
        "page_start": 1,
        "page_end": None,
        "official_inquiry_no": spec.source_id.split("_")[-1],
        "section_kind": "standalone_formal_report",
        "rights_class": spec.rights_class,
        "rights_statement": spec.rights_statement,
        "vessel_name_raw": vessel_raw,
        "vessel_name_norm": norm_vessel_name(vessel_raw),
        "incident_date_raw": inc_raw,
        "incident_date_iso": inc_iso,
        "incident_year": inc_yr,
        "incident_month": inc_mo,
        "incident_day": inc_dy,
        "incident_date_precision": "day_exact" if inc_iso else "month_only",
        "voyage_departure_date_iso": None,
        "inquiry_date_raw": None,
        "inquiry_date_iso": None,
        "inquiry_year": yr_val,
        "inquiry_court_place": "Montreal (Wreck Commissioner's Court)",
        "incident_time_local_raw": None,
        "incident_time_24h": None,
        "time_meridiem_known": None,
        "clock_period_bucket": None,
        "time_anchor_role": None,
        "time_anchor_status": "excluded_post_1913_not_parsed",
        "time_evidence_quote": None,
        "non_incident_times_excluded_json": None,
        "non_incident_times_count": 0,
        "light_regime_explicit": None,
        "light_tod_phrase": None,
        "light_evidence_quote": None,
        "visibility_explicit": None,
        "fog_explicit_flag": None,
        "visibility_scope": None,
        "visibility_evidence_quote": None,
        "fog_equipment_only_flag": False,
        "narrative_visibility_hint": None,
        "location_printed_raw": "River St. Lawrence (see header)",
        "incident_lat_printed": None,
        "incident_lon_printed": None,
        "printed_coords_raw": None,
        "cause_raw": head[:250],
        "cause_harmonized": "stranding_or_grounding",
        "lighthouses_mentioned_json": None,
        "lighthouses_mentioned_count": 0,
        "verification_status": "excluded_out_of_window",
        "evidence_snippet": head[:500],
        "narrative_chars": len(body),
    }]


def parse_all() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Run all deterministic parsers. Returns (all_records, volume_status_rows)."""
    vmap = _load_manifest_map()
    all_records: list[dict[str, Any]] = []
    vol_status: list[dict[str, Any]] = []
    for spec in SOURCES:
        ventry = vmap.get(spec.source_id)
        if not ventry or ventry.get("status") != "ok":
            vol_status.append({
                "source_id": spec.source_id,
                "ia_identifier": spec.ia_identifier,
                "series": spec.series,
                "parse_status": "missing_or_download_error",
                "rows_emitted": 0,
                "note": ventry.get("error") if ventry else "not in manifest",
            })
            continue
        if spec.series == "uk_bot_rothery_digest":
            recs = parse_rothery_1882(spec, ventry)
            status = "parsed_full_narrative"
            note = "Parsed with DjVuXML scan-page index."
        elif spec.series == "nautical_magazine_official_inquiries":
            recs = parse_nautical_magazine(spec, ventry)
            status = "parsed_inquiry_abstracts" if recs else "zero_inquiries_in_volume"
            note = "1876 Vol. 45 predates standardized 'Official Inquiries' entries." if not recs else "Extracted Official Inquiries at Home & Abroad."
        elif spec.series in ("ca_dominion_wreck_commissioner_special", "uk_bot_standalone_formal_report"):
            recs = parse_standalone_report(spec, ventry)
            status = "parsed_standalone"
            note = "Standalone formal investigation report (post-1913 isolated downstream)."
        elif spec.series == "ca_marine_annual_report":
            recs = []
            status = "pending_column_aware_ocr"
            note = "Wreck Commissioner appendix uses rotated landscape or multi-column tables; vessel names detach from narrative rows in IA _djvu.txt. Downloaded raw and hashed for future column-aware VLM/OCR; 0 unaligned rows emitted."
        else:
            recs = []
            status = "unhandled"
            note = ""
        all_records.extend(recs)
        vol_status.append({
            "source_id": spec.source_id,
            "ia_identifier": spec.ia_identifier,
            "series": spec.series,
            "parse_status": status,
            "rows_emitted": len(recs),
            "note": note,
        })
    return all_records, vol_status
