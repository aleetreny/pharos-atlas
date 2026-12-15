"""Reconstruct explicit CCG phases without borrowing a rhythm across editions."""

import itertools
import json
import re
from pathlib import Path

import pandas as pd

from .registers import normalized
from .signals import compile_light, ms
from .sources import OUT, sha, write

SOURCE = "ca_ccg_notmar"
SECONDS = r"(\d{1,3}(?:\.\d{1,3})?)\s*s"
SEPARATOR = r"\s*;\s*(?:\|\s*)?"
OPTICAL = re.compile(
    r"\bflash\s+" + SECONDS + SEPARATOR + "eclipse\\s+" + SECONDS, re.IGNORECASE
)
HORN = re.compile(
    r"\bblast\s+" + SECONDS + SEPARATOR + r"sil\.\s+" + SECONDS, re.IGNORECASE
)


def pairs(text, pattern):
    """Read each pair, reject a partial series, and require a printed ending."""
    matches = list(pattern.finditer(text))
    if not matches:
        return []
    for a, b in itertools.pairwise(matches):
        if not re.fullmatch(SEPARATOR, text[a.end() : b.start()]):
            return []
    if not re.match(r"\s*\.(?:\s*\||\s*$)", text[matches[-1].end() :]):
        return []
    seq = [ms(t) for m in matches for t in m.groups()]
    return seq if min(seq) > 0 else []


def optical(characteristic, text):
    if not re.search(r"\beclipse\b", text, re.IGNORECASE):
        return None, "no_table"
    # Do not collapse the vertical bars of multiple lights into a single programme.
    if not re.fullmatch(
        r"(?:Fl|LFl|Oc|Mo)(?:\(\d+\)|\([A-Z]\))? [WRGY](?: \| [WRGY])* \d+(?:\.\d{1,3})?s",
        characteristic,
    ):
        return None, "ambiguous_characteristic"
    if re.search(r"secondary light|emergency light|reserve light", text, re.IGNORECASE):
        return None, "other_light"
    seq = pairs(text, OPTICAL)
    if not seq or len(re.findall(r"\b(?:flash|eclipse)\b", text, re.IGNORECASE)) != len(
        seq
    ):
        return None, "incomplete"
    p = compile_light(characteristic.replace(" | ", ""))
    if p.get("period_ms") != sum(seq) or len(p["steps"]) != len(seq):
        return None, "count_or_period"
    if p["code"] == "LFL" and min(seq[::2]) < 2000:
        return None, "short_long_flash"
    if p["code"] == "MO":
        from .signals import _morse_consistent

        if not _morse_consistent(seq, p["letter"]):
            return None, "morse_conflict"
    p["steps"] = [[i % 2 == 0, t, None] for i, t in enumerate(seq)]
    p["timing"] = "published"
    return p, "published"


def acoustic(text):
    if not re.search(r"\bblast\b", text, re.IGNORECASE):
        return None, "no_table"
    if not re.search(r"\bfog horn\s*\|\s*blast\b", text, re.IGNORECASE):
        return None, "ambiguous_emitter"
    seq = pairs(text, HORN)
    if not seq or len(re.findall(r"\b(?:blast|sil\.)", text, re.IGNORECASE)) != len(
        seq
    ):
        return None, "incomplete"
    return {
        "emitter": "horn",
        "timing": "published",
        "on_off_ms": seq,
        "count": len(seq) // 2,
        "period_ms": sum(seq),
        "period_basis": "sum_of_phases",
        "pitch_hz": None,
        "waveform": "sawtooth",
        "synthesized": True,
    }, "published"


def link(catalog, sites, lamps, vintage):
    """Require both reviewed joins and a unique code in each source population."""
    cf = catalog.copy()
    cf["code"] = normalized(cf.adm_id)
    cf = cf[
        cf.code.notna()
        & ~cf.code.duplicated(keep=False)
        & ~cf.identity_disputed
        & cf.match_basis.eq("admiralty")
        & cf.nearest_m.lt(75)
        & cf.next_gap_m.gt(100)
    ]
    lf = lamps[lamps.source.eq("nga")].copy()
    lf["code"] = normalized(lf.admiralty)
    lf = lf[lf.code.notna() & ~lf.code.duplicated(keep=False)]
    valid = sites[
        sites.count_default
        & sites.has_coordinates
        & ~sites.code_conflict
        & sites.country.eq("CA")
    ]
    vt = vintage[
        vintage.perm_identity_confirmed
        & vintage.perm_ref_source.eq(SOURCE)
        & vintage.perm_match_tier.eq("corroborated_admiralty")
        & ~vintage.identity_disputed
        & ~vintage.type_incompatible
        & ~vintage.code_conflict
        & vintage.perm_distance_m.lt(75)
        & vintage.station_id.isin(valid.station_id)
    ]
    v = vt[["station_id", "light_id", "perm_ref_source_id", "perm_distance_m"]].rename(
        columns={"perm_ref_source_id": "source_id"}
    )
    v = v.merge(lf[["light_id", "record_id", "code"]], on="light_id", validate="1:1")
    v = v[~v.source_id.duplicated(keep=False)]
    z = v.merge(
        cf[["source_id", "code", "candidate_station_id"]],
        on=["source_id", "code"],
        validate="1:1",
    )
    return z[z.station_id.eq(z.candidate_station_id)].drop(
        columns=["candidate_station_id", "code"]
    )


