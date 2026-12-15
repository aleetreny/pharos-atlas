"""Validate and resume the frozen category shortlist of version 0.5.3."""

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
}


def paths(name):
    folder = Path("research/validation")
    return folder / (name + "_targets.csv"), folder / (name + ".csv")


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
        or not (
            t.dated_first_light | t.tower | t.listed | t.get("playable", False)
        ).all()
    ):
        raise ValueError("Changed category targets")
    return t


def replay_selection(eligible, members, sites, assets, hero, encoded):
    """Rebuild each sampling frame from the pre-round inventory without using predicted scores."""
    q = members[members.entity_id.str.startswith("wd:")].copy()
    q["qid"] = q.entity_id.str.removeprefix("wd:")
    q = q[["qid", "station_id"]]
    fixed = sites[
        sites.count_default & sites.has_coordinates & ~sites.code_conflict
    ].copy()
    fixed = fixed[
        ["station_id", "country", "year_tower_built", "year_first_lit"]
    ].merge(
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
        for name in ROUNDS
    }
    future = set().union(*(set(d.sha1) for d in targets.values()))
    if not future <= encoded or len(future) != sum(len(d) for d in targets.values()):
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
        elif name == "recovery_054":
            x["within_country"] = x.groupby(
                ["priority", "playable", "country"], dropna=False
            ).cumcount()
            y = x.sort_values(
                ["priority", "playable", "within_country", "rank", "sha1"],
                ascending=[False, False, True, True, True],
            ).head(ROUNDS[name][0])
        else:
            raise ValueError("Unspecified sampling")
        pd.testing.assert_frame_equal(
            y[t.columns].reset_index(drop=True), t, check_dtype=False
        )
        future -= set(t.sha1)
    return counts


def retrieve(name):
    with lock("media.lock"):
        for row in cohort(name).itertuples():
            if urlsplit(row.thumburl).hostname not in {
                "upload.wikimedia.org",
                "thumb.wikimedia.org",
            }:
                raise ValueError("Unexpected origin")
            f = FOLDER / (row.sha1 + ".img")
            if not f.exists():
                staged = FOLDER.parent / name / f.name
                if staged.exists():
                    meta = json.loads(staged.with_suffix(".img.meta.json").read_bytes())
                    if meta["url"] != row.thumburl or sha(staged) != meta["sha256"]:
                        raise ValueError(staged)
                    write(f.with_suffix(".img.meta.json"), {**meta, "path": str(f)})
                    f.write_bytes(staged.read_bytes())
                else:
                    media((row, f))
            info = json.loads(f.with_suffix(".img.meta.json").read_bytes())
            if info["url"] != row.thumburl or sha(f) != info["sha256"]:
                raise ValueError(f)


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
    retrieve(parser.parse_args().name)
