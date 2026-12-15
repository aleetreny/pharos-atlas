# USLSS · Cuadros mensuales de siniestros por ejercicio y sección

**En 30 páginas de seis volúmenes nuevos, la suma de las filas del cuerpo reproduce 255 de 270 subtotales visuales (94,44 %).** Hacían falta 257 para alcanzar el 95 %. Leer la propia fila Total resulta mucho más fácil, con 269/270 aciertos. Solo **17 de 30 páginas** pasan a la vez la aritmética, el contraste de subtotales y la comparación de cada posición con la transcripción visual. El resultado aconseja revisar los desacuerdos antes de utilizar series concretas.

El corpus local reúne **50 cuadros de diez ejercicios**, 600 filas mensuales por sección, dos filas sin mes y 50 totales. Son agregados de siniestros de buques. No identifican por sí solos eventos, horas de ocurrencia, exposición a un faro ni tráfico en riesgo. Las cinco secciones incluyen ríos y sucesos fuera de las costas estadounidenses.

## Cobertura y fechas

Del catálogo local de 47 volúmenes, 11 pertenecen a la serie `uslss_annual_report`. Se cotejaron sus portadas y los encabezados de las tablas. Se incluyó por sección el cuadro de siniestros distribuido por mes, reconocible por las cuatro clases de daño, total, tonelaje, personas y vidas perdidas. Se excluyeron cuadros de valor monetario, seguros, procedencia o naturaleza del siniestro. La selección se hizo antes de conocer el rendimiento de las páginas.

Cada fila de la tabla siguiente da los **índices PDF desde 1** en orden de sección. El ejercicio FY termina el 30 de junio del año indicado. Julio a diciembre corresponden al año anterior.

| FY | Impresión | Atlántico y Golfo | Pacífico | Grandes Lagos | Ríos | Alta mar y extranjero | Uso |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1876 | 1876 | 99 | 107 | 112 | 119 | 126 | Externo |
| 1879 | 1879 | 174 | 182 | 188 | 196 | 203 | Externo |
| 1880 | 1880 | 200 | 208 | 214 | 222 | 229 | Externo |
| 1881 | 1881 | 262 | 270 | 277 | 285 | 293 | Externo |
| 1882 | 1883 | 312 | 320 | 327 | 335 | 343 | Externo |
| 1884 | 1885 | 351 | 358 | 364 | 370 | 376 | Externo |
| 1888 | 1889 | 401 | 409 | 415 | 422 | 429 | Previo |
| 1893 | 1894 | 291 | 298 | 304 | 311 | 318 | Previo |
| 1896 | 1897 | 396 | 404 | 410 | 417 | 424 | Previo |
| 1902 | 1903 | 363 | 368 | 373 | 379 | 385 | Previo |

FY1884 aparece dos veces. Se conserva `lifesavingservic10unitrich`, portada PDF 7. El ejemplar `annualreportope04servgoog`, portada 9, queda inventariado como duplicado y fuera de todas las métricas. La impresión de 1885 corresponde al ejercicio 1883–84 en ambas copias. Los enlaces de procedencia, año de catálogo y licencia declarada se conservan en [sources.csv](../pipeline/monthly_corpus/sources.csv), las portadas y asignaciones en [sample.csv](../pipeline/monthly_corpus/sample.csv).

En la [ventana FY1876–1914 del proyecto](../docs/FUENTES_Y_DATOS_VERIFICADOS.md) faltan **29 de 39 ejercicios en la caché**. Son 1877–78, 1883, 1885–87, 1889–92, 1894–95, 1897–1901 y 1903–14. Dentro del intervalo entre el primer y el último ejemplar disponible faltan 17 de 27. El inventario no permite inferir ausencias en otras bibliotecas. Tampoco se asignan ceros a los ejercicios ausentes.

## Diseño de la prueba

