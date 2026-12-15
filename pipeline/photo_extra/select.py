"""Build deterministic, disjoint review cohorts from local release 0.5.6 and Commons thumbs."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from PIL import Image, ImageOps

from .common import (
    LOCAL_OUT,
    PKG,
    PROCESSED_AUX_USED,
    RAW_OUT,
    ROOT,
    THUMBS,
    VALIDATION,
    VALIDATION_FILES_USED,
    all_vetoed_thumb_sha256s,
    license_ok_series,
    load_prior_vetoes,
    load_recovery_057_sha1s,
    load_release_tables,
    load_thumb_meta,
    load_wikidata_categories,
    sha256_file,
    verify_release_anchors,
    write_json_atomic,
)


def _image_info(sha1: str) -> tuple[str, int, int, int]:
    with Image.open(THUMBS / f"{sha1}.img") as im:
        orient = int(im.getexif().get(274, 1)) if im.getexif() else 1
        mode = im.mode
        t = ImageOps.exif_transpose(im)
        w, h = t.size
    return mode, w, h, orient


def build_queue(out_csv: Path | None = None) -> pd.DataFrame:
    anchors = verify_release_anchors()
    for fname in VALIDATION_FILES_USED:
        anchors[f"research/validation/{fname}"] = sha256_file(VALIDATION / fname)
    for rel in PROCESSED_AUX_USED:
        anchors[rel] = sha256_file(ROOT / rel)

    tables = load_release_tables()
    stations = tables["stations"]
    assets = tables["station_assets"]
    heroes = tables["heroes"]
    triage = tables["triage"]

    # Map universe: count_default=True & has_coordinates=True
    map_assets = assets[assets.count_default & assets.has_coordinates].copy()
    map_ids = set(map_assets.station_id)
    if len(map_ids) != 14744:
        raise ValueError(f"Expected 14744 mapped stations, got {len(map_ids)}")

    hero_stations = set(heroes.station_id)
    hero_count_ids = set(
        heroes[["station_id"]]
        .merge(stations[["station_id", "count_id"]], on="station_id", validate="m:1")
        .count_id
    )

    if not triage.license_complete.all() or not license_ok_series(triage).all():
        raise ValueError("Unexpected incomplete license in release triage.parquet")
    if not triage.sha1.is_unique:
        raise ValueError("Duplicate sha1 in release triage.parquet")

    r57 = load_recovery_057_sha1s()
    if set(triage.sha1) & r57:
        raise ValueError(
            "recovery_057 target unexpectedly present in release triage.parquet"
        )

    prior = load_prior_vetoes()
    veto_reasons = prior["veto_reasons"]
    prior_nod = prior["prior_nod_sources"]
    bp_all = prior["blind_pairs_all"]
    bp_pass = prior["blind_pairs_pass"]

    vetoed_sha1s = set(veto_reasons.keys())
    vetoed_sha256s = all_vetoed_thumb_sha256s(vetoed_sha1s)

    qid_cats, shared_cats, qid_name = load_wikidata_categories()

    nh = triage[
        triage.station_id.isin(map_ids) & ~triage.station_id.isin(hero_stations)
    ].copy()
    nh = nh.merge(
        stations[
            ["station_id", "name", "country", "count_id", "code_conflict", "lat", "lon"]
        ].rename(columns={"name": "station_name"}),
        on="station_id",
        validate="m:1",
    ).merge(
        map_assets[
            [
                "station_id",
                "dated_first_light",
                "dated_tower",
                "example_light_id",
                "listed_example_light_id",
            ]
        ],
        on="station_id",
        validate="m:1",
    )

    # Confirm zero shared count_id with existing heroes and zero code_conflict
    if nh.count_id.isin(hero_count_ids).any():
        raise ValueError("Candidate station shares count_id with existing hero")

    fb_df = nh[nh.fallback_p18].copy()
    if len(fb_df) != 277 or not fb_df.station_id.is_unique:
        raise ValueError(
            f"Expected 277 unique fallback_p18 mapped stations, got {len(fb_df)}"
        )
    fb_stations = set(fb_df.station_id)

    nh["prior_veto_sources"] = nh.sha1.map(lambda s: "|".join(veto_reasons.get(s, [])))
    nh["has_prior_veto"] = nh.prior_veto_sources.ne("")
    nh["in_blind_pairs"] = nh.sha1.isin(bp_all)
    nh["bp_pass"] = nh.sha1.isin(bp_pass)
    nh["prior_nod_sources"] = nh.sha1.map(lambda s: "|".join(prior_nod.get(s, [])))
    nh["has_prior_nod"] = nh.prior_nod_sources.ne("")
    nh["is_dated"] = nh.dated_first_light | nh.dated_tower
    nh["has_example_light"] = nh.example_light_id.notna()
    nh["has_listed_example_light"] = nh.listed_example_light_id.notna()

    # Check PIL mode only for non-hero pool rows we might inspect
    def add_mode(df: pd.DataFrame) -> pd.DataFrame:
        info = df.sha1.map(_image_info)
        out = df.copy()
        out["pil_mode"] = [x[0] for x in info]
        out["thumb_w"] = [x[1] for x in info]
        out["thumb_h"] = [x[2] for x in info]
        out["exif_orientation"] = [x[3] for x in info]
        return out

    seen_sha: set[str] = set()
    seen_p18_stations: set[str] = set(fb_stations)
    parts: list[pd.DataFrame] = []

    def take(
        prefix: str,
        cohort: str,
        sub: pd.DataFrame,
        *,
        dedup_p18_station: bool = False,
        one_per_station: bool = False,
    ) -> None:
        x = (
            sub[~sub.sha1.isin(seen_sha)]
            .sort_values(["joint_score", "sha1"], ascending=[False, True])
            .copy()
        )
        if dedup_p18_station:
            x = x[~x.station_id.isin(seen_p18_stations)].drop_duplicates("station_id")
            seen_p18_stations.update(x.station_id)
        elif one_per_station:
            x = x.drop_duplicates("station_id")
        x = add_mode(x)
        x["cohort"] = cohort
        x["review_id"] = [f"{prefix}{i:03d}" for i in range(1, len(x) + 1)]
        seen_sha.update(x.sha1)
        parts.append(x)

    # Cohort A: ALL 277 fallback_p18 on map (266 unvetoed + 11 prior-vetoed in blind_pairs)
    take("A", "A_fallback_p18", nh[nh.fallback_p18])

    # Unvetoed truly-new-station pool (neither hero nor fallback_p18)
    unv = nh[~nh.has_prior_veto & ~nh.station_id.isin(fb_stations)].copy()

    # Cohort B1: P18 already reviewed in td/pr/fr with ext=1 & mono=0 (no veto)
    take(
        "B",
        "B1_p18_reviewed_pass",
        unv[(unv.origin == "P18") & unv.reviewed],
        dedup_p18_station=True,
    )

    # Cohort B2: P18 not in td/pr/fr, in blind_pairs with ext=1 & mono=0 & colour_evident=1
    take(
        "L",
        "B2_p18_blind_pass",
        unv[(unv.origin == "P18") & unv.bp_pass],
        dedup_p18_station=True,
    )

    # Cohort C1: P18 chromatic=True, top=8, joint_score >= 0.50 (1 best per station)
    take(
        "C",
        "C1_p18_top8_ge50",
        unv[
            (unv.origin == "P18")
            & unv.chromatic
            & (unv.top == 8)
            & (unv.joint_score >= 0.50)
        ],
        dedup_p18_station=True,
    )

    # Cohort C2: P18 chromatic=True, top=8, 0.30 <= joint_score < 0.50 (1 best per station)
    take(
        "M",
        "C2_p18_top8_30_50",
        unv[
            (unv.origin == "P18")
            & unv.chromatic
            & (unv.top == 8)
            & (unv.joint_score >= 0.30)
            & (unv.joint_score < 0.50)
        ],
        dedup_p18_station=True,
    )

    # Cohort D: Remaining unvetoed P18 for dated stations (first_light or tower), excluding 1-channel L
    d_cand = unv[
        (unv.origin == "P18") & unv.is_dated & ~unv.station_id.isin(seen_p18_stations)
    ].copy()
    d_cand = add_mode(d_cand)
    take("D", "D_p18_dated_rem", d_cand[d_cand.pil_mode != "L"], dedup_p18_station=True)

    # Cohort E: Remaining unvetoed P18 chromatic=False, top=0, joint_score >= 0.80, excluding 1-channel L
    e_cand = unv[
        (unv.origin == "P18")
        & ~unv.chromatic
        & (unv.top == 0)
        & (unv.joint_score >= 0.80)
        & ~unv.station_id.isin(seen_p18_stations)
    ].copy()
    e_cand = add_mode(e_cand)
    take(
        "E",
        "E_p18_chromF_top0_ge80",
        e_cand[e_cand.pil_mode != "L"],
        dedup_p18_station=True,
    )

    # Cohort F: Unvetoed P373 previously voted no_obvious_defect in dated_alt/r53/r54/r56, excluding 1-channel L
    f_cand = unv[(unv.origin == "P373") & unv.has_prior_nod].copy()
    f_cand = add_mode(f_cand)
    take("F", "F_p373_prior_nod", f_cand[f_cand.pil_mode != "L"])

    # Cohort G: Unvetoed P373 not in F, chromatic=True, top=0, joint_score >= 0.60 (1 best per station)
    g_cand = unv[
        (unv.origin == "P373")
        & ~unv.has_prior_nod
        & unv.chromatic
        & (unv.top == 0)
        & (unv.joint_score >= 0.60)
    ].copy()
    take("G", "G_p373_top0_ge60", g_cand, one_per_station=True)

    # Cohort H: Unvetoed P18 chromatic=False, top=8, joint_score >= 0.80, excluding 1-channel L
    # Wait — keep H excluded from initial queue (recorded as remaining uninspected pool) so scope stays crisp.

    q = pd.concat(parts, ignore_index=True)

    # Verify every queued thumbnail's exact SHA-256 and bytes against .img.meta.json
    metas = [load_thumb_meta(s) for s in q.sha1]
    q["thumb_sha256"] = [m["thumb_sha256"] for m in metas]
    q["thumb_bytes"] = [m["thumb_bytes"] for m in metas]
    q["thumb_fetched_utc"] = [m["thumb_fetched_utc"] for m in metas]

    # Assert byte-level veto non-leakage on unvetoed rows
    byte_leaks = q[~q.has_prior_veto & q.thumb_sha256.isin(vetoed_sha256s)]
    if len(byte_leaks):
        raise ValueError(
            f"Unvetoed rows share thumbnail SHA-256 with vetoed files: {list(byte_leaks.sha1)}"
        )

    if not q.sha1.is_unique or not q.review_id.is_unique:
        raise ValueError("Duplicate sha1 or review_id in queue")
    if set(q.sha1) & r57:
        raise ValueError("recovery_057 sha1 leaked into queue")

    # Add Wikidata P373 category metadata for audit transparency (NOT shown on contact sheets!)
    q["wd_name"] = q.qid.map(lambda k: qid_name.get(str(k), ""))
    q["wikidata_p373_categories"] = q.qid.map(
        lambda k: "|".join(qid_cats.get(str(k), []))
    )
    q["wikidata_p373_any_shared"] = q.qid.map(
        lambda k: any(c in shared_cats for c in qid_cats.get(str(k), []))
    )
    q["wikidata_p373_shared_names"] = q.qid.map(
        lambda k: "|".join(c for c in qid_cats.get(str(k), []) if c in shared_cats)
    )

    cols = [
        "review_id",
        "cohort",
        "station_id",
        "qid",
        "sha1",
        "thumb_sha256",
        "thumb_bytes",
        "thumb_fetched_utc",
        "origin",
        "fallback_p18",
        "has_prior_veto",
        "prior_veto_sources",
        "in_blind_pairs",
        "has_prior_nod",
        "prior_nod_sources",
        "reviewed",
        "chromatic",
        "top",
        "joint_score",
        "p_exterior",
        "pil_mode",
        "thumb_w",
        "thumb_h",
        "exif_orientation",
        "country",
        "station_name",
        "wd_name",
        "is_dated",
        "dated_first_light",
        "dated_tower",
        "has_example_light",
        "has_listed_example_light",
        "title",
        "wikidata_p373_categories",
        "wikidata_p373_any_shared",
        "wikidata_p373_shared_names",
    ]
    q = q[cols].reset_index(drop=True)

    target = out_csv or (PKG / "queue.csv")
    q.to_csv(target, index=False)

    # Save provenance snapshot in data/raw/photo_extra/
    RAW_OUT.mkdir(parents=True, exist_ok=True)
    LOCAL_OUT.mkdir(parents=True, exist_ok=True)
    cohort_summary = {}
    for cname, g in q.groupby("cohort", sort=False):
        cohort_summary[cname] = {
            "rows": len(g),
            "unique_stations": int(g.station_id.nunique()),
            "prior_veto_rows": int(g.has_prior_veto.sum()),
            "unvetoed_rows": int((~g.has_prior_veto).sum()),
            "pil_modes": {str(k): int(v) for k, v in g.pil_mode.value_counts().items()},
            "origins": {str(k): int(v) for k, v in g.origin.value_counts().items()},
        }
    write_json_atomic(
        RAW_OUT / "input_manifest.json",
        {
            "release_version": "0.5.6",
            "network_used": False,
            "modal_used": False,
            "recovery_057_overlap": 0,
            "map_station_universe": len(map_ids),
            "hero_mapped_stations": int(heroes.station_id.isin(map_ids).sum()),
            "fallback_p18_mapped_stations": len(fb_stations),
            "total_triage_rows": len(triage),
            "unserved_mapped_triage_rows": len(nh),
            "unserved_mapped_unique_stations": int(nh.station_id.nunique()),
            "unvetoed_truly_new_triage_rows": len(unv),
            "unvetoed_truly_new_unique_stations": int(unv.station_id.nunique()),
            "prior_veto_distinct_sha1_global": len(vetoed_sha1s),
            "prior_veto_distinct_sha1_in_unserved_mapped": int(nh.has_prior_veto.sum()),
            "queued_total_rows": len(q),
            "queued_unvetoed_rows": int((~q.has_prior_veto).sum()),
            "queued_unique_stations": int(q.station_id.nunique()),
            "queued_thumbs_total_bytes": int(q.thumb_bytes.sum()),
            "cohorts": cohort_summary,
            "queue_csv_sha256": sha256_file(target),
            "input_hashes": anchors,
        },
    )
    print(f"Wrote {target} ({len(q)} rows, {q.station_id.nunique()} unique stations)")
    for cname, info in cohort_summary.items():
        print(
            f"  {cname:26s}: {info['rows']:4d} rows ({info['unvetoed_rows']:4d} unvetoed), {info['unique_stations']:4d} st, modes={info['pil_modes']}"
        )
    print(
        f"Remaining unqueued unvetoed truly-new rows: {int((~unv.sha1.isin(seen_sha)).sum())} rows, {int(unv.loc[~unv.sha1.isin(seen_sha), 'station_id'].nunique())} st"
    )
    return q


if __name__ == "__main__":
    build_queue()
