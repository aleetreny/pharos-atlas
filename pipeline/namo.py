"""Collect the six departmental light histories of DIRM NAMO, including SPIP pagination."""

import re
from time import sleep
from urllib.robotparser import RobotFileParser

from .sources import OUT, RAW, UA, fetch, sha, write

URL = "https://www.dirm.nord-atlantique-manche-ouest.developpement-durable.gouv.fr/"
ROOT = RAW / "namo"


def collect():
    policy = RobotFileParser()
    policy.parse(
        fetch("namo/robots.txt", URL + "robots.txt", "robots").read_text().splitlines()
    )
    delay = max(1.2, policy.crawl_delay(UA) or 0)

    def grab(path):
        if not policy.can_fetch(UA, URL + path):
            raise ValueError(path)
        name = path.replace(".html?debut_listearticles=", "_")
        if not name.endswith(".html"):
            name += ".html"
        if not (ROOT / name).exists():
            sleep(delay)
        return fetch(
            "namo/" + name,
            URL + path,
            "DIRM NAMO - check rights before use",
            attempts=2,
        )

    grab("mentions-legales-a1361.html")
    index = grab("les-phares-r57.html").read_text()
    departments = sorted(set(re.findall(r'href="([a-z-]+-r7[345678]\.html)"', index)))
    if len(departments) != 6:
        raise ValueError(departments)
    links = {}
    for department in departments:
        queue = [department]
        for page in queue:
            body = grab(page).read_text().split("<main", 1)[1].split("</main>", 1)[0]
            for sub, offset in re.findall(
                r'href="([a-z-]+-r\d+\.html\?debut_listearticles=(\d+))#', body
            ):
                if (
                    sub.startswith(department)
                    and sub not in queue
                    and int(offset) % 8 == 0
                ):
                    queue.append(sub)
            for article in re.findall(r'href="([a-z0-9-]+-a\d+\.html)"', body):
                links[article] = department
    print(len(links), flush=True)
    entries = []
    for url, dept in sorted(links.items()):
        path = grab(url)
        body = path.read_text()
        if "licence etalab-2.0" not in body or "titre-article" not in body:
            raise ValueError(url)
        entries.append(
            dict(url=URL + url, region=dept, path=str(path), sha256=sha(path))
        )
        print(url, flush=True)
    write(OUT / "namo" / "manifest.json", entries)


def first_exhibitions(stations, decisions):
    """Verify individual NAMO readings. Never export HTML, quoted prose or image data."""
    import json
    from datetime import date
    from pathlib import Path

    import pandas as pd
    from pyproj import Geod

    from .episodes import CENSUS, check_census, digest

    snapshots = json.loads((OUT / "namo/manifest.json").read_text())
    urls = {}
    for rec in snapshots:
        page = Path(rec["path"])
        if (
            sha(page) != rec["sha256"]
            or not rec["url"].startswith(URL)
            or rec["url"] != URL + page.name
        ):
            raise ValueError("Changed NAMO snapshot")
        key = page.stem.rsplit("-", 1)[1]
        if key in urls:
            raise ValueError("Duplicate article")
        urls[key] = rec
    geod = Geod(ellps="WGS84")
    census = pd.read_csv(CENSUS, encoding_errors="replace")
    lookup = stations.set_index("station_id")
    rows = []
    for a in decisions.itertuples():
        rec = urls[a.article]
        page = Path(rec["path"])
        body = page.read_text()
        text = body.split("<main", 1)[1].split("</main>", 1)[0]
        year = int(a.exhibition[:4])
        if (
            rec["sha256"] != a.raw_sha256
            or "licence etalab-2.0" not in body
            or str(year) not in text
            or not re.search("allum", text, re.I)
        ):
            raise ValueError("Review NAMO evidence again: " + a.article)
        if a.assessment not in {
            "first_lit",
            "after_trial",
            "seasonal_first",
            "first_light_service",
            "corroborates",
            "old_tower",
        }:
            continue
        station = lookup.loc[a.station_id]
        if station.country != "FR" or station["name"] != a.station_name:
            raise ValueError(a.station_id)
        if a.census_id != "-":
            check_census(census, a.census_id, "first_lit", year)
            for c in census[census.ID_FLAN.eq(a.census_id)].itertuples():
                if (
                    not geod.inv(c.LONGITUDE, c.LATITUDE, station.lon, station.lat)[2]
                    < 250
                ):
                    raise ValueError("Location conflict " + a.census_id)
        elif year <= 1929:
            raise ValueError("Missing French census control")
        day = (
            None
            if len(a.exhibition) == 4
            else date.fromisoformat(a.exhibition).isoformat()
        )
        rows.append(
            dict(
                station_id=a.station_id,
                entity_id=station.entity_id,
                event_type="first_lit",
                event_year=year,
                source="fr_dirm_namo",
                source_id=a.article,
                source_url=rec["url"],
                license="Licence Ouverte 2.0 (DIRM NAMO, factual dates only)",
                raw_sha256=rec["sha256"],
                evidence=text,
                evidence_sha256=digest(text),
                accepted=True,
                open_redistribution_ok=True,
                census_id=None if a.census_id == "-" else a.census_id,
                exhibition_date=day,
            )
        )
    return pd.DataFrame(rows)


if __name__ == "__main__":
    collect()
