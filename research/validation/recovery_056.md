# Revisión visual ciega · `recovery_056`

Lectura visual directa y ciega realizada **exclusivamente por un agente de IA** sobre las **614** miniaturas listadas en `data/raw/commons/recovery_056/targets.csv`, el **15 de diciembre de 2026** (08:36–09:04 UTC), aplicando las seis categorías definidas en [gallery.md](gallery.md). Las decisiones quedan congeladas en [recovery_056.csv](recovery_056.csv) con la misma secuencia exacta de claves `sha1`.

---

## 1. Integridad de descarga y verificación SHA-256

Las miniaturas (`data/raw/commons/recovery_056/<sha1>.img` y `<sha1>.img.meta.json`) fueron descargadas en serie por el proceso padre de adquisición (`_local/round56/fetch.log`, terminado en `614 done`, sin errores 429 ni interrupciones). Esta revisión no realizó ninguna llamada a la red, no redescargó ningún archivo, no intervino sobre la sesión de descarga ni modificó ningún fichero original.

- **Cobertura:** 614 de 614 objetivos presentes (0 ausentes, 614 `sha1` únicos, 614 `thumb_sha256` únicos).
- **Ventana de descarga (`fetched_utc` en `.meta.json`):** `2026-12-15T08:34:59.969916+00:00` a `2026-12-15T08:57:46.587210+00:00`.
- **Verificación criptográfica y de tamaño:** para los 614 archivos se calculó el SHA-256 sobre los **bytes originales** de `<sha1>.img` (antes de aplicar orientación EXIF) y se comparó con `sha256` y `bytes` de su `<sha1>.img.meta.json`. Resultado: **614/614 coincidencias exactas** (0 discrepancias de SHA-256, 0 discrepancias de bytes, 0 errores de decodificación).
- **Volumen y formato técnico:** 41.733.460 bytes totales; 608 JPEG y 6 PNG; modos PIL `RGB` (587), `L` (26) y `RGBA` (1); etiqueta EXIF `Orientation = 1` en los 614 archivos.

---

## 2. Protocolo de lectura ciega

1. **Cegamiento estricto:** no se consultaron predicciones de modelos, código de `pipeline/`, `gallery.csv`, rondas anteriores (`dated_alternatives.csv`, `recovery_053*`, `recovery_054*`), títulos/descripciones de Commons ni nombres de estación. Solo se inspeccionó un primer `.img.meta.json` al inicio para verificar las claves del esquema JSON (`sha256`, `bytes`, `fetched_utc`). En las hojas de contacto y ampliaciones cada imagen se mostró etiquetada únicamente por su índice secuencial `#001`–`#614` (orden exacto de `targets.csv`).
2. **Primera pasada (hojas de contacto):** conforme los bloques secuenciales quedaban completos en disco y con `.meta.json` válido, se generaron **26 hojas de contacto** (25 hojas completas de 24 imágenes y 1 final de 14) en cuadrícula de 4 columnas, con celdas de hasta 280 × 280 píxeles útiles preservando relación de aspecto sobre fondo gris neutro oscuro (`#222222`) y un marco exterior de 1 píxel (`#919191`) para distinguir con precisión bordes blancos, cielos quemados, marcos oscuros y recortes sin tapar ningún píxel de la miniatura. Se aplicó `ImageOps.exif_transpose` al renderizar (todos los ficheros tenían orientación 1). Se inspeccionaron visualmente las 614 imágenes una a una.
3. **Segunda pasada (ampliaciones directas):** todas las imágenes candidatas a `no_obvious_defect` y todas las dudosas o fronterizas (**205/614**, 33,4 %) se inspeccionaron ampliadas a resolución nativa o cercana a nativa (450 × 450 px en rejillas 3 × 2 o 500 × 500 px en rejillas 2 × 2; **43 láminas** de ampliación por lote). Incluye el **100 %** de las entradas finalmente clasificadas como `no_obvious_defect` (104/104).
4. **Tercera pasada (auditoría de consistencia cruzada):** al completar las 614 lecturas se reunieron lado a lado (400 × 400 px por celda, rejillas 3 × 3; **14 láminas** adicionales) las **108** candidatas iniciales a `no_obvious_defect` (12 láminas) y los **18** descartes ampliados más próximos al umbral (2 láminas) para armonizar escala, luz/bruma y ocultación de base entre lotes. Se ajustaron **4** decisiones fronterizas:
   - `#144` (`a7573a18ec854fb52f62aa22c445401b69ab7f7b`): `no_obvious_defect` → `reject_crop` (base inferior oculta tras loma rocosa y cactus, con leve inclinación).
   - `#424` (`21d59480772a720275673b9b387a9c9e425a7905`): `no_obvious_defect` → `reject_scale` (torre muy estrecha y pequeña en franja panorámica de bosque y agua).
   - `#451` (`a42d61a2fe4f224f3a92cd88dcd7182d9a6d5262`): `no_obvious_defect` → `reject_light` (iluminación plana, oscura y apagada por cielo cubierto gris denso y bruma).
   - `#525` (`4a4cdb70ba674960c3efee8a540e14701cb3ae21`): `no_obvious_defect` → `reject_scale` (estructura pequeña y distante sobre islote bajo en mar y cielo amplios).
