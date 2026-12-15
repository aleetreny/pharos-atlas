"""Offline adjudication of NZ and CA light-station events. Run from project root."""
import csv
import hashlib
import html
import json
import math
import re
import subprocess
from collections import Counter
from functools import cache
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
RAW = Path("data/raw/crownlights")
OUT = Path("data/processed/crownlights")
NZ = Path("data/raw/chronicles/maritime_nz")
FHD = Path("data/raw/national/ca_parks_heritage")
RELEASE = Path("data/processed/reference_040/global")
NATIONAL = Path("data/processed/national/stations.parquet")
LOCK = json.loads((HERE / "sources.json").read_text())
OGL = "https://open.canada.ca/en/open-government-licence-canada"
CA_FACTS = "https://ised-isde.canada.ca/site/ised/en/about-copyright"
NZ_FACTS = "https://data.govt.nz/assets/Uploads/nzgoal-version-1-appendix-3.pdf"
CCG_TERMS = "https://www.canada.ca/en/canadian-coast-guard/corporate/publications/open-information-licence.html"
IDENTITY_SHA = "ad47743c8fd944d4b81d2c240dfbde0393a569bbcd8295f940e9ec03f63ac145"
PARKS = "https://parks.canada.ca/termes-terms"
# Rights apply to an isolated station/year observation only. Never export excerpts.
RIGHTS = {
    "ajhr": ("NZ Marine Department via Papers Past", "Public domain in NZ (historic Crown report)", "https://paperspast.natlib.govt.nz/help/copyright"),
    "mnz": ("Maritime New Zealand", "Facts only | Maritime NZ copyright, personal reproduction only without permission", "https://maritimenz.govt.nz/about-us/contact-us/copyright-statement/"),
    "nz-brett.html": ("Department of Conservation New Zealand", "CC-BY-4.0", "https://www.doc.govt.nz/footer-links/copyright/"),
    "fhd": ("Parks Canada, Federal Heritage Designations 2026", "Open Government Licence – Canada 2.0", OGL),
    "ca-louisbourg.html": ("Parks Canada, Fortress of Louisbourg", "Facts only | Parks Canada non-commercial reproduction terms", PARKS),
    "ca-spear.html": ("Parks Canada, Cape Spear", "Facts only | Parks Canada non-commercial reproduction terms", PARKS),
    "ca-sambro.html": ("Senate of Canada, Debates", "Facts only | Senate proceedings, reproduction for financial gain excluded", "https://sencanada.ca/en/committees/about/permission/"),
    "ca-nl.html": ("Government of Newfoundland and Labrador", "Facts only | Provincial copyright, no unauthorized copying", LOCK["ca-nl.html"]["url"]),
    "ca-verte.pdf": ("House of Commons of Canada, Debates", "Facts only | Speaker permission for study/research, commercial reproduction requires permission", LOCK["ca-verte.pdf"]["url"]+"#page=94"),
    "ca-bush.pdf": ("Edward F. Bush, The Canadian Lighthouse, Indian and Northern Affairs Canada, 1975", "Public domain in Canada (Crown text 1975, Copyright Act s.12)", "https://laws-lois.justice.gc.ca/eng/acts/C-42/section-12.html"),
    "ca-babaian.pdf": ("S. A. Babaian, Canada Science and Technology Museum, 2006", "Facts only | Canada Science and Technology Museum copyright", LOCK["ca-babaian.pdf"]["url"]),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def review(country):
    with (HERE / f"{country}.tsv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def source_file(path):
    if path.parent == RAW:
        meta = LOCK[path.name]
    else:
        meta = json.loads(Path(str(path)+".meta.json").read_text())
    require(path.stat().st_size == meta["bytes"] and sha(path) == meta["sha256"], str(path))
    return dict(raw_file=str(path), raw_sha256=meta["sha256"],
                source_url=meta.get("canonical_url") or meta["url"],
                raw_scope=meta.get("raw_scope", "full_response"))


def clean(text):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).split())


