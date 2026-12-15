"""Admiralty and Chinese Customs facing pages. Link only by repeated printed light number."""

import json
from pathlib import Path
from .ocr import ROOT
from .sources import OUT

ADM = "cihm_53620"
CHINA = "listoflighthouse00chin"
PAIRS = [(ADM, i) for i in list(range(6, 90, 2)) + list(range(93, 155, 2))] + [
    (CHINA, i) for i in range(10, 20, 2)
]
DEST = OUT / "research_only/spreads"
LEFT = """Transcribe the printed list of lights from the main page. Exactly 5 fields per line separated by |. Fields:
No.|name of light|latitude|longitude|miles seen
One line per numbered row, top to bottom. Use printed spelling of name without the position. Preserve letters or ranges on No. Latitude and longitude as space-separated printed digits for degrees minutes seconds. If a value is missing or unreadable write ?. Do not copy headers, minor page fragments, or remarks. No extra lines."""
RIGHT = """Transcribe the printed list of lights from the main page. Exactly 6 fields per line separated by |. Fields:
No.|colour or peculiarity of tower|height of light feet|height of building feet|year|illuminating apparatus
One line per numbered row, top to bottom. Preserve every printed letter or range of the No. Separate two printed years in a cell with /. Keep D. or C. and printed order. A dash, dittos, blank or unreadable field is ?. Do not copy headers, minor page fragments, or remarks. Do not fill or infer cells. No extra lines."""


def observed(prefix="folios"):
    for f in sorted(ROOT.glob(prefix + "-*/request.json")):
        for k, r in json.loads(f.read_bytes())["inputs"].items():
            p = f.parent / (k + ".json")
            if p.exists():
                yield (Path(r["pdf"]).stem, r["page"]), p


def select(pilot, part=None):
    seen = dict(observed())
    todo = []
    for i, (v, p) in enumerate(PAIRS):
        if pilot and (v, p) not in [(ADM, 78), (CHINA, 14), (ADM, 93)]:
            continue
        if part is not None and i % 2 != part:
            continue
        for page, prompt in [(p, LEFT), (p + 1, RIGHT)]:
            if (v, page) in seen:
                continue
            note = (
                " No. is at far right."
                if v == CHINA and page != p
                else " No. is at left."
            )
            todo.append((v, page, 1770, 1770, prompt + note))
    if not 0 < len(todo) <= 156:
        raise ValueError("No further facing pages")
    return todo


def serial(x):
    import re

    s = re.sub(r"\s+", "", x.casefold().strip(". ")).replace("–", "-").replace("—", "-")
    return s if re.fullmatch(r"[1-9]\d{0,3}[a-z]?(?:-[1-9]\d{0,3}[a-z]?)?", s) else None


def angle(x):
    if not isinstance(x, str):
        return None
    # Reject partial, signed, compound and unparseable cells. Preserve text separately.
    import re

    s = re.sub(r"[°′'’″\"]", " ", x).strip()
    m = re.fullmatch(r"(\d{1,3})\s+(\d{1,2}(?:\.\d+)?)(?:\s+(\d{1,2}(?:\.\d+)?))?", s)
    if not m:
        return None
    deg, minute, second = map(lambda y: float(y or 0), m.groups())
    if minute >= 60 or second >= 60 or (m[3] and "." in m[2]):
        return None
    return deg + minute / 60 + second / 3600


def cell(x):
    x = x.strip()
    return x if x and x not in {"—", "-", "?"} else None


def extract(pages):
    import pandas as pd
    from .sources import sha

    rows = []
    names = [
        ["name", "latitude", "longitude", "miles"],
        ["appearance", "light_ft", "building_ft", "years", "apparatus"],
    ]
    for v, p in PAIRS:
        for side, cols in enumerate(names):
            if (v, p + side) not in pages:
                continue
            path = pages[v, p + side]
            r = json.loads(path.read_bytes())
            for line, s in enumerate(r["text"].splitlines(), 1):
                parts = s.strip().strip("|").split("|")
                number = serial(parts[0])
                ok = len(parts) == len(cols) + 1 and number is not None
                rows.append(
                    dict(
                        volume=v,
                        left_page=p,
                        side=side,
                        pdf_page=p + side,
                        line=line,
                        job=path.parent.name,
                        ocr_sha256=sha(path),
                        text=s,
                        ended=r["ended"],
                        number=number,
                        parsed=ok,
                        **(
                            dict(zip(cols, map(cell, parts[1:]), strict=True))
                            if ok
                            else {}
                        ),
                    )
                )
    return pd.DataFrame(rows)


