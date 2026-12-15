# Datos complementarios para PharosAtlas

Corte local del 15 de diciembre de 2026. La unidad son las **14.744 estaciones con posición y recuento habilitado** de 0.5.6, incluidas luces menores e históricas. Una estación puede tener varios aparatos y ediciones. Calcular los incrementos sobre la unión por `station_id`. La ampliación se puede retirar completa sin alterar la base.

Hay **3.681 estaciones con ganancia medible** en 92 códigos geográficos (24,97 % del mapa). Se cuentan una sola vez cuando se obtiene programa, ritmo variable, tiempos sin suposiciones, cuenca principal, ilustración previamente ausente o atributo documental nuevo. `new_coverage` indica esta unión. El recuento ampliado `any_extra` llega a 3.777 e incluye segundas observaciones de luces, revisiones P18 y fichas finlandesas adicionales. No añadir esos casos al incremento neto. Suecia, Finlandia y Estados Unidos reúnen 2.344 de los 3.681 casos. No hay gasto nuevo en Modal.

## Entrada para consultas

En `data/processed/atlas_extra/`, `map_coverage.parquet` contiene una fila por estación. `by_country.parquet` cuenta coberturas por código. `atlas_extra.duckdb` incluye índices por estación, observaciones, enlaces, permisos y procedencia. Los vectores completos se leen desde GeoParquet, FlatGeobuf o PMTiles. `manifest.json` registra las columnas, el tamaño, las filas, las huellas y el resultado de la comprobación en DuckDB-WASM. `SHA256SUMS` cubre también ese manifiesto. Los datos, las miniaturas y las dependencias locales están fuera de Git.

```sql
ATTACH 'data/processed/release/pharos.duckdb' AS original (READ_ONLY);
ATTACH 'data/processed/atlas_extra/atlas_extra.duckdb' AS extra (READ_ONLY);
SELECT s.station_id, s.name, s.country, p.signature, p.timing, p.source,
       p.url, p.license, c.sea_view, c.lake_estimate, c.potential_id
FROM original.counted_stations s
JOIN extra.map_coverage c USING (station_id)
JOIN extra.programs p USING (station_id)
WHERE c.new_program AND p.variable
ORDER BY s.station_id;
```

En DuckDB se pueden consultar las alternativas y los atributos por separado. Evitar unir simultáneamente los hechos y los aparatos sin agruparlos antes.

```sql
SELECT count(*) FILTER (WHERE new_coverage) AS net_gain,
       count(*) FILTER (WHERE base_rhythm OR new_rhythm) AS rhythms,
       count(*) FILTER (WHERE base_hero OR extra_image_sha1 IS NOT NULL) AS illustrated
FROM extra.map_coverage;

SELECT station_id, decision, subject_note, link_status, camera_gap_m, title,
       descriptionurl, Artist, Credit, Attribution, LicenseShortName, LicenseUrl, UsageTerms
FROM extra.photo_options
ORDER BY station_id;
```

El índice conserva las claves de cada tipo de dato. Las ópticas nuevas enlazan por `light_id`, las fotos por `sha1` y los hechos documentales por `claim_id`. La estación común no acredita que la fotografía, la luz y la torre pertenezcan a la misma época.

## 1. Luz, ritmo y visibilidad

| Cobertura por estación | 0.5.6 | Incremento | Unión |
|---|---:|---:|---:|
| Programa reproducible, incluida la luz fija | 10.729 | 1.523 | 12.252 |
| Ritmo variable | 10.244 | 1.207 | 11.451 |
| Ritmo sin suponer duraciones | 6.214 | 578 | 6.792 |
| Superficie principal modelada a nivel del mar o ya incluida en el mapa | 8.394 | 131 | 8.525 |
| Misma luz con programa y tres escenarios | 8.201 | 131 | 8.332 |

La procedencia de las 1.523 incorporaciones suma 1.169 en Wikidata P1030, 322 en Väylävirasto, 22 en la Guardia Costera de Canadá, siete en Kystverket, dos en SHOM y una en BSH. Abarcan 71 códigos geográficos. Suecia y Finlandia concentran 1.045 altas. Hay además 77 observaciones finlandesas para estaciones ya atendidas. Conservar las ediciones por separado.

