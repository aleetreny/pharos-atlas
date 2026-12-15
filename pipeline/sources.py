"""Public snapshots with content validation, pinned request and per-object SHA-256."""

import hashlib
import json
import os
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

RAW = Path("data/raw")
OUT = Path("data/processed")
UA = "PharosAtlas/0.1 (historical research; https://github.com/aleetreny/pharos-atlas)"
NGA_COMMIT = "46a8bb640f5275073bcf34bb700e92c1e2d2098c"
MARLIN = f"https://raw.githubusercontent.com/ngageoint/marlin-android/{NGA_COMMIT}/app/src/main/assets/lights.json"
MSI = "https://www.navcen.uscg.gov"
WD = "https://query.wikidata.org/sparql?"
PROPS = "625 17 571 729 576 18 373 2923 2929 1030 9597 3562 3563 2980 3723 2048 186 462 1419 149 361".split()


def sha(path):
    with path.open("rb") as fd:
        return hashlib.file_digest(fd, "sha256").hexdigest()


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    )
    tmp.replace(path)


def _html_response(path):
    with path.open("rb") as stream:
        return stream.read(100).strip().lower().startswith((b"<!doctype html", b"<html"))


def fetch(key, url, license_id, field=None, *, attempts=3, timeout=120):
    path = RAW / key
    meta = path.with_name(path.name + ".meta.json")
    if path.exists() and meta.exists():
        m = json.loads(meta.read_text())
        if m["url"] == url and m["sha256"] == sha(path):
            return path
        raise ValueError(f"Cache mismatch: {key}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.part")
    for i in range(attempts):
        try:
            p = subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "--connect-timeout",
                    "15",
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
            if p.returncode:
                raise OSError(p.stderr.decode().strip())
            if not tmp.stat().st_size:
                raise ValueError("Empty response")
            if field:
                data = json.loads(tmp.read_bytes())
                if not data.get(field) or data.get("remark"):
                    raise ValueError(
                        f"Incomplete response {key}: {str(data.get('remark'))[:150]}"
                    )
            elif not key.endswith(".html") and _html_response(tmp):
                raise ValueError("HTML instead of data")
            tmp.replace(path)
            write(
                meta,
                dict(
                    path=str(path),
                    url=url,
                    license=license_id,
                    bytes=path.stat().st_size,
                    fetched_utc=datetime.now(timezone.utc).isoformat(),
                    sha256=sha(path),
                ),
            )
            return path
        except (OSError, ValueError) as e:
            tmp.unlink(missing_ok=True)
            print(key, str(e)[:180], flush=True)
            if i + 1 == attempts:
                raise
            time.sleep(3 * 2**i)


def uscg():
    page = fetch("uscg/msi.html", MSI + "/msi", "USCG")
    parts = sorted(
        set(
            re.findall(
                r'href="(/sites/default/files/msi/lightListD\d+_\d+\.geojson)"',
                page.read_text(),
            )
        )
    )
    if not parts:
        raise ValueError("No NAVCEN links")
    print(len(parts), "district parts")

    def part(path):
        return fetch(
            "uscg/" + path.split("/")[-1], MSI + path, "USCG", "features", attempts=5
        )

    with ThreadPoolExecutor(3) as pool:
        files = list(pool.map(part, parts))
    write(RAW / "uscg/index.json", [str(p) for p in files])