def reconcile(lines):
    import pandas as pd
    from .catalog import clean, nearest

    index = ["volume", "left_page", "number"]
    d = lines[
        lines.parsed
        & lines.ended
        & ~lines.duplicated(["volume", "side", "number"], keep=False)
    ].copy()
    left = d[d.side.eq(0)][
        index + ["line", "name", "latitude", "longitude", "miles"]
    ].rename(columns={"line": "line_left"})
    right = d[d.side.eq(1)][
        index + ["line", "appearance", "light_ft", "building_ft", "years", "apparatus"]
    ].rename(columns={"line": "line_right"})
    t = left.merge(right, on=index, validate="1:1")
    t["year_field"] = t.volume.map(
        {ADM: "established_or_altered", CHINA: "lighted_with_possible_alterations"}
    )
    t["printed_year_tokens"] = t.years.str.findall(r"(?<!\d)(?:1[5-8]\d\d)(?!\d)")
    # Unverified orientation assumptions in these volumes. Never overwrite station coordinates.
    lat = t.latitude.map(angle).astype(float)
    lon = t.longitude.map(angle).astype(float)
    ok = (t.volume.eq(ADM) & lat.between(0, 85) & lon.between(45, 180)) | (
        t.volume.eq(CHINA) & lat.between(15, 45) & lon.between(105, 135)
    )
    t["lat"] = lat.where(ok)
    t["lon"] = lon.where(ok) * t.volume.map({CHINA: 1, ADM: -1})
    sites = pd.read_parquet(OUT / "global/stations.parquet")
    m = nearest(t, sites).set_index("i")
    candidates = sites.loc[m.j].set_axis(m.index)
    a = t.loc[m.index, "name"].map(clean)
    b = candidates.name.map(clean)
    valid = a.eq(b) & a.str.len().ge(4) & m.m.le(2000) & m.gap.gt(1000)
    t["candidate_station_id"] = candidates.station_id.where(valid)
    t["approx_distance_m"] = m.m.where(valid)
    t["causal_eligible"] = False
    return t


def evaluate(t):
    import pandas as pd

    keys = ["volume", "left_page", "number"]
    gold = pd.concat(
        [
            pd.read_csv("research/validation/" + name + ".csv", dtype=str).assign(
                split=label
            )
            for name, label in (("folios", "pilot"), ("folios_unseen", "unseen"))
        ],
        ignore_index=True,
    )
    gold["left_page"] = gold.left_page.astype(int)
    v = gold.merge(
        t,
        on=keys,
        how="left",
        suffixes=("_reference", ""),
        indicator=True,
        validate="1:1",
    )
    v["matched"] = v._merge.eq("both")
    for k in ("light_ft", "building_ft", "years"):
        v[k + "_exact"] = v.matched & v[k].fillna("").eq(v[k + "_reference"].fillna(""))
    v["legible_years"] = ~v.years_reference.str.contains("?", regex=False, na=False)
    v["years_sequence"] = (
        v.matched
        & v.legible_years
        & v.years_reference.str.split("/").eq(v.printed_year_tokens)
    )
    return v


def validated_pages(prefix, expected):
    observations = list(observed(prefix))
    pages = dict(observations)
    if set(pages) != expected or len(observations) != len(pages):
        raise ValueError("Incomplete or repeated folio transcription")
    return pages


