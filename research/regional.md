# Inventario, Auditoría de Licencias/Semántica Temporal y Contraste Regional — Asia, África y América Latina (`pipeline/regional/`)

**Límite de integración.** Las coincidencias de la extracción regional se conservan como hipótesis. La base de consulta solo acepta como candidatos los vínculos que vuelvan a pasar las reglas de [registers.py](../pipeline/registers.py). En particular, la disponibilidad pública de una API en Colombia, Brasil o Argentina no demuestra por sí misma una licencia compatible. Esas tres fuentes quedan fuera del paquete principal. Las estructuras de KHOA no añaden por sí solas faros al núcleo. Las fechas no sobrescriben las de las estaciones.

**Fecha de ejecución verificada:** 15 de diciembre de 2026
**Alcance:** Descubrimiento respetuoso, descarga real cacheada con hash SHA-256, normalización con separación estricta de licencias y semántica temporal, y contraste geográfico/nominal conservador frente a `data/processed/global/stations.parquet` (estrictamente en modo **solo lectura**) de **14 fuentes primarias oficiales** de Asia, África y América Latina no cubiertas por `research/national.md` ni `research/vintages.md`.
**Exclusiones respetadas:** Cero Wikimedia/OSM, cero MSI NGA (`HTTP 503`), cero ARLHS, cero duplicación de `data/raw/{national,vintages}/`, cero evasión de bloqueos/Cloudflare, cero credenciales y cero contactos externos.

---

## 1. Resumen Ejecutivo de Métricas Medidas

| Métrica auditada (`data/processed/regional/`) | Valor medido |
|---|---:|
| **Registros normalizados (`stations.parquet`)** | **5.813** |
| **Fuentes primarias oficiales integradas** | **14** (11 autoridades nacionales / regionales) |
| **Países y territorios cubiertos** | **26 códigos ISO-3166-1 alpha-2 + `XX` (41 arrecifes/islotes oceánicos en ENC KHOA)** |
| **Distribución macro-regional** | **Asia:** 4.227 · **América Latina:** 1.547 · **África:** 39 |
| **Registros con coordenadas WGS-84 válidas (`lat`, `lon`)** | **5.642** (97,06 %) |
| **Con identificador Admiralty normalizado (`adm_id`)** | **232** (`in_dgll`: 144 · `ar_shn_wfs`: 60 · `jp_jcg_supplements`: 16 · `uy_sohma`: 12) |
| **Con `year_first_lit` (primer encendido inequívoco auditado fila a fila)** | **55** (`ar_shn_wfs`: 33 · `in_dgll`: 15 · `tw_motcmpb`: 6 · `tr_kegm`: 1) |
| **Con `year_tower_built` (torre actual / reconstruida, separada de primer encendido)** | **148** (`in_dgll`: 69 · `tw_motcmpb`: 27 · `ar_shn_wfs`: 23 · `tr_kegm`: 17 · `uy_sohma`: 12) |
| **Con `year_station_established` (puesta en servicio / establecimiento sin prueba de primer encendido)** | **210** (`in_dgll`: 170 · `ma_equipement`: 32 · `tr_kegm`: 7 · `tw_motcmpb`: 1) |
| **Con `year_first_construction` / `year_install_or_repair` / `year_modernized`** | **9** / **672** (`co_dimar`) / **19** |
| **Óptica Fresnel (`fresnel_order` / distancia focal `optic_focal_mm`)** | **36** órdenes Fresnel (`in_dgll`) · **143** focales en mm (`in_dgll`: 130 · `tr_kegm`: 13) |
| **Ficheros raw cacheados verificados por SHA-256 (`raw_manifest.json`)** | **1.170** (incl. 211/211 Master Ledgers PDF de India DGLL y 611/611 fichas KEGM Turquía) |
| **Uso real de disco (`data/{raw,processed}/regional/`)** | **206,53 MB** (204,41 MB raw + 2,12 MB procesados; **31,8 %** del tope de 650 MB) |
| **Contraste conservador vs. `global/stations.parquet` (15.329 filas intactas)** | **1.086** confirmados (**888** estaciones globales únicas) · **696** cuarentenados por mera proximidad (≤ 500 m) · **3.547** cobertura espacial estrictamente nueva (> 1.000 m; **2.062** faros/torres mayores) |
| **Pruebas automatizadas (`pipeline/regional/test_regional.py`)** | **14 / 14 `OK`** (0,343 s) |

### Distribución por código de país (ISO-3166-1 alpha-2)
`KR`: 1.975 · `CO`: 750 · `JP`: 728 · `TR`: 611 · `EC`: 386 · `BR`: 326 · `ID`: 213 · `IN`: 211 · `CN`: 136 · `KP`: 107 · `AR`: 68 · `TW`: 53 · `PH`: 47 · `XX` *(aguas oceánicas / arrecifes ENC)*: 41 · `MA`: 39 · `MY`: 33 · `RU`: 30 · `TH`: 18 · `VN`: 17 · `UY`: 12 · `AQ`: 5 · `BN`: 2 · `FM`: 1 · `HK`: 1 · `KH`: 1 · `MO`: 1 · `PW`: 1.

