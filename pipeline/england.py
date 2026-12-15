"""External coastal check on the fixed GB sample. No hazard prediction for any property."""

from pathlib import Path
from urllib.parse import urlencode
from zipfile import ZipFile
import time
import numpy as np
import pandas as pd
import geopandas as gpd
import shapely as sh
from .sources import fetch, OUT, RAW, write, sha

ROOT = OUT / "research_only/england"
HOST = "https://environment.data.gov.uk/"
DATA = "api/file/download?fileDataSetId=76509b7e-15e3-40ac-ac5c-bcc2fce4e71a&fileName=National_Coastal_Erosion_Risk_Mapping_NCERM_National_2024.gpkg.zip"
WCS = "spatialdata/lidar-composite-digital-terrain-model-dtm-1m/wcs?"
COV = "13787b9a-26a4-4775-8523-806d13af58fc__Lidar_Composite_Elevation_DTM_1m"
NOTICE = "Environment Agency, research only pending rights"
SCENARIOS = [
    f"{p}_{y}_{c}CC" for p in ("SMP", "NFI") for y in (2055, 2105) for c in (0, 70, 95)
]
ARCHIVE = RAW / "england/ncerm.gpkg.zip"


def positions():
    d = pd.read_parquet(OUT / "coast/coast.parquet")
    g = d[d.country == "GB"].copy()
    return gpd.GeoDataFrame(
        g, geometry=gpd.points_from_xy(g.lon, g.lat), crs=4326
    ).to_crs(27700)


def comparison():
    ROOT.mkdir(parents=True, exist_ok=True)
    path = fetch("england/ncerm.gpkg.zip", HOST + DATA, NOTICE, attempts=1, timeout=300)
    if sha(path) != "8e582c814f08af35d79dd0d3fde4af1ad180397432c25f64f7379c2bb25ccd8c":
        raise ValueError("Check NCERM vintage")
    with ZipFile(path) as z:
        (name,) = z.namelist()
        if Path(name).name != name or not name.endswith(".gpkg"):
            raise ValueError("Unexpected filename")
        db = z.extract(name, path.parent)
    g = positions()
    data = []
    for scenario in SCENARIOS:
        coast = gpd.read_file(db, layer="NCERM_" + scenario, columns=["published"])
        if (
            coast.crs.to_epsg() != 27700
            or not coast.is_valid.all()
            or set(coast.published.astype(str)) - {"2026", "0"}
        ):
            raise ValueError(scenario)
        # Include point and the 8 vertices of a 30 m ring separately.
        coast = coast[coast.published.astype(str) == "2026"]
        tree = sh.STRtree(coast.geometry.array)
        pts = g.geometry.array
        indices, dist = tree.query_nearest(pts, return_distance=True, all_matches=False)
        if not np.array_equal(np.sort(indices[0]), np.arange(len(pts))):
            raise ValueError("Unmatched point")
        offset = np.arange(8) * np.pi / 4
        xx = g.geometry.x.to_numpy()[:, None] + np.cos(offset) * 30
        yy = g.geometry.y.to_numpy()[:, None] + np.sin(offset) * 30
        hits = tree.query(sh.points(xx.flatten(), yy.flatten()), predicate="intersects")
        counts = np.isin(np.arange(xx.size), hits[0]).reshape(xx.shape).sum(axis=1)
        data.append(
            pd.DataFrame(
                dict(
                    site_id=g.index,
                    scenario=scenario,
                    polygon_gap_m=dist[np.argsort(indices[0])],
                    ring_hits=counts,
                )
            )
        )
    panel = pd.concat(data, ignore_index=True)
    panel = panel[
        panel.groupby("site_id").polygon_gap_m.transform("min").le(2000)
    ].copy()
    panel["inside"] = panel.polygon_gap_m.eq(0)
    panel.to_parquet(ROOT / "scenarios.parquet", index=False)
    return panel


def dtm(x, y):
    x, y = round(x), round(y)
    url = (
        HOST
        + WCS
        + urlencode(
            dict(
                service="WCS",
                request="GetCoverage",
                version="2.0.1",
                coverageId=COV,
                format="image/tiff",
                subset=[f"E({x - 320},{x + 320})", f"N({y - 320},{y + 320})"],
            ),
            doseq=True,
        )
    )
    key = f"england/tiles/{x}_{y}.tif"
    if not (RAW / key).exists():
        # One WCS stream. Back off for at least five minutes after an HTTP 429.
        ready = ROOT / "resume_at.txt"
        if ready.exists():
            time.sleep(max(0, float(ready.read_text()) - time.time()))
        time.sleep(7)
    p = fetch(key, url, NOTICE, attempts=1, timeout=40)
    import rasterio

    with rasterio.open(p) as ds:
        if (
            ds.shape != (640, 640)
            or ds.crs.to_epsg() != 27700
            or ds.count != 1
            or tuple(ds.bounds) != (x - 320, y - 320, x + 320, y + 320)
        ):
            raise ValueError("Unverified DTM")
        return ds.read(1, masked=True).filled(np.nan), sha(p)


def collect(*, offline=False):
    panel = comparison()
    sites = positions().loc[sorted(set(panel.site_id))]
    print(len(sites), "sites", flush=True)
    failed = {}
    consecutive = 0
    stopped = None
    for i, (k, p) in enumerate(sites.geometry.items()):
        tile = RAW / "england/tiles" / f"{round(p.x)}_{round(p.y)}.tif"
        if (offline or stopped) and not tile.exists():
            failed[k] = stopped or "not_cached"
            continue
        try:
            dtm(p.x, p.y)
            consecutive = 0
        except OSError as err:
            failed[k] = str(err)[:130]
            print(k, failed[k], flush=True)
            consecutive += 1
            if "429" in str(err):
                (ROOT / "resume_at.txt").write_text(str(time.time() + 300))
                stopped = "rate_limit"
            if consecutive >= 5 or "403" in str(err):
                stopped = "service_paused"
        if (i + 1) % 20 == 0:
            print(i + 1, flush=True)
    write(ROOT / "errors.json", failed)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true")
    collect(offline=parser.parse_args().offline)
