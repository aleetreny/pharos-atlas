"""Regression checks against the reviewed source snapshots, without network access."""
import hashlib
import json
import unittest
from collections import Counter
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from . import build as b


class CrownLights(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table = pq.read_table(b.OUT/"events.parquet")
        cls.rows = cls.table.to_pylist()
        cls.selected = [r for r in cls.rows if r["accepted"]]
        cls.rejected = [r for r in cls.rows if not r["accepted"]]
        cls.stations = b.station_index()
        cls.chosen = {r["label"]: r for r in cls.selected}

    def test_offline_reproduction(self):
        self.assertEqual(b.build(), self.rows)
        meta = json.loads((b.OUT/"audit.json").read_text())
        for name, expected in meta["output_sha256"].items():
            self.assertEqual(b.sha(b.OUT/name), expected)
        self.assertEqual(meta["source_bytes"], sum(f["bytes"] for f in b.LOCK.values()))
        self.assertLess(meta["source_bytes"], 300_000_000)

    def test_hashes_and_scope(self):
        hashes = {}
        for r in self.rows:
            self.assertEqual(r["evidence_sha256"], hashlib.sha256(r["evidence"].encode()).hexdigest())
            self.assertTrue(r["assessment"] and r["source_url"].startswith("https://"))
            for path, sha in zip([r["raw_file"], *r["other_raw_files"]],
                                 [r["raw_sha256"], *r["other_raw_sha256"]], strict=True):
                if path not in hashes:
                    hashes[path] = b.sha(Path(path))
                self.assertEqual(hashes[path], sha)
            self.assertEqual(len(r["other_sources"]), len(r["other_raw_files"]))
        self.assertEqual(Counter(r["raw_scope"] for r in self.selected),
                         {"full_response": 32, "indexed_excerpt": 10})

    def test_release_representatives(self):
        self.assertEqual(Counter(r["country"] for r in self.rows), {"NZ": 44, "CA": 25})
        self.assertEqual(Counter(r["country"] for r in self.selected), {"NZ": 30, "CA": 12})
        self.assertEqual(len({r["station_id"] for r in self.selected}), 42)
        self.assertEqual(len({(r["source"], r["source_id"]) for r in self.rows}), len(self.rows))
        for r in self.selected:
            s = self.stations[r["station_id"]]
            self.assertEqual(s["entity_id"], r["entity_id"])
            self.assertEqual(r["candidate_station_ids"], [s["station_id"]])
            self.assertTrue(s["count_default"] and not s["code_conflict"])
            self.assertEqual(r["event_type"], "first_lit")
            self.assertIn(str(r["event_year"]), r["evidence"])
            self.assertIn(s["year_first_lit"], (None, r["event_year"]))
        for r in self.rejected:
            self.assertIsNone(r["station_id"])
            self.assertIsNone(r["entity_id"])
            self.assertNotEqual(r["reason"], "accept")

    def test_rights_and_public_projection(self):
        facts = pq.read_table(b.OUT/"facts.parquet")
        for key in ("accepted", "open_redistribution_ok"):
            self.assertEqual(self.table.schema.field(key).type, pa.bool_())
        self.assertFalse({"evidence", "raw_file", "assessment", "station_lat", "station_lon",
                          "other_raw_files", "candidate_station_ids"}.intersection(facts.column_names))
        self.assertEqual(facts.to_pylist(), [{k: r[k] for k in facts.column_names} for r in self.selected])
        self.assertEqual(sum(r["license"].startswith("Facts only") for r in self.selected), 24)
        for r in self.rows:
            self.assertEqual(r["rights_scope"], "isolated_event_facts_only")
            self.assertEqual(r["open_redistribution_ok"], r["accepted"])
            self.assertFalse(r["causal_eligible"])

    def test_geography(self):
        for r in self.selected:
            if r["country"] == "CA":
                self.assertTrue(r["position_ref_id"].startswith("CCG_"))
                self.assertLessEqual(r["position_distance_m"], 200)
                self.assertEqual(r["position_ref_license_url"], b.CCG_TERMS)
        self.assertEqual({r["label"] for r in self.selected if (r["position_distance_m"] or 0) > 2300},
                         {"Centre Island", "Cape Foulwind"})
        self.assertEqual(self.chosen["French Pass"]["station_id"], "wd:Q1257831")
        self.assertEqual(self.chosen["Akaroa Head"]["station_id"], "nga:111-5284")
        self.assertEqual(self.chosen["Portland Island"]["station_id"], "nga:111-4488")
        self.assertFalse({"Carmanah Point", "East Cape", "Pencarrow Head", "Stephens Island",
                          "Brothers", "Cape Saunders"}.intersection(self.chosen))

    def test_edition_alignment_and_replacements(self):
        tables = b.archive_tables()
        self.assertIn(("East Cape", 1878), tables[1914])
        self.assertIn(("Kaipara Head", 1877), tables[1914])
        self.assertEqual(self.chosen["Kaipara Head"]["event_year"], 1884)
        self.assertTrue(all(("Cape Foulwind", 1876) in entries for entries in tables.values()))
        self.assertEqual(self.chosen["Cape Foulwind"]["event_year"], 1876)
        self.assertEqual(self.chosen["Louisbourg"]["event_year"], 1734)
        self.assertEqual(self.chosen["East Ironbound Island"]["event_year"], 1871)
        self.assertEqual(self.chosen["Puysegur Point"]["event_year"], 1879)
        discarded = {(r["label"], r["event_year"]) for r in self.rejected}
        self.assertTrue({("Cape Foulwind", 1874), ("Cape Foulwind", 1926), ("Louisbourg", 1924),
                         ("Puysegur Point", 1987)} <= discarded)

    def test_optics(self):
        lenses = [r for r in self.rows if r["event_type"] == "fresnel_conversion"]
        self.assertEqual(Counter(r["reason"] for r in lenses),
                         {"new_tower": 3, "original_optic": 2, "unspecified_optic": 2})
        self.assertFalse(any(r["accepted"] for r in lenses))
        self.assertTrue(next(r["co_new_tower"] for r in lenses if r["label"] == "Fort Amherst"))

    def test_unqualified_or_conflicting_date_fails(self):
        r = next(r for r in b.review("nz") if r["label"] == "Cape Brett")
        for text in ("Established in 1910", "Erected in 1910", "First lit in 1909",
                     "Commissioned in 1910", "Relit in 1910"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                b.event(self.stations, "NZ", r, "nz-brett.html", {}, text, "test")
        key = r["stations"]
        with self.assertRaisesRegex(ValueError, "date conflict"):
            b.event({key: dict(self.stations[key], year_first_lit=1909)}, "NZ", r,
                    "nz-brett.html", {}, "First lit in 1910", "test")


if __name__ == "__main__":
    unittest.main()
