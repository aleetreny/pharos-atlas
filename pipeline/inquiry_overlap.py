"""Retrospective overlap check. Episodes, ships and register entries are different units."""

import re
import pandas as pd
from rapidfuzz.fuzz import ratio
from .sources import OUT

LOSSES = OUT / "maritime/casualties_19c_open_non_ukho.parquet"


def names(text):
    if pd.isna(text):
        return []
    result = []
    for part in re.split(r"(?i)\s+(?:and|&)\s+", text):
        stem = re.sub(r"(?i)\s*\((?:s\.?s\.?|steamship)\)\s*$", "", part.split(",")[0])
        key = re.sub("[^a-z]", "", stem.casefold())
        if len(key) >= 4:
            result.append(key)
    return result


def coincidences(readings, extra, reports):
    primary = readings[readings.primary_record].merge(
        reports[["record_uid", "vessel_name_raw", "loss_date_ocr", "hearing_date_ocr"]],
        on="record_uid",
        validate="1:1",
    )
    primary["episode_id"] = primary.record_uid
    both = primary.loss_date_ocr.notna() & primary.event_date_iso.notna()
    delta = (
        pd.to_datetime(primary.loss_date_ocr) - pd.to_datetime(primary.event_date_iso)
    ).dt.days
    events = pd.concat(
        [
            primary,
            extra.rename(
                columns={"supplement_id": "episode_id", "ship": "vessel_name_raw"}
            ),
        ],
        ignore_index=True,
    )
    dated = events.dropna(subset=["event_date_iso"])
    m = pd.read_parquet(LOSSES)
    if (
        m.is_ukho_derived.any()
        or m.is_restricted_source.any()
        or not m.open_redistribution_ok.all()
    ):
        raise ValueError("Source outside open comparison")
    fields = ["loss_year", "loss_month", "loss_day"]
    years = pd.to_datetime(dated.event_date_iso).dt.year
    m = (
        m[
            m.is_canonical_open_non_ukho
            & m.loss_date_precision.eq("day")
            & m.loss_year.between(years.min(), years.max())
        ]
        .dropna(subset=fields)
        .copy()
    )
    m["event_date_iso"] = pd.to_datetime(
        m[fields].astype(int).set_axis(["year", "month", "day"], axis=1),
        errors="coerce",
    ).dt.strftime("%Y-%m-%d")
    matches = dated.merge(
        m[["record_uid", "vessel_name", "event_date_iso", "has_valid_coords"]].rename(
            columns={"record_uid": "loss_uid"}
        ),
        on="event_date_iso",
    )
    matches["name_score"] = [
        max((ratio(x, y) for x in names(i) for y in names(j)), default=0.0)
        for i, j in zip(matches.vessel_name_raw, matches.vessel_name, strict=True)
    ]
    proposed = matches[matches.name_score.ge(75)].copy()
    proposed["causal_eligible"] = False
    proposed["identity_confirmed"] = False
    # Cross-source disagreements remain explicit. Do not inherit geography or
    # infer that two vessels in a single judgment are duplicate losses.
    proposed["review_reason"] = (
        proposed.episode_id.str[-3:]
        .map(
            {
                "024": "incompatible_locations",
                "068": "two_registers_same_vessel",
                "080": "collision_two_vessels",
                "105": "grounding_two_vessels",
                "113": "no_documented_position_in_reading",
                "178": "no_documented_position_in_reading",
                "187": "no_documented_position_in_reading",
            }
        )
        .fillna("check_name_and_place")
    )
    return proposed[
        [
            "review_reason",
            "episode_id",
            "loss_uid",
            "name_score",
            "has_valid_coords",
            "identity_confirmed",
            "causal_eligible",
        ]
    ].sort_values(["episode_id", "loss_uid"]).reset_index(drop=True), dict(
        reviewed_dates=int(primary.event_date_iso.notna().sum()),
        parser_dates=int(primary.loss_date_ocr.notna().sum()),
        date_common=int(both.sum()),
        date_exact=int(delta.eq(0).sum()),
        date_disagreements=int(delta.ne(0)[both].sum()),
        more_than_month=int(delta.abs().gt(31).sum()),
        hearing_before_event=int(
            primary.hearing_date_ocr.lt(primary.event_date_iso).sum()
        ),
        with_supplements=len(dated),
        invalid_days=int(m.event_date_iso.isna().sum()),
        full_day_register=int(m.event_date_iso.notna().sum()),
        pairs_same_date=len(matches),
        pairs=len(proposed),
        events=proposed.episode_id.nunique(),
        geocoded=int(proposed.has_valid_coords.sum()),
        threshold=75,
    )
