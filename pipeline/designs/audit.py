"""Read-only inventory of historical support. Never infer zeros from a missing row."""

import gzip
import hashlib
import json
import re
from itertools import combinations, pairwise
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data/processed"
OUT = DATA / "designs"
STATES = ("day", "night")
KEY = ["source_volume_id", "pdf_page", "raw_ocr_line"]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Snapshot:
    """Hash all inputs and detect concurrent rebuilds before writing results."""

    def __init__(self):
        self.hashes = {}

    def record(self, path):
        self.hashes[str(path.relative_to(ROOT))] = sha(path)
        return path

    def read(self, name, columns=None):
        return pd.read_parquet(self.record(DATA / (name + ".parquet")), columns=columns)

    def verify(self):
        for relative, digest in self.hashes.items():
            if sha(ROOT / relative) != digest:
                raise ValueError(f"Input changed during audit: {relative}")

    def linked(self, name):
        suffix = "" if name.startswith("table65") else "_extracted"
        raw = self.read("archives/extracted/" + name + suffix)
        geo = self.read("archives/geocoded/" + name + "_geocoded")
        pd.testing.assert_frame_equal(raw, geo[raw.columns], check_exact=True)
        return geo


def usable_xy(df):
    return df.lat.between(-90, 90) & df.lon.between(-180, 180)


def fiscal_years(snapshot, volumes, a):
    """Read the fiscal cutoff directly from front matter, not the imprint date."""
    books = volumes[volumes.series.eq("uslss_annual_report")].set_index("volume_id")
    records = {}
    for volume, row in books.iterrows():
        path = DATA / f"archives/index/per_volume/{volume}_pages.jsonl.gz"
        with gzip.open(snapshot.record(path)) as lines:
            for _ in range(10):
                page = json.loads(next(lines))
                text = " ".join(page["text"].upper().split())
                match = re.search(r"FISCAL [A-Z]{4} ENDING JUNE 30, *(\d{4})", text)
                if match and ("OPERATIONS" in text or "ANNUAL REPORT" in text):
                    break
            else:
                raise ValueError(f"Check fiscal cover for {volume}")
        year = int(match[1])
        rows = a[a.source_volume_id.eq(volume)]
        dates = rows.event_month.between(1, 12)
        correct = rows.event_year.eq(year - rows.event_month.gt(6).astype(int))
        records[volume] = {
            "cover_pdf_page": page["pdf_page"],
            "fiscal_end": year,
            "target_year": int(row.target_year),
            "rows": len(rows),
            "month_known": int(dates.sum()),
            "outside_fiscal": int((dates & ~correct).sum()),
        }
    return records


def duplicate_screen(a, flags):
    """Near-identical USLSS passages. Never delete, merge or impute dates."""
    x = a.loc[a.series.eq("uslss_annual_report")].copy()
    x["text"] = x.raw_ocr_line.str.lower().str.replace("[^a-z0-9]", "", regex=True)
    x = x[x.text.str.len().ge(55)].dropna(subset=["event_month", "event_day"])
    pairs = []
    compared = 0
    for _, part in x.groupby(["event_month", "event_day"]):
        grams = {
            i: {s[k : k + 4] for k in range(len(s) - 3)} for i, s in part.text.items()
        }
        for i, j in combinations(grams, 2):
            compared += 1
            common = len(grams[i] & grams[j])
            score = common / (len(grams[i]) + len(grams[j]) - common)
            if score >= 0.70:
                pairs.append(
                    {
                        "left": flags.at[i, "snippet_sha256"],
                        "right": flags.at[j, "snippet_sha256"],
                        "volume_a": x.at[i, "source_volume_id"],
                        "volume_b": x.at[j, "source_volume_id"],
                        "page_a": int(x.at[i, "pdf_page"]),
                        "page_b": int(x.at[j, "pdf_page"]),
                        "year_a": int(x.at[i, "event_year"]),
                        "year_b": int(x.at[j, "event_year"]),
                        "jaccard": round(score, 6),
                    }
                )
    cross = [p for p in pairs if p["volume_a"] != p["volume_b"]]
    return {
        "input_rows": len(x),
        "compared_pairs": compared,
        "flagged_pairs": len(pairs),
        "between_volumes": sum(p["volume_a"] != p["volume_b"] for p in pairs),
        "conflicting_between_volumes": sum(p["year_a"] != p["year_b"] for p in cross),
        "high_similarity_between_volumes": sum(p["jaccard"] >= 0.90 for p in cross),
        "high_similarity_conflicts_between_volumes": sum(
            p["jaccard"] >= 0.90 and p["year_a"] != p["year_b"] for p in cross
        ),
        "conflicting_years": sum(p["year_a"] != p["year_b"] for p in pairs),
        "at_least_090": sum(p["jaccard"] >= 0.90 for p in pairs),
    }, pairs


