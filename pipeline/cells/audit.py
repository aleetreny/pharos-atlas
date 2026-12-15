"""Full-denominator audit. Predictions are fixed before any references are opened."""

from collections import Counter

import numpy as np

from .read import HERE, ROOT

REFERENCE = {
    "development": ROOT / "research/validation/uslss1888.txt",
    "pilot": HERE / "review.txt",
    "fresh": HERE / "fresh.txt",
}


def reference(path):
    """The dot denotes a leader, -1 is illegible. Never infer missing lines."""
    result = {}
    lines = path.read_text().splitlines()
    for off in range(0, len(lines), 14):
        page = int(lines[off])
        values = np.array(
            [
                [0 if s == "." else int(s) for s in row.split()]
                for row in lines[off + 1 : off + 14]
            ]
        )
        if page in result or values.shape != (13, 10) or (values < -1).any():
            raise ValueError(f"Bad reference {path} at page {page}")
        result[page] = values
    return result


def matrix(cells, key):
    if [(c["i"], c["j"]) for c in cells] != list(np.ndindex(13, 10)):
        raise ValueError("Incomplete, duplicated or unordered grid")
    return np.array([-2 if c[key] is None else c[key] for c in cells], int).reshape(
        13, 10
    )


def checks(values, truth):
    """Every page contributes exactly ten comparisons, including missing columns."""
    if values.shape != (13, 10) or truth.shape != (13, 10):
        raise ValueError("Expected 13 rows and 10 fields")
    result = []
    for j in range(10):
        months = values[:12, j]
        total = int(values[12, j])
        printed = int(truth[12, j])
        observed = int(months.sum()) if (months >= 0).all() else None
        result.append(
            {
                "column": j,
                "sum_12_months": observed,
                "read_subtotal": total if total >= 0 else None,
                "review_subtotal": printed if printed >= 0 else None,
                "internal": observed is not None and observed == total,
                "printed": observed is not None and observed == printed,
                "subtotal_match": total >= 0 and total == printed,
                "all_13_match": bool(
                    (truth[:, j] >= 0).all()
                    and np.array_equal(values[:, j], truth[:, j])
                ),
            }
        )
    return result


def horizontal(values):
    return (values[:, :5] >= 0).all(1) & (values[:, :4].sum(1) == values[:, 4])


def count(values, truth):
    cols = checks(values, truth)
    valid = truth >= 0
    exact = (values == truth) & valid
    blank = truth == 0
    nonzero = truth > 0
    rows = horizontal(values)
    return Counter(
        {
            "pages": 1,
            "positions": values.size,
            "known": int(valid.sum()),
            "unknown_reference": int((~valid).sum()),
            "missing": int((values < 0).sum()),
            "correct": int(exact.sum()),
            "nonzero": int(nonzero.sum()),
            "nonzero_correct": int((nonzero & exact).sum()),
            "blank": int(blank.sum()),
            "blank_correct": int((blank & exact).sum()),
            "false_blank": int(((values == 0) & nonzero).sum()),
            "months_correct": int(exact[:12].sum()),
            "months_known": int(valid[:12].sum()),
            "rows": len(rows),
            "horizontal": int(rows.sum()),
            "columns": len(cols),
            **{
                key: sum(c[key] for c in cols)
                for key in ("internal", "printed", "subtotal_match", "all_13_match")
            },
            "all_checks": int(rows.all() and all(c["internal"] for c in cols)),
            "all_cells": int(exact.all()),
        }
    )


