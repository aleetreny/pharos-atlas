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


def sound_signal(remarks, sound):
    m = re.search(
        r"\b(HORN|DIAPHONE|BELL|SIREN|GONG|WHISTLE|NAUTOPHONE)\s*:\s*([^\n]*)",
        remarks,
        re.I,
    )
    if not (sound or m):
        return None
    emitter = m[1].lower() if m else sound.lower()
    body = m[2] if m else ""
    timing = re.search(
        r"(\d+)\s*(?:bl(?:asts?)?|str(?:okes?)?)\.?\s*ev(?:ery)?\.?\s*" + DURATION,
        body,
        re.I,
    )
    pairs = re.findall(r"bl\.\s*" + DURATION + r",\s*si\.\s*" + DURATION, body, re.I)
    seq = [ms(v) for pair in pairs for v in pair]
    count = int(timing[1]) if timing else None
    period = ms(timing[2]) if timing else None
    single_blast = re.search(DURATION + r"\s*bl", body, re.I)
    if single_blast and count == 1 and not seq:
        seq = [ms(single_blast[1]), period - ms(single_blast[1])]
    valid = (
        bool(seq) and len(seq) == 2 * count and sum(seq) == period and min(seq) > 0
        if count
        else False
    )
    return dict(
        emitter=emitter,
        period_ms=period,
        count=count,
        on_off_ms=seq if valid else [],
        timing="published" if valid else ("conflict" if seq else "unknown"),
        waveform="decay" if emitter in ("bell", "gong") else "sawtooth",
        pitch_hz=None,
        synthesized=True,
    )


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
