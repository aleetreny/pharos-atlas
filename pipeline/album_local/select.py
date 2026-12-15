"""Build the deterministic, exhaustive queue of unreviewed, unvetoed 0.5.6 triage thumbnails."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from .common import (
    COMMONS_P18,
    COMMONS_P373,
    COMMONS_RAW,
    LOCAL_OUT,
    PHOTO_EXTRA_DIR,
    PKG,
    ROOT,
    SIGLIP_LABELS,
    THUMBS,
    VALIDATION,
    VALIDATION_FILES_USED,
    all_vetoed_thumb_sha256s,
    geodesic_m,
    inspect_image_file,
    license_ok,
    license_ok_series,
    load_atlas_extra_exclusions,
    load_cached_commons_coordinates,
    load_frozen_exclusions,
    load_prior_vetoes,
    load_recovery_057_sha1s,
    load_release_tables,
    load_thumb_meta,
    load_wikidata_categories,
    recovery_presence,
    sha256_file,
    verify_release_anchors,
    web_credit_ok_row,
    write_json_atomic,
)


def _norm_country(val: object) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    return str(val)


def build_queue(out_csv: Path | None = None) -> pd.DataFrame:
    anchors = verify_release_anchors()
    for fname in VALIDATION_FILES_USED:
        anchors[f"research/validation/{fname}"] = sha256_file(VALIDATION / fname)
    for rel in (
        "data/processed/wikidata.parquet",
        "data/processed/commons.parquet",
        "data/processed/commons_p373.parquet",
        "data/processed/photo_extra/reviewed_all.parquet",
        "pipeline/photo_extra/decisions.csv",
        "pipeline/atlas_extra/category_review.csv",
        "pipeline/album_local/frozen_target_stations.csv",
        "pipeline/album_local/frozen_photo_options.csv",
        "pipeline/album_local/frozen_web_photo_stations.csv",
        "pipeline/album_local/frozen_web_credits.csv",
    ):
        anchors[rel] = sha256_file(ROOT / rel)

    tables = load_release_tables()
    stations = tables["stations"]
    assets = tables["station_assets"]
    heroes = tables["heroes"]
    triage = tables["triage"]
    pe_all = pd.read_parquet(PHOTO_EXTRA_DIR / "reviewed_all.parquet")

    frozen = load_frozen_exclusions()
    target_sids = frozen["target_sids"]
    ae_excl = load_atlas_extra_exclusions()
    prior = load_prior_vetoes()
    veto_reasons = prior["veto_reasons"]
    prior_nod = prior["prior_nod_sources"]
    vetoed_sha1s = set(veto_reasons)
    vetoed_sha256s = all_vetoed_thumb_sha256s(vetoed_sha1s)
    r57_sha1s = load_recovery_057_sha1s()

    if set(triage.sha1) & r57_sha1s:
        raise ValueError("recovery_057 target unexpectedly present in triage.parquet")
    if not triage.sha1.is_unique:
        raise ValueError("Duplicate sha1 in triage.parquet")

    # Station-level exclusion checks (count_id and station_id)
    st_cid = stations.set_index("station_id")["count_id"].to_dict()
    served_sids = (
        set(heroes.station_id) | frozen["web_photo_sids"] | frozen["photo_options_sids"]
    )
    served_cids = {st_cid[s] for s in served_sids if s in st_cid}

    hero_sha256s = {
        json.loads((THUMBS / f"{s}.img.meta.json").read_bytes())["sha256"]
        for s in heroes.sha1
        if (THUMBS / f"{s}.img.meta.json").exists()
    }
    excluded_sha1s_global = (
        vetoed_sha1s
        | r57_sha1s
        | set(heroes.sha1)
        | frozen["photo_options_sha1s"]
        | frozen["web_credit_sha1s"]
        | set(pe_all.sha1)
        | ae_excl["category_review_all_sha1s"]
        | ae_excl["distance_exclusion_sha1s"]
    )
    excluded_sha256s_global = (
        vetoed_sha256s
        | hero_sha256s
        | frozen["photo_options_sha256s"]
        | set(pe_all.thumb_sha256.dropna())
    )

    # Full triage pool restricted to frozen 11,319 target stations
    tr_t = triage[triage.station_id.isin(target_sids)].copy()
    tr_t = tr_t.merge(
        stations[
            [
                "station_id",
                "name",
                "country",
                "count_id",
                "code_conflict",
                "lat",
                "lon",
                "members",
            ]
        ].rename(columns={"name": "station_name"}),
        on="station_id",
        how="left",
        validate="m:1",
    ).merge(
        assets[
            [
                "station_id",
                "dated_first_light",
                "dated_tower",
                "example_light_id",
                "listed_example_light_id",
            ]
        ],
        on="station_id",
        how="left",
        validate="m:1",
    )

    if tr_t.station_id.isin(served_sids).any():
        raise ValueError("Target station overlaps already-served station")
    if tr_t.count_id.isin(served_cids).any():
        raise ValueError("Target station shares count_id with already-served station")
    if tr_t.code_conflict.any():
        raise ValueError("Unexpected code_conflict in target triage pool")

    # Classify exclusions on the full 2,540-row target triage pool for transparent accounting
    tr_t["excl_prior_veto"] = tr_t.sha1.isin(vetoed_sha1s)
    tr_t["excl_r57"] = tr_t.sha1.isin(r57_sha1s)
    tr_t["excl_in_pe_all"] = tr_t.sha1.isin(set(pe_all.sha1))
    tr_t["excl_dist_po"] = tr_t.sha1.isin(ae_excl["distance_exclusion_sha1s"])

    pool = tr_t[~tr_t.sha1.isin(excluded_sha1s_global)].copy()

    # Check license and web credit compatibility
    pool["ba_credit_ok"] = [web_credit_ok_row(r) for r in pool.to_dict("records")]
    if (
        not pool.license_complete.all()
        or not license_ok(pool).all()
        or not license_ok_series(pool).all()
    ):
        raise ValueError("Incomplete license in unreviewed target pool")
    if not pool.ba_credit_ok.all():
        raise ValueError("Row failed build_atlas.py credit check")

    # Check QID uniqueness across ALL of commons.parquet + commons_p373.parquet (incl. requested=False)
    c_p18 = pd.read_parquet(COMMONS_P18, columns=["qid", "sha1"])
    c_p373 = pd.read_parquet(COMMONS_P373, columns=["qid", "sha1"])
    c_all = pd.concat([c_p18, c_p373], ignore_index=True)
    qid_counts = c_all.groupby("sha1").qid.nunique()
    pool["inv_qid_nunique_all"] = pool.sha1.map(qid_counts).fillna(0).astype(int)
    if not pool.inv_qid_nunique_all.eq(1).all():
        raise ValueError(
            "Found sha1 linked to >1 QID in commons.parquet + commons_p373.parquet"
        )

    # Check Wikidata P373 category exclusivity
    qid_cats, shared_cats, qid_name = load_wikidata_categories()
    pool["wd_name"] = pool.qid.map(lambda q: qid_name.get(str(q), ""))
    pool["wikidata_p373_categories"] = pool.qid.map(
        lambda q: "|".join(qid_cats.get(str(q), []))
    )
    pool["wikidata_p373_any_shared"] = pool.qid.map(
        lambda q: any(c in shared_cats for c in qid_cats.get(str(q), []))
    )
    if pool.loc[pool.origin == "P373", "wikidata_p373_any_shared"].any():
        raise ValueError("Found shared Wikidata P373 category in unreviewed pool")

    # Check recovery subdirectories and verify local thumbnail bytes against .img.meta.json
    metas = []
    img_infos = []
    rec_dirs = []
    for s in pool.sha1:
        m = load_thumb_meta(s)
        rlist = recovery_presence(s)
        for sub in rlist:
            rmp = COMMONS_RAW / sub / f"{s}.img.meta.json"
            if rmp.exists():
                rm = json.loads(rmp.read_bytes())
                if rm["sha256"] != m["thumb_sha256"]:
                    raise ValueError(
                        f"Recovery subdir SHA-256 mismatch for {s} in {sub}"
                    )
        metas.append(m)
        rec_dirs.append("|".join(rlist))
        img_infos.append(inspect_image_file(s))

    pool["thumb_sha256"] = [m["thumb_sha256"] for m in metas]
    pool["thumb_bytes"] = [m["thumb_bytes"] for m in metas]
    pool["thumb_fetched_utc"] = [m["thumb_fetched_utc"] for m in metas]
    pool["recovery_subdirs"] = rec_dirs
    pool["pil_mode"] = [x["pil_mode"] for x in img_infos]
    pool["thumb_w"] = [x["thumb_w"] for x in img_infos]
    pool["thumb_h"] = [x["thumb_h"] for x in img_infos]
    pool["exif_orientation"] = [x["exif_orientation"] for x in img_infos]
    pool["exif_gps_lat"] = [x["exif_gps_lat"] for x in img_infos]
    pool["exif_gps_lon"] = [x["exif_gps_lon"] for x in img_infos]

    if pool.thumb_sha256.isin(excluded_sha256s_global).any():
        raise ValueError("thumb_sha256 leaked from excluded/vetoed/served set")
    if not pool.thumb_sha256.is_unique:
        raise ValueError("Duplicate thumb_sha256 inside unreviewed pool")

    # Offline camera gap calculation (Commons coordinates cache or thumbnail EXIF GPS)
    coord_cache = load_cached_commons_coordinates()
    gaps = []
    gap_srcs = []
    for r in pool.itertuples():
        if r.title in coord_cache:
            clat, clon = coord_cache[r.title]
            gaps.append(geodesic_m(float(r.lon), float(r.lat), clon, clat))
            gap_srcs.append("commons_coordinates_cache")
        elif r.exif_gps_lat is not None and not pd.isna(r.exif_gps_lat):
            gaps.append(
                geodesic_m(
                    float(r.lon),
                    float(r.lat),
                    float(r.exif_gps_lon),
                    float(r.exif_gps_lat),
                )
            )
            gap_srcs.append("exif_gps")
        else:
            gaps.append(None)
            gap_srcs.append("")
    pool["camera_gap_m"] = gaps
    pool["camera_gap_source"] = gap_srcs

    pool["country"] = pool["country"].map(_norm_country)
    pool["prior_nod_sources"] = pool.sha1.map(lambda s: "|".join(prior_nod.get(s, [])))
    pool["has_prior_nod"] = pool.prior_nod_sources.ne("")
    pool["is_dated"] = pool.dated_first_light | pool.dated_tower
    pool["has_example_light"] = pool.example_light_id.notna()
    pool["has_listed_example_light"] = pool.listed_example_light_id.notna()
    pool["siglip_label"] = pool.top.map(SIGLIP_LABELS)

    # Assign disjoint, deterministic cohorts: P18 first, then P373
    p18_sids = set(pool.loc[pool.origin == "P18", "station_id"])
    cohort_specs = [
        ("P1_top0", "P", (pool.origin == "P18") & (pool.top == 0)),
        (
            "P2_top8_chrom",
            "P",
            (pool.origin == "P18") & (pool.top == 8) & pool.chromatic,
        ),
        (
            "P3_top8_nochrm",
            "P",
            (pool.origin == "P18") & (pool.top == 8) & ~pool.chromatic,
        ),
        ("P4_top5_bw", "P", (pool.origin == "P18") & (pool.top == 5)),
        ("P5_top7_dist", "P", (pool.origin == "P18") & (pool.top == 7)),
        ("P6_other_top", "P", (pool.origin == "P18") & ~pool.top.isin([0, 5, 7, 8])),
        (
            "C1_only_top0",
            "C",
            (pool.origin == "P373") & ~pool.station_id.isin(p18_sids) & (pool.top == 0),
        ),
        (
            "C2_only_top8",
            "C",
            (pool.origin == "P373") & ~pool.station_id.isin(p18_sids) & (pool.top == 8),
        ),
        (
            "C3_only_top5_7",
            "C",
            (pool.origin == "P373")
            & ~pool.station_id.isin(p18_sids)
            & pool.top.isin([5, 7]),
        ),
        (
            "C4_only_other",
            "C",
            (pool.origin == "P373")
            & ~pool.station_id.isin(p18_sids)
            & ~pool.top.isin([0, 5, 7, 8]),
        ),
        ("C5_with_p18", "C", (pool.origin == "P373") & pool.station_id.isin(p18_sids)),
    ]

    parts = []
    seen = set()
    p_idx = 0
    c_idx = 0
    for cname, prefix, mask in cohort_specs:
        sub = (
            pool.loc[mask]
            .sort_values(
                ["has_prior_nod", "chromatic", "joint_score", "sha1"],
                ascending=[False, False, False, True],
            )
            .copy()
        )
        overlap = seen & set(sub.sha1)
        if overlap:
            raise ValueError(f"Overlapping cohort {cname}: {len(overlap)}")
        seen.update(sub.sha1)
        sub["cohort"] = cname
        rids = []
        for _ in range(len(sub)):
            if prefix == "P":
                p_idx += 1
                rids.append(f"P{p_idx:03d}")
            else:
                c_idx += 1
                rids.append(f"C{c_idx:03d}")
        sub["review_id"] = rids
        parts.append(sub)

    q = pd.concat(parts, ignore_index=True)
    if len(q) != len(pool):
        raise ValueError(f"Cohort partition mismatch: {len(q)} != {len(pool)}")

    q["station_has_unrev_p18"] = q.station_id.isin(p18_sids)
    cols = [
        "review_id",
        "cohort",
        "station_id",
        "qid",
        "origin",
        "station_has_unrev_p18",
        "sha1",
        "thumb_sha256",
        "thumb_bytes",
        "thumb_fetched_utc",
        "recovery_subdirs",
        "pil_mode",
        "thumb_w",
        "thumb_h",
        "exif_orientation",
        "width",
        "height",
        "mime",
        "camera_gap_m",
        "camera_gap_source",
        "exif_gps_lat",
        "exif_gps_lon",
        "has_prior_nod",
        "prior_nod_sources",
        "fallback_p18",
        "chromatic",
        "top",
        "siglip_label",
        "joint_score",
        "p_exterior",
        "members",
        "country",
        "station_name",
        "wd_name",
        "lat",
        "lon",
        "is_dated",
        "dated_first_light",
        "dated_tower",
        "has_example_light",
        "has_listed_example_light",
        "DateTimeOriginal",
        "LicenseShortName",
        "title",
        "wikidata_p373_categories",
        "wikidata_p373_any_shared",
    ]
    q = q[cols].reset_index(drop=True)

    target_csv = out_csv or (PKG / "queue.csv")
    q.to_csv(target_csv, index=False)

    # Save audit summary of pool selection in _local/album_local/
    cohort_summary = {}
    for cname, g in q.groupby("cohort", sort=False):
        cohort_summary[cname] = {
            "rows": len(g),
            "unique_stations": int(g.station_id.nunique()),
            "origin": str(g.origin.iloc[0]),
            "pil_modes": {str(k): int(v) for k, v in g.pil_mode.value_counts().items()},
            "first_id": str(g.review_id.iloc[0]),
            "last_id": str(g.review_id.iloc[-1]),
        }

    pe_target = pe_all[
        pe_all.sha1.isin(set(tr_t.sha1)) & ~pe_all.sha1.isin(vetoed_sha1s)
    ]
    pe_buckets = {
        f"{b}|{vd}": int(n)
        for (b, vd), n in pe_target.groupby(
            ["publish_bucket", "visual_decision"], dropna=False
        )
        .size()
        .items()
    }

    write_json_atomic(
        LOCAL_OUT / "input_manifest.json",
        {
            "release_version": "0.5.6",
            "network_used": False,
            "modal_used": False,
            "frozen_target_stations": len(target_sids),
            "target_triage_rows_total": len(tr_t),
            "target_triage_unique_stations": int(tr_t.station_id.nunique()),
            "excluded_prior_veto_rows": int(tr_t.excl_prior_veto.sum()),
            "excluded_prior_veto_unique_stations": int(
                tr_t.loc[tr_t.excl_prior_veto, "station_id"].nunique()
            ),
            "excluded_recovery_057_rows": int(tr_t.excl_r57.sum()),
            "excluded_photo_extra_unvetoed_rows": len(pe_target),
            "excluded_photo_extra_unvetoed_buckets": pe_buckets,
            "excluded_photo_options_distance_rows": int(tr_t.excl_dist_po.sum()),
            "queued_rows": len(q),
            "queued_unique_stations": int(q.station_id.nunique()),
            "queued_p18_rows": int((q.origin == "P18").sum()),
            "queued_p18_unique_stations": int(
                q.loc[q.origin == "P18", "station_id"].nunique()
            ),
            "queued_p373_rows": int((q.origin == "P373").sum()),
            "queued_p373_unique_stations": int(
                q.loc[q.origin == "P373", "station_id"].nunique()
            ),
            "queued_p373_only_unique_stations": int(
                q.loc[
                    (q.origin == "P373") & ~q.station_has_unrev_p18, "station_id"
                ].nunique()
            ),
            "queued_with_camera_gap": int(q.camera_gap_m.notna().sum()),
            "queued_thumbs_total_bytes": int(q.thumb_bytes.sum()),
            "cohorts": cohort_summary,
            "queue_csv_sha256": sha256_file(target_csv),
            "input_hashes": anchors,
        },
    )

    print(
        f"Wrote {target_csv}: {len(q)} rows, {q.station_id.nunique()} unique stations"
    )
    for cname, info in cohort_summary.items():
        print(
            f"  {cname:16s} [{info['first_id']}..{info['last_id']}]: {info['rows']:4d} rows, {info['unique_stations']:4d} st, modes={info['pil_modes']}"
        )
    print(f"Queued with camera_gap_m: {int(q.camera_gap_m.notna().sum())}")
    return q


if __name__ == "__main__":
    build_queue()
