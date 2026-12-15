"""Frozen comparison with disjoint stations and description templates. Local evaluation only."""

import hashlib
import io
import json
import re
from pathlib import Path

import pandas as pd
from PIL import Image, ImageOps
from .sources import OUT, RAW, sha, write

DEST = OUT / "research_only/blind_pairs"
REVIEW = Path("research/validation")
FREEZE = REVIEW / "blind_pairs.csv"
THUMBS = RAW / "commons/thumbs"
FRAME = OUT / "release/global"
SEED = "pharos-054-independent"
# Lock out the literal examples used in the language-model instruction, too.
EXAMPLES = [
    "White round concrete tower",
    "Metal tower, red lantern",
    "Red octagonal tower, white bands",
    "White square tower, black diagonal stripes",
    "Green skeleton tower, white top",
    "Yellow post",
]


def template(t):
    return re.sub(r"[^a-z]+", " ", t.casefold()).strip()


def token(s):
    return hashlib.sha256((SEED + "/" + s).encode()).hexdigest()[:16]


def pixels(k):
    path = THUMBS / (k + ".img")
    content = path.read_bytes()
    if (
        hashlib.sha256(content).hexdigest()
        != json.loads(path.with_suffix(".img.meta.json").read_bytes())["sha256"]
    ):
        raise ValueError("Thumbnail receipt differs")
    with Image.open(io.BytesIO(content)) as src:
        p = ImageOps.exif_transpose(src).convert("RGB")
        return hashlib.sha256(
            f"{p.width}x{p.height}/".encode() + p.tobytes()
        ).hexdigest()


def sample():
    # Read attribution and station fields only, no scores, labels or ranking.
    cols = ["station_id", "qid", "sha1", "origin", "license_complete", "mime"]
    x = pd.read_parquet(OUT / "hybrid/triage.parquet", columns=cols)
    stations = pd.read_parquet(
        FRAME / "stations.parquet",
        columns=[
            "station_id",
            "country",
            "has_coordinates",
            "count_default",
            "code_conflict",
        ],
    )
    links = pd.read_parquet(
        FRAME / "membership.parquet", columns=["station_id", "entity_id"]
    )
    l = pd.read_parquet(
        FRAME / "lights.parquet",
        columns=[
            "entity_id",
            "record_id",
            "structure",
            "accepted",
            "qid",
            "meters",
            "volume",
            "source",
        ],
    )
    l = l.merge(links, on="entity_id", validate="m:1").merge(
        pd.read_parquet(OUT / "structure_keys.parquet"), on="record_id", validate="1:1"
    )
    previous = pd.concat(
        [
            pd.read_csv(REVIEW / name, usecols=["sha1", "station_id"])
            for name in ("train_groups.csv", "fine_groups.csv")
        ]
    )
    if len(previous) != 900 or not previous.sha1.is_unique:
        raise ValueError("Unexpected training/audit roster")
    hold = pd.read_csv(REVIEW / "text_holdout.csv", usecols=["key", "record_id"])
    gold = pd.read_csv(REVIEW / "text_review.csv", usecols=["record_id"])
    texts = json.loads((OUT / "structures.json").read_bytes())
    keys = pd.read_parquet(OUT / "structure_keys.parquet").set_index("record_id").key
    seen_ids = set(hold.record_id) | set(gold.record_id)
    seen_text = {template(texts[key]) for key in keys.loc[sorted(seen_ids)]} | set(
        map(template, EXAMPLES)
    )
    seen_stations = set(previous.station_id) | set(
        l.loc[l.record_id.isin(seen_ids), "station_id"]
    )
    x = x[
        x.license_complete
        & x.origin.eq("P18")
        & ~x.sha1.isin(previous.sha1)
        & ~x.station_id.isin(seen_stations)
    ]
    d = x.merge(l[l.accepted.eq(True)], on=["qid", "station_id"]).merge(
        stations[
            stations.count_default & stations.has_coordinates & ~stations.code_conflict
        ],
        on="station_id",
        validate="m:1",
    )
    d["template"] = d.structure.map(template)
    d = d[d.meters.le(100) & ~d.template.isin(seen_text | {""})].copy()
    d["stratum"] = d.source + d.volume.astype(str)
    d["shuffle"] = d.sha1.map(token)
    d = d.sort_values(["meters", "shuffle", "record_id"]).drop_duplicates("station_id")
    d = d.sort_values(["shuffle", "record_id"]).drop_duplicates("template")
    d["order"] = d.groupby("stratum").cumcount()
    occupied = set(map(pixels, previous.sha1))
    choices = []
    for t in d.sort_values(["order", "shuffle"]).itertuples():
        key = pixels(t.sha1)
        if key not in occupied:
            occupied.add(key)
            choices.append(t.Index)
        if len(choices) == 500:
            break
    picked = d.loc[choices].copy()
    if len(picked) != 500 or not picked.qid.is_unique or not picked.sha1.is_unique:
        raise ValueError("Insufficient independent pairs")
    for role in ("text", "photo", "tint"):
        picked[role + "_id"] = picked.sha1.map(
            lambda k: role[0] + token(role + "/" + k)
        )
    picked["thumb_sha256"] = picked.sha1.map(lambda k: sha(THUMBS / (k + ".img")))
    return picked[
        [
            "station_id",
            "qid",
            "record_id",
            "key",
            "sha1",
            "thumb_sha256",
            "stratum",
            "country",
            "text_id",
            "photo_id",
            "tint_id",
        ]
    ].reset_index(drop=True)


