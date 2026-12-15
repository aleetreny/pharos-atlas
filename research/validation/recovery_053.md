# Revisión de miniaturas de Commons · recovery_053

15 de diciembre de 2026. **Revisión visual independiente por un agente de IA, sin lectura humana.** De 133 miniaturas, 40 no presentan un defecto evidente y 93 se descartan. Las [decisiones](recovery_053.csv) expresan un criterio editorial sobre este lote. No acreditan la identidad de la estación, la autenticidad de la torre ni la precisión de un modelo.

## Protocolo

Se inspeccionaron los 133 archivos .img de data/raw/commons/recovery_053/ en el orden de targets.csv, por lotes conforme llegaron. Las nueve hojas de contacto mostraban el encuadre completo, con orientación EXIF, proporciones conservadas y hasta 245 × 245 píxeles por imagen. Solo se rotularon con el número de fila de datos, desde 1. Se ampliaron 73 casos dudosos a un lado mayor de 455 a 500 píxeles y se cotejaron 30 casos límite en una hoja adicional a 200 píxeles. No se consultaron fotos ajenas al lote, predicciones ni votos individuales previos.

Se aplicó el [criterio de la galería](gallery.md) con una sola decisión por archivo. Se exigió una fotografía exterior diurna en color en la que se distinguieran la torre y el remate sin ocultaciones importantes. La ampliación sirvió para aclarar el contenido. La legibilidad se juzgó a escala de miniatura.

| Decisión | Archivos | Motivo principal |
|---|---:|---|
| `no_obvious_defect` | 40 | Exterior legible sin defecto evidente |
| `reject_scale` | 36 | Torre demasiado pequeña o difícil de distinguir |
| `reject_subject` | 28 | Plano, mapa, texto, interior, objeto aislado o vista sin faro identificable |
| `reject_light` | 14 | Falta de color, noche, contraluz o luz crepuscular acusada |
| `reject_crop` | 10 | Corte u ocultación importante de la torre o el remate |
| `reject_quality` | 5 | Desenfoque, pérdida de detalle, primer plano dominante o tratamiento del color |

## Incidencias y comprobaciones

Se recibieron y abrieron las 133 miniaturas. No faltó ninguna ni hubo cambios de contenido entre la inspección y la comprobación final. La vegetación oculta gran parte de la torre en las filas 7 y 125. En la 82, la niebla permite distinguir la torre y la linterna. En la 108, la bruma difumina el remate. La 115 conserva color selectivo sobre un entorno en blanco y negro. En la 95 se ve una estructura con cubierta cerrada que no permite reconocer con claridad el sujeto buscado.

El CSV conserva los 133 SHA-1 de los originales de Commons en el orden recibido. Se calculó thumb_sha256 sobre los bytes de cada miniatura antes de aplicar EXIF. Los 133 SHA-1 y los 133 SHA-256 son únicos. Se verificaron el encabezado, el orden, las huellas y las decisiones al releer el CSV.

- SHA-256 de targets.csv · `a18cfaa057b0d76bba2f04041c76e8a6281b8e9af0af1fda5fb685c1b610662e`
- SHA-256 de recovery_053.csv · `bc613543c94fe1ba4e5fe5665d0333b9637f6c42ff56986d726190c99069324f`
