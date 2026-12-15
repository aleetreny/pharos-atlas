"""Deterministic shore proxies. Distances are to classified water, never cliff crests."""

import argparse
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from scipy import ndimage

from .inputs import OUT, RAW, positions, read_window, window_file


def axes(shape, meta):
    """Horizontal coordinates of native pixel centres relative to the fixed position."""
    a, b, c, d, e, f = meta["affine"]
    if b or d or a <= 0 or e >= 0:
        raise ValueError("expected a north-up grid")
    if meta["epsg"] == 4326:
        y0, x0 = meta["lat"], meta["lon"]
        lat = np.deg2rad(y0)
        v = 1 - 0.00669437999014 * np.sin(lat) ** 2
        u = 6378137 * np.pi / 180
        dx = u * np.cos(lat) / np.sqrt(v)
        dy = u * (1 - 0.00669437999014) / v**1.5
    else:
        x0, y0 = meta["xy"]
        dx = dy = 1.0
    return (
        (c + (np.arange(shape[1]) + 0.5) * a - x0) * dx,
        (f + (np.arange(shape[0]) + 0.5) * e - y0) * dy,
    )


def dsm(z, meta):
    """Horn 3x3 slope on the native DSM, metres in both axes."""
    x, y = axes(z.shape, meta)
    i, j = np.abs(y).argmin(), np.abs(x).argmin()
    if min(i, j, len(y) - i - 1, len(x) - j - 1) < 1:
        return {"dem_status": "edge"}
    block = z[i - 1 : i + 2, j - 1 : j + 2].astype(float)
    if (
        not np.isfinite(block).all()
        or np.any(block == meta.get("nodata"))
        or block.min() < -500
        or block.max() > 9000
    ):
        return {"dem_status": "invalid"}
    if not np.any(block):
        return {"dem_status": "flat_zero", "dsm_m": 0.0, "zero_posts": 9}
    wx = np.array([1.0, 2.0, 1.0]) / 8.0
    gx = wx @ (block[:, 2] - block[:, 0]) / (x[1] - x[0])
    gy = wx @ (block[0, :] - block[2, :]) / (y[0] - y[1])
    return {
        "dem_status": "ok",
        "dsm_m": block[1, 1],
        "slope_deg": np.degrees(np.arctan(np.hypot(gx, gy))),
        "zero_posts": int(np.sum(block == 0)),
    }


def shore(water, valid, meta):
    """4-connected water touching the crop perimeter; use real wet/dry interfaces only."""
    x, y = axes(water.shape, meta)
    if min(water.shape) < 3:
        return {"status": "edge"}
    dx, dy = x[1] - x[0], y[0] - y[1]
    i, j = np.abs(y).argmin(), np.abs(x).argmin()
    margin = min(-x[0] + dx / 2, x[-1] + dx / 2, y[0] + dy / 2, -y[-1] + dy / 2)
    if margin < 15:
        return {"status": "edge"}
    if not valid[i, j]:
        return {"status": "unknown_at_site"}
    lab, count = ndimage.label(water & valid)
    if not count:
        return {"status": "no_water"}
    connected = np.zeros(count + 1, dtype=bool)
    connected[lab[[0, -1], :]] = True
    connected[lab[:, [0, -1]]] = True
    connected[0] = False
    large = np.bincount(lab.ravel()) * dx * dy >= 40000.0
    wet = (large & connected)[lab]
    if not wet.any():
        return {"status": "no_large_open_patch"}
    if water[i, j] and not wet[i, j]:
        return {"status": "other_water_at_site"}
    dry = valid & ~water
    r, c = np.nonzero((wet[1:] & dry[:-1]) | (wet[:-1] & dry[1:]))
    u, v = np.nonzero((wet[:, 1:] & dry[:, :-1]) | (wet[:, :-1] & dry[:, 1:]))
    if len(r) + len(u) == 0:
        return {"status": "no_interface"}
    # Closest points on the common edges of wet/dry pixel pairs.
    east = np.r_[np.sign(x[c]) * np.maximum(0, np.abs(x[c]) - dx / 2), x[v] + dx / 2]
    north = np.r_[y[r] - dy / 2, np.sign(y[u]) * np.maximum(0, np.abs(y[u]) - dy / 2)]
    dist = np.hypot(east, north)
    k = dist.argmin()
    if dist[k] + max(dx, dy) > margin or dist[k] > 750:
        return {"status": "outside_search"}
    if not valid.all():
        ri, ci = np.where(~valid)
        nearest = np.hypot(x[ci], y[ri]).min()
        if nearest <= dist[k] + max(dx, dy):
            return {"status": "obscured"}
    return {
        "status": "water_at_site" if wet[i, j] else "land",
        "signed_m": (-1 if wet[i, j] else 1) * dist[k],
        "east_m": east[k],
        "north_m": north[k],
    }


