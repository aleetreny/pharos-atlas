"""Check the supplements in web/data/extra against the published chart.

Standard library only. Exits with status 1 and a list of problems on failure.
Usage: python web/tools/check_enrichment.py
"""

import json
import re
import sys
from datetime import date
from pathlib import Path

WEB = Path(__file__).resolve().parents[1]
EXTRA = WEB / "data/extra"
LIMIT = 5 * 1024 * 1024
RAYS, BINS = 240, 92
B64 = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_"
CARD_KEYS = {"fog", "sea", "edge", "tell", "dates", "relief"}
# The reference table of lens orders (U.S. Lighthouse Society): focal and height in mm.
LENSES = {
    "hyper": (1330, 3759.2),
    "meso": (1125, 3200.4),
    "1": (920, 2590.0),
    "2": (700, 2069.1),
    "3": (500, 1576.1),
    "3.5": (375, 1089.7),
    "4": (250, 722.1),
    "5": (187.5, 541.0),
    "6": (150, 433.1),
}
ORDERS = {
    "hyper": r"hyper.?radi",
    "meso": r"meso.?radi",
    "3.5": r"third and one.half|third-and-a-half|3\.5|three and a half",
    "1": r"\bfirst order\b|\border 1\b",
    "2": r"\bsecond order\b|\border 2\b",
    "3": r"\bthird order\b|\border 3\b",
    "4": r"\bfourth order\b|\border 4\b",
    "5": r"\bfifth order\b|\border 5\b",
    "6": r"\bsixth order\b|\border 6\b",
}
problems = []


def fail(message):
    problems.append(message)


def check(condition, message):
    if not condition:
        fail(message)
    return condition


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def https(url):
    return (
        isinstance(url, str) and re.match(r"^https://[^\s/@]+(/\S*)?$", url) is not None
    )


