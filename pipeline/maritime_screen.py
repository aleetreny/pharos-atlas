"""Join documentary losses to modern sight lines and test the support for historical comparisons."""

import json
import numpy as np
import pandas as pd
from .nearby import G, UNIT, join, RADIUS_NM
from .sources import OUT, sha, write

BASE = OUT / "research_only/maritime"
DATA = OUT / "maritime/casualties_19c_open_non_ukho.parquet"
CHRON = OUT / "research_only/nearby/dated_claims.parquet"
OPT = OUT / "world/optics.parquet"
STATIONS = OUT / "global/stations.parquet"
SPECTRA = OUT / "world/photometry.parquet"
LABELS = np.array(["land", "open", "shadow", "horizon", "unknown", "outside"])


def probe(grid, lon, lat, radii):
    """Classify each centre and two rings of 8 bearings. Radii are sensitivity assumptions."""
    n = len(lon)
    directions = np.arange(16) * 45.0
    x, y, _ = G.fwd(
        np.repeat(lon, 16),
        np.repeat(lat, 16),
        np.tile(directions, n),
        np.repeat(radii, 16) * np.tile(np.repeat([0.5, 1.0], 8), n),
    )
    x = np.column_stack([lon, x.reshape(n, 16)]).ravel()
    y = np.column_stack([lat, y.reshape(n, 16)]).ravel()
    az, _, d = G.inv(
        np.full_like(x, float(grid["lon"])), np.full_like(y, float(grid["lat"])), x, y
    )
    i = np.searchsorted(grid["edges"], az % 360, side="right") - 1
    j = np.floor(d / float(grid["step_m"])).astype(int)
    states = grid["state"]
    s = np.full(len(j), 5)
    inside = j < states.shape[1]
    s[inside] = states[i[inside], j[inside]]
    return s.reshape(n, 17), grid["colours"][i].reshape(n, 17), d.reshape(n, 17)


def classify(pairs, obs):
    stations = pd.read_parquet(OPT)
    active = stations[
        stations.samples.notna() & ~stations.status.eq("terrain_only_direction_unknown")
    ][["light_id", "station_id", "job", "shard"]]
    lookup = obs.set_index("reference_id")
    spect = pd.read_parquet(SPECTRA).set_index(["light_id", "colour"])
    sources = {
        x["light_id"]: b.parent / x["file"]
        for b in sorted((OUT / "world").glob("radial-*/batch-*.json"))
        for x in json.loads(b.read_bytes())["rows"]
        if "file" in x
    }
    temp = pairs.merge(active, on="station_id")
    output = []
    receipts = {}
    for light, part in temp.groupby("light_id"):
        r = lookup.loc[part.reference_id]
        f = sources[light]
        receipt = OUT / part.shard.iloc[0] / "manifest.json"
        digest = json.loads(receipt.read_bytes())["ids"][light]["sha256"]
        if sha(f) != digest:
            raise ValueError("Grid changed")
        receipts[str(f)] = digest
        with np.load(f, allow_pickle=False) as grid:
            if str(grid["light_id"]) != light:
                raise ValueError("Wrong grid")
            s, c, d = probe(
                grid,
                r.lon.to_numpy(float),
                r.lat.to_numpy(float),
                r.position_uncertainty_m_est.to_numpy(float),
            )
        out = part[["reference_id", "station_id", "light_id"]].copy()
        out["modern_state"] = LABELS[s[:, 0]]
        out["modern_colour"] = c[:, 0]
        out["light_distance_m"] = d[:, 0]
        out["stable_terrain"] = (s == s[:, :1]).all(axis=1)
        out["stable_sector"] = (c == c[:, :1]).all(axis=1)
        out["modern_n_open"] = (s == 1).sum(axis=1)
        out["modern_n_shadow"] = (s == 2).sum(axis=1)
        for scenario in ["clear", "haze", "fog"]:
            ranges = spect.loc[light][scenario + "_nm"].to_dict()
            within = np.zeros_like(s, dtype=bool)
            for label in np.unique(c):
                if label:
                    within[c == label] = d[c == label] <= UNIT * ranges[label]
            vis = within & (s == 1)
            valid = np.isin(s, [1, 2, 3])
            out["visible_" + scenario] = pd.array(
                np.where(valid[:, 0], vis[:, 0].astype(object), None), dtype="boolean"
            )
            out["stable_" + scenario] = (valid & (vis == vis[:, :1])).all(axis=1)
            if scenario == "clear":
                out["all_in_clear_sector"] = within.all(axis=1)
        out["historical_exposure"] = pd.array([None] * len(out), dtype="boolean")
        output.append(out)
    if not output:
        raise ValueError("No optical overlap")
    return pd.concat(output, ignore_index=True), receipts


