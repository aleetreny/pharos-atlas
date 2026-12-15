"""Independent night lamps at matched Finnish chart positions, explicit sectors only."""

import json
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

from ..hydro import check_lamps
from ..photometric_audit import phases
from ..signals import compile_light
from ..sources import sha, write
from .common import OUT, connect

FI = Path("data/raw/vintages/fi_vayla")
COLOURS = {"v": "W", "p": "R", "vi": "G", "k": "Y"}


def read_raw(prefix, field, manifest):
    groups = defaultdict(list)
    for path in sorted(FI.glob(prefix + "_p*.geojson")):
        info = json.loads(path.with_name(path.name + ".meta.json").read_bytes())
        if sha(path) != info["sha256"]:
            raise ValueError(path)
        manifest[path.name] = info
        for entry in json.loads(path.read_bytes())["features"]:
            item = entry["properties"]
            groups[str(item[field])].append(item)
    if not groups:
        raise ValueError(prefix)
    return groups


def decode(lamp, arcs):
    if lamp["laatu"] != "Pääloisto" or lamp["laji"] != "Yövalo":
        raise ValueError("not_main_night")
    if not arcs or any(a["loisto"] != lamp["id"] for a in arcs):
        raise ValueError("wrong_or_missing_sector_fk")
    colours = sorted({COLOURS[a["vari"]] for a in arcs})
    raw = lamp["viralvalotunnuse"]
    phase = phases(lamp["tarkkavalotunnus"], raw)
    sig = compile_light(raw)
    if (
        sig["kind"] != "light"
        or sig["alternating"]
        or sig["directional"]
        or sig["colors"]
    ):
        raise ValueError("unsupported_signal")
    if phase:
        if sig["timing"] != "assumed_period" and sig["period_ms"] != sum(phase):
            raise ValueError("mismatched_period")
        sig.update(
            timing="published",
            period_ms=sum(phase),
            steps=[[i % 2 == 0, t, None] for i, t in enumerate(phase)],
        )
    elif sig["timing"] != "constant":
        raise ValueError("not_fixed")
    sig.update(colors=colours)
    return sig


def optics(lamp, arcs):
    items = [
        (
            COLOURS[a["vari"]],
            lamp["korkeusvedesta"],
            lamp["optinenkanto"],
            a["alkukulma"],
            a["loppukulma"],
        )
        for a in arcs
    ]
    if not all(0 <= a[3] <= 360 and 0 <= a[4] <= 360 for a in items):
        raise ValueError("bearing_range")
    result = check_lamps(items)
    if not result["remarks"] and not (len(items) == 1 and items[0][3:] == (0, 360)):
        raise ValueError("missing_arc")
    result["published_all_around"] = not bool(result["remarks"])
    result["shared_nominal_range"] = len({x[0] for x in items}) > 1
    return result


def select():
    manifest = {}
    towers = read_raw("turvalaitteet_lit", "turvalaitenumero", manifest)
    lamps = read_raw("loistot_uusi", "turvalaitenumero", manifest)
    sectors = read_raw("valosektorit_uusi", "tlnumero", manifest)
    db = connect()
    obs = db.execute("""select a.station_id,a.mapped_lights,a.playable_lights,a.main_lights,
    r.source,r.source_id,r.station_type,r.national_id,r.name,r.lat,r.lon,r.nearest_m,
    r.next_gap_m,r.license,r.vintage_date,r.url,r.match_basis
    from mapped a join registers r on r.candidate_station_id=a.station_id
    where r.source='fi_vayla' and not r.identity_disputed and r.reported_status='active'
    and r.station_type in ('sector_light','auxiliary_light','lighthouse')
    and a.country='FI' and a.members=1 and not a.code_conflict and r.match_basis='name'
    and r.nearest_m<=25 and r.next_gap_m>=50 order by r.lon,r.lat,r.source_id""").df()
    db.close()
    if not obs.source_id.is_unique or not obs.station_id.is_unique:
        raise ValueError("Non-unique identity")
    failures = Counter()
    recs = []
    for r in obs.to_dict("records"):
        i = r["national_id"]
        if len(towers[i]) != 1 or len(lamps[i]) != 1:
            failures["ambiguous"] += 1
            continue
        tower = towers[i][0]
        if tower["alityyppi"] != "KIINTEÄ" or tower["toimintatilakoodi"] != 1:
            failures["floating_or_unverified"] += 1
            continue
        lamp = lamps[i][0]
        arcs = sectors[i]
        try:
            sig = decode(lamp, arcs)
        except ValueError as e:
            failures[str(e)] += 1
            continue
        rec = dict(
            **r,
            light_id="fi:" + str(lamp["id"]),
            area="FI",
            lamp_id=lamp["id"],
            expression=lamp["tarkkavalotunnus"],
            rhythm=lamp["viralvalotunnuse"],
            timing=sig["timing"],
            signature=json.dumps(sig, separators=(",", ":")),
            sector_ids=json.dumps([a["id"] for a in arcs]),
            model_status="eligible",
            present_day_claim_allowed=False,
        )
        try:
            rec.update(optics(lamp, arcs))
        except ValueError as e:
            rec["model_status"] = str(e)
        recs.append(rec)
    result = pd.DataFrame(recs)
    if not result.light_id.is_unique:
        raise ValueError("duplicate lamp")
    return result, manifest, failures


def build():
    out = OUT / "finnish"
    out.mkdir(parents=True, exist_ok=True)
    df, manifest, failures = select()
    df.to_parquet(out / "lamps.parquet", index=False, compression="zstd")
    write(
        out / "sources.json",
        {
            "inputs": manifest,
            "exclusions": dict(failures),
            "license": "CC BY 4.0, Väylävirasto. Normalised and linked by PharosAtlas.",
        },
    )
    print(
        len(df),
        failures,
        df.model_status.value_counts().to_dict(),
        df[df.mapped_lights == 0].shape,
        df[df.playable_lights == 0].shape,
    )


if __name__ == "__main__":
    build()