def lock():
    data = sample()
    body = data.to_csv(index=False, lineterminator="\n").encode()
    if FREEZE.exists():
        if FREEZE.read_bytes() != body:
            raise ValueError("Frozen sample changed")
    else:
        FREEZE.write_bytes(body)
    return data


def check_or_write(p, data):
    if p.exists():
        if p.read_bytes() != data:
            raise ValueError("Existing task differs: " + str(p))
    else:
        p.write_bytes(data)


def packets():
    data = lock()
    texts = json.loads((OUT / "structures.json").read_bytes())
    hashes = {}
    for role in ("text", "photo", "tint"):
        path = DEST / role
        path.mkdir(parents=True, exist_ok=True)
        rows = []
        for r in data.sort_values(role + "_id").itertuples():
            k = getattr(r, role + "_id")
            if role == "text":
                rows.append(
                    dict(
                        case=k,
                        description=texts[r.key].strip(),
                        base="",
                        pattern="",
                        shape="",
                    )
                )
            else:
                img = (THUMBS / (r.sha1 + ".img")).read_bytes()
                with Image.open(io.BytesIO(img)) as im:
                    ext = {"JPEG": "jpg", "PNG": "png"}[im.format]
                    im.verify()
                name = k + "." + ext
                check_or_write(path / name, img)
                hashes[role + "/" + name] = r.thumb_sha256
                if role == "tint":
                    rows.append(dict(case=k, file=name, colour_evident=""))
                else:
                    rows.append(
                        dict(
                            case=k,
                            file=name,
                            exterior_candidate="",
                            visibly_monochrome="",
                            base="",
                            pattern="",
                            shape="",
                            material="",
                            site="",
                            condition="",
                            form="",
                        )
                    )
        check_or_write(
            path / "tasks.csv", pd.DataFrame(rows).to_csv(index=False).encode()
        )
        hashes[role + "/tasks.csv"] = sha(path / "tasks.csv")
    if len(hashes) != 1003:
        raise ValueError("Packet collision")
    # Keep attribution out of the reader's inputs. No redistribution of copies.
    meta = pd.read_parquet(
        OUT / "hybrid/triage.parquet",
        columns=[
            "sha1",
            "title",
            "Artist",
            "descriptionurl",
            "Credit",
            "LicenseUrl",
            "LicenseShortName",
            "Attribution",
        ],
    )
    check_or_write(
        DEST / "local_credits.csv",
        data[["photo_id", "tint_id", "sha1"]]
        .merge(meta, validate="1:1")
        .to_csv(index=False)
        .encode(),
    )
    hashes["local_credits.csv"] = sha(DEST / "local_credits.csv")
    write(
        DEST / "tasks.json",
        dict(local_only=True, inputs=hashes, sample_sha256=sha(FREEZE)),
    )
    print(
        len(data),
        data.country.nunique(),
        data.stratum.value_counts().to_dict(),
        sha(FREEZE),
    )


MODEL = ["Qwen/Qwen2.5-VL-7B-Instruct", "cc594898137f460bfe9f0759e9844b3ce807cfb5"]


def verify_packets(d):
    receipt = json.loads((DEST / "tasks.json").read_bytes())
    if not receipt.get("local_only") or receipt["sample_sha256"] != sha(FREEZE):
        raise ValueError("Packets not tied to frozen sample")
    paths = {"local_credits.csv", "photo/tasks.csv", "text/tasks.csv", "tint/tasks.csv"}
    for role in ("text", "photo", "tint"):
        entries = pd.read_csv(DEST / role / "tasks.csv", keep_default_na=False)
        if entries.case.tolist() != sorted(d[role + "_id"]):
            raise ValueError("Packet key differs")
        baseline = d.set_index(role + "_id").loc[entries.case]
        if role == "text":
            texts = json.loads((OUT / "structures.json").read_bytes())
            if entries.description.tolist() != [texts[k].strip() for k in baseline.key]:
                raise ValueError("Text mismatch")
        else:
            for f, key, h in zip(entries.file, entries.case, baseline.thumb_sha256):
                if (
                    f not in (key + ".jpg", key + ".png")
                    or receipt["inputs"][role + "/" + f] != h
                ):
                    raise ValueError("Thumbnail mismatch")
                paths.add(role + "/" + f)
        if (
            entries.drop(columns=["description", "case", "file"], errors="ignore")
            .ne("")
            .any()
            .any()
        ):
            raise ValueError("Expected blank form")
    if set(receipt["inputs"]) != paths or any(
        sha(DEST / p) != receipt["inputs"][p] for p in paths
    ):
        raise ValueError("Input or credit receipt invalid")


