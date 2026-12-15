"""Synthetic identification experiments. Run separately, never in a product build."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import t as student_t

from .models import DAY, FOG, NIGHT, SIMULATION, estimate

TRUTH = {"ddd": -0.32, "shadow": -0.28, "fresnel": -0.22}
SEED = 93174
OUT = Path(__file__).resolve().parents[2] / "data/processed/designs/simulation_only"


def generate(
    design,
    seed,
    *,
    blocks=36,
    beta=None,
    runup=0.0,
    hidden=0.0,
    fog_signal=0.0,
    traffic_shift=0.45,
    scale=1.0,
    paired_trial=False,
):
    """Invented high-count balanced panels. No archive or catalogue is read."""
    if beta is None:
        beta = TRUTH[design]
    rng = np.random.default_rng(seed)
    boundary = design == "shadow"
    states = {"ddd": [NIGHT, DAY, FOG], "shadow": [NIGHT, DAY], "fresnel": [NIGHT, DAY]}[design]
    distances = np.arange(-1875, 2000, 250) if boundary else np.array([-10000, 10000])
    periods = np.r_[np.arange(-8, 0), np.arange(1, 6)]
    block, j, k, r = np.indices((blocks, len(distances), len(periods), len(states))).reshape(4, -1)
    t, d, state = periods[k], distances[j], np.array(states)[r]
    cell = block * len(distances) + j
    side = (d > 0) if boundary else ((j == 1) ^ rng.integers(2, size=blocks).astype(bool)[block])
    cohort = 1860 + 5 * (block % 3)
    event = cohort if boundary else np.where(side, cohort, cohort + 15)
    # Random intercepts at cell x regime and boundary/pair x year.
    base = rng.normal(0, 0.23, (cell.max() + 1, len(states)))[cell, r]
    year_shock = rng.normal(0, 0.13, (blocks, len(periods)))[block, k]
    rate = -4 + base + year_shock
    if design == "ddd":
        # Non-parallel site-time and regime-time shocks cancel only with all pairwise FE.
        rate += 0.11 * (state == NIGHT) * (t > 0)
        if not paired_trial:
            rate += 0.23 * side * (t > 0)
    if boundary:
        rate += 0.3 * side + 0.1 * d / 1000
        rate += (t > 0) * (0.15 * np.minimum(d, 0) - 0.08 * np.maximum(d, 0)) / 1000
    target = side & (state == NIGHT)
    post = target & (t > 0)
    rate += (beta + hidden) * post + runup * (target & (t >= -5) & (t < 0))
    rate += fog_signal * (side & (state == FOG) & (t > 0))
    exposure = scale * np.exp(6.9 + rng.normal(0, 0.13, len(t)) + traffic_shift * post)
    mean = exposure * np.exp(rate)
    # For the spatial example the signed arc length is measured along a ring
    # about a light. For matched pairs the two cells are ~20 km apart.
    radius = 20000
    north = radius * np.cos(d / radius) if boundary else 0
    east = radius * np.sin(d / radius) if boundary else d
    lat0 = 42 + 2.5 * (block // 9)
    lon0 = -15 + 0.80 * (block % 9)
    panel = pd.DataFrame(
        {
            "block": block,
            "cell": cell,
            "cohort": cohort,
            "year": cohort + t,
            "t": t,
            "state": state,
            "side": side,
            "event": event,
            "first_lit": cohort - 25 if design == "fresnel" else event,
            "distance_m": d,
            "uncertainty_m": 30,
            "radius_m": radius,
            "historical_boundary": boundary,
            "lat": lat0 + north / 111195,
            "lon": lon0 + east / (111195 * np.cos(np.radians(lat0))),
            "same_tower": True,
            "covered": True,
            "co_intervention": False,
            "exposure": exposure,
            "mean": mean,
            "y": rng.poisson(mean),
        }
    )
    panel.attrs.update(origin=SIMULATION, design=design, randomized=paired_trial and not traffic_shift)
    return panel


def paired_randomization(p, seed, draws=1999):
    """Randomly exchange sites within independent synthetic pairs under a sharp null.

    This statistic compares changes in observed rates, not PPML coefficients.
    Sharp null includes no change in exposure, so use the no-traffic-shift panel.
    """
    design = p.attrs["design"]
    if (
        design not in ("ddd", "fresnel")
        or p.attrs.get("origin") != SIMULATION
        or not p.attrs["randomized"]
    ):
        raise ValueError("Only randomized synthetic site labels can be exchanged")
    g = p.groupby(["block", "side", "state", p.t.gt(0)])[["y", "exposure"]].sum()
    rates = (g.y / g.exposure).unstack()
    diff = (rates[True] - rates[False]).unstack()
    score = diff[NIGHT] - (diff[DAY] if design == "ddd" else 0)
    by_pair = score.unstack()
    v = (by_pair[True] - by_pair[False]).to_numpy()
    flips = np.random.default_rng(seed).choice([-1, 1], size=(draws, len(v)))
    perm = (flips * v).mean(axis=1)
    return {
        "draws": draws,
        "seed": seed,
        "blocks": len(v),
        "difference_per_1000": float(1000 * v.mean()),
        "p": float((1 + (abs(perm) >= abs(v.mean())).sum()) / (draws + 1)),
    }


def diagnostics(design, seed=SEED):
    p = generate(design, seed)
    out = {"simulated_truth": TRUTH[design], "seed": seed, "rows": len(p), "checks": {}}
    checks = out["checks"]

    def run(name, panel=p, spec="post", **kwargs):
        result, names, _ = estimate(panel, design, spec, **kwargs)
        checks[name] = result.summary(names)

    run("primary")
    run("dynamic", spec="dynamic")
    run("drop_last_5_pre", spec="donut")
    run("placebo_last_2_pre_only", spec="false_date")
    run("omit_traffic", traffic=False)
    run("no_optical_effect", generate(design, seed + 1, beta=0))
    spike = generate(design, seed + 2, runup=0.50)
    run("runup_pooled", spike)
    run("runup_dynamic", spike, "dynamic")
    run("runup_drop_last_5_pre", spike, "donut")
    # Failure mode: an unobserved change starts exactly with the intervention.
    concurrent = generate(design, seed + 3, hidden=0.35)
    run("hidden_concurrent", concurrent)
    run("hidden_concurrent_dynamic", concurrent, "dynamic")
    if design == "ddd":
        run("night_vs_fog", contrast=(NIGHT, FOG))
        run("placebo_day_vs_fog", contrast=(DAY, FOG))
        fog = generate(design, seed + 4, fog_signal=-0.25)
        run("unrecorded_siren_night_vs_fog", fog, contrast=(NIGHT, FOG))
        run("unrecorded_siren_day_vs_fog", fog, contrast=(DAY, FOG))
    else:
        run("placebo_day", state=DAY)
    if design == "shadow":
        run("narrow_1000m", bandwidth_m=1000)
        run("wide_2000m", bandwidth_m=2000)
        run("false_boundary", bandwidth_m=900, cutoff_m=-1000)
    else:
        out["randomization"] = {
            key: paired_randomization(
                generate(design, seed + 5, beta=b, traffic_shift=0, paired_trial=True), seed + 6
            )
            for key, b in [("null", 0), ("alternative", TRUTH[design])]
        }
    return out


def monte_carlo(design, reps):
    records = []
    for seed in range(SEED + 100, SEED + 100 + reps):
        p = generate(design, seed)
        row = {"seed": seed}
        for label, traffic in [("primary", True), ("omit_traffic", False)]:
            result, _, _ = estimate(p, design, traffic=traffic)
            row[label] = float(result.beta[0])
            row[label + "_se75"] = float(np.sqrt(result.cov["75km"][0, 0]))
        # A zero-effect stress test. Every three adjacent blocks share a
        # post-period disturbance. Mean-one multipliers preserve the mean rate.
        null = generate(design, seed + 10000, beta=0, traffic_shift=0)
        rng = np.random.default_rng(seed + 20000)
        region = null.block.to_numpy() // 3
        common = rng.normal(-0.5 * 0.15**2, 0.15, region.max() + 1)
        impacted = null.side & null.state.eq(NIGHT) & null.t.gt(0)
        null["y"] = rng.poisson(null["mean"] * np.exp(common[region] * impacted))
        stress, _, blocks = estimate(null, design)
        row["spatial_null"] = float(stress.beta[0])
        for k, cov in stress.cov.items():
            row["spatial_se_" + k] = float(np.sqrt(cov[0, 0]))
        # Oracle comparator only: membership is known from the generator.
        scores = np.bincount(blocks // 3, weights=stress.influence[:, 0])
        groups = len(scores)
        oracle_se = np.sqrt((scores @ scores) * groups / (groups - 1))
        row["oracle_half_width"] = float(oracle_se * student_t.ppf(0.975, groups - 1))
        records.append(row)
    values = pd.DataFrame(records)
    summary = {}
    for label in ["primary", "omit_traffic"]:
        error = values[label] - TRUTH[design]
        summary[label] = {
            "n": len(error),
            "mean": float(values[label].mean()),
            "bias": float(error.mean()),
            "rmse": float(np.sqrt((error**2).mean())),
            "mc_se_mean": float(error.sem()),
            "coverage95_conley75": float((error.abs() <= 1.96 * values[label + "_se75"]).mean()),
        }
    summary["spatial_null"] = {
        "mean": float(values.spatial_null.mean()),
        "sd": float(values.spatial_null.std()),
        "oracle_regions": groups,
        "oracle_t_coverage95": float((values.spatial_null.abs() <= values.oracle_half_width).mean()),
        "coverage95": {
            k: float((values.spatial_null.abs() <= 1.96 * values["spatial_se_" + k]).mean())
            for k in stress.cov
        },
    }
    return {"summary": summary, "draws": records}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reps", type=int, default=100)
    args = parser.parse_args()
    if args.reps < 2:
        parser.error("At least two independent draws are required")
    report = {
        "origin": SIMULATION,
        "publishable": False,
        "historical_data_used": False,
        "shocks_log_scale": {"traffic": 0.45, "runup": 0.5, "concurrent": 0.35, "siren": -0.25},
        "designs": {},
    }
    for design in TRUTH:
        item = diagnostics(design)
        item["monte_carlo"] = monte_carlo(design, args.reps)
        report["designs"][design] = item
        print(design, item["monte_carlo"]["summary"], flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "synthetic_diagnostics.json").write_text(
        json.dumps(report, allow_nan=False, indent=2, sort_keys=True) + "\n"
    )


if __name__ == "__main__":
    main()
