"""Comprehensive unit, golden-case, schema, concordance, and integrity tests for pipeline/chronicles."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import pandas as pd

from pipeline.chronicles.common import PHAROS_GLOBAL_PATH, PROC_DIR, RAW_DIR, ROOT, dir_size_bytes, parse_lat_lon_from_text, sha256_file
from pipeline.chronicles.concordance import directional_conflict, name_similarity
from pipeline.chronicles.extract import extract_dates_in_clause, extract_events_from_narrative, synthesize_station_chronology


class TestChroniclesUnit(unittest.TestCase):
    def test_decade_not_parsed_as_exact_year(self) -> None:
        self.assertEqual(extract_dates_in_clause("Records indicate by the 1900's a fifth order lens had been installed."), [])
        self.assertEqual(extract_dates_in_clause("In the 1850s reflectors were replaced."), [])

    def test_unlit_never_kindled_guard(self) -> None:
        paras = [
            "A lighthouse was first established at Flamborough by Sir John Clayton in 1669, but was never kindled.",
            "The present lighthouse was first lit in 1806.",
        ]
        st, _ = synthesize_station_chronology(
            chronicle_id="test:flamborough",
            source="test",
            source_station_id="flam",
            source_url="https://example.org",
            archive_url=None,
            raw_file="test",
            raw_sha256="0" * 64,
            license_id="test",
            open_redistribution_ok=True,
            source_attribution=None,
            station_name="Flamborough Head Lighthouse",
            station_kind="lighthouse",
            region_or_state="East",
            country="GB",
            lat=None,
            lon=None,
            tower_height_m=None,
            focal_height_m=None,
            nominal_range_nm=None,
            structured={"year_built_box": 1806},
            narrative_paragraphs=paras,
        )
        self.assertEqual(st["year_first_lit"], 1806)

    def test_daymark_vs_first_lit_vs_rebuild_vs_fresnel(self) -> None:
        paras = [
            "* In 1791 a day marker was established on Baker's Island. It was replaced by twin light atop the keeper's dwelling at each end in 1798.",
            "* New towers were built and lit in October 1820.",
            "* A fourth order Fresnel Lens was installed in the taller of the towers in 1855.",
        ]
        st, _ = synthesize_station_chronology(
            chronicle_id="test:bakers",
            source="test",
            source_station_id="bakers",
            source_url="https://example.org",
            archive_url=None,
            raw_file="test",
            raw_sha256="0" * 64,
            license_id="test",
            open_redistribution_ok=True,
            source_attribution=None,
            station_name="Bakers Island Light",
            station_kind="lighthouse",
            region_or_state="MA",
            country="US",
            lat=None,
            lon=None,
            tower_height_m=None,
            focal_height_m=None,
            nominal_range_nm=None,
            structured={"year_station_established": 1791, "year_current_tower_lit": 1821},
            narrative_paragraphs=paras,
        )
        self.assertEqual(st["year_station_established"], 1791)
        self.assertEqual(st["year_first_lit"], 1798)
        self.assertTrue(st["has_subsequent_tower"])
        self.assertIn(1820, json.loads(st["subsequent_tower_years"]))
        self.assertEqual(st["year_fresnel_upgrade"], 1855)
        self.assertEqual(st["fresnel_order_first"], "4th")
        self.assertTrue(st["pure_fresnel_conversion_candidate"])

    def test_fresnel_invention_removal_and_swap_guards(self) -> None:
        ev1 = extract_events_from_narrative(["In 1822, Augustin Fresnel of France introduced a glass lens that revolutionized lighthouses."])
        self.assertEqual([e for e in ev1 if "fresnel" in e["event_type"]], [])

        ev2 = extract_events_from_narrative(["The third order lens was removed from the lantern in 1972 and replaced by a much smaller 300mm acrylic lens."])
        self.assertEqual([e for e in ev2 if "fresnel" in e["event_type"]], [])

        ev3 = extract_events_from_narrative(["The Fresnel lens and the lantern were removed from the tower in 1976 and the tower was sealed."])
        self.assertEqual([e for e in ev3 if "fresnel" in e["event_type"]], [])

        ev4 = extract_events_from_narrative(["In 1888 a fourth order lens was installed to replace the fifth order."])
        self.assertEqual([e["event_type"] for e in ev4 if "fresnel" in e["event_type"]], ["fresnel_upgrade_subsequent"])

    def test_clause_scoped_co_interventions(self) -> None:
        paras = [
            "The light was first lit in 1769.",
            "In 1857 Fresnel lenses were installed at Great Point and in 1882 mineral oil was substituted for lard oil.",
        ]
        st, _ = synthesize_station_chronology(
            chronicle_id="test:greatpoint",
            source="test",
            source_station_id="gp",
            source_url="https://example.org",
            archive_url=None,
            raw_file="test",
            raw_sha256="0" * 64,
            license_id="test",
            open_redistribution_ok=True,
            source_attribution=None,
            station_name="Great Point Light",
            station_kind="lighthouse",
            region_or_state="MA",
            country="US",
            lat=None,
            lon=None,
            tower_height_m=None,
            focal_height_m=None,
            nominal_range_nm=None,
            structured={},
            narrative_paragraphs=paras,
        )
        self.assertEqual(st["year_fresnel_upgrade"], 1857)
        self.assertFalse(st["co_fuel_change_at_fresnel"])
        self.assertTrue(st["pure_fresnel_conversion_candidate"])

    def test_dms_coordinate_parsing_and_directional_guards(self) -> None:
        self.assertEqual(parse_lat_lon_from_text("51°23.358' North 09°36.178' West"), (51.3893, -9.602967))
        self.assertEqual(parse_lat_lon_from_text("latitude 41°44’ south, longitude 174°17’east"), (-41.733333, 174.283333))
        self.assertTrue(directional_conflict("East Chop Light", "West Chop Light", "lighthouse"))
        self.assertTrue(directional_conflict("Old Point Loma Lighthouse", "New Point Loma Lighthouse", "lighthouse"))
        self.assertTrue(directional_conflict("East Goodwin Lightvessel", "East Goodwin Lighthouse", "lightvessel"))
        self.assertFalse(directional_conflict("Annisquam Harbor Light", "Annisquam Harbor Light Station", "lighthouse"))
        sc, exact = name_similarity("Annisquam Harbor Light", "Annisquam Harbor Light Station")
        self.assertTrue(exact)
        self.assertEqual(sc, 100.0)


class TestChroniclesArtifactsAndIntegrity(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.st = pd.read_parquet(PROC_DIR / "stations_chronicles.parquet")
        cls.ev = pd.read_parquet(PROC_DIR / "chronicle_events.parquet")
        cls.cons = pd.read_parquet(PROC_DIR / "entity_chronology_consensus.parquet")
        cls.pg = pd.read_parquet(PHAROS_GLOBAL_PATH)
        cls.manifest = json.loads((PROC_DIR / "raw_manifest.json").read_text(encoding="utf-8"))

    def test_size_budget_and_non_duplication(self) -> None:
        raw_bytes = dir_size_bytes(RAW_DIR)
        self.assertLess(raw_bytes, 1_000_000_000, "Raw chronicles corpus must stay strictly below 1 GB")
        self.assertGreater(self.manifest["total_files"], 300)
        # Verify zero duplication of NPS 1994 PDF or Cape Hatteras chls.html
        for entry in self.manifest["files"]:
            url = (entry.get("canonical_url") or "").lower()
            self.assertNotIn("historic-light-stations-1994.pdf", url)
            self.assertNotIn("caha/planyourvisit/chls", url)
        nps_rows = self.st[self.st["source"] == "nps_gov"]
        self.assertFalse(nps_rows["station_name"].str.contains("hatteras", case=False, na=False).any())
        # Verify SHA-256 on a deterministic sample of raw files
        for entry in self.manifest["files"][::25]:
            p = ROOT / entry["path"]
            self.assertTrue(p.exists(), f"Missing raw file {entry['path']}")
            self.assertEqual(sha256_file(p), entry["sha256"])

    def test_unique_keys_and_valid_pharos_entity_ids(self) -> None:
        self.assertTrue(self.st["chronicle_id"].is_unique)
        self.assertTrue(self.ev["event_id"].is_unique)
        self.assertTrue(self.cons["entity_id"].is_unique)
        self.assertFalse(self.cons["entity_id"].isna().any())

        valid_eids = set(self.pg["entity_id"])
        self.assertTrue(set(self.st["entity_id"].dropna()).issubset(valid_eids))
        self.assertTrue(set(self.ev["entity_id"].dropna()).issubset(valid_eids))
        self.assertTrue(set(self.cons["entity_id"]).issubset(valid_eids))

    def test_strict_within_source_injectivity(self) -> None:
        single_src = {
            "uscg_historian_wayback",
            "uscg_cg232_gutenberg",
            "trinity_house",
            "irish_lights",
            "nlb_wayback",
            "maritime_nz",
        }
        linked = self.st[self.st["entity_id"].notna() & self.st["source"].isin(single_src)]
        dups = linked[linked.duplicated(["source", "region_or_state", "entity_id"], keep=False)]
        self.assertEqual(len(dups), 0, f"Found within-(source,state) duplicate links: {dups[['source','region_or_state','station_name','entity_id']].to_dict('records')}")

    def test_date_bounds_co_interventions_and_minimal_evidence(self) -> None:
        fl = self.st["year_first_lit"].dropna()
        self.assertTrue(fl.between(1100, 2026).all())

        fr = self.st["year_fresnel_first_installed"].dropna()
        self.assertTrue(fr.between(1823, 2026).all(), "Fresnel dates must be >= 1823")

        upg = self.st["year_fresnel_upgrade"].dropna()
        self.assertTrue(upg.between(1823, 2026).all())

        both = self.st.dropna(subset=["year_first_lit", "year_fresnel_upgrade"])
        self.assertTrue((both["year_fresnel_upgrade"] > both["year_first_lit"] + 1).all())

        pure = self.st[self.st["pure_fresnel_conversion_candidate"]]
        self.assertTrue(pure["year_fresnel_upgrade"].notna().all())
        self.assertFalse(pure["co_new_tower_at_fresnel"].any())
        self.assertFalse(pure["co_height_change_at_fresnel"].any())
        self.assertFalse(pure["co_relocation_at_fresnel"].any())

        # Evidence length strictly minimal (<= 245 chars) and present for every dated first_lit & fresnel_upgrade
        for col in ("evidence_first_lit", "evidence_subsequent_tower", "evidence_fresnel", "evidence_co_interventions"):
            non_null = self.st[col].dropna()
            self.assertTrue((non_null.str.len() <= 245).all(), f"{col} exceeds minimal evidence cap")
        self.assertTrue(self.st.loc[self.st["year_first_lit"].notna(), "evidence_first_lit"].notna().all())
        self.assertTrue(self.st.loc[self.st["year_fresnel_upgrade"].notna(), "evidence_fresnel"].notna().all())

        # License redistribution flag check
        for restricted_src in ("trinity_house", "nlb_wayback", "maritime_nz"):
            self.assertFalse(self.st.loc[self.st["source"] == restricted_src, "open_redistribution_ok"].any())
        for pd_src in ("nps_gov", "uscg_cg232_gutenberg"):
            self.assertTrue(self.st.loc[self.st["source"] == pd_src, "open_redistribution_ok"].all())

    def test_semantic_gate(self):
        from pipeline.chronicles.semantics import REVIEW
        reviewed = pd.read_csv(REVIEW)
        lit = self.ev.loc[self.ev.event_type.eq("first_lit")]
        self.assertEqual(len(lit),len(reviewed))
        self.assertTrue(lit.chronicle_id.is_unique)
        self.assertEqual(set(zip(lit.chronicle_id,lit.event_year)),set(zip(reviewed.chronicle_id,reviewed.year_first_lit)))
        self.assertTrue(lit.review_source.notna().all())
        for name in ("Billingsgate Island", "Kish Bank", "Inisheer"):
            rows=self.st[self.st.station_name.str.contains(name,case=False,na=False)]
            self.assertGreater(len(rows),0)
            self.assertTrue(rows.year_first_lit.isna().all())
        portland=self.cons[self.cons.pharos_name.eq("Portland Head Light")]
        self.assertEqual(list(portland.year_first_lit),[1791])
        self.assertTrue(self.cons.loc[self.cons.year_first_lit.isna(),"year_fresnel_upgrade"].isna().all())
        for k in ("co_characteristic_change_at_fresnel","co_fog_signal_at_fresnel","co_fuel_change_at_fresnel"):
            self.assertFalse(self.cons.loc[self.cons.pure_fresnel_conversion_candidate,k].any())

    def test_golden_benchmark_lighthouses(self) -> None:
        by_eid = self.cons.set_index("entity_id")

        # Eddystone (wd:Q1283084 or match by name): first lit 1698 vs Wikidata P571 1882!
        eddy = self.cons[self.cons["pharos_name"].str.contains("Eddystone", case=False, na=False)]
        self.assertEqual(len(eddy), 1)
        self.assertEqual(int(eddy.iloc[0]["year_first_lit"]), 1698)
        self.assertTrue(bool(eddy.iloc[0]["has_subsequent_tower"]))
        self.assertIn(1882, json.loads(eddy.iloc[0]["subsequent_tower_years_all"]))
        self.assertTrue(bool(eddy.iloc[0]["p571_equals_subsequent_tower"]))

        # Tory Island (wd:Q28375408): first lit 1832, pure Fresnel conversion 1862
        tory = by_eid.loc["wd:Q28375408"]
        self.assertEqual(int(tory["year_first_lit"]), 1832)
        self.assertEqual(int(tory["year_fresnel_upgrade"]), 1862)
        self.assertTrue(bool(tory["pure_fresnel_conversion_candidate"]))

        # Bakers Island MA (wd:Q4849264): first lit 1798 (not 1791 daymark), Fresnel upgrade 1855
        bakers = by_eid.loc["wd:Q4849264"]
        self.assertEqual(int(bakers["year_first_lit"]), 1798)
        self.assertEqual(int(bakers["year_fresnel_upgrade"]), 1855)
        self.assertTrue(bool(bakers["pure_fresnel_conversion_candidate"]))

        # Ocracoke (wd:Q4286368): first lit 1798 (or 1823), Fresnel upgrade 1854
        ocra = by_eid.loc["wd:Q4286368"]
        self.assertEqual(int(ocra["year_fresnel_upgrade"]), 1854)

        # Fire Island (wd:Q5451374): first lit 1826, rebuilt tower + 1st-order Fresnel in 1858 (NOT 1852 Congress!)
        fi = by_eid.loc["wd:Q5451374"]
        self.assertEqual(int(fi["year_first_lit"]), 1826)
        self.assertEqual(int(fi["year_fresnel_upgrade"]), 1858)
        self.assertTrue(bool(fi["co_new_tower_at_fresnel"]))
        self.assertFalse(bool(fi["pure_fresnel_conversion_candidate"]))

        # Flamborough Head: 1806 (NOT 1669 never kindled)
        flam = self.cons[self.cons["pharos_name"].str.contains("Flamborough", case=False, na=False)]
        self.assertEqual(len(flam), 1)
        self.assertEqual(int(flam.iloc[0]["year_first_lit"]), 1806)

        # Bell Rock: 1811 (NOT 1807 excavation)
        bell = self.cons[self.cons["pharos_name"].str.contains("Bell Rock", case=False, na=False)]
        self.assertEqual(len(bell), 1)
        self.assertEqual(int(bell.iloc[0]["year_first_lit"]), 1811)

        # Hartland Point: 1874 (NOT 2012 alternative structure!)
        hart = self.cons[self.cons["pharos_name"].str.contains("Hartland Point", case=False, na=False)]
        self.assertEqual(len(hart), 1)
        self.assertEqual(int(hart.iloc[0]["year_first_lit"]), 1874)


if __name__ == "__main__":
    unittest.main()
