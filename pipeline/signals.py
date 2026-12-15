"""Compile reversible light signatures. A rendering convention is not observed timing."""

from collections import Counter
from decimal import Decimal
import json
import re

import pandas as pd
from .sources import OUT, write

MORSE = dict(
    zip(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
        ".- -... -.-. -.. . ..-. --. .... .. .--- -.- .-.. -- -. --- .--. --.- .-. ... - ..- ...- .-- -..- -.-- --..".split(),
    )
)
DURATION = r"(\d+(?:\.\d{1,3})?)\s*s"
PULSE = re.compile(r"(fl|ec)\.\s*" + DURATION, re.I)
PERIOD = re.compile(r"(?:period\s*)?" + DURATION + r"\b", re.I)
HEAD = re.compile(
    r"(?P<count>\d+)?(?P<dir>DIR)?(?P<alt>AL)?(?P<code>FLFL|FFL|LFL|FL|ISO|OC|IVQ|IUQ|IQ|UQ|VQ|Q|MO|F)?"
    r"(?:\((?P<group>\d+(?:\+\d+)*|[A-Z]{1,4})\))?(?P<long>\+LFL)?"
    r"(?P<colors>(?:BU|VI|OR|[WRGYB])*)(?P<arr>VERT|HORIZ)?"
)
RACON = re.compile(r"([A-Z])\s*\(([-.•·\s]+)\)", re.I)


def ms(value):
    return int(Decimal(value) * 1000)


