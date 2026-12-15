"""Bounded Qwen2.5-VL transcription from original raster pages. No text layer as input."""

import argparse
import subprocess
from .sources import RAW, OUT, write, sha
from .accelerator import PACKAGES, run

ROOT = OUT / "transcripts"
MODEL = ("Qwen/Qwen2.5-VL-7B-Instruct", "cc594898137f460bfe9f0759e9844b3ce807cfb5")
MONTHS = "July August September October November December January February March April May June Total".split()
PROMPT = """Transcribe the UPPER monthly table, including the printed Total row. Return only raw CSV.
One row per month from July to June, then Total. Each line has the month and exactly TEN integers.
Columns in printed order: month,total_loss,partial_loss,uncertain,no_damage,total,tonnage_lost,tonnage_damaged,crew,passengers,lives_lost
A blank or dotted cell means 0. Use digits only without thousands separators. Preserve printed numbers. Do not calculate, correct, explain or add headers."""
PILOT = [("annualreporto301888unit", p) for p in (401, 409, 415, 422, 429)]


def raster(volume, page, scale, top, y=0):
    from .iberia import BASE, EXTRA

    root = RAW / "archives/volumes" / (BASE if volume == EXTRA else volume)
    pdf = root / (volume + ".pdf")
    dest = (
        ROOT / "input" / (f"{volume}-{page:04d}-{scale}-{top}" + (f"-{y}" if y else ""))
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not (dest.parent / (dest.name + ".png")).exists():
        subprocess.run(
            [
                "pdftoppm",
                "-png",
                "-gray",
                "-singlefile",
                "-scale-to",
                str(scale),
                "-f",
                str(page),
                "-l",
                str(page),
                "-y",
                str(y),
                "-H",
                str(top),
                str(pdf),
                str(dest),
            ],
            check=True,
        )
    return pdf, dest.parent / (dest.name + ".png")


def transcribe(payload):
    import io, time, torch
    from PIL import Image
    from transformers import AutoProcessor, Qwen2_5_VLForConditionalGeneration

    start = time.monotonic()
    repo, revision = payload["model"]
    model = Qwen2_5_VLForConditionalGeneration.from_pretrained(
        repo, revision=revision, dtype=torch.bfloat16, device_map="cuda"
    ).eval()
    processor = AutoProcessor.from_pretrained(
        repo, revision=revision, min_pixels=256 * 28**2, max_pixels=2304 * 28**2
    )
    processor.tokenizer.padding_side = "left"
    data = payload["items"]
    step = payload["batch"]
    with torch.inference_mode():
        for off in range(0, len(data), step):
            if time.monotonic() - start > payload["limit"]:
                break
            rows = data[off : off + step]
            frames = [
                Image.open(io.BytesIO(raw)).convert("RGB") for key, prompt, raw in rows
            ]
            texts = [
                processor.apply_chat_template(
                    [
                        dict(
                            role="user",
                            content=[
                                dict(type="image"),
                                dict(type="text", text=prompt),
                            ],
                        )
                    ],
                    tokenize=False,
                    add_generation_prompt=True,
                )
                for key, prompt, raw in rows
            ]
            inp = processor(
                text=texts, images=frames, padding=True, return_tensors="pt"
            ).to("cuda")
            tokens = model.generate(
                **inp, do_sample=False, max_new_tokens=payload["tokens"]
            )
            body = tokens[:, inp.input_ids.size(1) :]
            answers = processor.batch_decode(
                body, skip_special_tokens=True, clean_up_tokenization_spaces=False
            )
            print(
                "pages",
                off + len(rows),
                "elapsed",
                time.monotonic() - start,
                flush=True,
            )
            yield dict(
                texts=dict(zip([r[0] for r in rows], answers)),
                ended=dict(
                    zip(
                        [r[0] for r in rows],
                        [
                            bool(v)
                            for v in (body == processor.tokenizer.eos_token_id)
                            .any(dim=1)
                            .tolist()
                        ],
                    )
                ),
                tokens=body.shape[1],
                seconds=time.monotonic() - start,
            )


def launch(job, pages, pilot=True, timeout=850, step=3, maximum=850):
    dest = ROOT / job
    dest.mkdir(parents=True, exist_ok=False)
    items = []
    lineage = {}
    hashes = {}
    for volume, p, scale, top, prompt, *crop in pages:
        if scale == 0:
            from .iberia import BASE, EXTRA

            pdf = (
                RAW
                / "archives/volumes"
                / (BASE if volume == EXTRA else volume)
                / (volume + ".pdf")
            )
            img = top
        else:
            pdf, img = raster(volume, p, scale, top, *crop)
        if pdf not in hashes:
            hashes[pdf] = sha(pdf)
        k = img.stem
        if k in lineage:
            raise ValueError("Repeated input key")
        items.append((k, prompt, img.read_bytes()))
        lineage[k] = dict(
            pdf=str(pdf),
            pdf_sha256=hashes[pdf],
            page=p,
            raster_sha256=sha(img),
            prompt=prompt,
        )
    write(dest / "request.json", dict(model=MODEL, inputs=lineage, max_tokens=maximum))

    def consume(result):
        for k, t in result["texts"].items():
            if k not in lineage:
                raise ValueError("Unexpected page")
            write(
                dest / (k + ".json"),
                dict(
                    text=t,
                    tokens_batch=result["tokens"],
                    ended=result["ended"][k],
                    wall_s=result["seconds"],
                ),
            )
        return len(result["texts"])

    n = run(
        job,
        "ocr",
        transcribe,
        dict(items=items, batch=step, model=MODEL, tokens=maximum, limit=timeout - 155),
        packages=PACKAGES,
        gpu="L40S",
        timeout=timeout,
        pilot=pilot,
        consume=consume,
    )
    print("Transcribed", n, "of", len(items))


def survey():
    import re

    prompt = """Read this historical maritime document as data. Only transcribe what is actually printed. Keep original language and digits. Output the printed page number and table title first. If tabular, transcribe column headers, then rows as tab-separated text. Include all printed subtotal and total rows BEFORE other rows to avoid truncation. Use ? for unreadable cells, empty fields for blanks. No invented rows or filled values. If prose, extract each separate casualty with date, local time, location, vessel, weather, cause, people and fate, or each change of a named light with date, optic, location, height and range, as TSV with headings. If neither is present, say OTHER and the heading. No commentary."""
    selected = {}
    for path in sorted((RAW / "archives/pages_pilot_100").glob("p*.png")):
        hit = re.fullmatch(r"p(\d+)_(.*)_pg(\d+)\.png", path.name)
        if not hit or int(hit[1]) > 88:
            continue
        key = (hit[2], int(hit[3]))
        if path.stat().st_size > 0:
            selected[key] = (*key, 0, path, prompt)
    for vol, nums in (
        ("op1249491-1001", [1]),
        (
            "annualreporto301888unit",
            [402, 403, 410, 411, 416, 417, 423, 424, 430, 431, 433],
        ),
        (
            "annualreportope02servgoog",
            [
                312,
                313,
                314,
                320,
                322,
                327,
                328,
                329,
                332,
                333,
                335,
                336,
                337,
                340,
                341,
                343,
                344,
                345,
                347,
            ],
        ),
    ):
        for page in nums:
            selected.setdefault((vol, page), (vol, page, 2000, 2000, prompt))
    if len(selected) < 100:
        raise ValueError("Insufficient pages")
    return list(selected.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("job")
    parser.add_argument("--crop", action="store_true")
    parser.add_argument("--reread", action="store_true")
    parser.add_argument("--supplement", action="store_true")
    parser.add_argument("--survey", action="store_true")
    parser.add_argument("--columns", action="store_true")
    parser.add_argument("--folios", action="store_true")
    parser.add_argument("--passages", action="store_true")
    parser.add_argument("--aligned", action="store_true")
    parser.add_argument("--monthly", action="store_true")
    parser.add_argument("--sections", action="store_true")
    parser.add_argument("--iberia", action="store_true")
    parser.add_argument("--batch", action="store_true")
    parser.add_argument("--partition", type=int, choices=[0, 1])
    a = parser.parse_args()
    if a.columns:
        from .spreads import columns

        if not a.job.startswith("columns-"):
            raise ValueError("Invalid column job")
        launch(
            a.job,
            columns(not a.batch),
            pilot=not a.batch,
            timeout=1600 if a.batch else 840,
            step=5,
            maximum=1080,
        )
        raise SystemExit
    if a.folios:
        from .spreads import select

        if not a.job.startswith("folios-"):
            raise ValueError("Invalid job")
        launch(
            a.job,
            select(not a.batch, a.partition),
            pilot=not a.batch,
            timeout=2350 if a.batch else 840,
            step=6,
            maximum=920,
        )
        raise SystemExit
    if a.passages:
        from .passage_ocr import inputs

        if not a.job.startswith("passages-"):
            raise ValueError("Invalid job")
        launch(
            a.job,
            inputs(not a.batch),
            pilot=not a.batch,
            timeout=2250 if a.batch else 850,
            step=6,
            maximum=720,
        )
        raise SystemExit
    if a.aligned:
        from .monthly_vlm import pages as aligned_pages, render

        todo = list(aligned_pages())
        if not a.job.startswith("aligned-") or not todo:
            raise ValueError("Invalid alignment request")
        batch = todo if a.batch else todo[::10]
        launch(
            a.job,
            [render(s) for s in batch],
            pilot=not a.batch,
            timeout=1250 if a.batch else 850,
            step=4,
            maximum=512,
        )
        raise SystemExit
    if a.sections:
        from .iberia import sections

        launch(a.job, sections(), pilot=False, timeout=1550, step=5, maximum=1700)
        raise SystemExit
    if a.iberia:
        from .iberia import plan

        launch(
            a.job,
            plan(not a.batch, a.partition),
            pilot=not a.batch,
            timeout=2450 if a.batch else 850,
            step=8,
            maximum=1400,
        )
        raise SystemExit
    if a.monthly:
        from .monthly import held_pages

        launch(a.job, held_pages(), pilot=False, timeout=1300, step=5, maximum=640)
        raise SystemExit
    if a.supplement:
        from .supplement import select

        pages = select()
        if not pages or len(pages) > 80:
            raise ValueError("Review supplement size")
        launch(a.job, pages, pilot=False, timeout=2400, step=6, maximum=2400)
        raise SystemExit
    if a.survey:
        launch(a.job, survey(), pilot=False, timeout=2400, step=6, maximum=1600)
        raise SystemExit
    if a.reread:
        prompt = """You are an OCR transcriber. Read only the FIRST TABLE with month names. There are exactly 11 columns separated by vertical lines, each cell printed once. Dotted cells are 0 even between non-empty cells. Retain trailing zero cells. Start each line with an English month from July through June. Finish with Total. Remove thousands commas inside numbers. Use one comma BETWEEN fields. No headers. The fifth number after each month is a total, not the first number. Format for each line:
Month,loss,partial,uncertain,unharmed,vessels,lostTons,damagedTons,crew,passengers,deaths
Respect the text, do not calculate, correct or explain."""
        pages = [(vol, p, 3000, 1030, prompt, 310) for vol, p in PILOT] + [
            (
                vol,
                p,
                3400,
                697,
                PROMPT.replace(
                    "UPPER monthly table",
                    "monthly table, starting at the first vertical ruled column after each printed month",
                ),
                810,
            )
            for vol, p in PILOT
        ]
        launch(a.job, pages, step=5, maximum=690)
        raise SystemExit
    if a.crop:
        prompt = PROMPT.replace("UPPER monthly table", "cropped table").replace(
            "A blank",
            "Align on vertical lines. Discard thousands commas. Read left to right, even if all cells are empty. Preserve 10 entries per row. A blank",
        )
        launch(a.job, [(vol, p, 3300, 705, prompt, 755) for vol, p in PILOT], step=5)
        raise SystemExit
    launch(a.job, [(vol, p, 2600, 1220, PROMPT) for vol, p in PILOT])
