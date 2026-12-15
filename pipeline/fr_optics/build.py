"""Rebuild reviewed French station episodes. No OCR dates or inferred census years."""

import argparse
import csv
import json
import time
from datetime import date
from pathlib import Path

import pandas as pd
from pyproj import Geod

from pipeline.episodes import CENSUS, check_census, digest
from pipeline.sources import OUT, RAW, UA, sha

HERE = Path(__file__).parent
CACHE = RAW / "fr_optics"
TARGET = OUT / "fr_optics"
GLOBAL = OUT / "reference_055/global"
FLAN_SHA = "0982ef9bdc3bc0269ecbdc3e1d3ee76b93f4361606944d78f679236ed5f70e08"
NLS = "https://www.nls.uk/tools-for-research/copyright/"
GEOD = Geod(ellps="WGS84")
ACCEPT = {"replacement", "new_light"}
STATION_COLS = [
    "station_id",
    "entity_id",
    "country",
    "name",
    "lon",
    "lat",
    "count_default",
    "code_conflict",
    "year_first_lit",
    "year_fresnel_upgrade",
]


def read(name):
    with (HERE / name).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def volumes(fetch=False):
    pins = read("volumes.csv")
    require(sum(int(p["size"]) for p in pins) <= 80_000_000, "Download limit")
    result = {}
    for p in pins:
        key = p["identifier"]
        url = f"https://archive.org/download/{key}/{p['file']}"
        existing = RAW / "archives/volumes" / key / (key + ".pdf")
        path = existing if existing.exists() else CACHE / p["file"]
        if not path.exists() and fetch:
            import requests

            CACHE.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".pdf.part")
            try:
                with requests.get(
                    url, stream=True, timeout=60, headers={"User-Agent": UA}
                ) as response:
                    response.raise_for_status()  # no retries or alternate hosts
                    with tmp.open("wb") as f:
                        for block in response.iter_content(65536):
                            require(f.tell() + len(block) <= int(p["size"]), key)
                            f.write(block)
                require(sha(tmp) == p["sha256"], f"Download changed: {key}")
                tmp.replace(path)
            finally:
                tmp.unlink(missing_ok=True)
            time.sleep(2)
        require(sha(path) == p["sha256"], f"Changed scan: {key}")
        result[p["year"]] = dict(p, path=str(path), url=url)
    return result


def reference(books, locator):
    volume, span = locator.split(":")
    b = books[volume]
    pages = list(map(int, span.split("-")))
    require(1 <= pages[0] <= pages[-1] <= int(b["pages"]), locator)
    return {
        "identifier": b["identifier"],
        "locator": f"PDF {span}",
        "url": f"{b['url']}#page={pages[0]}",
        "raw_path": b["path"],
        "raw_sha256": b["sha256"],
    }


def chronology(census, key, year, conversion, optic):
    # F-LAN's Lantern is not Reflective. The five flat wicks are independently
    # documented for Cayeux, so allow that specific predecessor, never a lens.
    cayeux = key == "1863_25" and conversion
    kind = "contrast" if cayeux else "fresnel_conversion" if conversion else "first_lit"
    states = check_census(census, key, kind, year)
    before = {y: v for y, v in states.items() if y < year}
    after = {y: v for y, v in states.items() if y >= year}
    if conversion:
        require(
            before and optic != "reflective" and "Lenticular" not in before.values(),
            key,
        )
        require(before[max(before)] == ("Lantern" if cayeux else "Reflective"), key)
    expected = "Reflective" if optic == "reflective" else "Lenticular"
    require(after and min(after) - year <= 10 and after[min(after)] == expected, key)
    return states


