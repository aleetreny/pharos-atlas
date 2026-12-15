"""Reproduce the USLSS cell pilot from the four raw PDFs and frozen VLM files."""

import hashlib
import json
import platform
import subprocess
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

from pipeline import check_tables, monthly, ocr
from pipeline.sources import sha, write

from .audit import REFERENCE, evaluate
from .read import DEV, HERE, LOCAL, ROOT, SAMPLES, V02, V96, Reader, pdf, raster
from .votes import combine

OUT = ROOT / "data/processed/cells"
TRANSCRIPTS = ROOT / "data/processed/transcripts"
FRESH = [368, 373, 379, 385]
RUNS = ("table-01", "table-02", "reread-01", "monthly-02")


def plan():
    for section, (vol, num) in zip(monthly.ZONES, ocr.PILOT, strict=True):
        yield "development", vol, num, section
    for vol, nums in monthly.HELD.items():
        for idx, num in enumerate(nums):
            yield "pilot", vol, num, monthly.ZONES[idx]
    for section, num in zip(monthly.ZONES[1:], FRESH, strict=True):
        yield "fresh", V02, num, section


def fields(volume):
    # Verified against the vertical headings of these 20 specific tables.
    persons = ["crew", "passengers"] if volume == DEV else ["passengers", "crew"]
    return [*monthly.COLUMNS[:7], *persons, "lives_lost"]


def paths(volume, page):
    return sorted(
        f
        for run in RUNS
        for f in (TRANSCRIPTS / run).glob(f"{volume}-{page:04d}-*.json")
    )


def source_key(path):
    return str(path.relative_to(ROOT))


def provenance():
    requested = {
        run: json.loads((TRANSCRIPTS / run / "request.json").read_text())
        for run in RUNS
    }
    files = {
        HERE / "glyphs.txt",
        HERE / "summaries.csv",
        *REFERENCE.values(),
        *HERE.glob("*.py"),
    }
    files.update(Path(m.__file__) for m in (monthly, check_tables, ocr))
    files.update(TRANSCRIPTS / run / "request.json" for run in RUNS)
    pdfs = {path: sha(path) for path in {pdf(v) for _, v, _, _ in plan()}}
    for group, v, n, _ in plan():
        candidates = paths(v, n)
        if group == "fresh":
            continue
        if len(candidates) != (4 if group == "development" else 3):
            raise ValueError(f"Missing Qwen run for {v} {n}")
        for path in candidates:
            request = requested[path.parent.name]
            item = request["inputs"][path.stem]
            if (
                item["pdf_sha256"] != pdfs[pdf(v)]
                or item["page"] != n
                or request["model"] != list(ocr.MODEL)
            ):
                raise ValueError(f"Source mismatch in {path}")
            files.add(path)
    return {
        source_key(p): digest
        for p, digest in sorted({**pdfs, **{p: sha(p) for p in files}}.items())
    }


def transcribe():
    reader = Reader({n: raster(v, n, full=True) for n, v in SAMPLES.items()})
    pages = []
    for group, v, n, section in plan():
        if SAMPLES.get(n) == v:
            raise ValueError("Training page in evaluation")
        image = raster(v, n, full=group == "fresh")
        cells, grid = reader.read(v, n, image)
        files = [] if group == "fresh" else paths(v, n)
        trials = [
            check_tables.decode(json.loads(path.read_text())["text"]) for path in files
        ]
        final = combine(cells, trials)
        # The historical baseline alone uses arithmetic to select a whole
        # trial. It is never passed to the reader or to the tie-breaker.
        baseline = max(trials, key=monthly.quality).tolist() if trials else None
        pages.append(
            {
                "source_volume_id": v,
                "pdf_page": n,
                "fiscal_year": monthly.YEARS[v],
                "section": section,
                "group": group,
                "periods": ocr.MONTHS,
                "fields": fields(v),
                "person_order_conflict": v == V96 and n == 410,
                "raster_sha256_gray8": hashlib.sha256(image.tobytes()).hexdigest(),
                "raster_shape": list(image.shape),
                "rules": grid.rules,
                "trials": [source_key(f) for f in files],
                "baseline": baseline,
                "cells": final,
            }
        )
        print(f"Read {v} p.{n}", flush=True)
    return pages


def main():
    LOCAL.mkdir(exist_ok=True, parents=True)
    OUT.mkdir(exist_ok=True, parents=True)
    inputs = provenance()
    pages = transcribe()
    report, columns, issues, rows = evaluate(pages)
    dest = OUT / "pages.jsonl"
    dest.write_text("".join(json.dumps(p, allow_nan=False) + "\n" for p in pages))
    pd.DataFrame(columns).convert_dtypes().to_csv(OUT / "checks.csv", index=False)
    pd.DataFrame(issues).convert_dtypes().to_csv(OUT / "review.csv", index=False)
    pd.DataFrame(rows).convert_dtypes().to_parquet(OUT / "monthly.parquet", index=False)
    write(OUT / "metrics.json", report)
    write(
        OUT / "manifest.json",
        {
            "versions": {
                "python": platform.python_version(),
                "opencv": cv2.__version__,
                "numpy": np.__version__,
                "pandas": pd.__version__,
                "pdftoppm": subprocess.run(
                    ["pdftoppm", "-v"], check=True, capture_output=True, text=True
                ).stderr.splitlines()[0],
            },
            "input_sha256": inputs,
            "output_sha256": {
                name: sha(OUT / name)
                for name in (
                    "pages.jsonl",
                    "checks.csv",
                    "review.csv",
                    "monthly.parquet",
                    "metrics.json",
                )
            },
        },
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
