"""Audit vintage evidence and build a distinct 2026 tower layer from individual official lamps."""

import json
import pandas as pd
import geopandas as gpd
from .sources import OUT, RAW, sha, write
from .optics.photometry import sectors, angular_grid, default_colour
from .photometric_audit import BASE

ROOT = OUT / "hydro"
SHAPE = RAW / "vintages/fr_shom_balisage/extracted/BALISAGE/SHAPE"
S57 = {"1": "W", "3": "R", "4": "G", "5": "B", "6": "Y"}


def status(catalog):
    x = pd.read_parquet(BASE / "light_diffs_by_id.parquet")
    lights = pd.read_parquet(OUT / "global/lights.parquet")
    if set(x.light_id) != set(lights.light_id) or not x.light_id.is_unique:
        raise ValueError("Unstable light IDs")
    keys = ["perm_ref_source", "perm_ref_source_id"]
    select = x[
        ["light_id", "global_source"] + [k for k in x if k.startswith("perm_")]
    ].copy()
    # Do not inherit conclusions based on restricted data or national sources without an explicit licence.
    mask = select.perm_ref_source.eq("ar_shn")
    select.loc[
        mask,
        select.columns.str.startswith("perm_")
        & ~select.columns.isin(["perm_identity_confirmed", "perm_match_tier"]),
    ] = None
    select.loc[mask, "perm_match_tier"] = "no_match"
    select.loc[mask, "perm_identity_confirmed"] = False
    fields = ["source", "source_id", "status", "url", "license", "raw_sha256"]
    obs = pd.concat(
        [
            catalog[fields],
            pd.read_parquet(OUT / "national/stations.parquet", columns=fields),
        ]
    )
    obs = obs[obs.source.isin(select.perm_ref_source.dropna())].copy()
    obs.columns = keys + ["ref_status", "ref_url", "ref_license", "ref_sha256"]
    select = select.merge(obs, on=keys, how="left", validate="m:1")
    if select.loc[select.perm_identity_confirmed, "ref_sha256"].isna().any():
        raise ValueError("Missing trace")
    select["status_evidence"] = "unverified"
    confirmed = select.perm_identity_confirmed
    select.loc[confirmed, "status_evidence"] = "matched_source"
    select.loc[
        confirmed & select.ref_status.isin(["Operativ", "active"]), "status_evidence"
    ] = "listed_active"
    select.loc[
        confirmed & select.perm_match_tier.eq("corroborated_optical_signature"),
        "status_evidence",
    ] = "optical_match_only"
    select.loc[select.global_source.eq("uscg"), "status_evidence"] = "uscg_snapshot"
    select.loc[
        confirmed & select.ref_status.isin(["decommissioned", "extinguished"]),
        "status_evidence",
    ] = "possible_extinction"
    select["optical_mismatch"] = confirmed & (
        select.perm_focal_diff_m.abs().gt(2)
        | select.perm_range_diff_nm.abs().gt(2)
        | select.perm_char_agreement.isin(["rhythm_or_period_diff", "color_diff_only"])
    )
    select["present_day_claim_allowed"] = False
    select["suppress_current_display"] = (
        select.status_evidence.eq("possible_extinction") | select.optical_mismatch
    )
    select.to_parquet(OUT / "global/vintage.parquet", index=False, compression="zstd")
    return select


def check_lamps(items):
    heights = set()
    ranges = {}
    arcs = []
    for c, h, n, a, b in items:
        if c not in set(S57.values()):
            raise ValueError("colour")
        if not pd.notna(h) or not 0 < h <= 600:
            raise ValueError("height")
        if not pd.notna(n) or not 0 < n <= 60:
            raise ValueError("range")
        if ranges.setdefault(c, n) != n:
            raise ValueError("variable_range")
        heights.add(h)
        if pd.isna(a) and pd.isna(b) or a == 0 and b == 360:
            if len(items) > 1:
                raise ValueError("overlapping_lamps")
        elif pd.isna(a) or pd.isna(b) or a % 360 == b % 360:
            raise ValueError("invalid_arc")
        else:
            arcs.append(f"{c} {a}°-{b}°")
    if len(heights) != 1:
        raise ValueError("multiple_heights")
    text = ", ".join(arcs)
    chars = " ".join(sorted(ranges))
    parsed, flags = sectors(text, chars)
    _, colors = angular_grid(720, parsed, chars)
    if set(colors) - {""} != set(ranges) or len(parsed) != len(arcs):
        raise ValueError("colour_mismatch")
    return dict(
        characteristic=chars,
        remarks=text,
        range_raw=" ".join(f"{c} {n}" for c, n in sorted(ranges.items())),
        range_nm=max(ranges.values()),
        focal_m=heights.pop(),
        sectors="|".join(flags),
    )


