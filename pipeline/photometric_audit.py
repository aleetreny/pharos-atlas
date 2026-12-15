"""Compare published night-light ratings with optical predictions, without fitting to the ratings."""

from decimal import Decimal
import json
import re
import pandas as pd
from .sources import OUT, RAW, sha, write
from .optics.photometry import blondel_rey, luminous_nm

FI = RAW / "vintages/fi_vayla"
BASE = OUT / "vintages"
VALUE = r"[0-9]{1,4}(?:[.][0-9]{1,3})?"
TERM = re.compile(rf"(?:(\d{{1,2}})\*\(({VALUE})\+({VALUE})\)|({VALUE}))(?:\+|$)")


def ms(value):
    n = int(Decimal(value) * 1000)
    if n <= 0:
        raise ValueError("nonpositive")
    return n


def phases(expr, rhythm):
    """Read on/off times in thousandths of a second and independently require the printed total."""
    if expr == "- (Ki-F)" and rhythm == "F":
        return []
    clean = re.sub(r"\s+", "", expr).replace(",", ".")
    m = re.fullmatch(rf"([^=]+)=({VALUE})s", clean)
    if not m or not rhythm:
        raise ValueError("syntax")
    rhythm = re.sub(r"^FI(?=\s)", "Fl", rhythm)
    lhs = m[1]
    if lhs.endswith("+"):
        raise ValueError("trailing operator")
    values = []
    i = 0
    while i < len(lhs):
        t = TERM.match(lhs, i)
        if not t:
            raise ValueError("invalid term")
        if t[1]:
            if int(t[1]) < 1 or len(values) % 2:
                raise ValueError("group")
            values.extend([ms(t[2]), ms(t[3])] * int(t[1]))
        else:
            values.append(ms(t[4]))
        i = t.end()
    if len(values) % 2:  # Additional blackout follows the final short eclipse.
        if len(values) < 3 or "*" not in lhs:
            raise ValueError("unmatched phase")
        # A source group followed by an extended blackout and a separate long flash.
        n = len(lhs.split(")")[-1].strip("+").split("+"))
        if n not in (1, 3):
            raise ValueError("group_tail")
        pos = len(values) - n - 1
        values[pos : pos + 2] = [values[pos] + values[pos + 1]]
    if len(values) < 2 or sum(values) != ms(m[2]):
        raise ValueError("sum")
    period = re.search(r"([0-9]+(?:[.,][0-9]+)?)\s*s$", rhythm)
    if period and sum(values) != ms(period[1].replace(",", ".")):
        raise ValueError("character_period")
    if not re.match(r"^(?:V?Q|L?Fl|Iso|Oc)(?:\s|\(|$)", rhythm):
        raise ValueError("unknown_character")
    group = re.search(r"\(([0-9 +]+)\)", rhythm)
    expected = (sum(map(int, group[1].split("+"))) if group else 1) + int(
        bool(re.search(r"\+\s*LFl", rhythm))
    )
    if len(values) != expected * 2:
        raise ValueError("pulse_count")
    if rhythm.startswith("Oc") and sum(values[::2]) <= sum(values[1::2]):
        raise ValueError("occultation")
    if rhythm.startswith("Iso") and values[0] != values[1]:
        raise ValueError("isophase")
    return values


def stats(x):
    v = x.dropna()
    return dict(
        n=len(v),
        median_abs=float(v.abs().median()),
        p90_abs=float(v.abs().quantile(0.9)),
        median_signed=float(v.median()),
        within_005=int(v.abs().le(0.05).sum()),
    )


def run():
    raw = sorted(FI.glob("loistot_uusi_p*.geojson"))
    rows = []
    for f in raw:
        for x in json.loads(f.read_bytes())["features"]:
            r = x["properties"]
            rec = dict(
                source_id="FI_VAYLA_" + r["turvalaitenumero"],
                lamp_id=r["id"],
                role=r["laatu"],
                mode=r["laji"],
                height_m=r["korkeusvedesta"],
                fixed_cd=r["kiinteavalovoima"],
                effective_cd=r["tehollinenvalovoima"],
                published_nm=r["optinenkanto"],
                expression=r["tarkkavalotunnus"],
                rhythm=r["viralvalotunnuse"],
                timing="published",
                phases_ms=None,
                period_ms=None,
            )
            try:
                values = phases(rec["expression"], rec["rhythm"])
                if not values:
                    rec["timing"] = "fixed"
                else:
                    rec.update(
                        phases_ms=json.dumps(values, separators=(",", ":")),
                        period_ms=sum(values),
                    )
                    if (
                        len(values) == 2
                        and rec["mode"] == "Yövalo"
                        and rec["rhythm"].startswith(("Fl", "LFl", "Q", "VQ"))
                        and (rec["fixed_cd"] or 0) > 0
                        and (rec["effective_cd"] or 0) > 0
                    ):
                        for label, colour in [("100", "W"), ("200", "B")]:
                            rec["predicted_" + label + "_cd"] = blondel_rey(
                                rec["fixed_cd"], values[0] / 1000, colour
                            )
            except ValueError as exc:
                rec["timing"] = "reject_" + str(exc)
            if (
                rec["mode"] == "Yövalo"
                and (rec["effective_cd"] or 0) > 0
                and (rec["published_nm"] or 0) > 0
            ):
                rec["allard_nm"] = luminous_nm(rec["effective_cd"], 10)
            rows.append(rec)
    t = pd.DataFrame(rows)
    if t.lamp_id.duplicated().any():
        raise ValueError("Duplicate Finnish lamps")
    t["period_ms"] = t.period_ms.astype("Int32")

    def audit(group):
        e = group.allard_nm - group.published_nm
        return dict(
            allard_error_nm=stats(e),
            within_05_nm=int(e.abs().le(0.5).sum()),
            **{
                "relative_error_" + label: stats(
                    group["predicted_" + label + "_cd"] / group.effective_cd - 1
                )
                for label in ("100", "200")
            },
        )

    report = dict(
        rows=len(t),
        timing=t.timing.value_counts().to_dict(),
        all_lamps=audit(t),
        by_signal={
            k: audit(g)
            for k, g in t.assign(code=t.rhythm.str.split().str[0]).groupby("code")
            if g.predicted_100_cd.count() >= 10
        },
        source_sha256={str(f): sha(f) for f in raw},
    )
    t.to_parquet(BASE / "fi_lamps.parquet", index=False, compression="zstd")
    write(BASE / "fi_photometry.json", report)
    print(report["timing"], report["all_lamps"])


if __name__ == "__main__":
    run()
