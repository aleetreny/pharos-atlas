"""Build an offline catalogue. Keep experimental layers and rights-separated assets distinct."""

from pathlib import Path
import os, shutil, subprocess, json, tempfile, gzip, argparse
import duckdb
import geopandas as gpd
import pandas as pd
import pyarrow.parquet as pq
import numpy as np
from .sources import write, sha, OUT

DEST = OUT / "release"
LAYERS = {
    "additional": "additional",
    "world": "world",
    "potential": "potential",
    "hydro": "hydro",
    "separate/odbl/views": "odbl",
}
GENERATED = {"station_assets": "global/station_assets"}
TABLES = {
    "components": "global/components",
    "additional_optics": "additional/optics",
    "additional_sectors": "additional/sectors",
    "additional_photometry": "additional/photometry",
    "additional_footprints": "additional/footprints",
    "identity_conflicts": "global/identity_conflicts",
    "code_conflicts": "global/code_conflicts",
    "registers": "global/registers",
    "fabric": "fabric/public",
    "design_claims": "global/design_claims",
    "relief": "relief/lookup",
    "vintage": "global/vintage",
    "event_claims": "global/event_claims",
    "spanish_1847": "transcripts/es1847",
    "historic_towers": "transcripts/towers1847",
    "stations": "global/stations",
    "entities": "global/PharosGlobal",
    "membership": "global/membership",
    "lights": "global/lights",
    "national_links": "global/national_links",
    "signal_programs": "signals",
    "canadian_programs": "canada/programs",
    "towers": "global/tower_observations",
    "lenses": "global/lens_dimensions",
    "structures": "hybrid/structures",
    "daymarks": "hybrid/daymarks",
    "optics": "world/optics",
    "photometry": "world/photometry",
    "footprints": "world/footprints",
    "sectors": "world/sectors",
    "heroes": "hybrid/hero_candidates",
    "details": "hybrid/details",
    "neighbors": "hybrid/knn",
    "shortlist": "hybrid/shortlist",
    "service_claims": "global/service_claims",
}
KEYS = {
    "components": "record_id",
    "additional_optics": "light_id",
    "additional_sectors": "light_id,ordinal",
    "additional_photometry": "light_id,colour",
    "additional_footprints": "fid_opt",
    "identity_conflicts": "source,source_id",
    "code_conflicts": "station_wd",
    "relief": "station_id",
    "registers": "source,source_id",
    "vintage": "light_id",
    "event_claims": "event_id",
    "stations": "station_id",
    "entities": "entity_id",
    "membership": "entity_id",
    "lights": "light_id",
    "signal_programs": "record_id",
    "canadian_programs": "source,source_id",
    "lenses": '"order"',
    "structures": "record_id",
    "daymarks": "record_id",
    "optics": "light_id",
    "heroes": "qid",
    "details": "qid",
    "neighbors": "qid,rank",
    "sectors": "light_id,ordinal",
    "photometry": "light_id,colour",
    "footprints": "fid_opt",
}
EXTRA = [
    "canada/summary.json",
    "global/counted_coverage.csv",
    "global/projection.json",
    "global/measured.json",
    "global/registers.json",
    "relief/thresholds.bin",
    "relief/dem_manifest.json",
    "relief/report.json",
    "hybrid/fine_audit.json",
    "hybrid/media_coverage.json",
    "hybrid/detail_coverage.json",
    "hybrid/joint_calibration.json",
    "hybrid/retrieval_audit.json",
    "transcripts/iberia_sources.json",
    "global/laboratory.json",
    "global/ontology.json",
    "global/station_coverage.csv",
    "global/stations.json",
    "hybrid/dinov2.npy",
    "hybrid/calibration.json",
    "hybrid/comparison.json",
    "hybrid/regional_comparison.csv",
    "world/report.json",
    "world/dem_manifest.json",
]
SIDE = {
    "dea": [
        "research_only/dea/" + n
        for n in ("points.parquet", "sites.parquet", "origins.parquet", "report.json")
    ],
    "usgs": [
        "research_only/usgs/" + n
        for n in ("pairs.parquet", "sites.parquet", "report.json")
    ],
    "transfer": [
        "research_only/transfer/" + n
        for n in (
            "support.parquet",
            "support.json",
            "pairs.parquet",
            "report.json",
            "contextual.parquet",
            "contextual.json",
            "holdout.json",
            "roles.parquet",
            "roles.json",
        )
    ],
    "profiles": ["profiles/outlines.parquet", "profiles/report.json"],
    "experimental": ["hybrid/detail_hypotheses.parquet"],
    "annual": [
        "research_only/annual/" + n
        for n in (
            "statab155.parquet",
            "comparison.parquet",
            "components_minus_summary.parquet",
            "report.json",
        )
    ],
    "monthly_review": [
        "research_only/monthly_review/" + n
        for n in (
            "independent.parquet",
            "predictions.parquet",
            "checks.parquet",
            "metrics.json",
        )
    ],
    "irish": [
        "research_only/irish/" + n
        for n in (
            "references.parquet",
            "proximity.parquet",
            "sensitivity.parquet",
            "report.json",
        )
    ],
    "england": [
        "research_only/england/" + n
        for n in ("scenarios.parquet", "breaks.parquet", "report.json")
    ],
    "spreads": [
        "research_only/spreads/" + n
        for n in ("lines.parquet", "pairs.parquet", "validation.parquet", "report.json")
    ],
    "passages": [
        "research_only/passages/" + n
        for n in (
            "passages.parquet",
            "review.parquet",
            "report.json",
            "anchors.parquet",
            "anchors.json",
        )
    ],
    "vintages": [
        "vintages/" + n
        for n in (
            "new_catalogs.parquet",
            "new_sectors.parquet",
            "fi_lamps.parquet",
            "fi_photometry.json",
            "new_catalogs_summary.json",
        )
    ],
    "monthly_corpus": [
        "monthly_corpus/" + n
        for n in (
            "monthly.parquet",
            "cells.parquet",
            "checks.csv",
            "pages.csv",
            "metrics.json",
            "annual_checks.csv",
            "coverage.csv",
            "manifest.json",
        )
    ],
    "canada": [
        "research_only/canada/" + name
        for name in (
            "references.parquet",
            "links.parquet",
            "overlap.parquet",
            "report.json",
        )
    ],
    "estonia": ["research_only/estonia/report.json"],
    "judgments": [
        "research_only/judgments/" + name
        for name in (
            "reports.parquet",
            "spans.parquet",
            "readings.parquet",
            "supplements.parquet",
            "anchors.parquet",
            "coincidences.parquet",
            "report.json",
        )
    ],
    "maritime": [
        "research_only/maritime/" + n
        for n in (
            "losses.parquet",
            "station_losses.parquet",
            "optical_context.parquet",
            "matched_distances.parquet",
            "report.json",
        )
    ],
    "ocr": [
        "cells/monthly.parquet",
        "cells/metrics.json",
        "cells/checks.csv",
        "transcripts/report.json",
        "transcripts/spanish_locator.parquet",
    ],
    "nearby": [
        "research_only/nearby/" + name
        for name in (
            "references.parquet",
            "nearby.parquet",
            "modern_context.parquet",
            "report.json",
            "dated_claims.parquet",
        )
    ],
    "odbl": [
        "odbl/transfer.json",
        "odbl/roles.json",
        "odbl/license.json",
        "odbl/admission.json",
        "odbl/sector_agreement.json",
        "odbl/sector_agreement.parquet",
        "odbl/tower_links.parquet",
        "odbl/seamarks.parquet",
        "odbl/qid_links.parquet",
        "odbl/coverage.json",
    ],
    "coast": [
        "coast/" + f
        for f in (
            "coast.parquet",
            "annual.parquet",
            "station_map.parquet",
            "scenes.parquet",
            "NOTICE.txt",
            "GSHHG_LICENSE.txt",
            "metrics.json",
        )
    ],
    "weather": [
        "research_only/visibility/" + f
        for f in ("weather_links.parquet", "weather_stations.parquet", "report.json")
    ],
    "history": [
        "history/nps.json",
        "history/nps_links.parquet",
        "history/nps_inventory.parquet",
        "history/nps_former.parquet",
        "research_only/manufacturers.parquet",
        "research_only/optic_intervals.parquet",
        "research_only/censuses.parquet",
        "research_only/national_crosswalk.parquet",
        "research_only/census_crosswalk.parquet",
    ],
    "research": [
        "research_only/admission.json",
        "research_only/hotham/diagnostics.json",
        "designs/eligibility.json",
    ],
}


