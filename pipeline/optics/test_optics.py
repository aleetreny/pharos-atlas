"""No downloads. Optional GPU test requires PHAROS_TEST_CUDA=1."""

import math
import os
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from .catalog import REQUIRED, select
from .dem import OUT, Terrain, tile_name, width
from .engine import (
    GEOD,
    HORIZON,
    LAND,
    MISSING,
    RADIUS,
    SHADOW,
    VISIBLE,
    geodesics,
    trace,
)
from .geometry import vectorize, write_vectors
from .photometry import (
    NM,
    THRESHOLD,
    angular_grid,
    blondel_rey,
    effective_cd,
    luminous_nm,
    photometry,
    sectors,
)


def line(z, rays=1):
    """A synthetic equatorial profile, sampled consecutively once per post."""
    data = np.asarray([z], np.float32)
    rows = np.array([[1.0, -0.5]])
    knots = np.tile([[0.0, 0.0], [float(len(z)), 0.0]], (rays, 1, 1))
    return (data, rows, 0.0), knots, len(z), len(z)


def reference(z, focal, eye, k, step):
    d = (np.arange(len(z)) + 0.5) * step
    r = RADIUS / (1 - k)
    answer = []
    for i, dist in enumerate(d):
        if not np.isfinite(z[: i + 1]).all():
            answer.append(MISSING)
        elif z[i]:
            answer.append(LAND)
        elif dist > math.sqrt(2 * r) * (math.sqrt(focal) + math.sqrt(eye)):
            answer.append(HORIZON)
        else:
            # Straight observer-to-light chord over a parabolic sea surface.
            x = d[:i]
            ray = focal + (eye - focal) * x / dist - x * (dist - x) / (2 * r)
            answer.append(SHADOW if np.any(z[:i] > ray) else VISIBLE)
    return answer


class Physics(unittest.TestCase):
    def test_allard_inverse_and_units(self):
        for d in (1, 10, 15.25, 29):
            cd = effective_cd(d)
            self.assertAlmostEqual(luminous_nm(cd, 10), d, places=10)
            a, b, c = (luminous_nm(cd, v) for v in (1, 5, 20))
            self.assertTrue(a < b < d < c)
            self.assertAlmostEqual(cd * 0.05 ** (b / 5) / (b * NM) ** 2, THRESHOLD, places=13)
        self.assertAlmostEqual(effective_cd(10), 1371.9616)
        with self.assertRaises(ValueError):
            luminous_nm(55, 0)

    def test_real_range_not_double_corrected(self):
        self.assertAlmostEqual(blondel_rey(100, 0.1), 50)
        self.assertAlmostEqual(blondel_rey(100, 0.2, "B"), 50)
        row = {"range_nm": 15, "range_raw": "W. 15\nR. 11", "flash_s": 0.1}
        result = photometry(row, ["W", "R"])
        self.assertEqual(result["R"]["effective_cd"], effective_cd(11))
        self.assertEqual(result["W"]["effective_cd"], effective_cd(15))
        row["peak_cd"] = 100
        self.assertEqual(photometry(row, ["W"])["W"]["effective_cd"], 50)

    def test_horizon_refraction(self):
        args = line([0] * 2200)
        last = 0
        for k in (0, 0.13, 0.25):
            out = trace(*args, 30, 49, 4, k)[0]
            self.assertEqual(set(out), {HORIZON, VISIBLE})
            radius = math.sqrt(2 * RADIUS / (1 - k)) * (7 + 2)
            count = int(np.sum(out == VISIBLE))
            self.assertAlmostEqual(count * 30, radius, delta=15)
            self.assertGreater(count, last)
            last = count

    def test_reappearance_and_void(self):
        z = [0, 8, 0, 0, 0, 0, 0, 0, 0, np.nan, 0]
        out = trace(*line(z), 30, 10, 5)[0]
        self.assertEqual(out[1], LAND)
        self.assertEqual(out[2], SHADOW)
        self.assertEqual(out[8], VISIBLE)
        self.assertEqual(list(out[9:]), [MISSING, MISSING])

    def test_chord_oracle(self):
        rng = np.random.default_rng(2045)
        for _ in range(12):
            z = np.zeros(450)
            z[rng.integers(5, 449, 8)] = rng.uniform(0.1, 58, 8)
            args = (30.0, 4.5, 0.13, 100.0)
            out = trace(*line(z), args[3], *args[:3])[0]
            np.testing.assert_array_equal(out, reference(z, *args))

    def test_bounds_before_native_call(self):
        with self.assertRaises(ValueError):
            trace(*line([0, 1]), 30, 10, k=1)
        with self.assertRaises(ValueError):
            trace(*line([0, 1])[:3], 4, 30, 10)

    @unittest.skipUnless(os.environ.get("PHAROS_TEST_CUDA") == "1", "needs NVIDIA GPU")
    def test_cuda_agreement(self):
        args = line([0, 8, 0, 0, 0, 0, 0, 0, np.nan, 0], rays=137)
        cpu = trace(*args, 30, 10)
        np.testing.assert_array_equal(cpu, trace(*args, 30, 10, backend="cuda"))