**Tiempos.** Entre las altas hay 331 ciclos publicados, 223 isofases de mitades iguales, 653 con periodo explícito y duración ilustrativa de los pulsos, y 316 luces fijas. Las primeras dos categorías suman 554 estaciones. Otras 24 ya contaban con reproducción aproximada y pasan a tener una alternativa con tiempos publicados. `signature.steps` expresa nivel, milisegundos y color si alterna. La fase absoluta se desconoce. La amplitud o frecuencia de un tono sintetizado carece de significado histórico.

**Controles.** Exigir una identidad sin conflicto, descartar señales compuestas ambiguas, periodos supuestos, extinciones, disoluciones y discrepancias identificadas en el contraste. Para las autoridades nacionales se usan nombre o identificador y distancia con separación de candidatos. Para P1030 exigir una entidad única, una sola posición y una sola característica. `excluded.parquet` registra los motivos de exclusión dentro de ese universo. En un contraste separado de 3.982 estaciones ya servidas, la clase, los grupos y el periodo concuerdan en 3.723 y la comparación con colores en 3.685. Las fuentes pueden compartir procedencia y documentar ediciones distintas. `timing_control.parquet` documenta los pares y `timing_control.json` el desglose por país. Evitar interpretar estas tasas como precisión de las 1.523 altas.

**Reconocimiento.** `pulse_index.parquet` reduce cada ciclo óptico a la secuencia mínima de encendido y apagado, independiente del instante de comienzo. Excluye periodos o anchos inferidos, luz fija y cambios de intensidad sin apagado. Hay 1.154 secuencias en 6.779 estaciones. Para 4.770 existe otra estación comparable a 25 km o menos y 1.169 comparten al menos una secuencia dentro de ese radio. Se cuentan estaciones distintas, con distancia geodésica WGS84. `isolated=true` significa ausencia de comparadores. No equiparar la sonificación de una luz a una grabación ni a un aviso de niebla. Se mantienen aparte las señales acústicas documentadas en 0.5.6.

### Evidencia geográfica

- `finnish/lamps.parquet` incluye 399 luces nocturnas con sector enlazado directamente al aparato. Se exigen nombre, distancia ≤25 m, diferencia ≥50 m con el siguiente candidato y un único aparato principal de noche en una ayuda fija. De 326 candidatas sin huella, 131 admiten proyección con cota cero y altura libre positiva. Se conserva el alcance nominal compartido entre colores en 113 de ellas, señalado por `shared_nominal_range`.
- `inland/` mantiene **153 estimaciones lacustres experimentales** fuera de las cifras anteriores. En los otros 195 casos de altura fallida, se busca la moda de GLO-30 en un radio de 500 m sobre agua de ambas ediciones de WorldCover. Se exigen 80 muestras, coincidencia ≥92 %, agua a ≤120 m, cota entre 10 y 300 m y altura libre positiva. Para validar, entre 500 y 850 m se exigen ≥80 puntos del plano y ≥92 % de agua. Se usa la componente conexa anclada al punto húmedo próximo. Hay 18 fallos de altura, 15 de plano y nueve de validación exterior. El nivel instantáneo y el contorno más allá del anillo no se han validado de forma independiente. En esta capa `source_dsm_m` es relativo al agua local.
- Ambas carpetas contienen `metrics.parquet`, `photometry.json`, `model.json`, `NOTICE.txt` y `views.{parquet,fgb,pmtiles}`. La simulación en CPU aplica refracción 0,13, observador a 5 m, 720 rayos más los límites de sector, pasos de 30 m, curvatura y Allard para 20, 5 y 1 millas náuticas. En total 189.446.934 muestras radiales. Se conservan 1.193 y 1.014 identificadores de geometría, respectivamente, a cada nivel 8–10. La sombra lleva visibilidad 0. Los polígonos simplificados sirven para representación.
- `potential_id` enlaza otros 550 programas de Wikidata con tres escenarios **hipotéticos** ya calculados en `release/potential/`. Se desconoce el sector. No sumar estos enlaces como nuevas cuencas geométricas.

