"""Reproducible multi-repository primary archive cataloger and access/license auditor.

Queries only sanctioned public endpoints (Internet Archive metadata API, HathiTrust
Bibliographic API, BnF Catalogue SRU, Europeana Search API, BVPB OAI-PMH/open PDF,
UPenn Online Books, data.gov.uk CKAN) while recording exact HTTP compliance status
and licenses without ever bypassing 403/WAF/login restrictions.
"""

from __future__ import annotations

import argparse
import json
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from pipeline.archives.config import (
    PROCESSED_ARCHIVES_DIR,
    RAW_ARCHIVES_DIR,
    build_session,
    ensure_dirs,
    polite_sleep,
    sha256_file,
    to_repo_relative,
    write_json,
)


@dataclass(frozen=True)
class VolumeSpec:
    volume_id: str
    repository: str  # internet_archive | bvpb
    series: str
    country: str
    pillar: str  # casualties | lighthouses_fresnel | both
    target_year: str
    priority: int  # 1 = core pilot/extraction, 2 = expanded corpus
    license_label: str
    direct_url: str | None = None
    notes: str = ""
    duplicate_of: str | None = None


# Curated 47-volume 19th-century primary archive corpus spanning 7 maritime systems
# (US, UK/Ireland, Canada, British India, France, Spain, China/Global).
# Total PDF + published OCR footprint ~1.5-1.9 GB (well below the local 6 GiB disk guard).
CURATED_VOLUMES: list[VolumeSpec] = [
    # --- Pillar A: U.S. Life-Saving Service (USLSS) Annual Reports (FY 1876-1902) ---
    # Note: target_year strictly records the printed FISCAL YEAR ENDED JUNE 30 (verified on cover OCR),
    # never the later Government Printing Office imprint year.
    VolumeSpec("annualreportope07servgoog", "internet_archive", "uslss_annual_report", "US", "casualties", "1876", 1, "Public Domain (US Gov)", notes="FY ended June 30, 1876 (first formal USLSS annual report; casualty tables & totals)"),
    VolumeSpec("lifesavingservic00unitrich", "internet_archive", "uslss_annual_report", "US", "casualties", "1879", 1, "Public Domain (US Gov)", notes="FY ended June 30, 1879 UC/OCA scan with 5 OCR files; standardized district casualty tables & recapitulations"),
    VolumeSpec("lifesavingservic01unitrich", "internet_archive", "uslss_annual_report", "US", "casualties", "1880", 1, "Public Domain (US Gov)", notes="FY ended June 30, 1880 UC/OCA scan; full vessel-level casualty tables + weather/cause/lives"),
    VolumeSpec("lifesavingservic03unitrich", "internet_archive", "uslss_annual_report", "US", "casualties", "1881", 1, "Public Domain (US Gov)", notes="FY ended June 30, 1881 UC/OCA scan; vessel-level casualties + district subtotals"),
    VolumeSpec("annualreportope02servgoog", "internet_archive", "uslss_annual_report", "US", "casualties", "1882", 1, "Public Domain (US Gov)", notes="FY ended June 30, 1882 (imprint 1883; cited in PLAN_VALIDACION_72H.md; cover verified p7)"),
    VolumeSpec("lifesavingservic10unitrich", "internet_archive", "uslss_annual_report", "US", "casualties", "1884", 2, "Public Domain (US Gov)", notes="FY ended June 30, 1884 UC/OCA scan (canonical FY 1884 copy); casualty tables & totals"),
    VolumeSpec("annualreportope04servgoog", "internet_archive", "uslss_annual_report", "US", "casualties", "1884", 1, "Public Domain (US Gov)", notes="FY ended June 30, 1884 Google Books scan (imprint 1885; duplicate digitization of lifesavingservic10unitrich, excluded from casualty data tables to prevent FY 1884 double-counting)", duplicate_of="lifesavingservic10unitrich"),
    VolumeSpec("annualreporto301888unit", "internet_archive", "uslss_annual_report", "US", "casualties", "1888", 1, "Public Domain (US Gov)", notes="FY ended June 30, 1888 (imprint 1889); clean hOCR/djvu"),
    VolumeSpec("lifesavingservic08unitrich", "internet_archive", "uslss_annual_report", "US", "casualties", "1893", 2, "Public Domain (US Gov)", notes="FY ended June 30, 1893 UC/OCA scan; casualty tables"),
    VolumeSpec("annualreportope05servgoog", "internet_archive", "uslss_annual_report", "US", "casualties", "1896", 2, "Public Domain (US Gov)", notes="FY ended June 30, 1896 (imprint 1897; cover verified p9)"),
    VolumeSpec("annualreportofun1902unit", "internet_archive", "uslss_annual_report", "US", "casualties", "1902", 2, "Public Domain (US Gov)", notes="FY ended June 30, 1902 (imprint 1903; 13-district scheme); late-period comparison"),

    # --- Pillar A/B: UK Board of Trade, Ireland, RNLI, Statistical Society, Royal Commission ---
    VolumeSpec("op1249491-1001", "internet_archive", "uk_bot_parliamentary_wrecks", "UK_IE", "casualties", "1864-1866", 1, "Public Domain (UK Parliamentary Paper)", notes="Board of Trade Return of Wrecks or Shipping Casualties on Coast of Ireland, 1864-66"),
    VolumeSpec("annual-abstract-of-statistics-gb_1861-1878_23-26", "internet_archive", "uk_bot_statistical_abstract", "UK", "casualties", "1861-1878", 1, "Public Domain (UK HMSO / Board of Trade)", notes="Official Board of Trade Statistical Abstract: UK Wrecks/Casualties & Merchant Shipping traffic"),
    VolumeSpec("annual-abstract-of-statistics-gb_1875-1891_37-39", "internet_archive", "uk_bot_statistical_abstract", "UK", "casualties", "1875-1891", 1, "Public Domain (UK HMSO / Board of Trade)", notes="Official Board of Trade Statistical Abstract 1875-1891: Wrecks, Lives Lost & Shipping Tonnage"),
    VolumeSpec("jstor-2338582", "internet_archive", "uk_lloyds_bot_statistical_soc", "UK", "casualties", "1865", 1, "Public Domain (1865 JSSL)", notes="Statistical Society of London tables of Shipping Casualties extracted from Lloyd's List"),
    VolumeSpec("jstor-2338651", "internet_archive", "uk_lloyds_bot_statistical_soc", "UK", "casualties", "1866", 1, "Public Domain (1866 JSSL)", notes="Analysis with percentages of Summary of Wrecks and Casualties"),
    VolumeSpec("lifeboatorjourn00unkngoog", "internet_archive", "uk_rnli_lifeboat_wreck_register", "UK", "casualties", "1853-1855", 2, "Public Domain (RNLI 1855)", notes="RNLI Life-Boat Journal reprinting official UK Wreck Register & Chart tables"),
    VolumeSpec("bp_15620", "internet_archive", "uk_bot_wreck_chart", "UK", "casualties", "1880-1881", 2, "Public Domain (UK)", notes="Wreck Chart of the British Isles 1880-81"),
    VolumeSpec("op1245070-1001", "internet_archive", "uk_parliament_lighthouses", "UK", "lighthouses_fresnel", "1834", 2, "Public Domain (UK Parliamentary Paper)", notes="1834 Report from the Select Committee on Lighthouses"),
    VolumeSpec("reportofcommissi00grea", "internet_archive", "uk_royal_commission_lights_1861", "UK", "lighthouses_fresnel", "1861", 1, "Public Domain (UK Parliamentary Paper)", notes="1861 Royal Commission on Lights, Buoys, and Beacons: full UK catoptric/dioptric Fresnel audit"),

    # --- Pillar A/B: Canada Department of Marine & Fisheries (Wrecks + Lights) ---
    VolumeSpec("supplementtoannu1895cana", "internet_archive", "canada_marine_fisheries", "CA", "both", "1895-1896", 1, "Public Domain (Canada Sessional Papers)", notes="Supplement to Marine & Fisheries Annual Report 1895-96: Wrecks & Casualties + Lighthouse reports"),
    VolumeSpec("1901v35i9p21_0025", "internet_archive", "canada_marine_fisheries", "CA", "both", "1899-1900", 1, "Public Domain (Canada Sessional Papers)", notes="Marine Annual Report 1899-1900: Statement of Wrecks & Casualties (date, place, cause, weather, lives) + Lights"),
    VolumeSpec("1902v36i9p21_0083", "internet_archive", "canada_marine_fisheries", "CA", "both", "1900-1901", 1, "Public Domain (Canada Sessional Papers)", notes="Marine Annual Report 1900-1901: Statement of Wrecks & Casualties + Lighthouses"),
    VolumeSpec("1903v37i8p21_0139", "internet_archive", "canada_marine_fisheries", "CA", "both", "1901-1902", 2, "Public Domain (Canada Sessional Papers)", notes="Marine Annual Report 1901-1902"),

    # --- Pillar A: British India Wrecks & Casualties ---
    VolumeSpec("india.history.resource.108908", "internet_archive", "india_wrecks_casualties", "IN", "casualties", "1878-1880", 1, "Public Domain (Govt of India)", notes="Return of Wrecks and Casualties in Indian Waters 1878-1880 (tabular vessel-level records with weather/time/cause)"),
    VolumeSpec("india.history.resource.108909", "internet_archive", "india_wrecks_casualties", "IN", "casualties", "1881-1883", 1, "Public Domain (Govt of India)", notes="Return of Wrecks and Casualties in Indian Waters 1881-1883"),

    # --- Pillar B: U.S. Light-House Board Reports, US Light Lists & Canada Light List (1861-1901) ---
    VolumeSpec("annualreportlig01boargoog", "internet_archive", "us_lighthouse_board", "US", "lighthouses_fresnel", "1901", 1, "Public Domain (US Gov)", notes="FY ended June 30, 1901 US Light-House Board Annual Report (cover verified p10, Doc. 2228; Google Books metadata erroneously listed series start 1852)"),
    VolumeSpec("papersonthecompa00unitiala", "internet_archive", "us_lighthouse_board", "US", "lighthouses_fresnel", "1861", 1, "Public Domain (US Gov)", notes="1861 US Light-House Board technical monograph on Catoptric vs Dioptric/Fresnel illumination (non-catalog technical papers)"),
    VolumeSpec("cihm_57513", "internet_archive", "us_light_list", "US", "lighthouses_fresnel", "1871", 1, "Public Domain (US Gov / CIHM)", notes="1871 List of Lights Northern Lake & River Coasts of US (and Canadian shores): Fresnel order, lat/lon, established/refitted years"),
    VolumeSpec("cihm_57562", "internet_archive", "us_light_list", "US", "lighthouses_fresnel", "1873", 1, "Public Domain (US Gov / CIHM)", notes="1873 List of Lights Northern Lake & River Coasts of US (and Canadian shores)"),
    VolumeSpec("listlightsandfo00unkngoog", "internet_archive", "canada_light_list", "CA", "lighthouses_fresnel", "1878", 1, "Public Domain (Canada Dept. of Marine & Fisheries)", notes="1878 Dominion of Canada List of Lights and Fog-Signals (Dept. of Marine & Fisheries, Supplement No. 1, FY ended June 30, 1878; Google Books metadata erroneously listed US 1874)"),
    VolumeSpec("annualreportlig03statgoog", "internet_archive", "us_lighthouse_board", "US", "lighthouses_fresnel", "1891", 1, "Public Domain (US Gov)", notes="FY ended June 30, 1891 US Light-House Board Annual Report: complete district tables, lens orders & fog signals"),
    VolumeSpec("annualreportlig00boargoog", "internet_archive", "us_lighthouse_board", "US", "lighthouses_fresnel", "1895", 2, "Public Domain (US Gov)", notes="FY ended June 30, 1895 US Light-House Board Annual Report"),
    VolumeSpec("annualreportlig00statgoog", "internet_archive", "us_lighthouse_board", "US", "lighthouses_fresnel", "1900", 2, "Public Domain (US Gov)", notes="FY ended June 30, 1900 US Light-House Board Annual Report"),

    # --- Pillar B: France Commission des Phares / ENPC (Fresnel Rollout 1825-1861) ---
    VolumeSpec("ENPC_OUV_4_6647_1825", "internet_archive", "france_commission_des_phares", "FR", "lighthouses_fresnel", "1825", 1, "Public Domain (ENPC / BnF)", notes="1825 Commission des Phares master plan (Fresnel / Rossel)"),
    VolumeSpec("ENPC02_OUV_8_6636_C389_1830", "internet_archive", "france_etat_des_phares", "FR", "lighthouses_fresnel", "1830", 1, "Public Domain (ENPC)", notes="1830 Description sommaire des phares et fanaux allumés sur les côtes de France"),
    VolumeSpec("ENPC02_OUV_8_6636_C389_1836", "internet_archive", "france_etat_des_phares", "FR", "lighthouses_fresnel", "1836", 1, "Public Domain (ENPC)", notes="1836 Description sommaire des phares et fanaux"),
    VolumeSpec("ENPC02_OUV_8_6636_C389_1840", "internet_archive", "france_etat_des_phares", "FR", "lighthouses_fresnel", "1840", 1, "Public Domain (ENPC)", notes="1840 Description sommaire des phares et fanaux"),
    VolumeSpec("ENPC02_OUV_8_6636_C389_1845", "internet_archive", "france_etat_des_phares", "FR", "lighthouses_fresnel", "1845", 2, "Public Domain (ENPC)", notes="1845 Description sommaire des phares et fanaux"),
    VolumeSpec("descriptionsomma00fran", "internet_archive", "france_etat_des_phares", "FR", "lighthouses_fresnel", "1861", 1, "Public Domain (France Admin Phares)", notes="1861 Description sommaire des phares et fanaux (5 OCR files, 176 pp, Paris meridian coords + Fresnel orders)"),

    # --- Pillar B: Admiralty / Findlay / Global / China Light Lists ---
    VolumeSpec("bub_gb_Fb7__fBgY0YC", "internet_archive", "uk_admiralty_lights", "UK", "lighthouses_fresnel", "1832", 1, "Public Domain (UK Admiralty)", notes="1832 Lighthouses of the British Islands (pre-Fresnel baseline)"),
    VolumeSpec("cihm_47776", "internet_archive", "global_findlay_lighthouses", "GLOBAL", "lighthouses_fresnel", "1861", 1, "Public Domain (Findlay 1861 / CIHM)", notes="1861 Findlay Description and List of the Lighthouses of the World: global Fresnel orders, coords, year established"),
    VolumeSpec("cihm_36126", "internet_archive", "uk_admiralty_lights", "CA_UK", "lighthouses_fresnel", "1864", 2, "Public Domain (UK Admiralty / CIHM)", notes="1864 Admiralty List of Lights: British North America"),
    VolumeSpec("cihm_53620", "internet_archive", "uk_admiralty_lights", "US_CA", "lighthouses_fresnel", "1888", 1, "Public Domain (UK Admiralty / CIHM)", notes="1888 Admiralty List of Lights: Eastern Coasts of North America & Central America (corrected to 31 Dec 1887; IA metadata listed 1885)"),
    VolumeSpec("listoflighthouse00chin", "internet_archive", "china_customs_lights", "CN", "lighthouses_fresnel", "1881", 2, "Public Domain (Chinese Maritime Customs)", notes="1881 List of Lighthouses on the Coast and Rivers of China"),

    # --- Pillar B: Spain 1847/1858 Plan General de Alumbrado Marítimo (BVPB CC BY 4.0) + Coulier 1845 ---
    VolumeSpec(
        "bvpb_407385_plan_alumbrado_1858",
        "bvpb",
        "spain_plan_alumbrado_1847_1858",
        "ES",
        "lighthouses_fresnel",
        "1847-1858",
        1,
        "CC BY 4.0 (BVPB / Ministerio de Cultura)",
        direct_url="https://bvpb.mcu.es/es/catalogo_imagenes/grupo.do?path=146162",
        notes="Plan general para el alumbrado marítimo de las costas y puertos de España e islas adyacentes (1847 RD / Imprenta Nacional 1858)",
    ),
    VolumeSpec("bub_gb_lwICHbIjIDAC", "internet_archive", "spain_coulier_phares", "ES", "lighthouses_fresnel", "1845", 2, "Public Domain (Coulier 1845)", notes="1845 Coulier Atlas général des phares — Espagne (pre-1847 baseline)"),
]


