"""Regression guards for the IMMA1 import, sampling support and historical interpretation."""

import gzip
import json
import tarfile
import unittest

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from pipeline.release import DEST
from pipeline.shiptracks import BASE, ROOT, coords, frame, one
from pipeline.shipweather import LIGHT, regimes, support
from pipeline.sources import sha


class ReportReader(unittest.TestCase):
    def test_imma1_core_and_auxiliary(self):
        path = BASE / "IMMA1_R3.1.0_1900-1929.tar"
        with tarfile.open(path) as t:
            raw = gzip.decompress(t.extractfile("IMMA1_R3.1.0_1900-01.gz").read())
        self.assertEqual((raw.count(b"\n"), frame(raw, 1900, 1)[0]), (31033, 16354))
        with self.assertRaises(ValueError):
            frame(raw, 1901, 1)
        with self.assertRaises(ValueError):
            frame(raw[:96], 1900, 1)
        row = next(
            line
            for line in raw.splitlines()
            if line.startswith(b"1900 1 1 400 4150   250")
        )
        self.assertEqual(row[:12], b"1900 1 1 400")
        other = row[:126] + b" 3" + row[128:]
        st = pd.DataFrame(
            dict(lat=[41.5, 42.5], lon=[2.5, 2.5], station_id=["near", "far"])
        )
        table, stats = one(row + b"\n" + other, 1900, 1, st, cKDTree(coords(st)))
        self.assertEqual(stats["records"], 2)
        self.assertEqual(stats["coordinates_and_dups_ok"], 1)
        self.assertEqual(table.station_id.tolist(), ["near"])
        self.assertEqual(int(table.utc100.iloc[0]), 400)
        self.assertAlmostEqual(table.distance_m.iloc[0], 0)

    def test_utc_visibility_and_margins(self):
        t = pd.DataFrame(
            dict(
                year=1881,
                month=3,
                day=20,
                utc100=[0, 1200, 1200, 0, 1200, 600, 0, 1200, 1200],
                lat=0.0,
                lon=[0.0, 0.0, 180.0, 180.0, 0.0, 0.0, 0.0, 0.0, 0.0],
                position_code=0,
                distance_m=[0.0] * 8 + [27200.0],
                course=[0, 1, 9, 2, 2, 2, 0, -9999, -9999],
                speed=[0, 1, 3, 2, 0, -9999, 3, -9999, 1],
                vv_qc="1",
                ww_qc="1",
                vv=[99, 98, 91, 93, 93, 99, 90, 99, 99],
                vi=[0, 0, 0, 0, 2, 0, 0, 0, 0],
                ww=[1, 2, 42, 43, 46, 0, 40, 1, 1],
            )
        )
        t.loc[7, "ww_qc"] = "4"
        s = regimes(t, 1881)
        self.assertEqual(s[LIGHT].sum().tolist(), [1, 1, 1, 1])
        self.assertEqual(int(s.moving.sum()), 2)
        self.assertEqual(int(s.stationary.sum()), 1)
        self.assertFalse(s.iloc[4].vv_valid)
        self.assertFalse(s.iloc[5].night or s.iloc[5].daylight)
        self.assertFalse(s.iloc[6].fog_code)
        self.assertFalse(s.iloc[7].ww_valid)
        self.assertFalse(s.iloc[8].inside_rounding)
        with self.assertRaises(ValueError):
            regimes(t.assign(month=2, day=29), 1881)