def identity(row, stations, membership, census):
    key = row["station_id"]
    station = stations.loc[key]
    group = membership[membership.station_id.eq(key)]
    require(
        station.country == "FR"
        and station.count_default
        and not station.code_conflict
        and station["name"] == row["station_name"]
        and len(group) == 1
        and group.representative.item()
        and group.entity_id.item() == station.entity_id
        and membership.entity_id.eq(station.entity_id).sum() == 1,
        f"Station or membership changed: {key}",
    )
    geo = (
        "1929_" + row["geo1929"]
        if row["geo1929"]
        else "1863_" + row["census"].split("+")[0]
    )
    ref = census.loc[
        census.ID_FLAN.eq(geo), ["LONGITUDE", "LATITUDE"]
    ].drop_duplicates()
    require(len(ref) == 1, geo)
    lon, lat = ref.iloc[0]
    # Compare only open, named station identities. Do not use NGA/MSI features.
    pool = stations[
        stations.country.eq("FR")
        & stations.index.str.startswith(("wd:", "flan_fr:", "fr_merimee:"))
    ]
    dist = GEOD.inv(
        [lon] * len(pool), [lat] * len(pool), pool.lon.to_numpy(), pool.lat.to_numpy()
    )[2]
    nearest = pd.Series(dist, index=pool.index).nsmallest(2)
    d, second = nearest.tolist()
    require(nearest.index[0] == key and second - d > 350, f"Ambiguous station: {key}")
    if row["census"] == "160":
        # The 1861 description names the channel, then gives a bearing and distance
        # from the lower light. Verify the upper station separately (Paris meridian).
        x, y, _ = GEOD.fwd(
            2.33722917 - 5 - 20 / 60 - 35 / 3600, 47 + 34 / 60 + 5 / 3600, -11.5, 525
        )
        require(GEOD.inv(x, y, station.lon, station.lat)[2] < 60, geo)
    if row["census"] == "158":
        for seconds in (20, 21):
            x = 2.33722917 - 5 - 26 / 60 - seconds / 3600
            y = 47 + 29 / 60 + 10 / 3600
            require(GEOD.inv(x, y, station.lon, station.lat)[2] < 40, geo)
    if geo == "1929_273":
        # Kerprigent: printed coordinates relative to Paris, PDF 1861 p58.
        x = 2.33722917 - 5 - 48 / 60 - 36 / 3600
        y = 48 + 46 / 60 + 45 / 3600
        require(d < 260 and GEOD.inv(x, y, station.lon, station.lat)[2] < 200, geo)
    else:
        require(d < 250, geo)
    return station, geo, round(d, 1), round(second, 1)


