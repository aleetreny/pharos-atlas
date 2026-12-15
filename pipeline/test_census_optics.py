"""Falsification checks for reported optical ranges and SHOM loss joins."""

import json
import unittest

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely as sh

from pipeline.census_losses import (
    classify,
    line_class,
    probes,
    sensitivity,
    simultaneous,
    temporal,
    validate_inventory,
)
from pipeline.census_optics import RADIUS, STEPS, YEARS, observations
from pipeline.optics.engine import GEOD
from pipeline.release import DEST
from pipeline.sources import sha


class Design(unittest.TestCase):
    def test_other_light_must_have_distinct_position(self):
        obs = pd.DataFrame(
            {
                "year": 1863,
                "census_id": ["a", "b", "c"],
                "lon": [1.0, 1.0, 1.0],
                "lat": [48, 48, 48],
            }
        )
        pairs = pd.DataFrame(
            {
                "reference_id": "wreck",
                "loss_year": 1863,
                "census_id": obs.census_id,
                "diagnostic": [
                    "census_year_shadow",
                    "census_year_shadow",
                    "census_year_open",
                ],
            }
        )
        row = simultaneous(pairs, obs).iloc[0]
        self.assertEqual((row.nearby_points, row.shadow_with_other_open), (1, 0))
        obs.loc[2, "lon"] = 1.01
        row = simultaneous(pairs, obs).iloc[0]
        self.assertEqual((row.nearby_points, row.shadow_with_other_open), (2, 1))
        self.assertFalse(row.treatment_eligible)

    def test_direct_horizon_and_obstruction(self):
        d = np.array([100, 200, 300])
        for z, expected in [
            ([0, 0, 0], "open"),
            ([9, 0, 0], "shadow"),
            ([0, 0, 1], "land"),
            ([np.nan, 0, 0], "missing"),
        ]:
            self.assertEqual(line_class(np.array(z), d, 8, 5, 0.13), expected)
        self.assertEqual(line_class(np.zeros(3), d * 100, 8, 5, 0.13), "horizon")

    def test_population_and_plans(self):
        obs = observations()
        self.assertEqual(set(obs.year), set(YEARS))
        self.assertTrue(obs.groupby("census_id").size().eq(4).all())
        self.assertEqual(
            obs.status.value_counts().to_dict(),
            {"candidate": 771, "unobserved": 317, "floating": 11, "missing_physics": 1},
        )
        self.assertEqual(obs.census_id.nunique(), 275)
        self.assertFalse(obs.year.eq(1825).any())
        self.assertTrue(obs[obs.status.eq("candidate")].lamp_m.gt(0).all())
        self.assertTrue(obs[obs.status.eq("candidate")].night_km.gt(0).all())

    def test_radial_index_crosses_north_and_preserves_water_class(self):
        grid = np.ones((720, STEPS), dtype=np.uint8)
        grid[719, 0] = 2
        grid[1, 1] = 3
        grid[0, 2] = 0
        az = np.array([-0.1, 0, 360, 0.51, 0, 0, 0, 0, 0])
        distance = np.array([10, 29.9, 29.9, 30, 75, 90, 0, RADIUS, RADIUS + 1])
        self.assertEqual(
            classify(grid, az, distance, 100).tolist(),
            [
                "shadow",
                "open",
                "open",
                "horizon",
                "land",
                "outside_range",
                "at_origin",
                "outside_range",
                "beyond_disk",
            ],
        )

    def test_uncertainty_circle(self):
        x, y = probes(-4.0, 48.0, 1100)
        a, _, dist = GEOD.inv(np.full(9, -4.0), np.full(9, 48.0), x, y)
        np.testing.assert_allclose(dist, [0] + [1100] * 8, atol=0.00001)
        np.testing.assert_allclose(
            (a[1:] + 360) % 360, np.arange(0, 360, 45), atol=0.00001
        )
        with self.assertRaises(ValueError):
            probes(0, 0, np.nan)

    def test_do_not_extrapolate_or_carry_an_unseen_lamp(self):
        d = pd.DataFrame(
            {
                "reference_id": "x",
                "census_id": "k",
                "year": YEARS,
                "loss_year": 1845,
                "status": "computed",
                "centre": "shadow",
                "stable": True,
                "bearing_stable": True,
            }
        )

        def label():
            return temporal(d).diagnostic.iloc[0]

        self.assertEqual(label(), "bracket_shadow")
        d.loc[1, "centre"] = "open"
        self.assertEqual(label(), "changed_geometry")
        d.loc[1, "stable"] = False
        self.assertEqual(label(), "unstable_position")
        d.loc[1, "status"] = "unobserved"
        self.assertEqual(label(), "incomplete")
        d["loss_year"] = 1872
        self.assertEqual(label(), "census_year_shadow")
        d["loss_year"] = 1873
        self.assertEqual(label(), "outside_period")
        with self.assertRaises(ValueError):
            temporal(d.iloc[1:])
        d.loc[3, "year"] = 1873
        with self.assertRaises(ValueError):
            temporal(d)