5. **Control técnico sin heurísticas sustitutivas:** ninguna métrica automática sustituyó la lectura visual. Como comprobación final de errores de codificación se verificó que ninguna de las 26 miniaturas en modo `L` (escala de grises) figurara en `no_obvious_defect` (0 casos) y que el único PNG `RGBA` (`#148`) ya hubiera sido descartado visualmente (`reject_crop`).
6. **Entorno y temporales:** todo archivo auxiliar (script, JSON de trabajo, 26 hojas de contacto y 57 láminas de ampliación) se mantuvo exclusivamente dentro de `_local/blind_056/`, utilizando `/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python` (Pillow 13.0.0).

---

## 3. Recuentos y criterios aplicados

Se registra **una única razón principal** por archivo en [recovery_056.csv](recovery_056.csv) (`sha1,thumb_sha256,decision`).

| Decisión | Casos | % | Ampliadas | Criterio operativo principal |
|---|---:|---:|---:|---|
| `no_obvious_defect` | 104 | 16,94 % | 104 | Exterior diurno en color sin defecto evidente a esta escala; torre o ayuda principal íntegra, legible y a tamaño suficiente |
| `reject_scale` | 186 | 30,29 % | 25 | Sujeto lejano, pequeño o difícil de distinguir en la miniatura (panorámicas amplias, aéreas altas, torres diminutas) |
| `reject_crop` | 108 | 17,59 % | 37 | Corte u ocultación sustancial del edificio, la base o el remate (bordes del encuadre, árboles, muros, rocas, vallas densas, ángulos extremos o vista desde debajo que oculta la linterna) |
| `reject_subject` | 102 | 16,61 % | 8 | Sujeto inadecuado: planos arquitectónicos, interiores, primeros planos de lentes/lámparas/campanas/placas, retratos/corredores dominando el plano, réplicas/maquetas, pinturas/grabados, certificados, logotipos, buques o monumentos dominantes, casas sin torre ni linterna, sirena de niebla aislada (`#600`) o paisajes sin torre visible |
| `reject_light` | 102 | 16,61 % | 26 | Noche, crepúsculo, atardecer acusado, contraluz/silueta severa, subexposición/bruma o niebla acusada, o **falta de color** (blanco y negro, escala de grises y sepia de archivo, conforme a [gallery.md](gallery.md)) |
| `reject_quality` | 12 | 1,95 % | 5 | Postales antiguas con bordes/texto impresos o coloreadas a mano (`#171`, `#323`, `#413`), tarjeta estereoscópica (`#605`), póster enmarcado (`#598`), fecha sobreimpresa + borde + multitud (`#158`), dedo en el encuadre (`#223`), escaneos de película deteriorados/con dominante cian y rayas o motas (`#174`, `#411`, `#580`), cables aéreos densos cruzando torre y linterna (`#426`) y figura fantasma borrosa por larga exposición (`#501`) |
| **Total** | **614** | **100,00 %** | **205** | |

### Convenciones en casos fronterizos

