# Auditoría y Cierre Documental — Archivos Primarios del Siglo XIX (`pipeline/archives/`)

## Reejecución desde la caché tras los hallazgos B1 a B13

Los conteos y hashes de la primera auditoría quedan como registro del diagnóstico. La versión vigente se obtiene con `python -m pipeline.archives.run_all --from-cache` y `python -m unittest discover -s pipeline/archives`. El manifiesto incorpora el segundo PDF español. Se conservaron las páginas originales, se corrigieron los ejercicios y nacionalidades, se aisló la edición repetida, se limitaron los emparejamientos administrativos y se separaron vacíos, causas y topónimos. Fire Island por sí solo no identifica un incendio. Las menciones geográficas siguen requiriendo revisión individual.

El fichero de referencias geocodificadas vigente contiene 10.379 filas, 3.929 con posición tentativa y 19 con coordenadas impresas. Su SHA-256 es `e72810ff0dc4b7f14464a2da8db521fd302d2188541b0afa7e3867775e0095de`. Se regeneró el diagnóstico de elegibilidad con los mismos datos. Las 1.651 coincidencias de 3.059 comprobaciones heterogéneas no miden la precisión de celdas transcritas. Véanse el [control posicional](cells.md) y la [auditoría de la oleada 4](audits/AUDIT_WAVE_4.md).

---

## Registro anterior a la corrección · métricas archivadas

**Fecha de auditoría:** 15 de diciembre de 2026  
**Alcance:** Inspección forense en solo lectura del código en [`pipeline/archives/`](../pipeline/archives/), los artefactos congelados en `data/raw/archives/` y `data/processed/archives/`, la verificación exhaustiva de integridad SHA-256, las pruebas unitarias e integrales en [`pipeline/archives/tests/test_archives.py`](../pipeline/archives/tests/test_archives.py), y el registro de bugs detectados sin alterar datos existentes.  
**Restricción operativa respetada:** Cero descargas nuevas, cero ejecución en Modal (`$0,00`), cero llamadas VLM/OCR (`vlm_ocr_status = ready_for_olmocr2_not_invoked` en las 120 páginas piloto) y **cero modificaciones sobre `data/{raw,processed}/archives/`** para preservar los hashes `passage_key` en curso en [`pipeline/geocheck.py`](../pipeline/geocheck.py).

---

## 1. Dictamen de Finalización e Integridad Operativa

| Etapa del pipeline | Módulo | Estado verificado en disco | Observación de cierre |
|---|---|---|---|
| 1. Catálogo y auditoría HTTP | [`catalog.py`](../pipeline/archives/catalog.py) | **Completada** (01:26–01:28 UTC) | 11 sondas de acceso, 7 series HathiTrust, 34 registros BnF, 19 Europeana, 47 volúmenes catalogados (`volume_catalog.{json,parquet}`). |
| 2. Descarga con presupuesto <6 GB | [`download.py`](../pipeline/archives/download.py) | **Completada** (01:47 UTC) | 47/47 volúmenes con PDF en disco; 208/208 ficheros manifestados verificados en tamaño y 47/47 PDFs verificados por SHA-256. Existe 1 PDF adicional sin manifestar (`bvpb_407385_path146164.pdf`, 24,08 MB, 66 pp, imagen pura, descargado a las 01:52 UTC). |
| 3. Indexación OCR y piloto 100+ | [`indexer.py`](../pipeline/archives/indexer.py) | **Completada** (01:48–01:55 UTC) | 47/47 volúmenes indexados (`13.086` páginas exactas = suma `pdfinfo`), 47 cachés `per_volume/*.jsonl.gz`, 120/120 PNGs (200 DPI) + 120 textos OCR verificados por SHA-256. |
| 4. Extracción determinista OCR | [`extract_ocr.py`](../pipeline/archives/extract_ocr.py) | **Completada con brechas y bugs** (02:00 UTC) | Las 5 tablas extraídas + `extraction_summary.json` terminaron y concuerdan por SHA-256. Sin embargo, **7/47 volúmenes producen 0 filas**, 2 series británicas carecen de extractor dedicado y existen bugs graves de fechas, prosa y hemisferio (Sección 8). |
| 5. Validación aritmética y covariables | [`validate.py`](../pipeline/archives/validate.py) | **Completada** (02:00 UTC) | `3.865` comprobaciones en `722` páginas auditadas + `vlm_ocr_routing_manifest.parquet` + `validation_and_covariates_report.json` concordantes por SHA-256. |
| 6. Gazetteer y geocodificación | [`geocode.py`](../pipeline/archives/geocode.py) | **Completada con bugs críticos** (01:30–02:01 UTC) | `maritime_gazetteer.parquet` (`1.662.598` entradas) + las 3 tablas geocodificadas + `geocoding_summary.json` concordantes por SHA-256. Presenta bugs críticos de geocodificación (`NaN -> Nān`, distritos multi-estado, `FOREIGN`, `Faro Creek`, Sección 7–8). |
| 7. Orquestador `run_all.py` | [`run_all.py`](../pipeline/archives/run_all.py) | **No ejecutado como cierre** | No existe `data/processed/archives/manifests/pipeline_run_summary.json`; los módulos se ejecutaron por separado y `download_manifest.json` conserva la foto de disco previa al piloto (`1,637 GB` vs. `1,846 GB` reales). |
| 8. Pruebas unitarias e integridad | [`test_archives.py`](../pipeline/archives/tests/test_archives.py) | **Completada y ampliada** | Se añadió [`pipeline/archives/tests/__init__.py`](../pipeline/archives/tests/__init__.py) para habilitar `unittest discover` y se amplió la suite de 12 a **19 pruebas en solo lectura** (`OK` en ~1,44 s). |

### Uso real de disco (límite duro: 6,000 GiB = 6.442.450.944 B · margen de seguridad: 5,600 GiB)

| Subdirectorio | Ficheros | Bytes exactos | MB decimales |
|---|---:|---:|---:|
| `data/raw/archives/volumes/` | 209 *(208 manifestados + 1 BVPB extra)* | 1.485.199.228 | 1.485,20 |
| `data/raw/archives/pages_pilot_100/` | 120 | 165.836.683 | 165,84 |
| `data/raw/archives/gazetteers/` | 8 | 115.833.257 | 115,83 |
| `data/raw/archives/catalogs/` | 5 | 194.461 | 0,19 |
| **Subtotal `data/raw/archives/`** | **342** | **1.767.063.629** | **1.767,06** |
| `data/processed/archives/geocoded/` | 6 | 61.898.425 | 61,90 |
| `data/processed/archives/index/` | 50 | 13.519.671 | 13,52 |
| `data/processed/archives/extracted/` | 6 | 2.268.041 | 2,27 |
| `data/processed/archives/pilot_100/` | 122 | 751.136 | 0,75 |
| `data/processed/archives/validation/` | 3 | 251.198 | 0,25 |
| `data/processed/archives/manifests/` | 4 | 150.899 | 0,15 |
| **Subtotal `data/processed/archives/`** | **191** | **78.839.370** | **78,84** |
| **TOTAL `archives` (raw + processed)** | **533** | **1.845.902.999** | **1.845,90 (1,719 GiB)** |

Quedan **4.596.547.945 B (4,281 GiB)** de margen hasta el tope duro de 6 GiB (y **4.167.051.215 B** hasta el margen operativo de 5,6 GiB).

---

## 2. Procedencia, Auditoría de Acceso HTTP y Licencias

### 2.1 Auditoría de acceso a repositorios (`data/raw/archives/catalogs/repository_access_audit.json`)

Todas las comprobaciones se registraron el `2026-12-15T01:26:32Z` respetando estrictamente los bloqueos HTTP 403/WAF sin ningún intento de evasión:

