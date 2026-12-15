"""Spatial index of individual ICOADS observations. Preserve the report, not an interpolated route."""

import gzip
import json
import tarfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Geod
from scipy.spatial import cKDTree

from .chronology import coords
from .shiplogs import BASE, LICENCE, PERIODS, ROOT
from .sources import OUT, sha, write

SITES = OUT / "reference_040/global/stations.parquet"
PREFIXES = Path("research/validation/admiralty_prefixes.csv")


def site_pool():
    pool = pd.read_parquet(SITES)
    review = pd.read_csv(PREFIXES)
    if (
        not review.station_wd.isin(pool.station_id).all()
        or not review.station_aid.isin(pool.station_id).all()
    ):
        raise ValueError("Unresolved station review")
    # One additional reviewed name collision, JCG guide card 29. The selected
    # representative is linked to the NGA observation, with no attribute transfer.
    alias, kept = "wd:Q11663876", "wd:Q137825287"
    if not {alias, kept} <= set(pool.station_id):
        raise ValueError("Check the Kurasaki identity review")
    pool.loc[pool.station_id.isin([*review.station_wd, alias]), "count_default"] = False
    return pool


RADIUS = 15 * 1852
GEOD = Geod(ellps="WGS84")


def frame(raw, year, month):
    # Core 108 chars followed by ICOADS attachment 01, length 65. Zero-based byte offsets, half-open.
    # The 98-only extension records after 1899 have no Core. They are not extra observations.
    lines = [line for line in raw.splitlines() if not line.startswith(b"9815")]
    buf = b"".join(line[:173] for line in lines)
    n = len(lines)
    if not n or len(buf) != n * 173:
        raise ValueError(("Truncated", year, month))

    def s(i, j):
        return np.ndarray((n,), dtype=f"S{j - i}", buffer=buf, offset=i, strides=(173,))

    def num(i, j):
        a = s(i, j)
        return np.where(a == b" " * (j - i), b"-9999", a).astype(np.int32)

    if not (
        (num(0, 4) == year)
        & (num(4, 6) == month)
        & (num(23, 25) == 1)
        & (num(108, 110) == 1)
        & (num(110, 112) == 65)
    ).all():
        raise ValueError(("IMMA1 layout/date", year, month))
    lat, lon = num(12, 17), num(17, 23)
    dup = num(126, 128)
    ok = (abs(lat) <= 9000) & (lon >= 0) & (lon < 36000) & (dup >= 0) & (dup <= 2)
    rows = np.flatnonzero(ok)
    return n, rows, lat[rows] / 100, ((lon[rows] + 18000) % 36000 - 18000) / 100, num, s


def one(raw, year, month, stations, tree):
    n, rows, lat, lon, num, s = frame(raw, year, month)
    xyz = coords(pd.DataFrame({"lat": lat, "lon": lon}))
    # Superset search, then ellipsoidal measurement. One report can sit near multiple stations.
    a = tree.sparse_distance_matrix(cKDTree(xyz), RADIUS * 1.01, output_type="ndarray")
    i, j = a["i"], a["j"]
    _, _, d = GEOD.inv(
        stations.lon.to_numpy()[i], stations.lat.to_numpy()[i], lon[j], lat[j]
    )
    keep = d <= RADIUS
    i, j = i[keep], j[keep]
    report = rows[j]

    def field(start, end):
        return num(start, end)[report].astype("int16")

    table = pd.DataFrame(
        dict(
            station_id=stations.station_id.to_numpy()[i],
            core_row=(report + 1).astype("int32"),
            year=np.int16(year),
            month=np.int8(month),
            day=field(6, 8),
            utc100=field(8, 12),
            lat=lat[j],
            lon=lon[j],
            distance_m=d[keep],
            time_code=field(26, 27),
            position_code=field(27, 28),
            course=field(28, 29),
            speed=field(29, 30),
            has_id=s(34, 43)[report] != b" " * 9,
            vi=field(53, 54),
            vv=field(54, 56),
            ww=field(56, 58),
            deck=field(118, 121),
            source=field(121, 124),
            platform=field(124, 126),
            duplicate=field(126, 128),
            position_qc=s(154, 155)[report].astype("U1"),
            vv_qc=s(156, 157)[report].astype("U1"),
            ww_qc=s(157, 158)[report].astype("U1"),
        )
    )
    return table, Counter(
        extensions=raw.count(b"\n9815"),
        records=n,
        coordinates_and_dups_ok=len(rows),
        within=int(np.unique(j).size),
        pairs=len(i),
        months=1,
    )


