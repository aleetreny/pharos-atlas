# Reproducción del corte local de PharosGlobal

El [contrato de datos](../docs/FRONTEND_DATA_CONTRACT.md) describe el contenido que se puede consultar. [La auditoría](../research/audits/FINAL_COMPLETENESS_AUDIT.md) fija qué puede afirmarse con esos datos. El directorio de entrega no se publica automáticamente.

El [complemento opcional del atlas](../research/atlas_extra.md) se consulta desde `data/processed/atlas_extra/atlas_extra.duckdb` por `station_id`. Incluye programas ópticos, cuencas adicionales, alternativas fotográficas y atributos documentales. Su manifiesto y sus capas son independientes del corte congelado 0.5.6.

## Verificación desde la raíz del repositorio

Se necesita la caché local de originales, inferencias, referencias y procesados. Los datos pesados se excluyen de Git. Un clon vacío no reproduce los archivos sin esas instantáneas y los sitios de origen pueden cambiar. El siguiente bloque no inicia trabajos en Modal. Usa el entorno científico existente en este equipo.

```sh
export P=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD/_local/opticsdeps:$PWD:$PWD/_local/coastdeps:$PWD/_local/ocrdeps:$PWD/_local/tiles:$PWD/_local/deps"
"$P" -m pipeline.checks
```

El verificador comprueba las pruebas de cada fichero en procesos separados, el inventario, los hashes, el contrato, las capas secundarias, las consultas en DuckDB-WASM, la lectura de los PMTiles por GDAL, el piloto CPU frente a los hashes CUDA y los cargos por aplicación. Requiere el registro de costes conciliado. Escribe `data/processed/checks.json` y `data/processed/vector_audit.json`. La omisión de la prueba local de GPU aparece en el resultado. Para verificar únicamente la integridad del paquete se puede ejecutar `"$P" -m pipeline.release --verify` sin la caché original.

Componentes empleados en este equipo, sin presuponer que estén instalados en otras máquinas.

- Python 3.12, NumPy 2.5.5, pandas 3.1.2, SciPy 1.18.1, scikit-learn 1.10.0, statsmodels 0.15.0, PyArrow 26.0.1, DuckDB 2.0.1 y GeoPandas 1.2.1.
- Splink 5.0.0, sqlglot 30.40.0 y RapidFuzz 3.14.7 en `_local/deps`. Rasterio 1.5.2 y PMTiles 3.8.2 en `_local/opticsdeps`. Pyogrio 0.13.0, Shapely 2.2.0, pyproj 3.8.0, UTide 0.3.1, mapbox-vector-tile 2.3.0 y pyclipper 1.4.0.
- Poppler para inspección y rasterización de PDF, RapidOCR ONNX Runtime 1.4.4, ONNX Runtime 1.32.0, OpenCV 5.1.0 y Pillow 13.0.0. Los modelos de GPU se fijan en los módulos de cada tarea.
- Node con `@duckdb/duckdb-wasm@1.33.1-dev57.0` en `_local/wasm`. El motor informa v1.5.4. Los módulos se resuelven localmente mediante `NODE_PATH` en el verificador.

## Reconstrucción de la entrega local

Con todas las inferencias disponibles y las lecturas de referencia en `research/validation/`, el siguiente bloque reconstruye el paquete sin descargar fotos ni recalcular CUDA. Los agregados visuales dependen del inventario de medios y de la [revisión de miniaturas](../research/validation/gallery.md), cuyos hashes se comprueban también en las fotos descartadas. Si cambia una foto principal se tendrá que comprobar antes que existan su evaluación detallada, la máscara cuando proceda y su revisión. Los identificadores de estación de la proyección revisada se generan dentro de la tarea de empaquetado.

```sh
"$P" -m pipeline.fabric.build &&
"$P" -m pipeline.encyclopedia index structures details &&
"$P" -m pipeline.visual_regions &&
"$P" -m pipeline.silhouettes &&
"$P" -m pipeline.media_coverage &&
"$P" -m pipeline.projection &&
"$P" -m pipeline.role_holdout &&
"$P" -c 'from pipeline.estonia import audit; audit()' &&
"$P" -m pipeline.release &&
"$P" -m pipeline.contract &&
"$P" -m pipeline.blind_score &&
"$P" -m pipeline.checks
```

