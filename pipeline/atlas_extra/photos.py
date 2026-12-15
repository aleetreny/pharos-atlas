"""Select one new, attributed Commons candidate per unserved mapped station."""

import argparse
import json
import re
import unicodedata
from urllib.parse import urlsplit

from ..sources import sha
from ..triage import pool
from ..wikimedia_http import media
from .common import BASE, RAW, connect


def terms(text):
    tokens = re.findall(
        r"[a-z]{4,}",
        unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode(),
    )
    return set(tokens) - {
        "lighthouse",
        "lighthouses",
        "phare",
        "phares",
        "light",
        "leuchtturm",
        "faro",
        "farol",
        "nord",
        "sud",
        "west",
        "east",
        "point",
        "south",
        "north",
        "cape",
        "island",
        "puerto",
        "port",
        "isla",
        "mare",
        "torre",
        "head",
        "tower",
        "neue",
        "alte",
        "saint",
        "station",
        "harbour",
        "harbor",
        "pier",
    }


def candidates():
    db = connect()
    p = pool()
    db.register("eligible", p)
    db.execute(
        f"create temp view triage as select * from '{BASE}/hybrid/triage.parquet'"
    )
    q = db.execute("""select a.station_id,a.country,a.name,a.example_light_id,p.* from mapped a
        join membership m using(station_id) join eligible p on m.entity_id='wd:'||p.qid
        anti join triage t using(sha1)
        where not a.has_photo and not a.code_conflict and a.members=1 and p.origin='P373'
        and not exists(select 1 from triage t where t.station_id=a.station_id and t.fallback_p18)
        order by a.station_id,p.sha1""").df()
    db.close()
    q = q[
        ~q.title.str.contains(
            r"(?i)engraving|illustration|painting|drawing|detail|storm|boat|view from|pierhead light keeper|château|sunrise|lamp room|restor|scaffold|construct|aerial|interior|fog signal|site of|scenery|signage|sunset| model |keeper|exhibit|looking|beacon and|ruins|destroyed|histor|biolog|foghorn|ferry|wreck|beach|coastguard|moon|garden|harbour entrance|foggy|aquarell|postcard|lantern|geograph.org|steamer|stairs|by air|trolley|foundation|balcony|duplex|wallpaper"
        )
    ]
    q = q.copy()
    q["token_match"] = [bool(terms(n) & terms(t)) for n, t in zip(q.name, q.title)]
    q["photo_score"] = (
        q.token_match * 5
        + q.portrait * 2
        + q.example_light_id.notna() * 2
        + q.title.str.contains(
            "(?i)lighthouse|phare|farol?|fyr|leuchtturm|[ _]light[ ._-]|majakka|灯台|маяк|maják|灯塔|vuurtoren|svjetionik"
        )
        * 2
        + q.height.gt(q.width * 1.1) * 2
        + q.title.str.contains("(?i)crop") * 2
    )
    return (
        q[q.token_match]
        .sort_values(["photo_score", "sha1"], ascending=[False, True])
        .drop_duplicates("station_id")
        .reset_index(drop=True)
    )


def download(q):
    folder = RAW / "photos"
    folder.mkdir(exist_ok=True, parents=True)
    for n, r in enumerate(q.itertuples(), 1):
        p = folder / (r.sha1 + ".img")
        if urlsplit(r.thumburl).hostname not in {
            "thumb.wikimedia.org",
            "upload.wikimedia.org",
        }:
            raise ValueError(r.thumburl)
        if not p.exists():
            media((r, p))
        meta = json.loads(p.with_name(p.name + ".meta.json").read_bytes())
        if sha(p) != meta["sha256"] or meta["url"] != r.thumburl:
            raise ValueError(p)
        if n % 10 == 0 or n == len(q):
            print(n, flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    q = candidates()
    print(len(q), q.photo_score.value_counts().to_dict(), flush=True)
    if args.limit:
        download(q.head(args.limit))
