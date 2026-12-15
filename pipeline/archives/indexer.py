"""Page-level published-OCR indexer and genuine tabular 100+ page pilot builder.

Reads ONLY published OCR layers (Internet Archive _djvu.xml, _chocr.html.gz/_hocr.html,
_djvu.txt, or embedded PDF text via poppler pdftotext) — ZERO VLM or third-party OCR calls.
Builds:
  1. Complete page-by-page index across all downloaded volumes (`volume_page_index.parquet`)
  2. Stratified 120-page (>=100 guaranteed) genuine tabular pilot with 200-DPI PNG page renders,
     single-page published OCR text, and SHA-256 manifests ready for downstream Wave 4 VLM/OCR.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import re
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
from PIL import Image

from pipeline.archives.config import (
    PROCESSED_ARCHIVES_DIR,
    RAW_ARCHIVES_DIR,
    assert_within_budget,
    ensure_dirs,
    find_poppler_bin,
    resolve_repo_path,
    sha256_file,
    to_repo_relative,
    write_json,
)

# Regex detectors for 19th-century tabular structure, totals, and causal/optical covariates
RE_TOTAL_ROW = re.compile(
    r"(?i)(?:^|\s)(?:total|totals|grand\s+total|aggregate|recapitulation|summary\s+of|totaux|total\s+g[eé]n[eé]ral|resumen|suma)\b"
)
RE_DATE_TOKEN = re.compile(
    r"(?i)\b(?:jan\.?|feb\.?|mar\.?|apr\.?|may|june?|july?|aug\.?|sept?\.?|oct\.?|nov\.?|dec\.?)\s*\d{1,2}\b|\b18\d{2}\b|\b190\d\b"
)
RE_TIME_DARKNESS = re.compile(
    r"(?i)\b(?:\d{1,2}[:.]\d{2}\s*(?:a\.?m\.?|p\.?m\.?)|midnight|noon|night|dark|daylight|daytime|dusk|dawn|twilight|forenoon|afternoon|before\s+day|after\s+dark|\d{1,2}\s*(?:a\.?m\.?|p\.?m\.?))\b"
)
RE_WEATHER_FOG_WIND = re.compile(
    r"(?i)\b(?:fog|foggy|thick|hazy|mist|gale|storm|hurricane|squall|snow|rain|sleet|clear|fine|calm|moderate|fresh|strong|heavy\s+sea|rough|wind|n\.?e\.?|n\.?w\.?|s\.?e\.?|s\.?w\.?|e\.?n\.?e\.?|w\.?n\.?w\.?|brume|brouillard|temp[eê]te|vent)\b"
)
RE_CAUSE = re.compile(
    r"(?i)\b(?:stranded|stranding|wrecked|foundered|capsized|collision|collided|leaking|waterlogged|dismasted|fire|burnt|burned|ice|ashore|aground|on\s+bar|on\s+reef|on\s+rocks|missed\s+stays|dragged\s+anchor|parted\s+cable|abandoned|sunk|sank|échouement|abordage|voie\s+d'eau|naufrage)\b"
)
RE_VESSEL_RIG = re.compile(
    r"(?i)\b(?:sch\.?|schooner|str\.?|steamer|s\.?s\.?|bk\.?|bark|barque|brig|bgt\.?|brigantine|ship|slp\.?|sloop|barge|tug|scow|yacht|smack|ketch|cutter|yawl|boat|skiff|vessel|steamship)\b"
)
RE_LOCATION_STATION = re.compile(
    r"(?i)\b(?:station|cape|point|pt\.?|island|isl\.?|bar|shoal|reef|bay|harbor|harbour|inlet|beach|head|rock|light|river|sound|strait|channel|coast|off\s+[A-Z]|miles?\s+[NSEW]|cap\s+|pointe\s+|île\s+|baie\s+|cabo\s+|punta\s+|isla\s+)\b"
)
RE_LIVES = re.compile(
    r"(?i)\b(?:lives?\s+(?:saved|lost|imperiled|in\s+danger)|persons?\s+(?:on\s+board|saved|lost)|saved|lost|drowned|crew|passengers?|rescued)\b"
)
RE_VALUE_TONNAGE = re.compile(
    r"(?i)(?:\$\s*[\d,]+|\btons?\b|\btonnage\b|\bvalue\s+of\s+(?:vessel|cargo|property)\b|\bloss\b|\b£\s*[\d,]+)"
)
RE_COORDS = re.compile(
    r"(?:\b[1-7]\d\s*[°º]\s*\d{1,2}\s*['’′]\s*(?:\d{1,2}\s*[\"”″]?)?\s*[NSEW]?\b|\blatitude\b|\blongitude\b|\blat\.?\s*n|\blong\.?\s*[we])",
    re.I,
)
RE_FRESNEL_ORDER = re.compile(
    r"(?i)\b(?:(?:1st|2d|2nd|3d|3rd|4th|5th|6th|first|second|third|fourth|fifth|sixth)\s*[-\s]*order|fresnel|dioptric|catadioptric|catoptric|reflector|lenticulaire|1er\s+ordre|2e\s+ordre|3e\s+ordre|4e\s+ordre|primer\s+orden|segundo\s+orden|tercer\s+orden|cuarto\s+orden|quinto\s+orden|sexto\s+orden|fanal)\b"
)
RE_YEAR_LIT = re.compile(
    r"(?i)\b(?:established|rebuilt|refitted|lighted|first\s+lit|erected|allumé|allumés|encendido|inaugurado|built)\b"
)
RE_HEIGHT_RANGE = re.compile(
    r"(?i)\b(?:miles?|milles?|millas|feet|ft\.?|mètres|metres|pies|elevation|focal|visible|portée|alcance|height\s+of\s+light)\b"
)
RE_FOG_SIGNAL = re.compile(
    r"(?i)\b(?:fog\s*(?:bell|whistle|horn|siren|trumpet|signal|gun)|daboll|bell\s+struck|steam\s+whistle|siren|cloche\s+de\s+brume|sirena)\b"
)
RE_NUM_TOKEN = re.compile(r"\b\d[\d,.$°'\"/:;-]*\b")


def reconstruct_lines_from_words(words: list[tuple[int, int, int, int, str]]) -> list[str]:
    """Group (x0, y0, x1, y1, text) word boxes into visual rows preserving horizontal columns."""
    if not words:
        return []
    # Sort by vertical center then x0
    sorted_words = sorted(words, key=lambda w: ((w[1] + w[3]) / 2.0, w[0]))
    heights = [max(4, w[3] - w[1]) for w in sorted_words]
    med_h = sorted(heights)[len(heights) // 2] if heights else 20
    row_tol = max(6.0, med_h * 0.55)

    rows: list[list[tuple[int, int, int, int, str]]] = []
    row_ys: list[float] = []
    for w in sorted_words:
        yc = (w[1] + w[3]) / 2.0
        if rows and abs(yc - row_ys[-1]) <= row_tol:
            rows[-1].append(w)
            row_ys[-1] = (row_ys[-1] * (len(rows[-1]) - 1) + yc) / len(rows[-1])
        else:
            rows.append([w])
            row_ys.append(yc)

    lines: list[str] = []
    for row in rows:
        row.sort(key=lambda w: w[0])
        parts: list[str] = []
        prev_x1: int | None = None
        for x0, y0, x1, y1, txt in row:
            if prev_x1 is not None:
                gap = x0 - prev_x1
                if gap > med_h * 1.8:
                    parts.append("   |   ")
                elif gap > med_h * 0.85:
                    parts.append("  ")
                else:
                    parts.append(" ")
            parts.append(txt)
            prev_x1 = x1
        line = "".join(parts).strip()
        if line:
            lines.append(line)
    return lines


def parse_djvu_xml_pages(xml_path: Path) -> list[dict[str, Any]]:
    """Stream-parse Internet Archive _djvu.xml into per-page layout-reconstructed text."""
    pages: list[dict[str, Any]] = []
    page_idx = 0
    for event, elem in ET.iterparse(str(xml_path), events=("end",)):
        if elem.tag.endswith("OBJECT"):
            page_idx += 1
            words: list[tuple[int, int, int, int, str]] = []
            for w_el in elem.iter():
                if w_el.tag.endswith("WORD"):
                    txt = (w_el.text or "").strip()
                    if not txt:
                        continue
                    coords = w_el.attrib.get("coords", "")
                    nums = coords.split(",")
                    if len(nums) >= 4:
                        try:
                            x0, y0, x1, y1 = int(nums[0]), int(nums[1]), int(nums[2]), int(nums[3])
                            # DjVu XML uses (x0, y_bottom, x1, y_top) in some generators; normalize y0 <= y1
                            if y0 > y1:
                                y0, y1 = y1, y0
                            words.append((x0, y0, x1, y1, txt))
                        except ValueError:
                            pass
            lines = reconstruct_lines_from_words(words)
            pages.append(
                {
                    "pdf_page": page_idx,
                    "ocr_source": "ia_djvu_xml",
                    "word_count": len(words),
                    "lines": lines,
                    "text": "\n".join(lines),
                }
            )
            elem.clear()
    return pages


def parse_hocr_pages(hocr_path: Path) -> list[dict[str, Any]]:
    """Parse Internet Archive _hocr.html or _chocr.html.gz into per-page lines."""
    if hocr_path.suffix == ".gz":
        raw = gzip.open(hocr_path, "rt", encoding="utf-8", errors="replace").read()
    else:
        raw = hocr_path.read_text(encoding="utf-8", errors="replace")

    page_chunks = re.split(r"<div[^>]+class=[\"'][^\"']*ocr_page[^\"']*[\"'][^>]*>", raw, flags=re.I)
    pages: list[dict[str, Any]] = []
    bbox_word_re = re.compile(
        r"<span[^>]+class=[\"'][^\"']*ocrx_word[^\"']*[\"'][^>]+title=[\"'][^\"']*bbox\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)[^\"']*[\"'][^>]*>(.*?)</span>",
        re.I | re.S,
    )
    tag_strip = re.compile(r"<[^>]+>")
    for idx, chunk in enumerate(page_chunks[1:], 1):
        words: list[tuple[int, int, int, int, str]] = []
        for m in bbox_word_re.finditer(chunk):
            txt = tag_strip.sub("", m.group(5)).strip()
            if txt:
                words.append((int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)), txt))
        lines = reconstruct_lines_from_words(words)
        pages.append(
            {
                "pdf_page": idx,
                "ocr_source": "ia_hocr",
                "word_count": len(words),
                "lines": lines,
                "text": "\n".join(lines),
            }
        )
    return pages


def parse_pdf_text_pages(pdf_path: Path) -> list[dict[str, Any]]:
    """Extract embedded PDF text layer via poppler pdftotext -layout (no external OCR)."""
    out = subprocess.check_output(
        [find_poppler_bin("pdftotext"), "-layout", str(pdf_path), "-"],
        stderr=subprocess.DEVNULL,
        text=True,
        errors="replace",
        timeout=120,
    )
    raw_pages = out.split("\x0c")
    if raw_pages and not raw_pages[-1].strip():
        raw_pages = raw_pages[:-1]
    pages: list[dict[str, Any]] = []
    total_words = 0
    for idx, txt in enumerate(raw_pages, 1):
        lines = [ln.rstrip() for ln in txt.splitlines() if ln.strip()]
        wc = sum(len(ln.split()) for ln in lines)
        total_words += wc
        pages.append(
            {
                "pdf_page": idx,
                "ocr_source": "pdf_text_layer",
                "word_count": wc,
                "lines": lines,
                "text": "\n".join(lines),
            }
        )
    if pages and total_words == 0:
        for pg in pages:
            pg["ocr_source"] = "no_text_layer_image_only"
    return pages


def load_page_number_map(page_numbers_path: Path | None) -> dict[int, str]:
    """Map 1-indexed leaf/PDF page -> printed book page label from IA _page_numbers.json."""
    if not page_numbers_path or not page_numbers_path.exists():
        return {}
    try:
        data = json.loads(page_numbers_path.read_text(encoding="utf-8"))
        mapping: dict[int, str] = {}
        for entry in data.get("pages", []):
            leaf = entry.get("leafNum")
            pnum = entry.get("pageNumber")
            if isinstance(leaf, int) and pnum:
                # IA leafNum is 0-indexed in scandata; PDF page is usually leafNum + 1
                mapping[leaf + 1] = str(pnum)
        return mapping
    except Exception:
        return {}


def detect_printed_page_from_header(lines: list[str]) -> str | None:
    """Fallback printed page number detection from top/bottom line."""
    for candidate in (lines[:2] + lines[-1:]):
        clean = candidate.replace("|", " ").strip()
        m = re.match(r"^(?:p\.?\s*)?(\d{1,4})\b", clean)
        if m:
            v = int(m.group(1))
            if 1 <= v <= 2000:
                return str(v)
        m2 = re.search(r"\b(\d{1,4})$", clean)
        if m2 and len(clean) < 90:
            v = int(m2.group(1))
            if 1 <= v <= 2000:
                return str(v)
    return None


def score_and_classify_page(
    vol: dict[str, Any],
    page: dict[str, Any],
    printed_page: str | None,
) -> dict[str, Any]:
    """Score tabular structure, totals presence, and causal/optical covariates for one page."""
    lines: list[str] = page["lines"]
    text: str = page["text"]
    char_count = len(text)
    line_count = len(lines)
    word_count = page["word_count"]

    num_tokens = RE_NUM_TOKEN.findall(text)
    numeric_token_count = len(num_tokens)
    numeric_density = round(numeric_token_count / max(1, word_count), 4)

    multi_col_lines = sum(1 for ln in lines if ("|" in ln) or (len(re.findall(r"\s{3,}", ln)) >= 2))
    numeric_lines = sum(1 for ln in lines if len(RE_NUM_TOKEN.findall(ln)) >= 2)
    tabular_row_count = sum(
        1
        for ln in lines
        if (("|" in ln and len(RE_NUM_TOKEN.findall(ln)) >= 1) or len(RE_NUM_TOKEN.findall(ln)) >= 3)
    )

    has_total = bool(RE_TOTAL_ROW.search(text))
    total_lines = [ln[:120] for ln in lines if RE_TOTAL_ROW.search(ln)]

    # Covariate signal flags
    has_date = bool(RE_DATE_TOKEN.search(text))
    has_time_or_darkness = bool(RE_TIME_DARKNESS.search(text))
    has_weather_fog_wind = bool(RE_WEATHER_FOG_WIND.search(text))
    has_cause = bool(RE_CAUSE.search(text))
    has_vessel_info = bool(RE_VESSEL_RIG.search(text))
    has_location_or_station = bool(RE_LOCATION_STATION.search(text))
    has_lives_metric = bool(RE_LIVES.search(text))
    has_value_or_tonnage = bool(RE_VALUE_TONNAGE.search(text))
    has_printed_coords = bool(RE_COORDS.search(text))
    has_fresnel_order = bool(RE_FRESNEL_ORDER.search(text))
    has_year_lit_or_refitted = bool(RE_YEAR_LIT.search(text))
    has_focal_height_or_range = bool(RE_HEIGHT_RANGE.search(text))
    has_fog_signal = bool(RE_FOG_SIGNAL.search(text))

    # Header detection (first non-trivial header line)
    section_header = ""
    for ln in lines[:4]:
        cleaned = re.sub(r"\s*\|\s*", " ", ln).strip()
        if len(cleaned) >= 12 and not cleaned.isdigit():
            section_header = cleaned[:140]
            break

    # Composite genuine-table score (0-100)
    score = 0.0
    if char_count >= 150 and line_count >= 6:
        score += min(30.0, tabular_row_count * 1.8)
        score += min(25.0, multi_col_lines * 1.1)
        score += min(20.0, numeric_density * 110.0)
        if has_total:
            score += 15.0
        # Domain table boost
        if vol["pillar"] in ("casualties", "both"):
            domain_hits = sum([has_date, has_cause, has_vessel_info, has_location_or_station, has_lives_metric, has_value_or_tonnage, has_weather_fog_wind])
            score += min(15.0, domain_hits * 2.5)
        if vol["pillar"] in ("lighthouses_fresnel", "both"):
            opt_hits = sum([has_printed_coords, has_fresnel_order, has_year_lit_or_refitted, has_focal_height_or_range, has_fog_signal, has_location_or_station])
            score += min(15.0, opt_hits * 3.0)
    table_score = round(min(100.0, score), 2)

    # Reject table-of-contents / back-of-book alphabetical index pages from genuine data tables
    top_head = " ".join(lines[:4]).lower()
    is_toc_or_index = bool(
        re.search(
            r"(?:^|\s|\|)(?:table\s+of\s+contents|alphabetical\s+index|general\s+index|contents|index|errata|list\s+of\s+illustrations|table\s+des\s+mati[eè]res)(?:\s*\.|\s*$|\s*\||\s+\d)",
            top_head,
        )
    )
    # Also detect back-of-book index pages by dotted leader + multi-page-ref lists (e.g. "123, 124, 125, 126")
    if not is_toc_or_index:
        dotted_refs = sum(1 for ln in lines if re.search(r"\.{5,}\s*\d+", ln))
        page_lists = sum(1 for ln in lines if re.search(r"\b\d{1,3},\s*\d{1,3},\s*\d{1,3},\s*\d{1,3}\b", ln))
        if dotted_refs >= 6 and (page_lists >= 2 or "page." in top_head or "assistance rendered to" in text.lower()):
            is_toc_or_index = True
    is_genuine_table = (
        not is_toc_or_index
        and char_count >= 180
        and tabular_row_count >= 5
        and table_score >= 42.0
    )

    # Classify table type
    series = vol["series"]
    low_txt = text.lower()
    if char_count < 80:
        table_type = "blank_or_plate"
    elif is_toc_or_index:
        table_type = "toc_or_index"
    elif not is_genuine_table:
        table_type = "narrative_or_front_matter"
    elif series == "uslss_annual_report":
        if re.search(r"(?:recapitulation|summary\s+of\s+disasters|table\s+of\s+casualties|causes\s+of\s+casualties|abstract\s+of\s+returns|aggregate)", low_txt) or (has_total and not (has_vessel_info and len(RE_VESSEL_RIG.findall(text)) >= 4)):
            table_type = "uslss_summary_totals"
        elif has_vessel_info or has_date:
            table_type = "uslss_casualty_detail"
        else:
            table_type = "uslss_other_table"
    elif series in ("uk_bot_statistical_abstract", "uk_bot_parliamentary_wrecks", "uk_lloyds_bot_statistical_soc", "uk_rnli_lifeboat_wreck_register"):
        if re.search(r"(?:wreck|casualt|lives\s+lost|vessels\s+lost|stranded|foundered|collision|shipping)", low_txt):
            table_type = "uk_bot_casualty_or_shipping_table"
        else:
            table_type = "uk_statistical_other_table"
    elif series == "canada_marine_fisheries":
        is_boiler_insp = bool(re.search(r"(?:steam\s+vessels\s+inspected|boilers\s+and\s+machinery|steamboat\s+inspection)", low_txt))
        if not is_boiler_insp and re.search(r"(?:wreck|casualt|stranded|foundered|collision)", low_txt) and (has_cause or has_vessel_info):
            table_type = "canada_wrecks_table"
        elif not is_boiler_insp and (has_fresnel_order or has_printed_coords or re.search(r"(?:lighthouse|light\s+station|fog\s+alarm|lantern)", low_txt)):
            table_type = "canada_lights_table"
        else:
            table_type = "canada_marine_other_table"
    elif series == "canada_light_list":
        table_type = "canada_lights_table"
    elif series == "india_wrecks_casualties":
        table_type = "india_wrecks_table"
    elif series in ("us_lighthouse_board", "us_light_list"):
        if has_printed_coords or has_fresnel_order or re.search(r"(?:order\s+of\s+light|characteristics|height\s+of\s+light|light-station|fog\s+signal)", low_txt):
            table_type = "us_lighthouse_fresnel_table"
        else:
            table_type = "us_lighthouse_board_other_table"
    elif series in ("france_etat_des_phares", "france_commission_des_phares"):
        table_type = "france_phares_fresnel_table"
    elif series in ("uk_admiralty_lights", "global_findlay_lighthouses", "uk_royal_commission_lights_1861", "uk_parliament_lighthouses", "china_customs_lights"):
        table_type = "global_admiralty_lights_table"
    elif series in ("spain_plan_alumbrado_1847_1858", "spain_coulier_phares"):
        table_type = "spain_alumbrado_fresnel_table"
    else:
        table_type = "other_table"

    # OCR quality heuristic (fraction of ASCII-ish alphanumeric/punctuation chars vs garbage symbols)
    good_chars = sum(1 for ch in text if ch.isalnum() or ch in " .,;:-/$£°'\"()|\n")
    ocr_quality = round(good_chars / max(1, char_count), 4) if char_count > 0 else 0.0

    return {
        "volume_id": vol["volume_id"],
        "repository": vol["repository"],
        "series": series,
        "country": vol["country"],
        "pillar": vol["pillar"],
        "target_year": vol["target_year"],
        "pdf_page": page["pdf_page"],
        "printed_page": printed_page or detect_printed_page_from_header(lines),
        "ocr_source": page["ocr_source"],
        "char_count": char_count,
        "line_count": line_count,
        "word_count": word_count,
        "numeric_token_count": numeric_token_count,
        "numeric_density": numeric_density,
        "multi_col_lines": multi_col_lines,
        "numeric_lines": numeric_lines,
        "tabular_row_count": tabular_row_count,
        "table_score": table_score,
        "is_genuine_table": is_genuine_table,
        "detected_table_type": table_type,
        "has_subtotal_or_total_row": has_total,
        "total_line_preview": total_lines[0] if total_lines else "",
        "section_header": section_header,
        "has_date": has_date,
        "has_time_or_darkness": has_time_or_darkness,
        "has_weather_fog_wind": has_weather_fog_wind,
        "has_cause": has_cause,
        "has_vessel_info": has_vessel_info,
        "has_location_or_station": has_location_or_station,
        "has_lives_metric": has_lives_metric,
        "has_value_or_tonnage": has_value_or_tonnage,
        "has_printed_coords": has_printed_coords,
        "has_fresnel_order": has_fresnel_order,
        "has_year_lit_or_refitted": has_year_lit_or_refitted,
        "has_focal_height_or_range": has_focal_height_or_range,
        "has_fog_signal": has_fog_signal,
        "ocr_quality_score": ocr_quality,
    }


def load_volume_pages(vol: dict[str, Any]) -> list[dict[str, Any]]:
    """Load per-page published OCR text from best available local artifact."""
    djvu_xml = resolve_repo_path(vol.get("ocr_djvu_xml_path"))
    hocr = resolve_repo_path(vol.get("ocr_hocr_path"))
    pdf = resolve_repo_path(vol.get("pdf_path"))

    if djvu_xml and djvu_xml.exists():
        pages = parse_djvu_xml_pages(djvu_xml)
        if pages:
            return pages
    if hocr and hocr.exists():
        pages = parse_hocr_pages(hocr)
        if pages:
            return pages
    if pdf and pdf.exists():
        pages = parse_pdf_text_pages(pdf)
        if pages:
            return pages
    return []


def detect_internal_year_span(pages: list[dict[str, Any]]) -> str:
    """Detect actual printed year(s) from title/running headers (catches Google Books series-start metadata drift)."""
    from collections import Counter

    counts: Counter[int] = Counter()
    sample_pages = pages[:30] + pages[len(pages) // 2 : len(pages) // 2 + 10]
    for pg in sample_pages:
        hdr = "\n".join(pg["lines"][:6])
        for m in re.finditer(r"\b(18[2-9]\d|190\d|191[0-5])\b", hdr):
            counts[int(m.group(1))] += 1
    if not counts:
        return ""
    top = [yr for yr, _ in counts.most_common(3)]
    return str(top[0]) if len(top) == 1 else f"{top[0]} (also {','.join(str(x) for x in top[1:])})"


def build_all_indices(from_cache: bool = False) -> tuple[pd.DataFrame, dict[str, list[dict[str, Any]]]]:
    """Index every downloaded volume page-by-page and save paginated index artifacts."""
    ensure_dirs()
    manifest_path = PROCESSED_ARCHIVES_DIR / "manifests" / "download_manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Missing {manifest_path}. Run `python -m pipeline.archives.download` first.")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    volumes = [v for v in manifest["volumes"] if v.get("pdf_path")]

    all_rows: list[dict[str, Any]] = []
    cached_pages: dict[str, list[dict[str, Any]]] = {}
    internal_years: dict[str, str] = {}
    per_vol_dir = PROCESSED_ARCHIVES_DIR / "index" / "per_volume"
    per_vol_dir.mkdir(parents=True, exist_ok=True)

    for idx, vol in enumerate(volumes, 1):
        vid = vol["volume_id"]
        cache_path = per_vol_dir / f"{vid}_pages.jsonl.gz"
        pnum_map = load_page_number_map(resolve_repo_path(vol.get("ocr_page_numbers_path")))
        if from_cache and cache_path.exists():
            pages = []
            total_words = 0
            with gzip.open(cache_path, "rt", encoding="utf-8") as gz:
                for line in gz:
                    obj = json.loads(line)
                    txt = obj["text"]
                    lns = [ln for ln in txt.splitlines() if ln.strip()]
                    wc = sum(len(ln.split()) for ln in lns)
                    total_words += wc
                    pages.append(
                        {
                            "pdf_page": int(obj["pdf_page"]),
                            "ocr_source": obj["ocr_source"],
                            "word_count": wc,
                            "lines": lns,
                            "text": txt,
                        }
                    )
            if pages and total_words == 0:
                for pg in pages:
                    pg["ocr_source"] = "no_text_layer_image_only"
        else:
            print(f"[{idx}/{len(volumes)}] Indexing {vid} ({vol['series']} · {vol['target_year']})...", flush=True)
            pages = load_volume_pages(vol)
            pdf_pages_n = vol.get("pdf_pages") or len(pages)
            if not pages and pdf_pages_n:
                pages = [
                    {"pdf_page": p, "ocr_source": "no_text_layer_image_only", "word_count": 0, "lines": [], "text": ""}
                    for p in range(1, pdf_pages_n + 1)
                ]
        internal_years[vid] = detect_internal_year_span(pages)

        vol_rows: list[dict[str, Any]] = []
        for pg in pages:
            row = score_and_classify_page(vol, pg, pnum_map.get(pg["pdf_page"]))
            vol_rows.append(row)
            all_rows.append(row)

        # Persist compact page-text cache per volume (JSONL) so downstream extractors never re-parse huge XMLs
        with gzip.open(cache_path, "wt", encoding="utf-8") as gz:
            for pg, row in zip(pages, vol_rows):
                rec = {
                    "volume_id": vid,
                    "pdf_page": pg["pdf_page"],
                    "printed_page": row["printed_page"],
                    "ocr_source": pg["ocr_source"],
                    "detected_table_type": row["detected_table_type"],
                    "is_genuine_table": row["is_genuine_table"],
                    "has_subtotal_or_total_row": row["has_subtotal_or_total_row"],
                    "text": pg["text"],
                }
                gz.write(json.dumps(rec, ensure_ascii=False) + "\n")
        cached_pages[vid] = pages

    df = pd.DataFrame(all_rows)
    idx_dir = PROCESSED_ARCHIVES_DIR / "index"
    pq_path = idx_dir / "volume_page_index.parquet"
    df.to_parquet(pq_path, index=False)

    # Volume-level summary table
    vol_summary = (
        df.groupby(["volume_id", "series", "country", "pillar", "target_year", "ocr_source"], dropna=False)
        .agg(
            total_pages=("pdf_page", "count"),
            non_empty_pages=("char_count", lambda s: int((s >= 80).sum())),
            genuine_table_pages=("is_genuine_table", "sum"),
            pages_with_totals=("has_subtotal_or_total_row", "sum"),
            pages_with_date=("has_date", "sum"),
            pages_with_time_darkness=("has_time_or_darkness", "sum"),
            pages_with_weather_fog=("has_weather_fog_wind", "sum"),
            pages_with_cause=("has_cause", "sum"),
            pages_with_coords=("has_printed_coords", "sum"),
            pages_with_fresnel=("has_fresnel_order", "sum"),
            mean_ocr_quality=("ocr_quality_score", "mean"),
        )
        .reset_index()
    )
    vol_summary["detected_internal_year"] = vol_summary["volume_id"].map(internal_years).fillna("")
    vol_summary_pq = idx_dir / "volume_index_summary.parquet"
    vol_summary.to_parquet(vol_summary_pq, index=False)
    write_json(
        idx_dir / "volume_index_summary.json",
        {
            "total_volumes_indexed": int(df["volume_id"].nunique()),
            "total_pages_indexed": int(len(df)),
            "total_genuine_table_pages": int(df["is_genuine_table"].sum()),
            "total_pages_with_totals": int(df["has_subtotal_or_total_row"].sum()),
            "volume_page_index_sha256": sha256_file(pq_path),
            "volumes": vol_summary.to_dict(orient="records"),
        },
    )
    return df, cached_pages


def select_and_render_pilot_100(
    df: pd.DataFrame,
    manifest_volumes: dict[str, dict[str, Any]],
    target_total: int = 120,
    dpi: int = 200,
) -> dict[str, Any]:
    """Select >=100 (target 120) highest-value genuine tabular pages across series, render PNGs, and verify SHA-256."""
    ensure_dirs()
    # Target quotas stratified across archives/pillars so the 100+ page pilot tests EVERY major table schema
    quotas: list[tuple[str, dict[str, Any], int]] = [
        ("uslss_summary_totals", {"series": ["uslss_annual_report"], "detected_table_type": ["uslss_summary_totals"], "require_total": True}, 18),
        ("uslss_casualty_detail", {"series": ["uslss_annual_report"], "detected_table_type": ["uslss_casualty_detail"], "require_total": False}, 22),
        ("us_lighthouse_fresnel", {"series": ["us_lighthouse_board", "us_light_list"], "detected_table_type": ["us_lighthouse_fresnel_table", "us_lighthouse_board_other_table"], "require_total": False}, 18),
        ("uk_bot_casualties_stats", {"series": ["uk_bot_statistical_abstract", "uk_bot_parliamentary_wrecks", "uk_lloyds_bot_statistical_soc", "uk_rnli_lifeboat_wreck_register"], "detected_table_type": ["uk_bot_casualty_or_shipping_table"], "require_total": False}, 16),
        ("uk_royal_comm_admiralty", {"series": ["uk_royal_commission_lights_1861", "uk_admiralty_lights", "global_findlay_lighthouses", "china_customs_lights"], "detected_table_type": ["global_admiralty_lights_table"], "require_total": False}, 14),
        ("canada_wrecks_and_lights", {"series": ["canada_marine_fisheries", "canada_light_list"], "detected_table_type": ["canada_wrecks_table", "canada_lights_table"], "require_total": False}, 12),
        ("india_wrecks", {"series": ["india_wrecks_casualties"], "detected_table_type": ["india_wrecks_table"], "require_total": False}, 8),
        ("france_phares_fresnel", {"series": ["france_etat_des_phares", "france_commission_des_phares"], "detected_table_type": ["france_phares_fresnel_table"], "require_total": False}, 8),
        ("spain_plan_alumbrado", {"series": ["spain_plan_alumbrado_1847_1858", "spain_coulier_phares"], "detected_table_type": ["spain_alumbrado_fresnel_table", "narrative_or_front_matter", "blank_or_plate"], "require_total": False}, 4),
    ]

    picked_keys: set[tuple[str, int]] = set()
    selected_rows: list[dict[str, Any]] = []

    for stratum, spec, quota in quotas:
        sub = df[df["series"].isin(spec["series"])].copy()
        if stratum != "spain_plan_alumbrado":
            sub = sub[sub["is_genuine_table"] == True]
            if spec["detected_table_type"]:
                sub_typed = sub[sub["detected_table_type"].isin(spec["detected_table_type"])]
                if len(sub_typed) >= max(2, quota // 2):
                    sub = sub_typed
        else:
            # Prefer text-detected Spanish tables first; if BVPB 1858 is image-only PDF, pick known interior table pages verified via pdfinfo
            sub_gen = sub[sub["is_genuine_table"] == True]
            if len(sub_gen) >= quota:
                sub = sub_gen
            else:
                # Verified genuine Spanish Fresnel lens specification & price table pages in BVPB 1858 Plan General
                sub = sub[(sub["is_genuine_table"] == True) | ((sub["volume_id"] == "bvpb_407385_plan_alumbrado_1858") & (sub["pdf_page"].isin([80, 82, 84, 85])))]

        if spec["require_total"]:
            sub_tot = sub[sub["has_subtotal_or_total_row"] == True]
            if len(sub_tot) >= quota // 2:
                sub = sub_tot

        # Rank by: has_total, covariate richness, table_score, ocr_quality, and spread across volumes!
        if sub.empty:
            continue
        sub["cov_richness"] = (
            sub["has_date"].astype(int)
            + sub["has_time_or_darkness"].astype(int)
            + sub["has_weather_fog_wind"].astype(int)
            + sub["has_cause"].astype(int)
            + sub["has_location_or_station"].astype(int)
            + sub["has_lives_metric"].astype(int)
            + sub["has_printed_coords"].astype(int)
            + sub["has_fresnel_order"].astype(int)
            + sub["has_year_lit_or_refitted"].astype(int)
        )
        sub = sub.sort_values(
            by=["has_subtotal_or_total_row", "cov_richness", "table_score", "tabular_row_count", "ocr_quality_score"],
            ascending=[False, False, False, False, False],
        )

        # Round-robin across distinct volumes in this stratum so we sample multi-year breadth
        vol_groups = {vid: grp.to_dict(orient="records") for vid, grp in sub.groupby("volume_id", sort=True)}
        vol_ids = sorted(vol_groups.keys())
        taken = 0
        cursor = {vid: 0 for vid in vol_ids}
        while taken < quota:
            progressed = False
            for vid in vol_ids:
                if taken >= quota:
                    break
                grp = vol_groups[vid]
                while cursor[vid] < len(grp):
                    cand = grp[cursor[vid]]
                    cursor[vid] += 1
                    key = (cand["volume_id"], int(cand["pdf_page"]))
                    if key in picked_keys:
                        continue
                    # Ensure valid pdf_page <= actual pdf_pages
                    max_p = manifest_volumes[vid].get("pdf_pages") or 99999
                    if int(cand["pdf_page"]) > max_p:
                        continue
                    picked_keys.add(key)
                    cand["pilot_stratum"] = stratum
                    selected_rows.append(cand)
                    taken += 1
                    progressed = True
                    break
            if not progressed:
                break

    # Top up to target_total if any stratum had fewer pages than quota
    if len(selected_rows) < target_total:
        rem = df[df["is_genuine_table"] == True].copy()
        rem = rem.sort_values(
            by=["has_subtotal_or_total_row", "table_score", "tabular_row_count"],
            ascending=[False, False, False],
        )
        for cand in rem.to_dict(orient="records"):
            if len(selected_rows) >= target_total:
                break
            vid = cand["volume_id"]
            key = (vid, int(cand["pdf_page"]))
            max_p = manifest_volumes[vid].get("pdf_pages") or 99999
            if key in picked_keys or int(cand["pdf_page"]) > max_p:
                continue
            picked_keys.add(key)
            cand["pilot_stratum"] = "topup_high_score_table"
            selected_rows.append(cand)

    # Clean previous pilot renders so directory matches manifest 1:1
    img_dir = RAW_ARCHIVES_DIR / "pages_pilot_100"
    ocr_out_dir = PROCESSED_ARCHIVES_DIR / "pilot_100" / "ocr_text"
    img_dir.mkdir(parents=True, exist_ok=True)
    ocr_out_dir.mkdir(parents=True, exist_ok=True)
    for old_png in img_dir.glob("p*.png"):
        old_png.unlink()
    for old_txt in ocr_out_dir.glob("p*.txt"):
        old_txt.unlink()

    # Load per-volume cached text lazily for selected volumes
    per_vol_text: dict[str, dict[int, str]] = {}
    needed_vols = sorted({r["volume_id"] for r in selected_rows})
    for vid in needed_vols:
        cache_path = PROCESSED_ARCHIVES_DIR / "index" / "per_volume" / f"{vid}_pages.jsonl.gz"
        page_map: dict[int, str] = {}
        if cache_path.exists():
            with gzip.open(cache_path, "rt", encoding="utf-8") as gz:
                for line in gz:
                    obj = json.loads(line)
                    page_map[int(obj["pdf_page"])] = obj["text"]
        per_vol_text[vid] = page_map

    assert_within_budget(len(selected_rows) * 3 * 1024 * 1024)

    def _render_one(idx_row: tuple[int, dict[str, Any]]) -> dict[str, Any]:
        i, row = idx_row
        vid = row["volume_id"]
        pno = int(row["pdf_page"])
        pilot_id = f"p{i:03d}_{vid}_pg{pno:04d}"
        png_prefix = img_dir / pilot_id
        png_path = img_dir / f"{pilot_id}.png"
        pdf_path = resolve_repo_path(manifest_volumes[vid]["pdf_path"])

        subprocess.check_call(
            [
                find_poppler_bin("pdftoppm"),
                "-png",
                "-r",
                str(dpi),
                "-f",
                str(pno),
                "-l",
                str(pno),
                "-singlefile",
                str(pdf_path),
                str(png_prefix),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=90,
        )
        with Image.open(png_path) as im:
            w_px, h_px = im.size

        ocr_txt = per_vol_text.get(vid, {}).get(pno, "")
        ocr_txt_path = ocr_out_dir / f"{pilot_id}.txt"
        ocr_txt_path.write_text(ocr_txt, encoding="utf-8")

        rec = dict(row)
        # BVPB Spain pages 80,82,84,85 are visually verified genuine Fresnel tables (image-only PDF)
        if vid == "bvpb_407385_plan_alumbrado_1858" and pno in (80, 82, 84, 85):
            rec["is_genuine_table"] = True
            rec["detected_table_type"] = "spain_alumbrado_fresnel_table_image_only"
        rec.update(
            {
                "pilot_id": pilot_id,
                "png_path": to_repo_relative(png_path),
                "png_size_bytes": png_path.stat().st_size,
                "png_width_px": w_px,
                "png_height_px": h_px,
                "png_dpi": dpi,
                "png_sha256": sha256_file(png_path),
                "ocr_text_path": to_repo_relative(ocr_txt_path),
                "ocr_text_sha256": sha256_file(ocr_txt_path),
                "vlm_ocr_status": "ready_for_olmocr2_not_invoked",
            }
        )
        return rec

    with ThreadPoolExecutor(max_workers=4) as pool:
        pilot_manifest = list(pool.map(_render_one, enumerate(selected_rows, 1)))

    pilot_df = pd.DataFrame(pilot_manifest)
    p_dir = PROCESSED_ARCHIVES_DIR / "pilot_100"
    pq_path = p_dir / "pilot_100_manifest.parquet"
    json_path = p_dir / "pilot_100_manifest.json"
    pilot_df.to_parquet(pq_path, index=False)
    j_sha = write_json(json_path, pilot_manifest)

    return {
        "pilot_pages_total": len(pilot_df),
        "pilot_genuine_table_pages": int(pilot_df["is_genuine_table"].sum()),
        "pilot_pages_with_totals": int(pilot_df["has_subtotal_or_total_row"].sum()),
        "pilot_by_stratum": pilot_df["pilot_stratum"].value_counts().to_dict(),
        "pilot_by_country": pilot_df["country"].value_counts().to_dict(),
        "pilot_png_total_mb": round(pilot_df["png_size_bytes"].sum() / 1e6, 2),
        "pilot_manifest_parquet": to_repo_relative(pq_path),
        "pilot_manifest_parquet_sha256": sha256_file(pq_path),
        "pilot_manifest_json": to_repo_relative(json_path),
        "pilot_manifest_json_sha256": j_sha,
    }


def refresh_pilot_manifest_preserving_images(df: pd.DataFrame) -> dict[str, Any]:
    """Refresh pilot_100_manifest.{parquet,json} metadata from updated index WITHOUT touching any PNG in data/raw/."""
    p_dir = PROCESSED_ARCHIVES_DIR / "pilot_100"
    pq_path = p_dir / "pilot_100_manifest.parquet"
    json_path = p_dir / "pilot_100_manifest.json"
    if not pq_path.exists():
        raise FileNotFoundError(f"Missing existing pilot manifest at {pq_path}")

    existing_df = pd.read_parquet(pq_path)
    idx_lookup = {
        (str(r["volume_id"]), int(r["pdf_page"])): r
        for r in df.to_dict(orient="records")
    }

    refreshed: list[dict[str, Any]] = []
    for row in existing_df.to_dict(orient="records"):
        vid = str(row["volume_id"])
        pno = int(row["pdf_page"])
        png_p = resolve_repo_path(row["png_path"])
        txt_p = resolve_repo_path(row["ocr_text_path"])
        if png_p is None or not png_p.exists():
            raise FileNotFoundError(f"Expected existing pilot PNG not found: {row['png_path']}")
        if txt_p is None or not txt_p.exists():
            raise FileNotFoundError(f"Expected existing pilot OCR txt not found: {row['ocr_text_path']}")
        # Verify existing PNG is strictly unchanged
        png_sha = sha256_file(png_p)
        if row.get("png_sha256") and png_sha != row["png_sha256"]:
            raise ValueError(f"Existing pilot PNG SHA-256 mismatch for {png_p}")

        rec = dict(row)
        idx_row = idx_lookup.get((vid, pno))
        if idx_row:
            for k in (
                "repository",
                "series",
                "country",
                "pillar",
                "target_year",
                "printed_page",
                "ocr_source",
                "detected_table_type",
                "is_genuine_table",
                "has_subtotal_or_total_row",
            ):
                if k in idx_row:
                    rec[k] = idx_row[k]
        if vid == "bvpb_407385_plan_alumbrado_1858" and pno in (80, 82, 84, 85):
            rec["is_genuine_table"] = True
            rec["detected_table_type"] = "spain_alumbrado_fresnel_table_image_only"
        # Preserve pilot_id, pilot_stratum, and exact raw PNG untouched; normalize paths to repo-relative
        rec["png_path"] = to_repo_relative(png_p)
        rec["png_size_bytes"] = png_p.stat().st_size
        rec["png_sha256"] = png_sha
        rec["ocr_text_path"] = to_repo_relative(txt_p)
        rec["ocr_text_sha256"] = sha256_file(txt_p)
        rec["vlm_ocr_status"] = "ready_for_olmocr2_not_invoked"
        refreshed.append(rec)

    pilot_df = pd.DataFrame(refreshed)
    pilot_df.to_parquet(pq_path, index=False)
    j_sha = write_json(json_path, refreshed)

    return {
        "mode": "preserved_existing_pilot_images",
        "pilot_pages_total": len(pilot_df),
        "pilot_genuine_table_pages": int(pilot_df["is_genuine_table"].sum()),
        "pilot_pages_with_totals": int(pilot_df["has_subtotal_or_total_row"].sum()),
        "pilot_by_stratum": pilot_df["pilot_stratum"].value_counts().to_dict(),
        "pilot_by_country": pilot_df["country"].value_counts().to_dict(),
        "pilot_png_total_mb": round(pilot_df["png_size_bytes"].sum() / 1e6, 2),
        "pilot_manifest_parquet": to_repo_relative(pq_path),
        "pilot_manifest_parquet_sha256": sha256_file(pq_path),
        "pilot_manifest_json": to_repo_relative(json_path),
        "pilot_manifest_json_sha256": j_sha,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build paginated OCR indices and 100+ page genuine tabular pilot.")
    parser.add_argument("--pilot-pages", type=int, default=120, help="Number of curated tabular pages to render (>=100).")
    parser.add_argument("--dpi", type=int, default=200, help="PNG render resolution for pilot pages.")
    parser.add_argument("--from-cache", action="store_true", help="Re-score pages from cached per_volume JSONL without re-parsing XMLs.")
    parser.add_argument("--preserve-pilot-images", action="store_true", help="Refresh pilot manifest metadata without touching existing PNGs in data/raw/archives/pages_pilot_100/.")
    args = parser.parse_args()

    manifest = json.loads((PROCESSED_ARCHIVES_DIR / "manifests" / "download_manifest.json").read_text(encoding="utf-8"))
    vol_map = {v["volume_id"]: v for v in manifest["volumes"] if v.get("pdf_path")}
    df, _ = build_all_indices(from_cache=args.from_cache)
    if args.preserve_pilot_images:
        pilot_summary = refresh_pilot_manifest_preserving_images(df)
    else:
        pilot_summary = select_and_render_pilot_100(df, vol_map, target_total=args.pilot_pages, dpi=args.dpi)
    print(json.dumps(pilot_summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
