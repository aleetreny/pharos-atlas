"""Ephemeral fixtures to exercise data gates. Never write simulated history into outputs."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

from .historical import KEY, COMMON, EXTRA, HISTORY, assemble, digest
from .models import estimate
from .simulate import generate


class HistoricalInput(unittest.TestCase):
    def test_bundle(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            source = path / "fixture"
            source.write_text("synthetic integration test only")
            p = generate("ddd", 81, blocks=3)
            cells = p.drop_duplicates("cell").drop(
                columns=["year", "t", "state", "exposure", "y", "covered"]
            )
            risk = p[KEY + ["exposure", "covered"]].copy()
            events = p.loc[p.index.repeat(p.y.astype(int)), KEY].reset_index(drop=True)
            events["event_id"] = events.index
            checks = pd.DataFrame(
                [
                    dict(block=b, check=x, reviewer="fixture", passed=True)
                    for b in cells.block.unique()
                    for x in COMMON | EXTRA["ddd"]
                ]
            )
            frames = dict(events=events, cells=cells, exposure=risk, review=checks)

            def freeze(**changes):
                tables = {}
                for key, df in (frames | changes).items():
                    f = path / (key + ".parquet")
                    df.assign(
                        evidence_sha256=digest(source), locator="fixture"
                    ).to_parquet(f, index=False)
                    tables[key] = digest(f)
                (path / "audit.json").write_text(
                    json.dumps(
                        dict(
                            tables=tables,
                            sources={source.name: digest(source)},
                            design="ddd",
                            origin=HISTORY,
                        )
                    )
                )
                return assemble(path, "ddd")

            a = freeze()
            self.assertAlmostEqual(
                estimate(a, "ddd")[0].beta[0], estimate(p, "ddd")[0].beta[0], places=8
            )
            with self.assertRaises(PermissionError):
                estimate(a.assign(y=1), "ddd")
            with self.assertRaises(ValueError):
                estimate(a, "ddd", traffic=False)
            for case in [
                dict(events=events.assign(event_id=1)),
                dict(exposure=risk.assign(exposure=0)),
                dict(review=checks.iloc[1:]),
                dict(exposure=risk.iloc[1:]),
                dict(exposure=risk.assign(covered=False)),
            ]:
                with self.assertRaises(ValueError):
                    freeze(**case)
            source.write_text("changed evidence")
            with self.assertRaises(ValueError):
                assemble(path, "ddd")
