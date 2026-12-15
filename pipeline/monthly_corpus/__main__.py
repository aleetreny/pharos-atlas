"""Build the monthly USLSS corpus locally, preserving first-pass predictions."""

import csv
import json
from decimal import Decimal

import pyarrow as pa
import pyarrow.parquet as pq

from .audit import REFERENCE, cohort, evaluate
from .predict import predict, verify_lock, write
from .reader import HERE, LEGACY, OUT, ROOT, ZONES, read, records, sha


# Washington, Government Printing Office. Transcribed from each retained title page.
IMPRINT = {1876: 1876, 1879: 1879, 1880: 1880, 1881: 1881, 1882: 1883,
           1884: 1885, 1888: 1889, 1893: 1894, 1896: 1897, 1902: 1903}


def coverage():
    scans = records("sample.csv")
    sources = records("sources.csv")
    existing = {v["source_volume_id"]: v for v in scans}
    if len(scans) != len(sources) or set(existing) != {s["volume_id"] for s in sources}:
        raise ValueError("Sample differs from cached USLSS inventory")
    for source in sources:
        scan = existing[source["volume_id"]]
        if scan["fiscal_year"] != source["target_year"]:
            raise ValueError("Fiscal year and source catalog differ")
        if bool(source["duplicate_of"]) != (scan["group"] == "duplicate"):
            raise ValueError("Duplicate assignment differs from the catalog")
        if source["duplicate_of"]:
            primary = existing[source["duplicate_of"]]
            if primary["fiscal_year"] != scan["fiscal_year"] or primary["group"] == "duplicate":
                raise ValueError("Invalid duplicate target")
    result = []
    for year in range(1876, 1915):
        available = [v for v in scans if int(v["fiscal_year"]) == year]
        kept = [v for v in available if v["group"] != "duplicate"]
        if available and len(kept) != 1:
            raise ValueError("Expected one retained scan per available fiscal year")
        primary = kept[0] if kept else {}
        result.append(dict(
            fiscal_year=year, start=f"{year-1}-07-01", end=f"{year}-06-30",
            status=primary.get("group", "missing_from_cache"), print_year=IMPRINT.get(year),
            source_volume_id=primary.get("source_volume_id"), title_page=primary.get("title_page"),
            tables=len(ZONES) if kept else 0,
            excluded_scans=" ".join(v["source_volume_id"] for v in available if v != primary)))
    return result


def annual_checks(columns):
    """Post hoc corroboration only. Never used by the reader or scorer."""
    annual = {}
    for a in records("annual.csv"):
        key = int(a["fiscal_year"]), int(a["pdf_page"])
        if key in annual or int(a["on_board"]) != int(a["passengers"]) + int(a["crew"]):
            raise ValueError(f"Duplicate or incoherent summary at {key}")
        annual[key] = a
    expected = {(c["fiscal_year"], c["pdf_page"]) for c in columns if c["group"] == "external"}
    if set(annual) != expected:
        raise ValueError("Annual summaries differ from the external cohort")
    result = []
    for c in columns:
        if c["group"] != "external" or c["field"] not in (
            "total", "total_loss", "passengers", "crew", "lives_lost"
        ):
            continue
        a = annual[c["fiscal_year"], c["pdf_page"]]
        value = int(a[c["field"]])
        result.append(dict(
            **{k: c[k] for k in ("source_volume_id", "fiscal_year", "section", "pdf_page", "field",
                                  "review_subtotal", "read_subtotal", "sum_body")},
            summary_pdf_page=int(a["summary_pdf_page"]), summary_table=int(a["summary_table"]),
            annual_value=value, agrees_visual=value == c["review_subtotal"],
            agrees_total_ocr=value == c["read_subtotal"], agrees_body_ocr=value == c["sum_body"]))
    return result


def verify_run(lock):
    first = json.loads((HERE / "first_run.json").read_text())
    current = json.loads((OUT / "run.json").read_text())
    if not lock["frozen_utc"] < first["started_utc"] < first["finished_utc"]:
        raise ValueError("Invalid freeze chronology")
    frozen = sha(HERE / "freeze.json")
    digest = sha(OUT / "external.jsonl")
    for receipt in (current, first):
        if receipt["freeze_sha256"] != frozen or receipt["predictions_sha256"] != digest:
            raise ValueError("First-pass predictions or freeze do not match the receipt")
    return current


def save_csv(name, rows):
    with (OUT / name).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def build():
    if not (OUT / "external.jsonl").exists():
        predict()
    lock = verify_lock()
    run = verify_run(lock)
    rows, cells, columns, pages, scores = evaluate(cohort(lock))
    annual = annual_checks(columns)
    years = coverage()
    for row in rows:
        value = row["tonnage_lost"]
        if value is not None:
            row["tonnage_lost"] = Decimal(value).quantize(Decimal("0.01"))
    for name, table in (("monthly.parquet", rows), ("cells.parquet", cells)):
        pq.write_table(pa.Table.from_pylist(table), OUT / name, compression="zstd")
    save_csv("checks.csv", columns)
    save_csv("annual_checks.csv", annual)
    save_csv("pages.csv", pages)
    save_csv("coverage.csv", years)
    write(OUT / "metrics.json", scores)
    inputs = [p for p in sorted(HERE.iterdir()) if p.is_file() and not p.name.startswith(".")]
    inputs.extend([read.HERE / name for name in ("__init__.py", "read.py", "glyphs.txt", "audit.py")])
    inputs.extend([LEGACY / "pages.jsonl", LEGACY / "manifest.json", *REFERENCE.values()])
    hashes = {str(p.relative_to(ROOT)): sha(p) for p in inputs}
    hashes.update({str(read.pdf(v).relative_to(ROOT)): h for v, h in lock["pdf_sha256"].items()})
    outputs = ("external.jsonl", "run.json", "monthly.parquet", "cells.parquet",
               "checks.csv", "annual_checks.csv", "pages.csv", "coverage.csv", "metrics.json")
    manifest = dict(
        schema_version=1, source="USLSS annual reports, local scans", fiscal_year_end="06-30",
        catalog_snapshot=dict(path="data/processed/archives/manifests/volume_catalog.parquet",
                              sha256="4450b005b4257613fb5dc082736751180716ac0cd3382e468960c6558e461600",
                              rows=47, selection="series = uslss_annual_report", file="sources.csv"),
        pdf_page_origin=1, cell_indices_origin=0, long_side_pixels=4200,
        counts=dict(scans=len(lock["pdf_sha256"]), years=sum(bool(y["tables"]) for y in years),
                    missing_years=sum(not y["tables"] for y in years), tables=len(pages),
                    months=sum(r["is_month"] for r in rows), undated=sum(r["is_undated"] for r in rows),
                    totals=sum(r["is_total"] for r in rows), positions=len(cells), columns=len(columns)),
        annual_posthoc=dict(comparisons=len(annual), **{
            metric: sum(a[metric] for a in annual)
            for metric in ("agrees_visual", "agrees_total_ocr", "agrees_body_ocr")}),
        external_run=run, frozen_utc=lock["frozen_utc"], pyarrow=pa.__version__,
        legacy_method="local_value", external_method="pooled legacy glyphs, fixed nine-column layout",
        input_sha256=hashes, output_sha256={name: sha(OUT / name) for name in outputs})
    write(OUT / "manifest.json", manifest)
    print(manifest["counts"], manifest["annual_posthoc"])
    for group in ("external", "legacy"):
        print(group, dict(scores[group]))


if __name__ == "__main__":
    build()
