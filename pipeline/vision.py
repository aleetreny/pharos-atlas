"""Batched zero-shot triage and full-frame image retrieval on licensed Commons images."""

import argparse
import json
from .sources import RAW, OUT, write, sha
from .accelerator import run, PACKAGES


def encode_photos(images):
    import io
    import time
    from PIL import Image, ImageOps
    import torch
    import torch.nn.functional as F
    from transformers import AutoModel, AutoProcessor, AutoImageProcessor

    labels = [
        "a full lighthouse tower outdoors in daylight",
        "a close-up of a lantern or lens",
        "an interior or a staircase",
        "a sign, plaque or inscription",
        "a map, drawing or document",
        "an old black and white photograph",
        "a portrait or group of people",
        "a very distant, blurred or obstructed view",
        "a buoy or small marine beacon",
        "a sunset, silhouette or night view",
    ]
    models = [
        (
            "google/siglip2-so400m-patch14-384",
            "e8e487298228002f3d8a82e0cd5c8ea9c567f57f",
        ),
        ("facebook/dinov2-large", "47b73eefe95e8d44ec3623f8890bd894b6ea2d6c"),
    ]
    t = time.monotonic()
    frames = []
    out = {}
    errors = []
    for key, raw in images:
        try:
            img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
            img.thumbnail((640, 640))
            frames.append((key, img))
            out[key] = {}
        except (OSError, ValueError):
            errors.append(key)
    with torch.inference_mode():
        for index, (model, rev) in enumerate(models):
            processor = (
                AutoProcessor if index == 0 else AutoImageProcessor
            ).from_pretrained(model, revision=rev)
            net = (
                AutoModel.from_pretrained(
                    model, revision=rev, torch_dtype=torch.bfloat16
                )
                .to("cuda")
                .eval()
            )
            for offset in range(0, len(frames), 12):
                batch = frames[offset : offset + 12]
                opts = (
                    dict(
                        text=labels,
                        padding="max_length",
                        max_length=64,
                        truncation=True,
                    )
                    if index == 0
                    else {}
                )
                inputs = processor(
                    images=[img for k, img in batch], return_tensors="pt", **opts
                ).to("cuda")
                inputs["pixel_values"] = inputs["pixel_values"].to(torch.bfloat16)
                res = net(**inputs)
                values = (
                    res.logits_per_image.float()
                    if index == 0
                    else F.normalize(res.last_hidden_state[:, 0].float(), dim=-1)
                )
                if not torch.isfinite(values).all():
                    raise ValueError("Nonfinite embeddings")
                for (key, _), v in zip(batch, values.cpu().tolist()):
                    out[key]["logits" if index == 0 else "embedding"] = v
            del net
            torch.cuda.empty_cache()
    return dict(
        labels=labels,
        models=models,
        seconds=time.monotonic() - t,
        device=torch.cuda.get_device_name(),
        items=out,
        errors=errors,
    )


def inputs(limit):
    import csv

    done = set()
    for f in (OUT / "vision").glob("enc-*.json"):
        done.update(json.loads(f.read_bytes())["items"])
    with open("research/validation/paired.csv") as fd:
        priority = {r["sha1"] for r in csv.DictReader(fd)}
    files = []
    for p in sorted(
        (RAW / "commons/thumbs").glob("*.img"),
        key=lambda p: (p.stem not in priority, p.stem),
    ):
        if p.stem in done:
            continue
        meta = p.with_name(p.name + ".meta.json")
        if meta.exists() and json.loads(meta.read_text())["sha256"] == sha(p):
            files.append((p.stem, p.read_bytes()))
        if len(files) == limit:
            break
    if not files:
        raise ValueError(f"Only {len(files)} validated images")
    return files


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("job")
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()
    data = inputs(args.limit)
    result = run(
        args.job, "vision", encode_photos, data, packages=PACKAGES, pilot=False
    )
    print(len(result["items"]), result["device"], result["seconds"], result["errors"])
    write(OUT / "vision" / (args.job + ".json"), result)
