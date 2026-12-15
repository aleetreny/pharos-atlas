"""Independent coarse guard against inland lakes. Not suitable as a local shoreline."""

import zipfile

import numpy as np
import pandas as pd
import pyogrio
import requests
import shapely
from scipy.spatial import cKDTree

from .inputs import OUT, RAW, positions
from .waves import xyz

URL = "https://www.soest.hawaii.edu/pwessel/gshhg/gshhg-shp-2.3.7.zip"


def fetch():
    path = RAW / URL.split("/")[-1]
    if not path.exists():
        with requests.get(URL, stream=True, timeout=90) as r:
            r.raise_for_status()
            tmp = path.with_suffix(".partial")
            with tmp.open("wb") as f:
                for block in r.iter_content(1024 * 1024):
                    f.write(block)
            tmp.replace(path)
    with zipfile.ZipFile(path) as z:
        (OUT / "GSHHG_LICENSE.txt").write_bytes(z.read("LICENSE.TXT"))
    return path


def coastline():
    path = fetch()
    # Level 1 polygons only; densify high-resolution shores at <=0.005 deg intervals.
    _, _, wkb, _ = pyogrio.raw.read(
        f"/vsizip/{path.absolute()}/GSHHS_shp/h/GSHHS_h_L1.shp", columns=[]
    )
    sites = positions()
    points = xyz(sites.lat, sites.lon)
    best = np.full(len(sites), np.inf)
    for start in range(0, len(wkb), 5000):
        geom = shapely.from_wkb(wkb[start : start + 5000])
        coords = shapely.get_coordinates(shapely.segmentize(shapely.boundary(geom), 0.005))
        # Artificial meridian cuts are not a coastline.
        lon, lat = coords[(np.abs(coords[:, 0]) < 179.99999) & (np.abs(coords[:, 0]) > 1e-6)].T
        for idx in range(0, len(lat), 500000):
            tree = cKDTree(xyz(lat[idx : idx + 500000], lon[idx : idx + 500000]))
            dist, _ = tree.query(points)
            best = np.minimum(dist, best)
    table = pd.DataFrame(
        {"gshhg_vertex_km": 2 * 6371.0088 * np.arcsin(best / 2)}, index=sites.index
    )
    table.to_parquet(OUT / "ocean.parquet")
    print(table.describe(), (table.gshhg_vertex_km <= 2).sum())


if __name__ == "__main__":
    coastline()
