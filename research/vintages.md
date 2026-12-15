# Auditoría de Vigencia, Nuevos Catálogos Hidrográficos Oficiales 2026 y Contraste por `light_id` (`pipeline/vintages/`)

**Corrección de la auditoría de integración.** Las categorías y los recuentos de este informe son los de la extracción inicial. En el [estándar S-57](https://iho.int/uploads/user/Services%20and%20Standards/HSSC/HSSC14/S-57%20Appendix%20B.1%20Annex%20A_Ed%204.3.0_Final.pdf#page=115), FUNCTN 33 identifica un soporte de luz. De los 517 soportes franceses, 259 tienen también CATLMK 17, torre. Las cuatro extinciones son posibles coincidencias ópticas pendientes de identificar. Para consultas utiliza `global/vintage.parquet` y los tipos corregidos en `global/registers.parquet`. La capa hidrográfica usa filtros adicionales de [sector, altura y vigencia](../pipeline/hydro.py).

**Fecha de ejecución verificada:** 15 de diciembre de 2026
**Alcance:** (1) Búsqueda respetuosa de ediciones oficiales más recientes de NGA List of Lights / Marlin Android & iOS / USCG NAVCEN / registros hidrográficos nacionales abiertos sin repetir intentos fallidos ni consultar Wikimedia/OSM/Wikidata/`artwaste.land`; (2) ingestión completa y verificada por SHA-256 de **3 catálogos hidrográficos oficiales 2026 inéditos** (**Francia SHOM**, **Finlandia Väylävirasto**, **Países Bajos Rijkswaterstaat**) con **12.197 estaciones iluminadas y 8.248 sectores angulares estructurados** bajo licencias permisivas; y (3) contraste masivo 1:1 por `light_id` de las **11.088** luces de `data/processed/global/lights.parquet` frente al universo coordinado de **39.342 registros nacionales (19 fuentes)** preservando estricta separación de licencias y sin inferir identidad ni vigencia por mera cercanía.

---

## 1. Dictamen Ejecutivo y Descubrimiento de Fuentes Oficiales

### 1.1 Auditoría de fuentes globales NGA, USCG, Japón e Italia

| Objetivo auditado | Resultado verificado en vivo (2026-12-15) | Evidencia / Conclusión operativa |
|---|---|---|
| **NGA MSI API `/api/publications/ngalol/lights-buoys`** *(endpoint distinto de `pipeline/bulletins.py`)* | **HTTP 503** (`server: AkamaiNetStorage`, `Last-Modified: Thu, 03 Dec 2026 20:44:09 GMT`) | Confirma indisponibilidad global de `msi.nga.mil` desde el 3 de diciembre de 2026. Detenido tras 1 sonda respetuosa. |
| **NGA `ngageoint/marlin-android`** *(ramas `main`, `develop`, `stage`, `marlin-10`)* | **Sin nueva edición** (`lights.json` = mismo blob `1fbbabee14`, commit `2022-09-22`, `max noticeNumber = 202234`) | Los archivos divididos `light110.json`..`light116.json` son incluso más antiguos (`light110.json` llega solo hasta `202201`). |
| **NGA `ngageoint/marlin-ios`** *(ramas `main`, `develop`, `stage`, `swift6`, `uscg-lights`; deprecado por NGA en jul. 2025)* | **Misma cosecha `202234`** (42.994 filas; commit `aeaac4511179`, `2022-10-18`; SHA-256 `5ecb052c...`) | 0 altas y 0 bajas respecto a `marlin-android`. De 3.931 diferencias de campo, 3.893 son formato `\n` vs `;` en `range` y solo **46 filas** presentan cambios sustantivos menores (`remarks`: 42; `position`/`heightFeetMeters`/`noticeNumber`/`deleteFlag`: 4; `characteristic`: 2). **No sustituye la vigencia post-2022.** |
| **USCG NAVCEN XML vs. GeoJSON y PDFs semanales** | **XML estático retirado (`HTTP 403 awselb/2.0`)**; **GeoJSON local vigente al `2026-12-13T14:11:50Z`**; **7 PDFs semanales vivos (`12/09/2026`)** | Las 61 particiones GeoJSON de `data/raw/uscg/` (57.928 ayudas; 518 inactivas en Vols. 5–6; las 748 de `lights.parquet` están `listed`) ya son **4 días más recientes** que los 7 PDFs semanales `v1..v7WeeklyChanges.pdf` (`12/09/2026`), donde se reencuentran 517/748 LLNRs (`v7` solo recoge 1.036 cambios/entradas). |
| **Japón (`data.e-gov.go.jp` / JCG / MLIT)** | **0 catálogos abiertos estructurados con coordenadas** | 598 registros JCG en `data.e-gov.go.jp` son páginas HTML de avisos/meteorología (`anzen.html`/`kisyou.html`); el filtro de formatos estructurados (`CSV/JSON/GeoJSON/SHP/XML`) solo devuelve presupuestos del Ministerio de Finanzas. |
| **Italia (`dati.gov.it` / IIM)** | **0 registros nacionales de señalamentos marítimos** | 0 resultados para `fari OR fanali OR segnalamenti`; el *Elenco dei Fari* (I.I. 3134) sigue siendo publicación comercial con copyright. |

### 1.2 Tres nuevos catálogos hidrográficos oficiales 2026 incorporados (`new_catalogs.parquet` + `new_sectors.parquet`)

Al no existir una edición global NGA 2025–2026 descargable de fuente oficial abierta, se localizaron, descargaron y normalizaron **tres catálogos hidrográficos nacionales oficiales de 2026** (todos con licencias permisivas verificadas directamente en metadatos oficiales) que cubren vacíos críticos de `PharosGlobal`:

| Fuente nueva (`source`) | Organismo oficial | Cosecha (`vintage_date`) | Licencia verificada (`license_tier`) | Estaciones iluminadas | Países / territorios | Con altura focal | Con alcance NM | Con característica | Con sectores direccionales | Filas sectoriales (`new_sectors.parquet`) |
|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|
| **`fr_shom_balisage`** | SHOM (*Service hydrographique et océanographique de la marine*) | **2026-06-17** (`BALISAGE.7z`) | **Licence Ouverte 2.0 (`lov2`)** · `permissive_attribution` | **5.514** *(5.388 activas, **126 extintas** S-57 `STATUS=11`; 517 `lighthouse` + 86 torres)* | **11** (`FR` 3.815, `PF` 731, `GP` 266, `NC` 234, `MQ` 142, `GF` 105, `RE` 91, `YT` 39, `WF` 38, `PM` 35, `TF` 18) | 3.115 | 4.513 | 5.312 | **691** | **1.372** |
| **`fi_vayla`** | Väylävirasto (Agencia Finlandesa de Infraestructuras de Transporte) | **2026-12-15** (WFS vivo) | **CC-BY-4.0** · `permissive_attribution` | **4.847** *(4.547 `active`, 290 códigos de estado `2`/`4` preservados sin inferir, 10 `unknown`; 47 `Merimajakka`, 389 `Sektoriloisto`)* | **1** (`FI` 4.847) | 4.768 | 4.765 | 4.846 | **2.512** | **6.637** |
| **`nl_rws`** | Rijkswaterstaat (Ministerio de Infraestructuras de Países Bajos) | **2026-12-15** (WFS vivo) | **CC0-1.0 / Dominio Público** (`Fees=NONE`) · `public_domain_cc0` | **1.836** *(1.830 activas, **6 desmanteladas** con fecha `opgeheven` hasta `09.10.2026`; 18 `Lichttoren/vuurtoren`, 47 `Sectorlicht`)* | **2** (`NL` 1.830, `BQ` 6 Caribe neerlandés) | 1.102 | 0 | 1.830 | **49** | **239** |
| **Total nuevos 2026** | **3 servicios hidrográficos estatales** | **2026-06 a 2026-12** | **100 % permisivos** | **12.197** | **14 códigos ISO-2** | **8.985** | **9.278** | **11.988** | **3.252** | **8.248** |

**Anomalías oficiales auditadas y tratadas sin invención:**
1. **Error de signo de hemisferio en Rijkswaterstaat (`nl_rws`) para el Caribe neerlandés:** 6 faros oficiales de Bonaire y San Eustaquio (`Seru Bentana`, `Wecua`, `Spelonk`, `Willemstoren`, `Klein Bonaire`, `Oranjestad - St. Eustatius`) figuran en el WFS oficial con `x_wgs84` positivo (`+62,99°..+68,41° E`, cayendo en el Mar Arábigo) y geometría RD New distorsionada. Se corrige el signo únicamente en esos 6 registros verificados nominal y latitudinalmente (`10°–19° N`), codificados como `BQ` con trazabilidad explícita `carib_west_lon_sign_fixed=1`.
2. **Códigos de estado de Väylävirasto (`toimintatilakoodi`):** Como no se verificó la leyenda numérica oficial de los valores `2` (133 filas) y `4` (157 filas), se conservan explícitamente como `fi_status_code_2_unverified` y `fi_status_code_4_unverified` en lugar de adivinar su significado (a diferencia del código IHO S-57 `STATUS=11` de SHOM, que significa oficialmente *extinguished*).
3. **Unión relacional S-57 en SHOM (`BALISAGE.7z`):** 6.448 de las 6.452 luces de `LIGHTS.shp` (99,94 %) enlazan por clave foránea `lights -> inspireId` con su soporte padre (`LNDMRK`, `BCN*`, `BOY*`, etc.), uniendo colores sectoriales, rangos, alturas y nombres oficiales sin proximidad heurística.

---

## 2. Protocolo Anti-Falacia de Proximidad y Separación Estricta de Licencias

El contraste en `pipeline/vintages/compare.py` cruza el **100 %** de `data/processed/global/lights.parquet` (**11.088** `light_id`: **10.340** NGA Marlin `202234` + **748** USCG GeoJSON `2026-12-13`) frente al universo coordinado completo de **39.342 registros** (12.197 nuevos 2026 + 27.145 georreferenciados de `data/processed/national/stations.parquet`, 19 fuentes totales) aplicando dos garantías estructurales verificadas por pruebas unitarias:

1. **Nunca suponer identidad ni vigencia por mera cercanía:**
   - `corroborated_admiralty`: coincidencia exacta de identificador Admiralty normalizado **y** distancia ≤ 2.000 m (`identity_confirmed = True`). Si supera 2.000 m se cuarentena como `admiralty_id_far_mismatch` (`identity_confirmed = False`).
   - `corroborated_name_position`: similitud nominal verificada (tras normalizar diacríticos, bilingüismo y genéricos náuticos) + proximidad (≤ 500 m con aislamiento o similitud alta, o 500–1.500 m con similitud ≥ 0,85 y brecha al segundo vecino ≥ 250 m) (`identity_confirmed = True`).
   - `corroborated_optical_signature`: únicamente para estructuras aisladas a ≤ 150 m (brecha ≥ 80 m) donde coincide ritmo IALA + periodo (±0,5 s) + al menos un ancla física adicional (color, altura focal o alcance), necesario cuando el catálogo S-57 omite `OBJNAM` (p. ej. 69 balizas/luces de SHOM). Se mantiene etiquetado aparte (`identity_confirmed = True`).
   - **`proximity_only_unverified`** (≤ 250 m sin ID Admiralty, sin nombre ni firma óptica concordante) y **`ambiguous_multi_candidate`**: quedan estrictamente en cuarentena (`identity_confirmed = False`), sus diferencias de atributos se dejan en `NULL` y **jamás** se contabilizan como vigentes.
2. **Separación de licencias (`license_tier`):**
   - `public_domain_cc0` (2.265 ref.: `nl_rws`, `us_nps_nrhp`, `cl_cmn`).
   - `permissive_attribution` (29.584 ref.: `ca_ccg_notmar`, `no_kystverket`, `fr_shom_balisage`, `fi_vayla`, `de_bsh`, `au_amsa`, `ie_irishlights`, `ar_shn`, `flan_fr`, `uk_hes_scotland`, `fr_merimee`).
   - `noncommercial_or_sharealike` (7.217 ref.: `es_ihm` © IHM no comercial, `se_fyrwiki` CC-BY-SA-3.0, `lan_uk_ew` UKDS no comercial, `es_hngis` CC-BY-SA-4.0).
   - `restricted_reference` (276 ref.: `us_uslhs_lenses` © USLHS).
   - En `light_diffs_by_id.parquet`, las columnas **`perm_*`** consumen **exclusivamente** fuentes operativas permisivas (`public_domain_cc0` + `permissive_attribution`, excluyendo `es_ihm` y todas las fuentes secundarias/históricas), mientras que **`op_*`** añade `es_ihm` con su `op_ref_license_tier` explícito y **`hist_sec_*`** aísla las referencias históricas/patrimoniales/wiki.

---

## 3. Resultados Auditados del Contraste Masivo (11.088 `light_id`)

### 3.1 Distribución global de vigencia y niveles de emparejamiento

| Categoría de vigencia (`vigencia_status`) | Total (`11.088`) | Solo NGA (`10.340`) | Interpretación auditada |
|---|---:|---:|---|
| `outside_operational_coverage` | **8.146** (73,47 %) | 8.146 | Fuera de las jurisdicciones cubiertas por catálogos hidrográficos nacionales abiertos 2026. |
| `confirmed_active_corroborated` | **1.669** (15,05 %) | 1.669 | Identidad corroborada contra catálogo hidrográfico nacional activo 2026 (1.414 permisivos + 255 `es_ihm`). |
| `uscg_geojson_active_2026_12_13` | **748** (6,75 %) | 0 | 100 % de las filas USCG en `lights.parquet` proceden del GeoJSON NAVCEN vigente a `2026-12-13` (58 además corroboradas en frontera con `ca_ccg_notmar`). |
| `unmatched_in_covered_jurisdiction` | **404** (3,64 %) | 404 | Dentro de una jurisdicción cubierta (p. ej. `fi_vayla` 169, `au_amsa` 101, `ar_shn` 45, `ie_irishlights` 28, `ca_ccg_notmar` 27) sin pareja corroborada; candidatos a baja, exclusión de autoridad local o divergencia posicional/nominal. **No se asumen extintos.** |
| `proximity_only_unverified` | **61** (0,55 %) | 61 | Vecino operativo a ≤ 250 m sin corroboración (63 total incluyendo 2 USCG fronterizos). Cuarentena estricta. |
| `corroborated_nonstandard_status_code` | **25** (0,23 %) | 25 | Corroborados en `fi_vayla` con `toimintatilakoodi` `2` o `4` (leyenda no verificada). |
| `ambiguous_multi_candidate` | **24** (0,22 %) | 24 | Varios candidatos próximos en competencia sin discriminador limpio. |
| `admiralty_id_far_mismatch` | **6** (0,05 %) | 6 | Mismo ID Admiralty en `ca_ccg_notmar`, pero desplazamiento **2,47 km – 25,99 km** (`H3404` Marache Point 25,99 km; `H0033` Cape Pembroke 14,84 km; `H0032` Coats Island 14,00 km; `H4060` Cape Enragé 12,77 km; `H0033.4` Walrus Island 9,27 km; `H0042` 2,47 km). |
| `confirmed_extinguished_or_decommissioned` | **4** (0,04 %) | 4 | **Extinción confirmada S-57 (`STATUS=11`) en SHOM 2026-06-17** (Polinesia Francesa: `nga:111-2982`, `nga:111-3020`, `nga:111-2812`, `nga:111-2812.5`) que aún figuran vigentes en Marlin 2022. |
| `corroborated_status_unknown` | **1** (0,01 %) | 1 | Corroborado en `fi_vayla` con `toimintatilakoodi = 0`. |

- **Total corroborados operativos (todas las licencias):** **1.757** (`corroborated_name_position`: 968 · `corroborated_admiralty`: 670 · `corroborated_optical_signature`: 119).
- **Total corroborados operativos estrictamente permisivos (`perm_*`):** **1.502** (`corroborated_name_position`: 969 · `corroborated_admiralty`: 414 · `corroborated_optical_signature`: 119).
- **Referencias históricas / patrimoniales / wiki corroboradas aparte (`hist_sec_*`):** **1.971** (nunca mezcladas con vigencia operativa).

### 3.2 Diferencias cuantificadas en posición, altura focal, alcance, característica y sectores (sobre 1.757 corroborados operativos)

| Magnitud auditada | N comparables | Mediana (p50) | p90 | p95 | Máximo | Tasa / Conteo de discrepancia notable |
|---|---:|---:|---:|---:|---:|---|
| **Deriva posicional (`op_distance_m`)** | 1.757 | **16,11 m** | **131,23 m** | **232,40 m** | 1.951,05 m | ≤ 25 m: **1.048** (59,6 %) · 25–100 m: **458** (26,1 %) · 100–500 m: **223** (12,7 %) · 500–2.000 m: **28** (1,6 %) |
| **Altura focal (`\|op_focal_diff_m\|`)** | 1.475 | **0,04 m** | **1,00 m** | **2,00 m** | 144,00 m | **70** (4,75 %) superan 2 m (caso extremo verificado: `nga:113-4512` Garrucha 19 m vs. `es_ihm` Faro de Mojácar 163 m bajo mismo Admiralty ID, +144 m) |
| **Alcance nominal (`\|op_range_diff_nm\|`)** | 1.458 | **0,00 NM** | **3,00 NM** | **5,10 NM** | 17,00 NM | **172** (11,80 %) superan 2 NM (destaca `no_kystverket`: 67/178 > 2 NM y `ca_ccg_notmar`: 46/429 > 2 NM por recalibración LED/nominal) |
| **Característica IALA (`op_char_agreement`)** | 1.498 *(259 `insufficient_data`)* | — | — | — | — | **1.251** (83,51 %) concuerdan en ritmo+periodo+color · **80** (5,34 %) difieren solo en color · **167** (11,15 %) difieren en ritmo o periodo > 0,5 s |
| **Sectores direccionales** | 592 *(con capa sectorial)* | — | — | — | — | **288** sectorizados en ambas fuentes (actualizables a ángulos S-57/WFS exactos) · **59** ganan sectores estructurados inexistentes en texto NGA · **31** solo en texto NGA · **214** no sectorizados |

*(En el subconjunto estrictamente permisivo `perm_*`, `N = 1.502`: p50 posición = 15,85 m, p90 = 136,27 m; p50 `|Δfocal|` = 0,10 m en 1.221 pares; p50 `|Δalcance|` = 0,00 NM, p90 = 3,18 NM en 1.203 pares; características: 1.001 concuerdan, 79 solo color, 163 ritmo/periodo, 259 sin dato en fuente nacional.)*

### 3.3 Desglose por fuente operativa nacional (nuevas 2026 + existentes)

| Fuente (`op_ref_source`) | Origen | `license_tier` | Corrob. | Pos. p50 / p90 (m) | `\|Δfocal\| > 2m` | `\|Δalcance\| > 2NM` | Char: OK / Color / Ritmo-Per | Sectores (Ambas / +Nat / Solo NGA) | Cobertura sobre NGA en jurisdicción |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| **`fr_shom_balisage`** | **Nuevo 2026** | `permissive_attribution` | **283** | 13,0 / 77,1 | 13 / 272 | 22 / 283 | 260 / 8 / 15 | **140 / 28 / 15** | **84,2 %** (255/303; +4 extintas en PF) |
| **`fi_vayla`** | **Nuevo 2026** | `permissive_attribution` | **232** | 8,8 / 227,4 | 9 / 232 | 23 / 231 | 208 / 2 / 22 | **111 / 11 / 5** | **56,9 %** (231/406) |
| **`nl_rws`** | **Nuevo 2026** | `public_domain_cc0` | **26** | 7,3 / 60,0 | 4 / 24 | — | 23 / 2 / 1 | **6 / 0 / 11** | **59,5 %** (25/42) |
| `ca_ccg_notmar` | Existente | `permissive_attribution` | **455** | 11,5 / 116,1 | 16 / 444 | 46 / 429 | 347 / 21 / 79 | 31 / 20 / 0 *(texto)* | **92,0 %** (402/437; +58 USCG) |
| `es_ihm` | Existente | `noncommercial_or_sharealike` | **256** | 17,3 / 122,3 | 17 / 255 | 9 / 256 | 251 / 1 / 4 | *sin capa sectorial* | **100,0 %** (224/224) |
| `no_kystverket` | Existente | `permissive_attribution` | **179** | 24,4 / 122,5 | 10 / 174 | 67 / 178 | 134 / 5 / 40 | *sin capa sectorial* | **91,3 %** (179/196) |
| `au_amsa` | Existente | `permissive_attribution` | **173** | 29,1 / 159,0 | — | — | *sin característica* | *sin capa sectorial* | **62,0 %** (173/279) |
| `de_bsh` | Existente | `permissive_attribution` | **75** | 9,9 / 86,0 | 1 / 74 | 1 / 75 | 28 / 41 / 6 | *sin capa sectorial* | **82,4 %** (75/91) |
| `ie_irishlights` | Existente | `permissive_attribution` | **57** | 62,7 / 129,5 | — | — | *sin característica* | *sin capa sectorial* | **65,5 %** (57/87) |
| `ar_shn` | Existente | `permissive_attribution` | **21** | 506,1 / 1.024,9 | — | 4 / 6 | *sin característica* | *sin capa sectorial* | **30,8 %** (20/65) |

---

## 4. Referencias Nacionales No Vistas (`unseen_national_references.parquet`)

De las 34.571 ayudas operativas oficiales de las 10 fuentes nacionales, **32.814** no están emparejadas con `data/processed/global/lights.parquet` (por licencia: **26.681** `permissive_attribution`, **4.322** `noncommercial_or_sharealike`, **1.811** `public_domain_cc0`). Al cruzar contra el volcado crudo completo de 42.994 filas de Marlin 2022 (`data/raw/nga/marlin.json`), distinguimos explícitamente las ayudas filtradas por el clasificador de la Oleada 1 frente a las **ausentes incluso del NGA Marlin crudo**:

| Fuente (`source`) | `license_tier` | Total no vistas en `lights.parquet` | Candidatas a faro / luz mayor (`is_major_lighthouse_candidate`) | Candidatas mayores ausentes incluso del Marlin crudo 2022 | Con sectores direccionales |
|---|---|---:|---:|---:|---:|
| **`fr_shom_balisage`** *(nuevo 2026)* | `permissive_attribution` | 5.232 | **927** | **578** | **524** |
| **`fi_vayla`** *(nuevo 2026)* | `permissive_attribution` | 4.615 | **882** | **679** | **2.390** |
| **`nl_rws`** *(nuevo 2026)* | `public_domain_cc0` | 1.811 | **101** | **58** | **43** |
| `ca_ccg_notmar` | `permissive_attribution` | 8.337 | 2.561 | 925 | 152 |
| `no_kystverket` | `permissive_attribution` | 7.574 | 1.995 | 721 | 0 |
| `es_ihm` | `noncommercial_or_sharealike` | 4.322 | 266 | 77 | 0 |
| `de_bsh` | `permissive_attribution` | 543 | 155 | 101 | 0 |
| `au_amsa` | `permissive_attribution` | 226 | 0 | 0 | 0 |
| `ie_irishlights` | `permissive_attribution` | 145 | 8 | 1 | 0 |
| `ar_shn` | `permissive_attribution` | 9 | 9 | 9 | 0 |
| **Total** | **Separado por columna `license_tier`** | **32.814** | **6.904** | **3.149** | **3.109** |

> **Lectura honesta:** Que existan **3.149** candidatas mayores ausentes del Marlin crudo 2022 (destacando **1.315** en las 3 fuentes nuevas permisivas: 679 en Finlandia, 578 en Francia+Ultramar y 58 en Países Bajos) demuestra simultáneamente el valor de ingestar catálogos hidrográficos nacionales oficiales 2026 para `PharosGlobal` (especialmente en sectores angulares) **y** el hecho de que las autoridades nacionales publican luces portuarias/de enfilación/de sector con alcances ≥ 10 NM o alturas ≥ 15 m que NGA no siempre incluye en Pub. 110–116.

---

## 5. Limitaciones Honestas

1. **Cobertura geográfica mundial:** 8.146 de las 10.340 luces NGA de `lights.parquet` (78,8 %) quedan fuera de las 10 jurisdicciones con catálogo hidrográfico nacional abierto 2026 actualmente disponible; su vigencia posterior a agosto de 2022 (`202234`) seguirá siendo desconocida hasta que se recupere `msi.nga.mil` o se incorporen nuevas autoridades hidrográficas abiertas (p. ej., LINZ Nueva Zelanda, Suecia Sjöfartsverket si libera licencias, UKHO/Trinity House, Brasil DHN).
2. **No equivalencia entre ausencia y extinción:** Los 404 casos `unmatched_in_covered_jurisdiction` NO prueban extinción; p. ej., en `fi_vayla` (169) parte de las luces NGA corresponden a regiones fronterizas del Golfo de Finlandia o ayudas privadas fuera del filtro `valaistu='K'` de Väylävirasto, y en `au_amsa` (101) AMSA solo gestiona ayudas federales (excluyendo luces estatales).
3. **Diferencias de color en `de_bsh` (41/75 `color_diff_only`):** Reflejan principalmente que el extracto `de_bsh` de `national/stations.parquet` conserva un único color principal por luz en lugar del conjunto completo de colores sectoriales `W.R.G.` publicado por NGA.

---

## 6. Inventario de Artefactos, Trazabilidad SHA-256 y Comandos Reproducibles

- **Uso de disco verificado:** `data/raw/vintages/` = **271,70 MB** (16 descargas verificadas de 114,62 MB + descompresión de `BALISAGE.7z`) · `data/processed/vintages/` = **3,03 MB** · **Total = 274,73 MB** (13,4 % del límite de 2 GB).
- **Manifiesto exhaustivo de originales (16 ficheros con URL, licencia, fecha UTC y SHA-256):** `data/processed/vintages/raw_manifest.json` (y sonda de descubrimiento en `data/raw/vintages/probe_log.json`).

### Artefactos procesados (`data/processed/vintages/`)

| Fichero | Tamaño | SHA-256 | Contenido |
|---|---:|---|---|
| `light_diffs_by_id.parquet` | 767.583 B | `cd0c00ca6f26b8260a82e3564f6e8356dd1d3735bc800e83dde3fd270a0746a2` | Contraste 1:1 por `light_id` (11.088 filas), columnas `perm_*`, `op_*`, `hist_sec_*`, vigencia, deriva, focal, alcance, característica y sectores |
| `unseen_national_references.parquet` | 1.474.528 B | `9cb731f100f03b9cd71c72192a6886f33cd04599eb5a291fd6dbc4a19b60d9e1` | 32.814 ayudas operativas nacionales no presentes en `lights.parquet`, con cruce al Marlin crudo 2022 y separación `license_tier` |
| `new_catalogs.parquet` | 605.893 B | `cd45f052bc7f7cccce62f4462d167dd812d0b2601a40d72f47137d61c0f99b59` | 12.197 estaciones iluminadas oficiales 2026 (`fr_shom_balisage`, `fi_vayla`, `nl_rws`) |
| `light_source_matches.parquet` | 212.369 B | `ea132404b54cf83a17b695ebac0fc09e04d6a56c276a914dfa69c04605564e4b` | Todos los candidatos evaluados multi-fuente (incluyendo cuarentenas y licencias) |
| `new_sectors.parquet` | 72.304 B | `57cc02121faa4c73cd4ff3e62c4f3d2006462ac0f34e616f2c573d33af19ed18` | 8.248 sectores angulares estructurados (`start_deg`, `end_deg`, `color`, `range_nm`) de Francia, Finlandia y Países Bajos |
| `vintages_metrics.json` | 22.619 B | `ae751a8f6376326805ae13a3011ba268c2b45177414442a110d6f89a2d8ba8c6` | Métricas auditadas completas por fuente, licencia, vigencia y discrepancia |
| `raw_manifest.json` | 9.818 B | `6fe823c4442413046e128cb9f8b24c904549007de515fc346905c5edf607894c` | Inventario SHA-256 de los 16 ficheros raw descargados |
| `uscg_vintage_audit.json` | 4.051 B | `b99fdac1e92b1cfb1750440969e7ed096910870334f3c91a5b0f21e4acebe36c` | Auditoría USCG GeoJSON (`2026-12-13`) vs. 7 PDFs semanales (`12/09/2026`) y XML retirado |
| `new_catalogs_summary.json` | 2.864 B | `457b446b48210e9ad89fcf36126fc9d57477fc7db4171d15e1e09e407d6fad17` | Resumen agregado de los 3 nuevos catálogos 2026 |

### Comandos reproducibles

```bash
# 1. Descarga verificada por SHA-256 de catálogos oficiales 2026, PDFs USCG y auditoría Marlin iOS
/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.vintages.fetch

# 2. Normalización de SHOM (FR+Ultramar), Väylävirasto (FI), Rijkswaterstaat (NL+BQ) y auditoría USCG
/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.vintages.normalize

# 3. Contraste masivo 1:1 por light_id (11.088 luces) y extracción de referencias nacionales no vistas
/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.vintages.compare

# 4. Suite de 10 pruebas unitarias, anti-proximidad, separación de licencias, SHA-256 y presupuesto de disco
/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m unittest discover -s pipeline/vintages -p "test_*.py" -v
```
