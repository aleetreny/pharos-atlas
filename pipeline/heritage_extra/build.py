"""Build pipeline for pipeline.heritage_extra — offline, zero Modal, zero release mutation."""

from __future__ import annotations

import json
import platform
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow

from . import RELEASE_VERSION, SCHEMA_VERSION
from .adjudicate import adjudicate_claims
from .context import RELEASE, ReleaseContext, file_sha256
from .extract_official import (
    extract_asia_pacific_registers,
    extract_aus_heritage_and_curated,
    extract_ca_ccg_notmar,
    extract_ca_parks_heritage,
    extract_de_bsh,
    extract_fi_vayla,
    extract_flan_census,
    extract_fr_merimee,
    extract_fr_shom,
    extract_jcg_history,
    extract_nl_rws,
    extract_no_kystverket,
    extract_nps94,
    extract_open_holdout_official,
    extract_pd_chronicles_candidates,
    extract_uk_hes,
    extract_us_nrhp,
    extract_uscg_heights,
)
from .extract_separated import (
    extract_fabric_nga_quarantine,
    extract_national_nonpermissive,
    extract_osm_odbl,
    extract_regional_restricted,
)
from .extract_wikidata import (
    extract_p462,
    extract_p1419,
    extract_p2048_multivalued,
    extract_service_dates,
)
from .schema import CLAIM_COLUMNS, PERMISSIVE_TIERS, to_claims_frame

OUT = Path("data/processed/heritage_extra")

FILE_MAP = {
    "usable_permissive": "contributions.parquet",
    "usable_sharealike": "contributions_sharealike.parquet",
    "usable_odbl": "contributions_odbl.parquet",
    "usable_noncommercial": "contributions_noncommercial.parquet",
    "usable_restricted": "contributions_restricted.parquet",
    "candidates": "candidates.parquet",
    "conflicts": "conflicts.parquet",
}


def _atomic_parquet(df: pd.DataFrame, dest: Path) -> dict[str, Any]:
    tmp = dest.with_suffix(dest.suffix + ".part")
    df.to_parquet(tmp, index=False, compression="zstd", engine="pyarrow")
    tmp.replace(dest)
    return {
        "file": dest.name,
        "rows": len(df),
        "distinct_stations": int(df["station_id"].nunique()) if len(df) else 0,
        "bytes": int(dest.stat().st_size),
        "sha256": file_sha256(dest),
    }