HATHITRUST_SERIAL_RECORDS = [
    ("uslss_annual_report_main", "012369896", "Annual report of the operations of the United States Life-Saving Service (1876-1914)"),
    ("uslss_annual_report_1915", "000068213", "USLSS / USCG Annual Report (1914/15+)"),
    ("uslhb_annual_report_chi", "100740676", "Annual report of the Light-House Board (1872-1909)"),
    ("uslhb_annual_report_mdp", "005638012", "Annual report of the Light-House Board to the Secretary of the Treasury"),
    ("uslhb_annual_report_uc1", "010307347", "Annual report of the Light-House Board (UC series)"),
    ("uk_bot_lighthouse_lanterns", "007958547", "Great Britain Board of Trade: Correspondence relative to lighthouse lanterns"),
    ("uk_bot_merchant_shipping_tables", "002140777", "Great Britain Board of Trade: Tables showing the progress of merchant shipping"),
]


def select_best_ia_files(files: list[dict[str, Any]]) -> dict[str, dict[str, Any] | None]:
    """Identify the best PDF and published OCR files from an Internet Archive metadata `files` list."""
    pdfs = [f for f in files if f.get("name", "").lower().endswith(".pdf")]
    # Prefer text/searchable PDF (not _bw or _text duplicates if main exists, else smallest clean original)
    pdfs_sorted = sorted(
        pdfs,
        key=lambda f: (
            0 if f.get("source") == "derivative" and "_bw" not in f.get("name", "").lower() else 1,
            int(f.get("size", 10**12) or 10**12),
        ),
    )

    def pick_suffix(suffixes: tuple[str, ...]) -> dict[str, Any] | None:
        for suf in suffixes:
            for f in files:
                if f.get("name", "").lower().endswith(suf):
                    return f
        return None

    return {
        "pdf": pdfs_sorted[0] if pdfs_sorted else None,
        "hocr": pick_suffix(("_hocr.html", "_chocr.html.gz")),
        "djvu_xml": pick_suffix(("_djvu.xml",)),
        "djvu_txt": pick_suffix(("_djvu.txt",)),
        "scandata": pick_suffix(("_scandata.xml",)),
        "page_numbers": pick_suffix(("_page_numbers.json",)),
    }