La [revisión fotográfica adicional](../research/validation/dated_alternatives.csv) fija los identificadores, rangos dentro de cada QID y huellas de las 54 alternativas del corte 0.5.2. Los resultados remotos se conservan como `enc-10`, `detail-11` y `outline-07`. La evaluación compara los vetos anotados antes de predecir y los criterios de triaje congelados. Cambiar las fotos obliga a regenerar todo el índice y las relaciones de vecindad. El procedimiento de caché no requiere relanzar los modelos.

Los lotes de 0.5.3 se fijan en `recovery_053_targets.csv` y `recovery_054_targets.csv`. Para recuperar miniaturas ausentes ejecutar `"$P" -m pipeline.recovery recovery_053` y después `"$P" -m pipeline.recovery recovery_054`. Las salidas de inferencia de los dos lotes están en `enc-11/12`, `detail-12/13` y `outline-08/09`. La opción `index --extend-gallery recovery_054` solo se usó para incorporar los votos a la galería. Los votos están versionados. Al verificar se reconstruye la selección sin consultar las predicciones del lote correspondiente.

### Segunda reserva emparejada de texto e imagen

Con la entrega 0.5.5 ya generada, `"$P" -m pipeline.blind_pairs` reconstruye los tres lotes de evaluación con la [selección congelada](../research/validation/blind_protocol.md). Las 500 parejas y las fotos de ajuste se comprueban por identidad de estación, plantilla de texto y píxeles. El directorio local `data/processed/research_only/blind_pairs/` conserva las copias de lectura y sus créditos. No copiarlo a la entrega pública. Las salidas de inferencia `pilot.json`, `body.json` y `colour.json` pertenecen a trabajos ya realizados. `"$P" -m pipeline.blind_score` reproduce resultados e intervalos en CPU con esas tres salidas, las lecturas por agentes y la entrega local. No vuelve a ejecutar modelos ni actualiza el catálogo.

Para una validación externa posterior, cada lector trabaja con una copia de su subdirectorio de tareas, sin las tablas de enlace o resultados. Los campos y vocabularios siguen el protocolo. Las copias se mantienen en el entorno local con acceso a los créditos por separado. `blind_text.csv` conserva las columnas y el orden de `text/tasks.csv` excepto la descripción. `blind_photo.csv` conserva las columnas y el orden de `photo/tasks.csv`. Los dos CSV completados van en una subcarpeta de `data/processed/research_only/blind_pairs/readers/`. El evaluador admite la ruta completa de esa subcarpeta mediante `--reader-directory` y guarda el resultado en `results/`. El filtro de color previo a la inferencia sigue fijo. La procedencia del nuevo par de lecturas queda como `external_unverified` hasta comprobarla. Se preservan intactos los formularios vacíos, los informes de IA y los datos del producto.

La tabla `hybrid/daymarks.parquet` se genera durante el empaquetado. La prueba posterior de los términos de patrón se reconstruye con `"$P" -m pipeline.pattern_probe`. Requiere los ficheros de la entrega y las miniaturas originales. Las lecturas se conservan en [pattern_photo.csv](../research/validation/pattern_photo.csv). Las pruebas comparan las observaciones y los enlaces canadienses con el [resultado registrado](../research/validation/pattern_check.json).

### Otros contrastes independientes

El [contraste australiano](../research/coast_au_protocol.md) se ejecuta con `"$P" -m pipeline.dea_fetch` y `"$P" -m pipeline.dea` tras la construcción de la capa costera. El primer paso recupera y registra las consultas WFS. El segundo verifica las huellas, utiliza la caché si está completa y conserva observaciones emparejadas solo con el mismo calendario. También repite el cálculo en las posiciones de las ayudas con las ventanas originales de Sentinel-2 y el entorno geoespacial indicado al inicio.

El [contraste estonio](../research/estonia.md) utiliza las señales y las estaciones ya consolidadas. Para reproducir desde los originales procesados ejecutar `"$P" -m pipeline.signals`, `"$P" -m pipeline.components`, `"$P" -m pipeline.physical` y `"$P" -m pipeline.estonia`. El último paso recupera las fichas oficiales ausentes de la caché. Para repetir el filtro de fechas marítimas y el cruce de ventanas se usa `"$P" -m pipeline.maritime_screen` antes de empaquetar.

