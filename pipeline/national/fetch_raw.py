"""Resumable raw downloader for historical and national lighthouse registries.

Usage:
    /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python pipeline/national/fetch_raw.py --sources all
    /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python pipeline/national/fetch_raw.py --sources lan flan es_hngis
"""
from __future__ import annotations

import argparse
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable

from common import (
    RAW_DIR,
    REPO_ROOT,
    fetch_arcgis_layer,
    fetch_file,
    fetch_wfs_pages,
    make_session,
    write_json_atomic,
)


def fetch_lan() -> dict:
    s = make_session()
    lic = "UK Data Service ReShare noncommercial only (SN 854172 / 10.5255/UKDA-SN-854172)"
    landing = fetch_file(
        "lan/reshare_854172.html",
        "https://reshare.ukdataservice.ac.uk/854172/",
        lic,
        session=s,
        allow_html=True,
    )
    zip_path = fetch_file(
        "lan/854172_HistoricalLighthouses.zip",
        "https://reshare.ukdataservice.ac.uk/854172/1/854172_HistoricalLighthouses.zip",
        lic,
        session=s,
        expected_md5="8851780f45b6f90ddcf34e13cd55c6b7",
    )
    return {"source": "lan", "files": [str(landing.relative_to(REPO_ROOT)), str(zip_path.relative_to(REPO_ROOT))]}


def fetch_flan() -> dict:
    s = make_session()
    lic = "CC-BY-4.0 (Zenodo 4597013 / UKDS SN 854607)"
    rec = fetch_file(
        "flan/zenodo_4597013.json",
        "https://zenodo.org/api/records/4597013",
        lic,
        session=s,
    )
    csv_p = fetch_file(
        "flan/F-LAN_DATASET.csv",
        "https://zenodo.org/api/records/4597013/files/F-LAN_DATASET.csv/content",
        lic,
        session=s,
        expected_md5="03d7eac638f5884c841c33ea402059fb",
    )
    cb_p = fetch_file(
        "flan/F-LAN_Codebook.rtf",
        "https://zenodo.org/api/records/4597013/files/F-LAN_Codebook.rtf/content",
        lic,
        session=s,
        expected_md5="b03940d545f4aa5b9dd2ccf66a2a9de7",
    )
    rm_p = fetch_file(
        "flan/readme_F-LAN.rtf",
        "https://zenodo.org/api/records/4597013/files/readme_F-LAN.rtf/content",
        lic,
        session=s,
        expected_md5="598622cb007bbb6b97c25e2381d5a2d1",
    )
    return {
        "source": "flan",
        "files": [str(p.relative_to(REPO_ROOT)) for p in (rec, csv_p, cb_p, rm_p)],
    }


def fetch_munoz_guerrero() -> dict:
    s = make_session()
    lic = "CC-BY-4.0 (Zenodo 23435442)"
    rec = fetch_file(
        "munoz_guerrero/zenodo_23435442.json",
        "https://zenodo.org/api/records/23435442",
        lic,
        session=s,
    )
    return {"source": "munoz_guerrero", "files": [str(rec.relative_to(REPO_ROOT))]}


def fetch_es_hngis() -> dict:
    s = make_session()
    lic = "CC-BY-SA-4.0 (CORA Dataverse 10.34810/DATA1135)"
    meta = fetch_file(
        "es_hngis/dataverse_DATA1135.json",
        "https://dataverse.csuc.cat/api/datasets/:persistentId/?persistentId=doi:10.34810/DATA1135",
        lic,
        session=s,
    )
    lh = fetch_file(
        "es_hngis/HNGIS_Lighthouses.zip",
        "https://dataverse.csuc.cat/api/access/datafile/80013",
        lic,
        session=s,
    )
    ports = fetch_file(
        "es_hngis/HNGIS_Ports.zip",
        "https://dataverse.csuc.cat/api/access/datafile/80027",
        lic,
        session=s,
    )
    readme = fetch_file(
        "es_hngis/Readme.txt",
        "https://dataverse.csuc.cat/api/access/datafile/80034",
        lic,
        session=s,
    )
    return {"source": "es_hngis", "files": [str(p.relative_to(REPO_ROOT)) for p in (meta, lh, ports, readme)]}


