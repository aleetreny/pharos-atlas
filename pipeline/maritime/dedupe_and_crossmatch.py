"""Deduplication, UKHO/license isolation, and descriptive lighthouse cross-match.

Strictly descriptive spatial-temporal overlap with data/processed/global/stations.parquet
and data/processed/chronicles/entity_chronology_consensus.parquet — zero causal claims.
"""

from __future__ import annotations

import datetime as dt
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from rapidfuzz import fuzz
from scipy.spatial import cKDTree

from pipeline.maritime.download import dir_size_bytes, sha256_file
from pipeline.maritime.sources import (
    CHRONICLES_CONSENSUS_PATH,
    MAX_BUDGET_BYTES,
    PROCESSED_DIR,
    RAW_DIR,
    STATIONS_PATH,
)

EARTH_RADIUS_KM = 6371.0088


def latlon_to_xyz(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    lat_r = np.radians(lat)
    lon_r = np.radians(lon)
    c = np.cos(lat_r)
    return np.column_stack([c * np.cos(lon_r), c * np.sin(lon_r), np.sin(lat_r)])


def chord_to_km(chord: np.ndarray) -> np.ndarray:
    return 2.0 * EARTH_RADIUS_KM * np.arcsin(np.clip(chord / 2.0, 0.0, 1.0))


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


class DSU:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))
        self.basis: dict[tuple[int, int], str] = {}

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int, reason: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra < rb:
                self.parent[rb] = ra
            else:
                self.parent[ra] = rb
            self.basis[(min(a, b), max(a, b))] = reason


