"""One attributed option per station. Keep the original selection and workflow boundaries."""

import argparse

import pandas as pd

from ..sources import sha, write
from ..triage import license_ok
from .common import OUT, connect
from .gallery import coordinate_sample, distances

SOURCE = OUT.parent / "photo_extra"
FIELDS = [
    "station_id",
    "qid",
    "origin",
    "sha1",
    "thumb_sha256",
    "requested_title",
    "title",
    "descriptionurl",
    "url",
    "thumburl",
    "mime",
    "width",
    "height",
    "DateTimeOriginal",
    "Credit",
    "Artist",
    "LicenseShortName",
    "UsageTerms",
    "LicenseUrl",
    "Copyrighted",
    "Restrictions",
    "Attribution",
    "decision",
    "reviewer",
    "previously_queued",
    "link_status",
    "link_note",
    "subject_note",
    "camera_gap_m",
    "cohort",
    "review_id",
    "is_hero",
    "human_validated",
    "fallback_p18",
]


def build(fetch=False):
    path = SOURCE / "available.parquet"
    digest = sha(path)
    if (
        digest + "  " + path.name
        not in (SOURCE / "SHA256SUMS").read_text().splitlines()
    ):
        raise ValueError("Changed photo review")
    media = pd.read_parquet(path)
    if (
        not media.license_complete.all()
        or media.is_strict_hero.any()
        or media.human_validated.any()
        or not media.visual_decision.eq("no_obvious_defect").all()
    ):
        raise ValueError("Unsafe photo role")
    media["camera_gap_m"] = distances(media, coordinate_sample(media, fetch))
    far = media.camera_gap_m.gt(5000)
    media["decision"] = "reviewed_exterior"
    media["reviewer"] = media.reviewer_kind
    media["previously_queued"] = False
    media["is_hero"] = False
    q = pd.read_parquet(OUT / "illustrations.parquet")
    q["link_status"] = q.origin.map(
        {"P373": "category_and_title", "P180": "depicts_statement"}
    )
    q["cohort"] = "atlas_extra"
    q["review_id"] = q.sha1
    q["human_validated"] = False
    q["fallback_p18"] = False
    q["link_note"] = None
    q["subject_note"] = None
    review = pd.read_parquet(
        OUT / "image_review.parquet", columns=["sha1", "camera_gap_m"]
    )
    q["camera_gap_m"] = q.sha1.map(review.set_index("sha1").camera_gap_m)
    d = pd.concat([media.loc[~far, FIELDS], q[FIELDS]], ignore_index=True)
    if not license_ok(d).all() or not d.sha1.is_unique or not d.thumb_sha256.is_unique:
        raise ValueError("Incomplete credits or duplicate media")
    d = d.drop_duplicates("station_id").sort_values("station_id").copy()
    d["identity_confirmed"] = False
    db = connect()
    mapped = db.execute("select station_id from mapped where not has_photo").df()
    db.close()
    if not d.station_id.isin(mapped.station_id).all():
        raise ValueError("Photo outside target")
    d.to_parquet(OUT / "photo_options.parquet", index=False, compression="zstd")
    report = {
        "source": str(path),
        "sha256": digest,
        "candidates": len(media),
        "geolocated": int(media.camera_gap_m.notna().sum()),
        "distance_exclusions": media.loc[
            far, ["station_id", "sha1", "camera_gap_m"]
        ].to_dict("records"),
        "selected": len(d),
        "existing_alternative_reviewed": int(d.fallback_p18.sum()),
        "net_new": int((~d.fallback_p18).sum()),
        "by_role": d.decision.value_counts().to_dict(),
        "overlap_stations": len(set(media[~far].station_id) & set(q.station_id)),
    }
    write(OUT / "photo_options.json", report)
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    build(parser.parse_args().fetch)
