# Oleada 5 · Entrega local 0.4.0

**Dictamen.** Se puede consultar el paquete en local. La publicación íntegra continúa bloqueada. El manifiesto lleva `release_ready=false` y los tres diseños históricos conservan estimaciones nulas. El [contrato](../../docs/FRONTEND_DATA_CONTRACT.md) describe los campos, las licencias, los filtros y los límites de interpretación. El [protocolo de reproducción](../../pipeline/README.md) distingue la comprobación sin coste de la reconstrucción con insumos locales.

## Corte verificado

| Componente | Resultado |
|---|---:|
| Archivos de contenido | 2.439 |
| Bytes de contenido | 4.815.383.143 |
| Bytes incluidos manifiesto y fichero de sumas | 4.816.305.820 |
| Archivos Parquet con y sin geometría | 546 |
| FlatGeobuf | 444 |
| PMTiles | 465 |
| Tablas físicas, vistas e índices en DuckDB | 34, 5 y 40 |
| Bytes de DuckDB | 70.266.880 |
| Bytes de búsqueda comprimida | 417.053 |
| Bytes de la matriz DINOv2 de 2.547 × 1.024 valores float32 con cabecera | 10.432.640 |

La raíz de lectura es `data/processed/release/`. El SHA-256 de `manifest.json` es `5a1300b7d62bf800d16653e98caa637c9d2366433612ddc432239f63b26f8ce2`. El de `SHA256SUMS` es `89f509519dfa58104be5f4bb01645d6fcc5c5ed389d38afbbcb8a71971f3bf28`. Los tamaños se suman por ruta sin deducir posibles enlaces físicos. El inventario se verifica de nuevo contra disco, incluidos los archivos adicionales que no deberían estar en la entrega.

## Intersecciones, sin transferir evidencia entre luces

La [consulta de cobertura](../../pipeline/queries.sql) se ejecuta con DuckDB-WASM v1.5.4 sobre la base adjunta en solo lectura. El [control independiente](../../pipeline/test_delivery.py) construye conjuntos por clave de luz y después por estación. Los escenarios exigen superficie visible en cada visibilidad de 1, 5 y 20 millas y un programa reproducible en esa misma luz. Los recuentos de estaciones requieren `count_default` y posición.

| Requisito | Estaciones |
|---|---:|
| Representante con coordenadas | 14.789 |
| Con alguna luz principal | 11.000 |
| Con programa de reproducción en alguna principal | 10.725 |
| Con superficie visible en algún escenario principal | 8.394 |
| Con programa y los tres escenarios en la misma luz | 8.197 |
| Con foto principal, sin exigir luz | 2.454 |
| Con contorno admitido, sin exigir luz | 492 |
| Con foto, programa y los tres escenarios | 1.188 |
| Las anteriores con primer encendido documentado en la estación | 4 |
| Con foto, tres escenarios, lista admisible y programa sin periodos ni anchos supuestos | 100 |
| Las anteriores con primer encendido documentado | 1 |

Los cuatro casos fechados son Cape Hatteras, Currituck Beach, Ocracoke y Georgetown. Solo Ocracoke conserva además una señal de lista admisible y temporización sin esos supuestos. La luz `uscg:2-660` se clasifica como fija en esa instantánea. El encendido de la estación en 1823 y el cambio de óptica de 1854 no permiten atribuir la misma luz o geometría a ambas fechas. Las 93 fotos principales excluidas del recuento con coordenadas corresponden a 43 claves fuera del recuento y 50 representantes sin posición.

## Pruebas adversariales

- **Relaciones.** Se conservan las señales secundarias de Eddystone, la separación entre torre y estación de Cape Hatteras y los vetos por conflictos de identidad. Las tablas DuckDB indexada, recalculada y Parquet se comparan por nombres, tipos y valores con nulos. Una primera lectura en pandas distinguía `None` de `NA`. La comprobación con Arrow confirmó idénticas posiciones nulas. Se fijaron los contadores en enteros de 64 bits para impedir su exportación como coma flotante.
- **Mapa.** Las 14.789 estaciones están en FlatGeobuf y PMTiles a zoom 8. Las 443 particiones ópticas con geometría aportan un GeoParquet, un FlatGeobuf y un PMTiles por lote. Otros 21 archivos PMTiles reúnen las capas de visualización. GDAL recupera todos los identificadores esperados en los tres niveles. Son 60.372 objetos sumando las cinco ramas, incluidas hipótesis y ODbL, con 94.505, 134.838 y 236.657 fragmentos a zoom 8, 9 y 10. No sumar estas ramas para calcular cobertura. Los fragmentos cuantizados no sirven para medir superficie.
- **Imágenes.** Se recalcularon las similitudes y el orden de los diez vecinos para cada foto principal. Se verificaron los hashes de las miniaturas aceptadas y descartadas al generar la cobertura. Todas las principales tienen inferencia. Las máscaras publicables como candidatas conservan el vínculo con la foto, la licencia y el cambio aplicado. Las pruebas fallan si se promueve una opción no revisada o cambia el contenido de una miniatura.
- **Aislamiento.** Las consultas se ejecutaron con Node y el motor WASM local. Las ocho consultas del núcleo y las tres de Parquet externos devuelven filas. Las tablas externas requieren registro separado. Se comprueban referencias, distancias, nulos de exposición, exclusión de simulaciones de los resultados y ausencia de imágenes, PDF o rásteres originales en el paquete. Mantener separadas las ramas con atribución, restricciones o licencias recíprocas.
- **Límite de la prueba.** No se desplegó nada, no hay una medición en navegador de latencia o fotogramas por segundo ni una validación de navegación. Una copia nueva del código necesita los insumos locales para reproducir el paquete. Las métricas científicas y los requisitos pendientes se detallan en el [balance de completitud](FINAL_COMPLETENESS_AUDIT.md).
