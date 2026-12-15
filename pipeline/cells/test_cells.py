"""Run with python -m unittest pipeline.cells.test_cells from checkout root."""

import json
import unittest

import numpy as np
import pandas as pd

from pipeline.sources import sha

from .__main__ import OUT, fields, plan
from .audit import REFERENCE, checks, count, evaluate, horizontal, matrix, reference
from .read import DEV, HERE, ROOT, SAMPLES, V02, V96, blank, leaders, locate, split
from .votes import combine


class Segmentation(unittest.TestCase):
    def test_blank_requires_physical_evidence(self):
        tile = np.zeros((40, 110), np.uint8)
        self.assertFalse(blank(tile, leaders(tile)))
        tile[29:34, 10:15] = 255
        self.assertFalse(blank(tile, leaders(tile)))
        for i in (25, 40, 55):
            tile[29:34, i : i + 6] = 255
        self.assertTrue(blank(tile, leaders(tile)))
        self.assertEqual(split(tile), [])
        tile[7:30, 78:86] = 255
        self.assertFalse(blank(tile, leaders(tile)))
        self.assertEqual(len(split(tile)), 1)

    def test_comma_and_joined_digits(self):
        tile = np.zeros((40, 150), np.uint8)
        tile[28:38, 40:46] = 255
        tile[6:35, 15:31] = 255
        tile[6:35, 59:121] = 255
        self.assertEqual(len(split(tile)), 4)

    def test_no_grid_is_not_a_table_of_zeroes(self):
        with self.assertRaises(ValueError):
            locate(np.zeros((2100, 2500), np.uint8), V96, 396)

    def test_plan_and_templates_disjoint(self):
        records = list(plan())
        self.assertEqual(len(records), 20)
        pairs = {(v, n) for _, v, n, _ in records}
        self.assertEqual(len(pairs), 20)
        self.assertFalse(pairs.intersection((v, n) for n, v in SAMPLES.items()))
        boxes = np.loadtxt(HERE / "glyphs.txt", int)
        self.assertEqual(set(boxes[:, 0]), set(SAMPLES))
        self.assertEqual(len({(n, x, y) for n, _, x, y, _, _ in boxes}), len(boxes))
        for vol in set(SAMPLES.values()):
            self.assertEqual(
                set(boxes[[SAMPLES[n] == vol for n in boxes[:, 0]], 1]), set(range(10))
            )

    def test_heading_order(self):
        self.assertEqual(fields(DEV)[7:9], ["crew", "passengers"])
        self.assertEqual(fields(V02)[7:9], ["passengers", "crew"])


class Integrity(unittest.TestCase):
    def test_denominator_and_cancellation(self):
        truth = np.ones((13, 10), int)
        truth[-1] = 12
        pred = truth.copy()
        pred[0, 0] = -2
        pred[1, 0] = 4  # Numerical sum still 12, but a missing cell must fail.
        pred[0, 1] = 2
        pred[1, 1] = 0
        pred[-1, 2] = 11
        truth[0, 3] = -1
        scores = count(pred, truth)
        self.assertEqual(scores["columns"], 10)
        self.assertEqual(scores["internal"], 8)
        self.assertEqual(scores["printed"], 9)
        self.assertEqual(scores["all_13_match"], 6)
        self.assertEqual(scores["known"], 129)
        self.assertEqual(scores["false_blank"], 1)
        self.assertIsNone(checks(pred, truth)[0]["sum_12_months"])
        self.assertFalse(horizontal(pred)[0])
        with self.assertRaises(ValueError):
            checks(pred[1:], truth)

    def test_vote_without_access_to_totals(self):
        cells = [
            {
                "i": i,
                "j": j,
                "text": "8",
                "value": 8,
                "state": "digits",
                "flags": [],
                "digits": [(0, 20, 8, 3, 0.025, 0.008)],
            }
            for i, j in np.ndindex(13, 10)
        ]
        grid = np.full((13, 10), 8, int)
        grid[0, 0] = 3
        before = matrix(cells, "value")
        self.assertEqual(combine(cells, [grid])[0]["value"], 8)
        for total in (3, 1000, -2):
            q = grid.copy()
            q[12] = total
            q[:, 4] = total
            out = matrix(combine(cells, [q, q]), "value")
            self.assertEqual(out[0, 0], 3)
            self.assertTrue(np.array_equal(out[12], before[12]))
            self.assertTrue(np.array_equal(out[:, 4], before[:, 4]))
        self.assertTrue(np.array_equal(matrix(cells, "value"), before))
        grid[0, 1:4] = -2
        self.assertEqual(combine(cells, [grid, grid])[0]["value"], 8)

    def test_reference_sizes(self):
        self.assertEqual([len(reference(p)) for p in REFERENCE.values()], [5, 11, 4])
        dev = reference(REFERENCE["development"])
        self.assertEqual(sum((v < 0).sum() for v in dev.values()), 2)

    def test_grid_order(self):
        with self.assertRaises(ValueError):
            matrix([{"i": 0, "j": 0, "value": 1}] * 130, "value")


