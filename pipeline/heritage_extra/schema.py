"""Strict schema contract, closed vocabularies, and deterministic claim builder."""

from __future__ import annotations

import hashlib
import re
from typing import Any

import pandas as pd

EXPECTED_RELEASE_MANIFEST_SHA256 = (
    "20da3f6e0cc3ba620e0ef1dfa197d1283f8c6a1669b04a1a9fe28ad26cb5bd5d"
)

CLAIM_COLUMNS = [
    "claim_id",
    "station_id",
    "entity_id",
    "country",
    "domain",
    "attribute",
    "value",
    "value_num",
    "value_int",
    "value_date",
    "value_unit",
    "value_precision",
    "raw_value",
    "raw_term_id",
    "semantic_scope",
    "is_first_lit_claim",
    "is_substituting_release",
    "color_source_guard",
    "temporal_guard",
    "source",
    "source_kind",
    "source_record_id",
    "source_station_type",
    "identity_tier",
    "identity_basis",
    "identity_evidence",
    "identity_distance_m",
    "identity_next_gap_m",
    "license",
    "license_url",
    "rights_tier",
    "attribution",
    "source_url",
    "raw_file",
    "raw_sha256",
    "locator",
    "evidence_sha256",
    "status",
    "quarantine_reason",
    "baseline_relation",
    "conflict_detail",
    "notes",
]

DOMAINS = {"architecture", "history", "heritage", "lifecycle", "optics"}

ATTRIBUTES = {
    # Architecture
    "tower_height_m": "architecture",
    "lamp_above_ground_m": "optics",
    "daymark_above_ground_m": "architecture",
    "structure_base_color": "architecture",
    "structure_color_sequence": "architecture",
    "structure_color_pattern": "architecture",
    "item_color": "architecture",
    "structure_shape": "architecture",
    "item_shape": "architecture",
    "material": "architecture",
    "structural_system": "architecture",
    "architectural_style": "architecture",
    "foundation_type": "architecture",
    "structure_condition": "architecture",
    "architect_or_engineer": "architecture",
    "structure_category_official": "architecture",
    "owner_or_operator": "architecture",
    # Optics
    "fresnel_order": "optics",
    "optic_focal_mm": "optics",
    "optic_maker": "optics",
    "original_optic_raw": "optics",
    "optic_type_official": "optics",
    # Heritage
    "heritage_register_id": "heritage",
    "heritage_protection_status": "heritage",
    "heritage_designation_date": "heritage",
    "public_access": "heritage",
    # History (never canonical first_lit)
    "station_established_year": "history",
    "tower_built_year": "history",
    "construction_year_official": "history",
    "construction_start_year": "history",
    "construction_year_tokens": "history",
    "construction_century": "history",
    "heritage_datation_raw": "history",
    "optic_original_year": "history",
    "optic_replacement_year": "history",
    "replacement_tower_lit_year": "history",
    "tower_lighting_reported_date": "history",
    "opening_year_reported": "history",
    "first_construction_year_reported": "history",
    "census_first_seen_year": "history",
    "census_first_lenticular_year": "history",
    "census_optic_type": "history",
    "start_date_raw": "history",
    # Lifecycle
    "service_entry_p729": "lifecycle",
    "dissolved_or_abolished_p576": "lifecycle",
    "service_automated_year": "lifecycle",
    "service_demanned_year": "lifecycle",
    "service_deactivated_year": "lifecycle",
    "service_status_official": "lifecycle",
}

COLOR_ATTRIBUTES = {
    "structure_base_color",
    "structure_color_sequence",
    "structure_color_pattern",
    "item_color",
}

TEMPORAL_ATTRIBUTES = {
    "heritage_designation_date",
    "station_established_year",
    "tower_built_year",
    "construction_year_official",
    "construction_start_year",
    "construction_year_tokens",
    "construction_century",
    "heritage_datation_raw",
    "optic_original_year",
    "optic_replacement_year",
    "replacement_tower_lit_year",
    "tower_lighting_reported_date",
    "opening_year_reported",
    "first_construction_year_reported",
    "census_first_seen_year",
    "census_first_lenticular_year",
    "start_date_raw",
    "service_entry_p729",
    "dissolved_or_abolished_p576",
    "service_automated_year",
    "service_demanned_year",
    "service_deactivated_year",
}

PERMISSIVE_TIERS = {"public_domain", "cc0", "permissive_attribution"}

