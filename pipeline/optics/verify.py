"""Recheck files, nominal sectors and resolution sensitivity on a finished shard."""

import argparse
import json
import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from .__main__ import area_km2
from .dem import RAW, Terrain, sha256
from .engine import SHADOW, VISIBLE, geodesics, trace
from .photometry import NM, angular_grid, sectors


def water_areas(state, edges, step):
    water = (state == VISIBLE) | (state == SHADOW)
    return np.array([area_km2(water, edges, step), area_km2(state == SHADOW, edges, step)])


def audit(folder):
    manifest = json.loads((folder / "manifest.json").read_text())
    config = manifest["config"]
    tiles = json.loads((folder / "tiles.json").read_text())
    inputs = {Path(p): h for p, h in manifest["inputs"].items()}
    inputs.update({RAW / name: v["sha256"] for name, v in tiles["downloads"].items()})
    inputs.update({Path(__file__).parent / name: h for name, h in manifest["code"].items()})
    for line in (folder / "SHA256SUMS").read_text().splitlines():
        h, name = line.split("  ")
        inputs[folder / name] = h
    for path, digest in inputs.items():
        if sha256(path) != digest:
            raise ValueError(f"Mismatch: {path}")

    lights = pd.read_parquet(folder / "lights.parquet")
    m = pd.read_parquet(folder / "metrics.parquet")
    vectors = gpd.read_parquet(folder / "views.parquet")
    if not vectors.is_valid.all() or not vectors.fid_opt.is_unique:
        raise ValueError("Invalid views")
    terrain = Terrain(offline=True)
    fine, standard, vacuum = [], [], []
    for row in lights.merge(m[["light_id", "radial"]], on="light_id", validate="1:1").itertuples():
        with np.load(folder / row.radial) as f:
            step = float(f["step_m"])
            near = (np.arange(f["state"].shape[1]) + 0.5) * step <= 15 * NM
            stored = f["state"][:, near]
            reference = water_areas(stored, f["edges"], step)
            standard.append(reference)
        arcs, _ = sectors(row.remarks, row.characteristic)
        for factor, k, target in ((1, 0.0, vacuum), (2, config["k"], fine)):
            edges, _ = angular_grid(config["rays"] * factor, arcs, row.characteristic)
            pitch = step / factor
            n = math.floor(15 * NM / pitch + 0.5)
            knots, stride = geodesics(row.lon, row.lat, 0.5 * (edges[:-1] + edges[1:]), n, pitch)
            mosaic = terrain.mosaic(row.lon, row.lat, knots)
            if factor == 1:
                check = trace(mosaic, knots, stride, n, pitch, row.focal_m, config["eye"], config["k"])
                if not np.array_equal(check, stored):
                    raise ValueError(f"Different CPU trace in audit: {row.light_id}")
            state = trace(mosaic, knots, stride, n, pitch, row.focal_m, config["eye"], k)
            target.append(water_areas(state, edges, pitch))

    def rates(value):
        z = np.asarray(value)
        return np.divide(z[:, 1], z[:, 0], out=np.full(len(z), np.nan), where=z[:, 0] > 0)

    def fraction(value):
        a, b = np.sum(value, axis=0)
        return b / a

    delta = np.abs(rates(standard) - rates(fine))
    subset = m[m.published & (m.illuminated_deg < 360 - 1e-8)].sum(numeric_only=True)
    outside = subset.sea15_km2 - subset.inside15_km2
    return {
        "sha256": sha256(folder / "SHA256SUMS"),
        "files_checked": len(inputs),
        "area_relative_max": float(abs(vectors.geodesic_km2 / vectors.cell_km2 - 1).max()),
        "restricted_lights": int(subset.published),
        "terrain_visible_inside": subset.visible_inside15_km2 / subset.inside15_km2
        if subset.inside15_km2
        else None,
        "terrain_visible_outside": (
            outside - subset.shadow15_km2 + subset.inside15_km2 - subset.visible_inside15_km2
        )
        / outside
        if outside
        else None,
        "shadow_fraction_15nm": fraction(standard),
        "no_refraction": fraction(vacuum),
        "doubled_resolution": fraction(fine),
        "abs_change_median": float(np.nanmedian(delta)),
        "abs_change_p95": float(np.nanquantile(delta, 0.95)),
        "abs_change_max": float(np.nanmax(delta)),
        "max_change_light": lights.iloc[np.nanargmax(delta)].light_id,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    print(json.dumps(audit(p.parse_args().folder), indent=2))
