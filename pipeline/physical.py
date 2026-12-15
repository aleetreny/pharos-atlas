"""Dimensioned tower observations, a Fresnel metrology table and checks on a second NGA vintage."""

import html, json, re
import numpy as np
import pandas as pd
from .attributes import CORE, DETAIL
from .nps import OPT
from .sources import OUT, fetch, sha, write
from .chronology import coords
from .optics.photometry import blondel_rey

D = OUT / "global"
SECONDARY = "https://artwaste.land/data/navigation-lights/"


def laboratory():
    p = fetch("national_reference/optics.html", OPT, "USLHS reference only")
    rows = []
    names = ["hyper", "meso", "1", "2", "3", "3.5", "4", "5", "6"]
    for tr in re.findall("<tr.*?</tr>", p.read_text(), re.S):
        line = " ".join(html.unescape(re.sub("<[^>]*>", " ", tr)).split())
        m = re.search(r"([\d.]+) mm\. [\d.]+ inches ([\d.]+) inches", line)
        if m:
            rows.append(
                dict(
                    order=names[len(rows)],
                    focal_mm=float(m[1]),
                    height_mm=round(float(m[2]) * 25.4, 3),
                    url=OPT,
                )
            )
    if [r["focal_mm"] for r in rows] != [
        1330,
        1125,
        920,
        700,
        500,
        375,
        250,
        187.5,
        150,
    ]:
        raise ValueError("Changed USLHS table")
    ref = pd.read_parquet(OUT / "national/uslhs_fresnel_lenses.parquet")
    ref["order"] = ref.lens_order.replace({"Hyper-radial": "hyper"})
    # Count only explicit whole orders. Reproductions remain distinguishable.
    freq = (
        ref[ref["order"].isin(names) & ref.manufacturer.notna()]
        .groupby(["order", "manufacturer"])
        .size()
        .rename("n_inventory_records")
        .reset_index()
    )
    freq.to_parquet(OUT / "research_only/manufacturers.parquet", index=False)
    pd.DataFrame(rows).to_parquet(D / "lens_dimensions.parquet", index=False)
    response = [
        dict(colour=c, duration_ms=t, fraction=blondel_rey(1, t / 1000, c))
        for c in ["W", "B"]
        for t in [10, 20, 50, 100, 200, 500, 1000, 2000, 5000]
    ]
    write(
        D / "laboratory.json",
        dict(
            source_sha256=sha(p),
            orders=rows,
            rectangular_flash_response=response,
            peak_required=True,
            nominal_visibility_nm=10,
            illuminance_lux=2e-7,
            manufacturer_record_count=int(freq.n_inventory_records.sum()),
        ),
    )
    print(
        "manufacturer labels",
        freq.manufacturer.nunique(),
        int(freq.n_inventory_records.sum()),
    )


def heights():
    stations = pd.read_parquet(D / "membership.parquet")
    wd = pd.read_parquet(
        D / "PharosGlobal.parquet", columns=["entity_id", "tower_height_m", "license"]
    )
    wd = wd.dropna(subset="tower_height_m").copy()
    wd["record_id"] = wd.entity_id
    wd["basis"] = np.where(
        wd.entity_id.str.startswith("wd:"), "P2048", "national_height"
    )
    a = pd.read_parquet(D / "lights.parquet")
    s = pd.read_parquet(OUT / "hybrid/structures.parquet")
    t = a[["entity_id", "record_id", "license", "light_id", "focal_m"]].merge(
        s, on="record_id", validate="1:1"
    )
    t = t[t.tower_m.notna()].copy()
    t["basis"] = "NGA_structure_ft"
    t["tower_height_m"] = t.tower_m
    columns = "entity_id record_id light_id tower_height_m basis license shape base pattern focal_m".split()
    both = pd.concat(
        [p.reindex(columns=columns) for p in (wd, t)], ignore_index=True
    ).merge(stations[["entity_id", "station_id"]], on="entity_id", validate="m:1")
    g = both.groupby("station_id").tower_height_m
    both["spread_m"] = g.transform("max") - g.transform("min")
    both["conflict"] = both.spread_m.gt(np.maximum(2.0, 0.1 * g.transform("median")))
    both["dimension_mm"] = (both.tower_height_m * 1000).round().astype("int32")
    both["silhouette_basis"] = np.where(
        both["shape"].notna() & both["shape"].ne("unknown"),
        "form_and_height",
        "height_only",
    )
    both.to_parquet(D / "tower_observations.parquet", index=False, compression="zstd")
    write(
        D / "ontology.json",
        dict(
            primary=CORE,
            visual_hypotheses=DETAIL,
            unknown="unobserved",
            photo_colours=False,
        ),
    )
    print(
        len(both),
        both.station_id.nunique(),
        both[both.conflict].station_id.nunique(),
        both.silhouette_basis.value_counts().to_dict(),
    )