def detect_duplicates(df: pd.DataFrame) -> pd.DataFrame:
    """Within-source and cross-source conservative deduplication."""
    n = len(df)
    dsu = DSU(n)

    src_arr = df["source_id"].to_numpy()
    rec_arr = df["source_record_id"].astype(str).to_numpy()
    ref_arr = df["record_sources_raw"].fillna("").astype(str).to_numpy()
    vnorm_arr = df["vessel_name_norm"].to_numpy()
    yr_arr = df["loss_year"].to_numpy()
    date_arr = df["loss_date_raw"].fillna("").astype(str).to_numpy()
    loc_arr = df["location_desc"].fillna("").astype(str).str.lower().str.strip().to_numpy()
    ctry_arr = df["country_iso2"].fillna("").astype(str).to_numpy()
    lat_arr = df["lat"].to_numpy(dtype=float)
    lon_arr = df["lon"].to_numpy(dtype=float)
    ok_arr = df["has_valid_coords"].to_numpy(dtype=bool)

    # Pass 1: Explicit cross-ID links (INFOMAR nms_ref -> IE WIID Wreck No; NHLE ListEntry -> EMODnet; WAM-022 -> WAM-002; SHOM inspireid -> EMODnet source_id)
    key_index: dict[tuple[str, str], list[int]] = defaultdict(list)
    for i in range(n):
        sid = src_arr[i]
        rid = rec_arr[i].strip()
        if sid == "ie_nms_wiid" and rid.startswith("W"):
            key_index[("ie_wiid_no", rid)].append(i)
        elif sid == "ie_infomar" and ref_arr[i].startswith("W"):
            key_index[("ie_wiid_no", ref_arr[i].strip())].append(i)
        elif sid in ("gb_he_nhle_wrecks", "eu_emodnet_heritage") and rid.isdigit():
            key_index[("he_list_entry", rid)].append(i)
        elif sid in ("au_wa_museum", "au_wa_museum_wam002") and rid.isdigit():
            key_index[("wa_unique_n", rid)].append(i)
        elif sid in ("fr_shom_wrecks", "eu_emodnet_heritage") and rid.startswith("FR "):
            key_index[("shom_id", rid)].append(i)

    for (ktype, _), idxs in key_index.items():
        if len(idxs) > 1 and len(idxs) <= 10:
            base = idxs[0]
            for j in idxs[1:]:
                dsu.union(base, j, f"exact_id:{ktype}")

    # Pass 2: Same loss_year + spatial proximity (<= 15 km) + exact/fuzzy vessel_name_norm
    by_year_geo: dict[int, list[int]] = defaultdict(list)
    for i in range(n):
        if ok_arr[i] and pd.notna(yr_arr[i]) and pd.notna(vnorm_arr[i]):
            by_year_geo[int(yr_arr[i])].append(i)

    for yr, idxs in by_year_geo.items():
        if len(idxs) < 2:
            continue
        pts = latlon_to_xyz(lat_arr[idxs], lon_arr[idxs])
        tree = cKDTree(pts)
        # 15 km chord threshold
        r_chord = 2.0 * math.sin(15.0 / (2.0 * EARTH_RADIUS_KM))
        pairs = tree.query_pairs(r=r_chord)
        for p, q in pairs:
            i, j = idxs[p], idxs[q]
            ni, nj = str(vnorm_arr[i]), str(vnorm_arr[j])
            if ni == nj:
                dsu.union(i, j, "geo_15km_exact_name_year")
            elif len(ni) >= 4 and len(nj) >= 4 and fuzz.token_sort_ratio(ni, nj) >= 90:
                dsu.union(i, j, "geo_15km_fuzzy_name_year")

    # Pass 3: Cross-source close-position (<= 1.0 km) + exact vessel_name_norm (handles SHOM vs EMODnet, NHLE vs EMODnet, WAM-022 vs WAM-002 even if one lacks year)
    geo_named = [i for i in range(n) if ok_arr[i] and pd.notna(vnorm_arr[i]) and len(str(vnorm_arr[i])) >= 4]
    if len(geo_named) >= 2:
        pts = latlon_to_xyz(lat_arr[geo_named], lon_arr[geo_named])
        tree = cKDTree(pts)
        r_chord_1km = 2.0 * math.sin(1.0 / (2.0 * EARTH_RADIUS_KM))
        for p, q in tree.query_pairs(r=r_chord_1km):
            i, j = geo_named[p], geo_named[q]
            if str(vnorm_arr[i]) == str(vnorm_arr[j]):
                # Require compatible years if both present (<= 1 yr diff)
                yi = int(yr_arr[i]) if pd.notna(yr_arr[i]) else None
                yj = int(yr_arr[j]) if pd.notna(yr_arr[j]) else None
                if yi is not None and yj is not None and abs(yi - yj) > 1:
                    continue
                dsu.union(i, j, "geo_1km_exact_name")

    # Pass 4: Exact vessel_name_norm + exact loss_year + same country (catches located vs unlocated e.g. IE WIID vs EMODnet / NI Marine Losses, or within-source exact duplicates)
    by_ny_ctry: dict[tuple[str, int, str], list[int]] = defaultdict(list)
    for i in range(n):
        if pd.notna(vnorm_arr[i]) and pd.notna(yr_arr[i]) and ctry_arr[i]:
            v = str(vnorm_arr[i])
            if len(v) >= 4:
                by_ny_ctry[(v, int(yr_arr[i]), ctry_arr[i])].append(i)

    for (v, yr, ctry), idxs in by_ny_ctry.items():
        if len(idxs) < 2 or len(idxs) > 8:
            continue
        for a_idx in range(len(idxs)):
            for b_idx in range(a_idx + 1, len(idxs)):
                i, j = idxs[a_idx], idxs[b_idx]
                if ok_arr[i] and ok_arr[j]:
                    # Only merge if reasonably close (<= 30 km) so two distinct vessels sharing a common name on opposite coasts don't merge
                    if haversine_km(lat_arr[i], lon_arr[i], lat_arr[j], lon_arr[j]) <= 30.0:
                        dsu.union(i, j, "name_year_country_30km")
                else:
                    # One or both unlocated: require exact same source with same date_raw or cross-source IE/GB overlap
                    if src_arr[i] != src_arr[j]:
                        dsu.union(i, j, "cross_source_name_year_country")
                    elif date_arr[i] and date_arr[i] == date_arr[j] and loc_arr[i] == loc_arr[j]:
                        dsu.union(i, j, "within_source_exact_dup")

    # Pass 5: Cross-source exact coordinate mirror (<= 0.15 km) for SHOM <-> EMODnet SHOM (including unnamed wrecks!)
    shom_em_idx = [
        i for i in range(n)
        if ok_arr[i] and src_arr[i] in ("fr_shom_wrecks", "eu_emodnet_heritage")
    ]
    if len(shom_em_idx) >= 2:
        pts = latlon_to_xyz(lat_arr[shom_em_idx], lon_arr[shom_em_idx])
        tree = cKDTree(pts)
        r_chord_150m = 2.0 * math.sin(0.15 / (2.0 * EARTH_RADIUS_KM))
        for p, q in tree.query_pairs(r=r_chord_150m):
            i, j = shom_em_idx[p], shom_em_idx[q]
            if src_arr[i] != src_arr[j]:
                # Require matching loss year if both known
                yi = int(yr_arr[i]) if pd.notna(yr_arr[i]) else None
                yj = int(yr_arr[j]) if pd.notna(yr_arr[j]) else None
                if yi is not None and yj is not None and abs(yi - yj) > 1:
                    continue
                dsu.union(i, j, "shom_emodnet_mirror_150m")

    # Assemble clusters
    clusters: dict[int, list[int]] = defaultdict(list)
    for i in range(n):
        clusters[dsu.find(i)].append(i)

    # Map edges back to clusters for readable match basis
    cluster_reasons: dict[int, set[str]] = defaultdict(set)
    for (a, b), reason in dsu.basis.items():
        cluster_reasons[dsu.find(a)].add(reason)

    # Canonical scoring (higher = better canonical representative)
    prec_rank = {"day": 4, "month": 3, "year": 2, "decade": 1, "century": 1, "period": 0, "unknown": 0}
    unc_rank = {
        "exact_surveyed_lt100m": 4,
        "moderate_100m_1km": 3,
        "approximate_gt1km": 2,
        "named_place_centroid": 1,
        "unknown": 1,
        "unlocated": 0,
    }
    primary_bonus = {
        "ie_nms_wiid": 3,
        "ie_infomar": 3,
        "ni_dfc_marine_losses": 3,
        "ni_dfc_known_wrecks": 3,
        "gb_scot_canmore": 3,
        "gb_wales_coflein": 3,
        "gb_he_nhle_wrecks": 3,
        "ca_ns_shipwrecks": 3,
        "us_noaa_mc_wrecks": 3,
        "us_mi_mupc": 3,
        "au_wa_museum": 3,
        "au_wa_museum_wam002": 2,
        "fr_shom_wrecks": 2,
        "nl_rce_mass": 2,
        "eu_emodnet_heritage": 1,
        "au_vic_vhd": 1,
    }

    def richness_score(i: int) -> tuple:
        row = df.iloc[i]
        return (
            0 if row["is_ukho_derived"] else 1,
            1 if row["license_class"] == "open_permissive" else 0,
            1 if row["has_valid_coords"] else 0,
            prec_rank.get(str(row["loss_date_precision"]), 0),
            primary_bonus.get(str(row["source_id"]), 0),
            unc_rank.get(str(row["position_uncertainty_class"]), 0),
            1 if row["cause_harmonized"] not in ("unknown", "other_or_unspecified", None) else 0,
            len(str(row["description_snippet"] or "")),
            -i,
        )

    cluster_id_arr = np.empty(n, dtype=object)
    cluster_size_arr = np.ones(n, dtype=int)
    is_canon_arr = np.ones(n, dtype=bool)
    is_cross_dup_arr = np.zeros(n, dtype=bool)
    is_within_dup_arr = np.zeros(n, dtype=bool)
    dup_basis_arr = np.full(n, None, dtype=object)

    cid_counter = 0
    for root, members in sorted(clusters.items()):
        cid_counter += 1
        cid_str = f"MC{cid_counter:06d}"
        m_len = len(members)
        if m_len == 1:
            idx = members[0]
            cluster_id_arr[idx] = cid_str
            continue
        sources_in = {src_arr[m] for m in members}
        is_cross = len(sources_in) > 1
        is_within = len(members) > len(sources_in)
        basis_str = "; ".join(sorted(cluster_reasons.get(root, set()))) or None
        best = max(members, key=richness_score)
        for m in members:
            cluster_id_arr[m] = cid_str
            cluster_size_arr[m] = m_len
            is_canon_arr[m] = m == best
            is_cross_dup_arr[m] = is_cross
            is_within_dup_arr[m] = is_within
            dup_basis_arr[m] = basis_str

    out = df.copy()
    out["duplicate_cluster_id"] = cluster_id_arr
    out["cluster_size"] = cluster_size_arr
    out["is_canonical_in_cluster"] = is_canon_arr
    out["is_cross_source_dup"] = is_cross_dup_arr
    out["is_within_source_dup"] = is_within_dup_arr
    out["duplicate_match_basis"] = dup_basis_arr
    return out


