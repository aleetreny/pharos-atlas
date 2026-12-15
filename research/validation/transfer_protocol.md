# Protocolo de transferencia de clasificación entre proveedores

Decisión previa a la carga de reservas nuevas. La referencia de partida es el corte 0.5.2. Las decisiones históricas de sus 98.259 ayudas y la revisión de sus nueve proveedores ya son conocidas. Los resultados sobre esas fuentes son diagnósticos posteriores a inspección. Se mantiene la cifra original incluso cuando se identifica una etiqueta o vecindad errónea.

## Identidad antes de tipología

- Cruzar las posiciones por proveedor con la tabla de ayudas NGA y USCG. Exigir menos de 75 m y más de 100 m de margen respecto de la segunda ayuda. Exigir también que la observación sea la más cercana en sentido inverso, con más de 10 m de margen, considerando **todas** las observaciones geolocalizadas del proveedor, incluidas las sin clase. Comparar también a 25 y 150 m. Descartar coincidencias de múltiples proveedores. Estos criterios definen un contraste espacial y no certifican identidad.
- Conservar el tipo explícito del proveedor como referencia principal. Son positivos los faros o estaciones de faro explícitas, las torres históricas y los soportes de luz franceses con marca de torre. Son negativos los flotantes y la lista de luces menores y enfilaciones de `pipeline.support`. No seleccionar la referencia por un valor de alcance o elevación. En la capa brasileña, la distinción solo procede del nombre explícito Farol o Farolete. Cualquier nombre ambiguo queda sin etiqueta.
- Separar como sensibilidad la función de espigón de las torres japonesas y coreanas. Para esa sensibilidad se buscarán los términos locales 防波堤 y 방파제 en el nombre de origen. Mantener la etiqueta de torre en la prueba principal. Comparar también flotantes solos como negativos, informando del tamaño. No convertir ese subconjunto en el resultado mundial.

## Clasificador, controles y límites

Se ajustará una regresión logística regularizada, con indicadores físicos y léxicos de NGA y USCG, altura de estructura, entorno, tipos de señal, vínculo de catálogo y descripción de la marca. Se repetirá sin información de QID. Se usará probabilidad de corte 0,5. Se comparará con la admisión original de extremo a extremo. Ni el nombre local del registro de contraste, ni la nacionalidad, coordenadas absolutas, identificadores concretos o su tipología entrarán en los rasgos. Excluir OSM. Las fuentes sin licencia de reutilización acreditada solo entran en resultados agregados.

Usar las fuentes admisibles de `global/registers` para entrenar. Excluir por turno todo el proveedor y todo país presente en la partición de prueba, además de cualquier QID compartido o ayuda a 1 km o menos. Informar de los resultados fuera de muestra por proveedor y del conjunto, con intervalos al remuestrear celdas de un grado. El modelo final se estima sobre el conjunto de entrenamiento completo. Evaluar cualquier registro nuevo sin inspeccionar sus predicciones para ajustar reglas. La reserva principal excluye países vistos en el entrenamiento, solapes de ayuda, QID y proximidad a 1 km. Distinguir fuentes que no contengan ambas clases.

Ningún resultado de una muestra seleccionada o sin suficientes clases da por sí solo el visto bueno mundial. No promover ni quitar estaciones automáticamente. El diagnóstico requiere el F1 de 0,92 en transferencia y en reserva e inspección posterior de cobertura, fugas y representatividad antes de una modificación.

## Adenda posterior al diagnóstico en los proveedores conocidos

Se congela también una regla exploratoria de veto y rescate, `proposed`, antes de examinar el nuevo panel. Se seleccionó entre cinco variantes sobre las 2.281 observaciones con proveedor excluido. Usa disponibilidad de QID, admisión histórica, altura, alcance y descripción. Es una comparación ajustada en esas observaciones, incluso cuando se ha excluido al proveedor del ajuste logístico. Debe informarse por separado de las dos regresiones y de la admisión vigente. Se mantienen la definición, el corte, los radios y los controles de la prueba primaria.
