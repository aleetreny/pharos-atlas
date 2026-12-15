# PharosGlobal · Auditoría final del corte local 0.4.0

15 de diciembre de 2026 · Backend, datos y modelos · [Especificación](../../docs/GOAL_SPEC.md)

**No se alcanza el 100 % solicitado.** El paquete está disponible para pruebas locales y permanece con `release_ready=false`. Se ha comprobado su integridad técnica. No se acredita el liderazgo mundial por tamaño, la cobertura científica completa, la idoneidad para navegación ni la posibilidad de publicar todo el conjunto bajo una licencia común.

## Qué contiene la entrega

El [contrato](../../docs/FRONTEND_DATA_CONTRACT.md) enumera formatos, tamaños, consultas, claves y atribuciones. La raíz local `data/processed/release/` ocupa 4.816.305.820 bytes incluida la verificación. El [comprobante de ejecución](DELIVERY_CHECKS.json) fija los SHA-256 del manifiesto, contrato, presupuesto, consultas, contraste CUDA y [lectura vectorial](VECTOR_CHECKS.json). Los [pasos de verificación](../../pipeline/README.md) funcionan sin nuevo gasto.

| Oleada | Resultados comprobados | Decisión y condición pendiente |
|---|---|---|
| [0 · Fuentes y pilotos](AUDIT_WAVE_0.md) | Inventario de fuentes, revisión dirigida y cuatro pruebas con decisiones documentadas | Acceso incompleto. NGA devolvió 503 para la API y los PDF. USCG se cubre con GeoJSON. La [WLOL de ARLHS](https://wlol.arlhs.com/) requiere permiso escrito. Hay catálogos sin acceso masivo o con licencia restringida. |
| [1 · Catálogo](AUDIT_WAVE_1.md) | 15.457 objetos, 15.329 estaciones antes de conciliar códigos, **15.106 unidades de recuento provisionales** y 14.789 con posición. 180 códigos de país, 250 sin país. 35.399 observaciones nacionales integradas como evidencia. | No se alcanzan las 20.000–25.000 previstas. Persisten 223 pares con códigos compartidos y 22 conflictos de identidad. Suecia representa el 16,98 %. F1 de admisión 0,986 en el contraste nacional, 0,913 en OSM y 0,705 en la transferencia amplia. El umbral mundial de 0,92 sigue sin acreditarse. |
| [1 · Señales y cronología](AUDIT_WAVE_1.md#señales) | 68.214/68.308 características ópticas reconocidas y 67.224 reproducibles (98,41 %). Hay 539 patrones acústicos publicados. Se preservan las secundarias y RACON por separado. | Se alcanza el criterio de cobertura del compilador. Hay 41.010 programas con periodo o anchura ilustrativos. No usar RACON como audio. Solo 29 fechas de primer encendido, 199 de torre y tres reconversiones Fresnel en las estaciones. Las hipótesis tienen tablas propias. |
| [2 · Óptica](AUDIT_WAVE_2.md) | GLO-30, curvatura, refracción, sectores, Allard y contraste Blondel–Rey. 8.433 mallas principales con 41.396 geometrías. **8.394 estaciones** con superficie principal visible. Suplementos hidrográficos, sombras, climatología y oleaje. | Validación numérica superada. Faltan cotas compatibles, direcciones, vigencias y emisores para cobertura mundial. En 5.370 mallas se supone emisión a 360°. Las 2.893 mallas potenciales y 3.634 de relieve condicionado no demuestran luz real. |
| [3 · Texto y visión](AUDIT_WAVE_3.md) | Qwen leyó las 91.313 filas no vacías a través de 21.080 cadenas únicas. 500 pares y reservas de 200 textos y 300 imágenes. SigLIP 2 y DINOv2 sobre 6.791 miniaturas. 2.547 principales con Qwen2.5-VL, 25.470 vecinos, 503 contornos y nueve órdenes de lente. | Control por IA sin validación humana. F1 de material 0,230. Solo 119 fotos con algún acuerdo en rasgos finos. Los perfiles se escalan verticalmente. Permanecen 55.273 archivos elegibles de categoría sin inferencia, tras limitar las descargas por HTTP 429. No se acredita identidad de todas las fotos ni equivalencia arquitectónica. |
| [4 · Archivo](AUDIT_WAVE_4.md) | 47 volúmenes, 13.086 páginas indexadas. El VLM leyó 808 páginas distintas incluyendo suplementos. En 30 tablas mensuales el lector combinado acertó 257/270 subtotales contra consenso. | El 95,19 % es específico de esa familia. La primera prueba congelada obtuvo 94,44 %. No se acredita un 95 % generalizado ni cobertura conjunta del 75 % de las covariables del siniestro. |
| [4 · Causalidad](AUDIT_WAVE_4.md#replicación-y-falsación-causal) | Se reproduce el aumento previo del 36,70 % en menciones. Hay controles de anticipación, ventana excluida, Conley, placebos y simulaciones separadas. 6.890 pérdidas canónicas abiertas con año y posición de 1800 a 1913 y 39.437 pares a 15 millas o menos. | **Cero bloques históricos verificados** en triple diferencia, sombra y reconversión. Faltan denominadores de tráfico, controles observados, hora y visibilidad del incidente, precisión espacial y configuración óptica de época. `causal_status.json` mantiene las tres estimaciones nulas. No equivale a efecto cero. |
| [4 · Costa](AUDIT_WAVE_4.md#validación-costera-y-satelital) | 15.010 posiciones examinadas, 6.264 series válidas, 4.832 índices de exposición y 27 señales de acercamiento de la línea de agua. | Calibración insuficiente. La comparación temporal con USGS a 250 m dio AUC 0,278 y 10/32 signos concordantes no nulos. Se permite priorizar revisiones. No pronosticar retroceso del acantilado o daños. |
| [5 · Entrega](AUDIT_WAVE_5.md) | 2.439 archivos de contenido. DuckDB indexada, búsqueda JSON, GeoParquet, FlatGeobuf, PMTiles, vectores normalizados, atributos, evidencia y análisis. 11 consultas verificadas en DuckDB-WASM. | Uso local verificado. La publicación queda condicionada a los dictámenes anteriores y a la revisión de derechos. No se ha desplegado ni probado una interfaz. |

## Cobertura que coincide en una ficha

De las 14.789 estaciones de mapa, 8.197 tienen programa y área visible en las tres condiciones en la misma luz principal. Hay 1.188 con foto además y solo cuatro con primer encendido documentado en el núcleo. Si se exige evidencia de lista y se excluyen tiempos supuestos, hay 100 con foto y una con primer encendido. No se hereda una fecha por coincidencia espacial. El [detalle del cruce](AUDIT_WAVE_5.md#intersecciones-sin-transferir-evidencia-entre-luces) separa la estación de la señal concreta.

## Gasto y controles

El [registro legible](../../pipeline/MODAL_BUDGET_LEDGER.md) y su [versión estructurada](../../pipeline/MODAL_BUDGET_LEDGER.json) recogen 68 trabajos bajo `alejandrotreny100`. Se conciliaron 66 ejecuciones correctas y dos intentos fallidos, `cuda-01` y `monthly-01`, incluidos en los importes. Los 22 trabajos marcados como piloto reservaron individualmente menos de un dólar. La suma de los importes brutos por aplicación es **11,02259172 USD**. El registro redondea cada aplicación hacia arriba al microdólar para calcular el saldo.

| Área | Trabajos | Bruto USD | Contabilizado USD |
|---|---:|---:|---:|
| Óptica | 14 | 1,41208345 | 1,412091 |
| Visión y texto | 30 | 3,28767675 | 3,287690 |
| OCR | 24 | 6,32283152 | 6,322842 |
| Costas y econometría locales | 0 | 0 | 0 |
| Total | 68 | 11,02259172 | 11,022623 |

Reservas pendientes 0 USD. Saldo contable **23,977377 USD** sobre 35 USD. El bloqueo para nuevos trabajos GPU está en 32 USD, contando reservas abiertas. El presupuesto restante no resuelve la falta de permisos ni las variables ausentes en las fuentes.

## Integridad del repositorio

- 212 pruebas descubiertas en 17 módulos. 211 superadas y una omitida porque el equipo local carece de GPU NVIDIA. El comprobador cotejó por separado los recibos de la L4 con la CPU para las 81.638.004 celdas del piloto de 100 luces, sin discrepancias.
- El inventario, los 2.440 SHA-256 de contenido y manifiesto, los 21 PMTiles consolidados y las consultas del contrato pasaron la lectura local. La reconstrucción de los recuentos por conjuntos coincide con WebAssembly. La segunda ejecución desde el árbol limpio reprodujo byte por byte ambos comprobantes JSON.
- Se comprobó `git status --porcelain` vacío en `6343ef2` antes de registrar este informe y `git diff --check origin/main` sin incidencias. Respecto a `87df88d` no hay cambios en `web/`. El objeto nuevo de mayor tamaño es el control de miniaturas de 334.541 bytes. Los datos e inferencias masivas quedan excluidos de Git. Los recibos sí están versionados. Sin manuscritos, despliegue ni envío al remoto.
