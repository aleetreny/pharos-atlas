"""Assemble and verify a portable local overlay. Never write to the base release."""

import argparse
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import pyarrow.parquet as pq

from ..sources import sha, write
from . import concordance, coverage, evidence, gallery, options, programs, pulses, works
from .common import BASE, OUT

TABLES = {
    "map_coverage": "map_coverage",
    "by_country": "by_country",
    "programs": "programs",
    "pulse_index": "pulse_index",
    "illustrations": "illustrations",
    "photo_options": "photo_options",
    "heritage": "heritage",
    "fi_lamps": "finnish/lamps",
    "fi_marks": "finnish/marks",
    "sea": "finnish/metrics",
    "lake_checks": "inland/checks",
    "lake": "inland/metrics",
}
DB = OUT / "atlas_extra.duckdb"
CHECKS = OUT / "SHA256SUMS"
MANIFEST = OUT / "manifest.json"


def wasm(path):
    proc = subprocess.run(
        ["node", str(Path(__file__).with_name("check.cjs")), str(path)],
        check=True,
        env={
            **os.environ,
            "NODE_PATH": str(Path("_local/wasm/node_modules").resolve()),
        },
        stdout=subprocess.PIPE,
        text=True,
    )
    return json.loads(proc.stdout.splitlines()[-1])


def assemble():
    with TemporaryDirectory(dir=OUT) as folder:
        path = Path(folder) / DB.name
        with duckdb.connect() as db:
            db.execute(f"ATTACH '{path}' AS addition (STORAGE_VERSION 'v1.2.0')")
            db.execute("USE addition")
            db.execute("SET threads=1")
            for name, rel in TABLES.items():
                db.execute(
                    f"CREATE TABLE {name} AS SELECT * FROM '{OUT}/{rel}.parquet'"
                )
                if name != "by_country":
                    db.execute(f"CREATE INDEX idx_{name} ON {name}(station_id)")
            db.execute("CHECKPOINT addition")
        receipt = wasm(path)
        path.replace(DB)
    return receipt


def inventory():
    return sorted(
        p
        for p in OUT.rglob("*")
        if p.is_file() and p != CHECKS and not p.name.startswith(".")
    )


def build():
    for module in (programs, pulses, works, gallery, options, concordance):
        module.build()
    evidence.materialize()
    coverage.build()
    receipt = assemble()
    files = {}
    for p in inventory():
        if p == MANIFEST:
            continue
        item = {"bytes": p.stat().st_size, "sha256": sha(p)}
        if p.suffix == ".parquet":
            md = pq.read_metadata(p)
            item.update(rows=md.num_rows, columns=md.schema.to_arrow_schema().names)
        files[str(p.relative_to(OUT))] = item
    write(
        MANIFEST,
        {
            "base": "0.5.6",
            "base_manifest": sha(BASE / "manifest.json"),
            "base_sums": sha(BASE / "SHA256SUMS"),
            "type": "optional_local_overlay",
            "navigation": False,
            "public_distribution": False,
            "human_review": False,
            "tables": TABLES,
            "wasm": receipt,
            "files": files,
        },
    )
    CHECKS.write_text("".join(f"{sha(p)}  {p.relative_to(OUT)}\n" for p in inventory()))


def verify():
    info = json.loads(MANIFEST.read_bytes())
    if info["base_manifest"] != sha(BASE / "manifest.json") or info["base_sums"] != sha(
        BASE / "SHA256SUMS"
    ):
        raise ValueError("Base changed")
    sums = {line[66:]: line[:64] for line in CHECKS.read_text().splitlines()}
    actual = {str(p.relative_to(OUT)): sha(p) for p in inventory()}
    if sums != actual or {k: v["sha256"] for k, v in info["files"].items()} != {
        k: h for k, h in actual.items() if k != MANIFEST.name
    }:
        raise ValueError("Digest mismatch")
    if info["wasm"] != wasm(DB):
        raise ValueError("WASM drift")
    print("Verified", len(sums), info["wasm"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", action="store_true")
    if not parser.parse_args().verify:
        build()
    verify()
