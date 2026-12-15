"""Parse raw Australian permissive sources into indexed text documents and candidate passages.

This stage is strictly high-recall candidate generation + per-document license/coordinate extraction.
NO date is accepted without explicit row-by-row verification in audit_data.py.
"""

from __future__ import annotations

import html as _html
import json
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from typing import Any

from .common import (
    PROC_DIR,
    RAW_DIR,
    ROOT,
    normalize_whitespace,
    sha256_file,
    strip_html,
    write_json_atomic,
)

QHR_NS = "{https://data.qld.gov.au/dataset/the-queensland-heritage-register}"

# High-recall pattern for lighting, optics, Fresnel, lenses, and earlier/temporary lights.
CANDIDATE_RE = re.compile(
    r"\b("
    r"first\s+(?:lit|lighted|illuminated|exhibited|shown|kindled|operated|shone|switched)"
    r"|lit\s+(?:for\s+the\s+first\s+time|on\b|in\b|at\b|from\b)"
    r"|exhibited\s+(?:for\s+the\s+first\s+time|from\b|on\b|in\b)"
    r"|illuminated\s+(?:for\s+the\s+first\s+time|on\b|in\b)"
    r"|lighted\s+(?:for\s+the\s+first\s+time|on\b|in\b)"
    r"|fresnel|dioptric|catadioptric|catoptric|parabolic\s+reflector|reflectors?|hyper[- ]?radial"
    r"|first[- ]?order|second[- ]?order|third[- ]?order|fourth[- ]?order|fifth[- ]?order|sixth[- ]?order"
    r"|1st[- ]?order|2nd[- ]?order|3rd[- ]?order|4th[- ]?order|5th[- ]?order|6th[- ]?order"
    r"|chance\s+bros?|chance\s+brothers|barbier|sautter|lepaute|wilkins|holophotal"
    r"|optic(?:al|s)?|lens(?:es)?|apparatus|revolving\s+light|fixed\s+light"
    r"|temporary\s+light|replaced\s+(?:the\s+|by\s+a\s+)?(?:original\s+|catoptric\s+|dioptric\s+|fresnel\s+|lens|optic|reflector|apparatus)"
    r"|converted\s+(?:to|from)|upgraded\s+(?:to|in)|installed\s+(?:a|an|in|on)"
    r"|commenced\s+(?:operating|operation|showing|exhibiting|in\b|on\b)|commissioned"
    r"|extinguished|re[- ]?lit|discontinued|automated|decommissioned"
    r"|bonfire|lantern\s+room|kerosene|colza|whale\s+oil|sperm\s+oil|electric|acetylene|d?alen"
    r")\b",
    re.I,
)

YEAR_RE = re.compile(r"\b(1[789]\d{2}|20[0-2]\d)\b")
DMS_LAT_RE = re.compile(r"(\d{1,2})\s*[°º˚\uf0b0]\s*(\d{1,2}(?:\.\d+)?)\s*[′'’]\s*(?:(\d{1,2}(?:\.\d+)?)\s*[″\"”])?\s*S\b")
DMS_LON_RE = re.compile(r"(\d{2,3})\s*[°º˚\uf0b0]\s*(\d{1,2}(?:\.\d+)?)\s*[′'’]\s*(?:(\d{1,2}(?:\.\d+)?)\s*[″\"”])?\s*E\b")
DEC_COORD_RE = re.compile(r"(-\d{1,2}\.\d{3,})\s*[,/;\s]+\s*(1\d{2}\.\d{3,})")


def _dms_to_deg(d: str, m: str, s: str | None, neg: bool) -> float:
    val = float(d) + float(m) / 60.0 + (float(s) / 3600.0 if s else 0.0)
    return -val if neg else val


