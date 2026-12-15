# Pharos Atlas

[Carta mundial en GitHub Pages](https://aleetreny.github.io/pharos-atlas/) · [Noss Head](https://aleetreny.github.io/pharos-atlas/#light=wd%3AQ17567439) · [Fuentes y licencias](data/credits.txt)

Esta edición de la carta de Alejandro Treny reúne luces costeras y lacustres, faros históricos y ayudas mayores. Las costas y la rotulación se inspiran en el grabado de J. & A. Walker. La posición y el estado de una luz pueden haber cambiado. **No sirve para navegar.**

## Abrir una copia local

El visor solo necesita archivos estáticos. Desde la raíz del repositorio se puede servir con `python3 -m http.server 8766 --directory web --bind 127.0.0.1` y abrir [localhost](http://127.0.0.1:8766/). Los módulos y las peticiones de datos requieren HTTP. Las fotos se solicitan a Wikimedia Commons al abrirlas.

Se puede acercar y desplazar la carta, buscar un nombre, seleccionar un faro y compartir su enlace. El sonido está habilitado al inicio y necesita una interacción del visitante para empezar. Las notas interpretan los destellos y las señales de niebla se sintetizan aparte. En las fichas con alcance, el selector compara visibilidades atmosféricas de 20, 5 y 1 millas náuticas. La cifra corresponde al alcance luminoso. El agua coloreada también tiene en cuenta los sectores y el relieve.

## Edición mundial del 15 de diciembre de 2026

De las 14.744 estaciones cartografiables de PharosGlobal 0.5.6, esta edición incluye 14.612 en 173 países y territorios identificados. El recuento incluye 36 estaciones sin país asignado. Se retiraron 132 entradas ajenas a la selección marítima, como luces de aviación y edificios auxiliares. Las coincidencias de posición no garantizan identidad. La carta selecciona una señal por estación, conserva los estados de incertidumbre y no certifica la vigencia operativa.

| En la carta | Estaciones |
| --- | ---: |
| Ciclo reproducible, incluidas 743 luces fijas | 11.084 |
| Altura de torre | 9.559 |
| Agua visible modelada en las tres condiciones | 7.466 |
| Foto con atribución, entre ellas 671 complementarias | 3.185 |
| Contorno trazado en fotografía | 503 |
| Señal de niebla con tiempos documentados | 328 |
| Primer encendido documentado | 210 |

Los [recuentos](data/counts.json) se generan al exportar. Los datos proceden del [corte 0.5.6](../docs/FRONTEND_DATA_CONTRACT.md) y del [complemento documental](../research/atlas_extra.md). El exportador trabaja con estaciones de recuento, la clave exacta de cada estación y la misma luz para señal y geometría. Deja en blanco los conflictos de identidad y los sectores dudosos. Algunas duraciones son aproximaciones identificadas. Las alturas de las torres se distinguen del plano focal. Las siluetas se escalan por su anclaje original junto a una figura de 1,75 m. Un dibujo esquemático representa la forma conocida y los detalles de la linterna son ilustrativos.

El buscador incluye 16.578 variantes en distintos idiomas para 7.541 estaciones, tomadas de las etiquetas del mismo identificador de Wikidata. También admite combinar nombre y país. Las etiquetas adicionales de [labels.json](tools/labels.json) proceden del servicio de entidades de Wikidata, propiedad `labels` de `wbgetentities`, consultada el 15 de diciembre de 2026 bajo CC0. La selección excluye las capas restringidas y de OpenStreetMap. La revisión automatizada y por IA no constituye una certificación humana. No se publican estimaciones causales ni la base de investigación.

## Formato y reconstrucción

- `data/lights.json` contiene el índice de arranque. Cada registro proporciona `i` (station_id), `n` (nombre), `x/y` (longitud y latitud), `c` (país cuando se conoce) y `j` (grupo de fichas). El objeto opcional `a` describe la luz. Los milisegundos positivos y negativos representan luz y oscuridad, o máxima intensidad y fondo en las luces combinadas.
- `data/details/{j}.json` se indexa por `i`. Cuando hay `v`, el archivo `data/reach/{v-1}.json` contiene anillos por código de color y visibilidad. Cada anillo usa pares de diferencias enteras en unidades de 1/5000 de grado. Las áreas se calculan antes de simplificar los polígonos.
- `coast-0.bin`, `coast-1.bin` y `coast/*.bin` son derivados de GSHHG 2.3.7. La versión más detallada se divide en celdas de 10° que enumera `tiles.json`. Las orillas se recortan por separado de los rellenos para evitar costuras.
- Cada fotografía y contorno conserva autor, fuente y licencia. [Créditos de imágenes](data/image-credits.json) incluye las modificaciones y los metadatos por archivo. Los [avisos de atribución](data/credits.txt) y las licencias deben acompañar a la carta.

El repositorio contiene el resultado optimizado. Para regenerarlo hacen falta los dos catálogos locales en `data/processed/{release,atlas_extra}`, el archivo de costas local y Python con DuckDB, GeoPandas, NumPy, Pyogrio y Shapely. Ejecutar desde la raíz en el entorno científico del proyecto.

```sh
mkdir -p _local/world
unzip -qn data/raw/coast/gshhg-shp-2.3.7.zip 'GSHHS_shp/*' -d _local/world
python web/tools/coast.py --gshhg _local/world --out web/data
cp web/tools/coast.py web/data/licenses/coast.py.txt
python web/tools/water.py --out _local/world/water.json
python web/tools/build_atlas.py --water _local/world/water.json --out web/data
python web/tools/check_atlas.py
```

La última orden solo requiere Python estándar. Comprueba las claves, todos los ciclos y contornos, enlaces a los créditos, los tres escenarios y todas las celdas de costa. No descarga imágenes ni lanza trabajos en la nube.

Para comprobar los recorridos de usuario, ejecutar `node web/tools/check_browser.mjs` con `playwright-core`, Chromium y WebKit disponibles. La prueba local intercepta las peticiones sin levantar un servidor. Para probar la publicación, usar `node web/tools/check_browser.mjs https://aleetreny.github.io/pharos-atlas/`. Incluye selección con ratón y toque, búsqueda por país y nombres locales, comparación de altura, visibilidad, sonido, recuperación de un enlace mal formado y recarga de una ficha. El teléfono se simula en WebKit.

## Fluidez de la carta

El índice de luces, la costa mundial, los módulos y las fuentes se descargan en paralelo. El papel y la tinta se dibujan por separado. El mismo grabado se mantiene durante el movimiento y al detenerse, sin esperar una segunda pasada. La costa y el recorte del agua comparten una proyección con margen para reutilizarla en desplazamientos cortos. La resolución de cada capa se ajusta al tamaño de pantalla y a la densidad de píxeles. En pantallas grandes de alta densidad el trazo puede verse algo más suave.

El primer gesto de acercamiento inicia la descarga regional. Los viajes anticipan las celdas de destino. Hay hasta cuatro transferencias de detalle en paralelo y una caché de 24 celdas con expulsión por antigüedad. Un trabajador decodifica los datos regionales y locales. Si falla, el hilo principal recupera la geometría. Con ahorro de datos indicado por el navegador se evitan las precargas por cursor y por proximidad al siguiente nivel de zoom. Las luces conservan su reloj y el audio sigue hasta seis faros a la vez.

Con las mismas dependencias que la prueba de navegación, ejecutar desde la raíz en un entorno de 60 Hz.

```sh
STRICT=1 node web/tools/benchmark.mjs
STRICT=1 ENGINE=webkit PHONE=1 node web/tools/benchmark.mjs
STRICT=1 TARGET=https://aleetreny.github.io/pharos-atlas/ node web/tools/benchmark.mjs
```

La prueba reproduce seis recorridos con el audio activo y comprueba que la cámara responde. Exige que al menos el 95 % de los intervalos de `requestAnimationFrame` duren 20 ms o menos **en cada recorrido**. El JSON incluye los fps medios, percentiles, retrasos y el máximo de los 24 intervalos posteriores. Para comparar versiones locales, apuntar `WEB_DIR` a otra copia de `web/` y mantener iguales `FRAMES`, `WIDTH`, `HEIGHT` y `DPR`. Ejecutar las pruebas de una en una. Miden la cadencia del navegador con gestos simulados. La latencia física de la pantalla y de los altavoces requiere una prueba en el dispositivo.

Para medir la carga de gráficos, ejecutar por separado estas pruebas de cinco aperturas con contextos de navegador nuevos.

```sh
STRICT=1 N=5 node web/tools/latency.mjs
STRICT=1 N=5 ENGINE=webkit PHONE=1 node web/tools/latency.mjs
N=3 TARGET=https://aleetreny.github.io/pharos-atlas/ node web/tools/latency.mjs
```

Cada línea JSON recoge la apertura y ocho cambios de cámara. `firstMs` mide hasta el primer dibujo, `fullMs` hasta disponer del detalle visible y `tailMs` la diferencia. Los seis movimientos `cached` usan datos disponibles. `region` espera la costa regional y `tile` exige la celda escocesa 17-14. Las descargas especulativas que aún no intervienen en la imagen se excluyen de la espera visible. El modo estricto exige un único fotograma para cada movimiento en memoria y ninguna segunda pasada al abrir. Para comparar con la versión anterior, usar `WEB_DIR` sin `STRICT`. Los tiempos locales incluyen la entrega de los archivos por Playwright. En Pages influyen también la conexión y la caché de la red de distribución.

## Despliegue

Con los cambios confirmados en `main`, `python web/tools/pages.py` construye y comprueba un árbol estático con un índice Git temporal. Tras subir `main`, `python web/tools/pages.py --push` lo publica en la raíz de la rama `gh-pages`, conservando su historial. Solo se copian el HTML, JS, estilos, tipografías, datos públicos y `.nojekyll`. Pages debe estar configurado para servir esa raíz. Comprobar el sitio público y una ficha tras cada publicación.
