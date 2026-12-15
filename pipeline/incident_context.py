"""Place references and clock sensitivity for optically reviewed incidents, independent of atlas lights."""

import calendar
import datetime
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from .sources import OUT, sha, write, fetch

ROOT = OUT / "research_only/passages"
KEYS = ["volume", "pdf_page", "line", "sha256"]
GEO = "https://download.geonames.org/export/dump/YE.zip"
NOTE = (
    "GeoNames (CC BY 4.0), https://www.geonames.org/. Modern reference features only."
)
SOLAR = "https://www.gml.noaa.gov/grad/solcalc/solareqns.PDF"


def elevation(day, lat, local_minutes):
    # NOAA fractional-year approximation; local mean solar time, no daylight saving or UTC assumption.
    year = 366 if calendar.isleap(day.year) else 365
    gamma = (
        2
        * np.pi
        / year
        * (day.timetuple().tm_yday - 1 + (np.asarray(local_minutes) - 720) / 1440)
    )
    return fractional_elevation(gamma, lat, local_minutes)


def fractional_elevation(gamma, lat, local_minutes):
    """Solar elevation for the NOAA fractional year and local mean solar minutes."""
    c, s = np.cos, np.sin
    correction = 229.18 * (
        0.000075
        + 0.001868 * c(gamma)
        - 0.032077 * s(gamma)
        - 0.014615 * c(2 * gamma)
        - 0.040849 * s(2 * gamma)
    )
    decl = (
        0.006918
        - 0.399912 * c(gamma)
        + 0.070257 * s(gamma)
        - 0.006758 * c(2 * gamma)
        + 0.000907 * s(2 * gamma)
        - 0.002697 * c(3 * gamma)
        + 0.00148 * s(3 * gamma)
    )
    hour = np.deg2rad((local_minutes + correction) / 4 - 180)
    phi = np.deg2rad(lat)
    return np.rad2deg(
        np.arcsin(np.clip(s(phi) * s(decl) + c(phi) * c(decl) * c(hour), -1, 1))
    )


def regimes(day, lat, clock, uncertainty):
    h, m = map(int, clock.split(":"))
    if not 0 <= h < 24 or not 0 <= m < 60:
        raise ValueError("Invalid local clock")
    t = h * 60 + m + np.arange(-uncertainty, uncertainty + 1)
    z = elevation(day, lat, t)
    regime = (
        "sun_below_minus_6"
        if max(z) < -6
        else ("sun_above_horizon" if min(z) > 0 else "sensitive_or_twilight")
    )
    return float(z.min()), float(z.max()), regime


def places(gazetteer, yemen, ids):
    g = pd.read_parquet(gazetteer, filters=[("gazetteer_id", "in", list(ids))])
    g = g[g.source.str.lower().str.startswith("geonames")]
    with zipfile.ZipFile(yemen) as z:
        rows = (r.decode().split("\t") for r in z.open("YE.txt"))
        (r,) = [
            r
            for r in rows
            if r[0] == "77111" and r[7] == "ISL" and r[1] == "Perim Island"
        ]
    extra = dict(
        gazetteer_id="geonames:77111",
        country_code="YE",
        feature_code=r[7],
        lat=float(r[4]),
        lon=float(r[5]),
    )
    g = pd.concat([g[list(extra)], pd.DataFrame([extra])]).drop_duplicates()
    if not g.gazetteer_id.is_unique or set(g.gazetteer_id) != ids:
        raise ValueError("Ambiguous place reference")
    return g.rename(columns={"lat": "reference_lat", "lon": "reference_lon"})


def build():
    reviewed = ROOT / "review.parquet"
    if (
        sha(reviewed)
        != json.loads((ROOT / "report.json").read_bytes())["review_sha256"]
    ):
        raise ValueError("Stale incident review")
    review = pd.read_parquet(reviewed)
    key = Path("research/validation/incident_anchors.csv")
    annotations = pd.read_csv(key, dtype={"geonames_id": "string"})
    valid = review[
        [
            "event_time_verified",
            "event_visibility_verified",
            "date_within_fy",
            "single_stranding_verified",
            "scan_readable",
        ]
    ].eq(1).all(axis=1) & review.overlap_within_38.eq(0)
    t = review[valid].merge(
        annotations, on=KEYS, how="outer", indicator=True, validate="1:1"
    )
    if len(t) != 26 or not t.pop("_merge").eq("both").all() or t.causal_eligible.any():
        raise ValueError("Incomplete review")
    t["gazetteer_id"] = "geonames:" + t.pop("geonames_id")
    gaz = OUT / "archives/geocoded/maritime_gazetteer.parquet"
    ye = fetch("incidents/YE.zip", GEO, "GeoNames CC BY 4.0")
    refs = places(gaz, ye, set(t.gazetteer_id.dropna()))
    t = t.merge(refs, how="left", on="gazetteer_id", validate="m:1")
    t["position_observed"] = False
    t["historical_exposure"] = pd.Series(None, index=t.index, dtype="boolean")
    t["source_credit"] = NOTE
    t["review_source"] = "agent_context_only"
    reports = {}
    for gap in [30, 60, 90]:
        name = f"solar_{gap}min"
        rows = []
        for r in t.itertuples():
            if pd.isna(r.reported_clock) or pd.isna(r.reference_lat):
                rows.append((None, None, "not_evaluated"))
                continue
            day = datetime.date.fromisoformat(r.printed_date_reading)
            rows.append(regimes(day, r.reference_lat, r.reported_clock, gap))
        t[[name + "_min_deg", name + "_max_deg", name]] = pd.DataFrame(
            rows, index=t.index
        )
        reports[gap] = pd.crosstab(t.explicit_stratum, t[name]).to_dict(orient="index")
    path = ROOT / "anchors.parquet"
    t.to_parquet(path, index=False, compression="zstd")
    report = dict(
        inputs={
            str(p): sha(p)
            for p in [reviewed, key, gaz, ye, Path("pipeline/incident_context.py")]
        },
        output=sha(path),
        rows=len(t),
        references=int(t.reference_lat.count()),
        source=NOTE,
        method=SOLAR,
        clock_sensitivity=reports,
        verified_positions=0,
        eligible=0,
    )
    write(ROOT / "anchors.json", report)
    print(report["references"], reports)


if __name__ == "__main__":
    build()
