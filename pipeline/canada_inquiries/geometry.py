"""Fast, interpolation-unbiased vertical rule detector using multi-band rigid matching.

Typeset Canadian Sessional Paper tables use fixed metal-type column widths per
volume, differing across pages only by (a) a global horizontal shift (odd vs.
even page), (b) tiny camera scale (+/-1.5%), and (c) slight scan skew (+/-1.5°).

Matching the rigid template independently across 3 horizontal strips (top, mid,
bottom) recovers exact x-shift and linear skew slope dx/dy without rotating the
image 33 times (avoiding interpolation-blur bias at angle=0). Each individual
rule is then refined within +/-0.004 of the rigid shifted+scaled line ONLY when
its vertical-rule peak is crisp; faint/broken rules remain anchored to the rigid
typeset line rather than snapping onto nearby text edges.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import uniform_filter, uniform_filter1d

Image.MAX_IMAGE_PIXELS = None


@dataclass
class DetectedGrid:
    image_path: str
    width: int
    height: int
    skew_deg: float
    scale: float
    shift_mid: float
    rule_x_mid: list[float]  # normalized x in [0, 1] at y=0.5, length = K-1
    rule_slope_dx_dy: float  # x(y) = rule_x_mid[i] + rule_slope_dx_dy * (y - 0.5)
    rule_scores: list[float]
    band_shifts: list[float]
    fit_residual_max: float
    status: str

    def rule_x(self, idx: int, y_norm: float) -> float:
        return self.rule_x_mid[idx] + self.rule_slope_dx_dy * (y_norm - 0.5)


def _vertical_sharp_map(image_path: Path, max_dim: int = 1800) -> tuple[np.ndarray, int, int]:
    with Image.open(image_path) as im:
        orig_w, orig_h = im.size
        scale = min(1.0, max_dim / max(orig_w, orig_h))
        nw, nh = max(1, int(round(orig_w * scale))), max(1, int(round(orig_h * scale)))
        arr = np.asarray(im.convert("L").resize((nw, nh), Image.Resampling.BILINEAR), dtype=np.float32)
    bg = uniform_filter(arr, size=35)
    dark = np.clip(bg - arr, 0.0, 255.0)
    ink = np.clip((dark - 10.0) / 38.0, 0.0, 1.0)
    # Thin vertical-stroke filter: average over ~3% of page height, subtract local 11-px horizontal mean
    v_resp = uniform_filter1d(ink, size=max(11, int(nh * 0.03)), axis=0)
    v_sharp = np.clip(v_resp - uniform_filter1d(v_resp, size=11, axis=1) * 0.80, 0.0, 1.0)
    return v_sharp, orig_w, orig_h


def _best_shift_1d(
    proj: np.ndarray,
    tmpl: np.ndarray,
    max_shift: float,
    scales: tuple[float, ...] = (0.992, 1.0, 1.008),
    half_win_px: int = 3,
) -> tuple[float, float, float]:
    nw = len(proj)
    center = float(np.mean(tmpl))
    best_val = -1.0
    best_sh = 0.0
    best_sc = 1.0
    shifts = np.linspace(-max_shift, max_shift, int(round(max_shift * 2 / 0.0008)) + 1)
    # Precompute local max over +/- half_win_px for O(1) lookup
    from scipy.ndimage import maximum_filter1d
    pmax = maximum_filter1d(proj, size=2 * half_win_px + 1)
    for sc in scales:
        scaled = center + (tmpl - center) * sc
        for sh in shifts:
            xs = np.round((scaled + sh) * (nw - 1)).astype(int)
            if xs[0] < 5 or xs[-1] >= nw - 5:
                continue
            val = float(np.sum(pmax[xs]))
            if val > best_val:
                best_val = val
                best_sh = float(sh)
                best_sc = float(sc)
    return best_sh, best_sc, best_val


def detect_vertical_rules(
    image_path: Path,
    expected_rel_x: list[float],
    y_band: tuple[float, float] = (0.14, 0.88),
    max_shift: float = 0.06,
    max_rule_jitter: float = 0.0045,
) -> DetectedGrid:
    """Detect K-1 vertical rules with 3-band shift+slope rigid template matching."""
    v_sharp, orig_w, orig_h = _vertical_sharp_map(image_path, max_dim=1800)
    nh, nw = v_sharp.shape
    tmpl = np.asarray(expected_rel_x, dtype=np.float64)
    center = float(np.mean(tmpl))

    ya, yb = y_band
    span = yb - ya
    bands = [
        (ya, ya + span / 3.0),
        (ya + span / 3.0, ya + 2.0 * span / 3.0),
        (ya + 2.0 * span / 3.0, yb),
    ]
    # Also compute full-band best scale once
    full_proj = uniform_filter1d(v_sharp[int(ya * nh):int(yb * nh), :].mean(axis=0), size=2)
    _, best_sc, _ = _best_shift_1d(
        full_proj, tmpl, max_shift=max_shift, scales=(0.985, 0.990, 0.995, 1.0, 1.005, 1.010, 1.015), half_win_px=4
    )

    band_ys: list[float] = []
    band_shifts: list[float] = []
    band_weights: list[float] = []
    for b0, b1 in bands:
        r0, r1 = int(round(b0 * nh)), int(round(b1 * nh))
        if r1 - r0 < 10:
            continue
        bp = uniform_filter1d(v_sharp[r0:r1, :].mean(axis=0), size=2)
        sh, _, val = _best_shift_1d(bp, tmpl, max_shift=max_shift, scales=(best_sc,), half_win_px=3)
        band_ys.append(0.5 * (b0 + b1))
        band_shifts.append(sh)
        band_weights.append(max(1e-6, val))

    # Weighted linear fit shift(y) = shift_mid + slope * (y - 0.5)
    # Only accept a non-zero slope when >= 3 bands agree collinearly (or 2 very strong bands agree);
    # otherwise fall back to rigid vertical slope=0 at the full-band best shift.
    full_sh, _, full_val = _best_shift_1d(full_proj, tmpl, max_shift=max_shift, scales=(best_sc,), half_win_px=3)
    slope = 0.0
    intercept = float(full_sh)
    if len(band_ys) == 3:
        w = np.asarray(band_weights, dtype=np.float64)
        min_expected = 0.10 * len(expected_rel_x)
        keep = (w >= 0.55 * float(np.max(w))) & (w >= min_expected)
        collinear = abs(band_shifts[1] - 0.5 * (band_shifts[0] + band_shifts[2])) <= 0.0028
        if bool(np.all(keep)) and collinear and len(expected_rel_x) >= 3 and abs(band_shifts[2] - band_shifts[0]) >= 0.0025:
            ys_k = np.asarray(band_ys) - 0.5
            sh_k = np.asarray(band_shifts)
            w_k = np.sqrt(w)
            cand_slope, cand_int = np.polyfit(ys_k, sh_k, deg=1, w=w_k)
            max_slope = math.tan(math.radians(1.5)) * (orig_h / orig_w)
            if abs(float(cand_slope)) <= max_slope:
                slope = float(cand_slope)
                intercept = float(cand_int)
        elif int(np.sum(keep)) == 2 and len(expected_rel_x) >= 5:
            ys_k = np.asarray(band_ys)[keep] - 0.5
            sh_k = np.asarray(band_shifts)[keep]
            if abs(float(sh_k[-1] - sh_k[0])) >= 0.0025:
                cand_slope, cand_int = np.polyfit(ys_k, sh_k, deg=1)
                max_slope = math.tan(math.radians(1.2)) * (orig_h / orig_w)
                if abs(float(cand_slope)) <= max_slope:
                    slope = float(cand_slope)
                    intercept = float(cand_int)

    # Deskew projection by shifting each row slightly according to slope, then refine each rule
    r0, r1 = int(round(ya * nh)), int(round(yb * nh))
    crop = v_sharp[r0:r1, :]
    ys_norm = (np.arange(r0, r1) / (nh - 1)) - 0.5
    dx_px = np.round(slope * ys_norm * (nw - 1)).astype(int)
    deskewed_sum = np.zeros(nw, dtype=np.float64)
    for row_i, d in enumerate(dx_px):
        if d == 0:
            deskewed_sum += crop[row_i]
        elif d > 0:
            deskewed_sum[: nw - d] += crop[row_i, d:]
        else:
            deskewed_sum[-d:] += crop[row_i, : nw + d]
    dproj = uniform_filter1d(deskewed_sum / max(1, len(dx_px)), size=2)

    rigid = center + (tmpl - center) * best_sc + float(intercept)
    jitter_px = max(3, int(round(max_rule_jitter * nw)))
    rule_x_mid: list[float] = []
    rule_scores: list[float] = []
    for rx in rigid:
        cx = int(round(float(rx) * (nw - 1)))
        lo, hi = max(0, cx - jitter_px), min(nw, cx + jitter_px + 1)
        seg = dproj[lo:hi]
        pk = int(np.argmax(seg))
        pval = float(seg[pk])
        if pval >= 0.18:
            rule_x_mid.append(float((lo + pk) / (nw - 1)))
        else:
            rule_x_mid.append(float(rx))
        rule_scores.append(pval)

    residuals = [abs(rule_x_mid[i] - float(rigid[i])) for i in range(len(rigid))]
    skew_deg = -math.degrees(math.atan(float(slope) * (orig_w / orig_h)))
    monotonic = all(rule_x_mid[i] < rule_x_mid[i + 1] - 0.01 for i in range(len(rule_x_mid) - 1))
    strong_frac = sum(1 for s in rule_scores if s >= 0.08) / max(1, len(rule_scores))
    status = "ok" if (monotonic and strong_frac >= 0.5) else "low_confidence_template"
    if not monotonic:
        rule_x_mid = [float(x) for x in rigid]

    return DetectedGrid(
        image_path=str(image_path),
        width=orig_w,
        height=orig_h,
        skew_deg=round(skew_deg, 3),
        scale=round(best_sc, 4),
        shift_mid=round(float(intercept), 5),
        rule_x_mid=[round(x, 5) for x in rule_x_mid],
        rule_slope_dx_dy=round(float(slope), 6),
        rule_scores=[round(s, 4) for s in rule_scores],
        band_shifts=[round(s, 5) for s in band_shifts],
        fit_residual_max=round(max(residuals) if residuals else 0.0, 5),
        status=status,
    )
