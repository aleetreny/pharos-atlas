import io
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from .catalogue import reconcile as screen
from .contributions import reconcile
from .geodata import spatial, titles, xyz
from .names import full_name
from .publish import gaps, reviewed, validate


class SurveyTest(unittest.TestCase):
    def test_date_line(self):
        ids = np.array(["west", "east"])
        tree = cKDTree(xyz([0, 0], [179.999, -179.89]))
        q = spatial([(1, 0, -179.999), (2, 1, -179.999)], tree, ids)
        self.assertEqual(q.station_id.tolist(), ["west"])
        self.assertAlmostEqual(q.gap.item(), 222.4, delta=1)
        self.assertGreater(q.next_gap.item(), 10000)

    def test_titles(self):
        src = io.BytesIO(
            b"123:78:File:Harbor: point.JPG\n123:11:File:Photo.png\n123:81:Category:Towers\n"
        )
        out = io.BytesIO()
        self.assertEqual(titles(src, {b"78", b"81"}, out), 1)
        self.assertEqual(out.getvalue(), b"78\tFile:Harbor: point.JPG\n")

    def test_not_partial_name(self):
        self.assertTrue(full_name("Östra Näs", "File:Ostra Nas Lighthouse.jpg"))
        self.assertFalse(full_name("Point John", "File:Point Johnson Lighthouse.jpg"))

    def test_contributions(self):
        l = {"i": "A", "y": -33.45678, "x": 123.01001}
        content = "Green Cape. Light station near -33.45678, 123.01001 (position of the site)."
        p = {
            "pageid": 42,
            "imageinfo": [
                {"descriptionurl": "https://commons.wikimedia.org/", "sha1": "test"}
            ],
            "revisions": [{"slots": {"main": {"content": content}}}],
        }
        self.assertEqual(next(iter(reconcile([p], [l])))["status"], "needs_review")
        self.assertEqual(
            next(iter(reconcile([p], [l, {**l, "i": "B"}])))["status"], "ambiguous"
        )
        self.assertEqual(next(iter(reconcile([p], [])))["status"], "ambiguous")
        p["revisions"][0]["slots"]["main"]["content"] = "Harbour"
        self.assertFalse(list(reconcile([p], [l])))

    def test_partner_catalogue(self):
        sites = {"A": {"y": 33, "x": 5}, "B": {"y": 33.01, "x": 5}}
        needs = pd.DataFrame(
            [{"admiralty": "A0100", "station_id": "A", "match_by_code": True}]
        )
        image = {
            "admiralty": "A0100",
            "lat": "33",
            "lon": "5",
            "photo_url": "https://example.org/a.jpg",
            "author": "A",
            "source_url": "https://example.org/file",
            "license": "CC BY 4.0",
            "license_url": "https://example.org/license",
        }
        files = pd.DataFrame(
            [
                image,
                image | {"lat": "33.01"},
                image | {"license": "unknown"},
                image | {"admiralty": "A0101"},
                image | {"lon": ""},
            ]
        )
        result = screen(files, needs, sites)
        self.assertEqual(
            result.status.tolist(),
            [
                "review_image_and_rights",
                "identity_conflict",
                "check_permissions",
                "unresolved_code",
                "missing_subject_position",
            ],
        )

    def test_snapshot(self):
        votes = reviewed()
        accepted = validate(votes)
        self.assertGreater(len(accepted), 0)
        self.assertGreater(len(votes), len(accepted))
        needs, stats = gaps(accepted)
        self.assertEqual(stats["target"], 13151)
        self.assertEqual(
            stats["after"], stats["before"] + sum(accepted.decision != "archive")
        )
        self.assertEqual(stats["after"] + len(needs), 14612)
        self.assertTrue(needs.station_id.is_unique)
        self.assertFalse(
            set(accepted.loc[accepted.decision != "archive", "station_id"])
            & set(needs.station_id)
        )
        self.assertTrue(
            set(accepted.loc[accepted.decision == "archive", "station_id"])
            <= set(needs.station_id)
        )
        for col, bad in [
            ("decision", "promoted"),
            ("thumb_sha256", "bad"),
            ("next_gap", 1),
        ]:
            broken = accepted.copy()
            broken[col] = bad
            with self.assertRaises(ValueError):
                validate(broken)
        with (
            patch("pipeline.photography.publish.targets", return_value=set()),
            self.assertRaises(ValueError),
        ):
            validate(accepted)