def copy(root, src, dst=None):
    target = root / (dst or src)
    target.parent.mkdir(exist_ok=True, parents=True)
    # Only immutable reference vector runs are hard-linked. No raw data are copied.
    if any(str(src).startswith(k + "/vectors/") for k in LAYERS):
        os.link(OUT / src, target)
    else:
        shutil.copyfile(OUT / src, target)


def catalogue(root):
    stations = gpd.read_parquet(root / "global/stations.parquet")
    t = stations[
        [
            "station_id",
            "name",
            "country",
            "lat",
            "lon",
            "count_id",
            "count_default",
            "code_conflict",
        ]
    ].copy()
    t[["lat", "lon"]] = t[["lat", "lon"]].round(6)
    t = t.sort_values(["name", "station_id"])
    index = dict(
        columns=t.columns.to_list(),
        rows=json.loads(t.to_json(orient="values", force_ascii=False)),
    )
    data = json.dumps(
        index, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode()
    (root / "search.json").write_bytes(data)
    (root / "search.json.gz").write_bytes(gzip.compress(data, compresslevel=9, mtime=0))
    geo = stations[stations.has_coordinates & stations.count_default][
        ["station_id", "name", "country", "cohort", "code_conflict", "geometry"]
    ]
    if not geo.is_valid.all() or geo.geometry.isna().any():
        raise ValueError("Check station geometries")
    geo.to_file(root / "stations.fgb", driver="FlatGeobuf", index=False)
    pts = gpd.read_file(root / "stations.fgb")
    if set(pts.station_id) != set(geo.station_id):
        raise ValueError("FlatGeobuf keys")
    mercator = geo[geo.geometry.y.abs() <= 85.05112878]
    mercator.to_crs(3857).to_file(
        root / "stations.pmtiles",
        layer="stations",
        driver="PMTiles",
        dataset_options={
            "DESCRIPTION": "PharosAtlas. Experimental. Not for navigation.",
            "MINZOOM": "0",
            "MAXZOOM": "8",
            "MAX_FEATURES": "50000",
            "MAX_SIZE": "6000000",
            "EXTENT": "8192",
            "BUFFER": "0",
        },
        index=False,
    )
    display = gpd.read_file(root / "stations.pmtiles", layer="stations", zoom_level=8)
    missing = set(mercator.station_id) - set(display.station_id)
    if missing:
        raise ValueError(f"PMTiles missing stations: {len(missing)}")
    return dict(
        geocoded=len(geo),
        maxzoom_ids=display.station_id.nunique(),
        excluded_polar=len(geo) - len(mercator),
    )


def database(root):
    c = duckdb.connect()
    c.execute("SET threads=3")
    c.execute("SET enable_geoparquet_conversion=false")
    c.execute(
        f"ATTACH '{(root / 'pharos.duckdb').as_posix()}' AS pharos (STORAGE_VERSION 'v1.2.0')"
    )
    c.execute("USE pharos")
    counts = {}
    for name, src in TABLES.items():
        path = root / (src + ".parquet")
        c.execute(f"CREATE TABLE {name} AS SELECT * FROM read_parquet(?)", [str(path)])
        counts[name] = c.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
        if counts[name] != pq.read_metadata(path).num_rows:
            raise ValueError(src)
        if name in KEYS:
            c.execute(f"CREATE UNIQUE INDEX key_{name} ON {name}({KEYS[name]})")
    for table, col in [
        ("stations", "count_id"),
        ("components", "parent_light_id"),
        ("components", "station_id"),
        ("fabric", "station_id"),
        ("design_claims", "station_id"),
        ("registers", "candidate_station_id"),
        ("canadian_programs", "station_id"),
        ("membership", "station_id"),
        ("lights", "record_id"),
        ("lights", "entity_id"),
        ("footprints", "light_id"),
        ("stations", "country"),
        ("entities", "qid"),
        ("towers", "station_id"),
        ("event_claims", "station_id"),
    ]:
        c.execute(f"CREATE INDEX lookup_{table}_{col} ON {table}({col})")
    c.execute(
        "CREATE VIEW counted_stations AS SELECT * FROM stations WHERE count_default"
    )
    c.execute("""CREATE VIEW station_signals AS
         SELECT c.*,s.signature,s.timing,s.audio,s.kind AS compiled_kind
         FROM components c LEFT JOIN signal_programs s USING(record_id)
         WHERE c.stratum='catalog'""")
    c.execute("""CREATE VIEW station_lights AS
         SELECT m.station_id,l.*,o.status AS optical_status,o.shard,s.signature,s.timing,s.audio, v.status_evidence,v.optical_mismatch,v.suppress_current_display,v.present_day_claim_allowed
         FROM lights l JOIN membership m USING(entity_id) JOIN optics o USING(light_id)
         JOIN vintage v USING(light_id)
         LEFT JOIN signal_programs s ON s.record_id=l.record_id""")
    c.execute("""CREATE VIEW station_images AS
        SELECT h.* FROM heroes h""")
    c.execute("""CREATE VIEW catalog_light_candidates AS
        SELECT * FROM station_lights WHERE NOT suppress_current_display AND
        status_evidence IN ('listed_active','uscg_snapshot')""")
    c.execute(
        "CREATE TABLE station_assets AS "
        + Path("pipeline/station_assets.sql").read_text()
    )
    c.execute("CREATE UNIQUE INDEX key_station_assets ON station_assets(station_id)")
    c.execute(
        "COPY station_assets TO ? (FORMAT parquet, COMPRESSION zstd)",
        [str(root / (GENERATED["station_assets"] + ".parquet"))],
    )
    counts["station_assets"] = c.execute(
        "SELECT count(*) FROM station_assets"
    ).fetchone()[0]
    for sql, want in [
        ("SELECT count(*) FROM station_assets", counts["stations"]),
        ("SELECT count(embedding_row) FROM station_assets", counts["heroes"]),
        ("SELECT sum(main_lights) FROM station_assets", counts["lights"]),
        (
            "SELECT count(*) FROM station_assets WHERE listed_example_light_id IS NOT NULL AND example_light_id IS NULL",
            0,
        ),
        (
            "SELECT count(*) FROM components ANTI JOIN lights l ON components.parent_light_id=l.light_id WHERE stratum='catalog'",
            0,
        ),
        ("SELECT count(*) FROM station_signals WHERE is_primary", counts["lights"]),
        (
            "SELECT count(*) FROM station_signals WHERE kind IS DISTINCT FROM compiled_kind",
            0,
        ),
        (
            "SELECT count(*) FROM additional_optics ANTI JOIN components USING(record_id,light_id)",
            0,
        ),
        (
            "SELECT count(*) FROM additional_footprints ANTI JOIN additional_optics USING(light_id)",
            0,
        ),
        (
            "SELECT count(*) FROM counted_stations",
            counts["stations"] - counts["code_conflicts"],
        ),
        (
            "SELECT count(*) FROM stations ANTI JOIN counted_stations d ON stations.count_id=d.station_id",
            0,
        ),
        (
            "SELECT count(*) FROM vintage WHERE perm_identity_confirmed AND (identity_disputed OR type_incompatible)",
            0,
        ),
        (
            "SELECT count(*) FROM catalog_light_candidates c JOIN vintage v USING(light_id) WHERE v.identity_disputed OR v.type_incompatible OR v.code_conflict",
            0,
        ),
        (
            "SELECT count(*) FROM footprints JOIN optics USING(light_id) WHERE status='terrain_only_direction_unknown' AND kind!='shadow'",
            0,
        ),
        (
            "SELECT count(*) FROM stations WHERE year_tower_built IS NOT NULL AND date_license IS NULL",
            0,
        ),
        ("SELECT count(*) FROM entities WHERE year_tower_built IS NOT NULL", 0),
        (
            """SELECT count(*) FROM stations WHERE
            (year_first_lit IS NULL) <> (year_first_lit_claim_id IS NULL)
            OR (year_fresnel_upgrade IS NULL) <> (year_fresnel_upgrade_claim_id IS NULL)
            OR year_first_lit >= year_fresnel_upgrade
            OR ((year_first_lit IS NOT NULL OR year_fresnel_upgrade IS NOT NULL)
                AND (date_license IS NULL OR date_source IS NULL OR code_conflict))""",
            0,
        ),
        (
            """SELECT count(*) FROM event_claims WHERE evidence_sha256 IS NULL
            OR raw_sha256 IS NULL OR NOT regexp_full_match(raw_sha256, '[a-f0-9]{64}')
            OR NOT regexp_full_match(evidence_sha256,'[a-f0-9]{64}')
            OR event_precision IS NULL OR event_precision NOT IN ('year','month','day')
            OR (event_precision='day') <> (exhibition_date IS NOT NULL)
            OR (event_precision='month') <> (exhibition_month IS NOT NULL)
            OR (event_precision <> 'year' AND event_type NOT IN ('first_lit','fresnel_conversion'))
            OR (exhibition_date IS NOT NULL AND
                year(CAST(exhibition_date AS DATE)) IS DISTINCT FROM event_year)
            OR (exhibition_month IS NOT NULL AND
                (NOT regexp_full_match(exhibition_month, '[0-9]{4}-(0[1-9]|1[0-2])')
                OR CAST(left(exhibition_month, 4) AS INTEGER) IS DISTINCT FROM event_year))""",
            0,
        ),
        (
            """SELECT count(*) FROM stations s ANTI JOIN event_claims e
            ON e.event_id=s.year_first_lit_claim_id AND e.station_id=s.station_id AND e.event_year=s.year_first_lit
            AND e.event_type='first_lit' WHERE s.year_first_lit_claim_id IS NOT NULL""",
            0,
        ),
        (
            """SELECT count(*) FROM stations s ANTI JOIN event_claims e
            ON e.event_id=s.year_fresnel_upgrade_claim_id AND e.station_id=s.station_id AND e.event_year=s.year_fresnel_upgrade
            AND e.event_type='fresnel_conversion' WHERE s.year_fresnel_upgrade_claim_id IS NOT NULL""",
            0,
        ),
        (
            "SELECT count(*) FROM registers WHERE identity_disputed AND candidate_station_id IS NOT NULL",
            0,
        ),
        (
            "SELECT count(*) FROM registers WHERE source='fr_merimee' AND reported_year_tower_built IS NOT NULL",
            0,
        ),
        (
            "SELECT count(*) FROM registers r LEFT JOIN stations s ON r.candidate_station_id=s.station_id WHERE r.candidate_station_id IS NOT NULL AND s.station_id IS NULL",
            0,
        ),
        (
            "SELECT count(*) FROM design_claims ANTI JOIN membership USING(station_id,entity_id)",
            0,
        ),
        ("SELECT count(*) FROM fabric ANTI JOIN stations USING(station_id)", 0),
        ("SELECT count(*) FROM relief ANTI JOIN stations USING(station_id)", 0),
        ("SELECT count(*) FROM vintage WHERE present_day_claim_allowed", 0),
        (
            "SELECT count(*) FROM vintage WHERE status_evidence='possible_extinction' AND NOT suppress_current_display",
            0,
        ),
        (
            "SELECT count(*) FROM vintage WHERE perm_ref_license_tier IS NOT NULL AND perm_ref_license_tier NOT IN ('public_domain_cc0','permissive_attribution')",
            0,
        ),
        (
            "SELECT count(*) FROM event_claims WHERE treatment_eligible OR review_source IS NULL",
            0,
        ),
        ("SELECT count(*) FROM station_lights", counts["lights"]),
        ("SELECT count(*) FROM station_images", counts["heroes"]),
        (
            "SELECT count(*) FROM heroes ANTI JOIN membership m ON 'wd:'||qid=m.entity_id AND heroes.station_id=m.station_id",
            0,
        ),
        (
            "SELECT count(*) FROM heroes WHERE station_id IN (SELECT station_id FROM heroes GROUP BY 1 HAVING COUNT(*)>1)",
            0,
        ),
        (
            "SELECT count(*) FROM event_claims ANTI JOIN membership USING(station_id,entity_id)",
            0,
        ),
        (
            "SELECT count(*) FROM event_claims WHERE NOT open_redistribution_ok OR review_status!='candidate'",
            0,
        ),
        ("SELECT count(*) FROM details WHERE NOT scored OR scored IS NULL", 0),
        (
            "SELECT count(*) FROM neighbors",
            counts["heroes"] * min(counts["heroes"] - 1, 10),
        ),
        ("SELECT count(*) FROM membership ANTI JOIN stations USING(station_id)", 0),
        ("SELECT count(*) FROM footprints ANTI JOIN optics USING(light_id)", 0),
        (
            "SELECT count(*) FROM neighbors WHERE neighbor=qid OR cosine NOT BETWEEN -1 AND 1",
            0,
        ),
        ("SELECT count(*) FROM neighbors n ANTI JOIN heroes h ON n.neighbor=h.qid", 0),
        ("SELECT count(*) FROM heroes ANTI JOIN details USING(sha1,qid)", 0),
        (
            "SELECT count(*) FROM heroes WHERE NOT license_complete OR NOT chromatic OR NOT candidate",
            0,
        ),
    ]:
        if c.execute(sql).fetchone()[0] != want:
            raise ValueError(sql)
    c.execute("CHECKPOINT pharos")
    c.close()
    return counts


def verify_neighbors(vectors, ids, links, k=10):
    """Check all ranks against a separate float64 search, accepting float32 ties."""
    ids = pd.Index(ids)
    n = len(ids)
    k = min(n - 1, k)
    if (
        not ids.is_unique
        or ids.hasnans
        or len(links) != n * k
        or links.duplicated(["qid", "neighbor"]).any()
        or not links.qid.isin(ids).all()
        or not links.neighbor.isin(ids).all()
        or links.qid.eq(links.neighbor).any()
    ):
        raise ValueError("Invalid KNN membership")
    order = links.assign(_row=ids.get_indexer(links.qid)).sort_values(["_row", "rank"])
    if not np.array_equal(
        order["_row"], np.repeat(np.arange(n), k)
    ) or not np.array_equal(order["rank"], np.tile(np.arange(1, k + 1), n)):
        raise ValueError("Incomplete KNN ranking")
    other = ids.get_indexer(order.neighbor).reshape(n, k)
    actual = order.cosine.to_numpy().reshape(n, k)
    v = vectors.astype(np.float64)
    for start in range(0, n, 128):
        part = slice(start, min(start + 128, n))
        dot = v[part] @ v.T
        np.fill_diagonal(dot[:, start:], -np.inf)
        given = np.take_along_axis(dot, other[part], axis=1)
        best = np.sort(np.partition(dot, n - k, axis=1)[:, -k:], axis=1)[:, ::-1]
        if not np.allclose(given, actual[part], atol=2e-6, rtol=0) or not np.allclose(
            given, best, atol=2e-6, rtol=0
        ):
            raise ValueError("Incorrect KNN score or rank")


def check_vision(root):
    heroes = pd.read_parquet(root / "hybrid/hero_candidates.parquet")
    vectors = np.load(root / "hybrid/dinov2.npy", allow_pickle=False)
    knn = pd.read_parquet(root / "hybrid/knn.parquet")
    if (
        vectors.dtype != np.float32
        or vectors.shape != (len(heroes), 1024)
        or not np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-5)
    ):
        raise ValueError("DINO layout")
    ix = heroes.set_index("qid").embedding_row
    if sorted(ix) != list(range(len(heroes))):
        raise ValueError("Index vector")
    verify_neighbors(vectors, ix.sort_values().index, knn)


