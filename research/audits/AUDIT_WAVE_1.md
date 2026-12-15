# Oleada 1 · Catálogo, vínculos, cronología y señales

**Dictamen abierto.** Hay un catálogo consultable, una prueba externa con faros y boyas etiquetados y un compilador que supera el umbral de cobertura. No se ha demostrado que el catálogo sea el mayor del mundo ni se ha verificado la identidad, el uso marítimo y la vigencia de cada estación.

## Denominadores y linaje

- Se leyeron 42.994 características de las publicaciones 110 a 116 del [activo oficial de Marlin](https://github.com/ngageoint/marlin-android/tree/46a8bb640f5275073bcf34bb700e92c1e2d2098c). Es una instantánea antigua. En el reintento de la API y 14 enlaces a libros se recibieron 15 respuestas 503. El detalle se conserva en `data/raw/nga/bulletins/evidence.json`. Las correcciones posteriores a la instantánea son desconocidas.
- [NAVCEN](https://www.navcen.uscg.gov/msi) suministró 57.928 filas en 61 GeoJSON. Los siete volúmenes aportan respectivamente 9.230, 8.881, 14.338, 9.554, 3.992, 7.239 y 4.694 registros. No se ha verificado paridad con las antiguas ediciones XML.
- Wikidata aporta 10.093 objetos de Q39715 y sus subclases. Se conservan las declaraciones y su precisión temporal, además de 4.436 identificadores ARLHS unívocos. No se copió [WLOL](https://wlol.arlhs.com/) sin permiso. El [informe nacional](../national.md) documenta 27.524 registros de 18 fuentes. Incluye boyas y ópticas trasladadas. El manifiesto separa las restricciones de cada fuente.
- [Splink](../../pipeline/link.py) puntúa 43.995 pares. Los parámetros de comparación están fijados en código. Hay 5.812 enlaces con 5.770 QID. Ambos identificadores aportan evidencia en 4.644, el catálogo en 412, Admiralty en 268 y la combinación geográfica y nominal en 488. Se rechazan conflictos, sustituciones flotantes y candidatos próximos al mejor peso. Las probabilidades requieren calibración externa.
- La unión agrega 5.276 candidatas hidrográficas sin QID y 88 candidatas nacionales. De 15.457 objetos, la [proyección por estación](../../pipeline/stations.py) conserva 15.329 grupos, 14.971 georreferenciados. Se comparan todos los pares de un grupo para evitar cadenas de uniones erróneas. De 788 pares a 75 m se unieron 136. Se conservan 360 conflictos. Se identificaron por separado las tres fichas de Cape Hatteras, incluida una sin posición. Cada estación conserva los objetos originales en `membership.parquet`.
- En la agrupación anterior a la revisión de códigos hay 180 códigos de país y 2.567 estaciones de Suecia (16,7 %). Europa 7.275, Asia 2.945, Norteamérica 2.564, Sudamérica 866, África 787, Oceanía 589, Antártida 17, mar abierto 36 y continente desconocido 250. Véase `global/station_coverage.csv`. La costa próxima de Natural Earth a menos de 0,25 grados es una etiqueta aproximada, sin valor jurisdiccional.
- El inventario ODbL de 85.881 objetos queda aislado. Hay 7.602 torres candidatas sin emparejar tras filtrar proximidad, entre ellas 3.937 sin nombre y 1.959 luces menores. Sumarlas al núcleo inflaría el recuento. No se incorporan atributos ni decisiones de OSM al clasificador o al catálogo.

## Clasificación de ayudas

Regresión logística ponderada sobre TF-IDF de la descripción y magnitudes físicas. La validación geográfica agrupa por celdas de un grado, con cinco particiones exteriores y calibración interna. Las observaciones con etiqueta de entrenamiento utilizan la predicción fuera de su partición.

| Referencia | N | Positivos | VP | FP | FN | Precisión | Exhaustividad | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Etiquetas débiles | 60.959 | 4.719 | 4.454 | 209 | 265 | 0,955 | 0,944 | 0,949 |
| Externa nacional | 756 | 617 | 596 | 15 | 21 | 0,975 | 0,966 | 0,971 |
| OSM separada | 2.833 | 1.570 | 1.539 | 27 | 31 | 0,983 | 0,980 | 0,982 |

Los contrastes externos exigen vecino a menos de 75 m, segundo vecino más de 100 m por detrás y una sola etiqueta por luz. La referencia externa OSM combina torre con `light_major` o boya. Las dos referencias externas favorecen casos de fácil clasificación, pueden compartir información de origen y no cubren la frontera entre balizas portuarias y faros. El cuadro mide puntuaciones previas a los filtros. La prueba de aceptación incluye las decisiones efectivas de catálogo que se indican a continuación.

### Revisión adversarial de la selección

[Reproducción por clave de luz](../../pipeline/components.py). La admisión en el catálogo da F1 0,986 en las 756 observaciones nacionales. En las 2.833 de OSM da precisión 0,992, exhaustividad 0,846 y F1 **0,913**. Los 242 falsos negativos carecen de QID. Para ese estrato el F1 es 0,756. Un filtro adicional de tipología, emplazamiento y dimensiones recupera 31 positivos y añade un falso positivo en OSM. El F1 combinado sube a 0,924 y el del estrato sin QID a 0,793. Se ideó el filtro tras ver los fallos. Sus 887 candidatas siguen fuera de los recuentos.

[Prueba adicional](../../pipeline/transfer.py) fijada en `7bb047c` antes del cálculo. Se contrastan tipologías de nueve registros adicionales a menos de 75 m con separación del siguiente vecino mayor de 100 m. Se eliminan conflictos y 71 luces ya evaluadas en el primer contraste nacional. De 1.655 pares únicos, 495 son positivos según la tipología normalizada de origen. El catálogo admite 339 de los 495 y 128 negativos. El F1 de admisión es **0,705**. A 25 y 150 m da 0,695 y 0,702 respectivamente. Al retirar los 172 pares presentes en la evaluación OSM queda 0,609. Comparar solo con las 21 flotantes eleva el F1 de la puntuación a 0,968 y el de admisión a 0,809. Este último conjunto tiene muy pocos negativos. El criterio amplio puede contar como faros los soportes SHOM sin torre y también penalizar torres de enfilación clasificadas por función.

[Segundo modelo](../../pipeline/support.py). La tipología revisada considera por separado el soporte francés con torre, descarta los soportes ambiguos y exige un único proveedor por ejemplo. Sobre 2.401 ejemplos de 11 proveedores con 664 positivos, la regresión logística con rasgos textuales, alcance, cota y disponibilidad de QID pasa de F1 0,868 en cinco particiones geográficas a **0,612** dejando fuera por turno un proveedor entero. Sin QID da 0,543. Destacan los 323 falsos positivos canadienses y 236 franceses. Vetar marcas explícitas de canal o enfilación tras el diagnóstico lleva a 0,768. Los pesos y predicciones se conservan en `separate/transfer`. No se modifican estaciones con resultados de esta prueba. **No supera el umbral de aceptación mundial.**

### Reserva adicional por país

El [ensayo contextual](../../pipeline/contextual.py) se fijó en `0af1a7c` antes de entrenar. Compara 320 árboles aleatorizados con y sin densidad y diferencias de alcance y elevación frente a las ayudas próximas. La reserva usa seis fuentes de cinco países. Se evalúan sin transferir atributos al modelo las referencias de España (HNGIS y boyas de © IHM), Ecuador (INOCAR), India (DGLL), Turquía (KEGM, solo históricas) y Uruguay (SOHMA). Cada pareja exige distancia inferior a 75 m y margen de más de 100 m respecto al segundo vecino. Ninguna de las 280 ayudas comparte QID con el entrenamiento y la separación mínima es 1.619 m redondeados. Los resultados por fuente son agregados. No se emplea la etiqueta española de luz mayor derivada de altura o alcance.

| Selección | Admisión original | Árboles con rasgos de la ayuda | Con entorno | Con entorno sin QID |
|---|---:|---:|---:|---:|
| F1 dejando fuera un proveedor, 2.401 | 0,816 | 0,586 | 0,579 | 0,556 |
| F1 reserva a 75 m, 280 | 0,981 | 0,907 | 0,937 | 0,960 |
| F1 reserva a 25 m, 181 | 0,976 | 0,900 | 0,935 | 0,954 |

La admisión original acierta 228 positivos, omite seis y admite tres negativos en la reserva. Hay 234 positivos de 280 y 152 corresponden a HNGIS. Solo Ecuador contiene ambas clases. Allí la admisión original da F1 0,901 y el nuevo clasificador 0,727. La reserva carece de representatividad mundial. La cobertura de negativos y la convención que define una luz mayor varían mucho por país. Se mantienen los modelos adicionales en investigación sin sustituir la admisión.

## Señales

De 70.021 filas con señal, 1.459 son RACON y 254 carecen de característica óptica. En las 68.308 restantes hay 68.214 reconocidas (99,86 %) y 67.224 con reproducción determinista (98,41 %). Se informan 518 conflictos y 472 casos con tiempos insuficientes, además de 93 expresiones desconocidas y una inválida.

De las reproducibles hay 15.072 con fases publicadas, 217 con repetición explícita inferida de la suma, 6.215 fijas, 4.710 isofases, 34.161 con anchuras ilustrativas y 6.849 con periodo supuesto. Las dos últimas categorías no prueban la duración real. El audio tiene 539 patrones publicados, 118 conflictos y 1.147 casos sin patrón verificable. RACON es radio y queda fuera del audio.

Un [segundo extracto NGA](https://artwaste.land/data/navigation-lights/) de Artificial Wasteland con 40.559 filas dio 39.464 coincidencias por clave, posición dentro de 100 m y primera línea idéntica. Entre ellas concuerdan 31.475/31.476 periodos impresos y 39.459/39.459 conjuntos de colores normalizados. Se contrasta la interpretación del texto compartido. No es una medición física ni una comprobación de vigencia. Véanse `research_only/nga_comparison.*`.

## Fechas

El [inventario NPS de 1994](https://www.npshistory.com/publications/historic-light-stations-1994.pdf) aporta 624 fichas y 192 candidatos de su apéndice parcial. Se han podido leer 619 fechas de establecimiento, 611 de construcción y 314 de óptica original. Se cruzaron 244 por nombre y estado con NRHP. Entre 151 comparables con nombre concordante, P571 discrepa 51 veces del establecimiento. En 77 casos la torre difiere del establecimiento y 16 P571 coinciden con la torre. No se equipara la óptica de origen de una torre nueva con una reconversión.

En España, entre 134 pares sin ambigüedad espacial bajo 250 m y similitud nominal de al menos 78, hay 26 discrepancias (19,4 %) contra apertura, 18 posteriores. A 100 m quedan 25/125 y a 1.000 m 26/138. En LAN se observan 39/64 diferencias con **construcción** bajo el mismo filtro a 250 m. La comparación por censo, de menor precisión nominal, revela 26/93 P571 posteriores a la primera observación en LAN y 1/41 en F-LAN. Las 46 posibles conversiones francesas están censuradas por intervalos. En 26 estaciones españolas con P571 y fecha de servicio P729 hay cinco discordancias con apertura para cada propiedad. No se sustituye automáticamente una propiedad por la otra.

La [cronología oficial de Cape Hatteras](https://www.nps.gov/caha/planyourvisit/chls.htm) documenta primer encendido en 1803, lente y elevación en 1854, nueva torre en 1870 y traslado en 1999. La ficha NPS de la página PDF 284 registra establecimiento en 1797. El cambio de lente está contaminado por el cambio de altura. Las lentes USLHS fechadas por fabricación carecen de una fecha de primer encendido comparable. Queda pendiente la validación mundial de encendidos y una revisión de enlaces difíciles.

La [segunda revisión de crónicas](../chronicles.md) limita el contraste explícito a 108 entidades con primer encendido y 89 comparables. Hay 16 discrepancias con P571, nueve de más de un año. Se retiraron las fechas inferidas solo de la fundación o construcción y se excluyeron referencias a torres vecinas. El archivo de hipótesis no sustituye los campos verificados del núcleo.

## Controles posteriores

La última edición de Marlin comprobada llega a la semana 34 de 2022 salvo la publicación 110, que llega a la semana 1. Los antiguos XML de USCG devolvieron 403. Los GeoJSON llegan al 13 de diciembre de 2026 y la comprobación adicional abarca siete PDF semanales del día 9. La [revisión de vigencias](../vintages.md) añade 12.197 observaciones con 8.248 sectores de Francia, Finlandia y Países Bajos. Para evitar atribuciones dudosas, en la capa principal solo se utiliza el contraste con registros de licencia identificada.

De 11.088 luces, 8.917 quedan sin contrastar, 724 con indicación de actividad en una lista nacional, 748 con la fecha de corte USCG, 560 con identidad pendiente, 115 con coincidencia óptica, 20 con otras indicaciones y cuatro con posible extinción. Los vetos de identidad, tipo, óptica y dirección afectan a 1.949. Solo 1.036 cumplen los filtros de `catalog_light_candidates`. Ninguna acredita servicio en tiempo real.

El [contraste regional](../regional.md) añade 5.813 observaciones de 14 fuentes con 1.170 archivos. Incluye 211 expedientes indios y 41 suplementos japoneses. De 31 enlaces propuestos con años comparables, 27 coinciden con P571. En Pondicherry hay 143 años de diferencia. La muestra es pequeña y selectiva. Los soportes coreanos y franceses carecen de clasificación automática como faro por la sola presencia de una luz.

La tabla integrada de [registros](../../pipeline/registers.py) admite 35.399 observaciones de 20 fuentes de los tres inventarios. Hay 35.117 coordenadas y 1.847 vínculos candidatos con 1.724 estaciones. El filtro exige país compatible, separación del segundo candidato, ausencia de conflicto de identificador y evidencia del propio registro, nombre normalizado o código del Almirantazgo. Se conservan por separado los registros sin vínculo y las discrepancias. Los conjuntos regionales, históricos y nacionales se solapan. No se suman al número de estaciones.

## Decisiones de la entrega

La [conciliación](../../pipeline/projection.py) conserva 15.329 claves históricas. Hay 223 pares entre estaciones con doble identificador compartido, 41 sin posición Wikidata. Estos conflictos reciben un mismo `count_id` para evitar contarlos dos veces. Se mantienen sus evidencias separadas. El recuento provisional deja **15.106** unidades, **14.789** con posición y 180 códigos nacionales. Europa 7.229, Asia 2.911, Norteamérica 2.530, Sudamérica 813, África 754, Oceanía 569, Antártida 17, mar abierto 33 y desconocido 250. Suecia 2.565 (16,98 %). El detalle está en `global/counted_coverage.csv`. Queda sesgo geográfico y de fuente.

Se retienen 22 conflictos de identidad. Fastnet CIL_78 queda sin asignación preferente y la boya próxima a Howth pierde la confirmación de actividad. Se retiran las 68 fechas heredadas de Mérimée y se conservan los 99 registros originales de datación, 17 de ellos con varios años. La fecha de un edificio no identifica automáticamente la torre vigente.

[Revisión adicional de los 42 eventos federales](../validation/chronicle_projection.csv) por IA. Cada fila fija el hash del pasaje, la estación, el año y el tipo. De 30 referencias explícitas al primer encendido resultan 28 estaciones. Hay dos sustituciones de óptica documentadas, Ocracoke y Whitefish Point. Se mantienen aparte tres fundaciones, Fire Island por conflicto de establecimiento, tres ópticas iniciales, dos torres nuevas y un cambio de rotación. Junto con el caso contrastado de Cape Hatteras quedan 29 fechas de encendido, 199 de torre y tres de cambio Fresnel proyectadas sobre estaciones. Las afirmaciones candidatas siguen vinculadas a su fuente y sin autorización como tratamientos.

Cada una de las 11.088 señales principales conserva la relación con todas las filas de la misma ayuda, 12.322 en total. Las 1.234 secundarias comprenden 422 luces, 770 RACON, 22 de tipo desconocido y 20 sin compilar. Coinciden las coordenadas y no hay conflictos de código en ese conjunto. La luz roja de Eddystone tiene su propio sector de 110° a 133° y 8 millas de alcance.