def match_balance(t):
    """One-to-one maximum cardinality matches on source, light, time band and radial distance."""
    from scipy.sparse.csgraph import maximum_bipartite_matching
    from scipy.sparse import csr_matrix

    pairs = []
    for keys, a in t.groupby(["light_id", "source_id", "decade"]):
        l = a[a.modern_state.eq("open")]
        r = a[a.modern_state.eq("shadow")]
        if l.empty or r.empty:
            continue
        delta = np.abs(
            l.light_distance_m.to_numpy()[:, None] - r.light_distance_m.to_numpy()
        )
        for tolerance in (100, 500, 1000):
            eligible = csr_matrix(delta <= tolerance)
            idx = maximum_bipartite_matching(eligible, perm_type="column")
            for i, j in enumerate(idx):
                if j >= 0:
                    pairs.append(
                        dict(
                            light_id=keys[0],
                            source_id=keys[1],
                            decade=int(keys[2]),
                            tolerance_m=tolerance,
                            open_reference=l.reference_id.iloc[i],
                            shadow_reference=r.reference_id.iloc[j],
                            difference_m=delta[i, j],
                        )
                    )
    return pd.DataFrame(
        pairs,
        columns="light_id source_id decade tolerance_m open_reference shadow_reference difference_m".split(),
    )


def calendar_precision(rows):
    """Preserve the source components but never silently roll an impossible date into the next month."""
    from calendar import monthrange

    result = rows.copy()

    def valid(year, month, day):
        if pd.isna(month):
            return pd.isna(day)
        if not 1 <= month <= 12:
            return False
        return pd.isna(day) or 1 <= day <= monthrange(int(year), int(month))[1]

    bad = pd.Series(
        [
            not valid(y, m, d)
            for y, m, d in zip(
                rows.loss_year, rows.loss_month, rows.loss_day, strict=True
            )
        ],
        index=rows.index,
        dtype=bool,
    )
    result["invalid_calendar_date"] = bad
    for key in ["loss_month", "loss_day"]:
        result["reported_" + key] = rows[key].where(bad)
        result.loc[bad, key] = pd.NA
    result.loc[bad, "loss_date_precision"] = "year"
    return result


