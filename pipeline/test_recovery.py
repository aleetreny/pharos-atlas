"""Guard against evaluating the station triage on curated outcomes or training images."""

import unittest
import pandas as pd
from pipeline.media_coverage import recovery_test


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        self.files = pd.DataFrame(
            {
                "station_id": list("abcd"),
                "sha1": list("ABCD"),
                "thumb_sha256": list("1234"),
                "stratum": ["dated", "other"] * 2,
                "country": ["FR", "CA", "AU", "NO"],
                "decision": ["no_obvious_defect", "reject_scale"] * 2,
            }
        )
        self.ranking = self.files[["station_id", "sha1"]].assign(
            category_only=True,
            reviewed=False,
            before_gallery=[True, True, False, False],
            candidate=[True, False, False, False],
        )
        self.train = pd.DataFrame({"station_id": ["a", "e"], "sha1": ["E", "F"]})
        self.hashes = dict(zip("ABCDEF", "123452", strict=True))

    def measure(self):
        return recovery_test(self.files, self.ranking, self.train, self.hashes)

    def test_counts_before_curation_and_station_exclusion(self):
        t = self.measure()
        self.assertEqual([t["all"][k] for k in ("tp", "fp", "tn", "fn")], [1] * 4)
        self.assertEqual(t["training_station_overlap"], 1)
        self.assertEqual(t["training_byte_overlap"], 1)
        self.assertEqual(t["unseen"]["n"], 2)
        self.assertEqual(t["unseen"]["fn"], 1)

    def test_duplicates_do_not_count_twice(self):
        self.files.loc[1, "station_id"] = "a"
        with self.assertRaises(ValueError):
            self.measure()

    def test_reused_votes_are_invalid(self):
        self.ranking.loc[1, "reviewed"] = True
        with self.assertRaises(ValueError):
            self.measure()
