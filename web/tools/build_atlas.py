"""Select a consistent, attributed public view of the two frozen local catalogues."""

import argparse
import hashlib
import html
import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

import duckdb
from daymarks import banding, reviews
from water import EXTRA, RELEASE, ROOT, VISIBILITIES

# Ancillary buildings, monuments and follies. "Store" alone is a place name in Norway.
OUTBUILDING = re.compile(
    r"keeper.?s?.? ?(house|cottage|dwelling|hold|accommodation)|keepers|lightkeeper|lighthouse store\b|sundial|signal tower|"
    r"^radio tower\.?$|\baviation lights?\b|Mactan–Cebu International Airport|Site archéologique de Beau-Phare|"
    r"light house buildings|aéronautique|\(folly\)|lighthouse board|lighthouse central",
    re.IGNORECASE,
)


def dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def write(folder, name, value):
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump(value), encoding="utf-8")


def plain(value):
    if not value:
        return None
    text = html.unescape(re.sub(r"<[^>]+>", " ", value))
    return re.sub(r"\s+", " ", text).strip() or None


GENERIC = re.compile(
    r"^(jetee|dique|digue|berth|harbor approach|inner|outer|gare maritime|northern entrance)\b|^$",
    re.IGNORECASE,
)


# Only fill an empty country where the list heading names it. Offshore
# headings such as "South China Sea" have no such implication.
REGIONS = {
    "AUSTRALIA": "AU",
    "BAHAMA ISLANDS": "BS",
    "BELIZE": "BZ",
    "BRAZIL": "BR",
    "BURMA": "MM",
    "CANADA": "CA",
    "CHILE": "CL",
    "CHINA": "CN",
    "COLOMBIA": "CO",
    "CUBA": "CU",
    "CYPRUS": "CY",
    "DENMARK": "DK",
    "FIJI ISLANDS": "FJ",
    "FINLAND": "FI",
    "GREECE": "GR",
    "INDIA": "IN",
    "INDONESIA": "ID",
    "ITALY": "IT",
    "JAMAICA": "JM",
    "JAPAN": "JP",
    "MALAYSIA": "MY",
    "MEXICO": "MX",
    "NEW ZEALAND": "NZ",
    "NORWAY": "NO",
    "PERU": "PE",
    "PHILIPPINES": "PH",
    "RUSSIA": "RU",
    "SENEGAL": "SN",
    "SEYCHELLES": "SC",
    "SOUTH KOREA": "KR",
    "SWEDEN": "SE",
    "TAIWAN": "TW",
    "THAILAND": "TH",
    "TUNISIA": "TN",
    "UKRAINE": "UA",
    "UNITED STATES": "US",
    "VENEZUELA": "VE",
    "VIETNAM": "VN",
}


def country_for(region):
    prefix = re.split(r"[-(]| SULAWESI", region or "", 1)[0].strip()
    return REGIONS.get(prefix)


def short_name(name, locality=None):
    n = re.sub(r"^[-–—\s]+", "", name.strip().rstrip("."))
    if not n:
        n = (locality or "").strip(".- ") or "Unnamed light"
    if (
        name.startswith("-") or "^" in n or len(n) > 34
    ):  # names from the list carry their position notes
        n = re.sub(r"^-+", "", n)
        n = re.sub(r",? ?(about )?\d[\d.']*( ?(km|meters)\b|\^).*$", "", n)
        head, _, tail = n.partition(", ")
        if GENERIC.match(head):
            place = (locality or "").strip("-: ").title()
            n = (
                f"{place}, {head[:1].lower() + head[1:]}"
                if place and head
                else place or f"{head}, {tail}".strip(" ,")
            )
        else:
            n = head
    n = (
        re.sub(
            r"^Light ?house,? (on East Side of Entrance to |of |on )?\(?|^Leuchtturm ",
            "",
            n,
            flags=re.IGNORECASE,
        )
        if re.match("light ?house|leucht", n, re.IGNORECASE)
        else n
    )
    if n.endswith(")") and n.count(")") > n.count("("):
        n = n[:-1]
    n = re.sub(r" Lighthouse (?=\()", " ", n)
    n = re.sub(r"^(Ancien )?[Pp]hare (de la |de l'|du |des |de |d')?", "", n)
    n = re.sub(r"\s*\((\d\w\w|[^)]*lighthouse[^)]*)\)$", "", n, flags=re.IGNORECASE)
    n = re.sub(r",? (lighthouses?|light)\b(?=$|,)", "", n, flags=re.IGNORECASE)
    n = re.sub(r"^(New|new|Old|Ancien) (?=Kinnaird|Gatteville)", "", n)
    n = n.split(", ")[0] if len(n) > 30 else n
    n = n.strip(" ,-") or (locality or "").strip(" ,-") or "Unnamed light"
    if n.lower() in ("lighthouse", "light"):
        rest = [part.strip() for part in name.split(",")[1:]]
        n = (
            ", ".join(dict.fromkeys([rest[0], rest[-1]]))
            if rest
            else "Unnamed lighthouse"
        )
    if locality and (
        len(n) < 3 or n in {"South", "North", "Outer", "Inner", "Beach", "Pharos"}
    ):
        place = locality.strip(" .,-:").title()
        if place and place.lower() != n.lower():
            n = f"{place}, {n}"
    if len(n) > 4 and n.isupper():
        n = n.title()
    return n[0].upper() + n[1:]