def check_relief(root):
    """Check random-access byte ranges, not only the container checksum."""
    import hashlib

    folder = root / "relief"
    info = json.loads((folder / "report.json").read_bytes())
    if any(sha(folder / k) != v for k, v in info["sha256"].items()):
        raise ValueError("Stale terrain snapshot")
    known = set()
    for label in ("world", "potential"):
        d = pd.read_parquet(root / label / "optics.parquet")
        known.update(d.loc[d.samples.notna(), "station_id"])
    st = pd.read_parquet(
        root / "global/stations.parquet", columns=["station_id", "has_coordinates"]
    )
    expected = set(st.loc[st.has_coordinates, "station_id"]) - known
    index = pd.read_parquet(folder / "lookup.parquet")
    if set(index.station_id) != expected or len(index) != len(expected):
        raise ValueError("Incomplete residual terrain partition")
    if index.status.eq("unavailable").ne(index.offset.isna()).any():
        raise ValueError("Incorrect range validity")
    with (folder / "thresholds.bin").open("rb") as stream:
        for item in index[index.offset.notna()].sort_values("offset").itertuples():
            if stream.tell() != item.offset or item.size <= 0:
                raise ValueError("Non-adjacent terrain range")
            blob = stream.read(item.size)
            if (
                len(blob) != item.size
                or hashlib.sha256(blob).hexdigest() != item.sha256
            ):
                raise ValueError("Relief range checksum")
            if pd.notna(item.focal_index):
                if (
                    item.status != "reported_focal_geometry"
                    or item.levels[item.focal_index - 1] != item.focal_m
                ):
                    raise ValueError("Unsubstantiated focal height")
            elif item.status != "height_scenarios_only":
                raise ValueError("Invalid scenario class")
        if stream.read(1):
            raise ValueError("Trailing terrain bytes")