- **Separación por volumen.** Se apartaron íntegramente los cuatro informes ya utilizados por [cells](cells.md). Ningún informe externo proporcionó glifos de entrenamiento. Se evaluaron las cinco secciones de cada uno de los seis restantes, incluidos los cuadros de peor contraste y los blancos. El [protocolo](../pipeline/monthly_corpus/protocol.md) establece el denominador y los dos estratos.
- **Registro asistido.** Se identificaron a la vista página, rótulos, dos reglas horizontales y diez límites para las nueve columnas en [layout.csv](../pipeline/monthly_corpus/layout.csv). Se midió reconocimiento condicionado a esa localización manual. No se evaluó un buscador automático de páginas. La página se rasteriza en gris a 4.200 píxeles de lado mayor. Se ajusta la pendiente de cada regla y se interpolan los centros de las filas.
- **Reconocimiento fijado de antemano.** Se reutilizan los 890 glifos de cinco páginas de los cuatro informes previos, agrupados en un único banco. Se heredan binarización, segmentación, detección de puntos y comparación desplazada de `pipeline.cells.read`. Se prescinde de las excepciones tipográficas propias de 1896. No se añaden ejemplos ni se eligen lecturas por sumas, referencias o votos de modelos.
- **Referencia ciega respecto al lector.** Leí directamente las imágenes de las 30 filas Total, registré las 270 posiciones en [blind.csv](../pipeline/monthly_corpus/blind.csv) y después transcribí también las 3.258 posiciones del cuerpo en [body.txt](../pipeline/monthly_corpus/body.txt), todo antes de ejecutar el reconocimiento. Cada bloque empieza con FY y página PDF, seguido de julio a junio y de la fila sin fecha donde existe. Un punto aislado es relleno impreso. El signo de interrogación señala la única cifra ilegible, tripulación de enero en la página 119 de 1876. Implementé el lector y realicé las transcripciones. Pueden compartir errores y falta una segunda lectura independiente.
- **Integridad.** El [registro de congelación](../pipeline/monthly_corpus/freeze.json) del 15 de diciembre de 2026 a las 02:56:57 UTC incluye los once PDF, muestra, protocolo, geometría, lector, glifos y ambas lecturas visuales. La [primera ejecución](../pipeline/monthly_corpus/first_run.json) comenzó a las 02:57:11 UTC. Una [repetición desde los PDF](../pipeline/monthly_corpus/replay.json) en directorio separado produjo idéntico SHA-256 de las predicciones, `0b7dc1ea926dcd958f9cf1acdc0e55938cdbfaba05f75029f78db9135a604c6e`. Son registros locales, sin certificación externa de fecha. No se modificaron ni el lector congelado ni las etiquetas tras conocer los resultados.

Los cuadros externos carecen de la columna de tonelaje dañado que sí figura en los 20 previos. Los cinco de 1876 imprimen tonelaje perdido con dos decimales. Se hace la aritmética en centésimas enteras. En las páginas 99 y 126 de ese año se añade al cuerpo la fila explícita *Unknown*, con tres y cuatro buques, respectivamente. Se conservan aparte de los doce meses. Sumando solo los doce meses se reproducen **249/270** subtotales. Incluir las dos filas impresas recupera seis comparaciones. No se reparte su contenido entre meses.

## Resultados de la primera pasada

Se compara la suma OCR del cuerpo con el subtotal visual (impreso) y con el subtotal OCR (interna). La columna Total directo compara ambas lecturas de la última fila. La comprobación horizontal exige que las cuatro clases sumen el número de buques en cada fila, incluidos totales. Cualquier ausencia hace fallar la suma correspondiente. Solo la tasa por posición legible omite la cifra visual desconocida. Las columnas punteadas se mantienen. No falló ningún registro de página.

| FY | Impreso | Interna | Total directo | Horizontal | Posiciones legibles acertadas | Páginas que pasan todo |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1876 | 41/45 | 40/45 | 44/45 | 67/67 | 599/602 | 2/5 |
| 1879 | 44/45 | 44/45 | 45/45 | 65/65 | 583/585 | 3/5 |
| 1880 | 43/45 | 43/45 | 45/45 | 64/65 | 583/585 | 4/5 |
| 1881 | 43/45 | 43/45 | 45/45 | 65/65 | 584/585 | 3/5 |
| 1882 | 40/45 | 40/45 | 45/45 | 64/65 | 577/585 | 1/5 |
| 1884 | 44/45 | 44/45 | 45/45 | 64/65 | 584/585 | 4/5 |
| **Externo** | **255/270** | **254/270** | **269/270** | **389/392** | **3.510/3.527** | **17/30** |

