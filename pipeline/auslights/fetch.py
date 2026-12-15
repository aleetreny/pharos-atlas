"""Selective, polite, resumable fetch of verified permissive official Australian lighthouse sources.

Sources:
1. AMSA Lighthouse Heritage Management Plans registered on the Federal Register of Legislation
   (api.prod.legislation.gov.au / www.legislation.gov.au) — Authorised PDFs (CC-BY-4.0 / per-document verified).
2. Queensland Heritage Register XML export via data.qld.gov.au — CC-BY-4.0.
3. Victorian Heritage Database API (api.heritagecouncil.vic.gov.au; CC-BY-4.0 via discover.data.vic.gov.au)
   — reuses cached JSON files in data/raw/chronicles/vic_heritage_au/places/ and fetches missing VHR/HI places.
4. NSW National Parks & Wildlife Service historic lighthouse pages (nationalparks.nsw.gov.au) — CC-BY-4.0.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .common import (
    CHRONICLES_VIC_CACHE_DIR,
    MAX_RAW_BYTES,
    RAW_DIR,
    ROOT,
    dir_size_bytes,
    fetch_cached,
    make_session,
    sha256_file,
    write_json_atomic,
)

# Statutory AMSA Lighthouse/Lightstation HMPs on Federal Register of Legislation.
# Discovered dynamically via OData API, with explicit check of documents & sizes.
NPWS_LIGHTHOUSE_URLS = [
    ("barrenjoey_lighthouse", "https://www.nationalparks.nsw.gov.au/things-to-do/historic-buildings-places/barrenjoey-lighthouse"),
    ("cape_baily_lighthouse", "https://www.nationalparks.nsw.gov.au/things-to-do/historic-buildings-places/cape-baily-lighthouse"),
    ("cape_byron_lighthouse", "https://www.nationalparks.nsw.gov.au/things-to-do/historic-buildings-places/cape-byron-lighthouse"),
    ("green_cape_lighthouse", "https://www.nationalparks.nsw.gov.au/things-to-do/historic-buildings-places/green-cape-lighthouse"),
    ("grotto_point_lighthouse", "https://www.nationalparks.nsw.gov.au/things-to-do/historic-buildings-places/grotto-point-lighthouse"),
    ("hornby_lighthouse", "https://www.nationalparks.nsw.gov.au/things-to-do/historic-buildings-places/hornby-lighthouse"),
    ("montague_island_lighthouse", "https://www.nationalparks.nsw.gov.au/things-to-do/historic-buildings-places/montague-island-lighthouse"),
    ("point_stephens_lighthouse", "https://www.nationalparks.nsw.gov.au/things-to-do/historic-buildings-places/point-stephens-lighthouse-and-fingal-island"),
    ("smoky_cape_lighthouse", "https://www.nationalparks.nsw.gov.au/things-to-do/historic-buildings-places/smoky-cape-lighthouse"),
    ("sugarloaf_point_lighthouse", "https://www.nationalparks.nsw.gov.au/things-to-do/historic-buildings-places/sugarloaf-point-lighthouse"),
    ("south_solitary_island", "https://www.nationalparks.nsw.gov.au/visit-a-park/parks/south-solitary-island-historic-site"),
]

VIC_SEARCH_KEYWORDS = [
    "lighthouse",
    "lightstation",
    "light tower",
    "Point Lonsdale",
    "Queenscliff",
    "Griffiths Island",
    "Port Fairy",
    "Cliffy Island",
    "Cape Liptrap",
    "Citadel Island",
    "Point Gellibrand",
    "McCrae",
    "Cape Otway",
    "Cape Schanck",
    "Wilsons Promontory",
    "Gabo Island",
    "Point Hicks",
    "Split Point",
    "Cape Nelson",
    "Lady Bay",
]


VIC_EXTRA_VHR_IDS = [
    ("1693", "POINT LONSDALE MARITIME AND DEFENCE PRECINCT", "H1517", "VHR"),
    ("2711", "GRIFFITHS ISLAND", "H1659", "VHR"),
    ("200972", "SHORTLANDS BLUFF", "H2367", "VHR"),
]


def _cleanup_probe_files() -> None:
    for name in ("F2022L01273.pdf", "sample_F2022L01056.pdf", "sample_C2015G01562.pdf"):
        p = RAW_DIR / name
        if p.exists():
            p.unlink()


def fetch_license_evidence(session) -> list[dict[str, Any]]:
    records = []
    targets = [
        (
            "licenses/frl_copyright.html",
            "https://www.legislation.gov.au/copyright",
            "CC-BY-4.0 (Federal Register of Legislation)",
            False,
        ),
        (
            "licenses/qld_qhr_package.json",
            "https://www.data.qld.gov.au/api/3/action/package_show?id=the-queensland-heritage-register",
            "CC-BY-4.0 (Queensland Government Open Data)",
            True,
        ),
        (
            "licenses/vic_vhd_package.json",
            "https://discover.data.vic.gov.au/api/3/action/package_show?id=victorian-heritage-database-api",
            "CC-BY-4.0 (Victorian Government Open Data)",
            True,
        ),
        (
            "licenses/nsw_npws_copyright.html",
            "https://www.nationalparks.nsw.gov.au/copyright-disclaimer",
            "CC-BY-4.0 (NSW National Parks and Wildlife Service / NSW DCCEEW)",
            False,
        ),
    ]
    for rel, url, lic, is_json in targets:
        _, meta = fetch_cached(session, rel, url, license_id=lic, expect_json=is_json)
        records.append(meta)
    return records


def fetch_amsa_hmps(session) -> dict[str, Any]:
    """Discover and download all AMSA Lighthouse/Lightstation Heritage Management Plans via FRL API."""
    idx_path, idx_meta = fetch_cached(
        session,
        "amsa_hmp_frl/titles_hmp.json",
        "https://api.prod.legislation.gov.au/v1/titles?$filter=contains(name,'Heritage Management Plan')&$top=200&$count=true",
        license_id="CC-BY-4.0 (Federal Register of Legislation / AMSA)",
        expect_json=True,
    )
    assert idx_path is not None, f"Failed to fetch FRL HMP index: {idx_meta}"
    titles = json.loads(idx_path.read_text(encoding="utf-8")).get("value", [])

    selected = []
    for item in titles:
        nm = item.get("name") or ""
        low = nm.lower()
        if any(k in low for k in ("lighthouse", "lightstation", "light station")) and not low.startswith("notice"):
            if item.get("collection") == "LegislativeInstrument":
                selected.append(item)
    selected.sort(key=lambda x: x["id"])

    downloaded = []
    for item in selected:
        rid = item["id"]
        docs_path, docs_meta = fetch_cached(
            session,
            f"amsa_hmp_frl/meta/{rid}_docs.json",
            f"https://api.prod.legislation.gov.au/v1/documents?$filter=registerId eq '{rid}'",
            license_id="CC-BY-4.0 (Federal Register of Legislation / AMSA)",
            expect_json=True,
        )
        if docs_path is None:
            downloaded.append({"id": rid, "name": item.get("name"), "status": "meta_failed", "meta": docs_meta})
            continue
        docs = json.loads(docs_path.read_text(encoding="utf-8")).get("value", [])
        pdf_doc = next((d for d in docs if d.get("type") == "Primary" and d.get("format") == "Pdf"), None)
        if not pdf_doc:
            downloaded.append({"id": rid, "name": item.get("name"), "status": "no_primary_pdf"})
            continue
        start_date = (pdf_doc.get("start") or "")[:10]
        pdf_url = f"https://www.legislation.gov.au/{rid}/asmade/{start_date}/text/original/pdf"
        page_url = f"https://www.legislation.gov.au/{rid}/asmade/text"
        pdf_path, pdf_meta = fetch_cached(
            session,
            f"amsa_hmp_frl/pdfs/{rid}.pdf",
            pdf_url,
            license_id="CC-BY-4.0 (AMSA Heritage Management Plan via Federal Register of Legislation)",
            timeout=120,
            expect_pdf=True,
        )
        downloaded.append(
            {
                "id": rid,
                "name": item.get("name"),
                "making_date": (item.get("makingDate") or "")[:10],
                "start_date": start_date,
                "is_in_force": item.get("isInForce"),
                "page_count": pdf_doc.get("pageCount"),
                "pdf_url": pdf_url,
                "page_url": page_url,
                "path": str(pdf_path.relative_to(ROOT)) if pdf_path else None,
                "sha256": pdf_meta.get("sha256"),
                "bytes": pdf_meta.get("bytes"),
                "http_status": pdf_meta.get("http_status"),
            }
        )
    manifest = {
        "source": "amsa_hmp_frl",
        "count": len(downloaded),
        "downloaded": sum(1 for d in downloaded if d.get("path")),
        "items": downloaded,
    }
    write_json_atomic(RAW_DIR / "amsa_hmp_frl" / "manifest.json", manifest)
    return manifest


def fetch_qld_qhr(session) -> dict[str, Any]:
    """Fetch Queensland Heritage Register XML (CC-BY-4.0) via data.qld.gov.au metadata."""
    pkg_path = RAW_DIR / "licenses" / "qld_qhr_package.json"
    pkg = json.loads(pkg_path.read_text(encoding="utf-8"))["result"]
    xml_res = next(r for r in pkg["resources"] if (r.get("format") or "").upper() == "XML")
    xml_url = xml_res["url"]

    # Reuse already-downloaded file if moved/present at root of RAW_DIR.
    legacy = RAW_DIR / "heritage-register-2025.xml"
    target = RAW_DIR / "qld_qhr" / "heritage-register-2025.xml"
    meta_path = target.with_name(target.name + ".meta.json")
    if legacy.exists() and not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        legacy.replace(target)
        digest = sha256_file(target)
        write_json_atomic(
            meta_path,
            {
                "path": str(target.relative_to(ROOT)),
                "url": xml_url,
                "resolved_url": xml_url,
                "license": "CC-BY-4.0 (Queensland Heritage Register / data.qld.gov.au)",
                "http_status": 200,
                "content_type": "text/xml",
                "bytes": target.stat().st_size,
                "sha256": digest,
                "fetched_utc": datetime.now(timezone.utc).isoformat(),
            },
        )
    # Remove duplicate root metadata files from earlier probe if any.
    for old_probe in ("qld_qhr_package.json", "vic_vhd_package.json"):
        op = RAW_DIR / old_probe
        if op.exists():
            op.unlink()

    path, meta = fetch_cached(
        session,
        "qld_qhr/heritage-register-2025.xml",
        xml_url,
        license_id="CC-BY-4.0 (Queensland Heritage Register / data.qld.gov.au)",
        timeout=90,
    )
    manifest = {
        "source": "qld_qhr",
        "package_url": "https://www.data.qld.gov.au/dataset/the-queensland-heritage-register",
        "license_id": pkg.get("license_id"),
        "license_url": pkg.get("license_url"),
        "path": str(path.relative_to(ROOT)) if path else None,
        "sha256": meta.get("sha256"),
        "bytes": meta.get("bytes"),
    }
    write_json_atomic(RAW_DIR / "qld_qhr" / "manifest.json", manifest)
    return manifest


def fetch_vic_vhd(session) -> dict[str, Any]:
    """Index Victorian Heritage Database VHR/HI lighthouse places, reusing chronicles cache."""
    # Map already-cached chronicles place JSONs (read-only reuse!).
    existing_cache: dict[str, Path] = {}
    if CHRONICLES_VIC_CACHE_DIR.exists():
        for f in CHRONICLES_VIC_CACHE_DIR.glob("place_*.json"):
            if f.name.endswith(".meta.json"):
                continue
            m = re.match(r"place_(\d+)\.json$", f.name)
            if m:
                existing_cache[m.group(1)] = f

    discovered: dict[str, dict[str, Any]] = {}
    # Seed with existing cached places that look maritime/lighthouse-related.
    for pid, fpath in existing_cache.items():
        d = json.loads(fpath.read_text(encoding="utf-8"))
        discovered[str(pid)] = {
            "id": str(pid),
            "name": d.get("name"),
            "vhr_number": d.get("vhr_number"),
            "heritage_authority_brief": d.get("heritage_authority_brief"),
            "from_chronicles_cache": True,
        }

    # Query VHD API cleanly (paginated at limit=25) for statutory VHR/HI lighthouse places.
    for kw in VIC_SEARCH_KEYWORDS:
        slug = re.sub(r"[^a-z0-9]+", "_", kw.lower()).strip("_")
        max_pages = 8 if kw in ("lighthouse", "lightstation", "light tower") else 2
        for page in range(1, max_pages + 1):
            url = f"https://api.heritagecouncil.vic.gov.au/v1/places?kw={kw.replace(' ', '+')}&limit=25&page={page}"
            p, meta = fetch_cached(
                session,
                f"vic_vhd/search/{slug}_p{page}.json",
                url,
                license_id="CC-BY-4.0 (Victorian Heritage Database API / Heritage Council of Victoria)",
                delay_s=0.35,
                expect_json=True,
            )
            if p is None:
                break
            data = json.loads(p.read_text(encoding="utf-8"))
            places = data.get("_embedded", {}).get("places", [])
            if not places:
                break
            for pl in places:
                pid = str(pl.get("id"))
                auth = pl.get("heritage_authority_brief") or ""
                nm = (pl.get("name") or "").lower()
                is_lh = any(
                    k in nm
                    for k in (
                        "lighthouse",
                        "lightstation",
                        "light station",
                        "light house",
                        "pile light",
                        "leading light",
                        "timeball",
                        "time ball",
                        "beacon",
                    )
                )
                if auth in ("VHR", "HI") and is_lh:
                    discovered[pid] = {
                        "id": pid,
                        "name": pl.get("name"),
                        "vhr_number": pl.get("vhr_number"),
                        "heritage_authority_brief": auth,
                        "from_chronicles_cache": pid in existing_cache,
                    }
            if len(places) < 25:
                break

    for pid, nm, vhr_no, auth in VIC_EXTRA_VHR_IDS:
        discovered[pid] = {
            "id": pid,
            "name": nm,
            "vhr_number": vhr_no,
            "heritage_authority_brief": auth,
            "from_chronicles_cache": pid in existing_cache,
        }

    items = []
    for pid, info in sorted(discovered.items(), key=lambda kv: int(kv[0])):
        auth = info.get("heritage_authority_brief") or ""
        # Keep only statutory Heritage Council of Victoria VHR/HI records (covered by CC-BY-4.0 API).
        if auth not in ("VHR", "HI"):
            continue
        url = f"https://api.heritagecouncil.vic.gov.au/v1/places/{pid}"
        if pid in existing_cache:
            cpath = existing_cache[pid]
            items.append(
                {
                    "id": pid,
                    "name": info.get("name"),
                    "vhr_number": info.get("vhr_number"),
                    "authority": auth,
                    "url": url,
                    "web_url": f"https://vhd.heritagecouncil.vic.gov.au/places/{pid}",
                    "path": str(cpath.relative_to(ROOT)),
                    "sha256": sha256_file(cpath),
                    "bytes": cpath.stat().st_size,
                    "reused_cache": True,
                }
            )
        else:
            p, meta = fetch_cached(
                session,
                f"vic_vhd/places/place_{pid}.json",
                url,
                license_id="CC-BY-4.0 (Victorian Heritage Database API / Heritage Council of Victoria)",
                delay_s=0.35,
                expect_json=True,
            )
            items.append(
                {
                    "id": pid,
                    "name": info.get("name"),
                    "vhr_number": info.get("vhr_number"),
                    "authority": auth,
                    "url": url,
                    "web_url": f"https://vhd.heritagecouncil.vic.gov.au/places/{pid}",
                    "path": str(p.relative_to(ROOT)) if p else None,
                    "sha256": meta.get("sha256"),
                    "bytes": meta.get("bytes"),
                    "reused_cache": False,
                }
            )
    manifest = {
        "source": "vic_vhd",
        "license_id": "CC-BY-4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "count": len(items),
        "reused_from_chronicles": sum(1 for x in items if x["reused_cache"]),
        "newly_fetched": sum(1 for x in items if not x["reused_cache"] and x.get("path")),
        "items": items,
    }
    write_json_atomic(RAW_DIR / "vic_vhd" / "manifest.json", manifest)
    return manifest


def fetch_nsw_npws(session) -> dict[str, Any]:
    """Fetch NSW National Parks & Wildlife Service historic lighthouse pages (CC-BY-4.0)."""
    items = []
    for slug, url in NPWS_LIGHTHOUSE_URLS:
        p, meta = fetch_cached(
            session,
            f"nsw_npws/{slug}.html",
            url,
            license_id="CC-BY-4.0 (NSW National Parks and Wildlife Service / NSW DCCEEW)",
            delay_s=0.5,
        )
        items.append(
            {
                "id": slug,
                "url": url,
                "path": str(p.relative_to(ROOT)) if p else None,
                "sha256": meta.get("sha256"),
                "bytes": meta.get("bytes"),
                "http_status": meta.get("http_status"),
            }
        )
    manifest = {
        "source": "nsw_npws",
        "license_id": "CC-BY-4.0",
        "license_url": "https://www.nationalparks.nsw.gov.au/copyright-disclaimer",
        "count": len(items),
        "downloaded": sum(1 for x in items if x.get("path")),
        "items": items,
    }
    write_json_atomic(RAW_DIR / "nsw_npws" / "manifest.json", manifest)
    return manifest


def run_fetch() -> dict[str, Any]:
    _cleanup_probe_files()
    session = make_session()
    lic = fetch_license_evidence(session)
    qld = fetch_qld_qhr(session)
    vic = fetch_vic_vhd(session)
    nsw = fetch_nsw_npws(session)
    amsa = fetch_amsa_hmps(session)

    total_bytes = dir_size_bytes(RAW_DIR)
    summary = {
        "fetched_utc": datetime.now(timezone.utc).isoformat(),
        "raw_dir_bytes": total_bytes,
        "raw_dir_mb": round(total_bytes / (1024 * 1024), 3),
        "hard_cap_mb": round(MAX_RAW_BYTES / (1024 * 1024), 1),
        "license_files": len(lic),
        "amsa_hmp_frl": {"count": amsa["count"], "downloaded": amsa["downloaded"]},
        "qld_qhr": {"bytes": qld["bytes"], "sha256": qld["sha256"]},
        "vic_vhd": {
            "count": vic["count"],
            "reused_from_chronicles": vic["reused_from_chronicles"],
            "newly_fetched": vic["newly_fetched"],
        },
        "nsw_npws": {"count": nsw["count"], "downloaded": nsw["downloaded"]},
    }
    write_json_atomic(RAW_DIR / "fetch_summary.json", summary)
    return summary


if __name__ == "__main__":
    out = run_fetch()
    print(json.dumps(out, indent=2))
