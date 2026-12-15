# Oleada 2 · Relieve, luz y visibilidad

**Dictamen abierto.** Quedan validados el cálculo de las entradas admisibles y la integridad de los ficheros. Continúan sin acreditarse la cobertura completa, la actividad actual, el origen de cada cota y la visibilidad real en el mar. Ninguna salida debe usarse para navegación.

## Recuento con denominador fijo

La referencia contiene 15.329 grupos de estación, de los que 14.971 tienen coordenadas. Las dos capas se excluyen por estación. Sumar señales o polígonos sobreestimaría la cobertura.

| Medida | NGA y USCG | Geometría suplementaria de Wikidata |
|---|---:|---:|
| Candidatas de entrada | 11.088 | 3.745 |
| Enviadas a CUDA y con respuesta | 9.011 | 3.745 |
| Mallas sin celdas desconocidas | 8.433 | 2.893 |
| Estaciones con malla | 8.403 | 2.893 |
| Muestras radiales | 6.693.817.483 | 2.080.203.120 |
| Estaciones con área visible o línea de vista | 8.394 | 2.880 |
| Geometrías con sombra | 8.359 | 2.874 |
| Geometrías de todos los tipos | 41.396 | 12.513 |
| Lotes con vectores / recibos | 282 / 282 | 110 / 118 |
| Tiempo de trazado mediano / p95 en ms | 9,03 / 17,93 | 8,02 / 14,41 |
| Máximo error relativo de área | 0,1911 % | 0,1764 % |

1. De las 11.088 señales se excluyen antes del cálculo 2.077. Incluyen 1.272 casos de posible ayuda no costera o direccional, 168 alturas y 116 alcances ausentes o sospechosos. El resto se detalla en `world/report.json`. El filtro es deliberadamente conservador y también puede excluir torres en muelles y espigones.
2. De las 9.011 solicitadas, 544 no superan la cota local del DSM y 34 tienen sector irresuelto. Hay cinco mallas sin área iluminada. En cuatro casos adicionales, entre ellos Queensport, una restricción direccional impide inferir el arco y solo se conserva la sombra del terreno. Se regeneraron los cuatro lotes, las teselas y los cruces dependientes. El conflicto con el DSM puede deberse al propio edificio, a un datum distinto o a una coordenada inexacta. No se eleva la lámpara para conseguir un polígono.
3. Para 3.745 estaciones distintas sin malla, hay una altura focal P2923 utilizable. 840 presentan conflicto de cotas y 12 carecen de GLO-30 sobre tierra. Las 2.893 restantes incluyen 111 con una declaración P576. Son experimentos de línea de vista a cota declarada. Hay 2.258 con alcance P2929 y 2.253 con alguna geometría potencial en cada escenario. El color y los sectores quedan desconocidos. Ocho lotes conservan únicamente recibo y atribución porque carecen de superficies.
4. La unión deja 11.296 estaciones con geometría radial calculada y 4.033 sin ella. La capa hidrográfica por sí sola representa 8.403/15.329. Se conservan `light_id`, `station_id`, razón de exclusión y trabajo de cálculo.

## Contrastes y falsación