def run():
    BASE.mkdir(exist_ok=True, parents=True)
    d = pd.read_parquet(DATA)
    d = d[d.is_canonical_open_non_ukho & d.has_valid_coords].copy()
    if not (
        d.open_redistribution_ok
        & ~d.is_ukho_derived
        & ~d.is_restricted_source
        & d.loss_year.between(1800, 1913)
    ).all():
        raise ValueError("Contaminated input")
    if not d.record_uid.is_unique or not d.position_uncertainty_m_est.gt(0).all():
        raise ValueError("Missing identity or precision")
    d["reference_id"] = d.record_uid
    d["kind"] = "documentary_loss"
    d["coincident"] = d.duplicated(["lat", "lon"], keep=False)
    d["decade"] = d.loss_year // 10 * 10
    d["causal_eligible"] = False
    keep = "reference_id source_id source_name source_record_id source_url raw_sha256 license vessel_name loss_year loss_month loss_day loss_date_precision cause_harmonized is_night_mentioned is_day_mentioned has_fog_mention position_uncertainty_class position_uncertainty_m_est coincident causal_eligible decade".split()
    rows = calendar_precision(d[keep])
    stations = pd.read_parquet(STATIONS)
    pairs = join(d, stations[stations.has_coordinates])
    # Exclude narrative evidence and exact wreck coordinates from the package.
    geo, grids = classify(pairs, d)
    pairs = pairs.drop(columns=["azimuth_deg", "kind"])
    chron = pd.read_parquet(CHRON)
    dates = chron[chron.year_first_lit.notna()]
    dates = dates[~dates.station_id.duplicated(keep=False)]
    pairs = pairs.merge(
        dates[
            [
                "station_id",
                "year_first_lit",
                "year_fresnel_upgrade",
                "pure_fresnel_conversion_candidate",
            ]
        ],
        on="station_id",
        how="left",
        validate="m:1",
    )
    pairs["possible_pure_retrofit"] = pairs.pure_fresnel_conversion_candidate.eq(
        True
    ).fillna(False)
    pairs = pairs.drop(columns="pure_fresnel_conversion_candidate")
    pairs = pairs.merge(
        rows[["reference_id", "loss_year"]], on="reference_id", validate="m:1"
    )
    pairs["event_time"] = pairs.loss_year - pairs.year_first_lit
    pairs["lens_time"] = pairs.loss_year - pairs.year_fresnel_upgrade
    z = geo.merge(rows, on="reference_id", validate="m:1").merge(
        pairs, on=["station_id", "reference_id", "loss_year"], validate="m:1"
    )
    marine = z[z.modern_state.isin(["open", "shadow"])]
    stable = marine[
        marine.stable_terrain & marine.stable_sector & marine.all_in_clear_sector
    ]
    fine = stable[
        ~stable.coincident
        & stable.position_uncertainty_m_est.le(500)
        & stable.position_uncertainty_class.ne("named_place_centroid")
    ]
    balance = match_balance(fine)
    if (
        geo.duplicated(["light_id", "reference_id"]).any()
        or pairs.duplicated(["station_id", "reference_id"]).any()
    ):
        raise ValueError("Duplicate pairs")
    report = dict(
        inputs={str(f): sha(f) for f in (DATA, CHRON, OPT, STATIONS, SPECTRA)},
        n=len(d),
        invalid_calendar_dates=int(rows.invalid_calendar_date.sum()),
        usable_calendar_days=int(rows.loss_day.notna().sum()),
        sources=int(d.source_id.nunique()),
        day_mentions=int(d.is_day_mentioned.sum()),
        night_mentions=int(d.is_night_mentioned.sum()),
        fog_mentions=int(d.has_fog_mention.sum()),
        named_centroids=int(
            d.position_uncertainty_class.eq("named_place_centroid").sum()
        ),
        repeated_positions=int(d.coincident.sum()),
        nearby=len(pairs),
        radius_nm=RADIUS_NM,
        loss_counts_by_radius_nm={
            r: int(pairs[pairs.distance_m <= r * UNIT].reference_id.nunique())
            for r in [1, 3, 5, 10, 15]
        },
        linked_stations=int(pairs.station_id.nunique()),
        grid_pairs=len(geo),
        grids=len(grids),
        states=geo.modern_state.value_counts().to_dict(),
        open_or_shadow=len(marine),
        stable_in_clear_sector=len(stable),
        precise_unique_stable=len(fine),
        matched_by_tolerance_m={
            t: int(balance.tolerance_m.eq(t).sum()) for t in [100, 500, 1000]
        },
        matched_with_first_light=int(fine.year_first_lit.notna().sum()),
        matched_with_lens=int(fine.possible_pure_retrofit.sum()),
        light_time_mention=int((fine.is_day_mentioned | fine.is_night_mentioned).sum()),
        by_time={
            str(w): dict(
                stations=int(t.station_id.nunique()),
                before=int(t.loc[t.event_time.lt(0), "reference_id"].nunique()),
                after=int(t.loc[t.event_time.gt(0), "reference_id"].nunique()),
                both_sides=int(
                    t.groupby("station_id")
                    .event_time.agg(lambda x: bool(x.gt(0).any() and x.lt(0).any()))
                    .sum()
                ),
            )
            for w in (5, 10, 20)
            for t in [fine[fine.event_time.abs().le(w)]]
        },
        verified_historical_exposure=0,
        publishable=False,
        estimate=None,
        outputs={},
    )
    for name, frame in [
        ("losses", rows),
        ("station_losses", pairs),
        ("optical_context", geo),
        ("matched_distances", balance),
    ]:
        p = BASE / (name + ".parquet")
        frame.to_parquet(p, index=False, compression="zstd")
        report["outputs"][name] = sha(p)
    write(BASE / "grid_provenance.json", grids)
    write(BASE / "report.json", report)
    print({k: v for k, v in report.items() if k not in ("inputs", "outputs")})


if __name__ == "__main__":
    run()