def crossmatch_lighthouses(df: pd.DataFrame) -> pd.DataFrame:
    """Purely descriptive distance & temporal-overlap cross-match with stations & chronicles."""
    out = df.copy()
    n = len(out)

    # Initialize columns
    out["nearest_station_id"] = None
    out["nearest_station_name"] = None
    out["nearest_station_country"] = None
    out["nearest_station_km"] = np.nan
    out["nearest_station_range_nm"] = np.nan
    out["nearest_station_p571"] = pd.Series([pd.NA] * n, dtype="Int64")
    out["within_15km_station"] = False
    out["within_30km_station"] = False
    out["within_50km_station"] = False
    out["within_station_nominal_range"] = pd.Series([pd.NA] * n, dtype="boolean")

    out["nearest_chronicle_entity_id"] = None
    out["nearest_chronicle_name"] = None
    out["nearest_chronicle_km"] = np.nan
    out["chronicle_year_first_lit"] = pd.Series([pd.NA] * n, dtype="Int64")
    out["chronicle_year_fresnel_upgrade"] = pd.Series([pd.NA] * n, dtype="Int64")
    out["chronicle_pure_fresnel_candidate"] = pd.Series([pd.NA] * n, dtype="boolean")
    out["years_rel_chronicle_first_lit"] = pd.Series([pd.NA] * n, dtype="Int64")
    out["rel_first_lit_bucket"] = None
    out["years_rel_chronicle_fresnel"] = pd.Series([pd.NA] * n, dtype="Int64")

    valid_mask = out["has_valid_coords"].to_numpy(dtype=bool)
    if not valid_mask.any():
        return out
    q_xyz = latlon_to_xyz(
        out.loc[valid_mask, "lat"].to_numpy(dtype=float),
        out.loc[valid_mask, "lon"].to_numpy(dtype=float),
    )

    # 1. Cross-match against stations.parquet
    if STATIONS_PATH.exists():
        st = pd.read_parquet(STATIONS_PATH)
        st = st[st["lat"].notna() & st["lon"].notna()].reset_index(drop=True)
        st_xyz = latlon_to_xyz(st["lat"].to_numpy(dtype=float), st["lon"].to_numpy(dtype=float))
        st_tree = cKDTree(st_xyz)
        chords, nn = st_tree.query(q_xyz, k=1)
        dists_km = np.round(chord_to_km(chords), 3)

        out.loc[valid_mask, "nearest_station_id"] = st["station_id"].to_numpy()[nn]
        out.loc[valid_mask, "nearest_station_name"] = st["name"].to_numpy()[nn]
        out.loc[valid_mask, "nearest_station_country"] = st["country"].to_numpy()[nn]
        out.loc[valid_mask, "nearest_station_km"] = dists_km
        ranges = st["range_nm"].to_numpy(dtype=float)[nn]
        out.loc[valid_mask, "nearest_station_range_nm"] = ranges
        p571_vals = pd.to_numeric(st["p571"], errors="coerce").to_numpy()[nn]
        out.loc[valid_mask, "nearest_station_p571"] = pd.array(
            [int(v) if not np.isnan(v) else pd.NA for v in p571_vals], dtype="Int64"
        )
        out.loc[valid_mask, "within_15km_station"] = dists_km <= 15.0
        out.loc[valid_mask, "within_30km_station"] = dists_km <= 30.0
        out.loc[valid_mask, "within_50km_station"] = dists_km <= 50.0
        in_rng = [
            bool(d <= r * 1.852) if (not np.isnan(r) and r > 0) else pd.NA
            for d, r in zip(dists_km, ranges)
        ]
        out.loc[valid_mask, "within_station_nominal_range"] = pd.array(in_rng, dtype="boolean")

    # 2. Cross-match against entity_chronology_consensus.parquet (audited first_lit & Fresnel)
    if CHRONICLES_CONSENSUS_PATH.exists():
        ch = pd.read_parquet(CHRONICLES_CONSENSUS_PATH)
        ch = ch[ch["lat"].notna() & ch["lon"].notna()].reset_index(drop=True)
        ch_xyz = latlon_to_xyz(ch["lat"].to_numpy(dtype=float), ch["lon"].to_numpy(dtype=float))
        ch_tree = cKDTree(ch_xyz)
        chords_c, nn_c = ch_tree.query(q_xyz, k=1)
        dists_c = np.round(chord_to_km(chords_c), 3)

        out.loc[valid_mask, "nearest_chronicle_entity_id"] = ch["entity_id"].to_numpy()[nn_c]
        out.loc[valid_mask, "nearest_chronicle_name"] = ch["pharos_name"].to_numpy()[nn_c]
        out.loc[valid_mask, "nearest_chronicle_km"] = dists_c
        fl_vals = pd.to_numeric(ch["year_first_lit"], errors="coerce").to_numpy()[nn_c]
        fr_vals = pd.to_numeric(ch["year_fresnel_upgrade"], errors="coerce").to_numpy()[nn_c]
        pf_vals = ch["pure_fresnel_conversion_candidate"].to_numpy()[nn_c]

        out.loc[valid_mask, "chronicle_year_first_lit"] = pd.array(
            [int(v) if not np.isnan(v) else pd.NA for v in fl_vals], dtype="Int64"
        )
        out.loc[valid_mask, "chronicle_year_fresnel_upgrade"] = pd.array(
            [int(v) if not np.isnan(v) else pd.NA for v in fr_vals], dtype="Int64"
        )
        out.loc[valid_mask, "chronicle_pure_fresnel_candidate"] = pd.array(
            [bool(v) if pd.notna(v) else pd.NA for v in pf_vals], dtype="boolean"
        )

        # Compute descriptive relative year ONLY within 30 km of nearest audited chronicle lighthouse
        loss_yrs = out.loc[valid_mask, "loss_year"].to_numpy()
        rel_fl = []
        buckets = []
        rel_fr = []
        for d, ly, fl, fr in zip(dists_c, loss_yrs, fl_vals, fr_vals):
            if d <= 30.0 and pd.notna(ly) and not np.isnan(fl):
                diff = int(ly) - int(fl)
                rel_fl.append(diff)
                if diff < -20:
                    buckets.append("pre_gt20")
                elif diff <= -6:
                    buckets.append("pre_6_20")
                elif diff <= -1:
                    buckets.append("pre_1_5")
                elif diff == 0:
                    buckets.append("year_0")
                elif diff <= 5:
                    buckets.append("post_1_5")
                elif diff <= 20:
                    buckets.append("post_6_20")
                else:
                    buckets.append("post_gt20")
            else:
                rel_fl.append(pd.NA)
                buckets.append(None)

            if d <= 30.0 and pd.notna(ly) and not np.isnan(fr):
                rel_fr.append(int(ly) - int(fr))
            else:
                rel_fr.append(pd.NA)

        out.loc[valid_mask, "years_rel_chronicle_first_lit"] = pd.array(rel_fl, dtype="Int64")
        out.loc[valid_mask, "rel_first_lit_bucket"] = buckets
        out.loc[valid_mask, "years_rel_chronicle_fresnel"] = pd.array(rel_fr, dtype="Int64")

    return out


