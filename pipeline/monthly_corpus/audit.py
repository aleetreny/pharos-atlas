"""Exact comparisons in printed units, with separate external and legacy counts."""

import json
import re
from collections import Counter
from decimal import Decimal
from itertools import product

from pipeline.cells.audit import REFERENCE, reference

from .reader import FIELDS, HERE, LEGACY, MONTHS, OUT, ROOT, layouts, plan, read, records, sha


def parse_label(token, scale=1):
    if token == "?":
        return None
    if token == ".":
        return 0
    pattern = r"\d+\.\d{2}" if scale == 100 else r"\d+"
    if not re.fullmatch(pattern, token):
        raise ValueError(f"Invalid label {token!r} for scale {scale}")
    return int(Decimal(token) * scale)


def external_labels():
    headers = records("blind.csv")
    if tuple(headers[0])[2:] != FIELDS:
        raise ValueError("Visual fields out of physical order")
    labels = {}
    for line in (HERE / "body.txt").read_text().splitlines():
        parts = line.split()
        if len(parts) == 2:
            key = tuple(map(int, parts))
            if key in labels:
                raise ValueError("Duplicate body")
            labels[key] = []
        elif len(parts) == len(FIELDS):
            labels[key].append(parts)
        else:
            raise ValueError("Malformed row in body.txt")
    specs = layouts()
    if set(labels) != set(specs) or len(headers) != len(specs):
        raise ValueError("Visual cohort mismatch")
    for row in headers:
        key = int(row["fiscal_year"]), int(row["pdf_page"])
        if len(labels[key]) != 12 + specs[key][2]:
            raise ValueError(f"Duplicate subtotal or missing month at {key}")
        labels[key].append([row[field] for field in FIELDS])
    return {k: [[parse_label(t, 100 if k[0] == 1876 and j == 5 else 1)
                 for j, t in enumerate(row)] for row in block] for k, block in labels.items()}


def legacy_pages(lock):
    """Use the local (pre-vote) predictions. No new extraction, VLM calls or edits."""
    manifest = json.loads((LEGACY / "manifest.json").read_text())
    if sha(LEGACY / "pages.jsonl") != manifest["output_sha256"]["pages.jsonl"]:
        raise ValueError("Changed legacy pages")
    for path in REFERENCE.values():
        if sha(path) != manifest["input_sha256"][str(path.relative_to(ROOT))]:
            raise ValueError(f"Legacy label mismatch: {path}")
    labels = {group: reference(path) for group, path in REFERENCE.items()}
    for line in (LEGACY / "pages.jsonl").read_text().splitlines():
        page = json.loads(line)
        v = page["source_volume_id"]
        if manifest["input_sha256"][str(read.pdf(v).relative_to(ROOT))] != lock["pdf_sha256"][v]:
            raise ValueError(f"Changed legacy PDF {v}")
        values = labels[page["group"]][page["pdf_page"]]
        truth = [[None if t < 0 else int(t) for t in row] for row in values]
        page.update(legacy_group=page["group"], group="legacy", scale_tonnage=1,
                    registration_error=None)
        for c in page["cells"]:
            c["value"] = c["local_value"]
            c["flags"] = [f for f in c["flags"] if f != "qwen_tiebreak"]
        yield page, truth


def cohort(lock):
    external = [json.loads(line) for line in (OUT / "external.jsonl").read_text().splitlines()]
    expected = plan()
    pages = [*external]
    old = list(legacy_pages(lock))
    pages.extend(p for p, _ in old)
    def identity(p):
        return tuple(p[k] for k in ("group", "source_volume_id", "pdf_page", "fiscal_year", "section"))
    if sorted(map(identity, pages)) != sorted(map(identity, expected)):
        raise ValueError("Predictions differ from frozen sample")
    labels = external_labels()
    for p in external:
        if tuple(p["fields"]) != FIELDS or p["scale_tonnage"] != (100 if p["fiscal_year"] == 1876 else 1):
            raise ValueError("External schema changed")
        yield p, labels[p["fiscal_year"], p["pdf_page"]]
    yield from old


def checked_sum(values):
    return None if any(v is None for v in values) else sum(values)


def same(a, b):
    return a is not None and a == b


def horizontal(row):
    return same(checked_sum(row[:4]), row[4])


def units(value, scale):
    if value is None or scale == 1:
        return value
    return Decimal(value).scaleb(-2)


def check_column(pred, truth, scale=1):
    """The body includes any explicit Unknown row. Neither side fills missing values."""
    if len(pred) != len(truth) or len(pred) not in (13, 14):
        raise ValueError("Incomplete column")
    months, body = checked_sum(pred[:12]), checked_sum(pred[:-1])
    review_sum = checked_sum(truth[:-1])
    internal, printed = same(body, pred[-1]), same(body, truth[-1])
    exact = all(same(a, b) for a, b in zip(pred, truth, strict=True))
    return dict(sum_12_months=units(months, scale), sum_body=units(body, scale),
                read_subtotal=units(pred[-1], scale), review_subtotal=units(truth[-1], scale),
                visual_sum_body=units(review_sum, scale), internal=internal, printed=printed,
                months_only_printed=same(months, truth[-1]),
                subtotal_match=same(pred[-1], truth[-1]), all_positions_match=exact,
                visual_complete=review_sum is not None and truth[-1] is not None,
                visual_consistent=same(review_sum, truth[-1]), missing_body=body is None,
                internal_with_disagreement=internal and any(
                    b is not None and a != b for a, b in zip(pred, truth, strict=True)))


def calendar_period(year, period):
    if period in ("Total", "Unknown"):
        return None
    i = MONTHS.index(period)
    return f"{year - int(i < 6)}-{(i + 6) % 12 + 1:02d}"


