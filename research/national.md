# Inventario, Auditoría de Permisos/Unidades y Métricas — Registros Nacionales e Históricos (`pipeline/national/`)

**Fecha de ejecución verificada:** 15 de diciembre de 2026  
**Alcance:** Extracción real, reanudable y verificada por SHA-256 de registros académicos históricos (LAN, F-LAN, España HNGIS) y registros oficiales/patrimoniales nacionales, normalizados en el esquema común `data/processed/national/stations.parquet` más tablas temáticas sin pérdida.  
**Principio de integridad:** Cero datos inventados; coordenadas o fechas ausentes se dejan explícitamente `NULL` y cada campo temporal documenta su semántica real en `date_semantics`.

---

## 1. Resumen Ejecutivo de Métricas Reales

| Métrica global (`data/processed/national/stations.parquet`) | Valor medido |
|---|---:|
| **Total de registros normalizados** | **27.524** |
| **Fuentes reales integradas** | **18** |
| **Países / territorios (ISO-3166-1 alpha-2)** | **28** |
| **Registros con coordenadas WGS-84 válidas (`lat`, `lon`)** | **27.145** (98,62 %) |
| **Con `year_first_lit` informado** | **250** |
| **Con `year_tower_built` informado** | **353** |
| **Con `year_fresnel_upgrade` informado** | **16** |
| **Con `fresnel_order` informado** | **1.472** |
| **Con `focal_height_m` informado** | **17.219** |
| **Con `tower_height_m` informado** | **11.030** |
| **Con `nominal_range_nm` informado** | **16.895** |
| **Ficheros raw cacheados con hash SHA-256 (`raw_manifest.json`)** | **235** |
| **Tamaño de originales** | Consultar bytes y hashes en `raw_manifest.json` |
| **Pruebas nacionales** | `python -m unittest discover -s pipeline/national` |

### Distribución por código de país (ISO-3166-1 alpha-2)
`CA`: 8.924 · `NO`: 7.843 · `ES`: 4.775 · `SE`: 1.620 · `FR`: 1.230 · `GB`: 854 · `US`: 815 · `DE`: 618 · `AU`: 406 · `IE`: 187 · `GR`: 77 · `FI`: 63 · `SJ` (Svalbard): 54 · `AR`: 30 · `DK`: 9 · `MQ`: 4 · `PM`: 2 · `PR`: 2 · `RU`: 2 · `RE`: 1 · `GP`: 1 · `MP`: 1 · `FM`: 1 · `VI`: 1 · `CU`: 1 · `EE`: 1 · `AQ` (Antártida): 1 · `CL`: 1.

---

## 2. Prioridad 1 — Repositorios Académicos Históricos (LAN, F-LAN, Muñoz Guerrero, España HNGIS)

