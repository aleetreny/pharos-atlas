"""Small CPU PPML reference implementation for identification experiments.

Alternating weighted projections, no regularisation, no silent row drops.
Spatial scores are summed across all dates at the same geographic location.
"""

from dataclasses import dataclass

import numpy as np
from scipy.stats import chi2


def _within(matrix, w, groups):
    residual = matrix.copy()
    denominators = [np.bincount(g, w) for g in groups]
    for _ in range(500):
        delta = 0.0
        for g, den in zip(groups, denominators):
            # One vector per column. All codes are contiguous and observed.
            means = np.column_stack([np.bincount(g, w * v) for v in residual.T]) / den[:, None]
            delta = max(delta, np.abs(means).max())
            residual -= means[g]
        if delta <= 1e-11:
            return residual
    raise ArithmeticError("Fixed effect projection failed to converge")


def distance_km(latlon):
    lat, lon = np.radians(latlon).T
    dlat, dlon = (v[:, None] - v for v in (lat, lon))
    a = np.sin(dlat / 2) ** 2 + np.outer(np.cos(lat), np.cos(lat)) * np.sin(dlon / 2) ** 2
    return 2 * 6371.0088 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def conley(influence, latlon, radii):
    """No time truncation. Finite sample multiplier counts distinct locations."""
    locations, ids = np.unique(latlon, return_inverse=True, axis=0)
    n = len(locations)
    if n < 2:
        raise ValueError("Need multiple independent locations")
    grouped = np.zeros((n, influence.shape[1]))
    np.add.at(grouped, ids.ravel(), influence)
    distances = distance_km(locations)
    cov = {}
    for radius in [None, *radii]:
        if radius is not None and not (0 < radius < np.inf):
            raise ValueError("Invalid Conley radius")
        kernel = np.eye(n) if radius is None else np.maximum(1 - distances / radius, 0)
        v = (grouped.T @ kernel @ grouped) * n / (n - 1)
        v = (v + v.T) / 2
        if not np.isfinite(v).all() or np.linalg.eigvalsh(v).min() < -1e-12:
            raise ArithmeticError("Indefinite spatial sandwich")
        cov["location" if radius is None else f"{radius:g}km"] = v
    return n, cov


@dataclass
class Fit:
    beta: np.ndarray
    cov: dict
    n: int
    locations: int
    iterations: int
    max_score: float
    mu: np.ndarray
    influence: np.ndarray

    def summary(self, names):
        terms = {}
        for i, name in enumerate(names):
            b = self.beta[i]
            se = {k: float(np.sqrt(max(0, v[i, i]))) for k, v in self.cov.items()}
            terms[name] = {"log_rate_ratio": float(b), "se": se}
        leads = [i for i, name in enumerate(names) if name.startswith("lead")]
        tests = {}
        if leads:
            for k, v in self.cov.items():
                small = v[np.ix_(leads, leads)]
                if np.linalg.matrix_rank(small) < len(leads) or np.linalg.cond(small) > 1e10:
                    raise ArithmeticError("Singular pre-trend test")
                q = self.beta[leads]
                stat = float(q @ np.linalg.solve(small, q))
                tests[k] = {"wald": stat, "df": len(leads), "p": float(chi2.sf(stat, len(leads)))}
        return {
            "n": self.n,
            "locations": self.locations,
            "iterations": self.iterations,
            "max_abs_score": self.max_score,
            "terms": terms,
            "pretrend_tests": tests,
        }


def fit(y, exposure, x, fe, latlon, weights=None, radii=(25, 75, 150)):
    """Maximise sum w*(y*eta-exp(eta)), eta=log(exposure)+FE+Xb.

    A zero count is a valid observation. An all-zero FE level has no finite
    intercept. Abort such samples so the caller must report the loss of support.
    """
    y, exposure, x, latlon = [np.asarray(v, dtype=float) for v in (y, exposure, x, latlon)]
    n = y.size
    w = np.ones(n) if weights is None else np.asarray(weights, dtype=float)
    if (
        not n
        or any(v.shape != (n,) for v in (y, exposure, w))
        or x.ndim != 2
        or x.shape[0] != n
        or x.shape[1] == 0
        or latlon.shape != (n, 2)
        or not fe
        or not all(np.isfinite(v).all() for v in (y, exposure, x, w, latlon))
        or (np.abs(latlon) > [90, 180]).any()
        or (y < 0).any()
        or (exposure <= 0).any()
        or (w <= 0).any()
    ):
        raise ValueError("Missing or invalid outcome, design, position, exposure or kernel")
    groups = []
    for codes in fe:
        codes = np.asarray(codes)
        if codes.shape != (n,) or not np.isfinite(codes).all():
            raise ValueError("Missing fixed effect")
        g = np.unique(codes, return_inverse=True)[1]
        if (np.bincount(g, y) == 0).any():
            raise ValueError("Separated all-zero fixed effect")
        groups.append(g)
    beta = np.zeros(x.shape[1])
    eta = np.log(exposure) + np.log((w @ y) / (w @ exposure))
    for iteration in range(1, 61):
        if not np.isfinite(eta).all() or np.abs(eta).max() > 45:
            raise ArithmeticError("Check separation and outcome scale")
        mu = np.exp(eta)
        info = w * mu
        z = y / mu - 1
        residual = _within(np.column_stack((x, z)), info, groups)
        xr, zr = residual[:, :-1], residual[:, -1]
        bread = xr.T @ (info[:, None] * xr)
        if np.linalg.cond(bread) > 1e10 or np.linalg.eigvalsh(bread).min() < 1e-10:
            raise ValueError("Absorbed term or inadequate within-cell variation")
        step = np.linalg.solve(bread, xr.T @ (info * zr))
        # WLS fitted increment, including all nuisance fixed effects.
        delta = z - zr + xr @ step
        error = w * (y - mu)
        score = max(np.abs(x.T @ error).max(), max(np.abs(np.bincount(g, error)).max() for g in groups))
        if np.abs(delta).max() < 1e-8 and np.abs(step).max() < 1e-8 and score < 1e-6:
            break
        for power in range(25):
            scale = 0.5**power
            change = scale * delta
            if change.max() < 40 and w @ (y * change - mu * np.expm1(change)) >= -1e-10:
                eta += change
                beta += scale * step
                break
        else:
            raise ArithmeticError("No increasing PPML step")
    else:
        raise ArithmeticError("No finite PPML solution found")
    # Analytic spatial weights enter the score once and hence the meat twice.
    influence = np.linalg.solve(bread, xr.T).T * error[:, None]
    locations, cov = conley(influence, latlon, radii)
    return Fit(beta, cov, n, locations, iteration, float(score), mu, influence)
