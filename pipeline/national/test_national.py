"""Verification and regression test suite for pipeline/national/.

Run with:
    /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m unittest discover -s pipeline/national -p "test_*.py" -v
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

import pandas as pd

from common import (
    ALL_COLUMNS,
    OUT_DIR,
    RAW_DIR,
    REPO_ROOT,
    REQUIRED_COLUMNS,
    clean_year,
    feet_to_meters,
    file_sha256,
    km_to_nm,
    parse_dms_value,
    valid_lat_lon,
)


class TestCommonHelpers(unittest.TestCase):
    def test_parse_dms_value(self) -> None:
        self.assertAlmostEqual(parse_dms_value("43 23.521 N"), 43.392017, places=5)
        self.assertAlmostEqual(parse_dms_value("1 47.519 W"), -1.791983, places=5)
        self.assertAlmostEqual(parse_dms_value("35° 26' S"), -35.433333, places=5)
        self.assertAlmostEqual(parse_dms_value("58° 44,4' N"), 58.74, places=4)
        self.assertAlmostEqual(parse_dms_value("17° 52' 23\" O"), 17.873056, places=5)
        self.assertAlmostEqual(parse_dms_value("44 30 06.6 N"), 44.501833, places=5)
        self.assertAlmostEqual(parse_dms_value("067 06 04.1 W"), -67.101139, places=5)

    def test_units_and_years(self) -> None:
        self.assertAlmostEqual(feet_to_meters(88.0), 26.82, places=2)
        self.assertAlmostEqual(km_to_nm(18.52), 10.0, places=2)
        self.assertEqual(clean_year(200), 200)
        self.assertEqual(clean_year("1847"), 1847)
        self.assertIsNone(clean_year(0))
        self.assertIsNone(clean_year("19e siècle"))
        self.assertEqual(valid_lat_lon(0.0, 0.0), (None, None))
        self.assertEqual(valid_lat_lon(95.0, 10.0), (None, None))


class TestProcessedOutputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.stations_path = OUT_DIR / "stations.parquet"
        cls.df = pd.read_parquet(cls.stations_path)
        cls.metrics = json.loads((OUT_DIR / "normalization_metrics.json").read_text(encoding="utf-8"))
        cls.manifest = json.loads((OUT_DIR / "raw_manifest.json").read_text(encoding="utf-8"))

    def test_schema_and_required_columns(self) -> None:
        for col in REQUIRED_COLUMNS:
            self.assertIn(col, self.df.columns, f"Missing required column: {col}")
        self.assertEqual(list(self.df.columns), ALL_COLUMNS)
        self.assertGreater(len(self.df), 25000)

        for col in ("source", "source_id", "name", "country", "license", "url", "raw_file", "raw_sha256"):
            nulls = int(self.df[col].isna().sum())
            self.assertEqual(nulls, 0, f"Column {col} has {nulls} nulls")

    def test_unique_keys_and_iso2(self) -> None:
        dups = self.df.duplicated(subset=["source", "source_id"]).sum()
        self.assertEqual(int(dups), 0, "Duplicate (source, source_id) keys found")
        bad_iso = self.df[~self.df["country"].str.match(r"^[A-Z]{2}$")]
        self.assertEqual(len(bad_iso), 0, f"Invalid ISO2 codes: {bad_iso['country'].unique().tolist()}")

    def test_coordinates_validity_and_geobounds(self) -> None:
        c = self.df[self.df["lat"].notna() | self.df["lon"].notna()]
        self.assertEqual(int(c["lat"].isna().sum()), 0)
        self.assertEqual(int(c["lon"].isna().sum()), 0)
        self.assertTrue(((c["lat"] >= -90.0) & (c["lat"] <= 90.0)).all())
        self.assertTrue(((c["lon"] >= -180.0) & (c["lon"] <= 180.0)).all())
        self.assertEqual(int(((c["lat"].abs() < 1e-6) & (c["lon"].abs() < 1e-6)).sum()), 0)

        # Verify NO Ferro-meridian leakage in Sweden Fyrwiki (all SE stations must be lon <= 25°E)
        se_sweden = self.df[(self.df["source"] == "se_fyrwiki") & (self.df["country"] == "SE")]
        self.assertGreater(len(se_sweden), 1500)
        self.assertTrue((se_sweden["lon"] <= 25.0).all(), "Ferro meridian or out-of-country longitude in SE")
        self.assertTrue((se_sweden["lon"] >= 10.0).all(), "Unexpected west longitude in SE")

        # Verify Germany BSH is strictly in German waters (no Gulf of Finland overview chart leakage)
        de = self.df[self.df["source"] == "de_bsh"]
        self.assertTrue(((de["lat"] >= 53.0) & (de["lat"] <= 55.25)).all())
        self.assertTrue(((de["lon"] >= 6.0) & (de["lon"] <= 14.8)).all())

        # Verify Canada NOTMAR is strictly in Northern & Western hemispheres
        ca = self.df[self.df["source"] == "ca_ccg_notmar"]
        self.assertGreater(len(ca), 8000)
        self.assertTrue(((ca["lat"] >= 41.0) & (ca["lat"] <= 78.0)).all())
        self.assertTrue(((ca["lon"] >= -142.0) & (ca["lon"] <= -51.0)).all())

    def test_dates_and_historical_semantics(self) -> None:
        for col in ("year_first_lit", "year_tower_built", "year_fresnel_upgrade"):
            s = self.df[col].dropna()
            self.assertTrue(((s >= 1) & (s <= 2026)).all(), f"Out-of-range year in {col}")

        # LAN must have exact 603 rows, 491 with YearBuilt, BlackRock converted 88 ft -> 26.82 m
        lan = self.df[self.df["source"] == "lan_uk_ew"]
        self.assertEqual(len(lan), 603)
        self.assertEqual(int(lan["year_first_construction"].notna().sum()), 491)
        br = lan[lan["name"] == "BlackRock"].iloc[0]
        self.assertAlmostEqual(float(br["focal_height_m"]), 26.82, places=2)
        self.assertEqual(int(br["year_first_construction"]), 1830)

        self.assertTrue(lan["year_first_lit"].isna().all())
        lenses=self.df[self.df.source.eq("us_uslhs_lenses")]
        self.assertEqual(lenses.year_lens_made.count(),151)
        self.assertEqual(lenses.year_fresnel_upgrade.count(),0)
        # F-LAN must have exact 1,139 rows and keep exact calendar years NULL (benchmark cross-sections only)
        flan = self.df[self.df["source"] == "flan_fr"]
        self.assertEqual(len(flan), 1139)
        self.assertEqual(int(flan["year_first_lit"].notna().sum()), 0)
        self.assertEqual(int(flan["year_tower_built"].notna().sum()), 0)

        # Spain HNGIS must have exact 197 rows with 197 Apertura years including Torre de Hércules (200 AD)
        es_h = self.df[self.df["source"] == "es_hngis"]
        self.assertEqual(len(es_h), 197)
        self.assertEqual(int(es_h["year_first_lit"].notna().sum()), 197)
        self.assertEqual(int(es_h["year_first_lit"].min()), 200)

        # Verify Kullen is SE (not historical DK) and Landsort separates first_lit (1651), tower_built (1691), fresnel (1870)
        se = self.df[self.df["source"] == "se_fyrwiki"]
        kullen = se[se["name"] == "Kullen"].iloc[0]
        self.assertEqual(kullen["country"], "SE")
        landsort = se[se["name"] == "Landsort"].iloc[0]
        self.assertEqual(int(landsort["year_station_candidate"]), 1651)
        self.assertEqual(int(landsort["year_tower_built"]), 1691)
        self.assertEqual(int(landsort["year_fresnel_upgrade"]), 1870)
        self.assertAlmostEqual(float(landsort["lon"]), 17.866667, places=3)

        # Verify Spain IHM Cabo Higuer units (65 m focal, 21 m tower, 23 NM)
        ihm = self.df[self.df["source"] == "es_ihm"]
        higuer = ihm[ihm["national_id"] == "00050"].iloc[0]
        self.assertAlmostEqual(float(higuer["focal_height_m"]), 65.0, places=1)
        self.assertAlmostEqual(float(higuer["tower_height_m"]), 21.0, places=1)
        self.assertAlmostEqual(float(higuer["nominal_range_nm"]), 23.0, places=1)

    def test_lossless_subtables_and_raw_hashes(self) -> None:
        self.assertEqual(len(pd.read_parquet(OUT_DIR / "lan_panel.parquet")), 603)
        self.assertEqual(len(pd.read_parquet(OUT_DIR / "flan_panel.parquet")), 1139)
        self.assertEqual(len(pd.read_parquet(OUT_DIR / "es_hngis_lighthouses.parquet")), 197)
        self.assertEqual(len(pd.read_parquet(OUT_DIR / "es_hngis_ports.parquet")), 246)
        self.assertGreaterEqual(len(pd.read_parquet(OUT_DIR / "uslhs_fresnel_lenses.parquet")), 550)

        # Verify every unique raw_file in stations.parquet exists and matches its SHA-256 hash
        pairs = self.df[["raw_file", "raw_sha256"]].drop_duplicates()
        self.assertGreater(len(pairs), 100)
        for _, r in pairs.iterrows():
            fp = REPO_ROOT / r["raw_file"]
            self.assertTrue(fp.exists(), f"Missing raw file: {r['raw_file']}")
            self.assertEqual(file_sha256(fp), r["raw_sha256"], f"SHA-256 mismatch on {r['raw_file']}")

        self.assertGreater(self.manifest["file_count"], 200)


if __name__ == "__main__":
    unittest.main()
