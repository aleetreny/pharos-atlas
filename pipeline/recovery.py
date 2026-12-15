"""Validate and resume the frozen, station-level Commons shortlists."""

import json
from pathlib import Path
from urllib.parse import urlsplit

import pandas as pd

from .sources import RAW, sha, write
from .triage import pool
from .wikimedia_http import lock, media

FOLDER = RAW / "commons/thumbs"
ROUNDS = {
    "recovery_053": (
        133,
        "one additional direct P373 file for unserved dated, tower-dated or listed playable stations in 0.5.2",
    ),
    "recovery_054": (
        256,
        "one remaining direct P373 file per unserved site, prioritising documented dates and listed lights then playable lights by country",
    ),
    "recovery_056": (
        614,
        "first remaining P373 file at every unserved non-conflicting mapped station with a dated light, dated tower or three playable scenarios in 0.5.5",
    ),
}
DATE_FRAME = Path("research/validation/dated_stations_055.csv")


def paths(name):
    folder = Path("research/validation")
    return folder / (name + "_targets.csv"), folder / (name + ".csv")


def valid_stratum(name, t):
    priority = t.dated_first_light | t.tower | t.listed | t.get("playable", False)
    return not priority.any() if name == "recovery_057" else priority.all()


def cohort(name):
    targets = pd.read_csv(paths(name)[0], keep_default_na=False, na_values=[""])
    eligible = pool()
    keys = ["sha1", "qid", "rank"]
    t = targets.merge(eligible[eligible.origin.eq("P373")], on=keys, validate="1:1")
    if (
        len(t) != len(targets)
        or not t.station_id.is_unique
        or not t.sha1.equals(targets.sha1)
        or len(t) != ROUNDS[name][0]
        or not valid_stratum(name, t)
    ):
        raise ValueError("Changed category targets")
    return t


def frozen_dates(sites):
    """Keep subsequent discoveries out of the original sampling frame."""
    if (
        sha(DATE_FRAME)
        != "b734381474e5b6926ad1f8bbdd75526bae46787cf7d35e8fc2381fe0372c534c"
    ):
        raise ValueError("Changed pre-recovery dates")
    dates = pd.read_csv(DATE_FRAME)
    fixed = sites.loc[
        sites.count_default & sites.has_coordinates & ~sites.code_conflict
    ].copy()
    if not dates.station_id.isin(fixed.station_id).all():
        raise ValueError("Unresolved historical station")
    return fixed[["station_id", "country"]].merge(
        dates, on="station_id", how="left", validate="1:1"
    )


def replay_selection(eligible, members, sites, assets, hero, encoded):
    """Rebuild each sampling frame from the pre-round inventory without using predicted scores."""
    q = members[members.entity_id.str.startswith("wd:")].copy()
    q["qid"] = q.entity_id.str.removeprefix("wd:")
    q = q[["qid", "station_id"]]
    fixed = frozen_dates(sites).merge(
        assets[["station_id", "example_light_id", "listed_example_light_id"]],
        on="station_id",
        validate="1:1",
    )
    fixed["tower"] = fixed.year_tower_built.notna()
    fixed["dated_first_light"] = fixed.year_first_lit.notna()
    fixed["listed"] = fixed.listed_example_light_id.notna()
    fixed["playable"] = fixed.example_light_id.notna()
    targets = {
        name: pd.read_csv(paths(name)[0], keep_default_na=False, na_values=[""])
        for name in (*ROUNDS, "recovery_057")
    }
    # The complementary frame was frozen but cancelled before encoding.
    held_out = set(targets["recovery_057"].sha1)
    if len(held_out) != 548 or held_out & encoded:
        raise ValueError("Unreleased images in the 0.5.6 gallery")
    future = set().union(*(set(targets[name].sha1) for name in ROUNDS))
    if not future <= encoded or len(future) != sum(
        len(targets[name]) for name in ROUNDS
    ):
        raise ValueError("Missing or repeated submissions")
    category = eligible[eligible.is_category].merge(q, on="qid", validate="m:1")
    counts = {}
    for name, t in targets.items():
        served = hero.loc[~hero.sha1.isin(future), "station_id"]
        x = category[
            ~category.sha1.isin(encoded - future) & ~category.station_id.isin(served)
        ].merge(fixed, on="station_id", validate="m:1")
        x = x.sort_values(["rank", "sha1"]).drop_duplicates("station_id")
        x["priority"] = x.dated_first_light | x.tower | x.listed
        counts[name] = dict(available=len(x), priority=int(x.priority.sum()))
        if name == "recovery_053":
            y = x[x.priority].sort_values(
                ["dated_first_light", "tower", "listed", "sha1"],
                ascending=[False, False, False, True],
            )
        elif name in ("recovery_054", "recovery_056", "recovery_057"):
            x["within_country"] = x.groupby(
                ["priority", "playable", "country"], dropna=False
            ).cumcount()
            y = x.sort_values(
                ["priority", "playable", "within_country", "rank", "sha1"],
                ascending=[False, False, True, True, True],
            )
            if name == "recovery_054":
                y = y.head(ROUNDS[name][0])
            elif name == "recovery_056":
                y = y[y.priority | y.playable]
            else:
                y = y[~(y.priority | y.playable)]
        else:
            raise ValueError("Unspecified sampling")
        pd.testing.assert_frame_equal(
            y[t.columns].reset_index(drop=True), t, check_dtype=False
        )
        # Both complementary strata were frozen together before any scoring.
        if name == "recovery_056":
            continue
        if name == "recovery_057":
            future -= set(targets["recovery_056"].sha1)
        future -= set(t.sha1)
    return counts