def screens(a, fiscal):
    """Lexical *candidates* on the retained snippet. No labels are verified here."""
    if a.duplicated(KEY).any() or a[KEY].isna().any().any():
        raise ValueError("Reconcile duplicate/missing archive keys")
    date = pd.to_datetime(
        {"year": a.event_year, "month": a.event_month, "day": a.event_day},
        errors="coerce",
    ).notna()
    us = a.series.eq("uslss_annual_report")
    fy = a.source_volume_id.map({k: v["fiscal_end"] for k, v in fiscal.items()})
    if not fy.notna().equals(us):
        raise ValueError("Volume year mapping changed")
    in_window = ~us | (fy - a.event_month.gt(6).astype(int)).eq(a.event_year)
    xy = usable_xy(a)
    dms = xy & a.match_method.eq("printed_table_dms")
    if not dms.equals(a.printed_lat_wgs84.notna() & a.printed_lon_wgs84.notna()):
        raise ValueError("Recheck DMS sources")
    light = a.night_or_day_flag.isin(STATES)
    stranding = a.cause_or_nature.isin(
        [
            "stranded",
            "stranding",
            "aground",
            "grounded",
            "went ashore",
            "ran ashore",
            "struck a rock",
            "struck a shoal",
            "struck a reef",
            "struck bar",
        ]
    )
    text = a.raw_ocr_line.str.lower().str.replace(r"\s+", " ", regex=True)
    clear = text.str.contains(
        r"\b(?:clear (?:weather|sky|night|day|atmosphere)|weather (?:was |being |is )?clear|"
        r"(?:good|excellent) visibility)\b"
    )
    dense = text.str.contains(r"\b(?:dense|heavy|thick) fog\b")
    candidate = stranding & date & in_window & light
    labels = pd.DataFrame(
        {
            "xy": xy,
            "gazetteer": xy & ~dms,
            "printed_dms": dms,
            "populated_place": xy
            & a.matched_feature_code.str.startswith("PPL", na=False),
            "lighthouse_match": xy & a.matched_feature_code.eq("LTHSE"),
            "valid_calendar_date": date,
            "us_outside_fiscal": us & a.event_month.between(1, 12) & ~in_window,
            "day": a.night_or_day_flag.eq("day"),
            "night": a.night_or_day_flag.eq("night"),
            "twilight": a.night_or_day_flag.eq("twilight"),
            "unknown_light": a.night_or_day_flag.eq("unknown"),
            "light_and_xy": light & xy,
            "light_and_dms": light & dms,
            "cause_stranding": stranding,
            "default_cause": a.cause_or_nature.eq("wreck_or_stranding_assisted"),
            "fog_flag": a.fog_flag.eq(True),
            "parser_clear": a.weather_fog_wind.eq("clear"),
            "snippet_has_clear": text.str.contains(r"\bclear\b"),
            "snippet_went_clear": text.str.contains(r"\bwent clear\b"),
            "snippet_clear_weather": clear,
            "snippet_dense_fog": dense,
            "dated_stranding_light": candidate,
        }
    )
    for name, regime in {
        "clear_night": clear & ~a.fog_flag & ~dense & a.night_or_day_flag.eq("night"),
        "clear_day": clear & ~a.fog_flag & ~dense & a.night_or_day_flag.eq("day"),
        "dense_fog_night": dense & ~clear & a.night_or_day_flag.eq("night"),
    }.items():
        labels[name] = candidate & regime
        labels[name + "_xy"] = candidate & regime & xy
        labels[name + "_dms"] = candidate & regime & dms
    return labels


