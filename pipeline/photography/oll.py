"""Link OLL photographs by source identity and geography, keeping the files remote.

Run from the project root. First run --prepare, check the links with oll_verify,
then run without flags. Only --fetch contacts the publisher for catalogue pages.
"""

import argparse
import csv
import hashlib
import json
import re
import time
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from scipy.spatial import cKDTree

from .geodata import EARTH, atlas, xyz
from .oll_verify import LOG, PATH, RAW, ROOT, SITE, checks

OUT = Path("data/processed/oll")
PAIRS = Path(__file__).with_name("oll_pairs.csv")
REGISTER = Path("data/processed/release/global/stations.parquet")
HOST = "https://listoflights.org"
TOTAL = 18674  # Frozen author index, December 2026. Review a changed census.
FILES = {
    "lights.kml": "/leuchtfeuer/kml?query=all&image=1",
    "01.html": "/copyright?id=80&per-page=1000",
}
for n in range(2, 20):
    FILES[f"{n:02d}.html"] = f"/copyright/index?id=80&per-page=1000&page={n}"


def fetch():
    RAW.mkdir(parents=True, exist_ok=True)
    with requests.Session() as client:
        client.headers["User-Agent"] = (
            f"PharosAtlas geographic photo index ({SITE}pharos-atlas/)"
        )
        for name, url in FILES.items():
            dest = RAW / name
            if dest.exists():
                continue
            resp = client.get(HOST + url, timeout=240, allow_redirects=False)
            resp.raise_for_status()
            if resp.status_code != 200:
                raise ValueError(url)
            tmp = dest.with_suffix(".part")
            tmp.write_bytes(resp.content)
            tmp.replace(dest)
            time.sleep(1)


def index():
    # The KML also contains withdrawn lights and other photographers. Require
    # code, detail page AND the exact thumbnail in the current OLL author index.
    links = {}
    for name in FILES:
        if not name.endswith(".html"):
            continue
        page = (RAW / name).read_text(encoding="utf-8")
        if "Bildnachweis - OLL" not in page:
            raise ValueError(name)
        for row in re.findall(r'<tr data-key=".*?</tr>', page, re.DOTALL):
            code_link = re.search(r'/leuchtfeuer/detail\?id=(\d+)">([^<]+)</a>', row)
            key, code = code_link.groups()
            photo = re.search(r'href="([^"]+)" rel="shadowbox"', row)[1]
            thumb = re.search(r'<img [^>]*src="([^"]+)"', row)[1]
            if not (
                photo.startswith(ROOT + code + "/")
                and photo == thumb.replace("/thumb/", "/")
                and "/thumb/" in thumb
            ):
                raise ValueError(code)
            if code in links:
                raise ValueError(f"Ambiguous code {code}")
            links[code] = (key, thumb, photo.removeprefix(ROOT))
    if len(links) != TOTAL:
        raise ValueError("Incomplete or changed author index")
    return links


def positions(links):
    points = {}
    kml = (RAW / "lights.kml").read_text(encoding="utf-8")
    if not kml.rstrip().endswith("</kml>"):
        raise ValueError("Truncated position file")
    for row in re.findall(r"<Placemark>(.*?)</Placemark>", kml, re.DOTALL):
        code = re.search(r"<name>(.*?)</name>", row)[1].strip()
        if code in points:
            if points[code]["digest"] != hashlib.sha256(row.encode()).hexdigest():
                raise ValueError(f"Conflicting positions for {code}")
            continue
        lon, lat = map(
            float, re.search(r"<coordinates>([^<]+)</coordinates>", row)[1].split(",")
        )
        point = {
            "code": code,
            "lon": lon,
            "lat": lat,
            "digest": hashlib.sha256(row.encode()).hexdigest(),
        }
        points[code] = point
        if code not in links:
            continue
        key, thumb, path = links[code]
        if (
            f'src="{thumb}"' not in row
            or f'href="{HOST}/leuchtfeuer/detail?id={key}"' not in row
            or f'href="{HOST}/site/copyright#OLL">OLL</a>' not in row
            or row.count("copyright#") != 1
        ):
            raise ValueError(f"Author, source or filename changed for {code}")
        title = row.split("<b>Name:</b>")[1].split("<b>Bildnachweis:")[0]
        title = " ".join(
            re.sub("<.*?>", " ", title.replace("<b>Standort:</b>", " ")).split()
        )
        point.update(key=key, path=path, title=title)
    if not links.keys() <= points.keys():
        raise ValueError("Author index absent from KML")
    return pd.DataFrame(points.values())


def nearest(reference, query):
    chord, ix = cKDTree(reference).query(query, k=2)
    distances = 2 * EARTH * np.arcsin(np.minimum(chord / 2, 1))
    return ix[:, 0], distances[:, 0], distances[:, 1]