| Dataset | Repositorio / DOI verificado | Licencia | Filas | Coords | Fechas / Óptica | Subtabla sin pérdida |
|---|---|---|---:|---:|---|---|
| **LAN (Inglaterra y Gales, 1514–1911)** *(Dunn & Álvarez-Palau 2020)* | UK Data Service ReShare `SN 854172` (`10.5255/UKDA-SN-854172`) · ZIP directo sin login (`MD5: 8851780f45b6f90ddcf34e13cd55c6b7`) | UKDS solo uso no comercial | **603** | **603** | **491** `YearBuilt` (`1609–1910`); 6 cortes (`LH_MED`, `1693`, `1753`, `1831`, `1851`, `1911`); **82** alturas en pies→m; **346** alcances NM | `lan_panel.parquet` (603 filas × 18 cols) |
| **F-LAN (Francia, 1775–1929)** *(Litvine & Dunn 2021)* | Zenodo `4597013` + espejo idéntico UKDS ReShare `SN 854607` (`MD5: 03d7eac638f5884c841c33ea402059fb`) + `F-LAN_Codebook.rtf` + `readme_F-LAN.rtf` | **CC-BY-4.0** | **1.139** | **1.128** *(11 `NaN` reales en fuente)* | 8 cortes transversales (`1775–1929`, sin año calendario exacto → `year_*` en `NULL` para no inventar); progresión óptica `Lenticular`: 10 (1825) → 53 (1837) → 104 (1846) → 207 (1863) → 243 (1872) → 737 (1929); **1.121** alturas (m), **1.125** alcances (km/m→NM) | `flan_panel.parquet` (1.139 filas × 49 cols) |
| **Muñoz Guerrero (oct. 2026)** | Zenodo `23435442` (`10.5281/zenodo.23435442`) auditado vía API (`zenodo_23435442.json`) | **CC-BY-4.0** | — | — | **Solo aloja el PDF del preprint (1,5 MB)** reutilizando LAN (603) y F-LAN (1.139); no aporta tablas CSV/SHP adicionales | — |
| **España Histórica HNGIS (ss. XVII–XX)** *(Esteban-Oliver, Álvarez-Palau & Martí-Henneberg 2024, IHE)* | CORA Dataverse `10.34810/DATA1135` (`HNGIS_Lighthouses.zip`, `HNGIS_Ports.zip`, `Readme.txt`) | **CC-BY-SA-4.0** | **197** faros (+**246** puertos) | **197** (+246) | **197/197** `Apertura` (`200` d. C. Torre de Hércules – `2015`); 2 `Cierre`; incluye banderas oficiales `DB_FE` (**Comisión de Faros de Puertos del Estado**), `DB_CFVP` (Catálogo Patrimonial) y `DB_P1847` (**Plan General de Alumbrado Marítimo 1847**) | `es_hngis_lighthouses.parquet` (197), `es_hngis_ports.parquet` (246) |

---

## 3. Inventario Completo de las 18 Fuentes Normalizadas en `stations.parquet`

| `source` | País(es) ISO2 | Filas | Con coords | `first_lit` | `tower_built` | `fresnel_yr` | `fresnel_ord` | `focal_m` | `tower_m` | `range_nm` | Licencia / Restricción verificada |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `ca_ccg_notmar` | CA | 8.761 | 8.761 | 0 | 0 | 0 | 0 | 4.025 | 2.054 | 3.961 | Open Government Licence – Canada (CCG List of Lights, 5 vols / 114 secciones) |
| `no_kystverket` | NO (7.699), SJ (54) | 7.753 | 7.753 | 0 | 0 | 0 | 133 | 7.275 | 5.739 | 7.519 | **NLOD-2.0** (Kystverket `Navigasjonsinstallasjoner - Lys`) |
| `es_ihm` | ES | 4.578 | 4.578 | 0 | 0 | 0 | 0 | 2.444 | 2.733 | 4.308 | Uso no comercial / investigación con atribución `© IHM` (WFS `ms:LUCES`) |
| `se_fyrwiki` | SE (1.620), NO (144), FI (63), DK (9), RU (2), EE (1) | 1.839 | 1.839 | 0 | 107 | 16 | 937 | 1.655 | 112 | 145 | **CC-BY-SA-3.0** (Svenska Fyrsällskapet Fyrwiki API) |
| `flan_fr` | FR | 1.139 | 1.128 | 0 | 0 | 0 | 0 | 1.121 | 0 | 0 | **CC-BY-4.0** (Zenodo 4597013 / UKDS SN 854607) |
| `de_bsh` | DE | 618 | 618 | 0 | 0 | 0 | 0 | 583 | 345 | 568 | **GeoNutzV** (`© BSH`, S-57 `LNDMRK` + `LNDMRK_lights` aguas DE) |
| `lan_uk_ew` | GB | 603 | 603 | 0 | 0 | 0 | 0 | 82 | 0 | 346 | UKDS solo uso no comercial (`SN 854172`) |
| `us_nps_nrhp` | US (425), MP (1), FM (1), VI (1) | 428 | 428 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | **Public Domain** (U.S. National Park Service NRHP MapServer) |
| `us_uslhs_lenses` | US (390), AU (7), PR (2), GB (1), CA (1), CU (1) | 402 | 276 | 0 | 0 | 0 | 402 | 0 | 0 | 0 | `© USLHS` (501c3 referencia sin ánimo de lucro; verificar redistribución; 572 lentes totales en `uslhs_fresnel_lenses.parquet`) |
| `au_amsa` | AU | 399 | 399 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | **CC-BY-4.0** (AMSA AtoN vía CSIRO/BECRC WFS) |
| `uk_hes_scotland` | GB | 235 | 235 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | **OGL-UK-3.0** (Historic Environment Scotland Listed Buildings: 195 faros + 40 estructuras auxiliares) |
| `ie_irishlights` | IE (187), GB/NI (15) | 202 | 202 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | **CC-BY-4.0** (Commissioners of Irish Lights: 64 faros, 20 balizas, 117 boyas, 1 virtual) |
| `es_hngis` | ES | 197 | 197 | 197 | 0 | 0 | 0 | 0 | 0 | 0 | **CC-BY-SA-4.0** (CORA Dataverse `10.34810/DATA1135`) |
| `ca_parks_heritage` | CA | 162 | 0 | 0 | 159 | 0 | 0 | 0 | 0 | 0 | Open Government Licence – Canada (Parks Canada FHD 2026: 115 Heritage Lighthouses + 47 sitios/edificios faro) |
| `fr_merimee` | FR (91), MQ (4), PM (2), RE (1), GP (1) | 99 | 97 | 0 | 80 | 0 | 0 | 0 | 0 | 0 | **Licence Ouverte 2.0** (Etalab / Ministère de la Culture POP Mérimée) |
| `gr_hnhs` | GR | 77 | 0 | 33 | 0 | 0 | 0 | 34 | 38 | 36 | Hellenic Navy Lighthouse Service (`PERIOXH_0..9` excepto 4/5 escaneados + tabla `diatiritea-mnimeia`) |
| `ar_shn` | AR (30), AQ (1) | 31 | 30 | 20 | 7 | 0 | 0 | 0 | 9 | 12 | Servicio de Hidrografía Naval Argentina (Datos Abiertos / Pub. H-539) |
| `cl_cmn` | CL | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | **CC0-1.0** (Consejo de Monumentos Nacionales `Monumentos Nacionales 2025`) |

