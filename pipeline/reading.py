"""Independent reading and matched checks of literal retrieval. No historic effect estimates."""

import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd

from .inquiries.extract_utils import extract_clock_mentions
from .sources import sha

BLIND = Path("research/validation/rothery.csv")
PDF = Path("data/raw/rothery/adigestjudgment00rothgoog.pdf")
RECEIPT = PDF.with_suffix(".receipt.json")


EXTRA = BLIND.with_name("rothery_extra.csv")
XML = Path("data/raw/inquiries/volumes") / PDF.stem / (PDF.stem + "_djvu_xml.xml")


def check_quotes(frame, pages, limits):
    total = 0
    for r in frame.itertuples():
        lo, hi = limits[r.record_uid]
        for n, quote in zip(
            r.evidence_pages.split("|"), r.evidence.split(" […] "), strict=True
        ):
            p = int(n)
            if not lo <= p <= hi or not quote.strip() or quote not in pages[p]:
                raise ValueError(f"Quote not found on page {p} of {r.record_uid}")
            total += 1
    return total


def read_reference(ref, t):
    s = t[t.series.eq("uk_bot_rothery_digest")]
    if (
        set(ref.record_uid) != set(s.record_uid)
        or ref.record_uid.duplicated().any()
        or not ref.reviewed.eq(1).all()
        or not ref.light.isin(["day", "night", "unknown"]).all()
        or not ref.visibility.isin(
            ["fog", "haze", "thick", "clear", "other", "unknown"]
        ).all()
        or not ref.primary_stranding.isin(["0", "1", "unknown"]).all()
        or not ref.event_time_local.dropna()
        .str.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
        .all()
        or not ref.event_time_local.notna().equals(ref.time_precision.notna())
    ):
        raise ValueError("Incomplete or invalid reading")
    duplicates = ref.duplicate_of.notna()
    if (
        not ref.loc[duplicates, "duplicate_of"]
        .isin(ref.loc[~duplicates, "record_uid"])
        .all()
    ):
        raise ValueError("Ambiguous duplicate linkage")
    joined = ref.merge(
        s[["record_uid", "page_start", "page_end"]],
        on="record_uid",
        validate="one_to_one",
    )
    if not joined.scan_page.between(joined.page_start, joined.page_end).all():
        raise ValueError("Outside scan range")
    pd.to_datetime(ref.event_date_iso, format="%Y-%m-%d")
    reading = ref.drop(columns=["evidence", "notes"]).copy()
    reading["evidence_sha256"] = ref.evidence.map(
        lambda x: hashlib.sha256(x.encode()).hexdigest()
    )
    reading["review_type"] = "agent_reading"
    reading["primary_record"] = ~duplicates
    reading["causal_eligible"] = False
    return reading


def agreement(gold, predicted):
    both = gold.notna() & predicted.notna()
    correct = int((both & gold.eq(predicted)).sum())

    def share(a, b):
        return float(a / b) if b else None

    return dict(
        rows=len(gold),
        reference_known=int(gold.notna().sum()),
        predicted=int(predicted.notna().sum()),
        exact=correct,
        conflicts=int(both.sum()) - correct,
        unsupported=int((predicted.notna() & gold.isna()).sum()),
        matched_precision=share(correct, predicted.notna().sum()),
        matched_recall=share(correct, gold.notna().sum()),
        matched_f1=share(2 * correct, predicted.notna().sum() + gold.notna().sum()),
    )


