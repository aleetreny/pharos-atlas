"""Cache-first, budget-capped downloader for Internet Archive inquiry volumes."""

from __future__ import annotations

import hashlib
import json
import os
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from .catalog import (
    MAX_TOTAL_DECIMAL_BYTES,
    PORTAL_ACCESS_AUDIT,
    SOURCES,
    USER_AGENT,
    SourceSpec,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = REPO_ROOT / "data" / "raw" / "inquiries"
VOL_DIR = RAW_DIR / "volumes"
ARCHIVES_VOL_DIR = REPO_ROOT / "data" / "raw" / "archives" / "volumes"
PROCESSED_DIR = REPO_ROOT / "data" / "processed" / "inquiries"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def existing_archive_ids() -> set[str]:
    if not ARCHIVES_VOL_DIR.exists():
        return set()
    return {p.name for p in ARCHIVES_VOL_DIR.iterdir() if p.is_dir()}


def _make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT})
    return s


def _download_stream(
    session: requests.Session, url: str, dest: Path, timeout: int = 45
) -> dict[str, Any]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        return {
            "path": str(dest.relative_to(REPO_ROOT)),
            "url": url,
            "bytes": dest.stat().st_size,
            "sha256": sha256_file(dest),
            "status": "cached",
        }
    tmp = dest.with_suffix(dest.suffix + ".part")
    r = session.get(url, stream=True, timeout=timeout)
    r.raise_for_status()
    h = hashlib.sha256()
    n = 0
    with tmp.open("wb") as fh:
        for chunk in r.iter_content(chunk_size=1 << 18):
            if chunk:
                fh.write(chunk)
                h.update(chunk)
                n += len(chunk)
    tmp.replace(dest)
    return {
        "path": str(dest.relative_to(REPO_ROOT)),
        "url": url,
        "bytes": n,
        "sha256": h.hexdigest(),
        "status": "downloaded",
        "http_status": r.status_code,
        "downloaded_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def fetch_one(spec: SourceSpec, existing_ids: set[str], from_cache: bool) -> dict[str, Any]:
    if spec.ia_identifier in existing_ids:
        raise RuntimeError(
            f"Refusing to duplicate already-downloaded archive volume: {spec.ia_identifier}"
        )

    vdir = VOL_DIR / spec.ia_identifier
    vdir.mkdir(parents=True, exist_ok=True)
    meta_path = vdir / "metadata.json"
    meta_url = f"https://archive.org/metadata/{spec.ia_identifier}"
    rec: dict[str, Any] = {
        **spec.to_dict(),
        "ia_details_url": f"https://archive.org/details/{spec.ia_identifier}",
        "metadata_url": meta_url,
        "files": [],
        "status": "ok",
        "error": None,
    }

    session = _make_session()
    try:
        if meta_path.exists() and meta_path.stat().st_size > 0:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            rec["files"].append(
                {
                    "role": "metadata_json",
                    "path": str(meta_path.relative_to(REPO_ROOT)),
                    "url": meta_url,
                    "bytes": meta_path.stat().st_size,
                    "sha256": sha256_file(meta_path),
                    "status": "cached",
                }
            )
        else:
            if from_cache:
                rec["status"] = "missing_in_cache"
                return rec
            rm = session.get(meta_url, timeout=20)
            rm.raise_for_status()
            raw_bytes = rm.content
            meta_path.write_bytes(raw_bytes)
            meta = json.loads(raw_bytes.decode("utf-8"))
            rec["files"].append(
                {
                    "role": "metadata_json",
                    "path": str(meta_path.relative_to(REPO_ROOT)),
                    "url": meta_url,
                    "bytes": len(raw_bytes),
                    "sha256": hashlib.sha256(raw_bytes).hexdigest(),
                    "status": "downloaded",
                    "http_status": rm.status_code,
                    "downloaded_utc": datetime.now(timezone.utc).strftime(
                        "%Y-%m-%dT%H:%M:%SZ"
                    ),
                }
            )

        md = meta.get("metadata", {})
        if md.get("access-restricted-item") in (True, "true", "True", "1", 1):
            rec["status"] = "skipped_access_restricted"
            return rec
        rec["ia_title_observed"] = md.get("title")
        rec["ia_date_observed"] = md.get("date")
        rec["ia_creator_observed"] = md.get("creator")
        rec["ia_copyright_status_observed"] = md.get("possible-copyright-status")
        rec["ia_identifier_access"] = md.get("identifier-access")

        files = meta.get("files", [])
        targets: list[tuple[str, dict[str, Any]]] = []
        txt_candidates = [f for f in files if f.get("name", "").endswith("_djvu.txt")]
        if txt_candidates:
            targets.append(("djvu_txt", txt_candidates[0]))
        if spec.want_djvu_xml:
            xml_candidates = [f for f in files if f.get("name", "").endswith("_djvu.xml")]
            if xml_candidates:
                targets.append(("djvu_xml", xml_candidates[0]))
        mxml_candidates = [f for f in files if f.get("name", "").endswith("_meta.xml")]
        if mxml_candidates:
            targets.append(("meta_xml", mxml_candidates[0]))

        for role, fobj in targets:
            fname = fobj["name"]
            url = f"https://archive.org/download/{spec.ia_identifier}/{urllib.parse.quote(fname)}"
            safe_name = f"{spec.ia_identifier}_{role}" + Path(fname).suffix
            dest = vdir / safe_name
            if from_cache and not (dest.exists() and dest.stat().st_size > 0):
                rec["files"].append(
                    {"role": role, "path": str(dest.relative_to(REPO_ROOT)), "url": url, "status": "missing_in_cache"}
                )
                continue
            info = _download_stream(session, url, dest, timeout=60)
            info["role"] = role
            info["ia_original_name"] = fname
            info["ia_reported_size"] = fobj.get("size")
            info["ia_reported_sha1"] = fobj.get("sha1")
            rec["files"].append(info)
    except Exception as exc:
        rec["status"] = "error"
        rec["error"] = f"{type(exc).__name__}: {exc}"
    return rec


def run_download(from_cache: bool = False, max_workers: int = 4) -> dict[str, Any]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    VOL_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    existing_ids = existing_archive_ids()
    overlap = [s.ia_identifier for s in SOURCES if s.ia_identifier in existing_ids]
    if overlap:
        raise RuntimeError(f"Duplicate IA identifiers with data/raw/archives/volumes: {overlap}")

    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = {pool.submit(fetch_one, s, existing_ids, from_cache): s for s in SOURCES}
        for fut in as_completed(futs):
            results.append(fut.result())

    order = {s.source_id: i for i, s in enumerate(SOURCES)}
    results.sort(key=lambda r: order[r["source_id"]])

    total_raw_bytes = dir_size_bytes(RAW_DIR)
    manifest = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "from_cache": from_cache,
        "budget_cap_bytes": MAX_TOTAL_DECIMAL_BYTES,
        "raw_total_bytes": total_raw_bytes,
        "archives_volumes_checked": len(existing_ids),
        "archives_overlap_count": 0,
        "volume_count": len(results),
        "volumes_ok": sum(1 for r in results if r["status"] == "ok"),
        "volumes": results,
    }
    (RAW_DIR / "raw_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (PROCESSED_DIR / "access_audit.json").write_text(
        json.dumps(
            {
                "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "portals": PORTAL_ACCESS_AUDIT,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    if total_raw_bytes > MAX_TOTAL_DECIMAL_BYTES:
        raise RuntimeError(f"Exceeded 450 MB budget: {total_raw_bytes} bytes")
    return manifest


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--from-cache", action="store_true")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    m = run_download(from_cache=args.from_cache, max_workers=args.workers)
    print(
        f"Downloaded/verified {m['volumes_ok']}/{m['volume_count']} volumes; "
        f"raw_total_bytes={m['raw_total_bytes']:,} ({m['raw_total_bytes']/1e6:.2f} MB)"
    )
    for v in m["volumes"]:
        if v["status"] != "ok":
            print(f"  WARN {v['source_id']}: {v['status']} {v['error']}")
