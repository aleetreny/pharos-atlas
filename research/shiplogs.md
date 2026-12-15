# Partes marítimos y cobertura observada, 1800–1913

Se incorporó una fuente independiente para comprobar qué se conoce del tráfico y la visibilidad cerca de las luces. El número de partes disponibles depende de qué buques observaron, qué bitácoras se conservaron y qué colecciones se digitalizaron. **No se dispone del total de travesías.** El muestreo de bitácoras no permite tratar un año ausente como un año sin barcos o sin niebla.

## Origen e integridad

[International Comprehensive Ocean-Atmosphere Data Set, Release 3, Individual Observations](https://doi.org/10.5065/D6ZS2TR3), NSF NCAR GDEX y socios, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Se usó la versión IMMA1 R3.1.0 de la [distribución de archivos](https://gdex.ucar.edu/datasets/d548000/filelist/2). Se filtraron fechas, fuentes y posiciones, se calcularon distancias y ángulos solares y se agregaron los resultados. Se conserva la atribución en la entrega.

| Archivo | Bytes | SHA-256 |
|---|---:|---|
| 1800–1849 | 75.683.840 | `9ad7e07ef60e3ca0d280df38cbda882a3fc55072d870ad8e3ebfeb3e878d910b` |
| 1850–1899 | 579.829.760 | `0e357f4691cd34fe5c775bff3e5bfa0dccd3026143859f4412b6435e6bb344aa` |
| 1900–1929 | 2.265.128.960 | `2e7cbca232618ca0afd2ba693c1c00be6f03e1e0d2e9f057bad659969b4156d4` |

Se verificó el índice completo de cada archivo TAR. Se leyeron los 1.368 gzip de enero de 1800 a diciembre de 1913. Se excluyeron los meses siguientes del último TAR. El [lector](../pipeline/shiptracks.py) exige fecha del mes y versión coherentes, núcleo de 108 caracteres y primer anexo ICOADS 01 de 65. Se separaron 8.004.054 líneas que empiezan por `9815` sin un nuevo núcleo. Enero de 1900 tiene 31.033 líneas pero solo 16.354 partes. Para localizar un parte se usa el año, mes e índice de núcleo desde uno, sin contar esas extensiones. El inventario local conserva las huellas de cada partición.

## Del parte a la estación

1. Quedaron 18.635.826 partes con coordenadas válidas y código DUPS entre 0 y 2. Se buscaron estaciones con posición entre las 14.789 de referencia, con preselección cartesiana y recorte geodésico WGS84 a 27.780 m. Se usó la posición del catálogo moderno. No se interpolaron rutas.
2. Se localizaron 2.051.730 partes a 15 millas marinas de al menos una estación, con 17.198.528 coincidencias. Un mismo parte puede aparecer cerca de varias luces. Las estaciones oceanográficas, las plataformas no clasificadas y las posiciones interpoladas impedirían interpretar esta suma como tráfico.
3. El [filtro](../pipeline/shipweather.py) exige plataforma 1 o 5, identificador presente, día válido, hora UTC con precisión declarada, posición con LI 0, 4 o 5 y control ZNC 1. Los códigos están en las tablas C0, C1 y D9b de [IMMA1](https://osdata.gdex.ucar.edu/web/datasets/d548000/docs/R3.0.2-imma1.pdf). La hora usa centésimas de hora. Un identificador presente no acredita una travesía independiente ni elimina observaciones fondeadas.
4. Cumplen los filtros 663.167 partes distintos, con 2.830.842 coincidencias, 1.915.953 días por estación y 162.300 combinaciones de estación y año. Las 11.838 estaciones observadas tienen una mediana de 10 años con datos y un máximo de 79 sobre 114. Solo 3.043 tienen algún parte con visibilidad válida.

## Movimiento declarado

Se exigió rumbo DS de 1 a 8 y velocidad VS de 1 a 9. Los códigos previos a 1968 difieren en las velocidades, por lo que se usa solo el indicador de desplazamiento. Cumplen ambas condiciones 36.669 de los 663.167 partes retenidos, y 807 tienen ambos códigos a cero. Los restantes carecen de evidencia conjunta de desplazamiento o parada. Un identificador de plataforma no demuestra movimiento.

Ninguno de los 36.669 partes tiene además visibilidad VV válida. Una segunda consulta independiente sobre los 2.051.730 partes de proximidad encontró 17 observaciones con desplazamiento y VV al admitir cualquier plataforma y precisión. De ellas, 12 cumplen el resto de criterios pero carecen de identificador. Las otras cinco tienen plataforma 0, posición al grado entero y carecen de WW válido. Ninguna de las 17 tiene WW 41–49 válido. La cobertura de movimientos con visibilidad simultánea sigue siendo insuficiente aun relajando los filtros. Se trata de un vacío en los campos registrados. No significa ausencia de tráfico en niebla.

## Condiciones meteorológicas

Se retienen VV 90–99 con BNC 1, salvo VI 2, que puede señalar niebla sin distancia medida. Si falta VI, el método de observación es desconocido. WW requiere XNC 1. De 120.137 partes con VV válida, **119.758** proceden de una sola combinación de fuente y colección, SID 91 y DCK 201. De 144.730 con WW válida, 3.229 señalan niebla local mediante WW 41–49. Se distingue el código 40, que puede corresponder a niebla a distancia. Se mantienen separados los indicadores de niebla y de visibilidad baja.

El cálculo usa la [aproximación solar NOAA](https://gml.noaa.gov/grad/solcalc/solareqns.PDF), año bisiesto cuando corresponde y desplazamiento por longitud. Se comparan el instante nominal y los dos extremos de ±30 minutos. Día requiere sol por encima de 0° en los tres instantes y noche por debajo de −6°. Se excluye el resto de ambos estratos. Hay 307.158 partes diurnos y 269.738 nocturnos. Para el cruce conjunto se exige además que la posición permanezca dentro de las 15 millas añadiendo un margen de 8.000, 1.400 u 850 m según LI 0, 4 o 5. Esta sensibilidad al redondeo no cubre errores sistemáticos de navegación.

| Criterios simultáneos con ese margen | Día | Noche |
|---|---:|---:|
| Visibilidad alta, VV 98–99 y WW 0–3 | 915 | 677 |
| Visibilidad baja, VV 90–93 y WW 41–49 | 1.032 | 593 |

VV 98 corresponde a 20 km. Las clases de esta tabla y los escenarios físicos en millas marinas son diferentes. Solo 58 combinaciones de estación y año tienen los cuatro tipos de parte. La presencia de una observación en cada grupo tampoco acredita muestreo equilibrado.

## Control de falsación

Se compararon fecha de pérdida y día UTC del parte con coincidencia en la misma estación. En las 6.890 pérdidas abiertas solo aparecen 16 pérdidas con esta coincidencia, que producen 61 pares estación–pérdida. De esas pérdidas, 13 tienen al menos un parte con VV válida. En el bloque SHOM separado hay una pérdida con tres coincidencias y ninguna con VV válida. Los dos puntos pueden estar separados hasta 30 millas y las horas pueden diferir. Ninguna observación meteorológica se copia a la pérdida. El control sobre los episodios con año verificado se recalcula al empaquetar, por separado para el inventario abierto y el SHOM.

El directorio de entrega `separate/shiplogs` contiene la serie dispersa por estación y año, el recuento por colección sin repetir partes entre luces y el informe de soporte. Para cada episodio, `windows` exige observaciones en años estrictamente anteriores y posteriores en la misma estación. Se prueba excluir los cinco años previos. Las cuatro condiciones pueden corresponder a fechas distintas en cada tramo. No se estima un efecto. Los datos diarios y los vínculos de cada parte permanecen en el directorio local de investigación.

Los [comandos de reproducción](../pipeline/README.md) parten de los archivos originales. Las [pruebas](../pipeline/test_shiplogs.py) incluyen formato, exclusión de extensiones y duplicados, mediodía al cruzar el antimeridiano, niebla sin distancia, códigos dudosos, calendario, conservación de totales y separación de atribuciones.