@cache
def pdf_page(name, page):
    text = subprocess.check_output(
        ["pdftotext", "-f", page, "-l", page, "-enc", "UTF-8", str(RAW/name), "-"]
    ).decode()
    text = " ".join(text.split())
    if name == "ca-bush.pdf":
        # Spaces within dates checked against the rendered pages. No year inference.
        text = re.sub(r"\b1\s*([789])\s*(\d)\s*(\d)\b", r"1\1\2\3", text)
        text = text.replace("1 5 September", "15 September")
    return text


def extract(pattern, text):
    match = re.search(pattern, text)
    require(match and len(match[0]) < 420, pattern)
    return match[0]


def archive_tables():
    aliases = {"Moko Hinou": "Mokohinou", "Chickens Island (Marotiri)": "Chicken Island (Marotiri)",
               "Castlepoint": "Castle Point", "Centré Island": "Centre Island",
               "Waipapa Point": "Waipapapa Point", "Stephen Island": "Stephens Island"}
    tables = {}
    for edition in (1909, 1914, 1915, 1917):
        text = (RAW/f"ajhr-{edition}.txt").read_text()
        if edition == 1917:
            rows = [[clean(cell) for cell in re.findall(r"<t[dh]>(.*?)</t[dh]>", row, re.S)]
                    for row in re.findall(r"<tr>(.*?)</tr>", text, re.S)]
        else:
            rows = [[s.strip() for s in line.split("|")[1:-1]] for line in text.splitlines()
                    if line.startswith("| ") and not line.startswith("| ---")]
        head = rows.pop(0)
        require(head[0].startswith("Name of Lighthouse") and head[-1].startswith("Date first lighted"), edition)
        entries = {}
        for i, cells in enumerate(rows, 1):
            require(len(cells) == 8, cells)
            name, date = cells[0], cells[-1]
            key = aliases.get(name, name)
            if m := re.search(r"(1[89]\d\d)\.?$", date):
                entries.setdefault((key, int(m[1])), (i, f"{name} | {head[-1]} {date}"))
        tables[edition] = entries
    return tables


def distance_m(a, b):
    if None in (*a, *b):
        return None
    lat, lon, y, x = map(math.radians, (*a, *b))
    h = math.sin((y-lat)/2)**2 + math.cos(lat)*math.cos(y)*math.sin((x-lon)/2)**2
    return round(12742000 * math.asin(math.sqrt(h)), 1)


def station_index():
    # Protect the two complete candidate pools against new homonyms. Allow the
    # verified years to be integrated without invalidating the review itself.
    identity = ["station_id", "entity_id", "name", "country", "admiralty", "lat", "lon",
                "code_conflict", "count_default"]
    cols = [*identity, "year_first_lit"]
    rows = pq.read_table(RELEASE/"stations.parquet", columns=cols).to_pylist()
    pool = [{k: row[k] for k in identity} for row in rows if row["country"] in {"NZ", "CA"}]
    pool.sort(key=lambda row: row["station_id"])
    require(digest(json.dumps(pool, sort_keys=True)) == IDENTITY_SHA, "Unreviewed NZ/CA identities")
    reps = pq.read_table(RELEASE/"membership.parquet", filters=[("representative", "=", True)],
                         columns=["station_id", "entity_id"]).to_pylist()
    by_id = {r["station_id"]: r for r in rows}
    require(len(by_id) == len(rows) == len(reps) and
            Counter((r["station_id"], r["entity_id"]) for r in reps) ==
            Counter((r["station_id"], r["entity_id"]) for r in rows), "representative drift")
    return by_id


