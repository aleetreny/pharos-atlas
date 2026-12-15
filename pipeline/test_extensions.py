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
    def test_paired_resampling(self):
        from .visual_regions import compare, CORE

        ids = pd.Series([str(i // 2) for i in range(24)])
        x = pd.DataFrame({k: ["unknown", "present"] * 12 for k in CORE})
        y = x.copy()
        y.loc[1, "base"] = "unknown"
        same = list(compare("a", "all", x, x, x, ids, 11))
        self.assertTrue(all(r["delta_p025"] == r["delta_p975"] == 0 for r in same))
        small = list(compare("a", "all", x, y, x, ids.str[:0], 11))
        base = next(r for r in small if r["attribute"] == "base")
        self.assertTrue(np.isnan(base["delta_p025"]))
        self.assertEqual(base["clusters"], 1)
        self.assertAlmostEqual(base["delta_f1"], 1 - 22 / 23)
        with self.assertRaises(ValueError):
            list(compare("a", "all", x, y.iloc[::-1], x, ids, 11))

    def test_held_out_alternatives(self):
        from .media_coverage import dated_alternatives

        keys = pd.DataFrame(
            dict(sha1=list("abcd"), qid=list("efgh"), station_id=list("ijkl"))
        )
        trial = keys.assign(
            rank=1,
            thumb_sha256=list("mnop"),
            decision=["no_obvious_defect", "reject_crop"] * 2,
        )
        eligible = keys[["qid", "sha1"]].assign(rank=1, origin="P373")
        scored = keys.assign(
            development=False,
            reviewed=False,
            chromatic=True,
            before_gallery=[True, True, False, False],
        )
        hashes = dict(zip("abcd", "mnop"))

        def check(t=trial, h=hashes, s=scored, keep=keys.iloc[:1]):
            return dated_alternatives(t, h, eligible, s, keep)

        result = check()
        self.assertEqual(result["accepted"], 1)
        self.assertEqual(result["rejected_by_model_only"], 1)
        self.assertEqual(result["rejected_by_review"], 1)
        self.assertEqual(result["rejected_by_both"], 1)
        with self.assertRaises(ValueError):
            check(t=trial.assign(rank=2))
        with self.assertRaises(ValueError):
            check(h=hashes | {"b": "changed"})
        with self.assertRaises(ValueError):
            check(s=scored.assign(development=True))
        with self.assertRaises(ValueError):
            check(keep=keys.iloc[:2])
        with self.assertRaises(ValueError):
            check(s=scored.assign(chromatic=False))

    def test_gallery_veto(self):
        from .encyclopedia import screen_gallery
        from .media_coverage import check_gallery

        ranked = pd.DataFrame(
            dict(
                sha1=list("dcba"),
                station_id="tower",
                candidate=True,
                category_only=[True, False, False, False],
                joint_score=[1, 0.8, 0.9, 0.9],
            )
        )
        labels = pd.DataFrame(
            dict(
                sha1=list("abc"),
                thumb_sha256=list("XYZ"),
                decision=["reject_subject", "no_obvious_defect", "no_obvious_defect"],
            )
        )
        hashes = dict(zip(labels.sha1, labels.thumb_sha256))
        kept = screen_gallery(ranked, labels)
        self.assertEqual(kept.sha1.tolist(), ["b", "c"])
        self.assertEqual(kept.image_rank.tolist(), [1, 2])
        self.assertEqual(check_gallery(labels, hashes, kept)["reject_subject"], 1)
        with self.assertRaises(ValueError):
            check_gallery(labels, hashes | {"a": "new"}, kept)
        with self.assertRaises(ValueError):
            check_gallery(labels, hashes, kept.iloc[::-1])
        with self.assertRaises(ValueError):
            screen_gallery(ranked.assign(candidate=True), labels.iloc[:2])

    def test_retrospective_totals(self):
        from .annual import bookkeeping

        table = pd.read_csv("research/validation/statab155.csv")
        rows, gap = bookkeeping(table)
        self.assertEqual(gap.loc[1883, "lost"], 100)
        self.assertEqual(gap.ne(0).sum().sum(), 1)
        self.assertEqual(rows.horizontal_difference.ne(0).sum(), 1)
        self.assertFalse(rows.eligible_for_causal_inference.any())
        with self.assertRaises(ValueError):
            bookkeeping(table.iloc[:-1])

    def test_neighbourhood(self):
        from .contextual import neighbourhood

        d = pd.DataFrame(
            dict(
                lat=[0, 0, None, 0],
                lon=[179.999, -179.999, 0, 179.999],
                focal_m=[20, 10, 5, 30],
                range_nm=[15, 7, 2, 18],
            ),
            index=[35, 40, 42, 49],
        )
        nearby = neighbourhood(d)
        self.assertEqual(nearby.neighbors_750.tolist(), [2, 2, -9, 2])
        self.assertAlmostEqual(nearby.loc[49, "focal_m_delta_750"], np.log(31 / 21))

    def test_commons_pagination(self):
        from .media_coverage import paginated

        paginated({"": "a", "a": "b", "b": None})
        for page in ({}, {"": "a"}, {"": "a", "a": "a"}, {"": None, "b": None}):
            with self.assertRaises(ValueError):
                paginated(page)

    def test_solar_regimes(self):
        from datetime import date
        from .incident_context import regimes

        day = date(1882, 3, 21)
        self.assertEqual(regimes(day, 0, "00:02", 90)[2], "sun_below_minus_6")
        self.assertEqual(regimes(day, 0, "12:00", 90)[2], "sun_above_horizon")
        self.assertEqual(regimes(day, 0, "07:00", 30)[2], "sun_above_horizon")
        self.assertEqual(regimes(day, 0, "07:00", 90)[2], "sensitive_or_twilight")
        with self.assertRaises(ValueError):
            regimes(day, 0, "12:60", 30)

    def test_usgs_alignment_and_dates(self):
        from .usgs import summarize

        lines = pd.DataFrame(
            {
                "site_id": ["a"] * 5 + ["b"] * 3,
                "USAorder": range(8),
                "gap_m": [10, 20, 30, 255, 20, 80, 80, 120],
                "axis_gap_deg": [10, 15, 30, 5, 31, 5, 1, 0],
                "LRR": [-1, -2, -0.3, 5, 9, 0.2, 2, 4],
                "LCI90": [0.4] * 8,
                "DateRange": ["1850-2016"] * 7 + ["1850-2017"],
            }
        )
        sites = pd.DataFrame(index=pd.Index(["a", "b"], name="site_id"))
        result = summarize(lines, sites, 250)
        self.assertEqual(result.transects.tolist(), [3, 3])
        self.assertEqual(result.long_rate_m_yr.tolist(), [-1, 2])
        self.assertEqual(result.nonoverlap.tolist(), [True, False])
        self.assertAlmostEqual(result.retreat_share.iloc[0], 2 / 3)
        self.assertEqual(summarize(lines, sites, 100).site_id.tolist(), ["a"])

    def test_reference_selection(self):
        from .support import labelled
        from .transfer import benchmark

        aid = pd.DataFrame(
            dict(
                id=["a", "b"],
                lat=[0.0, 1.0],
                lon=[0.0, 0.0],
                qid=[None, None],
                core=[True, False],
                extended=[True, False],
                pred=[True, False],
                weak_label=[-1, -1],
            )
        )
        refs = pd.DataFrame(
            dict(
                source=["p", "q", "p"],
                source_id=["1", "2", "3"],
                station_type=["lighthouse", "buoy", "range_light"],
                lat=[0.0, 0.0, 1.0],
                lon=[0.0, 0.0, 0.0],
                country=["XX"] * 3,
            )
        )
        rows, counts = benchmark(refs, aid, {"b"})
        self.assertEqual(counts["conflicts"], 1)
        self.assertEqual(rows.id.tolist(), ["b"])
        self.assertTrue(rows.seen.all())
        self.assertEqual(labelled(aid, refs).index.tolist(), [1])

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
