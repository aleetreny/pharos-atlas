"""Integrity, licensing, matching, and semantic negative-control tests for pipeline/auslights."""

from __future__ import annotations

import json
import unittest

import pandas as pd

from pipeline.auslights.audit_data import AUDIT_ENTRIES, EXPECTED_RAW_SHA256
from pipeline.auslights.common import (
    MAX_RAW_BYTES,
    PROC_DIR,
    RAW_DIR,
    ROOT,
    dir_size_bytes,
    normalize_whitespace,
    sha256_file,
    sha256_text,
)
from pipeline.auslights.extract import detect_pdf_license, extract_coords_from_text
from pipeline.auslights.match import ReleaseIndex, admiralty_kq_digits, haversine_km, norm_station_name

REQUIRED_COLUMNS = [
    "station_id",
    "entity_id",
    "event_type",
    "event_year",
    "source",
    "source_id",
    "source_url",
    "license",
    "evidence_sha256",
    "raw_sha256",
    "evidence",
    "open_redistribution_ok",
    "accepted",
    "reason",
]

RESTRICTED_FRL_IDS = {"F2012L00748", "F2014L00095", "F2020L01339"}
RESTRICTED_SOURCES = {"gbrmpa_hmp_frl", "shft_hmp_frl"}


class TestAuslightsUnitHelpers(unittest.TestCase):
    def test_detect_pdf_license_cc_by_4(self) -> None:
        lic, ok, _ = detect_pdf_license(
            [
                "Cover",
                "Except as otherwise specified, all material presented in this publication "
                "is provided under Creative Commons Attribution 4.0 International licence.",
            ]
        )
        self.assertTrue(ok)
        self.assertIn("CC-BY-4.0", lic)

    def test_detect_pdf_license_restrictive_gbrmpa(self) -> None:
        lic, ok, _ = detect_pdf_license(
            [
                "© Commonwealth of Australia 2012. Published by the Great Barrier Reef "
                "Marine Park Authority. This work is copyright. No part may be reproduced "
                "by any process without the prior written permission.",
            ]
        )
        self.assertFalse(ok)
        self.assertIn("GBRMPA", lic)

    def test_detect_pdf_license_restrictive_shft(self) -> None:
        lic, ok, _ = detect_pdf_license(
            [
                "Copyright © Sydney Harbour Federation Trust 2020. No part may be reproduced "
                "by any process without written permission.",
            ]
        )
        self.assertFalse(ok)
        self.assertIn("Sydney Harbour Federation Trust", lic)

    def test_extract_coords_unicode_ring_and_symbol_degree(self) -> None:
        lat, lon = extract_coords_from_text("Coordinates: 43˚ 14.3722’ S, 148˚ 00.3046’ E")
        self.assertIsNotNone(lat)
        self.assertIsNotNone(lon)
        self.assertAlmostEqual(lat, -43.239537, places=5)
        self.assertAlmostEqual(lon, 148.005077, places=5)

        lat2, lon2 = extract_coords_from_text("Latitude: 36\uf0b0 03.4780' S  Longitude: 136\uf0b0 42.3250' E")
        self.assertIsNotNone(lat2)
        self.assertIsNotNone(lon2)
        self.assertAlmostEqual(lat2, -36.057967, places=5)
        self.assertAlmostEqual(lon2, 136.705417, places=5)

    def test_admiralty_kq_digits(self) -> None:
        self.assertEqual(admiralty_kq_digits("K2010"), "2010")
        self.assertEqual(admiralty_kq_digits("Q2010"), "2010")
        self.assertEqual(admiralty_kq_digits("K2854.1"), "2854.1")
        self.assertIsNone(admiralty_kq_digits("H2576"))
        self.assertIsNone(admiralty_kq_digits(None))

    def test_haversine_zero(self) -> None:
        self.assertAlmostEqual(haversine_km(-28.6386, 153.6363, -28.6386, 153.6363), 0.0, places=9)


