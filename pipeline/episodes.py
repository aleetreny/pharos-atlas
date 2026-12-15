"""Review lighting episodes independently of Wikidata inception and tower construction."""

import csv
from hashlib import sha256
from pathlib import Path

import pandas as pd
from pyproj import Geod

from .sources import OUT, RAW, sha

VALIDATION = Path("research/validation")
CANONICAL = {
    "first_lit": "year_first_lit",
    "fresnel_conversion": "year_fresnel_upgrade",
}
CENSUS = RAW / "history/F-LAN_DATASET.csv"
REVIEW = VALIDATION / "registry_episodes.csv"


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def check_census(census, key, kind, year, *, earlier_lamp=False):
    # ID_FLAN may appear again in the 1929 annex. Collapse type observations only.
    rows = census[census.ID_FLAN.eq(key)]
    states = {}
    for col in rows.filter(regex=r"^TYPE_\d{4}$"):
        if col == "TYPE_1825":  # Includes planned works, as in chronology.py.
            continue
        values = set(rows[col].dropna())
        if len(values) > 1:
            raise ValueError(f"Conflicting type: {key} {col}")
        if values:
            states[int(col[5:])] = values.pop()
    if not states:
        raise ValueError(f"Missing census: {key}")
    if kind == "first_lit" and min(states) < year:
        raise ValueError(f"Earlier light: {key}")
    if kind == "fresnel_conversion":
        previous = max((y for y in states if y < year), default=None)
        after = min((y for y in states if y >= year), default=None)
        if (
            (
                states.get(previous) != "Reflective"
                and not (previous is None and earlier_lamp)
            )
            or states.get(after) != "Lenticular"
            or any(state == "Lenticular" for y, state in states.items() if y < year)
        ):
            raise ValueError(f"No independent change of optic: {key}")
    return states


def registry(stations, registers):
    decisions = pd.read_csv(REVIEW)
    r = decisions.merge(
        registers, on=["source", "source_id"], how="left", validate="1:1"
    )
    if r.raw_sha256.isna().any():
        raise ValueError("Unresolved review")
    for path, part in r.groupby("raw_file"):
        if set(part.raw_sha256) != {sha(Path(path))}:
            raise ValueError("Stale notice")
    keys = set(decisions.source_id)
    m = {}
    with (RAW / "national/fr_merimee/merimee.csv").open(
        encoding="utf-8-sig", newline=""
    ) as handle:
        for row in csv.DictReader(handle, delimiter="|"):
            key = "MERIMEE_" + row["Reference"].strip()
            if key in keys:
                m[key] = row["Historique"]
    tw = pd.read_parquet(OUT / "regional/stations.parquet")
    m.update(
        tw[tw.source.eq("tw_motcmpb")]
        .set_index("source_id")
        .date_evidence_quote.to_dict()
    )
    if (
        sha(CENSUS)
        != "0982ef9bdc3bc0269ecbdc3e1d3ee76b93f4361606944d78f679236ed5f70e08"
    ):
        raise ValueError("Recheck F-LAN observations")
    census = pd.read_csv(CENSUS, encoding_errors="replace")
    records = []
    lookup = stations.set_index("station_id")
    geod = Geod(ellps="WGS84")
    for a in r.itertuples():
        text = m[a.source_id]
        if digest(text) != a.evidence_sha256 or str(a.event_year) not in text:
            raise ValueError(a.source_id)
        if a.census_id != "-":
            check_census(
                census,
                a.census_id,
                a.decision,
                a.event_year,
                earlier_lamp=(
                    a.source_id == "MERIMEE_PA29000052"
                    and "En 1783" in text
                    and "lampes" in text
                ),
            )
        if a.decision == "reject":
            continue
        station = lookup.loc[a.station_id]
        _, _, metres = geod.inv(a.lon, a.lat, station.lon, station.lat)
        if not (
            a.country == station.country
            and not a.identity_disputed
            and metres <= 125
            and a.next_gap_m > 500
            and abs(a.nearest_m - metres) < 2
            and (
                pd.isna(a.candidate_station_id)
                or a.candidate_station_id == a.station_id
            )
        ):
            raise ValueError("Review identity: " + a.source_id)
        records.append(
            dict(
                source=a.source,
                source_id=a.source_id,
                source_url=a.url,
                license=a.license,
                license_url=getattr(a, "license_url", None),
                open_redistribution_ok=True,
                station_id=a.station_id,
                entity_id=station.entity_id,
                event_year=a.event_year,
                event_type=a.decision,
                evidence=text,
                evidence_sha256=a.evidence_sha256,
                raw_sha256=a.raw_sha256,
                accepted=True,
                reason=a.basis,
                census_id=a.census_id if a.census_id != "-" else None,
            )
        )
    return pd.DataFrame.from_records(records)


