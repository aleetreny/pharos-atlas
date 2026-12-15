"""Separated-rights extractors (sharealike, ODbL, noncommercial, restricted) and NGA quarantine."""

from __future__ import annotations

import json
import re
from typing import Any

import pandas as pd

from .context import PROC, RELEASE, ReleaseContext
from .extract_official import _drop_multilingual_collisions
from .schema import make_claim, parse_fresnel_order

OSM_COL_MAP = {
    "white": "white",
    "red": "red",
    "black": "black",
    "grey": "gray",
    "gray": "gray",
    "green": "green",
    "yellow": "yellow",
    "orange": "orange",
    "blue": "blue",
    "brown": "brown",
}

OSM_PAT_MAP = {
    "horizontal": "horizontal bands",
    "vertical": "vertical stripes",
    "diagonal": "diagonal or spiral",
    "squared": "checkerboard",
    "border": "border stripe",
    "cross": "other pattern",
    "saltire": "other pattern",
}

OSM_MAT_MAP = {
    "stone": "stone",
    "granite": "granite",
    "limestone": "limestone",
    "sandstone": "sandstone",
    "brick": "brick",
    "concrete": "concrete",
    "reinforced_concrete": "reinforced_concrete",
    "metal": "metal",
    "steel": "steel",
    "iron": "iron",
    "cast_iron": "cast_iron",
    "aluminium": "aluminium",
    "aluminum": "aluminium",
    "wood": "wood",
    "timber": "wood",
    "fiberglass": "fibreglass",
    "fibreglass": "fibreglass",
}


def _parse_osm_height(raw: str) -> float | None:
    s = raw.strip().casefold().replace(",", ".")
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:m|meter|meters|metre|metres)?", s)
    if m:
        v = float(m.group(1))
        return round(v, 3) if 0.5 <= v <= 200.0 else None
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:ft|feet|foot|')", s)
    if m:
        v = float(m.group(1)) * 0.3048
        return round(v, 3) if 0.5 <= v <= 200.0 else None
    return None


