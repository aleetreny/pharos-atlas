"""Normalize all downloaded national and historical lighthouse datasets into canonical Parquet outputs.

Outputs (all under data/processed/national/):
  - stations.parquet            : Unified canonical table across all verified national/historical registries
  - lan_panel.parquet           : Full lossless LAN England & Wales (1514-1911) longitudinal table (603 rows)
  - flan_panel.parquet          : Full lossless F-LAN France (1775-1929) longitudinal table (1,139 rows)
  - es_hngis_lighthouses.parquet: Full lossless Spain Historical Lighthouses (197 rows, WGS84)
  - es_hngis_ports.parquet      : Full lossless Spain Historical Ports (246 rows, WGS84)
  - uslhs_fresnel_lenses.parquet: Full lossless USLHS Classical + Operational Fresnel Lenses catalog
  - raw_manifest.json           : SHA-256 + MD5 + byte count + URL + license for every raw file
  - normalization_metrics.json  : Per-source counts, completeness, unit audit, and date-coverage summary

Usage:
    /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python pipeline/national/normalize.py
"""
from __future__ import annotations

import csv
import html
import io
import json
import math
import re
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
from pyproj import Transformer

from common import (
    ALL_COLUMNS,
    OUT_DIR,
    RAW_DIR,
    REPO_ROOT,
    clean_year,
    collect_raw_hashes,
    feet_to_meters,
    file_sha256,
    km_to_nm,
    parse_dms_value,
    read_meta,
    valid_lat_lon,
    write_json_atomic,
)


