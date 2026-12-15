"""Transcribe fields from the 1994 NPS inventory, keeping superseded sites separate."""

import re
import subprocess
import pandas as pd
from .sources import OUT, fetch, sha, write

FILE = "https://www.npshistory.com/publications/historic-light-stations-1994.pdf"
CAPE = "https://www.nps.gov/caha/planyourvisit/chls.htm"
OPT = "https://uslhs.org/node/1427"
DIR = OUT / "history"


def field(t, label):
    m = re.search(r"\b" + label + r":[ \t]*([^\n;]+)", t)
    if m:
        return re.split(r"  +", m[1].strip())[0]


def year(s):
    if not s:
        return None
    m = re.fullmatch(r"\(?((?:1[6-9])\d\d)\)?[. ]*", s)
    return int(m[1]) if m and int(m[1]) <= 1994 else None


def records(pages):
    for n in range(25, 381):
        page = pages[n - 1]
        if not page.strip():
            continue
        state = (
            page.strip()
            .splitlines()[0]
            .strip()
            .replace("/", "I")
            .replace("DELA WARE", "DELAWARE")
        )
        starts = []
        for m in re.finditer(r"(?m)^[ \t]*Location:", page):
            pre = page[: m.start()].rstrip().splitlines()
            if (
                pre[-1]
                .strip()
                .startswith(("Original Optic:", "Relationship to Other Structures:"))
            ):
                pre.pop()
            name = pre.pop().strip()
            while (
                pre
                and pre[-1].strip()
                and re.fullmatch(r"[A-Z0-9 '&.()/-]+", pre[-1].strip())
                and pre[-1].strip() != state
            ):
                name = pre.pop().strip() + " " + name
            starts.append((name, m.start()))
        for idx, (title, start) in enumerate(starts):
            end = starts[idx + 1][1] if idx + 1 < len(starts) else len(page)
            block = page[start:end]
            block = re.sub(
                r"Year Existing Historic Tower\s+Constructed:\s+(?=1[6-9]\d\d)",
                "Year Existing Historic Tower Constructed: ",
                block,
            )
            optic = field(block, "Original Optic")
            if n == 231 and idx == 1:
                optic = "FOURTH ORDER, FRESNEL"
            tower = field(block, "Year Existing Historic Tower Constructed")
            station = field(block, "Year Station Established")
            multiple = bool(re.search(r"Year [A-Z]+ Station Established", block))
            dates = re.findall(r"\((1[6-9]\d\d)\)", optic or "")
            height = field(block, "Tower Height")
            if height and height.isnumeric() and int(height) < 500:
                height = float(height) * 0.3048
            else:
                height = None
            yield dict(
                inventory_id=f"NPS94-{n}-{idx + 1}",
                pdf_page=n,
                region=state,
                name=" ".join(title.split()),
                multiple=multiple,
                station_raw=station,
                tower_raw=tower,
                original_optic_raw=optic,
                year_station_established=year(station),
                year_tower_built=year(tower) if not multiple else None,
                year_original_optic=year(dates[0])
                if len(dates) == 1 and not multiple
                else None,
                tower_height_m=height if not multiple else None,
                material=field(block, "Construction Materials"),
                shape=field(block, "Shape"),
                markings=field(block, "Markings/Patterns"),
            )


def former(pages):
    state = None
    for n in range(389, 401):
        for i, line in enumerate(pages[n - 1].splitlines(), 1):
            line = line.strip()
            if line not in ("Date Tower", "Built") and re.fullmatch(
                "[A-Z][a-z ]+(?:[A-Z][a-z]+)?", line
            ):
                state = line.upper()
            if not state:
                continue
            match = re.search(r"\s(1[6-9]\d\d)(?:\s+(1[6-9]\d\d))?$", line)
            if match and re.search("LIGHT|BEACON", line):
                name = re.split("  +", line[: match.start()].strip())[0]
                if "LIGHT" not in name and "BEACON" not in name:
                    continue
                yield dict(
                    inventory_id=f"NPS94B-{n}-{i}",
                    region=state,
                    pdf_page=n,
                    name=name,
                    year_site_candidate=year(match[1]),
                    year_last_tower_candidate=year(match[2]),
                    ocr_line=line,
                )


