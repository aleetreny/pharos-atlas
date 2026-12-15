"""Verify every chart cell, station, light cycle, image credit and reach pack offline."""

import json
import math
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from daymarks import banding, reviews

DATA = Path(__file__).resolve().parents[1] / "data"


def read(file):
    return json.loads((DATA / file).read_text())


def coast(path):
    raw = (DATA / path).read_bytes()
    current = 0

    def number():
        nonlocal current
        n = 0
        for shift in range(0, 35, 7):
            b = raw[current]
            current += 1
            n |= (b & 127) << shift
            if b < 128:
                return (n >> 1) ^ -(n & 1)
        raise ValueError(f"{path} corrupt varint at {current}")

    scale, count = number(), number()
    assert scale > 0 and count > 0
    assert count == 1 or path.startswith("coast-")
    for _ in range(count):
        w, s, e, n = [number() / 1000 for _ in range(4)]
        assert -180 <= w < e <= 180 and -90 < s < n < 90
        if count == 1:
            assert path == f"coast/{round(w / 10) + 18}-{round(s / 10) + 9}.bin"
        for minimum in (3, 2):
            length = number()
            assert length >= 0
            for _ in range(length):
                points = number()
                assert points >= minimum
                x = y = 0
                for _ in range(points):
                    x += number()
                    y += number()
                    assert (
                        w - 0.002 <= x / scale <= e + 0.002
                        and s - 0.002 <= y / scale <= n + 0.002
                    ), path
    assert current == len(raw), path
    return count


def packs(directory, number):
    files = list((DATA / directory).glob("*.json"))
    assert len(files) == number
    records = {}
    for file in files:
        for sid, item in read(file).items():
            assert sid not in records
            records[sid] = (int(file.stem), item)
    return records


def check_url(url):
    u = urlsplit(url)
    assert (
        u.scheme in ("https", "http")
        and u.hostname
        and not u.username
        and not u.password
    ), url


def verify_supplements(lights, details):
    """Validate the links between each lazy shard, the map, and both plates."""
    meta = read("extra/extra.json")
    totals = meta["counts"]
    ids = {l["i"] for l in lights}
    assert totals["stations"] == len(ids)
    cards = packs("extra/cards", 128)
    shared = {}
    for group in meta["tell"]["groups"]:
        members = set(group)
        assert len(members) == len(group) > 1
        for sid in members:
            assert sid not in shared and "tell" in cards[sid][1]
            shared[sid] = members
    grids = packs("extra/relief", 128)
    assert set(cards) <= ids and len(cards) == totals["cards"]
    assert set(grids) == {sid for sid, (_, c) in cards.items() if "relief" in c}
    counts = Counter()
    alphabet = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_"
    for sid, (key, card) in cards.items():
        assert key == details[sid][0]
        counts.update(card.keys())
        if "sea" in card:
            sea = card["sea"]
            assert len(sea["q"]) == 4 and sorted(sea["q"]) == sea["q"]
            assert 0 <= sea["r"] <= 100 and sea["n"] > 0
        if "fog" in card:
            fog = card["fog"]
            assert 0 < fog["f"] <= fog["d"] and len(fog["m"]) == 12
            assert all(0 <= v <= 1000 for v in fog["m"])
        if "tell" in card:
            t = card["tell"]
            assert t["w"] == len(shared.get(sid, {sid})) - 1
            assert t["n"] <= min(t["w"], t["p"]) and len(t["s"]) == min(8, t["n"])
            for other, gap in t["s"]:
                assert (
                    other != sid
                    and other in shared[sid]
                    and other in cards
                    and "tell" in cards[other][1]
                    and gap >= 0
                )
        if "edge" in card:
            series = card["edge"]["d"]
            assert len(series) == 9 and sum(v is not None for v in series) >= 7
        if "dates" in card:
            counts["date_rows"] += len(card["dates"])
        if "relief" in card:
            r = card["relief"]
            assert r["l"] == sorted(r["l"]) and r["s"] == sorted(r["s"])
            assert (
                len(r["s"]) == len(r["l"]) and 0 <= min(r["s"]) <= max(r["s"]) <= 1000
            )
            j, data = grids[sid]
            assert j == key and len(data) % 2 == 0 and data
            allowed = set(alphabet[: len(r["l"]) + 1] + alphabet[15])
            assert set(data[::2]) <= allowed
            assert sum(alphabet.index(n) for n in data[1::2]) == 240 * 92
    for field in ("sea", "fog", "edge", "relief", "tell", "dates", "date_rows"):
        assert counts[field] == totals[field], field
    heights = read("extra/towers.json")
    rows = heights["rows"]
    assert len(rows) == len({r[0] for r in rows}) == totals["towers"]
    assert [r[1] for r in rows] == sorted((r[1] for r in rows), reverse=True)
    assert len(heights["outlines"]) == totals["outlines"]
    assert heights["credits"].keys() == heights["outlines"].keys()
    assert heights["bands"] == {
        sid: bands["spans"]
        for sid, _, kind, *_ in rows
        if kind == "s"
        and (bands := details[sid][1].get("mark", {}).get("bands", {})).get("spans")
    }
    for sid, m, kind, *_ in rows:
        assert m == details[sid][1]["tower"]["m"], sid
        assert (kind == "o") == (sid in heights["outlines"]), sid
        if kind == "o":
            outline = details[sid][1]["outline"]
            assert heights["credits"][sid] == [
                outline[k] for k in ("by", "license", "page", "license_url")
            ], sid
    plate = read("extra/lenses.json")
    assigned = {sid for order in plate["orders"] for sid in order["ids"]}
    assert assigned <= ids and len(assigned) == totals["lens_stations"]
    for order in plate["orders"]:
        assert (
            order["f"] > 0
            and order["h"] > 0
            and len(order["ids"]) == len(set(order["ids"]))
        )
    assert len(plate["conversions"]) == totals["conversions"]
    assert all(sid in ids for sid, *_ in plate["conversions"])
    print("Extra sheets and plates", dict(counts))


