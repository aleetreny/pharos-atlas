"""Independent in-sample diagnostic, restricted to UKDS research outputs.

Bound the first illumination from above by evidence of an operating light.
Never impute an exact event date from a census or a construction record.
"""

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from .sources import OUT, fetch, write


def coords(frame):
    lat, lon = np.deg2rad(frame.lat), np.deg2rad(frame.lon)
    return (
        np.column_stack(
            (np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat))
        )
        * 6371000
    )


def historical():
    lan = fetch(
        "history/LAN.zip",
        "https://reshare.ukdataservice.ac.uk/854522/1/854172_HistoricalLighthouses.zip",
        "UKDS 854522 noncommercial",
    )
    for i, f in [
        (3, "readme_F-LAN.rtf"),
        (4, "F-LAN_Codebook.rtf"),
        (1, "F-LAN_DATASET.csv"),
    ]:
        path = fetch(
            "history/" + f,
            f"https://reshare.ukdataservice.ac.uk/854607/{i}/" + f,
            "UKDS 854607",
        )
    uk = gpd.read_file(
        "zip://"
        + str(lan.absolute())
        + "!HistoricalLighthouses_UkData/HistoricalLighthouses/shp/HistoricalLighthouses.shp"
    ).to_crs(4326)
    fr = pd.read_csv(path)
    if len(uk) != 603 or len(fr) != 1139:
        raise ValueError("Re-audit UKDS releases")
    a = pd.DataFrame(
        dict(
            id="LAN-" + uk.index.astype(str),
            source="LAN",
            name=uk.Name,
            lat=uk.geometry.y,
            lon=uk.geometry.x,
            construction_record=uk.YearBuilt.where(uk.YearBuilt > 0),
        )
    )
    a["lit_by"] = (
        pd.DataFrame(
            {y: y * uk[f"LH_{y}"].gt(0) for y in [1693, 1753, 1831, 1851, 1911]}
        )
        .replace(0, np.nan)
        .min(axis=1)
    )
    b = pd.DataFrame(
        dict(
            id="FLAN-" + fr.index.astype(str),
            source="F-LAN",
            original_id=fr.ID_FLAN,
            name=fr.NAME,
            lat=fr.LATITUDE,
            lon=fr.LONGITUDE,
        )
    )
    waves = [1775, 1800, 1825, 1837, 1846, 1863, 1872, 1929]
    # TYPE_1825 may refer to planned works. Do not certify an operating light from this field.
    b["lit_by"] = (
        pd.DataFrame({y: y * fr[f"TYPE_{y}"].notna() for y in waves if y != 1825})
        .replace(0, np.nan)
        .min(axis=1)
    )
    changes = []
    for i, row in fr.iterrows():
        prev = None
        for y in waves:
            if y == 1825:
                continue
            obs = row[f"TYPE_{y}"]
            if pd.isna(obs):
                continue
            if obs == "Lenticular":
                if prev:
                    changes.append(
                        dict(row_id=b.id.at[i], from_exclusive=prev, to_inclusive=y)
                    )
                break
            if obs == "Reflective":
                prev = y
    transitions = pd.DataFrame(changes)
    n90 = pd.to_numeric(fr.VISIBILITY_1929_90PC_M, errors="coerce")
    n50 = pd.to_numeric(fr.VISIBILITY_1929_50PC_M, errors="coerce")
    height = pd.to_numeric(fr.HEIGHT_FROM_HIGH_SEA_LEVEL_M_1929, errors="coerce")
    flags = {
        "id_repeats": int(fr.ID_FLAN.duplicated().sum()),
        "missing_coordinates": int(fr.LATITUDE.isna().sum()),
        "range50_over_100km": int(n50.gt(100_000).sum()),
        "range90_equals_height_times_1000": int(np.isclose(n90, height * 1000).sum()),
        "possible_optic_changes": len(transitions),
    }
    return pd.concat([a, b], ignore_index=True), transitions, flags


def audit(wd, hist):
    rows = []
    for source, part in hist.groupby("source"):
        h = part.dropna(subset=["lat", "lon"]).reset_index(drop=True)
        w = (
            wd[wd.country.eq("GB" if source == "LAN" else "FR")]
            .dropna(subset=["lat", "lon"])
            .reset_index(drop=True)
        )
        dist, idx = cKDTree(coords(h)).query(coords(w), k=2)
        back, rev = cKDTree(coords(w)).query(coords(h), k=2)
        for i, j in enumerate(idx[:, 0]):
            if i != rev[j, 0] or dist[i, 0] > 1000:
                continue
            r = h.iloc[j]
            rows.append(
                dict(
                    qid=w.source_id.iloc[i],
                    p571=w.p571.iloc[i],
                    distance_m=dist[i, 0],
                    margin_m=min(dist[i, 1], back[j, 1]) - dist[i, 0],
                    wd_name=w.name.iloc[i],
                    **r.to_dict(),
                )
            )
    return pd.DataFrame(rows)


def build():
    path = OUT / "research_only"
    path.mkdir(exist_ok=True)
    hist, transitions, flags = historical()
    hist.to_parquet(path / "censuses.parquet", index=False)
    transitions.to_parquet(path / "optic_intervals.parquet", index=False)
    joined = audit(pd.read_parquet(OUT / "wikidata.parquet"), hist)
    joined.to_parquet(path / "p571_matches.parquet", index=False)
    reports = []
    for radius in [50, 100, 250, 500, 1000]:
        for source, part in joined.groupby("source"):
            valid = part[part.distance_m.le(radius) & part.margin_m.ge(100)].dropna(
                subset=["p571", "lit_by"]
            )
            reports.append(
                dict(
                    source=source,
                    radius_m=radius,
                    n=len(valid),
                    later_than_record=int(valid.p571.gt(valid.lit_by).sum()),
                )
            )
    write(path / "chronology.json", dict(quality=flags, sensitivity=reports))
    print(flags, reports)


if __name__ == "__main__":
    build()