def _build_station_summary(
    ctx: ReleaseContext, frames: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    base = ctx.map_stations[
        [
            "station_id",
            "entity_id",
            "country",
            "continent",
            "cohort",
            "code_conflict",
            "members",
        ]
    ].copy()
    perm = frames["usable_permissive"]
    sa = frames["usable_sharealike"]
    odbl = frames["usable_odbl"]
    nc = frames["usable_noncommercial"]
    restr = frames["usable_restricted"]
    cand = frames["candidates"]
    conf = frames["conflicts"]

    def cnt_map(df: pd.DataFrame, col: str = "station_id") -> dict[str, int]:
        return df[col].value_counts().to_dict() if len(df) else {}

    base["base_has_height"] = base["station_id"].isin(ctx.base_height_ids)
    base["base_has_color"] = base["station_id"].isin(ctx.base_color_ids)
    base["base_has_shape"] = base["station_id"].isin(ctx.base_shape_ids)
    base["base_has_pattern"] = base["station_id"].isin(ctx.base_pattern_ids)
    base["base_has_fabric_material"] = base["station_id"].isin(set(ctx.fab_materials))
    base["base_has_fabric_system"] = base["station_id"].isin(set(ctx.fab_systems))
    base["base_has_fabric_style"] = base["station_id"].isin(set(ctx.fab_styles))
    base["base_has_dc_p1419"] = base["station_id"].isin(ctx.dc_by_prop["P1419"])
    base["base_has_dc_p186"] = base["station_id"].isin(ctx.dc_by_prop["P186"])
    base["base_has_dc_p9597"] = base["station_id"].isin(ctx.dc_by_prop["P9597"])
    base["base_has_sc_p729"] = base["station_id"].isin(ctx.sc_by_prop["P729"])
    base["base_has_sc_p576"] = base["station_id"].isin(ctx.sc_by_prop["P576"])
    base["base_has_first_lit"] = base["station_id"].isin(set(ctx.base_first_lit))
    base["base_has_tower_built"] = base["station_id"].isin(set(ctx.base_tower_built))
    base["base_has_established"] = base["station_id"].isin(set(ctx.base_established))
    base["base_has_p571"] = base["station_id"].isin(set(ctx.base_p571))

    base["perm_claims"] = (
        base["station_id"].map(cnt_map(perm)).fillna(0).astype("int32")
    )
    perm_new_all = perm[perm["baseline_relation"].eq("new_vs_all_release")]
    perm_new_core = perm[
        perm["baseline_relation"].isin(
            ["new_vs_all_release", "new_vs_core_present_in_aux", "refines_release"]
        )
    ]
    base["perm_new_vs_all_claims"] = (
        base["station_id"].map(cnt_map(perm_new_all)).fillna(0).astype("int32")
    )
    base["perm_new_vs_core_claims"] = (
        base["station_id"].map(cnt_map(perm_new_core)).fillna(0).astype("int32")
    )
    base["perm_has_new_vs_all"] = base["perm_new_vs_all_claims"].gt(0)
    base["perm_has_new_vs_core"] = base["perm_new_vs_core_claims"].gt(0)
    base["sharealike_claims"] = (
        base["station_id"].map(cnt_map(sa)).fillna(0).astype("int32")
    )
    base["odbl_claims"] = (
        base["station_id"].map(cnt_map(odbl)).fillna(0).astype("int32")
    )
    base["noncommercial_claims"] = (
        base["station_id"].map(cnt_map(nc)).fillna(0).astype("int32")
    )
    base["restricted_claims"] = (
        base["station_id"].map(cnt_map(restr)).fillna(0).astype("int32")
    )
    base["candidate_claims"] = (
        base["station_id"].map(cnt_map(cand)).fillna(0).astype("int32")
    )
    base["conflict_claims"] = (
        base["station_id"].map(cnt_map(conf)).fillna(0).astype("int32")
    )

    # Domain-level new_vs_all indicators for permissive core
    for dom in ("architecture", "history", "heritage", "lifecycle", "optics"):
        s_ids = set(perm_new_all.loc[perm_new_all["domain"].eq(dom), "station_id"])
        base[f"perm_new_{dom}"] = base["station_id"].isin(s_ids)

    return base.sort_values("station_id").reset_index(drop=True)


def _compute_net_increments(ctx: ReleaseContext, perm: pd.DataFrame) -> dict[str, Any]:
    """Compute transparent net station increments on the 14,744 map stations.

    Reports BOTH increment vs core release tables (stations/structures/daymarks/towers/fabric)
    AND increment vs ALL release tables (including auxiliary design_claims & service_claims).
    """

    def st_set(attrs: tuple[str, ...]) -> set[str]:
        return set(perm.loc[perm["attribute"].isin(attrs), "station_id"])

    comparisons = [
        (
            "tower_height_m",
            ("tower_height_m",),
            ctx.base_height_ids,
            ctx.base_height_ids,
        ),
        (
            "single_color_any",
            ("structure_base_color", "item_color"),
            ctx.base_color_ids,
            ctx.base_color_ids,
        ),
        (
            "color_incl_sequence",
            ("structure_base_color", "structure_color_sequence", "item_color"),
            ctx.base_color_ids,
            ctx.base_color_ids,
        ),
        (
            "official_daymark_color",
            ("structure_base_color", "structure_color_sequence"),
            ctx.base_color_ids,
            ctx.base_color_ids,
        ),
        (
            "color_pattern",
            ("structure_color_pattern",),
            ctx.base_pattern_ids,
            ctx.base_pattern_ids,
        ),
        (
            "shape_any",
            ("structure_shape", "item_shape"),
            ctx.base_shape_ids,
            ctx.base_shape_ids | ctx.dc_by_prop["P1419"],
        ),
        (
            "official_structure_shape",
            ("structure_shape",),
            ctx.base_shape_ids,
            ctx.base_shape_ids,
        ),
        (
            "material",
            ("material",),
            set(ctx.fab_materials),
            set(ctx.fab_materials) | ctx.dc_by_prop["P186"],
        ),
        (
            "structural_system",
            ("structural_system",),
            set(ctx.fab_systems),
            set(ctx.fab_systems),
        ),
        (
            "architectural_style",
            ("architectural_style",),
            set(ctx.fab_styles),
            set(ctx.fab_styles) | ctx.dc_by_prop["P149"],
        ),
        ("architect_or_engineer", ("architect_or_engineer",), set(), set()),
        ("structure_condition", ("structure_condition",), set(), set()),
        ("fresnel_order", ("fresnel_order",), set(), ctx.dc_by_prop["P9597"]),
        ("optic_type_official", ("optic_type_official",), set(), set()),
        ("original_optic_raw", ("original_optic_raw",), set(), set()),
        ("heritage_register_id", ("heritage_register_id",), set(), set()),
        ("heritage_protection_status", ("heritage_protection_status",), set(), set()),
        ("heritage_designation_date", ("heritage_designation_date",), set(), set()),
        (
            "station_established_year",
            ("station_established_year",),
            set(ctx.base_established),
            set(ctx.base_established),
        ),
        (
            "tower_built_year",
            ("tower_built_year",),
            set(ctx.base_tower_built),
            set(ctx.base_tower_built),
        ),
        ("construction_year_official", ("construction_year_official",), set(), set()),
        (
            "any_built_or_construction_single_year",
            ("tower_built_year", "construction_year_official"),
            set(ctx.base_tower_built),
            set(ctx.base_tower_built),
        ),
        ("construction_start_year", ("construction_start_year",), set(), set()),
        ("construction_year_tokens", ("construction_year_tokens",), set(), set()),
        ("construction_century", ("construction_century",), set(), set()),
        ("heritage_datation_raw", ("heritage_datation_raw",), set(), set()),
        ("optic_original_year", ("optic_original_year",), set(), set()),
        ("optic_replacement_year", ("optic_replacement_year",), set(), set()),
        ("replacement_tower_lit_year", ("replacement_tower_lit_year",), set(), set()),
        (
            "tower_lighting_reported_date",
            ("tower_lighting_reported_date",),
            set(),
            set(),
        ),
        ("census_first_seen_year", ("census_first_seen_year",), set(), set()),
        (
            "census_first_lenticular_year",
            ("census_first_lenticular_year",),
            set(),
            set(),
        ),
        ("census_optic_type", ("census_optic_type",), set(), set()),
        ("service_entry_p729", ("service_entry_p729",), set(), ctx.sc_by_prop["P729"]),
        (
            "dissolved_or_abolished_p576",
            ("dissolved_or_abolished_p576",),
            set(),
            ctx.sc_by_prop["P576"],
        ),
        ("service_automated_year", ("service_automated_year",), set(), set()),
        ("service_demanned_year", ("service_demanned_year",), set(), set()),
        ("owner_or_operator", ("owner_or_operator",), set(), set()),
        ("structure_category_official", ("structure_category_official",), set(), set()),
    ]
    out = {}
    for label, attrs, base_core, base_all in comparisons:
        new_s = st_set(attrs)
        net_core = len(new_s - base_core)
        net_all = len(new_s - base_all)
        out[label] = {
            "baseline_core": len(base_core),
            "baseline_all_release": len(base_all),
            "extra_usable_stations": len(new_s),
            "net_new_vs_core": net_core,
            "net_new_vs_all_release": net_all,
            "combined_core_plus_extra": len(base_core | new_s),
            "combined_all_plus_extra": len(base_all | new_s),
        }
    return out


def _validate_invariants(
    ctx: ReleaseContext, frames: dict[str, pd.DataFrame], summary: pd.DataFrame
) -> None:
    if len(summary) != len(ctx.map_ids) or not summary["station_id"].is_unique:
        raise AssertionError("station_summary must match exact 14,744 map stations")
    for key, df in frames.items():
        if list(df.columns) != CLAIM_COLUMNS:
            raise AssertionError(f"{key} column mismatch")
        if len(df) == 0:
            continue
        if not df["claim_id"].is_unique:
            raise AssertionError(f"{key} duplicate claim_id")
        if not set(df["station_id"]) <= ctx.map_ids:
            raise AssertionError(
                f"{key} contains station_id outside counted_stations(has_coordinates)"
            )
        if df["is_first_lit_claim"].any():
            raise AssertionError(f"{key} contains is_first_lit_claim=True")
        if df["is_substituting_release"].any():
            raise AssertionError(f"{key} contains is_substituting_release=True")
        if (
            df[
                [
                    "claim_id",
                    "station_id",
                    "entity_id",
                    "domain",
                    "attribute",
                    "value",
                    "raw_value",
                    "semantic_scope",
                    "source",
                    "source_kind",
                    "source_record_id",
                    "identity_tier",
                    "identity_basis",
                    "identity_evidence",
                    "license",
                    "rights_tier",
                    "attribution",
                    "raw_file",
                    "raw_sha256",
                    "locator",
                    "evidence_sha256",
                    "status",
                    "baseline_relation",
                ]
            ]
            .isna()
            .any()
            .any()
        ):
            raise AssertionError(f"{key} has null in required column")

    perm = frames["usable_permissive"]
    if len(perm):
        if not set(perm["rights_tier"]) <= PERMISSIVE_TIERS:
            raise AssertionError("Non-permissive row leaked into contributions.parquet")
        if not (perm["status"] == "usable").all():
            raise AssertionError("Non-usable row in contributions.parquet")
        if set(perm["station_id"]) & ctx.code_conflict_stations:
            raise AssertionError(
                "code_conflict station leaked into contributions.parquet"
            )
        if set(perm["station_id"]) & ctx.multi_entity_stations:
            raise AssertionError(
                "multi_entity station leaked into contributions.parquet"
            )

    tier_checks = {
        "usable_sharealike": {"sharealike"},
        "usable_odbl": {"odbl"},
        "usable_noncommercial": {"noncommercial"},
        "usable_restricted": {"restricted_reference"},
    }
    for key, allowed in tier_checks.items():
        df = frames[key]
        if len(df):
            if (
                not set(df["rights_tier"]) <= allowed
                or not (df["status"] == "usable").all()
            ):
                raise AssertionError(f"{key} rights_tier/status invariant failed")
            if set(df["station_id"]) & ctx.code_conflict_stations:
                raise AssertionError(f"code_conflict station leaked into {key}")
            if set(df["station_id"]) & ctx.multi_entity_stations:
                raise AssertionError(f"multi_entity station leaked into {key}")

    # Cross-file claim_id uniqueness across all 7 claim tables
    seen_ids: set[str] = set()
    for key, df in frames.items():
        if not len(df):
            continue
        cids = set(df["claim_id"])
        if seen_ids & cids:
            raise AssertionError(
                f"Duplicate claim_id across claim tables involving {key}"
            )
        seen_ids |= cids

    if (
        len(frames["candidates"])
        and not (frames["candidates"]["status"] == "candidate").all()
    ):
        raise AssertionError("candidates.parquet contains non-candidate")
    if (
        len(frames["conflicts"])
        and not (frames["conflicts"]["status"] == "conflict").all()
    ):
        raise AssertionError("conflicts.parquet contains non-conflict")

    # Verify release manifest untouched
    after_sha = file_sha256(RELEASE / "manifest.json")
    if after_sha != ctx.release_manifest_sha256:
        raise AssertionError("Release manifest SHA-256 changed during build!")


def build() -> dict[str, Any]:
    ctx = ReleaseContext()
    raw_claims: list[dict[str, Any]] = []

    extractors = [
        ("wikidata_p462", extract_p462),
        ("wikidata_p1419", extract_p1419),
        ("wikidata_service_dates", extract_service_dates),
        ("wikidata_p2048_multi", extract_p2048_multivalued),
        ("fi_vayla", extract_fi_vayla),
        ("ca_ccg_notmar", extract_ca_ccg_notmar),
        ("no_kystverket", extract_no_kystverket),
        ("fr_shom_balisage", extract_fr_shom),
        ("de_bsh", extract_de_bsh),
        ("nl_rws", extract_nl_rws),
        ("fr_merimee", extract_fr_merimee),
        ("uk_hes_scotland", extract_uk_hes),
        ("us_nps_nrhp", extract_us_nrhp),
        ("nps94", extract_nps94),
        ("uscg_heights", extract_uscg_heights),
        ("ca_parks_heritage", extract_ca_parks_heritage),
        ("asia_pacific_registers", extract_asia_pacific_registers),
        ("jcg_history", extract_jcg_history),
        ("flan_census", extract_flan_census),
        ("aus_heritage_curated", extract_aus_heritage_and_curated),
        ("open_holdout_official", extract_open_holdout_official),
        ("pd_chronicles_candidates", extract_pd_chronicles_candidates),
        ("osm_odbl", extract_osm_odbl),
        ("national_nonpermissive", extract_national_nonpermissive),
        ("regional_restricted", extract_regional_restricted),
        ("fabric_nga_quarantine", extract_fabric_nga_quarantine),
    ]
    raw_counts = {}
    for name, fn in extractors:
        got = fn(ctx)
        raw_counts[name] = len(got)
        raw_claims.extend(got)

    buckets = adjudicate_claims(ctx, raw_claims)
    frames = {k: to_claims_frame(v) for k, v in buckets.items()}
    summary = _build_station_summary(ctx, frames)
    _validate_invariants(ctx, frames, summary)

    OUT.mkdir(parents=True, exist_ok=True)
    outputs: dict[str, Any] = {}
    for key, fname in FILE_MAP.items():
        outputs[key] = _atomic_parquet(frames[key], OUT / fname)
    outputs["station_summary"] = _atomic_parquet(
        summary, OUT / "station_summary.parquet"
    )

    perm = frames["usable_permissive"]
    perm_new_all = perm[perm["baseline_relation"].eq("new_vs_all_release")]
    perm_new_core = perm[
        perm["baseline_relation"].isin(
            ["new_vs_all_release", "new_vs_core_present_in_aux", "refines_release"]
        )
    ]
    all_sep_usable = pd.concat(
        [
            frames[k]
            for k in (
                "usable_sharealike",
                "usable_odbl",
                "usable_noncommercial",
                "usable_restricted",
            )
        ],
        ignore_index=True,
    )

    def _agg(df: pd.DataFrame, col: str) -> dict[str, dict[str, int]]:
        if not len(df):
            return {}
        return {
            str(k): {"rows": len(g), "stations": int(g["station_id"].nunique())}
            for k, g in df.groupby(col, sort=True)
        }

    # Stations that previously had ZERO architecture/history core attributes vs after
    base_any_core = (
        ctx.base_height_ids
        | ctx.base_color_ids
        | ctx.base_shape_ids
        | ctx.base_pattern_ids
        | set(ctx.fab_materials)
        | set(ctx.fab_systems)
        | set(ctx.fab_styles)
        | set(ctx.base_first_lit)
        | set(ctx.base_tower_built)
        | set(ctx.base_established)
        | set(ctx.base_fresnel_upgrade)
    )
    base_any_all = (
        base_any_core
        | set(ctx.base_p571)
        | ctx.dc_by_prop["P186"]
        | ctx.dc_by_prop["P149"]
        | ctx.dc_by_prop["P1419"]
        | ctx.dc_by_prop["P9597"]
        | ctx.sc_by_prop["P729"]
        | ctx.sc_by_prop["P576"]
    )
    perm_sids = set(perm["station_id"])
    perm_new_all_sids = set(perm_new_all["station_id"])
    perm_new_core_sids = set(perm_new_core["station_id"])
    # Exclude auxiliary-only metadata (structure_category_official, owner_or_operator) for substantive arch/hist count
    substantive_perm = perm_new_all[
        ~perm_new_all["attribute"].isin(
            ["structure_category_official", "owner_or_operator"]
        )
    ]
    all_sep_new_all_sids = (
        set(
            all_sep_usable.loc[
                all_sep_usable["baseline_relation"].eq("new_vs_all_release"),
                "station_id",
            ]
        )
        if len(all_sep_usable)
        else set()
    )
    all_sep_new_core_sids = (
        set(
            all_sep_usable.loc[
                all_sep_usable["baseline_relation"].isin(
                    [
                        "new_vs_all_release",
                        "new_vs_core_present_in_aux",
                        "refines_release",
                    ]
                ),
                "station_id",
            ]
        )
        if len(all_sep_usable)
        else set()
    )
    sep_tier_net_new: dict[str, dict[str, int]] = {}
    for tier_label, fkey in (
        ("sharealike", "usable_sharealike"),
        ("odbl", "usable_odbl"),
        ("noncommercial", "usable_noncommercial"),
        ("restricted_reference", "usable_restricted"),
    ):
        tdf = frames[fkey]
        tst = set(tdf["station_id"]) if len(tdf) else set()
        tnew = (
            tdf[tdf["baseline_relation"].eq("new_vs_all_release")] if len(tdf) else tdf
        )
        tnew_st = set(tnew["station_id"]) if len(tnew) else set()
        tcore_st = (
            set(
                tdf.loc[
                    tdf["baseline_relation"].isin(
                        [
                            "new_vs_all_release",
                            "new_vs_core_present_in_aux",
                            "refines_release",
                        ]
                    ),
                    "station_id",
                ]
            )
            if len(tdf)
            else set()
        )
        sep_tier_net_new[tier_label] = {
            "rows": len(tdf),
            "stations": len(tst),
            "stations_not_in_permissive": len(tst - perm_sids),
            "new_vs_all_rows": len(tnew),
            "new_vs_all_stations": len(tnew_st),
            "new_vs_all_not_in_permissive_new": len(tnew_st - perm_new_all_sids),
            "new_vs_core_or_refines_stations": len(tcore_st),
        }

    metrics: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "release_version": RELEASE_VERSION,
        "release_manifest_sha256": ctx.release_manifest_sha256,
        "environment": {
            "python": platform.python_version(),
            "pandas": pd.__version__,
            "pyarrow": pyarrow.__version__,
        },
        "universe": {
            "total_release_stations": len(ctx.all_stations),
            "counted_map_stations": len(ctx.map_ids),
            "code_conflict_stations_in_map": len(
                ctx.code_conflict_stations & ctx.map_ids
            ),
            "multi_entity_stations_in_map": len(
                ctx.multi_entity_stations & ctx.map_ids
            ),
            "eligible_ungated_map_stations": len(
                ctx.map_ids - ctx.code_conflict_stations - ctx.multi_entity_stations
            ),
        },
        "raw_extracted_by_module": raw_counts,
        "total_raw_extracted": int(sum(raw_counts.values())),
        "outputs": outputs,
        "headline": {
            "permissive_usable_rows": len(perm),
            "permissive_usable_stations": len(perm_sids),
            "permissive_new_vs_all_release_rows": len(perm_new_all),
            "permissive_new_vs_all_release_stations": len(perm_new_all_sids),
            "permissive_new_vs_all_substantive_stations": int(
                substantive_perm["station_id"].nunique()
            ),
            "permissive_new_vs_core_or_refines_stations": len(perm_new_core_sids),
            "previously_empty_core_stations_filled_permissive": len(
                perm_new_all_sids - base_any_core
            ),
            "previously_empty_all_stations_filled_permissive": len(
                perm_new_all_sids - base_any_all
            ),
            "separated_usable_rows_total": len(all_sep_usable),
            "separated_usable_stations_total": int(
                all_sep_usable["station_id"].nunique()
            )
            if len(all_sep_usable)
            else 0,
            "any_usable_all_tiers_stations": len(
                perm_sids | set(all_sep_usable["station_id"])
            ),
            "any_usable_all_tiers_new_vs_all_stations": len(
                perm_new_all_sids | all_sep_new_all_sids
            ),
            "any_usable_all_tiers_new_vs_core_stations": len(
                perm_new_core_sids | all_sep_new_core_sids
            ),
            "candidates_rows": len(frames["candidates"]),
            "candidates_stations": int(frames["candidates"]["station_id"].nunique()),
            "conflicts_rows": len(frames["conflicts"]),
            "conflicts_stations": int(frames["conflicts"]["station_id"].nunique()),
            "permissive_countries": int(perm["country"].nunique()) if len(perm) else 0,
        },
        "permissive_by_source": _agg(perm, "source"),
        "permissive_new_vs_all_by_source": _agg(perm_new_all, "source"),
        "permissive_by_domain": _agg(perm, "domain"),
        "permissive_new_vs_all_by_domain": _agg(perm_new_all, "domain"),
        "permissive_by_attribute": _agg(perm, "attribute"),
        "permissive_new_vs_all_by_attribute": _agg(perm_new_all, "attribute"),
        "permissive_by_rights_tier": _agg(perm, "rights_tier"),
        "permissive_by_identity_tier": _agg(perm, "identity_tier"),
        "permissive_by_baseline_relation": _agg(perm, "baseline_relation"),
        "permissive_top_countries_new_vs_all": dict(
            sorted(
                {
                    str(k): int(g["station_id"].nunique())
                    for k, g in perm_new_all.groupby("country")
                }.items(),
                key=lambda x: -x[1],
            )[:25]
        ),
        "separated_by_source": _agg(all_sep_usable, "source"),
        "separated_by_rights_tier": _agg(all_sep_usable, "rights_tier"),
        "separated_tier_net_new": sep_tier_net_new,
        "candidates_by_reason": _agg(frames["candidates"], "quarantine_reason"),
        "candidates_by_source": _agg(frames["candidates"], "source"),
        "conflicts_by_reason": _agg(frames["conflicts"], "quarantine_reason"),
        "conflicts_by_source": _agg(frames["conflicts"], "source"),
        "net_increments_permissive": _compute_net_increments(ctx, perm),
        "linker_stats": ctx.validation_stats,
        "input_files_count": len(ctx.input_hashes),
        "input_hashes": dict(sorted(ctx.input_hashes.items())),
    }

    metrics_path = OUT / "metrics.json"
    tmp_m = metrics_path.with_suffix(".json.part")
    tmp_m.write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    tmp_m.replace(metrics_path)

    # Write SHA256SUMS for every file in OUT except SHA256SUMS itself
    sum_lines = []
    for p in sorted(OUT.iterdir()):
        if p.is_file() and p.name != "SHA256SUMS" and not p.name.endswith(".part"):
            sum_lines.append(f"{file_sha256(p)}  {p.name}")
    sums_path = OUT / "SHA256SUMS"
    sums_path.write_text("\n".join(sum_lines) + "\n", encoding="utf-8")

    print(
        json.dumps(
            {
                "headline": metrics["headline"],
                "outputs": {
                    k: {fk: fv for fk, fv in v.items() if fk != "sha256"}
                    for k, v in outputs.items()
                },
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return metrics


if __name__ == "__main__":
    build()
