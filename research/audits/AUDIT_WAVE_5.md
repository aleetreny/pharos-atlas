# Oleada 5 · Entrega local 0.5.6

**Dictamen.** La entrega permite iniciar la integración local. La publicación íntegra continúa bloqueada. El manifiesto lleva `release_ready=false` y los tres diseños históricos conservan estimaciones nulas. El [contrato](../../docs/FRONTEND_DATA_CONTRACT.md) describe los campos, las licencias, los filtros y los límites de interpretación. El [protocolo de reproducción](../../pipeline/README.md) distingue la comprobación sin coste de la reconstrucción con insumos locales.

## Corte verificado

| Componente | Resultado |
|---|---:|
| Archivos de contenido | 2.489 |
| Bytes de contenido | 4.875.869.870 |
| Bytes incluidos manifiesto y fichero de sumas | 4.876.825.833 |
| Archivos Parquet con y sin geometría | 577 |
| FlatGeobuf | 445 |
| PMTiles | 466 |
| Tablas físicas, vistas e índices en DuckDB | 36, 5 y 43 |
| Bytes de DuckDB | 74.985.472 |
| Bytes de búsqueda comprimida | 417.227 |
| Bytes de la matriz DINOv2 de 2.627 × 1.024 valores float32 con cabecera | 10.760.320 |

La raíz de lectura es `data/processed/release/`. El SHA-256 de `manifest.json` es `20da3f6e0cc3ba620e0ef1dfa197d1283f8c6a1669b04a1a9fe28ad26cb5bd5d`. El de `SHA256SUMS` es `901e56400064d328911fc0afd3a96641116e8efacb789b71fa3f0f50d66a5d75`. Los tamaños se suman por ruta sin deducir posibles enlaces físicos. El inventario se verifica de nuevo contra disco, incluidos los archivos adicionales que no deberían estar en la entrega.

## Intersecciones, sin transferir evidencia entre luces

La [consulta de cobertura](../../pipeline/queries.sql) se ejecuta con DuckDB-WASM v1.5.4 sobre la base adjunta en solo lectura. El [control independiente](../../pipeline/test_delivery.py) construye conjuntos por clave de luz y después por estación. Los escenarios exigen superficie visible en cada visibilidad de 1, 5 y 20 millas y un programa reproducible en esa misma luz. Los recuentos de estaciones requieren `count_default` y posición.

| Requisito | Estaciones |
|---|---:|
| Representante con coordenadas | 14.744 |
| Con alguna luz principal | 11.000 |
| Con programa de reproducción en alguna principal | 10.729 |
| Con superficie visible en algún escenario principal | 8.394 |
| Con programa y los tres escenarios en la misma luz | 8.201 |
| Con foto principal, sin exigir luz | 2.515 |
| Con contorno admitido, sin exigir luz | 503 |
| Con foto, programa y los tres escenarios | 1.256 |
| Las anteriores con primer encendido documentado en la estación | 78 |
| Con foto, tres escenarios, lista admisible y programa sin periodos ni anchos supuestos | 108 |
| Las anteriores con primer encendido documentado | 19 |

El corte 0.5.2 permitía reunir foto, programa, tres escenarios y fecha en 68 estaciones. Tras la [revisión de alternativas](../validation/gallery.md) y las [fechas francesas](../fr_optics.md) hay 78. De ellas, trece francesas, cuatro australianas (incluida Table Cape) y dos estadounidenses (Ocracoke y Sandy Hook) tienen también señal de lista admisible y temporización sin esos supuestos. La luz `uscg:2-660` se clasifica como fija en esa instantánea. El encendido de la estación en 1823 y el cambio de óptica de 1854 no permiten atribuir la misma luz o geometría a ambas fechas. Las 112 fotos principales excluidas del recuento con coordenadas corresponden a 63 claves fuera del recuento y 49 representantes sin posición.

El control con [Estonia](../estonia.md) detectó cuatro señales largas con fondo fijo que ahora se pueden reproducir. Al cambiar el tipo de componente principal, el primer intento de construcción rechazó el comprobante de clasificación dependiente de la versión anterior. Tras repetir la prueba se mantienen los 1.726 pares de control, con SHA-256 `6cb1a2e0915a169b44c5ac0cd557cf30efd4c3365dfb017b1bbb98cdfa5e0775`. El subconjunto de entrega conserva 1.478 pares. No se relajó la verificación de dependencias.

