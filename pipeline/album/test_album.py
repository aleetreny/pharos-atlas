"""Adversarial checks for the photo and external-gallery layers."""

import unittest
from urllib.parse import urlsplit

import pandas as pd

from ..sources import sha
from .build import OUT, license_ok, stations
from .compile import REVIEW, screen, verify


class FilterTests(unittest.TestCase):
    def test_identification_and_veto(self):
        frame = pd.DataFrame(
            [
                ("Commons geo", False, False, 0, "B", "exterior"),
                ("P373", True, True, 5001, "C", "context"),
                ("P373", True, True, 10, "a scale model", "archive"),
                ("P373", False, False, None, "No site name", "context"),
                ("P373", True, True, 0, "D", "reject"),
                ("P373", False, True, None, "E", "exterior"),
                ("Commons geo", False, True, 40, "F", "context"),
                ("P373", True, False, None, "Original", "archive"),
            ],
            columns=[
                "origin",
                "distinct",
                "title_verified",
                "camera_gap_m",
                "title",
                "verdict",
            ],
        )
        self.assertEqual(
            screen(frame).decision.tolist(),
            [
                "reject_identity",
                "reject_distance",
                "reject_replica",
                "reject_identity",
                "reject",
                "exterior",
                "context",
                "archive",
            ],
        )


@unittest.skipUnless((OUT / "SHA256SUMS").exists(), "Requires the local album snapshot")
class AlbumTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.eligible = set(
            stations().query("members==1 and not code_conflict").station_id
        )
        cls.review = pd.read_parquet(OUT / "reviewed.parquet")
        cls.pics = pd.read_parquet(OUT / "available.parquet")
        cls.links = pd.read_parquet(OUT / "galleries.parquet")

    def test_unique_ids(self):
        for frame in [self.pics, self.links]:
            self.assertTrue(frame.station_id.is_unique)
            self.assertLessEqual(set(frame.station_id), self.eligible)
        self.assertTrue(self.pics.thumb_sha256.is_unique)
        self.assertTrue(self.links.url.is_unique)

    def test_scope(self):
        self.assertTrue(
            self.pics.decision.isin(["exterior", "context", "archive"]).all()
        )
        self.assertFalse(self.pics.is_hero.any() or self.pics.human_validated.any())
        self.assertFalse(self.pics.camera_gap_m.gt(5000).any())
        g = self.pics[self.pics.origin.eq("Commons geo")]
        self.assertTrue(g.title_verified.all() and g.title_evidence.notna().all())
        self.assertTrue((g.camera_gap_m * 2 + 100 < g.gap_next_m).all())
        self.assertTrue(
            set(self.pics.sha1).isdisjoint(
                self.review[self.review.decision.str.startswith("reject")].sha1
            )
        )

    def test_local_distance_gate(self):
        local = pd.read_parquet(OUT.parent / "album_local/available.parquet")
        screened = pd.read_parquet(OUT / "local_screened.parquet")
        keys = ["station_id", "sha1", "thumb_sha256"]
        self.assertEqual(len(local), len(screened))
        self.assertEqual(
            len(local.merge(screened, on=keys, validate="1:1")), len(local)
        )
        self.assertTrue(
            screened.excluded_distance.equals(screened.commons_gap_m.gt(5000))
        )

    def test_reconciliation(self):
        verify(self.review)
        self.assertSetEqual(set(self.review.sha1), set(pd.read_csv(REVIEW).sha1))
        for line in (OUT / "SHA256SUMS").read_text().splitlines():
            digest, name = line.split()
            self.assertEqual(sha(OUT / name), digest)

    def test_previously_excluded_images(self):
        from ..photo_extra.common import all_vetoed_thumb_sha256s, load_prior_vetoes

        veto = set(load_prior_vetoes()["veto_reasons"])
        self.assertTrue(set(self.pics.sha1).isdisjoint(veto))
        self.assertTrue(
            set(self.pics.thumb_sha256).isdisjoint(all_vetoed_thumb_sha256s(veto))
        )
        # The second review can cover the same site, never the same image.
        queue = pd.read_csv("pipeline/album_local/queue.csv")
        self.assertTrue(set(self.pics.sha1).isdisjoint(queue.sha1))
        self.assertTrue(set(self.pics.thumb_sha256).isdisjoint(queue.thumb_sha256))

    def test_rights(self):
        self.assertTrue(license_ok(self.pics).all())
        self.assertTrue(
            self.pics.descriptionurl.str.startswith(
                "https://commons.wikimedia.org/"
            ).all()
        )
        self.assertFalse(self.pics.Restrictions.fillna("").ne("").any())
        self.assertTrue(
            self.pics.LicenseShortName.str.fullmatch(
                r"CC BY(?:-SA)? [1-4]\.\d(?: [a-z-]+)?|CC0|Public domain", case=False
            ).all()
        )

    def test_external_only(self):
        self.assertTrue(self.links.examples.gt(0).all())
        self.assertFalse("thumburl" in self.links)
        self.assertTrue(self.links.distance_m.dropna().le(500).all())
        self.assertLessEqual(
            {urlsplit(s).hostname for s in self.links.url},
            {
                "wiki.fyr.org",
                "www.dgll.nic.in",
                "www.kiyiemniyeti.gov.tr",
                "commons.wikimedia.org",
            },
        )
