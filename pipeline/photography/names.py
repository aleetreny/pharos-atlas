"""Independent title search, including local aliases and non-geotagged files.

A name, even a globally unique one, is never sufficient proof of identity.
"""

import argparse
import json
import re
import subprocess
import unicodedata
from collections import defaultdict
from urllib.parse import urlsplit

import pandas as pd

from ..triage import license_ok
from ..wikimedia_http import media
from .geodata import INDEX, OUT, RAW, check
from .survey import BANNED, SITES, pool, prior, records, shortlist, survey, targets

# Keep the full dump outside Git. Match raw UTF-8 names too, without relying
# on ASCII transliteration for Japanese/Korean/Greek/Cyrillic.
PATTERN = r":File:.*(lighthouse|light house|phare|faro[ l_\.-]|leuchtturm|vuurtoren|fyr|maják|majakka|灯台|등대|маяк|Маяк|фара|latarnia|deniz feneri|fanale|燈塔|灯塔|Φάρος|φάρος|denizfeneri|svjetionik|tuletorn|bāka|등표|mayak|loisto|leuch[t]?feuer|leiðarviti|feneri|灯標|燈台|燈標|fyrlykta|灯浮標|viti[ ._\-]|luz de |range (front|rear)|leading (lights?|marks?)).*\.(jpeg|jpg|png)$"
STOP = {
    "aerial",
    "approach",
    "at",
    "bank",
    "bay",
    "beach",
    "beacon",
    "breakwater",
    "bridge",
    "building",
    "cabo",
    "canada",
    "canal",
    "cap",
    "cape",
    "casa",
    "castle",
    "central",
    "channel",
    "church",
    "city",
    "cliff",
    "coast",
    "coastguard",
    "control",
    "de",
    "del",
    "der",
    "des",
    "dike",
    "direction",
    "east",
    "eastern",
    "eastward",
    "end",
    "entrance",
    "exit",
    "faro",
    "farol",
    "ferry",
    "flag",
    "former",
    "fort",
    "frame",
    "france",
    "front",
    "fyr",
    "fyren",
    "fyrplats",
    "gate",
    "green",
    "harbor",
    "harbour",
    "head",
    "high",
    "hill",
    "historic",
    "hotel",
    "house",
    "inner",
    "isla",
    "island",
    "islands",
    "isle",
    "italy",
    "japan",
    "jetty",
    "kingdom",
    "lake",
    "land",
    "leading",
    "leuchtfeuer",
    "leuchtturm",
    "light",
    "lighted",
    "lighthouse",
    "lightkeeper",
    "lightkeepers",
    "lights",
    "lightship",
    "lightstation",
    "line",
    "long",
    "lower",
    "main",
    "man",
    "mare",
    "marina",
    "mer",
    "middle",
    "modern",
    "mole",
    "molo",
    "mouth",
    "national",
    "navigation",
    "new",
    "night",
    "north",
    "northern",
    "northward",
    "norway",
    "norwegian",
    "of",
    "offshore",
    "old",
    "outer",
    "park",
    "passage",
    "peninsula",
    "phare",
    "photo",
    "pier",
    "pierhead",
    "platform",
    "point",
    "ponta",
    "port",
    "punta",
    "quay",
    "quayside",
    "range",
    "rear",
    "river",
    "road",
    "rock",
    "rocks",
    "ruins",
    "sailing",
    "saint",
    "sea",
    "seaward",
    "sector",
    "service",
    "shallow",
    "shingle",
    "shoal",
    "shore",
    "side",
    "signal",
    "site",
    "skerry",
    "smoke",
    "sound",
    "south",
    "southern",
    "southward",
    "spit",
    "st",
    "station",
    "strand",
    "sunrise",
    "sunset",
    "sweden",
    "terminal",
    "the",
    "tower",
    "town",
    "united",
    "upper",
    "view",
    "village",
    "vuurtoren",
    "watch",
    "water",
    "west",
    "western",
    "westward",
    "white",
}


def words(title):
    normalized = unicodedata.normalize("NFKD", title.casefold())
    raw = "".join(c for c in normalized if not unicodedata.combining(c))
    raw = re.sub("灯台|燈台|灯塔|燈塔|등대|灯標|燈標", " ", raw)
    raw = re.sub(
        r"(?<=\w)(?:fyr(?:en)?|majakka|loisto|viti|leuchtturm)\b",
        "",
        raw.replace("_", " "),
    )
    return re.findall(r"[^\W\d_]+", raw)


def extract():
    check(INDEX)
    with (
        (OUT / "bytitle.tmp").open("wb") as f,
        subprocess.Popen(
            ["bzip2", "-dc", str(RAW / INDEX)], stdout=subprocess.PIPE
        ) as pipe,
    ):
        subprocess.run(
            ["rg", "-i", "--no-unicode", PATTERN],
            stdin=pipe.stdout,
            stdout=f,
            check=True,
        )
        if pipe.wait():
            raise RuntimeError("bzip2 failed")
    (OUT / "bytitle.tmp").replace(OUT / "bytitle.txt")