def check_extensions(root):
    check_relief(root)
    side = root / "separate"

    def receipt(name):
        return json.loads((side / name / "report.json").read_bytes())

    def data(name):
        return pd.read_parquet(side / (name + ".parquet"))

    annual = receipt("annual")
    if (
        annual["causal_eligible"]
        or data("annual/statab155").eligible_for_causal_inference.any()
        or any(sha(Path(p)) != h for p, h in annual["inputs"].items())
        or any(sha(side / "annual" / p) != h for p, h in annual["assets"].items())
    ):
        raise ValueError("Stale retrospective totals")
    context = json.loads((side / "transfer/contextual.json").read_bytes())
    if (
        context["gate"] != "research_only"
        or any(sha(Path(p)) != h for p, h in context["inputs"].items())
        or sha(side / "transfer/contextual.parquet") != context["sha256"]
    ):
        raise ValueError("Stale provider challenge")
    support = json.loads((side / "transfer/support.json").read_bytes())
    if (
        support["gate"] != "research_only"
        or support["code_sha256"] != sha(Path("pipeline/support.py"))
        or any(sha(Path(p)) != h for p, h in support["inputs"].items())
        or sha(side / "transfer/support.parquet") != support["scores_sha256"]
        or sha(side / "transfer/pairs.parquet") != receipt("transfer")["pairs_sha256"]
    ):
        raise ValueError("Stale classifier comparison")
    from .role_verify import validate_roles

    validate_roles(side)
    from .case_index import verify as verify_cases

    verify_cases(side / "judgments")
    from .canadian_screen import verify as verify_canada

    verify_canada(side / "canada")
    estonia = receipt("estonia")
    if (
        estonia["gate"] != "aggregate_audit_only"
        or estonia["admission_changed"]
        or estonia["initial_is_first_light"]
        or any(sha(Path(p)) != h for p, h in estonia["inputs"].items())
    ):
        raise ValueError("Stale Estonian audit")
    for name in ("england", "irish", "usgs", "dea"):
        report = receipt(name)
        for src, expected in report["inputs"].items():
            if sha(Path(src)) != expected:
                raise ValueError("Stale " + name)
        for key, expected in report["outputs"].items():
            if sha(side / name / (key if "." in key else key + ".parquet")) != expected:
                raise ValueError(name + " checksum")
    a = data("irish/references")
    b = data("irish/sensitivity")
    c = data("irish/proximity")
    stations = set(
        pd.read_parquet(
            root / "global/stations.parquet", columns=["station_id"]
        ).station_id
    )
    if (
        a.causal_eligible.any()
        or a.position_observed.any()
        or b.historical_exposure.notna().any()
        or not set(c.station_id) <= stations
        or not set(c.reference_id) <= set(a.reference_id)
        or not set(b.reference_id) <= set(c.reference_id)
    ):
        raise ValueError("Ineligible place-based evidence")
    if (
        receipt("england")["calibrated"]
        or receipt("dea")["calibrated"]
        or receipt("dea")["gate"] != "external_comparison_only"
        or receipt("usgs")["calibrated"]
        or receipt("usgs")["code"] != sha(Path("pipeline/usgs.py"))
        or data("england/breaks").historical_or_structural_risk.any()
    ):
        raise ValueError("Unsupported risk inference")
    for key, expected in receipt("spreads")["sha256"].items():
        if sha(side / "spreads" / key) != expected:
            raise ValueError("Folio checksum")
    if (
        data("spreads/pairs").causal_eligible.any()
        or data("passages/passages").causal_eligible.any()
        or data("passages/review").causal_eligible.any()
        or sha(side / "passages/review.parquet") != receipt("passages")["review_sha256"]
    ):
        raise ValueError("Unverified OCR panel")
    if sha(side / "passages/passages.parquet") != receipt("passages")["sha256"]:
        raise ValueError("Passage checksum")
    anchors = data("passages/anchors")
    linked = json.loads((side / "passages/anchors.json").read_bytes())
    if (
        any(sha(Path(src)) != h for src, h in linked["inputs"].items())
        or sha(side / "passages/anchors.parquet") != linked["output"]
        or len(anchors) != linked["rows"]
        or anchors.explicit_stratum.sum() != 13
        or anchors.position_observed.any()
        or anchors.causal_eligible.any()
        or anchors.historical_exposure.notna().any()
        or anchors.reference_lat.count() != linked["references"]
        or not anchors.reference_lat.notna().equals(anchors.gazetteer_id.notna())
    ):
        raise ValueError("Undocumented incident position or exposure")
    outlines = data("profiles/outlines")
    report = receipt("profiles")
    if (
        report["sha256"] != sha(side / "profiles/outlines.parquet")
        or report["admitted"] != len(outlines)
        or report["withheld_without_review"] != 0
        or report["n_reviewed"] != report["screened"]
        or not outlines.review.eq("complete").all()
        or not outlines.status.eq("screened").all()
        or outlines.physical_width_known.any()
        or outlines.orthographic.any()
        or not outlines.height_anchor_mm.gt(0).all()
    ):
        raise ValueError("Unreviewed or mislabelled silhouette")
    for contour in outlines.xy_height_units:
        a = np.stack(contour)
        if (
            a.shape[1] != 2
            or not np.isfinite(a).all()
            or a[:, 1].min() != 0
            or a[:, 1].max() != 1
        ):
            raise ValueError("Invalid outline scale")
    heroes = pd.read_parquet(root / "hybrid/hero_candidates.parquet")
    if len(
        heroes.merge(outlines, on=["sha1", "station_id", "qid"], validate="1:1")
    ) != len(outlines):
        raise ValueError("Outdated source photo")