## 2. Registro visual independiente

**Usar `photo_options.parquet` para las alternativas.** Sus 780 filas cubren otras tantas estaciones del mapa sin foto principal en 61 códigos geográficos. Hay 608 exteriores de la selección local, 64 exteriores adicionales, 98 imágenes de contexto y 10 de archivo. En el primer grupo `subject_note` indica, entre otros casos, 12 ruinas y seis monumentos. Las 780 son alternativas revisadas por IA. No se ha confirmado la identidad de forma independiente. Conservar `identity_confirmed=false`, `human_validated=false` e `is_hero=false`. Tratar los campos de crédito como texto de terceros.

| Unión por estación cartografiada | Estaciones |
|---|---:|
| Principales originales | 2.515 |
| Principales con las 277 P18 opcionales sin revisar de la base | 2.792 |
| Principales con los 672 exteriores revisados | 3.187 |
| Principales y todas las alternativas revisadas | 3.295 |

De las 277 P18, se conservan 122 en la selección final. El complemento añade **658 estaciones que tampoco tenían alternativa P18**, de ellas 550 con exterior. Al sustituir la lista sin revisar, la mejora neta sobre las 2.792 es de 503. Usar las filas de `photo_options` en lugar de acumular ambas listas.

La [revisión de 1.086 miniaturas locales](photo_extra.md) propuso 617 estaciones. Se pudo contrastar la posición de 214 imágenes y se apartaron nueve por superar cinco kilómetros. De las 608 restantes, 101 coincidían por estación con las 273 de la búsqueda adicional descrita a continuación. Se dio prioridad a la ficha local con revisión de vínculo. Se verificó la ausencia de vetos previos por SHA-1 y por SHA-256 de miniatura. En el conjunto final hay 269 imágenes con distancia comprobable y 57 coincidencias con la cola antigua. La posición puede ser la de la cámara. Sin coordenadas se conserva un valor nulo.

### Búsqueda adicional de imágenes en Commons

`illustrations.parquet` presenta como máximo una alternativa por estación sin principal y sin alternativa P18 anterior. `image_review.parquet` guarda decisiones positivas y negativas. Los créditos individuales se conservan en `Artist`, `Credit`, `Attribution`, `LicenseShortName`, `LicenseUrl`, `UsageTerms` y `descriptionurl`. Aplicar las condiciones de cada archivo. Evitar incorporar las licencias de imágenes al núcleo de datos.

Se inspeccionaron por IA 350 miniaturas sin uso previo en el triaje de 0.5.6, a partir de la categoría P373 y el nombre de la estación. Coincidieron 117 archivos con una cola histórica cancelada y se marcaron mediante `previously_queued`. Esa cola no interviene en la selección, orden ni descarga. También se consultó la propiedad P180 en Commons para 4.513 entidades sin triaje. Se verificó la declaración en la revisión de la página y se revisaron 38 miniaturas atribuibles. Se conservaron las huellas de las 388 lecturas en [category_review.csv](../pipeline/atlas_extra/category_review.csv).

Del conjunto, 120 candidatas visuales disponían de coordenadas auxiliares. Se apartaron cuatro a más de cinco kilómetros, incluso si la distancia podía corresponder al punto de toma. Se eligieron 117 vistas exteriores, 143 de contexto y 13 de archivo, en 273 estaciones de 47 códigos geográficos. Se trata de opciones de ilustración sin verificación humana de identidad. Las 2.515 estaciones cartografiadas con foto principal y vecinos DINOv2 de la base permanecen intactas. El número de alternativas no mide el de nuevas fotos principales.

## 3. Arquitectura e historia

