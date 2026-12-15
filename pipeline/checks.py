"""Verify the local data cut without re-running generators or paying for inference."""

import json
import os
import re
import subprocess
import sys
from decimal import ROUND_CEILING, Decimal
from pathlib import Path

from .budget import BASE, LIMIT, PROFILE, STOP, balance
from .release import DEST, check_extensions
from .sources import OUT, sha, write


def run(*argv, **env):
    p = subprocess.run(
        argv, check=False, env={**os.environ, **env}, capture_output=True, text=True
    )
    if p.returncode:
        print(p.stdout, p.stderr, file=sys.stderr)
        p.check_returncode()
    return p.stdout + p.stderr


def ledger_check():
    path = BASE.with_suffix(".json")
    data = json.loads(path.read_bytes())
    jobs = data["jobs"]
    settled, pending, available = balance(jobs)
    if (
        (settled, pending, available)
        != (data["settled"], data["pending"], data["available"])
        or data["profile"] != PROFILE
        or data["limit"] != LIMIT
        or data["gpu_stop"] != STOP
        or pending
        or available < 0
        or len({r["job"] for r in jobs}) != len(jobs)
    ):
        raise ValueError("Unsettled or inconsistent budget")
    md = BASE.with_suffix(".md").read_text().splitlines()
    for r in jobs:
        gross = sum(Decimal(e["cost"]) for e in r["evidence"])
        if any(
            e["object_id"] != r["app_id"] or e["description"] != "pharos-" + r["job"]
            for e in r["evidence"]
        ) or r["actual"] != int(
            (gross * 1_000_000).to_integral_value(rounding=ROUND_CEILING)
        ):
            raise ValueError("Billing evidence differs from ledger")
        row = [
            line.split("|") for line in md if line.startswith("| " + r["job"] + " |")
        ]
        if (
            len(row) != 1
            or row[0][7].strip() != f"{r['actual'] / 1e6:.6f}"
            or row[0][8].strip() != r["status"]
            or row[0][9].strip() != r["app_id"]
            or r["actual"] > r["ceiling"]
            or not r["evidence"]
        ):
            raise ValueError(r["job"])
    return {
        "jobs": len(jobs),
        "micro_usd": settled,
        "available": available,
        "ledger": sha(path),
    }


def compare_cuda_receipt():
    """Verify every persisted pilot state against the hashes returned by the GPU."""
    from hashlib import sha256

    import numpy as np

    path = OUT / "cuda/cuda-02.json"
    report = json.loads(path.read_bytes())
    source = Path(report["reference"])
    expected = {r["id"]: r for r in report["samples"]}
    if (
        len(expected) != 100
        or len(report["samples"]) != 100
        or report["mismatches"]
        or not report["same_tiles"]
        or report["p95_ms"] >= 50
        or sha(source / "SHA256SUMS") != report["reference_sha256"]
    ):
        raise ValueError("Invalid GPU pilot receipt")
    cells = 0
    for f in sorted((source / "radial").glob("*.npz")):
        with np.load(f, allow_pickle=False) as grid:
            r = expected.pop(str(grid["light_id"]))
            state = grid["state"]
            if (
                r["mismatch"]
                or state.size != r["n"]
                or sha256(state.tobytes()).hexdigest() != r["sha256"]
            ):
                raise ValueError(f)
            cells += state.size
    if expected or cells != report["cells"]:
        raise ValueError("Incomplete GPU pilot")
    return {"receipt": sha(path), "cells": cells, "gpu": report["gpu"]}


def test_files():
    totals = {}
    for p in sorted(Path("pipeline").rglob("test_*.py")):
        log = run(
            sys.executable,
            "-m",
            "unittest",
            "-v",
            str(p),
            PYTHONPATH=os.pathsep.join(
                [os.environ.get("PYTHONPATH", ""), str(p.parent.resolve())]
            ),
            PYTHONDONTWRITEBYTECODE="1",
        )
        match = re.search(r"^Ran (\d+) tests? in ", log, re.MULTILINE)
        if not match or not int(match.group(1)) or "unexpected success" in log.lower():
            raise ValueError(f"Empty or unexpected suite: {p}")
        skips = [s for s in log.splitlines() if "... skipped " in s]
        if any("CUDA" not in s.upper() for s in skips):
            raise ValueError(skips)
        totals[str(p)] = {"tests": int(match.group(1)), "skipped": skips}
        print(p, totals[str(p)], flush=True)
    if not totals:
        raise ValueError("Run at project root")
    return totals


def main():
    result = OUT / "checks.json"
    manifest = DEST / "manifest.json"
    before = sha(manifest)
    run(sys.executable, "-m", "pipeline.release", "--verify")
    run(sys.executable, "-m", "pipeline.contract", "--check")
    run(sys.executable, "-m", "pipeline.vector_audit")
    tests = test_files()
    check_extensions(DEST)
    wasm = json.loads(
        run(
            "node",
            "pipeline/check_wasm.cjs",
            str(DEST),
            NODE_PATH=str(Path("_local/wasm/node_modules").resolve()),
        )
        .strip()
        .splitlines()[0]
    )
    m = json.loads(manifest.read_bytes())
    if wasm != m["wasm"]:
        raise ValueError("WASM counts changed")
    vectors = json.loads((OUT / "vector_audit.json").read_bytes())
    if not vectors or sha(manifest) != before:
        raise ValueError("Missing vectors or concurrent change")
    summary = {
        "tests": sum(v["tests"] for v in tests.values()),
        "skipped": sum(len(v["skipped"]) for v in tests.values()),
        "modules": len(tests),
        "manifest_sha256": before,
        "archives": len(vectors),
        "contract": sha(Path("docs/FRONTEND_DATA_CONTRACT.md")),
        "blind_evaluation": sha(OUT / "research_only/blind_pairs/evaluation.json"),
        "budget": ledger_check(),
        "cuda": compare_cuda_receipt(),
    }
    write(
        result,
        {
            "summary": summary,
            "tests": tests,
            "wasm": wasm,
            "vectors": sha(OUT / "vector_audit.json"),
            "release_ready": m["release_ready"],
        },
    )
    print(summary)


if __name__ == "__main__":
    main()
