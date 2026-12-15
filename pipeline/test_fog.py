"""Fog timing. No reconstruction of unobserved duty cycles or pitch."""

import json
import unittest

import pandas as pd

from .signals import sound_signal
from .sources import OUT


class FogTest(unittest.TestCase):
    def check(self, text, sequence):
        a = sound_signal(text, "")
        self.assertEqual(a["timing"], "published")
        self.assertEqual(a["on_off_ms"], sequence)
        self.assertEqual(a["period_ms"], sum(sequence))
        self.assertEqual(a["count"] * 2, len(sequence))
        self.assertIsNone(a["pitch_hz"])

    def test_uscg_duration_first(self):
        self.check(
            "HORN: 2 blast every 30s (2s bl-1.5s si-1s bl-25.5s si).",
            [2000, 1500, 1000, 25500],
        )
        self.check(
            "HORN: 2 blasts ev 30s (2sbl-2s si-2s-bl-24s si)", [2000, 2000, 2000, 24000]
        )
        self.check("HORN (2): 1 blast ev 10s (1s bl). Simultaneously.", [1000, 9000])
        self.check("HORN: 2 seconds blast every 18 seconds", [2000, 16000])
        self.check("Horn: 1 blast ev 20s in unison (2S BL).", [2000, 18000])

    def test_next_line_bearing(self):
        self.check(
            "Horn: 1 bl. ev. 60s\nHorn points 115°18'. (bl. 4.0s, si. 56.0s)",
            [4000, 56000],
        )
        self.check(
            "Horn: 1 bl. ev. 60s (bl. 4s, si. 56s; bl. 4s, si. 56s)", [4000, 56000]
        )
        self.check("Bell: 1 bl. ev. 60s (stroke 5.0s, si. 55.0s)", [5000, 55000])

    def test_morse_with_and_without_count(self):
        self.check(
            "Horn: Mo.(U) ev. 30s (bl. 0.75s, si. 1s; bl. 0.75s, si. 1s; bl. 2.5s, si. 24s)",
            [750, 1000, 750, 1000, 2500, 24000],
        )
        self.check(
            "Horn: Mo.(U) 3 bl. ev. 30s (bl. 2.5s, si. 24s; bl. 0.75s, si. 1s; bl. 0.75s, si. 1s)",
            [2500, 24000, 750, 1000, 750, 1000],
        )

    def test_bad_cycles(self):
        for text in [
            "HORN: 1 blast ev 10s (3s bl-6s si)",
            "HORN: 1 blast ev 10s (3s bl-7s si) (4s bl-6s si)",
            "HORN: 1 blast ev 10s (3s bl-7s si; 4s bl-6s si)",
            "HORN: 1 blast ev 10s (3s si-7s bl)",
            "HORN: 1 blast ev 10s (3s bl-7s bl)",
            "HORN: 2 blasts ev 10s (3s bl-7s si)",
            "HORN: 1 blast ev 10s (10s bl)",
            "HORN: 1 blast ev 10s (1.0001s bl)",
            "HORN: 1 blast ev 10s (3s bl-7s si; truncated)",
            "HORN: Mo.(A) ev. 15s (bl. 4s, si. 1s; bl. 2s, si. 8s)",
            "BELL: 1 stroke ev 10s.\nHORN: 1 blast ev 30s (2s bl).",
        ]:
            with self.subTest(text=text):
                a = sound_signal(text, "")
                self.assertEqual(a["timing"], "conflict")
                self.assertFalse(a["on_off_ms"])

    def test_missing_schedule(self):
        for text in [
            "Bell: 1 stroke ev 10s",
            "Horn: Mo.(U) ev. 30s.",
            "Horn: 2 blasts every 60s.",
        ]:
            a = sound_signal(text, "")
            self.assertEqual(a["timing"], "unknown")
            self.assertFalse(a["on_off_ms"])

    def test_delivery_replay(self):
        f = pd.read_parquet(
            OUT / "release/signals.parquet", columns=["record_id", "source", "audio"]
        ).dropna(subset=["audio"])
        raw = (
            pd.read_parquet(
                OUT / "lights.parquet", columns=["record_id", "remarks", "sound"]
            )
            .fillna("")
            .set_index("record_id")
        )
        self.assertTrue(f.record_id.is_unique)
        counts = {"nga": 0, "uscg": 0}
        for r in f.itertuples():
            a = json.loads(r.audio)
            self.assertEqual(
                a,
                sound_signal(
                    raw.at[r.record_id, "remarks"], raw.at[r.record_id, "sound"]
                ),
            )
            seq = a["on_off_ms"]
            if a["timing"] == "published":
                self.assertEqual(len(seq), a["count"] * 2)
                self.assertEqual(sum(seq), a["period_ms"])
                self.assertTrue(all(type(t) is int and t > 0 for t in seq))
                counts[r.source] += 1
            else:
                self.assertFalse(seq)
        self.assertEqual(counts, {"nga": 345, "uscg": 412})