def compare(text, spans, t, raw):
    receipt = json.loads(RECEIPT.read_bytes())
    if sha(PDF) != receipt["sha256"] or PDF.stat().st_size != receipt["bytes"]:
        raise ValueError("Changed source PDF")
    blind = pd.read_csv(BLIND, dtype={"primary_stranding": str})
    ref = read_reference(blind, t)
    if sha(XML) != "e8d274f22c877a6c9b9af0e23b49525f0449cccb80fa9f65b16162718c73dee5":
        raise ValueError("Source XML changed")
    pages = {
        i: " ".join(" ".join(w.text or "" for w in n.iter("WORD")).split())
        for i, n in enumerate(ET.parse(XML).iter("OBJECT"), 1)
    }
    limits = {r.record_uid: (r.page_start, r.page_end) for r in t.itertuples()}
    n_quotes = check_quotes(blind, pages, limits)
    extra = pd.read_csv(EXTRA, dtype={"parent": str})
    extra["record_uid"] = "uk_bot_rothery_1882#" + extra.pop("parent")
    n_extra = check_quotes(extra, pages, limits)
    extra["supplement_id"] = extra.record_uid + "-S1"
    if not extra.supplement_id.is_unique or set(extra.record_uid) - set(ref.record_uid):
        raise ValueError("Ambiguous supplements")
    pd.to_datetime(extra.event_date_iso, format="%Y-%m-%d")
    extra["evidence_sha256"] = extra.pop("evidence").map(
        lambda x: hashlib.sha256(x.encode()).hexdigest()
    )
    extra["review_type"] = "agent_reading"
    extra["causal_eligible"] = False
    extra["volume_sha256"] = receipt["sha256"]
    ref["pilot"] = ref.record_uid.isin(spans.loc[spans.pilot, "record_uid"])
    ref["volume_sha256"] = receipt["sha256"]
    unique = ref[ref.primary_record].copy()
    case = unique[unique.primary_stranding.eq("1")]
    condition = case.light.isin(["day", "night"]) & case.visibility.isin(
        ["clear", "fog"]
    )
    related = ref.duplicate_of.fillna(ref.record_uid)
    ref["evaluation"] = ref.primary_record & ~related.isin(related[ref.pilot])
    evaluation = ref[ref.evaluation].set_index("record_uid")
    base = raw.set_index("record_uid").loc[evaluation.index]
    found = spans.pivot(
        index="record_uid", columns="field", values="detected_term"
    ).loc[evaluation.index]
    clocks = {}
    chosen = spans[spans.field.eq("clock") & spans.status.eq("literal")]
    for r in chosen.itertuples():
        mentions = extract_clock_mentions(text[r.record_uid])
        clock = [
            a["time_24h"]
            for a in mentions
            if a["start"] == r.start and a["end"] == r.end
        ]
        if len(clock) != 1:
            raise ValueError("Clock offset lost")
        clocks[r.record_uid] = clock[0]
    times = pd.Series(clocks, dtype="string").reindex(evaluation.index)
    weather = base.visibility_explicit.map(
        {
            "clear": "clear",
            "fog": "fog",
            "fog_dense": "fog",
            "thick_weather": "thick",
            "mist_or_haze": "haze",
        }
    )
    metrics = {}
    for field, reference, regex, ranking in [
        ("clock", evaluation.event_time_local, base.incident_time_24h, times),
        ("weather", evaluation.visibility, weather, found.weather),
        ("light", evaluation.light, base.light_regime_explicit, found.light),
    ]:
        g = reference.replace({"unknown": None, "other": None})
        metrics[field] = {
            "ocr_parser": agreement(g, regex),
            "retrieval": agreement(g, ranking),
        }
    return (
        ref,
        extra,
        dict(
            readings=len(ref),
            quotes=n_quotes,
            supplemental_strandings=len(extra),
            supplemental_quotes=n_extra,
            supplemental_joint=int(
                (
                    extra.light.isin(["day", "night"])
                    & extra.visibility.isin(["clear", "fog"])
                ).sum()
            ),
            unrepeated=len(unique),
            primary_strandings=len(case),
            joint_regime_visibility=int(condition.sum()),
            strandings_with_clock=int(case.event_time_local.notna().sum()),
            strandings_with_date=int(case.event_date_iso.notna().sum()),
            strandings_with_place=int(case.place.notna().sum()),
            strandings_table=pd.crosstab(case.light, case.visibility).to_dict(
                orient="index"
            ),
            evaluation=metrics,
            human_verified=False,
        ),
    )
