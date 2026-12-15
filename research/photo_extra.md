# `photo_extra` (v0.1.0) — Capa de complemento visual local sobre la release `0.5.6`

Este informe cubre la selección local previa al contraste geográfico. Para la unión con Commons, los nueve descartes por distancia y el recuento final por estación, consultar el [informe del atlas](atlas_extra.md#2-registro-visual-independiente).

> **Aviso obligatorio de alcance y estado:**
> - **Solo complemento visual:** `role = 'visual_complement_only'`, `is_strict_hero = false`. Ningún registro puede incorporarse a `data/processed/release/hybrid/hero_candidates.parquet` ni presentarse como foto principal (*hero* estricta).
> - **Sin validación humana:** `human_validated = false`, `release_ready = false`. Todas las lecturas visuales (`ai_agent_vision`) y auditorías de vínculo foto/estación (`ai_agent_metadata_audit`) proceden de un único agente de IA sobre miniaturas locales (`<= 500 px`).
> - **No apto para navegación** ni para certificar estado operativo, encendidos o propiedad.
> - **100 % offline y determinista:** cero red, cero Modal GPU, cero compras, cero subagentes, cero commits, cero solapamiento con `recovery_057` y cero modificaciones sobre `data/processed/release/` (`0.5.6`), `web/`, `research/validation/` o el pipeline base.
> - **Cero vetos editoriales levantados:** `prior_vetoes_lifted = 0`. Ningún archivo con voto negativo previo en las 10 tablas de `research/validation/` (ni ningún duplicado por `thumb_sha256`) entra en `available.parquet` ni en `ambiguous_candidates.parquet`.

---

## 1. Resumen ejecutivo

A partir de las miniaturas locales ya descargadas en `data/raw/commons/thumbs/` (`7.848` archivos `.img`: `7.660` filas en `release/hybrid/triage.parquet` más `188` archivos `excluded_after_encoding` fuera de alcance, de los cuales `163` son `excluded_ambiguous_encoded`), se seleccionaron **1.086 filas** (`1.075` sin veto previo + `11` vetadas previas en `fallback_p18`) correspondientes a **978 estaciones únicas** del universo de mapa de la release `0.5.6` (`count_default = true AND has_coordinates = true`, `N = 14.744`), todas sin *hero* estricta previa.

Tras tres pasadas encadenadas (hojas de contacto cegadas -> ampliación `450×450 px` del 100 % de `keep+check` -> auditoría explícita de vínculo foto/estación):

| Indicador (universo mapa: `14.744` estaciones) | Estaciones | % del mapa | Variación |
|---|---:|---:|---|
| Base `0.5.6`: *hero* estrictas (`hero_candidates.parquet` en mapa) | `2.515` | `17,06 %` | referencia |
| Base `0.5.6`: `fallback_p18` sin curar en mapa (de `314` totales) | `277` | `1,88 %` | referencia |
| Base `0.5.6`: *hero* + `fallback_p18` sin curar | `2.792` | `18,94 %` | referencia |
| **`available.parquet` — total complementario** | **`617`** | **`4,18 %`** | `+24,53 %` sobre `2.515` |
| — de ellas: `fallback_p18_visually_validated` (ya existía en `0.5.6`) | `123` | `0,83 %` | `44,40 %` de `277` (`46,24 %` de `266` sin veto) |
| — de ellas: `new_p18_direct` (ganancia realmente nueva) | `443` | `3,00 %` | sin *hero* ni `fallback_p18` |
| — de ellas: `new_p373_title_corroborated` (ganancia realmente nueva) | `51` | `0,35 %` | `P373` de categoría no compartida + título corroborado |
| — **subtotal ganancia realmente nueva (`is_truly_new_station`)** | **`494`** | **`3,35 %`** | `+19,64 %` sobre `2.515` / `+17,69 %` sobre `2.792` |
| Combinado recomendado: *hero* (`2.515`) + `available.parquet` (`617`) | **`3.132`** | **`21,24 %`** | `+617` vs `2.515`; **`+340` neto** vs `2.792` (retira `154` `fallback_p18` vetadas/rechazadas/ambiguas) |
| Combinado vínculo estricto (`p18_direct_verified` + `p373_title_corroborated`: `577`) | `3.092` | `20,97 %` | excluye `40` `p18_direct_generic_title` (`4` fallback + `36` nuevas) |
| Combinado aditivo *solo* con nuevas sobre `2.792` (no recomendado) | `3.286` | `22,29 %` | retendría `11` vetadas previas y `136` rechazadas visuales |
| **`ambiguous_candidates.parquet` (separada, no mostrar automáticamente)** | **`20`** | — | `7` `fallback_p18` + `3` nuevas `P18` + `10` nuevas `P373` |

*Nota sobre `314` vs `277` `fallback_p18` en `0.5.6`:* las `37` filas restantes quedan fuera del universo de mapa pedido (`count_default = true AND has_coordinates = true`). El archivo `data/processed/photo_extra/` ocupa **773.623 bytes** en total (sin binarios de imagen) y es reproducible byte a byte.

---

## 2. Universo de entrada, registro de vetos y definición de cohortes

### 2.1 Por qué existía margen local de alto rendimiento

La inspección de `pipeline/release.py`, `pipeline/encyclopedia.py` y `pipeline/paired.py` mostró tres cuellos de botella en la `0.5.6` que explican la recuperación sin descargar ni una imagen nueva:

1. **Etiqueta SigLIP 2 `top = 8`:** `stage_triage` restringió `fallback_p18` a `top == 0`, aunque `encyclopedia.py` ya permitía `top == 8` (*a buoy or small marine beacon*) para *heroes*. Muchos faros reales costeros o en escollera caían en `top = 8`: **`342` de las `617` filas** de `available.parquet` tienen `siglip_top = 8` (`274` tienen `siglip_top = 0`, y `1` —`L058`, *Ilfracombe Lighthouse*, `St Nicholas Chapel, Ilfracombe.jpg`— tiene `siglip_top = 5`).
2. **Falsos negativos de `multichromatic()`:** el umbral de covarianza (`eigvalsh(cov) > 4.0`) marcó como `chromatic = false` numerosas fotos en color real con cielo cubierto o torres blancas. **`157` de las `617` filas** de `available.parquet` rescatan `chromatic_pipeline = false` (verificadas visualmente como color diurno, nunca gris ni sepia).
3. **Reseñadas previas (`B1`/`B2`):** `140` `P18` en `triage_development`/`photo_review`/`fine_review` (`B1`) y `61` `P18` en `blind_pairs` (`B2`) ya tenían votos previos positivos (`exterior_candidate = 1`, `visibly_monochrome = 0`, y `colour_evident = 1` en `B2`), pero quedaban fuera por `joint_score < 0.80`, `chromatic = false` o la exclusión `~reviewed` de `fallback_p18`.

### 2.2 Registro completo de vetos editoriales previos (`prior_vetoes_lifted = 0`)

`pipeline/photo_extra/common.py:load_prior_vetoes()` une todo voto negativo en las **10 tablas** de `research/validation/` (más `blind_pairs.csv` como puente de claves y `recovery_057_targets.csv` como lista de exclusión):

- `gallery.csv`, `dated_alternatives.csv`, `recovery_053.csv`, `recovery_054.csv`, `recovery_056.csv`: `decision != 'no_obvious_defect'`.
- `triage_development.csv`, `photo_review.csv`, `fine_review.csv`: `exterior_candidate == 0` o `visibly_monochrome == 1`.
- `blind_photo.csv` (unida por `blind_pairs.photo_id == case`): `exterior_candidate == 0` o `visibly_monochrome == 1`.
- `blind_tint.csv` (unida por `blind_pairs.tint_id == case`): `colour_evident == 0`.

Resultado: **`1.448` `sha1` vetados distintos** globalmente (`1.337` presentes entre las `4.275` filas de `triage.parquet` de estaciones de mapa sin *hero*, que cubren `2.376` estaciones únicas). La comprobación se ejecuta tanto por `sha1` como por `thumb_sha256` en disco (`0` fugas por duplicado binario). `recovery_057_targets.csv` (`548` filas) tiene **`0` solapamientos** con `triage.parquet` y con `data/raw/commons/thumbs/`.

### 2.3 Nueve cohortes deterministas y disjuntas (`pipeline/photo_extra/select.py`)

Partiendo de `2.497` filas sin veto en estaciones realmente nuevas (`1.773` estaciones únicas, ni *hero* ni `fallback_p18`) más las `277` filas `fallback_p18` en mapa, `select.py` construyó `pipeline/photo_extra/queue.csv` (**1.086 filas**, **978 estaciones únicas**, `74.600.111` bytes en miniaturas locales), ordenando cada bloque por `(joint_score DESC, sha1 ASC)` y verificando `SHA-256` y tamaño en disco frente a `.img.meta.json`:

| Cohorte | Prefijo | Regla determinista | Filas | Estaciones |
|---|---|---|---:|---:|
| `A_fallback_p18` | `A` | Las `277` `fallback_p18 = true` en mapa (`266` sin veto + `11` vetadas en `blind_pairs`, mostradas con borde rojo `[VETO]` y bloqueadas de publicación) | `277` | `277` |
| `B1_p18_reviewed_pass` | `B` | `P18` nuevas sin veto con `reviewed = true` (`ext=1 & mono=0`), 1/estación | `140` | `140` |
| `B2_p18_blind_pass` | `L` | `P18` nuevas sin veto en `blind_pairs` con `ext=1 & mono=0 & colour_evident=1`, 1/estación | `61` | `61` |
| `C1_p18_top8_ge50` | `C` | `P18` nuevas sin veto, `chromatic = true`, `top = 8`, `joint_score >= 0.50`, 1/estación | `215` | `215` |
| `C2_p18_top8_30_50` | `M` | `P18` nuevas sin veto, `chromatic = true`, `top = 8`, `0.30 <= joint_score < 0.50`, 1/estación | `92` | `92` |
| `D_p18_dated_rem` | `D` | `P18` nuevas sin veto restantes en estaciones fechadas (`dated_first_light \| dated_tower`), excluyendo `pil_mode == 'L'`, 1/estación | `34` | `34` |
| `E_p18_chromF_top0_ge80` | `E` | `P18` nuevas sin veto restantes, `chromatic = false`, `top = 0`, `joint_score >= 0.80`, excluyendo `pil_mode == 'L'`, 1/estación | `82` | `82` |
| `F_p373_prior_nod` | `F` | `P373` nuevas sin veto con voto previo `no_obvious_defect` (`dated_alternatives`/`recovery_053`/`054`/`056`), excluyendo `pil_mode == 'L'` | `114` | `97` |
| `G_p373_top0_ge60` | `G` | `P373` nuevas sin veto fuera de `F`, `chromatic = true`, `top = 0`, `joint_score >= 0.60`, 1 mejor/estación | `71` | `71` |

*Exclusiones deterministas `pil_mode == 'L'` (1 canal, incapaces de codificar color):*
- `D_p18_dated_rem`: `57` candidatas (`57` estaciones) -> `23` `L` excluidas (`23` estaciones) -> `34` en cola.
- `E_p18_chromF_top0_ge80`: `122` candidatas (`120` estaciones) -> `38` `L` excluidas (`38` estaciones) -> `84` filas (`82` estaciones únicas; `wd:Q124043099` y `wd:Q13518338` tenían 2 `P18` cada una, deduplicadas a `82`).
- `F_p373_prior_nod`: `114` candidatas (`97` estaciones) -> `0` `L` excluidas -> `114` en cola.
- Unión de `sha1` `L` distintos omitidos en `D`/`E`/`F`: **`58`** (`3` filas `L` fechadas coincidían en `D` y `E`).

*Bolsa local restante sin encolar (sin veto, estaciones realmente nuevas):* **`1.688` filas** (`1.370` estaciones únicas; `1.433` filas en `1.147` estaciones que siguen sin foto ni candidatura ambigua tras esta ronda): `930` `P18` (`913` estaciones: `95` `chrom0_top0`, `99` `chrom0_top8` con `joint_score >= 0.80`, `219` `chrom0_top8` con `joint_score < 0.80`, `288` `chrom1_top8` con `joint_score < 0.30`, `229` otros `top`) y `758` `P373` (`659` estaciones: `63` `chrom1_top0` con `joint_score < 0.60`, `4` segundas fotos `chrom1_top0` con `joint_score >= 0.60`, `433` `top = 8`, `258` otras).

---

## 3. Protocolo de revisión en tres pasadas

Ninguna decisión visual usa heurísticas sustitutivas ni metadatos de texto para aprobar imágenes: las etiquetas se aplicaron por visión directa de agente y se congelaron en `pipeline/photo_extra/decisions.csv` y `pipeline/photo_extra/link_audit.csv`.

1. **Pasada 1 — Hojas de contacto cegadas (`pipeline/photo_extra/sheets.py` -> `_local/photo_extra/sheets/`):** **48 hojas** `4×6` (`280×280 px` por celda, fondo `#242424`, sin recorte, transposición EXIF aplicada, sin títulos, países ni puntuaciones; solo `review_id` y borde rojo `[VETO]` en las `11` vetadas previas). Se inspeccionaron **1.086 / 1.086** imágenes: `466` `keep`, `396` `check`, `87` `rc` (`reject_crop`), `79` `rs` (`reject_scale`), `39` `rl` (`reject_light`, incluyendo B/N y sepia), `12` `rj` (`reject_subject`), `7` `rq` (`reject_quality`).
2. **Pasada 2 — Ampliación obligatoria (`_local/photo_extra/zoom/`):** el **100 % de las `862` imágenes `keep + check`** se renderizó a `450×450 px` en **72 hojas** `4×3` (`59` en `zoom/p18/` con `706` imágenes; `13` en `zoom/p373/` con `156` imágenes) y se inspeccionó íntegramente. Todas las `466` `keep` se confirmaron (`0` revocaciones); de las `396` `check`, `237` pasaron a `no_obvious_defect` y **`159` (`40,15 %`) fueron rechazadas** al inspeccionar en grande.
3. **Pasada 3 — Auditoría de vínculo foto/estación (`pipeline/photo_extra/link_audit.csv`):** se auditaron todas las **`703`** filas `no_obvious_defect` (reemplazando `57` `P373` como `not_evaluated_superseded_by_p18` porque su estación ya tenía una `P18` limpia):
   - **`576` `P18` auditadas:** `526` `p18_direct_verified`, `40` `p18_direct_generic_title` (título genérico o solo ciudad, sin conflicto), `10` `p18_direct_mismatch_or_risk` (réplica, reconstrucción, colapso, enfilación contraria o nombre conflictivo -> `ambiguous_candidates.parquet`).
   - **`70` `P373` no cubiertas por `P18`:** `56` `p373_title_corroborated` (en `51` estaciones únicas; `100 %` con categoría Wikidata `P373` no compartida con otro QID y un único QID en `commons.parquet` + `commons_p373.parquet`), `14` `p373_ambiguous_identity` (`10` en estaciones sin otra `P373` corroborada -> `ambiguous_candidates.parquet`; `4` desplazadas por otra `P373` corroborada de la misma estación: `F073` -> `F023`, `F085` -> `G065`, `F090` -> `F108`, `F096` -> `F101`).

### 3.1 Matriz Pasada 1 -> Pasada 2 (`N = 1.086`)

| Pasada 1 \ Final | `no_obvious_defect` | `reject_crop` | `reject_scale` | `reject_light` | `reject_quality` | `reject_subject` | Total |
|---|---:|---:|---:|---:|---:|---:|---:|
| `keep` | `466` | `0` | `0` | `0` | `0` | `0` | `466` |
| `check` | `237` | `82` | `42` | `19` | `10` | `6` | `396` |
| `rc` | `0` | `87` | `0` | `0` | `0` | `0` | `87` |
| `rs` | `0` | `0` | `79` | `0` | `0` | `0` | `79` |
| `rl` | `0` | `0` | `0` | `39` | `0` | `0` | `39` |
| `rq` | `0` | `0` | `0` | `0` | `7` | `0` | `7` |
| `rj` | `0` | `0` | `0` | `0` | `0` | `12` | `12` |
| **Total** | **`703`** | **`169`** | **`121`** | **`58`** | **`17`** | **`18`** | **`1.086`** |

### 3.2 Resultados por cohorte

| Cohorte | En cola | Vetos prev. | Zoom | `nod` | `rc` | `rs` | `rl` | `rq` | `rj` | `available` | `ambiguous` | `superseded` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `A_fallback_p18` | `277` | `11` | `188` | `130` | `96` | `26` | `13` | `5` | `7` | `123` | `7` | `0` |
| `B1_p18_reviewed_pass` | `140` | `0` | `138` | `119` | `7` | `7` | `7` | `0` | `0` | `118` | `1` | `0` |
| `B2_p18_blind_pass` | `61` | `0` | `61` | `54` | `4` | `3` | `0` | `0` | `0` | `54` | `0` | `0` |
| `C1_p18_top8_ge50` | `215` | `0` | `177` | `154` | `10` | `35` | `7` | `6` | `3` | `154` | `0` | `0` |
| `C2_p18_top8_30_50` | `92` | `0` | `58` | `46` | `6` | `29` | `5` | `3` | `3` | `44` | `2` | `0` |
| `D_p18_dated_rem` | `34` | `0` | `20` | `16` | `5` | `6` | `6` | `1` | `0` | `16` | `0` | `0` |
| `E_p18_chromF_top0_ge80` | `82` | `0` | `64` | `57` | `10` | `3` | `10` | `2` | `0` | `57` | `0` | `0` |
| `F_p373_prior_nod` | `114` | `0` | `111` | `99` | `3` | `10` | `1` | `0` | `1` | `35` | `4` | `60` |
| `G_p373_top0_ge60` | `71` | `0` | `45` | `28` | `28` | `2` | `9` | `0` | `4` | `16` | `6` | `6` |
| **Total** | **`1.086`** | **`11`** | **`862`** | **`703`** | **`169`** | **`121`** | **`58`** | **`17`** | **`18`** | **`617`** | **`20`** | **`66`** |

*Partición exacta de `publish_bucket` en `reviewed_all.parquet` (`1.086` filas):* `available = 617`, `ambiguous_candidate = 20`, `prior_veto_excluded = 11`, `rejected_visual = 372`, `superseded_by_station_winner = 66` (`57` `not_evaluated_superseded_by_p18` + `5` empates `p373_title_corroborated` perdidos + `4` `p373_ambiguous_identity` en estaciones ganadas por otra `P373` corroborada).

*Regla de desempate (1 foto/estación en `available.parquet`):* (1) `P18` antes que `P373`, (2) solo `p373_title_corroborated` con `wikidata_p373_any_shared = false` para `P373`, (3) `has_prior_nod = true` antes que `false`, (4) `joint_score DESC`, (5) `sha1 ASC`. Los `5` empates corroborados `P373` resueltos fueron: `F059 -> F003` (*Roche's Point*), `F067 -> F036` (*Peter Island*), `F074 -> F045` (*Keldsnor*), `F112 -> F076` (*Helsinki*), `G032 -> F047` (*Mãe Luiza*).

---

## 4. Métricas de ganancia y desgloses (`available.parquet`, `N = 617`)

### 4.1 Subconjuntos clave del universo de mapa

| Subconjunto | Universo | `0.5.6` hero | `0.5.6` `fallback_p18` | `fallback_p18` validadas | Nuevas `P18` | Nuevas `P373` | Total nuevas | Hero + `available` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Todas las estaciones de mapa | `14.744` | `2.515` (`17,06 %`) | `277` | `123` | `443` | `51` | `494` | `3.132` (`21,24 %`) |
| `dated_first_light` | `210` | `125` (`59,52 %`) | `7` | `5` | `19` | `7` | `26` | `156` (`74,29 %`) |
| `dated_tower` | `199` | `110` (`55,28 %`) | `2` | `1` | `19` | `5` | `24` | `135` (`67,84 %`) |
| `dated_first_light \| dated_tower` | `394` | `227` (`57,61 %`) | `8` | `5` | `37` | `12` | `49` | `281` (`71,32 %`) |
| `dated_fresnel` | `18` | `16` (`88,89 %`) | `0` | `0` | `0` | `0` | `0` | `16` (`88,89 %`) |
| `has_example_light` | `8.201` | `1.256` (`15,32 %`) | `122` | `52` | `234` | `38` | `272` | `1.580` (`19,27 %`) |
| `has_listed_example_light` | `334` | `108` (`32,34 %`) | `7` | `4` | `16` | `5` | `21` | `133` (`39,82 %`) |

### 4.2 Disposición de las `277` `fallback_p18` en mapa (`A_fallback_p18`)

- **`123` (`44,40 %` de `277`; `46,24 %` de `266` sin veto)** publicadas en `available.parquet` (`119` `p18_direct_verified`, `4` `p18_direct_generic_title`).
- **`7`** retenidas en `ambiguous_candidates.parquet` (`A046`, `A075`, `A082`, `A121`, `A143`, `A169`, `A189`).
- **`11`** excluidas por **veto editorial previo** en `blind_pairs` (de `36` `fallback_p18` presentes en `blind_pairs`; las `11` también fueron rechazadas de forma independiente en Pasada 1): `A014`, `A110`, `A142`, `A182`, `A206`, `A236`, `A243`, `A244`, `A248`, `A251` (`blind_photo:exterior_candidate=0`) y `A164` (*Cape San Juan Light*, `File:Las Cabezas de San Juan Lighthouse2.jpg`, `blind_tint:colour_evident=0`).
- **`136`** sin veto rechazadas visualmente: `92` `reject_crop`, `22` `reject_scale`, `12` `reject_light`, `5` `reject_quality`, `5` `reject_subject`.

### 4.3 Cruce `gain_class × link_status`, `subject_note`, geografía, licencias y solapamientos

- **`gain_class × link_status` (`617`):**
  - `fallback_p18_visually_validated`: `119` `p18_direct_verified`, `4` `p18_direct_generic_title`.
  - `new_p18_direct`: `407` `p18_direct_verified`, `36` `p18_direct_generic_title`.
  - `new_p373_title_corroborated`: `51` `p373_title_corroborated`.
- **`subject_note` (`617`):** `tower = 328`, `house = 112`, `beacon = 99`, `caisson = 38`, `skeletal = 19`, `ruin = 13`, `monument = 6`, `range = 2`. Las `13` ruinas y `6` monumentos (p. ej. *Dubris Pharos*, *St Catherine's Oratory*, *Titanic Memorial*, *Scott Memorial*, *Vittoria Light*) corresponden a estaciones `count_default = true` de la propia `0.5.6` y quedan etiquetadas explícitamente para filtrado opcional.
- **Geografía (`617` en `54` países no nulos, `0` nulos):** Europa `400`, Norteamérica `124`, Asia `46`, África `18`, Oceanía `14`, Sudamérica `14`, mares abiertos `1`. Top 10 países (total / nuevas): `SE` (`89`/`85`), `US` (`84`/`58`), `GB` (`65`/`54`), `FR` (`44`/`39`), `IT` (`31`/`23`), `CA` (`31`/`25`), `ES` (`26`/`20`), `DE` (`24`/`16`), `FI` (`17`/`15`), `NO` (`17`/`16`). El código ISO-2 de Namibia (`NA`) se preserva como cadena literal (no `NULL`, verificado en `wd:Q13035757`).
- **Licencias (`LicenseShortName`, `100 %` `license_complete = true`, `0` restricciones):** `CC BY-SA 3.0` (`235`), `CC BY-SA 4.0` (`145`), `CC BY-SA 2.0` (`77`), `Public domain` (`41`), `CC BY 3.0` (`39`), `CC BY 2.0` (`37`), `CC0` (`11`), `CC BY-SA 2.5` (`7`), `CC BY 4.0` (`6`), `CC BY 2.5` (`5`), `CC BY-SA 3.0 de` (`4`), `CC BY-SA 2.0 de` (`2`), `CC BY-SA 3.0 ee` (`2`), y `1` cada una de `CC BY-SA 1.0`, `2.1 jp`, `3.0 br`, `3.0 gr`, `3.0 no`, `3.0 pl`.
- **Solapamiento con conjuntos de evaluación previos:** `in_blind_pairs = true` en `69` filas de `available.parquet` (`15` en `A_fallback_p18`, `54` en `B2_p18_blind_pass`) y `2` en `ambiguous_candidates.parquet`; `development = true` en `10` filas de `available.parquet` (todas en `B1_p18_reviewed_pass`) y `0` en `ambiguous_candidates.parquet`.

### 4.4 Notas forenses (duplicado hermano, miniaturas pequeñas y rechazos ilustrativos)

- **Par hermano Wisłoujście (`1,82 m`):** `wd:Q28374562` (*Wisłoujście Lighthouse*, `A189`, archivo mal titulado `File:Fort CARRE.jpg`) y `wd:Q1409002` (*Wisłoujście Fortress*, `A245`) son dos estaciones distintas `count_default = true` en `0.5.6` separadas `1,82 m`. `A189` se apartó a `ambiguous_candidates.parquet`; `A245` permanece en `available.parquet` con nota explícita en `link_note`. Dentro de `available.parquet`, `0` pares quedan a `< 150 m`; el par más cercano es `Colombo Lighthouse` (`L014`) y `Old Colombo Lighthouse` (`A047`) a `278,74 m` (dos torres distintas).
- **Miniaturas nativas pequeñas (`max_dim < 400 px` en `available.parquet`, `3` filas):** `A004` (*Colchester Reef Light*, `200×184 px`, original `200×184`), `L003` (*Frankfort Light*, `195×265 px`, original `195×265`) y `D006` (*Fourteen Foot Bank Light*, `200×241 px`, original `200×241`).
- **Ejemplos de rechazos detectados en revisión:** marcas de agua/firmas/marcos/escaneos coloreados detectados en zoom (`A204`, `C023`, `C180`, `M025`, `D003`, `E057`, `M057`, `C035`, `E035`) o en contacto (`A200`, `C133`, `C013`, `A099`, `A018`, `M047`, todos `reject_quality`); sellos postales (`A233`, `C015`, `M020`, `M031`, `G005`), dibujos/ilustraciones (`A257`, `G060`), molino (`A199`) y emplazamientos sin torre/linterna (`A256`, `G007`, todos `reject_subject`).

---

## 5. Candidatas ambiguas separadas (`ambiguous_candidates.parquet`, `N = 20`)

No deben mostrarse como imágenes verificadas sin comprobación adicional. Ninguna estación de esta tabla aparece en `available.parquet`.

| ID | `candidate_origin_class` | `station_id` | Estación | País | Título Commons | Motivo (`ambiguity_reason`) |
|---|---|---|---|---|---|---|
| `A046` | `fallback_p18_station_risk` | `wd:Q28374944` | Praia do Boqueirão Range Rear Lighthouse | `BR` | `File:Farolete da Praia do Boqueirão (ant.).jpg` | El título indica `(ant.)` (anterior/front) frente a estación Range Rear |
| `A075` | `fallback_p18_station_risk` | `wd:Q7083329` | Olcott Light | `US` | `File:Olcott beach lighthouse 2.jpg` | Réplica de 2003 del faro demolido de 1873 |
| `A082` | `fallback_p18_station_risk` | `wd:Q4924664` | Blakistone Island Light | `US` | `File:Rebuilt Blackistone Lighthouse View 1 Sept 09.JPG` | Título `Rebuilt` (réplica de 2008 del faro incendiado de 1851) |
| `A121` | `fallback_p18_station_risk` | `wd:Q7842389` | Trinidad Head Light | `US` | `File:Trinidad Memorial Lighthouse 2004.jpg` | Nombra `Trinidad Memorial Lighthouse` (réplica/memorial de 1949), distinto de Trinidad Head Light |
| `A143` | `fallback_p18_station_risk` | `wd:Q59134413` | Fort Fincastle Lighthouse | `BS` | `File:-TORRE DEL AGUA-NASSAU, BAHAMAS - panoramio.jpg` | Nombra la torre de agua de Nassau, no el faro de Fort Fincastle |
| `A169` | `fallback_p18_station_risk` | `wd:Q39751322` | phare de Chebba | `TN` | `File:Citadelle byzantine 9.jpg` | Solo `Citadelle byzantine`, sin corroboración de faro ni Chebba |
| `A189` | `fallback_p18_station_risk` | `wd:Q28374562` | Wisłoujście Lighthouse | `PL` | `File:Fort CARRE.jpg` | Nombre de fuerte erróneo y a `1,82 m` de `wd:Q1409002` (`A245`) |
| `B059` | `new_p18_station_risk` | `wd:Q28496191` | Oyster Island Lighthouse | `IE` | `File:Metal Man Lighthouse, Oyster Island - geograph.org.uk - 824622.jpg` | Nombra también la baliza cercana `Metal Man Lighthouse` |
| `M027` | `new_p18_station_risk` | `wd:Q4930912` | Blå Jungfrun East lighthouse | `SE` | `File:Lighthouse Oskarshamn.jpg` | Entorno urbano en Oskarshamn, no *in situ* en la isla Blå Jungfrun |
| `M069` | `new_p18_station_risk` | `wd:Q7006358` | New Canal Light | `US` | `File:NewBasinLighthouseCollapse3.jpg` | Muestra la estructura colapsada por el huracán Katrina (2005) |
| `F029` | `new_p373_ambiguous` | `wd:Q13035757` | Pelican Point Lighthouse | `NA` | `File:Walvis Bay-Phare (1).jpg` | Solo ciudad (`Walvis Bay`), omite `Pelican Point` |
| `F033` | `new_p373_ambiguous` | `wd:Q33198204` | Vallersvik lighthouse | `SE` | `File:D810 2197 (20489286270).jpg` | Nombre genérico de cámara (`D810 2197`) |
| `F063` | `new_p373_ambiguous` | `wd:Q776666` | Lighthouse of Genoa | `IT` | `File:Simbolo di Genova.jpg` | Apodo genérico sin `Lanterna` ni `faro` |
| `F077` | `new_p373_ambiguous` | `wd:Q681236` | Phare des Baleineaux | `FR` | `File:XDA PA00105165 02.jpg` | Solo código Mérimée, sin consulta offline ni `Baleineaux` |
| `G013` | `new_p373_ambiguous` | `wd:Q5856409` | Far de Formentor | `ES` | `File:Mallorca (22624703445).jpg` | Solo isla (`Mallorca`), omite `Formentor` |
| `G016` | `new_p373_ambiguous` | `wd:Q80183144` | Navesink south lighthouse | `US` | `File:Twin Lights, Navesink.jpg` | Omite el desambiguador `south` entre las torres gemelas |
| `G041` | `new_p373_ambiguous` | `wd:Q28771409` | Melilla Lighthouse | `ES` | `File:Coast of Melilla spain.jpg` | Solo ciudad (`Melilla`), omite referencia al faro |
| `G047` | `new_p373_ambiguous` | `wd:Q28375608` | Altenwerder Unterfeuer | `DE` | `File:Moorburg, Hamburg, Germany - panoramio (1).jpg` | Solo distrito (`Moorburg`), omite `Altenwerder Unterfeuer` |
| `G051` | `new_p373_ambiguous` | `wd:Q131154328` | Rear Khabliv Lighthouse | `UA` | `File:Хаблівський маяк 01.jpg` | Omite desambiguador `Rear` / `задній` de enfilación |
| `G058` | `new_p373_ambiguous` | `wd:Q118728256` | New Marienleuchte lighthouse | `DE` | `File:Marienleuchte Leuchtturm 01.jpg` | Omite desambiguador `New` / `1967` frente a *Old Marienleuchte* |

---

## 6. Contrato de datos y consulta de ejemplo

- **Clave primaria de unión:** `station_id` (única en `available.parquet` y en `ambiguous_candidates.parquet`; siempre `count_default = true AND has_coordinates = true` en `0.5.6`; `0` solapamiento con `hero_candidates.parquet` por `station_id` ni por `count_id`).
- **Tablas Parquet (compresión `zstd`, nivel `6`):**
  - `data/processed/photo_extra/available.parquet` — `617 × 79`: añade `gain_class` (`fallback_p18_visually_validated` | `new_p18_direct` | `new_p373_title_corroborated`) e `is_truly_new_station` (`bool`).
  - `data/processed/photo_extra/ambiguous_candidates.parquet` — `20 × 81`: añade `candidate_status` (`held_ambiguous_do_not_auto_display`), `candidate_origin_class`, `is_truly_new_station` y `ambiguity_reason`.
  - `data/processed/photo_extra/reviewed_all.parquet` — `1.086 × 82`: auditoría íntegra de las `1.086` filas encoladas con `publish_bucket`, `gain_class`, `candidate_origin_class`, `has_prior_veto`, `prior_veto_sources`.
- **Bloques de columnas compartidas:** identificación y contexto de estación (`station_id`, `qid`, `count_id`, `count_default`, `has_coordinates`, `station_name`, `wd_name`, `country`, `continent`, `lat`, `lon`, `year_first_lit`, `year_tower_built`, `dated_first_light`, `dated_tower`, `dated_fresnel`, `has_example_light`, `has_listed_example_light`, `example_light_id`, `listed_example_light_id`); banderas de salvaguarda (`role`, `is_strict_hero`, `human_validated`, `reviewer_kind`, `link_reviewer_kind`, `release_version`, `photo_extra_version`, `schema_version`); trazabilidad de revisión (`review_id`, `cohort`, `origin`, `category_only`, `fallback_p18`, `pass1_label`, `zoom_inspected`, `visual_decision`, `subject_note`, `link_status`, `link_note`, `wikidata_p373_categories`, `wikidata_p373_any_shared`, `in_blind_pairs`, `development`, `reviewed`, `has_prior_nod`, `prior_nod_sources`, `chromatic_pipeline`, `siglip_top`, `joint_score`, `p_exterior`); integridad de miniatura local (`sha1`, `thumb_sha256`, `thumb_bytes`, `thumb_fetched_utc`, `thumb_relpath`, `thumb_w`, `thumb_h`, `exif_orientation`, `pil_mode`); y las **17 columnas de atribución íntegras** copiadas *verbatim* desde `release/hybrid/triage.parquet` (`license_complete`, `requested_title`, `title`, `descriptionurl`, `url`, `thumburl`, `mime`, `width`, `height`, `DateTimeOriginal`, `Credit`, `Artist`, `LicenseShortName`, `UsageTerms`, `LicenseUrl`, `Copyrighted`, `Restrictions`, `Attribution`).
- **Seguridad y licencias:** tratar `Artist`, `Credit`, `Attribution`, `title` y `UsageTerms` como texto no confiable (escapar antes de renderizar HTML). Mostrar siempre atribución individual y enlace de licencia.

```sql
-- Ejecutar en DuckDB abriendo data/processed/release/pharos.duckdb en modo READ_ONLY
SELECT
    s.station_id,
    s.name,
    s.country,
    CASE
        WHEN h.station_id IS NOT NULL THEN 'hero_056'
        WHEN a.station_id IS NOT NULL THEN a.gain_class
        ELSE 'none'
    END AS image_tier,
    COALESCE(h.station_id IS NOT NULL, FALSE) AS is_strict_hero,
    COALESCE(a.human_validated, FALSE) AS human_validated,
    a.link_status,
    a.subject_note,
    COALESCE(h.thumburl, a.thumburl) AS thumburl,
    a.thumb_sha256,
    COALESCE(h.Artist, a.Artist) AS artist,
    COALESCE(h.LicenseShortName, a.LicenseShortName) AS license,
    COALESCE(h.LicenseUrl, a.LicenseUrl) AS license_url,
    COALESCE(h.descriptionurl, a.descriptionurl) AS descriptionurl
FROM counted_stations AS s
LEFT JOIN heroes AS h USING (station_id)
LEFT JOIN read_parquet('data/processed/photo_extra/available.parquet') AS a USING (station_id)
WHERE s.has_coordinates
  AND (h.station_id IS NOT NULL OR a.station_id IS NOT NULL);
-- Para exigir solo ganancia nueva: a.is_truly_new_station = TRUE
-- Para exigir vínculo estricto: a.link_status IN ('p18_direct_verified', 'p373_title_corroborated')
```

---

## 7. Inventario de entregables, reproducibilidad y verificación

### 7.1 Salidas publicadas (`data/processed/photo_extra/`, `773.623` bytes)

| Archivo | Bytes | SHA-256 |
|---|---:|---|
| `NOTICE.txt` | `2.224` | `aa9c74150950dd44fcd3edccf82db01c18ee03ec62d46ad0e4e546f8faf54810` |
| `ambiguous_candidates.parquet` | `61.119` | `c55147875c8b5a4a2b6fe4643c2f550720cdf3b9c97ebe2016d26df10557929d` |
| `available.parquet` | `260.970` | `4300216f02ae44ba886a76eec7a0fadd80ec9a625cde3a13a965342d0d314b75` |
| `manifest.json` | `1.921` | `87d271b118dfb4d0f66a2e83119e8b66029dc96e6f7a8a2201f2c821fa65497e` |
| `reviewed_all.parquet` | `421.009` | `3c9a2e130f9bd6741206b84d7188a4415dd37b1518a904b83f3414748a451f76` |
| `summary.json` | `25.878` | `26add45000fa4079d430abf0d0dbf1ed10ab0d1c510ec09f38bccd12006b6718` |
| `SHA256SUMS` | `502` | `f044166877bafc0a83cb52121830c8c633f58442689cce015db721064372c24c` |

### 7.2 Código, decisiones congeladas y trazabilidad local

- `pipeline/photo_extra/`: `__init__.py`, `common.py`, `select.py`, `sheets.py`, `build.py`, `test_photo_extra.py`, y los tres CSV congelados:
  - `queue.csv` (`cc58d476f6e4cac800669e22996d6c4558b1597bd4487d52bb1b8c291e4d5dad`)
  - `decisions.csv` (`503a5b92e13922d967e667784dbd600e2f40a7225ac3e3ad1f79ca84aa873699`)
  - `link_audit.csv` (`23d313737b272f08e8f9f90b2bcab67074e0ee430ffe18df00f9938e625fcec5`)
- `data/raw/photo_extra/input_manifest.json` (`5.562` bytes, `d8084ec997a017407a11d36ac1f0e92ae49cca292ed286720a79c314ecac6825`): instantánea de hashes de entrada (`0` descargas).
- `_local/photo_extra/` (ignorado por Git): `pass1.json`, `pass2.json`, hojas de contacto (`sheets/`, `48` JPG, `32.368.625` bytes) y hojas de ampliación (`zoom/p18/`, `59` JPG, `60.949.247` bytes; `zoom/p373/`, `13` JPG, `13.450.984` bytes).

### 7.3 Comandos de reproducción y pruebas verificadas

```bash
# Reconstruir deterministamente data/processed/photo_extra/ desde los CSV congelados
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD/_local/deps:$PWD" \
  /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.photo_extra.build

# Verificar sumas SHA-256
(cd data/processed/photo_extra && shasum -a 256 -c SHA256SUMS)

# Ejecutar batería de 10 pruebas de integridad (incluye consulta DuckDB read_only)
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD/_local/deps:$PWD" \
  /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m unittest -v pipeline.photo_extra.test_photo_extra
```

*Verificación ejecutada:*
- `build.py` ejecutado **dos veces consecutivas sin advertencias**: `diff -u` sobre `SHA256SUMS` vacío (**byte a byte idéntico**).
- `shasum -a 256 -c SHA256SUMS`: **6/6 `OK`**.
- `unittest`: **10/10 pruebas `OK`** en `0,543 s` (release `0.5.6` intacta frente a `SHA256SUMS`, manifiesto/hashes, paridad `reviewed_all` vs CSV, universo mapa y disjunción con `heroes`/`shortlist`/`count_id`, `0` vetos levantados en las 10 tablas por `sha1` y `thumb_sha256`, `0` solapamiento con `recovery_057`, partición de `277` `fallback_p18` y banderas de salvaguarda, atribución *verbatim* + QID único en `commons`/`commons_p373` + bytes/SHA-256/`pil_mode` de cada miniatura en disco, integridad de Namibia `NA`, y cruce `summary.json` + DuckDB `read_only` sobre `pharos.duckdb`).
- Integridad de `data/processed/release/pharos.duckdb` frente a `data/processed/release/SHA256SUMS`: **`OK`**.

---

## 8. Límites honestos

1. **Lector único de IA (`human_validated = false`):** no existe segunda lectura humana ni acuerdo interanotador ($\kappa$). Se recomienda muestreo humano antes de cualquier promoción pública.
2. **Resolución de inspección (`<= 500 px`):** marcas de agua muy pequeñas, artefactos de compresión en el original completo o defectos finos invisibles a `450×450 px` pueden pasar inadvertidos; `3` filas tienen miniatura nativa `< 400 px`.
3. **Vínculo foto/estación basado en metadatos offline:** ni `P18` ni `P373` se contrastaron contra la página viva de Wikimedia Commons ni contra coordenadas EXIF/GPS o catálogos nacionales. En `available.parquet`, `40` filas `P18` tienen título genérico o solo de ciudad (`p18_direct_generic_title`, filtrables), y las `51` `P373` se apoyan en categoría Wikidata no compartida + QID único + corroboración en el nombre de archivo.
4. **Sesgo de selección y no representatividad:** las cohortes `B`–`G` priorizaron subconjuntos locales de alto rendimiento (`P18` revisadas, `top = 8`, `chromatic = false`, `P373` `prior_nod` y `top = 0 >= 0.60`), por lo que la cobertura está sesgada hacia Europa (`400/617`) y Norteamérica (`124/617`) y no debe interpretarse como muestra aleatoria.
5. **Solapamiento con conjuntos de evaluación previos:** `69` filas de `available.parquet` aparecen en `blind_pairs.csv` y `10` en `triage_development.csv`; no deben usarse como muestra ciega independiente para evaluar calibración del pipeline base.
6. **Licencias verificadas solo a nivel de metadatos:** `license_complete` y `LicenseShortName`/`Restrictions` provienen de la instantánea `0.5.6` de Commons; no constituyen auditoría jurídica ni sustituyen la revisión previa a distribución pública (`release_ready = false`).
7. **Monolitos, ruinas y monumentos:** se conservaron `13` ruinas y `6` monumentos cuando coinciden con una estación `count_default = true` de `0.5.6`; cualquier vista que busque solo torres intactas debe filtrar por `subject_note`.
8. **Bolsa local no exhausta:** quedan `1.688` filas locales sin veto (`1.147` estaciones todavía sin foto) sin encolar, además de `37` `fallback_p18` fuera del universo de mapa y `188` miniaturas `excluded_after_encoding` en `0.5.6`.
