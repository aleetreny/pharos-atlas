"""Produce an immutable first-pass audit trail independently of the scorer."""

import datetime as dt
import json
import platform
import subprocess

import cv2
import numpy as np

from pipeline.cells import read

from .reader import HERE, OUT, ROOT, external_pages, records, sha


def timestamp():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def write(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


def verify_lock():
    lock = json.loads((HERE / "freeze.json").read_text())
    for name, expected in lock["input_sha256"].items():
        if sha(ROOT / name) != expected:
            raise ValueError(f"Frozen input changed: {name}")
    volumes = {v["source_volume_id"] for v in records("sample.csv")}
    if volumes != set(lock["pdf_sha256"]):
        raise ValueError("Missing or additional volumes in freeze")
    for v, expected in lock["pdf_sha256"].items():
        if sha(read.pdf(v)) != expected:
            raise ValueError(f"Source PDF changed: {v}")
    return lock


def predict():
    verify_lock()
    cv2.setNumThreads(1)
    OUT.mkdir(parents=True, exist_ok=True)
    meta = dict(started_utc=timestamp(), freeze_sha256=sha(HERE / "freeze.json"),
                python=platform.python_version(), numpy=np.__version__, opencv=cv2.__version__,
                pdftoppm=subprocess.run(["pdftoppm", "-v"], capture_output=True, check=True,
                                        text=True).stderr.splitlines()[0])
    path = OUT / "external.jsonl"
    temp = OUT / "external.jsonl.tmp"
    with temp.open("w") as f:
        for page in external_pages():
            print(page["source_volume_id"], page["pdf_page"], len(page["cells"]), flush=True)
            f.write(json.dumps(page, allow_nan=False) + "\n")
    temp.replace(path)
    meta.update(finished_utc=timestamp(), predictions_sha256=sha(path))
    write(OUT / "run.json", meta)


if __name__ == "__main__":
    predict()
