# Pharos Atlas

[Carta mundial en GitHub Pages](https://aleetreny.github.io/pharos-atlas/) · [Noss Head](https://aleetreny.github.io/pharos-atlas/#light=wd%3AQ17567439) · [Dataset en Zenodo](https://doi.org/10.5281/zenodo.25259968) · [Cómo citar](../README.md#cómo-citar) · [Fuentes y licencias](data/credits.txt)

Esta edición de la carta de Alejandro Treny reúne luces costeras y lacustres, faros históricos y ayudas mayores. Las costas y la rotulación se inspiran en el grabado de J. & A. Walker. La posición y el estado de una luz pueden haber cambiado. **No sirve para navegar.**

## Abrir una copia local

El visor solo necesita archivos estáticos. Desde la raíz del repositorio se puede servir con `python3 -m http.server 8766 --directory web --bind 127.0.0.1` y abrir [localhost](http://127.0.0.1:8766/). Los módulos y las peticiones de datos requieren HTTP. Las fotos se solicitan a Wikimedia Commons y Online List of Lights al desplegar el apartado de imágenes.

Se puede acercar y desplazar la carta, buscar un nombre, seleccionar un faro y compartir su enlace. El sonido está habilitado al inicio y necesita una interacción del visitante para empezar. Las notas interpretan los destellos y las señales de niebla se sintetizan aparte. En las fichas con alcance, el selector compara visibilidades atmosféricas de 20, 5 y 1 millas náuticas. La cifra corresponde al alcance luminoso. El agua coloreada también tiene en cuenta los sectores y el relieve.

## Dos láminas sobre la carta

**Towers** abre el comparador de 9.559 estructuras. La tira inferior permite saltar a cualquier altura. La figura de 1,75 m y las torres comparten la escala. Se puede recorrer la fila con las flechas y pulsar Intro para viajar a un faro. En pantalla táctil, el primer toque selecciona la torre y el segundo abre su ficha.

En la misma ventana, **The lens** compara una llama desnuda, los anillos centrales y la lente de Fresnel completa. El trazado de los rayos es esquemático. Debajo se ven los nueve órdenes a la misma escala junto a una persona de 1,75 m. Al pulsar una lente o recorrerlas con las flechas aparecen su distancia focal y su altura. «View lights» abre las estaciones asociadas en grupos de doce con búsqueda por nombre o país en las listas largas. Al pie se pueden desplegar 18 cambios de lente fechados y las fuentes.

Para explorar las fichas, [Stiff](https://aleetreny.github.io/pharos-atlas/#light=wd%3AQ1093147) reúne las observaciones de niebla, mar y costa. En [Point Amour](https://aleetreny.github.io/pharos-atlas/#light=wd%3AQ3378335) se puede variar la cota de la luz y observar la sombra del terreno. Las láminas, fotografías y datos complementarios se solicitan al abrir cada vista.

## Edición mundial del 15 de diciembre de 2026

De las 14.744 estaciones cartografiables de PharosGlobal 0.5.6, esta edición incluye 14.612 en 173 países y territorios identificados. El recuento incluye 36 estaciones sin país asignado. Se retiraron 132 entradas ajenas a la selección marítima, como luces de aviación y edificios auxiliares. Las coincidencias de posición no garantizan identidad. La carta selecciona una señal por estación, conserva los estados de incertidumbre y no certifica la vigencia operativa.

| En la carta | Estaciones |
| --- | ---: |
| Ciclo reproducible, incluidas 743 luces fijas | 11.084 |
| Altura de torre | 9.559 |
| Agua visible modelada en las tres condiciones | 7.466 |
| Oleaje regional | 12.678 |
| Informes de niebla en una estación cercana | 6.129 |
| Serie de distancias al agua por satélite | 6.043 |
| Comparación del ritmo con los demás faros | 5.994 |
| Visibilidad según la cota en tierra | 2.596 |
| Orden de lente enlazado a la lámina de Fresnel | 1.720 |
| Cronología o detalles de la construcción | 734 |
| Fichas con al menos una imagen | 6.120 |
| Fichas con fotografía, excluido el archivo por sí solo | 5.856 |
| Fotografías de exterior y de contexto de Commons | 4.267 |
| Fotografías de Online List of Lights (OLL) | 2.375 |
| Imágenes de archivo, incluidas ilustraciones | 283 |
| Fichas con enlace a otra colección externa | 969 |
| Contorno trazado en fotografía | 503 |
| Señal de niebla con tiempos documentados | 328 |
| Primer encendido documentado | 210 |

Los [recuentos](data/counts.json) se generan al exportar. Los datos proceden del [corte 0.5.6](../docs/FRONTEND_DATA_CONTRACT.md) y del [complemento documental](../research/atlas_extra.md). El exportador trabaja con estaciones de recuento, la clave exacta de cada estación y la misma luz para señal y geometría. Deja en blanco los conflictos de identidad y los sectores dudosos. Algunas duraciones son aproximaciones identificadas. Las alturas de las torres se distinguen del plano focal. Las siluetas se escalan por su anclaje original junto a una figura de 1,75 m. Un dibujo esquemático representa la forma conocida y los detalles de la linterna son ilustrativos.

El buscador incluye 16.578 variantes en distintos idiomas para 7.541 estaciones, tomadas de las etiquetas del mismo identificador de Wikidata. También admite combinar nombre y país. Las etiquetas adicionales de [labels.json](tools/labels.json) proceden del servicio de entidades de Wikidata, propiedad `labels` de `wbgetentities`, consultada el 15 de diciembre de 2026 bajo CC0. La selección excluye las capas restringidas y de OpenStreetMap. La revisión automatizada y por IA no constituye una certificación humana. No se publican estimaciones causales ni la base de investigación.

## Cómo interpretar la ficha

Las [ampliaciones](data/extra/extra.json) contienen datos de 14.340 estaciones. Cada apartado exige evidencia propia. Un apartado ausente indica que falta una observación utilizable.

- **Lámina ilustrada.** El atlas dispone de 503 perfiles trazados sobre una foto, 7.165 esquemas con altura conocida y 1.870 esquemas sin escala. En 1.891 casos solo se dibuja la medida. La persona de 1,75 m usa la misma escala vertical que la torre cuando se conoce la altura. El ancho y los remates esquemáticos son orientativos. Las otras 3.183 fichas incluyen una rosa de los vientos en «The site» con la dirección del vecino más cercano a más de 0,05 millas náuticas.
- **Franjas horizontales.** La [revisión visual por IA](tools/band_review.csv) de 569 miniaturas permitió dibujar la distribución aproximada de las franjas en 102 fichas. Ocho señalan una discrepancia con la descripción original. Cada decisión guardada depende de la estación y de la huella de la foto. En otras 673 fichas el [lector de descripciones](tools/daymarks.py) usa el singular o un número explícito. Cuando solo se conocen los colores, «The tower» ofrece un detalle recortado de la pintura (774 fichas). El comparador solo dibuja franjas cuando conoce el número y dispone de espacio para distinguirlas.
- **Imágenes.** Las 4.550 imágenes de Commons incluyen 2.514 de la selección principal. La [ampliación fotográfica](../research/photography.md) enlaza directamente 2.375 fotografías de OLL. Hay 805 fichas con ambas fuentes. Cuando hay dos vistas, el apartado conserva los créditos de cada una y coloca la histórica en segundo lugar. Ejemplos en [Sancti Petri](https://aleetreny.github.io/pharos-atlas/#light=nga%3A113-4060) y [La Farola de Málaga](https://aleetreny.github.io/pharos-atlas/#light=wd%3AQ5669119). La identificación puede fallar y el aspecto puede haber cambiado. Los 969 enlaces a colecciones y las 6.780 búsquedas restantes por código del Almirantazgo se excluyen del recuento. Las aportaciones voluntarias se tramitan en Wikimedia Commons.
- **Ritmo.** De los 5.994 ciclos comparables, 632 aparecen una sola vez y los demás forman 421 grupos. El recuento local usa un radio de 25 km, unas 13,5 millas náuticas. Hay 1.880 estaciones sin vecinos comparables. «Told apart» alinea el primer destello de hasta tres vecinos y la propia luz en una escala temporal común. La reproducción es ilustrativa. La coincidencia compara las duraciones de luz y oscuridad desde cualquier fase del ciclo. Las coincidencias mundiales se despliegan por distancia, primero tres y luego de doce en doce.
- **Niebla y oleaje.** Los partes terrestres de NOAA GSOD cubren 2015–2024 y proceden de una estación a 25 km como máximo. Si no hay ningún parte positivo, se omite el apartado. El oleaje corresponde a la altura significativa regional de NOAA GFS-Wave a las 00 UTC de 2022–2025. La celda puede estar hasta a 40 km. Ni el abrigo local ni los picos entre observaciones quedan resueltos.
- **Línea de agua.** Cada distancia anual procede de la clasificación de agua sobre imágenes Sentinel-2 de 10 m, de 2017 a 2025. Se conservan los huecos. Los 27 indicios de acercamiento requieren contraste adicional. Las mareas, la resolución y la ubicación de la torre afectan a la lectura. Esta serie no mide el retroceso de un acantilado ni el riesgo estructural. Véase el [método costero](../research/coast.md).
- **Relieve.** En las fichas sin polígono luminoso y con umbrales disponibles, se puede variar la cota absoluta en tierra. El observador en el mar permanece a 5 m. Los porcentajes proceden de 720 radios con muestras cada 30 m, hasta 15 millas náuticas. El dibujo se reduce a 240 rumbos y 92 anillos. Es visibilidad geométrica y no acredita que una luz estuviese encendida.
- **Historia.** Las fechas de construcción, primer encendido, primera aparición en un censo y cambio de óptica se muestran por separado. Las referencias a una lente pueden corresponder a una instalación histórica.

## Formato y reconstrucción

- `data/lights.json` contiene el índice de arranque. Cada registro proporciona `i` (station_id), `n` (nombre), `x/y` (longitud y latitud), `c` (país cuando se conoce) y `j` (grupo de fichas). El objeto opcional `a` describe la luz. Los milisegundos positivos y negativos representan luz y oscuridad, o máxima intensidad y fondo en las luces combinadas.
- `data/details/{j}.json` se indexa por `i`. Cuando hay `v`, el archivo `data/reach/{v-1}.json` contiene anillos por código de color y visibilidad. Cada anillo usa pares de diferencias enteras en unidades de 1/5000 de grado. Las áreas se calculan antes de simplificar los polígonos.
- `data/extra/cards/{j}.json` y `data/extra/relief/{j}.json` usan las mismas claves. Las láminas consultan `data/extra/towers.json` y `data/extra/lenses.json` por separado.
- `coast-0.bin`, `coast-1.bin` y `coast/*.bin` son derivados de GSHHG 2.3.7. La versión más detallada se divide en celdas de 10° que enumera `tiles.json`. Las orillas se recortan por separado de los rellenos para evitar costuras.
- [Créditos de Commons](data/image-credits.json) conserva las licencias y modificaciones por archivo. La clave opcional `oll` de la ficha contiene el número del Almirantazgo (`code`), identificador del registro (`id`) y nombre del JPEG (`file`). `named` indica un enlace revisado por nombre y posición. La imagen sigue alojada en OLL bajo sus [propias condiciones](https://listoflights.org/site/imprint). Mantener la atribución visible también en la ampliación y conservar los [avisos](data/credits.txt).

El repositorio contiene el resultado optimizado. Para regenerarlo hacen falta los catálogos locales en `data/processed/{release,atlas_extra,album,album_local,photography,oll}`, los archivos meteorológicos en `data/raw/gsod`, el archivo de costas local y Python con DuckDB, GeoPandas, NumPy, pandas, Pyogrio, PyProj, requests, SciPy y Shapely. Ejecutar desde la raíz en el entorno científico del proyecto.

```sh
mkdir -p _local/world
unzip -qn data/raw/coast/gshhg-shp-2.3.7.zip 'GSHHS_shp/*' -d _local/world
python web/tools/coast.py --gshhg _local/world --out web/data
cp web/tools/coast.py web/data/licenses/coast.py.txt
python web/tools/water.py --out _local/world/water.json
python -m pipeline.photography.publish
# El cruce usa los índices y recibos locales de OLL. Para la primera adquisición, véase research/photography.md.
python -m pipeline.photography.oll
python web/tools/build_atlas.py --water _local/world/water.json --out web/data
python web/tools/enrich.py
python web/tools/check_atlas.py
python web/tools/check_enrichment.py
```

Las dos verificaciones solo requieren Python estándar. Comprueban las claves, todos los ciclos y contornos, enlaces a los créditos, los tres escenarios, todas las celdas de costa, las series de cada ficha, las alturas ordenadas y las correspondencias de las lentes. No descargan imágenes ni lanzan trabajos en la nube.

El icono de pestaña parte de `icons/beacon.svg`. Con Chromium y `playwright-core`, `node web/tools/icons.mjs` regenera los PNG y el ICO.

Con Chromium y `playwright-core`, `node web/tools/check_sheets.mjs` construye las 14.612 fichas y comprueba sus campos, referencias y enlaces de comparación. Decodifica todas las rejillas de relieve y comprueba que montar la ficha no inicia ninguna descarga de imágenes.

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
