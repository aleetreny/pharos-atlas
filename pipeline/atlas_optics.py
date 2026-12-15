"""Join one immutable CUDA receipt per requested light, photometry, and vector index."""

import argparse, json
from collections import Counter
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from .sources import OUT, write, sha
from .world import ROOT
from .optics.photometry import sectors, luminous_nm


def check_files(info, folder):
    for name, digest in info["sha256"].items():
        if sha(folder / name) != digest:
            raise ValueError(folder / name)
    if info["report"]["features"] == 0:
        if set(info["sha256"]) != {"NOTICE.txt"} or any(
            d.get("features", 0) for d in info["ids"].values()
        ):
            raise ValueError("Incomplete empty receipt")
        return pd.DataFrame(columns=["light_id", "kind"])
    if (
        not {"views.parquet", "views.fgb", "views.pmtiles", "NOTICE.txt"}
        <= info["sha256"].keys()
    ):
        raise ValueError("incomplete shard")
    report = info["report"]
    if report["pmtiles_invalid_fragments"] or report["pmtiles_missing_ids"]:
        raise ValueError("Invalid tiles")
    p = pq.read_table(
        folder / "views.parquet",
        columns=[
            "light_id",
            "kind",
            "visibility_nm",
            "colour",
            "geodesic_km2",
            "cell_km2",
            "fid_opt",
        ],
    ).to_pandas()
    if (
        len(p) != report["features"]
        or p.fid_opt.duplicated().any()
        or not set(p.light_id) <= set(info["ids"])
    ):
        raise ValueError("Feature index mismatch")
    e = (p.geodesic_km2 / p.cell_km2 - 1).abs()
    if not e.le(0.002).all():
        raise ValueError("Projected area mismatch")
    return p


def arcs_for(lights):
    arcs = []
    status = []
    for u in lights.itertuples():
        try:
            a, flags = sectors(
                u.remarks if pd.notna(u.remarks) else "",
                u.characteristic if pd.notna(u.characteristic) else "",
            )
        except ValueError as exc:
            status.append("rejected: " + str(exc))
            continue
        status.append("|".join(flags))
        for k, b in enumerate(a):
            lo, hi = b.bounds()
            arcs.append(
                dict(
                    light_id=u.light_id,
                    ordinal=k,
                    published_from=b.start,
                    published_to=b.end,
                    from_light_deg=lo,
                    to_light_deg=hi,
                    span_deg=(b.end - b.start) % 360 or 360,
                    colour=b.colour,
                    flags="|".join(flags),
                )
            )
    return pd.DataFrame(arcs), status