def eligibility(a, fiscal):
    labels = screens(a, fiscal)

    def totals(ix):
        s = labels.loc[ix]
        part = a.loc[ix]
        return {
            "rows": len(s),
            "volumes": int(part.source_volume_id.nunique()),
            "pages": len(part[KEY[:2]].drop_duplicates()),
            "distinct_snippets": int(part.raw_ocr_line.nunique()),
            "year_rows": part.event_year.value_counts().sort_index().to_dict(),
            "counts": s.sum().astype(int).to_dict(),
        }

    by_type = {name: totals(ix) for name, ix in a.groupby("record_type").groups.items()}
    if sum(d["rows"] for d in by_type.values()) != len(a):
        raise ValueError("Unassigned record type")
    fields = [
        "snippet_has_clear",
        "snippet_went_clear",
        "snippet_clear_weather",
        "night",
    ]
    clear = labels.loc[labels.parser_clear]
    report = {
        "unit": "extracted rows, not unique casualties",
        "all_rows": totals(a.index),
        "by_record_type": by_type,
        "among_parser_clear": dict(
            rows=len(clear),
            **clear[fields].sum().to_dict(),
            night_went_clear=int((clear.night & clear.snippet_went_clear).sum()),
        ),
    }
    # Row-level provenance with no public coordinates or raw copyrighted text.
    ids = a[KEY + ["record_type", "event_year"]].copy()
    ids["snippet_sha256"] = ids.pop("raw_ocr_line").map(
        lambda s: hashlib.sha256(s.encode()).hexdigest()
    )
    return report, pd.concat([ids, labels], axis=1)


def role_check(snapshot, a):
    """Model suggestions in a selected subset only. Never upgrade to ground truth."""
    from ..geocheck import PATH, MODEL, scored

    if not list(PATH.glob("role-*.json")):
        return {"status": "absent"}
    q = scored(snapshot)
    if (
        not pd.MultiIndex.from_frame(q[KEY])
        .isin(pd.MultiIndex.from_frame(a[KEY]))
        .all()
    ):
        raise ValueError("Geocheck passages do not match this snapshot")
    x = q.drop_duplicates("passage_key")
    loc = x.location.eq("B")
    complete = (
        loc & x.casualty.eq("B") & x.light.isin(["B", "C"]) & x.weather.isin(["B", "C"])
    )
    return {
        "unit": "distinct selected passage hashes, unvalidated predictions",
        "model": MODEL,
        "scoring_jobs": x.source_job.value_counts().to_dict(),
        "rows": len(q),
        "passages": len(x),
        "location_labels": x.location.value_counts().to_dict(),
        "site_wreck_light_weather": int(complete.sum()),
        "site_wreck_light_clear": int((complete & x.weather.eq("B")).sum()),
        "predicts_night_parser_unknown": int(
            (x.light.eq("B") & x.night_or_day_flag.eq("unknown")).sum()
        ),
        "clock_or_null_parser_night": int(
            (x.light.eq("A") & x.night_or_day_flag.eq("night")).sum()
        ),
    }


def chronology(table, a):
    """An optimistic country/year screen, not a local risk set or a spatial join."""
    country_years = {
        c.replace("UK", "GB"): set(g.event_year) for c, g in a.groupby("country")
    }
    out = {"rows": len(table), "tower_dates": int(table.year_tower_built.notna().sum())}
    for field in ["year_first_lit", "year_fresnel_upgrade"]:
        sub = table.loc[table[field].notna() & table[field].between(1825, 1913)]
        support = []
        for row in sub.itertuples():
            year = getattr(row, field)
            observed = country_years.get(row.country, set())
            pre = len(observed.intersection(range(year - 8, year)))
            post = len(observed.intersection(range(year + 1, year + 6)))
            support.append((pre, post))
        out[field] = {
            "nonmissing": int(table[field].notna().sum()),
            "in_1825_1913": len(sub),
            "country": sub.country.value_counts().to_dict(),
            "any_pre_and_post": sum(p > 0 and q > 0 for p, q in support),
            "all_8_pre_5_post": support.count((8, 5)),
        }
    return out


def range_summary(d):
    return {
        "n": len(d),
        "higher": int(d.gt(0).sum()),
        "lower": int(d.lt(0).sum()),
        "same": int(d.eq(0).sum()),
        "median_change_km": round(float(d.median()), 4) if len(d) else None,
    }