class Bearings(unittest.TestCase):
    def test_longships_reciprocal(self):
        arcs, flags = sectors("R. 189°-327°, W.-189°.  Also shown in reduced visibility.", "Fl.(2)W.R.")
        edges, c = angular_grid(720, arcs, "Fl.(2)W.R.")
        self.assertEqual(flags, ["published"])
        self.assertEqual(c[2 * 90], "R")
        self.assertEqual(c[2 * 270], "W")
        self.assertAlmostEqual(np.sum(np.diff(edges)[c == "R"]), 138)

    def test_minutes_north_and_narrow_arc(self):
        arcs, _ = sectors("G. 359°54'-000°06′, W.-005°, R.-017°.", "Dir.W.R.G.")
        edges, c = angular_grid(720, arcs, "Dir.W.R.G.")
        self.assertAlmostEqual(np.sum(np.diff(edges)[c == "G"]), 0.2)
        self.assertAlmostEqual(np.sum(np.diff(edges)[c != ""]), 17.1)
        self.assertIn("", c)

    def test_disjoint_and_partial(self):
        arcs, flags = sectors("Visible 233°-236° and 259°-204°. Partially obscured 204°-211°.", "Fl.W.")
        self.assertIn("partial", flags)
        self.assertEqual(len(arcs), 2)
        edges, c = angular_grid(720, arcs, "Fl.W.")
        self.assertEqual(np.sum(np.diff(edges)[c == "W"]), 308)
        arcs, _ = sectors("Obscured when bearing greater than 149°.", "Fl.W.")
        _, c = angular_grid(360, arcs, "Fl.W.")
        self.assertEqual((c == "W").sum(), 149)

    def test_reject_ambiguous(self):
        for text in ("Visible 010°-361°", "Obscured near shore", "R.-123°", "Visible 002°99'-030°"):
            with self.assertRaises(ValueError):
                sectors(text, "Fl.W.")
        with self.assertRaises(ValueError):
            angular_grid(360, sectors("R. 123°-151°, G. 150°-180°.", "Fl.W.")[0], "Fl.W.")


class Spatial(unittest.TestCase):
    def setUp(self):
        OUT.mkdir(exist_ok=True, parents=True)

    def test_native_post_and_seam(self):
        self.assertEqual(width(49), 3600)
        self.assertEqual(width(50), 2400)
        self.assertEqual(width(-50), 3600)
        self.assertEqual(tile_name(0, 180), tile_name(0, -180))

        class Fake(Terrain):
            def __init__(self):
                pass

            def tile(self, south, west):
                return np.broadcast_to(np.float32(south), (3600, width(south)))

        t = Fake()
        self.assertEqual(t.sample(-5, 50), 49)
        self.assertEqual(t.sample(-5, 50.001), 50)
        k = np.array([[[0.0, 0.0], [0.002, 0.002]], [[0.0, 0.0], [-0.002, -0.002]]])
        dem, rows, y0 = t.mosaic(-5, 50, k)
        y = round(y0)
        self.assertEqual(rows[y - 1, 0], 2400)
        self.assertEqual(rows[y, 0], 3600)
        self.assertEqual(dem[y - 1, round(rows[y - 1, 1])], 50)

    def test_ocean_vs_missing_on_land(self):
        t = Terrain.__new__(Terrain)
        t.ocean = set()
        t.index = {30: set(), 90: set()}
        self.assertIsNone(t.tile(50, -6))
        t.index[90].add(tile_name(50, -6).replace("_10_", "_30_", 1))
        with self.assertRaises(ValueError):
            t.tile(50, -6)

    def test_geodesic_control_error(self):
        az = np.arange(0.0, 360, 10)
        for lat in (0.0, 50.0, -72.0, 84.0):
            knots, stride = geodesics(179.9, lat, az, 2000, 30)
            pred = 0.5 * (knots[:, 1:] + knots[:, :-1])
            d = (np.arange(pred.shape[1]) + 0.5) * 30 * stride
            x, y, _ = GEOD.fwd(
                np.full(pred.shape[:2], 179.9),
                np.full(pred.shape[:2], lat),
                np.repeat(az, len(d)),
                np.tile(d, len(az)),
            )
            err = GEOD.inv(x, y, 179.9 + pred[:, :, 0], lat + pred[:, :, 1])[2]
            self.assertLess(np.max(err), 0.10)

    def test_holes_seam_and_antimeridian(self):
        edges = np.linspace(0, 360, 721)
        mask = np.ones((720, 100), bool)
        mask[:, 30:40] = False
        for x in (0.0, 179.999, -179.999):
            geom = vectorize(mask, edges, 30, x, 42.0)
            self.assertTrue(geom.is_valid)
            area = GEOD.geometry_area_perimeter(geom)[0]
            self.assertAlmostEqual(area / (math.pi * (3000**2 - 1200**2 + 900**2)), 1, delta=0.001)
            self.assertTrue(all(p.bounds[2] - p.bounds[0] < 0.1 for p in geom.geoms))

    def test_vectors(self):
        edges = np.linspace(0, 360, 361)
        mask = np.ones((360, 100), bool)
        mask[5:180, 40:60] = False
        g = vectorize(mask, edges, 30, -5, 49)
        with tempfile.TemporaryDirectory(dir=OUT) as tmp:
            r = write_vectors(
                [
                    {
                        "fid_opt": "one",
                        "light_id": "id",
                        "kind": "visible",
                        "colour": "W",
                        "visibility_nm": 20,
                        "geometry": g,
                    }
                ],
                Path(tmp),
            )
            self.assertEqual(r["pmtiles_missing_ids"], [])
            self.assertEqual(r["pmtiles_invalid_fragments"], 0)

    def test_minimal_contract_and_exclusions(self):
        rows = [
            ["nga", str(i), name, 50.0, -5.0 + 0.1 * i, 10.0, 10.0, "Fl.W.", None]
            for i, name in enumerate(("Test", "Buoy", "No height", "OSM"))
        ]
        rows[2][5] = None
        rows[3][0] = "osm"
        with tempfile.TemporaryDirectory(dir=OUT) as tmp:
            path = Path(tmp) / "lights.parquet"
            pd.DataFrame(rows, columns=REQUIRED).to_parquet(path)
            selected, ledger = select(path)
            self.assertEqual(selected.light_id.tolist(), ["nga:0"])
            self.assertEqual(len(ledger), 4)
