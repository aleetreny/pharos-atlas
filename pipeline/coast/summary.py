"""Assemble fixed-coordinate series, cross-product diagnostics and a triage index."""

import warnings

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from .followup import SITES
from .inputs import OUT, PILOT, RAW, dump, positions
from .waves import xyz

YEARS = np.arange(2017, 2026)
# Only documented examples; no row is assumed immobile by default.
EVENTS = {
    "Q2206180": ("moved", 2019),
    "Q2508238": ("moved", 1999),
    "Q3739756": ("moved", 1999),
    "Q5528593": ("moved", 2015),
    "Q5758878": ("moved", 1996),
    "Q15264295": ("demolished", 2020),
    "Q109239459": ("offsite_museum", 1987),
    "Q41701948": ("past_relocations", None),
}


def med(a):
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="All-NaN slice encountered")
        return np.nanmedian(a, axis=1)


def temporal(dist, east, north):
    """Conservative descriptive change for land only; one vote per year."""
    land = np.where(dist > 0, dist, np.nan)
    n = np.isfinite(land).sum(axis=1)
    early, late = land[:, :3], land[:, -3:]
    enough = (n >= 7) & (np.isfinite(early).sum(axis=1) >= 2) & (np.isfinite(late).sum(axis=1) >= 2)
    dx = np.divide(east, land, out=np.full_like(land, np.nan), where=land > 0)
    dy = np.divide(north, land, out=np.full_like(land, np.nan), where=land > 0)
    concentration = np.hypot(np.nansum(dx, axis=1), np.nansum(dy, axis=1)) / np.maximum(1, n)
    lower, upper = np.triu_indices(dist.shape[1], 1)
    sen = med((land[:, upper] - land[:, lower]) / (upper - lower))
    consistent = enough & (concentration >= 0.9) & ~(dist <= 0).any(axis=1)
    return {
        "years_land": n,
        "years_boundary": np.isfinite(dist).sum(axis=1),
        "direction_r": np.where(n > 0, concentration, np.nan),
        "series_ok": consistent,
        "shift_m": np.where(consistent, med(late) - med(early), np.nan),
        "sen_m_yr": np.where(consistent, sen, np.nan),
        "recent_m": np.where(np.isfinite(late).sum(axis=1) >= 2, med(late), np.nan),
    }


def annual():
    df = positions()
    data = []
    for layer, years in [("lc", YEARS), ("wc", [2020, 2021])]:
        for y in years:
            stem = layer + str(y if layer == "lc" else y % 100)
            t = pd.read_parquet(OUT / (stem + ".parquet"))
            assert set(t.site_id) == set(df.index) and t.site_id.is_unique
            data.append(t.assign(year=y, source=layer))
    panel = pd.concat(data, ignore_index=True)
    panel.to_parquet(OUT / "annual.parquet", index=False)
    lc = panel[panel.source == "lc"]

    def matrix(label):
        return (
            lc.pivot(index="site_id", columns="year", values=label).loc[df.index, YEARS].to_numpy()
        )

    df = df.join(
        pd.DataFrame(
            temporal(*[matrix(c) for c in ["signed_m", "east_m", "north_m"]]), index=df.index
        )
    )
    for layer in ["lc2025", "lc2021", "wc21", "lc2020", "wc20"]:
        source = pd.read_parquet(OUT / (layer + ".parquet")).set_index("site_id")
        df[layer + "_m"] = source.signed_m
        df[layer + "_status"] = source.status
    return df


def events(df):
    df["event"] = df.index.map(lambda k: EVENTS.get(k, ("unchecked", None))[0])
    df["event_year"] = pd.array(
        [EVENTS.get(k, ("unchecked", None))[1] for k in df.index], dtype="Int64"
    )
    df["event_conflict"] = (
        df.event_year.ge(2017).fillna(False)
        | df.dissolution_claim.eq(True)
        | df.event.eq("offsite_museum")
    ).astype(bool)
    return df


def matched_pairs(a):
    """Same fixed point, land class, comparable bearings and model tides, >=4 years apart."""
    good = a[
        (a.status == "land")
        & (a.signed_m >= 10)
        & (a.minus_m > 0)
        & (a.plus_m > 0)
        & ((a.plus_m - a.minus_m).abs() <= 20)
        & a.tide_m.notna()
    ].sort_values("utc")
    i, j = np.triu_indices(len(good), 1)
    h = good.tide_m.to_numpy()
    y = pd.to_datetime(good.utc, format="ISO8601", utc=True)
    day = (y - y.min()).dt.total_seconds().to_numpy() / 86400.0
    d = good.signed_m.to_numpy()
    x = good.east_m.to_numpy() / d
    v = good.north_m.to_numpy() / d
    mask = (
        (day[j] - day[i] >= 4 * 365.25)
        & (np.abs(h[j] - h[i]) <= 0.2)
        & (x[i] * x[j] + v[i] * v[j] >= np.cos(np.radians(30)))
    )
    i, j = i[mask], j[mask]
    # A greedy non-reusing matching avoids treating every possible pair as independent.
    used = set()
    shifts = []
    for k in np.argsort(day[i] - day[j], kind="stable"):
        if i[k] not in used and j[k] not in used:
            used.update([i[k], j[k]])
            shifts.append(d[j[k]] - d[i[k]])
    return len(shifts), float(np.median(shifts)) if len(shifts) >= 3 else np.nan


