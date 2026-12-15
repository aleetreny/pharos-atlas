"""Unit and artifact-integrity tests for pipeline/inquiries."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import pandas as pd

from pipeline.inquiries.catalog import MAX_TOTAL_DECIMAL_BYTES, SOURCES
from pipeline.inquiries.download import ARCHIVES_VOL_DIR, PROCESSED_DIR, RAW_DIR, REPO_ROOT, dir_size_bytes, sha256_file
from pipeline.inquiries.extract_utils import (
    classify_clock_role,
    extract_clock_mentions,
    extract_light_regime,
    extract_printed_coords,
    extract_visibility,
    harmonize_cause,
)


class TestExtractionGuards(unittest.TestCase):
    def test_rejects_rescue_and_departure_and_refloat_times(self) -> None:
        cases = [
            "She sailed from Liverpool at 9 a.m. bound for Quebec.",
            "The lifeboat arrived at 2.30 a.m. and rescued all hands.",
            "The vessel floated off at high water at 4 p.m. without assistance.",
            "At 6 a.m. the captain put her on a W.N.W. course, which was continued till she struck.",
            "The light remained visible till 8 p.m., but on the following day she had disappeared.",
            "At 9 p.m. a heavy sea struck the Damietta on the port bow.",
            "The port lifeboat was capsized at 3 a.m. while being lowered.",
        ]
        for s in cases:
            for m in extract_clock_mentions(s):
                role = classify_clock_role(s, m, allow_abandon_as_primary=False)
                self.assertNotIn(
                    role,
                    ("incident_stranding", "incident_collision", "incident_loss", "incident_abandonment"),
                    msg=f"False positive impact time {m!r} -> {role} in: {s}",
                )

    def test_accepts_anchored_impact_and_till_when(self) -> None:
        s1 = "At 11.40 p.m. on that day she struck an iceberg."
        m1 = extract_clock_mentions(s1)
        self.assertEqual(len(m1), 1)
        self.assertEqual(m1[0]["time_24h"], "23:40")
        self.assertEqual(classify_clock_role(s1, m1[0]), "incident_stranding")

        s2 = "She continued on a S.S.E. course till 9 p.m., when she ran on shore on a reef."
        m2 = extract_clock_mentions(s2)
        self.assertEqual(len(m2), 1)
        self.assertEqual(m2[0]["time_24h"], "21:00")
        self.assertEqual(classify_clock_role(s2, m2[0]), "incident_stranding")

    def test_bare_time_does_not_guess_meridiem(self) -> None:
        s = "At 4.15 she struck on the rocks."
        m = extract_clock_mentions(s)
        self.assertEqual(len(m), 1)
        self.assertFalse(m[0]["meridiem_known"])
        self.assertIsNone(m[0]["time_24h"])

    def test_nautical_and_legal_clear_rejected(self) -> None:
        for s in (
            "The tug piloted her all clear of the rocks.",
            "She drifted clear after an hour.",
            "It was quite clear that the master failed to use the lead.",
            "She kept clear of the fishing fleet.",
        ):
            v = extract_visibility(s)
            self.assertIsNone(v["visibility_explicit"], msg=f"False clear in: {s}")
            self.assertIsNone(v["fog_explicit_flag"])

    def test_meteorological_clear_and_fog_and_equipment_guard(self) -> None:
        vc = extract_visibility("The weather was fine and clear when she struck.")
        self.assertEqual(vc["visibility_explicit"], "clear")
        self.assertFalse(vc["fog_explicit_flag"])

        vf = extract_visibility("She ran into the land in a dense fog.")
        self.assertEqual(vf["visibility_explicit"], "fog_dense")
        self.assertTrue(vf["fog_explicit_flag"])

        ve = extract_visibility("The master blew the fog horn twice.")
        self.assertIsNone(ve["visibility_explicit"])
        self.assertIsNone(ve["fog_explicit_flag"])
        self.assertTrue(ve["fog_equipment_only"])

        vn = extract_visibility("There was no fog at the time.")
        self.assertEqual(vn["visibility_explicit"], "no_fog_stated")
        self.assertFalse(vn["fog_explicit_flag"])

        vm = extract_visibility("Earlier it was fine and clear, then she ran into a dense fog.")
        self.assertEqual(vm["visibility_explicit"], "mixed_or_changing")
        self.assertIsNone(vm["fog_explicit_flag"])

    def test_light_regime_strictly_lexical_and_noon_sight_excluded(self) -> None:
        self.assertIsNone(extract_light_regime("At 3 a.m. she struck the shoal.")["light_regime_explicit"])
        self.assertIsNone(extract_light_regime("At noon of the 8th the vessel was in lat 18 N.")["light_regime_explicit"])
        self.assertEqual(extract_light_regime("It was a very dark night.")["light_regime_explicit"], "night")
        self.assertEqual(extract_light_regime("She ran ashore in broad daylight.")["light_regime_explicit"], "day")
        self.assertIsNone(extract_light_regime("They waited for daylight before entering.")["light_regime_explicit"])

    def test_printed_coords_and_cause_null_honesty(self) -> None:
        lat, lon, raw = extract_printed_coords("lost in lat. 41° 46' N., long. 50° 14' W.")
        self.assertAlmostEqual(lat, 41.76667, places=4)
        self.assertAlmostEqual(lon, -50.23333, places=4)
        self.assertIsNotNone(raw)
        self.assertEqual(extract_printed_coords("lat. 99° 10' N., long. 50° 14' W."), (None, None, None))
        self.assertIsNone(harmonize_cause("Certificate suspended for three months."))


class TestArtifactsIntegrity(unittest.TestCase):
    def test_no_overlap_with_existing_archives_volumes(self) -> None:
        if ARCHIVES_VOL_DIR.exists():
            existing = {p.name for p in ARCHIVES_VOL_DIR.iterdir() if p.is_dir()}
            ours = {s.ia_identifier for s in SOURCES}
            self.assertEqual(ours & existing, set())

    def test_disk_budget_under_450_mb(self) -> None:
        total = dir_size_bytes(RAW_DIR) + dir_size_bytes(PROCESSED_DIR)
        self.assertGreater(total, 0)
        self.assertLessEqual(total, MAX_TOTAL_DECIMAL_BYTES)

    def test_no_prohibited_sources_ukho_wikipedia_osm(self) -> None:
        for s in SOURCES:
            blob = f"{s.source_id} {s.ia_identifier} {s.title} {s.series}".lower()
            for banned in ("ukho", "wikipedia", "openstreetmap", "osm"):
                self.assertNotIn(banned, blob)

    def test_manifests_and_sha256(self) -> None:
        rm = json.loads((RAW_DIR / "raw_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(rm["archives_overlap_count"], 0)
        self.assertGreater(rm["volumes_ok"], 0)
        for v in rm["volumes"]:
            for f in v["files"]:
                if f.get("status") in ("cached", "downloaded"):
                    p = REPO_ROOT / f["path"]
                    self.assertTrue(p.exists(), f"Missing raw file {p}")
                    self.assertEqual(p.stat().st_size, f["bytes"])
                    self.assertEqual(sha256_file(p), f["sha256"])

        am = json.loads((PROCESSED_DIR / "artifacts_manifest.json").read_text(encoding="utf-8"))
        self.assertTrue(am["within_budget"])
        for a in am["artifacts"]:
            p = REPO_ROOT / a["path"]
            self.assertTrue(p.exists(), f"Missing processed file {p}")
            self.assertEqual(p.stat().st_size, a["bytes"])
            self.assertEqual(sha256_file(p), a["sha256"])

    def test_parquet_invariants_and_window_and_dedup(self) -> None:
        df_all = pd.read_parquet(PROCESSED_DIR / "inquiries_all_pre1914.parquet")
        df_canon = pd.read_parquet(PROCESSED_DIR / "inquiries_canonical_pre1914.parquet")
        df_simul = pd.read_parquet(PROCESSED_DIR / "inquiries_simultaneous_time_loc_vis.parquet")
        df_post = pd.read_parquet(PROCESSED_DIR / "excluded_out_of_window.parquet")

        self.assertGreater(len(df_all), 0)
        self.assertEqual(len(df_canon), int(df_all["is_canonical_in_cluster"].sum()))
        self.assertEqual(df_all["dedup_cluster_id"].nunique(), len(df_canon))
        # Unique record_uid and non-null SHA-256 + rights
        self.assertEqual(df_all["record_uid"].nunique(), len(df_all))
        self.assertTrue(df_all["source_file_sha256"].notna().all())
        self.assertTrue(df_all["record_sha256"].notna().all())
        self.assertTrue(df_all["rights_class"].notna().all())
        # Strict <= 1913 window
        yrs = df_all["incident_year"].dropna()
        self.assertTrue(((yrs >= 1800) & (yrs <= 1913)).all())
        # Post-1913 records isolated
        if not df_post.empty:
            self.assertTrue((df_post["window_status"] != "in_window_1800_1913").all())
        # Simultaneous table strictly satisfies all 3 conditions
        if not df_simul.empty:
            self.assertTrue(df_simul["has_incident_time"].all())
            self.assertTrue(df_simul["has_printed_location_or_coords"].all())
            self.assertTrue(df_simul["has_visibility_explicit"].all())
        # Coordinates sanity
        for _, r in df_all[df_all["has_printed_coords"]].iterrows():
            self.assertGreaterEqual(r["incident_lat_printed"], -90.0)
            self.assertLessEqual(r["incident_lat_printed"], 90.0)
            self.assertGreaterEqual(r["incident_lon_printed"], -180.0)
            self.assertLessEqual(r["incident_lon_printed"], 180.0)


if __name__ == "__main__":
    unittest.main()