def extract_osm_odbl(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """OpenStreetMap ODbL-1.0 — strictly written to contributions_odbl.parquet.

    NEVER reads seamark:light:colour or roof:colour as tower color.
    """
    tp = RELEASE / "separate/odbl/tower_links.parquet"
    if not tp.exists():
        return []
    df = pd.read_parquet(tp)
    sha_tp = ctx.track(tp)
    df = df[
        df["resolution"].isin(["qid+position", "position"]) & df["entity_id"].notna()
    ].copy()
    lic = "ODbL-1.0 (© OpenStreetMap contributors)"
    lic_url = "https://www.openstreetmap.org/copyright"
    attr_txt = "© OpenStreetMap contributors (ODbL 1.0)"
    claims: list[dict[str, Any]] = []

    for i, r in enumerate(df.itertuples()):
        sid = ctx.entity_to_station.get(str(r.entity_id))
        if not sid or sid not in ctx.map_ids:
            continue
        tags = json.loads(r.tags) if pd.notna(r.tags) else {}
        if not tags:
            continue
        sr = ctx.map_by_id[sid]
        osm_id = str(r.osm_id)
        dm = None if pd.isna(r.m) else float(r.m)
        gap = None if pd.isna(r.gap) else float(r.gap)
        base_kw = {
            "station_id": sid,
            "entity_id": str(r.entity_id),
            "country": sr["country"],
            "source": "osm_odbl",
            "source_kind": "crowdsourced_map",
            "source_record_id": osm_id,
            "source_station_type": tags.get("man_made")
            or tags.get("seamark:type")
            or "lighthouse",
            "identity_tier": "direct_key"
            if r.resolution == "qid+position"
            else "release_link",
            "identity_basis": f"osm:{r.resolution}",
            "identity_evidence": f"osm={osm_id};res={r.resolution};m={0.0 if dm is None else dm:.1f}",
            "identity_distance_m": dm,
            "identity_next_gap_m": gap,
            "license": lic,
            "license_url": lic_url,
            "rights_tier": "odbl",
            "attribution": attr_txt,
            "source_url": f"https://www.openstreetmap.org/{osm_id.replace(':', '/')}",
            "raw_file": str(tp),
            "raw_sha256": sha_tp,
            "notes": "ODbL-1.0 share-alike; physically isolated from permissive core.",
        }

        # Height (prefer height, fallback seamark:landmark:height; never seamark:light:height!)
        for hk in ("height", "seamark:landmark:height"):
            if hk in tags:
                hm = _parse_osm_height(str(tags[hk]))
                if hm is not None:
                    claims.append(
                        make_claim(
                            **base_kw,
                            attribute="tower_height_m",
                            value=f"{hm:.2f}".rstrip("0").rstrip("."),
                            value_num=hm,
                            value_unit="m",
                            value_precision="exact",
                            raw_value=f"{hk}={tags[hk]}",
                            semantic_scope=f"osm_{hk.replace(':', '_')}",
                            locator=f"tower_links[{i}].tags.{hk}",
                        )
                    )
                    break

        # Structure/landmark color (STRICTLY seamark:landmark:colour or building:colour — NEVER seamark:light:colour!)
        for ck in ("seamark:landmark:colour", "building:colour"):
            if ck in tags:
                raw_c = str(tags[ck]).strip()
                parts = [
                    x.strip().casefold() for x in re.split(r"[;/,]", raw_c) if x.strip()
                ]
                mapped = [OSM_COL_MAP.get(x) for x in parts]
                if len(parts) == 1 and mapped[0]:
                    claims.append(
                        make_claim(
                            **base_kw,
                            attribute="structure_base_color",
                            value=mapped[0],
                            raw_value=f"{ck}={raw_c}",
                            semantic_scope=f"osm_{ck.replace(':', '_')}_single",
                            color_source_guard="structure_or_daymark_field",
                            locator=f"tower_links[{i}].tags.{ck}",
                        )
                    )
                elif len(parts) > 1 and all(mapped):
                    claims.append(
                        make_claim(
                            **base_kw,
                            attribute="structure_color_sequence",
                            value="/".join(mapped),
                            raw_value=f"{ck}={raw_c}",
                            semantic_scope=f"osm_{ck.replace(':', '_')}_sequence",
                            color_source_guard="structure_or_daymark_field",
                            locator=f"tower_links[{i}].tags.{ck}",
                        )
                    )
                break

        if "seamark:landmark:colour_pattern" in tags:
            rp = str(tags["seamark:landmark:colour_pattern"]).strip().casefold()
            pv = OSM_PAT_MAP.get(rp)
            if pv:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="structure_color_pattern",
                        value=pv,
                        raw_value=f"seamark:landmark:colour_pattern={rp}",
                        semantic_scope="osm_landmark_colour_pattern",
                        color_source_guard="structure_or_daymark_field",
                        locator=f"tower_links[{i}].tags.seamark:landmark:colour_pattern",
                    )
                )

        for mk in ("building:material", "material"):
            if mk in tags:
                rm = str(tags[mk]).strip().casefold()
                mv = OSM_MAT_MAP.get(rm)
                if mv:
                    claims.append(
                        make_claim(
                            **base_kw,
                            attribute="material",
                            value=mv,
                            raw_value=f"{mk}={tags[mk]}",
                            semantic_scope=f"osm_{mk.replace(':', '_')}",
                            locator=f"tower_links[{i}].tags.{mk}",
                        )
                    )
                    break

        if tags.get("architect"):
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="architect_or_engineer",
                    value=str(tags["architect"]).strip(),
                    raw_value=f"architect={tags['architect']}",
                    semantic_scope="osm_architect_tag",
                    locator=f"tower_links[{i}].tags.architect",
                )
            )

        if tags.get("operator"):
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="owner_or_operator",
                    value=str(tags["operator"]).strip(),
                    raw_value=f"operator={tags['operator']}",
                    semantic_scope="osm_operator_tag",
                    locator=f"tower_links[{i}].tags.operator",
                )
            )

        for rk, prefix in [
            ("ref:mhs", "MERIMEE"),
            ("ref:nrhp", "NRHP"),
            ("ref:whc", "WHC"),
            ("ref:HE", "HE"),
            ("ref:HS", "HES"),
        ]:
            if tags.get(rk):
                val = str(tags[rk]).strip()
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="heritage_register_id",
                        value=f"{prefix}:{val}",
                        raw_value=f"{rk}={val}",
                        raw_term_id=val,
                        semantic_scope=f"osm_{rk.replace(':', '_')}",
                        locator=f"tower_links[{i}].tags.{rk}",
                    )
                )

        if tags.get("heritage"):
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="heritage_protection_status",
                    value=f"OSM heritage={tags['heritage']}",
                    raw_value=f"heritage={tags['heritage']}; operator={tags.get('heritage:operator', '')}",
                    semantic_scope="osm_heritage_level",
                    locator=f"tower_links[{i}].tags.heritage",
                )
            )

        if tags.get("start_date"):
            sd = str(tags["start_date"]).strip()
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="start_date_raw",
                    value=sd,
                    raw_value=f"start_date={sd}",
                    value_int=int(sd) if re.fullmatch(r"\d{4}", sd) else None,
                    value_unit="year" if re.fullmatch(r"\d{4}", sd) else None,
                    value_precision="year" if re.fullmatch(r"\d{4}", sd) else "raw_osm",
                    semantic_scope="osm_start_date_unverified_not_first_lit",
                    temporal_guard="osm_start_date_not_first_lit",
                    locator=f"tower_links[{i}].tags.start_date",
                )
            )
    return claims