def pool():
    table = site_pool()
    return table[table.has_coordinates & table.count_default].reset_index(drop=True)


def batch(args):
    path, years, archive_digest, site_digest = args
    stations = pool()
    tree = cKDTree(coords(stations))
    with tarfile.open(path) as arc:
        for year in years:
            target = ROOT / f"reports/{year}.parquet"
            report = target.with_suffix(".json")
            if target.exists() and report.exists():
                cached = json.loads(report.read_text())
                if (
                    cached.get("pipeline") == sha(Path(__file__))
                    and cached.get("input") == archive_digest
                    and cached.get("sites") == site_digest
                    and cached.get("prefixes") == sha(PREFIXES)
                    and sha(target) == cached["sha256"]
                ):
                    continue
            parts = []
            total = Counter()
            for month in range(1, 13):
                key = f"IMMA1_R3.1.0_{year}-{month:02d}.gz"
                payload = gzip.decompress(arc.extractfile(key).read())
                frame, stats = one(payload, year, month, stations, tree)
                parts.append(frame)
                total += stats
            frame = pd.concat(parts, ignore_index=True).sort_values(
                ["station_id", "month", "core_row"]
            )
            frame.to_parquet(target, index=False, compression="zstd")
            total.setdefault("extensions", 0)
            write(
                report,
                dict(
                    year=year,
                    pipeline=sha(Path(__file__)),
                    input=archive_digest,
                    sites=site_digest,
                    prefixes=sha(PREFIXES),
                    sha256=sha(target),
                    **total,
                ),
            )
            if year % 5 == 0:
                print(year, total, flush=True)


def run():
    (ROOT / "reports").mkdir(exist_ok=True, parents=True)
    archives = {}
    tasks = []
    for span in PERIODS:
        path = BASE / f"IMMA1_R3.1.0_{span}.tar"
        a, b = map(int, span.split("-"))
        if not path.exists():
            continue
        info = json.loads(path.with_suffix(".tar.meta.json").read_bytes())
        if sha(path) != info["sha256"]:
            raise ValueError(span)
        archives[span] = info
        with tarfile.open(path) as f:
            if sorted(f.getnames()) != [
                f"IMMA1_R3.1.0_{y}-{m:02d}.gz"
                for y in range(a, b + 1)
                for m in range(1, 13)
            ]:
                raise ValueError(span)
        for start in range(a, min(1914, b + 1), 5):
            tasks.append(
                (
                    path,
                    range(start, min(1914, start + 5, b + 1)),
                    info["sha256"],
                    sha(SITES),
                )
            )
    with ProcessPoolExecutor(max_workers=4) as workers:
        list(workers.map(batch, tasks))
    if len(archives) != 3:
        print("Partial acquisition")
        return
    reports = [
        json.loads((ROOT / f"reports/{y}.json").read_text()) for y in range(1800, 1914)
    ]
    total = {
        k: sum(r[k] for r in reports)
        for k in (
            "extensions",
            "records",
            "coordinates_and_dups_ok",
            "within",
            "pairs",
            "months",
        )
    }
    if total["months"] != 114 * 12:
        raise ValueError("Incomplete time series")
    write(
        ROOT / "inventory.json",
        dict(
            archives=archives,
            reference=sha(SITES),
            prefixes=sha(PREFIXES),
            license=LICENCE,
            years=reports,
            total=total,
        ),
    )
    print(total)


if __name__ == "__main__":
    run()
