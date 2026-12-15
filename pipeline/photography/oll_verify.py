"""Check the original JPEG links without archiving photographs. Explicit opt-in."""

import argparse
import hashlib
import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path

import requests

RAW = Path("data/raw/oll")
LOG = RAW / "checks.jsonl"
ROOT = "https://listoflights.org/images/leuchtfeuer/"
SITE = "https://aleetreny.github.io/"
PATH = re.compile(r"[A-Z]\d{4}(?:\.\d+)?/[A-Za-z0-9_-]+\.(?:jpg|JPG)")


def checks():
    if not LOG.exists():
        return {}
    entries = [json.loads(s) for s in LOG.read_text().splitlines()]
    return {r["path"]: r for r in entries}


def probe(session, path):
    if not PATH.fullmatch(path):
        raise ValueError(path)
    with session.get(
        ROOT + path,
        headers={"Range": "bytes=0-2047", "Referer": SITE},
        stream=True,
        allow_redirects=False,
        timeout=15,
    ) as res:
        if res.status_code in (401, 403, 429) or res.status_code >= 500:
            res.raise_for_status()
        prefix = next(res.iter_content(2048), b"")
        size = res.headers.get("Content-Range", "").split("/")[-1]
        if res.status_code == 200:
            size = res.headers.get("Content-Length", "")
        ok = (
            res.status_code in (200, 206)
            and res.headers.get("Content-Type", "").split(";")[0] == "image/jpeg"
            and prefix.startswith(b"\xff\xd8\xff")
            and size.isdecimal()
            and int(size) >= len(prefix) >= 2048
        )
        return {
            "path": path,
            "checked": datetime.now(UTC).isoformat(),
            "status": res.status_code,
            "ok": ok,
            "bytes": int(size) if size.isdecimal() else 0,
            "prefix_sha256": hashlib.sha256(prefix).hexdigest(),
        }


def verify(paths):
    RAW.mkdir(parents=True, exist_ok=True)
    todo = sorted(set(paths) - checks().keys())
    print("Pending", len(todo), flush=True)
    last = 0
    with requests.Session() as client, LOG.open("a", encoding="utf-8") as out:
        client.headers.update(
            {"User-Agent": "PharosAtlas link check (" + SITE + "pharos-atlas/)"}
        )
        for index, path in enumerate(todo, 1):
            # Serial, four short range requests per second at most. No retries
            # against access restrictions. Only the receipt is written to disk.
            time.sleep(max(0, last + 0.25 - time.monotonic()))
            last = time.monotonic()
            receipt = probe(client, path)
            print(json.dumps(receipt), file=out, flush=True)
            if index % 200 == 0 or not receipt["ok"]:
                print(index, path, receipt["status"], receipt["ok"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, help="One relative OLL JPEG path per line")
    verify(parser.parse_args().paths.read_text().splitlines())
