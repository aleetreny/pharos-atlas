"""Run from repository root with python -m pipeline.fabric.build. No network or GPU."""

import json
import platform
import re
from collections import Counter
from pathlib import Path

import pandas as pd
import pyarrow

from pipeline.sources import sha, write
from . import inventory, sources
from .rules import adjudicate, ancestors

OUT = Path("data/processed/fabric")
FINE = Path("research/validation")
DIMS = ("material", "structural_system", "style")
CONFLICTS = {"conflicting_values", "check_material_vs_system", "check_mixed_field"}
LICENCES = {
    "nga": "Public Domain (NGA List of Lights, Marlin historical snapshot)",
    "uscg": "Public Domain (USCG NAVCEN Light List)",
    "historian": "Public Domain (USCG Historian, federal fields only)",
    "nps94": "Public Domain (NPS 1994 inventory fields only)",
    **sources.NATIONAL,
    "wikidata": "CC0-1.0",
}
SCOPES = {
    "nga": "tower_in_historical_snapshot",
    "uscg": "tower_in_list",
    "historian": "tower_in_archived_record",
    "nps94": "historic_tower_in_1994_inventory",
    "fr_merimee": "tower_in_heritage_record",
    "no_kystverket": "tower_in_registry",
    "ca_ccg_notmar": "tower_in_list",
    "wikidata": "item_only",
}


class Evidence:
    def __init__(self):
        self.inputs = {}
        self.raw = {}
        self.rows = []
        self.stats = {}
        self.skips = Counter()
        self.stations = self.table("global/stations", columns=[
            "station_id", "name", "members", "resolution", "country", "source", "cohort", "nps_inventory_id"
        ]).set_index("station_id")
        links = self.table("global/membership").set_index("entity_id")
        if not self.stations.index.is_unique or not links.index.is_unique:
            raise ValueError("Non-unique global IDs")
        self.members = links.station_id.to_dict()
        if set(self.members.values()) != set(self.stations.index) or not (
            links.station_id.value_counts().reindex(self.stations.index) == self.stations.members
        ).all():
            raise ValueError("Inconsistent global station/membership snapshots")
        wd = self.table("wikidata", columns=["source_id", "p576_all"])
        # A retired episode is not an end event for its representative (Cape Hatteras).
        self.ended = set("wd:" + wd.loc[wd.p576_all.str.len().gt(0), "source_id"])
        self.blocked = {}
        for r in self.stations.itertuples():
            station = r.Index
            if r.members > 1 and r.resolution != "Hatteras_review":
                self.blocked[station] = "multiple_entities"
            if re.search(r"\b(?:former|destroyed|old lighthouse|ruins?|replica|wreck)\b", str(r.name), re.I):
                self.blocked[station] = "station_subject_review"

    def track(self, path):
        if str(path) not in self.inputs:
            self.inputs[str(path)] = sha(path)
        return path

    def table(self, key, columns=None):
        path = Path("data/processed") / (key + ".parquet")
        return pd.read_parquet(self.track(path), columns=columns)

    def meta(self, path):
        if path not in self.raw:
            meta_path = self.track(path.with_name(path.name + ".meta.json"))
            meta = json.loads(meta_path.read_bytes())
            if meta["sha256"] != self.inputs[str(self.track(path))] or meta["path"] != str(path):
                raise ValueError(f"Unverified raw file {path}")
            self.raw[path] = meta
        return self.raw[path]

    def skip(self, source, reason, n=1):
        self.skips[source + "/" + reason] += n

    def add(self, entity, source, record, attr, value, evidence, path, locator, link,
            *, url=None, reason="", flag=""):
        meta = self.meta(path)
        station = self.members[entity]
        if entity in self.ended:
            reason = reason or "item_has_end_event"
        if entity != station:
            reason = reason or "nonrepresentative_member"
        if source == "wikidata" and not reason:
            raise ValueError("Unqualified item claims cannot be published as tower evidence")
        if not all([station, entity, record, value, evidence, locator, link]) or attr not in DIMS:
            raise ValueError(f"Incomplete claim at {locator}")
        self.rows.append(dict(
            station_id=station, entity_id=entity, attribute=attr, value=value,
            material_family=ancestors(value)[-1] if attr == "material" and not reason else None,
            source=source, record_id=record, scope=SCOPES[source], link_basis=link,
            evidence=evidence, locator=locator, licence=LICENCES[source],
            url=url or meta["url"], raw_file=str(path), raw_sha256=meta["sha256"],
            nga_delete_flag=flag, reason=reason or self.blocked.get(station, ""),
        ))