def audit_repositories(session) -> list[dict[str, Any]]:
    """Probe sanctioned public endpoints and document exact HTTP access & license posture."""
    probes = [
        ("internet_archive_metadata", "Internet Archive Metadata & Download API", "https://archive.org/metadata/annualreportope02servgoog", "Public Domain (19th-c. government & institutional scans)"),
        ("hathitrust_bib_api", "HathiTrust Official Bibliographic API", "https://catalog.hathitrust.org/api/volumes/brief/recordnumber/012369896.json", "Public Domain metadata / partner login required for bulk PDF"),
        ("hathitrust_babel_pdf", "HathiTrust Babel PDF Endpoint (compliance check)", "https://babel.hathitrust.org/cgi/imgsrv/download/pdf?id=chi.097379181", "Restricted (blocked to automated download; respected)"),
        ("bnf_catalogue_sru", "BnF Official Catalogue SRU API", "https://catalogue.bnf.fr/api/SRU?version=1.2&operation=searchRetrieve&query=bib.anywhere%20all%20%22Statistique%20des%20naufrages%22&maximumRecords=5", "Etalab Open License (bibliographic metadata)"),
        ("gallica_sru", "Gallica BnF SRU API (compliance check)", "https://gallica.bnf.fr/SRU?version=1.2&operation=searchRetrieve&query=gallica%20all%20%22Statistique%20des%20naufrages%22&maximumRecords=3", "WAF HTTP 403 to automated HTTP clients (respected; not bypassed)"),
        ("bne_bdh", "Biblioteca Digital Hispánica (BNE) (compliance check)", "https://bdh.bne.es/bnesearch/detalle/bdh0000238109", "CC BY-NC-SA 4.0 / WAF HTTP 403 to automated HTTP clients (respected)"),
        ("europeana_api", "Europeana Search API v2 (BVPB/BNE/BnF index)", "https://api.europeana.eu/record/v2/search.json?wskey=api2demo&query=%22plan+general+para+el+alumbrado%22&rows=5", "CC0 metadata; item licenses per provider (BVPB CC BY 4.0)"),
        ("bvpb_oai_pmh", "Biblioteca Virtual del Patrimonio Bibliográfico (BVPB OAI-PMH)", "https://bvpb.mcu.es/i18n/oai/oai_bvpb.mcu.es.do?verb=GetRecord&identifier=oai:bvpb.mcu.es:407385&metadataPrefix=oai_dc", "CC BY 4.0 (Ministerio de Cultura, Spain)"),
        ("upenn_online_books", "UPenn Online Books Serial Index", "https://onlinebooks.library.upenn.edu/webbin/serial?id=uslifesaverept", "Open bibliographic directory"),
        ("uk_data_gov_ckan", "UK data.gov.uk CKAN (MEDIN / ADS shipwrecks)", "https://ckan.publishing.service.gov.uk/api/3/action/package_search?q=shipwrecks&rows=5", "OGL v3.0 / ADS terms"),
        ("loc_api", "Library of Congress API (compliance check)", "https://www.loc.gov/search/?q=%22Light-House+Board%22&fo=json&c=3", "Cloudflare HTTP 403 to automated HTTP clients (respected)"),
    ]
    rows: list[dict[str, Any]] = []
    ts = datetime.now(timezone.utc).isoformat()
    for key, label, url, license_note in probes:
        try:
            r = session.get(url, timeout=15, allow_redirects=True)
            status = r.status_code
            ct = r.headers.get("Content-Type", "")
            nbytes = len(r.content)
            access = "open_api_ok" if status == 200 else f"restricted_http_{status}_respected"
        except Exception as exc:
            status = None
            ct = ""
            nbytes = 0
            access = f"network_error_{type(exc).__name__}"
        rows.append(
            {
                "probe_key": key,
                "repository": label,
                "url": url,
                "http_status": status,
                "access_posture": access,
                "content_type": ct,
                "response_bytes": nbytes,
                "license_and_policy": license_note,
                "checked_at_utc": ts,
            }
        )
        polite_sleep(0.2)
    return rows


