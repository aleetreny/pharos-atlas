"""Reproducible third-party rights audit for cached USCG Historian Wayback HTML pages."""

from __future__ import annotations

import html
import re
from typing import Any

import pandas as pd

from .common import EVENT_CLAIMS_PATH, RAW_CHRONICLES, STATIONS_PATH

USCG_DIR = RAW_CHRONICLES / "uscg_historian_wayback"

# Page-wide disclaimers / credits (quarantine entire state page)
PAGE_WIDE_PATTERNS = [
    ("d_entremont_header", re.compile(r"Jeremy\s+D['’]Entremont", re.I)),
    (
        "anne_puppa_footer",
        re.compile(
            r"Much\s+of\s+the\s+historical\s+information\s+included\s+on\s+this\s+page\s+was\s+provided\s+by\s+Ms\.\s*Anne\s+Puppa",
            re.I,
        ),
    ),
    (
        "page_wide_provided_by",
        re.compile(
            r"historical\s+information\s+on\s+this\s+page\s+was\s+(?:provided|compiled|written)\s+by",
            re.I,
        ),
    ),
]

# Entry-level third-party authorship credits (note: legacy pipeline/chronicles/extract.py
# only matched 'researched and drafted by' and missed 'researched and written by' and
# 'information was researched' and &nbsp; variants).
ENTRY_CREDIT_RE = re.compile(
    r"(?:researched\s+and\s+(?:written|drafted)\s+by|"
    r"information\s+was\s+researched(?:\s+and\s+(?:written|drafted|compiled))?\s+by|"
    r"history\s+(?:was\s+)?(?:researched|written|compiled|submitted|provided)\s+by|"
    r"chronology\s+(?:was\s+)?researched\s+and\s+(?:written|drafted)\s+by|"
    r"volunteer\s+(?:through|with|from)\s+the\s+Chesapeake\s+Chapter|"
    r"Chesapeake\s+Chapter\s+of\s+the\s+U\.?\s*S\.?\s*Light\s*house\s+Society\s+volunteer|"
    r"adapted\s+with\s+permission\s+from|"
    r"used\s+with\s+permission\s+of|"
    r"courtesy\s+of\s+(?!the\s+U\.?\s*S\.?\s*Coast\s+Guard)(?:Mr\.|Ms\.|Mrs\.|Dr\.|the\s+[^\s]{2,}\s+Chapter))",
    re.I,
)


def html_to_text(raw: str) -> str:
    raw = re.sub(r"<(script|style|noscript)\b[^>]*>.*?</\1>", " ", raw, flags=re.I | re.S)
    raw = re.sub(r"<[^>]+>", " ", raw)
    raw = html.unescape(raw).replace("\xa0", " ")
    return re.sub(r"\s+", " ", raw).strip()


def split_html_entries(raw_html: str) -> list[dict[str, str]]:
    """Split a USCG Historian Wayback HTML page into per-lighthouse entries using <hr> tags.

    Falls back to Station Established / Location anchors only if a page has fewer than 2 <hr> tags.
    """
    parts = re.split(r"<hr\b[^>]*>", raw_html, flags=re.I)
    entries: list[dict[str, str]] = []
    if len(parts) >= 3:
        for part in parts:
            txt = html_to_text(part)
            if len(txt) < 80:
                continue
            # Heading is everything before the first field marker (or first 120 chars)
            m = re.search(
                r"\b(?:Location|Station\s+Established|Name\s+of\s+Lighthouse|Date\s+Built|Historical\s+Information)\s*:",
                txt,
                re.I,
            )
            heading = txt[: m.start()].strip() if m else txt[:120].strip()
            entries.append({"heading": heading, "body": txt})
        return entries

    text = html_to_text(raw_html)
    locs = [m.start() for m in re.finditer(r"\b(?:Location|Station\s+Established)\s*:", text)]
    for i, start in enumerate(locs):
        hdr_start = max(0, start - 100)
        end = max(start, locs[i + 1] - 100) if i + 1 < len(locs) else len(text)
        entries.append({"heading": text[hdr_start:start].strip(), "body": text[hdr_start:end].strip()})
    return entries


