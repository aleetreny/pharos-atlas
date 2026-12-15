"""Independent reading of photographs for ambiguous text terms, plus control images."""

import hashlib
from .blind_pairs import THUMBS
from .sources import OUT, sha
import pandas as pd
from PIL import Image

FOLDER = OUT / "research_only/pattern"


def code(s):
    return hashlib.sha256(("column-seven/" + s).encode()).hexdigest()[:16]


def roster():
    t = pd.read_parquet(
        OUT / "hybrid/triage.parquet",
        columns=["qid", "sha1", "origin", "license_complete"],
    )
    l = pd.read_parquet(
        OUT / "release/global/lights.parquet",
        columns=["record_id", "source", "volume", "structure", "qid", "meters"],
    )
    a = l[l.qid.notna() & l.structure.notna()].merge(
        t[t.origin.eq("P18") & t.license_complete], on="qid"
    )
    a["case"] = a.sha1.map(code)
    a = a.sort_values(["meters", "sha1", "record_id"])
    exact = a.structure.str.contains(r"\bstripes?\b", case=False)
    term = a[exact].drop_duplicates("sha1")
    bands = (
        a[~a.sha1.isin(term.sha1) & a.structure.str.contains(r"\bbands?\b", case=False)]
        .drop_duplicates("sha1")
        .sort_values("case")
        .head(55)
    )
    rest = (
        a[~a.sha1.isin(set(term.sha1) | set(bands.sha1))]
        .drop_duplicates("sha1")
        .sort_values("case")
        .head(40)
    )
    return (
        pd.concat(
            [
                term.assign(group="stripe"),
                bands.assign(group="band"),
                rest.assign(group="other"),
            ]
        )
        .sort_values("case")
        .reset_index(drop=True)
    )


def contrast():
    from .attributes import CORE
    from .blind_pairs import REVIEW, FREEZE
    from .blind_score import measures

    a = roster()
    tasks = pd.read_csv(FOLDER / "tasks.csv", keep_default_na=False)
    votes = pd.read_csv(REVIEW / "pattern_photo.csv", keep_default_na=False)
    if (
        not a.case.equals(tasks.case)
        or not a.case.is_unique
        or not (tasks.pattern == "").all()
        or not votes[["case", "file"]].equals(tasks[["case", "file"]])
        or not votes.pattern.isin(CORE["pattern"] + ["plain"]).all()
    ):
        raise ValueError("Unmatched photo audit")
    for k, f in zip(a.sha1, tasks.file):
        if sha(FOLDER / f) != sha(THUMBS / (k + ".img")):
            raise ValueError("Photo changed")
    release = OUT / "release"
    patterns = pd.read_parquet(release / "hybrid/daymarks.parquet")
    before = pd.read_parquet(
        release / "hybrid/structures.parquet", columns=["record_id", "pattern"]
    )
    images = a.assign(photo=votes.pattern).merge(
        patterns, on="record_id", validate="m:1"
    )
    if len(images) != len(a):
        raise ValueError("Missing tower description")
    frozen = pd.read_csv(FREEZE)
    images["also_blind"] = images.sha1.isin(frozen.sha1)
    # The three blind references used different rulings on the word stripe.
    curves = {}
    p = patterns.merge(before, validate="1:1")
    for name in ("text_review", "text_holdout", "blind_text"):
        reader = pd.read_csv(REVIEW / (name + ".csv"))
        if name == "blind_text":
            reader = reader.merge(
                frozen[["record_id", "text_id"]],
                left_on="case",
                right_on="text_id",
                validate="1:1",
            )
        data = p.set_index("record_id").loc[reader.record_id].reset_index(drop=True)
        curves[name] = {
            col: measures(reader.pattern, data[col])
            for col in ["pattern", "catalog_pattern", "display_pattern"]
        }
    lights = pd.read_parquet(
        release / "global/lights.parquet", columns=["light_id", "record_id"]
    )
    v = pd.read_parquet(release / "global/vintage.parquet")
    v = v[v.perm_ref_source.eq("ca_ccg_notmar") & v.perm_identity_confirmed]
    refs = pd.read_parquet(
        release / "global/registers.parquet",
        columns=["source", "source_id", "structure_desc"],
    )
    ca = lights.merge(
        patterns[patterns.pattern_rule.eq("nga_convention")], validate="1:1"
    ).merge(v, on="light_id", validate="1:1")
    ca = ca.merge(
        refs[refs.source.eq("ca_ccg_notmar")],
        left_on="perm_ref_source_id",
        right_on="source_id",
        validate="m:1",
    )
    ca["strict"] = ~(ca.code_conflict | ca.identity_disputed | ca.type_incompatible)
    ca["explicit_vertical"] = (
        ca.structure_desc.str.split("|")
        .str[0]
        .str.contains(r"\bvertical stripes?\b", case=False, na=False)
    )
    return images, ca, curves


def summarize():
    from .blind_pairs import REVIEW

    images, ca, curves = contrast()
    return dict(
        photo_sha256=sha(REVIEW / "pattern_photo.csv"),
        cases=images.groupby("group").size().to_dict(),
        overlap=int(images.also_blind.sum()),
        photo_counts={
            f"{source}/{group}/{rule}": rows.photo.value_counts().to_dict()
            for (source, group, rule), rows in images.groupby(
                ["source", "group", "pattern_rule"]
            )
        },
        ca_confirmed=len(ca),
        ca_strict=int(ca.strict.sum()),
        ca_vertical=int(ca.explicit_vertical.sum()),
        ca_vertical_strict=int((ca.explicit_vertical & ca.strict).sum()),
        label_sensitivity=curves,
    )


if __name__ == "__main__":
    FOLDER.mkdir(parents=True, exist_ok=True)
    a = roster()
    rows = []
    for r in a.itertuples():
        path = THUMBS / (r.sha1 + ".img")
        with Image.open(path) as img:
            ext = {"JPEG": "jpg", "PNG": "png"}[img.format]
        out = FOLDER / (r.case + "." + ext)
        if not out.exists():
            out.write_bytes(path.read_bytes())
        if sha(out) != sha(path):
            raise ValueError("Photo mismatch")
        rows.append(dict(case=r.case, file=out.name, pattern=""))
    pd.DataFrame(rows).to_csv(FOLDER / "tasks.csv", index=False)
    print(a.groupby("group").size(), len(a), sha(FOLDER / "tasks.csv"))
