"""Convert immutable streamed GPU responses to validated, indexed footprint shards."""

import argparse, json, os, tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from .world import ROOT
from .sources import write, sha
from .optics.__main__ import area_km2
from .optics.dem import NOTICE
from .optics.engine import GEOD, SHADOW, VISIBLE, MISSING
from .optics.geometry import vectorize, write_vectors, valid_multi, polygon_parts
import shapely as sh
from .optics.photometry import NM, VISIBILITIES

VECTORS = ROOT / "vectors"


def decode(item, path):
    key = item["light_id"]
    with np.load(path, allow_pickle=False) as b:
        if str(b["light_id"]) != key:
            raise ValueError("Shuffled input grid")
        raw, edges, colour, step, x, y = (
            b[c] for c in ("state", "edges", "colours", "step_m", "lon", "lat")
        )
    if (
        raw.size != item["n"]
        or len(edges) != raw.shape[0] + 1
        or np.any(np.diff(edges) <= 0)
        or not np.isclose(edges[-1] - edges[0], 360)
        or (raw == MISSING).any()
        or (raw > 4).any()
        or (raw == VISIBLE).sum() != item["visible"]
        or not np.isclose(step, 30)
    ):
        raise ValueError("Grid missing or corrupt")
    distance = (np.arange(raw.shape[1]) + 0.5) * step
    masks = [("shadow", "", 0, raw == SHADOW)]
    potential = item.get("potential", False)
    if potential:
        masks.append(("line_of_sight", "?", 0, raw == VISIBLE))
    for c, spec in item["photometry"].items():
        base = (raw == VISIBLE) & (colour == c)[:, None]
        prev = np.inf
        for v in VISIBILITIES:
            limit = spec["luminous_nm"][str(v)] * NM
            if not 0 < limit <= prev:
                raise ArithmeticError("Range inversion")
            masks.append(
                (
                    "potential" if potential else "visible",
                    c,
                    v,
                    base & (distance <= limit),
                )
            )
            prev = limit
    rows = []
    for kind, c, v, mask in masks:
        if not mask.any():
            continue
        geom = vectorize(mask, edges, float(step), float(x), float(y))
        actual = GEOD.geometry_area_perimeter(geom)[0] / 1e6
        expected = area_km2(mask, edges, float(step))
        if actual <= 0 or abs(actual / expected - 1) > 0.002:
            # At a cut through the origin a polar polygon can have a pinched ring.
            # Reproject independent wedges before dissolving common boundaries.
            wedges = [
                vectorize(
                    mask[i : i + 24], edges[i : i + 25], float(step), float(x), float(y)
                )
                for i in range(0, len(mask), 24)
                if mask[i : i + 24].any()
            ]
            geom = sh.orient_polygons(
                valid_multi(list(polygon_parts(sh.union_all(wedges))))
            )
            actual = GEOD.geometry_area_perimeter(geom)[0] / 1e6
            if actual <= 0 or abs(actual / expected - 1) > 0.002:
                raise ArithmeticError(f"Area mismatch {actual}/{expected}")
        rows.append(
            dict(
                fid_opt=f"{key}/{kind}/{v}/{c}",
                light_id=key,
                kind=kind,
                colour=c,
                visibility_nm=v,
                geodesic_km2=actual,
                cell_km2=expected,
                geometry=geom,
            )
        )
    return rows


def vetoes(batch):
    from .optics.photometry import sectors

    if not batch.parent.name.startswith("radial-"):
        return []
    originals = {
        r["light_id"]: r for r in json.loads((batch.parent / "input.json").read_bytes())
    }
    veto = []
    for item in json.loads(batch.read_bytes())["rows"]:
        if "error" in item:
            continue
        r = originals[item["light_id"]]
        try:
            sectors(r["remarks"] or "", r["characteristic"])
        except ValueError:
            veto.append(item["light_id"])
    return sorted(veto)