def scene_summary(df):
    obs = pd.read_parquet(OUT / "scenes.parquet")
    checks = []
    for k, a in obs.groupby("site_id"):
        land = a[a.status == "land"]
        n, shift = matched_pairs(a)
        fixed = a.assign(
            status="land",
            signed_m=a.line_m,
            minus_m=a.line_minus_m,
            plus_m=a.line_plus_m,
            east_m=a.line_m,
            north_m=0.0,
        )
        line_n, line_change = matched_pairs(fixed)
        if df.at[k, "event_conflict"]:
            n, shift = 0, np.nan
            line_n, line_change = 0, np.nan
        checks.append(
            {
                "site_id": k,
                "scene_n": len(a),
                "scene_land_n": len(land),
                "scene_land_years": land.year.nunique(),
                "matched_n": n,
                "matched_shift_m": shift,
                "line_valid_n": a.line_m.count(),
                "line_pairs": line_n,
                "line_shift_m": line_change,
                "scene_med_m": land.signed_m.median(),
                "scene_iqr_m": land.signed_m.quantile(0.75) - land.signed_m.quantile(0.25),
            }
        )
    t = df.join(pd.DataFrame(checks).set_index("site_id"))
    for name in (
        "scene_n",
        "scene_land_n",
        "scene_land_years",
        "matched_n",
        "line_valid_n",
        "line_pairs",
    ):
        t[name] = t[name].fillna(0).astype(int)
    return t


def calibrate(df):
    """Estimate a *disagreement scale*, never a survey error or false positive rate."""
    x = np.floor(df.lon).astype(int)
    y = np.floor(df.lat).astype(int)
    held = (x * 17 + y * 13) % 5 == 0
    eligible = (df.gshhg_vertex_km <= 2) & (df.kind == "wikidata") & ~df.event_conflict
    diff = (df.lc2021_m - df.wc21_m).abs()
    train = eligible & (df.lc2021_m > 0) & (df.wc21_m > 0) & ~held
    scale = max(20.0, float(np.ceil(diff[train].quantile(0.90) / 10) * 10))
    hold = held & eligible & (df.lc2020_m > 0) & (df.wc20_m > 0)
    check = (df.lc2020_m - df.wc20_m).abs()[hold]
    stats = {
        "train_n": int(train.sum()),
        "train_p90_m": float(diff[train].quantile(0.90)),
        "floor_m": scale,
        "held_n": int(hold.sum()),
        "held_median_m": float(check.median()),
        "held_p90_m": float(check.quantile(0.9)),
        "held_fraction_below_floor": float((check <= scale).mean()),
    }
    dump(OUT / "agreement.json", stats)
    return scale


def screen(df, scale):
    df["near_sea"] = df.gshhg_vertex_km <= 2.0
    df["paired_land"] = (df.wc21_m > 0) & (df.lc2021_m > 0)
    df["agreement_m"] = (df.wc21_m - df.lc2021_m).abs().where(df.paired_land)
    df["screen_ok"] = (
        df.near_sea
        & df.series_ok
        & (df.agreement_m <= scale)
        & (df.lc2025_m > 0)
        & (df.dsm_m > 0)
        & (df.zero_posts < 9)
        & df.tide_usable
        & df.wave_usable
        & ~df.event_conflict
    )
    # Sensitivity envelope for a hypothetical 1:20 foreshore; the DSM slope is NOT a beach slope.
    df["shift_floor_m"] = np.maximum(scale, 20 * df.spring_proxy_m)
    df["approach_flag"] = (
        (df.shift_m.lt(-df.shift_floor_m) & (df.sen_m_yr < 0)).astype("boolean").where(df.screen_ok)
    )
    flags = [df.recent_m <= 100, df.dsm_m <= 10, df.hs_p99_m >= 4, df.approach_flag.fillna(False)]
    df["review_count"] = sum(f.astype(int) for f in flags).astype("Int8").where(df.screen_ok)
    return df


def run():
    df = events(annual())
    # The annual observations remain available at the catalog coordinate.
    # Never publish a site change spanning a known move or removal.
    df.loc[df.event_conflict, ["shift_m", "sen_m_yr"]] = np.nan
    df.loc[df.event_conflict, "series_ok"] = False
    for name in ["dem", "tides", "waves", "ocean"]:
        extra = pd.read_parquet(OUT / (name + ".parquet"))
        if "site_id" in extra.columns:
            extra = extra.set_index("site_id")
        assert extra.index.is_unique and set(extra.index) == set(df.index)
        if name == "tides":
            extra = extra.filter(regex="^(tide_|spring_)")
        df = df.join(extra)
    # Independent identifiers can refer to the same physical structure.
    chord, _ = cKDTree(xyz(df.lat, df.lon)).query(xyz(df.lat, df.lon), k=2)
    df["another_site_30m"] = 2 * 6371008.8 * np.arcsin(chord[:, 1] / 2) <= 30
    df["pilot"] = df.index.isin(PILOT)
    df["followup"] = df.index.isin(SITES)
    df = scene_summary(df)
    df = screen(df, calibrate(df))
    alias = pd.read_parquet(RAW / "aliases.parquet")
    alias["check_link"] = alias.meters.gt(30)
    df["station_offset_max_m"] = alias.groupby("site_id").meters.max().reindex(df.index)
    df["check_position"] = df.station_offset_max_m.gt(30) | df.another_site_30m
    df.to_parquet(OUT / "coast.parquet")
    alias.to_parquet(OUT / "station_map.parquet", index=False)
    print(df.groupby("kind")[["near_sea", "series_ok", "screen_ok", "approach_flag"]].sum())
    print(df.review_count.value_counts(dropna=False))
    print(
        df.loc[
            list(PILOT),
            ["name", "recent_m", "shift_m", "matched_n", "matched_shift_m", "review_count"],
        ].to_string()
    )


if __name__ == "__main__":
    run()
