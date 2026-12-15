"""Read-only loader for frozen release 0.5.6, local caches, and conservative identity linker."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from pipeline.chronology import coords

from .schema import EXPECTED_RELEASE_MANIFEST_SHA256

RELEASE = Path("data/processed/release")
RAW = Path("data/raw")
PROC = Path("data/processed")

# Stopwords stripped only for normalized exact-name comparison across multilingual catalogs
GENERIC_WORDS = re.compile(
    r"\b(?:phare|de|du|des|la|le|les|l|d|light|lighthouse|lightstation|station|faro|farol|"
    r"fyr|fyrstasjon|fyrlykt|lykt|tower|historic|historical|and|the|island|isle|cabo|cape|"
    r"point|pointe|pt|of|majakka|loisto|linjamerkki|merimajakka|sektoriloisto|apuloisto|"
    r"suuntaloisto|reunamerkki|tutkamerkki|tuletorn|tulepaak|leuchtturm|leuchtfeuer|feuer|"
    r"vuurtoren|lichttoren|lichtopstand|sectorlicht|feneri|fener|baka|bāka|viti|farolete|"
    r"head|harbour|harbor|port|saint|st|sainte|ste|mount|mt|national|site|canada|heritage|"
    r"grand|petit|ile|îles?|island|islands|is|rock|rocks|reef|shoal|bar|bank|bay|cove|"
    r"channel|river|creek|breakwater|pier|jetty|mole|môle|digue|jetée|beacon|range|"
    r"monument|listed|building|range|lighthouse|sailing|marks?|daymark)\b",
    re.IGNORECASE,
)

# Directional / pair / temporal qualifiers that must NEVER contradict across a linked pair
DIR_GROUPS = [
    (
        {
            "north",
            "norra",
            "nordre",
            "nord",
            "norte",
            "pohjoinen",
            "pohja",
            "ne",
            "nw",
            "nordlig",
            "noord",
            "北",
        },
        {
            "south",
            "sodra",
            "sondre",
            "syd",
            "sud",
            "sur",
            "etelainen",
            "etela",
            "se",
            "sw",
            "sydlig",
            "zuid",
            "louna",
            "南",
        },
    ),
    (
        {
            "east",
            "ostra",
            "ostre",
            "ost",
            "est",
            "este",
            "itainen",
            "ita",
            "oost",
            "ida",
            "東",
            "东",
        },
        {
            "west",
            "vastra",
            "vestre",
            "vest",
            "ouest",
            "oeste",
            "lantinen",
            "lansi",
            "laane",
            "西",
        },
    ),
    (
        {
            "front",
            "anterior",
            "anterieur",
            "fore",
            "fremre",
            "forre",
            "unterfeuer",
            "lower",
            "nedre",
            "alempi",
            "alumine",
            "low",
            "bas",
            "basse",
            "inferieur",
            "voor",
            "前",
            "下",
        },
        {
            "rear",
            "posterior",
            "posterieur",
            "back",
            "bakre",
            "oberfeuer",
            "upper",
            "ovre",
            "ylempi",
            "ulemine",
            "high",
            "haut",
            "haute",
            "superieur",
            "achter",
            "後",
            "后",
            "上",
        },
    ),
    (
        {
            "old",
            "ancien",
            "ancienne",
            "gamla",
            "gamle",
            "vanha",
            "alt",
            "alte",
            "oude",
            "viejo",
            "velho",
            "vana",
            "舊",
            "旧",
        },
        {
            "new",
            "nouveau",
            "nouvelle",
            "nya",
            "nye",
            "uusi",
            "neu",
            "neue",
            "nieuwe",
            "nuevo",
            "novo",
            "uus",
            "新",
        },
    ),
    (
        {"inner", "inre", "indre", "interieur", "sisempi", "binnen", "内", "內"},
        {"outer", "yttre", "ytre", "exterieur", "ulompi", "buiten", "外"},
    ),
    (
        {"left", "gauche", "vanster", "venstre", "vasen", "links", "左"},
        {"right", "droite", "hoger", "hoyre", "oikea", "rechts", "右"},
    ),
]

EXCLUDED_AID_TYPES = re.compile(
    r"buoy|virtual|lightship|float|mooring|odas|spar|unlighted|racon|poiju|viitta|"
    r"ancillary|lightvessel|daybeacon|spindle|boy|bøye|boye|tooder|sign|kummeli|kribbaken",
    re.IGNORECASE,
)


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def norm_ascii(text: Any) -> str:
    if text is None or (isinstance(text, float) and pd.isna(text)):
        return ""
    s = unicodedata.normalize("NFKD", str(text).casefold())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = (
        s.replace("ø", "o")
        .replace("æ", "ae")
        .replace("ð", "d")
        .replace("þ", "th")
        .replace("ß", "ss")
        .replace("ł", "l")
    )
    return s


def clean_name(text: Any) -> str:
    s = norm_ascii(text)
    if not s:
        return ""
    s = re.sub(r"[-_/,:;.'\"()]+", " ", s)
    s = GENERIC_WORDS.sub(" ", s)
    return " ".join(re.findall(r"[a-z0-9]+", s))


def clean_name_strict(text: Any) -> str:
    """Keeps more geographic nouns (only strips lighthouse/faro/phare/light)."""
    s = norm_ascii(text)
    if not s:
        return ""
    s = re.sub(r"[-_/,:;.'\"()]+", " ", s)
    s = re.sub(
        r"\b(?:phare|light|lighthouse|lightstation|light station|station|faro|farol|"
        r"fyr|fyrstasjon|fyrlykt|majakka|loisto|merimajakka|sektoriloisto|tuletorn|"
        r"leuchtturm|vuurtoren|lichttoren|feneri|viti|bāka|baka|de|du|des|la|le|the|of)\b",
        " ",
        s,
    )
    return " ".join(re.findall(r"[a-z0-9]+", s))


def directional_tokens(text: Any) -> set[str]:
    s = norm_ascii(text)
    toks = set(re.findall(r"[a-z0-9]+", s))
    # Also detect CJK directional chars directly
    raw = (
        "" if text is None or (isinstance(text, float) and pd.isna(text)) else str(text)
    )
    for ch in (
        "北",
        "南",
        "東",
        "东",
        "西",
        "前",
        "後",
        "后",
        "上",
        "下",
        "舊",
        "旧",
        "新",
        "內",
        "内",
        "外",
        "左",
        "右",
    ):
        if ch in raw:
            toks.add(ch)
    return toks


def directional_conflict(name_a: Any, name_b: Any) -> bool:
    ta = directional_tokens(name_a)
    tb = directional_tokens(name_b)
    if not ta or not tb:
        return False
    for g1, g2 in DIR_GROUPS:
        # Ignore single-letter n/s/e/w/o/v unless the other side has full word or single letter
        a1, a2 = bool(ta & g1), bool(ta & g2)
        b1, b2 = bool(tb & g1), bool(tb & g2)
        if (a1 and not a2 and b2 and not b1) or (a2 and not a1 and b1 and not b2):
            return True
    # Range/number guard: e.g. "No. 1" vs "No. 2" or trailing single digit mismatch
    na = {m for m in re.findall(r"\b(?:no\.?\s*)?([1-9])\b", norm_ascii(name_a))}
    nb = {m for m in re.findall(r"\b(?:no\.?\s*)?([1-9])\b", norm_ascii(name_b))}
    return bool(na and nb and na != nb)


def norm_admiralty(val: Any) -> str | None:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    s = re.sub(r"\s+", "", str(val).upper())
    return s if re.fullmatch(r"[A-Z]\d{4}(?:\.\d+)?[A-Z]?", s) else None


def clean_cjk(text: Any) -> str:
    if text is None or (isinstance(text, float) and pd.isna(text)):
        return ""
    s = str(text).strip()
    s = re.sub(r"(?:燈塔|灯塔|燈台|灯台|燈杆|灯杆|燈柱|灯柱|등대|等標|\s+)", "", s)
    return s


@dataclass(frozen=True)
class LinkHit:
    station_id: str
    entity_id: str
    identity_tier: str
    identity_basis: str
    identity_evidence: str
    distance_m: float | None
    next_gap_m: float | None


class ReleaseContext:
    """Read-only frozen release 0.5.6 snapshot + caches."""

    def __init__(self) -> None:
        self.sha_cache: dict[str, str] = {}
        self.meta_cache: dict[str, dict[str, Any]] = {}
        self.input_hashes: dict[str, str] = {}
        self.validation_stats: dict[str, Any] = {}

        manifest_path = RELEASE / "manifest.json"
        self.release_manifest_sha256 = self.track(manifest_path)
        if self.release_manifest_sha256 != EXPECTED_RELEASE_MANIFEST_SHA256:
            raise ValueError(
                f"Release manifest SHA-256 drift: {self.release_manifest_sha256} != {EXPECTED_RELEASE_MANIFEST_SHA256}"
            )

        # Load all stations (15,329) for accurate nearest-neighbor gap
        self.all_stations = self._read_pq(RELEASE / "global/stations.parquet")
        self.all_stations["adm_norm"] = self.all_stations["admiralty"].map(
            norm_admiralty
        )
        self.all_coords = self.all_stations[
            self.all_stations["has_coordinates"]
        ].reset_index(drop=True)
        self.all_tree = cKDTree(coords(self.all_coords))

        # Target universe: counted_stations WHERE has_coordinates=true (14,744)
        self.map_stations = (
            self.all_stations[
                self.all_stations["count_default"].astype(bool)
                & self.all_stations["has_coordinates"].astype(bool)
            ]
            .copy()
            .reset_index(drop=True)
        )
        self.map_ids: set[str] = set(self.map_stations["station_id"])
        self.map_by_id: dict[str, dict[str, Any]] = self.map_stations.set_index(
            "station_id"
        ).to_dict("index")

        # Unique Admiralty lookup across ALL stations (avoid matching duplicate codes)
        adm_counts = self.all_stations["adm_norm"].value_counts()
        uniq_adm = set(adm_counts[adm_counts == 1].index)
        self.adm_to_station: dict[str, str] = {
            r.adm_norm: r.station_id
            for r in self.all_stations.itertuples()
            if r.adm_norm in uniq_adm
        }

        # Membership
        self.membership = self._read_pq(RELEASE / "global/membership.parquet")
        self.entity_to_station: dict[str, str] = dict(
            zip(self.membership["entity_id"], self.membership["station_id"])
        )
        self.entity_is_rep: dict[str, bool] = dict(
            zip(
                self.membership["entity_id"],
                self.membership["representative"].astype(bool),
            )
        )

        # Conflicts & station gates
        self.code_conflicts = self._read_pq(RELEASE / "global/code_conflicts.parquet")
        self.code_conflict_stations: set[str] = set(
            self.all_stations.loc[
                self.all_stations["code_conflict"].astype(bool), "station_id"
            ]
        )
        self.identity_conflicts = self._read_pq(
            RELEASE / "global/identity_conflicts.parquet"
        )
        self.disputed_register_keys: set[tuple[str, str]] = set(
            zip(self.identity_conflicts["source"], self.identity_conflicts["source_id"])
        )
        self.multi_entity_stations: set[str] = set(
            self.all_stations.loc[
                self.all_stations["members"].gt(1)
                & self.all_stations["resolution"].ne("Hatteras_review"),
                "station_id",
            ]
        )

        # Release core & aux tables for baseline accounting and collision checks
        self.lights = self._read_pq(RELEASE / "global/lights.parquet")
        self.structures = self._read_pq(RELEASE / "hybrid/structures.parquet")
        self.daymarks = self._read_pq(RELEASE / "hybrid/daymarks.parquet")
        self.towers = self._read_pq(RELEASE / "global/tower_observations.parquet")
        self.fabric = self._read_pq(RELEASE / "fabric/public.parquet")
        self.design_claims = self._read_pq(RELEASE / "global/design_claims.parquet")
        self.service_claims = self._read_pq(RELEASE / "global/service_claims.parquet")
        self.event_claims = self._read_pq(RELEASE / "global/event_claims.parquet")
        self.national_links = self._read_pq(RELEASE / "global/national_links.parquet")
        self.registers = self._read_pq(RELEASE / "global/registers.parquet")
        self.vintage = self._read_pq(RELEASE / "global/vintage.parquet")

        # Map QIDs -> entity_id & ended entities (P576)
        self.ended_entities: set[str] = set(
            self.service_claims.loc[
                self.service_claims["property"].eq("P576"), "entity_id"
            ]
        )

        # Wikidata multilingual labels (local only)
        self.wd_labels_by_qid: dict[str, dict[str, str]] = defaultdict(dict)
        for fn in ("labels.json", "extra_labels.json"):
            p = RAW / "wikidata" / fn
            self.track(p)
            for row in json.loads(p.read_bytes())["results"]["bindings"]:
                q = row["id"]["value"].split("/")[-1]
                lang = row["v"].get("xml:lang", "")
                val = row["v"].get("value", "")
                if val:
                    self.wd_labels_by_qid[q][lang] = val

        # Precompute station names & multilingual normalized sets for all_coords
        self.station_names_clean: dict[str, set[str]] = {}
        self.station_names_strict: dict[str, set[str]] = {}
        self.station_names_raw: dict[str, list[str]] = {}
        self.station_cjk: dict[str, set[str]] = {}
        for r in self.all_stations.itertuples():
            raws = [str(r.name)] if pd.notna(r.name) else []
            if pd.notna(r.qid) and r.qid in self.wd_labels_by_qid:
                raws.extend(self.wd_labels_by_qid[r.qid].values())
            self.station_names_raw[r.station_id] = list(dict.fromkeys(raws))
            self.station_names_clean[r.station_id] = {
                c for x in raws if (c := clean_name(x))
            }
            self.station_names_strict[r.station_id] = {
                c for x in raws if (c := clean_name_strict(x))
            }
            cjks = set()
            for x in raws:
                if re.search(r"[\u3040-\u9fff\uac00-\ud7af]", x):
                    cx = clean_cjk(x)
                    if len(cx) >= 2:
                        cjks.add(cx)
            self.station_cjk[r.station_id] = cjks

        # Precompute release register & national_links lookup: (source, source_id) -> station_id
        self.reg_cand_map: dict[
            tuple[str, str], tuple[str, str, float | None, float | None]
        ] = {}
        for r in self.registers.itertuples():
            if pd.notna(r.candidate_station_id) and not bool(r.identity_disputed):
                self.reg_cand_map[(r.source, r.source_id)] = (
                    str(r.candidate_station_id),
                    str(r.match_basis),
                    None if pd.isna(r.nearest_m) else float(r.nearest_m),
                    None if pd.isna(r.next_gap_m) else float(r.next_gap_m),
                )

        self.nat_link_map: dict[
            tuple[str, str], tuple[str, str, float | None, float | None, float | None]
        ] = {}
        for r in self.national_links.itertuples():
            if r.join_type in ("matched", "new") and pd.notna(r.entity_id):
                sid = self.entity_to_station.get(str(r.entity_id))
                if sid:
                    self.nat_link_map[(r.source, r.source_id)] = (
                        sid,
                        str(r.join_type),
                        None if pd.isna(r.m) else float(r.m),
                        None if pd.isna(r.gap) else float(r.gap),
                        None if pd.isna(r.similarity) else float(r.similarity),
                    )

        # Vintage perm_identity_confirmed lookup
        self.vintage_map: dict[tuple[str, str], set[tuple[str, float]]] = defaultdict(
            set
        )
        for r in self.vintage.itertuples():
            if (
                bool(r.perm_identity_confirmed)
                and not bool(r.identity_disputed)
                and pd.notna(r.station_id)
            ):
                self.vintage_map[
                    (str(r.perm_ref_source), str(r.perm_ref_source_id))
                ].add(
                    (
                        str(r.station_id),
                        float(r.perm_distance_m)
                        if pd.notna(r.perm_distance_m)
                        else 0.0,
                    )
                )

        # Baseline sets & comparison indices on map stations
        self._build_baseline_indices()

    def _read_pq(self, path: Path) -> pd.DataFrame:
        self.track(path)
        return pd.read_parquet(path)

    def track(self, path: Path) -> str:
        key = str(path)
        if key not in self.sha_cache:
            self.sha_cache[key] = file_sha256(path)
            self.input_hashes[key] = self.sha_cache[key]
        return self.sha_cache[key]

    def verify_meta(self, path: Path) -> dict[str, Any]:
        key = str(path)
        if key not in self.meta_cache:
            mp = path.with_name(path.name + ".meta.json")
            digest = self.track(path)
            if mp.exists():
                self.track(mp)
                meta = json.loads(mp.read_bytes())
                if "sha256" in meta and meta["sha256"] and meta["sha256"] != digest:
                    raise ValueError(f"SHA-256 mismatch vs meta.json for {path}")
                self.meta_cache[key] = meta
            else:
                self.meta_cache[key] = {"path": key, "sha256": digest}
        return self.meta_cache[key]

    def _build_baseline_indices(self) -> None:
        # Heights: stations.tower_height_m + towers.tower_height_m
        tw = self.towers.dropna(subset=["tower_height_m"]).copy()
        self.base_heights: dict[str, list[float]] = defaultdict(list)
        for r in tw.itertuples():
            if r.station_id in self.map_ids:
                self.base_heights[r.station_id].append(float(r.tower_height_m))
        for r in self.map_stations.itertuples():
            if pd.notna(r.tower_height_m):
                self.base_heights[r.station_id].append(float(r.tower_height_m))
        self.base_height_ids = set(self.base_heights)

        # Structures/daymarks via lights -> membership (ALL lights + primary lights)
        lm = self.lights[
            [
                "record_id",
                "entity_id",
                "light_id",
                "source",
                "primary",
                "structure",
                "characteristic",
                "focal_m",
            ]
        ].copy()
        lm["station_id"] = lm["entity_id"].map(self.entity_to_station)
        lm = lm[lm["station_id"].isin(self.map_ids)]
        ls = lm.merge(
            self.structures[["record_id", "base", "shape", "tower_m"]],
            on="record_id",
            how="left",
        ).merge(
            self.daymarks[["record_id", "display_pattern"]], on="record_id", how="left"
        )
        self.base_colors: dict[str, set[str]] = defaultdict(set)
        self.base_shapes: dict[str, set[str]] = defaultdict(set)
        self.base_patterns: dict[str, set[str]] = defaultdict(set)
        self.base_struct_text: dict[str, list[str]] = defaultdict(list)
        for r in ls.itertuples():
            if pd.notna(r.base) and r.base not in ("unknown", "unobserved", ""):
                self.base_colors[r.station_id].add(str(r.base))
            if pd.notna(r.shape) and r.shape not in ("unknown", "unobserved", ""):
                self.base_shapes[r.station_id].add(str(r.shape))
            if pd.notna(r.display_pattern) and r.display_pattern not in (
                "unknown",
                "unobserved",
                "",
            ):
                self.base_patterns[r.station_id].add(str(r.display_pattern))
            if pd.notna(r.structure) and str(r.structure).strip():
                self.base_struct_text[r.station_id].append(str(r.structure).strip())
        self.base_color_ids = set(self.base_colors)
        self.base_shape_ids = set(self.base_shapes)
        self.base_pattern_ids = set(self.base_patterns)

        # Fabric (published documentary)
        self.fab_materials: dict[str, set[str]] = defaultdict(set)
        self.fab_systems: dict[str, set[str]] = defaultdict(set)
        self.fab_styles: dict[str, set[str]] = defaultdict(set)
        for r in self.fabric.itertuples():
            if r.station_id not in self.map_ids:
                continue
            if r.attribute == "material":
                self.fab_materials[r.station_id].add(str(r.value))
            elif r.attribute == "structural_system":
                self.fab_systems[r.station_id].add(str(r.value))
            elif r.attribute == "style":
                self.fab_styles[r.station_id].add(str(r.value))

        # Auxiliary release tables: design_claims & service_claims & event_claims
        self.dc_by_prop: dict[str, set[str]] = {
            p: set(
                self.design_claims.loc[
                    self.design_claims["property"].eq(p), "station_id"
                ]
            )
            & self.map_ids
            for p in ("P186", "P149", "P1419", "P9597")
        }
        self.sc_by_prop: dict[str, set[str]] = {
            p: set(
                self.service_claims.loc[
                    self.service_claims["property"].eq(p), "station_id"
                ]
            )
            & self.map_ids
            for p in ("P729", "P576")
        }
        self.sc_p729_years: dict[str, set[int]] = defaultdict(set)
        self.sc_p576_years: dict[str, set[int]] = defaultdict(set)
        for r in self.service_claims.itertuples():
            if r.station_id in self.map_ids and pd.notna(r.year):
                if r.property == "P729":
                    self.sc_p729_years[r.station_id].add(int(r.year))
                elif r.property == "P576":
                    self.sc_p576_years[r.station_id].add(int(r.year))

        self.base_first_lit: dict[str, int] = {}
        self.base_tower_built: dict[str, int] = {}
        self.base_established: dict[str, int] = {}
        self.base_fresnel_upgrade: dict[str, int] = {}
        self.base_p571: dict[str, int] = {}
        for r in self.map_stations.itertuples():
            if pd.notna(r.year_first_lit):
                self.base_first_lit[r.station_id] = int(r.year_first_lit)
            if pd.notna(r.year_tower_built):
                self.base_tower_built[r.station_id] = int(r.year_tower_built)
            if pd.notna(r.year_station_established):
                self.base_established[r.station_id] = int(r.year_station_established)
            if pd.notna(r.year_fresnel_upgrade):
                self.base_fresnel_upgrade[r.station_id] = int(r.year_fresnel_upgrade)
            if pd.notna(r.p571):
                self.base_p571[r.station_id] = int(r.p571)
        self.base_event_claim_ids = (
            set(self.event_claims["station_id"].dropna()) & self.map_ids
        )
        self.base_register_linked_ids = (
            set(
                self.registers.loc[
                    self.registers["candidate_station_id"].notna()
                    & ~self.registers["identity_disputed"].astype(bool),
                    "candidate_station_id",
                ]
            )
            & self.map_ids
        )
        self.base_nps_ids = set(
            self.map_stations.loc[
                self.map_stations["nps_inventory_id"].notna(), "station_id"
            ]
        )

    def query_nearest(self, lat: float, lon: float) -> tuple[str, float, float]:
        pt = coords(pd.DataFrame({"lat": [lat], "lon": [lon]}))[0]
        dists, idxs = self.all_tree.query(pt, k=2)
        st = self.all_coords.iloc[int(idxs[0])]
        return str(st["station_id"]), float(dists[0]), float(dists[1] - dists[0])

    def distance_to_station(
        self, lat: float, lon: float, station_id: str
    ) -> float | None:
        row = self.all_stations.loc[self.all_stations["station_id"].eq(station_id)]
        if row.empty or not bool(row.iloc[0]["has_coordinates"]):
            return None
        slat, slon = float(row.iloc[0]["lat"]), float(row.iloc[0]["lon"])
        p1 = coords(pd.DataFrame({"lat": [lat], "lon": [lon]}))[0]
        p2 = coords(pd.DataFrame({"lat": [slat], "lon": [slon]}))[0]
        return float(np.linalg.norm(p1 - p2))

    def station_gate_reason(
        self, station_id: str, entity_id: str | None = None, *, allow_ended: bool = True
    ) -> str | None:
        if station_id not in self.map_ids:
            return "not_in_counted_map_stations"
        if station_id in self.code_conflict_stations:
            return "station_code_conflict_unresolved"
        if station_id in self.multi_entity_stations:
            return "multi_entity_station"
        if (
            entity_id is not None
            and entity_id in self.entity_is_rep
            and not self.entity_is_rep[entity_id]
        ):
            return "nonrepresentative_member"
        if (
            not allow_ended
            and entity_id is not None
            and entity_id in self.ended_entities
        ):
            return "item_has_end_event"
        return None

    def link_record(
        self,
        *,
        source: str,
        source_id: str,
        names: list[str],
        lat: float | None = None,
        lon: float | None = None,
        allowed_countries: set[str] | None = None,
        adm_id: str | None = None,
        station_type: str | None = None,
        max_name_dist_m: float = 150.0,
        max_adm_dist_m: float = 250.0,
        min_gap_m: float = 80.0,
        allow_reuse_register: bool = True,
        allow_reuse_national: bool = True,
        require_non_buoy: bool = True,
        max_cjk_dist_m: float = 250.0,
    ) -> tuple[LinkHit | None, str | None]:
        """Conservative identity resolver for a single external/local record.

        Returns (LinkHit, None) if cleanly linked to a map station, or
        (LinkHit_or_None, reject_reason) if rejected/disputed.
        """
        if (source, source_id) in self.disputed_register_keys:
            return None, "register_identity_disputed"

        if (
            require_non_buoy
            and station_type
            and EXCLUDED_AID_TYPES.search(str(station_type))
        ):
            return None, "excluded_station_type"

        # 1. Existing release register link (registers.candidate_station_id)
        if allow_reuse_register and (source, source_id) in self.reg_cand_map:
            sid, basis, m, gap = self.reg_cand_map[(source, source_id)]
            if sid in self.map_ids:
                row = self.map_by_id[sid]
                tier = (
                    "direct_key" if basis in ("admiralty", "source") else "release_link"
                )
                ev = (
                    f"registers:{basis};m={m:.1f};gap={gap:.1f}"
                    if m is not None and gap is not None
                    else f"registers:{basis}"
                )
                return LinkHit(
                    sid, row["entity_id"], tier, f"register:{basis}", ev, m, gap
                ), None
            return None, "not_in_counted_map_stations"

        # 2. Existing release national_links (matched/new) — require sim>=80 and m<=150 if matched
        if allow_reuse_national and (source, source_id) in self.nat_link_map:
            sid, jtype, m, gap, sim = self.nat_link_map[(source, source_id)]
            if sid in self.map_ids:
                row = self.map_by_id[sid]
                if jtype == "new":
                    return LinkHit(
                        sid,
                        row["entity_id"],
                        "direct_key",
                        "national_links:new",
                        "national_links:new",
                        0.0,
                        None,
                    ), None
                # For matched, require directional compatibility and distance/similarity check
                if (
                    m is not None
                    and m <= 150.0
                    and (sim is not None and sim >= 80.0 or m <= 35.0)
                ) and (
                    not any(directional_conflict(nm, row["name"]) for nm in names if nm)
                ):
                    ev = f"national_links:matched;m={m:.1f};sim={sim or 0:.0f};gap={gap or 0:.1f}"
                    return LinkHit(
                        sid,
                        row["entity_id"],
                        "release_link",
                        "national_links:matched",
                        ev,
                        m,
                        gap,
                    ), None
                return None, "national_link_below_strict_threshold"
            return None, "not_in_counted_map_stations"

        # 3. Existing vintage perm_identity_confirmed (unique station)
        if allow_reuse_register and (source, source_id) in self.vintage_map:
            vset = self.vintage_map[(source, source_id)]
            sids = {s for s, _ in vset}
            if len(sids) == 1:
                sid = next(iter(sids))
                dm = min(d for _, d in vset)
                if sid in self.map_ids and dm <= 250.0:
                    row = self.map_by_id[sid]
                    if not any(
                        directional_conflict(nm, row["name"]) for nm in names if nm
                    ):
                        return LinkHit(
                            sid,
                            row["entity_id"],
                            "release_link",
                            "vintage:perm_confirmed",
                            f"vintage:perm_confirmed;m={dm:.1f}",
                            dm,
                            None,
                        ), None

        # 4. Exact unique Admiralty ID + distance <= max_adm_dist_m
        adm = norm_admiralty(adm_id)
        if adm and adm in self.adm_to_station:
            sid = self.adm_to_station[adm]
            if sid in self.map_ids:
                row = self.map_by_id[sid]
                if (
                    allowed_countries is None or row["country"] in allowed_countries
                ) and (
                    lat is not None
                    and lon is not None
                    and pd.notna(lat)
                    and pd.notna(lon)
                ):
                    dm = self.distance_to_station(float(lat), float(lon), sid)
                    if dm is not None and dm <= max_adm_dist_m:
                        _, _, gap = self.query_nearest(float(lat), float(lon))
                        if gap >= min_gap_m or dm <= 50.0:
                            return LinkHit(
                                sid,
                                row["entity_id"],
                                "direct_key",
                                "admiralty+position",
                                f"adm={adm};m={dm:.1f};gap={gap:.1f}",
                                dm,
                                gap,
                            ), None
                    return None, "admiralty_far_or_crowded"

        # 5. Coordinate + exact multilingual normalized name (with gap + country + directional guard + non-conflicting Admiralty)
        if lat is None or lon is None or pd.isna(lat) or pd.isna(lon):
            return None, "no_coordinates"
        nsid, dm, gap = self.query_nearest(float(lat), float(lon))
        if nsid not in self.map_ids:
            return None, "not_in_counted_map_stations"
        row = self.map_by_id[nsid]
        if allowed_countries is not None and row["country"] not in allowed_countries:
            return None, "country_mismatch"
        if adm and row.get("adm_norm") and adm != row["adm_norm"]:
            return None, "admiralty_conflict"
        if gap < min_gap_m:
            return None, "crowded_neighbor_gap"

        # Check Latin multilingual exact match
        clean_set = {c for nm in names if nm and len(c := clean_name(nm)) >= 4}
        strict_set = {c for nm in names if nm and len(c := clean_name_strict(nm)) >= 4}
        st_clean = self.station_names_clean[nsid]
        st_strict = self.station_names_strict[nsid]
        if dm <= max_name_dist_m and (clean_set & st_clean or strict_set & st_strict):
            if any(directional_conflict(nm, row["name"]) for nm in names if nm):
                return None, "directional_conflict"
            matched_tok = min((strict_set & st_strict) or (clean_set & st_clean))
            return LinkHit(
                nsid,
                row["entity_id"],
                "corroborated_multilingual",
                "multilingual_name+position",
                f"tok={matched_tok};m={dm:.1f};gap={gap:.1f}",
                dm,
                gap,
            ), None

        # Check CJK/Hangul exact label match
        cjk_set = {
            c
            for nm in names
            if nm
            and re.search(r"[\u3040-\u9fff\uac00-\ud7af]", str(nm))
            and len(c := clean_cjk(nm)) >= 2
        }
        st_cjk = self.station_cjk[nsid]
        if dm <= max_cjk_dist_m and cjk_set and st_cjk:
            overlap = [c for c in sorted(cjk_set) if c in st_cjk]
            if overlap:
                if any(
                    directional_conflict(nm, sraw)
                    for nm in names
                    for sraw in self.station_names_raw[nsid]
                    if nm and sraw
                ):
                    return None, "directional_conflict"
                return LinkHit(
                    nsid,
                    row["entity_id"],
                    "corroborated_multilingual",
                    "cjk_label+position",
                    f"cjk={overlap[0]};m={dm:.1f};gap={gap:.1f}",
                    dm,
                    gap,
                ), None

        if dm <= 150.0:
            return None, "proximity_without_name_match"
        return None, "unmatched"
