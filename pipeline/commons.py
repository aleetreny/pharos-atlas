"""Read-only Commons inventory. No harvesting or redistribution without metadata."""

from html import unescape
import argparse
import hashlib
import json
import re
import time
from collections import defaultdict
from urllib.parse import unquote, urlencode, urlsplit

import pandas as pd
from .sources import RAW, OUT, fetch
from .registry import values

API = "https://commons.wikimedia.org/w/api.php?"
META = "Wikimedia Commons, per-file terms"
FIELDS = "Artist|Credit|Attribution|LicenseShortName|LicenseUrl|UsageTerms|Restrictions|Copyrighted|DateTimeOriginal"


def query(kind, **kw):
    url = API + urlencode(
        dict(action="query", format="json", formatversion=2, maxlag=5, **kw)
    )
    key = "commons/" + kind + "/" + hashlib.sha256(url.encode()).hexdigest() + ".json"
    if not (RAW / key).exists():
        time.sleep(1.1)
    path = fetch(key, url, META, "query", attempts=3)
    return json.loads(path.read_bytes())


def pairs(prop):
    for q, row in values(str(prop)):
        yield q, row["v"]["value"]


def names(categories=0):
    linked = defaultdict(list)
    for q, url in pairs(18):
        title = "File:" + unquote(url.split("/Special:FilePath/")[-1]).replace("_", " ")
        linked[title].append((q, "P18"))
    for idx, (q, category) in enumerate(sorted(pairs(373))[:categories]):
        if idx % 100 == 0:
            print(idx, "categories", len(linked), "unique titles", flush=True)
        cursor = {}
        while True:
            page = query(
                "categories",
                list="categorymembers",
                cmtitle="Category:" + category,
                cmtype="file",
                cmlimit=500,
                **cursor,
            )
            for item in page["query"]["categorymembers"]:
                linked[item["title"]].append((q, "P373"))
            cursor = page.get("continue")
            if not cursor:
                break
    return linked


def text(raw):
    return unescape(re.sub("<[^>]*>", " ", raw)).strip()


def records(linked, titles):
    page = query(
        "files",
        titles="|".join(titles),
        prop="imageinfo",
        iiprop="url|extmetadata|sha1|size|mime",
        iiextmetadatafilter=FIELDS,
        iiurlwidth=500,
        redirects=1,
    )["query"]
    redirect = {
        v["from"]: v["to"]
        for key in ("normalized", "redirects")
        for v in page.get(key, [])
    }
    indexed = {item["title"]: item for item in page["pages"]}
    for original in titles:
        title = original
        for _ in range(5):
            title = redirect.get(title, title)
        info = indexed.get(title, {}).get("imageinfo", [{}])[0]
        meta = {k: text(v["value"]) for k, v in info.get("extmetadata", {}).items()}
        attrs = {
            k: info.get(k)
            for k in (
                "sha1",
                "descriptionurl",
                "url",
                "thumburl",
                "mime",
                "width",
                "height",
            )
        }
        for q, origin in linked[original]:
            yield dict(
                qid=q,
                origin=origin,
                requested_title=original,
                title=title,
                **attrs,
                **meta,
            )


def inventory(ncat=0):
    linked = names(ncat)
    # Sort by a content-independent stable hash, keeping the P18 snapshot first.
    direct = {q for q, _ in values("ids")}

    def family(title):
        return min(
            (0 if q in direct else 1) if src == "P18" else 2 for q, src in linked[title]
        )

    titles = sorted(
        linked, key=lambda k: (family(k), hashlib.sha256(k.encode()).digest())
    )
    results = []
    for i in range(0, len(titles), 25):
        chunk = titles[i : i + 25]
        results.extend(records(linked, chunk))
        if i + 25 >= len(titles):
            print(i, len(results), flush=True)
            frame = pd.DataFrame(results)
            path = OUT / "commons.parquet"
            frame.to_parquet(path.with_suffix(".part"), index=False, compression="zstd")
            path.with_suffix(".part").replace(path)


def thumbs(limit):
    images = pd.read_parquet(OUT / "commons.parquet")
    images = images[
        images.mime.isin(["image/jpeg", "image/png"])
        & images.Artist.notna()
        & images.LicenseShortName.notna()
        & images.Restrictions.fillna("").eq("")
    ]
    count = 0
    for row in (
        images.dropna(subset=["thumburl"])
        .drop_duplicates("qid")
        .drop_duplicates("sha1")
        .itertuples()
    ):
        if count >= limit:
            break
        if urlsplit(row.thumburl).hostname not in {
            "upload.wikimedia.org",
            "thumb.wikimedia.org",
        }:
            continue
        key = f"commons/thumbs/{row.sha1}.img"
        if not (RAW / key).exists():
            time.sleep(1.05)
        try:
            fetch(key, row.thumburl, row.LicenseShortName, attempts=1)
            count += 1
        except OSError as err:
            if "429" in str(err):
                print("Rate limit, stopping")
                break
    print("Thumbnails", count)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--categories", type=int, default=0)
    parser.add_argument("--thumbs", type=int)
    parser.add_argument("--list-only", action="store_true")
    args = parser.parse_args()
    if args.list_only:
        from .sources import write

        write(OUT / "commons_titles.json", names(args.categories))
    elif args.thumbs:
        thumbs(args.thumbs)
    else:
        inventory(args.categories)
