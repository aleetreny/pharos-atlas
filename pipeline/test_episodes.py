"""Red-team safeguards for chronologies and historical overlap."""

import json
import unittest

import pandas as pd

from pipeline.episode_support import panel, screen
from pipeline.episodes import CANONICAL, check_census, comparison
from pipeline.release import DEST
from pipeline.sources import sha


class EpisodeGuards(unittest.TestCase):
    def test_planned_installation_does_not_imply_operation(self):
        f = pd.DataFrame(
            [dict(ID_FLAN="a", TYPE_1825="Lenticular", TYPE_1837="Lenticular")]
        )
        self.assertEqual(check_census(f, "a", "first_lit", 1828), {1837: "Lenticular"})
        with self.assertRaises(ValueError):
            check_census(f, "a", "first_lit", 1840)
        with self.assertRaises(ValueError):
            check_census(f, "a", "fresnel_conversion", 1831)

    def test_prior_lenticular_invalidates_conversion(self):
        f = pd.DataFrame(
            [
                dict(
                    ID_FLAN="a",
                    TYPE_1837="Lenticular",
                    TYPE_1846="Reflective",
                    TYPE_1863="Lenticular",
                )
            ]
        )
        with self.assertRaises(ValueError):
            check_census(f, "a", "fresnel_conversion", 1850)
        f.loc[0, "TYPE_1837"] = None
        self.assertEqual(
            check_census(f, "a", "fresnel_conversion", 1850)[1846], "Reflective"
        )
        with self.assertRaises(ValueError):
            check_census(
                pd.concat([f, f.assign(TYPE_1846="Lenticular")]),
                "a",
                "fresnel_conversion",
                1850,
            )

    def test_same_source_and_separate_anticipation(self):
        data = pd.DataFrame(
            dict(
                episode="first_lit",
                station_id="1",
                reference_id=list("abcdef"),
                relative_year=[-1, 0, 1, -8, 6, -4],
                distance_m=[10, 10, 10, 10, 10, 40000],
                source_id=list("aaabca"),
                cause_harmonized="stranding_or_grounding",
                precise_modern=True,
                stable_modern_state="open",
                is_day_mentioned=False,
                is_night_mentioned=False,
                has_fog_mention=False,
            )
        )
        out = screen(data)["first_lit"]["windows"][-1]
        self.assertEqual(
            (out["pre"], out["post"], out["both"], out["strict_both"]), (2, 2, 1, 0)
        )
        data.loc[3, "source_id"] = "a"
        self.assertEqual(screen(data)["first_lit"]["windows"][-1]["strict_both"], 1)


