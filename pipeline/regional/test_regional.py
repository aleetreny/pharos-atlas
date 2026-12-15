"""Comprehensive verification and unit test suite for pipeline/regional/.

Tests:
1. Raw SHA-256 cache integrity & 650 MB disk budget compliance.
2. Strict license separation across disjoint Parquet files and row provenance.
3. Strict date semantics (never equating construction/establishment/repair/survey with first lighting).
4. Coordinate parsing and per-country geographic sanity bounds.
5. Strict anti-proximity-only cross-match invariants and read-only immutability of global stations.parquet.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

import pandas as pd

from pipeline.regional.common import (
    GLOBAL_STATIONS_PATH,
    MAX_DISK_BUDGET_BYTES,
    OUT_DIR,
    PERMISSIVE_TIERS,
    RAW_DIR,
    REPO_ROOT,
    file_sha256,
    normalize_admiralty,
    parse_dms_value,
    total_regional_bytes,
)
from pipeline.regional.compare import name_similarity
from pipeline.regional.normalize import (
    _parse_dgll_dms,
    extract_ar_shn_dates,
    extract_dgll_dates,
    extract_tr_kegm_dates,
    extract_tw_dates,
)


class TestParsersAndDateSemantics(unittest.TestCase):
    def test_dgll_dms_typography_quirks(self) -> None:
        # CJK entering-tone degree mark (Chennai)
        self.assertAlmostEqual(_parse_dgll_dms("13\u302b 02\u2019 22\u201d N", is_lat=True), 13.039444, places=4)
        self.assertAlmostEqual(_parse_dgll_dms("80\u302b16\u2019 51\u201d E", is_lat=False), 80.280833, places=4)
        # Superscript-0 rendered as trailing 0 (Aves / Baruva)
        self.assertAlmostEqual(_parse_dgll_dms("120 54.87\u2019N", is_lat=True), 12.9145, places=4)
        self.assertAlmostEqual(_parse_dgll_dms("930 56.10\u2019E", is_lat=False), 93.935, places=4)
        # Decimal-minute quote typo (Ammapattinam)
        self.assertAlmostEqual(_parse_dgll_dms("10\u00ba.00\u2019.65\u201d N", is_lat=True), 10.010833, places=4)
        self.assertAlmostEqual(_parse_dgll_dms("79\u00ba.13\u2019.74\u201d E", is_lat=False), 79.229, places=4)
        # Spaced decimal & comma (Arnala)
        self.assertAlmostEqual(_parse_dgll_dms("19\u00b0 27. 40\u2019, N", is_lat=True), 19.456667, places=4)
        # Symbol-font PUA degree sign (VTS MCC Kandla), backtick (Tarapur), fused superscript-0 (Samiyani / Azhikode)
        self.assertAlmostEqual(_parse_dgll_dms("23\uf0b000.965\u2019N", is_lat=True), 23.016083, places=4)
        self.assertAlmostEqual(_parse_dgll_dms("19` 50\u2019 7\u201dN", is_lat=True), 19.835278, places=4)
        self.assertAlmostEqual(_parse_dgll_dms("22029 3\u201dN", is_lat=True), 22.484167, places=4)
        self.assertAlmostEqual(_parse_dgll_dms("10011.9\u2019 N", is_lat=True), 10.198333, places=4)
        # Upstream invalid DMS (seconds >= 60) MUST return None (never guessed)
        self.assertIsNone(_parse_dgll_dms("10\u00b0 54\u201999\u201d N", is_lat=True))

    def test_korean_hyphen_dms(self) -> None:
        self.assertAlmostEqual(parse_dms_value("35-12-52.2N"), 35.2145, places=4)
        self.assertAlmostEqual(parse_dms_value("129-13-29.1E"), 129.22475, places=4)

    def test_admiralty_normalization(self) -> None:
        self.assertEqual(normalize_admiralty("F 0726"), "F0726")
        self.assertEqual(normalize_admiralty("G.1046,3"), "G1046.3")
        self.assertEqual(normalize_admiralty("G-0668"), "G0668")

    def test_ar_shn_first_lit_vs_construction(self) -> None:
        # Unambiguous first lighting with "del mismo año"
        d1 = extract_ar_shn_dates("Los trabajos para su construcción comenzaron en 1928 y fue librado al servicio el 20 de diciembre del mismo año.")
        self.assertEqual(d1["year_first_lit"], 1928)
        # Construction ONLY -> year_first_lit MUST remain None!
        d2 = extract_ar_shn_dates("Fué construido en enero de 1952 por la comisión a cargo del Comandante.")
        self.assertIsNone(d2["year_first_lit"])
        self.assertEqual(d2["year_tower_built"], 1952)

    def test_tw_rebuilt_tower_guard(self) -> None:
        # Kaohsiung: built 1883, rebuilt & lit 1918 -> MUST NOT assign 1918 to year_first_lit!
        kh = "西元1883(清光緒9年)由英籍技師哈爾定建造。日治時期在原址旁重建新塔，並於1918年(日大正7年)完工點燈。"
        d_kh = extract_tw_dates(kh)
        self.assertIsNone(d_kh["year_first_lit"])
        self.assertEqual(d_kh["year_tower_built"], 1918)
        # Sandiaojiao: unambiguous first lighting 1935
        sd = "新北市貢寮區三貂角，於西元1935年(日昭和10年)5月1日點燈啟用。"
        d_sd = extract_tw_dates(sd)
        self.assertEqual(d_sd["year_first_lit"], 1935)
        # Mudouyu: construction completed 1902 only -> NOT year_first_lit
        md = "西元1902年(日明治35年)完工的目斗嶼燈塔，位於澎湖縣北端目斗嶼島上。"
        d_md = extract_tw_dates(md)
        self.assertIsNone(d_md["year_first_lit"])
        self.assertEqual(d_md["year_tower_built"], 1902)

    def test_dgll_rebuilt_tower_guard(self) -> None:
        # Chennai: 1st Lighthouse (1796) in HTML, Master Ledger Date of commissioning 10-01-1977 (4th tower)
        d = extract_dgll_dates(
            "1. 1st Lighthouse (1796) :- The City's first light house functioned since 1796.",
            "34   10-01-1977\nDate of commissioning\n",
        )
        self.assertEqual(d["year_first_lit"], 1796)
        self.assertEqual(d["year_tower_built"], 1977)
        # Master Ledger commissioning date alone (without first-lighting prose) -> year_station_established, NOT year_first_lit
        d2 = extract_dgll_dates("", "30   04.11.1971\nDate of commissioning\n")
        self.assertIsNone(d2["year_first_lit"])
        self.assertEqual(d2["year_station_established"], 1971)
        # Decade/century string ("1800's") MUST NOT become year_first_lit=1800
        d3 = extract_dgll_dates("This was the first lighthouse built by the British in the 1800\u2019s.", "")
        self.assertIsNone(d3["year_first_lit"])
        # "first Lighthouse was constructed in 1821" -> year_first_construction, NOT year_first_lit
        d4 = extract_dgll_dates("The first Lighthouse was constructed in the year 1821 on a 20m wooden tripod.", "")
        self.assertIsNone(d4["year_first_lit"])
        self.assertEqual(d4["year_first_construction"], 1821)
        # Puducherry: first beamed light 1836 vs new lighthouse completed 1979
        d5 = extract_dgll_dates(
            "The lighthouse had first beamed light on 1st September 1836 and it was deactivated in 1979. "
            "Further, the Directorate started the construction of new lighthouse in 1975 and completed in 31st March 1979.",
            "30 10-12-1979\nDate of commissioning\n",
        )
        self.assertEqual(d5["year_first_lit"], 1836)
        self.assertEqual(d5["year_tower_built"], 1979)
        # Diu-head: old lighthouse constructed 1882, new lighthouse commissioned 1969 -> year_first_lit MUST be None
        d6 = extract_dgll_dates(
            "The old Lighthouse structure was constructed in 1882 by the Baroda State. "
            "The new lighthouse was commissioned into service on 1st February 1969.",
            "30 01/02/1969\nDate of commissioning\n",
        )
        self.assertIsNone(d6["year_first_lit"])
        self.assertEqual(d6["year_first_construction"], 1882)
        self.assertEqual(d6["year_tower_built"], 1969)

    def test_tr_kegm_shipwreck_and_construction_guards(self) -> None:
        # Ahirkapi: 1755 shipwreck anecdote MUST NOT be extracted; 1857 construction -> year_tower_built, NOT year_first_lit
        desc = "1755 yıllarında bir kalyon karaya oturmuş. 1857 yılında Fransız müteahhitler tarafından yaptırılmıştır."
        d = extract_tr_kegm_dates(desc)
        self.assertIsNone(d["year_first_lit"])
        self.assertEqual(d["year_tower_built"], 1857)

    def test_name_similarity_multilingual(self) -> None:
        seq, _, shared, _ = name_similarity(["ANADOLU FENERİ"], "Anadolu Lighthouse")
        self.assertGreaterEqual(seq, 0.90)
        self.assertGreaterEqual(shared, 1)
        seq2, _, shared2, _ = name_similarity(["Ras Spartel (Cabo Espartel)"], "Cap Spartel Lighthouse")
        self.assertGreaterEqual(seq2, 0.85)
        self.assertGreaterEqual(shared2, 1)


class TestRegionalArtifactsAndInvariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.df = pd.read_parquet(OUT_DIR / "stations.parquet")
        cls.df_perm = pd.read_parquet(OUT_DIR / "stations_permissive.parquet")
        cls.df_odbl = pd.read_parquet(OUT_DIR / "stations_sharealike_odbl.parquet")
        cls.df_rest = pd.read_parquet(OUT_DIR / "stations_restricted_reference.parquet")
        cls.cm = pd.read_parquet(OUT_DIR / "global_station_crossmatch.parquet")
        cls.manifest = json.loads((OUT_DIR / "raw_manifest.json").read_text(encoding="utf-8"))
        cls.cm_summary = json.loads((OUT_DIR / "crossmatch_summary.json").read_text(encoding="utf-8"))

    def test_disk_budget_under_650mb(self) -> None:
        used = total_regional_bytes()
        self.assertLessEqual(used, MAX_DISK_BUDGET_BYTES, f"Exceeded 650 MB budget: {used} B")

    def test_raw_manifest_sha256_verified(self) -> None:
        self.assertGreater(len(self.manifest), 100)
        for item in self.manifest:
            p = REPO_ROOT / item["path"]
            self.assertTrue(p.exists(), f"Missing cached raw file: {item['path']}")
            self.assertEqual(file_sha256(p), item["sha256"], f"SHA-256 mismatch: {item['path']}")

    def test_ibge_mixed_codes(self) -> None:
        from pipeline.regional.normalize import ibge_mark

        self.assertEqual(ibge_mark("Farolete Desertas"), "minor_light")
        self.assertEqual(ibge_mark("Farol de Natal"), "lighthouse")
        for name in [None, "Ruínas do antigo Farol das Rocas", "Rádio farol de São Thomé"]:
            self.assertEqual(ibge_mark(name), "farol_or_farolete")
        br = self.df[self.df.source.eq("br_ibge_bc250")]
        self.assertTrue(br.structure_desc.eq("Farol ou farolete").all())
        self.assertEqual(br.station_type.value_counts().to_dict(),
                         {"lighthouse": 185, "minor_light": 79, "farol_or_farolete": 62})

    def test_license_disjoint_partition(self) -> None:
        self.assertEqual(len(self.df), len(self.df_perm) + len(self.df_odbl) + len(self.df_rest))
        self.assertTrue(set(self.df_perm["license_tier"].unique()).issubset(PERMISSIVE_TIERS))
        self.assertTrue(set(self.df_odbl["license_tier"].unique()) <= {"sharealike_odbl"})
        self.assertTrue(set(self.df_rest["license_tier"].unique()) <= {"restricted_reference"})
        # Zero overlap of source sets between tiers
        s_perm = set(self.df_perm["source"].unique())
        s_odbl = set(self.df_odbl["source"].unique())
        s_rest = set(self.df_rest["source"].unique())
        self.assertEqual(len(s_perm & s_odbl), 0)
        self.assertEqual(len(s_perm & s_rest), 0)
        self.assertEqual(len(s_odbl & s_rest), 0)
        self.assertEqual(int(self.df["license"].isna().sum()), 0)
        self.assertEqual(int(self.df["raw_sha256"].isna().sum()), 0)

    def test_strict_date_semantics_in_parquet(self) -> None:
        # Sources that NEVER provide unambiguous first lighting MUST have 0 year_first_lit!
        no_first_lit_sources = {
            "uy_sohma",
            "ma_equipement",
            "co_dimar",
            "ec_inocar",
            "br_ibge_bc250",
            "kr_khoa_lndmrk",
            "kr_khoa_litflt",
            "kr_mof_busan",
            "jp_jcg_supplements",
            "jp_jcg_meiji",
        }
        sub_zero = self.df[self.df["source"].isin(no_first_lit_sources)]
        self.assertEqual(int(sub_zero["year_first_lit"].notna().sum()), 0)

        # Every populated year_first_lit must have evidence quote and sane calendar year
        fl = self.df[self.df["year_first_lit"].notna()]
        self.assertGreater(len(fl), 40)
        self.assertTrue((fl["year_first_lit"] >= 1700).all() and (fl["year_first_lit"] <= 2026).all())
        self.assertEqual(int(fl["date_evidence_quote"].isna().sum()), 0)

    def test_coordinates_valid_and_in_country_bounds(self) -> None:
        has_c = self.df[self.df["lat"].notna() & self.df["lon"].notna()]
        self.assertGreater(len(has_c), 5000)
        # No null-island (0,0)
        null_island = has_c[(has_c["lat"].abs() < 1e-5) & (has_c["lon"].abs() < 1e-5)]
        self.assertEqual(len(null_island), 0)

        bounds = {
            "in_dgll": (5.0, 25.5, 67.0, 95.5),
            "br_ibge_bc250": (-35.0, 6.0, -74.5, -28.0),
            "tr_kegm": (35.0, 43.0, 25.0, 45.0),
            "tw_motcmpb": (9.5, 27.0, 113.5, 123.0),
            "kr_khoa_lndmrk": (-12.0, 50.0, 95.0, 155.0),
            "kr_khoa_litflt": (32.0, 39.0, 124.0, 132.5),
            "kr_mof_busan": (32.0, 39.0, 124.0, 132.5),
            "co_dimar": (1.0, 16.5, -83.0, -70.0),
            "ec_inocar": (-5.5, 2.0, -93.0, -75.0),
            "uy_sohma": (-36.0, -32.0, -59.0, -52.0),
            "ar_shn_wfs": (-70.0, -33.0, -75.0, -50.0),
        }
        for src, (la0, la1, lo0, lo1) in bounds.items():
            sub = has_c[has_c["source"] == src]
            self.assertGreater(len(sub), 0, f"No coordinates for {src}")
            bad = sub[(sub["lat"] < la0) | (sub["lat"] > la1) | (sub["lon"] < lo0) | (sub["lon"] > lo1)]
            self.assertEqual(len(bad), 0, f"Out-of-bounds coords in {src}: {bad[['source_id','name','lat','lon']].head(3)}")

        # Taiwan must have all 36 lighthouses with real WGS-84 coordinates (none corrupted by WGS84 header)
        tw = has_c[has_c["source"] == "tw_motcmpb"]
        self.assertEqual(len(tw), 36)

        # KHOA rows attributed to South Korea (country == "KR") must fall strictly inside Korea bounds
        khoa_kr = has_c[(has_c["source"] == "kr_khoa_lndmrk") & (has_c["country"] == "KR")]
        self.assertGreater(len(khoa_kr), 1500)
        bad_kr = khoa_kr[(khoa_kr["lat"] < 32.0) | (khoa_kr["lat"] > 39.0) | (khoa_kr["lon"] < 124.0) | (khoa_kr["lon"] > 132.5)]
        self.assertEqual(len(bad_kr), 0)

        # Busan MOF: verify sole station west of 128E is documented upstream CSV typo A00029 (126E vs 129E)
        busan_west = has_c[(has_c["source"] == "kr_mof_busan") & (has_c["lon"] < 128.0)]
        self.assertEqual(busan_west["source_id"].tolist(), ["kr_busan_A00029"])

    def test_crossmatch_anti_proximity_and_global_immutability(self) -> None:
        # Verify global stations.parquet was NOT modified
        self.assertEqual(file_sha256(GLOBAL_STATIONS_PATH), self.cm_summary["global_stations_sha256"])
        self.assertEqual(len(self.cm), len(self.df))

        # Quarantined statuses MUST NEVER confirm identity!
        quarantined = self.cm[
            self.cm["match_status"].isin([
                "proximity_only_unverified",
                "ambiguous_multi_candidate",
                "ambiguous_name_no_coords",
                "admiralty_id_far_mismatch",
            ])
        ]
        self.assertEqual(int(quarantined["identity_confirmed"].sum()), 0)
        self.assertEqual(int(quarantined["global_station_id"].notna().sum()), 0)
        self.assertEqual(int(quarantined["strict_new_spatial_coverage"].sum()), 0)

        # Every confirmed Admiralty match with coordinates must be <= 2500 m
        adm_ok = self.cm[(self.cm["match_status"] == "corroborated_admiralty") & (self.cm["matched_distance_m"].notna())]
        self.assertTrue((adm_ok["matched_distance_m"] <= 2500.0).all())

        # Every strict_new_spatial_coverage row must be > 1000 m from nearest global station
        new_sp = self.cm[self.cm["strict_new_spatial_coverage"]]
        self.assertGreater(len(new_sp), 100)
        self.assertTrue((new_sp["nearest_global_distance_m"] > 1000.0).all())
        self.assertEqual(int(new_sp["identity_confirmed"].sum()), 0)

        # Every matched global_station_id actually exists in global stations.parquet
        glob_ids = set(pd.read_parquet(GLOBAL_STATIONS_PATH, columns=["station_id"])["station_id"].astype(str))
        matched_ids = set(self.cm.loc[self.cm["identity_confirmed"], "global_station_id"].astype(str))
        self.assertTrue(matched_ids.issubset(glob_ids))


if __name__ == "__main__":
    unittest.main()