def match(row, claimed, reviews):
    if row.code_conflict or row.members != 1:
        return "station_conflict"
    if not PATH.fullmatch(row.path):
        return "invalid_path"
    if row.gap > 250 or row.reverse != row.code or row.back_next <= row.gap:
        return "outside_or_ambiguous"
    strong = pd.notna(row.admiralty) and row.code == row.admiralty and row.unique_code
    isolated = row.next >= 1.5 * row.gap + 50
    if strong and isolated:
        return "code"
    if row.back_next <= 2 * row.gap + 12:
        return "crowded"
    if strong and row.gap < 20 and row.next > 2 * row.gap + 10:
        basis = "close"
    elif (
        pd.isna(row.admiralty) and row.code not in claimed and isolated and row.gap < 50
    ):
        basis = "name"
    else:
        return "unresolved"
    # These two groups require explicit agreement of names and light roles.
    evidence = "|".join(
        (row.n, row.title, row.path.replace("/", "/thumb/"), str(row.lat), str(row.lon))
    )
    digest = hashlib.sha256(evidence.encode()).hexdigest()
    if (row.i, row.code, row.key, basis, digest) not in reviews:
        return "unreviewed"
    return basis


def candidates():
    register = pd.read_parquet(
        REGISTER, columns=["station_id", "admiralty", "members", "code_conflict"]
    )
    register["unique_code"] = ~register.admiralty.duplicated(keep=False)
    sites = pd.DataFrame(atlas())[["i", "n", "x", "y", "c"]].merge(
        register, left_on="i", right_on="station_id", how="left", validate="1:1"
    )
    if sites.members.isna().any():
        raise ValueError("Unknown chart station")
    pts = positions(index())
    current = pts[pts.path.notna()].copy()
    at, current["gap"], current["next"] = nearest(
        xyz(sites.y, sites.x), xyz(current.lat, current.lon)
    )
    # The reverse match competes with ALL other lights in the KML, even those
    # outside OLL. A nearby light by another author must not be substituted.
    rev, _, sites["back_next"] = nearest(xyz(pts.lat, pts.lon), xyz(sites.y, sites.x))
    sites["reverse"] = pts.code.values[rev]
    current["i"] = sites.i.values[at]
    result = current.merge(sites, on="i", validate="m:1")
    with PAIRS.open(encoding="utf-8") as f:
        reviews = set(map(tuple, list(csv.reader(f))[1:]))
    claimed = set(register.admiralty.dropna())
    result["basis"] = [match(r, claimed, reviews) for r in result.itertuples()]
    selected = result[result.basis.isin(["code", "close", "name"])].copy()
    if len(reviews) != sum(selected.basis != "code"):
        raise ValueError("Recheck the exceptional pairs against the new source")
    for field in ["station_id", "key", "path", "code"]:
        if not selected[field].is_unique:
            raise ValueError(f"Duplicate {field}")
    return result, selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--prepare", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        fetch()
    OUT.mkdir(parents=True, exist_ok=True)
    pool, selected = candidates()
    pool.to_parquet(OUT / "audit.parquet", index=False, compression="zstd")
    (OUT / "paths.txt").write_text("".join(p + "\n" for p in sorted(selected.path)))
    print(Counter(pool.basis))
    if args.prepare:
        return
    verified = checks()
    missing = set(selected.path) - verified.keys()
    if missing:
        raise ValueError(
            f"Run oll_verify on paths.txt ({len(missing)} checks still missing)"
        )
    rows = {}
    for row in selected.itertuples():
        if not verified[row.path]["ok"]:
            continue
        ref = {"code": row.code, "id": row.key, "file": row.path.split("/")[1]}
        if row.basis == "name":
            ref["named"] = True
        rows[row.i] = ref
    if not rows:
        raise ValueError("No live photographs")
    linked = OUT / "linked.json"
    linked.write_text(json.dumps(rows, sort_keys=True, indent=2) + "\n")
    files = [RAW / name for name in FILES] + [
        LOG,
        PAIRS,
        REGISTER,
        Path("web/data/lights.json"),
        linked,
    ]
    report = {
        "source": HOST + "/site/copyright#OLL",
        "terms": HOST + "/site/imprint",
        "author_index": len(pool),
        "candidates": len(selected),
        "linked": len(rows),
        "basis": dict(Counter(selected[selected.i.isin(rows)].basis)),
        "failed": [p for p in selected.path if not verified[p]["ok"]],
        "sha256": {
            str(f.relative_to(Path.cwd()) if f.is_absolute() else f): hashlib.sha256(
                f.read_bytes()
            ).hexdigest()
            for f in files
        },
    }
    (OUT / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Verified", len(rows))


if __name__ == "__main__":
    main()
