# Fallos marítimos de Rothery y localización de evidencia

## Del expediente al suceso

El [inventario de investigaciones](inquiries.md) produce 1.996 registros de 11 volúmenes con filas en ventana tras colapsar 38 repeticiones. El índice de expedientes no identifica por sí solo pérdidas únicas. La [lectura independiente](validation/rothery.md) por IA de los 188 intervalos de la [recopilación de Squarey de 1882](https://archive.org/details/adigestjudgment00rothgoog) localizó una segunda impresión de la página del *Orion* en el escaneo 105 y varios encabezados que el segmentador omitió. Se conservan las claves originales para poder reproducir la prueba. La copia 063 apunta a 062. El libro contiene también apelaciones y abordajes con más de un buque.

Los 187 registros sin la copia contienen 81 varadas principales, incluidas cuatro deliberadas de emergencia. Hay 78 fechas, 20 horas, 81 lugares textuales y cinco clasificaciones de luz. Solo en una varada coinciden luz y alguna visibilidad documentada, una distancia de medio cable que se conserva como `other`. El filtro estricto de día o noche y niebla o despejado devuelve cero.

Se añadieron aparte [ocho varadas sin clave propia](validation/rothery_extra.csv) encontradas por el lector. La única de estas ocho con ambos estratos estrictos corresponde al *Aros Bay*, frente a Dungeness Point el 18 de mayo de 1877, en noche despejada. No se toma la hora de paso cerca de la luz como hora exacta de varada. El índice contiene 89 varadas identificadas entre ambas ramas y puede omitir más. Su selección depende de la apertura de una investigación. No hay posición precisa, exposición histórica verificable, denominador de tráfico ni cobertura de todos los estratos. Se mantiene el veto causal.

## Prueba de localización

Se empleó Qwen2.5-7B-Instruct, revisión `a09a35458c702b33eeacc393d103063234e8bc28`, sobre texto de OCR existente. La facturación corresponde a cuatro ejecuciones en L40S. No se añaden páginas al recuento VLM. En los mismos 12 intervalos piloto, la generación libre entregó cinco estructuras válidas y dos impactos literales. Al imponer el inicio del JSON produjo 12 estructuras válidas y 12 impactos nulos. El control de literalidad descarta fragmentos generados sin respaldo. Ninguno de esos dos lotes entra en la exportación de pasajes seleccionados.

El siguiente piloto y el lote de 176 intervalos restantes restringen la respuesta a una letra de una lista de candidatos, con abstención explícita. Los candidatos proceden del OCR y se ordenan por cercanía a términos del accidente y rasgos geográficos. Solo un máximo único distinto de la abstención produce una selección. De 940 combinaciones de intervalo y campo, 673 tenían candidatos. Hay 360 selecciones, 313 abstenciones y 267 búsquedas sin candidato. Hay 116 impactos, 99 relojes, 137 lugares, cinco términos de visibilidad y tres de luz. Ningún registro tiene las cinco selecciones. La literalidad acredita procedencia. Una mención puede corresponder a otro buque, una salida o un rescate. En el caso *Swan* el segundo extremo de un intervalo carece de meridiano explícito y el selector no puede reconstruir la hora de contacto.

## Comparación de exactitud

La referencia se preparó sin acceso a las predicciones, sobre el mismo OCR con comprobaciones selectivas en el PDF. El procesamiento verifica los 245 recortes de las lecturas y 21 de los suplementos en sus páginas exactas del XML. La referencia requiere revisión humana. Se excluyen del contraste los 12 intervalos piloto y el original de la copia de *Orion* presente en el piloto. Quedan 175 intervalos, incluidos los que el índice segmentó mal. Los suplementos no se usan para medir el modelo.

| Campo | Método | Referencia conocida | Propuestas | Exactas | Contradicciones | Sin referencia | Precisión | Recobrado | F1 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Hora | Reglas | 34 | 11 | 5 | 0 | 6 | 0,455 | 0,147 | 0,222 |
| Hora | Qwen | 34 | 61 | 13 | 8 | 40 | 0,213 | 0,382 | 0,274 |
| Visibilidad | Reglas | 27 | 15 | 6 | 4 | 5 | 0,400 | 0,222 | 0,286 |
| Visibilidad | Qwen | 27 | 4 | 4 | 0 | 0 | 1,000 | 0,148 | 0,258 |
| Luz | Reglas | 18 | 5 | 0 | 1 | 4 | 0,000 | 0,000 | 0,000 |
| Luz | Qwen | 18 | 3 | 2 | 0 | 1 | 0,667 | 0,111 | 0,190 |

Se exige igualdad al minuto en formato de 24 horas incluso en relatos aproximados. Los relojes que no se pueden convertir quedan fuera del numerador y denominador de propuestas. La comparación de visibilidad admite niebla, bruma, tiempo cerrado y despejado por separado. Excluye `other` y datos ausentes de la referencia conocida. La precisión de coincidencia divide los aciertos por todas las propuestas interpretables, incluidas las que carecen de referencia. Un caso sin referencia no es un error probado. No se evalúan impacto ni lugar por coincidencia léxica. La mayor cobertura de relojes y los cuatro aciertos meteorológicos no justifican imputación.

## Control del lugar y la hora

Se contrastaron las 89 varadas con entradas de [GeoNames](https://www.geonames.org/) (CC BY 4.0) de las Islas Británicas, Francia y España, sin usar la proximidad al faro para resolverlas. En la [tabla de correspondencias](validation/rothery_places.csv) se documentan 21 accidentes geográficos, nueve referencias con distancia o rumbo y 12 lugares de contexto. Quedan 47 sin resolver. Los alias de un mismo identificador se apartaron antes del cruce. La referencia moderna no se desplaza ni se convierte en lugar observado de pérdida.

El recorrido por el mar de Irlanda desde Liverpool hacia Dublín sitúa Clogher Head al este de Irlanda. En *Black Rock* se empleó el acceso a Falmouth. En *Long Sand* se tuvo en cuenta la mención de Shipwash. En el caso 136 se retuvo Carnsore Point y se descartó asignar la varada a los homónimos de Barrel Rock. Para el caso 131 se utilizó la punta de Cornualles citada en el texto. El nombre Lizard Point también aparece en Scilly y en el nordeste inglés. Estas decisiones son contrastes de contexto por IA. Las coordenadas no tienen precisión certificada para calcular sombras.

Solo once episodios tienen día, hora y referencia. Se aplicó la [función solar](../pipeline/incident_context.py) bajo la hipótesis de reloj solar medio local, con todos los minutos de ±30, ±60 y ±90. El número de casos cuyo máximo solar queda bajo −6° es ocho, ocho y siete. Los que permanecen por encima del horizonte son uno, cero y cero. El resto cambia de régimen o coincide con el crepúsculo. *Brest*, el único de los once con niebla explícita, deja de ser estable al ampliar el intervalo de 60 a 90 minutos. Se conservan por separado las menciones literales. No se deduce exposición histórica.

## Solapamientos por fecha revisada y buque

De los 187 intervalos sin la copia de *Orion*, el lector aporta 161 días y el analizador automático 49. Comparten 47, con 21 coincidencias exactas y 26 desacuerdos, cinco de ellos superiores a 31 días. Hay una fecha automática de vista anterior al suceso revisado. Las fechas se guardan en columnas distintas. El análisis por día no sustituye una discrepancia por la otra.

Se buscaron las 169 fechas incluidas las ocho varadas adicionales en el inventario marítimo canónico abierto, sin UKHO. De 1.090 registros de 1876–1880 con tres componentes temporales, 1.088 tienen día de calendario válido. Hay 156 pares coincidentes por día. Se separaron nombres unidos por *and* o *&*, se retiraron sufijos de buque, puntuación y palabras de menos de cuatro letras tras concatenar. Se conservó la similitud máxima de caracteres de RapidFuzz en cada par. El umbral exploratorio de 75/100 aplicado tras observar candidatos da 14 pares en once expedientes. Cinco pares cuentan con posición de registro. Estas referencias sirven para revisar solapamientos. No se utilizan para corregir automáticamente la fecha, la posición ni la identidad.

- *Helvetia* y *Fanny* son dos buques enfrentados en un único abordaje. La varada del *Augusta* y el *Flying Hurricane* también produce dos referencias.
- El *Sardinian* figura en dos inventarios del mismo episodio de Moville. Las dos entradas se mantienen para contrastar procedencia.
- La ruta descrita para *Alexandra* pasa de Liverpool hacia Dublín y sitúa el accidente cerca de Clogher Head. El registro WIID W09383 menciona Kerry, en la costa opuesta. Se prohíbe transferir su posición al fallo. El nombre del cabo tampoco es único en GeoNames.

## Reproducción

Desde la caché, ejecutar `python -m pipeline.case_index` y `python -m unittest pipeline.test_judgments`. Se comprueban los cuerpos del OCR, el conjunto de preguntas, los lotes, las versiones del código que generó los candidatos, los hashes de las lecturas, la edición escaneada y el enlace con el inventario de expedientes. Los ficheros de resultados de inferencia originales quedan fuera de Git. El contrato del paquete describe los índices y las restricciones de uso.