def fetch_es_ihm() -> dict:
    s = make_session()
    lic = "Non-commercial research with attribution: © Instituto Hidrográfico de la Marina (IHM)"
    caps = fetch_file(
        "es_ihm/wfs_capabilities.xml",
        "https://ideihm.covam.es/wfs/lucesIHM?service=WFS&request=GetCapabilities",
        lic,
        session=s,
    )
    pages = fetch_wfs_pages(
        "es_ihm/luces",
        "https://ideihm.covam.es/wfs/lucesIHM",
        "ms:LUCES",
        lic,
        session=s,
        output_format=None,
        page_size=1000,
        max_pages=40,
    )
    return {"source": "es_ihm", "pages": len(pages), "caps": str(caps.relative_to(REPO_ROOT))}


def fetch_fr_merimee() -> dict:
    s = make_session()
    lic = "Licence Ouverte 2.0 (Etalab / Ministère de la Culture POP Mérimée)"
    meta = fetch_file(
        "fr_merimee/datagouv_dataset.json",
        "https://www.data.gouv.fr/api/1/datasets/immeubles-proteges-au-titre-des-monuments-historiques-2/",
        lic,
        session=s,
    )
    csv_p = fetch_file(
        "fr_merimee/merimee.csv",
        "https://ministere-culture.s3.sbg.io.cloud.ovh.net/POP/merimee.csv",
        lic,
        session=s,
        timeout=300,
    )
    return {"source": "fr_merimee", "files": [str(meta.relative_to(REPO_ROOT)), str(csv_p.relative_to(REPO_ROOT))]}


def fetch_us_nps_nrhp() -> dict:
    s = make_session()
    lic = "Public Domain (U.S. National Park Service NRHP)"
    pages = fetch_arcgis_layer(
        "us_nps_nrhp/points",
        "https://mapservices.nps.gov/arcgis/rest/services/cultural_resources/nrhp_locations/MapServer/0",
        lic,
        session=s,
        where="UPPER(RESNAME) LIKE '%LIGHT%'",
        page_size=500,
    )
    return {"source": "us_nps_nrhp", "pages": len(pages)}


def fetch_us_uslhs_lenses() -> dict:
    s = make_session()
    lic = "Copyright © United States Lighthouse Society (non-profit 501c3; verify terms before commercial/bulk redistribution)"
    cl = fetch_file(
        "us_uslhs_lenses/classical_lenses.html",
        "https://uslhs.org/resources/lighthouse-technology/fresnel-lenses/classical-lenses",
        lic,
        session=s,
        allow_html=True,
    )
    op = fetch_file(
        "us_uslhs_lenses/operational_lenses.html",
        "https://uslhs.org/resources/lighthouse-technology/fresnel-lenses/operational-lenses",
        lic,
        session=s,
        allow_html=True,
    )
    return {"source": "us_uslhs_lenses", "files": [str(cl.relative_to(REPO_ROOT)), str(op.relative_to(REPO_ROOT))]}


def fetch_ie_irishlights() -> dict:
    s = make_session()
    lic = "CC-BY-4.0 (Commissioners of Irish Lights)"
    pages = fetch_arcgis_layer(
        "ie_irishlights/aton",
        "https://services-eu1.arcgis.com/jD89j6JX786MpRBU/arcgis/rest/services/Commissioners%20of%20Irish%20Lights%20Aids%20to%20Navigation/FeatureServer/0",
        lic,
        session=s,
        where="1=1",
        page_size=500,
    )
    return {"source": "ie_irishlights", "pages": len(pages)}


def fetch_uk_hes_scotland() -> dict:
    s = make_session()
    lic = "OGL-UK-3.0 (Historic Environment Scotland Listed Buildings)"
    z = fetch_file(
        "uk_hes_scotland/lb_scotland.zip",
        "https://inspire.hes.scot/AtomService/DATA/lb_scotland.zip",
        lic,
        session=s,
        timeout=180,
    )
    return {"source": "uk_hes_scotland", "files": [str(z.relative_to(REPO_ROOT))]}


def fetch_ca_parks_heritage() -> dict:
    s = make_session()
    lic = "Open Government Licence - Canada (Parks Canada Federal Heritage Designations)"
    meta = fetch_file(
        "ca_parks_heritage/package.json",
        "https://open.canada.ca/data/api/3/action/package_show?id=49d5ba7d-d860-40d9-9183-892979e4acbe",
        lic,
        session=s,
    )
    csv_p = fetch_file(
        "ca_parks_heritage/federal_heritage_designations_2026.csv",
        "https://open.canada.ca/data/dataset/49d5ba7d-d860-40d9-9183-892979e4acbe/resource/682d1e12-26dd-4d30-bb40-f04658502bcd/download/dataset-of-federal-heritage-designations-as-of-march-31-2026.csv",
        lic,
        session=s,
    )
    return {"source": "ca_parks_heritage", "files": [str(meta.relative_to(REPO_ROOT)), str(csv_p.relative_to(REPO_ROOT))]}


