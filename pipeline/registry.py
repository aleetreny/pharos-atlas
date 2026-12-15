"""Wikidata best-rank claims and ODbL layers. Never use P571 as a lighting event."""

import json
import re
from collections import defaultdict
from urllib.parse import unquote

import pandas as pd
from .lights import admiralty
from .sources import OUT, RAW, PROPS, write


def values(key):
    def items(k):
        return json.loads((RAW / f"wikidata/{k}.json").read_bytes())["results"][
            "bindings"
        ]

    rows = items(key)
    if key not in ("ids", "iso", "class"):
        rows += items("extra_" + key)
    for row in rows:
        yield row["id"]["value"].split("/")[-1], row


def single(vs):
    return next(iter(vs)) if len(vs) == 1 else None


def amount(rows, in_nm=False):
    m = {"Q11573": 1, "Q3710": 0.3048, "Q93318": 1852, "Q828224": 1000}
    converted = {
        round(float(x["v"]["value"]) * m[u] / (1852 if in_nm else 1), 4)
        for x in rows
        if (u := x["unit"]["value"].split("/")[-1]) in m
    }
    return single(converted)


def wd():
    base = {q for q, r in values("ids")}
    all_ids = {q for q, r in values("class")}
    if not base <= all_ids:
        raise ValueError("Wikidata query drift")
    iso = {q: r["v"]["value"] for q, r in values("iso")}
    buckets = defaultdict(lambda: defaultdict(list))
    for k in PROPS + ["labels", "2923_units", "2929_units", "2048_units", "date"]:
        for q, r in values(k):
            buckets[q][k].append(r)
    out = []
    for q in sorted(all_ids):
        b = buckets[q]

        def claims(k):
            return {
                r["v"]["value"].removeprefix("http://www.wikidata.org/entity/")
                for r in b[str(k)]
            }

        point = single(claims(625))
        m = re.fullmatch(r"Point\(([-.\d]+) ([-.\d]+)\)", point or "")
        lon, lat = map(float, m.groups()) if m else (None, None)
        labels = {r["v"].get("xml:lang"): r["v"]["value"] for r in b["labels"]}
        years = {
            int(t[:4])
            for r in b["date"]
            if int(r["precision"]["value"]) >= 9
            and re.match(r"^\d{4}-", (t := r["v"]["value"]))
        }
        name = labels.get("en") or next(iter(sorted(labels.values())), q)
        out.append(
            dict(
                source="wd",
                source_id=q,
                direct=q in base,
                name=name,
                lat=lat,
                lon=lon,
                country=single({iso[x] for x in claims(17) if x in iso}),
                p571=single(years),
                p571_all=sorted(claims(571)),
                p729_all=sorted(claims(729)),
                p576_all=sorted(claims(576)),
                coord_count=len(claims(625)),
                admiralty=admiralty(single(claims(3562))),
                nga_id=single(claims(3563)),
                uscg_id=single(claims(3723)),
                arlhs_id=single(claims(2980)),
                focal_m=amount(b["2923_units"]),
                range_nm=amount(b["2929_units"], True),
                height_m=amount(b["2048_units"]),
                lens=sorted(claims(9597)),
                photo=[
                    unquote(x.split("/Special:FilePath/")[-1])
                    for x in sorted(claims(18))
                ],
                category=sorted(claims(373)),
                property_values=json.dumps(
                    {p: sorted(claims(p)) for p in PROPS if b[p]}, ensure_ascii=False
                ),
            )
        )
    frame = pd.DataFrame(out).astype({"p571": "Int64"})
    frame.to_parquet(OUT / "wikidata.parquet", index=False, compression="zstd")
    print(
        "WD",
        len(frame),
        frame[["lat", "country", "p571", "height_m", "focal_m", "range_nm"]]
        .count()
        .to_dict(),
    )
    print("unresolved", len(set(buckets) - all_ids))


def osm():
    rows = {}
    mismatches = 0
    for kind in ("tower", "type", "signal", "sector"):
        data = json.loads((RAW / f"odbl/{kind}.json").read_bytes())
        for obj in data["elements"]:
            key = f"{obj['type']}/{obj['id']}"
            if key in rows and rows[key]["raw"] != obj:
                mismatches += 1
            d = rows.setdefault(key, dict(raw=obj, sources=[]))
            d["sources"].append(kind)
    out = []
    for key, d in sorted(rows.items()):
        obj = d["raw"]
        t = obj["tags"]
        pos = obj.get("center", obj)
        out.append(
            dict(
                osm_id=key,
                lat=pos.get("lat"),
                lon=pos.get("lon"),
                name=t.get("name") or t.get("seamark:name"),
                wikidata=t.get("wikidata"),
                kind=t.get("seamark:type"),
                tower=t.get("man_made") == "lighthouse",
                queries=d["sources"],
                tags=json.dumps(t, ensure_ascii=False, sort_keys=True),
            )
        )
    path = OUT / "odbl"
    path.mkdir(exist_ok=True)
    frame = pd.DataFrame(out)
    frame.to_parquet(path / "seamarks.parquet", index=False, compression="zstd")
    write(
        path / "license.json",
        {
            "attribution": "© OpenStreetMap contributors",
            "license": "ODbL-1.0",
            "source": "https://www.openstreetmap.org/copyright",
            "conflicts_between_queries": mismatches,
        },
    )
    print("OSM", len(frame), mismatches, "conflicts", frame.tower.sum(), "towers")


if __name__ == "__main__":
    wd()
    osm()
