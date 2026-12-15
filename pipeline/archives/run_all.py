"""End-to-end reproducible runner for the 19th-century primary archives pipeline.

Executes in order:
  1. Multi-repository cataloging & access/license compliance audit (`catalog.py`)
  2. Budget-guarded volume downloads (or local cache manifest refresh) with SHA-256 manifests (`download.py`)
  3. Page-by-page published OCR indexing & 120-page (>=100) genuine tabular pilot (`indexer.py`)
  4. Deterministic published-OCR structured extraction (zero VLM calls) (`extract_ocr.py`)
  5. Arithmetic subtotal validation, VLM routing & covariate availability audit (`validate.py`)
  6. Authoritative maritime gazetteer build & deterministic geocoding (`geocode.py`)

Use `--from-cache` for 100% offline local regeneration from cached files under `data/raw/archives/`
without network requests, without Modal calls, and without modifying `data/raw/` or pilot PNGs.
"""

from __future__ import annotations

import argparse
import json
from typing import Any

from pipeline.archives.catalog import refresh_processed_catalog_from_cache, run_catalog
from pipeline.archives.config import (
    PROCESSED_ARCHIVES_DIR,
    compute_archives_disk_usage,
    ensure_dirs,
    to_repo_relative,
    write_json,
)
from pipeline.archives.download import download_volumes, refresh_manifests_from_local_cache
from pipeline.archives.extract_ocr import run_extraction
from pipeline.archives.geocode import build_gazetteer, run_geocode_extracted
from pipeline.archives.indexer import (
    build_all_indices,
    refresh_pilot_manifest_preserving_images,
    select_and_render_pilot_100,
)
from pipeline.archives.validate import run_validation


def run_all(
    skip_catalog: bool = False,
    skip_download: bool = False,
    skip_gazetteer_build: bool = False,
    from_cache: bool = False,
    preserve_pilot_images: bool = False,
    pilot_pages: int = 120,
    dpi: int = 200,
) -> dict[str, Any]:
    ensure_dirs()
    results: dict[str, Any] = {"mode": "from_cache" if from_cache else "full"}

    if from_cache:
        preserve_pilot_images = True
        results["catalog"] = refresh_processed_catalog_from_cache()
        results["download"] = refresh_manifests_from_local_cache()
    else:
        if not skip_catalog:
            results["catalog"] = run_catalog()
        if not skip_download:
            results["download"] = download_volumes(max_priority=2)

    manifest = json.loads(
        (PROCESSED_ARCHIVES_DIR / "manifests" / "download_manifest.json").read_text(encoding="utf-8")
    )
    vol_map = {v["volume_id"]: v for v in manifest["volumes"] if v.get("pdf_path")}

    df_idx, _ = build_all_indices(from_cache=from_cache)
    results["index"] = {
        "volumes_indexed": int(df_idx["volume_id"].nunique()),
        "pages_indexed": int(len(df_idx)),
        "genuine_table_pages": int(df_idx["is_genuine_table"].sum()),
        "pages_with_totals": int(df_idx["has_subtotal_or_total_row"].sum()),
    }
    if preserve_pilot_images:
        results["pilot_100"] = refresh_pilot_manifest_preserving_images(df_idx)
    else:
        results["pilot_100"] = select_and_render_pilot_100(df_idx, vol_map, target_total=pilot_pages, dpi=dpi)

    results["extraction"] = run_extraction()
    results["validation"] = run_validation()

    if from_cache:
        if not skip_gazetteer_build:
            results["gazetteer"] = build_gazetteer(force_redownload=False, from_cache=True)
    elif not skip_gazetteer_build:
        results["gazetteer"] = build_gazetteer(force_redownload=False)
    results["geocoding"] = run_geocode_extracted()
    results["disk_usage"] = compute_archives_disk_usage()

    summary_path = PROCESSED_ARCHIVES_DIR / "manifests" / "pipeline_run_summary.json"
    results["summary_path"] = to_repo_relative(summary_path)
    results["summary_sha256"] = write_json(summary_path, results)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Run full reproducible 19th-century primary archives pipeline.")
    parser.add_argument("--from-cache", action="store_true", help="100% offline local regeneration from cached raw files (zero network, zero writes to data/raw/, preserves pilot PNGs).")
    parser.add_argument("--preserve-pilot-images", action="store_true", help="Refresh pilot_100_manifest metadata without modifying PNGs in data/raw/archives/pages_pilot_100/.")
    parser.add_argument("--skip-catalog", action="store_true")
    parser.add_argument("--skip-download", action="store_true")
    parser.add_argument("--skip-gazetteer-build", action="store_true")
    parser.add_argument("--pilot-pages", type=int, default=120)
    parser.add_argument("--dpi", type=int, default=200)
    args = parser.parse_args()
    out = run_all(
        skip_catalog=args.skip_catalog,
        skip_download=args.skip_download,
        skip_gazetteer_build=args.skip_gazetteer_build,
        from_cache=args.from_cache,
        preserve_pilot_images=args.preserve_pilot_images,
        pilot_pages=args.pilot_pages,
        dpi=args.dpi,
    )
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
