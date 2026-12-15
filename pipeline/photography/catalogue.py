"""Screen partner photo catalogues against unmet needs. Output is for review only.

Input CSV: admiralty,lat,lon,photo_url,source_url,author,license,license_url.
Coordinates refer to the depicted station, not the photographer.
"""

import argparse
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from .geodata import EARTH, OUT, xyz
from .survey import SITES


def https(value):
    try:
        url = urlsplit(value)
        return (
            url.scheme == "https"
            and bool(url.hostname)
            and not url.username
            and not url.password
        )
    except ValueError:
        return False


def reconcile(files, needs, sites):
    lookup = needs.loc[needs.match_by_code, ["admiralty", "station_id"]]
    data = files.copy()
    data["admiralty"] = data.admiralty.str.strip().str.upper()
    data = data.merge(lookup, how="left", on="admiralty", validate="m:1")
    # Always compare with the full chart, including already illustrated sites.
    tree = cKDTree(
        xyz([s["y"] for s in sites.values()], [s["x"] for s in sites.values()])
    )
    ids = np.array(list(sites))
    lat = pd.to_numeric(data.lat, errors="coerce")
    lon = pd.to_numeric(data.lon, errors="coerce")
    ok = lat.between(-90, 90) & lon.between(-180, 180)
    data["status"] = "unresolved_code"
    data["gap_m"] = np.nan
    dup = data.groupby("photo_url").station_id.transform("nunique") > 1
    for idx in data.index[data.station_id.notna()]:
        r = data.loc[idx]
        if not ok[idx]:
            data.at[idx, "status"] = "missing_subject_position"
            continue
        dist, ix = tree.query(xyz(lat[idx], lon[idx]), k=2)
        first, second = 2 * EARTH * np.arcsin(np.minimum(dist[0] / 2, 1))
        data.at[idx, "gap_m"] = round(first, 1)
        if (
            dup[idx]
            or ids[ix[0, 0]] != r.station_id
            or first > 250
            or second < 1.5 * first + 50
        ):
            status = "identity_conflict"
        elif not (
            r.author.strip()
            and all(https(url) for url in [r.source_url, r.photo_url, r.license_url])
            and r.license in {"CC0", "Public domain", "CC BY 4.0", "CC BY-SA 4.0"}
        ):
            status = "check_permissions"
        else:
            status = "review_image_and_rights"
        data.at[idx, "status"] = status
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    args = parser.parse_args()
    rows = reconcile(
        pd.read_csv(args.csv, dtype=str, keep_default_na=False),
        pd.read_parquet(OUT / "requests.parquet"),
        SITES,
    )
    rows.to_parquet(OUT / (args.csv.stem + "-for-review.parquet"), index=False)
    print(rows.groupby("status").station_id.agg(["size", "nunique"]))