> **Nota sobre tipologías (`station_type`):** Los catálogos hidrográficos nacionales activos (`ca_ccg_notmar`, `no_kystverket`, `es_ihm`, `ie_irishlights`) incluyen tanto faros mayores como balizas y boyas luminosas (`ca_ccg_notmar`: 4.266 `buoy` vs. 1.976 `lighthouse_or_tower` + 1.100 `range_light` + 1.419 `fixed_light_aid`; `no_kystverket`: 106 `lighthouse_station` `FS`, 1.776 `minor_lighthouse` `FL`, 5.596 linternas, 256 `buoy`; `es_ihm`: 341 `lighthouse_or_major_light`, 2.693 `light_aid`, 1.544 `buoy`; `ie_irishlights`: 64 `lighthouse`, 117 `buoy_(lighted)`). Se conservan todos íntegros y etiquetados en `station_type` para que el clasificador de la Oleada 1 disponga del censo completo sin pérdidas.

---

## 4. Semántica Real de Fechas (Anti-Contaminación Temporal)

Se aplica estrictamente la regla de separación de `AGENTS.md` (evitar el sesgo `Wikidata P571` de confundir torre reconstruida, fecha de catalogación patrimonial o timestamp GIS con el primer encendido):

1. **Primer encendido o apertura administrativa**. Se conservan 250 fechas declaradas. Una fecha de apertura precisa contraste documental antes de entrar en el panel causal.
   - LAN conserva 491 fechas de primera construcción en `year_first_construction`. Su depósito [UKDS 854172](https://reshare.ukdataservice.ac.uk/854172/) prohíbe el uso comercial. El ZIP coincide byte a byte con la copia del depósito 854522.
   - `es_hngis` (197): `Apertura` (*«Year of opening»*, rango `200–2015`, incluyendo Torre de Hércules = 200 d. C.).
   - Fyrwiki contiene 1.620 referencias al inicio de la estación o de una torre. Se registran en `year_station_candidate` porque incluyen verbos de construcción.
   - `gr_hnhs` (33): texto oficial `έτος έναρξης λειτουργίας` / `πρωτολειτούργησε` en las monografías `PERIOXH_*.pdf` (`1824–1919`).
   - `ar_shn` (20): fecha oficial `librado/libró al servicio` o `inaugurado` en la sección española de Pub. H-539 (`1882–1994`).
   - `flan_fr`: **intencionadamente `NULL`** porque F-LAN solo registra cortes censales (`1775, 1800, 1825, 1837, 1846, 1863, 1872, 1929`), nunca el año exacto de primer encendido; el primer corte de aparición y el primer corte `Lenticular` constan en `date_semantics` y en `flan_panel.parquet`.
2. **`year_tower_built` (353 registros):**
   - `ca_parks_heritage` (159): `Construction end date` / `Construction start date` de la estructura patrimonial designada (puede corresponder a una torre reconstruida).
   - `se_fyrwiki` (107): `Nuvarande fyr år` del infobox estandarizado (p. ej. Landsort separa `year_station_candidate=1651`, `year_tower_built=1691`, `year_fresnel_upgrade=1870`).
   - `fr_merimee` (80): año exacto más antiguo en `Datation_de_l_edifice` (se dejan `NULL` las dataciones solo por siglo como `"19e siècle"`).
   - `ar_shn` (7): fecha oficial `finalización de los trabajos` en Pub. H-539.
3. **Cambios de óptica**
   - De 817 coincidencias de términos de óptica en Fyrwiki (`year_lens_mention`) se distinguen las sustituciones explícitas de espejo por lente. Hay 16 cambios en `year_fresnel_upgrade` con línea de evidencia en `conversion_evidence_line`. A veces también cambiaron la altura o el combustible. Requieren segunda fuente y control de intervenciones simultáneas.
   - USLHS conserva 151 años de fabricación en `year_lens_made`. Pueden corresponder a lentes trasladadas.
4. **Fechas administrativas excluidas explícitamente de `year_*`:**
   - `no_kystverket.opprettet_dato` (timestamp de alta en base GIS Kystverket).
   - `us_nps_nrhp.CertDate` y `uk_hes_scotland.DESIGNATED` (fechas de inscripción legal como monumento, no construcción).

---

## 5. Auditoría de Unidades, CRS y Errores Cartográficos Corregidos

| Fuente | CRS original → destino | Unidades originales → SI / IALA | Anomalías reales detectadas y corregidas |
|---|---|---|---|
| `lan_uk_ew` | `EPSG:27700` (OSGB36 BNG) → `EPSG:4326` | `Height` en **pies** → `* 0.3048` m (ej. BlackRock `88 ft` = `26.82 m`); `Reach_*` en NM | `YearBuilt = 0` y `Height = 0` convertidos a `NULL` |
| `flan_fr` | WGS84 | Alturas en m. Visibilidad histórica solo en el panel original | 785 alcances de 1929 exceden 100 km. Se excluye el campo de alcance nominal en toda la serie |
| `es_hngis` | `EPSG:3034` (ETRS89 LCC) → `EPSG:4326` | Sin columnas de altura/alcance | Limpieza de caracteres invisibles `\u200b` (ej. `Águilas\u200b`); `min_year=1` para preservar Torre de Hércules (`200` d. C.) |
| `es_ihm` | `EPSG:4326` (`gml:pos = lon lat`, verificado contra `latitud/longitud` DM) | `elevacion` (m), `altura` (m), `alcance` (NM) (ej. Cabo Higuer: `65 m`, `21 m`, `23 NM`) | Paginación WFS 2.0 (5 páginas, 4.578 luces) |
| `ca_ccg_notmar` | NAD83/WGS84 DMS (`N`/`W` → `+lat/-lon`) | `Focal Height` (m), `Structure Height` (m), `Nominal Range` (NM) | Parser DOM `html.parser` para resolver `<td />` autocerrados y `<br />` entre lat/lon en las 114 secciones |
| `se_fyrwiki` | WGS-84 DM/DMS (notación nórdica `O`/`Ö` = Este, comillas tipográficas `’`) | `Lyshöjd` (m), `Tornets höjd` (m), `Lysvidd` (M = NM) | **Corrección crítica:** excluidas citas decimonónicas referidas al **meridiano de Ferro (`~17°40' W`)** que desplazaban 11 faros suecos a `35°–39° E` (Rusia); corregido país ISO2 de faros de Escania (`Kullen`, `SE`, no `DK` histórica) e islas del Golfo de Finlandia cedidas en 1940 (`RU`) |
| `de_bsh` | `EPSG:4326` GeoJSON | S-57 `height`/`verlen` (m), `valnmr` (NM) | Deduplicación multi-escala ENC (`DE6..DE1`), unión espacial `LNDMRK_lights` (~15 m) y filtro estricto a aguas alemanas (excluidos 20 faros rusos/finlandeses de la carta general `DE1OS000.000`) |
| `uk_hes_scotland` | `EPSG:27700` (centroide polígono) → `EPSG:4326` | Sin altura/alcance | Clave única compuesta `HES_{DES_REF}_{ENT_REF}_{ENT_SEQ}` (múltiples edificios comparten `DES_REF`); separadas estructuras auxiliares (`jetty`, `cottage`, `store`) |
| `us_nps_nrhp` | `EPSG:4326` | Sin altura/alcance | Filtro anti-falsos-positivos (`Reredos of Our Lady of Light`, `Light House` TX, compañías eléctricas) y mapeo ISO2 de territorios del Pacífico (`MP`, `FM`, `VI`) |
| `us_uslhs_lenses` | DM sin signo (`+N/-W` verificado en US/PR/CU) | Longitud focal en mm | Mapeo `UK->GB`, `NF->CA`, `PR->PR`; excluidas lentes `Unknown`/`Replica` de `stations.parquet` pero preservadas todas las **572** lentes en `uslhs_fresnel_lenses.parquet` |
| `ar_shn` | WGS-84 DMS (`S`/`W`, ej. `34",6`) | Altura en m, alcance en millas náuticas | Parseada únicamente la mitad en español de Pub. H-539 (págs. 15–105) para evitar duplicación bilingüe; estación antártica (`lat <= -60`) codificada `AQ` |
| `ie_irishlights` | `EPSG:4326` | Sin altura/alcance en FeatureServer | Autoridad de toda la isla: 15 estaciones de Irlanda del Norte codificadas `GB` y 187 de la República de Irlanda `IE` |

---

## 6. Bloqueos, Permisos y Limitaciones Auditadas (Sin Evasión ni Invención)

1. **ARLHS (`wlol.arlhs.com`) — BLOQUEO DE PERMISOS / LICENCIA:** La portada de WLOL establece explícitamente: *«copyright is owned by ARLHS, LLC, but you are free to use it for any non-commercial purpose once you have obtained written permission from the ARLHS»*. Al no disponer de permiso escrito, **no se ha raspado masivamente `wlol.arlhs.com`**. Para cruce de identificadores abiertos CC0, Wikidata ya aporta 4.452 IDs ARLHS (`P2980`) en `data/raw/wikidata/`.
2. **Northern Lighthouse Board (`nlb.org.uk`) — BLOQUEO HTTP 403:** Tanto `nlb.org.uk/lighthouses/` como `/wp-json/` devolvieron `HTTP 403 Forbidden` y `msmap1.atkinsgeospatial.com` no respondió. Mitigado parcialmente con **Historic Environment Scotland (`lb_scotland.zip`, OGL-UK-3.0, 235 estructuras patrimoniales)**.
3. **Puertos del Estado (España) — SIN API ABIERTA DIRECTA:** Los dominios heredados (`faros.puertos.es`, URL antigua en `puertos.es`) devuelven 404 y no se localizó exportación CSV/JSON oficial directa. Complementado parcialmente con **IHM WFS `ms:LUCES` (4.578 luces oficiales)** + **HNGIS `DB_FE` (bandera oficial Comisión de Faros de Puertos del Estado, 197 faros históricos)**.
4. **Japón (JCG / MSIL / Tokokai) — BLOQUEO DE CLAVE API / SIN COORDENADAS:** La *Lista de Faros* de la Guardia Costera de Japón (JCG) no tiene descarga masiva abierta; la API ArcGIS v3 de MSIL (`api.msil.go.jp`) exige clave de suscripción (`Ocp-Apim-Subscription-Key`); las páginas HTML abiertas de Tokokai (`list50.html`, `japanlist01.html`, descargadas para auditoría) no incluyen coordenadas estructuradas. Cero filas fabricadas.
5. **Italia (Marina Militare / IIM / Open Data) — BLOQUEO COMERCIAL Y HTTP 502:** El *Elenco dei Fari e Segnali da Nebbia* (I.I. 3134) es publicación comercial con copyright; `marina.difesa.it` devolvió `HTTP 502`; `dati.gov.it` devolvió 0 datasets de faros/señalamentos; el endpoint SPARQL `dati.beniculturali.it` agotó el tiempo de espera. Cero filas fabricadas.
6. **Grecia (`PERIOXH_4.pdf`, `PERIOXH_5.pdf`) — PDFs ESCANEADOS SIN CAPA DE TEXTO:** 2 de los 10 PDFs regionales de `yf.hellenicnavy.gr` (Cícladas / Dodecaneso) son escaneos de imagen (0 caracteres vía `pdftotext`) y ninguno de los 10 PDFs incluye lat/lon en texto. Se extrajeron 55 monografías con texto de los otros 8 PDFs + 22 faros monumento adicionales desde `diatiritea-mnimeia/` (77 total, `lat/lon = NULL` para evitar invención; listos para unión por `ΑΕΦ` en Oleada 1).
7. **Chile (SHOA / DIRECTEMAR / CMN) — PUBLICACIÓN COMERCIAL Y KML REGIONAL:** La Pub. SHOA 3007 es de pago (`shoa.cl` devolvió HTTP 405; `geoportal.cl` MapServer devolvió 404). El recurso abierto `Monumentos Nacionales 2025` (`CC0-1.0`, `monumentos-nacionales.rar`) en `datos.gob.cl` solo contiene 25 polígonos (Región de Coquimbo), aportando 1 faro monumento geocodificado (`MH-17`, Faro Monumental de La Serena).
8. El registro nórdico de Fyrwiki es una fuente secundaria y tiene licencia propia. Queda separado del núcleo.
9. **Nota de licenciamiento heterogéneo para Oleada 5:** Los registros bajo licencias con cláusula ShareAlike (`es_hngis` CC-BY-SA-4.0, `se_fyrwiki` CC-BY-SA-3.0), no comercial (LAN, `es_ihm` © IHM) o copyright de referencia (`us_uslhs_lenses` © USLHS) conservan trazabilidad explícita en la columna `license` para poder aislarse fácilmente del núcleo `Public Domain / CC0 / CC-BY / OGL / NLOD / LOv2`.

---

## 7. Artefactos Producidos, Hashes SHA-256 y Comandos Reproducibles

### Artefactos procesados (`data/processed/national/`)

| Fichero | Tamaño | SHA-256 |
|---|---:|---|
| `stations.parquet` | 1.660.225 B | `0c9492ecac99690afe8c9ab3108e75dfed1c2c9028cfb8593ada6c8fa4bb3bb6` |
| `lan_panel.parquet` | 47.333 B | `23b88e4f1c2171254a3145187d1e7fa532c2f091337ef8dfdb441f2644789bec` |
| `flan_panel.parquet` | 85.245 B | `f70790e924abd5d04309f5022e6bf1978b320ab4e72a7c92e6c2d8c5213e9a4a` |
| `es_hngis_lighthouses.parquet` | 22.448 B | `3d408bbbe60a95e0fe1b553ca4c06d6bd78713e6699714d4c5eca8bd12661410` |
| `es_hngis_ports.parquet` | 22.759 B | `db65d86909a5d4850c84d9d4867376ba188934d76085dc293e03cdd40348c77a` |
| `uslhs_fresnel_lenses.parquet` | 69.675 B | `902f80cda76cc538425a535063d25a269f6e0447fb45191ca8362121af48e6c1` |
| `raw_manifest.json` | 150463 B | `30ec034edaf7c216fee47afe56bddbb114e1c9c767b54b244f5698ea91e255e3` |
| `normalization_metrics.json` | 10225 B | `b41707cabafb9447439341410874141724d2be5e90f5a741874da4bc9c1e91c7` |

### Hashes SHA-256 de archivos raw principales (`data/raw/national/`)
- `lan/854172_HistoricalLighthouses.zip` (121.499 B): `84acf9485181ee4c76d3c08cc8f5090fff2f01d210256fe40a2c9a828a66a953`
- `flan/F-LAN_DATASET.csv` (169.352 B): `0982ef9bdc3bc0269ecbdc3e1d3ee76b93f4361606944d78f679236ed5f70e08`
- `flan/F-LAN_Codebook.rtf` (169.451 B): `aa913f5a8b2ee9e2c70c4e057f688558786bcc3eec3a1d81c5ad5a8d5e0f1dc9`
- `es_hngis/HNGIS_Lighthouses.zip` (11.466 B): `43a70685a571eee96f5039808bcb06803d81e3c74bd7b1a0a1d603cd66d58102`
- `es_hngis/HNGIS_Ports.zip` (11.550 B): `925894fc84c176ec5c60f8fa4f0bbf08144a6c4249c46924b6fcf46de51c923d`
- `fr_merimee/merimee.csv` (100.227.312 B): `1d83496e4846a6d2269d9e6237f348df94d5e2f0b41bfec36ede2fe0171eaceb`
- `uk_hes_scotland/lb_scotland.zip` (6.552.118 B): `dbc11650b3b6515fd56a921e02725b79bfba10b3599176bc2c61d5132dcea0d5`
- `ca_parks_heritage/federal_heritage_designations_2026.csv` (13.747.002 B): `a4c56c191019e46abd8b4441a7c910bf3f7947cb8888b267e47757a71a250fdd`
- `us_uslhs_lenses/classical_lenses.html` (479.398 B): `05735766f72c9a1f935354513ce1cbf697152a05ddf613444bff962115b52718`
- `us_uslhs_lenses/operational_lenses.html` (111.547 B): `1de70082ff3fedeb51222ccc47030054f53be62e60880e26d4687de04f1eb7a3`
- `ar_shn/LibroFarosArgentinosDigital.zip` (6.898.079 B): `bc3d17a1ee881dec6c3fd2a78650abda41bfd12739f5bf438d4d01e580735299`
- `cl_cmn/monumentos_nacionales_2025.rar` (18.171 B): `a8fedabc7a74d54ada2a958e2968d9f295673b1a06e337a6a1d18d7759c92cde`
- `munoz_guerrero/zenodo_23435442.json` (6.637 B): `bbf58a86333b731bab015912a71cefef406dbaa0128f0932c007a69056804263`
*(Inventario exhaustivo de los 235 archivos raw y sus SHA-256 en `data/processed/national/raw_manifest.json`.)*

### Comandos reproducibles

```bash
# 1. Descarga / reanudación verificada por SHA-256 de todas las fuentes
/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python pipeline/national/fetch_raw.py --sources all

# 2. Normalización y generación de stations.parquet, subtablas sin pérdida y manifiestos
/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python pipeline/national/normalize.py

# 3. Suite de pruebas unitarias, geográficas, de unidades, fechas y hashes SHA-256
/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m unittest discover -s pipeline/national -p "test_*.py" -v
```
