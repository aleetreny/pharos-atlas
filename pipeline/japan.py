"""Distinguish JCG lighting dates, earlier service and documented first exhibitions."""

import csv
import json
import re
import subprocess
import unicodedata
from collections import defaultdict
from datetime import date
from pathlib import Path
from xml.etree import ElementTree

import pandas as pd

from .episodes import VALIDATION, digest
from .sources import OUT, RAW, fetch, sha

REVIEW = VALIDATION / "jcg_lights.csv"
LOCK = VALIDATION / "jcg_sources.csv"
LICENSE = (
    "Japan Coast Guard, Public Data License 1.0 (attribution, processed by PharosAtlas)"
)
LABELS = ["labels", "extra_labels"]
ERAS = {"明治": 1867, "大正": 1911, "昭和": 1925}


def files(download=False):
    urls, hashes, paths = {}, {}, {}
    for r in csv.DictReader(LOCK.read_text().splitlines()):
        k = Path(r["filename"]).stem
        rel = "meiji/" + r["filename"]
        p = fetch(rel, r["url"], "Japan Coast Guard") if download else RAW / rel
        m = json.loads(p.with_name(p.name + ".meta.json").read_text())
        if sha(p) != r["sha256"] or m["url"] != r["url"] or m["sha256"] != r["sha256"]:
            raise ValueError(f"Changed JCG source {p}")
        urls[k], hashes[k], paths[k] = m["url"], m["sha256"], p
    return urls, hashes, paths


def canon(s):
    return (
        unicodedata.normalize("NFKC", s)
        .replace("戶", "戸")
        .replace("ケ", "ヶ")
        .replace("埼", "崎")
    )


def label_index():
    ids = defaultdict(set)
    for filename in LABELS:
        p = RAW / f"wikidata/{filename}.json"
        if (
            sha(p)
            != json.loads(p.with_name(p.name + ".meta.json").read_bytes())["sha256"]
        ):
            raise ValueError("Check reused Japanese labels")
        for v in json.loads(p.read_bytes())["results"]["bindings"]:
            if v["v"].get("xml:lang") == "ja":
                ids[canon(v["v"]["value"])].add("wd:" + v["id"]["value"].split("/")[-1])
    return ids


def kurasaki(entities, lights, mapping):
    from pyproj import Geod

    first = "wd:Q11663876"
    second = "wd:Q137825287"
    alias = entities.set_index("entity_id").loc[first]
    b = lights.set_index("light_id").loc["nga:112-10868"]
    later = entities.set_index("entity_id").loc[second]
    if (
        label_index()[canon("鞍埼灯台")] != {first, second}
        or b.entity_id != second
        or mapping[first] != first
        or mapping[second] != second
        or Geod(ellps="WGS84").inv(alias.lon, alias.lat, later.lon, later.lat)[2] > 40
    ):
        raise ValueError("Kurasaki label/geometry changed")
    return dict(
        station_wd=first,
        station_aid=second,
        entity_id_wd=first,
        entity_id_aid=second,
        light_id=b.name,
        name_wd=alias["name"],
        name_aid=b["name"],
        nga_id=None,
        admiralty=None,
        admiralty_wd=None,
        admiralty_aid=b.admiralty,
        lat_wd=alias.lat,
        lon_wd=alias.lon,
        lat_aid=b.lat,
        lon_aid=b.lon,
        review_basis="reviewed_jcg_duplicate_label",
    )


def pages(path, first=10, last=11):
    xml = subprocess.check_output(
        ["pdftotext", "-f", str(first), "-l", str(last), "-bbox", str(path), "-"]
    )
    return {
        pg: [
            (canon(word.text or ""), float(word.get("xMin")), float(word.get("yMin")))
            for word in page.findall(".//{*}word")
        ]
        for pg, page in enumerate(
            ElementTree.fromstring(xml).findall(".//{*}page"), first
        )
    }


def card(words, name, number, printed):
    """The date must sit below the name, and the circled index immediately to its left."""
    valid = [
        (x, y)
        for word, x, y in words
        if word == canon(name)
        and any(
            z == str(number) and 0 < x - u < 16 and abs(y - v) < 6 for z, u, v in words
        )
        and any(
            z == printed + "点灯" and abs(x - u) < 6 and 12 < v - y < 26
            for z, u, v in words
        )
    ]
    if len(valid) != 1:
        raise ValueError("Check card against page " + name)


def plaintext(p):
    b = p.read_bytes()
    for enc in ("utf-8", "cp932", "euc_jp"):
        try:
            return re.sub(r"\s+", "", canon(re.sub("<[^>]+>", "", b.decode(enc))))
        except UnicodeDecodeError:
            continue
    raise ValueError(p)


def check_first(text, name, printed, num):
    # Individual proof pages differ in precision. Only printed guide cards supply
    # the exact day when the agency's narrative confirms just the year or month.
    explicit = {
        "7": "1874(明治7)年11月15日に初めて点灯",
        "13": "明治45年3月の初点灯",
        "14": "1874年(明治7年)に初点灯",
        "16": "明治6年(1873年)4月1日に点灯した灯台です。令和5年に初点灯",
        "23": "明治31年(1898年)の初点灯",
        "24": "1903年(明治36年)初点灯",
        "25": "明治9年3月に初点灯",
        "30": "明治37年3月20日の初点灯",
        "I1": "昭和4年11月20日初点灯",
    }
    target = explicit.get(num, "初点灯" + (":" if num == "15" else "") + printed)
    if canon(name) not in text or text.count(target) != 1:
        raise ValueError("Unconfirmed first lighting " + name)
    return target


