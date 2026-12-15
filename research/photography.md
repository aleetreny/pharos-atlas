# Cobertura fotográfica de la carta mundial

Corte del 15 de diciembre de 2026 sobre las 14.612 estaciones de la web. Cada fuente aporta como máximo una vista por ficha. Los enlaces y los créditos permanecen separados del paquete científico 0.5.6. No se utilizó Modal.

| Estaciones únicas | Inicial | Tras Commons | Con OLL |
| --- | ---: | ---: | ---: |
| Fotografía sin contar el archivo por sí solo | 3.991 | 4.267 | 5.856 |
| Archivo, que puede incluir ilustraciones | 268 | 283 | 283 |
| Cualquier imagen | 4.259 | 4.550 | 6.120 |
| Sin fotografía de exterior o contexto | 10.621 | 10.345 | 8.756 |

El 90 % requiere 13.151 estaciones con fotografía. Faltan 7.295. Las siluetas, láminas, enlaces a álbumes y búsquedas por código quedan fuera del recuento. El 40,1 % actual mide disponibilidad en la ficha. La identidad de los motivos carece de certificación humana y los enlaces externos pueden cambiar.

## Fotografías de Online List of Lights

Se incorporan 2.375 enlaces directos de OLL en 41 países y territorios. Cubren 1.570 fichas vacías, 19 que solo tenían archivo y 786 que ya contaban con fotografía. Se mantienen las 4.550 imágenes de Commons. Entre las fichas sin imagen destacan Suecia (814), Japón (251) y Finlandia (169).

