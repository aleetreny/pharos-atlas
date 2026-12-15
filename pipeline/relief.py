"""Pack disjoint terrain scenarios for geocoded sites without an accepted existing grid."""

import gzip, hashlib, json
import pandas as pd
import numpy as np
from .sources import OUT, write, sha

ROOT = OUT / "relief"


def gap():
    sites = pd.read_parquet(OUT / "global/stations.parquet")
    assigned = set()
    for layer in ("world", "potential"):
        d = pd.read_parquet(OUT / layer / "optics.parquet")
        assigned.update(d.loc[d.samples.notna(), "station_id"])
    rows = sites[sites.has_coordinates & ~sites.station_id.isin(assigned)].copy()
    rows["light_id"] = "relief:" + rows.station_id
    rows["focal_m"] = rows.focal_m.where(rows.focal_m.between(1, 500))
    if not rows.light_id.is_unique or (rows.lat.abs() > 84).any():
        raise ValueError("Unsupported site")
    return rows.assign(y=rows.lat // 1, x=rows.lon // 1).sort_values(
        ["y", "x", "lat", "lon", "light_id"]
    )


def select():
    ROOT.mkdir(exist_ok=True)
    targets = gap()[["light_id", "station_id", "lat", "lon", "focal_m"]].assign(
        relief=True
    )
    rows = targets.astype(object).where(targets.notna(), None).to_dict("records")
    write(ROOT / "requests.json", rows)
    return rows


def validate(site, rec, content):
    from .optics.relief import LEVELS, RAYS, STEPS

    z = rec["ground_m"]
    if not np.isfinite(z):
        raise ValueError("Unknown origin")
    h = site["focal_m"]
    levels = sorted(set([v for v in LEVELS if v > z] + ([h] if h and h > z else [])))
    focal_index = levels.index(h) + 1 if h in levels else None
    if not levels or levels != rec["levels"] or focal_index != rec["focal_index"]:
        raise ValueError("Invalid threshold")
    a = np.frombuffer(gzip.decompress(content), dtype=np.uint8)
    if (
        len(a) != RAYS * STEPS
        or rec["n"] != len(a)
        or np.any((a > len(levels)) & (a < 254))
    ):
        raise ValueError("Invalid grid")
    if (a == 255).sum() != rec["missing"]:
        raise ValueError("Missing values")
    if rec["missing"]:
        raise ValueError("Do not publish incomplete geometry")
    counts = np.bincount(a, minlength=255)
    return dict(
        ground_m=z,
        levels=levels,
        focal_index=focal_index,
        water=int(a.size - counts[0]),
        threshold_counts=counts[1 : len(levels) + 1].tolist(),
        unlit_at_max=int(counts[254]),
        evaluations=int(len(a) * len(levels)),
        ms=rec["ms"],
        sha256=hashlib.sha256(content).hexdigest(),
    )


def pack():
    from .optics.dem import NOTICE

    rows = json.loads((ROOT / "requests.json").read_bytes())
    source = gap()[["light_id", "station_id", "lat", "lon", "focal_m"]].assign(
        relief=True
    )
    if source.astype(object).where(source.notna(), None).to_dict("records") != rows:
        raise ValueError("Stale plan")
    targets = {r["light_id"]: r for r in rows}
    old = {}
    for layer in ("world", "potential", "hydro"):
        files = json.loads((OUT / layer / "dem_manifest.json").read_bytes())
        old.update(files)
    tiles = {}
    results = {}
    for d in sorted(ROOT.glob("relief-*/input.json")):
        request = json.loads(d.read_bytes())
        i = 0
        for receipt in sorted(d.parent.glob("batch-*.json")):
            b = json.loads(receipt.read_bytes())
            for k, v in b["files"].items():
                if tiles.setdefault(k, v) != v or (k in old and old[k] != v):
                    raise ValueError("Input tile conflict")
            for rec in b["rows"]:
                key = rec["light_id"]
                if request[i] != targets[key] or (
                    key in results and "error" not in results[key][1]
                ):
                    raise ValueError("Untraceable outputs")
                results[key] = (receipt, rec)
                i += 1
    if results.keys() != targets.keys():
        raise ValueError("Pending terrain requests")
    index = []
    tmp = ROOT / "thresholds.part"
    with tmp.open("wb") as out:
        for key, src in targets.items():
            receipt, r = results[key]
            row = dict(**src, job=receipt.parent.name, batch=receipt.name)
            if "error" in r:
                if not r["error"].startswith(
                    (
                        "GLO-30 missing on land:",
                        "missing elevation",
                        "terrain above all tested levels",
                    )
                ):
                    raise ValueError(r["error"])
                row.update(status="unavailable", error=r["error"])
            else:
                data = (receipt.parent / r["file"]).read_bytes()
                row.update(validate(src, r, data), offset=out.tell(), size=len(data))
                row.update(
                    status="reported_focal_geometry"
                    if row["focal_index"]
                    else "height_scenarios_only"
                )
                out.write(data)
            index.append(row)
    tmp.replace(ROOT / "thresholds.bin")
    x = pd.DataFrame(index).drop(columns="relief")
    for k in ["focal_index", "offset", "size", "evaluations", "water", "unlit_at_max"]:
        x[k] = x[k].astype("Int64")
    x.to_parquet(ROOT / "lookup.parquet", index=False, compression="zstd")
    write(ROOT / "dem_manifest.json", tiles)
    report = dict(
        requests=len(rows),
        counts=x.status.value_counts().to_dict(),
        files=len(tiles),
        water_cells=int(x.water.sum()),
        cells_evaluated=int(x.evaluations.sum()),
        tiles_in_prior=len(set(tiles) & set(old)),
        with_focal=int(x.focal_m.count()),
        no_water=int((x.water == 0).sum()),
        notice=NOTICE,
        shape=[720, 926],
        eye_m=5,
        k=0.13,
        step_m=30,
        sha256={
            f: sha(ROOT / f)
            for f in ("thresholds.bin", "lookup.parquet", "dem_manifest.json")
        },
    )
    write(ROOT / "report.json", report)
    print(report)


if __name__ == "__main__":
    pack()