> **Línea base global en estos 26 países (`data/processed/global/stations.parquet`):** De las **3.814** estaciones presentes en el catálogo global base en esos 26 países, **`year_first_lit` = 0** y **`year_tower_built` = 0** (solo existen 706 fechas `p571` de Wikidata sin depurar). La ingesta regional inaugura cobertura oficial con coordenadas, fechas separadas semánticamente y especificaciones Fresnel en regiones prácticamente ausentes de `national/` y `vintages/`.

---

## 2. Catálogo de las 14 Fuentes Primarias Oficiales y Separación de Licencias

Cada fila conserva su procedencia atómica (`source`, `license`, `license_tier`, `license_url`, `raw_file`, `raw_sha256`), sin mezclar atributos de distintas licencias en una misma fila (`license_schema.json`), y se particiona físicamente en **3 ficheros Parquet disjuntos** que suman exactamente las **5.813** filas de `stations.parquet`:

- **`stations_permissive.parquet`** (**4.554 filas**, 9 fuentes): `public_domain_cc0` (2.887) + `permissive_attribution` (1.667).
- **`stations_sharealike_odbl.parquet`** (**39 filas**, 1 fuente): `sharealike_odbl` (Marruecos `data.gov.ma`, `ODC-ODbL-1.0`).
- **`stations_restricted_reference.parquet`** (**1.220 filas**, 4 fuentes): `restricted_reference` (portales estatales con derechos reservados o licencia no especificada; uso exclusivo de referencia e investigación, nunca mezclados en el núcleo redistribuible).

