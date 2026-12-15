"""Assemble risk sets only from audited exposures, assignments and unique events.

Requires a frozen review bundle. Checks integrity, not whether the reviews were correct.
Nothing in this adapter sets a publication flag or writes fitted coefficients.
"""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

HISTORY = "audited_risk_set"
KEY = ["cell", "year", "state"]
COMMON = {
    "coverage",
    "traffic",
    "geolocation",
    "source_totals",
    "dates",
    "deduplication",
    "regime",
    "assignment",
    "co_interventions",
}
EXTRA = {
    "ddd": {"daymark", "fog_signal"},
    "shadow": {
        "historic_sectors",
        "historic_terrain",
        "route_balance",
        "depth_balance",
    },
    "fresnel": {"same_tower", "exogenous_timing"},
}
FILES = {"exposure", "cells", "events", "review"}


def signature(frame):
    h = hashlib.sha256()
    h.update(str(list(frame.dtypes.items())).encode())
    h.update(pd.util.hash_pandas_object(frame, index=True).to_numpy().tobytes())
    return h.hexdigest()


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def assemble(base, design):
    path = Path(base)
    meta = json.loads((path / "audit.json").read_bytes())
    if (
        set(meta["tables"]) != FILES
        or meta["design"] != design
        or meta["origin"] != HISTORY
    ):
        raise ValueError("Missing evidence or mismatched design")
    tables = {}
    for name, value in meta["tables"].items():
        src = path / (name + ".parquet")
        if digest(src) != value:
            raise ValueError("Changed input " + name)
        tables[name] = pd.read_parquet(src)
    proof = {}
    for name, value in meta["sources"].items():
        source = (path / name).resolve()
        if not source.is_relative_to(path.resolve()) or digest(source) != value:
            raise ValueError("Changed source evidence")
        proof[value] = name
    if not proof:
        raise ValueError("Missing primary evidence")
    c, x, e, r = [tables[k] for k in ("cells", "exposure", "events", "review")]
    for name, df in tables.items():
        if (
            df.isna().any().any()
            or df.empty
            or not df.evidence_sha256.isin(proof).all()
        ):
            raise ValueError("Incomplete evidence " + name)
        if not df.locator.astype(str).str.strip().ne("").all():
            raise ValueError("Missing evidence locator")
    if (
        not pd.api.types.is_bool_dtype(r.passed)
        or not r.passed.all()
        or not r.reviewer.str.strip().ne("").all()
    ):
        raise ValueError("Failed or anonymous review")
    for col in ("side", "same_tower", "co_intervention", "historical_boundary"):
        if not pd.api.types.is_bool_dtype(c[col]):
            raise ValueError(col)
    if set(c.block) != set(r.block) or any(
        not (COMMON | EXTRA[design]) <= set(group.check)
        for _, group in r.groupby("block")
    ):
        raise ValueError("Incomplete block review")
    if (
        not c.lat.between(-90, 90).all()
        or not c.lon.between(-180, 180).all()
        or c.cell.duplicated().any()
    ):
        raise ValueError("Cell geometry")
    if (
        x.duplicated(KEY).any()
        or not pd.api.types.is_bool_dtype(x.covered)
        or not x.covered.all()
        or set(c.cell) != set(x.cell)
    ):
        raise ValueError("No observations for all cells")
    if not (np.isfinite(x.exposure) & x.exposure.gt(0)).all():
        raise ValueError("Need measured traffic")
    if (
        e.event_id.duplicated().any()
        or not e.event_id.astype(str).str.strip().ne("").all()
    ):
        raise ValueError("Duplicate or missing casualty")
    counts = e.groupby(KEY).size().rename("y").reset_index()
    merged = x[KEY + ["exposure", "covered"]].merge(
        counts, how="outer", validate="1:1", on=KEY, indicator=True
    )
    if merged._merge.eq("right_only").any():
        raise ValueError("Casualty outside exposure universe")
    # Zeros are only admissible within the independently enumerated, covered frame.
    merged["y"] = merged.y.fillna(0).astype("int64")
    cols = "cell block lat lon side distance_m radius_m uncertainty_m historical_boundary event first_lit cohort same_tower co_intervention".split()
    p = merged.drop(columns="_merge").merge(c[cols], on="cell", validate="m:1")
    p["t"] = p.year - p.cohort
    if (
        not set(p.t) == set(range(-8, 0)) | set(range(1, 6))
        or p.groupby(["cell", "state"]).year.nunique().min() != 13
    ):
        raise ValueError("Incomplete time axis")
    expected = {"clear_day", "clear_night"} | (
        {"dense_fog_night"} if design == "ddd" else set()
    )
    if any(set(s.state) != expected for _, s in p.groupby("cell")):
        raise ValueError("Incomplete weather regimes")
    if not all(
        pd.api.types.is_integer_dtype(p[k])
        for k in ("event", "cohort", "first_lit", "year")
    ):
        raise ValueError("Year precision")
    p.attrs = dict(
        origin=HISTORY,
        design=design,
        signature=signature(p),
        manifest=digest(path / "audit.json"),
    )
    return p
