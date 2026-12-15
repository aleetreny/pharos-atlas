"""Verification suite for photo_extra visual complement layer (release 0.5.6)."""

from __future__ import annotations

import json
import unittest

import duckdb
import pandas as pd
from PIL import Image

from .common import (
    ATTRIBUTION_COLS,
    COMMONS_P18,
    COMMONS_P373,
    DECISION_CODES,
    LINK_STATUS_CODES,
    PKG,
    PROC_OUT,
    RELEASE,
    THUMBS,
    VALIDATION,
    all_vetoed_thumb_sha256s,
    license_ok_series,
    load_prior_vetoes,
    load_recovery_057_sha1s,
    load_release_tables,
    sha256_file,
    verify_release_anchors,
)

EXPECTED_FILES = {
    "NOTICE.txt",
    "SHA256SUMS",
    "ambiguous_candidates.parquet",
    "available.parquet",
    "manifest.json",
    "reviewed_all.parquet",
    "summary.json",
}


class TestPhotoExtra(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tables = load_release_tables()
        cls.stations = cls.tables["stations"]
        cls.assets = cls.tables["station_assets"]
        cls.heroes = cls.tables["heroes"]
        cls.triage = cls.tables["triage"]
        cls.shortlist = pd.read_parquet(RELEASE / "hybrid/shortlist.parquet")
        cls.avail = pd.read_parquet(PROC_OUT / "available.parquet")
        cls.amb = pd.read_parquet(PROC_OUT / "ambiguous_candidates.parquet")
        cls.rev = pd.read_parquet(PROC_OUT / "reviewed_all.parquet")
        cls.summary = json.loads((PROC_OUT / "summary.json").read_bytes())
        cls.manifest = json.loads((PROC_OUT / "manifest.json").read_bytes())
        cls.prior = load_prior_vetoes()
        cls.map_assets = cls.assets[
            cls.assets.count_default & cls.assets.has_coordinates
        ]
        cls.map_ids = set(cls.map_assets.station_id)

    def test_01_release_056_untouched(self) -> None:
        anchors = verify_release_anchors()
        self.assertEqual(
            anchors["data/processed/release/SHA256SUMS"],
            self.manifest["release_056_sha256sums"],
        )
        self.assertEqual(
            anchors["data/processed/release/manifest.json"],
            self.manifest["release_056_manifest_sha256"],
        )
        self.assertEqual(
            anchors["data/processed/release/hybrid/triage.parquet"],
            self.manifest["release_056_triage_sha256"],
        )

    def test_02_output_files_manifest_and_sha256sums(self) -> None:
        present = {p.name for p in PROC_OUT.iterdir() if p.is_file()}
        self.assertEqual(present, EXPECTED_FILES)
        self.assertFalse(self.manifest["release_ready"])
        self.assertFalse(self.manifest["is_strict_hero"])
        self.assertFalse(self.manifest["human_validated"])
        self.assertTrue(self.manifest["not_for_navigation"])
        self.assertEqual(self.manifest["role"], "visual_complement_only")
        self.assertEqual(self.manifest["prior_vetoes_lifted"], 0)
        self.assertFalse(self.manifest["network_used"])
        self.assertFalse(self.manifest["modal_used"])

        for fname, meta in self.manifest["files"].items():
            p = PROC_OUT / fname
            self.assertEqual(p.stat().st_size, meta["bytes"], fname)
            self.assertEqual(sha256_file(p), meta["sha256"], fname)

        lines = (PROC_OUT / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
        recorded = dict(reversed(line.split("  ", 1)) for line in lines if line.strip())
        self.assertEqual(set(recorded.keys()), EXPECTED_FILES - {"SHA256SUMS"})
        for fname, digest in recorded.items():
            self.assertEqual(sha256_file(PROC_OUT / fname), digest, fname)

    def test_03_reviewed_all_matches_frozen_csvs(self) -> None:
        q = pd.read_csv(PKG / "queue.csv", dtype=str, keep_default_na=False)
        d = pd.read_csv(PKG / "decisions.csv", dtype=str, keep_default_na=False)
        la = pd.read_csv(PKG / "link_audit.csv", dtype=str, keep_default_na=False)
        self.assertEqual(len(self.rev), 1086)
        self.assertEqual(set(self.rev.review_id), set(q.review_id))
        self.assertEqual(set(self.rev.review_id), set(d.review_id))
        self.assertTrue(self.rev.review_id.is_unique)
        self.assertTrue(self.rev.sha1.is_unique)
        self.assertTrue(self.rev.visual_decision.isin(DECISION_CODES).all())
        nod_rids = set(
            self.rev.loc[self.rev.visual_decision == "no_obvious_defect", "review_id"]
        )
        self.assertEqual(nod_rids, set(la.review_id))
        self.assertTrue(
            self.rev.loc[self.rev.review_id.isin(nod_rids), "link_status"]
            .isin(LINK_STATUS_CODES)
            .all()
        )
        self.assertEqual(
            (self.rev.publish_bucket == "available").sum(), len(self.avail)
        )
        self.assertEqual(
            (self.rev.publish_bucket == "ambiguous_candidate").sum(), len(self.amb)
        )

    def test_04_station_universe_uniqueness_and_disjointness(self) -> None:
        hero_stations = set(self.heroes.station_id)
        hero_count_ids = set(
            self.heroes[["station_id"]]
            .merge(self.stations[["station_id", "count_id"]], on="station_id")
            .count_id
        )
        for name, df in (
            ("available", self.avail),
            ("ambiguous", self.amb),
            ("reviewed_all", self.rev),
        ):
            self.assertTrue(df.count_default.all(), f"{name} has count_default=False")
            self.assertTrue(
                df.has_coordinates.all(), f"{name} has has_coordinates=False"
            )
            self.assertTrue(
                df.station_id.isin(self.map_ids).all(),
                f"{name} outside mapped stations",
            )
            self.assertFalse(
                df.station_id.isin(hero_stations).any(),
                f"{name} overlaps hero station_id",
            )
            self.assertFalse(
                df.count_id.isin(hero_count_ids).any(), f"{name} overlaps hero count_id"
            )
            self.assertFalse(
                df.sha1.isin(set(self.shortlist.sha1)).any(),
                f"{name} overlaps shortlist sha1",
            )
            self.assertFalse(
                df.station_id.isin(set(self.shortlist.station_id)).any(),
                f"{name} overlaps shortlist station_id",
            )

        for name, df in (("available", self.avail), ("ambiguous", self.amb)):
            self.assertTrue(df.station_id.is_unique, f"{name} duplicate station_id")
            self.assertTrue(df.count_id.is_unique, f"{name} duplicate count_id")
            self.assertTrue(df.sha1.is_unique, f"{name} duplicate sha1")
            self.assertTrue(df.thumb_sha256.is_unique, f"{name} duplicate thumb_sha256")
            self.assertTrue(df.title.is_unique, f"{name} duplicate title")

        self.assertFalse(set(self.avail.station_id) & set(self.amb.station_id))
        self.assertFalse(set(self.avail.sha1) & set(self.amb.sha1))
        self.assertFalse(set(self.avail.thumb_sha256) & set(self.amb.thumb_sha256))

    def test_05_zero_lifted_prior_vetoes_sha1_and_sha256(self) -> None:
        veto_sha1s = set(self.prior["veto_reasons"].keys())
        self.assertEqual(len(veto_sha1s), 1448)
        veto_sha256s = all_vetoed_thumb_sha256s(veto_sha1s)

        for name, df in (("available", self.avail), ("ambiguous", self.amb)):
            self.assertFalse(set(df.sha1) & veto_sha1s, f"{name} leaked vetoed sha1")
            self.assertFalse(
                set(df.thumb_sha256) & veto_sha256s,
                f"{name} leaked vetoed thumb_sha256",
            )

        vetoed_rev = self.rev[self.rev.sha1.isin(veto_sha1s)]
        self.assertEqual(len(vetoed_rev), 11)
        self.assertTrue((vetoed_rev.publish_bucket == "prior_veto_excluded").all())
        self.assertTrue((vetoed_rev.visual_decision != "no_obvious_defect").all())
        self.assertTrue(
            (~self.rev.has_prior_veto & self.rev.thumb_sha256.isin(veto_sha256s)).sum()
            == 0
        )

        # Spot-check every single one of the 10 validation CSVs independently
        published_sha1s = set(self.avail.sha1) | set(self.amb.sha1)
        for fname in (
            "gallery.csv",
            "dated_alternatives.csv",
            "recovery_053.csv",
            "recovery_054.csv",
            "recovery_056.csv",
        ):
            df = pd.read_csv(VALIDATION / fname, dtype=str)
            bad = set(df.loc[df.decision != "no_obvious_defect", "sha1"])
            self.assertFalse(published_sha1s & bad, f"Leaked veto from {fname}")
        for fname, col in (
            ("triage_development.csv", "commons_sha1"),
            ("photo_review.csv", "sha1"),
            ("fine_review.csv", "sha1"),
        ):
            df = pd.read_csv(VALIDATION / fname)
            bad = set(
                df.loc[(df.exterior_candidate == 0) | (df.visibly_monochrome == 1), col]
            )
            self.assertFalse(published_sha1s & bad, f"Leaked veto from {fname}")
        bp = pd.read_csv(VALIDATION / "blind_pairs.csv")
        bph = pd.read_csv(VALIDATION / "blind_photo.csv")
        bt = pd.read_csv(VALIDATION / "blind_tint.csv")
        m = bp.merge(bph, left_on="photo_id", right_on="case").merge(
            bt, left_on="tint_id", right_on="case"
        )
        bad_bp = set(
            m.loc[
                (m.exterior_candidate == 0)
                | (m.visibly_monochrome == 1)
                | (m.colour_evident == 0),
                "sha1",
            ]
        )
        self.assertFalse(
            published_sha1s & bad_bp,
            "Leaked veto from blind_pairs/blind_photo/blind_tint",
        )

    def test_06_zero_recovery_057_overlap(self) -> None:
        r57 = load_recovery_057_sha1s()
        for name, df in (
            ("reviewed_all", self.rev),
            ("available", self.avail),
            ("ambiguous", self.amb),
        ):
            self.assertFalse(set(df.sha1) & r57, f"{name} overlaps recovery_057")

    def test_07_fallback_p18_partition_and_guard_flags(self) -> None:
        fb_map = self.triage[
            self.triage.fallback_p18 & self.triage.station_id.isin(self.map_ids)
        ]
        self.assertEqual(len(fb_map), 277)
        self.assertEqual(
            set(self.rev.loc[self.rev.fallback_p18, "sha1"]), set(fb_map.sha1)
        )
        fb_stations = set(fb_map.station_id)

        # No fallback_p18 station may ever be labeled new_*
        fb_in_avail = self.avail[self.avail.station_id.isin(fb_stations)]
        self.assertTrue(
            (fb_in_avail.gain_class == "fallback_p18_visually_validated").all()
        )
        self.assertFalse(fb_in_avail.is_truly_new_station.any())
        non_fb_avail = self.avail[~self.avail.station_id.isin(fb_stations)]
        self.assertTrue(
            non_fb_avail.gain_class.isin(
                ["new_p18_direct", "new_p373_title_corroborated"]
            ).all()
        )
        self.assertTrue(non_fb_avail.is_truly_new_station.all())

        # Guard flags
        for name, df in (("available", self.avail), ("ambiguous", self.amb)):
            self.assertTrue((df.role == "visual_complement_only").all(), name)
            self.assertFalse(df.is_strict_hero.any(), name)
            self.assertFalse(df.human_validated.any(), name)
            self.assertTrue((df.reviewer_kind == "ai_agent_vision").all(), name)
            self.assertTrue(
                (df.link_reviewer_kind == "ai_agent_metadata_audit").all(), name
            )
            self.assertTrue((df.visual_decision == "no_obvious_defect").all(), name)
            self.assertTrue(df.zoom_inspected.all(), name)
            self.assertTrue((df.pil_mode == "RGB").all(), name)
            self.assertTrue((df.subject_note != "").all(), name)

        # Link-status & P373 strictness
        self.assertTrue(
            self.avail.link_status.isin(
                [
                    "p18_direct_verified",
                    "p18_direct_generic_title",
                    "p373_title_corroborated",
                ]
            ).all()
        )
        p373_av = self.avail[self.avail.origin == "P373"]
        self.assertTrue(p373_av.category_only.all())
        self.assertTrue((p373_av.link_status == "p373_title_corroborated").all())
        self.assertFalse(p373_av.wikidata_p373_any_shared.any())
        self.assertTrue((p373_av.gain_class == "new_p373_title_corroborated").all())

        self.assertTrue(
            self.amb.link_status.isin(
                ["p18_direct_mismatch_or_risk", "p373_ambiguous_identity"]
            ).all()
        )
        self.assertTrue(
            (self.amb.candidate_status == "held_ambiguous_do_not_auto_display").all()
        )
        self.assertTrue((self.amb.ambiguity_reason.str.len() > 0).all())

    def test_08_verbatim_attribution_single_qid_and_disk_hashes(self) -> None:
        tr = self.triage.set_index("sha1")
        for name, df in (("available", self.avail), ("ambiguous", self.amb)):
            self.assertTrue(df.license_complete.all(), name)
            self.assertTrue(license_ok_series(df).all(), name)
            sub_tr = tr.loc[df.sha1]
            for col in ATTRIBUTION_COLS:
                left = df[col].fillna("").astype(str).tolist()
                right = sub_tr[col].fillna("").astype(str).tolist()
                self.assertEqual(
                    left, right, f"{name}.{col} differs from triage.parquet"
                )

        # Single-QID across commons.parquet + commons_p373.parquet for all published files
        pub = pd.concat(
            [self.avail[["sha1", "qid"]], self.amb[["sha1", "qid"]]], ignore_index=True
        )
        c18 = pd.read_parquet(COMMONS_P18, columns=["sha1", "qid"])
        c373 = pd.read_parquet(COMMONS_P373, columns=["sha1", "qid"])
        c_all = pd.concat(
            [c18[c18.sha1.isin(set(pub.sha1))], c373[c373.sha1.isin(set(pub.sha1))]],
            ignore_index=True,
        )
        for r in pub.itertuples(index=False):
            qids = set(c_all.loc[c_all.sha1 == r.sha1, "qid"].astype(str))
            self.assertEqual(qids, {r.qid}, f"Multi/mismatch QID for {r.sha1}")

        # Verify actual on-disk thumbnail bytes, SHA-256, .img.meta.json, and PIL mode for every published row
        for r in pd.concat(
            [
                self.avail[
                    ["sha1", "thumb_sha256", "thumb_bytes", "thumb_relpath", "pil_mode"]
                ],
                self.amb[
                    ["sha1", "thumb_sha256", "thumb_bytes", "thumb_relpath", "pil_mode"]
                ],
            ],
            ignore_index=True,
        ).itertuples(index=False):
            img_p = THUMBS / f"{r.sha1}.img"
            meta_p = THUMBS / f"{r.sha1}.img.meta.json"
            self.assertEqual(r.thumb_relpath, f"data/raw/commons/thumbs/{r.sha1}.img")
            self.assertTrue(img_p.exists() and meta_p.exists(), r.sha1)
            self.assertEqual(img_p.stat().st_size, int(r.thumb_bytes), r.sha1)
            self.assertEqual(sha256_file(img_p), r.thumb_sha256, r.sha1)
            meta = json.loads(meta_p.read_bytes())
            self.assertEqual(meta["sha256"], r.thumb_sha256, r.sha1)
            with Image.open(img_p) as im:
                self.assertEqual(im.mode, r.pil_mode, r.sha1)

    def test_09_namibia_na_string_preserved(self) -> None:
        # Pelican Point Lighthouse (wd:Q13035757) is in Namibia (ISO-2 'NA')
        r_rev = self.rev[self.rev.station_id == "wd:Q13035757"]
        self.assertGreaterEqual(len(r_rev), 1)
        self.assertTrue((r_rev.country == "NA").all())
        r_amb = self.amb[self.amb.station_id == "wd:Q13035757"]
        self.assertEqual(len(r_amb), 1)
        self.assertEqual(r_amb.country.iloc[0], "NA")
        # Confirm country matches stations.parquet null-for-null across all reviewed_all
        st_c = self.stations.set_index("station_id").loc[self.rev.station_id, "country"]
        self.assertEqual(
            self.rev.country.fillna("<NULL>").tolist(),
            st_c.fillna("<NULL>").tolist(),
        )

    def test_10_summary_matches_parquet_and_duckdb_join(self) -> None:
        pc = self.summary["published_counts"]
        self.assertEqual(pc["available_rows"], len(self.avail))
        self.assertEqual(pc["ambiguous_candidates_rows"], len(self.amb))
        self.assertEqual(
            pc["available_truly_new_stations"],
            int(self.avail.is_truly_new_station.sum()),
        )
        self.assertEqual(sum(pc["available_by_gain_class"].values()), len(self.avail))
        self.assertEqual(sum(pc["available_by_link_status"].values()), len(self.avail))
        self.assertEqual(sum(pc["available_by_license"].values()), len(self.avail))
        self.assertEqual(
            sum(self.summary["review_counts"]["publish_bucket_counts"].values()), 1086
        )

        con = duckdb.connect(str(RELEASE / "pharos.duckdb"), read_only=True)
        try:
            avail_path = str(PROC_OUT / "available.parquet")
            amb_path = str(PROC_OUT / "ambiguous_candidates.parquet")
            n_join, n_dist, n_hero_ov, n_strict, n_human = con.execute(
                f"""
                SELECT
                    COUNT(*),
                    COUNT(DISTINCT a.station_id),
                    SUM(CASE WHEN h.station_id IS NOT NULL THEN 1 ELSE 0 END),
                    SUM(CASE WHEN a.is_strict_hero THEN 1 ELSE 0 END),
                    SUM(CASE WHEN a.human_validated THEN 1 ELSE 0 END)
                FROM read_parquet('{avail_path}') AS a
                JOIN counted_stations AS s USING (station_id)
                JOIN station_assets AS sa USING (station_id)
                LEFT JOIN heroes AS h USING (station_id)
                WHERE s.has_coordinates AND sa.count_default AND sa.has_coordinates
                """
            ).fetchone()
            self.assertEqual(n_join, len(self.avail))
            self.assertEqual(n_dist, len(self.avail))
            self.assertEqual(n_hero_ov, 0)
            self.assertEqual(n_strict, 0)
            self.assertEqual(n_human, 0)

            n_combined = con.execute(
                f"""
                SELECT COUNT(DISTINCT sa.station_id)
                FROM station_assets AS sa
                LEFT JOIN heroes AS h USING (station_id)
                LEFT JOIN read_parquet('{avail_path}') AS a USING (station_id)
                WHERE sa.count_default AND sa.has_coordinates
                  AND (h.station_id IS NOT NULL OR a.station_id IS NOT NULL)
                """
            ).fetchone()[0]
            self.assertEqual(
                n_combined,
                self.summary["coverage_gain_mapped"][
                    "hero_056_plus_all_available_validated"
                ],
            )

            n_amb_join = con.execute(
                f"""
                SELECT COUNT(*)
                FROM read_parquet('{amb_path}') AS c
                JOIN counted_stations AS s USING (station_id)
                WHERE s.has_coordinates
                """
            ).fetchone()[0]
            self.assertEqual(n_amb_join, len(self.amb))
        finally:
            con.close()


if __name__ == "__main__":
    unittest.main()
