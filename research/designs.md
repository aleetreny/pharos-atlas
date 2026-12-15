# Auditoría de identificación óptica · 15 de diciembre de 2026

## Estado después de volver a extraer los volúmenes

El diagnóstico siguiente explica la auditoría que motivó la limpieza. Sus recuentos de duplicados y observaciones se refieren a la versión retirada de 14.452 filas. La ejecución vigente sobre 10.379 filas está trazada en `data/processed/designs/eligibility.json`. El adaptador histórico de [historical.py](../pipeline/designs/historical.py) exige evidencia de cobertura y exposición. Siguen sin existir bloques observacionales elegibles para los tres efectos. El informe de simulaciones se conserva separado.

---

## Registro anterior a la corrección · métricas archivadas

**Decisión para producto. Los tres diseños están bloqueados.** Hay cero bloques de comparación verificados y ningún coeficiente histórico. No hay base para cuantificar una reducción o un aumento de la siniestralidad. Los archivos locales distinguen tres cosas que conviene mantener separadas.

- [Diagnóstico observacional](../data/processed/designs/eligibility.json) con `publishable=false`, `status=blocked`, `estimate=null` y las razones por diseño. El recuento de bloques verificados expresa el estado de la revisión. Las ausencias del archivo nunca se interpretan como años sin accidentes.
- [Filtros por fila](../data/processed/designs/row_screens.parquet) y [pares para revisión](../data/processed/designs/candidate_pairs.json) con volumen, página PDF y SHA-256 del fragmento OCR. Sin coordenadas de pecios ni textos en las salidas.
- [Experimentos sintéticos](../data/processed/designs/simulation_only/synthetic_diagnostics.json), solo para pruebas internas y excluidos del producto. El simulador no lee archivos históricos. La auditoría no importa el estimador. El acceso a los tres diseños rechaza paneles sin la marca interna de simulación. No hay opción de publicación ni ruta de estimación histórica.

La [réplica de Hotham](../pipeline/replicate.py) permanece independiente y no aporta observaciones, controles ni fechas a este análisis.

## Qué se puede contar

Se verificó la igualdad exacta de todas las columnas originales antes y después de la geocodificación en siniestros, menciones de luces y tabla 65. El diagnóstico contiene los SHA-256 de 36 entradas y de las dos salidas auxiliares. Las **14.452 filas** proceden de 17 volúmenes y 1.718 páginas identificadas por volumen y página PDF. Hay 14.347 fragmentos de texto distintos. Un fragmento puede mezclar sucesos y un suceso puede repetirse. El denominador mide filas extraídas.

| Serie | Filas | Coordenadas tentativas | Día | Noche | Varada candidata | Varada con fecha y luz |
|---|---:|---:|---:|---:|---:|---:|
| USLSS, servicios | 6.598 | 2.834 | 1.222 | 1.246 | 1.576 | 422 |
| USLSS, tablas | 6.856 | 1.565 | 104 | 174 | 383 | 19 |
| Registro de India | 699 | 138 | 158 | 112 | 222 | 0 |
| RNLI | 262 | 101 | 0 | 0 | 123 | 0 |
| Retorno parlamentario irlandés | 19 | 9 | 0 | 0 | 0 | 0 |
| Canadá | 18 | 0 | 0 | 0 | 0 | 0 |
| **Total** | **14.452** | **4.647** | **1.484** | **1.532** | **2.304** | **441** |

La última columna exige causa específica de varada, fecha completa válida, etiqueta día o noche y, en EE. UU., pertenencia al ejercicio fiscal de la portada. Excluye el valor por defecto `wreck_or_stranding_assisted` de 5.894 filas y el término ambiguo `ashore`. Los 89 crepúsculos y 11.347 casos de luz desconocida se separan. La suma de día y noche da 3.016, de los cuales 1.110 tienen coordenadas tentativas.

**Cronología y solapamiento.** Las portadas OCR de los 11 volúmenes USLSS muestran 10 ejercicios con cierre el 30 de junio. Las portadas de `annualreportope02servgoog` (p. 7), `annualreportope04servgoog` (p. 9) y `annualreportope05servgoog` (p. 9) dicen 1882, 1884 y 1896. Sus años de catálogo son 1883, 1885 y 1897, respectivamente. En el conjunto USLSS, 3.443 de 13.454 filas con mes quedan fuera del ejercicio de su portada. Pueden incluir referencias retrospectivas. La discrepancia exige revisar el contexto de cada fecha.

