"""Links to inquiry evidence only. Do not append investigation rows to the historical outcome."""

import json
from pathlib import Path
import re

import pandas as pd

from .sources import OUT, sha, write
from .judgments import ROOT, MODEL, PILOT, FIELDS, texts, locate, digest
from .evidence import PROMPT, signature, candidates
import numpy as np

SOURCE = OUT / "inquiries/inquiries_canonical_pre1914.parquet"
BAD_TIME = {f"uk_bot_rothery_1882#{i:03d}" for i in [42, 54, 95, 106, 122, 143, 181]}
INTERVAL = "uk_bot_rothery_1882#025"
WIRELESS = "uk_bot_titanic_1912#001"
COORD = "nm_1884_v53#0211"


def catalogue(x):
    cols = """record_uid record_sha256 source_id source_url source_file_sha256 rights_class series
      page_start page_end vessel_name_raw official_inquiry_no incident_date_iso incident_date_precision
      inquiry_date_iso dedup_cluster_size cause_harmonized verification_status
      has_printed_location_or_coords has_printed_coords has_incident_time has_light_regime_explicit
      has_visibility_explicit overlap_existing_maritime_flag overlap_existing_archives_flag""".split()
    if (
        x.record_uid.duplicated().any()
        or x.record_sha256.duplicated().any()
        or not x.is_canonical_in_cluster.all()
        or not x.rights_class.eq("public_domain_pre1914").all()
        or not x.source_url.str.startswith("https://archive.org/details/").all()
        or not x.verification_status.eq("extracted_ocr_unverified").all()
        or not (BAD_TIME | {WIRELESS, INTERVAL, COORD}) <= set(x.record_uid)
        or x.incident_year.gt(1913).any()
    ):
        raise ValueError("Unreviewed change of scope")
    t = x[cols].copy()
    # Preserve the uncorrected readings, never use the inquiry date to fill a gap.
    loss = pd.to_datetime(x.incident_date_iso, format="%Y-%m-%d")
    hearing = pd.to_datetime(x.inquiry_date_iso, format="%Y-%m-%d")
    delay = (hearing - loss).dt.days
    t["review_chronology"] = delay.gt(730) | delay.lt(0) | loss.dt.year.lt(1876)
    t["clock_misattributed"] = x.record_uid.isin(BAD_TIME)
    t["clock_interval"] = x.record_uid.eq(INTERVAL)
    t["weather_from_prior_message"] = x.record_uid.eq(WIRELESS)
    t["coordinate_suspect"] = x.record_uid.eq(COORD)
    t["causal_eligible"] = False
    return t.rename(
        columns={
            "incident_date_iso": "loss_date_ocr",
            "inquiry_date_iso": "hearing_date_ocr",
            "has_incident_time": "clock_detected",
            "has_light_regime_explicit": "light_detected",
            "has_visibility_explicit": "weather_detected",
        }
    )


def classify(field, value):
    # Text categories for diagnostic comparisons only. No affirmative inference from silence.
    if value is None:
        return None
    if field == "light":
        choices = {
            "night": r"night|nighttime|darkness",
            "day": r"daylight|daytime|day-break|daybreak|broad day",
        }
    elif field == "weather":
        choices = {
            "clear": r"clear|good visibility",
            "fog": r"fog|foggy",
            "haze": r"hazy|haze|mist|misty",
            "thick": r"thick",
        }
    else:
        return None
    if re.search(r"(?i)\b(no|never|not|without|neither|clear of|clear the)\b", value):
        return None
    tags = [
        k for k, p in choices.items() if re.search(r"(?i)\b(?:" + p + r")\b", value)
    ]
    return tags[0] if len(tags) == 1 else None


