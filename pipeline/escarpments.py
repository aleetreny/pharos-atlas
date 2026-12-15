"""Cross-check a frozen global screen against English erosion polygons and 1 m terrain."""

import json
import numpy as np
import pandas as pd
from scipy.ndimage import map_coordinates, median_filter
from sklearn.metrics import roc_auc_score
from .england import positions, ROOT, ARCHIVE, SCENARIOS, dtm
from .sources import sha, OUT, write


def find_edge(terrain, bearing, drop=8):
    """Approximate top along adjacent rays. No fill across missing data or steepness imputation."""
    theta = bearing + np.deg2rad(np.arange(-45, 46, 3))
    r = np.arange(311)
    cols = 319.5 + np.outer(np.sin(theta), r)
    rows = 319.5 - np.outer(np.cos(theta), r)
    z = map_coordinates(terrain, [rows, cols], order=1, mode="constant", cval=np.nan)
    valid = np.isfinite(z)
    if not valid[:, 0].all():
        return None
    smooth = median_filter(z, size=(1, 5), mode="nearest")
    # Require profile support from origin to near a low terrace. Never treat voids as sea level.
    valid = np.logical_and.accumulate(valid, axis=1)
    low = valid & (smooth <= 3) & (smooth >= -6)
    persistent = np.all(
        np.lib.stride_tricks.sliding_window_view(low, 5, axis=1), axis=-1
    )
    first_low = np.where(persistent.any(axis=1), persistent.argmax(axis=1), -1)
    candidate = np.zeros_like(valid)
    for i, foot in enumerate(first_low):
        if foot < 5:
            continue
        for j in range(4, foot):
            # A vertical face can reach the terrace in less than 20 m.
            end = min(foot, j + 20)
            # A gently sloping approach and the leading break of a sustained descent.
            if (
                smooth[i, j] >= drop + 2
                and abs(smooth[i, j] - smooth[i, j - 4]) <= 1.2
                and smooth[i, j] - smooth[i, min(j + 5, foot)] >= 1.5
                and smooth[i, j] - smooth[i, end] >= drop
                and (smooth[i, end : foot + 5] <= smooth[i, j] - drop * 0.70).all()
            ):
                candidate[i, j] = True
                break
    dist = np.where(candidate.any(axis=1), candidate.argmax(axis=1), -1)
    triple = np.lib.stride_tricks.sliding_window_view(dist, 3)
    agree = triple[(triple.min(axis=1) > 0) & (np.ptp(triple, axis=1) <= 12)]
    if not len(agree):
        return None
    return float(np.median(agree, axis=1).min())


def bearing_estimate(k, annual):
    a = annual[annual.site_id.eq(k) & annual.status.eq("land") & annual.signed_m.gt(0)]
    if a.year.nunique() < 2:
        return None
    t = np.arctan2(a.east_m, a.north_m)
    mean = np.exp(1j * t).mean()
    if abs(mean) < 0.75:
        return None
    return np.angle(mean)


def scenario_metrics(q):
    result = dict(
        n=len(q),
        inside=int(q.inside.sum()),
        sensitive_30m=int(
            np.where(q.inside, q.ring_hits.ne(8), q.ring_hits.ne(0)).sum()
        ),
    )
    valid = q[q.review_count.notna()]
    result["scored"] = len(valid)
    result["scored_inside"] = int(valid.inside.sum())
    result["by_score"] = {
        str(k): dict(n=len(g), inside=int(g.inside.sum()))
        for k, g in valid.groupby("review_count")
    }
    if valid.inside.nunique() == 2:
        result["auc"] = float(roc_auc_score(valid.inside, valid.review_count))
    return result


def measure():
    sites = positions()
    panel = pd.read_parquet(ROOT / "scenarios.parquet")
    if (
        set(panel.scenario) != set(SCENARIOS)
        or panel.duplicated(["site_id", "scenario"]).any()
        or not panel.groupby("site_id").size().eq(12).all()
    ):
        raise ValueError("Invalid scenario coverage")
    p = panel.join(
        sites[["review_count", "check_position"]], on="site_id", validate="m:1"
    )
    comparison = {k: scenario_metrics(q) for k, q in p.groupby("scenario")}
    annual = pd.read_parquet(OUT / "coast/annual.parquet")
    rows = []
    failures = json.loads((ROOT / "errors.json").read_bytes())
    for k in sorted(set(panel.site_id)):
        point = sites.loc[k].geometry
        row = dict(site_id=k, status="unavailable")
        rows.append(row)
        if k in failures:
            continue
        tile, h = dtm(point.x, point.y)
        row.update(
            tile_sha256=h,
            valid_fraction=float(np.isfinite(tile).mean()),
            status="no_elevation",
        )
        if not np.isfinite(tile[319:321, 319:321]).all():
            continue
        row.update(
            elevation_m_odn=float(tile[319:321, 319:321].mean()),
            status="no_consistent_direction",
        )
        phi = bearing_estimate(k, annual)
        if phi is None:
            continue
        row["grid_angle_deg"] = float(np.rad2deg(phi) % 360)
        for drop in (6, 8, 12):
            row[f"break_{drop}_m"] = find_edge(tile, phi, drop)
        row["status"] = "possible_break" if row["break_8_m"] else "no_break_resolved"
    d = pd.DataFrame(rows)
    d["historical_or_structural_risk"] = False
    d.to_parquet(ROOT / "breaks.parquet", index=False)
    stats = dict(
        sites=len(d),
        status=d.status.value_counts().to_dict(),
        scenarios=comparison,
        sensitivity={str(k): int(d[f"break_{k}_m"].count()) for k in (6, 8, 12)},
        calibrated=False,
        inputs={
            str(path): sha(path)
            for path in [
                ARCHIVE,
                OUT / "coast/coast.parquet",
                OUT / "coast/annual.parquet",
            ]
        },
        source="Environment Agency, NCERM 2024 and composite 1 m DTM 2022. Research only, not for individual properties.",
        outputs={k: sha(ROOT / k) for k in ["scenarios.parquet", "breaks.parquet"]},
    )
    write(ROOT / "report.json", stats)
    print(stats["status"], stats["sensitivity"])
    for key in ("SMP_2055_70CC", "NFI_2105_95CC"):
        print(key, comparison[key])


if __name__ == "__main__":
    measure()
