"""Resumable, polite, SHA-256-verified fetcher for official open lighthouse chronicles.

Sources:
1. uscg_historian_wayback: U.S. Coast Guard Historian's Office state pages (LH*.asp, 32 states/PR)
   archived on Internet Archive Wayback Machine (official public archive; live history.uscg.mil returns 403).
2. uscg_cg232_gutenberg: U.S. Coast Guard 'Historically Famous Lighthouses' (CG-232, Public Domain, PG #48617).
3. nps_gov: Official U.S. National Park Service station history pages from nps.gov sitemaps
   (strictly excluding Cape Hatteras / chls.htm and the 1994 NPS Inventory PDF already extracted elsewhere).
4. trinity_house: Corporation of Trinity House lighthouse & lightvessel pages (trinityhouse.co.uk).
5. irish_lights: Commissioners of Irish Lights lighthouse history pages (irishlights.ie).
6. nlb_wayback: Northern Lighthouse Board (Scotland & Isle of Man) pages via Wayback Machine
   (live nlb.org.uk returns 403).
7. maritime_nz: Maritime New Zealand official lighthouse histories (maritimenz.govt.nz).
8. vic_heritage_au: Victorian Heritage Database REST API (api.heritagecouncil.vic.gov.au, Australia).
"""

from __future__ import annotations

import argparse
import html
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin

from .common import (
    PROC_DIR,
    RAW_DIR,
    ROOT,
    dir_size_bytes,
    fetch_cached,
    make_session,
    sha256_file,
    slugify,
    write_json_atomic,
)

USCG_STATES = [
    "AL", "AK", "CA", "CT", "DE", "FL", "GA", "HI", "IL", "IN", "LA", "ME",
    "MD", "MA", "MI", "MN", "MS", "NH", "NJ", "NY", "NC", "OH", "OR", "PA",
    "PR", "RI", "SC", "TX", "VT", "VA", "WA", "WI",
]

LICENSES = {
    "uscg_historian_wayback": (
        "U.S. Federal Government work (17 U.S.C. 105 Public Domain, USCG Historian's Office via Wayback Machine; "
        "individual pages noting volunteer/third-party historical contributions keep attribution and minimal citation excerpts only)"
    ),
    "uscg_cg232_gutenberg": "Public Domain (U.S. Coast Guard CG-232 via Project Gutenberg #48617)",
    "nps_gov": "Public Domain (U.S. National Park Service, 17 U.S.C. 105)",
    "trinity_house": (
        "Trinity House website (non-commercial research reference; per /legal-notices no prose redistribution "
        "without consent; factual dates + minimal citation excerpt only)"
    ),
    "irish_lights": (
        "Commissioners of Irish Lights website (public information; factual dates + minimal citation excerpt)"
    ),
    "nlb_wayback": (
        "Northern Lighthouse Board website via Wayback Machine (© NLB; non-commercial research reference; "
        "factual dates + minimal citation excerpt only)"
    ),
    "maritime_nz": (
        "Maritime New Zealand Crown copyright (personal/research reference; per /copyright/ no non-personal "
        "prose reproduction without permission; factual dates + minimal citation excerpt only)"
    ),
    "vic_heritage_au": (
        "Victorian Heritage Database public API (Heritage Council of Victoria / State of Victoria; "
        "factual dates + minimal citation excerpt with attribution)"
    ),
}

