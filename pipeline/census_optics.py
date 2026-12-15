"""F-LAN's reported lamp heights and night ranges on contemporary GLO-30 terrain.

The observational unit is a light-list record at a census. No interpolated
installation or loss dates, emissions, intensity, or historical visibility.
"""

import argparse
import hashlib
import math

import numpy as np
import pandas as pd

from .episodes import CENSUS
from .fr_optics.build import FLAN_SHA
from .optics import engine
from .optics.dem import NOTICE, Terrain
from .optics.geometry import vectorize, write_vectors
from .sources import OUT, sha, write

ROOT = OUT / "census_optics"
YEARS = (1837, 1846, 1863, 1872)
STEP = 30
RADIUS = 15 * 1852
STEPS = RADIUS // STEP
EDGES = np.linspace(0, 360, 721)
CENTERS = (EDGES[1:] + EDGES[:-1]) / 2
DIST = STEP * (np.arange(STEPS) + 0.5)
METHOD = "census-v1_720x926_eye5_k013"
CODEBOOK = CENSUS.with_name("F-LAN_Codebook.rtf")
CREDIT = "Litvine & Dunn, French historical light aids to navigation (F-LAN), doi:10.5281/zenodo.4597013, CC BY 4.0"
STATES = ("land", "open", "shadow", "horizon", "missing")


def observations():
    if sha(CENSUS) != FLAN_SHA:
        raise ValueError("Changed F-LAN")
    f = pd.read_csv(CENSUS, encoding_errors="replace")
    f = f.loc[f.ID_FLAN.str.startswith("1863_", na=False)]
    if (
        len(f) != 275
        or not f.ID_FLAN.is_unique
        or f[["LONGITUDE", "LATITUDE"]].isna().any().any()
    ):
        raise ValueError("Expected the original geolocated 1863 roster")
    parts = []
    for year in YEARS:
        d = f[
            [
                "ID_FLAN",
                "NAME",
                "LATITUDE",
                "LONGITUDE",
                f"TYPE_{year}",
                f"HEIGHT_FROM_HIGH_SEA_LEVEL_M_{year}",
                f"VISIBILITY_{year}_KM",
            ]
        ].copy()
        d.columns = ["census_id", "name", "lat", "lon", "optic", "lamp_m", "night_km"]
        d["year"] = year
        d["observation_id"] = d.census_id + "@" + str(year)
        d["shared_coordinates"] = d.duplicated(["lat", "lon"], keep=False)
        d["status"] = np.select(
            [
                d.optic.isna(),
                d.name.str.contains(r"(?i)\bflottan", na=False),
                ~d.lamp_m.gt(0) | ~d.night_km.gt(0),
            ],
            ["unobserved", "floating", "missing_physics"],
            default="candidate",
        )
        parts.append(d)
    return (
        pd.concat(parts, ignore_index=True)
        .sort_values(["lat", "lon", "year", "census_id"])
        .reset_index(drop=True)
    )


def grid_id(r):
    # Identical positions, height and range share one calculation, never a station ID.
    key = (METHOD, float(r.lon), float(r.lat), float(r.lamp_m), float(r.night_km))
    return "fc-" + hashlib.sha256(repr(key).encode()).hexdigest()[:24]


def within(state, night_km, code):
    return (state == code) & (DIST[None, :] <= night_km * 1000)


def area(mask):
    return float((mask.sum(axis=0) @ DIST) * math.radians(0.5) * STEP * 1e-6)


def geometry(mask, r, kind):
    geom = vectorize(mask, EDGES, STEP, r.lon, r.lat)
    size = engine.GEOD.geometry_area_perimeter(geom)[0] / 1e6
    reference = area(mask)
    if not geom.is_valid or not size > 0 or abs(size / reference - 1) > 0.002:
        raise ValueError((r.census_id, kind, size, reference))
    return {
        "fid_opt": r.grid_id + "/" + kind,
        "light_id": r.grid_id,
        "kind": kind,
        "visibility_nm": 0,
        "colour": "",
        "geodesic_km2": size,
        "cell_km2": reference,
        "geometry": geom,
    }


