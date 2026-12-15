"""Restore every signal at an admitted aid. Keep marginal fixed towers in a distinct stratum."""

import pandas as pd
import numpy as np
from .classify import evidence, measures
from .sources import OUT, write, sha
from .optics.photometry import angular_grid, sectors

ROOT = OUT / "additional"
GLOBAL = OUT / "global"


def fixed_towers(d):
    _, tower, afloat, warning, minor = evidence(d)
    extra = (
        d["class"].eq("review") & tower & ~afloat & ~warning & ~minor & d.score.ge(0.90)
    )
    suspect = d.structure.str.contains(
        r"(?i)\b(?:skeleton|skeletal|framework|lattice|radio|antenna|mast|platform|chimney|pipeline|flare|oil|derrick|cardinal|tripod|stake|post|dayboard|pylon|crane)\b",
        na=False,
    )
    location = d.name.str.contains(
        r"(?i)\b(?:harbou?r|wharf|quay|mole|marina|dock|breakwater|entrance|club|terminal|basin|jetee|weir|airfield|marina|river|canal|lock|channel|inner|outer|landing)\b",
        na=False,
    )
    size = (
        pd.read_parquet(
            OUT / "hybrid/structures.parquet", columns=["record_id", "tower_m"]
        )
        .set_index("record_id")
        .tower_m
    )
    optical = d.characteristic.fillna("").str.match(
        r"^\s*(?:Fl|LFl|Oc|Q|Iso|VQ|F\.|Al|Mo)", case=False
    )
    main = d.record_id.map(size).between(10, 200) | (
        d.range_nm.ge(6) & d.focal_m.ge(10)
    )
    return (
        extra
        & ~suspect
        & ~location
        & optical
        & main
        & d.range_nm.between(1, 60)
        & d.focal_m.between(5, 600)
    )


def select():
    ROOT.mkdir(exist_ok=True)
    selected = pd.read_parquet(GLOBAL / "lights.parquet")
    assignments = (
        pd.read_parquet(GLOBAL / "membership.parquet").set_index("entity_id").station_id
    )
    primary = selected[
        [
            "source",
            "source_id",
            "light_id",
            "record_id",
            "entity_id",
            "name",
            "lat",
            "lon",
            "admiralty",
        ]
    ].copy()
    primary["station_id"] = primary.entity_id.map(assignments)
    c = pd.read_parquet(OUT / "classified.parquet")
    more = c[fixed_towers(c)].copy()
    # All source characteristics of a candidate remain inspectable. Its station identity is unresolved.
    more["light_id"] = more.id
    more["station_id"] = "review:" + more.id
    more["entity_id"] = None
    aids = pd.concat([primary, more[primary.columns]], ignore_index=True)
    obs = pd.read_parquet(OUT / "lights.parquet")
    a = obs.merge(
        aids, on=["source", "source_id"], suffixes=("", "_aid"), validate="m:1"
    )
    if not a.record_id.is_unique or len(a[a.record_id == a.record_id_aid]) != len(aids):
        raise ValueError("Primary coverage")
    a["is_primary"] = a.record_id.eq(a.record_id_aid)
    a["stratum"] = np.where(a.entity_id.isna(), "fixed_tower_review", "catalog")
    a["same_position"] = (a.lat - a.lat_aid).abs().lt(1e-6) & (
        a.lon - a.lon_aid
    ).abs().lt(1e-6)
    a["code_conflict"] = (
        a.admiralty.notna() & a.admiralty_aid.notna() & a.admiralty.ne(a.admiralty_aid)
    )
    signal = pd.read_parquet(OUT / "signals.parquet", columns=["record_id", "kind"])
    a = a.merge(signal, on="record_id", how="left", validate="1:1").rename(
        columns={"light_id": "parent_light_id"}
    )
    a["light_id"] = ("component:" + a.record_id).where(
        ~a.is_primary | a.entity_id.isna(), a.parent_light_id
    )
    a["license"] = a.source.map({"nga": "NGA Marlin historical", "uscg": "USCG NAVCEN"})
    a.to_parquet(GLOBAL / "components.parquet", index=False, compression="zstd")
    b = a[(~a.is_primary | a.entity_id.isna()) & a.kind.eq("light")].copy()
    b["reason"] = "eligible"
    b["sectors"] = ""
    for i, row in b.iterrows():
        reason = "eligible"
        if not row.same_position or row.code_conflict:
            reason = "check_identity"
        elif not (
            pd.notna(row.focal_m)
            and 0.1 <= row.focal_m <= 600
            and pd.notna(row.range_nm)
            and 0.1 <= row.range_nm <= 60
        ):
            reason = "missing_or_suspect_height_or_range"
        elif str(row.removal).upper() == "Y":
            reason = "removed"
        else:
            try:
                arcs, flags = sectors(
                    row.remarks if pd.notna(row.remarks) else "", row.characteristic
                )
                _, colors = angular_grid(720, arcs, row.characteristic)
                if "?" in colors or not colors.any():
                    reason = "unresolved_colour"
                b.at[i, "sectors"] = "|".join(flags)
            except ValueError as exc:
                reason = str(exc)
        b.at[i, "reason"] = reason
    b.to_parquet(ROOT / "selection.parquet", compression="zstd", index=False)
    v = b[b.reason.eq("eligible")].copy().fillna({"remarks": ""})
    v = v.assign(y=v.lat // 1, x=v.lon // 1).sort_values(
        ["y", "x", "lat", "lon", "light_id"]
    )
    keys = "light_id record_id lon lat focal_m range_nm range_raw remarks characteristic".split()
    v = v[keys]
    todo = v.astype(object).where(v.notna(), None).to_dict("records")
    extra = a[~a.is_primary & a.entity_id.notna()]
    report = dict(
        aids=len(selected),
        additional_tower_candidates=len(more),
        components=len(a),
        catalog_secondary=len(extra),
        secondary_by_type=extra.kind.fillna("uncompiled").value_counts().to_dict(),
        positions_differ=int((~extra.same_position).sum()),
        conflicts=int(extra.code_conflict.sum()),
        requests=len(todo),
        by_reason=b.reason.value_counts().to_dict(),
        sha256=sha(GLOBAL / "components.parquet"),
    )
    print(report)
    write(ROOT / "source.json", report)
    write(ROOT / "requests.json", todo)
    return todo


def evaluate():
    d = pd.read_parquet(OUT / "classified.parquet")
    d["frozen"] = d["class"].isin(["linked", "coastal_candidate"])
    d["expanded"] = d.frozen | fixed_towers(d)
    for key, folder in [("national", OUT / "research_only"), ("osm", OUT / "odbl")]:
        ref = pd.read_parquet(folder / (key + "_validation.parquet"))
        z = ref.merge(d[["id", "frozen", "expanded", "qid"]], on="id", validate="1:1")
        if len(z) != len(ref):
            raise ValueError("Dropped test rows")
        report = {
            stage: {
                k: measures(t.label.astype(bool), t[stage])
                for k, t in [
                    ("all", z),
                    ("qid", z[z.qid.notna()]),
                    ("unlinked", z[z.qid.isna()]),
                ]
            }
            for stage in ["pred", "frozen", "expanded"]
        }
        write(folder / "admission.json", report)
        print(
            key, [(k, r["all"]["f1"], r["unlinked"]["f1"]) for k, r in report.items()]
        )


if __name__ == "__main__":
    select()
    evaluate()
