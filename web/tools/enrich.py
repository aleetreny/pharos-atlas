"""Card supplements, the tower staircase and the lens plate for the web chart.

Reads the frozen local catalogues in read-only mode and the published web
selection (lights.json and the detail shards). Writes only web/data/extra/.
Every record is keyed by the exact station_id of a light already on the chart.
Nothing is imputed: a station without evidence for a section gets no entry.
"""

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import re
import tarfile
from collections import Counter, defaultdict
from pathlib import Path

import duckdb
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"
RELEASE = ROOT / "data/processed/release"
EXTRA = ROOT / "data/processed/atlas_extra"
GSOD = ROOT / "data/raw/gsod"
NM = 1852.0
RADIUS_M = 25000.0  # same comparison radius as pulse_index and the weather screen
YEARS = list(range(2017, 2026))
SHARDS = 128
KNOWN = {"published", "published_repeated", "equal_halves"}
# Polar grid of the conditional relief: 720 rays x 926 steps of 30 m from 15 m.
RAYS, STEPS, STEP_M, FIRST_M = 720, 926, 30.0, 15.0
RAY_BIN, STEP_BIN = 3, 10  # 240 bearings of 1.5 degrees, 92 rings of 300 m
B64 = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_"


def dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = dump(value)
    path.write_text(text, encoding="utf-8")
    return len(text.encode())


