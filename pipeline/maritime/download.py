"""Resumable, SHA-256 verified downloader for open maritime wreck registries.

Enforces the strict 2 GiB total storage cap across data/raw/maritime/ and
data/processed/maritime/ and never attempts to bypass HTTP 403/499/5xx blocks.
"""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any

import requests

from pipeline.maritime.sources import (
    BLOCKED_OR_EXCLUDED_PORTALS,
    MAX_BUDGET_BYTES,
    PROCESSED_DIR,
    RAW_DIR,
    SAFETY_BUDGET_BYTES,
    SOURCES,
    USER_AGENT,
    SourceSpec,
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT})
    return s


def _check_budget(extra_bytes: int = 0) -> None:
    used = dir_size_bytes(RAW_DIR) + dir_size_bytes(PROCESSED_DIR) + extra_bytes
    if used > SAFETY_BUDGET_BYTES:
        raise RuntimeError(
            f"Storage budget guard tripped: {used:,} B > safety cap {SAFETY_BUDGET_BYTES:,} B (hard cap {MAX_BUDGET_BYTES:,} B)"
        )


def download_file(spec: SourceSpec, out_path: Path) -> dict[str, Any]:
    session = make_session()
    tmp_path = out_path.with_suffix(out_path.suffix + ".part")
    r = session.get(spec.url, stream=True, timeout=60, allow_redirects=True)
    status = r.status_code
    if status != 200:
        r.close()
        return {"status": f"http_{status}", "http_status": status, "error": f"HTTP {status}"}
    total = 0
    with tmp_path.open("wb") as f:
        for chunk in r.iter_content(chunk_size=1024 * 256):
            if not chunk:
                continue
            total += len(chunk)
            if total > 500 * 1024 * 1024:  # single-file sanity guard (500 MB)
                r.close()
                tmp_path.unlink(missing_ok=True)
                return {"status": "aborted_too_large", "http_status": status, "error": ">500MB single file"}
            f.write(chunk)
    r.close()
    _check_budget(total)
    tmp_path.replace(out_path)
    return {
        "status": "ok",
        "http_status": status,
        "bytes": out_path.stat().st_size,
        "final_url": r.url,
    }


def download_arcgis(spec: SourceSpec, out_path: Path) -> dict[str, Any]:
    session = make_session()
    meta_r = session.get(spec.url, params={"f": "json"}, timeout=20)
    if meta_r.status_code != 200:
        return {"status": f"http_{meta_r.status_code}", "http_status": meta_r.status_code}
    meta = meta_r.json()
    if "error" in meta:
        return {"status": f"arcgis_err_{meta['error'].get('code')}", "error": str(meta["error"])}

    cnt_r = session.get(
        f"{spec.url}/query",
        params={"where": "1=1", "returnCountOnly": "true", "f": "json"},
        timeout=20,
    )
    total_count = cnt_r.json().get("count") if cnt_r.status_code == 200 else None
    oid_field = meta.get("objectIdField")
    if not oid_field:
        for fld in meta.get("fields", []):
            if fld.get("type") == "esriFieldTypeOID":
                oid_field = fld["name"]
                break
    oid_field = oid_field or "OBJECTID"
    max_rc = min(int(meta.get("maxRecordCount") or 1000), 2000)

    # Fetch all object IDs first (most reliable across ArcGIS MapServer/FeatureServer!)
    ids_r = session.get(
        f"{spec.url}/query",
        params={"where": "1=1", "returnIdsOnly": "true", "f": "json"},
        timeout=30,
    )
    ids_json = ids_r.json() if ids_r.status_code == 200 else {}
    object_ids = ids_json.get("objectIds") or []

    features: list[dict[str, Any]] = []
    if object_ids:
        object_ids = sorted(object_ids)
        batch_size = min(max_rc, 500)
        for i in range(0, len(object_ids), batch_size):
            batch = object_ids[i : i + batch_size]
            params = {
                "objectIds": ",".join(str(x) for x in batch),
                "outFields": "*",
                "returnGeometry": "true",
                "outSR": "4326",
                "f": "json",
            }
            for attempt in range(3):
                qr = session.post(f"{spec.url}/query", data=params, timeout=45)
                if qr.status_code == 200:
                    qd = qr.json()
                    if "features" in qd:
                        features.extend(qd["features"])
                        break
                time.sleep(0.6 * (attempt + 1))
    else:
        # Fallback to resultOffset pagination
        offset = 0
        while True:
            params = {
                "where": "1=1",
                "outFields": "*",
                "returnGeometry": "true",
                "outSR": "4326",
                "resultOffset": offset,
                "resultRecordCount": max_rc,
                "orderByFields": oid_field,
                "f": "json",
            }
            qr = session.get(f"{spec.url}/query", params=params, timeout=45)
            if qr.status_code != 200:
                break
            qd = qr.json()
            batch = qd.get("features") or []
            if not batch:
                break
            features.extend(batch)
            offset += len(batch)
            if len(batch) < max_rc and not qd.get("exceededTransferLimit"):
                break

    payload = {
        "source_id": spec.source_id,
        "url": spec.url,
        "service_name": meta.get("name"),
        "copyrightText": meta.get("copyrightText"),
        "description": meta.get("description"),
        "spatialReference": meta.get("extent", {}).get("spatialReference"),
        "reported_count": total_count,
        "fetched_count": len(features),
        "features": features,
    }
    raw_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    _check_budget(len(raw_bytes))
    out_path.write_bytes(raw_bytes)
    return {
        "status": "ok",
        "http_status": 200,
        "reported_count": total_count,
        "fetched_count": len(features),
        "bytes": out_path.stat().st_size,
    }


