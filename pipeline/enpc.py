"""First exhibitions seen in period scans, with independent French census checks."""

from datetime import date

import pandas as pd
from pyproj import Geod

from .episodes import CENSUS, VALIDATION, check_census, digest
from .sources import RAW, sha

SCANS = VALIDATION / "enpc_exhibitions.csv"
VOLUMES = {
    1830: "d3b5e221f9bcd46b4a825a0cec997725a212d7a2918bb6712bd61aeee195f593",
    1836: "4dc06c04a78dd61aa9c06a00d437195d39915d741e07d3c6fe094ea7950b2b1e",
    1840: "fd3ed8a98f58d6d65fa734b2c6f648c250007ee4b0000c1d50d1b4f6149e1f49",
    1845: "9a29c6d65ec0aa93f2f6206da7768ad420f13c919395cceb5bac7aff0cb44451",
}


def exhibitions(stations):
    history = pd.read_csv(SCANS)
    geod = Geod(ellps="WGS84")
    census = pd.read_csv(CENSUS, encoding_errors="replace")
    lookup = stations.set_index("station_id")
    records = []
    for year, pin in VOLUMES.items():
        key = f"ENPC02_OUV_8_6636_C389_{year}"
        path = RAW / "archives/volumes" / key / (key + ".pdf")
        if sha(path) != pin:
            raise ValueError(key)
        for row in history[history.volume_year.eq(year)].itertuples():
            if row.assessment not in ("first_lit", "old_tower", "corroborates"):
                continue
            observed = date.fromisoformat(row.exhibition)
            states = check_census(census, row.census_id, "first_lit", observed.year)
            station = lookup.loc[row.station_id]
            ref = census[census.ID_FLAN.eq(row.census_id)]
            if (
                len(ref) != 1
                or station.country != "FR"
                or observed.year > year
                or min(states) - observed.year > 10
            ):
                raise ValueError(row.label)
            _, _, d = geod.inv(
                station.lon, station.lat, ref.LONGITUDE.item(), ref.LATITUDE.item()
            )
            if not d < 250:
                raise ValueError((row.label, d))
            # Archive BookReader numbers are zero-based. Preserve the PDF page in the key.
            uid = f"{key}:p{row.pdf_page}-{row.end_page}:{row.census_id}"
            evidence = "|".join([uid, row.label, row.exhibition])
            records.append(
                dict(
                    source="fr_enpc",
                    source_id=uid,
                    station_id=row.station_id,
                    entity_id=station.entity_id,
                    event_type="first_lit",
                    event_year=observed.year,
                    exhibition_date=row.exhibition,
                    source_url=f"https://archive.org/details/{key}/page/n{row.pdf_page - 1}/mode/1up",
                    license="Public domain (Ponts et Chaussées, ENPC). Original facts only.",
                    raw_sha256=pin,
                    evidence=evidence,
                    evidence_sha256=digest(evidence),
                    accepted=True,
                    open_redistribution_ok=True,
                    reason=row.assessment,
                    census_id=row.census_id,
                )
            )
    return pd.DataFrame(records)
