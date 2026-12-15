"""Fill missing light programs without changing the historical NGA/USCG snapshot."""

import json
from collections import defaultdict
from functools import cache
from pathlib import Path

import pandas as pd

from ..signals import compile_light
from ..sources import sha
from .common import OUT, connect


@cache
def checked(path, digest):
    if sha(Path(path)) != digest:
        raise ValueError(path)
    return digest


def valid(sig):
    if sig.get("kind") != "light" or sig["timing"] not in (
        "published",
        "assumed_widths",
        "constant",
        "equal_halves",
    ):
        return False
    if (
        not sig["colors"]
        or sig["aero"]
        or sig["count"] != 1
        or sig["arrangement"]
        or sig["directional"]
    ):
        return False
    if sig["code"] in ("FFL", "FLFL"):
        return False
    if sig["timing"] == "constant":
        return sig["period_ms"] is None and sig["steps"] == [[True, None, None]]
    return (
        0 < sig["period_ms"] <= 300000
        and {on for on, _, _ in sig["steps"]} == {True, False}
        and all(isinstance(t, int) and t > 0 for _, t, _ in sig["steps"])
        and sum(t for _, t, _ in sig["steps"]) == sig["period_ms"]
    )


def parse(raw):
    from ..signals import PERIOD

    if not raw or len(raw.splitlines()) != 1 or len(PERIOD.findall(raw)) > 1:
        return None
    try:
        sig = compile_light(raw)
    except ValueError:
        return None
    return sig if valid(sig) else None


def same(a, b):
    return (
        sorted(a["colors"]) == sorted(b["colors"])
        and all(
            a[k] == b[k]
            for k in (
                "groups",
                "code",
                "period_ms",
                "letter",
                "alternating",
                "long_flash",
                "directional",
                "count",
            )
        )
        and (not a["alternating"] or a["colors"] == b["colors"])
    )


def wikidata():
    claims = defaultdict(dict)
    for name in ("1030", "extra_1030"):
        p = Path("data/raw/wikidata") / f"{name}.json"
        meta = json.loads(Path(str(p) + ".meta.json").read_bytes())
        digest = checked(str(p), meta["sha256"])
        for r in json.loads(p.read_bytes())["results"]["bindings"]:
            qid = r["id"]["value"].split("/")[-1]
            raw = r["v"]["value"].strip()
            claims["wd:" + qid][raw] = {
                "source": "wd_P1030",
                "source_id": qid,
                "raw_file": str(p),
                "raw_sha256": digest,
                "license": "CC0-1.0",
                "url": f"https://www.wikidata.org/wiki/{qid}#P1030",
                "match_basis": "qid",
                "expression": raw,
                "light_id": "wd:" + qid + ":P1030",
            }
    return claims


def registries(db):
    national = defaultdict(list)
    rows = db.execute("""select r.candidate_station_id as station_id, r.source,r.source_id,r.license,r.url,r.raw_file,
        r.raw_sha256,r.light_characteristic as expression,r.match_basis,r.nearest_m,r.next_gap_m,
        c.signature as detail,c.station_id as prior,c.raw_sha256 as detail_hash
        from mapped a join registers r on a.station_id=r.candidate_station_id
        left join canadian_programs c on c.source=r.source and c.source_id=r.source_id and c.optical_status='published'
        where a.playable_lights=0 and not r.identity_disputed and a.members=1 and not a.code_conflict
        and a.country=r.country and r.source in ('ca_ccg_notmar','fr_shom_balisage','de_bsh','no_kystverket')
        and r.station_type in ('lighthouse_or_tower','tower_light_support','minor_lighthouse','lighthouse_station','lighthouse_or_light_support')
        and r.nearest_m<=50 and r.next_gap_m>=50 and r.match_basis in ('name','admiralty')
        and r.reported_status in ('active','Operativ') and r.light_characteristic is not null order by 1,2,3""")
    for values in rows.fetchall():
        item = dict(zip([i[0] for i in rows.description], values))
        station = item.pop("station_id")
        checked(item["raw_file"], item["raw_sha256"])
        item["light_id"] = item["source"] + ":" + item["source_id"]
        detail, prior, digest = [
            item.pop(k) for k in ("detail", "prior", "detail_hash")
        ]
        if prior and prior != station:
            raise ValueError("Conflicting Canadian linkage")
        sig = parse(item["expression"])
        if detail and sig:
            detail = json.loads(detail)
            if (
                digest != item["raw_sha256"]
                or not same(detail, sig)
                or not valid(detail)
            ):
                raise ValueError("Canadian timing")
            sig = detail
        national[station].append((item, sig))
    return national


