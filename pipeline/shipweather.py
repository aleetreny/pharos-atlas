"""Assess station-time support in historical ship reports, without attributing weather to losses."""

import calendar
import json
from collections import Counter

import duckdb
import numpy as np
import pandas as pd

from .episodes import CANONICAL
from .incident_context import fractional_elevation
from .shiplogs import LICENCE, ROOT
from .shiptracks import RADIUS, SITES, site_pool, PREFIXES
from .sources import sha, write

SELECT = """
SELECT * FROM read_parquet(?) WHERE platform IN (1,5) AND has_id
 AND position_code IN (0,4,5) AND position_qc='1' AND duplicate BETWEEN 0 AND 2
 AND time_code BETWEEN 0 AND 3 AND utc100 BETWEEN 0 AND 2399
 AND day BETWEEN 1 AND 31 AND distance_m BETWEEN 0 AND 27780
"""
KEY = ["station_id", "year"]
REPORT = ["year", "month", "core_row"]
LIGHT = ["bright_day", "bright_night", "fog_day", "fog_night"]
FLAGS = [
    "reports",
    "moving",
    "stationary",
    "moving_vv",
    "inside_rounding",
    "vv_valid",
    "ww_valid",
    "fog_code",
    "low_vv",
    "high_vv",
    "daylight",
    "night",
    *LIGHT,
]


def regimes(t, year):
    # Use the numeric UTC hour, not HHMM. Local longitude shifts mean solar time.
    before = np.cumsum([0] + [calendar.monthrange(year, i)[1] for i in range(1, 13)])
    month = t.month.to_numpy()
    if (
        not t.year.eq(year).all()
        or not t.month.between(1, 12).all()
        or (t.day > np.diff(before)[month - 1]).any()
    ):
        raise ValueError(year)
    doy = before[month - 1] + t.day.to_numpy() - 1
    # A spatial sensitivity to quantisation only, not a model of dead-reckoning error.
    buffer = t.position_code.map({0: 8000, 4: 1400, 5: 850})
    t["inside_rounding"] = t.distance_m + buffer <= RADIUS
    t["reports"] = 1
    t["vv_valid"] = t.vv_qc.eq("1") & t.vv.between(90, 99) & ~t.vi.eq(2)
    t["moving"] = t.course.between(1, 8) & t.speed.between(1, 9)
    t["stationary"] = t.course.eq(0) & t.speed.eq(0)
    t["moving_vv"] = t.moving & t.vv_valid
    t["ww_valid"] = t.ww_qc.eq("1") & t.ww.between(0, 99)
    t["fog_code"] = t.ww_valid & t.ww.between(41, 49)
    t["low_vv"] = t.vv_valid & t.vv.le(93)
    t["high_vv"] = t.vv_valid & t.vv.ge(98)
    offsets = np.array([-30, 0, 30])[:, None]
    minutes = t.utc100.to_numpy(float) * 0.6 + offsets
    gamma = 2 * np.pi / before[-1] * (doy + minutes / 1440 - 0.5)
    z = fractional_elevation(gamma, t.lat.to_numpy(), minutes + t.lon.to_numpy() * 4)
    t["daylight"] = z.min(axis=0) > 0
    t["night"] = z.max(axis=0) < -6
    bright = t.high_vv & t.ww_valid & t.ww.between(0, 3) & t.inside_rounding
    fog = t.fog_code & t.low_vv & t.inside_rounding
    t["bright_day"] = bright & t.daylight
    t["bright_night"] = bright & t.night
    t["fog_day"] = fog & t.daylight
    t["fog_night"] = fog & t.night
    return t


