"""Collect same-season Copernicus Sentinel-2 L2A Collection 1 windows."""

import argparse
import concurrent.futures
import json
import time
from datetime import date

import numpy as np
import rasterio
import requests
from rasterio.warp import transform
from rasterio.windows import Window

from .inputs import ENV, PILOT, RAW, dump, positions, read_window, save_window

ENDPOINT = "https://earth-search.aws.element84.com/v1/search"
BANDS = ["green", "nir", "scl"]


def catalog(folder, year, x, y, legacy):
    path = folder / (f"{year}_legacy.json" if legacy else f"{year}.json")
    if path.exists():
        doc = json.loads(path.read_text())
        if (doc["lon"], doc["lat"]) != (x, y):
            raise ValueError("position changed")
        return doc["features"]
    dates = ("05-01", "09-30") if y >= 0 else ("01-01", "04-30")
    params = {
        "collections": "sentinel-2-l2a" if legacy else "sentinel-2-c1-l2a",
        "limit": 14,
        "datetime": f"{year}-{dates[0]}T00:00:00Z/{year}-{dates[1]}T23:59:59Z",
        "bbox": f"{x - 0.0001},{y - 0.0001},{x + 0.0001},{y + 0.0001}",
        "sortby": "+properties.eo:cloud_cover",
    }
    for trial in range(3):
        try:
            res = requests.get(ENDPOINT, params=params, timeout=30)
            res.raise_for_status()
            doc = res.json()
            break
        except (requests.RequestException, ValueError):
            if trial == 2:
                raise
            time.sleep(2**trial)
    features = []
    for f in doc["features"]:
        p = f["properties"]
        if p["s2:processing_baseline"] == "05.09":
            continue
        features.append(
            {
                "id": f["id"],
                "utc": p["datetime"],
                "baseline": p["s2:processing_baseline"],
                "applied": p.get("earthsearch:boa_offset_applied", False),
                "epsg": p["proj:epsg"],
                "cloud": p["eo:cloud_cover"],
                "assets": {b: f["assets"][b] for b in BANDS},
            }
        )
    dump(
        path,
        {"url": res.url, "lon": x, "lat": y, "matched": doc["numberMatched"], "features": features},
    )
    return features


def crop(f, x, y, key):
    x1, y1 = transform(4326, f["epsg"], [x], [y])
    bands = {}
    row0 = col0 = ulx = uly = None
    with rasterio.Env(**ENV):
        for b in ("scl", "green", "nir"):
            a = f["assets"][b]
            size = 20 if b == "scl" else 10
            with rasterio.open(a["href"]) as ds:
                if (
                    ds.crs.to_epsg() != f["epsg"]
                    or ds.res != (size, size)
                    or not np.allclose(
                        list(ds.transform)[:6], a["proj:transform"][:6], atol=1e-5, rtol=0
                    )
                ):
                    raise ValueError("georeferencing mismatch")
                i, j = ds.index(x1[0], y1[0])
                h = 820 // size
                row, col = (i - h, j - h) if b == "scl" else (2 * row0, 2 * col0)
                if min(row, col) < 0 or row + 2 * h > ds.height or col + 2 * h > ds.width:
                    raise ValueError("tile edge")
                win = Window(col, row, 2 * h, 2 * h)
                t = ds.window_transform(win)
                if b == "scl":
                    row0, col0, ulx, uly = row, col, t.c, t.f
                if (t.c, t.f) != (ulx, uly):
                    raise ValueError("misaligned grids")
                z = ds.read(1, window=win)
                if b == "scl":
                    z = z.repeat(2, 0).repeat(2, 1)
                    if np.isin(z, [4, 5, 6]).mean() < 0.8:
                        raise ValueError("clouds_or_missing_scl")
                bands[b] = z
    return (
        np.stack([bands[b] for b in BANDS]),
        {
            "site_id": key,
            "id": f["id"],
            "lon": x,
            "lat": y,
            "xy": [x1[0], y1[0]],
            "epsg": f["epsg"],
            "utc": f["utc"],
            "affine": list(t)[:6],
            "bands": BANDS,
            "offset_applied": f.get("applied", False),
            "scaling": {b: f["assets"][b]["raster:bands"][0] for b in BANDS},
        },
    )


def one_year(key, year, x, y, quota, legacy):
    folder = RAW / "s2" / key
    folder.mkdir(exist_ok=True, parents=True)
    features = catalog(folder, year, x, y, legacy)
    chosen = []
    primary = folder / f"{year}_log.json"
    if legacy and primary.exists():
        for scene, state in json.loads(primary.read_text()):
            if state == "saved":
                _, meta = read_window(folder / (scene + ".npz"))
                chosen.append(date.fromisoformat(meta["utc"][:10]))
    prior = len(chosen)
    attempted = []
    for f in features:
        day = date.fromisoformat(f["utc"][:10])
        if any(abs((day - d).days) < 10 for d in chosen):
            continue
        if len(chosen) >= quota or len(attempted) >= quota + 6:
            break
        path = folder / (f["id"] + ".npz")
        try:
            if not path.exists():
                z, meta = crop(f, x, y, key)
                save_window(path, z, meta)
            else:
                _, meta = read_window(path)
                if (meta["lon"], meta["lat"]) != (x, y):
                    raise ValueError("position changed")
            chosen.append(day)
            attempted.append([f["id"], "saved"])
        except (ValueError, rasterio.errors.RasterioError) as e:
            attempted.append([f["id"], str(e)[:250]])
    dump(folder / (f"{year}_legacy_log.json" if legacy else f"{year}_log.json"), attempted)
    return len(chosen) - prior


def run(keys, years, quota, jobs, legacy=False):
    df = positions().loc[keys]
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        queue = {
            pool.submit(one_year, k, year, r.lon, r.lat, quota, legacy): (k, year)
            for k, r in df.iterrows()
            for year in years
        }
        saved = 0
        errors = {}
        for n, job in enumerate(concurrent.futures.as_completed(queue), 1):
            try:
                saved += job.result()
            except (requests.RequestException, ValueError, OSError, KeyError) as ex:
                errors[str(queue[job])] = repr(ex)[:250]
            if n % 10 == 0 or n == len(queue):
                print(
                    n, len(queue), "site-years", saved, "scenes", len(errors), "errors", flush=True
                )
        if errors:
            print(list(errors.items())[:10])
            raise RuntimeError("Incomplete STAC queries, rerun to resume")


def international():
    d = positions().reset_index()
    d = d[
        (d.kind == "wikidata")
        & d.p571.between(1300, 1913)
        & d.dissolution_claim.eq(False)
        & d.country.notna()
    ]
    first = d.sort_values(["p571", "site_id"]).drop_duplicates("country")
    return [key for key in first.site_id if key not in PILOT]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--quota", type=int, default=4)
    parser.add_argument("--years", nargs="+", type=int, default=list(range(2018, 2027)))
    parser.add_argument("--sites", nargs="+", default=list(PILOT))
    parser.add_argument("--international", action="store_true")
    parser.add_argument("--legacy", action="store_true")
    a = parser.parse_args()
    if a.international:
        a.sites = international()
    run(a.sites, a.years, a.quota, a.jobs, a.legacy)
