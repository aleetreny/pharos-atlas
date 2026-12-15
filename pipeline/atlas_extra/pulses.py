"""Periodicity of observed optical pulses. No tones or foghorns inferred."""

import hashlib
import json

import numpy as np
import pandas as pd
from pyproj import Geod
from scipy.spatial import cKDTree

from .common import OUT, connect

KNOWN = {"published", "published_repeated", "equal_halves"}
RADIUS_M = 25000
EARTH = Geod(ellps="WGS84")


def cycle(sig):
    """Key invariant to arbitrary start phase and repeated copies of one cycle."""
    if sig.get("timing") not in KNOWN or sig.get("levels"):
        return None
    runs = []
    for on, ms, _ in sig["steps"]:
        if type(ms) is not int or ms <= 0:
            raise ValueError("Invalid step")
        if runs and runs[-1][0] == on:
            runs[-1][1] += ms
        else:
            runs.append([on, ms])
    if len(runs) < 2:
        return None
    if sum(ms for _, ms in runs) != sig["period_ms"]:
        raise ValueError("Invalid period")
    if runs[0][0] == runs[-1][0]:
        runs[0][1] += runs.pop()[1]
    if not runs[0][0]:
        runs = runs[1:] + runs[:1]
    v = tuple(ms for _, ms in runs)
    for n in range(2, len(v) + 1, 2):
        if v[:n] * (len(v) // n) == v:
            v = v[:n]
            break
    return min(v[k:] + v[:k] for k in range(0, len(v), 2))


def peers(q):
    # Query chord lengths on the unit sphere with a conservative lower
    # curvature radius. Apply exact ellipsoidal distance to the candidates.
    positions = q.drop_duplicates("station_id")
    lon, lat = np.radians(positions[["lon", "lat"]].to_numpy()).T
    tree = cKDTree(
        np.column_stack(
            [np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)]
        )
    )
    neighbours = {s: {} for s in positions.station_id}
    x, y = tree.query_pairs(RADIUS_M / 6300000, output_type="ndarray").T
    lon, lat = positions.lon.to_numpy(), positions.lat.to_numpy()
    ids = positions.station_id.to_numpy()
    dist = EARTH.inv(lon[x], lat[x], lon[y], lat[y])[2]
    for a, b, d in zip(ids[x], ids[y], dist, strict=True):
        if d <= RADIUS_M:
            neighbours[a][b] = d
            neighbours[b][a] = d
    keys = q.groupby("station_id").pulse_hash.agg(set).to_dict()
    for row in q.itertuples():
        near = neighbours[row.station_id]
        match = [(d, s) for s, d in near.items() if row.pulse_hash in keys[s]]
        first = min(match, default=(None, None))
        yield len(near), len(match), first[1], first[0]


def build():
    db = connect()
    d = db.execute(f"""with s as (
        select station_id,light_id,source,signature,timing,license,'release' as layer from station_lights
        union all select station_id,light_id,source,signature,timing,license,'atlas_extra' as layer from '{OUT}/programs.parquet'
        )
        select s.*,a.lon,a.lat from s join mapped a using(station_id)
        where timing in ('published','published_repeated','equal_halves') and json_array_length(signature,'$.steps')>0
        order by s.station_id,s.light_id""").df()
    db.close()
    d["on_off_ms"] = d.signature.map(lambda text: cycle(json.loads(text)))
    d = d[d.on_off_ms.notna()].reset_index(drop=True)
    d["pulse_hash"] = d.on_off_ms.map(
        lambda v: hashlib.sha256(
            json.dumps(v, separators=(",", ":")).encode()
        ).hexdigest()
    )
    d["station_count"] = d.groupby("pulse_hash").station_id.transform("nunique")
    d[["peers_25km", "same_25km", "closest_same_station", "closest_same_m"]] = (
        pd.DataFrame(peers(d))
    )
    d["isolated"] = d.peers_25km.eq(0)
    d["present_day_claim_allowed"] = False
    d["signal_type"] = "optical"
    d.drop(columns=["signature", "lon", "lat"]).to_parquet(
        OUT / "pulse_index.parquet", index=False
    )
    print(
        len(d),
        d.station_id.nunique(),
        d.pulse_hash.nunique(),
        d.isolated.sum(),
        int(d.same_25km.gt(0).sum()),
    )


if __name__ == "__main__":
    build()
