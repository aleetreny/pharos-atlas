"""Night-time Allard inversion, flash response and published seaward bearings."""

import math
import re
from dataclasses import dataclass

import numpy as np

NM = 1852.0
THRESHOLD = 2e-7  # lux
VISIBILITIES = (20, 5, 1)


def positive(*values):
    if not all(math.isfinite(v) and v > 0 for v in values):
        raise ValueError("Expected positive finite optical parameters")


def effective_cd(nominal_nm):
    """Candela consistent with the *published effective* range at V = 10 NM."""
    positive(nominal_nm)
    return THRESHOLD * (NM * nominal_nm) ** 2 * 0.05 ** (-nominal_nm / 10)


def blondel_rey(peak_cd, flash_s, colour="W"):
    """Isolated rectangular flash. Never apply this to an effective intensity."""
    positive(peak_cd, flash_s)
    return peak_cd * flash_s / (flash_s + (0.2 if colour == "B" else 0.1))


def luminous_nm(cd, visibility_nm):
    positive(cd, visibility_nm)
    left, right = 0.0, math.sqrt(cd / THRESHOLD) / NM
    for _ in range(60):
        d = (left + right) / 2
        if cd * 0.05 ** (d / visibility_nm) >= THRESHOLD * (d * NM) ** 2:
            left = d
        else:
            right = d
    return (left + right) / 2


@dataclass(frozen=True)
class Arc:
    start: float
    end: float
    colour: str

    def bounds(self):
        # The lists give true bearings measured from a vessel toward the light.
        return (self.start + 180) % 360, (self.end + 180) % 360

    def contains(self, azimuth):
        a, b = self.bounds()
        return ((azimuth - a) % 360) < ((b - a) % 360 or 360)


MINUTES = re.compile(r"(\d{1,3})°\s*(\d{1,2}(?:\.\d+)?)[`'′’]")
ANGLE = r"\d{1,3}(?:\.\d+)?°"
PAIR = re.compile(
    rf"(?:(?<![A-Z])(VISIBLE|OBSCURED|[WRGYB])\.?\s*(?:\(UNINTENSIFIED\)\s*)?)?"
    rf"({ANGLE})?\s*-\s*({ANGLE})"
)
LIMIT = re.compile(rf"OBSCURED WHEN BEARING (GREATER|LESS) THAN ({ANGLE})")


def decimal_minutes(match):
    minutes = float(match[2])
    if minutes >= 60:
        raise ValueError("Invalid bearing minutes")
    return f"{int(match[1]) + minutes / 60:.9f}°"


def angle(value):
    x = float(value[:-1])
    if not 0 <= x <= 360:
        raise ValueError("Invalid bearing")
    return x


def default_colour(characteristic):
    first = characteristic.upper().split("PERIOD")[0].split("\n")[0]
    colours = set(re.findall(r"(?<![A-Z])([WRGYB]+)(?![A-Z])", first))
    letters = set("".join(colours))
    return next(iter(letters)) if len(letters) == 1 else "?"


def sectors(remarks, characteristic):
    """Parse NGA arcs including chained colour boundaries, or flag uncertainty.

    '+' denotes an explicit visible arc in the source colour. '-' is obscured.
    Unknown/unbounded directional descriptions never become a 360 degree light.
    """
    text = MINUTES.sub(decimal_minutes, remarks.upper().replace("º", "°"))
    text = re.sub("[–—−]", "-", text)
    text = re.sub(r"°\.(\d+)", r".\1°", text)
    text = re.sub(r"°-([WRGYB])\.(?=\d)", r"°, \1.-", text)
    arcs, flags = [], set()
    previous = None
    for match in PAIR.finditer(text):
        label, first, last = match.groups()
        start = angle(first) if first else previous
        previous = angle(last)
        if start is None or previous == start:
            raise ValueError("Incomplete or zero-length sector")
        if re.search(r"(?:PARTIALLY|IN PLACES)\s*$", text[: match.start()]):
            flags.add("partial")
            continue
        if label is None:
            if not arcs or not first or not re.search(r"(?:AND|,)\s*$", text[: match.start()]):
                raise ValueError("Unlabelled sector")
            label = arcs[-1].colour
        if label == "VISIBLE":
            label = "+"
        if label == "OBSCURED":
            label = "-"
        arcs.append(Arc(start, previous, label))
    for match in LIMIT.finditer(text):
        x = angle(match[2])
        arcs.append(Arc(x, 360, "-") if match[1] == "GREATER" else Arc(0, x, "-"))
    if not arcs:
        if re.search(r"°|\bSECTOR|\bOBSCUR|VISIBLE (?:FROM|ONLY|TO |ON (?:THE )?RANGE)|RANGE LINE ONLY|INTENSIFIED", text) or re.search(
            r"\bDIR\b", characteristic.upper()
        ):
            raise ValueError("Unsupported directional remark")
        flags.add("assume_360")
    else:
        flags.add("published")
        if re.search(r"SHORE|INTENSIFIED|IN PLACES|PARTIAL|WITHIN \d+M|REDUCED RANGE", text):
            flags.add("qualification")
        if text.count("°") > sum(m[0].count("°") for m in PAIR.finditer(text)) + len(
            LIMIT.findall(text)
        ):
            flags.add("unparsed_bearing")
    return arcs, sorted(flags)


def angular_grid(n, arcs, characteristic):
    """Split regular bins at exact arc boundaries; do not lose narrow sectors."""
    cuts = [x for arc in arcs for x in arc.bounds()]
    edges = np.unique(np.round(np.r_[np.linspace(0, 360, n + 1), cuts], 10))
    az = (edges[:-1] + edges[1:]) / 2
    default = default_colour(characteristic)
    positive_arcs = [arc for arc in arcs if arc.colour != "-"]
    colours = np.full(len(az), "" if positive_arcs else default, dtype="<U1")
    for arc in positive_arcs:
        hit = arc.contains(az)
        colour = default if arc.colour == "+" else arc.colour
        if np.any(hit & (colours != "") & (colours != colour)):
            raise ValueError("Overlapping sectors")
        colours[hit] = colour
    for arc in arcs:
        if arc.colour == "-":
            colours[arc.contains(az)] = ""
    return edges, colours


def colour_ranges(raw):
    return {
        c: float(v)
        for c, v in re.findall(r"\b([WRGYB])\.?\s*(\d+(?:\.\d+)?)", raw.upper())
        if 0 < float(v) <= 60
    }


def photometry(row, colours):
    """Use paired measured peak and flash only when specified. Otherwise invert."""
    ranges = colour_ranges(str(row.get("range_raw") or ""))
    output = {}
    active = sorted(set(colours) - {""})
    for colour in active:
        nominal = ranges.get(colour, float(row["range_nm"]))
        if len(active) == 1 and row.get("peak_cd") and row.get("flash_s"):
            cd = blondel_rey(float(row["peak_cd"]), float(row["flash_s"]), colour)
            method = "rectangular_peak"
        else:
            cd = effective_cd(nominal)
            method = "colour_range" if colour in ranges else "record_range"
        output[colour] = {
            "method": method,
            "effective_cd": cd,
            "luminous_nm": {str(v): luminous_nm(cd, v) for v in VISIBILITIES},
        }
    return output
