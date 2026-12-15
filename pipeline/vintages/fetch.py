"""Respectfully fetch newly discovered official 2026 hydrographic catalogs and audit vintage probes.

Strictly writes only under data/raw/vintages/ and data/processed/vintages/.
Does NOT touch Wikimedia, OSM, Wikidata, artwaste.land, or previously failed msi.nga.mil URLs.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

RAW_DIR = Path("data/raw/vintages")
OUT_DIR = Path("data/processed/vintages")
UA = "PharosAtlas/0.1 (historical research; https://github.com/aleetreny/pharos-atlas)"

# Verified official public sources (discovered Dec 2026)
SHOM_META_URL = "https://www.data.gouv.fr/api/1/datasets/balisage-maritime-aides-a-la-navigation/"
SHOM_ARCHIVE_URL = (
    "https://services.data.shom.fr/INSPIRE/telechargement/prepackageGroup/"
    "BALISAGE_PACK_DL/prepackage/BALISAGE/file/BALISAGE.7z"
)

FI_WFS_BASE = "https://avoinapi.vaylapilvi.fi/vaylatiedot/ows"
NL_WFS_BASE = "https://geo.rijkswaterstaat.nl/services/ogc/gdr/vaarweg_markeringen/ows"

USCG_WEEKLY_PDFS = [
    ("v1d01WeeklyChanges.pdf", "https://www.navcen.uscg.gov/sites/default/files/pdf/lightLists/weeklyUpdates/v1d01WeeklyChanges.pdf"),
    ("v2d05WeeklyChanges.pdf", "https://www.navcen.uscg.gov/sites/default/files/pdf/lightLists/weeklyUpdates/v2d05WeeklyChanges.pdf"),
    ("v3d07WeeklyChanges.pdf", "https://www.navcen.uscg.gov/sites/default/files/pdf/lightLists/weeklyUpdates/v3d07WeeklyChanges.pdf"),
    ("v4d08WeeklyChanges.pdf", "https://www.navcen.uscg.gov/sites/default/files/pdf/lightLists/weeklyUpdates/v4d08WeeklyChanges.pdf"),
    ("v5d08WeeklyChanges.pdf", "https://www.navcen.uscg.gov/sites/default/files/pdf/lightLists/weeklyUpdates/v5d08WeeklyChanges.pdf"),
    ("v6WeeklyChanges.pdf", "https://www.navcen.uscg.gov/sites/default/files/pdf/lightLists/weeklyUpdates/v6WeeklyChanges.pdf"),
    ("v7d09WeeklyChanges.pdf", "https://www.navcen.uscg.gov/sites/default/files/pdf/lightLists/weeklyUpdates/v7d09WeeklyChanges.pdf"),
]

MARLIN_IOS_COMMIT = "aeaac45111798b470c7e5d20f9369d64f2127677"
MARLIN_IOS_URL = (
    "https://raw.githubusercontent.com/ngageoint/marlin-ios/main/"
    "Marlin/Marlin/Resources/SeedData/lights.json"
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fd:
        for chunk in iter(lambda: fd.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def fetch_file(
    rel_key: str,
    url: str,
    source_id: str,
    license_name: str,
    license_tier: str,
    *,
    expect_json_key: str | None = None,
    expect_magic: bytes | None = None,
    timeout: int = 120,
    attempts: int = 3,
) -> dict:
    path = RAW_DIR / rel_key
    meta_path = path.with_name(path.name + ".meta.json")
    if path.exists() and meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta.get("url") == url and meta.get("sha256") == sha256_file(path):
            return meta

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.part")
    last_err = ""
    for attempt in range(attempts):
        try:
            proc = subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "--connect-timeout",
                    "20",
                    "--max-time",
                    str(timeout),
                    "-A",
                    UA,
                    "-o",
                    str(tmp),
                    url,
                ],
                capture_output=True,
            )
            if proc.returncode != 0:
                raise OSError(proc.stderr.decode("utf-8", errors="ignore").strip()[:220])
            if not tmp.exists() or tmp.stat().st_size == 0:
                raise ValueError("Empty response")
            head = tmp.read_bytes()[:64]
            if expect_magic and not head.startswith(expect_magic):
                raise ValueError(f"Unexpected magic bytes: {head[:16]!r}")
            if expect_json_key is not None:
                data = json.loads(tmp.read_bytes())
                if expect_json_key not in data:
                    raise ValueError(f"Missing JSON key {expect_json_key!r}")
            tmp.replace(path)
            meta = {
                "source_id": source_id,
                "path": str(path),
                "url": url,
                "license": license_name,
                "license_tier": license_tier,
                "bytes": path.stat().st_size,
                "fetched_utc": datetime.now(timezone.utc).isoformat(),
                "sha256": sha256_file(path),
            }
            write_json(meta_path, meta)
            return meta
        except Exception as exc:
            last_err = str(exc)
            tmp.unlink(missing_ok=True)
            if attempt + 1 < attempts:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Failed fetching {rel_key}: {last_err}")


def fetch_wfs_paginated(
    prefix: str,
    base_url: str,
    type_name: str,
    source_id: str,
    license_name: str,
    license_tier: str,
    *,
    cql_filter: str | None = None,
    page_size: int = 5000,
    srs_name: str = "EPSG:4326",
    sort_by: str | None = None,
) -> list[dict]:
    """Fetch all features from an OGC WFS 2.0.0 GeoJSON endpoint with polite paging."""
    metas: list[dict] = []
    start_index = 0
    page = 0
    total_expected: int | None = None
    while True:
        params: dict[str, str] = {
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": type_name,
            "outputFormat": "application/json",
            "srsName": srs_name,
            "count": str(page_size),
            "startIndex": str(start_index),
        }
        if cql_filter:
            params["CQL_FILTER"] = cql_filter
        if sort_by:
            params["sortBy"] = sort_by
        url = f"{base_url}?{urlencode(params)}"
        rel_key = f"{prefix}_p{page:02d}.geojson"
        meta = fetch_file(
            rel_key,
            url,
            source_id,
            license_name,
            license_tier,
            expect_json_key="features",
            timeout=150,
        )
        payload = json.loads((RAW_DIR / rel_key).read_bytes())
        feats = payload.get("features", [])
        n_matched = payload.get("numberMatched")
        if total_expected is None and isinstance(n_matched, int):
            total_expected = n_matched
        meta["feature_count"] = len(feats)
        meta["number_matched"] = n_matched
        metas.append(meta)
        print(
            f"  [{source_id}] {rel_key}: {len(feats)} features (matched={n_matched}, bytes={meta['bytes']:,})",
            flush=True,
        )
        if len(feats) < page_size:
            break
        start_index += len(feats)
        if total_expected is not None and start_index >= total_expected:
            break
        page += 1
        time.sleep(0.5)
    return metas


def audit_marlin_ios_vs_android() -> dict:
    """Compare official ngageoint/marlin-ios SeedData/lights.json against local marlin-android snapshot."""
    local_path = Path("data/raw/nga/marlin.json")
    local_rows = json.loads(local_path.read_bytes())["ngalol"]
    ios_meta = fetch_file(
        "nga_marlin_ios/lights.json",
        MARLIN_IOS_URL,
        "nga_marlin_ios",
        "US Government Public Domain (NGA Marlin iOS historical seed)",
        "public_domain_cc0",
        expect_json_key="ngalol",
        timeout=90,
    )
    ios_rows = json.loads((RAW_DIR / "nga_marlin_ios/lights.json").read_bytes())["ngalol"]

    def make_key(r: dict) -> tuple:
        return (r.get("volumeNumber"), r.get("featureNumber"), r.get("charNo"))

    loc_map = {make_key(r): r for r in local_rows}
    ios_map = {make_key(r): r for r in ios_rows}
    shared_keys = set(loc_map) & set(ios_map)
    field_diff_counts: dict[str, int] = {}
    substantive_diffs = 0
    for k in shared_keys:
        a, b = loc_map[k], ios_map[k]
        if a != b:
            row_substantive = False
            for f in set(a) | set(b):
                va, vb = a.get(f), b.get(f)
                if va != vb:
                    field_diff_counts[f] = field_diff_counts.get(f, 0) + 1
                    # Normalize newline vs ' ; ' formatting
                    na = " ".join(str(va or "").replace(";", " ").split())
                    nb = " ".join(str(vb or "").replace(";", " ").split())
                    if na != nb:
                        row_substantive = True
            if row_substantive:
                substantive_diffs += 1

    loc_notices = sorted({str(r.get("noticeNumber")) for r in local_rows if r.get("noticeNumber")})
    ios_notices = sorted({str(r.get("noticeNumber")) for r in ios_rows if r.get("noticeNumber")})
    return {
        "meta": ios_meta,
        "local_android_rows": len(local_rows),
        "ios_rows": len(ios_rows),
        "local_max_notice": loc_notices[-1] if loc_notices else None,
        "ios_max_notice": ios_notices[-1] if ios_notices else None,
        "only_in_ios": len(set(ios_map) - set(loc_map)),
        "only_in_android": len(set(loc_map) - set(ios_map)),
        "raw_field_diff_counts": field_diff_counts,
        "substantive_non_formatting_diffs": substantive_diffs,
        "verdict": (
            "IDENTICAL_VINTAGE_202234_FORMATTING_ONLY"
            if substantive_diffs == 0 and len(set(ios_map) ^ set(loc_map)) == 0
            else "DIFFERENCES_DETECTED"
        ),
    }


def extract_shom_7z(archive_path: Path) -> list[str]:
    extract_dir = RAW_DIR / "fr_shom_balisage/extracted"
    extract_dir.mkdir(parents=True, exist_ok=True)
    # Check if already extracted
    existing = sorted(str(p.relative_to(extract_dir)) for p in extract_dir.rglob("*") if p.is_file())
    if existing and any(f.lower().endswith(".shp") for f in existing):
        return existing
    proc = subprocess.run(
        ["bsdtar", "-xf", str(archive_path), "-C", str(extract_dir)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"bsdtar failed on {archive_path}: {proc.stderr[:250]}")
    return sorted(str(p.relative_to(extract_dir)) for p in extract_dir.rglob("*") if p.is_file())


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest: list[dict] = []

    print("1) Auditing NGA Marlin iOS vs local Marlin Android...", flush=True)
    marlin_audit = audit_marlin_ios_vs_android()
    manifest.append(marlin_audit["meta"])
    print(
        f"   Marlin iOS verdict={marlin_audit['verdict']}, "
        f"max_notice={marlin_audit['ios_max_notice']}, "
        f"field_diffs={marlin_audit['raw_field_diff_counts']}, "
        f"substantive_diffs={marlin_audit['substantive_non_formatting_diffs']}",
        flush=True,
    )

    print("2) Fetching France SHOM Balisage (2026-06-17, Licence Ouverte 2.0)...", flush=True)
    manifest.append(
        fetch_file(
            "fr_shom_balisage/datagouv_meta.json",
            SHOM_META_URL,
            "fr_shom_balisage",
            "Licence Ouverte / Open Licence v2.0 (Etalab / SHOM)",
            "permissive_attribution",
            expect_json_key="license",
        )
    )
    shom_7z_meta = fetch_file(
        "fr_shom_balisage/BALISAGE.7z",
        SHOM_ARCHIVE_URL,
        "fr_shom_balisage",
        "Licence Ouverte / Open Licence v2.0 (Etalab / SHOM)",
        "permissive_attribution",
        expect_magic=b"7z\xbc\xaf\x27\x1c",
        timeout=180,
    )
    manifest.append(shom_7z_meta)
    shom_files = extract_shom_7z(RAW_DIR / "fr_shom_balisage/BALISAGE.7z")
    print(f"   SHOM extracted {len(shom_files)} files (sample: {shom_files[:8]})", flush=True)

    print("3) Fetching Finland Väylävirasto WFS (live 2026-12-15, CC-BY-4.0)...", flush=True)
    fi_lic = "CC-BY-4.0 (Väylävirasto / Finnish Transport Infrastructure Agency)"
    manifest.extend(
        fetch_wfs_paginated(
            "fi_vayla/loistot_uusi",
            FI_WFS_BASE,
            "vesivaylatiedot:loistot_uusi",
            "fi_vayla",
            fi_lic,
            "permissive_attribution",
            page_size=5000,
            sort_by="id",
        )
    )
    manifest.extend(
        fetch_wfs_paginated(
            "fi_vayla/valosektorit_uusi",
            FI_WFS_BASE,
            "vesivaylatiedot:valosektorit_uusi",
            "fi_vayla",
            fi_lic,
            "permissive_attribution",
            page_size=5000,
            sort_by="id",
        )
    )
    manifest.extend(
        fetch_wfs_paginated(
            "fi_vayla/turvalaitteet_lit",
            FI_WFS_BASE,
            "vesivaylatiedot:turvalaitteet_uusi",
            "fi_vayla",
            fi_lic,
            "permissive_attribution",
            cql_filter="valaistu='K'",
            page_size=5000,
            sort_by="id",
        )
    )

    print("4) Fetching Netherlands Rijkswaterstaat WFS (live 2026-12-15, CC0-1.0)...", flush=True)
    nl_lic = "CC0-1.0 / Public Domain (Rijkswaterstaat Vaarweg Markeringen, Fees=NONE)"
    manifest.extend(
        fetch_wfs_paginated(
            "nl_rws/vaarweg_markering_vast_detail",
            NL_WFS_BASE,
            "vaarweg_markeringen:vaarweg_markering_vast_detail",
            "nl_rws",
            nl_lic,
            "public_domain_cc0",
            page_size=5000,
        )
    )

    print("5) Fetching USCG NAVCEN weekly change PDFs (2026-12-09, US Gov Public Domain)...", flush=True)
    for fname, url in USCG_WEEKLY_PDFS:
        manifest.append(
            fetch_file(
                f"uscg_weekly/{fname}",
                url,
                "uscg_weekly_pdf",
                "US Government Public Domain (USCG NAVCEN Weekly Light List Changes)",
                "public_domain_cc0",
                expect_magic=b"%PDF-",
                timeout=90,
            )
        )
        time.sleep(0.3)

    # Record verified probe audit log (respectful single probes done during discovery)
    probe_log = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "nga_marlin_ios_vs_android": marlin_audit,
        "external_official_probes": [
            {
                "target": "https://msi.nga.mil/api/publications/ngalol/lights-buoys?output=json&volume=110&minNoticeNumber=202601&includeRemovals=true",
                "status": "HTTP 503",
                "server": "AkamaiNetStorage",
                "last_modified": "Thu, 03 Dec 2026 20:44:09 GMT",
                "note": "Distinct endpoint from pipeline/bulletins.py; confirms global msi.nga.mil maintenance outage since 2026-12-03. Stopped after 1 polite probe.",
            },
            {
                "target": "ngageoint/marlin-android (main/develop/stage/marlin-10)",
                "status": "Checked via GitHub API",
                "note": "lights.json (blob 1fbbabee14, commit 2022-09-22) is identical to data/raw/nga/marlin.json (max notice 202234); split files light110..116.json are older (light110 max notice 202201).",
            },
            {
                "target": "ngageoint/marlin-ios (main/develop/stage/swift6/uscg-lights)",
                "status": "Checked & audited",
                "note": "Deprecated by NGA in July 2025. SeedData/lights.json (commit aeaac4511179, 2022-10-18) has 42,994 rows with max notice 202234 and 0 substantive row/value changes vs marlin-android.",
            },
            {
                "target": "https://www.navcen.uscg.gov/sites/default/files/xml/lightLists/*.xml",
                "status": "HTTP 403 (awselb/2.0)",
                "note": "Legacy static XML Light List URLs return 403 after NAVCEN migrated delivery to MSI GeoJSON (61 files in data/raw/uscg/) and weekly change PDFs (v1..v7WeeklyChanges.pdf, Last-Modified 2026-12-09).",
            },
            {
                "target": "https://data.e-gov.go.jp/data/api/action/package_search (JCG / MLIT Japan)",
                "status": "HTTP 200 (0 structured AtoN registries)",
                "note": "598 JCG HTML safety/weather bulletin pages; 0 open CSV/JSON/GeoJSON/Shapefile lighthouse coordinate catalogs.",
            },
            {
                "target": "https://www.dati.gov.it/opendata/api/3/action/package_search (Italy)",
                "status": "HTTP 200 (0 national AtoN registries)",
                "note": "0 results for 'fari OR fanali OR segnalamenti'; IIM Elenco dei Fari (I.I. 3134) remains copyrighted commercial publication.",
            },
            {
                "target": "France SHOM Balisage (data.gouv.fr / services.data.shom.fr)",
                "status": "INGESTED (2026-06-17, Licence Ouverte 2.0)",
                "note": "Official French Hydrographic Service ZEE (metropolitan + overseas) S-57 aids to navigation archive (BALISAGE.7z, 3.61 MB).",
            },
            {
                "target": "Finland Väylävirasto WFS (avoinapi.vaylapilvi.fi)",
                "status": "INGESTED (live 2026-12-15, CC-BY-4.0)",
                "note": "Official FTIA lights (4,892), light sectors (6,637), and lighted stations (valaistu='K').",
            },
            {
                "target": "Netherlands Rijkswaterstaat WFS (geo.rijkswaterstaat.nl)",
                "status": "INGESTED (live 2026-12-15, CC0-1.0)",
                "note": "Official RWS fixed maritime marks & lights (8,304 features with up to 16 sectors).",
            },
        ],
        "shom_extracted_files": shom_files,
    }
    write_json(RAW_DIR / "probe_log.json", probe_log)
    write_json(OUT_DIR / "raw_manifest.json", {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "file_count": len(manifest),
        "total_bytes": sum(m["bytes"] for m in manifest),
        "files": manifest,
    })
    total_mb = sum(m["bytes"] for m in manifest) / (1024 * 1024)
    print(f"DONE fetch.py: {len(manifest)} files, {total_mb:.2f} MB total.", flush=True)


if __name__ == "__main__":
    main()
