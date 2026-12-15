"""Integrity checks and manifests for an *offline* published extraction."""

import argparse
import importlib.metadata
import json
import platform
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from .inputs import OUT, PILOT, RAW, digest, dump, positions
from .summary import YEARS
from .waves import DAYS

NOTICE = """Experimental scientific screening only. Not for navigation or property decisions.
Source positions: Wikidata (CC0), NGA and USCG. Retain source identifiers and snapshot status.
Contains modified Copernicus Sentinel data 2017–2026, processed by ESA and distributed by Element 84.
ESA WorldCover 2020 and 2021 products © ESA WorldCover project / Contains modified Copernicus Sentinel data (2020, 2021) processed by ESA WorldCover consortium. CC BY 4.0.
10 m Annual Land Use Land Cover, Impact Observatory, Microsoft and Esri. CC BY 4.0.
produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved.
GSHHG 2.3.7, Wessel and Smith, University of Hawaii and NOAA. See GSHHG_LICENSE.txt.
GFS-Wave analyses: NOAA/NCEP. Buoy observations: NOAA/NDBC. Water levels: NOAA/CO-OPS.
HAMTIDE11a, Taguchi et al. Distributed in netCDF format by the Integrated Climate Data Center (ICDC), CEN, University of Hamburg, Hamburg, Germany.
Review terms before redistribution. See research/coast.md for methods, sources and exclusions.
"""


def validate():
    data = pd.read_parquet(OUT / "coast.parquet")
    obs = pd.read_parquet(OUT / "scenes.parquet")
    annual = pd.read_parquet(OUT / "annual.parquet")
    stations = pd.read_parquet(OUT / "station_map.parquet")
    assert data.index.is_unique and data.index.equals(positions().index)
    assert stations.id.is_unique and stations.site_id.isin(data.index).all()
    assert data.review_count.notna().equals(data.screen_ok)
    assert data.review_count.dropna().between(0, 4).all()
    assert (
        not data.loc[data.event_conflict, ["shift_m", "matched_shift_m", "line_shift_m"]]
        .notna()
        .any()
        .any()
    )
    assert (data.screen_ok <= data.series_ok).all()
    assert (data.hs_p99_m.dropna() >= 0).all() and data.slope_deg.dropna().between(0, 90).all()
    assert data.wave_n.le(len(DAYS)).all()
    assert data.loc[data.wave_usable, "wave_km"].max() <= 40.0
    assert data.loc[data.tide_usable, "tide_km"].max() <= 25.0
    assert len(annual) == len(data) * (len(YEARS) + 2)
    assert not annual.duplicated(["site_id", "year", "source"]).any()
    assert annual.signed_m.dropna().abs().le(750).all()
    assert annual[annual.status == "land"].signed_m.ge(0).all()
    assert annual[annual.status == "water_at_site"].signed_m.le(0).all()
    assert annual.signed_m.notna().equals(annual.status.isin(["land", "water_at_site"]))
    assert not obs.duplicated(["site_id", "utc"]).any()
    assert len(obs) == len(list((RAW / "s2").glob("*/*.npz"))) == data.scene_n.sum()
    assert obs.site_id.isin(data.index).all()
    assert not obs[obs.status == "radiometry_review"].signed_m.notna().any()
    assert obs.groupby("site_id").size().equals(data.loc[data.scene_n > 0, "scene_n"].sort_index())
    assert set(PILOT) <= set(obs.site_id)
    for p in RAW.glob("*_missing.json"):
        name = p.stem.removesuffix("_missing")
        if "pilot" not in name:
            missing = json.loads(p.read_text())
            files = list((RAW / name).glob("*.npz"))
            assert len(files) + len(missing) == len(data), name
    assert not list(RAW.rglob("*.part")) and not list(RAW.rglob("*.partial"))
    buoy = pd.read_parquet(OUT / "buoy_checks.parquet")
    tide = pd.read_parquet(OUT / "tide_checks.parquet")
    assert not buoy.duplicated(["station", "day"]).any() and buoy.day.str.startswith("2024").all()
    assert not tide.duplicated(["station", "utc"]).any()
    assert all((RAW / "gfswave" / (day + ".grib2")).exists() for day in DAYS)
    return data, obs, annual, buoy, tide


def coverage(d):
    return {
        "positions": len(d),
        "countries": d.country.nunique(),
        "within_2km": int(d.near_sea.sum()),
        "dem": int(d.slope_deg.count()),
        "all_zero_3x3": int((d.zero_posts == 9).sum()),
        "wave": int(d.wave_usable.sum()),
        "tide": int(d.tide_usable.sum()),
        "wc21_land": int((d.wc21_m > 0).sum()),
        "lc2025_land": int((d.lc2025_m > 0).sum()),
        "annual_boundary_2plus": int((d.years_boundary >= 2).sum()),
        "annual_land_2plus": int((d.years_land >= 2).sum()),
        "annual_land_9": int((d.years_land == 9).sum()),
        "series_ok": int(d.series_ok.sum()),
        "screen_ok": int(d.screen_ok.sum()),
        "approach": int(d.approach_flag.sum()),
        "review_count": {str(k): int(v) for k, v in d.review_count.value_counts().items()},
        "raw_sites": int(d.scene_n.gt(0).sum()),
        "raw_land_2years": int(d.scene_land_years.ge(2).sum()),
        "matched_shifts": int(d.matched_shift_m.count()),
        "line_shifts": int(d.line_shift_m.count()),
        "events": int(d.event_conflict.sum()),
        "other_record_nearby": int(d.another_site_30m.sum()),
    }