def extract_coords_from_text(text: str) -> tuple[float | None, float | None]:
    # Prefer labeled Latitude / Longitude lines (e.g., AMSA HMP Appendix summary table).
    m_lat = re.search(
        r"Latitude\s*[:\-]?\s*(\d{1,2})\s*(?:[°º˚\uf0b0]|deg)\s*(\d{1,2}(?:\.\d+)?)\s*(?:[′'’]|min)\s*(?:(\d{1,2}(?:\.\d+)?)\s*(?:[″\"”]|sec))?\s*(?:S|south)",
        text,
        re.I,
    )
    m_lon = re.search(
        r"Longitude\s*[:\-]?\s*(\d{2,3})\s*(?:[°º˚\uf0b0]|deg)\s*(\d{1,2}(?:\.\d+)?)\s*(?:[′'’]|min)\s*(?:(\d{1,2}(?:\.\d+)?)\s*(?:[″\"”]|sec))?\s*(?:E|east)",
        text,
        re.I,
    )
    if m_lat and m_lon:
        return (
            round(_dms_to_deg(m_lat.group(1), m_lat.group(2), m_lat.group(3), True), 6),
            round(_dms_to_deg(m_lon.group(1), m_lon.group(2), m_lon.group(3), False), 6),
        )
    # Decimal latitude/longitude
    md = DEC_COORD_RE.search(text)
    if md:
        lat, lon = float(md.group(1)), float(md.group(2))
        if -55 <= lat <= -8 and 96 <= lon <= 170:
            return round(lat, 6), round(lon, 6)
    # Generic DMS anywhere
    ml1 = DMS_LAT_RE.search(text)
    ml2 = DMS_LON_RE.search(text)
    if ml1 and ml2:
        lat = _dms_to_deg(ml1.group(1), ml1.group(2), ml1.group(3), True)
        lon = _dms_to_deg(ml2.group(1), ml2.group(2), ml2.group(3), False)
        if -55 <= lat <= -8 and 96 <= lon <= 170:
            return round(lat, 6), round(lon, 6)
    return None, None


def detect_pdf_license(first_pages: list[str]) -> tuple[str, bool, str]:
    """Inspect opening pages of an AMSA HMP PDF to verify its exact embedded copyright/license."""
    blob = "\n".join(first_pages[:10])
    flat = normalize_whitespace(blob)
    if re.search(r"Creative Commons Attribution 4\.0", flat, re.I):
        m = re.search(r".{0,80}Creative Commons Attribution 4\.0.{0,120}", flat, re.I)
        return (
            "CC-BY-4.0 (AMSA HMP embedded notice; via Federal Register of Legislation)",
            True,
            m.group(0).strip() if m else "",
        )
    if re.search(r"Creative Commons Attribution 3\.0", flat, re.I):
        m = re.search(r".{0,80}Creative Commons Attribution 3\.0.{0,120}", flat, re.I)
        return (
            "CC-BY-3.0-AU (AMSA HMP embedded notice; via Federal Register of Legislation)",
            True,
            m.group(0).strip() if m else "",
        )
    if re.search(r"Creative Commons", flat, re.I):
        m = re.search(r".{0,80}Creative Commons.{0,150}", flat, re.I)
        return (
            "CC-OTHER-VERIFY (AMSA HMP)",
            False,
            m.group(0).strip() if m else "",
        )
    if re.search(r"Sydney Harbour Federation Trust", flat, re.I) and re.search(
        r"no part may be reproduced|without written permission", flat, re.I
    ):
        m = re.search(r"Copyright\s*©?\s*Sydney Harbour Federation Trust.{0,200}", flat, re.I)
        return (
            "© Sydney Harbour Federation Trust 2020 (all rights reserved; non-permissive)",
            False,
            m.group(0).strip() if m else "",
        )
    if re.search(r"Great Barrier Reef Marine Park Authority", flat, re.I) and re.search(
        r"no part may be reproduced|prior written permission", flat, re.I
    ):
        m = re.search(r"©\s*Commonwealth of Australia.{0,220}", flat, re.I)
        return (
            "© Commonwealth of Australia / GBRMPA (all rights reserved; non-permissive)",
            False,
            m.group(0).strip() if m else "",
        )
    m = re.search(r"(?:Copyright|©).{0,220}", flat, re.I)
    return (
        "Commonwealth copyright (non-permissive embedded notice)",
        False,
        m.group(0).strip() if m else "no copyright clause found in first 10 pages",
    )


