"""Re-evaluate explicitly sectorised night lights on pinned GLO-30 tiles in local CPU."""

import argparse
import json
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from ..optics import dem
from ..optics.engine import RADIUS
from ..sources import sha, write
from .common import BASE, OUT, WORK

ROOT = OUT / "finnish"


def selected():
    df = pd.read_parquet(ROOT / "lamps.parquet")
    return df[(df.mapped_lights == 0) & (df.model_status == "eligible")].sort_values(
        ["lon", "lat"]
    )


def tiles(df):
    inventory = {}
    for path in ["world", "potential", "hydro", "relief", "additional"]:
        manifest = BASE / path / "dem_manifest.json"
        if not manifest.exists():
            continue
        for k, v in json.loads(manifest.read_text()).items():
            if k.endswith(".tif"):
                if k in inventory and inventory[k]["sha256"] != v["sha256"]:
                    raise ValueError(k)
                inventory[k] = v
    required = set()
    available = set((dem.RAW / "tileList.txt").read_text().splitlines())
    for r in df.itertuples():
        dist = (
            max(
                15 * 1852,
                math.sqrt(2 * RADIUS / (1 - 0.13))
                * (math.sqrt(r.focal_m) + math.sqrt(5)),
            )
            + 1250
        )
        dy = dist / 110000
        dx = dy / math.cos(math.radians(r.lat + dy))
        for y in range(math.floor(r.lat - dy), math.floor(r.lat + dy) + 1):
            for x in range(math.floor(r.lon - dx), math.floor(r.lon + dx) + 1):
                n = dem.tile_name(y, x)
                if n in available:
                    required.add(n + ".tif")
    pinned = json.loads(Path(__file__).with_name("glo30.json").read_bytes())
    if required != set(pinned):
        raise ValueError("Unexpected DEM footprint")
    if any(
        inventory[k]["sha256"] != pinned[k]["sha256"]
        for k in required & inventory.keys()
    ):
        raise ValueError("Inconsistent DEM snapshots")
    return pinned


def ensure(info, download):
    total = sum(v.get("bytes", 45_000_000) for v in info.values())
    print(len(info), "tiles", total, "bytes", flush=True)
    if total > 1_500_000_000:
        raise ValueError("Unexpected footprint")

    def verify(item):
        name, meta = item
        path = dem.RAW / name
        expected = dem.HOST.format(30) + path.stem + "/" + name
        if meta and meta["url"] != expected:
            raise ValueError("Source changed")
        dem.fetch(expected, path, offline=not download)
        if not meta:
            meta.update(url=expected, sha256=sha(path), bytes=path.stat().st_size)
        if sha(path) != meta["sha256"]:
            raise ValueError("Unexpected DEM content")
        return name

    with ThreadPoolExecutor(2) as executor:
        for n, name in enumerate(executor.map(verify, info.items()), 1):
            if n % 10 == 0:
                print(n, name, flush=True)
    write(ROOT / "dem.json", info)


def calculate(row, terrain, args, tmp, n):
    from dataclasses import asdict

    import numpy as np

    from ..optics.engine import VISIBLE, geodesics, trace
    from ..optics.photometry import VISIBILITIES, angular_grid, photometry, sectors
    from ..world_export import decode

    x, y, h = row["lon"], row["lat"], row["focal_m"]
    arcs, flags = sectors(row["remarks"], row["characteristic"])
    edges, colours = angular_grid(args.rays, arcs, row["characteristic"])
    if "?" in colours or not colours.any():
        raise ValueError("Unresolved sector")
    phot = photometry(row, colours)
    horizon = math.sqrt(2 * RADIUS / (1 - args.k)) * (
        math.sqrt(h) + math.sqrt(args.eye)
    )
    steps = math.ceil(max(horizon, 15 * 1852) / args.step)
    knots, stride = geodesics(x, y, (edges[1:] + edges[:-1]) / 2, steps, args.step)
    state = trace(
        terrain.mosaic(x, y, knots),
        knots,
        stride,
        steps,
        float(args.step),
        h,
        args.eye,
        args.k,
        args.backend,
    )
    key = row["light_id"]
    grid = tmp / "radial" / f"{n:06d}.npz"
    np.savez_compressed(
        grid,
        state=state,
        edges=edges,
        colours=colours,
        step_m=args.step,
        lat=y,
        lon=x,
        light_id=key,
    )
    shapes = decode(
        {
            "light_id": key,
            "n": state.size,
            "visible": int((state == VISIBLE).sum()),
            "photometry": phot,
        },
        grid,
    )
    spec = {
        "light_id": key,
        "flags": flags,
        "arcs_seaward": [asdict(a) for a in arcs],
        "colours": phot,
    }
    stats = {
        "light_id": key,
        "samples": state.size,
        "source_dsm_m": terrain.sample(x, y),
        "published": bool(arcs),
        "flags": "|".join(flags),
        "shadow_km2": sum(f["geodesic_km2"] for f in shapes if f["kind"] == "shadow"),
    }
    for v in VISIBILITIES:
        stats[f"visible_{v}_km2"] = sum(
            f["geodesic_km2"] for f in shapes if f["visibility_nm"] == v
        )
    return stats, spec, shapes


