"""Batched Qwen structured extraction. Independent constrained choice at each position."""

import argparse
import hashlib
import json
from .sources import OUT, RAW, write
from .accelerator import run, PACKAGES

CORE = {
    "base": [
        "unknown",
        "white",
        "red",
        "black",
        "green",
        "yellow",
        "gray",
        "brown",
        "blue",
        "orange",
    ],
    "pattern": [
        "unknown",
        "horizontal bands",
        "vertical stripes",
        "diagonal or spiral",
        "checkerboard",
        "diamonds",
        "other pattern",
    ],
    "shape": [
        "unknown",
        "round or cylindrical",
        "conical",
        "square or rectangular",
        "polygonal",
        "skeletal",
        "pyramidal",
        "house",
    ],
}
DETAIL = {
    "material": ["unknown", "stone", "brick", "concrete", "metal", "wood"],
    "site": [
        "unknown",
        "rock or reef",
        "cliff",
        "sandy beach",
        "pier or jetty",
        "grassland",
        "urban port",
    ],
    "condition": ["unknown", "intact exterior", "visible damage", "ruin"],
    "form": [
        "unknown",
        "masonry tower",
        "prefabricated metal",
        "screw pile",
        "caisson",
        "integrated dwelling",
    ],
}


def predict(task):
    import io, time
    from PIL import Image, ImageOps
    import torch
    import transformers as tr

    visual = task["visual"]
    t = time.monotonic()
    repo, rev = task["model"]
    cls = tr.Qwen2_5_VLForConditionalGeneration if visual else tr.AutoModelForCausalLM
    net = cls.from_pretrained(
        repo, revision=rev, dtype=torch.bfloat16, device_map="cuda"
    ).eval()
    if visual:
        processor = tr.AutoProcessor.from_pretrained(
            repo, revision=rev, min_pixels=56 * 56, max_pixels=448 * 448
        )
        tokenizer = processor.tokenizer
    else:
        tokenizer = tr.AutoTokenizer.from_pretrained(repo, revision=rev)
    tokenizer.padding_side = "left"
    tokens = [tokenizer.encode(" " + c, add_special_tokens=False) for c in "ABCDEFGHIJ"]
    if any(len(v) != 1 for v in tokens):
        raise ValueError("Choice tokens must be singletons")
    groups = task["schema"]
    prompts = {}
    for field, vocab in groups.items():
        prompt = "Marine lighthouse inventory. Extract ONE field from the description of the tower body. Choose A if the property is not given. Do not guess. Ignore the colour of the top, base, trim, lantern, windows, attached building and dayboard.\n"
        if visual:
            prompt = "Examine only the lighthouse tower visible in this photograph. Ignore the lantern, railing, roof and attached buildings. Choose A when unclear, obscured or not visible. Do not guess.\n"
        question = {
            "base": "Main colour of the tower itself",
            "pattern": "Paint pattern on tower. Bands mean horizontal unless specified. Plain, a different coloured top, and missing details all use A",
            "shape": "Tower shape. Round means cylindrical. Octagonal, hexagonal and other many-sided shapes are polygonal. Framework means skeletal",
        }
        prompt += (
            question.get(field, field)
            + "?\n"
            + "\n".join(chr(i + 65) + ") " + s for i, s in enumerate(vocab))
        )
        if not visual:
            examples = [
                ("White round concrete tower; 53.", "B", "A", "B"),
                ("Metal tower, red lantern.", "A", "A", "A"),
                ("Red octagonal tower, white bands; 8.", "C", "B", "E"),
                ("White square tower, black diagonal stripes.", "B", "D", "D"),
                ("Green skeleton tower, white top.", "E", "A", "F"),
                ("Yellow post.", "A", "A", "A"),
            ]
            for example in examples:
                prompt += (
                    "\nDescription: "
                    + example[0]
                    + " Answer: "
                    + example[1 + list(groups).index(field)]
                )
        prompts[field] = prompt + "\nAnswer with one uppercase letter only."
    step = 8 if visual else 64
    data = [
        (k, field, v)
        for k, v in task["items"]
        for field in groups
        if field != "base" or not visual or k in task["allow_colour"]
    ]
    answers = {}
    margins = {}
    with torch.inference_mode():
        for start in range(0, len(data), step):
            batch = data[start : start + step]
            texts, frames = [], []
            for key, field, raw in batch:
                prompt = prompts[field]
                if visual:
                    frames.append(
                        ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert(
                            "RGB"
                        )
                    )
                    content = [{"type": "image"}, {"type": "text", "text": prompt}]
                else:
                    content = prompt + "\nDescription: " + raw
                msgs = [{"role": "user", "content": content}]
                chat = (processor if visual else tokenizer).apply_chat_template(
                    msgs, tokenize=False, add_generation_prompt=True
                )
                texts.append(chat + "Answer:")
            inputs = (
                processor(text=texts, images=frames, padding=True, return_tensors="pt")
                if visual
                else tokenizer(texts, padding=True, return_tensors="pt")
            ).to("cuda")
            logits = net(**inputs, logits_to_keep=1, use_cache=False).logits[:, -1, :]
            scores = logits[:, [x[0] for x in tokens]].float().cpu()
            for (key, field, _), row in zip(batch, scores):
                vocab = groups[field]
                if not torch.isfinite(row).all():
                    raise ValueError("Invalid model scores")
                if task.get("report_margin", False):
                    top = row[: len(vocab)].topk(2).values
                    margins.setdefault(key, {})[field] = float(top[0] - top[1])
                answers.setdefault(key, {})[field] = vocab[
                    int(row[: len(vocab)].argmax())
                ]
            if start % (step * 10) == 0:
                print(
                    "decoded", len(answers), "elapsed", time.monotonic() - t, flush=True
                )
    return dict(
        model=task["model"],
        items=answers,
        **({"margins": margins} if margins else {}),
        prompts=prompts,
        seconds=time.monotonic() - t,
        device=torch.cuda.get_device_name(),
    )