def split_sentences(text: str) -> list[str]:
    flat = re.sub(r"\s+", " ", text).strip()
    if not flat:
        return []
    # Keep simple, robust sentence splitting avoiding splitting on 'c.', 'St.', 'No.', 'Dr.', 'Mr.', 'p.'
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9‘“\"(\[])", flat)
    out = []
    for p in parts:
        p = p.strip()
        if p:
            out.append(p)
    return out


def extract_amsa_hmps() -> list[dict[str, Any]]:
    manifest = json.loads((RAW_DIR / "amsa_hmp_frl" / "manifest.json").read_text(encoding="utf-8"))
    txt_dir = PROC_DIR / "extracted" / "amsa_hmp_frl"
    txt_dir.mkdir(parents=True, exist_ok=True)
    docs = []
    for item in manifest["items"]:
        if not item.get("path"):
            continue
        rid = item["id"]
        pdf_path = ROOT / item["path"]
        raw_sha = sha256_file(pdf_path)
        cache_txt = txt_dir / f"{rid}.txt"
        cache_meta = txt_dir / f"{rid}.meta.json"
        if cache_txt.exists() and cache_meta.exists():
            cm = json.loads(cache_meta.read_text(encoding="utf-8"))
            if cm.get("raw_sha256") == raw_sha:
                full_text = cache_txt.read_text(encoding="utf-8")
            else:
                full_text = ""
        else:
            full_text = ""
        if not full_text:
            full_text = subprocess.check_output(["pdftotext", str(pdf_path), "-"]).decode("utf-8", "replace")
            cache_txt.write_text(full_text, encoding="utf-8")
            write_json_atomic(cache_meta, {"id": rid, "raw_sha256": raw_sha, "chars": len(full_text)})

        pages = full_text.split("\x0c")
        lic_str, lic_ok, lic_excerpt = detect_pdf_license(pages)
        # Prefer coordinates from last 20 pages (AMSA summary/technical appendix) then full doc.
        tail = "\n".join(pages[-25:])
        lat, lon = extract_coords_from_text(tail)
        if lat is None:
            lat, lon = extract_coords_from_text(full_text)

        # Clean subject name from instrument title.
        title = item["name"]
        subj = re.sub(r"\s+Heritage Management Plan(?:\s+\d{4})?$", "", title, flags=re.I).strip()

        # Find CHL place ID if mentioned.
        chl_m = re.search(r"CHL(?:\s+Place)?\s*(?:ID|No\.?)?\s*[:#]?\s*(\d{5,6})", full_text, re.I)
        if not chl_m:
            chl_m = re.search(r"Place\s+ID\s*[:#]?\s*(10\d{4})", full_text, re.I)
        chl_id = chl_m.group(1) if chl_m else None

        src_name = "amsa_hmp_frl"
        if "Sydney Harbour Federation Trust" in lic_str:
            src_name = "shft_hmp_frl"
        elif "GBRMPA" in lic_str:
            src_name = "gbrmpa_hmp_frl"

        docs.append(
            {
                "doc_id": f"{src_name}:{rid}",
                "source": src_name,
                "source_id": rid,
                "source_url": item["pdf_url"],
                "page_url": item["page_url"],
                "title": title,
                "subject_name": subj,
                "state": None,
                "raw_path": item["path"],
                "raw_sha256": raw_sha,
                "license": lic_str,
                "license_embedded_ok": lic_ok,
                "license_excerpt": lic_excerpt,
                "open_redistribution_ok": lic_ok,
                "lat": lat,
                "lon": lon,
                "chl_id": chl_id,
                "page_count": len(pages),
                "pages": pages,
            }
        )
    return docs


