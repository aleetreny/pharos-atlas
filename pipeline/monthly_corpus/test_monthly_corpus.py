"""Unit tests and a replay of the archived CPU audit. No network or GPU required."""

import json
import unittest
from collections import Counter
from decimal import Decimal

import pyarrow.parquet as pq

from .__main__ import annual_checks, coverage, verify_run
from .audit import (audit_page, calendar_period, check_column, cohort, evaluate,
                    external_labels, parse_label)
from .predict import verify_lock
from .reader import HERE, MONTHS, OUT, ROOT, ZONES, layouts, plan, read, sha


class Rules(unittest.TestCase):
    def test_periods_and_missing_years(self):
        self.assertEqual([calendar_period(1884, p) for p in MONTHS],
                         [f"1883-{m:02d}" for m in range(7, 13)]
                         + [f"1884-{m:02d}" for m in range(1, 7)])
        for period in ("Total", "Unknown"):
            self.assertIsNone(calendar_period(1876, period))
        years = coverage()
        self.assertEqual([y["fiscal_year"] for y in years if y["tables"]],
                         [1876, 1879, 1880, 1881, 1882, 1884, 1888, 1893, 1896, 1902])
        self.assertEqual(sum(y["status"] == "missing_from_cache" for y in years), 29)
        self.assertEqual(years[8]["print_year"], 1885)
        self.assertEqual(years[8]["excluded_scans"], "annualreportope04servgoog")

    def test_disjoint_volumes_and_deduplication(self):
        pages = plan()
        self.assertEqual(len(pages), 50)
        self.assertEqual(len({(p["fiscal_year"], p["section"]) for p in pages}), 50)
        self.assertEqual(Counter(p["section"] for p in pages), {z: 10 for z in ZONES})
        self.assertEqual({p["source_volume_id"] for p in pages if p["fiscal_year"] == 1884},
                         {"lifesavingservic10unitrich"})
        external = [p for p in pages if p["group"] == "external"]
        self.assertEqual(len(external), 30)
        self.assertFalse(set(read.SAMPLES.values()) & {p["source_volume_id"] for p in external})
        self.assertEqual(set(layouts()), {(p["fiscal_year"], p["pdf_page"]) for p in external})

    def test_integer_units_and_leaders(self):
        self.assertEqual(parse_label("380.44", 100), 38044)
        self.assertEqual(parse_label(".", 100), 0)
        self.assertIsNone(parse_label("?"))
        for t in ("1.3", "1,00", "1", "-1.00"):
            with self.assertRaises(ValueError):
                parse_label(t, 100)
        values = [1] * 12 + [12]
        self.assertEqual(check_column(values, values, 100)["sum_body"], Decimal("0.12"))

    def test_undated_is_not_a_thirteenth_month(self):
        values = [1] * 12 + [5, 17]
        result = check_column(values, values)
        self.assertEqual(result["sum_12_months"], 12)
        self.assertTrue(result["internal"] and result["printed"])
        self.assertFalse(result["months_only_printed"])

    def test_missing_values_never_imputed(self):
        values = [1] * 12 + [12]
        missing = [None] + values[1:]
        result = check_column(missing, values)
        self.assertIsNone(result["sum_body"])
        self.assertFalse(result["internal"] or result["printed"])
        self.assertTrue(result["subtotal_match"])
        result = check_column(values, missing)
        self.assertTrue(result["printed"])
        self.assertFalse(result["visual_complete"] or result["all_positions_match"])
        with self.assertRaises(ValueError):
            check_column(values[1:], values[1:])

    def test_internal_agreement_is_not_accuracy(self):
        truth = [1] * 12 + [12]
        result = check_column([0, 2] + truth[2:], truth)
        self.assertTrue(result["internal_with_disagreement"] and result["printed"])
        self.assertFalse(result["all_positions_match"])
        result = check_column(truth[:-1] + [99], truth)
        self.assertTrue(result["printed"])
        self.assertFalse(result["internal"] or result["subtotal_match"])