`heritage.parquet` selecciona hechos permisivos identificados como nuevos frente al inventario completo. Excluye registros de corroboración, coincidencias exclusivamente regionales, distancias conocidas superiores a 50 m, duplicados de identidad, conflictos de valores únicos, fuentes con licencia contradictoria y mediciones finlandesas de altura de marca o lámpara. Se conservan `source_record_id`, `semantic_scope`, `temporal_guard`, `identity_tier`, `color_source_guard`, licencia, autoría, localizador y huellas. La huella japonesa apunta al original identificado por la lista de fuentes de la Guardia Costera. La columna de color de un ítem Wikidata puede referirse al conjunto y no identifica por sí sola el color del fuste.

De las 14.735 declaraciones permisivas del [inventario documental](heritage_extra.md) quedan **8.391 declaraciones nuevas en 2.342 estaciones** de 28 códigos geográficos. Hay 1.596 estaciones con arquitectura al excluir el operador y el color genérico de Wikidata, 950 con historia, 464 con datos patrimoniales y 149 con óptica. Los grupos se solapan. Se recuperan 740 patrones de pintura o marcas diurnas, 644 formas y 41 materiales. Entre los campos sin valor previo equivalente se incluyen 148 alturas de torre, 101 órdenes de lente y 27 años de construcción. Una orden no fecha una conversión a Fresnel. Las 32 fechas de encendido documentadas de torres no acreditan por sí solas el primer encendido de la estación. Mantener la protección patrimonial, la fecha de obra, la inauguración, la sustitución y el censo separados.

`finnish/marks.parquet` aporta una lectura paralela de las fichas de las ayudas fijas. Los años de obras se conservan en lista. La geometría de una marca puede describir un tablero y `lamp_above_ground_m` mide la altura de la lámpara sobre el suelo. Esta vista puede solaparse con los hechos de patrimonio. No sumar las dos fuentes por filas.

## Verificación del corte

La comprobación de la base conserva sus 2.490 huellas SHA-256 y 4.876.825.833 bytes. El complemento ocupa 200.082.412 bytes en este corte, incluida la base DuckDB, los vectores y los ficheros de auditoría de `data/processed/atlas_extra/`. La verificación de sus 38 huellas se completa con seis de la selección local de fotografías y nueve de la extracción documental. DuckDB-WASM v1.5.4 lee ambos catálogos en modo de solo lectura y conserva las 14.744 claves de mapa.

Pasaron las 44 pruebas nuevas. La suite global registró 435 pruebas superadas y una omitida por requerir GPU NVIDIA. El control de CUDA comparó las huellas guardadas del piloto original. La ampliación se calculó en CPU.

## Reproducir desde caché

Utilizar el entorno local del [procedimiento de verificación](../pipeline/README.md). Se necesita la entrega original, las fuentes locales, los insumos de patrimonio y fotografía, los recortes ópticos, los índices de búsqueda y las miniaturas con sus metadatos. No se necesita Modal.

```sh
"$P" -m pipeline.heritage_extra.build
"$P" -m pipeline.photo_extra.build
"$P" -m pipeline.atlas_extra.finland
"$P" -m pipeline.atlas_extra.visibility --model
"$P" -m pipeline.atlas_extra.lakes
"$P" -m pipeline.atlas_extra.package
"$P" -m pipeline.atlas_extra.package --verify
"$P" -m unittest pipeline.atlas_extra.test_atlas pipeline.heritage_extra.test_heritage_extra pipeline.photo_extra.test_photo_extra
```

El modo de adquisición separado se limita a los orígenes permitidos. `visibility --fetch` usa las 55 huellas de [glo30.json](../pipeline/atlas_extra/glo30.json). Los módulos `photos --limit 350`, `depicts --limit 4513 --media`, `gallery --fetch` y `options --fetch` emplean el cliente de Wikimedia con límites compartidos. Si cambian los archivos o la selección, repetir la revisión de las imágenes afectadas antes de empaquetar. El índice de búsqueda de Commons cambia con el tiempo. El inventario congelado es el que permite reproducir estas decisiones.

Corte local para exploración. Sin certificación humana, autorización para navegación ni conclusión causal. Mantener créditos de Väylävirasto, Copernicus, ESA WorldCover y las fuentes individuales. La redistribución requiere revisar las condiciones de cada capa y archivo.
