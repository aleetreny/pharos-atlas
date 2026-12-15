"""Daily 00 UTC GFS-Wave analyses, fixed nearest wet cell, offshore buoy checks."""

import gzip
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import numpy as np
import pandas as pd
import rasterio
import requests
from scipy.spatial import cKDTree

from .inputs import OUT, RAW, dump, positions

DIR = RAW / "gfswave"
BUOYS = {
    "41025": (35.026, -75.380),
    "44025": (40.258, -73.175),
    "46041": (47.351, -124.741),
    "46026": (37.750, -122.838),
    "44009": (38.460, -74.692),
    "51001": (24.475, -162.030),
    "51002": (17.070, -157.755),
    "46022": (40.716, -124.540),
    "46011": (34.937, -120.999),
    "42040": (29.207, -88.237),
    "44013": (42.346, -70.651),
    "42001": (25.922, -89.638),
    "44007": (43.525, -70.140),
    "46050": (44.679, -124.535),
}
DAYS = pd.date_range("2022-01-01", "2025-12-31").strftime("%Y%m%d").tolist()


def fetch_day(day):
    url = (
        f"https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.{day}/00/wave/gridded/"
        "gfswave.t00z.global.0p25.f000.grib2"
    )
    path = DIR / (day + ".grib2")
    if path.exists():
        return None
    for i in range(3):
        try:
            with requests.Session() as session:
                res = session.get(url + ".idx", timeout=20)
                res.raise_for_status()
                lines = res.text.splitlines()
                pos = next(k for k, v in enumerate(lines) if ":HTSGW:surface:anl:" in v)
                start, stop = [int(row.split(":")[1]) for row in lines[pos : pos + 2]]
                r = session.get(url, headers={"Range": f"bytes={start}-{stop - 1}"}, timeout=30)
                r.raise_for_status()
                # Some NOAA indices describe a different encoding of the same run
                # (e.g. 2022-11-30). Recover the GRIB2 envelope and verify its tags.
                if r.status_code == 206 and not r.content.startswith(b"GRIB"):
                    start, stop = repair_range(r.content, start)
                    r = session.get(url, headers={"Range": f"bytes={start}-{stop - 1}"}, timeout=30)
                    r.raise_for_status()
                if not (
                    r.status_code == 206
                    and len(r.content) == stop - start
                    and r.content.startswith(b"GRIB")
                    and r.content.endswith(b"7777")
                ):
                    raise ValueError("invalid GRIB range")
                dump(
                    path.with_suffix(".json"),
                    {"url": url, "start": start, "stop": stop, "idx": lines[pos : pos + 2]},
                )
                tmp = path.with_suffix(".partial")
                tmp.write_bytes(r.content)
                tmp.replace(path)
                return None
        except (requests.RequestException, ValueError, IndexError, StopIteration) as e:
            if i == 2:
                return day, repr(e)[:160]
            time.sleep(1 + i)


def repair_range(payload, start):
    k = payload.index(b"7777GRIB") + 4
    if payload[k + 7] != 2:
        raise ValueError("not GRIB2")
    size = int.from_bytes(payload[k + 8 : k + 16], "big")
    if not 16 < size < 4000000:
        raise ValueError("bad record size")
    return start + k, start + k + size


def field(day):
    path = DIR / (day + ".grib2")
    with rasterio.open(path) as src:
        t = src.tags(1)
        expected = int(datetime.strptime(day, "%Y%m%d").replace(tzinfo=UTC).timestamp())
        if (
            src.count != 1
            or t["GRIB_ELEMENT"] != "HTSGW"
            or t["GRIB_UNIT"] != "[m]"
            or int(t["GRIB_VALID_TIME"]) != expected
            or int(t["GRIB_FORECAST_SECONDS"]) != 0
            or src.shape != (721, 1440)
            or not np.allclose(
                list(src.transform)[:6], [0.25, 0, -180.125, 0, -0.25, 90.125], atol=2e-5, rtol=0
            )
        ):
            raise ValueError(f"unexpected metadata {path}")
        z = src.read(1, masked=True).filled(np.nan)
        return np.where((z >= 0) & (z < 45), z, np.nan)


def xyz(lat, lon):
    a, b = np.radians(lat), np.radians(lon)
    return np.column_stack((np.cos(a) * np.cos(b), np.cos(a) * np.sin(b), np.sin(a)))


def match(mask, df):
    i, j = np.where(mask)
    lat, lon = 90 - i * 0.25, -180 + j * 0.25
    dist, n = cKDTree(xyz(lat, lon)).query(xyz(df.lat, df.lon))
    km = 2 * 6371.0088 * np.arcsin(dist / 2)
    return i[n], j[n], km


