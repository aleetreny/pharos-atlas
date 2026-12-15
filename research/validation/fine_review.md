# Revisión visual ciega de 300 miniaturas

**Un agente de IA realizó la lectura. No hubo validación humana.** Inspeccioné 15 hojas de contacto de 20 imágenes numeradas y después reabrí las 300 miniaturas por separado. Solo usé las claves `sha1` de `fine_sample.csv` para localizar los archivos y conservar el orden. Asigné las etiquetas por inspección visual, sin consultar predicciones, revisiones anteriores, metadatos ni fuentes externas y sin reglas automáticas de clasificación.

Marqué como candidata la vista exterior diurna con la torre completa o casi completa y claramente distinguible, incluidas las fotos históricas nítidas. Descarté las vistas lejanas, obstruidas, nocturnas o crepusculares y las que no mostraban una torre reconocible. Marqué la monocromía visible, incluido el sepia, por separado. De las 197 candidatas, 13 son monocromas.

Valoré cada atributo por separado, incluso en las descartadas. En caso de duda usé `unknown`. La pintura, la distancia y la resolución limitan especialmente la lectura del material, indeterminado en 166 de las 197 candidatas. No deduje el material oculto bajo la pintura. La forma describe la configuración visible. El estado se limita a la superficie y las partes visibles, incluidos desconchados o corrosión manifiesta. No evalué estabilidad estructural.

## Recuentos sobre las 300 imágenes

| Campo | Recuento por categoría |
|---|---|
| `exterior_candidate` | `0` 103 · `1` 197 |
| `visibly_monochrome` | `0` 275 · `1` 25 |
| `material` | `unknown` 258 · `stone` 19 · `brick` 3 · `concrete` 2 · `metal` 18 · `wood` 0 |
| `site` | `unknown` 144 · `rock or reef` 55 · `cliff` 13 · `sandy beach` 4 · `pier or jetty` 27 · `grassland` 49 · `urban port` 8 |
| `condition` | `unknown` 79 · `intact exterior` 194 · `visible damage` 25 · `ruin` 2 |
| `form` | `unknown` 193 · `masonry tower` 33 · `prefabricated metal` 19 · `screw pile` 2 · `caisson` 3 · `integrated dwelling` 50 |

Verifiqué las siete columnas de `fine_review.csv`, las 300 claves únicas en el mismo orden que la muestra y todos los valores frente a las categorías permitidas. Cada campo suma 300 observaciones.
