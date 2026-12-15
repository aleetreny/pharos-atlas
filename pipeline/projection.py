"""Reconcile the independent source snapshots before release. No silent merges of tower episodes."""

import csv, json, hashlib
from pathlib import Path
import pandas as pd
import geopandas as gpd
from .sources import OUT, RAW, sha, write

BASE = OUT / "global"
ROOT = OUT / "reviewed/global"
KEY = ["source", "source_id"]


def episodes():
    path = RAW / "national/fr_merimee/merimee.csv"
    table = pd.read_parquet(BASE / "registers.parquet")
    fr = table[table.source.eq("fr_merimee")]
    if set(fr.raw_sha256) != {sha(path)}:
        raise ValueError("Changed Mérimée source")
    rows = {}
    keys = set(fr.source_id)
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for r in csv.DictReader(handle, delimiter="|"):
            k = "MERIMEE_" + r["Reference"].strip()
            if k not in keys:
                continue
            if k in rows:
                raise ValueError(k)
            rows[k] = r["Datation_de_l_edifice"].strip()
    if set(rows) != keys:
        raise ValueError("Missing heritage reference")
    return rows


def preserve_dates(table, dates, field):
    q = table.source.eq("fr_merimee")
    table["heritage_datation"] = table.source_id.map(dates).where(q)
    table["heritage_year_tokens"] = table.heritage_datation.str.findall(
        r"\b(?:1\d{3}|20[0-2]\d)\b"
    )
    table.loc[q, field] = None
    table.loc[q, "date_semantics"] = (
        "Building or site episodes. Unresolved tower identity."
    )
    return table


def code_conflicts(entities, lights, mapping):
    # Match exact identifiers across all source entities, not only representative records.
    a = entities[entities.source.eq("wd")].dropna(subset=["nga_id", "admiralty"])
    b = lights[lights.source.eq("nga")]
    q = a.merge(
        b,
        left_on=["nga_id", "admiralty"],
        right_on=["source_id", "admiralty"],
        suffixes=("_wd", "_aid"),
    )
    for k in ["wd", "aid"]:
        q["station_" + k] = q["entity_id_" + k].map(mapping)
    q = q[q.station_wd.ne(q.station_aid)].copy()
    if q[["station_wd", "station_aid"]].isna().any().any():
        raise ValueError("Missing membership")
    # A matching numeric tail does not imply that publication letters are interchangeable.
    # Require a reviewed pair, full NGA number and both observed Admiralty identifiers.
    q["admiralty_wd"] = q["admiralty_aid"] = q.admiralty
    q["review_basis"] = "same_nga_and_admiralty"
    review = pd.read_csv(Path("research/validation/admiralty_prefixes.csv"))
    alternatives = a.merge(
        b, left_on="nga_id", right_on="source_id", suffixes=("_wd", "_aid")
    )
    for k in ("wd", "aid"):
        alternatives["station_" + k] = alternatives["entity_id_" + k].map(mapping)
    extra = alternatives.merge(review, on=list(review.columns), validate="m:1")
    if (
        len(extra) != len(review)
        or extra.station_wd.eq(extra.station_aid).any()
        or extra.admiralty_wd.eq(extra.admiralty_aid).any()
        or not extra.admiralty_wd.str[1:].eq(extra.admiralty_aid.str[1:]).all()
    ):
        raise ValueError("Check reviewed identifier disagreements")
    extra["review_basis"] = "reviewed_nga_different_admiralty_prefix"
    # Do not expose either code as a common identifier.
    extra["admiralty"] = None
    from .japan import kurasaki

    q = pd.concat(
        [q, extra, pd.DataFrame([kurasaki(entities, lights, mapping)])],
        ignore_index=True,
    )
    # A separate key for counting, with no automatic transfer of names, measurements or years.
    if q.station_wd.duplicated().any() or set(q.station_wd) & set(q.station_aid):
        raise ValueError("Compound ID conflicts need review")
    q["decision"] = "keep_separate_count_once_pending_review"
    keys = "station_wd station_aid entity_id_wd entity_id_aid light_id name_wd name_aid nga_id admiralty lat_wd lon_wd lat_aid lon_aid decision admiralty_wd admiralty_aid review_basis".split()
    return q[keys].reset_index(drop=True)