def build(books, reviews, stations, membership, census, claims):
    require(stations.station_id.is_unique, "Duplicate station")
    stations = stations.set_index("station_id")
    records = []
    for r in reviews:
        key = r["station_id"]
        vol = r["volume"]
        primary = reference(books, vol + ":" + r["pages"])
        related = [reference(books, x) for x in r["support"].split()]
        ident = primary["identifier"]
        accepted = r["decision"] in ACCEPT
        conversion = bool(r["prior"])
        kind = "fresnel_conversion" if conversion else "first_lit"
        when = r["when"]
        if len(when) == 7:
            require(when == "1845-08" and r["census"] == "39+40", when)
            day = None
        else:
            day = date.fromisoformat(when).isoformat()
        year = int(when[:4])
        require(1825 < year <= int(vol) and int(vol) >= 1836, when)
        ids = ["1863_" + x for x in r["census"].split("+")]
        uid = f"{ident}:p{r['pages']}:{r['census']}"
        states = {}
        geo = dist = second = None
        if accepted:
            require(conversion == (r["decision"] == "replacement"), uid)
            station, geo, dist, second = identity(r, stations, membership, census)
            target = "year_fresnel_upgrade" if conversion else "year_first_lit"
            require(
                pd.isna(station[target])
                and not (claims.station_id.eq(key) & claims.event_type.eq(kind)).any(),
                f"Existing episode: {uid}",
            )
            if conversion:
                require(
                    related
                    and r["co_interventions"]
                    and any(int(x.split(":")[0]) < year for x in r["support"].split()),
                    uid,
                )
                require(
                    pd.isna(station.year_first_lit) or station.year_first_lit < year,
                    uid,
                )
            else:
                require(
                    pd.isna(station.year_fresnel_upgrade)
                    or station.year_fresnel_upgrade > year,
                    uid,
                )
            states = {
                k: chronology(census, k, year, conversion, r["optic"]) for k in ids
            }
            require(all(v == states[ids[0]] for v in states.values()), uid)
        evidence = "|".join(
            [
                uid,
                key,
                r["label"],
                kind,
                when,
                r["optic"],
                r["prior"],
                r["support"],
                r["co_interventions"],
            ]
        )
        nls = vol == "1861"
        records.append(
            dict(
                station_id=key,
                entity_id=stations.at[key, "entity_id"],
                label=r["label"],
                source="fr_imprimerie_1861" if nls else "fr_enpc_optics",
                source_id=uid,
                facts_only=True,
                scan_redistribution=False,
                archive_legacy_license="CC BY-NC-SA 2.5 Scotland" if nls else None,
                source_url=primary["url"],
                **primary,
                evidence=evidence,
                evidence_sha256=digest(evidence),
                supporting_sources=json.dumps(related, sort_keys=True),
                year=year,
                event_year=year,
                date_iso=day,
                exhibition_date=day,
                observed_precision="day" if day else "month",
                observed_period=when,
                event_type=kind,
                license="Public domain (French government print, 1861). Original facts only."
                if nls
                else "Public domain (Ponts et Chaussées, ENPC). Original facts only.",
                license_url=NLS if nls else None,
                attribution="Ministère de l’Agriculture, du Commerce et des Travaux publics, Imprimerie impériale (1861). National Library of Scotland / Internet Archive"
                if nls
                else f"Ponts et Chaussées, Description sommaire ({vol}). École des Ponts / Internet Archive",
                accepted=accepted,
                reason=r["decision"],
                open_redistribution_ok=accepted,
                co_interventions=r["co_interventions"] or None,
                prior_optic_basis=r["prior"] or None,
                optic_order=None if r["optic"] == "reflective" else r["optic"],
                census_id=ids[0],
                census_states=json.dumps(states, sort_keys=True),
                position_census_id=geo,
                distance_m=dist,
                second_m=second,
                identity_basis="reviewed_station_and_census" if accepted else None,
                raw_scope="printed_list_visual_review",
                source_pdf_page=r["pages"],
                treatment_eligible=False,
            )
        )
    df = pd.DataFrame(records)
    selected = df[df.accepted]
    require(
        df.source_id.is_unique
        and not selected.duplicated(["station_id", "event_type"]).any(),
        "Duplicate",
    )
    paired = selected.pivot(
        index="station_id", columns="event_type", values="year"
    ).dropna()
    if not paired.empty and len(paired.columns) == 2:
        require((paired.first_lit < paired.fresnel_conversion).all(), "Reversed events")
    return df


def inputs():
    require(sha(CENSUS) == FLAN_SHA, "F-LAN changed")
    return {
        "reviews": read("review.csv"),
        "stations": pd.read_parquet(GLOBAL / "stations.parquet", columns=STATION_COLS),
        "membership": pd.read_parquet(GLOBAL / "membership.parquet"),
        "census": pd.read_csv(
            CENSUS,
            encoding_errors="replace",
            usecols=lambda x: (
                x in {"ID_FLAN", "LATITUDE", "LONGITUDE"}
                or x.startswith("TYPE_")
                and x != "TYPE_1825"
            ),
        ),
        "claims": pd.read_parquet(
            GLOBAL / "event_claims.parquet", columns=["station_id", "event_type"]
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fetch", action="store_true", help="Download missing pinned PDFs only"
    )
    args = parser.parse_args()
    data = inputs()
    books = volumes(args.fetch)
    events = build(books, **data)
    TARGET.mkdir(parents=True, exist_ok=True)
    out = TARGET / "events.parquet"
    temp = out.with_suffix(".parquet.part")
    events.to_parquet(temp, index=False)
    temp.replace(out)
    paths = [
        CENSUS,
        HERE / "volumes.csv",
        HERE / "review.csv",
        HERE / "build.py",
        out,
    ] + [GLOBAL / f"{k}.parquet" for k in ("stations", "membership", "event_claims")]
    report = {
        "sha256": {str(p): sha(p) for p in paths},
        "volumes": books,
        "accepted": events[events.accepted].event_type.value_counts().to_dict(),
        "rejected": int((~events.accepted).sum()),
    }
    (TARGET / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    )
    print(events.groupby(["source", "event_type", "accepted"]).size())


if __name__ == "__main__":
    main()
