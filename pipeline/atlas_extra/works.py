"""Daymarks of fixed aids and years of works. No dates of commissioning inferred."""

import re

import pandas as pd

from ..sources import write
from .common import OUT, connect
from .finland import read_raw

COLOURS = {
    "valkoinen": "white",
    "punainen": "red",
    "harmaa": "gray",
    "vihreä": "green",
    "keltainen": "yellow",
    "oranssi": "orange",
    "musta": "black",
    "ruskea": "brown",
}
SHAPES = {
    "Pylväsmäinen": "column",
    "Pyöreä": "round",
    "Loistokoju": "light hut",
    "Suorakaide": "rectangle",
    "Lieriömäinen": "cylindrical",
    "Kartiomainen": "conical",
    "Majakkatorni": "lighthouse tower",
    "Putkimainen": "tubular",
    "Neliömäinen": "square",
    "Suunnikas": "parallelogram",
    "Sukkulamainen": "spindle",
    "Masto": "mast",
    "Rakennus": "building",
}
PATTERNS = {
    "Yksivärinen": "solid",
    "Vaakavyöt ylhäältä lukien": "horizontal bands from top",
    "Yläosa/alaosa": "upper and lower",
    "Pystyraidat": "vertical stripes",
}


def years(raw):
    if not isinstance(raw, str) or not re.fullmatch(
        r"\d{4}([ ,]+\d{4})*\.?", raw.strip()
    ):
        return []
    values = [int(n) for n in re.findall(r"\d{4}", raw)]
    return (
        values
        if all(1400 <= y <= 2026 for y in values) and sorted(set(values)) == values
        else []
    )


def daymark(value):
    if not isinstance(value, str) or value.count("Väri:") != 1:
        return [], None, None
    m = re.match(r"Väri: ([^,]*), Väritys: ([^,]*), Muoto: ([^,]*),", value)
    if not m:
        return [], None, None
    colours = [COLOURS.get(c.lower()) for c in m[1].split("/")]
    pattern = PATTERNS.get(m[2])
    if (
        None in colours
        or (pattern == "solid" and len(colours) != 1)
        or (pattern == "upper and lower" and len(colours) != 2)
    ):
        return [], None, SHAPES.get(m[3])
    return colours, pattern, SHAPES.get(m[3])


def build():
    dest = OUT / "finnish"
    dest.mkdir(parents=True, exist_ok=True)
    manifest = {}
    towers = read_raw("turvalaitteet_lit", "turvalaitenumero", manifest)
    lamps = read_raw("loistot_uusi", "turvalaitenumero", manifest)
    db = connect()
    obs = db.execute("""select a.station_id,r.source,r.source_id,r.station_type,r.national_id,r.name,
    r.nearest_m,r.next_gap_m,r.license,r.url,r.match_basis,r.raw_file,r.raw_sha256
    from mapped a join registers r on r.candidate_station_id=a.station_id
    where r.source='fi_vayla' and not r.identity_disputed and r.reported_status='active'
    and a.country='FI' and a.members=1 and not a.code_conflict and r.match_basis='name'
    and r.nearest_m<=25 and r.next_gap_m>=50 order by a.station_id""").df()
    db.close()
    records = []
    for item in obs.to_dict("records"):
        i = item["national_id"]
        if len(towers[i]) != 1:
            continue
        t = towers[i][0]
        if t["alityyppi"] != "KIINTEÄ" or t["toimintatilakoodi"] != 1:
            continue
        colours, pattern, form = daymark(t["paivatunnusten_tiedot"])
        # A lamp's elevation above ground is distinct from the top of the tower.
        main = [
            l for l in lamps[i] if l["laatu"] == "Pääloisto" and l["laji"] == "Yövalo"
        ]
        lamp = main[0] if len(main) == 1 else {}
        height = lamp.get("korkeusmaasta")
        records.append(
            dict(
                **item,
                daymark_fi=t["paivatunnusten_tiedot"],
                colours=colours,
                pattern=pattern,
                daymark_shape=form,
                works_fi=t["rakennusvuodet"],
                work_years=years(t["rakennusvuodet"]),
                lamp_id=lamp.get("id"),
                lamp_above_ground_m=height if height and height > 0 else None,
            )
        )
    d = pd.DataFrame(records)
    if not d.station_id.is_unique:
        raise ValueError("Ambiguous station")
    d["lamp_id"] = d.lamp_id.astype("Int64")
    d.to_parquet(dest / "marks.parquet", index=False)
    write(
        dest / "mark_sources.json",
        {
            "inputs": manifest,
            "license": "Väylävirasto. Adapted under CC BY 4.0, https://creativecommons.org/licenses/by/4.0/",
        },
    )
    print(
        len(d),
        d.colours.map(bool).sum(),
        d.pattern.count(),
        d.daymark_shape.count(),
        d.work_years.map(bool).sum(),
        d.lamp_above_ground_m.count(),
    )


if __name__ == "__main__":
    build()