def comparison(s):
    """Audit after review. A P571 difference does not imply that either source is wrong."""
    f = s[s.count_default & s.year_first_lit.notna()].copy()

    def counts(group):
        delta = group.p571 - group.year_first_lit
        return dict(
            first=len(group),
            comparable=int(delta.count()),
            exact=int(delta.eq(0).sum()),
            later_gt1=int(delta.gt(1).sum()),
            earlier_gt1=int(delta.lt(-1).sum()),
            later_tower=int(
                (delta.gt(1) & group.p571.sub(group.year_tower_built).abs().le(1)).sum()
            ),
        )

    return dict(
        total=counts(f), by_country={k: counts(g) for k, g in f.groupby("country")}
    )


def extend(s, prior, candidates, *, verified_replacements=frozenset()):
    """Preserve conflicting claims outside the canonical fields. Never use P571 for linkage."""
    selected = candidates.loc[
        candidates.accepted.eq(True) & candidates.open_redistribution_ok.eq(True)
    ].copy()
    fields = "source source_id station_id entity_id event_type event_year license source_url raw_sha256 evidence_sha256 evidence".split()
    if selected[fields].isna().any().any() or not set(selected.event_type) <= (
        set(CANONICAL)
        | {
            "catadioptric_change",
            "predecessor_optic",
            "multiple_towers_optic",
            "lens_change",
            "fresnel_installation",
        }
    ):
        raise ValueError("Incomplete claims")
    if (
        not selected.source_url.str.match(r"^https?://").all()
        or not selected.license.str.strip().str.len().gt(0).all()
        or not selected.raw_sha256.str.fullmatch("[a-f0-9]{64}").all()
        or not selected.evidence.map(digest).eq(selected.evidence_sha256).all()
        or not selected.event_year.between(1, 2026).all()
        or not selected.event_year.mod(1).eq(0).all()
    ):
        raise ValueError("Invalid source or episode")
    days = pd.to_datetime(selected.exhibition_date, format="%Y-%m-%d", errors="raise")
    if (days.notna() & days.dt.year.ne(selected.event_year)).any():
        raise ValueError("Inconsistent year of exhibition")
    periods = selected.get(
        "observed_period", pd.Series(index=selected.index, dtype="string")
    )
    partial = periods.notna() & days.isna()
    months = periods[partial]
    if (
        not months.str.fullmatch(r"\d{4}-(0[1-9]|1[0-2])").all()
        or not months.str[:4].astype(int).eq(selected.loc[partial, "event_year"]).all()
        or (days.notna() & periods.notna() & periods.ne(selected.exhibition_date)).any()
    ):
        raise ValueError("Inconsistent exhibition period")
    selected["known_month"] = periods.where(partial)
    if (
        selected.groupby(["station_id", "event_type", "event_year"])
        .exhibition_date.nunique()
        .gt(1)
        .any()
    ):
        raise ValueError("Conflicting exhibition days require adjudication")
    selected["event_year"] = selected.event_year.astype("int16")
    selected["day_known"] = selected.exhibition_date.notna()
    index = s.reset_index(drop=True).set_index("station_id")
    selected["event_id"] = [
        "claim:" + digest("\n".join(map(str, r)))
        for r in selected[
            [
                "source",
                "source_id",
                "station_id",
                "event_type",
                "event_year",
                "evidence_sha256",
            ]
        ].itertuples(index=False, name=None)
    ]
    if selected.event_id.duplicated().any() or set(prior.event_id) & set(
        selected.event_id
    ):
        raise ValueError("Duplicated episode")
    selected = selected.sort_values(
        ["station_id", "event_type", "day_known", "event_id"],
        ascending=[True, True, False, True],
    )
    claims = []
    rows = dict(zip(s.station_id, s.index, strict=True))
    for a in selected.itertuples():
        station = index.loc[a.station_id]
        if (
            station.entity_id != a.entity_id
            or station.code_conflict
            or not station.count_default
        ):
            raise ValueError("Disputed episode: " + a.source_id)
        claims.append(
            dict(
                event_id=a.event_id,
                chronicle_id=a.source_id,
                source=a.source,
                source_url=a.source_url,
                license=a.license,
                license_url=getattr(a, "license_url", None),
                open_redistribution_ok=True,
                country=station.country,
                event_type=a.event_type,
                event_year=a.event_year,
                event_precision="day"
                if pd.notna(a.exhibition_date)
                else "month"
                if pd.notna(a.known_month)
                else "year",
                exhibition_month=a.known_month,
                optic_order=a.optic_order
                if pd.notna(a.optic_order) and a.optic_order
                else None,
                exhibition_date=a.exhibition_date,
                raw_scope=getattr(a, "raw_scope", None),
                source_pdf_page=getattr(a, "source_pdf_page", None),
                prior_optic_basis=getattr(a, "prior_optic_basis", None),
                extraction_method="reviewed_source_record",
                co_intervention_flags="height_change"
                if a.source == "nps_hatteras" and a.event_type == "fresnel_conversion"
                else getattr(a, "co_interventions", None),
                confidence="indexed_only"
                if str(getattr(a, "raw_scope", None)) == "indexed_excerpt"
                else "high",
                entity_id=a.entity_id,
                match_status=getattr(a, "identity_basis", None)
                if pd.notna(getattr(a, "identity_basis", None))
                else "matched_high",
                review_source=a.source_url,
                station_id=a.station_id,
                review_status="candidate",
                treatment_eligible=False,
                raw_sha256=a.raw_sha256,
                evidence_sha256=a.evidence_sha256,
                census_id=a.census_id,
                census_ids=getattr(a, "census_ids", None),
                source_attribution=getattr(a, "attribution", None),
                scan_legacy_license=getattr(a, "archive_legacy_license", None),
            )
        )
    for kind, target in CANONICAL.items():
        for key, g in selected[selected.event_type.eq(kind)].groupby("station_id"):
            i = rows[key]
            if pd.notna(s.at[i, target]):
                if not g.event_year.eq(s.at[i, target]).all():
                    raise ValueError("Conflict with prior review: " + key)
                if pd.isna(s.at[i, target + "_claim_id"]):
                    s.at[i, target + "_claim_id"] = g.iloc[0].event_id
                continue
            if g.event_year.nunique() != 1:
                continue
            a = g.iloc[0]
            if kind == "fresnel_conversion":
                first = s.at[i, "year_first_lit"]
                # Reviewed primary evidence can establish a prior apparatus without dating first service.
                if pd.isna(first) and not (
                    (a.source == "fr_merimee" and pd.notna(a.census_id))
                    or (
                        index.at[key, "country"] == "FR"
                        and a.source in {"fr_enpc_optics", "fr_imprimerie_1861"}
                        and a.evidence_sha256 in verified_replacements
                        and pd.notna(a.prior_optic_basis)
                        and pd.notna(a.census_id)
                    )
                    or (
                        index.at[key, "country"] == "US"
                        and pd.notna(a.prior_optic_basis)
                        and a.prior_optic_basis
                        in {"explicit_replacement", "earlier_reflectors_1838"}
                    )
                ):
                    continue
                if pd.notna(first) and a.event_year <= first:
                    continue
            s.at[i, target] = a.event_year
            s.at[i, target + "_claim_id"] = a.event_id
            s.at[i, "dates_basis"] = (
                "multiple_reviewed_episodes"
                if pd.notna(s.at[i, "date_source"])
                else "reviewed_primary_episode"
            )
            for field, value in [
                ("date_source", a.source_url),
                ("date_license", a.license),
            ]:
                prev = s.at[i, field]
                s.at[i, field] = (
                    value
                    if pd.isna(prev)
                    else " + ".join(dict.fromkeys([*prev.split(" + "), value]))
                )
    return pd.concat([prior, pd.DataFrame(claims)], ignore_index=True)


