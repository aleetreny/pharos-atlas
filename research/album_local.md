# `album_local` (v0.1.0) — Rescate fotográfico offline sobre la release `0.5.6`

> **Aviso obligatorio de alcance y estado:**
> - **Solo complemento visual:** `role = 'visual_complement_only'`, `is_hero = false`, `is_strict_hero = false`. Ningún registro sustituye ni entra en `data/processed/release/hybrid/hero_candidates.parquet` ni se presenta como *hero* estricta.
> - **Sin validación humana ni confirmación de identidad:** `human_validated = false`, `identity_confirmed = false`, `release_ready = false`. Todas las lecturas visuales (`ai_agent_vision`) y auditorías de vínculo (`ai_agent_metadata_audit`) proceden de revisión por IA sobre miniaturas locales (`<= 500 px`) de Wikimedia Commons.
> - **No apto para navegación** ni para certificar estado operativo, encendidos actuales o propiedad.
> - **100 % offline y determinista:** sin red, sin Modal GPU, sin subagentes, sin commits y sin cambios en `data/processed/release/` (`0.5.6`), `web/`, `pipeline/album/`, `research/validation/` ni `atlas_extra/`.
> - **Cero vetos editoriales levantados:** `prior_vetoes_lifted = 0`. Cero solapamiento por `sha1` o `thumb_sha256` con los vetos previos de `research/validation/*.csv`, `recovery_057_targets.csv`, `hero_candidates.parquet`, `shortlist.parquet`, `photo_extra/reviewed_all.parquet`, `atlas_extra/category_review.csv`, `atlas_extra/photo_options.json` (`distance_exclusions`) ni con las instantáneas congeladas en `pipeline/album_local/`.

---

## 1. Resumen ejecutivo

A partir de las miniaturas locales ya descargadas en `data/raw/commons/thumbs/` (`0.5.6`) y del universo congelado de **11.319 estaciones sin foto** (`pipeline/album_local/frozen_target_stations.csv`, instantánea de `14.612` luces totales: `3.185` con foto en `web/`, `108` con `context`/`archive` en `atlas_extra/photo_options.parquet` aún no mostradas en `web/`, y `11.319` objetivo), el cribado determinista (`pipeline/album_local/select.py`) partió de `2.540` filas de `triage.parquet` (`1.611` estaciones) y construyó la cola de **1.355 fotografías candidatas** (`1.116` estaciones únicas; `840` `P18` y `515` `P373`; `82.622.386` bytes de miniaturas verificadas por SHA-256).

Tras dos pasadas visuales cegadas y una auditoría de identidad foto/estación (`pipeline/album_local/decisions.csv` y `pipeline/album_local/link_audit.csv`), **`data/processed/album_local/available.parquet`** publica **760 estaciones únicas** (una foto por `station_id`, `count_id`, `sha1` y `thumb_sha256` únicos):

| Clasificación (`decision`) | `P18` directa | `P373` corroborada | Total | % de `760` |
|---|---:|---:|---:|---:|
| `exterior` | `85` | `21` | **`106`** | `13,95 %` |
| `context` | `333` | `88` | **`421`** | `55,39 %` |
| `archive` | `209` | `24` | **`233`** | `30,66 %` |
| **Total `available.parquet`** | **`627`** | **`133`** | **`760`** | **`100,00 %`** |

Impacto frente a la instantánea web congelada (`14.612` estaciones):

| Indicador | Estaciones | % de `14.612` |
|---|---:|---:|
| Base web congelada (`frozen_web_photo_stations.csv`) | `3.185` | `21,80 %` |
| + solo `exterior` de `album_local` (`+106`) | `3.291` | `22,52 %` |
| + todos los niveles de `album_local` (`+760`, excluyendo las `108` `context`/`archive` previas de `photo_options`) | `3.945` | `27,00 %` |
| + todos los niveles de `album_local` y las `108` `context`/`archive` previas de `photo_options` | `4.053` | `27,74 %` |
| Fracción cubierta del objetivo congelado (`760 / 11.319`) | — | `6,71 %` |
| Incremento relativo sobre `3.185` (`+760 / 3.185`) | — | `+23,86 %` |

Cobertura por subconjuntos de `station_assets`: `29` estaciones fechadas (`2` `exterior`, `4` `context`, `23` `archive`; `11` con `dated_first_light`, `21` con `dated_tower`), `284` con `example_light_id` (`44` `exterior`, `190` `context`, `50` `archive`) y `18` con `listed_example_light_id`.

---

## 2. Exclusiones y construcción de la cola (`1.355` filas)

