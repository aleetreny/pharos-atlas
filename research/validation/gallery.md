# Control de las candidatas fotográficas

Un agente de IA inspeccionó las 2.702 miniaturas preseleccionadas, incluidas las alternativas, en 19 hojas de contacto ordenadas por SHA-1. Cada celda tenía hasta 102 × 102 píxeles útiles. Se comprobaron títulos indicativos de réplicas, sellos y otros errores y se ampliaron 30 casos dudosos de sujeto hasta 198 × 198 píxeles. La inspección fue posterior a la evaluación congelada del triaje. Carece de segunda lectura humana. No sirve para medir precisión.

En [gallery.csv](gallery.csv) se guarda una razón principal por archivo. El SHA-1 es el del original en Commons. El SHA-256 se calculó sobre los bytes de la miniatura, antes de orientar la imagen según EXIF.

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
