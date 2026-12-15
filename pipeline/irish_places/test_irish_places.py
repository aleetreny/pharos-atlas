"""Automated unit and integration tests for pipeline.irish_places."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import pandas as pd

from pipeline.irish_places.config import (
    CASUALTIES_19C_PATH,
    MAX_ACCEPTED_UNCERTAINTY_M,
    MAX_NEW_BYTES,
    PROCESSED_OUT_DIR,
    RAW_OUT_DIR,
    REPO_ROOT,
    dir_size_bytes,
    sha256_file,
)
from pipeline.irish_places.gazetteer import is_in_island_of_ireland_waters, load_ireland_coastline
from pipeline.irish_places.geocoder import IrishMaritimeGeocoder, haversine_km
from pipeline.irish_places.parser import parse_place_of_loss, strip_embedded_dms


class TestIrishPlacesConservativeGeocoder(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.gaz_df = pd.read_parquet(PROCESSED_OUT_DIR / "irish_gazetteer_ie_ni.parquet")
        cls.coast = load_ireland_coastline()
        cls.geo = IrishMaritimeGeocoder(cls.gaz_df, cls.coast)

    def test_anti_county_imputation(self) -> None:
        bare_counties = [
            "Cork", "Wexford", "Wexford, near", "Dublin", "Dublin, near",
            "Waterford", "Waterford, off", "Wicklow", "Wicklow, off",
            "Donegal", "Donegal Coast", "Kerry", "Clare, on the coast",
            "Sligo", "Limerick", "Galway", "Co Wexford", "County Cork",
        ]
        for s in bare_counties:
            row, _ = self.geo.geocode_one("test", s)
            self.assertEqual(row["geocode_status"], "rejected", f"Expected reject for {s!r}")
            self.assertEqual(row["rejection_reason"], "county_or_county_homonym_only", f"Wrong reason for {s!r}")

    def test_anti_voyage_and_refuge_imputation(self) -> None:
        routes = [
            "Liverpool to Dublin",
            "Wexford and Dublin, between",
            "Cork, en route from Liverpool to",
            "New York and Queenstown, between",
            "Baltimore for Belfast",
            "Wicklow to Arklow",
            "Killoughter to Wicklow",
        ]
        for s in routes:
            row, _ = self.geo.geocode_one("test", s)
            self.assertEqual(row["geocode_status"], "rejected", f"Expected reject for {s!r}")
            self.assertEqual(row["rejection_reason"], "voyage_or_route_not_loss_site", f"Wrong reason for {s!r}")

        refuges = [
            "Waterford, at sea - put into",
            "Kilrush, Co Clare, put into (leaky)",
            "Kilrush, At sea - put into",
        ]
        for s in refuges:
            row, _ = self.geo.geocode_one("test", s)
            self.assertEqual(row["geocode_status"], "rejected", f"Expected reject for {s!r}")
            self.assertEqual(row["rejection_reason"], "refuge_port_or_at_sea", f"Wrong reason for {s!r}")

    def test_offshore_and_unit_disambiguation(self) -> None:
        offshore_cases = [
            "Fastnet, 56m W of",
            "Cork, Fastnet Lighthouse, 25m SE.",
            "Cape Clear, c. 170 miles S. of",
            "Old Head of Kinsale, Co Cork, c.12 miles SSE of",
            "Slyne Head, Co Galway, 10 leagues off",
            "Ballycotton, Co Cork, offshore",
            "Waterford Harbour, 25m off",
            "Queenstown (Cobh) 40 nautical (?) miles S. of",
        ]
        for s in offshore_cases:
            row, _ = self.geo.geocode_one("test", s)
            self.assertEqual(row["geocode_status"], "rejected", f"Expected offshore reject for {s!r}")
            self.assertEqual(row["rejection_reason"], "offshore_distance_exceeds_limit", f"Wrong reason for {s!r}")

        # Modern meters (>=80m) must remain meters, NOT miles!
        p_m = parse_place_of_loss("North Bull, approx. 500m SE of")
        self.assertIsNone(p_m.pre_rejection_reason)
        self.assertAlmostEqual(p_m.clauses[0].offset_distance_mid_m, 500.0, delta=1.0)

    def test_coarse_sea_and_broad_waterbodies_rejected(self) -> None:
        for s in ["South Coast of Ireland, off", "Coast of Ireland", "Irish Sea", "Irish Channel", "St. George's Channel"]:
            row, _ = self.geo.geocode_one("test", s)
            self.assertEqual(row["geocode_status"], "rejected")
            self.assertEqual(row["rejection_reason"], "coarse_sea_or_national_coast")

        for s in ["Galway Bay", "Donegal Bay", "Lough Swilly, Co Donegal", "Dingle Bay", "Bantry Bay", "River Shannon", "Shannon Estuary"]:
            row, _ = self.geo.geocode_one("test", s)
            self.assertEqual(row["geocode_status"], "rejected", f"Expected coarse waterbody reject for {s!r}")
            self.assertEqual(row["rejection_reason"], "coarse_broad_waterbody_or_river", f"Wrong reason for {s!r}")

    def test_ambiguity_and_context_conflicts_rejected(self) -> None:
        for s in ["Mizen Head", "Greenore Point", "Blackrock", "Greencastle", "Hare Island", "Kilrush"]:
            row, _ = self.geo.geocode_one("test", s)
            self.assertEqual(row["geocode_status"], "rejected", f"Expected ambiguous reject for {s!r}")
            self.assertEqual(row["rejection_reason"], "ambiguous_multiple_candidates", f"Wrong reason for {s!r}")

        for s in [
            "Downings Bay/Kincasslagh",
            "Roches Point, Co Cork, White Bay / Ballycotton, the Smiths",
            "Kilrush, Tarbert or Scattery",
            "Raghly, Sligo or Dawros, Donegal",
        ]:
            row, _ = self.geo.geocode_one("test", s)
            self.assertEqual(row["geocode_status"], "rejected", f"Expected conflict reject for {s!r}")
            self.assertEqual(row["rejection_reason"], "conflicting_alternative_locations", f"Wrong reason for {s!r}")

        for s in ["Dundalk, N Bull", "Drogheda, S Bull", "Blackrock, Galway"]:
            row, _ = self.geo.geocode_one("test", s)
            self.assertEqual(row["geocode_status"], "rejected", f"Expected mismatch reject for {s!r}")
            self.assertEqual(row["rejection_reason"], "county_or_context_mismatch", f"Wrong reason for {s!r}")

        for s in ["Arklow Bank, Co Wicklow (?)", "Drogheda ?", "Clandone (Glandore?)"]:
            row, _ = self.geo.geocode_one("test", s)
            self.assertEqual(row["geocode_status"], "rejected")
            self.assertEqual(row["rejection_reason"], "source_uncertainty_marker")

    def test_coastal_inland_homonym_separation(self) -> None:
        # Dungarvan must resolve to coastal Waterford (52.088), NEVER inland Kilkenny (52.590)!
        r_dung, _ = self.geo.geocode_one("test", "Dungarvan")
        self.assertEqual(r_dung["geocode_status"], "accepted")
        self.assertEqual(r_dung["ref_county"], "waterford")
        self.assertLess(r_dung["ref_lat"], 52.2)

        # Youghal Bay must resolve to coastal Cork/Waterford (51.93), NEVER inland Tipperary Lough Derg (52.89)!
        r_you, _ = self.geo.geocode_one("test", "Youghal Bay")
        self.assertEqual(r_you["geocode_status"], "accepted")
        self.assertLess(r_you["ref_lat"], 52.1)

    def test_reference_vs_casualty_projection_and_guards(self) -> None:
        # Directed bearing + distance offset -> separate ref vs projected casualty coords
        r_proj, _ = self.geo.geocode_one("test", "Hook Lighthouse, 2 miles E")
        self.assertEqual(r_proj["geocode_status"], "accepted")
        self.assertEqual(r_proj["casualty_position_basis"], "projected_bearing_distance")
        self.assertFalse(r_proj["position_equals_reference"])
        sep_km = haversine_km(r_proj["ref_lat"], r_proj["ref_lon"], r_proj["casualty_lat"], r_proj["casualty_lon"])
        self.assertAlmostEqual(sep_km, 3.704, delta=0.05)
        self.assertGreater(r_proj["uncertainty_radius_m"], 1500.0)

        # Undirected distance offset -> anchored at reference with full ring added to uncertainty
        r_undir, _ = self.geo.geocode_one("test", "Dublin Bay, Baily Lighthouse, 1 mile off")
        self.assertEqual(r_undir["geocode_status"], "accepted")
        self.assertEqual(r_undir["casualty_position_basis"], "reference_with_radial_uncertainty")
        self.assertTrue(r_undir["position_equals_reference"])
        self.assertGreaterEqual(r_undir["uncertainty_radius_m"], 2200.0)

        # Multi-place anchor guard: Loop Head, 3 miles NE of, Ross Point must NOT project 3 miles NE of Ross Point
        r_loop, _ = self.geo.geocode_one("test", "Loop Head, 3 miles NE of, Ross Point")
        self.assertEqual(r_loop["geocode_status"], "accepted")
        self.assertEqual(r_loop["ref_gazetteer_name"], "Ross Point")
        self.assertTrue(r_loop["position_equals_reference"])

        # Inland projection conflict caught by GSHHG coastline check
        r_inland, _ = self.geo.geocode_one("test", "Arklow, Co Wicklow, 5 miles N")
        self.assertEqual(r_inland["geocode_status"], "rejected")
        self.assertEqual(r_inland["rejection_reason"], "projected_position_inland_conflict")

        # Lightship / lighthouse anti-town-fallback guard
        r_carl, _ = self.geo.geocode_one("test", "Carlingford Lighthouse, 1.5 miles S, Carlingford Lough")
        self.assertEqual(r_carl["geocode_status"], "rejected")

    def test_dms_stripper_anti_leakage(self) -> None:
        raw = "Dublin Bay, approximately 3km NNE of Sandycove. 53 19 06.45N, 006 06 52.972W PA"
        stripped = strip_embedded_dms(raw)
        self.assertNotIn("53 19", stripped)
        self.assertNotIn("006 06", stripped)
        self.assertIn("Sandycove", stripped)


class TestArtifactsComplianceAndInvariants(unittest.TestCase):
    def test_gazetteer_zero_forbidden_sources(self) -> None:
        gaz = pd.read_parquet(PROCESSED_OUT_DIR / "irish_gazetteer_ie_ni.parquet")
        sources = set(gaz["source"].unique())
        licenses = set(gaz["license"].unique())
        for s in sources:
            for forbidden in ("wikidata", "wikimedia", "wikipedia", "osm", "openstreetmap", "ukho"):
                self.assertNotIn(forbidden, s.lower())
        self.assertTrue(licenses <= {"CC-BY-4.0 (GeoNames)", "US Public Domain (NGA List of Lights Pub. 114)"})
        # Strictly zero administrative centroids (feature_class == 'A')
        self.assertFalse((gaz["feature_class"] == "A").any())

    def test_output_tables_parity_and_invariants(self) -> None:
        c19 = pd.read_parquet(CASUALTIES_19C_PATH)
        target = c19[
            (c19["source_id"] == "ie_nms_wiid")
            & (c19["is_canonical_open_non_ukho"] == True)
            & (c19["has_valid_coords"] == False)
        ]

        geo_all = pd.read_parquet(PROCESSED_OUT_DIR / "irish_places_geocoded.parquet")
        acc = pd.read_parquet(PROCESSED_OUT_DIR / "irish_places_accepted.parquet")
        rej = pd.read_parquet(PROCESSED_OUT_DIR / "irish_places_rejected.parquet")
        cands = pd.read_parquet(PROCESSED_OUT_DIR / "irish_places_candidates.parquet")

        self.assertEqual(len(geo_all), len(target))
        self.assertEqual(set(geo_all["record_uid"]), set(target["record_uid"]))
        self.assertTrue(geo_all["record_uid"].is_unique)
        self.assertEqual(len(acc) + len(rej), len(geo_all))
        self.assertEqual(len(set(acc["record_uid"]) & set(rej["record_uid"])), 0)
        self.assertGreater(len(cands), 0)

        # Accepted invariants
        self.assertTrue(acc["ref_lat"].notna().all())
        self.assertTrue(acc["ref_lon"].notna().all())
        self.assertTrue(acc["casualty_lat"].notna().all())
        self.assertTrue(acc["casualty_lon"].notna().all())
        self.assertTrue((acc["uncertainty_radius_m"] <= MAX_ACCEPTED_UNCERTAINTY_M).all())
        self.assertTrue((acc["uncertainty_radius_m"] > 0).all())
        self.assertTrue(acc["rejection_reason"].isna().all())
        self.assertTrue(
            all(is_in_island_of_ireland_waters(float(la), float(lo)) for la, lo in zip(acc["casualty_lat"], acc["casualty_lon"]))
        )
        # No Wikidata/OSM/UKHO in accepted licenses
        self.assertTrue(
            set(acc["ref_gazetteer_license"].unique()) <= {"CC-BY-4.0 (GeoNames)", "US Public Domain (NGA List of Lights Pub. 114)"}
        )

        # Rejected invariants
        self.assertTrue(rej["rejection_reason"].notna().all())
        self.assertTrue(rej["casualty_lat"].isna().all())
        self.assertTrue(rej["casualty_lon"].isna().all())

    def test_manifest_sha256_budget_and_no_causal_claim(self) -> None:
        manifest = json.loads((PROCESSED_OUT_DIR / "artifacts_manifest.json").read_text(encoding="utf-8"))
        metrics = json.loads((PROCESSED_OUT_DIR / "irish_places_metrics.json").read_text(encoding="utf-8"))
        source_manifest = json.loads((RAW_OUT_DIR / "source_manifest.json").read_text(encoding="utf-8"))

        # Explicit non-causal claim
        self.assertFalse(metrics["causal_eligibility_claim"])
        self.assertTrue(source_manifest["policy"]["zero_osm"])
        self.assertTrue(source_manifest["policy"]["zero_wikimedia_wikipedia_wikidata"])
        self.assertTrue(source_manifest["policy"]["zero_ukho"])
        self.assertTrue(source_manifest["policy"]["zero_source_duplication"])

        # Disk budget strictly <= 450 MB
        total_bytes = dir_size_bytes(RAW_OUT_DIR) + dir_size_bytes(PROCESSED_OUT_DIR)
        self.assertLessEqual(total_bytes, MAX_NEW_BYTES)
        self.assertLessEqual(manifest["total_new_data_bytes"], MAX_NEW_BYTES)

        # Every file listed in artifacts_manifest.json exists and matches its SHA-256
        for item in manifest["files"]:
            p = REPO_ROOT / item["path"]
            self.assertTrue(p.exists(), f"Missing artifact: {p}")
            self.assertEqual(p.stat().st_size, item["size_bytes"])
            self.assertEqual(sha256_file(p), item["sha256"])

        # Upstream read-only input SHA-256 unchanged
        self.assertEqual(sha256_file(CASUALTIES_19C_PATH), metrics["input_dataset"]["sha256"])


if __name__ == "__main__":
    unittest.main()
