# Oleada 4 · Siniestros, identificación causal y cambio costero

**Dictamen abierto.** El lector combinado supera por un subtotal el corte del 95 % en una familia concreta de tablas frente al consenso. La exigencia conjunta de luz, tiempo, lugar y cobertura sigue incumplida. Ninguno de los tres modelos históricos tiene un bloque elegible. Las mediciones de costa permiten seleccionar lugares para inspección. El contraste con tasas históricas de Estados Unidos desaconseja interpretar el recuento como índice calibrado de erosión.

## Control de los archivos

El [inventario corregido](../archives.md) conserva 47 volúmenes y marca la repetición del ejercicio 1884. Se indexaron 13.086 páginas y 5.558 candidatas tabulares. La ejecución desde caché deja trazas en `archives/manifests/pipeline_run_summary.json`. Se retiraron asignaciones erróneas de ejercicio, estado y hemisferio, referencias de distrito tratadas como lugares y causas añadidas por defecto. El informe de 1901 no sirve como observación de 1852. Las series anuales son discontinuas.

- El corpus de trabajo contiene 10.379 filas de 14 volúmenes. Hay 3.929 posiciones tentativas, 19 impresas y 3.910 de nomenclátor. Ninguna de las 19 incluye el régimen de luz. Las 585 coincidencias léxicas de varada, fecha y luz exigen comprobar que la hora pertenece al siniestro. La búsqueda de duplicados en 7.507 textos comparables señala nueve pares internos y ninguno entre volúmenes tras las correcciones. Las ausencias de registro no son ceros observados.
- Qwen2.5-VL-7B procesó 976 imágenes de 808 páginas distintas procedentes de 48 PDF, incluidos suplementos y recortes de las mismas páginas. Hubo 54 finales por límite de tokens y 61 posibles truncamientos. El control heterogéneo de OCR previo dio 1.651 igualdades aritméticas en 3.059 intentos. No se puede aplicar la precisión del lector mensual a todas las páginas.
- Para el plan español de 1847 publicado en 1858 y su material complementario se examinaron 276 páginas. Se separaron ocho reversos vacíos con salida espuria y se retuvieron 257 páginas para localización, con 923 coincidencias. Las 20 observaciones comprobadas y cinco fichas de torre de `transcripts/` distinguen lo proyectado de lo construido.
- [Lectura de pliegos](../../pipeline/spreads.py) del Almirantazgo de 1888 y de la aduana china de 1881. Se hicieron 234 lecturas de 156 páginas con cortes documentales de diciembre de 1887 y de 1880. El número impreso y la unicidad a ambos lados permiten 894 pares, 832 recuperados también en la lectura completa y 122 vínculos de estación candidatos. En las 42 líneas de reserva se enlazaron 26. Hubo 25 aciertos de altura focal, 25 de altura de torre y 25 de secuencia de años. El denominador para recuperación es 42. Una lista de años no identifica por sí sola la primera luz.

### Subtotales y lectura doble del USLSS

Los [controles espaciales](../cells.md) separan columnas antes de leer glifos. En el piloto, 105 de 110 sumas de los meses reproducen el subtotal impreso de referencia, frente a 38 de 110 con Qwen. El piloto sirvió para ajustar el método. El [corpus ampliado](../monthly_corpus.md) cubre 50 tablas de diez ejercicios, 6.128 posiciones y 470 subtotales. Se comprobaron visualmente 150 comparaciones con resúmenes anuales. Falta una serie continua de 29 ejercicios entre 1876 y 1914.

En la reserva de 30 páginas, la lectura inicial congelada alcanzó 255/270 (94,44 %) frente a la primera anotación. Después se congeló el [lector complementario](../../pipeline/glyphs.py) en `81c1bdb`. Se confrontaron dos revisiones por agentes de IA. De 43 posiciones a resolver quedaron 17 sin adjudicación. Las páginas ya habían participado en la evaluación inicial. La segunda iteración constituye una comprobación retrospectiva sobre esas páginas, sin validación humana ni nueva reserva intacta.