def extract_national_nonpermissive(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """ShareAlike (es_hngis, se_fyrwiki) and Non-Commercial (es_ihm, lan_uk_ew) national catalogs."""
    nat = pd.read_parquet(PROC / "national/stations.parquet")
    claims: list[dict[str, Any]] = []

    # 1. es_hngis (CC-BY-SA-4.0)
    hngis_panel = pd.read_parquet(PROC / "national/es_hngis_lighthouses.parquet")
    es_h = nat[nat["source"].eq("es_hngis")].copy()
    matched = []
    for r in es_h.itertuples():
        hit, _ = ctx.link_record(
            source="es_hngis",
            source_id=str(r.source_id),
            names=[str(r.name)] if pd.notna(r.name) else [],
            lat=None if pd.isna(r.lat) else float(r.lat),
            lon=None if pd.isna(r.lon) else float(r.lon),
            allowed_countries={"ES"},
            station_type="historic_lighthouse",
            max_name_dist_m=200.0,
            min_gap_m=80.0,
        )
        if hit:
            matched.append((r, hit))
    matched = _drop_multilingual_collisions(matched)
    hp_by_clean = {
        str(x.Nombre_clean).strip(): x
        for x in hngis_panel.itertuples()
        if pd.notna(x.Nombre_clean)
    }
    for r, hit in matched:
        base_kw = {
            "station_id": hit.station_id,
            "entity_id": hit.entity_id,
            "country": "ES",
            "source": "es_hngis",
            "source_kind": "academic_dataset",
            "source_record_id": str(r.source_id),
            "source_station_type": "historic_lighthouse",
            "identity_tier": hit.identity_tier,
            "identity_basis": hit.identity_basis,
            "identity_evidence": hit.identity_evidence,
            "identity_distance_m": hit.distance_m,
            "identity_next_gap_m": hit.next_gap_m,
            "license": "CC-BY-SA-4.0 (Esteban-Oliver et al. 2024, CORA Dataverse 10.34810/DATA1135)",
            "license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
            "rights_tier": "sharealike",
            "attribution": "Esteban-Oliver, Álvarez-Palau & Martí-Henneberg (2024), HNGIS Lighthouses, CC BY-SA 4.0",
            "source_url": str(r.url),
            "raw_file": str(r.raw_file),
            "raw_sha256": str(r.raw_sha256),
        }
        if pd.notna(r.year_first_lit):
            ya = int(r.year_first_lit)
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="opening_year_reported",
                    value=str(ya),
                    value_int=ya,
                    value_unit="year",
                    value_precision="year",
                    raw_value=f"Apertura={ya}",
                    semantic_scope="es_hngis_apertura_year_of_opening_not_canonical_first_lit",
                    temporal_guard="opening_or_commission_not_first_lit",
                    locator=f"{r.source_id} / Apertura",
                    notes="CC-BY-SA-4.0. HNGIS 'Apertura' (year of opening); requires primary check before canonical first_lit.",
                )
            )
        hp = hp_by_clean.get(str(r.name).strip())
        if hp is not None:
            if pd.notna(hp.Cierre) and int(hp.Cierre) > 0:
                yc = int(hp.Cierre)
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="service_deactivated_year",
                        value=str(yc),
                        value_int=yc,
                        value_unit="year",
                        value_precision="year",
                        raw_value=f"Cierre={yc}",
                        semantic_scope="es_hngis_cierre",
                        temporal_guard="lifecycle_operation_event",
                        locator=f"{r.source_id} / Cierre",
                    )
                )
            if pd.notna(hp.DB_P1847) and int(hp.DB_P1847) == 1:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="heritage_protection_status",
                        value="Spanish 1847 General Lighting Plan (DB_P1847)",
                        raw_value="DB_P1847=1",
                        semantic_scope="es_hngis_1847_plan_flag",
                        locator=f"{r.source_id} / DB_P1847",
                    )
                )
            if pd.notna(hp.DB_CFVP) and int(hp.DB_CFVP) == 1:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="heritage_protection_status",
                        value="Catálogo de Faros con Valor Patrimonial (Spain, DB_CFVP)",
                        raw_value="DB_CFVP=1",
                        semantic_scope="es_hngis_heritage_catalog_flag",
                        locator=f"{r.source_id} / DB_CFVP",
                    )
                )

    # 2. se_fyrwiki (CC-BY-SA-3.0, secondary wiki!)
    fw = nat[nat["source"].eq("se_fyrwiki")].copy()
    matched_fw = []
    for r in fw.itertuples():
        hit, _ = ctx.link_record(
            source="se_fyrwiki",
            source_id=str(r.source_id),
            names=[str(r.name)] if pd.notna(r.name) else [],
            lat=None if pd.isna(r.lat) else float(r.lat),
            lon=None if pd.isna(r.lon) else float(r.lon),
            allowed_countries=None if pd.isna(r.country) else {str(r.country)},
            adm_id=None if pd.isna(r.adm_id) else str(r.adm_id),
            station_type="lighthouse",
            max_adm_dist_m=250.0,
            max_name_dist_m=150.0,
            min_gap_m=80.0,
        )
        if hit:
            matched_fw.append((r, hit))
    matched_fw = _drop_multilingual_collisions(matched_fw)
    for r, hit in matched_fw:
        base_kw = {
            "station_id": hit.station_id,
            "entity_id": hit.entity_id,
            "country": ctx.map_by_id[hit.station_id]["country"],
            "source": "se_fyrwiki",
            "source_kind": "secondary_wiki",
            "source_record_id": str(r.source_id),
            "source_station_type": "lighthouse",
            "identity_tier": hit.identity_tier,
            "identity_basis": hit.identity_basis,
            "identity_evidence": hit.identity_evidence,
            "identity_distance_m": hit.distance_m,
            "identity_next_gap_m": hit.next_gap_m,
            "license": "CC-BY-SA-3.0 (Svenska Fyrsällskapet Fyrwiki)",
            "license_url": "https://creativecommons.org/licenses/by-sa/3.0/",
            "rights_tier": "sharealike",
            "attribution": "Svenska Fyrsällskapet, Fyrwiki, CC BY-SA 3.0 (secondary source)",
            "source_url": str(r.url),
            "raw_file": str(r.raw_file),
            "raw_sha256": str(r.raw_sha256),
            "notes": "Secondary wiki source; CC-BY-SA-3.0 share-alike.",
        }
        if pd.notna(r.tower_height_m) and 0.5 <= float(r.tower_height_m) <= 200.0:
            hm = float(r.tower_height_m)
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="tower_height_m",
                    value=f"{hm:.2f}".rstrip("0").rstrip("."),
                    value_num=hm,
                    value_unit="m",
                    value_precision="exact",
                    raw_value=f"Tornets höjd={hm} m",
                    semantic_scope="fyrwiki_tower_height_secondary",
                    locator=f"{r.source_id} / Tornets höjd",
                )
            )
        fo = parse_fresnel_order(r.fresnel_order)
        if fo:
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="fresnel_order",
                    value=fo,
                    raw_value=str(r.fresnel_order),
                    semantic_scope="fyrwiki_fresnel_order_secondary",
                    locator=f"{r.source_id} / fresnel_order",
                )
            )
        if pd.notna(r.year_tower_built):
            yt = int(r.year_tower_built)
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="tower_built_year",
                    value=str(yt),
                    value_int=yt,
                    value_unit="year",
                    value_precision="year",
                    raw_value=f"Nuvarande fyr år={yt}",
                    semantic_scope="fyrwiki_current_tower_year_secondary",
                    temporal_guard="construction_or_modification",
                    locator=f"{r.source_id} / Nuvarande fyr år",
                )
            )

    # 3. es_ihm (Non-commercial © IHM) — tower_height_m
    ihm = nat[nat["source"].eq("es_ihm")].copy()
    matched_ihm = []
    for r in ihm.itertuples():
        if pd.isna(r.tower_height_m):
            continue
        hit, _ = ctx.link_record(
            source="es_ihm",
            source_id=str(r.source_id),
            names=[str(r.name)] if pd.notna(r.name) else [],
            lat=None if pd.isna(r.lat) else float(r.lat),
            lon=None if pd.isna(r.lon) else float(r.lon),
            allowed_countries={"ES"},
            adm_id=None if pd.isna(r.adm_id) else str(r.adm_id),
            station_type=None if pd.isna(r.station_type) else str(r.station_type),
            max_adm_dist_m=250.0,
            max_name_dist_m=120.0,
            min_gap_m=80.0,
        )
        if hit:
            matched_ihm.append((r, hit))
    matched_ihm = _drop_multilingual_collisions(matched_ihm)
    for r, hit in matched_ihm:
        hm = float(r.tower_height_m)
        if 0.5 <= hm <= 200.0:
            claims.append(
                make_claim(
                    station_id=hit.station_id,
                    entity_id=hit.entity_id,
                    country="ES",
                    attribute="tower_height_m",
                    value=f"{hm:.2f}".rstrip("0").rstrip("."),
                    value_num=hm,
                    value_unit="m",
                    value_precision="exact",
                    raw_value=f"altura={hm} m",
                    semantic_scope="structure_height_above_ground_m",
                    source="es_ihm",
                    source_kind="official_hydrographic",
                    source_record_id=str(r.source_id),
                    source_station_type=str(r.station_type or ""),
                    identity_tier=hit.identity_tier,
                    identity_basis=hit.identity_basis,
                    identity_evidence=hit.identity_evidence,
                    identity_distance_m=hit.distance_m,
                    identity_next_gap_m=hit.next_gap_m,
                    license="Non-commercial research with attribution: © Instituto Hidrográfico de la Marina (IHM)",
                    rights_tier="noncommercial",
                    attribution="© Instituto Hidrográfico de la Marina (IHM), WFS ms:LUCES (non-commercial)",
                    source_url=str(r.url),
                    raw_file=str(r.raw_file),
                    raw_sha256=str(r.raw_sha256),
                    locator=f"{r.source_id} / altura",
                    notes="Non-commercial license; isolated from permissive core.",
                )
            )

    # 4. lan_uk_ew (UKDS SN 854172 non-commercial)
    lan = nat[nat["source"].eq("lan_uk_ew")].copy()
    lan_panel = pd.read_parquet(PROC / "national/lan_panel.parquet").set_index("FID")
    matched_lan = []
    for r in lan.itertuples():
        hit, _ = ctx.link_record(
            source="lan_uk_ew",
            source_id=str(r.source_id),
            names=[str(r.name)] if pd.notna(r.name) else [],
            lat=None if pd.isna(r.lat) else float(r.lat),
            lon=None if pd.isna(r.lon) else float(r.lon),
            allowed_countries={"GB", "IM", "JE", "GG"},
            station_type="historic_lighthouse",
            max_name_dist_m=200.0,
            min_gap_m=80.0,
        )
        if hit:
            matched_lan.append((r, hit))
    matched_lan = _drop_multilingual_collisions(matched_lan)
    for r, hit in matched_lan:
        base_kw = {
            "station_id": hit.station_id,
            "entity_id": hit.entity_id,
            "country": ctx.map_by_id[hit.station_id]["country"],
            "source": "lan_uk_ew",
            "source_kind": "academic_dataset",
            "source_record_id": str(r.source_id),
            "source_station_type": "historical_census_light",
            "identity_tier": hit.identity_tier,
            "identity_basis": hit.identity_basis,
            "identity_evidence": hit.identity_evidence,
            "identity_distance_m": hit.distance_m,
            "identity_next_gap_m": hit.next_gap_m,
            "license": "UK Data Service ReShare SN 854172 (non-commercial; DOI 10.5255/UKDA-SN-854172)",
            "rights_tier": "noncommercial",
            "attribution": "Dunn, O. B., & Álvarez-Palau, E. J. (2020), LAN dataset, UKDS SN 854172 (non-commercial)",
            "source_url": "https://reshare.ukdataservice.ac.uk/854172/",
            "raw_file": str(r.raw_file),
            "raw_sha256": str(r.raw_sha256),
            "notes": "Non-commercial UKDS license; isolated from permissive core.",
        }
        if pd.notna(r.year_first_construction):
            yc = int(r.year_first_construction)
            claims.append(
                make_claim(
                    **base_kw,
                    attribute="first_construction_year_reported",
                    value=str(yc),
                    value_int=yc,
                    value_unit="year",
                    value_precision="year",
                    raw_value=f"YearBuilt={yc}",
                    semantic_scope="lan_year_built_not_first_lit",
                    temporal_guard="construction_or_modification",
                    locator=f"{r.source_id} / YearBuilt",
                )
            )
        fid_s = str(r.source_id).removeprefix("LAN_")
        if fid_s.isdigit() and int(fid_s) in lan_panel.index:
            lp = lan_panel.loc[int(fid_s)]
            waves = [
                y
                for y in (1693, 1753, 1831, 1851, 1911)
                if pd.notna(lp.get(f"LH_{y}"))
                and str(lp.get(f"LH_{y}")).strip() not in ("", "0", "0.0", "No")
            ]
            if waves:
                y0 = min(waves)
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="census_first_seen_year",
                        value=str(y0),
                        value_int=y0,
                        value_unit="year",
                        value_precision="census_wave",
                        raw_value=f"LAN waves={','.join(map(str, waves))}",
                        semantic_scope="lan_earliest_census_wave_not_first_lit",
                        temporal_guard="census_observation_not_first_lit",
                        locator=f"{r.source_id} / LH_{y0}",
                    )
                )
    return claims


