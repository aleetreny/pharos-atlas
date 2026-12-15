# PharosGlobal · Auditoría final del corte local 0.5.3

15 de diciembre de 2026 · Backend, datos y modelos · [Especificación](../../docs/GOAL_SPEC.md)

**No se alcanza el 100 % solicitado.** El paquete está disponible para pruebas locales y permanece con `release_ready=false`. Se ha comprobado su integridad técnica. No se acredita el liderazgo mundial por tamaño, la cobertura científica completa, la idoneidad para navegación ni la posibilidad de publicar todo el conjunto bajo una licencia común.

## Qué contiene la entrega

El [contrato](../../docs/FRONTEND_DATA_CONTRACT.md) enumera formatos, tamaños, consultas, claves y atribuciones. La raíz local `data/processed/release/` ocupa 4.820.407.348 bytes incluida la verificación. El [comprobante de ejecución](DELIVERY_CHECKS.json) fija los SHA-256 del manifiesto, contrato, presupuesto, consultas, contraste CUDA y [lectura vectorial](VECTOR_CHECKS.json). Los [pasos de verificación](../../pipeline/README.md) funcionan sin nuevo gasto.

| Oleada | Resultados comprobados | Decisión y condición pendiente |
|---|---|---|
| [0 · Fuentes y pilotos](AUDIT_WAVE_0.md) | Inventario de fuentes, revisión dirigida y cuatro pruebas con decisiones documentadas | Acceso incompleto. NGA devolvió 503 para la API y los PDF. USCG se cubre con GeoJSON. La [WLOL de ARLHS](https://wlol.arlhs.com/) requiere permiso escrito. Hay catálogos sin acceso masivo o con licencia restringida. |
| [1 · Catálogo](AUDIT_WAVE_1.md) | 15.457 objetos, 15.329 estaciones antes de conciliar códigos, **15.060 unidades de recuento provisionales** y 14.744 con posición. 180 códigos de país, 250 sin país. 35.399 observaciones nacionales integradas como evidencia. | No se alcanzan las 20.000–25.000 previstas. Hay 223 pares de códigos idénticos, 45 con distinto prefijo Admiralty, una pareja con la [misma etiqueta japonesa](../japan.md) y 22 conflictos de identidad. Suecia representa el 17,03 %. F1 de admisión 0,986 en el contraste nacional, 0,913 en OSM y 0,705 en la transferencia amplia. En la [nueva reserva de cuatro países](../roles.md) el F1 es 0,939 con una sola boya emparejada, 0,916 limitando a fuentes con ambas clases y 0,667 sin QID. El umbral mundial de 0,92 sigue sin acreditarse. |
| [1 · Señales y cronología](AUDIT_WAVE_1.md#señales) | 68.218/68.308 características ópticas reconocidas y 67.228 reproducibles (98,42 %). Hay 539 patrones acústicos publicados. Se preservan las secundarias y RACON por separado. | Se alcanza el criterio de cobertura del compilador. Hay 41.010 programas con periodo o anchura ilustrativos. En [Estonia](../estonia.md), las 26 secuencias con fases impresas coinciden en duración y las tres con anchuras estimadas discrepan. No usar RACON como audio. [184 primeros encendidos](../episodes.md), 79 con día conocido, 199 fechas de torre y 13 reconversiones Fresnel. En 33 de 147 comparables P571 no da el año de la primera luz. Las hipótesis tienen tablas propias. |
| [2 · Óptica](AUDIT_WAVE_2.md) | GLO-30, curvatura, refracción, sectores, Allard y contraste Blondel–Rey. 8.433 mallas principales con 41.396 geometrías. **8.394 estaciones** con superficie principal visible. Suplementos hidrográficos, sombras, climatología y oleaje. | Validación numérica superada. Faltan cotas compatibles, direcciones, vigencias y emisores para cobertura mundial. En 5.370 mallas se supone emisión a 360°. Las 2.893 mallas potenciales y 3.634 de relieve condicionado no demuestran luz real. |
| [3 · Texto y visión](AUDIT_WAVE_3.md) | Qwen leyó las 91.313 filas no vacías a través de 21.080 cadenas únicas. 500 pares y reservas de 200 textos y 300 imágenes. SigLIP 2 y DINOv2 sobre 7.234 miniaturas. 2.584 principales con Qwen2.5-VL, 25.840 vecinos, 507 contornos, nueve órdenes de lente y 1.131 evidencias documentales de materiales, sistemas y estilos en 962 estaciones. | Control por IA sin validación humana. F1 de material 0,230. Solo 119 fotos con algún acuerdo en rasgos finos. Los perfiles se escalan verticalmente. Permanecen 54.830 archivos elegibles de categoría sin inferencia. Las solicitudes en serie se reanudaron tras una pausa por HTTP 429. No se acredita identidad de todas las fotos ni equivalencia arquitectónica. |
| [4 · Archivo](AUDIT_WAVE_4.md) | 47 volúmenes iniciales con 13.086 páginas indexadas. Otros 21 volúmenes aportan 1.996 expedientes deduplicados, además de 258 referencias a investigaciones canadienses y 861 partes sin sumar como pérdidas. El VLM leyó 808 páginas distintas incluyendo suplementos. En 30 tablas mensuales el lector combinado acertó 257/270 subtotales contra consenso. | El 95,19 % es específico de esa familia. La primera prueba congelada obtuvo 94,44 %. En [Canadá](../canada_inquiries.md), la lectura inicial de 126 celdas acertó el 72,2 %. No se acredita un 95 % generalizado ni cobertura conjunta del 75 % de las covariables del siniestro. |
| [4 · Causalidad](AUDIT_WAVE_4.md#replicación-y-falsación-causal) | Se reproduce el aumento previo del 36,70 % en menciones. Hay controles de anticipación, ventana excluida, Conley, placebos y simulaciones separadas. 6.890 pérdidas canónicas abiertas con año y posición de 1800 a 1913 y 38.412 pares próximos tras aplicar el filtro de recuento. Se contrastaron los [partes de ICOADS](../shiplogs.md) en 1.368 meses. | **Cero bloques históricos verificados** en triple diferencia, sombra y reconversión. Faltan denominadores de tráfico, controles observados, hora y visibilidad del incidente, precisión espacial y configuración óptica de época. `causal_status.json` mantiene las tres estimaciones nulas. No equivale a efecto cero. |
| [4 · Costa](AUDIT_WAVE_4.md#validación-costera-y-satelital) | 15.010 posiciones examinadas, 6.264 series válidas, 4.832 índices de exposición y 27 señales de acercamiento de la línea de agua. | Calibración insuficiente. La comparación temporal con USGS a 250 m dio AUC 0,278 y 10/32 signos concordantes no nulos. Se permite priorizar revisiones. No pronosticar retroceso del acantilado o daños. |
| [5 · Entrega](AUDIT_WAVE_5.md) | 2.470 archivos de contenido. DuckDB indexada, búsqueda JSON, GeoParquet, FlatGeobuf, PMTiles, vectores normalizados, atributos, evidencia y análisis. 21 consultas verificadas en DuckDB-WASM. | Uso local verificado. La publicación queda condicionada a los dictámenes anteriores y a la revisión de derechos. No se ha desplegado ni probado una interfaz. |

## Cobertura que coincide en una ficha

Se revisaron [389 alternativas de Commons](../validation/gallery.md) en lotes de 133 y 256 miniaturas. El triaje y la lectura por agentes coincidieron en 28 admisiones. Se conservan 109 estaciones con primer servicio documentado y foto, frente a 106 en el corte anterior.

De las 14.744 estaciones de mapa, 8.201 tienen programa y área visible en las tres condiciones en la misma luz principal. Hay 1.214 con foto además y 70 con primer encendido documentado en el núcleo. Si se exige evidencia de lista y se excluyen tiempos supuestos, hay 106 con foto y 16 con primer encendido. No se hereda una fecha por coincidencia espacial. El [detalle del cruce](AUDIT_WAVE_5.md#intersecciones-sin-transferir-evidencia-entre-luces) separa la estación de la señal concreta.

## Prueba de disponibilidad histórica

La revisión de derechos retira 26 testimonios federales por créditos a terceros. Cada uno de los 219 testimonios admitidos conserva la huella de la evidencia y la del documento o extracto. Los 27 extractos indexados de los anuarios de Nueva Zelanda requieren cotejo con la fuente completa. La revisión fue realizada por agentes de IA.

En la [prueba por episodio](AUDIT_WAVE_4.md#disponibilidad-conjunta-por-episodio-en-el-corte-052) se probaron cuatro ventanas para los 162 encendidos y 13 reconversiones de 1800–1913. A 15 millas y ±20 años, 19 estaciones tienen pérdidas en la misma fuente abierta antes y después del encendido. Al retirar los cinco años anteriores quedan 13. Solo en dos hay coincidencia anual entre una pérdida de esa fuente y un parte en ambos tramos. Ninguna cuenta con partes de buques en movimiento con visibilidad codificada en ambos lados. No se imputa exposición ni se equiparan años sin cobertura a ceros. El derivado de SHOM se comprueba por separado. Los tres estimadores quedan sin aplicar a datos históricos.

Las [lecturas de Rothery](../judgments.md) cubren 89 varadas. Una reúne noche y tiempo despejado explícitos. En Canadá hay 68 enlaces documentales a 66 partes y cinco diferencias de día comprobadas en los escaneos. De tres horas de varada con anclaje directo, solo dos cuentan con día. Solo en *Mount Temple* coincide la fecha de Nueva Escocia, con nieve e incertidumbre de 2 km en la posición.

## Gasto y controles

El [registro legible](../../pipeline/MODAL_BUDGET_LEDGER.md) y su [versión estructurada](../../pipeline/MODAL_BUDGET_LEDGER.json) recogen 81 trabajos bajo `alejandrotreny100`. Se conciliaron 79 ejecuciones correctas y dos intentos fallidos, `cuda-01` y `monthly-01`, incluidos en los importes. Los 25 trabajos marcados como piloto reservaron individualmente menos de un dólar. La suma de los importes brutos por aplicación es **11,60125171 USD**. El registro redondea cada aplicación hacia arriba al microdólar para calcular el saldo.

| Área | Trabajos | Bruto USD | Contabilizado USD |
|---|---:|---:|---:|
| Óptica | 14 | 1,41208345 | 1,412091 |
| Visión y texto | 39 | 3,52864343 | 3,528660 |
| OCR | 28 | 6,66052483 | 6,660537 |
| Costas y econometría locales | 0 | 0 | 0 |
| Total | 81 | 11,60125171 | 11,601288 |

Reservas pendientes 0 USD. Saldo contable **23,398712 USD** sobre 35 USD. El bloqueo para nuevos trabajos GPU está en 32 USD, contando reservas abiertas. El presupuesto restante no resuelve la falta de permisos ni las variables ausentes en las fuentes.

## Integridad del repositorio

- 334 pruebas descubiertas en 29 módulos. 333 superadas y una omitida porque el equipo local carece de GPU NVIDIA. El comprobador cotejó por separado los recibos de la L4 con la CPU para las 81.638.004 celdas del piloto de 100 luces, sin discrepancias.
- El inventario, los 2.471 SHA-256 de contenido y manifiesto, los 21 PMTiles consolidados y las consultas del contrato pasaron la lectura local. La reconstrucción de los recuentos por conjuntos coincide con WebAssembly. La segunda ejecución desde el árbol limpio reprodujo byte por byte ambos comprobantes JSON.
- Se comprobó `git status --porcelain` vacío en `5c248f1` antes de registrar este informe y `git diff --check origin/main` sin incidencias. Respecto a `87df88d` no hay cambios en `web/`. El objeto nuevo de mayor tamaño es el control de miniaturas de 341.152 bytes. Los datos e inferencias masivas quedan excluidos de Git. Los recibos sí están versionados. Sin manuscritos, despliegue ni envío al remoto.