def build_summaries_and_exports(df: pd.DataFrame) -> dict[str, Any]:
    """Write isolated Parquet slices, summary CSVs, JSON metrics, and SHA-256 manifest."""
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    # Strict isolation masks
    ukho_mask = df["is_ukho_derived"].astype(bool)
    restr_mask = df["is_restricted_source"].astype(bool) | (df["license_class"] != "open_permissive")
    open_clean_mask = (~ukho_mask) & (~restr_mask)

    df_ukho = df[ukho_mask].copy()
    df_restr = df[restr_mask].copy()
    df_open = df[open_clean_mask].copy()

    # Re-verify canonical flags strictly WITHIN df_open so no open cluster loses its canonical row to an isolated UKHO/copyleft row!
    canon_open_uids: set[str] = set()
    prec_rank = {"day": 4, "month": 3, "year": 2, "decade": 1, "century": 1, "period": 0, "unknown": 0}
    for cid, grp in df_open.groupby("duplicate_cluster_id", sort=False):
        if len(grp) == 1:
            canon_open_uids.add(grp["record_uid"].iloc[0])
        else:
            best_idx = grp.assign(
                _c=grp["has_valid_coords"].astype(int),
                _p=grp["loss_date_precision"].map(lambda x: prec_rank.get(str(x), 0)),
                _ca=(~grp["cause_harmonized"].isin(["unknown", "other_or_unspecified"])).astype(int),
                _dl=grp["description_snippet"].fillna("").str.len(),
            ).sort_values(["_c", "_p", "_ca", "_dl"], ascending=False).index[0]
            canon_open_uids.add(df_open.loc[best_idx, "record_uid"])
    df_open["is_canonical_open_non_ukho"] = df_open["record_uid"].isin(canon_open_uids)

    df_19c_open = df_open[df_open["is_1800_1913"]].copy()

    # Write Parquet artifacts
    p_all = PROCESSED_DIR / "casualties_all_raw_harmonized.parquet"
    p_open = PROCESSED_DIR / "casualties_open_non_ukho.parquet"
    p_19c = PROCESSED_DIR / "casualties_19c_open_non_ukho.parquet"
    p_ukho = PROCESSED_DIR / "isolated_ukho_derived.parquet"
    p_restr = PROCESSED_DIR / "isolated_restricted_or_copyleft.parquet"

    df.to_parquet(p_all, index=False)
    df_open.to_parquet(p_open, index=False)
    df_19c_open.to_parquet(p_19c, index=False)
    df_ukho.to_parquet(p_ukho, index=False)
    df_restr.to_parquet(p_restr, index=False)

    # Per-source summary table
    src_rows = []
    for sid, g in df.groupby("source_id", sort=False):
        g_open = g[(~g["is_ukho_derived"]) & (~g["is_restricted_source"]) & (g["license_class"] == "open_permissive")]
        g_19 = g[g["is_1800_1913"]]
        g_19_geo = g_19[g_19["has_valid_coords"]]
        g_19_open_geo = g_open[g_open["is_1800_1913"] & g_open["has_valid_coords"]]
        src_rows.append(
            {
                "source_id": sid,
                "source_name": g["source_name"].iloc[0],
                "license_class": g["license_class"].iloc[0],
                "total_rows": int(len(g)),
                "valid_coords": int(g["has_valid_coords"].sum()),
                "dated_event_any_yr": int((g["date_type"] == "event_loss").sum()),
                "dated_1800_1913": int(len(g_19)),
                "dated_1800_1913_georef": int(len(g_19_geo)),
                "century_19c_only_georef": int(((g["loss_century_hint"] == 19) & (g["loss_year"].isna()) & g["has_valid_coords"]).sum()),
                "discovery_yr_present": int(g["discovery_year"].notna().sum()),
                "cause_known": int((~g["cause_harmonized"].isin(["unknown", "other_or_unspecified"])).sum()),
                "night_mentioned": int(g["is_night_mentioned"].sum()),
                "fog_mentioned": int(g["has_fog_mention"].sum()),
                "storm_gale_mentioned": int(g["has_storm_gale_mention"].sum()),
                "ukho_isolated": int(g["is_ukho_derived"].sum()),
                "copyleft_or_restricted_isolated": int((g["is_restricted_source"] | (g["license_class"] != "open_permissive")).sum()),
                "third_party_ref": int(g["has_third_party_aggregator_ref"].sum()),
                "open_non_ukho_rows": int(len(g_open)),
                "open_non_ukho_1800_1913_georef": int(len(g_19_open_geo)),
                "in_dup_cluster": int((g["cluster_size"] > 1).sum()),
                "cross_source_dup": int(g["is_cross_source_dup"].sum()),
            }
        )
    src_df = pd.DataFrame(src_rows)
    src_df.to_csv(PROCESSED_DIR / "source_summary.csv", index=False)

    # Cross-match descriptive table (open non-UKHO georeferenced 1800-1913 canonical)
    open_19c_geo_canon = df_19c_open[df_19c_open["has_valid_coords"] & df_19c_open["is_canonical_open_non_ukho"]]
    cm_rows = []
    for sid, g in open_19c_geo_canon.groupby("source_id", sort=False):
        near_ch30 = g[g["nearest_chronicle_km"] <= 30.0]
        with_rel = near_ch30[near_ch30["years_rel_chronicle_first_lit"].notna()]
        cm_rows.append(
            {
                "source_id": sid,
                "n_19c_open_georef_canon": int(len(g)),
                "median_station_km": round(float(g["nearest_station_km"].median()), 2) if len(g) else None,
                "within_15km_station": int(g["within_15km_station"].sum()),
                "within_30km_station": int(g["within_30km_station"].sum()),
                "within_50km_station": int(g["within_50km_station"].sum()),
                "within_nominal_range_known": int(g["within_station_nominal_range"].fillna(False).sum()),
                "within_30km_audited_chronicle": int(len(near_ch30)),
                "chronicle_pre_first_lit": int((with_rel["years_rel_chronicle_first_lit"] < 0).sum()),
                "chronicle_post_first_lit": int((with_rel["years_rel_chronicle_first_lit"] > 0).sum()),
                "chronicle_fresnel_overlap_30km": int(near_ch30["years_rel_chronicle_fresnel"].notna().sum()),
            }
        )
    cm_df = pd.DataFrame(cm_rows)
    cm_df.to_csv(PROCESSED_DIR / "crossmatch_by_source.csv", index=False)

    # Aggregate metrics JSON
    open_geo = df_open[df_open["has_valid_coords"]]
    open_19c_geo = df_19c_open[df_19c_open["has_valid_coords"]]
    open_19c_canon = df_19c_open[df_19c_open["is_canonical_open_non_ukho"]]
    open_19c_geo_c = open_19c_geo[open_19c_geo["is_canonical_open_non_ukho"]]

    # Decade distribution for 1800-1913 open non-UKHO canonical (all vs georeferenced)
    dec_all = (open_19c_canon["loss_year"].astype(int) // 10 * 10).value_counts().sort_index().to_dict()
    dec_geo = (open_19c_geo_c["loss_year"].astype(int) // 10 * 10).value_counts().sort_index().to_dict()

    # Country distribution for 1800-1913 open non-UKHO canonical georef
    ctry_19c_geo = open_19c_geo_c["country_iso2"].fillna("UNK").value_counts().to_dict()
    ctry_19c_all = open_19c_canon["country_iso2"].fillna("UNK").value_counts().to_dict()

    # Cause & uncertainty distributions (1800-1913 open non-UKHO canonical georef)
    cause_19c_geo = open_19c_geo_c["cause_harmonized"].value_counts().to_dict()
    unc_19c_geo = open_19c_geo_c["position_uncertainty_class"].value_counts().to_dict()
    prec_19c_geo = open_19c_geo_c["loss_date_precision"].value_counts().to_dict()

    # Chronicle relative-year buckets (purely descriptive!)
    bucket_order = ["pre_gt20", "pre_6_20", "pre_1_5", "year_0", "post_1_5", "post_6_20", "post_gt20"]
    rel_buckets = {
        b: int((open_19c_geo_c["rel_first_lit_bucket"] == b).sum()) for b in bucket_order
    }
    rel_buckets_15km = {
        b: int(((open_19c_geo_c["rel_first_lit_bucket"] == b) & (open_19c_geo_c["nearest_chronicle_km"] <= 15.0)).sum())
        for b in bucket_order
    }
    fresnel_30km = open_19c_geo_c[
        (open_19c_geo_c["nearest_chronicle_km"] <= 30.0) & open_19c_geo_c["years_rel_chronicle_fresnel"].notna()
    ]
    fresnel_summary = {
        "n_records_within_30km_fresnel_station": int(len(fresnel_30km)),
        "pre_fresnel": int((fresnel_30km["years_rel_chronicle_fresnel"] < 0).sum()),
        "post_fresnel": int((fresnel_30km["years_rel_chronicle_fresnel"] > 0).sum()),
        "n_pure_fresnel_stations_hit": int(
            fresnel_30km.loc[fresnel_30km["chronicle_pure_fresnel_candidate"] == True, "nearest_chronicle_entity_id"].nunique()
        ),
    }

    # Deduplication diagnostics
    dup_basis_counts = Counter(df.loc[df["cluster_size"] > 1, "duplicate_match_basis"].dropna())
    cross_pairs_sources = Counter(
        tuple(sorted(g["source_id"].unique()))
        for _, g in df[df["is_cross_source_dup"]].groupby("duplicate_cluster_id")
    )

    metrics: dict[str, Any] = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "totals_all_harmonized": {
            "rows": int(len(df)),
            "unique_clusters": int(df["duplicate_cluster_id"].nunique()),
            "valid_coords": int(df["has_valid_coords"].sum()),
            "dated_event_loss": int((df["date_type"] == "event_loss").sum()),
            "dated_1800_1913": int(df["is_1800_1913"].sum()),
            "dated_1800_1913_georef": int((df["is_1800_1913"] & df["has_valid_coords"]).sum()),
            "century_19c_only_georef": int(((df["loss_century_hint"] == 19) & df["loss_year"].isna() & df["has_valid_coords"]).sum()),
            "discovery_year_present": int(df["discovery_year"].notna().sum()),
            "discovery_only_no_event_year": int((df["date_type"] == "discovery_or_survey_only").sum()),
        },
        "isolation": {
            "ukho_isolated_rows": int(len(df_ukho)),
            "ukho_isolated_by_source": df_ukho["source_id"].value_counts().to_dict(),
            "restricted_or_copyleft_isolated_rows": int(len(df_restr)),
            "restricted_or_copyleft_by_source": df_restr["source_id"].value_counts().to_dict(),
            "both_ukho_and_restricted": int((ukho_mask & restr_mask).sum()),
            "open_permissive_non_ukho_rows": int(len(df_open)),
            "open_permissive_non_ukho_canonical": int(df_open["is_canonical_open_non_ukho"].sum()),
            "open_permissive_non_ukho_georef": int(len(open_geo)),
            "open_permissive_non_ukho_1800_1913_all": int(len(df_19c_open)),
            "open_permissive_non_ukho_1800_1913_canonical": int(len(open_19c_canon)),
            "open_permissive_non_ukho_1800_1913_georef_all": int(len(open_19c_geo)),
            "open_permissive_non_ukho_1800_1913_georef_canonical": int(len(open_19c_geo_c)),
            "open_permissive_non_ukho_1800_1913_unlocated_canonical": int((~open_19c_canon["has_valid_coords"]).sum()),
            "open_permissive_non_ukho_19c_century_only_georef": int(
                ((df_open["loss_century_hint"] == 19) & df_open["loss_year"].isna() & df_open["has_valid_coords"]).sum()
            ),
            "third_party_aggregator_flagged_in_open_19c_georef": int(open_19c_geo_c["has_third_party_aggregator_ref"].sum()),
        },
        "deduplication": {
            "all_rows_in_multi_clusters": int((df["cluster_size"] > 1).sum()),
            "all_duplicate_redundant_rows": int((~df["is_canonical_in_cluster"]).sum()),
            "all_cross_source_dup_rows": int(df["is_cross_source_dup"].sum()),
            "all_within_source_dup_rows": int(df["is_within_source_dup"].sum()),
            "open_19c_georef_redundant_rows": int(len(open_19c_geo) - len(open_19c_geo_c)),
            "match_basis_counts": dict(dup_basis_counts.most_common(20)),
            "cross_source_cluster_source_sets": {" + ".join(k): v for k, v in cross_pairs_sources.most_common(15)},
        },
        "open_19c_distributions": {
            "decade_all_canon": {str(k): int(v) for k, v in dec_all.items()},
            "decade_georef_canon": {str(k): int(v) for k, v in dec_geo.items()},
            "country_georef_canon": {str(k): int(v) for k, v in ctry_19c_geo.items()},
            "country_all_canon": {str(k): int(v) for k, v in ctry_19c_all.items()},
            "cause_georef_canon": {str(k): int(v) for k, v in cause_19c_geo.items()},
            "uncertainty_georef_canon": {str(k): int(v) for k, v in unc_19c_geo.items()},
            "date_precision_georef_canon": {str(k): int(v) for k, v in prec_19c_geo.items()},
            "env_signals_open_19c_georef_canon": {
                "night_mentioned": int(open_19c_geo_c["is_night_mentioned"].sum()),
                "day_mentioned": int(open_19c_geo_c["is_day_mentioned"].sum()),
                "fog_mentioned": int(open_19c_geo_c["has_fog_mention"].sum()),
                "storm_gale_mentioned": int(open_19c_geo_c["has_storm_gale_mention"].sum()),
                "time_of_day_raw_present": int(open_19c_geo_c["time_of_day_raw"].notna().sum()),
            },
            "env_signals_open_19c_all_canon": {
                "night_mentioned": int(open_19c_canon["is_night_mentioned"].sum()),
                "day_mentioned": int(open_19c_canon["is_day_mentioned"].sum()),
                "fog_mentioned": int(open_19c_canon["has_fog_mention"].sum()),
                "storm_gale_mentioned": int(open_19c_canon["has_storm_gale_mention"].sum()),
            },
        },
        "descriptive_lighthouse_crossmatch_open_19c_georef_canon": {
            "disclaimer": "Strictly descriptive proximity and temporal-overlap audit; zero causal claims.",
            "n_records": int(len(open_19c_geo_c)),
            "median_nearest_station_km": round(float(open_19c_geo_c["nearest_station_km"].median()), 2) if len(open_19c_geo_c) else None,
            "p25_nearest_station_km": round(float(open_19c_geo_c["nearest_station_km"].quantile(0.25)), 2) if len(open_19c_geo_c) else None,
            "p75_nearest_station_km": round(float(open_19c_geo_c["nearest_station_km"].quantile(0.75)), 2) if len(open_19c_geo_c) else None,
            "within_15km_station": int(open_19c_geo_c["within_15km_station"].sum()),
            "within_30km_station": int(open_19c_geo_c["within_30km_station"].sum()),
            "within_50km_station": int(open_19c_geo_c["within_50km_station"].sum()),
            "within_nominal_range_where_range_known": int(open_19c_geo_c["within_station_nominal_range"].fillna(False).sum()),
            "n_with_station_range_known": int(open_19c_geo_c["within_station_nominal_range"].notna().sum()),
            "unique_stations_hit_within_30km": int(
                open_19c_geo_c.loc[open_19c_geo_c["within_30km_station"], "nearest_station_id"].nunique()
            ),
            "within_30km_audited_chronicle": int((open_19c_geo_c["nearest_chronicle_km"] <= 30.0).sum()),
            "within_15km_audited_chronicle": int((open_19c_geo_c["nearest_chronicle_km"] <= 15.0).sum()),
            "unique_chronicle_stations_hit_30km": int(
                open_19c_geo_c.loc[open_19c_geo_c["nearest_chronicle_km"] <= 30.0, "nearest_chronicle_entity_id"].nunique()
            ),
            "rel_first_lit_buckets_30km": rel_buckets,
            "rel_first_lit_buckets_15km": rel_buckets_15km,
            "fresnel_overlap_30km": fresnel_summary,
        },
    }

    (PROCESSED_DIR / "maritime_metrics.json").write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # Final SHA-256 + disk-budget manifest across raw + processed
    raw_bytes = dir_size_bytes(RAW_DIR)
    proc_files = sorted(p for p in PROCESSED_DIR.iterdir() if p.is_file() and p.name != "artifacts_manifest.json")
    proc_entries = [
        {
            "file": str(p.relative_to(PROCESSED_DIR.parents[2])),
            "bytes": p.stat().st_size,
            "sha256": sha256_file(p),
        }
        for p in proc_files
    ]
    proc_bytes = sum(e["bytes"] for e in proc_entries)
    total_bytes = raw_bytes + proc_bytes
    art_manifest = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "budget_hard_bytes": MAX_BUDGET_BYTES,
        "raw_bytes": raw_bytes,
        "processed_bytes": proc_bytes,
        "total_bytes": total_bytes,
        "total_mb": round(total_bytes / 1e6, 3),
        "budget_used_pct": round(100.0 * total_bytes / MAX_BUDGET_BYTES, 3),
        "within_budget": total_bytes <= MAX_BUDGET_BYTES,
        "processed_artifacts": proc_entries,
    }
    (PROCESSED_DIR / "artifacts_manifest.json").write_text(
        json.dumps(art_manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps(metrics["isolation"], indent=2))
    print(json.dumps(metrics["deduplication"], indent=2))
    print(json.dumps(metrics["descriptive_lighthouse_crossmatch_open_19c_georef_canon"], indent=2))
    print(f"Total disk (raw + processed): {total_bytes/1e6:.2f} MB ({art_manifest['budget_used_pct']}% of 2 GiB cap)")
    return metrics


def run_dedupe_and_crossmatch() -> dict[str, Any]:
    df = pd.read_parquet(PROCESSED_DIR / "casualties_all_raw_harmonized.parquet")
    df = detect_duplicates(df)
    df = crossmatch_lighthouses(df)
    return build_summaries_and_exports(df)


if __name__ == "__main__":
    run_dedupe_and_crossmatch()
