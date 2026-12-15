"""Reconcile every OCR call against the original PDF, page, raster and model revision."""

import json, hashlib, re, subprocess
from functools import lru_cache
from pathlib import Path
import pandas as pd
from .sources import sha, write, RAW
from .ocr import ROOT, MODEL


@lru_cache(None)
def inspect(path):
    text = subprocess.check_output(["pdfinfo", str(path)], text=True)
    return sha(path), int(
        next(
            line.split(":")[1]
            for line in text.splitlines()
            if line.startswith("Pages:")
        )
    )


def verify(folder, k, entry):
    path = Path(entry["pdf"])
    digest, n = inspect(path)
    if digest != entry["pdf_sha256"] or not 1 <= entry["page"] <= n:
        raise ValueError(f"Changed PDF or pagination: {path}")
    png = k + ".png"
    for p in [
        folder / "original" / png,
        ROOT / "input" / png,
        RAW / "archives/pages_pilot_100" / png,
    ]:
        if p.is_file() and sha(p) == entry["raster_sha256"]:
            return p
    if not k.startswith("p"):
        raise ValueError("Inconsistent source: " + k)
    # Recover frozen page render if the independently sampled archive panel changed.
    d = folder / "original"
    d.mkdir(exist_ok=True)
    p = d / png
    if p.exists():
        raise ValueError("Unexpected stored raster")
    page = str(entry["page"])
    subprocess.run(
        [
            "pdftoppm",
            "-f",
            page,
            "-l",
            page,
            "-r",
            "200",
            "-singlefile",
            "-png",
            str(path),
            str(d / k),
        ],
        check=True,
    )
    if sha(p) != entry["raster_sha256"]:
        raise ValueError("Cannot reproduce " + k)
    return p


def aggregate():
    rows = []
    receipt = {}
    for request in sorted(ROOT.glob("*/request.json")):
        folder = request.parent
        job = folder.name
        d = json.loads(request.read_bytes())
        if tuple(d["model"]) != MODEL:
            raise ValueError(job)
        expected = d["inputs"]
        observed = {p.stem for p in folder.glob("*.json") if p != request}
        if not observed <= expected.keys():
            raise ValueError("Unrequested page")
        receipt[job] = dict(
            inputs=len(expected), transcribed=len(observed), request_sha256=sha(request)
        )
        for key in sorted(observed):
            row = expected[key]
            img = verify(folder, key, row)
            file = folder / (key + ".json")
            obs = json.loads(file.read_bytes())
            text = obs["text"]
            if obs.get("ended") is True:
                status = "eos"
            elif obs.get("ended") is False:
                status = "token_limit"
            elif obs["tokens_batch"] < d["max_tokens"]:
                status = "batch_below_limit"
            else:
                status = "possible_truncation"
            rows.append(
                dict(
                    job=job,
                    key=key,
                    volume=Path(row["pdf"]).stem,
                    page=row["page"],
                    pdf_sha256=row["pdf_sha256"],
                    raster=str(img),
                    raster_sha256=row["raster_sha256"],
                    result_sha256=sha(file),
                    prompt_sha256=hashlib.sha256(row["prompt"].encode()).hexdigest(),
                    chars=len(text),
                    stop_reason=status,
                    text=text,
                )
            )
    frame = pd.DataFrame(rows)
    from .iberia import BASE, REVERSE, exhibits

    frame["reviewed_blank"] = (frame.volume == BASE) & frame.page.isin(REVERSE)
    frame["locator_eligible"] = (
        frame.job.str.startswith("iberia-")
        & frame.stop_reason.eq("eos")
        & ~frame.reviewed_blank
        & frame.text.str.len().gt(0)
    )
    if (ROOT / "iberia_sources.json").exists():
        exhibits()
    frame.to_parquet(ROOT / "transcripts.parquet", index=False, compression="zstd")
    ib = frame[frame.job.str.startswith("iberia-")]
    if ib.duplicated(["volume", "page"]).any():
        raise ValueError("Repeated plan scan")
    # Page locator. Do not treat a plan as evidence that a light was commissioned.
    hits = []
    for v in ib[ib.locator_eligible].itertuples():
        for m in re.finditer(
            r"\b(?:[Ff]resnel|[Ll]enticular(?:es)?|[Cc]at[aá]di[oó]ptric[ao]s?|[Gg]irat[oó]ri[ao]s?|[Dd]estellos?|[Ee]ncendid[oa]s?|[Pp]royectad[oa]s?|[Ff]aros?)\b",
            v.text,
        ):
            hits.append(
                dict(
                    volume=v.volume,
                    page=v.page,
                    start=m.start(),
                    term=m[0].casefold(),
                    source_result=v.result_sha256,
                )
            )
    pd.DataFrame(hits).to_parquet(ROOT / "spanish_locator.parquet", index=False)
    info = dict(
        model=MODEL,
        jobs=receipt,
        renders=len(frame),
        unique_pages=len(frame.drop_duplicates(["pdf_sha256", "page"])),
        sources=frame.pdf_sha256.nunique(),
        iberia_pages=len(ib),
        locator_hits=len(hits),
        reviewed_blank=int(ib.reviewed_blank.sum()),
        locator_eligible=int(ib.locator_eligible.sum()),
        stops=frame.stop_reason.value_counts().to_dict(),
        survey=frame[frame.job.eq("survey-01")].stop_reason.value_counts().to_dict(),
    )
    write(ROOT / "report.json", info)
    print({k: v for k, v in info.items() if k not in ("jobs", "model")})


if __name__ == "__main__":
    aggregate()