- **Ayudas menores fijas:** siguiendo [gallery.md](gallery.md) (*«Una miniatura admitida puede seguir siendo una ayuda menor»*), se admitieron en `no_obvious_defect` balizas o luces fijas menores claramente fotografiadas, íntegras y sin defectos (p. ej., `#226` `4e727533cb`, `#353` `a1875b4276`, `#454` `fd542661c1`, `#506` `1ebb533db5`). En cambio, un rascacielos moderno de viviendas/hotel sin linterna ni rasgo reconocible de faro tras carpas (`#243` `432d0f36dc`) se descartó como `reject_subject` bajo lectura ciega puramente visual.
- **Elementos adyacentes o muros anexos:** se mantuvieron en `no_obvious_defect` tomas nítidas donde el elemento secundario no impide leer la torre (p. ej., `#296` `c7d6134794` con grúa izando una boya a la izquierda, `#370` `1cc8562f9c` con boya amarilla tumbada a la derecha, `#612` `2345d7d815` con una farola delgada curva delante sin tapar rasgos) y casos donde la torre principal es íntegra pero un muro perimetral o ala anexa continúa hasta el borde (`#238` `1918fb7887`, `#250` `07f0bc1e95`, `#381`, `#403`, `#468`, `#572`).
- **Desempate de múltiples defectos:** cuando coincidían varios defectos se registró el más primario o visible (p. ej., fotos nocturnas o en blanco y negro además lejanas o con marca de agua en `reject_light`; postales con bordes gruesos y rótulo en `reject_quality`; retratos históricos en `reject_subject`).
- **Contenido ajeno notable:** se descartaron como `reject_subject`, entre otros, un logotipo televisivo (`#586` `e4a5386d40`) y una ilustración/pintura de tres hombres desnudos en una playa frente a un faro (`#592` `d92d8d8f07`).

---

## 4. Limitaciones

- **Revisión exclusivamente por IA:** toda la lectura fue ejecutada por un único agente de IA en una sola sesión. **Carece de lectura humana**, de segundo revisor independiente y de medida de concordancia entre anotadores. No equivale a validación humana ni debe usarse para estimar precisión o calidad global de Wikimedia Commons.
- **Sesgo de selección:** `recovery_056` es un lote dirigido de recuperación; la proporción admitida (104/614; 16,94 %) no es extrapolable al resto del corpus ni constituye una evaluación poblacional del modelo de triaje.
- **Solo píxeles de miniatura (sin metadatos):** al no consultar títulos, descripciones ni nombres de estación, una imagen admitida como `no_obvious_defect` puede seguir correspondiendo a una ayuda menor, una torre distinta o sustituida, un edificio erróneo dentro de una categoría `P373`, una réplica visualmente convincente o presentar defectos solo visibles a mayor resolución. Asimismo, faros atípicos integrados en edificios convencionales pueden quedar descartados como `reject_subject`.
- **Etiqueta única y subjetividad editorial:** reducir varios defectos simultáneos a una sola causa oculta defectos secundarios, y los límites entre `no_obvious_defect` y `reject_scale`, `reject_crop` o `reject_light` (bruma, cielo cubierto apagado u ocultación parcial de la base) dependen del criterio editorial de la sesión.
- **Sin auditoría legal ni de atribución:** esta revisión no verifica licencias, autoría ni permisos de redistribución, que deben revisarse en los metadatos originales antes de cualquier publicación.

---

## 5. Huellas SHA-256

| Archivo / artefacto | Bytes | SHA-256 |
|---|---:|---|
| `data/raw/commons/recovery_056/targets.csv` | 57.425 | `b41a23b0b2a99b3906322f9471acfbc5e4763f1c931152d7ae07aea4895d1058` |
| `research/validation/gallery.md` (criterios de referencia) | 6.370 | `f878332ff6f88a134338c73d7bc61ec7857ab0cd8f50cbf912087c987f6f12ed` |
| `_local/round56/fetch.log` | 101 | `6512b4915fc107058902a85acfd2d20482bff67f31e244192fa3464a625f26d7` |
| 614 miniaturas `.img` (resumen ordenado `sha1 thumb_sha256\n`) | 41.733.460 | `77934fef5ae828fb25dbe1125daa1b73ec286b6c7408c9ba02efac1f32cd1c0a` |
| `research/validation/recovery_056.csv` | 73.733 | `4cfc9f2f2f4ebe55e688e91b227314eeeca18b693b6165d1fffc96ff555699c7` |

Los hashes SHA-256 individuales de los 614 ficheros `.img` figuran en la columna `thumb_sha256` de [recovery_056.csv](recovery_056.csv).