def collect(ctx):
    sources.hydro(ctx)
    inventory.nps(ctx)
    inventory.historian(ctx)
    sources.national(ctx)
    sources.item_context(ctx)
    adjudicate(ctx.rows)
    keys = ["station_id", "attribute", "source", "record_id"]
    claims = pd.DataFrame(ctx.rows).sort_values(keys).reset_index(drop=True)
    if claims.duplicated(keys).any():
        raise ValueError("Duplicate record and attribute")
    # Preserve the cross-source conflict screen, but never redistribute material
    # from the mixed-credit Historian pages without an independent rights check.
    pending = claims.source.eq("historian") & claims.reason.eq("")
    claims.loc[pending, "reason"] = "historian_rights_review"
    public = claims[claims.reason.eq("")].drop(columns="reason")
    held = claims[claims.reason.ne("")]
    if public.source.eq("wikidata").any() or public.nga_delete_flag.eq("Y").any():
        raise ValueError("Ineligible evidence in public output")
    return public, held


def summarize(ctx, public, held):
    """Single lookup row for EVERY global station, including abstentions."""
    out = pd.DataFrame(index=ctx.stations.index)
    for attr in DIMS:
        accepted = public[public.attribute.eq(attr)]
        other = held[held.attribute.eq(attr)]
        conflicts = other[other.reason.isin(CONFLICTS)]
        groups = accepted.groupby("station_id")
        out[attr] = groups.value.agg(lambda x: max(x, key=lambda v: len(ancestors(v))))
        out[attr + "_claims"] = groups.size().reindex(out.index, fill_value=0)
        out[attr + "_sources"] = groups.source.nunique().reindex(out.index, fill_value=0)
        out[attr + "_held"] = other.groupby("station_id").size().reindex(out.index, fill_value=0)
        out[attr + "_conflict"] = out.index.isin(conflicts.station_id)
        if (out[attr].notna() & out[attr + "_conflict"]).any():
            raise ValueError("Publication of a contested attribute")
    out["material_family"] = out.material.map(lambda v: ancestors(v)[-1], na_action="ignore")
    return out.reset_index().sort_values("station_id")


def overlap(stations, groups, review):
    """Post-publication join. No prediction or evidence builder receives these frames."""
    if (set(groups.sha1) != set(review.sha1) or groups.station_id.isna().any()
            or not set(groups.station_id) <= set(stations.station_id)):
        raise ValueError("Review keys drifted")
    data = groups.merge(review[["sha1", "material"]].rename(columns={"material": "visual"}),
                        on="sha1", validate="1:1").merge(stations, on="station_id", validate="m:1")
    if data.visual.isna().any():
        raise ValueError("Review missing a label")
    known = data.visual.ne("unknown")
    documented = data.material.notna()
    pairs = data[known & documented]
    return {
        "photos": len(data), "stations": data.station_id.nunique(),
        "visual_material_observed_photos": int(known.sum()),
        "visual_material_unknown_photos": int((~known).sum()),
        "public_stations_by_attribute": {a: data.loc[data[a].notna(), "station_id"].nunique() for a in DIMS},
        "public_any_stations": data.loc[data[list(DIMS)].notna().any(axis=1), "station_id"].nunique(),
        "documented_despite_visual_unknown_photos": int((~known & documented).sum()),
        "both_material_photos": len(pairs),
        "both_material_stations": pairs.station_id.nunique(),
        "same_family_photos": int(pairs.visual.eq(pairs.material_family).sum()),
        "pairs": pairs[["sha1", "station_id", "material_family", "visual"]].sort_values("sha1").to_dict("records"),
    }


def counts(rows, key):
    return {value: {"claims": len(group), "stations": group.station_id.nunique()}
            for value, group in rows.groupby(key, sort=True)}


