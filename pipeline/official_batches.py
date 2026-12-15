"""Apply the release permissions and primary evidence checks to new agency reviews."""

import json
from pathlib import Path

import pandas as pd

from .episodes import digest
from .sources import OUT, sha


def reference(version="040"):
    """Prevent feedback between the station pool used for review and a new projection."""
    lock = Path(f"research/validation/reference_{version}.json")
    meta = json.loads(lock.read_bytes())
    folder = OUT / f"reference_{version}/global"
    for name, expected in meta["sha256"].items():
        if sha(folder / (name + ".parquet")) != expected:
            raise ValueError("Review reference changed: " + name)
    return sha(lock)


def french_lists(report):
    """Rebuild from the pinned scans and keep the second reading distinct from F-LAN."""
    from .fr_optics import build as fr

    reading = Path("research/validation/fr_replacements.csv")
    if (
        sha(fr.HERE / "review.csv")
        != "232579989233c07a7a0fc56c9e6348945a951262e794867ed4db155e97c144f2"
    ):
        raise ValueError("French lighting records need review")
    path = fr.TARGET / "events.parquet"
    frame = fr.build(fr.volumes(), **fr.inputs())
    pd.testing.assert_frame_equal(frame, pd.read_parquet(path))
    selected = frame[frame.accepted].copy()
    if (
        not selected.facts_only.all()
        or selected.scan_redistribution.any()
        or selected.treatment_eligible.any()
        or not selected.open_redistribution_ok.all()
    ):
        raise ValueError("Restricted projection")
    expected = pd.read_csv(reading).drop(columns="direct_check")
    changes = selected[selected.event_type.eq("fresnel_conversion")]
    pd.testing.assert_frame_equal(
        changes[expected.columns].reset_index(drop=True), expected
    )
    if (
        changes[["co_interventions", "prior_optic_basis", "census_id"]]
        .isna()
        .any()
        .any()
    ):
        raise ValueError("Missing evidence of earlier service")
    selected["census_ids"] = selected.census_states.map(
        lambda s: "|".join(sorted(json.loads(s)))
    )
    report["fr_optics"] = dict(
        sha256=sha(path),
        total=len(frame),
        accepted_open=len(selected),
        replacement_review_sha256=sha(reading),
        observations_sha256=sha(fr.HERE / "review.csv"),
        volumes_sha256=sha(fr.HERE / "volumes.csv"),
    )
    return selected, frozenset(expected.evidence_sha256)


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


def federal(rows, report):
    """Reconcile federal events with the reviewed source, tower and previous apparatus."""
    path = Path("research/validation/us_episode_review.csv")
    review = pd.read_csv(path)
    keys = [
        "station_id",
        "event_type",
        "event_year",
        "source_id",
        "evidence_sha256",
        "raw_sha256",
    ]
    r = rows.merge(review, on=keys, how="outer", validate="1:1", indicator=True)
    if (
        not r._merge.eq("both").all()
        or r.third_party_flag.any()
        or not r.license.str.startswith("Public Domain").all()
    ):
        raise ValueError("Station, evidence or federal credit changed")
    r["raw_file"] = r.raw_path
    r["identity_basis"] = r.match_basis
    r["raw_scope"] = r.verification_method
    r["exhibition_date"] = pd.to_datetime(
        r.event_date_raw.where(
            r.event_type.eq("first_lit")
            & r.event_date_raw.str.fullmatch(r"[A-Z][a-z]+ [0-9]{1,2}, [0-9]{4}")
        ),
        format="%B %d, %Y",
        errors="raise",
    ).dt.strftime("%Y-%m-%d")
    # A lens order alone is insufficient. Retain the event only in its narrower category.
    prior = r.decision.isin(["explicit_replacement", "earlier_reflectors_1838"])
    change = prior | r.decision.eq("dated_prior_light")
    if (
        not r.event_type.eq("first_lit").equals(r.decision.eq("first_lit"))
        or not r.loc[change, "evidence"].str.contains("Fresnel", case=False).all()
    ):
        raise ValueError("Review optical replacement")
    r["prior_optic_basis"] = r.decision.where(prior)
    r["event_type"] = r.decision.mask(change, "fresnel_conversion")
    r["source_pdf_page"] = r.pdf_page.astype("string")
    report["federal_review_sha256"] = sha(path)
    return r


def load(group, report):
    path = OUT / group / "events.parquet"
    data = pd.read_parquet(path)
    rows = data[data.accepted.eq(True) & data.open_redistribution_ok.eq(True)].copy()
    if group == "crownlights":
        rows = crown(rows)
    if group == "usdates":
        rows = federal(rows, report)
    if group == "auslights":
        if (
            not rows.episode_verified.all()
            or not rows.license.str.startswith("CC-BY-4.0").all()
        ):
            raise ValueError("Check Australian source notice")
        rows["exhibition_date"] = rows.event_date.where(
            rows.event_type.eq("first_lit")
            & rows.event_date.str.fullmatch(r"\d{4}-\d{2}-\d{2}")
        )
        # The source names an AGA catadioptric lens. Preserve the change without inferring a specific design.
        case = (
            rows.station_id.eq("wd:Q5034949")
            & rows.event_type.eq("fresnel_conversion")
            & rows.event_year.eq(1930)
        )
        rows.loc[case, "event_type"] = "catadioptric_change"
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
