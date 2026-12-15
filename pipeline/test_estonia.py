"""Counterexamples for the Estonian audit, independent of the distribution."""

import unittest
from .estonia import bearing_mismatch, durations, rhythm
from .optics.photometry import angular_grid, sectors


class EstonianControl(unittest.TestCase):
    def test_decimal_group(self):
        self.assertEqual(
            durations("(0.25+0.75)*2+0.125+1.875=4"), [250, 750, 250, 750, 125, 1875]
        )

    def test_invalid_sum_or_precision(self):
        for text in ("1+2=4", "1+2+3=6", "0+3=3", "0.0001+0.9999=1", "2*2+1=5"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                durations(text)

    def test_unobserved(self):
        self.assertEqual(rhythm("Q(5) W 12", "1+11=12")[0], "unrecognized")
        self.assertEqual(rhythm("FLFl W 10s", "3+7=10")[0], "two_levels")
        self.assertEqual(rhythm("Iso WR 10s", "5+5=10"), ("exact", 0))
        self.assertEqual(rhythm("Fl W 4s", "1+3=4")[0], "different")

    def test_seaward(self):
        arcs, _ = sectors("W. 065°-319°, R.-065°.", "F.Fl.W.R.")
        x, y = angular_grid(720, arcs, "F.Fl.W.R.")
        spans = [(65, 319, "W"), (319, 65, "R")]
        self.assertEqual(bearing_mismatch(x, y, spans), 0)
        self.assertEqual(bearing_mismatch(x, y, spans, 0), 212)
        with self.assertRaises(ValueError):
            bearing_mismatch(x, y, spans[:1])
        with self.assertRaises(ValueError):
            bearing_mismatch(x, y, spans + [(67, 68, "W")])

    def test_fractional_boundary(self):
        arcs, _ = sectors("Visible 308°36`-314°36`.", "Q.W.")
        x, y = angular_grid(720, arcs, "Q.W.")
        self.assertAlmostEqual(
            bearing_mismatch(x, y, [(306.6, 314.6, "W"), (314.6, 306.6, "D")]), 2
        )
        self.assertAlmostEqual(
            bearing_mismatch(x, y, [(308.58, 314.6, "W"), (314.6, 308.58, "D")]), 0.02
        )
