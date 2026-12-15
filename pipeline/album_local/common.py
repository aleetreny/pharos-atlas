"""Read-only loaders, integrity checks, EXIF GPS extraction, and exclusion registries for album_local."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

import pandas as pd
from PIL import Image, ImageOps
from pyproj import Geod

from pipeline.photo_extra.common import (
    ATTRIBUTION_COLS,
    COMMONS_P18,
    COMMONS_P373,
    RELEASE,
    RELEASE_FILES_USED,
    ROOT,
    THUMBS,
    VALIDATION,
    VALIDATION_FILES_USED,
    WIKIDATA,
    all_vetoed_thumb_sha256s,
    license_ok_series,
    load_prior_vetoes,
    load_recovery_057_sha1s,
    load_release_tables,
    load_thumb_meta,
    load_wikidata_categories,
    sha256_file,
    verify_release_anchors,
    write_json_atomic,
)
from pipeline.triage import inventory, license_ok

PKG = Path(__file__).resolve().parent
PROC_OUT = ROOT / "data/processed/album_local"
LOCAL_OUT = ROOT / "_local/album_local"
PHOTO_EXTRA_DIR = ROOT / "data/processed/photo_extra"
ATLAS_EXTRA_DIR = ROOT / "data/processed/atlas_extra"
ATLAS_EXTRA_RAW = ROOT / "data/raw/atlas_extra"
COMMONS_RAW = ROOT / "data/raw/commons"

ALBUM_LOCAL_VERSION = "0.1.0"
SCHEMA_VERSION = "1.0.0"
MAX_CAMERA_GAP_M = 5000

RECOVERY_SUBDIRS = ("recovery_053", "recovery_054", "recovery_056")

SIGLIP_LABELS = {
    0: "a full lighthouse tower outdoors in daylight",
    1: "a close-up of a lantern or lens",
    2: "an interior or a staircase",
    3: "a sign, plaque or inscription",
    4: "a map, drawing or document",
    5: "an old black and white photograph",
    6: "a portrait or group of people",
    7: "a very distant, blurred or obstructed view",
    8: "a buoy or small marine beacon",
    9: "a sunset, silhouette or night view",
}

DECISION_CODES = ("exterior", "context", "archive", "reject")
ADMITTED_DECISIONS = ("exterior", "context", "archive")

VISUAL_REASON_CODES = (
    "ok",
    "small_scale",
    "night_dusk_lit",
    "backlight_weather",
    "partial_crop",
    "obstructed",
    "monochrome_modern",
    "vintage_photo",
    "vintage_postcard",
    "historical_illustration",
    "low_res_legible",
    "station_complex",
    "reject_subject",
    "reject_scale",
    "reject_crop",
    "reject_quality",
    "reject_light",
    "reject_illustration_or_stamp",
    "reject_watermark_or_border",
    "not_evaluated_superseded_by_p18",
)

SUBJECT_NOTES = (
    "tower",
    "beacon",
    "house",
    "caisson",
    "skeletal",
    "ruin",
    "monument",
    "range",
    "building",
    "lantern_crop",
    "lightvessel",
    "platform",
    "bridge_light",
    "illustration",
    "postcard",
    "other",
    "",
)

LINK_STATUS_CODES = (
    "p18_direct_verified",
    "p18_direct_generic_title",
    "p18_direct_mismatch_or_risk",
    "p373_title_corroborated",
    "p373_ambiguous_identity",
    "not_evaluated_superseded_by_p18",
    "not_evaluated_visual_reject",
)

PHOTO_OPTIONS_FIELDS = [
    "station_id",
    "qid",
    "origin",
    "sha1",
    "thumb_sha256",
    "requested_title",
    "title",
    "descriptionurl",
    "url",
    "thumburl",
    "mime",
    "width",
    "height",
    "DateTimeOriginal",
    "Credit",
    "Artist",
    "LicenseShortName",
    "UsageTerms",
    "LicenseUrl",
    "Copyrighted",
    "Restrictions",
    "Attribution",
    "decision",
    "reviewer",
    "previously_queued",
    "link_status",
    "link_note",
    "subject_note",
    "camera_gap_m",
    "cohort",
    "review_id",
    "is_hero",
    "human_validated",
    "fallback_p18",
    "identity_confirmed",
]

_TAG_RE = re.compile(r"<[^>]+>")
_LIC_RE = re.compile(
    r"^(CC BY(-SA)? [1-4]\.\d( [a-z-]+)?|CC0|Public domain)$", re.IGNORECASE
)
_GEOD = Geod(ellps="WGS84")


def plain_text(val: Any) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    s = html.unescape(_TAG_RE.sub(" ", str(val)))
    return " ".join(s.split())


def web_url(val: Any) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    s = str(val).strip()
    if s.startswith("http://"):
        return "https://" + s[7:]
    return s


def web_credit_ok_row(row: dict[str, Any]) -> bool:
    """Mirror web/tools/build_atlas.py credit() + photos_for() checks."""
    page = web_url(row.get("descriptionurl"))
    lic = (
        ""
        if pd.isna(row.get("LicenseShortName"))
        else str(row.get("LicenseShortName") or "").strip()
    )
    if not page.startswith("https://commons.wikimedia.org/"):
        return False
    if not _LIC_RE.match(lic):
        return False
    lurl = web_url(row.get("LicenseUrl"))
    if not lurl and lic.lower() not in ("cc0", "public domain"):
        return False
    by = plain_text(row.get("Attribution")) or plain_text(row.get("Artist"))
    if not by:
        return False
    thumb = web_url(row.get("thumburl"))
    if not thumb.startswith(
        ("https://thumb.wikimedia.org/", "https://upload.wikimedia.org/")
    ):
        return False
    orig = web_url(row.get("url"))
    if not orig.startswith("https://"):
        return False
    if not row.get("width") or not row.get("height"):
        return False
    restr = row.get("Restrictions")
    return not (
        restr is not None
        and not (isinstance(restr, float) and pd.isna(restr))
        and str(restr).strip()
    )


def read_csv_no_na(path: Path) -> pd.DataFrame:
    """Read CSV keeping literal 'NA' (e.g., Namibia ISO-2) as string."""
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def load_frozen_exclusions() -> dict[str, Any]:
    """Load frozen web snapshot targets and exclusion sets captured before parent expansion."""
    target = read_csv_no_na(PKG / "frozen_target_stations.csv")
    po = read_csv_no_na(PKG / "frozen_photo_options.csv")
    web_st = read_csv_no_na(PKG / "frozen_web_photo_stations.csv")
    web_cr = read_csv_no_na(PKG / "frozen_web_credits.csv")

    if len(target) != 11319:
        raise ValueError(f"Expected 11319 frozen target stations, got {len(target)}")
    if len(po) != 780:
        raise ValueError(f"Expected 780 frozen photo_options rows, got {len(po)}")
    if len(web_st) != 3185 or len(web_cr) != 3185:
        raise ValueError(
            f"Expected 3185 frozen web photo rows, got stations={len(web_st)} credits={len(web_cr)}"
        )

    return {
        "target_df": target,
        "target_sids": set(target.station_id),
        "photo_options_df": po,
        "photo_options_sids": set(po.station_id),
        "photo_options_sha1s": set(po.sha1),
        "photo_options_sha256s": set(po.thumb_sha256),
        "web_photo_sids": set(web_st.station_id),
        "web_credit_sha1s": set(web_cr.sha1),
    }


def load_cached_commons_coordinates() -> dict[str, tuple[float, float]]:
    """Load all cached Commons prop=coordinates from data/raw/atlas_extra/coordinates/ (offline)."""
    out: dict[str, tuple[float, float]] = {}
    coord_dir = ATLAS_EXTRA_RAW / "coordinates"
    if not coord_dir.exists():
        return out
    for cf in sorted(coord_dir.glob("*.json")):
        data = json.loads(cf.read_bytes())
        for page in data.get("query", {}).get("pages", []):
            coords = page.get("coordinates")
            if coords and "lat" in coords[0] and "lon" in coords[0]:
                out[str(page["title"])] = (
                    float(coords[0]["lat"]),
                    float(coords[0]["lon"]),
                )
    return out


def _dms_to_dd(dms: Any, ref: str) -> float:
    d, m, s = [float(x) for x in dms]
    val = d + m / 60.0 + s / 3600.0
    if ref in ("S", "W"):
        val = -val
    return val


def inspect_image_file(sha1: str) -> dict[str, Any]:
    """Read PIL mode, EXIF-transposed dimensions, orientation, and any EXIF GPS lat/lon."""
    path = THUMBS / f"{sha1}.img"
    with Image.open(path) as im:
        ex = im.getexif()
        orient = int(ex.get(274, 1)) if ex else 1
        gps_lat: float | None = None
        gps_lon: float | None = None
        if ex and 34853 in ex:
            ifd = ex.get_ifd(34853)
            if ifd and 1 in ifd and 2 in ifd and 3 in ifd and 4 in ifd:
                try:
                    gps_lat = _dms_to_dd(ifd[2], str(ifd[1]))
                    gps_lon = _dms_to_dd(ifd[4], str(ifd[3]))
                except (TypeError, ValueError, ZeroDivisionError):
                    gps_lat, gps_lon = None, None
        mode = im.mode
        transposed = ImageOps.exif_transpose(im)
        w, h = transposed.size
    return {
        "pil_mode": mode,
        "thumb_w": int(w),
        "thumb_h": int(h),
        "exif_orientation": orient,
        "exif_gps_lat": gps_lat,
        "exif_gps_lon": gps_lon,
    }


def geodesic_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    return float(round(_GEOD.inv(lon1, lat1, lon2, lat2)[2]))


def recovery_presence(sha1: str) -> list[str]:
    """Return sorted list of recovery_053/054/056 subdirs also holding this sha1."""
    found = []
    for sub in RECOVERY_SUBDIRS:
        if (COMMONS_RAW / sub / f"{sha1}.img").exists():
            found.append(sub)
    return found


def load_atlas_extra_exclusions() -> dict[str, set[str]]:
    """Collect all prior reviewed/rejected sha1s and distance exclusions from atlas_extra."""
    rev = pd.read_csv(
        ROOT / "pipeline/atlas_extra/category_review.csv",
        dtype=str,
        keep_default_na=False,
    )
    po_json = json.loads(
        (ATLAS_EXTRA_DIR / "photo_options.json").read_text(encoding="utf-8")
    )
    dist_excl = {str(x["sha1"]) for x in po_json.get("distance_exclusions", [])}
    return {
        "category_review_all_sha1s": set(rev.sha1),
        "category_review_reject_sha1s": set(rev.loc[rev.verdict == "reject", "sha1"]),
        "distance_exclusion_sha1s": dist_excl,
    }


__all__ = [
    "ADMITTED_DECISIONS",
    "ALBUM_LOCAL_VERSION",
    "ATLAS_EXTRA_DIR",
    "ATLAS_EXTRA_RAW",
    "ATTRIBUTION_COLS",
    "COMMONS_P18",
    "COMMONS_P373",
    "COMMONS_RAW",
    "DECISION_CODES",
    "LINK_STATUS_CODES",
    "LOCAL_OUT",
    "MAX_CAMERA_GAP_M",
    "PHOTO_EXTRA_DIR",
    "PHOTO_OPTIONS_FIELDS",
    "PKG",
    "PROC_OUT",
    "RECOVERY_SUBDIRS",
    "RELEASE",
    "RELEASE_FILES_USED",
    "ROOT",
    "SCHEMA_VERSION",
    "SIGLIP_LABELS",
    "SUBJECT_NOTES",
    "THUMBS",
    "VALIDATION",
    "VALIDATION_FILES_USED",
    "VISUAL_REASON_CODES",
    "WIKIDATA",
    "all_vetoed_thumb_sha256s",
    "geodesic_m",
    "inspect_image_file",
    "inventory",
    "license_ok",
    "license_ok_series",
    "load_atlas_extra_exclusions",
    "load_cached_commons_coordinates",
    "load_frozen_exclusions",
    "load_prior_vetoes",
    "load_recovery_057_sha1s",
    "load_release_tables",
    "load_thumb_meta",
    "load_wikidata_categories",
    "plain_text",
    "read_csv_no_na",
    "recovery_presence",
    "sha256_file",
    "verify_release_anchors",
    "web_credit_ok_row",
    "web_url",
    "write_json_atomic",
]
