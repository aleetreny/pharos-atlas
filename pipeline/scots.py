"""National Records of Scotland, NLC archival catalogue metadata only."""

import html
import re
from time import sleep

from .sources import OUT, RAW, fetch, sha, write

PREFIX = (
    "https://catalogue.nrscotland.gov.uk/nrsonlinecatalogue/details.aspx?reference="
)
TERMS = "https://nrscotland.gov.uk/publications/national-records-of-scotland-guide-to-information/"
LICENCE = (
    "OGL-UK-3.0. © Crown copyright. Data supplied by National Records of Scotland."
)
ROOT = RAW / "nrs"
META = OUT / "nrs/manifest.json"


def field(body, name):
    value = re.search(rf'id="lbl{name}"[^>]*>(.*?)</span>', body, re.S)
    return html.unescape(re.sub(r"<br\s*/?>", "\n", value[1])).strip() if value else ""


def read(key, *, offline=False):
    path = ROOT / (key + ".html")
    if not path.exists():
        if offline:
            raise FileNotFoundError(path)
        sleep(1.5)
    page = (
        path
        if offline
        else fetch("nrs/" + path.name, PREFIX + key, LICENCE, attempts=2)
    )
    raw = page.read_text(encoding="utf-8-sig")
    if not field(raw, "RefNo") and "error with deciding if order" in raw:
        return dict(key=key, title="", text="", raw_sha256=sha(page))
    if field(raw, "RefNo") != key:
        raise ValueError("Unexpected NRS reference " + key)
    return dict(
        key=key,
        title=field(raw, "Title"),
        text=field(raw, "RecordDescription"),
        raw_sha256=sha(page),
    )


def collect():
    master = read("NLC")
    ids = re.findall(r"^\s*(\d+)\s+[^\n]*?Lighthouse[^\n]*$", master["text"], re.M)
    ids = [f"NLC{k}" for k in ids if 20 <= int(k) <= 111]
    if len(ids) < 35 or len(ids) != len(set(ids)):
        raise ValueError(ids)
    print(len(ids), flush=True)
    rows = []
    for key in ids:
        row = read(key)
        print(key, row["title"], row["text"][:80], flush=True)
        rows.append(row)
    write(
        META,
        dict(
            master=master["raw_sha256"], license=LICENCE, license_url=TERMS, items=rows
        ),
    )


def reviewed(stations, decisions):
    import json

    import pandas as pd

    from .episodes import digest

    archive = json.loads(META.read_text())
    master = read("NLC", offline=True)
    if archive["master"] != master["raw_sha256"]:
        raise ValueError("NRS catalogue changed")
    keys = {row["key"] for row in archive["items"]}
    if keys != set(decisions.reference) or not decisions.reference.is_unique:
        raise ValueError("Check complete NLC series list")
    lookup = stations.set_index("station_id")
    result = []
    for row in decisions.itertuples():
        raw = read(row.reference, offline=True)
        if row.raw_sha256 != raw["raw_sha256"] or row.series not in master["text"]:
            raise ValueError("Changed series " + row.reference)
        if row.assessment != "first_lit":
            continue
        found = re.findall(r"\bFirst lit (\d{4})\b", raw["text"])
        site = lookup.loc[row.station_id]
        if (
            found != [str(int(row.year))]
            or not site.has_coordinates
            or site.country not in ("GB", "IM")
            or site["name"] != row.station_name
            or not raw["title"]
        ):
            raise ValueError(row.reference)
        result.append(
            dict(
                source="uk_nrs_nlc",
                source_id=row.reference,
                source_url=PREFIX + row.reference,
                license=LICENCE,
                license_url=TERMS,
                station_id=row.station_id,
                entity_id=site.entity_id,
                event_year=int(row.year),
                event_type="first_lit",
                raw_sha256=row.raw_sha256,
                evidence=raw["text"],
                evidence_sha256=digest(raw["text"]),
                accepted=True,
                open_redistribution_ok=True,
            )
        )
    return pd.DataFrame(result)


if __name__ == "__main__":
    collect()