def evaluate(pages):
    """Keep the VLM-only benchmark, local OCR and combination on identical grids."""
    summary = {}
    columns = []
    issues = []
    rows = []
    for group, path in REFERENCE.items():
        subset = [p for p in pages if p["group"] == group]
        reviews = reference(path)
        if sorted(p["pdf_page"] for p in subset) != sorted(reviews):
            raise ValueError(f"{group}: mismatch between page plan and references")
        totals = {}
        for page in subset:
            key = {
                k: page[k]
                for k in (
                    "group",
                    "source_volume_id",
                    "pdf_page",
                    "fiscal_year",
                    "section",
                )
            }
            truth = reviews[key["pdf_page"]]
            cells = page["cells"]
            grids = {
                "cpu": matrix(cells, "local_value"),
                "final": matrix(cells, "value"),
            }
            if group != "fresh":
                grids["qwen_baseline"] = np.array(page["baseline"])
            by_method = {}
            for name, grid in grids.items():
                by_method[name] = count(grid, truth)
                totals.setdefault(name, Counter()).update(by_method[name])
                for c in checks(grid, truth):
                    columns.append(
                        {
                            **key,
                            "method": name,
                            "field": page["fields"][c["column"]],
                            **c,
                        }
                    )
            grid = grids["final"]
            valid_rows = horizontal(grid)
            cols = checks(grid, truth)
            review_checks = checks(truth, truth)
            totals.setdefault("diagnostics", Counter()).update(
                {
                    "dotted": sum(c["state"] == "dotted" for c in cells),
                    "unknown_ocr": sum(c["state"] == "unknown" for c in cells),
                    "weak_matches": sum("weak_match" in c["flags"] for c in cells),
                    "qwen_tiebreaks": sum("qwen_tiebreak" in c["flags"] for c in cells),
                    "columns_without_numbers": int((grid == 0).all(0).sum()),
                    "review_incomplete": int((truth < 0).any(0).sum()),
                    "review_inconsistent": sum(
                        not c["internal"] and bool((truth[:, c["column"]] >= 0).all())
                        for c in review_checks
                    ),
                }
            )
            for c in cells:
                i, j = c["i"], c["j"]
                flags = c["flags"].copy()
                if truth[i, j] < 0:
                    flags.append("unknown_reference")
                elif grid[i, j] != truth[i, j]:
                    flags.append("disagreement")
                if j in (7, 8) and page["person_order_conflict"]:
                    flags.append("heading_conflict")
                if not (cols[j]["internal"] and cols[j]["printed"]):
                    flags.append("column_check_failed")
                if flags:
                    issues.append(
                        {
                            **key,
                            "period": page["periods"][i],
                            "field": page["fields"][j],
                            "local": c["local_value"],
                            "final": c["value"],
                            "review": int(truth[i, j]) if truth[i, j] >= 0 else None,
                            "flags": "|".join(flags),
                            "box": str(c["box"]),
                        }
                    )
            for i, period in enumerate(page["periods"]):
                # Keep all predictions in pages.jsonl and score them above.
                # Withhold known illegibles and conflicting interpretations
                # from the semantic fields of the downstream export.
                entry = {
                    field: cells[i * 10 + j]["value"] if truth[i, j] >= 0 else None
                    for j, field in enumerate(page["fields"])
                }
                if page["person_order_conflict"]:
                    entry["crew"] = entry["passengers"] = None
                rows.append(
                    {
                        **key,
                        "period": period,
                        "is_total": i == 12,
                        "person_order_conflict": page["person_order_conflict"],
                        "persons_1": cells[i * 10 + 7]["value"],
                        "persons_2": cells[i * 10 + 8]["value"],
                        "horizontal_check": bool(valid_rows[i]),
                        "vertical_checks": by_method["final"]["internal"],
                        "printed_checks": by_method["final"]["printed"],
                        "review_columns": [
                            page["fields"][col["column"]]
                            for col in cols
                            if not (col["internal"] and col["printed"])
                        ],
                        "unverified_fields": [
                            page["fields"][j]
                            for j in range(10)
                            if truth[i, j] < 0
                            or grid[i, j] != truth[i, j]
                            or cells[i * 10 + j]["flags"]
                            or (j in (7, 8) and page["person_order_conflict"])
                        ],
                        **entry,
                    }
                )
        summary[group] = totals
    return summary, columns, issues, rows
