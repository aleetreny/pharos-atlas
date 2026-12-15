"""Independent audit of Estonian ranges, rhythms and construction episodes."""

from pathlib import Path
import json
import math
from decimal import Decimal
import numpy as np
import re
import time
import xml.etree.ElementTree as ET
import pandas as pd
from html import unescape
from .sources import RAW, OUT, fetch, sha, write
from .signals import compile_light
from .optics.photometry import luminous_nm, effective_cd

BASE = RAW / "estonia"
NMA = "https://nma.transpordiamet.ee/"
XML = RAW / "holdout_aids/ee_nma/nma_atons.xml"
DEST = OUT / "research_only/estonia"
POLICY = "Estonian Transport Administration, inspection only"


def cache(path, name):
    if not (BASE / name).exists():
        time.sleep(1.5)
    return fetch("estonia/" + name, NMA + path, POLICY, attempts=1, timeout=35)


def catalogue():
    xsd = cache("xsd_file", "nav.xsd")
    index = cache("open_lighthouses/", "inventory.html")
    items = {
        n: key
        for key, n in re.findall(
            r'<td class="col_0"><a href="/aton/(\d+)/?">([^<]+)</a>', index.read_text()
        )
    }
    if len(items) != 55 or len(set(items.values())) != 55:
        raise ValueError("New catalogue version")
    return xsd, index, items


def download():
    for no, key in catalogue()[2].items():
        path = cache(f"aton/{key}/", key + ".html")
        if "Märgi number" not in path.read_text():
            raise ValueError(no)
        print(no, key, flush=True)


def durations(formula):
    """Parse paired durations, including (on+off)*count, in exact ms. No code execution."""
    if formula == "püsituli":
        return []
    value = r"[0-9]{1,3}(?:\.[0-9]{1,3})?"

    def ms(s):
        if not re.fullmatch(value, s) or Decimal(s) <= 0:
            raise ValueError("Nonpositive or imprecise phase")
        return int(Decimal(s) * 1000)

    expr, period = formula.split("=")
    m = re.match(rf"^\(({value})\+({value})\)\*([1-9][0-9]?)\+", expr)
    parts = []
    if m:
        parts = [ms(m[1]), ms(m[2])] * int(m[3])
        expr = expr[m.end() :]
    parts.extend(ms(n) for n in expr.split("+"))
    if len(parts) % 2 or sum(parts) != ms(period):
        raise ValueError("Phase boundaries or printed sum")
    return parts


def rhythm(character, expr):
    program = compile_light(character)
    intervals = durations(expr)
    if program["kind"] != "light":
        return "unrecognized", None
    if program["code"] == "F" and not intervals:
        return "fixed", None
    if program["code"] == "MO":
        return "morse_not_segmented", None
    if (
        not intervals
        or sum(intervals) != program.get("period_ms")
        or len(intervals) != len(program["steps"])
    ):
        return "incompatible", None
    if program["code"] == "OC":
        # Source gives the short eclipse first. Its phase origin is not independently verified.
        return "occulting_unoriented", None
    if program["code"] in ("FFL", "FLFL"):
        return "two_levels", None
    widths = [t for _, t, _ in program["steps"]]
    return ("exact" if widths == intervals else "different"), max(
        abs(i - j) for i, j in zip(widths, intervals, strict=True)
    )


def fields(page):
    def clean(t):
        return unescape(re.sub(r"<[^>]+>", "", t)).strip()

    return {
        clean(k): clean(v)
        for k, v in re.findall(
            r'<th id="django_aton_label">(.*?)</th>\s*<td>(.*?)</td>',
            page.read_text(),
            re.S,
        )
    }


def year(t):
    return int(t) if re.fullmatch(r"[1-2]\d{3}", t) else None


def bearing_mismatch(edges, colors, spans, offset=180):
    """Integrate mismatched degrees over all source boundaries, including narrow arcs."""
    cuts = sorted(
        set([*edges, *((x + offset) % 360 for a, b, _ in spans for x in (a, b))])
    )
    error = 0.0
    for left, right in zip(cuts, cuts[1:]):
        ray = (left + right) / 2
        angle = (ray - offset) % 360
        ref = [
            c
            for a, b, c in spans
            if (a <= angle < b if a < b else a > b and (a <= angle or angle < b))
        ]
        if len(ref) != 1:
            raise ValueError("Incomplete or overlapping reference")
        if colors[np.searchsorted(edges, ray) - 1] != {"D": "", "Y": "W"}.get(
            ref[0], ref[0]
        ):
            error += right - left
    return error


