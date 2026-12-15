# Fotografías adicionales de la carta mundial

Corte local del 15 de diciembre de 2026. La unidad de cobertura es una estación de las 14.612 del mapa. Se asigna como máximo una imagen a cada una. Se conserva la selección anterior de 3.185. Estos datos complementan el paquete 0.5.6, que permanece congelado.

## Selección de la muestra

1. Se parte de 11.319 estaciones sin selección previa en el catálogo ni en `atlas_extra/photo_options.parquet`. Se descartan conflictos de código y estaciones agrupadas. Se trabaja con los metadatos de Commons, sin cambios en los créditos originales. Cada archivo candidato de categoría debe tener un único identificador Wikidata y carecer de miniatura en los depósitos antiguos de Commons y Atlas Extra.
2. La primera selección incluye 510 archivos de categorías P373. Las listas `alternatives.csv` y `additional.csv` fijan 67 y 156 intentos adicionales donde la selección inicial dejó huecos. Se procura que el título nombre la estación y se penalizan los paisajes, vistas desde la torre y temas ajenos al edificio. Esto ordena la lectura visual, sin determinar la aceptación.
3. Fuera de ese inventario se buscaron títulos en varios idiomas, por ejemplo 灯台, маяк, fyr, φάρος y lighthouse. Las 162 respuestas cacheadas contienen 7.503 resultados, 7.347 títulos distintos y 2.753 resultados con coordenadas. La comparación geográfica se hace con **todas** las estaciones del mapa para evitar atribuir una imagen a la estación vacía más próxima si hay otra más cercana. El segundo vecino debe estar a más del doble de la distancia al primero más 100 m. Límite de 160 m, ampliado a 400 m con coincidencia de nombre. Se inspeccionaron 41 candidatos. Siempre se exige corroboración nominal adicional en `names.csv` para este origen.
4. La referencia de cada miniatura en `review.csv` conserva identificador de estación, SHA-1 de Commons, SHA-256 de la miniatura y decisión. Se examinó cada miniatura por IA. La decisión `exterior` destaca la torre, `context` admite una vista identificable en su entorno y `archive` conserva una vista documental, otro edificio de la estación o una ilustración. Se rechazan los casos dudosos, recortes que impiden identificar el sujeto, interiores y paisajes sin torre reconocible. Las afirmaciones de identidad son falibles. No se verificaron todos los originales a resolución completa ni hubo lectura humana.
5. Se comprueban las huellas, la URL y la licencia de la descarga. Se excluyen títulos de maquetas, coordenadas conocidas a más de 5 km, categorías compartidas entre estaciones y títulos insuficientes. Para P373 se requiere identificación por nombre o corroboración adicional en la categoría mediante coordenadas a 500 m o menos. La coordenada de una foto puede ser la de la cámara. Ni una coincidencia geográfica aislada ni una coincidencia de color bastan para atribuir una imagen.

Las 774 miniaturas revisadas cubren 594 estaciones. Se conservan 429 ilustraciones en 61 países y territorios, con 125 vistas exteriores, 198 de contexto y 106 documentos de archivo. Las categorías P373 aportan 400 y la búsqueda por ubicación y título las otras 29. Una vista documental puede ser, por ejemplo, el mosaico del faro de Alejandría.

La búsqueda se efectuó independientemente de las antiguas colas canceladas. La columna `previously_queued` se calcula tras la adjudicación e indica coincidencia del SHA-1 con aquella lista de objetivos. Coincidieron 173 archivos revisados y 103 seleccionados. No se heredaron votos ni se reanudó su procesamiento.

## Enlaces de consulta

En ausencia de una ilustración, se puede enlazar a una página de la estación. Nunca se toma una imagen desde esos enlaces. Los 833 registros de Fyrwiki se comprueban por número de Almirantazgo o nombre con umbrales de 500 y 200 m. Se respeta la [política de Svenska Fyrsällskapet](https://fyr.org/copyright.html) enlazando a la página completa. Las fichas oficiales de India (DGLL, 68) y Turquía (KEGM, 71) requieren identificación corroborada, menos de 251 m y una imagen específica en la página archivada. Los 426 enlaces de Commons apuntan a categorías exclusivas con al menos dos JPEG titulados como luces. Los recuentos son candidatos previos a la unión con las demás selecciones. Se suprimen los enlaces donde ya existe una ilustración. Los archivos externos pueden cambiar, incluir otros motivos o dejar de estar disponibles.

## Reproducir

Desde la raíz y con la instantánea local de los registros, la base geográfica y las respuestas de Commons. La recompilación ordinaria se hace sin red.

```sh
python -m pipeline.album.compile
python -m unittest pipeline.album.test_album
(cd data/processed/album && shasum -a 256 -c SHA256SUMS)
```

Para una adquisición hay clientes separados en `pipeline.album.build --fetch 510 --alternatives`, `pipeline.album.search 11`, `pipeline.album.nearby --fetch` y `pipeline.album.compile --fetch-coordinates`. Las consultas están acotadas y usan el cliente común con pausas y caché. Las respuestas y miniaturas se guardan fuera de Git en `data/raw/album/`. Una consulta nueva puede devolver resultados distintos. No se deben reutilizar las decisiones si cambian las huellas.

## Cruce para la web

La salida está en `data/processed/album/`. Se conservan las decisiones negativas en `reviewed.parquet`. La [exportación web](../web/README.md) usa `available.parquet`, `local_screened.parquet` y `galleries.parquet`. La segunda tabla añade a la [selección local](album_local.md) el contraste de coordenadas de Commons, conservando su veredicto original. Antes de compilar, ejecutar `python -m pipeline.album_local.build` si aún no existe esa selección.

De 760 imágenes locales, se localizaron coordenadas de 197 y se retuvieron para revisión las siete con distancia superior a 5 km. Las 753 restantes y las 429 de la búsqueda nueva coinciden en 216 estaciones. Resultan 966 estaciones distintas a las que se suman 108 ilustraciones del complemento anterior, de las que 98 muestran el entorno y 10 son de archivo. Se respeta primero la selección ya publicada. Para los huecos se prioriza exterior, vista en contexto y archivo, en ese orden.

El resultado aporta 1.074 fichas nuevas en 85 países y territorios. Hay 3.398 fotografías centradas en el exterior, 593 vistas de contexto y 268 imágenes de archivo. Las 989 fichas con enlace de consulta externo quedan fuera de ese total. Las miniaturas se cargan al desplegar el apartado. Los créditos y las licencias se conservan en la ficha y en `web/data/image-credits.json`.