La [transferencia por proveedor](../research/roles.md) se reproduce con `"$P" -m pipeline.transfer`, `"$P" -m pipeline.role_audit --holdout`, `"$P" -m pipeline.role_holdout` y por último `"$P" -m pipeline.role_osm`. El orden evita usar OSM en el entrenamiento. Requiere los registros y la [reserva oficial](../research/holdout_aids.md). Las clases originales de la prueba histórica se restauran en memoria sin modificar los registros nacionales. Los controles de entrega comprueban la exclusión de los proveedores con restricciones.

Para reconstruir la [cronología](../research/episodes.md) se conserva fuera de Git la base congelada en `data/processed/reference_040/global/`. Verificar los nueve ficheros contra [reference_040.json](../research/validation/reference_040.json). Es la entrada de la revisión y se mantiene separada de la salida de `release`. Se necesitan las decisiones en CSV, las instantáneas de catálogos de `namo` y `scots`, los censos y los escaneos de ENPC. `"$P" -m pipeline.crownlights.build` reconstruye los casos de Canadá y Nueva Zelanda desde caché. `"$P" -m pipeline.auslights.run_all` y `"$P" -m pipeline.usdates.build` reproducen las dos revisiones nacionales adicionales sin volver a consultar las fuentes. `"$P" -m pipeline.japan` recupera los documentos de la Guardia Costera japonesa si faltan y comprueba el inventario. Al empaquetar se verifica por coordenadas de página la [lectura de fichas](../research/japan.md) contra las copias locales. La conciliación incluye la [revisión de derechos](../research/validation/uscg_claim_rights.csv), la fuente NPS para Raspberry Island y el [control de episodios de EE. UU.](../research/validation/us_episode_review.csv). `projection` concilia las evidencias con la estación y `episode_support` verifica los cruces al empaquetar.

Para reconstruir [los partes históricos](../research/shiplogs.md), `"$P" -m pipeline.shiplogs` descarga los tres archivos de GDEX si faltan. `"$P" -m pipeline.shiptracks` comprueba la serie y la indexa por año. `"$P" -m pipeline.shipweather` produce los agregados. El empaquetado comprueba sus huellas y vuelve a evaluar el cruce con los eventos fechados. `observability` genera las ventanas de disponibilidad por estación y contrasta los resultados con los diagnósticos agregados.

`release` construye en un directorio temporal, comprueba claves e integridad, ejecuta las consultas en WebAssembly y finalmente sustituye el directorio anterior. Algunos archivos de origen inmutables y de entrega pueden compartir inodo. No editar sus bytes en el sitio. Al sustituir un archivo, crear uno nuevo y renombrarlo. El hash de un contenedor DuckDB puede variar al regenerar los índices. Volver a generar el contrato y verificar cada corte. No se garantiza identidad binaria entre versiones de GDAL, DuckDB o las bibliotecas numéricas.

## Dependencias entre etapas

La tabla identifica los módulos de `pipeline`. Los informes enlazados incluyen entradas, censos, comandos y excepciones. Los controles publicados corresponden al corte local y no se heredan al actualizar una fuente.

| Etapa | Origen y orden de cálculo |
|---|---|
| Inventario | `sources` con tareas `nga uscg wikidata osm hotham`, `registry`, `lights`, `signals`, `link` y `classify`. `bulletins` verifica disponibilidad. [Nacionales](../research/national.md), [vigencias](../research/vintages.md) y [regionales](../research/regional.md) conservan sus propios manifiestos. |
| Identidades | `nps`, `chronology`, `catalog`, `stations`, `components`, `registers`, [crónicas](../research/chronicles.md), `events`, `physical`, `dimensions` y [materiales](../research/fabric.md). `transfer`, `support` y `contextual` solo evalúan. `projection` escribe en `reviewed/global`, dejando intacto el inventario base de las evaluaciones. |
| Relieve | [Piloto CPU](../research/optics.md), `cuda_check` y `world` para las mallas. `world_export` y `atlas_optics` consolidan cada capa. Los modos `--potential`, `--additional`, `--hydro` y `--odbl` se procesan por separado. `tilepack world potential additional hydro odbl` crea las teselas por escenario. `relief` consolida los umbrales residuales. [Limitaciones físicas](../research/audits/AUDIT_WAVE_2.md). |
| Imágenes | `commons` para P18 y `commons --categories 10000 --list-only` para las páginas P373. `category_metadata` procesa los títulos directos en lotes y `triage` aplica los criterios de atribución y selección. `vision` codifica las miniaturas nuevas. `attributes` procesa descripciones y fotos. `profiles` segmenta candidatas con altura. Las etiquetas de evaluación permanecen separadas. [Protocolo](../research/audits/AUDIT_WAVE_3.md). |
| Historia | [Archivos](../research/archives.md), `ocr`, `transcripts`, `spreads`, `passage_ocr`, `incident_context` para verificar anclajes y horas solares antes de empaquetar, [tablas](../research/cells.md) y [validación mensual](../research/monthly_corpus.md). `monthly_audit` comprueba las lecturas y `annual` contrasta la recopilación posterior. [Siniestros](../research/maritime.md), [Irlanda](../research/irish_places.md), `maritime_screen`, `irish_screen`, `replicate` y [diseños](../research/designs.md). No copiar las simulaciones al paquete. |
| Costa | [Secuencia Sentinel y oleaje](../research/coast.md), `escarpments`, `england`, `usgs` y `dea`. Los escenarios de Inglaterra, los transectos históricos de EE. UU. y la serie satelital miden fenómenos distintos. |