# Strict exclusion rules for NPS.gov: never duplicate Cape Hatteras (chls.htm / hatteras) or non-station pages.
NPS_EXCLUDE_RE = re.compile(
    r"caha/planyourvisit/chls|hatteras|/learn/news/|/blogs/|/learn/kidsyouth/|/planyourvisit/|"
    r"knitting|crochet|word-search|thaumatrope|build-your-own|volunteer|photosmultimedia|"
    r"getinvolved|stabilization-project|restoration-update|faqs|virtual-|events\.htm|"
    r"lesson-plans|bathroom|parking|picnic|trailhead|hike|bedroom|kitchen|parlor|"
    r"front-entry|front-steps|flagpole|rain-catchment|grounds|keepers-quarters|wayside|"
    r"watch-room|assistant-keeper|tour\.htm|va-lighthouse-trail|cruise|teachers|"
    r"/education/|/orgs/1220/|/subjects/|images-gallery|lighthouse-images|sources\.htm|"
    r"old-lighthouse-beach|ihatelighthouses|lighthouse-keepers\.htm|"
    r"lighthouses-of-the-national-park-service|nps-lighthouse-preservation|"
    r"history-of-lighthouses\.htm|where-was-the-first-lighthouse|"
    r"how-did-people-get|how-high-above|/places/(?:000/)?lighthouse\.htm$|partners-in-preservation|"
    r"kate-walker|logbook-fire-history|rehabilitation-of-sandy-hook|"
    r"information-panel|discover-keweenaw|lighthouse-preservation\.htm|"
    r"caha/learn/historyculture/movingthelighthouse",
    re.I,
)


def _wayback_lookup(session, url: str) -> tuple[str | None, str | None]:
    """Query Wayback availability API politely; return (timestamp, raw_id_url)."""
    for attempt in range(3):
        try:
            time.sleep(0.35)
            r = session.get(
                "https://archive.org/wayback/available",
                params={"url": url},
                timeout=20,
            )
            if r.status_code == 200:
                snap = r.json().get("archived_snapshots", {}).get("closest", {})
                if snap.get("status") == "200" and snap.get("timestamp"):
                    ts = snap["timestamp"]
                    orig = snap.get("url", "")
                    # Convert standard replay URL to raw id_ URL for clean original HTML
                    m = re.match(r"^https?://web\.archive\.org/web/(\d+)/(https?://.*)$", orig)
                    if m:
                        return m.group(1), f"https://web.archive.org/web/{m.group(1)}id_/{m.group(2)}"
                    return ts, f"https://web.archive.org/web/{ts}id_/{url}"
                return None, None
        except Exception:
            time.sleep(1.5 * (2**attempt))
    return None, None


def fetch_uscg_historian_wayback(session) -> dict[str, Any]:
    """Fetch all 32 USCG Historian's Office state/territory HTML files via Wayback Machine."""
    idx_path = RAW_DIR / "uscg_historian_wayback" / "wayback_index.json"
    if idx_path.exists():
        index_map = json.loads(idx_path.read_text(encoding="utf-8"))
    else:
        index_map = {}

    fetched, skipped, failed = 0, 0, []
    for st in USCG_STATES:
        canonical = f"http://www.uscg.mil/history/weblighthouses/LH{st}.asp"
        rel = f"uscg_historian_wayback/LH{st}.html"
        target = RAW_DIR / rel
        meta_file = target.with_name(target.name + ".meta.json")
        if target.exists() and meta_file.exists():
            skipped += 1
            continue
        if st in index_map and index_map[st].get("archive_url"):
            ts = index_map[st]["timestamp"]
            wb_url = index_map[st]["archive_url"]
        else:
            ts, wb_url = _wayback_lookup(session, canonical)
            index_map[st] = {"canonical_url": canonical, "timestamp": ts, "archive_url": wb_url}
            write_json_atomic(idx_path, index_map)
        if not wb_url:
            failed.append({"state": st, "reason": "no_wayback_snapshot"})
            continue
        p, meta = fetch_cached(
            session,
            rel,
            wb_url,
            canonical_url=canonical,
            archive_url=wb_url,
            license_id=LICENSES["uscg_historian_wayback"],
            delay_s=0.7,
            timeout=35,
            attempts=4,
        )
        if p is not None:
            fetched += 1
        else:
            failed.append({"state": st, "reason": meta.get("error")})
    return {"source": "uscg_historian_wayback", "fetched": fetched, "cached": skipped, "failed": failed}