def export(batch):
    dest = batch.parent.parent / "vectors" / batch.parent.name / batch.stem
    veto = vetoes(batch)
    if (dest / "manifest.json").exists():
        info = json.loads((dest / "manifest.json").read_bytes())
        if info["batch_sha256"] != sha(batch):
            raise ValueError("Stale output")
        if info.get("directional_vetoes", []) == veto:
            return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        folder = Path(tmp)
        os.environ["CPL_TMPDIR"] = str(folder.resolve())
        features = []
        ids = {}
        for item in json.loads(batch.read_bytes())["rows"]:
            if "error" in item:
                continue
            grid = batch.parent / item["file"]
            diag = {"sha256": sha(grid)}
            try:
                if item["light_id"] in veto:
                    item = dict(item, photometry={})
                    diag["terrain_only"] = True
                rows = decode(item, grid)
                diag["features"] = len(rows)
                diag["visible"] = any(
                    r["kind"] in ("visible", "line_of_sight") for r in rows
                )
                features.extend(rows)
            except (ValueError, ArithmeticError) as exc:
                diag["error"] = str(exc)
            ids[item["light_id"]] = diag
        try:
            for extent, grid in (
                (16384, 0),
                (32768, 0),
                (65536, 0),
                (32768, 4.77731426782),
                (65536, 9.55462853565),
                (65536, 19.1092570713),
            ):
                try:
                    report = (
                        write_vectors(
                            features, folder, extent=extent, display_grid_m=grid
                        )
                        if features
                        else {"features": 0}
                    )
                    break
                except ValueError as err:
                    if "PMTiles" not in str(err) or grid > 15:
                        raise
                    for name in ("views.fgb", "views.parquet", "views.pmtiles"):
                        (folder / name).unlink(missing_ok=True)
        except Exception as exc:
            return (str(batch), type(exc).__name__, str(exc)[:220])
        (folder / "NOTICE.txt").write_text(
            "Experimental. Not for navigation.\n"
            + (
                "© OpenStreetMap contributors. ODbL-1.0. https://www.openstreetmap.org/copyright\n"
                if batch.parent.name.startswith("odbl-")
                else ""
            )
            + (
                "SHOM Balisage 2026, Licence Ouverte 2.0. Väylävirasto 2026, CC BY 4.0. Derived data.\n"
                if batch.parent.name.startswith("hydro-")
                else ""
            )
            + NOTICE
            + "\nhttps://doi.org/10.5270/ESA-c5d3d65\n"
        )
        write(
            folder / "manifest.json",
            dict(
                batch_sha256=sha(batch),
                directional_vetoes=veto,
                ids=ids,
                report=report,
                sha256={p.name: sha(p) for p in folder.iterdir() if p.is_file()},
            ),
        )
        if dest.exists():
            # Never rewrite a hardlink belonging to the prior bundle.
            archived = dest.parent / (".previous-" + dest.name)
            dest.rename(archived)
            try:
                folder.rename(dest)
            except BaseException:
                archived.rename(dest)
                raise
            import shutil

            shutil.rmtree(archived)
        else:
            folder.rename(dest)
    return (str(batch), report["features"], sum("error" in d for d in ids.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument(
        "--follow",
        help="Consume completed batches from this streaming job through its final receipt",
    )
    parser.add_argument("--additional", action="store_true")
    parser.add_argument("--hydro", action="store_true")
    parser.add_argument("--odbl", action="store_true")
    parser.add_argument("--potential", action="store_true")
    args = parser.parse_args()
    root = ROOT.with_name("potential") if args.potential else ROOT
    if sum((args.odbl, args.potential, args.hydro, args.additional)) > 1:
        raise ValueError("Incompatible layers")
    if args.additional:
        from .components import ROOT as root
    if args.hydro:
        from .hydro import ROOT as root
    if args.odbl:
        from .odbl_optics import ROOT as root
    import time

    seen = set()
    with ProcessPoolExecutor(args.workers) as pool:
        while True:
            jobs = json.loads(Path("pipeline/MODAL_BUDGET_LEDGER.json").read_bytes())[
                "jobs"
            ]
            active = any(
                r["job"] == args.follow and r["status"] == "reserved" for r in jobs
            )
            files = sorted(set(root.glob("*/batch-*.json")) - seen)
            for r in pool.map(export, files):
                if r:
                    print(r, flush=True)
            seen.update(files)
            if not active:
                break
            if not files:
                time.sleep(8)