La p. 7 de `lifesavingservic10unitrich` y la p. 9 de `annualreportope04servgoog` corresponden al mismo ejercicio de 1884. En 11.029 filas estadounidenses con al menos 55 caracteres alfanuméricos y mes y día, se compararon 189.133 pares con igual día y mes, dejando libre el año. El índice Jaccard de conjuntos de secuencias de cuatro caracteres, normalizadas a minúsculas y sin puntuación ni espacios, marcó 794 pares con similitud ≥ 0,70. Los **757 pares entre volúmenes** se concentran en esas dos copias. Difieren en año **719 de 757** y, con umbral 0,90, **533 de 541**. Ejemplo verificable en las pp. 261 y 263, respectivamente, de la barca *Two Fannies*. El texto menciona el 22 de mayo y el extractor asigna el 23 de mayo de 1884 y de 1885. El cribado puede confundir textos formularios y omitir duplicados con distinta fecha. Se conservan todos los registros.

**Lugar y visibilidad.** De las 4.647 filas con coordenadas, 4.628 provienen del nomenclátor, incluidas 2.227 coincidencias con núcleos de población y 496 con faros. Las otras 19 corresponden a coordenadas impresas en India. Ninguna de las 19 tiene etiqueta día o noche. Tampoco se ha verificado que cada coordenada impresa pertenezca a la fila correcta. En `lifesavingservic00unitrich`, p. 107, el texto ubica una varada en Cold Spring Bar, Nueva Jersey. El emparejamiento elige Berlin, Maryland, asociado al buque. El extractor además conserva «30 a. m» de una hora de las 3.30.

De 288 etiquetas `clear`, solo 109 contienen la palabra completa en el fragmento retenido, a menudo truncado a 240 caracteres. En 26 aparece «went clear», que puede describir cómo el barco evitó el peligro. Solo seis contienen una frase meteorológica explícita del léxico implementado. El indicador de niebla falso no demuestra cielo despejado.

Entre las 441 candidatas con fecha y luz, el léxico sobre fragmentos encuentra **1 noche despejada, 2 días despejados y 20 noches con niebla densa**. Tienen coordenadas tentativas 1, 2 y 15. Son indicadores para revisar, sin precisión validada. Al leer las tres despejadas se detectan estos problemas.

| Volumen y página PDF | Motivo de exclusión |
|---|---|
| `annualreporto301888unit`, 164 | La única noche candidata usa las 5 de la mañana sin verificación solar. El enlace elige Patchogue, localidad del buque. El texto indica Hog Island Inlet. |
| `lifesavingservic00unitrich`, 119 | El texto sitúa la varada de *Eva L. Leonard* hacia las dos de la madrugada. La etiqueta usa «afternoon». La coordenada representa Long Island. |
| `lifesavingservic00unitrich`, 121 | La coordenada corresponde a Tuckerton, asociado al buque. El lugar se expresa respecto a la estación 23. |

La revisión automática `role-01` incluye 2.273 filas seleccionadas y 2.271 pasajes únicos. El modelo asigna 106 a puerto u origen/destino y 308 a rescate o estación. Atribuye conjuntamente sitio, naufragio, luz y visibilidad a 66 pasajes, seis de ellos despejados. En 1.070 pasajes predice noche cuando el extractor indica desconocido. Estos desacuerdos y la selección previa impiden usar los votos como validación o extrapolar proporciones al corpus.

**Cobertura y tráfico.** Se recalcularon 1.712 igualdades exactas sobre 3.865 controles aritméticos, 141 de 214 en el piloto. Estas fracciones miden identidades de sumas, no exactitud de celdas. La tabla 65 contiene 6.042 menciones agregadas por lugar, 3.023 con coordenadas. En el resumen británico, los tres tipos de tabla aportan 59 filas de flota, 88 de tonelaje de entradas y salidas y 35 de pérdidas totales, con 27, 30 y 16 años distintos. Hay un año con totales de pérdidas contradictorios. Tampoco los resúmenes mensuales por grandes regiones de USLSS identifican rutas y tránsitos por estado de luz. Faltan ceros observados con cobertura documentada y tránsitos de barcos por celda, año y régimen.

