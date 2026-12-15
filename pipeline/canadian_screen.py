"""Independent concordance of Canadian inquiry and register references. No event pooling."""

import json
from pathlib import Path

import pandas as pd
from .sources import OUT, sha, write

BASE = OUT / "canada_inquiries"
ROOT = OUT / "research_only/canada"
REVIEW = Path("research/validation/canada_dates.csv")
INQUIRIES = BASE / "ca_inquiries_le1913.parquet"
LOSSES = OUT / "research_only/maritime/losses.parquet"
REGISTER = BASE / "ca_wrecks_register_all.parquet"


def project(t, inquiry):
    if (
        not t.record_uid.is_unique
        or t.record_uid.isna().any()
        or not t.window_status.str.startswith("in_window_le_1913").all()
        or t.incident_year.gt(1913).any()
        or not t.ia_details_url.str.startswith("https://archive.org/details/").all()
    ):
        raise ValueError("Unexpected Canadian records")
    cols = """record_uid source_id record_sha256 ia_details_url source_pdf_sha256
        incident_date_precision verification_status cause_harmonized vessel_name_raw
        lighthouses_mentioned_count""".split()
    a = t[cols].copy()
    a["series"] = "inquiry" if inquiry else "register"
    a["page"] = t.pdf_page_start if inquiry else t.pdf_page
    a["page_end"] = t.pdf_page_end if inquiry else t.pdf_page
    a["year"] = t.incident_year.astype("Int64")
    a["loss_day"] = pd.to_datetime(
        t.incident_date_iso.where(t.incident_date_precision.eq("day")),
        format="%Y-%m-%d",
    )
    if (a.loss_day.notna() & (a.year.isna() | a.loss_day.dt.year.ne(a.year))).any():
        raise ValueError("Conflicting calendar")
    a["hearing_day"] = (
        pd.to_datetime(t.inquiry_date_iso, format="%Y-%m-%d") if inquiry else pd.NaT
    )
    # The fiscal reporting period can include cases carried over from an earlier year.
    a["hearing_precedes_loss"] = a.hearing_day.lt(a.loss_day)
    a.loc[a.hearing_precedes_loss, ["year", "loss_day", "hearing_day"]] = pd.NA
    a["duplicate_of"] = t.internal_duplicate_of_uid if inquiry else None
    a["year_source"] = t.year_source
    a["quality_review"] = a.hearing_precedes_loss | (
        t.has_quality_flag if inquiry else ~t.row_quality_tier.eq("clean")
    )
    a["duplicate"] = (
        t.internal_duplicate_of_uid.notna() if inquiry else t.is_printed_duplicate_row
    )
    a["clock_role"] = t.time_anchor_role if inquiry else None
    a["stranding_clock"] = (
        t.incident_time_24h.where(
            t.time_anchor_role.eq("incident_stranding")
            & t.cause_harmonized.eq("stranding_or_grounding")
            & t.verification_status.eq("ai_visually_verified_against_scan")
        )
        if inquiry
        else None
    )
    a["light_text"] = t.light_regime_explicit
    a["visibility_text"] = t.visibility_explicit
    a["has_printed_coordinates"] = (
        False
        if inquiry
        else t.incident_lat_printed.notna() & t.incident_lon_printed.notna()
    )
    a["causal_eligible"] = False
    return a


def concordance(x, y, review):
    s = x[x.linked_casualty_uid.notna()]
    links = s[["record_uid", "linked_casualty_uid"]].rename(
        columns={"record_uid": "inquiry_uid", "linked_casualty_uid": "register_uid"}
    )
    for key, table, uid in [
        ("inquiry", x, "inquiry_uid"),
        ("register", y, "register_uid"),
    ]:
        p = project(table, key == "inquiry").set_index("record_uid")
        if not links[uid].isin(p.index).all():
            raise ValueError("Unknown link")
        links[key + "_day"] = links[uid].map(p.loss_day)
        links[key + "_pdf_page"] = links[uid].map(p.page)
        links[key + "_duplicate"] = links[uid].map(p.duplicate)
    links["difference_days"] = (links.register_day - links.inquiry_day).dt.days.astype(
        "Int64"
    )
    links["multiple_inquiries"] = links.register_uid.duplicated(keep=False)
    links["scan_day_conflict"] = links.difference_days.ne(0).fillna(False)
    c = links[links.scan_day_conflict].copy()
    c["inquiry_mmdd"] = c.inquiry_day.dt.strftime("%m-%d")
    c["register_mmdd"] = c.register_day.dt.strftime("%m-%d")
    keys = review.drop(columns="ship")
    if len(c) != len(keys) or len(
        c.merge(keys, on=list(keys.columns), validate="1:1")
    ) != len(c):
        raise ValueError("Calendar comparison differs from scan review")
    links["confirmed_identity"] = False
    return links