def french_ranges(snapshot):
    """Descriptive paired night-range changes. One source row per light and wave pair."""
    x = snapshot.read("national/flan_panel")
    directory = ROOT / "data/raw/national/flan"
    raw = pd.read_csv(snapshot.record(directory / "F-LAN_DATASET.csv"))
    snapshot.record(directory / "F-LAN_Codebook.rtf")
    intervals = snapshot.read("research_only/optic_intervals")
    waves = [1837, 1846, 1863, 1872]
    fields = ["ID_FLAN", "LATITUDE", "LONGITUDE"] + [
        template.format(y)
        for y in waves
        for template in [
            "TYPE_{}",
            "VISIBILITY_{}_KM",
            "HEIGHT_FROM_HIGH_SEA_LEVEL_M_{}",
        ]
    ]
    pd.testing.assert_frame_equal(
        x[fields], raw[fields], check_exact=True, check_dtype=False
    )
    unique = x.ID_FLAN.notna() & ~x.ID_FLAN.duplicated(keep=False)
    coord = x.LATITUDE.between(-90, 90) & x.LONGITUDE.between(-180, 180)
    report = {
        "unit": "F-LAN row-wave pairs, descriptive only",
        "rows": len(x),
        "nonunique_or_missing_id": int((~unique).sum()),
        "intervals": len(intervals),
        "shortest_interval_years": int(
            (intervals.to_inclusive - intervals.from_exclusive).min()
        ),
        "waves": {},
    }
    for lo, hi in pairwise(waves):
        early, late = [x[f"VISIBILITY_{y}_KM"] for y in (lo, hi)]
        h0, h1 = [x[f"HEIGHT_FROM_HIGH_SEA_LEVEL_M_{y}"] for y in (lo, hi)]
        frame = {}
        for label in ["Lenticular", "Reflective"]:
            base = x[f"TYPE_{lo}"].eq("Reflective") & x[f"TYPE_{hi}"].eq(label)
            valid = base & unique & coord & early.gt(0) & late.gt(0)
            fixed = valid & h0.gt(0) & h1.eq(h0)
            if label == "Lenticular":
                expected = intervals.query(
                    "from_exclusive == @lo and to_inclusive == @hi"
                )
                if set(expected.row_id) != {"FLAN-" + str(i) for i in x.index[base]}:
                    raise ValueError("Inconsistent source row interval IDs")

            frame[label] = {
                "raw_pairs": int(base.sum()),
                "valid": range_summary(late[valid] - early[valid]),
                "same_height": range_summary(late[fixed] - early[fixed]),
            }
        report["waves"][f"{lo}-{hi}"] = frame
    return report


def inventory(snapshot, a):
    checks = snapshot.read("archives/validation/arithmetic_validation_checks")
    exact = checks.computed_sum.eq(checks.printed_total)
    if not exact.equals(checks.exact_match):
        raise ValueError("Arithmetic indicator does not agree with recomputed equality")
    b = snapshot.read("archives/extracted/uk_bot_annual_series")
    t = snapshot.linked("table65_us_stranding_places")
    f = snapshot.linked("lighthouses_fresnel")
    station = snapshot.read("global/stations")
    national = snapshot.read("national/stations")
    lenses = snapshot.read("national/uslhs_fresnel_lenses")
    nps = snapshot.read("history/nps_inventory")
    hatteras = json.loads(snapshot.record(DATA / "history/nps.json").read_text())[
        "hatteras"
    ]
    pilot = snapshot.read("optics/pilot/batch-00000/views", ["kind", "light_id"])
    world = snapshot.read("world/selection")
    candidates = snapshot.read("world/candidates", ["source", "record_id"])
    if not world.record_id.isin(candidates.record_id).all():
        raise ValueError("Optical selection is stale")
    optical = {
        "world_candidates": len(world),
        "selected_lights": int(world.reason.eq("eligible").sum()),
        "sources": candidates.source.value_counts().to_dict(),
        "pilot_shadow_lights": int(
            pilot.loc[pilot.kind.eq("shadow"), "light_id"].nunique()
        ),
        "historical_boundaries_verified": False,
    }
    if (DATA / "world/footprints.parquet").exists():
        grids = snapshot.read("world/optics")
        footprints = snapshot.read("world/footprints")
        terrain = grids.status.eq("terrain_only_direction_unknown")
        solved = grids[terrain | grids.status.isin(["visible", "no_visible_footprint"])]
        shadows = footprints.loc[footprints.kind.eq("shadow"), "light_id"]
        if (
            solved.light_id.duplicated().any()
            or not shadows.isin(solved.light_id).all()
            or footprints.loc[footprints.kind.ne("shadow"), "light_id"]
            .isin(grids.loc[terrain, "light_id"])
            .any()
        ):
            raise ValueError("Ambiguous modern optical IDs")
        sites = solved.loc[solved.light_id.isin(shadows), "station_id"]
        optical.update(
            grids=len(solved),
            terrain_only=int(terrain.sum()),
            shadow_light_ids=int(shadows.nunique()),
            shadow_stations=int(sites.nunique()),
            shadow_stations_with_fresnel_date=int(
                (
                    station.station_id.isin(sites)
                    & station.year_fresnel_upgrade.notna()
                ).sum()
            ),
        )
    return {
        "arithmetic": {
            "checks": len(checks),
            "exact": int(exact.sum()),
            "pilot_checks": int(checks.in_pilot_100.sum()),
            "pilot_exact": int((exact & checks.in_pilot_100).sum()),
        },
        "annual_uk": {
            k: {
                "rows": len(g),
                "years": int(g.year.nunique()),
                "conflicting_vessel_totals": int(
                    (g.groupby("year").total_vessels.nunique() > 1).sum()
                ),
            }
            for k, g in b.groupby("table_kind")
        },
        "table65_us_aggregates": {"rows": len(t), "xy": int(usable_xy(t).sum())},
        "historical_light_mentions": {
            "rows": len(f),
            "geocoded": int(usable_xy(f).sum()),
            "dioptric": int(f.optical_system.eq("fresnel_dioptric").sum()),
            "refitted_or_rebuilt": int(f.year_refitted_or_rebuilt.notna().sum()),
            "establishment": int(f.year_established.notna().sum()),
            "board_volumes": sorted(
                f.loc[f.series.eq("us_lighthouse_board"), "target_year"].unique()
            ),
        },
        "stations_global": chronology(station, a),
        "stations_national": chronology(national, a),
        "us_lens_inventory": {
            "rows": len(lenses),
            "manufacture_field": int(lenses.year_made_raw.notna().sum()),
        },
        "nps_inventory": {
            "rows": len(nps),
            "establishment": int(nps.year_station_established.notna().sum()),
            "original_optic": int(nps.year_original_optic.notna().sum()),
            "hatteras": hatteras,
        },
        "optical_layer": optical,
    }


