"""Observed support for dating, keeping share-alike records and modern optics separate."""

import pandas as pd

from .episodes import CANONICAL
from .maritime_screen import classify
from .nearby import UNIT, join
from .sources import OUT, sha, write

SHOM = OUT / "maritime/isolated_restricted_or_copyleft.parquet"


def shom(stations):
    pool = pd.read_parquet(SHOM)
    # Prefer the direct source. Do not append EMODnet copies or include year of survey.
    r = pool[
        pool.source_id.eq("fr_shom_wrecks")
        & pool.is_canonical_in_cluster
        & ~pool.is_ukho_derived
        & pool.loss_year.between(1800, 1913)
        & pool.has_valid_coords
        & pool.date_type.eq("event_loss")
    ].copy()
    if (
        not r.license.eq("CC-BY-SA-4.0").all()
        or r.duplicate_cluster_id.duplicated().any()
        or not r.position_uncertainty_m_est.gt(0).all()
    ):
        raise ValueError("Check SHOM licence and sampling frame")
    # Remove non-comparable causes and uncertain event years before computing any windows.
    # These filters do not certify that the remaining losses are navigational accidents.
    notes = r.description_snippet.fillna("")
    exclusion = notes.str.contains(
        r"(?i)exercice[s]? de tir|volontairement|par la corvette|par le vaisseau anglais|nuée ardente"
        r"|en 1912 ou en 1913|vers 1910"
    )
    excluded = int(exclusion.sum())
    r = r[~exclusion].copy()
    if not all(
        str(int(y)) in t for y, t in zip(r.loss_year, notes[~exclusion], strict=True)
    ):
        raise ValueError("Year missing from primary description")
    r["reference_id"] = r.record_uid
    r["kind"] = "wreck_physical"
    r["coincident"] = r.duplicated(["lat", "lon"], keep=False)
    r["causal_eligible"] = False
    links = join(r, stations[stations.has_coordinates & stations.count_default])
    optics, receipts = classify(links, r)
    keep = "reference_id source_id source_name source_record_id source_url raw_sha256 license loss_year loss_month loss_day loss_date_precision cause_harmonized is_night_mentioned is_day_mentioned has_fog_mention position_uncertainty_class position_uncertainty_m_est coincident causal_eligible".split()
    return (
        r[keep],
        links.drop(columns=["kind", "azimuth_deg"]),
        optics,
        receipts,
        excluded,
    )


def panel(stations, losses, pairs, context):
    if (
        losses.causal_eligible.any()
        or context.historical_exposure.notna().any()
        or pairs.duplicated(["station_id", "reference_id"]).any()
        or not losses.reference_id.is_unique
        or not pairs.reference_id.isin(losses.reference_id).all()
        or not pairs.distance_m.between(0, 15 * UNIT).all()
    ):
        raise ValueError("Invalid support input")
    # The older station_losses file carries candidate dates. Discard those fields before joining.
    keys = ["station_id", "reference_id"]
    nearby = pairs[keys + ["distance_m"]].merge(
        losses[
            [
                "reference_id",
                "loss_year",
                "cause_harmonized",
                "source_id",
                "position_uncertainty_m_est",
                "coincident",
                "position_uncertainty_class",
                "is_night_mentioned",
                "is_day_mentioned",
                "has_fog_mention",
            ]
        ],
        on="reference_id",
        validate="m:1",
    )
    if context.duplicated(["light_id", "reference_id"]).any():
        raise ValueError("Duplicate light")
    stable = context[
        context.stable_terrain
        & context.stable_sector
        & context.all_in_clear_sector
        & context.modern_state.isin(["open", "shadow"])
    ]
    # One loss per station and event. Multiple modern lights must agree on the terrain class.
    optical = (
        stable.groupby(keys)
        .modern_state.agg(lambda g: g.iloc[0] if g.nunique() == 1 else "mixed")
        .rename("stable_modern_state")
        .reset_index()
    )
    nearby = nearby.merge(optical, on=keys, how="left", validate="1:1")
    nearby["precise_modern"] = (
        nearby.stable_modern_state.isin(["open", "shadow"])
        & ~nearby.coincident
        & nearby.position_uncertainty_m_est.le(500)
        & nearby.position_uncertainty_class.ne("named_place_centroid")
    )
    out = []
    for kind, target in CANONICAL.items():
        facts = stations.loc[
            stations.count_default & ~stations.code_conflict & stations[target].notna(),
            ["station_id", target, target + "_claim_id"],
        ].rename(columns={target: "episode_year", target + "_claim_id": "claim_id"})
        facts["episode"] = kind
        out.append(nearby.merge(facts, on="station_id", validate="m:1"))
    events = pd.concat(out, ignore_index=True)
    events["relative_year"] = events.loss_year - events.episode_year
    events["treatment_eligible"] = False
    return events.sort_values(
        ["station_id", "episode", "relative_year", "reference_id"]
    ).reset_index(drop=True)


