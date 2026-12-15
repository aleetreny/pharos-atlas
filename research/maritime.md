# Registros Abiertos Georreferenciados de Siniestros Marítimos Históricos (Siglo XIX)

**Fecha de ejecución verificada:** 15 de diciembre de 2026\
**Alcance estricto:** [`pipeline/maritime/`](../pipeline/maritime/), `data/raw/maritime/`, `data/processed/maritime/`, [`research/maritime.md`](maritime.md).\
**Restricciones respetadas:** Sin subagentes, sin Modal (`$0,00`), sin modificaciones fuera del módulo `maritime`, sin commits, sin eludir bloqueos HTTP 403/499/5xx, y **cero uso de UKHO sola, Wikipedia, OSM, Wikimedia ni Wikidata**. Presupuesto total de disco utilizado: **93,16 MB** (`71,07 MB` raw + `22,09 MB` procesados = **4,34 %** del tope de 2 GiB).

---

**Control posterior del calendario en 0.5.3.** Las cifras de precisión siguientes describen lo declarado en origen. De los 5.280 registros georreferenciados con día, 5.278 tienen una fecha de calendario posible. El registro australiano aporta 31 de junio de 1880 para *Batoe Bassi* y 31 de noviembre de 1876 para *Georgette*. La entrega conserva esas componentes en campos de auditoría y utiliza solo el año. Los registros originales se mantienen intactos.

## 1. Resumen Ejecutivo de Resultados Verificados

| Métrica | Valor verificado en disco |
|---|---:|
| **Fuentes oficiales/abiertas descargadas e integradas** | **16** (Europa, Norteamérica y Oceanía) |
| **Portales auditados como bloqueados/no disponibles/excluidos (respetados)** | **11** (ver [`access_audit.json`](../data/processed/maritime/access_audit.json)) |
| **Uso total de disco (`data/raw/maritime` + `data/processed/maritime`)** | **93,166 MB** (`93.166.260 B`; **4,34 %** del límite de 2 GiB) |
| **Registros totales armonizados (`casualties_all_raw_harmonized.parquet`)** | **88.464** (`80.230` clústeres únicos; `72.453` georreferenciados) |
| **Registros aislados por procedencia UKHO (`isolated_ukho_derived.parquet`)** | **2.482** (`0` fugas hacia salidas abiertas) |
| **Registros aislados por licencia copyleft/share-alike (`isolated_restricted_or_copyleft.parquet`)** | **12.201** (`CC-BY-SA-4.0`: SHOM, EMODnet-SHOM, RCE MaSS; `0` fugas) |
| **Núcleo abierto permisivo no-UKHO (`casualties_open_non_ukho.parquet`)** | **73.781** (`70.973` canónicos deduplicados; `57.925` georreferenciados) |
| **Subconjunto s. XIX abierto permisivo no-UKHO `1800–1913` (`casualties_19c_open_non_ukho.parquet`)** | **18.588** (**18.153** canónicos deduplicados) |
| **↳ Fechados `1800–1913` Y georreferenciados (abierto no-UKHO canónico)** | **6.890** (`5.280` día exacto · `46` mes · `1.564` año) |
| **↳ Fechados `1800–1913` con lugar nominal impreso pendiente de geocodificar** | **11.263** (principalmente varadas costeras de Irlanda WIID y Nueva Escocia) |
| **↳ Georreferenciados atribuidos solo a siglo XIX (`loss_year = NULL`, sin imputar)** | **10.409** canónicos (`10.586` brutos abiertos: Canmore Escocia `10.282`, Coflein Gales `121`) |
| **Registros con fecha separada de hallazgo/levantamiento (`discovery_year`)** | **4.555** (`3.792` solo hallazgo/sondeo sin año de pérdida) |
| **Cruce descriptivo con `stations.parquet` (sobre `6.890` georref. `1800–1913`)** | **4.949** a `≤ 15 km` (**71,8 %**) · **5.870** a `≤ 30 km` (**85,2 %**) · mediana **6,16 km** |
| **Cruce descriptivo con `chronicles` auditadas (sobre `6.890` georref. `1800–1913`)** | **2.239** a `≤ 30 km` (`138` faros auditados) · `1.141` con `year_first_lit` (`173` pre / `5` año 0 / `963` post) |

