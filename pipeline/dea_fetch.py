"""Fetch one DEA Coastlines point sample per Australian coastline anchor."""

import json
import time
import math
import pandas as pd
from pyproj import Geod
from .sources import OUT, RAW, fetch

COAST = OUT / "coast"
NOTICE = "Bishop-Taylor, Nanson, Sagar & Lymburner, DEA Coastlines. © Commonwealth of Australia (Geoscience Australia), CC BY 4.0."
SOURCE = "https://knowledge.dea.ga.gov.au/data/product/dea-coastlines/"
WFS = "https://geoserver.dea.ga.gov.au/geoserver/dea/wfs?service=WFS&version=1.1.0&request=GetFeature&typeName=dea:rates_of_change&maxFeatures=1000"
EARTH = Geod(ellps="WGS84")


def anchors():
    s = pd.read_parquet(COAST / "coast.parquet")
    a = pd.read_parquet(COAST / "annual.parquet")
    s = s[s.country.eq("AU") & s.series_ok].copy()
    land = a[
        a.source.eq("lc")
        & a.year.between(2017, 2025)
        & a.status.eq("land")
        & a.site_id.isin(s.index)
    ]
    v = land[land.year.ge(2023)].groupby("site_id")[["east_m", "north_m"]].median()
    if (
        not s.index.is_unique
        or len(s) != 111
        or len(v) != len(s)
        or v.isna().any().any()
    ):
        raise ValueError("Anchor cohort changed")
    return s.join(v).sort_index(), land


def point(r):
    return EARTH.fwd(
        r.lon,
        r.lat,
        math.degrees(math.atan2(r.east_m, r.north_m)),
        math.hypot(r.east_m, r.north_m),
    )[:2]


def read(r):
    x, y = point(r)
    # Wider than a 500 m disk at the latitudes of the frozen AU sample.
    box = f"{y - 0.006:.6f},{x - 0.009:.6f},{y + 0.006:.6f},{x + 0.009:.6f}"
    url = (
        WFS
        + f"&bbox={box},urn:ogc:def:crs:EPSG:4326&outputFormat=application%2Fjson&srsName=EPSG:4326"
    )
    key = f"dea/{r.Index}.json"
    if not (RAW / key).exists():
        time.sleep(0.7)
    path = fetch(key, url, NOTICE, attempts=1, timeout=65)
    obj = json.loads(path.read_bytes())
    n = len(obj["features"])
    if not (
        n
        == obj["numberReturned"]
        == obj["numberMatched"]
        == obj["totalFeatures"]
        < 1000
    ):
        raise ValueError(f"Incomplete sample {path}")
    return path, obj["features"]


if __name__ == "__main__":
    for r in anchors()[0].itertuples():
        p, rows = read(r)
        print(p.name, len(rows), flush=True)