def extract_qld_qhr() -> list[dict[str, Any]]:
    manifest = json.loads((RAW_DIR / "qld_qhr" / "manifest.json").read_text(encoding="utf-8"))
    xml_path = ROOT / manifest["path"]
    raw_sha = sha256_file(xml_path)
    root = ET.parse(xml_path).getroot()
    docs = []
    for el in root:
        ref = (el.findtext(QHR_NS + "place_ref") or "").strip()
        nm = (el.findtext(QHR_NS + "name") or "").strip()
        desc = strip_html(el.findtext(QHR_NS + "description") or "")
        hist = strip_html(el.findtext(QHR_NS + "history") or "")
        addr = (el.findtext(QHR_NS + "street_address") or "").strip()
        suburb = (el.findtext(QHR_NS + "suburb") or "").strip()
        lga = (el.findtext(QHR_NS + "lga") or "").strip()
        criteria = [strip_html(c.text or "") for c in el.findall(QHR_NS + "criterion") if c.text]
        low = nm.lower()
        if not any(k in low for k in ("lighthouse", "lightstation", "light station", "lightkeeper", "light house", "signal station")):
            continue
        if "sheep wash" in low:
            continue
        full = "\n\n".join(p for p in [f"NAME: {nm}", f"LOCATION: {addr}, {suburb}, {lga}", "HISTORY:\n" + hist, "DESCRIPTION:\n" + desc] + criteria if p)
        docs.append(
            {
                "doc_id": f"qld_qhr:{ref}",
                "source": "qld_qhr",
                "source_id": ref,
                "source_url": f"https://apps.des.qld.gov.au/heritage-register/detail/?id={ref}",
                "page_url": "https://www.data.qld.gov.au/dataset/the-queensland-heritage-register",
                "title": nm,
                "subject_name": nm,
                "state": "QLD",
                "location_text": ", ".join(x for x in (addr, suburb, lga) if x),
                "raw_path": manifest["path"],
                "raw_sha256": raw_sha,
                "license": "CC-BY-4.0 (Queensland Heritage Register / data.qld.gov.au)",
                "license_embedded_ok": True,
                "open_redistribution_ok": True,
                "lat": None,
                "lon": None,
                "pages": [full],
            }
        )
    return docs


def extract_vic_vhd() -> list[dict[str, Any]]:
    manifest = json.loads((RAW_DIR / "vic_vhd" / "manifest.json").read_text(encoding="utf-8"))
    docs = []
    for item in manifest["items"]:
        if not item.get("path"):
            continue
        p = ROOT / item["path"]
        raw_sha = sha256_file(p)
        d = json.loads(p.read_text(encoding="utf-8"))
        auth = d.get("heritage_authority_brief") or ""
        if auth not in ("VHR", "HI"):
            continue
        nm = (d.get("name") or "").strip()
        if "quarry" in nm.lower() or "artefact scatter" in nm.lower() or "keepers cottage" in nm.lower() or "keeper's cottage" in nm.lower():
            continue
        parts = [f"NAME: {nm}", f"VHR: {d.get('vhr_number') or ''} ({auth})", f"LOCATION: {d.get('location') or ''}"]
        for field in ("historical_notes", "significance", "citation", "heritage_inventory_description", "extent_of_registration"):
            val = d.get(field)
            if isinstance(val, str) and val.strip():
                parts.append(f"{field.upper()}:\n{strip_html(val)}")
        descs = d.get("descriptions")
        if isinstance(descs, dict):
            for v in descs.values():
                if isinstance(v, str) and v.strip():
                    parts.append("DESCRIPTION:\n" + strip_html(v))
        elif isinstance(descs, list):
            for v in descs:
                if isinstance(v, str) and v.strip():
                    parts.append("DESCRIPTION:\n" + strip_html(v))
        hist_field = d.get("history")
        if isinstance(hist_field, str) and hist_field.strip():
            parts.append("HISTORY:\n" + strip_html(hist_field))
        full = "\n\n".join(parts)
        lat = float(d["latitude"]) if d.get("latitude") not in (None, "") else None
        lon = float(d["longitude"]) if d.get("longitude") not in (None, "") else None
        docs.append(
            {
                "doc_id": f"vic_vhd:{item['id']}",
                "source": "vic_vhd",
                "source_id": str(item["id"]),
                "vhr_number": d.get("vhr_number") or "",
                "authority": auth,
                "source_url": item["url"],
                "page_url": item["web_url"],
                "title": nm,
                "subject_name": nm,
                "state": "VIC",
                "raw_path": item["path"],
                "raw_sha256": raw_sha,
                "license": "CC-BY-4.0 (Victorian Heritage Database API / Heritage Council of Victoria)",
                "license_embedded_ok": True,
                "open_redistribution_ok": True,
                "lat": lat,
                "lon": lon,
                "reused_cache": item.get("reused_cache", False),
                "pages": [full],
            }
        )
    return docs


