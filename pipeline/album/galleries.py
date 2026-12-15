"""External albums, for map entries with no embedded picture. No third-party pixels."""

import json
import re
from pathlib import Path
from urllib.parse import quote

import pandas as pd
from pyproj import Geod

from ..commons import pairs
from .build import EXCLUDE, LIGHT, OUT, connect, inventory, stations

EARTH = Geod(ellps="WGS84")


def clean(name):
    return re.sub(
        r"[^\w]",
        "",
        re.sub(
            r"\b(fyr|fyrplats|fyrar|lighthouse|light|majakk[a]|lykt)\b",
            "",
            name.casefold(),
        ),
    )


def adm(number):
    return str(number).replace("-", ".").strip().upper()


def swedish(a):
    files = sorted(Path("data/raw/national/se_fyrwiki").glob("pages_batch_????.json"))
    pages = {}
    for file in files:
        for p in json.loads(file.read_bytes())["query"]["pages"]:
            if "revisions" not in p:
                continue
            content = p["revisions"][0]["slots"]["main"]["content"]
            # Only link out to whole station pages which identify actual photographs.
            images = [
                line
                for line in content.splitlines()
                if re.search(r"(?i)\[\[(fil|file):[^|]+\.jpe?g\|", line)
                and re.search(r"(?i)\bfoto[: .]+[A-ZÅÄÖ]", line)
                and (
                    ("[[" + p["title"] + "]]").casefold() in line.casefold()
                    or clean(p["title"]) in clean(line.split("|")[0])
                )
            ]
            if images:
                pages["FYRWIKI_" + str(p["pageid"])] = (
                    p["title"],
                    p["pageid"],
                    len(images),
                )
    n = pd.read_parquet("data/processed/national/stations.parquet").query(
        "source=='se_fyrwiki'"
    )
    db = connect()
    entries = db.execute("select station_id,admiralty from mapped").df()
    db.close()
    a = a.merge(entries, validate="1:1")
    a = a[a.country.isin(["SE", "NO", "FI", "DK", "EE", "RU"])].copy()
    aliases = {
        row["i"]: [row["n"], *row.get("z", [])]
        for row in json.loads(Path("web/data/lights.json").read_bytes())["lights"]
    }
    keys = {}
    for r in a.itertuples():
        for name in [r.name] + aliases[r.station_id]:
            if len(clean(name)) >= 3:
                keys.setdefault((r.country, clean(name)), set()).add(r.station_id)
        if pd.notna(r.admiralty):
            keys.setdefault((r.country, "#" + adm(r.admiralty)), set()).add(
                r.station_id
            )
    ids = {r.station_id: r for r in a.itertuples()}
    results = []
    for b in n.itertuples():
        if b.source_id not in pages:
            continue
        _title, num, photos = pages[b.source_id]
        by_name = keys.get((b.country, clean(b.name)), set())
        by_id = (
            keys.get((b.country, "#" + adm(b.adm_id)), set())
            if pd.notna(b.adm_id)
            else set()
        )
        candidates = []
        for sid in sorted(by_id | by_name):
            r = ids[sid]
            gap = EARTH.inv(r.lon, r.lat, b.lon, b.lat)[2]
            if pd.notna(r.admiralty) and pd.notna(b.adm_id) and sid not in by_id:
                continue
            if gap <= (500 if sid in by_id else 200):
                candidates.append(
                    {
                        "station_id": sid,
                        "by": "Fyrwiki",
                        "url": f"https://wiki.fyr.org/index.php?curid={num}",
                        "source_id": b.source_id,
                        "matched_by": ("admiralty" if sid in by_id else "name"),
                        "distance_m": round(gap, 1),
                        "examples": photos,
                    }
                )
        if len(candidates) == 1:
            results.extend(candidates)
    return pd.DataFrame(results).drop_duplicates("station_id", keep=False)


def commons(a):
    # A category link is a route to the collection, never an assertion about any one picture.
    d = pd.DataFrame(pairs(373), columns=["qid", "category"]).drop_duplicates()
    d = d[~d.duplicated("category", keep=False) & ~d.duplicated("qid", keep=False)]
    x = inventory()
    x = x[
        (x.origin == "P373")
        & x.mime.eq("image/jpeg")
        & x.width.ge(500)
        & x.height.ge(350)
        & ~x.title.str.contains(EXCLUDE, na=False)
        & x.title.str.contains(LIGHT, na=False)
    ]
    count = x.groupby("qid").sha1.nunique()
    d = d[d.qid.isin(count[count >= 2].index) & d.category.str.contains(LIGHT)]
    d = a.merge(d, on="qid", validate="m:1")
    return pd.DataFrame(
        [
            {
                "station_id": r.station_id,
                "by": "Wikimedia Commons",
                "url": "https://commons.wikimedia.org/wiki/Category:"
                + quote(r.category.replace(" ", "_"), safe=""),
                "source_id": r.qid,
                "matched_by": "P373",
                "distance_m": None,
                "examples": int(count[r.qid]),
            }
            for r in d.itertuples()
        ]
    )


def official(a):
    # Link to full official records, with neither their text nor any image embedded.
    root = Path("data/processed/regional")
    d = pd.read_parquet(root / "global_station_crossmatch.parquet")
    n = pd.read_parquet(root / "stations.parquet")
    d = d[
        d.source.isin(["in_dgll", "tr_kegm"])
        & d.identity_confirmed
        & d.matched_distance_m.le(250)
        & d.global_station_id.isin(a.station_id)
    ]
    d = d.merge(
        n[["source", "source_id", "raw_file", "url"]],
        on=["source", "source_id"],
        validate="1:1",
    )
    specs = {
        "in_dgll": (
            "DGLL",
            "https://www.dgll.nic.in/DGLL-light-house-location/",
            "/styles/photo_gallery_",
        ),
        "tr_kegm": (
            "KEGM",
            "https://www.kiyiemniyeti.gov.tr/yer-detay/",
            "/Files/Place/Images/",
        ),
    }
    result = []
    for r in d.itertuples():
        by, prefix, pattern = specs[r.source]
        if not r.url.startswith(prefix):
            continue
        src = Path(r.raw_file)
        if r.source == "in_dgll":
            src = src.parent.parent / "pages" / src.with_suffix(".html").name
        images = [
            item
            for item in re.findall(r'(?i)<img[^>]+src="([^"]+)', src.read_text())
            if pattern in item
        ]
        if images:
            result.append(
                {
                    "station_id": r.global_station_id,
                    "by": by,
                    "url": r.url,
                    "source_id": r.source_id,
                    "matched_by": r.corroboration_basis,
                    "distance_m": round(r.matched_distance_m, 1),
                    "examples": len(images),
                    "image": images[0],
                }
            )
    return (
        pd.DataFrame(result)
        .drop_duplicates("station_id", keep=False)
        .drop_duplicates("image", keep=False)
        .drop(columns="image")
    )


def build():
    a = stations()
    a = a[(a.members == 1) & ~a.code_conflict]
    g = (
        pd.concat([swedish(a), official(a), commons(a)], ignore_index=True)
        .drop_duplicates("station_id")
        .sort_values("station_id")
    )
    assert g.url.is_unique
    OUT.mkdir(exist_ok=True, parents=True)
    g.to_parquet(OUT / "galleries.parquet", index=False)
    print(g.groupby(["by", "matched_by"]).size())


if __name__ == "__main__":
    build()
