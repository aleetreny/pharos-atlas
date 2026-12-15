"""Fetch annual Sentinel-2 10 m Land Use / Land Cover water masks (Esri/IO)."""

import argparse
import math
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import rasterio
from rasterio.warp import transform
from rasterio.windows import Window

from .inputs import ENV, PILOT, RAW, dump, positions, save_window, window_file


def grid(y, x):
    if not -80 <= y < 84:
        return None
    zone = min(60, math.floor((180 + x) / 6) + 1)
    band = "CDEFGHJKLMNPQRSTUVWXX"[math.floor((y + 80) / 8)]
    # MGRS special zones in western Norway and Svalbard.
    if band == "V" and 3 <= x < 12:
        zone = 32
    if band == "X" and 0 <= x < 42:
        zone = 31 + 2 * sum(x >= b for b in [9, 21, 33])
    return f"{zone:02}{band}"


def href(tile, year):
    end = f"{year}1231" if year >= 2024 else f"{year + 1}0101"
    return (
        "https://lulctimeseries.blob.core.windows.net/lulctimeseriesv003/"
        f"lc{year}/{tile}_{year}0101-{end}.tif"
    )


def fetch(year, tile, points):
    url = href(tile, year)
    layer = f"lc{year}"
    missing = {}
    for attempt in range(3):
        todo = [(key, x, y) for key, x, y in points if not window_file(layer, key).exists()]
        if not todo:
            return {}
        try:
            with rasterio.Env(**ENV), rasterio.open(url) as src:
                epsg = src.crs.to_epsg()
                if (
                    not epsg
                    or not src.crs.is_projected
                    or src.res != (10, 10)
                    or src.transform.e != -10
                ):
                    raise ValueError("unexpected grid")
                xx, yy = transform(4326, src.crs, [x for _, x, y in todo], [y for _, x, y in todo])
                for (key, x, y), xp, yp in zip(todo, xx, yy):
                    i, j = src.index(xp, yp)
                    if not 0 <= i < src.height or not 0 <= j < src.width:
                        missing[key] = "outside_tile"
                        continue
                    win = Window(j - 80, i - 80, 161, 161).intersection(
                        Window(0, 0, src.width, src.height)
                    )
                    z = src.read(1, window=win)
                    if not np.any(z):
                        missing[key] = "nodata"
                        continue
                    save_window(
                        window_file(layer, key),
                        z,
                        {
                            "year": year,
                            "site_id": key,
                            "lon": x,
                            "lat": y,
                            "xy": [xp, yp],
                            "epsg": epsg,
                            "affine": list(src.window_transform(win))[:6],
                            "window": [win.col_off, win.row_off, win.width, win.height],
                            "url": url,
                        },
                    )
            return missing
        except (rasterio.errors.RasterioError, ValueError, OSError) as e:
            if attempt == 2 or "404" in str(e):
                missing.update(
                    {k: str(e)[:200] for k, _, _ in todo if not window_file(layer, k).exists()}
                )
                break
            time.sleep(attempt + 1)
    return missing


def run(years, jobs, pilot):
    df = positions()
    if pilot:
        df = df.loc[list(PILOT)]
    groups = defaultdict(list)
    for k, r in df.iterrows():
        groups[grid(r.lat, r.lon)].append((k, r.lon, r.lat))
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for year in years:
            layer = f"lc{year}"
            (RAW / layer).mkdir(exist_ok=True)
            missing = {k: "beyond_utm" for k, _, _ in groups.get(None, [])}
            tasks = {}
            for g, rows in groups.items():
                if not g:
                    continue
                todo = [r for r in rows if not window_file(layer, r[0]).exists()]
                for i in range(0, len(todo), 60):
                    part = todo[i : i + 60]
                    tasks[pool.submit(fetch, year, g, part)] = len(part)
            done = 0
            for j, t in enumerate(as_completed(tasks), 1):
                missing.update(t.result())
                done += tasks[t]
                if j % 100 == 0 or j == len(tasks):
                    print(
                        layer, j, len(tasks), done, "processed", len(missing), "missing", flush=True
                    )
            dump(RAW / (layer + ("_pilot" if pilot else "") + "_missing.json"), missing)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--years",
        type=int,
        nargs="+",
        default=[2017, 2025, 2021, 2019, 2023, 2018, 2020, 2022, 2024],
    )
    parser.add_argument("--jobs", type=int, default=14)
    parser.add_argument("--pilot", action="store_true")
    a = parser.parse_args()
    run(a.years, a.jobs, a.pilot)