def partition(total, weights):
    sizes = []
    for w in weights:
        sizes.append(total * w // sum(weights))
    for i in range(total - sum(sizes)):
        sizes[i] += 1
    if min(sizes) <= 0:
        raise ValueError("Period too short")
    return sizes


def rhythm(code, groups, letter, long_flash, colors, alt, period):
    # A reproducible illustrative duty cycle only when the source omits pulse widths.
    if code == "F" and not alt:
        return [[True, period, None]]
    if code == "AL":
        return [
            [True, dt, c] for dt, c in zip(partition(period, [1] * len(colors)), colors)
        ]
    if code == "MO":
        pairs = []
        for char in letter:
            pairs.extend((3 if t == "-" else 1, 1) for t in MORSE[char])
            pairs[-1] = (pairs[-1][0], 3)
        pairs[-1] = (pairs[-1][0], 7)
    else:
        if alt and groups == [1]:
            groups = [len(colors)]
        pairs = []
        for n in groups:
            for i in range(n):
                end = i == n - 1
                if code == "OC":
                    pairs.append((5 if end else 2, 1))
                elif code in ("Q", "VQ", "UQ", "IQ", "IVQ", "IUQ"):
                    pairs.append(
                        (1, 5 if end and (n > 1 or code.startswith("I")) else 1)
                    )
                elif code == "ISO":
                    pairs.append((1, 1))
                elif code == "LFL":
                    pairs.append((2, 5 if end else 3))
                else:
                    pairs.append((1, 5 if end else 2))
        if long_flash:
            pairs[-1] = (pairs[-1][0], 1)
            pairs.append((4, 6))
    times = partition(period, [w for p in pairs for w in p])
    return [
        [i % 2 == 0, dt, colors[(i // 2) % len(colors)] if alt and i % 2 == 0 else None]
        for i, dt in enumerate(times)
    ]


def compile_light(raw):
    lines = raw.strip().splitlines()
    if not lines:
        return {"kind": "missing"}
    first = lines[0].strip()
    radar = RACON.fullmatch(first.upper())
    if radar:
        code = re.sub(r"\s", "", radar[2]).replace("•", ".").replace("·", ".")
        return {
            "kind": "racon",
            "letter": radar[1],
            "symbols": code,
            "consistent": MORSE.get(radar[1]) == code,
        }
    period = None
    for line in lines:
        if not re.search(r"\b(fl|ec)\.\s*\d", line, re.I):
            match = PERIOD.search(line)
            if match:
                period = ms(match[1])
                break
    token = re.sub(r"[.\s]", "", PERIOD.sub("", first).upper())
    token = re.sub(r"\((VERT|HORIZ)\)$", r"\1", token)
    neon = token.endswith("(NEON)")
    aero = token.startswith("AERO")
    token = token.removesuffix("(NEON)").removeprefix("AERO")
    token = re.sub(r"^((?:V?Q)\([0-9]+\))([WRGYB]*)(\+LFL)$", r"\1\3\2", token)
    match = HEAD.fullmatch(token)
    if not match:
        return {"kind": "unknown", "signature": token}
    code = match["code"] or ("AL" if match["alt"] else "DIR" if match["dir"] else "")
    alt = bool(match["alt"])
    colors = re.findall(r"BU|VI|OR|[WRGYB]", match["colors"])
    group = match["group"]
    letter = group if code == "MO" else None
    if (
        not code
        or (alt and len(colors) < 2)
        or (code == "MO" and (not letter or not all(c in MORSE for c in letter)))
        or (not letter and group and group.isalpha())
    ):
        return {"kind": "unknown", "signature": token}
    groups = list(map(int, group.split("+"))) if group and not letter else [1]
    if not 1 <= sum(groups) <= 100 or 0 in groups or period == 0:
        return {"kind": "invalid"}
    result = dict(
        kind="light",
        neon=neon,
        aero=aero,
        code=code,
        colors=colors,
        groups=groups,
        alternating=alt,
        directional=bool(match["dir"]),
        arrangement=match["arr"],
        count=int(match["count"] or 1),
        letter=letter,
        long_flash=bool(match["long"]),
    )
    pulses = [(tag.lower() == "fl", ms(t)) for tag, t in PULSE.findall(raw)]
    total = sum(t for _, t in pulses)
    if pulses and period is None and len(pulses) >= 2 * sum(groups) and code != "MO":
        period = total
    mode = "published"
    expected = (
        sum(len(MORSE[c]) for c in letter)
        if letter
        else (
            len(colors)
            if alt and groups == [1]
            else sum(groups) + int(result["long_flash"])
        )
    )
    if (
        pulses
        and sum(on for on, _ in pulses) == expected
        and total == period
        and all(t > 0 for _, t in pulses)
        and any(on for on, _ in pulses)
        and any(not on for on, _ in pulses)
    ):
        seq = []
        index = 0
        for on, dt in pulses:
            seq.append([on, dt, colors[index % len(colors)] if alt and on else None])
            index += int(on)
    elif (
        pulses
        and period
        and len(pulses) > 2 * expected
        and all(
            t > 0 and on == (i % 2 == 0) and (on, t) == pulses[i % (2 * expected)]
            for i, (on, t) in enumerate(pulses)
        )
        and sum(t for _, t in pulses[: 2 * expected]) == period
    ):
        # Some extracts repeat the beginning or entirety of an already complete period.
        mode = "published_repeated"
        seq = [
            [on, t, colors[(i // 2) % len(colors)] if alt and on else None]
            for i, (on, t) in enumerate(pulses[: 2 * expected])
        ]
    elif pulses:
        mode = "timing_conflict"
        seq = []
    elif code == "F" and not alt:
        mode = "constant"
        seq = [[True, None, None]]
    elif code in ("FFL", "FLFL") and period and not alt and not result["long_flash"]:
        mode = "assumed_widths"
        if code == "FLFL":
            # Illustrative 2 s peaks. Preserve group boundaries and abstain
            # if there is not enough time for a longer low phase.
            gaps = [3 if i == n - 1 else 1 for n in groups for i in range(n)]
            if period <= 4000 * len(gaps):
                mode, seq = "insufficient", []
            else:
                rest = partition(period - 2000 * len(gaps), gaps)
                seq = [
                    step
                    for gap in rest
                    for step in ([True, 2000, None], [False, gap, None])
                ]
        elif period < 2 * sum(groups):
            mode, seq = "insufficient", []
        else:
            seq = rhythm("FL", groups, None, False, colors, False, period)
    elif code in ("DIR", "FFL", "FLFL") or (code == "F" and alt):
        mode = "insufficient"
        seq = []
    else:
        if period is None:
            period = {"Q": 1000, "VQ": 500, "UQ": 250, "MO": 6000}.get(code)
            if period and code != "MO":
                period *= sum(groups) + (5 if match["long"] else 0)
            mode = "assumed_period" if period else "insufficient"
        else:
            mode = "equal_halves" if code == "ISO" and not alt else "assumed_widths"
        seq = (
            rhythm(code, groups, letter, result["long_flash"], colors, alt, period)
            if period
            else []
        )
    if code in ("FFL", "FLFL") and seq:
        # IALA R0110, class 9. An "ec." in the list marks the lower
        # constant phase. Levels are categorical, intensity is unknown.
        if alt or result["long_flash"]:
            mode, seq = "insufficient", []
        elif len(seq) != 2 * expected or any(
            on != (i % 2 == 0) or (code == "FLFL" and on and dt < 2000)
            for i, (on, dt, _) in enumerate(seq)
        ):
            mode, seq = "timing_conflict", []
        else:
            result["levels"] = ["peak" if on else "fixed" for on, _, _ in seq]
            seq = [[True, dt, c] for _, dt, c in seq]
    return dict(result, period_ms=period, timing=mode, steps=seq)


# Fog signals in the two lists use opposite orders ("bl. 2s" and "2s bl").
# Read the entire bracket. A prefix of a longer pattern is not a cycle.
_EMITTER = re.compile(
    r"\b(HORN|DIAPHONE|BELL|SIREN|GONG|WHISTLE|NAUTOPHONE)\s*(?:\((\d+)\))?\s*:",
    re.IGNORECASE,
)
_DURATION = r"(\d+(?:\.\d{1,3})?)\s*s(?:ec(?:ond)?s?)?"
_SECONDS = _DURATION + r"\b"
_COUNT = re.compile(
    r"(?<![.\d])(\d+)\s*(?:bl(?:asts?)?|str(?:okes?)?)\.?\s*ev(?:ery)?\.?\s*"
    + _SECONDS,
    re.IGNORECASE,
)
_MORSE_PERIOD = re.compile(
    r"\bMo\.?\s*\(([A-Z])\)\s*(?:ev(?:ery)?\.?\s*)?" + _SECONDS, re.IGNORECASE
)
_ACOUSTIC_STEP = re.compile(
    r"(?:(bl|si|stroke)\.?\s*"
    + _SECONDS
    + r"|"
    + _DURATION
    + r"\s*-?\s*(bl(?:ast)?|si(?:lence)?)\.?(?![a-z]))",
    re.IGNORECASE,
)


def _acoustic_steps(pattern, count, period):
    steps = []
    cursor = 0
    for m in _ACOUSTIC_STEP.finditer(pattern):
        separator = pattern[cursor : m.start()]
        if (cursor and not separator) or not re.fullmatch(r"[\s,;\-]*", separator):
            return []
        on = not (m[1] or m[4]).lower().startswith("si")
        if on != (len(steps) % 2 == 0):
            return []
        steps.append(ms(m[2] or m[3]))
        cursor = m.end()
    if not steps or pattern[cursor:].strip() or not count or not period:
        return []
    if len(steps) == 1 and count == 1:
        steps.append(period - steps[0])
    # Some NGA notices print more than one identical cycle.
    n = 2 * count
    cycle = steps[:n]
    if (
        len(steps) % n
        or cycle * (len(steps) // n) != steps
        or min(cycle) <= 0
        or sum(cycle) != period
    ):
        return []
    return cycle


def _morse_consistent(steps, letter):
    # Preserve the published starting point. A cycle may start mid-letter.
    code = MORSE[letter]
    if len(steps) != 2 * len(code):
        return False
    if len(set(code)) == 1:
        return len(set(steps[::2])) == 1
    pauses = steps[1::2]
    if pauses.count(max(pauses)) != 1:
        return False
    start = (1 + pauses.index(max(pauses))) % len(code)
    sounds = steps[::2]
    sounds = sounds[start:] + sounds[:start]
    dots = [t for t, mark in zip(sounds, code) if mark == "."]
    dashes = [t for t, mark in zip(sounds, code) if mark == "-"]
    return max(dots) < min(dashes)


def sound_signal(remarks, sound):
    heads = list(_EMITTER.finditer(remarks))
    if not (sound or heads):
        return None
    first = heads[0] if heads else None
    emitter = first[1].lower() if first else sound.lower()
    body = remarks[first.end() :].strip() if first else ""
    # Do not transfer a second emitter's schedule to the first, or treat a
    # number of simultaneous horns as the number of blasts.
    header = body.splitlines()[0] if body else ""
    timing = _COUNT.search(header)
    mo = re.search(r"\bMo\.?\s*\(([A-Z])\)", header, re.IGNORECASE)
    letter = mo[1].upper() if mo else None
    if not timing and mo:
        timing = _MORSE_PERIOD.search(header)
    count = len(MORSE[letter]) if letter else None
    period = None
    steps = []
    conflict = len(heads) > 1
    if timing:
        period = ms(timing[2])
        if timing[1].isdigit():
            count = int(timing[1])
        # In some NGA entries a horn bearing is printed on the next line
        # between the period and the parenthesized pattern.
        remainder = body[timing.end() :]
        block = re.match(
            r"[. \t]*(?:in unison|\r?\n[ \t]*Horn points [^()\n]+)?[ \t]*\(([^()]*)\)",
            remainder,
            re.IGNORECASE,
        )
        if block:
            steps = _acoustic_steps(block[1], count, period)
            conflict |= not steps or bool(
                letter and not _morse_consistent(steps, letter)
            )
            conflict |= bool(re.match(r"[\s,;]*\(", remainder[block.end() :]))
        elif re.search(r"\bbl\.\s*\d", header[timing.end() :], re.IGNORECASE):
            conflict = True
    elif simple := re.match(
        _SECONDS + r"\s+blast every\s+" + _SECONDS, header, re.IGNORECASE
    ):
        count = 1
        period = ms(simple[2])
        steps = [ms(simple[1]), period - ms(simple[1])]
        conflict |= min(steps) <= 0
    elif re.search(r"\bbl\.\s*\d", header, re.IGNORECASE):
        conflict = True
    return {
        "emitter": emitter,
        "period_ms": period,
        "count": count,
        "on_off_ms": steps if not conflict else [],
        "timing": "conflict" if conflict else ("published" if steps else "unknown"),
        "waveform": "decay" if emitter in ("bell", "gong") else "sawtooth",
        "pitch_hz": None,
        "synthesized": True,
    }


def build():
    data = pd.read_parquet(OUT / "lights.parquet").fillna(
        {k: "" for k in ("characteristic", "remarks", "sound", "racon")}
    )
    codes = {s: compile_light(s) for s in sorted(data.characteristic.unique())}
    rows = []
    for r in data.itertuples():
        signature = codes[r.characteristic]
        sound = sound_signal(r.remarks, r.sound)
        if signature["kind"] == "missing" and not sound and not r.racon:
            continue
        rows.append(
            dict(
                record_id=r.record_id,
                source=r.source,
                kind=signature["kind"],
                timing=signature.get("timing"),
                signature=json.dumps(signature, separators=(",", ":")),
                audio=json.dumps(sound) if sound else None,
                racon=r.racon
                or (signature["letter"] if signature["kind"] == "racon" else None),
            )
        )
    frame = pd.DataFrame(rows)
    frame.to_parquet(OUT / "signals.parquet", index=False, compression="zstd")
    failures = Counter(
        codes[k].get("signature", k)
        for k in data.characteristic
        if codes[k]["kind"] in ("unknown", "invalid")
    )
    print(
        frame.groupby(["source", "kind"]).size(),
        frame.timing.value_counts(),
        failures.most_common(25),
    )
    write(
        OUT / "signal_metrics.json",
        dict(
            kinds=frame.kind.value_counts().to_dict(),
            timing=frame.timing.value_counts().to_dict(),
            audio=Counter(json.loads(x)["timing"] for x in frame.audio.dropna()),
            rejected=failures,
        ),
    )


if __name__ == "__main__":
    build()