> **Nota metodológica estricta:** Todos los cruces con `stations.parquet` y `chronicles/` son **estrictamente descriptivos** (auditoría de proximidad geográfica y solapamiento temporal). No constituyen estimación causal ni deben interpretarse como evidencia antes/después (véase *Ashenfelter's Spike*, efecto Peltzman-Jevons y ausencia de denominador de tráfico en `AGENTS.md`).

---

## 2. Tabla Real por Fuente: Cobertura, Licencias, Aislamiento y Duplicados

Generada directamente desde [`data/processed/maritime/source_summary.csv`](../data/processed/maritime/source_summary.csv):

| `source_id` | Clase licencia | Total | Con coord. | Año suceso (todo) | `1800–1913` (todo) | `1800–1913` georref. | Solo s. XIX georref. | Año hallazgo | Causa conocida | Noche / Niebla / Temp. | Aislado UKHO | Aislado copyleft | Ref. 3.º (`wrecksite`) | Abierto no-UKHO `1800–1913` georref. | En clúster dup. |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `ca_ns_shipwrecks` | `open_permissive` (OGL-NS) | 4.940 | 4.217 | 4.928 | 3.438 | 2.908 | 0 | 0 | 4.885 | 8 / 138 / 639 | 0 | 0 | 0 | **2.908** | 67 |
| `ni_dfc_marine_losses` | `open_permissive` (OGL-UK) | 2.748 | 2.748 | 2.692 | 2.430 | 2.430 | 3 | 0 | 2.235 | 1 / 39 / 70 | 0 | 0 | 0 | **2.430** | 196 |
| `au_wa_museum` | `open_permissive` (CC-BY-4.0) | 933 | 933 | 814 | 480 | 480 | 0 | 175 | 670 | 0 / 1 / 161 | 0 | 0 | 0 | **480** | 283 |
| `ie_nms_wiid` | `open_permissive` (CC-BY-4.0) | 17.981 | 3.564 | 15.768 | 11.263 | 497 | 3 | 0 | 3.478 | 3 / 22 / 612 | **1.576** | 0 | 745 | **440** | 1.078 |
| `eu_emodnet_heritage` | `open_permissive` *(SHOM aislado)* | 7.073 | 7.073 | 3.115 | 501 | 501 | 0 | 37 | 2.827 | 27 / 17 / 45 | 4 | **4.721** | 638 | **394** | 5.626 |
| `gb_scot_canmore` | `open_permissive` (OGL-UK) | 25.912 | 25.912 | 2.693 | 242 | 242 | **10.456** | 0 | 0 | 0 / 0 / 0 | 6 | 0 | 0 | **242** | 2.113 |
| `us_mi_mupc` | `open_permissive` (MI DNR) | 334 | 334 | 309 | 219 | 219 | 0 | 0 | 321 | 5 / 12 / 91 | 0 | 0 | 0 | **219** | 11 |
| `au_wa_museum_wam002` | `open_permissive` (CC-BY-4.0) | 292 | 292 | 165 | 116 | 116 | 0 | 168 | 204 | 0 / 1 / 17 | 0 | 0 | 0 | **116** | 281 |
| `ni_dfc_known_wrecks` | `open_permissive` (OGL-UK) | 340 | 340 | 212 | 44 | 44 | 0 | 0 | 35 | 0 / 0 / 0 | **255** | 0 | 0 | **24** | 168 |
| `us_noaa_mc_wrecks` | `open_permissive` (US PD) | 12.660 | 12.660 | 382 | 23 | 23 | 0 | **3.590** | 4.450 | 0 / 13 / 17 | 1 | 0 | 0 | **23** | 68 |
| `ie_infomar` | `open_permissive` (CC-BY-4.0) | 608 | 608 | 198 | 18 | 18 | 0 | 0 | 595 | 0 / 0 / 0 | 1 | 0 | 0 | **18** | 141 |
| `gb_wales_coflein` | `open_permissive` (OGL-UK) | 6.325 | 6.325 | 14 | 4 | 4 | 161 | 0 | 0 | 0 / 0 / 0 | **639** | 0 | 0 | **4** | 166 |
| `gb_he_nhle_wrecks` | `open_permissive` (OGL-UK) | 57 | 57 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 0 / 0 | 0 | 0 | 0 | **0** | 57 |
| `au_vic_vhd` | `open_permissive` (CC-BY-4.0) | 781 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 0 / 0 | 0 | 0 | 0 | **0** | 0 |
| `fr_shom_wrecks` | `open_copyleft_sharealike` (CC-BY-SA) | 4.787 | 4.787 | 1.801 | 105 | 105 | 0 | 5 | 1.823 | 30 / 19 / 38 | 0 | **4.787** | 0 | 0 *(aislado)* | 4.673 |
| `nl_rce_mass` | `open_copyleft_sharealike` (CC-BY-SA) | 2.693 | 2.603 | 2.342 | 172 | 172 | 27 | **580** | 0 | 0 / 0 / 0 | 0 | **2.693** | 0 | 0 *(aislado)* | 34 |
| **Total bruto** | **16 fuentes** | **88.464** | **72.453** | **35.433** | **19.055** | **7.759** | **10.650** | **4.555** | **21.523** | **74 / 262 / 1.690** | **2.482** | **12.201** | **1.383** | **7.298** (`6.890` can.) | **14.962** |

---

## 3. Auditoría de Acceso, Bloqueos Respetados y Política de Aislamiento

### 3.1 Portales bloqueados, caídos o excluidos por política (sin elusión)
Documentados mecánicamente en [`data/processed/maritime/access_audit.json`](../data/processed/maritime/access_audit.json):
- **Excluidos por política:** UKHO ADMIRALTY Marine Data Portal y `emodnet:wwshipwrecks` (volcado global UKHO); Wikipedia, Wikimedia, Wikidata y OpenStreetMap.
- **Bloqueos HTTP 403/499 respetados sin evasión:** `data.sa.gov.au` (South Australia Shipwrecks, WAF 403); `catalogue.data.wa.gov.au` (CKAN WAF 403 — sustituido por el servicio público oficial SLIP WA `WAM-002`/`WAM-022`); `coflein.gov.uk` (Challenge Cloudflare 403 en web HTML — sustituido por el FeatureServer oficial público de RCAHMW); `spatial-gis.information.qld.gov.au` (ArcGIS 499 *Token Required*).
- **Servicios caídos o retirados:** `auchd.environment.gov.au` (AUCHD nacional Australia, HTTP 502); `maps.marine.gov.scot` (HTTP 502 — sustituido por el Atom INSPIRE oficial `Canmore_Points.zip` de HES); `gis.charttools.noaa.gov` / `wrecks.nauticalcharts.noaa.gov` (AWOIS retirado por NOAA, HTTP 500/502 — sustituido por el ZIP federal oficial `marinecadastre.gov/downloads/data/mc/WreckObstruction.zip` vía Internet Archive); `pub.raa.se` (Suecia KMR WFS, *ServiceUnavailable*); `datamap.gov.wales` (timeout >20 s en WFS); y en `au_vic_vhd` el endpoint de ficha individual `/v1/shipwrecks/{id}` devolvió HTTP 404, por lo que la ingesta pública solo conserva los 781 topónimos del listado sin imputar fechas ni coordenadas.

### 3.2 Aislamiento estricto de datos UKHO y de licencias copyleft/restringidas
Las tablas abiertas principales (`casualties_open_non_ukho.parquet` y `casualties_19c_open_non_ukho.parquet`) cumplen por construcción y test automatizado `is_ukho_derived == False`, `is_restricted_source == False` y `license_class == 'open_permissive'`:
1. **Aislamiento UKHO (`isolated_ukho_derived.parquet`, `2.482` filas):** detectado mediante `UKHO_no` y patrones deterministas sobre `Source of Co-ordinate`, `Record Source`, `Ref`, `Position_n`, `Name` e `history`:
   - `ie_nms_wiid`: **1.576** filas (incluye `1.222` `UKHO` y `53` `UKHO Wreck Data` en `Source of Co-ordinate`, más referencias en `Record Source`; `57` de ellas fechadas `1800–1913` con coordenadas).
   - `gb_wales_coflein`: **639** filas (p. ej. `"Unidentified Wreck (UKHO 7441)"`).
   - `ni_dfc_known_wrecks`: **255** de 340 filas (**75,0 %** del catálogo físico de Irlanda del Norte tenía `UKHO_no` o `Position_n = UKHO position`; `20` fechadas `1800–1913`).
   - `gb_scot_canmore`: **6**, `eu_emodnet_heritage`: **4**, `ie_infomar`: **1**, `us_noaa_mc_wrecks`: **1**.
2. **Aislamiento copyleft / *share-alike* (`isolated_restricted_or_copyleft.parquet`, `12.201` filas):**
   - `fr_shom_wrecks`: **4.787** (`CC-BY-SA-4.0`, `105` en `1800–1913` georref.).
   - `eu_emodnet_heritage` con `source_inf == 'SHOM'`: **4.721** (propagación obligatoria de licencia `CC-BY-SA-4.0`, `107` en `1800–1913` georref.).
   - `nl_rce_mass`: **2.693** (`CC-BY-SA-4.0` verificada en `<link rel="license">` de `/api`, `172` en `1800–1913` georref.).
3. **Bandera adicional de agregadores de terceros (`has_third_party_aggregator_ref`):** en `ie_nms_wiid` (`745` filas) y `eu_emodnet_heritage` (`638` filas) aparecen coordenadas atribuidas a `wrecksite.eu` o `uboat.net`. En el núcleo abierto `1800–1913` georreferenciado canónico (`6.890` filas), solo **`11` registros** (todos en `ie_nms_wiid`) llevan esta marca, quedando explícitamente filtrables.

---

## 4. Verificación de Cobertura, Sesgos Empíricos y Duplicados

### 4.1 Distribución temporal (`1800–1913`), geográfica, de causa e incertidumbre posicional
Sobre los **6.890** registros canónicos abiertos no-UKHO fechados `1800–1913` y georreferenciados (y los **18.153** incluyendo los `11.263` con lugar nominal impreso):

- **Por década (`georref. canónicos` / `total canónicos`):** `1800s`: 112 / 615 · `1810s`: 148 / 715 · `1820s`: 189 / 882 · `1830s`: 189 / 1.291 · `1840s`: 347 / 1.385 · `1850s`: 425 / 1.970 · `1860s`: 440 / 1.750 · `1870s`: **1.350** / **2.651** · `1880s`: **1.202** / 2.248 · `1890s`: **1.186** / 2.287 · `1900s`: 1.011 / 1.829 · `1910–1913`: 291 / 530. *(El salto abrupto en `1870s` refleja el inicio de cobertura densa de `ni_dfc_marine_losses` y `ca_ns_shipwrecks`, no un salto físico real de naufragios.)*
- **Por país ISO-2 (`georref. canónicos` / `total canónicos`):** `CA` **2.881** / 3.411 · `GB` **2.616** / 2.616 · `IE` **671** / **11.404** · `AU` **482** / 482 · `US` **240** / 240. *(En Europa continental, Francia `105` y Países Bajos/ultramar `172` quedan aislados por `CC-BY-SA-4.0`.)*
- **Precisión temporal (`6.890` georref.):** día exacto **5.280** (76,6 %) · año **1.564** (22,7 %) · mes **46** (0,7 %).
- **Incertidumbre posicional (`6.890` georref.):** `moderate_100m_1km`: **3.308** (48,0 %) · `named_place_centroid`: **2.884** (41,9 %) · `approximate_gt1km` (incl. rejillas de grado entero oceánicas): **431** (6,3 %) · `exact_surveyed_lt100m` (multihaz/verificados): **267** (3,9 %).
- **Causa armonizada (`6.890` georref.):** `stranding_or_grounding` **3.540** (**51,4 %**) · `other_or_unspecified` 1.094 · `wrecked_unspecified` 725 · `foundered_or_sank` **500** · `unknown` 335 · `collision` **220** · `storm_or_weather` **190** · `fire_or_explosion` **164** · `capsized` **49** · `scuttled_or_abandoned` 43 · `ice` 15 · `missing` 9 · `war_or_enemy_action` 6.

### 4.2 Cuatro hallazgos críticos de sesgo y calidad de datos (verificados en vivo)
1. **Sesgo de rejilla oceánica de grado entero en `ie_nms_wiid` (Irlanda):** De los `11.263` siniestros irlandeses `1800–1913` del WIID, el **95,6 % (`10.766`) carece de coordenadas** (solo texto de lugar costero como *"Carlingford Bar"*), mientras que en los **`440` registros abiertos no-UKHO sí georreferenciados**, **`368` (83,6 %) están a >50 km de cualquier faro** (mediana **215,49 km**!) y **`233` caen en rejillas gruesas de grado/medio-grado entero de *Lloyd's List*** (*"54 N., long. 16 W."*, buques abandonados en pleno Atlántico Norte). Usar solo el subconjunto pre-georreferenciado de WIID introduciría un sesgo severo contra las varadas costeras.
2. **Separación obligatoria de fecha de suceso vs. fecha de sondeo/hallazgo en catálogos hidrográficos:** En `us_noaa_mc_wrecks` (`12.660` registros federales), **3.590** registros solo tienen año de levantamiento/aviso hidrográfico (`discovery_year`, p. ej. `H1029/1869`, `H1401/1878`, `LNM4/86`) y únicamente **`23`** corresponden a pérdidas verificadas `1800–1913`. Un parseo ingenuo de años de 4 dígitos sobre `history` contaminaría gravemente el panel del siglo XIX con identificadores de sondeos del *U.S. Coast Survey* o con arqueos (`1909 GT`).
3. **Escasez severa de variables de hora/oscuridad y niebla en inventarios patrimoniales modernos:** Entre los `6.890` registros georreferenciados abiertos `1800–1913`, solo **`11` mencionan noche (`0,16 %`)**, `17` día (`0,25 %`), **`145` niebla (`2,10 %`, casi todos en Nueva Escocia y NI)** y `741` temporal/vendaval (`10,75 %`). Esto demuestra cuantitativamente que las bases GIS patrimoniales **resuelven coordenadas y fechas de pérdida en regiones clave**, pero **no sustituyen la digitalización VLM/OCR de tablas primarias del s. XIX** (*Board of Trade*, *USLSS*) cuando se requieren columnas sistemáticas de día/noche y visibilidad.
4. **Sesgo de granularidad temporal en Escocia y Gales:** `gb_scot_canmore` aporta **`10.456` siniestros costeros georreferenciados del siglo XIX** (`9.479` a `≤ 15 km` de un faro), pero únicamente **`242`** incluyen el año exacto en `SITETYPE` del volcado abierto INSPIRE; el resto solo declara `(19TH CENTURY)` y se mantiene honestamente en `loss_year = NULL, loss_date_precision = 'century'`.

### 4.3 Auditoría de duplicados (intra-fuente y entre fuentes)
La deduplicación conservadora (`exact_id`, proximidad espacial + nombre normalizado + año, y espejos de coordenadas `≤ 150 m` entre SHOM y EMODnet, excluyendo marcadores genéricos como `"name unknown"`, `"n/a"`, `"foul"`, `"unnamed wreck"`) detectó **14.962** filas agrupadas en clústeres multi-registro (**8.234** filas redundantes en el total armonizado; **408** redundantes dentro del subconjunto abierto no-UKHO `1800–1913` georreferenciado):
- **Espejos entre fuentes principales:** `eu_emodnet_heritage + fr_shom_wrecks` (**4.205** clústeres); `eu_emodnet_heritage + ie_nms_wiid` (**825** + `66` con INFOMAR/Canmore); `au_wa_museum + au_wa_museum_wam002` (**281** de 292 filas); `gb_scot_canmore + ni_dfc_*` en el Canal del Norte (**134** clústeres); `eu_emodnet_heritage + gb_he_nhle_wrecks` (**57/57** = 100 % espejo); `ie_infomar + ie_nms_wiid` (**54** + `66` con EMODnet); `ni_dfc_known_wrecks + ni_dfc_marine_losses` (**25**); `us_mi_mupc + us_noaa_mc_wrecks` (**11**); `ca_ns_shipwrecks + us_noaa_mc_wrecks` (**7**).

---

## 5. Cruce Descriptivo por Distancia con Faros (`stations.parquet`) y Cronologías (`chronicles/`)

Tabla real generada desde [`data/processed/maritime/crossmatch_by_source.csv`](../data/processed/maritime/crossmatch_by_source.csv) sobre los **6.890** registros canónicos abiertos no-UKHO fechados `1800–1913` y georreferenciados (**diagnóstico estrictamente descriptivo, cero inferencia causal**):

| `source_id` | `n` (`1800–1913` abierto georref. canónico) | Mediana dist. faro (km) | `≤ 15 km` faro | `≤ 30 km` faro | `≤ 50 km` faro | Dentro de alcance nominal (`range_nm` conocido) | `≤ 30 km` crónica auditada | Crónica pre-`first_lit` | Crónica post-`first_lit` | Solapamiento Fresnel (`≤ 30 km`) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `ca_ns_shipwrecks` | 2.881 | 4,47 | 2.415 | 2.626 | 2.644 | 830 | 1 | 0 | 0 | 0 |
| `ni_dfc_marine_losses` | 2.376 | 6,00 | 1.807 | 2.376 | 2.376 | 471 | 1.729 | 157 | 906 | 0 |
| `au_wa_museum` | 480 | 25,67 | 194 | 282 | 352 | 182 | 0 | 0 | 0 | 0 |
| `ie_nms_wiid` | 436 | 218,58 | 55 | 63 | 68 | 26 | 60 | 1 | 7 | 1 |
| `eu_emodnet_heritage` | 225 | 213,50 | 36 | 39 | 43 | 18 | 38 | 1 | 3 | 0 |
| `gb_scot_canmore` | 223 | 2,80 | 212 | 219 | 222 | 128 | 165 | 11 | 30 | 2 |
| `us_mi_mupc` | 218 | 5,82 | 190 | 216 | 216 | 129 | 203 | 1 | 11 | 6 |
| `us_noaa_mc_wrecks` | 22 | 5,54 | 18 | 21 | 21 | 11 | 20 | 0 | 3 | 1 |
| `ie_infomar` | 15 | 12,38 | 10 | 15 | 15 | 10 | 14 | 1 | 1 | 0 |
| `ni_dfc_known_wrecks` | 8 | 2,29 | 8 | 8 | 8 | 1 | 6 | 1 | 2 | 0 |
| `gb_wales_coflein` | 4 | 11,37 | 2 | 3 | 4 | 0 | 3 | 0 | 0 | 0 |
| `au_wa_museum_wam002` | 2 | 2,31 | 2 | 2 | 2 | 1 | 0 | 0 | 0 | 0 |
| **Total** | **6.890** | **6,16** | **4.949** (71,8 %) | **5.870** (85,2 %) | **5.971** (86,7 %) | **1.807 / 2.554** (70,8 %) | **2.239** (`138` faros) | **173** | **963** | **10** (`3` puros) |

**Distribución descriptiva por año relativo a `chronicle_year_first_lit` (`≤ 30 km` / `≤ 15 km`):**
- `pre_gt20` (`< -20` años): **68** / 41 · `pre_6_20` (`-20..-6`): **68** / 38 · `pre_1_5` (`-5..-1`): **37** / 12 · `year_0`: **5** / 2 · `post_1_5` (`+1..+5`): **27** / 15 · `post_6_20` (`+6..+20`): **125** / 69 · `post_gt20` (`> +20`): **811** / 369.
- **Diagnóstico de cobertura cruzada:** El grueso del solapamiento con `chronicles/` se concentra en Irlanda del Norte (`1.730`), Grandes Lagos Michigan (`203`) y Escocia (`165`), mientras que **Nueva Escocia (`2.881`) y Australia Occidental (`480`) presentan solapamiento nulo/marginal con `chronicles/`** porque `entity_chronology_consensus.parquet` aún no incorpora crónicas canadienses ni de WA (sí están las torres en `stations.parquet`, donde `2.626` de Nueva Escocia y `282` de WA quedan a `≤ 30 km` de un faro).

---

## 6. Reproducibilidad, Artefactos Entregados y Suite de Tests

### 6.1 Comandos reproducibles
```bash
# 1. Pipeline completo (descarga cacheada + armonización + deduplicación + aislamiento + cruce)
PYTHONPATH=$PWD/_local/deps:$PWD /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.maritime.run_all

# 2. Suite de pruebas unitarias e integridad de artefactos (SHA-256, presupuesto <2 GiB, aislamiento UKHO/licencias)
PYTHONPATH=$PWD/_local/deps:$PWD /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m unittest discover -s pipeline/maritime -p "test_*.py" -v
```

### 6.2 Inventario de artefactos procesados (`data/processed/maritime/artifacts_manifest.json`)
- [`casualties_all_raw_harmonized.parquet`](../data/processed/maritime/casualties_all_raw_harmonized.parquet) (`9,99 MB`, `88.464` filas — unión completa con todas las banderas de linaje, aislamiento, duplicados y proximidad).
- [`casualties_open_non_ukho.parquet`](../data/processed/maritime/casualties_open_non_ukho.parquet) (`8,37 MB`, `73.781` filas — estrictamente permisivo abierto y no-UKHO).
- [`casualties_19c_open_non_ukho.parquet`](../data/processed/maritime/casualties_19c_open_non_ukho.parquet) (`1,95 MB`, `18.588` filas — subconjunto `1800–1913` abierto permisivo no-UKHO).
- [`isolated_ukho_derived.parquet`](../data/processed/maritime/isolated_ukho_derived.parquet) (`0,34 MB`, `2.482` filas — registros con procedencia UKHO aislados).
- [`isolated_restricted_or_copyleft.parquet`](../data/processed/maritime/isolated_restricted_or_copyleft.parquet) (`1,41 MB`, `12.201` filas — registros `CC-BY-SA-4.0` aislados).
- [`source_summary.csv`](../data/processed/maritime/source_summary.csv), [`crossmatch_by_source.csv`](../data/processed/maritime/crossmatch_by_source.csv), [`maritime_metrics.json`](../data/processed/maritime/maritime_metrics.json), [`raw_manifest.json`](../data/processed/maritime/raw_manifest.json), [`access_audit.json`](../data/processed/maritime/access_audit.json), [`artifacts_manifest.json`](../data/processed/maritime/artifacts_manifest.json).
