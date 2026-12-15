"""Reproducible entrypoint for the pre-1914 maritime formal inquiry pipeline."""

from __future__ import annotations

import argparse
import json

from .dedupe_and_audit import run_dedupe_and_audit
from .download import run_download
from .parse import parse_all


def main() -> None:
    ap = argparse.ArgumentParser(description="Download, parse, deduplicate, and audit pre-1914 maritime inquiries.")
    ap.add_argument("--from-cache", action="store_true", help="Do not hit the network; require cached raw files.")
    ap.add_argument("--workers", type=int, default=4, help="Download concurrency when not using --from-cache.")
    args = ap.parse_args()

    dl = run_download(from_cache=args.from_cache, max_workers=args.workers)
    print(f"[download] volumes_ok={dl['volumes_ok']}/{dl['volume_count']} raw_bytes={dl['raw_total_bytes']:,}")
    all_records, vol_status = parse_all()
    print(f"[parse] total_records={len(all_records)}")
    summary = run_dedupe_and_audit(all_records, vol_status)
    print("[summary]", json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