def fetch_hathitrust_holdings(session) -> list[dict[str, Any]]:
    """Query HathiTrust Official Bibliographic API for full 19th-c. serial holdings."""
    results: list[dict[str, Any]] = []
    for series_key, rec_id, label in HATHITRUST_SERIAL_RECORDS:
        url = f"https://catalog.hathitrust.org/api/volumes/brief/recordnumber/{rec_id}.json"
        r = session.get(url, timeout=20)
        r.raise_for_status()
        payload = r.json()
        recs = payload.get("records", {})
        rec = recs.get(rec_id, {})
        items = payload.get("items", [])
        pd_items = [it for it in items if it.get("rightsCode") in ("pd", "pdus", "cc-zero")]
        results.append(
            {
                "series_key": series_key,
                "record_number": rec_id,
                "label": label,
                "title": (rec.get("titles") or [label])[0],
                "record_url": rec.get("recordURL", f"https://catalog.hathitrust.org/Record/{rec_id}"),
                "oclcs": rec.get("oclcs", []),
                "lccns": rec.get("lccns", []),
                "total_items": len(items),
                "public_domain_items": len(pd_items),
                "items": [
                    {
                        "htid": it.get("htid"),
                        "enumcron": it.get("enumcron"),
                        "rights_code": it.get("rightsCode"),
                        "us_rights": it.get("usRightsString"),
                        "orig": it.get("orig"),
                        "item_url": it.get("itemURL"),
                    }
                    for it in items
                ],
            }
        )
        polite_sleep(0.2)
    return results


