"""Test phase parsing, source separation and the deployed CCG supplement."""

import json
import unittest

import pandas as pd

from .canadian_signals import acoustic, compare, optical
from .sources import OUT, sha


class CanadianSignalTest(unittest.TestCase):
    def test_canadian_pairs(self):
        p, status = optical(
            "Fl(2) W 12s", "Flash 2 s; eclipse 2 s; | flash 2 s; eclipse 6 s. |"
        )
        self.assertEqual(status, "published")
        self.assertEqual(
            p["steps"],
            [
                [True, 2000, None],
                [False, 2000, None],
                [True, 2000, None],
                [False, 6000, None],
            ],
        )
        p, _ = optical(
            "Fl(3) W 30s",
            "Flash 0.078 s; eclipse 4.922 s; | flash 0.078 s; eclipse 4.922 s; | flash 0.078 s; eclipse 19.922 s.",
        )
        self.assertEqual([s[1] for s in p["steps"]], [78, 4922, 78, 4922, 78, 19922])
        p, _ = optical("Oc R | W | G 4s", "Flash 3 s; eclipse 1 s.")
        self.assertEqual(p["colors"], ["R", "W", "G"])
        self.assertFalse(p["alternating"])

    def test_refuse_duration_repairs(self):
        for char, text in [
            (
                "Fl(2) W 7.5s",
                "Flash 0.37 s; eclipse 1.25 s; | flash 0.37 s; eclipse 5.5 s.",
            ),
            ("Fl(2) W 6s", "Flash 1 s; eclipse 5 s."),
            ("Fl W 6s", "Flash 1 s; eclipse 5 s;"),
            ("Fl W 6s", "Flash 1 s; eclipse 5 s. | Secondary light: Fl R 2s."),
            ("Fl W 6s", "Flash 1 s; eclipse 5 s. | Flash 1 s;"),
            ("Fl W 6s", "Flash 1.0001 s; eclipse 4.9999 s."),
            ("Fl W 6s", "Flash 0 s; eclipse 6 s."),
            ("Fl | Fl W | R 6s | 6s", "Flash 1 s; eclipse 5 s."),
            ("LFl W 6s", "Flash 1 s; eclipse 5 s."),
        ]:
            with self.subTest(char=char, text=text):
                self.assertIsNone(optical(char, text)[0])

    def test_horn_group_and_rejections(self):
        h, status = acoustic(
            "Fog Horn | Blast 2 s; sil. 3 s; | blast 2 s; sil. 3 s; | blast 2 s; sil. 48 s. | |"
        )
        self.assertEqual(status, "published")
        self.assertEqual(h["period_ms"], 60000)
        self.assertEqual(h["count"], 3)
        self.assertEqual(h["period_basis"], "sum_of_phases")
        for text in [
            "Blast 2 s; sil. 8 s.",
            "Fog Horn | Blast 2 s; sil. 8 s; | blast 2 s;",
            "Fog Horn | Blast 2 s; sil. 8 s. | Fog Horn | Blast 3 s; sil. 7 s.",
        ]:
            self.assertIsNone(acoustic(text)[0])

    def test_relative_phase_and_primary_colour(self):
        p, _ = optical(
            "Fl(2) W 6s", "Flash 0.5 s; eclipse 1 s; | flash 0.5 s; eclipse 4 s."
        )
        rotated = {**p, "steps": p["steps"][2:] + p["steps"][:2]}
        self.assertEqual(compare(p, json.dumps(rotated)), "cyclic_shift")
        self.assertEqual(
            compare(p, json.dumps({**p, "colors": ["R"]})), "different_characteristic"
        )
        self.assertEqual(compare(p, json.dumps({**p, "steps": []})), "not_comparable")
        self.assertEqual(
            compare(p, json.dumps({**p, "period_ms": 8000})), "different_period"
        )
        self.assertEqual(
            compare(p, json.dumps({**p, "steps": p["steps"][1:] + p["steps"][:1]})),
            "different_phases",
        )

    def test_bundle_source_identity_and_joins(self):
        root = OUT / "release"
        d = pd.read_parquet(root / "canada/programs.parquet")
        manifest = json.loads((root / "canada/summary.json").read_bytes())
        self.assertEqual(sha(root / "canada/programs.parquet"), manifest["sha256"])
        for k, h in manifest["inputs"].items():
            self.assertEqual(
                sha((root if k == "signals" else root / "global") / (k + ".parquet")),
                h,
                k,
            )
        r = pd.read_parquet(root / "global/registers.parquet")
        merged = d.merge(r, on=["source", "source_id", "raw_sha256"], validate="1:1")
        self.assertEqual(len(d), len(merged))
        self.assertEqual(len(d), 1393)
        self.assertEqual(d.signature.count(), 1344)
        self.assertEqual(d.audio.count(), 86)
        linked = merged[merged.station_id.notna()]
        self.assertTrue(linked.match_basis.eq("admiralty").all())
        self.assertTrue(linked.candidate_station_id.eq(linked.station_id).all())
        self.assertTrue(
            (
                linked.distance_m.lt(75)
                & linked.nearest_m.lt(75)
                & linked.next_gap_m.gt(100)
            ).all()
        )
        self.assertFalse(
            (linked.identity_disputed | linked.station_type.eq("buoy")).any()
        )
        self.assertTrue(linked.nga_record_id.is_unique)
        for kind in ["audio", "optical"]:
            self.assertTrue(
                d.loc[d.station_id.isna(), kind + "_comparison"]
                .eq("not_comparable")
                .all()
            )
        self.assertEqual(d.audio_comparison.eq("exact").sum(), 39)
        self.assertEqual(d.optical_comparison.eq("exact").sum(), 97)
        self.assertEqual(d.optical_comparison.eq("cyclic_shift").sum(), 1)
        for row in merged.itertuples():
            if pd.notna(row.signature):
                p = json.loads(row.signature)
                self.assertEqual(sum(v[1] for v in p["steps"]), p["period_ms"])
                self.assertEqual(row.optical_status, "published")
            if pd.notna(row.audio):
                p = json.loads(row.audio)
                self.assertEqual(sum(p["on_off_ms"]), p["period_ms"])
                self.assertEqual(row.audio_status, "published")
