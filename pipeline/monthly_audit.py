"""Score every held-out printed subtotal. Keep source text, inputs and revised predictions separate."""

from pathlib import Path
from decimal import Decimal
import re
import json
import numpy as np
import pandas as pd
from .sources import OUT, sha, write
from .glyphs import ROOT, fuse
from .ocr import ROOT as OCR

BASE = OUT / "monthly_corpus"
DEST = OUT / "research_only/monthly_review"
IDX = ["fiscal_year", "pdf_page", "i", "j"]
SECOND = Path("research/validation/uslss_second.csv")


def decode(text, rows, n=9):
    values = []
    for line in text.strip().splitlines():
        columns = [v.strip() for v in line.split(",")]
        if len(columns) != n:
            values.append([None] * n)
        else:
            values.append(
                [int(v) if re.fullmatch(r"[0-9]{1,8}", v) else None for v in columns]
            )
    if len(values) != rows:
        return [None] * (rows * n)
    return [v for line in values for v in line]


def add_readings(d):
    output = {}
    for folder in sorted(OCR.glob("aligned-*/request.json")):
        request = json.loads(folder.read_bytes())
        for key, r in request["inputs"].items():
            p = folder.parent / (key + ".json")
            if not p.exists():
                continue
            k = Path(r["pdf"]).stem, r["page"]
            if k in output or sha(OCR / "input" / (key + ".png")) != r["raster_sha256"]:
                raise ValueError("Repeated or changed input")
            z = json.loads(p.read_bytes())
            output[k] = z["text"] if z["ended"] else ""
    if len(output) != 30:
        raise ValueError(f"Incomplete Qwen set ({len(output)})")
    d["vlm"] = np.nan
    for k, page in d.groupby(["source_volume_id", "pdf_page"]):
        q = page.sort_values(["i", "j"])
        if len(q) % 9 or q.j.nunique() != 9:
            raise ValueError("unexpected layout")
        d.loc[q.index, "vlm"] = np.array(decode(output[k], len(q) // 9), dtype=float)
    d["fused"] = [fuse(r.ocr_units, r.ink, r.gradient, r.vlm) for r in d.itertuples()]
    return d


def read_again(d, path):
    x = pd.read_csv(path, dtype=str, keep_default_na=False)
    k = ["fiscal_year", "pdf_page", "row", "column"]
    for col in ["fiscal_year", "pdf_page", "column"]:
        x[col] = x[col].astype(int)
    d = d.copy()
    d["row"] = d.period.str.lower().apply(
        lambda s: s if s in ("total", "unknown") else s[:3]
    )
    d["column"] = d.j + 1
    joined = d.merge(x, on=k, validate="1:1", how="outer", indicator=True)
    if not joined._merge.eq("both").all():
        raise ValueError(joined._merge.value_counts())

    def units(r):
        if r.value == "?":
            return None
        if r.value == ".":
            return 0
        value = Decimal(r.value.replace(",", "")) * int(r.scale)
        if value < 0 or int(value) != value:
            raise ValueError("Invalid unit")
        return int(value)

    joined["second_units"] = joined.apply(units, axis=1)
    return joined.drop(columns=["row", "column", "_merge", "value"])


ADJ = SECOND.with_name("uslss_adjudication.csv")


def adjudicate(a):
    # Blind, shuffled adjudication of *only* disputes. Calculations never supply a value.
    review = pd.read_csv(ADJ, keep_default_na=False, dtype={"value": str})
    x = a.merge(review, on=IDX, validate="1:1", how="outer", indicator=True)
    disputed = (
        x.visual_units.isna()
        | x.second_units.isna()
        | x.visual_units.ne(x.second_units)
    )
    if x._merge.eq("right_only").any() or not x._merge.eq("both").equals(disputed):
        raise ValueError("Inconsistent adjudication set")
    raw = x.value.replace("?", np.nan).replace(".", "0")
    unit = pd.to_numeric(raw, errors="raise") * x.scale
    if ((unit.dropna() % 1 != 0) | (unit.dropna() < 0)).any():
        raise ValueError("Invalid adjudication units")
    x["third_units"] = unit
    x["consensus"] = x.visual_units.where(
        ~disputed, unit.where(unit.eq(x.visual_units) | unit.eq(x.second_units))
    )
    return x.drop(columns=["value", "_merge"])


def scores(d, name, target):
    columns = []
    for (fy, p, j), part in d.groupby(["fiscal_year", "pdf_page", "j"]):
        subtotal = part.loc[part.is_total]
        if len(subtotal) != 1:
            raise ValueError("Expected one subtotal")
        val = subtotal[target].iloc[0]
        body = part.loc[~part.is_total, name]
        calc = body.sum(min_count=len(body))
        total = subtotal[name].iloc[0]
        columns.append(
            dict(
                fiscal_year=fy,
                pdf_page=p,
                j=j,
                reader=name,
                target=target,
                expected=val,
                computed=calc,
                printed_ok=bool(calc == val),
                direct_ok=bool(total == val),
                internal_ok=bool(calc == total),
            )
        )
    x = pd.DataFrame(columns)
    return x, dict(
        subtotals=len(x),
        correct=int(x.printed_ok.sum()),
        direct=int(x.direct_ok.sum()),
        internal=int(x.internal_ok.sum()),
        positions=int(d[target].count()),
        correct_positions=int(d[name].eq(d[target]).sum()),
        abstentions=int(d[name].isna().sum()),
        pages_exact=int(x.groupby(["fiscal_year", "pdf_page"]).printed_ok.all().sum()),
    )


def run(second=True):
    receipt = json.loads((ROOT / "receipt.json").read_bytes())
    if receipt["reader"] != sha(Path("pipeline/glyphs.py")) or receipt[
        "prediction"
    ] != sha(ROOT / "predicted.parquet"):
        raise ValueError("Frozen reader changed")
    a = pd.read_parquet(BASE / "cells.parquet")
    inputs = [BASE / "cells.parquet", ROOT / "receipt.json"]
    if second:
        a = read_again(a, SECOND)
        inputs.append(SECOND)
    if second:
        a = adjudicate(a)
        inputs.append(ADJ)
    d = a[a.group.eq("external")].merge(
        pd.read_parquet(ROOT / "predicted.parquet"), on=IDX, validate="1:1"
    )
    if len(d) != 3528 or len(a) != 6128:
        raise ValueError("Missing observations")
    d = add_readings(d)
    frames = []
    results = {}
    for target in ["visual_units"] + (["second_units", "consensus"] if second else []):
        results[target] = {}
        for name in ("ocr_units", "ink", "gradient", "vlm", "fused"):
            x, summary = scores(d, name, target)
            if len(x) != 270:
                raise ValueError("Unstable denominator")
            results[target][name] = summary
            frames.append(x.assign(scope="external"))
    results["changed_positions"] = int(
        (~d.fused.fillna(-1).eq(d.ocr_units.fillna(-1))).sum()
    )
    if second:
        results["two_readers"] = {}
        for group, z in a.groupby("group"):
            valid = z.visual_units.notna() & z.second_units.notna()
            results["two_readers"][group] = dict(
                positions=len(z),
                both_read=int(valid.sum()),
                agree=int(z.visual_units.eq(z.second_units).sum()),
                different=int((valid & z.visual_units.ne(z.second_units)).sum()),
            )
        a["agreed_units"] = a.visual_units.where(a.visual_units.eq(a.second_units))
        a = a.merge(d[IDX + ["fused"]], on=IDX, how="left", validate="1:1")
        a["combined"] = a.ocr_units.where(a.group.eq("legacy"), a.fused)
        results["whole_corpus_including_development"] = {}
        for name in ("ocr_units", "combined", "consensus"):
            totals, summary = scores(a, name, "consensus")
            if len(totals) != 470:
                raise ValueError("Incomplete monthly readings")
            results["whole_corpus_including_development"][name] = summary
            frames.append(totals.assign(scope="all_including_development"))
        results["adjudication"] = dict(
            disputed=len(pd.read_csv(ADJ)),
            unresolved=int(a.consensus.isna().sum()),
            unresolved_totals=int((a.consensus.isna() & a.is_total).sum()),
        )
        a.to_parquet(DEST / "independent.parquet", index=False)
    results["inputs"] = {str(f): sha(f) for f in inputs}
    d.to_parquet(DEST / "predictions.parquet", index=False)
    pd.concat(frames).to_parquet(DEST / "checks.parquet", index=False)
    write(DEST / "metrics.json", results)
    print(results)


if __name__ == "__main__":
    DEST.mkdir(exist_ok=True, parents=True)
    run(SECOND.is_file())