def fetch_bnf_records(session) -> list[dict[str, Any]]:
    """Query BnF Catalogue SRU (official HTTP 200 API) for French shipwreck & lighthouse catalogs."""
    queries = [
        ("statistique_naufrages", 'bib.anywhere all "Statistique des naufrages"'),
        ("annales_sauvetage_maritime", 'bib.title all "Annales du sauvetage maritime"'),
        ("phares_cotes_france", 'bib.title all "Description sommaire des phares"'),
        ("etat_eclairage_france", 'bib.title all "Phares des cotes de France"'),
    ]
    records: list[dict[str, Any]] = []
    ns = {"srw": "http://www.loc.gov/zing/srw/"}
    for qkey, cql in queries:
        r = session.get(
            "https://catalogue.bnf.fr/api/SRU",
            params={"version": "1.2", "operation": "searchRetrieve", "query": cql, "maximumRecords": 15},
            timeout=20,
        )
        r.raise_for_status()
        root = ET.fromstring(r.content)
        total = int(root.findtext(".//srw:numberOfRecords", default="0", namespaces=ns))
        for rec in root.findall(".//srw:record", namespaces=ns):
            ark = rec.findtext(".//srw:recordIdentifier", default="", namespaces=ns)
            titles = [sf.text for df in rec.findall('.//*[@tag="200"]') for sf in df.findall('.//*[@code="a"]') if sf.text]
            dates = [sf.text for df in rec.findall('.//*[@tag="210"]') for sf in df.findall('.//*[@code="d"]') if sf.text]
            urls = [sf.text for df in rec.findall('.//*[@tag="856"]') for sf in df.findall('.//*[@code="u"]') if sf.text]
            records.append(
                {
                    "query_key": qkey,
                    "query_total_hits": total,
                    "bnf_ark": ark,
                    "title": titles[0] if titles else "",
                    "date": dates[0] if dates else "",
                    "digital_urls": [u for u in urls if u.startswith("http")],
                }
            )
        polite_sleep(0.2)
    return records


