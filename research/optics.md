# Cuencas visuales de luces costeras · piloto CPU del 15 de diciembre de 2026

**Resultado**. Se calcularon 100 luces históricas de la lista de NGA en tres corredores costeros. Todas produjeron cuencas en los tres escenarios y una capa de sombra. El relieve ocultó el **25,04 % del agua modelada dentro de 15 millas náuticas y del horizonte geográfico**. La mediana del cálculo radial fue **5,35 ms por luz en CPU**. Quedan pendientes la ejecución física en GPU, el cálculo mundial y el contraste con observaciones de visibilidad. Las cuencas son experimentales y carecen de validez para navegación o identificación causal por sí solas.

## Qué se midió

| Corredor de muestreo | Luces | Con arcos publicados | Sombra en el agua elegible a 15 M |
|---|---:|---:|---:|
| Cornualles, incluidas las islas Scilly | 15 | 12 | 21,45 % |
| Bretaña y aguas próximas | 43 | 26 | 18,73 % |
| Galicia | 42 | 17 | 34,71 % |
| Total | 100 | 55 | 25,04 % |

El numerador suma 38.371,60 km² en sombra y el denominador 153.215,12 km² de agua, antes de recortar por sector o intensidad. Cada luz contribuye con su propia superficie. Un tramo de mar cubierto por dos faros cuenta dos veces. La mediana de la fracción de sombra por luz es 21,68 %. El cálculo usa la superficie de los anillos por la fracción angular de cada celda. Excluye tierra, celdas desconocidas y agua más allá del horizonte. El agua es una aproximación mediante cota exactamente cero del DSM y océano sin tesela en ambos índices. Puede incluir zonas interiores o intermareales. **No estima el porcentaje de kilómetros lineales de costa ocultos.**

| Visibilidad meteorológica nocturna | Suma de superficies visibles por luz, km² | Luces con superficie positiva |
|---|---:|---:|
| Despejado, 20 M | 171.753,89 | 100 |
| Bruma, 5 M | 68.146,76 | 100 |
| Niebla, 1 M | 6.015,37 | 100 |

Estas superficies geodésicas sí incorporan sector, alcance y horizonte. Pueden extenderse más allá de 15 M. Se verificó monotonía en las 100 luces. Son escenarios homogéneos, sin climatología local, mareas, oleaje, extinción por lluvia ni luz de fondo.

## Fuentes y criterio de inclusión

