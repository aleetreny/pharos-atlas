"""Batch and pilot CLI. Run from the project root with python -m pipeline.optics."""

import argparse
import json
import math
import os
import platform
import re
import tempfile
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

from .catalog import select
from .dem import NOTICE, OUT, Terrain, sha256
from .engine import (
    GEOD,
    MISSING,
    RADIUS,
    SHADOW,
    VISIBLE,
    cpu_function,
    geodesics,
    trace,
)
from .geometry import vectorize, write_vectors
from .photometry import NM, VISIBILITIES, angular_grid, photometry, sectors


def dump(file, obj):
    file.write_text(
        json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


def area_km2(mask, edges, step):
    r = np.arange(mask.shape[1]) + 0.5
    return float(np.einsum("ij,i,j->", mask, np.radians(np.diff(edges)), r) * step**2 * 1e-6)


def compute(row, terrain, args, folder, pos):
    start = perf_counter()
    x, y, h = row["lon"], row["lat"], row["focal_m"]
    arcs, flags = sectors(row["remarks"], row["characteristic"])
    edges, colours = angular_grid(args.rays, arcs, row["characteristic"])
    phot = photometry(row, colours)
    if len(phot) > 1 and any(p["method"] == "record_range" for p in phot.values()):
        flags.append("shared_or_missing_colour_range")
    horizon = math.sqrt(2 * RADIUS / (1 - args.k)) * (math.sqrt(h) + math.sqrt(args.eye))
    # Always measure the 15 NM audit disk. Trace until the geographic horizon
    # even where the particular source is not bright enough to reach it.
    steps = math.ceil(max(horizon, 15 * NM) / args.step)
    azimuth = 0.5 * (edges[:-1] + edges[1:])
    knots, stride = geodesics(x, y, azimuth, steps, args.step)
    mosaic = terrain.mosaic(x, y, knots)
    dem, rows, origin = mosaic
    cy = math.floor(origin + 0.5)
    ground = float(dem[cy, math.floor(rows[cy, 1] + 0.5)])
    if not math.isfinite(ground):
        raise ValueError("Missing source DEM")
    if ground >= h:
        flags.append("source_dsm_ge_focal")
    ready = perf_counter()
    state = trace(mosaic, knots, stride, steps, args.step, h, args.eye, args.k, args.backend)
    end = perf_counter()
    if args.check_cpu:
        ref = trace(mosaic, knots, stride, steps, args.step, h, args.eye, args.k, "cpu")
        if not np.array_equal(ref, state):
            raise ArithmeticError(f"{np.count_nonzero(ref != state)} CPU/GPU disagreements")
    distance = (np.arange(steps) + 0.5) * args.step
    near = distance <= 15 * NM
    shadow, clear = state == SHADOW, state == VISIBLE
    water = shadow | clear
    sea15 = area_km2(water & near, edges, args.step)
    shade15 = area_km2(shadow & near, edges, args.step)
    # Compare raw topographic visibility inside / outside published arcs.
    # Never use the already-clipped mask as evidence of sector accuracy.
    inside = (colours != "")[:, None]
    inside15 = area_km2(water & near & inside, edges, args.step)
    ins_lit15 = area_km2(clear & near & inside, edges, args.step)
    predictions = []
    angle_width = np.diff(edges)[colours != ""].sum()
    stats = {
        "light_id": row["light_id"],
        "area": row["area"],
        "lat": y,
        "lon": x,
        "name": row["name"],
        "source_dsm_m": ground,
        "focal_m": h,
        "horizon_nm": horizon / NM,
        "rays": len(azimuth),
        "steps": steps,
        "samples": state.size,
        "missing_cells": int((state == MISSING).sum()),
        "illuminated_deg": angle_width,
        "sea15_km2": sea15,
        "shadow15_km2": shade15,
        "inside15_km2": inside15,
        "visible_inside15_km2": ins_lit15,
        "published": bool(arcs),
        "flags": "|".join(flags),
        "prepare_ms": (ready - start) * 1000,
        "trace_ms": (end - ready) * 1000,
    }
    radial = folder / "radial" / f"{pos:06d}.npz"
    np.savez_compressed(
        radial,
        state=state,
        edges=edges,
        colours=colours,
        step_m=args.step,
        lat=y,
        lon=x,
        light_id=row["light_id"],
    )
    stats["radial"] = str(radial.relative_to(folder))

    def emit(kind, colour, vis, mask):
        if not mask.any():
            return 0.0
        geom = vectorize(mask, edges, args.step, x, y)
        km2 = GEOD.geometry_area_perimeter(geom)[0] / 1e6
        raster_area = area_km2(mask, edges, args.step)
        relative = abs(km2 / raster_area - 1)
        # Detect erroneous chord closures, dropped islands or repaired holes.
        if km2 <= 0 or relative > 0.002:
            raise ArithmeticError(f"Polygon area mismatch {km2} vs {raster_area}")
        fid = f"{row['light_id']}/{kind}/{vis}/{colour}"
        predictions.append(
            {
                "fid_opt": fid,
                "light_id": row["light_id"],
                "kind": kind,
                "colour": colour,
                "visibility_nm": vis,
                "geodesic_km2": km2,
                "cell_km2": raster_area,
                "geometry": geom,
            }
        )
        return km2

    stats["shadow_km2"] = emit("shadow", "", 0, shadow)
    for vis in VISIBILITIES:
        total = 0.0
        for colour, spec in phot.items():
            limit = spec["luminous_nm"][str(vis)] * NM
            mask = clear & (distance <= limit) & (colours == colour)[:, None]
            total += emit("visible", str(colour), vis, mask)
        stats[f"visible_{vis}_km2"] = total
    stats["elapsed_ms"] = (perf_counter() - start) * 1000
    spec = {
        "light_id": row["light_id"],
        "flags": flags,
        "arcs_seaward": [asdict(a) for a in arcs],
        "colours": phot,
        "radial": stats["radial"],
    }
    return stats, spec, predictions


def run(args):
    start = perf_counter()
    inputs = {str(p): sha256(p) for p in (args.input, args.marlin) if p}
    terrain = None if args.global_batch and args.plan else Terrain(args.offline)
    selected, ledger = select(
        args.input,
        not args.global_batch,
        args.min_nm,
        args.marlin,
        None if args.include_conflicts else terrain,
    )
    if any(sha256(p) != digest for p, digest in inputs.items()):
        raise OSError("Input changed during selection")
    eligible = len(selected)
    if args.plan:
        report = {
            "inputs": inputs,
            "eligible": eligible,
            "batches": math.ceil(eligible / args.size),
            "sources": dict(Counter(selected.source)),
            "reasons": dict(Counter(ledger.reason)),
            "recovered": int(ledger.height_recovered.sum()),
        }
        print(json.dumps(report, indent=2))
        return report
    offset = args.batch * args.size
    selected = selected.iloc[offset : offset + args.size]
    if not len(selected):
        raise ValueError(f"Empty batch, eligible count {eligible}")
    final = OUT / args.tag / f"batch-{args.batch:05d}"
    if final.exists():
        raise FileExistsError(f"{final} exists. Choose a new --tag")
    final.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=final.parent) as tmp:
        folder = Path(tmp)
        report = export_batch(args, terrain, selected, ledger, eligible, offset, folder, inputs, start)
        folder.rename(final)
    return report