def checks(d, obs, annual, buoy, tide):
    checks = {
        "all": coverage(d),
        "wikidata": coverage(d[d.kind == "wikidata"]),
        "p571_proxy": coverage(d[d.p571.between(1300, 1913)]),
        "pilot": coverage(d[d.pilot]),
        "followup": coverage(d[d.followup]),
        "unique_scene_ids": obs.scene.nunique(),
        "followup_windows": int(d.loc[d.followup, "scene_n"].sum()),
        "raw_land_2years_before_followup": int(d.loc[~d.followup, "scene_land_years"].ge(2).sum()),
        "annual_rows": len(annual),
        "scene_status": dict(Counter(obs.status)),
        "scene_count": len(obs),
        "scene_year": {str(k): len(v) for k, v in obs.groupby("year")},
        "scenes_with_tide": int(obs.tide_m.count()),
        "transects": int(obs.line_m.count()),
        "buoys": {
            "n": len(buoy),
            "sites": buoy.station.nunique(),
            "mae_m": float((buoy.gfs_m - buoy.buoy_m).abs().mean()),
            "bias_m": float((buoy.gfs_m - buoy.buoy_m).mean()),
            "corr": float(buoy.gfs_m.corr(buoy.buoy_m)),
        },
        "tides": {
            s: {
                "n": len(g),
                "mae_m": float((g.model_m - g.height_m).abs().mean()),
                "corr": float(g.model_m.corr(g.height_m)),
            }
            for s, g in tide.groupby("station")
        },
    }
    checks["sensitivity"] = {
        str(beta): int(
            (
                d.screen_ok
                & (d.sen_m_yr < 0)
                & (
                    d.shift_m
                    < -np.maximum(
                        json.loads((OUT / "agreement.json").read_text())["floor_m"],
                        d.spring_proxy_m / beta,
                    )
                )
            ).sum()
        )
        for beta in [0.02, 0.05, 0.1]
    }
    return checks


def paths():
    return sorted(
        [p for p in RAW.rglob("*") if p.is_file()]
        + [p for p in OUT.iterdir() if p.name not in ("SHA256SUMS", "manifest.json")]
        + list(Path("pipeline/coast").glob("*.py"))
    )


def seal():
    stats = checks(*validate())
    dump(OUT / "metrics.json", stats)
    (OUT / "NOTICE.txt").write_text(NOTICE)
    env = {
        p: importlib.metadata.version(p)
        for p in (
            "pandas",
            "pyarrow",
            "numpy",
            "requests",
            "rasterio",
            "shapely",
            "scipy",
            "utide",
            "pyogrio",
        )
    }
    env["python"] = platform.python_version()
    entries = paths()
    sizes = Counter()
    files = {}
    with (OUT / "SHA256SUMS").open("w") as out:
        for p in entries:
            n = p.stat().st_size
            sizes["raw" if RAW in p.parents else "processed" if OUT in p.parents else "code"] += n
            sha = digest(p)
            out.write(f"{sha}  {p}\n")
            if OUT in p.parents:
                files[p.name] = {"bytes": n, "sha256": sha}
    assert sum(sizes.values()) + (OUT / "SHA256SUMS").stat().st_size < 7_990_000_000
    dump(
        OUT / "manifest.json",
        {
            "entries": len(entries),
            "bytes_excluding_manifests": dict(sizes),
            "checksums_sha256": digest(OUT / "SHA256SUMS"),
            "files": files,
            "environment": env,
            "upstream": json.loads((RAW / "snapshot.json").read_text()),
        },
    )
    print("sealed", len(entries), dict(sizes), digest(OUT / "manifest.json"))


def verify():
    manifest = json.loads((OUT / "manifest.json").read_text())
    assert manifest["checksums_sha256"] == digest(OUT / "SHA256SUMS")
    expected = (OUT / "SHA256SUMS").read_text().splitlines()
    files = paths()
    assert len(files) == len(expected) == manifest["entries"]
    for p, line in zip(files, expected):
        sha, name = line.split("  ", 1)
        if str(p) != name or digest(p) != sha:
            raise ValueError(f"changed file {p}")
    assert checks(*validate()) == json.loads((OUT / "metrics.json").read_text())
    print("verified", len(files), "files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", action="store_true")
    if parser.parse_args().verify:
        verify()
    else:
        seal()
