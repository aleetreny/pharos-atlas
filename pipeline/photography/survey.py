"""Seek Commons photographs near *all* unmapped subjects, without using OSM.

The candidates below require visual review and a separate identity check.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import numpy as np
import pandas as pd

from ..album.build import EXCLUDE, LIGHT, terms
from ..commons import API, FIELDS, META, text
from ..triage import license_ok
from ..wikimedia_http import action, media
from .geodata import OUT, RAW, atlas

SUBJECT = re.compile(
    LIGHT
    + r"|balise|baliza|fjärd.*fyr|linjataulu|linjaloisto|loisto|leuchfeuer|båk|bake\b|beacon|fyrlykta|lygte|fyren|majak|灯標|海角燈|燈台|путевой знак|svetilnik|fyrhus|leading mark|灯光|pharus|燈標"
)
BANNED = re.compile(
    EXCLUDE
    + r"|replica|miniature|model of|gravure|postcard|mapa |drawing|stamp |stamps|etching|painting|croquis|engraving|illustration|watercolour|_icon|cartoon|logo"
)
SITES = {r["i"]: r for r in atlas()}
SALT = Path("research/validation/recovery_057_targets.csv")


def prior():
    used = {
        p.stem
        for x in ("commons/thumbs", "album/photos", "atlas_extra/photos")
        for p in Path("data/raw", x).rglob("*.img")
    }
    if SALT.exists():
        used.update(pd.read_csv(SALT).sha1)
    return used


def targets():
    # The discovery cohort stays reproducible after the new pictures go live.
    ids = {
        k
        for p in Path("web/data/details").glob("*.json")
        for k, row in json.loads(p.read_bytes()).items()
        if "photo" not in row or row["photo"].get("survey")
    }
    s = pd.read_parquet(
        "data/processed/release/global/stations.parquet",
        columns=["station_id", "members", "code_conflict"],
    )
    return ids & set(s.loc[s.members.eq(1) & ~s.code_conflict, "station_id"])


def batches(q):
    for i in range(0, len(q), 50):
        yield q[i : i + 50]


def request(pages, folder="metadata"):
    url = API + urlencode(
        {
            "action": "query",
            "format": "json",
            "formatversion": 2,
            "maxlag": 5,
            "pageids": "|".join(map(str, pages)),
            "prop": "coordinates|imageinfo",
            "colimit": "max",
            "iiprop": "url|extmetadata|sha1|size|mime",
            "iiextmetadatafilter": FIELDS,
            "iiurlwidth": 500,
        }
    )
    path = RAW / folder / (hashlib.sha256(url.encode()).hexdigest() + ".json")
    return action(path, url, META)


def pool():
    t = pd.read_parquet(OUT / "geotags.parquet")
    return t[t.station_id.isin(targets())].copy()


def intersect(t, title_file):
    df = pd.read_csv(
        title_file, sep="\t", names=["page", "title"], quoting=3, keep_default_na=False
    )
    df = df.merge(t, on="page", validate="1:1")
    print(
        "Nearest file by station, before identity / licence / image checks",
        [
            (r, int(df.loc[df.gap <= r, "station_id"].nunique()))
            for r in [50, 100, 250, 500, 1500]
        ],
        flush=True,
    )
    return df


def rank(t):
    t = t.copy()
    t["subject"] = t.title.str.contains(SUBJECT)
    t = t[(t.subject | (t.gap <= 180)) & ~t.title.str.contains(BANNED)].copy()
    tokens = {i: terms(v["n"]) for i, v in SITES.items()}
    t["named"] = [
        bool(terms(title) & tokens[i]) for title, i in zip(t.title, t.station_id)
    ]
    t = t[
        (t.subject | t.named)
        & (t.next_gap > t.gap * 1.5 + 50)
        & ((t.gap < 500) | t.named)
    ].copy()
    t["rank"] = t.named * 3.0 + t.subject * 3.0 - np.log1p(t.gap) * 0.44
    return t.sort_values(["rank", "page"], ascending=[False, True])


def records(path, require_coordinates=True):
    for a in json.loads(path.read_bytes())["query"]["pages"]:
        if (
            a.get("ns") != 6
            or not a.get("imageinfo")
            or (require_coordinates and not a.get("coordinates"))
        ):
            continue
        i = a["imageinfo"][0]
        pos = (a.get("coordinates") or [{}])[0]
        if not i.get("sha1") or not i.get("thumburl"):
            continue
        raw = i.get("extmetadata", {})
        yield dict(
            page=a["pageid"],
            title=a["title"],
            camera_lat=pos.get("lat"),
            camera_lon=pos.get("lon"),
            **{
                k: i.get(k)
                for k in (
                    "sha1",
                    "descriptionurl",
                    "thumburl",
                    "url",
                    "width",
                    "height",
                    "mime",
                )
            },
            **{k: text(raw.get(k, {}).get("value", "")) for k in FIELDS.split("|")},
        )


def shortlist(t):
    paths = [
        p
        for p in sorted((RAW / "metadata").glob("*.json"))
        if not p.name.endswith(".meta.json")
    ]
    a = pd.DataFrame([v for p in paths for v in records(p)])
    if not len(a):
        return a
    a = a.drop_duplicates("page").merge(t, on="page", validate="1:1")
    a = a[
        license_ok(a)
        & a.mime.isin(["image/jpeg", "image/png"])
        & ~a.sha1.isin(prior())
        & a.sha1.str.fullmatch("[a-f0-9]{40}")
        & ((a.lat - a.camera_lat).abs() < 0.00001)
        & ((a.lon - a.camera_lon).abs() < 0.00001)
        & (a.width >= 400)
        & (a.height >= 300)
    ].copy()
    a = rank(a)
    a["rank"] += a.height.ge(a.width) * 0.6
    a = a.sort_values(["rank", "page"], ascending=[False, True])
    a["name"] = a.station_id.map(lambda i: SITES[i]["n"])
    return a[~a.sha1.duplicated(keep=False)]


def survey(queue, folder="metadata"):
    (RAW / folder).mkdir(exist_ok=True, parents=True)
    for j, b in enumerate(batches(queue)):
        request(b, folder)
        if j % 5 == 0:
            print("metadata", j * 50, len(queue), flush=True)


def photos(t, limit):
    (RAW / "photos").mkdir(exist_ok=True, parents=True)
    a = shortlist(t)
    if not len(a):
        return
    print("licensed", len(a), a.station_id.nunique(), flush=True)
    a.to_parquet(OUT / "candidates.parquet", index=False)
    for j, r in enumerate(a.drop_duplicates("station_id").head(limit).itertuples()):
        path = RAW / "photos" / (r.sha1 + ".img")
        if path.exists():
            continue
        if urlsplit(r.thumburl).hostname not in (
            "thumb.wikimedia.org",
            "upload.wikimedia.org",
        ):
            raise ValueError(r.thumburl)
        media((r, path))
        if not j % 10:
            print(j, r.name, r.title, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--survey", choices=["near", "titles"])
    parser.add_argument("--limit", type=int, default=500)
    parser.add_argument("--photos", type=int, default=0)
    args = parser.parse_args()
    t = pool()
    if args.survey == "near":
        q = (
            t[(t.gap <= 60) & (t.next_gap > 2 * t.gap + 120)]
            .sort_values(["gap", "page"])
            .drop_duplicates("station_id")
        )
        survey(q.page.head(args.limit).tolist())
    if args.survey == "titles":
        q = rank(intersect(t, OUT / "titles.tsv"))
        q["order"] = q.groupby("station_id").cumcount()
        print("eligible for review", q.station_id.nunique(), len(q), flush=True)
        q.to_parquet(OUT / "search.parquet", index=False)
        survey(
            q.sort_values(["order", "rank"], ascending=[True, False], kind="stable")
            .page.head(args.limit)
            .tolist()
        )
    if args.photos:
        photos(t, args.photos)