- En 100 luces del [piloto](../optics.md), los mismos mosaicos y 81.638.004 celdas, la L4 y la CPU coinciden en todas las categorías. Arranque en frío de 406,33 ms, media 15,23 y p95 20,21 ms por luz. Recibo en `data/processed/cuda/cuda-02.json`. El coste óptico total conciliado es 0,795883 USD, incluidos pilotos e intento fallido. El tiempo del kernel no incluye descargas, preparación ni vectorización.
- Se utilizaron 4.138 teselas únicas de [Copernicus GLO-30](https://doi.org/10.5270/ESA-c5d3d65). No hay discrepancias entre metadatos de teselas compartidas. Los 720 azimuts de base más límites exactos y el paso radial de 30 m no equivalen a resolución transversal constante. A 15 M hay unos 242 m entre rayos. La superficie a cota cero aproxima agua y puede incluir otras superficies. Observador a 5 m, radio efectivo con k = 0,13 y curvatura esférica sobre trayectorias WGS84. Las sombras geométricas se calculan antes del recorte por sector y fotometría.
- De las 8.433 mallas principales, 5.370 suponen emisión a 360° por falta de límites interpretables y 3.059 contienen arcos publicados. Las cuatro restantes conservan únicamente relieve. [Control ODbL](../../pipeline/sector_check.py) por código de Almirantazgo y distancia máxima de 200 m. Una carece de código, 1.511 sin pareja, ocho ambiguas y 43 incompatibles. En 1.496 parejas se compara color y presencia en 7.200 direcciones sobre la unión iluminada. El acuerdo medio es 93,93 %, con 934 coincidencias completas y 24,17 % al girar el control 180°. En 1.018 fichas que mencionan NGA es 94,67 % y en las 478 restantes 92,37 %. La falta de mención tampoco garantiza independencia. Los desacuerdos quedan en `odbl/sector_agreement.parquet`. Nada se transfiere al núcleo.
- La inversión nocturna de Allard usa 0,2 microlux y alcance nominal a visibilidad meteorológica de 10 M. Hay 3.323 alcances de color y 7.712 de fila. No se dispone de picos medidos junto a la duración del destello para justificar una segunda corrección Blondel-Rey. El laboratorio permite evaluar el caso rectangular por separado. En 20, 5 y 1 M se obtienen áreas para 8.424, 8.424 y 8.422 señales respectivamente. No hay inversiones del orden de áreas por color y luz.
- [Validación de fragmentos](../../pipeline/atlas_optics.py) a partir de peticiones, mallas, lotes y SHA-256. Se exigen identificadores únicos, conteo de rasgos por malla, control de integridad en PMTiles y error de área máximo de 0,2 % en geometría de referencia. La capa de visualización cuantiza y en algunos lotes ajusta precisión para evitar anillos inválidos. La referencia para medir es GeoParquet. No se midieron FPS ni se construyó interfaz.
- [NOAA GSOD](https://www.ncei.noaa.gov/data/global-summary-of-the-day/archive/) de 2015 a 2024 aporta 4.349 estaciones meteorológicas con al menos ocho años válidos. Hay observador a 10 km de 2.541 estaciones de faro, a 25 km de 6.566 y a 50 km de 10.640. La media diaria terrestre oculta cambios horarios. Ausencia de bandera de niebla puede indicar falta de reporte. Se mantiene por separado con las restricciones de origen. El oleaje se evalúa en la [capa costera](../coast.md). Ni la climatología moderna ni el terreno actual se imputan al siglo XIX.

## Extensiones y pruebas independientes

El coste de 0,795883 USD anterior corresponde al primer corte. La conciliación de todos los trabajos ópticos, con los complementos siguientes, asciende a **1,412091 USD**. Se verificaron 4.401 teselas distintas sin OSM y 4.420 incluyendo la capa separada ODbL. Se excluyen los dos índices de descarga del recuento.

- [SHOM y Väylävirasto](../../pipeline/hydro.py) aportan 170 fichas que superan filtros de tipo de torre, estado, geometría y señal. Las 125 francesas y 45 finlandesas tienen malla. Hay 79 señales con sectores explícitos y 91 modeladas omnidireccionales. Las 225 entradas de sector generan 871 objetos en 133.898.400 muestras. El máximo error relativo de área es 0,168 %. Esta versión puede coincidir con una luz de la instantánea principal. No se suma como cobertura nueva.
- [Señales complementarias](../../pipeline/components.py). De 1.323 luces adicionales se admiten 918 en CUDA. Se descartan 33 por cota y se obtienen 885 mallas con 643.753.694 muestras, 367 sectores y 3.821 geometrías. Entre las 884 con superficie visible, 94 son secundarias del catálogo y 790 corresponden a candidatas sin confirmar. La otra malla de una secundaria carece de superficie iluminada. No aumentan el recuento de estaciones.
- El suplemento ODbL obtuvo 367 mallas de 479 peticiones. Fallaron 108 por cota de origen y cuatro por falta de DEM. De las 367, 191 se vinculan a una estación y 176 son candidatas con identidad sin confirmar. Se generaron 1.771 objetos con 284.774.749 muestras. La licencia y la procedencia viajan en una rama separada.
- [Relieve condicionado a la cota](../../pipeline/relief.py) abarca los 3.675 lugares con coordenadas sin malla principal ni potencial. La GPU evaluó 17.569.405.440 celdas contando cada combinación de altura y punto. Hay 363 casos con línea de vista a cota declarada y 3.271 con escenarios únicamente. En 855 de las 3.634 rejillas no aparece agua a cota cero en 15 millas. No hay resultado para 27 orígenes por encima de todas las alturas y 14 sin DEM terrestre. El resultado es un umbral de visibilidad geométrica. No prueba la existencia de un emisor. Los controles comprueban monotonía en altura, bloqueo tras vacíos y equivalencia de cada umbral con el rayo escalar.
- [Contraste fotométrico](../../pipeline/photometric_audit.py) con 4.892 lámparas finlandesas. Se recuperan 4.744 programas publicados y 126 fijos. Se rechazan 22. Entre 2.419 pares comparables, el error absoluto del alcance de Allard tiene mediana de 0,431 millas y p90 de 3,166. En 1.218 no supera media milla. La aproximación rectangular a partir de la intensidad estacionaria en 1.540 destellos simples reproduce la intensidad eficaz dentro de un 5 % en 392 casos con a = 0,1 s y 1.079 con 0,2 s. Se mantienen ambos contrastes. [IALA R0204](https://www.iala.int/product/r0204/?download=true#page=4) distingue la respuesta para azul nocturno. Ni la forma temporal ni la intensidad de pico están verificadas para todas las lámparas. No se aplica Blondel–Rey de nuevo a intensidades eficaces inferidas de un alcance nominal.

Las 14.930 claves de estación anteriores a la revisión de códigos con algún cálculo de relieve incluyen escenarios hipotéticos. La cifra de estaciones con al menos una zona visible en la capa primaria sigue siendo 8.394. Ninguna prueba autoriza a llamar cuenca óptica real a una malla sin señal, cota o sector confirmado.

En el corte 0.5.2, 8.394 de las 14.744 estaciones representativas georreferenciadas presentan alguna superficie visible en la rama principal. El ajuste de prefijos y de Kurasaki afecta al denominador. Se conservaron las claves originales de los emisores y las mallas. En 8.197 estaciones hay programa y visibilidad en las tres condiciones en una misma luz. Las 269 parejas con códigos o etiquetas en conflicto permanecen sujetas a revisión, sin transferencia de mallas entre los miembros.

## Control de sectores y alcance en Estonia

El [contraste con el registro nacional](../estonia.md) verifica el cambio de 180° entre demora observada y azimut desde el faro. De 16 luces con sectores direccionales, 14 tienen límites interpretables en las dos fuentes. Coinciden 13 completas y una discrepa en 2°. Sin la rotación no coincide ninguna. Se comparan límites publicados, antes de la oclusión por terreno. La inversión de Allard a diez millas de visibilidad da un error absoluto mediano de 0,181 millas en 97 sectores de torres con intensidad requerida en el XML. El percentil 90 llega a 3,158 millas. El contraste no acredita intensidad medida en servicio.

## Relieve de las listas francesas en 0.5.6

La [verificación de F-LAN](../census_optics.md) cubre 703 observaciones en 387 mallas distintas. Sus 770 geometrías conservan identificadores propios y se excluyen del denominador mundial. Las pruebas de igualdad GeoParquet y FlatGeobuf, de área por celdas y de lectura de PMTiles se aplican por separado. La geometría combina alturas y alcances de inventario con relieve actual. Carece de validación de exposición histórica.
