# Control de las candidatas fotográficas

En la primera ronda un agente de IA inspeccionó las 2.702 miniaturas preseleccionadas, incluidas las alternativas, en 19 hojas de contacto ordenadas por SHA-1. Cada celda tenía hasta 102 × 102 píxeles útiles. Se comprobaron títulos indicativos de réplicas, sellos y otros errores y se ampliaron 30 casos dudosos de sujeto hasta 198 × 198 píxeles. La inspección fue posterior a la evaluación congelada del triaje. Carece de segunda lectura humana. No sirve para medir precisión.

Los recuentos de esta primera ronda quedan congelados en el corte 0.5.1. En [gallery.csv](gallery.csv) se guarda una razón principal por archivo. El SHA-1 es el del original en Commons. El SHA-256 se calculó sobre los bytes de la miniatura, antes de orientar la imagen según EXIF.

| Decisión | Casos | Criterio |
|---|---:|---|
| `reject_subject` | 18 | La imagen no muestra adecuadamente el sujeto buscado, por ejemplo, sellos, réplicas, una acuarela o la boya de Lowestoft |
| `reject_crop` | 33 | Corte u ocultación del edificio o del remate |
| `reject_scale` | 29 | Sujeto pequeño o difícil de distinguir en la miniatura |
| `reject_light` | 25 | Luz escasa, contraluz o atardecer acusado |
| `reject_quality` | 4 | Deterioro aparente, objeto en primer plano o tratamiento que limita la lectura |
| `no_obvious_defect` | 2.593 | Sin defecto evidente a esta escala |

Se retiraron 108 primeras opciones y una alternativa. En una estación pasó a primera su segunda opción. Las otras 107 estaciones quedan sin foto seleccionada. Se recalcularon los rangos, las filas de la matriz y todos los vecinos. Las posiciones conservan los enlaces y la atribución de Commons. Una miniatura admitida puede seguir siendo una ayuda menor, un edificio distinto, una torre histórica sustituida o una representación no detectada.

[El selector](../../pipeline/encyclopedia.py) congela hasta tres opciones antes de aplicar los vetos. No incorpora una cuarta opción sin revisar. Si cambia el conjunto, exige actualizar la revisión. [El control de medios](../../pipeline/media_coverage.py) comprueba los bytes de cada entrada, incluidas las descartadas, y que las seleccionadas coincidan exactamente con la lista admitida.

## Segunda ronda · Estaciones fechadas sin foto

Se eligió un archivo adicional por estación con `count_default`, posición, primer encendido documentado, ninguna foto principal en el corte 0.5.1 y al menos una alternativa de categoría elegible sin procesar. Se tomó la primera en el orden de [selección](../../pipeline/triage.py), por rango y SHA-1. Quedaron 54 candidatas de seis países. Se descargaron secuencialmente, se comprobaron los metadatos y se verificó cada miniatura por SHA-256.

Las [54 decisiones](dated_alternatives.csv) quedaron fijadas en `b7583ca` antes de puntuar las fotos con los modelos. Inspección por IA con el nombre de la estación, tres hojas de 18 vistas de hasta 200 × 200 píxeles, comprobación de títulos y ampliación de Ar-Men. Se rechazaron 18 por escala, ocho por sujeto, siete por condiciones de luz o falta de color, cinco por recorte u ocultación y una por calidad. Hubo 15 aceptables según este criterio y 11 preseleccionadas por el modelo de triaje. Nueve coincidieron. El modelo omitió seis admisibles y propuso dos rechazadas. La referencia es el criterio editorial de un agente en una muestra dirigida. No equivale a validación humana ni a un nuevo ensayo poblacional.

El inventario combinado consta de **2.713** preseleccionadas, incluidas 2.664 primeras opciones. El control retiró 110 primeras opciones y una alternativa. Se aceptaron dos segundas opciones, incluida la de Boston Light. Las 2.547 principales anteriores conservan la misma estación y la misma imagen. Las nueve incorporaciones son Old Cape Henry, Cape Wickham, Boston Light, Fidra, Cape Foulwind, Sandy Hook, Tasman Island, Big Bay Point y el antiguo faro de Île Vierge. En 105 estaciones anteriores entra una nueva foto en la lista de diez vecinos. El orden de la matriz no debe reutilizarse entre versiones.

## Tercera ronda · Estaciones sin foto con fecha o señal documentada

En el corte 0.5.2 se seleccionaron representantes georreferenciados sin conflicto de códigos ni imagen principal que contaban con fecha de primer servicio, fecha de torre o una señal reproducible de la lista con área en los tres escenarios, sin periodo ni duración supuestos. Entre las fotos restantes de P373 se tomó la primera por rango y SHA-1 por estación. El [inventario](recovery_053_targets.csv) fija las 133 seleccionadas. Los tres criterios se solapan, con 39, 55 y 52 estaciones respectivamente. Se descargaron las 133 secuencialmente.

La [lectura por agente](recovery_053.md) se hizo sin consultar las inferencias. De las 16 preseleccionadas por modelo, se admitieron 14 y se rechazaron dos por recorte o luz. El modelo omitió otras 26 que el lector consideró libres de defectos evidentes. Ambos descartaron 91. Este ensayo dirigido a recuperar cobertura tiene sesgo de selección. No modifica los controles ciegos de atributos ni la calibración.

## Cuarta ronda · Alternativas por país

De 1.218 estaciones todavía sin imagen con alguna alternativa elegible de P373 se tomó un archivo por estación, ordenado por rango y SHA-1. Se incluyeron los 103 casos con fecha de primer servicio, fecha de torre o un ejemplo en la lista sin tiempos supuestos. Se completaron 256 plazas con otros 153 ejemplos reproducibles. Dentro de cada estrato se alternan países, preservando el orden del rango y del SHA-1. El [inventario](recovery_054_targets.csv) incluye 67 países. Namibia conserva el código `NA`.

La [revisión ciega por IA](recovery_054.md) encontró 47 fotos sin defectos evidentes. El modelo preseleccionó 27 y la intersección dio 14. El control rechazó 13 de las propuestas y el triaje omitió 33 aceptables para el lector. Ambos descartaron 196. Se añaden 14 principales sin sustituir ninguna de las 2.570 anteriores. Una tiene fecha de primer encendido, cinco tienen fecha de torre y nueve tienen programa y tres escenarios. Ninguna satisface el criterio de lista sin tiempos supuestos. Estos recuentos se solapan. La selección dirigida y la revisión por agente impiden interpretar la proporción como una estimación de calidad humana para todo Commons.

## Cierre 0.5.6

La [lectura independiente por IA de 614 imágenes](recovery_056.md) quedó registrada en `df7d806` antes de aplicar los vetos. El modelo propuso 83. Se conservaron las 43 coincidencias con la revisión, se vetaron 40 propuestas y quedaron 61 imágenes señaladas solo por el lector. Ambos rechazaron 470. Se conservaron las 2.584 principales anteriores. El corte tiene 2.673 candidatas y 2.627 principales. Se mantienen separadas 314 referencias P18 opcionales sin revisión.

Para los 43 nuevos registros se ejecutó la extracción de detalle y se calcularon 35 máscaras. La inspección por IA de las 25 preseleccionadas incluyó 21 ampliaciones, entre ellas todas las admitidas. Se conservaron 11 completas, con 13 parciales y una equivocada en el [registro de seguimiento](outline_followup.csv). La lectura de máscaras es control interno. No se reivindica verificación humana ni identidad certificada.