def rhythm(signature):
    """Keep only what the page plays or puts into words."""
    s = json.loads(signature)
    if s.get("kind") != "light" or not s.get("colors") or not s.get("timing"):
        return None
    out = {
        "c": s["code"],
        "g": s["groups"],
        "k": "".join({"BU": "B", "OR": "O"}.get(c, c) for c in s["colors"]),
        "p": s["period_ms"],
        "t": s["timing"],
    }
    if s.get("letter"):
        out["l"] = s["letter"]
    if s.get("long_flash"):
        out["f"] = 1
    steps = s.get("steps") or []
    levels = s.get("levels")
    if levels:
        out["b"] = 1  # a steady light stays on behind the flashes
        out["s"] = [
            ms if lv == "peak" else -ms for (_, ms, _), lv in zip(steps, levels)
        ]
    elif steps and s["timing"] != "constant":
        out["s"] = [ms if on else -ms for on, ms, _ in steps]
    if s["timing"] in {"insufficient", "timing_conflict"}:
        out.pop("s", None)
    if "s" in out and (
        not any(v > 0 for v in out["s"]) or sum(map(abs, out["s"])) != out["p"]
    ):
        out.pop("s")
        out["t"] = "timing_conflict"
    return out


def web_url(s):
    if not s:
        return None
    s = s.strip()
    parsed = urlsplit(s)
    if (
        parsed.scheme not in ("https", "http")
        or parsed.username
        or parsed.password
        or not parsed.hostname
    ):
        return None
    if parsed.hostname.endswith(("creativecommons.org", "wikimedia.org")):
        return s.replace("http://", "https://", 1)
    return s


def credit(p):
    """Plain text only. Keep the four Commons attribution fields distinct."""
    page = web_url(p["descriptionurl"])
    lic = p["LicenseShortName"] or ""
    if not page or not page.startswith("https://commons.wikimedia.org/"):
        return
    if not re.match(
        r"^(CC BY(-SA)? [1-4]\.\d( [a-z-]+)?|CC0|Public domain)$", lic, re.IGNORECASE
    ):
        return
    url = web_url(p["LicenseUrl"])
    if not url and lic not in ("CC0", "Public domain"):
        return
    by = plain(p["Attribution"]) or plain(p["Artist"])
    if not by:
        return
    return {"by": by, "page": page, "license": lic, "license_url": url or page}


def archive_credit(p):
    return {
        k: plain(p[k])
        if k in ("Artist", "Credit", "Attribution", "UsageTerms")
        else p[k]
        for k in (
            "sha1",
            "url",
            "title",
            "Artist",
            "Credit",
            "Attribution",
            "descriptionurl",
            "LicenseShortName",
            "LicenseUrl",
            "UsageTerms",
        )
    }


