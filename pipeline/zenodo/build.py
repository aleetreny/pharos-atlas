"""Build only the documented Pharos Atlas dataset from the approved chart selection."""

import csv
import hashlib
import io
import json
from pathlib import Path
from urllib.parse import quote, urlsplit
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import duckdb

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = ROOT / "data/processed"
WEB = ROOT / "web/data"
SITE = "https://aleetreny.github.io/pharos-atlas/"
DOI = "10.5281/zenodo.25259968"
VERSION = "1.0.0"
ARCHIVE = DATA / "zenodo" / f"pharos-atlas-{VERSION}.zip"
SOURCE_IDS = {
    "wd",
    "nga",
    "uscg",
    "ca_ccg_notmar",
    "us_nps_nrhp",
    "flan_fr",
    "uk_hes_scotland",
    "no_kystverket",
    "fr_merimee",
    "ie_irishlights",
}
OPTICAL = {
    "nga",
    "uscg",
    "fi_vayla",
    "wd_P1030",
    "ca_ccg_notmar",
    "no_kystverket",
    "fr_shom_balisage",
    "de_bsh",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def compact(item):
    return json.dumps(item, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def table(data):
    buf = io.StringIO(newline="")
    fields = list(data[0])
    writer = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for row in data:
        require(list(row) == fields, "Ragged record")
        for col, v in row.items():
            if isinstance(v, str):
                require(
                    not v.lstrip().startswith(("=", "+", "-", "@"))
                    and not any(ord(ch) < 32 for ch in v),
                    (col, row["station_id"]),
                )
                if col.endswith("_url") and v:
                    u = urlsplit(v)
                    require(
                        u.scheme == "https"
                        and u.hostname
                        and not u.username
                        and not u.password,
                        (col, row["station_id"]),
                    )
        writer.writerow(row)
    return buf.getvalue().encode("utf-8")


def lineage():
    # Project only provenance needed to interpret the public chart. Never copy a
    # whole warehouse table or any multimedia paths into the deposit.
    conn = duckdb.connect()
    conn.execute(f"ATTACH '{DATA}/release/pharos.duckdb' AS o (READ_ONLY)")
    conn.execute(f"ATTACH '{DATA}/atlas_extra/atlas_extra.duckdb' AS x (READ_ONLY)")

    def rows(sql):
        cur = conn.execute(sql)
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    by_id = {
        r["station_id"]: r
        for r in rows("""
        SELECT station_id,source,source_id,country_basis,code_conflict,members,
               lat,lon,license,country,range_nm,focal_m
        FROM o.counted_stations WHERE has_coordinates AND count_default""")
    }
    towers = {}
    for r in rows("""SELECT station_id,basis,tower_height_m,record_id,light_id,license
            FROM o.towers WHERE tower_height_m > 0 AND NOT coalesce(conflict,false)
            ORDER BY basis DESC,tower_height_m,record_id"""):
        towers.setdefault(r["station_id"], r)
    for r in rows("""SELECT station_id,'national_height' AS basis,value_num AS tower_height_m,
            source,source_record_id AS record_id,license
            FROM x.heritage WHERE status='usable' AND attribute='tower_height_m'
            AND rights_tier IN ('cc0','permissive_attribution','public_domain')
            ORDER BY claim_id"""):
        towers.setdefault(r["station_id"], r)
    # The chart scales its traced outlines to a specific measurement at 1 cm.
    # Export only that underlying factual dimension, never the drawing.
    for r in rows(f"""SELECT t.station_id,t.basis,t.tower_height_m,t.record_id,t.light_id,t.license
            FROM o.towers t JOIN '{DATA}/release/separate/profiles/outlines.parquet' p
            USING (station_id,record_id) WHERE t.basis=p.anchor_basis
            AND round(t.tower_height_m*1000)=p.height_anchor_mm AND NOT coalesce(t.conflict,false)"""):
        towers[r["station_id"]] = r
    events = {
        r["station_id"]: r
        for r in rows("""
        SELECT s.station_id,c.event_year,c.source,c.source_url,c.archive_url,c.license,
               c.source_attribution FROM o.counted_stations s JOIN o.event_claims c
        ON s.year_first_lit_claim_id=c.event_id AND s.station_id=c.station_id
        WHERE c.open_redistribution_ok AND c.event_type='first_lit'
        AND c.event_year=s.year_first_lit""")
    }
    lights = {
        (r["station_id"], r["source_id"]): r
        for r in rows("""
        SELECT station_id,source_id,source,range_nm,focal_m
        FROM o.station_lights WHERE source IN ('nga','uscg')""")
    }
    conn.close()
    return by_id, towers, events, lights


def origin(web_key, field, x, d, obs, st):
    sid, source = x["i"], d.get("source")
    if web_key not in x:
        return None
    if d.get("program"):
        require(source == "fi_vayla", sid)
        return source
    record = obs if obs.get(field) else st
    require(round(record[field], 1) == x[web_key], (sid, field))
    return record["source"]


def assemble():
    by_id, towers, events, lights = lineage()
    chart = json.loads((WEB / "lights.json").read_bytes())
    require((chart["release"], chart["cut"]) == ("0.5.6", "2026-12-15"), "Wrong chart")
    details = {}
    for j in range(128):
        for sid, row in json.loads((WEB / f"details/{j}.json").read_bytes()).items():
            require(sid not in details, sid)
            details[sid] = (j, row)
    stations, signals, fog, dates, visibility = [], [], [], [], []
    for x in sorted(chart["lights"], key=lambda item: item["i"]):
        sid = x["i"]
        j, d = details.pop(sid)
        st = by_id[sid]
        require(j == x["j"] and st["source"] in SOURCE_IDS, sid)
        require(
            sid == st["source"] + ":" + st["source_id"]
            and d["license"] == st["license"],
            sid,
        )
        require(x["x"] == round(st["lon"], 5) and x["y"] == round(st["lat"], 5), sid)
        require(
            x["c"] == d["country"]
            and (
                x["c"] == st["country"]
                or (not st["country"] and d["country_basis"] == "list_region")
            ),
            sid,
        )
        height = d.get("tower", {})
        height_source = height_ref = height_terms = None
        if height:
            t = towers[sid]
            require(
                t["basis"] == height["basis"]
                and round(t["tower_height_m"], 2 if "outline" in d else 1)
                == height["m"],
                sid,
            )
            height_source = {"NGA_structure_ft": "nga", "P2048": "wd"}.get(
                t["basis"], t.get("source", st["source"])
            )
            height_ref = t.get("light_id") or t["record_id"]
            height_terms = t["license"]
        entry = d.get("list", {}).get("no")
        obs = lights[(sid, entry)] if entry else {}
        source = d.get("source")
        if obs and source:
            require(source == obs["source"], sid)

        stations.append(
            {
                "station_id": sid,
                "name": x["n"],
                "country_code": x["c"],
                "country_basis": d.get("country_basis", st["country_basis"]),
                "latitude": x["y"],
                "longitude": x["x"],
                "station_source": st["source"],
                "station_terms": st["license"],
                "members": st["members"],
                "code_conflict": int(st["code_conflict"]),
                "primary_light_held": int(bool(d.get("held"))),
                "tower_height_m": height.get("m"),
                "tower_basis": height.get("basis"),
                "tower_source": height_source,
                "tower_reference": height_ref,
                "tower_terms": height_terms,
                "focal_height_m": x.get("h"),
                "focal_source": origin("h", "focal_m", x, d, obs, st),
                "range_nm": x.get("r"),
                "range_source": origin("r", "range_nm", x, d, obs, st),
                "list_source": obs.get("source"),
                "list_reference": entry,
                "chart_url": SITE + "#light=" + quote(sid, safe=""),
            }
        )
        if "a" in x:
            a = x["a"]
            require(source in OPTICAL, sid)
            program = d.get("program", {})
            require(bool(program) != bool(entry), sid)
            signals.append(
                {
                    "station_id": sid,
                    "source": source,
                    "source_url": program.get("url"),
                    "source_terms": program.get("license") or "US Government data",
                    "characteristic": a["c"],
                    "groups": compact(a["g"]),
                    "colours": a["k"],
                    "morse": a.get("l"),
                    "long_flash": int(bool(a.get("f"))),
                    "steady_background": int(bool(a.get("b"))),
                    "timing": a["t"],
                    "period_ms": a.get("p"),
                    "steps_ms": compact(a["s"]) if a.get("s") else None,
                }
            )
        if "fog" in d:
            f = d["fog"]
            require(entry and obs["source"] in ("nga", "uscg"), sid)
            fog.append(
                {
                    "station_id": sid,
                    "source": obs["source"],
                    "emitter": f["emitter"],
                    "period_ms": f.get("p"),
                    "blasts": f.get("n"),
                    "steps_ms": compact(f["s"]) if f.get("s") else None,
                }
            )
        if "lit" in d:
            first = d["lit"]
            e = events[sid]
            require(
                (first["y"], first["license"]) == (e["event_year"], e["license"]), sid
            )
            require(first["url"] == e["source_url"], sid)
            address = first["url"]
            if address.startswith("http://www.uscg.mil/"):
                address = e["archive_url"]
                require(address and address.startswith("https://web.archive.org/"), sid)
            dates.append(
                {
                    "station_id": sid,
                    "year_first_lit": first["y"],
                    "date_first_lit": first.get("date"),
                    "source": e["source"],
                    "source_url": address,
                    "source_terms": first["license"],
                    "attribution": e["source_attribution"],
                }
            )
        if "reach" in d:
            v = d["reach"]["nm"]
            require(len(v) == 3 and v[0] >= v[1] >= v[2] > 0, sid)
            visibility.append(
                {"station_id": sid, "clear_nm": v[0], "haze_nm": v[1], "fog_nm": v[2]}
            )
    require(not details, "Unused detail record")
    return {
        "stations": stations,
        "light_signals": signals,
        "fog_signals": fog,
        "first_light": dates,
        "luminous_range": visibility,
    }


def pack(rows):
    payload = {name + ".csv": table(records) for name, records in rows.items()}
    features = [
        {
            "type": "Feature",
            "id": s["station_id"],
            "geometry": {
                "type": "Point",
                "coordinates": [s["longitude"], s["latitude"]],
            },
            "properties": s,
        }
        for s in rows["stations"]
    ]
    payload["stations.geojson"] = compact(
        {"type": "FeatureCollection", "features": features}
    ).encode()
    for name in ["README.md", "CODEBOOK.md", "CITATION.cff", "SOURCES.txt"]:
        payload[name] = (HERE / name).read_bytes()
    providers = {
        r[k]
        for r in rows["stations"]
        for k in ("station_source", "tower_source", "focal_source", "range_source")
    }
    providers.update(r["source"] for r in rows["light_signals"])
    providers -= {None, "wd", "wd_P1030", "nga", "uscg", "flan_fr", "ie_irishlights"}
    lines = payload["SOURCES.txt"].decode().splitlines()
    notices = {v.split(" · ")[0] for v in lines if " · " in v}
    require(providers <= notices, "Missing attribution")
    manifest = {
        "doi": DOI,
        "version": VERSION,
        "chart_date": "2026-12-15",
        "chart_revision": "53c0a4844ca3b86f83119d089a04e1a3347449ea",
        "tables": {
            n + ".csv": {"rows": len(v), "fields": list(v[0])} for n, v in rows.items()
        },
        "geojson_features": len(features),
    }
    payload["manifest.json"] = (json.dumps(manifest, indent=2) + "\n").encode()
    payload["SHA256SUMS"] = "".join(
        f"{hashlib.sha256(b).hexdigest()}  {path}\n"
        for path, b in sorted(payload.items())
    ).encode()
    buf = io.BytesIO()
    with ZipFile(buf, "w") as z:
        for path, raw in sorted(payload.items()):
            info = ZipInfo(path, (2026, 12, 15, 0, 0, 0))
            info.external_attr = 0o100644 << 16
            z.writestr(info, raw, compress_type=ZIP_DEFLATED, compresslevel=9)
    return buf.getvalue()


def build():
    from verify import verify

    blob = pack(assemble())
    verify(blob)
    ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
    tmp = ARCHIVE.with_suffix(".part")
    tmp.write_bytes(blob)
    tmp.replace(ARCHIVE)
    print(ARCHIVE.name, len(blob), hashlib.sha256(blob).hexdigest())


if __name__ == "__main__":
    build()
