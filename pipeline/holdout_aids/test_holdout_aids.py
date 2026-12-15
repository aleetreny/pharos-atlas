"""Unit, provenance, license, semantic-separation, and blinding tests for holdout_aids."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import pandas as pd
from pyproj import Transformer

from pipeline.holdout_aids.common import (
    ALLOWED_LICENSE_TIERS,
    ALLOWED_STATION_TYPES,
    DISK_BUDGET_BYTES,
    EXCLUDED_COUNTRIES,
    FORBIDDEN_SOURCE_TOKENS,
    OUT_DIR,
    RAW_DIR,
    REPO_ROOT,
    REQUIRED_COLUMNS,
    decode_ee_nma_micro_minutes,
    dir_bytes,
    sha256_file,
)
from pipeline.holdout_aids.normalize import EE_TYPENAME_MAP, NZ_NRC_MAP


class TestHoldoutHelpers(unittest.TestCase):
    def test_ee_micro_minute_matches_inspire_wfs_tn001(self) -> None:
        sample = json.loads((RAW_DIR / "ee_nma" / "inspire_beacon_sample.json").read_text("utf-8"))
        tn001 = next(f for f in sample["features"] if f["properties"]["gml_id"] == "TN_001")
        x_3301, y_3301 = tn001["geometry"]["coordinates"][:2]
        lon_wfs, lat_wfs = Transformer.from_crs("EPSG:3301", "EPSG:4326", always_xy=True).transform(
            x_3301, y_3301
        )
        # Narva-Joesuu tuletorn (EstNo 001) in NMA XML
        lat_xml = decode_ee_nma_micro_minutes("3568086370")
        lon_xml = decode_ee_nma_micro_minutes("1682421960")
        self.assertAlmostEqual(lat_xml, lat_wfs, places=5)
        self.assertAlmostEqual(lon_xml, lon_wfs, places=5)

    def test_ee_support_function_separation_for_leading_lighthouses(self) -> None:
        st, sup, fn, is_lead = EE_TYPENAME_MAP["Tuletorn, sihi ülemine"]
        self.assertEqual(st, "lighthouse")
        self.assertEqual(sup, "lighthouse_tower")
        self.assertEqual(fn, "leading_rear")
        self.assertTrue(is_lead)

        st2, sup2, fn2, is_lead2 = EE_TYPENAME_MAP["Tulepaak, sihi alumine"]
        self.assertEqual(st2, "leading_light")
        self.assertEqual(sup2, "lighted_beacon")
        self.assertEqual(fn2, "leading_front")
        self.assertTrue(is_lead2)

    def test_nz_nrc_ambiguous_marks_stay_unknown_support(self) -> None:
        for label in ("North cardinal mark", "Isolated danger mark", "Special mark"):
            st, sup, _, _, _, is_mar = NZ_NRC_MAP[label]
            self.assertEqual(st, "unknown")
            self.assertEqual(sup, "unknown")
            self.assertTrue(is_mar)


class TestHoldoutOutputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.df = pd.read_parquet(OUT_DIR / "aids.parquet")
        cls.df_perm = pd.read_parquet(OUT_DIR / "aids_permissive.parquet")
        cls.manifest = json.loads((OUT_DIR / "raw_manifest.json").read_text("utf-8"))
        cls.summary = json.loads((OUT_DIR / "summary.json").read_text("utf-8"))

    def test_required_schema_and_non_nulls(self) -> None:
        for col in REQUIRED_COLUMNS:
            self.assertIn(col, self.df.columns)
        for col in (
            "source",
            "source_id",
            "country",
            "lat",
            "lon",
            "original_type",
            "station_type",
            "support_type",
            "function_type",
            "license",
            "license_tier",
            "source_url",
            "raw_file",
            "raw_sha256",
        ):
            self.assertEqual(int(self.df[col].isna().sum()), 0, f"Nulls in required column {col}")
            if self.df[col].dtype == object:
                self.assertTrue((self.df[col].astype(str).str.len() > 0).all(), f"Empty string in {col}")

    def test_enums_and_uniqueness(self) -> None:
        self.assertTrue(set(self.df["station_type"]).issubset(ALLOWED_STATION_TYPES))
        self.assertTrue(set(self.df["license_tier"]).issubset(ALLOWED_LICENSE_TIERS))
        self.assertEqual(int(self.df.duplicated(subset=["source", "source_id"]).sum()), 0)

    def test_countries_unseen_and_no_forbidden_sources(self) -> None:
        self.assertEqual(set(self.df["country"]) & set(EXCLUDED_COUNTRIES), set())
        # Verify no country folder in data/raw/{national,regional,vintages} matches our country prefixes
        our_lower = {c.lower() for c in self.df["country"].unique()}
        for sub in ("national", "regional", "vintages"):
            root = REPO_ROOT / "data" / "raw" / sub
            if root.exists():
                for child in root.iterdir():
                    if child.is_dir():
                        prefix = child.name.split("_", 1)[0].lower()
                        self.assertNotIn(prefix, our_lower, f"Overlap with {child}")
        for col in ("source", "source_url", "raw_file"):
            lower_vals = self.df[col].astype(str).str.lower()
            for tok in FORBIDDEN_SOURCE_TOKENS:
                self.assertFalse(
                    lower_vals.str.contains(tok, regex=False).any(),
                    f"Forbidden token {tok!r} found in {col}",
                )

    def test_coordinates_valid_wgs84_and_country_bboxes(self) -> None:
        self.assertTrue(((self.df["lat"] >= -90) & (self.df["lat"] <= 90)).all())
        self.assertTrue(((self.df["lon"] >= -180) & (self.df["lon"] <= 180)).all())
        # Broad sanity boxes around EE, LV, IS, NZ (incl. Chatham/subantarctic east-west)
        boxes = {
            "EE": (57.0, 60.5, 20.5, 29.0),
            "LV": (55.5, 58.5, 19.5, 25.0),
            "IS": (62.5, 67.2, -25.5, -12.5),
            "NZ": (-48.0, -33.0, 165.0, 180.0),
        }
        for cc, (lat_min, lat_max, lon_min, lon_max) in boxes.items():
            sub = self.df[self.df["country"] == cc]
            self.assertGreater(len(sub), 0)
            self.assertTrue(
                ((sub["lat"].between(lat_min, lat_max)) & (sub["lon"].between(lon_min, lon_max))).all(),
                f"Out-of-bbox coord in {cc}",
            )

    def test_raw_manifest_and_row_sha256_integrity(self) -> None:
        sha_by_path: dict[str, str] = {}
        for entry in self.manifest["files"]:
            p = REPO_ROOT / entry["path"]
            self.assertTrue(p.exists(), f"Missing raw file {p}")
            actual = sha256_file(p)
            self.assertEqual(actual, entry["sha256"], f"SHA-256 mismatch for {p}")
            sha_by_path[entry["path"]] = actual

        for raw_file, grp in self.df.groupby("raw_file"):
            self.assertIn(raw_file, sha_by_path)
            self.assertEqual(set(grp["raw_sha256"]), {sha_by_path[raw_file]})
            self.assertTrue(all(len(h) == 64 for h in grp["raw_sha256"]))
        self.assertTrue(self.df["source_url"].str.startswith("https://").all())

    def test_permissive_subset_and_no_nd_rows(self) -> None:
        self.assertEqual(set(self.df_perm["license_tier"]), {"permissive_attribution"})
        self.assertEqual(
            len(self.df_perm),
            int((self.df["license_tier"] == "permissive_attribution").sum()),
        )
        self.assertFalse(self.df["license"].str.contains("BY-ND", case=False, regex=False).any())
        self.assertNotIn("nz_nrc", set(self.df_perm["source"]))
        self.assertIn("nz_nrc", set(self.df["source"]))

    def test_lv_s57_exclusions_and_no_duplicate_slave_lights(self) -> None:
        lv = self.df[self.df["source"] == "lv_lja"]
        self.assertFalse(lv["original_type"].str.contains("air obstruction", case=False).any())
        self.assertFalse(lv["name"].fillna("").str.contains("Skiing", case=False).any())
        self.assertEqual(int((lv["station_type"] == "lighthouse").sum()), 18)
        self.assertGreater(int((lv["station_type"] == "buoy").sum()), 20)

    def test_disk_budget_under_650mb(self) -> None:
        total = dir_bytes(RAW_DIR) + dir_bytes(OUT_DIR)
        self.assertLessEqual(total, DISK_BUDGET_BYTES)

    def test_blinding_no_release_or_model_references_in_code(self) -> None:
        code_dir = REPO_ROOT / "pipeline" / "holdout_aids"
        for py in code_dir.glob("*.py"):
            if py.name.startswith("test_"):
                continue
            txt = py.read_text("utf-8")
            for forbidden in (
                "classified.parquet",
                "classification_model",
                "data/processed/release",
                "PharosGlobal",
                "separate/transfer",
            ):
                self.assertNotIn(forbidden, txt, f"{py.name} references {forbidden}")


if __name__ == "__main__":
    unittest.main()
