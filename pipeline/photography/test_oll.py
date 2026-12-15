"""Offline checks for the independent OLL layer."""

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import requests

from .oll import FILES, OUT, RAW, TOTAL, candidates, match
from .oll_verify import PATH, checks, probe


def entry(**overrides):
    return SimpleNamespace(
        **{
            "code_conflict": False,
            "members": 1,
            "code": "A0042",
            "reverse": "A0042",
            "gap": 9,
            "next": 124,
            "back_next": 61,
            "admiralty": "A0042",
            "unique_code": True,
            "path": "A0042/A0042.jpg",
            "n": "Newlyn Harbour",
            "title": "Newlyn Harbour",
            "lat": 50.103,
            "lon": -5.545667,
            "i": "id",
            "key": "21",
            **overrides,
        }
    )


class DirectoryTest(unittest.TestCase):
    def test_code_needs_unique_station_and_reciprocal_position(self):
        self.assertEqual(match(entry(), set(), set()), "code")
        for changes in [
            {"members": 2},
            {"code_conflict": True},
            {"unique_code": False},
            {"reverse": "A0041"},
            {"admiralty": "A0043"},
            {"gap": 251},
            {"next": 12},
            {"back_next": 9},
        ]:
            with self.subTest(changes=changes):
                self.assertNotIn(
                    match(entry(**changes), set(), set()), {"code", "name", "close"}
                )

    def test_nearby_lights_and_missing_codes_require_review(self):
        self.assertEqual(match(entry(next=32), set(), set()), "unreviewed")
        self.assertEqual(match(entry(admiralty=None), set(), set()), "unreviewed")
        self.assertEqual(match(entry(admiralty=None), {"A0042"}, set()), "unresolved")
        self.assertEqual(
            match(entry(admiralty=None, back_next=12), set(), set()), "crowded"
        )

    def test_images_cannot_address_another_host(self):
        for path in [
            "../../a.jpg",
            "A0042/a.jpg?x",
            "A0042/a.svg",
            "//example.com/a.jpg",
        ]:
            self.assertIsNone(PATH.fullmatch(path))
            with self.assertRaises(ValueError):
                probe(None, path)

    def test_html_redirects_and_missing_images_are_not_jpegs(self):
        client = MagicMock()
        response = client.get.return_value.__enter__.return_value
        response.headers = {
            "Content-Type": "image/jpeg",
            "Content-Range": "bytes 0-2047/30212",
        }
        for status, body, ok in [
            (206, b"\xff\xd8\xff" + bytes(2045), True),
            (206, b"<html>" + bytes(2042), False),
            (302, b"", False),
            (404, b"", False),
        ]:
            response.status_code = status
            response.iter_content.return_value = iter([body])
            receipt = probe(client, entry().path)
            self.assertEqual(receipt["ok"], ok)
            self.assertNotIn("content", receipt)
        response.status_code = 429
        response.raise_for_status.side_effect = requests.HTTPError()
        with self.assertRaises(requests.HTTPError):
            probe(client, entry().path)

    @unittest.skipUnless(
        (OUT / "linked.json").exists() and all((RAW / file).exists() for file in FILES),
        "requires the frozen OLL metadata and verification receipts",
    )
    def test_site_matches_dual_index_and_verified_paths(self):
        pool, selected = candidates()
        self.assertEqual(len(pool), TOTAL)
        receipts = checks()
        refs = json.loads((OUT / "linked.json").read_bytes())
        site = {
            key: d["oll"]
            for p in Path("web/data/details").glob("*.json")
            for key, d in json.loads(p.read_bytes()).items()
            if "oll" in d
        }
        self.assertEqual(site, refs)
        self.assertEqual(
            set(refs), {r.i for r in selected.itertuples() if receipts[r.path]["ok"]}
        )
        for r in selected.itertuples():
            if r.i not in refs:
                continue
            ref = refs[r.i]
            self.assertEqual((ref["id"], ref["code"]), (r.key, r.code))
            self.assertEqual(f"{ref['code']}/{ref['file']}", r.path)
            self.assertEqual(ref.get("named", False), r.basis == "name")
            self.assertGreater(receipts[r.path]["bytes"], 2048)
