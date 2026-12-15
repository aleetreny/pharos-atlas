# PharosAtlas · Contrato de datos del backend

**Backend 0.5.6 para integración local.** El [dictamen técnico](../research/audits/FINAL_COMPLETENESS_AUDIT.md) es `product_backend_ready=true`. El paquete está en `data/processed/release/` y ocupa 4.876.825.833 bytes con manifiesto y sumas. Se conserva fuera de Git. Un clon de GitHub necesita una copia íntegra de ese directorio para consumir los datos.

El indicador `release_ready=false` del manifiesto corresponde a la publicación general. Sigue pendiente la revisión humana de la evidencia y de los permisos de redistribución. Los datos sirven para la exploración histórica. No usarlos para navegación, diagnóstico de seguridad ni predicción de daños. Las estimaciones causales nulas indican evidencia insuficiente.

## Entrada desde `web/`

Resolver las rutas desde una única raíz de datos de la versión 0.5.6. Para la vista inicial bastan el índice de búsqueda y las teselas de estaciones. Cargar los demás archivos bajo demanda. La clave de unión es `station_id`.

| Ruta desde la raíz de datos | Bytes | Uso |
|---|---:|---|
| `search.json.gz` | 417.227 | Búsqueda por nombre y país. Decodificar gzip una sola vez, teniendo en cuenta la descompresión HTTP. |
| `stations.pmtiles` | 4.072.467 | Capa `stations`, zoom 0–8, con 14.744 posiciones de referencia. |
| `pharos.duckdb` | 74.985.472 | Consultas en solo lectura. Empezar por `station_assets` y `counted_stations`. |
| `hybrid/hero_candidates.parquet` | 799.660 | 2.627 principales, también disponibles en `heroes` dentro de DuckDB. |
| `hybrid/triage.parquet` | 1.589.351 | Alternativas opcionales para 314 estaciones adicionales. Registrar el Parquet por separado y exigir `fallback_p18=true`. |