def inventory(root):
    meta = {}
    for path in sorted(root.rglob("*")):
        if (
            not path.is_file()
            or path.parent == root
            and path.name in ["manifest.json", "SHA256SUMS"]
        ):
            continue
        key = path.relative_to(root).as_posix()
        row = dict(bytes=path.stat().st_size, sha256=sha(path))
        if path.suffix == ".parquet":
            md = pq.ParquetFile(path)
            row["rows"] = md.metadata.num_rows
            row["schema"] = {a.name: str(a.type) for a in md.schema_arrow}
            if b"geo" in (md.schema_arrow.metadata or {}):
                row["crs"] = "EPSG:4326"
        meta[key] = row
    return meta


def stage_triage(root):
    """Expose credited records and optional P18 alternatives without changing hero selection."""
    from .triage import inventory, license_ok, pool

    src = OUT / "hybrid/triage.parquet"
    coverage = json.loads((root / "hybrid/media_coverage.json").read_bytes())
    if sha(src) != coverage["input_hashes"][str(src)]:
        raise ValueError("Stale Commons review")
    ranked = pd.read_parquet(src)
    eligible = ranked[ranked.license_complete & ranked.sha1.isin(pool().sha1)].copy()
    originals = inventory()
    grouped = originals[originals.sha1.isin(eligible.sha1)].groupby("sha1")
    if (
        len(eligible) != coverage["eligible_encoded"]
        or not eligible.sha1.is_unique
        or not license_ok(eligible).all()
        or grouped[["qid", "Artist", "LicenseShortName", "LicenseUrl"]]
        .nunique(dropna=False).gt(1).any().any()
    ):
        raise ValueError("Inconsistent Commons metadata")
    primary = pd.read_parquet(root / "hybrid/hero_candidates.parquet")
    optional = eligible[
        ~eligible.station_id.isin(primary.station_id)
        & eligible.origin.eq("P18")
        & ~eligible.reviewed
        & eligible.gallery_decision.eq("not_screened")
        & eligible.chromatic
        & eligible.top.eq(0)
    ].sort_values(["joint_score", "sha1"], ascending=[False, True])
    eligible["fallback_p18"] = eligible.sha1.isin(optional.drop_duplicates("station_id").sha1)
    eligible.drop(columns=["row_id", "scores"]).to_parquet(
        root / "hybrid/triage.parquet", compression="zstd", index=False
    )