def french(st, parent, lamps):
    r = parent.loc[st.source_id.removeprefix("SHOM_")]
    if "17" not in str(r.CATLMK).split(",") or "33" not in str(r.FUNCTN).split(","):
        raise ValueError("not_tower")
    ids = [x.strip() for x in r.lights.split(",")]
    if not set(ids) <= set(lamps.index):
        raise ValueError("missing_lamp")
    items = []
    for x in lamps.loc[ids].itertuples():
        if any(pd.notna(a) for a in [x.ORIENT, x.LITVIS, x.PERSTA, x.PEREND, x.EXCLIT]):
            raise ValueError("qualified_lamp")
        if pd.notna(x.CATLIT) and str(x.CATLIT) != "6":
            raise ValueError("special_category")
        if pd.notna(x.STATUS) and str(x.STATUS) != "1":
            raise ValueError("qualified_status")
        items.append((S57.get(str(x.COLOUR)), x.HEIGHT, x.VALNMR, x.SECTR1, x.SECTR2))
    return check_lamps(items)


def finnish(st, lamps):
    rows = lamps[lamps.source_id.eq(st.source_id)]
    if len(rows) != 1 or rows.iloc[0]["mode"] != "Yövalo":
        raise ValueError("not_single_night_lamp")
    x = rows.iloc[0]
    if pd.notna(st.sectors_json):
        arcs = [
            (sec["color"], sec["start"], sec["end"])
            for sec in json.loads(st.sectors_json)
        ]
    else:
        arcs = [(default_colour(str(st.light_characteristic)), None, None)]
    result = check_lamps([(c, x.height_m, x.published_nm, a, b) for c, a, b in arcs])
    result["shared_nominal_range"] = len(set(a[0] for a in arcs)) > 1
    return result


def select():
    ROOT.mkdir(exist_ok=True)
    cat = pd.read_parquet(BASE / "new_catalogs.parquet")
    v = status(cat)
    towers = cat[cat.station_type.eq("lighthouse")].copy()
    lamps = gpd.read_file(SHAPE / "LIGHTS.shp").set_index("inspireId")
    parents = gpd.read_file(SHAPE / "LNDMRK.shp").set_index("inspireId")
    if not lamps.index.is_unique or not parents.index.is_unique:
        raise ValueError("Ambiguous source identifiers")
    fi = pd.read_parquet(BASE / "fi_lamps.parquet")
    results = []
    for r in towers.itertuples():
        try:
            if r.status != "active":
                raise ValueError("review_status")
            if r.source == "fr_shom_balisage":
                result = french(r, parents, lamps)
            elif r.source == "fi_vayla":
                result = finnish(r, fi)
            else:
                raise ValueError("no_published_range")
            result["reason"] = "eligible"
        except ValueError as exc:
            result = {"reason": str(exc)}
        results.append(result)
    df = towers.reset_index(drop=True).join(pd.DataFrame(results))
    df["light_id"] = "hydro:" + df.source_id
    # A source record is its own key. Cross-catalogue links do not alter the station count.
    df["station_id"] = df.light_id
    df.to_parquet(ROOT / "selection.parquet", index=False, compression="zstd")
    a = df[df.reason.eq("eligible")].copy()
    a = a.assign(y=a.lat // 1, x=a.lon // 1).sort_values(
        ["y", "x", "lat", "lon", "light_id"]
    )
    if not a.light_id.is_unique:
        raise ValueError("Duplicated support")
    rows = a[
        "light_id lat lon focal_m range_nm range_raw characteristic remarks".split()
    ].to_dict("records")
    files = [
        BASE / "new_catalogs.parquet",
        BASE / "fi_lamps.parquet",
        BASE / "light_diffs_by_id.parquet",
    ]
    files += sorted(x for x in SHAPE.glob("*") if x.stem in {"LIGHTS", "LNDMRK"})
    report = dict(
        status=v.status_evidence.value_counts().to_dict(),
        suppressed=int(v.suppress_current_display.sum()),
        reasons=df.reason.value_counts().to_dict(),
        by_source=a.source.value_counts().to_dict(),
        sectors=a.sectors.value_counts().to_dict(),
        sha256={str(f): sha(f) for f in files},
    )
    write(ROOT / "requests.json", rows)
    write(ROOT / "source.json", report)
    print({k: t for k, t in report.items() if k != "sha256"})
    return rows


if __name__ == "__main__":
    select()
