"""Reproducible, polite, budget-guarded downloader for 19th-century primary archives.

Downloads verified public-domain / CC-BY PDFs and published OCR artifacts (djvu.xml,
djvu.txt, chocr/hocr, page_numbers.json, scandata.xml) into data/raw/archives/volumes/,
validates file headers (rejecting HTML error responses), enforces the configurable local
disk-usage guard (default 6 GiB / 5.6 GiB safety margin), and writes SHA-256 download manifests.
Also supports `--from-cache` to refresh processed manifests purely from local raw files
with zero network calls and zero modifications to `data/raw/`.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from pipeline.archives.catalog import CURATED_VOLUMES
from pipeline.archives.config import (
    PROCESSED_ARCHIVES_DIR,
    RAW_ARCHIVES_DIR,
    assert_within_budget,
    build_session,
    compute_archives_disk_usage,
    ensure_dirs,
    find_poppler_bin,
    polite_sleep,
    resolve_repo_path,
    sha256_file,
    to_repo_relative,
    write_json,
)


def _download_stream(
    session,
    url: str,
    dest: Path,
    expected_bytes: int | None = None,
    expect_pdf: bool = False,
    timeout: tuple[int, int] = (15, 45),
    max_stream_attempts: int = 3,
) -> dict[str, Any]:
    """Stream-download a single file with resume-skip, header check, and disk-budget guard."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        if expected_bytes is None or expected_bytes == 0 or abs(dest.stat().st_size - expected_bytes) <= max(1024, int(expected_bytes * 0.02)):
            if not expect_pdf or dest.read_bytes()[:5] == b"%PDF-":
                return {
                    "status": "cached",
                    "local_path": to_repo_relative(dest),
                    "size_bytes": dest.stat().st_size,
                    "sha256": sha256_file(dest),
                }

    if expected_bytes and expected_bytes > 0:
        assert_within_budget(expected_bytes)
    else:
        assert_within_budget(100 * 1024 * 1024)

    tmp = dest.with_suffix(dest.suffix + ".part")
    last_err: Exception | None = None
    for attempt in range(1, max_stream_attempts + 1):
        if tmp.exists():
            tmp.unlink()
        try:
            with session.get(url, stream=True, timeout=timeout, allow_redirects=True) as resp:
                if resp.status_code != 200:
                    return {
                        "status": f"http_{resp.status_code}",
                        "local_path": None,
                        "size_bytes": 0,
                        "sha256": None,
                    }
                content_len = resp.headers.get("Content-Length")
                if content_len and content_len.isdigit():
                    assert_within_budget(int(content_len))

                first_chunk = True
                written = 0
                with tmp.open("wb") as fh:
                    for chunk in resp.iter_content(chunk_size=256 * 1024):
                        if not chunk:
                            continue
                        if first_chunk:
                            first_chunk = False
                            if expect_pdf and not chunk.lstrip()[:5].startswith(b"%PDF-"):
                                tmp.unlink(missing_ok=True)
                                return {
                                    "status": "invalid_not_pdf",
                                    "local_path": None,
                                    "size_bytes": 0,
                                    "sha256": None,
                                }
                        written += len(chunk)
                        if written % (16 * 1024 * 1024) < 256 * 1024:
                            assert_within_budget(0)
                        fh.write(chunk)
            tmp.replace(dest)
            return {
                "status": "downloaded",
                "local_path": to_repo_relative(dest),
                "size_bytes": dest.stat().st_size,
                "sha256": sha256_file(dest),
            }
        except RuntimeError:
            tmp.unlink(missing_ok=True)
            raise
        except Exception as exc:
            tmp.unlink(missing_ok=True)
            last_err = exc
            if attempt < max_stream_attempts:
                polite_sleep(1.5 * attempt)

    raise last_err if last_err else RuntimeError("Download failed")