1. La [lista de créditos OLL](https://listoflights.org/copyright?id=80) contiene 18.674 registros. El [KML de entradas con imagen](https://listoflights.org/band) contiene también imágenes de otros autores. El cruce exige el mismo código, página individual, ruta de imagen y crédito OLL en ambos. El KML aporta 48.270 posiciones identificadas por código tras colapsar diez entradas repetidas. Se conservan todas como posibles competidoras, incluidas las de otros autores.
2. El [cruce](../pipeline/photography/oll.py) excluye estaciones con conflicto o varios miembros. Exige que la estación y el punto del directorio sean vecinos más próximos en ambos sentidos. En 2.168 casos coinciden además el código único del registro completo y la posición a 250 m o menos. La siguiente estación debe estar al menos a 1,5 veces esa distancia más 50 m.
3. La [revisión por IA de nombres y funciones](../pipeline/photography/oll_pairs.csv) permite usar 78 coincidencias por código en grupos próximos con distancia menor de 20 m y 129 por nombre a menos de 50 m cuando la estación carece de código y ninguna otra lo reclama. En ambos casos hay una separación adicional respecto a las demás luces. Cada decisión está vinculada a una huella del nombre, la descripción, la ruta y la posición. Las otras 16.299 imágenes del índice quedan fuera del visor por falta de correspondencia suficiente o por conflicto.
4. La [verificación de enlaces](../pipeline/photography/oll_verify.py) solicita los primeros 2.048 bytes de cada JPEG para comprobar respuesta, tipo, firma y longitud. Solo guarda recibos y huellas del prefijo. Este control no acredita por sí mismo el contenido visual ni la integridad del resto del archivo. Hay pruebas separadas de carga completa, ampliación y error de red en el visor.
5. La ficha solicita la imagen original a OLL cuando se abre el apartado y acredita la fuente en la ficha y al ampliar. No se alojan las fotos en GitHub ni se les asignan licencias de Commons. El [índice](https://listoflights.org/site/copyright) permite enlazar imágenes y páginas. El [aviso](https://listoflights.org/site/imprint) contempla las publicaciones hidrográficas. Este atlas usa enlaces al servidor de origen, sin distribuir copias ni extender ese permiso a otras obras. Revisar las condiciones antes de cualquier uso comercial o redistribución.

Para la primera adquisición de metadatos y la comprobación de enlaces, ejecutar desde la raíz con el Python científico. Los índices están fechados y una edición distinta exige revisar los cambios. La última orden es reproducible sin red con el inventario guardado y sus recibos.

```sh
python -m pipeline.photography.oll --fetch --prepare
python -m pipeline.photography.oll_verify data/processed/oll/paths.txt
python -m pipeline.photography.oll
```

En `data/processed/oll/`, `audit.parquet` conserva las decisiones, `linked.json` aporta las referencias al exportador y `report.json` registra las huellas de las entradas y salidas. Los archivos brutos y recibos se guardan en `data/raw/oll/`. Las pruebas se ejecutan con `python -m unittest pipeline.photography.test_oll`.

## Búsqueda a escala mundial

1. Se verificaron los SHA-1 de los [volcados de Commons del 1 de diciembre](https://dumps.wikimedia.org/commonswiki/20261201/). De 41.622.144 coordenadas primarias terrestres se conservaron 1.181.612 páginas a 1.500 m o menos de la carta. Se calculan los dos vecinos más próximos en la esfera entre **todas** las estaciones antes de filtrar las ya ilustradas. Una coordenada de Commons puede corresponder al fotógrafo o al motivo.
2. De 10.353 fichas sin imagen se apartaron 332 identidades múltiples o en conflicto. El cruce con el índice de títulos produjo 294.402 JPG, JPEG o PNG junto a 4.163 de las 10.021 restantes. Son archivos de cualquier tema. A 50 m había 657 estaciones con algún archivo, a 100 m 1.068 y a 500 m 2.531. La distancia sola no identifica el objeto ni autoriza su uso. Los nombres de faro en varios idiomas, coincidencias locales, distancia y separación del segundo vecino priorizaron la inspección.
3. En paralelo se revisó el índice de títulos completo. El filtro multilingüe devolvió 98.270 archivos. Hubo 2.181 candidatos por nombre o alias para 494 estaciones distintas tras apartar páginas ya sondeadas o en la primera selección geográfica. Se retuvieron para inspección 144 imágenes sin coordenadas, con el nombre completo normalizado, licencia y autor, fuera del conjunto geográfico con candidatos. El índice no contiene todas las fotos del mundo y un título genérico puede escapar a ambas búsquedas.
4. Se comprobaron las miniaturas de 437 candidatos geográficos y 144 nominales. Se conservan [las 581 decisiones](../pipeline/photography/review.csv), con identificador de página, estación y huellas de original y miniatura. La revisión visual por un agente de IA retuvo 221 y 70 respectivamente, de las cuales 122 son exteriores, 154 muestran el faro en su entorno y 15 son de archivo. Se apartaron 290 imágenes, entre otras por homonimia, otras torres, visibilidad insuficiente o falta de identificación. Por ejemplo, se descartó una foto de Fastnet que el vecino geográfico asociaba a la primera torre. La revisión no elimina todos los riesgos, sobre todo cuando falta la coordenada. Se excluyeron los archivos de los lotes anteriores y del lote cancelado `recovery_057`.
5. Se conservaron las 4.259 imágenes originales. El exportador comprueba la atribución y los enlaces. La web solicita la miniatura a Commons al desplegarla y enlaza el archivo y la licencia. Las alternativas siguen marcadas como tales.

## Escalar con colecciones completas

El inventario anterior a OLL, `data/processed/photography/requests.parquet`, separa cada ausencia por país, nombre, posición, identificadores y enlace permanente. En ese corte Suecia tenía 2.181 huecos y Finlandia 702. Había 334 identidades pendientes de revisión. Se ofrecían búsquedas para 8.332 códigos del Almirantazgo de formato válido, únicos en el catálogo completo y sin identidad conflictiva. La correspondencia de código debe contrastarse con la torre, la época y la posición. Tras incorporar OLL permanecen 6.780 búsquedas en las fichas. Para obtener los huecos actuales se deben excluir de ese inventario todas las estaciones de `linked.json`.

El [directorio Online List of Lights](https://listoflights.org/) permite consultar estos códigos. Se comprobó el enlace en [A Guía](https://listoflights.org/site/search?q=D1901.5), [Alborán](https://listoflights.org/site/search?q=E0086) y [Cabo Vicos](https://listoflights.org/site/search?q=D1888). Una consulta puede carecer de foto. Los [créditos por autor](https://listoflights.org/site/copyright) y las [condiciones de Svenska Fyrsällskapet](https://fyr.org/copyright.html) impiden asumir que todas las imágenes admiten la misma reutilización. Se enlazan las colecciones sin alojar sus archivos. No se contactó a terceros.

Para cotejar un inventario cedido, `python -m pipeline.photography.catalogue ruta.csv` prepara una cola local, sin descargar imágenes. Campos CSV en UTF-8 `admiralty,lat,lon,photo_url,source_url,author,license,license_url`. La posición debe ser la de la estación. Se contrastan los dos vecinos, la distancia, los códigos, las URL repetidas y las licencias. Incluso una coincidencia completa exige comprobar el motivo y los derechos antes de incluir la foto.

Para aportaciones individuales se usa el [asistente de Wikimedia Commons](https://commons.wikimedia.org/wiki/Commons:Upload_Wizard/Fields_prefilling). Se sugiere una descripción con la posición del faro. Se dejan libres los campos de ubicación de la cámara. El fotógrafo decide qué sube y bajo qué licencia. `python -m pipeline.photography.contributions` busca descripciones que conserven esa fórmula en el índice público y genera una cola fechada. No hay seguimiento en segundo plano. Una descripción editada, una imagen aún sin indexar o un lugar compartido requieren revisión adicional.

## Reproducción local

Desde la raíz, con el entorno científico, los registros previos, el depósito local de metadatos y las miniaturas. Los binarios no entran en Git.

```sh
python -m pipeline.photography.publish
python -m unittest pipeline.photography.test_photography
(cd data/processed/photography && shasum -a 256 -c SHA256SUMS)
```

Para reconstruir los índices desde los dos ficheros de Commons en `data/raw/photography/`, ejecutar `python -m pipeline.photography.geodata geo`, `python -m pipeline.photography.geodata files` y, con las consultas geográficas originales disponibles, `python -m pipeline.photography.names --extract` (requiere bzip2 y ripgrep). El fichero [queries.csv](../pipeline/photography/queries.csv) conserva las consultas originales. Los comandos de adquisición son independientes de la exportación. La opción `publish --fetch` intenta recuperar archivos ausentes del caché y falla si las respuestas ya no coinciden con la instantánea. No se debe reutilizar una decisión vinculada a otra versión de la imagen. El [proceso web](../web/README.md) lee las selecciones y el inventario de huecos ya verificados.