class TestAuslightsDataset(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.parquet_path = PROC_DIR / "events.parquet"
        if not cls.parquet_path.exists():
            raise AssertionError(f"Missing {cls.parquet_path}; run build first.")
        cls.df = pd.read_parquet(cls.parquet_path)
        cls.docs = json.loads((PROC_DIR / "documents_index.json").read_text(encoding="utf-8"))
        cls.summary = json.loads((PROC_DIR / "summary.json").read_text(encoding="utf-8"))
        cls.rel = ReleaseIndex()

    def test_raw_size_strictly_under_450mb(self) -> None:
        raw_bytes = dir_size_bytes(RAW_DIR)
        self.assertGreater(raw_bytes, 0)
        self.assertLessEqual(raw_bytes, MAX_RAW_BYTES)
        self.assertLess(raw_bytes, 450_000_000)

    def test_required_columns_and_non_nulls(self) -> None:
        for col in REQUIRED_COLUMNS:
            self.assertIn(col, self.df.columns, f"Missing required column: {col}")
        self.assertEqual(len(self.df), len(AUDIT_ENTRIES))
        self.assertEqual(self.df["claim_id"].nunique(), len(self.df))
        self.assertTrue(set(self.df["event_type"].unique()).issubset({"first_lit", "fresnel_conversion"}))
        for col in (
            "event_type",
            "event_year",
            "source",
            "source_id",
            "source_url",
            "license",
            "evidence_sha256",
            "raw_sha256",
            "evidence",
            "open_redistribution_ok",
            "accepted",
            "reason",
        ):
            self.assertEqual(int(self.df[col].isna().sum()), 0, f"Null values in {col}")

    def test_sha256_integrity_and_hash_locks(self) -> None:
        self.assertEqual(len(EXPECTED_RAW_SHA256), len(set(e.doc_id for e in AUDIT_ENTRIES)))
        for k, v in EXPECTED_RAW_SHA256.items():
            self.assertEqual(len(v), 64, f"Non-64-hex lock for {k}")
        cached_raw: dict[str, str] = {}
        for _, r in self.df.iterrows():
            ev = str(r["evidence"])
            self.assertEqual(ev, normalize_whitespace(ev))
            self.assertEqual(r["evidence_sha256"], sha256_text(ev))
            rf = str(r["raw_file"])
            if rf not in cached_raw:
                cached_raw[rf] = sha256_file(ROOT / rf)
            self.assertEqual(r["raw_sha256"], cached_raw[rf])
        self.assertEqual(self.summary["events_parquet"]["sha256"], sha256_file(self.parquet_path))

    def test_restricted_documents_excluded(self) -> None:
        by_sid = {str(d["source_id"]): d for d in self.docs}
        for rid in RESTRICTED_FRL_IDS:
            self.assertIn(rid, by_sid)
            self.assertFalse(bool(by_sid[rid]["open_redistribution_ok"]))
            self.assertIn(by_sid[rid]["source"], RESTRICTED_SOURCES)
        self.assertEqual(int(self.df["source"].isin(RESTRICTED_SOURCES).sum()), 0)
        self.assertEqual(int(self.df["source_id"].astype(str).isin(RESTRICTED_FRL_IDS).sum()), 0)
        # candidate_passages.json must also exclude prose from restricted documents.
        cp = json.loads((PROC_DIR / "candidate_passages.json").read_text(encoding="utf-8"))
        self.assertEqual(sum(1 for p in cp if p["source"] in RESTRICTED_SOURCES), 0)

    def test_accepted_rows_release_and_license_invariants(self) -> None:
        acc = self.df[self.df["accepted"]]
        self.assertGreater(len(acc), 0)
        au_df = self.rel.au_df.copy()
        au_df["_stem"] = au_df["name"].map(lambda x: norm_station_name(x).rstrip("s"))
        for _, r in acc.iterrows():
            self.assertTrue(bool(r["open_redistribution_ok"]))
            self.assertTrue(bool(r["is_subject_record"]))
            self.assertTrue(bool(r["episode_verified"]))
            self.assertNotIn(r["source"], RESTRICTED_SOURCES | {"nsw_npws"})
            self.assertTrue(pd.notna(r["station_id"]) and pd.notna(r["entity_id"]))
            sid, eid = str(r["station_id"]), str(r["entity_id"])
            rec = self.rel.verify_pair(sid, eid, require_clean_for_accept=True)
            self.assertEqual(rec.country, "AU")
            # Every accepted station must have a non-null, tight coordinate verification (<= 2 km).
            self.assertTrue(pd.notna(r["distance_km"]), f"Missing distance_km on accepted {r['claim_id']}")
            self.assertLessEqual(float(r["distance_km"]), 2.0, f"Distance > 2 km on {r['claim_id']}")
            # No other AU/bbox-NaN/country-NaN station with identical normalized name stem.
            stem = norm_station_name(rec.name).rstrip("s")
            same_stem = au_df[(au_df["station_id"] != sid) & (au_df["_stem"] == stem)]
            self.assertEqual(
                len(same_stem),
                0,
                f"Duplicate AU name stem for accepted {sid} ({rec.name}): {list(same_stem['station_id'])}",
            )

    def test_non_null_rejected_station_pairs_valid(self) -> None:
        rej_matched = self.df[(~self.df["accepted"]) & self.df["station_id"].notna()]
        for _, r in rej_matched.iterrows():
            self.assertTrue(pd.notna(r["entity_id"]))
            self.rel.verify_pair(str(r["station_id"]), str(r["entity_id"]), require_clean_for_accept=False)
        rej_null = self.df[(~self.df["accepted"]) & self.df["station_id"].isna()]
        self.assertTrue(rej_null["entity_id"].isna().all())

    def test_temporal_and_uniqueness_invariants(self) -> None:
        acc = self.df[self.df["accepted"]]
        # No duplicate (source, source_id, event_type, event_year, station_id).
        key_cols = ["source", "source_id", "event_type", "event_year", "station_id"]
        self.assertEqual(len(acc.drop_duplicates(key_cols)), len(acc))
        # No conflicting accepted first_lit years for the same station.
        fl = acc[acc["event_type"] == "first_lit"]
        self.assertTrue((fl.groupby("station_id")["event_year"].nunique() == 1).all())
        # Gabo Island corroborated identically by AMSA HMP and VIC VHD (both 1853).
        gabo = fl[fl["station_id"] == "wd:Q23073587"]
        self.assertEqual(set(gabo["source"]), {"amsa_hmp_frl", "vic_vhd"})
        self.assertEqual(set(int(y) for y in gabo["event_year"]), {1853})
        # first_lit < fresnel_conversion whenever a station has both accepted.
        fc = acc[acc["event_type"] == "fresnel_conversion"]
        fl_map = fl.groupby("station_id")["event_year"].min().to_dict()
        for _, r in fc.iterrows():
            sid = str(r["station_id"])
            if sid in fl_map:
                self.assertLess(int(fl_map[sid]), int(r["event_year"]))

    def test_negative_semantic_and_identity_controls(self) -> None:
        by_cid = self.df.set_index("claim_id")
        must_reject = [
            "aus:amsa_hmp_frl:F2023L01287:first_lit:1879:currie_xref",
            "aus:vic_vhd:1693:first_lit:1902",
            "aus:amsa_hmp_frl:F2023L01286:first_lit:1862",
            "aus:amsa_hmp_frl:F2023L01286:fresnel_conversion:1862",
            "aus:vic_vhd:4942:fresnel_conversion:1913",
            "aus:amsa_hmp_frl:F2021L01587:first_lit:1889",
            "aus:amsa_hmp_frl:F2022L01056:first_lit:1896",
            "aus:amsa_hmp_frl:F2022L01461:first_lit:1889",
            "aus:amsa_hmp_frl:F2023L01231:first_lit:1899",
            "aus:amsa_hmp_frl:F2022L00967:fresnel_conversion:1946",
            "aus:nsw_npws:barrenjoey_lighthouse:first_lit:1881",
            "aus:amsa_hmp_frl:F2024L00074:first_lit:1882",
            "aus:amsa_hmp_frl:F2024L00074:first_lit:1887",
            "aus:amsa_hmp_frl:F2023L00060:first_lit:1846",
            "aus:amsa_hmp_frl:F2024L00163:first_lit:1875",
            "aus:amsa_hmp_frl:F2024L00073:first_lit:1908",
            "aus:amsa_hmp_frl:F2024L00072:first_lit:1909",
            "aus:vic_vhd:149742:first_lit:1859",
            "aus:amsa_hmp_frl:F2020L01547:first_lit:1880",
            "aus:qld_qhr:600772:first_lit:1864",
            "aus:qld_qhr:602784:first_lit:1886",
            "aus:qld_qhr:602784:first_lit:1895",
        ]
        for cid in must_reject:
            self.assertIn(cid, by_cid.index, f"Missing negative control {cid}")
            self.assertFalse(bool(by_cid.loc[cid, "accepted"]), f"Must be rejected: {cid}")

        # Split/ambiguous release-identity rows must keep station_id/entity_id null.
        must_be_null_id = [
            "aus:amsa_hmp_frl:F2023L00060:first_lit:1846",
            "aus:amsa_hmp_frl:F2024L00163:first_lit:1875",
            "aus:amsa_hmp_frl:F2024L00073:first_lit:1908",
            "aus:amsa_hmp_frl:F2024L00072:first_lit:1909",
            "aus:amsa_hmp_frl:F2023L01231:first_lit:1899",
            "aus:amsa_hmp_frl:F2022L01056:first_lit:1896",
            "aus:vic_vhd:149742:first_lit:1859",
        ]
        for cid in must_be_null_id:
            self.assertTrue(pd.isna(by_cid.loc[cid, "station_id"]), f"Expected null station_id on {cid}")
            self.assertTrue(pd.notna(by_cid.loc[cid, "candidate_station_ids"]))


if __name__ == "__main__":
    unittest.main()