def photos_for(more, photos, outlines, sid, credits):
    if sid in photos:
        p, principal = photos[sid]
        terms = credit(p)
        thumb = web_url(p["thumburl"])
        if (
            terms
            and thumb
            and thumb.startswith(
                ("https://thumb.wikimedia.org/", "https://upload.wikimedia.org/")
            )
            and p["width"]
            and p["height"]
            and not p.get("Restrictions")
        ):
            more["photo"] = {
                **terms,
                "thumb": thumb.split("?")[0],
                "title": re.sub(r"^File:|\.\w+$", "", p["title"]),
                "w": p["width"],
                "h": p["height"],
                **({} if principal else {"alt": 1}),
                **({"survey": 1} if p.get("survey") else {}),
                **(
                    {"kind": p["decision"]}
                    if p.get("decision") in ("archive", "context")
                    else {}
                ),
            }
            credits[p["sha1"]] = archive_credit(p)
    if sid in outlines:
        o = outlines[sid]
        terms = credit(o)
        if terms:
            more["outline"] = {
                **terms,
                "m": round(o["height_anchor_mm"] / 1000, 2),
                "xy": [round(v * 1000) for p in o["xy_height_units"] for v in p],
            }
            # The traced silhouette and its scale are one observation.
            more["tower"] = {"m": more["outline"]["m"], "basis": o["anchor_basis"]}
            credits[o["sha1"]] = archive_credit(o)
            credits[o["sha1"]]["changes"] = o["changes"]
            credits[o["sha1"]]["thumb_sha256"] = o["thumb_sha256"]


def usable(sig):
    return bool(sig and (sig.get("s") or sig["t"] == "constant"))