def compute(terrain, d):
    """All available list snapshots at one location, sharing the same DEM crop."""
    r = d.iloc[0]
    ground = terrain.sample(r.lon, r.lat)
    if not math.isfinite(ground):
        raise ValueError(r.census_id)
    knots, stride = engine.geodesics(r.lon, r.lat, CENTERS, STEPS, STEP)
    mosaic = terrain.mosaic(r.lon, r.lat, knots)
    for row in d.itertuples():
        result = {
            "grid_id": row.grid_id,
            "source_dsm_m": ground,
            "status": "dsm_conflict",
        }
        if row.lamp_m <= ground:
            yield result, []
            continue
        state = engine.trace(mosaic, knots, stride, STEPS, STEP, row.lamp_m)
        if np.any(state == engine.MISSING):
            raise ValueError("Incomplete terrain")
        path = ROOT / "grids" / (row.grid_id + ".npz")
        np.savez_compressed(path, state=state)
        result.update(status="computed", radial_sha256=sha(path))
        vectors = []
        for kind, code in (("open", engine.VISIBLE), ("shadow", engine.SHADOW)):
            mask = within(state, row.night_km, code)
            result[kind + "_km2"] = area(mask)
            if mask.any():
                vectors.append(geometry(mask, row, kind))
        yield result, vectors


def run(offline):
    (ROOT / "grids").mkdir(exist_ok=True, parents=True)
    target = ROOT / "bundle"
    target.mkdir(exist_ok=True)
    obs = observations()
    work = obs[obs.status.eq("candidate")].copy()
    work["grid_id"] = [grid_id(r) for r in work.itertuples()]
    unique = work.drop_duplicates(["lon", "lat", "lamp_m", "night_km"])
    if not unique.grid_id.is_unique:
        raise ValueError("Grid collision")
    profiles = []
    shapes = []
    terrain = Terrain(offline)
    for n, (_, part) in enumerate(unique.groupby(["lat", "lon"]), 1):
        for row, features in compute(terrain, part):
            profiles.append(row)
            shapes.extend(features)
        if n % 25 == 0:
            print(
                "positions",
                n,
                "grids",
                len(profiles),
                "polygons",
                len(shapes),
                flush=True,
            )
    obs["grid_id"] = work.grid_id
    obs = obs.merge(
        pd.DataFrame(profiles).rename(columns={"status": "computed_status"}),
        on="grid_id",
        how="left",
        validate="m:1",
    )
    obs["status"] = obs.pop("computed_status").fillna(obs.status)
    obs["historical_exposure_verified"] = False
    if len(obs) != 1100 or obs.status.eq("candidate").any():
        raise ValueError("Incomplete population")
    obs.to_parquet(target / "observations.parquet", compression="zstd", index=False)
    write(target / "dem_manifest.json", terrain.files)
    write(
        target / "sources.json",
        {
            "method": METHOD,
            "terrain": NOTICE,
            "roster": CREDIT,
            "sha256": sha(CENSUS),
            "codebook_sha256": sha(CODEBOOK),
            "ocean": sorted(terrain.ocean),
            "radius_m": RADIUS,
            "step_m": STEP,
            "eye_m": 5,
            "k": 0.13,
            "status": "conditional geometry within reported night range on modern topography",
            "historical_exposure_verified": False,
            "known_sectors": False,
            "allard_inferred": False,
            "counts": obs.status.value_counts().to_dict(),
            "unique_inputs": len(unique),
            "computed_grids": int(pd.DataFrame(profiles).status.eq("computed").sum()),
        },
    )
    print(
        "observations",
        obs.status.value_counts().to_dict(),
        "vectors",
        len(shapes),
        flush=True,
    )
    vector_receipt = write_vectors(shapes, target)
    if vector_receipt["pmtiles_missing_ids"]:
        raise ValueError("Missing maxzoom feature")
    write(target / "vectors.json", vector_receipt)
    write(ROOT / "hashes.json", {p.name: sha(p) for p in sorted(target.iterdir())})
    print(vector_receipt)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    run(offline=not parser.parse_args().fetch)
