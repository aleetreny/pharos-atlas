# Oleada 3 · Estructuras, fotografías y óptica histórica

**Dictamen abierto.** La inferencia se ha ejecutado y contrastado. La muestra de validación la leyeron agentes de IA. No hay etiquetas humanas independientes. La identificación de materiales, forma fina y escuela arquitectónica no alcanza una fiabilidad que permita generalizarla al catálogo.

## Ensayo emparejado y control de generalización

Se procesaron las 91.313 filas no vacías de NGA y USCG, incluidas ayudas menores. Qwen2.5-7B leyó las 21.080 cadenas distintas. Se registran los atributos restringidos a vocabulario, la lectura léxica, el acuerdo por atributo y la altura cuando se reconoce la unidad. Hay 62.500 coincidencias de los tres atributos, incluidas 39.239 filas en las que ambos métodos se abstienen en los tres. Quedan 23.261 coincidencias de conjunto con al menos un valor conocido. La base por atributo distingue abstenciones y corroboraciones concretas. El sistema da prioridad a la evidencia explícita. La salida final equivale al parser léxico, de modo que el contraste no demuestra una ganancia por añadir el LLM.

En los 500 pares hay una lectura del texto y otra [ciega de la imagen](../validation/photo_review.md). Se evalúa cada atributo contra su propia lectura y también la foto contra el texto emparejado. Cualquier predicción concreta cuenta como llamada aunque la referencia sea indeterminada. Se exige acierto exacto de clase. El siguiente cuadro muestra precisión, exhaustividad y F1 en ese orden. La muestra adicional de 200 descripciones no comparte claves con el ajuste.

| Prueba | Base | Patrón | Forma |
|---|---|---|---|
| LLM sobre texto, 500 de desarrollo | 0,908 / 0,889 / 0,898 | 0,848 / 0,848 / 0,848 | 0,835 / 0,913 / 0,872 |
| VLM frente al mismo texto, 500 | 0,620 / 0,608 / 0,614 | 0,621 / 0,576 / 0,598 | 0,223 / 0,365 / 0,277 |
| VLM frente a lectura de foto, 500 | 0,686 / 0,689 / 0,687 | 0,586 / 0,687 / 0,633 | 0,423 / 0,462 / 0,441 |
| LLM sobre texto, reserva de 200 | 0,773 / 0,724 / 0,748 | 0,804 / 0,771 / 0,787 | 0,816 / 0,810 / 0,813 |
| Política con control léxico, reserva de 200 | 0,944 / 0,929 / 0,937 | 0,917 / 0,917 / 0,917 | 0,977 / 0,949 / 0,963 |

No todas las fotografías representan la misma torre o el momento del boletín. Una discrepancia puede ser pintura cambiada, una rehabilitación o información ausente en un canal. En las 29 imágenes juzgadas monocromas se coló una sepia en la evaluación inicial. El filtro revisado veta 104 imágenes de las 500 y evita los 29 casos. En producción se excluye la estimación de color por imagen. Los colores de la señal, la torre y el patrón diurno son variables distintas.

## Incertidumbre y composición geográfica

[Contraste emparejado](../../pipeline/visual_regions.py) en `hybrid/regional_comparison.csv`. Se reconstituyeron 500 identidades de estación, 500 QID y 472 descripciones distintas. Cada comparación conserva la misma muestra y referencia para ambos predictores. Las 4.000 réplicas remuestrean con reemplazo los grupos completos y usan idénticos pesos para los dos modelos y los tres atributos. Se comunica el intervalo percentil del 95 % de la diferencia de F1 solo si hay al menos diez grupos y 95 % de réplicas con ambos cocientes definidos. Las diferencias se calcularon antes de la inspección editorial.

| Comparación | Base | Patrón | Forma |
|---|---:|---:|---:|
| LLM menos VLM, ambos contra la descripción, 500 pares | +0,285 [0,231 a 0,339] | +0,250 [0,193 a 0,327] | +0,596 [0,513 a 0,666] |
| Control léxico menos LLM, reserva de 200 textos | +0,189 [0,118 a 0,262] | +0,130 [0,018 a 0,252] | +0,150 [0,088 a 0,216] |

