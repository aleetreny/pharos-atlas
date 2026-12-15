"""Deskew tabular pages, insert blank paper gutters at detected vertical rules, and run Vision OCR.

Inserting 72-px paper-colored gutters centered on each detected vertical ink rule
prevents Vision OCR from (a) merging adjacent columns into a single token and
(b) misreading vertical ink rules as '|', '1', 'I', '(', ')', or '['.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from scipy.ndimage import uniform_filter1d

from .catalog import LOCAL_DIR, REPO_ROOT
from .geometry import DetectedGrid, detect_vertical_rules
from .render_and_ocr import PAGE_INDEX_PATH, ensure_vision_binary

Image.MAX_IMAGE_PIXELS = None

EXPANDED_DIR = LOCAL_DIR / "expanded"
CLEAN_OCR_DIR = LOCAL_DIR / "vision_ocr_clean"
GRID_INDEX_PATH = LOCAL_DIR / "grid_index.json"

GUTTER_PX = 72

# Rigid template rule positions (normalized x) measured from reference scans.
TEMPLATES: dict[str, tuple[list[float], tuple[float, float]]] = {
    "1910_inv": ([0.342, 0.593, 0.703], (0.58, 0.90)),
    "1911_inv": ([0.245, 0.422], (0.18, 0.90)),
    "1912_inv": ([0.184, 0.354, 0.521, 0.728], (0.18, 0.88)),
    "1913_inv": ([0.123, 0.252, 0.371, 0.531, 0.660], (0.14, 0.88)),
    "1913_wrk": ([0.129, 0.226, 0.261, 0.360, 0.414, 0.449, 0.557, 0.664, 0.771, 0.806], (0.14, 0.88)),
    "1914_inv": ([0.279, 0.472], (0.18, 0.90)),
    "1914_wrk": ([0.120, 0.218, 0.253, 0.352, 0.408, 0.443, 0.552, 0.661, 0.769, 0.805], (0.14, 0.88)),
    "1915_inv": ([0.280, 0.491], (0.18, 0.88)),
    "1915_wrk": ([0.088, 0.189, 0.214, 0.315, 0.384, 0.420, 0.533, 0.645, 0.757, 0.793], (0.14, 0.88)),
}


def classify_table_kind(source_id: str, pdf_page: int) -> str | None:
    if source_id == "ca_marine_1910_p21" and pdf_page == 216:
        return "1910_inv"
    if source_id == "ca_marine_1911_p21" and 219 <= pdf_page <= 221:
        return "1911_inv"
    if source_id == "ca_marine_1912_p21" and 213 <= pdf_page <= 214:
        return "1912_inv"
    if source_id == "ca_marine_1913_p21" and 196 <= pdf_page <= 198:
        return "1913_inv"
    if source_id == "ca_marine_1913_p21" and 199 <= pdf_page <= 222:
        return "1913_wrk"
    if source_id == "ca_marine_1914_p21" and 191 <= pdf_page <= 195:
        return "1914_inv"
    if source_id == "ca_marine_1914_p21" and 196 <= pdf_page <= 217:
        return "1914_wrk"
    if source_id == "ca_marine_1915_p21" and 183 <= pdf_page <= 186:
        return "1915_inv"
    if source_id == "ca_marine_1915_p21" and 187 <= pdf_page <= 208:
        return "1915_wrk"
    return None


def _expand_page(
    img_path: Path,
    grid: DetectedGrid,
    out_path: Path,
    gutter_px: int = GUTTER_PX,
    erase_rule_y_start: float = 0.0,
) -> tuple[list[float], int, int]:
    """Shear-deskew image, gently erase thin vertical rules at cuts, insert blank gutters."""
    with Image.open(img_path) as im:
        im = im.convert("RGB")
        w, h = im.size
        # Horizontal shear so x_rule(y) = b + slope*(y - 0.5) becomes vertical x = b
        slope = grid.rule_slope_dx_dy
        b_coef = slope * (w / h)
        c_coef = -0.5 * slope * w
        # Median paper color for borders and gutters
        arr0 = np.asarray(im, dtype=np.uint8)
        paper_rgb = tuple(int(v) for v in np.percentile(arr0[::8, ::8], 80, axis=(0, 1)))
        if abs(b_coef) > 1e-4:
            im = im.transform(
                (w, h),
                Image.Transform.AFFINE,
                (1.0, b_coef, c_coef, 0.0, 1.0, 0.0),
                resample=Image.Resampling.BICUBIC,
                fillcolor=paper_rgb,
            )
        arr = np.asarray(im, dtype=np.uint8).copy()

    # For each vertical rule, locate exact dark thin column within +/- 10 px of rx_px
    # and softly erase ONLY pixels lying on a long vertical dark run (so letters stay intact).
    gray = arr.mean(axis=2)
    paper_luma = float(np.percentile(gray[::8, ::8], 80))
    cuts: list[int] = []
    y0_er = int(round(erase_rule_y_start * h))
    for rx in grid.rule_x_mid:
        rx_px = int(round(rx * (w - 1)))
        lo = max(4, rx_px - 6)
        hi = min(w - 5, rx_px + 7)
        strip_dark = np.clip(paper_luma - gray[y0_er:, lo:hi], 0.0, 255.0)
        # Prefer thin continuous vertical ink rules over dense neighboring text
        col_run = uniform_filter1d(strip_dark, size=91, axis=0)
        col_sharp = np.clip(col_run - uniform_filter1d(col_run, size=7, axis=1) * 0.75, 0.0, 255.0)
        profile = col_sharp.mean(axis=0)
        if float(profile.max()) > 2.5:
            exact_x = lo + int(np.argmax(profile))
        else:
            exact_x = rx_px
        # Erase pixels within [exact_x - 2, exact_x + 2] that belong to a continuous vertical stroke
        elo, ehi = max(0, exact_x - 2), min(w, exact_x + 3)
        local_col_s = uniform_filter1d(np.clip(paper_luma - gray[y0_er:, elo:ehi], 0.0, 255.0), size=85, axis=0)
        pix_dark = (paper_luma - gray[y0_er:, elo:ehi]) > 14.0
        mask = pix_dark & (local_col_s > 18.0)
        sub = arr[y0_er:, elo:ehi]
        sub[mask] = paper_rgb
        arr[y0_er:, elo:ehi] = sub
        cuts.append(exact_x)

    # Assemble expanded canvas with `gutter_px` paper-colored gap at each cut
    n_cuts = len(cuts)
    new_w = w + n_cuts * gutter_px
    out = np.empty((h, new_w, 3), dtype=np.uint8)
    out[:, :] = paper_rgb

    exp_rules: list[float] = []
    src_x = 0
    dst_x = 0
    for cx in cuts:
        seg_w = max(0, cx - src_x)
        if seg_w > 0:
            out[:, dst_x:dst_x + seg_w] = arr[:, src_x:cx]
        dst_x += seg_w
        # Gutter spans [dst_x, dst_x + gutter_px); center is dst_x + gutter_px / 2
        exp_rules.append(round((dst_x + 0.5 * gutter_px) / new_w, 6))
        dst_x += gutter_px
        src_x = cx
    # Final strip
    rem_w = w - src_x
    if rem_w > 0:
        out[:, dst_x:dst_x + rem_w] = arr[:, src_x:w]

    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out).save(out_path, format="JPEG", quality=92)
    return exp_rules, new_w, h


def _process_one(rec: dict[str, Any], force: bool = False) -> dict[str, Any] | None:
    sid, pno = rec["source_id"], rec["pdf_page"]
    kind = classify_table_kind(sid, pno)
    if not kind:
        return None
    tmpl, yb = TEMPLATES[kind]
    if (sid, pno) in [("ca_marine_1912_p21", 214), ("ca_marine_1913_p21", 198), ("ca_marine_1915_p21", 186)]:
        yb = (yb[0], 0.52)
    elif (sid, pno) == ("ca_marine_1913_p21", 222):
        yb = (0.16, 0.62)
    elif (sid, pno) == ("ca_marine_1914_p21", 195):
        yb = (0.18, 0.72)

    img_path = REPO_ROOT / rec["image_path"]
    # 1914 p198 has faint rules in band 0; start y_band below header for reliable fit
    if (sid, pno) == ("ca_marine_1914_p21", 198):
        yb = (0.30, 0.88)
    grid = detect_vertical_rules(img_path, tmpl, y_band=yb, max_shift=0.06, max_rule_jitter=0.0045)
    if grid.status != "ok" and abs(grid.skew_deg) > 0.5:
        grid.rule_slope_dx_dy = 0.0
        grid.skew_deg = 0.0
    exp_path = EXPANDED_DIR / rec["ia_identifier"] / f"p{pno:03d}.jpg"
    y0_er = 0.52 if kind == "1910_inv" else 0.0
    exp_rules, nw, nh = _expand_page(img_path, grid, exp_path, gutter_px=GUTTER_PX, erase_rule_y_start=y0_er)
    return {
        "source_id": sid,
        "ia_identifier": rec["ia_identifier"],
        "pdf_page": pno,
        "printed_page_ia": rec.get("printed_page_ia"),
        "table_kind": kind,
        "orig_image_path": rec["image_path"],
        "expanded_image_path": str(exp_path.relative_to(REPO_ROOT)),
        "expanded_width": nw,
        "expanded_height": nh,
        "gutter_px": GUTTER_PX,
        "expanded_rule_x": exp_rules,
        "clean_ocr_json_path": str(
            (CLEAN_OCR_DIR / rec["ia_identifier"] / f"p{pno:03d}.json").relative_to(REPO_ROOT)
        ),
        "grid": asdict(grid),
    }


def run(workers: int = 6, force_expand: bool = False, skip_ocr: bool = False) -> list[dict[str, Any]]:
    idx = json.loads(PAGE_INDEX_PATH.read_text(encoding="utf-8"))
    EXPANDED_DIR.mkdir(parents=True, exist_ok=True)
    CLEAN_OCR_DIR.mkdir(parents=True, exist_ok=True)

    grids: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(_process_one, rec, force_expand) for rec in idx]
        for fut in as_completed(futs):
            res = fut.result()
            if res is not None:
                grids.append(res)
    grids.sort(key=lambda g: (g["source_id"], g["pdf_page"]))

    if not skip_ocr:
        vbin = ensure_vision_binary()
        # 1. Expanded tabular pages with --lang-corr
        by_ia: dict[str, list[Path]] = {}
        for g in grids:
            out_j = REPO_ROOT / g["clean_ocr_json_path"]
            if not (out_j.exists() and out_j.stat().st_size > 0):
                by_ia.setdefault(g["ia_identifier"], []).append(REPO_ROOT / g["expanded_image_path"])
        # 2. Non-tabular pages (1909 judgments, cover letters, DM summaries, titles) with --lang-corr
        tab_keys = {(g["ia_identifier"], g["pdf_page"]) for g in grids}
        for rec in idx:
            key = (rec["ia_identifier"], rec["pdf_page"])
            if key in tab_keys:
                continue
            out_j = CLEAN_OCR_DIR / rec["ia_identifier"] / f"p{rec['pdf_page']:03d}.json"
            if not (out_j.exists() and out_j.stat().st_size > 0):
                by_ia.setdefault(rec["ia_identifier"], []).append(REPO_ROOT / rec["image_path"])

        for ia, imgs in sorted(by_ia.items()):
            od = CLEAN_OCR_DIR / ia
            od.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [str(vbin), "--lang-corr", "--out-dir", str(od), *[str(p) for p in sorted(imgs)]],
                check=True,
            )

    GRID_INDEX_PATH.write_text(json.dumps(grids, indent=2) + "\n", encoding="utf-8")
    return grids


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--skip-ocr", action="store_true")
    args = ap.parse_args()
    grids = run(workers=args.workers, skip_ocr=args.skip_ocr)
    low = [g for g in grids if g["grid"]["status"] != "ok"]
    print(f"Processed {len(grids)} tabular pages; low_confidence={len(low)}")
    for g in low:
        print(f"  LOW {g['table_kind']} p{g['pdf_page']}: scores={g['grid']['rule_scores']} skew={g['grid']['skew_deg']}")


if __name__ == "__main__":
    main()
