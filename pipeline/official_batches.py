"""Apply the release permissions and primary evidence checks to new agency reviews."""

import json
from pathlib import Path

import pandas as pd

from .episodes import digest
from .sources import OUT, sha


def reference():
    """Prevent feedback between the station pool used for review and a new projection."""
    lock = Path("research/validation/reference_040.json")
    meta = json.loads(lock.read_bytes())
    folder = OUT / "reference_040/global"
    for name, expected in meta["sha256"].items():
        if sha(folder / (name + ".parquet")) != expected:
            raise ValueError("Review reference changed: " + name)
    return sha(lock)


def crown(frame):
    """Switch the evidence to historical returns where a modern page is restricted."""
    from .crownlights.build import RAW, RIGHTS, archive_tables, source_file

    result = []
    tables = archive_tables()
    for item in frame.to_dict("records"):
        if not item["license"].startswith("Facts only"):
            result.append(item)
            continue
        if (
            item["source"] != "Maritime New Zealand"
            or item["event_type"] != "first_lit"
        ):
            continue
        key = item["label"], int(item["event_year"])
        hits = [n for n in (1915, 1917, 1914, 1909) if key in tables[n]]
        if len(hits) < 2:
            continue
        corroboration = []
        for n in hits:
            proof = source_file(RAW / f"ajhr-{n}.txt")
            if proof["raw_sha256"] not in item["other_raw_sha256"]:
                raise ValueError("Check reference for " + key[0])
            corroboration.append(proof)
        num, evidence = tables[hits[0]][key]
        source, license_text, url = RIGHTS["ajhr"]
        # Replace the whole provenance record. No quote or URL from Maritime NZ is copied.
        result.append(
            dict(
                station_id=item["station_id"],
                entity_id=item["entity_id"],
                event_type="first_lit",
                event_year=key[1],
                source=source,
                source_id=f"AJHR-{hits[0]}-H15-row-{num}",
                identity_basis=item["identity_basis"],
                license=license_text,
                license_url=url,
                evidence=evidence,
                evidence_sha256=digest(evidence),
                accepted=True,
                open_redistribution_ok=True,
                **corroboration[0],
            )
        )
    return pd.DataFrame(result)


def load(group, report):
    path = OUT / group / "events.parquet"
    data = pd.read_parquet(path)
    rows = data[data.accepted.eq(True) & data.open_redistribution_ok.eq(True)].copy()
    if group == "crownlights":
        rows = crown(rows)
    if rows.license.str.startswith("Facts only").any():
        raise ValueError("Limited reuse in open export")
    if "raw_file" in rows:
        for k, part in rows.groupby("raw_file"):
            if set(part.raw_sha256) != {sha(Path(k))}:
                raise ValueError(k)
    if "causal_eligible" in rows and rows.causal_eligible.any():
        raise ValueError("Historical eligibility cannot be asserted in a date review")
    report[group] = {
        "sha256": sha(path),
        "total": len(data),
        "accepted_open": len(rows),
    }
    return rows