En la primera comparación hay 65 países identificados y un grupo sin país. Europa aporta 275 observaciones, Norteamérica 110 y Asia 53. En estas tres regiones los intervalos quedan por encima de cero, aunque el de patrón alcanza 1 en dos regiones por falta de casos informativos. En las demás no hay suficientes países para dar intervalos. El texto de referencia favorece al modelo que ve esa descripción. Las regiones con mayor representación y las convenciones de los boletines influyen en el resultado. El remuestreo tampoco corrige errores de los evaluadores, selección de la muestra ni dependencia por descripciones repetidas entre países.

En la segunda comparación se remuestrean las 200 descripciones únicas por clave, con resultados separados para las 114 de NGA y las 86 de USCG. Para patrón en USCG solo hay 16 positivos. El control léxico acierta 12 de sus 13 llamadas y da F1 0,828. La diferencia con el LLM es +0,094 [−0,186 a 0,379]. El umbral de 0,90 del piloto se supera en el agregado de reserva, sin garantía por proveedor.

## Triaje y atributos finos

El clasificador de exterior combina las puntuaciones de SigLIP 2 con vectores DINOv2-Large. Se ajustó una regresión logística con 600 etiquetas, incluidas las 500 anteriores. La selección sobre ese conjunto emplea predicciones fuera del grupo en cinco particiones. Las etiquetas previas, la muestra adicional y la correspondencia con estaciones se conservan en `research/validation/`. Se comprueba disyunción de imágenes y de las claves de estación conocidas. Un error de vinculación de estación o una copia de la foto con otro hash puede eludir el control.

Resultado sobre [300 imágenes adicionales](../validation/fine_review.md) reservadas para la prueba. Nunca se usaron para ajustar el modelo. Hay 197 exteriores, 184 de ellos a color. Hay 25 monocromas, todas vetadas por el filtro, y 24 falsos vetos entre los exteriores en color.

| Modelo o atributo | Precisión | Exhaustividad | F1 |
|---|---:|---:|---:|
| SigLIP 2 calibrado, corte 0,75 | 0,838 | 0,629 | 0,719 |
| Con DINOv2, corte 0,80 | 0,902 | 0,792 | 0,843 |
| Con DINOv2, veto cromático y clase admisible, antes de revisión | 0,903 | 0,712 | 0,796 |
| Material | 0,132 | 0,881 | 0,230 |
| Entorno | 0,358 | 0,622 | 0,454 |
| Estado aparente | 0,726 | 0,887 | 0,798 |
| Forma fina | 0,167 | 0,421 | 0,239 |

Para las fotos ligadas solo por categoría se eleva a 0,90 el umbral de uso. Su rendimiento puede diferir del cuadro. Se excluyen fotos rechazadas o monocromas en las revisiones de desarrollo y prueba. Las puntuaciones publicadas arriba preceden a esa exclusión. El VLM hizo 280 llamadas de material con 37 aciertos frente a 42 observables. El paquete principal solo ofrece concordancias concretas entre una lectura independiente y el VLM. Las predicciones restantes permanecen en investigación. Una calificación de estado visual no constituye una inspección de seguridad.

## Evidencia documental y escala

La [revisión de materiales](../fabric.md) admite 1.131 evidencias en 962 estaciones tras apartar cuatro registros de USCG Historian por créditos pendientes. Hay 792 evidencias de material en 786 estaciones, 334 de sistema constructivo en 333 y cinco estilos explícitos en cinco estaciones. Hay 771 estaciones con respaldo exclusivo de NGA histórica. La discrepancia de Umpqua River queda aislada. Las declaraciones CC0 de Wikidata son otro conjunto de candidatos con su propiedad y objeto originales. No se heredan atributos entre edificios vecinos ni se infiere el año de conversión a partir del orden de una lente.

