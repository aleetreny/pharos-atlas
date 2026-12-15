"""Seamark-only supplement. ODbL decisions and generated geometry stay outside the core."""

import json
import re
import pandas as pd
from .sources import OUT, write, sha
from .lights import admiralty
from .optics.photometry import sectors, angular_grid

ROOT = OUT / "separate/odbl/views"
COLORS = {"white": "W", "red": "R", "green": "G", "yellow": "Y", "blue": "B"}


def number(v):
    if not re.fullmatch(r"(?:\d+(?:\.\d+)?)", str(v)):
        raise ValueError("non_decimal_or_missing")
    return float(v)


def attributes(tags):
    common = "seamark:light:"
    numbered = sorted(
        {m[1] for k in tags if (m := re.match(r"seamark:light:(\d+):", k))}, key=int
    )
    prefixes = [common + i + ":" for i in numbered] or [common]
    if numbered and any(
        common + k in tags
        for k in ("sector_start", "sector_end", "colour", "orientation", "character")
    ):
        raise ValueError("mixed_lights")
    arcs = []
    heights = set()
    ranges = {}
    for pre in prefixes:

        def get(field):
            return tags.get(pre + field, tags.get(common + field, ""))

        if (
            get("orientation")
            or get("category")
            or get("status")
            or get("visibility") not in ("", "obscured")
        ):
            raise ValueError("qualified_lamp")
        a, b = get("sector_start"), get("sector_end")
        covered = get("visibility") == "obscured"
        color = "obscured" if covered else COLORS.get(get("colour"))
        if not color:
            raise ValueError("ambiguous_colour")
        if a or b:
            left, right = number(a), number(b)
            if max(left, right) > 360 or left % 360 == right % 360:
                raise ValueError("invalid_sector")
            arcs.append(f"{color} {left}°-{right}°")
        elif numbered or covered:
            raise ValueError("no_explicit_sector")
        if covered:
            continue
        h, r = number(get("height")), number(get("range"))
        if not 0 < h <= 600 or not 0.1 <= r <= 60:
            raise ValueError("out_of_bounds")
        heights.add(h)
        if ranges.setdefault(color, r) != r:
            raise ValueError("variable_range")
    if len(heights) != 1:
        raise ValueError("ambiguous_height")
    text = ", ".join(arcs)
    chars = " ".join(sorted(ranges))
    parsed, flags = sectors(text, chars)
    _, colors = angular_grid(720, parsed, chars)
    if set(colors) - {""} != set(ranges) or len(parsed) != len(arcs):
        raise ValueError("sector_conflict")
    return dict(
        remarks=text,
        characteristic=chars,
        range_raw=" ".join(f"{c} {r}" for c, r in sorted(ranges.items())),
        range_nm=max(ranges.values()),
        focal_m=heights.pop(),
        sectors="|".join(flags),
    )


def select():
    ROOT.mkdir(exist_ok=True, parents=True)
    source = OUT / "odbl/tower_links.parquet"
    a = pd.read_parquet(source)
    m = pd.read_parquet(OUT / "global/membership.parquet")
    excluded = set()
    for which in ("world", "potential"):
        t = pd.read_parquet(OUT / which / "optics.parquet")
        excluded.update(t[t.samples.notna()].station_id)
    linked = m.set_index("entity_id").station_id
    a["station_id"] = a.entity_id.map(linked)
    a = a[
        a.added_id.notna() | (a.station_id.notna() & ~a.station_id.isin(excluded))
    ].copy()
    a["scope"] = a.station_id.notna().map({True: "linked", False: "candidate"})
    a["station_id"] = a.station_id.fillna(a.added_id)
    a["light_id"] = "osm:" + a.osm_id
    a["ref"] = a.tags.map(
        lambda r: admiralty(json.loads(r).get("seamark:light:reference", ""))
    )
    ref = set(
        pd.read_parquet(
            OUT / "global/lights.parquet", columns=["admiralty"]
        ).admiralty.dropna()
    )
    a["ref_conflict"] = a.ref.notna() & (
        a.ref.duplicated(keep=False) | (a.scope.eq("candidate") & a.ref.isin(ref))
    )
    a["multiple"] = a.station_id.duplicated(keep=False)
    results = []
    for r in a.itertuples():
        tags = json.loads(r.tags)
        try:
            if r.ref_conflict or r.multiple:
                raise ValueError("identity_review")
            if not r.tower or not -84 <= r.lat <= 84 or not -180 <= r.lon <= 180:
                raise ValueError("site_review")
            if any(
                k in tags
                for k in (
                    "fixme",
                    "FIXME",
                    "abandoned",
                    "disused",
                    "demolished",
                    "ruins",
                    "historic:ruins",
                )
            ):
                raise ValueError("status_review")
            if pd.notna(r.kind) and r.kind not in (
                "light_major",
                "landmark",
                "light_minor",
                "light",
            ):
                raise ValueError("other_aid")
            payload = attributes(tags)
            if (
                r.scope == "candidate"
                and r.kind != "light_major"
                and (r.kind == "light_minor" or payload["range_nm"] < 10)
            ):
                raise ValueError("minor_or_ambiguous")
            results.append(dict(reason="eligible", **payload))
        except ValueError as exc:
            results.append(dict(reason=str(exc)))
    sel = a[
        [
            "light_id",
            "station_id",
            "osm_id",
            "scope",
            "kind",
            "name",
            "lat",
            "lon",
            "ref",
        ]
    ].join(pd.DataFrame(results, index=a.index))
    good = sel[sel.reason.eq("eligible")].copy()
    if good.station_id.duplicated().any() or good.light_id.duplicated().any():
        raise ValueError("Ambiguous keys")
    good = good.assign(y=good.lat // 1, x=good.lon // 1).sort_values(
        ["y", "x", "lat", "lon", "light_id"]
    )
    rows = good[
        "light_id lat lon focal_m range_nm range_raw characteristic remarks".split()
    ].to_dict("records")
    report = dict(
        attribution="© OpenStreetMap contributors",
        license="ODbL-1.0",
        url="https://www.openstreetmap.org/copyright",
        source_sha256=sha(source),
        considered=len(sel),
        status=sel.reason.value_counts().to_dict(),
        scope=good.scope.value_counts().to_dict(),
        sectors=good.sectors.value_counts().to_dict(),
    )
    print(report)
    sel.to_parquet(ROOT / "selection.parquet", index=False)
    write(ROOT / "requests.json", rows)
    write(ROOT / "source.json", report)
    return rows


if __name__ == "__main__":
    select()
