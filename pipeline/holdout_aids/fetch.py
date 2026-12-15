"""Polite, reproducible fetcher for unseen official holdout AtoN sources.

Downloads raw official artifacts into data/raw/holdout_aids/ with sidecar metadata,
writes data/processed/holdout_aids/raw_manifest.json and probe_log.json, and avoids
any 403/401/CAPTCHA/anti-bot bypass or CC-BY-ND derivative ingestion.
"""

from __future__ import annotations

import argparse
import json
import shutil
import time
import urllib.parse
from pathlib import Path
from typing import Any

import requests

from pipeline.holdout_aids.common import (
    DISK_BUDGET_BYTES,
    OUT_DIR,
    RAW_DIR,
    USER_AGENT,
    dir_bytes,
    relpath,
    sha256_file,
    utc_now_iso,
    write_json,
)

TIMEOUT_S = 40

SOURCES: dict[str, dict[str, Any]] = {
    "ee_nma": {
        "country": "EE",
        "authority": "Transpordiamet (Estonian Transport Administration)",
        "license": (
            "CC-BY-4.0 (per avaandmed.eesti.ee distribution metadata; "
            "older geoportaal.ee catalog record cites CC-BY-SA-3.0)"
        ),
        "license_tier": "permissive_attribution",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "catalog_url": "https://avaandmed.eesti.ee/datasets/eesti-navigatsioonimarkide-andmekogu",
        "files": [
            ("nma_atons.xml", "https://nma.vta.ee/download_xml_file/XML"),
            (
                "avaandmed_meta.json",
                "https://avaandmed.eesti.ee/api/datasets/61369484-a8ba-431a-9125-4a88d49d3df7",
            ),
            (
                "inspire_beacon_sample.json",
                "https://inspire.geoportaal.ee/geoserver/TN_veetransport/wfs?"
                "service=WFS&version=2.0.0&request=GetFeature"
                "&typeNames=TN_veetransport%3ATN.WaterTransportNetwork.Beacon"
                "&outputFormat=application%2Fjson&count=3",
            ),
        ],
    },
    "lv_lja": {
        "country": "LV",
        "authority": "VSIA Latvijas Juras administracija (Maritime Administration of Latvia)",
        "license": "CC-BY-4.0",
        "license_tier": "permissive_attribution",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "catalog_url": "https://data.gov.lv/dati/lv/dataset/juras-navigacijas-dati",
        "files": [
            (
                "ajd_2026.zip",
                "https://data.gov.lv/dati/lv/dataset/ecf2e9f0-01a5-43e1-a143-0a7d6d7a6ab5/"
                "resource/c3686a42-9b9c-41f1-8288-dbaed9e28190/download/ajd_2026.zip",
            ),
            (
                "datagovlv_meta.json",
                "https://data.gov.lv/dati/api/3/action/package_show?id=juras-navigacijas-dati",
            ),
        ],
    },
    "is_lmi": {
        "country": "IS",
        "authority": "Natturufraedistofnun Islands / LMI (IS 50V)",
        "license": "CC-BY-4.0 (per natt.is/en/resources/open-data)",
        "license_tier": "permissive_attribution",
        "license_url": "https://www.natt.is/en/resources/open-data",
        "catalog_url": "https://gis.lmi.is/geoserver/IS_50V/wfs?service=WFS&version=2.0.0&request=GetCapabilities",
        "files": [
            (
                "is50v_mannvirki_6510.geojson",
                "https://gis.lmi.is/geoserver/IS_50V/wfs?"
                + urllib.parse.urlencode(
                    {
                        "service": "WFS",
                        "version": "2.0.0",
                        "request": "GetFeature",
                        "typeNames": "IS_50V:mannvirki_punktar",
                        "outputFormat": "application/json",
                        "srsName": "EPSG:4326",
                        "CQL_FILTER": "mannvirki=6510",
                        "count": "2000",
                    }
                ),
            ),
        ],
    },
    "nz_mnz": {
        "country": "NZ",
        "authority": "Maritime New Zealand",
        "license": "CC-BY-3.0-NZ",
        "license_tier": "permissive_attribution",
        "license_url": "https://creativecommons.org/licenses/by/3.0/nz/",
        "catalog_url": "https://www.arcgis.com/home/item.html?id=2696cba8c7f14699a5cb1fbbef0da590",
        "arcgis_layer": "https://services.arcgis.com/UpqbsAzIhYvD0Asu/arcgis/rest/services/Lighthouses_view/FeatureServer/0",
        "arcgis_item": "2696cba8c7f14699a5cb1fbbef0da590",
        "out_name": "lighthouses.geojson",
    },
    "nz_ecan": {
        "country": "NZ",
        "authority": "Environment Canterbury Regional Council",
        "license": "CC-BY-3.0-NZ",
        "license_tier": "permissive_attribution",
        "license_url": "https://creativecommons.org/licenses/by/3.0/nz/",
        "catalog_url": "https://www.arcgis.com/home/item.html?id=a0f5821789044bba9bc8c642624a24c1",
        "arcgis_layer": "https://gis.ecan.govt.nz/arcgis/rest/services/Public/Harbours/MapServer/0",
        "arcgis_item": "a0f5821789044bba9bc8c642624a24c1",
        "out_name": "maritime_markers.geojson",
    },
    "nz_nrc": {
        "country": "NZ",
        "authority": "Northland Regional Council",
        "license": (
            "CC-BY-4.0-NC (verbatim AGOL item: 'Creative Commons Attribution 4.0 "
            "New Zealand (CC BY 4.0) non-commercial licence')"
        ),
        "license_tier": "non_commercial_attribution",
        "license_url": "https://www.arcgis.com/home/item.html?id=bcae6e82157042738591cf419737d0cd",
        "catalog_url": "https://www.arcgis.com/home/item.html?id=bcae6e82157042738591cf419737d0cd",
        "arcgis_layer": "https://services2.arcgis.com/J8errK5dyxu7Xjf7/arcgis/rest/services/Navigation_Markers/FeatureServer/0",
        "arcgis_item": "bcae6e82157042738591cf419737d0cd",
        "out_name": "navigation_markers.geojson",
    },
}

