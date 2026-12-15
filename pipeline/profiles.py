"""Segment towers, retain raw masks for quality control and measure apparent profile only."""

import argparse, json
from .accelerator import run, PACKAGES
from .sources import RAW, OUT, sha, write

ROOT = OUT / "profiles"
MODELS = [
    ["IDEA-Research/grounding-dino-tiny", "a2bb814dd30d776dcf7e30523b00659f4f141c71"],
    ["facebook/sam-vit-base", "70c1a07f894ebb5b307fd9eaaee97b9dfc16068f"],
]
PROMPT = "lighthouse tower."


def detect(payload):
    import time, io
    import numpy as np
    import torch
    from transformers import (
        AutoProcessor,
        AutoModelForZeroShotObjectDetection,
        SamModel,
        SamProcessor,
    )
    from PIL import Image, ImageOps

    start = time.monotonic()
    processors = []
    models = []
    for (key, rev), p, m in zip(
        payload["models"],
        [AutoProcessor, SamProcessor],
        [AutoModelForZeroShotObjectDetection, SamModel],
    ):
        processors.append(p.from_pretrained(key, revision=rev))
        models.append(m.from_pretrained(key, revision=rev).to("cuda").eval())
    det, seg = processors
    with torch.inference_mode():
        data = payload["items"]
        for idx in range(0, len(data), 16):
            if time.monotonic() - start > payload["limit"]:
                break
            part = []
            for k, body in data[idx : idx + 16]:
                img = ImageOps.exif_transpose(Image.open(io.BytesIO(body))).convert(
                    "RGB"
                )
                w, h = img.size
                record = dict(sha1=k, w=w, h=h)
                part.append(record)
                d = det(images=img, text=payload["prompt"], return_tensors="pt").to(
                    "cuda"
                )
                result = det.post_process_grounded_object_detection(
                    models[0](**d),
                    d.input_ids,
                    threshold=0.25,
                    text_threshold=0.20,
                    target_sizes=[(h, w)],
                )[0]
                if not len(result["scores"]):
                    continue
                i = result["scores"].argmax().item()
                box = result["boxes"][i].cpu().tolist()
                s = seg(images=img, input_boxes=[[box]], return_tensors="pt").to("cuda")
                logits = models[1](**s)
                masks = seg.image_processor.post_process_masks(
                    logits.pred_masks.cpu(),
                    s["original_sizes"].cpu(),
                    s["reshaped_input_sizes"].cpu(),
                )[0][0]
                rank = logits.iou_scores[0, 0].argmax().item()
                mask = masks[rank].numpy()
                record.update(
                    box=box,
                    score=float(result["scores"][i]),
                    quality=float(logits.iou_scores[0, 0, rank]),
                    mask=np.packbits(mask).tobytes(),
                )
            print(idx + len(part), len(data), time.monotonic() - start, flush=True)
            yield part


def candidates():
    import pandas as pd

    h = pd.read_parquet(OUT / "hybrid/hero_candidates.parquet")
    t = pd.read_parquet(OUT / "global/tower_observations.parquet")
    h = h[
        h.license_complete & h.station_id.isin(t.loc[~t.conflict, "station_id"])
        | h.station_id.isin(["wd:Q2508238", "wd:Q4286384"])
    ].copy()
    if not h.license_complete.all():
        raise ValueError("Missing image rights")
    h["control"] = h.station_id.isin(["wd:Q2508238", "wd:Q4286384"])
    return h.sort_values(["control", "sha1"], ascending=[False, True])


def launch(job, pilot, limit):
    if not job.startswith("outline-"):
        raise ValueError("Unexpected task")
    d = candidates()
    known = {f.stem for f in ROOT.glob("outline-*/*.json") if f.name != "request.json"}
    items = []
    hashes = {}
    for k in d.loc[~d.sha1.isin(known), "sha1"].head(20 if pilot else limit):
        path = RAW / "commons/thumbs" / (k + ".img")
        hashes[k] = sha(path)
        if (
            hashes[k]
            != json.loads(path.with_suffix(".img.meta.json").read_text())["sha256"]
        ):
            raise ValueError("Image hash drift")
        items.append((k, path.read_bytes()))
    if not items:
        raise ValueError("No unseen inputs")
    target = ROOT / job
    target.mkdir(exist_ok=False, parents=True)
    write(target / "request.json", dict(models=MODELS, prompt=PROMPT, sha256=hashes))
    pos = 0

    def consume(part):
        nonlocal pos
        for r in part:
            k = r["sha1"]
            if items[pos][0] != k:
                raise ValueError("Task mismatch")
            path = target / (k + ".bin")
            if "mask" in r:
                path.write_bytes(r.pop("mask"))
                r["mask_sha256"] = sha(path)
            write(target / (k + ".json"), r)
            pos += 1
        return len(part)

    timeout = 670 if pilot else 1450
    total = run(
        job,
        "vision",
        detect,
        dict(items=items, models=MODELS, prompt=PROMPT, limit=timeout - 100),
        packages=PACKAGES,
        timeout=timeout,
        pilot=pilot,
        consume=consume,
    )
    print("Completed", total, len(items))


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("job")
    a.add_argument("--batch", action="store_true")
    a.add_argument("--limit", type=int, default=1800)
    args = a.parse_args()
    launch(args.job, not args.batch, args.limit)
