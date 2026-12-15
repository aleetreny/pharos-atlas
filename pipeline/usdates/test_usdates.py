"""Verification and regression tests for pipeline.usdates and events.parquet."""

from __future__ import annotations

import json
import re
import unittest

import pandas as pd

from pipeline.usdates.audit_uscg_rights import (
    ENTRY_CREDIT_RE,
    PAGE_WIDE_PATTERNS,
    audit_all_uscg_pages,
    html_to_text,
    split_html_entries,
)
from pipeline.usdates.build import REQUIRED_COLUMNS
from pipeline.usdates.common import (
    MAX_NEW_DOWNLOAD_BYTES,
    PROC_USDATES,
    RAW_USDATES,
    ROOT,
    VALID_EVENT_TYPES,
    clean_whitespace,
    existing_federal_keys,
    load_release_reference,
    representative_entity_map,
    sha256_file,
    sha256_text,
)

BANNED_HEADER_RE = re.compile(
    r"(?:Year\s+Station\s+Established\s*:|Year\s+Current\s+Tower\(s\)\s+First\s+Lit\s*:|"
    r"Year\s+Existing\s+Historic\s+Tower\s+Constructed|Original\s+Lens\s*:|"
    r"Station\s+Established\s*:|steamer['’]s\s+lens)",
    re.I,
)


