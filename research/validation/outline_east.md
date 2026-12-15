# Control visual de siluetas preseleccionadas (`outline_east`, N = 437)

> **Declaración obligatoria de autoría:** Esta auditoría ha sido realizada **exclusivamente por un agente revisor de IA, sin anotación humana**. Los 437 veredictos de [`research/validation/outline_east.csv`](outline_east.csv) provienen de inspección visual directa y conservadora; no constituyen un patrón oro anotado por humanos ni evalúan generalización fuera de esta muestra preseleccionada.

## 1. Recuentos finales (N = 437)

Las 437 claves únicas de [`research/validation/outline_east_sample.csv`](outline_east_sample.csv) (325 de `outline-02` y 112 de `outline-03`) contaban con miniatura legible (`data/raw/commons/thumbs/<sha1>.img`), JSON con dimensiones `w`/`h` consistentes tras `ImageOps.exif_transpose` y máscara binaria válida (`data/processed/profiles/<job>/<sha1>.bin`). No faltó ni falló ningún archivo (`0/437`).

| Veredicto | Recuento | Proporción | Revisión ampliada a 1 px | Criterio aplicado (conservador) |
|---|---:|---:|---:|---|
| `complete` | **155** | **35,47 %** | 155 / 155 (100,0 %) | Silueta íntegra desde la base estructural visible (suelo, roca, muelle plano o línea de agua) hasta la coronación, sin edificios vecinos, fugas ni recortes/oclusiones relevantes. |
| `partial` | **217** | **49,66 %** | 217 / 217 (100,0 %) | Máscara ceñida a la torre sin contaminación externa, pero incompleta por base integrada en edificios/cubiertas, muros/vallas/bancos/árboles/personas/rocas en primer plano, pedestal integral excluido o recorte de encuadre. |
| `wrong` | **65** | **14,87 %** | 65 / 65 (100,0 %) | Fuga a edificios/anexos/porches salientes, cubiertas, muros de contención, muelles/aceras, escaleras exteriores, vallas/monumentos o follaje; casas-cajón multipiso dominantes; objeto erróneo segmentado (`#008`, `#085`, `#094`); o gráfico no fotográfico (sello postal `#020`). |
| `uncertain` | **0** | **0,00 %** | — | Todos los casos lejanos o límite quedaron resueltos con ampliación a 1 px. |
| `missing` | **0** | **0,00 %** | — | Ninguna imagen o máscara ausente o ilegible. |
| **Total** | **437** | **100,00 %** | **437 / 437 (100,0 %)** | Orden exacto preservado de `outline_east_sample.csv`. |

## 2. Método de inspección visual

1. **Aislamiento y no reutilización:** No se consultaron scripts del pipeline, puntuaciones (`score`/`quality`), predicciones ni veredictos previos; del JSON adjunto solo se leyeron `w` y `h`, y en las hojas visuales se ocultó el campo `job`. No se empleó ninguna heurística sustitutiva ni métrica automática. Todos los temporales se alojaron en `_local/outline_east/`.
2. **Decodificación exacta:** Cada miniatura se orientó con `ImageOps.exif_transpose(im).convert("RGB")` y cada `.bin` se decodificó mediante `np.unpackbits(..., count=h*w).reshape(h, w)`.
3. **Doble pasada visual completa (437/437 a 1 px):**
   - **Pasada 1:** 55 hojas de contacto (8 elementos por hoja) mostrando imagen original, superposición con fondo atenuado y contorno exterior magenta de 2 px, y máscara binaria aislada.
   - **Pasada 2 (ampliación a 1 px):** 110 hojas ampliadas de 4 paneles (`Original completo | Recorte original | Superposición magenta a 1 px | Máscara aislada`) cubriendo primero las 356 candidatas `complete` y casos límite (89 hojas) y después los 81 casos restantes (21 hojas) hasta completar el **100 % (437/437)**. La inspección a 1 px refinó 68 veredictos respecto a la Pasada 1 (`complete → partial`: 32; `complete → wrong`: 14; `partial → wrong`: 14; `partial → complete`: 7; `wrong → partial`: 1).
4. **Reglas conservadoras y precedencia:** Siguiendo [`outline_review.md`](outline_review.md), ante simultaneidad de oclusión/recorte y contaminación externa (fugas a cubiertas, muros, muelles, porches salientes o follaje) prevaleció `wrong` sobre `partial`. Se toleraron en `complete` cercados finos transparentes sin ocultar la base, antenas/banderas en cúpula, cubiertas de acceso enrasadas y cascos exteriores llenos de torres metálicas en celosía limpias de zapatas a linterna.
