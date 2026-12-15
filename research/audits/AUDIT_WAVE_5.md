# Oleada 5 · Entrega local 0.5.2

**Dictamen.** Se puede consultar el paquete en local. La publicación íntegra continúa bloqueada. El manifiesto lleva `release_ready=false` y los tres diseños históricos conservan estimaciones nulas. El [contrato](../../docs/FRONTEND_DATA_CONTRACT.md) describe los campos, las licencias, los filtros y los límites de interpretación. El [protocolo de reproducción](../../pipeline/README.md) distingue la comprobación sin coste de la reconstrucción con insumos locales.

## Corte verificado

| Componente | Resultado |
|---|---:|
| Archivos de contenido | 2.454 |
| Bytes de contenido | 4.813.465.119 |
| Bytes incluidos manifiesto y fichero de sumas | 4.814.399.002 |
| Archivos Parquet con y sin geometría | 556 |
| FlatGeobuf | 444 |
| PMTiles | 465 |
| Tablas físicas, vistas e índices en DuckDB | 34, 5 y 40 |
| Bytes de DuckDB | 67.121.152 |
| Bytes de búsqueda comprimida | 417.227 |
| Bytes de la matriz DINOv2 de 2.556 × 1.024 valores float32 con cabecera | 10.469.504 |

La raíz de lectura es `data/processed/release/`. El SHA-256 de `manifest.json` es `ad593550b08f53688f389a012a249d92de815d095fa1f22e2a37d084959d0fd5`. El de `SHA256SUMS` es `058eb6643e8fea0fdb1a529bf7ad4d79c01a357f7100e7f9eaee63edfd9dd7d8`. Los tamaños se suman por ruta sin deducir posibles enlaces físicos. El inventario se verifica de nuevo contra disco, incluidos los archivos adicionales que no deberían estar en la entrega.

## Intersecciones, sin transferir evidencia entre luces

La [consulta de cobertura](../../pipeline/queries.sql) se ejecuta con DuckDB-WASM v1.5.4 sobre la base adjunta en solo lectura. El [control independiente](../../pipeline/test_delivery.py) construye conjuntos por clave de luz y después por estación. Los escenarios exigen superficie visible en cada visibilidad de 1, 5 y 20 millas y un programa reproducible en esa misma luz. Los recuentos de estaciones requieren `count_default` y posición.

| Requisito | Estaciones |
|---|---:|
| Representante con coordenadas | 14.744 |
| Con alguna luz principal | 11.000 |
| Con programa de reproducción en alguna principal | 10.725 |
| Con superficie visible en algún escenario principal | 8.394 |
| Con programa y los tres escenarios en la misma luz | 8.197 |
| Con foto principal, sin exigir luz | 2.444 |
| Con contorno admitido, sin exigir luz | 490 |
| Con foto, programa y los tres escenarios | 1.191 |
| Las anteriores con primer encendido documentado en la estación | 68 |
| Con foto, tres escenarios, lista admisible y programa sin periodos ni anchos supuestos | 101 |
| Las anteriores con primer encendido documentado | 15 |

El corte 0.5.1 permitía reunir foto, programa, tres escenarios y fecha en 65 estaciones. Se incorporan Cape Foulwind, Fidra y Sandy Hook tras la [revisión de alternativas](../validation/gallery.md). De las 68 con fecha, diez francesas, tres australianas y dos estadounidenses (Ocracoke y Sandy Hook) tienen también señal de lista admisible y temporización sin esos supuestos. La luz `uscg:2-660` se clasifica como fija en esa instantánea. El encendido de la estación en 1823 y el cambio de óptica de 1854 no permiten atribuir la misma luz o geometría a ambas fechas. Las 112 fotos principales excluidas del recuento con coordenadas corresponden a 63 claves fuera del recuento y 49 representantes sin posición.

## Pruebas adversariales

- **Relaciones.** Se conservan las señales secundarias de Eddystone, la separación entre torre y estación de Cape Hatteras y los vetos por conflictos de identidad. Las tablas DuckDB indexada, recalculada y Parquet se comparan por nombres, tipos y valores con nulos. Una primera lectura en pandas distinguía `None` de `NA`. La comprobación con Arrow confirmó idénticas posiciones nulas. Se fijaron los contadores en enteros de 64 bits para impedir su exportación como coma flotante.
- **Mapa.** Las 14.744 estaciones están en FlatGeobuf y PMTiles a zoom 8. Las 443 particiones ópticas con geometría aportan un GeoParquet, un FlatGeobuf y un PMTiles por lote. Otros 21 archivos PMTiles reúnen las capas de visualización. GDAL recupera todos los identificadores esperados en los tres niveles. Son 60.372 objetos sumando las cinco ramas, incluidas hipótesis y ODbL, con 94.505, 134.838 y 236.657 fragmentos a zoom 8, 9 y 10. No sumar estas ramas para calcular cobertura. Los fragmentos cuantizados no sirven para medir superficie.
- **Imágenes.** Se recalcularon las similitudes y el orden de los diez vecinos para cada foto principal. Se verificaron los hashes de las miniaturas aceptadas y descartadas al generar la cobertura. Todas las principales tienen inferencia. Las máscaras publicables como candidatas conservan el vínculo con la foto, la licencia y el cambio aplicado. Las pruebas fallan si se promueve una opción no revisada o cambia el contenido de una miniatura.
- **Aislamiento.** Las consultas se ejecutaron con Node y el motor WASM local. Las nueve consultas del núcleo y las ocho de Parquet externos devuelven filas. Las tablas externas requieren registro separado. Se comprueban referencias, distancias, nulos de exposición, exclusión de simulaciones de los resultados y ausencia de imágenes, PDF o rásteres originales en el paquete. Mantener separadas las ramas con atribución, restricciones o licencias recíprocas.
- **Límite de la prueba.** No se desplegó nada, no hay una medición en navegador de latencia o fotogramas por segundo ni una validación de navegación. Una copia nueva del código necesita los insumos locales para reproducir el paquete. Las métricas científicas y los requisitos pendientes se detallan en el [balance de completitud](FINAL_COMPLETENESS_AUDIT.md).