RIGHTS_TIERS = {
    "public_domain",
    "cc0",
    "permissive_attribution",
    "sharealike",
    "odbl",
    "noncommercial",
    "restricted_reference",
}

SOURCE_KINDS = {
    "official_hydrographic",
    "official_heritage",
    "official_archive_curated",
    "academic_dataset",
    "crowdsourced_kb",
    "crowdsourced_map",
    "secondary_wiki",
}

IDENTITY_TIERS = {
    "direct_key",
    "release_link",
    "corroborated_multilingual",
    "corroborated_region_name",
    "weak_or_disputed",
}

COLOR_GUARDS = {
    "not_applicable",
    "structure_or_daymark_field",
    "wikidata_item_unqualified",
}

TEMPORAL_GUARDS = {
    "not_applicable",
    "service_entry_not_first_lit",
    "dissolution_or_end",
    "construction_or_modification",
    "establishment_not_first_lit",
    "census_observation_not_first_lit",
    "designation_date_not_first_lit",
    "optic_event_not_first_lit",
    "opening_or_commission_not_first_lit",
    "reported_lighting_unverified_as_first_lit",
    "replacement_tower_lighting_not_first_lit",
    "lifecycle_operation_event",
    "unparsed_or_heritage_datation",
    "osm_start_date_not_first_lit",
}

STATUSES = {"usable", "candidate", "conflict"}

BASELINE_RELATIONS = {
    "new_vs_all_release",
    "new_vs_core_present_in_aux",
    "corroborates_release",
    "refines_release",
    "conflicts_release",
    "uncompared_candidate",
}

# Standard Wikidata single-color QIDs (validated against NGA 427/460=92.8% and FI Vayla 351/353=99.4%).
# Compound/rare QIDs (Q106231338, Q543923, Q194191, Q90812259, Q101090528, etc.) are intentionally
# NOT guessed and are routed to candidates.parquet with reason='unverified_color_qid'.
WD_P462_MAP = {
    "Q23444": "white",
    "Q3142": "red",
    "Q23445": "black",
    "Q42519": "gray",
    "Q3133": "green",
    "Q943": "yellow",
    "Q39338": "orange",
    "Q1088": "blue",
    "Q47071": "brown",
}

# Wikidata P1419 QIDs verified against data/raw/wikidata/design_terms.json
WD_P1419_MAP = {
    "Q34132": "round or cylindrical",  # cylinder
    "Q107436866": "round or cylindrical",  # circular
    "Q59564206": "round or cylindrical",  # round
    "Q17278": "round or cylindrical",  # circle
    "Q9090332": "conical",  # truncated cone
    "Q2657438": "conical",  # conical
    "Q164": "square or rectangular",  # square
    "Q36810": "square or rectangular",  # quadrilateral
    "Q209": "square or rectangular",  # rectangle
    "Q166080": "polygonal",  # octagon
    "Q3100797": "polygonal",  # octagonal prism
    "Q83043": "polygonal",  # hexagon
    "Q2225206": "polygonal",  # hexagonal prism
    "Q1067731": "polygonal",  # pentagonal prism
    "Q1193827": "polygonal",  # triangular prism
    "Q19821": "polygonal",  # triangle
    "Q1075704": "pyramidal",  # square pyramid
    "Q5748768": "pyramidal",  # hexagonal pyramid
    "Q55455166": "pyramidal",  # truncated square pyramid
    "Q3358290": "pyramidal",  # pyramid
}

WD_P1419_EXCLUDED = {
    "Q174782": "wrong_wikidata_sense_plaza",
    "Q846235": "generic_shape_qid_frustum",
    "Q180544": "generic_shape_qid_prism",
}

# IHO S-57 Appendix A / B standard enumerations (structure/landmark attributes only, NEVER LIGHTS)
S57_COLOUR = {
    "1": "white",
    "2": "black",
    "3": "red",
    "4": "green",
    "5": "blue",
    "6": "yellow",
    "7": "gray",
    "8": "brown",
    "9": "amber",
    "10": "violet",
    "11": "orange",
    "12": "magenta",
    "13": "pink",
}

S57_COLPAT = {
    "1": "horizontal bands",
    "2": "vertical stripes",
    "3": "diagonal or spiral",
    "4": "checkerboard",
    "5": "other pattern",  # stripes (direction unknown)
    "6": "border stripe",
}

