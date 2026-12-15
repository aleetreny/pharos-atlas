"""Join the Commons geographic dump and file-title index to the atlas locally.

A coordinate nominates a file. It never authorises a photograph for display.
The dumps and all intermediate results stay outside Git.
"""

import argparse
import bz2
import gzip
import hashlib
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

RAW = Path("data/raw/photography")
OUT = Path("data/processed/photography")
GEO = "commonswiki-20261201-geo_tags.sql.gz"
INDEX = "commonswiki-20261201-pages-articles-multistream-index.txt.bz2"
SUMS = {
    GEO: "9ca9c15f95244c3a7d13fed246a1690a3612beb1",
    INDEX: "6d3c1e95083db58ec3f75bae3a9078dad8337aae",
}
ROOT = "https://dumps.wikimedia.org/commonswiki/20261201/"
EARTH = 6371008.8
RADIUS = 1500
TAG = re.compile(rb"^\(\d+,(\d+),'earth',1,(-?[\d.]+),(-?[\d.]+),", re.MULTILINE)


def check(name):
    with (RAW / name).open("rb") as stream:
        if hashlib.file_digest(stream, "sha1").hexdigest() != SUMS[name]:
            raise ValueError(f"Incomplete or different snapshot for {name}")


def atlas():
    return json.loads(Path("web/data/lights.json").read_bytes())["lights"]


def xyz(lat, lon):
    a, b = np.radians(lat), np.radians(lon)
    return np.column_stack((np.cos(a) * np.cos(b), np.cos(a) * np.sin(b), np.sin(a)))


def spatial(rows, tree, ids):
    # Spherical chord distance remains continuous across the date line.
    page, lat, lon = np.asarray(rows, dtype=float).T
    pos = xyz(lat, lon)
    nearest, ix = tree.query(pos, distance_upper_bound=RADIUS / EARTH)
    take = np.isfinite(nearest)
    if not take.any():
        return None
    dist, idx = tree.query(pos[take], k=2)
    metres = 2 * EARTH * np.arcsin(np.minimum(dist / 2, 1))
    return pd.DataFrame(
        {
            "page": page[take].astype("int64"),
            "station_id": ids[ix[take]],
            "lat": lat[take],
            "lon": lon[take],
            "gap": metres[:, 0].round(1),
            "next_gap": metres[:, 1].round(1),
            "other": ids[idx[:, 1]],
        }
    )


def geotags():
    check(GEO)
    lights = atlas()
    tree = cKDTree(xyz([l["y"] for l in lights], [l["x"] for l in lights]))
    ids = np.array([l["i"] for l in lights])
    chunks = []
    count = 0
    with gzip.open(RAW / GEO, "rb") as f:
        while data := f.read(16 << 20):
            data += f.readline()
            rows = TAG.findall(data)
            if not rows:
                continue
            count += len(rows)
            part = spatial(rows, tree, ids)
            if part is not None:
                chunks.append(part)
    frame = pd.concat(chunks, ignore_index=True)
    if count < 1000000 or frame.empty:
        raise ValueError("Invalid geo_tags layout")
    frame = frame.drop_duplicates("page", keep=False)
    frame.to_parquet(OUT / "geotags.parquet", index=False)
    print(
        "Primary Earth coordinates",
        count,
        "near atlas",
        len(frame),
        frame.station_id.nunique(),
        flush=True,
    )


def titles(stream, pages, out):
    # offset:page_id:namespace:title (the title itself may contain colons).
    count = 0
    for line in stream:
        _offset, page, rest = line.split(b":", 2)
        if (
            page in pages
            and rest.startswith(b"File:")
            and rest.rstrip().lower().endswith((b".jpg", b".jpeg", b".png"))
        ):
            out.write(page + b"\t" + rest.strip() + b"\n")
            count += 1
            if count % 2000 == 0:
                out.flush()
    return count


def page_ids():
    return {
        str(p).encode()
        for p in pd.read_parquet(OUT / "geotags.parquet", columns=["page"]).page
    }


def files():
    check(INDEX)
    temp = OUT / "titles.tmp"
    with bz2.open(RAW / INDEX, "rb") as stream, temp.open("wb") as out:
        print(titles(stream, page_ids(), out), "image files")
    temp.replace(OUT / "titles.tsv")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["geo", "files"])
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True, parents=True)
    (geotags if args.step == "geo" else files)()
