# Patrón visible en el cuerpo de la torre

Una IA revisó visualmente las 190 imágenes de `data/processed/research_only/pattern/tasks.csv` una a una, identificadas por su posición en la lista. Se consultó la resolución nativa en casos dudosos. La lectura fue ciega a las predicciones, las etiquetas de referencia y los metadatos de lugar. Describe lo visible en cada imagen y carece de validación humana.

Se excluyeron linterna, techo, zócalo, anexos y paneles de señalización independientes. Si aparecían varias torres, se tomó la que mostraba más claramente el cuerpo. Se contaron dos tramos de distinto color superpuestos como `horizontal bands` y los sectores longitudinales reconocibles como `vertical stripes`. Se descartaron sombras, molduras aisladas y marcos de ventanas. Se reservó `plain` para cuerpos visiblemente uniformes y `unknown` para imágenes sin evidencia suficiente.

| Patrón | Imágenes |
|---|---:|
| `vertical stripes` | 35 |
| `horizontal bands` | 62 |
| `diagonal or spiral` | 6 |
| `checkerboard` | 0 |
| `diamonds` | 0 |
| `other pattern` | 1 |
| `plain` | 73 |
| `unknown` | 13 |
| **Total** | **190** |