def hatteras(stations):
    """Backfill the existing independently verified Cape Hatteras claim identifiers."""
    path = RAW / "history/chls.html"
    pin = "a8d0e9b0a93bf8bdcdbbfd025aef9efaf2ed85d0bb46025c54e5b57ec19f02de"
    if sha(path) != pin:
        raise ValueError("NPS timeline changed")
    station = stations.set_index("station_id").loc["wd:Q2508238"]
    rows = []
    for kind, year, fragment in [
        ("first_lit", 1803, "The first lighthouse was lit in October of 1803"),
        ("fresnel_conversion", 1854, "The first order Fresnel lens, installed in 1854"),
    ]:
        if fragment not in path.read_text() or station[CANONICAL[kind]] != year:
            raise ValueError("Check Cape Hatteras")
        rows.append(
            dict(
                station_id="wd:Q2508238",
                entity_id=station.entity_id,
                event_type=kind,
                event_year=year,
                source="nps_hatteras",
                source_id="NPS:CAHA:chls",
                source_url="https://www.nps.gov/caha/planyourvisit/chls.htm",
                license="US NPS public domain",
                raw_sha256=pin,
                evidence_sha256=digest(fragment),
                evidence=fragment,
                accepted=True,
                open_redistribution_ok=True,
            )
        )
    return pd.DataFrame(rows)


