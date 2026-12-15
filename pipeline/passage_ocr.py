"""Purposive recovery of incident-time passages. Do not use this selected set to estimate incidence."""

import gzip
import json
import re
from pathlib import Path
from difflib import SequenceMatcher
import pandas as pd
from .ocr import ROOT
from .sources import OUT, sha, write

PROMPT = """This is a historical shipping record. Transcribe only printed passages about a single vessel stranding, striking a rock or running aground, with explicit visibility (fog, mist, clear weather) or light (night, daylight) at the time. Ignore weather of later rescue operations. Keep only the original wording, punctuation, name, location and timing. Do not interpret, complete missing text or join separate entries. Give one verbatim passage per line. Return NONE if no such record is legible."""
INDEX = OUT / "archives/index/per_volume"
CAT = OUT / "archives/manifests/volume_catalog.parquet"
VIS = r"\b(clear (?:weather|night)|weather (?:was )?clear|thick fog|dense fog|clear and|fine and clear)\b"
LIGHT = r"\b(night|dark|daylight|midnight|noon)\b"
CAUSE = r"\b(wrecked|stranded|grounded|aground|struck|ashore)\b"
SERIES = {
    "uslss_annual_report",
    "india_wrecks_casualties",
    "uk_rnli_lifeboat_wreck_register",
    "canada_marine_fisheries",
}
OUTDIR = OUT / "research_only/passages"


def eligible():
    meta = pd.read_parquet(CAT)
    for v in (
        meta[meta.series.isin(SERIES) & meta.duplicate_of.isna()]
        .sort_values("volume_id")
        .itertuples()
    ):
        if v.volume_id == "annualreportope04servgoog":
            raise ValueError("Duplicate scan")
        with gzip.open(INDEX / (v.volume_id + "_pages.jsonl.gz")) as f:
            for row in map(json.loads, f):
                s = " ".join(row["text"].split())
                if all(re.search(k, s, re.I) for k in [VIS, LIGHT, CAUSE]):
                    yield (v.volume_id, int(row["pdf_page"])), s


def reads():
    for run in sorted(ROOT.glob("passages-*/request.json")):
        for k, v in json.loads(run.read_bytes())["inputs"].items():
            p = run.parent / (k + ".json")
            if p.exists():
                yield (Path(v["pdf"]).stem, v["page"]), p


def inputs(pilot):
    seen = dict(reads())
    todo = [k for k, _ in eligible() if k not in seen]
    if pilot:
        todo = todo[:: max(len(todo) // 5, 1)][:5]
    if not todo or len(todo) > 225:
        raise ValueError("Check passage budget")
    return [(v, n, 2000, 2000, PROMPT) for v, n in todo]


def tokens(s):
    return re.findall(r"[a-z0-9]+", re.sub(r"-\s+", "", s.lower()))


def review_events(d, path=Path("research/validation/passage_review.csv")):
    keys = ["volume", "pdf_page", "line", "sha256"]
    flags = [
        "scan_readable",
        "single_stranding_verified",
        "date_within_fy",
        "event_time_verified",
        "event_visibility_verified",
        "overlap_within_38",
    ]
    categories = [
        "event_light_category",
        "event_visibility_category",
        "location_basis",
        "transcript_issue",
    ]
    selected = d.loc[d.review & d.visibility & d.light, keys]
    annotations = pd.read_csv(path, usecols=keys + flags + categories)
    if (
        not annotations[flags].isin([0, 1]).all().all()
        or annotations.isna().any().any()
    ):
        raise ValueError("Incomplete passage flags")
    x = selected.merge(
        annotations, on=keys, how="outer", validate="1:1", indicator=True
    )
    if not x.pop("_merge").eq("both").all() or len(x) != 38:
        raise ValueError("Unmatched passage or changed transcript")
    joint = (
        x.scan_readable.eq(1)
        & x.event_time_verified.eq(1)
        & x.event_visibility_verified.eq(1)
    )
    single = (
        joint
        & x.single_stranding_verified.eq(1)
        & x.date_within_fy.eq(1)
        & x.overlap_within_38.eq(0)
    )
    x["explicit_stratum"] = (
        single
        & x.event_light_category.isin(["night_explicit", "daylight_explicit"])
        & x.event_visibility_category.isin(["fog", "clear_confirmed"])
    )
    x["causal_eligible"] = False
    x["review_source"] = "agent_visual_purposive"
    strata = x.loc[x.explicit_stratum]
    return x, dict(
        sha256=sha(path),
        rows=len(x),
        time_visibility=int(joint.sum()),
        single_in_period=int(single.sum()),
        explicit=len(strata),
        cells=pd.crosstab(
            strata.event_light_category, strata.event_visibility_category
        ).to_dict(),
        issues=x.transcript_issue.value_counts().to_dict(),
    )


def compare():
    rows = []
    sources = dict(eligible())
    seen = {}
    for key, path in reads():
        if key in seen:
            raise ValueError("Repeated passage")
        seen[key] = sha(path)
        raw = tokens(sources[key])
        response = json.loads(path.read_bytes())
        for i, line in enumerate(response["text"].splitlines()):
            words = tokens(line)
            if words == ["none"] or not words:
                continue
            match = SequenceMatcher(None, words, raw, autojunk=False)
            blocks = match.get_matching_blocks()
            longest = max(x.size for x in blocks)
            # Bound the text window to prevent spurious matches across incidents.
            anchor = max(blocks, key=lambda x: x.size)
            start = max(0, anchor.b - anchor.a - 10)
            window = raw[start : start + len(words) + 20]
            fit = sum(
                b.size
                for b in SequenceMatcher(
                    None, words, window, autojunk=False
                ).get_matching_blocks()
            ) / len(words)
            event = bool(
                re.search(
                    CAUSE + r"|\b(?:came|went|drove|driven|run|ran) on shore\b",
                    line,
                    re.I,
                )
            )
            light = bool(re.search(LIGHT, line, re.I))
            visibility = bool(
                re.search(r"\b(fog(?:gy)?|mist(?:y)?|clear)\b", line, re.I)
            )
            rows.append(
                dict(
                    volume=key[0],
                    pdf_page=key[1],
                    line=i,
                    sha256=seen[key],
                    text=line,
                    word_count=len(words),
                    max_run=longest,
                    aligned_share=fit,
                    event=event,
                    light=light,
                    visibility=visibility,
                    review=bool(
                        response["ended"]
                        and event
                        and (light or visibility)
                        and longest >= 6
                        and fit >= 0.8
                    ),
                    causal_eligible=False,
                )
            )
    if not rows:
        raise ValueError("No extracted text")
    d = pd.DataFrame(rows)
    x, audit = review_events(d)
    OUTDIR.mkdir(exist_ok=True, parents=True)
    x.to_parquet(OUTDIR / "review.parquet", index=False, compression="zstd")
    d.to_parquet(OUTDIR / "passages.parquet", index=False, compression="zstd")
    stats = dict(
        eligible_pages=len(sources),
        read_pages=len(seen),
        volumes=len({k[0] for k in seen}),
        lines=len(rows),
        supported=int(d.review.sum()),
        joint=int((d.review & d.visibility & d.light).sum()),
        visual_review=audit,
        review_sha256=sha(OUTDIR / "review.parquet"),
        causal_eligible=0,
        sha256=sha(OUTDIR / "passages.parquet"),
    )
    write(OUTDIR / "report.json", stats)
    print(stats)


if __name__ == "__main__":
    compare()
