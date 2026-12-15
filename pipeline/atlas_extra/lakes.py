"""Conditional lake masks, separate from the absolute sea-level run.

Infer the local zero from flat GLO-30 posts labelled as water in both
WorldCover years. Compare against withheld posts outside the fitting radius.
Only the shore-connected plane selected near the lamp can receive light.
"""

import math
from collections import Counter

import numpy as np
import pandas as pd
from scipy.ndimage import label

from ..coast.inputs import read_window, window_file
from ..optics import dem
from ..sources import sha, write
from .common import OUT
from .visibility import ROOT, ensure, selected, tiles, trace_all

LAKE = OUT / "inland"


def water(key, lon, lat, manifest):
    both = []
    for layer in ("wc20", "wc21"):
        p = window_file(layer, key)
        if not p.is_file():
            raise ValueError("missing_crop")
        z, meta = read_window(p)
        if meta["site_id"] != key or meta["epsg"] != 4326:
            raise ValueError("reference")
        manifest[str(p)] = {"sha256": sha(p), "url": meta["url"]}
        a, b, c, d, e, f = meta["affine"]
        if b or d:
            raise ValueError("rotation")
        i, j = np.floor((lat - f) / e).astype(int), np.floor((lon - c) / a).astype(int)
        inside = (i >= 0) & (i < z.shape[0]) & (j >= 0) & (j < z.shape[1])
        code = np.zeros(lat.shape, dtype=z.dtype)
        code[inside] = z[i[inside], j[inside]]
        both.append(code)
    return (both[0] == 80) & (both[1] == 80), (both[0] > 0) & (both[1] > 0)


def detect(z, dist, wet, valid):
    near = (dist <= 500) & valid & wet
    if near.sum() < 80:
        raise ValueError("insufficient_water")
    h, n = Counter(z[near]).most_common(1)[0]
    if not 10 < h < 300 or n / near.sum() < 0.92:
        raise ValueError("weak_plane")
    if not np.any(near & (z == h) & (dist <= 120)):
        raise ValueError("disconnected_source")
    test = (dist > 500) & (dist <= 850) & valid & (z == h)
    if test.sum() < 80 or wet[test].mean() < 0.92:
        raise ValueError("outer_ring")
    return {
        "level_m": float(h),
        "n_fit": int(near.sum()),
        "plane_fraction": float(n / near.sum()),
        "n_test": int(test.sum()),
        "water_fraction": float(wet[test].mean()),
    }


def infer(row, terrain, manifest):
    x, y = row.lon, row.lat
    z, pitch, origin = terrain.mosaic(x, y, np.array([[-0.02, -0.009], [0.02, 0.009]]))
    if np.ptp(pitch[:, 0]):
        raise ValueError("latitude_band")
    i, j = np.indices(z.shape)
    lat = y + (origin - i) / 3600
    lon = x + (j - pitch[i, 1]) / pitch[i, 0]
    dist = np.hypot((lon - x) * 111320 * math.cos(math.radians(y)), (lat - y) * 111320)
    wet, valid = water(row.station_id.removeprefix("wd:"), lon, lat, manifest)
    result = detect(z, dist, wet, valid)
    # Pick the nearest observed water post, not a same-height road or field.
    hit = (z == result["level_m"]) & wet & valid & (dist <= 120)
    a, b = np.unravel_index(np.where(hit, dist, np.inf).argmin(), dist.shape)
    result.update(water_lat=float(lat[a, b]), water_lon=float(lon[a, b]))
    clearance = result["level_m"] + row.focal_m - terrain.sample(x, y)
    if not clearance > 0:
        raise ValueError("no_clearance")
    return dict(**result, clearance_m=float(clearance))


def relative_surface(grid, level, dx, dy):
    z, rows, origin = grid
    if np.ptp(rows[:, 0]):
        raise ValueError("latitude_band")
    # Work only with cells that have precisely the flattened water elevation.
    labels, _ = label(z == level)
    i, j = round(origin - dy * 3600), round(rows[0, 1] + dx * rows[0, 0])
    k = labels[i, j]
    if k == 0:
        raise ValueError("no_water_component")
    # The solver uses literal 0 as target. Retain all other posts as occluders.
    rel = z - level
    rel[(labels != k) & (rel == 0)] = 0.001
    return rel, rows, origin


class LakeTerrain:
    def __init__(self, terrain, levels):
        self.terrain = terrain
        self.levels = levels
        self.files = terrain.files
        self.ocean = terrain.ocean

    def sample(self, x, y):
        return self.terrain.sample(x, y) - self.levels[(x, y)][0]

    def mosaic(self, x, y, knots):
        return relative_surface(self.terrain.mosaic(x, y, knots), *self.levels[(x, y)])


def run():
    LAKE.mkdir(exist_ok=True, parents=True)
    t = dem.Terrain(offline=True)
    m = pd.read_parquet(ROOT / "metrics.parquet")
    d = selected()
    ensure(tiles(d), False)
    review = d[d.station_id.isin(m[m.status.eq("source_clearance")].station_id)]
    audit = []
    manifest = {}
    for r in review.itertuples():
        rec = {"station_id": r.station_id, "light_id": r.light_id}
        try:
            rec.update(infer(r, t, manifest), status="conditional")
        except ValueError as ex:
            rec["status"] = str(ex)
        audit.append(rec)
    df = pd.DataFrame(audit)
    print(df.status.value_counts(), flush=True)
    df.to_parquet(LAKE / "checks.parquet", index=False)
    write(LAKE / "crops.json", manifest)
    ok = review.merge(
        df[df.status.eq("conditional")], on=["station_id", "light_id"], validate="1:1"
    )
    levels = {
        (r.lon, r.lat): (r.level_m, r.water_lon - r.lon, r.water_lat - r.lat)
        for r in ok.itertuples()
    }
    trace_all(ok, LAKE, LakeTerrain(t, levels))
    with (LAKE / "NOTICE.txt").open("a") as out:
        out.write(
            "Conditional lake datum. Local water masks derived from ESA WorldCover 2020 v100 and 2021 v200, © ESA WorldCover project / Contains modified Copernicus Sentinel data (2020, 2021), CC BY 4.0. https://esa-worldcover.org/\nOnly contiguous, equal-elevation estimates. Absolute lake stage and water beyond 850 m are not independently verified.\n"
        )


if __name__ == "__main__":
    run()