Sobre las `2.540` filas de `hybrid/triage.parquet` en las `11.319` estaciones objetivo congeladas (`_local/album_local/input_manifest.json`):
- `854` filas excluidas por veto editorial previo (`632` estaciones).
- `331` filas excluidas por presencia previa sin veto en `data/processed/photo_extra/reviewed_all.parquet` (`306` descartes visuales, `17` ambiguas, `8` ya admitidas pero descartadas posteriormente por distancia en `atlas_extra/photo_options.json`).
- `0` filas en `recovery_057_targets.csv` (comprobado por `sha1`).
- `0` filas compartidas con `hero_candidates.parquet`, `shortlist.parquet`, `frozen_photo_options.csv` (`780` filas), `frozen_web_photo_stations.csv` (`3.185`), `frozen_web_credits.csv` (`3.185`) ni `pipeline/atlas_extra/category_review.csv`.
- `1.355` filas restantes en `pipeline/album_local/queue.csv` (`SHA-256 = a02751a05231c146ac12c559c1f010a914e90f4d5918f65ac22b6b27f1d6ca1a`), todas con `license_complete = true`, `fallback_p18 = false`, `code_conflict = false`, `count_default = true`, `has_coordinates = true`, un único `qid` en `commons.parquet ∪ commons_p373.parquet` y categoría Wikidata `P373` no compartida entre QIDs.

---

## 3. Revisión visual cegada y presupuesto de imágenes

La revisión visual se ejecutó en dos pasadas cegadas (solo se mostraba `review_id`, sin metadatos ni título):

1. **Preservación de la sesión previa (`P001`–`P600`):** se mantuvieron intactos los `600` votos de `pass1.json` (`E=84`, `C=271`, `A=95`, `K=139`, `R=11`). Los `461` votos definitivos (`E`/`C`/`A`/`R`) pasaron directamente a `decisions.csv`.
2. **Resto de pasada 1 (`P601`–`P840` y `C001`–`C515`, `755` miniaturas):** en lugar de abrir las hojas originales de `39 MB` (`_local/album_local/sheets/`, `300 px`, `quality=92`, `subsampling=0`), se renderizaron **31 hojas compactas** en `_local/album_local/sheets_sm/` (`5×5`, `180 px` por celda, JPEG `quality=65`, submuestreo `4:2:0`, `optimize=True`) con un total de **`3.764.668` bytes (`3,59 MB`)**.
3. **Pasada 2 — ampliación de todas las dudosas (`K`, `210` imágenes = `139` de `P001`–`P600` + `71` de `P601`–`C515`):** se renderizaron **14 hojas de zoom** en `_local/album_local/zoom/k_all/` (`4×4`, `320 px` por celda, JPEG `quality=62`, `4:2:0`, `optimize=True`) con un total de **`2.688.217` bytes (`2,56 MB`)**. Resolución: `A=11`, `C=91`, `R=108`, `E=0` (`0` `K` pendientes).
4. **Total de imágenes mostradas inline en la sesión:** **`6.452.885` bytes (`6,15 MB` en bruto; ~`8,21 MB` en base64)**, estrictamente por debajo del límite de `10 MB`, con **`0`** hojas originales de `39 MB` abiertas.
5. **Dos reclasificaciones documentadas tras cruce de metadatos (ambas fuera de `P001`–`P600`):**
   - `P757` (`File:USCGmareisland 1879print 75.jpg`): de `archive/vintage_photo` a `reject/reject_illustration_or_stamp` (grabado/lámina impresa de 1879, no fotografía).
   - `C293` (`File:Fanad, Irland, Bild 3.jpg`): de `archive/vintage_photo` a `context/monochrome_modern` (fotografía monocroma moderna `Own work` de `2018-08-04`).

Criterios de clasificación visual:
- `exterior` (`115` filas): vista exterior nítida, completa y reconocible sin obstrucciones graves, recortes, marcas de agua ni iluminación extrema.
- `context` (`524` filas): torre, baliza o casa-faro claramente reconocible sin calidad *hero* (`small_scale=250`, `station_complex=97`, `obstructed=65`, `backlight_weather=60`, `night_dusk_lit=28`, `partial_crop=22`, `monochrome_modern=2`).
- `archive` (`261` filas): fotografía histórica de archivo (`vintage_photo=244`) o postal fotográfica antigua (`vintage_postcard=17`) sin marcos de montaje excesivos ni collages multipágina.
- `reject` (`455` filas): escala ilegible (`reject_scale=238`), sujeto erróneo/interiores/placas/boyas/buques (`reject_subject=102`), dibujos/planos/grabados/mapas/sellos (`reject_illustration_or_stamp=60`), marcas de agua/fechas digitales/marcos gruesos (`reject_watermark_or_border=22`), baja calidad o daños graves (`reject_quality=18`), recortes inutilizables (`reject_crop=11`) o luz/filtro extremos (`reject_light=4`).

