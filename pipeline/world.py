"""Bounded streaming CUDA batches on verified Copernicus tiles, with per-record failures."""

import argparse
import io
import json
import zipfile
from .sources import OUT, write
from .accelerator import run

ROOT = OUT / "world"


def plan():
    import pandas as pd
    from .optics.catalog import select

    d = pd.read_parquet(OUT / "classified.parquet")
    # Linked and unconfirmed major coastal lights are not a definitive active inventory.
    d = d[d["class"].isin(["linked", "coastal_candidate"])].copy()
    ROOT.mkdir(parents=True, exist_ok=True)
    d.to_parquet(ROOT / "candidates.parquet", index=False)
    batch, ledger = select(ROOT / "candidates.parquet", pilot=False, min_nm=0.1)
    ledger.to_parquet(ROOT / "selection.parquet", index=False)
    cols = [
        "light_id",
        "record_id",
        "lon",
        "lat",
        "focal_m",
        "range_nm",
        "range_raw",
        "remarks",
        "characteristic",
    ]
    rows = (
        batch[cols].astype(object).where(batch[cols].notna(), None).to_dict("records")
    )
    print(len(rows), ledger.reason.value_counts().to_dict())
    write(ROOT / "requests.json", rows)
    return rows


def potentials():
    """Geometry-only supplement for unmatched P2923 or historical station positions."""
    import pandas as pd

    root = OUT / "potential"
    root.mkdir(exist_ok=True)
    opt = pd.read_parquet(ROOT / "optics.parquet")
    members = pd.read_parquet(OUT / "global/membership.parquet")
    wd = pd.read_parquet(OUT / "wikidata.parquet")
    wd["entity_id"] = "wd:" + wd.source_id
    d = wd.merge(members, on="entity_id", validate="1:1")
    d = d[
        ~d.station_id.isin(opt[opt.samples.notna()].station_id)
        & d.focal_m.between(1, 500)
        & d.lat.between(-84, 84)
        & d.lon.between(-180, 180)
    ].copy()
    d["range_nm"] = d.range_nm.where(d.range_nm.between(0.1, 60))
    d["light_id"] = "potential:" + d.source_id
    d["historical_flag"] = d.p576_all.map(len) > 0
    d["has_range"] = d.range_nm.notna()
    d = d.sort_values(
        ["representative", "has_range", "light_id"], ascending=[False, False, True]
    ).drop_duplicates("station_id")
    d = d.assign(y=d.lat // 1, x=d.lon // 1).sort_values(
        ["y", "x", "lat", "lon", "light_id"]
    )
    cols = [
        "light_id",
        "entity_id",
        "station_id",
        "lat",
        "lon",
        "focal_m",
        "range_nm",
        "historical_flag",
    ]
    d[cols].to_parquet(root / "selection.parquet", index=False)
    todo = d[cols].assign(potential=True)
    rows = todo.astype(object).where(todo.notna(), None).to_dict("records")
    write(root / "requests.json", rows)
    return rows


def world(payload):
    import io
    import sys
    import time
    import math
    import zipfile
    import numpy as np
    from concurrent.futures import ThreadPoolExecutor

    with zipfile.ZipFile(io.BytesIO(payload["modules"])) as z:
        z.extractall("/tmp/pharos")
    sys.path.insert(0, "/tmp/pharos")
    from optics.dem import RAW, Terrain, tile_name, fetch, HOST
    from optics.photometry import angular_grid, photometry, sectors
    from optics.engine import RADIUS, trace, geodesics

    terrain = Terrain()

    def tiles(row):
        lat, lon, h = row["lat"], row["lon"], row["focal_m"]
        radius = (
            29500
            if row.get("relief")
            else (
                max(28000, (math.sqrt(h) + math.sqrt(5)) * math.sqrt(2 * RADIUS / 0.87))
                + 1400
            )
        )
        dy = radius / 110000
        dx = dy / math.cos(math.radians(abs(lat) + dy))
        return {
            tile_name(y, x)
            for y in range(math.floor(lat - dy), math.floor(lat + dy) + 1)
            for x in range(math.floor(lon - dx), math.floor(lon + dx) + 1)
        } & terrain.index[30]

    records = payload["rows"]
    needs = [tiles(r) for r in records]

    def download(key):
        fetch(HOST.format(30) + key + "/" + key + ".tif", RAW / (key + ".tif"))

    def compute(row):
        if row.get("relief"):
            from optics.relief import compute as conditional

            return conditional(row, terrain)
        lat, lon, h = row["lat"], row["lon"], row["focal_m"]
        potential = row.get("potential", False)
        if potential:
            edges = np.linspace(0, 360, 721)
            colors = np.full(720, "?", dtype="<U1")
            flags = ["wd_focal", "unrestricted_geometry_only"]
        else:
            arcs, flags = sectors(row["remarks"], row["characteristic"])
            edges, colors = angular_grid(720, arcs, row["characteristic"])
            if "?" in colors or not colors.any():
                raise ValueError("unresolved sector")
        if not math.isfinite(z := terrain.sample(lon, lat)) or z >= h:
            raise ValueError("source clearance")
        n = math.ceil(
            max(27780, (math.sqrt(h) + math.sqrt(5)) * math.sqrt(2 * RADIUS / 0.87))
            / 30
        )
        knots, stride = geodesics(lon, lat, (edges[:-1] + edges[1:]) / 2, n, 30)
        mosaic = terrain.mosaic(lon, lat, knots)
        t = time.monotonic()
        state = trace(mosaic, knots, stride, n, 30.0, h, backend="cuda")
        elapsed = (time.monotonic() - t) * 1000
        info = dict(
            ground_m=z,
            ms=elapsed,
            missing=int(np.count_nonzero(state == 4)),
            flags=flags,
            photometry=photometry(row, colors) if row["range_nm"] else {},
            potential=potential,
            n=state.size,
            visible=int(np.count_nonzero(state == 1)),
        )
        buf = io.BytesIO()
        np.savez_compressed(
            buf,
            state=state,
            edges=edges,
            colours=colors,
            step_m=30.0,
            lat=lat,
            lon=lon,
            light_id=row["light_id"],
        )
        return info, buf.getvalue()

    start = time.monotonic()
    futures = {}
    sent = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        for offset in range(0, len(records), 32):
            if time.monotonic() - start > payload["limit_s"] or sent > 3_000_000_000:
                break
            active = set().union(*needs[max(0, offset - 96) : offset + 96])
            for k in sorted(active):
                if k not in futures:
                    futures[k] = pool.submit(download, k)
            for k in set(futures) - active:
                if futures[k].done():
                    del futures[k]
                    (RAW / (k + ".tif")).unlink(missing_ok=True)
            output = []
            for i, row in enumerate(records[offset : offset + 32], offset):
                try:
                    for k in needs[i]:
                        futures[k].result()
                    diag, blob = compute(row)
                    sent += len(blob)
                except Exception as err:
                    diag, blob = {"error": str(err)[:350]}, None
                    if "CUDA" in str(err) or "NVRTC" in str(err):
                        raise
                output.append((row["light_id"], diag, blob))
            files = terrain.files.copy()
            terrain.files.clear()
            yield output, files
            if offset % 320 == 0:
                print(
                    offset + len(output),
                    len(records),
                    round(time.monotonic() - start),
                    flush=True,
                )


