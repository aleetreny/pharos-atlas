# Arquitectura, historia y óptica documental

El módulo [heritage_extra](../pipeline/heritage_extra/) conserva las declaraciones y desacuerdos de las fuentes de 0.5.6. Para consultas del atlas utilizar la [selección final](atlas_extra.md#3-arquitectura-e-historia) de `atlas_extra/heritage.parquet`. Esta selección aplica un segundo control de identidad, distancia, licencia y novedad. Aporta 8.391 declaraciones en 2.342 estaciones. La revisión humana de los originales sigue pendiente.

## 1. Universo y niveles de evidencia

Se procesaron en local 181 archivos de entrada para las 14.744 estaciones cartografiadas. De ellas, 269 tienen códigos en conflicto y 117 agrupan varias entidades fuera de la excepción documentada de Hatteras. Una cumple ambos criterios, por lo que quedan 14.359 elegibles en esta etapa. El filtro final exige una sola entidad.

El inventario separa 27.509 declaraciones en 14.735 permisivas, 5.116 de otros regímenes, 7.006 candidatas y 652 en conflicto. Una declaración representa un atributo de una fuente. Una estación puede tener varias. Los 4.283 identificadores distintos en el primer grupo incluyen corroboraciones de valores conocidos. Dentro de ese grupo, 10.226 declaraciones en 2.583 estaciones aportan algún valor sin equivalente en las tablas principales o auxiliares. Las 2.583 son el punto de partida para el segundo control.

## 2. Archivos y claves

En `data/processed/heritage_extra/`, `metrics.json` desglosa entradas, relaciones, filtros y huellas SHA-256. `SHA256SUMS` cubre los ocho Parquet y las métricas.

| Archivo | Filas | Estaciones | Bytes |
|---|---:|---:|---:|
| `contributions.parquet` | 14.735 | 4.283 | 1.362.813 |
| `contributions_sharealike.parquet` | 875 | 740 | 118.671 |
| `contributions_odbl.parquet` | 3.682 | 1.859 | 381.720 |
| `contributions_noncommercial.parquet` | 283 | 242 | 54.640 |
| `contributions_restricted.parquet` | 276 | 98 | 60.396 |
| `candidates.parquet` | 7.006 | 5.480 | 693.830 |
| `conflicts.parquet` | 652 | 583 | 123.635 |
| `station_summary.parquet` | 14.744 | 14.744 | 219.044 |

### 2.1 Esquema de declaraciones (42 columnas)

Los 7 archivos de declaraciones (`contributions*.parquet`, `candidates.parquet`, `conflicts.parquet`) comparten exactamente las mismas **42 columnas** definidas en [`pipeline/heritage_extra/schema.py`](../pipeline/heritage_extra/schema.py):

| Grupo | Columna | Tipo Arrow | Obligatoria | Descripción |
|---|---|---|:---:|---|
| Identidad | `claim_id` | `large_string` | Sí | Hash determinista único en los 7 archivos |
| Identidad | `station_id` | `large_string` | Sí | Clave foránea exacta a `counted_stations(has_coordinates)` |
| Identidad | `entity_id` | `large_string` | Sí | Entidad vinculada dentro de la estación |
| Identidad | `country` | `large_string` | No | Código de país de la estación en 0.5.6 |
| Valor | `domain` | `large_string` | Sí | Dominio cerrado (`architecture`, `history`, `heritage`, `lifecycle`, `optics`) |
| Valor | `attribute` | `large_string` | Sí | Atributo cerrado (49 atributos válidos en `ATTRIBUTES`) |
| Valor | `value` | `large_string` | Sí | Valor normalizado en texto (secuencias de color con `/`) |
| Valor | `value_num` | `double` | No | Valor numérico (p. ej. metros) |
| Valor | `value_int` | `int32` | No | Valor entero (p. ej. año, mm focal) |
| Valor | `value_date` | `large_string` | No | Fecha ISO (`YYYY-MM-DD` o `YYYY-MM`) |
| Valor | `value_unit` | `large_string` | No | Unidad (`m`, `year`, `iso_date`, `mm`, etc.) |
| Valor | `value_precision` | `large_string` | No | Precisión (`day`, `month`, `year`, `multi_year`, `century`, `ft_converted`, etc.) |
| Valor | `raw_value` | `large_string` | Sí | Cadena literal de origen antes de normalizar |
| Valor | `raw_term_id` | `large_string` | No | QID o código de catálogo nativo |
| Semántica | `semantic_scope` | `large_string` | Sí | Significado operativo exacto de la declaración |
| Guardas | `is_first_lit_claim` | `bool` | Sí | Siempre `false` (prohibida promoción a `first_lit`) |
| Guardas | `is_substituting_release` | `bool` | Sí | Siempre `false` (contrato estrictamente aditivo) |
| Guardas | `color_source_guard` | `large_string` | Sí | `not_applicable`, `structure_or_daymark_field`, `wikidata_item_unqualified` |
| Guardas | `temporal_guard` | `large_string` | Sí | Guarda temporal explícita (14 valores cerrados) |
| Fuente | `source` | `large_string` | Sí | Identificador de fuente normalizado |
| Fuente | `source_kind` | `large_string` | Sí | `official_hydrographic`, `official_heritage`, `official_archive_curated`, `academic_dataset`, `crowdsourced_kb`, `crowdsourced_map`, `secondary_wiki` |
| Fuente | `source_record_id` | `large_string` | Sí | Identificador de registro en la fuente |
| Fuente | `source_station_type` | `large_string` | No | Tipo de ayuda/estructura reportado por la fuente |
| Prueba ID | `identity_tier` | `large_string` | Sí | `direct_key`, `release_link`, `corroborated_multilingual`, `corroborated_region_name`, `weak_or_disputed` |
| Prueba ID | `identity_basis` | `large_string` | Sí | Regla de emparejamiento utilizada |
| Prueba ID | `identity_evidence` | `large_string` | Sí | Evidencia legible (clave, token, distancia, brecha) |
| Prueba ID | `identity_distance_m` | `double` | No | Distancia geodésica al candidato aceptado (m) |
| Prueba ID | `identity_next_gap_m` | `double` | No | Distancia al segundo vecino más cercano en 3D ECEF (m) |
| Derechos | `license` | `large_string` | Sí | Nombre exacto de la licencia |
| Derechos | `license_url` | `large_string` | No | URL de la licencia |
| Derechos | `rights_tier` | `large_string` | Sí | `public_domain`, `cc0`, `permissive_attribution`, `sharealike`, `odbl`, `noncommercial`, `restricted_reference` |
| Derechos | `attribution` | `large_string` | Sí | Cadena de atribución requerida |
| Procedencia | `source_url` | `large_string` | No | URL de ficha/descarga oficial |
| Procedencia | `raw_file` | `large_string` | Sí | Ruta relativa del archivo fuente local |
| Procedencia | `raw_sha256` | `large_string` | Sí | SHA-256 verificado del archivo fuente local |
| Procedencia | `locator` | `large_string` | Sí | Índice/fila/campo exacto dentro del archivo fuente |
| Procedencia | `evidence_sha256` | `large_string` | Sí | Hash del bloque de evidencia |
| Adjudicación | `status` | `large_string` | Sí | `usable`, `candidate`, `conflict` |
| Adjudicación | `quarantine_reason` | `large_string` | No | Código de cuarentena/conflicto (nulo en todas las filas `usable`) |
| Adjudicación | `baseline_relation` | `large_string` | Sí | `new_vs_all_release`, `new_vs_core_present_in_aux`, `corroborates_release`, `refines_release`, `conflicts_release`, `uncompared_candidate` |
| Adjudicación | `conflict_detail` | `large_string` | No | Valores en desacuerdo con la release o entre fuentes |
| Adjudicación | `notes` | `large_string` | No | Advertencias semánticas o metodológicas |

Las secuencias de color usan `/`. La tabla `station_summary.parquet` contiene una fila por estación, banderas de disponibilidad anterior, recuentos por licencia y banderas de mejora por dominio. Para agregar, contar `DISTINCT station_id` tras aplicar el filtro relevante. Valores de altura dentro de la tolerancia de origen pueden coexistir. Evitar escoger una fila arbitraria.

## 3. Controles de significado

- `tower_height_m` mide la torre. Se separaron las alturas sobre el terreno de la marca diurna y de la lámpara de Finlandia. Las observaciones `daymark_above_ground_m` y `lamp_above_ground_m` tampoco representan la elevación focal sobre el agua. Las 249 medidas USCG que coinciden con el plano focal dentro de un pie quedan en espera.
- `structure_color_sequence` procede de descripciones de la estructura. `item_color` identifica el color del objeto en Wikidata sin garantizar la parte pintada. Se apartan 1.235 declaraciones multivaluadas sin color primario. Una señal luminosa de color no identifica la pintura de la torre.
- `P571`, `P729`, las obras, la inclusión en un censo y la fecha de protección describen eventos diferentes. Se conservan por separado las listas de intervenciones finlandesas y la primera mención de una lente en F-LAN. Ninguno de estos datos actualiza `year_first_lit`. El registro federal estadounidense conserva la precisión mensual cuando falta el día.
- El [registro de originales japoneses](validation/jcg_sources.csv) relaciona la huella del testimonio con `guide.pdf` o `guide4.html`. Se comprueban el archivo y el localizador. Las fechas de encendido pueden corresponder a torres posteriores.
- Los 4.623 registros marcados para retirada en NGA permanecen como candidatos. Las contradicciones se pueden consultar por `quarantine_reason` y `conflict_detail`. La selección final excluye la procedencia estonia con declaraciones contradictorias de licencia. Las fuentes de `holdout_aids` se usan para descripción y quedan fuera del entrenamiento del clasificador.
- Las fuentes ODbL, copyleft, no comerciales y de consulta restringida permanecen en cuatro ficheros separados. Ninguna se proyecta en `atlas_extra/heritage.parquet`. Conservar fuente, atribución y licencia por declaración, incluso al agrupar por estación.

## 4. Contribución por fuente antes de la selección final

Las columnas de novedad comparan contra todas las tablas de la entrega, incluidas `service_claims` y `design_claims`. Los recuentos de estaciones se solapan. El resultado favorece los países con registros públicos detallados. Finlandia y Estados Unidos aportan 1.323 de las 2.342 estaciones de la selección final.

| Fuente | Filas permisivas | Estaciones | Estaciones con dato nuevo |
|---|---:|---:|---:|
| `auslights_curated` | 27 | 24 | 24 |
| `ca_ccg_notmar` | 986 | 383 | 162 |
| `ca_parks_heritage` | 517 | 85 | 85 |
| `cl_cmn` | 3 | 1 | 1 |
| `de_bsh` | 128 | 53 | 33 |
| `ee_nma` | 103 | 34 | 34 |
| `fi_vayla` | 4.680 | 719 | 719 |
| `flan_fr` | 357 | 103 | 103 |
| `fr_merimee` | 580 | 81 | 81 |
| `fr_shom_balisage` | 306 | 126 | 87 |
| `jcg_history` | 21 | 21 | 21 |
| `jp_jcg_meiji` | 30 | 30 | 30 |
| `jp_jcg_supplements` | 7 | 7 | 0 |
| `kr_khoa_lndmrk` | 54 | 54 | 0 |
| `lv_lja` | 28 | 14 | 7 |
| `nl_rws` | 2 | 2 | 1 |
| `no_kystverket` | 513 | 133 | 133 |
| `nps94` | 951 | 245 | 192 |
| `nz_mnz` | 102 | 14 | 14 |
| `qld_qhr` | 21 | 7 | 7 |
| `tw_motcmpb` | 92 | 24 | 24 |
| `uk_hes_scotland` | 237 | 79 | 79 |
| `us_nps_nrhp` | 1.032 | 344 | 344 |
| `uscg_navcen` | 691 | 483 | 475 |
| `wikidata_p1419` | 161 | 161 | 0 |
| `wikidata_p462` | 1.209 | 1.209 | 788 |
| `wikidata_p576` | 224 | 224 | 0 |
| `wikidata_p729` | 1.673 | 1.673 | 0 |

## 5. Cobertura de atributos en la extracción amplia

Se utilizan aquí los valores de `net_increments_permissive`, con todas las observaciones permisivas previas al segundo filtro. Por ejemplo, las 168 alturas adicionales se reducen a 148 en el atlas. Una medición presente en el inventario inicial puede tener advertencias de calidad.

| Atributo | Base completa | Ganancia | Unión amplia |
|---|---:|---:|---:|
| `tower_height_m` | 9.628 | 168 | 9.796 |
| `single_color_any` | 8.148 | 919 | 9.067 |
| `color_incl_sequence` | 8.148 | 1.109 | 9.257 |
| `official_daymark_color` | 8.148 | 662 | 8.810 |
| `color_pattern` | 2.082 | 744 | 2.826 |
| `shape_any` | 6.428 | 666 | 7.094 |
| `official_structure_shape` | 6.300 | 679 | 6.979 |
| `material` | 2.419 | 70 | 2.489 |
| `structural_system` | 333 | 94 | 427 |
| `architectural_style` | 112 | 2 | 114 |
| `architect_or_engineer` | 0 | 43 | 43 |
| `structure_condition` | 0 | 63 | 63 |
| `fresnel_order` | 1.643 | 129 | 1.772 |
| `optic_type_official` | 0 | 23 | 23 |
| `original_optic_raw` | 0 | 143 | 143 |
| `heritage_register_id` | 0 | 597 | 597 |
| `heritage_protection_status` | 0 | 631 | 631 |
| `heritage_designation_date` | 0 | 597 | 597 |
| `station_established_year` | 200 | 74 | 274 |
| `tower_built_year` | 199 | 173 | 372 |
| `construction_year_official` | 0 | 277 | 277 |
| `any_built_or_construction_single_year` | 199 | 450 | 649 |
| `construction_start_year` | 0 | 43 | 43 |
| `construction_year_tokens` | 0 | 484 | 484 |
| `construction_century` | 0 | 80 | 80 |
| `heritage_datation_raw` | 0 | 67 | 67 |
| `optic_original_year` | 0 | 90 | 90 |
| `optic_replacement_year` | 0 | 4 | 4 |
| `replacement_tower_lit_year` | 0 | 6 | 6 |
| `tower_lighting_reported_date` | 0 | 36 | 36 |
| `census_first_seen_year` | 0 | 103 | 103 |
| `census_first_lenticular_year` | 0 | 101 | 101 |
| `census_optic_type` | 0 | 102 | 102 |
| `service_entry_p729` | 1.806 | 0 | 1.806 |
| `dissolved_or_abolished_p576` | 239 | 0 | 239 |
| `service_automated_year` | 0 | 14 | 14 |
| `service_demanned_year` | 0 | 14 | 14 |
| `owner_or_operator` | 0 | 867 | 867 |
| `structure_category_official` | 0 | 1.321 | 1.321 |

## 6. Reproducción

Desde la raíz, preparar el [entorno del proyecto](../pipeline/README.md). Utilizar las instantáneas locales. Los enlaces y las coincidencias son evidencia para exploración, sin certificación humana ni uso de navegación.

```sh
"$P" -m pipeline.heritage_extra.build
"$P" -m unittest -v pipeline.heritage_extra.test_heritage_extra
(cd data/processed/heritage_extra && shasum -a 256 -c SHA256SUMS)
```
