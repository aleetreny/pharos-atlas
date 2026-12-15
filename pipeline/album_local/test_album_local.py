"""Offline verification suite for album_local visual rescue layer (release 0.5.6).

Depends strictly on immutable release 0.5.6, validation tables, and the frozen
snapshots inside pipeline/album_local/ — never on mutable web/ state.
"""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

import duckdb
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .build import (
    AMBIGUOUS_LINK_STATUSES,
    AVAILABLE_SCHEMA,
    BROAD_P373_RE,
    DECISION_RANK,
    ELIGIBLE_LINK_STATUSES,
    build_all,
)
from .common import (
    ADMITTED_DECISIONS,
    ATTRIBUTION_COLS,
    COMMONS_P18,
    COMMONS_P373,
    DECISION_CODES,
    LINK_STATUS_CODES,
    LOCAL_OUT,
    MAX_CAMERA_GAP_M,
    PHOTO_EXTRA_DIR,
    PHOTO_OPTIONS_FIELDS,
    PKG,
    PROC_OUT,
    RELEASE,
    ROOT,
    THUMBS,
    VALIDATION,
    VISUAL_REASON_CODES,
    all_vetoed_thumb_sha256s,
    license_ok,
    license_ok_series,
    load_atlas_extra_exclusions,
    load_frozen_exclusions,
    load_prior_vetoes,
    load_recovery_057_sha1s,
    load_release_tables,
    load_thumb_meta,
    load_wikidata_categories,
    plain_text,
    read_csv_no_na,
    sha256_file,
    verify_release_anchors,
    web_credit_ok_row,
    web_url,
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

REQUIRED_WEB_CREDITS = {
    "station_id",
    "decision",
    "sha1",
    "thumb_sha256",
    "width",
    "height",
    "Restrictions",
    "Attribution",
    "LicenseUrl",
    "Artist",
    "descriptionurl",
    "url",
    "title",
    "thumburl",
    "LicenseShortName",
    "Credit",
    "UsageTerms",
}

_BUILD_ATLAS_LIC_RE = re.compile(
    r"^(CC BY(-SA)? [1-4]\.\d( [a-z-]+)?|CC0|Public domain)$", re.IGNORECASE
)


class TestAlbumLocal(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tables = load_release_tables()
        cls.stations = cls.tables["stations"]
        cls.assets = cls.tables["station_assets"]
        cls.heroes = cls.tables["heroes"]
        cls.triage = cls.tables["triage"]
        cls.shortlist = pd.read_parquet(RELEASE / "hybrid/shortlist.parquet")
        cls.frozen = load_frozen_exclusions()
        cls.ae_excl = load_atlas_extra_exclusions()
        cls.prior = load_prior_vetoes()
        cls.pe_all = pd.read_parquet(PHOTO_EXTRA_DIR / "reviewed_all.parquet")
        cls.avail = pd.read_parquet(PROC_OUT / "available.parquet")
        cls.amb = pd.read_parquet(PROC_OUT / "ambiguous_candidates.parquet")
        cls.rev = pd.read_parquet(PROC_OUT / "reviewed_all.parquet")
        cls.summary = json.loads((PROC_OUT / "summary.json").read_bytes())
        cls.manifest = json.loads((PROC_OUT / "manifest.json").read_bytes())
        cls.queue = read_csv_no_na(PKG / "queue.csv")
        cls.dec = read_csv_no_na(PKG / "decisions.csv")
        cls.la = read_csv_no_na(PKG / "link_audit.csv")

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
        self.assertFalse(self.manifest["is_hero"])
        self.assertFalse(self.manifest["is_strict_hero"])
        self.assertFalse(self.manifest["human_validated"])
        self.assertFalse(self.manifest["identity_confirmed"])
        self.assertTrue(self.manifest["not_for_navigation"])
        self.assertEqual(self.manifest["role"], "visual_complement_only")
        self.assertEqual(self.manifest["prior_vetoes_lifted"], 0)
        self.assertFalse(self.manifest["network_used"])
        self.assertFalse(self.manifest["modal_used"])
        self.assertEqual(self.manifest["max_camera_gap_m"], MAX_CAMERA_GAP_M)
        self.assertEqual(self.manifest["available_columns"], PHOTO_OPTIONS_FIELDS)

        for fname, meta in self.manifest["files"].items():
            p = PROC_OUT / fname
            self.assertEqual(p.stat().st_size, meta["bytes"], fname)
            self.assertEqual(sha256_file(p), meta["sha256"], fname)

        lines = (PROC_OUT / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
        recorded = dict(reversed(line.split("  ", 1)) for line in lines if line.strip())
        self.assertEqual(set(recorded.keys()), EXPECTED_FILES - {"SHA256SUMS"})
        for fname, digest in recorded.items():
            self.assertEqual(sha256_file(PROC_OUT / fname), digest, fname)

        for rel, digest in self.manifest["decision_inputs"].items():
            self.assertEqual(sha256_file(ROOT / rel), digest, rel)

    def test_03_frozen_csvs_and_prior_p001_p600_preserved(self) -> None:
        self.assertEqual(len(self.queue), 1355)
        self.assertEqual(len(self.dec), 1355)
        self.assertEqual(len(self.rev), 1355)
        self.assertEqual(set(self.dec.review_id), set(self.queue.review_id))
        self.assertEqual(set(self.rev.review_id), set(self.queue.review_id))
        self.assertTrue(self.dec.review_id.is_unique)
        self.assertTrue(self.dec.sha1.is_unique)
        self.assertTrue(self.dec.thumb_sha256.is_unique)
        self.assertTrue(self.dec.decision.isin(DECISION_CODES).all())
        self.assertTrue(self.dec.visual_reason.isin(VISUAL_REASON_CODES).all())
        self.assertTrue(self.la.link_status.isin(LINK_STATUS_CODES).all())

        # Verify P001-P600 pass1 votes from prior session were preserved untouched
        p600_ids = {f"P{i:03d}" for i in range(1, 601)}
        p600 = self.dec[self.dec.review_id.isin(p600_ids)]
        self.assertEqual(len(p600), 600)
        self.assertEqual(
            p600.pass1_code.value_counts().to_dict(),
            {"C": 271, "K": 139, "A": 95, "E": 84, "R": 11},
        )
        # Non-K pass1 votes in P001-P600 must carry directly into final decision
        code_map = {"E": "exterior", "C": "context", "A": "archive", "R": "reject"}
        non_k = p600[p600.pass1_code != "K"]
        self.assertTrue((non_k.zoom_inspected == "False").all())
        self.assertTrue((non_k.pass1_code.map(code_map) == non_k.decision).all())

        # Every K item must be zoomed and resolved
        k_rows = self.dec[self.dec.pass1_code == "K"]
        self.assertEqual(len(k_rows), 210)
        self.assertTrue((k_rows.zoom_inspected == "True").all())
        self.assertTrue(k_rows.pass2_code.isin({"E", "C", "A", "R"}).all())

        adm_rids = set(self.dec.loc[self.dec.decision != "reject", "review_id"])
        self.assertEqual(adm_rids, set(self.la.review_id))
        self.assertEqual(
            (self.rev.publish_bucket == "available").sum(), len(self.avail)
        )
        self.assertEqual(
            (self.rev.publish_bucket == "ambiguous_candidate").sum(), len(self.amb)
        )

    def test_04_available_schema_and_web_contract(self) -> None:
        schema = pq.read_schema(PROC_OUT / "available.parquet")
        self.assertEqual(schema.names, PHOTO_OPTIONS_FIELDS)
        self.assertTrue(REQUIRED_WEB_CREDITS.issubset(set(schema.names)))
        for field in AVAILABLE_SCHEMA:
            actual = schema.field(field.name)
            if pa.types.is_string(field.type):
                self.assertTrue(
                    pa.types.is_string(actual.type)
                    or pa.types.is_large_string(actual.type),
                    f"{field.name}: {actual.type}",
                )
            else:
                self.assertEqual(actual.type, field.type, field.name)

        self.assertEqual(len(self.avail), 760)
        self.assertTrue(self.avail.station_id.is_unique)
        self.assertTrue(self.avail.sha1.is_unique)
        self.assertTrue(self.avail.thumb_sha256.is_unique)
        self.assertTrue(self.avail.station_id.is_monotonic_increasing)
        self.assertTrue(self.avail.decision.isin(ADMITTED_DECISIONS).all())
        self.assertTrue(self.avail.origin.isin({"P18", "P373"}).all())
        self.assertTrue(self.avail.link_status.isin(ELIGIBLE_LINK_STATUSES).all())
        self.assertEqual(
            self.avail.decision.value_counts().to_dict(),
            {"context": 421, "archive": 233, "exterior": 106},
        )
        self.assertFalse(self.avail.is_hero.any())
        self.assertFalse(self.avail.human_validated.any())
        self.assertFalse(self.avail.fallback_p18.any())
        self.assertFalse(self.avail.identity_confirmed.any())
        self.assertTrue((self.avail.reviewer == "ai_agent_vision").all())
        self.assertTrue((self.avail.width > 0).all())
        self.assertTrue((self.avail.height > 0).all())
        self.assertTrue((self.avail.Restrictions.fillna("") == "").all())

        # Exact build_atlas.py credit() + photos_for() checks
        for row in self.avail.to_dict("records"):
            self.assertTrue(web_credit_ok_row(row), row["review_id"])
            page = web_url(row["descriptionurl"])
            lic = str(row["LicenseShortName"] or "")
            self.assertTrue(page.startswith("https://commons.wikimedia.org/"))
            self.assertRegex(lic, _BUILD_ATLAS_LIC_RE)
            lurl = web_url(row["LicenseUrl"])
            self.assertTrue(lurl or lic in ("CC0", "Public domain"), row["review_id"])
            by = plain_text(row["Attribution"]) or plain_text(row["Artist"])
            self.assertTrue(by, row["review_id"])
            thumb = web_url(row["thumburl"])
            self.assertTrue(
                thumb.startswith(
                    ("https://thumb.wikimedia.org/", "https://upload.wikimedia.org/")
                )
            )
            self.assertTrue(web_url(row["url"]).startswith("https://"))

        self.assertTrue(license_ok(self.avail).all())
        self.assertTrue(license_ok_series(self.avail).all())

        # Verify DuckDB queryability mirroring build_atlas.py
        con = duckdb.connect()
        cnt = con.execute(
            f"SELECT decision, count(*) FROM '{PROC_OUT / 'available.parquet'}' "
            "GROUP BY decision ORDER BY decision"
        ).fetchall()
        con.close()
        self.assertEqual(cnt, [("archive", 233), ("context", 421), ("exterior", 106)])

    def test_05_station_universe_and_zero_overlap_with_frozen_exclusions(self) -> None:
        st_cid = self.stations.set_index("station_id")["count_id"].to_dict()
        served_sids = (
            set(self.heroes.station_id)
            | set(self.shortlist.station_id)
            | self.frozen["web_photo_sids"]
            | self.frozen["photo_options_sids"]
        )
        served_cids = {st_cid[s] for s in served_sids if s in st_cid}
        hero_sha256s = {
            json.loads((THUMBS / f"{s}.img.meta.json").read_bytes())["sha256"]
            for s in self.heroes.sha1
            if (THUMBS / f"{s}.img.meta.json").exists()
        }
        r57 = load_recovery_057_sha1s()
        vetoed = set(self.prior["veto_reasons"])
        vetoed_256 = all_vetoed_thumb_sha256s(vetoed)

        excluded_sha1s = (
            vetoed
            | r57
            | set(self.heroes.sha1)
            | set(self.shortlist.sha1)
            | self.frozen["photo_options_sha1s"]
            | self.frozen["web_credit_sha1s"]
            | set(self.pe_all.sha1)
            | self.ae_excl["category_review_all_sha1s"]
            | self.ae_excl["distance_exclusion_sha1s"]
        )
        excluded_256 = (
            vetoed_256
            | hero_sha256s
            | self.frozen["photo_options_sha256s"]
            | set(self.pe_all.thumb_sha256.dropna())
        )

        # Also directly inspect every individual validation CSV for zero veto leak
        for fname in (
            "gallery.csv",
            "dated_alternatives.csv",
            "recovery_053.csv",
            "recovery_054.csv",
            "recovery_056.csv",
        ):
            vdf = pd.read_csv(VALIDATION / fname, dtype=str)
            bad = set(vdf.loc[vdf.decision != "no_obvious_defect", "sha1"])
            self.assertFalse(set(self.avail.sha1) & bad, fname)

        for name, df in (
            ("available", self.avail),
            ("ambiguous", self.amb),
            ("reviewed_all", self.rev),
        ):
            self.assertTrue(
                df.station_id.isin(self.frozen["target_sids"]).all(),
                f"{name} outside frozen target stations",
            )
            self.assertFalse(
                df.station_id.isin(served_sids).any(),
                f"{name} overlaps served station_id",
            )
            cids = {st_cid[s] for s in df.station_id}
            self.assertFalse(cids & served_cids, f"{name} overlaps served count_id")
            self.assertFalse(
                set(df.sha1) & excluded_sha1s, f"{name} overlaps excluded sha1"
            )
            self.assertFalse(
                set(df.thumb_sha256) & excluded_256,
                f"{name} overlaps excluded thumb_sha256",
            )

        avail_cids = [st_cid[s] for s in self.avail.station_id]
        self.assertEqual(len(avail_cids), len(set(avail_cids)))

    def test_06_identity_distance_and_tie_break(self) -> None:
        # Distance cap strictly enforced
        far = self.avail.camera_gap_m.gt(MAX_CAMERA_GAP_M).fillna(False)
        self.assertFalse(far.any())

        # Every available row has single QID across commons + commons_p373
        c18 = pd.read_parquet(COMMONS_P18, columns=["sha1", "qid"])
        c373 = pd.read_parquet(COMMONS_P373, columns=["sha1", "qid"])
        c_all = pd.concat([c18, c373], ignore_index=True)
        sub = c_all[c_all.sha1.isin(set(self.avail.sha1))]
        qcounts = sub.groupby("sha1").qid.nunique()
        self.assertTrue((qcounts == 1).all())

        # Every available P373 row has unshared, non-broad Wikidata category
        qid_cats, shared_cats, _ = load_wikidata_categories()
        for r in self.avail[self.avail.origin == "P373"].itertuples():
            self.assertEqual(r.link_status, "p373_title_corroborated")
            cats = qid_cats.get(str(r.qid), [])
            self.assertTrue(cats, f"No P373 category for {r.review_id}")
            self.assertFalse(any(c in shared_cats for c in cats), r.review_id)
            self.assertFalse(any(BROAD_P373_RE.search(c) for c in cats), r.review_id)

        # Ambiguous candidates excluded from available
        self.assertTrue(self.amb.link_status.isin(AMBIGUOUS_LINK_STATUSES).all())
        self.assertFalse(set(self.amb.sha1) & set(self.avail.sha1))

        # Verify deterministic tie-break among all eligible rows
        elig = self.rev[
            self.rev.decision.isin(ADMITTED_DECISIONS)
            & self.rev.link_status.isin(ELIGIBLE_LINK_STATUSES)
            & ~self.rev.far_camera_gap
        ].copy()
        link_rank = {
            "p18_direct_verified": 0,
            "p18_direct_generic_title": 1,
            "p373_title_corroborated": 2,
        }
        elig["_dr"] = elig.decision.map(DECISION_RANK)
        elig["_or"] = (elig.origin != "P18").astype(int)
        elig["_lr"] = elig.link_status.map(link_rank)
        elig["_nr"] = (~elig.has_prior_nod).astype(int)
        expected_winners = set(
            elig.sort_values(
                ["station_id", "_dr", "_or", "_lr", "_nr", "joint_score", "sha1"],
                ascending=[True, True, True, True, True, False, True],
            ).drop_duplicates("station_id", keep="first")["review_id"]
        )
        self.assertEqual(set(self.avail.review_id), expected_winners)

        # Verify specific replica/mismatch exclusions stay out of available
        for bad_rid in (
            "C040",
            "C043",
            "C073",
            "C092",
            "C135",
            "C158",
            "C253",
            "C353",
            "C391",
            "P266",
            "P634",
            "P725",
            "P731",
            "P757",
            "P783",
        ):
            self.assertNotIn(bad_rid, set(self.avail.review_id))

    def test_07_verbatim_commons_attribution_and_thumb_hashes(self) -> None:
        tr_idx = self.triage.set_index("sha1")
        for r in self.avail.itertuples():
            trow = tr_idx.loc[r.sha1]
            for col in ATTRIBUTION_COLS:
                if col == "Restrictions":
                    self.assertEqual(getattr(r, col), "")
                    continue
                av = getattr(r, col)
                tv = trow[col]
                if pd.isna(tv):
                    self.assertTrue(av is None or pd.isna(av), f"{r.review_id}.{col}")
                elif col in ("width", "height"):
                    self.assertEqual(int(av), int(tv), f"{r.review_id}.{col}")
                else:
                    self.assertEqual(str(av), str(tv), f"{r.review_id}.{col}")
            meta = load_thumb_meta(r.sha1)
            self.assertEqual(meta["thumb_sha256"], r.thumb_sha256)

    def test_08_deterministic_rebuild(self) -> None:
        LOCAL_OUT.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=LOCAL_OUT, prefix="_rebuild_test_") as td:
            td_path = Path(td)
            out = build_all(td_path)
            self.assertEqual(out["published_counts"]["available_rows"], len(self.avail))
            for fname in EXPECTED_FILES:
                self.assertEqual(
                    sha256_file(PROC_OUT / fname),
                    sha256_file(td_path / fname),
                    f"Non-deterministic output: {fname}",
                )


if __name__ == "__main__":
    unittest.main()