def second_vintage():
    for f in ("manifest.json", "sources.json", "README.md", "lights.jsonl"):
        path = fetch(
            "nga/reference/" + f,
            SECONDARY + f,
            "Artificial Wasteland + NGA, see sources.json",
        )
    if sha(path) != "edb567da163529ad6c34e54cc744159921834350b82a8a361147d3a8b1085832":
        raise ValueError("Re-audit NGA comparator")
    other = pd.read_json(path, lines=True)
    if len(other) != 40559:
        raise ValueError("Truncated comparator")
    other[["source_id", "char_no"]] = other.id.str.extract(r"^(\d+-[^_]+)_.*-(\d+)$")
    other["char_no"] = pd.to_numeric(other.char_no)
    old = pd.read_parquet(OUT / "lights.parquet")
    old = old[old.source.eq("nga")].copy()
    keys = ["source_id", "char_no"]
    left = old.dropna(subset=keys).drop_duplicates(keys, keep=False)
    right = other.dropna(subset=keys).drop_duplicates(keys, keep=False)
    a = left.merge(right, on=keys, suffixes=("", "_new"), validate="1:1")
    a["meters"] = np.linalg.norm(
        coords(a) - coords(a[["lat_new", "lon_new"]].set_axis(["lat", "lon"], axis=1)),
        axis=1,
    )
    d = a.merge(
        pd.read_parquet(OUT / "signals.parquet", columns=["record_id", "signature"]),
        on="record_id",
        how="left",
        validate="1:1",
    )
    sig = d.signature.fillna("{}").map(json.loads)
    d["period_ms"] = sig.map(lambda x: x.get("period_ms"))
    d["new_ms"] = (d.period_s * 1000).round()
    d["new_colours"] = d.colours.map(lambda x: "".join(sorted({v.upper() for v in x})))
    d["ours"] = sig.map(lambda x: "".join(sorted(set(x.get("colors", [])))))
    d["identical_text"] = (
        d.characteristic.str.split("\n").str[0].str.strip()
        == d.characteristic_new.str.strip()
    )
    keep = d[d.meters.le(100) & d.identical_text]
    per = keep[keep.period_status.eq("printed")].dropna(subset=["period_ms", "new_ms"])
    color = keep[keep.new_colours.ne("") & keep.ours.ne("")]
    stats = dict(
        reference=SECONDARY,
        source_sha256=sha(path),
        reference_rows=len(other),
        reference_unique_keys=len(right),
        matched_unique=len(d),
        within_100m=int(d.meters.le(100).sum()),
        same_text=len(keep),
        printed_period_pairs=len(per),
        identical_period=int(per.period_ms.eq(per.new_ms).sum()),
        colour_pairs=len(color),
        identical_colours=int(color.new_colours.eq(color.ours).sum()),
    )
    print(stats)
    d[
        [
            "record_id",
            "id",
            "meters",
            "identical_text",
            "period_status",
            "period_ms",
            "new_ms",
            "new_colours",
            "ours",
        ]
    ].to_parquet(OUT / "research_only/nga_comparison.parquet", index=False)
    write(OUT / "research_only/nga_comparison.json", stats)


if __name__ == "__main__":
    laboratory()
    heights()
    second_vintage()
