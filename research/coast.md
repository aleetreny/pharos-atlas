# Oleada 4 · Distancia al agua y exposición costera

Extracción local del 15 de diciembre de 2026. **Uso exploratorio para priorizar inspecciones patrimoniales.** La variable observada es la posición de una frontera entre píxeles de agua y tierra. Una marea, un banco de arena, la espuma, un dique, una sombra o una obra portuaria pueden moverla. No se han medido el borde superior del acantilado, la pérdida de cimentación ni la probabilidad de colapso.

## Resultado del cribado

**Se calcularon 6.264 series de distancia al agua y 4.832 recuentos de exposición.** El filtro de acercamiento señala 27 posiciones para inspección sobre el terreno o en ortofotografía de distintas fechas. Doce proceden de Wikidata y quince son ayudas candidatas. Esta selección no estima cuántos faros están perdiendo terreno.

| Cobertura | Posiciones | Wikidata | Wikidata con P571 de 1300 a 1913 |
|---|---:|---:|---:|
| Coordenadas utilizables | 15.010 | 9.734 | 3.136 |
| Frontera detectada en al menos dos años, incluidos puntos sobre agua | 13.213 | 8.686 | 2.854 |
| Distancia terrestre en al menos dos años | 8.365 | 5.477 | 2.100 |
| Distancia terrestre en los nueve años | 6.995 | 4.639 | 1.839 |
| Series con dirección coherente y sin conflicto histórico conocido | 6.264 | 4.069 | 1.554 |
| Cumplen todos los filtros de revisión | 4.832 | 3.087 | 1.148 |
| Acercamiento por encima del umbral de sensibilidad | 27 | 12 | 2 |

El recuento de señales toma los valores 0, 1, 2 y 3 en 1.123, 2.023, 1.600 y 86 posiciones respectivamente. Ninguna reúne las cuatro condiciones. En las otras 10.178 posiciones está vacío. Si se supone una pendiente de playa de 1:50, 1:20 o 1:10, el número de señales de acercamiento cambia a 12, 27 o 34. En 2025, de las 15.010 posiciones, 8.028 tienen distancia terrestre, 5.039 están clasificadas sobre agua y las demás tienen otra causa de exclusión. Los diques y escollos pueden quedar por debajo de la resolución.

## Universo y calidad de posición

La instantánea contiene 10.093 fichas de Wikidata. Se excluyeron 359 sin una pareja de coordenadas utilizable. A las 9.734 restantes se añadieron 5.276 filas de `classified.parquet` etiquetadas como `coastal_candidate`. Las 5.812 luces `linked` se enlazan a 5.770 QID existentes mediante `station_map.parquet`. En 2.407 enlaces la distancia supera 30 m y se marca `check_link`. Para ellos la medición es del QID, no de la coordenada hidrográfica. Las 15.010 posiciones de trabajo incluyen posibles duplicados, ayudas menores, faros históricos y aguas interiores. La bandera `another_site_30m` avisa de otro identificador a 30 m o menos. No se ha incorporado OSM.

De las 3.136 posiciones con P571 entre 1300 y 1913 se eligió para contraste internacional la de P571 menor por código de país disponible, sin declaración P576 y desempatando por QID. Son 99 casos adicionales a 16 lugares piloto. P571 solo sirve para muestrear registros potencialmente antiguos. No acredita protección patrimonial ni primer encendido. Esta muestra favorece fichas documentadas.