def main():
    lights = {l["i"]: l for l in load(WEB / "data/lights.json")["lights"]}
    details = {}
    for j in range(128):
        details.update(load(WEB / f"data/details/{j}.json"))
    meta = load(EXTRA / "extra.json")
    credits = meta["dates"]["credits"]

    sizes = {}
    for path in sorted(EXTRA.rglob("*.json")):
        sizes[str(path.relative_to(EXTRA))] = path.stat().st_size
        check(path.stat().st_size < LIMIT, f"{path} is over 5 MB")
    # The relief grids are run-length codes, not words, so they are left out of the text search.
    for name, text in (
        (p, p.read_text(encoding="utf-8"))
        for p in EXTRA.rglob("*.json")
        if p.parent.name != "relief"
    ):
        check(
            not re.search(r"km2|km²|P571|\bwreck", text, re.IGNORECASE),
            f"{name} mentions square kilometres, P571 or wrecks",
        )

    # ---- cards ------------------------------------------------------------------
    cards, tally = {}, {k: 0 for k in CARD_KEYS}
    for path in sorted((EXTRA / "cards").glob("*.json")):
        j = int(path.stem)
        for sid, card in load(path).items():
            if not check(sid in lights, f"card for unknown station {sid}"):
                continue
            check(
                lights[sid]["j"] == j,
                f"{sid} in card shard {j}, expected {lights[sid]['j']}",
            )
            check(set(card) <= CARD_KEYS and card, f"{sid} card keys {sorted(card)}")
            cards[sid] = card
            for k in card:
                tally[k] += 1
    check(len(cards) == meta["counts"]["cards"], "card count differs from extra.json")
    for k in CARD_KEYS - {"dates"}:
        key = {
            "tell": "tell",
            "fog": "fog",
            "sea": "sea",
            "edge": "edge",
            "relief": "relief",
        }[k]
        check(
            tally[k] == meta["counts"][key],
            f"{k}: {tally[k]} cards, extra.json says {meta['counts'][key]}",
        )
    check(tally["dates"] == meta["counts"]["dates"], "dates count differs")

    reliefs = {}
    for path in sorted((EXTRA / "relief").glob("*.json")):
        j = int(path.stem)
        for sid, text in load(path).items():
            check(
                lights.get(sid, {}).get("j") == j, f"relief grid {sid} in wrong shard"
            )
            reliefs[sid] = text

    date_rows = 0
    for sid, card in cards.items():
        if "fog" in card:
            f = card["fog"]
            check(
                0 <= f["nm"] <= 13.5 + 0.05,
                f"{sid} fog station {f['nm']} NM away, beyond 25 km",
            )
            check(
                f["y"] == [2015, 2024] and 1 <= f["n"] <= 10,
                f"{sid} fog years {f['y']} {f['n']}",
            )
            check(0 < f["f"] <= f["d"], f"{sid} fog days {f['f']} of {f['d']}")
            check(
                len(f["m"]) == 12 and all(0 <= v <= 1000 for v in f["m"]),
                f"{sid} fog months",
            )
            check(isinstance(f.get("w"), str) and f["w"], f"{sid} fog station code")
        if "sea" in card:
            s = card["sea"]
            q = s["q"]
            check(
                len(q) == 4 and q == sorted(q) and q[0] >= 0,
                f"{sid} wave quantiles {q}",
            )
            check(
                0 <= s["nm"] <= 30 and s["n"] > 0 and 0 <= s["r"] <= 100,
                f"{sid} wave cell {s}",
            )
        if "edge" in card:
            e = card["edge"]
            seen = [v for v in e["d"] if v is not None]
            check(
                len(e["d"]) == 9 and len(seen) >= 7 and all(v >= 0 for v in seen),
                f"{sid} edge series {e['d']}",
            )
            check(
                sum(v is not None for v in e["d"][:3]) >= 2
                and sum(v is not None for v in e["d"][6:]) >= 2,
                f"{sid} edge periods",
            )
            check(e["f"] >= 30, f"{sid} edge margin {e['f']}")
            check(
                e.get("a") in (None, 1) and e.get("c") in (None, 1), f"{sid} edge flags"
            )
            if e.get("a"):
                check(
                    e["s"] < -e["f"] and e["v"] < 0,
                    f"{sid} approach flag without an approach beyond the margin",
                )
        if "tell" in card:
            t = card["tell"]
            check(
                t["p"] >= t["n"] >= len(t["s"]) >= 0 and len(t["s"]) <= 8,
                f"{sid} rhythm neighbours {t}",
            )
            nearby = t["v"]
            check(len({other for other, _ in nearby}) == len(nearby) == min(3, t["p"])
                  and nearby == sorted(nearby, key=lambda pair: pair[1]), f"{sid} rhythm strip")
            for other, miles in t["s"] + nearby:
                check(
                    other in lights and lights[other].get("a", {}).get("s") and other != sid and 0 <= miles <= 13.5 + 0.05,
                    f"{sid} neighbour {other} {miles}",
                )
        if "dates" in card:
            for item in card["dates"]:
                date_rows += 1
                check(
                    isinstance(item.get("t"), str) and item["t"],
                    f"{sid} date without a label",
                )
                check(
                    not re.search(r"first lit|first light", item["t"], re.IGNORECASE),
                    f"{sid} date called a first lighting: {item['t']}",
                )
                check(https(item.get("u")), f"{sid} date source {item.get('u')}")
                check(item.get("c") in credits, f"{sid} date credit {item.get('c')}")
                if "y" in item:
                    check(
                        isinstance(item["y"], int)
                        and 1000 <= item["y"] <= date.today().year,
                        f"{sid} year {item['y']}",
                    )
                if "d" in item:
                    try:
                        day = date.fromisoformat(item["d"])
                        check(
                            day.year == item.get("y"),
                            f"{sid} day {item['d']} and year {item.get('y')} disagree",
                        )
                    except ValueError:
                        fail(f"{sid} bad day {item['d']}")
                for url in (item.get("x") or {}).get("more", []):
                    check(https(url), f"{sid} extra source {url}")
        if "relief" in card:
            r = card["relief"]
            levels, shares = r["l"], r["s"]
            check(
                levels == sorted(levels) and len(set(levels)) == len(levels) and levels,
                f"{sid} relief levels",
            )
            check(
                len(shares) == len(levels)
                and shares == sorted(shares)
                and all(0 <= v <= 1000 for v in shares),
                f"{sid} relief shares",
            )
            check(
                r["f"] is None or 1 <= r["f"] <= len(levels),
                f"{sid} relief focal index",
            )  # 1-based
            check(len(levels) < 15, f"{sid} has too many levels for the grid code")
            check(
                not lights[sid].get("v"), f"{sid} has a relief disc and a lit-water map"
            )
            text = reliefs.get(sid)
            if check(text is not None, f"{sid} relief grid missing"):
                cells, ok = 0, True
                for i in range(0, len(text), 2):
                    v, run = B64.find(text[i]), B64.find(text[i + 1])
                    ok &= (v in range(len(levels) + 1) or v == 15) and 1 <= run <= 63
                    cells += run
                check(
                    ok and cells == RAYS * BINS,
                    f"{sid} relief grid decodes badly ({cells} cells)",
                )
    check(date_rows == meta["counts"]["date_rows"], "date rows differ from extra.json")
    check(
        set(reliefs) == {s for s, c in cards.items() if "relief" in c},
        "relief grids and cards disagree",
    )

    # ---- towers -------------------------------------------------------------------
    towers = load(EXTRA / "towers.json")
    rows = towers["rows"]
    expected = {
        sid: (d.get("tower") or {}).get("m") or (d.get("outline") or {}).get("m")
        for sid, d in details.items()
    }
    expected = {k: v for k, v in expected.items() if v}
    check(
        len(rows) == len(expected) == meta["counts"]["towers"],
        f"{len(rows)} towers, {len(expected)} heights in the details",
    )
    heights = [r[1] for r in rows]
    check(heights == sorted(heights, reverse=True), "towers are not tallest first")
    classes = {}
    for r in rows:
        sid, m, kind = r[0], r[1], r[2]
        check(
            sid in expected and abs(expected[sid] - m) < 0.006,
            f"tower {sid} height {m} vs {expected.get(sid)}",
        )
        check(kind in ("o", "s", "h"), f"tower {sid} kind {kind}")
        if kind == "o":
            check(
                sid in towers["outlines"] and len(towers["outlines"][sid]) % 2 == 0,
                f"tower {sid} outline",
            )
            credit = towers.get("credits", {}).get(sid)
            check(
                credit and https(credit[2]),
                f"tower {sid} outline without a Commons credit",
            )
        cls = r[5] if len(r) > 5 else "t"
        classes[cls] = classes.get(cls, 0) + 1
        check(cls in ("t", "b", "r", "e", "x"), f"tower {sid} class {cls}")
        if cls in ("e", "x"):
            check(sid.startswith("wd:"), f"tower {sid} end date without Wikidata")
    check(
        classes == towers["classes"] == meta["counts"]["tower_classes"],
        f"tower classes {classes}",
    )
    for name in ("wd:Q43244",):
        row = next((r for r in rows if r[0] == name), None)
        check(
            row is not None and len(row) > 5 and row[5] == "e",
            "Alexandria should be a historical estimate",
        )
    for name in ("wd:Q1899371", "wd:Q81057033", "wd:Q105226367"):
        row = next((r for r in rows if r[0] == name), None)
        check(
            row is not None and len(row) > 5 and row[5] == "b",
            f"{name} should be a light on a building or other structure",
        )

    # ---- lenses ---------------------------------------------------------------------
    lenses = load(EXTRA / "lenses.json")
    check(
        [o["o"] for o in lenses["orders"]] == list(LENSES), "lens orders out of order"
    )
    for o in lenses["orders"]:
        focal, height = LENSES[o["o"]]
        check(
            o["f"] == focal and abs(o["h"] - height) < 0.06,
            f"lens {o['o']} size {o['f']} {o['h']}",
        )
        check(https(o.get("u")), f"lens {o['o']} source")
        for sid in o["ids"]:
            labels = details.get(sid, {}).get("lens", [])
            check(
                sid in lights
                and any(re.search(ORDERS[o["o"]], v, re.IGNORECASE) for v in labels),
                f"lens {o['o']} lists {sid} without that order",
            )
    for sid, year, order in lenses["conversions"]:
        check(
            sid in lights
            and 1820 <= year <= 1950
            and (order is None or order in LENSES),
            f"lens fitted {sid} {year} {order}",
        )

    if problems:
        print(f"{len(problems)} problems")
        for p in problems[:80]:
            print(" -", p)
        sys.exit(1)
    biggest = max(sizes.items(), key=lambda kv: kv[1])
    print(
        f"cards {len(cards)} · "
        + " · ".join(f"{k} {tally[k]}" for k in sorted(CARD_KEYS))
    )
    print(
        f"date rows {date_rows} · relief grids {len(reliefs)} · towers {len(rows)} {classes} · lens orders {len(lenses['orders'])}"
    )
    print(
        f"files {len(sizes)} · bytes {sum(sizes.values())} · largest {biggest[0]} {biggest[1]}"
    )
    print("OK")


if __name__ == "__main__":
    main()