def key(sid):
    return hashlib.sha256(sid.encode()).digest()[0]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--water", type=Path, required=True)
    args = parser.parse_args()
    out = args.out
    observations = reviews()
    dataset = json.loads(args.water.read_text())
    water = dataset["water"]
    db = duckdb.connect()
    db.execute(f"ATTACH '{RELEASE}/pharos.duckdb' AS o (READ_ONLY)")
    db.execute(f"ATTACH '{EXTRA}/atlas_extra.duckdb' AS x (READ_ONLY)")

    def rows(sql):
        cur = db.execute(sql)
        names = [d[0] for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]

    db.execute(
        "CREATE TABLE sheet AS SELECT * FROM o.counted_stations WHERE count_default AND has_coordinates"
    )
    here = "station_id IN (SELECT station_id FROM sheet)"
    raw = rows("SELECT * FROM sheet ORDER BY station_id")
    # Additional CC0 labels retrieved for unlabelled records only. One
    # identifies the gate into Santa Vitória do Palmar rather than a lighthouse.
    labels = json.loads(Path(__file__).with_name("labels.json").read_text())
    # Keep the original languages available in Find, including non-Latin scripts.
    # Use the exact station's own Wikidata entity, never a neighbour's name.
    names = {}
    for filename in ("labels.json", "extra_labels.json"):
        entries = json.loads((ROOT / "data/raw/wikidata" / filename).read_text())
        for binding in entries["results"]["bindings"]:
            value = re.sub(
                r"[\u202a-\u202e\u2066-\u2069]",
                "",
                binding.get("v", {}).get("value", ""),
            ).strip()
            if value:
                names.setdefault(binding["id"]["value"].rsplit("/", 1)[-1], set()).add(
                    value
                )
    stations = [
        r for r in raw if not OUTBUILDING.search(r["name"]) and r["qid"] != "Q33192772"
    ]
    first = {
        r["station_id"]: r
        for r in rows("""SELECT s.station_id, s.year_first_lit y, c.source_url,
        c.license, c.event_precision, c.exhibition_date, c.source
        FROM sheet s JOIN o.event_claims c ON c.event_id = s.year_first_lit_claim_id
        WHERE c.event_type = 'first_lit' AND c.event_year = s.year_first_lit AND c.station_id = s.station_id AND c.open_redistribution_ok""")
    }
    # Select one intact observation. Never mix signals and geometry of separate lamps.
    groups = {}
    for r in rows("""SELECT l.*, v.direction_review AS bearings,
             v.identity_disputed OR v.type_incompatible OR v.code_conflict OR v.optical_mismatch
             OR v.status_evidence IN ('review_identity','optical_match_only','possible_extinction') AS held
             FROM o.station_lights l JOIN o.vintage v USING (station_id, light_id)
             JOIN sheet USING(station_id) ORDER BY light_id"""):
        r["a"] = rhythm(r["signature"]) if r["signature"] else None
        groups.setdefault(r["station_id"], []).append(r)
    programs = {
        r["station_id"]: r
        for r in rows(f"SELECT * FROM x.programs WHERE {here} AND new_program")
    }
    towers = {}
    for r in rows(f"""SELECT * FROM o.towers WHERE {here} AND tower_height_m > 0 AND NOT coalesce(conflict,false)
                      ORDER BY basis DESC, tower_height_m"""):
        towers.setdefault(r["station_id"], r)
    marks = {
        r["record_id"]: r
        for r in rows("SELECT record_id, display_pattern FROM o.daymarks")
    }
    shapes = {
        r["record_id"]: r
        for r in rows("SELECT record_id, shape, base FROM o.structures")
    }
    claims = {}
    for r in rows(
        f"SELECT station_id, property, en FROM o.design_claims WHERE {here} AND property IN ('P186','P9597') AND en IS NOT NULL ORDER BY en"
    ):
        claims.setdefault(r["station_id"], {}).setdefault(r["property"], []).append(
            r["en"]
        )
    heritage = {}
    for r in rows(f"""SELECT station_id, attribute, value, value_num, source, source_url, attribution, license, license_url
                FROM x.heritage WHERE {here} AND rights_tier IN ('cc0','permissive_attribution','public_domain')
                AND status='usable' AND attribute IN ('heritage_protection_status','heritage_register_id',
                'heritage_designation_date','architect_or_engineer','tower_height_m','structure_shape',
                'structure_color_pattern','structure_base_color','material','fresnel_order') ORDER BY claim_id"""):
        heritage.setdefault(r["station_id"], {}).setdefault(r["attribute"], r)
    photos = {
        r["station_id"]: (r, True)
        for r in rows(f"SELECT * FROM o.heroes WHERE {here} AND license_complete")
    }
    # Only adjudicated pictures can fill empty sheets. A landscape or an
    # archival illustration must never outrank a reviewed exterior.
    album = ROOT / "data/processed/album"
    options = [
        rows(f"SELECT * FROM x.photo_options WHERE {here}"),
        rows(f"""SELECT * FROM '{album}/local_screened.parquet'
            WHERE {here} AND NOT excluded_distance ORDER BY station_id"""),
        rows(
            f"SELECT * FROM '{album}/available.parquet' WHERE {here} ORDER BY station_id"
        ),
    ]
    used = {p["sha1"] for p, _ in photos.values()}
    for kind in ("reviewed_exterior", "exterior", "context", "archive"):
        for source in options:
            for r in source:
                if (
                    r["decision"] != kind
                    or r["station_id"] in photos
                    or r["sha1"] in used
                ):
                    continue
                if not credit(r) or r.get("Restrictions"):
                    continue
                photos[r["station_id"]] = (r, False)
                used.add(r["sha1"])
    # The new survey is for previously empty sheets only. Replacing an
    # existing image or recycling its identity requires a new decision.
    survey = ROOT / "data/processed/photography/available.parquet"
    for r in rows(f"SELECT * FROM '{survey}' ORDER BY station_id"):
        sid = r["station_id"]
        if sid in photos or r["sha1"] in used or not r["survey"]:
            raise ValueError(f"Duplicate image or occupied sheet: {sid}")
        if not credit(r) or r.get("Restrictions"):
            raise ValueError(f"Missing image rights for {sid}")
        photos[sid] = (r, False)
        used.add(r["sha1"])
    # A search is not an image or an assertion that the directory has a photo.
    searches = {
        r["station_id"]: r["admiralty"]
        for r in rows(f"SELECT station_id, admiralty FROM '{survey.parent}/requests.parquet' WHERE match_by_code")
    }
    # Keep OLL remote references out of Commons image rights and drawing inputs.
    oll = json.loads((ROOT / "data/processed/oll/linked.json").read_bytes())
    galleries = {
        r["station_id"]: {"by": r["by"], "url": r["url"]}
        for r in rows(f"SELECT * FROM '{album}/galleries.parquet' WHERE {here}")
    }
    outlines = {
        r["station_id"]: r
        for r in rows(
            f"SELECT * FROM '{RELEASE}/separate/profiles/outlines.parquet' WHERE {here}"
        )
    }
    sectors, reach_nm, area = {}, {}, {}
    for r in rows("SELECT * FROM o.sectors ORDER BY light_id, ordinal"):
        if r["from_light_deg"] is not None and r["span_deg"]:
            sectors.setdefault(r["light_id"], []).append(
                [round(r["from_light_deg"], 1), round(r["span_deg"], 1), r["colour"]]
            )
    for r in rows("SELECT * FROM o.photometry"):
        prev = reach_nm.get(r["light_id"], (0, 0, 0))
        reach_nm[r["light_id"]] = tuple(
            max(a, r[k] or 0) for a, k in zip(prev, ("clear_nm", "haze_nm", "fog_nm"))
        )
    for r in rows(f"""SELECT light_id, visibility_nm, sum(geodesic_km2) AS area FROM (
            SELECT light_id, visibility_nm, geodesic_km2 FROM o.footprints WHERE kind='visible'
            UNION ALL SELECT light_id, visibility_nm, geodesic_km2 FROM '{EXTRA}/finnish/views.parquet' WHERE kind='visible')
            GROUP BY ALL"""):
        area.setdefault(r["light_id"], {})[str(r["visibility_nm"])] = r["area"]
    fi = {
        r["station_id"]: r
        for r in rows(f"""SELECT f.* FROM '{EXTRA}/finnish/lamps.parquet' f
            JOIN x.map_coverage c USING (station_id) WHERE c.sea_view""")
    }
    for lamp in json.loads((EXTRA / "finnish/photometry.json").read_text()):
        lid = lamp["light_id"]
        reach_nm[lid] = tuple(
            max(c["luminous_nm"][v] for c in lamp["colours"].values())
            for v in VISIBILITIES
        )
        sectors[lid] = [
            [a["start"], (a["end"] - a["start"]) % 360 or 360, a["colour"]]
            for a in lamp["arcs_seaward"]
        ]

    def visible(lid):
        return (
            lid in reach_nm
            and all(n > 0 for n in reach_nm[lid])
            and all(
                water.get(lid, {}).get(v) and area.get(lid, {}).get(v)
                for v in VISIBILITIES
            )
        )

    def order(light):
        return (
            not light["held"],
            usable(light["a"]),
            not light["bearings"] and visible(light["light_id"]),
            light["timing"] in ("published", "published_repeated", "equal_halves"),
            light["source"] == "uscg",
            light["range_nm"] or 0,
            light["source_id"],
        )

    core, detail, reach, credits, sources = [], {}, {}, {}, set()
    for st in stations:
        sid = st["station_id"]
        light = max(groups.get(sid, []), key=order, default=None)
        locality = (light or {}).get("locality")
        country = st["country"] or country_for((light or {}).get("region"))
        held = bool(light and light["held"])
        if held:
            light = None
        program = programs.get(sid)
        use_extra = bool(program and not usable((light or {}).get("a")))
        published = fi.get(sid) if use_extra else None
        if published and published["light_id"] != program["light_id"]:
            published = None
        obs = published or (None if use_extra else light)
        if re.fullmatch(r"Q[0-9]+", st["name"]):
            st["name"] = (
                labels.get(st["name"], {}).get("label")
                or (light or {}).get("name")
                or "Unnamed light"
            )
        n = short_name(st["name"], locality)
        if sid.startswith("nga:") and (
            len(n) < 3
            or n.lower().startswith("unnamed")
            or n.lower() in {"south", "north", "east", "west", "outer", "inner"}
        ):
            label = {
                "N": "North",
                "S": "South",
                "E": "East",
                "W": "West",
                "NE": "North-east",
                "NW": "North-west",
                "SE": "South-east",
                "SW": "South-west",
            }.get(n, n)
            ref = f"NGA {sid[4:]}"
            n = (
                ref
                if n.isdecimal() or n.lower().startswith("unnamed")
                else f"{label} · {ref}"
            )
        row = {
            "i": sid,
            "n": n,
            "c": country,
            "y": round(st["lat"], 5),
            "x": round(st["lon"], 5),
            "j": key(sid) % 128,
        }
        variants = sorted(
            v for v in names.get(st["qid"], ()) if v.casefold() != n.casefold()
        )
        if variants:
            row["z"] = variants
        more = {
            "name": st["name"].strip().rstrip(".") or n,
            "country": country,
            "license": st["license"],
        }
        if country and not st["country"]:
            more["country_basis"] = "list_region"
        if st["qid"]:
            more["qid"] = st["qid"]
        if held:
            more["held"] = 1
        for field, dest in [("range_nm", "r"), ("focal_m", "h")]:
            value = (obs or {}).get(field) or (
                st[field] if not (held or use_extra) else None
            )
            if value and value > 0:
                row[dest] = round(value, 1)
        if use_extra:
            row["a"] = rhythm(program["signature"])
            more["source"] = program["source"]
            more["program"] = {
                "expression": program["expression"],
                "url": web_url(program["url"]),
                "license": program["license"],
            }
        elif light and light["a"]:
            row["a"] = light["a"]
            more["source"] = light["source"]
        if light and not use_extra:
            more["list"] = {"no": light["source_id"]}
            if light["structure"]:
                more["list"]["structure"] = plain(light["structure"])
            if light["bearings"]:
                more["bearings"] = 1
            if light["audio"]:
                a = json.loads(light["audio"])
                ok = (
                    a.get("timing") == "published"
                    and a.get("period_ms")
                    and a.get("on_off_ms")
                    and sum(a["on_off_ms"]) == a["period_ms"]
                    and len(a["on_off_ms"]) == 2 * a["count"]
                )
                if a.get("emitter"):
                    row["o"] = a["emitter"]
                    more["fog"] = {
                        "emitter": a["emitter"],
                        **(
                            {"p": a["period_ms"], "s": a["on_off_ms"], "n": a["count"]}
                            if ok
                            else {}
                        ),
                    }
        if obs and not more.get("bearings"):
            lid = obs["light_id"]
            if sectors.get(lid):
                more["arcs"] = sectors[lid]
            if visible(lid):
                row["v"] = key(sid) + 1
                # Every ring is encoded independently. Draw even split
                # polygons on the copy of the world nearest the station.
                for colours in water[lid].values():
                    for _, rings in colours:
                        for ring in rings:
                            ring[0] += 1800000 * round(
                                (row["x"] * 5000 - ring[0]) / 1800000
                            )
                reach.setdefault(row["v"] - 1, {})[sid] = water[lid]
                more["reach"] = {
                    "nm": [round(v, 1) for v in reach_nm[lid]],
                    "km2": [round(area[lid][v]) for v in VISIBILITIES],
                }
        extra = heritage.get(sid, {})
        for r in extra.values():
            sources.add(
                (
                    r["source"],
                    r["license"],
                    r["attribution"] or "",
                    web_url(r["license_url"]) or "",
                )
            )
        if sid in towers:
            more["tower"] = {
                "m": round(towers[sid]["tower_height_m"], 1),
                "basis": towers[sid]["basis"],
            }
        elif "tower_height_m" in extra:
            more["tower"] = {
                "m": round(extra["tower_height_m"]["value_num"], 1),
                "basis": "national_height",
            }
        record = (light or {}).get("record_id")
        shape = shapes.get(record, {})
        mark = {
            "shape": shape.get("shape"),
            "base": shape.get("base"),
            "pattern": marks.get(record, {}).get("display_pattern"),
        }
        for k, src in (
            ("shape", "structure_shape"),
            ("base", "structure_base_color"),
            ("pattern", "structure_color_pattern"),
        ):
            if (not mark[k] or mark[k] == "unknown") and src in extra:
                mark[k] = extra[src]["value"]
        mark = {k: v for k, v in mark.items() if v and v != "unknown"}
        if mark:
            more["mark"] = mark
        for field, prop in (("material", "P186"), ("lens", "P9597")):
            if prop in claims.get(sid, {}):
                more[field] = sorted(set(claims[sid][prop]))
        if "material" not in more and "material" in extra:
            more["material"] = [extra["material"]["value"]]
        if "lens" not in more and "fresnel_order" in extra:
            more["lens"] = ["Fresnel order " + extra["fresnel_order"]["value"]]
        if sid in first:
            f = first[sid]
            more["lit"] = {
                "y": f["y"],
                "url": web_url(f["source_url"]),
                "license": f["license"],
                **(
                    {"date": f["exhibition_date"]}
                    if f["event_precision"] == "day" and f["exhibition_date"]
                    else {}
                ),
            }
        h = {
            k: v
            for k, v in extra.items()
            if k.startswith("heritage_") or k == "architect_or_engineer"
        }
        if h:
            src = next(iter(h.values()))
            more["heritage"] = {
                **{k.replace("heritage_", ""): v["value"] for k, v in h.items()},
                "url": web_url(src["source_url"]),
                "attribution": src["attribution"],
            }
        photos_for(more, photos, outlines, sid, credits)
        if mark.get("pattern") == "horizontal bands":
            photo_id = photos[sid][0]["sha1"] if "photo" in more else None
            bands = banding(
                more.get("list", {}).get("structure"),
                mark.get("base"),
                observations.pop((sid, photo_id), None),
            )
            if bands:
                mark["bands"] = bands
        if sid in oll:
            ref = oll.pop(sid)
            if sid in searches and searches[sid] != ref["code"]:
                raise ValueError(f"Conflicting Admiralty numbers for {sid}")
            more["oll"] = ref
        elif sid in searches:
            if "photo" in more and more["photo"].get("kind") != "archive":
                raise ValueError(f"Obsolete photo request: {sid}")
            more["photo_search"] = searches[sid]
        if "photo" not in more and sid in galleries:
            more["gallery"] = galleries[sid]
        core.append(row)
        detail.setdefault(row["j"], {})[sid] = more

    if oll:
        raise ValueError(f"OLL photographs without sheets: {list(oll)}")
    if observations:
        raise ValueError(f"Review changed photographs before export: {list(observations)}")
    for k, pack in reach.items():
        write(out, f"reach/{k}.json", pack)
    for k, pack in detail.items():
        write(out, f"details/{k}.json", pack)
    write(out, "lights.json", {"release": "0.5.6", "cut": "2026-12-15", "lights": core})
    docs = [d for pack in detail.values() for d in pack.values()]
    metrics = {
        "catalogue": len(raw),
        "stations": len(core),
        "countries": len({r["c"] for r in core if r["c"]}),
        "programmes": sum(usable(r.get("a")) for r in core),
        "fixed": sum(r.get("a", {}).get("t") == "constant" for r in core),
        "photos_primary": sum("photo" in d and not d["photo"].get("alt") for d in docs),
        "photos_context": sum(
            d.get("photo", {}).get("kind") == "context" for d in docs
        ),
        "photos_archive": sum(
            d.get("photo", {}).get("kind") == "archive" for d in docs
        ),
        "with_image": sum("photo" in d or "oll" in d for d in docs),
        "with_photograph": sum(
            "oll" in d or ("photo" in d and d["photo"].get("kind") != "archive")
            for d in docs
        ),
        "fog_timed": sum("p" in d.get("fog", {}) for d in docs),
        **dict(Counter(k for d in docs for k in d)),
    }
    # The source tables also contain stations excluded from this maritime map.
    visible = {r["i"] for r in core}
    if metrics.get("photo", 0) != len(photos.keys() & visible) or any(
        p.get("survey") and sid not in visible for sid, (p, _) in photos.items()
    ):
        raise ValueError("Missing photograph or invalid thumbnail address")
    write(out, "counts.json", metrics)
    print(metrics)
    write(out, "image-credits.json", dict(sorted(credits.items())))
    terms = (Path(__file__).parent / "credits.txt").read_text()
    (out / "credits.txt").write_text(
        terms
        + "\n\n"
        + "\n".join(" · ".join(r) for r in sorted(sources))
        + "\n\n"
        + "\n\n".join(dataset["notices"])
        + "\n"
    )


if __name__ == "__main__":
    main()