class TestUsDatesOutput(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.parquet_path = PROC_USDATES / "events.parquet"
        cls.summary_path = PROC_USDATES / "summary.json"
        cls.manifest_path = PROC_USDATES / "manifest.json"
        assert cls.parquet_path.is_file(), "Run python -m pipeline.usdates.build first"
        cls.df = pd.read_parquet(cls.parquet_path)
        cls.summary = json.loads(cls.summary_path.read_text(encoding="utf-8"))
        cls.manifest = json.loads(cls.manifest_path.read_text(encoding="utf-8"))
        cls.stations, cls.membership, cls.event_claims, cls.chronicle_proj = load_release_reference()
        cls.rep_map = representative_entity_map(cls.membership)
        cls.valid_sids = set(cls.stations["station_id"].astype(str))
        cls.existing = existing_federal_keys(cls.stations, cls.event_claims, cls.chronicle_proj)

    def test_required_columns_and_types(self) -> None:
        for col in REQUIRED_COLUMNS:
            self.assertIn(col, self.df.columns, f"Missing required column {col}")
        self.assertEqual(str(self.df["open_redistribution_ok"].dtype), "bool")
        self.assertEqual(str(self.df["accepted"].dtype), "bool")
        self.assertEqual(str(self.df["third_party_flag"].dtype), "bool")
        self.assertTrue(set(self.df["event_type"].unique()).issubset(set(VALID_EVENT_TYPES)))
        self.assertEqual(self.df["source_id"].nunique(), len(self.df))

    def test_hashes_match_evidence_and_disk(self) -> None:
        file_sha_cache: dict[str, str] = {}
        for _, r in self.df.iterrows():
            ev = str(r["evidence"])
            self.assertTrue(len(ev.strip()) > 0, r["source_id"])
            self.assertEqual(str(r["evidence_sha256"]), sha256_text(ev), r["source_id"])
            raw_rel = str(r["raw_path"])
            raw_abs = ROOT / raw_rel
            self.assertTrue(raw_abs.is_file(), f"Missing raw file {raw_abs}")
            if raw_rel not in file_sha_cache:
                file_sha_cache[raw_rel] = sha256_file(raw_abs)
            self.assertEqual(str(r["raw_sha256"]), file_sha_cache[raw_rel], r["source_id"])
            self.assertIn(raw_rel, self.manifest["referenced_raw_inputs"])
            self.assertEqual(
                self.manifest["referenced_raw_inputs"][raw_rel]["sha256"],
                file_sha_cache[raw_rel],
            )
        self.assertEqual(
            self.manifest["outputs"]["data/processed/usdates/events.parquet"]["sha256"],
            sha256_file(self.parquet_path),
        )

    def test_accepted_invariants_and_zero_overlap_with_release(self) -> None:
        acc = self.df[self.df["accepted"]]
        self.assertGreaterEqual(len(acc), 40)
        seen_pairs: set[tuple[str, str]] = set()
        for _, r in acc.iterrows():
            sid_key = str(r["source_id"])
            self.assertTrue(bool(r["open_redistribution_ok"]), sid_key)
            self.assertFalse(bool(r["third_party_flag"]), sid_key)
            self.assertTrue(pd.notna(r["station_id"]), sid_key)
            self.assertTrue(pd.notna(r["entity_id"]), sid_key)
            sid = str(r["station_id"])
            eid = str(r["entity_id"])
            self.assertIn(sid, self.valid_sids, sid_key)
            self.assertEqual(eid, self.rep_map[sid], sid_key)
            et = str(r["event_type"])
            yr = int(r["event_year"])
            self.assertTrue(1716 <= yr <= 1980, sid_key)
            pair = (sid, et)
            self.assertNotIn(pair, seen_pairs, f"Duplicate accepted {pair}")
            seen_pairs.add(pair)
            self.assertNotIn(pair, self.existing["claim_station_types"], sid_key)
            self.assertNotIn(pair, self.existing["projected_station_types"], sid_key)
            self.assertNotIn((sid, et, yr), self.existing["claim_triples"], sid_key)
            self.assertIsNone(BANNED_HEADER_RE.search(str(r["evidence"])), sid_key)
            self.assertNotIn("est", str(r["reason"]).lower().split("_"))

    def test_non_null_quarantined_entity_ids_are_representatives(self) -> None:
        for _, r in self.df.iterrows():
            if pd.notna(r["station_id"]):
                sid = str(r["station_id"])
                self.assertIn(sid, self.valid_sids)
                self.assertEqual(str(r["entity_id"]), self.rep_map[sid])
            else:
                self.assertTrue(pd.isna(r["entity_id"]))
                self.assertFalse(bool(r["accepted"]))

    def test_accepted_uscg_entries_free_of_third_party_credits(self) -> None:
        acc_uscg = self.df[self.df["accepted"] & (self.df["source"] == "uscg_historian_wayback")]
        self.assertGreaterEqual(len(acc_uscg), 1)
        for _, r in acc_uscg.iterrows():
            raw = (ROOT / str(r["raw_path"])).read_text(encoding="utf-8", errors="replace")
            full_txt = html_to_text(raw)
            for label, rx in PAGE_WIDE_PATTERNS:
                self.assertIsNone(rx.search(full_txt), f"{r['source_id']} hit {label}")
            entries = split_html_entries(raw)
            needle = clean_whitespace(str(r["evidence"]))
            matched = [e for e in entries if needle in e["body"]]
            self.assertTrue(len(matched) >= 1, r["source_id"])
            for e in matched:
                self.assertIsNone(ENTRY_CREDIT_RE.search(e["body"]), r["source_id"])

    def test_accepted_html_txt_quotes_match_raw_verbatim(self) -> None:
        acc_txt = self.df[self.df["accepted"] & self.df["verification_method"].isin(["html", "txt"])]
        for _, r in acc_txt.iterrows():
            raw = (ROOT / str(r["raw_path"])).read_text(encoding="utf-8", errors="replace")
            norm = html_to_text(raw) if r["verification_method"] == "html" else clean_whitespace(raw)
            self.assertIn(clean_whitespace(str(r["evidence"])), norm, r["source_id"])

    def test_third_party_rows_never_open_or_accepted(self) -> None:
        tp = self.df[self.df["third_party_flag"]]
        self.assertGreaterEqual(len(tp), 5)
        self.assertTrue((~tp["accepted"]).all())
        self.assertTrue((~tp["open_redistribution_ok"]).all())

    def test_download_cap_and_blocked_403_logged(self) -> None:
        total = sum(p.stat().st_size for p in RAW_USDATES.rglob("*") if p.is_file())
        self.assertLess(total, MAX_NEW_DOWNLOAD_BYTES)
        probes = self.summary["blocked_probes"]
        self.assertTrue(any(p.get("http_status") == 403 and p.get("posture") == "respected_not_bypassed" for p in probes))

    def test_uscg_rights_audit_completeness(self) -> None:
        audit = audit_all_uscg_pages()
        self.assertEqual(audit["total_uscg_html_pages"], 32)
        self.assertEqual(audit["legacy_uscg_claim_count"], 30)
        self.assertNotIn("block_not_found", audit["legacy_uscg_claim_counts"])
        self.assertEqual(len(audit["page_wide_third_party_pages"]), 8)
        self.assertEqual(len(audit["clean_no_text_credit_pages"]), 8)
        self.assertEqual(len(audit["mixed_entry_level_pages"]), 16)

    def test_golden_accepted_and_quarantined_cases(self) -> None:
        acc_idx = {
            (str(r["station_id"]), str(r["event_type"])): int(r["event_year"])
            for _, r in self.df[self.df["accepted"]].iterrows()
        }
        expected_accepted = {
            ("wd:Q7417304", "first_lit"): 1764,         # Sandy Hook
            ("wd:Q7417304", "fresnel_conversion"): 1857,
            ("wd:Q79273554", "first_lit"): 1792,        # Old Cape Henry
            ("wd:Q79273554", "fresnel_conversion"): 1857,
            ("wd:Q2105290", "fresnel_conversion"): 1854,  # Portsmouth Harbor (Dec 29, 1854)
            ("wd:Q2105159", "fresnel_conversion"): 1855,  # Portland Head (Jan 3, 1855)
            ("wd:Q7545272", "fresnel_conversion"): 1855,  # Smith Point
            ("wd:Q5464053", "fresnel_conversion"): 1855,  # Fog Point
            ("wd:Q5178935", "fresnel_conversion"): 1855,  # Cove Point
            ("wd:Q6505839", "fresnel_conversion"): 1855,  # Lazaretto Point
            ("wd:Q7195628", "fresnel_conversion"): 1855,  # Piney Point
            ("wd:Q7420934", "fresnel_conversion"): 1854,  # Sapelo Island
            ("wd:Q6755249", "fresnel_conversion"): 1858,  # Marblehead OH
            ("wd:Q7797819", "fresnel_conversion"): 1858,  # Three Sisters of Nauset
            ("wd:Q5250673", "first_lit"): 1855,         # Deepwater Shoals VA
            ("wd:Q4669685", "first_lit"): 1857,         # Absecon NJ (corrects p571=1856)
            ("wd:Q5696191", "first_lit"): 1894,         # Heceta Head OR (corrects p571=1892)
            ("wd:Q4954459", "first_lit"): 1896,         # Braddock Point NY
            ("wd:Q4905043", "first_lit"): 1896,         # Big Bay Point MI
            ("wd:Q7439903", "first_lit"): 1896,         # Sea Girt NJ
            ("wd:Q7207940", "first_lit"): 1901,         # Point Arguello CA
            ("wd:Q5476370", "first_lit"): 1878,         # Fowey Rocks FL
        }
        for k, yr in expected_accepted.items():
            self.assertEqual(acc_idx.get(k), yr, f"Missing/wrong accepted golden case {k}")

        by_sid_key = {str(r["source_id"]): r for _, r in self.df.iterrows()}
        for qkey in [
            "ia:lighthousesother00unit:sentinel_island",
            "nps:cabr_lighthouses:old_point_loma_quarantined",
            "uscg_hist:LHME:page_wide_notice_sample",
            "lhb_1855:app12_p357:greenbury_point",
            "lhb_1855:app12_p357:concord_point",
            "lhb_1901:d12_p195:point_montara",
            "nps:asis_assateague:first_lit_dup",
            "cg232:navesink:fresnel_1841",
            "lhb_1855:app12_p357:thomas_point",
            "lhb_1891:d5_p87_88:newport_news_middle_ground",
            "cg232:morris_island:lens_1858",
            "lhb_1893:d12_p167:table_bluff",
            "lhb_1897:d11_p156:forty_mile_point",
            "cg232:cape_henry_new:first_lit_1881",
        ]:
            self.assertIn(qkey, by_sid_key)
            self.assertFalse(bool(by_sid_key[qkey]["accepted"]), f"{qkey} must be quarantined")


if __name__ == "__main__":
    unittest.main()