def maritime_overlap(refs, x, y, losses):
    """Compare named ships on exact and nearby days, excluding known duplicate rows."""
    from .inquiry_overlap import names

    ns = losses[
        losses.source_id.eq("ca_ns_shipwrecks") & losses.loss_date_precision.eq("day")
    ].copy()
    if (
        ns.causal_eligible.any()
        or ns.invalid_calendar_date.any()
        or not ns.reference_id.is_unique
    ):
        raise ValueError("Unexpected maritime sample")
    ns["source_day"] = pd.to_datetime(
        ns[["loss_year", "loss_month", "loss_day"]]
        .astype(int)
        .set_axis(["year", "month", "day"], axis=1)
    )
    ns["key"] = ns.vessel_name.map(names)
    subset = refs[
        ~refs.duplicate & ~refs.hearing_precedes_loss & refs.loss_day.notna()
    ].copy()
    normalized = pd.concat([u.set_index("record_uid").vessel_name_norm for u in (x, y)])
    subset["key"] = subset.record_uid.map(normalized).map(names)
    a = (
        subset.explode("key")
        .dropna(subset=["key"])
        .merge(
            ns.explode("key").dropna(subset=["key"])[
                ["key", "source_day", "reference_id", "cause_harmonized"]
            ],
            on="key",
            suffixes=("", "_ns"),
        )
        .drop_duplicates(["record_uid", "reference_id"])
    )
    a["difference_days"] = (a.source_day - a.loss_day).dt.days
    a["same_cause"] = (
        a.cause_harmonized.eq(a.cause_harmonized_ns)
        & a.cause_harmonized.notna()
        & ~a.cause_harmonized.eq("unknown")
    )
    a["identity_confirmed"] = False
    return (
        a.loc[
            a.difference_days.abs().le(31),
            [
                "record_uid",
                "reference_id",
                "difference_days",
                "same_cause",
                "identity_confirmed",
                "causal_eligible",
            ],
        ]
        .sort_values(["record_uid", "reference_id"])
        .reset_index(drop=True)
    )


def build():
    files = [
        INQUIRIES,
        REGISTER,
        LOSSES,
        Path("pipeline/inquiry_overlap.py"),
        REVIEW,
        Path("pipeline/canadian_screen.py"),
    ]
    x, y = [pd.read_parquet(p) for p in files[:2]]
    src = pd.concat(
        [q[["source_pdf_rel", "source_pdf_sha256"]] for q in (x, y)]
    ).drop_duplicates()
    if not src.source_pdf_rel.is_unique or src.source_pdf_sha256.nunique() != len(src):
        raise ValueError("Duplicate scan")
    for name, digest in src.itertuples(index=False):
        p = Path(name)
        if (
            not p.resolve().is_relative_to(Path("data/raw/canada_inquiries").resolve())
            or sha(p) != digest
        ):
            raise ValueError("Scan changed")
        files.append(p)
    refs = pd.concat([project(x, True), project(y, False)], ignore_index=True)
    links = concordance(x, y, pd.read_csv(REVIEW))
    if not refs.record_uid.is_unique:
        raise ValueError("Duplicate document row")
    ROOT.mkdir(parents=True, exist_ok=True)
    overlap = maritime_overlap(refs, x, y, pd.read_parquet(LOSSES))
    outputs = {}
    for filename, frame in [
        ("references.parquet", refs),
        ("links.parquet", links),
        ("overlap.parquet", overlap),
    ]:
        frame.to_parquet(ROOT / filename, index=False, compression="zstd")
        outputs[filename] = sha(ROOT / filename)
    stats = dict(
        gate="document_references_only",
        scans=len(src),
        hearing_before_loss=int(refs.hearing_precedes_loss.sum()),
        ns_pairs=len(overlap),
        ns_exact_day=int(overlap.difference_days.eq(0).sum()),
        investigations=len(x),
        register_rows=len(y),
        linked=len(links),
        distinct_register_links=links.register_uid.nunique(),
        day_comparable=int(links.difference_days.notna().sum()),
        day_conflicts=int(links.scan_day_conflict.sum()),
        duplicated_rows=int(refs.duplicate.sum()),
        clock_strandings=int(refs.stranding_clock.notna().sum()),
        printed_pairs=int(refs.has_printed_coordinates.sum()),
        linked_with_printed_coordinates=int(
            refs[refs.record_uid.isin(links.register_uid)].has_printed_coordinates.sum()
        ),
        clocks_with_date=int(
            (refs.stranding_clock.notna() & refs.loss_day.notna()).sum()
        ),
        human_review=False,
        causal_eligible=False,
    )
    print(stats)
    write(
        ROOT / "report.json",
        dict(**stats, inputs={str(p): sha(p) for p in files}, outputs=outputs),
    )


def verify(folder):
    doc = json.loads((folder / "report.json").read_bytes())
    if (
        doc["gate"] != "document_references_only"
        or doc["causal_eligible"]
        or doc["human_review"]
        or any(sha(Path(k)) != v for k, v in doc["inputs"].items())
        or any(sha(folder / k) != v for k, v in doc["outputs"].items())
    ):
        raise ValueError("Stale Canada concordance")
    d = pd.read_parquet(folder / "references.parquet")
    a = pd.read_parquet(folder / "links.parquet")
    o = pd.read_parquet(folder / "overlap.parquet")
    if (
        o.identity_confirmed.any()
        or o.causal_eligible.any()
        or not o.record_uid.isin(d[~d.duplicate & d.loss_day.notna()].record_uid).all()
        or d.causal_eligible.any()
        or a.confirmed_identity.any()
        or not d.record_uid.is_unique
        or d.loc[d.incident_date_precision.ne("day"), "loss_day"].notna().any()
        or not a.inquiry_uid.isin(d[d.series.eq("inquiry")].record_uid).all()
        or not a.register_uid.isin(d[d.series.eq("register")].record_uid).all()
    ):
        raise ValueError("Invalid document boundaries")


if __name__ == "__main__":
    build()
    verify(ROOT)