def event(stations, country, r, origin, doc, evidence, locator, *, position=None,
          ref=None, checks=(), kind="first_lit"):
    year = int(r["year"])
    accepted = r["decision"] == "accept"
    ids = [] if r["stations"] == "-" else r["stations"].split(",")
    candidates = [stations[i] for i in ids]
    require(all(s["country"] == country for s in candidates), r)
    s = candidates[0] if len(ids) == 1 else {}
    distance = distance_m(position, (s.get("lat"), s.get("lon"))) if position and s else None
    if accepted:
        require(s and s["count_default"] and not s["code_conflict"], r)
        require(str(year) in evidence and kind == "first_lit" and
                re.search(r"\bfirst (lit|lighted|displayed|illuminated)\b|\bfirst .{0,35}?lighthouse was lit|\bfirst time\b",
                          evidence, re.I), r)
        require(s["year_first_lit"] in {None, year}, "release date conflict")
        if country == "CA":
            require(ref and distance is not None and distance <= 200, r)
            if s["admiralty"]:
                require(s["admiralty"] == ref["adm_id"], r)
        elif position and r["label"] not in {"Centre Island", "Cape Foulwind"}:
            require(distance is not None and distance < 2300, r)
    source, license_text, terms = RIGHTS[origin]
    scoped = license_text.startswith("Facts only")
    basis = (NZ_FACTS if country == "NZ" else CA_FACTS) if scoped else terms
    position_exception = r["label"] in {"Centre Island", "Cape Foulwind"}
    return dict(station_id=s.get("station_id") if accepted else None,
                entity_id=s.get("entity_id") if accepted else None, event_type=kind, event_year=year,
                source=source, source_id=locator, **doc, license=license_text, license_url=terms,
                rights_basis_url=basis, rights_scope="isolated_event_facts_only",
                evidence_sha256=digest(evidence), evidence=evidence,
                open_redistribution_ok=accepted, accepted=accepted,
                reason=r["decision"], assessment=r["assessment"], country=country,
                label=r["label"], candidate_station_ids=ids, station_name=s.get("name"),
                station_lat=s.get("lat"), station_lon=s.get("lon"), position_distance_m=distance,
                identity_basis=("unresolved" if not accepted else
                                "name_and_historical_context_bad_source_position" if position_exception else
                                "name_and_historical_context" if distance is None else "name_position_and_context"),
                position_ref_license="Canadian Coast Guard Open Information Licence 1.0" if ref else None,
                position_ref_license_url=CCG_TERMS if ref else None,
                position_ref_id=ref["source_id"] if ref else None,
                position_ref_url=ref["url"] if ref else None,
                position_ref_sha256=ref["raw_sha256"] if ref else None,
                other_sources=[p["source_url"] for p in checks],
                other_raw_sha256=[p["raw_sha256"] for p in checks],
                other_raw_files=[p["raw_file"] for p in checks],
                co_new_tower=r["decision"] == "new_tower", causal_eligible=False)


def rejected(r, year, decision, assessment):
    return {**r, "year": year, "decision": decision, "assessment": assessment}


