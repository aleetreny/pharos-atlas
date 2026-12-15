"""Local COG cache and cropped mosaics, preserving Copernicus variable spacing."""

import hashlib
import math
import time
from bisect import bisect_right
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import rasterio
import requests

RAW = Path("data/raw/optics")
OUT = Path("data/processed/optics")
HOST = "https://copernicus-dem-{}m.s3.amazonaws.com/"
NOTICE = (
    "produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence "
    "and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; "
    "all rights reserved."
)
INDEXES = {
    30: ("tileList.txt", "10604e3052c98a09e9216f1a8f0a555a04148419757575f783d4937fd44316dc"),
    90: ("tileList90.txt", "e5a5efe088e70506bc1007d22006bdcb09b0ec03177b62f9652363c13f49ed97"),
}


def sha256(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def fetch(url, path, offline=False):
    if path.is_file():
        return
    if offline:
        raise FileNotFoundError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(3):
        with NamedTemporaryFile(dir=path.parent, delete=False) as file:
            tmp = Path(file.name)
        try:
            with requests.get(url, stream=True, timeout=(10, 60)) as response:
                response.raise_for_status()
                md5 = hashlib.md5(usedforsecurity=False)
                with tmp.open("wb") as file:
                    for chunk in response.iter_content(1 << 20):
                        md5.update(chunk)
                        file.write(chunk)
                tag = response.headers.get("ETag", "").strip('"')
                if len(tag) == 32 and md5.hexdigest() != tag:
                    raise OSError(f"S3 ETag mismatch: {url}")
            tmp.replace(path)
            return
        except (OSError, requests.RequestException):
            if attempt == 2:
                raise
            time.sleep(2**attempt)
        finally:
            tmp.unlink(missing_ok=True)


def tile_name(south, west):
    west = (west + 180) % 360 - 180
    y, x = ("S" if south < 0 else "N"), ("W" if west < 0 else "E")
    return f"Copernicus_DSM_COG_10_{y}{abs(south):02d}_00_{x}{abs(west):03d}_00_DEM"


def width(south):
    band = bisect_right((50, 60, 70, 80, 85), abs(south + 0.5))
    return (3600, 2400, 1800, 1200, 720, 360)[band]


@lru_cache(maxsize=8)
def read_tile(path, south, west):
    with rasterio.open(path) as ds:
        w = width(south)
        expected = rasterio.Affine(1 / w, 0, west - 0.5 / w, 0, -1 / 3600, south + 1 + 0.5 / 3600)
        if (
            ds.shape != (3600, w)
            or ds.count != 1
            or ds.crs.to_epsg() != 4326
            or not ds.transform.almost_equals(expected, precision=1e-9)
        ):
            raise ValueError(f"Unexpected georeferencing: {path}")
        data = ds.read(1, masked=True).astype("float32", copy=False).filled(np.nan)
        data[(data < -500) | (data > 9000)] = np.nan
        return data


class Terrain:
    def __init__(self, offline=False):
        self.offline = offline
        self.files = {}
        self.ocean = set()
        self.index = {}
        for size, (name, expected) in INDEXES.items():
            path = RAW / name
            url = HOST.format(size) + "tileList.txt"
            fetch(url, path, offline)
            if sha256(path) != expected:
                raise OSError(f"Coverage index changed, verify before use: {url}")
            self.files[name] = {"url": url, "sha256": expected}
            self.index[size] = set(path.read_text().splitlines())

    def tile(self, south, west):
        name = tile_name(south, west)
        if name not in self.index[30]:
            if name.replace("_10_", "_30_", 1) in self.index[90]:
                raise ValueError(f"GLO-30 missing on land: {name}")
            self.ocean.add(name)
            return None
        path = RAW / (name + ".tif")
        url = HOST.format(30) + f"{name}/{path.name}"
        fetch(url, path, self.offline)
        if path.name not in self.files:
            self.files[path.name] = {"url": url, "sha256": sha256(path), "bytes": path.stat().st_size}
        return read_tile(path, south, (west + 180) % 360 - 180)

    def sample(self, lon, lat):
        """Nearest native post, including transitions in latitude and width."""
        band, y = divmod(math.floor(-lat * 3600 + 0.5), 3600)
        south = -band - 1
        west, x = divmod(math.floor(lon * width(south) + 0.5), width(south))
        tile = self.tile(south, west)
        return 0.0 if tile is None else float(tile[y, x])

    def mosaic(self, lon, lat, knots):
        """knots hold unwrapped offsets (lon, lat) in degrees from the light.

        Rows have a common latitude pitch, but potentially different longitude
        pitches. Each row's index maps longitude offsets to native pixel centers.
        """
        x0 = lon + knots[..., 0].min()
        x1 = lon + knots[..., 0].max()
        y0 = math.floor(-(lat + knots[..., 1].max()) * 3600) - 1
        y1 = math.ceil(-(lat + knots[..., 1].min()) * 3600) + 2
        if y0 < -90 * 3600 or y1 > 90 * 3600:
            raise ValueError("Footprint crosses pole")
        rows = np.empty((y1 - y0, 2), dtype=np.float64)
        bands = range(y0 // 3600, (y1 - 1) // 3600 + 1)
        pitch = math.ceil((x1 - x0) * max(width(-b - 1) for b in bands)) + 5
        data = np.zeros((len(rows), pitch), dtype=np.float32)
        for band in bands:
            south = -band - 1
            w = width(south)
            top = band * 3600
            a, b = max(y0, top), min(y1, top + 3600)
            sl = slice(a - y0, b - y0)
            left, right = math.floor(x0 * w) - 1, math.ceil(x1 * w) + 2
            rows[sl] = (w, lon * w - left)
            for west in range(left // w, (right - 1) // w + 1):
                tile = self.tile(south, west)
                if tile is None:
                    continue
                x = west * w
                l, r = max(left, x), min(right, x + w)
                data[sl, l - left : r - left] = tile[a - top : b - top, l - x : r - x]
        return data, rows, -lat * 3600 - y0