def check():
    counts = read("counts.json")
    lights = read("lights.json")["lights"]
    assert len(lights) == len({l["i"] for l in lights}) == counts["stations"]
    assert len({l["c"] for l in lights if l["c"]}) == counts["countries"]
    details = packs("details", 128)
    verify_supplements(lights, details)
    reach = packs("reach", 256)
    credits = read("image-credits.json")
    by_page = {v["descriptionurl"]: key for key, v in credits.items()}
    observations = reviews()
    assert banding("White tower, red bands; 33.", "white") == {"colour": "red"}
    assert len(banding("White tower, three red bands.", "white")["spans"]) == 3
    assert len(banding("White tower, 3 black bands.", "white")["spans"]) == 3
    assert len(banding("Tower with 6 foot green band.", "white")["spans"]) == 1
    assert banding("White dayboard, red band.", "white") is None
    archived = {v["descriptionurl"] for v in credits.values()}
    images = set()
    used_photos = set()
    search_codes = set()
    directory_ids = set()
    directory_codes = set()
    sites = {
        "Wikimedia Commons": "https://commons.wikimedia.org/wiki/Category:",
        "Fyrwiki": "https://wiki.fyr.org/index.php?curid=",
        "DGLL": "https://www.dgll.nic.in/DGLL-light-house-location/",
        "KEGM": "https://www.kiyiemniyeti.gov.tr/yer-detay/",
    }
    total = Counter()
    for l in lights:
        sid = l["i"]
        index, d = details.pop(sid)
        mark = d.get("mark", {})
        if mark.get("pattern") == "horizontal bands":
            sha = by_page.get(d.get("photo", {}).get("page"))
            observation = observations.pop((sid, sha), None)
            expected = banding(
                d.get("list", {}).get("structure"), mark.get("base"), observation
            )
            assert mark.get("bands") == expected, sid
            if observation:
                assert d["photo"].get("kind") != "archive" and expected["photo"], sid
                assert expected["spans"] == observation, sid
        else:
            assert "bands" not in mark, sid
        assert index == l["j"] and d["country"] == l["c"] and d["name"] and l["n"], sid
        assert -90 < l["y"] < 90 and -180 <= l["x"] <= 180
        for field in ("tower", "photo", "outline", "reach", "lit", "fog"):
            total[field] += int(field in d)
        for field in ("lit", "heritage", "program"):
            if d.get(field, {}).get("url"):
                check_url(d[field]["url"])
        a = l.get("a", {})
        if a:
            assert set(a["k"]) <= set("WRGYBO"), sid
            if a.get("s"):
                assert all(a["s"]) and sum(map(abs, a["s"])) == a["p"] > 0, sid
                assert any(t > 0 for t in a["s"])
            else:
                assert a["t"] in ("constant", "timing_conflict", "insufficient")
            total["programmes"] += int(bool(a.get("s")) or a["t"] == "constant")
        fog = d.get("fog", {})
        if "s" in fog:
            assert (
                all(t > 0 for t in fog["s"])
                and sum(fog["s"]) == fog["p"]
                and len(fog["s"]) == 2 * fog["n"]
            ), sid
            total["fog_timed"] += 1
        if "tower" in d:
            assert 0 < d["tower"]["m"] < 200
        if "outline" in d:
            o = d["outline"]
            assert (
                o["m"] == d["tower"]["m"]
                and len(o["xy"]) >= 6
                and len(o["xy"]) % 2 == 0
            ), sid
        total["gallery"] += int("gallery" in d)
        total["with_image"] += int("photo" in d or "oll" in d)
        total["with_photograph"] += int(
            "oll" in d or ("photo" in d and d["photo"].get("kind") != "archive")
        )
        if "oll" in d:
            ref = d["oll"]
            assert set(ref) in ({"code", "id", "file"}, {"code", "id", "file", "named"})
            assert "named" not in ref or ref["named"] is True
            assert "photo_search" not in d and ref["id"] not in directory_ids, sid
            assert re.fullmatch(r"[1-9]\d*", ref["id"]), sid
            assert re.fullmatch(r"[A-Z]\d{4}(?:\.\d+)?", ref["code"]), sid
            assert re.fullmatch(r"[A-Za-z0-9_-]+\.(?:jpg|JPG)", ref["file"]), sid
            assert ref["code"] not in directory_codes, sid
            directory_codes.add(ref["code"])
            directory_ids.add(ref["id"])
            total["oll"] += 1
        if "photo_search" in d:
            code = d["photo_search"]
            assert code not in search_codes and re.fullmatch(r"[A-Z]\d{4}(?:\.\d+)?", code), sid
            assert "photo" not in d or d["photo"].get("kind") == "archive", sid
            search_codes.add(code)
            total["photo_search"] += 1
        if "gallery" in d:
            assert "photo" not in d
            g = d["gallery"]
            check_url(g["url"])
            assert g["url"].startswith(sites[g["by"]]), sid
        for k in ("photo", "outline"):
            if k in d:
                p = d[k]
                assert (
                    p["page"] in archived
                    and p["page"].startswith("https://commons.wikimedia.org/")
                    and p["by"]
                    and p["license"]
                ), sid
                check_url(p["license_url"])
                images.add(p["page"])
                if k == "photo":
                    assert urlsplit(p["thumb"]).hostname in {
                        "thumb.wikimedia.org",
                        "upload.wikimedia.org",
                    }
                    assert p["page"] not in used_photos, sid
                    used_photos.add(p["page"])
                    check_url(p["thumb"])
                    assert (
                        p["thumb"].startswith("https://") and p["w"] > 0 and p["h"] > 0
                    )
                    assert p.get("kind") in (None, "context", "archive")
                    assert "kind" not in p or p["alt"] == 1
                    for kind in ("archive", "context"):
                        total["photos_" + kind] += int(p.get("kind") == kind)
                    total["photos_primary"] += int(not p.get("alt"))
        assert ("v" in l) == ("reach" in d), sid
        if "v" not in l:
            continue
        v, masks = reach.pop(sid)
        assert (
            v == l["v"] - 1 and set(masks) == {"1", "5", "20"} and "bearings" not in d
        ), sid
        clear, haze, fog = d["reach"]["nm"]
        assert clear >= haze >= fog > 0, sid
        for colours in masks.values():
            assert colours
            for c, rings in colours:
                assert c in ("W", "R", "G", "Y", "B", "O") and rings
                for ring in rings:
                    assert len(ring) >= 6 and len(ring) % 2 == 0
                    x = y = 0
                    for i in range(0, len(ring), 2):
                        x += ring[i]
                        y += ring[i + 1]
                        distance = math.hypot(
                            (x / 5000 - l["x"]) * math.cos(math.radians(l["y"])),
                            y / 5000 - l["y"],
                        )
                        assert distance < 2.5, (sid, distance)
    assert not details and not reach and images == archived
    assert not observations, observations
    assert directory_ids and directory_codes.isdisjoint(search_codes)
    assert len(directory_ids) == counts["oll"]
    assert "listoflights.org/site/copyright#OLL" in (DATA / "credits.txt").read_text()
    for k, v in total.items():
        assert counts[k] == v, (k, counts[k], v)
    tiles = read("tiles.json")
    assert sorted(tiles) == sorted(p.stem for p in (DATA / "coast").glob("*.bin"))
    cells = (
        coast("coast-0.bin")
        + coast("coast-1.bin")
        + sum(coast(f"coast/{k}.bin") for k in tiles)
    )
    assert (DATA / "licenses/coast.py.txt").read_bytes() == Path(__file__).with_name(
        "coast.py"
    ).read_bytes()
    print(
        len(lights),
        "stations,",
        len(images),
        "image credits,",
        cells,
        "coast cells",
        dict(total),
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Do not disable assertions")
    check()