def fetch_uscg_cg232(session) -> dict[str, Any]:
    """Fetch U.S. Coast Guard CG-232 'Historically Famous Lighthouses' (Public Domain, PG #48617)."""
    url = "https://www.gutenberg.org/cache/epub/48617/pg48617.txt"
    p, meta = fetch_cached(
        session,
        "uscg_cg232_gutenberg/pg48617.txt",
        url,
        canonical_url="https://www.gutenberg.org/ebooks/48617",
        license_id=LICENSES["uscg_cg232_gutenberg"],
        delay_s=0.5,
        timeout=30,
    )
    return {
        "source": "uscg_cg232_gutenberg",
        "fetched": 1 if p is not None else 0,
        "failed": [] if p is not None else [meta],
    }


def fetch_nps_gov(session) -> dict[str, Any]:
    """Discover and fetch official NPS.gov historical lighthouse station pages (excluding Cape Hatteras & 1994 PDF)."""
    url_list_path = RAW_DIR / "nps_gov" / "curated_urls.json"
    if url_list_path.exists():
        curated = json.loads(url_list_path.read_text(encoding="utf-8"))
    else:
        sm_path, _ = fetch_cached(
            session,
            "nps_gov/sitemap_index.xml",
            "https://www.nps.gov/sitemap.xml",
            canonical_url="https://www.nps.gov/sitemap.xml",
            license_id=LICENSES["nps_gov"],
            delay_s=0.4,
        )
        sitemaps = re.findall(r"<loc>([^<]+)</loc>", sm_path.read_text(encoding="utf-8", errors="ignore")) if sm_path else []
        all_lh: set[str] = set()
        for i, sm in enumerate(sitemaps, 1):
            sp, _ = fetch_cached(
                session,
                f"nps_gov/sitemap_{i}.xml",
                sm,
                canonical_url=sm,
                license_id=LICENSES["nps_gov"],
                delay_s=0.4,
                timeout=35,
            )
            if sp:
                for u in re.findall(r"<loc>([^<]+)</loc>", sp.read_text(encoding="utf-8", errors="ignore")):
                    if re.search(r"light(?:house|station|tower|-light|houses)", u, re.I):
                        all_lh.add(u.strip())
        curated = sorted(u for u in all_lh if not NPS_EXCLUDE_RE.search(u))
        write_json_atomic(url_list_path, curated)

    fetched, cached, failed = 0, 0, []
    for u in curated:
        # Double-guard against Cape Hatteras duplication
        if "chls" in u.lower() or "hatteras" in u.lower():
            continue
        slug = slugify(re.sub(r"^https?://www\.nps\.gov/", "", u).replace(".htm", ""))
        rel = f"nps_gov/pages/{slug}.html"
        target = RAW_DIR / rel
        if target.exists() and target.with_name(target.name + ".meta.json").exists():
            cached += 1
            continue
        p, meta = fetch_cached(
            session,
            rel,
            u,
            canonical_url=u,
            license_id=LICENSES["nps_gov"],
            delay_s=0.45,
            timeout=30,
        )
        if p is not None:
            fetched += 1
        else:
            failed.append({"url": u, "reason": meta.get("error")})
    return {"source": "nps_gov", "urls": len(curated), "fetched": fetched, "cached": cached, "failed": failed}


def fetch_trinity_house(session) -> dict[str, Any]:
    """Fetch all official Trinity House lighthouse & lightvessel pages via sitemap.xml."""
    sm_path, _ = fetch_cached(
        session,
        "trinity_house/sitemap.xml",
        "https://www.trinityhouse.co.uk/sitemap.xml",
        canonical_url="https://www.trinityhouse.co.uk/sitemap.xml",
        license_id=LICENSES["trinity_house"],
        delay_s=0.4,
    )
    if not sm_path:
        return {"source": "trinity_house", "fetched": 0, "failed": ["sitemap_failed"]}
    urls = sorted(
        set(
            u.strip()
            for u in re.findall(r"<loc>([^<]+)</loc>", sm_path.read_text(encoding="utf-8", errors="ignore"))
            if "/lighthouses-and-lightvessels/" in u and not u.rstrip("/").endswith("/lighthouses-and-lightvessels")
        )
    )
    write_json_atomic(RAW_DIR / "trinity_house" / "urls.json", urls)
    fetched, cached, failed = 0, 0, []
    for u in urls:
        slug = slugify(u.rstrip("/").split("/")[-1])
        rel = f"trinity_house/pages/{slug}.html"
        target = RAW_DIR / rel
        if target.exists() and target.with_name(target.name + ".meta.json").exists():
            cached += 1
            continue
        p, meta = fetch_cached(
            session,
            rel,
            u,
            canonical_url=u,
            license_id=LICENSES["trinity_house"],
            delay_s=0.4,
            timeout=30,
        )
        if p is not None:
            fetched += 1
        else:
            failed.append({"url": u, "reason": meta.get("error")})
    return {"source": "trinity_house", "urls": len(urls), "fetched": fetched, "cached": cached, "failed": failed}