## Fechas, sombras y análisis descriptivo viable

- El archivo de luces contiene 3.215 menciones, 1.155 dióptricas y 774 con fecha de reforma o reconstrucción. La categoría mezcla intervenciones. El inventario USLHS contiene 572 registros, 180 con un campo de fabricación. En 624 filas del NPS hay 619 fechas de establecimiento y 314 de óptica original. Ninguna de esas variables basta por sí sola para fechar una instalación.
- Se examinaron por separado las 27.524 filas nacionales y 15.329 estaciones de la capa global. En las primeras constan 250 primeros encendidos y 16 reconversiones. Entre 1825 y 1913 quedan 182 y 12, respectivamente. Ninguna tiene siquiera una fila del mismo país en ambos lados de la ventana de ocho años previos y cinco posteriores. La prueba utiliza el país atribuido a la serie y años extraídos, sin suponer cobertura territorial completa.
- De 11.088 candidatas modernas de NGA y USCG se seleccionaron 9.011. Hay 8.433 mallas resueltas y sombras de 8.359 luces en 8.329 estaciones. **Solo una** de esas estaciones tiene fecha Fresnel en el catálogo global de este corte. La [ficha del NPS sobre Cape Hatteras](https://www.nps.gov/caha/planyourvisit/chls.htm), registrada en `history/nps.json`, distingue 1803, 1854 y 1870 para encendido, lente y torre actual. Hubo cambio de altura con la lente y traslado en 1999. Las filas USLSS empiezan en 1873. No se asignó ninguna sombra moderna a un accidente histórico.
- Se mantienen separados `P571`, construcción LAN y primer encendido. Los 46 intervalos de cambio óptico calculados en [chronology.py](../pipeline/chronology.py) duran al menos nueve años. No se interpolaron fechas ni se tomó el plan de 1825 como puesta en servicio.

### Alcance nocturno registrado en Francia

Se cotejaron directamente tipos, alturas, identificadores, coordenadas y `VISIBILITY_*_KM` con el CSV y el diccionario de [F-LAN, Litvine y Dunn, CC BY 4.0](https://zenodo.org/records/4597013). De las 1.139 filas se excluyeron como posibles unidades 111 con identificador repetido o ausente. Se requieren coordenadas válidas, óptica reflectante al inicio, tipo explícito al final y alcance positivo en ambos cortes. Se omiten 1825, las variables de 1929 y la serie en metros. Una fila puede contribuir a varios intervalos.

| Cortes | Pasan a lenticular, válidas / brutas | Aumenta el alcance | Mediana del cambio | Siguen reflectantes, aumenta / válidas | Mediana del cambio |
|---|---:|---:|---:|---:|---:|
| 1837–1846 | 21/22 | 15/21 | +4,630 km | 2/27 | 0 km |
| 1846–1863 | 16/16 | 12/16 | +8,334 km | 8/19 | 0 km |
| 1863–1872 | 4/4 | 4/4 | +7,408 km | 2/59 | 0 km |

En 1837–1846, al exigir altura focal positiva e idéntica en los dos cortes, quedan 11 cambios de óptica y seis aumentos de alcance. La mediana pasa a +1,852 km. En los dos intervalos siguientes quedan tres y una observación con esa restricción. La selección, el cambio de torre, la potencia, el combustible y el modo de registrar el alcance pueden explicar parte de las diferencias. Se describe una propiedad del inventario francés. Su relación con el riesgo de varada sigue sin identificar.

## Estimadores y supuestos

[models.py](../pipeline/designs/models.py) construye bloques disjuntos emparejados por cohorte. Cada celda necesita todas las fechas y regímenes comparados, incluso observaciones cubiertas con cero varadas. Se excluye el año de transición. La especificación conjunta usa un coeficiente común en escala logarítmica. No equivale a una media de efectos heterogéneos por cohorte.

1. **Triple diferencia física.** Se compara noche despejada con día despejado y, por separado, con noche de niebla densa. La interacción de interés es tramo tratado × periodo posterior × primer régimen. Se absorben celda × año, celda × régimen y pareja × año × régimen. Día frente a niebla es un control negativo. La interpretación exige tendencias paralelas en las diferencias de log tasas, medición comparable y ausencia de cambios diferenciales en señales sonoras, visibilidad diurna, rutas y composición del tráfico. Hay que verificar que la niebla haya impedido ver la luz a la distancia relevante.
2. **Frontera de sombra.** Se estima el cambio en la discontinuidad al encender la luz. Dentro de cada frontera, las celdas están al mismo radio. La distancia firmada recorre el arco y es positiva en el lado visible. Se ajustan efectos fijos de celda y frontera × año, y pendientes locales distintas por lado y periodo relativo. El núcleo triangular pesa `1 − |distancia|/h` dentro de 1.500 m. Se repite con 1.000 y 2.000 m. Se comprueba una frontera ficticia a −1.000 m con ventana de 900 m y un placebo diurno. Se rechazan incertidumbres que cruzan el corte y ventanas con menos de dos distancias por lado. Para datos reales harían falta óptica y posición históricas, continuidad del tráfico, fondos, peligros y cobertura, ausencia de luces competidoras y sensibilidad a errores posicionales. La geometría local no garantiza asignación aleatoria.
3. **Reconversión Fresnel.** Cada pareja contiene torres ya iluminadas antes de la ventana, una reconvertida y otra pendiente hasta después del último año. Se absorben celda y pareja × año. El tratamiento corresponde al cambio de óptica documentado en la misma torre. Se excluyen reconstrucciones y actuaciones concurrentes conocidas. Es preciso demostrar por qué se asignó el calendario y descartar anticipación, prioridades ligadas a accidentes y cambios de altura o sector. Una fecha nacional no satisface esas condiciones.

El periodo de referencia dinámico es −8 a −6. El contraste conjunto de Wald evalúa los intervalos −5 a −3 y −2 a −1. Los periodos posteriores son +1 a +2 y +3 a +5. Se repite omitiendo los cinco años inmediatamente anteriores y se asigna una fecha falsa en −2 usando solo años anteriores. Calendario, distancias, radios y shocks son decisiones diagnósticas de esta prueba.

[ppml.py](../pipeline/designs/ppml.py) estima la media `tránsitos × exp(efectos fijos + Xβ)` mediante mínimos cuadrados iterativos y proyecciones ponderadas. Una tasa condicionada al tráfico observado puede cambiar de composición tras el encendido. No identifica por sí sola el riesgo para los mismos barcos ni el efecto sobre el número total de accidentes. La implementación toma como referencia la [formulación HDFE-IRLS de Correia, Guimarães y Zylkin](https://arxiv.org/abs/1903.01690). Se detiene ante falta de rango, efectos fijos con todos sus recuentos a cero, inestabilidad o falta de convergencia. No dispone de un detector general de separación ni se ha probado a escala mundial.

La covarianza espacial sigue el enfoque de [Conley](https://doi.org/10.1016/S0304-4076(98)00084-0). Cada contribución es el regresor residualizado por la información, multiplicado por peso local y residuo, y transformado por la inversa de la matriz de información. Se suma por coordenada sobre todas las fechas y regímenes, sin truncamiento temporal. Entre ubicaciones se usa distancia de gran círculo y peso lineal hasta 25, 75 o 150 km, con corrección G/(G−1) para G posiciones. También se calcula la versión agrupada por posición sin covarianza entre puntos. Se rechaza una matriz espacial indefinida más allá de la tolerancia numérica. El cálculo denso entre posiciones es cuadrático.

## Resultados exclusivamente sintéticos

[simulate.py](../pipeline/designs/simulate.py) genera 36 bloques por diseño, tres cohortes y recuentos Poisson deliberadamente altos para aislar el funcionamiento numérico. En la frontera se inventan 16 posiciones en un arco de 20 km de radio por bloque. Ningún valor de esta sección mide un accidente real. La semilla ilustrativa es 93174. Las 100 réplicas por diseño usan semillas 93274 a 93373. No se eligió la semilla en función del resultado.

| Diseño | β impuesto | Media ajustada | RMSE | Cobertura nominal 95 % a 75 km | Media omitiendo tráfico |
|---|---:|---:|---:|---:|---:|
| DDD | −0,320 | −0,3194 | 0,0383 | 93/100 | +0,1338 |
| Sombra | −0,280 | −0,2778 | 0,0270 | 91/100 | +0,1690 |
| Fresnel | −0,220 | −0,2186 | 0,0284 | 94/100 | +0,2293 |

Se impuso +0,45 en log tráfico nocturno solo en el grupo expuesto tras el cambio. La omisión invirtió el signo medio de los tres estimadores. En las tres series los intervalos sin denominador cubren el parámetro de tasa en 0 de 100 réplicas.

**Pruebas adversas con la semilla ilustrativa y variantes documentadas en el código.**

- Un pico de +0,50 en los cinco años previos desplaza los coeficientes agrupados a −0,626, −0,628 y −0,547, en el orden de la tabla. El contraste conjunto previo rechaza en los tres casos. Al retirar esos años se obtiene −0,312, −0,290 y −0,183. La recuperación depende de que el pico se limite al tramo omitido.
- Un shock oculto de +0,35 simultáneo con la intervención arroja −0,033, +0,088 y +0,104. Los valores p de las tendencias previas a 75 km son 0,81, 0,52 y 0,26. Estas pruebas no detectan la contaminación simultánea.
- Con una sirena omitida de −0,25, la DDD noche frente a niebla pasa de −0,275 a −0,021 en las realizaciones respectivas. En las medias sin ruido el contraste vale −0,070, exactamente −0,320 + 0,250. La comparación día frente a niebla también cambia.
- Las ventanas espaciales de 1.000, 1.500 y 2.000 m dan −0,293, −0,306 y −0,304. El corte falso da +0,001. Se conservan también falsos positivos individuales. La fecha ficticia de sombra da +0,0755 con error estándar 0,0376 y el placebo diurno Fresnel −0,0577 con error 0,0225 a 75 km. No se corrige por pruebas múltiples en este ejercicio exploratorio.
- En un ensayo sintético adicional con asignación aleatoria dentro de pareja y tráfico inalterado se usaron 1.999 intercambios de lado. El estadístico es la diferencia de cambios de tasas por pareja, ajustada por régimen para DDD. Bajo nulidad dio p = 0,222 en DDD y 0,4815 en Fresnel. Bajo la alternativa ambos dieron 0,0005, el mínimo con corrección de una unidad. No hay base para intercambiar arbitrariamente el lado de una sombra real.

**Dependencia espacial bajo nulidad.** En otras 100 muestras por diseño, cada tres bloques contiguos comparten un multiplicador lognormal de media uno y desviación logarítmica 0,15 en las noches tratadas posteriores. La última columna agrupa por las 12 regiones independientes conocidas por construcción y usa una t con 11 grados de libertad. Son porcentajes de cobertura al 95 % nominal.

| Diseño | Solo posición | 25 km | 75 km | 150 km | Regiones conocidas |
|---|---:|---:|---:|---:|---:|
| DDD | 77 | 80 | 86 | 88 | 96 |
| Sombra | 72 | 86 | 88 | 90 | 99 |
| Fresnel | 73 | 77 | 85 | 89 | 97 |

Los errores Conley infracubren en este escenario. Las regiones conocidas permiten comparar con una agrupación ideal, inaplicable sin evidencia externa de dependencia. Cien réplicas solo dan una orientación sobre cobertura. No se seleccionó un radio según significación.

## Reproducción local

Desde la raíz con las capas indicadas en el manifiesto disponibles. El código solo escribe en `data/processed/designs/`. Los artefactos generados están excluidos de Git.

```sh
export PYTHONPATH="$PWD/_local/deps:$PWD"
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
PY=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
"$PY" -m pipeline.designs.audit
"$PY" -m pipeline.designs.simulate --reps 100
"$PY" -m unittest -v pipeline.designs.test_designs
```

Las pruebas comparan coeficientes, medias, influencias y covarianza con una maximización independiente con indicadores explícitos. Comprueban el antimeridiano, la repetición temporal de coordenadas, el sesgo por regresión a la media, la recuperación sin ruido y el rechazo de diseños inválidos. La prueba de integración detecta cambios en los archivos de entrada y de salida. Tras actualizar cualquier capa hay que repetir la auditoría y revisar los denominadores. El bloqueo histórico permanece hasta una revisión explícita de identificación y un adaptador validado.