def extract_regional_restricted(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """Restricted / unverified-license regional catalogs (in_dgll, tr_kegm, uy_sohma, ar_shn_wfs, ma_equipement)."""
    rp = PROC / "regional/stations.parquet"
    if not rp.exists():
        return []
    reg = pd.read_parquet(rp)
    claims: list[dict[str, Any]] = []

    target_sources = {
        "in_dgll": (
            "restricted_reference",
            "official_hydrographic",
            "Directorate General of Lighthouses and Lightships (India), All Rights Reserved",
            {"IN"},
        ),
        "tr_kegm": (
            "restricted_reference",
            "official_hydrographic",
            "Directorate General of Coastal Safety (Turkey / KEGM), reference only",
            {"TR"},
        ),
        "uy_sohma": (
            "restricted_reference",
            "official_hydrographic",
            "Armada Nacional del Uruguay — SOHMA (2021), All Rights Reserved",
            {"UY"},
        ),
        "ar_shn_wfs": (
            "restricted_reference",
            "official_hydrographic",
            "Servicio de Hidrografía Naval Argentina (license unverified per research/regional.md addendum)",
            {"AR", "AQ"},
        ),
        "ma_equipement": (
            "sharealike",
            "official_hydrographic",
            "Ministère de l'Équipement et de l'Eau (Morocco), ODC-ODbL-1.0",
            {"MA"},
        ),
    }

    for src, (rtier, skind, attr_txt, ctrys) in target_sources.items():
        sub = reg[reg["source"].eq(src)].copy()
        if src == "ma_equipement":
            # No coordinates; use regional crossmatch where confirmed & unique
            cm = pd.read_parquet(PROC / "regional/global_station_crossmatch.parquet")
            cm = cm[
                cm["source"].eq("ma_equipement") & cm["identity_confirmed"].astype(bool)
            ].set_index("source_id")
            for r in sub.itertuples():
                if str(r.source_id) not in cm.index or pd.isna(
                    r.year_station_established
                ):
                    continue
                sid = str(cm.loc[str(r.source_id), "global_station_id"])
                if sid not in ctx.map_ids:
                    continue
                sr = ctx.map_by_id[sid]
                ye = int(r.year_station_established)
                claims.append(
                    make_claim(
                        station_id=sid,
                        entity_id=sr["entity_id"],
                        country=sr["country"],
                        attribute="station_established_year",
                        value=str(ye),
                        value_int=ye,
                        value_unit="year",
                        value_precision="year",
                        raw_value=f"Date de mise en service={ye}",
                        semantic_scope="ma_equipement_mise_en_service_mixed_original_and_replacement",
                        temporal_guard="establishment_not_first_lit",
                        source=src,
                        source_kind=skind,
                        source_record_id=str(r.source_id),
                        source_station_type=str(r.station_type or "lighthouse"),
                        identity_tier="corroborated_region_name",
                        identity_basis="regional_crossmatch_confirmed",
                        identity_evidence=f"source_id={r.source_id}",
                        license=str(r.license),
                        rights_tier="odbl",
                        attribution=attr_txt,
                        source_url=str(r.url),
                        raw_file=str(r.raw_file),
                        raw_sha256=str(r.raw_sha256),
                        locator=f"{r.source_id} / Date de mise en service",
                        notes="ODC-ODbL-1.0; mixes original lights and replacement towers. Isolated in ODbL file.",
                    )
                )
            continue

        matched = []
        for r in sub.itertuples():
            hit, _ = ctx.link_record(
                source=src,
                source_id=str(r.source_id),
                names=[str(r.name)] if pd.notna(r.name) else [],
                lat=None if pd.isna(r.lat) else float(r.lat),
                lon=None if pd.isna(r.lon) else float(r.lon),
                allowed_countries=ctrys,
                adm_id=None if pd.isna(r.adm_id) else str(r.adm_id),
                station_type=None if pd.isna(r.station_type) else str(r.station_type),
                max_adm_dist_m=250.0,
                max_name_dist_m=150.0,
                min_gap_m=80.0,
            )
            if hit:
                matched.append((r, hit))
        matched = _drop_multilingual_collisions(matched)
        for r, hit in matched:
            base_kw = {
                "station_id": hit.station_id,
                "entity_id": hit.entity_id,
                "country": ctx.map_by_id[hit.station_id]["country"],
                "source": src,
                "source_kind": skind,
                "source_record_id": str(r.source_id),
                "source_station_type": str(r.station_type or "lighthouse"),
                "identity_tier": hit.identity_tier,
                "identity_basis": hit.identity_basis,
                "identity_evidence": hit.identity_evidence,
                "identity_distance_m": hit.distance_m,
                "identity_next_gap_m": hit.next_gap_m,
                "license": str(r.license),
                "rights_tier": rtier,
                "attribution": attr_txt,
                "source_url": str(r.url),
                "raw_file": str(r.raw_file),
                "raw_sha256": str(r.raw_sha256),
                "notes": "Restricted/unverified redistribution license; isolated for local reference only.",
            }
            if pd.notna(r.tower_height_m) and 0.5 <= float(r.tower_height_m) <= 200.0:
                hm = float(r.tower_height_m)
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="tower_height_m",
                        value=f"{hm:.2f}".rstrip("0").rstrip("."),
                        value_num=hm,
                        value_unit="m",
                        value_precision="exact",
                        raw_value=f"tower_height_m={hm}",
                        semantic_scope=f"{src}_tower_height_m",
                        locator=f"{r.source_id} / tower_height_m",
                    )
                )
            fo = parse_fresnel_order(r.fresnel_order)
            if fo:
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="fresnel_order",
                        value=fo,
                        raw_value=str(r.fresnel_order),
                        semantic_scope=f"{src}_fresnel_order",
                        locator=f"{r.source_id} / fresnel_order",
                    )
                )
            if pd.notna(r.optic_focal_mm) and 50 <= float(r.optic_focal_mm) <= 2000:
                fmm = float(r.optic_focal_mm)
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="optic_focal_mm",
                        value=f"{fmm:.1f}".rstrip("0").rstrip("."),
                        value_num=fmm,
                        value_unit="mm",
                        value_precision="exact",
                        raw_value=f"{fmm} mm",
                        semantic_scope=f"{src}_optic_focal_mm",
                        locator=f"{r.source_id} / optic_focal_mm",
                    )
                )
            if pd.notna(r.optic_maker) and str(r.optic_maker).strip():
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="optic_maker",
                        value=str(r.optic_maker).strip(),
                        raw_value=str(r.optic_maker).strip(),
                        semantic_scope=f"{src}_optic_maker",
                        locator=f"{r.source_id} / optic_maker",
                    )
                )
            if pd.notna(r.year_tower_built):
                yt = int(r.year_tower_built)
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="tower_built_year",
                        value=str(yt),
                        value_int=yt,
                        value_unit="year",
                        value_precision="year",
                        raw_value=str(yt),
                        semantic_scope=f"{src}_tower_built_year",
                        temporal_guard="construction_or_modification",
                        locator=f"{r.source_id} / year_tower_built",
                    )
                )
            if pd.notna(r.year_station_established):
                ye = int(r.year_station_established)
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="station_established_year",
                        value=str(ye),
                        value_int=ye,
                        value_unit="year",
                        value_precision="year",
                        raw_value=str(ye),
                        semantic_scope=f"{src}_station_established_year",
                        temporal_guard="establishment_not_first_lit",
                        locator=f"{r.source_id} / year_station_established",
                    )
                )
            if pd.notna(r.year_first_construction):
                yc = int(r.year_first_construction)
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="first_construction_year_reported",
                        value=str(yc),
                        value_int=yc,
                        value_unit="year",
                        value_precision="year",
                        raw_value=str(yc),
                        semantic_scope=f"{src}_first_construction_year",
                        temporal_guard="construction_or_modification",
                        locator=f"{r.source_id} / year_first_construction",
                    )
                )
            if pd.notna(r.year_first_lit):
                yf = int(r.year_first_lit)
                claims.append(
                    make_claim(
                        **base_kw,
                        attribute="tower_lighting_reported_date",
                        value=str(yf),
                        value_int=yf,
                        value_unit="year",
                        value_precision="year",
                        raw_value=str(yf),
                        semantic_scope=f"{src}_reported_lighting_year_unverified",
                        temporal_guard="reported_lighting_unverified_as_first_lit",
                        locator=f"{r.source_id} / year_first_lit",
                    )
                )
    return claims


