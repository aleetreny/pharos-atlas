"""Automated integrity, traceability, cutoff, and anti-conflation tests for canada_inquiries."""

from __future__ import annotations

import csv
import hashlib
import json
import unittest
from datetime import date
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = REPO_ROOT / "data" / "raw" / "canada_inquiries"
PROC_DIR = REPO_ROOT / "data" / "processed" / "canada_inquiries"
LOCAL_DIR = REPO_ROOT / "_local" / "canada_inquiries"

ALLOWED_SOURCE_IDS = {
    "ca_marine_1909_p21",
    "ca_marine_1910_p21",
    "ca_marine_1911_p21",
    "ca_marine_1912_p21",
    "ca_marine_1913_p21",
    "ca_marine_1914_p21",
    "ca_marine_1915_p21",
}
EXPECTED_INV_COUNTS = {
    "ca_marine_1909_p21": 22,
    "ca_marine_1910_p21": 25,
    "ca_marine_1911_p21": 33,
    "ca_marine_1912_p21": 42,
    "ca_marine_1913_p21": 56,
    "ca_marine_1914_p21": 50,
    "ca_marine_1915_p21": 38,
}
CUTOFF_DATE_ISO = "1913-12-31"
MAX_NEW_BYTES = 650_000_000


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class TestCanadaInquiries(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.raw_manifest = json.loads((RAW_DIR / "raw_manifest.json").read_text(encoding="utf-8"))
        cls.art_manifest = json.loads((PROC_DIR / "artifacts_manifest.json").read_text(encoding="utf-8"))
        cls.summary = json.loads((PROC_DIR / "summary.json").read_text(encoding="utf-8"))
        cls.inv_all = pd.read_parquet(PROC_DIR / "ca_inquiries_all.parquet")
        cls.inv_le = pd.read_parquet(PROC_DIR / "ca_inquiries_le1913.parquet")
        cls.inv_ex = pd.read_parquet(PROC_DIR / "ca_inquiries_excluded_post1913_or_ambiguous.parquet")
        cls.priority = pd.read_parquet(PROC_DIR / "ca_priority_strandings_and_time_light_fog.parquet")
        cls.wr_all = pd.read_parquet(PROC_DIR / "ca_wrecks_register_all.parquet")
        cls.wr_clean = pd.read_parquet(PROC_DIR / "ca_wrecks_register_clean.parquet")
        cls.wr_flag = pd.read_csv(PROC_DIR / "ca_wrecks_register_flagged_review.csv")
        cls.recon = pd.read_csv(PROC_DIR / "reconciliation_totals.csv")
        cls.grids = json.loads((LOCAL_DIR / "col_grid_index.json").read_text(encoding="utf-8"))

    def test_download_budget_and_no_duplication(self) -> None:
        vol_files = sorted(p for p in (RAW_DIR / "volumes").rglob("*") if p.is_file())
        self.assertEqual(len(vol_files), 28)
        total_bytes = sum(p.stat().st_size for p in vol_files)
        self.assertLessEqual(total_bytes, MAX_NEW_BYTES)
        self.assertEqual(total_bytes, 258_215_626)
        self.assertTrue(self.raw_manifest["robots_check"]["download_allowed"])
        self.assertEqual(self.raw_manifest["archives_overlap_count"], 0)
        self.assertEqual(self.raw_manifest["files_ok"], 28)
        # Ensure zero filenames copied from data/raw/inquiries/volumes/<ia>/
        prior_dir = REPO_ROOT / "data" / "raw" / "inquiries" / "volumes"
        for p in vol_files:
            ia = p.parent.name
            self.assertFalse((prior_dir / ia / p.name).exists(), f"Duplicate of prior inquiries file: {p}")
        # Verify robots.txt hash
        rb = self.raw_manifest["robots_check"]
        self.assertEqual(_sha256(REPO_ROOT / rb["path"]), rb["sha256"])

    def test_raw_manifest_volume_sha256_and_rights(self) -> None:
        self.assertEqual(len(self.raw_manifest["volumes"]), 7)
        checked_files = 0
        for v in self.raw_manifest["volumes"]:
            self.assertIn(v["source_id"], ALLOWED_SOURCE_IDS)
            self.assertFalse(v["ia_access_restricted"])
            self.assertIsNone(v["ia_licenseurl_observed"])
            self.assertEqual(v["rights_class"], "public_domain_ca_crown_expired")
            # Locate newly downloaded files list inside each volume entry
            fentries = v.get("new_files") or v.get("files") or v.get("downloaded_files") or []
            if isinstance(fentries, dict):
                fentries = list(fentries.values())
            for fe in fentries:
                rel = fe.get("path") or fe.get("local_rel_path") or fe.get("local_path")
                if rel and fe.get("sha256"):
                    fp = REPO_ROOT / rel
                    self.assertTrue(fp.exists(), f"Missing raw file: {fp}")
                    self.assertEqual(_sha256(fp), fe["sha256"], f"SHA-256 mismatch: {fp}")
                    checked_files += 1
        self.assertEqual(checked_files, 28, "Expected SHA-256 verification of all 28 downloaded IA files")

    def test_artifacts_manifest_sha256_and_rows(self) -> None:
        arts = self.art_manifest["artifacts"]
        self.assertGreaterEqual(len(arts), 18)
        listed_names = set()
        for a in arts:
            fp = REPO_ROOT / a["rel_path"]
            self.assertTrue(fp.exists(), f"Missing artifact: {fp}")
            self.assertEqual(fp.stat().st_size, a["bytes"], f"Size mismatch: {fp}")
            self.assertEqual(_sha256(fp), a["sha256"], f"SHA-256 mismatch: {fp}")
            listed_names.add(fp.name)
            if fp.suffix == ".parquet":
                self.assertEqual(len(pd.read_parquet(fp)), a["row_count"])
            elif fp.suffix == ".csv":
                with fp.open("r", encoding="utf-8", newline="") as f:
                    self.assertEqual(max(0, sum(1 for _ in csv.reader(f)) - 1), a["row_count"])
        disk_names = {p.name for p in PROC_DIR.iterdir() if p.is_file() and p.name != "artifacts_manifest.json"}
        self.assertEqual(listed_names, disk_names)

    def test_column_grids_all_ok(self) -> None:
        self.assertEqual(len(self.grids), 86)
        for g in self.grids:
            self.assertTrue(g["grid"]["status"].startswith("ok"), f"Low-confidence grid: {g['source_id']} p{g['pdf_page']}")

    def test_inquiry_exact_counts_and_uniqueness(self) -> None:
        self.assertEqual(len(self.inv_all), 266)
        counts = self.inv_all["source_id"].value_counts().to_dict()
        self.assertEqual(counts, EXPECTED_INV_COUNTS)
        self.assertEqual(len(self.inv_le) + len(self.inv_ex), len(self.inv_all))
        self.assertEqual(len(self.inv_le), 258)
        self.assertEqual(len(self.inv_ex), 8)
        self.assertTrue(self.inv_all["record_uid"].is_unique)
        self.assertTrue(self.inv_all["record_sha256"].is_unique)
        self.assertTrue(set(self.inv_all["source_id"]).issubset(ALLOWED_SOURCE_IDS))
        # Zero cross-reference rows in ca_inquiries_le1913
        self.assertFalse(self.inv_le["is_cross_reference_row"].any())

    def test_strict_1913_cutoff(self) -> None:
        for df, name in ((self.inv_le, "inv_le1913"), (self.wr_all, "wrecks_all"), (self.priority, "priority")):
            if "incident_year" in df.columns:
                yrs = df["incident_year"].dropna()
                self.assertTrue((yrs <= 1913).all(), f"{name} contains incident_year > 1913")
                self.assertTrue((yrs >= 1906).all(), f"{name} contains incident_year < 1906")
            if "incident_date_iso" in df.columns:
                isos = df["incident_date_iso"].dropna()
                self.assertTrue((isos <= CUTOFF_DATE_ISO).all(), f"{name} contains incident_date_iso > 1913-12-31")
                for s in isos:
                    date.fromisoformat(str(s))
            if "candidate_years" in df.columns:
                cands = df["candidate_years"].dropna().astype(str)
                self.assertFalse(cands.str.contains("1914").any(), f"{name} contains cutoff-straddling 1914 candidate")
        # Verify the 3 known post-1913 1915-volume cases are isolated in inv_ex
        post = self.inv_ex[self.inv_ex["exclusion_reason"] == "post_1913"]
        self.assertEqual(len(post), 3)
        self.assertTrue(set(post["incident_date_iso"]).issubset({"1914-01-13", "1914-02-03", "1914-03-17"}))
        # Verify Mastodon (Jan 28, 1913; inquiry April 25, 1913) stayed in-window
        mast = self.inv_le[self.inv_le["record_uid"] == "ca_marine_1915_p21:inq:019"]
        self.assertEqual(len(mast), 1)
        self.assertEqual(mast.iloc[0]["incident_date_iso"], "1913-01-28")
        # Verify 5 cross-refs isolated
        xref = self.inv_ex[self.inv_ex["exclusion_reason"] == "cross_reference_row_see_under_parent"]
        self.assertEqual(len(xref), 5)

    def test_wrecks_integrity_and_bounds(self) -> None:
        self.assertEqual(len(self.wr_all), 861)
        self.assertEqual(len(self.wr_clean) + len(self.wr_flag), len(self.wr_all))
        self.assertTrue(self.wr_all["record_uid"].is_unique)
        self.assertTrue(self.wr_all["record_sha256"].is_unique)
        self.assertTrue(set(self.wr_all["source_id"]).issubset({"ca_marine_1913_p21", "ca_marine_1914_p21", "ca_marine_1915_p21"}))
        self.assertEqual(int(self.wr_all["is_printed_duplicate_row"].sum()), 1)
        # No fuzzy month allowed to populate incident_month or incident_date_iso
        fz = self.wr_all[self.wr_all["incident_month_ocr_fuzzy_candidate"].notna()]
        self.assertGreater(len(fz), 100)
        self.assertTrue(fz["incident_month"].isna().all())
        self.assertTrue(fz["incident_date_iso"].isna().all())
        # Non-negative bounds & no null-as-zero fills on tonnage/lives/loss
        tons = self.wr_all["register_tonnage_num"].dropna()
        self.assertTrue(((tons > 0) & (tons <= 25000)).all())
        lives = self.wr_all["lives_lost_num"].dropna()
        self.assertTrue(((lives > 0) & (lives <= 500)).all())
        self.assertGreater(self.wr_all["lives_lost_num"].isna().sum(), 800, "Blank lives_lost must stay NULL, not 0")
        losses = self.wr_all["loss_total_usd"].dropna()
        self.assertTrue(((losses >= 0) & (losses <= 5_000_000)).all())
        # Verify the 2 '$->8' trap rows were NOT inflated by $8,000
        trap1 = self.wr_all[self.wr_all["remarks_or_loss_raw"].fillna("").str.contains("C. 8500", regex=False)]
        self.assertTrue(trap1["loss_total_usd"].isna().all())
        trap2 = self.wr_all[self.wr_all["remarks_or_loss_raw"].fillna("").str.contains("Cargo, 8500", regex=False)]
        self.assertTrue(trap2["loss_total_usd"].isna().all())
        # Valid coordinate bounds
        lats = self.wr_all["incident_lat_printed"].dropna()
        lons = self.wr_all["incident_lon_printed"].dropna()
        self.assertEqual(len(lats), len(lons))
        self.assertTrue(((lats >= -90) & (lats <= 90)).all())
        self.assertTrue(((lons >= -180) & (lons <= 180)).all())
        # 0 time/light/vis rows in the 11-col register
        self.assertEqual(int(self.wr_all["incident_time_local_raw"].notna().sum()), 0)
        self.assertEqual(int(self.wr_all["light_regime_explicit"].notna().sum()), 0)
        self.assertEqual(int(self.wr_all["visibility_explicit"].notna().sum()), 0)
        # Verify 1913 Princess Adelaide '191025' missing-decimal tonnage is rejected as NULL
        pa = self.wr_all[(self.wr_all["source_id"] == "ca_marine_1913_p21") & (self.wr_all["pdf_page"] == 215) & (self.wr_all["tonnage_raw"] == "191025")]
        self.assertEqual(len(pa), 1)
        self.assertTrue(pd.isna(pa.iloc[0]["register_tonnage_num"]))

    def test_traceability_fields(self) -> None:
        for _, r in self.inv_all.iterrows():
            self.assertGreaterEqual(int(r["pdf_page_start"]), 1)
            self.assertEqual(int(r["scandata_leaf_start"]), int(r["pdf_page_start"]) - 1)
            self.assertTrue(str(r["ia_details_url"]).startswith("https://archive.org/details/"))
            self.assertEqual(len(str(r["source_pdf_sha256"])), 64)
        for _, r in self.wr_all.iterrows():
            self.assertGreaterEqual(int(r["pdf_page"]), 1)
            self.assertEqual(int(r["scandata_leaf"]), int(r["pdf_page"]) - 1)
            self.assertTrue(str(r["ia_details_url"]).startswith("https://archive.org/details/"))
            self.assertEqual(len(str(r["source_pdf_sha256"])), 64)

    def test_anti_conflation_guards(self) -> None:
        by_uid = self.inv_all.set_index("record_uid")
        # 1. Separate event vs deliberation text columns exist
        for col in ("event_text_raw", "inquiry_procedure_text_raw", "deliberation_finding_text_raw"):
            self.assertIn(col, self.inv_all.columns)
        # 2. Dusk, B.C. must NOT trigger twilight/dusk
        dusk = by_uid.loc["ca_marine_1913_p21:inq:053"]
        self.assertTrue(pd.isna(dusk["light_regime_explicit"]))
        # 3. 1910 place names ('McKays Beach', 'Red Island Reefs', 'Baldwins Reefs') must NOT trigger stranding
        for uid in ("ca_marine_1910_p21:inq:015", "ca_marine_1910_p21:inq:022", "ca_marine_1910_p21:inq:025"):
            self.assertTrue(pd.isna(by_uid.loc[uid]["cause_harmonized"]), f"False stranding on {uid}")
        # 4. 1909 Montrose: month unprinted, 12:18 p.m., thick_fog
        mon = by_uid.loc["ca_marine_1909_p21:inq:002"]
        self.assertTrue(pd.isna(mon["incident_month"]))
        self.assertEqual(mon["incident_time_24h"], "12:18")
        self.assertEqual(mon["visibility_explicit"], "thick_fog")
        # 5. 1909 Lurline: printed Oct 25 vs 26 conflict -> day NULL, daylight in event, clear in finding
        lur = by_uid.loc["ca_marine_1909_p21:inq:003"]
        self.assertTrue(pd.isna(lur["incident_day"]))
        self.assertEqual(lur["light_regime_explicit"], "daylight")
        self.assertEqual(lur["light_text_origin"], "event_statement")
        self.assertEqual(lur["visibility_explicit"], "clear")
        self.assertEqual(lur["visibility_text_origin"], "finding_statement")
        # 6. 1909 Montreal: 8 p.m. is refloating -> time NULL; darkness approaching != night
        mtl = by_uid.loc["ca_marine_1909_p21:inq:004"]
        self.assertTrue(pd.isna(mtl["incident_time_24h"]))
        self.assertEqual(mtl["light_regime_explicit"], "approaching_darkness_or_dusk")
        self.assertEqual(mtl["light_text_origin"], "finding_statement")
        # 7. 1909 Yarmouth: lead-cast 4.37/4.43 -> NOT stored as impact time
        yar = by_uid.loc["ca_marine_1909_p21:inq:007"]
        self.assertTrue(pd.isna(yar["incident_time_24h"]))
        # 8. 1909 Mount Temple: snow squall -> fog_explicit_flag NULL (not conflated with fog!)
        mt = by_uid.loc["ca_marine_1909_p21:inq:006"]
        self.assertEqual(mt["incident_time_24h"], "02:44")
        self.assertEqual(mt["clock_period_bucket"], "morning_clock_only")
        self.assertTrue(pd.isna(mt["fog_explicit_flag"]))
        # 9. 1909 Kildona: visibility described 2h10m before impact, fog_explicit_flag NULL
        kil = by_uid.loc["ca_marine_1909_p21:inq:008"]
        self.assertEqual(kil["incident_time_24h"], "08:40")
        self.assertEqual(kil["visibility_explicit"], "hazy_on_land_prior_to_impact")
        self.assertTrue(pd.isna(kil["fog_explicit_flag"]))
        # 10. 1909 Senlac & Rosalind: dense_fog (hypothetical 'clear' masked)
        sen = by_uid.loc["ca_marine_1909_p21:inq:015"]
        self.assertEqual(sen["visibility_explicit"], "dense_fog")
        self.assertTrue(bool(sen["fog_explicit_flag"]))
        # 11. 1909 Prince George: 7:30 a.m. deck arrival NOT stored as collision time
        pg = by_uid.loc["ca_marine_1909_p21:inq:016"]
        self.assertTrue(pd.isna(pg["incident_time_24h"]))
        self.assertEqual(pg["visibility_explicit"], "fog")
        # 12. 1909 Cassandra: averted near-collision
        cas = by_uid.loc["ca_marine_1909_p21:inq:012"]
        self.assertEqual(cas["cause_harmonized"], "navigation_rule_contravention_no_collision")
        # 13. Fog-equipment-only rows must NOT set visibility_explicit or fog_explicit_flag
        for uid in ("ca_marine_1909_p21:inq:011", "ca_marine_1914_p21:inq:011"):
            row = by_uid.loc[uid]
            self.assertTrue(bool(row["fog_equipment_only_flag"]))
            self.assertTrue(pd.isna(row["visibility_explicit"]))
            self.assertTrue(pd.isna(row["fog_explicit_flag"]))
        # 14. 1915 Kenora: smoke obscuring range lights -> NOT fog
        ken = by_uid.loc["ca_marine_1915_p21:inq:015"]
        self.assertEqual(ken["visibility_explicit"], "smoke_obscuring_lights")
        self.assertFalse(bool(ken["fog_explicit_flag"]))
        self.assertEqual(ken["visibility_text_origin"], "finding_statement")
        # 15. 1914 A. W. Perry & Earl Grey: dense fog originates strictly in finding_statement
        for uid in ("ca_marine_1914_p21:inq:001", "ca_marine_1914_p21:inq:018"):
            row = by_uid.loc[uid]
            self.assertEqual(row["visibility_text_origin"], "finding_statement")
        # 16. 1914 & 1915 inquiry_actions reconcile exactly against cover letters (58 and 33)
        r14 = self.recon[(self.recon["source_id"] == "ca_marine_1914_p21") & (self.recon["category"] == "investigations")].iloc[0]
        r15 = self.recon[(self.recon["source_id"] == "ca_marine_1915_p21") & (self.recon["category"] == "investigations")].iloc[0]
        self.assertEqual(r14["delta_extracted_minus_printed"], 0)
        self.assertEqual(r15["delta_extracted_minus_printed"], 0)

    def test_col9_lives_audit_totals(self) -> None:
        # 1913 sea-going: Col 9 verified = 13, dedup Col 8+9 = 36
        w13s = self.wr_all[(self.wr_all["source_id"] == "ca_marine_1913_p21") & (self.wr_all["table_scope"] == "sea_going")]
        self.assertEqual(int(w13s["lives_lost_col9_verified"].sum()), 13)
        self.assertEqual(int(w13s["lives_lost_num"].sum()), 36)
        # 1914: 41 sea-going (incl. printer anomaly Silver Leaf 21) + 28 inland
        w14s = self.wr_all[(self.wr_all["source_id"] == "ca_marine_1914_p21") & (self.wr_all["table_scope"] == "sea_going")]
        w14i = self.wr_all[(self.wr_all["source_id"] == "ca_marine_1914_p21") & (self.wr_all["table_scope"] == "inland_waters")]
        self.assertEqual(int(w14s["lives_lost_num"].sum()), 41)
        self.assertEqual(int(w14i["lives_lost_num"].sum()), 28)
        # 1915: 72 sea-going + 110 inland = 182
        w15s = self.wr_all[(self.wr_all["source_id"] == "ca_marine_1915_p21") & (self.wr_all["table_scope"] == "sea_going")]
        w15i = self.wr_all[(self.wr_all["source_id"] == "ca_marine_1915_p21") & (self.wr_all["table_scope"] == "inland_waters")]
        self.assertEqual(int(w15s["lives_lost_num"].sum()), 72)
        self.assertEqual(int(w15i["lives_lost_num"].sum()), 110)


if __name__ == "__main__":
    unittest.main()