def wikidata():
    queries = {
        "ids": "SELECT DISTINCT ?id WHERE { ?id wdt:P31 wd:Q39715 }",
        "labels": 'SELECT ?id ?v WHERE { ?id wdt:P31 wd:Q39715 . ?id rdfs:label ?v FILTER(lang(?v) IN ("en","fr","de","es","sv","it","no","ja","pt","nl","ru","da","fi","pl","zh","ko","el","uk")) }',
    }
    for prop in PROPS:
        queries[prop] = (
            f"SELECT ?id ?v WHERE {{ ?id wdt:P31 wd:Q39715 . ?id wdt:P{prop} ?v }}"
        )
    queries["iso"] = "SELECT ?id ?v WHERE { ?id wdt:P297 ?v }"
    for prop in ("2923", "2929", "2048"):
        queries[prop + "_units"] = (
            f"SELECT ?id ?v ?unit WHERE {{ ?id wdt:P31 wd:Q39715 . ?id p:P{prop} ?s . ?s a wikibase:BestRank ; psv:P{prop} ?quantity . ?quantity wikibase:quantityAmount ?v ; wikibase:quantityUnit ?unit }}"
        )
    queries["date"] = (
        "SELECT ?id ?v ?precision WHERE { ?id wdt:P31 wd:Q39715 ; p:P571 ?s . ?s a wikibase:BestRank ; psv:P571 ?t . ?t wikibase:timeValue ?v ; wikibase:timePrecision ?precision }"
    )
    queries["class"] = "SELECT DISTINCT ?id WHERE { ?id wdt:P31/wdt:P279* wd:Q39715 }"
    queries.update(
        {
            "extra_" + k: v.replace(
                "?id wdt:P31 wd:Q39715",
                "?id wdt:P31/wdt:P279* wd:Q39715 . FILTER NOT EXISTS { ?id wdt:P31 wd:Q39715 }",
            ).replace("} ; p:P571", "} ?id p:P571")
            for k, v in queries.items()
            if k not in {"iso", "class", "ids"}
        }
    )
    for key, q in queries.items():
        try:
            p = fetch(
                "wikidata/" + key + ".json",
                WD + urlencode(dict(query=q, format="json")),
                "CC0",
                "results",
            )
            print(
                key, len(json.loads(p.read_bytes())["results"]["bindings"]), flush=True
            )
        except (OSError, ValueError):
            continue
        if key.startswith("extra_"):
            time.sleep(1)


def osm():
    for key, rule in {
        "tower": '["man_made"="lighthouse"]',
        "type": '["seamark:type"~"^light_(major|minor)$"]',
        "signal": '["seamark:light:character"]',
        "sector": '["seamark:light:1:character"]',
    }.items():
        q = "[out:json][timeout:210];nwr" + rule + ";out center;"
        try:
            host = (
                "overpass.private.coffee"
                if key == "sector"
                else "maps.mail.ru/osm/tools/overpass"
            )
            path = fetch(
                "odbl/" + key + ".json",
                f"https://{host}/api/interpreter?" + urlencode({"data": q}),
                "ODbL-1.0 © OpenStreetMap contributors",
                "elements",
                timeout=240,
                attempts=2,
            )
            print(key, len(json.loads(path.read_bytes())["elements"]), flush=True)
        except (OSError, ValueError):
            continue


def hotham():
    base = "https://zenodo.org/api/records/23674178"
    meta = json.loads(
        fetch("hotham/record.json", base, "Zenodo metadata", "files").read_bytes()
    )
    for row in meta["files"]:
        if row["key"].endswith((".json", ".csv", ".zip")):
            p = fetch(
                "hotham/" + row["key"],
                row["links"]["self"],
                meta["metadata"]["license"]["id"],
            )
            if "md5:" + hashlib.md5(p.read_bytes()).hexdigest() != row["checksum"]:
                raise ValueError(row["key"])


def nga():
    path = fetch("nga/marlin.json", MARLIN, "NGA Marlin seed (historical)", "ngalol")
    if (
        hashlib.sha1(
            f"blob {path.stat().st_size}\0".encode() + path.read_bytes()
        ).hexdigest()
        != "1fbbabee14263b79ffb8e6b252b1775b08914346"
    ):
        raise ValueError("Marlin git blob mismatch")


if __name__ == "__main__":
    import argparse

    tasks = {task.__name__: task for task in (nga, uscg, wikidata, osm, hotham)}
    parser = argparse.ArgumentParser()
    parser.add_argument("tasks", choices=tasks, nargs="+")
    args = parser.parse_args()
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(lambda name: tasks[name](), args.tasks))