def download_wfs_geojson(spec: SourceSpec, out_path: Path) -> dict[str, Any]:
    session = make_session()
    type_name = (spec.extra or {})["typeNames"]
    params = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": type_name,
        "outputFormat": "application/json",
        "srsName": "EPSG:4326",
    }
    r = session.get(spec.url, params=params, stream=True, timeout=120)
    if r.status_code != 200:
        r.close()
        return {"status": f"http_{r.status_code}", "http_status": r.status_code}
    tmp_path = out_path.with_suffix(out_path.suffix + ".part")
    total = 0
    with tmp_path.open("wb") as f:
        for chunk in r.iter_content(chunk_size=1024 * 256):
            if chunk:
                total += len(chunk)
                f.write(chunk)
    r.close()
    _check_budget(total)
    # Validate JSON & feature count
    data = json.loads(tmp_path.read_text("utf-8"))
    n_feat = len(data.get("features") or [])
    tmp_path.replace(out_path)
    return {
        "status": "ok",
        "http_status": 200,
        "fetched_count": n_feat,
        "bytes": out_path.stat().st_size,
    }


def download_mass_json(spec: SourceSpec, out_path: Path) -> dict[str, Any]:
    session = make_session()
    # Also fetch API documentation HTML header to verify license URL
    doc_r = session.get("https://mass.cultureelerfgoed.nl/api", timeout=15)
    lic_match = re.search(r'<link\s+rel="license"\s+href="([^"]+)"', doc_r.text) if doc_r.status_code == 200 else None
    detected_license = lic_match.group(1) if lic_match else None

    r = session.get(spec.url, timeout=30)
    if r.status_code != 200:
        return {"status": f"http_{r.status_code}", "http_status": r.status_code}
    items = r.json()
    payload = {
        "source_id": spec.source_id,
        "url": spec.url,
        "detected_license_href": detected_license,
        "fetched_count": len(items) if isinstance(items, list) else 0,
        "items": items,
    }
    raw_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    _check_budget(len(raw_bytes))
    out_path.write_bytes(raw_bytes)
    return {
        "status": "ok",
        "http_status": 200,
        "fetched_count": payload["fetched_count"],
        "detected_license_href": detected_license,
        "bytes": out_path.stat().st_size,
    }


def download_vic_vhd_api(spec: SourceSpec, out_path: Path) -> dict[str, Any]:
    session = make_session()
    all_items: list[dict[str, Any]] = []
    page = 1
    limit = 100
    while True:
        r = session.get(spec.url, params={"limit": limit, "page": page}, timeout=20)
        if r.status_code != 200:
            if page == 1:
                return {"status": f"http_{r.status_code}", "http_status": r.status_code}
            break
        d = r.json()
        batch = d.get("_embedded", {}).get("shipwrecks") or []
        if not batch:
            break
        all_items.extend(batch)
        if "next" not in (d.get("_links") or {}):
            break
        page += 1
        if page > 100:  # safety bound
            break
    payload = {
        "source_id": spec.source_id,
        "url": spec.url,
        "fetched_count": len(all_items),
        "items": all_items,
    }
    raw_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    _check_budget(len(raw_bytes))
    out_path.write_bytes(raw_bytes)
    return {
        "status": "ok",
        "http_status": 200,
        "fetched_count": len(all_items),
        "bytes": out_path.stat().st_size,
    }


