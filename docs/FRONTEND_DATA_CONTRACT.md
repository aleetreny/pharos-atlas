# PharosAtlas · Contrato de datos del backend

**Corte experimental 0.5.2.** El paquete local vive en `data/processed/release/`. Su estado de publicación es `release_ready=false`. Las salidas son para evaluación histórica. No sirven para navegación, diagnóstico de seguridad ni predicción de daños a una propiedad. El análisis causal está bloqueado. Antes de publicar hacen falta la revisión de atribuciones y permisos, la validación de identidades y las comprobaciones científicas detalladas en [la auditoría de cierre](../research/audits/FINAL_COMPLETENESS_AUDIT.md).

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

Para mostrar el primer encendido o la reconversión, unir por `year_first_lit_claim_id` o `year_fresnel_upgrade_claim_id` y comprobar `station_id`, `event_type` y año. Una estación puede tener varios testimonios para el mismo episodio. `event_claims` conserva también candidatos sin fecha proyectada. `event_precision='day'` permite usar `exhibition_date` en formato ISO. Si el día falta, presentar el año sin completar mes ni día. `raw_sha256` identifica el documento local cuando está disponible y `evidence_sha256` la evidencia normalizada según el [protocolo](../research/episodes.md). `raw_scope='indexed_excerpt'` identifica extractos indexados, con comprobación pendiente del original completo. `census_id` remite a F-LAN. La ausencia de `co_intervention_flags` no descarta otras obras simultáneas. `treatment_eligible` sigue en falso. Los recuentos de contraste con P571 están en `global/projection.json`, dentro de `dates.inception_audit`.

Los cambios `catadioptric_change`, `lens_change`, `predecessor_optic`, `multiple_towers_optic`, `fresnel_installation` y `fresnel_new_tower` quedan fuera de `year_fresnel_upgrade`. `prior_optic_basis` señala evidencia estadounidense de un aparato previo sin necesidad de conocer el primer año del servicio. `source_pdf_page` identifica la página PDF desde uno para los nuevos escaneos federales. Conservar las condiciones que acompañan a cada registro. Los créditos de terceros identificados en el corte anterior se excluyeron del núcleo y de la evidencia de material de `fabric`. Los años de `nearby/dated_claims.parquet` siguen como hipótesis de investigación local sin autorización de redistribución.

`catalog_light_candidates` aplica los vetos documentales y de dirección. Una entrada solo indica evidencia a fecha del boletín. `present_day_claim_allowed` es falso en toda la entrega. `global/vintage.parquet` permite investigar discrepancias. Mantener `review_identity`, `possible_extinction`, `optical_match_only` y `unverified` separados de una confirmación de actividad. Las candidatas `stratum=fixed_tower_review` carecen de identidad aceptada y están fuera de las vistas de estación. Los clasificadores de `separate/transfer/` son diagnósticos.

### Disponibilidad por estación

`station_assets` y `global/station_assets.parquet` resumen la cobertura sin duplicar por color, época ni señal. Filtrar `count_default` para recuentos y además `has_coordinates` para el mapa. `main_lights`, `playable_lights` y `mapped_lights` cuentan luces principales, reproducibles y con área en algún escenario. `example_light_id` identifica la primera clave ordenada que combina programa reproducible y superficie visible con 1, 5 y 20 millas en esa misma luz. Admite duraciones ilustrativas. `listed_example_light_id` exige también una referencia de `catalog_light_candidates` y descarta duraciones o periodos supuestos. Puede seleccionar otra luz. Ninguna acredita vigencia actual.

`embedding_row` permite recuperar el vector de la foto candidata y vale nulo si falta. Los tres indicadores `dated_*` comprueban presencia de una fecha en la estación. La coexistencia de una fecha, una señal y una imagen no establece que pertenezcan a la misma torre histórica.

## Señales ópticas y acústicas

`signals.parquet` tiene una fila por señal procesada. `signature` y `audio` son cadenas JSON anulables. Para una luz, `code`, `groups`, `colors`, `letter`, `count`, `alternating` y `period_ms` describen el ritmo. Cada elemento de `steps` contiene encendida, duración en milisegundos y color forzado o nulo. Un color nulo remite al sector o color único compatible. No alternar automáticamente una lista de sectores. Si existe `levels`, conservar el fondo fijo entre picos. La fase absoluta en el tiempo queda desconocida.

| Valor de `timing` | Interpretación |
|---|---|
| `published` | Duraciones publicadas que cuadran con el ciclo |
| `published_repeated` | Primer ciclo completo tras comprobar repetición en la fuente |
| `constant` | Encendida con duración nula y sin reinicio |
| `equal_halves` | Isofase dividida en mitades |
| `assumed_period`, `assumed_widths` | Representación ilustrativa. Identificar siempre el supuesto |
| `insufficient`, `timing_conflict`, nulo o lista vacía | Abstenerse de reproducir |

En audio, reproducir únicamente ciclos con `timing=published`, `period_ms` positivo y suma coincidente en `on_off_ms`, empezando con sonido. `emitter` conserva el emisor y `count` el número de señales. `waveform` y `synthesized` indican síntesis ilustrativa. `pitch_hz` puede faltar. Una indicación RACON pertenece a radio y no genera audio.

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

## Enciclopedia y material visual

- `structures` conserva por `record_id` la lectura del LLM y el control léxico de base, patrón y forma. Las bases `corroborated`, `lexical_only` y `abstain` distinguen el origen. La altura de torre en metros no sustituye la cota de la lámpara. Los rasgos no observables se conservan como `unknown`. `global/ontology.json` da los vocabularios. `fabric` y `design_claims` contienen evidencia documental y declaraciones independientes de Wikidata.
- `hybrid/media_coverage.json` distingue asociaciones P18 y P373, archivos únicos, miniaturas descargadas y QID cubiertos. Solo se recorren archivos directos de cada categoría. `dated_alternatives` registra por separado la selección previa del modelo y los vetos visuales del lote de estaciones fechadas sin foto. La muestra se eligió por disponibilidad y no estima la precisión global. El SHA-1 identifica al original en Commons. El SHA-256 local verifica el contenido concreto de la miniatura. Una categoría no identifica por sí sola el edificio fotografiado.
- Las predicciones de `separate/transfer/contextual.parquet` sirven para el contraste de proveedores. La clave es la ayuda hidrográfica `id`. `held_out_provider` separa las puntuaciones con el proveedor excluido del ajuste de las extrapoladas. `contextual.json` contiene resultados agregados de reserva.
- La vista `station_images` y la tabla `heroes` contienen como máximo una candidata por estación. `shortlist` conserva hasta tres imágenes por estación, con `image_rank` consecutivo desde 1 tras los vetos. `category_only` indica un vínculo débil por categoría. `chromatic` es un filtro automático. `reviewed` señala la pertenencia a las 900 lecturas detalladas. `before_gallery` registra la admisión previa a la inspección de miniaturas. `gallery_decision=no_obvious_defect` indica que este control editorial por IA no detectó un defecto evidente. No acredita identidad, actualidad ni revisión humana. La ausencia de una candidata no implica ausencia de material. El paquete no contiene las fotografías binarias.
- `hybrid/dinov2.npy` contiene vectores normalizados de 1.024 componentes en orden `embedding_row` desde cero. Usar el tipo de la cabecera NPY y no ordenar por QID antes de indexar. `embedding_row` solo es estable dentro del mismo manifiesto. Cargar siempre la matriz, la tabla de fotos y los vecinos de la misma versión. `neighbors` tiene 10 vecinos por QID, rango 1 a 10 y similitud coseno descendente. La similitud fotográfica también responde al entorno y encuadre. No atribuir identidad de autor o diseño por proximidad.
- `details.scored` indica ejecución. `has_adjudication` indica al menos un atributo con acuerdo entre el VLM y una lectura de imagen por agente. Los valores del VLM previos al filtro están en `separate/experimental/`. No publicar color, estilo ni conservación a partir de una conjetura visual. Los diagnósticos de rendimiento en `hybrid/` distinguen ajuste, validación y adjudicación.
- `hybrid/regional_comparison.csv` contrasta atributos contra la referencia textual. En `llm_vs_vlm`, izquierda y derecha corresponden al LLM y al VLM originales con agrupación por país. En `policy_vs_llm`, corresponden al control léxico y al LLM con agrupación por descripción. `region` indica continente en el primer contraste y fuente en el segundo. `all` da el total. `delta_f1` resta derecha a izquierda. Los percentiles de remuestreo se dejan vacíos cuando faltan grupos o réplicas válidas.
- `towers` conserva dimensiones y conflictos por observación. En `separate/profiles/outlines.parquet`, `xy_height_units` contiene pares x,y del contorno aparente con y creciente desde la base 0 al extremo 1. Usar el mismo factor `height_anchor_mm` para ambas coordenadas. El eje vertical es una comparación aproximada. La perspectiva impide interpretar el ancho como medida física. `anchor_basis` identifica el anclaje. Conservar `changes`, los créditos y la licencia de la obra derivada.
- `lenses` usa milímetros de focal y altura. El orden es una cadena, incluidas las categorías hiperradial y mesorradial. `global/laboratory.json` proporciona fracciones de intensidad para pulsos rectangulares bajo hipótesis explícitas. La intensidad de pico requiere información de la fuente y la transmisión. Las entradas de fabricante de `separate/history/` no prueban el emplazamiento original de la lente.

## Dossier histórico y costa

`causal_status.json` gobierna la disponibilidad de cada diseño. En este corte `publishable=false` y todas las estimaciones son nulas. Un nulo no equivale a un efecto cero. `separate/research/eligibility.json` explica los bloqueos. `diagnostics.json` contiene una réplica sobre menciones de Wikipedia, con `results.event.terms`, cocientes de tasas, intervalos y sensibilidades. Tratarla exclusivamente como diagnóstico de selección. Los datos simulados se excluyen del paquete.