def compare(ref, other, *, audio=False):
    if not ref or pd.isna(other):
        return "not_comparable"
    actual = json.loads(other)
    if audio:
        if actual["timing"] != "published" or actual["emitter"] != ref["emitter"]:
            return "not_comparable"
        a = ref["on_off_ms"]
        b = actual["on_off_ms"]
    else:
        if actual.get("kind") != "light" or not actual.get("steps"):
            return "not_comparable"
        if any(
            ref[key] != actual[key]
            for key in (
                "code",
                "groups",
                "letter",
                "long_flash",
                "alternating",
                "directional",
                "count",
            )
        ) or set(ref["colors"]) != set(actual["colors"]):
            return "different_characteristic"
        if [on for on, _, _ in ref["steps"]] != [on for on, _, _ in actual["steps"]]:
            return "different_phases"
        a = [t for _, t, _ in ref["steps"]]
        b = [t for _, t, _ in actual["steps"]]
    if actual["period_ms"] != ref["period_ms"]:
        return "different_period"
    if a == b:
        return "exact"
    if any(a == b[i:] + b[:i] for i in range(2, len(b), 2)):
        return "cyclic_shift"
    return "different_phases"


def build(base=OUT / "reviewed/global", dest=OUT / "canada"):
    names = ["registers", "stations", "lights", "vintage"]
    paths = {k: base / (k + ".parquet") for k in names}
    paths["lights"] = OUT / "global/lights.parquet"
    paths["signals"] = OUT / "signals.parquet"
    regs = pd.read_parquet(paths["registers"])
    c = regs[regs.source.eq(SOURCE)]
    if c.empty or c[["source_id", "raw_file", "raw_sha256"]].isna().any().any():
        raise ValueError("Missing CCG source reference")
    for path, group in c.groupby("raw_file"):
        if set(group.raw_sha256) != {sha(Path(path))}:
            raise ValueError("Stale Canadian document")
    links = link(c, *(pd.read_parquet(paths[k]) for k in names[1:]))
    main = pd.read_parquet(
        paths["signals"], columns=["record_id", "signature", "timing", "audio"]
    )
    t = c.merge(links, on="source_id", how="left", validate="1:1").merge(
        main, on="record_id", how="left", validate="m:1"
    )
    rows = []
    for r in t.itertuples():
        text = r.structure_desc if pd.notna(r.structure_desc) else ""
        char = r.light_characteristic if pd.notna(r.light_characteristic) else ""
        opt, op_state = optical(char, text)
        horn, horn_state = acoustic(text)
        if op_state == horn_state == "no_table":
            continue
        rows.append(
            {
                "source": SOURCE,
                "source_id": r.source_id,
                "raw_sha256": r.raw_sha256,
                "station_id": r.station_id,
                "nga_record_id": r.record_id,
                "nga_light_id": r.light_id,
                "distance_m": r.perm_distance_m,
                "optical_status": op_state,
                "audio_status": horn_state,
                "signature": json.dumps(opt, separators=(",", ":")) if opt else None,
                "audio": json.dumps(horn, separators=(",", ":")) if horn else None,
                "nga_timing": r.timing,
                "optical_comparison": compare(opt, r.signature),
                "audio_comparison": compare(horn, r.audio, audio=True),
            }
        )
    d = pd.DataFrame(rows).sort_values("source_id").reset_index(drop=True)
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / "programs.parquet"
    d.to_parquet(out, index=False, compression="zstd")
    report = {
        "register_rows": len(c),
        "documents": int(c.raw_sha256.nunique()),
        "rows": len(d),
        "both_joins": len(links),
        "linked_rows": int(d.station_id.count()),
        "inputs": {k: sha(p) for k, p in paths.items()},
        "sha256": sha(out),
        "by_timing": {
            k: v.optical_comparison.value_counts().to_dict()
            for k, v in d.groupby("nga_timing")
        },
        **{
            k: d[k].value_counts().to_dict()
            for k in [
                "optical_status",
                "audio_status",
                "optical_comparison",
                "audio_comparison",
            ]
        },
    }
    write(dest / "summary.json", report)
    return report


if __name__ == "__main__":
    print(build())
