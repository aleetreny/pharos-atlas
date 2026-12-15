"""Prepare a self-contained CPU reference for a separate CUDA parity check.

No remote client, scheduler or credentials. A caller supplies the CUDA runtime.
"""

from pathlib import Path


def payload(folder: Path, light_id="nga:114-24"):
    """Bundle one real cropped DEM, geodesic knots and expected output hash."""
    import hashlib
    import io
    import json

    import numpy as np
    import pandas as pd

    from .dem import Terrain, sha256
    from .engine import RADIUS, SOURCE, geodesics

    manifest = json.loads((folder / "manifest.json").read_text())
    cfg = manifest["config"]
    if manifest["code"]["radial.cu"] != sha256(SOURCE) or cfg["backend"] != "cpu":
        raise ValueError("Need the corresponding CPU baseline")
    table = pd.read_parquet(folder / "metrics.parquet").set_index("light_id")
    r = table.loc[light_id]
    with np.load(folder / r.radial) as f:
        edges = f["edges"]
        expected = hashlib.sha256(f["state"].tobytes()).hexdigest()
    knots, stride = geodesics(r.lon, r.lat, 0.5 * (edges[1:] + edges[:-1]), int(r.steps), cfg["step"])
    dem, rows, origin = Terrain(True).mosaic(r.lon, r.lat, knots)
    data = io.BytesIO()
    np.savez_compressed(data, dem=dem, rows=rows, knots=knots)
    return {
        "light_id": light_id,
        "code": SOURCE.read_text(),
        "data": data.getvalue(),
        "expected": expected,
        "dims": (*dem.shape, len(knots), int(r.steps), stride, knots.shape[1]),
        "params": (
            float(origin),
            cfg["step"],
            float(r.focal_m),
            cfg["eye"],
            2 * RADIUS / (1 - cfg["k"]),
        ),
    }


def cuda_worker():
    """Return a serializable single-call worker depending only on NumPy/CuPy."""

    def check(item):
        import hashlib
        import io
        import os
        import time

        os.environ.setdefault("CUPY_CACHE_IN_MEMORY", "1")
        import cupy as cp
        import numpy as np

        fn = cp.RawKernel(item["code"], "radial", options=("--fmad=false",))
        fn.compile()
        dims = item["dims"]
        with np.load(io.BytesIO(item["data"])) as f:
            start = time.perf_counter()
            arrays = [cp.asarray(f[name]) for name in ("dem", "rows", "knots")]
        out = cp.empty((dims[2], dims[3]), dtype=cp.uint8)
        args = (*arrays, *map(np.int32, dims), *map(float, item["params"]), out)
        tick, tock = cp.cuda.Event(), cp.cuda.Event()
        tick.record()
        fn(((dims[2] + 63) // 64,), (64,), args)
        tock.record()
        result = cp.asnumpy(out)
        elapsed = time.perf_counter() - start
        digest = hashlib.sha256(result.tobytes()).hexdigest()
        return {
            "light_id": item["light_id"],
            "cells": result.size,
            "sha256": digest,
            "match": digest == item["expected"],
            "kernel_ms": cp.cuda.get_elapsed_time(tick, tock),
            "elapsed_ms": elapsed * 1000,
            "cupy": cp.__version__,
        }

    return check
