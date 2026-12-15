"""Encode GSHHG as a small overview, an intermediate chart and local 10° sheets.

Filled rings alternate land, lake, island and pond. Shorelines are clipped
separately from fills, so cell edges never become coastlines. No external API.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pyogrio
import shapely

WORLD = (-180, -89.99, 180, 89.99)
LEVELS = [("l", 0.038, 2000), ("i", 0.006, 10000), ("f", 0.00055, 40000)]


def varints(values):
    out = bytearray()
    for v in values:
        v = int(v)
        v = (v << 1) ^ (v >> 63)
        while v > 127:
            out.append((v & 127) | 128)
            v >>= 7
        out.append(v)
    return out


def deltas(xy, scale):
    q = np.rint(xy * scale).astype(np.int64)
    keep = np.ones(len(q), bool)
    keep[1:] = np.any(np.diff(q, axis=0) != 0, axis=1)
    q = q[keep]
    return np.vstack([q[:1], np.diff(q, axis=0)])


def parts(g, kind):
    if g.is_empty:
        return
    if g.geom_type == kind:
        yield g
    elif hasattr(g, "geoms"):
        for piece in g.geoms:
            yield from parts(piece, kind)


def land(folder, res, tol):
    result = []
    for layer in range(1, 6):  # L5 is the Antarctic ice front, L6 duplicates it.
        src = folder / f"GSHHS_shp/{res}/GSHHS_{res}_L{layer}.shp"
        arr = pyogrio.read_dataframe(src, columns=[]).geometry.values
        # Leave the smallest lakes and their nested islands to local sheets.
        # Subpixel lake strokes obscure the larger shores at atlas scale.
        area_limit = 2 * tol**2
        if layer in (2, 3, 4):
            area_limit = {"l": 0.12, "i": 0.009}.get(res, area_limit)
        arr = arr[shapely.area(arr) >= area_limit]
        arr = shapely.simplify(arr, tol, preserve_topology=False)
        arr = shapely.get_parts(arr)
        arr = arr[shapely.get_type_id(arr) == 3]
        # Carry the nesting level alongside each ring through clipping.
        result.extend((g, layer % 2) for g in arr)
    return result


def encode(arr, scale, parity=None):
    buf, count = bytearray(), 0
    for i, shape in enumerate(arr):
        for part in parts(shape, "Polygon" if parity is not None else "LineString"):
            paths = [part.exterior, *part.interiors] if parity is not None else [part]
            for idx, p in enumerate(paths):
                xy = shapely.get_coordinates(p)
                if parity is not None:
                    if shapely.is_ccw(p) != (bool(parity[i]) != bool(idx)):
                        xy = xy[::-1]
                    xy = xy[:-1]
                if not len(xy):
                    continue
                d = deltas(xy, scale)
                if len(d) < (3 if parity is not None else 2):
                    continue
                buf += varints([len(d)])
                buf += varints(d.ravel())
                count += 1
    return varints([count]) + buf


def cells(folder, res, tol, scale):
    data = land(folder, res, tol)
    geo = np.array([g for g, _ in data])
    parity = np.array([v for _, v in data])
    shores = shapely.boundary(geo)
    # GSHHG splits Eurasia at 180° and Antarctica at 0° and 180°.
    # Remove those artificial closing edges before slicing the strokes.
    for i in np.flatnonzero(shapely.bounds(geo)[:, 1] < -89):
        shores[i] = (
            shapely.clip_by_rect(shores[i], -180, -89, 0, 90)
            if geo[i].bounds[0] < 0
            else shapely.clip_by_rect(shores[i], 0, -89, 180, 90)
        )
    tree = shapely.STRtree(geo)
    pad = 2 / scale
    for i in range(36):
        x = i * 10 - 180
        sel = np.sort(tree.query(shapely.box(x - pad, -90, x + 10 + pad, 90)))
        if not len(sel):
            continue
        strips = shapely.clip_by_rect(
            geo[sel], x - pad, WORLD[1], x + 10 + pad, WORLD[3]
        )
        edges = shapely.clip_by_rect(shores[sel], x, WORLD[1], x + 10, WORLD[3])
        st = shapely.STRtree(strips)
        for j in range(18):
            y = j * 10 - 90
            y0, y1 = max(WORLD[1], y - pad), min(WORLD[3], y + 10 + pad)
            at = np.sort(st.query(shapely.box(x - pad, y0, x + 10 + pad, y1)))
            if not len(at):
                continue
            fill = shapely.clip_by_rect(strips[at], -181, y0, 181, y1)
            line = shapely.clip_by_rect(edges[at], -181, y, 181, y + 10)
            a = encode(fill, scale, parity[sel[at]])
            b = encode(line, scale)
            if a == b == b"\0":
                continue
            header = varints(
                v * 1000 for v in (x, max(y, WORLD[1]), x + 10, min(y + 10, WORLD[3]))
            )
            yield f"{i}-{j}", header + a + b


def build(folder, out, level):
    res, tol, scale = LEVELS[level]
    out.mkdir(parents=True, exist_ok=True)
    if level < 2:
        tiles = dict(cells(folder, res, tol, scale))
        buf = varints([scale, len(tiles)]) + b"".join(tiles.values())
        (out / f"coast-{level}.bin").write_bytes(buf)
        print(level, len(tiles), len(buf), flush=True)
        return
    paths = out / "coast"
    paths.mkdir(exist_ok=True)
    names, size = [], 0
    for name, blob in cells(folder, res, tol, scale):
        tile = varints([scale, 1]) + blob
        (paths / f"{name}.bin").write_bytes(tile)
        names.append(name)
        size += len(tile)
    (out / "tiles.json").write_text(json.dumps(names, separators=(",", ":")))
    print(level, len(names), size, flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--gshhg", required=True, type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--level", type=int, choices=range(3))
    args = ap.parse_args()
    for lev in range(3) if args.level is None else [args.level]:
        build(args.gshhg, args.out, lev)
