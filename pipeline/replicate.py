"""Independent stacked Poisson diagnostics on Hotham's fixed October snapshot.

With one treated site per stack, conditioning on each stack-year total gives
a binomial likelihood for its share. Donor shares are constant within stack.
This removes all year effects without materialising a dummy-variable matrix.
"""

import numpy as np
import pandas as pd
from scipy.special import expit
from scipy.spatial.distance import cdist
from .chronology import coords
from .sources import OUT, RAW, sha, write

SOURCE = RAW / "hotham"
DEST = OUT / "research_only" / "hotham"
RADIUS = 6371.0


def data():
    sites = pd.read_csv(SOURCE / "sites.csv")
    sites = sites[sites.exclude.fillna("").eq("")].reset_index(drop=True)
    y = pd.read_csv(SOURCE / "site_year_counts.csv").pivot(
        index="site", columns="year", values="mentions"
    )
    panel = y.loc[sites.site, 1750:1913].to_numpy(float)
    if not np.isfinite(panel).all() or panel.shape[1] != 164:
        raise ValueError("Incomplete risk set")
    distances = (
        2
        * RADIUS
        * np.arcsin(
            np.clip(cdist(coords(sites), coords(sites)) / (2 * 1000 * RADIUS), 0, 1)
        )
    )
    return (
        panel,
        sites.first_lit.to_numpy(),
        sites.group.eq("light").to_numpy(),
        distances,
        sites,
    )


def stacks(
    y,
    date,
    light,
    dist,
    *,
    window=20,
    lo=1750,
    hi=1913,
    shift=0,
    radius=np.inf,
    never=False,
    exclusion=0,
):
    n = len(date)
    rel = np.arange(-window, window + 1)
    treated = np.flatnonzero(light & (date >= 1760) & (date <= 1900))
    years = date[treated, None].astype(int) + shift + rel
    end = np.minimum(hi, years[:, -1])
    if shift < 0:
        end = np.minimum(end, date[treated] - 1)
    ok = (years >= lo) & (years <= end[:, None])
    use = ok[:, window - 5] & ok[:, window + 5]
    t, years, ok, end = treated[use], years[use], ok[use], end[use]
    donor = (
        (~light | ((date > end[:, None]) & (not never)))
        & (dist[t] <= radius)
        & (dist[t] >= exclusion)
    )
    donor[np.arange(len(t)), t] = False
    pos = (years - 1750).clip(0, y.shape[1] - 1)
    own = y[t[:, None], pos] * ok
    controls = np.take_along_axis(donor.astype(float) @ y, pos, axis=1) * ok
    return rel, t, own, controls, donor, pos, ok


def fit(panel, dates, light, dist, *, event=False, pre=5, quick=False, **kw):
    rel, t, a, b, donor, pos, ok = stacks(panel, dates, light, dist, **kw)
    active = (a.sum(axis=1) > 0) & (b.sum(axis=1) > 0)
    if event:
        bins = [(-20, -16), (-15, -11), (-10, -6), (0, 4), (5, 9), (10, 14), (15, 20)]
        labels = [f"{l}..{r}" for l, r in bins]
        x = np.column_stack([(rel >= l) & (rel <= r) for l, r in bins]).astype(float)
    else:
        labels = ["runup", "post"]
        x = np.column_stack([(rel < 0) & (rel >= -pre), rel >= 0]).astype(float)
    target, totals = a[active], (a + b)[active]
    alpha = np.log(target.sum(1) / b[active].sum(1))
    beta = np.zeros(len(labels))
    for iteration in range(80):
        p = expit(alpha[:, None] + x @ beta)
        residual = target - totals * p
        weights = totals * p * (1 - p)
        sums = weights.sum(1)
        means = (weights @ x) / sums[:, None]
        h = x.T @ (x * weights.sum(0)[:, None]) - means.T @ (means * sums[:, None])
        score = x.T @ residual.sum(0) - means.T @ residual.sum(1)
        update = np.linalg.solve(h, score)
        if max(np.abs(update).max(), np.abs(residual.sum(1)).max()) < 1e-9:
            break
        beta += update
        alpha += residual.sum(1) / sums - means @ update
    else:
        raise ArithmeticError("PPML did not converge")
    if quick:
        return beta
    # Profiled score projected off stack-site and stack-year intercepts.
    scores = np.zeros((len(panel), len(labels)))
    seen = set()
    observations = 0
    active_map = dict(zip(np.flatnonzero(active), range(active.sum())))
    for i, site in enumerate(t):
        donors = np.flatnonzero(donor[i])
        d = panel[donors][:, pos[i]] * ok[i]
        use = d.sum(1) > 0
        seen.update(donors[use])
        if a[i].sum() > 0:
            seen.add(site)
        observations += int(
            (use.sum() + int(a[i].sum() > 0)) * np.count_nonzero(a[i] + b[i])
        )
        if i not in active_map:
            continue
        j = active_map[i]
        offset = x - means[j]
        scores[site] += (residual[j] * (1 - p[j])) @ offset
        shares = d.sum(axis=1) / d.sum()
        scores[donors] -= (d - np.outer(shares, totals[j] * (1 - p[j]))) @ (
            offset * p[j, :, None]
        )
    if abs(scores.sum(0)).max() > 1e-6:
        raise ArithmeticError("Cluster scores do not sum to zero")
    influence = scores @ np.linalg.inv(h)
    g = len(seen)

    def errors(kernel):
        v = influence.T @ kernel @ influence * g / (g - 1)
        if np.min(np.diag(v)) < 0:
            raise ArithmeticError("Nonpositive spatial variance")
        return np.sqrt(np.diag(v))

    se = errors(np.eye(len(panel)))
    spatial = {str(r): errors(np.maximum(1 - dist / r, 0)) for r in (50, 100, 200)}
    return dict(
        n_stacks=len(t),
        informative=int(active.sum()),
        n_obs=observations,
        n_clusters=g,
        mentions=int((a + b).sum()),
        terms={
            key: dict(
                coef=float(beta[i]),
                se=float(se[i]),
                irr=float(np.exp(beta[i])),
                interval95_cluster=np.exp(
                    beta[i] + np.array([-1.96, 1.96]) * se[i]
                ).tolist(),
                se_conley_km={k: float(v[i]) for k, v in spatial.items()},
            )
            for i, key in enumerate(labels)
        },
    )