def run():
    source = ROOT / "inventory.json"
    meta = json.loads(source.read_bytes())
    if [i["year"] for i in meta["years"]] != list(range(1800, 1914)) or sha(
        SITES
    ) != meta["reference"]:
        raise ValueError("Incomplete shiplog inventory")
    relaxed = []
    if sha(PREFIXES) != meta["prefixes"]:
        raise ValueError("Rerun geographic matching")
    sparse = []
    days = []
    totals = Counter()
    decks = []
    with duckdb.connect(config={"threads": 3}) as db:
        for receipt in meta["years"]:
            year = receipt["year"]
            path = ROOT / f"reports/{year}.parquet"
            if sha(path) != receipt["sha256"]:
                raise ValueError(year)
            # Diagnostic outside the ship screen. No repeated weighting from nearby lights.
            relaxed.append(
                db.execute(
                    """
                SELECT DISTINCT year,month,core_row,platform,position_code,has_id,
                    time_code,position_qc,day,utc100,ww_qc,ww,vv FROM read_parquet(?)
                WHERE course BETWEEN 1 AND 8 AND speed BETWEEN 1 AND 9 AND vv BETWEEN 90 AND 99
                AND vv_qc='1' AND vi<>2
            """,
                    [str(path)],
                ).df()
            )
            frame = db.execute(SELECT, [str(path)]).df()
            if not len(frame):
                continue
            q = regimes(frame, year)
            if q.duplicated(["station_id", *REPORT]).any():
                raise ValueError(year)
            by_id = q.drop_duplicates(REPORT)
            totals.update(
                by_id[[v for v in FLAGS if v not in [*LIGHT, "inside_rounding"]]]
                .sum()
                .to_dict()
            )
            # A report can be near several stations. Require a rounding margin for at least one.
            totals.update(
                q[q.inside_rounding]
                .drop_duplicates(REPORT)[["inside_rounding", *LIGHT]]
                .sum()
                .to_dict()
            )
            decks.append(
                by_id.groupby(["source", "deck"])[
                    [
                        "reports",
                        "moving",
                        "stationary",
                        "moving_vv",
                        "vv_valid",
                        "ww_valid",
                        "fog_code",
                    ]
                ].sum()
            )
            daily = q.groupby(KEY + ["month", "day"], as_index=False)[FLAGS].sum()
            days.append(daily)
            sums = daily.groupby(KEY)[FLAGS].sum()
            sums["observed_dates"] = daily.groupby(KEY).size()
            sums["months"] = daily.groupby(KEY).month.nunique()
            sparse.append(sums.reset_index())
    wide = pd.concat(relaxed, ignore_index=True)
    if wide.duplicated(REPORT).any():
        raise ValueError("Inconsistent platform or position metadata")
    normal = wide[
        wide.platform.isin([1, 5])
        & wide.position_code.isin([0, 4, 5])
        & wide.position_qc.eq("1")
        & wide.time_code.between(0, 3)
        & wide.utc100.between(0, 2399)
        & wide.day.between(1, 31)
    ]
    if int(normal.has_id.sum()) != totals["moving_vv"]:
        raise ValueError("Independent movement/visibility counts differ")
    sensitivity = dict(
        all_platforms=len(wide),
        drop_id_only=len(normal),
        no_id=int((~wide.has_id).sum()),
        position_whole_degree=int(wide.position_code.eq(1).sum()),
        platform_zero=int(wide.platform.eq(0).sum()),
        ww_missing_or_bad=int((~wide.ww_qc.eq("1")).sum()),
        fog_code=int((wide.ww_qc.eq("1") & wide.ww.between(41, 49)).sum()),
    )
    daily = pd.concat(days, ignore_index=True)
    series = pd.concat(sparse, ignore_index=True)
    decks = pd.concat(decks).groupby(["source", "deck"]).sum().reset_index()
    for k, f in [("series", series), ("decks", decks), ("days", daily)]:
        f.to_parquet(ROOT / (k + ".parquet"), index=False, compression="zstd")
    write(
        ROOT / "summary.json",
        dict(
            license=LICENCE,
            inputs_sha256=sha(source),
            original=meta["total"],
            moving_vv_relaxed=sensitivity,
            archives={
                k: dict(url=v["url"], sha256=v["sha256"], bytes=v["bytes"])
                for k, v in meta["archives"].items()
            },
            hashes={
                k: sha(ROOT / (k + ".parquet")) for k in ("series", "decks", "days")
            },
            individual={k: int(v) for k, v in totals.items()},
            stations=int(series.station_id.nunique()),
            station_years=len(series),
            station_days=len(daily),
            pairs=int(series.reports.sum()),
            traffic_observed=False,
            historical_treatment=False,
        ),
    )
    print(totals, series.shape, daily.shape, flush=True)