def sha(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def https(url):
    """Only plain https links without credentials reach the page."""
    if not url:
        return None
    url = url.strip()
    m = re.match(r"^https?://([^/@\s]+)(/[^\s]*)?$", url)
    if not m:
        return None
    return "https://" + url.split("://", 1)[1]


def nm(metres, digits=1):
    return round(metres / NM, digits)


# ---- the published web selection --------------------------------------------


def load_web():
    data = json.loads((WEB / "data/lights.json").read_text())
    lights = {row["i"]: row for row in data["lights"]}
    details = {}
    for path in sorted((WEB / "data/details").glob("*.json")):
        details.update(json.loads(path.read_text()))
    if set(details) != set(lights):
        raise ValueError("lights.json and the detail shards disagree")
    return data, lights, details


def connect():
    db = duckdb.connect()
    db.execute(f"ATTACH '{RELEASE}/pharos.duckdb' AS o (READ_ONLY)")
    db.execute(f"ATTACH '{EXTRA}/atlas_extra.duckdb' AS x (READ_ONLY)")
    return db


def rows(db, sql, params=None):
    cur = db.execute(sql, params or [])
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


# ---- fog at the nearest qualified land weather station ----------------------


ABBREVIATIONS = {
    "INTL": "International",
    "ARPT": "Airport",
    "AP": "Airport",
    "RGNL": "Regional",
    "MUNI": "Municipal",
    "FLD": "Field",
    "MEM": "Memorial",
    "CO": "County",
    "LT": "Light",
    "LTHS": "Lighthouse",
    "LH": "Lighthouse",
    "PT": "Point",
    "IS": "Island",
    "ISL": "Island",
    "CGS": "Coast Guard Station",
    "CG": "Coast Guard",
    "NAS": "NAS",
    "AFB": "AFB",
    "RAF": "RAF",
    "MCAS": "MCAS",
    "AWS": "AWS",
    "AWOS": "AWOS",
    "USCG": "USCG",
    "NAF": "NAF",
    "AAF": "AAF",
    "ASOS": "ASOS",
    "CAPE": "Cape",
    "MT": "Mount",
    "STN": "Station",
    "HBR": "Harbour",
    "BCH": "Beach",
    "BAY": "Bay",
    "NWS": "NWS",
}


def station_name(raw):
    """GSOD names are capitals with a country suffix. Keep the place, drop the code."""
    name = (raw or "").strip()
    if not name:
        return None
    name = re.sub(r",\s*[A-Z]{2}(\s+[A-Z]{2})?$", "", name).strip(" ,")
    if not name or len(name) > 48:
        return None
    words = []
    for word in re.split(r"(\s+|/|-|\()", name):
        bare = word.strip("().,")
        if not bare or not bare.isalpha():
            words.append(word.title() if word.isalpha() else word)
            continue
        key = bare.upper()
        words.append(
            word.replace(bare, ABBREVIATIONS[key])
            if key in ABBREVIATIONS
            else word.capitalize()
        )
    text = "".join(words)
    text = re.sub(r"\bMc([a-z])", lambda m: "Mc" + m[1].upper(), text)
    return re.sub(r"\s+", " ", text).strip()


def gsod_names(wanted, report):
    """Read station names from the same local GSOD archives that produced the screen."""
    names = {}
    for year in sorted((int(y) for y in report["sha256"]), reverse=True):
        path = GSOD / f"{year}.tar.gz"
        if not path.exists() or not (wanted - names.keys()):
            continue
        if sha(path) != report["sha256"][str(year)]:
            raise ValueError(
                f"GSOD {year} differs from the archive used for the screen"
            )
        with tarfile.open(path, "r|gz") as tar:
            for item in tar:
                code = Path(item.name).stem
                if not item.isfile() or code not in wanted or code in names:
                    continue
                reader = csv.reader(
                    io.TextIOWrapper(
                        io.BytesIO(tar.extractfile(item).read()),
                        encoding="utf-8-sig",
                        errors="replace",
                    )
                )
                head = next(reader)
                first = next(reader, None)
                if first and "NAME" in head:
                    names[code] = first[head.index("NAME")]
    return names


def fog(db, lights, names_from_archive=True):
    w = RELEASE / "separate/weather"
    report = json.loads((w / "report.json").read_text())
    links = {
        r["station_id"]: r
        for r in rows(
            db,
            f"SELECT * FROM '{w}/weather_links.parquet' WHERE weather_km <= {RADIUS_M / 1000}",
        )
        if r["station_id"] in lights
    }
    stations = {
        r["station"]: r
        for r in rows(db, f"SELECT * FROM '{w}/weather_stations.parquet'")
    }
    wanted = {links[s]["station"] for s in links}
    names = gsod_names(wanted, report) if names_from_archive else {}
    years = sorted(int(y) for y in report["years"])
    out, abstained = {}, Counter()
    for sid, link in links.items():
        ws = stations[link["station"]]
        if not ws["fog_reports"]:
            abstained["no_fog_flag"] += 1  # a zero may mean the flag is never reported
            continue
        days, months = ws["month_days"], ws["month_fog_reports"]
        if (
            sum(days) != ws["days"]
            or sum(months) != ws["fog_reports"]
            or min(days) <= 0
        ):
            raise ValueError(f"Inconsistent weather totals for {link['station']}")
        out[sid] = {
            "w": link["station"],
            "s": station_name(names.get(link["station"])),
            "nm": nm(link["weather_km"] * 1000),
            "y": [years[0], years[-1]],
            "n": ws["years"],
            "d": ws["days"],
            "f": ws["fog_reports"],
            "m": [round(1000 * f / d) for f, d in zip(months, days)],
        }
    return out, {
        "linked_25km": len(links),
        "abstained": dict(abstained),
        "named": sum(1 for v in out.values() if v["s"]),
        "source": report["source"],
        "years": [years[0], years[-1]],
    }


# ---- the sea offshore and the water's edge -----------------------------------


def coast(db, lights):
    c = RELEASE / "separate/coast"
    site = {}
    for r in rows(
        db,
        f"SELECT station_id, site_id FROM '{c}/entity_links.parquet' WHERE representative",
    ):
        if r["station_id"] in lights:
            if r["station_id"] in site:
                raise ValueError("Two representative coast sites for one station")
            site[r["station_id"]] = r["site_id"]
    table = {r["site_id"]: r for r in rows(db, f"SELECT * FROM '{c}/coast.parquet'")}
    annual = defaultdict(dict)
    for r in rows(
        db,
        f"SELECT site_id, year, status, signed_m FROM '{c}/annual.parquet' WHERE source='lc'",
    ):
        annual[r["site_id"]][r["year"]] = r
    sea, edge = {}, {}
    for sid, key in site.items():
        r = table[key]
        if r["wave_usable"] and r["hs_median_m"] is not None:
            q = [r["hs_median_m"], r["hs_p95_m"], r["hs_p99_m"], r["hs_max_m"]]
            if any(
                v is None or not math.isfinite(v) or v < 0 for v in q
            ) or q != sorted(q):
                raise ValueError(f"Unordered wave quantiles at {key}")
            sea[sid] = {
                "q": [round(v, 1) for v in q],
                "nm": nm(r["wave_km"] * 1000),
                "n": r["wave_n"],
            }
        if r["series_ok"] and not r["event_conflict"] and r["shift_m"] is not None:
            series = []
            for y in YEARS:
                a = annual[key].get(y)
                series.append(
                    round(a["signed_m"])
                    if a and a["status"] == "land" and a["signed_m"] > 0
                    else None
                )
            if sum(v is not None for v in series) < 7:
                raise ValueError(f"series_ok without seven land years at {key}")
            e = {
                "d": series,
                "s": round(r["shift_m"]),
                "v": round(r["sen_m_yr"], 1),
                "r": round(r["recent_m"]),
                "f": round(r["shift_floor_m"])
                if r["screen_ok"] and r["shift_floor_m"]
                else 30,
            }
            if r["screen_ok"] and r["approach_flag"]:
                e["a"] = 1
            if r["check_position"]:
                e["c"] = 1
            edge[sid] = e
    medians = sorted(v["q"][0] for v in sea.values())
    for v in sea.values():
        below = np.searchsorted(medians, v["q"][0], side="left")
        v["r"] = round(100 * below / len(medians))
    return (
        sea,
        edge,
        {
            "representative_links": len(site),
            "waves": len(sea),
            "edges": len(edge),
            "approach": sum("a" in v for v in edge.values()),
            "position_checks": sum("c" in v for v in edge.values()),
        },
    )


# ---- rhythm among its neighbours ---------------------------------------------


def cycle(steps, period=None):
    """pipeline.atlas_extra.pulses.cycle applied to the chart's own steps."""
    runs = []
    for ms in steps:
        on, ms = ms > 0, abs(int(ms))
        if ms <= 0:
            return None
        if runs and runs[-1][0] == on:
            runs[-1][1] += ms
        else:
            runs.append([on, ms])
    if len(runs) < 2:
        return None
    if period is not None and sum(ms for _, ms in runs) != period:
        return None
    if runs[0][0] == runs[-1][0]:
        runs[0][1] += runs.pop()[1]
    if not runs[0][0]:
        runs = runs[1:] + runs[:1]
    v = tuple(ms for _, ms in runs)
    for n in range(2, len(v) + 1, 2):
        if v[:n] * (len(v) // n) == v:
            v = v[:n]
            break
    return min(v[k:] + v[:k] for k in range(0, len(v), 2))


def tell(db, lights):
    from pyproj import Geod

    geod = Geod(ellps="WGS84")
    index = defaultdict(set)
    for r in rows(db, "SELECT station_id, on_off_ms FROM x.pulse_index"):
        index[r["station_id"]].add(tuple(r["on_off_ms"]))
    keys, agree, skipped = {}, 0, Counter()
    for sid, l in lights.items():
        a = l.get("a")
        if not a or a.get("t") not in KNOWN or a.get("b") or not a.get("s"):
            continue
        k = cycle(a["s"], a.get("p"))
        if not k:
            skipped["not_a_cycle"] += 1
            continue
        # The sentence must describe the rhythm the sheet plays, as indexed.
        if k not in index.get(sid, ()):
            skipped["not_in_pulse_index"] += 1
            continue
        keys[sid] = k
        agree += 1
    ids = list(keys)
    lon = np.array([lights[s]["x"] for s in ids])
    lat = np.array([lights[s]["y"] for s in ids])
    xyz = np.column_stack(
        [
            np.cos(np.radians(lat)) * np.cos(np.radians(lon)),
            np.cos(np.radians(lat)) * np.sin(np.radians(lon)),
            np.sin(np.radians(lat)),
        ]
    )
    from scipy.spatial import cKDTree

    tree = cKDTree(xyz)
    pairs = tree.query_pairs(RADIUS_M / 6300000, output_type="ndarray")
    near = defaultdict(dict)
    if len(pairs):
        a, b = pairs.T
        d = geod.inv(lon[a], lat[a], lon[b], lat[b])[2]
        for i, j, m in zip(a, b, d):
            if m <= RADIUS_M:
                near[ids[i]][ids[j]] = m
                near[ids[j]][ids[i]] = m
    # A single index for both the local count and the worldwide links. A
    # rotation of the published cycle must never split two identical rhythms.
    world = defaultdict(list)
    for sid, k in keys.items():
        world[k].append(sid)
    out = {}
    for sid, k in keys.items():
        peers = near.get(sid, {})
        same = sorted((m, s) for s, m in peers.items() if keys[s] == k)
        out[sid] = {
            "p": len(peers),
            # The plate compares local sequences, including non-matches. Use
            # the same WGS84 distance and population as the published count.
            "v": [[s, nm(peers[s])] for s in sorted(peers, key=lambda s: (peers[s], s))[:3]],
            "s": [[s, nm(m)] for m, s in same[:8]],
            "n": len(same),
            "w": len(world[k]) - 1,
        }
    return out, {
        "indexed": agree,
        "skipped": dict(skipped),
        "isolated": sum(1 for v in out.values() if not v["p"]),
        "shared_locally": sum(1 for v in out.values() if v["n"]),
        "distinct_sequences": len(world),
        "groups": sorted(sorted(ids) for ids in world.values() if len(ids) > 1),
    }


# ---- dated history and architecture ------------------------------------------

# Each label states what the date is. None of them is a first lighting.
SCOPES = {
    "tower_built_year": {
        "auslights_built_date_only": "Tower built",
        "auslights_constructed_date_only": "Tower constructed",
        "auslights_completed_date_only": "Tower completed",
        "auslights_built_date_relocated": "Tower built; it was later moved",
        "auslights_erected_date_prior_timber": "Tower erected; a timber light stood here before it",
        "auslights_built_date_replaced_lightship": "Tower built; it took the place of a lightship",
        "motcmpb_reported_tower_built_year": "Tower built, as reported",
    },
    "construction_year_official": {
        "fi_vayla_rakennusvuodet_single_not_first_lit": "Built or rebuilt"
    },
    "first_construction_year_reported": {
        "motcmpb_reported_first_construction_year": "First built, as reported"
    },
    "opening_year_reported": {"auslights_opened_date_only": "Opened"},
    "replacement_tower_lit_year": {
        "auslights_replacement_tower_lit": "A new tower lit, after an earlier light",
        "jcg_earlier_wooden_tower_not_first_service": "Lit from a new tower, after an earlier wooden one",
        "jcg_earlier_traditional_light_not_first_service": "Lit from a new tower, after an earlier traditional light",
    },
    "optic_original_year": {
        "auslights_original_fresnel_installation": "Original Fresnel lens installed"
    },
    "optic_replacement_year": {
        "auslights_fresnel_to_fresnel_replacement": "Fresnel lens replaced by another"
    },
    "service_automated_year": {"nz_mnz_automated_year": "Automated"},
    "service_demanned_year": {"nz_mnz_demanned_year": "Keepers withdrawn"},
    "census_first_seen_year": {
        "flan_earliest_census_wave_excl_1825_not_first_lit": "Earliest French census listing it"
    },
    "census_first_lenticular_year": {
        "flan_earliest_lenticular_wave_excl_1825": "Earliest French census listing a lens"
    },
}
CENTURY = {"1er": "first", "2e": "second", "3e": "third", "4e": "fourth"}
SPOKEN = {
    "1st": "first",
    "2nd": "second",
    "3rd": "third",
    "3.5": "third-and-a-half",
    "4th": "fourth",
    "5th": "fifth",
    "6th": "sixth",
}
ORDER_KEY = {
    "1st": "1",
    "2nd": "2",
    "3rd": "3",
    "3.5": "3.5",
    "4th": "4",
    "5th": "5",
    "6th": "6",
}
ORDINAL = {
    "16": "16th",
    "17": "17th",
    "18": "18th",
    "19": "19th",
    "20": "20th",
    "21": "21st",
}
STYLE = {"art_deco": "Art Deco"}
SYSTEM = {
    "open_framework": "open framework",
    "skeleton": "skeleton framework",
    "cylindrical": "cylindrical",
    "concrete": "concrete",
    "masonry": "masonry",
}
CREDITS = {
    "fr_merimee": "Ministère de la Culture, base Mérimée (POP), Licence Ouverte 2.0",
    "nps94": "U.S. National Park Service, Inventory of Historic Light Stations, 1994, public domain",
    "auslights_curated": "Australian Government, heritage listings on the Federal Register of Legislation",
    "nz_mnz": "Maritime New Zealand",
    "fi_vayla": "Väylävirasto, CC BY 4.0",
    "flan_fr": "Litvine and Dunn (2021), F-LAN, Zenodo 4597013, CC BY 4.0",
    "jcg_history": "Japan Coast Guard (海上保安庁); transcribed by PharosAtlas",
    "tw_motcmpb": "Maritime and Port Bureau, MOTC, Taiwan",
    "ca_ccg_notmar": "Canadian Coast Guard, Open Government Licence – Canada",
    "no_kystverket": "Kystverket, NLOD 2.0",
}


def century(value):
    m = re.fullmatch(r"(1er|2e|3e|4e) (quart|moitié) (\d\d)e siècle", value or "")
    if m:
        part = f"{CENTURY[m[1]]} {'quarter' if m[2] == 'quart' else 'half'}"
        return f"the {part} of the {ORDINAL.get(m[3], m[3] + 'th')} century"
    m = re.fullmatch(r"(\d\d)e siècle", value or "")
    return f"the {ORDINAL.get(m[1], m[1] + 'th')} century" if m else None


def optic_text(raw):
    text = re.sub(r"\s+", " ", (raw or "").strip()).lower()
    if not text or len(text) > 60:
        return None
    text = text.replace("third-one-half", "third-and-a-half").replace(
        "fresnel", "Fresnel"
    )
    return text[0].upper() + text[1:]


def facts(db, lights):
    here = {sid for sid in lights}
    out = defaultdict(list)
    credit_keys = set()
    tally = Counter()

    def add(sid, year, label, source, url, credit, extra=None, date=None):
        url = https(url)
        if not url:
            tally["no_source_url"] += 1
            return
        item = {"t": label, "u": url, "c": credit}
        if year is not None:
            item["y"] = int(year)
        if date:
            item["d"] = date
        if extra:
            item["x"] = extra
        out[sid].append(item)
        tally[source] += 1

    # Station and tower years of the frozen release, with their own basis.
    for r in rows(
        db,
        """SELECT station_id, year_station_established est, year_tower_built tower,
            year_first_lit lit, date_source, date_license FROM o.counted_stations
            WHERE year_station_established IS NOT NULL OR year_tower_built IS NOT NULL""",
    ):
        if r["station_id"] not in here:
            continue
        urls = [https(u) for u in (r["date_source"] or "").split(" + ")]
        urls = [u for u in urls if u]
        licence = (r["date_license"] or "").split(" + ")[0]
        key = f"date:{licence}"
        CREDITS.setdefault(key, licence)
        credit_keys.add(key)
        if r["est"] is not None:
            add(
                r["station_id"],
                r["est"],
                "Station established",
                "release_dates",
                urls[0] if urls else None,
                key,
                {"more": urls[1:]} if len(urls) > 1 else None,
            )
        if r["tower"] is not None:
            add(
                r["station_id"],
                r["tower"],
                "Tower built",
                "release_dates",
                urls[0] if urls else None,
                key,
                {"more": urls[1:]} if len(urls) > 1 else None,
            )

    # A conversion to a Fresnel optic on an existing tower. Never a first lighting.
    for r in rows(
        db,
        """SELECT s.station_id, s.year_fresnel_upgrade y, e.source, e.source_url, e.license,
            e.optic_order, e.event_type, e.event_year FROM o.counted_stations s JOIN o.event_claims e
            ON e.event_id = s.year_fresnel_upgrade_claim_id WHERE s.year_fresnel_upgrade IS NOT NULL
            AND e.open_redistribution_ok AND e.station_id = s.station_id AND e.event_year = s.year_fresnel_upgrade""",
    ):
        if r["station_id"] not in here:
            continue
        key = f"claim:{r['license']}"
        CREDITS.setdefault(key, r["license"])
        credit_keys.add(key)
        order = SPOKEN.get(r["optic_order"])
        label = (
            f"A {order}-order Fresnel lens fitted" if order else "Fresnel lens fitted"
        )
        add(r["station_id"], r["y"], label, "fresnel_conversion", r["source_url"], key)

    # National and heritage records admitted to the supplement, permissive rights only.
    heritage = rows(
        db,
        """SELECT * FROM x.heritage WHERE status='usable'
        AND rights_tier IN ('cc0','permissive_attribution','public_domain') ORDER BY station_id, claim_id""",
    )
    nps_optic = {
        r["station_id"] for r in heritage if r["attribute"] == "original_optic_raw"
    }
    # A station can carry several census rows. Keep only the earliest wave of each kind.
    earliest = {}
    for r in heritage:
        if r["attribute"].startswith("census_first_") and r["value_int"] is not None:
            k = (r["station_id"], r["attribute"])
            earliest[k] = min(earliest.get(k, r["value_int"]), r["value_int"])
    seen = set()
    for r in heritage:
        sid, attr, scope = r["station_id"], r["attribute"], r["semantic_scope"]
        if sid not in here:
            continue
        if (
            attr == "optic_original_year"
            and scope.startswith("nps94")
            and sid in nps_optic
        ):
            continue  # the same parenthetical year is already in the optic text
        if attr.startswith("census_first_") and r["value_int"] != earliest.get(
            (sid, attr)
        ):
            continue
        if attr.startswith("census_first_") and any(
            f["t"] == SCOPES[attr].get(scope) for f in out.get(sid, [])
        ):
            continue
        credit = r["source"] if r["source"] in CREDITS else None
        if not credit:
            key = f"heritage:{r['source']}"
            CREDITS.setdefault(key, r["attribution"] or r["license"] or r["source"])
            credit = key
        if attr in SCOPES:
            label = SCOPES[attr].get(scope)
            if not label or r["value_int"] is None:
                tally[f"unmapped:{attr}:{scope}"] += 1
                continue
            date = (
                r["value"]
                if re.fullmatch(r"\d{4}-\d\d-\d\d", r["value"] or "")
                else None
            )
            sig = (sid, label, r["value_int"])
            if sig in seen:
                continue
            seen.add(sig)
            credit_keys.add(credit)
            add(sid, r["value_int"], label, attr, r["source_url"], credit, date=date)
        elif attr == "original_optic_raw" and r["source"] == "nps94":
            text = optic_text(r["value"])
            if text:
                credit_keys.add(credit)
                add(
                    sid,
                    None,
                    "Original optic",
                    attr,
                    r["source_url"],
                    credit,
                    {"v": text},
                )
        elif attr == "construction_century":
            text = century(r["value"])
            if text:
                credit_keys.add(credit)
                add(
                    sid,
                    None,
                    "Main building campaign",
                    attr,
                    r["source_url"],
                    credit,
                    {"v": text},
                )
        elif attr == "architectural_style" and r["value"] in STYLE:
            credit_keys.add(credit)
            add(
                sid,
                None,
                "Style",
                attr,
                r["source_url"],
                credit,
                {"v": STYLE[r["value"]]},
            )
        elif attr == "structural_system" and r["value"] in SYSTEM:
            credit_keys.add(credit)
            add(
                sid,
                None,
                "Structure",
                attr,
                r["source_url"],
                credit,
                {"v": SYSTEM[r["value"]]},
            )
    for sid, items in out.items():
        items.sort(key=lambda f: (f.get("y") is None, f.get("y") or 0, f["t"]))
    return dict(out), {k: CREDITS[k] for k in sorted(credit_keys)}, dict(tally)


# ---- conditional relief --------------------------------------------------------


def runs(values):
    """Two characters per run: the value and its length, both base 64."""
    text = []
    for ray in values:
        prev, n = None, 0
        for v in list(ray) + [None]:
            if v == prev and n < 63:
                n += 1
                continue
            if prev is not None:
                text.append(B64[prev] + B64[n])
            prev, n = v, 1
    return "".join(text)


def relief(db, lights):
    lookup = rows(
        db,
        """SELECT station_id, "offset", "size", sha256, levels, focal_index, focal_m,
        ground_m, water, status FROM o.relief WHERE status <> 'unavailable' AND water > 0 ORDER BY station_id""",
    )
    weights = (FIRST_M + STEP_M * np.arange(STEPS)).astype(np.float64)
    out, grid, skipped = {}, {}, Counter()
    with open(RELEASE / "relief/thresholds.bin", "rb") as f:
        for r in lookup:
            sid = r["station_id"]
            if sid not in lights:
                continue
            if lights[sid].get("v"):
                skipped["has_lit_water"] += 1  # the sheet already maps its reach
                continue
            f.seek(r["offset"])
            blob = f.read(r["size"])
            if hashlib.sha256(blob).hexdigest() != r["sha256"]:
                raise ValueError(f"Relief block hash mismatch for {sid}")
            a = np.frombuffer(gzip.decompress(blob), dtype=np.uint8).reshape(
                RAYS, STEPS
            )
            n = len(r["levels"])
            if np.any(a == 255) or np.any((a > n) & (a < 254)):
                raise ValueError(f"Unexpected relief values for {sid}")
            sea = a != 0
            total = (sea * weights).sum()
            shares = [
                round(1000 * (((a >= 1) & (a <= i)) * weights).sum() / total)
                for i in range(1, n + 1)
            ]
            if shares != sorted(shares):
                raise ValueError("Non-monotone relief share")
            nd = STEPS // STEP_BIN
            cut = (
                a[:, : nd * STEP_BIN]
                .reshape(RAYS // RAY_BIN, RAY_BIN, nd, STEP_BIN)
                .transpose(0, 2, 1, 3)
            )
            cut = cut.reshape(RAYS // RAY_BIN, nd, RAY_BIN * STEP_BIN)
            land = (cut == 0).mean(axis=2)
            ordered = np.sort(np.where(cut == 0, 255, cut), axis=2)
            count = (cut != 0).sum(axis=2)
            median = np.take_along_axis(
                ordered,
                np.clip((count - 1) // 2, 0, RAY_BIN * STEP_BIN - 1)[..., None],
                axis=2,
            )[..., 0]
            cells = np.where(
                land >= 0.5, 0, np.where(median >= 254, 15, median)
            ).astype(int)
            out[sid] = {
                "l": [round(v, 1) for v in r["levels"]],
                "f": r["focal_index"],
                "s": shares,
            }
            grid[sid] = runs(cells)
    return (
        out,
        grid,
        {
            "stations": len(out),
            "skipped": dict(skipped),
            "with_focal": sum(1 for v in out.values() if v["f"]),
        },
    )


# ---- the staircase of towers ------------------------------------------------------

SHAPES = [
    "round or cylindrical",
    "conical",
    "pyramidal",
    "square or rectangular",
    "polygonal",
    "skeletal",
    "house",
    "tower",
    "column or pillar",
]


def simplify(points, tolerance):
    """Douglas-Peucker on a closed outline in thousandths of the height."""
    if len(points) < 4:
        return points

    def rdp(pts):
        if len(pts) < 3:
            return pts
        (x0, y0), (x1, y1) = pts[0], pts[-1]
        dx, dy = x1 - x0, y1 - y0
        norm = math.hypot(dx, dy) or 1.0
        best, index = 0.0, 0
        for i in range(1, len(pts) - 1):
            x, y = pts[i]
            d = abs(dy * x - dx * y + x1 * y0 - y1 * x0) / norm
            if d > best:
                best, index = d, i
        if best <= tolerance:
            return [pts[0], pts[-1]]
        return rdp(pts[: index + 1])[:-1] + rdp(pts[index:])

    # split the ring at its highest point and its lowest one
    top = min(range(len(points)), key=lambda i: points[i][1])
    ring = points[top:] + points[:top]
    low = max(range(len(ring)), key=lambda i: ring[i][1])
    return rdp(ring[: low + 1])[:-1] + rdp(ring[low:] + [ring[0]])[:-1]


# Lights carried by something other than a lighthouse tower. The structure text is
# the list's own description, so only its first clause (what carries the light) counts:
# "White tower, two-story building" stays a tower, "Building; 387." does not.
CARRIER = re.compile(
    r"\b(hotel|chimney|smoke ?stack|silo|water tower|water tank|tank|church|spire|cathedral|mosque|minaret|"
    r"monument|office|warehouse|elevator|power station|clock tower|bell tower|belfry|castle tower|"
    r"observation tower|apartment|condominium)\b",
    re.IGNORECASE,
)
ROOFTOP = re.compile(r"^on (?:the )?(?:roof|top) of\b", re.IGNORECASE)
PLAIN_BUILDING = re.compile(
    r"^(?:[\w-]+ )*(building|hut|house|dwelling)$", re.IGNORECASE
)
TOWERISH = re.compile(
    r"\b(tower|framework|mast|column|pillar|post|pylon|light ?house)\b", re.IGNORECASE
)
CARRIER_NAME = re.compile(
    r"\b(hotel|marine tower|observation tower|centrale|immeuble)\b", re.IGNORECASE
)


def carrier(name, structure):
    """'b' for a light on a building or another structure, 'r' for a replica, else None."""
    if re.search(r"\breplica\b", name, re.IGNORECASE):
        return "r"
    if CARRIER_NAME.search(name):
        return "b"
    first = re.split(r"[,;.\n]", structure.strip(), maxsplit=1)[0].strip()
    if CARRIER.search(first) or (ROOFTOP.search(first) and not TOWERISH.search(first)):
        return "b"
    if first and PLAIN_BUILDING.match(first) and not TOWERISH.search(structure):
        return "b"
    return None


def ended(lights):
    """Wikidata end dates (P576) for the chart's Wikidata items, read from the local snapshot."""
    qids = sorted(s[3:] for s in lights if s.startswith("wd:"))
    db = duckdb.connect()
    db.execute("CREATE TEMP TABLE q (id VARCHAR)")
    db.executemany("INSERT INTO q VALUES (?)", [(q,) for q in qids])
    out = {}
    for qid, values in db.execute(
        "SELECT w.source_id, w.p576_all FROM read_parquet(?) w JOIN q ON q.id = w.source_id WHERE len(w.p576_all) > 0",
        [str(ROOT / "data/processed/wikidata.parquet")],
    ).fetchall():
        years = sorted(
            int(v[:5]) if v[0] == "-" else int(v[:4])
            for v in values
            if re.match(r"^-?\d{4}-", v)
        )
        out["wd:" + qid] = years[0] if years else None
    return out


def towers(lights, details):
    rowsout, outlines, credits, tally = [], {}, {}, Counter()
    bands = {}
    ends = ended(lights)
    for sid, d in details.items():
        t = d.get("tower")
        o = d.get("outline")
        m = (t or {}).get("m") or (o or {}).get("m")
        if not m:
            continue
        structure = (d.get("list") or {}).get("structure") or ""
        mark = d.get("mark") or {}
        if o:
            kind = "o"
            pts = [[o["xy"][i], o["xy"][i + 1]] for i in range(0, len(o["xy"]), 2)]
            small = simplify(pts, 4.0)
            outlines[sid] = [v for p in small for v in p]
            credits[sid] = [
                o.get("by") or "",
                o.get("license") or "",
                https(o.get("page")) or "",
                https(o.get("license_url")) or "",
            ]
        elif mark.get("shape") or re.search(
            r"\b(tower|column|pillar|post|mast)\b", structure, re.IGNORECASE
        ):
            kind = "s"
        else:
            kind = "h"
        shape = SHAPES.index(mark["shape"]) + 1 if mark.get("shape") in SHAPES else 0
        if kind == "s" and (spans := mark.get("bands", {}).get("spans")):
            bands[sid] = spans
        flags = (1 if sid in bands else 0) | (
            2
            if re.match(
                r"^(?:\w+ )?(column|pillar|post|mast)\b", structure, re.IGNORECASE
            )
            else 0
        )
        row = [sid, round(m, 2), kind, shape, flags]
        # Class: b building or other structure, r replica, e height from historical
        # estimates (Wikidata end date before 1700), x Wikidata records an end date.
        cls = carrier(d.get("name") or lights[sid]["n"], structure)
        if sid in ends and cls is None:
            year = ends[sid]
            cls = "e" if year is not None and year < 1700 else "x"
            row += [cls, year]
        elif cls:
            row += [cls]
        tally[cls or "t"] += 1
        rowsout.append(row)
    rowsout.sort(key=lambda r: (-r[1], lights[r[0]]["n"].casefold(), r[0]))
    return {
        "shapes": SHAPES,
        "rows": rowsout,
        "bands": bands,
        "outlines": outlines,
        "credits": credits,
        "classes": dict(sorted(tally.items())),
    }


# ---- the lens plate ------------------------------------------------------------------

ORDERS = [
    ("hyper", r"hyper.?radi"),
    ("meso", r"meso.?radi"),
    ("3.5", r"third and one.half|third-and-a-half|3\.5|three and a half"),
    ("1", r"\bfirst order\b|\border 1\b"),
    ("2", r"\bsecond order\b|\border 2\b"),
    ("3", r"\bthird order\b|\border 3\b"),
    ("4", r"\bfourth order\b|\border 4\b"),
    ("5", r"\bfifth order\b|\border 5\b"),
    ("6", r"\bsixth order\b|\border 6\b"),
]


def lenses(db, lights, details):
    table = rows(db, "SELECT * FROM o.lenses")
    lab = json.loads((RELEASE / "global/laboratory.json").read_text())
    by = defaultdict(list)
    for sid, d in details.items():
        found = set()
        for label in d.get("lens", []):
            for key, pattern in ORDERS:
                if re.search(pattern, label, re.IGNORECASE):
                    found.add(key)
                    break
        for key in found:
            by[key].append(sid)
    orders = []
    for r in table:
        ids = sorted(
            by.get(r["order"], []), key=lambda s: (lights[s]["n"].casefold(), s)
        )
        orders.append(
            {
                "o": r["order"],
                "f": r["focal_mm"],
                "h": round(r["height_mm"], 1),
                "u": https(r["url"]),
                "ids": ids,
            }
        )
    if [o["o"] for o in orders] != [k for k, _ in ORDERS[:2]] + [
        "1",
        "2",
        "3",
        "3.5",
        "4",
        "5",
        "6",
    ]:
        raise ValueError("Unexpected order of the lens table")
    conversions = []
    for r in rows(
        db,
        """SELECT s.station_id, s.year_fresnel_upgrade y, e.optic_order FROM o.counted_stations s
            JOIN o.event_claims e ON e.event_id = s.year_fresnel_upgrade_claim_id
            WHERE s.year_fresnel_upgrade IS NOT NULL AND e.open_redistribution_ok AND e.station_id = s.station_id
            ORDER BY y, station_id""",
    ):
        if r["station_id"] in lights:
            conversions.append(
                [r["station_id"], r["y"], ORDER_KEY.get(r["optic_order"])]
            )
    response = [
        [r["colour"], r["duration_ms"], round(r["fraction"], 4)]
        for r in lab["rectangular_flash_response"]
    ]
    return {
        "orders": orders,
        "conversions": conversions,
        "flash": response,
        "source": "U.S. Lighthouse Society, Fresnel lens orders (reference table)",
    }


# ---- assembly --------------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=WEB / "data/extra")
    parser.add_argument(
        "--no-gsod-names",
        action="store_true",
        help="skip reading station names from data/raw/gsod",
    )
    args = parser.parse_args()
    out = args.out
    data, lights, details = load_web()
    db = connect()

    fogs, fog_meta = fog(db, lights, not args.no_gsod_names)
    sea, edge, coast_meta = coast(db, lights)
    tells, tell_meta = tell(db, lights)
    history, credits, fact_tally = facts(db, lights)
    reliefs, grids, relief_meta = relief(db, lights)
    stair = towers(lights, details)
    plate = lenses(db, lights, details)

    cards = defaultdict(dict)
    for key, part in (
        ("fog", fogs),
        ("sea", sea),
        ("edge", edge),
        ("tell", tells),
        ("dates", history),
        ("relief", reliefs),
    ):
        for sid, value in part.items():
            cards[sid][key] = value
    shards = defaultdict(dict)
    relief_shards = defaultdict(dict)
    for sid, card in cards.items():
        shards[lights[sid]["j"]][sid] = card
    for sid, text in grids.items():
        relief_shards[lights[sid]["j"]][sid] = text
    for old in list(out.glob("cards/*.json")) + list(out.glob("relief/*.json")):
        old.unlink()
    sizes = {}
    for j, pack in shards.items():
        sizes[f"cards/{j}.json"] = write(out / f"cards/{j}.json", pack)
    for j, pack in relief_shards.items():
        sizes[f"relief/{j}.json"] = write(out / f"relief/{j}.json", pack)
    sizes["towers.json"] = write(
        out / "towers.json", {"release": data["release"], "cut": data["cut"], **stair}
    )
    sizes["lenses.json"] = write(out / "lenses.json", plate)
    inputs = {
        "web/data/lights.json": sha(WEB / "data/lights.json"),
        "data/processed/release/separate/weather/weather_links.parquet": sha(
            RELEASE / "separate/weather/weather_links.parquet"
        ),
        "data/processed/release/separate/weather/weather_stations.parquet": sha(
            RELEASE / "separate/weather/weather_stations.parquet"
        ),
        "data/processed/release/separate/coast/coast.parquet": sha(
            RELEASE / "separate/coast/coast.parquet"
        ),
        "data/processed/release/separate/coast/annual.parquet": sha(
            RELEASE / "separate/coast/annual.parquet"
        ),
        "data/processed/release/separate/coast/entity_links.parquet": sha(
            RELEASE / "separate/coast/entity_links.parquet"
        ),
        "data/processed/release/relief/lookup.parquet": sha(
            RELEASE / "relief/lookup.parquet"
        ),
        "data/processed/release/relief/thresholds.bin": sha(
            RELEASE / "relief/thresholds.bin"
        ),
        "data/processed/release/global/laboratory.json": sha(
            RELEASE / "global/laboratory.json"
        ),
        "data/processed/atlas_extra/atlas_extra.duckdb": sha(
            EXTRA / "atlas_extra.duckdb"
        ),
        "data/processed/wikidata.parquet": sha(
            ROOT / "data/processed/wikidata.parquet"
        ),
    }
    counts = {
        "stations": len(lights),
        "cards": len(cards),
        "fog": len(fogs),
        "sea": len(sea),
        "edge": len(edge),
        "tell": len(tells),
        "dates": len(history),
        "date_rows": sum(len(v) for v in history.values()),
        "relief": len(reliefs),
        "towers": len(stair["rows"]),
        "tower_classes": stair["classes"],
        "outlines": len(stair["outlines"]),
        "lens_stations": len({s for o in plate["orders"] for s in o["ids"]}),
        "conversions": len(plate["conversions"]),
    }
    meta = {
        "release": data["release"],
        "cut": data["cut"],
        "counts": counts,
        "fog": fog_meta,
        "coast": coast_meta,
        "tell": tell_meta,
        "dates": {"tally": fact_tally, "credits": credits},
        "relief": relief_meta,
        "inputs": inputs,
    }
    sizes["extra.json"] = write(out / "extra.json", meta)
    biggest = max(sizes.items(), key=lambda kv: kv[1])
    print(json.dumps(counts, indent=1))
    print("files", len(sizes), "bytes", sum(sizes.values()), "largest", biggest)


if __name__ == "__main__":
    main()