- [NGA Marlin, copia de la lista de luces](https://github.com/ngageoint/marlin-android/blob/46a8bb640f5275073bcf34bb700e92c1e2d2098c/app/src/main/assets/lights.json) leída a través de `data/processed/lights.parquet`. El piloto usa únicamente NGA. Los códigos de aviso abarcan 201444–202130. Se conserva `status=historical_snapshot`, con 75 filas `delete_flag=Y` y ninguna `removal=Y` en la muestra. **La vigencia actual de estas luces está sin confirmar.** Se conservan `record_id`, número de fila, texto, alcance original, aviso y banderas. La [licencia MIT del repositorio Marlin](https://github.com/ngageoint/marlin-android/blob/46a8bb640f5275073bcf34bb700e92c1e2d2098c/LICENSE) identifica a CACI. El alcance de esa licencia sobre cada dato hidrográfico requiere revisión antes de redistribuir la copia íntegra.
- [Copernicus DEM GLO-30](https://doi.org/10.5270/ESA-c5d3d65), 24 COG descargados y verificados, 443.922.614 bytes de rasters. Solo se lee el índice de GLO-90 para distinguir ausencias sobre tierra de mar abierto. Nueve celdas de 1° no figuraban en ninguno de los dos índices y se modelaron a cota cero, según la [descripción de la distribución en AWS](https://copernicus-dem-30m.s3.amazonaws.com/readme.html). Una tesela disponible solo en GLO-90, una descarga fallida o una georreferenciación incompatible provocan error. Una muestra sin cota válida invalida el resto del rayo. Hubo cero muestras desconocidas en el piloto. El [aviso obligatorio de Copernicus para derivados](https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM) se incluye en `NOTICE.txt` y en los metadatos PMTiles. Debe acompañar a los formatos distribuidos.
- [© OpenStreetMap contributors, ODbL 1.0](https://www.openstreetmap.org/copyright). Solo se usa para el control posterior de sectores. El resultado está aislado en `data/processed/optics/odbl/pilot/batch-00000/`. No aporta valores al catálogo, las cuencas ni los parámetros ópticos.

La selección es determinista y favorece luces de mayor alcance. Las tres ventanas de [catalog.py](../pipeline/optics/catalog.py) son rectángulos costeros, no fronteras administrativas. Se alterna por rango de posición en cada zona, ordenando por alcance nominal y altura focal. De 572 filas iniciales se apartaron 67 con altura ausente o fuera de límites, 13 por alcance, 251 por alcance inferior a 8 M, 81 por nombre de boya, enfilación u otra ayuda menor, 6 sin nombre, 4 con arcos ambiguos y 3 duplicadas. La deduplicación usa identificador de fuente y coordenadas exactas. No certifica que cada ayuda sea una torre histórica.

Con `--marlin` se comprueban fila e identificador de NGA cuando falta la altura. Se recupera el último valor del patrón literal `null / pies / metros` solo si la diferencia de conversión es ≤0,55 m. Se recuperaron 70 alturas en las tres ventanas y 15 en la muestra, incluida Torre de Hércules (348 pies, 106 m). En el catálogo completo hay 2.592 filas con ese tipo de prefijo y pareja, de las cuales pasan 2.586. El ajuste vive en la copia de óptica y se registra en `height_recovered`. El catálogo de entrada se mantuvo intacto.

**Conflicto entre altura focal y DSM.** El primer ensayo dejó sin cuenca visible tres luces. Las tres tenían una superficie en origen por encima del plano focal publicado. Se añadió un filtro explícito previo al trazado para el piloto, sin cambiar las alturas. De 147 candidatas, 8 carecían de despeje positivo en el píxel de origen, 139 pasaron y se seleccionaron 100. El registro de exclusiones conserva alturas y cotas. La repetición con `--include-conflicts` retiene todas las candidatas antes del cupo, cambia cuatro luces y produce 97 cuencas positivas y 27,41 % de sombra. Los tres ceros son Pointe de Corsen, Port Blanc y Saint Briac. La diferencia entre muestras incluye el cambio de composición. Es necesaria revisión de posición, datum vertical, edificios y cota local, especialmente en acantilados.

## Método y límites de interpretación

1. En [dem.py](../pipeline/optics/dem.py) se respetan los postes nativos del DSM. Se toma el vecino más próximo. Las teselas de 3.600 filas cambian de 3.600 a 2.400 columnas al cruzar 50° N. Los mosaicos conservan ambos espaciados. El DSM incluye objetos de superficie y representa una época moderna. Se supone compatible el datum de la altura focal con la referencia vertical del DSM. No se suma la altura del terreno a una cota focal sobre el mar.
2. [engine.py](../pipeline/optics/engine.py) calcula geodésicas WGS84 e interpola entre nodos separados como máximo 960 m. Los casos sintéticos ensayados a 0°, 50°, −72° y 84° quedaron por debajo de 10 cm de desviación en los puntos medios. La malla base tiene 720 rayos y se añaden límites de sector, hasta 722 en esta muestra. Se muestrea cada 30 m desde el centro de la primera celda a 15 m. La separación transversal llega a unos 242 m a 15 M. Puede omitirse un islote estrecho.
3. [radial.cu](../pipeline/optics/radial.cu) comparte ecuaciones entre C++17 en CPU y CuPy RawKernel en CUDA, con un hilo por azimut en GPU. Se usa radio efectivo `R′=6.371.008,8/(1−k)` m, `k=0,13`, ojo a 5 m y horizonte `√(2R′h_focal)+√(2R′h_ojo)`. En cada paso se compara la pendiente del ojo, `(h_ojo−h_focal−d²/(2R′))/d`, con la pendiente máxima del terreno anterior. Un barco puede volver a verse tras un obstáculo bajo. Se distingue oclusión topográfica del límite por curvatura. Se cubre hasta el mayor entre el horizonte y 15 M.
4. [photometry.py](../pipeline/optics/photometry.py) lee arcos encadenados W/R/G, minutos, cruces de 0°, sectores visibles y ocultos. Según [NGA, Pub. 116, introducción](https://msi.nga.mil/api/publications/download?key=16694312%2FSFH00000%2FUpdatedPub116bk.pdf&type=view192#page=10), se publican demoras verdaderas desde el buque hacia la luz. Se aplica el recíproco local de 180° y arcos semiabiertos en sentido horario. Esa aproximación omite la convergencia de meridianos a distancia. Longships da rojo de 009° a 147° salientes, blanco en el resto y alcances de 11 y 15 M respectivamente. Los 45 registros sin límites interpretables ni advertencia direccional se modelan a 360°. Once luces multicolores usan en algún color el alcance de la fila por falta de alcance separado. Tres incluyen visibilidad parcial y una conserva una demora auxiliar sin resolver. Se registran las salvedades en `flags`. No se reconstruyen intensidades parciales.
5. Con [IALA R0202](https://www.iala.int/product/r0202/) se infieren candelas efectivas a partir del alcance nominal nocturno a 10 M, con umbral de 2×10⁻⁷ lx. Se resuelve por bisección `E=I_ef·0,05^(d/V)/d²` con distancias en metros, 1 M = 1.852 m. Si se facilitan `peak_cd` y `flash_s` para un solo color, el pulso rectangular aislado usa Blondel–Rey `I_ef=I_pico·t/(t+a)` con `a=0,1 s`, o 0,2 s para azul nocturno, conforme a la respuesta de [IALA R0204, anexo A](https://www.iala.int/product/r0204/). El piloto solo dispone de alcances nominales, por lo que no se aplica una segunda atenuación. La rama de pulsos se probó con datos sintéticos. Los perfiles temporales complejos requerirían la convolución completa.
6. [geometry.py](../pipeline/optics/geometry.py) vectoriza celdas en coordenadas polares, densifica arcos, reconstruye anillos y huecos, divide en el antimeridiano y verifica la superficie geodésica. Las geometrías de salida son MultiPolygon 2D sobre WGS84 que representan el resultado del trazado 3D.

## Comprobaciones

- **Estabilidad física.** [verify.py](../pipeline/optics/verify.py) comprobó 151 ficheros y reprodujo en CPU todas las celdas hasta 15 M. Con 1.440 rayos base y paso de 15 m, la fracción de sombra fue 25,17 %. El cambio absoluto por luz tuvo mediana 0,114 puntos porcentuales, p95 de 0,636 y máximo de 2,358 en Punta Candelaria. Con refracción cero y la malla base se obtuvo 24,43 %. El propio horizonte cambia el denominador.
- **Sectores y relieve.** En 41 luces con emisión angular inferior a 360°, antes de recortar por colores o alcance, fue visible por geometría el 87,10 % del agua elegible dentro de los arcos y el 26,98 % fuera. Las cartas también delimitan sectores por diseño óptico. Esta comparación no mide exactitud del DSM.
- **Control ODbL.** [validate_osm.py](../pipeline/optics/validate_osm.py) emparejó 38 de 55 luces sectorizadas por referencia de Almirantazgo y pareja única a ≤200 m. Contrastó color y presencia en 7.200 azimuts sobre la unión iluminada, siguiendo la [convención de OpenSeaMap](https://wiki.openstreetmap.org/wiki/OpenSeaMap/smfilter). Acuerdo medio por luz 95,48 %, exacto en 31 de 38. La rotación de control de 180° dio 35,90 %. Hay divergencias importantes en Morgat, Kergadec y Petit-Minou. En 20 fichas OSM se menciona NGA como fuente. El contraste mide consistencia entre catálogos parcialmente relacionados. No se utilizó para corregir la muestra.
- **Geometría.** 544 objetos válidos, con 886.648 vértices. Se recuperaron los 544 sin diferencias de coordenadas de GeoParquet y FlatGeobuf. Discrepancia relativa máxima de superficie frente a las celdas de 0,00305 % o menos. Las pruebas iniciales detectaron errores de cuantización en zooms bajos. PMTiles v3 final publica solo z8–10, extensión MVT 16.384, sin margen ni simplificación adicional. Se releen los tres niveles y se aborta ante geometría inválida. Cada nivel conservó los 544 IDs, con 809, 1.296 y 2.308 fragmentos válidos y 273 teselas en total.
- **Rendimiento.** Apple M5 Pro, Python 3.12.14, DEM en caché local. El piloto procesó 81.638.004 muestras, sin celdas desconocidas. Mediana del trazado 5,35 ms por luz, p95 11,23 ms. Mediana por luz incluyendo preparación y vectorización 174,05 ms. Tiempo del lote hasta exportar 28,18 s, de los cuales 3,29 s de exportación conjunta. Se excluye descarga inicial y cálculo final de hashes. El umbral de 50 ms se supera en coste total por luz. La velocidad de GPU sigue sin medir.
- **Pruebas.** 16 pruebas locales superadas, 1 de GPU omitida, Ruff sin incidencias. [check_ptx.py](../pipeline/optics/check_ptx.py) compiló con Clang 21 y LLVM 22 a PTX para `sm_80` usando intrínsecos matemáticos de Clang y sin CUDA SDK. Verifica compilabilidad de la rama de dispositivo. No ejecuta NVRTC, CuPy ni una GPU. No se lanzó Modal. Coste de Modal de este trabajo 0 USD.

## Reproducción y lote mundial

Desde la raíz del repositorio. El entorno compartido permanece intacto. Las dependencias adicionales que faltaban se instalaron de forma aislada. En este equipo ya están disponibles. Se requiere compilador C++17 y GDAL con escritura PMTiles y FlatGeobuf, comprobado con pyogrio 0.13.0 y GDAL 3.12.4. Las versiones de ejecución constan en el manifiesto.

```sh
export PY=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD/_local/opticsdeps"
export UV_CACHE_DIR="$PWD/data/raw/optics/uv" TMPDIR="$PWD/data/processed/optics/tmp"
export CPL_TMPDIR="$TMPDIR" GDAL_PAM_ENABLED=NO
mkdir -p "$UV_CACHE_DIR" "$TMPDIR"
# Solo para preparar las dependencias aisladas si faltan
uv pip install --python "$PY" --target _local/opticsdeps --no-deps \
  rasterio==1.5.2 affine==3.0.1 attrs==26.1.0 click==8.5.1 cligj==0.7.2 \
  click-plugins==1.1.1.2 llvmlite==0.50.0 pmtiles==3.8.2 ruff==0.17.7

"$PY" -m unittest -v pipeline.optics.test_optics
"$PY" -m pipeline.optics.check_ptx
_local/opticsdeps/bin/ruff check --no-cache --line-length 105 pipeline/optics
"$PY" -m pipeline.optics --help
"$PY" -m pipeline.optics --input data/processed/lights.parquet \
  --marlin data/raw/nga/marlin.json --backend cpu --tag repeat --offline
P=data/processed/optics/repeat/batch-00000
"$PY" -m pipeline.optics.verify "$P"
"$PY" -m pipeline.optics.validate_osm "$P"
(cd "$P" && shasum -a 256 -c SHA256SUMS)
```

Omitir `--offline` para descargar teselas si aún faltan. La caché cruda queda en `data/raw/optics/`. Las salidas van a `data/processed/optics/<tag>/batch-NNNNN/` y se publican por directorio, sin sobrescribir lotes previos. El piloto entregado usa `--tag pilot`. La sensibilidad del criterio de altura usa `--tag unscreened --include-conflicts`. El control OSM es opcional y escribe en otra carpeta. Los ficheros `pilot/verification.json` y `plan.json` recogen la salida estándar de las respectivas órdenes.

La entrada mínima Parquet comprende `source,source_id,name,lat,lon,focal_m,range_nm,characteristic,remarks`. Las fuentes admitidas son NGA y USCG. `--marlin` requiere además `row_number,record_id`. Para preservar los alcances por color debe estar `range_raw`. La comprobación OSM necesita `admiralty`. El motor de sectores admite la gramática ensayada en NGA. No se ha validado exhaustivamente el texto libre de USCG ni luces de aguas interiores sobre cotas positivas.

```sh
"$PY" -m pipeline.optics --global-batch --marlin data/raw/nga/marlin.json --size 100 --plan
# Un lote geográfico. Mantener idénticos el catálogo, sus hashes y las opciones entre índices.
"$PY" -m pipeline.optics --global-batch --marlin data/raw/nga/marlin.json \
  --tag global --size 100 --batch 0 --backend cpu
```

El plan global sobre 100.922 registros ofrece **10.845 candidatos** tras los filtros, 10.501 NGA y 344 USCG, en 109 lotes numerados desde cero. No equivale a un censo de faros canónicos. 51.185 filas quedan fuera por falta de altura o por altura fuera de rango. El plan global no lee DEM. La modalidad global marca conflictos de altura al calcular cada luz, sin alterar los límites de lote. Cada proceso usa una caché en memoria de ocho teselas y orden por celda geográfica. Para respetar el límite local hay que acotar las descargas por lote y controlar el espacio antes de continuar. No se ejecutó el planeta. El ensayo del índice 2, tamaño 3, sobre la selección del piloto produjo 12 geometrías idénticas a las de referencia en `shard/batch-00002`.

**Prueba CUDA preparada para el responsable de GPU.** Con entorno NVIDIA y CuPy compatible, `--backend cuda --check-cpu` exige igualdad celda a celda. El test unitario se activa con `PHAROS_TEST_CUDA=1`. Para evitar transferir los COG completos, [probe.py](../pipeline/optics/probe.py) proporciona un paquete de Longships con mosaico real, nodos y SHA-256 de 748.800 celdas. El paquete DEM comprimido mide 1.836.356 bytes. Se verificó su reconstrucción en CPU. El trabajador serializable requiere NumPy y CuPy, devuelve `match`, hash y tiempos. Este bloque únicamente prepara los datos y la función.

```python
from pathlib import Path
from pipeline.optics.probe import cuda_worker, payload

inputs = payload(Path("data/processed/optics/pilot/batch-00000"))
worker = cuda_worker()
```

## Entrega y huellas SHA-256

Directorio principal `data/processed/optics/pilot/batch-00000/`, 27.894.686 bytes. La clave `light_id` concatena fuente e identificador. `fid_opt` distingue luz, clase, visibilidad y color. La capa PMTiles se llama `optics`. Las consultas deben filtrar `kind=visible` y una sola `visibility_nm` de 20, 5 o 1. El valor 0 identifica `kind=shadow` sin restricción fotométrica. Se entregan 100 sombras y, por escenario, 90 geometrías blancas, 40 rojas y 18 verdes. En las capas completas se incluyen áreas geodésicas y por celdas.

- `lights.parquet` conserva las filas elegidas. `selection.parquet` registra motivos de exclusión y la revisión de cota. `metrics.parquet` incluye las superficies, indicadores de calidad, tiempos y ruta por luz.
- `photometry.json` registra arcos originales hacia el faro, método de intensidad y alcances. Los NPZ de `radial/` guardan bordes de azimut saliente, color de cada rayo, paso y matriz de estados antes del recorte óptico. 0 corresponde a superficie no acuática, 1 a agua geométricamente visible, 2 a sombra, 3 a agua tras el horizonte y 4 a falta de evidencia.
- `manifest.json` incluye opciones, entorno, métricas y hashes de entradas y código. `tiles.json` asocia URL y SHA-256 a cada tesela e índice. `SHA256SUMS` cubre todos los ficheros del lote salvo el propio listado. Los tiempos y la fecha varían en una repetición.

| Artefacto | SHA-256 |
|---|---|
| Catálogo de entrada | `84d67360758a2318ec6c7301eb642753a5afda851f36e4cd1db0033b5879ff99` |
| Marlin de NGA | `25162ae961419782dc70720a55824086b48157171e5865615c6b4bb1e1676226` |
| `views.parquet` | `965972b403b9bafcf53c4ac14a772e56513374fd5c1b023341850c4754924de1` |
| `views.fgb` | `91d0eae3848f07ddc6ead63f3b8be8bcb2124e5badc29e79f53455062ef43b6e` |
| `views.pmtiles` | `d42018eedaed0d4c41ea30d63790c5e8d94967e547a16a336a5e0d95ebb6f2ac` |
| `tiles.json` | `82b47aa3da8f1e0552904db2176a9f73eb1d90d37e92d0a7b2610240ee688c2f` |
| `manifest.json` | `ea3555a1071f1f34ec9cac9bbb64335d547393644759ef318df4373cbe358e9b` |
| `SHA256SUMS` | `d260003b04feee12dd8d1e55ef9aacefc5e38091c60f5b18a85f257a887598a2` |
| `pilot/verification.json` | `4714b6c6fd820abfe04378b67b4b32c079e6a95d81c359c6b7247d6ca657a631` |
| Longships, matriz de referencia | `f45cf7eae8e3154e08cb11dea5be55d684b650b8d97f82a9186869670d8113b0` |

## Ejecución posterior al piloto inicial

La comprobación en una GPU L4 y la exportación internacional concluyeron después de esta prueba en CPU. Se conserva el relato del piloto para reproducir la secuencia de decisiones. Las métricas vigentes y las limitaciones del cálculo mundial figuran en la [auditoría de la oleada 2](audits/AUDIT_WAVE_2.md).
