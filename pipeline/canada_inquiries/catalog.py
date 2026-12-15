"""Catalog of the 7 pending Canadian Marine & Fisheries annual reports (1909-1915).

These 7 Sessional Paper No. 21 volumes were already cataloged and had their
metadata.json, _meta.xml, and _djvu.txt downloaded in data/raw/inquiries/volumes/
(see research/inquiries.md and data/processed/inquiries/volume_parse_status.csv),
where they remained in parse_status='pending_column_aware_ocr' with 0 rows emitted.

This module strictly restricts scope to those 7 volumes and enforces:
- Hard cap of 650,000,000 bytes (650 MB decimal) on NEW downloads.
- Zero duplication of files already present in data/raw/inquiries/volumes/ or
  data/raw/archives/volumes/.
- Strict pre-1914 cutoff (incident_date_iso <= '1913-12-31' for primary tables;
  post-1913 and undated/ambiguous-year records isolated in separate tables).
- Honest rights provenance (Canadian Parliamentary Sessional Papers 1909-1915;
  no explicit licenseurl field in IA metadata; access-restricted-item absent).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
PRIOR_INQUIRIES_RAW_DIR = REPO_ROOT / "data" / "raw" / "inquiries" / "volumes"
PRIOR_ARCHIVES_RAW_DIR = REPO_ROOT / "data" / "raw" / "archives" / "volumes"
RAW_DIR = REPO_ROOT / "data" / "raw" / "canada_inquiries"
VOL_DIR = RAW_DIR / "volumes"
PROCESSED_DIR = REPO_ROOT / "data" / "processed" / "canada_inquiries"
LOCAL_DIR = REPO_ROOT / "_local" / "canada_inquiries"
PAGES_DIR = LOCAL_DIR / "pages"
VISION_DIR = LOCAL_DIR / "vision_ocr"

USER_AGENT = (
    "PharosAtlasResearch/0.1 "
    "(historical maritime inquiry extraction; polite non-commercial)"
)
MAX_NEW_DOWNLOAD_BYTES = 650_000_000  # 650 MB decimal hard cap
CUTOFF_YEAR = 1913
CUTOFF_DATE_ISO = "1913-12-31"


@dataclass(frozen=True)
class CanadaVolumeSpec:
    source_id: str
    ia_identifier: str
    transcludes: str
    sessional_year: int
    sessional_volume: str
    report_number: str
    report_period_label: str
    appendix_no_expected: str
    title: str
    rights_class: str
    rights_statement: str
    # File suffixes to fetch ONLY if not already on disk (reuses metadata/_meta/_djvu.txt)
    fetch_roles: tuple[str, ...] = (
        "scandata_xml",
        "page_numbers_json",
        "djvu_xml",
        "pdf",
    )

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["fetch_roles"] = list(self.fetch_roles)
        return d


VOLUMES: tuple[CanadaVolumeSpec, ...] = (
    CanadaVolumeSpec(
        source_id="ca_marine_1909_p21",
        ia_identifier="1909v43i12p21_0579",
        transcludes="n12sessionalpaper43canauoft",
        sessional_year=1909,
        sessional_volume="v43i12p21",
        report_number="41st",
        report_period_label="1907-1908 (fiscal year ended March 31, 1908)",
        appendix_no_expected="17",
        title="Report of the Department of Marine and Fisheries (Marine) for 1908 (Sessional Paper No. 21, 1909)",
        rights_class="public_domain_ca_crown_expired",
        rights_statement=(
            "Public domain parliamentary publication: Canada Sessional Paper No. 21 (1909). "
            "Canadian Crown copyright (50 years from end of publication year, Copyright Act s. 12) "
            "expired 1959; US public domain (pre-1931). IA metadata carries no explicit licenseurl "
            "or possible-copyright-status tag; access-restricted-item is absent. "
            "Digitized by University of Toronto / Internet Archive."
        ),
    ),
    CanadaVolumeSpec(
        source_id="ca_marine_1910_p21",
        ia_identifier="1910v44i11p21_0659",
        transcludes="n11sessionalpaper44canauoft",
        sessional_year=1910,
        sessional_volume="v44i11p21",
        report_number="42nd",
        report_period_label="1908-1909 (fiscal year ended March 31, 1909)",
        appendix_no_expected="16",
        title="Report of the Department of Marine and Fisheries (Marine) for 1908-1909 (Sessional Paper No. 21, 1910; IA title misprints 1908)",
        rights_class="public_domain_ca_crown_expired",
        rights_statement=(
            "Public domain parliamentary publication: Canada Sessional Paper No. 21 (1910). "
            "Canadian Crown copyright expired 1960; US public domain (pre-1931). "
            "IA metadata carries no explicit licenseurl or possible-copyright-status tag; "
            "access-restricted-item is absent. Digitized by University of Toronto / Internet Archive."
        ),
    ),
    CanadaVolumeSpec(
        source_id="ca_marine_1911_p21",
        ia_identifier="1911v45i13p21_0744",
        transcludes="n13sessionalpaper45canauoft",
        sessional_year=1911,
        sessional_volume="v45i13p21",
        report_number="43rd",
        report_period_label="1909-1910 (fiscal year ended March 31, 1910)",
        appendix_no_expected="16",
        title="Report of the Department of Marine and Fisheries (Marine), 1910 (Sessional Paper No. 21, 1911)",
        rights_class="public_domain_ca_crown_expired",
        rights_statement=(
            "Public domain parliamentary publication: Canada Sessional Paper No. 21 (1911). "
            "Canadian Crown copyright expired 1961; US public domain (pre-1931). "
            "IA metadata carries no explicit licenseurl or possible-copyright-status tag; "
            "access-restricted-item is absent. Digitized by University of Toronto / Internet Archive."
        ),
    ),
    CanadaVolumeSpec(
        source_id="ca_marine_1912_p21",
        ia_identifier="1912v46i14p21_0847",
        transcludes="n14sessionalpaper46canauoft",
        sessional_year=1912,
        sessional_volume="v46i14p21",
        report_number="44th",
        report_period_label="1910-1911 (fiscal year ended March 31, 1911)",
        appendix_no_expected="14",
        title="Report of the Department of Marine and Fisheries (Marine), 1910-1911 (Sessional Paper No. 21, 1912)",
        rights_class="public_domain_ca_crown_expired",
        rights_statement=(
            "Public domain parliamentary publication: Canada Sessional Paper No. 21 (1912). "
            "Canadian Crown copyright expired 1962; US public domain (pre-1931). "
            "IA metadata carries no explicit licenseurl or possible-copyright-status tag; "
            "access-restricted-item is absent. Digitized by University of Toronto / Internet Archive."
        ),
    ),
    CanadaVolumeSpec(
        source_id="ca_marine_1913_p21",
        ia_identifier="1913v47i15p21_0943",
        transcludes="n15sessionalpaper47canauoft",
        sessional_year=1913,
        sessional_volume="v47i15p21",
        report_number="45th",
        report_period_label="1911-1912 (fiscal year ended March 31, 1912)",
        appendix_no_expected="12",
        title="Forty-fifth Annual Report of the Department of Marine and Fisheries, 1911-1912 - Marine (Sessional Paper No. 21, 1913)",
        rights_class="public_domain_ca_crown_expired",
        rights_statement=(
            "Public domain parliamentary publication: Canada Sessional Paper No. 21 (1913). "
            "Canadian Crown copyright expired 1963; US public domain (pre-1931). "
            "IA metadata carries no explicit licenseurl or possible-copyright-status tag; "
            "access-restricted-item is absent. Digitized by University of Toronto / Internet Archive."
        ),
    ),
    CanadaVolumeSpec(
        source_id="ca_marine_1914_p21",
        ia_identifier="1914v48i16p21_1031",
        transcludes="n16sessionalpaper48canauoft",
        sessional_year=1914,
        sessional_volume="v48i16p21",
        report_number="46th",
        report_period_label="1912-1913 (fiscal year ended March 31, 1913)",
        appendix_no_expected="9",
        title="Forty-sixth Annual Report of the Department of Marine and Fisheries, 1912-1913 - Marine (Sessional Paper No. 21, 1914)",
        rights_class="public_domain_ca_crown_expired",
        rights_statement=(
            "Public domain parliamentary publication: Canada Sessional Paper No. 21 (1914; "
            "published 1914, note prior inquiries cutoff tags series public_domain_pre1914). "
            "Canadian Crown copyright expired 1964; US public domain (pre-1931). "
            "IA metadata carries no explicit licenseurl or possible-copyright-status tag; "
            "access-restricted-item is absent. Digitized by University of Toronto / Internet Archive."
        ),
    ),
    CanadaVolumeSpec(
        source_id="ca_marine_1915_p21",
        ia_identifier="1915v50i16p21_1119",
        transcludes="n16sessionalpaper50canauoft",
        sessional_year=1915,
        sessional_volume="v50i16p21",
        report_number="47th",
        report_period_label="1913-1914 (fiscal year ended March 31, 1914; strictly filtered to <= 1913-12-31)",
        appendix_no_expected="8",
        title="Forty-seventh Annual Report of the Department of Marine and Fisheries, 1913-1914 - Marine (Sessional Paper No. 21, 1915)",
        rights_class="public_domain_ca_crown_expired",
        rights_statement=(
            "Public domain parliamentary publication: Canada Sessional Paper No. 21 (1915; "
            "published 1915, note prior inquiries cutoff tags series public_domain_pre1914). "
            "Canadian Crown copyright expired 1965; US public domain (pre-1931). "
            "IA metadata carries no explicit licenseurl or possible-copyright-status tag; "
            "access-restricted-item is absent. Digitized by University of Toronto / Internet Archive."
        ),
    ),
)

VOLUME_BY_ID: dict[str, CanadaVolumeSpec] = {v.source_id: v for v in VOLUMES}
VOLUME_BY_IA: dict[str, CanadaVolumeSpec] = {v.ia_identifier: v for v in VOLUMES}