def ranking(body, output):
    choices = candidates(body)
    if set(output) != {k for k, v in choices.items() if v}:
        raise ValueError("Unexpected response fields")
    for field in FIELDS:
        spans = choices[field]
        if not spans:
            yield field, "no_candidate", None, None, 0, None
            continue
        logits = np.asarray(output[field], dtype=float)
        if logits.shape != (1 + len(spans),) or not np.isfinite(logits).all():
            raise ValueError("Choice set or logits changed")
        i = int(logits.argmax())
        gap = round(float(logits[i] - np.delete(logits, i).max()), 6)
        if i and gap > 0:
            yield field, "literal", *spans[i - 1], len(spans), gap
        else:
            yield field, "unknown", None, None, len(spans), gap


def aligned(text, records):
    rows = []
    cases = set()
    for path in records:
        data = json.loads(path.read_bytes())
        keys = set(data["items"])
        if (
            data["prompt"] != PROMPT
            or tuple(data["model"]) != MODEL
            or data["code"] != signature()
            or keys & cases
            or keys != set(data["inputs"])
            or not keys <= text.keys()
        ):
            raise ValueError("Changed or overlapping inference batch")
        cases.update(keys)
        for k, out in data["items"].items():
            body = text[k]
            if (
                data["inputs"][k] != digest(body)
                or (int(k.split("#")[1]) in PILOT) != data["pilot"]
            ):
                raise ValueError("Changed OCR or split")
            for field, status, start, end, available, gap in ranking(body, out):
                match = body[start:end] if status == "literal" else None
                rows.append(
                    dict(
                        record_uid=k,
                        job=path.stem,
                        pilot=data["pilot"],
                        text_sha256=digest(body),
                        field=field,
                        status=status,
                        start=start,
                        end=end,
                        quote_sha256=digest(match) if match else None,
                        choices=available,
                        logit_gap=gap,
                        detected_term=classify(field, match),
                        causal_eligible=False,
                    )
                )
    if cases != text.keys() or len(rows) != len(text) * len(FIELDS):
        raise ValueError("Partial judgment panel")
    return (
        pd.DataFrame(rows)
        .astype({"start": "Int64", "end": "Int64"})
        .sort_values(["record_uid", "field"])
        .reset_index(drop=True)
    )


def build():
    t = catalogue(pd.read_parquet(SOURCE))
    files = [ROOT / "ranking-01.json", ROOT / "ranking-02.json"]
    source = texts()
    z = aligned(source, files)
    diagnostics = {}
    pilots = [ROOT / "judgments-01.json", ROOT / "judgments-02.json"]
    for original in pilots:
        pilot0 = json.loads(original.read_bytes())
        if set(pilot0["items"]) != set(z.loc[z.pilot, "record_uid"]) or any(
            pilot0["inputs"][k] != digest(source[k]) for k in pilot0["items"]
        ):
            raise ValueError("Different comparison pilot")
        parsed = [locate(raw, source[k]) for k, raw in pilot0["items"].items()]
        diagnostics[original.stem] = dict(
            valid_schema=sum(r["clock"][0] != "invalid_json" for r in parsed),
            literal_impact=sum(r["impact"][0] == "literal" for r in parsed),
            unknown_impact=sum(r["impact"][0] == "unknown" for r in parsed),
        )
    if set(t.loc[t.series.eq("uk_bot_rothery_digest"), "record_uid"]) != set(
        z.record_uid
    ):
        raise ValueError("Unresolved judgments")
    paths = [
        SOURCE,
        *files,
        *pilots,
        Path("pipeline/evidence.py"),
        *[
            Path("pipeline") / f
            for f in (
                "judgments.py",
                "case_index.py",
                "inquiries/parse.py",
                "inquiries/extract_utils.py",
            )
        ],
    ]
    paths.extend(Path(k) for k in pd.read_parquet(SOURCE).source_file_rel.unique())
    from .reading import (
        compare,
        BLIND,
        PDF,
        RECEIPT,
        EXTRA,
        XML,
        PLACES,
        GAZETTEER,
        anchors,
    )

    reading, extra, comparisons = compare(source, z, t, pd.read_parquet(SOURCE))
    paths.extend(
        [
            Path("pipeline/reading.py"),
            BLIND,
            PDF,
            RECEIPT,
            EXTRA,
            XML,
            OUT / "inquiries/inquiries_rothery_1876_1880.parquet",
        ]
    )
    paths.extend([PLACES, GAZETTEER, Path("pipeline/incident_context.py")])
    from .inquiry_overlap import coincidences, LOSSES

    paths.extend([LOSSES, Path("pipeline/inquiry_overlap.py")])
    overlap, comparisons["date_match"] = coincidences(reading, extra, t)
    places = anchors(reading, extra)
    comparisons["locations"] = places.scope.value_counts().to_dict()
    comparisons["solar"] = {
        d: places[f"solar_{d}min"].value_counts().to_dict() for d in (30, 60, 90)
    }
    assets = {}
    for name, frame in [
        ("reports", t),
        ("spans", z),
        ("readings", reading),
        ("supplements", extra),
        ("anchors", places),
        ("coincidences", overlap),
    ]:
        p = ROOT / (name + ".parquet")
        frame.to_parquet(p, index=False, compression="zstd")
        assets[p.name] = sha(p)
    report = dict(
        gate="evidence_only",
        causal_eligible=False,
        model=MODEL,
        prompt_sha256=digest(PROMPT),
        discarded_pilots=diagnostics,
        comparison=comparisons,
        records=len(t),
        judgments=len(source),
        unique_volumes=t.source_id.nunique(),
        chronology_review=int(t.review_chronology.sum()),
        clock_flags=int(t.clock_misattributed.sum()),
        literal_all_five=int(z.status.eq("literal").groupby(z.record_uid).all().sum()),
        counts={
            str(pilot): pd.crosstab(a.field, a.status).to_dict(orient="index")
            for pilot, a in z.groupby("pilot")
        },
        inputs={str(p): sha(p) for p in paths},
        assets=assets,
    )
    write(ROOT / "report.json", report)
    print({k: v for k, v in report.items() if k not in {"inputs", "assets"}})


