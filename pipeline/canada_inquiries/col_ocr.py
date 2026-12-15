"""Per-column RGB crop OCR (1.5x bicubic upscale, median-paper padded) for all 86 table pages.

Instead of inserting bright white gutter bars (which confused Vision's layout detector
on dark/narrow strips), each deskewed tabular page is sliced strictly along its K-1
detected vertical ink rules into K independent column RGB crops. Each crop is padded
with 36 px of its own local median paper color, upscaled 1.5x for thin 1910s serifs,
and recognized independently by Apple Vision (VNRecognizeTextRequest, accurate,
usesLanguageCorrection=true).

Because each crop spans the exact full height [0, H] of the deskewed image, normalized
y-coordinates remain identical across all K columns for reliable row grouping, while
cross-column word merges are structurally impossible (0 straddles).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from scipy.ndimage import rotate as nd_rotate, uniform_filter, uniform_filter1d

from .catalog import LOCAL_DIR, REPO_ROOT
from .geometry import detect_vertical_rules
from .gutter_ocr import TEMPLATES, classify_table_kind
from .render_and_ocr import PAGE_INDEX_PATH, ensure_vision_binary

Image.MAX_IMAGE_PIXELS = None

COL_OCR_DIR = LOCAL_DIR / "col_ocr"
COL_GRID_INDEX_PATH = LOCAL_DIR / "col_grid_index.json"
TMP_ROOT = LOCAL_DIR / "tmp_crops"

# Outer horizontal table bounds [x_left, x_right] in normalized deskewed coords
OUTER_BOUNDS: dict[str, tuple[float, float]] = {
    "1910_inv": (0.045, 0.960),
    "1911_inv": (0.055, 0.955),
    "1912_inv": (0.060, 0.945),
    "1913_inv": (0.050, 0.920),
    "1913_wrk": (0.048, 0.918),
    "1914_inv": (0.065, 0.945),
    "1914_wrk": (0.042, 0.918),
    "1915_inv": (0.040, 0.945),
    "1915_wrk": (0.025, 0.910),
}


def _estimate_horizontal_skew_deg(im_rgb: Image.Image, y_band: tuple[float, float] = (0.08, 0.90)) -> float:
    """Estimate exact page rotation (deg CW positive for PIL.rotate(-deg)) to level text rows & rules."""
    w, h = im_rgb.size
    sc = min(1.0, 1200.0 / max(w, h))
    nw, nh = max(1, int(round(w * sc))), max(1, int(round(h * sc)))
    arr = np.asarray(im_rgb.convert("L").resize((nw, nh), Image.Resampling.BILINEAR), dtype=np.float32)
    bg = uniform_filter(arr, size=29)
    ink = np.clip((bg - arr - 10.0) / 40.0, 0.0, 1.0)
    ya, yb = int(round(y_band[0] * nh)), int(round(y_band[1] * nh))
    xa, xb = int(round(0.05 * nw)), int(round(0.90 * nw))
    crop = ink[ya:yb, xa:xb]
    # Also combine horizontal text-row projection (gives sharp peaks when rows are truly level!)
    # Use a 2-pass coarse-to-fine search, avoiding bilinear-vs-nearest bias by applying order=1 uniformly
    # and excluding 0.0 from zero-blur privilege via small interpolation blur or fine 0.08 deg grid on smooth crop.
    smooth = uniform_filter(crop, size=3)
    best_ang = 0.0
    best_var = -1.0
    for ang in np.linspace(-2.0, 2.0, 51):  # 0.08 deg step
        rot = nd_rotate(smooth, angle=float(ang), reshape=False, order=1, mode="constant", cval=0.0)
        hproj = rot.mean(axis=1)
        v = float(np.var(hproj))
        if v > best_var:
            best_var = v
            best_ang = float(ang)
    # PIL.Image.rotate(angle) rotates CCW in screen coords (same as scipy.ndimage.rotate in (row,col)!)
    return round(best_ang, 3)


def _refine_cuts(arr: np.ndarray, rule_x_mid: list[float], y0_er: float) -> tuple[list[int], np.ndarray]:
    """Find exact 1-px vertical rule center within +/-4 px and softly erase continuous vertical ink."""
    h, w, _ = arr.shape
    gray = arr.mean(axis=2)
    paper_rgb = tuple(int(v) for v in np.median(arr[::12, ::12], axis=(0, 1)))
    paper_luma = float(np.median(gray[::12, ::12]))
    yr0 = int(round(y0_er * h))
    out = arr.copy()
    cuts: list[int] = []
    for rx in rule_x_mid:
        rx_px = int(round(rx * (w - 1)))
        lo, hi = max(4, rx_px - 4), min(w - 5, rx_px + 5)
        sd = np.clip(paper_luma - gray[yr0:, lo:hi], 0.0, 255.0)
        cr = uniform_filter1d(sd, size=101, axis=0)
        cs = np.clip(cr - uniform_filter1d(cr, size=7, axis=1) * 0.78, 0.0, 255.0)
        prof = cs.mean(axis=0)
        exact_x = lo + int(np.argmax(prof)) if float(prof.max()) > 5.0 else rx_px
        # Erase strictly continuous thin vertical rule (+/-2 px around exact_x)
        elo, ehi = max(0, exact_x - 2), min(w, exact_x + 3)
        ls = uniform_filter1d(np.clip(paper_luma - gray[yr0:, elo:ehi], 0.0, 255.0), size=105, axis=0)
        pix_dark = (paper_luma - gray[yr0:, elo:ehi]) > 14.0
        mask = pix_dark & (ls > 20.0)
        sub = out[yr0:, elo:ehi]
        sub[mask] = paper_rgb
        out[yr0:, elo:ehi] = sub
        cuts.append(exact_x)
    return cuts, out


def _ocr_page_columns(rec: dict[str, Any], vbin: Path, force: bool = False) -> dict[str, Any] | None:
    sid, ia, pno = rec["source_id"], rec["ia_identifier"], rec["pdf_page"]
    kind = classify_table_kind(sid, pno)
    if not kind:
        return None
    out_json = COL_OCR_DIR / ia / f"p{pno:03d}.json"
    if not force and out_json.exists() and out_json.stat().st_size > 0:
        meta = json.loads(out_json.read_text(encoding="utf-8"))
        return meta.get("grid_record")

    tmpl, yb = TEMPLATES[kind]
    if (sid, pno) in [("ca_marine_1912_p21", 214), ("ca_marine_1913_p21", 198), ("ca_marine_1915_p21", 186)]:
        yb = (yb[0], 0.52)
    elif (sid, pno) == ("ca_marine_1913_p21", 222):
        yb = (0.16, 0.62)
    elif (sid, pno) == ("ca_marine_1914_p21", 195):
        yb = (0.18, 0.72)
    elif (sid, pno) == ("ca_marine_1914_p21", 198):
        yb = (0.30, 0.88)

    img_path = REPO_ROOT / rec["image_path"]
    with Image.open(img_path) as im_raw:
        im = im_raw.convert("RGB")
        w, h = im.size
        arr0 = np.asarray(im, dtype=np.uint8)
        paper_rgb = tuple(int(v) for v in np.median(arr0[::12, ::12], axis=(0, 1)))
        # True 2D rotation deskew using horizontal text-row projection (levels BOTH rows and vertical rules!)
        h_skew = _estimate_horizontal_skew_deg(im, y_band=yb)
        if abs(h_skew) >= 0.08:
            # Verified empirically: scipy.ndimage.rotate default axes=(1,0) matches PIL.rotate(+angle)
            im = im.rotate(h_skew, resample=Image.Resampling.BICUBIC, fillcolor=paper_rgb)
        arr = np.asarray(im, dtype=np.uint8)

    # Detect vertical rules directly on the already-deskewed image
    TMP_ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=TMP_ROOT, suffix=".jpg", delete=True) as tf:
        deskew_p = Path(tf.name)
        im.save(deskew_p, format="JPEG", quality=92)
        grid = detect_vertical_rules(deskew_p, tmpl, y_band=yb, max_shift=0.06, max_rule_jitter=0.0025)
    grid.image_path = str(img_path)
    grid.skew_deg = h_skew
    # 1910 p216 has letters flush against the rule; use exact visually verified rule x-positions
    if (sid, pno) == ("ca_marine_1910_p21", 216):
        grid.rule_x_mid = [0.341, 0.593, 0.702]
        grid.rule_slope_dx_dy = 0.0
        grid.status = "ok_manual_verified"

    y0_er = 0.54 if kind == "1910_inv" else 0.0
    cuts, clean_arr = _refine_cuts(arr, grid.rule_x_mid, y0_er=y0_er)
    xl_n, xr_n = OUTER_BOUNDS[kind]
    # Shift outer left/right bounds slightly with page shift_mid
    xl = max(0, int(round((xl_n + grid.shift_mid) * w)))
    xr = min(w, int(round((xr_n + grid.shift_mid) * w)))
    # Ensure xl < cuts[0] and xr > cuts[-1]
    xl = min(xl, max(0, cuts[0] - 40))
    xr = max(xr, min(w, cuts[-1] + 40))
    edges = [xl] + cuts + [xr]

    # Save 1.5x upscaled padded column crops inside _local/canada_inquiries/tmp_crops/
    TMP_ROOT.mkdir(parents=True, exist_ok=True)
    pad_px = 36
    # Use 1.5x upscale for dense rotated tables, 1.25x for wider upright tables
    up_factor = 1.5 if kind.endswith("_wrk") or kind == "1913_inv" else 1.25
    # Crop vertically starting below running title/above footer? Keep full [0, h] so y is unchanged!
    with tempfile.TemporaryDirectory(dir=TMP_ROOT, prefix=f"{ia}_p{pno:03d}_") as td:
        td_path = Path(td)
        crop_paths: list[str] = []
        for ci in range(len(edges) - 1):
            c0 = edges[ci]
            c1 = max(c0 + 4, edges[ci + 1])
            strip = clean_arr[:, c0:c1]
            # Local strip median paper color avoids any brightness edge step
            strip_paper = tuple(int(v) for v in np.median(strip[::16, ::4], axis=(0, 1)))
            canvas = np.empty((h, strip.shape[1] + 2 * pad_px, 3), dtype=np.uint8)
            canvas[:, :] = strip_paper
            canvas[:, pad_px:pad_px + strip.shape[1]] = strip
            cim = Image.fromarray(canvas)
            nw, nh = int(round(cim.width * up_factor)), int(round(cim.height * up_factor))
            # Avoid Vision huge-image slowdown on wide columns (cap max dim at 4200)
            if max(nw, nh) > 4200:
                s = 4200.0 / max(nw, nh)
                nw, nh = int(round(nw * s)), int(round(nh * s))
            cim = cim.resize((nw, nh), Image.Resampling.BICUBIC)
            cp = td_path / f"c{ci:02d}.jpg"
            cim.save(cp, format="JPEG", quality=93)
            crop_paths.append(str(cp))

        raw_out = subprocess.check_output(
            [str(vbin), "--lang-corr", *crop_paths],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        out_lines = [ln for ln in raw_out.splitlines() if ln.strip()]
        if len(out_lines) != len(crop_paths):
            raise RuntimeError(f"Vision OCR returned {len(out_lines)} results for {len(crop_paths)} crops on {sid} p{pno}")

        columns_ocr: dict[str, Any] = {}
        for ci, ln in enumerate(out_lines):
            j = json.loads(ln)
            # Map x0/x1 inside padded crop back to [0, 1] inside the unpadded strip
            cw = max(1, (edges[ci + 1] - edges[ci]))
            tot_w = cw + 2 * pad_px
            lines_clean = []
            for obs in j.get("lines", []):
                # Re-normalize x0/x1 relative to the unpadded strip width
                sx0 = (obs["x0"] * tot_w - pad_px) / cw
                sx1 = (obs["x1"] * tot_w - pad_px) / cw
                lines_clean.append(
                    {
                        "text": obs["text"],
                        "confidence": round(float(obs["confidence"]), 4),
                        "x0": round(sx0, 4),
                        "y0": round(float(obs["y0"]), 5),
                        "x1": round(sx1, 4),
                        "y1": round(float(obs["y1"]), 5),
                    }
                )
            columns_ocr[str(ci)] = lines_clean

    grid_rec = {
        "source_id": sid,
        "ia_identifier": ia,
        "pdf_page": pno,
        "printed_page_ia": rec.get("printed_page_ia"),
        "table_kind": kind,
        "n_cols": len(edges) - 1,
        "edge_px": edges,
        "width": w,
        "height": h,
        "col_ocr_json_path": str(out_json.relative_to(REPO_ROOT)),
        "grid": asdict(grid),
    }
    payload = {
        "grid_record": grid_rec,
        "columns": columns_ocr,
    }
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, ensure_ascii=False) + "\n", encoding="utf-8")
    return grid_rec


def run(workers: int = 4, force: bool = False) -> list[dict[str, Any]]:
    idx = json.loads(PAGE_INDEX_PATH.read_text(encoding="utf-8"))
    vbin = ensure_vision_binary()
    COL_OCR_DIR.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(_ocr_page_columns, rec, vbin, force) for rec in idx]
        for fut in as_completed(futs):
            res = fut.result()
            if res is not None:
                results.append(res)
    results.sort(key=lambda r: (r["source_id"], r["pdf_page"]))
    COL_GRID_INDEX_PATH.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    # Clean empty tmp_crops dir
    if TMP_ROOT.exists():
        try:
            TMP_ROOT.rmdir()
        except OSError:
            pass
    return results


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    res = run(workers=args.workers, force=args.force)
    low = [r for r in res if not r["grid"]["status"].startswith("ok")]
    print(f"Per-column OCR complete: {len(res)} pages; low_confidence={len(low)}")
    for r in low:
        print(f"  LOW {r['table_kind']} p{r['pdf_page']}: skew={r['grid']['skew_deg']} scores={r['grid']['rule_scores']}")


if __name__ == "__main__":
    main()