def build(complete, potential=False, odbl=False, hydro=False, additional=False):
    root = ROOT.with_name("potential") if potential else ROOT
    prefix = "potential" if potential else "radial"
    if additional:
        if potential or odbl or hydro:
            raise ValueError("Incompatible layers")
        from .components import ROOT as root

        prefix = "additional"
    if hydro:
        if potential or odbl:
            raise ValueError("Incompatible layers")
        from .hydro import ROOT as root

        prefix = "hydro"
    if odbl:
        if potential:
            raise ValueError("Incompatible input")
        from .odbl_optics import ROOT as root

        prefix = "odbl"
    base = OUT / "global"
    members = pd.read_parquet(base / "membership.parquet")
    sel = pd.read_parquet(root / "selection.parquet")
    q = json.loads((root / "requests.json").read_bytes())
    request = {i["light_id"]: i for i in q}
    if odbl or hydro or additional:
        eligible = sel[sel.reason.eq("eligible")]
        m = sel.rename(columns={"status": "source_status"}).copy()
        a, _ = arcs_for(eligible)
    elif potential:
        eligible = sel
        m = sel.merge(
            members[["entity_id", "station_id"]],
            on=["entity_id", "station_id"],
            validate="1:1",
        )
        measured = pd.read_parquet(ROOT / "optics.parquet")
        if (
            m.station_id.duplicated().any()
            or len(m) != len(sel)
            or m.station_id.isin(
                measured.loc[measured.samples.notna(), "station_id"]
            ).any()
        ):
            raise ValueError("Potential conflicts with primary station")
        m["reason"] = "eligible"
        m["sectors"] = "unknown"
        a = []
    else:
        eligible = sel[sel.reason.eq("eligible")]
        lights = pd.read_parquet(base / "lights.parquet")
        m = (
            lights[
                [
                    "record_id",
                    "light_id",
                    "entity_id",
                    "range_nm",
                    "lat",
                    "lon",
                    "focal_m",
                ]
            ]
            .merge(members[["entity_id", "station_id"]], on="entity_id", validate="m:1")
            .merge(
                sel[["light_id", "record_id", "reason"]],
                on=["light_id", "record_id"],
                validate="1:1",
            )
        )
        a, m["sectors"] = arcs_for(
            lights.set_index("light_id").loc[m.light_id].reset_index()
        )
        if len(m) != len(lights):
            raise ValueError("Missing optical requests")
    if len(request) != len(q) or set(request) != set(eligible.light_id):
        raise ValueError("Unstable selection")
    for k in m[m.light_id.isin(request)].itertuples():
        for field in ("lat", "lon", "range_nm", "focal_m"):
            val = getattr(k, field)
            published = request[k.light_id][field]
            if pd.isna(val) and published is None:
                continue
            if not np.isclose(val, published, atol=1e-8, rtol=0):
                raise ValueError((k.light_id, field))
    stats = []
    spectra = []
    layers = []
    files = {}
    seen = set()
    shards = 0
    frozen = {}
    for batch in sorted(root.glob(prefix + "-*/batch-*.json")):
        folder = root / "vectors" / batch.parent.name / batch.stem
        if not (folder / "manifest.json").exists():
            if complete:
                raise ValueError(f"Missing vector shard {batch}")
            continue
        raw = json.loads(batch.read_bytes())
        manifest = json.loads((folder / "manifest.json").read_bytes())
        if manifest["batch_sha256"] != sha(batch):
            raise ValueError("Batch changed")
        if batch.parent.name not in frozen:
            records = json.loads((batch.parent / "input.json").read_bytes())
            frozen[batch.parent.name] = {r["light_id"]: r for r in records}
        if set(manifest["ids"]) != {
            r["light_id"] for r in raw["rows"] if "error" not in r
        }:
            raise ValueError("Grid/receipt mismatch")
        index = check_files(manifest, folder)
        kinds = (
            {"potential", "line_of_sight", "shadow"}
            if potential
            else {"visible", "shadow"}
        )
        if not set(index.kind) <= kinds:
            raise ValueError("Incompatible layer")
        ident = str(folder.relative_to(OUT))
        index["shard"] = ident
        if len(index):
            layers.append(index)
        shards += 1
        for file, meta in raw["files"].items():
            if files.setdefault(file, meta) != meta:
                raise ValueError("Inconsistent DEM provenance")
        for item in raw["rows"]:
            key = item["light_id"]
            if key in seen:
                raise ValueError("Repeated light request")
            seen.add(key)
            r = request[key]
            if frozen[batch.parent.name].get(key) != r:
                raise ValueError("Request changed: " + key)
            obs = dict(
                light_id=key,
                job=batch.parent.name,
                shard=None,
                status=item.get("error"),
            )
            stats.append(obs)
            if "error" in item:
                continue
            if item.get("potential", False) != potential:
                raise ValueError("Conflicting provenance")
            report = manifest["ids"][key]
            grid = batch.parent / item["file"]
            if sha(grid) != report["sha256"]:
                raise ValueError("Grid changed")
            if report.get("error") or item["missing"]:
                obs["status"] = report.get("error", "unknown_pixels")
                continue
            with np.load(grid, allow_pickle=False) as raw_np:
                if not np.isclose(r["lat"], raw_np["lat"]) or not np.isclose(
                    r["lon"], raw_np["lon"]
                ):
                    raise ValueError("Position mismatch")
                state = raw_np["state"]
                if (
                    item["n"] != state.size
                    or state.shape[0] < 720
                    or state.shape[1] < 926
                ):
                    raise ValueError("Sampling mismatch")
                counts = np.bincount(state.ravel(), minlength=5)
            if report["features"] != int((index.light_id == key).sum()):
                raise ValueError("Feature mismatch")
            obs.update(
                shard=ident if report["features"] else None,
                status="visible" if report["visible"] else "no_visible_footprint",
                features=report["features"],
                ground_m=item["ground_m"],
                samples=item["n"],
                kernel_ms=item["ms"],
                unobstructed=int(counts[1]),
                shadow=int(counts[2]),
                beyond_horizon=int(counts[3]),
                n_az=state.shape[0],
                radius_m=state.shape[1] * 30,
            )
            if report.get("terrain_only"):
                if report["visible"] or key not in manifest["directional_vetoes"]:
                    raise ValueError("Direction veto not applied")
                obs["status"] = "terrain_only_direction_unknown"
                continue
            for colour, spec in item["photometry"].items():
                l = spec["luminous_nm"]
                spectra.append(
                    dict(
                        light_id=key,
                        colour=colour,
                        method=spec["method"],
                        effective_cd=spec["effective_cd"],
                        nominal_equiv_nm=luminous_nm(spec["effective_cd"], 10),
                        clear_nm=l["20"],
                        haze_nm=l["5"],
                        fog_nm=l["1"],
                    )
                )
    if complete and set(request) != seen:
        raise ValueError(f"Still missing {len(set(request) - seen)} lights")
    if not layers or not stats:
        raise ValueError("No nonempty vector shard yet")
    final = m.merge(pd.DataFrame(stats), on="light_id", how="left", validate="1:1")
    final["status"] = final.status.fillna(final.reason.replace("eligible", "pending"))
    f = pd.concat(layers, ignore_index=True)
    spectral = pd.DataFrame(spectra)
    if (
        f.fid_opt.duplicated().any()
        or spectral.duplicated(["light_id", "colour"]).any()
    ):
        raise ValueError("Duplicate output")
    good = final.samples.notna()
    rep = dict(
        layer=prefix,
        strict=complete,
        candidates=len(final),
        requests=len(q),
        processed=len(seen),
        grids=int(good.sum()),
        stations_with_grids=final.loc[good, "station_id"].nunique(),
        sectors=len(a),
        samples=int(final.samples.sum()),
        shards=shards,
        vector_shards=len(layers),
        features=len(f),
        max_area_relative_error=float((f.geodesic_km2 / f.cell_km2 - 1).abs().max()),
        ground_tiles=sum(k.endswith(".tif") for k in files),
        kernel_ms=final.kernel_ms.quantile([0.5, 0.95, 0.99]).to_dict(),
        status=final.status.value_counts().to_dict(),
        visible_stations=final.loc[final.status.eq("visible"), "station_id"].nunique(),
        scenario_counts=f[f.kind.eq("potential" if potential else "visible")]
        .groupby("visibility_nm")
        .light_id.nunique()
        .to_dict(),
        spectra=len(spectral),
        colour_methods=spectral.method.value_counts().to_dict(),
        sector_flags=final.loc[good, "sectors"].value_counts().to_dict(),
    )
    if potential:
        final["status"] = final.status.replace(
            {"visible": "line_of_sight", "no_visible_footprint": "no_line_of_sight"}
        )
        rep["status"] = final.status.value_counts().to_dict()
        rep["line_of_sight_stations"] = rep.pop("visible_stations")
    for t, name in [
        (a, "sectors"),
        (spectral, "photometry"),
        (f, "footprints"),
        (final, "optics"),
    ]:
        if potential and name == "sectors":
            continue
        t.to_parquet(root / (name + ".parquet"), index=False, compression="zstd")
    write(root / "dem_manifest.json", files)
    write(root / "report.json", rep)
    print({k: v for k, v in rep.items() if k != "status"})
    print(Counter(final.status).most_common(20))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--partial", action="store_true")
    parser.add_argument("--additional", action="store_true")
    parser.add_argument("--hydro", action="store_true")
    parser.add_argument("--odbl", action="store_true")
    parser.add_argument("--potential", action="store_true")
    args = parser.parse_args()
    build(not args.partial, args.potential, args.odbl, args.hydro, args.additional)
