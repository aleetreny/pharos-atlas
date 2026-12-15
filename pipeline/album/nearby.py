"""Find a second pool of illustrated stations. Camera proximity only nominates a candidate."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.neighbors import BallTree

from .build import EXCLUDE, OUT, fetch, inventory, license_ok, stations, terms
from .search import records


def prepare():
    web = pd.DataFrame(json.loads(Path("web/data/lights.json").read_bytes())["lights"])
    a = stations()
    a = a[(~a.code_conflict) & a.members.eq(1)]
    d = pd.DataFrame(records()).drop_duplicates("sha1")
    other = set(inventory().sha1)
    for folder in ["commons", "atlas_extra/photos"]:
        other.update(i.stem for i in Path("data/raw", folder).rglob("*.img"))
    d = d[
        license_ok(d)
        & d.sha1.str.fullmatch("[a-f0-9]{40}", na=False)
        & ~d.sha1.isin(other)
        & d.mime.isin(["image/jpeg", "image/png"])
        & d.thumburl.notna()
        & ~d.title.str.contains(EXCLUDE)
    ].copy()
    # Match against ALL sites, including those that already have photos.
    tree = BallTree(np.radians(web[["y", "x"]]), metric="haversine")
    dist, idx = tree.query(np.radians(d[["camera_lat", "camera_lon"]]), k=2)
    d["station_id"] = web.i.values[idx[:, 0]]
    d["camera_gap_m"] = (dist[:, 0] * 6371008.8).round(1)
    d["gap_next_m"] = (dist[:, 1] * 6371008.8).round(1)
    d = d.merge(a, on="station_id", validate="m:1")
    d["distinct"] = [bool(terms(t) & terms(n)) for t, n in zip(d.title, d.name)]
    d = d[
        (d.camera_gap_m <= 400)
        & (d.gap_next_m > d.camera_gap_m * 2 + 100)
        & ((d.camera_gap_m <= 160) | d.distinct)
    ]
    d = d[
        ~d.station_id.isin(pd.read_parquet(OUT / "queue.parquet").head(510).station_id)
    ]
    d = d.assign(portrait=d.height.ge(d.width)).sort_values(
        ["distinct", "portrait", "camera_gap_m", "sha1"],
        ascending=[False, False, True, True],
    )
    # Keep the first panel stable as further languages and pages arrive.
    first = pd.read_csv(Path(__file__).with_name("first_search.csv"))
    fixed = first.merge(d, on=["station_id", "sha1"], validate="1:1")
    if len(fixed) != len(first):
        raise ValueError("Incomplete first search snapshot")
    d = pd.concat(
        [fixed, d[~d.station_id.isin(first.station_id)].drop_duplicates("station_id")],
        ignore_index=True,
    )
    print(len(d), d.country.value_counts().to_dict())
    return d


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    q = prepare()
    if args.fetch:
        q.to_parquet(OUT / "nearby.parquet", index=False)
        fetch(q)
