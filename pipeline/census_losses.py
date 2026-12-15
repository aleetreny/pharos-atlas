"""Spatial sensitivity of F-LAN scenarios at isolated SHOM loss locations."""

import json
import shutil
from functools import lru_cache

import numpy as np
import pandas as pd

from .census_optics import (
    CENSUS,
    CENTERS,
    CODEBOOK,
    CREDIT,
    DIST,
    METHOD,
    RADIUS,
    ROOT,
    STATES,
    STEP,
    STEPS,
    YEARS,
    grid_id,
    observations,
)
from .episode_support import SHOM
from .nearby import G, join
from .optics.dem import Terrain
from .optics.engine import RADIUS as EARTH
from .sources import sha, write


def probes(lon, lat, radius):
    """Centre and eight outer points at source uncertainty. This is not a confidence interval."""
    if not (0 < radius < 100_000):
        raise ValueError("Check uncertainty units")
    az = np.arange(0, 360, 45, dtype=float)
    x, y, _ = G.fwd(
        np.full_like(az, lon), np.full_like(az, lat), az, np.full_like(az, radius)
    )
    return np.r_[lon, x], np.r_[lat, y]


def line_class(samples, offsets, focal, eye, k):
    """Compare terrain and line of sight at sample points in the effective-Earth section."""
    distance = offsets[-1]
    if not np.isfinite(samples).all():
        return "missing"
    if samples[-1] != 0:
        return "land"
    radius = EARTH / (1 - k)
    if distance > np.sqrt(2 * radius) * (np.sqrt(focal) + np.sqrt(eye)):
        return "horizon"
    t = offsets[:-1]
    ray = focal + (eye - focal) * t / distance - t * (distance - t) / (2 * radius)
    return "shadow" if (samples[:-1] > ray).any() else "open"


def direct(terrain, r, azimuth):
    """Independent exact bearing, at most 10 m between samples. No extra DEM resolution."""
    if r.distance_m > r.night_km * 1000:
        return ("outside_range",) * 3
    if r.distance_m <= 0:
        return ("at_origin",) * 3
    offsets = np.linspace(0, r.distance_m, 1 + int(np.ceil(r.distance_m / 10)))[1:]
    x, y, _ = G.fwd(
        np.full_like(offsets, r.lon),
        np.full_like(offsets, r.lat),
        np.full_like(offsets, azimuth),
        offsets,
    )
    knots = np.column_stack([x - r.lon, y - r.lat])
    data, refs, origin = terrain.mosaic(r.lon, r.lat, knots)
    row = np.floor(origin - knots[:, 1] * 3600 + 0.5).astype(int)
    col = np.floor(refs[row, 1] + refs[row, 0] * knots[:, 0] + 0.5).astype(int)
    return tuple(
        line_class(data[row, col], offsets, r.lamp_m, eye, k)
        for eye, k in [(5, 0.13), (2, 0.0), (10, 0.2)]
    )


def classify(grid, az, distance, range_m):
    i = np.floor((az % 360) * len(CENTERS) / 360).astype(int)
    j = np.floor(distance / STEP).astype(int).clip(0, STEPS - 1)
    code = np.asarray(STATES)[grid[i, j]]
    # Use the same cell-centre convention as the polygons. Never extend the last cell.
    return np.select(
        [distance > RADIUS, distance <= 0, DIST[j] > range_m],
        ["beyond_disk", "at_origin", "outside_range"],
        default=code,
    )


@lru_cache(maxsize=12)
def radial(key, checksum):
    p = ROOT / "grids" / (key + ".npz")
    if sha(p) != checksum:
        raise ValueError("Changed terrain grid")
    with np.load(p) as z:
        array = z["state"]
    if array.shape != (len(CENTERS), STEPS) or array.max() >= len(STATES):
        raise ValueError("Malformed radial")
    return array