| Sonda (`probe_key`) | Repositorio / Endpoint | HTTP | Postura verificada | Licencia / Política registrada |
|---|---|---:|---|---|
| `internet_archive_metadata` | Internet Archive Metadata & Download API | `200` | `open_api_ok` | Public Domain (escaneos gubernamentales/institucionales s. XIX) |
| `hathitrust_bib_api` | HathiTrust Bibliographic API (`recordnumber/012369896`) | `200` | `open_api_ok` | Metadatos PD; descarga masiva de PDF requiere login institucional |
| `hathitrust_babel_pdf` | HathiTrust Babel PDF (`chi.097379181`) | `403` | `restricted_http_403_respected` | Bloqueado a descarga automatizada; **respetado** |
| `bnf_catalogue_sru` | BnF Catalogue SRU API | `200` | `open_api_ok` | Etalab Open License (solo metadatos bibliográficos) |
| `gallica_sru` | Gallica BnF SRU API | `403` | `restricted_http_403_respected` | WAF HTTP 403 a clientes automatizados; **respetado** |
| `bne_bdh` | Biblioteca Digital Hispánica (BNE `bdh0000238109`) | `403` | `restricted_http_403_respected` | CC BY-NC-SA 4.0 / WAF HTTP 403; **respetado** |
| `europeana_api` | Europeana Search API v2 (`wskey=api2demo`) | `200` | `open_api_ok` | Metadatos CC0; licencias por proveedor (BVPB CC BY 4.0) |
| `bvpb_oai_pmh` | BVPB OAI-PMH (`oai:bvpb.mcu.es:407385`) | `200` | `open_api_ok` | **CC BY 4.0** (Ministerio de Cultura, España) |
| `upenn_online_books` | UPenn Online Books (`uslifesaverept`) | `200` | `open_api_ok` | Directorio bibliográfico abierto |
| `uk_data_gov_ckan` | UK data.gov.uk CKAN (`shipwrecks`) | `200` | `open_api_ok` | OGL v3.0 / términos ADS |
| `loc_api` | Library of Congress Search JSON | `403` | `restricted_http_403_respected` | Cloudflare HTTP 403; **respetado** |

### 2.2 Inventarios bibliográficos externos cacheados (sin descarga masiva)

- **HathiTrust (`hathitrust_holdings.json`):** 7 registros de series consultados, **271 ítems** totales (**271** marcados `pd`/`pdus`/`cc-zero`), útiles para futura adquisición autorizada vía acceso institucional UCL o *HathiTrust Research Center*: USLSS (`012369896`: 65 ítems; `000068213`: 38), US Light-House Board (`100740676`: 30; `005638012`: 102; `010307347`: 33), UK Board of Trade (`007958547`: 1; `002140777`: 2).
- **BnF Catalogue SRU (`bnf_catalog_records.json`):** 34 registros recuperados (`statistique_naufrages`: 3/3; `annales_sauvetage_maritime`: 1/1; `phares_cotes_france`: 15/16; `etat_eclairage_france`: 15/107).
- **Europeana v2 (`europeana_spain_france_records.json`):** 19 registros (`spain_plan_alumbrado`: 11; `spain_cuaderno_faros`: 6; `france_phares_gallica`: 2) que permitieron localizar el ejemplar abierto del *Plan General* de 1858 en BVPB.

### 2.3 Licencias del corpus descargado y del gazetteer

- **Volúmenes primarios (47 manifestados):**
  - **46 volúmenes** de **Internet Archive** etiquetados **Public Domain** (17 US Gov, 4 Canada Sessional Papers, 4 ENPC, 3 UK Parliamentary Paper, 2 UK HMSO/BoT, 2 Govt of India, 2 US Gov/CIHM, 2 UK Admiralty/CIHM, 2 JSSL 1865–1866, 1 RNLI 1855, 1 UK Wreck Chart, 1 ENPC/BnF, 1 France Admin Phares, 1 UK Admiralty, 1 Findlay 1861/CIHM, 1 Chinese Maritime Customs, 1 Coulier 1845).
  - **1 volumen** de **BVPB / Ministerio de Cultura (España)**: `bvpb_407385_plan_alumbrado_1858` bajo **CC BY 4.0** (más el PDF complementario no manifestado `bvpb_407385_path146164.pdf` del mismo registro BVPB).
  - *Nota de redistribución:* los escaneos Google Books / CIHM / JSTOR en Internet Archive corresponden a obras del siglo XIX en Dominio Público en EE. UU., pero conviene mantener separados los PDFs brutos fuera de Git (ya ignorados en `.gitignore`) y documentar la procedencia por volumen al publicar tablas derivadas.
- **Gazetteer (`data/raw/archives/gazetteers/`):**
  - **7 volcados de GeoNames** (`US`, `GB`, `IE`, `CA`, `FR`, `ES`, `IN`, `110,10 MB` comprimidos): **CC BY 4.0 (GeoNames)** — exige atribución explícita al redistribuir coordenadas derivadas.
  - **1 consulta SPARQL Wikidata `Q39715`** (`wikidata_lighthouses_q39715.json`, `5,74 MB`): **CC0 (Wikidata)**.
  - **Cero atributos OSM (ODbL)** en `pipeline/archives/`.

---

## 3. Cobertura del Corpus de 47 Volúmenes y Auditoría de Deriva de Metadatos

