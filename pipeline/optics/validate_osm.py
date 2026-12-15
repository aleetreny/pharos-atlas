"""Optional, isolated ODbL comparison. Never feeds the production extractor."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from .dem import OUT, sha256
from .engine import GEOD


def ref(s):
    value = re.sub(r"\s", "", str(s)).upper()
    return value.rstrip("0").rstrip(".") if "." in value else value


def osm_sectors(tags, bearing):
    labels = np.full(len(bearing), "", dtype="<U1")
    for key in tags:
        if not re.fullmatch(r"seamark:light:(?:\d+:)?sector_start", key):
            continue
        prefix = key[: -len("sector_start")]
        if tags.get(prefix + "visibility") == "obscured":
            continue
        colour = {"green": "G", "white": "W", "red": "R", "yellow": "Y", "blue": "B"}[
            tags[prefix + "colour"]
        ]
        a, b = float(tags[key]), float(tags[prefix + "sector_end"])
        if not 0 <= a <= 360 or not 0 <= b <= 360 or a == b:
            raise ValueError
        hit = (bearing >= a) & (bearing < b) if a < b else (bearing >= a) | (bearing < b)
        if np.any(hit & (labels != "") & (labels != colour)):
            raise ValueError
        labels[hit] = colour
    if not labels.any():
        raise ValueError
    return labels


def score(data, expected):
    union = (expected != "") | (data != "")
    return float(np.mean(expected[union] == data[union]))


def compare(folder, source, target):
    snapshots = pd.read_parquet(folder / "lights.parquet")
    metrics = pd.read_parquet(folder / "metrics.parquet")
    lights = snapshots.merge(metrics[["light_id", "radial", "published"]], on="light_id")
    osm = pd.read_parquet(source, columns=["osm_id", "lat", "lon", "tags"])
    osm = osm[osm.tags.str.contains("sector_start", na=False)].copy()
    osm["tags"] = osm.tags.map(json.loads)
    osm["ref"] = osm.tags.map(lambda x: ref(x.get("seamark:light:reference", "")))
    azimuth = np.arange(7200) * 0.05 + 0.025
    bearing = (azimuth + 180) % 360
    table, counts = [], Counter()
    for light in lights[lights.published].itertuples():
        candidates = osm[osm.ref.eq(ref(light.admiralty))]
        matches = []
        for mark in candidates.itertuples():
            dist = GEOD.inv(light.lon, light.lat, mark.lon, mark.lat)[2]
            if dist <= 200:
                matches.append((mark, dist))
        if len(matches) != 1:
            counts["unmatched" if not matches else "ambiguous"] += 1
            continue
        mark, dist = matches[0]
        try:
            expected = osm_sectors(mark.tags, bearing)
        except (KeyError, TypeError, ValueError):
            counts["unsupported"] += 1
            continue
        with np.load(folder / light.radial) as polar:
            actual = polar["colours"][np.searchsorted(polar["edges"], azimuth, side="right") - 1]

        table.append(
            {
                "light_id": light.light_id,
                "osm_id": mark.osm_id,
                "metres": dist,
                "source_mentions_nga": any(
                    re.search(r"\bnga\b", str(v), re.IGNORECASE)
                    for k, v in mark.tags.items()
                    if k.startswith("source")
                ),
                "agreement": score(actual, expected),
                "rotated": score(np.roll(actual, 3600), expected),
            }
        )
    if not table:
        raise ValueError("No verifiable sector matches")
    result = pd.DataFrame(table)
    target.mkdir(parents=True, exist_ok=False)
    details = target / "agreements.parquet"
    result.to_parquet(details, index=False)
    report = {
        "attribution": "© OpenStreetMap contributors",
        "license": "ODbL-1.0",
        "url": "https://www.openstreetmap.org/copyright",
        "source_sha256": sha256(source),
        "pilot_sha256": sha256(folder / "SHA256SUMS"),
        "details_sha256": sha256(details),
        "published": int(lights.published.sum()),
        "exclusions": dict(counts),
        "compared": len(table),
        "exact": int(result.agreement.eq(1).sum()),
        "mentions_nga": int(result.source_mentions_nga.sum()),
        "mean": result.agreement.mean(),
        "median": result.agreement.median(),
        "rotation_control": result.rotated.mean(),
    }
    (target / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(report)
    print(result.nsmallest(8, "agreement").to_string(index=False))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--source", type=Path, default=Path("data/processed/odbl/seamarks.parquet"))
    a = p.parse_args()
    compare(a.folder, a.source, OUT / "odbl" / a.folder.parent.name / a.folder.name)
