# USLSS · Lectura por celdas de los cuadros mensuales

**En las 11 páginas del piloto se reproducen 105 de 110 subtotales impresos (95,45 %) y 106 de 110 sumas internas (96,36 %).** El lector local solo alcanza 103 y 104, respectivamente. Dos desempates con las salidas guardadas de Qwen explican la mejora. El margen sobre el 95 % es de una sola columna. En cuatro páginas adicionales de 1902, sin Qwen, se reproducen 39 de 40 subtotales y coinciden 519 de 520 celdas.

Estas cifras describen los ejemplares leídos. Las 11 páginas sirvieron para ajustar el método. Las cuatro adicionales comparten volumen y tipografía con una página del piloto. La lectura visual de control fue independiente de las predicciones pero la hizo el mismo agente que programó el lector. Falta una segunda persona y una prueba con volúmenes nuevos antes de extrapolar el rendimiento.

## Qué se midió

Cada tabla contiene 12 meses, de julio a junio, y una fila Total. Cada una aporta exactamente diez columnas. Para medir el acuerdo con el **impreso** se suman las doce predicciones mensuales y se comparan con la transcripción visual previa de la fila Total. La comprobación **interna** compara esa suma con el OCR de Total. La prueba **horizontal** suma las cuatro primeras clases y compara con la quinta, también en la fila Total. La prueba **13 de 13** exige que coincidan los doce meses y el subtotal con la lectura visual, sin ningún desconocido. Un mes ausente hace fallar ambas sumas. Las columnas de puntos, las erratas posibles y las lecturas débiles permanecen en el denominador.

| Muestra y método | Impreso | Interna | Horizontal | Total leído igual al visual | 13 de 13 | Celdas coincidentes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1888 · Qwen previo | 35/50 | 34/50 | 54/65 | 49/50 | 33/50 | 624/648 |
| 1888 · CPU | 49/50 | 49/50 | 65/65 | 50/50 | 44/50 | 644/648 |
| 1888 · CPU con desempate | 50/50 | 50/50 | 65/65 | 50/50 | 45/50 | 645/648 |
| Piloto · Qwen previo | 38/110 | 49/110 | 64/143 | 78/110 | 37/110 | 1.025/1.430 |
| Piloto · CPU | 103/110 | 104/110 | 142/143 | 109/110 | 96/110 | 1.412/1.430 |
| Piloto · CPU con desempate | **105/110** | **106/110** | **143/143** | **109/110** | **98/110** | **1.414/1.430** |
| Adicional · CPU | 39/40 | 39/40 | 52/52 | 40/40 | 39/40 | 519/520 |

En el piloto coinciden 1.305/1.320 celdas mensuales y 1.170/1.186 cifras positivas contando los subtotales. Se identifican los 244 blancos punteados y ninguna cifra positiva se convierte en blanco. En 1888 coinciden 125/125 blancos y 520/523 positivos. En las cuatro páginas adicionales coinciden 105/105 blancos y 414/415 positivos. Cada grupo contiene una columna íntegra de puntos, en las páginas PDF 409, 304 y 385 respectivamente. El piloto previo de Qwen pierde 20 posiciones y lee como blanco 80 positivos en las 11 páginas.

**Cuadrar las sumas no valida cada celda.** Ocho de las once páginas pasan todas las comprobaciones internas y horizontales. Solo seis coinciden por completo con la lectura visual. De las 110 columnas de la propia transcripción visual, 13 no cuadran internamente, sobre todo donde la tinta confunde 3 y 8. Una discrepancia admite tanto un fallo del OCR como una lectura visual equivocada o una errata de imprenta. La referencia se conserva tal como se leyó.

## Separación de muestras y decisiones

- **Desarrollo.** Se usa sin modificar `research/validation/uslss1888.txt`, páginas PDF 401, 409, 415, 422 y 429. Dos posiciones marcadas con −1 quedan fuera únicamente de la métrica por celda legible. Entran los 50 subtotales. Tres columnas completas de la referencia discrepan de su propio subtotal y otras dos contienen un desconocido.
- **Piloto.** Son todas las páginas de `pipeline.monthly.HELD`, cinco de 1893, cinco de 1896 y una de 1902. Se transcribieron visualmente por posición en `pipeline/cells/review.txt` antes de consultar las predicciones por celda, sin completar números por diferencia. Después se inspeccionaron errores y se ajustaron la segmentación, las confusiones tipográficas y los criterios de desempate. Se trata de evaluación tras ajuste.
- **Comprobación adicional.** En el PDF de 1902 se ubicaron las otras cuatro tablas homólogas por el encabezado y las líneas, en la parte inferior de las páginas 368, 373, 379 y 385, tablas 14, 26, 39 y 52. Tras fijar el lector y los perfiles se transcribieron a mano las 520 posiciones en `pipeline/cells/fresh.txt` antes de ejecutar el OCR sobre ellas. No se reajustó el reconocimiento después. En ambos ficheros un punto representa los puntos de relleno. Cada bloque empieza con la página PDF y continúa con 13 filas en orden físico.
- **Contraste posterior.** Se leyeron aparte pasajeros, tripulación y vidas perdidas de los 20 resúmenes anuales por naturaleza del siniestro. `pipeline/cells/summaries.csv` incluye las páginas y números de tabla. Estos datos sirven para auditar rótulos y discrepancias. No entran en el reconocimiento, el desempate ni el cálculo de aciertos.

