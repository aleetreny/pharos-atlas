"""Offline-by-default entry point for the auslights pipeline.

Usage:
  PYTHONPATH=$PWD/_local/deps:$PWD python -m pipeline.auslights.run_all
  PYTHONPATH=$PWD/_local/deps:$PWD python -m pipeline.auslights.run_all --fetch
"""

from __future__ import annotations

import argparse
import json

from .build import build_events
from .extract import build_candidate_passages


def main() -> None:
    ap = argparse.ArgumentParser(description="Run the auslights extraction and build pipeline.")
    ap.add_argument(
        "--fetch",
        action="store_true",
        help="Also run polite cached download stage (off by default for offline reproduction).",
    )
    args = ap.parse_args()

    result: dict[str, object] = {}
    if args.fetch:
        from .fetch import run_fetch  # imported lazily to avoid any network dependency offline

        result["fetch"] = run_fetch()

    result["extract"] = build_candidate_passages()
    built = build_events()
    result["build"] = {
        "events_parquet": built["events_parquet"],
        "counts": built["counts"],
        "raw_dir_bytes": built["raw_dir_bytes"],
        "raw_dir_mib": built["raw_dir_mib"],
    }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
