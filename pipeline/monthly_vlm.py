"""Re-read the external monthly tables on aligned cells. Never feed annotations, totals or predictions into the model."""

import json
import cv2
import numpy as np
from .monthly_corpus.reader import layouts, plan, boxes
from .cells.read import raster
from .ocr import ROOT


def render(spec):
    fy, pdf_page, v = spec["fiscal_year"], spec["pdf_page"], spec["source_volume_id"]
    layout = layouts()[fy, pdf_page]
    raw = raster(v, pdf_page, full=True)
    n = 13 + layout[2]
    width, height = 184, 68
    dest = np.full((n * height, 9 * width), 255, dtype=np.uint8)
    for i, j, (x, y, r, b), pitch in boxes(raw, layout):
        if pitch <= 0:
            raise ValueError("Bad registration")
        scale = min(1.25, (width - 12) / (r - x), (height - 12) / (b - y))
        tile = cv2.resize(
            raw[y:b, x:r], None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC
        )
        h, w = tile.shape
        a = i * height + (height - h) // 2
        u = j * width + (width - w) // 2
        dest[a : a + h, u : u + w] = tile
    dest[::height, :] = 100
    dest[:, ::width] = 100
    p = ROOT / "input" / f"aligned-{v}-{pdf_page:04}.png"
    p.parent.mkdir(exist_ok=True, parents=True)
    png = cv2.imencode(".png", dest)[1].tobytes()
    if p.exists() and p.read_bytes() != png:
        raise ValueError("Changed crop")
    p.write_bytes(png)
    prompt = f"""Transcribe the numeric grid in strict CSV. There are {n} rows and exactly 9 columns. Give {n} lines, including the final printed row. Use a comma between columns. Enter 0 for each empty cell or dotted filler. Preserve every printed digit. Omit all punctuation inside numbers, including thousands separators and decimal points. A number such as 1,234.50 must be transcribed 123450. Do not add row labels, headings, code fences or commentary. Do not calculate or correct."""
    return (v, pdf_page, 0, p, prompt)


def pages():
    done = set()
    for request in ROOT.glob("aligned-*/request.json"):
        for k in json.loads(request.read_bytes())["inputs"]:
            if (request.parent / (k + ".json")).exists():
                done.add(k)
    for s in plan():
        if s["group"] != "external":
            continue
        if f"aligned-{s['source_volume_id']}-{s['pdf_page']:04}" not in done:
            yield s
