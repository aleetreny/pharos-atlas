"""Resumable SHA-256 verified fetcher for regional primary lighthouse sources (Asia, Africa, Latin America).

Respects all access blocks, copyright restrictions, rate limits, and the 650 MB disk budget.
Does NOT touch Wikimedia, OSM, MSI NGA, ARLHS, or duplicate data/raw/{national,vintages}/.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

from .common import (
    LICENSE_REGISTRY,
    OUT_DIR,
    RAW_DIR,
    REPO_ROOT,
    collect_raw_hashes,
    dir_size_bytes,
    fetch_arcgis_layer,
    fetch_file,
    fetch_wfs_geojson,
    make_session,
    total_regional_bytes,
    write_json_atomic,
)

# Verified blocks & unavailable official endpoints recorded during live discovery (2026-12-15)
VERIFIED_BLOCKS: list[dict[str, Any]] = [
    {
        "country": "BR",
        "authority": "Marinha do Brasil — CHM/DHN (Lista de Faróis DH2)",
        "url": "https://www.marinha.mil.br/chm/publicacoes-de-auxilio-a-navegacao/lista-de-farois",
        "status": "blocked_cloudflare_403",
        "evidence": "HTTP 403 Cloudflare anti-bot JS challenge ('Just a moment...'); respected without bypass. Official DH2 publication is commercial via EMGEPRON.",
        "mitigation": "Ingested IBGE official 2025 federal cartography WFS CCAR:BC250_2025_hdv_sinalizacao_p (326 'Farol ou farolete' points, Fees=NONE).",
    },
    {
        "country": "BR",
        "authority": "Marinha do Brasil — IDEM-DHN GeoServer WFS",
        "url": "https://idem.marinha.mil.br/geoserver/wfs?service=WFS&version=2.0.0&request=GetCapabilities",
        "status": "no_lighthouse_layer",
        "evidence": "HTTP 200 (133 FeatureTypes: oceanographic cruises, ENC boundaries, maritime limits); 0 lighthouse/AtoN point layers exposed.",
    },
    {
        "country": "BR",
        "authority": "Náutica Aberta (secondary derived DH2 web tool)",
        "url": "https://www.nauticaaberta.org/termos/",
        "status": "rejected_license_restriction",
        "evidence": "Explicit copyright restriction in /termos/: 'Não há licença aberta concedida: copiar, republicar ou derivar este material depende de autorização.' Respected; zero rows ingested.",
    },
    {
        "country": "BR",
        "authority": "dados.gov.br API / LUME UFRGS",
        "url": "https://dados.gov.br/dados/api/publico/conjuntos-dados",
        "status": "blocked_auth_401_and_timeout",
        "evidence": "dados.gov.br public API returned HTTP 401 without token; lume.ufrgs.br timed out (ReadTimeout).",
    },
    {
        "country": "PE",
        "authority": "Marina de Guerra del Perú — DHN / DIHIDRONAV",
        "url": "https://www.dhn.mil.pe/Archivos/desena/kmz/DESENA.rar",
        "status": "unavailable_404_502_dns_418",
        "evidence": "DESENA.rar returned HTTP 404; geoportal.dhn.mil.pe returned HTTP 502; ArcGIS FeatureServer host www.spincam.dhn.mil.pe failed DNS (no such host); datosabiertos.gob.pe returned HTTP 418; idep.gob.pe/geovisor returned HTTP 403.",
    },
    {
        "country": "ZA",
        "authority": "South African Navy Hydrographic Office (SANHO) & Transnet TNPA & SAHRA",
        "url": "https://www.sanho.co.za/",
        "status": "unavailable_404_timeout_403",
        "evidence": "sanho.co.za meta-refreshes to /default.htm which returns HTTP 404 (SAN HO-1 is paid); transnetnationalportsauthority.net, sahris.sahra.org.za, and egis.environment.gov.za timed out; data.gov.za failed DNS; sanparks.org returned HTTP 403; transnet.net/TNPA has 0 downloadable lighthouse files.",
    },
    {
        "country": "EG",
        "authority": "Egyptian Navy Hydrographic Department (ENHD) & EAMS",
        "url": "https://www.enhd.gov.eg/",
        "status": "unavailable_500_empty",
        "evidence": "enhd.gov.eg returned HTTP 500; eams.gov.eg returned HTTP 200 with 0 downloadable lighthouse/AtoN tables.",
    },
    {
        "country": "DZ",
        "authority": "Office National de la Signalisation Maritime (ONSM Algeria)",
        "url": "https://www.onsm-dz.com/",
        "status": "unavailable_502",
        "evidence": "HTTP 502 upstream backend error.",
    },
    {
        "country": "TN",
        "authority": "Tunisia Open Data Portal",
        "url": "https://catalog.data.gov.tn/api/3/action/package_search?q=phare",
        "status": "zero_matching_datasets",
        "evidence": "HTTP 200 CKAN count=0 for 'phare'.",
    },
    {
        "country": "MU",
        "authority": "Mauritius Open Data Portal & Mauritius Ports Authority",
        "url": "https://data.govmu.org/api/3/action/package_search?q=lighthouse",
        "status": "zero_matching_datasets",
        "evidence": "HTTP 200 CKAN count=0 for 'lighthouse'; mauport.com exposes ISO certificates only.",
    },
    {
        "country": "MX",
        "authority": "SEMAR Mexico (Cuaderno de Faros / DIGAOHM)",
        "url": "https://www.gob.mx/semar/articulos/cuaderno-de-faros",
        "status": "unavailable_404_502",
        "evidence": "gob.mx/semar/articulos/cuaderno-de-faros returned HTTP 404; digaohm.semar.gob.mx and api.datos.gob.mx returned HTTP 502.",
    },
    {
        "country": "HK",
        "authority": "Hong Kong Marine Department / DATA.GOV.HK / Hydrographic Office",
        "url": "https://data.gov.hk/en-data/api/3/action/package_search?q=lighthouse",
        "status": "zero_matching_datasets",
        "evidence": "HTTP 200 count=0 for lighthouse/AtoN datasets; hydro.gov.hk/eng/publications.php lists no open downloadable List of Lights CSV/GeoJSON.",
    },
    {
        "country": "SG",
        "authority": "Singapore MPA / data.gov.sg",
        "url": "https://api-production.data.gov.sg/v2/public/api/datasets?search=lighthouse",
        "status": "zero_matching_datasets",
        "evidence": "0 lighthouse/AtoN datasets in data.gov.sg; mpa.gov.sg lighthouse page returned HTTP 404.",
    },
    {
        "country": "MY",
        "authority": "Malaysia Marine Department / data.gov.my",
        "url": "https://www.marine.gov.my/jlm/",
        "status": "unavailable_404_400",
        "evidence": "marine.gov.my/jlm/ returned HTTP 404; api.data.gov.my/data-catalogue returned HTTP 400.",
    },
]


def _validate_pdf(b: bytes) -> None:
    if not b.startswith(b"%PDF"):
        raise ValueError("Payload is not a PDF (%PDF header missing)")


def _validate_zip(b: bytes) -> None:
    if not b.startswith(b"PK"):
        raise ValueError("Payload is not a ZIP/XLSX (PK header missing)")


def fetch_br_ibge_bc250() -> dict[str, Any]:
    meta = LICENSE_REGISTRY["br_ibge_bc250"]
    p = fetch_wfs_geojson(
        "br_ibge_bc250/bc250_2025_hdv_sinalizacao_p.geojson",
        "https://geoservicos.ibge.gov.br/geoserver/wfs",
        "CCAR:BC250_2025_hdv_sinalizacao_p",
        meta["license"],
        license_tier=meta["license_tier"],
        count=5000,
    )
    data = json.loads(p.read_text(encoding="utf-8"))
    return {"files": 1, "features": len(data.get("features", []))}


def fetch_co_dimar() -> dict[str, Any]:
    meta = LICENSE_REGISTRY["co_dimar"]
    sess = make_session()
    pub_pages = fetch_arcgis_layer(
        "co_dimar/publica",
        "https://ide.dimar.mil.co/serveridem/rest/services/DATOSABIERTOS/Ayudas_Navegacion_Publica/FeatureServer/0",
        meta["license"],
        license_tier=meta["license_tier"],
        session=sess,
    )
    priv_pages = fetch_arcgis_layer(
        "co_dimar/privada",
        "https://ide.dimar.mil.co/serveridem/rest/services/DATOSABIERTOS/Ayudas_Navegacion_Privada/FeatureServer/0",
        meta["license"],
        license_tier=meta["license_tier"],
        session=sess,
    )
    return {"pub_pages": len(pub_pages), "priv_pages": len(priv_pages)}


def fetch_ec_inocar() -> dict[str, Any]:
    meta = LICENSE_REGISTRY["ec_inocar"]
    pages = fetch_arcgis_layer(
        "ec_inocar/ayudas_inocar_24",
        "https://services9.arcgis.com/jqcbmuzMxQR7OuE2/arcgis/rest/services/AYUDAS_INOCAR_24/FeatureServer/12",
        meta["license"],
        license_tier=meta["license_tier"],
    )
    return {"pages": len(pages)}


def fetch_ar_shn_wfs() -> dict[str, Any]:
    meta = LICENSE_REGISTRY["ar_shn_wfs"]
    p = fetch_wfs_geojson(
        "ar_shn_wfs/shn_faros.geojson",
        "https://geoportal.shn.gob.ar/geoserver/wfs",
        "SHN:faros",
        meta["license"],
        license_tier=meta["license_tier"],
        count=1000,
    )
    data = json.loads(p.read_text(encoding="utf-8"))
    return {"files": 1, "features": len(data.get("features", []))}


def fetch_uy_sohma() -> dict[str, Any]:
    meta = LICENSE_REGISTRY["uy_sohma"]
    p = fetch_file(
        "uy_sohma/LAMINA_59_FAROS_DEL_URUGUAY_2021.pdf",
        "https://sohma.armada.mil.uy/attachments/article/305/LAMINA_59_FAROS_DEL_URUGUAY_2021.pdf",
        meta["license"],
        license_tier=meta["license_tier"],
        validate_fn=_validate_pdf,
    )
    return {"files": 1, "bytes": p.stat().st_size}


def fetch_ma_equipement() -> dict[str, Any]:
    meta = LICENSE_REGISTRY["ma_equipement"]
    sess = make_session()
    p_meta = fetch_file(
        "ma_equipement/package_show.json",
        "https://data.gov.ma/data/api/3/action/package_show",
        meta["license"],
        license_tier=meta["license_tier"],
        params={"id": "liste-des-phares-au-royaume-du-maroc"},
        session=sess,
    )
    p_xls = fetch_file(
        "ma_equipement/phares-vf.xlsx",
        "https://data.gov.ma/data/fr/dataset/094844d9-63d2-416a-b05e-e1e2d51c43a0/resource/ff12e5b7-f1bf-4927-85f8-41d89c1949b1/download/phares-vf.xlsx",
        meta["license"],
        license_tier=meta["license_tier"],
        session=sess,
        validate_fn=_validate_zip,
    )
    return {"files": 2, "xlsx_bytes": p_xls.stat().st_size, "meta_bytes": p_meta.stat().st_size}


def _fetch_kr_datagokr_item(
    rel_dir: str,
    filename: str,
    pk: str,
    uddi: str,
    license_id: str,
    license_tier: str,
    validate_fn=None,
) -> Path:
    sess = make_session()
    meta_path = fetch_file(
        f"{rel_dir}/{pk}_download_meta.json",
        "https://www.data.go.kr/tcs/dss/selectFileDataDownload.do",
        license_id,
        license_tier=license_tier,
        params={
            "publicDataPk": pk,
            "publicDataDetailPk": uddi,
            "atchFileId": "",
            "fileDetailSn": "1",
            "publicDataTyCode": "PR0051",
        },
        headers={
            "Referer": f"https://www.data.go.kr/data/{pk}/fileData.do",
            "X-Requested-With": "XMLHttpRequest",
        },
        session=sess,
    )
    j = json.loads(meta_path.read_text(encoding="utf-8"))
    if not j.get("status") or not j.get("atchFileId"):
        raise RuntimeError(f"data.go.kr {pk} did not return atchFileId: {j}")
    return fetch_file(
        f"{rel_dir}/{filename}",
        "https://www.data.go.kr/cmm/cmm/fileDownload.do",
        license_id,
        license_tier=license_tier,
        params={"atchFileId": j["atchFileId"], "fileDetailSn": str(j.get("fileDetailSn", "1"))},
        headers={"Referer": f"https://www.data.go.kr/data/{pk}/fileData.do"},
        session=sess,
        validate_fn=validate_fn,
    )


def fetch_kr_khoa() -> dict[str, Any]:
    m1 = LICENSE_REGISTRY["kr_khoa_lndmrk"]
    m2 = LICENSE_REGISTRY["kr_khoa_litflt"]
    m3 = LICENSE_REGISTRY["kr_mof_busan"]
    p1 = _fetch_kr_datagokr_item(
        "kr_khoa", "khoa_15130184_lndmrk_20250811.zip",
        "15130184", "uddi:7e4c467b-8e52-44a1-80fc-ebfd0660671b",
        m1["license"], m1["license_tier"], validate_fn=_validate_zip,
    )
    p2 = _fetch_kr_datagokr_item(
        "kr_khoa", "khoa_15130182_litflt_20250811.zip",
        "15130182", "uddi:b92ade08-df85-42a6-9224-e8015de9d1eb",
        m2["license"], m2["license_tier"], validate_fn=_validate_zip,
    )
    p3 = _fetch_kr_datagokr_item(
        "kr_mof_busan", "mof_busan_15144073_aton_20250623.csv",
        "15144073", "uddi:dba2eb99-21b7-429e-9189-fca0de69bb7a",
        m3["license"], m3["license_tier"],
    )
    return {"lndmrk_bytes": p1.stat().st_size, "litflt_bytes": p2.stat().st_size, "busan_bytes": p3.stat().st_size}


def fetch_tw_motcmpb() -> dict[str, Any]:
    meta = LICENSE_REGISTRY["tw_motcmpb"]
    sess = make_session()
    list_url = "https://www.motcmpb.gov.tw/Lighthouse?siteId=1&nodeId=50091"
    p_list = fetch_file(
        "tw_motcmpb/index.html",
        list_url,
        meta["license"],
        license_tier=meta["license_tier"],
        session=sess,
        allow_html=True,
    )
    html = p_list.read_text(encoding="utf-8", errors="ignore")
    raw_links = sorted(set(re.findall(r'href=["\'](/Lighthouse/Detail/[^"\']+)["\']', html, re.I)))
    detail_urls: list[tuple[str, str]] = []
    seen_ids: set[str] = set()
    for rel in raw_links:
        rel_clean = rel.replace("&amp;", "&")
        m_id = re.search(r"/Lighthouse/Detail/([0-9a-f-]+)", rel_clean, re.I)
        if not m_id:
            continue
        lid = m_id.group(1).lower()
        if lid in seen_ids:
            continue
        seen_ids.add(lid)
        detail_urls.append((lid, urljoin("https://www.motcmpb.gov.tw", rel_clean)))

    fetched = 0
    errors: list[str] = []
    for lid, durl in detail_urls:
        try:
            fetch_file(
                f"tw_motcmpb/detail_{lid}.html",
                durl,
                meta["license"],
                license_tier=meta["license_tier"],
                session=sess,
                allow_html=True,
            )
            fetched += 1
            time.sleep(0.1)
        except Exception as exc:
            errors.append(f"{lid}: {exc}")

    write_json_atomic(
        RAW_DIR / "tw_motcmpb" / "index.json",
        {"list_url": list_url, "detail_count": len(detail_urls), "fetched": fetched, "errors": errors},
    )
    return {"detail_links": len(detail_urls), "fetched": fetched, "errors": len(errors)}


def fetch_jp_jcg() -> dict[str, Any]:
    m_sup = LICENSE_REGISTRY["jp_jcg_supplements"]
    m_mji = LICENSE_REGISTRY["jp_jcg_meiji"]
    sess = make_session()
    # 1. License confirmation & Meiji list
    fetch_file(
        "jp_jcg/policy_pdl1.html",
        "https://www.kaiho.mlit.go.jp/questions/post-1.html",
        m_mji["license"],
        license_tier=m_mji["license_tier"],
        session=sess,
        allow_html=True,
    )
    fetch_file(
        "jp_jcg/meiji_top.html",
        "https://www.kaiho.mlit.go.jp/soshiki/koutsuu/toudai/meiji/top.html",
        m_mji["license"],
        license_tier=m_mji["license_tier"],
        session=sess,
        allow_html=True,
    )
    # 2. List of Lights Supplements (Vol. 1 & Vol. 2, 2025-2026 text PDFs)
    idx_url = "https://www1.kaiho.mlit.go.jp/shoshi/toudai/j_toudai.html"
    p_idx = fetch_file(
        "jp_jcg/j_toudai.html",
        idx_url,
        m_sup["license"],
        license_tier=m_sup["license_tier"],
        session=sess,
        allow_html=True,
    )
    html = p_idx.read_text(encoding="utf-8", errors="ignore")
    pdf_names = sorted(set(re.findall(r'href=["\']([^"\']+txt\.pdf)["\']', html, re.I)))

    fetched = 0
    errors: list[str] = []

    def _dl_pdf(pdf_name: str) -> tuple[str, str | None]:
        safe_name = re.sub(r"[^A-Za-z0-9_.\-]", "_", pdf_name)
        purl = urljoin(idx_url, pdf_name)
        try:
            fetch_file(
                f"jp_jcg/supplements/{safe_name}",
                purl,
                m_sup["license"],
                license_tier=m_sup["license_tier"],
                validate_fn=_validate_pdf,
                timeout=45,
            )
            return pdf_name, None
        except Exception as exc:
            return pdf_name, str(exc)

    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(_dl_pdf, pn) for pn in pdf_names]
        for f in as_completed(futs):
            pn, err = f.result()
            if err:
                errors.append(f"{pn}: {err}")
            else:
                fetched += 1

    write_json_atomic(
        RAW_DIR / "jp_jcg" / "index.json",
        {"index_url": idx_url, "pdf_count": len(pdf_names), "fetched": fetched, "errors": errors},
    )
    return {"meiji_html": 1, "supplement_pdfs": len(pdf_names), "fetched": fetched, "errors": len(errors)}


def fetch_in_dgll() -> dict[str, Any]:
    meta = LICENSE_REGISTRY["in_dgll"]
    sess = make_session()
    directorates = [
        "chennai",
        "goa",
        "jamnagar",
        "kochi",
        "kolkata",
        "mumbai",
        "portblair",
        "vishakhapatnam",
        "vts-gandhi-dham",
    ]
    lh_entries: dict[str, str] = {}  # slug_key -> full url
    for d in directorates:
        durl = f"https://www.dgll.nic.in/DGLL-light-house-location/{d}"
        p_d = fetch_file(
            f"in_dgll/directorates/{d}.html",
            durl,
            meta["license"],
            license_tier=meta["license_tier"],
            session=sess,
            allow_html=True,
        )
        html = p_d.read_text(encoding="utf-8", errors="ignore")
        links = sorted(set(re.findall(r'href=["\'](/DGLL-light-house-location/[^"\']+)["\']', html, re.I)))
        for l in links:
            low = l.lower()
            if l.count("/") < 3:
                continue
            if any(x in low for x in ("officer", "staff", "directorate")):
                continue
            slug = re.sub(r"[^a-z0-9_\-]", "_", l.strip("/").replace("/", "__").lower())
            lh_entries[slug] = urljoin("https://www.dgll.nic.in", l)
        time.sleep(0.1)

    html_ok = 0
    pdf_ok = 0
    pdf_missing = 0
    errors: list[str] = []
    station_manifest: list[dict[str, Any]] = []

    def _fetch_one_station(slug: str, url: str) -> dict[str, Any]:
        rec: dict[str, Any] = {"slug": slug, "url": url, "html_path": None, "pdf_path": None, "pdf_url": None, "error": None}
        try:
            p_h = fetch_file(
                f"in_dgll/pages/{slug}.html",
                url,
                meta["license"],
                license_tier=meta["license_tier"],
                allow_html=True,
                timeout=45,
            )
            rec["html_path"] = str(p_h.relative_to(REPO_ROOT))
            h_txt = p_h.read_text(encoding="utf-8", errors="ignore")
            pdfs = sorted(set(re.findall(r'href=["\']([^"\']+\.pdf)["\']', h_txt, re.I)))
            # Prefer Master Ledger PDF attached to the lighthouse page (under /sites/default/files/)
            cand_pdfs = [p for p in pdfs if "/sites/default/files/" in p]
            if cand_pdfs:
                # Choose one mentioning ledger or first non-generic notice pdf
                chosen = next((p for p in cand_pdfs if "ledger" in p.lower() or "master" in p.lower()), cand_pdfs[0])
                purl = urljoin("https://www.dgll.nic.in", chosen)
                rec["pdf_url"] = purl
                try:
                    p_pdf = fetch_file(
                        f"in_dgll/ledgers/{slug}.pdf",
                        purl,
                        meta["license"],
                        license_tier=meta["license_tier"],
                        validate_fn=_validate_pdf,
                        timeout=60,
                        max_file_bytes=12 * 1024 * 1024,
                    )
                    rec["pdf_path"] = str(p_pdf.relative_to(REPO_ROOT))
                except Exception as pexc:
                    rec["pdf_error"] = str(pexc)
        except Exception as exc:
            rec["error"] = str(exc)
        time.sleep(0.08)
        return rec

    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(_fetch_one_station, s, u) for s, u in sorted(lh_entries.items())]
        for f in as_completed(futs):
            rec = f.result()
            station_manifest.append(rec)
            if rec.get("error"):
                errors.append(f"{rec['slug']}: {rec['error']}")
            else:
                html_ok += 1
                if rec.get("pdf_path"):
                    pdf_ok += 1
                else:
                    pdf_missing += 1

    station_manifest.sort(key=lambda r: r["slug"])
    write_json_atomic(
        RAW_DIR / "in_dgll" / "index.json",
        {
            "directorates": directorates,
            "station_count": len(lh_entries),
            "html_ok": html_ok,
            "pdf_ok": pdf_ok,
            "pdf_missing": pdf_missing,
            "errors": errors,
            "stations": station_manifest,
        },
    )
    return {"stations": len(lh_entries), "html_ok": html_ok, "pdf_ok": pdf_ok, "pdf_missing": pdf_missing, "errors": len(errors)}


def fetch_tr_kegm() -> dict[str, Any]:
    meta = LICENSE_REGISTRY["tr_kegm"]
    sess = make_session()
    base = "https://www.kiyiemniyeti.gov.tr/seyir_yardimcilari"

    # Fetch first page to discover pagination bounds for Tarihi Fenerler (page1) and Tüm Fenerler (page3)
    p0 = fetch_file(
        "tr_kegm/list_home.html",
        base,
        meta["license"],
        license_tier=meta["license_tier"],
        session=sess,
        allow_html=True,
    )
    h0 = p0.read_text(encoding="utf-8", errors="ignore")
    max_p1 = max([1] + [int(x) for x in re.findall(r"page1=(\d+)", h0)])
    max_p3 = max([1] + [int(x) for x in re.findall(r"page3=(\d+)", h0)])

    all_detail: dict[int, str] = {}
    tarihi_ids: set[int] = set()

    def _collect_from_html(html: str, is_tarihi_page: bool = False) -> None:
        # Exclude known non-station category/office IDs (615-641, 671 = buoy standards / tower standards / regional offices)
        for m in re.finditer(r'href=["\'](/yer-detay/(\d+)/([^"\']+))["\']', html):
            rel_url, sid_str, slug = m.group(1), m.group(2), m.group(3)
            sid = int(sid_str)
            slug_up = slug.upper()
            if any(
                k in slug_up
                for k in (
                    "MUDURLUGU",
                    "BOLGESI",
                    "BASVURU-FORMLARI",
                    "FENER-KULELERI",
                    "KARDINAL-SAMANDIRA",
                    "LATERAL-KIRMIZI-SAMANDIRA",
                    "LATERAL-YESIL-SAMANDIRA",
                    "ACIL-DURUM-SAMANDIRA",
                    "EMNIYETLI-SU-SAMANDIRA",
                    "OZEL-ISARET-SAMANDIRA",
                    "OZEL-SAMANDIRA",
                    "TECRIT-SAMANDIRA",
                    "TERCIHLI-KANAL",
                    "BAGLAMA-(PALAMAR)-SAMANDIRASI",
                )
            ):
                continue
            all_detail[sid] = urljoin("https://www.kiyiemniyeti.gov.tr", rel_url)
            if is_tarihi_page:
                tarihi_ids.add(sid)

    _collect_from_html(h0)
    # Extract tarihi tab links explicitly from page1=1..max_p1
    for p1 in range(1, max_p1 + 1):
        p_file = fetch_file(
            f"tr_kegm/list_p1_{p1:02d}.html",
            base,
            meta["license"],
            license_tier=meta["license_tier"],
            params={"page1": str(p1)},
            session=sess,
            allow_html=True,
        )
        txt = p_file.read_text(encoding="utf-8", errors="ignore")
        # Tab 1 (Tarihi Fenerler) sits before "Tüm Fenerler" / tab 3
        m_tab1 = re.search(r'id=["\']tab1["\'](.*?)id=["\']tab[23]["\']', txt, re.S | re.I)
        if m_tab1:
            for sid_s in re.findall(r"/yer-detay/(\d+)/", m_tab1.group(1)):
                tarihi_ids.add(int(sid_s))
        _collect_from_html(txt)
        time.sleep(0.08)

    for p3 in range(1, max_p3 + 1):
        p_file = fetch_file(
            f"tr_kegm/list_p3_{p3:02d}.html",
            base,
            meta["license"],
            license_tier=meta["license_tier"],
            params={"page3": str(p3)},
            session=sess,
            allow_html=True,
        )
        _collect_from_html(p_file.read_text(encoding="utf-8", errors="ignore"))
        time.sleep(0.08)

    # Fetch all unique detail pages politely
    fetched = 0
    errors: list[str] = []

    def _dl_one(sid: int, durl: str) -> tuple[int, str | None]:
        try:
            fetch_file(
                f"tr_kegm/detail/yer_{sid:04d}.html",
                durl,
                meta["license"],
                license_tier=meta["license_tier"],
                allow_html=True,
                timeout=45,
            )
            time.sleep(0.06)
            return sid, None
        except Exception as exc:
            return sid, str(exc)

    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(_dl_one, sid, u) for sid, u in sorted(all_detail.items())]
        for f in as_completed(futs):
            sid, err = f.result()
            if err:
                errors.append(f"{sid}: {err}")
            else:
                fetched += 1

    write_json_atomic(
        RAW_DIR / "tr_kegm" / "index.json",
        {
            "max_page1": max_p1,
            "max_page3": max_p3,
            "station_count": len(all_detail),
            "tarihi_ids": sorted(tarihi_ids),
            "fetched": fetched,
            "errors": errors,
            "urls": {str(k): v for k, v in sorted(all_detail.items())},
        },
    )
    return {"max_p3": max_p3, "stations": len(all_detail), "tarihi": len(tarihi_ids), "fetched": fetched, "errors": len(errors)}


SOURCE_RUNNERS = {
    "br_ibge_bc250": fetch_br_ibge_bc250,
    "co_dimar": fetch_co_dimar,
    "ec_inocar": fetch_ec_inocar,
    "ar_shn_wfs": fetch_ar_shn_wfs,
    "uy_sohma": fetch_uy_sohma,
    "ma_equipement": fetch_ma_equipement,
    "kr_khoa": fetch_kr_khoa,
    "tw_motcmpb": fetch_tw_motcmpb,
    "jp_jcg": fetch_jp_jcg,
    "in_dgll": fetch_in_dgll,
    "tr_kegm": fetch_tr_kegm,
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch and SHA-256 cache official regional primary lighthouse sources.")
    parser.add_argument(
        "--sources",
        nargs="+",
        default=["all"],
        help=f"Sources to fetch ('all' or subset of {list(SOURCE_RUNNERS.keys())})",
    )
    args = parser.parse_args()
    selected = list(SOURCE_RUNNERS.keys()) if "all" in args.sources else args.sources

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    summary: dict[str, Any] = {
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "sources": {},
    }
    for src in selected:
        if src not in SOURCE_RUNNERS:
            raise ValueError(f"Unknown source: {src}")
        t0 = time.time()
        print(f"[fetch] Starting {src} ...", flush=True)
        res = SOURCE_RUNNERS[src]()
        dt = round(time.time() - t0, 2)
        used_mb = round(total_regional_bytes() / (1024 * 1024), 2)
        summary["sources"][src] = {"result": res, "elapsed_s": dt, "total_regional_mb": used_mb}
        print(f"[fetch] Done {src} in {dt}s -> {res} (regional disk: {used_mb} MB)", flush=True)

    manifest = collect_raw_hashes()
    write_json_atomic(OUT_DIR / "raw_manifest.json", manifest)
    write_json_atomic(RAW_DIR / "probe_log.json", {"audited_utc": datetime.now(timezone.utc).isoformat(), "verified_blocks": VERIFIED_BLOCKS})
    summary["finished_utc"] = datetime.now(timezone.utc).isoformat()
    summary["raw_file_count"] = len(manifest)
    summary["raw_bytes"] = dir_size_bytes(RAW_DIR)
    summary["total_regional_bytes"] = total_regional_bytes()
    write_json_atomic(RAW_DIR / "fetch_summary.json", summary)
    print(
        f"[fetch] ALL DONE: {len(manifest)} cached files, raw={summary['raw_bytes']/(1024*1024):.2f} MB, total={summary['total_regional_bytes']/(1024*1024):.2f} MB",
        flush=True,
    )


if __name__ == "__main__":
    main()
