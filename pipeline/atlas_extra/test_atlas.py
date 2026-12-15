"""Local checks for the add-on. Never re-run acquisition or write to release."""

import json
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.atlas_extra.common import BASE, OUT, connect
from pipeline.atlas_extra.depicts import claims
from pipeline.atlas_extra.finland import decode, optics
from pipeline.atlas_extra.gallery import audit_source
from pipeline.atlas_extra.lakes import detect, relative_surface
from pipeline.atlas_extra.programs import parse, same, valid
from pipeline.atlas_extra.works import daymark, years
from pipeline.sources import sha
from pipeline.triage import license_ok


class Guards(unittest.TestCase):
    def test_no_unanchored_pulses(self):
        for raw in (
            "Q R",
            "Exting",
            "Fl(2) W 0s",
            "F W 5s",
            "Fl W 2s 5s",
            "Fl W 5s\nF R",
            "Fl R (occas)",
            "Fl 3s",
        ):
            self.assertIsNone(parse(raw), raw)
        self.assertEqual(parse("F R")["timing"], "constant")
        self.assertEqual(parse("Fl(2) W 12s")["timing"], "assumed_widths")

    def test_disagreement(self):
        self.assertTrue(same(parse("Iso WRG 2s"), parse("Iso 2 s GWR")))
        for raw in ("Fl W 2s", "Fl(2) W 3s", "Fl G 3s"):
            self.assertFalse(same(parse("Fl W 3s"), parse(raw)))

    def test_finnish_foreign_key(self):
        lamp = {
            "id": 9,
            "laatu": "Pääloisto",
            "laji": "Yövalo",
            "viralvalotunnuse": "Fl 4 s",
            "tarkkavalotunnus": "1+3=4 s",
        }
        arc = {"vari": "p", "loisto": 9}
        sig = decode(lamp, [arc])
        self.assertEqual(sig["steps"], [[True, 1000, None], [False, 3000, None]])
        self.assertEqual(sig["colors"], ["R"])
        for bad in ([], [dict(arc, loisto=10)]):
            with self.assertRaises(ValueError):
                decode(lamp, bad)
        with self.assertRaises(ValueError):
            decode(dict(lamp, viralvalotunnuse="Fl 8 s"), [arc])

    def test_full_circle_only_when_explicit(self):
        lamp = {"korkeusvedesta": 14, "optinenkanto": 5}
        arc = {"vari": "v", "alkukulma": 0, "loppukulma": 360}
        self.assertTrue(optics(lamp, [arc])["published_all_around"])
        with self.assertRaises(ValueError):
            optics(lamp, [dict(arc, loppukulma=0)])

    def test_disjoint_plane(self):
        z = np.array([[8, 8, 9, 8], [8, 8, 9, 8]], np.float32)
        rel = relative_surface(
            (z, np.array([[3600, 1], [3600, 1]]), 0), 8, 2 / 3600, 0
        )[0]
        self.assertEqual((rel == 0).sum(), 2)
        self.assertFalse((rel[:, :2] == 0).any())

    def test_lake_verification(self):
        z = np.full(200, 98.0)
        dist = np.repeat([90.0, 600.0], 100)
        wet = np.ones(200, bool)
        valid_water = wet.copy()
        self.assertEqual(detect(z, dist, wet, valid_water)["level_m"], 98)
        wet[-10:] = False
        with self.assertRaisesRegex(ValueError, "outer_ring"):
            detect(z, dist, wet, valid_water)

    def test_daymarks(self):
        text = "Väri: Valkoinen/punainen, Väritys: Yläosa/alaosa, Muoto: Kartiomainen, Pintamateriaali: 5"
        self.assertEqual(
            daymark(text), (["white", "red"], "upper and lower", "conical")
        )
        self.assertEqual(daymark(text + text), ([], None, None))
        self.assertEqual(years("1901, 1947"), [1901, 1947])
        for bad in (
            "1980 (1995 electrification)",
            "1977/1996",
            "2027",
            "1980, 1930",
            None,
        ):
            self.assertFalse(years(bad))

    def test_depicts_evidence(self):
        content = {
            "statements": {
                "P180": [
                    {
                        "rank": rank,
                        "mainsnak": {
                            "snaktype": "value",
                            "datavalue": {"value": {"id": qid}},
                        },
                    }
                    for rank, qid in [("normal", "Q10"), ("deprecated", "Q11")]
                ]
            }
        }
        p = {"revisions": [{"slots": {"mediainfo": {"content": json.dumps(content)}}}]}
        self.assertEqual(claims(p), {"Q10"})


