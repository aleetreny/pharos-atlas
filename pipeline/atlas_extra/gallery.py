"""Rebind reviewed images to their authors and check available camera locations."""

import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import urlencode

import pandas as pd
from pyproj import Geod

from ..commons import API, META
from ..sources import sha
from ..triage import inventory, license_ok
from ..wikimedia_http import action
from .common import OUT, RAW, connect
from .depicts import select
from .photos import candidates


def audit_source():
    q = pd.concat([candidates().head(350), select()], ignore_index=True)
    votes = pd.read_csv(Path(__file__).with_name("category_review.csv"))
    if (
        not q.sha1.is_unique
        or not votes.sha1.is_unique
        or not votes.verdict.isin(["exterior", "archive", "context", "reject"]).all()
    ):
        raise ValueError("Review keys or labels")
    d = q.merge(
        votes,
        how="outer",
        on=["sha1", "station_id", "origin"],
        validate="1:1",
        indicator=True,
    )
    if not d._merge.eq("both").all() or not license_ok(d).all():
        raise ValueError("Inventory changed")
    for r in d.itertuples():
        p = RAW / "photos" / (r.sha1 + ".img")
        meta = json.loads(Path(str(p) + ".meta.json").read_bytes())
        if (
            sha(p) != r.thumb_sha256
            or meta["sha256"] != r.thumb_sha256
            or meta["url"] != r.thumburl
            or meta["license"] != r.LicenseShortName
        ):
            raise ValueError(p)
    sites = inventory().groupby("sha1").qid.nunique()
    if set(d.sha1).intersection(sites[sites > 1].index):
        raise ValueError("Ambiguous station")
    return d.drop(
        columns=[
            "_merge",
            "rank",
            "photo_score",
            "quality",
            "portrait",
            "token_match",
            "is_category",
        ]
    )


def coordinate_sample(q, fetch, raw=RAW):
    titles = sorted(set(q.title))
    results = {}
    for start in range(0, len(titles), 25):
        args = {
            "action": "query",
            "format": "json",
            "formatversion": 2,
            "maxlag": 5,
            "prop": "coordinates",
            "titles": "|".join(titles[start : start + 25]),
            "colimit": 50,
        }
        url = API + urlencode(args)
        path = (
            raw / "coordinates" / (hashlib.sha256(url.encode()).hexdigest() + ".json")
        )
        if not fetch and not path.exists():
            raise FileNotFoundError(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = action(path, url, META)
        if "warnings" in data or "continue" in data:
            raise ValueError(path)
        for p in data["query"]["pages"]:
            if "coordinates" in p:
                results[p["title"]] = p["coordinates"][0]
    return results


def distances(q, locations):
    db = connect()
    stations = (
        db.execute("select station_id,lon,lat from mapped").df().set_index("station_id")
    )
    db.close()
    earth = Geod(ellps="WGS84")

    def separation(row):
        if row.title not in locations:
            return None
        c = locations[row.title]
        point = stations.loc[row.station_id]
        return round(
            earth.inv(
                float(point.lon), float(point.lat), float(c["lon"]), float(c["lat"])
            )[2]
        )

    return q.apply(separation, axis=1)


def build(fetch=False):
    q = audit_source()
    locations = coordinate_sample(q[q.verdict != "reject"], fetch)
    q["camera_gap_m"] = distances(q, locations)
    q["far"] = q.camera_gap_m.gt(5000)
    q["decision"] = q.verdict.mask(q.far, "reject_distance")
    q["reviewer"] = "AI visual review"
    # Audit overlap with an abandoned queue. It is never an acquisition source.
    historical = pd.read_csv(
        "research/validation/recovery_057_targets.csv", usecols=["sha1"]
    )
    q["previously_queued"] = q.sha1.isin(historical.sha1)
    q["identity_confirmed"] = False
    q["is_hero"] = False
    q["priority"] = q.decision.map({"exterior": 1, "context": 2, "archive": 3})
    q = q.sort_values(["priority", "sha1"])
    q.to_parquet(OUT / "image_review.parquet", index=False)
    display = q[q.priority.notna()].drop_duplicates("station_id").copy()
    display.drop(columns=["camera_gap_m", "far"]).to_parquet(
        OUT / "illustrations.parquet", index=False
    )
    print(
        pd.crosstab(q.origin, q.decision),
        pd.crosstab(display.origin, display.decision),
        sep="\n",
    )
    print(
        q.camera_gap_m.describe(),
        q.loc[q.far, ["station_id", "title", "camera_gap_m"]].to_string(index=False),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    build(parser.parse_args().fetch)
