"""Offline unit tests, followed by checks against the local fabric release if built."""

import json
import unittest
from pathlib import Path

import pandas as pd

from pipeline.sources import sha
from .build import CONFLICTS, DIMS, LICENCES, OUT, overlap, review_summary
from .inventory import historian_block, tower_block
from .rules import adjudicate, compatible, construction, inventory_fields, tower_phrase


class SubjectTests(unittest.TestCase):
    def test_other_objects(self):
        for text in (
            "White conical tower on granite base.", "On white wooden building.",
            "White square tower, red brick dwelling.", "White wooden house, low tower.",
            "White lantern house on brick building.", "Steep stone stair in white tower.",
            "White tower on concrete pier.", "Brick lens room above tower.",
            "Wooden post", "Stone-colored cylindrical tower.", "Brick-red tower.",
            "Grey tower near brick tower.", "Former iron tower.", "Concrete towers.",
            "Original tower of stone, replaced by steel mast.", "Replica of iron tower.",
            "White tower with steel stairs.", "Not a steel tower.", "Wood or metal tower.",
        ):
            with self.subTest(text=text):
                self.assertEqual(tower_phrase(text), {})

    def test_direct_adjectives(self):
        self.assertEqual(tower_phrase("White stone tower, granite dwelling attached."),
                         {"material": "stone"})
        self.assertEqual(tower_phrase("Steel framework tower, concrete piles; 92."),
                         {"material": "steel", "structural_system": "open_framework"})
        self.assertEqual(tower_phrase("White round masonry tower."), {"structural_system": "masonry"})
        self.assertEqual(tower_phrase("On skeleton tower."), {"structural_system": "open_framework"})

    def test_whole_field_only(self):
        for text in ("iron/wood", "brick and concrete", "brick w/steel stairs",
                     "masonry house", "iron (first tower)", "frame", "red"):
            self.assertEqual(construction(text), {})
        self.assertEqual(construction("W O O D"), {"material": "wood"})
        self.assertEqual(construction("CAST IRON"), {"material": "cast_iron"})

    def test_style_independent_of_material(self):
        self.assertEqual(inventory_fields("STEEL", 'WHITE "ART MODERNE"', "INTEGRAL", "PYRAMIDAL"),
                         {"style": "art_moderne"})
        self.assertEqual(inventory_fields("BRICK", "VICTORIAN DWELLING", "SEPARATE", "CONICAL"),
                         {"material": "brick"})
        self.assertEqual(inventory_fields("WOOD", "WHITE", "ATTACHED", "SQUARE"), {})
        self.assertEqual(inventory_fields("WOOD", "GOTHIC", "SEPARATE", "HOUSE"), {})

    def test_two_columns(self):
        page = """Location: WEST BAY                     Construction Materials: STEEL
Year Existing Historic Tower Constructed: 1890
 Is the Light Operational? YES          Architectural Style: VICTORIAN
 Foundation Materials: GRANITE           Construction Materials: WOOD
 Construction Materials: BRICK           Is there a Newer Tower? NO
 Markings/Patterns: WHITE
 Shape: CONICAL
 Relationship to Other Structures: SEPARATE
 Tower Height: 12
 Construction Materials: WOOD"""
        fields, reason = tower_block(page, 1)
        self.assertFalse(reason)
        self.assertEqual(fields["Construction Materials"][1], "BRICK")
        self.assertNotIn("Architectural Style", fields)
        self.assertEqual(tower_block(page.replace("Tower? NO", "Tower? YES"), 1)[1], "newer_tower")
        self.assertEqual(tower_block(page.replace("Operational? YES", "Operational? NO"), 1)[0], {})

    def test_attachment_and_credits(self):
        lines = ["CAPE LIGHT", "Station Established: 1800", "Year Current Tower(s) First Lit: 1890",
                 "Operational? YES", "Construction Materials: CONCRETE", "Tower Shape: ROUND",
                 "Relationship to Other Structure: SEPARATE", "Historical Information:"]
        self.assertFalse(historian_block(lines, "Cape Light")[1])
        for extra in ["CAPE LIGHT", "Researched and written by a volunteer",
                      "Much of the historical information included on this page was provided by a third party"]:
            self.assertEqual(historian_block(lines + [extra], "Cape Light")[0], {})
        self.assertEqual(historian_block(lines[:2] + lines[3:], "Cape Light")[0], {})


def claim(value, attr="material", reason=""):
    return dict(station_id="x", attribute=attr, value=value, reason=reason)


