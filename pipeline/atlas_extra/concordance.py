"""Out-of-cohort cross-source concordance, not a measure of present-day operation."""

import json

import pandas as pd

from ..sources import write
from .common import OUT, connect
from .programs import parse, same, wikidata


def build():
    db = connect()
    wd = wikidata()
    rows = db.execute("""select a.station_id,a.country,l.signature,l.source,l.light_id
        from mapped a join station_lights l using(station_id)
        where a.station_id='wd:'||a.qid and a.playable_lights>0 and a.members=1 and not a.code_conflict
        and l.timing in ('published','published_repeated','constant','equal_halves','assumed_widths')
        qualify count(*) over(partition by a.station_id)=1 order by 1""").fetchall()
    db.close()
    records = []
    for station, country, sig, source, light_id in rows:
        item = wd.get(station)
        if not item or len(item) != 1:
            continue
        expr = next(iter(item))
        predicted = parse(expr)
        if not predicted:
            continue
        listed = json.loads(sig)
        if (
            not listed["colors"]
            or listed["count"] != 1
            or listed["aero"]
            or listed["directional"]
        ):
            continue
        rhythm = all(
            listed[k] == predicted[k]
            for k in (
                "code",
                "groups",
                "period_ms",
                "long_flash",
                "alternating",
                "letter",
            )
        )
        records.append(
            {
                "station_id": station,
                "country": country,
                "source": source,
                "light_id": light_id,
                "wd_expression": expr,
                "wd_url": item[expr]["url"],
                "wd_license": item[expr]["license"],
                "equal_rhythm": rhythm,
                "equal_including_colors": same(listed, predicted),
            }
        )
    comparisons = pd.DataFrame(records)
    margin = pd.read_parquet(OUT / "programs.parquet")
    additional = margin[margin.source.eq("wd_P1030")]
    if set(additional.station_id) & set(comparisons.station_id):
        raise ValueError("Validation overlaps additions")
    comparisons.to_parquet(OUT / "timing_control.parquet", index=False)
    summary = comparisons.groupby("country").agg(
        n=("station_id", "size"),
        rhythm=("equal_rhythm", "sum"),
        incl_colours=("equal_including_colors", "sum"),
    )
    write(
        OUT / "timing_control.json",
        {
            "n": len(comparisons),
            "rhythm": int(comparisons.equal_rhythm.sum()),
            "incl_colours": int(comparisons.equal_including_colors.sum()),
            "countries": summary.to_dict("index"),
        },
    )


if __name__ == "__main__":
    build()