Las fotos se referencian por URL. Conservar autor, crédito, enlace y licencia individual. Una alternativa P18 requiere revisión y no debe sustituir a una principal. Consultar [las condiciones de cada capa](#licencias-y-trazabilidad) antes de distribuir el paquete.

## Carga y verificación

1. Leer `manifest.json`, exigir `schema_version` conocida y comprobar el SHA-256 del manifiesto indicado en el inventario al final de este documento. `SHA256SUMS` cubre el manifiesto y cada archivo del paquete. Conservar el corte completo e inmutable. No mezclar archivos de versiones diferentes.
2. Para búsqueda, `search.json.gz` se descomprime una sola vez como UTF-8. `columns` determina las posiciones de cada array de `rows`. También está disponible `search.json`. Las coordenadas de búsqueda se redondean a seis decimales. Filtrar `count_default` y excluir coordenadas nulas antes de dibujar. Un valor ausente nunca equivale a cero.
3. Para consultas, adjuntar `pharos.duckdb` en solo lectura y seleccionar la base adjunta. El formato de almacenamiento se fija en v1.2.0. [La prueba de WebAssembly](../pipeline/check_wasm.cjs) registra los bytes del archivo, ejecuta las consultas incluidas abajo y abre también los Parquet externos. La base contiene las tablas y cinco vistas del núcleo. Las tablas de `separate/` requieren registro independiente. No activar extensiones de red para esta comprobación.
4. Para mapas, usar lecturas HTTP parciales con respuestas 206, rangos de bytes, ETag estable y CORS apropiado. Servir los contenedores sin compresión HTTP adicional que cambie los offsets. Se pueden mantener en almacenamiento de objetos por versión. No se ha desplegado este paquete.

## Identidad, fechas y recuentos

| Unidad | Clave | Regla de uso |
|---|---|---|
| Objeto de catálogo | `entity_id` | `global/PharosGlobal.parquet` conserva el registro y su procedencia. Puede representar otra torre del mismo lugar. |
| Estación | `station_id` | `global/membership.parquet` vincula cada objeto con una sola estación. La estación puede tener varios objetos, luces o fotografías. |
| Recuento provisional | `count_id` | La vista `counted_stations` selecciona el representante de recuento. Los conflictos de identificador siguen sin resolver. No transferir fechas, geometrías ni declaraciones entre sus miembros. |
| Luz principal | `light_id` | La vista `station_lights` relaciona luces con la estación, programa, estado del modelo y evidencia de vigencia. |
| Señal de una ayuda | `record_id` | La vista `station_signals` conserva principales y secundarias, incluso las que carecen de programa. `parent_light_id` apunta a la ayuda y `light_id` a su componente. |
| Registro nacional | `source, source_id` | Es una observación de origen. `candidate_station_id` puede faltar. `global/identity_conflicts.parquet` conserva desacuerdos. No hacer uniones por nombre o distancia mínima sin revisión. |

Usar `global/counted_coverage.csv` para estadísticas sin dobles códigos. `global/station_coverage.csv` y `global/stations.json` describen la agrupación previa. Los países aproximados por costa más cercana pueden ser inciertos. Las coordenadas nulas excluyen del mapa, conservan el objeto en búsqueda. Las fichas y la geometría usan longitud y latitud WGS84 en grados. Los valores lat/lon de un registro no sitúan automáticamente todas las torres históricas.

En `code_conflicts`, `review_basis='same_nga_and_admiralty'` indica coincidencia completa. Para `reviewed_nga_different_admiralty_prefix` se mantiene el mismo número NGA y las cifras del identificador Admiralty coinciden, con prefijos distintos. Usar `admiralty_wd` y `admiralty_aid` para los valores de origen. `admiralty` queda nulo en estos pares. `reviewed_jcg_duplicate_label` marca dos objetos para 鞍埼灯台, sin suponer que comparten códigos hidrográficos. Un par en conflicto cuenta una sola vez de manera provisional, sin transferir evidencias entre estaciones.

En `stations`, `year_station_established` representa establecimiento, `year_first_lit` primera exhibición de la luz en el lugar descrito, `year_tower_built` construcción y `year_fresnel_upgrade` una sustitución posterior de óptica. No rellenar huecos con `p571`, P729, un censo, fabricación de lente ni el año de una reforma. `date_license` y `date_source` corresponden a las fechas. Para cada `*_claim_id`, consultar `event_claims.event_id` y conservar calidad, fuente y cautelas. `service_claims` recoge P729 y P576. Los campos `reported_*` y `heritage_year_tokens` conservan semánticas nacionales sin conciliarlas por defecto.

Para mostrar el primer encendido o la reconversión, unir por `year_first_lit_claim_id` o `year_fresnel_upgrade_claim_id` y comprobar `station_id`, `event_type` y año. Una estación puede tener varios testimonios para el mismo episodio. `event_claims` conserva también candidatos sin fecha proyectada. `event_precision='day'` permite usar `exhibition_date` en formato ISO. Si `event_precision='month'`, usar `exhibition_month` (AAAA-MM) y conservar `exhibition_date` nulo. Con precisión anual, mostrar solo `event_year`. `raw_sha256` identifica el documento local cuando está disponible y `evidence_sha256` la evidencia normalizada según el [protocolo](../research/episodes.md). `raw_scope='indexed_excerpt'` identifica extractos indexados, con comprobación pendiente del original completo. `census_id` remite a la fila principal de F-LAN y `census_ids` incluye las filas asociadas, separadas por `|`. En las [listas francesas](../research/fr_optics.md) se conservan el crédito en `source_attribution` y la advertencia de la copia de 1861 en `scan_legacy_license`. Se ofrecen solo hechos y referencias. La entrega excluye escaneos y pasajes. La ausencia de `co_intervention_flags` no descarta otras obras simultáneas. `treatment_eligible` sigue en falso. Los recuentos de contraste con P571 están en `global/projection.json`, dentro de `dates.inception_audit`.

Los cambios `catadioptric_change`, `lens_change`, `predecessor_optic`, `multiple_towers_optic`, `fresnel_installation` y `fresnel_new_tower` quedan fuera de `year_fresnel_upgrade`. `prior_optic_basis` señala evidencia estadounidense de un aparato previo sin necesidad de conocer el primer año del servicio. `source_pdf_page` identifica la página PDF desde uno para los nuevos escaneos federales. Conservar las condiciones que acompañan a cada registro. Los créditos de terceros identificados en el corte anterior se excluyeron del núcleo y de la evidencia de material de `fabric`. Los años de `nearby/dated_claims.parquet` siguen como hipótesis de investigación local sin autorización de redistribución.

`catalog_light_candidates` aplica los vetos documentales y de dirección. Una entrada solo indica evidencia a fecha del boletín. `present_day_claim_allowed` es falso en toda la entrega. `global/vintage.parquet` permite investigar discrepancias. Mantener `review_identity`, `possible_extinction`, `optical_match_only` y `unverified` separados de una confirmación de actividad. Las candidatas `stratum=fixed_tower_review` carecen de identidad aceptada y están fuera de las vistas de estación. Los clasificadores de `separate/transfer/` son diagnósticos.

### Disponibilidad por estación

`station_assets` y `global/station_assets.parquet` resumen la cobertura sin duplicar por color, época ni señal. Filtrar `count_default` para recuentos y además `has_coordinates` para el mapa. `main_lights`, `playable_lights` y `mapped_lights` cuentan luces principales, reproducibles y con área en algún escenario. `example_light_id` identifica la primera clave ordenada que combina programa reproducible y superficie visible con 1, 5 y 20 millas en esa misma luz. Admite duraciones ilustrativas. `listed_example_light_id` exige también una referencia de `catalog_light_candidates` y descarta duraciones o periodos supuestos. Puede seleccionar otra luz. Ninguna acredita vigencia actual.

`embedding_row` permite recuperar el vector de la foto candidata y vale nulo si falta. Los tres indicadores `dated_*` comprueban presencia de una fecha en la estación. La coexistencia de una fecha, una señal y una imagen no establece que pertenezcan a la misma torre histórica.

## Señales ópticas y acústicas

`signals.parquet` tiene una fila por señal procesada. `signature` y `audio` son cadenas JSON anulables. Para una luz, `code`, `groups`, `colors`, `letter`, `count`, `alternating` y `period_ms` describen el ritmo. Cada elemento de `steps` contiene encendida, duración en milisegundos y color forzado o nulo. Un color nulo remite al sector o color único compatible. No alternar automáticamente una lista de sectores. Para `FFL` y `FLFL` con pasos, leer `levels` por índice junto a `steps`. `fixed` mantiene la luz de fondo encendida y `peak` indica el máximo. La relación de intensidad entre ambos es desconocida. `FLFL` identifica picos largos y se distingue de un destello suplementario `long_flash`. La fase absoluta en el tiempo queda desconocida.

| Valor de `timing` | Interpretación |
|---|---|
| `published` | Duraciones publicadas que cuadran con el ciclo |
| `published_repeated` | Primer ciclo completo tras comprobar repetición en la fuente |
| `constant` | Encendida con duración nula y sin reinicio |
| `equal_halves` | Isofase dividida en mitades |
| `assumed_period`, `assumed_widths` | Representación ilustrativa. Identificar siempre el supuesto |
| `insufficient`, `timing_conflict`, nulo o lista vacía | Abstenerse de reproducir |

En audio, reproducir únicamente ciclos con `timing=published`, `period_ms` positivo y suma coincidente en `on_off_ms`, empezando con sonido. `emitter` conserva el emisor y `count` el número de señales. `waveform` y `synthesized` indican síntesis ilustrativa. `pitch_hz` puede faltar. Una indicación RACON pertenece a radio y no genera audio. Para NGA y USCG exigir también que la longitud de la lista sea el doble de `count`. Cada par representa un toque y su silencio, en el orden de la fuente. El silencio de un toque único puede ser la diferencia entre periodo y duración. Los ciclos repetidos se reducen solo cuando son copias exactas. No convertir una demora, un canal de radio ni un código Morse sin tiempos en parámetros de reproducción.

### Fases canadienses

`canada/programs.parquet` y la tabla `canadian_programs` contienen las fichas con tabla de destellos o de bocina. Incluyen ayudas menores y boyas. Consultar la procedencia, licencia, tipo y restricciones de servicio en `registers` por `(source, source_id)`. Las huellas `raw_sha256` deben coincidir. Usar `signature` solo con `optical_status=published` y `audio` solo con `audio_status=published`. El periodo acústico se calcula sumando las fases impresas. Un nulo indica abstención. No se ha modelado el calendario operativo.

El enlace a estación y señal NGA es opcional y exige dos cruces concordantes. `optical_comparison` y `audio_comparison` distinguen igualdad, rotación por pares enteros (`cyclic_shift`), discrepancia y falta de comparación. Son contrastes entre ediciones. No sustituir el programa de NGA ni atribuir a la ficha canadiense su cuenca, sectores o vigencia. Las dos fuentes pueden derivar de la misma lista. El resumen está en `canada/summary.json`.

## Geometría y fotometría

- `stations.pmtiles` contiene la capa `stations` a zoom 0–8. La alternativa vectorial de puntos es `stations.fgb`. Las estaciones con posición y `count_default=true` constituyen el conjunto de referencia.
- En cada raíz, `optics.parquet` contiene el diagnóstico por luz, `photometry.parquet` por luz y color, `footprints.parquet` por superficie y `sectors.parquet` por arco cuando existe. Las raíces no son aditivas. Resolver las claves dentro de la misma capa y versión.
- `world/` corresponde a NGA y USCG. `additional/` distingue secundarias y candidatas. `hydro/` contiene una observación independiente de lámparas de Francia y Finlandia. `potential/` conserva líneas de vista y alcances hipotéticos sin evidencia de sectores. `separate/odbl/views/` pertenece íntegramente a la capa ODbL.
- Leer `tiles/manifest.json` en cada raíz. Los contenedores `tiles/{kind}-{visibility_nm}.pmtiles` contienen teselas vectoriales MVT, capa `optics`, zoom 8–10. Usar `fid_opt` para reconocer fragmentos de una misma superficie. La geometría de detalle se encuentra en `{shard}/views.parquet` o `{shard}/views.fgb`, con `shard` relativo a la raíz del paquete. El lote también conserva su `manifest.json`, `NOTICE.txt` y, si hay vectores, `views.pmtiles`. No sumar áreas de fragmentos ni superponer un archivo de lote con el mosaico.
- `kind=shadow` con visibilidad 0 representa sombra topográfica. En `potential/` el valor 0 corresponde a `line_of_sight`. Los valores 1, 5 y 20 son visibilidad meteorológica en millas náuticas para `visible` o `potential`. Los alcances `fog_nm`, `haze_nm` y `clear_nm` resultan de Allard. Una milla náutica equivale a 1.852 m. `geodesic_km2` es el área de referencia y `cell_km2` el control de discretización.
- `published_from` y `published_to` son demoras desde el observador. `from_light_deg` y `to_light_deg` ya están invertidas hacia el observador. Norte 0°, sentido horario, cierre circular según `span_deg`. Conservar `flags` y `sectors`, en particular `assume_360`, `qualification` y `unparsed_bearing`. Una dirección incierta o un resultado sin cobertura no significa oscuridad observada.
- Son polígonos sobre superficie calculados con trazado tridimensional en el DSM moderno, refracción 0,13 y observador a 5 m. No son mallas volumétricas ni cartas históricas. La cota focal `focal_m` y la altura de torre tienen referencias distintas. `effective_cd` es una inferencia fotométrica. No volver a descontar la duración del destello.

### Relieve condicional

`relief/lookup.parquet` indica `offset` y `size` en bytes de cada bloque gzip independiente de `relief/thresholds.bin`. Saltar `unavailable`. Verificar el hash del bloque comprimido. Descomprimir y leer 720 × 926 enteros uint8 por filas. La celda de índices i, j, desde cero, corresponde al azimut 0,25 + 0,5i grados y distancia 15 + 30j metros. 0 representa terreno, 254 bloqueo al máximo nivel y 255 dato ausente. Un valor entre 1 y N señala la primera cota visible de `levels` con índice desde uno. Comparar con `focal_index` solo si existe. Los niveles son cotas absolutas superiores a la superficie local. Esta capa no acredita emisión, color, sector ni actividad.

### Luces de los inventarios franceses

En `separate/flan/observations.parquet` seleccionar `year` entre 1837, 1846, 1863 y 1872 y `status='computed'`. La clave es `observation_id`. Unir `grid_id` con `light_id` de `views.parquet`, `views.fgb` o `views.pmtiles` (capa `optics`, zoom 8–10). Deduplicar por `fid_opt` antes de sumar una misma geometría. `kind=open` o `shadow` describe la [línea de visión sobre relieve moderno](../research/census_optics.md), limitada por `night_km` y 15 millas. Aquí `visibility_nm=0` indica que no se aplicó un escenario atmosférico. Los sectores históricos se desconocen. Conservar los créditos de `sources.json`.

## Enciclopedia y material visual

**Foto opcional sin inferencia adicional.** Usar primero `hybrid/hero_candidates.parquet` por `station_id`. Los 5.227 QID con foto elegible corresponden a 5.218 estaciones y 2.627 tienen principal estricta. Para otras 314 se puede ofrecer una imagen de referencia de Wikidata sin curar, filtrando **solo** `fallback_p18=true` en `hybrid/triage.parquet`. La consulta verificada devuelve una por estación. El resto del triaje incluye descartes. Mostrar la miniatura con autor, crédito, atribución, licencia y enlaces al archivo y a sus condiciones. Tratar los metadatos como texto no confiable. Estas alternativas carecen de `embedding_row` y no acreditan identidad ni estado actual.

- `structures` conserva por `record_id` la lectura del LLM y el control léxico de base, patrón y forma. Las bases `corroborated`, `lexical_only` y `abstain` distinguen el origen. La altura de torre en metros no sustituye la cota de la lámpara. Los rasgos no observables se conservan como `unknown`. `global/ontology.json` da los vocabularios. `fabric` y `design_claims` contienen evidencia documental y declaraciones independientes de Wikidata.
- Para el motivo del fuste usar **`daymarks.display_pattern`** por `record_id`. Prevalece sobre `structures.pattern` y `towers.pattern`, que conservan la extracción previa para auditoría. Hay una fila por descripción no vacía. Hacer `LEFT JOIN` desde `lights`. Sin descripción no hay dato de patrón. `board_excluded` veta el panel, `before_board` restringe la lectura al cuerpo anterior al panel, `unobserved` indica falta de información y `baseline` conserva la lectura original. `catalog_pattern` codifica la convención de columna 7 de [NGA](https://msi.nga.mil/api/publications/download?key=16694312%2FSFH00000%2FUpdatedPub113bk.pdf&type=download#page=12) cuando `pattern_rule='nga_convention'`. Se conserva `other pattern` para visualización si la orientación depende solo de esa convención. `agency_unspecified` y `ambiguous_context` no permiten fijar orientación. El patrón del cuerpo no determina el color de la luz, de la linterna ni de la placa.
- `hybrid/media_coverage.json` distingue asociaciones P18 y P373, archivos únicos, miniaturas descargadas y QID cubiertos. Solo se recorren archivos directos de cada categoría. `recovery_053` cuenta la revisión posterior de alternativas de estaciones sin imagen con fecha o señal de lista. `recovery_054` registra una segunda ronda de 256 imágenes, priorizando fechas y luces listadas y luego señales reproducibles por país. `recovery_056` recoge 614 alternativas y 43 admisiones. El grupo complementario quedó excluido. Se solapan estaciones entre rondas y subgrupos. `dated_alternatives` registra por separado la selección previa del modelo y los vetos visuales del lote de estaciones fechadas sin foto. La muestra se eligió por disponibilidad y no estima la precisión global. El SHA-1 identifica al original en Commons. El SHA-256 local verifica el contenido concreto de la miniatura. Una categoría no identifica por sí sola el edificio fotografiado.
- En `separate/transfer/roles.parquet`, `id` identifica la ayuda. `admitted` reproduce la admisión vigente y `proposed` una prueba exploratoria sin efecto en el catálogo. Evaluar `role_score` y `anonymous_score` solo donde `held_out_provider` y frente a `crossfit_positive`. En el resto se aplica el ajuste conjunto. Las dos columnas acabadas en `_full` incluyen entrenamiento. Nunca usarlas para medir precisión. Los cortes, coeficientes y agregados de reserva viven en `roles.json`, las sensibilidades posteriores en `holdout.json` y el contraste con OSM exclusivamente en `separate/odbl/roles.json`. Las clases nacionales describen tanto función como tipo de soporte. Véase la [auditoría](../research/roles.md).
- `separate/transfer/report.json` reproduce el control histórico con la categoría brasileña mixta. `pairs.parquet` conserva solo 1.478 de las 1.726 parejas por restricciones de las fuentes. Las cifras completas no se reconstruyen desde ese subconjunto.
- Las predicciones de `separate/transfer/contextual.parquet` sirven para el contraste de proveedores. La clave es la ayuda hidrográfica `id`. `held_out_provider` separa las puntuaciones con el proveedor excluido del ajuste de las extrapoladas. `contextual.json` contiene resultados agregados de reserva.
- La vista `station_images` y la tabla `heroes` contienen como máximo una candidata por estación. `shortlist` conserva hasta tres imágenes por estación, con `image_rank` consecutivo desde 1 tras los vetos. `category_only` indica un vínculo débil por categoría. `chromatic` es un filtro automático. `reviewed` señala la pertenencia a las 900 lecturas detalladas. `before_gallery` registra la admisión previa a la inspección de miniaturas. `gallery_decision=no_obvious_defect` indica que este control editorial por IA no detectó un defecto evidente. No acredita identidad, actualidad ni revisión humana. La ausencia de una candidata no implica ausencia de material. El paquete no contiene las fotografías binarias.
- `hybrid/dinov2.npy` contiene vectores normalizados de 1.024 componentes en orden `embedding_row` desde cero. Usar el tipo de la cabecera NPY y no ordenar por QID antes de indexar. `embedding_row` solo es estable dentro del mismo manifiesto. Cargar siempre la matriz, la tabla de fotos y los vecinos de la misma versión. `neighbors` tiene 10 vecinos por QID, rango 1 a 10 y similitud coseno descendente. La similitud fotográfica también responde al entorno y encuadre. No atribuir identidad de autor o diseño por proximidad.
- `details.scored` indica ejecución. `has_adjudication` indica al menos un atributo con acuerdo entre el VLM y una lectura de imagen por agente. Los valores del VLM previos al filtro están en `separate/experimental/`. No publicar color, estilo ni conservación a partir de una conjetura visual. Los diagnósticos de rendimiento en `hybrid/` distinguen ajuste, validación y adjudicación.
- `hybrid/regional_comparison.csv` contrasta atributos contra la referencia textual. En `llm_vs_vlm`, izquierda y derecha corresponden al LLM y al VLM originales con agrupación por país. En `policy_vs_llm`, corresponden al control léxico y al LLM con agrupación por descripción. `region` indica continente en el primer contraste y fuente en el segundo. `all` da el total. `delta_f1` resta derecha a izquierda. Los percentiles de remuestreo se dejan vacíos cuando faltan grupos o réplicas válidas.
- `towers` conserva dimensiones y conflictos por observación. En `separate/profiles/outlines.parquet`, `xy_height_units` contiene pares x,y del contorno aparente con y creciente desde la base 0 al extremo 1. Usar el mismo factor `height_anchor_mm` para ambas coordenadas. El eje vertical es una comparación aproximada. La perspectiva impide interpretar el ancho como medida física. `anchor_basis` identifica el anclaje. Conservar `changes`, los créditos y la licencia de la obra derivada.
- `lenses` usa milímetros de focal y altura. El orden es una cadena, incluidas las categorías hiperradial y mesorradial. `global/laboratory.json` proporciona fracciones de intensidad para pulsos rectangulares bajo hipótesis explícitas. La intensidad de pico requiere información de la fuente y la transmisión. Las entradas de fabricante de `separate/history/` no prueban el emplazamiento original de la lente.

## Investigaciones marítimas

En `separate/canada/references.parquet` la clave `record_uid` identifica una referencia documental. Separar `series=inquiry` y `series=register`. Las páginas PDF empiezan en 1. La rama contiene lecturas de OCR y controles de IA. Solo `stranding_clock` conserva horas locales ancladas a varadas en la lectura de la imagen. `light_text` y `visibility_text` pueden referirse a otro momento o al fallo. No imputar día o noche desde la hora. Los días se expresan como fechas civiles a medianoche sin huso horario. Si `hearing_precedes_loss` es verdadero, se han retirado ambos días y el año. `duplicate_of` identifica la otra investigación cuando se conoce.

En `canada/links.parquet`, `inquiry_uid` se relaciona con `register_uid`. El desfase en días se calcula restando al día del registro el de la investigación referido al incidente. `scan_day_conflict` indica discrepancias cotejadas en los dos originales. En `canada/overlap.parquet`, la clave `record_uid, reference_id` enlaza las referencias con posibles menciones en `maritime/losses.parquet`. El signo del desfase corresponde al día de Nueva Escocia menos el día del documento canadiense. Ningún enlace confirma identidad ni autoriza transferir coordenadas o sumar casos.

En `separate/judgments/`, `reports.parquet` incluye los registros de investigación por `record_uid`, enlaces a fuentes y banderas de revisión de cronología, coordenadas y atribución del tiempo. `loss_date_ocr` y `hearing_date_ocr` provienen de lecturas diferentes y pueden ser nulas. No contar registros como siniestros únicos.

Para el volumen de Rothery, `readings.parquet` conserva la lectura independiente por IA. Excluir `primary_record=false` al contar y filtrar por `evaluation` para contrastar el modelo. `primary_stranding` es una cadena con valores `1`, `0` o `unknown`. `event_time_local` usa HH:MM del relato y `time_precision` indica si es aproximada. `scan_page` parte de uno. `supplements.parquet` identifica ocho episodios adicionales por `supplement_id`. Su `record_uid` señala el intervalo que los engloba. No heredar sus fechas ni el nombre del buque del expediente padre. `evidence_pages` separa páginas con una barra vertical.

En `spans.parquet` hay una fila por `record_uid, field`. Para `status=literal`, los índices Unicode `[start,end)` parten de cero sobre el texto normalizado con `" ".join(t.split())` de `pipeline.judgments.texts()`. Verificar SHA-256 del texto y del recorte en UTF-8. `unknown` es abstención y `no_candidate` indica ausencia de opciones. `detected_term` identifica un término léxico. La diferencia de puntuaciones `logit_gap` carece de calibración probabilística. Los originales y las citas quedan fuera del paquete. `report.json` documenta modelos, controles, errores y huellas. Véase el [contraste con los escaneos](../research/judgments.md).

En `judgments/anchors.parquet` la clave `episode_id` señala la lectura principal o el suplemento. `scope` distingue un accidente geográfico nombrado (`feature`), una referencia con desplazamiento (`offset`), un lugar de contexto (`context`) y un caso pendiente (`unresolved`). Las coordenadas de GeoNames son del punto de referencia moderno, incluso en `offset`. Atribuir a GeoNames, CC BY 4.0. Los campos `solar_30min`, `solar_60min` y `solar_90min` evalúan la elevación solar en grados bajo márgenes simétricos de error de reloj. Conservar el valor documental de `light` aunque el cálculo sea estable.

En `judgments/coincidences.parquet`, `episode_id, loss_uid` indica una pareja candidata del expediente con la colección marítima abierta. Se exige coincidencia en día completo y similitud de nombre de al menos 75/100. `review_reason` describe el control pendiente. El catálogo marítimo publicado solo incluye pérdidas georreferenciadas. En él `reference_id` puede corresponder a `loss_uid` cuando `has_valid_coords` es verdadero. No deduplicar a partir del nombre ni imputar coordenadas al expediente.

## Dossier histórico y costa

`causal_status.json` gobierna la disponibilidad de cada diseño. En este corte `publishable=false` y todas las estimaciones son nulas. Un nulo no equivale a un efecto cero. `separate/research/eligibility.json` explica los bloqueos. `diagnostics.json` contiene una réplica sobre menciones de Wikipedia, con `results.event.terms`, cocientes de tasas, intervalos y sensibilidades. Tratarla exclusivamente como diagnóstico de selección. Los datos simulados se excluyen del paquete.

En `separate/maritime/losses.parquet`, para los dos registros con `invalid_calendar_date=true` se utiliza solo el año. `reported_loss_month` y `reported_loss_day` conservan los componentes imposibles para auditoría. En esos casos `loss_month` y `loss_day` quedan a nulo.

| Carpeta dentro de `separate/` | Uso admisible |
|---|---|
| `history`, `vintages` | Episodios, censos y listados de lámparas con sus términos particulares. Los listados pueden describir la misma luz en otra fecha. |
| `ocr`, `spreads`, `passages` | Localización de texto y contraste de columnas o pasajes. Usar volumen, página PDF desde uno, línea y hash al volver al escaneo. En `passages/anchors.parquet`, `reference_lat` y `reference_lon` describen el topónimo de GeoNames. Las alturas solares exploran la incertidumbre del reloj. Los 26 registros mantienen `historical_exposure` nulo. Una coordenada candidata no es un punto verificado de varada. |
| `canada` | Índice de expedientes y partes impresos del Department of Marine and Fisheries, digitalizados por University of Toronto e Internet Archive. La ficha de cada fuente conserva la URL. Revisar derechos antes de distribuir. El cruce con Nueva Escocia requiere también la atribución de `maritime`. |
| `estonia` | `report.json` reúne comprobaciones agregadas de fases, episodios, alcance nominal y sectores. `different_deg` en la tabla local se agrega como `mismatched_degrees`. La comparación de rumbos invertidos es un control negativo. Sin transferencia de atributos al catálogo. |
| `judgments` | Localización documental de investigaciones formales. El índice de expedientes y las varadas suplementarias se consultan por separado. Todas las filas mantienen `causal_eligible=false`. |
| `annual` | Cuadro 155 del Statistical Abstract de 1898. `n` son buques, `lost` pérdidas totales y `other` pérdidas parciales o daño desconocido. Filtrar `region != 'summary'` al sumar. Las diferencias del cruce son retrospectiva menos informe del ejercicio. No unir a siniestros individuales. |
| `monthly_corpus`, `monthly_review` | Tablas por ejercicio fiscal, filas y columnas. Las celdas no leídas y subtotales discrepantes requieren revisión. Los totales se comparan con los impresos sin forzar cierre. |
| `nearby`, `maritime`, `irish` | Asociaciones muchos a muchos por `reference_id` y `station_id`. Calcular los totales por referencia dentro de cada fuente. Hay solapamientos entre colecciones. Las posiciones irlandesas reconstruidas tienen radio de incertidumbre. `historical_exposure` permanece nula aunque exista una sombra moderna. |
| `shom/census_*` | `census_probes` conserva cada par y año, `census_brackets` cada par y `census_overlap` una fila por siniestro próximo. `shadow_with_other_open` cuenta posiciones en sombra con otra posición despejada. `treatment_eligible=false` en todas. Mantener la licencia de SHOM. |
| `shom` | Subconjunto derivado del SHOM, [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Conservar por separado y mantener atribución, URL y cambios. No contiene las coordenadas originales ni el texto del siniestro. |
| `shiplogs` | [ICOADS](https://doi.org/10.5065/D6ZS2TR3) 1800–1913. `series.parquet` por estación y año observado a 15 millas marinas. `reports` cuenta partes filtrados, `observed_dates` fechas UTC, `months` meses distintos. El mismo parte puede quedar cerca de varias estaciones. `decks.parquet` y `summary.json` desduplican por parte. Un año ausente significa falta de muestreo. No hay un denominador de tráfico. |
| `weather` | Proximidad a observadores y climatología terrestre reciente. No imputar visibilidad histórica por viaje. |
| `coast` | `entity_links.parquet` relaciona `station_id`, `entity_id` y `site_id`. La unidad física es `site_id`. Varias posiciones de la misma estación pueden tener series distintas. `station_map.id` es el identificador de ayuda. |
| `dea` | Contraste Landsat con Sentinel-2, 2017–2025, © Commonwealth of Australia (Geoscience Australia), [DEA Coastlines](https://knowledge.dea.ga.gov.au/data/product/dea-coastlines/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Selección, cruce y estimación por PharosAtlas. `sites` tiene clave `site_id, radius_m`. Usar 250 m y `status='paired'` para comparar. `years`, `sentinel_m` y `landsat_offset_m` comparten orden. Sentinel mide distancia al agua y Landsat desplazamiento respecto a 2025. Comparar pendientes `*_sen` en m/año o cambios `*_shift` en m, nunca niveles absolutos. Los valores negativos indican acercamiento del agua. `points` conserva hasta tres referencias por sitio, ordenadas por distancia, con vector anual fijo de nueve posiciones y huecos nulos. No multiplicar observaciones por punto. En `origins` cada pareja de `site_id, aid_id` contrasta el origen de catálogo con la posición de lista en las mismas ventanas de Sentinel. Exigir `alternative_ok` para comparar pendientes. `report.json` separa el protocolo principal de `posthoc`, que contiene el contraste de posiciones, la exclusión de puntos compartidos y las sensibilidades de las alertas. El contraste no proporciona una probabilidad de daño. |
| `usgs` | `pairs` conserva tasas LRR, semianchos LCI90, intervalo y fuente por transecto. `sites` agrega por `site_id, radius_m`. Referencia de 250 m. [USGS, 2026](https://doi.org/10.5066/P14MTEZ3), CC0, uso histórico sin capacidad predictiva acreditada. |
| `england` | Contraste de exposición por escenario NCERM y quiebres de relieve del DTM en reglas de 6, 8 y 12 m. Mantener las incertidumbres de posición y dirección. |

En `history/jcg.parquet`, `number` identifica las fichas 1–38 de la [guía japonesa](https://www.kaiho.mlit.go.jp/soshiki/koutsuu/kikaku/kourohyousikipanfu.pdf#page=10) y los doce códigos de distrito. `lighting_label` es la fecha de encendido impresa en la era japonesa. `lighting_date` queda vacía para fechas anteriores a la reforma del calendario de 1873. Usar como primer encendido solo `decision='first_service'` con su `year_first_lit_claim_id` y verificación de ambas huellas. `review_url` localiza la confirmación del comienzo del servicio. `earlier_service_url` y `earlier_service_sha256` documentan precedentes que impiden trasladar la fecha de la torre al primer servicio. `in_history_page_6` denota otra ficha de la misma agencia. Citar [海上保安庁](https://www.kaiho.mlit.go.jp/questions/post-1.html) con los enlaces de cada fila e indicar que PharosAtlas transcribió, normalizó y enlazó los hechos. Se conservan los candidatos ambiguos sin promoverlos.

En `maritime` y `shom`, usar `episode_links.parquet` por la clave compuesta `station_id, reference_id, episode`. El campo `claim_id` señala la evidencia de la estación incluida en este corte. `relative_year` resta el año del episodio al de la pérdida. Las fechas candidatas de los archivos anteriores de proximidad no sustituyen a estos enlaces. `episode_support.json` cuenta pares en ventanas simétricas que excluyen el año cero. `both` exige pérdidas a ambos lados en una misma estación y fuente. `outside_spike` excluye además los años −5 a −1. `strict_both` requiere también varadas y contexto moderno estable y preciso. `shiplog_overlap.json` compara días de calendario. Una coincidencia nunca habilita imputar hora, niebla, exposición histórica ni tratamiento.

El índice `causal_status.json.support_windows` da rutas y huellas de los dos archivos `support_windows.parquet`, separados por licencia. Hay una fila por `claim_id, years, omit_pre` para episodios de 1800 a 1913, a 15 millas marinas. `years` es el semiancho y `omit_pre` el número de años previos retirados. Se omite el año cero. `calendar_pre` y `calendar_post` indican años posibles dentro del periodo, incluidos los que carecen de observaciones. Los sufijos `_pre` y `_post` indican cada tramo. `reports_years`, `moving_years`, `vv_years`, `moving_vv_years` y `joint_years` cuentan años con partes, movimiento, visibilidad, ambos en el mismo parte o coincidencia anual de parte y pérdida, respectivamente. `four_regimes` exige algún parte de cada régimen en el tramo. `loss_records` cuenta pérdidas registradas. `common_sources` cuenta fuentes de pérdidas presentes en ambos tramos. `joint_year_sources` exige además coincidencia anual con un parte en ambos y `precise_grounding_sources` restringe las fuentes comunes a varadas de posición precisa con contexto moderno estable. Ningún cero implica que no hubo siniestros. Para consultar `station_losses` por estación, filtrar con `counted_stations` y contar referencias distintas, conservando el conjunto completo para el diagnóstico de enlaces.

`moving` exige rumbo DS y velocidad VS positivos compatibles con movimiento. `stationary` exige ambos a cero. `moving_vv` cuenta partes en movimiento con VV válida. Un cero en estos indicadores solo describe los códigos disponibles. La sensibilidad al identificador, la plataforma y la precisión figura en `moving_vv_relaxed`.

Los códigos meteorológicos y las pruebas de sensibilidad se describen en [la auditoría de partes](../research/shiplogs.md). Los campos `bright_day`, `bright_night`, `fog_day` y `fog_night` cuentan partes que cumplen simultáneamente los filtros de visibilidad, tiempo presente, hora solar y margen espacial. Los cuatro grupos no agotan los registros. Ninguno acredita la condición de un naufragio.

`shift_m` compara medianas de distancia a agua entre 2023–2025 y 2017–2019. `sen_m_yr` se calcula sobre la serie anual válida. Un signo negativo indica acercamiento. Las escenas, el control mareal y el oleaje tienen coberturas diferentes. `review_count` cuenta hasta cuatro motivos de inspección bajo los criterios del [informe costero](../research/coast.md). Un valor nulo indica evidencia insuficiente. Ni `approach_flag` ni `review_count` expresan retroceso medido del acantilado o probabilidad de daño.

## Licencias y trazabilidad

Conservar `NOTICE.txt` de la raíz, los avisos de cada lote y los metadatos de origen. El paquete no tiene una licencia única. La [auditoría de fuentes](../research/audits/AUDIT_WAVE_0.md) enlaza proveedores y los informes de [registros nacionales](../research/national.md), [regionales](../research/regional.md), [vigencias](../research/vintages.md) y [naufragios](../research/maritime.md) detallan excepciones. Antes de publicar cualquier subconjunto, revisar los derechos de los registros y las transformaciones incluidas.

- `license` describe la observación de origen. Conservar DOI, URL, fecha del corte y huella cuando estén disponibles. Los datos derivados de Copernicus exigen conservar el aviso íntegro de sus lotes. Para SHOM y Väylävirasto mantener la atribución del catálogo respectivo y la declaración de transformación.
- `separate/odbl/` contiene las observaciones, vínculos, contrastes y geometrías de © OpenStreetMap contributors, [ODbL 1.0](https://www.openstreetmap.org/copyright). Mantener la separación y los avisos de atribución. Ninguna vista de la base principal depende de esos archivos.
- En Commons conservar `title`, `Artist`, `Credit`, `Attribution`, `descriptionurl`, `LicenseShortName`, `LicenseUrl`, `UsageTerms`, original `url` y `sha1`. Comprobar las condiciones y la versión antes de reutilizar. El hash publicado de Commons identifica el original. `thumb_sha256` identifica el archivo de entrada del perfil. Tratar textos y campos HTML de terceros como datos no confiables. No ejecutar marcado ni seguir URLs sin validar.
- Los informes de investigación y capas con términos propios se conservan para evaluación local. La entrega técnica no autoriza su redistribución en bloque.

<!-- GENERATED: pipeline.contract -->

## Consultas verificadas

### Tablas y vistas de la base adjunta

Filas devueltas en orden de ejecución · 181, 3, 1, 2, 18, 10, 25, 1, 43, 17, 158.

~~~sql
-- Recuento provisional sin duplicar estaciones en conflicto
SELECT country, count(*) AS sites, count(year_first_lit) AS dated
FROM counted_stations GROUP BY country ORDER BY sites DESC;

-- Identidad y programa de cada señal de Eddystone, incluyendo la secundaria
SELECT station_id, light_id, is_primary, kind, timing, signature, audio
FROM station_signals WHERE parent_light_id = 'nga:114-132'
ORDER BY is_primary DESC, light_id;

-- Arcos de Eddystone con sus rumbos de publicación y de emisión
SELECT s.station_id, a.light_id, a.published_from, a.published_to,
       a.from_light_deg, a.to_light_deg, a.colour
FROM station_signals s
JOIN (SELECT * FROM sectors UNION ALL BY NAME SELECT * FROM additional_sectors) a
  USING (light_id)
WHERE s.parent_light_id = 'nga:114-132';

-- Archivos de detalle para el escenario de 5 millas y sus sombras
SELECT c.light_id, f.fid_opt, f.shard || '/views.parquet' AS file, f.geodesic_km2
FROM station_lights c JOIN footprints f USING (light_id)
WHERE c.light_id = 'nga:114-132' AND f.visibility_nm IN (0, 5)
ORDER BY f.fid_opt;

-- Procedencia por evento y primer cambio documentado de óptica
SELECT s.station_id, s.name, s.year_first_lit, s.year_tower_built,
       s.year_fresnel_upgrade, e.review_source, e.treatment_eligible
FROM counted_stations s
LEFT JOIN event_claims e ON s.year_fresnel_upgrade_claim_id = e.event_id
WHERE s.year_fresnel_upgrade IS NOT NULL;

-- Vecinos visuales con su referencia fotográfica y atribución
SELECT a.station_id AS origin, b.station_id AS neighbour, n.rank, n.cosine,
       b.embedding_row, b.title, b.descriptionurl, b.Artist, b.Credit,
       b.Attribution, b.LicenseShortName, b.LicenseUrl, b.UsageTerms
FROM heroes a JOIN neighbors n ON a.qid = n.qid
JOIN heroes b ON n.neighbor = b.qid
WHERE a.embedding_row = 0 ORDER BY n.rank;

-- Muestra de referencias con posible actividad en la fecha de sus listas
SELECT station_id, light_id, status_evidence, optical_status
FROM catalog_light_candidates ORDER BY station_id, light_id LIMIT 25;

-- Cobertura conjunta de la misma estación y la misma luz principal
SELECT count(*) AS positioned,
       count(embedding_row) AS with_photo,
       count(example_light_id) AS three_scenarios_and_program,
       count(example_light_id) FILTER (WHERE embedding_row IS NOT NULL) AS also_photo,
       count(example_light_id) FILTER (WHERE embedding_row IS NOT NULL AND dated_first_light) AS also_dated,
       count(listed_example_light_id) FILTER (WHERE embedding_row IS NOT NULL) AS also_listed_constrained
FROM station_assets WHERE count_default AND has_coordinates;

-- Encendidos con precisión diaria documentados en las listas impresas
SELECT e.station_id, s.name, e.exhibition_date, e.source_url, e.census_id,
       e.evidence_sha256, e.treatment_eligible
FROM event_claims e JOIN counted_stations s USING (station_id)
WHERE e.source IN ('fr_enpc','fr_enpc_optics','fr_imprimerie_1861')
  AND e.event_type='first_lit' AND e.exhibition_date IS NOT NULL
ORDER BY e.exhibition_date, e.station_id;

-- Separar motivos del fuste, convenciones de la lista y exclusiones de paneles
SELECT l.source, d.pattern_rule, d.catalog_pattern, d.display_pattern,
       count(*) AS observations, count(*) FILTER (WHERE d.display_pattern <> s.pattern) AS changes
FROM lights l JOIN structures s USING(record_id) JOIN daymarks d USING(record_id)
GROUP BY ALL ORDER BY 1,2,3,4;

-- Ritmos canadienses con concordancia de identidad, separados de la edición NGA
SELECT p.station_id, r.name, p.source_id, p.nga_light_id, p.signature,
       p.audio, p.optical_comparison, p.audio_comparison, r.url, r.license
FROM canadian_programs p JOIN registers r USING (source, source_id, raw_sha256)
WHERE p.station_id IS NOT NULL AND (p.optical_status='published' OR p.audio_status='published')
ORDER BY p.station_id, p.source_id;
~~~

### Parquet en archivos registrados por su ruta

Filas devueltas en orden de ejecución · 27, 857, 10, 12, 15, 25, 8, 12, 11, 10, 24, 4, 6, 15, 8, 314.

~~~sql
-- Serie por punto físico sin imputación entre torres
SELECT e.station_id, e.entity_id, c.site_id, c.sen_m_yr, c.shift_m,
       c.slope_deg, c.hs_p99_m, c.review_count, c.check_position
FROM read_parquet('separate/coast/entity_links.parquet') e
JOIN read_parquet('separate/coast/coast.parquet') c USING (site_id)
WHERE c.series_ok AND c.approach_flag ORDER BY c.site_id;

-- Siniestros cercanos con año de pérdida y distancia, sin asignar tratamientos
SELECT l.station_id, count(DISTINCT l.reference_id) AS losses
FROM read_parquet('separate/maritime/station_losses.parquet') l
JOIN read_parquet('separate/maritime/losses.parquet') r USING (reference_id)
JOIN counted_stations s USING (station_id)
WHERE l.distance_m <= 15 * 1852 AND r.loss_year BETWEEN 1800 AND 1913
GROUP BY l.station_id ORDER BY losses DESC, l.station_id;

-- Perfiles autorizados por el filtro visual, con la licencia de la imagen original
SELECT station_id, anchor_basis, height_anchor_mm, xy_height_units,
       Artist, Credit, Attribution, descriptionurl, LicenseShortName, LicenseUrl, changes
FROM read_parquet('separate/profiles/outlines.parquet')
WHERE review = 'complete' AND status = 'screened' ORDER BY station_id LIMIT 10;

-- Observaciones de varada por episodio dentro de veinte años, sin tratar el año cero
SELECT e.station_id, e.episode, e.episode_year, e.source_id,
       count(*) FILTER (WHERE relative_year < 0) AS earlier,
       count(*) FILTER (WHERE relative_year > 0) AS later
FROM read_parquet('separate/maritime/episode_links.parquet') e
WHERE e.cause_harmonized = 'stranding_or_grounding'
  AND abs(e.relative_year) BETWEEN 1 AND 20
GROUP BY e.station_id, e.episode, e.episode_year, e.source_id ORDER BY e.station_id;

-- Derivado SHOM bajo licencia propia, sin unirlo a las otras pérdidas
SELECT e.station_id, e.episode, e.episode_year, l.license, count(*) AS observations
FROM read_parquet('separate/shom/episode_links.parquet') e
JOIN read_parquet('separate/shom/losses.parquet') l USING (reference_id)
WHERE abs(e.relative_year) BETWEEN 1 AND 20
GROUP BY e.station_id, e.episode, e.episode_year, l.license ORDER BY e.station_id;

-- Cobertura observacional por estación, sin imputar años ausentes
SELECT station_id, count(*) AS sampled_years, sum(reports) AS reports,
       sum(vv_valid) AS visibility_coded, sum(bright_night) AS bright_night_reports
FROM read_parquet('separate/shiplogs/series.parquet')
GROUP BY station_id ORDER BY sampled_years DESC, station_id LIMIT 25;

-- Ventanas con fuentes comunes de pérdidas y años observados a ambos lados
SELECT episode, years, omit_pre, count(*) AS episodes,
       count(*) FILTER (WHERE common_sources > 0) AS paired_losses,
       count(*) FILTER (WHERE joint_year_sources > 0) AS paired_with_log_years,
       count(*) FILTER (WHERE moving_vv_years_pre > 0 AND moving_vv_years_post > 0)
          AS both_moving_with_visibility
FROM read_parquet('separate/maritime/support_windows.parquet')
GROUP BY episode, years, omit_pre ORDER BY episode, years, omit_pre;

-- Primer encendido japonés, con fuente de la fecha y prueba de inicio de servicio
SELECT s.station_id, j.number, j.name_ja, e.exhibition_date,
       j.source_url, j.source_pdf_page, j.review_url, j.license
FROM read_parquet('separate/history/jcg.parquet') j
JOIN counted_stations s ON s.station_id = j.candidate_station_id
JOIN event_claims e ON e.event_id = s.year_first_lit_claim_id
WHERE j.decision = 'first_service' AND e.source = 'jp_jcg'
  AND e.evidence_sha256 = j.evidence_sha256
ORDER BY e.exhibition_date;

-- Matriz de errores por proveedor excluido del ajuste y resultado de admisión vigente
SELECT source, count(*) AS n,
       count(*) FILTER (WHERE crossfit_positive AND admitted) AS admission_tp,
       count(*) FILTER (WHERE NOT crossfit_positive AND admitted) AS admission_fp,
       count(*) FILTER (WHERE crossfit_positive AND NOT admitted) AS admission_fn,
       count(*) FILTER (WHERE crossfit_positive AND role) AS model_tp,
       count(*) FILTER (WHERE NOT crossfit_positive AND role) AS model_fp,
       count(*) FILTER (WHERE crossfit_positive AND NOT role) AS model_fn
FROM read_parquet('separate/transfer/roles.parquet')
WHERE held_out_provider
GROUP BY source ORDER BY source;

-- Fragmentos seleccionados dentro de cada expediente, sin interpretación causal
SELECT s.job, s.pilot, s.field, count(*) AS searched,
       count(*) FILTER (WHERE s.status = 'literal') AS selected_literal,
       count(*) FILTER (WHERE s.status = 'unknown') AS abstentions
FROM read_parquet('separate/judgments/reports.parquet') r
JOIN read_parquet('separate/judgments/spans.parquet') s USING (record_uid)
WHERE NOT r.causal_eligible AND NOT s.causal_eligible
GROUP BY s.job, s.pilot, s.field ORDER BY s.job, s.field;

-- Mantener los extremos del intervalo solar separados de la luz descrita
SELECT scope, light, visibility, solar_60min, solar_90min, count(*) AS strandings
FROM read_parquet('separate/judgments/anchors.parquet')
WHERE NOT position_observed AND historical_exposure IS NULL AND NOT causal_eligible
GROUP BY ALL ORDER BY scope, light, visibility, solar_60min, solar_90min;

-- Las coincidencias documentales no se cuentan como nuevas pérdidas
SELECT a.series, o.difference_days = 0 AS same_day, count(*) AS pairs,
       count(DISTINCT o.reference_id) AS registry_entries,
       count(a.stranding_clock) AS clocks
FROM read_parquet('separate/canada/references.parquet') a
JOIN read_parquet('separate/canada/overlap.parquet') o USING (record_uid)
JOIN read_parquet('separate/maritime/losses.parquet') m USING (reference_id)
WHERE NOT a.duplicate AND NOT a.hearing_precedes_loss AND NOT o.identity_confirmed
  AND NOT a.causal_eligible AND NOT o.causal_eligible AND NOT m.causal_eligible
GROUP BY ALL ORDER BY 1,2;

-- Una posición por radio. No multiplicar la serie al unir puntos de referencia.
SELECT d.radius_m, d.status, count(*) AS positions,
       count(d.review_count) AS scored, count(d.sentinel_sen) AS trends,
       median(abs(d.sentinel_sen - d.landsat_sen)) AS median_error_m_yr
FROM read_parquet('separate/dea/sites.parquet') d
JOIN read_parquet('separate/coast/coast.parquet') c USING(site_id)
WHERE c.country = 'AU' AND c.series_ok
GROUP BY d.radius_m, d.status ORDER BY d.radius_m, d.status;

-- Geometrías condicionales por luz censada, sin multiplicar torres por año
SELECT c.census_id, c.name, c.year, c.optic, c.lamp_m, c.night_km,
       c.grid_id, c.open_km2, c.shadow_km2, c.shared_coordinates
FROM read_parquet('separate/flan/observations.parquet') c
WHERE c.status='computed' AND c.census_id IN ('1863_39','1863_40','1863_131','1863_158')
ORDER BY c.census_id, c.year;

-- Sensibilidad espacial y temporal, derivado CC BY-SA de SHOM
SELECT diagnostic, count(*) AS light_loss_pairs, count(DISTINCT reference_id) AS losses
FROM read_parquet('separate/shom/census_brackets.parquet')
WHERE NOT treatment_eligible GROUP BY diagnostic ORDER BY diagnostic;

-- Imágenes P18 opcionales, sin veto y sin principal estricta
SELECT station_id, qid, sha1, title, thumburl, descriptionurl, Artist,
       Credit, Attribution, LicenseShortName, LicenseUrl, UsageTerms
FROM read_parquet('hybrid/triage.parquet')
WHERE fallback_p18 ORDER BY station_id;
~~~

## Inventario del corte 0.5.6

DuckDB-WASM v1.5.4 comprobó las consultas. Hay 2489 archivos de contenido con 4875869870 bytes. Las rutas se resuelven dentro de `data/processed/release/`.

Los tamaños son bytes exactos en disco. El inventario también está en `manifest.json`, bajo `files[ruta]`. Cada entrada contiene `bytes` y `sha256`. Las tablas Parquet incluyen `rows`, `schema` de Arrow y, si procede, `crs`. Los nombres de tabla se aplican a `pharos.duckdb`. Las filas de vectores se agrupan por patrón en este documento. El manifiesto contiene la ruta, el tamaño y el hash de cada archivo individual.

| Archivo | Tabla | Bytes | Filas | Esquema | SHA-256 |
|---|---|---:|---:|---|---|
| `manifest.json` | — | 666805 | — | — | `20da3f6e0cc3ba620e0ef1dfa197d1283f8c6a1669b04a1a9fe28ad26cb5bd5d` |
| `SHA256SUMS` | — | 289158 | — | — | `901e56400064d328911fc0afd3a96641116e8efacb789b71fa3f0f50d66a5d75` |
| `NOTICE.txt` | — | 5881 | — | — | `ca0705314acf7671fec63a8d19556095854dafb382ce0c5de53d1cb8fd827588` |
| `additional/dem_manifest.json` | — | 282332 | — | S001 | `96c487446e1550a244dca630665e14b6198b385479a2e7641e0b7a097c6874e4` |
| `additional/footprints.parquet` | additional_footprints | 99194 | 3821 | S002 | `5c4ed558fb59de7303f40c0ed58ba7d52e1a6ac5df9fa529449a91453e2156a8` |
| `additional/optics.parquet` | additional_optics | 222309 | 1323 | S003 | `a70ab279c3cac6d89e4cff5bf64e481a0aebc0193dc56c9e2ef4c2dededf087f` |
| `additional/photometry.parquet` | additional_photometry | 13072 | 981 | S004 | `8f5399031687ebd97d97bd37ca52bdbac8bc2fbcc65c6fda8546906f7219bcc0` |
| `additional/report.json` | — | 1131 | — | S005 | `b7852922ba21c29124f6e3be9afbfd6ae20b17e3ad2c2f4b04b12a6bcf28c7e5` |
| `additional/sectors.parquet` | additional_sectors | 12515 | 367 | S006 | `6d9807ba94482174cbe1178ec1be0bb98e506607d1cd17ea73ddf82404897c7d` |
| `additional/source.json` | — | 617 | — | S007 | `5cdf37d89110e5df48233ddf3db853b920198e0b599845791f2466d7010b4314` |
| `additional/tiles/manifest.json` | — | 4614 | — | S008 | `7a6e3a80483206a55350ebf2af5d192cbaaa907dc10bc66a440b75f8ee159edc` |
| `additional/tiles/shadow-0.pmtiles` | — | 21145695 | — | — | `3f73cdd4c9872ab2d574503353a0346b64a541030607351886b03ac80b86e3c1` |
| `additional/tiles/visible-1.pmtiles` | — | 2493941 | — | — | `c27b9d573bdea2b292c26b4c5940ab2a9986203a4fd19ba8ebe8c11377b9c1cb` |
| `additional/tiles/visible-20.pmtiles` | — | 5830773 | — | — | `ac97249855cc7bb21a16bd343806901df5166f4df6daafbdb99321a123c7ddc7` |
| `additional/tiles/visible-5.pmtiles` | — | 4267227 | — | — | `29aa5b58cf199c254e585ffbb3e5c711aa78421166f086ef0e7c44d1dcf13920` |
| `canada/programs.parquet` | canadian_programs | 28509 | 1393 | S009 | `32ab7096a92016d9ebf4dfc3281c492ad29f186b18d1227cecf970d33a29d4c3` |
| `canada/summary.json` | — | 1752 | — | S010 | `dcb4dba5ab963a7cde112d7f76c22efa9820f60f7c23a5d9c8ca54ea1eab6b96` |
| `causal_status.json` | — | 2450 | — | S011 | `9881ac0e415a2dd4582561eb1a8024c599082914ca750fb86f572c9b43b31a1f` |
| `fabric/public.parquet` | fabric | 48039 | 1131 | S012 | `1534c312b8396a35cf63d9cc0698400eeecd4f8f99ab2deb552ad4a791d9ca70` |
| `global/PharosGlobal.parquet` | entities | 1190985 | 15457 | S013 | `53ef6d2f9ded23f42b33a829f2ae46eeb464bf5765c17783d668f15c14d14c8a` |
| `global/code_conflicts.parquet` | code_conflicts | 37469 | 269 | S014 | `295a1ad37ba1e4275009e4bb5844ceef59e6368f3d8ba021182c08892ae7c911` |
| `global/components.parquet` | components | 1695933 | 13239 | S015 | `ec824ea4a8cd99783e0d4b2350d607d680ac6bb7e7562097dc474b42706e462f` |
| `global/counted_coverage.csv` | — | 5014 | — | S016 | `e4262dd745e9ff11cf88e98b25cb396f0eee9fd5264622d4fa6b7acc0d311fff` |
| `global/design_claims.parquet` | design_claims | 73595 | 4066 | S017 | `152011e63e45c5cb5f489725ba9b6d458b684ba1fec9c6c42aeb3e01d70ba90a` |
| `global/event_claims.parquet` | event_claims | 62414 | 251 | S018 | `891d97d500d414fd18a5d6c07c2684c6aefd8b482e9364704ddd715b75ea3c28` |
| `global/identity_conflicts.parquet` | identity_conflicts | 4553 | 22 | S019 | `02b85309209474ed33224c328ae653e0eb147b4c5e49802b1b9179aab1d7309b` |
| `global/laboratory.json` | — | 3142 | — | S020 | `8f384625dd6c1b4f817961640531d6ce19de012a29a86ea8f5f77377faf4188d` |
| `global/lens_dimensions.parquet` | lenses | 3031 | 9 | S021 | `7e48b3e441a6606084ebb69b00600fec03a619dfcf82d9c5d1f2c14ee075f109` |
| `global/lights.parquet` | lights | 1331801 | 11088 | S022 | `58d96c494f76fd90c6b7a8c10c19874ad6fb5c8cf4032a1d90cd67205745bc46` |
| `global/measured.json` | — | 1559 | — | S023 | `586ed865a97133899bc173ec7a09804465549107f4fb3300613769313438c7bf` |
| `global/membership.parquet` | membership | 248958 | 15457 | S024 | `b20f26fbe8b7741f5ee473e50d1a51af9b31b7bc66f60414283a867069fbb010` |
| `global/national_links.parquet` | national_links | 124363 | 1228 | S025 | `5cf91cc31e4e2f4f622d81b2dc0f86103b0dad35ed2edd54e385187f9453d00d` |
| `global/ontology.json` | — | 1179 | — | S026 | `8d560742f5c2245f023324e053cabc9fec37f12b61cbcb0c2be9e05b1aec9096` |
| `global/projection.json` | — | 6138 | — | S027 | `865d9742c5635dee7d6f84dafcf1e06da932e548ea0bca365122c482540f36ce` |
| `global/registers.json` | — | 780 | — | S028 | `3d2c0156c60f428ff6a258a515726dcf5d4cabe95f09a4dd962d1ebe1b6ca232` |
| `global/registers.parquet` | registers | 2448078 | 35399 | S029 | `27c8b9bae49c488334fc72176f45d065a7b982be901ae697dfdce921f4e274fa` |
| `global/service_claims.parquet` | service_claims | 52952 | 2419 | S030 | `e6f8fa53333ce35267bc02fefc8bb7b017a1bc7e84fe9b36011f5913e09c6c20` |
| `global/station_assets.parquet` | station_assets | 115473 | 15329 | S031 | `8516e06d092cef9b39eef13fa63ee79281ed28faaa061bc55744b58fa358e066` |
| `global/station_coverage.csv` | — | 8983 | — | S032 | `71bfc692fac4bbc0e19ae3a1a0320a2383d5b73402b0afb5496b3b3a8fe54623` |
| `global/stations.json` | — | 576 | — | S033 | `a388fd669f5fe5450c11d027ff5e4151cc6e9331c98f9ac7915754d0318d64c4` |
| `global/stations.parquet` | stations | 1292835 | 15329 | S034 | `4f201be255da0e11a7f9ad5c6364b265156b497a3abe4006121ac3a6925cbad4` |
| `global/tower_observations.parquet` | towers | 291366 | 12181 | S035 | `ce515f7c32f3245d2e56ec98ae1667e5ce5cd540b44b563da68d314e467120e3` |
| `global/vintage.parquet` | vintage | 180455 | 11088 | S036 | `721d9fac627ceb486b2e9691adcc7ebaf18833cd1b851fd2716b10e5911ba79e` |
| `hybrid/calibration.json` | — | 1573 | — | S037 | `3397dd5154ce643b0e4de5ff11eaefcee744b13d33b39320da264265091e87c7` |
| `hybrid/comparison.json` | — | 5300 | — | S038 | `6d3e821426798f3a73dd0745ce68e96d642c60e707d97af6b806d95d9d680ea9` |
| `hybrid/daymarks.parquet` | daymarks | 237062 | 91313 | S039 | `9943c326d0ea77e7c74bfe0c40872410a81026d3157565082485c4d4c88753ac` |
| `hybrid/detail_coverage.json` | — | 228 | — | S040 | `063ff5278cd8d74474368738f4ad1da744ba33a0c33426ea8cb1013173211994` |
| `hybrid/details.parquet` | details | 139734 | 2627 | S041 | `daee37747482c4d8d7ec0dd0170c1e7d2f730d8b7fb0b30ae9b7d2a06c90179b` |
| `hybrid/dinov2.npy` | — | 10760320 | — | S042 | `96ce1e23b67bd25162d0138b49662b46f4a30cf8758d4b29d9d8a1e3eb35c016` |
| `hybrid/fine_audit.json` | — | 2814 | — | S043 | `c67bb7430b14d0cb437e2058a717d2f909398afe91207601365f8aa9a57de073` |
| `hybrid/hero_candidates.parquet` | heroes | 799660 | 2627 | S044 | `aaa250c8c9f851fd4468f9d610138d4f90b31f70012a4dfa6fdee51659bbda63` |
| `hybrid/joint_calibration.json` | — | 28613 | — | S045 | `d920018ef5a85e05da51c7f1bc96494a4fb79d125f3e53560102f526cd470f17` |
| `hybrid/knn.parquet` | neighbors | 264910 | 26270 | S046 | `e5301afb8f5bf3643bbc52d5e0039905bd1a00fc258952a085089304ca5616c0` |
| `hybrid/media_coverage.json` | — | 8048 | — | S001 | `556f5abb8b56fb22fef1f4b4313d8a90fde92dc822c1cba531c5ba92383a9659` |
| `hybrid/regional_comparison.csv` | — | 4033 | — | S047 | `71a26822ca6aa579c3fbf7318dfc82e3b7b6fa5821541008ae3fc41ea3734898` |
| `hybrid/retrieval_audit.json` | — | 1520 | — | S048 | `897f1a660f165daee4ccf9e3f2e6484ce7708d8d5f58c1bcbd1a44fdb16592ff` |
| `hybrid/shortlist.parquet` | shortlist | 796308 | 2673 | S049 | `282a97407d47f816880d1c8bd59fa41d3c5f5fd1a74d76f17fdf3ced2ca5141e` |
| `hybrid/structures.parquet` | structures | 1257919 | 91313 | S050 | `93facc8cf8f6426d7236743e528dd1ac4316cc04367c95b026f4477f4411f276` |
| `hybrid/triage.parquet` | — | 1589351 | 7660 | S051 | `544484853ebd1614d88bca610c66d2e3122c1a1f77c3fa7b2ca9dcdd9bb4e0be` |
| `hydro/dem_manifest.json` | — | 34145 | — | S001 | `f18e512ffd07c641bb8b80dd3787715d9aa8dd8f7a90f1af1a9261a1c42690cf` |
| `hydro/footprints.parquet` | — | 26257 | 871 | S002 | `b7296e785651eb3bd4c9172a9230a7afe06ec5dfab620c90da92173af4959159` |
| `hydro/optics.parquet` | — | 77868 | 582 | S052 | `7aeec06c269939aa7ffe8b3a74059aac2f42d3579c578622c91ddd27fd799e1f` |
| `hydro/photometry.parquet` | — | 9093 | 234 | S004 | `589e1c69174c90a461343499363c7cca2e49d39d80abcfd98bfed3b665e28637` |
| `hydro/report.json` | — | 912 | — | S005 | `d356b0f6af31cf2fa7cabdf694aead5374d72ffda51c52c3ad842e357bcacf99` |
| `hydro/sectors.parquet` | — | 9470 | 225 | S006 | `09a32a781b7b92d00bd026ce5cd9f7c27cde2b0f3e4c0b46b0c81d8a902acb40` |
| `hydro/source.json` | — | 2423 | — | S053 | `02eaa4dbed785fe20a20c165bbf88b7c55f8b5c252153b400675a7390f5c1e90` |
| `hydro/tiles/manifest.json` | — | 1759 | — | S008 | `9503577a9f6bae338763bb685892e1f6b365127f9bf94340eabc9a5cfdf3f948` |
| `hydro/tiles/shadow-0.pmtiles` | — | 3619948 | — | — | `2b07cb9aa1ac15bcda53caa7a94aa5cd7a167cec4cd6dda6d89db5c4bfd47a17` |
| `hydro/tiles/visible-1.pmtiles` | — | 835264 | — | — | `34ba54e98cb8d7019417791f86034f5693490352d452a0b84afcc46f657c9ee0` |
| `hydro/tiles/visible-20.pmtiles` | — | 2335525 | — | — | `a8393f3f1c064be40c178b9eaef7e3c40ce825eee09a23683283d70c8cd6c25e` |
| `hydro/tiles/visible-5.pmtiles` | — | 1743855 | — | — | `ca6fb60a48c87e5023fac1f414ddd7cd2362c0c09b520e1c2fe24fc9fe299548` |
| `pharos.duckdb` | — | 74985472 | — | — | `30c40b7b1e908f7c2b6c6415406162b90556acecf206e7989b2c34b76b6c593c` |
| `potential/dem_manifest.json` | — | 474117 | — | S001 | `0c3f53019f733502e64412cf818d49ac1ae8d5e1f6477574d1e6fb25bdabd50d` |
| `potential/footprints.parquet` | — | 311992 | 12513 | S002 | `5611ba80afe9a5d19f808c82919cf5c940e794b0deed5d00804a6ead878044b9` |
| `potential/optics.parquet` | — | 233569 | 3745 | S054 | `805ff3469bd288f7352f66f9097e4dcbbff4e04885ade4fe1de6b36bffd659af` |
| `potential/photometry.parquet` | — | 31905 | 2258 | S004 | `f8985293e500812ed29e7e4e33bf150a926c6ae58e3e3c79288368324643494b` |
| `potential/report.json` | — | 1073 | — | S055 | `00337ca960fa75a2e1f7142d21857d0aef0cb42c784e3201dec51e879ad38688` |
| `potential/tiles/line_of_sight-0.pmtiles` | — | 32647755 | — | — | `a8f10bfac745f86f1a906431585fba296eef206a815b6a302a58f00ae07287e3` |
| `potential/tiles/manifest.json` | — | 14487 | — | S008 | `8d6fc884cd1601f3874fa4ffdc2100d21f82c43605fc48ead818d39f9244f53b` |
| `potential/tiles/potential-1.pmtiles` | — | 9910505 | — | — | `80a19398670d14028ddb86e6ba20d1c4e7027854e23cb2823ed874dd00822da6` |
| `potential/tiles/potential-20.pmtiles` | — | 23462338 | — | — | `1108fa09fdc4f919920b6a8cbe21b14610d87c1abf3fcaa867531249c13128cb` |
| `potential/tiles/potential-5.pmtiles` | — | 18404868 | — | — | `d742ea66b81e2b6bd8972d567459dcffcdb63eeb046515a6c7f93bc6a8505a2f` |
| `potential/tiles/shadow-0.pmtiles` | — | 107271594 | — | — | `0ab9e8bfab30b6cb78f44db39afe15d63e80afdb6d97f82bea807307dea8fa7a` |
| `relief/dem_manifest.json` | — | 662965 | — | S001 | `6b2823e4f568f1d971fc57aa8997ae3457ee396ebf71901f03fbc305244cc88f` |
| `relief/lookup.parquet` | relief | 430548 | 3675 | S056 | `4b04109fb2aa661905659f66cebba43b8e2c7cfb6e50bc50562167d26e0741cc` |
| `relief/report.json` | — | 851 | — | S057 | `ea23e62c2dcefed9762d3742bf3f15e9acbf127088206ad037e39c93a32b7590` |
| `relief/thresholds.bin` | — | 31275920 | — | — | `ebd7b83d753fb346f5cb09163cc7c730a3a18a08609d510f46b63fd593d8a07d` |
| `search.json` | — | 1385634 | — | S058 | `1573d71ef975c2c6376707fea8581c709b9f19e6b622b309008359f89ab11588` |
| `search.json.gz` | — | 417227 | — | — | `86d8164d7376e9e472e1401c7e8dbed4bac2bfe66e81289e18e322f1043f9df1` |
| `separate/annual/comparison.parquet` | — | 12322 | 32 | S059 | `2a902c6482f356a2cbd2509bc056d8966f99abd11349b92298c40d539747f6b5` |
| `separate/annual/components_minus_summary.parquet` | — | 2908 | 20 | S060 | `9ea45bd1505e1aca9bf581d75a99729ad88a414ab55d132fd8669193b8b3f114` |
| `separate/annual/report.json` | — | 1261 | — | S061 | `7917c0e79a4facc47c86e5c20280989f27f56532dc5d465a30f5b5f5e185c4a8` |
| `separate/annual/statab155.parquet` | — | 7669 | 100 | S062 | `bc2dda572fca745b5e381921f1d235541e716a9545a387de85402621bdd0f9ab` |
| `separate/canada/links.parquet` | — | 9635 | 68 | S063 | `119e61f03c053a8d3b40bd88bf820d3642b433fbc6d3ca2739842d627ff7ad8a` |
| `separate/canada/overlap.parquet` | — | 5007 | 97 | S064 | `c4a96d5f378057b7f23f949193059545fb4756c5a39ccf13d23d37abd7c96e01` |
| `separate/canada/references.parquet` | — | 78813 | 1119 | S065 | `9ff04ffc1779ab5fd9639c0e4dca8fb214f8d9144b03c98f156b1b0d95c3ab27` |
| `separate/canada/report.json` | — | 2544 | — | S066 | `237ccab0dc2281ec551973bb2eaaf8c907666a96d37beb09e28478971e604fae` |
| `separate/coast/GSHHG_LICENSE.txt` | — | 1375 | — | — | `dc53a4833bf9121360a5286917683f041439327353ffe0231206c6b746005b81` |
| `separate/coast/NOTICE.txt` | — | 1138 | — | — | `2fe55ffeaf152ead3153800339fa8650a7a69f566abf693539a95614231c8431` |
| `separate/coast/annual.parquet` | — | 2794793 | 165110 | S067 | `713bd6d26fe3c9c7cadafd943f7a94383daac3157c0b96ddeae4f757d7223fa5` |
| `separate/coast/coast.parquet` | — | 2688950 | 15010 | S068 | `49ad342554021c8b9588dde8d7053bff853833b30670af0675a11acee6ffe5b6` |
| `separate/coast/entity_links.parquet` | — | 356560 | 15010 | S069 | `144e2377348245703ed9d8b73e3dd47e8af3f8ef6a1dc52931c447f0f267a329` |
| `separate/coast/metrics.json` | — | 4189 | — | S070 | `3beec9d7585d4b5016b801bc54ee2c722bfce7eb6353d6399d594679d4fe753e` |
| `separate/coast/scenes.parquet` | — | 164275 | 2572 | S071 | `bd04a48a6c11343b9a9dd407f60bc7db6b9335ed74bd81284823a5fb7c0f9401` |
| `separate/coast/station_map.parquet` | — | 452936 | 11088 | S072 | `032e47fa07c2f1889b495a549e10ea63505060f0417c80b8d92b7f60a23a3f28` |
| `separate/dea/origins.parquet` | — | 11365 | 55 | S073 | `66873bcf3b4dce2fd47f4b725cc89161034c5e18f71bc34a6c4cc2838570b27f` |
| `separate/dea/points.parquet` | — | 17989 | 241 | S074 | `98b417bac8829cb00645b05096cbbeb4ad54ce9cf28998a0391e71fb2cc8c5db` |
| `separate/dea/report.json` | — | 138540 | — | S075 | `dfa186858bba4ed3791ec64b3a811ba2ffd1f4de8960a3ae61953267788629c4` |
| `separate/dea/sites.parquet` | — | 27822 | 333 | S076 | `66ec843d6f012cb430cd112aef155026c764f9d9e16f11f76c0ba4f375ff1a87` |
| `separate/england/breaks.parquet` | — | 21677 | 159 | S077 | `abdc5a0c491c4096a8fb7e23d75247977891dfddcbf760446b7a38356dace24d` |
| `separate/england/report.json` | — | 5660 | — | S078 | `5e3c3a3ab9bcf11c34ff14b4ca71d143d8eed987128d795b7c7739a489fd7ce2` |
| `separate/england/scenarios.parquet` | — | 11590 | 1908 | S079 | `bc8ad316f91e2ef82a822f3f9b4e0e096d5765c0289e9e50c0c1968675f546f5` |
| `separate/estonia/report.json` | — | 8980 | — | S080 | `f5b5e39297c3fbdec0c340b6b873f1405cef80e11dd3f581cfc315f950cd13f2` |
| `separate/experimental/detail_hypotheses.parquet` | — | 140270 | 2627 | S081 | `123fef6dc03b02c5ac46a6ee16caaddb2f5391e5214dbd1ff96ab8da3f4c6350` |
| `separate/flan/dem_manifest.json` | — | 14068 | — | S001 | `0d2c9c4a3a33268a3c6cde0a8e4e2de596bc28d906e8dad6adc5373993ce676a` |
| `separate/flan/observations.parquet` | — | 55536 | 1100 | S082 | `742a060dc7bb3737204e6c0984df576fc8fa2fe0f8ee306cb3ae542864aa3359` |
| `separate/flan/sources.json` | — | 1219 | — | S083 | `f4d2b2d4895f1bf89aa6fb24d7a9a7f6df055947f8c15a6b061955a97705e501` |
| `separate/flan/vectors.json` | — | 404 | — | S084 | `ed7319954aa33c3618f82c4263a3d4fdc41db273cf47180db617a318560a0682` |
| `separate/flan/views.fgb` | — | 27676856 | — | — | `2bc97be539824838e48ff8350e7e243e2c9c737f7bb4e2fc4f684e69be38cedb` |
| `separate/flan/views.parquet` | — | 15351787 | 770 | S085 | `48efae5a60864adaa00fdccd63690d4211914b01166671be951c1fef8b82b1e6` |
| `separate/flan/views.pmtiles` | — | 5200733 | — | — | `711b1d79ce4f3125a5d6f47bdbb57014d2a754349052877e4833b600294dc74a` |
| `separate/history/census_crosswalk.parquet` | — | 121456 | 1742 | S086 | `ade985526562198e8ffb74055d7e2d99cc6b9972ac51bd5f26b4736ab25f93ee` |
| `separate/history/censuses.parquet` | — | 72838 | 1742 | S087 | `19b6572b1f8f97bbe52bf27ad90e2fdf1c01841c7e23177638439876f1d9f9de` |
| `separate/history/jcg.parquet` | — | 20782 | 50 | S088 | `6badd058709a5a0b975a374bff544941a34348923bb72b06019a6fc2d5b5d117` |
| `separate/history/manufacturers.parquet` | — | 3163 | 96 | S089 | `b93f5380462df7e81258b4dbbdf2663c2728d2d886831806a7bc1a73b9fef92e` |
| `separate/history/national_crosswalk.parquet` | — | 1920013 | 27524 | S090 | `dedbee8dce81903236d3a6e19f6c7dc07b4a165c679002bd11a5631129eb5b73` |
| `separate/history/nps.json` | — | 1036 | — | S091 | `230b6f2de41e7cb143622073d9615eafe8ff0c8a7e5fecbeb805778d5cdcc3a2` |
| `separate/history/nps_former.parquet` | — | 13831 | 192 | S092 | `ce162a8ff4262764163b5c10fc2f8f9f08168b55aea16c3045507d8c30d91173` |
| `separate/history/nps_inventory.parquet` | — | 34051 | 624 | S093 | `269eac05b847a5a8abdb212597cc2877a2fc0252cb68df3170d133d89cc73733` |
| `separate/history/nps_links.parquet` | — | 39214 | 244 | S094 | `9048aacaf4a161d97d82b4d1e7db078f2d3ce7aeeb5c7ef46892f8a9ea059ddc` |
| `separate/history/optic_intervals.parquet` | — | 2672 | 46 | S095 | `ce6daeb7bd1a6eb9519ea950a0c135b70ce22386e37221cbc77f46a34f018e8f` |
| `separate/irish/proximity.parquet` | — | 230479 | 28654 | S096 | `e90cbfee091c6f4bfda2c6d7dbf681992fe9428ea6f8c8ad82c5a7fc6d871bc2` |
| `separate/irish/references.parquet` | — | 40879 | 4733 | S097 | `37499e5cef55b61ffb49d8097409949473b278405e7ce67c783a02ff7f43f89c` |
| `separate/irish/report.json` | — | 1266 | — | S098 | `2ef0a7bd9822142fca2037aca95231841fd1a8903598c9aba58d65b21e29eda2` |
| `separate/irish/sensitivity.parquet` | — | 199282 | 16396 | S099 | `1ac559a2ce8c0015cde4e87ed5c2fdc0a764d7ba9481469080c2c69950ba2f6f` |
| `separate/judgments/anchors.parquet` | — | 22651 | 89 | S100 | `371ba989edc77f66c2c5fd7ab89c9aec8fcf8255f6389e582e074dd7b965b885` |
| `separate/judgments/coincidences.parquet` | — | 5002 | 14 | S101 | `aaee2a251cd78b84d73cc6615764a6d039e072f4fa74c625c3bb3fd9b10ac420` |
| `separate/judgments/readings.parquet` | — | 23804 | 188 | S102 | `a8a47b0f1a8647037b456f72b635d8f9612dbd05f7d83f9693762f1abaf0bed3` |
| `separate/judgments/report.json` | — | 10494 | — | S103 | `e4b8498fbc4697111d1adcce413460946c63ebf641da112219fea219eb1be6cc` |
| `separate/judgments/reports.parquet` | — | 134390 | 1996 | S104 | `ae75994ecac5542967676331b24b0a988735bd48f8736d6168f8c28646180583` |
| `separate/judgments/spans.parquet` | — | 29515 | 940 | S105 | `67761da284fabef215a2447240df9d5c1f958e95dc12795710d3398f2591a55d` |
| `separate/judgments/supplements.parquet` | — | 9859 | 8 | S106 | `9a804408c98ef652778b8bababb874bd05965ea50a734f3f658d4f85b8ac526a` |
| `separate/maritime/episode_links.parquet` | — | 24855 | 808 | S107 | `fa7302c4c8ff17024299174ebcbdc1e1a937a7df3dfbc672e0d6c16e07b92cca` |
| `separate/maritime/episode_support.json` | — | 9215 | — | S108 | `fa975a8d35954f8a9ab3beecc22f848e0a5c75746d808d6a65cab891115abad3` |
| `separate/maritime/losses.parquet` | — | 126553 | 6890 | S109 | `3cfb9a484b1433ac6af9e8348b4519a08052e1bea934e5a4f2d45e4d17ba07bd` |
| `separate/maritime/matched_distances.parquet` | — | 9903 | 380 | S110 | `da79c7fdafd43e64e8250f14725a7beb7358fec9afd97c595afe3ff7b820dd30` |
| `separate/maritime/optical_context.parquet` | — | 221227 | 16896 | S111 | `1dc3a05c84c9ea978e873111d47f6bf8e388d55837154ca7c9195f886c7c6ac2` |
| `separate/maritime/report.json` | — | 2217 | — | S112 | `fd10dcdd0c985563785f5d3b67e157a71b90c23b9a5586814f8b70b10768cb96` |
| `separate/maritime/shiplog_overlap.json` | — | 469 | — | S113 | `ea9597dccb9cd5c40ef89aa09411aa4d7d3275f4395af037f64c00e5162d90c6` |
| `separate/maritime/station_losses.parquet` | — | 404526 | 39437 | S114 | `1eda389641da6ce6e1895533c9ec26bdf23828ebb991ce3b644284f9da1b1706` |
| `separate/maritime/support_windows.parquet` | — | 29655 | 828 | S115 | `38be71b93b4345e8c7465d2ad3917763702bec05f5fcff67f11fb9891fef2fc0` |
| `separate/monthly_corpus/annual_checks.csv` | — | 14233 | — | S116 | `d57e0dfdacfac8dfb986464a32b6a286b51bde4380de073ee6404ed9134b42dd` |
| `separate/monthly_corpus/cells.parquet` | — | 67001 | 6128 | S117 | `b5c1a3ed7713915c6dad9fb2db6ff5ed2c3098baee1e8aa5bb106f7d639f6166` |
| `separate/monthly_corpus/checks.csv` | — | 66035 | — | S118 | `e0c4004cc9c3e5da30f9f8acdee1ce5eb073cf6fed7bb19b1ef0de558e11450f` |
| `separate/monthly_corpus/coverage.csv` | — | 2337 | — | S119 | `d7b787c9ea6057528519a089242611716223f58b27c61a737cc816d2c0606d38` |
| `separate/monthly_corpus/manifest.json` | — | 6675 | — | S120 | `924eacfdfe2ab87165317e89178c8933b41b5c5f2029631e9cc3c94956bf2745` |
| `separate/monthly_corpus/metrics.json` | — | 13190 | — | S121 | `81cde927b01dc109c3856a2f7e435a86448b675d65bcf1f8876295076781b009` |
| `separate/monthly_corpus/monthly.parquet` | — | 26185 | 652 | S122 | `5c6865ed0b28bed0c9774fb1019ccd6b8701b54261a32eb14f627c6b96bf1471` |
| `separate/monthly_corpus/pages.csv` | — | 10724 | — | S123 | `ed653c861af6a51dfe22feecabe5951b1046fa32e7ff0a14a90748c5a1752550` |
| `separate/monthly_review/checks.parquet` | — | 20578 | 5460 | S124 | `883b61ecfe1caa69317bc80465d302a1be71709910717f1552f0a33e6574e96e` |
| `separate/monthly_review/independent.parquet` | — | 154800 | 6128 | S125 | `6a1040ebad7ada77231b29704c852e3c6d11119ff28b6dc03d01b0e3c81c323b` |
| `separate/monthly_review/metrics.json` | — | 4924 | — | S126 | `7e825cc04d73c573ebfe688cf9f0c847009c4d110714d980a9489b33918f018e` |
| `separate/monthly_review/predictions.parquet` | — | 112432 | 3528 | S127 | `65cfebeebce386f12ccfe310c8ec1de62772e419087fb2010edba775da3aa876` |
| `separate/nearby/dated_claims.parquet` | — | 61208 | 747 | S128 | `ea8642a66981a84f171cebdf4a02a026c543e0b8000784ef075134b107be7bb4` |
| `separate/nearby/modern_context.parquet` | — | 10310 | 98 | S129 | `9e53504b5d7dda178dfd356695339a8f398451c6bc3ffe7df8195033a5803014` |
| `separate/nearby/nearby.parquet` | — | 17178 | 406 | S130 | `4ddcef449a0aa7ccad121a134c9a37787a4a0232fd7f1c4f0218783a2ac054fa` |
| `separate/nearby/references.parquet` | — | 24780 | 104 | S131 | `1ee09ecd2da5794761aeac75977e16e9b85b221163091f52219d121d37bed8fe` |
| `separate/nearby/report.json` | — | 829 | — | S132 | `7093aa93d889caa2ade8f5871cc56fb7b5391c6efa5c6e943ba0f5a23f76e27f` |
| `separate/ocr/checks.csv` | — | 59684 | — | S133 | `358c325046b2caa040c207069a8278641490a31c680ba34404450a3144e04a97` |
| `separate/ocr/metrics.json` | — | 5098 | — | S134 | `0dc335931e0f296bf9e8126dc3d558601faa5166fdb83706cc862af99c34d196` |
| `separate/ocr/monthly.parquet` | — | 25350 | 260 | S135 | `b9e8056d78f60afd330f0d74e59f9647e21f938a29dd200cc7ffa723458887a3` |
| `separate/ocr/report.json` | — | 3555 | — | S136 | `9bb08c56125a20403e6af11450a2a9b26cd0ef9bf63ba6845b6b8264af14bbc2` |
| `separate/ocr/spanish_locator.parquet` | — | 23248 | 923 | S137 | `93a4360450efe376b23668f7f94df80054d6c59dbcc6cd51d3a7a5a0347342af` |
| `separate/odbl/admission.json` | — | 1961 | — | S138 | `55a57ff931b67e0c646885707ba7acf3a1eee10b55ad590833f35735017bc8c7` |
| `separate/odbl/coverage.json` | — | 300 | — | S139 | `ed67b3681cdecb39584702c81a785bbba50103e1572a1fd7d1287fd2c3e35ae4` |
| `separate/odbl/license.json` | — | 169 | — | S140 | `01e6c6fd4366748db038e2ab4c579db724cd2e991e11360dcc5fadd79fd86f89` |
| `separate/odbl/qid_links.parquet` | — | 113002 | 4013 | S141 | `b231fc2667c3a8372ced765d4dddcfd1e2aa23c97b5be223476c46f2d9b9ec9d` |
| `separate/odbl/roles.json` | — | 4547 | — | S142 | `7640f9c27d2f8a8559d2f547517283ec1e0800cbe07be238892cf62d5c89f49f` |
| `separate/odbl/seamarks.parquet` | — | 6935702 | 85881 | S143 | `a709feda42043c810dc7ee1f7098038765244fb5cb6956ffbf59468e47f0b61d` |
| `separate/odbl/sector_agreement.json` | — | 949 | — | S144 | `d7d9fab0ac650713b661a606b8bc676219b56c5c1eb5e319485224154a4d423d` |
| `separate/odbl/sector_agreement.parquet` | — | 53709 | 1496 | S145 | `d9c0452a31a9ecdc06e7d809bc4a70696957c8621dd41ffaf4cbd4c720f37345` |
| `separate/odbl/tower_links.parquet` | — | 2253338 | 17091 | S146 | `6ab257dbbc987dedb0c6a57a7ec0b1f050a5466c1f3753749123d0c3ac4f39c9` |
| `separate/odbl/transfer.json` | — | 17038 | — | S147 | `71058725909b1a1ef11880c127e7cde6b69bc4f3aa5b017f0341785c8099c0d9` |
| `separate/odbl/views/dem_manifest.json` | — | 209861 | — | S001 | `716db9bacea1118b76846bca157946e0e54b93dfa4db5d51beaf816439bc0051` |
| `separate/odbl/views/footprints.parquet` | — | 50509 | 1771 | S002 | `78c84e7a918592d4547e46dd213da97089e708cd5321cb9ec3648c5761b19352` |
| `separate/odbl/views/optics.parquet` | — | 468311 | 9094 | S148 | `ec7c7e13ca2d053b8ae02f9df19391ef72ea4f22d6ecd59d41e8d43c59e48d19` |
| `separate/odbl/views/photometry.parquet` | — | 11541 | 476 | S004 | `fe2d798f240df9cba502d2d618da8eed01075526635cafde444a2a3901fb0f77` |
| `separate/odbl/views/report.json` | — | 1356 | — | S005 | `18d32dc2c3b0205700c56113a92f6693bbffee1300b8552396730ad8215b5e12` |
| `separate/odbl/views/sectors.parquet` | — | 13648 | 449 | S006 | `b0bb4c144f7083b5fe82f3159fca696047377068a098e2878acd156383c7590e` |
| `separate/odbl/views/source.json` | — | 761 | — | S149 | `819b35698c2446b64c3165fcaf524daeb1ac919aa0579fc0dc191784064445b2` |
| `separate/odbl/views/tiles/manifest.json` | — | 3081 | — | S008 | `f098db4da559f90062a1f3ca6efb3cdadcc0c8c9a60a958c5c306fb02d48ea3c` |
| `separate/odbl/views/tiles/shadow-0.pmtiles` | — | 7794920 | — | — | `6d1188a0cfa9955c6cb5423b2f215c256931b902313711b444bde1b05fdbdbcd` |
| `separate/odbl/views/tiles/visible-1.pmtiles` | — | 1359198 | — | — | `44f0df602b653876eccc7cdb2e0a9337e9490cebf81d1ddf627b7605b04619db` |
| `separate/odbl/views/tiles/visible-20.pmtiles` | — | 3363530 | — | — | `66c7ea89c812927054bd76c0f6dee3975776954b6b6b0caf0b549b96cb106383` |
| `separate/odbl/views/tiles/visible-5.pmtiles` | — | 2485074 | — | — | `e4ef43cd8f8aad0432bec3b6224aacbd93a9e33d2af60f4605e7ef54721d3e33` |
| `separate/passages/anchors.json` | — | 1924 | — | S150 | `5c6283526acc5cb54d1a971937dd04ea184420629f69d01959edbddb2fbc2c28` |
| `separate/passages/anchors.parquet` | — | 28225 | 26 | S151 | `da785e48e83cde80c90c7aafa8b03be1cd1db87775c38a9ea01271d238ce19ad` |
| `separate/passages/passages.parquet` | — | 111439 | 762 | S152 | `81554644d79d3771e7a17626dc51558457a20cd50aa381308465ac30a9da67f9` |
| `separate/passages/report.json` | — | 849 | — | S153 | `4730d07253c3027bb0c7fbb54e94dfb59a3017c2392c1918a6ba3623e4172665` |
| `separate/passages/review.parquet` | — | 13322 | 38 | S154 | `ecaa59fb79fa65af426afc677469fc0f515a12f0521d14ae3d9600cb1c206e65` |
| `separate/profiles/outlines.parquet` | — | 695814 | 518 | S155 | `db15a48e21644a1ddd48f1f0ea615546b9a998cd075427db8f25881f6c67fe96` |
| `separate/profiles/report.json` | — | 3968 | — | S156 | `4cdcff03dc0d6bf3d75ac9c387199b952eab761973fea79e2f5cdcf3e6ee41f8` |
| `separate/research/admission.json` | — | 1844 | — | S138 | `e375994d428959df6c7eab9465501454d91a926b11a77ac2214ecd03ef80455f` |
| `separate/research/diagnostics.json` | — | 12830 | — | S157 | `d4f87439be44cfbdc786160681bf5ba36e54666c624b1a9dbd038657072adee1` |
| `separate/research/eligibility.json` | — | 24800 | — | S158 | `64ebc7c197829ed2669f4d5e5696dd32fb5a1fd82b8dd1a4dfe920f421f0e6fd` |
| `separate/shiplogs/decks.parquet` | — | 6200 | 27 | S159 | `dd21d7fd91990d3a40997afb3381c84b0ebd20bd8778954fcdd9d75f6ff64687` |
| `separate/shiplogs/series.parquet` | — | 990065 | 161886 | S160 | `d2c9b52d039a640cd4375d9751f87a262b5103dab7e156e11dfaaa287613d0f7` |
| `separate/shiplogs/summary.json` | — | 4391 | — | S161 | `55207c9ac781c27213982fb66558babf63c46296dd69013aef16cf7c6f8cd8d5` |
| `separate/shom/census_brackets.parquet` | — | 7521 | 376 | S162 | `a7f3e4cf68be90d9f9122a4be0d5e0f1546f2110cc90960f1c66d83ecf4a53d3` |
| `separate/shom/census_overlap.parquet` | — | 8548 | 63 | S163 | `63a91aec88e6c1b93a02c037a743a37223c123ff9f6270191bb11728014dcdd4` |
| `separate/shom/census_probes.parquet` | — | 23877 | 1504 | S164 | `d3bf4f7b97c5d7549dbc2df84ff4ec745e1355e81524aa20ed63e72090432ad5` |
| `separate/shom/census_report.json` | — | 1145 | — | S165 | `65eee31acca10f932c8481e039d7ed0bf0b6f4bf523410e93c48cd42dc130b35` |
| `separate/shom/episode_links.parquet` | — | 17920 | 179 | S107 | `73718dc210873404420e9fbf83e7eed1afea3fe48d5a95e64087e6888972a3a0` |
| `separate/shom/episode_support.json` | — | 9301 | — | S166 | `9bec046036ba11d1f9a74408c4ebac34c248d583dd732e91acc0432ba0cb0d02` |
| `separate/shom/losses.parquet` | — | 13851 | 77 | S167 | `94dfb1c9d28b98c8d0b89d9481f8f41c851cce41797653b77c4cba60853317b9` |
| `separate/shom/optical_context.parquet` | — | 17141 | 392 | S111 | `3cdcc5a853819d2dd8986d024ef40df52f898aaa080c8713ed09ec11a1384c01` |
| `separate/shom/shiplog_overlap.json` | — | 464 | — | S113 | `c340343b98b41c3937251a97edf4e567affc5333df2644f1b0ee8221c0ddef6f` |
| `separate/shom/station_losses.parquet` | — | 11524 | 661 | S168 | `1cf58cdeb0971d21dc173c770464dd624ea7fb73a0e57bf3a6207fea1bfc3937` |
| `separate/shom/support_windows.parquet` | — | 29453 | 828 | S115 | `087547e9018a8c6558c375370932fdb8f9c240648d1bd72977120a6062b042b1` |
| `separate/spreads/lines.parquet` | — | 116195 | 3571 | S169 | `3abb21088a01d632b4336064f4a424856cd33ebb53c4b2557b39996bf6bc7e80` |
| `separate/spreads/pairs.parquet` | — | 58841 | 894 | S170 | `146dcfa5371b9f67fee40936b047ad4536de1030476c95c30598386109f4ebf7` |
| `separate/spreads/report.json` | — | 1563 | — | S171 | `4a0966b8e7b798466c421ed785dd6f5c6eededaae788f0b81f1601baef7558a7` |
| `separate/spreads/validation.parquet` | — | 29799 | 148 | S172 | `8f6347eb7884bc0bfe92e6c11364a57d928dbaa7cbd9bfcf367b2ebbcca9f9dc` |
| `separate/transfer/contextual.json` | — | 32176 | — | S173 | `4d01a1ec55df6a10360cdb20a6a080dabcd14ccf62e28933b19c399a191f4d44` |
| `separate/transfer/contextual.parquet` | — | 2137979 | 98259 | S174 | `30f59c37d74770acc6160f29664549ddd442a7566c587f3b4c07b281dd35e963` |
| `separate/transfer/holdout.json` | — | 9381 | — | S175 | `d75ac32eda388336ffa8b28c4cc43da3f859edbd67aee2a78b506f6a6727fe11` |
| `separate/transfer/pairs.parquet` | — | 55540 | 1478 | S176 | `17c224a81bd280fc711b50a033debfded3f11a5beea2963aa4b5d45991fd4b9a` |
| `separate/transfer/report.json` | — | 62283 | — | S177 | `309e8e8986e069cb3a5ac088c63e8660dff74828d5a6d9e9a50d91f85bd58316` |
| `separate/transfer/roles.json` | — | 110628 | — | S178 | `fe10cf5538141e3351650e008bb21f62343fc7b11121462db2828244019b60b8` |
| `separate/transfer/roles.parquet` | — | 3297423 | 98259 | S179 | `8926e5ee2eb714b9682f3e7daa20cdac2db60d1e9cbb5e87c5ec063a15f48931` |
| `separate/transfer/support.json` | — | 17382 | — | S180 | `e884834536d66cccdcab034fa33d986f1ebc222dfac61a26656c1c559e524984` |
| `separate/transfer/support.parquet` | — | 1237616 | 98259 | S181 | `690b0d10cb7bf2a70279a16cbe87c6c6e56dee2d082286dc0b1845cd0e9112ac` |
| `separate/usgs/pairs.parquet` | — | 47591 | 1752 | S182 | `a0a21398d72b50b292f534a07f6c76f92c971eb7bc7ec146bd95e637ffb84aa2` |
| `separate/usgs/report.json` | — | 4968 | — | S183 | `8addf7869387d5ad92fa90b683d1e1a2d7e93e9b38cbeadcfa1e5c60f81725d6` |
| `separate/usgs/sites.parquet` | — | 19033 | 206 | S184 | `8fa4e1676d26dc987b3e3b874d386764b73c2b09e6c623293af9dc76587e4260` |
| `separate/vintages/fi_lamps.parquet` | — | 92337 | 4892 | S185 | `684a90ffc6ba26d861bc61406c5329df33a1778f273014c0f8703a15af16f974` |
| `separate/vintages/fi_photometry.json` | — | 3531 | — | S186 | `359ccc765c362e054f4c067f211a76a658ce25ad416fd233394f73759392ba73` |
| `separate/vintages/new_catalogs.parquet` | — | 605893 | 12197 | S187 | `cd45f052bc7f7cccce62f4462d167dd812d0b2601a40d72f47137d61c0f99b59` |
| `separate/vintages/new_catalogs_summary.json` | — | 2864 | — | S188 | `457b446b48210e9ad89fcf36126fc9d57477fc7db4171d15e1e09e407d6fad17` |
| `separate/vintages/new_sectors.parquet` | — | 72304 | 8248 | S189 | `57cc02121faa4c73cd4ff3e62c4f3d2006462ac0f34e616f2c573d33af19ed18` |
| `separate/weather/report.json` | — | 1149 | — | S190 | `01637184a68f4a767d511c74cea63362380d1616ca888f65f9bfc90006904660` |
| `separate/weather/weather_links.parquet` | — | 218414 | 10640 | S191 | `f41ade858e21e50ee0630d31865c98de35e76728f3749d5fdea2441569bb3bf5` |
| `separate/weather/weather_stations.parquet` | — | 378934 | 4349 | S192 | `fa15a3b220b9b1e072617a3c4b2b97a7337b6024d696d001f4c12247b065b3ea` |
| `signals.parquet` | signal_programs | 590557 | 70022 | S193 | `a77b40613f0b338eb91da38b6f300a5a721a4dab7b478292da3669de85301e8e` |
| `stations.fgb` | — | 2743328 | — | — | `849f4695839cbbf7c4c0982b04e7cba30de5f7c0399568d022027fa5a1e50880` |
| `stations.pmtiles` | — | 4072467 | — | — | `c2c64a073f6b65212a111fc53f22699c7b0ea775daff08f81f2636af1dd95173` |
| `transcripts/es1847.parquet` | spanish_1847 | 13516 | 20 | S194 | `7d3dbcda81bd6e25a28e920cfc31804976c346349ad31989fb6f5e3b2a6a1c76` |
| `transcripts/iberia_sources.json` | — | 769 | — | S195 | `8d11bcb3e95a9e6b1ddfbd395fa67da3381b7cf4666a37cfe5d2cfafc8cd9dda` |
| `transcripts/towers1847.parquet` | historic_towers | 19732 | 5 | S196 | `1ace887c01eabda1607a5c9a41ca4ab12ab8d0d9d61cf4cbad6a32a667653253` |
| `world/dem_manifest.json` | — | 1212693 | — | S001 | `d5bf64fbed9d56492e6c4403c7190c9059d62c675833361bff77a614c03cc063` |
| `world/footprints.parquet` | footprints | 1036069 | 41396 | S002 | `a35c2c6464b941014bc9d2141c80729b68ed1618377a83a784e84ba74a89933c` |
| `world/optics.parquet` | optics | 745950 | 11088 | S197 | `eb717b62914de191c4376528468e21373d6bd5a30d77a3504437e5df59f3cd13` |
| `world/photometry.parquet` | photometry | 99474 | 11035 | S004 | `1b11df2d1808db8262c43ebbf37d0cd3a00ac5b6b02fa4b55d5c37c5d004669e` |
| `world/report.json` | — | 1467 | — | S005 | `50677887741c2646885ac8b755205d746400795455f5c2cc18d8b9254f7476af` |
| `world/sectors.parquet` | sectors | 151513 | 11306 | S006 | `ecdd82a039163454a00691e55a03900f2f81a8aa484637264f6cee0b52dabe86` |
| `world/tiles/manifest.json` | — | 32707 | — | S008 | `94e6e8890264c307ad0ff7aa1d5f355550cffc2584ec8f80d744328db1fe6e7d` |
| `world/tiles/shadow-0.pmtiles` | — | 195331982 | — | — | `e521e096ec8c9baff251e264b7aede440df498dedc5fb3c43d3104452c094581` |
| `world/tiles/visible-1.pmtiles` | — | 30252319 | — | — | `de5b921ccb97ad9bb2ffe6b96d0d4bdeb66ed6d674926c164e755a183c4946cd` |
| `world/tiles/visible-20.pmtiles` | — | 78693528 | — | — | `8fae41781cb3b1702745dc4af53a12a1796e4d9d0c9258c58170803084145b1f` |
| `world/tiles/visible-5.pmtiles` | — | 58517028 | — | — | `b78ca3d37ea24f883aa3bd9fbde4e04085fb082121810a049705268102985b46` |

### Lotes de geometría

| Patrón | Archivos | Bytes totales | Filas | Esquema |
|---|---:|---:|---:|---|
| `additional/vectors/{job}/{batch}/NOTICE.txt` | 29 | 7395 | — | — |
| `additional/vectors/{job}/{batch}/manifest.json` | 29 | 171822 | — | S198 |
| `additional/vectors/{job}/{batch}/views.fgb` | 29 | 128443496 | — | — |
| `additional/vectors/{job}/{batch}/views.parquet` | 29 | 82892155 | 3821 | S199 |
| `additional/vectors/{job}/{batch}/views.pmtiles` | 29 | 28788105 | — | — |
| `hydro/vectors/{job}/{batch}/NOTICE.txt` | 6 | 2052 | — | — |
| `hydro/vectors/{job}/{batch}/manifest.json` | 6 | 34415 | — | S200 |
| `hydro/vectors/{job}/{batch}/views.fgb` | 6 | 27675928 | — | — |
| `hydro/vectors/{job}/{batch}/views.parquet` | 6 | 16059230 | 871 | S199 |
| `hydro/vectors/{job}/{batch}/views.pmtiles` | 6 | 6772210 | — | — |
| `potential/vectors/{job}/{batch}/NOTICE.txt` | 118 | 30090 | — | — |
| `potential/vectors/{job}/{batch}/manifest.json` | 118 | 575776 | — | S200 |
| `potential/vectors/{job}/{batch}/views.fgb` | 110 | 675998984 | — | — |
| `potential/vectors/{job}/{batch}/views.parquet` | 110 | 394902672 | 12513 | S199 |
| `potential/vectors/{job}/{batch}/views.pmtiles` | 110 | 148692053 | — | — |
| `separate/odbl/views/vectors/{job}/{batch}/NOTICE.txt` | 16 | 5376 | — | — |
| `separate/odbl/views/vectors/{job}/{batch}/manifest.json` | 16 | 74590 | — | S200 |
| `separate/odbl/views/vectors/{job}/{batch}/views.fgb` | 16 | 54920824 | — | — |
| `separate/odbl/views/vectors/{job}/{batch}/views.parquet` | 16 | 33685057 | 1771 | S199 |
| `separate/odbl/views/vectors/{job}/{batch}/views.pmtiles` | 16 | 12128236 | — | — |
| `world/vectors/{job}/{batch}/NOTICE.txt` | 282 | 71910 | — | — |
| `world/vectors/{job}/{batch}/manifest.json` | 282 | 1582236 | — | S198, S200 |
| `world/vectors/{job}/{batch}/views.fgb` | 282 | 1307439224 | — | — |
| `world/vectors/{job}/{batch}/views.parquet` | 282 | 813667998 | 41396 | S199 |
| `world/vectors/{job}/{batch}/views.pmtiles` | 282 | 302017255 | — | — |

### Campos en orden físico

Los tipos Arrow se conservan literalmente. En JSON se enumeran las claves superiores y en CSV la cabecera. Los números entre corchetes en vectores NumPy se interpretan por posición.

**S001** · `JSON · diccionario por identificador`

**S002** · `light_id large_string, kind large_string, visibility_nm int64, colour large_string, geodesic_km2 double, cell_km2 double, fid_opt large_string, shard large_string`

**S003** · `source large_string, source_id large_string, volume int64, record_id large_string, row_number int64, raw_file large_string, admiralty large_string, name large_string, region large_string, locality large_string, lat double, lon double, focal_m double, range_nm double, range_raw large_string, characteristic large_string, char_no double, structure large_string, remarks large_string, notice double, delete_flag large_string, removal large_string, source_status large_string, llen_uid large_string, aid_uid large_string, racon large_string, sound large_string, sound_model large_string, aid_subtype large_string, structure_type large_string, parent_light_id large_string, record_id_aid large_string, entity_id large_string, name_aid large_string, lat_aid double, lon_aid double, admiralty_aid large_string, station_id large_string, is_primary bool, stratum large_string, same_position bool, code_conflict bool, kind large_string, light_id large_string, license large_string, reason large_string, sectors large_string, job large_string, shard large_string, status large_string, features double, ground_m double, samples double, kernel_ms double, unobstructed double, shadow double, beyond_horizon double, n_az double, radius_m double`

**S004** · `light_id large_string, colour large_string, method large_string, effective_cd double, nominal_equiv_nm double, clear_nm double, haze_nm double, fog_nm double`

**S005** · `JSON · layer, strict, candidates, requests, processed, grids, stations_with_grids, sectors, samples, shards, vector_shards, features, max_area_relative_error, ground_tiles, kernel_ms, status, visible_stations, scenario_counts, spectra, colour_methods, sector_flags`

**S006** · `light_id large_string, ordinal int64, published_from double, published_to double, from_light_deg double, to_light_deg double, span_deg double, colour large_string, flags large_string`

**S007** · `JSON · aids, additional_tower_candidates, components, catalog_secondary, secondary_by_type, positions_differ, conflicts, requests, by_reason, sha256`

**S008** · `JSON · layer, archives, inputs`

**S009** · `source large_string, source_id large_string, raw_sha256 large_string, station_id large_string, nga_record_id large_string, nga_light_id large_string, distance_m double, optical_status large_string, audio_status large_string, signature large_string, audio large_string, nga_timing large_string, optical_comparison large_string, audio_comparison large_string`

**S010** · `JSON · register_rows, documents, rows, both_joins, linked_rows, inputs, sha256, by_timing, optical_status, audio_status, optical_comparison, audio_comparison`

**S011** · `JSON · publishable, designs, support_windows`

**S012** · `station_id large_string, entity_id large_string, attribute large_string, value large_string, material_family large_string, source large_string, record_id large_string, scope large_string, link_basis large_string, evidence large_string, locator large_string, licence large_string, url large_string, raw_file large_string, raw_sha256 large_string, nga_delete_flag large_string`

**S013** · `entity_id large_string, source large_string, source_id large_string, cohort large_string, name large_string, lat double, lon double, country large_string, qid large_string, admiralty large_string, nga_id large_string, uscg_id large_string, arlhs_id large_string, p571 int16, tower_height_m double, range_nm double, focal_m double, license large_string, year_first_lit int16, year_fresnel_upgrade int16, year_tower_built int16, country_basis large_string, continent large_string, has_coordinates bool, geometry binary, count_id large_string, code_conflict bool`

**S014** · `station_wd large_string, station_aid large_string, entity_id_wd large_string, entity_id_aid large_string, light_id large_string, name_wd large_string, name_aid large_string, nga_id string, admiralty string, lat_wd double, lon_wd double, lat_aid double, lon_aid double, decision large_string, admiralty_wd string, admiralty_aid large_string, review_basis large_string`

**S015** · `source large_string, source_id large_string, volume int64, record_id large_string, row_number int64, raw_file large_string, admiralty large_string, name large_string, region large_string, locality large_string, lat double, lon double, focal_m double, range_nm double, range_raw large_string, characteristic large_string, char_no double, structure large_string, remarks large_string, notice double, delete_flag large_string, removal large_string, status large_string, llen_uid large_string, aid_uid large_string, racon large_string, sound large_string, sound_model large_string, aid_subtype large_string, structure_type large_string, parent_light_id large_string, record_id_aid large_string, entity_id string, name_aid large_string, lat_aid double, lon_aid double, admiralty_aid large_string, station_id large_string, is_primary bool, stratum large_string, same_position bool, code_conflict bool, kind large_string, light_id large_string, license large_string`

**S016** · `CSV · continent, country, stations, with_position, first_lit, tower_built, fresnel_upgrade, disputed`

**S017** · `entity_id string, property large_string, kind large_string, term string, es large_string, en large_string, station_id large_string, multivalued bool, source_url large_string, license large_string, lens_order large_string, dated_installation bool`

**S018** · `event_id large_string, chronicle_id large_string, source large_string, source_url large_string, archive_url large_string, license large_string, open_redistribution_ok bool, country large_string, region_or_state large_string, event_type large_string, event_year int64, event_precision large_string, optic_order large_string, optic_manufacturer large_string, co_intervention_flags large_string, extraction_method large_string, confidence large_string, entity_id large_string, match_status large_string, review_source large_string, station_id large_string, review_status large_string, treatment_eligible bool, evidence_sha256 large_string, raw_sha256 large_string, license_url large_string, exhibition_month large_string, exhibition_date large_string, raw_scope large_string, source_pdf_page large_string, prior_optic_basis large_string, census_id large_string, census_ids large_string, source_attribution large_string, scan_legacy_license large_string`

**S019** · `source large_string, source_id large_string, national large_string, register large_string, vintage list<element: string>`

**S020** · `JSON · source_sha256, orders, rectangular_flash_response, peak_required, nominal_visibility_nm, illuminance_lux, manufacturer_record_count`

**S021** · `order large_string, focal_mm double, height_mm double, url large_string`

**S022** · `source large_string, source_id large_string, volume int64, record_id large_string, row_number int64, raw_file large_string, admiralty large_string, name large_string, region large_string, locality large_string, lat double, lon double, focal_m double, range_nm double, range_raw large_string, characteristic large_string, char_no double, structure large_string, remarks large_string, notice double, delete_flag large_string, removal large_string, status large_string, llen_uid large_string, aid_uid large_string, racon large_string, sound large_string, sound_model large_string, aid_subtype large_string, structure_type large_string, id large_string, primary bool, complete int64, catalog_no large_string, qid large_string, meters double, match_probability double, match_weight double, evidence large_string, conflict bool, floating_replacement bool, eligible bool, accepted bool, height_recovered bool, cutoff double, score double, class large_string, weak_label int64, fold int64, held_out double, entity_id large_string, cohort large_string, license large_string, light_id large_string`

**S023** · `JSON · attribution, observations`

**S024** · `station_id large_string, entity_id large_string, representative bool, resolution large_string`

**S025** · `source large_string, source_id large_string, name large_string, lat double, lon double, country large_string, year_first_lit int64, year_tower_built int64, year_fresnel_upgrade int64, license large_string, url large_string, year_first_construction int64, year_lens_made int64, year_lens_mention int64, year_station_candidate int64, conversion_evidence_line int64, date_semantics large_string, station_type large_string, status large_string, adm_id large_string, national_id large_string, region large_string, focal_height_m double, tower_height_m double, nominal_range_nm double, light_characteristic large_string, fresnel_order large_string, optic_type large_string, structure_desc large_string, raw_units_note large_string, raw_file large_string, raw_sha256 large_string, m double, gap double, entity_id large_string, similarity double, join_type large_string, heritage_datation large_string, heritage_year_tokens list<element: string>`

**S026** · `JSON · primary, visual_hypotheses, unknown, photo_colours`

**S027** · `JSON · stations, dates, count_ids, default_coordinates, code_conflicts, conflict_basis, prefix_review_sha256, missing_wd_coordinates, identity_conflicts, merimee, multiple_dates, status, vetoed, type_veto, confirmed, hashes`

**S028** · `JSON · inputs, rows, sources, coordinates, candidates, distinct_candidate_stations, sha256`

**S029** · `source large_string, source_id large_string, name large_string, lat double, lon double, country large_string, reported_year_first_lit int64, reported_year_tower_built int64, reported_year_fresnel_upgrade int64, license large_string, url large_string, reported_year_first_construction int64, reported_year_lens_made int64, reported_year_lens_mention int64, reported_year_station_candidate int64, date_semantics large_string, station_type large_string, reported_status large_string, adm_id large_string, national_id large_string, region large_string, focal_height_m double, tower_height_m double, nominal_range_nm double, light_characteristic large_string, fresnel_order large_string, optic_type large_string, structure_desc large_string, raw_units_note large_string, raw_file large_string, raw_sha256 large_string, all_characteristics large_string, sector_count double, sectors_json large_string, has_fog_signal bool, has_racon bool, reported_year_reference_raw large_string, vintage_date large_string, license_tier large_string, continent_region large_string, name_local large_string, geographic_range_nm double, optic_focal_mm double, optic_maker large_string, reported_year_station_established int64, reported_year_install_or_repair int64, reported_year_modernized int64, license_url large_string, source_role large_string, nearest_m double, next_gap_m double, match_basis large_string, candidate_station_id large_string, heritage_datation large_string, heritage_year_tokens list<element: string>, identity_disputed bool`

**S030** · `entity_id string, property large_string, time_value large_string, precision int64, year int16, station_id large_string`

**S031** · `station_id string, count_default bool, has_coordinates bool, dated_first_light bool, dated_tower bool, dated_fresnel bool, main_lights int64, playable_lights int64, mapped_lights int64, example_light_id string, listed_example_light_id string, embedding_row int64, category_only bool, has_visual_agreement bool`

**S032** · `CSV · continent, country, cohort, stations`

**S033** · `JSON · entities, stations, coords, countries, sweden, continents, near_pairs, merged_pairs, conflicts, merged_groups, max_group, dates`

**S034** · `entity_id large_string, source large_string, source_id large_string, cohort large_string, name large_string, lat double, lon double, country large_string, qid large_string, admiralty large_string, nga_id large_string, uscg_id large_string, arlhs_id large_string, p571 int16, tower_height_m double, range_nm double, focal_m double, license large_string, year_first_lit int16, year_fresnel_upgrade int16, year_tower_built int16, country_basis large_string, continent large_string, has_coordinates bool, geometry binary, station_id large_string, resolution large_string, members int64, year_station_established int16, dates_basis large_string, nps_inventory_id large_string, count_id large_string, count_default bool, code_conflict bool, date_license large_string, date_source large_string, year_first_lit_claim_id large_string, year_fresnel_upgrade_claim_id large_string`

**S035** · `entity_id large_string, record_id large_string, light_id string, tower_height_m double, basis large_string, license large_string, shape string, base string, pattern string, focal_m double, station_id large_string, spread_m double, conflict bool, dimension_mm int32, silhouette_basis large_string`

**S036** · `light_id large_string, global_source large_string, perm_ref_source large_string, perm_ref_source_id large_string, perm_ref_license_tier large_string, perm_match_tier large_string, perm_identity_confirmed bool, perm_distance_m double, perm_focal_diff_m double, perm_range_diff_nm double, perm_char_agreement large_string, perm_ref_sector_count double, ref_status large_string, ref_url large_string, ref_license large_string, ref_sha256 large_string, status_evidence large_string, optical_mismatch bool, present_day_claim_allowed bool, suppress_current_display bool, station_id large_string, identity_disputed bool, reference_type large_string, type_incompatible bool, code_conflict bool, direction_review bool`

**S037** · `JSON · labels, mean, std, coefficients, intercept, fit_rows, test_rows, triage_test, category_only_primary, shortlist, encoded, linked, hero_candidates, links`

**S038** · `JSON · records, distinct, raw_llm, guarded, holdout, agreements_including_abstentions, mutual_abstentions, corroborated_rows, photo_vs_text, modified_vetoes, review_mono, unvetoed_mono, remaining_mono, vlm_original, vlm_vs_photo, colour_vetoes`

**S039** · `record_id large_string, catalog_pattern large_string, display_pattern large_string, pattern_rule large_string`

**S040** · `JSON · heroes, inferred, reviewed, admitted, by_attribute, independent_test_of_final_adjudication`

**S041** · `qid large_string, sha1 large_string, material large_string, site large_string, condition large_string, form large_string, scored bool, reviewed_fine bool, basis large_string, has_adjudication bool`

**S042** · `NumPy · (2627, 1024) float32`

**S043** · `JSON · siglip, joint, monochrome, unvetoed, false_veto, fine, fine_daylight, basic_selected, joint_selected`

**S044** · `sha1 large_string, p_exterior double, top int64, qid string, origin large_string, requested_title large_string, title large_string, descriptionurl large_string, url large_string, thumburl large_string, mime large_string, width int64, height int64, DateTimeOriginal large_string, Credit large_string, Artist large_string, LicenseShortName large_string, UsageTerms large_string, LicenseUrl large_string, Copyrighted large_string, Restrictions large_string, Attribution large_string, station_id large_string, category_only bool, chromatic bool, development bool, license_complete bool, joint_score double, candidate bool, reviewed bool, gallery_decision large_string, before_gallery bool, image_rank int64, embedding_row int64`

**S045** · `JSON · mean, std, intercept, coef, dino_multiplier, n, validation, metrics, threshold, category_threshold, training_scores, test_file`

**S046** · `qid large_string, neighbor large_string, rank int64, cosine double`

**S047** · `CSV · comparison, region, attribute, rows, clusters, evidence, left_called, left_tp, right_called, right_tp, left_f1, right_f1, delta_f1, valid_draws, delta_p025, delta_p975`

**S048** · `JSON · shape, pattern, base`

**S049** · `sha1 large_string, p_exterior double, top int64, qid string, origin large_string, requested_title large_string, title large_string, descriptionurl large_string, url large_string, thumburl large_string, mime large_string, width int64, height int64, DateTimeOriginal large_string, Credit large_string, Artist large_string, LicenseShortName large_string, UsageTerms large_string, LicenseUrl large_string, Copyrighted large_string, Restrictions large_string, Attribution large_string, station_id large_string, category_only bool, chromatic bool, development bool, license_complete bool, joint_score double, candidate bool, reviewed bool, gallery_decision large_string, before_gallery bool, image_rank int64`

**S050** · `record_id large_string, key large_string, base large_string, pattern large_string, shape large_string, llm_base large_string, llm_pattern large_string, llm_shape large_string, tower_m double, base_basis large_string, pattern_basis large_string, shape_basis large_string, llm_agrees bool`

**S051** · `sha1 large_string, p_exterior double, top int64, qid large_string, origin large_string, requested_title large_string, title large_string, descriptionurl large_string, url large_string, thumburl large_string, mime large_string, width int64, height int64, DateTimeOriginal large_string, Credit large_string, Artist large_string, LicenseShortName large_string, UsageTerms large_string, LicenseUrl large_string, Copyrighted large_string, Restrictions large_string, Attribution large_string, station_id large_string, category_only bool, chromatic bool, development bool, license_complete bool, joint_score double, candidate bool, reviewed bool, gallery_decision large_string, before_gallery bool, fallback_p18 bool`

**S052** · `source large_string, source_id large_string, name large_string, lat double, lon double, country large_string, station_type large_string, source_status large_string, adm_id null, national_id large_string, focal_height_m double, tower_height_m double, nominal_range_nm double, light_characteristic large_string, all_characteristics large_string, sector_count int64, sectors_json large_string, has_fog_signal bool, has_racon bool, structure_desc large_string, year_reference_raw large_string, date_semantics large_string, vintage_date large_string, license large_string, license_tier large_string, url large_string, raw_file large_string, raw_sha256 large_string, reason large_string, characteristic large_string, remarks large_string, range_raw large_string, range_nm double, focal_m double, sectors large_string, shared_nominal_range bool, light_id large_string, station_id large_string, job large_string, shard large_string, status large_string, features double, ground_m double, samples double, kernel_ms double, unobstructed double, shadow double, beyond_horizon double, n_az double, radius_m double`

**S053** · `JSON · status, suppressed, reasons, by_source, sectors, sha256`

**S054** · `light_id large_string, entity_id string, station_id large_string, lat double, lon double, focal_m double, range_nm double, historical_flag bool, reason large_string, sectors large_string, job large_string, shard large_string, status large_string, features double, ground_m double, samples double, kernel_ms double, unobstructed double, shadow double, beyond_horizon double, n_az double, radius_m double`

**S055** · `JSON · layer, strict, candidates, requests, processed, grids, stations_with_grids, sectors, samples, shards, vector_shards, features, max_area_relative_error, ground_tiles, kernel_ms, status, scenario_counts, spectra, colour_methods, sector_flags, line_of_sight_stations`

**S056** · `light_id large_string, station_id large_string, lat double, lon double, focal_m double, job large_string, batch large_string, ground_m double, levels list<element: double>, focal_index int64, water int64, threshold_counts list<element: int64>, unlit_at_max int64, evaluations int64, ms double, sha256 large_string, offset int64, size int64, status large_string, error large_string`

**S057** · `JSON · requests, counts, files, water_cells, cells_evaluated, tiles_in_prior, with_focal, no_water, notice, shape, eye_m, k, step_m, sha256`

**S058** · `JSON · columns, rows`

**S059** · `year int64, n_retrospective int64, lost_retrospective int64, other_retrospective int64, region large_string, pdf_page int64, url large_string, horizontal_difference int64, uncertain_n bool, eligible_for_causal_inference bool, fiscal_year int64, n_report int64, lost_report int64, other_report int64, difference_n int64, difference_lost int64, difference_other int64`

**S060** · `year int64, n int64, lost int64, other int64`

**S061** · `JSON · inputs, assets, source, table, printed_pages, reference, year_basis, horizontal_pass, vertical_pass, comparison_rows, matches, causal_eligible`

**S062** · `year int64, n int64, lost int64, other int64, region large_string, pdf_page int64, url large_string, horizontal_difference int64, uncertain_n bool, eligible_for_causal_inference bool`

**S063** · `inquiry_uid large_string, register_uid large_string, inquiry_day timestamp[us], inquiry_pdf_page int64, inquiry_duplicate bool, register_day timestamp[us], register_pdf_page int64, register_duplicate bool, difference_days int64, multiple_inquiries bool, scan_day_conflict bool, confirmed_identity bool`

**S064** · `record_uid large_string, reference_id large_string, difference_days int64, same_cause bool, identity_confirmed bool, causal_eligible bool`

**S065** · `record_uid large_string, source_id large_string, record_sha256 large_string, ia_details_url large_string, source_pdf_sha256 large_string, incident_date_precision large_string, verification_status large_string, cause_harmonized large_string, vessel_name_raw large_string, lighthouses_mentioned_count int64, series large_string, page int64, page_end int64, year int64, loss_day timestamp[us], hearing_day timestamp[ns], hearing_precedes_loss bool, duplicate_of string, year_source large_string, quality_review bool, duplicate bool, clock_role string, stranding_clock string, light_text string, visibility_text string, has_printed_coordinates bool, causal_eligible bool`

**S066** · `JSON · gate, scans, hearing_before_loss, ns_pairs, ns_exact_day, investigations, register_rows, linked, distinct_register_links, day_comparable, day_conflicts, duplicated_rows, clock_strandings, printed_pairs, linked_with_printed_coordinates, clocks_with_date, human_review, causal_eligible, inputs, outputs`

**S067** · `site_id large_string, status large_string, signed_m double, east_m double, north_m double, year int64, source large_string`

**S068** · `kind large_string, name large_string, country large_string, lat double, lon double, p571 double, dissolution_claim bool, years_land int64, years_boundary int64, direction_r double, series_ok bool, shift_m double, sen_m_yr double, recent_m double, lc2025_m double, lc2025_status large_string, lc2021_m double, lc2021_status large_string, wc21_m double, wc21_status large_string, lc2020_m double, lc2020_status large_string, wc20_m double, wc20_status large_string, event large_string, event_year int64, event_conflict bool, dem_status large_string, dsm_m double, slope_deg double, zero_posts double, tide_km double, tide_lat double, tide_lon double, tide_usable bool, spring_proxy_m double, wave_km double, wave_lat double, wave_lon double, wave_n int64, wave_usable bool, hs_median_m double, hs_p95_m double, hs_p99_m double, hs_max_m double, gshhg_vertex_km double, another_site_30m bool, pilot bool, followup bool, scene_n int64, scene_land_n int64, scene_land_years int64, matched_n int64, matched_shift_m double, line_valid_n int64, line_pairs int64, line_shift_m double, scene_med_m double, scene_iqr_m double, near_sea bool, paired_land bool, agreement_m double, screen_ok bool, shift_floor_m double, approach_flag bool, review_count int8, station_offset_max_m double, check_position bool, site_id large_string`

**S069** · `site_id large_string, entity_id string, station_id large_string, representative bool, resolution large_string`

**S070** · `JSON · all, annual_rows, buoys, followup, followup_windows, p571_proxy, pilot, raw_land_2years_before_followup, scene_count, scene_status, scene_year, scenes_with_tide, sensitivity, tides, transects, unique_scene_ids, wikidata`

**S071** · `site_id large_string, utc large_string, scene large_string, year int64, collection large_string, green_negative double, valid_fraction double, status large_string, minus_m double, plus_m double, signed_m double, east_m double, north_m double, line_n double, line_m double, line_minus_m double, line_plus_m double, tide_m double`

**S072** · `id large_string, site_id large_string, class large_string, lat double, lon double, meters double, check_link bool`

**S073** · `site_id large_string, aid_id large_string, offset_m double, original_sen double, original_shift double, statuses list<element: string>, alternative_m list<element: double>, alternative_ok bool, alternative_sen double, alternative_shift double`

**S074** · `site_id large_string, rank int64, uid large_string, compartment large_string, distance_m double, quality large_string, long_term double, excluded_years list<element: int64>, offsets_m list<element: double>`

**S075** · `JSON · source, attribution, calibrated, gate, baseline, years, anchor_sites, max_grid_correction_m, returned, primary_radius_m, tests, posthoc, inputs, outputs`

**S076** · `site_id large_string, radius_m int64, grid_correction_m double, check_position bool, review_count int8, approach_flag bool, points int64, good_points int64, status large_string, compartment large_string, long_term double, n_years int8, years list<element: int64>, sentinel_m list<element: double>, landsat_offset_m list<element: double>, sentinel_sen double, landsat_sen double, sentinel_shift double, landsat_shift double`

**S077** · `site_id large_string, status large_string, tile_sha256 large_string, valid_fraction double, elevation_m_odn double, grid_angle_deg double, break_6_m double, break_8_m double, break_12_m double, historical_or_structural_risk bool`

**S078** · `JSON · sites, status, scenarios, sensitivity, calibrated, inputs, source, outputs`

**S079** · `site_id large_string, scenario large_string, polygon_gap_m double, ring_hits int64, inside bool`

**S080** · `JSON · gate, source, schema, initial_is_first_light, admission_changed, nga, markers, towers, initial_known, current_known, later_structure, matched, p571_comparable, p571_initial, p571_current, subset, all_markers, lighthouse_only, inputs`

**S081** · `qid large_string, sha1 large_string, material large_string, site large_string, condition large_string, form large_string, scored bool`

**S082** · `census_id large_string, name large_string, lat double, lon double, optic large_string, lamp_m double, night_km double, year int64, observation_id large_string, shared_coordinates bool, status large_string, grid_id large_string, source_dsm_m double, radial_sha256 large_string, open_km2 double, shadow_km2 double, historical_exposure_verified bool`

**S083** · `JSON · method, terrain, roster, sha256, codebook_sha256, ocean, radius_m, step_m, eye_m, k, status, historical_exposure_verified, known_sectors, allard_inferred, counts, unique_inputs, computed_grids`

**S084** · `JSON · features, vertices, pmtiles_maxzoom, extent, display_grid_m, zooms, pmtiles_fragments, pmtiles_invalid_fragments, pmtiles_missing_ids`

**S085** · `fid_opt large_string, light_id large_string, kind large_string, visibility_nm int64, colour large_string, geodesic_km2 double, cell_km2 double, geometry binary`

**S086** · `id large_string, source large_string, name large_string, lat double, lon double, construction_record double, lit_by double, original_id large_string, m double, gap double, entity_id large_string, similarity double, pass_link bool, row_id large_string, from_exclusive double, to_inclusive double, station_id large_string`

**S087** · `id large_string, source large_string, name large_string, lat double, lon double, construction_record double, lit_by double, original_id large_string`

**S088** · `number large_string, name_ja large_string, candidate_station_id large_string, candidate_entities list<element: string>, decision large_string, lighting_label large_string, lighting_date large_string, source_url large_string, source_pdf_page int16, raw_sha256 large_string, review_url large_string, earlier_service_url large_string, earlier_service_sha256 large_string, review_sha256 large_string, evidence_sha256 large_string, in_history_page_6 bool, history_url large_string, history_sha256 large_string, license large_string, license_url large_string, treatment_eligible bool`

**S089** · `order large_string, manufacturer large_string, n_inventory_records int64`

**S090** · `source large_string, source_id large_string, name large_string, lat double, lon double, country large_string, year_first_lit int64, year_tower_built int64, year_fresnel_upgrade int64, license large_string, url large_string, year_first_construction int64, year_lens_made int64, year_lens_mention int64, year_station_candidate int64, conversion_evidence_line int64, date_semantics large_string, station_type large_string, status large_string, adm_id large_string, national_id large_string, region large_string, focal_height_m double, tower_height_m double, nominal_range_nm double, light_characteristic large_string, fresnel_order large_string, optic_type large_string, structure_desc large_string, raw_units_note large_string, raw_file large_string, raw_sha256 large_string, meters double, second_margin_m double, nearest_station_id large_string, similarity double, pass_link bool, station_id large_string, p729_candidate int16, p571 int16`

**S091** · `JSON · url, sha256, main, former_candidates, date_count, matched_nrhp, with_qid, differ_established, established_and_tower_differ, p571_tower, hatteras`

**S092** · `inventory_id large_string, region large_string, pdf_page int64, name large_string, year_site_candidate int16, year_last_tower_candidate int16, ocr_line large_string`

**S093** · `inventory_id large_string, pdf_page int64, region large_string, name large_string, multiple bool, station_raw large_string, tower_raw large_string, original_optic_raw large_string, year_station_established int16, year_tower_built int16, year_original_optic int16, tower_height_m double, material large_string, shape large_string, markings large_string`

**S094** · `inventory_id large_string, pdf_page int64, region string, name large_string, multiple bool, station_raw large_string, tower_raw large_string, original_optic_raw large_string, year_station_established int16, year_tower_built int16, year_original_optic int16, tower_height_m double, material large_string, shape large_string, markings large_string, key string, source_id large_string, lat double, lon double, entity_id large_string, m double, similarity double, catalog_name large_string, p571 int16, same_name bool`

**S095** · `row_id large_string, from_exclusive int64, to_inclusive int64`

**S096** · `reference_id large_string, station_id large_string, rank int64, position_uncertainty_m_est double, upper_m double, lower_m double, inside_if_radius_holds bool`

**S097** · `reference_id large_string, loss_year int64, source_url large_string, license large_string, raw_sha256 large_string, ref_gazetteer_source large_string, ref_gazetteer_license large_string, cause_harmonized large_string, has_fog_mention bool, is_night_mentioned bool, casualty_position_basis large_string, position_uncertainty_m_est double, uncertainty_tier large_string, coincident bool, causal_eligible bool, position_observed bool`

**S098** · `JSON · inputs, outputs, grids, records, quarantined, retained, coincident, radius_nm, pairs, n_near, inner, probes, robust, robust_references, robust_by_state, robust_night, publishable, estimate`

**S099** · `reference_id large_string, station_id large_string, light_id large_string, modern_state large_string, modern_colour large_string, stable_terrain bool, stable_sector bool, modern_n_open int64, modern_n_shadow int64, visible_clear bool, stable_clear bool, all_in_clear_sector bool, visible_haze bool, stable_haze bool, visible_fog bool, stable_fog bool, historical_exposure bool, rank int64, position_uncertainty_m_est double, upper_m double, lower_m double, inside_if_radius_holds bool, robust_probe bool`

**S100** · `episode_id large_string, record_uid large_string, place large_string, event_date_iso large_string, event_time_local large_string, time_precision large_string, light large_string, visibility large_string, causal_eligible bool, reference large_string, scope large_string, gazetteer_id large_string, reference_country_code large_string, reference_lat double, reference_lon double, reference_feature_code large_string, position_observed bool, historical_exposure bool, source_credit large_string, solar_30min_min_deg double, solar_30min_max_deg double, solar_30min large_string, solar_60min_min_deg double, solar_60min_max_deg double, solar_60min large_string, solar_90min_min_deg double, solar_90min_max_deg double, solar_90min large_string`

**S101** · `review_reason large_string, episode_id large_string, loss_uid large_string, name_score double, has_valid_coords bool, identity_confirmed bool, causal_eligible bool`

**S102** · `record_uid large_string, reviewed int64, primary_stranding large_string, event_date_iso large_string, event_time_local large_string, light large_string, visibility large_string, place large_string, scan_page int64, evidence_pages large_string, time_precision large_string, duplicate_of large_string, event_kind large_string, evidence_sha256 large_string, review_type large_string, primary_record bool, causal_eligible bool, pilot bool, volume_sha256 large_string, evaluation bool`

**S103** · `JSON · gate, causal_eligible, model, prompt_sha256, discarded_pilots, comparison, records, judgments, unique_volumes, chronology_review, clock_flags, literal_all_five, counts, inputs, assets`

**S104** · `record_uid large_string, record_sha256 large_string, source_id large_string, source_url large_string, source_file_sha256 large_string, rights_class large_string, series large_string, page_start int64, page_end int64, vessel_name_raw large_string, official_inquiry_no large_string, loss_date_ocr large_string, incident_date_precision large_string, hearing_date_ocr large_string, dedup_cluster_size int64, cause_harmonized large_string, verification_status large_string, has_printed_location_or_coords bool, has_printed_coords bool, clock_detected bool, light_detected bool, weather_detected bool, overlap_existing_maritime_flag bool, overlap_existing_archives_flag bool, review_chronology bool, clock_misattributed bool, clock_interval bool, weather_from_prior_message bool, coordinate_suspect bool, causal_eligible bool`

**S105** · `record_uid large_string, job large_string, pilot bool, text_sha256 large_string, field large_string, status large_string, start int64, end int64, quote_sha256 large_string, choices int64, logit_gap double, detected_term large_string, causal_eligible bool`

**S106** · `ship large_string, place large_string, event_date_iso large_string, event_time_local large_string, time_precision large_string, light large_string, visibility large_string, evidence_pages large_string, record_uid large_string, supplement_id large_string, evidence_sha256 large_string, review_type large_string, causal_eligible bool, volume_sha256 large_string`

**S107** · `station_id large_string, reference_id large_string, distance_m double, loss_year int64, cause_harmonized large_string, source_id large_string, position_uncertainty_m_est double, coincident bool, position_uncertainty_class large_string, is_night_mentioned bool, is_day_mentioned bool, has_fog_mention bool, stable_modern_state large_string, precise_modern bool, episode_year int16, claim_id large_string, episode large_string, relative_year int64, treatment_eligible bool`

**S108** · `JSON · stations_sha256, links_sha256, records, pairs, context_rows, screen, estimable, estimate, traffic_observed, historical_exposure_observed, reasons`

**S109** · `reference_id large_string, source_id large_string, source_name large_string, source_record_id large_string, source_url large_string, raw_sha256 large_string, license large_string, vessel_name large_string, loss_year int64, loss_month int64, loss_day int64, loss_date_precision large_string, cause_harmonized large_string, is_night_mentioned bool, is_day_mentioned bool, has_fog_mention bool, position_uncertainty_class large_string, position_uncertainty_m_est double, coincident bool, causal_eligible bool, decade int64, invalid_calendar_date bool, reported_loss_month int64, reported_loss_day int64`

**S110** · `light_id large_string, source_id large_string, decade int64, tolerance_m int64, open_reference large_string, shadow_reference large_string, difference_m double`

**S111** · `reference_id large_string, station_id large_string, light_id large_string, modern_state large_string, modern_colour large_string, light_distance_m double, stable_terrain bool, stable_sector bool, modern_n_open int64, modern_n_shadow int64, visible_clear bool, stable_clear bool, all_in_clear_sector bool, visible_haze bool, stable_haze bool, visible_fog bool, stable_fog bool, historical_exposure bool`

**S112** · `JSON · inputs, n, invalid_calendar_dates, usable_calendar_days, sources, day_mentions, night_mentions, fog_mentions, named_centroids, repeated_positions, nearby, radius_nm, loss_counts_by_radius_nm, linked_stations, grid_pairs, grids, states, open_or_shadow, stable_in_clear_sector, precise_unique_stable, matched_by_tolerance_m, matched_with_first_light, matched_with_lens, light_time_mention, by_time, verified_historical_exposure, publishable, estimate, outputs`

**S113** · `JSON · all_links_with_day, all_coincident_links, all_coincident_losses, all_coincident_with_vv, links_with_day, same_calendar_day, losses, pairs_moving, pairs_vv, pairs_ww, pairs_regime, historical_exposure, traffic_observed, estimate, comparison`

**S114** · `reference_id large_string, station_id large_string, distance_m double, rank int64, year_first_lit int16, year_fresnel_upgrade int16, possible_pure_retrofit bool, loss_year int64, event_time int64, lens_time int64`

**S115** · `claim_id large_string, station_id large_string, has_coordinates bool, episode_year int16, episode large_string, years int64, omit_pre int64, calendar_pre int16, calendar_post int16, reports_years_pre int64, vv_years_pre int64, moving_years_pre int64, moving_vv_years_pre int64, four_regimes_pre bool, loss_records_pre int64, joint_years_pre int64, reports_years_post int64, vv_years_post int64, moving_years_post int64, moving_vv_years_post int64, four_regimes_post bool, loss_records_post int64, joint_years_post int64, common_sources int64, joint_year_sources int64, precise_grounding_sources int64`

**S116** · `CSV · source_volume_id, fiscal_year, section, pdf_page, field, review_subtotal, read_subtotal, sum_body, summary_pdf_page, summary_table, annual_value, agrees_visual, agrees_total_ocr, agrees_body_ocr`

**S117** · `group string, source_volume_id string, pdf_page int64, fiscal_year int64, section string, period string, calendar_month string, is_total bool, is_month bool, is_undated bool, i int64, j int64, field string, scale int64, ocr_units int64, visual_units int64, exact bool, state string, flags list<element: string>, box list<element: int64>, column_review bool, heading_conflict bool`

**S118** · `CSV · group, source_volume_id, pdf_page, fiscal_year, section, column, field, has_undated_row, sum_12_months, sum_body, read_subtotal, review_subtotal, visual_sum_body, internal, printed, months_only_printed, subtotal_match, all_positions_match, visual_complete, visual_consistent, missing_body, internal_with_disagreement`

**S119** · `CSV · fiscal_year, start, end, status, print_year, source_volume_id, title_page, tables, excluded_scans`

**S120** · `JSON · schema_version, source, fiscal_year_end, catalog_snapshot, pdf_page_origin, cell_indices_origin, long_side_pixels, counts, annual_posthoc, external_run, frozen_utc, pyarrow, legacy_method, external_method, input_sha256, output_sha256`

**S121** · `JSON · external, FY1876, external_1876, FY1879, external_1879_1884, FY1880, FY1881, FY1882, FY1884, legacy, FY1888, legacy_development, FY1893, legacy_pilot, FY1896, FY1902, legacy_fresh`

**S122** · `group string, source_volume_id string, pdf_page int64, fiscal_year int64, section string, period string, calendar_month string, is_total bool, is_month bool, is_undated bool, legacy_group string, horizontal_check bool, visual_horizontal bool, vertical_checks int64, printed_checks int64, review_columns list<element: string>, mismatch_columns list<element: string>, number_of_fields int64, person_order_conflict bool, persons_1 int64, persons_2 int64, tonnage_damaged int64, total_loss int64, partial_loss int64, uncertain int64, no_damage int64, total int64, tonnage_lost decimal128(7, 2), crew int64, passengers int64, lives_lost int64, unverified_fields list<element: string>`

**S123** · `CSV · group, source_volume_id, pdf_page, fiscal_year, section, registration_error, raster_sha256_gray8, pages, columns, rows, positions, registration_failures, horizontal, visual_horizontal, all_checks, all_printed, all_cells, all_three, internal, printed, subtotal_match, months_only_printed, all_positions_match, visual_complete, visual_consistent, missing_body, internal_with_disagreement, missing, false_blank, known, known_correct, positive, positive_correct, blank, blank_correct, months, months_correct, undated, undated_correct`

**S124** · `fiscal_year int64, pdf_page int64, j int64, reader large_string, target large_string, expected double, computed double, printed_ok bool, direct_ok bool, internal_ok bool, scope large_string`

**S125** · `group large_string, source_volume_id large_string, pdf_page int64, fiscal_year int64, section large_string, period large_string, calendar_month large_string, is_total bool, is_month bool, is_undated bool, i int64, j int64, field large_string, scale int64, ocr_units double, visual_units double, exact bool, state large_string, flags list<element: string>, box list<element: int64>, column_review bool, heading_conflict bool, second_units double, third_units double, consensus double, agreed_units double, fused double, combined double`

**S126** · `JSON · visual_units, second_units, consensus, changed_positions, two_readers, whole_corpus_including_development, adjudication, inputs`

**S127** · `group large_string, source_volume_id large_string, pdf_page int64, fiscal_year int64, section large_string, period large_string, calendar_month large_string, is_total bool, is_month bool, is_undated bool, i int64, j int64, field large_string, scale int64, ocr_units double, visual_units double, exact bool, state large_string, flags list<element: string>, box list<element: int64>, column_review bool, heading_conflict bool, second_units double, third_units double, consensus double, offset int64, count int64, dotted bool, ink double, gradient double, vlm double, fused double`

**S128** · `entity_id large_string, pharos_name large_string, country large_string, pharos_cohort large_string, lat double, lon double, pharos_p571 int16, n_chronicles int64, n_sources int64, sources_list large_string, best_match_status large_string, open_redistribution_ok bool, year_first_lit int16, year_first_lit_agreement large_string, year_first_lit_sources large_string, year_subsequent_tower_latest int16, subsequent_tower_years_all large_string, has_subsequent_tower bool, year_fresnel_first_installed int16, year_fresnel_upgrade int16, fresnel_install_type large_string, fresnel_order_first large_string, fresnel_agreement large_string, co_new_tower_at_fresnel bool, co_height_change_at_fresnel bool, co_relocation_at_fresnel bool, co_fog_signal_at_fresnel bool, co_fuel_change_at_fresnel bool, co_characteristic_change_at_fresnel bool, pure_fresnel_conversion_candidate bool, p571_minus_first_lit int16, p571_later_than_first_lit bool, p571_equals_subsequent_tower bool, source_urls large_string, station_id large_string`

**S129** · `reference_id large_string, station_id large_string, light_id large_string, modern_grid large_string, colour large_string, light_distance_m double, fresnel_claims large_string, historical_exposure null, modern_clear bool, modern_haze bool, modern_fog bool`

**S130** · `reference_id large_string, station_id large_string, kind large_string, distance_m double, azimuth_deg double, rank int64`

**S131** · `reference_id large_string, same_name_ids int32, spatial_candidate bool, kind large_string, source_volume_id large_string, pdf_page int64, printed_page large_string, event_year double, target_year large_string, label large_string, lat double, lon double, match_method large_string, matched_gazetteer_id large_string, matched_feature_code large_string, same_page_position bool, printed_last_number double, sum_preceding_numbers double, raw_location_asserted bool, causal_eligible bool`

**S132** · `JSON · radius_nm, reference_types, spatial_candidates, references_linked, pairs, stations, grid_pairs, grid_states, grid_pairs_with_retrofit_candidate, historical_exposures, open_event_candidates, sha256`

**S133** · `CSV · group, source_volume_id, pdf_page, fiscal_year, section, method, field, column, sum_12_months, read_subtotal, review_subtotal, internal, printed, subtotal_match, all_13_match`

**S134** · `JSON · development, pilot, fresh`

**S135** · `group large_string, source_volume_id large_string, pdf_page int64, fiscal_year int64, section large_string, period large_string, is_total bool, person_order_conflict bool, persons_1 int64, persons_2 int64, horizontal_check bool, vertical_checks int64, printed_checks int64, review_columns list<element: string>, unverified_fields list<element: string>, total_loss int64, partial_loss int64, uncertain int64, no_damage int64, total int64, tonnage_lost int64, tonnage_damaged int64, crew int64, passengers int64, lives_lost int64`

**S136** · `JSON · model, jobs, renders, unique_pages, sources, iberia_pages, locator_hits, reviewed_blank, locator_eligible, stops, survey`

**S137** · `volume large_string, page int64, start int64, term large_string, source_result large_string`

**S138** · `JSON · pred, frozen, expanded`

**S139** · `JSON · resolution, additional_candidates, with_name, unnamed, near_osm_pair, license`

**S140** · `JSON · attribution, license, source, conflicts_between_queries`

**S141** · `osm_id large_string, wikidata large_string, distance_m double`

**S142** · `JSON · gate, inputs, all_rows, no_qid, repeated_ids, without_overlap, without_overlap_no_qid`

**S143** · `osm_id large_string, lat double, lon double, name large_string, wikidata large_string, kind large_string, tower bool, queries list<element: string>, tags large_string`

**S144** · `JSON · attribution, license, url, source_sha256, details_sha256, published, exclusions, compared, exact, mentions_nga, mean, median, rotation_control, matched_request_sha256, all_published, missing_admiralty, by_source`

**S145** · `light_id large_string, osm_id large_string, metres double, source_mentions_nga bool, agreement double, rotated double`

**S146** · `osm_id large_string, lat double, lon double, name large_string, wikidata large_string, kind large_string, tower bool, queries list<element: string>, tags large_string, j int64, m double, gap double, entity_id large_string, similarity double, pass_link bool, resolution large_string, nearest_id large_string, added_id large_string`

**S147** · `JSON · overlap, with_fixed_negatives, light_vs_floating, without_qid, with_qid, without_weak_label, by_source, by_class`

**S148** · `light_id large_string, station_id large_string, osm_id large_string, scope large_string, kind large_string, name large_string, lat double, lon double, ref large_string, reason large_string, remarks large_string, characteristic large_string, range_raw large_string, range_nm double, focal_m double, sectors large_string, job large_string, shard large_string, status large_string, features double, ground_m double, samples double, kernel_ms double, unobstructed double, shadow double, beyond_horizon double, n_az double, radius_m double`

**S149** · `JSON · attribution, license, url, source_sha256, considered, status, scope, sectors`

**S150** · `JSON · inputs, output, rows, references, source, method, clock_sensitivity, verified_positions, eligible`

**S151** · `volume large_string, pdf_page int64, line int64, sha256 large_string, scan_readable int64, single_stranding_verified int64, date_within_fy int64, event_time_verified int64, event_light_category large_string, event_visibility_verified int64, event_visibility_category large_string, location_basis large_string, transcript_issue large_string, overlap_within_38 int64, explicit_stratum bool, causal_eligible bool, review_source large_string, basis large_string, printed_date_reading large_string, reported_clock large_string, place_note large_string, gazetteer_id string, country_code large_string, feature_code large_string, reference_lat double, reference_lon double, position_observed bool, historical_exposure bool, source_credit large_string, solar_30min_min_deg double, solar_30min_max_deg double, solar_30min large_string, solar_60min_min_deg double, solar_60min_max_deg double, solar_60min large_string, solar_90min_min_deg double, solar_90min_max_deg double, solar_90min large_string`

**S152** · `volume large_string, pdf_page int64, line int64, sha256 large_string, text large_string, word_count int64, max_run int64, aligned_share double, event bool, light bool, visibility bool, review bool, causal_eligible bool`

**S153** · `JSON · eligible_pages, read_pages, volumes, lines, supported, joint, visual_review, review_sha256, causal_eligible, sha256`

**S154** · `volume large_string, pdf_page int64, line int64, sha256 large_string, scan_readable int64, single_stranding_verified int64, date_within_fy int64, event_time_verified int64, event_light_category large_string, event_visibility_verified int64, event_visibility_category large_string, location_basis large_string, transcript_issue large_string, overlap_within_38 int64, explicit_stratum bool, causal_eligible bool, review_source large_string`

**S155** · `sha1 large_string, station_id large_string, qid large_string, Artist large_string, Credit large_string, Attribution large_string, LicenseShortName large_string, LicenseUrl large_string, UsageTerms large_string, descriptionurl large_string, url large_string, title large_string, record_id large_string, anchor_basis large_string, height_anchor_mm double, physical_width_known bool, orthographic bool, basis_note large_string, changes large_string, thumb_sha256 large_string, mask_sha256 large_string, job large_string, review large_string, status large_string, score double, quality double, height_px int64, width_px int64, apparent_ratio double, xy_height_units list<element: list<element: double>>`

**S156** · `JSON · inputs, counts, screened, admitted, holdout, controls, models, prompt, conditional_reviews, n_reviewed, withheld_without_review, sha256, unverified`

**S157** · `JSON · doi, outcome, inputs, results`

**S158** · `JSON · casualty_rows, descriptive_ranges, designs, inputs_sha256, layers, origin, outputs_sha256, publishable, selected_passages, uslss_covers, uslss_near_duplicates`

**S159** · `source int16, deck int16, reports int64, moving int64, stationary int64, moving_vv int64, vv_valid int64, ww_valid int64, fog_code int64`

**S160** · `station_id large_string, year int16, reports int64, moving int64, stationary int64, moving_vv int64, inside_rounding int64, vv_valid int64, ww_valid int64, fog_code int64, low_vv int64, high_vv int64, daylight int64, night int64, bright_day int64, bright_night int64, fog_day int64, fog_night int64, observed_dates int64, months int64`

**S161** · `JSON · license, inputs_sha256, original, moving_vv_relaxed, archives, hashes, individual, stations, station_years, station_days, pairs, traffic_observed, historical_treatment, windows, local_days_sha256`

**S162** · `reference_id large_string, census_id large_string, loss_year int64, earlier int16, later int16, states large_string, diagnostic large_string, license large_string, treatment_eligible bool`

**S163** · `reference_id large_string, loss_year int64, nearby_records int64, nearby_points int64, open_points int64, shadow_points int64, shadow_with_other_open int64, outside_period bool, not_classified_records int64, census_year bool, license large_string, treatment_eligible bool`

**S164** · `observation_id large_string, census_id large_string, year int64, reference_id large_string, loss_year int64, distance_m double, position_radius_m double, status large_string, centre large_string, probes int64, agree int64, stable bool, direct large_string, low_eye large_string, high_eye large_string, bearing_stable bool, license large_string, treatment_eligible bool`

**S165** · `JSON · license, credit, observed_historical_exposure, estimate, losses, nearby_losses, pairs, scenarios, assessed, centre_matches_direct, all_scenarios, states, stable, temporal, losses_with_comparison, losses_in_shadow, losses_with_both, roster_sha256, source_sha256`

**S166** · `JSON · stations_sha256, links_sha256, raw_pool_sha256, grid_count, excluded, records, pairs, context_rows, screen, estimable, estimate, traffic_observed, historical_exposure_observed, reasons`

**S167** · `reference_id large_string, source_id large_string, source_name large_string, source_record_id large_string, source_url large_string, raw_sha256 large_string, license large_string, loss_year int64, loss_month int64, loss_day int64, loss_date_precision large_string, cause_harmonized large_string, is_night_mentioned bool, is_day_mentioned bool, has_fog_mention bool, position_uncertainty_class large_string, position_uncertainty_m_est double, coincident bool, causal_eligible bool`

**S168** · `reference_id large_string, station_id large_string, distance_m double, rank int64`

**S169** · `volume large_string, left_page int64, side int64, pdf_page int64, line int64, job large_string, ocr_sha256 large_string, text large_string, ended bool, number large_string, parsed bool, name large_string, latitude large_string, longitude large_string, miles large_string, appearance large_string, light_ft large_string, building_ft large_string, years large_string, apparatus large_string`

**S170** · `volume large_string, left_page int64, number large_string, line_left int64, name large_string, latitude large_string, longitude large_string, miles large_string, line_right int64, appearance large_string, light_ft large_string, building_ft large_string, years large_string, apparatus large_string, year_field large_string, printed_year_tokens list<element: string>, lat double, lon double, candidate_station_id large_string, approx_distance_m double, causal_eligible bool, light_ft_first large_string, building_ft_first large_string, years_first large_string, apparatus_first large_string, repeated bool, light_ft_confirmed bool, building_ft_confirmed bool, years_confirmed bool, apparatus_confirmed bool`

**S171** · `JSON · pages, renders, complete, lines, parsed, pairs, first_pass_pairs, by_book, possible_coordinates, candidate_station_links, repeated, agreements, validation, sha256, causal_eligible`

**S172** · `volume large_string, left_page int64, number large_string, light_ft_reference large_string, building_ft_reference large_string, years_reference large_string, split large_string, line_left double, name large_string, latitude large_string, longitude large_string, miles large_string, line_right double, appearance large_string, light_ft large_string, building_ft large_string, years large_string, apparatus large_string, year_field large_string, printed_year_tokens list<element: string>, lat double, lon double, candidate_station_id large_string, approx_distance_m double, causal_eligible bool, _merge dictionary<values=string, indices=int8, ordered=0>, matched bool, light_ft_exact bool, building_ft_exact bool, years_exact bool, legible_years bool, years_sequence bool, method large_string, light_ft_first large_string, building_ft_first large_string, years_first large_string, apparatus_first large_string, repeated bool, light_ft_confirmed bool, building_ft_confirmed bool, years_confirmed bool, apparatus_confirmed bool`

**S173** · `JSON · inputs, sha256, model, threshold, features, gate, provider, external, external_25m`

**S174** · `id large_string, record_id large_string, qid large_string, admitted bool, structure_only_prob double, structure_only bool, context_prob double, context bool, no_qid_prob double, no_qid bool, held_out_provider bool`

**S175** · `JSON · gate, inputs, spatial_support, coverage, mixed_class_sources, without_weak_training_label, without_lighthouse_leading_role, lighthouses_also_used_for_leading, without_earlier_nz_chronicles`

**S176** · `m double, gap double, source large_string, source_id large_string, country large_string, station_type large_string, positive bool, id large_string, qid large_string, core bool, extended bool, pred bool, weak_label int64, seen bool`

**S177** · `JSON · inputs, radii, status, mixed_ibge_group_as_positive, full_control_sha256, rows_local_only, pairs_sha256`

**S178** · `JSON · inputs, gate, seed, replicates, cutoff, thresholds_m, radii, holdout_requested, models, admission_audit, scores_sha256`

**S179** · `id large_string, record_id large_string, admitted bool, held_out_provider bool, role_full double, role_score double, role bool, anonymous_full double, anonymous_score double, anonymous bool, proposed bool, source large_string, separation_m double, reverse_gap_m double, reference_type large_string, reference_id large_string, crossfit_positive bool, port_sensitivity bool`

**S180** · `JSON · inputs, scores_sha256, positive, negative, coefficients, intercept, all, without_qid, by_provider, terms, code_sha256, gate`

**S181** · `id large_string, record_id large_string, score double, evaluation large_string, source_class large_string, source large_string, source_id large_string, separation_m double, recheck bool, guarded bool`

**S182** · `USAorder int64, LRR double, LCI90 double, DateRange large_string, BIAS_appli large_string, State large_string, PubLink large_string, site_id string, gap_m double, axis_gap_deg double`

**S183** · `JSON · doi, source, inputs, code, transects, series, links, matched_transects, primary_m, max_degrees, min_transects, radii, posthoc, calibrated, outputs`

**S184** · `site_id large_string, transects int64, min_gap_m double, long_rate_m_yr double, retreat_share double, advance_share double, last_year int64, lat double, lon double, sen_m_yr double, review_count int8, shift_m double, check_position bool, east_m double, north_m double, zone int64, cell_x int64, cell_y int64, radius_m int64, nonoverlap bool`

**S185** · `source_id large_string, lamp_id int64, role large_string, mode large_string, height_m double, fixed_cd double, effective_cd double, published_nm double, expression large_string, rhythm large_string, timing large_string, phases_ms large_string, period_ms int32, predicted_100_cd double, predicted_200_cd double, allard_nm double`

**S186** · `JSON · rows, timing, all_lamps, by_signal, source_sha256`

**S187** · `source large_string, source_id large_string, name large_string, lat double, lon double, country large_string, station_type large_string, status large_string, adm_id null, national_id large_string, focal_height_m double, tower_height_m double, nominal_range_nm double, light_characteristic large_string, all_characteristics large_string, sector_count int64, sectors_json large_string, has_fog_signal bool, has_racon bool, structure_desc large_string, year_reference_raw large_string, date_semantics large_string, vintage_date large_string, license large_string, license_tier large_string, url large_string, raw_file large_string, raw_sha256 large_string`

**S188** · `JSON · generated_utc, new_catalogs_rows, new_sectors_rows, by_source`

**S189** · `source large_string, source_id large_string, sector_idx int64, start_deg double, end_deg double, color large_string, range_nm double, characteristic large_string, license_tier large_string`

**S190** · `JSON · source, years, qualified_weather_stations, locations, within_km, sha256`

**S191** · `station_id large_string, weather_km double, station large_string`

**S192** · `station large_string, lat double, lon double, elevation_m double, days int64, fog_reports int64, mean_le_1nm int64, mean_le_5nm int64, years int64, month_days list<element: int64>, month_fog_reports list<element: int64>, month_mean_le_5nm list<element: int64>, fog_reports_per_100_days double, low_visibility_day_pct double`

**S193** · `record_id large_string, source large_string, kind large_string, timing large_string, signature large_string, audio large_string, racon large_string`

**S194** · `label large_string, footnote large_string, site large_string, character_group large_string, lenticular_mark double, sea_height_m double, millas double, annual_cost_reales double, qualification large_string, observed_status_year int64, operating_claim bool, source_url large_string, attribution large_string, pdf_page int64, printed_page int64, row int64, pdf_sha256 large_string, table_sha256 large_string, basis large_string`

**S195** · `JSON · lista`

**S196** · `label large_string, source_year_from int64, source_year_to int64, submerged_m double, base_lantern_above_water_m double, height_m double, diam_base_m double, diam_tide_m double, diam_tower_base_m double, diam_shaft_top_m double, wall_start_m double, wall_top_m double, door_m double, tower_reales double, lamp_reales double, total_reales double, height_residual_mm int64, height_mm int64, diam_base_mm int32, diam_tide_mm int32, diam_tower_base_mm int32, diam_shaft_top_mm int32, source_url large_string, attribution large_string, pdf_page int64, printed_page int64, row int64, pdf_sha256 large_string, table_sha256 large_string, basis large_string`

**S197** · `record_id large_string, light_id large_string, entity_id string, range_nm double, lat double, lon double, focal_m double, station_id large_string, reason large_string, sectors large_string, job large_string, shard large_string, status large_string, features double, ground_m double, samples double, kernel_ms double, unobstructed double, shadow double, beyond_horizon double, n_az double, radius_m double`

**S198** · `JSON · batch_sha256, directional_vetoes, ids, report, sha256`

**S199** · `fid_opt large_string, light_id large_string, kind large_string, colour large_string, visibility_nm int64, geodesic_km2 double, cell_km2 double, geometry binary`

**S200** · `JSON · batch_sha256, ids, report, sha256`