def raspberry(stations):
    """Independent NPS confirmation after exclusion of a USCG page with outside credits."""
    path = RAW / "nps_places/raspberry-island.html"
    pin = "64982dbd9df007e815c3e54981274bb63d2cc6dfa73005b5c67ba736038a48fa"
    fragment = "The Raspberry Island light was first lit in July of 1863"
    text = path.read_text()
    station = stations.set_index("station_id").loc["wd:Q7295189"]
    if (
        sha(path) != pin
        or text.count(fragment) != 1
        or "Apostle Islands" not in text
        or station["name"] != "Raspberry Island Light"
        or station.country != "US"
    ):
        raise ValueError("Check Raspberry Island evidence and identity")
    return pd.DataFrame(
        [
            dict(
                station_id="wd:Q7295189",
                entity_id=station.entity_id,
                event_type="first_lit",
                event_year=1863,
                source="nps_places",
                source_id="NPS:APIS:raspberry-island",
                source_url="https://www.nps.gov/places/raspberry-island.htm",
                license="US NPS public domain",
                raw_sha256=pin,
                evidence=fragment,
                evidence_sha256=digest(fragment),
                accepted=True,
                open_redistribution_ok=True,
            )
        ]
    )


def legacy_rights(frame):
    """Exclude third-party credits from both the US chronology and the core claims."""
    review = pd.read_csv(VALIDATION / "uscg_claim_rights.csv")
    keys = ["event_id", "station_id", "event_year", "event_type"]
    check = frame.loc[frame.source.eq("uscg_historian_wayback"), keys].merge(
        review, on=keys, how="outer", indicator=True, validate="1:1"
    )
    if not check._merge.eq("both").all():
        raise ValueError("Unreviewed USCG source changes")
    exclude = check.loc[
        ~check.audit_finding.eq("no_third_party_credit_in_block"), "event_id"
    ]
    return frame.loc[~frame.event_id.isin(exclude)].copy()


def assemble(s, registers, report):
    prior = legacy_rights(pd.read_parquet(OUT / "global/event_claims.parquet"))
    report["uscg_claim_rights_sha256"] = sha(VALIDATION / "uscg_claim_rights.csv")
    legacy = pd.read_csv(VALIDATION / "chronicle_projection.csv").set_index("event_id")
    prior["evidence_sha256"] = prior.event_id.map(legacy.evidence_sha256)
    docs = pd.read_parquet(
        OUT / "chronicles/stations_chronicles.parquet",
        columns=["source", "chronicle_id", "source_url", "raw_file", "raw_sha256"],
    )
    prior = prior.merge(
        docs, on=["source", "chronicle_id", "source_url"], how="left", validate="m:1"
    )
    if prior.raw_file.isna().any():
        raise ValueError("Missing archive for federal claim")
    for path, part in prior.groupby("raw_file"):
        if set(part.raw_sha256) != {sha(Path(path))}:
            raise ValueError("Changed federal archive " + path)
    prior = prior.drop(columns=["raw_file"])
    from .enpc import SCANS, exhibitions
    from .japan import review as japanese_exhibitions

    batches = {
        "registry": registry(s, registers),
        "enpc": exhibitions(s),
        "hatteras": hatteras(s),
        "raspberry": raspberry(s),
        "japan": japanese_exhibitions(s, report),
    }
    from .namo import first_exhibitions

    namo_review = VALIDATION / "namo_exhibitions.csv"
    batches["namo"] = first_exhibitions(
        s, pd.read_csv(namo_review, dtype={"exhibition": str})
    )
    report["namo_review_sha256"] = sha(namo_review)
    from .scots import reviewed

    nrs_review = VALIDATION / "nrs_exhibitions.csv"
    batches["nrs"] = reviewed(s, pd.read_csv(nrs_review))
    report["nrs_review_sha256"] = sha(nrs_review)
    from .official_batches import french_lists, load, reference

    report["reference_040_sha256"] = reference()
    report["reference_055_sha256"] = reference("055")
    batches["fr_optics"], verified = french_lists(report)

    for group in ["crownlights", "auslights", "usdates"]:
        batches[group] = load(group, report)
    items = pd.concat(batches.values(), ignore_index=True)
    events = extend(s, prior, items, verified_replacements=verified)
    events["census_ids"] = events.census_ids.fillna(events.census_id)
    report.update(
        registry_review_sha256=sha(REVIEW),
        enpc_review_sha256=sha(SCANS),
        inputs={k: len(x) for k, x in batches.items()},
        first_lit=int(s.year_first_lit.count()),
        fresnel_upgrade=int(s.year_fresnel_upgrade.count()),
        projected_counts={
            target: int(s[target + "_claim_id"].count())
            for target in CANONICAL.values()
        },
        inception_audit=comparison(s),
    )
    return events