class DecisionTests(unittest.TestCase):
    def test_precision_hierarchy(self):
        self.assertTrue(compatible("cast_iron", "metal"))
        self.assertTrue(compatible("concrete", "reinforced_concrete"))
        self.assertFalse(compatible("steel", "cast_iron"))
        self.assertFalse(compatible("limestone", "granite"))

    def test_parent_does_not_bridge_conflicts(self):
        rows = [claim("iron"), claim("steel"), claim("metal"), claim("art_deco", "style")]
        adjudicate(rows)
        self.assertEqual([r["reason"] for r in rows], ["conflicting_values"] * 3 + [""])

    def test_unresolved_links_are_not_votes(self):
        rows = [claim("concrete"), claim("brick", reason="uncertain_light_link"),
                claim("Q40089", reason="item_without_tower_qualifiers")]
        adjudicate(rows)
        self.assertFalse(rows[0]["reason"])

    def test_check_only_and_cross_attribute(self):
        rows = [claim("concrete"), claim("brick", reason="component_not_isolated")]
        adjudicate(rows)
        self.assertTrue(all(r["reason"] == "check_mixed_field" for r in rows))
        rows = [claim("stone"), claim("open_framework", "structural_system")]
        adjudicate(rows)
        self.assertTrue(all(r["reason"] == "check_material_vs_system" for r in rows))

    def test_review_is_posthoc_and_counts_stations_once(self):
        groups = pd.DataFrame({"sha1": ["a", "b"], "station_id": ["x", "x"]})
        review = pd.DataFrame({"sha1": ["a", "b"], "material": ["stone", "unknown"]})
        stations = pd.DataFrame([dict(station_id="x", material="granite", material_family="stone",
                                      structural_system=None, style=None)])
        before = stations.copy()
        self.assertEqual(overlap(stations, groups, review)["same_family_photos"], 1)
        changed = overlap(stations, groups, review.assign(material="wood"))
        self.assertEqual(changed["both_material_stations"], 1)
        self.assertEqual(changed["same_family_photos"], 0)
        pd.testing.assert_frame_equal(before, stations)
        with self.assertRaises(ValueError):
            overlap(stations, groups, review.iloc[:1])


@unittest.skipUnless((OUT / "diagnosis.json").exists(), "Build the local layer first")
class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = pd.read_parquet(OUT / "public.parquet")
        cls.h = pd.read_parquet(OUT / "quarantine.parquet")
        cls.s = pd.read_parquet(OUT / "stations.parquet").set_index("station_id")
        cls.report = json.loads((OUT / "diagnosis.json").read_text())

    def test_manifest_and_boundary(self):
        for path, meta in self.report["outputs"].items():
            self.assertEqual(sha(Path(path)), meta["sha256"])
        for path, digest in self.report["inputs_sha256"].items():
            self.assertNotRegex(path, r"/(?:hybrid|vision|odbl|research_only)/")
            self.assertEqual(sha(Path(path)), digest)
        for r in self.p.itertuples():
            self.assertNotEqual(r.source, "wikidata")
            self.assertEqual(r.licence, LICENCES[r.source])
            self.assertEqual(r.raw_sha256, self.report["inputs_sha256"][r.raw_file])
            self.assertTrue(r.locator and r.evidence and r.url.startswith("https://"))
            self.assertNotEqual(r.nga_delete_flag, "Y")

    def test_global_identity_and_conflicts(self):
        members = pd.read_parquet("data/processed/global/membership.parquet").set_index("entity_id")
        base = pd.read_parquet("data/processed/global/stations.parquet", columns=["station_id"])
        self.assertTrue(self.s.index.is_unique)
        self.assertEqual(set(self.s.index), set(base.station_id))
        self.assertTrue(self.p.entity_id.map(members.station_id).eq(self.p.station_id).all())
        self.assertEqual(self.p.station_id.nunique(), self.report["any_public"])
        for attr in DIMS:
            accepted = self.p[self.p.attribute.eq(attr)]
            contested = self.h[self.h.reason.isin(CONFLICTS) & self.h.attribute.eq(attr)]
            self.assertFalse(accepted.station_id.isin(contested.station_id).any())
            self.assertEqual(set(accepted.station_id), set(self.s.index[self.s[attr].notna()]))
            self.assertEqual(len(accepted), self.s[attr + "_claims"].sum())
        self.assertTrue(pd.isna(self.s.loc["wd:Q7881779", "material"]))
        self.assertEqual(self.s.loc["wd:Q2508238", "material"], "brick")

    def test_historian_credits(self):
        self.assertFalse(self.p.source.eq("historian").any())
        rows = self.h[self.h.reason.eq("historian_rights_review")]
        self.assertEqual(len(rows), 4)
        self.assertTrue(rows.source.eq("historian").all())

    def test_inspected_records(self):
        checks = pd.read_csv("pipeline/fabric/review.csv")
        result = review_summary(checks, self.p, self.h)
        self.assertEqual(result, self.report["inspection_regression"])
        self.assertEqual(result["failures"], [])
        lights = pd.read_parquet("data/processed/global/lights.parquet").set_index("record_id")
        for r in checks[checks.expected.eq("absent")].itertuples():
            if r.record_id in lights.index:
                self.assertNotIn(r.attribute, tower_phrase(lights.loc[r.record_id, "structure"]))
            else:
                self.assertTrue(r.record_id.startswith("NPS94-"))


if __name__ == "__main__":
    unittest.main()
