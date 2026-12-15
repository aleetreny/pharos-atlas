"""Offline checks on the public ZIP. No local database or third-party modules needed."""

import csv
import hashlib
import io
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import unquote
from zipfile import ZipFile

COUNTS = {
    "stations": 14612,
    "light_signals": 11267,
    "fog_signals": 416,
    "first_light": 210,
    "luminous_range": 7466,
}


def check(test, context):
    if not test:
        raise ValueError(context)


def verify(blob):
    with ZipFile(io.BytesIO(blob)) as z:
        names = {k + ".csv" for k in COUNTS} | {
            "stations.geojson",
            "README.md",
            "CODEBOOK.md",
            "SOURCES.txt",
            "CITATION.cff",
            "manifest.json",
            "SHA256SUMS",
        }
        check(
            set(z.namelist()) == names and len(z.namelist()) == len(names),
            "ZIP contents",
        )
        check(z.testzip() is None, "CRC")
        payload = {f: z.read(f) for f in names}
    sha = "".join(
        f"{hashlib.sha256(payload[f]).hexdigest()}  {f}\n"
        for f in sorted(names - {"SHA256SUMS"})
    )
    check(sha.encode() == payload["SHA256SUMS"], "SHA-256")
    m = json.loads(payload["manifest.json"])
    check(
        m["doi"] == "10.5281/zenodo.25259968" and m["version"] == "1.0.0",
        "Dataset identity",
    )
    for doc in ["CITATION.cff", "README.md", "SOURCES.txt"]:
        check(m["doi"].encode() in payload[doc], doc)
    rows = {}
    for name, n in COUNTS.items():
        path = name + ".csv"
        data = list(csv.DictReader(io.StringIO(payload[path].decode("utf-8"))))
        check(n == len(data) == m["tables"][path]["rows"], path)
        check(list(data[0]) == m["tables"][path]["fields"], path)
        check(all(None not in rec and None not in rec.values() for rec in data), path)
        rows[name] = {s["station_id"]: s for s in data}
        check(
            len(rows[name]) == n and rows[name].keys() <= rows["stations"].keys(), name
        )
    st = rows["stations"]
    check(len({s["country_code"] for s in st.values()} - {""}) == 173, "Countries")
    check(Counter(s["country_code"] for s in st.values())["NA"] == 5, "Namibia")
    for key, n in (
        ("country_code", 14576),
        ("tower_height_m", 9559),
        ("focal_height_m", 10588),
        ("range_nm", 10299),
    ):
        check(sum(bool(r[key]) for r in st.values()) == n, key)
    check(sum(int(r["code_conflict"]) for r in st.values()) == 267, "Code conflicts")
    fc = json.loads(payload["stations.geojson"])
    check(
        fc["type"] == "FeatureCollection"
        and len(fc["features"]) == m["geojson_features"] == len(st),
        "GeoJSON",
    )
    for sid, f in zip(st, fc["features"], strict=True):
        v = st[sid]
        x, y = float(v["longitude"]), float(v["latitude"])
        check(
            f["id"] == sid
            and unquote(v["chart_url"])
            == "https://aleetreny.github.io/pharos-atlas/#light=" + sid,
            sid,
        )
        check(
            -180 <= x <= 180
            and -90 <= y <= 90
            and f["geometry"] == {"type": "Point", "coordinates": [x, y]},
            sid,
        )
        check(
            {k: "" if a is None else str(a) for k, a in f["properties"].items()} == v,
            sid,
        )
        check((v["country_basis"] == "unknown") == (v["country_code"] == ""), sid)
    for name, n in (("light_signals", 10341), ("fog_signals", 328)):
        timed = 0
        for sid, v in rows[name].items():
            if not v["steps_ms"]:
                continue
            steps = json.loads(v["steps_ms"])
            check(
                all(type(x) is int and x != 0 for x in steps)
                and sum(map(abs, steps)) == int(v["period_ms"]),
                sid,
            )
            if name == "fog_signals":
                check(min(steps) > 0 and len(steps) == 2 * int(v["blasts"]), sid)
            else:
                # Alternating coloured lights can remain lit throughout the cycle.
                if v["characteristic"] == "AL" and min(steps) > 0:
                    check(len(set(v["colours"])) > 1 and len(steps) >= 2, sid)
                else:
                    check(min(steps) < 0 < max(steps), sid)
            timed += 1
        check(timed == n, name)
    check(
        Counter(v["timing"] for v in rows["light_signals"].values())
        == {
            "published": 5057,
            "published_repeated": 74,
            "constant": 743,
            "equal_halves": 876,
            "assumed_widths": 3978,
            "assumed_period": 356,
            "timing_conflict": 128,
            "insufficient": 55,
        },
        "Signal quality",
    )
    for sid, v in rows["first_light"].items():
        check(v["source_url"].startswith("https://") and v["source_terms"], sid)
        if v["date_first_lit"]:
            check(
                date.fromisoformat(v["date_first_lit"]).year
                == int(v["year_first_lit"]),
                sid,
            )
    for sid, v in rows["luminous_range"].items():
        check(
            float(v["clear_nm"]) >= float(v["haze_nm"]) >= float(v["fog_nm"]) > 0, sid
        )
    print("Verified", COUNTS)


if __name__ == "__main__":
    verify(Path(sys.argv[1]).read_bytes())