def verify(folder):
    info = json.loads((folder / "report.json").read_bytes())
    if (
        info["gate"] != "evidence_only"
        or info["causal_eligible"]
        or any(sha(Path(k)) != v for k, v in info["inputs"].items())
        or any(sha(folder / k) != v for k, v in info["assets"].items())
    ):
        raise ValueError("Stale inquiry evidence")
    t = pd.read_parquet(folder / "reports.parquet")
    z = pd.read_parquet(folder / "spans.parquet")
    reader = pd.read_parquet(folder / "readings.parquet")
    links = pd.read_parquet(folder / "coincidences.parquet")
    if (
        links.identity_confirmed.any()
        or links.causal_eligible.any()
        or links.duplicated(["episode_id", "loss_uid"]).any()
        or not links.name_score.between(75, 100).all()
    ):
        raise ValueError("Improper overlap promotion")
    anchors = pd.read_parquet(folder / "anchors.parquet")
    if (
        anchors.position_observed.any()
        or anchors.causal_eligible.any()
        or anchors.historical_exposure.notna().any()
        or not anchors.episode_id.is_unique
    ):
        raise ValueError("Place improperly promoted to casualty")
    extra = pd.read_parquet(folder / "supplements.parquet")
    if (
        extra.causal_eligible.any()
        or not extra.supplement_id.is_unique
        or not extra.record_uid.isin(reader.record_uid).all()
    ):
        raise ValueError("Invalid inquiry supplements")
    if (
        reader.causal_eligible.any()
        or reader.record_uid.duplicated().any()
        or set(reader.record_uid) != set(z.record_uid)
    ):
        raise ValueError("Invalid independent readings")
    if (
        t.causal_eligible.any()
        or z.causal_eligible.any()
        or not z.record_uid.isin(t.record_uid).all()
        or len(t) != info["records"]
        or z.duplicated(["record_uid", "field"]).any()
        or len(z) != len(FIELDS) * info["judgments"]
        or not z.quote_sha256.notna().eq(z.status.eq("literal")).all()
    ):
        raise ValueError("Unverified inquiry linkage")


if __name__ == "__main__":
    build()
    verify(ROOT)
