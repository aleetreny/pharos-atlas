"""Offline verification against the release and the page review."""

import json
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from pipeline.fr_optics import build as fr


class TestReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.books = fr.volumes()
        cls.data = fr.inputs()
        cls.events = fr.build(cls.books, **cls.data)
        cls.kept = cls.events[cls.events.accepted]

    def test_source_chain(self):
        hashes = {b["path"]: fr.sha(Path(b["path"])) for b in self.books.values()}
        for row in self.events.itertuples():
            self.assertEqual(row.raw_sha256, hashes[row.raw_path])
            self.assertEqual(fr.digest(row.evidence), row.evidence_sha256)
            for ref in json.loads(row.supporting_sources):
                self.assertEqual(ref["raw_sha256"], hashes[ref["raw_path"]])
        self.assertFalse(self.events.scan_redistribution.any())
        self.assertFalse(self.events.treatment_eligible.any())
        self.assertTrue(self.events.accepted.equals(self.events.open_redistribution_ok))
        with (
            patch.object(fr, "sha", return_value="0" * 64),
            self.assertRaises(ValueError),
        ):
            fr.volumes()

    def test_known_conversions(self):
        changes = self.kept[self.kept.event_type.eq("fresnel_conversion")]
        self.assertEqual(
            dict(zip(changes.label, changes.observed_period, strict=True)),
            {
                "Saint-Mathieu": "1835-06-15",
                "Cayeux": "1835-12-01",
                "Chassiron": "1836-12-01",
                "La Hève": "1845-08",
                "Port-Haliguen": "1856-08-01",
            },
        )
        self.assertEqual(
            changes.loc[changes.date_iso.isna(), "label"].tolist(), ["La Hève"]
        )
        self.assertTrue(changes.prior_optic_basis.notna().all())
        self.assertTrue(changes.co_interventions.notna().all())
        self.assertEqual(len(self.kept), 32)
        self.assertEqual(self.kept.station_id.nunique(), 31)
        self.assertEqual(self.kept.date_iso.count(), 31)
        self.assertEqual(
            set(self.events.loc[~self.events.accepted, "label"]),
            {
                "Fécamp north jetty",
                "Héaux de Bréhat",
                "Plateau du Four",
                "Barfleur Gatteville",
                "Cap de la Hague",
                "Ploumanach",
            },
        )

    def test_census_chronology(self):
        c = self.data["census"].copy()
        self.assertNotIn("TYPE_1825", c)
        c["TYPE_1825"] = "Lenticular"
        states = fr.chronology(c, "1863_25", 1835, True, "3rd")
        self.assertNotIn(1825, states)
        for k in ("1863_131", "1863_25"):
            c.loc[c.ID_FLAN.eq(k), "TYPE_1800"] = "Lenticular"
            with self.assertRaises(ValueError):
                fr.chronology(c, k, 1835, True, "2nd")
        with self.assertRaises(ValueError):
            fr.chronology(c, "1863_158", 1856, False, "4th")

    def test_reject_drift(self):
        row = self.data["reviews"][0]
        key = row["station_id"]
        for change in [
            {"prior": ""},
            {"when": "1835-02-29"},
            {"support": ""},
            {"pages": "999"},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                fr.build(self.books, **{**self.data, "reviews": [{**row, **change}]})
        for table, column, value in [
            ("stations", "code_conflict", True),
            ("stations", "count_default", False),
            ("stations", "name", "other"),
            ("stations", "lon", 0.0),
            ("membership", "representative", False),
            ("stations", "year_fresnel_upgrade", 1835),
        ]:
            altered = self.data[table].copy()
            altered.loc[altered.station_id.eq(key), column] = value
            with self.subTest(column=column), self.assertRaises(ValueError):
                fr.build(self.books, **{**self.data, table: altered, "reviews": [row]})

    def test_duplicate(self):
        row = self.data["reviews"][0]
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            fr.build(self.books, **{**self.data, "reviews": [row, row]})
        claims = pd.DataFrame(
            [{"station_id": row["station_id"], "event_type": "fresnel_conversion"}]
        )
        with self.assertRaisesRegex(ValueError, "Existing episode"):
            fr.build(self.books, **{**self.data, "reviews": [row], "claims": claims})


if __name__ == "__main__":
    unittest.main()
