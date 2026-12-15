"""Read digits from raster pixels. No sums, Qwen outputs or review labels here."""

import itertools
import subprocess
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LOCAL = ROOT / "_local/cells"
RAW = ROOT / "data/raw/archives/volumes"
DEV = "annualreporto301888unit"
V93 = "lifesavingservic08unitrich"
V96 = "annualreportope05servgoog"
V02 = "annualreportofun1902unit"
SAMPLES = {402: DEV, 292: V93, 397: V96, 398: V96, 364: V02}


def pdf(volume):
    return RAW / volume / (volume + ".pdf")


def raster(volume, page, full=False):
    args = [
        "pdftoppm",
        "-gray",
        "-png",
        "-singlefile",
        "-scale-to",
        "4200",
        "-f",
        str(page),
        "-l",
        str(page),
    ]
    if not full:
        args += ["-H", "2100"]
    png = subprocess.check_output([*args, str(pdf(volume))])
    return cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)


def binary(image):
    return cv2.threshold(image, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]


def groups(indices, gap):
    if not len(indices):
        return []
    return np.split(indices, np.flatnonzero(np.diff(indices) > gap) + 1)


# Dimensions in printer's units. The widths of the last five fields differ
# between tables. These are layout descriptions, not per-cell coordinates.
def widths(volume, page):
    tail = [4, 4, 4, 4, 3]
    if volume == DEV:
        tail = {
            401: [5, 5, 4, 4, 2],
            409: [5, 5, 4, 4, 2],
            415: tail,
            422: [5, 5, 5, 4, 2],
            429: [4, 5, 4, 3, 2],
        }[page]
    if volume == V02 and page in (373, 385):
        tail = [4, 5, 4, 4, 3]
    if volume == V93 and page == 291:
        tail = [5, 5, 4, 4, 3]
    return np.array([4, 4, 3, 4, 3, *tail]) + 0.25


@dataclass
class Grid:
    boxes: list
    rules: list


def locate(ink, volume, page):
    horizontal = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, 55), np.uint8))
    signal = np.count_nonzero(horizontal, axis=1)
    lines = groups(np.flatnonzero(signal > 300), 14)
    if volume == V02 and page in (368, 373, 379, 385):
        # These four tables are below two separate tables about property.
        lines = [g for g in lines if g[0] > 2600]
    if len(lines) < 3:
        raise ValueError("Missing horizontal rules")
    top, header, subtotal = [int(np.median(g)) for g in lines[:3]]
    pitch = (subtotal - header) / 13.65
    if not (38 < pitch < 43 and 395 < header - top < 600):
        raise ValueError("Unexpected rule spacing")
    # The subtotal rule starts at the first numeric field. Use both ends
    # to register the layout, then snap to surviving vertical rules.
    strip = horizontal[subtotal - 10 : subtotal + 11]
    _, xx = np.nonzero(strip)
    if not 1450 < np.ptp(xx) < 1850:
        raise ValueError("Truncated or unexpected table width")
    x0 = int(min(xx)) - 8
    unit = widths(volume, page)
    expected = x0 + np.r_[0, unit.cumsum()] * (max(xx) + 8 - x0) / unit.sum()
    vertical = cv2.morphologyEx(
        ink[header + 10 : subtotal - 10], cv2.MORPH_OPEN, np.ones((45, 1), np.uint8)
    )
    strength = np.count_nonzero(vertical, axis=0)
    edges = []
    for x in expected[:-1]:
        i = round(x)
        profile = strength[i - 14 : i + 15]
        if profile.max() >= 48:
            i += int(np.median(np.flatnonzero(profile > 0.50 * profile.max()))) - 14
        edges.append(i)
    edges.append(min(ink.shape[1], round(expected[-1]) + 24))

    # Estimate local slope from the rules across the width of the table.
    def fit(y):
        dy, dx = np.nonzero(horizontal[y - 12 : y + 13])
        return np.poly1d(np.polyfit(dx, dy + y - 12, 1))

    start, end = fit(header), fit(subtotal)
    boxes = []
    for i in range(13):
        row = []
        for x, r in itertools.pairwise(edges):
            mid = (x + r) / 2
            y0, y1 = start(mid), end(mid)
            step = (y1 - y0) / 13.65
            cy = y0 + (1.52 + i) * step if i < 12 else y1 + 0.91 * step
            box = (x + 6, round(cy - step / 2), r - 6, round(cy + step / 2))
            if (
                box[0] < 0
                or box[2] > ink.shape[1]
                or box[2] - box[0] < 65
                or box[1] < 0
                or box[3] > len(ink)
            ):
                raise ValueError("Invalid crop")
            row.append(box)
        boxes.append(row)
    return Grid(boxes, [top, header, subtotal])


def split(tile):
    # Locate all digits above leaders and thousands separators
    upper = tile[6:23]
    hits = np.flatnonzero(np.count_nonzero(upper, axis=0) >= 1)
    digits = []
    for part in groups(hits, 9):
        x, r = int(part[0]), int(part[-1]) + 1
        if (
            np.count_nonzero(tile[:, x:r].any(1)) < 16
            or r - x < 4
            or np.count_nonzero(upper[:, x:r]) < 39
            or np.count_nonzero(tile[:, x:r]) < 90
        ):
            continue
        # Include foot but never previous row ink
        a = max(x - 4, 0)
        b = min(tile.shape[1], r + 4)
        idx = np.flatnonzero(np.count_nonzero(tile[4:34, a:b], axis=0) >= 2)
        if not len(idx):
            continue
        left, right = a + idx[0], a + idx[-1] + 1
        length = max(1, round((right - left + 2) / 21)) if r - x > 26 else 1
        center = (left + right) / 2
        step = 21
        for n in range(length):
            cx = center + step * (n - (length - 1) / 2)
            a = max(0, int(cx) - 13)
            b = min(tile.shape[1], a + 27)
            digits.append((a, b, tile[:, a:b]))
    return digits


