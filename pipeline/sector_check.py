"""World comparison against explicit Admiralty references, isolated in the ODbL directory."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import pandas as pd

from .sources import OUT, sha, write
from .optics.validate_osm import compare


def run():
    folder = OUT / "world"
    snapshots = pd.read_parquet(
        OUT / "global/lights.parquet", columns=["light_id", "lat", "lon", "admiralty"]
    )
    opt = pd.read_parquet(folder / "optics.parquet")
    used = opt[opt.samples.notna() & opt.sectors.str.contains("published", na=False)]
    pairs = used[["light_id"]].merge(snapshots, on="light_id", validate="1:1")
    good = pairs.admiralty.fillna("").str.strip().ne("")
    radial = {
        r["light_id"]: str((f.parent / r["file"]).resolve())
        for f in folder.glob("radial-*/batch-*.json")
        for r in json.loads(f.read_bytes())["rows"]
        if "file" in r
    }
    with TemporaryDirectory(dir=OUT) as d:
        path = Path(d)
        pairs[good].to_parquet(path / "lights.parquet", index=False)
        keys = pairs[good][["light_id"]].copy()
        keys["radial"] = keys.light_id.map(radial)
        keys["published"] = True
        keys.to_parquet(path / "metrics.parquet", index=False)
        (path / "SHA256SUMS").write_text(
            sha(folder / "optics.parquet")
            + "  world/optics.parquet\n"
            + sha(OUT / "global/lights.parquet")
            + "  global/lights.parquet\n"
        )
        compare(path, OUT / "odbl/seamarks.parquet", path / "results")
        result = path / "results/agreements.parquet"
        report = json.loads((path / "results/report.json").read_text())
        report["matched_request_sha256"] = report.pop("pilot_sha256")
        report["all_published"] = len(used)
        report["missing_admiralty"] = int((~good).sum())
        q = pd.read_parquet(result)
        report["by_source"] = {
            str(k): dict(n=len(g), mean=g.agreement.mean(), rotation=g.rotated.mean())
            for k, g in q.groupby("source_mentions_nga")
        }
        if len(q) + sum(report["exclusions"].values()) != good.sum():
            raise ValueError("Incomplete comparison")
        result.replace(OUT / "odbl/sector_agreement.parquet")
        write(OUT / "odbl/sector_agreement.json", report)


if __name__ == "__main__":
    run()