---

## 4. Auditoría de identidad (`P18` vs `P373`) y regla de desempate

Las `900` filas admitidas visualmente (`643` `P18` y `257` `P373`) se auditaron en `pipeline/album_local/link_audit.csv` sin usar nunca distancia sola:

| Origen | `p18_direct_verified` | `p18_direct_generic_title` | `p18_direct_mismatch_or_risk` | `p373_title_corroborated` | `p373_ambiguous_identity` | `not_evaluated_superseded_by_p18` | Total |
|---|---:|---:|---:|---:|---:|---:|---:|
| `P18` | `587` | `51` | `5` | `0` | `0` | `0` | `643` |
| `P373` | `0` | `0` | `0` | `142` | `62` | `53` | `257` |
| **Total** | **`587`** | **`51`** | **`5`** | **`142`** | **`62`** | **`53`** | **`900`** |

- **`P18` retenidas por contradicción/riesgo (`5` filas en `ambiguous_candidates.parquet`):** `P266` (restaurante de playa `Strand Restaurang`), `P634` (`Higuerote`, baliza de espigón en lugar del faro elevado de Cabo Codera), `P725` y `P731` (`Piazzetta di Lierna` / escalinata; la estación queda cubierta por `P081`), `P783` (casas de fareros `Captain Charlie's Station` sin la torre demolida de Cape Fear).
- **`P373` retenidas por ambigüedad (`62` filas en `ambiguous_candidates.parquet`):** categorías amplias regionales/de país (`C073` `Lighthouses in Sierra Leone`, `C135` `Lighthouses in Goa` —además foto de Panjim, no Betul—, `C158` `Lighthouses in Serifos`), categorías no faro (`C053` `Utö kvarn`, `C321` `Castello Arabo Normanno`), réplicas/reconstrucciones (`C040` Blakistone 2008, `C043` Olcott 2003, `C092` Roanoke Marshes 2004, `C391` réplica explícita de Roanoke River), ruina colapsada (`C100`), conflictos de nombre o edificios distintos (`C035`, `C075`, `C090`, `C105`, `C130`, `C150`, `C253`, `C296`, `C320`, `C353`), y títulos genéricos o solo de ciudad/isla sin corroborar el faro ni el desambiguador (`C008`, `C009`, `C018`, `C023`, `C036`, `C046`, `C055`, `C063`, `C065`, `C069`, `C077`, `C079`, `C085`, `C086`, `C093`, `C101`, `C119`, `C124`, `C127`, `C138`, `C148`, `C159`, `C160`, `C166`, `C180`, `C195`, `C200`, `C205`, `C206`, `C213`, `C216`, `C230`, `C232`, `C238`, `C251`, `C254`, `C255`, `C258`, `C260`, `C318`, `C439`, `C490`).
- **Partición final de las `1.355` filas (`publish_bucket`):** `available=760`, `alternate_not_selected=20`, `ambiguous_candidate=67` (`62` estaciones), `superseded_by_p18=53`, `rejected_visual=455`, `excluded_distance=0`.
- **Regla determinista de desempate (una fila por `station_id`):**
  1. `decision`: `exterior` (0) < `context` (1) < `archive` (2).
  2. `origin`: `P18` (0) < `P373` (1).
  3. `link_status`: `p18_direct_verified` (0) < `p18_direct_generic_title` (1) < `p373_title_corroborated` (2).
  4. `has_prior_nod`: `True` (0) < `False` (1) (`C001` de `recovery_054` y `C002` de `recovery_056`, marcadas `previously_queued = true`).
  5. `joint_score` descendente.
  6. `sha1` ascendente.
- **Ganadoras `P373` en la cohorte `C5_with_p18` (`6` estaciones):** `C415` (`Hendanes Lighthouse`, rescate tras rechazo visual de la `P18`) y `5` mejoras estrictas de nivel con coincidencia exacta de nombre en el título (`C367` Morgan Point `E` > `P532` `C`; `C440` Mouro `E` > `P425` `C`; `C396` Five Finger `C` > `P421` `A`; `C470` Liston Range Front `C` > `P742` `A`; `C482` Newport News Middle Ground `C` > `P403` `A`).

---

## 5. Diagnósticos espaciales, distancias y cautelas

