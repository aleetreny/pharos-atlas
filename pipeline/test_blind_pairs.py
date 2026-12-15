"""Disjoint sampling, vetoes, denominators and exact reproduction of the second visual test."""

import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import precision_recall_fscore_support

from .blind_pairs import (
    DEST,
    FREEZE,
    REVIEW,
    FRAME,
    template,
    sample,
    verify_packets,
    readings,
)
from .blind_score import evaluate, measures, gated, inputs
from .sources import sha, OUT


class MethodTests(unittest.TestCase):
    def test_templates(self):
        self.assertEqual(template("Red  tower, 38.\n12"), template("RED tower; 12."))
        self.assertNotEqual(
            template("Red tower, white lantern"), template("White tower, red lantern")
        )

    def test_denominators(self):
        pred = pd.Series(["red", "red", "unknown", "green", "unknown"])
        gold = pd.Series(["red", "unknown", "gray", "yellow", "unknown"])
        a = measures(gold, pred)
        self.assertEqual(
            (a["called"], a["evidence"], a["tp"], a["unsubstantiated"]), (3, 3, 1, 1)
        )
        self.assertAlmostEqual(a["f1"], 1 / 3)
        abstain = pd.Series(["unknown"])
        self.assertIsNone(measures(abstain, abstain)["f1"])
        self.assertIsNone(measures(abstain, pred[:1])["recall"])
        self.assertIsNone(measures(pred[:1], abstain)["precision"])
        with self.assertRaises(ValueError):
            measures(gold, pred[::-1])

    def test_margin(self):
        p = pd.DataFrame(dict(material=["wood", "metal", "stone", "unknown"]))
        m = pd.DataFrame(dict(material=[1.999, 2, np.nan, 5]))
        self.assertEqual(
            gated(p, m, 2).material.tolist(), ["unknown", "metal", "unknown", "unknown"]
        )
        with self.assertRaises(ValueError):
            gated(p, m[::-1], 2)

    def test_guarded_roles(self):
        with TemporaryDirectory(dir=DEST) as temp:
            path = Path(temp)
            t = pd.read_csv(DEST / "photo/tasks.csv", keep_default_na=False)
            for f in t.columns[2:]:
                t[f] = "unknown"
            t["exterior_candidate"] = "1"
            t["visibly_monochrome"] = "1"
            p = path / "blind_photo.csv"
            t.to_csv(p, index=False)
            self.assertEqual(len(readings("photo", folder=path)), 500)
            t.iloc[::-1].to_csv(p, index=False)
            with self.assertRaises(ValueError):
                readings("photo", folder=path)
            t.loc[0, "base"] = "gray"
            t.to_csv(p, index=False)
            with self.assertRaises(ValueError):
                readings("photo", folder=path)


class IndependentDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = pd.read_csv(FREEZE)

    def test_frozen_sample(self):
        self.assertEqual(
            sha(FREEZE),
            "ab69b474d3d6290d295856c4d38ee7bd7a1fd9cff535e21bd765d248ca3356d6",
        )
        pd.testing.assert_frame_equal(sample(), self.d)
        self.assertEqual(len(self.d), 500)
        for field in [
            "station_id",
            "qid",
            "key",
            "record_id",
            "sha1",
            "thumb_sha256",
            "text_id",
            "photo_id",
            "tint_id",
        ]:
            self.assertTrue(self.d[field].is_unique, field)
        self.assertEqual(self.d.country.nunique(), 62)
        self.assertEqual(self.d.stratum.nunique(), 12)

    def test_independent_deduplication(self):
        earlier = pd.concat(
            [pd.read_csv(REVIEW / f) for f in ["train_groups.csv", "fine_groups.csv"]]
        )
        x = pd.read_parquet(FRAME / "stations.parquet").set_index("station_id")
        self.assertFalse(self.d.station_id.isin(earlier.station_id).any())
        self.assertFalse(self.d.sha1.isin(earlier.sha1).any())
        self.assertFalse(
            x.loc[self.d.station_id, "count_id"]
            .isin(x.loc[x.index.isin(earlier.station_id), "count_id"])
            .any()
        )
        text = json.loads((OUT / "structures.json").read_bytes())
        keys = (
            pd.read_parquet(OUT / "structure_keys.parquet").set_index("record_id").key
        )
        previous = set()
        for name in ("text_holdout.csv", "text_review.csv"):
            previous.update(
                template(text[k])
                for k in keys.loc[pd.read_csv(REVIEW / name).record_id]
            )
        selected = [template(text[k]) for k in self.d.key]
        self.assertEqual(len(set(selected)), 500)
        self.assertFalse(set(selected) & previous)

    def test_readers(self):
        verify_packets(self.d)
        for role in ("photo", "text", "tint"):
            votes = readings(role)
            self.assertEqual(votes.index.tolist(), sorted(self.d[role + "_id"]))
            self.assertFalse(votes.isna().any().any())

    def test_out_of_sample_decisions(self):
        text, photo, tint, raw, policy, tri, visual, margins, passed = inputs(
            self.d, REVIEW
        )
        self.assertEqual(len(passed), 500)
        self.assertFalse((passed & ~tint).any())
        self.assertTrue(visual.base[~passed].eq("unknown").all())
        self.assertFalse((tri.development | tri.reviewed).any())
        self.assertTrue(
            tri.before_gallery.equals(
                tri.joint_score.ge(0.8)
                & tri.chromatic
                & ~tri.top.isin([2, 3, 4, 5, 6, 7, 9])
            )
        )
        self.assertTrue(margins.drop(columns="base").ge(0).all().all())
        self.assertTrue(margins.base.notna().equals(passed))
        for truth, pred in [
            (text, raw),
            (text, policy),
            (text, visual),
            (photo, visual),
        ]:
            for name in pred.columns.intersection(truth.columns):
                a, b = truth[name], pred[name]
                labels = sorted((set(a) | set(b)) - {"unknown"})
                pr, rec, f1, _ = precision_recall_fscore_support(
                    a, b, labels=labels, average="micro", zero_division=np.nan
                )
                result = measures(a, b)
                for val, k in [(pr, "precision"), (rec, "recall"), (f1, "f1")]:
                    if np.isnan(val):
                        self.assertIsNone(result[k])
                    else:
                        self.assertAlmostEqual(result[k], val)

    def test_frozen_results(self):
        r = json.loads((DEST / "evaluation.json").read_bytes())
        for path, h in r["input_sha256"].items():
            self.assertEqual(sha(Path(path)), h, path)
        self.assertEqual(r["reader"], "ai_only")
        self.assertFalse(r["used_for_training"])
        self.assertEqual(r["public_attributes_added"], 0)
        self.assertEqual(r["colour"]["called_without_pass"], 0)
        report, intervals = evaluate(self.d, REVIEW)
        for k, v in report.items():
            self.assertEqual(r[k], v, k)
        self.assertEqual(len(intervals), 30)
        self.assertEqual(
            intervals.to_csv(index=False, float_format="%.10g"),
            (DEST / "contrasts.csv").read_text(),
        )
        self.assertEqual(r["contrasts_sha256"], sha(DEST / "contrasts.csv"))
