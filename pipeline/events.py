"""Evidence for historical dates. Entry into service can refer to a successor tower."""

import json, re
from urllib.parse import urlencode
import pandas as pd
from .sources import OUT, WD, fetch, write
from .catalog import linkage, BASE, RESEARCH


def service():
    rows = []
    for prop in [729, 576]:
        query = f"""SELECT ?id ?v ?precision WHERE {{ ?id wdt:P31/wdt:P279* wd:Q39715 . ?id p:P{prop} ?s . ?s a wikibase:BestRank ; psv:P{prop} ?t . ?t wikibase:timeValue ?v ; wikibase:timePrecision ?precision }}"""
        path = fetch(
            f"wikidata/event_{prop}.json",
            WD + urlencode(dict(query=query, format="json")),
            "CC0",
            "results",
        )
        for item in json.loads(path.read_bytes())["results"]["bindings"]:
            t = item["v"]["value"]
            pr = int(item["precision"]["value"])
            qid = item["id"]["value"].split("/")[-1]
            rows.append(
                dict(
                    entity_id="wd:" + qid,
                    property="P" + str(prop),
                    time_value=t,
                    precision=pr,
                    year=int(t[:4]) if pr >= 9 and re.match(r"^\d{4}-", t) else None,
                )
            )
    d = pd.DataFrame(rows)
    d["year"] = d.year.astype("Int16")
    return d.merge(
        pd.read_parquet(BASE / "membership.parquet")[["entity_id", "station_id"]],
        on="entity_id",
        validate="m:1",
    )


def build():
    claims = service()
    claims.to_parquet(BASE / "service_claims.parquet", index=False)
    eligible = claims[claims.property.eq("P729")].dropna(subset="year")
    years = (
        eligible.drop_duplicates(["station_id", "year"])
        .drop_duplicates("station_id", keep=False)
        .set_index("station_id")
        .year
    )
    st = pd.read_parquet(BASE / "stations.parquet")
    st = st.rename(columns={"entity_id": "rep_id", "station_id": "entity_id"})
    st["service_candidate"] = st.entity_id.map(years)
    n = pd.read_parquet(OUT / "national/stations.parquet")
    m = linkage(n, st)
    z = n.join(m)
    # Compute distances for all records; never mark itinerant lens collections as linked stations.
    z["station_id"] = z.entity_id.where(
        z.pass_link.fillna(False).astype(bool) & ~z.source.eq("us_uslhs_lenses")
    )
    z = z.rename(
        columns={
            "entity_id": "nearest_station_id",
            "m": "meters",
            "gap": "second_margin_m",
        }
    ).drop(columns=["j"])
    z["p729_candidate"] = z.station_id.map(years)
    z["p571"] = z.station_id.map(st.set_index("entity_id").p571)
    z.to_parquet(
        RESEARCH / "national_crosswalk.parquet", compression="zstd", index=False
    )
    x = z[
        z.source.eq("es_hngis")
        & z.similarity.ge(78)
        & z.meters.le(250)
        & z.second_margin_m.gt(100)
    ]
    y = x.dropna(subset=["p571", "p729_candidate", "year_first_lit"])
    census = pd.read_parquet(RESEARCH / "censuses.parquet")
    intervals = pd.read_parquet(RESEARCH / "optic_intervals.parquet")
    c = census.join(linkage(census, st)).merge(
        intervals, how="left", left_on="id", right_on="row_id"
    )
    c["station_id"] = c.entity_id.where(c.pass_link.fillna(False).astype(bool))
    c.drop(columns="j").to_parquet(RESEARCH / "census_crosswalk.parquet", index=False)
    stats = dict(
        claims=claims.property.value_counts().to_dict(),
        single_service_year_stations=len(years),
        national_matches=z.dropna(subset="station_id")
        .groupby("source")
        .size()
        .to_dict(),
        historical_census_matches=int(c.station_id.count()),
        possible_lens_intervals=int(c.dropna(subset="station_id").row_id.count()),
        spanish_shared=len(y),
        spanish_p571_disagreements=int((y.p571 != y.year_first_lit).sum()),
        spanish_p729_disagreements=int((y.p729_candidate != y.year_first_lit).sum()),
        matches_by_date={
            k: int(z.dropna(subset="station_id")[k].count())
            for k in [
                "year_first_lit",
                "year_tower_built",
                "year_fresnel_upgrade",
                "year_first_construction",
                "year_station_candidate",
                "year_lens_mention",
            ]
        },
    )
    print(stats)
    write(RESEARCH / "crosswalk.json", stats)


if __name__ == "__main__":
    build()