def _clean_text(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, float) and math.isnan(val):
        return None
    s = html.unescape(str(val))
    s = re.sub(r"[\u200b-\u200f\ufeff\r\n\t]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if not s or s.lower() in ("nan", "none", "null", ".....", "..."):
        return None
    return s


def _to_float(val: Any) -> float | None:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        if isinstance(val, float) and math.isnan(val):
            return None
        return float(val)
    s = _clean_text(val)
    if not s:
        return None
    s = s.replace(",", ".")
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    return float(m.group(0)) if m else None


def _strip_tags(s: str) -> str:
    s = re.sub(r"<br\s*/?>", " | ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return _clean_text(s) or ""


def _raw_provenance(path: Path) -> tuple[str, str]:
    rel = str(path.relative_to(REPO_ROOT))
    m = read_meta(path)
    sha = m["sha256"] if m and "sha256" in m else file_sha256(path)
    return rel, sha


def _row(**kwargs: Any) -> dict[str, Any]:
    out = {c: None for c in ALL_COLUMNS}
    out.update(kwargs)
    return out


class _HTMLTableParser(HTMLParser):
    """DOM-safe HTML table row/cell extractor handling self-closing <td /> and <br />."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._in_tr = False
        self._in_cell = False
        self._curr_row: list[str] = []
        self._curr_cell: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t == "tr":
            self._in_tr = True
            self._curr_row = []
        elif t in ("td", "th") and self._in_tr:
            self._in_cell = True
            self._curr_cell = []
        elif t == "br" and self._in_cell:
            self._curr_cell.append(" | ")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in ("td", "th") and self._in_tr:
            self._curr_row.append("")
        elif t == "br" and self._in_cell:
            self._curr_cell.append(" | ")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("td", "th") and self._in_cell:
            txt = _clean_text("".join(self._curr_cell)) or ""
            self._curr_row.append(txt)
            self._in_cell = False
            self._curr_cell = []
        elif t == "tr" and self._in_tr:
            if self._curr_row:
                self.rows.append(self._curr_row)
            self._in_tr = False
            self._curr_row = []

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._curr_cell.append(data)


def parse_html_tables(html_text: str) -> list[list[str]]:
    p = _HTMLTableParser()
    p.feed(html_text)
    return p.rows


# ---------------------------------------------------------------------------
# 1. LAN — England & Wales Historical Light Aids to Navigation (1514-1911)
# ---------------------------------------------------------------------------
def parse_lan() -> tuple[list[dict[str, Any]], pd.DataFrame]:
    zpath = RAW_DIR / "lan" / "854172_HistoricalLighthouses.zip"
    raw_file, raw_sha = _raw_provenance(zpath)
    lic = "UK Data Service ReShare noncommercial only (SN 854172; DOI 10.5255/UKDA-SN-854172)"
    url = "https://reshare.ukdataservice.ac.uk/854172/"

    with zipfile.ZipFile(zpath) as z:
        xl_bytes = z.read("HistoricalLighthouses_UkData/HistoricalLighthouses/HistoricalLighthouses.xlsx")
    df = pd.read_excel(io.BytesIO(xl_bytes))

    # Verified PRJ: British National Grid (OSGB 1936, EPSG:27700) -> WGS84 (EPSG:4326)
    tf = Transformer.from_crs("EPSG:27700", "EPSG:4326", always_xy=True)
    lons, lats = tf.transform(df["POINT_X"].to_numpy(dtype=float), df["POINT_Y"].to_numpy(dtype=float))
    df["lon"] = [round(float(x), 6) for x in lons]
    df["lat"] = [round(float(y), 6) for y in lats]
    df["focal_height_m"] = [feet_to_meters(h) if pd.notna(h) and float(h) > 0 else None for h in df["Height"]]

    rows: list[dict[str, Any]] = []
    for _, r in df.iterrows():
        lat, lon = valid_lat_lon(r["lat"], r["lon"])
        yb = int(r["YearBuilt"]) if pd.notna(r["YearBuilt"]) and int(r["YearBuilt"]) > 0 else None
        waves = [
            lbl
            for col, lbl in [
                ("LH_MED", "Medieval"),
                ("LH_1693", "1693"),
                ("LH_1753", "1753"),
                ("LH_1831", "1831"),
                ("LH_1851", "1851"),
                ("LH_1911", "1911"),
            ]
            if pd.notna(r[col]) and float(r[col]) > 0
        ]
        rng = None
        for rc in ("REACH_1911", "REACH_1851", "REACH_1831"):
            if pd.notna(r[rc]) and float(r[rc]) > 0:
                rng = float(r[rc])
                break
        h_ft = float(r["Height"]) if pd.notna(r["Height"]) and float(r["Height"]) > 0 else None
        h_m = feet_to_meters(h_ft) if h_ft else None
        name = _clean_text(str(r["Name"]).replace("_", " "))
        status = "active_1911" if (pd.notna(r["LH_1911"]) and float(r["LH_1911"]) > 0) else "historical_extinct_pre_1911"

        rows.append(
            _row(
                source="lan_uk_ew",
                source_id=f"LAN_{int(r['FID'])}",
                name=name,
                lat=lat,
                lon=lon,
                country="GB",
                year_first_construction=yb,
                year_tower_built=None,
                year_fresnel_upgrade=None,
                license=lic,
                url=url,
                date_semantics=(
                    f"year_first_construction=LAN YearBuilt (DataGuide: 'First recorded year of construction'; 0->NULL); "
                    f"active_benchmarks={','.join(waves) if waves else 'none'}"
                ),
                station_type="historical_light_aid",
                status=status,
                national_id=str(int(r["FID"])),
                region="England and Wales",
                focal_height_m=h_m,
                nominal_range_nm=rng,
                raw_units_note="CRS=EPSG:27700->EPSG:4326; Height=feet->m (*0.3048); Reach=nautical miles (Admiralty 1831/1851/1911)",
                raw_file=raw_file,
                raw_sha256=raw_sha,
            )
        )
    return rows, df


# ---------------------------------------------------------------------------
# 2. F-LAN — France Historical Light Aids to Navigation (1775-1929)
# ---------------------------------------------------------------------------
def parse_flan() -> tuple[list[dict[str, Any]], pd.DataFrame]:
    cpath = RAW_DIR / "flan" / "F-LAN_DATASET.csv"
    raw_file, raw_sha = _raw_provenance(cpath)
    lic = "CC-BY-4.0 (Zenodo 4597013 / UKDS SN 854607; DOI 10.5255/UKDA-SN-854607)"
    url = "https://zenodo.org/records/4597013"

    df = pd.read_csv(cpath, encoding="utf-8-sig")
    type_waves = [1775, 1800, 1825, 1837, 1846, 1863, 1872, 1929]
    vis_km_waves = [
        ("MA", "VISIBILITY_MA_KM"),
        (1775, "VISIBILITY_1775_KM"),
        (1800, "VISIBILITY_1800_KM"),
        (1837, "VISIBILITY_1837_KM"),
        (1846, "VISIBILITY_1846_KM"),
        (1863, "VISIBILITY_1863_KM"),
        (1872, "VISIBILITY_1872_KM"),
    ]
    height_cols = [
        "HEIGHT_FROM_HIGH_SEA_LEVEL_M_1929",
        "HEIGHT_FROM_HIGH_SEA_LEVEL_M_1872",
        "HEIGHT_FROM_HIGH_SEA_LEVEL_M_1863",
        "HEIGHT_FROM_HIGH_SEA_LEVEL_M_1846",
        "HEIGHT_FROM_HIGH_SEA_LEVEL_M_1837",
    ]

    earliest_waves: list[str | None] = []
    first_lent_waves: list[int | None] = []
    rows: list[dict[str, Any]] = []
    seen_flan_ids: set[str] = set()

    for _, r in df.iterrows():
        lat, lon = valid_lat_lon(r["LATITUDE"], r["LONGITUDE"])
        active_w: list[str] = []
        if pd.notna(r.get("VISIBILITY_MA_KM")) and float(r["VISIBILITY_MA_KM"]) > 0:
            active_w.append("MA")
        for yr in type_waves:
            tval = _clean_text(r.get(f"TYPE_{yr}"))
            v_km = r.get(f"VISIBILITY_{yr}_KM") if f"VISIBILITY_{yr}_KM" in df.columns else None
            v_50 = r.get(f"VISIBILITY_{yr}_50PC_M") if f"VISIBILITY_{yr}_50PC_M" in df.columns else None
            h_m = r.get(f"HEIGHT_FROM_HIGH_SEA_LEVEL_M_{yr}") if f"HEIGHT_FROM_HIGH_SEA_LEVEL_M_{yr}" in df.columns else None
            if (
                (tval and tval.lower() != "none")
                or (pd.notna(v_km) and float(v_km) > 0)
                or (pd.notna(v_50) and float(v_50) > 0)
                or (pd.notna(h_m) and float(h_m) > 0)
            ):
                active_w.append(str(yr))

        first_lent = None
        last_optic = None
        for yr in type_waves:
            tval = _clean_text(r.get(f"TYPE_{yr}"))
            if tval and tval.lower() != "none":
                last_optic = tval
                if "lentic" in tval.lower() and first_lent is None:
                    first_lent = yr

        earliest = active_w[0] if active_w else None
        earliest_waves.append(earliest)
        first_lent_waves.append(first_lent)

        focal_m = None
        for hc in height_cols:
            v = _to_float(r.get(hc))
            if v is not None and v > 0:
                focal_m = round(v, 2)
                break

        # Historical visibility at different thresholds is not a modern nominal range.
        rng_nm = None
        sid_raw = _clean_text(r["ID_FLAN"]) or f"row_{len(rows)}"
        sid = f"FLAN_{sid_raw}"
        if sid in seen_flan_ids:
            sid = f"{sid}_r{len(rows)}"
        seen_flan_ids.add(sid)
        status = "active_1929" if "1929" in active_w else "historical_pre_1929"

        rows.append(
            _row(
                source="flan_fr",
                source_id=sid,
                name=_clean_text(r["NAME"]) or f"F-LAN {sid_raw}",
                lat=lat,
                lon=lon,
                country="FR",
                year_first_lit=None,
                year_tower_built=None,
                year_fresnel_upgrade=None,
                license=lic,
                url=url,
                date_semantics=(
                    f"Benchmark cross-sections only (no exact calendar year in F-LAN); "
                    f"earliest_benchmark={earliest}; first_lenticular_benchmark={first_lent}; "
                    f"waves={','.join(active_w)}"
                ),
                station_type="historical_light_aid",
                status=status,
                national_id=sid_raw,
                focal_height_m=focal_m,
                nominal_range_nm=rng_nm,
                optic_type=last_optic,
                raw_units_note="CRS=WGS84; HEIGHT_FROM_HIGH_SEA_LEVEL_M_*=m; historical visibility in separate panel, 1929 values quarantined",
                raw_file=raw_file,
                raw_sha256=raw_sha,
            )
        )

    df["earliest_benchmark"] = earliest_waves
    df["first_lenticular_benchmark"] = first_lent_waves
    return rows, df


# ---------------------------------------------------------------------------
# 3. Spain Historical — HNGIS (Esteban-Oliver, Álvarez-Palau & Martí-Henneberg 2024)
# ---------------------------------------------------------------------------
def parse_es_hngis() -> tuple[list[dict[str, Any]], pd.DataFrame, pd.DataFrame]:
    lh_zip = RAW_DIR / "es_hngis" / "HNGIS_Lighthouses.zip"
    pt_zip = RAW_DIR / "es_hngis" / "HNGIS_Ports.zip"
    raw_file, raw_sha = _raw_provenance(lh_zip)
    lic = "CC-BY-SA-4.0 (CORA Dataverse 10.34810/DATA1135; Esteban-Oliver et al. 2024)"
    url = "https://doi.org/10.34810/DATA1135"

    gdf_lh = gpd.read_file(f"zip://{lh_zip}").to_crs("EPSG:4326")
    gdf_lh["lon"] = gdf_lh.geometry.x.round(6)
    gdf_lh["lat"] = gdf_lh.geometry.y.round(6)
    gdf_lh["Nombre_clean"] = gdf_lh["Nombre"].map(_clean_text)

    gdf_pt = gpd.read_file(f"zip://{pt_zip}").to_crs("EPSG:4326")
    gdf_pt["lon"] = gdf_pt.geometry.x.round(6)
    gdf_pt["lat"] = gdf_pt.geometry.y.round(6)
    gdf_pt["Nombre_clean"] = gdf_pt["Nombre"].map(_clean_text)

    rows: list[dict[str, Any]] = []
    for idx, r in gdf_lh.iterrows():
        lat, lon = valid_lat_lon(r["lat"], r["lon"])
        y_open = clean_year(r.get("Apertura"), min_year=1)
        y_close = clean_year(r.get("Cierre"), min_year=1)
        flags = []
        if r.get("DB_FE") == 1:
            flags.append("PuertosDelEstado_ComisionFaros")
        if r.get("DB_CFVP") == 1:
            flags.append("CatalogoPatrimonial")
        if r.get("DB_P1847") == 1:
            flags.append("PlanGeneral1847")
        if r.get("DB_LHFSP") == 1:
            flags.append("AdmiraltyLHFSP")
        sig = _clean_text(r.get("Nombre SIG")) or str(idx)
        rows.append(
            _row(
                source="es_hngis",
                source_id=f"HNGIS_LH_{idx+1:03d}_{sig}",
                name=r["Nombre_clean"],
                lat=lat,
                lon=lon,
                country="ES",
                year_first_lit=y_open,
                year_tower_built=None,
                year_fresnel_upgrade=None,
                license=lic,
                url=url,
                date_semantics=(
                    f"year_first_lit=HNGIS Apertura (opening year, incl. 200 AD Torre de Hércules); "
                    f"closure_year={y_close}; registries={','.join(flags)}"
                ),
                station_type="lighthouse",
                status="decommissioned" if y_close is not None else "active_or_historical",
                national_id=sig,
                optic_type="PlanGeneral1847_FresnelProgram" if r.get("DB_P1847") == 1 else None,
                raw_units_note="CRS=EPSG:3034 (ETRS89 LCC Europe)->EPSG:4326; no height/range columns in HNGIS",
                raw_file=raw_file,
                raw_sha256=raw_sha,
            )
        )

    lh_df = pd.DataFrame(gdf_lh.drop(columns=["geometry"]))
    pt_df = pd.DataFrame(gdf_pt.drop(columns=["geometry"]))
    return rows, lh_df, pt_df


# ---------------------------------------------------------------------------
# 4. Spain Official Modern — IHM WFS (Libro de Faros y Señales de Niebla)
# ---------------------------------------------------------------------------
def parse_es_ihm() -> list[dict[str, Any]]:
    pages = sorted((RAW_DIR / "es_ihm" / "luces").glob("page_*.xml"))
    lic = "Non-commercial research with attribution: © Instituto Hidrográfico de la Marina (IHM)"
    url = "https://ideihm.covam.es/wfs/lucesIHM"

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for p in pages:
        raw_file, raw_sha = _raw_provenance(p)
        root = ET.fromstring(p.read_bytes())
        for mem in root.iter():
            if not mem.tag.endswith("}LUCES"):
                continue
            rec: dict[str, str] = {}
            pos_txt = None
            for c in mem:
                tag = c.tag.split("}")[-1]
                if tag == "mygeom":
                    for sub in c.iter():
                        if sub.tag.endswith("}pos") and sub.text:
                            pos_txt = sub.text.strip()
                elif tag != "boundedBy":
                    rec[tag] = (c.text or "").strip()

            numnac = rec.get("numnac") or mem.attrib.get("{http://www.opengis.net/gml/3.2}id", "")
            if not numnac or numnac in seen:
                continue
            seen.add(numnac)

            lat = parse_dms_value(rec.get("latitud"))
            lon = parse_dms_value(rec.get("longitud"))
            if (lat is None or lon is None) and pos_txt:
                parts = pos_txt.split()
                if len(parts) >= 2:
                    lon, lat = float(parts[0]), float(parts[1])
            lat, lon = valid_lat_lon(lat, lon)

            name_parts = [rec.get(k) for k in ("c1", "c2", "c3", "c4", "nomgeo") if rec.get(k)]
            name = _clean_text(" — ".join(name_parts)) or f"IHM {numnac}"
            elev = _to_float(rec.get("elevacion"))
            alt = _to_float(rec.get("altura"))
            alc = _to_float(rec.get("alcance"))
            soporte = _clean_text(rec.get("soporte"))
            nota = _clean_text(rec.get("nota"))
            niebla = _clean_text(rec.get("niebla"))
            desc = " | ".join(x for x in (soporte, f"Niebla: {niebla}" if niebla else None, nota) if x) or None

            low_all = f"{name} {soporte or ''}".lower()
            if "boya" in low_all:
                stype = "buoy"
            elif "faro" in low_all or (alc is not None and alc >= 12.0) or (alt is not None and alt >= 10.0):
                stype = "lighthouse_or_major_light"
            else:
                stype = "light_aid"

            rows.append(
                _row(
                    source="es_ihm",
                    source_id=f"IHM_{numnac}",
                    name=name,
                    lat=lat,
                    lon=lon,
                    country="ES",
                    year_first_lit=None,
                    year_tower_built=None,
                    year_fresnel_upgrade=None,
                    license=lic,
                    url=url,
                    date_semantics="Active hydrographic list of lights (no historical construction/first-lit dates)",
                    station_type=stype,
                    status="active",
                    adm_id=_clean_text(rec.get("numint")),
                    national_id=numnac,
                    focal_height_m=elev,
                    tower_height_m=alt,
                    nominal_range_nm=alc,
                    light_characteristic=_clean_text(rec.get("aparpe")),
                    structure_desc=desc,
                    raw_units_note="CRS=EPSG:4326 (pos=lon lat cross-checked with latitud/longitud DM); elevacion=m; altura=m; alcance=NM",
                    raw_file=raw_file,
                    raw_sha256=raw_sha,
                )
            )
    return rows


# ---------------------------------------------------------------------------
# 5. France Base Mérimée (POP Monuments Historiques)
# ---------------------------------------------------------------------------
FR_DOM_ISO2 = {
    "971": "GP",
    "972": "MQ",
    "973": "GF",
    "974": "RE",
    "975": "PM",
    "976": "YT",
    "977": "BL",
    "978": "MF",
}


def parse_fr_merimee() -> list[dict[str, Any]]:
    cpath = RAW_DIR / "fr_merimee" / "merimee.csv"
    raw_file, raw_sha = _raw_provenance(cpath)
    lic = "Licence Ouverte 2.0 (Etalab / Ministère de la Culture POP Mérimée)"

    rows: list[dict[str, Any]] = []
    with cpath.open("r", encoding="utf-8-sig", errors="replace", newline="") as f:
        reader = csv.DictReader(f, delimiter="|")
        for r in reader:
            denom = (r.get("Denomination_de_l_edifice") or "").lower()
            titre = (r.get("Titre_editorial_de_la_notice") or "").lower()
            is_phare = bool(re.search(r"\bphare\b", denom)) or bool(
                re.search(r"\b(?:phare|feu de|tour-phare|ancien phare)\b", titre)
            )
            if not is_phare:
                continue
            if "saint-phare" in titre or "sainte-phare" in titre:
                continue

            ref = _clean_text(r.get("Reference"))
            if not ref:
                continue
            lat, lon = None, None
            coord = _clean_text(r.get("coordonnees_au_format_WGS84"))
            if coord and "," in coord:
                p0, p1 = coord.split(",", 1)
                lat, lon = valid_lat_lon(p0, p1)

            dept = (_clean_text(r.get("Departement_format_numerique")) or "").strip()
            iso2 = FR_DOM_ISO2.get(dept, "FR")

            datation = _clean_text(r.get("Datation_de_l_edifice"))
            siecle = _clean_text(r.get("Siecle_de_la_campagne_principale_de_construction"))
            y_built = None
            if datation:
                yrs = [int(y) for y in re.findall(r"\b(1\d{3}|20[0-2]\d)\b", datation)]
                if yrs:
                    y_built = min(yrs)

            name = _clean_text(r.get("Titre_editorial_de_la_notice")) or _clean_text(r.get("Commune_forme_editoriale")) or ref
            mat = _clean_text(r.get("Materiaux_du_gros_oeuvre"))
            aut = _clean_text(r.get("Auteur_de_l_edifice"))
            prot = _clean_text(r.get("Date_et_typologie_de_la_protection"))
            desc = " | ".join(x for x in (mat and f"Matériaux: {mat}", aut and f"Auteur: {aut}", prot and f"Protection: {prot}") if x) or None

            rows.append(
                _row(
                    source="fr_merimee",
                    source_id=f"MERIMEE_{ref}",
                    name=name,
                    lat=lat,
                    lon=lon,
                    country=iso2,
                    year_first_lit=None,
                    year_tower_built=y_built,
                    year_fresnel_upgrade=None,
                    license=lic,
                    url=f"https://pop.culture.gouv.fr/notice/merimee/{ref}",
                    date_semantics=(
                        f"year_tower_built=earliest exact year in Merimee Datation_de_l_edifice (NULL if century-only); "
                        f"raw_datation={datation}; siecle={siecle}; protection={prot}"
                    ),
                    station_type="heritage_lighthouse",
                    status="protected_monument",
                    national_id=ref,
                    region=_clean_text(r.get("Region")) or _clean_text(r.get("Departement_en_lettres")),
                    structure_desc=desc,
                    raw_units_note="CRS=WGS84 (coordonnees_au_format_WGS84=lat,lon); no height/range columns",
                    raw_file=raw_file,
                    raw_sha256=raw_sha,
                )
            )
    return rows


# ---------------------------------------------------------------------------
# 6. US National Park Service — NRHP Historic Lighthouses
# ---------------------------------------------------------------------------
US_TERRITORY_ISO2 = {
    "PUERTO RICO": "PR",
    "PR": "PR",
    "VIRGIN ISLANDS": "VI",
    "U.S. VIRGIN ISLANDS": "VI",
    "VI": "VI",
    "GUAM": "GU",
    "GU": "GU",
    "AMERICAN SAMOA": "AS",
    "AS": "AS",
    "NORTHERN MARIANA ISLANDS": "MP",
    "N. MARIANA ISLANDS": "MP",
    "MP": "MP",
    "FEDERATED STATES OF MICRONESIA": "FM",
    "FM": "FM",
    "PALAU": "PW",
    "PW": "PW",
    "MARSHALL ISLANDS": "MH",
    "MH": "MH",
}

_NPS_POSITIVE = re.compile(
    r"\b(?:lighthouse|light\s+station|lightship|light\s+vessel|"
    r"range\s+light|breakwater\s+light|harbor\s+light|pierhead\s+light|"
    r"point\s+light|island\s+light|shoal\s+light|reef\s+light|head\s+light|"
    r"cape\s+light|channel\s+light|entrance\s+light|pass\s+light|crib\s+light|"
    r"front\s+light|rear\s+light|outer\s+light|inner\s+light|bar\s+light|"
    r"bluff\s+light|neck\s+light|rock\s+light|spit\s+light|ledge\s+light|"
    r"beacon\s+light|fog\s+signal|light\s+tower|river\s+light|bay\s+light|"
    r"lake\s+light|sound\s+light|port\s+light|cove\s+light|key\s+light)\b|"
    r"\blight\s*(?:\(|$|-|no\.)",
    re.I,
)
_NPS_NEGATIVE = re.compile(
    r"\b(?:electric\s+light|gas\s+light|light\s+and\s+power|light\s*&\s*power|"
    r"water\s+and\s+light|light\s+plant|light\s+company|street\s*light|"
    r"light\s+infantry|light\s+artillery|light\s+guard|light\s+rail|light\s+horse|"
    r"lightning|delight|twilight|sunlight|starlight|moonlight|daylight|enlight|"
    r"highlight|spotlight|headlight|lamplight|flight|blight|plight|slight|"
    r"lightner|lightfoot|lightsey|lightburn|lightcap|lighthall|lighthouse\s+church|"
    r"lighthouse\s+baptist|lighthouse\s+cafe|lighthouse\s+inn|gas\s+and\s+electric|"
    r"power\s+and\s+light|traction\s+and\s+light|heating\s+and\s+light|municipal\s+light|"
    r"our\s+lady\s+of\s+light|lady\s+of\s+light|reredos|cathedral|chapel)\b",
    re.I,
)


def parse_us_nps_nrhp() -> list[dict[str, Any]]:
    pages = sorted((RAW_DIR / "us_nps_nrhp" / "points").glob("page_*.json"))
    lic = "Public Domain (U.S. National Park Service NRHP)"

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for p in pages:
        raw_file, raw_sha = _raw_provenance(p)
        data = json.loads(p.read_text(encoding="utf-8"))
        for feat in data.get("features", []):
            att = feat.get("attributes") or {}
            geom = feat.get("geometry") or {}
            name = _clean_text(att.get("RESNAME"))
            if not name:
                continue
            if _NPS_NEGATIVE.search(name) or not _NPS_POSITIVE.search(name):
                continue
            # Exclude bare "Light House" private residence in inland Texas (NRHP_11000131)
            if name.lower() == "light house" and (att.get("State") or "").upper() == "TEXAS":
                continue

            ref = _clean_text(att.get("NRIS_Refnum")) or str(att.get("OBJECTID"))
            if ref in seen:
                continue
            seen.add(ref)

            lat, lon = valid_lat_lon(geom.get("y"), geom.get("x"))
            state = (_clean_text(att.get("State")) or "").upper()
            iso2 = US_TERRITORY_ISO2.get(state, "US")
            cert = _clean_text(att.get("CertDate"))
            extant = _clean_text(att.get("IS_EXTANT"))
            is_nhl = _clean_text(att.get("Is_NHL"))
            nara = _clean_text(att.get("NARA_URL")) or "https://mapservices.nps.gov/arcgis/rest/services/cultural_resources/nrhp_locations/MapServer/0"

            rows.append(
                _row(
                    source="us_nps_nrhp",
                    source_id=f"NRHP_{ref}",
                    name=name,
                    lat=lat,
                    lon=lon,
                    country=iso2,
                    year_first_lit=None,
                    year_tower_built=None,
                    year_fresnel_upgrade=None,
                    license=lic,
                    url=nara,
                    date_semantics=f"NRHP listing metadata only (CertDate={cert}; construction/first-lit years not in NRHP points layer)",
                    station_type="lightship" if "lightship" in name.lower() else "historic_lighthouse",
                    status=f"nrhp_extant_{extant}" if extant else "nrhp_listed",
                    national_id=ref,
                    region=_clean_text(att.get("State")),
                    structure_desc=f"ResType={att.get('ResType')}; Is_NHL={is_nhl}; County={att.get('County')}",
                    raw_units_note="CRS=EPSG:4326 (outSR=4326); no height/range columns",
                    raw_file=raw_file,
                    raw_sha256=raw_sha,
                )
            )
    return rows


# ---------------------------------------------------------------------------
# 7. USLHS Classical & Operational Fresnel Lens Inventories
# ---------------------------------------------------------------------------
def _parse_uslhs_table(path: Path, is_operational: bool) -> list[dict[str, Any]]:
    raw_file, raw_sha = _raw_provenance(path)
    h = path.read_text(encoding="utf-8", errors="replace")
    rows_html = parse_html_tables(h)
    records: list[dict[str, Any]] = []
    for idx, cells in enumerate(rows_html):
        if len(cells) < 20:
            continue
        if cells[0].lower() in ("lens", "order", "") and cells[3].lower() in ("assigned", "light station", ""):
            continue
        if cells[0].startswith("Classical Fresnel") or cells[0].startswith("Operational Fresnel"):
            continue
        order = _clean_text(cells[0])
        station = _clean_text(cells[3])
        if not order and not station:
            continue
        fdb = _clean_text(cells[40]) if len(cells) > 40 else None
        records.append(
            {
                "is_operational": is_operational,
                "row_idx": idx,
                "fdb_number": fdb,
                "lens_order": order,
                "lens_char": _clean_text(cells[1]),
                "verified": _clean_text(cells[2]),
                "assigned_light_station": station,
                "adm_or_ll_number": _clean_text(cells[4]),
                "lat_raw": _clean_text(cells[5]),
                "lon_raw": _clean_text(cells[6]),
                "orig_area": _clean_text(cells[7]),
                "orig_country": _clean_text(cells[8]),
                "curr_town": _clean_text(cells[9]),
                "curr_area": _clean_text(cells[10]),
                "curr_country": _clean_text(cells[11]),
                "current_location_name": _clean_text(cells[12]),
                "current_address": _clean_text(cells[13]),
                "use_code": _clean_text(cells[14]),
                "manufacturer": _clean_text(cells[15]),
                "mfg_no": _clean_text(cells[16]),
                "year_made_raw": _clean_text(cells[17]),
                "lens_style": _clean_text(cells[18]),
                "focal_length_raw": _clean_text(cells[19]),
                "remarks": _clean_text(cells[36]) if len(cells) > 36 else None,
                "raw_file": raw_file,
                "raw_sha256": raw_sha,
            }
        )
    return records


def parse_us_uslhs_lenses() -> tuple[list[dict[str, Any]], pd.DataFrame]:
    cl_path = RAW_DIR / "us_uslhs_lenses" / "classical_lenses.html"
    op_path = RAW_DIR / "us_uslhs_lenses" / "operational_lenses.html"
    lic = "Copyright © United States Lighthouse Society (non-profit 501c3; verify terms before redistribution)"

    cl_recs = _parse_uslhs_table(cl_path, is_operational=False)
    op_recs = _parse_uslhs_table(op_path, is_operational=True)
    op_fdbs = {r["fdb_number"] for r in op_recs if r["fdb_number"]}
    all_lenses: list[dict[str, Any]] = []
    seen_fdb: set[str] = set()
    for r in cl_recs:
        if r["fdb_number"] in op_fdbs:
            r["is_operational"] = True
        if r["fdb_number"]:
            seen_fdb.add(r["fdb_number"])
        all_lenses.append(r)
    for r in op_recs:
        if not r["fdb_number"] or r["fdb_number"] not in seen_fdb:
            all_lenses.append(r)

    lens_df = pd.DataFrame(all_lenses)
    ctry_map = {"US": "US", "AU": "AU", "UK": "GB", "NF": "CA", "CU": "CU", "CA": "CA"}

    rows: list[dict[str, Any]] = []
    seen_sids: set[str] = set()
    for idx, r in enumerate(all_lenses):
        st = r["assigned_light_station"]
        if not st or st.lower().startswith(("unknown", "replica", "persian gulf")):
            continue
        orig_c = (r["orig_country"] or "").upper()
        orig_area = (r["orig_area"] or "").upper()
        iso2 = ctry_map.get(orig_c)
        if iso2 == "US" and orig_area in ("PR", "VI", "GU", "AS", "MP"):
            iso2 = orig_area

        lat = lon = None
        if r["lat_raw"] and r["lon_raw"] and iso2 in ("US", "PR", "VI", "CU", "CA"):
            la = parse_dms_value(r["lat_raw"] + " N")
            lo = parse_dms_value(r["lon_raw"] + " W")
            lat, lon = valid_lat_lon(la, lo)

        y_made = clean_year(r["year_made_raw"], min_year=1820, max_year=1980)
        base_sid = r["fdb_number"] or f"ROW_{idx:04d}"
        sid = f"USLHS_{base_sid}"
        if sid in seen_sids:
            sid = f"{sid}_{idx}"
        seen_sids.add(sid)

        adm = None
        if r["adm_or_ll_number"] and r["adm_or_ll_number"].lower() != "none":
            m_adm = re.match(r"([A-Z]-?\d+(?:\.\d+)?)", r["adm_or_ll_number"])
            adm = m_adm.group(1).replace("-", "") if m_adm else r["adm_or_ll_number"]

        optic_parts = [
            f"Order {r['lens_order']}" if r["lens_order"] else None,
            r["manufacturer"],
            r["focal_length_raw"],
            f"Style={r['lens_style']}" if r["lens_style"] else None,
        ]
        rows.append(
            _row(
                source="us_uslhs_lenses",
                source_id=sid,
                name=st,
                lat=lat,
                lon=lon,
                country=iso2,
                year_first_lit=None,
                year_tower_built=None,
                year_lens_made=y_made,
                license=lic,
                url="https://uslhs.org/resources/lighthouse-technology/fresnel-lenses/classical-lenses",
                date_semantics=(
                    "year_lens_made=USLHS Fresnel lens Year Made (manufacture year; actual lighthouse "
                    "installation unknown)"
                ),
                station_type="fresnel_lens_station",
                status="operational_fresnel" if r["is_operational"] else f"museum_or_relocated_{r['use_code'] or 'unknown'}",
                adm_id=adm,
                national_id=r["fdb_number"],
                region=r["orig_area"],
                light_characteristic=r["lens_char"],
                fresnel_order=r["lens_order"],
                optic_type=" | ".join(x for x in optic_parts if x) or None,
                structure_desc=f"Current location: {r['current_location_name'] or 'N/A'} ({r['curr_town'] or ''}, {r['curr_area'] or ''})",
                raw_units_note="USLHS DM coords (unsigned -> +N/-W verified for US/PR/CU); Focal length in mm",
                raw_file=r["raw_file"],
                raw_sha256=r["raw_sha256"],
            )
        )
    return rows, lens_df


# ---------------------------------------------------------------------------
# 8. Ireland — Commissioners of Irish Lights (All-Island Authority: IE + NI/GB)
# ---------------------------------------------------------------------------
_CIL_NI_KEYWORDS = (
    "rathlin", "maidens", "mew island", "black head", "st john", "st. john",
    "haulbowline rock", "carlingford", "strangford", "belfast", "larne", "donaghadee",
    "bangor", "portrush", "portstewart", "kilkeel", "ardglass", "newcastle",
    "cranfield", "hellyhunter", "south rock", "skulmartin", "north rock", "rue point",
    "altacarry", "east light", "west light", "lough foyle", "magilligan", "foyle",
)


def parse_ie_irishlights() -> list[dict[str, Any]]:
    pages = sorted((RAW_DIR / "ie_irishlights" / "aton").glob("page_*.json"))
    lic = "CC-BY-4.0 (Commissioners of Irish Lights)"

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for p in pages:
        raw_file, raw_sha = _raw_provenance(p)
        for feat in json.loads(p.read_text(encoding="utf-8")).get("features", []):
            att = feat.get("attributes") or {}
            geom = feat.get("geometry") or {}
            oid = str(att.get("OBJECTID"))
            if oid in seen:
                continue
            seen.add(oid)
            name = _clean_text(att.get("AtonName")) or f"CIL_{oid}"
            lat, lon = valid_lat_lon(att.get("lat") or geom.get("y"), att.get("long") or geom.get("x"))
            atype = _clean_text(att.get("AtonTypeName")) or "AtoN"
            low = name.lower()
            iso2 = "GB" if (any(k in low for k in _CIL_NI_KEYWORDS) and lat is not None and lat >= 54.0 and lon is not None and lon >= -7.3) else "IE"
            rows.append(
                _row(
                    source="ie_irishlights",
                    source_id=f"CIL_{oid}",
                    name=name,
                    lat=lat,
                    lon=lon,
                    country=iso2,
                    year_first_lit=None,
                    year_tower_built=None,
                    year_fresnel_upgrade=None,
                    license=lic,
                    url=_clean_text(att.get("Link")) or "https://data.gov.ie/dataset/commissioners-of-irish-lights-aids-to-navigation",
                    date_semantics="Active operational AtoN registry (no historical dates)",
                    station_type=atype.lower().replace(" ", "_"),
                    status="active",
                    national_id=oid,
                    region="Northern Ireland (CIL)" if iso2 == "GB" else "Republic of Ireland (CIL)",
                    raw_units_note="CRS=EPSG:4326 (WGS84); no height/range columns in ArcGIS layer",
                    raw_file=raw_file,
                    raw_sha256=raw_sha,
                )
            )
    return rows


# ---------------------------------------------------------------------------
# 9. UK Scotland / NLB — Historic Environment Scotland Listed Buildings
# ---------------------------------------------------------------------------
_HES_NEG = re.compile(r"\b(?:lighthouse\s+(?:lane|road|street|cottage|cottages|terrace|place|court|walk|way|inn|hotel|bar|pub))\b", re.I)
_HES_ANCILLARY = re.compile(r"^(?:jetty|pier|store|cottage|cottages|keeper|keepers|dwelling|houses?|wall|gate|slipway|fog\s+signal|sundial|boathouse|depot)\b", re.I)


def parse_uk_hes_scotland() -> list[dict[str, Any]]:
    zpath = RAW_DIR / "uk_hes_scotland" / "lb_scotland.zip"
    raw_file, raw_sha = _raw_provenance(zpath)
    lic = "OGL-UK-3.0 (Historic Environment Scotland Listed Buildings)"

    gdf = gpd.read_file(f"zip://{zpath}", layer="Listed_Buildings")
    mask = gdf["ENT_TITLE"].fillna("").str.contains(r"\blighthouse\b|\blight station\b", case=False, regex=True)
    sub = gdf[mask].copy()
    sub["geometry"] = sub.geometry.centroid
    sub = sub.to_crs("EPSG:4326")

    rows: list[dict[str, Any]] = []
    seen_hes: set[str] = set()
    for idx, r in sub.iterrows():
        title = _clean_text(r.get("ENT_TITLE"))
        if not title:
            continue
        if _HES_NEG.search(title) and not re.search(r"lighthouse\s*(?:and|,|\(|$)|lighthouse\s+tower", title, re.I):
            continue
        des_ref = _clean_text(r.get("DES_REF")) or _clean_text(r.get("ENT_REF")) or str(idx)
        ent_ref = _clean_text(r.get("ENT_REF")) or str(idx)
        ent_seq = _clean_text(r.get("ENT_SEQ")) or "0"
        sid = f"HES_{des_ref}_{ent_ref}_{ent_seq}"
        if sid in seen_hes:
            sid = f"{sid}_{idx}"
        seen_hes.add(sid)
        lat, lon = valid_lat_lon(r.geometry.y, r.geometry.x)
        desig = _clean_text(r.get("DESIGNATED"))
        stype = "lighthouse_ancillary_structure" if _HES_ANCILLARY.search(title) else "listed_lighthouse_scotland"
        rows.append(
            _row(
                source="uk_hes_scotland",
                source_id=sid,
                name=title,
                lat=lat,
                lon=lon,
                country="GB",
                year_first_lit=None,
                year_tower_built=None,
                year_fresnel_upgrade=None,
                license=lic,
                url=_clean_text(r.get("LINK")) or "https://portal.historicenvironment.scot/",
                date_semantics=f"Statutory listing date only (DESIGNATED={desig}; build/first-lit year not in HES shapefile)",
                station_type=stype,
                status=f"listed_category_{_clean_text(r.get('CATEGORY')) or 'unknown'}",
                national_id=des_ref,
                region=_clean_text(r.get("LOCAL_AUTH")) or "Scotland",
                structure_desc=f"Category={r.get('CATEGORY')}; Parish={r.get('PARBUR')}",
                raw_units_note="CRS=EPSG:27700 (OSGB36 centroid)->EPSG:4326; no height/range columns",
                raw_file=raw_file,
                raw_sha256=raw_sha,
            )
        )
    return rows


# ---------------------------------------------------------------------------
# 10. Canada Parks Canada — Federal Heritage Lighthouses (2026)
# ---------------------------------------------------------------------------
def parse_ca_parks_heritage() -> list[dict[str, Any]]:
    cpath = RAW_DIR / "ca_parks_heritage" / "federal_heritage_designations_2026.csv"
    raw_file, raw_sha = _raw_provenance(cpath)
    lic = "Open Government Licence - Canada (Parks Canada Federal Heritage Designations)"
    url = "https://open.canada.ca/data/en/dataset/49d5ba7d-d860-40d9-9183-892979e4acbe"

    df = pd.read_csv(cpath, encoding="cp1252")
    mask = (df["Designation type"].fillna("") == "Heritage Lighthouse of Canada") | (
        df["Designation name"].fillna("").str.contains(r"\blighthouse\b|\blight\s+station\b", case=False, regex=True)
    )
    sub = df[mask]

    rows: list[dict[str, Any]] = []
    for _, r in sub.iterrows():
        did = _clean_text(r.get("Directory of Federal Heritage Designations Identifier"))
        hl_num = _clean_text(r.get("Heritage Lighthouse Number"))
        name = _clean_text(r.get("Designation name"))
        if not name:
            continue
        c_start = _clean_text(r.get("Construction start date"))
        c_end = _clean_text(r.get("Construction end date"))
        y_built = clean_year(c_end) or clean_year(c_start)
        desig_date = _clean_text(r.get("Designation date"))

        rows.append(
            _row(
                source="ca_parks_heritage",
                source_id=f"CA_FHD_{did or hl_num}",
                name=name,
                lat=None,
                lon=None,
                country="CA",
                year_first_lit=None,
                year_tower_built=y_built,
                year_fresnel_upgrade=None,
                license=lic,
                url=url,
                date_semantics=(
                    f"year_tower_built=Parks Canada Construction end/start date ({c_start}..{c_end}); "
                    f"Designation date={desig_date}; may reflect rebuilt tower rather than first lighting"
                ),
                station_type="heritage_lighthouse",
                status=_clean_text(r.get("Designation type")),
                national_id=hl_num or did,
                region=_clean_text(r.get("Province or territory")),
                structure_desc=_clean_text(r.get("Local area")),
                raw_units_note="No lat/lon or height columns in Parks Canada FHD CSV (coordinates intentionally NULL)",
                raw_file=raw_file,
                raw_sha256=raw_sha,
            )
        )
    return rows


# ---------------------------------------------------------------------------
# 11. Canada CCG NOTMAR — List of Lights, Buoys and Fog Signals (All 5 volumes)
# ---------------------------------------------------------------------------
_NOTMAR_COORD_RE = re.compile(
    r"(\d{2}\s+\d{2}\s+\d{2}(?:\.\d+)?)\s*(?:\|\s*|\s+)(\d{2,3}\s+\d{2}\s+\d{2}(?:\.\d+)?)"
)


def parse_ca_ccg_notmar() -> list[dict[str, Any]]:
    sec_dir = RAW_DIR / "ca_ccg_notmar" / "sections"
    lic = "Open Government Licence - Canada (Canadian Coast Guard List of Lights)"

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for p in sorted(sec_dir.glob("*.php")):
        raw_file, raw_sha = _raw_provenance(p)
        vol = p.name.split("__")[0]
        sec_name = p.name.split("__", 1)[1]
        sec_url = f"https://www.notmar.gc.ca/publications/list-lights/{vol}/{sec_name}"
        text = p.read_text(encoding="utf-8", errors="replace")

        for tds in parse_html_tables(text):
            if len(tds) < 8:
                continue
            c0 = tds[0]
            if not re.match(r"^\d", c0):
                continue
            parts0 = re.split(r"\s*\|\s*|\s+", c0)
            ll_no = parts0[0]
            adm = None
            for tok in parts0[1:]:
                if re.match(r"^[A-Z]\d{3,}", tok):
                    adm = tok
                    break

            uid = f"{vol}_{ll_no}"
            if uid in seen:
                continue

            # Find cell containing coordinates (handles optional RACON icon column cleanly!)
            coord_idx = None
            lat = lon = None
            for i in range(1, min(len(tds), 6)):
                m = _NOTMAR_COORD_RE.search(tds[i])
                if m:
                    coord_idx = i
                    lat = parse_dms_value(m.group(1) + " N")
                    lon = parse_dms_value(m.group(2) + " W")
                    lat, lon = valid_lat_lon(lat, lon)
                    break
            if coord_idx is None:
                continue

            name = _clean_text(" ".join(x for x in tds[1:coord_idx] if x))
            if not name:
                continue
            seen.add(uid)

            tail = tds[coord_idx + 1 :]
            if len(tail) >= 7:
                char = _clean_text(" ".join(x for x in tail[0:3] if x and x != "....."))
                focal_m = _to_float(tail[3])
                rng_nm = _to_float(tail[4])
                desc_cell = _clean_text(tail[5])
                remarks = _clean_text(" | ".join(x for x in tail[6:] if x))
            elif len(tail) >= 5:
                char = _clean_text(tail[0])
                focal_m = _to_float(tail[1])
                rng_nm = _to_float(tail[2])
                desc_cell = _clean_text(tail[3])
                remarks = _clean_text(" | ".join(x for x in tail[4:] if x))
            else:
                char = focal_m = rng_nm = desc_cell = remarks = None

            tower_m = None
            if desc_cell:
                mh = re.search(r"(?:\|\s*|\s)(\d{1,3}(?:\.\d+)?)\s*$", desc_cell)
                if mh:
                    val = float(mh.group(1))
                    if 0.5 <= val <= 150.0:
                        tower_m = val

            low = f"{name} {desc_cell or ''}".lower()
            if "buoy" in low or "spar" in low:
                stype = "buoy"
            elif "range" in low:
                stype = "range_light"
            elif "lighthouse" in low or "tower" in low or (rng_nm is not None and rng_nm >= 12.0):
                stype = "lighthouse_or_tower"
            else:
                stype = "fixed_light_aid"

            full_desc = " | ".join(x for x in (desc_cell, remarks) if x) or None
            rows.append(
                _row(
                    source="ca_ccg_notmar",
                    source_id=f"CCG_{uid}",
                    name=name,
                    lat=lat,
                    lon=lon,
                    country="CA",
                    year_first_lit=None,
                    year_tower_built=None,
                    year_fresnel_upgrade=None,
                    license=lic,
                    url=sec_url,
                    date_semantics="Active operational CCG List of Lights (no historical dates)",
                    station_type=stype,
                    status="active",
                    adm_id=adm,
                    national_id=f"{vol.upper()}-{ll_no}",
                    region=vol,
                    focal_height_m=focal_m if (focal_m is not None and 0 < focal_m < 500) else None,
                    tower_height_m=tower_m,
                    nominal_range_nm=rng_nm if (rng_nm is not None and 0 < rng_nm < 60) else None,
                    light_characteristic=char,
                    structure_desc=full_desc,
                    raw_units_note="CRS=NAD83/WGS84 (DMS N/W); Focal Height=m; Structure Height=m; Nominal Range=NM",
                    raw_file=raw_file,
                    raw_sha256=raw_sha,
                )
            )
    return rows


# ---------------------------------------------------------------------------
# 12. Australia — AMSA Aids to Navigation (via CSIRO/BECRC WFS)
# ---------------------------------------------------------------------------
def parse_au_amsa() -> list[dict[str, Any]]:
    pages = sorted((RAW_DIR / "au_amsa" / "aton").glob("page_*.json"))
    lic = "CC-BY-4.0 (AMSA Aids to Navigation via CSIRO/BECRC WFS)"
    url = "https://www.cmar.csiro.au/geoserver/becrc/wfs"

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for p in pages:
        raw_file, raw_sha = _raw_provenance(p)
        for feat in json.loads(p.read_text(encoding="utf-8")).get("features", []):
            pr = feat.get("properties") or {}
            geom = feat.get("geometry") or {}
            coords = geom.get("coordinates") or [None, None]
            loc_id = _clean_text(pr.get("location")) or str(pr.get("objectid"))
            if loc_id in seen:
                continue
            seen.add(loc_id)
            lat, lon = valid_lat_lon(
                pr.get("latdec") if pr.get("latdec") is not None else coords[1],
                pr.get("longdec") if pr.get("longdec") is not None else coords[0],
            )
            name = _clean_text(pr.get("descriptio")) or loc_id
            rows.append(
                _row(
                    source="au_amsa",
                    source_id=f"AMSA_{loc_id}",
                    name=name,
                    lat=lat,
                    lon=lon,
                    country="AU",
                    year_first_lit=None,
                    year_tower_built=None,
                    year_fresnel_upgrade=None,
                    license=lic,
                    url=url,
                    date_semantics="Active Commonwealth AMSA AtoN network (no historical dates in WFS layer)",
                    station_type="commonwealth_aton",
                    status="active",
                    national_id=loc_id,
                    region=_clean_text(pr.get("state")),
                    raw_units_note=f"CRS={pr.get('datum') or 'WGS84'} (latdec/longdec); no height/range columns in WFS",
                    raw_file=raw_file,
                    raw_sha256=raw_sha,
                )
            )
    return rows


# ---------------------------------------------------------------------------
# 13. Norway — Kystverket Navigasjonsinstallasjoner (Lys)
# ---------------------------------------------------------------------------
def parse_no_kystverket() -> list[dict[str, Any]]:
    pages = sorted((RAW_DIR / "no_kystverket" / "lys").glob("page_*.json"))
    lic = "NLOD-2.0 (Kystverket Navigasjonsinstallasjoner - Lys)"
    url = "https://maps.kystverket.cloudgis.no/enterprise/rest/services/PROD/nfs_sistop_ekstern_prod/MapServer/3"

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for p in pages:
        raw_file, raw_sha = _raw_provenance(p)
        for feat in json.loads(p.read_text(encoding="utf-8")).get("features", []):
            a = feat.get("attributes") or {}
            g = feat.get("geometry") or {}
            oid = str(a.get("objectid"))
            sj_nr = _clean_text(a.get("sjomerke_nr"))
            uid = sj_nr or oid
            if f"{uid}_{oid}" in seen:
                continue
            seen.add(f"{uid}_{oid}")

            lat, lon = valid_lat_lon(g.get("y"), g.get("x"))
            name = _clean_text(a.get("navn")) or _clean_text(a.get("beliggenhet")) or f"Kystverket {uid}"
            klasse = _clean_text(a.get("klasse")) or ""
            if klasse.startswith("FS"):
                stype = "lighthouse_station"
            elif klasse.startswith("FL"):
                stype = "minor_lighthouse"
            elif klasse.startswith("LB"):
                stype = "buoy"
            elif klasse.startswith("LA"):
                stype = "lantern"
            else:
                stype = _clean_text(a.get("lys_type")) or "light_aid"

            focal_m = _to_float(a.get("lys_hoyde"))
            tower_m = _to_float(a.get("byggehoyde"))
            ranges = [
                _to_float(a.get(k))
                for k in ("rekkevidde_hvit", "rekkevidde_rod", "rekkevidde_gronn", "rekkevidde_gul")
            ]
            ranges_valid = [x for x in ranges if x is not None and x > 0]
            rng_nm = max(ranges_valid) if ranges_valid else None

            linse_ord = _clean_text(a.get("linse_orden"))
            if linse_ord and linse_ord.lower() in ("ingen", "udefinert", "ukjent"):
                linse_ord = None
            linse_typ = _clean_text(a.get("linse_type"))
            if linse_typ and linse_typ.lower() in ("ingen", "udefinert", "ukjent"):
                linse_typ = None

            char = _clean_text(a.get("karakter")) or _clean_text(a.get("lys_karakter"))
            desc = " | ".join(
                x
                for x in (
                    klasse,
                    _clean_text(a.get("beskrivelse")),
                    _clean_text(a.get("underbygg_type")),
                )
                if x
            ) or None
            iso2 = "SJ" if (lat is not None and lat >= 74.0) else "NO"

            rows.append(
                _row(
                    source="no_kystverket",
                    source_id=f"KYST_{oid}",
                    name=name,
                    lat=lat,
                    lon=lon,
                    country=iso2,
                    year_first_lit=None,
                    year_tower_built=None,
                    year_fresnel_upgrade=None,
                    license=lic,
                    url=url,
                    date_semantics="Active operational Kystverket GIS registry (opprettet_dato is DB timestamp, NOT build year)",
                    station_type=stype,
                    status=_clean_text(a.get("nfs_status")) or "active",
                    national_id=sj_nr,
                    region=_clean_text(a.get("kystverk_region")) or _clean_text(a.get("sted")),
                    focal_height_m=focal_m if (focal_m is not None and focal_m > 0) else None,
                    tower_height_m=tower_m if (tower_m is not None and tower_m > 0) else None,
                    nominal_range_nm=rng_nm,
                    light_characteristic=char,
                    fresnel_order=linse_ord,
                    optic_type=linse_typ,
                    structure_desc=desc,
                    raw_units_note="CRS=EPSG:4326 (outSR=4326); lys_hoyde=m; byggehoyde=m; rekkevidde_*=NM",
                    raw_file=raw_file,
                    raw_sha256=raw_sha,
                )
            )
    return rows


# ---------------------------------------------------------------------------
# 14. Sweden (+ Nordic) — Svenska Fyrsällskapet Fyrwiki (CC-BY-SA-3.0)
# ---------------------------------------------------------------------------
_FYR_FLAG_ISO2 = {
    "sweflag": "SE",
    "norflag": "NO",
    "fiflag": "FI",
    "dkflag": "DK",
    "rysflag": "RU",
    "estflag": "EE",
    "deflag": "DE",
    "plflag": "PL",
    "lvflag": "LV",
    "ltflag": "LT",
    "isflag": "IS",
    "ukflag": "GB",
}

_FYR_TEXT_COUNTRY = [
    (re.compile(r"\bsvensk\w*\b", re.I), "SE"),
    (re.compile(r"\bnorsk\w*\b", re.I), "NO"),
    (re.compile(r"\bdansk\w*\b", re.I), "DK"),
    (re.compile(r"\bfinsk\w*\b|åländsk", re.I), "FI"),
    (re.compile(r"\bestländsk\w*\b|\bestnisk\w*\b", re.I), "EE"),
    (re.compile(r"\brysk\w*\b", re.I), "RU"),
    (re.compile(r"\btysk\w*\b", re.I), "DE"),
    (re.compile(r"\bpolsk\w*\b", re.I), "PL"),
    (re.compile(r"\blettisk\w*\b", re.I), "LV"),
    (re.compile(r"\blitauisk\w*\b", re.I), "LT"),
    (re.compile(r"\bisländsk\w*\b", re.I), "IS"),
]


def _norm_fyr_dms_str(s: str) -> str:
    """Normalize Nordic/Swedish DM/DMS typography like '59° 43’,4' -> '59 43.4'."""
    s = s.replace("’", "'").replace("‘", "'").replace("”", '"').replace("“", '"')
    # Convert 43',4 or 43' ,4 -> 43.4 (decimal minutes with prime before comma)
    s = re.sub(r"(\d+)\s*'\s*,\s*(\d+)", r"\1.\2", s)
    # Convert 43,4' -> 43.4
    s = re.sub(r"(\d+)\s*,\s*(\d+)\s*'?", r"\1.\2", s)
    return s


def _parse_fyrwiki_coords(wt: str) -> tuple[float | None, float | None]:
    """Extract ONLY modern WGS-84 coordinates (NEVER 19th-c. Ferro meridian quotes!)."""
    for m_line in re.finditer(r"WGS-84[^\n]{0,160}", wt, re.I):
        line = _norm_fyr_dms_str(m_line.group(0))
        if "ferr" in line.lower():
            continue
        m = re.search(
            r"Lat\.?\s*([NS]?)\s*(\d{2}[°\s]+\d{1,2}(?:\.\d+)?(?:\s*'\s*\d{1,2}(?:\.\d+)?)?)\s*['\".,;\s]*Long\.?\s*([EOWÖV]?)\s*(\d{1,2}[°\s]+\d{1,2}(?:\.\d+)?(?:\s*'\s*\d{1,2}(?:\.\d+)?)?)",
            line,
            re.I,
        )
        if m:
            lh = m.group(1) or "N"
            loh = m.group(3) or "E"
            lat = parse_dms_value(f"{m.group(2).strip()} {lh}")
            lon = parse_dms_value(f"{m.group(4).strip()} {loh}")
            lat, lon = valid_lat_lon(lat, lon)
            if lat is not None and lon is not None and (53.0 <= lat <= 72.5) and (3.0 <= lon <= 35.0):
                return lat, lon
    return None, None


def _parse_fyrwiki_table_fields(wt: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    m_hdr = re.search(r"!\s*Tidigaste fyr[^\n]+\n\|-\s*\n\|([^\n]+)", wt, re.I)
    if m_hdr:
        vals = [_clean_text(re.sub(r"\[\[|\]\]|'''", "", x)) for x in m_hdr.group(1).split("||")]
        if len(vals) >= 1:
            out["year_first_lit"] = clean_year(vals[0], min_year=1500)
        if len(vals) >= 2:
            out["year_tower_built"] = clean_year(vals[1], min_year=1500)
        if len(vals) >= 5:
            out["tower_height_m"] = _to_float(vals[4])
        if len(vals) >= 6:
            out["focal_height_m"] = _to_float(vals[5])

    m_id = re.search(r"!\s*Svenskt nr[^\n]+\n\|-\s*\n\|([^\n]+)", wt, re.I)
    if m_id:
        vals = [_clean_text(re.sub(r"\[\[|\]\]|'''", "", x)) for x in m_id.group(1).split("||")]
        if len(vals) >= 1 and vals[0] and "finns ej" not in vals[0].lower():
            out["sv_nr"] = vals[0]
        if len(vals) >= 2 and vals[1] and "finns ej" not in vals[1].lower():
            out["int_nr"] = vals[1].replace(" ", "")
        if len(vals) >= 4:
            out["char"] = vals[3]
        if len(vals) >= 5:
            out["range_nm"] = _to_float(vals[4])
        if len(vals) >= 3 and vals[2]:
            c_txt = _norm_fyr_dms_str(vals[2])
            # Match formats like "N 58 44, O 17 52" or "N 58 44.4 / E 17 51.9"
            m_ll = re.search(
                r"([NS])\s*(\d{2}[°\s]+\d{1,2}(?:\.\d+)?(?:\s*'\s*\d{1,2}(?:\.\d+)?)?)\s*['\".,;/|\s]+([EOWÖV])\s*(\d{1,2}[°\s]+\d{1,2}(?:\.\d+)?(?:\s*'\s*\d{1,2}(?:\.\d+)?)?)",
                c_txt,
                re.I,
            )
            if m_ll:
                la = parse_dms_value(f"{m_ll.group(2)} {m_ll.group(1)}")
                lo = parse_dms_value(f"{m_ll.group(4)} {m_ll.group(3)}")
                la, lo = valid_lat_lon(la, lo)
                if la is not None and lo is not None and (53.0 <= la <= 72.5) and (3.0 <= lo <= 35.0):
                    out["lat"], out["lon"] = la, lo
            else:
                parts = re.split(r"[/|]", c_txt)
                if len(parts) == 2:
                    la = parse_dms_value(parts[0] + (" N" if not re.search(r"[NS]", parts[0], re.I) else ""))
                    lo = parse_dms_value(parts[1] + (" E" if not re.search(r"[EOWÖV]", parts[1], re.I) else ""))
                    la, lo = valid_lat_lon(la, lo)
                    if la is not None and lo is not None and (53.0 <= la <= 72.5) and (3.0 <= lo <= 35.0):
                        out["lat"], out["lon"] = la, lo
    return out


def parse_se_fyrwiki() -> list[dict[str, Any]]:
    batches = sorted((RAW_DIR / "se_fyrwiki").glob("pages_batch_*.json"))
    lic = "CC-BY-SA-3.0 (Svenska Fyrsällskapet Fyrwiki)"

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for bp in batches:
        raw_file, raw_sha = _raw_provenance(bp)
        for pg in json.loads(bp.read_text(encoding="utf-8")).get("query", {}).get("pages", []):
            title = _clean_text(pg.get("title"))
            if not title or title in seen:
                continue
            revs = pg.get("revisions") or []
            if not revs:
                continue
            wt = revs[0].get("slots", {}).get("main", {}).get("content", "")
            if not wt or wt.lstrip().upper().startswith("#REDIRECT"):
                continue
            if title.lower() in ("wgs-84", "fyrlista", "svensk fyrlista", "koordinater", "position"):
                continue

            tbl = _parse_fyrwiki_table_fields(wt)
            lat, lon = _parse_fyrwiki_coords(wt)
            if lat is None and "lat" in tbl:
                lat, lon = tbl["lat"], tbl["lon"]
            if lat is None or lon is None:
                continue

            seen.add(title)
            sv_nr = tbl.get("sv_nr")
            if not sv_nr:
                m_sv = re.search(r"Sv\.?\s*Nr\.?\s*:?\s*(\d{4,6})", wt, re.I)
                if m_sv:
                    sv_nr = m_sv.group(1)
            int_nr = tbl.get("int_nr")
            if not int_nr:
                m_in = re.search(r"Int\.?\s*Nr\.?\s*:?\s*([A-Z]\d{3,5}(?:[.-]\d+)?)", wt, re.I)
                if m_in:
                    int_nr = m_in.group(1)

            # Determine modern ISO2 country accurately:
            # 1) Swedish national number (sv_nr) or SweFlag in Swedish longitude band (<= 24.5°E) -> SE
            #    (correctly keeps Kullen/Falsterbo/Nidingen as SE even when historical DKFlag appears)
            # 2) Explicit flag icons for RU/FI/NO/DK/EE/etc. (correctly handles Gulf of Finland islands ceded 1940!)
            # 3) Opening sentence fallback (excluding "på svenska" translation notes)
            iso2 = None
            found_flags = [
                _FYR_FLAG_ISO2[fm.lower()]
                for fm in re.findall(r"Fil:([A-Za-z0-9_-]*Flag[A-Za-z0-9_-]*)\.(?:jpg|png|svg)", wt, re.I)
                if fm.lower() in _FYR_FLAG_ISO2
            ]
            if sv_nr and lon <= 24.5:
                iso2 = "SE"
            elif "SE" in found_flags and lon <= 24.5 and not re.search(r"\b(?:dansk|norsk|finsk|rysk|estländsk)\w*\s+(?:ö|fyr)", wt[:220], re.I):
                iso2 = "SE"
            elif found_flags:
                # Prefer non-SE flag if outside Swedish longitude band (e.g. Gulf of Finland RU/FI)
                non_se = [f for f in found_flags if f != "SE"]
                iso2 = non_se[0] if (lon > 24.5 and non_se) else found_flags[0]
            if iso2 is None:
                lead = re.sub(r"på\s+svenska", "", wt[:260], flags=re.I)
                for pat, code in _FYR_TEXT_COUNTRY:
                    if pat.search(lead):
                        iso2 = code
                        break
            if iso2 is None:
                continue

            y_first = tbl.get("year_first_lit")
            y_built = tbl.get("year_tower_built")
            y_fresnel = None
            date_basis: list[str] = []
            if y_first:
                date_basis.append("station_candidate=Fyrwiki_Tidigaste_fyr_ar")
            else:
                m_fl = re.search(
                    r"'''(1[5-9]\d{2}|20[0-2]\d)'''[^\n]{0,60}(?:tändes|anlades|uppfördes\s+(?:den\s+)?första|byggdes\s+(?:den\s+)?första|fyr\s+tänd)",
                    wt,
                    re.I,
                )
                if m_fl:
                    y_first = int(m_fl.group(1))
                    date_basis.append("station_candidate=Fyrwiki_chronology_tandes")
            if y_built:
                date_basis.append("tower_built=Fyrwiki_Nuvarande_fyr_ar")

            m_fr = re.search(
                r"'''(18[2-9]\d|19\d{2})'''[^\n]{0,90}(?:linsfyr|fresnel|(?:\d:a|\d:e)\s*\[\[?ordning|linsapparat|ombyggnad\s+från\s+\[\[?spegelfyr)",
                wt,
                re.I,
            )
            if m_fr:
                y_fresnel = int(m_fr.group(1))
                date_basis.append("lens_mention=Fyrwiki_linsfyr_chronology")

            # Reviewed mirror-to-lens conversions only. A lens mention can describe
            # an original optic or its removal. Exclude rebuilding on another tower.
            upgrade=None
            line_number=None
            for ix,line in enumerate(wt.splitlines(),1):
                conversion=re.match(r"'''(18[2-9]\d|19\d{2})'''(.*)",line,re.I)
                if not conversion: continue
                text=conversion[2].replace("[[","").replace("]]","").lower()
                if (re.search(r"speg(?:el|lar).*?(?:mot|med|av |till).*?lins",text)
                        and re.search(r"byttes|ersattes|ombyggnad från|byggdes fyren om från",text)
                        and "modifierades linsen" not in text and "revs" not in text):
                    upgrade=int(conversion[1])
                    line_number=ix
                    date_basis.append("mirror_to_lens=chronology; cointerventions_possible")
                    break

            m_ord = re.search(r"(\d)[:a-e]{1,3}\s*\[\[?ordning", wt, re.I)
            fresnel_ord = m_ord.group(1) if m_ord else None

            focal_m = tbl.get("focal_height_m")
            if focal_m is None:
                m_lh = re.search(r"\[\[?Lyshöjd\]\]?:?\s*(\d+(?:[,\.]\d+)?)\s*m\b", wt, re.I)
                if m_lh:
                    focal_m = _to_float(m_lh.group(1))
            tower_m = tbl.get("tower_height_m")
            if tower_m is None:
                m_th = re.search(r"Torn(?:ets)?\s*höjd:?\s*(\d+(?:[,\.]\d+)?)\s*m\b", wt, re.I)
                if m_th:
                    tower_m = _to_float(m_th.group(1))
            rng_nm = tbl.get("range_nm")
            if rng_nm is None:
                m_rg = re.search(r"\[\[?Lysvidd\]\]?:?\s*(\d+(?:[,\.]\d+)?)\s*M\b", wt, re.I)
                if m_rg:
                    rng_nm = _to_float(m_rg.group(1))

            char = tbl.get("char")
            if not char:
                m_ch = re.search(r"\[\[?Fyrkaraktär\]\]?:?\s*([^\n\.]{3,40})", wt, re.I)
                if m_ch:
                    char = _clean_text(re.sub(r"\[\[|\]\]|'''", "", m_ch.group(1)))

            slug = title.replace(" ", "_")
            rows.append(
                _row(
                    source="se_fyrwiki",
                    source_id=f"FYRWIKI_{pg.get('pageid')}",
                    name=title,
                    lat=lat,
                    lon=lon,
                    country=iso2,
                    year_station_candidate=y_first,
                    year_tower_built=y_built,
                    year_fresnel_upgrade=upgrade,
                    conversion_evidence_line=line_number,
                    year_lens_mention=y_fresnel,
                    license=lic,
                    url=f"https://wiki.fyr.org/{slug}",
                    date_semantics="; ".join(date_basis) if date_basis else "No structured date parsed from Fyrwiki wikitext",
                    station_type="fyr_nordic_wiki",
                    status="extinct_or_historical" if re.search(r"\bsläckt\b|\bindragen\b|\briven\b", wt[:400], re.I) else "active_or_historical",
                    adm_id=int_nr,
                    national_id=sv_nr,
                    focal_height_m=focal_m if (focal_m is not None and 0 < focal_m < 500) else None,
                    tower_height_m=tower_m if (tower_m is not None and 0 < tower_m < 200) else None,
                    nominal_range_nm=rng_nm if (rng_nm is not None and 0 < rng_nm < 60) else None,
                    light_characteristic=char,
                    fresnel_order=fresnel_ord,
                    raw_units_note="CRS=WGS-84 ONLY (Ferro meridian quotes explicitly excluded); Lyshöjd=m; Tornhöjd=m; Lysvidd=M (NM)",
                    raw_file=raw_file,
                    raw_sha256=raw_sha,
                )
            )
    return rows


# ---------------------------------------------------------------------------
# 15. Germany — BSH S-57 WFS (LNDMRK + LNDMRK_lights spatial join, DE waters only)
# ---------------------------------------------------------------------------
_S57_LITCHR = {
    "1": "F", "2": "Fl", "3": "LFl", "4": "Q", "5": "VQ", "6": "UQ",
    "7": "Iso", "8": "Oc", "9": "IQ", "10": "IVQ", "11": "IUQ", "12": "Mo",
    "13": "FFl", "14": "Fl+LFl", "15": "OcFl", "16": "FLFl", "17": "Al.Oc",
    "18": "Al.LFl", "19": "Al.Fl", "20": "Al.Gr", "25": "Q+LFl", "26": "VQ+LFl",
    "27": "UQ+LFl", "28": "Al", "29": "Al.FFl",
}
_S57_COLOUR = {"1": "W", "3": "R", "4": "G", "6": "Y", "11": "Or"}


def parse_de_bsh() -> list[dict[str, Any]]:
    lnd_p = RAW_DIR / "de_bsh" / "lndmrk" / "page_0000.json"
    lgt_p = RAW_DIR / "de_bsh" / "lndmrk_lights" / "page_0000.json"
    raw_file, raw_sha = _raw_provenance(lnd_p)
    lic = "GeoNutzV (© BSH — Bundesamt für Seeschifffahrt und Hydrographie, Seezeichen nach S-57)"
    url = "https://gdi.bsh.de/en/mapservice/Navigation-marks-according-to-S-57-WFS"

    lnd_feats = json.loads(lnd_p.read_text(encoding="utf-8")).get("features", [])
    lgt_feats = json.loads(lgt_p.read_text(encoding="utf-8")).get("features", [])

    lgt_grid: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for f in lgt_feats:
        co = (f.get("geometry") or {}).get("coordinates") or []
        if len(co) >= 2:
            key = (int(round(co[1] * 10000)), int(round(co[0] * 10000)))
            lgt_grid.setdefault(key, []).append(f.get("properties") or {})

    best_by_cell: dict[tuple[int, int], tuple[int, dict[str, Any], float, float]] = {}
    for f in lnd_feats:
        pr = f.get("properties") or {}
        functn = str(pr.get("functn") or "")
        objnam = _clean_text(pr.get("objnam")) or ""
        nobjnm = _clean_text(pr.get("nobjnm")) or ""
        is_light = (
            "33" in functn.split(",")
            or bool(re.search(r"lighthouse|leuchtturm|lcht-tm|feuer", f"{objnam} {nobjnm}", re.I))
        )
        if not is_light:
            continue
        co = (f.get("geometry") or {}).get("coordinates") or []
        if len(co) < 2:
            continue
        lat, lon = valid_lat_lon(co[1], co[0])
        if lat is None or lon is None:
            continue
        # Exclude non-German Baltic/Gulf of Finland features from small-scale overview ENC DE1OS000.000
        if not (53.0 <= lat <= 55.25 and 6.0 <= lon <= 14.8):
            continue
        dsnm = str(pr.get("dsnm") or "")
        m_band = re.match(r"DE(\d)", dsnm)
        band = int(m_band.group(1)) if m_band else 0
        key = (int(round(lat * 5000)), int(round(lon * 5000)))
        prev = best_by_cell.get(key)
        score = band * 10 + (1 if objnam else 0)
        if prev is None or score > prev[0]:
            best_by_cell[key] = (score, pr, lat, lon)

    rows: list[dict[str, Any]] = []
    for (_, pr, lat, lon) in best_by_cell.values():
        ky, kx = int(round(lat * 10000)), int(round(lon * 10000))
        matched_lights: list[dict[str, Any]] = []
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                matched_lights.extend(lgt_grid.get((ky + dy, kx + dx), []))

        focal_m = None
        rng_nm = None
        char_str = None
        if matched_lights:
            hts = [_to_float(x.get("height")) for x in matched_lights]
            hts_v = [h for h in hts if h is not None and h > 0]
            if hts_v:
                focal_m = max(hts_v)
            rgs = [_to_float(x.get("valnmr")) for x in matched_lights]
            rgs_v = [r for r in rgs if r is not None and r > 0]
            if rgs_v:
                rng_nm = max(rgs_v)
            l0 = matched_lights[0]
            ch = _S57_LITCHR.get(str(l0.get("litchr") or ""), "")
            grp = str(l0.get("siggrp") or "")
            cols = "".join(_S57_COLOUR.get(c, "") for c in str(l0.get("colour") or "").split(","))
            per = f"{l0.get('sigper')}s" if l0.get("sigper") else ""
            char_str = _clean_text(f"{ch}{grp} {cols} {per}")

        tower_m = _to_float(pr.get("verlen"))
        if focal_m is None:
            focal_m = _to_float(pr.get("height"))

        name = _clean_text(pr.get("objnam")) or _clean_text(pr.get("nobjnm")) or f"BSH_{pr.get('lnam')}"
        lnam = _clean_text(pr.get("lnam")) or str(pr.get("rcid"))
        rows.append(
            _row(
                source="de_bsh",
                source_id=f"BSH_{lnam}",
                name=name,
                lat=lat,
                lon=lon,
                country="DE",
                year_first_lit=None,
                year_tower_built=None,
                year_fresnel_upgrade=None,
                license=lic,
                url=url,
                date_semantics="Active BSH S-57 ENC navigation marks (no historical dates; DE waters only, deduplicated across ENC bands DE1-DE6)",
                station_type="lighthouse_or_light_support",
                status="active",
                national_id=lnam,
                focal_height_m=focal_m if (focal_m is not None and focal_m > 0) else None,
                tower_height_m=tower_m if (tower_m is not None and tower_m > 0) else None,
                nominal_range_nm=rng_nm,
                light_characteristic=char_str,
                structure_desc=f"S-57 catlmk={pr.get('catlmk')}; functn={pr.get('functn')}; colour={pr.get('colour')}; enc={pr.get('dsnm')}",
                raw_units_note="CRS=EPSG:4326 (GeoJSON lon,lat); S-57 height/verlen=m; valnmr=NM",
                raw_file=raw_file,
                raw_sha256=raw_sha,
            )
        )
    return rows


# ---------------------------------------------------------------------------
# 16. Argentina — SHN Libro de Faros Argentinos Digital (Pub. H-539)
# ---------------------------------------------------------------------------
def _norm_ar_dms(s: str) -> str:
    # Handle 34",6 -> 34.6 and spaces before °/º
    s = re.sub(r'(\d+)\s*["”]\s*,\s*(\d+)', r"\1.\2", s)
    s = s.replace("º", "°").replace("O", "W")
    return s


def parse_ar_shn() -> list[dict[str, Any]]:
    zpath = RAW_DIR / "ar_shn" / "LibroFarosArgentinosDigital.zip"
    raw_file, raw_sha = _raw_provenance(zpath)
    lic = "Servicio de Hidrografía Naval (SHN Argentina, Datos Abiertos / Publicación H-539)"
    url = "https://www.hidro.gob.ar/Download/H539/LibroFarosArgentinosDigital.zip"

    with zipfile.ZipFile(zpath) as z:
        pdf_bytes = z.read("Faros Argentinos - Argentine Lighthouse.pdf")
    txt = subprocess.run(["pdftotext", "-layout", "-", "-"], input=pdf_bytes, capture_output=True, check=True).stdout.decode("utf-8", errors="replace")
    pages = txt.split("\f")

    # Spanish section ends around page 105 (English translation follows; avoid bilingual duplicates)
    es_pages = pages[:106]
    entries: list[tuple[str, str]] = []
    curr_name: str | None = None
    curr_buf: list[str] = []

    for idx, pg in enumerate(es_pages):
        if idx < 15:
            continue
        lines = [ln.strip() for ln in pg.splitlines() if ln.strip()]
        if not lines:
            continue
        new_name = None
        if re.match(r"^FARO\s+[A-ZÁÉÍÓÚÑ]", lines[0]):
            cand = re.sub(r"^FARO\s+", "", lines[0]).strip()
            cand = re.split(r"\s{3,}", cand)[0].strip()
            if 2 <= len(cand) <= 60:
                new_name = cand
        elif lines[0] == "FARO" and len(lines) >= 2:
            cand = re.split(r"\s{3,}", lines[1])[0].strip()
            if 2 <= len(cand) <= 60 and not cand.lower().startswith("el "):
                new_name = cand

        if new_name:
            if curr_name and curr_buf:
                entries.append((curr_name, "\n".join(curr_buf)))
            curr_name = new_name
            curr_buf = [pg]
        elif curr_name:
            curr_buf.append(pg)

    if curr_name and curr_buf:
        entries.append((curr_name, "\n".join(curr_buf)))

    rows: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for idx, (nm, body) in enumerate(entries):
        key = nm.lower()
        if key in seen_names:
            continue
        seen_names.add(key)

        m_lat = re.search(r"Latitud\s*:?\s*(\d{2}\s*[°º]\s*\d{1,2}'?(?:\s*\d{1,2}(?:[\"”]\s*,\s*\d+|[\"”])?)?\s*S)", body, re.I)
        m_lon = re.search(r"Longitud\s*:?\s*(\d{2}\s*[°º]\s*\d{1,2}'?(?:\s*\d{1,2}(?:[\"”]\s*,\s*\d+|[\"”])?)?\s*[WO])", body, re.I)
        lat = parse_dms_value(_norm_ar_dms(m_lat.group(1))) if m_lat else None
        lon = parse_dms_value(_norm_ar_dms(m_lon.group(1))) if m_lon else None
        lat, lon = valid_lat_lon(lat, lon)

        m_lit = re.search(
            r"(?:libr[óo]|librado|puesto|entr[óo])\s+al?\s+servicio.{0,90}?\b(18\d{2}|19\d{2}|20[0-2]\d)\b|"
            r"se\s+encendi[óo]\s+por\s+primera\s+vez.{0,50}?\b(18\d{2}|19\d{2}|20[0-2]\d)\b|"
            r"fue\s+inaugurado.{0,50}?\b(18\d{2}|19\d{2}|20[0-2]\d)\b",
            body,
            re.I | re.S,
        )
        y_lit = int(next(g for g in m_lit.groups() if g)) if m_lit else None

        m_fin = re.search(
            r"finalizaci[óo]n\s+de\s+los\s+trabajos.{0,60}?\b(18\d{2}|19\d{2}|20[0-2]\d)\b",
            body,
            re.I | re.S,
        )
        y_built = int(m_fin.group(1)) if m_fin else None

        m_th = re.search(r"altura\s+(?:de\s+la\s+torre|total)?\s*(?:de|:)?\s*(\d+(?:[,\.]\d+)?)\s*m(?:etros|\b)", body, re.I)
        tower_m = _to_float(m_th.group(1)) if m_th else None
        m_rg = re.search(r"alcance\s+(?:luminoso|óptico|geográfico|nominal)?\s*(?:de|:)?\s*(\d+(?:[,\.]\d+)?)\s*millas", body, re.I)
        rng_nm = _to_float(m_rg.group(1)) if m_rg else None

        iso2 = "AQ" if (lat is not None and lat <= -60.0) else "AR"
        rows.append(
            _row(
                source="ar_shn",
                source_id=f"SHN_H539_{idx+1:03d}",
                name=f"Faro {nm}",
                lat=lat,
                lon=lon,
                country=iso2,
                year_first_lit=y_lit,
                year_tower_built=y_built,
                year_fresnel_upgrade=None,
                license=lic,
                url=url,
                date_semantics="year_first_lit=SHN 'librado/libró al servicio/inaugurado'; year_tower_built=SHN 'finalización de los trabajos' (Spanish section H-539)",
                station_type="lighthouse",
                status="active_or_historical",
                region="Antártida Argentina (SHN)" if iso2 == "AQ" else "Litoral Argentino (SHN)",
                tower_height_m=tower_m if (tower_m is not None and 2 <= tower_m <= 120) else None,
                nominal_range_nm=rng_nm if (rng_nm is not None and 2 <= rng_nm <= 40) else None,
                raw_units_note="CRS=WGS84 DMS (S/W); altura=m; alcance=millas náuticas (NM); lat<=-60 coded ISO2=AQ",
                raw_file=raw_file,
                raw_sha256=raw_sha,
            )
        )
    return rows


# ---------------------------------------------------------------------------
# 17. Greece — Hellenic Navy Lighthouse Service (PERIOXH_0..9 PDFs + Listed Monuments HTML)
# ---------------------------------------------------------------------------
def parse_gr_hnhs() -> list[dict[str, Any]]:
    pdf_dir = RAW_DIR / "gr_hnhs" / "pdfs"
    mon_html = RAW_DIR / "gr_hnhs" / "diatiritea_mnimeia.html"
    lic = "Hellenic Navy Lighthouse Service (Υπηρεσία Φάρων ΠΝ)"
    url = "https://yf.hellenicnavy.gr/perioches-chartis/"

    rows: list[dict[str, Any]] = []
    seen_aef: set[str] = set()

    for pdf_path in sorted(pdf_dir.glob("PERIOXH_*.pdf")):
        raw_file, raw_sha = _raw_provenance(pdf_path)
        region_id = pdf_path.stem
        txt = subprocess.run(["pdftotext", "-layout", str(pdf_path), "-"], capture_output=True, check=True).stdout.decode("utf-8", errors="replace")
        pages = txt.split("\f")
        for pg in pages:
            m_hdr = re.search(r"([^\n]{2,80}?)\s*\(\s*Α\.?Ε\.?Φ\.?\s*[-–]?\s*(\d{3,5})\s*\)", pg)
            if not m_hdr:
                continue
            aef = m_hdr.group(2).strip()
            name = _clean_text(m_hdr.group(1))
            if not name or aef in seen_aef:
                continue
            seen_aef.add(aef)

            y_lit = None
            m_lit = re.search(
                r"(?:έτος\s+έναρξης\s+λειτουργίας|πρωτολειτούργησε|λειτούργησε\s+για\s+πρώτη\s+φορά|άρχισε\s+να\s+λειτουργεί|έναρξη\s+λειτουργίας).{0,45}?\b(18\d{2}|19\d{2}|20[0-2]\d)\b",
                pg,
                re.I | re.S,
            )
            if m_lit:
                y_lit = int(m_lit.group(1))

            y_built = None
            m_bt = re.search(
                r"(?:κατασκευάστ\w+|ανεγέρθ\w+|κτίστ\w+).{0,40}?\b(18\d{2}|19\d{2}|20[0-2]\d)\b",
                pg,
                re.I | re.S,
            )
            if m_bt:
                y_built = int(m_bt.group(1))

            m_th = re.search(r"(?:πύργος|ύψους|ύψος\s+πύργου).{0,35}?(\d+(?:[,\.]\d+)?)\s*μ\.?", pg, re.I)
            tower_m = _to_float(m_th.group(1)) if m_th else None
            m_fh = re.search(r"εστιακό\s+ύψος.{0,20}?(\d+(?:[,\.]\d+)?)\s*μ\.?", pg, re.I)
            focal_m = _to_float(m_fh.group(1)) if m_fh else None
            m_rg = re.search(r"φωτοβολία.{0,20}?(\d+(?:[,\.]\d+)?)\s*ν\.?\s*μ\.?", pg, re.I)
            rng_nm = _to_float(m_rg.group(1)) if m_rg else None

            rows.append(
                _row(
                    source="gr_hnhs",
                    source_id=f"HNHS_AEF_{aef}",
                    name=name,
                    lat=None,
                    lon=None,
                    country="GR",
                    year_first_lit=y_lit,
                    year_tower_built=y_built,
                    year_fresnel_upgrade=None,
                    license=lic,
                    url=url,
                    date_semantics="year_first_lit=HNHS 'έτος έναρξης λειτουργίας/πρωτολειτούργησε'; year_tower_built='κατασκευάστηκε/ανεγέρθηκε'",
                    station_type="traditional_stone_lighthouse",
                    status="active_or_historical",
                    national_id=f"AEF-{aef}",
                    region=region_id,
                    focal_height_m=focal_m if (focal_m is not None and 1 <= focal_m <= 350) else None,
                    tower_height_m=tower_m if (tower_m is not None and 2 <= tower_m <= 80) else None,
                    nominal_range_nm=rng_nm if (rng_nm is not None and 2 <= rng_nm <= 40) else None,
                    raw_units_note="No text coordinates in HNHS PERIOXH PDFs (PERIOXH_4/5 are scanned image PDFs); μ.=m; ν.μ.=NM",
                    raw_file=raw_file,
                    raw_sha256=raw_sha,
                )
            )

    # Supplement with Listed Historic Monument Lighthouses HTML table (captures Cyclades/Dodecanese from image PDFs 4/5!)
    if mon_html.exists():
        m_file, m_sha = _raw_provenance(mon_html)
        for cells in parse_html_tables(mon_html.read_text(encoding="utf-8", errors="replace")):
            if len(cells) < 4 or not re.match(r"^\d+$", cells[0]):
                continue
            seq, aef_raw, nm_raw, fek = cells[0], cells[1], cells[2], cells[3]
            aef = re.sub(r"[^\d]", "", aef_raw)
            if aef and aef in seen_aef:
                continue
            if aef:
                seen_aef.add(aef)
            nm = _clean_text(nm_raw.replace("*", ""))
            if not nm:
                continue
            sid = f"HNHS_AEF_{aef}" if aef else f"HNHS_MON_{seq}"
            rows.append(
                _row(
                    source="gr_hnhs",
                    source_id=sid,
                    name=nm,
                    lat=None,
                    lon=None,
                    country="GR",
                    year_first_lit=None,
                    year_tower_built=None,
                    year_fresnel_upgrade=None,
                    license=lic,
                    url="https://yf.hellenicnavy.gr/diatiritea-mnimeia/",
                    date_semantics=f"Listed historic monument lighthouse table (FEK={fek}; construction/first-lit year not in table)",
                    station_type="listed_monument_lighthouse",
                    status="protected_monument",
                    national_id=f"AEF-{aef}" if aef else None,
                    structure_desc=f"FEK={fek}",
                    raw_units_note="No coordinates in HNHS listed monument HTML table (coords intentionally NULL)",
                    raw_file=m_file,
                    raw_sha256=m_sha,
                )
            )
    return rows


# ---------------------------------------------------------------------------
# 18. Chile — Consejo de Monumentos Nacionales (Monumentos Nacionales 2025, CC0)
# ---------------------------------------------------------------------------
def parse_cl_cmn() -> list[dict[str, Any]]:
    rpath = RAW_DIR / "cl_cmn" / "monumentos_nacionales_2025.rar"
    raw_file, raw_sha = _raw_provenance(rpath)
    lic = "CC0-1.0 (Consejo de Monumentos Nacionales de Chile / datos.gob.cl Monumentos Nacionales 2025)"
    url = "https://datos.gob.cl/dataset/monumentos-nacionales-2025"

    kml = subprocess.run(["bsdtar", "-xOf", str(rpath), "doc.kml"], capture_output=True, check=True).stdout.decode("utf-8", errors="replace")
    rows: list[dict[str, Any]] = []
    for idx, m in enumerate(re.finditer(r"<Placemark\b.*?</Placemark>", kml, re.S)):
        blk = m.group(0)
        if not re.search(r"\bfaro\b", blk, re.I):
            continue
        m_nm = re.search(r"<name>(.*?)</name>", blk, re.S)
        m_desc = re.search(r"<description>(.*?)</description>", blk, re.S)
        m_co = re.search(r"<coordinates>(.*?)</coordinates>", blk, re.S)
        code = _clean_text(m_nm.group(1)) if m_nm else f"CL_{idx}"
        desc_txt = _strip_tags(m_desc.group(1)) if m_desc else ""
        m_title = re.search(r"(Faro\s+[A-ZÁÉÍÓÚÑa-záéíóúñ\s]{3,60})", desc_txt)
        name = _clean_text(m_title.group(1)) if m_title else code

        lat = lon = None
        if m_co:
            pts = []
            for tok in m_co.group(1).strip().split():
                parts = tok.split(",")
                if len(parts) >= 2:
                    la, lo = valid_lat_lon(parts[1], parts[0])
                    if la is not None and lo is not None:
                        pts.append((la, lo))
            if pts:
                lat = round(sum(x[0] for x in pts) / len(pts), 6)
                lon = round(sum(x[1] for x in pts) / len(pts), 6)

        rows.append(
            _row(
                source="cl_cmn",
                source_id=f"CL_CMN_{code}",
                name=name,
                lat=lat,
                lon=lon,
                country="CL",
                year_first_lit=None,
                year_tower_built=None,
                year_fresnel_upgrade=None,
                license=lic,
                url=url,
                date_semantics="CMN 2025 KML monument boundary (no construction/first-lit year column in KML)",
                station_type="heritage_lighthouse",
                status="national_monument",
                national_id=code,
                structure_desc=desc_txt[:240] or None,
                raw_units_note="CRS=WGS84 (KML lon,lat polygon centroid); no height/range columns",
                raw_file=raw_file,
                raw_sha256=raw_sha,
            )
        )
    return rows


# ---------------------------------------------------------------------------
# Main orchestrator
# ---------------------------------------------------------------------------
def build_all() -> dict[str, Any]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    lan_rows, lan_df = parse_lan()
    flan_rows, flan_df = parse_flan()
    es_hngis_rows, es_lh_df, es_pt_df = parse_es_hngis()
    es_ihm_rows = parse_es_ihm()
    fr_merimee_rows = parse_fr_merimee()
    us_nps_rows = parse_us_nps_nrhp()
    us_uslhs_rows, uslhs_df = parse_us_uslhs_lenses()
    ie_cil_rows = parse_ie_irishlights()
    uk_hes_rows = parse_uk_hes_scotland()
    ca_parks_rows = parse_ca_parks_heritage()
    ca_notmar_rows = parse_ca_ccg_notmar()
    au_amsa_rows = parse_au_amsa()
    no_kyst_rows = parse_no_kystverket()
    se_fyr_rows = parse_se_fyrwiki()
    de_bsh_rows = parse_de_bsh()
    ar_shn_rows = parse_ar_shn()
    gr_hnhs_rows = parse_gr_hnhs()
    cl_cmn_rows = parse_cl_cmn()

    all_rows = (
        lan_rows
        + flan_rows
        + es_hngis_rows
        + es_ihm_rows
        + fr_merimee_rows
        + us_nps_rows
        + us_uslhs_rows
        + ie_cil_rows
        + uk_hes_rows
        + ca_parks_rows
        + ca_notmar_rows
        + au_amsa_rows
        + no_kyst_rows
        + se_fyr_rows
        + de_bsh_rows
        + ar_shn_rows
        + gr_hnhs_rows
        + cl_cmn_rows
    )

    df = pd.DataFrame(all_rows, columns=ALL_COLUMNS)
    for int_col in ("year_first_lit", "year_tower_built", "year_fresnel_upgrade", 'year_first_construction', 'year_lens_made', 'year_lens_mention', 'year_station_candidate', 'conversion_evidence_line'):
        df[int_col] = pd.array(df[int_col], dtype="Int64")
    for flt_col in ("lat", "lon", "focal_height_m", "tower_height_m", "nominal_range_nm"):
        df[flt_col] = pd.to_numeric(df[flt_col], errors="coerce").astype("float64")
    for str_col in set(ALL_COLUMNS) - {"year_first_lit", "year_tower_built", "year_fresnel_upgrade", 'year_first_construction', 'year_lens_made', 'year_lens_mention', 'year_station_candidate', 'conversion_evidence_line', "lat", "lon", "focal_height_m", "tower_height_m", "nominal_range_nm"}:
        df[str_col] = df[str_col].astype("string")

    stations_path = OUT_DIR / "stations.parquet"
    df.to_parquet(stations_path, index=False)
    lan_df.to_parquet(OUT_DIR / "lan_panel.parquet", index=False)
    flan_df.to_parquet(OUT_DIR / "flan_panel.parquet", index=False)
    es_lh_df.to_parquet(OUT_DIR / "es_hngis_lighthouses.parquet", index=False)
    es_pt_df.to_parquet(OUT_DIR / "es_hngis_ports.parquet", index=False)
    uslhs_df.to_parquet(OUT_DIR / "uslhs_fresnel_lenses.parquet", index=False)

    raw_manifest = collect_raw_hashes()
    write_json_atomic(OUT_DIR / "raw_manifest.json", {"file_count": len(raw_manifest), "files": raw_manifest})

    per_source: dict[str, Any] = {}
    for src, grp in df.groupby("source", sort=True):
        per_source[str(src)] = {
            "rows": int(len(grp)),
            "with_coords": int((grp["lat"].notna() & grp["lon"].notna()).sum()),
            "countries": {str(k): int(v) for k, v in grp["country"].value_counts(dropna=False).items()},
            "year_first_lit_n": int(grp["year_first_lit"].notna().sum()),
            "year_first_lit_min": int(grp["year_first_lit"].min()) if grp["year_first_lit"].notna().any() else None,
            "year_first_lit_max": int(grp["year_first_lit"].max()) if grp["year_first_lit"].notna().any() else None,
            "year_tower_built_n": int(grp["year_tower_built"].notna().sum()),
            "year_fresnel_upgrade_n": int(grp["year_fresnel_upgrade"].notna().sum()),
            "focal_height_m_n": int(grp["focal_height_m"].notna().sum()),
            "tower_height_m_n": int(grp["tower_height_m"].notna().sum()),
            "nominal_range_nm_n": int(grp["nominal_range_nm"].notna().sum()),
            "fresnel_order_n": int(grp["fresnel_order"].notna().sum()),
            "license": str(grp["license"].iloc[0]),
        }

    metrics = {
        "total_rows": int(len(df)),
        "total_sources": int(df["source"].nunique()),
        "total_with_coords": int((df["lat"].notna() & df["lon"].notna()).sum()),
        "total_year_first_lit": int(df["year_first_lit"].notna().sum()),
        "total_year_tower_built": int(df["year_tower_built"].notna().sum()),
        "total_year_fresnel_upgrade": int(df["year_fresnel_upgrade"].notna().sum()),
        "total_fresnel_order": int(df["fresnel_order"].notna().sum()),
        "countries": {str(k): int(v) for k, v in df["country"].value_counts(dropna=False).items()},
        "per_source": per_source,
        "outputs": {
            "stations_parquet_sha256": file_sha256(stations_path),
            "stations_parquet_bytes": stations_path.stat().st_size,
            "lan_panel_rows": int(len(lan_df)),
            "flan_panel_rows": int(len(flan_df)),
            "es_hngis_lighthouses_rows": int(len(es_lh_df)),
            "es_hngis_ports_rows": int(len(es_pt_df)),
            "uslhs_fresnel_lenses_rows": int(len(uslhs_df)),
        },
        "raw_files_hashed": len(raw_manifest),
    }
    write_json_atomic(OUT_DIR / "normalization_metrics.json", metrics)
    return metrics


if __name__ == "__main__":
    m = build_all()
    print(json.dumps(m, ensure_ascii=False, indent=2))