def trace_all(df, root=ROOT, terrain=None):
    from types import SimpleNamespace

    from ..optics.geometry import write_vectors

    args = SimpleNamespace(
        step=30, rays=720, eye=5.0, k=0.13, backend="cpu", check_cpu=False
    )
    terrain = terrain or dem.Terrain(offline=True)
    tmp = WORK / root.name
    (tmp / "radial").mkdir(exist_ok=True, parents=True)
    root.mkdir(exist_ok=True, parents=True)
    measurements = []
    features = []
    specs = []
    for n, row in enumerate(df.to_dict("records")):
        ground = terrain.sample(row["lon"], row["lat"])
        meta = {
            "station_id": row["station_id"],
            "light_id": row["light_id"],
            "source_dsm_m": ground,
        }
        if not math.isfinite(ground) or ground >= row["focal_m"]:
            measurements.append(dict(meta, status="source_clearance"))
            continue
        stats, spec, preds = calculate(row, terrain, args, tmp, n)
        spec.update(
            shared_nominal_range=row["shared_nominal_range"],
            published_all_around=row["published_all_around"],
        )
        if row["published_all_around"]:
            spec["flags"] = ["explicit_full_circle"]
            stats.update(published=True, flags="explicit_full_circle")
        if not stats["published"]:
            raise ValueError("Missing sector evidence")
        status = "visible" if stats["visible_20_km2"] > 0 else "no_visible_water"
        measurements.append(dict(stats, status=status, station_id=row["station_id"]))
        specs.append(spec)
        features.extend(preds)
        if n % 30 == 0:
            print(n, row["source_id"], len(features), flush=True)
    m = pd.DataFrame(measurements)
    m.to_parquet(root / "metrics.parquet", index=False, compression="zstd")
    write(root / "photometry.json", specs)
    from tempfile import TemporaryDirectory

    # GDAL cannot overwrite an existing PMTiles archive.
    with TemporaryDirectory(dir=root) as scratch:
        tiles = write_vectors(features, Path(scratch), maxzoom=10, display_grid_m=3.0)
        if tiles["pmtiles_missing_ids"] or tiles["pmtiles_invalid_fragments"]:
            raise ArithmeticError("Tile fidelity")
        for path in Path(scratch).iterdir():
            path.replace(root / path.name)
    desc = {
        "options": vars(args),
        "status": m.status.value_counts().to_dict(),
        "visible_three": int(
            (m[[f"visible_{i}_km2" for i in (1, 5, 20)]] > 0).all(axis=1).sum()
        ),
        "samples": int(m.samples.sum()),
        "tiles": tiles,
        "used": sorted(terrain.files),
        "ocean": sorted(terrain.ocean),
    }
    write(root / "model.json", desc)
    (root / "NOTICE.txt").write_text(
        "Experimental, not for navigation. Adjusted by PharosAtlas. Lights and bearings © Väylävirasto CC BY 4.0. https://creativecommons.org/licenses/by/4.0/\n"
        + dem.NOTICE
        + "\nhttps://doi.org/10.5270/ESA-c5d3d65\n"
    )
    print(desc["status"], desc["visible_three"], tiles, flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--model", action="store_true")
    args = ap.parse_args()
    ensure(tiles(selected()), args.fetch)
    if args.model:
        trace_all(selected())
