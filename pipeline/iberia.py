"""Spain's maritime lighting plan. A proposal or date of approval is not commissioning."""

import json, subprocess
from .sources import RAW, sha, OUT, write

BASE = "bvpb_407385_plan_alumbrado_1858"
EXTRA = "bvpb_407385_path146164"
SOURCES = {BASE: (210, 146162), EXTRA: (66, 146164)}
PROMPT = """Transcribe literalmente en español el contenido impreso en esta página histórica. No traduzcas. Respeta la ortografía y las cifras. Si hay tablas, conserva encabezados y filas separando columnas por tabulaciones, sin calcular valores. Si hay texto a dos columnas, transcribe primero la columna izquierda y después la derecha. Conserva los topónimos al margen junto al párrafo respectivo. Si solo hay una ilustración sin texto devuelve [imagen], si está en blanco [blanco]. Usa [?] para los caracteres o cifras ilegibles. Devuelve exclusivamente la transcripción. No añadas comentarios."""


def plan(pilot, partition=None):
    root = OUT / "transcripts"
    done = set()
    for rp in root.glob("iberia-*/request.json"):
        for k, info in json.loads(rp.read_text())["inputs"].items():
            if (rp.parent / (k + ".json")).exists():
                done.add((info["pdf"], info["page"]))
    manifest = []
    pages = []
    for key, (n, code) in SOURCES.items():
        path = RAW / "archives/volumes" / BASE / (key + ".pdf")
        info = subprocess.check_output(["pdfinfo", str(path)], text=True)
        expected = int(
            next(r.split(":")[1] for r in info.splitlines() if r.startswith("Pages:"))
        )
        if n != expected:
            raise ValueError("Check pagination")
        manifest.append(
            dict(
                path=str(path),
                sha256=sha(path),
                pages=n,
                bytes=path.stat().st_size,
                url="https://bvpb.mcu.es/es/catalogo_imagenes/grupo.do?path="
                + str(code),
                attribution="BVPB, Ministerio de Cultura de España, CC BY 4.0",
            )
        )
        for p in range(1, n + 1):
            if pilot and not (p in ([3, 32, 80, 82, 85] if key == BASE else [3, 32])):
                continue
            if (str(path), p) not in done:
                pages.append((key, p, 1680, 1680, PROMPT))
    write(root / "iberia_sources.json", manifest)
    if not pages:
        raise ValueError("No missing pages")
    if partition is not None:
        pages = [
            r for r in pages if (r[1] + (210 if r[0] == EXTRA else 0)) % 2 == partition
        ]
    if not pages:
        raise ValueError("Partition finished")
    return pages[:140]


def sections():
    """Re-read sideways, double-page and truncated scans in smaller windows."""
    from .ocr import raster
    from PIL import Image
    import pandas as pd

    d = pd.read_parquet(OUT / "transcripts/transcripts.parquet")
    a = d[d.job.str.startswith("iberia-")]
    if len(a) != 276:
        raise ValueError("Complete the first transcription")
    priority = {(BASE, p) for p in (68, 70, 87, 88, 89, 90, 91)}
    priority.update(
        (r.volume, r.page)
        for r in a[a.stop_reason.eq("token_limit")].itertuples()
        if not (r.volume == BASE and r.page in (104, 168))
    )
    pages = []
    for volume, p in sorted(priority):
        pdf, path = raster(volume, p, 2400, 2400)
        im = Image.open(path)
        if p in (68, 70):
            im = im.transpose(Image.Transpose.ROTATE_270)
        w, h = im.size
        if volume == BASE and p in range(87, 92):
            regions = [(0, 0, w // 2, h), (w // 2, 0, w, h)]
        else:
            regions = [(0, 0, w, h // 2), (0, h // 2, w, h)]
        for box in regions:
            filename = path.with_name(
                path.stem + "-part-" + "-".join(map(str, box)) + ".png"
            )
            if not filename.exists():
                im.crop(box).save(filename)
            pages.append(
                (
                    volume,
                    p,
                    0,
                    filename,
                    "Transcribe solo este recorte histórico en español. Una línea por fila visible. Separa columnas por |, reduce las líneas de puntos a un solo punto y sustituye las comillas de repetición por ?. No completes otras partes de la tabla. No repitas símbolos. Conserva cada cifra, deja en blanco las celdas vacías. Sin comentarios.",
                )
            )
    return pages


# Physical verification on BVPB 146162, distinct from model transcriptions.
REVERSE = [67, 92, 94, 104, 144, 158, 168, 180]


def exhibits():
    from pathlib import Path
    import pandas as pd

    root = OUT / "transcripts"
    manifest = json.loads((root / "iberia_sources.json").read_text())[0]
    if (
        manifest["sha256"]
        != "d261148e1d866c3a8751ec8b1709ff0ddd1940cdbdbc18b59b4e65c6cd19a657"
        or sha(Path(manifest["path"])) != manifest["sha256"]
    ):
        raise ValueError("Recheck pagination for new scan")
    for name, page in [("es1847", 68), ("towers1847", 70)]:
        source = Path("research/validation") / (name + ".csv")
        f = pd.read_csv(source)
        if page == 68:
            if len(f) != 20 or f.lenticular_mark.sum() != 4:
                raise ValueError("Check 1847 light symbols")
            f["observed_status_year"] = 1847
            f["operating_claim"] = f.character_group.ne("unknown")
        else:
            costs = f.dropna(subset=["total_reales"])
            if (
                len(f) != 5
                or len(costs) != 4
                or not (costs.tower_reales + costs.lamp_reales)
                .eq(costs.total_reales)
                .all()
            ):
                raise ValueError("Check printed tower costs")
            f["height_residual_mm"] = (
                ((f.height_m - f.submerged_m - f.base_lantern_above_water_m) * 1000)
                .round()
                .astype(int)
            )
            f["height_mm"] = (1000 * f.height_m).round().astype(int)
            for col in (
                "diam_base_m",
                "diam_tide_m",
                "diam_tower_base_m",
                "diam_shaft_top_m",
            ):
                f[col + "m"] = (1000 * f[col]).round().astype("Int32")
        f["source_url"] = manifest["url"]
        f["attribution"] = manifest["attribution"]
        f["pdf_page"] = page
        f["printed_page"] = page - 1
        f["row"] = range(1, len(f) + 1)
        f["pdf_sha256"] = manifest["sha256"]
        f["table_sha256"] = sha(source)
        f["basis"] = "agent_visual_reading"
        f.to_parquet(root / (name + ".parquet"), index=False)