def support(series, stations):
    rows = []
    for episode, column in CANONICAL.items():
        sites = stations.loc[
            stations.count_default & stations[column].between(1800, 1913),
            ["station_id", column],
        ]
        q = series.merge(sites, on="station_id", validate="m:1")
        for width in (10, 20):
            delta = q.year - q[column]
            for omit in (0, 5):
                pre = q[delta.between(-width, -1 - omit)]
                post = q[delta.between(1, width)]

                def both(columns):
                    a, b = [
                        g.groupby("station_id")[columns].sum().gt(0).all(axis=1)
                        for g in (pre, post)
                    ]
                    return int(len(a[a].index.intersection(b[b].index)))

                rows.append(
                    dict(
                        episode=episode,
                        years=width,
                        omit_pre=omit,
                        sites=len(sites),
                        sampled_both=both(["reports"]),
                        moving_both=both(["moving"]),
                        moving_vv_both=both(["moving_vv"]),
                        both_solar=both(["daylight", "night"]),
                        both_vv=both(["vv_valid"]),
                        bright_day_and_night=both(LIGHT[:2]),
                        all_four=both(LIGHT),
                    )
                )
    return rows


def stage(root):
    from shutil import copyfile

    output = root / "separate/shiplogs"
    output.mkdir(parents=True, exist_ok=True)
    stats = json.loads((ROOT / "summary.json").read_text())
    if sha(ROOT / "inventory.json") != stats["inputs_sha256"]:
        raise ValueError("Shiplog versions differ")
    for name, expected in stats["hashes"].items():
        path = ROOT / (name + ".parquet")
        if sha(path) != expected:
            raise ValueError(name)
        if name != "days":
            copyfile(path, output / path.name)
    s = pd.read_parquet(root / "global/stations.parquet")
    cols = ["station_id", "lat", "lon", "has_coordinates", "count_default"]
    if not s[cols].equals(site_pool()[cols]):
        raise ValueError("Updated station locations")
    series = pd.read_parquet(output / "series.parquet")
    stats["windows"] = support(series, s)
    stats["local_days_sha256"] = stats["hashes"].pop("days")
    write(output / "summary.json", stats)
    day = pd.read_parquet(ROOT / "days.parquet")
    for group in ("maritime", "shom"):
        folder = root / "separate" / group
        losses = pd.read_parquet(folder / "losses.parquet")
        episodes = pd.read_parquet(folder / "episode_links.parquet")
        loss = (
            losses[["reference_id", "loss_month", "loss_day", "loss_year"]]
            .dropna()
            .rename(columns=lambda k: k.removeprefix("loss_"))
        )
        loss = loss[
            loss.year.between(1800, 1913)
            & loss.month.between(1, 12)
            & loss.day.between(1, 31)
        ]
        match = episodes.merge(loss, on="reference_id", validate="m:1")
        same = match.merge(day, on=KEY + ["month", "day"], validate="m:1")
        all_pairs = pd.read_parquet(
            folder / "station_losses.parquet", columns=["reference_id", "station_id"]
        ).merge(loss, on="reference_id", validate="m:1")
        control = all_pairs.merge(day, on=KEY + ["month", "day"], validate="m:1")
        if not set(same.reference_id).issubset(set(control.reference_id)):
            raise ValueError("Stale episode links")
        write(
            folder / "shiplog_overlap.json",
            dict(
                all_links_with_day=len(all_pairs),
                all_coincident_links=len(control),
                all_coincident_losses=control.reference_id.nunique(),
                all_coincident_with_vv=control[
                    control.vv_valid.gt(0)
                ].reference_id.nunique(),
                links_with_day=len(match),
                same_calendar_day=len(same),
                losses=same.reference_id.nunique(),
                pairs_moving=int(same.moving.gt(0).sum()),
                pairs_vv=int(same.vv_valid.gt(0).sum()),
                pairs_ww=int(same.ww_valid.gt(0).sum()),
                pairs_regime=int(same[LIGHT].gt(0).any(axis=1).sum()),
                historical_exposure=None,
                traffic_observed=False,
                estimate=None,
                comparison="Recorded calendar date vs UTC report day within 15 NM of same station. No casualty-hour attribution.",
            ),
        )


if __name__ == "__main__":
    run()