def buoy_checks(waves, summary):
    validation = []
    for station in BUOYS:
        path = DIR / (station + "h2024.txt.gz")
        if not path.exists():
            r = requests.get(
                "https://www.ndbc.noaa.gov/data/historical/stdmet/" + path.name, timeout=30
            )
            r.raise_for_status()
            gzip.decompress(r.content)
            path.write_bytes(r.content)
        obs = pd.read_csv(path, sep=r"\s+", skiprows=[1])
        obs = obs[(obs.WVHT >= 0) & (obs.WVHT < 45)]
        tm = pd.to_datetime(
            {"year": obs["#YY"], "month": obs.MM, "day": obs.DD, "hour": obs.hh, "minute": obs.mm}
        )
        obs = obs.assign(
            day=tm.dt.round("D").dt.strftime("%Y%m%d"),
            lag_min=(tm - tm.dt.round("D")).dt.total_seconds() / 60,
        )
        obs = obs[(obs.lag_min.abs() <= 30) & obs.day.str.startswith("2024")]
        obs = obs.sort_values("lag_min", key=lambda v: v.abs(), kind="stable").drop_duplicates(
            "day"
        )
        vals = obs.merge(
            waves[[station]].rename(columns={station: "gfs_m"}), left_on="day", right_index=True
        )
        vals = vals[["day", "WVHT", "gfs_m", "lag_min"]].dropna().rename(columns={"WVHT": "buoy_m"})
        vals["station"] = station
        vals["offset_km"] = summary.loc[station, "wave_km"]
        validation.append(vals)
    checking = pd.concat(validation).sort_values(["station", "day"])
    checking.to_parquet(OUT / "buoy_checks.parquet", index=False)
    print(
        checking.assign(abs_error=(checking.buoy_m - checking.gfs_m).abs())
        .groupby("station")
        .abs_error.agg(["size", "mean"])
    )


def aggregate():
    sites = positions()[["lat", "lon"]]
    data = pd.concat([sites, pd.DataFrame.from_dict(BUOYS, orient="index", columns=["lat", "lon"])])
    days = [d for d in DAYS if (DIR / (d + ".grib2")).is_file()]
    if len(days) < 0.95 * len(DAYS):
        raise ValueError("incomplete download")
    # Estimate permanent open water from monthly samples; keep one cell for all dates.
    counts = np.zeros((721, 1440), dtype=np.int16)
    anchors = [d for d in days if d.endswith("15")]
    if len(anchors) < 44:
        raise ValueError("too few reference dates")
    for d in anchors:
        counts += np.isfinite(field(d))
    i, j, km = match(counts >= 0.90 * len(anchors), data)
    vals = np.full((len(days), len(data)), np.nan, dtype=np.float32)
    for k, day in enumerate(days):
        vals[k] = field(day)[i, j]
        if k % 200 == 0:
            print(k, day, flush=True)
    days_seen = np.isfinite(vals).sum(axis=0)
    ok = (km <= 40) & (days_seen >= 0.90 * len(DAYS))
    p = np.nanpercentile(vals, [50, 95, 99, 100], axis=0)
    df = pd.DataFrame(
        {
            "wave_km": km,
            "wave_lat": 90 - 0.25 * i,
            "wave_lon": 0.25 * j - 180,
            "wave_n": days_seen,
            "wave_usable": ok,
        },
        index=data.index,
    )
    for v, q in zip(p, ["median", "p95", "p99", "max"]):
        df["hs_" + q + "_m"] = np.where(ok, v, np.nan)
    df.loc[sites.index].rename_axis("site_id").to_parquet(OUT / "waves.parquet")
    print(df.loc[sites.index, "wave_usable"].value_counts())
    buoy_series = pd.DataFrame(vals[:, -len(BUOYS) :], index=days, columns=list(BUOYS))
    buoy_series.rename_axis("day").to_parquet(OUT / "buoy_model.parquet")
    buoy_checks(buoy_series, df)


if __name__ == "__main__":
    DIR.mkdir(exist_ok=True)
    with ThreadPoolExecutor(max_workers=6) as pool:
        errors = {}
        for n, item in enumerate(pool.map(fetch_day, DAYS)):
            if item:
                errors[item[0]] = item[1]
            if n % 200 == 0:
                print(n, "downloaded or cached", len(errors), "errors", flush=True)
    dump(DIR / "missing.json", errors)
    aggregate()