## Cómo se obtiene la lectura

1. Poppler renderiza el PDF original en gris a 4.200 píxeles de lado mayor. Se usa la mitad superior para las primeras 16 páginas y la página entera para las cuatro tablas inferiores. Los encabezados, la región y las proporciones de columna están revisados manualmente para estos formatos. No hay detector general de títulos.
2. OpenCV localiza tres líneas horizontales por apertura morfológica. La anchura de la regla del subtotal registra las diez columnas. Se ajustan los límites a las divisorias verticales que sobreviven y se estima la pendiente local entre cabecera y subtotal. Cada cifra pertenece a uno de 130 rectángulos. Si la estructura no encaja, el proceso falla antes de publicar resultados parciales.
3. La proyección de tinta en la mitad alta separa dígitos de comas y puntos. El paso de imprenta permite subdividir caracteres pegados. Solo se interpreta como cero de relleno una celda sin dígitos con tres o más puntos bajos y escasa tinta superior. Un recorte vacío o destruido queda como desconocido. Se conserva la diferencia entre puntos y un cero escrito.
4. Se etiquetaron visualmente 890 recortes de **dígitos individuales** en otras páginas de los mismos volúmenes, 402 de 1888, 292 de 1893, 397 y 398 de 1896 y 364 de 1902. En `glyphs.txt` constan página PDF, dígito, x, y, ancho y alto. Se compara cada carácter con ejemplos del mismo volumen sobre ventanas de 18 × 32 píxeles con desplazamientos de hasta cuatro píxeles horizontales y dos verticales. En 1896 se contrastan además las formas medias del 3, 5 y 8 y el travesaño del 4 frente al 1. Las distancias y márgenes no son probabilidades calibradas.
5. El desempate solo considera un 1 u 8 que tenga un 3 como segunda opción a distancia ≤ 0,015. Al menos dos pasadas guardadas de Qwen deben leer el mismo número alternativo completo y cada una concordar con el lector en seis de los otros ocho campos mensuales ajenos al total. Se exige una alternativa única. Se excluyen la fila Total, la quinta columna, blancos y ausencias. Las escalas distintas del mismo modelo pueden compartir errores. Qwen vio la tabla entera en sus pasadas originales. Se conserva por separado el resultado exclusivamente local.
6. La selección aritmética histórica de `monthly.quality` se reproduce solo para comparar el piloto anterior. El lector y el desempate no usan los subtotales objetivo, las sumas calculadas ni las referencias visuales. El módulo de auditoría calcula los indicadores una vez fijadas todas las predicciones.

Los únicos cambios de Qwen son julio de 1888, página 401, tonelaje dañado 13.051 → 13.053, y en la página 410 de 1896, septiembre, vidas perdidas 8 → 3, y noviembre, pérdida parcial 89 → 39. En el piloto hay 94 celdas con algún emparejamiento débil. Solo tres de los 16 desacuerdos visuales del piloto llevan esa alerta. La confianza por carácter sola es insuficiente para seleccionar qué revisar.

## Casos que requieren revisión

Todas las páginas citadas son índices PDF desde 1. Se conservan las predicciones iniciales y la primera lectura visual, incluso donde el resumen anual respalda otra cifra.

| Año y página | Campo | Suma OCR de meses | Subtotal visual | Evidencia |
| --- | --- | ---: | ---: | --- |
| 1893 · 291 | Pasajeros | 7.449 | 7.419 | Coinciden las 13 lecturas por posición. La tabla 12 de la página 296 imprime 7.449. Posible errata del subtotal mensual. |
| 1896 · 396 | Vidas perdidas | 63 | 68 | El OCR del subtotal y la segunda inspección de la tabla 12 en la página 402 sugieren 63. Tinta cerrada, 3 y 8 dudosos. Se mantiene el fallo respecto a la referencia. |
| 1896 · 404 | Pasajeros | 271 | 266 | Coinciden las 13 lecturas por posición. La tabla 24 de la página 408 también da 266. Origen de la diferencia sin resolver. |
| 1896 · 424 | Pasajeros | 833 | 828 | En octubre el OCR lee 408 y la revisión 403. |
| 1896 · 424 | Vidas perdidas | 178 | 177 | En agosto el OCR lee 32 y la revisión 33. Esa discrepancia por sí sola no explica la diferencia. |
| 1902 · 379 | Tonelaje dañado | 39.405 | 46.142 | En octubre el OCR lee 714 donde la revisión lee 7.451. Se conserva el error en la prueba adicional. |