def _pdf_page_count(pdf_path: Path) -> int | None:
    """Return exact PDF page count via poppler pdfinfo."""
    try:
        out = subprocess.check_output(
            [find_poppler_bin("pdfinfo"), str(pdf_path)],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=30,
        )
        for line in out.splitlines():
            if line.lower().startswith("pages:"):
                val = line.split(":", 1)[1].strip()
                if val.isdigit():
                    return int(val)
    except Exception:
        return None
    return None


def download_volumes(
    max_priority: int = 2,
    only_ids: list[str] | None = None,
    include_large_hocr: bool = False,
) -> dict[str, Any]:
    """Download curated volumes (PDF + published OCR) under the 6 GB ceiling."""
    ensure_dirs()
    catalog_path = RAW_ARCHIVES_DIR / "catalogs" / "volume_catalog.json"
    if not catalog_path.exists():
        raise FileNotFoundError(f"Missing catalog at {catalog_path}. Run `python -m pipeline.archives.catalog` first.")

    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    selected = [
        v for v in catalog
        if v.get("priority", 2) <= max_priority
        and (only_ids is None or v["volume_id"] in only_ids)
    ]

    session = build_session(backoff_factor=1.2, total_retries=4)
    manifest_rows: list[dict[str, Any]] = []
    file_rows: list[dict[str, Any]] = []
    ts = datetime.now(timezone.utc).isoformat()

    for idx, vol in enumerate(selected, 1):
        vid = vol["volume_id"]
        vdir = RAW_ARCHIVES_DIR / "volumes" / vid
        vdir.mkdir(parents=True, exist_ok=True)
        print(f"[{idx}/{len(selected)}] {vid} ({vol['country']} · {vol['series']} · {vol['target_year']})", flush=True)

        # 1. Download PDF
        pdf_res: dict[str, Any] = {"status": "missing_url", "local_path": None, "size_bytes": 0, "sha256": None}
        if vol.get("pdf_url"):
            pdf_name = f"{vid}.pdf"
            pdf_dest = vdir / pdf_name
            try:
                pdf_res = _download_stream(
                    session,
                    vol["pdf_url"],
                    pdf_dest,
                    expected_bytes=vol.get("pdf_size_bytes") or None,
                    expect_pdf=True,
                    timeout=(15, 45),
                )
            except RuntimeError as budget_err:
                print(f"  STOPPING on disk budget guard: {budget_err}", flush=True)
                pdf_res = {"status": "budget_guard_stopped", "local_path": None, "size_bytes": 0, "sha256": None}
                break
            except Exception as exc:
                pdf_res = {"status": f"error_{type(exc).__name__}", "local_path": None, "size_bytes": 0, "sha256": None}
            polite_sleep(0.25)

        if pdf_res.get("local_path"):
            file_rows.append(
                {
                    "volume_id": vid,
                    "artifact_kind": "pdf",
                    "url": vol.get("pdf_url"),
                    "local_path": pdf_res["local_path"],
                    "size_bytes": pdf_res["size_bytes"],
                    "sha256": pdf_res["sha256"],
                    "status": pdf_res["status"],
                }
            )

        # 2. Download published OCR artifacts (prefer djvu_txt + compact djvu_xml or gzipped chocr/hocr + page_numbers + scandata)
        ocr_files = vol.get("ocr_files") or {}
        djvu_xml_meta = ocr_files.get("djvu_xml")
        djvu_xml_too_big = bool(djvu_xml_meta and int(djvu_xml_meta.get("size_bytes", 0) or 0) > 85 * 1024 * 1024)
        ocr_keys_to_get = ["djvu_txt", "page_numbers", "scandata"]
        if djvu_xml_meta and not djvu_xml_too_big:
            ocr_keys_to_get.append("djvu_xml")
        if include_large_hocr or (not djvu_xml_meta) or djvu_xml_too_big:
            ocr_keys_to_get.append("hocr")

        downloaded_ocr: dict[str, str] = {}
        ocr_total_bytes = 0
        for ok in ocr_keys_to_get:
            meta_f = ocr_files.get(ok)
            if not meta_f:
                continue
            est_size = int(meta_f.get("size_bytes", 0) or 0)
            if ok == "hocr" and est_size > 110 * 1024 * 1024 and ("djvu_txt" in ocr_files or "djvu_xml" in downloaded_ocr):
                continue
            dest = vdir / Path(meta_f["name"]).name
            try:
                ores = _download_stream(
                    session,
                    meta_f["url"],
                    dest,
                    expected_bytes=est_size or None,
                    expect_pdf=False,
                    timeout=(15, 45),
                )
            except RuntimeError as budget_err:
                print(f"  Budget guard during OCR {ok}: {budget_err}", flush=True)
                break
            except Exception as exc:
                ores = {"status": f"error_{type(exc).__name__}", "local_path": None, "size_bytes": 0, "sha256": None}

            if ores.get("local_path"):
                downloaded_ocr[ok] = ores["local_path"]
                ocr_total_bytes += ores["size_bytes"]
                file_rows.append(
                    {
                        "volume_id": vid,
                        "artifact_kind": f"ocr_{ok}",
                        "url": meta_f["url"],
                        "local_path": ores["local_path"],
                        "size_bytes": ores["size_bytes"],
                        "sha256": ores["sha256"],
                        "status": ores["status"],
                    }
                )
            polite_sleep(0.15)

        pdf_pages = _pdf_page_count(resolve_repo_path(pdf_res["local_path"])) if pdf_res.get("local_path") else None
        manifest_rows.append(
            {
                "volume_id": vid,
                "repository": vol["repository"],
                "series": vol["series"],
                "country": vol["country"],
                "pillar": vol["pillar"],
                "target_year": vol["target_year"],
                "priority": vol["priority"],
                "license_label": vol["license_label"],
                "duplicate_of": vol.get("duplicate_of"),
                "title": vol.get("title", ""),
                "item_url": vol.get("item_url", ""),
                "pdf_status": pdf_res["status"],
                "pdf_path": pdf_res["local_path"],
                "pdf_size_bytes": pdf_res["size_bytes"],
                "pdf_sha256": pdf_res["sha256"],
                "pdf_pages": pdf_pages,
                "ocr_djvu_txt_path": downloaded_ocr.get("djvu_txt"),
                "ocr_djvu_xml_path": downloaded_ocr.get("djvu_xml"),
                "ocr_hocr_path": downloaded_ocr.get("hocr"),
                "ocr_page_numbers_path": downloaded_ocr.get("page_numbers"),
                "ocr_scandata_path": downloaded_ocr.get("scandata"),
                "ocr_total_bytes": ocr_total_bytes,
                "downloaded_at_utc": ts,
            }
        )

    usage = compute_archives_disk_usage()
    man_dir = PROCESSED_ARCHIVES_DIR / "manifests"
    vol_manifest_json = man_dir / "download_manifest.json"
    vol_manifest_pq = man_dir / "download_manifest.parquet"
    files_manifest_pq = man_dir / "downloaded_files_sha256.parquet"

    vol_sha = write_json(vol_manifest_json, {"disk_usage": usage, "volumes": manifest_rows})
    pd.DataFrame(manifest_rows).to_parquet(vol_manifest_pq, index=False)
    pd.DataFrame(file_rows).to_parquet(files_manifest_pq, index=False)

    return {
        "volumes_attempted": len(selected),
        "volumes_with_pdf": sum(1 for r in manifest_rows if r["pdf_path"]),
        "volumes_with_published_ocr": sum(1 for r in manifest_rows if r["ocr_djvu_xml_path"] or r["ocr_djvu_txt_path"] or r["ocr_hocr_path"]),
        "total_pdf_pages": sum(r["pdf_pages"] or 0 for r in manifest_rows),
        "disk_usage_gb": round(usage["total_bytes"] / 1e9, 3),
        "remaining_to_local_cap_gb": round(usage["remaining_to_hard_cap_bytes"] / 1e9, 3),
        "download_manifest_json": to_repo_relative(vol_manifest_json),
        "download_manifest_sha256": vol_sha,
        "downloaded_files_parquet": to_repo_relative(files_manifest_pq),
        "downloaded_files_count": len(file_rows),
    }


