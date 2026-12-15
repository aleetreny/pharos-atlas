"""Analytic tests. No network or source files required."""

import unittest

import numpy as np
import pandas as pd

from .annual import grid, href
from .inputs import tile
from .measure import axes, dsm, land_cover, reflectance, shore
from .summary import events, matched_pairs, temporal
from .transects import crossings
from .waves import match, repair_range


def geometry(n):
    return {"epsg": 32630, "affine": [10, 0, -5 * n, 0, -10, 5 * n], "xy": [0, 0]}


class CoastTests(unittest.TestCase):
    def setUp(self):
        self.mask = np.zeros((101, 101), bool)
        self.mask[:, 54:] = True
        self.good = np.ones_like(self.mask)
        self.grid = geometry(101)

    def test_signed_boundary_and_georeference(self):
        a = shore(self.mask, self.good, self.grid)
        self.assertEqual(a["status"], "land")
        self.assertEqual((a["signed_m"], a["east_m"], a["north_m"]), (35, 35, 0))
        self.grid["xy"] = [80, 0]
        a = shore(self.mask, self.good, self.grid)
        self.assertEqual(a["status"], "water_at_site")
        self.assertEqual(a["signed_m"], -45)

    def test_pond_and_obscuration(self):
        self.mask[12:88, 7:49] = True
        self.assertEqual(shore(self.mask, self.good, self.grid)["signed_m"], 35)
        self.good[49, 51] = False
        self.assertEqual(shore(self.mask, self.good, self.grid)["status"], "obscured")
        self.good[50, 50] = False
        self.assertEqual(shore(self.mask, self.good, self.grid)["status"], "unknown_at_site")

    def test_no_phantom_shores(self):
        self.assertEqual(shore(~self.good, self.good, self.grid)["status"], "no_water")
        self.assertEqual(shore(self.good, self.good, self.grid)["status"], "no_interface")
        self.assertEqual(
            shore(self.mask[:, :52], self.good[:, :52], self.grid)["status"], "no_water"
        )
        self.assertEqual(shore(self.mask[:, :51], self.good[:, :51], self.grid)["status"], "edge")
        self.assertEqual(
            land_cover("lc2025", np.where(self.mask, 1, 10), self.grid)["status"], "unknown_at_site"
        )
        self.assertEqual(land_cover("wc21", np.where(self.mask, 80, 40), self.grid)["signed_m"], 35)

    def test_slope(self):
        self.assertEqual(dsm(np.zeros((7, 7)), geometry(7))["dem_status"], "flat_zero")
        j, i = np.meshgrid(np.arange(7), np.arange(7))
        z = 3 * j - 4 * i + 40
        expected = np.degrees(np.arctan(0.5))
        self.assertAlmostEqual(dsm(z, geometry(7))["slope_deg"], expected)
        geo = {
            "epsg": 4326,
            "lon": 0,
            "lat": 60,
            "affine": [1 / 2400, 0, -3.5 / 2400, 0, -1 / 3600, 60 + 3.5 / 3600],
        }
        x, y = axes(z.shape, geo)
        self.assertAlmostEqual(x[1] - x[0], 23.25, places=1)
        self.assertAlmostEqual(y[0] - y[1], 30.95, places=1)

    def test_ndwi_and_cloud_buffer(self):
        m = {"scaling": {b: {"scale": 0.0001, "offset": -0.1} for b in ("green", "nir")}}
        z = np.stack([np.full((11, 11), 1300), np.full((11, 11), 1100), np.full((11, 11), 4)])
        z[2, 5, 5] = 9
        ndwi, valid = reflectance(z, m)
        self.assertFalse(valid[5, 3])
        self.assertAlmostEqual(ndwi[0, 0], 0.5)
        z[:2] -= 1000
        m["offset_applied"] = True
        self.assertAlmostEqual(reflectance(z, m)[0][0, 0], 0.5)

    def test_tile_names(self):
        self.assertIn("S03W003", tile(-1, -0.5, "wc21"))
        self.assertIn("N00_00_W001", tile(0, -1, "dem"))
        self.assertEqual(grid(57.449, 9.7755), "32V")
        self.assertEqual(grid(78, 10), "33X")
        self.assertEqual(grid(35.2, -75.5), "18S")
        self.assertIsNone(grid(85, 1))
        self.assertTrue(href("18S", 2017).endswith("18S_20170101-20180101.tif"))
        self.assertTrue(href("18S", 2025).endswith("18S_20250101-20251231.tif"))

    def test_change_with_missing_years(self):
        d = np.tile(np.arange(180.0, 90.0, -10.0), (4, 1))
        d[1, 0:2] = np.nan
        d[2, 4] = -10
        east = d.copy()
        east[3, 2:5] *= -1
        res = temporal(d, east, np.zeros_like(d))
        self.assertEqual(res["sen_m_yr"][0], -10)
        self.assertEqual(res["shift_m"][0], -60)
        self.assertTrue(np.isnan(res["shift_m"][1:]).all())

    def test_moved_and_demolished(self):
        df = pd.DataFrame(
            {"dissolution_claim": [False, False, False, True]},
            index=["Q2206180", "Q2508238", "Q15264295", "test"],
        )
        self.assertEqual(events(df).event_conflict.tolist(), [True, False, True, True])

    def test_tide_pairs_non_reuse(self):
        a = pd.DataFrame(
            {
                "status": "land",
                "utc": [f"{y}-07-15T00:00:00Z" for y in range(2017, 2026)],
                "signed_m": 50.0,
                "east_m": 50.0,
                "north_m": 0.0,
                "tide_m": 0.1,
                "plus_m": 51.0,
                "minus_m": 48.0,
            }
        )
        n, delta = matched_pairs(a)
        self.assertEqual((n, delta), (3, 0))
        a.loc[4:, "tide_m"] = 1.0
        self.assertLess(matched_pairs(a)[0], 3)
        self.assertTrue(np.isnan(matched_pairs(a.iloc[0:0])[1]))

    def test_wave_archive_and_dateline(self):
        payload = b"test7777GRIB" + bytes([0, 0, 0, 2]) + (500).to_bytes(8, "big")
        self.assertEqual(repair_range(payload, 100), (108, 608))
        mask = np.zeros((721, 1440), bool)
        mask[360, 0] = True
        _, _, km = match(mask, pd.DataFrame({"lat": [0], "lon": [179.9]}))
        self.assertAlmostEqual(km[0], 11.12, places=2)

    def test_transect_clouds_and_multiple_crossings(self):
        z = np.full((164, 164), -0.2)
        z[:, 92:] = 0.3
        m = geometry(164)
        self.assertEqual(crossings(z, m, 100, 1, 0)["line_m"], 100)
        z[:, 92] = np.nan
        self.assertNotIn("line_m", crossings(z, m, 100, 1, 0))
        z[:, 92] = 0.3
        z[:, 99:103] = -0.3
        self.assertNotIn("line_m", crossings(z, m, 100, 1, 0))

    def test_offsite_museum(self):
        df = pd.DataFrame({"dissolution_claim": [False]}, index=["Q109239459"])
        self.assertTrue(events(df).event_conflict.iloc[0])


if __name__ == "__main__":
    unittest.main()
