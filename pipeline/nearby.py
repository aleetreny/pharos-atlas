"""Historical research index. Proximity to a modern station does not imply exposure."""

from collections import defaultdict
import json
import hashlib
import re
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from pyproj import Geod
from .geocheck import scored
from .sources import OUT, sha, write
from .chronology import coords

G = Geod(ellps="WGS84")
RESEARCH = OUT / "research_only"
ROOT = RESEARCH / "nearby"
RADIUS_NM = 15
UNIT = 1852
LOCATIONS = {
    "CAPE",
    "PT",
    "SHOL",
    "RK",
    "RKS",
    "BAR",
    "SPIT",
    "INLT",
    "LTHSE",
    "BCH",
    "CLF",
    "ISL",
}
ACCESS = ["uscg_historian_wayback", "uscg_cg232_gutenberg", "nps_gov"]


def evidence_ids(f):
    def key(r):
        body = [r.source_volume_id, int(r.pdf_page), r.raw_ocr_line]
        return hashlib.sha256(json.dumps(body, ensure_ascii=False).encode()).hexdigest()

    return f.apply(key, axis=1)


def chronology():
    df = pd.read_parquet(OUT / "chronicles/chronicle_events.parquet")
    m = pd.read_parquet(
        OUT / "global/membership.parquet", columns=["entity_id", "station_id"]
    )
    d = df[df.entity_id.notna()].merge(m, on="entity_id", validate="m:1")
    if len(d) != df.entity_id.count():
        raise ValueError("Stale entity keys")
    # Keep extracts and single-source claims out of the station table.
    a = d[
        d.open_redistribution_ok
        & d.source.isin(ACCESS)
        & d.match_status.eq("matched_high")
        & d.confidence.eq("high")
        & d.review_source.notna()
    ].copy()
    a = a.drop(
        columns=[
            "evidence_quote",
            "station_name",
            "event_date_raw",
            "extracted_event_type",
            "extracted_event_id",
            "extracted_year",
        ]
    )
    if a.event_id.duplicated().any():
        raise ValueError("Duplicate chronology key")
    a["review_status"] = "candidate"
    a = a.sort_values("event_id").drop_duplicates(
        ["chronicle_id", "event_type", "event_year"]
    )
    a["treatment_eligible"] = False
    a.to_parquet(OUT / "global/event_claims.parquet", index=False)
    b = pd.read_parquet(OUT / "chronicles/entity_chronology_consensus.parquet").merge(
        m, on="entity_id", validate="1:1"
    )
    b.to_parquet(ROOT / "dated_claims.parquet", index=False)
    return b, len(a)


def points():
    # Printed latitude and longitude can be repeated across sections on a page.
    geodir = OUT / "archives/geocoded"
    cas = pd.read_parquet(geodir / "casualties_geocoded.parquet")
    cas = cas[cas.match_method.eq("printed_table_dms")].copy()
    cas["kind"] = "printed_coordinates"
    cas["same_page_position"] = cas.duplicated(
        ["source_volume_id", "pdf_page", "lat", "lon"], keep=False
    )
    cas["label"] = cas.location_or_station
    # Require a direct locative phrase anchored to the gazetteer feature.
    m = scored()
    m = m[
        m.location.eq("B")
        & m.casualty.eq("B")
        & m.match_method.eq("exact_country_admin1")
        & m.matched_feature_code.isin(LOCATIONS)
    ].copy()

    def explicit(r):
        return bool(
            re.search(
                r"\b(?:stranded|grounded|went ashore|ran ashore|wrecked|aground|struck)\s+(?:(?:near|on|off|at|upon|against)\s+)?(?:the\s+)?"
                + re.escape(r.matched_gazetteer_name)
                + r"\b(?!\s+(?:station|crew))",
                " ".join(r.raw_ocr_line.split()),
                re.I,
            )
        )

    m = m[m.apply(explicit, axis=1)].copy()
    m["kind"] = "narrative_named_place"
    m["label"] = m.matched_gazetteer_name
    # Place tables report overlapping multi-year windows. A total is never an annual observation.
    places = pd.read_parquet(geodir / "table65_us_stranding_places_geocoded.parquet")
    places = places[
        places.coast_section.ne("FOREIGN")
        & places.n_numeric_cells.between(3, 11)
        & places.printed_last_number.eq(places.sum_preceding_numbers)
        & places.printed_last_number.ge(2)
        & places.match_method.eq("exact_country_admin1")
        & places.matched_feature_code.isin(LOCATIONS)
    ].copy()
    places["kind"] = "place_multiyear"
    places["label"] = places.place_name
    places = places[
        places.apply(
            lambda v: v.matched_gazetteer_name.casefold() in v.place_name.casefold(),
            axis=1,
        )
    ]
    rows = pd.concat([cas, m, places], ignore_index=True)
    rows["reference_id"] = evidence_ids(rows)
    gaz = geodir / "maritime_gazetteer.parquet"
    names = pd.read_parquet(
        gaz,
        columns=["gazetteer_id", "norm_name", "admin1_code"],
        filters=[("country_code", "==", "US")],
    )
    support = names[names.gazetteer_id.isin(rows.matched_gazetteer_id.dropna())]
    # Count all distinct identities with the same normalised label and administrative unit,
    # including aliases and features that were lower in the original gazetteer ranking.
    many = (
        names[names.norm_name.isin(support.norm_name)]
        .groupby(["norm_name", "admin1_code"])
        .gazetteer_id.nunique()
    )
    matches = (
        support.join(many.rename("alternatives"), on=["norm_name", "admin1_code"])
        .groupby("gazetteer_id")
        .alternatives.max()
    )
    rows["same_name_ids"] = rows.matched_gazetteer_id.map(matches).astype("Int32")
    rows["spatial_candidate"] = (
        (rows.kind.eq("printed_coordinates") & ~rows.same_page_position.eq(True))
        | (rows.same_name_ids.eq(1) & rows.match_confidence.ge(0.94))
    ).fillna(False)
    rows["raw_location_asserted"] = False
    rows["causal_eligible"] = False
    rows = rows.drop_duplicates("reference_id")
    fields = "reference_id same_name_ids spatial_candidate kind source_volume_id pdf_page printed_page event_year target_year label lat lon match_method matched_gazetteer_id matched_feature_code same_page_position printed_last_number sum_preceding_numbers raw_location_asserted causal_eligible".split()
    return rows[fields].reset_index(drop=True)


