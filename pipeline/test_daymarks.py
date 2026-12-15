"""Regression and integration checks for interpreting chart-language patterns."""

import json
import unittest

import pandas as pd

from .daymarks import interpret, resolve
from .pattern_probe import summarize, FOLDER
from .sources import OUT, sha
from .encyclopedia import lexical
from .blind_pairs import REVIEW


def pair(text, source="nga"):
    return interpret(source, text, lexical(text)["pattern"])


class RuleChecks(unittest.TestCase):
    def test_agency(self):
        text = "White tower, red stripes."
        self.assertEqual(
            pair(text), ("vertical stripes", "other pattern", "nga_convention")
        )
        self.assertEqual(
            pair(text, "uscg"), ("other pattern", "other pattern", "agency_unspecified")
        )
        with self.assertRaises(ValueError):
            pair(text, "unverified")

    def test_explicit(self):
        for source in ("nga", "uscg"):
            for x, expected in [
                ("horizontal stripes", "horizontal bands"),
                ("bands", "horizontal bands"),
                ("vertical stripes", "vertical stripes"),
                ("diagonal stripes", "diagonal or spiral"),
            ]:
                self.assertEqual(
                    pair("Red tower, white " + x + ".", source)[:2],
                    (expected, expected),
                )

    def test_board(self):
        for t in (
            "Red and white beacon, diamond daymark.",
            "Mast, red and white striped triangular daymark point down.",
            "Square tower with orange dayboards, black stripes.",
            "White tower, black and white diamond topmark.",
        ):
            self.assertEqual(pair(t), ("unknown", "unknown", "board_excluded"), t)
        self.assertEqual(
            pair("White tower, red bands, white diamond daymark.")[1],
            "horizontal bands",
        )
        self.assertEqual(
            pair("White tower, red stripe, white diamond topmark.")[:2],
            ("vertical stripes", "other pattern"),
        )

    def test_scope(self):
        for t in (
            "Red buoy, white stripe.",
            "Pole, green stripe.",
            "Tower, red stripe on building.",
            "White tower, red median stripe.",
            "Tower, red and white striped wall.",
        ):
            self.assertNotEqual(pair(t)[2], "nga_convention", t)


class DataChecks(unittest.TestCase):
    def test_every_row(self):
        got = pd.read_parquet(OUT / "release/hybrid/daymarks.parquet")
        pd.testing.assert_frame_equal(got, resolve())
        s = pd.read_parquet(OUT / "release/hybrid/structures.parquet")
        self.assertTrue(got.record_id.is_unique)
        self.assertTrue(got.record_id.equals(s.record_id))
        diff = got.catalog_pattern.ne(got.display_pattern)
        self.assertTrue(diff.equals(got.pattern_rule.eq("nga_convention")))
        self.assertTrue(got.record_id[diff].str.startswith("nga:").all())
        self.assertTrue(got.display_pattern[diff].eq("other pattern").all())
        self.assertTrue(got.catalog_pattern[diff].eq("vertical stripes").all())
        self.assertTrue(
            got.display_pattern[got.pattern_rule.eq("board_excluded")]
            .eq("unknown")
            .all()
        )

    def test_real_counterexamples(self):
        table = pd.read_parquet(OUT / "release/hybrid/daymarks.parquet").set_index(
            "record_id"
        )
        for k in ["lightListD01_1:8", "lightListD01_5:260", "lightListD11_1:460"]:
            self.assertEqual(table.loc[k, "pattern_rule"], "agency_unspecified")
        self.assertEqual(table.loc["nga:2443", "pattern_rule"], "nga_convention")

    def test_photo_panel_and_independent_registries(self):
        self.assertEqual(
            sha(FOLDER / "tasks.csv"),
            "40ef4c633365f6f18f2492c0af0522821e273b7bd465e8033a3f537d407b7f6e",
        )
        report = summarize()
        self.assertEqual(report["cases"], {"stripe": 95, "band": 55, "other": 40})
        self.assertGreaterEqual(report["ca_confirmed"], report["ca_strict"])
        self.assertEqual(
            report, json.loads((REVIEW / "pattern_check.json").read_bytes())
        )
