"""OCR of ten-field disaster abstracts. Keep output, sources and arithmetic audit separate."""

import json
import pandas as pd
from .ocr import PROMPT, ROOT, MONTHS
from .check_tables import decode, reference, audit
from .sources import write

HELD = {
    "lifesavingservic08unitrich": [291, 298, 304, 311, 318],
    "annualreportope05servgoog": [396, 404, 410, 417, 424],
    "annualreportofun1902unit": [363],
}
YEARS = {
    "lifesavingservic08unitrich": 1893,
    "annualreportope05servgoog": 1896,
    "annualreportofun1902unit": 1902,
    "annualreporto301888unit": 1888,
}
ZONES = ["atlantic_gulf", "pacific", "great_lakes", "rivers", "at_sea_foreign"]
COLUMNS = "total_loss partial_loss uncertain no_damage total tonnage_lost tonnage_damaged persons_1 persons_2 lives_lost".split()


def consistency(g):
    valid = g >= 0
    horizontal = (g[:, :4].sum(1) == g[:, 4]) & valid[:, :5].all(1)
    vertical = (g[:-1].sum(0) == g[-1]) & valid.all(0)
    return horizontal, vertical


def quality(g):
    a, b = consistency(g)
    return (int(a.sum() + b.sum()), int(a.sum()), int((g >= 0).sum()))


def compare():
    pages = reference()
    selected = []
    for pid, pglist in {"annualreporto301888unit": sorted(pages), **HELD}.items():
        for area, p in zip(ZONES, pglist):
            files = sorted(ROOT.glob(f"*/{pid}-{p:04d}-*.json"))
            if not files:
                continue
            trials = {
                q: decode(json.loads(q.read_text())["text"])
                for q in files
                if q.parent.name != "survey-01"
            }
            if not trials:
                continue
            winner = max(trials, key=lambda name: quality(trials[name]))
            g = trials[winner]
            a, b = consistency(g)
            selected.append((pid, p, g, area, a, b, str(winner)))
    rows = []
    for v, p, g, z, a, b, source in selected:
        for n, m in enumerate(MONTHS):
            entry = {k: int(t) if t >= 0 else None for k, t in zip(COLUMNS, g[n])}
            rows.append(
                dict(
                    source_volume_id=v,
                    pdf_page=p,
                    period=m,
                    fiscal_year=YEARS[v],
                    section=z,
                    horizontal_check=bool(a[n]),
                    vertical_checks=int(b.sum()),
                    fully_consistent=bool(a.all() and b.all()),
                    file=source,
                    **entry,
                )
            )
    pd.DataFrame(rows).to_parquet(ROOT / "monthly.parquet", index=False)
    dev = [audit(g, pages[p]) for v, p, g, *_ in selected if YEARS[v] == 1888]
    h = [(a, b, g) for v, p, g, z, a, b, s in selected if YEARS[v] != 1888]
    report = dict(
        development={
            k: sum(t[k] for t in dev)
            for k in [
                "cells",
                "correct",
                "printed",
                "internal",
                "column_total",
                "horizontal",
                "nonzero",
                "nonzero_correct",
            ]
        },
        held_pages=len(h),
        held_vertical=sum(int(b.sum()) for _, b, _ in h),
        held_columns=10 * len(h),
        held_horizontal=sum(int(a.sum()) for a, _, _ in h),
        held_rows=13 * len(h),
        held_complete=sum(int(b.all() and a.all()) for a, b, _ in h),
    )
    write(ROOT / "monthly.json", report)
    print(report)


def held_pages():
    return [
        (v, p, scale, top, PROMPT)
        for scale, top in [(2600, 1220), (2200, 1040), (3000, 1395)]
        for v, nums in HELD.items()
        for p in nums
    ]


if __name__ == "__main__":
    compare()
