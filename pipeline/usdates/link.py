"""Conservative read-only linker from federal U.S. lighthouse mentions to stations.parquet."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

import pandas as pd

from .common import (
    MEMBERSHIP_PATH,
    PHAROS_GLOBAL_PATH,
    STATIONS_PATH,
    US_STATE_BBOX,
    representative_entity_map,
)

DIRECTION_TOKENS = {
    "north", "south", "east", "west", "northeast", "northwest", "southeast", "southwest",
    "front", "rear", "inner", "outer", "upper", "lower", "old", "new",
    "lightship", "lightvessel", "auxiliary", "middle",
}

STRIP_SUFFIX_RE = re.compile(
    r"\b(?:light[-\s]?house|light[-\s]?station|light|beacon|tower|station|range\s+lights?)\b",
    re.I,
)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def norm_core(name: str) -> str:
    s = name.lower().replace("’", "'").replace("‘", "'")
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"['\".,:/;&\-–—]", " ", s)
    s = re.sub(r"\bst\b", "saint", s)
    s = re.sub(r"\bft\b", "fort", s)
    s = re.sub(r"\bpt\b", "point", s)
    s = re.sub(r"\bis\b", "island", s)
    s = re.sub(r"\bhbr\b", "harbor", s)
    s = STRIP_SUFFIX_RE.sub(" ", s)
    s = re.sub(r"\bthe\b", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def norm_full(name: str) -> str:
    s = name.lower().replace("’", "'").replace("‘", "'")
    s = re.sub(r"['\".,:/;&\-–—]", " ", s)
    s = re.sub(r"\bst\b", "saint", s)
    s = re.sub(r"\bft\b", "fort", s)
    s = re.sub(r"\bpt\b", "point", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def dir_tokens(name: str) -> set[str]:
    return set(norm_full(name).split()) & DIRECTION_TOKENS


def in_bbox(lat: float | None, lon: float | None, state: str | None) -> bool:
    if not state or state not in US_STATE_BBOX:
        return True
    if lat is None or lon is None or math.isnan(lat) or math.isnan(lon):
        return False
    la0, la1, lo0, lo1 = US_STATE_BBOX[state]
    return la0 <= lat <= la1 and lo0 <= lon <= lo1


@dataclass
class StationIndex:
    stations: pd.DataFrame
    rep_map: dict[str, str]
    us_rows: list[dict[str, Any]]
    by_core: dict[str, list[dict[str, Any]]]
    by_station_id: dict[str, dict[str, Any]]


def load_station_index() -> StationIndex:
    stations = pd.read_parquet(STATIONS_PATH)
    membership = pd.read_parquet(MEMBERSHIP_PATH)
    pg = pd.read_parquet(PHAROS_GLOBAL_PATH, columns=["entity_id", "name", "lat", "lon", "country"])
    rep_map = representative_entity_map(membership)

    # Also gather alternate member names per station_id
    mem_pg = membership.merge(pg, on="entity_id", how="left")
    alt_names: dict[str, set[str]] = {}
    for sid, grp in mem_pg.groupby("station_id"):
        alt_names[str(sid)] = {str(x) for x in grp["name"].dropna().tolist() if str(x).strip()}

    us_mask = stations["country"].isin(["US", "PR", "VI", "GU", "AS", "MP", "UM"])
    # Also allow stations inside any US_STATE_BBOX even if country is missing/CA/border edge
    us_df = stations[us_mask].copy()

    us_rows = []
    by_core: dict[str, list[dict[str, Any]]] = {}
    by_station_id: dict[str, dict[str, Any]] = {}
    for _, r in us_df.iterrows():
        sid = str(r["station_id"])
        nm = str(r["name"]) if pd.notna(r["name"]) else ""
        names = alt_names.get(sid, set()) | ({nm} if nm else set())
        rec = {
            "station_id": sid,
            "entity_id": rep_map.get(sid, str(r["entity_id"])),
            "name": nm,
            "all_names": sorted(names),
            "lat": float(r["lat"]) if pd.notna(r["lat"]) else None,
            "lon": float(r["lon"]) if pd.notna(r["lon"]) else None,
            "country": str(r["country"]),
            "year_station_established": int(r["year_station_established"]) if pd.notna(r["year_station_established"]) else None,
            "year_first_lit": int(r["year_first_lit"]) if pd.notna(r["year_first_lit"]) else None,
            "year_tower_built": int(r["year_tower_built"]) if pd.notna(r["year_tower_built"]) else None,
            "year_fresnel_upgrade": int(r["year_fresnel_upgrade"]) if pd.notna(r["year_fresnel_upgrade"]) else None,
            "p571": int(r["p571"]) if pd.notna(r["p571"]) else None,
            "core_names": {norm_core(n) for n in names if norm_core(n)},
            "full_names": {norm_full(n) for n in names if norm_full(n)},
        }
        us_rows.append(rec)
        by_station_id[sid] = rec
        for c in rec["core_names"]:
            by_core.setdefault(c, []).append(rec)

    return StationIndex(stations=stations, rep_map=rep_map, us_rows=us_rows, by_core=by_core, by_station_id=by_station_id)


def search_station(
    idx: StationIndex,
    name: str,
    state: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
) -> list[dict[str, Any]]:
    """Return ranked candidate stations for manual audit or exact linking."""
    c_query = norm_core(name)
    d_query = dir_tokens(name)
    q_toks = set(c_query.split())
    scored = []
    seen = set()

    # Exact core hits first
    for rec in idx.by_core.get(c_query, []):
        if state and not in_bbox(rec["lat"], rec["lon"], state):
            continue
        dist = haversine_m(lat, lon, rec["lat"], rec["lon"]) if (lat is not None and lon is not None and rec["lat"] is not None) else None
        scored.append((0, dist or 0.0, rec, "exact_core_state"))
        seen.add(rec["station_id"])

    if not scored and q_toks:
        for rec in idx.us_rows:
            if rec["station_id"] in seen:
                continue
            if state and not in_bbox(rec["lat"], rec["lon"], state):
                continue
            best_j = 0.0
            for cn in rec["core_names"]:
                ct = set(cn.split())
                if not ct:
                    continue
                inter = len(q_toks & ct)
                if inter == 0:
                    continue
                j = inter / len(q_toks | ct)
                if q_toks.issubset(ct) or ct.issubset(q_toks):
                    j = max(j, 0.72)
                if j > best_j:
                    best_j = j
            if best_j >= 0.6:
                dist = haversine_m(lat, lon, rec["lat"], rec["lon"]) if (lat is not None and lon is not None and rec["lat"] is not None) else None
                # penalize directional mismatch
                d_rec = dir_tokens(rec["name"])
                pen = 0.25 if (d_query and d_rec and d_query != d_rec) else 0.0
                scored.append((1, -(best_j - pen), rec, f"token_overlap:{best_j:.2f}"))
                seen.add(rec["station_id"])

    scored.sort(key=lambda x: (x[0], x[1]))
    out = []
    for _, _, rec, basis in scored[:8]:
        dist = haversine_m(lat, lon, rec["lat"], rec["lon"]) if (lat is not None and lon is not None and rec["lat"] is not None) else None
        out.append({**rec, "match_basis": basis, "distance_m": round(dist, 1) if dist is not None else None})
    return out