def screen(frame):
    def overlap(g):
        key = ["station_id", "source_id"]
        before = g[g.relative_year.lt(0)].groupby(key).size()
        after = g[g.relative_year.gt(0)].groupby(key).size()
        return int(len(before.index.intersection(after.index)))

    output = {}
    for kind in CANONICAL:
        t = frame[frame.episode.eq(kind)]
        counts = []
        for radius in (1, 3, 5, 10, 15):
            for width in (5, 10, 20):
                v = t[
                    t.distance_m.le(radius * UNIT)
                    & t.relative_year.abs().between(1, width)
                ]
                counts.append(
                    dict(
                        nm=radius,
                        years=width,
                        pairs=len(v),
                        pre=int(v.relative_year.lt(0).sum()),
                        post=int(v.relative_year.gt(0).sum()),
                        both=overlap(v),
                        outside_spike=overlap(v[~v.relative_year.between(-5, -1)]),
                        precise_modern_both=overlap(v[v.precise_modern]),
                        grounding_both=overlap(
                            v[v.cause_harmonized.eq("stranding_or_grounding")]
                        ),
                        strict_both=overlap(
                            v[
                                v.precise_modern
                                & v.cause_harmonized.eq("stranding_or_grounding")
                                & ~v.relative_year.between(-5, -1)
                            ]
                        ),
                    )
                )
        output[kind] = dict(
            pairs=len(t),
            losses=t.reference_id.nunique(),
            stations=t.station_id.nunique(),
            stable_modern=int(t.stable_modern_state.isin(["open", "shadow"]).sum()),
            precise_modern=int(t.precise_modern.sum()),
            explicit_day_or_night_mentions=int(
                (t.is_night_mentioned | t.is_day_mentioned).sum()
            ),
            fog_mentions=int(t.has_fog_mention.sum()),
            windows=counts,
        )
    return output


def build(root):
    station_file = root / "global/stations.parquet"
    stations = pd.read_parquet(station_file)
    for name in ("maritime", "shom"):
        side = root / "separate" / name
        if name == "maritime":
            losses, pairs, ctx = [
                pd.read_parquet(side / (k + ".parquet"))
                for k in ("losses", "station_losses", "optical_context")
            ]
            inputs = {}
        else:
            side.mkdir(parents=True, exist_ok=True)
            losses, pairs, ctx, receipts, excluded = shom(stations)
            inputs = {
                "raw_pool_sha256": sha(SHOM),
                "grid_count": len(receipts),
                "excluded": excluded,
            }
            for k, t in [
                ("losses", losses),
                ("station_losses", pairs),
                ("optical_context", ctx),
            ]:
                t.to_parquet(side / (k + ".parquet"), compression="zstd", index=False)
        links = panel(stations, losses, pairs, ctx)
        path = side / "episode_links.parquet"
        links.to_parquet(path, compression="zstd", index=False)
        report = dict(
            stations_sha256=sha(station_file),
            links_sha256=sha(path),
            **inputs,
            records=len(losses),
            pairs=len(pairs),
            context_rows=len(ctx),
            screen=screen(links),
            estimable=False,
            estimate=None,
            traffic_observed=False,
            historical_exposure_observed=False,
            reasons=[
                "missing traffic by time and location",
                "no verified historical grids",
                "weather mentions are not measured exposure",
                "cointerventions not ruled out",
            ],
        )
        write(side / "episode_support.json", report)
