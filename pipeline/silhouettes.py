"""Measurement of projected outlines. Never use apparent width as a survey measurement."""

import json
from pathlib import Path
import cv2
import numpy as np
import pandas as pd
from .profiles import ROOT, MODELS, PROMPT, candidates
from .sources import OUT, RAW, sha, write
from .dimensions import CAPE, BODIE

# Visual inspection of the first 20 segmentation masks before thresholding.
PILOT_PARTIAL = {4, 5, 7, 9, 10, 12, 13, 15, 16}


def boundary(mask):
    """Main connected region and its simplified exterior, in the frame of the source image."""
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), 8)
    if len(stats) < 2:
        return None
    label = 1 + np.argmax(stats[1:, 4])
    x, y, w, h, n = map(int, stats[label])
    if min(h, w) < 2:
        return None
    isolated = (labels == label).astype(np.uint8)
    paths, _ = cv2.findContours(isolated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    pts = cv2.approxPolyDP(
        max(paths, key=cv2.contourArea), max(0.65, 0.0015 * h), True
    ).reshape(-1, 2)
    if len(pts) < 3:
        return None
    xy = pts.astype(float)
    xy[:, 0] = (xy[:, 0] - (x + (w - 1) / 2)) / (h - 1)
    xy[:, 1] = (y + h - 1 - xy[:, 1]) / (h - 1)
    # Re-normalise to avoid dropping vertical extremes when simplifying.
    extent = np.ptp(xy[:, 1])
    if extent <= 0:
        return None
    xy[:, 1] = (xy[:, 1] - xy[:, 1].min()) / extent
    ratio = (w - 1) / (h - 1)
    edges = bool(min(x, y, mask.shape[0] - y - h, mask.shape[1] - x - w) < 2)
    rows = isolated[y : y + h, x : x + w]
    widths = w - np.argmax(rows, axis=1) - np.argmax(rows[:, ::-1], axis=1)
    med = float(np.median(widths[int(0.28 * h) : int(0.72 * h)]))
    foot = float(np.median(widths[int(0.90 * h) :]))
    return dict(
        height_px=h,
        width_px=w,
        apparent_ratio=ratio,
        edge=edges,
        connected=float(n / mask.sum()),
        occupied=n / (w * h),
        base_ratio=foot / max(1, med),
        xy_height_units=np.round(xy, 6).tolist(),
    )


def assess(z, r):
    if z is None:
        return "empty"
    if r["score"] < 0.45 or r["quality"] < 0.85:
        return "detector"
    if z["edge"] or z["height_px"] < 115:
        return "crop_or_small"
    if z["connected"] < 0.98 or z["occupied"] < 0.43:
        return "occluded_or_openwork"
    if not (0.075 <= z["apparent_ratio"] <= 0.65 and 0.75 <= z["base_ratio"] <= 2.2):
        return "proportions"
    return "screened"


def observations():
    seen = set()
    for request in sorted(ROOT.glob("outline-*/request.json")):
        f = json.loads(request.read_bytes())
        if f["prompt"] != PROMPT or f["models"] != MODELS:
            raise ValueError("Model drift")
        for i, (key, digest) in enumerate(f["sha256"].items()):
            path = request.parent / (key + ".json")
            if not path.exists():
                continue
            r = json.loads(path.read_bytes())
            if (
                key in seen
                or r["sha1"] != key
                or sha(RAW / "commons/thumbs" / (key + ".img")) != digest
            ):
                raise ValueError("Image provenance")
            seen.add(key)
            z = None
            if "mask_sha256" in r:
                m = path.with_suffix(".bin")
                if sha(m) != r["mask_sha256"]:
                    raise ValueError("Mask digest")
                bits = np.unpackbits(
                    np.frombuffer(m.read_bytes(), dtype=np.uint8), count=r["h"] * r["w"]
                )
                z = boundary(bits.reshape(r["h"], r["w"]))
            pilot = request.parent.name == "outline-01"
            status = assess(z, r)
            yield dict(
                **r,
                **(z or {}),
                job=request.parent.name,
                thumb_sha256=digest,
                auto_status=status,
                status="pilot_partial" if pilot and i in PILOT_PARTIAL else status,
                review=("partial" if i in PILOT_PARTIAL else "outline_candidate")
                if pilot
                else "unreviewed",
            )


def compare(data, folder=Path("research/validation")):
    from .classify import measures

    sample = pd.read_csv(folder / "outline_sample.csv")
    reviews = pd.read_csv(folder / "outline_review.csv")
    if (
        len(sample) != 512
        or not sample.sha1.is_unique
        or set(sample.sha1) != set(reviews.sha1)
        or not reviews.verdict.isin(
            ["complete", "partial", "uncertain", "wrong", "missing"]
        ).all()
    ):
        raise ValueError("Incomplete outline review")
    # Validate the entire frozen sample even if a later category changes the primary image.
    d = sample.merge(reviews, on="sha1", validate="1:1").merge(
        data, on="sha1", validate="1:1"
    )
    if len(d) != len(sample) or d.job.eq("outline-01").any():
        raise ValueError("Missing or reused outline pilot")
    stats = measures(d.verdict.eq("complete"), d.auto_status.eq("screened"))
    stats.update(
        by_verdict=d.verdict.value_counts().to_dict(),
        by_status=pd.crosstab(d.verdict, d.auto_status).to_dict(),
        review_sha256=sha(folder / "outline_review.csv"),
    )
    return reviews.set_index("sha1").verdict, stats


def conditional_reviews(data, verdict, folder=Path("research/validation")):
    """Review the screened remainder separately. It cannot estimate recall."""
    groups = [verdict]
    reports = {}
    for key in ("east", "west"):
        sample = folder / f"outline_{key}_sample.csv"
        path = folder / f"outline_{key}.csv"
        keys = pd.read_csv(sample)
        reviews = pd.read_csv(path)
        check = keys.merge(
            data[["sha1", "job", "status"]], on=["sha1", "job"], validate="1:1"
        )
        if (
            len(check) != 437
            or not check.status.eq("screened").all()
            or not keys.sha1.equals(reviews.sha1)
            or not reviews.verdict.isin(
                ["complete", "partial", "uncertain", "wrong", "missing"]
            ).all()
        ):
            raise ValueError(f"Unexpected conditional review: {key}")
        groups.append(reviews.set_index("sha1").verdict)
        reports[key] = dict(
            sample_sha256=sha(sample),
            review_sha256=sha(path),
            verdicts=reviews.verdict.value_counts().to_dict(),
        )
    # Additional decisions on screened cases only, including the development pilot.
    followup = folder / "outline_followup.csv"
    keys = ["sha1", "job", "mask_sha256", "thumb_sha256"]
    read = pd.read_csv(followup)
    check = read.merge(data[keys + ["status"]], on=keys, validate="1:1")
    if (
        len(check) != len(read)
        or not check.status.eq("screened").all()
        or not read.verdict.isin(["complete", "partial", "wrong", "uncertain"]).all()
    ):
        raise ValueError("Supplementary silhouette or mask changed")
    groups.append(read.set_index("sha1").verdict)
    reports["followup"] = dict(
        review_sha256=sha(followup),
        verdicts=read.verdict.value_counts().to_dict(),
        by_job=pd.crosstab(read.job, read.verdict).to_dict(orient="index"),
        benchmark=False,
    )
    return pd.concat(groups, verify_integrity=True), reports


def build(conditional=True):
    refs = pd.read_parquet(OUT / "global/tower_observations.parquet")
    refs = (
        refs[~refs.conflict]
        .sort_values(["basis", "record_id"])
        .drop_duplicates("station_id")
    )
    t = candidates().merge(
        refs[["station_id", "basis", "dimension_mm", "record_id"]],
        on="station_id",
        validate="1:1",
        how="left",
    )
    data = pd.DataFrame(observations())
    verdict, stats = compare(data)
    supplemental = {}
    if conditional:
        verdict, supplemental = conditional_reviews(data, verdict)
    data["review"] = data.sha1.map(verdict).fillna(data.review)
    t = t.merge(data, on="sha1", validate="1:1", how="left")
    if t.status.isna().any():
        raise ValueError(f"Missing {t.status.isna().sum()} silhouettes")
    t["height_anchor_mm"] = t.dimension_mm.astype(float)
    t["anchor_basis"] = t.basis
    sources = json.loads((OUT / "global/measured.json").read_bytes())["observations"]
    checks = []
    for r in sources:
        idx = t.station_id.eq(r["station_id"])
        if idx.sum() != 1:
            raise ValueError("Missing control")
        cape = r["station_id"] == CAPE
        if not cape and r["station_id"] != BODIE:
            raise ValueError("Unexpected control")
        h = r["height_peak_mm" if cape else "height_ventilator_mm"]
        w = r["base_width_mm" if cape else "foundation_diameter_mm"]
        t.loc[idx, "height_anchor_mm"] = h
        t.loc[idx, "anchor_basis"] = "NPS_peak" if cape else "NPS_ventilator"
        apparent = t.loc[idx, "apparent_ratio"].item()
        checks.append(
            dict(
                station_id=r["station_id"],
                apparent=apparent,
                width_to_height=w / h,
                relative_discrepancy=apparent * h / w - 1,
                source=r["url"],
            )
        )
    t["physical_width_known"] = False
    t["orthographic"] = False
    t["basis_note"] = (
        "Apparent outline. Vertical scaling only. Base and peak correspondence unverified."
    )
    t["changes"] = (
        "Foreground segmented and outer contour simplified. Normalised to apparent height."
    )
    code = "sha1 station_id qid Artist Credit Attribution LicenseShortName LicenseUrl UsageTerms descriptionurl url title record_id anchor_basis height_anchor_mm physical_width_known orthographic basis_note changes thumb_sha256 mask_sha256 job review status score quality height_px width_px apparent_ratio xy_height_units".split()
    t.to_parquet(ROOT / "diagnostics.parquet", index=False, compression="zstd")
    ok = t[t.status.eq("screened") & t.height_anchor_mm.gt(0)]
    publish = ok[ok.review.eq("complete")].copy()
    publish[code].to_parquet(ROOT / "outlines.parquet", index=False, compression="zstd")
    report = dict(
        inputs=len(t),
        counts=t.status.value_counts().to_dict(),
        screened=len(ok),
        admitted=len(publish),
        holdout=stats,
        controls=checks,
        models=MODELS,
        prompt=PROMPT,
        conditional_reviews=supplemental,
        n_reviewed=int(ok.sha1.isin(verdict.index).sum()),
        withheld_without_review=int((~ok.sha1.isin(verdict.index)).sum()),
        sha256=sha(ROOT / "outlines.parquet"),
        unverified=True,
    )
    write(ROOT / "report.json", report)
    print(report)


if __name__ == "__main__":
    build()