def candidates():
    lookup = defaultdict(set)
    for sid, site in SITES.items():
        for n in [site["n"], *site.get("z", [])]:
            keys = tuple(k for k in words(n) if k not in STOP and len(k) > 1)
            if keys and (
                len("".join(keys)) >= 6
                or any(re.search("[一-鿿ぁ-ヿ가-힣]", k) and len(k) >= 3 for k in keys)
            ):
                lookup[keys].add(sid)
    eligible = targets()
    linked = set(pd.read_parquet(OUT / "geotags.parquet", columns=["page"]).page)
    # Avoid duplicating the full photographic inventory or revisiting earlier vetoes.
    blocked = {
        v["pageid"]
        for p in (RAW / "metadata").glob("*.json")
        if not p.name.endswith(".meta.json")
        for v in json.loads(p.read_bytes())["query"]["pages"]
        if "pageid" in v
    }
    unique = {
        k: next(iter(s)) for k, s in lookup.items() if len(s) == 1 and s <= eligible
    }
    first = defaultdict(list)
    for k in unique:
        first[k[0]].append(k)
    matches = []
    with (OUT / "bytitle.txt").open() as f:
        for line in f:
            _, page, name = line.rstrip().split(":", 2)
            page = int(page)
            if page in linked or page in blocked or BANNED.search(name):
                continue
            tok = [
                k
                for k in words(name[5:].rsplit(".", 1)[0])
                if k not in STOP and len(k) > 1
            ]
            ids = {
                unique[k]
                for j, w in enumerate(tok)
                for k in first.get(w, [])
                if tuple(tok[j : j + len(k)]) == k
            }
            if len(ids) != 1:
                continue
            sid = ids.pop()
            matches.append(
                (page, sid, name, len(tok), SITES[sid]["n"], SITES[sid].get("c"))
            )
    q = pd.DataFrame(
        matches, columns=["page", "station_id", "title", "words", "name", "country"]
    )
    q = q.sort_values(["words", "page"]).reset_index(drop=True)
    q.to_parquet(OUT / "bytitle.parquet", index=False)
    print(
        len(q),
        q.station_id.nunique(),
        q.drop_duplicates("station_id").country.value_counts().head(12).to_dict(),
        flush=True,
    )
    return q


def title_pool():
    paths = [
        p
        for p in sorted((RAW / "title_meta").glob("*.json"))
        if not p.name.endswith(".meta.json")
    ]
    info = pd.DataFrame([v for p in paths for v in records(p, False)])
    matches = pd.read_parquet(OUT / "bytitle.parquet")
    a = info.merge(matches, on=["page", "title"], validate="1:1")
    a = a[
        license_ok(a)
        & a.mime.isin(["image/jpeg", "image/png"])
        & ~a.sha1.isin(prior())
        & a.sha1.str.fullmatch("[a-f0-9]{40}")
        & (a.width >= 400)
        & (a.height >= 300)
    ].copy()
    a = a[~a.sha1.duplicated(keep=False)]
    # Photos geolocated elsewhere are especially dangerous name collisions.
    a = a[a.camera_lat.isna() & a.camera_lon.isna()].copy()
    a["named"] = True
    a["subject"] = True
    a["gap"] = float("nan")
    a["next_gap"] = float("nan")
    a["rank"] = a.height.ge(a.width) * 0.5 - a.words * 0.1
    a["full"] = [full_name(n, t) for n, t in zip(a.name, a.title)]
    return a.sort_values(["full", "rank", "page"], ascending=[False, False, True])


def full_name(name, title):
    def key(n):
        return " ".join(words(n))

    name = key(name)
    return len(name) >= 4 and (" " + name + " ") in (" " + key(title[5:-4]) + " ")


def fetch_names():
    other = shortlist(pool())
    known = set(other.station_id)
    q = title_pool()
    q = q[~q.station_id.isin(known) & q.full].drop_duplicates("station_id")
    print("unseen, licensed, full name", len(q), flush=True)
    q.to_parquet(OUT / "title_sample.parquet", index=False)
    for j, r in enumerate(q.itertuples()):
        path = RAW / "photos" / (r.sha1 + ".img")
        if path.exists():
            continue
        if urlsplit(r.thumburl).hostname not in (
            "thumb.wikimedia.org",
            "upload.wikimedia.org",
        ):
            raise ValueError(r.thumburl)
        media((r, path))
        if not j % 20:
            print(j, r.name, flush=True)


if __name__ == "__main__":
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--extract", action="store_true")
    arg.add_argument("--request", action="store_true")
    arg.add_argument("--photos", action="store_true")
    opts = arg.parse_args()
    if opts.extract:
        extract()
    q = candidates()
    if opts.request:
        q["order"] = q.groupby("station_id").cumcount()
        survey(
            q[q.order < 3].sort_values(["order", "words", "page"]).page.tolist(),
            "title_meta",
        )
    if opts.photos:
        fetch_names()
