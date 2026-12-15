"""Rank existing OCR spans, with an explicit abstention, instead of generating quotations."""

import argparse
import json
import re
from pathlib import Path

from .accelerator import PACKAGES, run
from .inquiries.extract_utils import extract_clock_mentions
from .judgments import ROOT, MODEL, PILOT, FIELDS, texts, digest
from .sources import sha, write

PROMPT = """Read the historical maritime inquiry. Find the FIRST serious casualty suffered by the subject vessel on the voyage. Each option below shows a short passage from that account, with a proposed answer inside [[...]]. Select the letter of the one bracketed answer best supported for that casualty. Ignore hearing dates, previous voyages, departure, earlier course changes, rescue, salvage, orders and hypotheticals. Answer A if the fact is missing, ambiguous or only relates to another part of the voyage. Never infer a time or the weather. Return exactly one uppercase letter."""
QUESTIONS = {
    "impact": "Which bracketed event describes the loss itself (grounding, collision, sinking, abandonment, fire or explosion)?",
    "clock": "Which clock reading gives the moment the casualty actually happened? Exclude earlier changes of course and the last time the captain was on deck. For a passage from X to Y ending at impact choose Y.",
    "place": "Which geographic name or relative position identifies the site of the casualty? Exclude origin, destination and names of other vessels.",
    "light": "Which term explicitly describes natural daylight or darkness at the casualty? No inference from time, moon or artificial lights.",
    "weather": "Which term gives visibility at the time of the casualty itself? Ignore fog horns, signals and 'clear of' an obstacle.",
}
PATTERNS = {
    "impact": r"(?i)\b(?:struck|stranded|ran (?:aground|ashore|into)|grounded|took the ground|went (?:aground|ashore|down)|capsized|collided|collision|sank|abandoned|foundered|caught fire|exploded|explosion|was lost|wrecked|bumped)\b",
    "weather": r"(?i)\b(?:fog(?:gy)?|mist(?:y)?|haz[ey]|thick|clear|good visibility)\b",
    "light": r"(?i)\b(?:night|nighttime|darkness|dark|daylight|daytime|day-break|daybreak|broad day)\b",
    "place": r"\b(?:(?:at|off|on|near|upon|outside|below|above|between|under|by|into|abreast of|from|of|towards) (?:the )?)?[A-Z][A-Za-z'’\-]{2,}(?: (?:of |the )?[A-Z][A-Za-z'’\-]{2,}){0,4}\b",
}
LANDMARK = re.compile(
    r"(?i)\b(?:reef|sands?|shoals?|banks?|bar|head|island|rock[s]?|lighthouse|lightship|coast|harbour|cape|bay|point|pier|sound|port|river|strait|channel|firth)\b"
)
STOP = {
    "The",
    "Court",
    "She",
    "Her",
    "But",
    "They",
    "This",
    "That",
    "When",
    "After",
    "About",
    "Master",
    "During",
    "There",
    "Before",
    "Upon",
    "From",
    "Captain",
    "His",
    "And",
    "For",
    "West",
    "East",
    "South",
    "North",
    "Then",
    "Where",
    "Not",
    "Had",
    "Having",
    "Both",
    "Which",
    "With",
    "Under",
    "One",
    "Two",
    "All",
    "Their",
    "Off",
    "For",
    "What",
    "Would",
    "Whether",
    "That",
    "With",
    "How",
    "Who",
    "Why",
    "Very",
    "Whilst",
    "Whereas",
    "This Court",
    "The Court",
    "The Master",
    "The Captain",
    "Board of Trade",
    "England",
    "London",
}


def candidates(body):
    spans = {
        field: [m.span() for m in re.finditer(pat, body)]
        for field, pat in PATTERNS.items()
    }
    spans["clock"] = [(m["start"], m["end"]) for m in extract_clock_mentions(body)]
    events = [a for a, b in spans["impact"]]
    for field in FIELDS:

        def relevance(pair):
            start, end = pair
            d = min((abs(start - a) for a in events), default=start)
            return d - (
                180 if field == "place" and LANDMARK.search(body[start:end]) else 0
            ), start

        pos = [
            p for p in spans[field] if field != "place" or body[slice(*p)] not in STOP
        ]
        spans[field] = sorted(sorted(pos, key=relevance)[:23])
    return spans


