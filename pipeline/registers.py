"""Preserve national observations and candidate identities without silently adding aids to stations."""

import pandas as pd
import geopandas as gpd
from .catalog import AVAILABLE, BASE, clean, nearest
from .hydro import SHAPE
from .sources import OUT, sha, write

INPUTS = {
    "national/stations": AVAILABLE | {"de_bsh", "au_amsa"},
    "vintages/new_catalogs": {"fr_shom_balisage", "fi_vayla", "nl_rws"},
    "regional/stations_permissive": {
        "jp_jcg_meiji",
        "jp_jcg_supplements",
        "kr_khoa_litflt",
        "kr_khoa_lndmrk",
        "kr_mof_busan",
        "tw_motcmpb",
    },
}


def normalized(series):
    # Keep identifiers with their decimal component and suffix. No fuzzy matching of numbers.
    s = series.astype("string").str.upper().str.replace(r"\s+", "", regex=True)
    return s.where(s.str.fullmatch(r"[A-Z]\d{4}(?:\.\d+)?[A-Z]?"))


def link(d, sites):
    m = nearest(d, sites).set_index("i")
    primary = sites.loc[m.j].set_axis(m.index)
    rows = d.loc[m.index]
    a = normalized(rows.adm_id)
    b = normalized(primary.admiralty)
    source_unique = ~pd.DataFrame(dict(source=rows.source, code=a)).duplicated(
        keep=False
    )
    conflict = (a.notna() & b.notna() & a.ne(b)).fillna(False)
    unique = normalized(sites.admiralty)
    adm = (
        a.eq(b).fillna(False)
        & a.isin(unique[~unique.duplicated(keep=False)])
        & source_unique
    )
    same = rows.country.notna() & rows.country.eq(primary.country)
    name = rows.name.map(clean)
    agreement = name.str.len().ge(4) & name.eq(primary.name.map(clean))
    excluded = rows.station_type.str.contains(
        "buoy|virtual|lightship|float|beacon|ancillary|mooring|odas|spar|unlighted|racon",
        case=False,
        na=True,
    )
    ok = same & ~excluded & ~conflict & m.gap.gt(80)
    m["match_basis"] = pd.Series(None, dtype="string", index=m.index)
    m.loc[ok & agreement & m.m.lt(100), "match_basis"] = "name"
    m.loc[ok & adm & m.m.lt(250), "match_basis"] = "admiralty"
    m.loc[
        ok
        & primary.source.eq(rows.source)
        & primary.source_id.eq(rows.source_id)
        & m.m.lt(1),
        "match_basis",
    ] = "source"
    m["candidate_station_id"] = primary.station_id.where(m.match_basis.notna())
    return m.drop(columns="j").rename(columns={"m": "nearest_m", "gap": "next_gap_m"})


def assemble():
    parts = []
    report = {}
    for file, allow in INPUTS.items():
        path = OUT / (file + ".parquet")
        x = pd.read_parquet(path)
        if not set(allow) <= set(x.source):
            raise ValueError(file)
        y = x[x.source.isin(allow)].copy()
        report[file] = dict(rows=len(x), admitted=len(y), sha256=sha(path))
        parts.append(y)
    d = pd.concat(parts, ignore_index=True)
    if (
        d.duplicated(["source", "source_id"]).any()
        or d[["source", "source_id", "raw_sha256", "license", "url"]].isna().any().any()
    ):
        raise ValueError("National provenance")
    fr = d.source.eq("fr_shom_balisage") & d.station_type.eq("lighthouse")
    parents = gpd.read_file(SHAPE / "LNDMRK.shp").set_index("inspireId")
    for i, k in d.loc[fr, "source_id"].items():
        p = parents.loc[k.removeprefix("SHOM_")]
        if "33" not in str(p.FUNCTN).split(","):
            raise ValueError(k)
        d.loc[i, "station_type"] = (
            "tower_light_support"
            if "17" in str(p.CATLMK).split(",")
            else "light_support"
        )
    d.loc[d.source.eq("kr_khoa_lndmrk"), "station_type"] = "landmark_or_tower"
    # Preserve source meanings. These claims never assign station dates or current status.
    d = d.rename(
        columns={
            c: "reported_" + c for c in d if c.startswith("year_") or c == "status"
        }
    )
    d = d.drop(
        columns=["date_evidence_quote", "conversion_evidence_line"], errors="ignore"
    )
    d = d.join(link(d, pd.read_parquet(BASE / "stations.parquet")))
    d = d.sort_values(["source", "source_id"])
    dest = BASE / "registers.parquet"
    d.to_parquet(dest, index=False, compression="zstd")
    result = dict(
        inputs=report,
        rows=len(d),
        sources=d.source.nunique(),
        coordinates=int(d.nearest_m.count()),
        candidates=d.match_basis.value_counts().to_dict(),
        distinct_candidate_stations=d.candidate_station_id.nunique(),
        sha256=sha(dest),
    )
    write(BASE / "registers.json", result)
    print(result)


if __name__ == "__main__":
    assemble()
