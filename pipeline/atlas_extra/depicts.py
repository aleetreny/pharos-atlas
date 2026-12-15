"""Search only stations not reached via the filtered image inventory; verify the exact P180 statement."""

from hashlib import sha256
from pathlib import Path
from urllib.parse import urlencode

from ..commons import API, FIELDS, META
from ..wikimedia_http import action
from .common import BASE, RAW, connect


def targets():
    db = connect()
    out = db.execute(f"""select a.qid from mapped a anti join '{BASE}/hybrid/triage.parquet' t using(station_id)
    where members=1 and not code_conflict and station_id='wd:'||a.qid
    order by example_light_id is null,range_nm desc nulls last, a.qid""").fetchall()
    db.close()
    return [i[0] for i in out]


def search(ids, **continuation):
    params = dict(
        action="query",
        format="json",
        formatversion=2,
        maxlag=5,
        generator="search",
        gsrnamespace=6,
        gsrlimit=50,
        gsrsearch="haswbstatement:" + "|".join("P180=" + i for i in ids),
        prop="imageinfo|revisions",
        rvslots="mediainfo",
        rvprop="content|ids",
        iiprop="url|extmetadata|sha1|size|mime",
        iiextmetadatafilter=FIELDS,
        iiurlwidth=500,
        **continuation,
    )
    url = API + urlencode(params)
    path = RAW / "depicts" / (sha256(url.encode()).hexdigest() + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    return action(path, url, META), path


def scan(limit):
    import json

    from ..sources import write

    ids = targets()[:limit]
    batches = [ids[:22]] + [ids[n : n + 40] for n in range(22, len(ids), 40)]
    for ix, part in enumerate(batches):
        report = (
            RAW
            / "depicts"
            / ("batch_" + sha256("|".join(part).encode()).hexdigest() + ".index")
        )
        if report.exists() and not json.loads(report.read_bytes())["truncated"]:
            continue
        pages = []
        try:
            data, path = search(part)
        except ValueError as e:
            # The shared client normally requires a query object. Only the exact
            # empty MediaWiki generator result has no query object.
            if str(e) != "{'batchcomplete': True}":
                raise
            data = {"batchcomplete": True}
        if data.get("warnings"):
            raise ValueError(data["warnings"])
        if "query" in data:
            pages.append(str(path))
        while "continue" in data and len(pages) < 12:
            data, path = search(part, **data["continue"])
            if path in map(Path, pages) or data.get("warnings"):
                raise ValueError(path)
            pages.append(str(path))
        write(
            report,
            {"ids": part, "pages": pages, "truncated": bool(data.get("continue"))},
        )
        print(ix, len(part), len(data.get("query", {}).get("pages", [])), flush=True)


def claims(page):
    import json

    rev = page["revisions"][0]
    content = rev["slots"]["mediainfo"]["content"]
    if isinstance(content, str):
        content = json.loads(content)
    ids = set()
    for claim in content.get("statements", {}).get("P180", []):
        if claim.get("rank") == "deprecated":
            continue
        snak = claim.get("mainsnak", {})
        if snak.get("snaktype") == "value":
            ids.add(snak["datavalue"]["value"]["id"])
    return ids


def select():
    import json

    import pandas as pd

    from ..commons import text
    from ..sources import sha
    from ..triage import inventory, license_ok

    db = connect()
    stations = db.execute(
        "select station_id,qid,country,name from mapped where qid is not null"
    ).df()
    existing = set(
        db.execute(f"select sha1 from '{BASE}/hybrid/triage.parquet'").df().sha1
    )
    db.close()
    wanted = set(targets())
    all_qids = set(stations.qid)
    seen = set()
    out = []
    for path in sorted((RAW / "depicts").glob("*.index")):
        batch = json.loads(path.read_bytes())
        if batch["truncated"] or seen.intersection(batch["ids"]):
            raise ValueError(path)
        seen.update(batch["ids"])
        for file in batch["pages"]:
            f = Path(file)
            digest = sha(f)
            if digest != json.loads(Path(file + ".meta.json").read_bytes())["sha256"]:
                raise ValueError(file)
            for page in json.loads(f.read_bytes())["query"]["pages"]:
                if not page.get("revisions") or not page.get("imageinfo"):
                    continue
                ids = claims(page) & all_qids
                if len(ids) != 1 or not ids.intersection(batch["ids"]):
                    continue
                qid = next(iter(ids))
                info = page["imageinfo"][0]
                record = {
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
                details = info["extmetadata"]
                record.update(
                    {
                        k: text(details.get(k, {}).get("value", ""))
                        for k in FIELDS.split("|")
                    }
                )
                out.append(
                    dict(
                        qid=qid,
                        origin="P180",
                        page_id=page["pageid"],
                        revision=page["revisions"][0]["revid"],
                        raw_file=file,
                        raw_sha256=digest,
                        title=page["title"],
                        **record,
                    )
                )
    if seen != wanted:
        raise ValueError("Incomplete P180 search")
    a = pd.DataFrame(out)
    other = inventory()[["qid", "sha1"]]
    pairs = pd.concat([a[["qid", "sha1"]], other], ignore_index=True)
    many = pairs.groupby("sha1").qid.nunique()
    q = a[
        license_ok(a)
        & a.mime.isin(["image/jpeg", "image/png"])
        & a.sha1.str.fullmatch(r"[0-9a-f]{40}", na=False)
        & a.thumburl.notna()
        & a.width.ge(500)
        & a.height.ge(420)
        & ~a.sha1.isin(existing)
        & a.sha1.isin(many[many == 1].index)
    ].copy()
    q["quality"] = (
        (q.height >= q.width) * 2
        + q.title.str.contains(
            r"(?i)lighthouse|phare|farol?|fyr|leuchtturm|[ _]light[ ._-]|majakka|灯台|маяк|maják|灯塔|vuurtoren|svjetionik"
        )
        * 3
        - q.title.str.contains(
            r"(?i)postcard|interior|artwork|stamp|grave|museum|keeper|painting|model |aerial|plaque"
        )
        * 5
    )
    q = q.merge(stations, on="qid", validate="m:1")
    return (
        q.sort_values(["quality", "sha1"], ascending=[False, True])
        .drop_duplicates("sha1")
        .reset_index(drop=True)
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, required=True)
    parser.add_argument("--media", action="store_true")
    args = parser.parse_args()
    scan(args.limit)
    if args.media:
        from .photos import download

        download(select())
