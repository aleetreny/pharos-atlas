"""Build a one-row-per-station overlay and fail on mismatched baseline keys."""

import pandas as pd

from ..sources import sha, write
from .common import BASE, OUT, RAW, connect


def load(name):
    q = pd.read_parquet(OUT / name)
    if q.station_id.isna().any() or not q.station_id.is_unique:
        raise ValueError(name)
    return q.set_index("station_id")


def baseline(db):
    q = (
        db.execute(f"""
    with runs as (
      select station_id,
      bool_or(timing in ('published','published_repeated','equal_halves','assumed_widths','assumed_period')
         and json_array_length(signature,'$.steps')>0) as base_rhythm,
      bool_or(timing in ('published','published_repeated','equal_halves')
         and json_array_length(signature,'$.steps')>0) as base_timed
      from station_lights group by 1
    ), offers as (
      select station_id from '{BASE}/hybrid/triage.parquet' where fallback_p18 group by 1
    ), conditional as (
      select o.station_id,o.light_id as potential_id from '{BASE}/potential/optics.parquet' o
      join (select light_id from '{BASE}/potential/footprints.parquet' where kind='potential'
          and visibility_nm in (1,5,20) group by 1 having count(distinct visibility_nm)=3) f using(light_id)
      join '{OUT}/programs.parquet' p using(station_id)
      where p.source='wd_P1030' and o.status='line_of_sight' and o.entity_id=p.station_id and not o.historical_flag
    )
    select m.station_id,m.country,m.playable_lights>0 as base_program,coalesce(r.base_rhythm,false) as base_rhythm,
        coalesce(r.base_timed,false) as base_timed,m.mapped_lights>0 as base_visible,
        m.example_light_id is not null as base_combined,m.has_photo as base_hero,
        f.station_id is not null as base_p18,c.potential_id
    from mapped m left join runs r using(station_id) left join offers f using(station_id)
        left join conditional c using(station_id) order by 1
    """)
        .df()
        .set_index("station_id")
    )
    if len(q) != 14744 or not q.index.is_unique:
        raise ValueError("Map index mismatch")
    return q


def compute():
    db = connect()
    q = baseline(db)
    db.close()
    p = load("programs.parquet")
    gallery = load("photo_options.parquet")
    f = load("finnish/metrics.parquet").query("status=='visible'")
    i = load("inland/metrics.parquet").query("status=='visible'")
    m = load("finnish/marks.parquet")
    for df in (p, gallery, f, i, m):
        if not df.index.isin(q.index).all():
            raise ValueError("Station outside snapshot")
    q["extra_light_id"] = p.light_id
    q["extra_timing"] = p.timing
    q["new_program"] = q.index.isin(p.index[p.new_program])
    q["new_rhythm"] = ~q.base_rhythm & q.index.isin(p.index[p.variable])
    q["new_timed"] = ~q.base_timed & q.index.isin(
        p.index[p.timing.isin(["published", "equal_halves"])]
    )
    q["sea_view"] = q.index.isin(f.index)
    q["lake_estimate"] = q.index.isin(i.index)
    q["extra_illustration"] = gallery.decision
    q["extra_image_sha1"] = gallery.sha1
    q["new_image"] = gallery.sha1.reindex(q.index).notna() & ~q.base_p18
    q["reviewed_p18"] = q.index.isin(gallery[gallery.fallback_p18].index)
    h = pd.read_parquet(OUT / "heritage.parquet")
    if not h.station_id.isin(q.index).all():
        raise ValueError("Unmapped heritage")
    q["heritage_extra"] = q.index.isin(h.station_id)
    q["architecture_extra"] = q.index.isin(
        h[
            h.domain.eq("architecture")
            & ~h.attribute.isin(["owner_or_operator", "item_color"])
        ].station_id
    )
    q["history_extra"] = q.index.isin(h[h.domain.eq("history")].station_id)
    q["registered_extra"] = q.index.isin(h[h.domain.eq("heritage")].station_id)
    q["optics_extra"] = q.index.isin(h[h.domain.eq("optics")].station_id)
    q["pulse_comparable"] = q.index.isin(
        pd.read_parquet(OUT / "pulse_index.parquet", columns=["station_id"]).station_id
    )
    q["fi_mark"] = q.index.isin(
        m.index[m.colours.map(len).gt(0) | m.daymark_shape.notna()]
    )
    q["fi_works"] = q.index.isin(m.index[m.work_years.map(len).gt(0)])
    # Exclude corroborations, re-reviewed P18 photos and overlapping daymark records.
    q["new_coverage"] = (
        q.new_program
        | q.new_rhythm
        | q.new_timed
        | q.sea_view
        | q.new_image
        | q.heritage_extra
    )
    if (
        (q.base_program & q.new_program).any()
        or (q.base_visible & (q.sea_view | q.lake_estimate)).any()
        or (q.sea_view & q.lake_estimate).any()
    ):
        raise ValueError("Duplicate gains")
    if (q.base_hero & q.extra_image_sha1.notna()).any() or not (
        q.reviewed_p18 == (q.base_p18 & q.extra_image_sha1.notna())
    ).all():
        raise ValueError("Existing images")
    for d in (f, i):
        if not d.light_id.equals(p.light_id.loc[d.index]):
            raise ValueError("Wrong lamp")
    return q


def metrics(q):
    totals = q.select_dtypes(include="bool").sum().astype(int).to_dict()
    if [
        totals[k]
        for k in [
            "base_program",
            "base_rhythm",
            "base_timed",
            "base_visible",
            "base_combined",
            "base_hero",
            "base_p18",
        ]
    ] != [10729, 10244, 6214, 8394, 8201, 2515, 277]:
        raise ValueError(totals)
    totals["potential_links"] = int(q.potential_id.notna().sum())
    totals["extra_image"] = int(q.extra_image_sha1.notna().sum())
    totals["stations_with_program_country_count"] = int(
        q[q.new_program].country.nunique()
    )
    totals["stations_with_image_country_count"] = int(
        q[q.extra_image_sha1.notna()].country.nunique()
    )
    totals["any_extra"] = int(
        (
            q.extra_light_id.notna()
            | q.extra_image_sha1.notna()
            | q.fi_mark
            | q.fi_works
            | q.heritage_extra
        ).sum()
    )
    return totals


def build():
    q = compute()
    totals = metrics(q)
    q.reset_index().to_parquet(OUT / "map_coverage.parquet", index=False)
    q["illustrated"] = q.extra_image_sha1.notna()
    q.groupby("country", dropna=False)[
        list(q.select_dtypes(include="bool"))
    ].sum().reset_index().to_parquet(OUT / "by_country.parquet", index=False)
    print(totals)
    write(
        OUT / "coverage.json",
        {
            "stations": len(q),
            "base_manifest_sha256": sha(BASE / "manifest.json"),
            "totals": totals,
            "new_images": q.extra_illustration.value_counts().to_dict(),
            "new_timing": q[q.new_program].extra_timing.value_counts().to_dict(),
        },
    )
    write(
        OUT / "raw_manifest.json",
        {
            str(f): {"bytes": f.stat().st_size, "sha256": sha(f)}
            for f in sorted(RAW.rglob("*"))
            if f.is_file() and not f.name.startswith(".")
        },
    )


if __name__ == "__main__":
    build()
