"""Find licensed views outside previous samples for unillustrated map entries."""

import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

import pandas as pd
import requests

from ..atlas_extra.common import connect
from ..atlas_extra.photos import terms
from ..triage import inventory, license_ok
from ..wikimedia_http import lock, media

RAW = Path("data/raw/album")
OUT = Path("data/processed/album")
LIGHT = r"(?i)lighthouse|light house|phare|faro|farol|leuchtturm|vuurtoren|fyr|maják|majakka|灯台|등대|маяк|фара|latarnia|deniz feneri|fanale|燈塔|βάρδια|φάρος|light\b|denizfeneri|svjetionik|tuletorn|bāka|등표|mayak|viti"
EXCLUDE = r"(?i)interior|inside|fresnel|stair|plaque|map of|stamp\b|grave|diagram|lens\b|chart\b|view from|seen from|taken from|vue du haut|desde el faro|desde o farol|inside|balcony|lantern room|blick vom|plakat|keeper's house|portrait of|lens room"


def stations():
    db = connect()
    a = db.execute("""select a.station_id,a.qid,a.country,a.name,a.members,a.code_conflict,a.lat,a.lon
        from mapped a anti join 'data/processed/atlas_extra/photo_options.parquet' o using(station_id)
        where not a.has_photo order by a.station_id""").df()
    db.close()
    live = {
        row["i"]
        for row in json.loads(Path("web/data/lights.json").read_bytes())["lights"]
    }
    return a[a.station_id.isin(live)]


def prepare():
    a = stations()
    print(
        "Unillustrated by country", len(a), a.country.value_counts().head(18).to_dict()
    )
    x = inventory()
    unique = x.groupby("sha1").qid.transform("nunique").eq(1)
    done = {
        i.stem
        for d in ["commons", "atlas_extra/photos"]
        for i in Path("data/raw", d).rglob("*.img")
    }
    old = set(x[x.sha1.isin(done)].qid)
    x = x[
        license_ok(x)
        & unique
        & ~x.sha1.isin(done)
        & x.mime.isin(["image/jpeg", "image/png"])
        & x.sha1.str.fullmatch("[0-9a-f]{40}", na=False)
        & x.thumburl.notna()
    ]
    q = a[(~a.code_conflict) & (a.members == 1) & a.qid.notna()].merge(
        x, on="qid", validate="1:m"
    )
    print(
        "Candidates", len(q), q.station_id.nunique(), q.origin.value_counts().to_dict()
    )
    q = q[~q.title.str.contains(EXCLUDE) & q.width.ge(500) & q.height.ge(350)].copy()
    q["direct"] = q.origin.eq("P18")
    q["distinct"] = [bool(terms(n) & terms(t)) for n, t in zip(q.name, q.title)]
    q["subject"] = q.title.str.contains(LIGHT)
    q["fresh"] = ~q.qid.isin(old)
    q["score"] = (
        q.direct * 15
        + q.distinct * 6
        + q.subject * 6
        + q.height.ge(q.width) * 3
        + q.width.ge(1200) * 1
        - q.title.str.contains(
            "(?i)panoram|landscape|beach|sunset|night|harbou?r|aerial|geograph|coastguard|storm|pierhead|postcard|wreck|castle|picnic|ferry"
        )
        * 2
    )
    q = q.sort_values(["score", "sha1"], ascending=[False, True]).drop_duplicates(
        "sha1"
    )
    q["priority"] = q.groupby("station_id").cumcount()
    q = q.sort_values(
        ["priority", "fresh", "score", "sha1"], ascending=[True, False, False, True]
    ).reset_index(drop=True)
    one = q[q.priority.eq(0)]
    print(one.groupby(["fresh", "direct", "subject", "distinct"]).size())
    print(one.country.value_counts().head(20).to_dict())
    OUT.mkdir(exist_ok=True, parents=True)
    q.to_parquet(OUT / "queue.parquet", index=False)
    return q


def selected(queue, file):
    choices = pd.read_csv(Path(__file__).with_name(file))
    alt = choices.merge(queue, on=["station_id", "sha1"], validate="1:1")
    if len(alt) != len(choices):
        raise ValueError(f"Missing entries for {file}")
    return alt


def fetch(q):
    (RAW / "photos").mkdir(exist_ok=True, parents=True)
    with lock("media.lock"):
        for i, r in enumerate(q.itertuples()):
            f = RAW / "photos" / (r.sha1 + ".img")
            if f.exists():
                continue
            if urlsplit(r.thumburl).hostname not in {
                "thumb.wikimedia.org",
                "upload.wikimedia.org",
            }:
                raise ValueError("Unexpected media host")
            try:
                media((r, f))
            except requests.HTTPError as e:
                print(r.sha1, e.response.status_code, flush=True)
                if e.response.status_code in (403, 429):
                    raise
            except (ValueError, requests.RequestException) as e:
                print(r.sha1, str(e)[:60])
            if i % 20 == 0:
                print(i, r.name, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", type=int, default=0)
    p.add_argument("--alternatives", action="store_true")
    args = p.parse_args()
    q = prepare()
    if args.fetch:
        fetch(q.head(args.fetch))
    if args.alternatives:
        for file in ("alternatives.csv", "additional.csv"):
            fetch(selected(q, file))