def join(ref, stations):
    ids = cKDTree(coords(stations)).query_ball_point(
        coords(ref), RADIUS_NM * UNIT * 1.01
    )
    pairs = pd.DataFrame(
        [(i, j) for i, group in enumerate(ids) for j in sorted(group)],
        columns=["i", "j"],
    )
    a = ref.iloc[pairs.i].reset_index(drop=True)
    b = stations.iloc[pairs.j].reset_index(drop=True)
    az, _, d = G.inv(b.lon, b.lat, a.lon, a.lat)
    out = pd.DataFrame(
        dict(
            reference_id=a.reference_id,
            station_id=b.station_id,
            kind=a.kind,
            distance_m=d,
            azimuth_deg=az % 360,
        )
    )
    out = out[out.distance_m.le(RADIUS_NM * UNIT)].sort_values(
        ["reference_id", "distance_m", "station_id"]
    )
    out["rank"] = out.groupby("reference_id").cumcount() + 1
    return out


def coverage(links, ref, chron):
    # Re-read radial classification at current station position, preserving
    # each light, each range and epoch. No historical exposure is assigned.
    optics = pd.read_parquet(OUT / "world/optics.parquet")
    optics = optics[
        optics.samples.notna() & ~optics.status.eq("terrain_only_direction_unknown")
    ]
    byid = {
        r["light_id"]: p.parent / r["file"]
        for p in (OUT / "world").glob("radial-*/batch-*.json")
        for r in json.loads(p.read_bytes())["rows"]
        if "file" in r
    }
    phot = pd.read_parquet(OUT / "world/photometry.parquet").set_index(
        ["light_id", "colour"]
    )
    lookup = ref.set_index("reference_id")
    evidence = defaultdict(list)
    for row in chron[chron.pure_fresnel_conversion_candidate].itertuples():
        evidence[row.station_id].append(
            (str(row.entity_id), int(row.year_fresnel_upgrade))
        )
    results = []
    matched = links.merge(
        optics[["station_id", "light_id", "lon", "lat"]],
        on="station_id",
        validate="m:m",
    )
    for key, g in matched.groupby("light_id"):
        with np.load(byid[key], allow_pickle=False) as grid:
            edges = grid["edges"]
            state = grid["state"]
            colours = grid["colours"]
            for v in g.itertuples():
                pt = lookup.loc[v.reference_id]
                az, _, dist = G.inv(v.lon, v.lat, pt.lon, pt.lat)
                ix = np.searchsorted(edges, az % 360, side="right") - 1
                j = int(dist // 30)
                colour = str(colours[ix])
                result = (
                    "outside_domain"
                    if j >= state.shape[1]
                    else ("land", "unobstructed", "shadow", "beyond_horizon", "nodata")[
                        state[ix, j]
                    ]
                )
                rec = dict(
                    reference_id=v.reference_id,
                    station_id=v.station_id,
                    light_id=key,
                    modern_grid=result,
                    colour=colour,
                    light_distance_m=dist,
                    fresnel_claims=json.dumps(sorted(evidence[v.station_id])),
                    historical_exposure=None,
                )
                for label in ("clear", "haze", "fog"):
                    field = "modern_" + label
                    rec[field] = None
                    if result in {"unobstructed", "shadow", "beyond_horizon"}:
                        rec[field] = bool(
                            result == "unobstructed"
                            and colour
                            and dist <= phot.at[(key, colour), label + "_nm"] * UNIT
                        )
                results.append(rec)
    return pd.DataFrame(results)


def run():
    ROOT.mkdir(exist_ok=True, parents=True)
    chron, n = chronology()
    sites = pd.read_parquet(OUT / "global/stations.parquet")
    sites = sites[sites.has_coordinates].reset_index(drop=True)
    refs = points()
    links = join(refs[refs.spatial_candidate], sites)
    grids = coverage(links, refs, chron)
    report = {
        "radius_nm": RADIUS_NM,
        "reference_types": refs.kind.value_counts().to_dict(),
        "spatial_candidates": refs[refs.spatial_candidate]
        .kind.value_counts()
        .to_dict(),
        "references_linked": links.reference_id.nunique(),
        "pairs": len(links),
        "stations": links.station_id.nunique(),
        "grid_pairs": len(grids),
        "grid_states": grids.modern_grid.value_counts().to_dict(),
        "grid_pairs_with_retrofit_candidate": int(grids.fresnel_claims.ne("[]").sum()),
        "historical_exposures": 0,
        "open_event_candidates": n,
        "sha256": {},
    }
    for df, name in (
        (refs, "references"),
        (links, "nearby"),
        (grids, "modern_context"),
    ):
        path = ROOT / (name + ".parquet")
        df.to_parquet(path, index=False)
        report["sha256"][name] = sha(path)
    write(ROOT / "report.json", report)
    print(report)


if __name__ == "__main__":
    run()
