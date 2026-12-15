"""Harmonic tide scenarios at actual UTC acquisitions, checked against CO-OPS."""

import json
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import requests
from scipy.io import netcdf_file
from scipy.spatial import cKDTree
from utide._time_conversion import _normalize_time
from utide.harmonics import const, ut_E

from .inputs import OUT, RAW, dump, positions
from .waves import xyz

ROOT = "https://icdc.cen.uni-hamburg.de/thredds/fileServer/ftpthredds/hamtide/"
DIR = RAW / "hamtide"
NAMES = ["M2", "S2", "N2", "K2", "O1", "K1", "P1", "Q1", "2N2"]
GAUGES = ["8651370", "8510560", "9413450"]


def retrieve(name):
    filename = ("2n" if name == "2N2" else name.lower()) + ".hamtide11a.nc"
    path = DIR / filename
    if not path.exists():
        for trial in range(3):
            try:
                with requests.get(ROOT + filename, timeout=60, stream=True) as r:
                    r.raise_for_status()
                    tmp = path.with_suffix(".part")
                    with tmp.open("wb") as f:
                        for chunk in r.iter_content(1024 * 1024):
                            f.write(chunk)
                with netcdf_file(tmp, "r", mmap=False) as nc:
                    if (
                        nc.variables["AMPL"].units != b"cm"
                        or nc.variables["PHAS"].units != b"degrees"
                    ):
                        raise ValueError("unexpected units")
                tmp.replace(path)
                break
            except Exception:
                if trial == 2:
                    raise
                time.sleep(trial + 1)
    return path


def predict(row, dates):
    """Greenwich phase lag convention. Heights are departures from the harmonic mean."""
    if not row["tide_usable"]:
        return np.full(len(dates), np.nan)
    times = _normalize_time(
        pd.to_datetime(dates, utc=True, format="ISO8601").tz_convert(None).to_numpy()
    )
    idx = np.array([list(const.name).index(c) for c in NAMES])
    basis = ut_E(
        times, times.mean(), const.freq[idx], idx, row["tide_lat"] or 5, [0, 0, 0, 0], None
    )
    coef = np.array([row[c + "_m"] * np.exp(-1j * np.radians(row[c + "_lag_deg"])) for c in NAMES])
    return (basis @ coef).real


def harmonics(points):
    with ThreadPoolExecutor(max_workers=2) as pool:
        files = list(pool.map(retrieve, NAMES))
    result = pd.DataFrame(index=points.index)
    for n, (name, path) in enumerate(zip(NAMES, files)):
        with netcdf_file(path, "r", mmap=False) as nc:
            x, y = nc.variables["LON"][:], nc.variables["LAT"][:]
            amp, phase = nc.variables["AMPL"][:], nc.variables["PHAS"][:]
            if n == 0:
                row, col = np.where((amp >= 0) & np.isfinite(amp) & (phase >= 0))
                lat, lon = y[row], (x[col] + 180.0) % 360.0 - 180.0
                dist, k = cKDTree(xyz(lat, lon)).query(xyz(points.lat, points.lon))
                ii, jj = row[k], col[k]
                result["tide_km"] = 2 * 6371.0088 * np.arcsin(dist / 2)
                result["tide_lat"] = lat[k].astype(float)
                result["tide_lon"] = lon[k].astype(float)
                result["tide_usable"] = result.tide_km <= 25
                x0, y0 = x, y
            if not (np.array_equal(x0, x) and np.array_equal(y0, y)):
                raise ValueError("inconsistent tide grids")
            a = amp[ii, jj].astype(float) / 100.0
            p = phase[ii, jj].astype(float)
            valid = (a >= 0) & (a < 20) & (p >= 0) & (p <= 360)
            result["tide_usable"] &= valid
            result[name + "_m"] = np.where(valid, a, np.nan)
            result[name + "_lag_deg"] = np.where(valid, p, np.nan)
    result["spring_proxy_m"] = (2 * (result.M2_m + result.S2_m)).where(result.tide_usable)
    return result


def observations(station):
    path = DIR / (station + ".json")
    if not path.exists():
        r = requests.get(
            "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter",
            params={
                "begin_date": "20240601",
                "end_date": "20240630",
                "station": station,
                "product": "hourly_height",
                "datum": "MSL",
                "units": "metric",
                "time_zone": "gmt",
                "format": "json",
            },
            timeout=20,
        )
        r.raise_for_status()
        if "data" not in r.json():
            raise ValueError(r.text[:100])
        dump(path, dict(url=r.url, **r.json()))
    return json.loads(path.read_text())


if __name__ == "__main__":
    DIR.mkdir(exist_ok=True)
    gauges = {s: observations(s) for s in GAUGES}
    coords = (
        pd.DataFrame([g["metadata"] for g in gauges.values()])
        .set_index("id")[["lat", "lon"]]
        .astype(float)
    )
    sites = positions()[["lat", "lon"]]
    data = harmonics(pd.concat([sites, coords]))
    data.loc[sites.index].rename_axis("site_id").to_parquet(OUT / "tides.parquet")
    print(data.tide_usable.value_counts())
    tests = []
    for s, g in gauges.items():
        obs = pd.DataFrame(g["data"])
        model = data.loc[s]
        tests.append(
            pd.DataFrame(
                {
                    "station": s,
                    "utc": obs.t,
                    "height_m": pd.to_numeric(obs.v, errors="coerce"),
                    "flags": obs.f,
                    "model_m": predict(model, obs.t.tolist()),
                    "offset_km": model.tide_km,
                }
            )
        )
    checks = pd.concat(tests, ignore_index=True)
    checks.to_parquet(OUT / "tide_checks.parquet", index=False)
    for s, d in checks.groupby("station"):
        print(
            s,
            len(d),
            d.offset_km.iloc[0],
            d.height_m.corr(d.model_m),
            (d.height_m - d.model_m).abs().mean(),
        )
