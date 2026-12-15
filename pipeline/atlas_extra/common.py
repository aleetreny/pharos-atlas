from pathlib import Path

import duckdb

from ..sources import sha

BASE = Path("data/processed/release")
OUT = BASE.parent / "atlas_extra"
RAW = Path("data/raw/atlas_extra")
WORK = Path("_local/atlas_extra")


def connect():
    if (
        sha(BASE / "manifest.json")
        != "20da3f6e0cc3ba620e0ef1dfa197d1283f8c6a1669b04a1a9fe28ad26cb5bd5d"
    ):
        raise ValueError("Incompatible release manifest")
    db = duckdb.connect(str(BASE / "pharos.duckdb"), read_only=True)
    db.execute("""create temp view mapped as
    select s.*, a.playable_lights, a.main_lights, a.mapped_lights, a.example_light_id,
    a.embedding_row is not null as has_photo
    from counted_stations s join station_assets a using(station_id) where s.has_coordinates""")
    if db.execute("select count(*), count(distinct station_id) from mapped").fetchall()[
        0
    ] != (14744, 14744):
        raise ValueError("Expected the 0.5.6 map snapshot")
    return db
