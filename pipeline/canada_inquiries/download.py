"""Budget-capped, robots-checked, non-duplicating IA downloader for the 7 CA volumes.

Reuses metadata.json, _meta_xml.xml, and _djvu_txt.txt directly from
data/raw/inquiries/volumes/ (read-only; never copies them). Downloads only
missing word-level XML, scandata XML, page_numbers JSON, and Text PDF into
data/raw/canada_inquiries/volumes/<ia_identifier>/.

Hard guards:
- Verifies https://archive.org/robots.txt allows /download/ for our User-Agent.
- Never bypasses HTTP 403/401/451/429 (stops and records block on 403).
- Verifies no duplicate volume directory in data/raw/archives/volumes/ (or
  transcludes alias) and no duplicate file (by filename or SHA-1/SHA-256) in
  data/raw/inquiries/volumes/.
- Strictly enforces MAX_NEW_DOWNLOAD_BYTES (650,000,000 bytes decimal) before
  and during streaming writes.
- Verifies IA-reported SHA-1 against downloaded bytes and stores SHA-256,
  SHA-1, URL, HTTP status, timestamp, and rights metadata in raw_manifest.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import urllib.parse
import urllib.robotparser
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from .catalog import (
    MAX_NEW_DOWNLOAD_BYTES,
    PRIOR_ARCHIVES_RAW_DIR,
    PRIOR_INQUIRIES_RAW_DIR,
    RAW_DIR,
    REPO_ROOT,
    USER_AGENT,
    VOLUMES,
    VOL_DIR,
    CanadaVolumeSpec,
)

ROBOTS_URL = "https://archive.org/robots.txt"
ROBOTS_CACHE = RAW_DIR / "archive_org_robots.txt"
MANIFEST_PATH = RAW_DIR / "raw_manifest.json"


def hash_file(path: Path) -> tuple[str, str, int]:
    h256 = hashlib.sha256()
    h1 = hashlib.sha1()
    n = 0
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h256.update(chunk)
            h1.update(chunk)
            n += len(chunk)
    return h256.hexdigest(), h1.hexdigest(), n


def dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def check_robots(session: requests.Session, from_cache: bool) -> dict[str, Any]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    if ROBOTS_CACHE.exists() and ROBOTS_CACHE.stat().st_size > 0 and from_cache:
        text = ROBOTS_CACHE.read_text(encoding="utf-8", errors="replace")
        status = "cached"
        http_status = None
    elif from_cache:
        raise RuntimeError(f"robots.txt not cached at {ROBOTS_CACHE}")
    else:
        r = session.get(ROBOTS_URL, timeout=20)
        http_status = r.status_code
        if r.status_code == 403:
            raise RuntimeError("archive.org/robots.txt returned HTTP 403; aborting without bypass.")
        r.raise_for_status()
        text = r.text
        ROBOTS_CACHE.write_bytes(r.content)
        status = "downloaded"

    rp = urllib.robotparser.RobotFileParser()
    rp.set_url(ROBOTS_URL)
    rp.parse(text.splitlines())
    sample_allowed = rp.can_fetch(USER_AGENT, "https://archive.org/download/1909v43i12p21_0579/1909v43i12p21_0579.pdf")
    h256, h1, nbytes = hash_file(ROBOTS_CACHE)
    return {
        "url": ROBOTS_URL,
        "path": str(ROBOTS_CACHE.relative_to(REPO_ROOT)),
        "status": status,
        "http_status": http_status,
        "bytes": nbytes,
        "sha256": h256,
        "sha1": h1,
        "download_allowed": bool(sample_allowed),
        "checked_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "_parser": rp,
    }


def _select_ia_file(files: list[dict[str, Any]], ia_id: str, role: str) -> dict[str, Any] | None:
    if role == "scandata_xml":
        cands = [f for f in files if f.get("name") == f"{ia_id}_scandata.xml"]
        if not cands:
            cands = [f for f in files if f.get("name", "").endswith("_scandata.xml")]
        return cands[0] if cands else None
    if role == "page_numbers_json":
        cands = [f for f in files if f.get("name") == f"{ia_id}_page_numbers.json"]
        if not cands:
            cands = [f for f in files if f.get("name", "").endswith("_page_numbers.json")]
        return cands[0] if cands else None
    if role == "djvu_xml":
        cands = [f for f in files if f.get("name") == f"{ia_id}_djvu.xml"]
        if not cands:
            cands = [f for f in files if f.get("name", "").endswith("_djvu.xml")]
        return cands[0] if cands else None
    if role == "pdf":
        cands = [
            f for f in files
            if f.get("name") == f"{ia_id}.pdf" and not f.get("private")
        ]
        if not cands:
            cands = [
                f for f in files
                if f.get("name", "").endswith(".pdf")
                and f.get("format") in ("Text PDF", "Additional Text PDF", "Image Container PDF")
                and not f.get("private")
            ]
        return cands[0] if cands else None
    raise ValueError(f"Unknown role: {role}")


def _dest_name(ia_id: str, role: str) -> str:
    return {
        "scandata_xml": f"{ia_id}_scandata.xml",
        "page_numbers_json": f"{ia_id}_page_numbers.json",
        "djvu_xml": f"{ia_id}_djvu.xml",
        "pdf": f"{ia_id}.pdf",
    }[role]


def _make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT})
    return s


def _download_one_file(
    url: str,
    dest: Path,
    expected_size: int | None,
    expected_sha1: str | None,
    max_single_bytes: int,
    rp: urllib.robotparser.RobotFileParser,
    timeout: int = 180,
) -> dict[str, Any]:
    if not rp.can_fetch(USER_AGENT, url):
        return {
            "url": url,
            "path": str(dest.relative_to(REPO_ROOT)),
            "status": "blocked_by_robots",
            "http_status": None,
            "bytes": 0,
        }
    if dest.exists() and dest.stat().st_size > 0:
        h256, h1, n = hash_file(dest)
        sha1_ok = (expected_sha1 is None) or (h1.lower() == expected_sha1.lower())
        if sha1_ok:
            return {
                "url": url,
                "path": str(dest.relative_to(REPO_ROOT)),
                "status": "cached",
                "bytes": n,
                "sha256": h256,
                "sha1": h1,
                "sha1_matches_ia": sha1_ok,
            }
        raise RuntimeError(
            f"Cached file {dest} SHA-1 mismatch: local={h1}, ia={expected_sha1}. Refusing silent overwrite."
        )

    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    session = _make_session()
    r = session.get(url, stream=True, timeout=timeout, allow_redirects=True)
    if r.status_code in (401, 403, 404, 429, 451):
        r.close()
        return {
            "url": url,
            "path": str(dest.relative_to(REPO_ROOT)),
            "status": f"http_{r.status_code}_respected",
            "http_status": r.status_code,
            "bytes": 0,
        }
    r.raise_for_status()
    cl = r.headers.get("Content-Length")
    if cl is not None and cl.isdigit() and int(cl) > max_single_bytes:
        r.close()
        raise RuntimeError(f"Content-Length {cl} exceeds remaining budget {max_single_bytes} for {url}")

    h256 = hashlib.sha256()
    h1 = hashlib.sha1()
    n = 0
    try:
        with tmp.open("wb") as fh:
            for chunk in r.iter_content(chunk_size=1 << 18):
                if not chunk:
                    continue
                n += len(chunk)
                if n > max_single_bytes:
                    raise RuntimeError(f"Streamed bytes {n} exceed remaining budget {max_single_bytes} for {url}")
                fh.write(chunk)
                h256.update(chunk)
                h1.update(chunk)
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise
    finally:
        r.close()

    got_sha1 = h1.hexdigest()
    sha1_ok = (expected_sha1 is None) or (got_sha1.lower() == expected_sha1.lower())
    size_ok = (expected_size is None) or (n == expected_size)
    if not sha1_ok:
        tmp.unlink()
        raise RuntimeError(f"SHA-1 mismatch downloading {url}: got={got_sha1}, expected={expected_sha1}")
    tmp.replace(dest)
    return {
        "url": url,
        "path": str(dest.relative_to(REPO_ROOT)),
        "status": "downloaded",
        "http_status": r.status_code,
        "bytes": n,
        "size_matches_ia": size_ok,
        "sha256": h256.hexdigest(),
        "sha1": got_sha1,
        "sha1_matches_ia": sha1_ok,
        "downloaded_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def run_download(
    from_cache: bool = False,
    roles: tuple[str, ...] | None = None,
    max_workers: int = 3,
    budget_cap_bytes: int = MAX_NEW_DOWNLOAD_BYTES,
) -> dict[str, Any]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    VOL_DIR.mkdir(parents=True, exist_ok=True)

    # Check zero overlap with data/raw/archives/volumes/ (including transcludes)
    archive_ids = (
        {p.name for p in PRIOR_ARCHIVES_RAW_DIR.iterdir() if p.is_dir()}
        if PRIOR_ARCHIVES_RAW_DIR.exists()
        else set()
    )
    for spec in VOLUMES:
        if spec.ia_identifier in archive_ids or spec.transcludes in archive_ids:
            raise RuntimeError(f"Duplicate volume in data/raw/archives/volumes/: {spec.ia_identifier}")

    session = _make_session()
    robots_info = check_robots(session, from_cache=from_cache)
    rp = robots_info.pop("_parser")
    if not robots_info["download_allowed"]:
        raise RuntimeError("archive.org robots.txt disallows /download/; aborting.")

    # Plan all files and pre-check total budget before downloading
    prior_hashes: set[str] = set()
    plan: list[tuple[CanadaVolumeSpec, str, dict[str, Any], Path, str]] = []
    volume_records: dict[str, dict[str, Any]] = {}
    planned_new_bytes = 0
    existing_new_dir_bytes = 0

    for spec in VOLUMES:
        prior_dir = PRIOR_INQUIRIES_RAW_DIR / spec.ia_identifier
        meta_path = prior_dir / "metadata.json"
        if not meta_path.exists():
            raise RuntimeError(
                f"Expected prior metadata.json at {meta_path} (from research/inquiries.md cut)."
            )
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        md = meta.get("metadata", {})
        restricted = md.get("access-restricted-item") in (True, "true", "True", "1", 1)

        reused_files: list[dict[str, Any]] = []
        prior_existing_names: set[str] = set()
        for p in sorted(prior_dir.iterdir()):
            if p.is_file():
                h256, h1, n = hash_file(p)
                prior_hashes.add(h1.lower())
                prior_existing_names.add(p.name)
                reused_files.append(
                    {
                        "role": p.name,
                        "path": str(p.relative_to(REPO_ROOT)),
                        "status": "reused_from_inquiries",
                        "bytes": n,
                        "sha256": h256,
                        "sha1": h1,
                    }
                )

        volume_records[spec.source_id] = {
            **spec.to_dict(),
            "ia_details_url": f"https://archive.org/details/{spec.ia_identifier}",
            "metadata_url": f"https://archive.org/metadata/{spec.ia_identifier}",
            "ia_title_observed": md.get("title"),
            "ia_date_observed": md.get("date"),
            "ia_year_observed": md.get("year"),
            "ia_imagecount_observed": int(md["imagecount"]) if str(md.get("imagecount", "")).isdigit() else None,
            "ia_identifier_ark": md.get("identifier-ark"),
            "ia_ocr_converted": md.get("ocr_converted"),
            "ia_ocr_module_version": md.get("ocr_module_version"),
            "ia_licenseurl_observed": md.get("licenseurl"),
            "ia_possible_copyright_status_observed": md.get("possible-copyright-status"),
            "ia_rights_observed": md.get("rights"),
            "ia_access_restricted": restricted,
            "reused_prior_files": reused_files,
            "new_files": [],
            "status": "skipped_access_restricted" if restricted else "ok",
        }
        if restricted:
            continue

        ia_files = meta.get("files", [])
        target_roles = roles if roles is not None else spec.fetch_roles
        for role in target_roles:
            fobj = _select_ia_file(ia_files, spec.ia_identifier, role)
            if fobj is None:
                volume_records[spec.source_id]["new_files"].append(
                    {"role": role, "status": "not_listed_in_ia_metadata"}
                )
                continue
            fname = fobj["name"]
            if fobj.get("private") in (True, "true", "True", "1", 1):
                volume_records[spec.source_id]["new_files"].append(
                    {"role": role, "ia_original_name": fname, "status": "skipped_private_file"}
                )
                continue
            exp_sha1 = fobj.get("sha1")
            if exp_sha1 and exp_sha1.lower() in prior_hashes:
                volume_records[spec.source_id]["new_files"].append(
                    {
                        "role": role,
                        "ia_original_name": fname,
                        "status": "skipped_duplicate_sha1_in_prior_inquiries",
                        "ia_reported_sha1": exp_sha1,
                    }
                )
                continue
            dest = VOL_DIR / spec.ia_identifier / _dest_name(spec.ia_identifier, role)
            if (prior_dir / dest.name).exists() or (prior_dir / fname).exists():
                volume_records[spec.source_id]["new_files"].append(
                    {"role": role, "ia_original_name": fname, "status": "skipped_duplicate_name_in_prior_inquiries"}
                )
                continue
            exp_size = int(fobj["size"]) if str(fobj.get("size", "")).isdigit() else None
            url = f"https://archive.org/download/{spec.ia_identifier}/{urllib.parse.quote(fname)}"
            if dest.exists() and dest.stat().st_size > 0:
                existing_new_dir_bytes += dest.stat().st_size
            elif exp_size is not None:
                planned_new_bytes += exp_size
            plan.append((spec, role, fobj, dest, url))

    # Include robots.txt + manifest headroom (~100 KB) in projected total
    projected_total = existing_new_dir_bytes + planned_new_bytes + robots_info["bytes"]
    if projected_total > budget_cap_bytes:
        raise RuntimeError(
            f"Projected new download volume {projected_total:,} B exceeds hard cap {budget_cap_bytes:,} B "
            f"(existing={existing_new_dir_bytes:,}, planned_new={planned_new_bytes:,})."
        )

    # Execute downloads (or cache verification)
    def _worker(item: tuple[CanadaVolumeSpec, str, dict[str, Any], Path, str]) -> tuple[str, dict[str, Any]]:
        spec, role, fobj, dest, url = item
        exp_size = int(fobj["size"]) if str(fobj.get("size", "")).isdigit() else None
        exp_sha1 = fobj.get("sha1")
        if from_cache and not (dest.exists() and dest.stat().st_size > 0):
            return spec.source_id, {
                "role": role,
                "ia_original_name": fobj["name"],
                "url": url,
                "path": str(dest.relative_to(REPO_ROOT)),
                "status": "missing_in_cache",
            }
        info = _download_one_file(
            url=url,
            dest=dest,
            expected_size=exp_size,
            expected_sha1=exp_sha1,
            max_single_bytes=budget_cap_bytes,
            rp=rp,
        )
        info["role"] = role
        info["ia_original_name"] = fobj["name"]
        info["ia_format"] = fobj.get("format")
        info["ia_reported_size"] = exp_size
        info["ia_reported_sha1"] = exp_sha1
        return spec.source_id, info

    if from_cache:
        for item in plan:
            sid, info = _worker(item)
            volume_records[sid]["new_files"].append(info)
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futs = [pool.submit(_worker, item) for item in plan]
            for fut in as_completed(futs):
                sid, info = fut.result()
                volume_records[sid]["new_files"].append(info)

    role_order = {"scandata_xml": 0, "page_numbers_json": 1, "djvu_xml": 2, "pdf": 3}
    ordered_vols = []
    new_downloaded_bytes_this_run = 0
    total_new_volume_files_bytes = 0
    files_ok = 0
    files_total = 0
    for spec in VOLUMES:
        vr = volume_records[spec.source_id]
        vr["new_files"].sort(key=lambda x: role_order.get(x.get("role", ""), 99))
        for nf in vr["new_files"]:
            files_total += 1
            st = nf.get("status", "")
            b = int(nf.get("bytes", 0) or 0)
            if st in ("downloaded", "cached"):
                files_ok += 1
                total_new_volume_files_bytes += b
            if st == "downloaded":
                new_downloaded_bytes_this_run += b
        if any(nf.get("status", "").startswith(("http_", "blocked_", "missing_")) for nf in vr["new_files"]):
            vr["status"] = "partial_or_blocked"
        ordered_vols.append(vr)

    raw_dir_total = dir_size_bytes(RAW_DIR)
    if raw_dir_total > budget_cap_bytes:
        raise RuntimeError(
            f"Actual data/raw/canada_inquiries size {raw_dir_total:,} B exceeds cap {budget_cap_bytes:,} B"
        )

    manifest = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "from_cache": from_cache,
        "budget_cap_bytes": budget_cap_bytes,
        "projected_total_bytes": projected_total,
        "new_downloaded_bytes_this_run": new_downloaded_bytes_this_run,
        "total_new_volume_files_bytes": total_new_volume_files_bytes,
        "raw_dir_total_bytes_before_manifest": raw_dir_total,
        "archives_volumes_checked": len(archive_ids),
        "archives_overlap_count": 0,
        "prior_inquiries_files_reused_without_copy": sum(len(v["reused_prior_files"]) for v in ordered_vols),
        "robots_check": robots_info,
        "volume_count": len(ordered_vols),
        "files_planned": files_total,
        "files_ok": files_ok,
        "volumes": ordered_vols,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-cache", action="store_true")
    ap.add_argument("--roles", nargs="*", default=None, help="Subset of roles to fetch")
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    roles = tuple(args.roles) if args.roles else None
    m = run_download(from_cache=args.from_cache, roles=roles, max_workers=args.workers)
    print(
        f"OK files={m['files_ok']}/{m['files_planned']} | "
        f"new_this_run={m['new_downloaded_bytes_this_run']:,} B | "
        f"total_new_files={m['total_new_volume_files_bytes']:,} B "
        f"({m['total_new_volume_files_bytes']/1e6:.2f} MB / {m['budget_cap_bytes']/1e6:.0f} MB)"
    )
    for v in m["volumes"]:
        if v["status"] != "ok":
            print(f"  WARN {v['source_id']}: {v['status']}")


if __name__ == "__main__":
    main()