def key(s):
    s = s.upper()
    s = re.sub(r"\b(?:LIGHTHOUSE|LIGHT|STATION|HISTORIC DISTRICT)\b", "", s)
    return re.sub("[^A-Z0-9]", "", s)


def candidates(main):
    # Match on unique state/name pairs only. No historic coordinates are inferred.
    n = pd.read_parquet(OUT / "national/stations.parquet")
    n = n[n.source.eq("us_nps_nrhp")].copy()
    n["key"] = n.name.map(key)
    t = main.assign(key=main.name.map(key))
    by = ["key", "region"]
    z = t.drop_duplicates(by, keep=False).merge(
        n.drop_duplicates(by, keep=False)[by + ["source_id", "lat", "lon"]],
        on=by,
        validate="1:1",
    )
    links = pd.read_parquet(OUT / "global/national_links.parquet")
    links = links[links.source.eq("us_nps_nrhp")].dropna(subset="entity_id")
    z = z.merge(
        links[["source_id", "entity_id", "m", "similarity"]],
        on="source_id",
        how="left",
        validate="1:1",
    )
    cat = pd.read_parquet(
        OUT / "global/PharosGlobal.parquet", columns=["name", "entity_id", "p571"]
    ).rename(columns={"name": "catalog_name"})
    z = z.merge(cat, on="entity_id", how="left", validate="m:1")
    z["same_name"] = z.catalog_name.fillna("").map(key) == z.key
    return z


def build():
    DIR.mkdir(exist_ok=True)
    pdf = fetch(
        "history/us1994.pdf",
        FILE,
        "NPS inventory 1994. Check credit for contributed images.",
    )
    if sha(pdf) != "076c74b6a8645a90c7cf0b47e022555065671ad6bd11cac0cb1a0e3a34a516eb":
        raise ValueError("Page layout changed")
    pages = (
        subprocess.check_output(["pdftotext", "-layout", str(pdf), "-"])
        .decode()
        .split("\f")
    )
    data = pd.DataFrame(records(pages))
    if len(data) != 624 or data.inventory_id.duplicated().any():
        raise ValueError("Check PDF layout")
    history = pd.DataFrame(former(pages))
    z = candidates(data)
    for name, table in [
        ("nps_inventory", data),
        ("nps_former", history),
        ("nps_links", z),
    ]:
        for k in table.columns:
            if k.startswith("year_"):
                table[k] = table[k].astype("Int16")
        table.to_parquet(DIR / (name + ".parquet"), index=False, compression="zstd")
    t = z[z.same_name].dropna(
        subset=["p571", "year_station_established", "year_tower_built"]
    )
    separate = t[t.year_station_established.ne(t.year_tower_built)]
    r = dict(
        url=FILE,
        sha256=sha(pdf),
        main=len(data),
        former_candidates=len(history),
        date_count=data.count().to_dict(),
        matched_nrhp=len(z),
        with_qid=len(t),
        differ_established=int(t.year_station_established.ne(t.p571).sum()),
        established_and_tower_differ=len(separate),
        p571_tower=int(separate.p571.eq(separate.year_tower_built).sum()),
    )
    park = fetch("history/chls.html", CAPE, "NPS")
    if not all(str(y) in park.read_text() for y in [1794, 1803, 1854, 1870, 1999]):
        raise ValueError("Recheck Hatteras chronology")
    r["hatteras"] = dict(
        url=CAPE,
        sha256=sha(park),
        year_first_lit=1803,
        year_tower_built=1870,
        year_fresnel_upgrade=1854,
        year_moved=1999,
        raised_with_lens=True,
    )
    write(DIR / "nps.json", r)
    print(r)
    print(data[data.name.str.len() > 60].name.to_list()[:10])


if __name__ == "__main__":
    build()
