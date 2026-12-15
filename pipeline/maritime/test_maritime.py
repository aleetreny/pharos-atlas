"""Automated integrity, lineage, isolation, deduplication, and cross-match tests."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import pandas as pd

from pipeline.maritime.download import dir_size_bytes, sha256_file
from pipeline.maritime.harmonize import (
    SCHEMA_COLS,
    detect_ukho,
    extract_env_signals,
    harmonize_cause,
    norm_vessel_name,
    parse_date_string,
    valid_lat_lon,
)
from pipeline.maritime.sources import MAX_BUDGET_BYTES, PROCESSED_DIR, RAW_DIR, REPORT_PATH

FORBIDDEN_SOURCES = {"wikipedia", "wikimedia", "wikidata", "openstreetmap", "osm", "ukho_only"}


class TestMaritimeUnitParsers(unittest.TestCase):
    def test_parse_date_string_variants(self) -> None:
        self.assertEqual(parse_date_string("1875-05-01"), (1875, 5, 1, "day", 19))
        self.assertEqual(parse_date_string("28/12/1894"), (1894, 12, 28, "day", 19))
        self.assertEqual(parse_date_string("25.12.1772"), (1772, 12, 25, "day", 18))
        self.assertEqual(parse_date_string("1938/03"), (1938, 3, None, "month", 20))
        self.assertEqual(parse_date_string("19th Century"), (None, None, None, "century", 19))
        self.assertEqual(parse_date_string("1840s"), (None, None, None, "decade", 19))
        self.assertEqual(parse_date_string("unknown"), (None, None, None, "unknown", None))

    def test_valid_lat_lon_rejects_null_island_and_oob(self) -> None:
        self.assertEqual(valid_lat_lon(0.0, 0.0), (None, None, False))
        self.assertEqual(valid_lat_lon(95.0, 10.0), (None, None, False))
        self.assertEqual(valid_lat_lon(53.1234567, -6.1234567), (53.123457, -6.123457, True))

    def test_detect_ukho_flags_all_variants(self) -> None:
        self.assertTrue(detect_ukho(["UKHO Wreck Data"])[0])
        self.assertTrue(detect_ukho(["Unidentified Wreck (UKHO 7441)"])[0])
        self.assertTrue(detect_ukho([], ukho_no=5273)[0])
        self.assertFalse(detect_ukho(["Lloyd's List 1894", "National Monuments Service"])[0])

    def test_harmonize_cause_and_env_signals(self) -> None:
        self.assertEqual(harmonize_cause("Ran aground on reef"), "stranding_or_grounding")
        self.assertEqual(harmonize_cause("Collided with steamer"), "collision")
        self.assertEqual(harmonize_cause("Torpedoed by U-37"), "war_or_enemy_action")
        t_raw, is_n, is_d, wx_raw, fog, storm = extract_env_signals(
            "Stranded at night during dense fog and a severe gale at 2 a.m."
        )
        self.assertTrue(is_n)
        self.assertTrue(fog)
        self.assertTrue(storm)
        self.assertIsNotNone(t_raw)
        self.assertIsNotNone(wx_raw)

    def test_norm_vessel_name(self) -> None:
        self.assertEqual(norm_vessel_name("Stronza - 1875"), "stronza")
        self.assertEqual(norm_vessel_name("SS City of Chester (1888)"), "city of chester")
        self.assertIsNone(norm_vessel_name("Unidentified Wreck (UKHO 7441)"))


class TestMaritimeArtifactsIntegrity(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.df_all = pd.read_parquet(PROCESSED_DIR / "casualties_all_raw_harmonized.parquet")
        cls.df_open = pd.read_parquet(PROCESSED_DIR / "casualties_open_non_ukho.parquet")
        cls.df_19c = pd.read_parquet(PROCESSED_DIR / "casualties_19c_open_non_ukho.parquet")
        cls.df_ukho = pd.read_parquet(PROCESSED_DIR / "isolated_ukho_derived.parquet")
        cls.df_restr = pd.read_parquet(PROCESSED_DIR / "isolated_restricted_or_copyleft.parquet")
        cls.raw_manifest = json.loads((PROCESSED_DIR / "raw_manifest.json").read_text("utf-8"))
        cls.art_manifest = json.loads((PROCESSED_DIR / "artifacts_manifest.json").read_text("utf-8"))
        cls.metrics = json.loads((PROCESSED_DIR / "maritime_metrics.json").read_text("utf-8"))

    def test_budget_strictly_under_2gib(self) -> None:
        total = dir_size_bytes(RAW_DIR) + dir_size_bytes(PROCESSED_DIR)
        self.assertLess(total, MAX_BUDGET_BYTES)
        self.assertTrue(self.art_manifest["within_budget"])

    def test_sha256_manifests_match_disk(self) -> None:
        repo_root = PROCESSED_DIR.parents[2]
        for entry in self.raw_manifest["sources"]:
            if entry["status"] in ("ok", "cached"):
                p = repo_root / entry["raw_file"]
                self.assertTrue(p.exists(), f"Missing raw file {p}")
                self.assertEqual(sha256_file(p), entry["sha256"])
        for entry in self.art_manifest["processed_artifacts"]:
            p = repo_root / entry["file"]
            self.assertTrue(p.exists(), f"Missing processed file {p}")
            self.assertEqual(sha256_file(p), entry["sha256"])

    def test_schema_and_unique_uids(self) -> None:
        for col in SCHEMA_COLS:
            self.assertIn(col, self.df_all.columns)
        self.assertEqual(self.df_all["record_uid"].nunique(), len(self.df_all))
        self.assertGreater(len(self.df_all), 50_000)

    def test_no_forbidden_sources(self) -> None:
        sids = set(self.df_all["source_id"].astype(str).str.lower().unique())
        self.assertTrue(sids.isdisjoint(FORBIDDEN_SOURCES))

    def test_strict_ukho_and_restricted_isolation(self) -> None:
        # Open non-UKHO tables MUST contain ZERO UKHO-derived and ZERO restricted/copyleft rows
        self.assertEqual(int(self.df_open["is_ukho_derived"].sum()), 0)
        self.assertEqual(int(self.df_open["is_restricted_source"].sum()), 0)
        self.assertTrue((self.df_open["license_class"] == "open_permissive").all())

        self.assertEqual(int(self.df_19c["is_ukho_derived"].sum()), 0)
        self.assertEqual(int(self.df_19c["is_restricted_source"].sum()), 0)
        self.assertTrue((self.df_19c["license_class"] == "open_permissive").all())
        self.assertTrue(self.df_19c["loss_year"].between(1800, 1913).all())

        # Isolation tables MUST contain strictly their targeted classes
        self.assertGreater(len(self.df_ukho), 1500)
        self.assertTrue(self.df_ukho["is_ukho_derived"].all())
        self.assertGreater(len(self.df_restr), 5000)
        self.assertTrue(
            (self.df_restr["is_restricted_source"] | (self.df_restr["license_class"] != "open_permissive")).all()
        )

        # Partition identity: |all| = |open| + |ukho U restr|
        isolated_uids = set(self.df_ukho["record_uid"]) | set(self.df_restr["record_uid"])
        open_uids = set(self.df_open["record_uid"])
        self.assertTrue(isolated_uids.isdisjoint(open_uids))
        self.assertEqual(len(isolated_uids) + len(open_uids), len(self.df_all))

    def test_coordinates_valid_and_no_null_island(self) -> None:
        geo = self.df_all[self.df_all["has_valid_coords"]]
        self.assertTrue(geo["lat"].between(-90, 90).all())
        self.assertTrue(geo["lon"].between(-180, 180).all())
        self.assertFalse(((geo["lat"].abs() < 1e-6) & (geo["lon"].abs() < 1e-6)).any())

    def test_event_vs_discovery_separation(self) -> None:
        disc_only = self.df_all[self.df_all["date_type"] == "discovery_or_survey_only"]
        self.assertTrue(disc_only["loss_year"].isna().all())
        self.assertTrue(disc_only["discovery_year"].notna().all())
        cent_only = self.df_all[self.df_all["date_type"] == "event_century_only"]
        self.assertTrue(cent_only["loss_year"].isna().all())

    def test_deduplication_and_canonical_invariants(self) -> None:
        # Every cluster in df_all has exactly 1 canonical row
        per_cluster = self.df_all.groupby("duplicate_cluster_id")["is_canonical_in_cluster"].sum()
        self.assertTrue((per_cluster == 1).all())
        # Every cluster represented in df_open has exactly 1 canonical open row
        per_open_cluster = self.df_open.groupby("duplicate_cluster_id")["is_canonical_open_non_ukho"].sum()
        self.assertTrue((per_open_cluster == 1).all())

    def test_lighthouse_crossmatch_bounds(self) -> None:
        geo_19c = self.df_19c[self.df_19c["has_valid_coords"]]
        self.assertGreater(len(geo_19c), 5000)
        self.assertTrue(geo_19c["nearest_station_km"].notna().all())
        self.assertTrue((geo_19c["nearest_station_km"] >= 0).all())
        self.assertTrue((geo_19c["nearest_station_km"] <= 20050).all())
        # Relative year to chronicle only populated when <= 30 km
        rel_rows = geo_19c[geo_19c["years_rel_chronicle_first_lit"].notna()]
        self.assertTrue((rel_rows["nearest_chronicle_km"] <= 30.0).all())

    def test_report_exists_and_nonempty(self) -> None:
        self.assertTrue(REPORT_PATH.exists(), "research/maritime.md missing")
        txt = REPORT_PATH.read_text("utf-8")
        self.assertGreater(len(txt), 3000)
        self.assertIn("UKHO", txt)


if __name__ == "__main__":
    unittest.main()