def crosscheck(t, lights, towers, deps):
    from .optics.photometry import sectors, angular_grid
    from .chronology import coords

    paths = [
        OUT / "global/lights.parquet",
        OUT / "global/membership.parquet",
        OUT / "signals.parquet",
    ]
    deps.extend(paths)
    d = (
        pd.read_parquet(paths[0])
        .merge(
            pd.read_parquet(paths[1], columns=["entity_id", "station_id"]),
            on="entity_id",
            validate="m:1",
        )
        .merge(
            pd.read_parquet(paths[2], columns=["record_id", "signature"]),
            on="record_id",
            validate="1:1",
        )
    )
    keys = ["admiralty", "station_id"]
    unique = d[d.admiralty.notna() & ~d.duplicated(keys, keep=False)]
    z = (
        t[t.usable]
        .merge(lights[lights.tower], on="id", validate="1:1")
        .merge(
            unique[
                keys
                + ["record_id", "signature", "remarks", "characteristic", "lat", "lon"]
            ],
            on=keys,
            suffixes=("", "_list"),
            validate="1:1",
        )
    )
    z["offset_m"] = np.linalg.norm(
        coords(z)
        - coords(z[["lat_list", "lon_list"]].set_axis(["lat", "lon"], axis=1)),
        axis=1,
    )
    rows = []
    for r in z[z.offset_m.lt(75)].itertuples():
        prog = json.loads(r.signature)
        if prog != compile_light(r.characteristic):
            raise ValueError("Stale light program")
        widths = [step[1] for step in prog.get("steps", [])]
        ref = compile_light(r.character)
        level = ref["code"] in ("FFL", "FLFL")
        expected = ["peak", "fixed"] * (len(r.intervals_ms) // 2) if level else []
        spans = [
            (
                float(q.findtext("StartBearing")),
                float(q.findtext("EndBearing")),
                q.findtext("Colour"),
            )
            for q in towers[r.id].iter("LightSector")
        ]
        err, rotated, reason = None, None, None
        try:
            arcs, flags = sectors(
                r.remarks if pd.notna(r.remarks) else "", r.characteristic
            )
            if "unparsed_bearing" in flags:
                raise ValueError("Unparsed bearing")
            edges, colors = angular_grid(720, arcs, r.characteristic)
            err = bearing_mismatch(edges, colors, spans)
            rotated = bearing_mismatch(edges, colors, spans, 0)
        except ValueError as exc:
            reason = str(exc)
        rows.append(
            dict(
                record_id=r.record_id,
                id=r.id,
                offset_m=r.offset_m,
                timing=prog.get("timing"),
                code_match=prog.get("code") == ref["code"],
                period_match=prog.get("period_ms") == sum(r.intervals_ms),
                widths_match=widths == r.intervals_ms,
                levels_match=prog.get("levels", []) == expected,
                directional=len(spans) > 1 or spans[0][:2] != (0, 360),
                different_deg=err,
                unrotated_deg=rotated,
                exclusion=reason,
            )
        )
    x = pd.DataFrame(rows)

    def tally(v):
        w = v.dropna(subset=["different_deg"])
        return dict(
            n=len(v),
            audited=len(w),
            exact=int(w.different_deg.lt(1e-7).sum()),
            exact_if_reversed=int(w.unrotated_deg.lt(1e-7).sum()),
            mismatched_degrees=float(w.different_deg.sum()),
            reversed_degrees=float(w.unrotated_deg.sum()),
        )

    return x, dict(
        stations=len(x),
        periods=int(x.period_match.sum()),
        codes=int(x.code_match.sum()),
        levels=int(x.levels_match.sum()),
        durations=int(x.widths_match.sum()),
        by_timing={
            k: dict(n=len(v), durations=int(v.widths_match.sum()))
            for k, v in x.groupby("timing")
        },
        sectors=tally(x),
        directional=tally(x[x.directional]),
    )


def audit():
    xsd, index, items = catalogue()
    src = OUT / "reviewed/global/stations.parquet"
    deps = [
        Path("pipeline/estonia.py"),
        Path("pipeline/signals.py"),
        Path("pipeline/optics/photometry.py"),
        XML,
        xsd,
        index,
        src,
    ]
    markers = list(ET.parse(XML).iter("Navimark"))
    towers = {r.findtext("EstNo"): r for r in markers if r.findtext("Type") == "10"}
    if set(items) != set(towers):
        raise ValueError("Tower cohort changed")
    published = []
    for no, key in items.items():
        path = BASE / (key + ".html")
        meta = path.with_name(path.name + ".meta.json")

        m = json.loads(meta.read_bytes())
        if m["url"] != NMA + "aton/" + key + "/" or sha(path) != m["sha256"]:
            raise ValueError("Stale page")
        deps.append(path)
        v = fields(path)
        if v["Märgi number"] != no or not v["Liik"].startswith("Tuletorn"):
            raise ValueError(no)
        adm = v["UK Admiralty List of Lights number"]
        r = towers[no]
        published.append(
            dict(
                id=no,
                url=m["url"],
                document_sha256=sha(path),
                name=v["Nimi"],
                initial_completion=year(v["Esmase märgi valmimise aasta"]),
                current_completion=year(v["Praeguse märgi valmimise aasta"]),
                admiralty=(
                    "C" + adm if re.fullmatch(r"\d{4}(?:\.\d+)?", adm) else None
                ),
                lat=float(r.findtext("Latitude")) / 6e7,
                lon=float(r.findtext("Longitude")) / 6e7,
            )
        )
    t = pd.DataFrame(published)
    s = pd.read_parquet(src)
    s = s[
        s.count_default
        & s.has_coordinates
        & ~s.code_conflict
        & s.country.eq("EE")
        & s.admiralty.notna()
    ]
    s = s[~s.admiralty.duplicated(keep=False)]
    t = t.merge(
        s[["admiralty", "station_id", "p571", "lat", "lon"]],
        on="admiralty",
        how="left",
        validate="m:1",
        suffixes=("", "_station"),
    )
    from .chronology import coords

    deps.append(Path("pipeline/chronology.py"))
    t["distance_m"] = np.linalg.norm(
        coords(t)
        - coords(t[["lat_station", "lon_station"]].set_axis(["lat", "lon"], axis=1)),
        axis=1,
    )
    t["usable"] = t.distance_m.lt(75) & ~t.admiralty.duplicated(keep=False)
    dates = t[t.usable & t.p571.notna() & t.current_completion.gt(t.initial_completion)]
    lights = []
    sectors = []
    for r in markers:
        if r.findtext("LightActive") != "1" or r.findtext("Status") != "0":
            continue
        key = r.findtext("EstNo")
        expr = r.findtext("LightDescr")
        char = r.findtext("LightChar")
        tower = r.findtext("Type") == "10"
        status, error = rhythm(char, expr)
        lights.append(
            dict(
                id=key,
                tower=tower,
                character=char,
                expression=expr,
                intervals_ms=durations(expr),
                status=status,
                max_error_ms=error,
            )
        )
        for j, sec in enumerate(r.iter("LightSector")):
            colour = sec.findtext("Colour")
            nominal = float(sec.findtext("NightVisibility"))
            cd = float(sec.findtext("NightIntensity"))
            observed = colour != "D" and all(
                math.isfinite(v) and v > 0 for v in (nominal, cd)
            )
            sectors.append(
                dict(
                    id=key,
                    tower=tower,
                    sector=j,
                    colour=colour,
                    listed_nm=nominal,
                    cd=cd if math.isfinite(cd) else None,
                    range_error_nm=luminous_nm(cd, 10) - nominal if observed else None,
                    relative_cd=cd / effective_cd(nominal) if observed else None,
                )
            )
    a, b = pd.DataFrame(lights), pd.DataFrame(sectors)

    def summary(a, b):
        x = b.range_error_nm.dropna()
        return dict(
            lights=len(a),
            programs=a.status.value_counts().to_dict(),
            median_max_ms=float(a.max_error_ms.median()),
            sectors=len(b),
            dark=int(b.colour.eq("D").sum()),
            comparable=len(x),
            median_abs_nm=float(x.abs().median()),
            p90_abs_nm=float(x.abs().quantile(0.9)),
            within_half_nm=int(x.abs().le(0.5).sum()),
            median_intensity_ratio=float(b.relative_cd.median()),
        )

    pairs, comparison = crosscheck(t, a, towers, deps)
    DEST.mkdir(parents=True, exist_ok=True)
    pairs.to_parquet(DEST / "pairs.parquet", index=False)
    for f, name in [(t, "pages"), (a, "rhythms"), (b, "sectors")]:
        f.to_parquet(DEST / (name + ".parquet"), index=False)
    report = dict(
        gate="aggregate_audit_only",
        source=NMA + "open_lighthouses/",
        schema=NMA + "xsd_file",
        initial_is_first_light=False,
        admission_changed=False,
        nga=comparison,
        markers=len(markers),
        towers=len(t),
        initial_known=int(t.initial_completion.notna().sum()),
        current_known=int(t.current_completion.notna().sum()),
        later_structure=int(t.current_completion.gt(t.initial_completion).sum()),
        matched=int(t.usable.sum()),
        p571_comparable=len(dates),
        p571_initial=int(dates.p571.eq(dates.initial_completion).sum()),
        p571_current=int(dates.p571.eq(dates.current_completion).sum()),
        subset="Status 0, LightActive 1",
        all_markers=summary(a, b),
        lighthouse_only=summary(a[a.tower], b[b.tower]),
        inputs={str(p): sha(p) for p in deps},
    )
    write(DEST / "report.json", report)
    print({k: v for k, v in report.items() if k != "inputs"})


if __name__ == "__main__":
    download()
    audit()