def identities(n, r, v, l, m):
    national = n.assign(station=n.entity_id.map(m))
    national = national[national.station.notna()][KEY + ["station"]]
    if national.duplicated(KEY).any():
        raise ValueError("National duplication")
    national = national.set_index(KEY).station
    keys = ["perm_ref_source", "perm_ref_source_id"]
    t = r.set_index(KEY)
    candidate = t.candidate_station_id
    matching = pd.DataFrame({"national": national, "register": candidate})
    station = l.set_index("light_id").entity_id.map(m)
    v = v.copy()
    v["station_id"] = v.light_id.map(station)
    # Only the originally corroborated optical reference enters conflict checks.
    confirmed = v[v.perm_identity_confirmed].rename(
        columns=dict(zip(keys, KEY, strict=True))
    )
    proposals = confirmed.groupby(KEY).station_id.agg(set)
    if not proposals.index.isin(t.index).all():
        raise ValueError("Unaudited licence")
    match = matching.join(proposals.rename("vintage"))

    def conflicting(row):
        sites = {s for s in [row.national, row.register] if pd.notna(s)}
        if isinstance(row.vintage, set):
            sites.update(row.vintage)
        return len(sites) > 1

    conflicts = match[match.apply(conflicting, axis=1)].index
    temporary = match.loc[conflicts].copy()
    temporary["vintage"] = temporary.vintage.apply(
        lambda s: sorted(s) if isinstance(s, set) else []
    )
    temporary.reset_index().to_parquet(ROOT / "identity_conflicts.parquet", index=False)
    bad = pd.MultiIndex.from_frame(n[KEY]).isin(conflicts)
    n.loc[bad, "entity_id"] = None
    n.loc[bad, "join_type"] = "review_conflict"
    bad = pd.MultiIndex.from_frame(r[KEY]).isin(conflicts)
    r.loc[bad, ["candidate_station_id", "match_basis"]] = None
    r["identity_disputed"] = bad
    idx = pd.MultiIndex.from_frame(v[keys])
    v["identity_disputed"] = idx.isin(conflicts)
    v["reference_type"] = t.station_type.reindex(idx).to_numpy()
    typ = v.reference_type.str.contains(
        "buoy|spar|beacon|mooring|floating|lightship|virtual|racon|leading_light|range_light|unlighted|pylon|bank_light|board_lighting|pile_lighted",
        case=False,
        na=False,
    )
    # A sole name or optical signature never attests which incarnation of a station is in service.
    registered = candidate.reindex(idx).reset_index(drop=True)
    linked = national.reindex(idx).reset_index(drop=True)
    agrees = v.station_id.eq(registered) | v.station_id.eq(linked)
    evidence = v.perm_identity_confirmed.copy()
    v["type_incompatible"] = typ
    v["perm_identity_confirmed"] = (
        evidence
        & agrees
        & ~typ
        & ~v.identity_disputed
        & v.perm_distance_m.le(250)
        & ~v.perm_match_tier.eq("corroborated_optical_signature")
    )
    veto = evidence & ~v.perm_identity_confirmed
    v.loc[
        veto
        & ~v.status_evidence.isin(
            ["possible_extinction", "optical_match_only", "uscg_snapshot"]
        ),
        "status_evidence",
    ] = "review_identity"
    v["suppress_current_display"] |= veto | v.identity_disputed | typ
    v["perm_match_tier"] = v.perm_match_tier.where(~veto, "review_required")
    return v, len(conflicts)