def structure_key(text):
    return hashlib.sha256(text.encode()).hexdigest()


def prepare():
    import pandas as pd

    a = pd.read_parquet(OUT / "lights.parquet")
    a = a.dropna(subset=["structure"])
    a = a[a.structure.str.strip().ne("")]
    a["key"] = a.structure.map(structure_key)
    a[["record_id", "key"]].to_parquet(OUT / "structure_keys.parquet", index=False)
    texts = dict(zip(a.key, a.structure))
    write(OUT / "structures.json", texts)
    print(len(a), len(texts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("job")
    parser.add_argument("--limit", type=int, default=500)
    parser.add_argument("--visual", action="store_true")
    parser.add_argument("--fine", action="store_true")
    parser.add_argument("--heroes", action="store_true")
    parser.add_argument("--batch", action="store_true")
    parser.add_argument("--blind", choices=("pilot", "body", "colour"))
    args = parser.parse_args()
    if args.blind:
        from .blind_pairs import infer

        if args.visual or args.fine or args.heroes or args.batch:
            parser.error("Blind evaluation has fixed settings")
        infer(args.blind, args.job, predict, run, PACKAGES)
        raise SystemExit
    if args.fine:
        args.heroes = True
    if args.job == "prepare":
        prepare()
        raise SystemExit
    if args.heroes:
        if not args.job.startswith("detail-"):
            raise ValueError("Expected detail-* job")
        args.visual = True
    allow = []
    if args.visual:
        import csv
        from .sources import sha

        with open("research/validation/paired.csv") as f:
            sample = list(csv.DictReader(f))
        done = set()
        if args.heroes:
            import pandas as pd

            sample = pd.read_parquet(
                OUT / "hybrid/hero_candidates.parquet", columns=["sha1"]
            ).to_dict("records")
            if args.fine:
                sample = pd.read_csv("research/validation/fine_sample.csv").to_dict(
                    "records"
                )
            for file in (OUT / "vision").glob("detail-*.json"):
                done.update(json.loads(file.read_bytes())["items"])
        for file in (OUT / "vision").glob("paired-*.json"):
            done.update(json.loads(file.read_bytes())["items"])
        data = []
        for row in sample:
            k = row["sha1"]
            if k in done:
                continue
            path = RAW / "commons/thumbs" / (k + ".img")
            if json.loads(path.with_suffix(".img.meta.json").read_text())[
                "sha256"
            ] != sha(path):
                raise ValueError("Image mismatch")
            data.append((k, path.read_bytes()))
            if not args.heroes and row["chromatic"] == "True":
                allow.append(k)
            if len(data) >= args.limit:
                break
        schema = DETAIL if args.heroes else CORE | DETAIL
        model = (
            "Qwen/Qwen2.5-VL-7B-Instruct",
            "cc594898137f460bfe9f0759e9844b3ce807cfb5",
        )
    else:
        done = set()
        for file in (OUT / "vision").glob("text-v2-*.json"):
            done.update(json.loads(file.read_bytes())["items"])
        raw = json.loads((OUT / "structures.json").read_text())
        data = [(k, raw[k]) for k in sorted(raw.keys() - done)[: args.limit]]
        schema = CORE
        model = ("Qwen/Qwen2.5-7B-Instruct", "a09a35458c702b33eeacc393d103063234e8bc28")
    if not data:
        raise ValueError("No unseen inputs")
    result = run(
        args.job,
        "vision",
        predict,
        dict(
            items=data,
            model=model,
            schema=schema,
            visual=args.visual,
            allow_colour=allow,
        ),
        packages=PACKAGES,
        gpu="L40S",
        timeout=2400 if args.batch and not args.visual else 850,
        pilot=not args.batch,
    )
    write(OUT / "vision" / (args.job + ".json"), result)
    print("predictions", len(result["items"]), result["seconds"])
