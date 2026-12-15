"""Losslessly join distributed MVT polygons into one HTTP range archive per scenario.

Tile coordinates are rescaled by integer factors only. No geometry is decoded to
geographic coordinates or simplified. Sparse layers can have different extents.
"""

import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import gzip, hashlib, itertools, json, os, sqlite3, tempfile
from pathlib import Path
import numpy as np
import pandas as pd
from mapbox_vector_tile.Mapbox.vector_tile_pb2 import tile
from pmtiles.reader import MemorySource, Reader, all_tiles, MmapSource
from pmtiles.tile import zxy_to_tileid, tileid_to_zxy, Compression, TileType
from pmtiles.writer import write as archive
from .sources import OUT, sha, write

LAYERS = {
    "additional": OUT / "additional",
    "hydro": OUT / "hydro",
    "world": OUT / "world",
    "potential": OUT / "potential",
    "odbl": OUT / "separate/odbl/views",
}
KEYS = ("fid_opt", "light_id", "kind", "visibility_nm", "colour")


def scale(geometry, factor):
    """Rescale MVT ZigZag deltas. Never scale opcodes or counts."""
    if factor not in (1, 2, 4, 8, 16):
        raise ValueError("Lossy tile transform")
    if factor == 1:
        return geometry
    a = np.asarray(geometry, dtype=np.int64)
    i = 0
    while i < len(a):
        n, op = divmod(int(a[i]), 8)
        if n < 1 or op not in (1, 2, 7) or (op != 2 and n != 1):
            raise ValueError("Unexpected polygon command")
        i += 1
        if op != 7:
            values = a[i : i + 2 * n]
            if len(values) != 2 * n:
                raise ValueError("Truncated MVT geometry")
            values[:] = values * factor + (values & 1) * (factor - 1)
            if (values > 0xFFFFFFFF).any():
                raise ValueError("Delta overflow")
            i += 2 * n
    return a.tolist()


def read(path, db):
    m = MemorySource(path.read_bytes())
    reader = Reader(m)
    head = reader.header()
    if (
        head["tile_type"] != TileType.MVT
        or head["tile_compression"] != Compression.GZIP
    ):
        raise ValueError("Unknown tile codec")
    db.executemany(
        "insert into tiles values(?,?)",
        ((zxy_to_tileid(*pos), b) for pos, b in all_tiles(m)),
    )
    return reader.metadata()


def split(items, known):
    groups = defaultdict(list)
    for _, b in items:
        t = tile.FromString(gzip.decompress(b))
        if len(t.layers) != 1:
            raise ValueError("Unexpected MVT layers")
        layer = t.layers[0]
        if layer.name != "optics" or layer.version != 2:
            raise ValueError("Incompatible layer")
        for f in layer.features:
            tags = {
                layer.keys[i]: layer.values[j]
                for i, j in zip(f.tags[0::2], f.tags[1::2], strict=True)
            }
            key = tags["fid_opt"].string_value
            group, num = known[key]
            if (
                f.type != 3
                or len(f.geometry) == 0
                or key
                != f"{tags['light_id'].string_value}/{tags['kind'].string_value}/{int(tags['visibility_nm'].uint_value)}/{tags['colour'].string_value}"
            ):
                raise ValueError("Unexpected feature " + key)
            groups[group].append((num, layer.extent, f, tags))
    return groups