def review(stations, report):
    urls, hashes, paths = files()
    if "PDL1.0" not in plaintext(paths["terms"]):
        raise ValueError("Check terms")
    pdf = pages(paths["guide"])
    second = pages(paths["history"], 6, 6)[6]
    labels = label_index()
    s = stations.set_index("station_id", verify_integrity=True)
    rows = []
    claims = []
    for rec in csv.DictReader(REVIEW.read_text().splitlines()):
        n, name, sid, action, key = map(
            rec.get, ["number", "name", "station_id", "basis", "proof"]
        )
        candidates = labels[canon(name)]
        if (sid and candidates != {sid}) or (not sid and len(candidates) == 1):
            raise ValueError("Changed Japanese identity " + name)
        if sid and (s.at[sid, "country"] != "JP" or not s.at[sid, "has_coordinates"]):
            raise ValueError("Cross-country link " + sid)
        if sid and bool(s.at[sid, "code_conflict"]) != (action == "code_conflict"):
            raise ValueError("Review station conflicts " + name)
        y, m, d = map(int, rec["date_label"].split("-"))
        printed = f"{rec['era']}{y}年{m}月{d}日"
        gregorian = ERAS[rec["era"]] + y
        if (gregorian < 1873) != (action == "calendar_review"):
            raise ValueError("Unresolved historical calendar")
        iso = date(gregorian, m, d).isoformat() if gregorian >= 1873 else None
        page = None
        if n.isdigit():
            page = 11 if int(n) <= 19 else 10
            card(pdf[page], name, n, printed)
        source = "guide" if page else key
        proof = plaintext(paths[key]) if key else ""
        corroborated = bool(
            page
            and any(
                word == canon(name)
                and any(
                    z == printed and abs(u - x) < 40 and 10 < v - y < 31
                    for z, u, v in second
                )
                for word, x, y in second
            )
        )
        marker = None
        if not page:
            if key == "guide4":
                parts = proof.split("設置点灯")
                linked = sum(
                    canon(name) in a and b.startswith(printed)
                    for a, b in zip(parts, parts[1:])
                )
            else:
                target = (
                    printed + "に初めて点灯" if key == "guide7" else "初点灯" + printed
                )
                linked = len(re.findall(canon(name) + ".{0,150}?" + target, proof))
            if linked != 1:
                raise ValueError("Check JCG district entry " + n)
        if action in {"first_service", "earlier_traditional_light"}:
            marker = check_first(proof, name, printed, n)
        earlier = None
        if n in {"15", "16"}:
            earlier = "guide4"
            history = plaintext(paths[earlier])
            required = {
                "15": ("「かがり火」", "菅島灯台のはじめ"),
                "16": ("安乗崎灯台は、和式の灯台を取りこわし", "海食で地盤"),
            }[n]
            if action != "earlier_traditional_light" or not all(
                term in history for term in required
            ):
                raise ValueError("Review earlier lights " + n)
        if action == "earlier_wooden_tower":
            earlier = key
        if action == "earlier_wooden_tower" and not re.search(
            canon(name) + ".{0,15}1870年.{0,22}木造", proof
        ):
            raise ValueError("Earlier tower review needed")
        evidence = "|".join([n, name, printed, marker or ""])
        rows.append(
            dict(
                number=n,
                name_ja=name,
                candidate_station_id=sid or None,
                candidate_entities=sorted(candidates),
                decision=action,
                lighting_label=printed,
                lighting_date=iso,
                source_url=urls[source],
                source_pdf_page=page,
                raw_sha256=hashes[source],
                review_url=urls.get(key),
                earlier_service_url=urls.get(earlier),
                earlier_service_sha256=hashes.get(earlier),
                review_sha256=hashes.get(key),
                evidence_sha256=digest(evidence),
                in_history_page_6=corroborated,
                history_url=urls["history"] if corroborated else None,
                history_sha256=hashes["history"] if corroborated else None,
                license=LICENSE,
                license_url=urls["terms"],
                treatment_eligible=False,
            )
        )
        if marker and action == "first_service":
            claims.append(
                dict(
                    source="jp_jcg",
                    source_id="JCG:" + n,
                    source_url=urls[source],
                    station_id=sid,
                    entity_id=s.at[sid, "entity_id"],
                    source_pdf_page=str(page) if page else None,
                    event_type="first_lit",
                    event_year=gregorian,
                    exhibition_date=iso,
                    license=LICENSE,
                    license_url=urls["terms"],
                    raw_sha256=hashes[source],
                    evidence=evidence,
                    evidence_sha256=digest(evidence),
                    accepted=True,
                    open_redistribution_ok=True,
                    identity_basis="unique_ja_label_review",
                    raw_scope="jcg_numbered_card" if page else "jcg_district",
                )
            )
    t = pd.DataFrame(rows)
    t["source_pdf_page"] = t.source_pdf_page.astype("Int16")
    if not t.number.is_unique or set(t.loc[t.number.str.isdigit(), "number"]) != {
        str(n) for n in range(1, 39)
    }:
        raise ValueError("Incomplete JCG spread")
    if t.in_history_page_6.sum() != 23:
        raise ValueError(t.loc[t.in_history_page_6, "number"].to_list())
    out = OUT / "reviewed/global/jcg.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    temp = out.with_suffix(".part")
    t.to_parquet(temp, index=False, compression="zstd")
    temp.replace(out)
    report["japan"] = dict(
        review_sha256=sha(REVIEW),
        source_lock=sha(LOCK),
        decisions=t.decision.value_counts().to_dict(),
        sha256=sha(out),
    )
    return pd.DataFrame(claims)


if __name__ == "__main__":
    files(download=True)
