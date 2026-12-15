"""Collect Commons metadata in restartable blocks from already fetched P373 pages."""

import argparse, json, time
from collections import defaultdict
from urllib.parse import parse_qs, urlsplit
from .commons import pairs, records
from .sources import RAW, OUT, write, sha
import pandas as pd

CACHE = OUT / "commons_categories"
OUTPUT = OUT / "commons_p373.parquet"


def inventory():
    groups = defaultdict(set)
    for q, c in pairs(373):
        groups["Category:" + c].add(q)
    links = defaultdict(set)
    seen = set()
    for m in sorted((RAW / "commons/categories").glob("*.meta.json")):
        meta = json.loads(m.read_bytes())
        path = RAW / "commons/categories" / m.name.removesuffix(".meta.json")
        if sha(path) != meta["sha256"]:
            raise ValueError(m)
        cat = parse_qs(urlsplit(meta["url"]).query)["cmtitle"][0]
        seen.add(cat)
        for t in json.loads(path.read_bytes())["query"]["categorymembers"]:
            links[t["title"]].update(groups[cat])
    return links, len(seen), len(groups)


def known():
    frames = [pd.read_parquet(OUT / "commons.parquet")]
    frames.extend(pd.read_parquet(p) for p in sorted(CACHE.glob("*.parquet")))
    return pd.concat(frames, ignore_index=True).drop_duplicates("requested_title")


def snapshot(links, n, total):
    meta = known().drop(columns=["origin", "qid"])
    x = pd.DataFrame(
        [(t, q) for t in sorted(links) for q in sorted(links[t])],
        columns=["requested_title", "qid"],
    )
    d = x.merge(meta, on="requested_title", how="left", validate="m:1", indicator=True)
    d["origin"] = "P373"
    d["requested"] = d.pop("_merge").eq("both")
    d.to_parquet(OUTPUT.with_suffix(".part"), compression="zstd", index=False)
    OUTPUT.with_suffix(".part").replace(OUTPUT)
    r = dict(
        categories_seen=n,
        categories=total,
        titles=len(links),
        associations=len(d),
        requested=int(d.requested.sum()),
        found=int(d.sha1.count()),
        qids=int(d.qid.nunique()),
    )
    write(OUTPUT.with_suffix(".json"), r)
    print(r, flush=True)


def collect(follow=False):
    CACHE.mkdir(exist_ok=True)
    while True:
        links, n, total = inventory()
        snapshot(links, n, total)
        have = set(known().requested_title)
        todo = sorted(links.keys() - have)
        if not todo:
            if n >= total or not follow:
                return
            time.sleep(30)
            continue
        # A single sequential API stream. Limit counts and encoded query length.
        import hashlib
        from urllib.parse import quote

        done = 0
        while todo and done < 5000:
            rows = []
            while (
                todo
                and len(rows) < 50
                and (not rows or len(quote("|".join(rows + [todo[-1]]))) <= 6000)
            ):
                rows.append(todo.pop())
            try:
                data = list(records({t: [(None, "P373")] for t in rows}, rows))
            except (OSError, ValueError):
                snapshot(links, n, total)
                raise
            if len(data) != len(rows):
                raise ValueError("Lost metadata rows")
            name = hashlib.sha256(json.dumps(rows).encode()).hexdigest()
            result = CACHE / (name + ".parquet")
            pd.DataFrame(data).to_parquet(
                result.with_suffix(".tmp"), compression="zstd", index=False
            )
            result.with_suffix(".tmp").replace(result)
            done += len(rows)


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--follow", action="store_true")
    a.add_argument("--snapshot", action="store_true")
    args = a.parse_args()
    if args.snapshot:
        snapshot(*inventory())
    else:
        collect(args.follow)