def pack(root):
    from .projection import build as reconcile, ROOT as reviewed

    from .canadian_signals import build as canadian_signals
    from .daymarks import build as daymarks

    reconcile()
    canadian_signals(reviewed)
    daymarks()
    sources = set(json.loads((reviewed / "projection.json").read_bytes())["hashes"]) | {
        "counted_coverage.csv",
        "registers.json",
        "projection.json",
    }
    for src in [n + ".parquet" for n in TABLES.values()] + EXTRA:
        if src == "fabric/public.parquet":
            if (
                pd.read_parquet(OUT / src, columns=["source"])
                .source.eq("historian")
                .any()
            ):
                raise ValueError("Rebuild fabric with the third-party credit screen")
        if Path(src).parent == Path("global") and Path(src).name in sources:
            copy(root, "reviewed/" + src, src)
        else:
            copy(root, src)
    stage_triage(root)
    copy(root, "reviewed/global/jcg.parquet", "separate/history/jcg.parquet")
    for group, paths in SIDE.items():
        for path in paths:
            if path == "research_only/transfer/pairs.parquet":
                copy(
                    root,
                    "research_only/transfer/pairs_public.parquet",
                    "separate/transfer/pairs.parquet",
                )
            elif path == "research_only/nearby/dated_claims.parquet":
                # Audit hypotheses remain side data. No excerpts or permissive flag from the original resolver.
                f = pd.read_parquet(OUT / path)
                f = f.drop(columns=f.filter(regex="^evidence_").columns)
                f["open_redistribution_ok"] = False
                f.to_parquet(
                    root / "separate/nearby/dated_claims.parquet",
                    index=False,
                    compression="zstd",
                )
            else:
                copy(root, path, "separate/" + group + "/" + Path(path).name)
    for layer, label in LAYERS.items():
        if layer != "world":
            if layer != "potential":
                for name in ("source.json", "sectors.parquet"):
                    copy(root, layer + "/" + name)
            for name in (
                "report.json",
                "optics.parquet",
                "footprints.parquet",
                "photometry.parquet",
                "dem_manifest.json",
            ):
                copy(root, layer + "/" + name)
        report = json.loads((root / layer / "report.json").read_bytes())
        if not report["strict"] or report["processed"] != report["requests"]:
            raise ValueError("Incomplete grid analysis")
        manifests = sorted((OUT / layer / "vectors").glob("*/*/manifest.json"))
        if report["shards"] != len(manifests):
            raise ValueError("Missing receipts")
        for manifest in manifests:
            f = json.loads(manifest.read_bytes())
            for file in [*f["sha256"], manifest.name]:
                src = manifest.parent / file
                if file != manifest.name and sha(src) != f["sha256"][file]:
                    raise ValueError(src)
                copy(root, src.relative_to(OUT))
        shards = pd.read_parquet(root / layer / "footprints.parquet").shard.unique()
        if len(shards) != report["vector_shards"]:
            raise ValueError("Vector layer drift")
        tiles = layer + "/tiles/"
        copy(root, tiles + "manifest.json")
        receipt = json.loads((root / tiles / "manifest.json").read_bytes())
        if receipt["layer"] != label or set(receipt["inputs"]) != set(shards):
            raise ValueError("PMTiles inputs do not match vector index")
        matrix = pd.read_parquet(root / layer / "footprints.parquet")
        expected = (
            (
                matrix.kind
                + "-"
                + matrix.visibility_nm.astype(int).astype(str)
                + ".pmtiles"
            )
            .value_counts()
            .to_dict()
        )
        if {k: v["features"] for k, v in receipt["archives"].items()} != expected:
            raise ValueError("Scenario cardinality mismatch")
        for name, item in receipt["archives"].items():
            copy(root, tiles + name)
            file = root / tiles / name
            if sha(file) != item["sha256"] or file.stat().st_size != item["bytes"]:
                raise ValueError("PMTiles digest mismatch")
        for shard in shards:
            if receipt["inputs"][shard] != sha(root / shard / "views.pmtiles"):
                raise ValueError("Stale PMTiles source")
            if (
                not shard.startswith(layer + "/vectors/")
                or not (root / shard / "views.pmtiles").exists()
            ):
                raise ValueError(shard)
    p = pd.read_parquet(root / "potential/optics.parquet")
    g = pd.read_parquet(root / "world/optics.parquet")
    if (
        p.station_id.isin(g[g.samples.notna()].station_id).any()
        or p.status.eq("visible").any()
    ):
        raise ValueError("Misleading potential layer")
    osm = pd.read_parquet(root / "separate/odbl/views/optics.parquet")
    if (
        not osm.light_id.str.startswith("osm:").all()
        or osm.loc[osm.samples.notna(), "station_id"]
        .isin(
            set(g.loc[g.samples.notna(), "station_id"])
            | set(p.loc[p.samples.notna(), "station_id"])
        )
        .any()
    ):
        raise ValueError("Overlapping ODbL coverage")
    process = root / "separate/maritime"
    audit = json.loads((process / "report.json").read_bytes())
    if (
        audit["publishable"]
        or audit["estimate"] is not None
        or any(sha(Path(k)) != v for k, v in audit["inputs"].items())
    ):
        raise ValueError("Stale maritime evidence")
    for name, digest in audit["outputs"].items():
        if sha(process / (name + ".parquet")) != digest:
            raise ValueError("Unexpected maritime output")
    from .episode_support import build as build_support

    from .shipweather import stage as stage_observations

    build_support(root)
    stage_observations(root)
    from .census_losses import stage as stage_census

    stage_census(root)
    records = pd.read_parquet(process / "losses.parquet")
    assoc = pd.read_parquet(process / "station_losses.parquet")
    ctx = pd.read_parquet(process / "optical_context.parquet")
    stations = pd.read_parquet(root / "global/stations.parquet", columns=["station_id"])
    if (
        records.causal_eligible.any()
        or ctx.historical_exposure.notna().any()
        or not assoc.station_id.isin(stations.station_id).all()
        or not assoc.reference_id.isin(records.reference_id).all()
    ):
        raise ValueError("Invalid station-loss joins")
    for name in ("references", "nearby", "modern_context"):
        r = pd.read_parquet(root / ("separate/nearby/" + name + ".parquet"))
        if name == "references":
            ref = set(r.reference_id)
            if r.causal_eligible.any():
                raise ValueError("Unreviewed archive entry")
        elif not set(r.reference_id) <= ref:
            raise ValueError("Unknown reference")
    if r.historical_exposure.notna().any():
        raise ValueError("Modern optics leaked into historical inference")
    obs = pd.read_parquet(root / "separate/coast/coast.parquet").reset_index()
    obs["entity_id"] = obs.site_id.where(
        ~obs.site_id.str.startswith("Q"), "wd:" + obs.site_id
    )
    lookup = pd.read_parquet(root / "global/membership.parquet")
    coverage = obs[["site_id", "entity_id"]].merge(
        lookup, on="entity_id", validate="1:1"
    )
    if len(coverage) != len(obs):
        raise ValueError("Unmapped coastal geometry")
    coverage.to_parquet(root / "separate/coast/entity_links.parquet", index=False)
    status = json.loads((root / "separate/research/eligibility.json").read_text())
    if status["publishable"] or any(
        d["estimate"] is not None for d in status["designs"].values()
    ):
        raise ValueError("Unexpected effect in screening artifact")
    if any(
        sha(Path(name)) != digest for name, digest in status["inputs_sha256"].items()
    ):
        raise ValueError("Stale historical audit")
    from .observability import stage as stage_windows

    write(
        root / "causal_status.json",
        {
            "publishable": False,
            "designs": status["designs"],
            "support_windows": stage_windows(root),
        },
    )
    (
        root / "NOTICE.txt"
    ).write_text("""PharosAtlas — experimental research snapshot. Not for navigation.
Local evaluation only until source, station status and rights review is complete.
Preserve attribution and verify source-specific terms in docs/FRONTEND_DATA_CONTRACT.md.
No binary photographs included. Individual file terms in hybrid/hero_candidates.parquet
and hybrid/triage.parquet. Optional P18 images are uncurated. Preserve individual credits.
The separate/odbl directory is © OpenStreetMap contributors, ODbL 1.0.
https://www.openstreetmap.org/copyright
potential/ is unrestricted terrain line-of-sight at a reported focal height with no sector evidence.
No optical layer attests current operation or historical exposure.
separate/flan combines F-LAN census heights and night ranges with contemporary Copernicus
terrain. Historical positions, vertical datum, sector limits and incident weather remain uncertain.
separate/shom/census_* are isolated CC BY-SA 4.0 sensitivity comparisons only.
Use counted_stations for aggregate station counts. Do not add potential or additional candidates to them.
The additional overlay mixes secondary signals and unconfirmed fixed towers. Filter by stratum.
Conflicts are unresolved. count_id is a counting convention only. Do not join facts by count_id.
hydro/ uses SHOM Balisage June 2026 (Licence Ouverte 2.0) and Väylävirasto December 2026 (CC BY 4.0).
Derived data. Individual attributions, terms and links in optics.parquet and separate/vintages.
Terrain is Copernicus DEM GLO-30. Retain the attribution in each vector NOTICE.txt.
Vintage checks reference the national sources in global/vintage.parquet.
relief/ is a conditional terrain model, never evidence of emission or operational status.
National records are source observations, including buoys. Preserve per-record licences and URLs.
Photographic profiles are adaptations of Commons images. Attribution, changes and original licence
must follow each derivative. They are projected contours with unverified dimensions.
Separate England products derive from Environment Agency NCERM 2024 and 2022 DTM. No property risk use.
Separate US shoreline comparison derives from USGS, Henderson et al. 2026, CC0 1.0.
https://doi.org/10.5066/P14MTEZ3. Historical slopes are not recent measurements or forecasts.
Irish positions are uncertain coastal place estimates. Do not present as measured loss sites.
All multimedia credits must be preserved. Treat Commons attribution strings as untrusted text.
separate/shom/ is a derived subset of SHOM Epaves et obstructions, CC BY-SA 4.0.
https://services.data.shom.fr/INSPIRE/wfs and https://creativecommons.org/licenses/by-sa/4.0/
Subset, date screening, distances and modern optical joins by PharosAtlas. Keep separate.
For census checks credit F-LAN, https://doi.org/10.5281/zenodo.4597013 (CC BY 4.0).
Japan Coast Guard, PDL 1.0, accessed 2026-12-15. PharosAtlas transcribed the numbered cards,
linked Japanese names with Wikidata and reviewed first service separately. Links in separate/history/jcg.parquet.
出典：海上保安庁ホームページ（https://www.kaiho.mlit.go.jp/soshiki/koutsuu/kikaku/kourohyousikipanfu.pdf）
海上保安庁の資料をもとにPharosAtlasが加工して作成。
US chronology includes the US Light-House Board annual reports, US Coast Guard (including CG-232)
and National Park Service records. Excluded third-party credits are retained only in research.
For first exhibitions and lens changes credit Ponts et Chaussées (ENPC),
Imprimerie impériale (1861, National Library of Scotland via Internet Archive, facts only),
Ministère de la Culture (Mérimée),
DIRM Nord Atlantique-Manche Ouest (Licence Ouverte 2.0, factual dates only),
and Taiwan Maritime and Port Bureau. Individual links and licences follow each event.
© Crown copyright. Data supplied by National Records of Scotland. OGL v3.
Contains information licensed under the Open Government Licence – Canada (v2.0).
Historical Canadian dates also credited to Edward F. Bush, Indian and Northern Affairs Canada (1975).
Australian dates from AMSA heritage plans, the Queensland Heritage Register and
the Victorian Heritage Database, Heritage Council of Victoria (CC BY 4.0). Facts normalized to station events.
New Zealand dates from the Marine Department (AJHR via Papers Past, indexed extracts)
and Department of Conservation (CC BY 4.0, reduced to year).
Events are claims. Verify each transcription and licence before further use.
Ship observations derived from ICOADS Release 3.1.0 (1800–1913), NSF NCAR GDEX,
https://doi.org/10.5065/D6ZS2TR3 (CC BY 4.0). Aggregation and classification by PharosAtlas.
No vessel passage counts or reconstructed weather at the incident.
separate/dea/ includes derived annual comparisons and selected point attributes for 2017-2025.
Bishop-Taylor, R., Nanson, R., Sagar, S., Lymburner, L. Digital Earth Australia Coastlines.
© Commonwealth of Australia (Geoscience Australia). https://knowledge.dea.ga.gov.au/data/product/dea-coastlines/
CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ . Changes by PharosAtlas. No endorsement.
separate/canada/ references Department of Marine and Fisheries sessional papers on Internet Archive.
The index contains tentative links to Nova Scotia Marine Heritage Database records via separate/maritime/.
No scan images, asserted incident identities or causal results. Verify source rights before redistribution.
separate/estonia/ contains aggregate checks only. No marker data are redistributed.
separate/judgments/ indexes scans and OCR of maritime inquiries on Internet Archive.
These are unverified readings and model evidence positions, never counts of additional losses.
Place references from GeoNames (CC BY 4.0), https://www.geonames.org/. Selected and matched to case evidence.
Do not merge separate/ into the independent catalog or ship its contents without a rights review.
""")
    points = catalogue(root)
    print(points, flush=True)
    counts = database(root)
    check_vision(root)
    coverage = json.loads((root / "hybrid/media_coverage.json").read_bytes())
    if (
        any(sha(Path(src)) != h for src, h in coverage["input_hashes"].items())
        or any(sha(root / "hybrid" / src) != h for src, h in coverage["assets"].items())
        or counts["heroes"] != coverage["heroes"]
        or counts["shortlist"] != coverage["shortlist"]
    ):
        raise ValueError("Stale Commons coverage")
    check_extensions(root)
    env = {**os.environ, "NODE_PATH": str(Path("_local/wasm/node_modules").resolve())}
    wasm = subprocess.run(
        ["node", "pipeline/check_wasm.cjs", str(root)],
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    test = json.loads(wasm.stdout.strip().splitlines()[-1])
    print(test, flush=True)
    assets = inventory(root)
    write(
        root / "manifest.json",
        dict(
            schema_version="0.5.6",
            release_ready=False,
            points=points,
            table_rows=counts,
            wasm=test,
            files=assets,
        ),
    )
    hashes = {key: v["sha256"] for key, v in assets.items()}
    hashes["manifest.json"] = sha(root / "manifest.json")
    (root / "SHA256SUMS").write_text(
        "".join(f"{k}  {f}\n" for f, k in sorted(hashes.items()))
    )
    print(
        len(assets),
        sum(x["bytes"] for x in assets.values()),
        sha(root / "manifest.json"),
    )


def publish():
    with tempfile.TemporaryDirectory(dir=OUT, prefix=".pack-") as temp:
        p = Path(temp) / "release"
        p.mkdir()
        try:
            pack(p)
        except subprocess.CalledProcessError as e:
            print(e.stderr[-1400:])
            raise
        if DEST.exists():
            if not (DEST / "manifest.json").exists():
                raise FileExistsError(DEST)
            DEST.rename(Path(temp) / "old")
        try:
            p.rename(DEST)
        except BaseException:
            if (Path(temp) / "old").exists():
                (Path(temp) / "old").rename(DEST)
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", action="store_true")
    if parser.parse_args().verify:
        inventory_files = inventory(DEST)
        manifest = json.loads((DEST / "manifest.json").read_bytes())
        if inventory_files != manifest["files"]:
            raise ValueError("Unexpected or changed release contents")
        lines = (DEST / "SHA256SUMS").read_text().splitlines()
        if len(lines) != len(inventory_files) + 1 or {
            line.split("  ", 1)[1] for line in lines
        } != set(inventory_files) | {"manifest.json"}:
            raise ValueError("Incomplete checksums")
        for line in lines:
            expected, name = line.split("  ", 1)
            if sha(DEST / name) != expected:
                raise ValueError(name)
        print("Verified", sha(DEST / "manifest.json"))
    else:
        publish()