def fetch_europeana_records(session) -> list[dict[str, Any]]:
    """Query Europeana Search API for Spanish & French 19th-c. lighthouse/shipwreck archives."""
    queries = [
        ("spain_plan_alumbrado", '"alumbrado maritimo" OR "plan general para el alumbrado"'),
        ("spain_cuaderno_faros", '"cuaderno de faros" OR "faros de las costas de espana" OR "noticia de los faros"'),
        ("france_phares_gallica", '"phares des cotes de france" OR "description sommaire des phares"'),
    ]
    rows: list[dict[str, Any]] = []
    for qkey, q in queries:
        r = session.get(
            "https://api.europeana.eu/record/v2/search.json",
            params={"wskey": "api2demo", "query": q, "rows": 20},
            timeout=20,
        )
        r.raise_for_status()
        d = r.json()
        for it in d.get("items", []):
            rows.append(
                {
                    "query_key": qkey,
                    "europeana_id": it.get("id"),
                    "title": (it.get("title") or [""])[0],
                    "year": (it.get("year") or [""])[0],
                    "country": (it.get("country") or [""])[0],
                    "data_provider": (it.get("dataProvider") or [""])[0],
                    "shown_at": (it.get("edmIsShownAt") or [""])[0],
                    "shown_by": (it.get("edmIsShownBy") or [""])[0],
                    "rights": (it.get("rights") or [""])[0],
                }
            )
        polite_sleep(0.2)
    return rows


