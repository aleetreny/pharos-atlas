"""Offline adversarial controls for the additional terrain, source, image and archival layers."""

import unittest
import numpy as np
import pandas as pd
from . import registers, spreads
from .optics.relief import reduce_levels
from .optics.engine import trace, VISIBLE
from .optics.test_optics import line
from .silhouettes import boundary
from .escarpments import find_edge, bearing_estimate


class Tests(unittest.TestCase):
    def test_directional(self):
        from .optics.photometry import sectors

        for text in (
            "Visible on range line only.",
            "Visible to W. toward range lights.",
        ):
            with self.assertRaisesRegex(ValueError, "Unsupported directional"):
                sectors(text, "F.W.")
        self.assertEqual(sectors("Operates at night only.", "F.W.")[1], ["assume_360"])

    def test_levels(self):
        surface, k, stride, n = line([0, 10, 0, 0, 0, 0, 0, 0, 0, 0])
        levels = [5, 10, 15, 25, 150]
        grid = reduce_levels(surface, k, stride, levels, "cpu", n)
        self.assertEqual(grid[0, 1], 0)
        self.assertGreater(grid[0, 2], 1)
        self.assertLessEqual(grid[0, 2], len(levels))
        for i, h in enumerate(levels, 1):
            a = trace(surface, k, stride, n, 30, h, backend="cpu")
            np.testing.assert_array_equal((grid > 0) & (grid <= i), a == VISIBLE)

    def test_missing_blocks_visibility(self):
        surface, k, stride, n = line([0, np.nan, 0])
        self.assertEqual(
            reduce_levels(surface, k, stride, [5, 50], "cpu", n).tolist(),
            [[1, 255, 255]],
        )

    def test_cliff(self):
        data = np.full((640, 640), 16.0)
        data[:200] = 1.0
        self.assertIsNone(find_edge(data, np.pi))
        self.assertTrue(110 < find_edge(data, 0) < 125)
        data[215:245] = np.nan
        self.assertIsNone(find_edge(data, 0))
        self.assertIsNone(find_edge(np.full((640, 640), 2.0), 0))

    def test_ambiguous_bearing(self):
        a = pd.DataFrame(
            dict(
                site_id=["k"] * 2,
                status=["land"] * 2,
                signed_m=[5, 6],
                year=[2018, 2020],
                east_m=[1, -1],
                north_m=[0, 0],
            )
        )
        self.assertIsNone(bearing_estimate("k", a))

    def test_mask(self):
        a = np.zeros((200, 100), np.uint8)
        self.assertIsNone(boundary(a))
        a[10:190, 15:40] = 1
        r = boundary(a)
        self.assertFalse(r["edge"])
        self.assertEqual({p[1] for p in r["xy_height_units"]}, {0.0, 1.0})
        a[:10, 15:40] = 1
        self.assertTrue(boundary(a)["edge"])

    def test_registers(self):
        sites = pd.DataFrame(
            [
                dict(
                    lat=0.0,
                    lon=v,
                    country="GB",
                    name="Lime Rock",
                    admiralty=a,
                    station_id=a,
                    source="wd",
                    source_id="Q" + str(i),
                )
                for i, (v, a) in enumerate([(0.0, "A0123"), (0.01, "A0124")])
            ]
        )
        d = pd.DataFrame(
            [
                dict(
                    source="n",
                    source_id=str(i),
                    station_type=t,
                    lat=0.0,
                    lon=0.0,
                    country=c,
                    name=n,
                    adm_id=a,
                )
                for i, (t, c, n, a) in enumerate(
                    [
                        ("lighthouse", "GB", "Lime Rock", None),
                        ("buoy", "GB", "Lime Rock", None),
                        ("lighthouse", "GB", "Different", None),
                        ("lighthouse", "GB", "Lime Rock", "A0124"),
                        ("lighthouse", "IE", "Lime Rock", None),
                        ("lighthouse", "GB", None, "A0123"),
                    ]
                )
            ]
        )
        m = registers.link(d, sites)
        self.assertEqual(
            m.match_basis.fillna("-").to_list(),
            ["name", "-", "-", "-", "-", "admiralty"],
        )

    def test_serial(self):
        self.assertEqual(spreads.serial("321 A."), "321a")
        self.assertEqual(spreads.serial("31 – 32"), "31-32")
        self.assertIsNone(spreads.serial("028a"))
        self.assertIsNone(spreads.serial("028?"))

    def test_angles(self):
        self.assertAlmostEqual(spreads.angle("31°24'30\""), 31 + 24.5 / 60)
        self.assertIsNone(spreads.angle("123 61 05"))
        self.assertIsNone(spreads.angle("30 ?"))
        self.assertIsNone(spreads.angle(np.nan))
        self.assertIsNone(spreads.angle("30 10 61"))

    def test_repeated_id(self):
        rows = []
        for page, number in [(6, "1"), (8, "1"), (10, "2"), (12, "3")]:
            for side in (0, 1):
                rows.append(
                    dict(
                        volume=spreads.ADM,
                        left_page=page,
                        side=side,
                        number=number,
                        parsed=True,
                        ended=(page != 12 or side == 0),
                        line=1,
                        name="test",
                        latitude="30 01",
                        longitude="70 05",
                        miles="?",
                        light_ft="5",
                        building_ft="10",
                        apparatus="?",
                        appearance="?",
                        years="1765/1863",
                    )
                )
        t = spreads.reconcile(pd.DataFrame(rows))
        self.assertEqual(t.number.tolist(), ["2"])
        self.assertEqual(t.printed_year_tokens.item(), ["1765", "1863"])
        self.assertLess(t.lon.item(), 0)
        self.assertFalse(t.causal_eligible.item())


if __name__ == "__main__":
    unittest.main()