El estrato previsto de 1879–84 alcanza 214/225 (95,11 %) en ambas sumas, con solo 15/25 páginas que pasan todo. El de 1876 obtiene 41/45 frente al impreso. Al retirar por turno un volumen, la tasa global restante varía entre el 93,78 % y el 95,56 %. Las columnas de un mismo volumen comparten tipografía, papel y digitalización. Se trata de seis volúmenes de conveniencia y no se asume independencia de 270 ensayos.

Por campo, los aciertos frente al impreso son 30/30 en pérdida total e inciertos, 29/30 en pérdida parcial, sin daños, buques totales, pasajeros y vidas perdidas, y **25/30 en tonelaje perdido y en tripulación**. Estos dos últimos concentran diez de los quince fallos. La única ausencia de OCR corresponde a marzo, vidas perdidas, FY1881 página 277. La referencia indica puntos. Queda nula.

En los meses coinciden 3.223/3.239 posiciones legibles, en las filas sin mes 18/18 y en los totales 269/270. El conjunto suma 3.510/3.527 (99,52 %) y 3.510/3.528 si se penaliza también la cifra ilegible. Coinciden 2.941/2.957 positivos y 569/570 blancos. Ningún positivo visual se convirtió en blanco. Solo 10 de los 17 desacuerdos legibles llevan la alerta de emparejamiento débil, que aparece en 290 posiciones.

**Control previo separado.** Se importa la lectura local antes del desempate de las 20 páginas de `cells`. Se reproducen 49/50 subtotales de desarrollo, 103/110 en el piloto y 39/40 en la comprobación adicional. Los 105/110 del piloto original incorporan dos desempates de Qwen. El total previo exclusivamente local es 191/200 frente al impreso y 192/200 interno. Ninguna de estas 20 tablas entra en el resultado externo.

## Desacuerdos y contraste entre cuadros

Después de fijar las predicciones leí en cada uno de los 30 resúmenes anuales por naturaleza del siniestro los buques totales, pérdidas totales, pasajeros, tripulación, personas a bordo y vidas perdidas. La [transcripción posterior](../pipeline/monthly_corpus/annual.csv) conserva página y número de tabla. Pasajeros más tripulación coincide con personas a bordo en los 30 resúmenes. Las cinco magnitudes comunes concuerdan con **150/150 subtotales visuales**, con 149/150 subtotales OCR y con 142/150 sumas del cuerpo OCR. Es otra tabla del mismo informe y comparte su origen contable. Se usa solo para diagnóstico.

- En FY1876, página 99, el OCR de Total lee 9.689 pasajeros. La suma del cuerpo, la transcripción de Total y el resumen de la página 106 coinciden en 2.689.
- En FY1882, página 327, el OCR de tripulación lee 34 en diciembre y 385 en abril, frente a 84 y 335 en la referencia. Las diferencias de −50 y +50 se anulan. Ambas lecturas suman 4.191 y el resumen de la página 333 coincide. La suma no resuelve qué meses están bien.
- En FY1879 página 174 y FY1882 página 343, vidas perdidas, el OCR suma 161 y 242. Las lecturas visuales del cuerpo suman 162 y 237. El subtotal y el resumen apoyan en ambos casos la suma OCR. Estas dos páginas pasan todos los controles aritméticos pese a los desacuerdos.
- En tres columnas, OCR y revisión coinciden en cada posición pero el impreso no cuadra. Ocurre en tripulación de FY1876 página 99 (8.095 frente a 8.097), tripulación de FY1881 página 293 (4.196 frente a 4.195) y tonelaje perdido de FY1882 página 335 (14.981 frente a 14.931). Una errata y un error compartido de lectura siguen siendo posibles.

