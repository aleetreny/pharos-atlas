"""Verify every chart cell, station, light cycle, image credit and reach pack offline."""

import json
import math
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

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


def check():
    counts = read("counts.json")
    lights = read("lights.json")["lights"]
    assert len(lights) == len({l["i"] for l in lights}) == counts["stations"]
    assert len({l["c"] for l in lights if l["c"]}) == counts["countries"]
    details = packs("details", 128)
    reach = packs("reach", 256)
    credits = read("image-credits.json")
    archived = {v["descriptionurl"] for v in credits.values()}
    images = set()
    total = Counter()
    for l in lights:
        sid = l["i"]
        index, d = details.pop(sid)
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
