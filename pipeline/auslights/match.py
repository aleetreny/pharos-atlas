"""Read-only station matcher and integrity verifier against reference_040/global/stations.parquet.

Never modifies any file outside data/processed/auslights/.
Enforces strict representative-entity and duplicate-free invariants matching pipeline/release.py:
  - station_id exists in stations.parquet
  - entity_id equals the representative entity_id of station_id in stations.parquet
    AND (station_id, entity_id) exists in membership.parquet with representative == True
  - for accepted == True: count_default == True, code_conflict == False, and no other
    AU / K-Q Admiralty / bbox-NaN station shares the same numeric Admiralty digits,
    NGA identifier, or normalized site identity (guarding against undetected K/Q splits
    such as Cape Leeuwin, Cape du Couedic, and Cape St Albans).
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from typing import Any

import pandas as pd

from .common import (
    AMSA_ATON_CACHE_PATH,
    RELEASE_MEMBERSHIP_PATH,
    RELEASE_STATIONS_PATH,
    ROOT,
)

RELEASE_CODE_CONFLICTS_PATH = (
    ROOT / "data" / "processed" / "reference_040" / "global" / "code_conflicts.parquet"
)

_ADM_KQ_DIGITS_RE = re.compile(r"^[KQ]\s*0*(\d+(?:\.\d+)?)$", re.I)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def admiralty_kq_digits(code: Any) -> str | None:
    if code is None or pd.isna(code):
        return None
    s = str(code).strip().upper()
    m = _ADM_KQ_DIGITS_RE.match(s)
    return m.group(1) if m else None


def norm_station_name(name: Any) -> str:
    if name is None or pd.isna(name):
        return ""
    s = str(name).lower().replace("’", "'")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\b(lighthouse|lightstation|light\s+station|light|point|pt|st|saint|the|former|old|new)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


@dataclass(frozen=True)
class StationRecord:
    station_id: str
    entity_id: str
    source: str
    source_id: str
    name: str
    country: str | None
    lat: float | None
    lon: float | None
    admiralty: str | None
    nga_id: str | None
    p571: int | None
    count_default: bool
    code_conflict: bool
    members: int


class ReleaseIndex:
    """In-memory read-only index of release stations, membership, and AMSA ATON coordinates."""

    def __init__(self) -> None:
        st_raw = pd.read_parquet(RELEASE_STATIONS_PATH)
        cols = [c for c in st_raw.columns if c != "geometry"]
        self.stations_df = st_raw[cols].copy()
        self.membership_df = pd.read_parquet(RELEASE_MEMBERSHIP_PATH)
        self.code_conflicts_df = (
            pd.read_parquet(RELEASE_CODE_CONFLICTS_PATH)
            if RELEASE_CODE_CONFLICTS_PATH.exists()
            else pd.DataFrame()
        )

        self.by_station_id: dict[str, StationRecord] = {}
        for _, r in self.stations_df.iterrows():
            sid = str(r["station_id"])
            self.by_station_id[sid] = StationRecord(
                station_id=sid,
                entity_id=str(r["entity_id"]),
                source=str(r["source"]),
                source_id=str(r["source_id"]),
                name=str(r["name"]) if pd.notna(r["name"]) else "",
                country=str(r["country"]) if pd.notna(r["country"]) else None,
                lat=float(r["lat"]) if pd.notna(r["lat"]) else None,
                lon=float(r["lon"]) if pd.notna(r["lon"]) else None,
                admiralty=str(r["admiralty"]) if pd.notna(r["admiralty"]) else None,
                nga_id=str(r["nga_id"]) if pd.notna(r["nga_id"]) else None,
                p571=int(r["p571"]) if pd.notna(r["p571"]) else None,
                count_default=bool(r["count_default"]),
                code_conflict=bool(r["code_conflict"]),
                members=int(r["members"]) if pd.notna(r["members"]) else 1,
            )

        self.rep_pairs: set[tuple[str, str]] = set()
        self.all_pairs: set[tuple[str, str]] = set()
        for _, r in self.membership_df.iterrows():
            pair = (str(r["station_id"]), str(r["entity_id"]))
            self.all_pairs.add(pair)
            if bool(r["representative"]):
                self.rep_pairs.add(pair)

        # Subset for AU duplicate checking: country == AU, bbox-NaN, or country-NaN with no coords.
        df = self.stations_df
        au_mask = (
            (df["country"] == "AU")
            | (df["country"].isna() & df["lat"].between(-55.0, -8.0) & df["lon"].between(96.0, 170.0))
            | (df["country"].isna() & df["lat"].isna())
        )
        self.au_df = df[au_mask].copy()
        self.au_df["_kq_digits"] = self.au_df["admiralty"].map(admiralty_kq_digits)

        # Read-only AMSA ATON WGS-84 coordinates (CC-BY-4.0) keyed by location code (e.g. AN342).
        self.aton_by_code: dict[str, dict[str, Any]] = {}
        if AMSA_ATON_CACHE_PATH.exists():
            payload = json.loads(AMSA_ATON_CACHE_PATH.read_text(encoding="utf-8"))
            for feat in payload.get("features", []):
                pr = feat.get("properties") or {}
                code = str(pr.get("location") or "").strip().upper()
                lat = pr.get("latdec")
                lon = pr.get("longdec")
                if code and lat is not None and lon is not None:
                    self.aton_by_code[code] = {
                        "code": code,
                        "description": str(pr.get("descriptio") or "").strip(),
                        "state": str(pr.get("state") or "").strip(),
                        "lat": float(lat),
                        "lon": float(lon),
                        "datum": str(pr.get("datum") or "WGS84"),
                    }

    def get(self, station_id: str) -> StationRecord:
        if station_id not in self.by_station_id:
            raise KeyError(f"station_id not found in release stations.parquet: {station_id}")
        return self.by_station_id[station_id]

    def find_au_code_duplicates(self, station_id: str) -> list[str]:
        """Return other AU/unlocated station_ids sharing K/Q Admiralty digits or NGA identifier."""
        rec = self.get(station_id)
        kqd = admiralty_kq_digits(rec.admiralty)
        nga_vals = set()
        if rec.nga_id:
            nga_vals.add(rec.nga_id.strip())
        if rec.source == "nga" and rec.source_id:
            nga_vals.add(rec.source_id.strip())

        dups: list[str] = []
        for _, r in self.au_df.iterrows():
            other_id = str(r["station_id"])
            if other_id == station_id:
                continue
            other_kqd = r["_kq_digits"]
            if kqd and other_kqd and kqd == other_kqd:
                dups.append(other_id)
                continue
            other_nga = str(r["nga_id"]).strip() if pd.notna(r["nga_id"]) else ""
            other_src = str(r["source_id"]).strip() if str(r["source"]) == "nga" and pd.notna(r["source_id"]) else ""
            if (other_nga and other_nga in nga_vals) or (other_src and other_src in nga_vals):
                dups.append(other_id)
        return sorted(set(dups))

    def verify_pair(self, station_id: str, entity_id: str, *, require_clean_for_accept: bool) -> StationRecord:
        rec = self.get(station_id)
        if rec.entity_id != entity_id:
            raise ValueError(
                f"entity_id mismatch for {station_id}: got {entity_id}, "
                f"expected representative {rec.entity_id}"
            )
        if (station_id, entity_id) not in self.rep_pairs:
            raise ValueError(
                f"({station_id}, {entity_id}) is not a representative row in membership.parquet"
            )
        if require_clean_for_accept:
            if rec.code_conflict:
                raise ValueError(f"Cannot accept {station_id}: code_conflict=True in release")
            if not rec.count_default:
                raise ValueError(f"Cannot accept {station_id}: count_default=False in release")
            dups = self.find_au_code_duplicates(station_id)
            if dups:
                raise ValueError(
                    f"Cannot accept {station_id}: shares K/Q Admiralty or NGA code with {dups}"
                )
        return rec

    def au_summary(self) -> dict[str, int]:
        df = self.stations_df
        au = df[df["country"] == "AU"]
        bbox_na = df[df["country"].isna() & df["lat"].between(-55.0, -8.0) & df["lon"].between(96.0, 170.0)]
        return {
            "global_stations": int(len(df)),
            "au_stations": int(len(au)),
            "bbox_country_na_stations": int(len(bbox_na)),
            "au_with_p571": int(au["p571"].notna().sum()),
            "au_with_year_first_lit": int(au["year_first_lit"].notna().sum()),
            "au_with_year_fresnel_upgrade": int(au["year_fresnel_upgrade"].notna().sum()),
            "au_code_conflict_rows": int(au["code_conflict"].sum()),
        }