class FrozenCorpus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lock = verify_lock()
        cls.pages = list(cohort(cls.lock))
        cls.rows, cls.cells, cls.checks, cls.by_page, cls.scores = evaluate(cls.pages)

    def test_first_pass_and_replay(self):
        run = verify_run(self.lock)
        replay = json.loads((HERE / "replay.json").read_text())
        for key in ("predictions_sha256", "freeze_sha256"):
            self.assertEqual(run[key], replay[key])
        self.assertEqual(len(external_labels()), 30)
        self.assertEqual(sum(len(block[-1]) for block in external_labels().values()), 270)

    def test_reject_bad_grid_and_swapped_headers(self):
        page, labels = self.pages[0]
        for invalid in (dict(page, cells=page["cells"][:-1]),
                        dict(page, fields=page["fields"][::-1]),
                        dict(page, periods=page["periods"][::-1])):
            with self.assertRaises(ValueError):
                audit_page(invalid, labels)

    def test_registration_failure_keeps_denominator(self):
        page, labels = self.pages[0]
        failed = dict(page, registration_error="test",
                      cells=[dict(c, value=None, state="unknown") for c in page["cells"]])
        _, _, _, counts = audit_page(failed, labels)
        self.assertEqual(counts["columns"], 9)
        self.assertEqual(counts["missing"], 126)
        self.assertEqual(counts["printed"] + counts["internal"] + counts["subtotal_match"], 0)

    def test_full_external_denominators(self):
        m = self.scores["external"]
        self.assertEqual((m["positions"], m["known"], m["known_correct"]), (3528, 3527, 3510))
        self.assertEqual((m["columns"], m["printed"], m["internal"], m["subtotal_match"]),
                         (270, 255, 254, 269))
        self.assertEqual((m["horizontal"], m["rows"], m["months_only_printed"]), (389, 392, 249))
        self.assertEqual((m["all_three"], m["internal_with_disagreement"]), (17, 3))
        self.assertEqual(self.scores["external_1879_1884"]["printed"], 214)
        self.assertEqual(self.scores, json.loads((OUT / "metrics.json").read_text()))

    def test_legacy_local_before_votes(self):
        for group, expected in [("development", (49, 50)), ("pilot", (103, 110)), ("fresh", (39, 40))]:
            m = self.scores["legacy_" + group]
            self.assertEqual((m["printed"], m["columns"]), expected)

    def test_annual_posthoc_only(self):
        cross = annual_checks(self.checks)
        self.assertEqual(len(cross), 150)
        self.assertEqual([sum(c[k] for c in cross) for k in
                          ("agrees_visual", "agrees_total_ocr", "agrees_body_ocr")], [150, 149, 142])
        bad = next(c for c in cross if not c["agrees_total_ocr"])
        self.assertEqual((bad["pdf_page"], bad["field"], bad["annual_value"], bad["read_subtotal"]),
                         (99, "passengers", 2689, 9689))

    def test_parquet_roundtrip_masks_and_lineage(self):
        wide = pq.read_table(OUT / "monthly.parquet").to_pylist()
        cells = pq.read_table(OUT / "cells.parquet").to_pylist()
        self.assertEqual(wide, self.rows)
        self.assertEqual(cells, self.cells)
        self.assertEqual(len(cells), 6128)
        self.assertEqual([sum(r[k] for r in wide) for k in ("is_month", "is_total", "is_undated")],
                         [600, 50, 2])
        index = {(r["source_volume_id"], r["pdf_page"], r["period"]): r for r in wide}
        self.assertEqual(len(index), 652)
        for c in cells:
            r = index[c["source_volume_id"], c["pdf_page"], c["period"]]
            if not c["exact"] or c["heading_conflict"]:
                self.assertIsNone(r[c["field"]])
            else:
                self.assertEqual(r[c["field"]] * c["scale"], c["ocr_units"])
            x, y, right, bottom = c["box"]
            self.assertTrue(0 <= x < right <= 4200 and 0 <= y < bottom <= 4200)
        self.assertEqual(sum(c["heading_conflict"] for c in cells), 26)
        self.assertTrue(all(r["tonnage_damaged"] is None for r in wide if r["group"] == "external"))

    def test_manifest_hashes(self):
        manifest = json.loads((OUT / "manifest.json").read_text())
        for base, name in [(ROOT, "input_sha256"), (OUT, "output_sha256")]:
            for path, expected in manifest[name].items():
                self.assertEqual(sha(base / path), expected, path)


if __name__ == "__main__":
    unittest.main()
