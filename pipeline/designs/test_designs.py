"""Numerical checks with invented data. Historical integration test if present."""

import json
import unittest

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from .audit import DATA, OUT, ROOT, gate, sha
from .models import DAY, FOG, NIGHT, estimate
from .ppml import conley, distance_km, fit
from .simulate import TRUTH, generate, paired_randomization


class NumericalTests(unittest.TestCase):
    def test_dense_reference(self):
        # Independent full-dummy likelihood and unrestricted sandwich including
        # both sets of nuisance coefficients. Unequal exposure and kernel weights.
        rng = np.random.default_rng(5477)
        i, j, _ = np.indices((8, 5, 2)).reshape(3, -1)
        x = rng.normal(size=(len(i), 2))
        full = np.column_stack((x, np.eye(8)[i], np.eye(5)[j, 1:]))
        offset = rng.uniform(-0.3, 0.7, len(i))
        w = rng.uniform(0.2, 1.5, len(i))
        y = rng.poisson(np.exp(offset + 1.2 + x @ [-0.25, 0.1]))
        y[0] = 0
        xy = np.column_stack((i + 10, i))
        result = fit(y, np.exp(offset), x, [i, j], xy, w)

        def obj(b):
            eta = full @ b + offset
            return w @ (np.exp(eta) - y * eta), full.T @ (w * (np.exp(eta) - y))

        sol = minimize(obj, np.zeros(full.shape[1]), jac=True, method="BFGS", options={"gtol": 1e-8})
        self.assertLess(np.max(abs(sol.jac)), 1e-5)
        mu = np.exp(full @ sol.x + offset)
        bread = full.T @ ((mu * w)[:, None] * full)
        influence = np.linalg.solve(bread, full.T).T * (w * (y - mu))[:, None]
        cluster = np.vstack([influence[i == g, :2].sum(axis=0) for g in range(8)])
        np.testing.assert_allclose(result.beta, sol.x[:2], atol=1e-6)
        np.testing.assert_allclose(result.mu, mu, atol=1e-5)
        np.testing.assert_allclose(result.influence, influence[:, :2], atol=1e-6)
        np.testing.assert_allclose(result.cov["location"], cluster.T @ cluster * 8 / 7, atol=1e-7)

    def test_conley_across_dateline_and_periods(self):
        xy = np.array([[0, 179.9], [0, 179.9], [0, -179.9]])
        distances = distance_km(xy)
        expected = 6371.0088 * np.pi / 900
        self.assertAlmostEqual(distances[0, 2], expected, places=9)
        n, cov = conley(np.array([[1.0], [2.0], [-3.0]]), xy, [10, 50])
        self.assertEqual(n, 2)
        self.assertAlmostEqual(cov["10km"][0, 0], 36)
        self.assertAlmostEqual(cov["50km"][0, 0], 36 * expected / 50)

    def test_separation_and_collinearity(self):
        x = np.array([[1], [0], [0], [1]])
        coords = np.array([[0, 0], [1, 1]] * 2)
        for y, z in [([0, 0, 1, 1], x), ([1] * 4, np.ones_like(x)), ([1] * 4, np.c_[x, x])]:
            with self.assertRaises(ValueError):
                fit(y, np.ones(4), z, [[0, 0, 1, 1]], coords)
        with self.assertRaisesRegex((ArithmeticError, ValueError), "separation|inadequate|finite PPML"):
            fit([1, 0, 0, 1], np.ones(4), x, [[0, 0, 1, 1]], coords)


