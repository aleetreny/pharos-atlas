# Oleada 0 · Fuentes, costes y decisiones de validación

Corte de trabajo del 15 de diciembre de 2026. Inventario abierto. Una URL localizada no garantiza permiso de redistribución ni cobertura. Los ficheros con sufijo `.meta.json` junto a la descarga contienen consulta, fecha UTC, tamaño y SHA-256. Las cifras del encargo son hipótesis de cobertura que se contrastan con la versión descargada.

## Comprobaciones que cambian el análisis

- [NGA](https://msi.nga.mil/Publications/NGALOL) comunicó mantenimiento (503), también en el [PDF oficial](https://msi.nga.mil/api/publications/download?key=16694312%2FSFH00000%2FNIMA_LOL%2FPub114%2FPub114bk.pdf&type=download). La [semilla oficial de Marlin](https://github.com/ngageoint/marlin-android/blob/46a8bb640f5275073bcf34bb700e92c1e2d2098c/app/src/main/assets/lights.json) contiene las siete publicaciones, 42 994 filas de señales, con avisos hasta la semana 34 de 2022, salvo el volumen 110 que llega a la semana 1 de 2022. Su [diccionario](https://github.com/ngageoint/marlin/blob/main/data/NGA%20List%20of%20Lights.md) distingue números nacionales e internacionales y características múltiples. Hay repeticiones incluso por clave compuesta. Se conserva el índice de fila y la bandera de borrado. La fuente no acredita actividad actual.
- [NAVCEN MSI](https://navcen.uscg.gov/msi) enlaza 61 fragmentos GeoJSON con los volúmenes 1 a 7. Se usan esas 57 928 filas en lugar de asumir un suministro XML vigente. El [índice semanal](https://www.navcen.uscg.gov/weekly-light-lists) consultado solo enlaza cambios PDF. Se retienen unidades y claves para investigar repeticiones.
- [Wikidata](https://query.wikidata.org/) da 9 831 instancias directas y 10 093 con subclases. Consulta por propiedad y suma de conjuntos disjuntos para evitar multiplicación de filas. Separar fecha de creación, comisión, construcción física y primera luz comprobada. [Overpass](https://wiki.openstreetmap.org/wiki/Overpass_API) aporta 15 488 objetos de torre, 30 014 de luz mayor/menor, 63 159 con carácter y 11 983 con primer sector. Se solapan. [ODbL](https://www.openstreetmap.org/copyright) en directorio independiente, incluidos todos los enlaces derivados.
- [Commons](https://commons.wikimedia.org/wiki/Commons:Machine-readable_data) puede carecer de metadatos fiables. Guardar autor, página, versión del archivo, crédito, enlace de licencia y restricciones. Una selección automática no acredita derechos ni procedencia de una foto. [SigLIP 2](https://huggingface.co/google/siglip2-so400m-patch14-384), [DINOv2](https://huggingface.co/facebook/dinov2-large) y [Qwen2.5-VL](https://huggingface.co/Qwen/Qwen2.5-VL-7B-Instruct) necesitan contrastes específicos por tarea. Congelar versiones y separar torres y duplicados entre validación e índice.
- El [proyecto de Cambridge](https://www.keynesfund.econ.cam.ac.uk/projects/jhvd) y la [replicación de Hotham](https://doi.org/10.5281/zenodo.23674178) obligan a distinguir conteos, menciones y riesgo por travesía. La [página actual del autor](https://tristanhotham.com/data/did-lighthouses-work/) anuncia otra ventana. Se fija la edición de octubre por DOI y comprobaciones de integridad. Las menciones de Wikipedia solo sirven para replicar el diagnóstico. No se ha acreditado primacía mundial.
- [IALA R0110](https://www.iala.int/product/r0110/) especifica los ritmos. [Intensidad efectiva](https://www.iala.int/wiki/dictionary/index.php/Effective_Intensity) y [Blondel-Rey](https://www.iala.int/wiki/dictionary/index.php/Blondel-Rey_Law) requieren distinguir picos de una intensidad efectiva ya implícita en el alcance nominal. Los rumbos de publicación se leen desde el observador. Una marca RACON responde al radar y se mantiene separada del sonido.
- [Copernicus GLO-30](https://registry.opendata.aws/copernicus-dem/) representa superficie actual. No reconstruye por sí solo puertos históricos. [Comparación de métodos de línea de costa](https://www.nature.com/articles/s43247-023-01001-2) y [CoastSat](https://coastsat.wrl.unsw.edu.au/) motivan separar línea húmeda, borde de acantilado y posición de torre. Registrar relocalizaciones y estimar incertidumbre y marea antes de publicar tasas.

## Inventario complementario que requiere verificación por registro

| Cobertura | Fuente y función |
|---|---|
| Mundial | [ARLHS](https://wlol.arlhs.com/), [Rowlett](https://www.ibiblio.org/lighthouse/), [List of Lights](https://www.listoflights.org/). Referencias cruzadas y estado histórico. No asumir licencia abierta para textos o fotos |
| Gran Bretaña e Irlanda | [LAN](https://doi.org/10.1016/j.dib.2020.105991), [Trinity House](https://www.trinityhouse.co.uk/lighthouses-and-lightvessels), [NLB](https://www.nlb.org.uk/lighthouses/), [Irish Lights](https://www.irishlights.ie/). Verificar cota temporal y cambios de torre |
| Francia y España | [F-LAN](https://doi.org/10.1016/j.dib.2021.106980), [Mérimée](https://pop.culture.gouv.fr/), [red española](https://doi.org/10.33231/j.ihe.2024.05.001), [Puertos](https://www.puertos.es/), [BNE](https://bdh.bne.es/). Distinguir plan aprobado de obra encendida |
| Norteamérica | [NPS](https://www.nps.gov/subjects/maritimeheritage/lighthouses.htm), [USLHS](https://uslhs.org/node/1427), [guardacostas canadienses](https://www.notmar.gc.ca/). Fechas, ópticas, órdenes y torres |
| Otras redes | [AMSA](https://www.amsa.gov.au/), [Japan Coast Guard](https://www.kaiho.mlit.go.jp/), [Kystverket](https://www.kystverket.no/), [Sjöfartsverket](https://www.sjofartsverket.se/), [WSV](https://www.wsv.de/), [Marina Militare](https://www.marina.difesa.it/), [Hellenic Navy](https://hellenicnavy.gr/), [Directemar](https://www.directemar.cl/), [SHN](https://www.hidro.gov.ar/). Puntos de partida institucionales |
| Siniestros y lentes | [The National Archives](https://www.nationalarchives.gov.uk/help-with-your-research/research-guides/merchant-navy-ships-wrecked-or-sunk/), [Internet Archive](https://archive.org/), [HathiTrust](https://catalog.hathitrust.org/), [Gallica](https://gallica.bnf.fr/). Board of Trade, USLSS, US Light-House Board, Statistique des naufrages y États des phares. Revisar período, edición y campos visibles, no extrapolar desde el título |

## Criterios de los cuatro pilotos

1. Revisar 100 páginas tabulares primarias de tres series. Medir por separado celdas contra transcripción independiente (>95 %), subtotales impresos y presencia conjunta de hora/luz, tiempo, causa y localidad (>75 %). Dos errores opuestos pueden conservar la suma.
2. Cien estaciones en Cornualles, Bretaña y Galicia. Cronometrar CUDA por separado de lectura y exportación (<50 ms/faro). Medir sombras a 15 millas, sectores y geometría válida. El mar sin cobertura DEM identificada queda desconocido.
3. Medir F1 de faro frente a ayudas menores (≥0,92) sobre etiquetas externas al entrenamiento, con estratos por región y fuentes. Evaluar la vinculación por separado. Para P571 exigir ubicación y fecha histórica defendible y documentar denominador y descartes.
4. Quinientos pares de texto y foto, 100 revisiones para piloto y 500 para cierre. F1 ≥0,90 por atributo básico, incertidumbre por región y control de monocromía. No inferir colores a partir de imágenes antiguas sin información cromática.

## Presupuesto

Según las [tarifas publicadas](https://modal.com/pricing), estimar GPU, CPU, memoria, arranque y transferencia antes de lanzar. Las reservas del [registro](../../pipeline/MODAL_BUDGET_LEDGER.md) cuentan contra el tope hasta conciliarlas por aplicación con el [informe horario](https://modal.com/docs/cli/latest/billing). Los pilotos tienen tope individual inferior a un dólar. Conservar $3 de margen y bloquear GPU desde $32. No alterar límites de cuenta compartidos.

## Resolución de los pilotos

| Piloto | Evidencia | Decisión |
|---|---|---|
| [OCR](AUDIT_WAVE_4.md) | 257/270 subtotales frente al consenso en 30 páginas mensuales ya utilizadas en evaluación. El primer lector congelado obtuvo 255/270. Solo 13 de 38 pasajes preseleccionados aportan episodio individual, ejercicio, régimen explícito de luz y visibilidad | No se acredita el umbral conjunto en tres series ni cobertura de covariables del 75 % |
| [CUDA](AUDIT_WAVE_2.md) | 100 luces, 81.638.004 celdas concordantes entre CPU y GPU y p95 de 20,21 ms. En el piloto, el 25,04 % del agua elegible hasta 15 millas quedó en sombra | Apto para cálculo en entradas válidas. La visibilidad histórica necesita configuración y relieve de época |
| [Identidad y fechas](AUDIT_WAVE_1.md) | F1 de admisión 0,986 nacional, 0,913 en el contraste OSM y 0,705 al trasladar el criterio a otra mezcla de ayudas. P571 discrepa en 16/89 crónicas comparables | No se acredita F1 mundial de 0,92. LAN y F-LAN no aportan encendido exacto para todos los casos |
| [Texto y foto](AUDIT_WAVE_3.md) | 500 parejas. En 200 textos adicionales, la política léxica supera 0,90 en los tres atributos agregados. El VLM sobre la foto da F1 de material 0,230 en una reserva distinta | Mantener el color documental y restringir la salida visual. Falta validación humana |

Una consulta a la [API de NGA](https://msi.nga.mil/api/publications/ngalol?output=json) a las 05:04 UTC del 15 de diciembre volvió a dar HTTP 503. Un nuevo intento a las 06:06 UTC obtuvo el mismo resultado. Los comprobantes locales son `data/raw/nga/bulletins/final_check.json` y `data/raw/nga/bulletins/availability_050.json`. La [WLOL](https://wlol.arlhs.com/) declara 15.579 registros en 235 áreas de indicativos y requiere permiso escrito incluso para uso no comercial. Su unidad de recuento difiere de la estación y de la luz. No se incorporó esa base. El [balance final](FINAL_COMPLETENESS_AUDIT.md) distingue la facturación bruta de las reservas.

## Ampliación para el corte 0.5.0

El [control de encendidos](../episodes.md) incorpora las listas históricas de Ponts et Chaussées, expedientes de DIRM NAMO, registros taiwaneses, las series del [Northern Lighthouse Commission](https://catalogue.nrscotland.gov.uk/nrsonlinecatalogue/details.aspx?reference=NLC) y testimonios de [Nueva Zelanda y Canadá](../crownlights.md). Se suman [planes de conservación y registros patrimoniales de Australia](../auslights.md) y [escaneos federales estadounidenses, NPS y Guardia Costera](../usdates.md). Los derechos y las transcripciones se contrastan por elemento. El control de pérdidas distingue el SHOM directo de sus réplicas.

Para contrastar la carencia de tráfico y visibilidad se localizaron [CLIWOC 2.1](https://doi.org/10.1594/PANGAEA.743343) y [partes de ICOADS](https://gdex.ucar.edu/datasets/d548000/). Los índices de PANGAEA y NCEI no se usaron para una descarga automatizada de ficheros mensuales. La distribución por [tres archivos históricos de NCAR](https://gdex.ucar.edu/datasets/d548000/filelist/2) permitió procesar todos los meses de 1800 a 1913 sin sumar dos veces bitácoras que pudieran estar en ambas colecciones. [Resultado y controles](../shiplogs.md). El trabajo de esta ampliación se realizó en CPU local.

## Ampliación para el corte 0.5.1

La [revisión de Japón](../japan.md) incorpora la [guía nacional de ayudas a la navegación](https://www.kaiho.mlit.go.jp/soshiki/koutsuu/kikaku/kourohyousikipanfu.pdf#page=10), otro folleto de contraste y fichas de distrito de la Japan Coast Guard. Se verificaron los 16 documentos del [inventario](../validation/jcg_sources.csv), incluidas las condiciones de uso. Se separaron las fechas de encendido de una torre y las del primer servicio. Este material histórico deja pendiente el acceso a la lista hidrográfica japonesa completa.

Los intentos de lectura de la API de NGA a las 06:06 y las 07:39 UTC dieron HTTP 503. Se conservan las respuestas en `data/raw/nga/bulletins/availability_050.json` y `availability_053.json`. La consulta no cambió el inventario de vigencias ni el presupuesto de Modal.

## Ampliación del corte 0.5.3

Se descargaron [seis fuentes de balizamiento](../holdout_aids.md) de Estonia, Islandia, Letonia y Nueva Zelanda, con la partición no comercial aislada y sin incorporar sus etiquetas al entrenamiento. El [control de definiciones](../roles.md) revisa las tipologías nacionales y la distinción brasileña entre faros y faroletes. Se añadieron [21 volúmenes para investigar siniestros](../inquiries.md) sin duplicar los 47 originales. Incluyen fallos de Rothery, compendios y expedientes canadienses. Distinguir la fecha de investigación de la de pérdida y el alcance temporal del informe de cada hecho individual.

Se contrastaron las 55 fichas de faros del [registro de Estonia](https://nma.transpordiamet.ee/open_lighthouses/) con el XML oficial de 1.682 señales. Se mantienen [recuentos agregados](../estonia.md) debido a la discrepancia de licencias entre catálogos. El análisis se hizo tras cerrar la prueba de transferencia.

## Comprobación australiana en 0.5.4

Se incorporó [DEA Coastlines de Geoscience Australia](https://knowledge.dea.ga.gov.au/data/product/dea-coastlines/), producto de Landsat con ajuste de marea a nivel medio del mar y licencia CC BY 4.0. El [protocolo](../coast_au_protocol.md) se fijó en `cb6e065` antes de medir la muestra. Las 111 consultas WFS devolvieron 9.814 observaciones de punto contando solapamientos y referencias de baja calidad. En cada consulta coincidieron el total disponible, la respuesta y el número de geometrías. Se verifican las entradas y [los derivados por separado](AUDIT_WAVE_4.md#contraste-con-landsat-en-australia).

## Convenciones de balizamiento en 0.5.5

Los fragmentos indexados de las publicaciones [NGA 113](https://msi.nga.mil/api/publications/download?key=16694312%2FSFH00000%2FUpdatedPub113bk.pdf&type=download#page=12) y [116](https://msi.nga.mil/api/publications/download?key=16694312%2FSFH00000%2FUpdatedPub116bk.pdf&type=view192#page=7) permiten verificar la distinción terminológica de la columna 7. Ambas descargas directas volvieron a dar 503 a las 08:07 UTC, documentado en `data/raw/nga/bulletins/definitions.json`. Los dos fragmentos no actualizan la vigencia de las luces. El [diccionario IALA](https://www.iala.int/wiki/dictionary/index.php/Stripes) permite más de una orientación. El efecto de usar una regla universal se comprueba en la [auditoría de patrones](AUDIT_WAVE_3.md#convenciones-de-las-listas-y-aspecto-observable).

La [segunda prueba emparejada](AUDIT_WAVE_3.md#segunda-reserva-de-500-estaciones) registró las 500 imágenes antes de consultar al VLM. El piloto de 16, la continuación de 484 y la pasada de color de 368 costaron en conjunto 0,30485058 USD brutos. El resultado por atributo del control léxico original de la reserva fue 0,965, 0,773 y 0,916. El patrón no acredita el criterio de generalización. Ninguna de las 54 referencias monocromas de esta muestra recibió una consulta de color.
