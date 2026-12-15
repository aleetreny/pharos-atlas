"""Complete the raster pilot and revisit pages at risk of token truncation."""

import json
import re
from pathlib import Path

import pandas as pd
from tokenizers import Tokenizer

from .ocr import ROOT
from .sources import OUT, RAW, sha, fetch


def select():
    f = pd.read_parquet(ROOT / "transcripts.parquet")
    seen = set(zip(f.volume, f.page))
    sources = set(f.volume)
    original = json.loads((ROOT / "survey-01/request.json").read_text())
    prompt = next(iter(original["inputs"].values()))["prompt"]
    pilot = {}
    for path in sorted((RAW / "archives/pages_pilot_100").glob("p*.png")):
        m = re.fullmatch(r"p(\d+)_(.*)_pg(\d+)\.png", path.name)
        if not m:
            raise ValueError(path)
        key = m[2], int(m[3])
        if key not in seen:
            pilot[key] = (*key, 0, path, prompt)
        sources.add(key[0])
    index = pd.read_parquet(OUT / "archives/index/volume_page_index.parquet")
    eligible = index[~index.volume_id.isin(sources)]
    order = [
        "is_genuine_table",
        "has_subtotal_or_total_row",
        "has_time_or_darkness",
        "has_year_lit_or_refitted",
        "has_fresnel_order",
        "table_score",
        "ocr_quality_score",
    ]
    for r in (
        eligible.sort_values(order, ascending=False, kind="stable")
        .drop_duplicates("volume_id")
        .itertuples()
    ):
        key = r.volume_id, r.pdf_page
        pilot[key] = (*key, 2000, 2000, prompt)
    tokenizer = fetch(
        "token/qwen.json",
        "https://huggingface.co/Qwen/Qwen2.5-VL-7B-Instruct/resolve/cc594898137f460bfe9f0759e9844b3ce807cfb5/tokenizer.json",
        "Apache 2.0",
    )
    if (
        sha(tokenizer)
        != json.loads(tokenizer.with_name("qwen.json.meta.json").read_bytes())["sha256"]
    ):
        raise ValueError("Tokenizer changed")
    enc = Tokenizer.from_file(str(tokenizer))
    repeats = set(
        zip(
            f[f.job.str.startswith("supplement-")].volume,
            f[f.job.str.startswith("supplement-")].page,
        )
    )
    retry = []
    for row in f[
        f.stop_reason.eq("possible_truncation") & f.job.eq("survey-01")
    ].itertuples():
        if (row.volume, row.page) not in repeats and len(
            enc.encode(row.text).ids
        ) >= 1580:
            retry.append((row.volume, row.page, 0, Path(row.raster), prompt))
    print("new", len(pilot), "long", len(retry), flush=True)
    return [*pilot.values(), *retry]


if __name__ == "__main__":
    pages = select()
    print(len(pages), sum(r[3].stat().st_size for r in pages if r[2] == 0))
