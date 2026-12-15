# Control Visual Ciego de Siluetas Preseleccionadas (`outline_west`, N = 437)

> **Declaración obligatoria de autoría:** Esta auditoría visual ha sido realizada **íntegramente por un agente de IA, sin anotación ni revisión humana**. Los 437 veredictos de [`research/validation/outline_west.csv`](outline_west.csv) proceden exclusivamente de inspección visual directa sobre hojas de contacto y recortes ampliados a 1 px, sin heurísticas automáticas ni reutilización de etiquetas o puntuaciones previas. No constituye un estándar de referencia humano (*gold standard*) ni evalúa generalización.

---

## 1. Recuentos Finales (N = 437)

Las 437 claves SHA-1 únicas de [`research/validation/outline_west_sample.csv`](outline_west_sample.csv) (320 en `outline-02` y 117 en `outline-03`) contaban con miniatura legible (`data/raw/commons/thumbs/<sha1>.img`), máscara binaria (`.bin`) y metadatos dimensionales (`.json`) coherentes tras `ImageOps.exif_transpose`. No hubo ficheros ausentes ni corruptos (`0/437`).

| Etiqueta | Recuento | Proporción (%) | Verificadas con zoom (1 px) | Criterio aplicado (conservador) |
|---|---:|---:|---:|---|
| `complete` | **157** | **35,93 %** | 157 / 157 (100,0 %) | Silueta completa de la torre desde arranque estructural visible (suelo, roca, espigón plano o línea de agua) hasta coronación, sin edificios vecinos, fugas ni oclusiones significativas. |
| `partial` | **214** | **48,97 %** | 125 / 214 (58,4 %) | Máscara limpia sobre la torre pero incompleta: base oculta por edificios/tejados, muros, vallas, vegetación, dunas, rocas, vehículos, personas o barandillas; recorte de encuadre; o exclusión de la base estructural. |
| `wrong` | **66** | **15,10 %** | 64 / 66 (97,0 %) | Contaminación por edificios vecinos, porches laterales salientes, escaleras/rampas exteriores, bancos, cañones, vallas metálicas, bancos de roca, follaje o embarcaciones; casa-faro/cajón multipiso bajo linterna; objeto erróneo (torre metálica en `#411`, maqueta de madera en `#001`). En casos mixtos prevalece `wrong`. |
| `uncertain` | **0** | **0,00 %** | — | Todos los casos se resolvieron visualmente tras la ampliación a 1 px. |
| `missing` | **0** | **0,00 %** | — | Ninguna imagen o máscara ausente o ilegible. |
| **Total** | **437** | **100,00 %** | **346 / 437 (79,2 %)** | Orden exacto preservado de `outline_west_sample.csv`. |

---

## 2. Método de Inspección Ciega

1. **Aislamiento y decodificación exacta:** Solo se leyeron `outline_west_sample.csv`, las miniaturas `.img` orientadas con `ImageOps.exif_transpose(im).convert("RGB")` y las máscaras `.bin` decodificadas con `np.unpackbits(..., dtype=np.uint8, count=h*w).reshape(h, w)` usando exclusivamente `w, h` del `.json` adjunto (sin consultar `score`, `quality`, `box`, scripts del pipeline ni etiquetas previas). Todo material temporal se almacenó únicamente en `_local/outline_west/`.
2. **Pasada 1 (55 hojas de contacto, 437/437):** 8 siluetas por hoja con tres paneles paralelos: original EXIF, superposición con fondo atenuado y contorno exterior magenta de 2 px, y máscara binaria aislada con marco explícito.
3. **Pasada 2 (70 hojas de zoom a 1 px, 346/437 = 79,2 %):** Revisión ampliada en 4 paneles (contexto completo, recorte original, superposición con contorno exterior de 1 px y máscara aislada) de todos los candidatos `complete` y de todos los casos límite o sospechosos de fuga/oclusión.
4. **Pasada 3 (3 hojas de ultra-zoom de base, 15 casos límite):** Verificación adicional centrada en el arranque inferior de 15 casos fronterizos. Entre las pasadas de ampliación y la pasada 1 se refinaron **58 veredictos** (`complete → partial`: 27; `complete → wrong`: 17; `partial → wrong`: 9; `partial → complete`: 2; `wrong → complete`: 2; `wrong → partial`: 1), garantizando que el **100 % de las 157 etiquetas `complete`** y el **97 % de las 66 `wrong`** fueron auditadas con zoom a 1 px bajo las reglas conservadoras de [`research/validation/outline_review.md`](outline_review.md).