def dated_events(s):
    """Project only explicit, individually reviewed federal claims. These are station episodes."""
    review = Path("research/validation/chronicle_projection.csv")
    keys = ["event_id", "station_id", "event_year", "event_type"]
    events = pd.read_parquet(BASE / "event_claims.parquet")
    x = events.merge(
        pd.read_csv(review), on=keys, how="outer", validate="1:1", indicator=True
    )
    evidence = pd.read_parquet(OUT / "chronicles/chronicle_events.parquet").set_index(
        "event_id"
    )
    if (
        len(x) != 42
        or not x._merge.eq("both").all()
        or not x.match_status.eq("matched_high").all()
        or not x.open_redistribution_ok.all()
        or x.treatment_eligible.any()
        or not x.event_id.map(evidence.evidence_quote)
        .map(lambda q: hashlib.sha256(q.encode()).hexdigest())
        .eq(x.evidence_sha256)
        .all()
    ):
        raise ValueError("Changed federal evidence")
    from .episodes import legacy_rights

    x = legacy_rights(x).sort_values("event_id")
    for kind, label, target in [
        ("first_lit", "explicit_first_exhibition", "year_first_lit"),
        ("fresnel_conversion", "explicit_optic_replacement", "year_fresnel_upgrade"),
    ]:
        a = x[x.assessment.eq(label)]
        if (
            not a.event_type.eq(kind).all()
            or a.groupby("station_id").event_year.nunique().gt(1).any()
        ):
            raise ValueError("Inconsistent station dates")
        a = a.drop_duplicates("station_id").set_index("station_id")
        use = s.station_id.isin(a.index)
        years = s.station_id.map(a.event_year)
        if (
            use.sum() != len(a)
            or s.loc[use, "code_conflict"].any()
            or s.loc[use, target].notna().any()
            or not s.loc[use, "country"].eq("US").all()
        ):
            raise ValueError("Disputed tower identity")
        if (
            kind == "fresnel_conversion"
            and not (s.loc[use, "year_first_lit"].fillna(9999) < years[use]).all()
        ):
            raise ValueError("Installation must follow first exhibition")
        s.loc[use, target] = years.loc[use].astype("Int16")
        s[target + "_claim_id"] = s.station_id.map(a.event_id)
        s.loc[use & s.date_source.isna(), "dates_basis"] = "reviewed_federal_episode"
        s.loc[use & s.date_source.notna(), "dates_basis"] = "multiple_federal_episodes"
        for i in s.index[use]:
            r = a.loc[s.at[i, "station_id"]]
            for col, val in [
                ("date_source", r.review_source),
                ("date_license", r.license),
            ]:
                old = s.at[i, col]
                s.at[i, col] = (
                    val
                    if pd.isna(old)
                    else " + ".join(dict.fromkeys([*old.split(" + "), val]))
                )
    return dict(
        review_sha256=sha(review),
        first_lit=int(s.year_first_lit.count()),
        tower_built=int(s.year_tower_built.count()),
        fresnel_upgrade=int(s.year_fresnel_upgrade.count()),
    )


