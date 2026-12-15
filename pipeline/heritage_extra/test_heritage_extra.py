"""Automated tests for pipeline.heritage_extra — schema, guards, linkage, rights, and invariants."""

from __future__ import annotations

import json
import unittest

import pandas as pd

from pipeline.heritage_extra.adjudicate import (
    adjudicate_claims,
    height_conflict,
    height_spread_conflict,
    shapes_compatible,
)
from pipeline.heritage_extra.build import FILE_MAP, OUT
from pipeline.heritage_extra.context import (
    RELEASE,
    clean_name,
    directional_conflict,
    file_sha256,
    norm_admiralty,
)
from pipeline.heritage_extra.extract_official import _parse_iso_date, parse_ccg_head
from pipeline.heritage_extra.extract_separated import _parse_osm_height
from pipeline.heritage_extra.schema import (
    ATTRIBUTES,
    CLAIM_COLUMNS,
    EXPECTED_RELEASE_MANIFEST_SHA256,
    PERMISSIVE_TIERS,
    WD_P462_MAP,
    WD_P1419_EXCLUDED,
    make_claim,
    materials_compatible,
    parse_fresnel_order,
)


class TestPureGuards(unittest.TestCase):
    def test_ccg_color_never_leaks_from_lantern_or_daymark(self) -> None:
        p1 = parse_ccg_head(
            "White round tower, red lantern, orange rectangular daymark. | 15.0"
        )
        self.assertEqual(p1.get("base_color"), "white")
        self.assertEqual(p1.get("shape"), "round or cylindrical")
        self.assertNotIn("pattern", p1)

        p2 = parse_ccg_head(
            "Square skeleton tower, red and white rectangular daymark. | 12.2"
        )
        self.assertNotIn("base_color", p2)
        self.assertNotIn("color_sequence", p2)
        self.assertEqual(p2.get("shape"), "skeletal")

        p3 = parse_ccg_head("Tower, green lantern and red light.")
        self.assertEqual(p3, {})

        p4 = parse_ccg_head("Red and white conical tower with horizontal bands.")
        self.assertNotIn("base_color", p4)
        self.assertEqual(p4.get("color_sequence"), "red/white")
        self.assertEqual(p4.get("shape"), "conical")
        self.assertEqual(p4.get("pattern"), "horizontal bands")

        p5 = parse_ccg_head("Old white stone tower, replaced in 1920.")
        self.assertEqual(p5, {})

        p6 = parse_ccg_head("White hexagonal tower with red vertical stripe. | 13.6")
        self.assertEqual(p6.get("base_color"), "white")
        self.assertEqual(p6.get("shape"), "polygonal")
        self.assertEqual(p6.get("pattern"), "vertical stripes")

    def test_make_claim_requires_guards(self) -> None:
        base = {
            "station_id": "wd:Q1",
            "entity_id": "wd:Q1",
            "country": "GB",
            "value": "white",
            "raw_value": "white",
            "semantic_scope": "test",
            "source": "test",
            "source_kind": "official_hydrographic",
            "source_record_id": "r1",
            "identity_tier": "direct_key",
            "identity_basis": "qid",
            "identity_evidence": "qid=Q1",
            "license": "CC0-1.0",
            "rights_tier": "cc0",
            "attribution": "test",
            "source_url": "https://example.org",
            "raw_file": "x",
            "raw_sha256": "0" * 64,
            "locator": "0",
        }
        with self.assertRaises(ValueError):
            make_claim(**base, attribute="item_color")
        c = make_claim(
            **base,
            attribute="item_color",
            color_source_guard="wikidata_item_unqualified",
        )
        self.assertFalse(c["is_first_lit_claim"])
        self.assertFalse(c["is_substituting_release"])

        with self.assertRaises(ValueError):
            make_claim(**base, attribute="service_entry_p729")
        t = make_claim(
            **base,
            attribute="service_entry_p729",
            temporal_guard="service_entry_not_first_lit",
        )
        self.assertFalse(t["is_first_lit_claim"])

    def test_directional_guard(self) -> None:
        self.assertTrue(
            directional_conflict(
                "Cape Elizabeth East Light", "Cape Elizabeth West Light"
            )
        )
        self.assertTrue(
            directional_conflict(
                "Hospital Point Front Range", "Hospital Point Rear Range"
            )
        )
        self.assertTrue(directional_conflict("Kemi Ylempi", "Kemi Alempi"))
        self.assertTrue(directional_conflict("Phare de Nord", "Phare de Sud"))
        self.assertTrue(directional_conflict("Old Cape Henry", "New Cape Henry"))
        self.assertTrue(
            directional_conflict("Oberfeuer Travemünde", "Unterfeuer Travemünde")
        )
        self.assertTrue(
            directional_conflict("Breakwater Light No. 1", "Breakwater Light No. 2")
        )
        self.assertFalse(
            directional_conflict("Eddystone Lighthouse", "Eddystone Light")
        )
        self.assertFalse(directional_conflict("Phare de Cordouan", "Cordouan"))
        self.assertFalse(directional_conflict("Utgrynnan", "Utgrynnan"))

    def test_wikidata_bad_senses_and_unverified_qids_excluded(self) -> None:
        self.assertIn("Q174782", WD_P1419_EXCLUDED)
        self.assertNotIn("Q106231338", WD_P462_MAP)
        self.assertNotIn("Q543923", WD_P462_MAP)
        self.assertNotIn("Q194191", WD_P462_MAP)
        self.assertEqual(len(WD_P462_MAP), 9)

    def test_height_and_shape_and_material_rules(self) -> None:
        self.assertFalse(height_conflict(10.0, 11.5))
        self.assertTrue(height_conflict(10.0, 12.5))
        self.assertFalse(height_conflict(50.0, 54.0))
        self.assertTrue(height_conflict(50.0, 56.0))
        self.assertTrue(height_spread_conflict([10.0, 10.5, 13.0]))
        self.assertTrue(shapes_compatible("tower", "conical")[0])
        self.assertFalse(shapes_compatible("skeletal", "square or rectangular")[0])
        self.assertEqual(
            shapes_compatible("skeletal", "square or rectangular")[1],
            "orthogonal_axis_vs_skeletal",
        )
        self.assertTrue(materials_compatible("cast_iron", "iron"))
        self.assertTrue(materials_compatible("cast_iron", "metal"))
        self.assertFalse(materials_compatible("cast_iron", "steel"))
        self.assertFalse(materials_compatible("brick", "concrete"))

    def test_parsers(self) -> None:
        self.assertEqual(norm_admiralty(" a 0098.1 "), "A0098.1")
        self.assertIsNone(norm_admiralty("invalid"))
        self.assertEqual(parse_fresnel_order("4. ordens linse"), "4")
        self.assertEqual(parse_fresnel_order("SECOND ORDER (1873)"), "2")
        self.assertEqual(parse_fresnel_order("3.5"), "3.5")
        self.assertEqual(parse_fresnel_order("Hyper-radial"), "hyper")
        self.assertIsNone(parse_fresnel_order("Ingen"))
        self.assertAlmostEqual(_parse_osm_height("30 m"), 30.0)
        self.assertAlmostEqual(_parse_osm_height("100 ft"), 30.48)
        self.assertIsNone(_parse_osm_height("500 m"))
        self.assertEqual(
            clean_name("Phare de Saint-Georges-de-Didonne"), "georges didonne"
        )
        self.assertEqual(_parse_iso_date("1992-04-"), ("1992-04", 1992, "month"))
        self.assertEqual(_parse_iso_date("1992-04-27"), ("1992-04-27", 1992, "day"))
        self.assertEqual(_parse_iso_date("15.08.1984"), ("1984-08-15", 1984, "day"))
        self.assertEqual(_parse_iso_date("1875"), (None, 1875, "year"))
        self.assertEqual(_parse_iso_date("#"), (None, None, None))

    def test_p576_before_p729_is_conflict(self) -> None:
        class _DummyCtx:
            def __init__(self):
                self.map_ids = {"wd:Q99"}
                self.code_conflict_stations = set()
                self.multi_entity_stations = set()
                self.base_heights = {}
                self.base_colors = {}
                self.base_patterns = {}
                self.base_shapes = {}
                self.fab_materials = {}
                self.fab_systems = {}
                self.fab_styles = {}
                self.dc_by_prop = {
                    "P186": set(),
                    "P149": set(),
                    "P1419": set(),
                    "P9597": set(),
                }
                self.sc_by_prop = {"P729": set(), "P576": set()}
                self.base_tower_built = {}
                self.base_established = {}

            def station_gate_reason(self, sid, eid=None, *, allow_ended=True):
                return None

        common = {
            "station_id": "wd:Q99",
            "entity_id": "wd:Q99",
            "country": "SE",
            "source_kind": "crowdsourced_kb",
            "identity_tier": "direct_key",
            "identity_basis": "qid",
            "identity_evidence": "qid=Q99",
            "license": "CC0-1.0",
            "rights_tier": "cc0",
            "attribution": "wd",
            "source_url": "https://www.wikidata.org/wiki/Q99",
            "raw_file": "x",
            "raw_sha256": "a" * 64,
            "locator": "0",
        }
        c729 = make_claim(
            **common,
            attribute="service_entry_p729",
            value="1920",
            value_int=1920,
            raw_value="1920",
            semantic_scope="test",
            source="wikidata_p729",
            source_record_id="Q99:P729",
            temporal_guard="service_entry_not_first_lit",
        )
        c576 = make_claim(
            **common,
            attribute="dissolved_or_abolished_p576",
            value="1910",
            value_int=1910,
            raw_value="1910",
            semantic_scope="test",
            source="wikidata_p576",
            source_record_id="Q99:P576",
            temporal_guard="dissolution_or_end",
        )
        b = adjudicate_claims(_DummyCtx(), [c729, c576])
        self.assertEqual(len(b["usable_permissive"]), 0)
        self.assertEqual(len(b["conflicts"]), 2)
        self.assertTrue(
            all(x["quarantine_reason"] == "p576_before_p729" for x in b["conflicts"])
        )


class TestBuiltOutputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.stations = pd.read_parquet(RELEASE / "global/stations.parquet")
        cls.map_st = cls.stations[
            cls.stations["count_default"].astype(bool)
            & cls.stations["has_coordinates"].astype(bool)
        ]
        cls.map_ids = set(cls.map_st["station_id"])
        cls.cc_ids = set(
            cls.stations.loc[cls.stations["code_conflict"].astype(bool), "station_id"]
        )
        cls.multi_ids = set(
            cls.stations.loc[
                cls.stations["members"].gt(1)
                & cls.stations["resolution"].ne("Hatteras_review"),
                "station_id",
            ]
        )
        cls.metrics = json.loads((OUT / "metrics.json").read_text(encoding="utf-8"))
        cls.frames = {k: pd.read_parquet(OUT / fn) for k, fn in FILE_MAP.items()}
        cls.summary = pd.read_parquet(OUT / "station_summary.parquet")

    def test_release_manifest_unchanged(self) -> None:
        actual = file_sha256(RELEASE / "manifest.json")
        self.assertEqual(actual, EXPECTED_RELEASE_MANIFEST_SHA256)
        self.assertEqual(
            self.metrics["release_manifest_sha256"], EXPECTED_RELEASE_MANIFEST_SHA256
        )

    def test_sha256sums_match(self) -> None:
        sums = (OUT / "SHA256SUMS").read_text(encoding="utf-8").strip().splitlines()
        self.assertGreaterEqual(len(sums), 9)
        for line in sums:
            digest, fname = line.split("  ", 1)
            self.assertEqual(
                file_sha256(OUT / fname), digest, f"SHA mismatch for {fname}"
            )

    def test_summary_exact_map_universe(self) -> None:
        self.assertEqual(len(self.map_ids), 14744)
        self.assertEqual(len(self.summary), 14744)
        self.assertEqual(set(self.summary["station_id"]), self.map_ids)

    def test_all_tables_schema_and_invariants(self) -> None:
        for key, df in self.frames.items():
            self.assertEqual(list(df.columns), CLAIM_COLUMNS, key)
            if len(df) == 0:
                continue
            self.assertTrue(df["claim_id"].is_unique, key)
            self.assertTrue(set(df["station_id"]) <= self.map_ids, key)
            self.assertFalse(df["is_first_lit_claim"].any(), key)
            self.assertFalse(df["is_substituting_release"].any(), key)
            self.assertTrue(set(df["attribute"]) <= set(ATTRIBUTES), key)
            self.assertNotIn("first_lit", set(df["attribute"]), key)
            # Every color row must come from structure/daymark or unqualified WD item
            col_rows = df[
                df["attribute"].isin(
                    [
                        "structure_base_color",
                        "structure_color_sequence",
                        "structure_color_pattern",
                        "item_color",
                    ]
                )
            ]
            if len(col_rows):
                self.assertFalse(
                    (col_rows["color_source_guard"] == "not_applicable").any(), key
                )
            # Zero OSM light colour tags ever referenced
            self.assertFalse(
                df["raw_value"]
                .str.contains("seamark:light:colour", case=False, na=False)
                .any(),
                key,
            )
            # Zero F-LAN 1825 census wave
            flan_rows = df[
                (df["source"] == "flan_fr")
                & (
                    df["attribute"].isin(
                        ["census_first_seen_year", "census_first_lenticular_year"]
                    )
                )
            ]
            if len(flan_rows):
                self.assertFalse((flan_rows["value_int"] == 1825).any(), key)
            # Zero USCG height equal to focal plane inside usable tables
            if key.startswith("usable_"):
                self.assertEqual(set(df["status"]), {"usable"}, key)
                self.assertTrue(df["quarantine_reason"].isna().all(), key)

    def test_rights_tier_physical_separation(self) -> None:
        perm = self.frames["usable_permissive"]
        self.assertTrue(set(perm["rights_tier"]) <= PERMISSIVE_TIERS)
        self.assertFalse(set(perm["station_id"]) & self.cc_ids)
        self.assertFalse(set(perm["station_id"]) & self.multi_ids)
        self.assertFalse((perm["source"] == "osm_odbl").any())
        self.assertFalse((perm["source"] == "fabric_nga_quarantine").any())

        expected = {
            "usable_sharealike": {"sharealike"},
            "usable_odbl": {"odbl"},
            "usable_noncommercial": {"noncommercial"},
            "usable_restricted": {"restricted_reference"},
        }
        for k, tiers in expected.items():
            df = self.frames[k]
            if len(df):
                self.assertTrue(set(df["rights_tier"]) <= tiers, k)
                self.assertFalse(set(df["station_id"]) & self.cc_ids, k)
                self.assertFalse(set(df["station_id"]) & self.multi_ids, k)

        # Cross-file claim_id uniqueness across all 7 claim tables
        all_cids = pd.concat(
            [df["claim_id"] for df in self.frames.values() if len(df)],
            ignore_index=True,
        )
        self.assertTrue(all_cids.is_unique)
        # Canonical '/' delimiter for structure_color_sequence across all tables
        for k, df in self.frames.items():
            seqs = df.loc[df["attribute"] == "structure_color_sequence", "value"]
            if len(seqs):
                self.assertFalse(seqs.str.contains(",", na=False).any(), k)

    def test_no_internal_contradictions_in_permissive(self) -> None:
        perm = self.frames["usable_permissive"]
        # Heights within tolerance per station
        hs = perm[perm["attribute"] == "tower_height_m"].dropna(subset=["value_num"])
        for sid, g in hs.groupby("station_id"):
            if len(g) > 1:
                self.assertFalse(
                    height_spread_conflict(g["value_num"].tolist()),
                    f"Height conflict left on {sid}",
                )
        # Single colors identical per station
        cs = perm[perm["attribute"].isin(["structure_base_color", "item_color"])]
        self.assertFalse((cs.groupby("station_id")["value"].nunique() > 1).any())
        # Single-value years identical per station
        for yattr in (
            "tower_built_year",
            "station_established_year",
            "construction_year_official",
        ):
            ys = perm[perm["attribute"] == yattr].dropna(subset=["value_int"])
            if len(ys):
                self.assertFalse(
                    (ys.groupby("station_id")["value_int"].nunique() > 1).any(), yattr
                )
        # P576 never earlier than P729 in permissive
        p7 = (
            perm[perm["attribute"] == "service_entry_p729"]
            .set_index("station_id")["value_int"]
            .to_dict()
        )
        p5 = (
            perm[perm["attribute"] == "dissolved_or_abolished_p576"]
            .set_index("station_id")["value_int"]
            .to_dict()
        )
        for sid in set(p7) & set(p5):
            self.assertGreaterEqual(int(p5[sid]), int(p7[sid]), f"P576<P729 on {sid}")

    def test_non_trivial_yield_and_quarantines(self) -> None:
        h = self.metrics["headline"]
        self.assertGreater(h["permissive_usable_stations"], 3000)
        self.assertGreater(h["permissive_new_vs_all_release_stations"], 2000)
        self.assertGreater(h["candidates_rows"], 5000)
        self.assertGreater(h["conflicts_rows"], 50)
        # Confirm NGA deleteFlag=Y records stayed in candidates
        cand = self.frames["candidates"]
        self.assertGreater(
            (cand["quarantine_reason"] == "nga_delete_or_removal_flag").sum(), 4000
        )
        # Confirm USCG height==focal stayed in candidates
        self.assertGreater(
            (cand["quarantine_reason"] == "uscg_height_equals_focal_plane").sum(), 100
        )
        # Confirm P462 multivalued stayed in candidates
        self.assertGreater(
            (cand["quarantine_reason"] == "multivalued_color_without_primary").sum(),
            1000,
        )
        # Confirm NRHP truncated CertDate ('YYYY-MM-') and Merimee century columns parsed
        perm = self.frames["usable_permissive"]
        self.assertGreater(
            (
                (perm["source"] == "us_nps_nrhp")
                & (perm["attribute"] == "heritage_designation_date")
            ).sum(),
            300,
        )
        self.assertGreater(
            (
                (perm["source"] == "fr_merimee")
                & (perm["attribute"] == "construction_century")
            ).sum(),
            50,
        )
        self.assertGreater(
            (
                (perm["source"] == "us_nps_nrhp")
                & (perm["value"] == "National Historic Landmark (NHL)")
            ).sum(),
            0,
        )


if __name__ == "__main__":
    unittest.main()