El [laboratorio](../../pipeline/physical.py) incluye nueve tamaños según [USLHS](https://uslhs.org/node/1427). La potencia luminosa depende de la fuente, transmisión, divergencia y duración del destello. No se asigna una candela fija por orden. La tabla de fabricantes queda aislada para revisar derechos. Los datos de torre separan la cota de la lámpara de la dimensión física del edificio.

Dos controles independientes de escala son [Cape Hatteras](https://www.nps.gov/caha/learn/historyculture/constructionandmaintenancefaqs.htm) hasta el remate, 58.887,36 mm, y [Bodie Island, pp. 6–9](https://npgallery.nps.gov/NRHP/GetAsset/NRHP/03000607_text#page=6) hasta el ventilador, 50.109,12 mm. Los decimales proceden de la conversión de unidades. La anchura aparente de una fotografía incluye perspectiva y elementos de la base. La comparación 1:1 solo escala el eje vertical. No se dispone de alzados ortográficos medidos de todo el inventario.

## Cobertura de Commons y similitud

Se verificaron todas las solicitudes P18 y las 4.094 categorías P373 distintas, archivos directos y continuaciones incluidas. De 4.140 QID con declaración P373, 4.095 aportan archivos. Hay 5.746 títulos P18 y 78.268 P373, con 79.698 archivos únicos en la unión y 1.587 asociados a varios QID. Son instantáneas de las consultas, sin recorrido de subcategorías. Véase [el comprobador de cobertura](../../pipeline/media_coverage.py).

El filtro de medio, autor, licencia, restricciones, atribución y unicidad, más los filtros de título y resolución para categorías, deja 61.876 archivos. Se ejecutaron ambos codificadores sobre 7.848 miniaturas. Al completar los metadatos se apartaron 163 por ambigüedad de QID y otras 25 por criterios de admisión. Quedan las 5.237 P18 elegibles y 2.423 P373. Se ha analizado al menos la primera candidata por cada uno de los 5.227 QID elegibles. Las 54.216 restantes de categoría no tienen inferencia. Se aplicó una pausa tras un 429 y se limitó la descarga secuencial con caché. Véanse las [reglas de Wikimedia](https://wikitech.wikimedia.org/wiki/Robot_policy) y la [política de uso](https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_API_Usage_Guidelines). No se ha verificado que cada imagen de categoría corresponda a la torre atribuida.

En 0.5.5, antes de la inspección editorial había 2.756 candidatas, 2.698 de ellas principales. El [control de miniaturas](../validation/gallery.md) rechazó 126. Dos segundas opciones pasaron a primera. En la [prueba adicional](../validation/dated_alternatives.csv) se revisaron 54 alternativas antes de predecir. De las once preseleccionadas, nueve se admitieron. En el [tercer lote](../validation/recovery_053.md) se contrastaron 133 alternativas de estaciones fechadas o con señal documentada. De 40 sin defecto evidente en la lectura independiente por IA y 16 preseleccionadas por modelo, coincidieron 14. Se suman Alcatraz y Table Cape a las estaciones con foto y primer encendido. En el [cuarto lote](../validation/recovery_054.md) se revisaron 256 alternativas de 67 países. Se admitieron 14 adicionales, entre ellas Au Sable Light. En [056](../validation/recovery_056.md) se añadieron 43 fotos principales preservando las 2.584 anteriores. En total, de 2.839 candidatas antes de los vetos, se descartaron 166. Quedan 2.673 en listas de hasta tres por estación. De las 2.627 principales, 2.349 proceden de P18 y 278 solo de P373. Las 373 marcadas como `reviewed` pertenecen a los conjuntos de lectura detallada por agentes. Se contrastaron metadatos y créditos entre asociaciones. La entrega no incluye binarios fotográficos. Los campos de texto se conservan con el HTML eliminado. La autoría y la licencia deben reconfirmarse en la ficha de Commons al reutilizar una foto o su silueta.

Qwen2.5-VL procesó las 2.627 fotos principales finales. De 126 que además tienen un control de atributos finos, 119 conservan algún acuerdo verificable. Se admiten 17 valores de material, 46 de entorno, 109 de estado aparente y 21 de forma. Los atributos se solapan. Esta selección incorpora la lectura del evaluador y carece de validación independiente posterior. El paquete conserva por separado el resultado sin adjudicar.

Los 26.270 vínculos por coseno se contrastan por rango contra la matriz completa en doble precisión, con tolerancia absoluta de 0,000002. Entre los diez vecinos, la coincidencia media del atributo observado en una descripción hidrográfica unívoca se compara con la esperanza de seleccionar una estación del país del vecino, excluyendo el propio origen. Cada origen aporta el mismo peso entre quienes tienen algún par comparable.

| Atributo | Orígenes | Pares | Vecinos DINOv2 | Control por país |
|---|---:|---:|---:|---:|
| Forma | 1.022 | 4.770 | 49,42 % | 33,33 % |
| Patrón | 372 | 1.678 | 83,51 % | 77,26 % |
| Base | 1.489 | 9.939 | 70,90 % | 63,74 % |

La similitud de un encuadre completo capta también paisaje y estilo fotográfico. Esta comparación describe asociaciones en el subconjunto observable. No demuestra parentesco arquitectónico ni proporciona negativos independientes.

## Segmentación y lectura de los contornos

Grounding DINO Tiny y SAM ViT-B produjeron las máscaras candidatas. En [512 controles ciegos](../validation/outline_review.md) previos a la última depuración, 198 máscaras eran completas, 249 parciales, 64 equivocadas y una dudosa. El filtro automático seleccionó 176 completas y 141 inadecuadas. Omitió 22 completas. Precisión 0,555, exhaustividad 0,889 y F1 0,683. La segmentación automática por sí sola no basta.

Los lotes adicionales [par](../validation/outline_east.md) e [impar](../validation/outline_west.md) reúnen 312 completas de 874 candidatas filtradas. En el [seguimiento](../validation/outline_followup.csv) se revisaron por IA otras 151 comparaciones entre foto, recorte y máscara superpuesta. Hay 45 completas, 97 parciales y nueve erróneas. En el lote de 0.5.2 con siete fotos con referencia de altura pasaron el filtro cinco máscaras. Se conservan las de Cape Wickham y Fidra tras inspeccionar la foto, la máscara y la superposición a resolución de miniatura. Se retienen solo como fotos Cape Foulwind, Sandy Hook y Tasman Island por ocultación parcial de la base o el fuste. En la primera ampliación de 0.5.3 se calcularon 13 máscaras adicionales. De las siete preseleccionadas, solo Alcatraz y Cove Point conservan el perfil completo tras contrastar cada foto con la máscara y su contorno. En Yaquina Head queda oculta la base, en Borden Flats y Ballynacourty se incluye un mástil, en Tibbetts Point un anexo y en Peck Ledge la plataforma y el cajón. En el lote 054 se calcularon otras doce máscaras. Las ocho preseleccionadas quedaron fuera, seis por recorte u ocultación y dos por incluir un cartel en Langeness o un anexo en Batumi. En 056 se incorporaron once contornos de 25 inspeccionados. El seguimiento incluye el piloto de desarrollo. Ninguna de estas ampliaciones estima el rendimiento fuera de muestra.

Con la selección final hay 2.002 entradas de segmentación, contando los controles de escala. Las 1.304 que pasan los filtros y tienen una altura de referencia se han revisado. Se conservan **518 siluetas**. Se verifica la correspondencia con la foto principal, la escala vertical normalizada y los datos de atribución de la obra derivada. En Cape Hatteras y Bodie Island la anchura proyectada supera en 56,79 % y 40,45 % la referencia respectivamente. El contrato excluye expresamente medir anchuras físicas con estos perfiles.

## Segunda reserva de 500 estaciones

**El patrón sigue por debajo del criterio de 0,90.** El [protocolo de la segunda reserva](../validation/blind_protocol.md) se fijó en `ad154a6`. Hay 500 estaciones de 62 códigos de país con 347 registros NGA y 153 USCG. Se excluyeron los grupos de ajuste y evaluación de atributos, las plantillas de texto ya revisadas y las fotografías con píxeles idénticos tras orientación. La distancia mediana entre las posiciones de lista y de catálogo es 17,10 m. En la revisión de solapamientos se identificaron 898 grupos de estación previos y 881 con posición. Una de las 900 imágenes anteriores carecía de grupo identificable. La separación mínima respecto a los grupos con posición es 138,46 m.

Las tres lecturas, de [texto](../validation/blind_text.md), [foto](../validation/blind_photo.md) y [presencia de color](../validation/blind_tint.md), se hicieron por agentes de IA en órdenes distintos y con claves separadas. Los agentes de texto e imagen utilizaron el mismo modelo de revisión. El de imagen tuvo acceso durante la consulta del vocabulario al inicio de las instrucciones del modelo. No vio predicciones ni otras etiquetas. Se ampliaron 304 fotos. El material de validación humana está [disponible sin respuestas](../../pipeline/README.md#segunda-reserva-emparejada-de-texto-e-imagen). Ningún dato nuevo de esta evaluación se usó para entrenar, elegir portadas o completar atributos.

| Predictor y referencia | Color P/R/F1 | Motivo P/R/F1 | Forma P/R/F1 |
|---|---|---|---|
| LLM frente a texto | 0,882 / 0,807 / 0,843 | 0,802 / 0,739 / 0,769 | 0,840 / 0,870 / 0,855 |
| Política congelada frente a texto | 0,981 / 0,950 / 0,965 | 0,793 / 0,754 / 0,773 | 0,953 / 0,881 / 0,916 |
| VLM frente a texto | 0,540 / 0,503 / 0,521 | 0,523 / 0,472 / 0,496 | 0,237 / 0,319 / 0,272 |
| VLM frente a foto | 0,665 / 0,694 / 0,679 | 0,656 / 0,656 / 0,656 | 0,310 / 0,331 / 0,320 |

La [comparación emparejada](BLIND_CONTRASTS.csv) de F1 del LLM menos el VLM, usando el texto como referencia, arroja intervalos percentiles de 0,262–0,389 en color, 0,170–0,358 en motivo y 0,475–0,644 en forma. Las 4.000 réplicas por país conservan cada pareja. El aumento de F1 de la regla léxica sobre el LLM en motivo es 0,003, intervalo −0,016 a 0,026. Solo hay dos códigos de país en USCG y se omiten sus intervalos. De las 18 referencias con patrón en USCG, la regla acierta ocho de sus 13 respuestas, F1 0,516. En NGA acierta 99 de 122 con 124 referencias y F1 0,805. La sensibilidad exploratoria excluyendo las 15 estaciones a menos de un kilómetro de otra ya examinada da F1 de 0,968, 0,768 y 0,915 respectivamente para la política congelada. El resultado del patrón se analiza por convención más abajo.

El filtro de color independiente permitió 434 casos y el de píxeles 378. Se pidió color al VLM en las 368 coincidencias y este emitió 352 valores específicos. Ninguna de las 54 imágenes marcadas como monocromas por el lector de atributos entró en esa consulta. Las abstenciones se contabilizan sobre el total. El triaje previo a la selección editorial conserva 241 candidatas y acierta 226 de las 367 referencias exteriores, precisión 0,938, exhaustividad 0,616 y F1 0,743.

| Atributo visual | Observables | Propuestas | Aciertos | Precisión | Exhaustividad | F1 | F1 con margen 2 | F1 con margen 4 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Material | 135 | 474 | 90 | 0,190 | 0,667 | 0,296 | 0,418 | 0,188 |
| Entorno | 319 | 462 | 213 | 0,461 | 0,668 | 0,545 | 0,468 | 0,192 |
| Estado aparente | 408 | 451 | 360 | 0,798 | 0,882 | 0,838 | 0,661 | 0,015 |
| Sistema constructivo | 232 | 462 | 68 | 0,147 | 0,293 | 0,196 | 0,194 | 0,102 |

El margen es la diferencia entre las dos puntuaciones más altas de las opciones admitidas. De 474 propuestas de material, 341 corresponden a casos en que el lector no pudo reconocerlo. El corte de 2 conserva 90, con 47 aciertos. El de 4 acierta las 14 que conserva y deja sin identificar 121 materiales observables. De 408 estados reconocibles, 379 fueron codificados como exterior intacto. El F1 agregado no acredita sensibilidad a daños. Ver [métricas y huellas](BLIND_EVALUATION.json) y [evaluador reproducible](../../pipeline/blind_score.py). Se mantiene el veto a la promoción automática de estos atributos.

## Convenciones de las listas y aspecto observable

El desacuerdo más frecuente en las nuevas 500 descripciones fue el término inglés *stripe*. En 25 casos la [lectura de texto](../validation/blind_text.md) supuso que indicaba verticalidad y el predictor congelado reconoció un motivo de orientación desconocida. La interpretación de la persona o agente que lee el texto importa. La [columna 7 de NGA](https://msi.nga.mil/api/publications/download?key=16694312%2FSFH00000%2FUpdatedPub113bk.pdf&type=download#page=12) reserva *bands* para bandas horizontales y *stripes* para franjas verticales salvo que indique diagonales. El [diccionario de IALA](https://www.iala.int/wiki/dictionary/index.php/Stripes) admite además otras orientaciones. La regla de NGA se aplica como interpretación del vocabulario de esa serie.

Tres discrepancias del grupo proceden de USCG. [West Quoddy Head](https://npgallery.nps.gov/GetAsset/52cde6ba-9775-4040-81c0-3bfd18acd2a8/#page=2) y [Montauk Point](https://montauklibrary.org/throwback-thursday-the-lighthouse/) muestran bandas horizontales. En [Borden Flats](https://www.newenglandlighthouses.net/borden-flats-light-history.html) se documenta un cambio de pintura en 2011. En cambio, [Los Angeles Harbor](https://www.history.uscg.mil/Browse-by-Topic/Assets/Land/Lighthouses-Light-Stations/Article/1956405/los-angeles-harbor-light/) tiene rayas verticales. USCG no recibe la regla de NGA. Tampoco se convierte una imagen en evidencia de un aspecto permanente.

La [revisión](../../pipeline/daymarks.py) se desarrolló después de ver las discordancias. Para las 91.313 entradas se conservan los valores originales. En `daymarks`, la separación del panel cambia el motivo de representación de 582 filas. En las 10.816 descripciones disponibles dentro de las 11.088 luces seleccionadas cambia 64, de las cuales 60 quedan sin patrón por ambigüedad de soporte y cuatro se resuelven leyendo el cuerpo antes del panel. El valor documental aplica la convención de NGA en 475 entradas, 186 en la selección. Cuando solo consta esa convención, la presentación no asigna orientación vertical. La nueva tabla no altera el índice de similitud ni los resultados congelados.

| Muestra | F1 anterior de patrón | F1 con la convención documental | F1 con la política de presentación |
|---|---:|---:|---:|
| Desarrollo, 500 | 0,980 | 0,899 | 0,980 |
| Reserva previa, 200 | 0,917 | 0,839 | 0,946 |
| Nueva lectura, 500 | 0,773 | 0,935 | 0,775 |

La mejora de 0,773 a 0,935 en la última lectura depende del criterio del lector y de un cambio posterior a observar los resultados. No constituye una validación nueva del umbral de 0,90. En las 500 y 200 referencias anteriores se solía mantener la categoría sin orientación ante el mismo sustantivo.

### Evidencia independiente de orientación

- El [control de 190 imágenes](../validation/pattern_photo.md) incluye 95 con *stripe* o *stripes* en el texto, 55 con *band* o *bands* y 40 controles, correspondientes a 188 QID. Se solapan 46 fotos con la nueva reserva. Un agente de IA clasificó las imágenes sin las descripciones ni predicciones. En las 67 sujetas a la regla NGA se reconocieron 27 motivos verticales, nueve horizontales, uno diagonal, 26 cuerpos lisos y cuatro casos inciertos. Entre las 45 ajenas a la nueva reserva hay 18 verticales. Influyen la fecha de la toma, la cara visible de la torre y la posibilidad de que una fotografía represente otro edificio.
- El enlace con el [catálogo canadiense](../national.md) reúne siete casos con convención NGA y contraparte confirmada. Se excluye `nga:20119` por conflicto de código. En cinco de los seis restantes aparece la verticalidad explícita en la descripción canadiense. El sexto indica colores sin orientación. Estos inventarios pueden compartir fuentes. Las etiquetas canadienses no se incorporaron a la tabla de patrones.
- El contraste deja un [resultado reproducible](../validation/pattern_check.json) mediante [pattern_probe.py](../../pipeline/pattern_probe.py). Las referencias de las fichas y los votos se conservan por separado. Las fotografías no se redistribuyen.

## Última revisión de categoría

El [protocolo](../validation/recovery_protocol.md) delimita la prueba a 614 estaciones prioritarias sin principal en 0.5.5. Al retirar las 104 estaciones de desarrollo quedan 510 de 58 países. Ninguna miniatura repetía los bytes de ajuste. Frente a la lectura ciega por IA, antes de la curación se obtuvieron 36 verdaderos positivos, 33 falsos positivos, 50 falsos negativos y 391 verdaderos negativos. Precisión 0,522, exhaustividad 0,419 y F1 0,465. No extrapolar al conjunto de Commons. La selección editorial exige además el visto bueno del lector. Las 314 alternativas opcionales sin revisión se consultan por separado en el [contrato](../../docs/FRONTEND_DATA_CONTRACT.md).
