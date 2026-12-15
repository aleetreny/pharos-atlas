"""Keep individual published characteristics distinct from physical station identity."""

import json
import re
from pathlib import Path

import pandas as pd

from .sources import RAW, OUT


def dms(position):
    parts = re.fullmatch(
        r"""(\d+)°(\d+)'([\d.]+)"([NS])\s+(\d+)°(\d+)'([\d.]+)"([EW])""",
        (position or "").strip(),
    )
    if not parts:
        return None, None
    coords = []
    for i, limit in ((1, 90), (5, 180)):
        d, m, s = map(float, parts.group(i, i + 1, i + 2))
        if not (0 <= m < 60 and 0 <= s < 60 and d + m / 60 + s / 3600 <= limit):
            return None, None
        coords.append((d + m / 60 + s / 3600) * (-1 if parts[i + 3] in "SW" else 1))
    return tuple(coords)


def admiralty(value):
    return (
        re.sub(r"\.0+$|(?<=\.\d)0+$", "", re.sub(r"\s+", "", value or "").upper())
        or None
    )


def nga_rows():
    data = json.loads((RAW / "nga/marlin.json").read_bytes())["ngalol"]
    for idx, r in enumerate(data):
        lat, lon = dms(r["position"])
        vol = int(r["volumeNumber"][-3:])
        feature, _, adm = r["featureNumber"].partition("\n")
        h = (r["heightFeetMeters"] or "").splitlines()
        focal = (
            float(h[-1])
            if len(h) == 2 and re.fullmatch(r"\d+(?:\.\d+)?", h[-1])
            else None
        )
        ranges = re.findall(
            r"(?m)^(?:[WRGYB]\.\s*)?(\d+(?:\.\d+)?)\s*$", r["range"] or ""
        )
        nm = max(map(float, ranges), default=None)
        yield dict(
            source="nga",
            source_id=f"{vol}-{feature.strip()}",
            volume=vol,
            record_id=f"nga:{idx}",
            row_number=idx,
            raw_file="nga/marlin.json",
            admiralty=admiralty(adm),
            name=r["name"],
            region=r["geopoliticalHeading"],
            locality=r["localHeading"] or r["subregionHeading"] or r["regionHeading"],
            lat=lat,
            lon=lon,
            focal_m=focal,
            range_nm=nm,
            range_raw=r["range"],
            characteristic=r["characteristic"],
            char_no=r["charNo"],
            structure=r["structure"],
            remarks=r["remarks"],
            notice=r["noticeNumber"],
            delete_flag=r["deleteFlag"],
            removal=r["removeFromList"],
            status="historical_snapshot",
        )


def uscg_rows():
    for raw in json.loads((RAW / "uscg/index.json").read_text()):
        file = Path(raw)
        for idx, item in enumerate(json.loads(file.read_bytes())["features"]):
            r = item["properties"]
            vol = int(r["VOLUME_NUMBER"])
            ll = str(r["LIGHT_LIST_NUMBER"]).removesuffix(".0")
            aid = r["LLEN_UID"]
            height = r["LIGHT_FOCAL_PLANE"]
            units = {"NAUT MI": 1, "STAT MI": 1609.344 / 1852, "KM": 1000 / 1852}
            f = units.get(r["LIGHT_NOM_RANGE_UNIT"])
            dist = r["LIGHT_NOM_RANGE"]
            yield dict(
                source="uscg",
                source_id=f"{vol}-{ll}",
                volume=vol,
                record_id=f"{file.stem}:{idx}",
                row_number=idx,
                raw_file=str(file.relative_to(RAW)),
                llen_uid=str(aid),
                aid_uid=str(r["AID_UID"] or ""),
                admiralty=admiralty(r["INTERNATIONAL_LLNR"]),
                name=r["NAME"],
                region=r["STATE"],
                locality=r["HWATERWAY_NAME"],
                lat=r["DECIMAL_LATITUDE"],
                lon=r["DECIMAL_LONGITUDE"],
                focal_m=height * 0.3048
                if height and r["LIGHT_FOCAL_PLANE_UNIT"] == "FT"
                else None,
                range_nm=dist * f if f and dist else None,
                range_raw=f"{dist} {r['LIGHT_NOM_RANGE_UNIT']}" if dist else None,
                characteristic=r["LIGHT_CHAR"],
                structure=r["STRUCTURE_REMARK"],
                remarks=r["REMARK"],
                racon=r["RACON_MORSE_CHARACTER"],
                sound=r["SOUND_EMITTER_TYPE"],
                sound_model=r["SOUND_EMITTER_MODEL"],
                aid_subtype=r["AID_SUBTYPE"],
                structure_type=r["STRUCTURE_TYPE"],
                status="listed" if r["INACTIVE"] == "0" else "unknown",
            )


def build():
    frames = []
    for rows in (nga_rows, uscg_rows):
        frame = pd.DataFrame(rows())
        if frame.volume.nunique() != 7 or not frame.record_id.is_unique:
            raise ValueError("Volume or row identity mismatch")
        frames.append(frame)
    data = pd.concat(frames, ignore_index=True)
    valid = (
        data.lat.between(-90, 90)
        & data.lon.between(-180, 180)
        & ((data.lat != 0) | (data.lon != 0))
    )
    data.loc[~valid, ["lat", "lon"]] = None
    print(
        data.groupby(["source", "volume"])[
            ["record_id", "source_id", "lat", "focal_m", "range_nm", "characteristic"]
        ].count()
    )
    print(data.groupby("source").source_id.nunique())
    OUT.mkdir(parents=True, exist_ok=True)
    data.to_parquet(OUT / "lights.parquet", index=False, compression="zstd")


if __name__ == "__main__":
    build()