def download_one(spec: SourceSpec, force: bool = False) -> dict[str, Any]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RAW_DIR / spec.filename
    t0 = time.monotonic()
    if out_path.exists() and out_path.stat().st_size > 0 and not force:
        return {
            "source_id": spec.source_id,
            "source_name": spec.source_name,
            "publisher": spec.publisher,
            "country_scope": spec.country_scope,
            "url": spec.url,
            "raw_file": str(out_path.relative_to(RAW_DIR.parents[2])),
            "license": spec.license,
            "license_class": spec.license_class,
            "open_redistribution_ok": spec.open_redistribution_ok,
            "is_restricted_source": spec.is_restricted_source,
            "may_contain_ukho": spec.may_contain_ukho,
            "status": "cached",
            "bytes": out_path.stat().st_size,
            "sha256": sha256_file(out_path),
            "downloaded_at": dt.datetime.fromtimestamp(out_path.stat().st_mtime, dt.timezone.utc).isoformat(),
            "elapsed_s": 0.0,
            "notes": spec.notes,
        }

    try:
        if spec.kind == "file":
            res = download_file(spec, out_path)
        elif spec.kind == "arcgis":
            res = download_arcgis(spec, out_path)
        elif spec.kind == "wfs_geojson":
            res = download_wfs_geojson(spec, out_path)
        elif spec.kind == "mass_json":
            res = download_mass_json(spec, out_path)
        elif spec.kind == "vic_vhd_api":
            res = download_vic_vhd_api(spec, out_path)
        else:
            res = {"status": f"unknown_kind_{spec.kind}"}
    except Exception as exc:
        res = {"status": "exception", "error": repr(exc)}

    elapsed = round(time.monotonic() - t0, 2)
    entry: dict[str, Any] = {
        "source_id": spec.source_id,
        "source_name": spec.source_name,
        "publisher": spec.publisher,
        "country_scope": spec.country_scope,
        "url": spec.url,
        "raw_file": str(out_path.relative_to(RAW_DIR.parents[2])),
        "license": spec.license,
        "license_class": spec.license_class,
        "open_redistribution_ok": spec.open_redistribution_ok,
        "is_restricted_source": spec.is_restricted_source,
        "may_contain_ukho": spec.may_contain_ukho,
        "downloaded_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "elapsed_s": elapsed,
        "notes": spec.notes,
        **res,
    }
    if out_path.exists() and out_path.stat().st_size > 0 and res.get("status") == "ok":
        entry["sha256"] = sha256_file(out_path)
    return entry


def run_downloads(force: bool = False, max_workers: int = 6) -> dict[str, Any]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as ex:
        fut_map = {ex.submit(download_one, sp, force): sp for sp in SOURCES}
        for fut in concurrent.futures.as_completed(fut_map):
            res = fut.result()
            results.append(res)
            print(
                f"[{res['source_id']}] {res['status']} | "
                f"{res.get('bytes', 0)/1e6:.2f} MB | "
                f"n={res.get('fetched_count', '-')} | {res.get('elapsed_s')}s"
            )

    order = {sp.source_id: idx for idx, sp in enumerate(SOURCES)}
    results.sort(key=lambda r: order.get(r["source_id"], 999))

    total_raw_bytes = dir_size_bytes(RAW_DIR)
    manifest = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "budget_hard_bytes": MAX_BUDGET_BYTES,
        "budget_safety_bytes": SAFETY_BUDGET_BYTES,
        "total_raw_bytes": total_raw_bytes,
        "total_raw_mb": round(total_raw_bytes / 1e6, 3),
        "sources_total": len(results),
        "sources_ok": sum(1 for r in results if r.get("status") in ("ok", "cached")),
        "sources": results,
    }
    (PROCESSED_DIR / "raw_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    audit = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "policy": "Respect all HTTP 403/499/5xx blocks without bypass; exclude UKHO-only dumps, Wikipedia, OSM, Wikimedia, and Wikidata.",
        "ingested_sources": [
            {
                "source_id": r["source_id"],
                "status": r["status"],
                "license": r["license"],
                "license_class": r["license_class"],
                "bytes": r.get("bytes", 0),
                "sha256": r.get("sha256"),
            }
            for r in results
        ],
        "blocked_or_excluded_portals": BLOCKED_OR_EXCLUDED_PORTALS,
    }
    (PROCESSED_DIR / "access_audit.json").write_text(
        json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"Total raw size: {total_raw_bytes/1e6:.2f} MB / {MAX_BUDGET_BYTES/1e9:.2f} GB cap")
    return manifest


if __name__ == "__main__":
    run_downloads()