def export_batch(args, terrain, selected, ledger, eligible, offset, folder, inputs, start):
    (folder / "radial").mkdir()
    os.environ["CPL_TMPDIR"] = str(folder.resolve())
    if args.batch == 0:
        ledger.to_parquet(folder / "selection.parquet", index=False)
    selected.to_parquet(folder / "lights.parquet", index=False)
    if args.backend == "cpu":
        cpu_function()
    features, metrics, specifications = [], [], []
    for pos, row in enumerate(selected.astype(object).where(selected.notna(), None).to_dict("records")):
        try:
            stats, spec, preds = compute(row, terrain, args, folder, offset + pos)
        except Exception as exc:
            raise RuntimeError(f"Failed {row['light_id']} ({row['name']})") from exc
        metrics.append(stats)
        features.extend(preds)
        specifications.append(spec)
        if pos % 10 == 0 or pos + 1 == len(selected):
            print(f"{pos + 1}/{len(selected)} {row['light_id']} {row['name']}", flush=True)
    m = pd.DataFrame(metrics)
    m.to_parquet(folder / "metrics.parquet", index=False)
    dump(folder / "photometry.json", specifications)
    dump(folder / "tiles.json", {"downloads": terrain.files, "ocean": sorted(terrain.ocean)})
    (folder / "NOTICE.txt").write_text(
        "Experimental light footprints. Not for navigation.\n"
        + NOTICE
        + "\nhttps://doi.org/10.5270/ESA-c5d3d65\n"
        + "Lights: "
        + ", ".join(sorted(selected.source.str.upper().unique()))
        + ". Check historical status, source flags and photometry.json before use.\n"
    )
    export = perf_counter()
    report = write_vectors(features, folder, args.maxzoom) if features else {"features": 0}
    report.update(
        export_s=perf_counter() - export,
        elapsed_s=perf_counter() - start,
        backend=args.backend,
        emitted=int((m.visible_20_km2 > 0).sum()),
        n=len(selected),
        total_eligible=eligible,
        samples=int(m.samples.sum()),
        regions=dict(Counter(m.area)),
        selection=dict(Counter(ledger.reason)),
        missing=int(m.missing_cells.sum()),
        published=int(m.published.sum()),
        zero_visible=m.loc[m.visible_20_km2 == 0, "light_id"].tolist(),
        shadow15_km2=float(m.shadow15_km2.sum()),
        sea15_km2=float(m.sea15_km2.sum()),
        visible_km2={str(v): float(m[f"visible_{v}_km2"].sum()) for v in VISIBILITIES},
        ms={
            c: {
                "median": float(m[c].median()),
                "p95": float(m[c].quantile(0.95)),
                "mean": float(m[c].mean()),
            }
            for c in ("prepare_ms", "trace_ms", "elapsed_ms")
        },
    )
    config = {k: str(v) if isinstance(v, Path) else v for k, v in vars(args).items()}
    code = {p.name: sha256(p) for p in Path(__file__).parent.iterdir() if p.suffix in (".py", ".cu")}
    versions = {
        name: version(name)
        for name in (
            "numpy",
            "pandas",
            "pyarrow",
            "rasterio",
            "pyproj",
            "shapely",
            "geopandas",
            "pyogrio",
        )
    }
    dump(
        folder / "manifest.json",
        {
            "inputs": inputs,
            "code": code,
            "config": config,
            "stats": report,
            "dependencies": versions,
            "platform": platform.platform(),
            "python": platform.python_version(),
            "created_utc": datetime.now(UTC).isoformat(),
        },
    )
    files = sorted(p for p in folder.rglob("*") if p.is_file())
    (folder / "SHA256SUMS").write_text("".join(f"{sha256(p)}  {p.relative_to(folder)}\n" for p in files))
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, default=Path("data/processed/lights.parquet"))
    p.add_argument("--marlin", type=Path, help="Optional original marlin.json to recover paired heights")
    p.add_argument("--tag", default="pilot")
    p.add_argument(
        "--global-batch", action="store_true", help="All eligible records instead of pilot boxes"
    )
    p.add_argument(
        "--plan", action="store_true", help="Count eligible lights and shards without tracing"
    )
    p.add_argument(
        "--include-conflicts",
        action="store_true",
        help="Pilot sensitivity including source cells at or above focal height",
    )
    p.add_argument("--batch", type=int, default=0, help="Zero-based spatial shard")
    p.add_argument("--size", type=int, default=100)
    p.add_argument("--min-nm", type=float, default=8.0)
    p.add_argument("--backend", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--check-cpu", action="store_true", help="Check each CUDA cell against CPU")
    p.add_argument("--offline", action="store_true")
    p.add_argument("--rays", type=int, default=720)
    p.add_argument("--step", type=float, default=30.0)
    p.add_argument("--eye", type=float, default=5.0)
    p.add_argument("--k", type=float, default=0.13)
    p.add_argument("--maxzoom", type=int, default=10)
    a = p.parse_args()
    if not re.fullmatch("[a-zA-Z0-9_-]+", a.tag) or a.batch < 0 or not 1 <= a.size <= 1000:
        p.error("Invalid shard or tag")
    if not (
        90 <= a.rays <= 5760
        and 5 <= a.step <= 100
        and 0 <= a.k <= 0.4
        and 0.1 <= a.eye <= 100
        and 8 <= a.maxzoom <= 14
        and 0 <= a.min_nm <= 60
    ):
        p.error("Out-of-bounds geometry or resolution")
    if a.check_cpu and a.backend != "cuda":
        p.error("--check-cpu requires --backend cuda")
    run(a)


if __name__ == "__main__":
    main()