def review_summary(checks, public, held):
    """Regression cases are inspected only after adjudication, never used as rules."""
    key = ["station_id", "record_id", "attribute"]
    decisions = pd.concat([
        public[key].assign(actual=public.value),
        # The original control checks the reading, independent of publication rights.
        held[key].assign(actual=("held/" + held.reason).mask(
            held.reason.eq("historian_rights_review"), held.value)),
    ])
    checked = checks.merge(decisions, on=key, how="left", validate="1:1")
    checked["actual"] = checked.actual.fillna("absent")
    failures = checked[checked.actual.ne(checked.expected)]
    return {
        "checks": len(checked), "stations": checked.station_id.nunique(),
        "expected_absent": int(checked.expected.eq("absent").sum()),
        "expected_held": int(checked.expected.str.startswith("held/").sum()),
        "failures": failures[key + ["expected", "actual"]].to_dict("records"),
    }


def diagnose(ctx, public, held, stations):
    report = {
        "schema_version": 1,
        "environment": {"python": platform.python_version(), "pandas": pd.__version__,
                        "pyarrow": pyarrow.__version__},
        "inventory": ctx.stats, "skipped_records": dict(ctx.skips),
        "stations": len(stations), "members": len(ctx.members),
        "any_public": public.station_id.nunique(), "claims_public": len(public),
        "public_by_attribute": counts(public, "attribute"),
        "public_by_source": counts(public, "source"),
        "public_by_value": counts(public, "value"),
        "public_by_source_attribute": counts(public.assign(
            metric=public.source + "/" + public.attribute), "metric"),
        "stations_with_multiple_sources": {a: int(stations[a + "_sources"].gt(1).sum()) for a in DIMS},
        "conflict_stations": {a: int(stations[a + "_conflict"].sum()) for a in DIMS},
        "any_conflict": held[held.reason.isin(CONFLICTS)].station_id.nunique(),
        "held_by_reason": counts(held, "reason"),
        "held_by_source": counts(held, "source"),
        "nga_flagged_by_attribute": counts(held[held.reason.eq("nga_delete_or_removal_flag")], "attribute"),
        "item_only": counts(held[held.source.eq("wikidata")], "attribute"),
        "public_by_material_family": counts(public, "material_family"),
        "public_countries": ctx.stations.loc[public.station_id.unique(), "country"].nunique(),
        "public_cohorts": ctx.stations.loc[public.station_id.unique(), "cohort"].value_counts().to_dict(),
        "stations_only_nga": len(set(public.station_id) - set(public[public.source.ne("nga")].station_id)),
        "station_source_counts": ctx.stations.loc[public.station_id.unique(), "source"].value_counts().to_dict(),
    }
    groups = pd.read_csv(ctx.track(FINE / "fine_groups.csv"))
    review = pd.read_csv(ctx.track(FINE / "fine_review.csv"), usecols=["sha1", "material"])
    report["review_overlap_only"] = overlap(stations, groups, review)
    checks = pd.read_csv(ctx.track(Path("pipeline/fabric/review.csv")))
    report["inspection_regression"] = review_summary(checks, public, held)
    return report


def build():
    ctx = Evidence()
    public, held = collect(ctx)
    stations = summarize(ctx, public, held)
    report = diagnose(ctx, public, held, stations)
    OUT.mkdir(exist_ok=True, parents=True)
    files = {}
    for table, rows in (("public", public), ("quarantine", held), ("stations", stations)):
        path = OUT / (table + ".parquet")
        tmp = path.with_suffix(".part")
        rows.to_parquet(tmp, compression="zstd", index=False, engine="pyarrow")
        tmp.replace(path)
        files[str(path)] = {"sha256": sha(path), "rows": len(rows), "bytes": path.stat().st_size}
    for name in ("pipeline/sources.py", "pipeline/chronicles/common.py",
                 "pipeline/chronicles/extract.py", "pipeline/fabric/build.py", "pipeline/fabric/rules.py",
                 "pipeline/fabric/inventory.py", "pipeline/fabric/sources.py"):
        ctx.track(Path(name))
    report.update(inputs_sha256=ctx.inputs, outputs=files)
    write(OUT / "diagnosis.json", dict(sorted(report.items())))
    print(json.dumps({k: report[k] for k in ["stations", "any_public", "public_by_attribute",
                                           "any_conflict", "review_overlap_only"]}, indent=2))


if __name__ == "__main__":
    build()
