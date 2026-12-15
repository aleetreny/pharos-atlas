"""Freeze input positions and fetch small georeferenced windows, never whole scenes."""

import argparse
import hashlib
import json
import math
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio.windows import Window

RAW = Path("data/raw/coast")
OUT = Path("data/processed/coast")
OPTICS = Path("data/raw/optics")
ENV = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "GDAL_HTTP_TIMEOUT": 25,
    "GDAL_HTTP_CONNECTTIMEOUT": 8,
    "GDAL_HTTP_MULTIRANGE": "SERIAL",
}
PILOT = (
    "Q2206180",
    "Q2508238",
    "Q3739756",
    "Q5652375",
    "Q8960915",
    "Q15264295",
    "Q5528593",
    "Q6904488",
    "Q5758878",
    "Q12257882",
    "Q245151",
    "Q7193314",
    "Q15197902",
    "Q3067133",
    "Q546122",
    "Q199234",
)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def dump(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    temp = path.with_suffix(".part")
    temp.write_text(
        json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )
    temp.replace(path)


def freeze():
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    wd = OUT.parent / "wikidata.parquet"
    stations = OUT.parent / "classified.parquet"
    paths = [wd, stations, OPTICS / "tileList.txt"]
    hashes = {str(p): digest(p) for p in paths}
    d = pd.read_parquet(wd)
    s = pd.read_parquet(stations)
    s = s[s["class"].isin(["linked", "coastal_candidate"])].copy()
    d = d.rename(columns={"source_id": "site_id"})
    d["kind"] = "wikidata"
    d["dissolution_claim"] = d.p576_all.map(len).gt(0)
    s["site_id"] = s.qid.fillna(s.id)
    s[["id", "site_id", "class", "lat", "lon", "meters"]].to_parquet(
        RAW / "aliases.parquet", index=False
    )
    c = s[s["class"] == "coastal_candidate"].rename(columns={"class": "kind"})
    cols = ["site_id", "kind", "name", "country", "lat", "lon", "p571", "dissolution_claim"]
    sites = pd.concat([d[cols], c.reindex(columns=cols)], ignore_index=True)
    ok = sites.lat.between(-90, 90) & sites.lon.between(-180, 180)
    assert sites.site_id.is_unique and set(s.site_id) <= set(sites[ok].site_id)
    assert all(digest(p) == hashes[str(p)] for p in paths)
    sites.to_parquet(RAW / "positions.parquet", index=False)
    dump(RAW / "snapshot.json", hashes)
    print("positions", len(sites), "with coordinates", ok.sum(), "station mappings", len(s))


def positions():
    df = pd.read_parquet(RAW / "positions.parquet")
    return df[df.lat.between(-90, 90) & df.lon.between(-180, 180)].set_index("site_id")


def tile(lat, lon, layer):
    n = 1 if layer == "dem" else 3
    y, x = math.floor(lat / n) * n, math.floor(lon / n) * n
    a = f"{'N' if y >= 0 else 'S'}{abs(y):02}"
    b = f"{'E' if x >= 0 else 'W'}{abs(x):03}"
    if layer == "dem":
        name = f"Copernicus_DSM_COG_10_{a}_00_{b}_00_DEM"
        return f"https://copernicus-dem-30m.s3.amazonaws.com/{name}/{name}.tif"
    version, year = {"wc21": ("v200", 2021), "wc20": ("v100", 2020)}[layer]
    return (
        f"https://esa-worldcover.s3.eu-central-1.amazonaws.com/{version}/{year}/map/"
        f"ESA_WorldCover_10m_{year}_{version}_{a}{b}_Map.tif"
    )


def window_file(layer, key):
    return RAW / layer / (key.replace(":", "_") + ".npz")


def save_window(path, values, meta):
    tmp = path.with_suffix(".part")
    with tmp.open("wb") as f:
        np.savez_compressed(f, z=values, meta=json.dumps(meta, sort_keys=True))
    tmp.replace(path)


def read_window(path):
    with np.load(path, allow_pickle=False) as blob:
        return blob["z"], json.loads(str(blob["meta"]))


def fetch_tile(layer, url, rows):
    local = OPTICS / url.split("/")[-1]
    errors = {}
    for attempt in range(3):
        todo = [(k, x, y) for k, x, y in rows if not window_file(layer, k).exists()]
        if not todo:
            return {}
        try:
            with rasterio.Env(**ENV), rasterio.open(str(local) if local.is_file() else url) as src:
                if src.crs.to_epsg() != 4326 or not src.transform.is_rectilinear:
                    raise ValueError("unexpected grid")
                for key, x, y in todo:
                    i, j = src.index(x, y)
                    h = 6 if layer == "dem" else 110
                    w = 6 if layer == "dem" else min(540, math.ceil(h / math.cos(math.radians(y))))
                    win = Window(j - w, i - h, 2 * w + 1, 2 * h + 1).intersection(
                        Window(0, 0, src.width, src.height)
                    )
                    z = src.read(1, window=win)
                    if z.shape != (win.height, win.width):
                        raise ValueError("incomplete read")
                    save_window(
                        window_file(layer, key),
                        z,
                        {
                            "url": url,
                            "site_id": key,
                            "lon": x,
                            "lat": y,
                            "affine": list(src.window_transform(win))[:6],
                            "epsg": 4326,
                            "nodata": src.nodata,
                            "window": [win.col_off, win.row_off, win.width, win.height],
                        },
                    )
            return {}
        except (rasterio.errors.RasterioError, ValueError, OSError) as ex:
            errors = {k: str(ex)[:300] for k, _, _ in todo if not window_file(layer, k).exists()}
            if "404" in str(ex):
                break
            time.sleep(0.5 * (attempt + 1))
    return errors


def acquire(layers, pilot, jobs):
    from collections import defaultdict

    dem_tiles = set((OPTICS / "tileList.txt").read_text().split())
    df = positions()
    if pilot:
        df = df.loc[list(PILOT)]
    for layer in layers:
        (RAW / layer).mkdir(parents=True, exist_ok=True)
        groups = defaultdict(list)
        errors = {}
        for key, r in df.iterrows():
            url = tile(r.lat, r.lon, layer)
            if layer == "dem" and Path(url).stem not in dem_tiles:
                errors[key] = "no_tile_in_glo30"
            elif not window_file(layer, key).exists():
                groups[url].append((key, r.lon, r.lat))
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            queue = {
                pool.submit(fetch_tile, layer, u, rows): len(rows) for u, rows in groups.items()
            }
            done = 0
            for i, f in enumerate(as_completed(queue), 1):
                errors.update(f.result())
                done += queue[f]
                if i % 100 == 0 or i == len(queue):
                    print(
                        layer,
                        i,
                        "/",
                        len(groups),
                        "processed",
                        done,
                        "missing",
                        len(errors),
                        flush=True,
                    )
        dump(RAW / (layer + ("_pilot" if pilot else "") + "_missing.json"), errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("layers", nargs="*", choices=["freeze", "wc21", "wc20", "dem"])
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--jobs", type=int, default=10)
    args = parser.parse_args()
    if "freeze" in args.layers:
        freeze()
    acquire([a for a in args.layers if a != "freeze"], args.pilot, args.jobs)