Aunque el comentario de [`catalog.py:46`](../pipeline/archives/catalog.py#L46) habla de *"Curated 38-volume"*, el catálogo real y descargado contiene exactamente **47 volúmenes** (`932,66 MB` de PDFs + `528,46 MB` de artefactos OCR publicados: `46` `_djvu.xml`, `46` `_djvu.txt`, `40` `_scandata.xml`, `29` `_page_numbers.json`), que suman **13.086 páginas PDF** (`12.876` indexadas desde `ia_djvu_xml` y `210` desde `pdf_text_layer` del volumen BVPB).

### 3.1 Cobertura agregada por serie

| Serie (`series`) | País catálogo | Pilar | Vols. | Págs. PDF | Tablas genuinas | Filas `casualties` | Filas `lighthouses` | Filas `uk_bot` / `t65` | Chequeos aritm. | Págs. `pilot_100` |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `uslss_annual_report` | US | casualties | 11 | 5.081 | 1.843 | 13.454 | 0 | 6.042 (`t65`) | 2.639 | 40 |
| `us_lighthouse_board` | US | lighthouses | 5 | 2.046 | 251 | 0 | 1.393 | 0 | 33 | 12 |
| `uk_bot_statistical_abstract` | UK | casualties | 2 | 1.252 | 1.216 | 0 | 0 | 182 (`uk_bot`) | 1.082 | 6 |
| `canada_marine_fisheries` | CA | both | 4 | 1.096 | 634 | 18 | 106 | 0 | 75 | 12 |
| `india_wrecks_casualties` | IN | casualties | 2 | 979 | 459 | 699 | 0 | 0 | 0 | 8 |
| `uk_rnli_lifeboat_wreck_register` | UK | casualties | 1 | 671 | 287 | 262 | 0 | 0 | 15 | 3 |
| `france_etat_des_phares` | FR | lighthouses | 5 | 382 | 61 | 0 | 326 | 0 | 0 | 8 |
| `uk_royal_commission_lights_1861` | UK | lighthouses | 1 | 322 | 218 | 0 | 313 | 0 | 6 | 2 |
| `uk_parliament_lighthouses` | UK | lighthouses | 1 | 318 | 77 | 0 | 29 | 0 | 14 | 0 |
| `uk_admiralty_lights` | UK/CA_UK/US_CA | lighthouses | 3 | 243 | 208 | 0 | 32 | 0 | 0 | 8 |
| `spain_plan_alumbrado_1847_1858` | ES | lighthouses | 1 | 210 | 0 *(4 en piloto)* | 0 | 0 | 0 | 0 | 4 |
| `us_light_list` | US *(1 es CA)* | lighthouses | 3 | 175 | 130 | 0 | 129 | 0 | 0 | 6 |
| `global_findlay_lighthouses` | GLOBAL | lighthouses | 1 | 165 | 130 | 0 | 864 | 0 | 0 | 2 |
| `france_commission_des_phares` | FR | lighthouses | 1 | 71 | 0 | 0 | 1 | 0 | 0 | 0 |
| `spain_coulier_phares` | ES | lighthouses | 1 | 34 | 0 | 0 | 0 | 0 | 0 | 0 |
| `china_customs_lights` | CN | lighthouses | 1 | 32 | 18 | 0 | 22 | 0 | 0 | 2 |
| `uk_lloyds_bot_statistical_soc` | UK | casualties | 2 | 26 | 24 | 0 | 0 | 0 | 1 | 6 |
| `uk_bot_parliamentary_wrecks` | UK_IE | casualties | 1 | 2 | 1 | 19 | 0 | 0 | 0 | 1 |
| `uk_bot_wreck_chart` | UK | casualties | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 0 |
| **Total** | **11 códigos** | **3 pilares** | **47** | **13.086** | **5.558** | **14.452** | **3.215** | **182 / 6.042** | **3.865** | **120** |

### 3.2 Volúmenes con extracción nula (7 de 47 volúmenes)

Siete volúmenes terminaron descargados e indexados pero produjeron **0 filas** en las 5 tablas de `data/processed/archives/extracted/`:
1. `bvpb_407385_plan_alumbrado_1858` (210 pp): **PDF de imagen pura sin capa de texto** (0 caracteres vía `pdftotext`; requiere VLM/OCR).
2. `bub_gb_lwICHbIjIDAC` (Coulier 1845, 34 pp): 0 tablas genuinas detectadas (texto narrativo/láminas con OCR ruidoso, calidad media 0,781).
3. `ENPC02_OUV_8_6636_C389_1830` (Francia 1830, 21 pp): edición narrativa temprana sin líneas `Lat. ... Long. ...` en el formato esperado por `extract_france_enpc_phares`.
4. `bub_gb_Fb7__fBgY0YC` (Admiralty British Islands 1832, 29 pp): 23 tablas genuinas indexadas pero formato tabular anterior sin pares DMS parseables por `RE_DMS_PAIR` / `RE_DMS_SPACED_PAIR`.
5. `cihm_53620` (Admiralty North America 1885, 179 pp): 164 tablas genuinas indexadas pero formato tabular multi-línea/columnas partidas que no disparó `extract_lighthouses_and_fresnel`.
6. `jstor-2338651` (JSSL 1866, 5 pp): sin extractor dedicado en `extract_ocr.py` (y `jstor-2338582`, 21 pp, tampoco tiene extractor de datos y solo generó 1 chequeo vertical fallido).
7. `bp_15620` (Wreck Chart 1880–81, 1 p): mapa gráfico sin extractor tabular.

Adicionalmente, `ENPC_OUV_4_6647_1825` (71 pp) solo extrajo 1 fragmento de prosa (`"centre d'un petit appareil lenticulaire..."`).

### 3.3 Deriva crítica de metadatos verificada en portadas reales (Google Books / IA)

La auditoría directa de las portadas OCR en `per_volume/*.jsonl.gz` reveló **5 desajustes severos** de `target_year`, serie o duplicación:

| `volume_id` | Etiqueta en `catalog.py` | Realidad verificada en portada OCR | Impacto real en los datos congelados |
|---|---|---|---|
| `annualreportlig01boargoog` | `us_lighthouse_board` · `1852` (*«Founding 1852...»*) | **FY Ended June 30, 1901** (`p10`, `p18`: miembros a 30 jun 1901) | **Deriva de +49 años.** No existe ningún informe de 1852 en el corpus descargado; sus 263 filas llevan `target_year="1852"` siendo de 1901. |
| `listlightsandfo00unkngoog` | `us_light_list` · `US` · `1874` | **Dominion of Canada, Dept. of Marine & Fisheries — List of Lights, 1878** (`p2`, `p4`) | **País y año erróneos.** 118 filas canadienses (Point Amour, Entry Island, Maquereau Point, lat 41,7°–51,5° N) etiquetadas como `country="US"`, `series="us_light_list"`, `target_year="1874"`. |
| `annualreportope04servgoog` | `uslss_annual_report` · `1885` | **USLSS Fiscal Year Ending June 30, 1884** (impreso 1885) | **VOLUMEN DUPLICADO** de `lifesavingservic10unitrich` (mismo FY 1884; p. ej., *yacht Oberon/Oherim*, 1 jul). Añade **1.045 filas duplicadas** en `casualties` con `event_year` desplazado **+1 año** en `services_case_log` (`791` filas en 1884–1885 en vez de 1883–1884). |
| `annualreportope02servgoog` | `uslss_annual_report` · `1883` | **USLSS Fiscal Year Ending June 30, 1882** (impreso 1883) | Desplaza **+1 año** las `592` filas de `uslss_services_case_log` (`1882–1883` frente a `1881–1882` en `uslss_table_of_wrecks` del mismo libro). |
| `annualreportope05servgoog` | `uslss_annual_report` · `1897` | **USLSS Fiscal Year Ending June 30, 1896** (impreso 1897) | Desplaza **+1 año** las `793` filas de `uslss_services_case_log` (`1896–1897` frente a `1895–1896` en el mismo libro). |

---

## 4. Indexación por Página y Piloto Tabular Estratificado (`pilot_100`)

- **Índice completo (`volume_page_index.parquet`):** `13.086` páginas exactas (`5.558` `is_genuine_table=True`, `2.787` con fila `Total`/`Subtotal`/`Aggregate`, `334` páginas `toc_or_index` excluidas del conteo tabular, `5.654` `narrative_or_front_matter`, `1.540` `blank_or_plate`).
  - *Nota técnica sobre `bvpb_407385_plan_alumbrado_1858`:* sus 210 páginas tienen `char_count=0` y `ocr_source="pdf_text_layer"` (porque `parse_pdf_text_pages` devuelve 210 páginas vacías al dividir por `\x0c`, por lo que nunca activa el fallback `"no_text_layer_image_only"`). En `pilot_100_manifest.parquet`, las 4 páginas inspeccionadas manualmente (`80, 82, 84, 85`) se sobrescriben a `is_genuine_table=True` y `detected_table_type="spain_alumbrado_fresnel_table_image_only"`.
  - *Nota sobre clasificación en Canadá:* en `supplementtoannu1895cana`, páginas de inspección de calderas (*Steam Vessels inspected — Boilers and Machinery*) fueron etiquetadas como `canada_wrecks_table` por contener `vessel`/`tonnage` + palabras sueltas coincidentes.
- **Piloto `pilot_100` (`pilot_100_manifest.{parquet,json}`):** exactamente **120 páginas únicas** procedentes de **43 volúmenes** y **9 estratos**, renderizadas a **200 DPI** (`165.836.683 B` = `165,84 MB`, `120/120` PNGs y `120/120` textos OCR verificados por SHA-256), todas en estado `ready_for_olmocr2_not_invoked`:

| Estrato (`pilot_stratum`) | Páginas | Con totales | Con fecha | Hora/oscuridad | Tiempo/niebla | Causa | Coords impresas | Orden Fresnel |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `uslss_casualty_detail` | 22 | 100,0 % | 100,0 % | 40,9 % | 86,4 % | 81,8 % | 18,2 % | 0,0 % |
| `uslss_summary_totals` | 18 | 100,0 % | 100,0 % | 16,7 % | 83,3 % | 100,0 % | 0,0 % | 0,0 % |
| `us_lighthouse_fresnel` | 18 | 72,2 % | 88,9 % | 22,2 % | 83,3 % | 38,9 % | 33,3 % | 22,2 % |
| `uk_bot_casualties_stats` | 16 | 93,8 % | 100,0 % | 18,8 % | 31,3 % | 56,3 % | 18,8 % | 0,0 % |
| `uk_royal_comm_admiralty` | 14 | 35,7 % | 85,7 % | 71,4 % | 100,0 % | 35,7 % | 50,0 % | 50,0 % |
| `canada_wrecks_and_lights` | 12 | 100,0 % | 100,0 % | 16,7 % | 50,0 % | 33,3 % | 8,3 % | 8,3 % |
| `india_wrecks` | 8 | 100,0 % | 100,0 % | 62,5 % | 100,0 % | 100,0 % | 100,0 % | 0,0 % |
| `france_phares_fresnel` | 8 | 0,0 % | 100,0 % | 0,0 % | 75,0 % | 0,0 % | 87,5 % | 87,5 % |
| `spain_plan_alumbrado` *(imagen pura)* | 4 | 0,0 % | 0,0 % | 0,0 % | 0,0 % | 0,0 % | 0,0 % | 0,0 % |
| **Total `pilot_100`** | **120** | **77,5 %** | **93,3 %** | **30,0 %** | **73,3 %** | **57,5 %** | **30,0 %** | **15,8 %** |

---

## 5. Coberturas de Extracción y Denominadores Exactos (Sin Inflación)

### 5.1 Siniestros (`casualties_extracted.parquet` / `casualties_geocoded.parquet`: 14.452 filas brutas)

**Advertencia de denominador obligatoria:** las `14.452` filas **NO son 14.452 naufragios independientes**. Existen **dos fuentes de multiplicidad interna**:
1. **Doble vista dentro de los mismos 11 volúmenes USLSS:** `uslss_table_of_wrecks` (`6.856` filas) y `uslss_services_case_log` (`6.598` filas) extraen los mismos incidentes anuales desde dos secciones distintas de cada informe (`1.978 / 2.279` pares `(volumen, mes, día)` = **86,8 %** coinciden entre ambas vistas).
2. **Volumen FY 1884 duplicado:** `lifesavingservic10unitrich` (`1.024` filas) y `annualreportope04servgoog` (`1.045` filas) son dos digitalizaciones del mismo año fiscal 1884.

Además, **dos columnas aparentan mayor cobertura de la real** en `validation_and_covariates_report.json`:
- `cause_or_nature` marca `100 %` en `uslss_table_of_wrecks` porque [`extract_ocr.py:389`](../pipeline/archives/extract_ocr.py#L389) rellena por defecto `"wreck_or_stranding_assisted"` en **`5.894 / 6.856` filas (86,0 %)** cuando no detecta ninguna causa en el OCR (solo `962` filas = `14,0 %` tienen causa extraída real). Igualmente, `uk_bot_ireland_parliamentary_return` rellena `"board_of_trade_inquiry_wreck"` en `19/19` filas.
- `lives_lost` es **0,0 %** en `uslss_services_case_log` (0 de 6.598 filas) pese a existir regex en [`extract_ocr.py:517-521`](../pipeline/archives/extract_ocr.py#L517-L521), porque la prosa del s. XIX redacta los números en letras (*«One was lost»*, *«no one was lost»*, *«all were saved»*) y no en cifras arábigas (`\d+ persons lost`). Solo `india_waters_casualty_register` aporta `lives_lost` no nulo (`188 / 699` = `26,90 %`).

| `record_type` (`series`) | Filas brutas | Mes+Día | Noche / Día / Crep. (`night/day/twi`) | `fog_flag` | Causa real *(sin relleno)* | `loc` ≥3 car. | Geocodificadas | DDD 5 campos *(bruto)* | **DDD 5 campos + causa real + coord.** |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|
| `uslss_services_case_log` (`uslss_annual_report`) | 6.598 | 100,0 % | 1.246 / 1.222 / 49 (37,4 % N/D) | 462 (7,0 %) | 4.122 (62,5 %) | 5.403 | 2.834 | 756 (11,5 %) | **396 (6,0 %)** |
| `uslss_table_of_wrecks` (`uslss_annual_report`) | 6.856 | 100,0 % | 174 / 104 / 40 (4,1 % N/D) | 86 (1,3 %) | 962 (14,0 %) | 5.720 | 1.565 | 15 (0,2 %) | **4 (0,1 %)** |
| `india_waters_casualty_register` (`india_wrecks_casualties`) | 699 | 0,0 % *(pág. par)* | 112 / 158 / 0 (38,6 % N/D) | 4 (0,6 %) | 496 (71,0 %) | 641 | 138 *(12 son bug `Nān`)* | 0 *(sin mes)* | **0** *(sin mes)* |
| `uk_1852_rnli_wreck_register` (`uk_rnli_lifeboat_wreck_register`) | 262 | 0,0 % *(pág. par)* | 0 / 0 / 0 | 1 (0,4 %) | 262 (100,0 %) | 262 | 101 | 0 | **0** |
| `uk_bot_ireland_parliamentary_return` (`uk_bot_parliamentary_wrecks`) | 19 | 94,7 % | 0 / 0 / 0 | 0 | 0 *(19 relleno)* | 19 | 9 | 0 | **0** |
| `canada_marine_fisheries_casualty_row` (`canada_marine_fisheries`) | 18 | 100,0 % | 0 / 0 / 0 | 0 | 0 | 0 | 0 | 0 | **0** |
| **Total `casualties`** | **14.452** | **93,3 %** | **1.532 / 1.484 / 89** | **553 (3,8 %)** | **5.842 (40,4 %)** | **12.045** | **4.647** *(4.635 sin `Nān`)* | **771 (5,33 %)** | **400 (2,77 %)** |

*Lectura causal (Triple-Diferencia Noche/Día + Niebla):* sobre el OCR publicado actual sin VLM, el embudo útil para DDD con fecha, día/noche, tiempo, causa real no sintética y coordenada se concentra en **396 filas brutas** de `uslss_services_case_log` (que además requieren deduplicar FY 1884, corregir años en `02`/`04`/`05` y filtrar errores de geocoding). `india_waters_casualty_register` tiene una señal excelente de `Daylight`/`Darkness` (`270` filas = `38,6 %`, incluidas `19` con lat/lon impresa) pero al leer solo las páginas derechas del pliego carece de mes/día y nombre de buque (impresos en la página izquierda).

### 5.2 Faros y lentes de Fresnel (`lighthouses_fresnel_extracted.parquet`: 3.215 filas)

| Serie (`series`) | Filas | Coords DMS impresas | Geocod. gazetteer | Total geocod. | Orden Fresnel | `yr_est` / `yr_refit` | Contaminación prosa/leyenda *(heurística)* | Diagnóstico de calidad |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `us_lighthouse_board` | 1.393 | 0 | 133 | 133 (9,5 %) | 739 | 222 / 607 | **38,5 %** (536) | Mezcla eventos reales de `CHANGES IN LIGHTS` (~659) con líneas narrativas del extractor genérico (306 filas en `papersonthecompa00unitiala` son prosa técnica); incluye 263 filas de 1901 etiquetadas como `1852`. |
| `global_findlay_lighthouses` | 864 | 470 | 111 | 581 (67,2 %) | 242 | 717 / 164 | 0,0 % | **2 bugs severos:** (a) 0 latitudes negativas pese a 248 filas en `VICTORIA AND` (Australia invertida al norte); (b) 151 filas con `lat < 20°` por relectura de la línea de longitud como segundo faro fantasma. |
| `france_etat_des_phares` | 326 | 326 | 0 | 326 (100 %) | 157 | 6 / 0 | 0,0 % | **Serie más limpia del corpus.** Conversión meridiano de París → WGS84 verificada al segundo de arco en Cordouan (`45.5872, -1.1736`), Ouessant (`48.4753, -5.0575`), Planier (`43.1992, 5.2311`), Biarritz (`43.4939, -1.5539`), Gris-Nez (`50.8694, 1.5836`), Barfleur y Penmarc'h. |
| `uk_royal_commission_lights_1861` | 313 | 0 | 12 | 12 (3,8 %) | 313 | 4 / 0 | **71,2 %** (223) | Mayoritariamente frases narrativas sobre óptica catóptrica/dióptrica capturadas por `m_fres + palabra clave`. |
| `us_light_list` | 129 | 120 | 0 | 120 (93,0 %) | 9 | 0 / 0 | 3,1 % (4) | **118 de 129 filas son de Canadá 1878 (`listlightsandfo00unkngoog`)**; las 4 de `cihm_57562` y 4 de `cihm_57513` son cabeceras de leyenda óptica; 1 outlier OCR (`-1.729°` en `Isle of Coves`, falta dígito `8` de `81°`). |
| `canada_marine_fisheries` | 106 | 5 | 2 | 7 (6,6 %) | 101 | 5 / 0 | **86,8 %** (92) | Mayoritariamente frases descriptivas de informes y líneas numéricas OCR (`"03 03 03 03 03"`). |
| `uk_admiralty_lights` | 32 | 30 | 1 | 31 (96,9 %) | 2 | 1 / 0 | 3,1 % (1) | Procede íntegro de `cihm_36126` (British North America 1864); 1 outlier OCR (`07 21 55` por `67 21 55`). |
| `uk_parliament_lighthouses` | 29 | 0 | 0 | 0 (0,0 %) | 29 | 3 / 0 | **93,1 %** (27) | Prosa de interrogatorios parlamentarios de 1834, no catálogo de faros. |
| `china_customs_lights` | 22 | 3 | 0 | 3 (13,6 %) | 19 | 18 / 3 | 9,1 % (2) | Incluye fragmentos descriptivos y **1 inversión de signo** en Foochow (`119° 28' o` → `-119.467° W`, California). |
| `france_commission_des_phares` | 1 | 0 | 0 | 0 (0,0 %) | 1 | 0 / 0 | 100 % (1) | Un único fragmento narrativo. |
| **Total `lighthouses_fresnel`** | **3.215** | **954** | **259** | **1.213 (37,7 %)** | **1.612** | **976 / 774** | **~890 filas prosa** | Distribución de órdenes: `reflector_catoptric` 457, `1st` 304, `fresnel_unspecified_order` 247, `4th` 202, `3rd` 102, `2nd` 95, `5th` 78, `6th` 74, `lens_lantern` 42, `harbor_fanal` 11. |

### 5.3 Series anuales Board of Trade (`uk_bot_annual_series.parquet`: 182 filas)

| `table_kind` | Filas | Años únicos | Rango | Observación crítica de esquema y duplicación |
|---|---:|---:|---|---|
| `uk_bot_shipping_tonnage_entered_cleared` | 88 | 30 | 1861–1890 | **BUG DE SOBRECARGA DE ESQUEMA ([`extract_ocr.py:845-853`](../pipeline/archives/extract_ocr.py#L845-L853)):** guarda `entered_total`, `cleared_total`, `total_british`, `total_foreign`, `None`, `total_all` dentro de las columnas `sailing_vessels`, `sailing_tons`, `steam_vessels`, `steam_tons`, `total_vessels`, `total_tons`. |
| `uk_bot_registered_fleet_employed` | 59 | 27 | 1861–1889 | Esquema correcto (`vessels`/`tons` vela, vapor, total), pero repite años entre volúmenes/ediciones encuadernadas y conserva errores OCR brutos (ej. 1863: `total_tons = 8.617.727` por `3.617.727`, detectado por QC aritmético). |
| `uk_bot_vessels_totally_lost` | 35 | 16 | 1874–1889 | Esquema correcto; los 16 años se repiten 2–3 veces porque `annual-abstract-of-statistics-gb_1875-1891_37-39` encuaderna 3 ediciones consecutivas (Nos. 37, 38 y 39). |

### 5.4 Lugares de varada a 10 años (`table65_us_stranding_places.parquet`: 6.042 filas)

- Contiene **6.042 filas** de `(volumen, lugar)` extraídas de los 11 volúmenes USLSS (`5.095` cadenas `place_name` únicas; `5.140` pares únicos `(place_name, coast_section)`).
- Como Table 65/66 publica ventanas móviles de 10 años reimpresas anualmente, **no deben sumarse filas entre volúmenes**.
- Desglose por `coast_section`: `ATLANTIC_GULF` (`3.361`, `1.945` geocod.), `GREAT_LAKES` (`1.509`, `681` geocod.), `PACIFIC` (`639`, `245` geocod.), `FOREIGN` (`533`, `152` geocod. — contaminado por cabeceras de Table 64/65 que meten puertos estadounidenses en `FOREIGN`, Sección 7).

---

## 6. Control de Calidad Aritmético (QC) y Enrutamiento VLM/OCR

`validate.py` audita **3.865 comprobaciones aritméticas** sobre **722 páginas** (`arithmetic_validation_checks.parquet`, idéntico byte a byte a `arithmetic_checks_raw.parquet`, SHA-256 `f59bcc42...`):
- **Global:** `1.712 / 3.865` exactas (**44,29 %**), `1.952 / 3.865` dentro del 1 % (**50,50 %**).
- **Enrutamiento a nivel de página (`vlm_ocr_routing_manifest.parquet`, 722 páginas):**
  - `published_ocr_verified` (`exact_rate ≥ 0,95`): **43 páginas** (5,96 %)
  - `published_ocr_partial_review` (`0,50 ≤ exact_rate < 0,95`): **178 páginas** (24,65 %)
  - `route_to_vlm_olmocr2` (`exact_rate < 0,50`): **501 páginas** (69,39 %)

### 6.1 Separación imprescindible entre identidades estructuradas y chequeos heurísticos

La tasa agregada del 44,29 % **mezcla dos regímenes completamente distintos**:

| Grupo de comprobación | Chequeos | Exactos | Tasa exacta | Tasa ≤1 % | Interpretación QC real |
|---|---:|---:|---:|---:|---|
| **Identidades contables estructuradas** (`identity:*`, 11 tipos: BoT vela+vapor/tonelaje/hombres/entradas-salidas + USLSS buques+carga/salvado+perdido/personas) | **816** | **601** | **73,65 %** | **81,99 %** | **Señal limpia de calidad OCR publicado.** Destacan `sailing_plus_steam_vessels` (94,3 %), `fleet_sailing_plus_steam_vessels` (87,2 %), `sailing_plus_steam_tons` (85,0 %) y `persons_saved_plus_lost_eq_on_board` (83,3 %). Captura corrupción OCR real (`$ -> 8` en 24 casos, alfanuméricos como `10/,038`). |
| **Sumas horizontales Table 65** (`horizontal_row_sum`) | **1.482** | **844** | **56,95 %** | **56,95 %** | Señal moderada; pierde filas donde una celda anual quedó en blanco/guion OCR o se dividió un dígito. |
| **Sumas horizontales USLSS Tables 1–64** (`uslss_monthly_total_row_sum`) | **761** | **163** | **21,42 %** | **23,39 %** | **Sesgada a la baja por falsos negativos del auditor:** incluye tablas multi-métrica donde la última columna NO es la suma de las anteriores (p. ej., `annualreportope07servgoog p93`: `Total 57 12,391.77 40 17 107` suma buques + tonelaje partido en decimales + pérdidas contra tripulantes `107`). |
| **Sumas verticales genéricas** (`vertical_column_sum`) | **806** | **104** | **12,90 %** | **32,38 %** | **Sesgada a la baja por falsos negativos del auditor:** en bloques resumen como `annualreportope07servgoog p14` suma el recuento de desastres (`23`) a los valores en dólares de buques y cargas (`356.150` vs. `$356.127`), y falla en tablas con celdas vacías. |

**Denominador real en `pilot_100`:** de las 120 páginas piloto, **solo 23 páginas** tienen ≥1 chequeo aritmético (`14` enrutadas a `route_to_vlm_olmocr2`, `4` a `partial_review`, `5` `verified`), generando `214` chequeos (`141` exactos = **65,89 %**). **159 de esos 214 chequeos (74,3 %)** provienen de `uk_bot_statistical_abstract` (`76,73 %` exacto), frente a `44` en `uslss_annual_report` (`31,82 %`), `8` en `us_lighthouse_board` (`62,50 %`) y `3` en `canada_marine_fisheries` (`0,0 %`). Por tanto, el `65,89 %` del piloto **no equivale a una exactitud homogénea del OCR sobre las 120 páginas**, y confirma que el OCR publicado de Internet Archive **no alcanza** el umbral `>95 %` de [`docs/PLAN_VALIDACION_72H.md`](../docs/PLAN_VALIDACION_72H.md), justificando el paso a VLM/OCR (`olmOCR 2`) en Oleada 4.

**Diagnósticos de fallo (`2.153` chequeos no exactos):** `missing_or_unparsed_detail_rows` (`866`), `overcount_or_column_shift` (`739`), `minor_digit_substitution_le_2pct` (`258`), `ocr_alphanumeric_corruption` (`198`), `ocr_leading_digit_or_currency_artifact` (`68`), `ocr_dollar_sign_read_as_8` (`24`).

---

## 7. Geocodificación: Gazetteer, Denominadores y Limitaciones Críticas

### 7.1 Gazetteer marítimo (`maritime_gazetteer.parquet`)
- **Tamaño:** `1.662.598` filas (`965.203` `norm_name` únicos; `59,64 MB`), compuesto por `geonames` (`1.620.999`), `geonames_alt` (`24.739`), `wikidata_q39715` (`9.475`) y `wikidata_q39715_stem` (`7.385`).
- **Cobertura geográfica:** 7 países con volcado GeoNames completo (`IN` 593.873, `US` 586.208, `CA` 252.930, `FR` 94.636, `GB` 60.208, `ES` 41.731, `IE` 21.155) más faros globales de Wikidata (`SE` 4.092, `FI` 1.193, `JP` 432, `IT` 418, `AU` 367, `NO` 366, `CN` 350, `DE` 308, etc.).
- **Limitación estructural 1 (sin deduplicación):** [`geocode.py:419`](../pipeline/archives/geocode.py#L419) comenta `# Deduplicate...` pero no ejecuta `drop_duplicates()`, dejando **1.848 duplicados exactos** en `(norm_name, country_code, admin1_code, gazetteer_id)`.
- **Limitación estructural 2 (interior mezclado):** `MARITIME_FEATURE_CODES` incluye todos los `PPL` (`868.360`), `STM` (`303.504`) y `LK` (`178.576`) interiores de países continentales (EE. UU., India, Canadá), sin filtro de distancia a la costa ni a los Grandes Lagos.

### 7.2 Reconciliación exacta de denominadores en `casualties_geocoded.parquet`

| Métrica | Numerador | Denominador | Tasa | Explicación exacta |
|---|---:|---:|---:|---|
| Filas totales | 14.452 | 14.452 | 100,00 % | Incluye doble vista USLSS + duplicado FY 1884 |
| `location_or_station` no nulo (`validate.py`) | 12.900 | 14.452 | 89,26 % | `1.552` filas son `NaN` |
| `location_or_station` con `len ≥ 3` (`geocode.py`) | 12.045 | 14.452 | 83,34 % | **`855` filas** tienen basura de 1–2 car. (`'do'`: 524, `'Am'`: 95, `'I'`: 18, `'Do'`: 12, `'Br'`: 10, etc.) |
| `location_or_station` no vacío ni ruido evidente *(distrito solo / ditto / `— The`)* | ~10.037 | 14.452 | ~69,45 % | Descuenta además `1.269` filas que dicen solo `"Eleventh District"`, `"Fourth District"`, etc. (por regex de paréntesis invertido en [`extract_ocr.py:480-486`](../pipeline/archives/extract_ocr.py#L480-L486)) + `215` `'— The'`/`'Am'`/`'Br'` |
| Geocodificadas brutas (`lat.notna()`) | **4.647** | 14.452 | **32,15 %** *(38,58 % sobre 12.045)* | Incluye `12` falsos positivos `NaN -> Nān` (India), `90` falsos positivos en estados interiores de EE. UU. y desvíos multi-estado/homónimos |
| `unmatched_empty` reportado | 936 | 14.452 | 6,48 % | **Subreportado:** `1.540` filas `NaN` acabaron como `unmatched` y `12` como `exact_country_maritime` por `str(NaN or "") == "nan"` |

### 7.3 Auditoría empírica de errores de geocodificación y efecto en `pipeline/geocheck.py`

1. **Bug `NaN -> "nan"` ([`geocode.py:660`](../pipeline/archives/geocode.py#L660)):** en `DataFrame.to_dict("records")`, `float('nan')` es *truthy*, de modo que `str(row.get("location_or_station") or "")` produce `"nan"`. En `india_wrecks_casualties`, **12 siniestros sin lugar** emparejaron con **`Nān` (`geonames:1432619`, `PPL`, `32.99333° N, 74.34529° E`, interior de Jammu y Cachemira)** con `match_method = exact_country_maritime`.
2. **Mapeo 1-a-1 erróneo de distritos USLSS multi-estado (`USLSS_DISTRICT_STATE_HINT`, [`extract_ocr.py:48-61`](../pipeline/archives/extract_ocr.py#L48-L61)):**
   - El Distrito 3 (Rhode Island + **Long Island, NY**) fuerza `state_or_district = "Rhode Island"`. Al fallar `('US', 'RI', 'long island')`, Tier 2 (`exact_country_maritime`, que **no rechaza homónimos** cuando `vi == 0`) selecciona **`Long Island, North Carolina` (`34.27322, -78.56973`)**; y **`Blue Point` (Long Island, NY)** cae en **`Blue Point, Arkansas` (`CAPE` interior)**.
   - El Distrito 9 (Lagos Ontario y Erie: **NY, PA, OH**) fuerza `"Ohio"`, desplazando **`Buffalo` (NY)** a `Buffalo, OH` (`39.91591, -81.52012`, >350 km al interior) y **`Erie` (PA)** a `Erie, OH` (`41.08365, -80.65334`).
   - El arrastre de estado/distrito entre páginas llevó incluso `"Chatham, coast of Massachusetts"` (`state_or_district = "Florida"`) a **`Chatham, FL` (`25.71427, -81.24397`)**.
3. **Falsos positivos en estados interiores de EE. UU. (`121 / 4.399 = 2,75 %`):**
   - **31 filas** en Kentucky (`Ohio River`: 22, `Louisville`: 9) son **legítimas** de la estación fluvial USLSS de Louisville (Falls of the Ohio, Distrito 9), pero **deben excluirse** del análisis causal de faros costeros y cuencas DEM marítimas.
   - **90 filas** son falsos positivos puros por fuga de apellidos de capitanes o truncamientos en `Table of Wrecks` (`Miller -> SD`, `Ferguson -> MO`, `Harper -> KS`, `Hawes -> AR`, `Enoch -> UT`, `Sturgis -> SD`, `Parsons -> KS`, `Whitby, England -> WV`, `Tuckertown, NJ -> AR`, `Rivers, WI -> NM`).
4. **Homónimos interiores dentro del estado correcto (muestra aleatoria `n=20`, seed=42):** incluso acertando estado, `Cobbs Island` (VA) cayó en un islote del río James interior (`37.3160, -77.3489`) en vez de la estación costera de Eastern Shore (`37.303, -75.783`); `Burnt Island` (ME) cayó en un lago fronterizo interior (`45.7528, -67.8097`) en vez de Boothbay Harbor (`43.825, -69.640`); y `White Head` (ME) cayó en Casco Bay (`43.6456, -70.1920`) en vez de Whitehead Island, St. George (`43.979, -69.124`).
5. **Contaminación `FOREIGN` y `Faro Creek` en `table65_us_stranding_places_geocoded.parquet`:**
   - Páginas de Table 64/65 con menciones a `"foreign"` en los primeros 450 caracteres clasificaron localidades de EE. UU. como `FOREIGN` (`cc_hint = GLOBAL`), enviando `Amagansett, Long Island` a las **Islas Andamán, India (`12.400, 92.935`)** y `Bar Harbor, Me` al **Ártico canadiense (`74.389, -124.099`)**; a la inversa, localidades extranjeras reales cayeron en EE. UU. o Francia (`Cette, France -> France, ID`; `Porto Rico -> Porto Rico, WV`; `Port Maria, Jamaica -> Phare de Port-Maria, Bretaña, FR`).
   - En [`geocode.py:192`](../pipeline/archives/geocode.py#L192), `r"\bfaro\s+(?:de\s+la\s+|del\s+|de\s+)?"` recorta `"Faro "` incluso en inglés, normalizando `"Faro Creek"` (Montana) a `"creek"`, lo que empareja el fragmento `"Creek)"` con **`Faro Creek, MT`**.
6. **Impacto directo en el subconjunto activo de [`pipeline/geocheck.py`](../pipeline/geocheck.py):**
   - Filtro actual de `geocheck.py`: **2.273 filas** (`2.271` `passage_key` únicos; `1.741` `uslss_services_case_log`, `517` `uslss_table_of_wrecks`, `13` `uk_1852_rnli_wreck_register`, `1` Irlanda, `1` India).
   - **0 filas** afectadas por `NaN -> Nān` (el filtro de subcadena `matched_gazetteer_name in raw_ocr_line` lo bloquea).
   - **620 filas (27,3 %)** proceden de los 3 volúmenes USLSS con año desplazado +1 (`annualreportope02servgoog`: 288, `annualreportope05servgoog`: 273, `annualreportope04servgoog`: 59 — estas 59 son además duplicado del FY 1884).
   - **26 de 51 filas** de `Long Island` dentro de `geocheck.py` llevan coordenadas de **Carolina del Norte** (`34.273, -78.570`); **4 filas** de `Buffalo`/`Erie` llevan coordenadas del **interior de Ohio**; y **3 filas** de `Blue Point` llevan coordenadas de **Arkansas**.
   - **No proyectar estas coordenadas a cuencas DEM 3D** sin limpiar antes el geocoding, filtrar puertos de origen/estaciones de rescate vía `geocheck.py` y aplicar distancia a la línea de costa / Grandes Lagos.

---

## 8. Registro Consolidado de Bugs Detectados (Sin Modificar Datos Congelados)

Se reportan para resolución coordinada una vez concluido o pausado el cruce por hash en `pipeline/geocheck.py`:

| ID | Severidad | Archivo y línea | Descripción verificada | Impacto cuantificado en datos actuales |
|---|---|---|---|---|
| **B1** | **Crítico** | [`catalog.py:55,57,60,85,89`](../pipeline/archives/catalog.py#L55) + [`extract_ocr.py:292,410`](../pipeline/archives/extract_ocr.py#L292) | `target_year` usa el año de publicación/inicio de serie en vez del año fiscal impreso; `annualreportlig01boargoog` es **1901** (no 1852); `listlightsandfo00unkngoog` es **Canadá 1878** (no EE. UU. 1874); `annualreportope04servgoog` duplica el **FY 1884** de `lifesavingservic10unitrich`. | **2.176** filas `uslss_services_case_log` desplazadas +1 año (`620` en `geocheck.py`); **1.045** filas duplicadas FY 1884; **263** filas USLHB 1901 fechadas en 1852; **118** faros canadienses de 1878 etiquetados como `US` 1874. |
| **B2** | **Crítico** | [`geocode.py:660,719,761`](../pipeline/archives/geocode.py#L660) | `str(row.get(...) or "")` convierte `NaN` en `"nan"` (truthy en Python). | **12** siniestros de India sin lugar geocodificados a `Nān` (Cachemira interior); **1.540** `NaN` mal clasificados como `unmatched` en lugar de `unmatched_empty`. |
| **B3** | **Crítico** | [`extract_ocr.py:48-61`](../pipeline/archives/extract_ocr.py#L48-L61) + [`geocode.py:579`](../pipeline/archives/geocode.py#L579) | `USLSS_DISTRICT_STATE_HINT` colapsa distritos multi-estado a 1 solo estado (ej. D3→RI, D9→OH) y Tier 2 no bloquea homónimos cuando `vi == 0`. | `Long Island` → NC (`26/51` en `geocheck.py`), `Buffalo`/`Erie` → OH interior (`4` en `geocheck.py`), `Blue Point` → AR (`3` en `geocheck.py`), `Chatham, MA` → FL. |
| **B4** | **Crítico** | [`extract_ocr.py:1345-1392`](../pipeline/archives/extract_ocr.py#L1345-L1392) | `extract_findlay_1861` (a) mantiene `lat_hemi="N"` por chequeo sensible a mayúsculas/cabecera y (b) no salta `i+1` tras consumir la línea de longitud. | **0** latitudes negativas en `global_findlay_lighthouses` pese a **248** filas en `VICTORIA AND` (Australia invertida); **151/864** filas fantasma con `lat < 20°` leyendo longitudes como latitudes. |
| **B5** | **Alto** | [`extract_ocr.py:845-853`](../pipeline/archives/extract_ocr.py#L845-L853) | `uk_bot_annual_series.parquet` sobrescribe columnas `sailing_vessels`/`sailing_tons`/`steam_*` con tonelajes `entered`/`cleared`/`british`/`foreign` en `uk_bot_shipping_tonnage_entered_cleared` (y lo mismo haría con `lives_lost`). | **88 / 182** filas con semántica de columnas rota. |
| **B6** | **Alto** | [`extract_ocr.py:480-486`](../pipeline/archives/extract_ocr.py#L480-L486) | El regex `Station ... (...)` captura el distrito entre paréntesis (`"Eleventh District"`) en vez del nombre de la estación anterior a `"Station"`. | **1.269** filas de `uslss_services_case_log` pierden su topónimo real y fallan geocoding. |
| **B7** | **Alto** | [`extract_ocr.py:389,956`](../pipeline/archives/extract_ocr.py#L389) | Relleno sintético `"wreck_or_stranding_assisted"` / `"board_of_trade_inquiry_wreck"` cuando no se extrae causa OCR. | Infla la cobertura aparente de `cause_or_nature` en **5.913** filas (`86,0 %` de `uslss_table_of_wrecks`). |
| **B8** | **Alto** | [`geocode.py:143`](../pipeline/archives/geocode.py#L143) | La regla francesa `\bO(?:uest)?\.?\b` (`re.I`) se aplica sin comprobar `prime_meridian == "paris"`. | En `china_customs_lights`, `Foochow` (`119° 28' o`) invierte el signo a `-119,467° W` (California). |
| **B9** | **Medio** | [`extract_ocr.py:567-580`](../pipeline/archives/extract_ocr.py#L567-L580) + [`geocode.py:192,763`](../pipeline/archives/geocode.py#L192) | Clasificación `FOREIGN` de Table 65 atrapa páginas de costas de EE. UU., `GLOBAL` solo consulta 7 países y `normalize_place_name` borra `"faro "` en topónimos ingleses. | `Amagansett` → India, `Bar Harbor` → Ártico canadiense, `Port Maria` → Francia, `France` → Idaho, `Porto Rico` → WV, `Creek)` → `Faro Creek, MT`. |
| **B10** | **Medio** | [`extract_ocr.py:668,1737-1771`](../pipeline/archives/extract_ocr.py#L668) | `uslss_monthly_total_row_sum` y `vertical_column_sum` aplican sumas a tablas de columnas heterogéneas (ej. desastres + dólares o tonelaje decimal + tripulantes). | Genera cientos de falsos negativos en `arithmetic_validation_checks.parquet` y deprime artificialmente la tasa exacta global (`44,29 %` vs. `73,65 %` en identidades estructuradas). |
| **B11** | **Medio** | [`extract_ocr.py:1605-1609`](../pipeline/archives/extract_ocr.py#L1605-L1609) | `extract_lighthouses_and_fresnel` acepta cualquier línea de prosa que mencione un orden óptico + palabra genérica (`light`/`point`/`tower`). | ~**890** filas de prosa/leyendas en `lighthouses_fresnel_extracted.parquet` (`canada` 86,8 %, `uk_parliament` 93,1 %, `uk_royal_comm` 71,2 %, `us_lighthouse_board` 38,5 %). |
| **B12** | **Medio** | [`extract_ocr.py:517-521`](../pipeline/archives/extract_ocr.py#L517-L521) | `lives_lost` en `uslss_services_case_log` solo busca cifras arábigas (`\d+ persons lost`). | **0 / 6.598** filas con `lives_lost` poblado pese a registrarse en prosa con palabras (*«one was lost»*, *«all saved»*). |
| **B13** | **Menor** | [`geocode.py:419-421`](../pipeline/archives/geocode.py#L419-L421) + [`download.py`](../pipeline/archives/download.py) | Falta `drop_duplicates()` en `maritime_gazetteer.parquet` (`1.848` duplicados exactos); `bvpb_407385_path146164.pdf` sin manifestar; `catalog.py` comenta 38 volúmenes siendo 47; falta `pipeline_run_summary.json`. | Sin pérdida de datos; reduce precisión de conteo de homónimos en `hits[:5]` y deja 1 fichero fuera de `downloaded_files_sha256.parquet`. |

---

## 9. Artefactos Verificados, Hashes SHA-256 y Comandos Reproducibles

### 9.1 Manifiesto SHA-256 de artefactos procesados y catálogos (`data/{raw,processed}/archives/`)

| Fichero | Filas | Tamaño (B) | SHA-256 verificado en disco |
|---|---:|---:|---|
| `data/processed/archives/manifests/volume_catalog.parquet` | 47 | 20.933 | `d78c535fe36002612ec52bd3f8a9e28f8b6e83c9d2466ec5dca7853baf023365` |
| `data/processed/archives/manifests/download_manifest.parquet` | 47 | 30.965 | `7039332afcea56066feed5b531e12b408ce093fe048be4f8b42f3184add871e7` |
| `data/processed/archives/manifests/download_manifest.json` | — | 70.807 | `584e10829a089ea470008b315c15fc1da4bb74ce398e9753b47b998e15801334` |
| `data/processed/archives/manifests/downloaded_files_sha256.parquet` | 208 | 28.194 | `ce68c890d487dd1b4a0e23c5755b279998c16962a795158b9ca68d227f766f6d` |
| `data/processed/archives/index/volume_page_index.parquet` | 13.086 | 568.888 | `375b94c038b084aae4c96dd2abdc8b3a3f765f4e914b17335c83ac3d5a5673ee` |
| `data/processed/archives/index/volume_index_summary.parquet` | 47 | 15.827 | `7683f72232a48f5a194fcce7553e3f2c39a09bea594bcdbc5fa73882d6e223aa` |
| `data/processed/archives/index/volume_index_summary.json` | — | 29.991 | `86e388b6f98c98c65904299abec3b091099d269328660743bd580a395da02b36` |
| `data/processed/archives/pilot_100/pilot_100_manifest.parquet` | 120 | 70.575 | `b79c35ba7be3280397f06a8066b9e3a22d90c9d85004c59b83ecf71f5b857fb2` |
| `data/processed/archives/pilot_100/pilot_100_manifest.json` | — | 239.222 | `50abb3fc66da51db09bf233469837c6dbebc787a98c5b9c47bb8c726d7cb7db1` |
| `data/processed/archives/extracted/casualties_extracted.parquet` | 14.452 | 1.475.665 | `86ba5b0aee1b23143925678002e526b63d50ab6671f8521577d4656bd952d578` |
| `data/processed/archives/extracted/lighthouses_fresnel_extracted.parquet` | 3.215 | 323.548 | `6e4bff099cc84e118c2cc44f2f45f406b54d97f808d5b71e7c4735d46abd2e32` |
| `data/processed/archives/extracted/uk_bot_annual_series.parquet` | 182 | 26.040 | `a925cdf1e4070f287e129e4f757c226f64a14d340290add02d8b54c265a70277` |
| `data/processed/archives/extracted/table65_us_stranding_places.parquet` | 6.042 | 232.996 | `aeb76a374b3fefd5f50ac810ce1157730f0a877ce13b13a1a7ef306e8624413b` |
| `data/processed/archives/extracted/arithmetic_checks_raw.parquet` | 3.865 | 206.948 | `f59bcc42b2ce9955ef2571836725d3b84e1eeac698bd9560f42110c9fdde0773` |
| `data/processed/archives/extracted/extraction_summary.json` | — | 2.844 | `1d1258781907f6c82582c73b376487407f8a90ce60516f321bcf23c5180f1e5c` |
| `data/processed/archives/validation/arithmetic_validation_checks.parquet` | 3.865 | 206.948 | `f59bcc42b2ce9955ef2571836725d3b84e1eeac698bd9560f42110c9fdde0773` |
| `data/processed/archives/validation/vlm_ocr_routing_manifest.parquet` | 722 | 21.881 | `b96038f4dae2f99c74072671b5d527d8e1a9b1014449d65d211a97ce1e724d29` |
| `data/processed/archives/validation/validation_and_covariates_report.json` | — | 22.369 | `7103adc15af3bb296dd0ee1424d6f713820be9d0b7e9d421a4ac8e27bf706e98` |
| `data/processed/archives/geocoded/maritime_gazetteer.parquet` | 1.662.598 | 59.635.468 | `d6a00728c4f736a96b59d2ebc0ec576a0b242f9827115fded95fdc538be485e0` |
| `data/processed/archives/geocoded/gazetteer_manifest.json` | — | 3.563 | `009976ff8c10b1de273a1cc6d5bdac8e3403c0357ce5b41255895c19f991d8c2` |
| `data/processed/archives/geocoded/casualties_geocoded.parquet` | 14.452 | 1.564.646 | `55f5eab7649a6d833db26f5bc8677013f62c8502ef5de0f4be853609bf9679f9` |
| `data/processed/archives/geocoded/lighthouses_fresnel_geocoded.parquet` | 3.215 | 369.484 | `57aa069bd4f28b609773ed69e1a357c519aaad3f22949e1f46d79d7b614de22c` |
| `data/processed/archives/geocoded/table65_us_stranding_places_geocoded.parquet` | 6.042 | 320.154 | `b786ae632946054d246caac5b3e67c49f48bf6c75fcaf58a9a68133354ca9433` |
| `data/processed/archives/geocoded/geocoding_summary.json` | — | 5.110 | `32053965b2c3dd2e36c05554a521df9194f3bbab3a838ed975aaabd922f929f6` |
| `data/raw/archives/catalogs/repository_access_audit.json` | — | 5.460 | `acff9bf8980123ee135420377cd1461ab298368df7bcf1f07e76bf9af5b16858` |
| `data/raw/archives/catalogs/volume_catalog.json` | — | 92.957 | `822af16c562e35b534aff1b4f955817f701e0ef9c57cc3ed76daabd1c5fc9f08` |
| `data/raw/archives/catalogs/hathitrust_holdings.json` | — | 75.990 | `32dbdcc7a04b23309da79f91d8cdaa10c9d9d5a8a814733aae7046f03f404f71` |
| `data/raw/archives/catalogs/bnf_catalog_records.json` | — | 9.911 | `1cca2723b16db077ca2eb4816a41f1373624c9c12e6c9be90829801e92c510c4` |
| `data/raw/archives/catalogs/europeana_spain_france_records.json` | — | 10.143 | `a4c53ba15a17619e87226016b8903948a066bdb50a74c2c18ed1770a3293b696` |

*(Los 208 hashes individuales de PDFs y ficheros OCR constan en `downloaded_files_sha256.parquet`; los 8 hashes de los volcados GeoNames/Wikidata constan en `gazetteer_manifest.json`; el PDF adicional no manifestado `bvpb_407385_path146164.pdf` tiene tamaño `24.079.474 B` y SHA-256 `660f80322a90c8c97a8d41955d6a73d79f098086544ebd444d08889a3ab282d6`.)*

### 9.2 Comandos reproducibles (CPU local)

```sh
# Entorno común desde la raíz del repositorio
export PY=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD/_local/deps:$PWD"

# 1. Verificación completa en SOLO LECTURA (19 pruebas unitarias + SHA-256 de 47 PDFs, 120 PNGs, 120 OCRs, 12 Parquets y 8 gazetteers)
"$PY" -m unittest discover -s pipeline/archives -p "test_*.py" -v

# 2. Ejecución directa del archivo de pruebas (equivalente)
"$PY" -m unittest pipeline/archives/tests/test_archives.py -v
```

> **Advertencia antes de regenerar:** los comandos siguientes **sobrescriben** `data/processed/archives/` y cambian el SHA-256 de `casualties_geocoded.parquet`. **No ejecutarlos** mientras esté activo el cruce por `passage_key` en `pipeline/geocheck.py` ni antes de aplicar las correcciones de los bugs B1–B13:

```sh
# Regeneración 100 % offline desde la caché local (sin descargas ni llamadas de red)
"$PY" -m pipeline.archives.indexer --from-cache --pilot-pages 120 --dpi 200
"$PY" -m pipeline.archives.extract_ocr
"$PY" -m pipeline.archives.validate
"$PY" -m pipeline.archives.geocode

# Orquestador completo desde caché local (genera además manifests/pipeline_run_summary.json)
"$PY" -m pipeline.archives.run_all --skip-catalog --skip-download --skip-gazetteer-build

# Solo si se requiere reconstruir desde cero con red abierta (omite los HTTP 403 respetados):
# "$PY" -m pipeline.archives.catalog
# "$PY" -m pipeline.archives.download --max-priority 2
# "$PY" -m pipeline.archives.geocode --build-gazetteer-only
```