def build():
    ROOT.mkdir(exist_ok=True, parents=True)
    load = lambda k: pd.read_parquet(BASE / (k + ".parquet"))
    s = gpd.read_parquet(BASE / "stations.parquet")
    e = gpd.read_parquet(BASE / "PharosGlobal.parquet")
    l = load("lights")
    m = load("membership").set_index("entity_id").station_id
    dates = episodes()
    n = preserve_dates(load("national_links"), dates, "year_tower_built")
    r = preserve_dates(load("registers"), dates, "reported_year_tower_built")
    v, conflicts = identities(n, r, load("vintage"), l, m)
    a = code_conflicts(e, l, m)
    fallback = a.set_index("station_wd").station_aid
    s["count_id"] = s.station_id.map(fallback).fillna(s.station_id)
    s["count_default"] = s.station_id.eq(s.count_id)
    unresolved = set(a.station_wd) | set(a.station_aid)
    s["code_conflict"] = s.station_id.isin(unresolved)
    v["code_conflict"] = v.station_id.isin(unresolved)
    optics = pd.read_parquet(OUT / "world/optics.parquet").set_index("light_id")
    v["direction_review"] = v.light_id.map(optics.sectors).str.contains(
        "unparsed|qualification|rejected", na=False
    )
    v["suppress_current_display"] |= v.code_conflict | v.direction_review
    e["count_id"] = e.entity_id.map(m).map(s.set_index("station_id").count_id)
    e["code_conflict"] = e.entity_id.map(m).isin(unresolved)
    # No date from an unreviewed national building description belongs in a canonical tower field.
    e["year_tower_built"] = pd.array([None] * len(e), dtype="Int16")
    s.loc[s.dates_basis.eq("national_links"), "year_tower_built"] = None
    s.loc[s.dates_basis.eq("national_links"), "dates_basis"] = "unset"
    nps = json.loads((OUT / "history/nps.json").read_bytes())
    observed = (
        s[
            [
                "year_tower_built",
                "year_first_lit",
                "year_fresnel_upgrade",
                "year_station_established",
            ]
        ]
        .notna()
        .any(axis=1)
    )
    s.loc[observed & s.dates_basis.eq("unset"), "dates_basis"] = (
        "NPS94_establishment_only"
    )
    s["date_license"] = pd.Series("US NPS public domain", index=s.index).where(observed)
    s["date_source"] = pd.Series(nps["url"], index=s.index).where(observed)
    s.loc[s.station_id.eq("wd:Q2508238"), "date_source"] = (
        "https://www.nps.gov/caha/planyourvisit/chls.htm + " + nps["url"]
    )
    from .episodes import assemble

    dates_report = dated_events(s)
    events = assemble(s, r, dates_report)
    coverage = (
        s[s.count_default]
        .groupby(["continent", "country"], dropna=False)
        .agg(
            stations=("station_id", "size"),
            with_position=("has_coordinates", "sum"),
            first_lit=("year_first_lit", "count"),
            tower_built=("year_tower_built", "count"),
            fresnel_upgrade=("year_fresnel_upgrade", "count"),
            disputed=("code_conflict", "sum"),
        )
    )
    coverage.to_csv(ROOT / "counted_coverage.csv")
    files = {}
    for k, table in [
        ("stations", s),
        ("event_claims", events),
        ("PharosGlobal", e),
        ("national_links", n),
        ("registers", r),
        ("vintage", v),
        ("code_conflicts", a),
    ]:
        path = ROOT / (k + ".parquet")
        table.to_parquet(path, index=False, compression="zstd")
        files[path.name] = sha(path)
    files["identity_conflicts.parquet"] = sha(ROOT / "identity_conflicts.parquet")
    first = json.loads((BASE / "registers.json").read_bytes())
    first.update(
        candidates=r.match_basis.value_counts().to_dict(),
        distinct_candidate_stations=r.candidate_station_id.nunique(),
        sha256=files["registers.parquet"],
    )
    write(ROOT / "registers.json", first)
    payload = dict(
        stations=len(s),
        dates=dates_report,
        count_ids=s.count_id.nunique(),
        default_coordinates=int((s.count_default & s.has_coordinates).sum()),
        code_conflicts=len(a),
        conflict_basis=a.review_basis.value_counts().to_dict(),
        prefix_review_sha256=sha(Path("research/validation/admiralty_prefixes.csv")),
        missing_wd_coordinates=int(a.lat_wd.isna().sum()),
        identity_conflicts=conflicts,
        merimee=len(dates),
        multiple_dates=int(r.heritage_year_tokens.str.len().gt(1).sum()),
        status=v.status_evidence.value_counts().to_dict(),
        vetoed=int(v.suppress_current_display.sum()),
        type_veto=int(v.type_incompatible.sum()),
        confirmed=int(v.perm_identity_confirmed.sum()),
        hashes=files,
    )
    write(ROOT / "projection.json", payload)
    print({k: v for k, v in payload.items() if k != "hashes"})


if __name__ == "__main__":
    build()
