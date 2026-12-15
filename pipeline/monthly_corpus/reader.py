"""Fixed optical reader. This module never loads labels or computes sums."""

import csv
import hashlib
from itertools import chain, pairwise
from pathlib import Path

import cv2
import numpy as np

from pipeline.cells import read

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "data/processed/monthly_corpus"
LEGACY = ROOT / "data/processed/cells"
ZONES = ("atlantic_gulf", "pacific", "great_lakes", "rivers", "at_sea_foreign")
FIELDS = ("total_loss", "partial_loss", "uncertain", "no_damage", "total",
          "tonnage_lost", "crew", "passengers", "lives_lost")
MONTHS = "July August September October November December January February March April May June".split()


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def records(name):
    with (HERE / name).open(newline="") as f:
        return list(csv.DictReader(f))


def plan():
    """One scan per fiscal year. Key by year AND page, never by bare PDF index."""
    pages = []
    years = set()
    for v in records("sample.csv"):
        year = int(v["fiscal_year"])
        if v["group"] == "duplicate":
            continue
        if year in years or v["group"] not in ("legacy", "external"):
            raise ValueError("Duplicate or unassigned volume")
        years.add(year)
        for zone in ZONES:
            pages.append(dict(source_volume_id=v["source_volume_id"], fiscal_year=year,
                              pdf_page=int(v[zone]), section=zone, group=v["group"]))
    if len({(p["source_volume_id"], p["pdf_page"]) for p in pages}) != len(pages):
        raise ValueError("Duplicate PDF page")
    return pages


def layouts():
    result = {}
    for row in records("layout.csv"):
        key = int(row["fiscal_year"]), int(row["pdf_page"])
        if key in result:
            raise ValueError("Duplicate layout")
        result[key] = (int(row["header"]), int(row["subtotal"]), int(row["unknown_row"]),
                       list(map(int, row["x_edges"].split())))
    return result


def fit_rule(image, y):
    strip = read.binary(image[y - 13:y + 14])
    line = cv2.morphologyEx(strip, cv2.MORPH_OPEN, np.ones((1, 55), np.uint8))
    dy, dx = np.nonzero(line)
    if len(dx) < 200 or np.ptp(dx) < 500:
        raise ValueError(f"Missing horizontal rule at {y}")
    return np.poly1d(np.polyfit(dx, dy + y - 13, 1))


def boxes(image, layout):
    """Adapt cells.locate's pitched grid to two rules and nine physical fields."""
    top, bottom, extra, edges = layout
    if len(edges) != 10 or extra not in (0, 1):
        raise ValueError("Expected nine fields and at most one undated body row")
    start, end = fit_rule(image, top), fit_rule(image, bottom)
    n = 12 + extra
    for i in range(n + 1):
        for j, (left, right) in enumerate(pairwise(edges)):
            mid = (left + right) / 2
            pitch = (end(mid) - start(mid)) / (n + 1.65)
            if not 38 < pitch < 44:
                raise ValueError("Unexpected print density")
            cy = start(mid) + (1.52 + i) * pitch if i < n else end(mid) + .91 * pitch
            x, y = left + 6, round(cy - pitch / 2)
            r, b = right - 6, round(cy + pitch / 2)
            if not (0 <= x < r <= image.shape[1] and r - x >= 65 and 0 <= y < b <= len(image)):
                raise ValueError("Invalid cell crop")
            yield i, j, (x, y, r, b), pitch


def templates():
    # No same-volume examples exist here. Pool each historic glyph once.
    reader = read.Reader({n: read.raster(v, n, full=True) for n, v in read.SAMPLES.items()})
    return list(chain.from_iterable(reader.examples.values()))


def recognize(image, layout, examples):
    """Same split, features, shift search and dotted-blank test as cells.read."""
    cells, parts = [], []
    for i, j, box, pitch in boxes(image, layout):
        x, y, r, b = box
        width = round((r - x) * 40 / pitch)
        tile = read.binary(cv2.resize(image[y:b, x:r], (width, 40), interpolation=cv2.INTER_AREA))
        pieces = read.split(tile)
        dots = 0 if pieces else read.leaders(tile)
        state = "digits" if pieces else "dotted" if read.blank(tile, dots) else "unknown"
        cells.append(dict(i=i, j=j, box=box, normalized_width=width, state=state, dots=dots))
        parts.append(pieces)
    if not any(parts):
        raise ValueError("No printed digits found")
    scores = read.classify(examples, [chip for part in parts for _, _, chip in part])
    for c, pieces in zip(cells, parts, strict=True):
        text, flags, digits = "", [], []
        for a, z, _ in pieces:
            distances = next(scores)
            best, second = map(int, distances.argsort()[:2])
            text += str(best)
            digits.append([int(a), int(z), best, second, float(distances[best]),
                           float(distances[second] - distances[best])])
        if text:
            value = int(text)
            if text.startswith("0") or len(text) > (7 if c["j"] == 5 else 6):
                flags.append("unusual_number")
            if any(d[4] > .05 or d[5] < .005 for d in digits):
                flags.append("weak_match")
        elif c["state"] == "dotted":
            value = 0
        else:
            value = None
            flags.append("missing_or_damaged")
        c.update(text=text, digits=digits, flags=flags, value=value)
    return cells


def external_pages():
    specs = layouts()
    pages = [p for p in plan() if p["group"] == "external"]
    if set(specs) != {(p["fiscal_year"], p["pdf_page"]) for p in pages}:
        raise ValueError("Layout set differs from external cohort")
    if {p["source_volume_id"] for p in pages}.intersection(read.SAMPLES.values()):
        raise ValueError("Glyph training volume in external cohort")
    examples = templates()
    for p in pages:
        year, number = p["fiscal_year"], p["pdf_page"]
        layout = specs[year, number]
        periods = MONTHS + (["Unknown"] if layout[2] else []) + ["Total"]
        image = read.raster(p["source_volume_id"], number, full=True)
        try:
            cells = recognize(image, layout, examples)
            error = None
        except ValueError as exc:
            # Failed registration contributes every expected position to the audit.
            error = str(exc)
            cells = [dict(i=i, j=j, box=None, state="unknown", text="", digits=[],
                          flags=["registration_failed"], value=None, dots=0)
                     for i in range(len(periods)) for j in range(len(FIELDS))]
        yield dict(**p, fields=FIELDS, periods=periods, cells=cells,
                   raster_sha256_gray8=hashlib.sha256(image.tobytes()).hexdigest(),
                   raster_shape=list(image.shape), rules=list(layout[:2]),
                   scale_tonnage=100 if year == 1876 else 1,
                   registration_error=error, person_order_conflict=False)
