"""Loss and logbook support by station, episode and window. No imputation of zero risk."""

import json
import pandas as pd

from .episodes import CANONICAL
from .shipweather import LIGHT
from .sources import sha


def windows(stations, losses, reports):
    """Keep every dated site in the target period, including sites with no observations."""
    parts = []
    for event, column in CANONICAL.items():
        sites = stations.loc[
            stations.count_default
            & ~stations.code_conflict
            & stations[column].between(1800, 1913),
            ["station_id", "has_coordinates", column, column + "_claim_id"],
        ].rename(columns={column: "episode_year", column + "_claim_id": "claim_id"})
        sites["episode"] = event
        parts.append(sites)
    episodes = pd.concat(parts, ignore_index=True).set_index(
        "claim_id", verify_integrity=True
    )
    if episodes.index.hasnans or reports.duplicated(["station_id", "year"]).any():
        raise ValueError("Invalid logbook or event key")
    active = losses.loc[losses.episode_year.between(1800, 1913)].copy()
    if (
        not active.claim_id.isin(episodes.index).all()
        or not active.station_id.eq(active.claim_id.map(episodes.station_id)).all()
        or not active.episode_year.eq(active.claim_id.map(episodes.episode_year)).all()
        or active.duplicated(["claim_id", "reference_id"]).any()
    ):
        raise ValueError("Stale or repeated loss")
    active["precise_grounding"] = active.precise_modern & active.cause_harmonized.eq(
        "stranding_or_grounding"
    )
    logs = reports.merge(
        episodes.reset_index()[["station_id", "episode_year", "claim_id"]],
        on="station_id",
    )
    logs["relative_year"] = logs.year - logs.episode_year
    result = []
    for width in (10, 20):
        for omit in (0, 5):
            w = episodes.assign(years=width, omit_pre=omit)
            # Calendar availability is an upper bound, never proof of annual observation.
            w["calendar_pre"] = (w.episode_year - 1800 - omit).clip(0, width - omit)
            w["calendar_post"] = (1913 - w.episode_year).clip(0, width)
            frames, paired = [], []
            for suffix, start, end in (("pre", -width, -1 - omit), ("post", 1, width)):
                obs = logs[logs.relative_year.between(start, end)]
                loss = active[active.relative_year.between(start, end)]
                frames.append(loss)
                for k, t in [
                    ("reports", obs),
                    ("vv", obs[obs.vv_valid.gt(0)]),
                    ("moving", obs[obs.moving.gt(0)]),
                    ("moving_vv", obs[obs.moving_vv.gt(0)]),
                ]:
                    w[k + "_years_" + suffix] = (
                        t.groupby("claim_id").size().reindex(w.index, fill_value=0)
                    )
                w["four_regimes_" + suffix] = (
                    obs.groupby("claim_id")[LIGHT]
                    .sum()
                    .gt(0)
                    .all(axis=1)
                    .reindex(w.index, fill_value=False)
                )
                w["loss_records_" + suffix] = (
                    loss.groupby("claim_id").size().reindex(w.index, fill_value=0)
                )
                joint = loss.merge(
                    obs[["claim_id", "year"]],
                    left_on=["claim_id", "loss_year"],
                    right_on=["claim_id", "year"],
                    validate="m:1",
                )
                paired.append(joint)
                w["joint_years_" + suffix] = (
                    joint.groupby("claim_id")
                    .loss_year.nunique()
                    .reindex(w.index, fill_value=0)
                )
            for field, parts_by_side in [
                ("common_sources", frames),
                ("joint_year_sources", paired),
                ("precise_grounding_sources", [t[t.precise_grounding] for t in frames]),
            ]:
                sources = [
                    t[["claim_id", "source_id"]].drop_duplicates()
                    for t in parts_by_side
                ]
                shared = sources[0].merge(
                    sources[1], on=["claim_id", "source_id"], validate="1:1"
                )
                w[field] = (
                    shared.groupby("claim_id").size().reindex(w.index, fill_value=0)
                )
            result.append(w.reset_index())
    return (
        pd.concat(result, ignore_index=True)
        .sort_values(["claim_id", "years", "omit_pre"])
        .reset_index(drop=True)
    )


def stage(root):
    path = root / "separate/shiplogs/series.parquet"
    reports = pd.read_parquet(path)
    stations = pd.read_parquet(root / "global/stations.parquet")
    summary = {}
    for group in ("maritime", "shom"):
        folder = root / "separate" / group
        source = folder / "episode_links.parquet"
        audit = json.loads((folder / "episode_support.json").read_text())
        if (
            audit["links_sha256"] != sha(source)
            or audit["estimable"]
            or audit["traffic_observed"]
        ):
            raise ValueError("Unexpected support result")
        w = windows(stations, pd.read_parquet(source), reports)
        # Independent agreement with the aggregate loss-only screen, including the omitted years.
        for key, part in w.groupby(["episode", "years", "omit_pre"]):
            event, width, omit = key
            (entry,) = [
                x
                for x in audit["screen"][event]["windows"]
                if x["years"] == width and x["nm"] == 15
            ]
            if part.common_sources.sum() != entry[
                "outside_spike" if omit else "both"
            ] or (
                omit and part.precise_grounding_sources.sum() != entry["strict_both"]
            ):
                raise ValueError("Loss support mismatch")
        out = folder / "support_windows.parquet"
        w.to_parquet(out, compression="zstd", index=False)
        summary[group] = dict(
            path=out.relative_to(root).as_posix(),
            sha256=sha(out),
            episodes=w.claim_id.nunique(),
            source_sha256=sha(source),
            shiplogs_sha256=sha(path),
            traffic_observed=False,
            historical_exposure=None,
        )
    return summary
