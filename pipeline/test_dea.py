"""Regression checks of matched dates, censoring, registration and the independent rank calculation."""

import json
import unittest
import numpy as np
import pandas as pd
from scipy.stats import theilslopes
from sklearn.metrics import roc_auc_score
from .dea import ROOT, YEARS, compare, observation, auc, RADII
from .dea_fetch import anchors


class ReferenceTests(unittest.TestCase):
    def test_equal_calendar(self):
        s2 = 100 - 2 * (YEARS - 2017)
        base = np.array([2025 - YEARS] * 3, dtype=float)
        base[0, 1:3] = np.nan
        base[1, 1] = np.nan
        base[2, 4] = np.nan
        base[1, 4] = np.nan
        data = compare(s2, base)
        self.assertEqual(data["n_years"], 7)
        self.assertEqual(data["sentinel_sen"], -2)
        self.assertEqual(data["landsat_sen"], -1)
        self.assertEqual(data["sentinel_shift"], -12)
        self.assertEqual(data["landsat_shift"], -6)
        self.assertNotIn(2018, data["years"])
        base[:, 0] = np.nan
        self.assertIsNone(compare(s2, base))

    def test_missing_end(self):
        base = np.array([2025 - YEARS] * 3, dtype=float)
        base[:, -2:] = np.nan
        self.assertIsNone(compare(np.arange(9), base))
        with self.assertRaises(ValueError):
            compare(np.arange(9), base[:2])

    def test_outlier_status(self):
        fields = dict(
            uid="a",
            id_primary="WA12",
            certainty="good",
            outl_time="2018 2021",
            rate_time=-1,
        )
        fields.update({f"dist_{y}": 2025 - int(y) for y in YEARS})
        feat = dict(
            properties=fields,
            geometry=dict(type="MultiPoint", coordinates=[[115, -30]]),
        )
        self.assertEqual(
            observation(feat, (115, -30))["offsets_m"],
            [8, None, 6, 5, None, 3, 2, 1, 0],
        )
        self.assertIsNone(observation(feat, (115, -30.006)))
        with self.assertRaises(ValueError):
            observation(feat, (-30, 115))
        fields["dist_2025"] = 2
        with self.assertRaises(ValueError):
            observation(feat, (115, -30))

    def test_orientation_and_ties(self):
        self.assertEqual(
            auc(np.array([1, 1, 2, np.nan]), np.array([1, -1, -2, 0])), 0.75
        )
        self.assertIsNone(auc(np.array([2, 3]), np.array([1, 0])))


class ObservedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = pd.read_parquet(ROOT / "sites.parquet")
        cls.p = pd.read_parquet(ROOT / "points.parquet")
        cls.r = json.loads((ROOT / "report.json").read_bytes())

    def test_complete_frame(self):
        s, _ = anchors()
        self.assertFalse(self.t.duplicated(["site_id", "radius_m"]).any())
        self.assertEqual(set(self.t.radius_m), set(RADII))
        for _, x in self.t.groupby("radius_m"):
            self.assertEqual(set(x.site_id), set(s.index))
            self.assertEqual(x.review_count.count(), 95)
            self.assertFalse(x[x.status.ne("paired")].sentinel_sen.notna().any())
        self.assertFalse(self.p.duplicated(["site_id", "uid"]).any())
        self.assertTrue(self.p.quality.eq("good").all())
        self.assertFalse(self.r["calibrated"])

    def test_independent_estimates(self):
        d = self.t[self.t.status.eq("paired")]
        for r in d.itertuples():
            support = self.p[self.p.site_id.eq(r.site_id)]
            self.assertEqual(len(support), 3)
            self.assertTrue(support.distance_m.max() <= r.radius_m)
            self.assertEqual(len(r.years), r.n_years)
            for col, ref in [
                (r.sentinel_m, r.sentinel_sen),
                (r.landsat_offset_m, r.landsat_sen),
            ]:
                self.assertAlmostEqual(theilslopes(col, r.years).slope, ref)
        for radius, x in d.dropna(subset=["review_count"]).groupby("radius_m"):
            value = self.r["tests"][str(radius)]["all"]["auc"]
            y = x.landsat_sen.lt(0)
            if y.nunique() == 2:
                self.assertAlmostEqual(value, roc_auc_score(y, x.review_count))
            else:
                self.assertIsNone(value)

    def test_position_sensitivity(self):
        alt = pd.read_parquet(ROOT / "origins.parquet")
        self.assertFalse(alt.duplicated(["site_id", "aid_id"]).any())
        self.assertEqual(len(alt), self.r["posthoc"]["alternative_origins"])
        for row in alt.itertuples():
            self.assertEqual(len(row.statuses), len(YEARS))
            if not row.alternative_ok:
                self.assertTrue(
                    pd.isna(row.alternative_sen) and pd.isna(row.alternative_shift)
                )
                continue
            valid = np.asarray(row.statuses) == "land"
            x = YEARS[valid]
            y = np.asarray(row.alternative_m, dtype=float)[valid]
            self.assertGreaterEqual(len(x), 7)
            self.assertAlmostEqual(row.alternative_sen, theilslopes(y, x).slope)
            self.assertAlmostEqual(
                row.alternative_shift, np.median(y[x >= 2023]) - np.median(y[x <= 2019])
            )
        self.assertEqual(
            self.r["posthoc"]["alternative_valid"], alt.alternative_ok.sum()
        )

    def test_flag_calendar(self):
        paired = self.t[self.t.status.eq("paired") & self.t.radius_m.eq(250)].set_index(
            "site_id"
        )
        flags = self.r["posthoc"]["flags"]
        self.assertEqual(
            set(flags), set(paired[paired.approach_flag.fillna(False)].index)
        )
        for k, test in flags.items():
            row = paired.loc[k]
            years = np.asarray(row.years)
            if len(years) == 9:
                self.assertEqual(
                    {item["omit"] for item in test["omit_year"]}, set(years)
                )
            for item in test["omit_year"]:
                keep = years != item["omit"]
                self.assertAlmostEqual(
                    item["landsat_sen"],
                    theilslopes(row.landsat_offset_m[keep], years[keep]).slope,
                )
                self.assertAlmostEqual(
                    item["sentinel_sen"],
                    theilslopes(row.sentinel_m[keep], years[keep]).slope,
                )

    def test_spatial_reuse(self):
        paired = self.t[self.t.status.eq("paired") & self.t.radius_m.eq(250)].set_index(
            "site_id"
        )
        used = self.p[self.p.site_id.isin(paired.index)]
        distinct = used.groupby("uid").site_id.nunique()
        drop = set(used[used.uid.isin(distinct[distinct.gt(1)].index)].site_id)
        self.assertEqual(
            self.r["posthoc"]["no_shared_point"]["n"], len(paired) - len(drop)
        )
        self.assertEqual(len(distinct), self.r["tests"]["250"]["distinct_uids"])
