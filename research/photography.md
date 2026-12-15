# Cobertura fotográfica de la carta mundial

Corte del 15 de diciembre de 2026. Las 14.612 estaciones de la web son el denominador fijo. Se admite una foto por estación. La extracción y los créditos permanecen separados del paquete científico 0.5.6. No se utilizó Modal.

| Medida | Inicial | Actual |
| --- | ---: | ---: |
| Exterior o contexto fotográfico | 3.991 | 4.267 |
| Archivo, que puede incluir ilustraciones | 268 | 283 |
| Fichas con imagen | 4.259 | 4.550 |
| Fichas sin fotografía de exterior o contexto | 10.621 | 10.345 |

El 90 % requiere 13.151 fotos. Faltan 8.884 para ese umbral. Las 503 siluetas, las láminas, los álbumes externos y las consultas por código aportan cero al recuento fotográfico. El 29,2 % mide disponibilidad de una selección, con revisión visual por IA. No hay certificación humana de identidad y no se ha comprobado la disponibilidad permanente de las URL.

## Búsqueda a escala mundial

1. Se verificaron los SHA-1 de los [volcados de Commons del 1 de diciembre](https://dumps.wikimedia.org/commonswiki/20261201/). De 41.622.144 coordenadas primarias terrestres se conservaron 1.181.612 páginas a 1.500 m o menos de la carta. Se calculan los dos vecinos más próximos en la esfera entre **todas** las estaciones antes de filtrar las ya ilustradas. Una coordenada de Commons puede corresponder al fotógrafo o al motivo.
2. De 10.353 fichas sin imagen se apartaron 332 identidades múltiples o en conflicto. El cruce con el índice de títulos produjo 294.402 JPG, JPEG o PNG junto a 4.163 de las 10.021 restantes. Son archivos de cualquier tema. A 50 m había 657 estaciones con algún archivo, a 100 m 1.068 y a 500 m 2.531. La distancia sola no identifica el objeto ni autoriza su uso. Los nombres de faro en varios idiomas, coincidencias locales, distancia y separación del segundo vecino priorizaron la inspección.
3. En paralelo se revisó el índice de títulos completo. El filtro multilingüe devolvió 98.270 archivos. Hubo 2.181 candidatos por nombre o alias para 494 estaciones distintas tras apartar páginas ya sondeadas o en la primera selección geográfica. Se retuvieron para inspección 144 imágenes sin coordenadas, con el nombre completo normalizado, licencia y autor, fuera del conjunto geográfico con candidatos. El índice no contiene todas las fotos del mundo y un título genérico puede escapar a ambas búsquedas.
4. Se comprobaron las miniaturas de 437 candidatos geográficos y 144 nominales. Se conservan [las 581 decisiones](../pipeline/photography/review.csv), con identificador de página, estación y huellas de original y miniatura. La revisión visual por un agente de IA retuvo 221 y 70 respectivamente, de las cuales 122 son exteriores, 154 muestran el faro en su entorno y 15 son de archivo. Se apartaron 290 imágenes, entre otras por homonimia, otras torres, visibilidad insuficiente o falta de identificación. Por ejemplo, se descartó una foto de Fastnet que el vecino geográfico asociaba a la primera torre. La revisión no elimina todos los riesgos, sobre todo cuando falta la coordenada. Se excluyeron los archivos de los lotes anteriores y del lote cancelado `recovery_057`.
5. Se conservaron las 4.259 imágenes originales. El exportador comprueba la atribución y los enlaces. La web solicita la miniatura a Commons al desplegarla y enlaza el archivo y la licencia. Las alternativas siguen marcadas como tales.

## Escalar con colecciones completas

El inventario local `data/processed/photography/requests.parquet` separa cada ausencia por país, nombre, posición, identificadores y enlace permanente. Suecia tiene 2.181 huecos y Finlandia 702. Hay 334 identidades pendientes de revisión. Solo se ofrecen búsquedas para 8.332 códigos del Almirantazgo de formato válido, únicos en el catálogo completo y sin identidad conflictiva. La correspondencia de código debe contrastarse con la torre, la época y la posición. Aun obteniendo una foto válida en todos esos casos harían falta otras 552 por vías distintas.

El [directorio Online List of Lights](https://listoflights.org/) permite consultar estos códigos. Se comprobó el enlace en [A Guía](https://listoflights.org/site/search?q=D1901.5), [Alborán](https://listoflights.org/site/search?q=E0086) y [Cabo Vicos](https://listoflights.org/site/search?q=D1888). Una consulta puede carecer de foto. Los [créditos por autor](https://listoflights.org/site/copyright) y las [condiciones de Svenska Fyrsällskapet](https://fyr.org/copyright.html) impiden asumir que todas las imágenes admiten la misma reutilización. Se enlazan las colecciones sin alojar sus archivos. No se contactó a terceros.

El [aviso de Online List of Lights](https://listoflights.org/site/imprint) permite usar en publicaciones hidrográficas las imágenes con código OLL. El [índice por autor](https://listoflights.org/site/copyright) atribuye 18.674 imágenes a ese código y permite enlazar al archivo. El recuento incluye posibles vistas de la misma estación. Queda por confirmar si ese permiso cubre el atlas web divulgativo de Pharos.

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
