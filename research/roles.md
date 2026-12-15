# ¿Se reconoce un faro fuera del catálogo de entrenamiento?

**Decisión del corte 0.5.3.** Conservar la admisión original y mantener las dos regresiones y la regla de revisión como diagnósticos. La reserva geográfica da F1 0,939 para la decisión vigente, pero al restringirla a proveedores que aportan ambas clases baja a 0,916. En 11 proveedores ya conocidos el F1 es 0,817. La meta de 0,92 a escala mundial sigue pendiente.

## Qué cambia en la referencia antigua

El [protocolo](validation/transfer_protocol.md) se fijó en `8837f01`. Se preservó el control de 0.5.2 con SHA-256 `6cb1a2e0915a169b44c5ac0cd557cf30efd4c3365dfb017b1bbb98cdfa5e0775`. Las 1.726 parejas incluyen 71 ya usadas en el contraste nacional. Se excluyen esas 71 del diagnóstico de transferencia. De las 1.655 restantes, en 27 hay otra observación más cercana del mismo proveedor, aunque carezca de tipo, y en otras 22 la ventaja es de 10 m o menos. En Finlandia, tres de los cuatro aparentes falsos positivos flotantes tenían otra señal a menos de cuatro metros.

El inventario brasileño agrupa *farol* y *farolete*. La [norma de la autoridad marítima brasileña](https://www.marinha.mil.br/sites/default/files/atos-normativos/dhn/normam/normam-601.html) distingue esos términos. Se usan los nombres de la fuente, sin utilizar el alcance NGA para construir la etiqueta de contraste. De 326 observaciones resultan 185 faros explícitos, 79 luces menores y 62 sin distinción suficiente. La [definición IALA](https://www.iala.int/wiki/dictionary/index.php/Lighthouse) y los [criterios franceses](https://www.mer.gouv.fr/sites/default/files/2021-03/14103-3_brochurePHARES_WEB-pap.pdf#page=3) ayudan a interpretar la heterogeneidad de los soportes.

| Filtro aplicado a las mismas decisiones | Pares | VP | FP | FN | F1 |
|---|---:|---:|---:|---:|---:|
| Control original | 1.655 | 339 | 128 | 156 | 0,705 |
| Solo reciprocidad y margen inverso | 1.606 | 334 | 115 | 155 | 0,712 |
| Solo distinción brasileña | 1.628 | 323 | 130 | 103 | 0,735 |
| Ambos | 1.579 | 318 | 117 | 102 | 0,744 |

Cada cambio afecta al denominador o las etiquetas. Ninguno mejora el clasificador por sí mismo. El paquete conserva agregados completos y 1.478 pares de consulta. Los 248 de IBGE, DIMAR y SHN WFS quedan solo en la caché de análisis por sus condiciones de uso.

## Comparación fijada antes de abrir la reserva

[Modelo y controles](../pipeline/roles.py) fijados en `c34661d`, [regla adicional](../pipeline/roles.py) en `bb49541`. La regla se eligió entre cinco pruebas sobre proveedores conocidos. La inferencia de las 98.259 ayudas produjo un Parquet idéntico antes y después de añadir la reserva. Las etiquetas de los nuevos proveedores se obtuvieron por separado. El criterio positivo es el tipo de faro o torre designado, con las excepciones del protocolo. Una torre puede tener función de enfilación. La coincidencia posicional no garantiza identidad ni confirma la fecha del edificio.

Se retiene la primera ayuda a menos de 75 m, con diferencia mayor de 100 m a la segunda y ventaja recíproca superior a 10 m entre todas las observaciones del proveedor. Distancias de cuerda sobre esfera de radio 6.371 km. Solo se admite un registro de referencia por ayuda. En la validación se retiran por turno el proveedor, los países representados en su prueba, los QID compartidos y cualquier vecino a 1 km o menos. Para el entrenamiento completo se pasó de 2.648 parejas candidatas a 2.491 recíprocas, 2.423 separadas y 2.281 únicas, de las que 634 son positivas. Las regresiones logísticas usan corte 0,5. Los intervalos se obtienen con 1.000 remuestreos de celdas de un grado. No incluyen incertidumbre por definición nacional ni por cobertura.

| Panel y tamaño | Admisión vigente | Logística | Logística sin rasgos de QID | Regla exploratoria |
|---|---:|---:|---:|---:|
| Proveedor excluido, 2.281 | 0,817 | 0,549 | 0,509 | 0,853 |
| Anterior AR, BR y CO, 218 | 0,937 | 0,833 | 0,909 | 0,899 |
| Reserva nueva, 242 | **0,939** | 0,890 | 0,849 | 0,901 |
| Reserva nueva sin QID, 144 | 0,667 | 0,478 | 0,509 | 0,710 |
| OSM, 2.833 | 0,913 | 0,900 | 0,908 | 0,889 |
| OSM sin vecinos ni QID del ajuste, 2.551 | 0,906 | 0,894 | 0,910 | 0,883 |

La logística con QID acumula 634 falsos positivos entre proveedores conocidos, 281 de Canadá y 348 de Francia. Las 562 referencias canadienses que superan el filtro son negativas. Los 1.976 registros de torre o faro de Canadá no distinguen el tipo requerido. La regla exploratoria reduce los falsos positivos de la admisión de 145 a 69 a costa de pasar de 96 a 111 omisiones. En la reserva pierde frente a la decisión vigente. El [contraste OSM](../pipeline/role_osm.py) se calcula solo al finalizar y sus resultados se guardan exclusivamente en `separate/odbl/`.

## Reserva por país y cobertura efectiva

La [reserva](holdout_aids.md) contiene 2.738 referencias. El cruce pasa de 268 a 247 con reciprocidad y a 242 con margen. Cinco de las seis fuentes aportan cruces. No hay solapes con los casos de ajuste por proveedor, país, QID o proximidad a 1 km. La admisión existente usa también supervisión débil sobre las ayudas hidrográficas. El filtro de independencia territorial se refiere a las nuevas regresiones.

| Proveedor | Comparables | Positivos | F1 de admisión |
|---|---:|---:|---:|
| Estonia | 144 | 47 | 0,905 |
| Islandia | 39 | 39 | 0,974 |
| Letonia | 33 | 17 | 0,944 |
| Maritime NZ | 11 | 11 | 1,000 |
| Northland | 15 | 0 | Sin positivos |
| Canterbury | 0 | 0 | Sin cruces |

Con 108 aciertos positivos, ocho falsos positivos y seis omisiones, la precisión es 0,931 y la sensibilidad 0,947. Intervalo F1 de 0,904 a 0,969 sobre 44 celdas. Al variar el radio a 25 y 150 m, se obtiene respectivamente 0,951 en 190 parejas y 0,930 en 276. De las 1.645 boyas de referencia, solo una entra en el cruce de 75 m. La mayoría de negativos son balizas y enfilaciones. La cifra global no mide por sí sola la separación frente a boyas.

Los [controles posteriores](../pipeline/role_holdout.py) conservan el resultado principal. Al exigir ambas clases por proveedor quedan 177 observaciones en Estonia y Letonia, con F1 de 0,916. Sin etiqueta de entrenamiento débil quedan 158 y F1 0,865. Maritime NZ ya aparecía como fuente de crónicas históricas. Excluir sus 11 cruces deja F1 0,933. En las 17 torres que hacen de enfilación se admitieron 14. Solo los diez registros islandeses fuera del radio de 1 km de toda estación del catálogo requieren estudiar una posible ampliación espacial entre las 204 referencias positivas. El término *viti* también puede abarcar luces menores. Quedan en revisión, sin altas automáticas. El derivado no redistribuye las filas de la reserva.

## De la reserva completa al conjunto evaluable

Se revisaron las 2.738 filas de la reserva antes de filtrar las parejas, incluidas ayudas interiores. `holdout.json` conserva también el subconjunto marítimo. En esta comprobación posterior, una referencia cuenta una vez si hay algún punto en el radio. Las coincidencias sin verificar pueden ser objetos distintos y varias referencias pueden compartir punto. La columna de parejas sí exige reciprocidad, márgenes e independencia. La cartografía final puede incluir fuentes ajenas a las listas hidrográficas.

| Clase oficial | Filas | Ayuda bruta a menos de 75 m | Parejas evaluadas | Estación del mapa a menos de 75 m | A menos de 150 m | A menos de 1 km |
|---|---:|---:|---:|---:|---:|---:|
| Faro | 204 | 117 | 114 | 167 | 173 | 194 |
| Boya | 1.645 | 18 | 1 | 0 | 2 | 48 |
| Baliza | 355 | 82 | 62 | 10 | 10 | 12 |
| Enfilación | 144 | 84 | 65 | 2 | 4 | 20 |
| Indeterminada | 390 | 13 | 0 | 0 | 0 | 20 |

La falta de boyas junto a estaciones a 75 m no prueba sensibilidad de clasificación. Solo 18 tenían siquiera una ayuda hidrográfica candidata a esa distancia. El F1 de las parejas debe interpretarse condicionado a esta selección.

Las diez referencias islandesas alejadas tienen código Admiralty único en los insumos de la clasificación. Cuatro están en revisión, cuatro se asignaron a otras ayudas y dos se admitieron como luces costeras. Tres códigos difieren en más de un kilómetro y dos en más de cinco, entre ellos L4608 (Seljanesviti frente a Selsker) y L4736 (Mjóeyrarviti). Se preservan las discordancias. El código por sí solo no permite añadir ni trasladar estaciones.