def fetch_ca_ccg_notmar() -> dict:
    s = make_session()
    lic = "Open Government Licence - Canada (Canadian Coast Guard List of Lights)"
    idx = fetch_file(
        "ca_ccg_notmar/list_lights_index.html",
        "https://www.notmar.gc.ca/list-lights",
        lic,
        session=s,
        allow_html=True,
    )
    html = idx.read_text(encoding="utf-8", errors="ignore")
    # Collect all regional HTML list pages (e.g. /publications/list-lights/atl/atl58-en.php)
    raw_links = sorted(set(re.findall(r'href=["\'](/publications/list-lights/[^"\']+-en\.php)["\']', html)))
    section_links = [
        l for l in raw_links
        if not any(skip in l.lower() for skip in ("front-en.php", "index-en.php", "annex_ais", "annex_racon"))
    ]

    def _download(link: str) -> str:
        parts = link.strip("/").split("/")
        vol = parts[-2]
        fname = parts[-1]
        p = fetch_file(
            f"ca_ccg_notmar/sections/{vol}__{fname}",
            f"https://www.notmar.gc.ca{link}",
            lic,
            allow_html=True,
            timeout=90,
        )
        return str(p.relative_to(REPO_ROOT))

    downloaded: list[str] = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(_download, l) for l in section_links]
        for fut in as_completed(futs):
            downloaded.append(fut.result())

    write_json_atomic(
        RAW_DIR / "ca_ccg_notmar" / "sections_index.json",
        {"count": len(downloaded), "files": sorted(downloaded), "license": lic},
    )
    return {"source": "ca_ccg_notmar", "sections": len(downloaded)}


def fetch_au_amsa() -> dict:
    s = make_session()
    lic = "CC-BY-4.0 (AMSA Aids to Navigation via CSIRO/BECRC WFS)"
    pages = fetch_wfs_pages(
        "au_amsa/aton",
        "https://www.cmar.csiro.au/geoserver/becrc/wfs",
        "becrc:becrc_wp2_aids_to_navigation",
        lic,
        session=s,
        output_format="application/json",
        page_size=1000,
        max_pages=5,
    )
    # Also fetch Queensland Marine Infrastructure & Vessels 1860-2006 (CC-BY-4.0)
    qld = fetch_file(
        "au_amsa/qld_marine_infrastructure_1860_2006.csv",
        "https://www.data.qld.gov.au/dataset/6af32e8b-78e6-4f7c-8bc1-aa9d89b225f6/resource/77a0ec41-2040-47f8-bdf8-69b81acc0bf3/download/marine-infrastructure-and-vessels-1860-2006.csv",
        "CC-BY-4.0 (Queensland State Archives / data.qld.gov.au)",
        session=s,
    )
    return {"source": "au_amsa", "wfs_pages": len(pages), "qld_csv": str(qld.relative_to(REPO_ROOT))}


def fetch_no_kystverket() -> dict:
    s = make_session()
    lic = "NLOD-2.0 (Kystverket Navigasjonsinstallasjoner - Lys)"
    meta = fetch_file(
        "no_kystverket/geonorge_metadata.json",
        "https://kartkatalog.geonorge.no/api/getdata/94b8c392-e2c8-426a-8dbe-ae828049a1df",
        lic,
        session=s,
    )
    pages = fetch_arcgis_layer(
        "no_kystverket/lys",
        "https://maps.kystverket.cloudgis.no/enterprise/rest/services/PROD/nfs_sistop_ekstern_prod/MapServer/3",
        lic,
        session=s,
        where="1=1",
        page_size=1000,
    )
    return {"source": "no_kystverket", "pages": len(pages), "meta": str(meta.relative_to(REPO_ROOT))}