S57_NATCON = {
    "1": "masonry",  # system (not specific stone vs brick)
    "2": "concrete",
    "3": "stone",  # loose boulders
    "4": "concrete",  # hard surfaced -> skip below? handled conservatively
    "6": "wood",
    "7": "metal",
    "8": "fibreglass",  # glass reinforced plastic (GRP)
}
# Note: in S-57 NATCON: 1=masonry, 2=concreted, 6=wooden, 7=metal, 8=GRP, 11=latticed.
# Exclude 3 (loose boulders), 4 (hard surfaced), 5 (unsurfaced), 9 (painted).
S57_NATCON_MATERIAL = {"2": "concrete", "6": "wood", "7": "metal", "8": "fibreglass"}
S57_NATCON_SYSTEM = {"1": "masonry", "11": "open_framework"}

# S-57 CATLMK values compatible with lighthouse/tower structures (explicitly excludes 19=windmotor, 3=chimney, 4=dish aerial, etc.)
S57_CATLMK_ALLOWED = {"1", "7", "9", "10", "12", "17", "20"}

# Finnish Väylävirasto paivatunnusten_tiedot terms
FI_COLOUR = {
    "valkoinen": "white",
    "punainen": "red",
    "musta": "black",
    "harmaa": "gray",
    "vihreä": "green",
    "keltainen": "yellow",
    "oranssi": "orange",
    "sininen": "blue",
    "ruskea": "brown",
}

FI_PATTERN = {
    "yksivärinen": "solid",
    "vaakavyöt ylhäältä lukien": "horizontal bands",
    "pystyraidat": "vertical stripes",
    "yläosa/alaosa": "upper/lower",
    "vasen/oikea": "other pattern",
    "ruudut": "checkerboard",
}

# Explicit 3D structure shapes only; excludes flat daymark boards (Suorakaide, Kolmio, Suunnikas)
FI_SHAPE = {
    "majakkatorni": "tower",
    "lieriömäinen": "round or cylindrical",
    "pyöreä": "round or cylindrical",
    "putkimainen": "round or cylindrical",
    "kartiomainen": "conical",
    "neliömäinen": "square or rectangular",
    "pylväsmäinen": "column or pillar",
    "sukkulamainen": "conical",
    "loistokoju": "hut or kiosk",
    "torni": "tower",
    "masto": "skeletal",
}
FI_BOARD_SHAPES = {"suorakaide", "kolmio", "suunnikas"}

# Dutch Rijkswaterstaat obj_kleur
NL_COLOUR = {
    "wit": "white",
    "rood": "red",
    "zwart": "black",
    "grijs": "gray",
    "groen": "green",
    "geel": "yellow",
    "oranje": "orange",
    "blauw": "blue",
    "bruin": "brown",
}

# Norwegian Kystverket underbygg_type -> (material, structural_system, shape)
KYST_UNDERBYGG = {
    "Støpejernstårn": ("cast_iron", None, "tower"),
    "Stein tårn": ("stone", None, "tower"),
    "Betong": ("concrete", None, None),
    "Betongsøyle": ("concrete", None, "column or pillar"),
    "Betongsøyler": ("concrete", None, "column or pillar"),
    "Stein": ("stone", None, None),
    "Tre": ("wood", None, None),
    "Fagverk stål": ("steel", "open_framework", None),
    "Fagverk tre": ("wood", "open_framework", None),
    "Stålsøyler": ("steel", None, "column or pillar"),
    "Varde": (None, None, "cairn"),
}

KYST_LANDEMERKE = {
    "Tårn": "tower",
    "Column (pillar)": "column or pillar",
    "Varde": "cairn",
}

KYST_TILSTAND = {
    "God": "good",
    "Middels": "fair",
    "Dårlig": "poor",
    "Meget god": "very_good",
    "Svært dårlig": "very_poor",
}

NZ_TOWER_TYPE_MATERIAL = {
    "Classic Cast Iron": "cast_iron",
    "Classic Wooden": "wood",
    "Classic Concrete": "concrete",
    "Classic Stone": "stone",
}

EE_COLOUR = {
    "valge": "white",
    "punane": "red",
    "must": "black",
    "hall": "gray",
    "roheline": "green",
    "kollane": "yellow",
    "oranž": "orange",
    "sinine": "blue",
    "pruun": "brown",
}

CANONICAL_COLORS = {
    "white",
    "red",
    "black",
    "gray",
    "green",
    "yellow",
    "orange",
    "blue",
    "brown",
}

CORE_SHAPES = {
    "round or cylindrical",
    "conical",
    "square or rectangular",
    "polygonal",
    "skeletal",
    "pyramidal",
    "house",
    "column or pillar",
    "tower",
    "cairn",
    "hut or kiosk",
}

