"""Design matrices for balanced, non-overlapping matched blocks.

Simulations and independently documented risk sets are disjoint inputs.
The analytical interface has no automatic publication path.
"""

import numpy as np

from .ppml import fit
from .historical import HISTORY, signature

SIMULATION = "synthetic_only"
NIGHT, DAY, FOG = "clear_night", "clear_day", "dense_fog_night"
SPECS = ("post", "dynamic", "donut", "false_date")


def _check(p, design):
    if (
        p.attrs.get("origin") not in (HISTORY, SIMULATION)
        or p.attrs.get("design") != design
    ):
        raise PermissionError("Missing provenance or incorrect design")
    if p.attrs["origin"] == HISTORY and (
        not p.attrs.get("manifest") or p.attrs.get("signature") != signature(p)
    ):
        raise PermissionError("Changed or undocumented risk set")
    if (
        p.empty
        or p.isna().any().any()
        or p.duplicated(["cell", "year", "state"]).any()
        or (p.year - p.cohort != p.t).any()
        or (p.t == 0).any()
    ):
        raise ValueError("Incomplete, duplicate or mistimed panel")
    if not (p.covered & ~p.co_intervention).all():
        raise ValueError("Coverage or competing intervention")
    if p.groupby("block").cohort.nunique().max() != 1:
        raise ValueError("Each matched block must share an index date")
    cells = p.groupby("cell")
    if (
        cells[["block", "lat", "lon", "side", "distance_m", "event", "first_lit"]]
        .nunique()
        .max()
        .max()
        != 1
    ):
        raise ValueError("Changing assignment, geography or dates within a cell")
    if design == "fresnel":
        if (p.first_lit >= p.cohort + p.t.min()).any() or not p.same_tower.all():
            raise ValueError("Requires a pre-existing light and unchanged tower")
    elif (p.first_lit != p.event).any():
        raise ValueError("Use first lighting, never construction date")
    if design == "shadow":
        if (
            (p.event != p.cohort).any()
            or not p.historical_boundary.all()
            or (p.side != (p.distance_m > 0)).any()
            or (p.distance_m.abs() <= p.uncertainty_m).any()
            or (p.uncertainty_m < 0).any()
        ):
            raise ValueError("Uncertain side, epoch or boundary")
        if p.groupby("block").radius_m.nunique().max() != 1:
            raise ValueError("Unequal radial distance within boundary")
    elif (
        (p.side & p.event.ne(p.cohort)) | (~p.side & p.event.le(p.cohort + p.t.max()))
    ).any():
        raise ValueError("Control already exposed or invalid treatment date")
    if (
        not p.side.isin([True, False]).all()
        or not p.state.isin([NIGHT, DAY, FOG]).all()
    ):
        raise ValueError("Invalid state or assignment")


def estimate(
    panel,
    design,
    spec="post",
    *,
    contrast=(NIGHT, DAY),
    state=NIGHT,
    bandwidth_m=1500,
    cutoff_m=0,
    traffic=True,
):
    """DDD, local change in discontinuity or a matched conversion event study."""
    if design not in ("ddd", "shadow", "fresnel") or spec not in SPECS:
        raise ValueError("Unsupported design or comparison")
    _check(panel, design)
    if panel.attrs["origin"] == HISTORY and not traffic:
        raise ValueError("Traffic required for historical panels")
    states = contrast if design == "ddd" else (state,)
    if len(set(states)) != (2 if design == "ddd" else 1) or not set(states).issubset(
        set(panel.state)
    ):
        raise ValueError("Missing comparison regime")
    periods = [-8, -7, -6] if spec == "donut" else list(range(-8, 0))
    if spec != "false_date":
        periods += list(range(1, 6))
    p = panel.loc[panel.t.isin(periods) & panel.state.isin(states)].copy()
    if p.cell.nunique() != panel.cell.nunique() or len(p) != p.cell.nunique() * len(
        states
    ) * len(periods):
        raise ValueError(
            "Each cell needs observed zeros and exposures on the entire grid"
        )

    weights = None
    if design == "shadow":
        if not (np.isfinite([cutoff_m, bandwidth_m]).all() and bandwidth_m > 0):
            raise ValueError("Invalid local window")
        if cutoff_m and abs(cutoff_m) < bandwidth_m:
            raise ValueError("A false boundary cannot cross the real cutoff")
        p["u"] = (p.distance_m - cutoff_m) / bandwidth_m
        p = p.loc[p.u.abs() < 1].copy()
        p["side"] = p.u.gt(0)
        if p.empty or ((p.distance_m - cutoff_m).abs() <= p.uncertainty_m).any():
            raise ValueError("Unresolved running variable")
        weights = 1 - p.u.abs().to_numpy()
    counts = (
        p.drop_duplicates("cell")
        .groupby(["block", "side"])
        .distance_m.agg(["size", "nunique"])
    )
    if len(counts) != 2 * panel.block.nunique() or (
        (counts["nunique"] < 2).any()
        if design == "shadow"
        else (counts["size"] != 1).any()
    ):
        raise ValueError("Missing comparison or too few distinct distances per side")

    # All nuisance effects are specific to each stack. No already-treated controls.
    def group(*keys):
        return p.groupby(list(keys), sort=False).ngroup().to_numpy()

    target = p.side.to_numpy(dtype=float)
    if design == "ddd":
        fe = [
            group("cell", "state"),
            group("block", "year", "state"),
            group("cell", "year"),
        ]
        target *= p.state.eq(contrast[0]).to_numpy()
    else:
        fe = [group("cell"), group("block", "year")]
    t = p.t.to_numpy()
    if spec == "dynamic":
        windows = {
            "lead_5_3": (-5 <= t) & (t <= -3),
            "lead_2_1": (-2 <= t) & (t < 0),
            "post_1_2": (0 < t) & (t <= 2),
            "post_3_5": t >= 3,
        }
    elif spec == "false_date":
        windows = {"placebo": t >= -2}
    else:
        windows = {"post": t > 0}

    terms = {label: target * active for label, active in windows.items()}
    if design == "shadow":
        # Cell FE absorb the baseline jump, slope, bathymetry and all other
        # time-invariant geography. Allow slopes to change separately by side.
        u = p.u.to_numpy()
        for label, active in windows.items():
            terms["left_" + label] = np.minimum(u, 0) * active
            terms["right_" + label] = np.maximum(u, 0) * active

    result = fit(
        p["y"],
        p.exposure if traffic else np.ones(len(p)),
        np.column_stack(list(terms.values())),
        fe,
        p[["lat", "lon"]],
        weights,
    )
    return result, list(terms), p.block.to_numpy()
