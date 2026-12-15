"""Search native-language Commons titles beyond P18 and P373, keeping camera positions."""

import argparse
import hashlib
import json
import time
from urllib.parse import urlencode

from ..commons import API, FIELDS, META, text
from ..wikimedia_http import action
from .build import RAW

# Each search is bounded and retried from its own cache. Never infer a date from its title.
FIRST_PAGE = [
    "intitle:faro Mexico",
    "intitle:farol Brasil",
    "intitle:lighthouse Philippines",
]
SEARCHES = [
    "intitle:灯台",
    "intitle:등대",
    "intitle:majakka",
    "intitle:fyr",
    "intitle:маяк",
    "intitle:feneri",
    "intitle:mercusuar",
    "intitle:灯塔",
    "intitle:燈塔",
    "intitle:tuletorn",
    "intitle:svjetionik",
    "intitle:φάρος",
    "intitle:fyrlykt",
    "intitle:farol",
    "intitle:faro",
    "intitle:phare",
    "intitle:lighthouse",
    "intitle:fyren",
    "intitle:viti",
    "intitle:denizfeneri",
    "intitle:маяка",
    "intitle:фара",
    "intitle:燈台",
    "intitle:المَنارة",
    "intitle:منارة",
    "intitle:маяки",
    "intitle:灯標",
    "intitle:fyrtårn",
]


def query(term, cursor):
    p = dict(
        action="query",
        format="json",
        formatversion=2,
        maxlag=5,
        generator="search",
        gsrnamespace=6,
        gsrlimit=50,
        gsrsearch=term,
        prop="coordinates|imageinfo",
        colimit="max",
        iiprop="url|extmetadata|sha1|size|mime",
        iiextmetadatafilter=FIELDS,
        iiurlwidth=500,
        **cursor,
    )
    url = API + urlencode(p)
    return url, RAW / "search" / (hashlib.sha256(url.encode()).hexdigest() + ".json")


def scan(rounds):
    (RAW / "search").mkdir(exist_ok=True, parents=True)
    work = {term: {} for term in SEARCHES + FIRST_PAGE}
    for ix in range(rounds):
        for term, cursor in list(work.items()):
            if ix and term in FIRST_PAGE:
                del work[term]
                continue
            url, path = query(term, cursor)
            try:
                d = action(path, url, META)
            except ValueError as exc:
                if "cirrussearch-too-busy-error" in str(exc):
                    print("Search busy, backing off", term, flush=True)
                    del work[term]
                    time.sleep(90)
                    continue
                if str(exc) != "{'batchcomplete': True}":
                    raise
                del work[term]
                continue
            if d.get("warnings"):
                raise ValueError(d["warnings"])
            found = d["query"]["pages"]
            print(
                ix, term, len(found), sum("coordinates" in p for p in found), flush=True
            )
            if "continue" in d:
                work[term] = d["continue"]
            else:
                del work[term]


def records():
    from ..sources import sha

    for path in sorted((RAW / "search").glob("*.json")):
        if path.name.endswith(".meta.json"):
            continue
        meta = json.loads(path.with_name(path.name + ".meta.json").read_bytes())
        if (
            sha(path) != meta["sha256"]
            or hashlib.sha256(meta["url"].encode()).hexdigest() != path.stem
        ):
            raise ValueError(path)
        for page in json.loads(path.read_bytes())["query"]["pages"]:
            if not page.get("imageinfo") or not page.get("coordinates"):
                continue
            c = page["coordinates"][0]
            info = page["imageinfo"][0]
            rights = info.get("extmetadata", {})
            yield dict(
                title=page["title"],
                requested_title=page["title"],
                origin="Commons geo",
                camera_lon=c["lon"],
                camera_lat=c["lat"],
                **{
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
                },
                **{
                    k: text(rights[k]["value"]) if k in rights else None
                    for k in FIELDS.split("|")
                },
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("rounds", type=int)
    scan(p.parse_args().rounds)