def land_cover(layer, z, meta):
    if layer.startswith("wc"):
        return shore(z == 80, (z > 0) & (z != 70), meta)
    return shore(z == 1, np.isin(z, [1, 2, 4, 5, 7, 8, 11]), meta)


def reflectance(z, meta):
    green, nir, scl = z

    def scale(a, b):
        band = meta["scaling"][b]
        offset = 0 if meta.get("offset_applied") else band.get("offset", 0)
        return a.astype(float) * band["scale"] + offset

    g, n = scale(green, "green"), scale(nir, "nir")
    present = (green != 0) & (nir != 0) & (g + n > 0.01)
    valid = present & ~ndimage.binary_dilation(~np.isin(scl, [4, 5, 6]), iterations=2)
    ndwi = np.divide(g - n, g + n, out=np.full_like(g, np.nan), where=valid)
    return ndwi, valid


def scenes():
    from .tides import predict
    from .transects import profile

    tides = pd.read_parquet(OUT / "tides.parquet")
    anchors = pd.read_parquet(OUT / "wc21.parquet").set_index("site_id")
    records = []
    for p in sorted((RAW / "s2").glob("*/*.npz")):
        z, m = read_window(p)
        ndwi, valid = reflectance(z, m)
        scale = m["scaling"]["green"]
        offset = 0 if m.get("offset_applied") else scale.get("offset", 0)
        # A majority of negative green reflectances among nonzero DN values
        # is inconsistent with the nominal offset. Keep the raw data for QA.
        green = z[0]
        fraction = (
            float(np.mean(green[green > 0] * scale["scale"] + offset < 0)) if green.any() else 1.0
        )
        item = {
            "site_id": m["site_id"],
            "utc": m["utc"],
            "scene": m["id"],
            "year": int(m["utc"][:4]),
            "collection": "c1" if m["id"].split("_")[1].startswith("T") else "legacy",
            "green_negative": fraction,
            "valid_fraction": valid.mean(),
        }
        if fraction > 0.5:
            records.append(dict(status="radiometry_review", **item))
            continue
        item.update(shore(ndwi > 0, valid, m))
        item.update(profile(ndwi, m, anchors.loc[m["site_id"]]))
        for threshold, label in [(-0.1, "minus"), (0.1, "plus")]:
            other = shore(ndwi > threshold, valid, m)
            item[label + "_m"] = other.get("signed_m", np.nan)
        records.append(item)
    obs = pd.DataFrame(records)
    for key, part in obs.groupby("site_id"):
        obs.loc[part.index, "tide_m"] = predict(tides.loc[key], part.utc.tolist())
    assert not obs.duplicated(["site_id", "scene"]).any()
    obs.to_parquet(OUT / "scenes.parquet", index=False)
    print("scenes", len(obs), obs.status.value_counts().to_dict(), flush=True)


def subset(task):
    layer, rows = task
    records = []
    for key, lon, lat in rows:
        path = window_file(layer, key)
        if not path.is_file():
            records.append(
                dict(site_id=key, **{("dem_status" if layer == "dem" else "status"): "no_window"})
            )
            continue
        z, meta = read_window(path)
        if (key, lon, lat) != (meta["site_id"], meta["lon"], meta["lat"]):
            raise ValueError(f"position mismatch {key}")
        result = dsm(z, meta) if layer == "dem" else land_cover(layer, z, meta)
        records.append(dict(site_id=key, **result))
    return records


def measure(layers, jobs):
    rows = list(positions()[["lon", "lat"]].itertuples(name=None))
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for layer in layers:
            if layer == "scenes":
                scenes()
                continue
            if not (RAW / (layer + "_missing.json")).exists():
                raise ValueError(f"incomplete batch {layer}")
            tasks = [(layer, rows[i : i + 150]) for i in range(0, len(rows), 150)]
            df = pd.DataFrame([r for chunk in pool.map(subset, tasks) for r in chunk])
            df.to_parquet(OUT / (layer + ".parquet"), index=False)
            print(
                layer,
                df["dem_status" if layer == "dem" else "status"].value_counts().to_dict(),
                flush=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("layers", nargs="+")
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    measure(args.layers, args.jobs)