class Products(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = connect()
        cls.map = (
            cls.db.execute("select * exclude(geometry) from mapped")
            .df()
            .set_index("station_id")
        )
        cls.p = pd.read_parquet(OUT / "programs.parquet").set_index("station_id")

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_provenance(self):
        self.assertTrue(self.p.index.is_unique and self.p.light_id.is_unique)
        self.assertFalse(self.p.present_day_claim_allowed.any())
        self.assertTrue(self.p.license.notna().all())
        for file, digest in (
            self.p[["raw_file", "raw_sha256"]].drop_duplicates().itertuples(index=False)
        ):
            self.assertEqual(sha(Path(file)), digest)
        self.assertTrue(self.p.signature.map(lambda v: valid(json.loads(v))).all())

    def test_net(self):
        self.assertTrue(
            (
                self.map.loc[self.p.index].playable_lights.eq(0) == self.p.new_program
            ).all()
        )
        self.assertEqual(int(self.p.new_program.sum()), 1523)
        self.assertFalse(self.map.loc[self.p.index].code_conflict.any())
        self.assertFalse(
            set(self.p.index)
            & set(pd.read_parquet(OUT / "excluded.parquet").station_id)
        )
        self.assertEqual(
            self.db.execute(f"""select count(*) from '{OUT}/programs.parquet' p join station_signals s using(station_id)
        where p.new_program and s.kind='light' and json_array_length(s.signature,'$.steps')>0""").fetchone()[
                0
            ],
            0,
        )

    def test_surfaces(self):
        import geopandas as gpd

        seen = set()
        for tier, n in [("finnish", 131), ("inland", 153)]:
            root = OUT / tier
            r = (
                pd.read_parquet(root / "metrics.parquet")
                .query("status=='visible'")
                .set_index("station_id")
            )
            self.assertEqual(len(r), n)
            self.assertTrue(r.index.is_unique and r.light_id.is_unique)
            self.assertFalse(seen.intersection(r.index))
            seen.update(r.index)
            self.assertTrue((self.p.loc[r.index].light_id == r.light_id).all())
            self.assertTrue(self.map.loc[r.index].mapped_lights.eq(0).all())
            features = gpd.read_parquet(root / "views.parquet")
            self.assertTrue(features.is_valid.all() and not features.is_empty.any())
            self.assertEqual(set(features.light_id), set(r.light_id))
            groups = (
                features[features.kind.eq("visible")]
                .groupby("light_id")
                .visibility_nm.agg(set)
            )
            self.assertEqual(len(groups), n)
            self.assertTrue(all(g == {1, 5, 20} for g in groups))
            report = json.loads((root / "model.json").read_bytes())["tiles"]
            self.assertFalse(
                report["pmtiles_missing_ids"] or report["pmtiles_invalid_fragments"]
            )
            self.assertTrue(
                all(t["ids"] == len(features) for t in report["zooms"].values())
            )

    def test_preserved_meaning(self):
        df = pd.read_parquet(OUT / "finnish/marks.parquet")
        self.assertFalse(
            {
                "tower_height_m",
                "year_first_lit",
                "year_tower_built",
                "year_fresnel_upgrade",
            }
            & set(df.columns)
        )
        self.assertTrue(df.station_id.is_unique)
        for r in df.itertuples():
            self.assertEqual(list(r.work_years), years(r.works_fi))

    def test_photos(self):
        candidates = audit_source()
        self.assertEqual(len(candidates), 388)
        d = pd.read_parquet(OUT / "illustrations.parquet")
        self.assertEqual(len(d), 273)
        self.assertTrue(
            d.station_id.is_unique and d.sha1.is_unique and license_ok(d).all()
        )
        self.assertFalse(d.is_hero.any() or d.identity_confirmed.any())
        self.assertFalse(self.map.loc[d.station_id].has_photo.any())
        t = pd.read_parquet(
            BASE / "hybrid/triage.parquet",
            columns=["station_id", "sha1", "fallback_p18"],
        )
        self.assertFalse(set(t.sha1) & set(d.sha1))
        self.assertFalse(set(t[t.fallback_p18].station_id) & set(d.station_id))


class CrossChecks(unittest.TestCase):
    def test_cyclic_keys(self):
        from pipeline.atlas_extra.pulses import cycle

        sig = {
            "timing": "published",
            "period_ms": 8000,
            "steps": [[True, 500, None], [False, 3500, None]] * 2,
        }
        self.assertEqual(cycle(sig), (500, 3500))
        sig["steps"] = sig["steps"][1:] + sig["steps"][:1]
        self.assertEqual(cycle(sig), (500, 3500))
        self.assertIsNone(cycle(dict(sig, timing="assumed_widths")))
        self.assertIsNone(cycle(dict(sig, levels=["fixed", "peak"])))
        self.assertEqual(
            cycle(
                {
                    "timing": "published",
                    "period_ms": 4000,
                    "steps": [
                        [False, 1000, None],
                        [True, 500, None],
                        [False, 2500, None],
                    ],
                }
            ),
            (500, 3500),
        )

    def test_nearby_not_globally_unique(self):
        from pipeline.atlas_extra.pulses import peers

        q = pd.DataFrame(
            {
                "station_id": ["a", "a", "b", "c"],
                "lat": [5, 5, 5, 5],
                "lon": [179.99, 179.99, -179.99, 1],
                "pulse_hash": ["h", "x", "h", "h"],
            }
        )
        v = list(peers(q))
        self.assertEqual(v[0][:3], (1, 1, "b"))
        self.assertEqual(v[1][:3], (1, 0, None))
        self.assertEqual(v[3][:3], (0, 0, None))

    def test_control_and_physical_layers(self):
        p = pd.read_parquet(OUT / "programs.parquet")
        test = pd.read_parquet(OUT / "timing_control.parquet")
        self.assertFalse(set(test.station_id) & set(p[p.new_program].station_id))
        self.assertTrue(test.station_id.is_unique)
        self.assertTrue((~test.equal_including_colors | test.equal_rhythm).all())
        self.assertEqual(int(test.equal_rhythm.sum()), 3723)
        self.assertEqual(int(test.equal_including_colors.sum()), 3685)

    def test_frozen_keys_and_net(self):
        from pipeline.atlas_extra.coverage import compute, metrics

        q = compute()
        self.assertEqual(
            metrics(q), json.loads((OUT / "coverage.json").read_text())["totals"]
        )
        self.assertEqual(q.new_program.sum(), 1523)
        self.assertFalse((q.new_program & q.base_program).any())
        self.assertEqual(q.new_rhythm.sum(), 1207)
        self.assertEqual(q.new_timed.sum(), 578)
        self.assertFalse(
            ((q.sea_view | q.lake_estimate) & q.potential_id.notna()).any()
        )

    def test_heritage(self):
        h = pd.read_parquet(OUT / "heritage.parquet")
        self.assertFalse(h.is_first_lit_claim.any() or h.is_substituting_release.any())
        self.assertFalse(
            (h.attribute.eq("tower_height_m") & h.source.eq("fi_vayla")).any()
        )
        self.assertTrue(
            h.rights_tier.isin(["cc0", "permissive_attribution", "public_domain"]).all()
        )
        self.assertTrue(h.baseline_relation.eq("new_vs_all_release").all())
        for f, digest in (
            h[["raw_file", "raw_sha256"]].drop_duplicates().itertuples(index=False)
        ):
            self.assertEqual(sha(Path(f)), digest)
        with connect() as db:
            db.register("facts", h)
            for attr, table, guard in [
                ("tower_height_m", "towers", "not b.conflict and b.tower_height_m>0"),
                ("tower_built_year", "mapped", "b.year_tower_built is not null"),
                ("fresnel_order", "design_claims", "b.lens_order is not null"),
            ]:
                result = db.execute(
                    f"select count(*) from facts f join {table} b using(station_id) where attribute=? and {guard}",
                    [attr],
                )
                self.assertEqual(result.fetchone()[0], 0)

    def test_photo_union_and_vetoes(self):
        from pipeline.photo_extra.common import (
            all_vetoed_thumb_sha256s,
            load_prior_vetoes,
        )

        d = pd.read_parquet(OUT / "photo_options.parquet")
        self.assertEqual(len(d), 780)
        self.assertEqual(d.fallback_p18.sum(), 122)
        self.assertTrue(
            d.station_id.is_unique and d.sha1.is_unique and d.thumb_sha256.is_unique
        )
        self.assertTrue(license_ok(d).all())
        self.assertFalse(
            d.is_hero.any() or d.human_validated.any() or d.identity_confirmed.any()
        )
        self.assertFalse(d.camera_gap_m.gt(5000).any())
        self.assertTrue(d.loc[d.cohort.ne("atlas_extra"), "subject_note"].notna().all())
        veto = set(load_prior_vetoes()["veto_reasons"])
        self.assertFalse(set(d.sha1) & veto)
        self.assertFalse(set(d.thumb_sha256) & all_vetoed_thumb_sha256s(veto))
        q = (
            pd.read_parquet(OUT / "map_coverage.parquet")
            .set_index("station_id")
            .loc[d.station_id]
        )
        self.assertFalse(q.base_hero.any())
        self.assertEqual(q.new_image.sum(), 658)
        self.assertEqual(q.base_p18.tolist(), d.fallback_p18.tolist())
        self.assertEqual(q.extra_image_sha1.tolist(), d.sha1.tolist())

    def test_measures_and_japanese_documents(self):
        h = pd.read_parquet(OUT.parent / "heritage_extra/contributions.parquet")
        fi = set(h[h.source.eq("fi_vayla")].attribute)
        self.assertTrue({"daymark_above_ground_m", "lamp_above_ground_m"} <= fi)
        self.assertNotIn("tower_height_m", fi)
        docs = h.loc[
            h.source.eq("jcg_history"), ["raw_file", "raw_sha256"]
        ].drop_duplicates()
        self.assertFalse(docs.empty)
        lock = (
            pd.read_csv("research/validation/jcg_sources.csv")
            .set_index("sha256")
            .filename
        )
        self.assertFalse(
            h.loc[h.source.eq("jcg_history"), "locator"]
            .str.contains("<NA>", regex=False)
            .any()
        )
        for f, digest in docs.itertuples(index=False):
            self.assertEqual(Path(f), Path("data/raw/meiji") / lock[digest])
            self.assertEqual(sha(Path(f)), digest)