@unittest.skipUnless(
    (OUT / "metrics.json").exists(), "run python -m pipeline.cells first"
)
class Artifacts(unittest.TestCase):
    def test_other_printed_summaries(self):
        # Post hoc evidence only. The reader never sees these figures.
        annual = pd.read_csv(HERE / "summaries.csv")
        keys = ["fiscal_year", "pdf_page"]
        frame = pd.read_parquet(OUT / "monthly.parquet")
        totals = frame[frame.is_total].merge(
            annual, on=keys, validate="1:1", suffixes=("", "_summary")
        )
        self.assertEqual(len(totals), 20)
        self.assertTrue((totals.pdf_page != totals.summary_pdf_page).all())
        self.assertTrue((totals.lives_lost == totals.lives_lost_summary).all())
        reversed_pair = totals.person_order_conflict
        self.assertTrue(
            (reversed_pair == totals.note.eq("heading_conflict").fillna(False)).all()
        )
        self.assertTrue(
            (
                totals.loc[reversed_pair, "persons_1"]
                == totals.loc[reversed_pair, "crew_summary"]
            ).all()
        )
        self.assertTrue(
            (
                totals.loc[reversed_pair, "persons_2"]
                == totals.loc[reversed_pair, "passengers_summary"]
            ).all()
        )
        regular = totals[~reversed_pair]
        self.assertTrue((regular.crew == regular.crew_summary).all())
        self.assertEqual(
            regular[regular.passengers != regular.passengers_summary].pdf_page.tolist(),
            [291],
        )

    def test_complete_replay(self):
        pages = [
            json.loads(line) for line in (OUT / "pages.jsonl").read_text().splitlines()
        ]
        scores, cols, issues, rows = evaluate(pages)
        self.assertEqual(scores, json.loads((OUT / "metrics.json").read_text()))
        self.assertEqual(len(rows), 260)
        self.assertEqual(len(cols), 560)
        self.assertEqual(len(issues), len(pd.read_csv(OUT / "review.csv")))
        self.assertEqual(scores["pilot"]["qwen_baseline"]["internal"], 49)
        self.assertEqual(scores["pilot"]["final"]["columns"], 110)
        self.assertEqual(scores["fresh"]["final"]["columns"], 40)
        for group in ("development", "pilot", "fresh"):
            self.assertEqual(scores[group]["final"]["false_blank"], 0)
            self.assertEqual(
                scores[group]["diagnostics"]["dotted"], scores[group]["final"]["blank"]
            )
        self.assertEqual(scores["fresh"]["diagnostics"]["qwen_tiebreaks"], 0)
        self.assertEqual(
            [p["pdf_page"] for p in pages if p["person_order_conflict"]], [410]
        )
        frame = pd.read_parquet(OUT / "monthly.parquet")
        self.assertEqual(frame.shape[0], 260)
        self.assertEqual(frame["is_total"].sum(), 20)
        conflict = frame[frame.person_order_conflict]
        self.assertEqual(len(conflict), 13)
        self.assertTrue(conflict[["crew", "passengers"]].isna().all().all())
        self.assertFalse(conflict[["persons_1", "persons_2"]].isna().any().any())
        self.assertEqual(frame["lives_lost"].isna().sum(), 1)
        self.assertEqual(frame["passengers"].isna().sum(), 14)
        self.assertEqual(scores["development"]["diagnostics"]["review_incomplete"], 2)
        self.assertEqual(
            sum("column_check_failed" in r["flags"] for r in issues),
            13
            * sum(
                not (r["internal"] and r["printed"])
                for r in cols
                if r["method"] == "final"
            ),
        )
        manifest = json.loads((OUT / "manifest.json").read_text())
        for name, digest in manifest["input_sha256"].items():
            self.assertEqual(sha(ROOT / name), digest)
        for name, digest in manifest["output_sha256"].items():
            self.assertEqual(sha(OUT / name), digest)
