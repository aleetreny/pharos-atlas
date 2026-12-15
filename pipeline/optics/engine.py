"""Identical native CPU / CuPy CUDA line-of-sight solver, in metres."""

import ctypes as c
import math
import os
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
from pyproj import Geod

from .dem import OUT, sha256

GEOD = Geod(ellps="WGS84")
RADIUS = 6_371_008.8
SOURCE = Path(__file__).with_name("radial.cu")
LAND, VISIBLE, SHADOW, HORIZON, MISSING = range(5)


def geodesics(lon, lat, azimuth, steps, step):
    """WGS84 control points every <=960 m, shorter spacing toward poles."""
    stride = max(1, int(960 * min(1.0, 3 * math.cos(math.radians(lat))) / step))
    nodes = math.ceil(steps / stride) + 1
    d = np.tile(np.arange(nodes) * (stride * step), len(azimuth))
    x, y, _ = GEOD.fwd(
        np.full_like(d, lon, dtype=float),
        np.full_like(d, lat, dtype=float),
        np.repeat(azimuth, nodes),
        d,
    )
    knots = np.column_stack(((x - lon + 180) % 360 - 180, y - lat))
    return knots.reshape(len(azimuth), nodes, 2), stride


@lru_cache
def cpu_function():
    build = OUT / "build"
    build.mkdir(parents=True, exist_ok=True)
    lib = build / f"radial-{sha256(SOURCE)[:20]}.so"
    if not lib.is_file():
        tmp = lib.with_suffix(f".{os.getpid()}.tmp")
        flag = "-dynamiclib" if sys.platform == "darwin" else "-shared"
        subprocess.run(
            [
                os.environ.get("CXX", "c++"),
                "-std=c++17",
                "-x",
                "c++",
                "-O3",
                "-fPIC",
                "-ffp-contract=off",
                flag,
                str(SOURCE),
                "-o",
                str(tmp),
            ],
            check=True,
            env={**os.environ, "TMPDIR": str(build.resolve())},
        )
        tmp.replace(lib)
    fn = c.CDLL(str(lib)).radial
    fn.argtypes = [c.c_void_p] * 3 + [c.c_int] * 6 + [c.c_double] * 5 + [c.c_void_p]
    fn.restype = None
    return fn


@lru_cache
def cuda_function():
    os.environ.setdefault("CUPY_CACHE_DIR", str((OUT / "build" / "cupy").resolve()))
    import cupy as cp

    return cp.RawKernel(SOURCE.read_text(), "radial", options=("--fmad=false",))


def trace(mosaic, knots, stride, steps, step, focal, eye=5.0, k=0.13, backend="cpu"):
    dem, rows, origin = mosaic
    if not (
        0 <= k < 1
        and eye > 0
        and focal > 0
        and step > 0
        and all(map(math.isfinite, (eye, focal, step, origin)))
    ):
        raise ValueError("Nonphysical geometry")
    if (
        dem.ndim != 2
        or rows.shape != (len(dem), 2)
        or knots.ndim != 3
        or knots.shape[2] != 2
        or min(dem.shape) < 1
        or len(knots) == 0
        or min(stride, steps) < 1
        or steps > (knots.shape[1] - 1) * stride
        or max(dem.size, knots.size, steps * len(knots)) >= 2**31
    ):
        raise ValueError("Invalid or oversized ray buffers")
    arrays = [
        np.ascontiguousarray(v, dtype=t)
        for v, t in ((dem, np.float32), (rows, np.float64), (knots, np.float64))
    ]
    dims = (*dem.shape, len(knots), steps, stride, knots.shape[1])
    params = tuple(map(float, (origin, step, focal, eye, 2 * RADIUS / (1 - k))))
    shape = (len(knots), steps)
    if backend == "cpu":
        out = np.empty(shape, dtype=np.uint8)
        cpu_function()(*(v.ctypes.data for v in arrays), *dims, *params, out.ctypes.data)
        return out
    if backend != "cuda":
        raise ValueError(backend)
    fn = cuda_function()
    import cupy as cp

    out = cp.empty(shape, dtype=cp.uint8)
    args = (*map(cp.asarray, arrays), *map(np.int32, dims), *params, out)
    fn(((len(knots) + 63) // 64,), (64,), args)
    return cp.asnumpy(out)