def readings(role, *, folder=REVIEW):
    jobs = pd.read_csv(DEST / role / "tasks.csv", keep_default_na=False)
    votes = pd.read_csv(folder / f"blind_{role}.csv", keep_default_na=False, dtype=str)
    inputs = ["case"] + (["file"] if role != "text" else [])
    fields = [f for f in jobs.columns if f not in inputs + ["description"]]
    from .attributes import CORE, DETAIL

    vocab = CORE | DETAIL
    if (
        list(votes.columns) != inputs + fields
        or len(votes) != 500
        or not votes.case.is_unique
        or not votes[inputs].equals(jobs[inputs])
    ):
        raise ValueError(f"Incorrect or reordered {role} votes")
    for k in fields:
        if not votes[k].isin(vocab.get(k, ["0", "1"])).all():
            raise ValueError(f"Unexpected {role} code for {k}")
    if (
        role == "photo"
        and (votes.visibly_monochrome.eq("1") & votes.base.ne("unknown")).any()
    ):
        raise ValueError("Colour attributed to a monochrome photo")
    return votes.set_index("case")[fields]


def partition(stage, d):
    if stage == "pilot":
        return d.iloc[:16]
    if stage == "body":
        pilot = json.loads((DEST / "pilot.json").read_bytes())
        if set(pilot["items"]) != set(d.sha1.iloc[:16]) or pilot["model"] != MODEL:
            raise ValueError("Incomplete pilot")
        return d.iloc[16:]
    if stage != "colour":
        raise ValueError(stage)
    from .paired import multichromatic

    allow = readings("tint").colour_evident.eq("1")
    chroma = d.sha1.map(lambda k: multichromatic((THUMBS / (k + ".img")).read_bytes()))
    return d[d.tint_id.isin(allow[allow].index) & chroma]


def read_stage(stage, d):
    import math
    from .attributes import CORE, DETAIL

    data = json.loads((DEST / (stage + ".json")).read_bytes())
    reference = json.loads((OUT / "vision/paired-02.json").read_bytes())
    fields = CORE | DETAIL
    if stage == "colour":
        fields = {"base": CORE["base"]}
    else:
        fields.pop("base")
    requested = set(partition(stage, d).sha1)
    if (
        not requested
        or set(data["items"]) != requested
        or set(data["margins"]) != requested
    ):
        raise ValueError("Mismatch in visual records")
    if (
        MODEL != data["model"]
        or MODEL != reference["model"]
        or sha(FREEZE) != data["sample_sha256"]
        or data["prompts"] != {k: reference["prompts"][k] for k in fields}
    ):
        raise ValueError("Unexpected sample, model or prompt")
    for k in requested:
        values = data["items"][k]
        margin = data["margins"][k]
        if (
            set(values) != fields.keys()
            or set(margin) != fields.keys()
            or not all(
                values[f] in vocab and math.isfinite(margin[f]) and margin[f] >= 0
                for f, vocab in fields.items()
            )
        ):
            raise ValueError("Invalid answer or letter margin")
    return data


def infer(stage, job, predict, run, packages):
    from .attributes import CORE, DETAIL

    if not re.fullmatch(f"blind-{stage}-[0-9]{{2}}", job):
        raise ValueError("Use blind-<stage>-NN")
    target = DEST / (stage + ".json")
    if target.exists():
        raise ValueError("Do not overwrite completed blind evaluation")
    group = partition(stage, lock())
    fields = CORE | DETAIL
    if stage == "colour":
        fields = {"base": CORE["base"]}
    else:
        fields.pop("base")
    batch = []
    for row in group.itertuples():
        raw = (THUMBS / (row.sha1 + ".img")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != row.thumb_sha256:
            raise ValueError("Photo changed")
        batch.append((row.sha1, raw))
    if not batch:
        raise ValueError("No eligible inputs")
    result = run(
        job,
        "vision",
        predict,
        dict(
            items=batch,
            model=MODEL,
            schema=fields,
            visual=True,
            allow_colour=list(group.sha1) if stage == "colour" else [],
            report_margin=True,
        ),
        packages=packages,
        gpu="L40S",
        timeout={"pilot": 410, "body": 850, "colour": 500}[stage],
        pilot=stage == "pilot",
    )
    result["job"] = job
    result["sample_sha256"] = sha(FREEZE)
    write(target, result)
    print(stage, len(result["items"]), result["seconds"])


if __name__ == "__main__":
    packets()
