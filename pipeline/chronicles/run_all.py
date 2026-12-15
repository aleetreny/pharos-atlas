"""End-to-end runner for extraction, conservative PharosGlobal concordance, and manifest refresh."""

from __future__ import annotations

import json

from .common import PROC_DIR
from .concordance import run_concordance
from .extract import run_extraction
from .fetch import write_raw_manifest


def main() -> None:
    manifest = write_raw_manifest()
    print(f"[run_all] raw manifest verified: {manifest['total_files']} files, {manifest['total_mb']} MB", flush=True)
    st_raw, ev_raw = run_extraction()
    print(f"[run_all] extracted {len(st_raw)} station chronicles, {len(ev_raw)} dated events", flush=True)
    matched, events, consensus, metrics = run_concordance()
    for tmp_name in ("stations_chronicles_raw.parquet", "chronicle_events_raw.parquet"):
        p = PROC_DIR / tmp_name
        if p.exists():
            p.unlink()
    print(
        f"[run_all] concordance complete: {metrics['unique_matched_entities']} unique PharosGlobal entities matched "
        f"({metrics['match_status_counts']})",
        flush=True,
    )
    print(json.dumps(metrics["consensus_summary"], indent=2), flush=True)
    print(json.dumps(metrics["p571_bias_audit"], indent=2), flush=True)


if __name__ == "__main__":
    main()
