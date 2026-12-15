"""Cross-layer invariants and adversarial cases. Run after the offline bundle has been built."""

import json
import gzip
import unittest
from pathlib import Path
import numpy as np
import pandas as pd
import duckdb
from .release import DEST, LAYERS, TABLES, GENERATED, check_vision
from .tilepack import scale
from .maritime_screen import probe, match_balance
from .odbl_optics import attributes
from .hydro import check_lamps
from .photometric_audit import phases
from .sources import OUT


class TransformationTests(unittest.TestCase):
    def test_neighbors_require_top_scores_not_only_valid_cosines(self):
        from .release import verify_neighbors

        v = np.array([[1, 0], [0.8, 0.6], [-1, 0]])
        links = pd.DataFrame(
            dict(
                qid=list("abc"),
                neighbor=list("bab"),
                rank=[1] * 3,
                cosine=[0.8, 0.8, -0.8],
            )
        )
        verify_neighbors(v, list("abc"), links.iloc[::-1], 1)
        for neighbor, score in [("a", 1), ("c", -1), ("b", 0.7), ("x", 0.8)]:
            bad = links.copy()
            bad.loc[0, ["neighbor", "cosine"]] = [neighbor, score]
            with self.assertRaises(ValueError):
                verify_neighbors(v, list("abc"), bad, 1)

    def test_mvt_zigzag(self):
        # (1,-1) and a triangle with a negative delta
        self.assertEqual(
            scale([9, 2, 1, 18, 4, 4, 7, 3, 15], 2), [9, 4, 3, 18, 8, 8, 15, 7, 15]
        )
        for bad in ([9], [14], [0], [9, 2**32 - 1, 0], [8, 9]):
            with self.assertRaises(ValueError):
                scale(bad, 2)
        with self.assertRaises(ValueError):
            scale([15], 3)

    def test_finnish_phase_totals(self):
        self.assertEqual(
            phases("2*(0,75+3,05) + 10,80 + 0,75 + 10,85=30,00 s", "Fl (2 + 1) 30 s"),
            [750, 3050, 750, 13850, 750, 10850],
        )
        self.assertEqual(
            phases("6*(0,15+0,45) + 2,00 + 4,40=10,00 s", "VQ (6) + LFl 10 s"),
            [150, 450] * 6 + [2000, 4400],
        )
        self.assertEqual(
            phases("3*(0,15+0,45) + 3,20=5,00 s", "VQ (3) 5 s"),
            [150, 450, 150, 450, 150, 3650],
        )
        with self.assertRaises(ValueError):
            phases("4*(0,5+1,5) + 7,5=15,0 s", "Fl (4) 15 s")
        with self.assertRaises(ValueError):
            phases("0,2+0,5=0,7 s", "Fl 1 s")

    def test_lamp_ambiguity(self):
        self.assertEqual(
            check_lamps([("R", 21, 15, 345, 12), ("W", 21, 21, 12, 23)])["range_raw"],
            "R 15 W 21",
        )
        for second in [
            ("R", 20, 12, 32, 40),
            ("G", 21, 12, 0, 72),
            ("W", 21, 12, None, None),
            ("R", 21, 12, 32, 40),
        ]:
            with self.assertRaises(ValueError):
                check_lamps([("R", 21, 15, 345, 12), second])
        tags = {
            "seamark:light:height": "23",
            "seamark:light:range": "12",
            "seamark:light:colour": "white",
        }
        self.assertEqual(attributes(tags)["focal_m"], 23)
        for k, v in [
            ("colour", "red;white"),
            ("range", "5km"),
            ("sector_start", "84"),
            ("orientation", "45"),
        ]:
            with self.assertRaises(ValueError):
                attributes({**tags, "seamark:light:" + k: v})

    def test_perturbation_retains_unknown_and_outer_points(self):
        grid = dict(
            lat=0,
            lon=0,
            step_m=30,
            edges=np.arange(0, 361, 90),
            colours=np.array(list("WGRB")),
            state=np.array([[4, 2]] * 4),
        )
        s, c, d = probe(grid, np.array([0.0]), np.array([0.0]), np.array([100.0]))
        self.assertEqual(s.tolist(), [[4] + [2] * 8 + [5] * 8])
        self.assertEqual(c.shape, d.shape)
        self.assertEqual(set(c[0]), set("WGRB"))

    def test_balance_pairs_are_disjoint(self):
        a = pd.DataFrame(
            dict(
                light_id=["a"] * 4,
                source_id=["s"] * 4,
                decade=[1850, 1850, 1850, 1860],
                reference_id=list("jkln"),
                modern_state=["open", "shadow", "shadow", "open"],
                light_distance_m=[10, 11, 12, 12],
            )
        )
        b = match_balance(a)
        self.assertEqual(len(b), 3)
        self.assertEqual(set(b.open_reference), {"j"})


class BundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.info = json.loads((DEST / "manifest.json").read_bytes())

    def test_table_counts(self):
        with duckdb.connect(str(DEST / "pharos.duckdb"), read_only=True) as db:
            for table, name in (TABLES | GENERATED).items():
                n = db.execute("SELECT count(*) FROM " + table).fetchone()[0]
                self.assertEqual(n, self.info["files"][name + ".parquet"]["rows"])
            self.assertFalse(
                db.execute(
                    "SELECT count(*) FROM vintage WHERE present_day_claim_allowed"
                ).fetchone()[0]
            )
            self.assertGreater(
                db.execute(
                    "SELECT count(*) FROM vintage WHERE status_evidence='possible_extinction' AND suppress_current_display"
                ).fetchone()[0],
                0,
            )
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM catalog_light_candidates WHERE suppress_current_display"
                ).fetchone()[0],
                0,
            )
            self.assertFalse(
                db.execute(
                    "SELECT COUNT(*) FROM event_claims WHERE treatment_eligible"
                ).fetchone()[0]
            )

    def test_station_assets(self):
        import pyarrow.parquet as pq

        with duckdb.connect(str(DEST / "pharos.duckdb"), read_only=True) as db:
            path = DEST / "global/station_assets.parquet"
            expected = db.sql(
                Path("pipeline/station_assets.sql").read_text()
            ).to_arrow_table()
            indexed = db.sql(
                "SELECT * FROM station_assets ORDER BY station_id"
            ).to_arrow_table()
            actual = pq.read_table(path)
            for table in (actual, indexed):
                # Parquet encodes required columns where the query permits NULL.
                # Compare the exact physical types, values and actual null positions.
                self.assertEqual(table.schema.names, expected.schema.names)
                self.assertEqual(table.schema.types, expected.schema.types)
                for key in expected.column_names:
                    self.assertTrue(table[key].equals(expected[key]), key)
            self.assertEqual(len(set(actual["station_id"].to_pylist())), len(actual))
            self.assertEqual(
                db.execute("""SELECT count(*) FROM station_assets a
                LEFT JOIN catalog_light_candidates c ON a.station_id=c.station_id AND a.listed_example_light_id=c.light_id
                WHERE a.listed_example_light_id IS NOT NULL AND
                (c.light_id IS NULL OR c.timing LIKE 'assumed%')""").fetchone()[0],
                0,
            )

    def test_paired_regional_totals(self):
        t = pd.read_csv(DEST / "hybrid/regional_comparison.csv")
        cols = [
            "rows",
            "evidence",
            "left_called",
            "left_tp",
            "right_called",
            "right_tp",
        ]
        self.assertFalse(t.duplicated(["comparison", "region", "attribute"]).any())
        groups = t.groupby(["comparison", "attribute"])
        self.assertEqual(len(groups), 6)
        for (label, _), g in groups:
            total = g.loc[g.region.eq("all"), cols].iloc[0]
            self.assertEqual(total.rows, 500 if label == "llm_vs_vlm" else 200)
            self.assertTrue(g.loc[g.region.ne("all"), cols].sum().eq(total).all())
        self.assertTrue(
            t.loc[t.clusters.lt(10), ["delta_p025", "delta_p975"]].isna().all().all()
        )

    def test_wasm_station_intersections(self):
        """Independently intersect light and station sets without station_assets."""
        with duckdb.connect(str(DEST / "pharos.duckdb"), read_only=True) as db:

            def keys(sql):
                return {r[0] for r in db.execute(sql).fetchall()}

            positioned = keys(
                "SELECT station_id FROM counted_stations WHERE has_coordinates"
            )
            photos = keys("SELECT station_id FROM heroes")
            dated = keys(
                "SELECT station_id FROM stations WHERE year_first_lit IS NOT NULL"
            )
            listed = keys("SELECT light_id FROM catalog_light_candidates")
            areas = [
                keys(
                    f"SELECT light_id FROM footprints WHERE kind='visible' AND visibility_nm={visibility}"
                )
                for visibility in (1, 5, 20)
            ]
            visible = set.intersection(*areas)
            constrained = {
                "published",
                "published_repeated",
                "constant",
                "equal_halves",
            }
            illustration = {"assumed_widths", "assumed_period"}
            playable, documented = set(), set()
            for station, light, timing in db.execute(
                "SELECT station_id,light_id,timing FROM station_lights"
            ).fetchall():
                if light in visible and timing in constrained | illustration:
                    playable.add(station)
                    if light in listed and timing in constrained:
                        documented.add(station)
            combined = positioned & photos & playable
            self.assertEqual(
                self.info["wasm"]["coverage"],
                {
                    "positioned": len(positioned),
                    "with_photo": len(positioned & photos),
                    "three_scenarios_and_program": len(positioned & playable),
                    "also_photo": len(combined),
                    "also_dated": len(combined & dated),
                    "also_listed_constrained": len(positioned & photos & documented),
                },
            )

    def test_manifest_does_not_include_restricted_rasters(self):
        self.assertFalse(self.info["release_ready"])
        for f in self.info["files"]:
            self.assertNotIn(
                Path(f).suffix.lower(),
                {".img", ".tif", ".pdf", ".jpg", ".png", ".jpeg", ".npz"},
            )
            self.assertFalse(".." in Path(f).parts or Path(f).is_absolute())
            if "odbl" in f:
                self.assertTrue(f.startswith("separate/odbl/"))

    def test_station_search_keys(self):
        search = (DEST / "search.json").read_bytes()
        self.assertEqual(
            gzip.decompress((DEST / "search.json.gz").read_bytes()), search
        )
        js = json.loads(search)
        idx = js["columns"].index("station_id")
        keys = [r[idx] for r in js["rows"]]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(
            set(keys),
            set(
                pd.read_parquet(
                    DEST / "global/stations.parquet", columns=["station_id"]
                ).station_id
            ),
        )

    def test_historical_guard(self):
        status = json.loads((DEST / "causal_status.json").read_bytes())
        self.assertFalse(status["publishable"])
        for d in status["designs"].values():
            self.assertIsNone(d["estimate"])
        base = DEST / "separate/maritime"
        pairs = pd.read_parquet(base / "station_losses.parquet")
        self.assertTrue(pairs.distance_m.le(15 * 1852).all())
        ctx = pd.read_parquet(base / "optical_context.parquet")
        self.assertTrue(ctx.historical_exposure.isna().all())
        self.assertTrue((ctx.modern_n_open + ctx.modern_n_shadow).le(17).all())
        self.assertFalse((ctx.visible_fog & ~ctx.visible_clear).any())
        self.assertFalse((ctx.visible_haze & ~ctx.visible_clear).any())

    def test_gdal_coverage(self):
        report = json.loads((OUT / "vector_audit.json").read_text())
        self.assertEqual(
            set(report),
            {
                k
                for k in self.info["files"]
                if ("/tiles/" in k and k.endswith(".pmtiles"))
                or k == "separate/flan/views.pmtiles"
            },
        )
        for name, r in report.items():
            self.assertEqual(r["sha256"], self.info["files"][name]["sha256"])
            self.assertEqual(r["zooms"]["10"]["missing"], 0)
        for path in LAYERS:
            self.assertTrue(
                json.loads((DEST / path / "report.json").read_bytes())["strict"]
            )

    def test_episode_integrity(self):
        with duckdb.connect(str(DEST / "pharos.duckdb"), read_only=True) as db:

            def n(sql):
                return db.execute(sql).fetchone()[0]

            self.assertEqual(
                n(
                    "SELECT count(*) FROM stations WHERE name like '%Cap Lévi%' AND year_tower_built IS NOT NULL"
                ),
                0,
            )
            self.assertGreater(
                n(
                    "SELECT count(*) FROM registers WHERE source='fr_merimee' AND len(heritage_year_tokens)>1"
                ),
                0,
            )
            self.assertEqual(
                n(
                    "SELECT count(*) FROM national_links WHERE source='ie_irishlights' AND source_id='CIL_78' AND entity_id IS NOT NULL"
                ),
                0,
            )
            self.assertEqual(
                n(
                    "SELECT count(*) FROM catalog_light_candidates WHERE light_id='nga:114-6308'"
                ),
                0,
            )
            self.assertEqual(
                n("SELECT count(*) FROM stations WHERE count_default"),
                n("SELECT count(DISTINCT count_id) FROM stations"),
            )
            self.assertEqual(
                n(
                    "SELECT count(*) FROM stations WHERE date_license IS NULL AND year_tower_built IS NOT NULL"
                ),
                0,
            )
            self.assertEqual(
                n(
                    "SELECT count(*) FROM vintage WHERE perm_identity_confirmed AND type_incompatible"
                ),
                0,
            )
            self.assertEqual(
                n(
                    "SELECT count(*) FROM stations WHERE count_default AND station_id!=count_id"
                ),
                0,
            )

    def test_all_signals_and_directions(self):
        with duckdb.connect(str(DEST / "pharos.duckdb"), read_only=True) as db:

            def n(sql):
                return db.execute(sql).fetchone()[0]

            self.assertEqual(
                n(
                    "SELECT count(*) FROM station_signals WHERE NOT is_primary AND kind='light'"
                ),
                422,
            )
            self.assertEqual(
                n(
                    "SELECT count(*) FROM station_signals WHERE NOT is_primary AND kind='racon'"
                ),
                770,
            )
            self.assertEqual(
                n(
                    "SELECT count(*) FROM footprints WHERE light_id='nga:110-9492' AND kind='visible'"
                ),
                0,
            )
            self.assertEqual(
                n(
                    "SELECT count(*) FROM station_signals JOIN additional_sectors USING(light_id) WHERE parent_light_id='nga:114-132' AND published_from=110 AND published_to=133"
                ),
                1,
            )
            self.assertEqual(
                n(
                    "SELECT count(*) FROM additional_optics ANTI JOIN components USING(light_id)"
                ),
                0,
            )
            self.assertEqual(
                n(
                    "SELECT count(*) FROM additional_footprints ANTI JOIN additional_optics USING(light_id)"
                ),
                0,
            )

    def test_reviewed_episodes(self):
        t = pd.read_parquet(DEST / "global/stations.parquet").set_index("station_id")
        self.assertEqual(t.loc["wd:Q4286368", "year_first_lit"], 1823)
        self.assertEqual(t.loc["wd:Q4286368", "year_fresnel_upgrade"], 1854)
        # The previously used Whitefish Point source credits third parties.
        # A projected date now requires an independent review, tested separately.
        self.assertTrue(
            t.loc[["wd:Q5451374", "wd:Q7207938"], "year_first_lit"].isna().all()
        )
        self.assertTrue(
            t.loc[["wd:Q2503276", "wd:Q5451374", "wd:Q5069654"], "year_fresnel_upgrade"]
            .isna()
            .all()
        )
        c = pd.read_csv(DEST / "global/counted_coverage.csv")
        self.assertEqual(c.stations.sum(), t.count_default.sum())
        self.assertEqual(
            c.first_lit.sum(), t.loc[t.count_default, "year_first_lit"].notna().sum()
        )

    def test_scan_review(self):
        p = DEST / "separate/passages"
        x = pd.read_parquet(p / "review.parquet")
        d = pd.read_parquet(p / "passages.parquet")
        keys = ["volume", "pdf_page", "line", "sha256"]
        self.assertEqual(
            len(x.merge(d[d.review & d.light & d.visibility], on=keys, validate="1:1")),
            38,
        )
        self.assertFalse(x.causal_eligible.any())
        self.assertEqual(x.explicit_stratum.sum(), 13)
        self.assertFalse(
            x.loc[x.explicit_stratum, "event_light_category"]
            .str.contains("clock")
            .any()
        )

    def test_projection_stations(self):
        import geopandas as gpd

        points = gpd.read_file(DEST / "stations.fgb", read_geometry=False)
        expected = pd.read_parquet(DEST / "global/stations.parquet")
        expected = expected[expected.count_default & expected.has_coordinates]
        self.assertSetEqual(set(points.station_id), set(expected.station_id))
        self.assertTrue(points.station_id.is_unique)

    def test_dated_alternatives(self):
        trial = pd.read_csv("research/validation/dated_alternatives.csv")
        self.assertEqual(len(trial), 54)
        self.assertTrue(trial.station_id.is_unique)
        s = (
            pd.read_parquet(DEST / "global/stations.parquet")
            .set_index("station_id")
            .loc[trial.station_id]
        )
        self.assertTrue(
            (s.count_default & s.has_coordinates & s.year_first_lit.notna()).all()
        )
        h = pd.read_parquet(DEST / "hybrid/hero_candidates.parquet")
        new = h[h.sha1.isin(trial.sha1)]
        self.assertTrue(new.category_only.all())
        self.assertTrue(new.chromatic.all())
        admitted = trial.loc[trial.decision.eq("no_obvious_defect")]
        self.assertEqual(
            len(new),
            len(new.merge(admitted, on=["sha1", "station_id", "qid"], validate="1:1")),
        )
        check = json.loads((DEST / "hybrid/media_coverage.json").read_bytes())[
            "dated_alternatives"
        ]
        self.assertEqual(len(new), check["accepted"])
        self.assertEqual(
            len(trial),
            sum(
                check[k]
                for k in (
                    "accepted",
                    "rejected_by_review",
                    "rejected_by_model_only",
                    "rejected_by_both",
                )
            ),
        )

    def test_real_calendar(self):
        for group in ("maritime", "shom"):
            t = pd.read_parquet(DEST / "separate" / group / "losses.parquet")
            d = t[["loss_year", "loss_month", "loss_day"]].dropna().astype(int)
            self.assertTrue(
                pd.to_datetime(d.set_axis(["year", "month", "day"], axis=1))
                .notna()
                .all()
            )
            if group == "maritime":
                self.assertEqual(len(d), 5278)
                x = t[t.invalid_calendar_date]
                self.assertEqual(
                    set(x.reference_id), {"au_wa_museum:29", "au_wa_museum:1160"}
                )
                self.assertTrue(x.loss_day.isna().all() and x.loss_month.isna().all())
                self.assertTrue(x.loss_date_precision.eq("year").all())

    def test_optional_p18_never_replaces_a_hero_or_reinstates_a_veto(self):
        from .triage import license_ok

        directory = DEST / "hybrid"
        heroes = pd.read_parquet(directory / "hero_candidates.parquet")
        rows = pd.read_parquet(directory / "triage.parquet")
        totals = json.loads((directory / "media_coverage.json").read_bytes())
        self.assertEqual(len(rows), totals["eligible_encoded"])
        self.assertEqual(rows.qid.nunique(), totals["covered_qids"])
        self.assertTrue(license_ok(rows).all() and rows.sha1.is_unique)
        self.assertTrue(heroes.sha1.isin(rows.sha1).all())
        optional = rows[rows.fallback_p18]
        self.assertTrue(len(optional) > 0 and optional.station_id.is_unique)
        self.assertFalse(optional.station_id.isin(heroes.station_id).any())
        self.assertFalse(optional[["reviewed", "candidate", "category_only"]].any().any())
        self.assertTrue(optional.gallery_decision.eq("not_screened").all())
        self.assertTrue((optional.chromatic & optional.top.eq(0) & optional.origin.eq("P18")).all())
        self.assertTrue(optional.thumburl.str.startswith("https://").all())

    def test_category_sampling_without_outcomes(self):
        from pipeline.recovery import replay_selection
        from pipeline.triage import pool
        from pipeline.sources import RAW

        def read(path):
            return pd.read_parquet(DEST / path)

        summary = replay_selection(
            pool(),
            read("global/membership.parquet"),
            read("global/stations.parquet"),
            read("global/station_assets.parquet"),
            read("hybrid/hero_candidates.parquet"),
            {p.stem for p in (RAW / "commons/thumbs").glob("*.img")},
        )
        self.assertEqual(summary["recovery_053"]["priority"], 133)
        self.assertEqual(summary["recovery_054"], dict(available=1218, priority=103))
        self.assertEqual(summary["recovery_056"], dict(available=1162, priority=81))
        self.assertEqual(summary["recovery_057"], summary["recovery_056"])

    def test_sampling_snapshot_stable_after_date_updates(self):
        from pipeline.recovery import frozen_dates, paths

        sites = pd.read_parquet(DEST / "global/stations.parquet")
        before = frozen_dates(sites)
        sites["year_first_lit"] = 1900
        sites["year_tower_built"] = 1900
        pd.testing.assert_frame_equal(before, frozen_dates(sites))
        left, right = (pd.read_csv(paths("recovery_" + n)[0]) for n in ("056", "057"))
        self.assertEqual(len(set(left.station_id) | set(right.station_id)), 1162)
        self.assertFalse(right[["dated_first_light","tower","listed","playable"]].any().any())

    def test_category_recovery(self):
        from pipeline.recovery import ROUNDS, paths

        earlier = set()
        for name, (size, _) in ROUNDS.items():
            with self.subTest(name=name):
                trial, votes = (
                    pd.read_csv(p, keep_default_na=False, na_values=[""])
                    for p in paths(name)
                )
                self.assertFalse(earlier.intersection(trial.sha1))
                earlier.update(trial.sha1)
                self.check_recovery(name, trial, votes, size)

    def check_recovery(self, name, trial, votes, size):
        from pipeline.recovery import frozen_dates

        self.assertTrue(trial.sha1.equals(votes.sha1))
        self.assertTrue(trial.station_id.is_unique)
        self.assertEqual(len(trial), size)
        t = trial.merge(votes, on="sha1", validate="one_to_one")
        sites = pd.read_parquet(DEST / "global/stations.parquet")
        st = frozen_dates(sites).set_index("station_id").loc[t.station_id]
        self.assertEqual(
            st.year_first_lit.notna().tolist(), t.dated_first_light.tolist()
        )
        self.assertEqual(st.year_tower_built.notna().tolist(), t.tower.tolist())
        photos = pd.read_parquet(DEST / "hybrid/hero_candidates.parquet")
        selected = photos[photos.sha1.isin(t.sha1)]
        joined = selected.merge(
            t, on=["station_id", "qid", "sha1"], validate="one_to_one"
        )
        self.assertEqual(len(selected), len(joined))
        self.assertTrue(
            (
                joined.chromatic
                & joined.category_only
                & joined.decision.eq("no_obvious_defect")
            ).all()
        )
        report = json.loads((DEST / "hybrid/media_coverage.json").read_bytes())[name]
        self.assertEqual(len(joined), report["accepted"])
        self.assertEqual(
            len(t),
            report["preselected"]
            + report["rejected_by_both"]
            + report["rejected_by_model_only"],
        )

    def test_photo_links(self):
        check_vision(DEST)
        review = pd.read_csv("research/validation/photo_review.csv")
        hero = pd.read_parquet(DEST / "hybrid/hero_candidates.parquet")
        self.assertFalse(
            set(review.loc[review.visibly_monochrome.eq(1), "sha1"]) & set(hero.sha1)
        )
        self.assertTrue(hero.license_complete.all())


if __name__ == "__main__":
    unittest.main()
