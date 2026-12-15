"""Rebuild the reviewed supplement and country-by-country photographic needs."""

import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path
from urllib.parse import quote, urlsplit

import pandas as pd

from ..sources import sha
from ..wikimedia_http import media
from .geodata import OUT, RAW
from .names import title_pool
from .survey import SITES, pool, request, shortlist, targets

HERE = Path(__file__).parent
ACCEPTED = {"context", "archive", "exterior"}
REVIEW = HERE / "review.csv"


def verify_metadata(fetch=False):
    if fetch:
        for kind in ("metadata", "title_meta", "photos"):
            (RAW / kind).mkdir(parents=True, exist_ok=True)
    with (HERE / "queries.csv").open() as stream:
        for row in csv.DictReader(stream):
            folder = row["folder"]
            if folder not in ("metadata", "title_meta"):
                raise ValueError(folder)
            path = RAW / folder / row["file"]
            if fetch and not path.exists():
                request([int(i) for i in row["pages"].split("|")], folder)
            if sha(path) != row["sha256"]:
                raise ValueError(f"Changed Commons metadata. Review required: {path}")


def validate(q):
    if not set(q.decision) <= ACCEPTED | {"hold"}:
        raise ValueError("Unknown decision")
    for k in ("page", "sha1", "thumb_sha256"):
        if q[k].isna().any() or q[k].duplicated().any():
            raise ValueError(k)
    if not q.thumb_sha256.str.fullmatch("[0-9a-f]{64}").all():
        raise ValueError("Invalid thumbnail digest")
    accepted = q[q.decision.isin(ACCEPTED)]
    if (
        accepted.station_id.duplicated().any()
        or not set(accepted.station_id) <= targets()
    ):
        raise ValueError("Duplicate or ineligible station")
    if not accepted.loc[accepted.gap.isna(), "full"].eq(True).all():
        raise ValueError("Unlocated file without matching full name")
    if not (
        accepted.next_gap.isna() | (accepted.next_gap > accepted.gap * 1.5 + 50)
    ).all():
        raise ValueError("Ambiguous neighbours")
    return accepted.copy()


def reviewed(fetch=False):
    verify_metadata(fetch)
    votes = pd.read_csv(REVIEW, keep_default_na=False)
    candidates = pd.concat([shortlist(pool()), title_pool()], ignore_index=True)
    q = votes.merge(candidates, on=["page", "sha1", "station_id"], validate="1:1")
    if len(q) != len(votes):
        raise ValueError("Review and source snapshots disagree")
    for r in q.itertuples():
        if urlsplit(r.thumburl).hostname not in (
            "thumb.wikimedia.org",
            "upload.wikimedia.org",
        ):
            raise ValueError(r.thumburl)
        path = RAW / "photos" / (r.sha1 + ".img")
        if fetch and not path.exists():
            media((r, path))
        meta = json.loads(Path(str(path) + ".meta.json").read_bytes())
        if (
            meta["url"] != r.thumburl
            or sha(path) != r.thumb_sha256
            or meta["sha256"] != r.thumb_sha256
        ):
            raise ValueError(f"Image changed, new review required: {r.page}")
    return q


def gaps(accepted):
    # Recompute from each public sheet, counting no off-site gallery or mixed archive as a photo.
    details = {
        i: d
        for f in Path("web/data/details").glob("*.json")
        for i, d in json.loads(f.read_bytes()).items()
    }
    if details.keys() != SITES.keys():
        raise ValueError("Incomplete site index")
    original = {
        i: d["photo"].get("kind", "exterior")
        for i, d in details.items()
        if "photo" in d and not d["photo"].get("survey")
    }
    final = original | dict(zip(accepted.station_id, accepted.decision))
    if len(final) != len(original) + len(accepted):
        raise ValueError("Existing photo replaced")
    missing = {i for i in SITES if i not in final or final[i] == "archive"}
    keys = [
        "station_id",
        "admiralty",
        "nga_id",
        "uscg_id",
        "qid",
        "code_conflict",
        "members",
    ]
    registry = pd.read_parquet(
        "data/processed/release/global/stations.parquet", columns=keys
    )
    # Count possible collisions against the whole registry, including the
    # towers that already have an image or are not displayed on the map.
    registry["unique_admiralty"] = (
        registry.admiralty.notna() & ~registry.admiralty.duplicated(keep=False)
    )
    needs = pd.DataFrame(
        [
            {
                "station_id": i,
                "country": s.get("c"),
                "name": s["n"],
                "lat": s["y"],
                "lon": s["x"],
                "archive": i in final,
                "gallery": details[i].get("gallery", {}).get("url"),
                "sheet": "https://aleetreny.github.io/pharos-atlas/#light="
                + quote(i, safe=""),
            }
            for i, s in SITES.items()
            if i in missing
        ]
    )
    needs = needs.merge(registry, on="station_id", how="left", validate="1:1")
    if needs.members.isna().any():
        raise ValueError("Missing identity")
    needs["identity_review"] = needs.code_conflict | (needs.members != 1)
    needs["match_by_code"] = (
        needs.unique_admiralty
        & ~needs.identity_review
        & needs.admiralty.str.fullmatch(r"[A-Z]\d{4}(?:\.\d+)?", na=False)
    )
    needs = needs.sort_values(["country", "name", "station_id"])
    before = sum(k != "archive" for k in original.values())
    after = len(SITES) - len(missing)
    goal = math.ceil(len(SITES) * 0.9)
    stats = {
        "total": len(SITES),
        "before": before,
        "after": after,
        "illustrations": len(final),
        "target": goal,
        "still_needed": max(0, goal - after),
        "missing": len(missing),
        "identity_review": int(needs.identity_review.sum()),
        "unique_admiralty_for_review": int(needs.match_by_code.sum()),
        "other_keys_required": max(0, goal - after - int(needs.match_by_code.sum())),
        "by_country": dict(Counter(needs.country.fillna("unknown")).most_common()),
    }
    return needs, stats


def build(fetch=False):
    q = reviewed(fetch)
    a = validate(q)
    a["country"] = a.station_id.map(lambda sid: SITES[sid].get("c"))
    a["human_validated"] = False
    a["survey"] = True
    a["review_basis"] = a.gap.notna().map(
        {True: "geographic_candidate", False: "name_candidate"}
    )
    needs, stats = gaps(a)
    stats.update(
        reviewed=len(q),
        decisions=dict(Counter(q.decision)),
        basis=dict(Counter(a.review_basis)),
    )
    a.sort_values("station_id").to_parquet(
        OUT / "available.parquet", index=False, compression="zstd"
    )
    needs.to_parquet(OUT / "requests.parquet", index=False, compression="zstd")
    (OUT / "summary.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2) + "\n"
    )
    (OUT / "SHA256SUMS").write_text(
        "".join(
            f"{sha(OUT / f)}  {f}\n"
            for f in ["available.parquet", "requests.parquet", "summary.json"]
        )
    )
    print({k: v for k, v in stats.items() if k != "by_country"})
    print(list(stats["by_country"].items())[:15])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    build(parser.parse_args().fetch)