## Pruebas adversariales

- **Relaciones.** Se conservan las señales secundarias de Eddystone, la separación entre torre y estación de Cape Hatteras y los vetos por conflictos de identidad. Las tablas DuckDB indexada, recalculada y Parquet se comparan por nombres, tipos y valores con nulos. Una primera lectura en pandas distinguía `None` de `NA`. La comprobación con Arrow confirmó idénticas posiciones nulas. Se fijaron los contadores en enteros de 64 bits para impedir su exportación como coma flotante.
- **Mapa.** Las 14.744 estaciones están en FlatGeobuf y PMTiles a zoom 8. Las 443 particiones ópticas con geometría aportan un GeoParquet, un FlatGeobuf y un PMTiles por lote. Otros 21 archivos PMTiles reúnen las capas de visualización. La rama independiente F-LAN añade un PMTiles con 770 identificadores y sus equivalentes FlatGeobuf y GeoParquet. GDAL recupera todos los identificadores esperados en los tres niveles. Son 61.142 objetos en los 22 archivos comprobados, incluidas hipótesis, F-LAN y ODbL, con 95.683, 136.532 y 239.640 fragmentos a zoom 8, 9 y 10. No sumar estas ramas para calcular cobertura. Los fragmentos cuantizados no sirven para medir superficie.
- **Imágenes.** Se recalcularon las similitudes y el orden de los diez vecinos para cada foto principal. Se verificaron los hashes de las miniaturas aceptadas y descartadas al generar la cobertura. Todas las principales tienen inferencia. Las máscaras publicables como candidatas conservan el vínculo con la foto, la licencia y el cambio aplicado. Las pruebas fallan si se promueve una opción no revisada o cambia el contenido de una miniatura.
- **Motivos de torre.** La tabla indexada `daymarks` distingue el uso del término en la publicación de la orientación que se puede mostrar. El control reproduce las 91.313 claves y obliga a que las diferencias entre interpretación y presentación procedan únicamente de la convención NGA. Las lecturas y las inferencias de validación no se incluyen en la entrega.
- **Costa.** La consulta con DEA reúne 333 combinaciones de posición y radio de Australia. Distingue los pares comparables de las posiciones con referencias insuficientes. Los tres Parquet y el comprobante permanecen fuera del núcleo. La verificación rechaza cambios de insumos, huellas y estado de calibración.
- **Aislamiento.** Las consultas se ejecutaron con Node y el motor WASM local. Las once consultas del núcleo y las dieciséis de Parquet externos devuelven filas. Las tablas externas requieren registro separado. Se comprueban referencias, distancias, nulos de exposición, exclusión de simulaciones de los resultados y ausencia de imágenes, PDF o rásteres originales en el paquete. Mantener separadas las ramas con atribución, restricciones o licencias recíprocas.
- **Límite de la prueba.** No se desplegó nada, no hay una medición en navegador de latencia o fotogramas por segundo ni una validación de navegación. Una copia nueva del código necesita los insumos locales para reproducir el paquete. Las métricas científicas y los requisitos pendientes se detallan en el [balance de completitud](FINAL_COMPLETENESS_AUDIT.md).

## Controles de cierre 0.5.6

El control de calendario rechazó inicialmente las cuatro reconversiones fechadas al día porque solo admitía días de primera luz. Ahora comprueba el tipo de episodio, valida año y precisión y conserva el mes de La Hève sin asignar un día. Al cambiar la cronología y las señales se invalidaron dos recibos. Se repitieron los controles por proveedor y de Estonia desde la caché antes de empaquetar. La reserva sin procesar quedó fuera de la galería. La última consulta de DuckDB-WASM devuelve 314 referencias P18 opcionales sin sustituir una principal ni reactivar un veto editorial. El [resultado verificable](DELIVERY_CHECKS.json) registra las 27 consultas, la huella del contrato, los costes y la prueba de CPU frente a los recibos de GPU.