class ReportBundle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = DEST / "separate/shiplogs"
        cls.stats = json.loads((cls.folder / "summary.json").read_bytes())
        cls.series = pd.read_parquet(cls.folder / "series.parquet")

    def test_provenance_and_population(self):
        info = self.stats
        self.assertEqual(info["original"]["months"], 1368)
        self.assertEqual(info["original"]["records"], 18635826)
        self.assertEqual(sha(ROOT / "inventory.json"), info["inputs_sha256"])
        for arc in info["archives"].values():
            self.assertEqual(sha(BASE / arc["url"].split("/")[-1]), arc["sha256"])
        for k, expected in info["hashes"].items():
            self.assertEqual(sha(self.folder / (k + ".parquet")), expected)
        decks = pd.read_parquet(self.folder / "decks.parquet")
        for c in ("reports", "ww_valid", "vv_valid", "fog_code"):
            self.assertEqual(decks[c].sum(), info["individual"][c])
        self.assertLess(info["individual"]["reports"], info["original"]["within"])
        sensitivity = info["moving_vv_relaxed"]
        self.assertLessEqual(
            info["individual"]["moving_vv"], sensitivity["drop_id_only"]
        )
        self.assertLessEqual(sensitivity["drop_id_only"], sensitivity["all_platforms"])
        self.assertFalse(info["traffic_observed"])
        self.assertFalse(info["historical_treatment"])

    def test_no_pseudo_traffic(self):
        s = self.series
        self.assertFalse(s.duplicated(["station_id", "year"]).any())
        self.assertEqual(s.reports.sum(), self.stats["pairs"])
        self.assertTrue((s.observed_dates <= s.reports).all())
        self.assertTrue((s.months <= s.observed_dates).all())
        self.assertTrue((s.daylight + s.night <= s.reports).all())
        self.assertTrue((s.moving + s.stationary <= s.reports).all())
        self.assertTrue((s.moving_vv <= np.minimum(s.moving, s.vv_valid)).all())
        self.assertTrue((s[LIGHT].sum(axis=1) <= s.inside_rounding).all())
        self.assertTrue(
            (s[LIGHT].sum(axis=1) <= np.minimum(s.vv_valid, s.ww_valid)).all()
        )
        self.assertEqual(s.station_id.nunique(), self.stats["stations"])
        st = pd.read_parquet(DEST / "global/stations.parquet")
        self.assertTrue(
            s.station_id.isin(
                st[st.has_coordinates & st.count_default].station_id
            ).all()
        )
        self.assertEqual(support(s, st), self.stats["windows"])
        for group in ("maritime", "shom"):
            overlap = json.loads(
                (DEST / "separate" / group / "shiplog_overlap.json").read_bytes()
            )
            self.assertIsNone(overlap["estimate"])
            self.assertIsNone(overlap["historical_exposure"])
            self.assertLessEqual(
                overlap["same_calendar_day"], overlap["all_coincident_links"]
            )
            if group == "maritime":
                self.assertEqual(overlap["all_coincident_losses"], 16)


class CombinedObservability(unittest.TestCase):
    def test_time_coverage(self):
        status = json.loads((DEST / "causal_status.json").read_bytes())
        meta = json.loads((DEST / "separate/shiplogs/summary.json").read_bytes())
        for group in ("shom", "maritime"):
            entry = status["support_windows"][group]
            p = DEST / entry["path"]
            self.assertEqual(sha(p), entry["sha256"])
            self.assertEqual(
                sha(p.with_name("episode_links.parquet")), entry["source_sha256"]
            )
            self.assertEqual(meta["hashes"]["series"], entry["shiplogs_sha256"])
            t = pd.read_parquet(p)
            self.assertEqual(t.claim_id.nunique() * 4, len(t))
            self.assertFalse(t.duplicated(["claim_id", "years", "omit_pre"]).any())
            self.assertTrue(t.precise_grounding_sources.le(t.common_sources).all())
            self.assertTrue(t.joint_year_sources.le(t.common_sources).all())
            self.assertTrue(
                t.loc[
                    t.joint_year_sources.gt(0), ["joint_years_pre", "joint_years_post"]
                ]
                .gt(0)
                .all()
                .all()
            )
            self.assertTrue(
                t.common_sources.le(
                    t[["loss_records_pre", "loss_records_post"]].min(axis=1)
                ).all()
            )
            for side in ["pre", "post"]:
                self.assertTrue(
                    t["reports_years_" + side].le(t["calendar_" + side]).all()
                )
                self.assertTrue(
                    t["joint_years_" + side].le(t["reports_years_" + side]).all()
                )
                self.assertTrue(
                    t["joint_years_" + side].le(t["loss_records_" + side]).all()
                )
            for r in meta["windows"]:
                g = t[
                    t.episode.eq(r["episode"])
                    & t.years.eq(r["years"])
                    & t.omit_pre.eq(r["omit_pre"])
                ]
                self.assertEqual(len(g), r["sites"])
                for prefix, field in [
                    ("reports_years", "sampled_both"),
                    ("moving_years", "moving_both"),
                    ("vv_years", "both_vv"),
                    ("moving_vv_years", "moving_vv_both"),
                    ("four_regimes", "all_four"),
                ]:
                    self.assertEqual(
                        int(
                            (g[prefix + "_pre"].gt(0) & g[prefix + "_post"].gt(0)).sum()
                        ),
                        r[field],
                    )