def audit_all_uscg_pages() -> dict[str, Any]:
    pages = sorted(USCG_DIR.glob("LH*.html"))
    page_reports: dict[str, Any] = {}
    page_wide_codes: list[str] = []
    mixed_codes: list[str] = []
    clean_codes: list[str] = []
    total_blocks = 0
    blocks_with_entry_credit = 0

    page_entries_cache: dict[str, list[dict[str, str]]] = {}
    for p in pages:
        code = p.stem
        raw = p.read_text(encoding="utf-8", errors="replace")
        txt = html_to_text(raw)
        pw_hits = [label for label, rx in PAGE_WIDE_PATTERNS if rx.search(txt)]
        ec_hits = [m.group(0) for m in ENTRY_CREDIT_RE.finditer(txt)]
        blocks = split_html_entries(raw)
        page_entries_cache[code] = blocks
        total_blocks += len(blocks)
        n_blk_cred = sum(1 for b in blocks if ENTRY_CREDIT_RE.search(b["body"]))
        blocks_with_entry_credit += n_blk_cred

        if pw_hits:
            status = "page_wide_third_party"
            page_wide_codes.append(code)
        elif ec_hits:
            status = "mixed_entry_level_credits"
            mixed_codes.append(code)
        else:
            status = "no_text_credit_detected"
            clean_codes.append(code)

        page_reports[code] = {
            "status": status,
            "page_wide_notices": pw_hits,
            "entry_credit_match_count": len(ec_hits),
            "approx_blocks": len(blocks),
            "blocks_with_entry_credit": n_blk_cred,
        }

    # Audit the legacy 30 uscg_historian_wayback rows in release event_claims.parquet
    claims = pd.read_parquet(EVENT_CLAIMS_PATH)
    stations = pd.read_parquet(STATIONS_PATH)[["station_id", "name"]]
    uscg_claims = claims[claims["source"] == "uscg_historian_wayback"].merge(
        stations, on="station_id", how="left"
    )

    # Match helper for station names that include parenthetical historical aliases (e.g. Ponce de Leon (Mosquito) Inlet)
    alias_map = {
        "Ponce de Leon Inlet": r"PONCE\s+DE\s+LEON",
        "Tinicum Island": r"TINICUM\s+ISLAND",
    }

    legacy_rows: list[dict[str, Any]] = []
    for _, r in uscg_claims.iterrows():
        url = str(r["source_url"])
        m_code = re.search(r"/(LH[A-Z]{2})\.asp", url, re.I)
        code = m_code.group(1).upper() if m_code else "UNKNOWN"
        name = str(r["name"])
        short_key = re.sub(
            r"\s+(?:Light(?:house)?|Rear Range Light|Front Range Light|Station)$",
            "",
            name,
            flags=re.I,
        ).strip()
        pat_str = alias_map.get(short_key, re.escape(short_key))
        pat = re.compile(pat_str, re.I)

        pr = page_reports.get(code, {})
        if pr.get("status") == "page_wide_third_party":
            finding = "page_wide_third_party_notice"
            snippet = ",".join(pr.get("page_wide_notices", []))
        else:
            blocks = page_entries_cache.get(code, [])
            # Prefer heading starting with station name (avoids matching "13 MILES W. OF WHITEFISH POINT")
            matched_blk = None
            candidates = []
            for b in blocks:
                if pat.search(b["heading"]):
                    if "rear" in name.lower() and "rear" not in b["heading"].lower() and "front" in b["heading"].lower():
                        continue
                    starts = bool(re.match(r"^\s*" + pat_str, b["heading"], re.I))
                    candidates.append((0 if starts else 1, -len(b["body"]), b))
            if candidates:
                candidates.sort(key=lambda x: (x[0], x[1]))
                matched_blk = candidates[0][2]
            if matched_blk is None:
                # Fallback: check start of body (first 250 chars)
                for b in blocks:
                    if pat.search(b["body"][:250]):
                        matched_blk = b
                        break
            if matched_blk is None:
                finding = "block_not_found"
                snippet = ""
            else:
                # Wait: sometimes an <hr> wraps multiple entries; restrict to current entry up to next entry's Station Established if > 1
                body = matched_blk["body"]
                mc = ENTRY_CREDIT_RE.search(body)
                if mc:
                    finding = "entry_level_third_party_credit"
                    snippet = body[max(0, mc.start() - 20) : mc.end() + 80]
                else:
                    finding = "no_third_party_credit_in_block"
                    snippet = ""

        legacy_rows.append(
            {
                "event_id": str(r["event_id"]),
                "station_id": str(r["station_id"]),
                "name": name,
                "event_type": str(r["event_type"]),
                "event_year": int(r["event_year"]),
                "page_code": code,
                "release_open_redistribution_ok": bool(r["open_redistribution_ok"]),
                "audit_finding": finding,
                "credit_snippet": snippet,
            }
        )

    counts = {}
    for row in legacy_rows:
        counts[row["audit_finding"]] = counts.get(row["audit_finding"], 0) + 1

    return {
        "total_uscg_html_pages": len(pages),
        "page_wide_third_party_pages": page_wide_codes,
        "mixed_entry_level_pages": mixed_codes,
        "clean_no_text_credit_pages": clean_codes,
        "approx_total_blocks": total_blocks,
        "approx_blocks_with_entry_credit": blocks_with_entry_credit,
        "legacy_uscg_claim_count": len(legacy_rows),
        "legacy_uscg_claim_counts": counts,
        "legacy_uscg_claims": legacy_rows,
        "pages": page_reports,
    }


def main() -> None:
    res = audit_all_uscg_pages()
    print(f"Pages audited: {res['total_uscg_html_pages']}")
    print(f"  page_wide ({len(res['page_wide_third_party_pages'])}): {res['page_wide_third_party_pages']}")
    print(f"  mixed     ({len(res['mixed_entry_level_pages'])}): {res['mixed_entry_level_pages']}")
    print(f"  clean     ({len(res['clean_no_text_credit_pages'])}): {res['clean_no_text_credit_pages']}")
    print(f"Approx blocks: {res['approx_total_blocks']}, with entry credit: {res['approx_blocks_with_entry_credit']}")
    print(f"Legacy USCG claims ({res['legacy_uscg_claim_count']}): {res['legacy_uscg_claim_counts']}")
    for row in res["legacy_uscg_claims"]:
        print(f"  {row['page_code']} | {row['name']:30s} | {row['event_type']:18s} | {row['event_year']} | {row['audit_finding']}")


if __name__ == "__main__":
    main()
