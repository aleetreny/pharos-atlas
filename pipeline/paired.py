"""Draw a fixed, source-stratified set of independent P18/description pairs."""

from pathlib import Path
import json
import numpy as np
import pandas as pd
from PIL import Image, ImageOps
from .sources import OUT, RAW, sha

ROOT = OUT / "vision"
THUMB = RAW / "commons/thumbs"
SAMPLE = Path("research/validation/paired.csv")


def colour_available(raw):
    import io

    img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    img.thumbnail((180, 180))
    rgb = np.asarray(img)
    return bool(
        np.mean(np.ptp(rgb, axis=2) > 24) > 0.05
        and np.std(rgb.astype(float).max(axis=2) - rgb.min(axis=2)) > 12
    )


def multichromatic(raw):
    """Conservative extra veto for a single tint, including scanned sepia."""
    import io

    if not colour_available(raw):
        return False
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    img.thumbnail((180, 180))
    a = np.asarray(img, dtype=float).reshape(-1, 3)
    if len(a) < 3:
        return False
    chroma = a[:, :2] - a[:, 2:]
    return bool(np.linalg.eigvalsh(np.cov(chroma.T))[0] > 4.0)


def draw():
    d = pd.read_parquet(OUT / "classified.parquet")
    f = pd.read_parquet(OUT / "commons.parquet")
    pilot = set(json.loads((ROOT / "enc-01.json").read_text())["items"])
    files = {p.stem: p for p in THUMB.glob("*.img") if p.stem not in pilot}
    pair = f[f.origin.eq("P18") & f.sha1.isin(files)].merge(
        d[d.accepted & d.structure.fillna("").str.strip().ne("")], on="qid"
    )
    pair = (
        pair.sort_values(["meters", "record_id", "sha1"])
        .drop_duplicates("sha1")
        .drop_duplicates("qid")
    )
    pair["stratum"] = pair.source + pair.volume.astype(str)
    pair = pair.sort_values("sha1")
    pair["rank"] = pair.groupby("stratum").cumcount()
    pair = pair.sort_values(["rank", "sha1"]).head(500).reset_index(drop=True)
    if len(pair) != 500:
        raise ValueError(f"Only {len(pair)} pairs")

    def verify(key):
        path = files[key]
        assert json.loads(path.with_suffix(".img.meta.json").read_bytes())[
            "sha256"
        ] == sha(path)
        return colour_available(path.read_bytes())

    pair["chromatic"] = pair.sha1.map(verify)
    sample = pair[["qid", "record_id", "sha1", "stratum", "chromatic"]]
    if SAMPLE.exists():
        if not pd.read_csv(SAMPLE).equals(sample):
            raise ValueError("Protected holdout already drawn")
    else:
        sample.to_csv(SAMPLE, index=False)
    print(len(pair), pair.chromatic.sum(), pair.stratum.value_counts().to_dict())


if __name__ == "__main__":
    draw()
