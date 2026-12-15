"""Development audit on five USLSS monthly tables. Missing or malformed rows score as misses."""

from pathlib import Path
import json, re
import numpy as np
from .ocr import MONTHS, ROOT
from .sources import write

GOLD = Path("research/validation/uslss1888.txt")


def reference():
    rows = GOLD.read_text().splitlines()
    pages = {}
    for i in range(0, len(rows), 14):
        grid = np.array([line.split() for line in rows[i + 1 : i + 14]], int)
        if grid.shape != (13, 10):
            raise ValueError("Bad reference")
        pages[int(rows[i])] = grid
    return pages


def decode(text):
    matrix = np.full((13, 10), -2)
    seen = set()
    for line in text.splitlines():
        m = re.fullmatch(r"([a-zA-Z]+)(?:\.{2,}|,)(.*)", line.strip())
        if not m or m[1] not in MONTHS:
            continue
        i = MONTHS.index(m[1])
        fields = m[2].split(",")
        if i in seen or len(fields) != 10:
            matrix[i] = -2
        else:
            for j, t in enumerate(fields):
                t = t.strip()
                if t.isdecimal():
                    matrix[i, j] = int(t)
                elif t in ("", "-", "..."):
                    matrix[i, j] = 0
        seen.add(i)
    return matrix


def audit(pred, truth):
    valid = truth >= 0
    good = (pred == truth) & valid
    valid_cols = (pred[:-1] >= 0).all(0)
    true_total = truth[-1]
    return dict(
        cells=int(valid.sum()),
        correct=int(good.sum()),
        read=int(((pred >= 0) & valid).sum()),
        nonzero=int((truth > 0).sum()),
        nonzero_correct=int((good & (truth > 0)).sum()),
        internal=int(((pred[:-1].sum(0) == pred[-1]) & valid_cols).sum()),
        printed=int(((pred[:-1].sum(0) == true_total) & valid_cols).sum()),
        column_total=int(valid_cols.size),
        horizontal=int(
            ((pred[:, :4].sum(1) == pred[:, 4]) & (pred[:, :5] >= 0).all(1)).sum()
        ),
        reference_sum_disagreements=np.flatnonzero(
            (truth[:-1].sum(0) != true_total) & valid.all(0)
        ).tolist(),
    )


def main():
    gold = reference()
    result = {}
    for d in sorted(ROOT.glob("table-*")):
        by_page = {}
        for path in sorted(d.glob("annual*.json")):
            k = int(path.stem.split("-")[1])
            by_page[k] = audit(decode(json.loads(path.read_bytes())["text"]), gold[k])
        if set(by_page) != set(gold):
            raise ValueError("Incomplete pilot")
        agg = {
            key: sum(r[key] for r in by_page.values())
            for key in by_page[401]
            if key != "reference_sum_disagreements"
        }
        agg["accuracy"] = agg["correct"] / agg["cells"]
        agg["nonzero_accuracy"] = agg["nonzero_correct"] / agg["nonzero"]
        agg["printed_rate"] = agg["printed"] / agg["column_total"]
        print(d.name, agg)
        result[d.name] = dict(summary=agg, by_pdf_page=by_page)
    write(ROOT / "arithmetic.json", result)


if __name__ == "__main__":
    main()