# Compatible material ontology (superset of pipeline.fabric.rules.PARENT)
MATERIAL_PARENT = {
    "steel": "metal",
    "aluminium": "metal",
    "iron": "metal",
    "cast_iron": "iron",
    "wrought_iron": "iron",
    "granite": "stone",
    "limestone": "stone",
    "sandstone": "stone",
    "brownstone": "sandstone",
    "basalt": "stone",
    "reinforced_concrete": "concrete",
}


def material_ancestors(val: str) -> list[str]:
    chain = [val]
    while val in MATERIAL_PARENT:
        val = MATERIAL_PARENT[val]
        chain.append(val)
    return chain


def materials_compatible(a: str, b: str) -> bool:
    return a in material_ancestors(b) or b in material_ancestors(a)


def clean_raw(text: Any, max_len: int = 300) -> str:
    s = " ".join(str("" if text is None else text).split())
    if len(s) > max_len:
        s = s[: max_len - 1].rstrip() + "…"
    return s


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def parse_fresnel_order(raw: Any) -> str | None:
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None
    s = str(raw).strip().casefold()
    if not s or s in {"ingen", "none", "unknown", "nan", "udefinert"}:
        return None
    if "hyper" in s:
        return "hyper"
    if "meso" in s:
        return "meso"
    if re.search(r"\b3(?:[.,]5|½|\s*1/2)\b", s):
        return "3.5"
    for pat, val in [
        (r"\b(?:1st|1\.|first|i|1)(?:\s*(?:ordens?|order))?\b", "1"),
        (r"\b(?:2nd|2\.|second|ii|2)(?:\s*(?:ordens?|order))?\b", "2"),
        (r"\b(?:3rd|3\.|third|iii|3)(?:\s*(?:ordens?|order))?\b", "3"),
        (r"\b(?:4th|4\.|fourth|iv|4)(?:\s*(?:ordens?|order))?\b", "4"),
        (r"\b(?:5th|5\.|fifth|v|5)(?:\s*(?:ordens?|order))?\b", "5"),
        (r"\b(?:6th|6\.|sixth|vi|6)(?:\s*(?:ordens?|order))?\b", "6"),
    ]:
        if re.search(pat, s):
            return val
    return None


