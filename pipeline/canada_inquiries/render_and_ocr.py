"""Render Wreck Commissioner appendix pages (+ title & DM summaries) and run Vision OCR.

All outputs are temporary working artifacts under _local/canada_inquiries/:
- _local/canada_inquiries/pages/<ia_id>/p<NNN>.jpg  (upright; rotated 90° CW if broadside)
- _local/canada_inquiries/vision_ocr/<ia_id>/p<NNN>.json  (line + word bboxes, normalized [0,1])
- _local/canada_inquiries/page_index.json  (exact mapping: source_id, pdf_page, printed_page,
  section_role, rotation_applied_deg, image_path, ocr_json_path, width, height, sha256)

Also saves an empirical IA _djvu.xml vs. Vision OCR readiness audit into
data/processed/canada_inquiries/page_inventory.csv during downstream build.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image

from .catalog import (
    LOCAL_DIR,
    PAGES_DIR,
    REPO_ROOT,
    VISION_DIR,
    VOL_DIR,
    VOLUME_BY_ID,
)

Image.MAX_IMAGE_PIXELS = None
VISION_BIN = LOCAL_DIR / "vision_ocr_bin"
SWIFT_SRC = Path(__file__).resolve().parent / "vision_ocr.swift"
PAGE_INDEX_PATH = LOCAL_DIR / "page_index.json"


@dataclass(frozen=True)
class PageRangeSpec:
    source_id: str
    section_role: str
    pdf_start: int  # 1-based inclusive
    pdf_end: int    # 1-based inclusive
    rotate_cw_deg: int = 0  # 0 or 90 (PIL rotate(-90))


# Verified visually & via _djvu.xml headers on 2026-12-15.
# Note: pdf_page is 1-based and equals scandata leafNum + 1 in all 7 volumes.
PAGE_SPECS: tuple[PageRangeSpec, ...] = (
    # --- 1909 (Sessional Paper 21, A. 1909, 41st report for 1907-08) ---
    PageRangeSpec("ca_marine_1909_p21", "title", 1, 1, 0),
    PageRangeSpec("ca_marine_1909_p21", "dm_summary", 42, 43, 0),
    PageRangeSpec("ca_marine_1909_p21", "appendix_cover_and_judgments", 215, 236, 0),

    # --- 1910 (Sessional Paper 21, A. 1910, 42nd report for 1908-09) ---
    PageRangeSpec("ca_marine_1910_p21", "title", 1, 1, 0),
    PageRangeSpec("ca_marine_1910_p21", "dm_summary", 44, 44, 0),
    PageRangeSpec("ca_marine_1910_p21", "appendix_cover_and_investigations", 216, 216, 0),

    # --- 1911 (Sessional Paper 21, A. 1911, 43rd report for 1909-10) ---
    PageRangeSpec("ca_marine_1911_p21", "title", 2, 2, 0),
    PageRangeSpec("ca_marine_1911_p21", "dm_summary", 46, 47, 0),
    PageRangeSpec("ca_marine_1911_p21", "appendix_cover", 218, 218, 0),
    PageRangeSpec("ca_marine_1911_p21", "appendix_investigations", 219, 221, 0),

    # --- 1912 (Sessional Paper 21, A. 1912, 44th report for 1910-11) ---
    PageRangeSpec("ca_marine_1912_p21", "title", 1, 1, 0),
    PageRangeSpec("ca_marine_1912_p21", "dm_summary", 50, 51, 0),
    PageRangeSpec("ca_marine_1912_p21", "appendix_cover", 212, 212, 0),
    PageRangeSpec("ca_marine_1912_p21", "appendix_investigations", 213, 214, 0),

    # --- 1913 (Sessional Paper 21, A. 1913, 45th report for 1911-12) ---
    PageRangeSpec("ca_marine_1913_p21", "title", 1, 2, 0),
    PageRangeSpec("ca_marine_1913_p21", "dm_summary", 31, 32, 0),
    PageRangeSpec("ca_marine_1913_p21", "appendix_cover", 195, 195, 0),
    PageRangeSpec("ca_marine_1913_p21", "appendix_rotated", 196, 222, 90),

    # --- 1914 (Sessional Paper 21, A. 1914, 46th report for 1912-13) ---
    PageRangeSpec("ca_marine_1914_p21", "title", 1, 1, 0),
    PageRangeSpec("ca_marine_1914_p21", "dm_summary", 33, 34, 0),
    PageRangeSpec("ca_marine_1914_p21", "appendix_cover", 190, 190, 0),
    PageRangeSpec("ca_marine_1914_p21", "appendix_investigations", 191, 195, 0),
    PageRangeSpec("ca_marine_1914_p21", "appendix_rotated", 196, 217, 90),

    # --- 1915 (Sessional Paper 21, A. 1915, 47th report for 1913-14) ---
    PageRangeSpec("ca_marine_1915_p21", "title", 1, 1, 0),
    PageRangeSpec("ca_marine_1915_p21", "dm_summary", 31, 32, 0),
    PageRangeSpec("ca_marine_1915_p21", "appendix_cover", 182, 182, 0),
    PageRangeSpec("ca_marine_1915_p21", "appendix_investigations", 183, 186, 0),
    PageRangeSpec("ca_marine_1915_p21", "appendix_rotated", 187, 208, 90),
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ensure_vision_binary() -> Path:
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    if not VISION_BIN.exists() or VISION_BIN.stat().st_mtime < SWIFT_SRC.stat().st_mtime:
        subprocess.run(
            ["swiftc", "-O", str(SWIFT_SRC), "-o", str(VISION_BIN)],
            check=True,
        )
    return VISION_BIN


def _render_single_page(
    pdf_path: Path, pdf_page: int, out_jpg: Path, rotate_cw_deg: int, scale_to: int
) -> tuple[int, int]:
    if out_jpg.exists() and out_jpg.stat().st_size > 0:
        with Image.open(out_jpg) as im:
            return im.size
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    prefix = out_jpg.parent / f".tmp_p{pdf_page:03d}"
    subprocess.run(
        [
            "pdftoppm",
            "-jpeg",
            "-jpegopt",
            "quality=92",
            "-scale-to",
            str(scale_to),
            "-f",
            str(pdf_page),
            "-l",
            str(pdf_page),
            str(pdf_path),
            str(prefix),
        ],
        check=True,
    )
    matches = sorted(out_jpg.parent.glob(f".tmp_p{pdf_page:03d}-*.jpg"))
    if not matches:
        raise RuntimeError(f"pdftoppm produced no output for {pdf_path} page {pdf_page}")
    tmp_file = matches[0]
    with Image.open(tmp_file) as im:
        im.load()
        if rotate_cw_deg == 90:
            im = im.rotate(-90, expand=True)
        elif rotate_cw_deg == 180:
            im = im.rotate(180, expand=True)
        elif rotate_cw_deg == 270:
            im = im.rotate(90, expand=True)
        w, h = im.size
        im.save(out_jpg, format="JPEG", quality=92)
    for m in matches:
        m.unlink(missing_ok=True)
    return w, h


def _load_printed_page_map(ia_id: str) -> dict[int, str]:
    pn_path = VOL_DIR / ia_id / f"{ia_id}_page_numbers.json"
    if not pn_path.exists():
        return {}
    data = json.loads(pn_path.read_text(encoding="utf-8"))
    out: dict[int, str] = {}
    for p in data.get("pages", []):
        ln = p.get("leafNum")
        num = str(p.get("pageNumber", "")).strip()
        if ln is not None and num:
            out[int(ln) + 1] = num  # pdf_page = leafNum + 1 (verified across all 7 vols)
    return out


def run(scale_to: int = 3200, workers: int = 6, skip_ocr: bool = False) -> list[dict[str, Any]]:
    PAGES_DIR.mkdir(parents=True, exist_ok=True)
    VISION_DIR.mkdir(parents=True, exist_ok=True)

    pmaps = {v.ia_identifier: _load_printed_page_map(v.ia_identifier) for v in VOLUME_BY_ID.values()}
    jobs: list[tuple[PageRangeSpec, str, Path, int, Path, Path]] = []
    seen: set[tuple[str, int]] = set()
    for spec in PAGE_SPECS:
        vol = VOLUME_BY_ID[spec.source_id]
        ia = vol.ia_identifier
        pdf_path = VOL_DIR / ia / f"{ia}.pdf"
        if not pdf_path.exists():
            raise RuntimeError(f"Missing PDF: {pdf_path}. Run download.py first.")
        for pno in range(spec.pdf_start, spec.pdf_end + 1):
            if (ia, pno) in seen:
                continue
            seen.add((ia, pno))
            out_jpg = PAGES_DIR / ia / f"p{pno:03d}.jpg"
            out_json = VISION_DIR / ia / f"p{pno:03d}.json"
            jobs.append((spec, ia, pdf_path, pno, out_jpg, out_json))

    dims: dict[tuple[str, int], tuple[int, int]] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {
            pool.submit(_render_single_page, pdf_path, pno, out_jpg, spec.rotate_cw_deg, scale_to): (ia, pno)
            for spec, ia, pdf_path, pno, out_jpg, _ in jobs
        }
        for fut in as_completed(futs):
            ia, pno = futs[fut]
            dims[(ia, pno)] = fut.result()

    if not skip_ocr:
        vbin = ensure_vision_binary()
        # Group missing OCR images by ia_id and run in parallel batches
        by_ia: dict[str, list[Path]] = {}
        for _, ia, _, _, out_jpg, out_json in jobs:
            if not (out_json.exists() and out_json.stat().st_size > 0):
                by_ia.setdefault(ia, []).append(out_jpg)
        for ia, imgs in sorted(by_ia.items()):
            od = VISION_DIR / ia
            od.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [str(vbin), "--out-dir", str(od), *[str(p) for p in sorted(imgs)]],
                check=True,
            )

    records: list[dict[str, Any]] = []
    for spec, ia, _, pno, out_jpg, out_json in jobs:
        w, h = dims[(ia, pno)]
        records.append(
            {
                "source_id": spec.source_id,
                "ia_identifier": ia,
                "section_role": spec.section_role,
                "pdf_page": pno,
                "scandata_leaf": pno - 1,
                "printed_page_ia": pmaps[ia].get(pno),
                "rotation_applied_deg": spec.rotate_cw_deg,
                "image_path": str(out_jpg.relative_to(REPO_ROOT)),
                "image_bytes": out_jpg.stat().st_size,
                "image_sha256": _sha256(out_jpg),
                "width": w,
                "height": h,
                "ocr_json_path": str(out_json.relative_to(REPO_ROOT)) if out_json.exists() else None,
            }
        )
    records.sort(key=lambda r: (r["source_id"], r["pdf_page"]))
    PAGE_INDEX_PATH.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
    return records


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scale-to", type=int, default=3200)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--skip-ocr", action="store_true")
    args = ap.parse_args()
    recs = run(scale_to=args.scale_to, workers=args.workers, skip_ocr=args.skip_ocr)
    tot_img = sum(r["image_bytes"] for r in recs)
    ocr_ok = sum(1 for r in recs if r["ocr_json_path"])
    print(f"Rendered {len(recs)} pages ({tot_img/1e6:.2f} MB JPEG); Vision OCR JSONs={ocr_ok}/{len(recs)}")


if __name__ == "__main__":
    main()
