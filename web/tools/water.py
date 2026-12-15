"""Web derivatives of the three historical light-range scenarios, by light ID."""

import argparse
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import shapely
from coast import deltas, parts

ROOT = Path(__file__).resolve().parents[2]
RELEASE = ROOT / "data/processed/release"
EXTRA = ROOT / "data/processed/atlas_extra"
SCALE = 5000
VISIBILITIES = ("20", "5", "1")


def compress(geometry):
    """Preserve islands and the largest polygon, including very short ranges."""
    if not shapely.is_valid(geometry):
        geometry = shapely.make_valid(geometry)
    geo = shapely.simplify(geometry, 0.0013)
    polygons = list(parts(geo, "Polygon"))
    biggest = max((p.area for p in polygons), default=0)
    output = []
    for p in polygons:
        if p.area < 1.8e-5 and p.area < biggest:
            continue
        for i, ring in enumerate([p.exterior, *p.interiors]):
            if i and shapely.Polygon(ring).area < 1.2e-5:
                continue
            xy = shapely.get_coordinates(ring)[:-1]
            if np.ptp(xy[:, 0]) > 180:
                xy[:, 0] = np.rad2deg(np.unwrap(np.deg2rad(xy[:, 0])))
            delta = deltas(xy, SCALE)
            if len(delta) < 3:
                if i == 0:
                    break
                continue
            output.append(delta.ravel().tolist())
    return output


def build(out):
    water, notices = {}, set()
    files = sorted((RELEASE / "world/vectors").glob("*/batch-*/views.parquet"))
    files.append(EXTRA / "finnish/views.parquet")
    for i, path in enumerate(files):
        notices.add(path.with_name("NOTICE.txt").read_text().strip())
        table = gpd.read_parquet(
            path, columns=["light_id", "kind", "visibility_nm", "colour", "geometry"]
        )
        for r in table[table.kind == "visible"].itertuples():
            rings = compress(r.geometry)
            if rings:
                water.setdefault(r.light_id, {}).setdefault(
                    str(int(r.visibility_nm)), []
                ).append([r.colour or "W", rings])
        if i % 30 == 0:
            print(i, len(files), len(water), flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"water": water, "notices": sorted(notices)}, separators=(",", ":"))
    )
    print(len(water), "geometries grouped by light", len(notices), "source notices")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    build(parser.parse_args().out)