def new_zealand(stations, files):
    tables = archive_tables()
    review_rows = review("nz")
    expected = {(r["label"], int(r["year"])) for r in review_rows}
    require(expected == set(tables[1917]) | {("Baring Head", 1935), ("Cape Reinga", 1941)}, "AJHR coverage")
    require(set(tables[1915]) <= expected, "1915 drift")
    require({r["mnz_slug"] for r in review_rows if r["mnz_slug"] != "-"} ==
            {p.stem for p in (NZ/"pages").glob("*.html")}, "MNZ coverage")
    index = source_file(NZ/"index.html")
    index_text = clean((NZ/"index.html").read_text())
    more = {"Cape Foulwind": "nz-foulwind", "Channel Island": "ajhr-1915-channel",
            "Kaipara Head": "nz-kaipara", "Okuri Point": "nz-okuri", "Karori Rock": "nz-karori",
            "Nelson": "nz-nelson", "Pencarrow Head": "nz-pencarrow", "Akaroa Head": "nz-akaroa"}
    for r in review_rows:
        label, year, slug = r["label"], int(r["year"]), r["mnz_slug"]
        key = label, year
        editions = [n for n in (1915, 1917, 1909, 1914) if key in tables[n]]
        checks = [files[f"ajhr-{n}.txt"] for n in editions]
        if label in more:
            checks.append(files[more[label]+".txt"])
        if label in {"Kaipara Head", "Portland Island", "Akaroa Head", "Nelson"}:
            phrase = {"Kaipara Head": "Pouto Point, Kaipara north", "Nelson": "Nelson Boulder Bank",
                      "Portland Island": "Portland Island, tower relocated to Wairoa",
                      "Akaroa Head": "Akaroa Head, now relocated to Akaroa township"}[label]
            require(phrase in index_text, phrase)
            checks.append(index)
        pos = None
        if slug != "-":
            path = NZ/"pages"/(slug+".html")
            mnz = source_file(path)
            page = path.read_text()
            title = clean(re.search(r"<h1\b[^>]*>(.*?)</h1>", page, re.S)[1])
            lines = [clean(p) for p in re.findall(r"<p\b[^>]*>(.*?)</p>", page, re.S)]
            position = lines[lines.index("Location:")+1]
            lat, lon = re.findall(r"(\d+)°(\d+)", position)
            require("south" in position and "east" in position, position)
            pos = -(int(lat[0])+int(lat[1])/60), int(lon[0])+int(lon[1])/60
            i = lines.index("Date light first lit:")
            require(lines[i+1] == str(year), slug)
            origin, doc, locator = "mnz", mnz, slug
            evidence = title+" | "+" ".join(lines[i:i+2])
            # Do not rely on the internally contradictory modern page as the primary date.
            if label == "Cape Foulwind":
                checks.append(mnz)
                origin, doc, locator = "ajhr", files["nz-foulwind.txt"], "AJHR1877-I.2.2.3.33:1"
                evidence = (RAW/"nz-foulwind.txt").read_text().strip()
                checks.remove(doc)
            if label == "French Pass":
                evidence = extract(r"In 1884, the French Pass.*?The lighthouse was first lit that year\.", " ".join(lines))
        elif label == "Cape Brett":
            origin, doc, locator = "nz-brett.html", files["nz-brett.html"], "cape-brett-lighthouse"
            evidence = extract(r"The Cape Brett lighthouse was first lit on 21 February 1910",
                               clean((RAW/origin).read_text()))
        else:
            require(len(checks) >= 2, key)
            edition = editions[0]
            number, evidence = tables[edition][key]
            origin, doc, locator = "ajhr", checks.pop(0), f"AJHR-{edition}-H15-row-{number}"
        yield event(stations, "NZ", r, origin, doc, evidence, locator, position=pos, checks=checks)
        if slug == "-":
            continue
        exclusions = {
            "Cape Foulwind": [
                (1874, "superseded_claim", "La narración contradice el campo de la ficha y el informe contemporáneo de 1877.", r"The first light was lit in 1874\."),
                (1926, "replacement", "La fecha corresponde expresamente a la torre nueva.", r"The light in the new tower was first lit in 1926\.")],
            "Puysegur Point": [(1987, "relighting", "Reanudación de la luz histórica.", r"In 1987,.*?re-established\.")],
            "Dog Island": [(1925, "unspecified_optic", "Cambio de lámparas y lente giratoria sin identificación explícita de Fresnel.", r"In 1925,.*?rotating lens\.")],
            "Cape Palliser": [(1897, "original_optic", "Es la lente Fresnel original del primer encendido.", r"original Fresnel lens installed in 1897")],
        }
        for y, status, note, pattern in exclusions.get(label, []):
            proposal = rejected(r, y, status, note)
            etype = "fresnel_conversion" if status.endswith("_optic") else "first_lit"
            yield event(stations, "NZ", proposal, "mnz", mnz, extract(pattern, " ".join(lines)),
                        slug+"-"+status, position=pos, kind=etype, checks=checks[:1])


def heritage():
    raw = FHD/"federal_heritage_designations_2026.csv"
    doc = source_file(raw)
    source_file(FHD/"package.json")
    pkg = json.loads((FHD/"package.json").read_text())["result"]
    require(pkg["license_id"] == "ca-ogl-lgo" and pkg["license_url"] == OGL, "FHD rights")
    require({doc["source_url"], LOCK["ca-fr.csv"]["url"]} <= {r["url"] for r in pkg["resources"]}, "FHD resources")
    def read(path, start):
        with path.open(encoding="cp1252", errors="replace", newline="") as f:
            rows = csv.reader(f)
            next(rows)
            return {r[0]: " ".join(" ".join(r[start:start+4]).split()) for r in rows if r}
    return doc, read(raw, 7), read(RAW/"ca-fr.csv", 6)


