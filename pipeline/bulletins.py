"""Collect NGA API and native publication responses without replacing historical snapshots."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json, subprocess
from .sources import RAW, fetch, write, sha

BASE = "https://msi.nga.mil/api/"


def probe(target):
    key, url = target
    evidence = dict(key=key, url=url, utc=datetime.now(timezone.utc).isoformat())
    try:
        p = fetch(
            "nga/bulletins/" + key,
            url,
            "NGA",
            field="ngalol" if key.endswith(".json") else None,
            attempts=1,
            timeout=140,
        )
        if p.suffix == ".pdf":
            with p.open("rb") as f:
                if f.read(5) != b"%PDF-":
                    raise ValueError("Not PDF")
            result = subprocess.check_output(["pdfinfo", str(p)], text=True)
            evidence["pages"] = int(
                next(
                    r.split(":")[1]
                    for r in result.splitlines()
                    if r.startswith("Pages:")
                )
            )
        else:
            evidence["rows"] = len(json.loads(p.read_bytes())["ngalol"])
        evidence.update(bytes=p.stat().st_size, sha256=sha(p))
    except Exception as exc:
        evidence.update(error=str(exc)[:220])
    return evidence


if __name__ == "__main__":
    targets = [("lights.json", BASE + "publications/ngalol?output=json")]
    for v in range(110, 117):
        for label, key in [
            ("updated", f"UpdatedPub{v}bk.pdf"),
            ("book", f"NIMA_LOL%2FPub{v}%2FPub{v}bk.pdf"),
        ]:
            targets.append(
                (
                    f"{label}-{v}.pdf",
                    BASE
                    + "publications/download?key=16694312%2FSFH00000%2F"
                    + key
                    + "&type="
                    + ("view" if label == "updated" else "download"),
                )
            )
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(probe, targets))
    write(RAW / "nga/bulletins/evidence.json", results)
    print([(row["key"], row.get("pages", row.get("error", "OK"))) for row in results])
