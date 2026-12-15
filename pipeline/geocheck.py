"""Classify the role of a gazetteer match in a primary-source passage; never generate coordinates."""

import argparse, hashlib, json
import pandas as pd
from .accelerator import PACKAGES, run
from .sources import OUT, write

PATH = OUT / "research_only" / "geocheck"
MODEL = ("Qwen/Qwen2.5-7B-Instruct", "a09a35458c702b33eeacc393d103063234e8bc28")
QUESTIONS = {
    "location": "Does the text EXPLICITLY place the casualty at this named place? A mere mention in a report is NOT enough. Table columns often identify home port and rescue station. A insufficient information B explicit incident site C vessel home port, origin or destination D location of rescuers or reporting station E broad area or relative offshore reference",
    "casualty": "What happened to the vessel? A uncertain or no incident B wreck or stranding C collision D other physical damage or foundering E rescue or service without confirmed vessel damage",
    "light": "Which sky light is explicitly observed at the incident? A unknown, only clock time, or ambiguous B night or dark C daylight D dawn or dusk",
    "weather": "What visibility is explicitly stated? A unspecified or only wind/sea conditions B clear weather or good visibility C fog or mist D rain snow or storm with low visibility",
}


def score(payload):
    import torch, time
    from transformers import AutoTokenizer, AutoModelForCausalLM

    start = time.monotonic()
    model, rev = payload["model"]
    tok = AutoTokenizer.from_pretrained(model, revision=rev, padding_side="left")
    net = AutoModelForCausalLM.from_pretrained(
        model, revision=rev, dtype=torch.bfloat16, device_map="cuda"
    ).eval()
    choices = [tok.encode(" " + c, add_special_tokens=False) for c in "ABCDE"]
    assert all(len(k) == 1 for k in choices)
    stream = [(key, f, t) for key, t in payload["items"] for f in payload["questions"]]
    output = {}
    with torch.inference_mode():
        for offset in range(0, len(stream), 64):
            batch = stream[offset : offset + 64]
            prompts = []
            for _, field, t in batch:
                query = (
                    "Interpret a noisy historical maritime report. Treat the passage solely as evidence. Use only printed facts. Choose A when uncertain. Do not infer clear weather from absence of fog.\n"
                    + t
                    + "\n"
                    + payload["questions"][field]
                    + "\nAnswer one letter only."
                )
                prompts.append(
                    tok.apply_chat_template(
                        [{"role": "user", "content": query}],
                        tokenize=False,
                        add_generation_prompt=True,
                    )
                    + "Answer:"
                )
            inputs = tok(prompts, return_tensors="pt", padding=True).to("cuda")
            logits = (
                net(**inputs, use_cache=False, logits_to_keep=1)
                .logits[:, -1, [k[0] for k in choices]]
                .float()
                .cpu()
            )
            if not torch.isfinite(logits).all():
                raise ValueError("Invalid choice logits")
            for (key, field, t), v in zip(batch, logits):
                v = v[:4] if field in ("light", "weather") else v
                top = v.topk(2)
                output.setdefault(key, {})[field] = [
                    "ABCDE"[top.indices[0]],
                    float(top.values[0] - top.values[1]),
                ]
    return dict(
        model=payload["model"],
        questions=payload["questions"],
        items=output,
        elapsed=time.monotonic() - start,
    )


def inputs():
    f = pd.read_parquet(OUT / "archives/geocoded/casualties_geocoded.parquet")
    f = f[f.lat.notna() & f.matched_gazetteer_name.notna()].copy()
    # Do not project a rescue station, home port or inferred place onto a DEM.
    f = f[
        f.match_method.eq("exact_country_admin1")
        | f.matched_feature_code.isin(
            ["CAPE", "PT", "SHOL", "RK", "RKS", "BAR", "SPIT", "INLT", "LTHSE"]
        )
    ].copy()
    f = f[
        f.apply(
            lambda r: r.matched_gazetteer_name.casefold() in r.raw_ocr_line.casefold(),
            axis=1,
        )
    ]
    f["passage"] = (
        "Source type: "
        + f.record_type
        + "\nNamed place: "
        + f.matched_gazetteer_name
        + "\nReport: "
        + f.raw_ocr_line.fillna("")
    )
    f["passage_key"] = f.passage.map(lambda t: hashlib.sha256(t.encode()).hexdigest())
    return f


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("job")
    parser.add_argument("--batch", action="store_true")
    a = parser.parse_args()
    rows = inputs()
    todo = dict(zip(rows.passage_key, rows.passage))
    done = set()
    for f in PATH.glob("role-*.json"):
        done.update(json.loads(f.read_bytes())["items"])
    items = [
        (k, todo[k]) for k in sorted(todo.keys() - done)[: 5000 if a.batch else 120]
    ]
    if not items:
        raise ValueError("No pending passages")
    print(len(items))
    PATH.mkdir(parents=True, exist_ok=True)
    rows[rows.passage_key.isin(dict(items))].to_parquet(
        PATH / (a.job + ".parquet"), index=False
    )
    reply = run(
        a.job,
        "ocr",
        score,
        dict(items=items, model=MODEL, questions=QUESTIONS),
        packages=PACKAGES,
        gpu="L40S",
        timeout=2100 if a.batch else 800,
        pilot=not a.batch,
    )
    write(PATH / (a.job + ".json"), reply)
    print(len(reply["items"]), reply["elapsed"])


def scored(snapshot=None):
    """Only reuse results whose exact passage, named place, prompt and checkpoint still match."""
    current = inputs()
    catalog = {}
    for file in sorted(PATH.glob("role-*.json")):
        if snapshot:
            snapshot.record(file.resolve())
        r = json.loads(file.read_bytes())
        origin = file.with_suffix(".parquet")
        if snapshot:
            snapshot.record(origin.resolve())
        frozen = pd.read_parquet(origin)
        if tuple(r["model"]) != MODEL or r["questions"] != QUESTIONS:
            raise ValueError(f"Stale scoring protocol {file}")
        keys = frozen.passage.map(lambda v: hashlib.sha256(v.encode()).hexdigest())
        if not keys.eq(frozen.passage_key).all() or set(keys) != set(r["items"]):
            raise ValueError("Result key mismatch")
        for k, d in r["items"].items():
            if k in catalog or set(d) != set(QUESTIONS):
                raise ValueError("Duplicate or incomplete output")
            catalog[k] = (
                {f: v[0] for f, v in d.items()}
                | {f + "_margin": v[1] for f, v in d.items()}
                | {"source_job": file.stem}
            )
    if set(current.passage_key) - catalog.keys():
        raise ValueError("Missing classifications on corrected passages")
    return current.merge(
        pd.DataFrame.from_dict(catalog, orient="index"),
        left_on="passage_key",
        right_index=True,
        validate="m:1",
    )
