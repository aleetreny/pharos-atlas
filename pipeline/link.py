"""Probabilistic crosswalk with ID checks, conservative one-to-one acceptance and runner-ups."""

import re
import unicodedata
import numpy as np
import pandas as pd
from splink import DuckDBAPI, SettingsCreator, Linker, block_on
import splink.comparison_library as cl
from .sources import OUT


def norm(value):
    if pd.isna(value):
        return None
    text = (
        unicodedata.normalize("NFKD", value.casefold())
        .encode("ascii", "ignore")
        .decode()
    )
    text = re.sub(
        r"\b(lighthouse|light|faro|phare|farol|fyr|leuchtturm|de|del|el|the|la|le|du|of|den|der|van)\b",
        " ",
        text,
    )
    text = " ".join(re.findall(r"[a-z0-9]+", text))
    return text if len(text) > 2 else None


def key(s):
    if pd.isna(s):
        return None
    m = re.fullmatch(r"(\d+)-(\d+)(?:\.(\d+))?", s.strip())
    if not m:
        return s.strip()
    tail = (m[3] or "").rstrip("0")
    return f"{int(m[1])}-{int(m[2])}" + ("." + tail if tail else "")


def distance(a, b, x, y):
    lat1, lon1, lat2, lon2 = map(np.radians, (a, b, x, y))
    hav = (
        np.sin((lat1 - lat2) / 2) ** 2
        + np.cos(lat1) * np.cos(lat2) * np.sin((lon1 - lon2) / 2) ** 2
    )
    return 12742000 * np.arcsin(np.sqrt(np.clip(hav, 0, 1)))


def reference():
    lights = pd.read_parquet(OUT / "lights.parquet")
    lights["id"] = lights.source + ":" + lights.source_id
    lights["primary"] = lights.char_no.fillna(1).eq(1)
    lights["complete"] = (
        lights[["lat", "range_nm", "focal_m", "structure", "characteristic"]]
        .notna()
        .sum(axis=1)
    )
    lights = lights.sort_values(
        ["primary", "complete", "notice", "record_id"],
        ascending=[False, False, False, True],
    )
    lights = lights.drop_duplicates("id").dropna(subset=["lat", "lon"]).copy()
    lights["catalog_no"] = lights.source_id.map(key)
    return lights


def inputs(frame, uid, catalog):
    sub = frame.dropna(subset=["lat", "lon"]).copy()
    sub["unique_id"] = sub[uid]
    sub["label"] = sub.name.map(norm)
    sub["catalog_no"] = catalog.reindex(sub.index).map(key)
    # Overlapping geographic cells, no rounding at a single arbitrary meridian.
    blocks = []
    for i, (x, y) in enumerate(((0, 0), (0, 0.5), (0.5, 0), (0.5, 0.5))):
        k = f"block_{i}"
        sub[k] = (
            np.floor(sub.lat * 40 + x) * 20000
            + np.floor((sub.lon % 360) * 10 + y) % 3600
        ).astype(int)
        blocks.append(k)
    return sub[
        ["unique_id", "lat", "lon", "label", "admiralty", "catalog_no"] + blocks
    ].reset_index(drop=True)