def temporal(rows):
    """Describe the adjacent snapshots on the calendar, without carrying values forward."""
    keys = ["reference_id", "census_id"]
    if (
        rows.duplicated(keys + ["year"]).any()
        or not rows.year.isin(YEARS).all()
        or rows[keys + ["loss_year"]].isna().any().any()
        or not rows.groupby(keys).size().eq(len(YEARS)).all()
    ):
        raise ValueError("Every pair requires all four inventory states")
    out = []
    for (loss, light), g in rows.groupby(keys):
        if g.loss_year.nunique() != 1:
            raise ValueError("Conflicting date")
        year = int(g.loss_year.iloc[0])
        left = max((y for y in YEARS if y <= year), default=None)
        right = min((y for y in YEARS if y >= year), default=None)
        category = "outside_period"
        states = None
        if left is not None and right is not None:
            d = g[g.year.isin([left, right])].sort_values("year")
            states = "|".join(d.centre)
            if not d.status.eq("computed").all():
                category = "incomplete"
            elif not d.stable.all():
                category = "unstable_position"
            elif not d.bearing_stable.all():
                category = "sensitive_to_ray_or_observer"
            elif d.centre.nunique() != 1:
                category = "changed_geometry"
            elif not d.centre.isin(["open", "shadow"]).all():
                category = "outside_comparison"
            else:
                category = (
                    "census_year_" if left == right else "bracket_"
                ) + d.centre.iloc[0]
        out.append(
            {
                "reference_id": loss,
                "census_id": light,
                "loss_year": year,
                "earlier": left,
                "later": right,
                "states": states,
                "diagnostic": category,
                "license": "CC-BY-SA-4.0",
                "treatment_eligible": False,
            }
        )
    result = pd.DataFrame(out)
    for k in ["earlier", "later"]:
        result[k] = result[k].astype("Int16")
    return result


def sensitivity(obs, losses):
    """Work in the SHOM partition. No SHOM locations, clocks, labels or votes enter F-LAN."""
    q = pd.read_parquet(
        SHOM,
        columns=[
            "record_uid",
            "lat",
            "lon",
            "raw_sha256",
            "source_id",
            "is_ukho_derived",
        ],
    )
    d = losses.merge(
        q.rename(columns={"record_uid": "reference_id"}),
        on=["reference_id", "source_id", "raw_sha256"],
        validate="1:1",
    )
    if (
        len(d) != len(losses)
        or not d.license.eq("CC-BY-SA-4.0").all()
        or d.is_ukho_derived.any()
        or not d.source_id.eq("fr_shom_wrecks").all()
        or d.causal_eligible.any()
    ):
        raise ValueError("SHOM provenance mismatch")
    d["kind"] = "wreck_physical"
    homes = obs[obs.year.eq(1863)][["census_id", "lat", "lon"]].rename(
        columns={"census_id": "station_id"}
    )
    pairs = join(d, homes).rename(columns={"station_id": "census_id"})
    positions = d.set_index("reference_id")
    runs = obs.merge(pairs[["census_id", "reference_id", "distance_m"]], on="census_id")
    rows = []
    terrain = Terrain(offline=True)
    for r in runs.sort_values(
        ["lat", "lon", "grid_id", "reference_id", "observation_id"]
    ).itertuples():
        c = positions.loc[r.reference_id]
        centre = r.status
        agreement = 0
        assessed = False
        rays = (None, None, None)
        if r.status == "computed":
            grid = radial(r.grid_id, r.radial_sha256)
            x, y = probes(c.lon, c.lat, c.position_uncertainty_m_est)
            a, _, distance = G.inv(np.full_like(x, r.lon), np.full_like(y, r.lat), x, y)
            if not np.isclose(distance[0], r.distance_m, rtol=0, atol=1e-4):
                raise ValueError("Distance mismatch")
            v = classify(grid, a, distance, r.night_km * 1000)
            centre = str(v[0])
            agreement = int((v == centre).sum())
            assessed = True
            rays = direct(terrain, r, a[0])
        rows.append(
            {
                "observation_id": r.observation_id,
                "census_id": r.census_id,
                "year": r.year,
                "reference_id": r.reference_id,
                "loss_year": int(c.loss_year),
                "distance_m": r.distance_m,
                "position_radius_m": c.position_uncertainty_m_est,
                "status": r.status,
                "centre": centre,
                "probes": 9 if assessed else 0,
                "agree": agreement,
                "stable": agreement == 9,
                "direct": rays[0],
                "low_eye": rays[1],
                "high_eye": rays[2],
                "bearing_stable": all(s == centre for s in rays),
                "license": c.license,
                "treatment_eligible": False,
            }
        )
    dem = json.loads((ROOT / "bundle/dem_manifest.json").read_bytes())
    if not all(dem.get(k) == v for k, v in terrain.files.items()):
        raise ValueError("Different elevation tiles in direct check")
    radial.cache_clear()
    return pd.DataFrame(rows)


