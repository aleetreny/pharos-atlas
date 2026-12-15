"""Reconcile reviewed files with their source metadata and release station keys."""

import argparse
import json
from pathlib import Path

import pandas as pd

from ..atlas_extra.gallery import coordinate_sample, distances
from ..commons import pairs
from ..sources import sha
from .build import OUT, RAW, license_ok, prepare, selected
from .galleries import build as galleries
from .nearby import prepare as nearby

REVIEW = Path(__file__).with_name("review.csv")
REPLICA = r"(?i)replica|replika|reproduction|miniature|scale model|diorama"


def positions(q, online=False):
    loc = {}
    for i in range(0, len(q), 25):
        loc.update(coordinate_sample(q.iloc[i : i + 25], online, raw=RAW))
    return distances(q, loc)


def screen(d):
    d = d.copy()
    d["decision"] = d.verdict
    d.loc[d.title.str.contains(REPLICA, na=False), "decision"] = "reject_replica"
    d.loc[d.camera_gap_m.gt(5000), "decision"] = "reject_distance"
    # Without a recognisable title we require corroboration, in addition to the
    # single-site category. Geographic-only candidates get a separate identity review.
    weak = (
        (d.origin == "P373") & ~d.distinct & ~d.camera_gap_m.le(500) & ~d.title_verified
    )
    weak |= (d.origin == "Commons geo") & ~d.title_verified
    d.loc[weak, "decision"] = "reject_identity"
    d.loc[d.verdict == "reject", "decision"] = "reject"
    return d


def verify(d):
    if (
        not d.sha1.is_unique
        or not d.thumb_sha256.is_unique
        or not d.verdict.isin(["exterior", "context", "archive", "reject"]).all()
    ):
        raise ValueError("Review keys or vocabulary")
    if not license_ok(d).all():
        raise ValueError("Missing author or licensing information")
    for r in d.itertuples():
        f = RAW / "photos" / (r.sha1 + ".img")
        meta = json.loads(f.with_name(f.name + ".meta.json").read_bytes())
        if (
            sha(f) != r.thumb_sha256
            or meta["sha256"] != r.thumb_sha256
            or meta["license"] != r.LicenseShortName
            or meta["url"] != r.thumburl
        ):
            raise ValueError(f)


def compile_review(online=False):
    queue = prepare()
    groups = [
        queue.head(510).copy(),
        selected(queue, "alternatives.csv"),
        selected(queue, "additional.csv"),
    ]
    for group in groups:
        group["camera_gap_m"] = positions(group, online)
    q = pd.concat([*groups, nearby()], ignore_index=True)
    cats = pd.DataFrame(pairs(373), columns=["qid", "category"]).drop_duplicates()
    bad = set(cats[cats.duplicated("category", keep=False)].qid)
    votes = pd.read_csv(REVIEW)
    d = votes.merge(q, on=["sha1", "station_id"], validate="1:1", how="left")
    if d.title.isna().any():
        raise ValueError("Unreconciled candidate")
    verify(d)
    names = pd.read_csv(REVIEW.with_name("names.csv"))
    d = d.merge(names, on=["station_id", "sha1"], how="left", validate="1:1")
    d["title_verified"] = d.title_evidence.notna()
    d = screen(d)
    d.loc[d.qid.isin(bad) & d.verdict.ne("reject"), "decision"] = (
        "reject_shared_category"
    )
    old = pd.read_csv("research/validation/recovery_057_targets.csv", usecols=["sha1"])
    d["previously_queued"] = d.sha1.isin(old.sha1)
    d["human_validated"] = False
    d["is_hero"] = False
    d["reviewer"] = "AI visual review"
    d.to_parquet(OUT / "reviewed.parquet", index=False)
    ok = d[d.decision.isin(["context", "archive", "exterior"])].copy()
    ok = (
        ok.assign(order=ok.decision.map({"exterior": 0, "context": 1, "archive": 2}))
        .sort_values(["order", "sha1"])
        .drop_duplicates("station_id")
        .drop(columns="order")
    )
    ok.to_parquet(OUT / "available.parquet", index=False)
    print(d.groupby(["origin", "decision"]).size())
    # Recheck the independently curated local images against the same camera
    # distance gate. Do not change the frozen votes when new metadata disagree.
    local = pd.read_parquet(OUT.parent / "album_local" / "available.parquet")
    local = local.sort_values("station_id").reset_index(drop=True)
    local["commons_gap_m"] = positions(local, online)
    local["excluded_distance"] = local.commons_gap_m.gt(5000)
    local.to_parquet(OUT / "local_screened.parquet", index=False)
    print(
        "Local files with coordinates",
        local.commons_gap_m.count(),
        "over 5 km",
        local.excluded_distance.sum(),
    )
    galleries()
    with (OUT / "SHA256SUMS").open("w") as out:
        for file in [
            "reviewed.parquet",
            "available.parquet",
            "local_screened.parquet",
            "galleries.parquet",
        ]:
            print(sha(OUT / file), file, sep="  ", file=out)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--fetch-coordinates", action="store_true")
    compile_review(p.parse_args().fetch_coordinates)
