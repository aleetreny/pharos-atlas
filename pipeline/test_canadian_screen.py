"""Check the evidence boundaries of the Canadian concordance."""

import unittest
import pandas as pd
from pipeline.canadian_screen import (
    INQUIRIES,
    REGISTER,
    REVIEW,
    ROOT,
    concordance,
    verify,
)


class CanadianScreen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.refs = pd.read_parquet(ROOT / "references.parquet").set_index("record_uid")
        cls.links = pd.read_parquet(ROOT / "links.parquet")
        cls.overlap = pd.read_parquet(ROOT / "overlap.parquet")
        cls.early = cls.refs.loc[lambda a: a.hearing_precedes_loss]

    def test_lost_precision(self):
        self.assertEqual(len(self.early), 4)
        self.assertTrue(
            self.early[["loss_day", "hearing_day", "year"]].isna().all().all()
        )
        self.assertTrue(
            pd.isna(self.refs.loc["ca_marine_1909_p21:inq:001", "loss_day"])
        )
        self.assertTrue(
            self.refs[self.refs.incident_date_precision.ne("day")].loss_day.isna().all()
        )

    def test_stranding_clocks_only(self):
        x = self.refs.stranding_clock.dropna()
        self.assertEqual(set(x), {"02:44", "08:40", "12:18"})
        self.assertNotIn("ca_marine_1909_p21:inq:003", x.index)
        self.assertTrue(
            self.refs.loc[x.index].clock_role.eq("incident_stranding").all()
        )
        self.assertEqual(self.refs.loc[x.index].loss_day.count(), 2)

    def test_conflicts_retained(self):
        c = self.links[self.links.scan_day_conflict]
        self.assertEqual(c.difference_days.tolist(), [1, 1, -1, 1, 1])
        self.assertTrue(c.register_uid.str.contains("wreck").all())
        self.assertFalse(c.confirmed_identity.any())
        self.assertEqual(int(self.links.multiple_inquiries.sum()), 4)
        self.assertEqual(int(self.links.difference_days.notna().sum()), 46)

    def test_wrong_scan(self):
        review = pd.read_csv(REVIEW)
        review.loc[0, "register_pdf_page"] += 1
        with self.assertRaisesRegex(ValueError, "scan review"):
            concordance(pd.read_parquet(INQUIRIES), pd.read_parquet(REGISTER), review)

    def test_tentative_pairs(self):
        verify(ROOT)
        self.assertFalse(self.overlap.identity_confirmed.any())
        self.assertFalse(self.overlap.duplicated(["record_uid", "reference_id"]).any())
        x = self.overlap.set_index("reference_id")
        self.assertEqual(x.loc["ca_ns_shipwrecks:2603", "difference_days"], -14)
        self.assertEqual(x.loc["ca_ns_shipwrecks:3422", "difference_days"], 0)
        self.assertFalse(self.refs.loc[self.overlap.record_uid].duplicate.any())