VERIFIED_OBSTACLES: list[dict[str, str]] = [
    {
        "country": "NZ",
        "authority": "LINZ Data Service (Toitu Te Whenua)",
        "url": "https://data.linz.govt.nz/services/wfs?service=WFS&version=2.0.0&request=GetCapabilities",
        "status": "http_401_api_key_required",
        "detail": "Public WFS requires a registered free LINZ API key (HTTP 401 without key); not bypassed. NZ ENCs are also distributed behind IHO S-63 registration.",
    },
    {
        "country": "NZ",
        "authority": "data.govt.nz CKAN catalogue",
        "url": "https://catalogue.data.govt.nz/api/3/action/package_search?q=lighthouse",
        "status": "blocked_antibot_interstitial",
        "detail": "Returned HTML interstitial ('Pardon Our Interruption'); stopped immediately without bypass.",
    },
    {
        "country": "NZ",
        "authority": "Bay of Plenty Regional Council (AGOL hosted view)",
        "url": "https://www.arcgis.com/home/item.html?id=daf47a7d2fc845c78b639ba328e2d056",
        "status": "skipped_cc_by_nd_license",
        "detail": "919 maritime navigational aids (505 buoy, 323 beacon, 91 pole), but AGOL item license is CC BY-ND (No Derivatives: unadapted form only). Excluded from derivative standardized parquet.",
    },
    {
        "country": "NZ",
        "authority": "Bay of Plenty Regional Council (MapServer/35, CC-BY-3.0-NZ)",
        "url": "https://gis.boprc.govt.nz/server2/rest/services/BayOfPlentyMaps/Maritime/MapServer/35",
        "status": "timeout",
        "detail": "AGOL item 9a2ab725e29f4f8ea7dc085a466cfd71 lists CC BY 3.0 NZ, but gis.boprc.govt.nz timed out (10-12 s) on two polite probes.",
    },
    {
        "country": "NZ",
        "authority": "Environment Canterbury (Navigation_Safety/MapServer/2)",
        "url": "https://gis.ecan.govt.nz/arcgis/rest/services/Public/Navigation_Safety/MapServer/2",
        "status": "omitted_overlap_coarser_schema",
        "detail": "129 markers with only generic NAME field (e.g. 'Marker Post'); omitted to avoid overlap with ECan Harbours/MapServer/0 (387 rows with explicit Type_of_asset and Purpose_of_asset).",
    },
    {
        "country": "NZ",
        "authority": "Gisborne District Council (navigations_new)",
        "url": "https://www.arcgis.com/home/item.html?id=a082a3a4ea234215ab6332f2b46fdad8",
        "status": "omitted_no_explicit_type_or_cc_license",
        "detail": "Only 7 features with a Name field and no explicit open CC license or AtoN type column.",
    },
    {
        "country": "NZ",
        "authority": "Other NZ regional councils (NRC/MDC/WRC direct servers, AT/ORC/GWRC AGOL)",
        "url": "https://gis.nrc.govt.nz/server/rest/services?f=pjson",
        "status": "unreachable_or_no_public_aton_layer",
        "detail": "gis.nrc.govt.nz (network unreachable via 502; NRC AGOL hosted layer used instead), gis.waikatoregion.govt.nz (DNS 502), smartmaps.marlborough.govt.nz (timeout); AT, ORC, and GWRC public AGOL catalogs expose mooring areas/lines rather than an AtoN point inventory.",
    },
    {
        "country": "LV",
        "authority": "LJA notice.lja.lv live register",
        "url": "https://notice.lja.lv/lights_marks.php",
        "status": "omitted_no_explicit_open_license",
        "detail": "Public web table (and backend JSON endpoint) returned HTTP 200 but displays no explicit open-data license; only the CC-BY-4.0 data.gov.lv archive ajd_2026.zip was ingested.",
    },
    {
        "country": "LT",
        "authority": "Lithuania Open Data Portal (data.gov.lt)",
        "url": "https://data.gov.lt/datasets?q=navigacijos",
        "status": "http_500",
        "detail": "Both data.gov.lt and get.data.gov.lt returned HTTP 500; geoportal.lt CSW returned HTTP 404.",
    },
    {
        "country": "PL",
        "authority": "SIPAM (Polish Maritime Administration SDI)",
        "url": "https://ogc.sipam.gov.pl/geoserver/SIPAM/wfs?service=WFS&version=2.0.0&request=GetCapabilities",
        "status": "timeout",
        "detail": "Both ogc.sipam.gov.pl WFS and sipam.gov.pl/wss/service/atom timed out (15 s). gis.umgdy.gov.pl failed DNS (502).",
    },
    {
        "country": "DK",
        "authority": "Danish Maritime Authority (DMA) & Geodatastyrelsen (GST)",
        "url": "https://kort.dma.dk/server/rest/services?f=pjson",
        "status": "timeout_404_401_no_open_aton",
        "detail": "kort.dma.dk and map.dma.dk timed out (10 s); gis.gst.dk failed DNS (502); api.dataforsyningen.dk returned HTTP 401; geodata-info.dk CSW timed out; soefartsstyrelsen.dk legacy paths returned HTTP 404; opendata.dk CKAN API returned 404; 0 AtoN items among 83 AGOL items of msdi_gst.dk/sofart.dk. Dansk Fyrliste is published as a document/PDF rather than open GIS/CSV, and GST ENCs are S-57.",
    },
    {
        "country": "PT",
        "authority": "Instituto Hidrografico (IH) & AMN & Portos dos Acores",
        "url": "https://dados.gov.pt/api/1/organizations/instituto-hidrografico/",
        "status": "no_open_aton_layer_and_tls_502",
        "detail": "All 55 CC-BY IH datasets on dados.gov.pt are bathymetry, coastline, TSS, SAR, HFR radar, orca reports, and local notices (0 Lista de Luzes / AtoN point datasets). geoportal.hidrografico.pt returned 502 (TLS certificate mismatch for geomil-gmt.hidrografico.pt). azpt_admin Navigation_Aids AGOL FeatureServer returned ArcGIS 499 Token Required. amn.pt farois URL returned 404. IH distributes Lista de Luzes Vol. I via Loja do Navegante (digital publication, not open bulk vector).",
    },
    {
        "country": "BE",
        "authority": "Vlaamse Hydrografie / Afdeling Kust / Mercator",
        "url": "https://gis.afdelingkust.be/ows?service=WFS&version=2.0.0&request=GetCapabilities",
        "status": "no_aton_layer_exposed",
        "detail": "gis.afdelingkust.be WFS returned 11 layers (maritime boundaries, coastline, nature zones; 0 buoy/light layers). mercator.vlaanderen.be WFS returned 372 layers (0 buoy/light layers). data.gov.be returned 404.",
    },
    {
        "country": "HR",
        "authority": "Plovput ROSP & HHI GeoAdriatic",
        "url": "https://rosp.plovput.hr/",
        "status": "skipped_recaptcha_and_no_open_aton",
        "detail": "rosp.plovput.hr includes Google reCAPTCHA script and has no explicit open-data license; skipped without attempting extraction. data.gov.hr returned 0 results; geoadriatic.hhi.hr WFS/ArcGIS endpoints returned 404; hhi_01 AGOL exposes chart indexes/coastlines/ADRIREP rather than AtoN.",
    },
    {
        "country": "SI",
        "authority": "Slovenia Open Data Portal (podatki.gov.si)",
        "url": "https://podatki.gov.si/api/3/action/package_search?q=svetilnik+OR+pomorsk",
        "status": "zero_results",
        "detail": "HTTP 200 with count=0.",
    },
    {
        "country": "RO",
        "authority": "Romania Open Data Portal (data.gov.ro)",
        "url": "https://data.gov.ro/api/3/action/package_search?q=far+OR+navigatie+OR+baliza",
        "status": "zero_results",
        "detail": "HTTP 200 with count=0.",
    },
    {
        "country": "CY",
        "authority": "Cyprus Open Data Portal (data.gov.cy)",
        "url": "https://www.data.gov.cy/api/3/action/package_search?q=lighthouse+OR+navigation",
        "status": "http_404",
        "detail": "CKAN endpoint returned HTTP 404.",
    },
    {
        "country": "PACIFIC",
        "authority": "Pacific Data Hub (pacificdata.org)",
        "url": "https://pacificdata.org/data/api/3/action/package_search?q=lighthouse+OR+navigation+aid+OR+beacon",
        "status": "blocked_cloudflare_403",
        "detail": "HTTP 403 Cloudflare challenge ('Just a moment...'); skipped without bypass.",
    },
]