def build_volume_catalog(session) -> list[dict[str, Any]]:
    """Enrich every curated volume with live repository metadata, file list, sizes, and OCR formats."""
    catalog: list[dict[str, Any]] = []
    for spec in CURATED_VOLUMES:
        entry: dict[str, Any] = asdict(spec)
        if spec.repository == "internet_archive":
            meta_url = f"https://archive.org/metadata/{spec.volume_id}"
            r = session.get(meta_url, timeout=25)
            r.raise_for_status()
            m = r.json()
            meta = m.get("metadata", {})
            files = m.get("files", [])
            picked = select_best_ia_files(files)
            pdf_f = picked["pdf"]
            ocr_formats = [k for k in ("hocr", "djvu_xml", "djvu_txt") if picked[k] is not None]
            entry.update(
                {
                    "metadata_url": meta_url,
                    "item_url": f"https://archive.org/details/{spec.volume_id}",
                    "title": str(meta.get("title", "")),
                    "creator": str(meta.get("creator", "")),
                    "metadata_year": str(meta.get("year") or meta.get("date") or ""),
                    "volume_label": str(meta.get("volume", "")),
                    "imagecount": int(meta["imagecount"]) if str(meta.get("imagecount", "")).isdigit() else None,
                    "pdf_filename": pdf_f.get("name") if pdf_f else None,
                    "pdf_size_bytes": int(pdf_f.get("size", 0) or 0) if pdf_f else 0,
                    "pdf_url": f"https://archive.org/download/{spec.volume_id}/{pdf_f['name']}" if pdf_f else None,
                    "ocr_files": {
                        k: {
                            "name": v["name"],
                            "size_bytes": int(v.get("size", 0) or 0),
                            "url": f"https://archive.org/download/{spec.volume_id}/{v['name']}",
                        }
                        for k, v in picked.items()
                        if k != "pdf" and v is not None
                    },
                    "available_ocr_formats": ocr_formats,
                    "published_ocr_available": len(ocr_formats) > 0,
                }
            )
            polite_sleep(0.15)
        elif spec.repository == "bvpb":
            entry.update(
                {
                    "metadata_url": "https://bvpb.mcu.es/i18n/oai/oai_bvpb.mcu.es.do?verb=GetRecord&identifier=oai:bvpb.mcu.es:407385&metadataPrefix=oai_dc",
                    "item_url": "https://bvpb.mcu.es/es/consulta/registro.do?id=407385",
                    "title": "Plan general para el alumbrado marítimo de las costas y puertos de España e islas adyacentes (1847 / Imprenta Nacional 1858)",
                    "creator": "España. Comisión Especial de Faros",
                    "metadata_year": "1858",
                    "volume_label": "1847/1858",
                    "imagecount": None,
                    "pdf_filename": f"{spec.volume_id}.pdf",
                    "pdf_size_bytes": 77317274,
                    "pdf_url": spec.direct_url,
                    "ocr_files": {},
                    "available_ocr_formats": [],
                    "published_ocr_available": False,
                }
            )
        catalog.append(entry)
    return catalog


def get_curated_volume_map() -> dict[str, VolumeSpec]:
    """Return authoritative curated metadata keyed by volume_id."""
    return {spec.volume_id: spec for spec in CURATED_VOLUMES}


def _flatten_catalog_rows(vol_rows: list[dict[str, Any]]) -> pd.DataFrame:
    flat_rows = []
    for r in vol_rows:
        ocr_bytes = sum(v["size_bytes"] for v in r.get("ocr_files", {}).values())
        flat_rows.append(
            {
                "volume_id": r["volume_id"],
                "repository": r["repository"],
                "series": r["series"],
                "country": r["country"],
                "pillar": r["pillar"],
                "target_year": r["target_year"],
                "priority": r["priority"],
                "license_label": r["license_label"],
                "duplicate_of": r.get("duplicate_of"),
                "title": r.get("title", ""),
                "metadata_year": r.get("metadata_year", ""),
                "imagecount": r.get("imagecount"),
                "pdf_size_bytes": r.get("pdf_size_bytes", 0),
                "ocr_size_bytes": ocr_bytes,
                "published_ocr_available": r.get("published_ocr_available", False),
                "available_ocr_formats": ",".join(r.get("available_ocr_formats", [])),
                "item_url": r.get("item_url", ""),
                "pdf_url": r.get("pdf_url", ""),
                "notes": r.get("notes", ""),
            }
        )
    return pd.DataFrame(flat_rows)