| Fuente (`source`) | Región / Países | Organismo oficial y URL primaria directa | Cosecha | Filas | Coords | `adm_id` | `first_lit` | `tower_built` | `est.` | Otros campos clave | Nivel de licencia (`license_tier`) y licencia verificada |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| **`kr_khoa_lndmrk`** | Asia (`KR` 1.644, `JP` 256, `ID` 211, `CN` 135, `KP` 107, `PH` 44, `XX` 41, `MY` 33, `RU` 29, `TH` 18, `TW` 17, `VN` 16, otros 7) | KHOA / MOF Corea (`data.go.kr` PK `15130184`, S-57 `VI_LNDMRK_P.shp` filtrado a `FUNCTN=FNN033` y deduplicado multi-escala desde 3.214 entidades) — https://www.data.go.kr/data/15130184/fileData.do | 2025-08-11 | **2.558** | 2.558 | 0 | 0 | 0 | 0 | 1.654 alturas de torre (`verlen`); `EPSG:5179 → 4326` | **`public_domain_cc0`** · KOGL sin restricciones (`이용허락범위 제한 없음`) |
| **`kr_mof_busan`** | Asia (`KR` 314) | Busan Regional Office of Oceans & Fisheries (`data.go.kr` PK `15144073`) — https://www.data.go.kr/data/15144073/fileData.do | 2025-06-23 | **314** | 314 | 0 | 0 | 0 | 0 | 50 faros (`등대`), 250 balizas pilar (`등주`), 11 balizas, 2 boyas | **`public_domain_cc0`** · KOGL sin restricciones (`이용허락범위 제한 없음`) |
| **`kr_khoa_litflt`** | Asia (`KR` 15) | KHOA / MOF Corea (`data.go.kr` PK `15130182`, S-57 `VI_LITFLT_P.shp`) — https://www.data.go.kr/data/15130182/fileData.do | 2025-08-11 | **15** | 15 | 0 | 0 | 0 | 0 | 15 faros flotantes / boyas ODAS | **`public_domain_cc0`** · KOGL sin restricciones (`이용허락범위 제한 없음`) |
| **`co_dimar`** | LatAm (`CO` 750) | DIMAR Colombia `DATOSABIERTOS` (`Ayudas_Navegacion_Publica` 420 + `Privada` 330) — https://ide.dimar.mil.co/serveridem/rest/services/DATOSABIERTOS | 2026-12 | **750** | 750 | 0 | 0 | 0 | 0 | 66 faros, 9 luces sector, 53 puerto, 28 balizas, 22 enfil., 568 boyas; 709 `focal_m`, 674 `range_nm`, 672 `install/repair` | **`permissive_attribution`** · DIMAR Datos Abiertos (atribución) |
| **`jp_jcg_supplements`** | Asia (`JP` 408, `PH` 3, `ID` 2, `KR` 2, `CN` 1, `RU` 1, `VN` 1) | Japan Coast Guard — Suplementos *List of Lights* Vols. 1 y 2 (`41` PDFs publicados 2025–2026; 425 entradas deduplicadas a 418) — https://www1.kaiho.mlit.go.jp/shoshi/toudai/j_toudai.html | 2025–2026 | **418** | 375 | 16 | 0 | 0 | 0 | 125 faros, 168 balizas, 73 luces, 40 boyas; 351 `focal_m`, 371 `range_nm`, 358 `char` | **`permissive_attribution`** · Japan PDL-1.0 (verificado en https://www.kaiho.mlit.go.jp/questions/post-1.html) |
| **`br_ibge_bc250`** | LatAm (`BR` 326) | IBGE Base Cartográfica Contínua 1:250.000 (`CCAR:BC250_2025_hdv_sinalizacao_p`) — https://geoservicos.ibge.gov.br/geoserver/wfs | 2025 | **326** | 326 | 0 | 0 | 0 | 0 | 326 `Farol ou farolete` (185 Farol, 79 Farolete y 62 sin clase inequívoca en el nombre) | **`permissive_attribution`** · IBGE (`Fees=NONE; AccessConstraints=NONE`) |
| **`ar_shn_wfs`** | LatAm (`AR` 68, `AQ` 5) | Servicio de Hidrografía Naval Argentina Geoportal WFS (`SHN:faros`, vs. solo 30 en `national/ar_shn`) — https://geoportal.shn.gob.ar/geoserver/wfs | 2026-12 | **73** | 73 | 60 | **33** | **23** | 0 | 63 narrativas `HISTORIA` completas, 60 `tower_m`, 63 `char` | **`permissive_attribution`** · IDERA / SHN WFS Abierto (`© SHN`) |
| **`jp_jcg_meiji`** | Asia (`JP` 64) | Japan Coast Guard — 64 faros históricos de la era Meiji (1868–1912) — https://www.kaiho.mlit.go.jp/soshiki/koutsuu/toudai/meiji/top.html | 2026 | **64** | 0 | 0 | 0 | 0 | 0 | 64 `historic_lighthouse` con prefectura y distrito JCG (sin coords ni año exacto) | **`permissive_attribution`** · Japan PDL-1.0 |
| **`tw_motcmpb`** | Asia (`TW` 36) | Maritime and Port Bureau, MOTC Taiwán (36/36 fichas oficiales completas) — https://www.motcmpb.gov.tw/Lighthouse?siteId=1&nodeId=50091 | 2026-12 | **36** | 36 | 0 | **6** | **27** | 1 | 35 faros + 1 baliza; 36 `tower_m`, 34 `focal_m`, 34 `range_nm`, 36 `char`, 4 `first_const` | **`permissive_attribution`** · Taiwan OGDL-1.0 (compatible CC-BY-4.0) |
| **`ma_equipement`** | África (`MA` 39) | Ministère de l'Équipement et de l'Eau de Marruecos (`phares-vf.xlsx` + metadatos CKAN) — https://data.gov.ma/fr/datasets/liste-des-phares-au-royaume-du-maroc | 2024 | **39** | 0 | 0 | 0 | 0 | **32** | 19 faros mayores + 20 faros costeros; 39 `range_nm`, 39 `char` (sin coords) | **`sharealike_odbl`** · `ODC-ODbL-1.0` (verificado en `package_show.json`) |
| **`tr_kegm`** | Asia (`TR` 611) | Directorate General of Coastal Safety Turquía (KEGM; 611/611 fichas, 28 `Tarihi Fenerler` vía pestaña `Place_1`) — https://www.kiyiemniyeti.gov.tr/seyir_yardimcilari | 2026-12 | **611** | 595 | 0 | **1** | **17** | 7 | 581 faros, 28 faros históricos otomanos, 2 boyas; 597 `focal_m`, 607 `range_nm`, 609 `char`, 13 `optic_mm` | **`restricted_reference`** · Portal estatal KEGM (copyright / no especificada) |
| **`ec_inocar`** | LatAm (`EC` 386) | INOCAR / SUTPLA Ecuador (`AYUDAS_INOCAR_24/FeatureServer/12`, incl. 34 en Galápagos) — https://services9.arcgis.com/jqcbmuzMxQR7OuE2/arcgis/rest/services/AYUDAS_INOCAR_24/FeatureServer/12 | 2024 | **386** | 386 | 0 | 0 | 0 | 0 | 48 faros, 7 luces sector, 23 balizas, 16 enfil., 279 boyas, 13 aux. | **`restricted_reference`** · ArcGIS público sin licencia declarada |
| **`in_dgll`** | Asia (`IN` 211) | Directorate General of Lighthouses & Lightships India (9 direcciones regionales; **211/211 HTML + 211/211 Master Ledgers PDF**, 100 % con capa de texto) — https://www.dgll.nic.in/ | 2026-12 | **211** | 202 | **144** | **15** | **69** | **170** | **36 órdenes Fresnel**, **130 focales mm**, fabricante óptico (Chance Bros., BBT, Pharos), 171 `focal_m`, 104 `tower_m`, 182 `char`, 3 `first_const` | **`restricted_reference`** · Portal oficial DGLL (*All Rights Reserved*) |
| **`uy_sohma`** | LatAm (`UY` 12) | Armada Nacional del Uruguay — SOHMA (*Lámina 59: Faros del Uruguay*, ed. 2021) — https://sohma.armada.mil.uy/attachments/article/305/LAMINA_59_FAROS_DEL_URUGUAY_2021.pdf | 2021 | **12** | 12 | 12 | 0 | **12** | 0 | 12 faros mayores costeros; 12 `focal_m` (msnm), 12 `range_nm`, 2 `first_const` | **`restricted_reference`** · SOHMA *2021 Todos los Derechos Reservados* |

