"""Review boundary for historical claims. Raw dates refer to several different physical objects."""

import hashlib
import pandas as pd
from .common import ROOT

REVIEW = ROOT / "research/validation/dated_lights.csv"
CO = [
    "co_new_tower_at_fresnel",
    "co_relocation_at_fresnel",
    "co_height_change_at_fresnel",
    "co_fog_signal_at_fresnel",
    "co_fuel_change_at_fresnel",
    "co_characteristic_change_at_fresnel",
]


def reviewed(stations, events):
    dates = pd.read_csv(
        REVIEW, dtype={"year_first_lit": "Int16", "fresnel_year": "Int16"}
    )
    keys = ["chronicle_id", "entity_id", "raw_sha256"]
    dates = dates.rename(columns={"year_first_lit": "review_year"})
    s = stations.merge(dates, on=keys, how="left", validate="1:1")
    selected = s.review_year.notna()
    if (
        selected.sum() != len(dates)
        or not s.loc[selected, "match_status"].eq("matched_high").all()
    ):
        raise ValueError(
            "Chronicle content or identity changed. Recheck dated_lights.csv."
        )
    s["service_proxy_year"] = s.year_first_lit
    s["proxy_basis"] = s.first_lit_basis
    s["proxy_evidence"] = s.evidence_first_lit
    s["year_first_lit"] = s.pop("review_year")
    s["first_lit_basis"] = "unreviewed"
    s.loc[selected, "first_lit_basis"] = "reviewed_light_record"
    s["evidence_first_lit"] = s.evidence_first_lit.where(selected)
    s["date_first_lit_raw"] = s.date_first_lit_raw.where(
        s.year_first_lit.eq(s.service_proxy_year)
    )
    override = s.additional_source.notna()
    s.loc[override, "first_lit_basis"] = "reviewed_additional_source"
    s.loc[override, "evidence_first_lit"] = s.loc[override, "additional_source"]
    s.loc[
        s.chronicle_id.eq("trinity_house:flamborough_head_lighthouse"),
        "evidence_first_lit",
    ] = "1806, 1 December (Trinity House, paragraph on Samuel Wyatt)"
    s["optic_proxy_year"] = s.year_fresnel_first_installed
    if (
        s.fresnel_year.notna() & ~s.fresnel_year.eq(s.optic_proxy_year).fillna(False)
    ).any():
        raise ValueError("Review optic evidence")
    s["year_fresnel_first_installed"] = s.pop("fresnel_year")
    s["year_fresnel_upgrade"] = s.year_fresnel_first_installed.where(
        s.kind.ne("original")
    )
    s["fresnel_install_type"] = s.pop("kind").fillna("unreviewed")
    s.loc[s.fresnel_install_type.eq("new_tower"), CO[0]] = True
    s.loc[s.fresnel_install_type.eq("characteristic_change"), CO[-1]] = True
    s["pure_fresnel_conversion_candidate"] = s.fresnel_install_type.eq("retrofit") & ~s[
        CO
    ].any(axis=1)

    # The source can mention the first light of multiple towers and neighbouring stations.
    # Keep unselected mentions for audit, without assigning station-level treatment.
    e = events.copy()
    e["extracted_event_id"] = e.event_id
    e["extracted_event_type"] = e.event_type
    e["extracted_year"] = e.event_year
    e["review_source"] = None
    by = s.set_index("chronicle_id")
    mask = e.event_type.eq("first_lit") | e.event_type.str.startswith("fresnel_")
    e.loc[mask, "confidence"] = "review_required"
    seen_lights = set()
    for i, r in e.loc[mask].iterrows():
        st = by.loc[r.chronicle_id]
        if r.event_type == "first_lit":
            quote = str(r.evidence_quote).lower()
            kind = "light_date_review"
            if "current/last" in quote:
                kind = "current_tower_first_lit"
            elif "station established" in quote:
                kind = "station_establishment_claim"
            elif "built:" in quote:
                kind = "construction_claim"
            if (
                pd.notna(st.year_first_lit)
                and r.event_year == st.service_proxy_year
                and r.chronicle_id not in seen_lights
            ):
                seen_lights.add(r.chronicle_id)
                kind = "first_lit"
                e.at[i, "event_year"] = st.year_first_lit
                e.at[i, "evidence_quote"] = st.evidence_first_lit
                e.at[i, "review_source"] = (
                    st.additional_source
                    if pd.notna(st.additional_source)
                    else st.source_url
                )
                e.at[i, "confidence"] = "high"
                e.at[i, "event_date_raw"] = str(st.year_first_lit)
                e.at[i, "event_precision"] = "year"
        else:
            kind = "optic_date_review"
            if (
                pd.notna(st.year_fresnel_first_installed)
                and r.event_year == st.year_fresnel_first_installed
            ):
                kind = {
                    "original": "fresnel_original",
                    "new_tower": "fresnel_new_tower",
                    "retrofit": "fresnel_conversion",
                    "characteristic_change": "fresnel_with_characteristic_change",
                }[st.fresnel_install_type]
                e.at[i, "evidence_quote"] = st.evidence_fresnel
                e.at[i, "review_source"] = st.source_url
                e.at[i, "confidence"] = "high"
        e.at[i, "event_type"] = kind
        e.at[i, "event_id"] = (
            "claim:"
            + hashlib.sha256(
                f"{r.event_id}|{kind}|{e.at[i, 'event_year']}".encode()
            ).hexdigest()
        )
    # Each accepted paired observation must have an event-level trace.
    for col, kind in [
        ("year_first_lit", "first_lit"),
        ("year_fresnel_first_installed", "fresnel_"),
    ]:
        found = e.loc[e.event_type.str.startswith(kind), ["chronicle_id", "event_year"]]
        expected = s.loc[s[col].notna(), ["chronicle_id", col]]
        if set(map(tuple, expected.values)) != set(map(tuple, found.values)):
            raise ValueError(
                f"Missing {col} event: {set(map(tuple, expected.values)) - set(map(tuple, found.values))}"
            )
    return s, e
