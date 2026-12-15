"""Single reproducible entry point for the maritime casualties pipeline."""

from __future__ import annotations

import argparse
from typing import Any

from pipeline.maritime.dedupe_and_crossmatch import run_dedupe_and_crossmatch
from pipeline.maritime.download import run_downloads
from pipeline.maritime.harmonize import run_harmonize


def run_all(force_download: bool = False) -> dict[str, Any]:
    run_downloads(force=force_download)
    run_harmonize()
    return run_dedupe_and_crossmatch()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run maritime casualties ingestion, harmonization, isolation & cross-match.")
    parser.add_argument("--force-download", action="store_true", help="Re-download raw files even if cached.")
    args = parser.parse_args()
    run_all(force_download=args.force_download)


if __name__ == "__main__":
    main()