def fetch_irish_lights(session) -> dict[str, Any]:
    """Fetch all official Commissioners of Irish Lights lighthouse history pages."""
    idx_url = "https://www.irishlights.ie/tourism/our-lighthouses.aspx"
    idx_path, _ = fetch_cached(
        session,
        "irish_lights/index.html",
        idx_url,
        canonical_url=idx_url,
        license_id=LICENSES["irish_lights"],
        delay_s=0.4,
    )
    if not idx_path:
        return {"source": "irish_lights", "fetched": 0, "failed": ["index_failed"]}
    hrefs = sorted(
        set(
            html.unescape(h)
            for h in re.findall(r'href=["\'](/tourism/our-lighthouses/[^"\']+\.aspx)["\']', idx_path.read_text(encoding="utf-8", errors="ignore"))
        )
    )
    urls = [urljoin("https://www.irishlights.ie", h) for h in hrefs]
    write_json_atomic(RAW_DIR / "irish_lights" / "urls.json", urls)
    fetched, cached, failed = 0, 0, []
    for u in urls:
        slug = slugify(u.rstrip("/").split("/")[-1].replace(".aspx", ""))
        rel = f"irish_lights/pages/{slug}.html"
        target = RAW_DIR / rel
        if target.exists() and target.with_name(target.name + ".meta.json").exists():
            cached += 1
            continue
        # Ensure URL-safe encoding for parentheses/spaces if any
        safe_u = u.replace(" ", "%20")
        p, meta = fetch_cached(
            session,
            rel,
            safe_u,
            canonical_url=u,
            license_id=LICENSES["irish_lights"],
            delay_s=0.4,
            timeout=30,
        )
        if p is not None:
            fetched += 1
        else:
            failed.append({"url": u, "reason": meta.get("error")})
    return {"source": "irish_lights", "urls": len(urls), "fetched": fetched, "cached": cached, "failed": failed}


def fetch_nlb_wayback(session) -> dict[str, Any]:
    """Fetch Northern Lighthouse Board (Scotland & Isle of Man) pages via Wayback Machine."""
    idx_canonical = "https://www.nlb.org.uk/lighthouses/"
    idx_wb = "https://web.archive.org/web/20261006102542id_/https://www.nlb.org.uk/lighthouses/"
    idx_path, _ = fetch_cached(
        session,
        "nlb_wayback/index.html",
        idx_wb,
        canonical_url=idx_canonical,
        archive_url=idx_wb,
        license_id=LICENSES["nlb_wayback"],
        delay_s=0.6,
        timeout=35,
    )
    if not idx_path:
        return {"source": "nlb_wayback", "fetched": 0, "failed": ["index_failed"]}
    raw = idx_path.read_text(encoding="utf-8", errors="ignore")
    lh_urls = sorted(
        set(
            u if u.endswith("/") else u + "/"
            for u in re.findall(r'https://www\.nlb\.org\.uk/lighthouses/[a-z0-9-]+/?', raw, flags=re.I)
        )
    )
    snap_map_path = RAW_DIR / "nlb_wayback" / "wayback_snapshots.json"
    snap_map = json.loads(snap_map_path.read_text(encoding="utf-8")) if snap_map_path.exists() else {}

    fetched, cached, failed = 0, 0, []
    for canonical in lh_urls:
        slug = slugify(canonical.rstrip("/").split("/")[-1])
        rel = f"nlb_wayback/pages/{slug}.html"
        target = RAW_DIR / rel
        if target.exists() and target.with_name(target.name + ".meta.json").exists():
            cached += 1
            continue
        if canonical in snap_map and snap_map[canonical].get("archive_url"):
            wb_url = snap_map[canonical]["archive_url"]
        else:
            ts, wb_url = _wayback_lookup(session, canonical)
            snap_map[canonical] = {"timestamp": ts, "archive_url": wb_url}
            write_json_atomic(snap_map_path, snap_map)
        if not wb_url:
            failed.append({"url": canonical, "reason": "no_wayback_snapshot"})
            continue
        p, meta = fetch_cached(
            session,
            rel,
            wb_url,
            canonical_url=canonical,
            archive_url=wb_url,
            license_id=LICENSES["nlb_wayback"],
            delay_s=0.65,
            timeout=35,
            attempts=4,
        )
        if p is not None:
            fetched += 1
        else:
            failed.append({"url": canonical, "reason": meta.get("error")})
    return {"source": "nlb_wayback", "urls": len(lh_urls), "fetched": fetched, "cached": cached, "failed": failed}


