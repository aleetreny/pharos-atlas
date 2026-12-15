"""Locate potentially relevant Commons uploads. Never promotes a file automatically."""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from datetime import date
from urllib.parse import urlencode

from ..commons import API, META
from ..wikimedia_http import action
from .geodata import OUT, RAW, atlas

SITE = re.compile(
    r"Light station near (-?\d{1,2}\.\d{5}), (-?\d{1,3}\.\d{5}) \(position of the site\)\."
)


def discover(day):
    folder = RAW / "contributions" / day.isoformat()
    folder.mkdir(exist_ok=True, parents=True)

    def fetch(**args):
        url = API + urlencode(
            {
                "action": "query",
                "format": "json",
                "formatversion": 2,
                "maxlag": 5,
                **args,
            }
        )
        path = folder / (hashlib.sha256(url.encode()).hexdigest() + ".json")
        return action(path, url, META)

    more = {}
    while True:
        data = fetch(
            list="search",
            srnamespace=6,
            srsearch='insource:"Light station near" insource:"position of the site"',
            srlimit=50,
            **more,
        )
        pages = [str(row["pageid"]) for row in data["query"]["search"]]
        if pages:
            files = fetch(
                pageids="|".join(pages),
                prop="revisions|imageinfo",
                rvslots="main",
                rvprop="content",
                iiprop="url|sha1",
            )
            yield from files["query"].get("pages", [])
        if not data.get("continue"):
            break
        more = data["continue"]


def reconcile(pages, lights):
    by_position = defaultdict(list)
    for light in lights:
        by_position[(f"{light['y']:.5f}", f"{light['x']:.5f}")].append(light["i"])
    for page in pages:
        info = page.get("imageinfo")
        if not info or not page.get("revisions"):
            continue
        text = page["revisions"][0]["slots"]["main"].get("content", "")
        coords = SITE.findall(text)
        if not coords:
            continue
        ids = sorted({i for p in coords for i in by_position.get(p, [])})
        yield {
            "station_ids": ids,
            "page": page["pageid"],
            "file_url": info[0]["descriptionurl"],
            "sha1": info[0]["sha1"],
            "status": "needs_review" if len(ids) == len(coords) == 1 else "ambiguous",
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", type=date.fromisoformat, default=date.today())
    day = parser.parse_args().date
    rows = list(reconcile(discover(day), atlas()))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"contributions-{day.isoformat()}.json").write_text(
        json.dumps(rows, indent=2) + "\n"
    )
    print(len(rows), "files awaiting review")