def leaders(tile):
    # Require evidence for a printed zero-equivalent. A missing raster or
    # a dirty/empty cell without a leader must stay unknown.
    _, _, stats, _ = cv2.connectedComponentsWithStats(tile)
    return sum(
        1
        for x, y, w, h, area in stats[1:]
        if y >= len(tile) * 0.5 and w >= 3 and 3 <= h <= 12 and area > 9
    )


def blank(tile, dots):
    return dots >= 3 and np.count_nonzero(tile[5:22]) < 60


def crossbar(chip):
    # A worn 4 can lose its diagonal but keeps a crossbar at ~2/3 height.
    # A 1 has its widest stroke at the foot.
    mid = chip.shape[1] // 2
    width = np.count_nonzero(chip[:, mid - 6 : mid + 7], axis=1)
    return width[21:29].max() >= 12 and width[21:29].max() >= width[31:36].max() + 2


def features(tile):
    y, x = np.nonzero(tile)
    center = round((np.percentile(y, 3) + np.percentile(y, 97)) / 2)
    out = np.zeros((36, 30), np.uint8)
    dy = 18 - center
    dx = (30 - tile.shape[1]) // 2
    mask = (y + dy >= 0) & (y + dy < 36)
    out[y[mask] + dy, x[mask] + dx] = 255
    return cv2.GaussianBlur(out, (5, 5), 0.8).astype("float32") / 255


def classify(examples, tiles, heavy=False):
    # Match over small shifts to allow slight skew and variable glyph bearings.
    labels, train = zip(*examples)
    train = np.stack(train)
    test = np.stack([features(chip) for chip in tiles])

    def vectors(a):
        return a.reshape(len(a), -1)

    template = vectors(train[:, 2:34, 6:24])
    tt = (template**2).mean(1)
    dist = np.full((len(tiles), len(train)), np.inf)
    aligned = np.zeros((len(test), template.shape[1]))
    for dx in range(-4, 5):
        for dy in range(-2, 3):
            v = vectors(test[:, 2 + dy : 34 + dy, 6 + dx : 24 + dx])
            e = (v**2).mean(1)[:, None] + tt - 2 * (v @ template.T) / v.shape[1]
            use = e.min(1) < dist.min(1)
            aligned[use] = v[use]
            dist = np.minimum(dist, e)
    scores = np.full((len(tiles), 10), np.inf)
    for k, d in enumerate(labels):
        scores[:, d] = np.minimum(scores[:, d], dist[:, k])
    if heavy:
        # Densely inked 1896 numerals can have closed loops even in 3s.
        # Compare centered class means after registration, reducing sensitivity
        # to individual damaged exemplars. This changes the winning digit only
        # inside this confusion set. Distances are not probabilities.
        vals = [3, 8, 5]
        mean = np.stack([template[np.array(labels) == k].mean(0) for k in vals])
        mean -= mean.mean(1, keepdims=True)
        d = aligned - aligned.mean(1, keepdims=True)
        penalty = ((d[:, None] - mean) ** 2).mean(2)
        for row, cost in zip(scores, penalty):
            if row.argmin() in vals:
                best = min(row[vals])
                row[vals] = best + cost - cost.min()
    return iter(scores)


class Reader:
    def __init__(self, samples):
        self.examples = {}
        annotations = np.loadtxt(HERE / "glyphs.txt", dtype=int)
        for page, volume in SAMPLES.items():
            ink = binary(samples[page])
            for _, c, x, y, w, h in annotations[annotations[:, 0] == page]:
                self.examples.setdefault(volume, []).append(
                    (c, features(ink[y : y + h, x : x + w]))
                )

    def read(self, volume, page, image):
        ink = binary(image)
        grid = locate(ink, volume, page)
        parts = []
        tiles = []
        for row in grid.boxes:
            for x, y, r, b in row:
                tile = binary(image[y:b, x:r])
                tiles.append(tile)
                parts.append(split(tile))
        if not any(parts):
            raise ValueError("No digits in registered table")
        predictions = classify(
            self.examples[volume],
            [chip for part in parts for _, _, chip in part],
            volume == V96,
        )
        cells = []
        for i, row in enumerate(grid.boxes):
            for j, box in enumerate(row):
                tile = tiles[i * 10 + j]
                text = ""
                bar = False
                evidence = []
                for a, z, chip in parts[i * 10 + j]:
                    scores = next(predictions)
                    first, second = scores.argsort()[:2]
                    if volume == V96 and (first, second) == (1, 4) and crossbar(chip):
                        first, second = second, first
                        bar = True
                    text += str(first)
                    evidence.append(
                        (
                            int(a),
                            int(z),
                            int(first),
                            int(second),
                            float(scores[first]),
                            float(abs(scores[second] - scores[first])),
                        )
                    )
                dots = leaders(tile) if not text else 0
                flags = []
                if text:
                    state = "digits"
                    value = int(text)
                    if text[0] == "0" or len(text) > 6:
                        flags.append("unusual_number")
                    if any(d[4] > 0.05 or d[5] < 0.005 for d in evidence):
                        flags.append("weak_match")
                    if bar:
                        flags.append("crossbar")
                elif blank(tile, dots):
                    state = "dotted"
                    value = 0
                else:
                    state = "unknown"
                    value = None
                    flags.append("missing_or_damaged")
                cells.append(
                    {
                        "i": i,
                        "j": j,
                        "box": box,
                        "text": text,
                        "value": value,
                        "state": state,
                        "dots": dots,
                        "flags": flags,
                        "digits": evidence,
                    }
                )
        return cells, grid