def retrieve(name, *, stage=False):
    destination = FOLDER.parent / name if stage else FOLDER
    with lock("media.lock"):
        destination.mkdir(exist_ok=True, parents=True)
        targets = cohort(name)
        for index, row in enumerate(targets.itertuples(), 1):
            if urlsplit(row.thumburl).hostname not in {
                "upload.wikimedia.org",
                "thumb.wikimedia.org",
            }:
                raise ValueError("Unexpected origin")
            f = destination / (row.sha1 + ".img")
            if not f.exists():
                staged = (FOLDER if stage else FOLDER.parent / name) / f.name
                if staged.exists():
                    meta = json.loads(staged.with_suffix(".img.meta.json").read_bytes())
                    if meta["url"] != row.thumburl or sha(staged) != meta["sha256"]:
                        raise ValueError(staged)
                    write(f.with_suffix(".img.meta.json"), {**meta, "path": str(f)})
                    f.write_bytes(staged.read_bytes())
                else:
                    media((row, f))
            info = json.loads(f.with_suffix(".img.meta.json").read_bytes())
            if (
                info["url"] != row.thumburl
                or sha(f) != info["sha256"]
                or info["bytes"] != f.stat().st_size
                or info["license"] != row.LicenseShortName
            ):
                raise ValueError(f)
            if index % 50 == 0 or index == len(targets):
                print(name, index, "of", len(targets), flush=True)


def extend_gallery(ranked, name):
    """Append only the preselected alternatives whose independent decisions are already fixed."""
    from .encyclopedia import screen_gallery

    votes = paths(name)[1]
    rows = pd.read_csv(votes)
    t = cohort(name)
    if not rows.sha1.equals(t.sha1) or any(
        sha(FOLDER / (r.sha1 + ".img")) != r.thumb_sha256 for r in rows.itertuples()
    ):
        raise ValueError("Not the reviewed cohort")
    old = pd.read_csv(votes.with_name("gallery.csv"))
    prior = old[~old.sha1.isin(t.sha1)]
    chosen = ranked[ranked.candidate & ranked.sha1.isin(t.sha1)]
    if (
        not chosen.station_id.is_unique
        or ranked[
            ranked.sha1.isin(prior.loc[prior.decision.eq("no_obvious_defect"), "sha1"])
        ]
        .station_id.isin(t.station_id)
        .any()
    ):
        raise ValueError("Would displace an existing hero")
    entries = rows[rows.sha1.isin(chosen.sha1)]
    combined = pd.concat([prior, entries], ignore_index=True).sort_values("sha1")
    screen_gallery(ranked.copy(), combined)
    combined.to_csv(votes.with_name("gallery.csv"), index=False)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("name", choices=ROUNDS)
    parser.add_argument(
        "--stage",
        action="store_true",
        help="keep downloads outside the active model inputs",
    )
    args = parser.parse_args()
    retrieve(args.name, stage=args.stage)
