"""Station projections, without destroying tower episodes or moving historical coordinates."""

import json, re, unicodedata
import geopandas as gpd
import pandas as pd
from scipy.spatial import cKDTree
from .catalog import BASE, coords
from .sources import OUT, write


def name_key(x):
    text = unicodedata.normalize("NFKD", x.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"\b(?:lighthouse|light|faro|farol|phare|fyr|station)\b", " ", text)
    return " ".join(re.findall(r"\w+", text))


def pairs(d):
    cand = d[d.has_coordinates].reset_index(drop=True)
    xyz = coords(cand)
    for i, j in sorted(cKDTree(xyz).query_pairs(75)):
        x, y = cand.iloc[i], cand.iloc[j]
        distance = float(((xyz[i] - xyz[j]) ** 2).sum() ** 0.5)
        left, right = sorted([x.entity_id, y.entity_id])
        k = name_key(x["name"])
        same_name = len(k) > 2 and k == name_key(y["name"])
        conflicts = []
        for field in ["country", "admiralty", "arlhs_id"]:
            if pd.notna(x[field]) and pd.notna(y[field]) and x[field] != y[field]:
                conflicts.append(field)
        adm = pd.notna(x.admiralty) and x.admiralty == y.admiralty
        basis = "review"
        if not conflicts:
            if adm and (same_name or distance <= 20):
                basis = "admiralty+position"
            elif same_name and distance <= 50:
                basis = "name+position"
        yield dict(
            left=left,
            right=right,
            meters=distance,
            basis=basis,
            conflict=",".join(conflicts),
        )


def project(d):
    # Complete linkage. A bridge through a record missing its identifier must never
    # unite two objects with conflicting official identifiers.
    edges = pd.DataFrame(pairs(d))
    valid = edges[edges.basis.ne("review")]
    ok = set(zip(valid.left, valid.right))
    groups = {k: frozenset([k]) for k in d.entity_id}
    for e in valid.sort_values(["basis", "meters", "left", "right"]).itertuples():
        cluster = groups[e.left] | groups[e.right]
        if all((a, b) in ok for a in cluster for b in cluster if a < b):
            for q in cluster:
                groups[q] = cluster
    verified = frozenset(["wd:Q2508238", "wd:Q109235124", "wd:Q109235341"])
    for k in verified:
        if k not in groups or not groups[k] <= verified:
            raise ValueError("Inspect Cape Hatteras linkage")
        groups[k] = verified
    d = d.copy()
    d["rank"] = (
        20 * d.has_coordinates.astype(int)
        + 8 * d.admiralty.notna()
        + 4 * d.qid.notna()
        + 2 * d.arlhs_id.notna()
        + d.tower_height_m.notna()
    )
    mapping = {}
    for entity in d.sort_values(
        ["rank", "entity_id"], ascending=[False, True]
    ).entity_id:
        if entity in mapping:
            continue
        for member in groups[entity]:
            mapping[member] = entity
    edges["merged"] = edges.left.map(mapping) == edges.right.map(mapping)
    edges.to_parquet(BASE / "station_pairs.parquet", index=False)
    d["station_id"] = d.entity_id.map(mapping)
    d["representative"] = d.entity_id.eq(d.station_id)
    d["resolution"] = d.entity_id.map(
        lambda k: (
            "Hatteras_review"
            if k in verified
            else ("singleton" if len(groups[k]) == 1 else "complete_link")
        )
    )
    d[["station_id", "entity_id", "representative", "resolution"]].to_parquet(
        BASE / "membership.parquet", index=False
    )
    station = d[d.representative].copy().drop(columns=["rank", "representative"])
    station["members"] = station.station_id.map(d.station_id.value_counts())
    station["year_station_established"] = pd.array([None] * len(station), dtype="Int16")
    station["dates_basis"] = "unset"
    for col in ("year_first_lit", "year_tower_built", "year_fresnel_upgrade"):
        station.loc[station[col].notna(), "dates_basis"] = "national_links"
    nps = pd.read_parquet(OUT / "history/nps_links.parquet")
    nps = (
        nps[nps.same_name & ~nps.multiple]
        .drop_duplicates("entity_id", keep=False)
        .set_index("entity_id")
    )
    mask = station.entity_id.isin(nps.index)
    station.loc[mask, "year_station_established"] = (
        station.loc[mask, "entity_id"].map(nps.year_station_established).values
    )
    station["nps_inventory_id"] = station.entity_id.map(nps.inventory_id)
    ok = (
        mask
        & station.year_tower_built.isna()
        & station.entity_id.map(nps.year_tower_built).notna()
    )
    station.loc[ok, "year_tower_built"] = (
        station.loc[ok, "entity_id"].map(nps.year_tower_built).values
    )
    station.loc[ok, "dates_basis"] = "NPS94_exact_state_name+nrhp_link"
    cape = station.station_id.eq("wd:Q2508238")
    if cape.sum() != 1:
        raise ValueError("Missing Hatteras")
    park = json.loads((OUT / "history/nps.json").read_text())["hatteras"]
    for col in ("year_first_lit", "year_tower_built", "year_fresnel_upgrade"):
        station.loc[cape, col] = park[col]
    station.loc[cape, "year_station_established"] = 1797
    station.loc[cape, "dates_basis"] = "NPS_CaHa+NPS94-284-1"
    station.loc[cape, "nps_inventory_id"] = "NPS94-284-1"
    station.to_parquet(BASE / "stations.parquet", index=False, compression="zstd")
    station.groupby(["continent", "country", "cohort"], dropna=False).size().rename(
        "stations"
    ).reset_index().to_csv(BASE / "station_coverage.csv", index=False)
    r = dict(
        entities=len(d),
        stations=len(station),
        coords=int(station.has_coordinates.sum()),
        countries=int(station.country.nunique()),
        sweden=int(station.country.eq("SE").sum()),
        continents=station.continent.fillna("unknown").value_counts().to_dict(),
        near_pairs=len(edges),
        merged_pairs=int(edges.merged.sum()),
        conflicts=int(edges.conflict.ne("").sum()),
        merged_groups=int(station.members.gt(1).sum()),
        max_group=int(station.members.max()),
        dates=station.filter(regex="^year_").count().to_dict(),
    )
    print(r)
    write(BASE / "stations.json", r)
    return station


if __name__ == "__main__":
    project(gpd.read_parquet(BASE / "PharosGlobal.parquet"))