| Prueba en 30 páginas | Subtotales | Celdas | Páginas exactas |
|---|---:|---:|---:|
| Lector combinado y primera lectura | 258/270 | 3.512/3.527 | 20/30 |
| Lector combinado y segunda lectura | 256/270 | 3.511/3.527 | 18/30 |
| Lector combinado y consenso | 257/270 | 3.511/3.526 | 19/30 |

[Regla de fusión](../../pipeline/monthly_audit.py). Solo cambian seis posiciones. El control interno del resultado combinado da 255/270. En el corpus entero, incluido el desarrollo, 447/470 coinciden con el subtotal de referencia. El 95,19 % frente al consenso de la reserva es sensible al lector. Dos errores pueden compensarse y los agregados mensuales no reconstruyen la hora de una varada. Mantener los dos lectores, las abstenciones y las discrepancias.

### Contraste con la recapitulación federal

El [Statistical Abstract de 1898, cuadro 155, páginas impresas 423 a 425](https://www2.census.gov/library/publications/1899/compendia/statab/21ed/1898-04.pdf#page=151) reproduce cifras atribuidas al USLSS. La [lectura ampliada por IA](../validation/statab155.csv) de las tres primeras columnas numéricas cubre 20 años, cuatro regiones y la recapitulación. Se revisó la aritmética durante la transcripción, sin lector humano independiente. Concuerdan 99 de 100 filas y 59 de 60 sumas entre secciones y resumen. Para 1883 la recapitulación indica 275 pérdidas totales frente a 375 por secciones. Se conserva la diferencia y se marca como incierta la última cifra del total de buques de esa fila.

El [contraste](../../pipeline/annual.py) de los ocho años comunes suma Atlántico, Golfo y Pacífico y descuenta los buques sin daño del informe mensual. Solo dos de los 32 totales regionales y dos de las 32 pérdidas totales coinciden al emparejar el año impreso con el ejercicio fiscal del mismo número. En 1879 aparecen 706 buques costeros frente a 961. La diferencia de los cuatro ámbitos pasa de −420 en 1884 a +121 en 1888. Cobertura, revisión o frontera del año pueden diferir. La discrepancia impide rellenar huecos con la nueva serie. El resumen posterior deriva del mismo servicio y no es una validación independiente de los sucesos.

### Lugar, hora y visibilidad

El [control de pasajes](../validation/passage_review.md) inspeccionó los 38 candidatos conjuntos sobre 186 páginas buscadas intencionalmente en 14 volúmenes. El VLM produjo 762 líneas y 136 pasaron el umbral de correspondencia textual y contenido. De las 38, 28 confirman hora y visibilidad, 26 también corresponden a una varada única dentro del ejercicio. Trece tienen luz explícita. Tres son de noche despejada, siete de noche con niebla, una de día despejado y dos de día con niebla. Una mención de niebla no acredita niebla densa. Diez transcripciones son parciales y ocho presentan error o alteración. Se retiró el caso hipotético de Watchful y no se usó la hora del rescate como hora de la varada. Las 38 comprobaciones están enlazadas por el hash del resultado VLM.

El [cruce de lugares](../../pipeline/incident_context.py) de las [26 anotaciones](../validation/incident_anchors.csv) con [GeoNames](https://www.geonames.org/) identifica 23 referencias modernas. Son islas, escollos, localidades o accidentes próximos. Para el Govino se toma la lectura aproximada de las 01:10 de la página 557. De las 13 varadas con hora sin luz explícita, diez permiten calcular la altura solar aproximada por minuto según [NOAA](https://www.gml.noaa.gov/grad/solcalc/solareqns.PDF). Se ensaya tiempo solar medio local, sin conocer la convención del reloj. Con incertidumbre de ±30, ±60 y ±90 minutos, quedan respectivamente ocho, seis y tres casos estables con sol siempre sobre el horizonte o siempre bajo −6°. No se reclasifica ninguna varada. Ninguna referencia constituye una posición del buque observada o una exposición histórica identificada.

1. En el cruce del archivo primario, de 104 referencias se admitieron 70 para contraste espacial. 52 están a 15 millas o menos de alguna estación y dan 406 pares con 218 estaciones. Entre los 98 cruces de malla hay 46 sobre tierra, 26 en sombra, 15 más allá del horizonte y 11 sin oclusión. La posición de un topónimo no acredita la del barco.
2. El [inventario marítimo](../maritime.md) aporta 88.464 filas de 16 registros. Se excluyen derivaciones de UKHO y licencias incompatibles. En 1800–1913 quedan 6.890 referencias canónicas abiertas fechadas con coordenadas de 12 fuentes. Solo 11 mencionan noche, 17 día y 145 niebla. Los radios 1, 3, 5, 10 y 15 millas recuperan 1.576, 3.269, 4.150, 5.274 y 5.851 referencias. El último produce 39.437 pares con 874 estaciones, no 39.437 siniestros.
3. En 16.896 cruces con relieve moderno, 2.476 pasan los filtros conjuntos de estabilidad, posición precisa, unicidad y sector. Al exigir misma fuente, luz y década con diferencia radial máxima de 100, 500 y 1.000 m quedan 50, 141 y 189 pares visible–sombra. Solo dos cruces tienen mención temporal de luz y uno coincide con una fecha de lente en el filtro de precisión. En ±5 años no hay estaciones con observaciones a ambos lados y en ±10 solo hay dos. No hay prueba de que se mantuvieran la torre, la costa y el sector.
4. La [geocodificación irlandesa](../irish_places.md) produce 4.734 referencias de 10.733 descripciones sin posición. Se aisló el error de Foreland Point y quedaron 4.733, con 4.348 posiciones repetidas. De 4.633 próximas al radio de 15 millas, 4.345 cumplen la distancia en toda la envolvente de error supuesta. En 16.396 contrastes quedan 512 estables para 200 referencias y una sola mención de noche. Se mantienen sin coordenada observada y fuera del panel.

### Investigaciones formales añadidas en el corte 0.5.3

El [inventario suplementario](../inquiries.md) añade 21 volúmenes. Hay 2.034 registros anteriores a 1914 y 1.996 al colapsar repeticiones internas. La ausencia de coincidencia tentativa con los otros inventarios en 1.793 casos no acredita pérdidas adicionales. El [índice](../../pipeline/case_index.py) conserva los enlaces al original, las fechas de los hechos separadas de las de investigación y banderas de revisión. De 1.422 fechas de siniestro leídas, 50 requieren revisión cronológica por ser anteriores a la serie, preceder en más de dos años a la audiencia o ser posteriores a esta. Las lecturas originales quedan identificadas como OCR sin validar.

Una inspección por IA de los 24 relojes atribuidos automáticamente al incidente detectó siete errores, además de un intervalo codificado por su extremo final. De dos coincidencias de hora, lugar y visibilidad, la del *Swan* conserva el inicio de un tramo previo y en la del *Titanic* el tiempo meteorológico procede de un mensaje anterior. Ninguna de las cuatro posiciones impresas corresponde a una varada según la tipología extraída. No se agrega ningún registro a los denominadores ni a las pérdidas de los estimadores históricos.

El [contraste de los fallos de Rothery](../judgments.md) verifica 266 fragmentos por página. Detecta una copia en el piloto y ocho varadas adicionales. De las 81 principales en los intervalos originales, cero combinan luz explícita con niebla o despejado. Entre las ocho suplementarias hay una noche despejada, el *Aros Bay*. En 175 intervalos reservados sin solapamiento conocido, Qwen recupera 13 de 34 horas y contradice ocho. Su F1 de coincidencia para hora, visibilidad y luz es 0,274, 0,258 y 0,190. Se admite la localización de pasajes y se rechaza la imputación de exposición. En 42 de 89 varadas hay referencia geográfica moderna y en once también día y hora. De esos once, el único caso con niebla expresa, *Brest*, resulta sensible al ampliar la incertidumbre del reloj de 60 a 90 minutos.

El control del calendario retiró dos días imposibles del inventario australiano. Se preservan los años y hay 5.278 días válidos en 6.890 registros con posición. El nuevo cruce por fecha revisada y nombres de buque produjo 14 pares en once expedientes. Un caso presenta lugares incompatibles en costas opuestas de Irlanda. Ninguna identidad se transfirió automáticamente.

### Cotejo de los siete volúmenes canadienses

Los [siete anexos de Canadá](../canada_inquiries.md) forman parte de los 21 volúmenes adicionales. La lectura por columnas cubrió 134 páginas, 71 de ellas giradas, y detectó 86 rejillas. Dio 258 referencias de investigaciones dentro de ventana y 861 filas del registro, con tres repeticiones de expedientes y una del registro. No se suman a las pérdidas. El control sobre 126 celdas obtuvo un 72,2 % de coincidencia estricta en el OCR bruto. Los totales impresos de 1914 y 1915 concuerdan en acciones de investigación y hay discrepancias en otras tablas. Esta familia tampoco permite generalizar el rendimiento del ensayo USLSS.

La revisión de cinco pares con días discrepantes confirmó la diferencia de un día en los [diez campos impresos](../validation/canada_dates.csv). El [filtro](../../pipeline/canadian_screen.py) suprime las fechas de cuatro expedientes que colocaban el fallo antes del incidente. De cinco horas halladas hay tres de varada, dos con fecha. El cruce con Nueva Escocia aporta 86 pares con día y nombre normalizado coincidentes. Solo *Mount Temple* tiene también hora de varada. Hubo un chubasco de nieve. La posición de Nueva Escocia tiene una incertidumbre estimada de 2 km. En la malla contemporánea de la luz más próxima el centroide cae sobre tierra y hay tanto posiciones en sombra como despejadas entre las alternativas. No se asigna una exposición histórica. El registro canadiense tiene 24 pares de coordenadas legibles y ninguna hora de varada. Ninguno de esos 24 figura en los 68 enlaces de investigación a registro.

### Disponibilidad conjunta por episodio en el corte 0.5.2

El [panel de episodios](../../pipeline/episode_support.py) toma el año y el identificador del testimonio desde la tabla de estaciones revisadas. Ignora las fechas candidatas del primer análisis de proximidad. El control de recuento deja 38.412 de los 39.437 pares del inventario marítimo, 857 estaciones y las mismas 5.851 pérdidas próximas. Al exigir episodio documentado sin conflicto de código resultan 807 pares con primeros encendidos en 47 estaciones y uno con una conversión Fresnel. Se conservan 509 pérdidas distintas en los 807 pares. Hay 92 pares con posición precisa y visibilidad topográfica moderna estable. La capa moderna no acredita una configuración histórica.

En una rama separada se revisaron las 105 entradas francesas del SHOM de 1800–1913. Se retuvieron 94 canónicas con fecha de pérdida y posición, sin derivados UKHO ni copias de EMODnet. Otras 17 se apartaron por sucesos deliberados, militares, volcánicos o fecha ambigua. Quedan 77 pérdidas y 661 pares. Se registran 118 pares con primeros encendidos y siete con cambios de óptica. Conservar atribución y licencia CC BY-SA 4.0 en cualquier reutilización de esta rama. No añadir los recuentos entre fuentes.

El control de [partes marítimos ICOADS](../shiplogs.md) cubrió los 1.368 meses del periodo. De 18.635.826 observaciones, 2.051.728 están a 15 millas o menos de alguna estación y 663.165 pasan los filtros de identificación, hora y posición. En los 36.669 partes con rumbo y velocidad positivos no hay ninguno con distancia de visibilidad válida. Al relajar la identificación y admitir otras plataformas aparecen 17, ninguno con código de niebla local. Hay 16 pérdidas en el inventario abierto con algún parte en la misma fecha y estación, y una en el SHOM. Al exigir que la estación tenga un episodio vinculado no queda ninguna en ninguno de los dos conjuntos. No se asigna el tiempo atmosférico de un parte a una pérdida.

La [prueba por tramos](../../pipeline/observability.py) evalúa los 162 primeros encendidos y 13 conversiones de 1800–1913. Hay 700 filas por rama al aplicar cuatro ventanas por episodio. En el cuadro se excluye el año del encendido y se estudian hasta veinte años a cada lado y quince millas. Se exige al menos una fuente de pérdidas común entre tramos. La columna de coincidencia anual exige, en ambos tramos, un parte en un año de pérdida de esa misma fuente. Los años previos retirados se cuentan desde el encendido hacia atrás.

| Rama | Años previos retirados | Estaciones con pérdidas en ambos tramos | También partes a ambos lados | También coincidencia anual | Varadas precisas y estables en ambos tramos tras exclusión de cinco años |
|---|---:|---:|---:|---:|---:|
| Marítima | 0 | 19 | 10 | 4 | — |
| Marítima | 5 | 13 | 8 | 2 | 0 |
| SHOM | 0 | 5 | 3 | 1 | — |
| SHOM | 5 | 3 | 2 | 1 | 0 |

En ±10 años, retirando los cinco previos, no hay ninguna estación con coincidencia anual en ambos tramos en la rama abierta y solo una en SHOM. En las 15 combinaciones de radio y ventana de cada fuente no se obtiene ningún par estación–fuente con varadas precisas, sector y terreno modernos estables a ambos lados tras retirar los cinco años anteriores. Tampoco hay ninguna reconversión con pérdidas de la misma fuente en ambos tramos. En ±20 años, 52 estaciones con encendido tienen partes a ambos lados y 43 al omitir el intervalo de anticipación. Ninguna tiene partes en los cuatro regímenes en ambas mitades. Las dos estaciones con cambio Fresnel y partes en ambos tramos pierden ese soporte al omitir los cinco años previos. La ausencia de cobertura anual impide codificar ceros de tráfico y siniestralidad.

## Replicación y falsación causal

La [réplica](../../pipeline/replicate.py) se fija a [Hotham, octubre de 2026](https://doi.org/10.5281/zenodo.23674178). La variable dependiente son menciones en Wikipedia. El PPML apilado con ventana de anticipación reproduce el resultado dentro de la tolerancia de 0,00001, con 235.346 observaciones, 128 grupos de evento y 127 conglomerados. Las menciones aumentan **36,70 %** en los cinco años anteriores. El cociente posterior es 0,880 con intervalo agrupado de 95 % de 0,691 a 1,120. Restringir el control a 300 km lo lleva a 1,001 y el placebo adelantado 15 años da 1,183. Las 999 permutaciones en 27 bloques dan p bilaterales de 0,049 y 0,379 para anticipación y periodo posterior, respectivamente. Se entregan curvas por ventana y errores Conley a 50, 100 y 200 km. No se atribuye un efecto a esos cocientes.

[Los tres diseños](../designs.md) incluyen PPML, controles temporales y espaciales, preperiodos, placebos y contrastes de sensibilidad. Las simulaciones se ejecutaron aparte con 100 réplicas por diseño. En ellas, omitir tráfico puede cambiar el signo del efecto y el intervalo Conley de 75 km puede tener cobertura insuficiente. El [adaptador histórico](../../pipeline/designs/historical.py) exige procedencia, regímenes, comparadores, evidencia de cobertura de ceros y exposición positiva. Las simulaciones no se empaquetan como observaciones.

| Estimador histórico | Bloques verificados | Evidencia que falta |
|---|---:|---|
| Triple diferencia noche despejada, día y niebla | 0 | Tráfico por celda, año y régimen, hora de la varada, visibilidad y fecha de encendido comprobadas conjuntamente |
| Discontinuidad espacial de sombra | 0 | Fronteras de época, precisión posicional, soporte a ambos lados y tráfico a distancia comparable |
| Reconversión Fresnel | 0 | Variación independiente en una misma torre sin cambios concurrentes y controles comparables |

Cada estimación histórica permanece nula en `causal_status.json`. El fichero de exclusiones incluye los SHA-256 de los insumos. UKHO, las simulaciones, la cronología hipotética y la ausencia de reportes no rellenan controles.

## Validación costera y satelital

El [método costero](../coast.md) parte de 15.010 posiciones y conserva por separado las relocalizaciones y las ambigüedades. De 6.264 series coherentes de Sentinel-2 en 2017–2025, 4.832 tienen los insumos necesarios para el recuento de exposición. Hay 12.025 pendientes de superficie y 13.119 mediciones modeladas de oleaje. Se conservan 2.572 observaciones satelitales adicionales. Sobre 818 posiciones reservadas, el 94,25 % de las distancias de los dos productos de 2020 discrepan en 30 m o menos. Pueden compartir errores de sensor.

El acercamiento supera el filtro en 27 posiciones. De ellas, dos tienen una P571 entre 1300 y 1913, indicador cronológico insuficiente para certificar antigüedad. Al cambiar el supuesto de pendiente de playa se señalan entre 12 y 34. En Winterton siete pares de marea comparable dan una mediana de 60 m de acercamiento, entre 55 y 65 al retirar un año sucesivamente. El objeto medido es la línea de agua clasificada.

### Inglaterra

Se contrastaron 159 posiciones del entorno de [NCERM 2024](https://ckan.publishing.service.gov.uk/dataset/national-coastal-erosion-risk-mapping-ncerm-national-2024) con 12 escenarios y el [DTM de 1 m](https://ckan.publishing.service.gov.uk/dataset/lidar-composite-digital-terrain-model-dtm-1m) de Environment Agency. De las 159, 39 presentan posible quiebre de 8 m en 20 m, 60 carecen de dirección consistente y 60 no permiten resolver el quiebre. A 6 y 12 m se detectan 47 y 31. Es una detección topográfica que requiere comprobar muros, terrazas y posición real de la torre.

Con SMP_2055_70CC hay 23 posiciones dentro del polígono y 38 sensibles al desplazamiento de 30 m. De las 55 con recuento de exposición, tres están dentro y el área bajo la curva ROC es 0,846. Con NFI_2105_95CC son 38 dentro y 44 sensibles, 13 de 55 y área 0,614. Son proyecciones condicionales y muy pocos positivos. No validan un resultado observado de daño.

### Estados Unidos

El [contraste](../../pipeline/usgs.py) se fijó en `a76d8f6` antes del cálculo. Fuente [U.S. Geological Survey, Henderson y colaboradores, 2026](https://doi.org/10.5066/P14MTEZ3), [metadatos, derechos CC0 y definiciones](https://cmgds.marine.usgs.gov/catalog/whcmsc/SB_data_release/DR_P14MTEZ3/National_Shoreline_Change_Rates_LT_metadata.html). Las 133.113 líneas tienen una pendiente histórica LRR en m/año y semiancho LCI90. Un valor negativo indica desplazamiento tierra adentro. Las épocas varían según la región. Atribuir al USGS y excluir uso náutico.

Se tomaron las 323 posiciones de Estados Unidos con serie válida en el rectángulo continental. El anclaje es la mediana por componente del vector a la orilla en 2023–2025. Se midió la distancia a cada transecto en la zona UTM local. Se requieren tres líneas próximas con eje a 30° o menos del vector, admitiendo el sentido inverso. Se comparan la mediana de las pendientes históricas y la pendiente reciente de Sen. El AUC mide si el recuento actual ordena los puntos con LRR negativa por encima del resto.

| Radio | Posiciones | Correlación de Spearman | AUC |
|---:|---:|---:|---:|
| 100 m | 60 | −0,412 | 0,291 |
| 250 m, principal | 70 | −0,357 | 0,278 |
| 500 m | 76 | −0,233 | 0,284 |

A 250 m hay 43 tendencias históricas negativas y 20 recientes negativas. Coinciden en signo 10 de las 32 parejas con ambas pendientes distintas de cero. Las otras 38 series recientes son planas. Entre 52 con índice, 32 tienen LRR negativa. Solo 22 posiciones tienen todas las series históricas terminadas antes de 2017, con correlación 0,111. El contraste retrospectivo adicional agrupa ubicaciones conectadas por un mismo transecto y conserva la de menor distancia. Quedan 60 en 22 celdas de un grado. Coinciden 10 de 25 signos no nulos y solo dos cambios recientes superan 30 m en valor absoluto. Al retirar cada celda el AUC varía de 0,185 a 0,289. Las líneas individuales y su incertidumbre se conservan en `separate/usgs/`.

**Falla la transferencia temporal.** Los mapas de arena y costa, los posibles traslados, la concentración regional y las diferencias de escala temporal impiden interpretar el desacuerdo como prueba de una inversión física del proceso. No se invirtió la puntuación para mejorar el AUC. El indicador queda limitado a priorizar la inspección de señales actuales.

## Contraste con Landsat en Australia

**La dirección de cambio coincide en 25 de 32 pares con pendiente distinta de cero en ambos productos. El recuento de exposición no discrimina con suficiente precisión los sitios en retroceso.** La comparación con [DEA Coastlines](https://knowledge.dea.ga.gov.au/data/product/dea-coastlines/) reduce la diferencia de periodos del ensayo estadounidense. Las dos fuentes satelitales comparten costa y meteorología. Miden magnitudes distintas, distancia al agua clasificada y desplazamiento de una línea ajustada por marea. No hay una referencia topográfica de campo.

El [protocolo fijado en `cb6e065`](../coast_au_protocol.md) incluye las 111 posiciones australianas con serie válida, 95 con recuento de exposición. Los vectores de 2023 a 2025 se aplicaron en la proyección UTM de las ventanas originales. Esto desplazó el anclaje hasta 16,24 m frente a la aproximación geodésica de las consultas, dentro de su margen. Se seleccionaron los tres puntos DEA con certeza `good` más cercanos a ese anclaje. Se retiraron los años señalados como atípicos por DEA, sin filtrar por significación. El radio limita la búsqueda. Al ampliarlo entran nuevos sitios, mientras que los tres puntos elegidos en los sitios ya cubiertos se mantienen.

| Radio | Pares de 111 | Zonas con nombre | Signos coincidentes entre no nulos | Spearman | Mediana de diferencias absolutas de pendiente en m/año | AUC y número con índice |
|---|---:|---:|---:|---:|---:|---:|
| 100 m | 51 | 31 | 17/24 | 0,272 | 0,503 | 0,528 en 44 |
| 250 m, principal | 64 | 35 | 25/32 | 0,409 | 0,510 | 0,551 en 54 |
| 500 m | 80 | 40 | 32/44 | 0,412 | 0,510 | 0,589 en 69 |

A 250 m hay 47 sitios con menos de tres puntos de calidad. De los emparejados, 62 comparten nueve años y dos comparten siete. Sentinel-2 tiene pendiente de Sen cero en 32 de 64. La diferencia absoluta mediana entre desplazamientos de los dos trienios extremos es 3,97 m. Al remuestrear 2.000 veces por zona, los percentiles 2,5 y 97,5 son 0,195–0,600 para Spearman, 0,242–0,666 m/año para la diferencia absoluta mediana de pendiente y 0,401–0,713 para el AUC. A 250 m falta el código de zona en una posición y a 500 m en dos. Se mantuvieron en un único grupo residual por radio para el remuestreo, sin asignarles una zona geográfica.

Entre los 54 con recuento de exposición, DEA tiene pendiente negativa en 7/14 con cero puntos, 18/27 con uno, 7/12 con dos y 1/1 con tres. Al retirar un grupo cada vez el AUC varía entre 0,515 y 0,578. Si se usan las tasas de largo plazo de DEA baja a 0,434. Al retirar posiciones dudosas quedan 37 pares, 31 con índice, con AUC de 0,485. No se ajustaron ni el índice ni sus umbrales.

### Comprobaciones exploratorias posteriores

- En 192 usos de puntos del contraste principal hay 186 identificadores únicos. Al excluir todas las posiciones que comparten algún punto quedan 60 pares, Spearman 0,433 y AUC 0,540 en los 50 con índice.
- Se repitió la extracción en 495 ventanas de Sentinel-2 para las 55 posiciones con una coordenada alternativa de lista. Primero se reprodujeron las distancias originales. Tras desplazar el origen, 50 series cumplen los criterios temporales y direccionales. De ellas, 20 mantienen el signo no nulo y 18 permanecen planas. Las otras 12 cambian entre pendiente nula y no nula. No hay inversión directa de signo. Estas pruebas conservan el recuento y el emplazamiento originales.
- **Babbage Island** (`Q66974694`) es la única alerta de la cohorte. Las medianas 2017–2019 y 2023–2025 difieren en −32,69 m en Sentinel-2. Al usar el punto de lista `nga:111-9252`, a 31,60 m, la diferencia es −31,47 m. Los tres puntos DEA emparejados, a 161–169 m del anclaje, dan −47,89 m y una pendiente de −8,49 m/año frente a −5,28 m/año en Sentinel-2. La mediana de las tasas de largo plazo de estos puntos es +0,26 m/año.
- En las nueve omisiones anuales ambas pendientes permanecen negativas. Omitir 2018 o 2019 reduce el desplazamiento de Sentinel-2 a −23,21 m, por debajo del umbral de 30 m en magnitud. Ningún punto DEA queda a 100 m. Al considerar por separado todos los puntos de calidad con años suficientes, 8/14 tienen pendiente negativa a 250 m y 9/29 a 500 m. Solo hay dos pares de escenas de marea similar. El resultado concierne a un segmento local de línea de agua. No permite extrapolar al resto de la isla ni estimar daño en la torre.

El [código de contraste](../../pipeline/dea.py) y sus [pruebas](../../pipeline/test_dea.py) dejan las observaciones y el diagnóstico en `separate/dea/`, con atribución a Bishop-Taylor, Nanson, Sagar y Lymburner, © Commonwealth of Australia (Geoscience Australia), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). PharosAtlas seleccionó puntos, emparejó años y calculó los contrastes. Se conservan los motivos de exclusión y la marca `calibrated=false`.

### Contraste incremental de los episodios franceses de 0.5.6

Se cambiaron solo las 32 fechas documentadas en las [listas impresas](../fr_optics.md) con respecto a 0.5.5. En la partición de SHOM se pasa de 125 a 179 pares de estación, episodio y pérdida, de 38 a 54 pérdidas únicas. Los pares vinculados a encendidos pasan de 118 a 165 y los de reconversión de 7 a 14. En 15 NM y ±20 años, excluyendo el año del cambio, los 34 pares del primer encendido pasan a 37, con 15 previos y 22 posteriores. Permanecen cinco estaciones con ambas ventanas en la misma fuente, tres al retirar los cinco años previos y cero al exigir además varada y precisión espacial. Ningún par de reconversión entra en esa ventana. Los 808 enlaces de la partición marítima permisiva se mantienen. Son pruebas de disponibilidad, sin estimación de efectos. El día registrado del siniestro no coincide con un día UTC de observación en los enlaces fechados de ninguna de las dos particiones.

### Solapamiento de líneas de visión en las listas de 1837 a 1872

El [diagnóstico por pérdida](../census_optics.md) queda bajo licencia de SHOM. De 376 pares próximos, 24 superan los controles geométricos y temporales en siete siniestros. Tres de los cuatro siniestros con al menos una sombra tienen además una dirección despejada hacia otra posición. El control impide interpretar una sola sombra como ausencia de iluminación. No se estima un efecto causal.
