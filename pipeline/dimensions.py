"""Keep documentary dimensions, station claims and image-derived silhouettes distinct."""

import json
from urllib.parse import urlencode
import pandas as pd
from .sources import OUT, fetch, sha, write, WD
from .registry import values

BASE = OUT / "global"
TYPES = {"149": "architecture", "186": "material", "9597": "lens", "1419": "shape"}
BODIE = "wd:Q4286384"
CAPE = "wd:Q2508238"


def declarations():
    rows = []
    for prop, field in TYPES.items():
        for q, r in values(prop):
            term = r["v"]["value"].split("/")[-1]
            if not (term.startswith("Q") and term[1:].isdigit()):
                raise ValueError(term)
            rows.append(
                dict(entity_id="wd:" + q, property="P" + prop, kind=field, term=term)
            )
    d = pd.DataFrame(rows).drop_duplicates()
    query = (
        """SELECT ?id ?en ?es WHERE { VALUES ?id { """
        + " ".join("wd:" + k for k in sorted(d.term.unique()))
        + """ }
OPTIONAL { ?id rdfs:label ?en FILTER(lang(?en) = "en") }
OPTIONAL { ?id rdfs:label ?es FILTER(lang(?es) = "es") } }"""
    )
    path = fetch(
        "wikidata/design_terms.json",
        WD + urlencode(dict(query=query, format="json")),
        "CC0",
        "results",
        attempts=1,
    )
    terms = pd.DataFrame(
        [
            {k: v["value"] for k, v in r.items()}
            for r in json.loads(path.read_bytes())["results"]["bindings"]
        ]
    )
    terms["term"] = terms.pop("id").str.split("/").str[-1]
    members = pd.read_parquet(BASE / "membership.parquet")
    data = d.merge(terms, on="term", how="left", validate="m:1").merge(
        members[["entity_id", "station_id"]], on="entity_id", how="left", validate="m:1"
    )
    if data.station_id.isna().any():
        raise ValueError("Unlinked declaration")
    data["multivalued"] = (
        data.groupby(["station_id", "property"]).term.transform("nunique") > 1
    )
    data["source_url"] = (
        "https://www.wikidata.org/wiki/" + data.entity_id.str[3:] + "#" + data.property
    )
    data["license"] = "CC0-1.0"
    data["lens_order"] = data.term.map(
        dict(
            Q5958548="hyper",
            Q24629368="meso",
            Q24629112="1",
            Q24629134="2",
            Q24629169="3",
            Q24629235="3.5",
            Q24629281="4",
            Q24628998="5",
            Q24629348="6",
        )
    )
    if not data.loc[data.lens_order.notna(), "kind"].eq("lens").all():
        raise ValueError("Misassigned optical claim")
    data["dated_installation"] = False
    data.to_parquet(BASE / "design_claims.parquet", index=False, compression="zstd")
    print(data.groupby("kind").station_id.agg(["size", "nunique"]))
    print(data[data.kind == "lens"].en.value_counts(dropna=False))
    return data


def ground_truth():
    body = fetch(
        "dimensions/bodie.pdf",
        "https://npgallery.nps.gov/NRHP/GetAsset/NRHP/03000607_text",
        "NPS measurements, no text redistribution",
    )
    cape = fetch(
        "dimensions/caha.html",
        "https://www.nps.gov/caha/learn/historyculture/constructionandmaintenancefaqs.htm",
        "NPS measurements, no text redistribution",
    )
    if (
        sha(body) != "1aca769cbf4e6fe82590aa911f817ee048c6d00dea074ceda8d8e75b9745532d"
        or sha(cape)
        != "fcb70359537bf097a191c785eb3db47ff8ea78c652d720f13b7403e408d9328b"
    ):
        raise ValueError("Audit architectural sources")

    def fact(station, source, locator, **numbers):
        attrs = json.loads(
            source.with_suffix(source.suffix + ".meta.json").read_bytes()
        )
        return dict(
            station_id=station,
            url=attrs["url"],
            sha256=sha(source),
            locator=locator,
            **{k + "_mm": round(304.8 * v, 3) for k, v in numbers.items()},
        )

    data = [
        fact(
            CAPE,
            cape,
            "Construction and Maintenance, height and dimensions",
            height_peak=193.20,
            height_rod=198.49,
            lower_gallery=165 + 0.5 / 12,
            base_height=21 + 9.5 / 12,
            base_width=37 + 5 / 12,
            base_top_width=32.5,
            column_bottom_diameter=32 + 5.5 / 12,
            focal_msl=192.2,
        ),
        fact(
            BODIE,
            body,
            "NRHP 03000607, section 7 pp. 6–9",
            height_ventilator=164.4,
            focal_above_ground=150,
            focal_mhw=156,
            foundation_diameter=28,
            parapet_diameter=16 + 8 / 12,
            band_height=22,
            lens_inner_diameter=6 + 9 / 16 / 12,
        ),
    ]
    data[1]["original_fresnel"] = dict(
        order=1,
        maker="Barbier and Fenestre",
        made=1871,
        exhibited="1872-10-01",
        central_panels=8,
        upper_panels=16,
        upper_prisms_per_panel=18,
        lower_panels=7,
        lower_prisms_per_panel=8,
        installation="third tower",
        station_origin=False,
    )
    write(
        BASE / "measured.json",
        dict(attribution="National Park Service, USA", observations=data),
    )
    return data


if __name__ == "__main__":
    ground_truth()
    declarations()
