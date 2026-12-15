"""Vectorize all connected polar cells, retaining multiple lobes and holes."""

import itertools
from pathlib import Path

import geopandas as gpd
import numpy as np
import shapely as sh
from rasterio.features import shapes
from shapely.affinity import translate
from shapely.geometry import MultiPolygon, Polygon, box

from .dem import NOTICE
from .engine import GEOD


def polygon_parts(geom):
    if geom.is_empty:
        return
    if geom.geom_type == "Polygon":
        yield geom
    elif hasattr(geom, "geoms"):
        for part in geom.geoms:
            yield from polygon_parts(part)


def valid_multi(polys):
    geom = MultiPolygon(polys)
    if not geom.is_valid:
        repaired = sh.make_valid(geom)
        geom = MultiPolygon(list(polygon_parts(repaired)))
    if not geom.is_valid or geom.is_empty:
        raise ArithmeticError("Invalid polygon after repair")
    return geom


def wrap(geom):
    xmin, _, xmax, _ = geom.bounds
    if -180 <= xmin and xmax <= 180:
        return geom
    parts = []
    for dx in (-360, 0, 360):
        clip = geom.intersection(box(dx - 180, -90, dx + 180, 90))
        parts.extend(polygon_parts(translate(clip, xoff=-dx)))
    return valid_multi(parts)


def vectorize(mask, edges, step, lon, lat):
    """Polygonize in polar space, restore skipped angular and radial vertices.

    Edges shared by adjacent rays are projected with identical coordinates.
    Canonicalizing 360 to 0 closes the north seam without a sliver.
    """
    values = mask.astype(np.uint8)
    parts = []
    for feature, _ in shapes(values, mask=mask, connectivity=4):
        rings = []
        for coords in feature["coordinates"]:
            # GDAL skips points on straight runs in pixel space. Angular runs
            # are circular arcs in the output, not chords across the sea.
            ring = [coords[0]]
            for (r0, a0), (r1, a1) in itertools.pairwise(coords):
                if a0 != a1:
                    da = 1 if a1 > a0 else -1
                    ring.extend((r1, a) for a in range(int(a0) + da, int(a1), da))
                elif abs(r1 - r0) * step > 2000:
                    # Use an absolute distance grid to match shared boundaries.
                    dr = max(1, int(2000 / step))
                    low, high = sorted((int(r0), int(r1)))
                    points = range((low // dr + 1) * dr, high, dr)
                    ring.extend(
                        (r, a1) for r in (points if r1 > r0 else reversed(points))
                    )
                ring.append((r1, a1))
            rings.append(ring)
        parts.append(Polygon(rings[0], rings[1:]))

    def project(xy):
        d = xy[:, 0] * step
        a = edges[xy[:, 1].astype(int)] % 360
        x, y, _ = GEOD.fwd(np.full_like(d, lon), np.full_like(d, lat), a, d)
        x = lon + ((x - lon + 180) % 360 - 180)
        x[d == 0], y[d == 0] = lon, lat
        return np.column_stack((x, y))

    if not parts:
        raise ValueError("Empty footprint")
    wgs = sh.transform(MultiPolygon(parts), project)
    geom = wrap(valid_multi(list(wgs.geoms)))
    return sh.orient_polygons(geom)


def write_vectors(features, folder: Path, maxzoom=10, extent=16384, display_grid_m=0.0):
    """Write full-resolution GeoParquet/FlatGeobuf and display-only vector tiles."""
    full = gpd.GeoDataFrame(features, crs=4326)
    if not full.is_valid.all() or full.is_empty.any() or not full.fid_opt.is_unique:
        raise ArithmeticError("Invalid feature collection")
    full.to_parquet(folder / "views.parquet", index=False, compression="zstd")
    full.to_file(folder / "views.fgb", driver="FlatGeobuf", index=False)
    expected = full.set_index("fid_opt").geometry.sort_index()
    for name, read in [
        ("views.parquet", gpd.read_parquet),
        ("views.fgb", gpd.read_file),
    ]:
        data = read(folder / name)
        actual = data.set_index("fid_opt").geometry.sort_index()
        if (
            data.crs.to_epsg() != 4326
            or not actual.index.equals(expected.index)
            or not actual.is_valid.all()
            or not sh.equals_exact(actual.array, expected.array, 0).all()
        ):
            raise ArithmeticError(f"{name} failed round trip")
    # MVT geometry is quantized. Verify the number of nonempty feature IDs
    # that survive tiling, rather than assuming equality to the reference.
    path = folder / "views.pmtiles"
    display = full[
        ["fid_opt", "light_id", "kind", "visibility_nm", "colour", "geometry"]
    ]
    if full.total_bounds[1] < -85.0511287 or full.total_bounds[3] > 85.0511287:
        display = display.clip(
            box(-180, -85.0511287, 180, 85.0511287), keep_geom_type=True
        )
    if display_grid_m:
        display = display.to_crs(3857).copy()
        display.geometry = sh.set_precision(display.geometry.array, display_grid_m)
        display = display[~display.is_empty]
    options = {
        "DESCRIPTION": f"PharosAtlas. Experimental, not for navigation. {NOTICE}",
        "MINZOOM": "8",
        "MAXZOOM": str(maxzoom),
        "MAX_SIZE": "10000000",
        "MAX_FEATURES": "100000",
        "EXTENT": str(extent),
        "BUFFER": "0",
        "SIMPLIFICATION": "0",
    }
    display.to_file(
        path, layer="optics", driver="PMTiles", dataset_options=options, index=False
    )
    zooms = {}
    for zoom in range(8, maxzoom + 1):
        tiles = gpd.read_file(path, layer="optics", zoom_level=zoom)
        if (
            tiles.empty
            or tiles.crs.to_epsg() != 3857
            or not tiles.is_valid.all()
            or tiles.is_empty.any()
            or not set(tiles.fid_opt) <= set(expected.index)
        ):
            raise ValueError(f"Unreadable or invalid PMTiles at z{zoom}")
        zooms[zoom] = {"fragments": len(tiles), "ids": tiles.fid_opt.nunique()}
    return {
        "features": len(full),
        "vertices": int(sh.get_num_coordinates(full.geometry.array).sum()),
        "pmtiles_maxzoom": maxzoom,
        "extent": extent,
        "display_grid_m": display_grid_m,
        "zooms": zooms,
        "pmtiles_fragments": len(tiles),
        "pmtiles_invalid_fragments": int((~tiles.is_valid).sum()),
        "pmtiles_missing_ids": sorted(set(expected.index) - set(tiles.fid_opt)),
    }
