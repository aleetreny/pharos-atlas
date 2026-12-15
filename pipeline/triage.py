"""Prefetch only attributed, licensed JPEG or PNG thumbnails. Avoid repeated QIDs in ties."""

from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from urllib.parse import urlsplit
import pandas as pd
import requests
from .sources import OUT, RAW, write
from .wikimedia_http import media, lock


def inventory():
    a = pd.read_parquet(OUT / "commons.parquet")
    p = OUT / "commons_p373.parquet"
    if p.exists():
        q = pd.read_parquet(p)
        a = pd.concat(
            [a, q[q.requested].drop(columns=["requested"])], ignore_index=True
        )
    return a.drop_duplicates(["qid", "origin", "requested_title"])


def license_ok(d):
    return (
        (
            d.LicenseShortName.isin(["Public domain", "CC0"])
            | (
                d.LicenseShortName.str.startswith("CC BY", na=False)
                & d.LicenseUrl.str.startswith(("http://", "https://"), na=False)
            )
        )
        & d.Artist.fillna("").str.strip().ne("")
        & d.Restrictions.fillna("").eq("")
        & d.descriptionurl.notna()
    )


def pool():
    x = inventory()
    x = x[
        license_ok(x)
        & x.mime.isin(["image/jpeg", "image/png"])
        & x.sha1.str.fullmatch(r"[0-9a-f]{40}", na=False)
        & x.thumburl.notna()
    ]
    x = x[x.groupby("sha1").qid.transform("nunique").eq(1)].copy()
    x["is_category"] = x.origin.eq("P373")
    # Category membership is weak evidence. Exclude obvious scans and galleries.
    excluded = x.title.str.contains(
        r"(?i)interior|inside|fresnel|lantern|stair|sunset|aerial|postcard|plaque|panorama|map |stamp |grave|family|memorial|people|night|diagram|painting|drawing|lens |chart|museum|keeper|gravure|view from|tramway|beach at|church"
    )
    x = x[~x.is_category | (~excluded & x.width.ge(720) & x.height.ge(720))]
    x["portrait"] = x.height.ge(x.width)
    x = x.sort_values(
        ["is_category", "portrait", "sha1"], ascending=[True, False, True]
    ).drop_duplicates("sha1")
    x["rank"] = x.groupby("qid").cumcount()
    return x.sort_values(["rank", "is_category", "sha1"]).reset_index(drop=True)


def retrieve(limit, per_site, recovery=False, direct=False):
    folder = RAW / "commons/thumbs"
    folder.mkdir(parents=True, exist_ok=True)
    candidates = pool()
    done = {p.stem for p in folder.glob("*.img")}
    pending = candidates[(candidates["rank"] < per_site) & ~candidates.sha1.isin(done)]
    if direct:
        pending = pending[pending.origin.eq("P18")]
    if recovery:
        t = pd.read_parquet(OUT / "hybrid/triage.parquet")
        # No reviewed or predicted attributes used to choose alternatives. Prefer uncovered stations.
        unserved = set(t.qid) - set(t[t.candidate].qid)
        pending = pending[
            pending["rank"].eq(0) | (pending.is_category & pending.qid.isin(unserved))
        ].drop_duplicates("qid")
    queue = iter(
        [
            (r, folder / (r.sha1 + ".img"))
            for r in pending.head(limit).itertuples()
            if urlsplit(r.thumburl).hostname
            in {"thumb.wikimedia.org", "upload.wikimedia.org"}
        ]
    )
    print(
        "Eligible, cached, queue", len(candidates), len(done), len(pending), flush=True
    )
    failed = {}
    total = 0
    with lock("media.lock"), ThreadPoolExecutor(1) as executor:
        jobs = {}
        while True:
            while len(jobs) < 1:
                job = next(queue, None)
                if not job:
                    break
                jobs[executor.submit(media, job)] = job[0].sha1
            if not jobs:
                break
            for result in wait(jobs, return_when=FIRST_COMPLETED).done:
                item = jobs.pop(result)
                try:
                    if item != result.result():
                        raise ValueError(item)
                    total += 1
                    if total % 250 == 0:
                        print("Saved", total, "failed", len(failed), flush=True)
                except (OSError, ValueError, requests.RequestException) as exc:
                    failed[item] = str(exc)[:160]
                    write(OUT / "thumb_errors.json", failed)
                    if (
                        getattr(getattr(exc, "response", None), "status_code", 0)
                        in (403, 429)
                        or len(failed) > 30
                    ):
                        raise
    print("Saved", total, "failed", len(failed))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=8000)
    parser.add_argument("--per-site", type=int, default=1)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--direct", action="store_true")
    mode.add_argument("--recovery", action="store_true")
    a = parser.parse_args()
    retrieve(a.limit, a.per_site, a.recovery, a.direct)