class DesignTests(unittest.TestCase):
    def mean_panel(self, design, **kwargs):
        p = generate(design, 371, blocks=5, **kwargs)
        p["y"] = p["mean"]
        return p

    def test_dynamic_and_false_date(self):
        for d, beta in TRUTH.items():
            p = self.mean_panel(d)
            r, _, _ = estimate(p, d, "dynamic")
            np.testing.assert_allclose(r.beta[:4], [0, 0, beta, beta], atol=1e-7)
            self.assertAlmostEqual(estimate(p, d, "false_date")[0].beta[0], 0)
            self.assertAlmostEqual(estimate(p, d)[0].beta[0], beta)
            # A traffic-only jump passes the lead tests and biases counts.
            p["exposure"] = 1.0
            p["y"] = 20 * np.exp(0.45 * (p.side & p.t.gt(0) & p.state.eq(NIGHT)))
            self.assertAlmostEqual(estimate(p, d)[0].beta[0], 0.45)

    def test_regression_to_mean_and_unobserved_change(self):
        for d, beta in TRUTH.items():
            p = self.mean_panel(d, runup=0.5)
            self.assertLess(estimate(p, d)[0].beta[0], beta - 0.15)
            self.assertAlmostEqual(estimate(p, d, "donut")[0].beta[0], beta)
            r, _, _ = estimate(self.mean_panel(d, hidden=0.35), d, "dynamic")
            np.testing.assert_allclose(r.beta[:4], [0, 0, beta + 0.35, beta + 0.35], atol=1e-7)

    def test_mechanism_and_shadow(self):
        p = self.mean_panel("ddd", fog_signal=-0.25)
        for contrast, expected in [((NIGHT, FOG), -0.07), ((DAY, FOG), 0.25), ((NIGHT, DAY), -0.32)]:
            self.assertAlmostEqual(estimate(p, "ddd", contrast=contrast)[0].beta[0], expected)
        p = self.mean_panel("shadow")
        for width in (1000, 1500, 2000):
            r, _, _ = estimate(p, "shadow", bandwidth_m=width)
            np.testing.assert_allclose(
                r.beta, [-0.28, 0.15 * width / 1000, -0.08 * width / 1000], atol=1e-7
            )
        r, _, _ = estimate(p, "shadow", bandwidth_m=900, cutoff_m=-1000)
        self.assertAlmostEqual(r.beta[0], 0)

    def test_support_and_provenance(self):
        p = generate("ddd", 548, blocks=4)
        for invalid in [
            p.iloc[1:],
            pd.concat([p, p]),
            p.assign(exposure=0),
            p.assign(covered=False),
            p.assign(co_intervention=True),
            p.assign(first_lit=p.cohort),
            p.assign(event=p.cohort, first_lit=p.cohort),
        ]:
            with self.assertRaises(ValueError):
                estimate(invalid, "ddd")
        with self.assertRaises(ValueError):
            paired_randomization(p, 1)
        p.attrs.clear()
        with self.assertRaises(PermissionError):
            estimate(p, "ddd")
        r = generate("shadow", 13, blocks=3)
        for invalid in [
            r.assign(historical_boundary=False),
            r.assign(uncertainty_m=200),
            r.assign(radius_m=20000 + r.distance_m),
        ]:
            with self.assertRaises(ValueError):
                estimate(invalid, "shadow")
        for invalid in [{"bandwidth_m": 250}, {"cutoff_m": 500}]:
            with self.assertRaises(ValueError):
                estimate(r, "shadow", **invalid)
        p = generate("fresnel", 48, blocks=5)
        for invalid in [p.assign(first_lit=p.cohort), p.assign(same_tower=False)]:
            with self.assertRaises(ValueError):
                estimate(invalid, "fresnel")

    def test_block_publication(self):
        for item in gate().values():
            self.assertEqual(item["status"], "blocked")
            self.assertIsNone(item["estimate"])
            self.assertTrue(item["blockers"])

    @unittest.skipUnless(
        (DATA / "archives/geocoded/casualties_geocoded.parquet").exists(),
        "Historical inputs unavailable",
    )
    def test_snapshot(self):
        report = json.loads((OUT / "eligibility.json").read_text())
        self.assertFalse(report["publishable"])
        self.assertEqual(report["designs"], gate())
        self.assertNotIn("log_rate_ratio", json.dumps(report))
        for base, section in [(ROOT, "inputs_sha256"), (OUT, "outputs_sha256")]:
            for name, digest in report[section].items():
                self.assertEqual(sha(base / name), digest, name)
        flags = pd.read_parquet(OUT / "row_screens.parquet")
        rows = report["casualty_rows"]["all_rows"]
        self.assertEqual(rows["rows"], len(flags))
        for name, count in rows["counts"].items():
            self.assertEqual(count, flags[name].sum(), name)
        self.assertEqual(
            rows["counts"]["us_outside_fiscal"],
            sum(v["outside_fiscal"] for v in report["uslss_covers"].values()),
        )


if __name__ == "__main__":
    unittest.main()
