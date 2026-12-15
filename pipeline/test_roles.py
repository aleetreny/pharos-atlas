import json
import unittest

import numpy as np
import pandas as pd
from scipy.special import expit

from pipeline import roles
from pipeline.sources import OUT, sha
from pipeline.transfer import DEST


def points(metres, types=None, sources=None):
    # Offsets along the equator.
    n = len(metres)
    return pd.DataFrame(
        dict(
            lat=np.zeros(n),
            lon=np.rad2deg(np.array(metres) / 6371000),
            station_type=types or ["lighthouse"] * n,
            source_id=range(n),
            source=sources or ["a"] * n,
            name=["Point"] * n,
        )
    )


class RoleTests(unittest.TestCase):
    def test_unknown_closer(self):
        a = points([0, 900])
        r = points([2, 60], ["unknown", "buoy"])
        panel, stats = roles.paired(roles.distances(a, r), 75)
        self.assertEqual(stats["forward"], 1)
        self.assertEqual(stats["reverse"], 0)
        self.assertTrue(panel.empty)

    def test_margins(self):
        a = points([0, 90, 900])
        r = points([1, 905, 911], ["lighthouse", "buoy", "unknown"])
        panel, stats = roles.paired(roles.distances(a, r), 75)
        self.assertEqual(
            stats, dict(forward=1, reverse=1, separated=0, single_source=0)
        )
        self.assertTrue(panel.empty)

    def test_unambiguous_across_providers(self):
        a = points([0, 900, 1800])
        r = points(
            [1, -1, 921, 1860],
            ["lighthouse", "lighthouse", "buoy", "lighthouse"],
            ["a", "b", "b", "a"],
        )
        r.index = range(10, 14)
        v = roles.distances(a, r)
        t, s = roles.paired(v, 75)
        self.assertEqual(s["separated"], 4)
        self.assertEqual(t.index.tolist(), [1, 2])
        self.assertEqual(t.positive.tolist(), [False, True])
        self.assertEqual(roles.paired(v, 25)[0].index.tolist(), [1])

    def test_purge(self):
        d = points([0, 1300, 2600, 3900, 5200, 6500])
        d["qid"] = ["A", None, None, "A", None, None]
        d.loc[0, "lon"] = 179.999
        d.loc[4, "lon"] = -179.999
        t = pd.DataFrame(
            {"country": ["GB", "GB", "FR", "FR", "FR", "IE"], "source": list("abaabb")}
        )
        t.loc[3, "source"] = "b"
        self.assertEqual(roles.purge(t, t.loc[[0]], d).index.tolist(), [5])

    def test_function_not_structure(self):
        r = points([1], sources=["kr_mof_busan"])
        r["name_local"] = "방파제"
        t, _ = roles.paired(roles.distances(points([0]), r), 75)
        self.assertTrue(t.positive.iloc[0])
        self.assertFalse(t.functional.iloc[0])
        self.assertTrue(np.isinf(t.reverse_gap_m.iloc[0]))

    def test_indeterminate_f1(self):
        v = points([0])
        for c in ["admitted", "positive", "role", "anonymous", "proposed"]:
            v[c] = False
        self.assertIsNone(roles.scores(v, bootstrap=True)["role"]["f1"])
        self.assertEqual(roles.scores(v.iloc[:0]), {"n": 0})

    def test_exported_scores_on_real_inputs(self):
        d = pd.read_parquet(OUT / "classified.parquet")
        st = pd.read_parquet(OUT / "hybrid/structures.parquet")
        x = roles.design(d, st)
        report = json.loads((DEST / "roles.json").read_bytes())
        p = pd.read_parquet(DEST / "roles.parquet")
        self.assertEqual(sha(DEST / "roles.parquet"), report["scores_sha256"])
        self.assertFalse(
            set(roles.QID_FEATURES) & report["models"]["anonymous"]["weights"].keys()
        )
        for name, model in report["models"].items():
            w = pd.Series(model["weights"])
            scores = expit(x[w.index].to_numpy() @ w.to_numpy() + model["intercept"])
            np.testing.assert_allclose(scores, p[name + "_full"], rtol=1e-9)
            mask = ~p.held_out_provider
            np.testing.assert_allclose(
                scores[mask], p.loc[mask, name + "_score"], rtol=1e-9
            )
        self.assertTrue(roles.proposed(d, st, p.admitted).eq(p.proposed).all())

    def test_transfer_licences(self):
        public = pd.read_parquet(DEST / "pairs_public.parquet")
        baseline = pd.read_parquet(DEST / "pairs.parquet")
        self.assertTrue(set(baseline.source) >= roles.EXTERNAL)
        self.assertFalse(set(public.source) & roles.EXTERNAL)
        self.assertEqual(len(public), sum(~baseline.source.isin(roles.EXTERNAL)))

    def test_osm_only_in_separate_report(self):
        osm = json.loads((OUT / "odbl/roles.json").read_bytes())
        primary = json.loads((DEST / "roles.json").read_bytes())
        self.assertFalse(any("odbl" in k for k in primary["inputs"]))
        self.assertEqual(
            osm["inputs"][str(DEST / "roles.parquet")], primary["scores_sha256"]
        )
        self.assertLessEqual(
            osm["without_overlap"]["n"] + osm["repeated_ids"], osm["all_rows"]["n"]
        )

    def test_all_reference_rows_in_coverage(self):
        report = json.loads((DEST / "holdout.json").read_bytes())
        h = pd.read_parquet(OUT / "holdout_aids/aids.parquet")
        support = report["spatial_support"]
        self.assertEqual(support["interpretation"], "proximity_only")
        for name, g in (("by_type", h), ("maritime_by_type", h[h.is_maritime_aton])):
            self.assertEqual(
                {k: v["records"] for k, v in support[name].items()},
                g.station_type.value_counts().to_dict(),
            )
            for row in support[name].values():
                self.assertLessEqual(row["paired"], row["raw_within_m"]["75"])
                for attr in ("raw_within_m", "map_within_m"):
                    counts = [row[attr][str(r)] for r in [25, 75, 150, 1000]]
                    self.assertEqual(sorted(counts), counts)
                    self.assertLessEqual(counts[-1], row["records"])
        self.assertEqual(sum(v["paired"] for v in support["by_type"].values()), 242)
