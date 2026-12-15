"""Read frozen predictions to audit overlap with OSM. All outputs are ODbL-side only."""

import json
from pathlib import Path

import pandas as pd
from scipy.spatial import cKDTree

from .chronology import coords
from .roles import PURGE, scores
from .sources import OUT, sha, write
from .transfer import DEST


def build():
    validation = OUT / "odbl/osm_validation.parquet"
    frozen = DEST / "roles.parquet"
    classified = OUT / "classified.parquet"
    receipt = json.loads((DEST / "roles.json").read_bytes())
    if (
        sha(frozen) != receipt["scores_sha256"]
        or sha(classified) != receipt["inputs"][str(classified)]
    ):
        raise ValueError("Rebuild the provider audit first")
    source = pd.read_parquet(validation)
    predictions = pd.read_parquet(frozen).merge(
        pd.read_parquet(classified, columns=["id", "qid", "lat", "lon"]),
        validate="one_to_one",
        on="id",
    )
    panel = source[["id", "label"]].merge(predictions, on="id", validate="one_to_one")
    if len(panel) != len(source) or not panel.label.isin([0, 1]).all():
        raise ValueError("Partial OSM comparison")
    panel["positive"] = panel.label.eq(1)
    seen = predictions[predictions.held_out_provider]
    independent = panel[
        (cKDTree(coords(seen)).query(coords(panel))[0] > PURGE)
        & ~panel.qid.isin(seen.qid.dropna())
    ]
    record = dict(
        gate="diagnostic_only",
        inputs={
            str(p): sha(p)
            for p in [Path("pipeline/role_osm.py"), validation, classified, frozen]
        },
        all_rows=scores(panel, bootstrap=True),
        no_qid=scores(panel[panel.qid.isna()]),
        repeated_ids=int(panel.held_out_provider.sum()),
        without_overlap=scores(independent, bootstrap=True),
        without_overlap_no_qid=scores(independent[independent.qid.isna()]),
    )
    write(OUT / "odbl/roles.json", record)
    for name, values in record.items():
        if isinstance(values, dict) and "n" in values:
            print(
                name,
                values["n"],
                [
                    round(values[k]["f1"], 4)
                    for k in ("admitted", "role", "anonymous", "proposed")
                ],
            )


if __name__ == "__main__":
    build()