def main(reps=999):
    y, date, light, dist, sites = data()
    results = {}
    for label, options in {
        "donut": {},
        "event": {"event": True},
        "end_1890": {"hi": 1890},
        "never_only": {"never": True},
        "early_placebo": {"shift": -15},
        "within_300km": {"radius": 300},
        "exclude_50km": {"exclusion": 50},
        "pre3": {"pre": 3},
        "pre8": {"pre": 8},
        "window10": {"window": 10},
    }.items():
        result = fit(y, date, light, dist, **options)
        print(
            label,
            result["n_obs"],
            result["n_clusters"],
            [
                (k, round(r["coef"], 6), round(r["se"], 6))
                for k, r in result["terms"].items()
            ],
        )
        results[label] = result
    ref = __import__("json").loads((SOURCE / "results.json").read_bytes())["did_donut"]
    for key, r in results["donut"]["terms"].items():
        for metric in ["coef", "se"]:
            if abs(r[metric] - ref[key][metric]) > 1e-5:
                raise ArithmeticError("Replication failed")
    rng = np.random.default_rng(1729)
    # Local date randomization within fixed two-degree latitude and longitude blocks.
    ids = np.flatnonzero(light & (date >= 1760) & (date <= 1900))
    groups = sites.loc[ids].groupby([sites.lat // 2, sites.lon // 2]).groups
    blocks = [np.asarray(v) for v in groups.values() if len(v) > 1]
    observed = np.array([v["coef"] for v in results["donut"]["terms"].values()])
    boot = []
    for _ in range(reps):
        dates = date.copy()
        for block in blocks:
            dates[block] = rng.permutation(date[block])
        boot.append(fit(y, dates, light, dist, quick=True))
    results["permutation"] = {
        "seed": 1729,
        "reps": reps,
        "blocks": len(blocks),
        "mobile": sum(map(len, blocks)),
        "two_sided_p_runup_post": (
            (1 + (np.abs(boot) >= np.abs(observed)).sum(0)) / (reps + 1)
        ).tolist(),
        "quantiles_runup_post": np.quantile(boot, [0.025, 0.5, 0.975], axis=0).tolist(),
    }
    print(results["permutation"])
    write(
        DEST / "diagnostics.json",
        dict(
            doi="10.5281/zenodo.23674178",
            outcome="Wikipedia wreck mentions, not risk per voyage",
            inputs={
                f: sha(SOURCE / f)
                for f in ["site_year_counts.csv", "sites.csv", "results.json"]
            },
            results=results,
        ),
    )
    np.save(DEST / "randomization.npy", boot, allow_pickle=False)


if __name__ == "__main__":
    main()
