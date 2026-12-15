"""Independent GDAL readback of the actual PMTiles layer, checking IDs against GeoParquet."""

import json
from pathlib import Path
import geopandas as gpd
import pandas as pd
from .release import DEST, LAYERS
from .sources import OUT, sha, write


def verify(root=DEST):
    checked = {}
    for layer in LAYERS:
        f = root / layer
        frame = pd.read_parquet(f / "footprints.parquet")
        receipt = json.loads((f / "tiles/manifest.json").read_bytes())
        for name, info in sorted(receipt["archives"].items()):
            path = f / "tiles" / name
            if sha(path) != info["sha256"]:
                raise ValueError(path)
            kind, vis = Path(name).stem.rsplit("-", 1)
            expected = set(
                frame.loc[
                    frame.kind.eq(kind) & frame.visibility_nm.eq(int(vis)), "fid_opt"
                ]
            )
            result = {}
            for z in (8, 9, 10):
                t = gpd.read_file(
                    path,
                    layer="optics",
                    zoom_level=z,
                    columns=["fid_opt"],
                    read_geometry=False,
                )
                actual = set(t.fid_opt)
                if actual - expected or not actual or z == 10 and actual != expected:
                    raise ValueError((name, z, len(actual), len(expected)))
                result[z] = dict(
                    rows=len(t), ids=len(actual), missing=len(expected - actual)
                )
            checked[str(path.relative_to(root))] = dict(
                sha256=info["sha256"], zooms=result
            )
            print(layer, name, [v["missing"] for v in result.values()], flush=True)
    folder = root / "separate/flan"
    expected = set(
        pd.read_parquet(folder / "views.parquet", columns=["fid_opt"]).fid_opt
    )
    path = folder / "views.pmtiles"
    zooms = {}
    for z in (8, 9, 10):
        t = gpd.read_file(path, layer="optics", zoom_level=z)
        actual = set(t.fid_opt)
        if (
            actual - expected
            or not actual
            or not t.is_valid.all()
            or t.is_empty.any()
            or z == 10
            and actual != expected
        ):
            raise ValueError(("F-LAN", z, len(actual), len(expected)))
        zooms[z] = dict(rows=len(t), ids=len(actual), missing=len(expected - actual))
    checked[str(path.relative_to(root))] = dict(sha256=sha(path), zooms=zooms)
    write(OUT / "vector_audit.json", checked)


if __name__ == "__main__":
    verify()