def encode(features):
    extent = max(f[1] for f in features)
    out = tile()
    layer = out.layers.add(name="optics", version=2, extent=extent)
    layer.keys.extend(KEYS)
    values = {}
    for num, initial, f, tags in features:
        if extent % initial:
            raise ValueError("Non-integral tile scale")
        target = layer.features.add(type=3, id=num)
        target.geometry.extend(scale(f.geometry, extent // initial))
        for index, name in enumerate(KEYS):
            value = tags[name]
            k = value.SerializeToString()
            if k not in values:
                values[k] = len(values)
                layer.values.add().CopyFrom(value)
            target.tags.extend([index, values[k]])
    return gzip.compress(out.SerializeToString(), compresslevel=5, mtime=0)


def checksum(data):
    return hashlib.sha256(data).digest()


def verify(file, hashes):
    with file.open("rb") as io:
        source = MmapSource(io)
        reader = Reader(source)
        if reader.header()["addressed_tiles_count"] != len(hashes):
            raise ValueError("Incomplete archive")
        pending = dict(hashes)
        for xyz, blob in all_tiles(source):
            if pending.pop(zxy_to_tileid(*xyz)) != checksum(blob):
                raise ValueError("Changed merged tile")
        if pending:
            raise ValueError("Incomplete readback")
        for key in (min(hashes), max(hashes), sorted(hashes)[len(hashes) // 2]):
            if checksum(reader.get(*tileid_to_zxy(key))) != hashes[key]:
                raise ValueError("Offset mismatch")


def build(name):
    root = LAYERS[name]
    if not json.loads((root / "report.json").read_bytes())["strict"]:
        raise ValueError("Not finalized")
    frame = pd.read_parquet(root / "footprints.parquet").sort_values("fid_opt")
    mapping = {
        r.fid_opt: (r.kind + "-" + str(int(r.visibility_nm)), i + 1)
        for i, r in enumerate(frame.itertuples())
    }
    if len(mapping) != len(frame):
        raise ValueError("Duplicate fid_opt")
    dest = root / "tiles"
    dest.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as directory, ExitStack() as stack:
        temp = Path(directory)
        conn = sqlite3.connect(temp / "tmp.sqlite")
        stack.callback(conn.close)
        conn.execute("pragma journal_mode=OFF")
        conn.execute("create table tiles(k integer,b blob)")
        receipts = {}
        for part in sorted(frame.shard.unique()):
            source = OUT / part / "views.pmtiles"
            if not source.is_relative_to(root):
                raise ValueError(source)
            expected = json.loads((source.parent / "manifest.json").read_bytes())[
                "sha256"
            ][source.name]
            if sha(source) != expected:
                raise ValueError("Changed shard")
            receipts[part] = expected
            meta = read(source, conn)
        conn.commit()
        conn.execute("create index by_tile on tiles(k)")
        print(name, "indexed", len(receipts), flush=True)
        layers = sorted({g for g, _ in mapping.values()})
        writers = {
            g: stack.enter_context(archive(temp / (g + ".pmtiles"))) for g in layers
        }
        digest = defaultdict(dict)
        seen = defaultdict(set)
        sizes = defaultdict(list)
        counts = Counter()
        cursor = conn.execute("select k,b from tiles order by k,rowid")
        for k, items in itertools.groupby(cursor, key=lambda r: r[0]):
            z = tileid_to_zxy(k)[0]
            for group, features in split(items, mapping).items():
                if z == 10:
                    seen[group].update(f[0] for f in features)
                counts[group] += len(features)
                b = encode(features)
                digest[group][k] = checksum(b)
                sizes[group].append(len(b))
                writers[group].write_tile(k, b)
        result = {}
        for g, w in writers.items():
            if seen[g] != {j for a, j in mapping.values() if a == g}:
                raise ValueError("Missing or unexpected z10 feature")
            hd = dict(
                tile_type=TileType.MVT,
                tile_compression=Compression.GZIP,
                min_lon_e7=-1800000000,
                max_lon_e7=1800000000,
                min_lat_e7=-850511287,
                max_lat_e7=850511287,
                center_lon_e7=0,
                center_lat_e7=0,
                center_zoom=8,
            )
            desc = meta["description"]
            if name == "hydro":
                desc += " SHOM 2026 Licence Ouverte 2.0, Väylävirasto 2026 CC BY 4.0. Derived data."
            if name == "odbl":
                desc += " © OpenStreetMap contributors, ODbL-1.0. https://www.openstreetmap.org/copyright"
            if name == "potential":
                desc += " Geometric potential only. Unknown sectors and operation."
            metadata = dict(
                name="PharosAtlas " + name + " " + g,
                description=desc,
                type="overlay",
                format="pbf",
                version="2",
                minzoom=8,
                maxzoom=10,
                vector_layers=[
                    dict(
                        id="optics",
                        minzoom=8,
                        maxzoom=10,
                        fields={
                            k: "Number" if k == "visibility_nm" else "String"
                            for k in KEYS
                        },
                    )
                ],
            )
            w.finalize(hd, metadata)
            w.f.flush()
            p = temp / (g + ".pmtiles")
            verify(p, digest[g])
            result[p.name] = dict(
                tiles=len(sizes[g]),
                fragments=counts[g],
                features=len(seen[g]),
                bytes=p.stat().st_size,
                tile_max=max(sizes[g]),
                tile_p95=int(np.quantile(sizes[g], 0.95)),
                sha256=sha(p),
            )
        if len(frame) != sum(v["features"] for v in result.values()):
            raise ValueError("Global coverage drift")
        for key in result:
            os.replace(temp / key, dest / key)
        write(
            dest / "manifest.json", dict(layer=name, archives=result, inputs=receipts)
        )
        print(name, result, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("layers", nargs="+", choices=list(LAYERS))
    for item in parser.parse_args().layers:
        build(item)
