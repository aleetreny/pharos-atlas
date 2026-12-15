"""Visibility screen from NOAA GSOD observations, not a marine weather forecast."""

import csv, io, tarfile, argparse
import pandas as pd
import numpy as np
from scipy.spatial import cKDTree
from .sources import RAW, OUT, fetch, write, sha
from .chronology import coords

ROOT = OUT / "research_only/visibility"
PATH = "https://www.ncei.noaa.gov/data/global-summary-of-the-day/archive/"


def one_year(year):
    src = fetch(
        f"gsod/{year}.tar.gz",
        f"{PATH}{year}.tar.gz",
        "NOAA GSOD WMO terms",
        timeout=260,
    )
    dest = ROOT / f"{year}.parquet"
    if dest.exists():
        return pd.read_parquet(dest)
    rows = []
    with tarfile.open(src, "r|gz") as tar:
        for item in tar:
            if not item.isfile() or not item.name.endswith(".csv"):
                continue
            # Never unpack archives to disk.
            reader = csv.reader(
                io.TextIOWrapper(
                    io.BytesIO(tar.extractfile(item).read()),
                    encoding="utf-8-sig",
                    errors="replace",
                )
            )
            names = next(reader)
            if (
                names[0:4] != ["STATION", "DATE", "LATITUDE", "LONGITUDE"]
                or names[14:16] != ["VISIB", "VISIB_ATTRIBUTES"]
                or names[-1] != "FRSHTT"
            ):
                raise ValueError(item.name)
            days = set()
            flags = 0
            positions = set()
            days_low = 0
            days_mist = 0
            freq = np.zeros((12, 3), dtype=int)
            for row in reader:
                try:
                    if (
                        len(row) != len(names)
                        or len(row[-1]) != 6
                        or row[-1][0] not in "01"
                    ):
                        continue
                    x, y, h, v = (
                        float(row[2]),
                        float(row[3]),
                        float(row[4]),
                        float(row[14]),
                    )
                    if (
                        not (
                            -90 <= x <= 90
                            and -180 <= y <= 180
                            and -30 <= h <= 250
                            and 0 <= v < 999
                        )
                        or (x == y == 0)
                        or int(row[15]) < 4
                    ):
                        continue
                    if row[1] in days or not row[1].startswith(str(year)):
                        continue
                    month = int(row[1][5:7]) - 1
                    if not 0 <= month < 12:
                        continue
                except ValueError:
                    continue
                positions.add((row[0], x, y, h))
                days.add(row[1])
                nm = v * 1609.344 / 1852
                flags += int(row[-1][0])
                days_low += int(nm <= 1)
                days_mist += int(nm <= 5)
                freq[month] += 1, int(row[-1][0]), int(nm <= 5)
            if len(days) < 270 or len(positions) != 1 or min(freq[:, 0]) < 10:
                continue
            station, x, y, h = positions.pop()
            rows.append(
                dict(
                    year=year,
                    station=station,
                    lat=x,
                    lon=y,
                    elevation_m=h,
                    days=len(days),
                    fog_reports=flags,
                    mean_le_1nm=days_low,
                    mean_le_5nm=days_mist,
                    monthly=freq.flatten().tolist(),
                )
            )
    print(year, len(rows), flush=True)
    d = pd.DataFrame(rows)
    if d.empty:
        raise ValueError("No reports")
    d.to_parquet(dest, index=False)
    return d


def build(years):
    ROOT.mkdir(exist_ok=True, parents=True)
    d = pd.concat([one_year(y) for y in years], ignore_index=True)
    # Require a consistent position and at least 8 years. A zero indicator may mean unreported.
    group = ["station", "lat", "lon", "elevation_m"]
    cols = ["days", "fog_reports", "mean_le_1nm", "mean_le_5nm"]
    stations = d.groupby(group)[cols].sum().reset_index()
    stations["years"] = d.groupby(group).year.nunique().values
    good = stations[stations.years.ge(8)].copy()
    keep = d.merge(good[group], on=group, validate="m:1")
    totals = (
        keep.groupby(group)
        .monthly.agg(lambda a: np.sum(np.stack(a.to_list()), 0).tolist())
        .to_list()
    )
    counts = np.asarray(totals).reshape(-1, 12, 3)
    good["month_days"] = counts[:, :, 0].tolist()
    good["month_fog_reports"] = counts[:, :, 1].tolist()
    good["month_mean_le_5nm"] = counts[:, :, 2].tolist()
    good["fog_reports_per_100_days"] = 100 * good.fog_reports / good.days
    good["low_visibility_day_pct"] = 100 * good.mean_le_5nm / good.days
    good.to_parquet(ROOT / "weather_stations.parquet", index=False)
    sites = (
        pd.read_parquet(
            OUT / "global/stations.parquet", columns=["station_id", "lat", "lon"]
        )
        .dropna()
        .reset_index(drop=True)
    )
    chord, j = cKDTree(coords(good)).query(coords(sites))
    sites["weather_km"] = 12742 * np.arcsin(np.clip(chord / 12742000, 0, 1))
    sites["station"] = good.iloc[j].station.values
    use = sites[sites.weather_km <= 50][["station_id", "weather_km", "station"]]
    use.to_parquet(ROOT / "weather_links.parquet", index=False)
    meta = dict(
        source=PATH,
        years=list(years),
        qualified_weather_stations=len(good),
        locations=len(sites),
        within_km={k: int((sites.weather_km <= k).sum()) for k in [10, 25, 50]},
        sha256={str(y): sha(RAW / f"gsod/{y}.tar.gz") for y in years},
    )
    write(ROOT / "report.json", meta)
    print(meta["qualified_weather_stations"], meta["within_km"])


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--year", type=int)
    year = args.parse_args().year
    ROOT.mkdir(exist_ok=True, parents=True)
    if year:
        one_year(year)
    else:
        build(range(2024, 2014, -1))
