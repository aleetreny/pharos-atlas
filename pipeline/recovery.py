"""Validate and resume the frozen category shortlist of version 0.5.3."""

import json
from pathlib import Path
from urllib.parse import urlsplit

import pandas as pd

from .sources import RAW, sha
from .triage import pool
from .wikimedia_http import lock, media

TARGETS = Path("research/validation/recovery_053_targets.csv")
VOTES = TARGETS.with_name("recovery_053.csv")
FOLDER = RAW / "commons/thumbs"


def cohort():
    targets = pd.read_csv(TARGETS)
    eligible = pool()
    keys = ["sha1", "qid", "rank"]
    t = targets.merge(eligible[eligible.origin.eq("P373")], on=keys, validate="1:1")
    if (
        len(t) != len(targets)
        or not t.station_id.is_unique
        or not t.sha1.equals(targets.sha1)
        or not (t.dated_first_light | t.tower | t.listed).all()
    ):
        raise ValueError("Changed category targets")
    return t


def retrieve():
    with lock("media.lock"):
        for row in cohort().itertuples():
            if urlsplit(row.thumburl).hostname not in {
                "upload.wikimedia.org",
                "thumb.wikimedia.org",
            }:
                raise ValueError("Unexpected origin")
            f = FOLDER / (row.sha1 + ".img")
            if not f.exists():
                staged = FOLDER.parent / "recovery_053" / f.name
                if staged.exists():
                    meta = json.loads(staged.with_suffix(".img.meta.json").read_bytes())
                    if meta["url"] != row.thumburl or sha(staged) != meta["sha256"]:
                        raise ValueError(staged)
                    from .sources import write

                    write(f.with_suffix(".img.meta.json"), {**meta, "path": str(f)})
                    f.write_bytes(staged.read_bytes())
                else:
                    media((row, f))
            info = json.loads(f.with_suffix(".img.meta.json").read_bytes())
            if info["url"] != row.thumburl or sha(f) != info["sha256"]:
                raise ValueError(f)


def extend_gallery(ranked):
    """Append only the preselected alternatives whose independent decisions are already fixed."""
    from .encyclopedia import screen_gallery

    rows = pd.read_csv(VOTES)
    t = cohort()
    if not rows.sha1.equals(t.sha1) or any(
        sha(FOLDER / (r.sha1 + ".img")) != r.thumb_sha256 for r in rows.itertuples()
    ):
        raise ValueError("Not the reviewed cohort")
    old = pd.read_csv(VOTES.with_name("gallery.csv"))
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
    combined.to_csv(VOTES.with_name("gallery.csv"), index=False)


if __name__ == "__main__":
    retrieve()
