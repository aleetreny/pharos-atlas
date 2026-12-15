# Oleada 1 · Catálogo, vínculos, cronología y señales

**Dictamen abierto.** Hay un catálogo consultable, una prueba externa con faros y boyas etiquetados y un compilador que supera el umbral de cobertura. No se ha demostrado que el catálogo sea el mayor del mundo ni se ha verificado la identidad, el uso marítimo y la vigencia de cada estación.

## Denominadores y linaje

- Se leyeron 42.994 características de las publicaciones 110 a 116 del [activo oficial de Marlin](https://github.com/ngageoint/marlin-android/tree/46a8bb640f5275073bcf34bb700e92c1e2d2098c). Es una instantánea antigua. En el reintento de la API y 14 enlaces a libros se recibieron 15 respuestas 503. El detalle se conserva en `data/raw/nga/bulletins/evidence.json`. Las correcciones posteriores a la instantánea son desconocidas.
- [NAVCEN](https://www.navcen.uscg.gov/msi) suministró 57.928 filas en 61 GeoJSON. Los siete volúmenes aportan respectivamente 9.230, 8.881, 14.338, 9.554, 3.992, 7.239 y 4.694 registros. No se ha verificado paridad con las antiguas ediciones XML.
- Wikidata aporta 10.093 objetos de Q39715 y sus subclases. Se conservan las declaraciones y su precisión temporal, además de 4.436 identificadores ARLHS unívocos. No se copió [WLOL](https://wlol.arlhs.com/) sin permiso. El [informe nacional](../national.md) documenta 27.524 registros de 18 fuentes. Incluye boyas y ópticas trasladadas. El manifiesto separa las restricciones de cada fuente.
- [Splink](../../pipeline/link.py) puntúa 43.995 pares. Los parámetros de comparación están fijados en código. Hay 5.812 enlaces con 5.770 QID. Ambos identificadores aportan evidencia en 4.644, el catálogo en 412, Admiralty en 268 y la combinación geográfica y nominal en 488. Se rechazan conflictos, sustituciones flotantes y candidatos próximos al mejor peso. Las probabilidades requieren calibración externa.
- La unión agrega 5.276 candidatas hidrográficas sin QID y 88 candidatas nacionales. De 15.457 objetos, la [proyección por estación](../../pipeline/stations.py) conserva 15.329 grupos, 14.971 georreferenciados. Se comparan todos los pares de un grupo para evitar cadenas de uniones erróneas. De 788 pares a 75 m se unieron 136. Se conservan 360 conflictos. Se identificaron por separado las tres fichas de Cape Hatteras, incluida una sin posición. Cada estación conserva los objetos originales en `membership.parquet`.
- Hay 180 códigos de país y 2.567 estaciones de Suecia (16,7 %). Europa 7.275, Asia 2.945, Norteamérica 2.564, Sudamérica 866, África 787, Oceanía 589, Antártida 17, mar abierto 36 y continente desconocido 250. Véase `global/station_coverage.csv`. La costa próxima de Natural Earth a menos de 0,25 grados es una etiqueta aproximada, sin valor jurisdiccional.
- El inventario ODbL de 85.881 objetos queda aislado. Hay 7.602 torres candidatas sin emparejar tras filtrar proximidad, entre ellas 3.937 sin nombre y 1.959 luces menores. Sumarlas al núcleo inflaría el recuento. No se incorporan atributos ni decisiones de OSM al clasificador o al catálogo.

## Clasificación de ayudas

Regresión logística ponderada sobre TF-IDF de la descripción y magnitudes físicas. La validación geográfica agrupa por celdas de un grado, con cinco particiones exteriores y calibración interna. Las observaciones con etiqueta de entrenamiento utilizan la predicción fuera de su partición.

| Referencia | N | Positivos | VP | FP | FN | Precisión | Exhaustividad | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Etiquetas débiles | 60.959 | 4.719 | 4.454 | 209 | 265 | 0,955 | 0,944 | 0,949 |
| Externa nacional | 756 | 617 | 596 | 15 | 21 | 0,975 | 0,966 | 0,971 |
| OSM separada | 2.833 | 1.570 | 1.539 | 27 | 31 | 0,983 | 0,980 | 0,982 |

Los contrastes externos exigen vecino a menos de 75 m, segundo vecino más de 100 m por detrás y una sola etiqueta por luz. La referencia externa OSM combina torre con `light_major` o boya. Las dos referencias externas favorecen casos de fácil clasificación, pueden compartir información de origen y no cubren la frontera entre balizas portuarias y faros. El umbral 0,92 se supera en esos conjuntos. Sigue sin certificarse en una muestra mundial de la decisión completa de publicación.

## Señales

De 70.021 filas con señal, 1.459 son RACON y 254 carecen de característica óptica. En las 68.308 restantes hay 68.214 reconocidas (99,86 %) y 67.224 con reproducción determinista (98,41 %). Se informan 518 conflictos y 472 casos con tiempos insuficientes, además de 93 expresiones desconocidas y una inválida.

De las reproducibles hay 15.072 con fases publicadas, 217 con repetición explícita inferida de la suma, 6.215 fijas, 4.710 isofases, 34.161 con anchuras ilustrativas y 6.849 con periodo supuesto. Las dos últimas categorías no prueban la duración real. El audio tiene 539 patrones publicados, 118 conflictos y 1.147 casos sin patrón verificable. RACON es radio y queda fuera del audio.

Un [segundo extracto NGA](https://artwaste.land/data/navigation-lights/) de Artificial Wasteland con 40.559 filas dio 39.464 coincidencias por clave, posición dentro de 100 m y primera línea idéntica. Entre ellas concuerdan 31.475/31.476 periodos impresos y 39.459/39.459 conjuntos de colores normalizados. Se contrasta la interpretación del texto compartido. No es una medición física ni una comprobación de vigencia. Véanse `research_only/nga_comparison.*`.

## Fechas

El [inventario NPS de 1994](https://www.npshistory.com/publications/historic-light-stations-1994.pdf) aporta 624 fichas y 192 candidatos de su apéndice parcial. Se han podido leer 619 fechas de establecimiento, 611 de construcción y 314 de óptica original. Se cruzaron 244 por nombre y estado con NRHP. Entre 151 comparables con nombre concordante, P571 discrepa 51 veces del establecimiento. En 77 casos la torre difiere del establecimiento y 16 P571 coinciden con la torre. No se equipara la óptica de origen de una torre nueva con una reconversión.

En España, entre 134 pares sin ambigüedad espacial bajo 250 m y similitud nominal de al menos 78, hay 26 discrepancias (19,4 %) contra apertura, 18 posteriores. A 100 m quedan 25/125 y a 1.000 m 26/138. En LAN se observan 39/64 diferencias con **construcción** bajo el mismo filtro a 250 m. La comparación por censo, de menor precisión nominal, revela 26/93 P571 posteriores a la primera observación en LAN y 1/41 en F-LAN. Las 46 posibles conversiones francesas están censuradas por intervalos. En 26 estaciones españolas con P571 y fecha de servicio P729 hay cinco discordancias con apertura para cada propiedad. No se sustituye automáticamente una propiedad por la otra.

La [cronología oficial de Cape Hatteras](https://www.nps.gov/caha/planyourvisit/chls.htm) documenta primer encendido en 1803, lente y elevación en 1854, nueva torre en 1870 y traslado en 1999. La ficha NPS de la página PDF 284 registra establecimiento en 1797. El cambio de lente está contaminado por el cambio de altura. Las lentes USLHS fechadas por fabricación carecen de una fecha de primer encendido comparable. Queda pendiente la validación mundial de encendidos y una revisión de enlaces difíciles.

La [segunda revisión de crónicas](../chronicles.md) limita el contraste explícito a 108 entidades con primer encendido y 89 comparables. Hay 16 discrepancias con P571, nueve de más de un año. Se retiraron las fechas inferidas solo de la fundación o construcción y se excluyeron referencias a torres vecinas. El archivo de hipótesis no sustituye los campos verificados del núcleo.