def make_claim(
    *,
    station_id: str,
    entity_id: str,
    country: str | None,
    attribute: str,
    value: str,
    raw_value: str,
    semantic_scope: str,
    source: str,
    source_kind: str,
    source_record_id: str,
    identity_tier: str,
    identity_basis: str,
    identity_evidence: str,
    license: str,
    rights_tier: str,
    attribution: str,
    source_url: str,
    raw_file: str,
    raw_sha256: str,
    locator: str,
    value_num: float | None = None,
    value_int: int | None = None,
    value_date: str | None = None,
    value_unit: str | None = None,
    value_precision: str | None = None,
    raw_term_id: str | None = None,
    source_station_type: str | None = None,
    identity_distance_m: float | None = None,
    identity_next_gap_m: float | None = None,
    license_url: str | None = None,
    color_source_guard: str = "not_applicable",
    temporal_guard: str = "not_applicable",
    status: str = "usable",
    quarantine_reason: str | None = None,
    baseline_relation: str = "new_vs_all_release",
    conflict_detail: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    if attribute not in ATTRIBUTES:
        raise ValueError(f"Unknown attribute: {attribute}")
    domain = ATTRIBUTES[attribute]
    if rights_tier not in RIGHTS_TIERS:
        raise ValueError(f"Unknown rights_tier: {rights_tier}")
    if source_kind not in SOURCE_KINDS:
        raise ValueError(f"Unknown source_kind: {source_kind}")
    if identity_tier not in IDENTITY_TIERS:
        raise ValueError(f"Unknown identity_tier: {identity_tier}")
    if status not in STATUSES:
        raise ValueError(f"Unknown status: {status}")
    if color_source_guard not in COLOR_GUARDS:
        raise ValueError(f"Unknown color_source_guard: {color_source_guard}")
    if temporal_guard not in TEMPORAL_GUARDS:
        raise ValueError(f"Unknown temporal_guard: {temporal_guard}")
    if attribute in COLOR_ATTRIBUTES and color_source_guard == "not_applicable":
        raise ValueError(
            f"Color attribute {attribute} requires explicit color_source_guard"
        )
    if attribute in TEMPORAL_ATTRIBUTES and temporal_guard == "not_applicable":
        raise ValueError(
            f"Temporal attribute {attribute} requires explicit temporal_guard"
        )
    if status == "usable" and quarantine_reason is not None:
        raise ValueError(
            f"Usable claim cannot carry quarantine_reason={quarantine_reason}"
        )
    if status != "usable" and not quarantine_reason:
        raise ValueError(f"Non-usable claim ({status}) requires quarantine_reason")

    val_s = clean_raw(value, max_len=240)
    raw_s = clean_raw(raw_value, max_len=300)
    if not val_s:
        raise ValueError(
            f"Empty value for {station_id} {attribute} {source}/{source_record_id}"
        )
    if not raw_s:
        raw_s = val_s

    ev_hash = text_sha256(f"{source}|{source_record_id}|{attribute}|{locator}|{raw_s}")
    key_str = "|".join(
        [
            station_id,
            entity_id,
            source,
            str(source_record_id),
            attribute,
            val_s,
            semantic_scope,
            str(locator),
            str(raw_term_id or ""),
        ]
    )
    claim_id = "he:" + hashlib.sha256(key_str.encode("utf-8")).hexdigest()[:24]

    return {
        "claim_id": claim_id,
        "station_id": str(station_id),
        "entity_id": str(entity_id),
        "country": None
        if country is None or (isinstance(country, float) and pd.isna(country))
        else str(country),
        "domain": domain,
        "attribute": attribute,
        "value": val_s,
        "value_num": None
        if value_num is None or pd.isna(value_num)
        else float(value_num),
        "value_int": None
        if value_int is None or pd.isna(value_int)
        else int(value_int),
        "value_date": value_date,
        "value_unit": value_unit,
        "value_precision": value_precision,
        "raw_value": raw_s,
        "raw_term_id": None if raw_term_id is None else str(raw_term_id),
        "semantic_scope": semantic_scope,
        "is_first_lit_claim": False,
        "is_substituting_release": False,
        "color_source_guard": color_source_guard,
        "temporal_guard": temporal_guard,
        "source": source,
        "source_kind": source_kind,
        "source_record_id": str(source_record_id),
        "source_station_type": None
        if source_station_type is None
        or (isinstance(source_station_type, float) and pd.isna(source_station_type))
        else str(source_station_type),
        "identity_tier": identity_tier,
        "identity_basis": identity_basis,
        "identity_evidence": clean_raw(identity_evidence, max_len=240),
        "identity_distance_m": None
        if identity_distance_m is None or pd.isna(identity_distance_m)
        else round(float(identity_distance_m), 2),
        "identity_next_gap_m": None
        if identity_next_gap_m is None or pd.isna(identity_next_gap_m)
        else round(float(identity_next_gap_m), 2),
        "license": license,
        "license_url": license_url,
        "rights_tier": rights_tier,
        "attribution": attribution,
        "source_url": source_url,
        "raw_file": str(raw_file),
        "raw_sha256": str(raw_sha256),
        "locator": clean_raw(locator, max_len=240),
        "evidence_sha256": ev_hash,
        "status": status,
        "quarantine_reason": quarantine_reason,
        "baseline_relation": baseline_relation,
        "conflict_detail": conflict_detail,
        "notes": notes,
    }


def to_claims_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    if not rows:
        df = pd.DataFrame({c: pd.Series(dtype="object") for c in CLAIM_COLUMNS})
    else:
        df = pd.DataFrame(rows).reindex(columns=CLAIM_COLUMNS)
    df["value_num"] = pd.to_numeric(df["value_num"], errors="coerce").astype("float64")
    df["value_int"] = pd.array(df["value_int"], dtype="Int32")
    df["identity_distance_m"] = pd.to_numeric(
        df["identity_distance_m"], errors="coerce"
    ).astype("float64")
    df["identity_next_gap_m"] = pd.to_numeric(
        df["identity_next_gap_m"], errors="coerce"
    ).astype("float64")
    df["is_first_lit_claim"] = df["is_first_lit_claim"].astype("bool")
    df["is_substituting_release"] = df["is_substituting_release"].astype("bool")
    str_cols = [
        c
        for c in CLAIM_COLUMNS
        if c
        not in {
            "value_num",
            "value_int",
            "identity_distance_m",
            "identity_next_gap_m",
            "is_first_lit_claim",
            "is_substituting_release",
        }
    ]
    for c in str_cols:
        df[c] = df[c].astype("string")
    return df.sort_values(
        ["station_id", "attribute", "source", "source_record_id", "claim_id"]
    ).reset_index(drop=True)
