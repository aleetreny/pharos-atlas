"""Train two digit readers only on historical glyph templates. No access to external labels."""

import json
from pathlib import Path
import cv2
import numpy as np
import pandas as pd
from sklearn.svm import SVC
from .sources import OUT, write, sha
from .monthly_corpus import reader
from .cells import read

ROOT = OUT / "research_only/glyphs"
LAYOUT = Path("pipeline/monthly_corpus/layout.csv")


def features(chips, mode):
    # The nearest-template baseline uses unscaled ink and integer translation.
    result = []
    for chip in chips:
        yy, xx = np.where(chip > 0.30)
        if not len(yy):
            raise ValueError("Empty glyph")
        y, x = np.median(yy), np.median(xx)
        if mode == "ink":
            crop = (
                chip[round(y) - 13 : round(y) + 14, round(x) - 9 : round(x) + 10]
                if 13 <= y <= 22 and 9 <= x <= 20
                else chip[4:32, 5:25]
            )
            a = cv2.resize(crop, (12, 18), interpolation=cv2.INTER_AREA).ravel()
        elif mode == "gradient":
            region = chip[:, 4:26]
            a = np.hstack(
                [
                    cv2.resize(z, (10, 16), interpolation=cv2.INTER_AREA).ravel()
                    for z in [np.diff(region, axis=0), np.diff(region, axis=1)]
                ]
            )
        else:
            raise ValueError(mode)
        result.append(a / max(np.linalg.norm(a), 1e-6))
    return np.stack(result)


def fit():
    models = {}
    y, train = zip(*reader.templates())
    train = np.stack(train)
    # Interpolate neither class labels nor digits from the target cohort.
    for mode in ("ink", "gradient"):
        clf = SVC(C=8, gamma=2.0, kernel="rbf").fit(features(train, mode), y)
        models[mode] = clf
    np.savez_compressed(ROOT / "training.npz", chips=train, labels=np.asarray(y))
    return models


def predict():
    ROOT.mkdir(exist_ok=True, parents=True)
    cohort = [q for q in reader.plan() if q["group"] == "external"]
    if set(q["source_volume_id"] for q in cohort) & set(read.SAMPLES.values()):
        raise ValueError("Training leakage")
    models = fit()
    records = []
    specs = reader.layouts()
    for q in cohort:
        fy, p, v = q["fiscal_year"], q["pdf_page"], q["source_volume_id"]
        img = read.raster(v, p, full=True)
        layout = specs[fy, p]
        page = []
        chips = []
        for i, j, (x, y, r, b), pitch in reader.boxes(img, layout):
            tile = read.binary(
                cv2.resize(
                    img[y:b, x:r],
                    (round((r - x) * 40 / pitch), 40),
                    interpolation=cv2.INTER_AREA,
                )
            )
            glyphs = read.split(tile)
            rec = dict(
                fiscal_year=fy,
                pdf_page=p,
                i=i,
                j=j,
                offset=len(chips),
                count=len(glyphs),
                dotted=not glyphs and read.blank(tile, read.leaders(tile)),
            )
            chips.extend(read.features(chip) for _, _, chip in glyphs)
            page.append(rec)
        for mode, model in models.items():
            predictions = model.predict(features(chips, mode))
            for rec in page:
                start, n = rec["offset"], rec["count"]
                rec[mode] = (
                    int("".join(map(str, predictions[start : start + n])))
                    if n
                    else (0 if rec["dotted"] else None)
                )
        records.extend(page)
    target = ROOT / "predicted.parquet"
    pd.DataFrame(records).to_parquet(target, index=False)
    receipt = dict(
        glyphs=sha(ROOT / "training.npz"),
        layout=sha(LAYOUT),
        reader=sha(Path(__file__)),
        prediction=sha(target),
        records=len(records),
        volumes=sorted({q["source_volume_id"] for q in cohort}),
    )
    write(ROOT / "receipt.json", receipt)
    print(receipt)


def fuse(base, ink, gradient, vlm):
    """Two agreeing visual readers required for any change. Never consult arithmetic."""
    votes = [x for x in (ink, gradient, vlm) if pd.notna(x)]
    if pd.notna(base) and base in votes:
        return base
    for n in votes:
        if votes.count(n) >= 2:
            return n
    return base


if __name__ == "__main__":
    predict()
