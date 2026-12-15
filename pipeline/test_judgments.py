import json
import unittest

import pandas as pd

from pipeline.judgments import FIELDS, locate, texts, ROOT, digest
from pipeline.case_index import catalogue, classify, SOURCE, verify


class InquiryTests(unittest.TestCase):
    def test_exact_span(self):
        answers = dict.fromkeys(FIELDS)
        answers.update(impact="hit  the bar", place="Rock", light="dark", weather="Fog")
        t = "Off Church Rock, the rock was darkened. She hit the bar in fog off Rock."
        result = locate(json.dumps(answers), t)
        k, i, j = result["impact"]
        self.assertEqual((k, t[i:j]), ("literal", "hit the bar"))
        self.assertEqual(result["place"][0], "multiple")
        self.assertEqual(result["clock"][0], "unknown")
        self.assertEqual(result["light"][0], "unverified")
        self.assertEqual(result["weather"][0], "unverified")

    def test_malformed_rejected(self):
        valid = json.dumps(dict.fromkeys(FIELDS))
        for raw in ("null", "", "[]", "{}", valid[:-1] + ',"impact":null}'):
            self.assertTrue(
                all(s == "invalid_json" for s, _, _ in locate(raw, "test").values())
            )

    def test_terms_without_inference(self):
        for value in (
            "clear of land",
            "no fog",
            "not clear",
            "fog and haze",
            "snow",
            "thickened",
        ):
            self.assertIsNone(classify("weather", value))
        self.assertIsNone(classify("light", "2 a.m."))
        self.assertEqual(classify("light", "a dark night"), "night")
        self.assertEqual(classify("weather", "thick weather"), "thick")

    def test_clock_and_date_review(self):
        d = catalogue(pd.read_parquet(SOURCE)).set_index("record_uid")
        self.assertTrue(d.loc["uk_bot_rothery_1882#181", "clock_misattributed"])
        self.assertTrue(d.loc["uk_bot_rothery_1882#025", "clock_interval"])
        self.assertTrue(d.loc["uk_bot_titanic_1912#001", "weather_from_prior_message"])
        self.assertTrue(d.loc["nm_1884_v53#0211", "coordinate_suspect"])
        self.assertTrue(d.loc["nm_1880_v49#0192", "review_chronology"])
        self.assertFalse(d.causal_eligible.any())

    def test_abstain_and_exact_options(self):
        from pipeline.evidence import candidates
        from pipeline.case_index import ranking

        text = "At noon the ship struck a reef in fog."
        choices = candidates(text)
        self.assertEqual(len(choices["weather"]), 1)
        output = {f: [1.0] + [0.0] * len(v) for f, v in choices.items() if v}
        output["weather"] = [0.0, 1.0]
        rows = {r[0]: r[1:] for r in ranking(text, output)}
        self.assertEqual(rows["impact"][0], "unknown")
        self.assertEqual(rows["light"][0], "no_candidate")
        self.assertEqual(rows["weather"][0], "literal")
        self.assertEqual(text[slice(*rows["weather"][1:3])], "fog")
        output["weather"] = [0.0, 0.0]
        self.assertFalse(any(r[1] == "literal" for r in ranking(text, output)))
        for bad in ([0.0], [0.0, float("nan")]):
            output["weather"] = bad
            with self.assertRaises(ValueError):
                list(ranking(text, output))

    def test_grounding(self):
        verify(ROOT)
        t = texts()
        s = pd.read_parquet(ROOT / "spans.parquet")
        self.assertEqual(set(t), set(s.record_uid))
        self.assertEqual(set(s.field), set(FIELDS))
        self.assertTrue(s.start.notna().equals(s.status.eq("literal")))
        for r in s.itertuples():
            body = t[r.record_uid]
            self.assertEqual(r.text_sha256, digest(body))
            if r.status == "literal":
                self.assertEqual(digest(body[r.start : r.end]), r.quote_sha256)
        self.assertEqual(
            set(s[s.pilot].record_uid) & set(s[~s.pilot].record_uid), set()
        )

    def test_split_and_missed_events(self):
        d = pd.read_parquet(ROOT / "readings.parquet").set_index("record_uid")
        a = pd.read_parquet(ROOT / "supplements.parquet")
        self.assertEqual(d.primary_record.sum(), 187)
        self.assertEqual(d.evaluation.sum(), 175)
        self.assertFalse(d[d.pilot].evaluation.any())
        self.assertFalse(d.loc[d.duplicate_of.dropna()].evaluation.any())
        self.assertTrue(d.loc[d.primary_stranding.eq("1"), "place"].notna().all())
        self.assertFalse(d.causal_eligible.any() or a.causal_eligible.any())
        self.assertTrue(a.record_uid.isin(d.index).all())
        self.assertEqual(
            a[a.light.eq("night") & a.visibility.eq("clear")].ship.tolist(),
            ["Aros Bay"],
        )
        self.assertFalse(a.supplement_id.isin(d.index).any())

    def test_wrong_page_and_unsupported_clock(self):
        from pipeline.reading import check_quotes, agreement

        d = pd.DataFrame(
            [dict(record_uid="id", evidence_pages="1|2", evidence="A […] B")]
        )
        self.assertEqual(check_quotes(d, {1: "A", 2: "B"}, {"id": (1, 2)}), 2)
        with self.assertRaises(ValueError):
            check_quotes(d, {2: "A", 1: "B"}, {"id": (1, 2)})
        stats = agreement(
            pd.Series(["A", "A", None, None]), pd.Series(["A", "B", "B", None])
        )
        self.assertEqual(
            [stats[k] for k in ("exact", "conflicts", "unsupported")], [1, 1, 1]
        )
        self.assertEqual(stats["matched_f1"], 0.4)

    def test_place_is_not_position_or_clock_inferred_light(self):
        d = pd.read_parquet(ROOT / "anchors.parquet")
        self.assertEqual(len(d), 89)
        self.assertEqual(d.reference_lat.notna().sum(), 42)
        self.assertFalse(d.position_observed.any() or d.causal_eligible.any())
        self.assertTrue(d.historical_exposure.isna().all())
        self.assertTrue(d.reference_lat.notna().equals(d.scope.ne("unresolved")))
        self.assertFalse(d.episode_id.duplicated().any())
        stable = None
        for delta in [30, 60, 90]:
            k = f"solar_{delta}min"
            tested = (
                d.event_time_local.notna()
                & d.reference_lat.notna()
                & d.event_date_iso.notna()
            )
            self.assertTrue(d[k].ne("not_evaluated").equals(tested))
            mask = d[k].isin(["sun_above_horizon", "sun_below_minus_6"])
            if stable is not None:
                self.assertTrue(d.loc[mask, k].equals(stable[mask]))
            stable = d[k]
        s = d[d.episode_id.str.endswith("#131")].iloc[0]
        self.assertEqual(
            (s.light, s.visibility, s.solar_60min, s.solar_90min),
            ("unknown", "fog", "sun_below_minus_6", "sensitive_or_twilight"),
        )

    def test_vessel_pairs_and_location_conflicts(self):
        from pipeline.inquiry_overlap import names

        self.assertEqual(names("HELVETIA, S.S. and FANNY"), ["helvetia", "fanny"])
        self.assertEqual(names("Alexandra (SS)"), ["alexandra"])
        self.assertEqual(names(None), [])
        d = pd.read_parquet(ROOT / "coincidences.parquet")
        self.assertFalse(d.identity_confirmed.any() or d.causal_eligible.any())
        self.assertEqual(len(d), 14)
        self.assertEqual(d.episode_id.nunique(), 11)
        self.assertEqual(
            d[d.review_reason.eq("incompatible_locations")].loss_uid.tolist(),
            ["ie_nms_wiid:W09383"],
        )
        self.assertEqual(d[d.episode_id.str.endswith("#105")].loss_uid.nunique(), 2)

    def test_calendar_boundaries(self):
        from pipeline.maritime_screen import calendar_precision

        rows = pd.DataFrame(
            dict(
                loss_year=[1900, 1880, 1876, 1878, 1880],
                loss_month=[2, 2, 11, 12, 6],
                loss_day=[29, 29, 31, 31, 31],
                loss_date_precision="day",
            )
        )
        result = calendar_precision(rows)
        self.assertEqual(
            result.invalid_calendar_date.tolist(), [True, False, True, False, True]
        )
        self.assertEqual(result.reported_loss_day.dropna().tolist(), [29, 31, 31])
        self.assertEqual(result.loss_day.dropna().tolist(), [29, 31])
        self.assertTrue(result[result.invalid_calendar_date].loss_month.isna().all())
        self.assertTrue(rows.loss_day.notna().all())
