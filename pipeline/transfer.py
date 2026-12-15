"""External admission checks on previously unscored official source labels. Never a training input."""

import pandas as pd
from .catalog import nearest
from .classify import measures
from .sources import OUT, sha, write

POSITIVE = {"lighthouse", "historic_lighthouse"}
FLOATING = {"buoy", "spar_buoy", "mooring_buoy", "lightfloat_or_odas"}
# Hard negatives include direction and port lights. A directional aid can live on a historic tower.
FIXED = {
    "beacon",
    "beacon_cardinal",
    "beacon_lateral",
    "beacon_special",
    "beacon_isolated_danger",
    "port_light",
    "leading_light",
    "range_light",
    "harbor_light",
    "lighted_pillar_beacon",
}
SOURCES = ("vintages/new_catalogs", "regional/stations_permissive")
DEST = OUT / "research_only/transfer"


def benchmark(official, aid, previous, radius=75):
    labelled = official[official.station_type.isin(POSITIVE | FLOATING | FIXED)].copy()
    matches = nearest(labelled, aid)
    keep = matches[(matches.m < radius) & (matches.gap > 100)].copy()
    keep = keep.join(
        labelled[["source", "source_id", "country", "station_type"]], on="i"
    )
    keep["positive"] = keep.station_type.isin(POSITIVE)
    disputed = keep.groupby("j").positive.transform("nunique").gt(1)
    unique = (
        keep[~disputed].sort_values(["m", "source", "source_id"]).drop_duplicates("j")
    )
    z = unique.join(
        aid[["id", "qid", "core", "extended", "pred", "weak_label"]], on="j"
    ).drop(columns=["i", "j"])
    z["seen"] = z.id.isin(previous)
    return z.reset_index(drop=True), dict(
        labelled=len(labelled),
        positional=len(keep),
        conflicts=int(keep.loc[disputed, "j"].nunique()),
        previous=int(z.seen.sum()),
    )


def evaluate(x):
    def score(t):
        return {
            k: measures(t.positive.to_numpy(), t[k].to_numpy())
            for k in ("pred", "core", "extended")
        }

    return {
        "with_fixed_negatives": score(x),
        "light_vs_floating": score(x[~x.station_type.isin(FIXED)]),
        "without_qid": score(x[x.qid.isna()]),
        "with_qid": score(x[x.qid.notna()]),
        "without_weak_label": score(x[x.weak_label.lt(0)]),
        "by_source": {k: score(v) for k, v in x.groupby("source")},
        "by_class": {k: score(v) for k, v in x.groupby("station_type")},
    }


def build():
    paths = {
        p: OUT / (p + ".parquet")
        for p in (
            *SOURCES,
            "classified",
            "global/components",
            "research_only/national_validation",
        )
    }
    aid = pd.read_parquet(paths["classified"])
    components = pd.read_parquet(paths["global/components"])
    primaries = components[components.is_primary]
    aid["core"] = aid.id.isin(
        primaries.loc[primaries.stratum.eq("catalog"), "parent_light_id"]
    )
    aid["extended"] = aid.id.isin(primaries.parent_light_id)
    if not aid.id.is_unique or aid.extended.sum() != len(primaries):
        raise ValueError("Unresolved source keys")
    aid["pred"] = aid.held_out.where(aid.weak_label.ge(0), aid.score).ge(
        aid.cutoff.fillna(aid.cutoff.median())
    )
    previous = set(pd.read_parquet(paths["research_only/national_validation"]).id)
    official = pd.concat(
        [pd.read_parquet(paths[p]) for p in SOURCES], ignore_index=True
    )
    # Reproduce the historical test without rewriting its labels after seeing errors.
    # BC250 actually contains both faróis and faroletes. New comparisons use roles.py.
    historical = official.source.eq("br_ibge_bc250")
    if not official.loc[historical, "structure_desc"].eq("Farol ou farolete").all():
        raise ValueError("Check BC250 vintage")
    official.loc[historical, "station_type"] = "lighthouse"
    report = {
        "inputs": {p: sha(path) for p, path in paths.items()},
        "radii": {},
        "status": "historical_control_only",
        "mixed_ibge_group_as_positive": True,
    }
    DEST.mkdir(parents=True, exist_ok=True)
    for radius in (75, 25, 150):
        t, counts = benchmark(official, aid, previous, radius)
        sample = t[~t.seen]
        report["radii"][radius] = dict(filters=counts, **evaluate(sample))
        if radius == 75:
            t.to_parquet(DEST / "pairs.parquet", index=False, compression="zstd")
        print(radius, counts, report["radii"][radius]["with_fixed_negatives"])
    report["full_control_sha256"] = sha(DEST / "pairs.parquet")
    # Keep source-level tests with unresolved terms local, including mixed labels.
    stored = pd.read_parquet(DEST / "pairs.parquet")
    public = stored[~stored.source.isin({"ar_shn_wfs", "co_dimar", "br_ibge_bc250"})]
    public.to_parquet(DEST / "pairs_public.parquet", index=False, compression="zstd")
    report["rows_local_only"] = len(stored) - len(public)
    report["pairs_sha256"] = sha(DEST / "pairs_public.parquet")
    write(DEST / "report.json", report)
    # Source overlap is assessed inside the separate ODbL area. It cannot change admission.
    osm = set(pd.read_parquet(OUT / "odbl/osm_validation.parquet").id)
    t = pd.read_parquet(DEST / "pairs.parquet")
    novel = t[~t.seen & ~t.id.isin(osm)]
    write(
        OUT / "odbl/transfer.json",
        dict(overlap=int((~t.seen & t.id.isin(osm)).sum()), **evaluate(novel)),
    )


if __name__ == "__main__":
    build()