def fetch_maritime_nz(session) -> dict[str, Any]:
    """Fetch all official Maritime New Zealand lighthouse chronicles."""
    idx_url = "https://www.maritimenz.govt.nz/about-us/who-we-are/our-history-and-heritage/lighthouses-of-new-zealand/"
    idx_path, _ = fetch_cached(
        session,
        "maritime_nz/index.html",
        idx_url,
        canonical_url=idx_url,
        license_id=LICENSES["maritime_nz"],
        delay_s=0.4,
    )
    if not idx_path:
        return {"source": "maritime_nz", "fetched": 0, "failed": ["index_failed"]}
    raw = idx_path.read_text(encoding="utf-8", errors="ignore")
    hrefs = sorted(
        set(
            h
            for h in re.findall(
                r'href=["\'](/about-us/who-we-are/our-history-and-heritage/lighthouses-of-new-zealand/[^"\']+)["\']',
                raw,
            )
            if "history-of-new-zealand-lighthouses" not in h.lower() and not h.rstrip("/").endswith("lighthouses-of-new-zealand")
        )
    )
    urls = [urljoin("https://www.maritimenz.govt.nz", h) for h in hrefs]
    write_json_atomic(RAW_DIR / "maritime_nz" / "urls.json", urls)
    fetched, cached, failed = 0, 0, []
    for u in urls:
        slug = slugify(u.rstrip("/").split("/")[-1])
        rel = f"maritime_nz/pages/{slug}.html"
        target = RAW_DIR / rel
        if target.exists() and target.with_name(target.name + ".meta.json").exists():
            cached += 1
            continue
        p, meta = fetch_cached(
            session,
            rel,
            u,
            canonical_url=u,
            license_id=LICENSES["maritime_nz"],
            delay_s=0.45,
            timeout=30,
        )
        if p is not None:
            fetched += 1
        else:
            failed.append({"url": u, "reason": meta.get("error")})
    return {"source": "maritime_nz", "urls": len(urls), "fetched": fetched, "cached": cached, "failed": failed}


