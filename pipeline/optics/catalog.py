"""Deterministic candidate selection, with a rejection ledger."""

import json
import re
from pathlib import Path

import pandas as pd

from .photometry import angular_grid, sectors

REQUIRED = [
    "source",
    "source_id",
    "name",
    "lat",
    "lon",
    "focal_m",
    "range_nm",
    "characteristic",
    "remarks",
]
# West, south, east, north. Coastal sampling boxes, not administrative borders.
BOXES = {
    "Cornwall": (-6.55, 49.80, -4.24, 50.92),
    "Bretagne": (-5.30, 47.28, -1.90, 48.98),
    "Galicia": (-9.45, 41.89, -7.05, 43.89),
}


def recover_heights(df, path):
    """Optionally repair a literal 'null' prefix using original NGA row numbers."""
    raw = json.loads(path.read_bytes())["ngalol"]
    for row in df[df.source.eq("nga") & df.focal_m.isna()].itertuples():
        src = raw[int(row.row_number)]
        source_id = src["volumeNumber"][-3:] + "-" + src["featureNumber"].split("\n")[0].strip()
        if source_id != row.source_id or row.record_id != f"nga:{int(row.row_number)}":
            raise ValueError("NGA source row mismatch")
        pair = re.fullmatch(r"null\s+(\d+)\s+(\d+)", src["heightFeetMeters"] or "")
        if pair and abs(float(pair[1]) * 0.3048 - float(pair[2])) <= 0.55:
            df.at[row.Index, "focal_m"] = float(pair[2])
            df.at[row.Index, "height_recovered"] = True


def select(path: Path, pilot=True, min_nm=8.0, marlin=None, terrain=None):
    df = pd.read_parquet(path).reset_index(drop=True)
    missing = set(REQUIRED) - set(df)
    if missing:
        raise ValueError(f"Missing columns: {sorted(missing)}")
    for column in [
        "source",
        "source_id",
        "name",
        "characteristic",
        "remarks",
        "structure",
        "range_raw",
        "removal",
    ]:
        if column in df:
            df[column] = df[column].astype("string")
    for column in ["lat", "lon", "focal_m", "range_nm"]:
        df[column] = pd.to_numeric(df[column], errors="coerce")
    df["area"] = "global"
    if pilot:
        df["area"] = ""
        for region, (w, s, e, n) in BOXES.items():
            df.loc[df.lat.between(s, n) & df.lon.between(w, e), "area"] = region
        df = df[df.area != ""].copy()
    df["height_recovered"] = False
    if marlin:
        recover_heights(df, marlin)
    df["reason"] = ""
    df["light_id"] = df.source.astype(str) + ":" + df.source_id.astype(str)

    def reject(mask, reason):
        df.loc[(df.reason == "") & mask.fillna(True), "reason"] = reason

    reject(~df.source.str.lower().isin(["nga", "uscg"]), "outside_source_scope")
    reject(~df.lon.between(-180, 180) | ~df.lat.between(-85, 85), "coordinates_or_polar")
    reject(~df.focal_m.between(0.1, 600), "missing_or_suspect_focal_m")
    reject(~df.range_nm.between(0.1, 60), "missing_or_suspect_range_nm")
    reject(df.range_nm < min_nm, "short_range")
    for key in ["name", "characteristic", "source_id"]:
        reject(df[key].fillna("").str.strip().eq(""), "missing_" + key)
    if "removal" in df:
        reject(df.removal.fillna("").str.upper() == "Y", "removed")
    reject(
        df.name.str.contains(
            r"\b(?:buoy|racon|lightfloat|lightship|lightvessel|aviation|aero|platform|radio|"
            r"rear|front|range|auxiliary|leading|pier|jetty|jetee|breakwater|mole|fishing)\b",
            flags=re.IGNORECASE,
            na=False,
        ),
        "non_coastal_or_directional",
    )
    if "structure" in df:
        reject(
            df.structure.fillna("").str.contains(r"\b(?:buoy|float|lightship)\b", case=False, na=False),
            "floating_structure",
        )
    if "char_no" in df:
        reject(df.char_no.fillna(1) != 1, "secondary_characteristic")
    df["remarks"] = df.remarks.fillna("")
    for idx, row in df[df.reason == ""].iterrows():
        try:
            arcs, flags = sectors(row.remarks, row.characteristic)
            _, colours = angular_grid(72, arcs, row.characteristic)
            if not colours.any() or ("assume_360" in flags and "?" in colours):
                raise ValueError("Unresolved colour or sector")
        except ValueError as exc:
            df.at[idx, "reason"] = str(exc)
    # Prefer the row with more explicitly labelled ranges among exact ties.
    df["labels"] = df["range_raw"].fillna("").str.count(r"[WRGYB]\.\s*\d") if "range_raw" in df else 0
    df = df.sort_values(
        ["range_nm", "focal_m", "light_id", "labels"],
        ascending=[False, False, True, False],
        kind="stable",
    ).drop(columns="labels")
    for keys in [["light_id"], ["lat", "lon"]]:
        dup = df[df.reason == ""].duplicated(keys)
        df.loc[dup.index[dup], "reason"] = "duplicate"
    df["screen_dsm_m"] = float("nan")
    if pilot and terrain is not None:
        for row in df[df.reason == ""].sort_values(["lon", "lat"]).itertuples():
            z = terrain.sample(row.lon, row.lat)
            df.at[row.Index, "screen_dsm_m"] = z
            if not z < row.focal_m:
                df.at[row.Index, "reason"] = "unverified_source_clearance"
    if pilot:
        # Keep Cornwall represented despite fewer ocean-facing, long-range lights.
        eligible = df[df.reason == ""]
        groups = eligible.groupby("area", sort=True)
        rank = groups.cumcount()
        chosen = (
            eligible.assign(rank=rank)
            .sort_values(["rank", "range_nm", "light_id"], ascending=[True, False, True])
            .head(100)
        )
        df.loc[(df.reason == "") & ~df.index.isin(chosen.index), "reason"] = "after_quota"
    chosen = df[df.reason == ""].copy()
    chosen["y"] = chosen.lat // 1
    chosen["x"] = chosen.lon // 1
    chosen = chosen.sort_values(["y", "x", "lat", "lon", "light_id"]).drop(columns=["y", "x"])
    fields = ["light_id", "area", "name", "height_recovered", "focal_m", "screen_dsm_m", "reason"]
    ledger = df[fields + (["record_id"] if "record_id" in df else [])].copy()
    ledger.loc[ledger.reason == "", "reason"] = "eligible"
    return chosen, ledger