class Delivery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = DEST / "separate/flan"
        cls.obs = pd.read_parquet(cls.folder / "observations.parquet")

    def test_stale_inputs_and_crosswired_profiles_rejected(self):
        meta = json.loads((self.folder / "sources.json").read_bytes())
        validate_inventory(self.obs, meta)
        with self.assertRaises(ValueError):
            validate_inventory(self.obs, dict(meta, codebook_sha256="stale"))
        bad = self.obs.copy()
        bad.loc[bad.status.eq("computed"), "grid_id"] = "fc-other"
        with self.assertRaises(ValueError):
            validate_inventory(bad, meta)

    def test_focal_height_and_range_are_year_specific(self):
        df = self.obs.set_index(["census_id", "year"], verify_integrity=True)
        self.assertEqual(len(df), 1100)
        self.assertFalse(df.historical_exposure_verified.any())
        a, b = [df.loc["1863_158", y] for y in (1846, 1863)]
        self.assertEqual((a.lamp_m, b.lamp_m), (3, 12))
        self.assertEqual((a.night_km, b.night_km), (11.112, 18.52))
        self.assertNotEqual(a.grid_id, b.grid_id)
        self.assertEqual(
            df.at[("1863_39", 1846), "grid_id"], df.at[("1863_40", 1846), "grid_id"]
        )
        valid = df[df.status.eq("computed")]
        self.assertTrue(valid.source_dsm_m.lt(valid.lamp_m).all())
        self.assertTrue(valid.radial_sha256.str.fullmatch(r"[a-f0-9]{64}").all())
        self.assertTrue(
            (valid.open_km2 + valid.shadow_km2)
            .le(np.pi * (RADIUS / 1000) ** 2 + 0.00001)
            .all()
        )
        self.assertTrue(df[~df.status.eq("computed")].open_km2.isna().all())

    def test_topology_and_repeat_keys(self):
        a, b = [
            gpd.read_file(self.folder / "views.fgb"),
            gpd.read_parquet(self.folder / "views.parquet"),
        ]
        a, b = [
            t.set_index("fid_opt", verify_integrity=True).sort_index() for t in (a, b)
        ]
        self.assertTrue(a.index.equals(b.index))
        self.assertTrue(sh.equals_exact(a.geometry.array, b.geometry.array, 0).all())
        self.assertTrue(b.geometry.is_valid.all())
        self.assertTrue(b.geodesic_km2.div(b.cell_km2).sub(1).abs().le(0.002).all())
        valid = (
            self.obs[self.obs.status.eq("computed")]
            .drop_duplicates("grid_id")
            .set_index("grid_id")
        )
        for k in ("open", "shadow"):
            rows = b[b.kind.eq(k)].set_index("light_id")
            self.assertEqual(set(rows.index), set(valid.index[valid[k + "_km2"].gt(0)]))
            np.testing.assert_allclose(rows.cell_km2, valid.loc[rows.index, k + "_km2"])

    def test_shom_sensitivity_isolation_and_replay(self):
        folder = DEST / "separate/shom"
        info = json.loads((folder / "census_report.json").read_text())
        self.assertEqual(
            info["roster_sha256"], sha(self.folder / "observations.parquet")
        )
        self.assertEqual(info["source_sha256"], sha(folder / "losses.parquet"))
        self.assertFalse(info["observed_historical_exposure"])
        self.assertIsNone(info["estimate"])
        self.assertNotIn("reference_id", self.obs.columns)
        data = sensitivity(self.obs, pd.read_parquet(folder / "losses.parquet"))
        pd.testing.assert_frame_equal(
            data, pd.read_parquet(folder / "census_probes.parquet")
        )
        pd.testing.assert_frame_equal(
            temporal(data), pd.read_parquet(folder / "census_brackets.parquet")
        )
        other = simultaneous(temporal(data), self.obs)
        pd.testing.assert_frame_equal(
            other, pd.read_parquet(folder / "census_overlap.parquet")
        )
        self.assertTrue(other.reference_id.is_unique)
        self.assertTrue(other.shadow_points.ge(other.shadow_with_other_open).all())
        self.assertTrue(
            other.loc[other.shadow_with_other_open.gt(0), "open_points"].gt(0).all()
        )
        self.assertEqual(
            int(other.shadow_with_other_open.gt(0).sum()), info["losses_with_both"]
        )
        self.assertFalse(other.treatment_eligible.any())
        self.assertTrue(
            data.loc[data.bearing_stable, "centre"]
            .eq(data.loc[data.bearing_stable, "direct"])
            .all()
        )
        self.assertFalse(data.treatment_eligible.any())
        self.assertTrue(data.license.eq("CC-BY-SA-4.0").all())
        self.assertTrue(data.agree.le(data.probes).all())
        self.assertTrue(data.stable.eq(data.agree.eq(9)).all())
        self.assertTrue(data.probes.eq(9).eq(data.status.eq("computed")).all())
        self.assertTrue(data.reference_id.nunique() <= 77)