def fetch_vic_heritage_au(session) -> dict[str, Any]:
    """Fetch lighthouse heritage records from Victorian Heritage Database public REST API."""
    places: list[dict[str, Any]] = []
    page = 1
    while True:
        list_url = f"https://api.heritagecouncil.vic.gov.au/v1/places?kw=lighthouse&limit=25&page={page}"
        p, _ = fetch_cached(
            session,
            f"vic_heritage_au/list_p{page}.json",
            list_url,
            canonical_url=list_url,
            license_id=LICENSES["vic_heritage_au"],
            delay_s=0.4,
            expect_json=True,
        )
        if not p:
            break
        data = json.loads(p.read_text(encoding="utf-8"))
        batch = data.get("_embedded", {}).get("places", [])
        places.extend(batch)
        if page >= int(data.get("page_count", 1)):
            break
        page += 1

    # Filter to genuine lighthouse/lightstation places (exclude unrelated cottages/houses merely mentioning lighthouse)
    keep_ids: list[tuple[int, str]] = []
    for pl in places:
        nm = (pl.get("name") or "").strip()
        if re.search(r"\b(lighthouse|lightstation|light\s+station|light\s+house|leading\s+light)\b", nm, re.I):
            keep_ids.append((int(pl["id"]), nm))
    write_json_atomic(RAW_DIR / "vic_heritage_au" / "selected_places.json", keep_ids)

    fetched, cached, failed = 0, 0, []
    for pid, _nm in keep_ids:
        detail_url = f"https://api.heritagecouncil.vic.gov.au/v1/places/{pid}"
        rel = f"vic_heritage_au/places/place_{pid}.json"
        target = RAW_DIR / rel
        if target.exists() and target.with_name(target.name + ".meta.json").exists():
            cached += 1
            continue
        p, meta = fetch_cached(
            session,
            rel,
            detail_url,
            canonical_url=f"https://vhd.heritagecouncil.vic.gov.au/places/{pid}",
            license_id=LICENSES["vic_heritage_au"],
            delay_s=0.35,
            expect_json=True,
        )
        if p is not None:
            fetched += 1
        else:
            failed.append({"id": pid, "reason": meta.get("error")})
    return {
        "source": "vic_heritage_au",
        "search_hits": len(places),
        "selected": len(keep_ids),
        "fetched": fetched,
        "cached": cached,
        "failed": failed,
    }


def write_raw_manifest() -> dict[str, Any]:
    """Generate complete SHA-256 inventory of all raw files under data/raw/chronicles/."""
    files = []
    total_bytes = 0
    for meta_path in sorted(RAW_DIR.rglob("*.meta.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        raw_path = ROOT / meta["path"]
        if not raw_path.exists():
            continue
        sz = raw_path.stat().st_size
        total_bytes += sz
        files.append(
            {
                "path": meta["path"],
                "canonical_url": meta.get("canonical_url"),
                "archive_url": meta.get("archive_url"),
                "license": meta.get("license"),
                "bytes": sz,
                "sha256": meta.get("sha256") or sha256_file(raw_path),
                "fetched_utc": meta.get("fetched_utc"),
            }
        )
    manifest = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "total_files": len(files),
        "total_bytes": total_bytes,
        "total_mb": round(total_bytes / (1024 * 1024), 3),
        "dir_total_bytes_including_metadata": dir_size_bytes(RAW_DIR),
        "files": files,
    }
    PROC_DIR.mkdir(parents=True, exist_ok=True)
    write_json_atomic(PROC_DIR / "raw_manifest.json", manifest)
    return manifest


ALL_FETCHERS = {
    "uscg_historian_wayback": fetch_uscg_historian_wayback,
    "uscg_cg232_gutenberg": fetch_uscg_cg232,
    "nps_gov": fetch_nps_gov,
    "trinity_house": fetch_trinity_house,
    "irish_lights": fetch_irish_lights,
    "nlb_wayback": fetch_nlb_wayback,
    "maritime_nz": fetch_maritime_nz,
    "vic_heritage_au": fetch_vic_heritage_au,
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch official open lighthouse chronicles.")
    parser.add_argument(
        "--sources",
        nargs="+",
        default=["all"],
        choices=["all", *ALL_FETCHERS.keys()],
    )
    args = parser.parse_args()
    selected = list(ALL_FETCHERS.keys()) if "all" in args.sources else args.sources
    session = make_session()
    summary = []
    for name in selected:
        print(f"[fetch] starting {name}...", flush=True)
        res = ALL_FETCHERS[name](session)
        print(f"[fetch] done {name}: {res}", flush=True)
        summary.append(res)
    manifest = write_raw_manifest()
    write_json_atomic(RAW_DIR / "fetch_summary.json", {"summary": summary, "total_mb": manifest["total_mb"]})
    print(
        f"[fetch] ALL DONE: {manifest['total_files']} files, {manifest['total_mb']} MB "
        f"(dir total {round(manifest['dir_total_bytes_including_metadata'] / (1024 * 1024), 3)} MB)",
        flush=True,
    )


if __name__ == "__main__":
    main()