De 269 columnas completas en la referencia visual, 264 cuadran. Una columna queda incompleta. Tres columnas con suma OCR interna correcta contienen al menos un desacuerdo legible. Se conservan todos los resultados iniciales.

## Uso y reproducción

Los resultados están en `data/processed/monthly_corpus/`. Las fuentes, protocolo, etiquetas y código están en `pipeline/monthly_corpus/`.

- `monthly.parquet` contiene 652 filas. Para una serie mensual filtrar `is_month`. `is_undated` e `is_total` carecen de mes de calendario. La clave es volumen, página y periodo. Las 30 tablas externas llevan `tonnage_damaged` nulo por diseño. `tonnage_lost` se exporta en unidades originales con dos decimales.
- El Parquet ancho deja nulos los campos semánticos en desacuerdo, ilegibles o con encabezado ambiguo. No sustituye el OCR por la etiqueta. `persons_1` y `persons_2` retienen el OCR en orden físico. Tripulación precede a pasajeros hasta FY1888 incluido. Desde FY1893 se invierten. El conflicto ya documentado en la página 410 de 1896 deja ambos campos semánticos nulos en sus 13 filas.
- `review_columns` identifica fallos de suma contra OCR o referencia. `mismatch_columns` incluye cualquier discrepancia o ausencia por posición en la columna. `unverified_fields` marca alertas locales, incluidas las de confianza débil. Las comprobaciones se calculan antes de enmascarar. Para identificar páginas con todas las pruebas superadas, usar `all_three=1` en `pages.csv`. Para sumar campos concretos hay que exigir las filas esperadas y comprobar los nulos.
- `cells.parquet` conserva 6.128 posiciones. Dividir `ocr_units` o `visual_units` por `scale`. Los índices de fila y columna empiezan en cero, `box` delimita izquierda, arriba, derecha y abajo en píxeles, con extremos finales excluidos. `external.jsonl` guarda las propuestas y distancias originales. La fuente previa se mantiene en `data/processed/cells/pages.jsonl`, propiedad `local_value`.
- `checks.csv` contiene 470 contrastes por columna. Para localizar los 15 fallos principales filtrar `group=external` y `printed=False`. `annual_checks.csv` conserva los 150 contrastes posteriores. `coverage.csv`, `pages.csv` y `metrics.json` informan por ejercicio, página y grupo. `manifest.json` incluye versiones y huellas de entradas y salidas.

Desde la raíz, con los PDF, las referencias y el resultado previo de `cells` ya presentes, se ejecuta localmente en CPU. Se utilizó Python 3.12.14, NumPy 2.5.5, OpenCV 5.1.0 de la caché adicional `_local/ocrdeps`, PyArrow 26.0.1 y pdftoppm 26.12.0.

```sh
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD/_local/deps:$PWD/_local/ocrdeps:$PWD"
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1
P=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
"$P" -m pipeline.monthly_corpus
"$P" -m unittest pipeline.monthly_corpus.test_monthly_corpus -v
```

Si falta la predicción externa, el primer comando la calcula antes de abrir las referencias para puntuar. Si ya existe, verifica la congelación y el SHA-256 de la primera pasada y reconstruye los derivados. Las 14 pruebas incluyen disjunción, duplicados, fechas, escalas, orden físico, fallos de registro, ausencias, compensaciones, máscaras, contraste anual y huellas. Los datos procesados y los recortes temporales están excluidos de Git.

Para repetir también el reconocimiento sin sobrescribir la primera pasada, con el entorno anterior se puede usar la misma ruta auxiliar de la comprobación local.

```sh
"$P" - <<'PY'
import json
from pipeline.monthly_corpus import predict
predict.OUT = predict.ROOT / "_local/monthly_corpus/replay"
predict.predict()
first = json.loads((predict.HERE / "first_run.json").read_text())
assert predict.sha(predict.OUT / "external.jsonl") == first["predictions_sha256"]
PY
```