def _download_file(session: requests.Session, url: str, dest: Path, force: bool) -> dict[str, Any]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    meta_path = dest.with_name(dest.name + ".meta.json")
    if dest.exists() and meta_path.exists() and not force:
        return json.loads(meta_path.read_text(encoding="utf-8"))

    r = session.get(url, timeout=TIMEOUT_S, allow_redirects=True)
    r.raise_for_status()
    dest.write_bytes(r.content)
    meta = {
        "path": relpath(dest),
        "url": url,
        "final_url": r.url,
        "http_status": r.status_code,
        "content_type": r.headers.get("Content-Type", ""),
        "bytes": len(r.content),
        "fetched_utc": utc_now_iso(),
        "sha256": sha256_file(dest),
    }
    write_json(meta_path, meta)
    time.sleep(0.2)
    return meta


def _download_arcgis_geojson(
    session: requests.Session, layer_url: str, dest: Path, force: bool
) -> dict[str, Any]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    meta_path = dest.with_name(dest.name + ".meta.json")
    if dest.exists() and meta_path.exists() and not force:
        return json.loads(meta_path.read_text(encoding="utf-8"))

    cnt_r = session.get(
        layer_url + "/query",
        params={"where": "1=1", "returnCountOnly": "true", "f": "json"},
        timeout=TIMEOUT_S,
    )
    cnt_r.raise_for_status()
    expected_count = cnt_r.json().get("count")

    all_features: list[dict[str, Any]] = []
    offset = 0
    page_size = 1000
    while True:
        qparams = {
            "where": "1=1",
            "outFields": "*",
            "outSR": "4326",
            "f": "geojson",
            "resultOffset": str(offset),
            "resultRecordCount": str(page_size),
        }
        r = session.get(layer_url + "/query", params=qparams, timeout=TIMEOUT_S)
        r.raise_for_status()
        payload = r.json()
        feats = payload.get("features", [])
        all_features.extend(feats)
        exceeded = payload.get("exceededTransferLimit") or payload.get("properties", {}).get(
            "exceededTransferLimit"
        )
        if not feats or not exceeded or len(all_features) >= (expected_count or 10_000_000):
            break
        offset += len(feats)
        time.sleep(0.2)

    if expected_count is not None and len(all_features) != expected_count:
        raise RuntimeError(
            f"ArcGIS count mismatch for {layer_url}: expected {expected_count}, got {len(all_features)}"
        )

    fc = {
        "type": "FeatureCollection",
        "properties": {
            "source_layer": layer_url,
            "expected_count": expected_count,
            "fetched_count": len(all_features),
            "fetched_utc": utc_now_iso(),
        },
        "features": all_features,
    }
    raw_bytes = json.dumps(fc, ensure_ascii=False, indent=1).encode("utf-8")
    dest.write_bytes(raw_bytes)
    query_url = layer_url + "/query?where=1%3D1&outFields=*&outSR=4326&f=geojson"
    meta = {
        "path": relpath(dest),
        "url": query_url,
        "final_url": query_url,
        "http_status": 200,
        "content_type": "application/geo+json",
        "bytes": len(raw_bytes),
        "feature_count": len(all_features),
        "expected_count": expected_count,
        "fetched_utc": utc_now_iso(),
        "sha256": sha256_file(dest),
    }
    write_json(meta_path, meta)
    time.sleep(0.2)
    return meta