def audit_page(p, truth):
    key = {k: p[k] for k in ("group", "source_volume_id", "pdf_page", "fiscal_year", "section")}
    fields, periods, cells = p["fields"], p["periods"], p["cells"]
    n, width = len(periods), len(fields)
    if periods not in (MONTHS + ["Total"], MONTHS + ["Unknown", "Total"]):
        raise ValueError("Unexpected period order")
    if len(truth) != n or any(len(row) != width for row in truth):
        raise ValueError("Visual grid dimensions differ from prediction")
    if [(c["i"], c["j"]) for c in cells] != list(product(range(n), range(width))):
        raise ValueError("Duplicated, missing or unordered cell")
    expected = list(FIELDS)
    if p["group"] == "legacy":
        expected.insert(6, "tonnage_damaged")
        if p["fiscal_year"] != 1888:
            expected[7:9] = ["passengers", "crew"]
    if list(fields) != expected:
        raise ValueError("Unexpected field order")
    raw = [[c["value"] for c in cells[i*width:(i+1)*width]] for i in range(n)]
    scales = [p["scale_tonnage"] if f == "tonnage_lost" else 1 for f in fields]
    checks = []
    for j, field in enumerate(fields):
        result = check_column([r[j] for r in raw], [r[j] for r in truth], scales[j])
        checks.append(dict(**key, column=j, field=field, has_undated_row=n == 14, **result))
    review = [c["field"] for c in checks if not (c["internal"] and c["printed"])]
    mismatches = [c["field"] for c in checks if not c["all_positions_match"]]
    rows, positions = [], []
    for i, period in enumerate(periods):
        unverified = []
        common = dict(**key, period=period, calendar_month=calendar_period(p["fiscal_year"], period),
                      is_total=period == "Total", is_month=i < 12, is_undated=period == "Unknown")
        row = dict(**common, legacy_group=p.get("legacy_group"),
                   horizontal_check=horizontal(raw[i]), visual_horizontal=horizontal(truth[i]),
                   vertical_checks=sum(c["internal"] for c in checks),
                   printed_checks=sum(c["printed"] for c in checks), review_columns=review,
                   mismatch_columns=mismatches, number_of_fields=width,
                   person_order_conflict=p["person_order_conflict"],
                   persons_1=raw[i][-3], persons_2=raw[i][-2], tonnage_damaged=None)
        for j, field in enumerate(fields):
            c = cells[i*width+j]
            value, visual = raw[i][j], truth[i][j]
            exact = same(value, visual)
            conflict = p["person_order_conflict"] and field in ("crew", "passengers")
            flags = list(c["flags"])
            if not exact:
                flags.append("unreadable_reference" if visual is None else "disagreement")
            if conflict:
                flags.append("heading_conflict")
            if flags:
                unverified.append(field)
            # Never replace OCR with a value taken from the labels. Mask a known
            # disagreement or an ambiguous heading in the wide export only.
            row[field] = units(value, scales[j]) if exact and not conflict else None
            positions.append(dict(**common, i=i, j=j, field=field, scale=scales[j],
                                  ocr_units=value, visual_units=visual, exact=exact,
                                  state=c["state"], flags=flags, box=c["box"],
                                  column_review=field in review, heading_conflict=conflict))
        rows.append(dict(**row, unverified_fields=unverified))
    counts = Counter(pages=1, columns=width, rows=n, positions=n*width,
                     registration_failures=int(bool(p["registration_error"])),
                     horizontal=sum(r["horizontal_check"] for r in rows),
                     visual_horizontal=sum(r["visual_horizontal"] for r in rows),
                     all_checks=int(all(r["horizontal_check"] for r in rows)
                                    and all(c["internal"] for c in checks)),
                     all_printed=int(all(c["printed"] for c in checks)),
                     all_cells=int(all(c["exact"] for c in positions)))
    counts["all_three"] = int(counts["all_checks"] and counts["all_printed"] and counts["all_cells"])
    for k in ("internal", "printed", "subtotal_match", "months_only_printed",
              "all_positions_match", "visual_complete", "visual_consistent",
              "missing_body", "internal_with_disagreement"):
        counts[k] = sum(c[k] for c in checks)
    for c in positions:
        v = c["visual_units"]
        counts.update(dict(missing=int(c["ocr_units"] is None),
                           false_blank=int(c["state"] == "dotted" and bool(v))))
        for name, selected in (("known", v is not None), ("positive", bool(v)),
                               ("blank", v == 0), ("months", c["is_month"] and v is not None),
                               ("undated", c["is_undated"] and v is not None)):
            counts[name] += int(selected)
            counts[name + "_correct"] += int(selected and c["exact"])
    return rows, positions, checks, counts


def evaluate(pages):
    rows, positions, columns, summary = [], [], [], []
    scores = {}
    for p, truth in pages:
        rs, cs, vs, counts = audit_page(p, truth)
        rows.extend(rs)
        positions.extend(cs)
        columns.extend(vs)
        summary.append(dict(**{k: p[k] for k in ("group", "source_volume_id", "pdf_page",
                                                 "fiscal_year", "section", "registration_error",
                                                 "raster_sha256_gray8")}, **counts))
        groups = [p["group"], f"FY{p['fiscal_year']}"]
        if p["group"] == "external":
            groups.append("external_1876" if p["fiscal_year"] == 1876 else "external_1879_1884")
        else:
            groups.append("legacy_" + p["legacy_group"])
        for group in groups:
            scores.setdefault(group, Counter()).update(counts)
    return rows, positions, columns, summary, scores
