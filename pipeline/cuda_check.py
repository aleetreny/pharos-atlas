"""Re-run DEM samples in a short-lived GPU container, comparing every cell to a CPU artifact."""

import argparse
import hashlib
import json
from pathlib import Path
from .sources import OUT, write, sha
from .accelerator import run


def validate(payload):
    import io
    import time
    import zipfile
    import hashlib
    import sys
    import numpy as np
    import cupy as cp

    # The package contains only the audited pilot kernel and terrain reader.
    with zipfile.ZipFile(io.BytesIO(payload["modules"])) as z:
        z.extractall("/tmp/pharos")
    sys.path.insert(0, "/tmp/pharos")
    from optics.dem import Terrain
    from optics.engine import trace, geodesics

    results = []
    terrain = Terrain()
    for packed in payload["samples"]:
        data = np.load(io.BytesIO(packed))
        x, y = float(data["lon"]), float(data["lat"])
        key = str(data["light_id"])
        step = float(data["step_m"])
        steps = data["state"].shape[1]
        knots, stride = geodesics(
            x, y, (data["edges"][:-1] + data["edges"][1:]) / 2, steps, step
        )
        mosaic = terrain.mosaic(x, y, knots)
        start = time.perf_counter()
        state = trace(
            mosaic,
            knots,
            stride,
            steps,
            step,
            payload["heights"][key],
            payload["eye"],
            payload["k"],
            "cuda",
        )
        end = time.perf_counter()
        results.append(
            dict(
                id=key,
                ms=(end - start) * 1000,
                n=state.size,
                mismatch=int(np.count_nonzero(state != data["state"])),
                sha256=hashlib.sha256(state.tobytes()).hexdigest(),
            )
        )
        if len(results) % 20 == 0:
            print(len(results), "checked", flush=True)
    same_tiles = all(
        payload["tiles"].get(name, {}).get("sha256") == r["sha256"]
        for name, r in terrain.files.items()
    )
    times = [r["ms"] for r in results]
    return dict(
        samples=results,
        same_tiles=same_tiles,
        cells=sum(r["n"] for r in results),
        mismatches=sum(r["mismatch"] for r in results),
        mean_ms=float(np.mean(times)),
        p95_ms=float(np.quantile(times, 0.95)),
        cold_ms=times[0],
        gpu=cp.cuda.runtime.getDeviceProperties(0)["name"].decode(),
    )


def prepare(folder):
    import io
    import zipfile
    import pandas as pd

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for f in ["__init__.py", "dem.py", "engine.py", "radial.cu"]:
            z.write("pipeline/optics/" + f, "optics/" + f)
    lights = pd.read_parquet(folder / "lights.parquet")
    config = json.loads((folder / "manifest.json").read_text())["config"]
    paths = sorted((folder / "radial").glob("*.npz"))
    if len(paths) != 100 or len(lights) != 100 or config["backend"] != "cpu":
        raise ValueError("Need the full 100-station CPU pilot")
    return dict(
        modules=buf.getvalue(),
        samples=[p.read_bytes() for p in paths],
        eye=config["eye"],
        k=config["k"],
        tiles=json.loads((folder / "tiles.json").read_text())["downloads"],
        heights=dict(zip(lights.light_id, lights.focal_m)),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("job")
    parser.add_argument("--folder", type=Path, default=OUT / "optics/pilot/batch-00000")
    args = parser.parse_args()
    data = prepare(args.folder)
    stats = run(
        args.job,
        "optics",
        validate,
        data,
        packages=("cupy-cuda12x[ctk]>=14,<15", "pyproj", "rasterio", "requests"),
        timeout=850,
    )
    stats.update(
        reference=str(args.folder),
        reference_sha256=sha(args.folder / "SHA256SUMS"),
        modules_sha256=hashlib.sha256(data["modules"]).hexdigest(),
    )
    write(OUT / "cuda" / (args.job + ".json"), stats)
    print({k: v for k, v in stats.items() if k != "samples"})
    if stats["mismatches"] or not stats["same_tiles"] or stats["p95_ms"] >= 50:
        raise SystemExit(1)