def fetch_se_fyrwiki() -> dict:
    s = make_session()
    lic = "CC-BY-SA-3.0 (Svenska Fyrsällskapet Fyrwiki)"
    # Step 1: paginate all mainspace pages linking to [[WGS-84]]
    titles: list[str] = []
    blcontinue: str | None = None
    page_idx = 0
    while True:
        params = {
            "action": "query",
            "list": "backlinks",
            "bltitle": "WGS-84",
            "blnamespace": "0",
            "bllimit": "500",
            "format": "json",
        }
        if blcontinue:
            params["blcontinue"] = blcontinue
        p = fetch_file(
            f"se_fyrwiki/backlinks_{page_idx:03d}.json",
            "https://wiki.fyr.org/api.php",
            lic,
            session=s,
            params=params,
        )
        d = json.loads(p.read_text(encoding="utf-8"))
        for item in d.get("query", {}).get("backlinks", []):
            titles.append(item["title"])
        cont = d.get("continue", {}).get("blcontinue")
        if not cont:
            break
        blcontinue = cont
        page_idx += 1
        time.sleep(0.2)

    titles = sorted(set(titles))
    # Step 2: fetch full wikitext in clean MediaWiki batches of 40 titles
    batch_size = 40
    batch_files: list[str] = []
    for b_idx in range(0, len(titles), batch_size):
        chunk = titles[b_idx : b_idx + batch_size]
        b_num = b_idx // batch_size
        p = fetch_file(
            f"se_fyrwiki/pages_batch_{b_num:04d}.json",
            "https://wiki.fyr.org/api.php",
            lic,
            session=s,
            params={
                "action": "query",
                "prop": "revisions",
                "rvprop": "content|timestamp",
                "rvslots": "main",
                "titles": "|".join(chunk),
                "format": "json",
                "formatversion": "2",
            },
            timeout=120,
        )
        batch_files.append(str(p.relative_to(REPO_ROOT)))
        time.sleep(0.25)

    write_json_atomic(
        RAW_DIR / "se_fyrwiki" / "index.json",
        {"title_count": len(titles), "batches": batch_files, "license": lic},
    )
    return {"source": "se_fyrwiki", "titles": len(titles), "batches": len(batch_files)}


def fetch_de_bsh() -> dict:
    s = make_session()
    lic = "GeoNutzV (© BSH — Bundesamt für Seeschifffahrt und Hydrographie, Seezeichen nach S-57)"
    wfs = "https://gdi.bsh.de/en/mapservice/Navigation-marks-according-to-S-57-WFS"
    lnd = fetch_wfs_pages(
        "de_bsh/lndmrk",
        wfs,
        "Seezeichen:LNDMRK_lndmrk",
        lic,
        session=s,
        output_format="application/json",
        page_size=6000,
        max_pages=2,
        timeout=180,
    )
    lgt = fetch_wfs_pages(
        "de_bsh/lndmrk_lights",
        wfs,
        "Seezeichen:LNDMRK_lights",
        lic,
        session=s,
        output_format="application/json",
        page_size=6000,
        max_pages=2,
        timeout=180,
    )
    return {"source": "de_bsh", "lndmrk_pages": len(lnd), "lights_pages": len(lgt)}


def fetch_ar_shn() -> dict:
    s = make_session()
    lic = "Servicio de Hidrografía Naval (SHN Argentina, Datos Abiertos / Publicación H-539)"
    meta = fetch_file(
        "ar_shn/Mfaros.asp",
        "https://www.hidro.gob.ar/DA/Mfaros.asp",
        lic,
        session=s,
        allow_html=True,
    )
    z = fetch_file(
        "ar_shn/LibroFarosArgentinosDigital.zip",
        "https://www.hidro.gob.ar/Download/H539/LibroFarosArgentinosDigital.zip",
        lic,
        session=s,
        timeout=180,
    )
    return {"source": "ar_shn", "files": [str(meta.relative_to(REPO_ROOT)), str(z.relative_to(REPO_ROOT))]}


def fetch_gr_hnhs() -> dict:
    s = make_session()
    lic = "Hellenic Navy Lighthouse Service (Υπηρεσία Φάρων ΠΝ)"
    mon = fetch_file(
        "gr_hnhs/diatiritea_mnimeia.html",
        "https://yf.hellenicnavy.gr/diatiritea-mnimeia/",
        lic,
        session=s,
        allow_html=True,
    )
    chart = fetch_file(
        "gr_hnhs/perioches_chartis.html",
        "https://yf.hellenicnavy.gr/perioches-chartis/",
        lic,
        session=s,
        allow_html=True,
    )
    pdfs = sorted(set(re.findall(r"https://yf\.hellenicnavy\.gr/wp-content/uploads/[^\"']+\.pdf", chart.read_text(encoding="utf-8", errors="ignore"), re.I)))
    fetched_pdfs = []
    for u in pdfs:
        fname = u.split("/")[-1]
        p = fetch_file(f"gr_hnhs/pdfs/{fname}", u, lic, session=s, timeout=120)
        fetched_pdfs.append(str(p.relative_to(REPO_ROOT)))
    write_json_atomic(
        RAW_DIR / "gr_hnhs" / "index.json",
        {"monuments_html": str(mon.relative_to(REPO_ROOT)), "pdfs": fetched_pdfs, "license": lic},
    )
    return {"source": "gr_hnhs", "pdfs": len(fetched_pdfs)}