def canada(stations, files):
    doc, records, french = heritage()
    refs = {r["source_id"]: r for r in pq.read_table(
        NATIONAL, filters=[("source", "=", "ca_ccg_notmar")]).to_pylist()}
    for r in review("ca"):
        key, loc = r["document"], r["locator"]
        checks = []
        ref, position = None, None
        if r["ccg"] != "-":
            ref = refs["CCG_"+r["ccg"]]
            require(sha(Path(ref["raw_file"])) == ref["raw_sha256"], r["ccg"])
            position = ref["lat"], ref["lon"]
        if key == "fhd":
            material, payload = doc, records[loc]
            if loc in {"80", "11739", "14574"}:
                require(re.search("allumé.{0,44}"+r["year"], french[loc], re.I), loc)
                checks.append(files["ca-fr.csv"])
        elif key.endswith(".pdf"):
            material = {**files[key], "source_url": files[key]["source_url"]+"#page="+loc}
            payload = pdf_page(key, loc)
        else:
            material = files[key]
            payload = clean((RAW/key).read_text(encoding="cp1252" if key == "ca-nl.html" else "utf-8"))
        start = int(r["offset"])
        evidence = payload[start:start+int(r["length"])]
        require(digest(evidence) == r["text_hash"], f"Canadian evidence drift: {loc}")
        if r["label"] == "Fort Amherst":
            checks.extend([doc, files["ca-bush.pdf"]] if r["year"] == "1852" else [files["ca-spear.html"]])
            require("In 1852, a new lighthouse was built" in records["14452"], "Amherst")
        elif r["label"] in {"Carmanah Point", "Point Amour"}:
            checks.append(doc)
        kind = "fresnel_conversion" if r["decision"] in {"original_optic", "new_tower", "unspecified_optic"} else "first_lit"
        yield event(stations, "CA", r, key, material, evidence, loc if key == "fhd" else
                    f"{key}:{loc}:{r['label']}:{r['year']}", position=position, ref=ref, checks=checks, kind=kind)


def build():
    files = {p: source_file(RAW/p) for p in LOCK}
    stations = station_index()
    return [*new_zealand(stations, files), *canada(stations, files)]


def main():
    rows = build()
    selected = [r for r in rows if r["accepted"]]
    require(len({r["station_id"] for r in selected}) == len(selected), "duplicate first light")
    require(len({(r["source"], r["source_id"]) for r in rows}) == len(rows), "duplicate claim")
    OUT.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pylist(rows)
    target = OUT/"events.parquet"
    pq.write_table(table, target, compression="zstd")
    require(pq.read_table(target).to_pylist() == rows, "round trip")
    # Explicit whitelist excludes excerpts, review notes and spatial attributes.
    public = ["station_id", "entity_id", "event_type", "event_year", "source", "source_id",
              "source_url", "license", "license_url", "rights_basis_url", "rights_scope",
              "raw_scope", "evidence_sha256", "raw_sha256", "open_redistribution_ok", "accepted"]
    pq.write_table(table.filter(table["accepted"]).select(public), OUT/"facts.parquet", compression="zstd")
    counts = {c: dict(Counter(r["reason"] for r in rows if r["country"] == c)) for c in ("NZ", "CA")}
    summary = dict(reviewed=len(rows), accepted=len(selected), decisions=counts,
                   event_types=dict(Counter(r["event_type"] for r in selected)),
                   source_bytes=sum(m["bytes"] for m in LOCK.values()),
                   raw_scopes=dict(Counter(r["raw_scope"] for r in selected)),
                   identity_bases=dict(Counter(r["identity_basis"] for r in selected)),
                   input_sha256={str(p.resolve().relative_to(HERE.parents[1])):sha(p) for p in [RELEASE/"stations.parquet", RELEASE/"membership.parquet",
                                NATIONAL, HERE/"nz.tsv", HERE/"ca.tsv", HERE/"sources.json"]},
                   output_sha256={p.name:sha(p) for p in [target, OUT/"facts.parquet"]})
    (OUT/"audit.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