def build():
    db = connect()
    wd = wikidata()
    refs = registries(db)
    crosscheck = defaultdict(list)
    # Veto contrary neighbouring official records even when they are not
    # eligible to supply an independent program (e.g. status uncertain).
    for (
        station,
        status,
        expr,
    ) in db.execute("""select r.candidate_station_id,r.reported_status,r.light_characteristic
        from registers r where not r.identity_disputed and r.nearest_m<=100
        and r.source in ('fi_vayla','ca_ccg_notmar','fr_shom_balisage','de_bsh','no_kystverket')
        and r.match_basis in ('name','admiralty') and r.light_characteristic is not null""").fetchall():
        crosscheck[station].append((status, parse(expr)))
    rows = db.execute("""select a.station_id,a.main_lights,w.coord_count,json_extract(w.property_values,'$."576"') is not null as retired
        from mapped a left join 'data/processed/wikidata.parquet' w on 'wd:'||w.source_id=a.station_id and a.qid=w.source_id
        where a.playable_lights=0 and a.members=1 and not a.code_conflict order by a.station_id""").fetchall()
    db.close()
    lamps = pd.read_parquet(OUT / "finnish/lamps.parquet")
    records = []
    rejected = []

    def add(station, item, sig, extra):
        if not valid(sig):
            raise ValueError(station)
        records.append(
            dict(
                station_id=station,
                **item,
                signature=json.dumps(sig, separators=(",", ":")),
                timing=sig["timing"],
                period_ms=sig["period_ms"],
                variable=sig["timing"] != "constant",
                new_program=extra,
                present_day_claim_allowed=False,
            )
        )

    for r in lamps.to_dict("records"):
        item = {
            k: r[k]
            for k in (
                "light_id",
                "source",
                "source_id",
                "license",
                "url",
                "expression",
                "match_basis",
                "nearest_m",
                "next_gap_m",
            )
        }
        path = OUT / "finnish/sources.json"
        item.update(raw_file=str(path), raw_sha256=sha(path))
        add(
            r["station_id"], item, json.loads(r["signature"]), r["playable_lights"] == 0
        )
    fi = set(lamps.station_id)
    for station, existing, coords, retired in rows:
        if station in fi:
            continue
        choices = wd.get(station, {})
        candidates = refs.get(station, [])
        if not (choices or candidates):
            continue

        def decline(reason, station=station, choices=choices, candidates=candidates):
            rejected.append(
                {
                    "station_id": station,
                    "reason": reason,
                    "wikidata_values": len(choices),
                    "national_values": len(candidates),
                }
            )

        if retired:
            decline("dissolved")
            continue
        if existing:
            decline("unresolved_existing_signal")
            continue
        if len(choices) > 1 or len(candidates) > 1:
            decline("multiple_values")
            continue
        raw = next(iter(choices), "")
        sig = parse(raw)
        if candidates:
            item, other = candidates[0]
            if not other:
                decline("unresolved_registry")
                continue
            if raw and (not sig or not same(sig, other)):
                decline("sources_disagree")
                continue
            add(station, item, other, True)
        elif raw.lower().startswith("exting"):
            decline("extinguished")
            continue
        elif coords != 1:
            decline("unresolved_coordinates")
            continue
        elif not sig:
            decline("unresolved_signal_or_period")
            continue
        elif any(
            status not in ("active", "Operativ") or not other or not same(sig, other)
            for status, other in crosscheck.get(station, [])
        ):
            decline("registry_conflict_or_status")
        else:
            add(station, choices[raw], sig, True)
    p = pd.DataFrame(records).sort_values("station_id")
    p["period_ms"] = p.period_ms.astype("Int64")
    if not p.station_id.is_unique or not p.light_id.is_unique:
        raise ValueError("Repeated record")
    p.to_parquet(OUT / "programs.parquet", index=False)
    q = pd.DataFrame(rejected)
    q.to_parquet(OUT / "excluded.parquet", index=False)
    print(
        p.groupby(["source", "new_program", "timing"]).size(),
        q.reason.value_counts(),
        sep="\n",
    )


if __name__ == "__main__":
    build()