def extract_nsw_npws() -> list[dict[str, Any]]:
    manifest = json.loads((RAW_DIR / "nsw_npws" / "manifest.json").read_text(encoding="utf-8"))
    docs = []
    for item in manifest["items"]:
        if not item.get("path"):
            continue
        p = ROOT / item["path"]
        raw_sha = sha256_file(p)
        raw_html = p.read_text(encoding="utf-8", errors="replace")
        # Extract JSON-LD geo coordinates if present.
        lat, lon = None, None
        m_geo = re.search(r'"latitude"\s*:\s*"?(-?\d+\.\d+)"?\s*,\s*"longitude"\s*:\s*"?(\d+\.\d+)"?', raw_html)
        if m_geo:
            lat, lon = round(float(m_geo.group(1)), 6), round(float(m_geo.group(2)), 6)
        # Extract <title> and <main> content.
        mt = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.S | re.I)
        title = normalize_whitespace(_html.unescape(mt.group(1))) if mt else item["id"]
        title = re.sub(r"\s*\|\s*NSW National Parks.*$", "", title, flags=re.I).strip()
        mm = re.search(r"<main[^>]*>(.*?)</main>", raw_html, re.S | re.I)
        body_html = mm.group(1) if mm else raw_html
        clean = strip_html(body_html)
        docs.append(
            {
                "doc_id": f"nsw_npws:{item['id']}",
                "source": "nsw_npws",
                "source_id": item["id"],
                "source_url": item["url"],
                "page_url": item["url"],
                "title": title,
                "subject_name": title,
                "state": "NSW",
                "raw_path": item["path"],
                "raw_sha256": raw_sha,
                "license": "CC-BY-4.0 (NSW National Parks and Wildlife Service / NSW DCCEEW)",
                "license_embedded_ok": True,
                "open_redistribution_ok": True,
                "lat": lat,
                "lon": lon,
                "pages": [clean],
            }
        )
    return docs


def load_all_documents() -> list[dict[str, Any]]:
    return extract_amsa_hmps() + extract_qld_qhr() + extract_vic_vhd() + extract_nsw_npws()


def build_candidate_passages() -> dict[str, Any]:
    docs = load_all_documents()
    doc_index = []
    passages = []
    for doc in docs:
        doc_index.append({k: v for k, v in doc.items() if k != "pages"})
        if not doc.get("open_redistribution_ok"):
            continue
        for pno, page_text in enumerate(doc["pages"], 1):
            # Split into paragraphs/lines for AMSA tables or sentences for prose.
            for sent in split_sentences(page_text):
                if len(sent) < 20:
                    continue
                if CANDIDATE_RE.search(sent) and YEAR_RE.search(sent):
                    passages.append(
                        {
                            "doc_id": doc["doc_id"],
                            "source": doc["source"],
                            "subject_name": doc["subject_name"],
                            "page": pno,
                            "years": sorted(set(int(y) for y in YEAR_RE.findall(sent))),
                            "text": sent[:1200],
                        }
                    )
    PROC_DIR.mkdir(parents=True, exist_ok=True)
    write_json_atomic(PROC_DIR / "documents_index.json", doc_index)
    write_json_atomic(PROC_DIR / "candidate_passages.json", passages)
    return {
        "documents": len(doc_index),
        "by_source": dict(sorted(Counter(d["source"] for d in doc_index).items())),
        "candidate_passages": len(passages),
    }


if __name__ == "__main__":
    summary = build_candidate_passages()
    print(json.dumps(summary, indent=2))
