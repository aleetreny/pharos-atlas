"""Registry of open georeferenced historical maritime casualty/shipwreck sources.

Strictly excludes UKHO-only dumps, Wikipedia, OSM, Wikimedia, and Wikidata.
Records provenance, licensing, share-alike/restricted flags, and access-audit
notes (respecting HTTP 403/502/499/404 blocks without any bypass).
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = REPO_ROOT / "data" / "raw" / "maritime"
PROCESSED_DIR = REPO_ROOT / "data" / "processed" / "maritime"
REPORT_PATH = REPO_ROOT / "research" / "maritime.md"

STATIONS_PATH = REPO_ROOT / "data" / "processed" / "global" / "stations.parquet"
CHRONICLES_CONSENSUS_PATH = (
    REPO_ROOT / "data" / "processed" / "chronicles" / "entity_chronology_consensus.parquet"
)
CHRONICLES_STATIONS_PATH = (
    REPO_ROOT / "data" / "processed" / "chronicles" / "stations_chronicles.parquet"
)

# Hard disk budget: 2.0 GiB (safety margin at 1.8 GiB)
MAX_BUDGET_BYTES = 2 * 1024 * 1024 * 1024
SAFETY_BUDGET_BYTES = int(1.8 * 1024 * 1024 * 1024)

USER_AGENT = "PharosAtlas-Research/1.0 (academic maritime heritage cataloging; respectful automated download)"


@dataclass(frozen=True)
class SourceSpec:
    source_id: str
    source_name: str
    publisher: str
    country_scope: str
    kind: str  # "file" | "arcgis" | "wfs_geojson" | "mass_json" | "vic_vhd_api"
    url: str
    filename: str
    license: str
    license_class: str  # "open_permissive" | "open_copyleft_sharealike" | "restricted_or_unclear"
    open_redistribution_ok: bool
    is_restricted_source: bool
    may_contain_ukho: bool
    notes: str
    extra: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


SOURCES: list[SourceSpec] = [
    SourceSpec(
        source_id="ie_nms_wiid",
        source_name="Wreck Inventory of Ireland Database (WIID) - National Monuments Service",
        publisher="Department of Housing, Local Government and Heritage (Ireland)",
        country_scope="IE",
        kind="file",
        url="https://www.arcgis.com/sharing/rest/content/items/d4b084c880b546fabe38345461b563d2/data",
        filename="ie_nms_wiid.csv",
        license="CC-BY-4.0",
        license_class="open_permissive",
        open_redistribution_ok=True,
        is_restricted_source=False,
        may_contain_ukho=True,
        notes="Official data.gov.ie CSV release of NMS WIID (~18k located + documentary records). Source of Co-ordinate explicitly tags UKHO positions for isolation.",
    ),
    SourceSpec(
        source_id="ie_infomar",
        source_name="INFOMAR Shipwrecks in Irish Waters (WGS84)",
        publisher="Geological Survey Ireland & Marine Institute (INFOMAR)",
        country_scope="IE",
        kind="file",
        url="https://gsi.geodata.gov.ie/downloads/Marine/Data/Downloads/Shapefiles/IE_GSI_MI_Shipwrecks_IE_Waters_WGS84_LAT.zip",
        filename="ie_infomar_shipwrecks.zip",
        license="CC-BY-4.0",
        license_class="open_permissive",
        open_redistribution_ok=True,
        is_restricted_source=False,
        may_contain_ukho=True,
        notes="Multibeam-verified seabed wrecks in Irish waters; check attribution fields for UKHO references.",
    ),
    SourceSpec(
        source_id="ni_dfc_marine_losses",
        source_name="Northern Ireland Marine Losses (HED)",
        publisher="Department for Communities - Historic Environment Division (Northern Ireland)",
        country_scope="GB-NIR",
        kind="arcgis",
        url="https://services2.arcgis.com/BdBkthNLO9mzGAMO/arcgis/rest/services/Marine_Losses/FeatureServer/0",
        filename="ni_dfc_marine_losses.json",
        license="OGL-UK-3.0",
        license_class="open_permissive",
        open_redistribution_ok=True,
        is_restricted_source=False,
        may_contain_ukho=True,
        notes="Official DfC HED documentary & spatial Marine Losses layer (Irish Grid EPSG:29902 + geometry).",
    ),
    SourceSpec(
        source_id="ni_dfc_known_wrecks",
        source_name="Northern Ireland Known Wrecks (HED)",
        publisher="Department for Communities - Historic Environment Division (Northern Ireland)",
        country_scope="GB-NIR",
        kind="arcgis",
        url="https://services2.arcgis.com/BdBkthNLO9mzGAMO/arcgis/rest/services/Known_Wrecks/FeatureServer/0",
        filename="ni_dfc_known_wrecks.json",
        license="OGL-UK-3.0",
        license_class="open_permissive",
        open_redistribution_ok=True,
        is_restricted_source=False,
        may_contain_ukho=True,
        notes="Official DfC HED Known Wrecks layer. Contains explicit UKHO_no, Ref, and Position_n fields enabling exact UKHO isolation.",
    ),
    SourceSpec(
        source_id="gb_scot_canmore",
        source_name="Canmore National Record of the Historic Environment (NRHE Scotland Points)",
        publisher="Historic Environment Scotland (HES)",
        country_scope="GB-SCT",
        kind="file",
        url="https://inspire.hes.scot/AtomService/DATA/Canmore_Points.zip",
        filename="gb_scot_canmore_points.zip",
        license="OGL-UK-3.0",
        license_class="open_permissive",
        open_redistribution_ok=True,
        is_restricted_source=False,
        may_contain_ukho=True,
        notes="Official HES INSPIRE Atom bulk shapefile (36 MB); filtered strictly to Maritime/Craft/Vessel/Wreck records.",
    ),
    SourceSpec(
        source_id="gb_wales_coflein",
        source_name="National Monuments Record of Wales (Coflein) - Maritime",
        publisher="Royal Commission on the Ancient and Historical Monuments of Wales (RCAHMW)",
        country_scope="GB-WLS",
        kind="arcgis",
        url="https://services7.arcgis.com/YFaBqL5jL3y8fq7s/arcgis/rest/services/National_Monuments_Record_of_Wales/FeatureServer/0",
        filename="gb_wales_coflein_maritime.json",
        license="OGL-UK-3.0",
        license_class="open_permissive",
        open_redistribution_ok=True,
        is_restricted_source=False,
        may_contain_ukho=True,
        notes="Official RCAHMW NMRW Maritime WGS84 FeatureServer (~8.8k maritime monuments; filtered to craft/wreck/vessel losses). Note: Coflein HTML web search returned HTTP 403 Cloudflare (respected).",
    ),
    SourceSpec(
        source_id="gb_he_nhle_wrecks",
        source_name="National Heritage List for England (NHLE) - Protected Wreck Sites",
        publisher="Historic England",
        country_scope="GB-ENG",
        kind="arcgis",
        url="https://services-eu1.arcgis.com/ZOdPfBS3aqqDYPUQ/arcgis/rest/services/National_Heritage_List_for_England_NHLE_v02_VIEW/FeatureServer/9",
        filename="gb_he_nhle_protected_wrecks.json",
        license="OGL-UK-3.0",
        license_class="open_permissive",
        open_redistribution_ok=True,
        is_restricted_source=False,
        may_contain_ukho=False,
        notes="Official Historic England NHLE Protected Wreck Sites layer (57 designated sites).",
    ),
    SourceSpec(
        source_id="eu_emodnet_heritage",
        source_name="EMODnet Human Activities - Cultural Heritage & Shipwrecks",
        publisher="EMODnet Human Activities (European Commission)",
        country_scope="EU",
        kind="wfs_geojson",
        url="https://ows.emodnet-humanactivities.eu/wfs",
        filename="eu_emodnet_heritageshipwrecks.geojson",
        license="CC-BY-4.0 / provider-specific (see source_inf; SHOM rows isolated as copyleft; UKHO rows isolated)",
        license_class="open_permissive",
        open_redistribution_ok=True,
        is_restricted_source=False,
        may_contain_ukho=True,
        notes="Pan-European heritage shipwrecks layer (7,073 rows) aggregating Historic England, SHOM, NMS Ireland, Belgium, Netherlands, OXREP, etc. Excludes emodnet:wwshipwrecks (UKHO global).",
        extra={"typeNames": "emodnet:heritageshipwrecks"},
    ),
    SourceSpec(
        source_id="fr_shom_wrecks",
        source_name="SHOM Epaves et obstructions (Wrecks WFS)",
        publisher="Service hydrographique et oceanographique de la marine (SHOM, France)",
        country_scope="FR",
        kind="wfs_geojson",
        url="https://services.data.shom.fr/INSPIRE/wfs",
        filename="fr_shom_wrecks.geojson",
        license="CC-BY-SA-4.0",
        license_class="open_copyleft_sharealike",
        open_redistribution_ok=True,
        is_restricted_source=True,
        may_contain_ukho=True,
        notes="Official French SHOM wrecks WFS (4,787 rows). Isolated in copyleft/restricted output due to CC-BY-SA-4.0 share-alike requirement and hydrographic provenance check.",
        extra={"typeNames": "EPAVES_BDD_WFS:wrecks"},
    ),
    SourceSpec(
        source_id="nl_rce_mass",
        source_name="Maritime Stepping Stones (MaSS) Underwater Heritage Database",
        publisher="Cultural Heritage Agency of the Netherlands (RCE)",
        country_scope="NL/GLOBAL",
        kind="mass_json",
        url="https://mass.cultureelerfgoed.nl/api/v1/list",
        filename="nl_rce_mass_list.json",
        license="CC-BY-SA-4.0 (RCE MaSS website/API license; isolated as copyleft/share-alike)",
        license_class="open_copyleft_sharealike",
        open_redistribution_ok=True,
        is_restricted_source=True,
        may_contain_ukho=True,
        notes="Official RCE MaSS API v1 list separating lastyear (loss) vs discovery year. Check HTML license link on download.",
    ),
    SourceSpec(
        source_id="ca_ns_shipwrecks",
        source_name="Nova Scotia Marine Heritage Shipwrecks Database (Georeferenced FeatureServer)",
        publisher="Government of Nova Scotia / Maritime Museum of the Atlantic",
        country_scope="CA-NS",
        kind="arcgis",
        url="https://services7.arcgis.com/guiEgv5T1fmjU8SW/arcgis/rest/services/CUL_NS_Shipwrecks_WM84_PROD/FeatureServer/0",
        filename="ca_ns_shipwrecks_geo.json",
        license="OGL-Nova-Scotia",
        license_class="open_permissive",
        open_redistribution_ok=True,
        is_restricted_source=False,
        may_contain_ukho=False,
        notes="Official Nova Scotia georeferenced historical shipwrecks (~4,940 records with dates, causes, vessel specs, voyages, lives lost, WGS84 coords).",
    ),
    SourceSpec(
        source_id="us_noaa_mc_wrecks",
        source_name="NOAA / MarineCadastre Wrecks and Obstructions (AWOIS + ENC Archive)",
        publisher="NOAA Office of Coast Survey & BOEM MarineCadastre.gov (archived via Internet Archive)",
        country_scope="US",
        kind="file",
        url="https://web.archive.org/web/20220401032441id_/https://marinecadastre.gov/downloads/data/mc/WreckObstruction.zip",
        filename="us_noaa_mc_wreckobstruction.zip",
        license="Public Domain (U.S. Federal Government Work, 17 U.S.C. 105)",
        license_class="open_permissive",
        open_redistribution_ok=True,
        is_restricted_source=False,
        may_contain_ukho=True,
        notes="Official MarineCadastre/NOAA federal zip archive (live NOAA AWOIS MapServer retired / HTTP 500 & live MC URL HTTP 404).",
    ),
    SourceSpec(
        source_id="us_mi_mupc",
        source_name="Michigan Underwater Preserves Council (MUPC) Shipwreck Locations",
        publisher="Michigan Department of Natural Resources (DNR) / MUPC",
        country_scope="US-MI",
        kind="arcgis",
        url="https://services3.arcgis.com/Jdnp1TjADvSDxMAX/arcgis/rest/services/MUPC_Shipwreck_Locations_2020_view/FeatureServer/0",
        filename="us_mi_mupc_shipwrecks.json",
        license="Public Domain / Michigan Open GIS (attribution to MUPC/MI DNR; verify reuse terms)",
        license_class="open_permissive",
        open_redistribution_ok=True,
        is_restricted_source=False,
        may_contain_ukho=False,
        notes="Official Michigan DNR Great Lakes shipwrecks layer (334 records with exact LostYR, LostMMDD, LossType, LivesLost, Verified coords).",
    ),
    SourceSpec(
        source_id="au_wa_museum",
        source_name="Western Australian Museum Shipwrecks (WAM-022 & WAM-002 via SLIP)",
        publisher="Western Australian Museum / Landgate SLIP",
        country_scope="AU-WA",
        kind="arcgis",
        url="https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/People_and_Society/MapServer/11",
        filename="au_wa_museum_wam022.json",
        license="CC-BY-4.0",
        license_class="open_permissive",
        open_redistribution_ok=True,
        is_restricted_source=False,
        may_contain_ukho=False,
        notes="Official Western Australian Museum live-sync shipwrecks layer (943 rows, WAM-022) with when_lost, date_inspe, found_rewa, sinking, deaths, ports, sources.",
    ),
    SourceSpec(
        source_id="au_wa_museum_wam002",
        source_name="Western Australian Museum Protected/Core Shipwrecks (WAM-002 via SLIP)",
        publisher="Western Australian Museum / Landgate SLIP",
        country_scope="AU-WA",
        kind="arcgis",
        url="https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/People_and_Society/MapServer/0",
        filename="au_wa_museum_wam002.json",
        license="CC-BY-4.0",
        license_class="open_permissive",
        open_redistribution_ok=True,
        is_restricted_source=False,
        may_contain_ukho=False,
        notes="Official WAM-002 layer (305 rows) complementary/overlapping with WAM-022 (deduplicated downstream).",
    ),
    SourceSpec(
        source_id="au_vic_vhd",
        source_name="Victorian Heritage Database (VHD) Shipwrecks API",
        publisher="Heritage Council of Victoria (Australia)",
        country_scope="AU-VIC",
        kind="vic_vhd_api",
        url="https://api.heritagecouncil.vic.gov.au/v1/shipwrecks",
        filename="au_vic_vhd_shipwrecks.json",
        license="CC-BY-4.0 (Heritage Council of Victoria public API)",
        license_class="open_permissive",
        open_redistribution_ok=True,
        is_restricted_source=False,
        may_contain_ukho=False,
        notes="Official Victorian Heritage Database public HAL+JSON API for Victoria shipwrecks.",
    ),
]


BLOCKED_OR_EXCLUDED_PORTALS: list[dict[str, str]] = [
    {
        "portal": "UKHO ADMIRALTY Marine Data Portal / EMODnet wwshipwrecks",
        "url": "https://ows.emodnet-humanactivities.eu/wfs (emodnet:wwshipwrecks)",
        "status": "excluded_by_policy",
        "reason": "UKHO-only hydrographic dump (systematic archive starts 1913-01-01, WWI/WWII steel bias); excluded per task rules.",
    },
    {
        "portal": "Wikipedia / Wikimedia / Wikidata / OpenStreetMap",
        "url": "N/A",
        "status": "excluded_by_policy",
        "reason": "Explicitly excluded per task rules.",
    },
    {
        "portal": "Australia AUCHD (auchd.environment.gov.au)",
        "url": "https://auchd.environment.gov.au/",
        "status": "unavailable_http_502",
        "reason": "Returned HTTP 502 Bad Gateway during live access audit (2026-12-15); not bypassed.",
    },
    {
        "portal": "South Australia Open Data (data.sa.gov.au shipwrecks)",
        "url": "https://data.sa.gov.au/data/api/3/action/package_show?id=c1bbaf0c-a2d9-4cbd-85b4-bf4765076296",
        "status": "blocked_http_403_respected",
        "reason": "Returned HTTP 403 WAF to automated client; strictly respected without bypass.",
    },
    {
        "portal": "Western Australia CKAN (catalogue.data.wa.gov.au)",
        "url": "https://catalogue.data.wa.gov.au/api/3/action/package_search?q=shipwreck",
        "status": "blocked_http_403_respected",
        "reason": "CKAN returned HTTP 403 WAF (respected); used official public Landgate SLIP MapServer (WAM-002/WAM-022) instead.",
    },
    {
        "portal": "Wales Coflein HTML Portal (coflein.gov.uk)",
        "url": "https://coflein.gov.uk/en/site/search?type=maritime",
        "status": "blocked_http_403_respected",
        "reason": "Cloudflare challenge HTTP 403 on web UI (respected); used official RCAHMW ArcGIS FeatureServer instead.",
    },
    {
        "portal": "NOAA Legacy AWOIS MapServer (wrecks.nauticalcharts.noaa.gov / gis.charttools.noaa.gov)",
        "url": "https://gis.charttools.noaa.gov/arcgis/rest/services/public_wrecks/Wrecks_And_Obstructions/MapServer",
        "status": "retired_http_500_502",
        "reason": "Retired by NOAA (HTTP 500 service not started / TLS mismatch); used official MarineCadastre federal archive via Internet Archive.",
    },
    {
        "portal": "Marine Scotland Maps (maps.marine.gov.scot)",
        "url": "https://maps.marine.gov.scot/arcgis/rest/services",
        "status": "unavailable_http_502",
        "reason": "Returned HTTP 502 Bad Gateway; used official HES INSPIRE Canmore_Points.zip instead.",
    },
    {
        "portal": "Queensland Spatial GIS Cultural Heritage",
        "url": "https://spatial-gis.information.qld.gov.au/arcgis/rest/services/Boundaries/CulturalHeritage/MapServer",
        "status": "restricted_token_499_respected",
        "reason": "Returned ArcGIS error 499 Token Required; strictly respected without bypass.",
    },
    {
        "portal": "Sweden Riksantikvarieambetet KMR WFS (pub.raa.se)",
        "url": "https://pub.raa.se/visning/lamningar_v1/wfs",
        "status": "unavailable_service_unavailable",
        "reason": "Returned OWS ServiceUnavailable during live audit.",
    },
    {
        "portal": "Wales DataMapWales WFS (datamap.gov.wales)",
        "url": "https://datamap.gov.wales/geoserver/ows",
        "status": "timeout",
        "reason": "Timed out (>20s) on WFS GetCapabilities; official RCAHMW ArcGIS FeatureServer succeeded cleanly.",
    },
]