def _classify_local_artifact(filename: str, primary_pdf_name: str) -> str:
    low = filename.lower()
    if filename == primary_pdf_name:
        return "pdf"
    if low.endswith(".pdf"):
        return "pdf_supplementary"
    if low.endswith("_djvu.xml"):
        return "ocr_djvu_xml"
    if low.endswith("_djvu.txt"):
        return "ocr_djvu_txt"
    if low.endswith(("_hocr.html", "_chocr.html.gz")):
        return "ocr_hocr"
    if low.endswith("_page_numbers.json"):
        return "ocr_page_numbers"
    if low.endswith("_scandata.xml"):
        return "ocr_scandata"
    return "other_raw"


def refresh_manifests_from_local_cache() -> dict[str, Any]:
    """Rebuild processed download manifests purely from existing files under data/raw/archives/volumes/.

    Zero network requests, zero writes or deletions under data/raw/. Applies authoritative curated
    volume metadata (B1) and manifests every raw file on disk including supplementary PDFs (B13).
    """
    ensure_dirs()
    raw_cat_path = RAW_ARCHIVES_DIR / "catalogs" / "volume_catalog.json"
    cached_by_id: dict[str, dict[str, Any]] = {}
    if raw_cat_path.exists():
        for entry in json.loads(raw_cat_path.read_text(encoding="utf-8")):
            cached_by_id[entry["volume_id"]] = entry

    existing_man_path = PROCESSED_ARCHIVES_DIR / "manifests" / "download_manifest.json"
    existing_by_id: dict[str, dict[str, Any]] = {}
    if existing_man_path.exists():
        existing_payload = json.loads(existing_man_path.read_text(encoding="utf-8"))
        for entry in existing_payload.get("volumes", []):
            existing_by_id[entry["volume_id"]] = entry

    ts = datetime.now(timezone.utc).isoformat()
    manifest_rows: list[dict[str, Any]] = []
    file_rows: list[dict[str, Any]] = []

    for spec in CURATED_VOLUMES:
        vid = spec.volume_id
        vol = dict(cached_by_id.get(vid, {}))
        vol.update(asdict(spec))
        prev = existing_by_id.get(vid, {})

        vdir = RAW_ARCHIVES_DIR / "volumes" / vid
        primary_pdf_name = f"{vid}.pdf"
        primary_pdf_path = vdir / primary_pdf_name
        ocr_meta = vol.get("ocr_files") or {}

        pdf_rel: str | None = None
        pdf_size = 0
        pdf_sha: str | None = None
        pdf_status = "missing_local"
        pdf_pages: int | None = None
        ocr_paths: dict[str, str] = {}
        ocr_total_bytes = 0

        if vdir.exists():
            for fp in sorted(p for p in vdir.iterdir() if p.is_file()):
                kind = _classify_local_artifact(fp.name, primary_pdf_name)
                rel = to_repo_relative(fp)
                fsize = fp.stat().st_size
                fsha = sha256_file(fp)
                if kind == "pdf":
                    pdf_rel = rel
                    pdf_size = fsize
                    pdf_sha = fsha
                    pdf_status = "cached"
                    pdf_pages = prev.get("pdf_pages") if prev.get("pdf_sha256") == fsha and prev.get("pdf_pages") else _pdf_page_count(fp)
                    url = vol.get("pdf_url")
                elif kind.startswith("ocr_"):
                    ok = kind[len("ocr_"):]
                    ocr_paths[ok] = rel or str(fp)
                    ocr_total_bytes += fsize
                    url = (ocr_meta.get(ok) or {}).get("url")
                else:
                    url = None
                file_rows.append(
                    {
                        "volume_id": vid,
                        "artifact_kind": kind,
                        "url": url,
                        "local_path": rel,
                        "size_bytes": fsize,
                        "sha256": fsha,
                        "status": "cached_supplementary" if kind == "pdf_supplementary" else "cached",
                    }
                )

        manifest_rows.append(
            {
                "volume_id": vid,
                "repository": spec.repository,
                "series": spec.series,
                "country": spec.country,
                "pillar": spec.pillar,
                "target_year": spec.target_year,
                "priority": spec.priority,
                "license_label": spec.license_label,
                "duplicate_of": spec.duplicate_of,
                "title": vol.get("title", prev.get("title", "")),
                "item_url": vol.get("item_url", prev.get("item_url", "")),
                "pdf_status": pdf_status,
                "pdf_path": pdf_rel,
                "pdf_size_bytes": pdf_size,
                "pdf_sha256": pdf_sha,
                "pdf_pages": pdf_pages,
                "ocr_djvu_txt_path": ocr_paths.get("djvu_txt"),
                "ocr_djvu_xml_path": ocr_paths.get("djvu_xml"),
                "ocr_hocr_path": ocr_paths.get("hocr"),
                "ocr_page_numbers_path": ocr_paths.get("page_numbers"),
                "ocr_scandata_path": ocr_paths.get("scandata"),
                "ocr_total_bytes": ocr_total_bytes,
                "downloaded_at_utc": prev.get("downloaded_at_utc", ts),
                "manifest_refreshed_at_utc": ts,
            }
        )

    man_dir = PROCESSED_ARCHIVES_DIR / "manifests"
    vol_manifest_json = man_dir / "download_manifest.json"
    vol_manifest_pq = man_dir / "download_manifest.parquet"
    files_manifest_pq = man_dir / "downloaded_files_sha256.parquet"

    pd.DataFrame(manifest_rows).to_parquet(vol_manifest_pq, index=False)
    pd.DataFrame(file_rows).to_parquet(files_manifest_pq, index=False)
    usage = compute_archives_disk_usage()
    vol_sha = write_json(vol_manifest_json, {"disk_usage": usage, "volumes": manifest_rows})

    return {
        "mode": "from_cache",
        "volumes_manifested": len(manifest_rows),
        "volumes_with_pdf": sum(1 for r in manifest_rows if r["pdf_path"]),
        "volumes_with_published_ocr": sum(1 for r in manifest_rows if r["ocr_djvu_xml_path"] or r["ocr_djvu_txt_path"] or r["ocr_hocr_path"]),
        "duplicate_volumes": [r["volume_id"] for r in manifest_rows if r["duplicate_of"]],
        "total_pdf_pages": sum(r["pdf_pages"] or 0 for r in manifest_rows),
        "disk_usage_gb": round(usage["total_bytes"] / 1e9, 3),
        "remaining_to_local_cap_gb": round(usage["remaining_to_hard_cap_bytes"] / 1e9, 3),
        "download_manifest_json": to_repo_relative(vol_manifest_json),
        "download_manifest_sha256": vol_sha,
        "download_manifest_parquet_sha256": sha256_file(vol_manifest_pq),
        "downloaded_files_parquet": to_repo_relative(files_manifest_pq),
        "downloaded_files_parquet_sha256": sha256_file(files_manifest_pq),
        "downloaded_files_count": len(file_rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Download curated 19th-century primary archive volumes or refresh manifests from cache.")
    parser.add_argument("--max-priority", type=int, default=2, choices=(1, 2), help="Download priority <= N (1=core, 2=full corpus).")
    parser.add_argument("--only", nargs="*", default=None, help="Optional subset of volume_ids to download.")
    parser.add_argument("--include-large-hocr", action="store_true", help="Also download hOCR even when djvu.xml is present.")
    parser.add_argument("--from-cache", action="store_true", help="Offline mode: refresh processed manifests from local raw files with zero network calls or raw writes.")
    args = parser.parse_args()
    if args.from_cache:
        res = refresh_manifests_from_local_cache()
    else:
        res = download_volumes(
            max_priority=args.max_priority,
            only_ids=args.only,
            include_large_hocr=args.include_large_hocr,
        )
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
