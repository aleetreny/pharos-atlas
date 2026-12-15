import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

from .budget import check, balance
from .lights import dms, admiralty
from .link import key, distance
from .signals import compile_light, sound_signal
from .sources import fetch


class Checks(unittest.TestCase):
    def test_mixed_units(self):
        self.assertEqual(dms("""50°30'00"N 004°15'30"W"""), (50.5, -4.258333333333334))
        self.assertEqual(dms("""11°75'14"S 012°01'22"E"""), (None, None))
        self.assertEqual(dms(None), (None, None))
        self.assertEqual(admiralty("J0650.00"), "J0650")
        self.assertEqual(admiralty("A 1234.50"), "A1234.5")
        self.assertEqual(key("1-0015.50"), "1-15.5")
        self.assertLess(distance(0, 179.999, 0, -179.999), 230)

    def test_cache_tamper(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch("pipeline.sources.RAW", Path(root)),
        ):
            source = Path(root) / "source"
            source.write_text('{"items":[1]}')
            dst = fetch("dst", source.as_uri(), "test", "items", attempts=1)
            dst.write_text("corrupt")
            with self.assertRaises(ValueError):
                fetch("dst", source.as_uri(), "test", "items")

    def test_funds(self):
        pending = dict(group="ocr", actual=None, ceiling=32_000_000)
        with self.assertRaises(ValueError):
            check([pending], "vision", 1)
        self.assertEqual(balance([pending]), (0, 32_000_000, 3_000_000))
        with self.assertRaises(ValueError):
            check([], "vision", 1_000_000)
        with self.assertRaises(ValueError):
            check([], "vision", 450_000, pilot=False)
        with self.assertRaises(ValueError):
            check([dict(pending, actual=34_999_999)], "coast", 2, gpu=False)

    def test_signal(self):
        for s, t in [
            ("Fl(2+1) WRG 15s", 15000),
            ("Oc.(2)W.\nperiod 10s", 10000),
            ("Mo (A) W 6s", 6000),
            ("Iso R 2.5s", 2500),
            ("Al.W.R.\nperiod 3s", 3000),
            ("Q.(6)+L.Fl.W.\nperiod 15s", 15000),
            ("V.Q.(9)W.\nperiod 10s", 10000),
        ]:
            data = compile_light(s)
            self.assertEqual(data["period_ms"], t, s)
            self.assertEqual(sum(row[1] for row in data["steps"]), t, s)
            self.assertEqual(compile_light(s), data)
        self.assertEqual(compile_light("Fl(2+1) WRG 15s")["groups"], [2, 1])
        self.assertEqual(compile_light("Fl(2+1) WRG 15s")["colors"], list("WRG"))
        self.assertEqual(compile_light("T(- )")["kind"], "racon")
        self.assertEqual(compile_light("F.G.")["timing"], "constant")
        self.assertEqual(
            compile_light("Fl.R.\nperiod 2s\nfl. 1s, ec. 5s")["timing"],
            "timing_conflict",
        )
        self.assertEqual(compile_light("2 F.R.(vert.)")["count"], 2)
        self.assertEqual(
            compile_light("Fl.W.\nperiod 7.5s\nfl. 1.5s, ec. 6.0s")["steps"],
            [[True, 1500, None], [False, 6000, None]],
        )
        self.assertEqual(compile_light("random 3s")["kind"], "unknown")

    def test_composites(self):
        f = compile_light("F.Fl.(2)R. 6s")
        self.assertTrue(all(step[0] for step in f["steps"]))
        self.assertEqual(f["levels"], ["peak", "fixed"] * 2)
        self.assertEqual(sum(step[1] for step in f["steps"]), 6000)
        self.assertEqual(compile_light("Mo.(MA)R. 15s")["letter"], "MA")
        self.assertEqual(compile_light("Q(6)W+LFl 15s")["colors"], ["W"])
        repeated = "Fl.W. 5s\nfl. 1s, ec. 4s\nfl. 1s, ec. 4s"
        self.assertEqual(compile_light(repeated)["timing"], "published_repeated")
        self.assertEqual(
            compile_light(repeated + "\nfl. 3s")["timing"], "timing_conflict"
        )

    def test_fixed_background(self):
        for raw, mode, durations in [
            ("F.Fl.W. 4s\nfl. 0.3s, ec. 3.7s", "published", [300, 3700]),
            (
                "F.Fl.W. 30s\nfl. 0.3s, ec. 29.7s\nfl. 0.3s, ec. 29.7s",
                "published_repeated",
                [300, 29700],
            ),
            (
                "F.L.Fl.(2)W.\nperiod 15s\nfl. 2s, ec. 2s\nfl. 2s, ec. 9s",
                "published",
                [2000, 2000, 2000, 9000],
            ),
            ("FLFl W 10s", "assumed_widths", [2000, 8000]),
        ]:
            p = compile_light(raw)
            self.assertEqual(p["timing"], mode)
            self.assertEqual(p["levels"], ["peak", "fixed"] * (len(durations) // 2))
            self.assertEqual(p["steps"], [[True, n, None] for n in durations])
        for raw in (
            "F.Fl.W. 4s\nec. 3s, fl. 1s",
            "FLFl W 4s",
            "FLFl W 8s\nfl. 1s, ec. 7s",
        ):
            self.assertEqual(compile_light(raw)["steps"], [])
        self.assertFalse(compile_light("LFl W 10s\nfl. 3s, ec. 7s")["steps"][1][0])

    def test_acoustic(self):
        self.assertEqual(
            sound_signal("HORN: 1 blast ev 30s (3s bl).", "")["on_off_ms"],
            [3000, 27000],
        )
        self.assertEqual(
            sound_signal("Horn: 1 bl. ev. 30s (bl. 3s, si. 27s)", "")["timing"],
            "published",
        )
        self.assertIsNone(sound_signal("RACON: N", ""))
        self.assertEqual(sound_signal("Bell: 2 str. ev. 10s.", "")["on_off_ms"], [])