def fetch_all(force: bool = False) -> dict[str, Any]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # Remove unused scratch subdirectory if present from early exploration
    extra_dir = RAW_DIR / "nz_extra"
    if extra_dir.exists() and not any(extra_dir.iterdir()):
        shutil.rmtree(extra_dir)
    for stale in (RAW_DIR / "nz_boprc",):
        if stale.exists() and not any(stale.iterdir()):
            shutil.rmtree(stale)

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    manifest_files: list[dict[str, Any]] = []
    for src_key, cfg in SOURCES.items():
        sdir = RAW_DIR / src_key
        if "files" in cfg:
            for fname, url in cfg["files"]:
                meta = _download_file(session, url, sdir / fname, force=force)
                meta["source"] = src_key
                meta["country"] = cfg["country"]
                meta["license"] = cfg["license"]
                meta["license_tier"] = cfg["license_tier"]
                manifest_files.append(meta)
        elif "arcgis_layer" in cfg:
            item_id = cfg["arcgis_item"]
            item_url = f"https://www.arcgis.com/sharing/rest/content/items/{item_id}?f=json"
            imeta = _download_file(session, item_url, sdir / "agol_item.json", force=force)
            imeta["source"] = src_key
            imeta["country"] = cfg["country"]
            imeta["license"] = cfg["license"]
            imeta["license_tier"] = cfg["license_tier"]
            manifest_files.append(imeta)

            gmeta = _download_arcgis_geojson(
                session, cfg["arcgis_layer"], sdir / cfg["out_name"], force=force
            )
            gmeta["source"] = src_key
            gmeta["country"] = cfg["country"]
            gmeta["license"] = cfg["license"]
            gmeta["license_tier"] = cfg["license_tier"]
            manifest_files.append(gmeta)

    # Also validate IS_50V WFS numberMatched == len(features)
    is_path = RAW_DIR / "is_lmi" / "is50v_mannvirki_6510.geojson"
    is_fc = json.loads(is_path.read_text(encoding="utf-8"))
    is_matched = is_fc.get("numberMatched")
    is_ret = len(is_fc.get("features", []))
    if is_matched is not None and int(is_matched) != is_ret:
        raise RuntimeError(f"IS_50V count mismatch: matched={is_matched}, returned={is_ret}")

    # Save BOPRC AGOL item metadata JSON (license-only evidence of CC BY-ND exclusion; NO features)
    bop_meta_url = "https://www.arcgis.com/sharing/rest/content/items/daf47a7d2fc845c78b639ba328e2d056?f=json"
    bop_meta = _download_file(
        session, bop_meta_url, RAW_DIR / "audit_meta" / "nz_boprc_agol_item_cc_by_nd.json", force=force
    )
    bop_meta["source"] = "audit_only_excluded"
    bop_meta["country"] = "NZ"
    bop_meta["license"] = "CC-BY-ND (metadata only; features NOT downloaded or ingested)"
    bop_meta["license_tier"] = "excluded_no_derivatives"
    manifest_files.append(bop_meta)

    total_raw_bytes = dir_bytes(RAW_DIR)
    if total_raw_bytes > DISK_BUDGET_BYTES:
        raise RuntimeError(f"Raw disk budget exceeded: {total_raw_bytes} > {DISK_BUDGET_BYTES}")

    manifest = {
        "generated_utc": utc_now_iso(),
        "file_count": len(manifest_files),
        "manifest_bytes": sum(f["bytes"] for f in manifest_files),
        "raw_dir_total_bytes": total_raw_bytes,
        "files": manifest_files,
    }
    write_json(OUT_DIR / "raw_manifest.json", manifest)
    write_json(
        OUT_DIR / "probe_log.json",
        {
            "generated_utc": utc_now_iso(),
            "ingested_sources": sorted(SOURCES.keys()),
            "verified_obstacles": VERIFIED_OBSTACLES,
        },
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="Re-download existing files.")
    args = parser.parse_args()
    manifest = fetch_all(force=args.force)
    print(
        f"Fetched {manifest['file_count']} files "
        f"({manifest['manifest_bytes'] / 1e6:.2f} MB manifest; "
        f"{manifest['raw_dir_total_bytes'] / 1e6:.2f} MB raw dir)."
    )


if __name__ == "__main__":
    main()