- **Cobertura offline de coordenadas de cámara (`camera_gap_m`):** únicamente `1` de las `1.355` filas en cola tenía coordenadas offline (`P810`, `130,0 m` vía EXIF GPS), y fue descartada visualmente (`reject_subject`). Por tanto, **`0` de las `760` filas de `available.parquet` tienen `camera_gap_m` informado** (`camera_gap_m` es `null`; el filtro `<= 5.000 m` está activo en `build.py` y se aplicará si en una fase con red se cruzan coordenadas de Commons).
- **Duplicidades de coordenadas en `stations.parquet` (`0.5.6`) a `<= 50 m`:** son `count_id` distintos en la release `0.5.6` y fotografías `P18`/`P373` distintas y correctas para cada QID:
  - *Dentro de `available.parquet` (`4` pares):* `South Pass Range Lights` (`wd:Q25028596`) y `Ship Shoal Light` (`wd:Q7497938`) a `0,0 m` (coordenadas duplicadas en origen en Wikidata/`0.5.6`; fotos distintas `P033` y `P383`), `Lemwerder range lights` y `Lemwerder range front` (`0,0 m`, conjunto frente/posterior vs anterior), `Fort Wadsworth Light` y `Fort Tompkins Light` (`15,0 m`), `Stensö upper light` y `Långviken upper light` (`43,0 m`).
  - *Frente a estaciones ya servidas (`8` pares):* `lightship Kalbådagrund` vs `Kalbådagrund lighthouse` (`0,0 m`, buque-faro histórico reemplazado por el cajón), `old Ploumanac'h lighthouse` vs `Ploumanac'h lighthouse` (`2,0 m`), `Pumpkin Island Light` (`wd:Q7259852`) vs `Winter Harbor Light` (`wd:Q8026238`, `4,0 m`, error de coordenadas de origen en `0.5.6`; `P402` es Pumpkin Island), `Berne range lights` (`9,0 m`), `Stevns old lighthouse` (`16,0 m`), `Björn old lighthouse` (`20,0 m`), `São Miguel-o-Anjo` (`34,0 m`) y `New Kinnaird Head` (`40,0 m`).
- **Estaciones en aguas internacionales (`country` vacío):** `2` filas (`P605` `Finnish lion` y `C152` `Svenska Björn`).
- **Licencias y créditos (`760` filas):** todas las filas superan `license_ok`, `web_credit_ok_row` y la comprobación estricta sensible a mayúsculas de `web/tools/build_atlas.py`, conservando `Artist`, `Credit`, `Attribution` y `UsageTerms` verbatim y separados (`Restrictions = ""`). Distribución principal: `Public domain` (`247`), `CC BY-SA 3.0` (`198`), `CC BY-SA 4.0` (`123`), `CC BY-SA 2.0` (`73`), `CC BY 2.0` (`42`), `CC BY 3.0` (`27`), `CC0` (`13`), `CC BY 4.0` (`12`), otras versiones `CC BY`/`CC BY-SA` (`25`).
- **Principales países (`available.parquet`):** US (`181`), SE (`108`), GB (`50`), NO (`46`), FI (`32`), IT (`32`), ES (`26`), FR (`26`), CA (`23`), DE (`21`), RU (`15`), IE (`14`), AU (`12`), HR (`12`), JP (`11`), PT (`11`).
- **Tipos de sujeto (`subject_note`):** `tower` (`366`), `house` (`134`), `beacon` (`124`), `skeletal` (`45`), `caisson` (`41`), `building` (`19`, incluye iglesias-faro y el Hotel Maritim), `range` (`10`), `ruin` (`9`), `platform` (`3`), `lantern_crop` (`2`), `lightvessel` (`2`), `monument` (`2`), `postcard` (`2`), `bridge_light` (`1`).

---

## 6. Esquema de salida y reproducibilidad

`data/processed/album_local/available.parquet` usa exactamente las **35 columnas** de `atlas_extra/photo_options.parquet` (`PHOTO_OPTIONS_FIELDS` en `pipeline/album_local/common.py`), ordenadas por `station_id` ascendente, con compresión `zstd` nivel 6 y compatibilidad directa en DuckDB.

Artefactos generados en `data/processed/album_local/` (fuera de Git, con `SHA256SUMS` y `manifest.json` deterministas):
- `available.parquet` (`760` filas, `201.511` bytes)
- `ambiguous_candidates.parquet` (`67` filas, `73.094` bytes)
- `reviewed_all.parquet` (`1.355` filas, `471.081` bytes)
- `summary.json` (`16.635` bytes), `manifest.json` (`3.234` bytes), `NOTICE.txt` (`2.471` bytes), `SHA256SUMS` (`502` bytes).

Decisiones persistidas en Git (`pipeline/album_local/`): `queue.csv`, `decisions.csv`, `link_audit.csv`, las 4 instantáneas congeladas (`frozen_*.csv`), `common.py`, `select.py`, `sheets.py`, `build.py` y `test_album_local.py`.

Comandos de verificación offline:

```bash
/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.album_local.build
/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m unittest -v pipeline.album_local.test_album_local
(cd data/processed/album_local && shasum -a 256 -c SHA256SUMS)
```