def build():
    import pandas as pd
    from .sources import sha, write

    pages = validated_pages(
        "folios", {(v, p + side) for v, p in PAIRS for side in range(2)}
    )
    zoom = validated_pages("columns", {(v, p + 1) for v, p in PAIRS})
    original = extract(pages)
    right = extract(zoom)
    lines = pd.concat([original, right], ignore_index=True)
    prior = reconcile(original)
    t = reconcile(pd.concat([original[original.side.eq(0)], right], ignore_index=True))
    keys = ["volume", "left_page", "number"]
    fields = ["light_ft", "building_ft", "years", "apparatus"]
    t = t.merge(
        prior[keys + fields],
        on=keys,
        how="left",
        validate="1:1",
        suffixes=("", "_first"),
        indicator=True,
    )
    t["repeated"] = t.pop("_merge").eq("both")
    for k in fields:
        t[k + "_confirmed"] = t.repeated & t[k].notna() & t[k].eq(t[k + "_first"])
    validation = pd.concat(
        [
            evaluate(table).assign(method=key)
            for key, table in (("full", prior), ("columns", t))
        ],
        ignore_index=True,
    )
    DEST.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for k, d in [("lines", lines), ("pairs", t), ("validation", validation)]:
        path = DEST / (k + ".parquet")
        d.to_parquet(path, index=False, compression="zstd")
        hashes[path.name] = sha(path)
    summary = dict(
        pages=len(pages),
        renders=len(pages) + len(zoom),
        complete=sum(
            json.loads(p.read_bytes())["ended"]
            for p in [*pages.values(), *zoom.values()]
        ),
        lines=len(lines),
        parsed=int(lines.parsed.sum()),
        pairs=len(t),
        first_pass_pairs=len(prior),
        by_book=t.volume.value_counts().to_dict(),
        possible_coordinates=int(t.lat.count()),
        candidate_station_links=int(t.candidate_station_id.count()),
        repeated=int(t.repeated.sum()),
        agreements={k: int(t[k + "_confirmed"].sum()) for k in fields},
        validation={},
        sha256=hashes,
        causal_eligible=False,
    )
    for (split, method), g in validation.groupby(["split", "method"]):
        summary["validation"][split + "_" + method] = dict(
            rows=len(g),
            **g[
                [
                    "matched",
                    "light_ft_exact",
                    "building_ft_exact",
                    "legible_years",
                    "years_exact",
                    "years_sequence",
                ]
            ]
            .sum()
            .to_dict(),
        )
    write(DEST / "report.json", summary)
    print(summary)


def columns(pilot):
    """Second pass. Remove the column of remarks, retaining integer line and year IDs."""
    from PIL import Image, ImageOps
    from .ocr import raster

    seen = {Path(x).stem for x in ROOT.glob("columns-*/*.json")}
    todo = []
    for volume, p in PAIRS:
        if pilot and (volume, p) not in {
            (ADM, 78),
            (ADM, 6),
            (ADM, 93),
            (CHINA, 14),
            (CHINA, 18),
        }:
            continue
        k = f"{volume}-{p + 1:04}-columns"
        if k in seen:
            continue
        path = ROOT / "input" / (k + ".png")
        if not path.exists():
            _, img = raster(volume, p + 1, 2400, 2400)
            with Image.open(img) as source:
                w, h = source.size

                def band(left, right):
                    return source.crop(
                        (
                            round(w * left),
                            round(0.067 * h),
                            round(w * right),
                            round(0.95 * h),
                        )
                    )

                if volume == ADM:
                    page = band(0.092, 0.585)
                else:
                    # Keep the original y coordinates. Move the No. strip to the left of the description.
                    col, number = band(0.0, 0.457), band(0.807, 0.907)
                    page = Image.new("L", (col.width + number.width, col.height), 255)
                    page.paste(number, (0, 0))
                    page.paste(col, (number.width, 0))
                ImageOps.autocontrast(page.convert("L"), cutoff=1).save(path)
        prompt = (
            RIGHT.replace(
                "Separate two printed years in a cell with /.",
                "Include ALL years in each cell, even on a second or third line (including altd.). Join years with / in order.",
            )
            + " No. is on the left. Pay special attention to the leading digit of the No. and suffixes a, b. Include every digit as printed."
        )
        todo.append((volume, p + 1, 0, path, prompt))
    if not 0 < len(todo) <= 78:
        raise ValueError("No further columns")
    return todo


if __name__ == "__main__":
    build()
