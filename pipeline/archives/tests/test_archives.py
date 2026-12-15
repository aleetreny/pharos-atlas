"""Unit and artifact-integrity test suite for pipeline/archives (stdlib unittest)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import pandas as pd

from pipeline.archives.config import (
    MAX_TOTAL_BYTES,
    PROCESSED_ARCHIVES_DIR,
    RAW_ARCHIVES_DIR,
    compute_archives_disk_usage,
    sha256_bytes,
    sha256_file,
)
from pipeline.archives.extract_ocr import classify_night_day, normalize_fresnel_order
from pipeline.archives.geocode import (
    PRIME_MERIDIAN_OFFSETS_DEG,
    extract_place_and_admin,
    normalize_place_name,
    parse_dms_value,
)
from pipeline.archives.indexer import reconstruct_lines_from_words
from pipeline.archives.validate import (
    check_accounting_identity,
    check_horizontal_sum,
    check_vertical_sum,
    parse_strict_int,
)


class TestArchivePrimitives(unittest.TestCase):
    def test_dms_greenwich_and_historical_meridians(self) -> None:
        # Cape Hatteras approx 35° 15' 14" N, 75° 31' 18" W (Greenwich)
        lat = parse_dms_value("35° 15' 14\" N", "lat", prime_meridian="greenwich")
        lon = parse_dms_value("75° 31' 18\" W", "lon", prime_meridian="greenwich")
        self.assertIsNotNone(lat)
        self.assertIsNotNone(lon)
        self.assertAlmostEqual(lat, 35.253889, places=4)
        self.assertAlmostEqual(lon, -75.521667, places=4)

        # Phare de Cordouan: 3° 30' 24" Ouest de Paris -> ~ -1.1694 deg W of Greenwich
        lon_paris_to_wgs = parse_dms_value("3° 30' 24\" O", "lon", prime_meridian="paris")
        self.assertIsNotNone(lon_paris_to_wgs)
        expected = -(3.0 + 30.0 / 60.0 + 24.0 / 3600.0) + PRIME_MERIDIAN_OFFSETS_DEG["paris"]
        self.assertAlmostEqual(lon_paris_to_wgs, expected, places=4)
        self.assertAlmostEqual(lon_paris_to_wgs, -1.169438, places=4)

        # Cabo Finisterre relative to San Fernando / Cadiz: ~3° 03' 40" W of Cadiz -> ~ -9.2667 deg W of Greenwich
        lon_cadiz = parse_dms_value("3° 03' 40\" W", "lon", prime_meridian="san_fernando")
        self.assertIsNotNone(lon_cadiz)
        self.assertAlmostEqual(lon_cadiz, -9.266667, places=3)

        # Space-separated DD MM SS format (1874 Dominion of Canada / Admiralty Light Lists)
        self.assertAlmostEqual(parse_dms_value("51 27 35", "lat", default_hemi="N"), 51.459722, places=4)
        self.assertAlmostEqual(parse_dms_value("56 50 55", "lon", default_hemi="W"), -56.848611, places=4)

        # Reject invalid minutes >= 60
        self.assertIsNone(parse_dms_value("42° 75' 00\" N", "lat"))

    def test_real_ocr_extractors_on_primary_samples(self) -> None:
        from pipeline.archives.extract_ocr import (
            extract_ireland_canada_india_casualties,
            extract_uk_bot_statistical_tables,
            extract_uslhb_light_changes,
            extract_uslss_district_summaries,
        )

        # 1. USLSS 1879 District 2 & District 3 accounting identity checks (including real $ -> 8 OCR bug)
        uslss_pages = [
            {
                "pdf_page": 20,
                "printed_page": "14",
                "ocr_source": "ia_djvu_xml",
                "text": "\n".join(
                    [
                        "District No. 2.",
                        "Value of vessels   |   $90,290",
                        "Value of cargoes   |   $66, 700",
                        "Total value of property   |   $156, 990",
                        "Number of persons on board vessels   |   128",
                        "Number of persons saved   |   124",
                        "Number of persons lost   |   4",
                        "Value of property saved   |   $112,575",
                        "Value of property lost   |   $44,415",
                        "District No. 3.",
                        "Value of vessels   |   $276,800",
                        "Value of cargoes   |   $158, 646",
                        "Total value of property   |   $435, 446",
                        "Value of property saved   |   8212,126",
                        "Value of property lost   |   $223,320",
                    ]
                ),
            }
        ]
        uslss_vol = {"volume_id": "test_uslss", "series": "uslss_annual_report", "country": "US", "target_year": "1879"}
        chks = extract_uslss_district_summaries(uslss_pages, uslss_vol, {20})
        self.assertEqual(len(chks), 5)
        self.assertEqual(sum(1 for c in chks if c["exact_match"]), 4)
        bad = [c for c in chks if not c["exact_match"]][0]
        self.assertEqual(bad["diagnosis"], "ocr_dollar_sign_read_as_8")

        # 2. British India 1878 facing page: Daylight/Darkness + Do. propagation + explicit Lat/Lon
        india_pages = [
            {
                "pdf_page": 27,
                "printed_page": "19",
                "ocr_source": "ia_djvu_xml",
                "text": "\n".join(
                    [
                        "DURING THE YEAR 1878—continued.",
                        "Whether wreck occurred at daylight or in darkness. | Position of wreck | General locality | Nature of disaster and cause",
                        "Daylight | Calicut Light-house bearing S.E. | Malabar Coast | Stranding. Caused by carelessness. | None lost",
                        "Darkness | In latitude 8 2 N., and longitude 78 51 E. | Gulf of Manar | Foundering. Caused by stress of weather. | 6 lost",
                        "Do. | On the south side of Port of Isakapalli | Coromandel Coast | Stranding. Caused by stress of weather. | None lost",
                    ]
                ),
            }
        ]
        in_vol = {"volume_id": "test_in", "series": "india_wrecks_casualties", "country": "IN", "target_year": "1878-1880"}
        in_rows = extract_ireland_canada_india_casualties(india_pages, in_vol, {27})
        self.assertEqual(len(in_rows), 3)
        self.assertEqual([r["night_or_day_flag"] for r in in_rows], ["day", "night", "night"])
        self.assertAlmostEqual(in_rows[1]["printed_lat_wgs84"], 8.033333, places=3)
        self.assertAlmostEqual(in_rows[1]["printed_lon_wgs84"], 78.85, places=3)
        self.assertEqual(in_rows[1]["lives_lost"], 6)

        # 3. UK Board of Trade Table No. 121 (exact row + anti-survivorship OCR corruption row)
        bot_pages = [
            {
                "pdf_page": 232,
                "printed_page": "228",
                "ocr_source": "pdf_text_layer",
                "text": "\n".join(
                    [
                        "No. 121.—Vessels belonging to the United Kingdom TOTALLY LOST at Sea",
                        "Sailing. Steam. Total.",
                        "1874  701  183,014  97  61,291  798  244,305",
                        "1880  736  10/,038  99  65,112  835  262,150",
                    ]
                ),
            }
        ]
        bot_vol = {"volume_id": "test_bot", "series": "uk_bot_statistical_abstract", "country": "UK", "target_year": "1875-1891"}
        s_rows, b_chks = extract_uk_bot_statistical_tables(bot_pages, bot_vol, {232})
        self.assertEqual(len(s_rows), 1)
        self.assertEqual(len(b_chks), 3)
        self.assertEqual(sum(1 for c in b_chks if c["exact_match"]), 2)
        self.assertEqual([c for c in b_chks if not c["exact_match"]][0]["diagnosis"], "ocr_alphanumeric_corruption")

        # 4. US Light-House Board Fresnel upgrade event parser
        uslhb_pages = [
            {
                "pdf_page": 29,
                "printed_page": "16",
                "ocr_source": "ia_djvu_xml",
                "text": "\n".join(
                    [
                        "CHANGES IN LIGHTS.",
                        "Ontonagon Pierhead light-station, Lake Superior, Michigan. — Light changed from temporary post lantern to fourth order November 10, 1900.",
                    ]
                ),
            }
        ]
        lh_vol = {"volume_id": "test_uslhb", "series": "us_lighthouse_board", "country": "US", "target_year": "1901"}
        lh_rows = extract_uslhb_light_changes(uslhb_pages, lh_vol, {29})
        self.assertEqual(len(lh_rows), 1)
        self.assertEqual(lh_rows[0]["fresnel_order"], "4th")
        self.assertEqual(lh_rows[0]["year_refitted_or_rebuilt"], 1900)

        # 5. USLSS monthly cross-table Total row sum + OCR alphanumeric corruption detection
        from pipeline.archives.extract_ocr import extract_uslss_monthly_cross_table_checks

        m_pages = [
            {
                "pdf_page": 313,
                "printed_page": "305",
                "ocr_source": "ia_djvu_xml",
                "text": "\n".join(
                    [
                        "Table 4. — Abstract of returns of disasters to vessels on the Atlantic and Gulf coasts",
                        "Total   |   41  97  83  114  96  86  101  73  79  63  46  58  937",
                        "Total of class 1   |   29   |   184   |   123   |   33ft",
                    ]
                ),
            }
        ]
        m_chks = extract_uslss_monthly_cross_table_checks(m_pages, uslss_vol, {313})
        self.assertEqual(len(m_chks), 2)
        self.assertTrue(m_chks[0]["exact_match"])
        self.assertFalse(m_chks[1]["exact_match"])
        self.assertEqual(m_chks[1]["diagnosis"], "ocr_alphanumeric_corruption")

    def test_place_normalization_and_admin_extraction(self) -> None:
        place, admin, dist = extract_place_and_admin("2 miles east of Cape Hatteras, N. C.", "US")
        self.assertEqual(admin, "NC")
        self.assertEqual(normalize_place_name(place), "cape hatteras")
        self.assertIn("2 miles east of", dist or "")

        place_ca, admin_ca, _ = extract_place_and_admin("Off Sable Island, N. S.", "CA")
        self.assertEqual(admin_ca, "07")
        self.assertEqual(normalize_place_name(place_ca), "sable island")

        self.assertEqual(normalize_place_name("Phare de Cordouan"), "cordouan")
        self.assertEqual(normalize_place_name("Pt. Judith L. H."), "point judith l h")

    def test_night_day_and_fresnel_classifiers(self) -> None:
        self.assertEqual(classify_night_day("During the night"), "night")
        self.assertEqual(classify_night_day("2 o'clock in the morning"), "night")
        self.assertEqual(classify_night_day("10:30 p.m."), "night")
        self.assertEqual(classify_night_day("1 o'clock in the afternoon"), "day")
        self.assertEqual(classify_night_day("5 p. m."), "day")
        self.assertEqual(classify_night_day("at daylight"), "day")
        self.assertEqual(classify_night_day(None), "unknown")

        self.assertEqual(normalize_fresnel_order("1st order Fresnel"), ("1st", "fresnel_dioptric"))
        self.assertEqual(normalize_fresnel_order("3e ordre lenticulaire"), ("3rd", "fresnel_dioptric"))
        self.assertEqual(normalize_fresnel_order("2d-order"), ("2nd", "fresnel_dioptric"))
        self.assertEqual(normalize_fresnel_order("Reflectors (catoptric)"), ("reflector_catoptric", "catoptric_reflector"))

    def test_arithmetic_validators_and_ocr_error_diagnosis(self) -> None:
        self.assertEqual(parse_strict_int("$156, 990"), 156990)
        self.assertEqual(parse_strict_int("222,217"), 222217)
        self.assertIsNone(parse_strict_int("10/,038"))

        # Exact match vertical check (USLSS 1879 Table 12: 35 + 355 + 325 + 221 = 936)
        v_ok = check_vertical_sum([35, 355, 325, 221], 936, ["936"])
        self.assertTrue(v_ok["exact_match"])
        self.assertEqual(v_ok["diagnosis"], "exact_match")

        # Exact accounting identity (USLSS 1879 District 2: $90,290 + $66,700 = $156,990)
        id_ok = check_accounting_identity("vessels_plus_cargoes", [90290, 66700], 156990)
        self.assertTrue(id_ok["exact_match"])

        # OCR corruption detection ($212,126 misread as 8212,126 in USLSS 1879 District 3)
        id_bad = check_accounting_identity(
            "saved_plus_lost", [8212126, 223320], 435446, ["8212,126", "$223,320", "$435,446"]
        )
        self.assertFalse(id_bad["exact_match"])
        self.assertEqual(id_bad["diagnosis"], "ocr_dollar_sign_read_as_8")

        # Horizontal check (USLSS Table 5: 13 + 190 + 114 = 317)
        h_ok = check_horizontal_sum([13, 190, 114], 317)
        self.assertTrue(h_ok["exact_match"])

    def test_djvu_word_box_line_reconstruction(self) -> None:
        words = [
            (10, 100, 90, 120, "District"),
            (100, 100, 130, 120, "1"),
            (400, 101, 480, 121, "$156,990"),
            (10, 150, 90, 170, "District"),
            (100, 150, 130, 170, "2"),
            (400, 151, 480, 171, "$435,446"),
        ]
        lines = reconstruct_lines_from_words(words)
        self.assertEqual(len(lines), 2)
        self.assertIn("|", lines[0])
        self.assertIn("$156,990", lines[0])
        self.assertIn("$435,446", lines[1])

    def test_sha256_consistency(self) -> None:
        import hashlib

        expected = hashlib.sha256(b"pharos-atlas").hexdigest()
        self.assertEqual(sha256_bytes(b"pharos-atlas"), expected)
        self.assertEqual(len(expected), 64)

    def test_stop_place_names_rejected(self) -> None:
        from pipeline.archives.geocode import MaritimeGeocoder

        self.assertEqual(MaritimeGeocoder._name_variants("INDEX"), [])
        self.assertEqual(MaritimeGeocoder._name_variants("Light"), [])
        self.assertEqual(MaritimeGeocoder._name_variants("Total"), [])
        self.assertIn("cape hatteras", MaritimeGeocoder._name_variants("Cape Hatteras"))

    def test_catalog_select_best_ia_files(self) -> None:
        from pipeline.archives.catalog import select_best_ia_files

        files = [
            {"name": "vol_bw.pdf", "source": "derivative", "size": "1000"},
            {"name": "vol.pdf", "source": "derivative", "size": "2000"},
            {"name": "vol_orig.pdf", "source": "original", "size": "1500"},
            {"name": "vol_djvu.xml", "size": "500"},
            {"name": "vol_djvu.txt", "size": "200"},
            {"name": "vol_chocr.html.gz", "size": "400"},
            {"name": "vol_scandata.xml", "size": "100"},
            {"name": "vol_page_numbers.json", "size": "50"},
        ]
        picked = select_best_ia_files(files)
        self.assertEqual(picked["pdf"]["name"], "vol.pdf")
        self.assertEqual(picked["djvu_xml"]["name"], "vol_djvu.xml")
        self.assertEqual(picked["djvu_txt"]["name"], "vol_djvu.txt")
        self.assertEqual(picked["hocr"]["name"], "vol_chocr.html.gz")
        self.assertEqual(picked["scandata"]["name"], "vol_scandata.xml")
        self.assertEqual(picked["page_numbers"]["name"], "vol_page_numbers.json")

    def test_indexer_scoring_toc_rejection_and_internal_year(self) -> None:
        import tempfile
        from pipeline.archives.indexer import (
            detect_internal_year_span,
            load_page_number_map,
            score_and_classify_page,
        )

        vol = {
            "volume_id": "test_vol",
            "repository": "internet_archive",
            "series": "uslss_annual_report",
            "country": "US",
            "pillar": "casualties",
            "target_year": "1880",
        }
        table_lines = [
            "Table 4. — Abstract of returns of disasters on the Atlantic coast, 1880",
            "Month | Vessels | Tons | Value | Saved | Lost",
            "July 12 | Sch. Star | 120 | $4,000 | 6 | 0",
            "Aug. 3 | Brig Wave | 210 | $8,500 | 8 | 1",
            "Sept. 9 | Str. Comet | 450 | $22,000 | 14 | 0",
            "Oct. 18 | Sloop Gull | 45 | $1,200 | 3 | 0",
            "Nov. 22 | Bark Hope | 380 | $12,000 | 10 | 2",
            "Total | 5 | 1,205 | $47,700 | 41 | 3",
        ]
        tab_page = {
            "pdf_page": 50,
            "ocr_source": "ia_djvu_xml",
            "word_count": sum(len(ln.split()) for ln in table_lines),
            "lines": table_lines,
            "text": "\n".join(table_lines),
        }
        scored_tab = score_and_classify_page(vol, tab_page, "42")
        self.assertTrue(scored_tab["is_genuine_table"])
        self.assertTrue(scored_tab["has_subtotal_or_total_row"])
        self.assertEqual(scored_tab["printed_page"], "42")

        toc_lines = [
            "TABLE OF CONTENTS.",
            "Report of General Superintendent ........ 5",
            "Services of Crews ........ 65",
            "Table of Wrecks ........ 120",
            "Summary of Disasters ........ 210",
            "List of Places ........ 260",
            "Index ........ 310",
        ]
        toc_page = {
            "pdf_page": 3,
            "ocr_source": "ia_djvu_xml",
            "word_count": sum(len(ln.split()) for ln in toc_lines),
            "lines": toc_lines,
            "text": "\n".join(toc_lines),
        }
        scored_toc = score_and_classify_page(vol, toc_page, "iii")
        self.assertFalse(scored_toc["is_genuine_table"])
        self.assertEqual(scored_toc["detected_table_type"], "toc_or_index")

        blank_page = {"pdf_page": 1, "ocr_source": "ia_djvu_xml", "word_count": 0, "lines": [], "text": ""}
        scored_blank = score_and_classify_page(vol, blank_page, None)
        self.assertFalse(scored_blank["is_genuine_table"])
        self.assertEqual(scored_blank["detected_table_type"], "blank_or_plate")

        self.assertIn("1880", detect_internal_year_span([tab_page]))

        with tempfile.TemporaryDirectory() as td:
            pnum_path = Path(td) / "page_numbers.json"
            pnum_path.write_text(json.dumps({"pages": [{"leafNum": 9, "pageNumber": "3"}]}), encoding="utf-8")
            self.assertEqual(load_page_number_map(pnum_path), {10: "3"})

    def test_additional_ocr_extractors_france_findlay_table65(self) -> None:
        from pipeline.archives.extract_ocr import (
            extract_findlay_1861,
            extract_france_enpc_phares,
            extract_uslss_table65,
        )

        # 1. France ENPC Paris meridian -> WGS84 + Fresnel order + lieues -> NM
        fr_pages = [
            {
                "pdf_page": 12,
                "printed_page": "10",
                "ocr_source": "ia_djvu_xml",
                "text": "\n".join(
                    [
                        "PHARE DE CORDOUAN",
                        "Feu tournant [1er ordre] élévation 63 m. Portée 9 l.",
                        "Lat. 45° 35' 14\" — Long. 3° 30' 39\" O.",
                        "Allumé en 1823.",
                    ]
                ),
            }
        ]
        fr_vol = {"volume_id": "test_fr", "series": "france_etat_des_phares", "country": "FR", "target_year": "1836"}
        fr_rows = extract_france_enpc_phares(fr_pages, fr_vol, {12})
        self.assertEqual(len(fr_rows), 1)
        self.assertAlmostEqual(fr_rows[0]["printed_lat_wgs84"], 45.587222, places=4)
        self.assertAlmostEqual(fr_rows[0]["printed_lon_wgs84"], -1.173604, places=4)
        self.assertEqual(fr_rows[0]["fresnel_order"], "1st")
        self.assertEqual(fr_rows[0]["nominal_range_nm"], 27.0)
        self.assertEqual(fr_rows[0]["year_established"], 1823)

        # 2. Findlay 1861 stacked Lat/Lon + 1a Fresnel code + height/range/year
        # (Use a 2-column continuation line; note: 3+ column continuation lines trigger a
        # documented phantom-row bug in extract_findlay_1861 — see research/archives.md.)
        fin_pages = [{"pdf_page": i, "printed_page": str(i), "ocr_source": "ia_djvu_xml", "text": ""} for i in range(1, 31)]
        fin_pages.append(
            {
                "pdf_page": 31,
                "printed_page": "15",
                "ocr_source": "ia_djvu_xml",
                "text": "\n".join(
                    [
                        "ENGLAND | LIGHTHOUSES | Lat. N | Long. W",
                        "Eddystone | 50 10.8 | 1a | Fixed white | 72 | 13 | 1759 | 1845",
                        "Reef | 4 15.9",
                    ]
                ),
            }
        )
        fin_vol = {"volume_id": "test_fin", "series": "global_findlay_lighthouses", "country": "GLOBAL", "target_year": "1861"}
        fin_rows = extract_findlay_1861(fin_pages, fin_vol, set())
        self.assertEqual(len(fin_rows), 1)
        self.assertAlmostEqual(fin_rows[0]["printed_lat_wgs84"], 50.18, places=3)
        self.assertAlmostEqual(fin_rows[0]["printed_lon_wgs84"], -4.265, places=3)
        self.assertEqual(fin_rows[0]["fresnel_order"], "1st")
        self.assertEqual(fin_rows[0]["year_established"], 1759)
        self.assertEqual(fin_rows[0]["year_refitted_or_rebuilt"], 1845)

        # 3. USLSS Table 65 place row & horizontal sum check
        t65_pages = [
            {
                "pdf_page": 400,
                "printed_page": "392",
                "ocr_source": "ia_djvu_xml",
                "text": "\n".join(
                    [
                        "Table 65.—List of places on the Atlantic and Gulf coasts where vessels have stranded",
                        "Cape Hatteras, N. C.   |   2  1  3  6",
                    ]
                ),
            }
        ]
        us_vol = {"volume_id": "test_us", "series": "uslss_annual_report", "country": "US", "target_year": "1888"}
        places, checks = extract_uslss_table65(t65_pages, us_vol, {400})
        self.assertEqual(len(places), 1)
        self.assertEqual(places[0]["coast_section"], "ATLANTIC_GULF")
        self.assertEqual(len(checks), 1)
        self.assertTrue(checks[0]["exact_match"])

    def test_covariate_availability_calculation(self) -> None:
        from pipeline.archives.validate import compute_covariate_availability

        cas_df = pd.DataFrame(
            [
                {
                    "series": "uslss_annual_report",
                    "record_type": "uslss_services_case_log",
                    "event_year": 1888,
                    "event_month": 1,
                    "event_day": 5,
                    "time_or_darkness": "at night",
                    "night_or_day_flag": "night",
                    "weather_fog_wind": "dense fog",
                    "fog_flag": True,
                    "cause_or_nature": "stranded",
                    "location_or_station": "Cape Cod, Mass.",
                    "vessel_name": "Star",
                    "vessel_rig": "schooner",
                    "tonnage": None,
                    "lives_lost": None,
                    "property_loss": None,
                },
                {
                    "series": "uslss_annual_report",
                    "record_type": "uslss_services_case_log",
                    "event_year": 1888,
                    "event_month": None,
                    "event_day": None,
                    "time_or_darkness": None,
                    "night_or_day_flag": "unknown",
                    "weather_fog_wind": None,
                    "fog_flag": False,
                    "cause_or_nature": None,
                    "location_or_station": None,
                    "vessel_name": None,
                    "vessel_rig": None,
                    "tonnage": None,
                    "lives_lost": None,
                    "property_loss": None,
                },
            ]
        )
        cov = compute_covariate_availability(cas_df, pd.DataFrame(), pd.DataFrame())
        overall = cov["casualties"]["overall"]
        self.assertEqual(overall["total_rows"], 2)
        self.assertEqual(overall["joint_ddd_all_5_fields"], 0.5)
        self.assertEqual(overall["night_or_day_flag"], 0.5)
        self.assertEqual(overall["fog_flag"], 0.5)


class TestProducedArchiveArtifacts(unittest.TestCase):
    """Verify live produced artifacts after pipeline execution."""

    def test_disk_usage_strictly_below_6gb(self) -> None:
        usage = compute_archives_disk_usage()
        self.assertLess(usage["total_bytes"], MAX_TOTAL_BYTES)
        self.assertGreater(usage["total_bytes"], 0)

    def test_catalog_access_audit_and_downloads(self) -> None:
        audit_p = RAW_ARCHIVES_DIR / "catalogs" / "repository_access_audit.json"
        dl_p = PROCESSED_ARCHIVES_DIR / "manifests" / "download_manifest.json"
        idx_p = PROCESSED_ARCHIVES_DIR / "index" / "volume_page_index.parquet"
        self.assertTrue(audit_p.exists())
        self.assertTrue(dl_p.exists())
        self.assertTrue(idx_p.exists())

        audit = json.loads(audit_p.read_text(encoding="utf-8"))
        probes = audit["probes"] if isinstance(audit, dict) else audit
        self.assertGreaterEqual(len(probes), 10)
        dl = json.loads(dl_p.read_text(encoding="utf-8"))
        vols_with_pdf = [v for v in dl["volumes"] if v.get("pdf_path") and Path(v["pdf_path"]).exists()]
        self.assertGreaterEqual(len(vols_with_pdf), 40)
        idx_df = pd.read_parquet(idx_p)
        self.assertGreaterEqual(len(idx_df), 10000)
        self.assertGreaterEqual(int(idx_df["is_genuine_table"].sum()), 5000)
        self.assertGreaterEqual(int((idx_df["detected_table_type"] == "toc_or_index").sum()), 100)

    def test_pilot_100_manifest_and_pngs(self) -> None:
        pq = PROCESSED_ARCHIVES_DIR / "pilot_100" / "pilot_100_manifest.parquet"
        self.assertTrue(pq.exists(), "pilot_100_manifest.parquet missing")
        df = pd.read_parquet(pq)
        self.assertGreaterEqual(len(df), 100)
        self.assertEqual(int(df["is_genuine_table"].sum()), len(df))
        # Verify ALL pilot PNGs exist and spot-check SHA-256 of 20 across strata
        for row in df.to_dict(orient="records"):
            self.assertTrue(Path(row["png_path"]).exists(), f"Missing pilot PNG: {row['png_path']}")
            self.assertEqual(row["vlm_ocr_status"], "ready_for_olmocr2_not_invoked")
        for row in df.iloc[:: max(1, len(df) // 20)].to_dict(orient="records"):
            self.assertEqual(sha256_file(Path(row["png_path"])), row["png_sha256"])

    def test_extracted_validated_and_geocoded_outputs(self) -> None:
        val_json = PROCESSED_ARCHIVES_DIR / "validation" / "validation_and_covariates_report.json"
        geo_json = PROCESSED_ARCHIVES_DIR / "geocoded" / "geocoding_summary.json"
        routing_pq = PROCESSED_ARCHIVES_DIR / "validation" / "vlm_ocr_routing_manifest.parquet"
        cas_pq = PROCESSED_ARCHIVES_DIR / "geocoded" / "casualties_geocoded.parquet"
        lh_pq = PROCESSED_ARCHIVES_DIR / "geocoded" / "lighthouses_fresnel_geocoded.parquet"
        t65_pq = PROCESSED_ARCHIVES_DIR / "geocoded" / "table65_us_stranding_places_geocoded.parquet"

        for p in (val_json, geo_json, routing_pq, cas_pq, lh_pq, t65_pq):
            self.assertTrue(p.exists(), f"Missing produced artifact: {p}")

        vdata = json.loads(val_json.read_text(encoding="utf-8"))
        gdata = json.loads(geo_json.read_text(encoding="utf-8"))
        self.assertGreaterEqual(vdata["arithmetic_validation"]["total_checks"], 3000)
        self.assertGreaterEqual(vdata["arithmetic_validation"]["pilot_100_checks_total"], 100)
        self.assertGreaterEqual(gdata["casualties"]["rows_geocoded"], 4000)
        self.assertGreaterEqual(gdata["lighthouses_fresnel"]["rows_geocoded"], 1000)
        self.assertGreaterEqual(gdata["table65_us_stranding_places"]["rows_geocoded"], 2000)

        # Verify valid WGS84 coordinate ranges and Paris->WGS84 conversion bounds for French ENPC lighthouses
        for pq in (cas_pq, lh_pq, t65_pq):
            df = pd.read_parquet(pq)
            g = df[df["lat"].notna()]
            self.assertTrue((g["lat"].between(-90, 90)).all(), f"Out-of-range lat in {pq}")
            self.assertTrue((g["lon"].between(-180, 180)).all(), f"Out-of-range lon in {pq}")
            self.assertFalse(
                g["matched_gazetteer_name"].fillna("").str.lower().isin({"index", "light", "total"}).any(),
                f"Stop-word false positive found in {pq}",
            )

        ldf = pd.read_parquet(lh_pq)
        fr = ldf[(ldf["series"] == "france_etat_des_phares") & ldf["lat"].notna()]
        self.assertGreaterEqual(len(fr), 300)
        self.assertTrue(fr["lat"].between(41.0, 52.0).all())
        self.assertTrue(fr["lon"].between(-6.0, 10.0).all())

    def test_manifest_catalog_and_index_one_to_one_completeness(self) -> None:
        cat_json = json.loads((RAW_ARCHIVES_DIR / "catalogs" / "volume_catalog.json").read_text(encoding="utf-8"))
        cat_pq = pd.read_parquet(PROCESSED_ARCHIVES_DIR / "manifests" / "volume_catalog.parquet")
        dl_json = json.loads((PROCESSED_ARCHIVES_DIR / "manifests" / "download_manifest.json").read_text(encoding="utf-8"))
        dl_pq = pd.read_parquet(PROCESSED_ARCHIVES_DIR / "manifests" / "download_manifest.parquet")
        idx_sum = json.loads((PROCESSED_ARCHIVES_DIR / "index" / "volume_index_summary.json").read_text(encoding="utf-8"))
        idx_pq = pd.read_parquet(PROCESSED_ARCHIVES_DIR / "index" / "volume_page_index.parquet")
        files_sha = pd.read_parquet(PROCESSED_ARCHIVES_DIR / "manifests" / "downloaded_files_sha256.parquet")

        cat_ids = {v["volume_id"] for v in cat_json}
        self.assertEqual(len(cat_ids), 47)
        self.assertEqual(set(cat_pq["volume_id"]), cat_ids)
        self.assertEqual({v["volume_id"] for v in dl_json["volumes"]}, cat_ids)
        self.assertEqual(set(dl_pq["volume_id"]), cat_ids)
        self.assertEqual({v["volume_id"] for v in idx_sum["volumes"]}, cat_ids)
        self.assertEqual(set(idx_pq["volume_id"]), cat_ids)

        per_vol_ids = {
            p.name.replace("_pages.jsonl.gz", "")
            for p in (PROCESSED_ARCHIVES_DIR / "index" / "per_volume").glob("*_pages.jsonl.gz")
        }
        self.assertEqual(per_vol_ids, cat_ids)

        # Verify every manifested downloaded file exists with exact byte size and every PDF matches SHA-256
        self.assertEqual(len(files_sha), 208)
        for row in files_sha.to_dict(orient="records"):
            p = Path(row["local_path"])
            self.assertTrue(p.exists(), f"Missing manifested raw file: {p}")
            self.assertEqual(p.stat().st_size, int(row["size_bytes"]), f"Size mismatch: {p}")
            if row["artifact_kind"] == "pdf":
                self.assertEqual(sha256_file(p), row["sha256"], f"PDF SHA-256 mismatch: {p}")

        # Verify page count parity between pdfinfo manifest and page index
        self.assertEqual(int(dl_pq["pdf_pages"].sum()), len(idx_pq))
        self.assertEqual(int(idx_sum["total_pages_indexed"]), len(idx_pq))

    def test_all_pilot_120_pngs_and_ocr_texts_sha256(self) -> None:
        pq = PROCESSED_ARCHIVES_DIR / "pilot_100" / "pilot_100_manifest.parquet"
        df = pd.read_parquet(pq)
        self.assertEqual(len(df), 120)
        self.assertEqual(df.groupby(["volume_id", "pdf_page"]).ngroups, 120)
        self.assertEqual(df["pilot_stratum"].nunique(), 9)
        for row in df.to_dict(orient="records"):
            png_p = Path(row["png_path"])
            txt_p = Path(row["ocr_text_path"])
            self.assertTrue(png_p.exists(), f"Missing PNG: {png_p}")
            self.assertTrue(txt_p.exists(), f"Missing OCR txt: {txt_p}")
            self.assertEqual(png_p.stat().st_size, int(row["png_size_bytes"]))
            self.assertEqual(sha256_file(png_p), row["png_sha256"])
            self.assertEqual(sha256_file(txt_p), row["ocr_text_sha256"])

    def test_processed_artifact_sha256_and_schema_consistency(self) -> None:
        ext_sum = json.loads((PROCESSED_ARCHIVES_DIR / "extracted" / "extraction_summary.json").read_text(encoding="utf-8"))
        val_rep = json.loads((PROCESSED_ARCHIVES_DIR / "validation" / "validation_and_covariates_report.json").read_text(encoding="utf-8"))
        geo_sum = json.loads((PROCESSED_ARCHIVES_DIR / "geocoded" / "geocoding_summary.json").read_text(encoding="utf-8"))
        gaz_man = json.loads((PROCESSED_ARCHIVES_DIR / "geocoded" / "gazetteer_manifest.json").read_text(encoding="utf-8"))
        idx_sum = json.loads((PROCESSED_ARCHIVES_DIR / "index" / "volume_index_summary.json").read_text(encoding="utf-8"))

        pairs = [
            (PROCESSED_ARCHIVES_DIR / "index" / "volume_page_index.parquet", idx_sum["volume_page_index_sha256"]),
            (Path(ext_sum["casualties_extracted"]["path"]), ext_sum["casualties_extracted"]["sha256"]),
            (Path(ext_sum["lighthouses_fresnel_extracted"]["path"]), ext_sum["lighthouses_fresnel_extracted"]["sha256"]),
            (Path(ext_sum["uk_bot_annual_series"]["path"]), ext_sum["uk_bot_annual_series"]["sha256"]),
            (Path(ext_sum["table65_us_stranding_places"]["path"]), ext_sum["table65_us_stranding_places"]["sha256"]),
            (Path(ext_sum["arithmetic_checks_raw"]["path"]), ext_sum["arithmetic_checks_raw"]["sha256"]),
            (Path(val_rep["arithmetic_validation"]["checks_parquet"]), val_rep["arithmetic_validation"]["checks_parquet_sha256"]),
            (Path(val_rep["arithmetic_validation"]["routing_parquet"]), val_rep["arithmetic_validation"]["routing_parquet_sha256"]),
            (Path(gaz_man["gazetteer_parquet"]), gaz_man["gazetteer_sha256"]),
            (Path(geo_sum["casualties"]["path"]), geo_sum["casualties"]["sha256"]),
            (Path(geo_sum["lighthouses_fresnel"]["path"]), geo_sum["lighthouses_fresnel"]["sha256"]),
            (Path(geo_sum["table65_us_stranding_places"]["path"]), geo_sum["table65_us_stranding_places"]["sha256"]),
        ]
        for p, expected_sha in pairs:
            self.assertTrue(p.exists(), f"Missing artifact: {p}")
            self.assertEqual(sha256_file(p), expected_sha, f"SHA-256 mismatch for {p}")

        for key, src in gaz_man["raw_sources"].items():
            rp = Path(src["path"])
            self.assertTrue(rp.exists(), f"Missing raw gazetteer {key}: {rp}")
            self.assertEqual(sha256_file(rp), src["sha256"], f"Raw gazetteer SHA-256 mismatch: {key}")

        # Row-count parity between extracted and geocoded tables
        self.assertEqual(
            len(pd.read_parquet(PROCESSED_ARCHIVES_DIR / "extracted" / "casualties_extracted.parquet")),
            len(pd.read_parquet(PROCESSED_ARCHIVES_DIR / "geocoded" / "casualties_geocoded.parquet")),
        )
        self.assertEqual(
            len(pd.read_parquet(PROCESSED_ARCHIVES_DIR / "extracted" / "lighthouses_fresnel_extracted.parquet")),
            len(pd.read_parquet(PROCESSED_ARCHIVES_DIR / "geocoded" / "lighthouses_fresnel_geocoded.parquet")),
        )
        self.assertEqual(
            len(pd.read_parquet(PROCESSED_ARCHIVES_DIR / "extracted" / "table65_us_stranding_places.parquet")),
            len(pd.read_parquet(PROCESSED_ARCHIVES_DIR / "geocoded" / "table65_us_stranding_places_geocoded.parquet")),
        )

        # Verify UK BoT annual series & VLM routing manifest schema invariants
        bot_df = pd.read_parquet(PROCESSED_ARCHIVES_DIR / "extracted" / "uk_bot_annual_series.parquet")
        self.assertGreaterEqual(len(bot_df), 150)
        self.assertTrue(bot_df["year"].between(1854, 1914).all())

        rte_df = pd.read_parquet(PROCESSED_ARCHIVES_DIR / "validation" / "vlm_ocr_routing_manifest.parquet")
        self.assertEqual(len(rte_df), int(val_rep["arithmetic_validation"]["pages_audited"]))
        self.assertTrue(
            set(rte_df["routing_decision"].unique()).issubset(
                {"published_ocr_verified", "published_ocr_partial_review", "route_to_vlm_olmocr2"}
            )
        )
        self.assertTrue((rte_df["exact_matches"] <= rte_df["total_checks"]).all())
        self.assertTrue((rte_df["within_1pct_matches"] <= rte_df["total_checks"]).all())


if __name__ == "__main__":
    unittest.main()
