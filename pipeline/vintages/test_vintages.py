"""Unit, integration, license-separation, anti-proximity-fallacy, and provenance tests for pipeline/vintages."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import pandas as pd

from pipeline.vintages.compare import (
    PERMISSIVE_TIERS,
    classify_match,
    evaluate_char_agreement,
    extract_text_sectors,
    haversine_m,
    name_similarity,
    normalize_admiralty,
    parse_iala_signature,
)
from pipeline.vintages.fetch import OUT_DIR, RAW_DIR, sha256_file


class TestParsersAndMatchers(unittest.TestCase):
    def test_admiralty_normalization(self) -> None:
        self.assertEqual(normalize_admiralty("B2219.0"), "B2219")
        self.assertEqual(normalize_admiralty("  h 0033.40 "), "H0033.4")
        self.assertEqual(normalize_admiralty("INT D1234"), "D1234")
        self.assertIsNone(normalize_admiralty(None))
        self.assertIsNone(normalize_admiralty("12345"))

    def test_iala_signature_glued_and_finnish_typo(self) -> None:
        s1 = parse_iala_signature("FlW 6s")
        self.assertEqual(s1["rhythm"], "Fl")
        self.assertEqual(s1["period_s"], 6.0)
        self.assertEqual(s1["colors"], "W")

        s2 = parse_iala_signature("FI (2) 12 s W")
        self.assertEqual(s2["rhythm"], "Fl")
        self.assertEqual(s2["period_s"], 12.0)
        self.assertEqual(s2["colors"], "W")

        s3 = parse_iala_signature("Dir.Oc.W.R.G.\nperiod 4s")
        self.assertEqual(s3["rhythm"], "Oc")
        self.assertEqual(s3["period_s"], 4.0)
        self.assertEqual(s3["colors"], "GRW")

        # Missing reference characteristic must yield insufficient_data, never False mismatch
        rm, pdiff, cm, agr = evaluate_char_agreement(s1, {"rhythm": None, "period_s": None, "colors": ""})
        self.assertIsNone(rm)
        self.assertIsNone(pdiff)
        self.assertIsNone(cm)
        self.assertEqual(agr, "insufficient_data")

    def test_sector_text_extraction(self) -> None:
        arcs = extract_text_sectors("W. 045°-120°, R. 120°-205°, Obscured 205°-045°.")
        self.assertEqual(len(arcs), 2)
        self.assertEqual(arcs[0], (45.0, 120.0, "W"))
        self.assertEqual(arcs[1], (120.0, 205.0, "R"))

    def test_anti_proximity_fallacy(self) -> None:
        # Mere proximity (15 m) with unrelated names and missing optical signature MUST NOT confirm identity
        tier, confirmed, _ = classify_match(
            adm_match=False,
            dist_m=15.0,
            second_gap_m=500.0,
            name_seq=0.15,
            sig_jacc=0.0,
            shared_sig_tok=0,
            g_sig={"rhythm": "Fl", "period_s": 5.0, "colors": "W"},
            r_sig={"rhythm": None, "period_s": None, "colors": ""},
            g_focal=20.0,
            r_focal=None,
            g_range=10.0,
            r_range=None,
            tie_competing_name=False,
        )
        self.assertEqual(tier, "proximity_only_unverified")
        self.assertFalse(confirmed)

        # Far Admiralty ID (> 2 km) MUST be flagged as admiralty_id_far_mismatch and NOT auto-confirmed
        tier2, confirmed2, _ = classify_match(
            adm_match=True,
            dist_m=12500.0,
            second_gap_m=5000.0,
            name_seq=0.90,
            sig_jacc=1.0,
            shared_sig_tok=2,
            g_sig={"rhythm": "Fl", "period_s": 5.0, "colors": "W"},
            r_sig={"rhythm": "Fl", "period_s": 5.0, "colors": "W"},
            g_focal=20.0,
            r_focal=20.0,
            g_range=10.0,
            r_range=10.0,
            tie_competing_name=False,
        )
        self.assertEqual(tier2, "admiralty_id_far_mismatch")
        self.assertFalse(confirmed2)

    def test_name_similarity_bilingual(self) -> None:
        seq, jacc, shared = name_similarity("Utgrynnan.", "Utgrynnan / Utgrynnan")
        self.assertGreaterEqual(seq, 0.99)
        self.assertGreaterEqual(shared, 1)

    def test_haversine_sanity(self) -> None:
        # ~111.2 km per degree of latitude
        d = haversine_m(50.0, 0.0, 51.0, 0.0)
        self.assertTrue(110_500 < d < 112_000)


class TestOutputsProvenanceAndInvariants(unittest.TestCase):
    def test_raw_manifest_sha256_and_disk_budget(self) -> None:
        manifest = json.loads((OUT_DIR / "raw_manifest.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(manifest["file_count"], 15)
        for entry in manifest["files"]:
            p = Path(entry["path"])
            self.assertTrue(p.exists(), f"Missing raw file {p}")
            self.assertEqual(sha256_file(p), entry["sha256"], f"SHA-256 mismatch for {p}")

        # Verify total new storage across data/{raw,processed}/vintages is well below 2 GB cap
        total_bytes = sum(
            p.stat().st_size
            for base in (RAW_DIR, OUT_DIR)
            for p in base.rglob("*")
            if p.is_file()
        )
        self.assertLess(total_bytes, 2 * 1024**3, f"Disk usage {total_bytes} exceeds 2 GB cap")

    def test_new_catalogs_coordinates_and_licenses(self) -> None:
        df = pd.read_parquet(OUT_DIR / "new_catalogs.parquet")
        self.assertGreater(len(df), 12_000)
        self.assertEqual(set(df["source"].unique()), {"fr_shom_balisage", "fi_vayla", "nl_rws"})
        self.assertTrue(df["lat"].between(-90, 90).all())
        self.assertTrue(df["lon"].between(-180, 180).all())
        # Verify Caribbean Netherlands longitude sign fix (Bonaire/St. Eustatius in Western Hemisphere)
        bq = df[df["country"] == "BQ"]
        self.assertEqual(len(bq), 6)
        self.assertTrue((bq["lon"] < -60.0).all())
        # All 3 new catalogs must be permissive open government licenses
        self.assertTrue(set(df["license_tier"].unique()).issubset(PERMISSIVE_TIERS))

    def test_light_diffs_1_to_1_and_anti_proximity_invariants(self) -> None:
        lights = pd.read_parquet("data/processed/global/lights.parquet")
        diffs = pd.read_parquet(OUT_DIR / "light_diffs_by_id.parquet")
        self.assertEqual(len(diffs), len(lights))
        self.assertTrue(diffs["light_id"].is_unique)
        self.assertEqual(set(diffs["light_id"]), set(lights["light_id"]))

        # Anti-proximity-fallacy invariant: proximity_only_unverified NEVER has identity_confirmed=True or confirmed_active
        prox = diffs[diffs["op_match_tier"] == "proximity_only_unverified"]
        self.assertGreater(len(prox), 0)
        self.assertFalse(prox["op_identity_confirmed"].any())
        self.assertTrue((prox["vigencia_status"] != "confirmed_active_corroborated").all())
        # Field diffs MUST be null when identity is not confirmed
        unconf = diffs[~diffs["op_identity_confirmed"]]
        self.assertTrue(unconf["op_focal_diff_m"].isna().all())
        self.assertTrue(unconf["op_range_diff_nm"].isna().all())
        self.assertTrue(unconf["op_char_agreement"].isna().all())

        # Strict license separation invariant: perm_* columns MUST NEVER contain noncommercial/sharealike/restricted
        perm_tiers = set(diffs["perm_ref_license_tier"].dropna().unique())
        self.assertTrue(perm_tiers.issubset(PERMISSIVE_TIERS), f"Leaked non-permissive tier: {perm_tiers}")
        perm_sources = set(diffs["perm_ref_source"].dropna().unique())
        self.assertNotIn("es_ihm", perm_sources)
        self.assertNotIn("se_fyrwiki", perm_sources)
        self.assertNotIn("us_uslhs_lenses", perm_sources)

    def test_unseen_references_integrity(self) -> None:
        unseen = pd.read_parquet(OUT_DIR / "unseen_national_references.parquet")
        diffs = pd.read_parquet(OUT_DIR / "light_diffs_by_id.parquet")
        self.assertGreater(len(unseen), 30_000)
        self.assertTrue(unseen["lat"].between(-90, 90).all())
        self.assertTrue(unseen["lon"].between(-180, 180).all())
        # Ensure zero overlap between corroborated op matches and unseen references
        matched_pairs = set(
            zip(
                diffs.loc[diffs["op_identity_confirmed"], "op_ref_source"],
                diffs.loc[diffs["op_identity_confirmed"], "op_ref_source_id"],
            )
        )
        unseen_pairs = set(zip(unseen["source"], unseen["source_id"]))
        self.assertEqual(len(matched_pairs & unseen_pairs), 0)


if __name__ == "__main__":
    unittest.main()