**Orden de personas.** La octava y novena columnas numéricas de estas tablas mensuales dicen tripulación y pasajeros en 1888 y pasajeros y tripulación en 1893, 1896 y 1902. En 1896, Grandes Lagos, la tabla 26 de la página 410 da 3.808 y 1.347 bajo los rótulos pasajeros y tripulación. La tabla 37 de la página 415 da 1.347 pasajeros y 3.808 tripulantes. La suma de cada columna mensual cuadra y aun así la atribución es dudosa. Se marcan las 26 posiciones, se conservan los valores físicos y se dejan nulos ambos campos semánticos en el Parquet para esa página. Las otras 19 parejas no muestran esa inversión al cotejarlas con el resumen anual.

En 1888 se mantienen como no verificables junio, vidas perdidas, página 401, y agosto, pasajeros, página 415. El lector propone 9 en ambas, con distancia débil. Los campos semánticos se dejan nulos en el Parquet. Las tres diferencias legibles frente a la revisión previa son el tonelaje perdido de julio en la página 401 (1.708 frente a 1.703), el de abril en la 422 (470 frente a 479) y la tripulación de agosto en la 429 (587 frente a 537). No se decide cuál es la lectura histórica correcta por el mero hecho de que una suma cuadre.

## Reproducción y ficheros

Desde la raíz del repositorio, con los cuatro PDF originales locales, Poppler en el PATH y los ficheros ya generados de Qwen en `data/processed/transcripts/{table-01,table-02,reread-01,monthly-02}`, se ejecuta en CPU y sin llamadas de red.

```sh
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD/_local/ocrdeps:$PWD"
P=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
"$P" -m pipeline.cells
"$P" -m unittest pipeline.cells.test_cells -v
```

Se emplearon Python 3.12.14, OpenCV 5.1.0, NumPy 2.5.5, pandas 3.1.2 y pdftoppm 26.12.0. También se necesita un motor Parquet. Las once pruebas incluyen estructura, puntos y celdas vacías, dígitos unidos, ausencia de solapamiento entre páginas de glifos y de evaluación, denominadores con ausencias y compensaciones, invariancia del voto a los totales, contraste con resúmenes y reproducción de la auditoría desde las predicciones. Las dos de integración necesitan los artefactos generados.

Los resultados quedan en `data/processed/cells/` y se regeneran a partir de las fuentes, sin modificar los pilotos previos.

- `pages.jsonl` guarda la lectura íntegra por posición, encabezados y procedencia. Los índices `i,j` empiezan en 0. `box` contiene izquierda, arriba, derecha y abajo en píxeles del ráster, con límites finales excluidos. Cada entrada de `digits` contiene inicio y fin horizontales relativos, dígito local, segunda opción, coste y margen absoluto. `text` y `local_value` preceden al voto, `value` es la propuesta final. En `qwen_reads`, −2 marca omisión o formato inválido.
- `checks.csv` contiene 560 comprobaciones por columna y método. Para localizar los seis fallos frente al impreso se usan `method=final` y `printed=False`. Los nombres de las columnas reflejan el encabezado literal incluso en la página 410.
- `review.csv` señala los desacuerdos, las columnas que fallan, las cajas débiles, los desempates, los desconocidos y las ambigüedades de encabezado. Una columna que falla marca sus trece celdas, sin adjudicar el error a una de ellas.
- `monthly.parquet` contiene 240 meses y 20 filas Total que se distinguen por `is_total`. No sumar esas filas junto a los meses. `persons_1` y `persons_2` son las propuestas OCR en orden físico. Para el análisis, tener en cuenta `person_order_conflict`, `review_columns` y `unverified_fields`. Los indicadores se calculan sobre las propuestas originales antes de enmascarar las dos posiciones ilegibles y las dos columnas de interpretación dudosa.
- `metrics.json` separa los tres grupos y los métodos. `manifest.json` registra versiones y SHA-256 de entradas y salidas. Se verifica la identidad del PDF, página y modelo frente a los metadatos originales de Qwen. Ningún resultado de este piloto permite estimar por sí solo la tasa de error en otras colecciones.