def gate():
    # Deliberate fail-closed decision. Even adding columns to an existing file
    # cannot establish provenance, historical validity or an assignment mechanism.
    common = [
        "events_not_deduplicated_and_validated",
        "incident_locations_not_validated",
        "regime_at_event_not_validated",
        "no_covered_zero_cells",
        "no_cell_year_regime_traffic",
        "no_verified_comparison_blocks",
    ]
    specific = {
        "ddd": [
            "no_validated_first_light_link",
            "fog_signal_and_daymark_changes_unresolved",
        ],
        "shadow": [
            "no_historical_optical_boundary",
            "no_position_error_bound",
            "no_route_or_depth_continuity_audit",
        ],
        "fresnel": [
            "no_validated_same_tower_conversion_link",
            "no_assignment_timing_evidence",
            "no_exclusion_of_other_works",
        ],
    }
    return {
        design: {
            "status": "blocked",
            "eligible_verified_blocks": 0,
            "estimate": None,
            "blockers": common + reasons,
        }
        for design, reasons in specific.items()
    }


def main():
    snapshot = Snapshot()
    volumes = snapshot.read("archives/index/volume_index_summary")
    a = snapshot.linked("casualties")
    if not a.source_volume_id.isin(volumes.volume_id).all():
        raise ValueError("Unindexed source volume")
    fiscal = fiscal_years(snapshot, volumes, a)
    rows, flags = eligibility(a, fiscal)
    duplicates, pairs = duplicate_screen(a, flags)
    report = {
        "origin": "observational_audit_only",
        "publishable": False,
        "designs": gate(),
        "casualty_rows": rows,
        "uslss_covers": fiscal,
        "uslss_near_duplicates": duplicates,
        "selected_passages": role_check(snapshot, a),
        "layers": inventory(snapshot, a),
        "descriptive_ranges": french_ranges(snapshot),
        "inputs_sha256": snapshot.hashes,
    }
    snapshot.verify()
    OUT.mkdir(parents=True, exist_ok=True)
    flags.to_parquet(OUT / "row_screens.parquet", index=False)
    (OUT / "candidate_pairs.json").write_text(
        json.dumps(pairs, indent=2, allow_nan=False) + "\n"
    )
    report["outputs_sha256"] = {
        name: sha(OUT / name)
        for name in ["row_screens.parquet", "candidate_pairs.json"]
    }
    (OUT / "eligibility.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    print(
        "Historical estimates blocked.", rows["all_rows"]["rows"], "rows.", duplicates
    )


if __name__ == "__main__":
    main()