| Carpeta dentro de `separate/` | Uso admisible |
|---|---|
| `history`, `vintages` | Episodios, censos y listados de lámparas con sus términos particulares. Los listados pueden describir la misma luz en otra fecha. |
| `ocr`, `spreads`, `passages` | Localización de texto y contraste de columnas o pasajes. Usar volumen, página PDF desde uno, línea y hash al volver al escaneo. En `passages/anchors.parquet`, `reference_lat` y `reference_lon` describen el topónimo de GeoNames. Las alturas solares exploran la incertidumbre del reloj. Los 26 registros mantienen `historical_exposure` nulo. Una coordenada candidata no es un punto verificado de varada. |
| `annual` | Cuadro 155 del Statistical Abstract de 1898. `n` son buques, `lost` pérdidas totales y `other` pérdidas parciales o daño desconocido. Filtrar `region != 'summary'` al sumar. Las diferencias del cruce son retrospectiva menos informe del ejercicio. No unir a siniestros individuales. |
| `monthly_corpus`, `monthly_review` | Tablas por ejercicio fiscal, filas y columnas. Las celdas no leídas y subtotales discrepantes requieren revisión. Los totales se comparan con los impresos sin forzar cierre. |
| `nearby`, `maritime`, `irish` | Asociaciones muchos a muchos por `reference_id` y `station_id`. Calcular los totales por referencia dentro de cada fuente. Hay solapamientos entre colecciones. Las posiciones irlandesas reconstruidas tienen radio de incertidumbre. `historical_exposure` permanece nula aunque exista una sombra moderna. |
| `shom` | Subconjunto derivado del SHOM, [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Conservar por separado y mantener atribución, URL y cambios. No contiene las coordenadas originales ni el texto del siniestro. |
| `shiplogs` | [ICOADS](https://doi.org/10.5065/D6ZS2TR3) 1800–1913. `series.parquet` por estación y año observado a 15 millas marinas. `reports` cuenta partes filtrados, `observed_dates` fechas UTC, `months` meses distintos. El mismo parte puede quedar cerca de varias estaciones. `decks.parquet` y `summary.json` desduplican por parte. Un año ausente significa falta de muestreo. No hay un denominador de tráfico. |
| `weather` | Proximidad a observadores y climatología terrestre reciente. No imputar visibilidad histórica por viaje. |
| `coast` | `entity_links.parquet` relaciona `station_id`, `entity_id` y `site_id`. La unidad física es `site_id`. Varias posiciones de la misma estación pueden tener series distintas. `station_map.id` es el identificador de ayuda. |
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

Filas devueltas en orden de ejecución · 181, 3, 1, 2, 13, 10, 25, 1, 16.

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
WHERE e.source='fr_enpc' AND e.exhibition_date IS NOT NULL
ORDER BY e.exhibition_date, e.station_id;
~~~

### Parquet en archivos registrados por su ruta

Filas devueltas en orden de ejecución · 27, 857, 10, 12, 13, 25, 8, 12.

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
~~~

## Inventario del corte 0.5.2

DuckDB-WASM v1.5.4 comprobó las consultas. Hay 2454 archivos de contenido con 4813465119 bytes. Las rutas se resuelven dentro de `data/processed/release/`.

Los tamaños son bytes exactos en disco. El inventario también está en `manifest.json`, bajo `files[ruta]`. Cada entrada contiene `bytes` y `sha256`. Las tablas Parquet incluyen `rows`, `schema` de Arrow y, si procede, `crs`. Los nombres de tabla se aplican a `pharos.duckdb`. Las filas de vectores se agrupan por patrón en este documento. El manifiesto contiene la ruta, el tamaño y el hash de cada archivo individual.

| Archivo | Tabla | Bytes | Filas | Esquema | SHA-256 |
|---|---|---:|---:|---|---|
| `manifest.json` | — | 648099 | — | — | `ad593550b08f53688f389a012a249d92de815d095fa1f22e2a37d084959d0fd5` |
| `SHA256SUMS` | — | 285784 | — | — | `058eb6643e8fea0fdb1a529bf7ad4d79c01a357f7100e7f9eaee63edfd9dd7d8` |
| `NOTICE.txt` | — | 4324 | — | — | `fc82705289c548b13afaba05b7e1086df6a488b79e2c833b067e306beee53a85` |
| `additional/dem_manifest.json` | — | 282332 | — | S001 | `96c487446e1550a244dca630665e14b6198b385479a2e7641e0b7a097c6874e4` |
| `additional/footprints.parquet` | additional_footprints | 99194 | 3821 | S002 | `5c4ed558fb59de7303f40c0ed58ba7d52e1a6ac5df9fa529449a91453e2156a8` |
| `additional/optics.parquet` | additional_optics | 222309 | 1323 | S003 | `a70ab279c3cac6d89e4cff5bf64e481a0aebc0193dc56c9e2ef4c2dededf087f` |
| `additional/photometry.parquet` | additional_photometry | 13072 | 981 | S004 | `8f5399031687ebd97d97bd37ca52bdbac8bc2fbcc65c6fda8546906f7219bcc0` |
| `additional/report.json` | — | 1131 | — | S005 | `b7852922ba21c29124f6e3be9afbfd6ae20b17e3ad2c2f4b04b12a6bcf28c7e5` |
| `additional/sectors.parquet` | additional_sectors | 12515 | 367 | S006 | `6d9807ba94482174cbe1178ec1be0bb98e506607d1cd17ea73ddf82404897c7d` |
| `additional/source.json` | — | 617 | — | S007 | `bcc0123acc9b27377619f95fa25ef041e38392f02843d632a106abbb5c6ece2f` |
| `additional/tiles/manifest.json` | — | 4614 | — | S008 | `7a6e3a80483206a55350ebf2af5d192cbaaa907dc10bc66a440b75f8ee159edc` |
| `additional/tiles/shadow-0.pmtiles` | — | 21145695 | — | — | `3f73cdd4c9872ab2d574503353a0346b64a541030607351886b03ac80b86e3c1` |
| `additional/tiles/visible-1.pmtiles` | — | 2493941 | — | — | `c27b9d573bdea2b292c26b4c5940ab2a9986203a4fd19ba8ebe8c11377b9c1cb` |
| `additional/tiles/visible-20.pmtiles` | — | 5830773 | — | — | `ac97249855cc7bb21a16bd343806901df5166f4df6daafbdb99321a123c7ddc7` |
| `additional/tiles/visible-5.pmtiles` | — | 4267227 | — | — | `29aa5b58cf199c254e585ffbb3e5c711aa78421166f086ef0e7c44d1dcf13920` |
| `causal_status.json` | — | 2450 | — | S009 | `ba60a9f02efb0b7c5afd3781f14a228bcf57a10e3289fb99871f5b001cc72e50` |
| `fabric/public.parquet` | fabric | 48039 | 1131 | S010 | `1534c312b8396a35cf63d9cc0698400eeecd4f8f99ab2deb552ad4a791d9ca70` |
| `global/PharosGlobal.parquet` | entities | 1190985 | 15457 | S011 | `53ef6d2f9ded23f42b33a829f2ae46eeb464bf5765c17783d668f15c14d14c8a` |
| `global/code_conflicts.parquet` | code_conflicts | 37469 | 269 | S012 | `295a1ad37ba1e4275009e4bb5844ceef59e6368f3d8ba021182c08892ae7c911` |
| `global/components.parquet` | components | 1695939 | 13239 | S013 | `b787926391aa565610c07c41e806b03b75d4e0ebde96202b59e96a7dc04e0564` |
| `global/counted_coverage.csv` | — | 5014 | — | S014 | `7971b1403a7ed839c259ad4a453353476f0292ec60118fde5243fd6b12638f75` |
| `global/design_claims.parquet` | design_claims | 73595 | 4066 | S015 | `152011e63e45c5cb5f489725ba9b6d458b684ba1fec9c6c42aeb3e01d70ba90a` |
| `global/event_claims.parquet` | event_claims | 53982 | 219 | S016 | `a68440e113a018326b1b0d0255e5b39f194e33fe975891d69e03d58108912d18` |
| `global/identity_conflicts.parquet` | identity_conflicts | 4553 | 22 | S017 | `02b85309209474ed33224c328ae653e0eb147b4c5e49802b1b9179aab1d7309b` |
| `global/laboratory.json` | — | 3142 | — | S018 | `8f384625dd6c1b4f817961640531d6ce19de012a29a86ea8f5f77377faf4188d` |
| `global/lens_dimensions.parquet` | lenses | 3031 | 9 | S019 | `7e48b3e441a6606084ebb69b00600fec03a619dfcf82d9c5d1f2c14ee075f109` |
| `global/lights.parquet` | lights | 1331801 | 11088 | S020 | `58d96c494f76fd90c6b7a8c10c19874ad6fb5c8cf4032a1d90cd67205745bc46` |
| `global/measured.json` | — | 1559 | — | S021 | `586ed865a97133899bc173ec7a09804465549107f4fb3300613769313438c7bf` |
| `global/membership.parquet` | membership | 248958 | 15457 | S022 | `b20f26fbe8b7741f5ee473e50d1a51af9b31b7bc66f60414283a867069fbb010` |
| `global/national_links.parquet` | national_links | 124363 | 1228 | S023 | `5cf91cc31e4e2f4f622d81b2dc0f86103b0dad35ed2edd54e385187f9453d00d` |
| `global/ontology.json` | — | 1179 | — | S024 | `8d560742f5c2245f023324e053cabc9fec37f12b61cbcb0c2be9e05b1aec9096` |
| `global/projection.json` | — | 5572 | — | S025 | `31e530595860f99e18b80e5d6eba87226f0511efd80edb2d5ba655e4ed18bcf0` |
| `global/registers.json` | — | 780 | — | S026 | `921dfcadbd655ca87283f76f89ea87c44d979fadb5fcb3b1781926bd6460247d` |
| `global/registers.parquet` | registers | 2448078 | 35399 | S027 | `27c8b9bae49c488334fc72176f45d065a7b982be901ae697dfdce921f4e274fa` |
| `global/service_claims.parquet` | service_claims | 52952 | 2419 | S028 | `e6f8fa53333ce35267bc02fefc8bb7b017a1bc7e84fe9b36011f5913e09c6c20` |
| `global/station_assets.parquet` | station_assets | 114819 | 15329 | S029 | `b2cd0f365ff31031baa86cba474b6333184d44ee15c70471c86872b0cd65f70e` |
| `global/station_coverage.csv` | — | 8983 | — | S030 | `71bfc692fac4bbc0e19ae3a1a0320a2383d5b73402b0afb5496b3b3a8fe54623` |
| `global/stations.json` | — | 576 | — | S031 | `a388fd669f5fe5450c11d027ff5e4151cc6e9331c98f9ac7915754d0318d64c4` |
| `global/stations.parquet` | stations | 1291051 | 15329 | S032 | `7002bfad9a6f294b6092910e04be8033402bbbb6044391bdc5dba29d79bafeb0` |
| `global/tower_observations.parquet` | towers | 291366 | 12181 | S033 | `ce515f7c32f3245d2e56ec98ae1667e5ce5cd540b44b563da68d314e467120e3` |
| `global/vintage.parquet` | vintage | 180455 | 11088 | S034 | `721d9fac627ceb486b2e9691adcc7ebaf18833cd1b851fd2716b10e5911ba79e` |
| `hybrid/calibration.json` | — | 1573 | — | S035 | `e31e931657cbdbf238db2e5de3c8de3d6fa22b538108c1fe0718868e883d035a` |
| `hybrid/comparison.json` | — | 5300 | — | S036 | `6d3e821426798f3a73dd0745ce68e96d642c60e707d97af6b806d95d9d680ea9` |
| `hybrid/detail_coverage.json` | — | 228 | — | S037 | `33eb307ee9b7287062f6c7a2f4090f9ff3c263a2e487dd02cc4b2388f09f17a7` |
| `hybrid/details.parquet` | details | 136199 | 2556 | S038 | `13363ef9bb61cefbe02799b8b2eea9af97ca7d9c7968f18d4583de6be72a0ad6` |
| `hybrid/dinov2.npy` | — | 10469504 | — | S039 | `354471d3149809982509c5814a716c3ff3a8172e13ef21bd1e18e32fd4f7d1c0` |
| `hybrid/fine_audit.json` | — | 2814 | — | S040 | `c67bb7430b14d0cb437e2058a717d2f909398afe91207601365f8aa9a57de073` |
| `hybrid/hero_candidates.parquet` | heroes | 777181 | 2556 | S041 | `a5305c0aa459ef974fbe9a8ba40aaf35fa8b40da24ab231295bda5624009aadb` |
| `hybrid/joint_calibration.json` | — | 28613 | — | S042 | `d920018ef5a85e05da51c7f1bc96494a4fb79d125f3e53560102f526cd470f17` |
| `hybrid/knn.parquet` | neighbors | 257974 | 25560 | S043 | `0a749b3ea00040817e7baa85ce94495bfbcb3d7060eb90b74ee8efb19356ccd7` |
| `hybrid/media_coverage.json` | — | 3482 | — | S044 | `bf04e5c14699f77f260aed23957a54dfff730e72be8414e737a925c57c969a0b` |
| `hybrid/regional_comparison.csv` | — | 4033 | — | S045 | `71a26822ca6aa579c3fbf7318dfc82e3b7b6fa5821541008ae3fc41ea3734898` |
| `hybrid/retrieval_audit.json` | — | 1512 | — | S046 | `68f5fc16ba4bc318f967fbde8a592f74029d9379622309e2c1142fbf5c0107c6` |
| `hybrid/shortlist.parquet` | shortlist | 774635 | 2602 | S047 | `e8b072f9efaaabcc4e8b5fc67d2b6f49c82a1eedd366720745666b83a1b2922e` |
| `hybrid/structures.parquet` | structures | 1257919 | 91313 | S048 | `93facc8cf8f6426d7236743e528dd1ac4316cc04367c95b026f4477f4411f276` |
| `hydro/dem_manifest.json` | — | 34145 | — | S001 | `f18e512ffd07c641bb8b80dd3787715d9aa8dd8f7a90f1af1a9261a1c42690cf` |
| `hydro/footprints.parquet` | — | 26257 | 871 | S002 | `b7296e785651eb3bd4c9172a9230a7afe06ec5dfab620c90da92173af4959159` |
| `hydro/optics.parquet` | — | 77868 | 582 | S049 | `7aeec06c269939aa7ffe8b3a74059aac2f42d3579c578622c91ddd27fd799e1f` |
| `hydro/photometry.parquet` | — | 9093 | 234 | S004 | `589e1c69174c90a461343499363c7cca2e49d39d80abcfd98bfed3b665e28637` |
| `hydro/report.json` | — | 912 | — | S005 | `d356b0f6af31cf2fa7cabdf694aead5374d72ffda51c52c3ad842e357bcacf99` |
| `hydro/sectors.parquet` | — | 9470 | 225 | S006 | `09a32a781b7b92d00bd026ce5cd9f7c27cde2b0f3e4c0b46b0c81d8a902acb40` |
| `hydro/source.json` | — | 2423 | — | S050 | `02eaa4dbed785fe20a20c165bbf88b7c55f8b5c252153b400675a7390f5c1e90` |
| `hydro/tiles/manifest.json` | — | 1759 | — | S008 | `9503577a9f6bae338763bb685892e1f6b365127f9bf94340eabc9a5cfdf3f948` |
| `hydro/tiles/shadow-0.pmtiles` | — | 3619948 | — | — | `2b07cb9aa1ac15bcda53caa7a94aa5cd7a167cec4cd6dda6d89db5c4bfd47a17` |
| `hydro/tiles/visible-1.pmtiles` | — | 835264 | — | — | `34ba54e98cb8d7019417791f86034f5693490352d452a0b84afcc46f657c9ee0` |
| `hydro/tiles/visible-20.pmtiles` | — | 2335525 | — | — | `a8393f3f1c064be40c178b9eaef7e3c40ce825eee09a23683283d70c8cd6c25e` |
| `hydro/tiles/visible-5.pmtiles` | — | 1743855 | — | — | `ca6fb60a48c87e5023fac1f414ddd7cd2362c0c09b520e1c2fe24fc9fe299548` |
| `pharos.duckdb` | — | 67121152 | — | — | `54f9093e4cffd58e65fab94c6e14fc5b6ab1753290194d8d8a8d190e7c75a7b1` |
| `potential/dem_manifest.json` | — | 474117 | — | S001 | `0c3f53019f733502e64412cf818d49ac1ae8d5e1f6477574d1e6fb25bdabd50d` |
| `potential/footprints.parquet` | — | 311992 | 12513 | S002 | `5611ba80afe9a5d19f808c82919cf5c940e794b0deed5d00804a6ead878044b9` |
| `potential/optics.parquet` | — | 233569 | 3745 | S051 | `805ff3469bd288f7352f66f9097e4dcbbff4e04885ade4fe1de6b36bffd659af` |
| `potential/photometry.parquet` | — | 31905 | 2258 | S004 | `f8985293e500812ed29e7e4e33bf150a926c6ae58e3e3c79288368324643494b` |
| `potential/report.json` | — | 1073 | — | S052 | `00337ca960fa75a2e1f7142d21857d0aef0cb42c784e3201dec51e879ad38688` |
| `potential/tiles/line_of_sight-0.pmtiles` | — | 32647755 | — | — | `a8f10bfac745f86f1a906431585fba296eef206a815b6a302a58f00ae07287e3` |
| `potential/tiles/manifest.json` | — | 14487 | — | S008 | `8d6fc884cd1601f3874fa4ffdc2100d21f82c43605fc48ead818d39f9244f53b` |
| `potential/tiles/potential-1.pmtiles` | — | 9910505 | — | — | `80a19398670d14028ddb86e6ba20d1c4e7027854e23cb2823ed874dd00822da6` |
| `potential/tiles/potential-20.pmtiles` | — | 23462338 | — | — | `1108fa09fdc4f919920b6a8cbe21b14610d87c1abf3fcaa867531249c13128cb` |
| `potential/tiles/potential-5.pmtiles` | — | 18404868 | — | — | `d742ea66b81e2b6bd8972d567459dcffcdb63eeb046515a6c7f93bc6a8505a2f` |
| `potential/tiles/shadow-0.pmtiles` | — | 107271594 | — | — | `0ab9e8bfab30b6cb78f44db39afe15d63e80afdb6d97f82bea807307dea8fa7a` |
| `relief/dem_manifest.json` | — | 662965 | — | S001 | `6b2823e4f568f1d971fc57aa8997ae3457ee396ebf71901f03fbc305244cc88f` |
| `relief/lookup.parquet` | relief | 430548 | 3675 | S053 | `4b04109fb2aa661905659f66cebba43b8e2c7cfb6e50bc50562167d26e0741cc` |
| `relief/report.json` | — | 851 | — | S054 | `ea23e62c2dcefed9762d3742bf3f15e9acbf127088206ad037e39c93a32b7590` |
| `relief/thresholds.bin` | — | 31275920 | — | — | `ebd7b83d753fb346f5cb09163cc7c730a3a18a08609d510f46b63fd593d8a07d` |
| `search.json` | — | 1385634 | — | S055 | `1573d71ef975c2c6376707fea8581c709b9f19e6b622b309008359f89ab11588` |
| `search.json.gz` | — | 417227 | — | — | `86d8164d7376e9e472e1401c7e8dbed4bac2bfe66e81289e18e322f1043f9df1` |
| `separate/annual/comparison.parquet` | — | 12322 | 32 | S056 | `2a902c6482f356a2cbd2509bc056d8966f99abd11349b92298c40d539747f6b5` |
| `separate/annual/components_minus_summary.parquet` | — | 2908 | 20 | S057 | `9ea45bd1505e1aca9bf581d75a99729ad88a414ab55d132fd8669193b8b3f114` |
| `separate/annual/report.json` | — | 1261 | — | S058 | `7917c0e79a4facc47c86e5c20280989f27f56532dc5d465a30f5b5f5e185c4a8` |
| `separate/annual/statab155.parquet` | — | 7669 | 100 | S059 | `bc2dda572fca745b5e381921f1d235541e716a9545a387de85402621bdd0f9ab` |
| `separate/coast/GSHHG_LICENSE.txt` | — | 1375 | — | — | `dc53a4833bf9121360a5286917683f041439327353ffe0231206c6b746005b81` |
| `separate/coast/NOTICE.txt` | — | 1138 | — | — | `2fe55ffeaf152ead3153800339fa8650a7a69f566abf693539a95614231c8431` |
| `separate/coast/annual.parquet` | — | 2794793 | 165110 | S060 | `713bd6d26fe3c9c7cadafd943f7a94383daac3157c0b96ddeae4f757d7223fa5` |
| `separate/coast/coast.parquet` | — | 2688950 | 15010 | S061 | `49ad342554021c8b9588dde8d7053bff853833b30670af0675a11acee6ffe5b6` |
| `separate/coast/entity_links.parquet` | — | 356560 | 15010 | S062 | `144e2377348245703ed9d8b73e3dd47e8af3f8ef6a1dc52931c447f0f267a329` |
| `separate/coast/metrics.json` | — | 4189 | — | S063 | `3beec9d7585d4b5016b801bc54ee2c722bfce7eb6353d6399d594679d4fe753e` |
| `separate/coast/scenes.parquet` | — | 164275 | 2572 | S064 | `bd04a48a6c11343b9a9dd407f60bc7db6b9335ed74bd81284823a5fb7c0f9401` |
| `separate/coast/station_map.parquet` | — | 452936 | 11088 | S065 | `032e47fa07c2f1889b495a549e10ea63505060f0417c80b8d92b7f60a23a3f28` |
| `separate/england/breaks.parquet` | — | 21677 | 159 | S066 | `abdc5a0c491c4096a8fb7e23d75247977891dfddcbf760446b7a38356dace24d` |
| `separate/england/report.json` | — | 5660 | — | S067 | `5e3c3a3ab9bcf11c34ff14b4ca71d143d8eed987128d795b7c7739a489fd7ce2` |
| `separate/england/scenarios.parquet` | — | 11590 | 1908 | S068 | `bc8ad316f91e2ef82a822f3f9b4e0e096d5765c0289e9e50c0c1968675f546f5` |
| `separate/experimental/detail_hypotheses.parquet` | — | 136640 | 2556 | S069 | `1457b570bc846aa5188ed13bdb69f6dca46e0e75b20d7ebbfa4f7dc70c72aff6` |
| `separate/history/census_crosswalk.parquet` | — | 121456 | 1742 | S070 | `ade985526562198e8ffb74055d7e2d99cc6b9972ac51bd5f26b4736ab25f93ee` |
| `separate/history/censuses.parquet` | — | 72838 | 1742 | S071 | `19b6572b1f8f97bbe52bf27ad90e2fdf1c01841c7e23177638439876f1d9f9de` |
| `separate/history/jcg.parquet` | — | 20782 | 50 | S072 | `6badd058709a5a0b975a374bff544941a34348923bb72b06019a6fc2d5b5d117` |
| `separate/history/manufacturers.parquet` | — | 3163 | 96 | S073 | `b93f5380462df7e81258b4dbbdf2663c2728d2d886831806a7bc1a73b9fef92e` |
| `separate/history/national_crosswalk.parquet` | — | 1920013 | 27524 | S074 | `dedbee8dce81903236d3a6e19f6c7dc07b4a165c679002bd11a5631129eb5b73` |
| `separate/history/nps.json` | — | 1036 | — | S075 | `230b6f2de41e7cb143622073d9615eafe8ff0c8a7e5fecbeb805778d5cdcc3a2` |
| `separate/history/nps_former.parquet` | — | 13831 | 192 | S076 | `ce162a8ff4262764163b5c10fc2f8f9f08168b55aea16c3045507d8c30d91173` |
| `separate/history/nps_inventory.parquet` | — | 34051 | 624 | S077 | `269eac05b847a5a8abdb212597cc2877a2fc0252cb68df3170d133d89cc73733` |
| `separate/history/nps_links.parquet` | — | 39214 | 244 | S078 | `9048aacaf4a161d97d82b4d1e7db078f2d3ce7aeeb5c7ef46892f8a9ea059ddc` |
| `separate/history/optic_intervals.parquet` | — | 2672 | 46 | S079 | `ce6daeb7bd1a6eb9519ea950a0c135b70ce22386e37221cbc77f46a34f018e8f` |
| `separate/irish/proximity.parquet` | — | 230479 | 28654 | S080 | `e90cbfee091c6f4bfda2c6d7dbf681992fe9428ea6f8c8ad82c5a7fc6d871bc2` |
| `separate/irish/references.parquet` | — | 40879 | 4733 | S081 | `37499e5cef55b61ffb49d8097409949473b278405e7ce67c783a02ff7f43f89c` |
| `separate/irish/report.json` | — | 1266 | — | S082 | `2ef0a7bd9822142fca2037aca95231841fd1a8903598c9aba58d65b21e29eda2` |
| `separate/irish/sensitivity.parquet` | — | 199282 | 16396 | S083 | `1ac559a2ce8c0015cde4e87ed5c2fdc0a764d7ba9481469080c2c69950ba2f6f` |
| `separate/maritime/episode_links.parquet` | — | 24855 | 808 | S084 | `fa7302c4c8ff17024299174ebcbdc1e1a937a7df3dfbc672e0d6c16e07b92cca` |
| `separate/maritime/episode_support.json` | — | 9215 | — | S085 | `9cb03c80b9ec3ae82fab1dc1405ce4831b2c715c05d2a9208d921e42a7ac9e08` |
| `separate/maritime/losses.parquet` | — | 124605 | 6890 | S086 | `1db89b31779bf7f4d889094b1538b0cb80b977e7db3e1e6bb9037a9a26ca5f85` |
| `separate/maritime/matched_distances.parquet` | — | 9903 | 380 | S087 | `da79c7fdafd43e64e8250f14725a7beb7358fec9afd97c595afe3ff7b820dd30` |
| `separate/maritime/optical_context.parquet` | — | 221227 | 16896 | S088 | `1dc3a05c84c9ea978e873111d47f6bf8e388d55837154ca7c9195f886c7c6ac2` |
| `separate/maritime/report.json` | — | 2154 | — | S089 | `d60015c04027af8b872fe7f8bd84ef956bef3e036474841919018c220bfb935e` |
| `separate/maritime/shiplog_overlap.json` | — | 469 | — | S090 | `241950d6d63e133e14171f46b11ec80cf0cf9a8058e5c2aca79be2303fb81690` |
| `separate/maritime/station_losses.parquet` | — | 404526 | 39437 | S091 | `1eda389641da6ce6e1895533c9ec26bdf23828ebb991ce3b644284f9da1b1706` |
| `separate/maritime/support_windows.parquet` | — | 27962 | 700 | S092 | `4d505e0cec6a8bbf1013d10f9071231e630b9b05d5eb582ea2d0c843a94bc54d` |
| `separate/monthly_corpus/annual_checks.csv` | — | 14233 | — | S093 | `d57e0dfdacfac8dfb986464a32b6a286b51bde4380de073ee6404ed9134b42dd` |
| `separate/monthly_corpus/cells.parquet` | — | 67001 | 6128 | S094 | `b5c1a3ed7713915c6dad9fb2db6ff5ed2c3098baee1e8aa5bb106f7d639f6166` |
| `separate/monthly_corpus/checks.csv` | — | 66035 | — | S095 | `e0c4004cc9c3e5da30f9f8acdee1ce5eb073cf6fed7bb19b1ef0de558e11450f` |
| `separate/monthly_corpus/coverage.csv` | — | 2337 | — | S096 | `d7b787c9ea6057528519a089242611716223f58b27c61a737cc816d2c0606d38` |
| `separate/monthly_corpus/manifest.json` | — | 6675 | — | S097 | `924eacfdfe2ab87165317e89178c8933b41b5c5f2029631e9cc3c94956bf2745` |
| `separate/monthly_corpus/metrics.json` | — | 13190 | — | S098 | `81cde927b01dc109c3856a2f7e435a86448b675d65bcf1f8876295076781b009` |
| `separate/monthly_corpus/monthly.parquet` | — | 26185 | 652 | S099 | `5c6865ed0b28bed0c9774fb1019ccd6b8701b54261a32eb14f627c6b96bf1471` |
| `separate/monthly_corpus/pages.csv` | — | 10724 | — | S100 | `ed653c861af6a51dfe22feecabe5951b1046fa32e7ff0a14a90748c5a1752550` |
| `separate/monthly_review/checks.parquet` | — | 20578 | 5460 | S101 | `883b61ecfe1caa69317bc80465d302a1be71709910717f1552f0a33e6574e96e` |
| `separate/monthly_review/independent.parquet` | — | 154800 | 6128 | S102 | `6a1040ebad7ada77231b29704c852e3c6d11119ff28b6dc03d01b0e3c81c323b` |
| `separate/monthly_review/metrics.json` | — | 4924 | — | S103 | `7e825cc04d73c573ebfe688cf9f0c847009c4d110714d980a9489b33918f018e` |
| `separate/monthly_review/predictions.parquet` | — | 112432 | 3528 | S104 | `65cfebeebce386f12ccfe310c8ec1de62772e419087fb2010edba775da3aa876` |
| `separate/nearby/dated_claims.parquet` | — | 61208 | 747 | S105 | `ea8642a66981a84f171cebdf4a02a026c543e0b8000784ef075134b107be7bb4` |
| `separate/nearby/modern_context.parquet` | — | 10310 | 98 | S106 | `9e53504b5d7dda178dfd356695339a8f398451c6bc3ffe7df8195033a5803014` |
| `separate/nearby/nearby.parquet` | — | 17178 | 406 | S107 | `4ddcef449a0aa7ccad121a134c9a37787a4a0232fd7f1c4f0218783a2ac054fa` |
| `separate/nearby/references.parquet` | — | 24780 | 104 | S108 | `1ee09ecd2da5794761aeac75977e16e9b85b221163091f52219d121d37bed8fe` |
| `separate/nearby/report.json` | — | 829 | — | S109 | `7093aa93d889caa2ade8f5871cc56fb7b5391c6efa5c6e943ba0f5a23f76e27f` |
| `separate/ocr/checks.csv` | — | 59684 | — | S110 | `358c325046b2caa040c207069a8278641490a31c680ba34404450a3144e04a97` |
| `separate/ocr/metrics.json` | — | 5098 | — | S111 | `0dc335931e0f296bf9e8126dc3d558601faa5166fdb83706cc862af99c34d196` |
| `separate/ocr/monthly.parquet` | — | 25350 | 260 | S112 | `b9e8056d78f60afd330f0d74e59f9647e21f938a29dd200cc7ffa723458887a3` |
| `separate/ocr/report.json` | — | 3555 | — | S113 | `9bb08c56125a20403e6af11450a2a9b26cd0ef9bf63ba6845b6b8264af14bbc2` |
| `separate/ocr/spanish_locator.parquet` | — | 23248 | 923 | S114 | `93a4360450efe376b23668f7f94df80054d6c59dbcc6cd51d3a7a5a0347342af` |
| `separate/odbl/admission.json` | — | 1961 | — | S115 | `55a57ff931b67e0c646885707ba7acf3a1eee10b55ad590833f35735017bc8c7` |
| `separate/odbl/coverage.json` | — | 300 | — | S116 | `ed67b3681cdecb39584702c81a785bbba50103e1572a1fd7d1287fd2c3e35ae4` |
| `separate/odbl/license.json` | — | 169 | — | S117 | `01e6c6fd4366748db038e2ab4c579db724cd2e991e11360dcc5fadd79fd86f89` |
| `separate/odbl/qid_links.parquet` | — | 113002 | 4013 | S118 | `b231fc2667c3a8372ced765d4dddcfd1e2aa23c97b5be223476c46f2d9b9ec9d` |
| `separate/odbl/seamarks.parquet` | — | 6935702 | 85881 | S119 | `a709feda42043c810dc7ee1f7098038765244fb5cb6956ffbf59468e47f0b61d` |
| `separate/odbl/sector_agreement.json` | — | 949 | — | S120 | `d7d9fab0ac650713b661a606b8bc676219b56c5c1eb5e319485224154a4d423d` |
| `separate/odbl/sector_agreement.parquet` | — | 53709 | 1496 | S121 | `d9c0452a31a9ecdc06e7d809bc4a70696957c8621dd41ffaf4cbd4c720f37345` |
| `separate/odbl/tower_links.parquet` | — | 2253338 | 17091 | S122 | `6ab257dbbc987dedb0c6a57a7ec0b1f050a5466c1f3753749123d0c3ac4f39c9` |
| `separate/odbl/transfer.json` | — | 17038 | — | S123 | `71058725909b1a1ef11880c127e7cde6b69bc4f3aa5b017f0341785c8099c0d9` |
| `separate/odbl/views/dem_manifest.json` | — | 209861 | — | S001 | `716db9bacea1118b76846bca157946e0e54b93dfa4db5d51beaf816439bc0051` |
| `separate/odbl/views/footprints.parquet` | — | 50509 | 1771 | S002 | `78c84e7a918592d4547e46dd213da97089e708cd5321cb9ec3648c5761b19352` |
| `separate/odbl/views/optics.parquet` | — | 468311 | 9094 | S124 | `ec7c7e13ca2d053b8ae02f9df19391ef72ea4f22d6ecd59d41e8d43c59e48d19` |
| `separate/odbl/views/photometry.parquet` | — | 11541 | 476 | S004 | `fe2d798f240df9cba502d2d618da8eed01075526635cafde444a2a3901fb0f77` |
| `separate/odbl/views/report.json` | — | 1356 | — | S005 | `18d32dc2c3b0205700c56113a92f6693bbffee1300b8552396730ad8215b5e12` |
| `separate/odbl/views/sectors.parquet` | — | 13648 | 449 | S006 | `b0bb4c144f7083b5fe82f3159fca696047377068a098e2878acd156383c7590e` |
| `separate/odbl/views/source.json` | — | 761 | — | S125 | `819b35698c2446b64c3165fcaf524daeb1ac919aa0579fc0dc191784064445b2` |
| `separate/odbl/views/tiles/manifest.json` | — | 3081 | — | S008 | `f098db4da559f90062a1f3ca6efb3cdadcc0c8c9a60a958c5c306fb02d48ea3c` |
| `separate/odbl/views/tiles/shadow-0.pmtiles` | — | 7794920 | — | — | `6d1188a0cfa9955c6cb5423b2f215c256931b902313711b444bde1b05fdbdbcd` |
| `separate/odbl/views/tiles/visible-1.pmtiles` | — | 1359198 | — | — | `44f0df602b653876eccc7cdb2e0a9337e9490cebf81d1ddf627b7605b04619db` |
| `separate/odbl/views/tiles/visible-20.pmtiles` | — | 3363530 | — | — | `66c7ea89c812927054bd76c0f6dee3975776954b6b6b0caf0b549b96cb106383` |
| `separate/odbl/views/tiles/visible-5.pmtiles` | — | 2485074 | — | — | `e4ef43cd8f8aad0432bec3b6224aacbd93a9e33d2af60f4605e7ef54721d3e33` |
| `separate/passages/anchors.json` | — | 1924 | — | S126 | `5c6283526acc5cb54d1a971937dd04ea184420629f69d01959edbddb2fbc2c28` |
| `separate/passages/anchors.parquet` | — | 28225 | 26 | S127 | `da785e48e83cde80c90c7aafa8b03be1cd1db87775c38a9ea01271d238ce19ad` |
| `separate/passages/passages.parquet` | — | 111439 | 762 | S128 | `81554644d79d3771e7a17626dc51558457a20cd50aa381308465ac30a9da67f9` |
| `separate/passages/report.json` | — | 849 | — | S129 | `4730d07253c3027bb0c7fbb54e94dfb59a3017c2392c1918a6ba3623e4172665` |
| `separate/passages/review.parquet` | — | 13322 | 38 | S130 | `ecaa59fb79fa65af426afc677469fc0f515a12f0521d14ae3d9600cb1c206e65` |
| `separate/profiles/outlines.parquet` | — | 679127 | 505 | S131 | `77f5254c54264b24cdc3f9e8d814f0713acdd2046964e6bce536b7b90075001e` |
| `separate/profiles/report.json` | — | 3651 | — | S132 | `9a799c299ef9685cb7c1f4c44a5129d156717cd2f6976357f2fb9c1ef9573056` |
| `separate/research/admission.json` | — | 1844 | — | S115 | `e375994d428959df6c7eab9465501454d91a926b11a77ac2214ecd03ef80455f` |
| `separate/research/diagnostics.json` | — | 12830 | — | S133 | `d4f87439be44cfbdc786160681bf5ba36e54666c624b1a9dbd038657072adee1` |
| `separate/research/eligibility.json` | — | 24800 | — | S134 | `64ebc7c197829ed2669f4d5e5696dd32fb5a1fd82b8dd1a4dfe920f421f0e6fd` |
| `separate/shiplogs/decks.parquet` | — | 6200 | 27 | S135 | `dd21d7fd91990d3a40997afb3381c84b0ebd20bd8778954fcdd9d75f6ff64687` |
| `separate/shiplogs/series.parquet` | — | 990065 | 161886 | S136 | `d2c9b52d039a640cd4375d9751f87a262b5103dab7e156e11dfaaa287613d0f7` |
| `separate/shiplogs/summary.json` | — | 4391 | — | S137 | `25932bf45c29370661ac4844ce066253186106554f28c5daa16ecfdcf476ec27` |
| `separate/shom/episode_links.parquet` | — | 16079 | 125 | S084 | `8d5f1fafdbe0fde3679ba7e67d3e0cc5260146250eb58d8aff720391faec26f7` |
| `separate/shom/episode_support.json` | — | 9299 | — | S138 | `0f219a3df2368156918fd71322b0fe715e53295c88aa7bb70a5e14d93451a66f` |
| `separate/shom/losses.parquet` | — | 13851 | 77 | S139 | `94dfb1c9d28b98c8d0b89d9481f8f41c851cce41797653b77c4cba60853317b9` |
| `separate/shom/optical_context.parquet` | — | 17141 | 392 | S088 | `3cdcc5a853819d2dd8986d024ef40df52f898aaa080c8713ed09ec11a1384c01` |
| `separate/shom/shiplog_overlap.json` | — | 464 | — | S090 | `73e968cd23a21e9e30f6c8c254cfea35e88ae5c121350137ac6c5ea47d4abecc` |
| `separate/shom/station_losses.parquet` | — | 11524 | 661 | S140 | `1cf58cdeb0971d21dc173c770464dd624ea7fb73a0e57bf3a6207fea1bfc3937` |
| `separate/shom/support_windows.parquet` | — | 27755 | 700 | S092 | `02fa5d990e2ce6e146e795b3cc1212ec8323dc132da3ce93c02d951a055170c1` |
| `separate/spreads/lines.parquet` | — | 116195 | 3571 | S141 | `3abb21088a01d632b4336064f4a424856cd33ebb53c4b2557b39996bf6bc7e80` |
| `separate/spreads/pairs.parquet` | — | 58841 | 894 | S142 | `146dcfa5371b9f67fee40936b047ad4536de1030476c95c30598386109f4ebf7` |
| `separate/spreads/report.json` | — | 1563 | — | S143 | `4a0966b8e7b798466c421ed785dd6f5c6eededaae788f0b81f1601baef7558a7` |
| `separate/spreads/validation.parquet` | — | 29799 | 148 | S144 | `8f6347eb7884bc0bfe92e6c11364a57d928dbaa7cbd9bfcf367b2ebbcca9f9dc` |
| `separate/transfer/contextual.json` | — | 32176 | — | S145 | `4d01a1ec55df6a10360cdb20a6a080dabcd14ccf62e28933b19c399a191f4d44` |
| `separate/transfer/contextual.parquet` | — | 2137979 | 98259 | S146 | `30f59c37d74770acc6160f29664549ddd442a7566c587f3b4c07b281dd35e963` |
| `separate/transfer/pairs.parquet` | — | 64149 | 1726 | S147 | `6cb1a2e0915a169b44c5ac0cd557cf30efd4c3365dfb017b1bbb98cdfa5e0775` |
| `separate/transfer/report.json` | — | 62085 | — | S148 | `b23f9aa20d0267d03ac98dedfaa7325eeae088061873de6bf94f36ce2e195c04` |
| `separate/transfer/support.json` | — | 17382 | — | S149 | `e884834536d66cccdcab034fa33d986f1ebc222dfac61a26656c1c559e524984` |
| `separate/transfer/support.parquet` | — | 1237616 | 98259 | S150 | `690b0d10cb7bf2a70279a16cbe87c6c6e56dee2d082286dc0b1845cd0e9112ac` |
| `separate/usgs/pairs.parquet` | — | 47591 | 1752 | S151 | `a0a21398d72b50b292f534a07f6c76f92c971eb7bc7ec146bd95e637ffb84aa2` |
| `separate/usgs/report.json` | — | 4968 | — | S152 | `8addf7869387d5ad92fa90b683d1e1a2d7e93e9b38cbeadcfa1e5c60f81725d6` |
| `separate/usgs/sites.parquet` | — | 19033 | 206 | S153 | `8fa4e1676d26dc987b3e3b874d386764b73c2b09e6c623293af9dc76587e4260` |
| `separate/vintages/fi_lamps.parquet` | — | 92337 | 4892 | S154 | `684a90ffc6ba26d861bc61406c5329df33a1778f273014c0f8703a15af16f974` |
| `separate/vintages/fi_photometry.json` | — | 3531 | — | S155 | `359ccc765c362e054f4c067f211a76a658ce25ad416fd233394f73759392ba73` |
| `separate/vintages/new_catalogs.parquet` | — | 605893 | 12197 | S156 | `cd45f052bc7f7cccce62f4462d167dd812d0b2601a40d72f47137d61c0f99b59` |
| `separate/vintages/new_catalogs_summary.json` | — | 2864 | — | S157 | `457b446b48210e9ad89fcf36126fc9d57477fc7db4171d15e1e09e407d6fad17` |
| `separate/vintages/new_sectors.parquet` | — | 72304 | 8248 | S158 | `57cc02121faa4c73cd4ff3e62c4f3d2006462ac0f34e616f2c573d33af19ed18` |
| `separate/weather/report.json` | — | 1149 | — | S159 | `01637184a68f4a767d511c74cea63362380d1616ca888f65f9bfc90006904660` |
| `separate/weather/weather_links.parquet` | — | 218414 | 10640 | S160 | `f41ade858e21e50ee0630d31865c98de35e76728f3749d5fdea2441569bb3bf5` |
| `separate/weather/weather_stations.parquet` | — | 378934 | 4349 | S161 | `fa15a3b220b9b1e072617a3c4b2b97a7337b6024d696d001f4c12247b065b3ea` |
| `signals.parquet` | signal_programs | 589351 | 70021 | S162 | `e517d456e0aa10a58be402aa609d2024429920a8d69ed3d032d57bcb2c9094ca` |
| `stations.fgb` | — | 2743328 | — | — | `849f4695839cbbf7c4c0982b04e7cba30de5f7c0399568d022027fa5a1e50880` |
| `stations.pmtiles` | — | 4072467 | — | — | `c2c64a073f6b65212a111fc53f22699c7b0ea775daff08f81f2636af1dd95173` |
| `transcripts/es1847.parquet` | spanish_1847 | 13516 | 20 | S163 | `7d3dbcda81bd6e25a28e920cfc31804976c346349ad31989fb6f5e3b2a6a1c76` |
| `transcripts/iberia_sources.json` | — | 769 | — | S164 | `8d11bcb3e95a9e6b1ddfbd395fa67da3381b7cf4666a37cfe5d2cfafc8cd9dda` |
| `transcripts/towers1847.parquet` | historic_towers | 19732 | 5 | S165 | `1ace887c01eabda1607a5c9a41ca4ab12ab8d0d9d61cf4cbad6a32a667653253` |
| `world/dem_manifest.json` | — | 1212693 | — | S001 | `d5bf64fbed9d56492e6c4403c7190c9059d62c675833361bff77a614c03cc063` |
| `world/footprints.parquet` | footprints | 1036069 | 41396 | S002 | `a35c2c6464b941014bc9d2141c80729b68ed1618377a83a784e84ba74a89933c` |
| `world/optics.parquet` | optics | 745950 | 11088 | S166 | `eb717b62914de191c4376528468e21373d6bd5a30d77a3504437e5df59f3cd13` |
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
| `additional/vectors/{job}/{batch}/manifest.json` | 29 | 171822 | — | S167 |
| `additional/vectors/{job}/{batch}/views.fgb` | 29 | 128443496 | — | — |
| `additional/vectors/{job}/{batch}/views.parquet` | 29 | 82892155 | 3821 | S168 |
| `additional/vectors/{job}/{batch}/views.pmtiles` | 29 | 28788105 | — | — |
| `hydro/vectors/{job}/{batch}/NOTICE.txt` | 6 | 2052 | — | — |
| `hydro/vectors/{job}/{batch}/manifest.json` | 6 | 34415 | — | S169 |
| `hydro/vectors/{job}/{batch}/views.fgb` | 6 | 27675928 | — | — |
| `hydro/vectors/{job}/{batch}/views.parquet` | 6 | 16059230 | 871 | S168 |
| `hydro/vectors/{job}/{batch}/views.pmtiles` | 6 | 6772210 | — | — |
| `potential/vectors/{job}/{batch}/NOTICE.txt` | 118 | 30090 | — | — |
| `potential/vectors/{job}/{batch}/manifest.json` | 118 | 575776 | — | S169 |
| `potential/vectors/{job}/{batch}/views.fgb` | 110 | 675998984 | — | — |
| `potential/vectors/{job}/{batch}/views.parquet` | 110 | 394902672 | 12513 | S168 |
| `potential/vectors/{job}/{batch}/views.pmtiles` | 110 | 148692053 | — | — |
| `separate/odbl/views/vectors/{job}/{batch}/NOTICE.txt` | 16 | 5376 | — | — |
| `separate/odbl/views/vectors/{job}/{batch}/manifest.json` | 16 | 74590 | — | S169 |
| `separate/odbl/views/vectors/{job}/{batch}/views.fgb` | 16 | 54920824 | — | — |
| `separate/odbl/views/vectors/{job}/{batch}/views.parquet` | 16 | 33685057 | 1771 | S168 |
| `separate/odbl/views/vectors/{job}/{batch}/views.pmtiles` | 16 | 12128236 | — | — |
| `world/vectors/{job}/{batch}/NOTICE.txt` | 282 | 71910 | — | — |
| `world/vectors/{job}/{batch}/manifest.json` | 282 | 1582236 | — | S167, S169 |
| `world/vectors/{job}/{batch}/views.fgb` | 282 | 1307439224 | — | — |
| `world/vectors/{job}/{batch}/views.parquet` | 282 | 813667998 | 41396 | S168 |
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

**S009** · `JSON · publishable, designs, support_windows`

**S010** · `station_id large_string, entity_id large_string, attribute large_string, value large_string, material_family large_string, source large_string, record_id large_string, scope large_string, link_basis large_string, evidence large_string, locator large_string, licence large_string, url large_string, raw_file large_string, raw_sha256 large_string, nga_delete_flag large_string`

**S011** · `entity_id large_string, source large_string, source_id large_string, cohort large_string, name large_string, lat double, lon double, country large_string, qid large_string, admiralty large_string, nga_id large_string, uscg_id large_string, arlhs_id large_string, p571 int16, tower_height_m double, range_nm double, focal_m double, license large_string, year_first_lit int16, year_fresnel_upgrade int16, year_tower_built int16, country_basis large_string, continent large_string, has_coordinates bool, geometry binary, count_id large_string, code_conflict bool`

**S012** · `station_wd large_string, station_aid large_string, entity_id_wd large_string, entity_id_aid large_string, light_id large_string, name_wd large_string, name_aid large_string, nga_id string, admiralty string, lat_wd double, lon_wd double, lat_aid double, lon_aid double, decision large_string, admiralty_wd string, admiralty_aid large_string, review_basis large_string`

**S013** · `source large_string, source_id large_string, volume int64, record_id large_string, row_number int64, raw_file large_string, admiralty large_string, name large_string, region large_string, locality large_string, lat double, lon double, focal_m double, range_nm double, range_raw large_string, characteristic large_string, char_no double, structure large_string, remarks large_string, notice double, delete_flag large_string, removal large_string, status large_string, llen_uid large_string, aid_uid large_string, racon large_string, sound large_string, sound_model large_string, aid_subtype large_string, structure_type large_string, parent_light_id large_string, record_id_aid large_string, entity_id string, name_aid large_string, lat_aid double, lon_aid double, admiralty_aid large_string, station_id large_string, is_primary bool, stratum large_string, same_position bool, code_conflict bool, kind large_string, light_id large_string, license large_string`

**S014** · `CSV · continent, country, stations, with_position, first_lit, tower_built, fresnel_upgrade, disputed`

**S015** · `entity_id string, property large_string, kind large_string, term string, es large_string, en large_string, station_id large_string, multivalued bool, source_url large_string, license large_string, lens_order large_string, dated_installation bool`

**S016** · `event_id large_string, chronicle_id large_string, source large_string, source_url large_string, archive_url large_string, license large_string, open_redistribution_ok bool, country large_string, region_or_state large_string, event_type large_string, event_year int64, event_precision large_string, optic_order large_string, optic_manufacturer large_string, co_intervention_flags large_string, extraction_method large_string, confidence large_string, entity_id large_string, match_status large_string, review_source large_string, station_id large_string, review_status large_string, treatment_eligible bool, evidence_sha256 large_string, raw_sha256 large_string, license_url large_string, exhibition_date large_string, raw_scope large_string, source_pdf_page large_string, prior_optic_basis large_string, census_id large_string`

**S017** · `source large_string, source_id large_string, national large_string, register large_string, vintage list<element: string>`

**S018** · `JSON · source_sha256, orders, rectangular_flash_response, peak_required, nominal_visibility_nm, illuminance_lux, manufacturer_record_count`

**S019** · `order large_string, focal_mm double, height_mm double, url large_string`

**S020** · `source large_string, source_id large_string, volume int64, record_id large_string, row_number int64, raw_file large_string, admiralty large_string, name large_string, region large_string, locality large_string, lat double, lon double, focal_m double, range_nm double, range_raw large_string, characteristic large_string, char_no double, structure large_string, remarks large_string, notice double, delete_flag large_string, removal large_string, status large_string, llen_uid large_string, aid_uid large_string, racon large_string, sound large_string, sound_model large_string, aid_subtype large_string, structure_type large_string, id large_string, primary bool, complete int64, catalog_no large_string, qid large_string, meters double, match_probability double, match_weight double, evidence large_string, conflict bool, floating_replacement bool, eligible bool, accepted bool, height_recovered bool, cutoff double, score double, class large_string, weak_label int64, fold int64, held_out double, entity_id large_string, cohort large_string, license large_string, light_id large_string`

**S021** · `JSON · attribution, observations`

**S022** · `station_id large_string, entity_id large_string, representative bool, resolution large_string`

**S023** · `source large_string, source_id large_string, name large_string, lat double, lon double, country large_string, year_first_lit int64, year_tower_built int64, year_fresnel_upgrade int64, license large_string, url large_string, year_first_construction int64, year_lens_made int64, year_lens_mention int64, year_station_candidate int64, conversion_evidence_line int64, date_semantics large_string, station_type large_string, status large_string, adm_id large_string, national_id large_string, region large_string, focal_height_m double, tower_height_m double, nominal_range_nm double, light_characteristic large_string, fresnel_order large_string, optic_type large_string, structure_desc large_string, raw_units_note large_string, raw_file large_string, raw_sha256 large_string, m double, gap double, entity_id large_string, similarity double, join_type large_string, heritage_datation large_string, heritage_year_tokens list<element: string>`

**S024** · `JSON · primary, visual_hypotheses, unknown, photo_colours`

**S025** · `JSON · stations, dates, count_ids, default_coordinates, code_conflicts, conflict_basis, prefix_review_sha256, missing_wd_coordinates, identity_conflicts, merimee, multiple_dates, status, vetoed, type_veto, confirmed, hashes`

**S026** · `JSON · inputs, rows, sources, coordinates, candidates, distinct_candidate_stations, sha256`

**S027** · `source large_string, source_id large_string, name large_string, lat double, lon double, country large_string, reported_year_first_lit int64, reported_year_tower_built int64, reported_year_fresnel_upgrade int64, license large_string, url large_string, reported_year_first_construction int64, reported_year_lens_made int64, reported_year_lens_mention int64, reported_year_station_candidate int64, date_semantics large_string, station_type large_string, reported_status large_string, adm_id large_string, national_id large_string, region large_string, focal_height_m double, tower_height_m double, nominal_range_nm double, light_characteristic large_string, fresnel_order large_string, optic_type large_string, structure_desc large_string, raw_units_note large_string, raw_file large_string, raw_sha256 large_string, all_characteristics large_string, sector_count double, sectors_json large_string, has_fog_signal bool, has_racon bool, reported_year_reference_raw large_string, vintage_date large_string, license_tier large_string, continent_region large_string, name_local large_string, geographic_range_nm double, optic_focal_mm double, optic_maker large_string, reported_year_station_established int64, reported_year_install_or_repair int64, reported_year_modernized int64, license_url large_string, source_role large_string, nearest_m double, next_gap_m double, match_basis large_string, candidate_station_id large_string, heritage_datation large_string, heritage_year_tokens list<element: string>, identity_disputed bool`

**S028** · `entity_id string, property large_string, time_value large_string, precision int64, year int16, station_id large_string`

**S029** · `station_id string, count_default bool, has_coordinates bool, dated_first_light bool, dated_tower bool, dated_fresnel bool, main_lights int64, playable_lights int64, mapped_lights int64, example_light_id string, listed_example_light_id string, embedding_row int64, category_only bool, has_visual_agreement bool`

**S030** · `CSV · continent, country, cohort, stations`

**S031** · `JSON · entities, stations, coords, countries, sweden, continents, near_pairs, merged_pairs, conflicts, merged_groups, max_group, dates`

**S032** · `entity_id large_string, source large_string, source_id large_string, cohort large_string, name large_string, lat double, lon double, country large_string, qid large_string, admiralty large_string, nga_id large_string, uscg_id large_string, arlhs_id large_string, p571 int16, tower_height_m double, range_nm double, focal_m double, license large_string, year_first_lit int16, year_fresnel_upgrade int16, year_tower_built int16, country_basis large_string, continent large_string, has_coordinates bool, geometry binary, station_id large_string, resolution large_string, members int64, year_station_established int16, dates_basis large_string, nps_inventory_id large_string, count_id large_string, count_default bool, code_conflict bool, date_license large_string, date_source large_string, year_first_lit_claim_id large_string, year_fresnel_upgrade_claim_id large_string`

**S033** · `entity_id large_string, record_id large_string, light_id string, tower_height_m double, basis large_string, license large_string, shape string, base string, pattern string, focal_m double, station_id large_string, spread_m double, conflict bool, dimension_mm int32, silhouette_basis large_string`

**S034** · `light_id large_string, global_source large_string, perm_ref_source large_string, perm_ref_source_id large_string, perm_ref_license_tier large_string, perm_match_tier large_string, perm_identity_confirmed bool, perm_distance_m double, perm_focal_diff_m double, perm_range_diff_nm double, perm_char_agreement large_string, perm_ref_sector_count double, ref_status large_string, ref_url large_string, ref_license large_string, ref_sha256 large_string, status_evidence large_string, optical_mismatch bool, present_day_claim_allowed bool, suppress_current_display bool, station_id large_string, identity_disputed bool, reference_type large_string, type_incompatible bool, code_conflict bool, direction_review bool`

**S035** · `JSON · labels, mean, std, coefficients, intercept, fit_rows, test_rows, triage_test, category_only_primary, shortlist, encoded, linked, hero_candidates, links`

**S036** · `JSON · records, distinct, raw_llm, guarded, holdout, agreements_including_abstentions, mutual_abstentions, corroborated_rows, photo_vs_text, modified_vetoes, review_mono, unvetoed_mono, remaining_mono, vlm_original, vlm_vs_photo, colour_vetoes`

**S037** · `JSON · heroes, inferred, reviewed, admitted, by_attribute, independent_test_of_final_adjudication`

**S038** · `qid large_string, sha1 large_string, material large_string, site large_string, condition large_string, form large_string, scored bool, reviewed_fine bool, basis large_string, has_adjudication bool`

**S039** · `NumPy · (2556, 1024) float32`

**S040** · `JSON · siglip, joint, monochrome, unvetoed, false_veto, fine, fine_daylight, basic_selected, joint_selected`

**S041** · `sha1 large_string, p_exterior double, top int64, qid string, origin large_string, requested_title large_string, title large_string, descriptionurl large_string, url large_string, thumburl large_string, mime large_string, width int64, height int64, DateTimeOriginal large_string, Credit large_string, Artist large_string, LicenseShortName large_string, UsageTerms large_string, LicenseUrl large_string, Copyrighted large_string, Restrictions large_string, Attribution large_string, station_id large_string, category_only bool, chromatic bool, development bool, license_complete bool, joint_score double, candidate bool, reviewed bool, gallery_decision large_string, before_gallery bool, image_rank int64, embedding_row int64`

**S042** · `JSON · mean, std, intercept, coef, dino_multiplier, n, validation, metrics, threshold, category_threshold, training_scores, test_file`

**S043** · `qid large_string, neighbor large_string, rank int64, cosine double`

**S044** · `JSON · categories, category_pages, category_claims, category_qids, gallery_decisions, dated_alternatives, by_origin, unique_titles, distinct_files, multi_qid_files, eligible_files, eligible_qids, eligible_encoded, covered_qids, pending_files, excluded_after_encoding, excluded_ambiguous_encoded, eligible_by_origin, encoded_by_origin, target_station_count, first_choice_missing, encoded, aligned, shortlist, heroes, by_hero_origin, image_credits_checked, category_scope, human_review, input_hashes, thumbs_digest, assets`

**S045** · `CSV · comparison, region, attribute, rows, clusters, evidence, left_called, left_tp, right_called, right_tp, left_f1, right_f1, delta_f1, valid_draws, delta_p025, delta_p975`

**S046** · `JSON · shape, pattern, base`

**S047** · `sha1 large_string, p_exterior double, top int64, qid string, origin large_string, requested_title large_string, title large_string, descriptionurl large_string, url large_string, thumburl large_string, mime large_string, width int64, height int64, DateTimeOriginal large_string, Credit large_string, Artist large_string, LicenseShortName large_string, UsageTerms large_string, LicenseUrl large_string, Copyrighted large_string, Restrictions large_string, Attribution large_string, station_id large_string, category_only bool, chromatic bool, development bool, license_complete bool, joint_score double, candidate bool, reviewed bool, gallery_decision large_string, before_gallery bool, image_rank int64`

**S048** · `record_id large_string, key large_string, base large_string, pattern large_string, shape large_string, llm_base large_string, llm_pattern large_string, llm_shape large_string, tower_m double, base_basis large_string, pattern_basis large_string, shape_basis large_string, llm_agrees bool`

**S049** · `source large_string, source_id large_string, name large_string, lat double, lon double, country large_string, station_type large_string, source_status large_string, adm_id null, national_id large_string, focal_height_m double, tower_height_m double, nominal_range_nm double, light_characteristic large_string, all_characteristics large_string, sector_count int64, sectors_json large_string, has_fog_signal bool, has_racon bool, structure_desc large_string, year_reference_raw large_string, date_semantics large_string, vintage_date large_string, license large_string, license_tier large_string, url large_string, raw_file large_string, raw_sha256 large_string, reason large_string, characteristic large_string, remarks large_string, range_raw large_string, range_nm double, focal_m double, sectors large_string, shared_nominal_range bool, light_id large_string, station_id large_string, job large_string, shard large_string, status large_string, features double, ground_m double, samples double, kernel_ms double, unobstructed double, shadow double, beyond_horizon double, n_az double, radius_m double`

**S050** · `JSON · status, suppressed, reasons, by_source, sectors, sha256`

**S051** · `light_id large_string, entity_id string, station_id large_string, lat double, lon double, focal_m double, range_nm double, historical_flag bool, reason large_string, sectors large_string, job large_string, shard large_string, status large_string, features double, ground_m double, samples double, kernel_ms double, unobstructed double, shadow double, beyond_horizon double, n_az double, radius_m double`

**S052** · `JSON · layer, strict, candidates, requests, processed, grids, stations_with_grids, sectors, samples, shards, vector_shards, features, max_area_relative_error, ground_tiles, kernel_ms, status, scenario_counts, spectra, colour_methods, sector_flags, line_of_sight_stations`

**S053** · `light_id large_string, station_id large_string, lat double, lon double, focal_m double, job large_string, batch large_string, ground_m double, levels list<element: double>, focal_index int64, water int64, threshold_counts list<element: int64>, unlit_at_max int64, evaluations int64, ms double, sha256 large_string, offset int64, size int64, status large_string, error large_string`

**S054** · `JSON · requests, counts, files, water_cells, cells_evaluated, tiles_in_prior, with_focal, no_water, notice, shape, eye_m, k, step_m, sha256`

**S055** · `JSON · columns, rows`

**S056** · `year int64, n_retrospective int64, lost_retrospective int64, other_retrospective int64, region large_string, pdf_page int64, url large_string, horizontal_difference int64, uncertain_n bool, eligible_for_causal_inference bool, fiscal_year int64, n_report int64, lost_report int64, other_report int64, difference_n int64, difference_lost int64, difference_other int64`

**S057** · `year int64, n int64, lost int64, other int64`

**S058** · `JSON · inputs, assets, source, table, printed_pages, reference, year_basis, horizontal_pass, vertical_pass, comparison_rows, matches, causal_eligible`

**S059** · `year int64, n int64, lost int64, other int64, region large_string, pdf_page int64, url large_string, horizontal_difference int64, uncertain_n bool, eligible_for_causal_inference bool`

**S060** · `site_id large_string, status large_string, signed_m double, east_m double, north_m double, year int64, source large_string`

**S061** · `kind large_string, name large_string, country large_string, lat double, lon double, p571 double, dissolution_claim bool, years_land int64, years_boundary int64, direction_r double, series_ok bool, shift_m double, sen_m_yr double, recent_m double, lc2025_m double, lc2025_status large_string, lc2021_m double, lc2021_status large_string, wc21_m double, wc21_status large_string, lc2020_m double, lc2020_status large_string, wc20_m double, wc20_status large_string, event large_string, event_year int64, event_conflict bool, dem_status large_string, dsm_m double, slope_deg double, zero_posts double, tide_km double, tide_lat double, tide_lon double, tide_usable bool, spring_proxy_m double, wave_km double, wave_lat double, wave_lon double, wave_n int64, wave_usable bool, hs_median_m double, hs_p95_m double, hs_p99_m double, hs_max_m double, gshhg_vertex_km double, another_site_30m bool, pilot bool, followup bool, scene_n int64, scene_land_n int64, scene_land_years int64, matched_n int64, matched_shift_m double, line_valid_n int64, line_pairs int64, line_shift_m double, scene_med_m double, scene_iqr_m double, near_sea bool, paired_land bool, agreement_m double, screen_ok bool, shift_floor_m double, approach_flag bool, review_count int8, station_offset_max_m double, check_position bool, site_id large_string`

**S062** · `site_id large_string, entity_id string, station_id large_string, representative bool, resolution large_string`

**S063** · `JSON · all, annual_rows, buoys, followup, followup_windows, p571_proxy, pilot, raw_land_2years_before_followup, scene_count, scene_status, scene_year, scenes_with_tide, sensitivity, tides, transects, unique_scene_ids, wikidata`

**S064** · `site_id large_string, utc large_string, scene large_string, year int64, collection large_string, green_negative double, valid_fraction double, status large_string, minus_m double, plus_m double, signed_m double, east_m double, north_m double, line_n double, line_m double, line_minus_m double, line_plus_m double, tide_m double`

**S065** · `id large_string, site_id large_string, class large_string, lat double, lon double, meters double, check_link bool`

**S066** · `site_id large_string, status large_string, tile_sha256 large_string, valid_fraction double, elevation_m_odn double, grid_angle_deg double, break_6_m double, break_8_m double, break_12_m double, historical_or_structural_risk bool`

**S067** · `JSON · sites, status, scenarios, sensitivity, calibrated, inputs, source, outputs`

**S068** · `site_id large_string, scenario large_string, polygon_gap_m double, ring_hits int64, inside bool`

**S069** · `qid large_string, sha1 large_string, material large_string, site large_string, condition large_string, form large_string, scored bool`

**S070** · `id large_string, source large_string, name large_string, lat double, lon double, construction_record double, lit_by double, original_id large_string, m double, gap double, entity_id large_string, similarity double, pass_link bool, row_id large_string, from_exclusive double, to_inclusive double, station_id large_string`

**S071** · `id large_string, source large_string, name large_string, lat double, lon double, construction_record double, lit_by double, original_id large_string`

**S072** · `number large_string, name_ja large_string, candidate_station_id large_string, candidate_entities list<element: string>, decision large_string, lighting_label large_string, lighting_date large_string, source_url large_string, source_pdf_page int16, raw_sha256 large_string, review_url large_string, earlier_service_url large_string, earlier_service_sha256 large_string, review_sha256 large_string, evidence_sha256 large_string, in_history_page_6 bool, history_url large_string, history_sha256 large_string, license large_string, license_url large_string, treatment_eligible bool`

**S073** · `order large_string, manufacturer large_string, n_inventory_records int64`

**S074** · `source large_string, source_id large_string, name large_string, lat double, lon double, country large_string, year_first_lit int64, year_tower_built int64, year_fresnel_upgrade int64, license large_string, url large_string, year_first_construction int64, year_lens_made int64, year_lens_mention int64, year_station_candidate int64, conversion_evidence_line int64, date_semantics large_string, station_type large_string, status large_string, adm_id large_string, national_id large_string, region large_string, focal_height_m double, tower_height_m double, nominal_range_nm double, light_characteristic large_string, fresnel_order large_string, optic_type large_string, structure_desc large_string, raw_units_note large_string, raw_file large_string, raw_sha256 large_string, meters double, second_margin_m double, nearest_station_id large_string, similarity double, pass_link bool, station_id large_string, p729_candidate int16, p571 int16`

**S075** · `JSON · url, sha256, main, former_candidates, date_count, matched_nrhp, with_qid, differ_established, established_and_tower_differ, p571_tower, hatteras`

**S076** · `inventory_id large_string, region large_string, pdf_page int64, name large_string, year_site_candidate int16, year_last_tower_candidate int16, ocr_line large_string`

**S077** · `inventory_id large_string, pdf_page int64, region large_string, name large_string, multiple bool, station_raw large_string, tower_raw large_string, original_optic_raw large_string, year_station_established int16, year_tower_built int16, year_original_optic int16, tower_height_m double, material large_string, shape large_string, markings large_string`

**S078** · `inventory_id large_string, pdf_page int64, region string, name large_string, multiple bool, station_raw large_string, tower_raw large_string, original_optic_raw large_string, year_station_established int16, year_tower_built int16, year_original_optic int16, tower_height_m double, material large_string, shape large_string, markings large_string, key string, source_id large_string, lat double, lon double, entity_id large_string, m double, similarity double, catalog_name large_string, p571 int16, same_name bool`

**S079** · `row_id large_string, from_exclusive int64, to_inclusive int64`

**S080** · `reference_id large_string, station_id large_string, rank int64, position_uncertainty_m_est double, upper_m double, lower_m double, inside_if_radius_holds bool`

**S081** · `reference_id large_string, loss_year int64, source_url large_string, license large_string, raw_sha256 large_string, ref_gazetteer_source large_string, ref_gazetteer_license large_string, cause_harmonized large_string, has_fog_mention bool, is_night_mentioned bool, casualty_position_basis large_string, position_uncertainty_m_est double, uncertainty_tier large_string, coincident bool, causal_eligible bool, position_observed bool`

**S082** · `JSON · inputs, outputs, grids, records, quarantined, retained, coincident, radius_nm, pairs, n_near, inner, probes, robust, robust_references, robust_by_state, robust_night, publishable, estimate`

**S083** · `reference_id large_string, station_id large_string, light_id large_string, modern_state large_string, modern_colour large_string, stable_terrain bool, stable_sector bool, modern_n_open int64, modern_n_shadow int64, visible_clear bool, stable_clear bool, all_in_clear_sector bool, visible_haze bool, stable_haze bool, visible_fog bool, stable_fog bool, historical_exposure bool, rank int64, position_uncertainty_m_est double, upper_m double, lower_m double, inside_if_radius_holds bool, robust_probe bool`

**S084** · `station_id large_string, reference_id large_string, distance_m double, loss_year int64, cause_harmonized large_string, source_id large_string, position_uncertainty_m_est double, coincident bool, position_uncertainty_class large_string, is_night_mentioned bool, is_day_mentioned bool, has_fog_mention bool, stable_modern_state large_string, precise_modern bool, episode_year int16, claim_id large_string, episode large_string, relative_year int64, treatment_eligible bool`

**S085** · `JSON · stations_sha256, links_sha256, records, pairs, context_rows, screen, estimable, estimate, traffic_observed, historical_exposure_observed, reasons`

**S086** · `reference_id large_string, source_id large_string, source_name large_string, source_record_id large_string, source_url large_string, raw_sha256 large_string, license large_string, vessel_name large_string, loss_year int64, loss_month int64, loss_day int64, loss_date_precision large_string, cause_harmonized large_string, is_night_mentioned bool, is_day_mentioned bool, has_fog_mention bool, position_uncertainty_class large_string, position_uncertainty_m_est double, coincident bool, causal_eligible bool, decade int64`

**S087** · `light_id large_string, source_id large_string, decade int64, tolerance_m int64, open_reference large_string, shadow_reference large_string, difference_m double`

**S088** · `reference_id large_string, station_id large_string, light_id large_string, modern_state large_string, modern_colour large_string, light_distance_m double, stable_terrain bool, stable_sector bool, modern_n_open int64, modern_n_shadow int64, visible_clear bool, stable_clear bool, all_in_clear_sector bool, visible_haze bool, stable_haze bool, visible_fog bool, stable_fog bool, historical_exposure bool`

**S089** · `JSON · inputs, n, sources, day_mentions, night_mentions, fog_mentions, named_centroids, repeated_positions, nearby, radius_nm, loss_counts_by_radius_nm, linked_stations, grid_pairs, grids, states, open_or_shadow, stable_in_clear_sector, precise_unique_stable, matched_by_tolerance_m, matched_with_first_light, matched_with_lens, light_time_mention, by_time, verified_historical_exposure, publishable, estimate, outputs`

**S090** · `JSON · all_links_with_day, all_coincident_links, all_coincident_losses, all_coincident_with_vv, links_with_day, same_calendar_day, losses, pairs_moving, pairs_vv, pairs_ww, pairs_regime, historical_exposure, traffic_observed, estimate, comparison`

**S091** · `reference_id large_string, station_id large_string, distance_m double, rank int64, year_first_lit int16, year_fresnel_upgrade int16, possible_pure_retrofit bool, loss_year int64, event_time int64, lens_time int64`

**S092** · `claim_id large_string, station_id large_string, has_coordinates bool, episode_year int16, episode large_string, years int64, omit_pre int64, calendar_pre int16, calendar_post int16, reports_years_pre int64, vv_years_pre int64, moving_years_pre int64, moving_vv_years_pre int64, four_regimes_pre bool, loss_records_pre int64, joint_years_pre int64, reports_years_post int64, vv_years_post int64, moving_years_post int64, moving_vv_years_post int64, four_regimes_post bool, loss_records_post int64, joint_years_post int64, common_sources int64, joint_year_sources int64, precise_grounding_sources int64`

**S093** · `CSV · source_volume_id, fiscal_year, section, pdf_page, field, review_subtotal, read_subtotal, sum_body, summary_pdf_page, summary_table, annual_value, agrees_visual, agrees_total_ocr, agrees_body_ocr`

**S094** · `group string, source_volume_id string, pdf_page int64, fiscal_year int64, section string, period string, calendar_month string, is_total bool, is_month bool, is_undated bool, i int64, j int64, field string, scale int64, ocr_units int64, visual_units int64, exact bool, state string, flags list<element: string>, box list<element: int64>, column_review bool, heading_conflict bool`

**S095** · `CSV · group, source_volume_id, pdf_page, fiscal_year, section, column, field, has_undated_row, sum_12_months, sum_body, read_subtotal, review_subtotal, visual_sum_body, internal, printed, months_only_printed, subtotal_match, all_positions_match, visual_complete, visual_consistent, missing_body, internal_with_disagreement`

**S096** · `CSV · fiscal_year, start, end, status, print_year, source_volume_id, title_page, tables, excluded_scans`

**S097** · `JSON · schema_version, source, fiscal_year_end, catalog_snapshot, pdf_page_origin, cell_indices_origin, long_side_pixels, counts, annual_posthoc, external_run, frozen_utc, pyarrow, legacy_method, external_method, input_sha256, output_sha256`

**S098** · `JSON · external, FY1876, external_1876, FY1879, external_1879_1884, FY1880, FY1881, FY1882, FY1884, legacy, FY1888, legacy_development, FY1893, legacy_pilot, FY1896, FY1902, legacy_fresh`

**S099** · `group string, source_volume_id string, pdf_page int64, fiscal_year int64, section string, period string, calendar_month string, is_total bool, is_month bool, is_undated bool, legacy_group string, horizontal_check bool, visual_horizontal bool, vertical_checks int64, printed_checks int64, review_columns list<element: string>, mismatch_columns list<element: string>, number_of_fields int64, person_order_conflict bool, persons_1 int64, persons_2 int64, tonnage_damaged int64, total_loss int64, partial_loss int64, uncertain int64, no_damage int64, total int64, tonnage_lost decimal128(7, 2), crew int64, passengers int64, lives_lost int64, unverified_fields list<element: string>`

**S100** · `CSV · group, source_volume_id, pdf_page, fiscal_year, section, registration_error, raster_sha256_gray8, pages, columns, rows, positions, registration_failures, horizontal, visual_horizontal, all_checks, all_printed, all_cells, all_three, internal, printed, subtotal_match, months_only_printed, all_positions_match, visual_complete, visual_consistent, missing_body, internal_with_disagreement, missing, false_blank, known, known_correct, positive, positive_correct, blank, blank_correct, months, months_correct, undated, undated_correct`

**S101** · `fiscal_year int64, pdf_page int64, j int64, reader large_string, target large_string, expected double, computed double, printed_ok bool, direct_ok bool, internal_ok bool, scope large_string`

**S102** · `group large_string, source_volume_id large_string, pdf_page int64, fiscal_year int64, section large_string, period large_string, calendar_month large_string, is_total bool, is_month bool, is_undated bool, i int64, j int64, field large_string, scale int64, ocr_units double, visual_units double, exact bool, state large_string, flags list<element: string>, box list<element: int64>, column_review bool, heading_conflict bool, second_units double, third_units double, consensus double, agreed_units double, fused double, combined double`

**S103** · `JSON · visual_units, second_units, consensus, changed_positions, two_readers, whole_corpus_including_development, adjudication, inputs`

**S104** · `group large_string, source_volume_id large_string, pdf_page int64, fiscal_year int64, section large_string, period large_string, calendar_month large_string, is_total bool, is_month bool, is_undated bool, i int64, j int64, field large_string, scale int64, ocr_units double, visual_units double, exact bool, state large_string, flags list<element: string>, box list<element: int64>, column_review bool, heading_conflict bool, second_units double, third_units double, consensus double, offset int64, count int64, dotted bool, ink double, gradient double, vlm double, fused double`

**S105** · `entity_id large_string, pharos_name large_string, country large_string, pharos_cohort large_string, lat double, lon double, pharos_p571 int16, n_chronicles int64, n_sources int64, sources_list large_string, best_match_status large_string, open_redistribution_ok bool, year_first_lit int16, year_first_lit_agreement large_string, year_first_lit_sources large_string, year_subsequent_tower_latest int16, subsequent_tower_years_all large_string, has_subsequent_tower bool, year_fresnel_first_installed int16, year_fresnel_upgrade int16, fresnel_install_type large_string, fresnel_order_first large_string, fresnel_agreement large_string, co_new_tower_at_fresnel bool, co_height_change_at_fresnel bool, co_relocation_at_fresnel bool, co_fog_signal_at_fresnel bool, co_fuel_change_at_fresnel bool, co_characteristic_change_at_fresnel bool, pure_fresnel_conversion_candidate bool, p571_minus_first_lit int16, p571_later_than_first_lit bool, p571_equals_subsequent_tower bool, source_urls large_string, station_id large_string`

**S106** · `reference_id large_string, station_id large_string, light_id large_string, modern_grid large_string, colour large_string, light_distance_m double, fresnel_claims large_string, historical_exposure null, modern_clear bool, modern_haze bool, modern_fog bool`

**S107** · `reference_id large_string, station_id large_string, kind large_string, distance_m double, azimuth_deg double, rank int64`

**S108** · `reference_id large_string, same_name_ids int32, spatial_candidate bool, kind large_string, source_volume_id large_string, pdf_page int64, printed_page large_string, event_year double, target_year large_string, label large_string, lat double, lon double, match_method large_string, matched_gazetteer_id large_string, matched_feature_code large_string, same_page_position bool, printed_last_number double, sum_preceding_numbers double, raw_location_asserted bool, causal_eligible bool`

**S109** · `JSON · radius_nm, reference_types, spatial_candidates, references_linked, pairs, stations, grid_pairs, grid_states, grid_pairs_with_retrofit_candidate, historical_exposures, open_event_candidates, sha256`

**S110** · `CSV · group, source_volume_id, pdf_page, fiscal_year, section, method, field, column, sum_12_months, read_subtotal, review_subtotal, internal, printed, subtotal_match, all_13_match`

**S111** · `JSON · development, pilot, fresh`

**S112** · `group large_string, source_volume_id large_string, pdf_page int64, fiscal_year int64, section large_string, period large_string, is_total bool, person_order_conflict bool, persons_1 int64, persons_2 int64, horizontal_check bool, vertical_checks int64, printed_checks int64, review_columns list<element: string>, unverified_fields list<element: string>, total_loss int64, partial_loss int64, uncertain int64, no_damage int64, total int64, tonnage_lost int64, tonnage_damaged int64, crew int64, passengers int64, lives_lost int64`

**S113** · `JSON · model, jobs, renders, unique_pages, sources, iberia_pages, locator_hits, reviewed_blank, locator_eligible, stops, survey`

**S114** · `volume large_string, page int64, start int64, term large_string, source_result large_string`

**S115** · `JSON · pred, frozen, expanded`

**S116** · `JSON · resolution, additional_candidates, with_name, unnamed, near_osm_pair, license`

**S117** · `JSON · attribution, license, source, conflicts_between_queries`

**S118** · `osm_id large_string, wikidata large_string, distance_m double`

**S119** · `osm_id large_string, lat double, lon double, name large_string, wikidata large_string, kind large_string, tower bool, queries list<element: string>, tags large_string`

**S120** · `JSON · attribution, license, url, source_sha256, details_sha256, published, exclusions, compared, exact, mentions_nga, mean, median, rotation_control, matched_request_sha256, all_published, missing_admiralty, by_source`

**S121** · `light_id large_string, osm_id large_string, metres double, source_mentions_nga bool, agreement double, rotated double`

**S122** · `osm_id large_string, lat double, lon double, name large_string, wikidata large_string, kind large_string, tower bool, queries list<element: string>, tags large_string, j int64, m double, gap double, entity_id large_string, similarity double, pass_link bool, resolution large_string, nearest_id large_string, added_id large_string`

**S123** · `JSON · overlap, with_fixed_negatives, light_vs_floating, without_qid, with_qid, without_weak_label, by_source, by_class`

**S124** · `light_id large_string, station_id large_string, osm_id large_string, scope large_string, kind large_string, name large_string, lat double, lon double, ref large_string, reason large_string, remarks large_string, characteristic large_string, range_raw large_string, range_nm double, focal_m double, sectors large_string, job large_string, shard large_string, status large_string, features double, ground_m double, samples double, kernel_ms double, unobstructed double, shadow double, beyond_horizon double, n_az double, radius_m double`

**S125** · `JSON · attribution, license, url, source_sha256, considered, status, scope, sectors`

**S126** · `JSON · inputs, output, rows, references, source, method, clock_sensitivity, verified_positions, eligible`

**S127** · `volume large_string, pdf_page int64, line int64, sha256 large_string, scan_readable int64, single_stranding_verified int64, date_within_fy int64, event_time_verified int64, event_light_category large_string, event_visibility_verified int64, event_visibility_category large_string, location_basis large_string, transcript_issue large_string, overlap_within_38 int64, explicit_stratum bool, causal_eligible bool, review_source large_string, basis large_string, printed_date_reading large_string, reported_clock large_string, place_note large_string, gazetteer_id string, country_code large_string, feature_code large_string, reference_lat double, reference_lon double, position_observed bool, historical_exposure bool, source_credit large_string, solar_30min_min_deg double, solar_30min_max_deg double, solar_30min large_string, solar_60min_min_deg double, solar_60min_max_deg double, solar_60min large_string, solar_90min_min_deg double, solar_90min_max_deg double, solar_90min large_string`

**S128** · `volume large_string, pdf_page int64, line int64, sha256 large_string, text large_string, word_count int64, max_run int64, aligned_share double, event bool, light bool, visibility bool, review bool, causal_eligible bool`

**S129** · `JSON · eligible_pages, read_pages, volumes, lines, supported, joint, visual_review, review_sha256, causal_eligible, sha256`

**S130** · `volume large_string, pdf_page int64, line int64, sha256 large_string, scan_readable int64, single_stranding_verified int64, date_within_fy int64, event_time_verified int64, event_light_category large_string, event_visibility_verified int64, event_visibility_category large_string, location_basis large_string, transcript_issue large_string, overlap_within_38 int64, explicit_stratum bool, causal_eligible bool, review_source large_string`

**S131** · `sha1 large_string, station_id large_string, qid large_string, Artist large_string, Credit large_string, Attribution large_string, LicenseShortName large_string, LicenseUrl large_string, UsageTerms large_string, descriptionurl large_string, url large_string, title large_string, record_id large_string, anchor_basis large_string, height_anchor_mm double, physical_width_known bool, orthographic bool, basis_note large_string, changes large_string, thumb_sha256 large_string, mask_sha256 large_string, job large_string, review large_string, status large_string, score double, quality double, height_px int64, width_px int64, apparent_ratio double, xy_height_units list<element: list<element: double>>`

**S132** · `JSON · inputs, counts, screened, admitted, holdout, controls, models, prompt, conditional_reviews, n_reviewed, withheld_without_review, sha256, unverified`

**S133** · `JSON · doi, outcome, inputs, results`

**S134** · `JSON · casualty_rows, descriptive_ranges, designs, inputs_sha256, layers, origin, outputs_sha256, publishable, selected_passages, uslss_covers, uslss_near_duplicates`

**S135** · `source int16, deck int16, reports int64, moving int64, stationary int64, moving_vv int64, vv_valid int64, ww_valid int64, fog_code int64`

**S136** · `station_id large_string, year int16, reports int64, moving int64, stationary int64, moving_vv int64, inside_rounding int64, vv_valid int64, ww_valid int64, fog_code int64, low_vv int64, high_vv int64, daylight int64, night int64, bright_day int64, bright_night int64, fog_day int64, fog_night int64, observed_dates int64, months int64`

**S137** · `JSON · license, inputs_sha256, original, moving_vv_relaxed, archives, hashes, individual, stations, station_years, station_days, pairs, traffic_observed, historical_treatment, windows, local_days_sha256`

**S138** · `JSON · stations_sha256, links_sha256, raw_pool_sha256, grid_count, excluded, records, pairs, context_rows, screen, estimable, estimate, traffic_observed, historical_exposure_observed, reasons`

**S139** · `reference_id large_string, source_id large_string, source_name large_string, source_record_id large_string, source_url large_string, raw_sha256 large_string, license large_string, loss_year int64, loss_month int64, loss_day int64, loss_date_precision large_string, cause_harmonized large_string, is_night_mentioned bool, is_day_mentioned bool, has_fog_mention bool, position_uncertainty_class large_string, position_uncertainty_m_est double, coincident bool, causal_eligible bool`

**S140** · `reference_id large_string, station_id large_string, distance_m double, rank int64`

**S141** · `volume large_string, left_page int64, side int64, pdf_page int64, line int64, job large_string, ocr_sha256 large_string, text large_string, ended bool, number large_string, parsed bool, name large_string, latitude large_string, longitude large_string, miles large_string, appearance large_string, light_ft large_string, building_ft large_string, years large_string, apparatus large_string`

**S142** · `volume large_string, left_page int64, number large_string, line_left int64, name large_string, latitude large_string, longitude large_string, miles large_string, line_right int64, appearance large_string, light_ft large_string, building_ft large_string, years large_string, apparatus large_string, year_field large_string, printed_year_tokens list<element: string>, lat double, lon double, candidate_station_id large_string, approx_distance_m double, causal_eligible bool, light_ft_first large_string, building_ft_first large_string, years_first large_string, apparatus_first large_string, repeated bool, light_ft_confirmed bool, building_ft_confirmed bool, years_confirmed bool, apparatus_confirmed bool`

**S143** · `JSON · pages, renders, complete, lines, parsed, pairs, first_pass_pairs, by_book, possible_coordinates, candidate_station_links, repeated, agreements, validation, sha256, causal_eligible`

**S144** · `volume large_string, left_page int64, number large_string, light_ft_reference large_string, building_ft_reference large_string, years_reference large_string, split large_string, line_left double, name large_string, latitude large_string, longitude large_string, miles large_string, line_right double, appearance large_string, light_ft large_string, building_ft large_string, years large_string, apparatus large_string, year_field large_string, printed_year_tokens list<element: string>, lat double, lon double, candidate_station_id large_string, approx_distance_m double, causal_eligible bool, _merge dictionary<values=string, indices=int8, ordered=0>, matched bool, light_ft_exact bool, building_ft_exact bool, years_exact bool, legible_years bool, years_sequence bool, method large_string, light_ft_first large_string, building_ft_first large_string, years_first large_string, apparatus_first large_string, repeated bool, light_ft_confirmed bool, building_ft_confirmed bool, years_confirmed bool, apparatus_confirmed bool`

**S145** · `JSON · inputs, sha256, model, threshold, features, gate, provider, external, external_25m`

**S146** · `id large_string, record_id large_string, qid large_string, admitted bool, structure_only_prob double, structure_only bool, context_prob double, context bool, no_qid_prob double, no_qid bool, held_out_provider bool`

**S147** · `m double, gap double, source large_string, source_id large_string, country large_string, station_type large_string, positive bool, id large_string, qid large_string, core bool, extended bool, pred bool, weak_label int64, seen bool`

**S148** · `JSON · inputs, radii, pairs_sha256`

**S149** · `JSON · inputs, scores_sha256, positive, negative, coefficients, intercept, all, without_qid, by_provider, terms, code_sha256, gate`

**S150** · `id large_string, record_id large_string, score double, evaluation large_string, source_class large_string, source large_string, source_id large_string, separation_m double, recheck bool, guarded bool`

**S151** · `USAorder int64, LRR double, LCI90 double, DateRange large_string, BIAS_appli large_string, State large_string, PubLink large_string, site_id string, gap_m double, axis_gap_deg double`

**S152** · `JSON · doi, source, inputs, code, transects, series, links, matched_transects, primary_m, max_degrees, min_transects, radii, posthoc, calibrated, outputs`

**S153** · `site_id large_string, transects int64, min_gap_m double, long_rate_m_yr double, retreat_share double, advance_share double, last_year int64, lat double, lon double, sen_m_yr double, review_count int8, shift_m double, check_position bool, east_m double, north_m double, zone int64, cell_x int64, cell_y int64, radius_m int64, nonoverlap bool`

**S154** · `source_id large_string, lamp_id int64, role large_string, mode large_string, height_m double, fixed_cd double, effective_cd double, published_nm double, expression large_string, rhythm large_string, timing large_string, phases_ms large_string, period_ms int32, predicted_100_cd double, predicted_200_cd double, allard_nm double`

**S155** · `JSON · rows, timing, all_lamps, by_signal, source_sha256`

**S156** · `source large_string, source_id large_string, name large_string, lat double, lon double, country large_string, station_type large_string, status large_string, adm_id null, national_id large_string, focal_height_m double, tower_height_m double, nominal_range_nm double, light_characteristic large_string, all_characteristics large_string, sector_count int64, sectors_json large_string, has_fog_signal bool, has_racon bool, structure_desc large_string, year_reference_raw large_string, date_semantics large_string, vintage_date large_string, license large_string, license_tier large_string, url large_string, raw_file large_string, raw_sha256 large_string`

**S157** · `JSON · generated_utc, new_catalogs_rows, new_sectors_rows, by_source`

**S158** · `source large_string, source_id large_string, sector_idx int64, start_deg double, end_deg double, color large_string, range_nm double, characteristic large_string, license_tier large_string`

**S159** · `JSON · source, years, qualified_weather_stations, locations, within_km, sha256`

**S160** · `station_id large_string, weather_km double, station large_string`

**S161** · `station large_string, lat double, lon double, elevation_m double, days int64, fog_reports int64, mean_le_1nm int64, mean_le_5nm int64, years int64, month_days list<element: int64>, month_fog_reports list<element: int64>, month_mean_le_5nm list<element: int64>, fog_reports_per_100_days double, low_visibility_day_pct double`

**S162** · `record_id large_string, source large_string, kind large_string, timing large_string, signature large_string, audio large_string, racon large_string`

**S163** · `label large_string, footnote large_string, site large_string, character_group large_string, lenticular_mark double, sea_height_m double, millas double, annual_cost_reales double, qualification large_string, observed_status_year int64, operating_claim bool, source_url large_string, attribution large_string, pdf_page int64, printed_page int64, row int64, pdf_sha256 large_string, table_sha256 large_string, basis large_string`

**S164** · `JSON · lista`

**S165** · `label large_string, source_year_from int64, source_year_to int64, submerged_m double, base_lantern_above_water_m double, height_m double, diam_base_m double, diam_tide_m double, diam_tower_base_m double, diam_shaft_top_m double, wall_start_m double, wall_top_m double, door_m double, tower_reales double, lamp_reales double, total_reales double, height_residual_mm int64, height_mm int64, diam_base_mm int32, diam_tide_mm int32, diam_tower_base_mm int32, diam_shaft_top_mm int32, source_url large_string, attribution large_string, pdf_page int64, printed_page int64, row int64, pdf_sha256 large_string, table_sha256 large_string, basis large_string`

**S166** · `record_id large_string, light_id large_string, entity_id string, range_nm double, lat double, lon double, focal_m double, station_id large_string, reason large_string, sectors large_string, job large_string, shard large_string, status large_string, features double, ground_m double, samples double, kernel_ms double, unobstructed double, shadow double, beyond_horizon double, n_az double, radius_m double`

**S167** · `JSON · batch_sha256, directional_vetoes, ids, report, sha256`

**S168** · `fid_opt large_string, light_id large_string, kind large_string, colour large_string, visibility_nm int64, geodesic_km2 double, cell_km2 double, geometry binary`

**S169** · `JSON · batch_sha256, ids, report, sha256`