### Notas cartográficas y de calidad en origen (sin correcciones silenciosas)
1. **Atribución de país real en ENC multi-escala (`kr_khoa_lndmrk` y `jp_jcg_supplements` Vol. 2):** Las cartas ENC de banda 1/2 de KHOA cubren Asia Oriental y el Sudeste Asiático (incluyendo 107 estructuras en Corea del Norte `KP`, 256 en Japón, 211 en Indonesia, 135 en China, 44 en Filipinas, 33 en Malasia, 29 en Rusia, 18 en Tailandia, 17 en Taiwán y 16 en Vietnam), y el Vol. 2 de JCG incluye avisos internacionales (`PH`, `ID`, `KR`, `CN`, `RU`, `VN`). Cada punto se geolocaliza contra Natural Earth 10m (`data/raw/geo/ne_10m_admin_0_countries.geojson`, proyectado en `EPSG:3857` con margen costero de 80 km); los 41 arrecifes/islotes oceánicos a > 80 km (Spratly, Pratas, Okinotorishima, mar de Java) se codifican honestamente como `XX` en vez de atribuirlos falsamente a `KR`.
2. **Errata verificada en CSV oficial de Busan (`kr_mof_busan`):** El registro `A00029` (`동암어항방파제등대`, dirección oficial Gijang-gun, Busan) publica literalmente `35-11-42.1N, 126-13-37.0E` (`126°E` en lugar de `129°E`) en el fichero oficial de `data.go.kr`. No se altera silenciosamente; queda preservado tal cual en origen y verificado explícitamente por prueba unitaria.
3. **India DGLL (`in_dgll`) — 9/211 registros sin coordenadas (`NULL`):** 202/211 Master Ledgers (95,7 %) presentan coordenadas WGS-84 válidas tras normalizar variantes tipográficas reales de los PDFs indios (`〫` U+302B, `ᵒ` U+1D52, `\uf0b0` fuente Symbol, superíndice `0` como `120 54.87'N` / `22029 3"N`, comillas invertidas y acento grave `` ` ``). Los 9 registros dejados intencionadamente en `NULL` son exactamente: **3 estaciones terrestres LORAN-C/DGPS** sin campo de posición en el PDF (`Bishnupur`, `Diamond Harbour Loran C`, `Patpur Loran C`) y **6 PDFs con errata sexagesimal en origen (`segundos ≥ 60`)** (`Karaikal 54'99"`, `Passipattinam 04'71"`, `Murud Janjira 18'85"`, `Valsad Khadi 37'80'`, `Vypin 59'82"`, `Ravaport 29'60"`), rechazados deliberadamente para no adivinar si el escribiente pretendía minutos decimales o DMS.
4. **Suplementos JCG (`jp_jcg`):** De los 97 enlaces `*txt.pdf` presentes en la tabla HTML estática de `j_toudai.html`, 41 corresponden a suplementos publicados 2025–2026 (descargados 41/41) y los otros 56 son huecos de numeración retirados o aún no emitidos que devuelven HTTP 404.
5. **Taiwán MOTCMPB (`tw_motcmpb`):** Se corrigió la captura de encabezados `北緯(WGS84):` / `東經(WGS84):` (donde la versión preliminar había leído el `84` de `WGS84`) y el typo oficial `120° 21'.991`, obteniendo coordenadas exactas para los 36/36 faros (incluyendo Isla Taiping en 10,375°N, 114,363°E).

---

## 3. Auditoría de Semántica Temporal (Cero Confusión Construcción/Reconstrucción ↔ Primer Encendido)

En cumplimiento estricto de `AGENTS.md` (trampa `Wikidata P571`), **ninguna fecha de construcción, establecimiento, reparación, relevamiento ENC o torre reemplazada se asigna jamás a `year_first_lit`**. Los **55** valores finales de `year_first_lit` fueron auditados uno a uno con cita literal (`date_evidence_quote`):

| Fuente | Política temporal aplicada | Verificación y ejemplos concretos |
|---|---|---|
| **`ar_shn_wfs`** (`33` `year_first_lit`, `23` `year_tower_built`) | Solo verbos explícitos `librado al servicio` / `puesto en servicio` / `inaugurado` (resolviendo `"del mismo año"` / `"de ese año"`) entran en `year_first_lit`. `construido` / `iniciaron trabajos` / torres posteriores entran en `year_tower_built`. | *Faro San Juan del Salvamento*: `first_lit=1884` (`25 de mayo de 1884 fué puesto en servicio`). *Faro Buen Suceso*: `first_lit=1916`, torre reconstruida `tower_built=1928`. *Faro San Antonio*: `tower_built=1891`, `first_lit=1892`. |
| **`in_dgll`** (`15` `year_first_lit`, `69` `year_tower_built`, `170` `year_station_established`, `3` `year_first_construction`) | El campo *Date of commissioning* del Master Ledger refleja con frecuencia la **torre actual reconstruida** (p. ej. Chennai `10-01-1977` para la 4.ª torre, frente a la 1.ª torre de `1796`), por lo que va a `year_station_established` o `year_tower_built`, **nunca** a `year_first_lit`. Para `year_first_lit` se exige verbo explícito de encendido en la narrativa HTML, se bloquean décadas/siglos (`1800's`, `1860‟s`), se bloquean frases de sustitución (`new light`, `new lighthouse`, `replacing`) y se comprueba la narrativa completa para impedir que una torre posterior contamine un emplazamiento con luz anterior. | *Chennai*: `first_lit=1796`, `tower_built=1977`. **Puducherry**: `first_lit=1836` (*"first beamed light on 1st September 1836"*), `tower_built=1979` (**vs. `Wikidata P571=1979`, +143 años de sesgo de torre reconstruida**). *Vengurla Point*: `first_lit=1869`, `tower_built=1968`. *Sagar Island* (`constructed in 1821`) y *Diu-head* (`old Lighthouse constructed in 1882`, `new lighthouse 1969`) quedan excluidos de `year_first_lit` y pasan a `year_first_construction` / `year_tower_built`. |
| **`tw_motcmpb`** (`6` `year_first_lit`, `27` `year_tower_built`, `4` `year_first_construction`) | Solo `點燈啟用` / `點燈發光` / `完工啟用` **sin** cláusula de reconstrucción (`重建`, `改建`, `另建`) ni predecesor > 2 años anterior entran en `year_first_lit`. `完工` / `建造` van a `year_tower_built`. | *Kaohsiung* (construido `1883`, reconstruido `1918 完工點燈`) y *Qilaibi* (`1931` → `1964`): protegidos (`year_first_lit=NULL`, `year_tower_built=1918/1964`). Confirmados: *Wuqiu* (`1875`), *Eluanbi* (`1883`), *Pengjia* (`1909`), *Sandiaojiao* (`1935`), *Keelung Island* (`1980`), *Taiping* (`2015`). |
| **`tr_kegm`** (`1` `year_first_lit`, `17` `year_tower_built`, `7` `year_station_established`) | `yapılmıştır` / `inşa edilmiştir` → `year_tower_built`; `tesis edilmiştir` → `year_station_established`; anécdotas de naufragios (p. ej. galeón de `1755` en Ahırkapı) excluidas. | Único encendido inequívoco: *Sivrice Feneri* (`01.01.1863 ... hizmete girmiştir`). |
| **`ma_equipement`** (`0` `year_first_lit`, `32` `year_station_established`) | La columna única `Date de mise en service` mezcla faros originales (Cap Spartel `1864`) con torres modernas de reemplazo (Cap Boujdour `1956`). | Conservada íntegramente en `year_station_established` (`year_first_lit = 0`). |
| **`uy_sohma`** (`0` `year_first_lit`, `12` `year_tower_built`, `2` `year_first_construction`) | La tabla oficial rotula la columna explícitamente como `CONSTRUCCIÓN` (separando `Original Año` y `Actual Año`, p. ej. Isla de Flores y José Ignacio). | `year_first_lit = 0`; `ALTURA` verificada como elevación focal msnm (Cerro de Montevideo = `148 m`). |
| **`co_dimar`**, **`kr_khoa_*`**, **`jp_jcg_meiji`** (`0` `year_first_lit`) | `Fecha_Ins_Cons_Rep` (Colombia) es fecha operativa de instalación/reparación (`672` en `year_install_or_repair`); `sordat` (KHOA S-57) es fecha de relevamiento ENC (excluida); la tabla Meiji de JCG solo acredita rango `1868–1912` sin año exacto. | Cero contaminación en `year_first_lit` ni `year_tower_built`. |

---

## 4. Contraste Conservador frente a `data/processed/global/stations.parquet`

El script `pipeline/regional/compare.py` lee `data/processed/global/stations.parquet` (**15.329** filas, SHA-256 `b82d7ee9c5fe2ac21308a00eb36e1f2c499be0d9208df3e12d6c6bb570ed8309`, **verificado idéntico antes y después**) y escribe el resultado íntegro en el archivo separado `data/processed/regional/global_station_crossmatch.parquet`.

### Reglas anti-proximidad aplicadas
1. **Nunca confirmar identidad por cercanía geográfica sola:** Todo registro regional a ≤ 500 m de una estación global sin coincidencia Admiralty ni corroboración nominal queda en cuarentena como **`proximity_only_unverified`** (`identity_confirmed = False`, `global_station_id = NULL`).
2. **Corroboración Admiralty (`corroborated_admiralty`):** Exige coincidencia exacta de `adm_id` normalizado **y** distancia ≤ 2.500 m (si supera 2.500 m, se cuarentena como `admiralty_id_far_mismatch`, `9` casos).
3. **Corroboración nominal + posicional (`corroborated_name_position`):** Exige similitud nominal tras plegado multilingüe (turco `İ/ı/ş/ğ/ç/ö/ü`, acentos, CJK/Hangul, eliminación de genéricos náuticos) **y** distancia ≤ 1.500 m (o ≤ 5.000 m con `seq ≥ 0,88`, token distintivo compartido y país compatible), sin competidor próximo equivalente.
4. **Cobertura espacial estrictamente nueva (`strict_new_spatial_coverage`):** Exige coordenadas válidas, `identity_confirmed = False`, no estar en cuarentena **y** distancia a la estación global más cercana **> 1.000 m**. De este modo, los registros en alfabetos no latinos cercanos a estaciones globales (como 32/36 faros de Taiwán en chino tradicional a 0,6–102 m de sus equivalentes en inglés en `global/stations.parquet`) quedan correctamente cuarentenados y **jamás** inflan la cobertura nueva.

### Resultados medidos por fuente (priorizando cobertura nueva y enriquecimiento)

| Fuente (`source`) | Licencia (`tier`) | Total | Confirmados (`únicos global`) | Cuarentena prox. ≤ 500 m | Cuarentena ambig. / ADM > 2,5 km | **Cobertura nueva > 1 km** | **De ellos faros/torres mayores** | +`first_lit` a global | +`tower_built` a global | +`Fresnel/mm` a global | Mediana dist. conf. (m) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`kr_khoa_lndmrk`** | `public_domain_cc0` | 2.558 | 367 (258) | 468 | 7 | **1.527** | **1.527** | 0 | 0 | 0 | 107,4 |
| **`co_dimar`** | `permissive_attribution` | 750 | 91 (59) | 24 | 0 | **598** | **11** | 0 | 0 | 0 | 433,5 |
| **`tr_kegm`** | `restricted_reference` | 611 | 146 (111) | 74 | 19 | **329** | **328** | 0 | 12 | 8 | 139,5 |
| **`ec_inocar`** | `restricted_reference` | 386 | 35 (35) | 27 | 0 | **307** | **10** | 0 | 0 | 0 | 16,2 |
| **`jp_jcg_supplements`** | `permissive_attribution` | 418 | 47 (34) | 7 | 3 | **305** | **80** | 0 | 0 | 0 | 567,9 |
| **`kr_mof_busan`** | `public_domain_cc0` | 314 | 0 (0) | 8 | 0 | **296** | **40** | 0 | 0 | 0 | — |
| **`br_ibge_bc250`** | `permissive_attribution` | 326 | 139 (136) | 41 | 7 | **133** | **35** | 0 | 0 | 0 | 41,1 |
| **`in_dgll`** | `restricted_reference` | 211 | 168 (167) | 4 | 8 | **27** | **21** | **12** | **62** | **118** | 233,8 |
| **`kr_khoa_litflt`** | `public_domain_cc0` | 15 | 1 (1) | 0 | 0 | **14** | **0** | 0 | 0 | 0 | 1.292,6 |
| **`ar_shn_wfs`** | `permissive_attribution` | 73 | 61 (61) | 3 | 1 | **7** | **7** | **31** | **22** | 0 | 42,2 |
| **`tw_motcmpb`** | `permissive_attribution` | 36 | 0 (0) | 32 | 0 | **4** | **3** | 0 | 0 | 0 | — |
| **`uy_sohma`** | `restricted_reference` | 12 | 4 (4) | 8 | 0 | **0** | **0** | 0 | 4 | 0 | 31,6 |
| **`ma_equipement`** | `sharealike_odbl` | 39 | 25 (25) | 0 | 6 | **0** | **0** | 0 | 0 | 0 | — *(sin coords)* |
| **`jp_jcg_meiji`** | `permissive_attribution` | 64 | 2 (2) | 0 | 0 | **0** | **0** | 0 | 0 | 0 | — *(sin coords)* |
| **TOTAL** | **4 niveles separados** | **5.813** | **1.086 (888)** | **696** | **51** | **3.547** | **2.062** | **43** | **100** | **126** | — |

- **Subconjunto estrictamente permisivo (`public_domain_cc0` + `permissive_attribution`, 4.554 filas):** **2.884** registros de cobertura espacial estrictamente nueva (> 1.000 m), **708** identidades confirmadas (**546** estaciones globales únicas), y **+31** `year_first_lit` / **+22** `year_tower_built` añadidos a estaciones globales con `year_first_lit = NULL`.
- **Auditoría empírica `Wikidata P571` vs. primer encendido oficial (`n = 31` pares comparables confirmados):**
  - **27** coinciden exactamente (`diff = 0`, mediana `0,0` años).
  - **1** sesgo positivo grave de torre reconstruida en Wikidata: **Pondicherry / Puducherry (`in_dgll`)** (`P571 = 1979` vs. primer encendido oficial `1836`, **+143 años**).
  - **3** casos donde `P571` registra un hito previo al primer encendido operativo: **Kanhoji Angre (`in_dgll`)** (`P571 = 1852` por una baliza *no iluminada* demolida inmediatamente, vs. primer encendido `1867`, `-15` años); **Faro Punta Norte (`ar_shn_wfs`)** (`P571 = 1917` vs. `1925`, `-8` años); **Kadalur Point (`in_dgll`)** (`P571 = 1907` inicio de obras vs. encendido `1909`, `-2` años).

---

## 5. Registro de Bloqueos, Indisponibilidades y Rechazos por Licencia (`data/raw/regional/probe_log.json`)

Todos los bloqueos técnicos y restricciones legales fueron respetados estrictamente sin evasión ni raspado abusivo:

| País | Autoridad / Portal sondeado | URL sondeada | Estado medido (2026-12-15) | Evidencia y mitigación |
|---|---|---|---|---|
| **BR** | Marinha do Brasil — CHM/DHN (*Lista de Faróis DH2*) | https://www.marinha.mil.br/chm/publicacoes-de-auxilio-a-navegacao/lista-de-farois | `blocked_cloudflare_403` | HTTP 403 reto JS Cloudflare (*"Just a moment..."*); publicación DH2 comercial vía EMGEPRON. **Mitigado** con IBGE WFS oficial 2025 (`326` faros, `Fees=NONE`). |
| **BR** | Marinha do Brasil — IDEM-DHN GeoServer WFS | https://idem.marinha.mil.br/geoserver/wfs?service=WFS&version=2.0.0&request=GetCapabilities | `no_lighthouse_layer` | HTTP 200 (133 capas oceanográficas/ENC); 0 capas de faros o señalización. |
| **BR** | Náutica Aberta *(derivado web secundario de DH2)* | https://www.nauticaaberta.org/termos/ | `rejected_license_restriction` | Cláusula explícita en `/termos/`: *"Não há licença aberta concedida: copiar, republicar ou derivar este material depende de autorização."* Respetado: **0 filas ingestadas**. |
| **BR** | `dados.gov.br` API / LUME UFRGS | https://dados.gov.br/dados/api/publico/conjuntos-dados | `blocked_auth_401_and_timeout` | API pública devolvió HTTP 401 sin credencial; `lume.ufrgs.br` venció por `ReadTimeout`. |
| **PE** | Marina de Guerra del Perú — DHN / DIHIDRONAV | https://www.dhn.mil.pe/Archivos/desena/kmz/DESENA.rar | `unavailable_404_502_dns_418` | `DESENA.rar` → HTTP 404; `geoportal.dhn.mil.pe` → HTTP 502; `www.spincam.dhn.mil.pe` → error DNS; `datosabiertos.gob.pe` → HTTP 418; `idep.gob.pe/geovisor` → HTTP 403. |
| **ZA** | South African Navy Hydrographic Office (SANHO), TNPA y SAHRA | https://www.sanho.co.za/ | `unavailable_404_timeout_403` | `sanho.co.za` redirige a `/default.htm` (HTTP 404; SAN HO-1 es de pago); `transnetnationalportsauthority.net`, `sahris.sahra.org.za` y `egis.environment.gov.za` dieron timeout; `data.gov.za` falló DNS; `sanparks.org` HTTP 403; `transnet.net/TNPA` sin descargables. |
| **EG** | Egyptian Navy Hydrographic Dept. (ENHD) & EAMS | https://www.enhd.gov.eg/ | `unavailable_500_empty` | `enhd.gov.eg` HTTP 500; `eams.gov.eg` HTTP 200 sin tablas descargables de faros. |
| **DZ** | ONSM Argelia | https://www.onsm-dz.com/ | `unavailable_502` | HTTP 502 error de servidor origen. |
| **TN / MU** | Portales de Datos Abiertos de Túnez y Mauricio | https://catalog.data.gov.tn/ · https://data.govmu.org/ | `zero_matching_datasets` | API CKAN HTTP 200 con `count = 0` para `phare` / `lighthouse`. |
| **MX** | SEMAR México (*Cuaderno de Faros* / DIGAOHM) | https://www.gob.mx/semar/articulos/cuaderno-de-faros | `unavailable_404_502` | HTTP 404 en artículo SEMAR; `digaohm.semar.gob.mx` y `api.datos.gob.mx` devolvieron HTTP 502. |
| **HK / SG / MY** | Marine Dept. HK, MPA Singapur, Marine Dept. Malasia | https://data.gov.hk/ · https://api-production.data.gov.sg/ · https://www.marine.gov.my/jlm/ | `zero_matching_datasets` / `404` / `400` | `0` datasets abiertos de faros en HK y SG; `mpa.gov.sg` y `marine.gov.my/jlm/` HTTP 404; `api.data.gov.my` HTTP 400. |

---

## 6. Inventario de Artefactos Procesados (SHA-256) y Reproducibilidad

- **Uso de disco total:** `data/raw/regional/` = **214.344.622 B** (204,41 MB, 1.170 ficheros con `.meta.json`) + `data/processed/regional/` = **2.219.369 B** (2,12 MB) = **216.563.991 B (206,53 MB)** ≤ 650 MB.
- **Inmutabilidad verificada de `data/processed/global/stations.parquet`:** SHA-256 = `b82d7ee9c5fe2ac21308a00eb36e1f2c499be0d9208df3e12d6c6bb570ed8309` (intacto).

| Artefacto (`data/processed/regional/`) | Bytes | SHA-256 | Propósito |
|---|---:|---|---|
| `stations.parquet` | 489.112 | `4f14bf80754d5a834ad836bf94ffca42dfabea5c923599d624ed9e994b313626` | Tabla canónica unificada (5.813 filas × 39 cols) con licencia por fila y fuente |
| `stations_permissive.parquet` | 292.263 | `115ac6bd892653d82961933e1effb69c22676167269e551053b25f32642563f2` | Partición disjunta redistribuible (4.554 filas: `public_domain_cc0` + `permissive_attribution`) |
| `stations_sharealike_odbl.parquet` | 26.770 | `a6100c7a81be992f4da2e05acc685cc44df949b8e0c8ed8dfb38f540f85dae81` | Partición disjunta ShareAlike (39 filas: `ma_equipement`, `ODC-ODbL-1.0`) |
| `stations_restricted_reference.parquet` | 213.135 | `5eab6bf10e2abb7df8b578309eb70040e98f037f5be100f7d48e93176f0754bd` | Partición disjunta solo referencia (1.220 filas: `in_dgll`, `tr_kegm`, `ec_inocar`, `uy_sohma`) |
| `global_station_crossmatch.parquet` | 396.171 | `9d3331e4dfd499a167681568a6fe109623e96a15b3287eee73360b37e5d3c9c4` | Contraste conservador (5.813 filas) vs. `global/stations.parquet`, sin modificarlo |
| `raw_manifest.json` | 766.909 | `79feae81508eee97a520b027521d305d90ef2e92d29f39f6f624f9fb81917ab0` | Manifiesto SHA-256, URL, HTTP status, licencia y timestamp UTC de los 1.170 originales |
| `normalization_metrics.json` | 16.144 | `470ce130629ffc84c55b4760b54a59de9f96fa6d0425f8c310e61bc8667232a0` | Métricas completas por fuente, país, continente, licencia y campos temporales/ópticos |
| `crossmatch_summary.json` | 12.030 | `b45a18141d3bbdf2d8a968ccb6411c3b453d4dd5c4243c536f63c9947ad1aab4` | Resumen del contraste conservador, cuarentenas, cobertura nueva y auditoría `P571` |
| `license_schema.json` | 6.835 | `de4ebdb2d4d8484a1e81e2feea639d222e08f080205050f5228c021c79c2e92a` | Contrato de separación de licencias por fuente, fila y herencia por campo |

### Comandos de reproducción íntegra

```bash
# 1. Descarga reanudable y verificada por SHA-256 de las 14 fuentes (respeta caché y límite de 650 MB)
PYTHONPATH="$PWD/_local/deps:$PWD" /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.regional.fetch --sources all

# 2. Normalización en Parquet con separación física de licencias y semántica temporal estricta
PYTHONPATH="$PWD/_local/deps:$PWD" /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.regional.normalize

# 3. Contraste geográfico/nominal/Admiralty conservador contra global/stations.parquet (solo lectura)
PYTHONPATH="$PWD/_local/deps:$PWD" /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.regional.compare

# 4. Suite de 14 pruebas unitarias y de integridad (SHA-256, 650 MB, licencias, fechas, coordenadas, anti-proximidad)
PYTHONPATH="$PWD/_local/deps:$PWD" /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m unittest discover -s pipeline/regional -p "test_*.py" -v
```

## Revisión de BC250 posterior al ensayo de transferencia

En los 326 objetos de la capa brasileña figura la misma clase mixta. Se retiró el valor automático de faro en 141 casos. Los apartados [2.15 y 2.16 de NORMAM-601 de la Marinha do Brasil](https://www.marinha.mil.br/sites/default/files/atos-normativos/dhn/normam/normam-601.html) diferencian las dos señales por alcance luminoso, con el límite de diez millas. En la normalización solo se utiliza el primer término explícito del nombre. No se etiquetan con el alcance NGA que se pretende contrastar. No se certifica con ello la función presente de la estación. El número de ubicaciones brasileñas a más de un kilómetro del catálogo permanece en 133 y solo 35 se incluyen en el subconjunto de candidatos mayores. Las tablas de enlace e inventario de faros canónicos no incorporaban las etiquetas brasileñas.

La partición regional es una clasificación preliminar de términos de acceso. La apertura técnica de WFS no documenta por sí sola una licencia de redistribución. La entrega deja las filas brasileñas, argentinas y colombianas del ensayo de transferencia en la copia local de investigación, con resultados únicamente agregados.
