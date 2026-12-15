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
    REPO_ROOT,
    compute_archives_disk_usage,
    find_poppler_bin,
    resolve_repo_path,
    sha256_bytes,
    sha256_file,
    to_repo_relative,
)
from pipeline.archives.extract_ocr import (
    classify_night_day,
    detect_uslss_fiscal_year,
    extract_uslss_lives_lost,
    format_uslss_district_hint,
    normalize_fresnel_order,
)
from pipeline.archives.geocode import (
    PRIME_MERIDIAN_OFFSETS_DEG,
    _clean_str,
    extract_place_and_admin,
    infer_foreign_country_filter,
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

        # 2. Findlay 1861 stacked Lat/Lon + 1a Fresnel code + height/range/year + Southern Hemisphere (B4)
        # Verify BOTH (a) stacked 3-column longitude continuation line does NOT emit a phantom row,
        # and (b) Victoria/Australia OCR "Lat. 8." properly produces negative southern latitude.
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
                        "One fixed bright light | 4 15.9 | On the Reef",
                    ]
                ),
            }
        )
        fin_pages.append(
            {
                "pdf_page": 32,
                "printed_page": "109",
                "ocr_source": "ia_djvu_xml",
                "text": "\n".join(
                    [
                        "VICTORIA AND | LIGHTHOUSES. | NEW 8. WALES, 109",
                        "Lat. 8. | Long. E.",
                        "CAPE SCHANK | 38 30. | On S. extremity | 1a | 238 | 23 | 1859",
                        "One fixed & flash. lt. | 144 54. | On the Cape",
                    ]
                ),
            }
        )
        fin_vol = {"volume_id": "test_fin", "series": "global_findlay_lighthouses", "country": "GLOBAL", "target_year": "1861"}
        fin_rows = extract_findlay_1861(fin_pages, fin_vol, set())
        self.assertEqual(len(fin_rows), 2)
        self.assertAlmostEqual(fin_rows[0]["printed_lat_wgs84"], 50.18, places=3)
        self.assertAlmostEqual(fin_rows[0]["printed_lon_wgs84"], -4.265, places=3)
        self.assertEqual(fin_rows[0]["fresnel_order"], "1st")
        self.assertEqual(fin_rows[0]["year_established"], 1759)
        self.assertEqual(fin_rows[0]["year_refitted_or_rebuilt"], 1845)
        self.assertEqual(fin_rows[1]["station_name"], "CAPE SCHANK")
        self.assertAlmostEqual(fin_rows[1]["printed_lat_wgs84"], -38.5, places=3)
        self.assertAlmostEqual(fin_rows[1]["printed_lon_wgs84"], 144.9, places=3)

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

    def test_bug_b1_to_b13_regressions_unit(self) -> None:
        from pipeline.archives.extract_ocr import (
            _extract_numeric_tokens_strict,
            _extract_uslss_service_location_and_state,
            extract_generic_vertical_subtotal_checks,
            extract_lighthouses_and_fresnel,
            extract_uk_bot_statistical_tables,
            extract_uslss_monthly_cross_table_checks,
            extract_uslss_table65,
            extract_uslss_table_of_wrecks,
        )
        from pipeline.archives.geocode import MaritimeGeocoder

        # Portability: REPO_ROOT resolved dynamically & poppler lookup works
        self.assertTrue((REPO_ROOT / "pipeline" / "archives" / "config.py").exists())
        self.assertEqual(to_repo_relative(PROCESSED_ARCHIVES_DIR / "manifests"), "data/processed/archives/manifests")
        self.assertEqual(resolve_repo_path("data/processed/archives/manifests"), PROCESSED_ARCHIVES_DIR / "manifests")
        self.assertTrue(bool(find_poppler_bin("pdfinfo")))

        # B1: USLSS fiscal year read directly from cover OCR, not imprint year
        cover = [{"pdf_page": 7, "text": "ANNUAL REPORT OF THE OPERATIONS OF THE UNITED STATES LIFE-SAVING SERVICE FOR THE FISCAL YEAR ENDING JUNE 30, 1882. WASHINGTON 1883."}]
        self.assertEqual(detect_uslss_fiscal_year(cover, "1883"), 1882)

        # B2: NaN / "nan" coerced to empty string, never geocoded to Nān
        self.assertEqual(_clean_str(float("nan")), "")
        self.assertEqual(_clean_str(None), "")
        self.assertEqual(_clean_str("nan"), "")

        # B3: Multi-state districts preserved (12-district and 13-district schemes) + coast-of-state extraction
        self.assertEqual(format_uslss_district_hint(3, use_13_districts=False), "District 3 (RI, NY)")
        self.assertEqual(format_uslss_district_hint(9, use_13_districts=False), "District 9 (NY, PA, OH, KY)")
        self.assertEqual(format_uslss_district_hint(5, use_13_districts=True), "District 5 (NJ)")
        self.assertEqual(MaritimeGeocoder._parse_admin1_candidates("District 3 (RI, NY)"), ["RI", "NY"])
        self.assertEqual(MaritimeGeocoder._parse_admin1_candidates("District 9 (NY, PA, OH, KY)"), ["NY", "PA", "OH", "KY"])
        place_ch, adm_ch, _ = extract_place_and_admin("Chatham, coast of Massachusetts", "US")
        self.assertEqual((place_ch, adm_ch), ("Chatham", "MA"))

        # B5: UK BoT shipping tonnage uses dedicated columns, never overloading sailing_vessels/steam_vessels
        bot_ship = [
            {
                "pdf_page": 96,
                "printed_page": "91",
                "ocr_source": "ia_djvu_xml",
                "text": "Tonnage Entered and Cleared British and Foreign Tons\n1871 11,250,120 5,205,222 16,455,342 13,396,583 5,650,872 19,047,455 24,646,703 10,856,094 35,502,797",
            }
        ]
        bot_vol = {"volume_id": "test_bot", "series": "uk_bot_statistical_abstract", "country": "UK", "target_year": "1861-1878"}
        b_rows, b_chks = extract_uk_bot_statistical_tables(bot_ship, bot_vol, set())
        self.assertEqual(len(b_rows), 1)
        self.assertIsNone(b_rows[0]["sailing_vessels"])
        self.assertIsNone(b_rows[0]["total_vessels"])
        self.assertEqual(b_rows[0]["entered_total_tons"], 16455342)
        self.assertEqual(b_rows[0]["total_entered_cleared_tons"], 35502797)
        self.assertEqual(sum(1 for c in b_chks if c["exact_match"]), 3)

        # B6: Named Station before "(Eleventh District)" extracted cleanly; District never returned as location
        loc6, st6 = _extract_uslss_service_location_and_state(
            "During the night the patrol from the Grand Point au Sable Station (Eleventh District), Lake Michigan, saw a steamer.",
            use_13_districts=False,
        )
        self.assertEqual(loc6, "Grand Point au Sable")
        self.assertEqual(st6, "District 11 (MI, WI, IL, IN)")
        loc6b, st6b = _extract_uslss_service_location_and_state(
            "The crew of Station No. 5, First District, Maine, went to assist the schooner D. M. French, of Barnstable, Massachusetts, stranded on Brown's Ledge.",
            use_13_districts=False,
        )
        self.assertNotIn("District", loc6b or "")
        self.assertEqual(st6b, "Maine")

        # B7: No synthetic cause default when no cause is present in Table of Wrecks
        tow_pages = [
            {"pdf_page": 7, "printed_page": "1", "ocr_source": "ia_djvu_xml", "detected_table_type": "narrative_or_front_matter", "text": "ANNUAL REPORT OF THE OPERATIONS OF THE UNITED STATES LIFE-SAVING SERVICE FOR THE FISCAL YEAR ENDING JUNE 30, 1882."},
            {"pdf_page": 251, "printed_page": "245", "ocr_source": "ia_djvu_xml", "detected_table_type": "narrative_or_front_matter", "text": "TABLE OF WRECKS WITHIN THE FIELD OF OPERATIONS OF THE LIFE-SAVING SERVICE.\nDISTRICT NO. 3\nOct. 12 | Fire Island | Sch. Wave | 120"},
        ]
        tow_vol = {"volume_id": "test_uslss", "series": "uslss_annual_report", "country": "US", "target_year": "1882"}
        tow_rows = extract_uslss_table_of_wrecks(tow_pages, tow_vol, set())
        self.assertEqual(len(tow_rows), 1)
        self.assertIsNone(tow_rows[0]["cause_or_nature"])
        self.assertEqual(tow_rows[0]["event_year"], 1881)
        self.assertEqual(tow_rows[0]["state_or_district"], "District 3 (RI, NY)")

        from pipeline.archives.extract_ocr import RE_CAUSE_EXTRACT, RE_TABULAR_CAUSE
        self.assertEqual(RE_TABULAR_CAUSE.search("Bombay Coast | Fire. Cause unknown")[1],"Fire")
        self.assertIsNone(RE_CAUSE_EXTRACT.search("upon Fire Lsland Inlet bar"))
        self.assertIsNone(RE_CAUSE_EXTRACT.search("Burnt Island Ledge, near Fire Island"))
        self.assertEqual(RE_CAUSE_EXTRACT.search("Fire Island station, schooner caught fire")[1], "fire")
        self.assertEqual(RE_CAUSE_EXTRACT.search("At Fire Island the schooner stranded")[1], "stranded")

        # B8: Lowercase 'o' in China Greenwich longitude must NOT trigger French Ouest (-119.467)
        lon_cn = parse_dms_value("119° 28' o", "lon", default_hemi="E", prime_meridian="greenwich")
        self.assertAlmostEqual(lon_cn, 119.466667, places=4)

        # B9: "Faro Creek" is NOT stripped to "creek"; Table 64 above Table 65 does NOT contaminate coast_section with FOREIGN;
        # foreign non-covered territory returns empty country filter
        self.assertEqual(normalize_place_name("Faro Creek"), "faro creek")
        self.assertEqual(normalize_place_name("Faro de Finisterre"), "finisterre")
        self.assertEqual(infer_foreign_country_filter("Port Maria, Jamaica, West Indies"), [])
        self.assertEqual(infer_foreign_country_filter("Sable Island, Nova Scotia"), ["CA"])
        t65_mixed = [
            {
                "pdf_page": 225,
                "printed_page": "219",
                "ocr_source": "ia_djvu_xml",
                "text": "\n".join(
                    [
                        "TABLE 64. — Summary of Wrecks on Coasts and in Foreign Waters.",
                        "TABLE 65. — List of Places on the Coasts of the United States where Vessels have Stranded.",
                        "ATLANTIC AND GULF COASTS.",
                        "Amagansett, Long Island, N. Y.   |   1  2  3",
                        "GREAT LAKBS-Continued.",
                        "Racine Reef, Lake Michigan   |   2  1  3",
                    ]
                ),
            }
        ]
        t65_p, _ = extract_uslss_table65(t65_mixed, tow_vol, set())
        self.assertEqual(len(t65_p), 2)
        self.assertEqual(t65_p[0]["coast_section"], "ATLANTIC_GULF")
        self.assertEqual(t65_p[1]["coast_section"], "GREAT_LAKES")

        # B10: Multi-comma millions rejoin properly; heterogeneous Table 2 & key-value summary skipped
        toks_m = _extract_numeric_tokens_strict("Aggregate 15,949,696 1, 279, 350 46, 194, 614")
        self.assertEqual([v for _, v in toks_m], [15949696, 1279350, 46194614])
        het_pages = [
            {
                "pdf_page": 93,
                "printed_page": "87",
                "ocr_source": "ia_djvu_xml",
                "is_genuine_table": True,
                "has_subtotal_or_total_row": True,
                "text": "Table 2. — Abstract of returns distinguishing the number of vessels, their tonnage, and lives lost\nTotal 57 12,391.77 40 17 107\nTotal 25,934 2,133 As 1 to 12.15",
            }
        ]
        self.assertEqual(extract_uslss_monthly_cross_table_checks(het_pages, tow_vol, set()), [])
        kv_pages = [
            {
                "pdf_page": 14,
                "printed_page": "10",
                "ocr_source": "ia_djvu_xml",
                "is_genuine_table": True,
                "has_subtotal_or_total_row": True,
                "text": "Number of disasters | 23\nValue of vessels | $220,000\nValue of cargoes | $136,127\nTotal value of property imperiled | $356,127",
            }
        ]
        self.assertEqual(extract_generic_vertical_subtotal_checks(kv_pages, tow_vol, set()), [])

        # B11: Prose sentences & front-matter legends rejected in extract_lighthouses_and_fresnel
        prose_pages = [
            {
                "pdf_page": 6,
                "printed_page": "4",
                "ocr_source": "ia_djvu_xml",
                "is_genuine_table": True,
                "detected_table_type": "us_lighthouse_fresnel_table",
                "text": "Abbreviations and Explanations\n[1] First order lens apparatus | Fixed white light | 100 | 1858",
            },
            {
                "pdf_page": 22,
                "printed_page": "20",
                "ocr_source": "ia_djvu_xml",
                "is_genuine_table": True,
                "detected_table_type": "global_admiralty_lights_table",
                "text": "The light at Grisnez, as seen from Dover | notwithstanding a special contrivance of reflectors 1st order",
            },
        ]
        lh_vol_test = {"volume_id": "test_lh", "series": "us_light_list", "country": "US", "target_year": "1871"}
        self.assertEqual(extract_lighthouses_and_fresnel(prose_pages, lh_vol_test, set()), [])

        # B12: English word numbers & explicit zero parsed conservatively; hypotheticals/vessel-losses ignored
        self.assertEqual(extract_uslss_lives_lost("Of the six men on board at the time, one was lost. The remaining five were saved."), 1)
        self.assertEqual(extract_uslss_lives_lost("Fourteen persons were lost by the accidental capsizing of one of the boats."), 14)
        self.assertEqual(extract_uslss_lives_lost("The schooner stranded in thick fog. No lives were lost and all hands were brought safely ashore."), 0)
        self.assertIsNone(extract_uslss_lives_lost("He would have drowned but for timely help from the surfmen."))
        self.assertIsNone(extract_uslss_lives_lost("The report at first made that a man was lost at this wreck was erroneous."))
        self.assertIsNone(extract_uslss_lives_lost("The schooner lost her rudder and most of her effects were lost."))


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
        vols_with_pdf = [v for v in dl["volumes"] if v.get("pdf_path") and resolve_repo_path(v["pdf_path"]).exists()]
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
            png_p = resolve_repo_path(row["png_path"])
            self.assertTrue(png_p is not None and png_p.exists(), f"Missing pilot PNG: {row['png_path']}")
            self.assertEqual(row["vlm_ocr_status"], "ready_for_olmocr2_not_invoked")
        for row in df.iloc[:: max(1, len(df) // 20)].to_dict(orient="records"):
            self.assertEqual(sha256_file(resolve_repo_path(row["png_path"])), row["png_sha256"])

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
        self.assertGreaterEqual(vdata["arithmetic_validation"]["total_checks"], 2500)
        self.assertGreaterEqual(vdata["arithmetic_validation"]["pilot_100_checks_total"], 100)
        self.assertGreaterEqual(gdata["casualties"]["rows_geocoded"], 3500)
        self.assertGreaterEqual(gdata["lighthouses_fresnel"]["rows_geocoded"], 1000)
        self.assertGreaterEqual(gdata["table65_us_stranding_places"]["rows_geocoded"], 2000)

        # Verify valid WGS84 coordinate ranges and Paris->WGS84 conversion bounds for French ENPC lighthouses
        for pq in (cas_pq, lh_pq, t65_pq):
            df = pd.read_parquet(pq)
            g = df[df["lat"].notna()]
            self.assertTrue((g["lat"].between(-90, 90)).all(), f"Out-of-range lat in {pq}")
            self.assertTrue((g["lon"].between(-180, 180)).all(), f"Out-of-range lon in {pq}")
            self.assertFalse(
                g["matched_gazetteer_name"].fillna("").str.lower().isin({"index", "light", "total", "nān", "nan"}).any(),
                f"Stop-word/NaN false positive found in {pq}",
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
        run_sum_p = PROCESSED_ARCHIVES_DIR / "manifests" / "pipeline_run_summary.json"
        self.assertTrue(run_sum_p.exists(), "pipeline_run_summary.json missing (B13)")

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

        # Verify every manifested downloaded file (209 incl. supplementary BVPB PDF -> B13) exists with exact size & PDF SHA-256
        self.assertEqual(len(files_sha), 209)
        for row in files_sha.to_dict(orient="records"):
            p = resolve_repo_path(row["local_path"])
            self.assertTrue(p is not None and p.exists(), f"Missing manifested raw file: {row['local_path']}")
            self.assertEqual(p.stat().st_size, int(row["size_bytes"]), f"Size mismatch: {p}")
            if row["artifact_kind"] in ("pdf", "pdf_supplementary"):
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
            png_p = resolve_repo_path(row["png_path"])
            txt_p = resolve_repo_path(row["ocr_text_path"])
            self.assertTrue(png_p is not None and png_p.exists(), f"Missing PNG: {row['png_path']}")
            self.assertTrue(txt_p is not None and txt_p.exists(), f"Missing OCR txt: {row['ocr_text_path']}")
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
            (resolve_repo_path(ext_sum["casualties_extracted"]["path"]), ext_sum["casualties_extracted"]["sha256"]),
            (resolve_repo_path(ext_sum["lighthouses_fresnel_extracted"]["path"]), ext_sum["lighthouses_fresnel_extracted"]["sha256"]),
            (resolve_repo_path(ext_sum["uk_bot_annual_series"]["path"]), ext_sum["uk_bot_annual_series"]["sha256"]),
            (resolve_repo_path(ext_sum["table65_us_stranding_places"]["path"]), ext_sum["table65_us_stranding_places"]["sha256"]),
            (resolve_repo_path(ext_sum["arithmetic_checks_raw"]["path"]), ext_sum["arithmetic_checks_raw"]["sha256"]),
            (resolve_repo_path(val_rep["arithmetic_validation"]["checks_parquet"]), val_rep["arithmetic_validation"]["checks_parquet_sha256"]),
            (resolve_repo_path(val_rep["arithmetic_validation"]["routing_parquet"]), val_rep["arithmetic_validation"]["routing_parquet_sha256"]),
            (resolve_repo_path(gaz_man["gazetteer_parquet"]), gaz_man["gazetteer_sha256"]),
            (resolve_repo_path(geo_sum["casualties"]["path"]), geo_sum["casualties"]["sha256"]),
            (resolve_repo_path(geo_sum["lighthouses_fresnel"]["path"]), geo_sum["lighthouses_fresnel"]["sha256"]),
            (resolve_repo_path(geo_sum["table65_us_stranding_places"]["path"]), geo_sum["table65_us_stranding_places"]["sha256"]),
        ]
        for p, expected_sha in pairs:
            self.assertTrue(p is not None and p.exists(), f"Missing artifact: {p}")
            self.assertEqual(sha256_file(p), expected_sha, f"SHA-256 mismatch for {p}")

        for key, src in gaz_man["raw_sources"].items():
            rp = resolve_repo_path(src["path"])
            self.assertTrue(rp is not None and rp.exists(), f"Missing raw gazetteer {key}: {src['path']}")
            self.assertEqual(sha256_file(rp), src["sha256"], f"Raw gazetteer SHA-256 mismatch: {key}")

        # Row-count and column parity between extracted and geocoded tables (required by pipeline/designs/audit.py)
        cas_ext = pd.read_parquet(PROCESSED_ARCHIVES_DIR / "extracted" / "casualties_extracted.parquet")
        cas_geo = pd.read_parquet(PROCESSED_ARCHIVES_DIR / "geocoded" / "casualties_geocoded.parquet")
        pd.testing.assert_frame_equal(cas_ext, cas_geo[cas_ext.columns], check_exact=True)
        self.assertFalse(cas_ext.duplicated(["source_volume_id", "pdf_page", "raw_ocr_line"]).any())

        lh_ext = pd.read_parquet(PROCESSED_ARCHIVES_DIR / "extracted" / "lighthouses_fresnel_extracted.parquet")
        lh_geo = pd.read_parquet(PROCESSED_ARCHIVES_DIR / "geocoded" / "lighthouses_fresnel_geocoded.parquet")
        pd.testing.assert_frame_equal(lh_ext, lh_geo[lh_ext.columns], check_exact=True)

        t65_ext = pd.read_parquet(PROCESSED_ARCHIVES_DIR / "extracted" / "table65_us_stranding_places.parquet")
        t65_geo = pd.read_parquet(PROCESSED_ARCHIVES_DIR / "geocoded" / "table65_us_stranding_places_geocoded.parquet")
        pd.testing.assert_frame_equal(t65_ext, t65_geo[t65_ext.columns], check_exact=True)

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

    def test_produced_artifacts_b1_to_b13_invariants(self) -> None:
        """Verify all B1-B13 fixes hold across the live regenerated archive tables."""
        cat = pd.read_parquet(PROCESSED_ARCHIVES_DIR / "manifests" / "volume_catalog.parquet")
        cas = pd.read_parquet(PROCESSED_ARCHIVES_DIR / "geocoded" / "casualties_geocoded.parquet")
        lh = pd.read_parquet(PROCESSED_ARCHIVES_DIR / "geocoded" / "lighthouses_fresnel_geocoded.parquet")
        t65 = pd.read_parquet(PROCESSED_ARCHIVES_DIR / "geocoded" / "table65_us_stranding_places_geocoded.parquet")
        bot = pd.read_parquet(PROCESSED_ARCHIVES_DIR / "extracted" / "uk_bot_annual_series.parquet")
        gaz = pd.read_parquet(PROCESSED_ARCHIVES_DIR / "geocoded" / "maritime_gazetteer.parquet")

        # B1: Verified cover metadata & FY 1884 duplicate excluded from casualty/Table 65 tables
        cat_idx = cat.set_index("volume_id")
        self.assertEqual(cat_idx.at["annualreportlig01boargoog", "target_year"], "1901")
        self.assertEqual(cat_idx.at["listlightsandfo00unkngoog", "country"], "CA")
        self.assertEqual(cat_idx.at["listlightsandfo00unkngoog", "target_year"], "1878")
        self.assertEqual(cat_idx.at["annualreportope02servgoog", "target_year"], "1882")
        self.assertEqual(cat_idx.at["annualreportope04servgoog", "target_year"], "1884")
        self.assertEqual(cat_idx.at["annualreportope04servgoog", "duplicate_of"], "lifesavingservic10unitrich")
        self.assertEqual(cat_idx.at["annualreportope05servgoog", "target_year"], "1896")
        self.assertEqual(int((cas["source_volume_id"] == "annualreportope04servgoog").sum()), 0)
        self.assertEqual(int((t65["source_volume_id"] == "annualreportope04servgoog").sum()), 0)

        # B2: Zero NaN -> Nān matches & all empty location_or_station marked unmatched_empty
        self.assertEqual(int(cas["matched_gazetteer_id"].eq("geonames:1432619").sum()), 0)
        empty_cas = cas[cas["location_or_station"].isna() | (cas["location_or_station"].fillna("").str.strip() == "")]
        self.assertTrue((empty_cas["match_method"] == "unmatched_empty").all())

        # B3: Zero Long Island -> NC, zero Buffalo/Erie -> inland OH, zero landlocked US false positives
        li_geo = cas[cas["location_or_station"].fillna("").str.contains("Long Island", case=False) & cas["lat"].notna()]
        self.assertTrue(li_geo["lat"].between(40.0, 42.0).all())
        buf_geo = cas[cas["location_or_station"].fillna("").str.contains("Buffalo", case=False) & cas["lat"].notna()]
        self.assertTrue(buf_geo["lat"].between(42.5, 43.2).all())

        # B4: Findlay 1861 has negative Southern Hemisphere latitudes (South Africa/Australia/South America)
        fin = lh[lh["series"] == "global_findlay_lighthouses"]
        self.assertGreaterEqual(int((fin["printed_lat_wgs84"] < 0).sum()), 30)

        # B5: UK BoT shipping tonnage entered/cleared never populates sailing_vessels/total_vessels
        ship = bot[bot["table_kind"] == "uk_bot_shipping_tonnage_entered_cleared"]
        self.assertGreater(len(ship), 50)
        self.assertTrue(ship["sailing_vessels"].isna().all())
        self.assertTrue(ship["total_vessels"].isna().all())
        self.assertTrue(ship["total_entered_cleared_tons"].notna().all())

        # B6: Zero District-only locations in uslss_services_case_log
        svc = cas[cas["record_type"] == "uslss_services_case_log"]
        self.assertEqual(int(svc["location_or_station"].fillna("").str.contains("District", case=False).sum()), 0)

        # B7: Zero synthetic default causes
        self.assertEqual(int((cas["cause_or_nature"] == "wreck_or_stranding_assisted").sum()), 0)
        self.assertEqual(int((cas["cause_or_nature"] == "board_of_trade_inquiry_wreck").sum()), 0)

        # B8: Foochow longitude in China Customs is positive East (~+119.47°), never -119.47° W
        cn_foo = lh[(lh["series"] == "china_customs_lights") & (lh["station_name"] == "Foochow")]
        self.assertEqual(len(cn_foo), 1)
        self.assertGreater(float(cn_foo.iloc[0]["printed_lon_wgs84"]), 118.0)

        # B9: Zero Faro Creek matches in Table 65; zero US states in Table 65 FOREIGN geocoded
        self.assertEqual(int(t65["matched_gazetteer_name"].fillna("").str.contains("Faro", case=False).sum()), 0)
        t65_for_geo = t65[(t65["coast_section"] == "FOREIGN") & t65["lat"].notna()]
        self.assertFalse(t65_for_geo["place_name"].str.contains(r"Amagansett|Bar Harbor|Porto Rico|Jamaica", case=False, na=False).any())

        # B11: Non-catalog monograph/parliamentary narrative volumes emit zero fake lighthouses
        self.assertEqual(int((lh["source_volume_id"] == "papersonthecompa00unitiala").sum()), 0)
        self.assertEqual(int((lh["series"] == "uk_parliament_lighthouses").sum()), 0)
        self.assertEqual(int((lh["series"] == "france_commission_des_phares").sum()), 0)

        # B12: USLSS services case log populates lives_lost from prose word-numbers
        self.assertGreaterEqual(int(svc["lives_lost"].notna().sum()), 50)

        # B13: Zero duplicate entries in maritime_gazetteer.parquet
        self.assertEqual(int(gaz.duplicated(["norm_name", "country_code", "admin1_code", "gazetteer_id"]).sum()), 0)


if __name__ == "__main__":
    unittest.main()