def extract_fabric_nga_quarantine(ctx: ReleaseContext) -> list[dict[str, Any]]:
    """Surface NGA Marlin deleteFlag='Y' quarantined material/system claims as candidates (never promoted).

    Preserves pipeline/fabric's decision without overriding it, adding cross-check metadata showing
    whether the light is confirmed listed_active in 2026 vintage.
    """
    qp = PROC / "fabric/quarantine.parquet"
    if not qp.exists():
        return []
    q = pd.read_parquet(qp)
    q = q[
        q["reason"].eq("nga_delete_or_removal_flag") & q["station_id"].isin(ctx.map_ids)
    ].copy()
    lmap = dict(zip(ctx.lights["record_id"], ctx.lights["light_id"]))
    vstat = dict(zip(ctx.vintage["light_id"], ctx.vintage["status_evidence"]))
    claims: list[dict[str, Any]] = []
    for i, r in enumerate(q.itertuples()):
        sr = ctx.map_by_id[r.station_id]
        lid = lmap.get(r.record_id)
        vs = vstat.get(lid) if lid else None
        note = f"Held in pipeline/fabric because Marlin deleteFlag={r.nga_delete_flag}. 2026 vintage status={vs or 'unmatched'}."
        claims.append(
            make_claim(
                station_id=str(r.station_id),
                entity_id=str(r.entity_id),
                country=sr["country"],
                attribute=str(r.attribute),
                value=str(r.value),
                raw_value=str(r.evidence),
                semantic_scope="nga_marlin_historical_delete_flag_y",
                source="fabric_nga_quarantine",
                source_kind="official_hydrographic",
                source_record_id=str(r.record_id),
                identity_tier="direct_key",
                identity_basis=f"fabric:{r.link_basis}",
                identity_evidence=f"record_id={r.record_id};delete_flag={r.nga_delete_flag}",
                license=str(r.licence),
                rights_tier="public_domain",
                attribution="NGA List of Lights (Marlin 2022 historical snapshot; MIT-licensed Marlin repo seed)",
                source_url=str(r.url),
                raw_file=str(r.raw_file),
                raw_sha256=str(r.raw_sha256),
                locator=str(r.locator),
                status="candidate",
                quarantine_reason="nga_delete_or_removal_flag",
                baseline_relation="uncompared_candidate",
                notes=note,
            )
        )
    return claims
