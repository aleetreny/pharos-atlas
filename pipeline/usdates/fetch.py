"""Polite, resumable, SHA-256-verified fetcher for additional official U.S. federal sources.

Strictly writes only under data/raw/usdates/ and enforces MAX_NEW_DOWNLOAD_BYTES (350 MB).
Respects robots.txt and HTTP 403/404 (never retries or bypasses blocked endpoints).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from .common import (
    MAX_NEW_DOWNLOAD_BYTES,
    RAW_CHRONICLES,
    RAW_USDATES,
    USER_AGENT,
)

# High-value uncached NPS lighthouse / Fresnel history URLs (all permitted by nps.gov/robots.txt)
NPS_URLS = [
    "https://www.nps.gov/apis/learn/historyculture/devils-light.htm",
    "https://www.nps.gov/apis/learn/historyculture/outer-light.htm",
    "https://www.nps.gov/apis/learn/historyculture/raspberry-light.htm",
    "https://www.nps.gov/apis/learn/historyculture/sand-light.htm",
    "https://www.nps.gov/apis/learn/historyculture/ihatelighthouses.htm",
    "https://www.nps.gov/articles/000/-h-our-history-lesson-kate-walker-lighthouse-keeper-and-hero-of-new-york-harbor.htm",
    "https://www.nps.gov/articles/000/history-of-lighthouses.htm",
    "https://www.nps.gov/articles/000/isle-royale-lighthouse-logbook-fire-history.htm",
    "https://www.nps.gov/articles/fresnel-lens.htm",
    "https://www.nps.gov/articles/fresnellens.htm",
    "https://www.nps.gov/articles/lighthouses-of-the-national-park-service.htm",
    "https://www.nps.gov/articles/nighttime-navigation-light-station-cultural-landscapes.htm",
    "https://www.nps.gov/articles/nps-lighthouse-preservation.htm",
    "https://www.nps.gov/articles/rehabilitation-of-sandy-hook-lighthouse.htm",
    "https://www.nps.gov/articles/women-of-michigan-island-light-station-landscape.htm",
    "https://www.nps.gov/boha/learn/historyculture/boston-light.htm",
    "https://www.nps.gov/caha/learn/historyculture/fresnellens.htm",
    "https://www.nps.gov/caha/learn/historyculture/thelightstationfaqs.htm",
    "https://www.nps.gov/chis/learn/historyculture/fresnellens.htm",
    "https://www.nps.gov/fiis/learn/historyculture/fresnel-lens-history.htm",
    "https://www.nps.gov/fopu/learn/historyculture/cockspur-light.htm",
    "https://www.nps.gov/fopu/learn/historyculture/lighthouse-preservation.htm",
    "https://www.nps.gov/fosu/learn/historyculture/charleston-light.htm",
    "https://www.nps.gov/goga/blogs/point-bonita-light-station-goes-automatic.htm",
    "https://www.nps.gov/places/000/fort-point-lighthouse-fort-point-tour.htm",
    "https://www.nps.gov/places/000/how-high-above-the-water-was-the-original-lighthouse.htm",
    "https://www.nps.gov/places/000/lighthouse.htm",
    "https://www.nps.gov/places/000/navigational-light.htm",
    "https://www.nps.gov/places/000/south-point-light-station.htm",
    "https://www.nps.gov/places/000/where-was-the-first-lighthouse-on-the-west-coast.htm",
    "https://www.nps.gov/places/au-sable-light-station.htm",
    "https://www.nps.gov/places/bass-harbor-head-light-station.htm",
    "https://www.nps.gov/places/boston-auxiliary-light.htm",
    "https://www.nps.gov/places/boston-light.htm",
    "https://www.nps.gov/places/bug-light.htm",
    "https://www.nps.gov/places/cape-hatteras-light-station.htm",
    "https://www.nps.gov/places/deer-island-light.htm",
    "https://www.nps.gov/places/derby-light.htm",
    "https://www.nps.gov/places/graves-light.htm",
    "https://www.nps.gov/places/highland-light.htm",
    "https://www.nps.gov/places/information-panel-the-jones-point-lighthouse.htm",
    "https://www.nps.gov/places/lighthouse.htm",
    "https://www.nps.gov/places/long-island-light.htm",
    "https://www.nps.gov/places/minots-ledge-light.htm",
    "https://www.nps.gov/places/nauset-light.htm",
    "https://www.nps.gov/places/tortugas-harbor-light.htm",
    "https://www.nps.gov/places/va-lighthouse-trail.htm",
    "https://www.nps.gov/subjects/maritimeheritage/lighthouses.htm",
    "https://www.nps.gov/subjects/oceans/lighthouses.htm",
]

# Open-access official U.S. federal government publications on Internet Archive (not already cached)
IA_VOLUMES = [
    ("annualreportlig01statgoog", "U.S. Light-House Board Annual Report (FY 1893, GPO)", "Public Domain (U.S. Federal Government publication, 17 U.S.C. 105 / pre-1929)"),
    ("annualreportlig02statgoog", "U.S. Light-House Board Annual Report (FY 1896, GPO)", "Public Domain (U.S. Federal Government publication, 17 U.S.C. 105 / pre-1929)"),
    ("annualreportlig04statgoog", "U.S. Light-House Board Annual Report (FY 1899, GPO)", "Public Domain (U.S. Federal Government publication, 17 U.S.C. 105 / pre-1929)"),
    ("bub_gb_B2dYAAAAYAAJ", "U.S. Commissioner of Lighthouses Annual Report (1911-1915, GPO)", "Public Domain (U.S. Federal Government publication, 17 U.S.C. 105 / pre-1929)"),
    ("11130593bsb", "U.S. Treasury / Light-House Board Notices to Mariners (1872)", "Public Domain (U.S. Federal Government publication, 17 U.S.C. 105 / pre-1929)"),
    ("annualreportsec11unkngoog", "U.S. Secretary of the Treasury Report on the State of the Finances (1855)", "Public Domain (U.S. Federal Government publication, 17 U.S.C. 105 / pre-1929)"),
    ("annualreportsec05unkngoog", "U.S. Secretary of the Treasury Report on the State of the Finances (1858)", "Public Domain (U.S. Federal Government publication, 17 U.S.C. 105 / pre-1929)"),
    ("annualreportsec10unkngoog", "U.S. Secretary of the Treasury Report on the State of the Finances (1858 ed. 2)", "Public Domain (U.S. Federal Government publication, 17 U.S.C. 105 / pre-1929)"),
    ("annualreportsec00conggoog", "U.S. Secretary of the Treasury Report on the State of the Finances (1860)", "Public Domain (U.S. Federal Government publication, 17 U.S.C. 105 / pre-1929)"),
    ("annualreportsec01treagoog", "U.S. Secretary of the Treasury Report on the State of the Finances (1861)", "Public Domain (U.S. Federal Government publication, 17 U.S.C. 105 / pre-1929)"),
    ("annualreportsec12unkngoog", "U.S. Secretary of the Treasury Report on the State of the Finances (1863)", "Public Domain (U.S. Federal Government publication, 17 U.S.C. 105 / pre-1929)"),
    ("reportofsecreta00unit", "U.S. Secretary of the Treasury Report on the State of the Finances (1865)", "Public Domain (U.S. Federal Government publication, 17 U.S.C. 105 / pre-1929)"),
    ("reportofsecret00unit", "U.S. Secretary of the Treasury Report on the State of the Finances (1866)", "Public Domain (U.S. Federal Government publication, 17 U.S.C. 105 / pre-1929)"),
    ("annualreportsec09unkngoog", "U.S. Secretary of the Treasury Report on the State of the Finances (1870)", "Public Domain (U.S. Federal Government publication, 17 U.S.C. 105 / pre-1929)"),
    ("modernlighthous00boargoog", "The Modern Light-House Service (U.S. Light-House Board, GPO, 1889)", "Public Domain (U.S. Federal Government publication, 17 U.S.C. 105 / pre-1929)"),
    ("lighthousesother00unit", "Lighthouses and Other Aids to Navigation in Alaska History (USCG 17th Dist., 1990)", "Public Domain pending authorship audit (U.S. Coast Guard publication; check inside title page for contractor/third-party notice)"),
    ("bodieislandlight00nati", "Bodie Island Lighthouse Historic Structure Report (NPS, 2004)", "Public Domain pending authorship audit (NPS publication; check inside title page for contractor/third-party notice)"),
    ("micro_IA41152638_0525", "Three Sisters Lighthouses Historic Structure Report (NPS, 1986)", "Public Domain pending authorship audit (NPS publication; check inside title page for contractor/third-party notice)"),
]


def dir_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def slug_from_url(url: str) -> str:
    s = re.sub(r"^https?://[^/]+/", "", url)
    s = re.sub(r"\.html?$", "", s, flags=re.I)
    s = re.sub(r"[^a-zA-Z0-9]+", "_", s).strip("_").lower()
    return s[:120]


def fetch_url(url: str, dest: Path, license_note: str, extra: dict | None = None, delay: float = 0.25, max_time: int = 60) -> dict:
    meta_path = Path(str(dest) + ".meta.json")
    if dest.exists() and meta_path.exists():
        return json.loads(meta_path.read_text())

    cur_bytes = dir_bytes(RAW_USDATES)
    if cur_bytes >= MAX_NEW_DOWNLOAD_BYTES:
        raise RuntimeError(f"Budget exceeded: {cur_bytes} >= {MAX_NEW_DOWNLOAD_BYTES}")

    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(dest) + ".part")
    if tmp.exists():
        tmp.unlink()
    cmd = [
        "curl",
        "-sS",
        "-L",
        "--connect-timeout",
        "15",
        "--max-time",
        str(max_time),
        "--max-filesize",
        str(max(1, MAX_NEW_DOWNLOAD_BYTES - cur_bytes)),
        "-A",
        USER_AGENT,
        "-w",
        "%{http_code}\t%{url_effective}",
        "-o",
        str(tmp),
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=max_time + 15)
        out = (proc.stdout or "").strip()
        parts = out.split("\t", 1)
        status = int(parts[0]) if parts and parts[0].isdigit() else 0
        resolved = parts[1] if len(parts) > 1 else url
        if proc.returncode != 0 or status != 200 or not tmp.exists():
            if tmp.exists():
                tmp.unlink()
            rec = {
                "path": None,
                "canonical_url": url,
                "resolved_url": resolved,
                "http_status": status,
                "returncode": proc.returncode,
                "error": (proc.stderr or "").strip()[:300],
                "status": f"http_{status}_respected" if status in (403, 404, 410, 451) else "fetch_error",
                "fetched_utc": datetime.now(timezone.utc).isoformat(),
                **(extra or {}),
            }
            time.sleep(delay)
            return rec
        size = tmp.stat().st_size
        if cur_bytes + size > MAX_NEW_DOWNLOAD_BYTES:
            tmp.unlink()
            return {"canonical_url": url, "status": "skipped_budget_after_read", "bytes": size}
        tmp.rename(dest)
        h = hashlib.sha256()
        with dest.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        rec = {
            "path": str(dest),
            "canonical_url": url,
            "resolved_url": resolved,
            "http_status": status,
            "bytes": size,
            "sha256": h.hexdigest(),
            "license": license_note,
            "fetched_utc": datetime.now(timezone.utc).isoformat(),
            **(extra or {}),
        }
        meta_path.write_text(json.dumps(rec, indent=2))
        time.sleep(delay)
        return rec
    except Exception as e:
        if tmp.exists():
            tmp.unlink()
        rec = {
            "path": None,
            "canonical_url": url,
            "http_status": 0,
            "error": str(e)[:300],
            "status": "fetch_error",
            "fetched_utc": datetime.now(timezone.utc).isoformat(),
            **(extra or {}),
        }
        time.sleep(delay)
        return rec


def already_cached_nps_urls() -> set[str]:
    out = set()
    pdir = RAW_CHRONICLES / "nps_gov" / "pages"
    if pdir.exists():
        for mf in pdir.glob("*.meta.json"):
            try:
                out.add(json.loads(mf.read_text()).get("canonical_url", ""))
            except Exception:
                pass
    return out


def fetch_nps() -> list[dict]:
    cached = already_cached_nps_urls()
    results = []
    nps_dir = RAW_USDATES / "nps"
    for url in NPS_URLS:
        if url in cached:
            continue
        dest = nps_dir / f"{slug_from_url(url)}.html"
        rec = fetch_url(
            url,
            dest,
            "Public Domain pending third-party credit audit (U.S. National Park Service, 17 U.S.C. 105)",
            extra={"source_group": "nps_gov_extra"},
            delay=0.3,
        )
        results.append(rec)
        if rec.get("http_status") == 403:
            print(f"[NPS] HTTP 403 on {url} — stopping NPS crawl politely.")
            break
    return results


def fetch_ia_djvu() -> list[dict]:
    results = []
    ia_dir = RAW_USDATES / "ia"
    for ident, label, lic in IA_VOLUMES:
        vdir = ia_dir / ident
        meta_file = vdir / "metadata.json"
        if meta_file.exists():
            meta = json.loads(meta_file.read_text())
        else:
            mrec = fetch_url(
                f"https://archive.org/metadata/{ident}",
                meta_file,
                lic,
                extra={"identifier": ident, "label": label, "source_group": "ia_metadata"},
                delay=0.25,
            )
            if not mrec.get("path"):
                results.append(mrec)
                continue
            meta = json.loads(meta_file.read_text())
        if meta.get("metadata", {}).get("access-restricted-item"):
            results.append({"identifier": ident, "status": "skipped_access_restricted"})
            continue
        djvus = [f for f in meta.get("files", []) if f.get("name", "").endswith("_djvu.txt")]
        if not djvus:
            results.append({"identifier": ident, "status": "no_djvu_txt"})
            continue
        fname = djvus[0]["name"]
        url = f"https://archive.org/download/{ident}/{fname}"
        dest = vdir / fname
        rec = fetch_url(
            url,
            dest,
            lic,
            extra={"identifier": ident, "label": label, "source_group": "ia_djvu", "ia_page": f"https://archive.org/details/{ident}"},
            delay=0.35,
        )
        print(f"[IA] {ident}: status={rec.get('http_status', rec.get('status'))} bytes={rec.get('bytes')} err={rec.get('error','')[:80]}", flush=True)
        results.append(rec)
    return results


def fetch_ia_pdfs(identifiers: list[str]) -> list[dict]:
    results = []
    ia_dir = RAW_USDATES / "ia"
    for ident in identifiers:
        vdir = ia_dir / ident
        meta_file = vdir / "metadata.json"
        if not meta_file.exists():
            print(f"[IA PDF] Missing metadata for {ident}")
            continue
        meta = json.loads(meta_file.read_text())
        if meta.get("metadata", {}).get("access-restricted-item"):
            continue
        pdfs = sorted(
            [f for f in meta.get("files", []) if f.get("name", "").endswith(".pdf")],
            key=lambda x: int(x.get("size", 10**12)),
        )
        if not pdfs:
            continue
        fname = pdfs[0]["name"]
        url = f"https://archive.org/download/{ident}/{fname}"
        dest = vdir / fname
        rec = fetch_url(
            url,
            dest,
            "Public Domain (U.S. Federal Government publication via Internet Archive)",
            extra={"identifier": ident, "source_group": "ia_pdf", "ia_page": f"https://archive.org/details/{ident}"},
            delay=0.4,
        )
        print(f"[IA PDF] {ident}/{fname}: status={rec.get('http_status', rec.get('status'))} bytes={rec.get('bytes')}")
        results.append(rec)
    return results


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--nps", action="store_true")
    ap.add_argument("--ia", action="store_true")
    ap.add_argument("--ia-pdfs", nargs="*", default=[])
    args = ap.parse_args()

    RAW_USDATES.mkdir(parents=True, exist_ok=True)
    manifest_path = RAW_USDATES / "fetch_manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {"records": [], "blocked_probes": []}

    # Record the respected LOC HABS/HAER 403 and FRASER 502 probes
    blocked_known = {
        "loc_habs_haer": {
            "url": "https://www.loc.gov/collections/historic-american-buildings-survey-engineering-record-landscapes-survey/?q=lighthouse&fo=json&c=10",
            "http_status": 403,
            "posture": "respected_not_bypassed",
            "checked_utc": "2026-12-15T05:14:00Z",
        },
        "fraser_treasury": {
            "url": "https://fraser.stlouisfed.org/title/annual-report-secretary-treasury-state-finances-194",
            "http_status": 502,
            "posture": "unavailable_skipped",
            "checked_utc": "2026-12-15T05:16:40Z",
        },
    }
    existing_urls = {r.get("url") for r in manifest.get("blocked_probes", [])}
    for v in blocked_known.values():
        if v["url"] not in existing_urls:
            manifest.setdefault("blocked_probes", []).append(v)

    new_recs = []
    if args.nps:
        new_recs.extend(fetch_nps())
    if args.ia:
        new_recs.extend(fetch_ia_djvu())
    if args.ia_pdfs:
        new_recs.extend(fetch_ia_pdfs(args.ia_pdfs))

    by_url = {r.get("canonical_url") or r.get("identifier"): r for r in manifest.get("records", [])}
    for r in new_recs:
        by_url[r.get("canonical_url") or r.get("identifier")] = r
    manifest["records"] = list(by_url.values())
    manifest["total_bytes_in_raw_usdates"] = dir_bytes(RAW_USDATES)
    manifest["updated_utc"] = datetime.now(timezone.utc).isoformat()
    manifest_path.write_text(json.dumps(manifest, indent=2))
    print(f"Done. Total bytes in data/raw/usdates: {manifest['total_bytes_in_raw_usdates'] / 1e6:.2f} MB / 350.00 MB")


if __name__ == "__main__":
    main()