def launch(
    job,
    limit,
    timeout,
    potential=False,
    pilot=False,
    odbl=False,
    hydro=False,
    relief=False,
    additional=False,
):
    root = OUT / "potential" if potential else ROOT
    if potential != job.startswith("potential-"):
        raise ValueError("Check target")
    if odbl != job.startswith("odbl-") or odbl and potential:
        raise ValueError("Check ODbL isolation")
    if hydro != job.startswith("hydro-") or hydro and (odbl or potential):
        raise ValueError("Check national selection")
    if relief != job.startswith("relief-") or relief and (odbl or hydro or potential):
        raise ValueError("Check terrain selection")
    if (
        additional != job.startswith("additional-")
        or additional
        and (relief or odbl or hydro or potential)
    ):
        raise ValueError("Check supplemental signals")
    if additional:
        from .components import ROOT as root, select

        rows = select()
    elif relief:
        from .relief import ROOT as root, select

        rows = select()
    elif hydro:
        from .hydro import ROOT as root, select

        rows = select()
    elif odbl:
        from .odbl_optics import ROOT as root, select

        rows = select()
    else:
        rows = potentials() if potential else plan()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for f in [
            "__init__.py",
            "dem.py",
            "engine.py",
            "radial.cu",
            "photometry.py",
            "relief.py",
        ]:
            z.write("pipeline/optics/" + f, "optics/" + f)
    dest = root / job
    dest.mkdir(exist_ok=False)
    prior = set()
    for file in root.glob("*/batch-*.json"):
        for r in json.loads(file.read_text())["rows"]:
            if r.get("error") in (None, "source clearance"):
                prior.add(r["light_id"])
    pending = [r for r in rows if r["light_id"] not in prior][:limit]
    if not pending:
        raise ValueError("No unprocessed requests")
    write(dest / "input.json", pending)
    pos = 0

    def consume(batch):
        nonlocal pos
        records, files = batch
        ledger = []
        for key, diag, blob in records:
            if pending[pos]["light_id"] != key:
                raise ValueError("Ordering mismatch")
            if blob:
                filename = f"{pos:06d}.bin.gz" if relief else f"{pos:06d}.npz"
                (dest / filename).write_bytes(blob)
                diag["file"] = filename
            ledger.append(dict(light_id=key, **diag))
            pos += 1
        write(dest / f"batch-{pos:06d}.json", {"rows": ledger, "files": files})
        print(
            pos,
            "of",
            len(pending),
            "returned",
            sum("file" in r for r in ledger),
            flush=True,
        )
        return len(ledger)

    payload = dict(modules=buf.getvalue(), rows=pending, limit_s=timeout - 130)
    run(
        job,
        "optics",
        world,
        payload,
        packages=("cupy-cuda12x[ctk]>=14,<15", "pyproj", "rasterio", "requests"),
        timeout=timeout,
        pilot=pilot,
        consume=consume,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("job")
    parser.add_argument("--limit", type=int, default=30000)
    parser.add_argument("--timeout", type=int, default=6800)
    parser.add_argument("--additional", action="store_true")
    parser.add_argument("--relief", action="store_true")
    parser.add_argument("--hydro", action="store_true")
    parser.add_argument("--odbl", action="store_true")
    parser.add_argument("--potential", action="store_true")
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    if args.job == "plan":
        plan()
    else:
        launch(
            args.job,
            args.limit,
            args.timeout,
            args.potential,
            args.pilot,
            args.odbl,
            args.hydro,
            args.relief,
            args.additional,
        )