La coordenada queda fija en todas las imágenes. Los emplazamientos que requieren revisión por cercanía entre registros o discrepancia de más de 30 m con una luz vinculada quedan señalados en `check_position`. Un valor falso no certifica la posición. Para [Rubjerg Knude](https://naturstyrelsen.dk/nyheder/2019/november/nu-bliver-rubjerg-knude-fyr-genaabnet), trasladado 70 m en octubre de 2019, y [Orfordness](https://orfordmuseum.org.uk/orford-ness/), demolido en julio de 2020, se conservan las observaciones sin calcular cambios atribuidos al edificio. También se excluye del cambio toda ficha con P576. Se anotan los traslados anteriores de [Cape Hatteras en 1999](https://www.nps.gov/caha/learn/historyculture/movingthelighthouse.htm), [Belle Tout en 1999](https://www.belletoutlighthouse.co.uk/history/), [Gay Head en 2015](https://www.gayheadlight.org/about-the-lighthouse/history/history-of-the-gay-head-lighthouse/) y [Highland en 1996](https://www.nps.gov/caco/learn/news/national-park-service-to-host-a-highland-light-rededication-ceremony.htm). En [Atafona](https://www.noticias.uff.br/momento/2004/149/momentouff149.pdf#page=4) se documentaron traslados previos a la serie sin fijar su año. El [Australian National Maritime Museum](https://www.sea.museum/en/society-and-water/a-wandering-light) acredita que la antigua torre de Cape Bowling Green fue retirada en 1987. Se veta atribuirle cambios físicos en la posición del cabo (`Q109239459`). La ficha de 1987 (`Q5034597`) permanece separada. El resto queda como `unchecked`. No se verificó la posición de cada torre mediante ortofotografía.

## Qué contienen las mediciones

- **Series anuales.** Ventanas COG de 161 × 161 píxeles de [Esri, Impact Observatory y Microsoft](https://livingatlas.arcgis.com/landcover/) para 2017–2025. Son clasificaciones de Sentinel‑2 a 10 m, clase 1 para agua. Se excluyen nubes, nieve y falta de datos. El [producto incorpora tratamiento temporal](https://registry.opendata.aws/io-lulc/), por lo que la repetición de una frontera entre años puede proceder del algoritmo. [ESA WorldCover](https://esa-worldcover.org/en/data-access) v100 de 2020 y v200 de 2021 aporta agua permanente de clase 80 basada en Sentinel‑1 y Sentinel‑2. Se compara cada versión con el mismo año de Esri. Se evita estimar cambio restando versiones de WorldCover.
- **Geometría.** Se conservan masas de agua conexas por cuatro vecinos, de al menos 40.000 m² y en contacto con el perímetro del recorte. Se calcula la distancia mínima al segmento común entre una celda de agua y una terrestre. Se exige un borde a 750 m o menos, margen respecto a los límites del recorte y ausencia de datos desconocidos entre el punto y la distancia medida. El signo negativo identifica origen sobre agua y se excluye de las distancias terrestres. En WGS84 se ajustan por separado los metros por grado con las curvaturas del elipsoide. En UTM se usan metros de cuadrícula. Los decimales son de cálculo.
- **Control marino.** En [GSHHG 2.3.7](https://www.soest.hawaii.edu/pwessel/gshhg/), resolución alta y nivel 1, se densifican líneas a intervalos de hasta 0,005° y se busca el vértice más próximo sobre la esfera. La distancia de 2 km descarta muchos lagos y ríos interiores. No demuestra conexión hidráulica con el mar y puede excluir islotes pequeños. Esta geometría generalizada no determina la distancia local.
- **Relieve.** [Copernicus GLO‑30](https://doi.org/10.5270/ESA-c5d3d65) aporta cota del modelo de superficie y pendiente de Horn de 3 × 3 celdas centrada en el poste más próximo. Se respeta el espaciado de longitud variable. Hay 12.025 pendientes, 2.921 ventanas con nueve ceros cuya pendiente se dejó nula, 37 sin tesela y 27 en borde. Los ceros parciales se cuentan en `zero_posts`. Pueden mezclarse relieve, edificación y mar. El DSM no proporciona la pendiente de la playa.

## Escenas originales y marea en la muestra inicial

Se guardaron 2.070 ventanas de 2.011 escenas L2A distintas para 115 lugares. De ellas, 550 corresponden al piloto. [Earth Search v1](https://github.com/Element84/earth-search/blob/main/docs/collections/sentinel-2-l2a.md) suministra COG B03 y B08 a 10 m y SCL a 20 m. Los JSON de cada consulta conservan URL, fechas, activos, escala y metadatos. Se muestrean mayo–septiembre en el hemisferio norte y enero–abril en el sur, entre las 14 escenas con menos nubes por tesela devueltas, con separación mínima de diez días y cupo anual de cuatro escenas piloto o dos internacionales. Se excluye el procesamiento 05.09. Se completa Collection 1 con la colección anterior para los huecos indicados en los comandos. En el piloto la búsqueda de 2016 devolvió cero escenas. Solo hubo ocho ventanas de 2023 en toda la extracción. No hay cobertura homogénea.

Para una ventana de 1.640 m de lado se exige SCL 4, 5 o 6 en al menos el 80 %. Se expande la máscara de exclusión dos píxeles de 10 m. Se aplican escala y desplazamiento de reflectancia una sola vez, se respeta `earthsearch:boa_offset_applied` y se apartan escenas con más de la mitad de las reflectancias verdes disponibles negativas. Con suma de bandas mayor de 0,01 se calcula NDWI = (B03 − B08) / (B03 + B08). Se usan umbrales 0 y ±0,1. Se rechazaron en lectura 724 ventanas por SCL y 16 por borde de tesela. De las almacenadas, 867 dan distancia terrestre, 120 sitúan el punto en agua y 699 tienen oclusión por píxeles desconocidos. Se apartaron 23 casos en revisión radiométrica. Para reconstruir este corte hay que excluir de `scenes.parquet` las posiciones con `followup=true` en `coast.parquet`. Las métricas globales incluyen el lote adicional. En 774 ventanas terrestres con ambas alternativas válidas, la diferencia absoluta entre umbrales extremos tiene mediana de 9,2 m y p90 de 39,8 m.

El método complementario fija la dirección hacia el borde de WorldCover 2021 cuando queda entre 20 y 630 m. Se transforma esa dirección a cada UTM. En cinco transectos separados 10 m se exige un único paso de tres muestras terrestres a cuatro acuáticas a ±150 m del borde de referencia. Se requieren al menos tres transectos válidos con dispersión máxima de 40 m. Esto admite nubes alejadas de la sección. El trazado depende de la referencia de 2021 y puede omitir migraciones grandes. Hay 749 medidas en 67 lugares.

Se calculó la marea astronómica de 1.966 ventanas a la hora UTC de paso con nueve armónicos de [HAMTIDE11a](https://www.geo.uni-hamburg.de/en/service/icdc/data/ocean/hamtide.html), descargados de [ICDC Hamburgo](https://icdc.cen.uni-hamburg.de/thredds/catalog/ftpthredds/hamtide/catalog.html). Se usa la celda válida más cercana en M2 hasta 25 km, amplitudes en metros, fases de Greenwich y factores nodales de UTide 0.3.1. Frente a [NOAA CO‑OPS](https://api.tidesandcurrents.noaa.gov/api/prod/) en junio de 2024, con 720 niveles horarios relativos al nivel medio local por estación, se obtuvieron los siguientes resultados.

| Mareógrafo | Separación, km | Error absoluto medio, m | Correlación |
|---|---:|---:|---:|
| Duck 8651370 | 7,4 | 0,118 | 0,957 |
| Montauk 8510560 | 8,9 | 0,272 | 0,597 |
| Monterey 9413450 | 2,3 | 0,050 | 0,996 |

Se retienen las banderas originales, incluidas tres horas con marca 1,0 en Monterey. Las observaciones contienen también meteorología y posibles diferencias de datum. Dada la sensibilidad al [régimen intermareal](https://www.nature.com/articles/s43247-023-01001-2), se emparejan observaciones con una diferencia de marea modelada ≤0,20 m, al menos cuatro años de separación, distancias de 10 m o más y variación entre umbrales de hasta 20 m con ambos sobre tierra. Para la frontera más próxima se limita también el cambio de dirección a 30°. Se priorizan los intervalos largos sin reutilizar observaciones y se requieren tres pares para dar una mediana. El umbral de 0,20 m puede ser inferior al error del modelo. Los cambios mantienen incertidumbre por viento, oleaje, fase local y pendiente.

- Hay 83 emplazamientos con distancia terrestre en por lo menos dos años. Se obtienen 19 cambios por proximidad y 16 por transecto fijo. Los 16 cambios de transecto están entre −10 y +10 m, insuficientes para distinguir erosión del error de clasificación.
- Cape Hatteras tiene una única medida admisible de proximidad y 23 de transecto, con cuatro pares y mediana de −10 m. En Tazones son tres pares y −10 m. En Belle Tout, tres pares y 0 m. El resultado no acredita estabilidad en Belle Tout. En Rubjerg Knude y Orfordness el evento documentado impide publicar una variación de la torre.

## Contraste dirigido de los acercamientos

La primera pasada señaló 28 posiciones. Se congeló la lista en `pipeline/coast/followup.py` y se obtuvo un lote adicional de 502 recortes L2A para ellas. Se buscaron tres escenas por año en 2018, 2019, 2020, 2024, 2025 y 2026. El contraste histórico excluyó la antigua torre de Cape Bowling Green. Se amplió el cupo a ocho para las dos fichas restantes con P571 de 1300 a 1913, Winterton y Atafona. Se seleccionaron los casos después de examinar el producto anual y ambos métodos usan Sentinel‑2. Este contraste permite detectar discrepancias. No proporciona una validación independiente del índice.

De las 27 señales que permanecen, nueve admiten al menos tres pares de transecto. En seis se observa acercamiento, en dos alejamiento y en una una mediana de cero. Las otras 18 no se pueden contrastar con ese criterio. En dos casos hay además tres pares o más por distancia mínima.

| Registro | Cambio en mapas anuales, m | Transecto, m | Pares de transecto | Distancia mínima, m | Pares de distancia mínima |
|---|---:|---:|---:|---:|---:|
| Winterton, Q8026534 | −66 | −60 | 7 | −46 | 5 |
| Atafona, Q41701948 | −33 | −30 | 7 | −13 | 4 |
| Sixaola, Q60667417 | −68 | −80 | 3 | — | 1 |
| Aganokawaguchi, Q125931678 | −37 | +5 | 6 | — | 1 |
| Kandi, nga:112-25113 | −87 | +2,5 | 4 | — | 2 |

**Winterton es el caso más consistente de los dos históricos.** La distancia mediana reciente del producto anual es de unos 372 m. La [Environment Agency](https://environment.data.gov.uk/shoreline-planning/unit/SMP6/6.14) describe un litoral de playa y dunas móviles. La distancia al frente de agua se reduce en los siete pares de transecto. Al retirar un año de observación cada vez y volver a emparejar con `matched_pairs`, la mediana varía de −65 a −55 m. La siguiente tabla permite comprobar cada par en `scenes.parquet`. Los intervalos tienen duraciones distintas. La estimación no es una tasa de retroceso del terreno.

| Inicio | Final | Diferencia de marea modelada, m | Cambio de distancia, m |
|---|---|---:|---:|
| 2018-09-26 | 2026-07-09 | −0,16 | −70 |
| 2019-07-03 | 2026-08-13 | −0,16 | −50 |
| 2018-09-01 | 2025-08-15 | +0,12 | −70 |
| 2018-08-05 | 2025-06-19 | +0,05 | −60 |
| 2020-07-20 | 2026-07-29 | +0,19 | −40 |
| 2018-08-22 | 2024-07-19 | −0,05 | −70 |
| 2019-07-23 | 2024-08-08 | +0,11 | −60 |

En Atafona la mediana de transecto pasa a −10 m si se retira 2019. La luz NGA vinculada queda a unos 96 m del QID y en Sixaola la diferencia es de 114 m. En ambos se necesita revisar la posición física antes de hablar de exposición de la torre. Aganokawaguchi y Kandi muestran por qué no se debe convertir el filtro anual en un titular sobre erosión.

En conjunto se almacenaron 2.572 ventanas de 2.459 escenas distintas en 143 posiciones. Hay 1.083 distancias terrestres, 1.037 mediciones de transecto y 2.468 mareas calculadas. En 105 posiciones se observa una distancia terrestre en dos años o más. Con el filtro de tres pares quedan 21 cambios de proximidad y 25 de transecto.

## Oleaje y contraste instrumental

Se extrajo HTSGW de [NOAA GFS‑Wave](https://registry.opendata.aws/noaa-gfs-bdp-pds/), campo de análisis de altura significativa combinada de mar de viento y de fondo a 0,25°, a las 00 UTC de los 1.461 días de 2022–2025. El índice de 30 de noviembre de 2022 apuntaba 2.361 bytes antes del registro. Se recuperó la envolvente GRIB2 y se comprobaron variable, unidades, fecha, hora, horizonte cero y geometría de cada campo. Se elige una única celda próxima con datos el 90 % de los días 15 de cada mes. Se conservan cuantiles si está a 40 km o menos y aporta al menos el 90 % de días. Cumplen 13.119 posiciones. Son estadísticas de una muestra diaria regional. La frecuencia omite picos intradiarios y la cuadrícula omite abrigo local y transformación del oleaje. No se estiman periodos de retorno.

Se cotejaron 4.356 fechas de 2024 con 14 [boyas de NDBC](https://www.ndbc.noaa.gov/data/historical/stdmet/) usando [WVHT](https://www.ndbc.noaa.gov/faq/wavecalc.shtml) a ±30 minutos. Error absoluto medio de 0,226 m, sesgo modelo menos boya de −0,128 m y correlación 0,960. El p99 agrupado fue 4,76 m en el modelo y 5,14 m en las boyas. La infravaloración de los extremos importa para la priorización. Las boyas cubren aguas estadounidenses y no constituyen validación mundial independiente de la asimilación.

## Criterio de revisión y calibración

En las clasificaciones anuales Esri se exigen siete de nueve distancias terrestres, al menos dos de 2017–2019 y dos de 2023–2025, sin distancias negativas o cero y con longitud media del vector de dirección unitario ≥0,9. Las direcciones usan los ejes de la cuadrícula UTM de la tesela. Se excluyen los conflictos históricos conocidos. `shift_m` es la mediana del último trienio menos la del primero y `sen_m_yr` es la mediana de las pendientes entre pares de años. Un signo negativo indica acercamiento del agua clasificada. Las distancias mínimas pueden corresponder a puntos distintos de una ensenada.

La escala de discrepancia procede de 3.741 fichas de Wikidata cerca del mar, sin conflictos de fecha y con origen terrestre en los dos mapas de 2021. Se reservaron celdas de un grado cuando `(17 × floor(lon) + 13 × floor(lat)) mod 5 = 0`. El p90 de la diferencia absoluta en las celdas restantes fue de 27,03 m. Redondeado hacia arriba en pasos de 10 m, con un mínimo de 20 m, da 30 m. En 818 posiciones de celdas reservadas con los dos mapas de 2020, mediana de 8,29 m, p90 de 23,11 m y 94,25 % dentro de los 30 m. El contraste mide acuerdo entre productos que comparten sensores. No hay levantamientos topográficos independientes que validen la tasa.

El recuento `review_count` solo se calcula con serie válida, tierra en 2025, distancia al vértice marino ≤2 km, discrepancia entre productos ≤30 m en 2021, DSM positivo, oleaje y marea utilizables. Cada condición siguiente suma una señal de revisión.

1. Distancia terrestre reciente ≤100 m.
2. Cota de superficie ≤10 m.
3. P99 de altura significativa ≥4 m.
4. Mediana de pendientes negativa y acercamiento mayor que el máximo entre 30 m y la excursión horizontal hipotética de una playa 1:20 con rango de mareas vivas aproximado por dos veces la suma de las amplitudes M2 y S2.

El recuento de 0 a 4 es una regla de revisión explícita, sin pesos aprendidos, probabilidades ni umbrales de seguridad. Un nulo significa que el caso no se pudo evaluar. La última condición es una prueba de sensibilidad. La pendiente de la playa y las horas de las imágenes del compuesto anual se desconocen. Un acantilado alto y erosionable puede obtener pocos puntos. No debe interpretarse una baja puntuación como ausencia de peligro.

## Entrega y huellas de esta ejecución

El directorio `data/processed/coast/` contiene 13.786.684 bytes de productos antes de los manifiestos. La caché de `data/raw/coast/` suma 1.916.870.995 bytes lógicos. Todo cabe dentro del límite de 8 GB. Las tablas y ventanas están excluidas de Git. Los SHA-256 de entradas y salidas quedan en `manifest.json`, con las versiones usadas y el hash del listado completo. `SHA256SUMS` cubre 186.911 archivos de código, datos crudos y procesados. El informe no forma parte del listado.

| Archivo en la carpeta de entrega | Uso | SHA-256 |
|---|---|---|
| `coast.parquet` | 15.010 filas, clave `site_id`, posición, coberturas, alertas y recuento | `49ad342554021c8b9588dde8d7053bff853833b30670af0675a11acee6ffe5b6` |
| `station_map.parquet` | 11.088 enlaces de `classified.id` a `site_id` | `032e47fa07c2f1889b495a549e10ea63505060f0417c80b8d92b7f60a23a3f28` |
| `annual.parquet` | 165.110 filas, clave `site_id, source, year`, estados y vectores en metros | `713bd6d26fe3c9c7cadafd943f7a94383daac3157c0b96ddeae4f757d7223fa5` |
| `scenes.parquet` | 2.572 filas, clave `site_id, scene`, UTC, NDWI, transectos y marea | `bd04a48a6c11343b9a9dd407f60bc7db6b9335ed74bd81284823a5fb7c0f9401` |
| `metrics.json` | Cobertura, exclusiones, validación y sensibilidad | `3beec9d7585d4b5016b801bc54ee2c722bfce7eb6353d6399d594679d4fe753e` |
| `SHA256SUMS` | Listado de archivos con rutas desde la raíz del repositorio | `c56e9c484a289df22dce6cbfb431b354f6c0d91c1c4f5de209176f93e1d98071` |
| `manifest.json` | Inventario, tamaños y entorno | `dedd6777cc1ff1ab43e3b5ab43e12e0a9b1017c77116b8f9fe1abe9198baf935` |

En `annual.parquet`, `source=lc` identifica Esri y `source=wc` WorldCover. En `coast.parquet` una ficha de Wikidata conserva su QID y una candidata sin enlace conserva su ID hidrográfico. Para una consulta editorial hay que inspeccionar `event`, `check_position`, `kind`, `screen_ok`, `line_pairs` y las observaciones, conservando nulos y avisos. El cribado no sustituye la comprobación de que exista la torre. Si se modifica la instantánea de coordenadas, se deben regenerar las ventanas afectadas en una caché nueva.

## Reproducibilidad

Desde la raíz del repositorio. `freeze` guarda la instantánea inicial de posiciones, enlaces y hashes. En una reproducción desde caché se omiten todas las descargas y se parte de los archivos de `data/raw/coast/`. Antes de regenerar puede verificarse el estado con `python -m pipeline.coast.audit --verify` usando el intérprete indicado. La descarga fresca puede cambiar si se reindexan escenas o cambian fuentes. Los hashes de COG recortados corresponden a las ventanas locales con su georreferencia, sin implicar que se haya descargado y comprobado el fichero remoto completo.

```sh
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD/_local/opticsdeps:$PWD:$PWD/_local/coastdeps"
py=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
uv pip install --python "$py" --no-cache --target _local/coastdeps --no-deps utide==0.3.1

"$py" -m pipeline.coast.inputs freeze wc21 dem --pilot
"$py" -m pipeline.coast.inputs wc21 dem wc20 --jobs 12
"$py" -m pipeline.coast.annual --pilot
"$py" -m pipeline.coast.annual --jobs 16
"$py" -m pipeline.coast.sentinel --jobs 8
"$py" -m pipeline.coast.sentinel --legacy --years 2016 2017 2022 --jobs 4
"$py" -m pipeline.coast.sentinel --legacy --years 2023 --jobs 4
"$py" -m pipeline.coast.sentinel --international --years 2018 2020 2021 2023 2025 2026 --quota 2 --jobs 8
"$py" -m pipeline.coast.sentinel --international --years 2019 2024 --quota 2 --jobs 6
"$py" -m pipeline.coast.sentinel --international --legacy --years 2022 2023 --quota 2 --jobs 6

"$py" -m pipeline.coast.followup

# Con la caché completa, estos módulos usan los archivos locales.
"$py" -m pipeline.coast.ocean
"$py" -m pipeline.coast.waves
"$py" -m pipeline.coast.tides
"$py" -m pipeline.coast.measure dem wc20 wc21 lc2017 lc2018 lc2019 lc2020 lc2021 lc2022 lc2023 lc2024 lc2025 scenes
"$py" -m pipeline.coast.summary
"$py" -m unittest pipeline.coast.test_coast
"$py" -m pipeline.coast.audit
"$py" -m pipeline.coast.audit --verify
```

La distribución debe conservar `NOTICE.txt` y `GSHHG_LICENSE.txt`. Las ventanas proceden de Sentinel‑2 modificado, WorldCover, Esri/Impact Observatory y GLO‑30. Deben revisarse por separado los términos de HAMTIDE, de la copia histórica de NGA y de los derivados de GSHHG antes de redistribuir el conjunto. No se ha usado Modal.