La reproducción desde caché de los archivos primarios usa `"$P" -m pipeline.archives.run_all --from-cache`. Cambiar los archivos de partida invalida las relaciones por hash y requiere repetir las verificaciones dependientes. Las credenciales y las descargas originales quedan fuera de Git.

Para los [anexos canadienses](../research/canada_inquiries.md) se necesita la caché de OCR por columnas. Ejecutar `"$P" -m pipeline.canada_inquiries.build_all` y después de `maritime_screen` ejecutar `"$P" -m pipeline.canadian_screen`. Las [cinco discrepancias impresas](../research/validation/canada_dates.csv) se contrastan contra las páginas originales y no se usan para ajustar los días.

Para el índice de [investigaciones](../research/judgments.md) ejecutar `"$P" -m pipeline.inquiries.run_all --from-cache` y `"$P" -m pipeline.case_index` con las dos pruebas de generación, los dos lotes de selección y el PDF y XML originales en caché. El índice reutiliza las inferencias existentes. Los intervalos y los episodios suplementarios quedan en tablas distintas.

## Facturación y procedencia

Los trabajos remotos se lanzan desde su propio módulo como `__main__` con `MODAL_PROFILE=alejandrotreny100`, el cliente Modal 1.6.3 separado en `_local/modal` y un identificador de trabajo nuevo. [El lanzador](accelerator.py) comprueba la reserva antes de ejecutar y registra el cierre incluso si falla el cálculo. [El libro](MODAL_BUDGET_LEDGER.md) incluye también los intentos fallidos. Se conserva la reserva completa hasta que aparezca el coste bruto en la facturación. Para conciliar los cargos existentes sin lanzar inferencia se usa `"$P" -m pipeline.budget` con el CLI de Modal en el PATH. Repetir una ejecución pagada añade un cargo. Los trabajos cerrados no se vuelven a enviar durante la verificación local.

Los impresos franceses requieren la referencia congelada en `data/processed/reference_055/global/` de [0.5.5](../research/validation/reference_055.json). Regenerar los hechos con `"$P" -m pipeline.fr_optics.build` desde las copias locales o añadir `--fetch` para recuperar las ausentes. La [revisión](../research/fr_optics.md) incluye una segunda comprobación de los cambios de sistema. La proyección vuelve a comprobar los escaneos y sus huellas.

## Insumos del cierre 0.5.6

La [galería](../research/validation/gallery.md) usa las inferencias ya guardadas de `enc-13`, `detail-14` y `outline-10`. La cohorte 056 está completa. La selección complementaria se conserva únicamente para comprobar el universo inicial. Las 424 descargas parciales se retiraron al limpiar el espacio de trabajo. Quedaron fuera de `commons/thumbs`, de los modelos y del paquete. Para repetir los controles se usa la caché cerrada, sin ampliar la galería.

La reconstrucción de `separate/flan` requiere el paquete ya calculado en `data/processed/census_optics/bundle/`, sus huellas y las mallas locales de `grids/`. La orden de generación original fue `"$P" -m pipeline.census_optics --fetch`. Con las 45 teselas y los índices en caché basta `"$P" -m pipeline.census_optics` si es preciso recuperarlo. El empaquetador verifica la edición de F-LAN, el diccionario y la correspondencia por año. Reconstruye las comprobaciones de posición solo en la rama SHOM. Véase [el alcance de las geometrías](../research/census_optics.md).