def simultaneous(tests, obs):
    """A shadow from one light is not darkness if other sources have open bearings."""
    locations = obs.loc[obs.year.eq(1863), ["census_id", "lon", "lat"]]
    x = tests.merge(locations, on="census_id", validate="m:1", how="left")
    if x[["lon", "lat"]].isna().any().any():
        raise ValueError("Unlocated historical light")
    rows = []
    for loss, g in x.groupby("reference_id"):
        source = g[g.diagnostic.isin(["census_year_open", "bracket_open"])]
        blocked = g[g.diagnostic.isin(["census_year_shadow", "bracket_shadow"])]

        def positions(t):
            return set(zip(t.lon, t.lat, strict=True))

        open_xy = positions(source)
        shadow_xy = positions(blocked)
        # A second entry at exactly the same coordinate might be the same light.
        mixed = sum(bool(open_xy - {xy}) for xy in shadow_xy)
        rows.append(
            {
                "reference_id": loss,
                "loss_year": int(g.loss_year.iloc[0]),
                "nearby_records": len(g),
                "nearby_points": len(positions(g)),
                "open_points": len(open_xy),
                "shadow_points": len(shadow_xy),
                "shadow_with_other_open": mixed,
                "outside_period": bool(g.diagnostic.eq("outside_period").all()),
                "not_classified_records": len(g) - len(source) - len(blocked),
                "census_year": int(g.loss_year.iloc[0]) in YEARS,
                "license": "CC-BY-SA-4.0",
                "treatment_eligible": False,
            }
        )
    return pd.DataFrame(rows)


def validate_inventory(frame, meta):
    if (
        meta["method"] != METHOD
        or meta["sha256"] != sha(CENSUS)
        or meta["codebook_sha256"] != sha(CODEBOOK)
        or meta["counts"] != frame.status.value_counts().to_dict()
        or frame.historical_exposure_verified.ne(False).any()
    ):
        raise ValueError("F-LAN inputs or method changed")
    source = observations()
    cols = source.columns.drop("status")
    pd.testing.assert_frame_equal(frame[cols], source[cols], check_exact=True)
    candidate = source.status.eq("candidate")
    if (
        not frame.status[~candidate].equals(source.status[~candidate])
        or not frame.status[candidate].isin(["computed", "dsm_conflict"]).all()
        or frame.grid_id[~candidate].notna().any()
        or frame.grid_id[candidate].tolist()
        != [grid_id(r) for r in source[candidate].itertuples()]
    ):
        raise ValueError("Invalid mapping to census grids")


def stage(root):
    src = ROOT / "bundle"
    target = root / "separate/flan"
    target.mkdir(exist_ok=True, parents=True)
    expected = json.loads((ROOT / "hashes.json").read_bytes())
    if set(expected) != {
        "observations.parquet",
        "dem_manifest.json",
        "sources.json",
        "vectors.json",
        "views.fgb",
        "views.parquet",
        "views.pmtiles",
    }:
        raise ValueError("Incomplete or unexpected census package")
    tiles = json.loads((src / "dem_manifest.json").read_bytes())
    for layer in ("world", "hydro", "potential", "additional", "relief"):
        path = root / layer / "dem_manifest.json"
        if path.exists():
            other = json.loads(path.read_bytes())
            if any(
                tiles[k]["sha256"] != other[k]["sha256"]
                for k in tiles.keys() & other.keys()
            ):
                raise ValueError(f"Inconsistent terrain in {layer}")
    for key, checksum in expected.items():
        if sha(src / key) != checksum:
            raise ValueError(key)
        shutil.copyfile(src / key, target / key)
    dest = root / "separate/shom"
    frame = pd.read_parquet(target / "observations.parquet")
    validate_inventory(frame, json.loads((target / "sources.json").read_bytes()))
    losses = pd.read_parquet(dest / "losses.parquet")
    states = sensitivity(frame, losses)
    tests = temporal(states)
    overlap = simultaneous(tests, frame)
    for name, table in [
        ("census_probes", states),
        ("census_brackets", tests),
        ("census_overlap", overlap),
    ]:
        table.to_parquet(dest / (name + ".parquet"), index=False, compression="zstd")
    write(
        dest / "census_report.json",
        {
            "license": "CC-BY-SA-4.0",
            "credit": "SHOM, épaves. " + CREDIT,
            "observed_historical_exposure": False,
            "estimate": None,
            "losses": len(losses),
            "nearby_losses": tests.reference_id.nunique(),
            "pairs": len(tests),
            "scenarios": len(states),
            "assessed": int(states.probes.gt(0).sum()),
            "centre_matches_direct": int(states.centre.eq(states.direct).sum()),
            "all_scenarios": int((states.stable & states.bearing_stable).sum()),
            "states": states.centre.value_counts().to_dict(),
            "stable": states[states.stable].centre.value_counts().to_dict(),
            "temporal": tests.diagnostic.value_counts().to_dict(),
            "losses_with_comparison": int(
                (overlap.open_points + overlap.shadow_points).gt(0).sum()
            ),
            "losses_in_shadow": int(overlap.shadow_points.gt(0).sum()),
            "losses_with_both": int(overlap.shadow_with_other_open.gt(0).sum()),
            "roster_sha256": sha(target / "observations.parquet"),
            "source_sha256": sha(dest / "losses.parquet"),
        },
    )