def fetch_cl_cmn() -> dict:
    s = make_session()
    lic = "CC0-1.0 (Consejo de Monumentos Nacionales de Chile / datos.gob.cl Monumentos Nacionales 2025)"
    rar = fetch_file(
        "cl_cmn/monumentos_nacionales_2025.rar",
        "https://datos.gob.cl/dataset/489f2e80-71f6-4851-9ac6-cfedc67df0aa/resource/7e0361e6-828e-494e-8ca9-b727c94de5ce/download/monumentos-nacionales.rar",
        lic,
        session=s,
        timeout=180,
    )
    return {"source": "cl_cmn", "files": [str(rar.relative_to(REPO_ROOT))]}


def fetch_jp_tokokai() -> dict:
    s = make_session()
    lic = "Tokokai (公益社団法人燈光会, Japan Aids to Navigation Association — reference only, check redistribution terms)"
    p50 = fetch_file(
        "jp_tokokai/list50.html",
        "https://www.tokokai.org/lighthouse/list50/",
        lic,
        session=s,
        allow_html=True,
    )
    p1 = fetch_file(
        "jp_tokokai/japanlist01.html",
        "https://www.tokokai.org/lighthouse/japanlist01/",
        lic,
        session=s,
        allow_html=True,
    )
    return {"source": "jp_tokokai", "files": [str(p50.relative_to(REPO_ROOT)), str(p1.relative_to(REPO_ROOT))]}


FETCHERS: dict[str, Callable[[], dict]] = {
    "lan": fetch_lan,
    "flan": fetch_flan,
    "munoz_guerrero": fetch_munoz_guerrero,
    "es_hngis": fetch_es_hngis,
    "es_ihm": fetch_es_ihm,
    "fr_merimee": fetch_fr_merimee,
    "us_nps_nrhp": fetch_us_nps_nrhp,
    "us_uslhs_lenses": fetch_us_uslhs_lenses,
    "ie_irishlights": fetch_ie_irishlights,
    "uk_hes_scotland": fetch_uk_hes_scotland,
    "ca_parks_heritage": fetch_ca_parks_heritage,
    "ca_ccg_notmar": fetch_ca_ccg_notmar,
    "au_amsa": fetch_au_amsa,
    "no_kystverket": fetch_no_kystverket,
    "se_fyrwiki": fetch_se_fyrwiki,
    "de_bsh": fetch_de_bsh,
    "ar_shn": fetch_ar_shn,
    "gr_hnhs": fetch_gr_hnhs,
    "cl_cmn": fetch_cl_cmn,
    "jp_tokokai": fetch_jp_tokokai,
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch raw national/historical lighthouse datasets.")
    parser.add_argument(
        "--sources",
        nargs="+",
        default=["all"],
        help=f"Source keys to fetch or 'all'. Available: {', '.join(FETCHERS)}",
    )
    args = parser.parse_args()
    selected = list(FETCHERS.keys()) if "all" in args.sources else args.sources
    results: dict[str, dict] = {}
    errors: dict[str, str] = {}

    for key in selected:
        if key not in FETCHERS:
            raise SystemExit(f"Unknown source: {key}")
        t0 = time.time()
        print(f"[fetch] {key} ...", flush=True)
        try:
            res = FETCHERS[key]()
            res["elapsed_s"] = round(time.time() - t0, 2)
            results[key] = res
            print(f"[ok]    {key} -> {res}", flush=True)
        except Exception as exc:
            errors[key] = str(exc)
            print(f"[FAIL]  {key} -> {exc}", flush=True)

    summary = {"results": results, "errors": errors}
    write_json_atomic(RAW_DIR / "fetch_summary.json", summary)
    if errors:
        print(f"Completed with {len(errors)} error(s): {list(errors.keys())}")
    else:
        print(f"All {len(results)} source(s) fetched cleanly.")


if __name__ == "__main__":
    main()