def refresh_processed_catalog_from_cache() -> dict[str, Any]:
    """Refresh processed volume_catalog.parquet strictly from cached raw volume_catalog.json + curated overrides.

    Does NOT make network calls and does NOT modify any file under data/raw/archives/.
    """
    ensure_dirs()
    raw_cat_path = RAW_ARCHIVES_DIR / "catalogs" / "volume_catalog.json"
    if not raw_cat_path.exists():
        raise FileNotFoundError(f"Missing cached raw catalog at {raw_cat_path}")

    cached_rows = json.loads(raw_cat_path.read_text(encoding="utf-8"))
    cached_by_id = {r["volume_id"]: dict(r) for r in cached_rows}
    merged_rows: list[dict[str, Any]] = []
    for spec in CURATED_VOLUMES:
        base = dict(cached_by_id.get(spec.volume_id, {}))
        base.update(asdict(spec))
        merged_rows.append(base)

    man_dir = PROCESSED_ARCHIVES_DIR / "manifests"
    df = _flatten_catalog_rows(merged_rows)
    pq_path = man_dir / "volume_catalog.parquet"
    df.to_parquet(pq_path, index=False)

    return {
        "mode": "from_cache",
        "raw_catalog_json": to_repo_relative(raw_cat_path),
        "raw_catalog_sha256": sha256_file(raw_cat_path),
        "volume_catalog_parquet": {
            "path": to_repo_relative(pq_path),
            "volumes": len(df),
            "duplicate_volumes": int(df["duplicate_of"].notna().sum()),
            "sha256": sha256_file(pq_path),
        },
        "projected_pdf_gb": round(df["pdf_size_bytes"].sum() / 1e9, 3),
        "projected_ocr_gb": round(df["ocr_size_bytes"].sum() / 1e9, 3),
    }


def run_catalog(skip_external_audits: bool = False, from_cache: bool = False) -> dict[str, Any]:
    if from_cache:
        return refresh_processed_catalog_from_cache()
    ensure_dirs()
    session = build_session()
    cat_dir = RAW_ARCHIVES_DIR / "catalogs"
    man_dir = PROCESSED_ARCHIVES_DIR / "manifests"

    outputs: dict[str, Any] = {}
    if not skip_external_audits:
        audit_rows = audit_repositories(session)
        audit_path = cat_dir / "repository_access_audit.json"
        outputs["repository_access_audit"] = {"path": to_repo_relative(audit_path), "count": len(audit_rows), "sha256": write_json(audit_path, audit_rows)}

        ht_rows = fetch_hathitrust_holdings(session)
        ht_path = cat_dir / "hathitrust_holdings.json"
        outputs["hathitrust_holdings"] = {
            "path": to_repo_relative(ht_path),
            "serials": len(ht_rows),
            "total_items": sum(r["total_items"] for r in ht_rows),
            "public_domain_items": sum(r["public_domain_items"] for r in ht_rows),
            "sha256": write_json(ht_path, ht_rows),
        }

        bnf_rows = fetch_bnf_records(session)
        bnf_path = cat_dir / "bnf_catalog_records.json"
        outputs["bnf_catalog_records"] = {"path": to_repo_relative(bnf_path), "count": len(bnf_rows), "sha256": write_json(bnf_path, bnf_rows)}

        eu_rows = fetch_europeana_records(session)
        eu_path = cat_dir / "europeana_spain_france_records.json"
        outputs["europeana_records"] = {"path": to_repo_relative(eu_path), "count": len(eu_rows), "sha256": write_json(eu_path, eu_rows)}

    vol_rows = build_volume_catalog(session)
    vol_json = cat_dir / "volume_catalog.json"
    vol_sha = write_json(vol_json, vol_rows)

    df = _flatten_catalog_rows(vol_rows)
    pq_path = man_dir / "volume_catalog.parquet"
    df.to_parquet(pq_path, index=False)

    outputs["volume_catalog_json"] = {"path": to_repo_relative(vol_json), "volumes": len(vol_rows), "sha256": vol_sha}
    outputs["volume_catalog_parquet"] = {"path": to_repo_relative(pq_path), "volumes": len(df), "sha256": sha256_file(pq_path)}
    outputs["projected_pdf_gb"] = round(df["pdf_size_bytes"].sum() / 1e9, 3)
    outputs["projected_ocr_gb"] = round(df["ocr_size_bytes"].sum() / 1e9, 3)
    return outputs


def main() -> None:
    parser = argparse.ArgumentParser(description="Build 19th-century primary archive catalog and access audit.")
    parser.add_argument("--skip-external-audits", action="store_true", help="Skip repository access/HathiTrust/BnF/Europeana probes.")
    parser.add_argument("--from-cache", action="store_true", help="Offline mode: refresh processed volume_catalog.parquet from cached raw JSON without network calls or raw writes.")
    args = parser.parse_args()
    summary = run_catalog(skip_external_audits=args.skip_external_audits, from_cache=args.from_cache)
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