class EpisodeBundle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = DEST / "global"
        cls.s = pd.read_parquet(path / "stations.parquet")
        cls.x = pd.read_parquet(path / "event_claims.parquet").set_index(
            "event_id", verify_integrity=True
        )

    def test_projection_provenance(self):
        self.assertFalse(self.x.treatment_eligible.any())
        self.assertTrue(
            self.x.evidence_sha256.str.fullmatch("[0-9a-f]{64}").fillna(False).all()
        )
        self.assertFalse(
            {"evidence", "evidence_quote", "description_snippet"} & set(self.x.columns)
        )
        for kind, field in CANONICAL.items():
            s = self.s[self.s[field].notna()]
            e = self.x.loc[s[field + "_claim_id"]]
            self.assertTrue(e.event_type.eq(kind).all())
            self.assertEqual(s.station_id.tolist(), e.station_id.tolist())
            self.assertEqual(s[field].tolist(), e.event_year.tolist())
            self.assertFalse(s.code_conflict.any())
            self.assertTrue(s.date_license.notna().all())
        report = json.loads((DEST / "global/projection.json").read_text())
        self.assertEqual(report["dates"]["inception_audit"], comparison(self.s))

    def test_archive_grade_and_omissions(self):
        scots = self.x[self.x.source.eq("uk_nrs_nlc")]
        self.assertEqual(len(scots), 34)
        self.assertFalse(scots.chronicle_id.isin(["NLC38", "NLC47"]).any())
        self.assertTrue(scots.license.str.contains("Crown copyright").all())
        nz = self.x[self.x.source.eq("NZ Marine Department via Papers Past")]
        self.assertEqual(len(nz), 27)
        self.assertTrue(nz.raw_scope.eq("indexed_excerpt").all())
        self.assertTrue(nz.confidence.eq("indexed_only").all())
        self.assertFalse(self.x.license.str.startswith("Facts only").any())
        self.assertFalse(self.x.source.eq("Maritime New Zealand").any())
        self.assertFalse(self.x.exhibition_date.dropna().eq("").any())
        days = self.x[self.x.exhibition_date.notna()]
        self.assertTrue(
            pd.to_datetime(days.exhibition_date).dt.year.eq(days.event_year).all()
        )

    def test_source_rights_and_codes(self):
        review = pd.read_csv("research/validation/uscg_claim_rights.csv")
        blocked = review.loc[
            review.audit_finding.ne("no_third_party_credit_in_block"), "event_id"
        ]
        self.assertFalse(self.x.index.isin(blocked).any())
        h = self.x[self.x.station_id.eq("wd:Q7995888")]
        self.assertFalse(h.source.eq("uscg_historian_wayback").any())
        self.assertTrue(self.x.source.eq("nps_places").any())
        self.assertFalse(
            pd.read_parquet(DEST / "fabric/public.parquet").source.eq("historian").any()
        )
        side = pd.read_parquet(DEST / "separate/nearby/dated_claims.parquet")
        self.assertFalse(side.open_redistribution_ok.any())
        self.assertFalse(len(side.filter(regex="^evidence_").columns))
        c = pd.read_parquet(DEST / "global/code_conflicts.parquet")
        prefixes = c[c.review_basis.eq("reviewed_nga_different_admiralty_prefix")]
        self.assertEqual(len(prefixes), 45)
        self.assertTrue(prefixes.admiralty.isna().all())
        self.assertTrue(
            prefixes.admiralty_wd.str[1:].eq(prefixes.admiralty_aid.str[1:]).all()
        )
        stations = self.s.set_index("station_id")
        self.assertEqual(stations.at["wd:Q1034452", "count_id"], "nga:111-8872")
        self.assertFalse(stations.at["wd:Q1034452", "count_default"])
        self.assertTrue(stations.loc[prefixes.station_aid].code_conflict.all())
        self.assertTrue(stations.loc[prefixes.station_wd].code_conflict.all())
        self.assertTrue(pd.isna(stations.at["wd:Q5034949", "year_fresnel_upgrade"]))
        au = self.x[self.x.event_type.eq("catadioptric_change")]
        self.assertTrue(au.co_intervention_flags.str.contains("acetylene").any())

    def test_usa_prior_apparatus_and_location(self):
        self.assertTrue(
            self.x.raw_sha256.str.fullmatch("[0-9a-f]{64}").fillna(False).all()
        )
        sites = self.s.set_index("station_id")
        for key, kind in [
            ("wd:Q4286384", "predecessor_optic"),
            ("wd:Q7545272", "predecessor_optic"),
            ("wd:Q7797819", "multiple_towers_optic"),
            ("wd:Q5034856", "lens_change"),
            ("wd:Q4876463", "fresnel_installation"),
        ]:
            self.assertTrue(pd.isna(sites.at[key, "year_fresnel_upgrade"]))
            self.assertTrue(self.x[self.x.station_id.eq(key)].event_type.eq(kind).any())
        self.assertTrue(pd.isna(sites.at["wd:Q7195628", "year_first_lit"]))
        self.assertEqual(sites.at["wd:Q7195628", "year_fresnel_upgrade"], 1855)
        claim = self.x.loc[sites.at["wd:Q7195628", "year_fresnel_upgrade_claim_id"]]
        self.assertEqual(
            (claim.prior_optic_basis, claim.source_pdf_page),
            ("explicit_replacement", "370"),
        )
        self.assertEqual(sites.at["wd:Q7417304", "year_fresnel_upgrade"], 1857)
        self.assertTrue(
            self.x[self.x.station_id.eq("wd:Q7417304")]
            .exhibition_date.eq("1764-06-11")
            .any()
        )
        self.assertEqual(sites.at["wd:Q7995387", "year_first_lit"], 1855)
        self.assertTrue(pd.isna(sites.at["wd:Q7995387", "year_fresnel_upgrade"]))

    def test_rebuilding_and_prior_optics(self):
        sites = self.s.set_index("station_id")
        self.assertEqual(sites.at["wd:Q3378515", "year_first_lit"], 1858)
        self.assertTrue(pd.isna(sites.at["wd:Q3378515", "year_tower_built"]))
        self.assertEqual(sites.at["wd:Q3378238", "year_first_lit"], 1843)
        self.assertEqual(sites.at["wd:Q3378238", "p571"], 1838)
        self.assertEqual(sites.at["wd:Q199234", "year_fresnel_upgrade"], 1823)
        self.assertTrue(pd.isna(sites.at["wd:Q199234", "year_first_lit"]))
        self.assertTrue(pd.isna(sites.at["wd:Q3378564", "year_fresnel_upgrade"]))
        self.assertTrue(pd.isna(sites.at["wd:Q11069686", "year_first_lit"]))
        h = sites.at["wd:Q2508238", "year_fresnel_upgrade_claim_id"]
        self.assertEqual(self.x.at[h, "co_intervention_flags"], "height_change")

    def test_japanese_calendar_and_identity(self):
        r = pd.read_parquet(DEST / "separate/history/jcg.parquet").set_index(
            "number", verify_integrity=True
        )
        self.assertEqual(
            set(r.index[r.index.str.isdigit()]), {str(n) for n in range(1, 39)}
        )
        self.assertTrue(r[r.decision.eq("calendar_review")].lighting_date.isna().all())
        self.assertEqual(r.loc["8", "lighting_label"], "明治2年12月18日")
        self.assertEqual(r.loc["18", "decision"], "earlier_wooden_tower")
        self.assertEqual(r.loc["29", "decision"], "ambiguous_identity")
        sites = self.s.set_index("station_id")
        candidates = sites.loc[list(r.at["29", "candidate_entities"])]
        self.assertEqual(len(candidates), 2)
        self.assertEqual(candidates.count_id.nunique(), 1)
        self.assertEqual(candidates.count_default.sum(), 1)
        self.assertTrue(candidates.year_first_lit.isna().all())
        self.assertEqual(r.loc["4", "decision"], "code_conflict")
        self.assertEqual(int(r.in_history_page_6.sum()), 23)
        y = self.x.loc[self.x.source.eq("jp_jcg")].set_index(
            "station_id", verify_integrity=True
        )
        admitted = r[r.decision.eq("first_service")].set_index("candidate_station_id")
        self.assertEqual(len(y), 12)
        self.assertEqual(len(r), 50)
        self.assertEqual(y.exhibition_date.to_dict(), admitted.lighting_date.to_dict())
        self.assertEqual(
            y.evidence_sha256.to_dict(), admitted.evidence_sha256.to_dict()
        )
        self.assertTrue(admitted.review_sha256.str.fullmatch("[0-9a-f]{64}").all())
        self.assertTrue(
            admitted.review_url.str.startswith("https://www.kaiho.mlit.go.jp/").all()
        )
        self.assertEqual(y.at["wd:Q6059232", "exhibition_date"], "1874-11-15")
        self.assertEqual(y.at["wd:Q11379732", "exhibition_date"], "1929-11-20")
        self.assertEqual(r.at["16", "lighting_date"], "1873-04-01")
        for n in ("15", "16", "18"):
            sid = r.at[n, "candidate_station_id"]
            self.assertNotIn(sid, y.index)
            self.assertTrue(pd.isna(sites.at[sid, "year_first_lit"]))
            self.assertRegex(r.at[n, "earlier_service_sha256"], r"^[a-f0-9]{64}$")
        self.assertFalse(r.treatment_eligible.any())

    def test_cross_column_dates_rejected(self):
        from pipeline.japan import card

        words = [("1", 2, 12), ("姫崎灯台", 14, 11), ("明治28年12月10日点灯", 120, 30)]
        with self.assertRaises(ValueError):
            card(words, "姫埼灯台", 1, "明治28年12月10日")
        words[-1] = ("明治28年12月10日点灯", 14, 30)
        card(words, "姫埼灯台", 1, "明治28年12月10日")

    def test_scan_transcription(self):
        f = self.x[self.x.source.eq("fr_enpc")]
        self.assertEqual(len(f), 16)
        self.assertTrue(f.event_precision.eq("day").all())
        self.assertTrue(
            f.event_year.eq(pd.to_datetime(f.exhibition_date).dt.year).all()
        )
        self.assertEqual(
            f.set_index("station_id").at["wd:Q1364573", "exhibition_date"], "1836-01-01"
        )
        self.assertTrue(f.census_id.notna().all())

    def test_station_conversions_are_not_first_light_or_treatment(self):
        f = self.x[self.x.source.isin(["fr_enpc_optics", "fr_imprimerie_1861"])]
        self.assertEqual(
            f.event_type.value_counts().to_dict(),
            {"first_lit": 27, "fresnel_conversion": 5},
        )
        self.assertEqual(f.station_id.nunique(), 31)
        self.assertEqual(
            f.event_precision.value_counts().to_dict(), {"day": 31, "month": 1}
        )
        self.assertTrue(f.source_attribution.notna().all())
        self.assertTrue(
            f.scan_legacy_license.notna().eq(f.source.eq("fr_imprimerie_1861")).all()
        )
        self.assertFalse(
            set(f.columns) & {"raw_path", "supporting_sources", "evidence"}
        )
        changes = f[f.event_type.eq("fresnel_conversion")]
        self.assertTrue(changes.co_intervention_flags.notna().all())
        self.assertFalse(changes.treatment_eligible.any())
        sites = self.s.set_index("station_id").loc[changes.station_id]
        self.assertEqual(
            sites.year_fresnel_upgrade_claim_id.tolist(), changes.index.tolist()
        )
        self.assertEqual(
            sites.year_first_lit.dropna().to_dict(), {"wd:Q28374585": 1842}
        )
        self.assertEqual(sites.at["wd:Q28374585", "year_fresnel_upgrade"], 1856)
        row = changes.loc[sites.at["wd:Q3378477", "year_fresnel_upgrade_claim_id"]]
        self.assertEqual(row.exhibition_month, "1845-08")
        self.assertTrue(pd.isna(row.exhibition_date))
        self.assertEqual(row.census_ids, "1863_39|1863_40")

    def test_unreviewed_predecessor_does_not_bypass_missing_first_light(self):
        from pipeline.episodes import extend
        from pipeline.official_batches import french_lists
        from pipeline.sources import OUT

        rows, verified = french_lists({})
        first = rows[rows.station_id.eq("wd:Q3378477")].copy()
        sites = pd.read_parquet(OUT / "reference_055/global/stations.parquet")
        prior = pd.read_parquet(OUT / "reference_055/global/event_claims.parquet")
        extend(sites, prior, first)
        self.assertTrue(
            sites.loc[sites.station_id.eq("wd:Q3378477"), "year_fresnel_upgrade"]
            .isna()
            .all()
        )
        first["observed_period"] = "1845-13"
        with self.assertRaisesRegex(ValueError, "period"):
            extend(sites, prior, first, verified_replacements=verified)

    def test_support_and_rights(self):
        for group in ("maritime", "shom"):
            folder = DEST / "separate" / group
            report = json.loads((folder / "episode_support.json").read_text())
            data, pairs, context, events = [
                pd.read_parquet(folder / (k + ".parquet"))
                for k in (
                    "losses",
                    "station_losses",
                    "optical_context",
                    "episode_links",
                )
            ]
            self.assertEqual(
                sha(DEST / "global/stations.parquet"), report["stations_sha256"]
            )
            self.assertEqual(
                sha(folder / "episode_links.parquet"), report["links_sha256"]
            )
            self.assertFalse(report["estimable"])
            self.assertIsNone(report["estimate"])
            self.assertFalse(events.treatment_eligible.any())
            self.assertTrue(
                events.relative_year.eq(events.loss_year - events.episode_year).all()
            )
            self.assertTrue(events.claim_id.isin(self.x.index).all())
            self.assertFalse(
                events.duplicated(["station_id", "reference_id", "episode"]).any()
            )
            if group == "shom":
                self.assertEqual(set(data.license), {"CC-BY-SA-4.0"})
                self.assertEqual(set(data.source_id), {"fr_shom_wrecks"})
                self.assertTrue(
                    set(data.columns).isdisjoint({"lat", "lon", "description_snippet"})
                )
            else:
                self.assertFalse(data.source_id.eq("fr_shom_wrecks").any())
            pairs["year_first_lit"] = 1
            pairs["year_fresnel_upgrade"] = 1
            pd.testing.assert_frame_equal(events, panel(self.s, data, pairs, context))
            self.assertEqual(report["screen"], screen(events))
            with self.assertRaises(ValueError):
                panel(self.s, data, pairs, context.assign(historical_exposure=True))
