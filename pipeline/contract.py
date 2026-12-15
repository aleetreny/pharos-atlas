"""Render exact file, SQL and schema documentation from a verified offline delivery."""

from collections import defaultdict
import argparse
import csv
import json
from pathlib import Path
import numpy as np
from .release import DEST, TABLES, GENERATED
from .sources import sha

DOCUMENT = Path("docs/FRONTEND_DATA_CONTRACT.md")
BOUNDARY = "<!-- GENERATED: pipeline.contract -->"


def render(root=DEST):
    manifest = root / "manifest.json"
    m = json.loads(manifest.read_bytes())
    assets = m["files"]
    if m["release_ready"] or m["schema_version"] != "0.5.6":
        raise ValueError("Review scope before documenting another release")
    text = [BOUNDARY, "", "## Consultas verificadas", ""]
    for filename, title in [
        ("queries.sql", "Tablas y vistas de la base adjunta"),
        ("side_queries.sql", "Parquet en archivos registrados por su ruta"),
    ]:
        p = Path("pipeline", filename)
        if m["wasm"]["query_sha256"][filename] != sha(p):
            raise ValueError("SQL changed after verification in WASM")
        sql = p.read_text().strip()
        counts = m["wasm"]["queries"][filename]
        if len([q for q in sql.split(";") if q.strip()]) != len(counts):
            raise ValueError("Unverified query list")
        text += [
            "### " + title,
            "",
            "Filas devueltas en orden de ejecución · "
            + ", ".join(map(str, counts))
            + ".",
            "",
            "~~~sql",
            sql,
            "~~~",
            "",
        ]
    text += [
        "## Inventario del corte " + m["schema_version"],
        "",
        f"DuckDB-WASM {m['wasm']['version']} comprobó las consultas. Hay {len(assets)} archivos de contenido con {sum(r['bytes'] for r in assets.values())} bytes. Las rutas se resuelven dentro de `data/processed/release/`.",
        "",
        "Los tamaños son bytes exactos en disco. El inventario también está en `manifest.json`, bajo `files[ruta]`. Cada entrada contiene `bytes` y `sha256`. Las tablas Parquet incluyen `rows`, `schema` de Arrow y, si procede, `crs`. Los nombres de tabla se aplican a `pharos.duckdb`. Las filas de vectores se agrupan por patrón en este documento. El manifiesto contiene la ruta, el tamaño y el hash de cada archivo individual.",
        "",
        "| Archivo | Tabla | Bytes | Filas | Esquema | SHA-256 |",
        "|---|---|---:|---:|---|---|",
    ]
    table = {v + ".parquet": k for k, v in (TABLES | GENERATED).items()}
    schemas = {}
    groups = defaultdict(list)

    def signature(name, r):
        if "schema" in r:
            cols = ", ".join(f"{k} {v}" for k, v in r["schema"].items())
        elif name.endswith(".csv"):
            with (root / name).open(encoding="utf-8-sig") as f:
                cols = "CSV · " + ", ".join(next(csv.reader(f)))
        elif name.endswith(".json"):
            d = json.loads((root / name).read_bytes())
            if isinstance(d, dict):
                cols = "JSON · " + (
                    ", ".join(d.keys())
                    if len(d) <= 35
                    else "diccionario por identificador"
                )
            else:
                cols = "JSON · lista"
        elif name.endswith(".npy"):
            a = np.load(root / name, mmap_mode="r", allow_pickle=False)
            cols = f"NumPy · {a.shape} {a.dtype}"
        else:
            return "—"
        return schemas.setdefault(cols, f"S{len(schemas) + 1:03d}")

    for name in ["manifest.json", "SHA256SUMS"]:
        f = root / name
        text.append(f"| `{name}` | — | {f.stat().st_size} | — | — | `{sha(f)}` |")
    for name, r in assets.items():
        if "/vectors/" in name:
            base, sub = name.split("/vectors/")
            groups[base + "/vectors/{job}/{batch}/" + Path(sub).name].append((name, r))
            continue
        text.append(
            f"| `{name}` | {table.get(name, '—')} | {r['bytes']} | {r.get('rows', '—')} | {signature(name, r)} | `{r['sha256']}` |"
        )
    text += [
        "",
        "### Lotes de geometría",
        "",
        "| Patrón | Archivos | Bytes totales | Filas | Esquema |",
        "|---|---:|---:|---:|---|",
    ]
    for path, items in sorted(groups.items()):
        ids = sorted({signature(n, r) for n, r in items})
        text.append(
            f"| `{path}` | {len(items)} | {sum(r['bytes'] for _, r in items)} | {sum(r.get('rows', 0) for _, r in items) or '—'} | {', '.join(ids)} |"
        )
    text += [
        "",
        "### Campos en orden físico",
        "",
        "Los tipos Arrow se conservan literalmente. En JSON se enumeran las claves superiores y en CSV la cabecera. Los números entre corchetes en vectores NumPy se interpretan por posición.",
        "",
    ]
    for spec, index in schemas.items():
        text.extend([f"**{index}** · `{spec}`", ""])
    return "\n".join(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    old = DOCUMENT.read_text()
    updated = old.split(BOUNDARY)[0].rstrip() + "\n\n" + render()
    if parser.parse_args().check:
        if old != updated:
            raise SystemExit("Data contract changed")
    else:
        DOCUMENT.write_text(updated)