def predict(wd, stations, source):
    a = inputs(wd, "source_id", wd[source + "_id"])
    b = inputs(stations, "id", stations["catalog_no"])
    db = DuckDBAPI()
    # Explicit Fellegi-Sunter assumptions for the blocked population. Not calibrated probabilities.
    settings = SettingsCreator(
        link_type="link_only",
        probability_two_random_records_match=0.13,
        blocking_rules_to_generate_predictions=[
            block_on("catalog_no"),
            block_on("admiralty"),
        ]
        + [block_on(f"block_{i}") for i in range(4)],
        comparisons=[
            cl.DistanceInKMAtThresholds("lat", "lon", [0.03, 0.10, 0.30, 1]).configure(
                m_probabilities=[0.49, 0.30, 0.15, 0.05, 0.01],
                u_probabilities=[0.002, 0.008, 0.04, 0.20, 0.75],
            ),
            cl.JaroWinklerAtThresholds("label", [0.9, 0.7]).configure(
                m_probabilities=[0.23, 0.16, 0.23, 0.38],
                u_probabilities=[0.002, 0.015, 0.08, 0.903],
            ),
            cl.ExactMatch("catalog_no").configure(
                m_probabilities=[0.85, 0.15], u_probabilities=[0.003, 0.997]
            ),
        ],
        additional_columns_to_retain=["admiralty"],
    )
    link = Linker(
        [
            db.register(a, dataset_display_name="a_wd"),
            db.register(b, dataset_display_name="b_" + source),
        ],
        settings,
    )
    pairs = link.inference.predict().as_pandas_dataframe()
    if not pairs.unique_id_l.str.startswith("Q").all():
        raise ValueError("Unexpected orientation")
    pairs["meters"] = distance(pairs.lat_l, pairs.lon_l, pairs.lat_r, pairs.lon_r)
    same = pairs.admiralty_l.eq(pairs.admiralty_r) & pairs.admiralty_l.notna()
    cat = pairs.catalog_no_l.eq(pairs.catalog_no_r) & pairs.catalog_no_l.notna()
    conflict = (pairs.admiralty_l.notna() & pairs.admiralty_r.notna() & ~same) | (
        pairs.catalog_no_l.notna() & pairs.catalog_no_r.notna() & ~cat
    )
    pairs["evidence"] = np.select(
        [same & cat, same, cat],
        ["both", "admiralty", "catalog"],
        default="location_name",
    )
    pairs["conflict"] = conflict
    # Do not let duplicated/distant catalog codes silently overrule geography.
    floating = stations.loc[
        stations.aid_subtype.eq("FL")
        | stations.name.str.contains(
            r"\b(?:buoy|lightship|lightfloat|lightvessel)\b", case=False, na=False
        ),
        "id",
    ]
    pairs["floating_replacement"] = pairs.unique_id_r.isin(floating)
    pairs["eligible"] = (
        ~pairs.floating_replacement
        & ~conflict
        & (
            ((same | cat) & pairs.meters.le(600))
            | (
                pairs.meters.le(250)
                & pairs.match_probability.ge(0.98)
                & pairs.gamma_label.ge(1)
            )
            | (pairs.meters.le(30) & pairs.match_probability.ge(0.93))
        )
    )
    pairs = pairs.sort_values(
        ["eligible", "match_probability", "meters", "unique_id_l", "unique_id_r"],
        ascending=[False, False, True, True, True],
    )
    ok = pairs[pairs.eligible]
    reject = pd.Series(False, index=pairs.index)
    for col in ["unique_id_l", "unique_id_r"]:
        top = ok.groupby(col).match_weight.transform("max")
        close = ok.loc[top - ok.match_weight < 2, col]
        reject |= pairs[col].isin(close[close.duplicated()]) | pairs.index.isin(
            ok.index[ok.duplicated(col)]
        )
    pairs["accepted"] = pairs.eligible & ~reject
    pairs = pairs.rename(columns={"unique_id_l": "qid", "unique_id_r": "id"})
    result = pairs[
        [
            "qid",
            "id",
            "meters",
            "match_probability",
            "match_weight",
            "evidence",
            "conflict",
            "floating_replacement",
            "eligible",
            "accepted",
        ]
    ]
    return result


def build():
    wd = pd.read_parquet(OUT / "wikidata.parquet")
    station = reference()
    frames = []
    for source, g in station.groupby("source"):
        pairs = predict(wd, g, source)
        print(
            source, len(pairs), pairs[pairs.accepted].evidence.value_counts().to_dict()
        )
        frames.append(pairs)
    cross = pd.concat(frames, ignore_index=True)
    if not cross.loc[cross.accepted, "id"].is_unique:
        raise ValueError("Multiple identities")
    cross.to_parquet(OUT / "link_candidates.parquet", index=False, compression="zstd")
    table = station.merge(cross[cross.accepted], on="id", how="left", validate="1:1")
    table.to_parquet(OUT / "stations.parquet", index=False, compression="zstd")


if __name__ == "__main__":
    build()