def options(body, spans):
    lines = ["A) Unknown, none of the following."]
    for i, (a, b) in enumerate(spans):
        context = (
            body[max(a - 110, 0) : a] + "[[" + body[a:b] + "]]" + body[b : b + 100]
        )
        lines.append(chr(66 + i) + ") " + context)
    return "\n".join(lines)


def packets(cases):
    packets = []
    for k, t in cases.items():
        choices = candidates(t)
        for field in FIELDS:
            if choices[field]:
                content = (
                    "Account:\n"
                    + t
                    + "\nQuestion:\n"
                    + QUESTIONS[field]
                    + "\n"
                    + options(t, choices[field])
                    + "\nAnswer with one letter."
                )
                packets.append((k, field, content, 1 + len(choices[field])))
    return sorted(packets, key=lambda r: len(r[2]))


def predict(payload):
    import time
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    t = time.monotonic()
    model, rev = payload["model"]
    tok = AutoTokenizer.from_pretrained(model, revision=rev, padding_side="left")
    net = AutoModelForCausalLM.from_pretrained(
        model, revision=rev, dtype=torch.bfloat16, device_map="cuda"
    ).eval()
    token = [
        tok.encode(" " + c, add_special_tokens=False)
        for c in "ABCDEFGHIJKLMNOPQRSTUVWX"
    ]
    if not all(len(k) == 1 for k in token):
        raise ValueError("Ambiguous letter token")
    ids = [v[0] for v in token]
    answers = {}
    items = payload["items"]
    idx = 0
    with torch.inference_mode():
        while idx < len(items):
            batch = items[idx : idx + (6 if len(items[idx][2]) < 12000 else 2)]
            chat = [
                tok.apply_chat_template(
                    [
                        {"role": "system", "content": payload["prompt"]},
                        {"role": "user", "content": q},
                    ],
                    tokenize=False,
                    add_generation_prompt=True,
                )
                + "Answer:"
                for k, f, q, n in batch
            ]
            inp = tok(chat, padding=True, return_tensors="pt").to("cuda")
            if inp.input_ids.shape[-1] > 15500:
                raise ValueError("Unanticipated context")
            logits = (
                net(**inp, logits_to_keep=1, use_cache=False)
                .logits[:, -1, ids]
                .float()
                .cpu()
            )
            if not torch.isfinite(logits).all():
                raise ValueError("Nonfinite score")
            for (k, f, q, n), row in zip(batch, logits):
                answers.setdefault(k, {})[f] = row[:n].tolist()
            idx += len(batch)
            if idx % 48 == 0:
                print(idx, len(items), round(time.monotonic() - t), flush=True)
    return dict(
        items=answers, device=torch.cuda.get_device_name(), seconds=time.monotonic() - t
    )


def signature():
    return {
        str(p): sha(p)
        for p in map(
            Path,
            [
                "pipeline/evidence.py",
                "pipeline/inquiries/extract_utils.py",
                "pipeline/judgments.py",
                "pipeline/inquiries/parse.py",
            ],
        )
    }


def launch(name, pilot):
    target = ROOT / (name + ".json")
    if not re.fullmatch(r"ranking-\d\d", name) or target.exists():
        raise ValueError("Use an unused ranking id")
    if not pilot:
        proof = json.loads((ROOT / "ranking-01.json").read_bytes())
        if not proof["pilot"] or proof["code"] != signature():
            raise ValueError("Repeat pilot before changing prompt")
    all_text = texts()
    cases = {
        k: t for k, t in all_text.items() if (int(k.split("#")[1]) in PILOT) == pilot
    }
    items = packets(cases)
    response = run(
        name,
        "ocr",
        predict,
        dict(items=items, prompt=PROMPT, model=MODEL),
        packages=PACKAGES,
        gpu="L40S",
        timeout=770 if pilot else 2100,
        pilot=pilot,
    )
    response.update(
        pilot=pilot,
        code=signature(),
        model=MODEL,
        prompt=PROMPT,
        inputs={k: digest(t) for k, t in cases.items()},
    )
    write(target, response)
    for k, f, _, n in items:
        if len(response["items"][k][f]) != n:
            raise ValueError("Incomplete predictions")
    print("Cases, questions, seconds", len(cases), len(items), response["seconds"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("name")
    p.add_argument("--batch", action="store_true")
    args = p.parse_args()
    launch(args.name, not args.batch)
