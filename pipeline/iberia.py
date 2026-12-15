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
