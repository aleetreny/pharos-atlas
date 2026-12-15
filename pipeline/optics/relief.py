"""Visibility thresholds on unresolved stations. Never assign an undocumented focal height."""

import gzip
import math
import time
import numpy as np
from .engine import geodesics, trace, LAND, MISSING, VISIBLE

LEVELS = (5, 10, 20, 35, 50, 75, 100, 150, 250, 500)
STEPS = 926
RAYS = 720


def reduce_levels(mosaic, knots, stride, levels, backend, n=STEPS):
    result = None
    for i, h in enumerate(levels, 1):
        state = trace(mosaic, knots, stride, n, 30.0, h, backend=backend)
        if result is None:
            result = np.where(
                state == LAND, 0, np.where(state == MISSING, 255, 254)
            ).astype("uint8")
        if not np.array_equal(state == LAND, result == 0) or not np.array_equal(
            state == MISSING, result == 255
        ):
            raise ValueError("Unstable terrain mask")
        if np.any((result > 0) & (result < 254) & (state != VISIBLE)):
            raise ValueError("Non-monotone relief")
        result[(result == 254) & (state == VISIBLE)] = i
    return result


def compute(row, terrain):
    lon, lat, h = row["lon"], row["lat"], row["focal_m"]
    z = terrain.sample(lon, lat)
    if not math.isfinite(z):
        raise ValueError("missing elevation")
    levels = sorted(
        set([float(v) for v in LEVELS if v > z] + ([h] if h and h > z else []))
    )
    if not levels:
        raise ValueError("terrain above all tested levels")
    knots, stride = geodesics(lon, lat, np.arange(RAYS) * 0.5 + 0.25, STEPS, 30)
    surface = terrain.mosaic(lon, lat, knots)
    t = time.monotonic()
    labels = reduce_levels(surface, knots, stride, levels, "cuda")
    ms = 1000 * (time.monotonic() - t)
    return dict(
        ground_m=z,
        levels=levels,
        focal_index=levels.index(h) + 1 if h in levels else None,
        n=int(labels.size),
        ms=ms,
        missing=int((labels == 255).sum()),
    ), gzip.compress(labels.tobytes(), compresslevel=5, mtime=0)
