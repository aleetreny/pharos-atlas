# Material y arquitectura documentados por estación

La unidad publicada es una **afirmación sobre la torre descrita en una fuente concreta**. La capa cubre 962 de las 15.329 estaciones de esta versión (6,28 %), en 69 códigos de país. Quedan 14.367 sin afirmación admisible. Una estación puede agrupar varias luces o generaciones de torre. El registro no certifica que la estructura siga en pie, esté operativa hoy o sea la fotografiada.

## Cobertura local

| Atributo | Evidencias | Estaciones únicas | % de 15.329 | Con dos o más fuentes |
|---|---:|---:|---:|---:|
| Material físico | 792 | 786 | 5,13 % | 6 |
| Sistema constructivo | 334 | 333 | 2,17 % | 1 |
| Estilo nombrado | 5 | 5 | 0,03 % | 0 |

Las filas se solapan. Las 1.131 evidencias corresponden a 678 estaciones del grupo `coastal_candidate`, 281 de `wikidata` y 3 de `national_candidate`. Entre ellas hay luces costeras candidatas. La cobertura debe interpretarse sobre este catálogo, sin extrapolarla a todos los faros del mundo. De las 962 estaciones, 771 solo tienen evidencia de la instantánea histórica NGA.

| Fuente | Material | Sistema | Estilo | Campo y alcance |
|---|---:|---:|---:|---|
| NGA, Marlin | 693 | 237 | 0 | `ngalol[i].structure`, instantánea histórica |
| USCG NAVCEN | 39 | 76 | 0 | `features[i].properties.STRUCTURE_REMARK`, lista de luces |
| NPS 1994 | 33 | 0 | 4 | Campos de la torre histórica, columna de su propia ficha |
| USCG Historian | 0 | 0 | 0 | Cuatro campos aislados en cuarentena |
| Kystverket | 12 | 0 | 0 | `underbygg_type` explícitamente referido a torre |
| Canadian Coast Guard | 0 | 20 | 0 | Descripción en la fila del número de luz |
| Mérimée | 15 | 1 | 1 | Pasajes de `Historique` revisados individualmente |

Los materiales por familia suman 332 estaciones con hormigón, 292 metal, 88 piedra, 35 fibra de vidrio, 32 ladrillo y 7 madera. Se conserva el término específico, por ejemplo `cast_iron` o `reinforced_concrete`. Los sistemas comprenden 306 armazones abiertos y 27 torres de fábrica. Un armazón no determina el metal y la fábrica no identifica la piedra o el ladrillo. No se asignan escuela, autor, fechas, estabilidad ni estado de conservación.

## Cómo reproducirlo

Desde la raíz, con los originales y tablas locales ya presentes y `pdftotext` en PATH, ejecutar lo siguiente.

```sh
export PYTHONPATH="$PWD/_local/deps:$PWD"
export PYTHONDONTWRITEBYTECODE=1
py=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
"$py" -m pipeline.fabric.build
"$py" -m unittest -v pipeline.fabric.test_fabric
```

El proceso trabaja sin red, sin Modal y sin leer `hybrid` ni `vision`. Usa las claves de `global/stations` y `global/membership`, y comprueba los campos de `global/lights` contra las 11.088 filas elegidas por el catálogo en sus originales. Esas filas pertenecen a 11.001 estaciones. Se reutilizan los enlaces NPS, nacionales y de crónicas. La descripción visual, la cronología y la resolución global no se recalculan.

Los productos locales se regeneran en `data/processed/fabric/`, directorio excluido de Git.

- **`public.parquet`** tiene una fila por `station_id × attribute × source × record_id`. `entity_id` conserva el enlace original. `value` es el término normalizado, `material_family` su familia cuando procede. Conservar `scope`, `link_basis`, `evidence`, `source`, `licence`, `locator`, `url`, `raw_file`, `raw_sha256` y `nga_delete_flag` al reutilizarlo. Los índices entre corchetes empiezan en cero. Las páginas PDF y las fichas `Location` empiezan en uno. El desplazamiento `+n` parte de la línea de `Location`. El HTML de Historian se localiza con `html_to_lines(drop_nav=False)`.
- **`stations.parquet`** es una tabla auxiliar de auditoría con exactamente una fila por estación. Para cada atributo contiene el valor más específico compatible y los sufijos `_claims`, `_sources`, `_held` y `_conflict`. Un nulo significa abstención. Una fila retenida puede coexistir con una fuente admisible para la misma estación. Para publicar, consultar siempre las evidencias y sus licencias en la primera tabla.
- **`quarantine.parquet`** contiene 6.943 filas no publicables con `reason`. Incluye referencias a afirmaciones de elemento en Wikidata. No usar sus valores para completar huecos. Los cuatro registros de Historian que habían pasado los controles descriptivos se retienen con `historian_rights_review`. Tampoco se copian en la entrega los demás registros de cuarentena.
- **`diagnosis.json`** registra entorno, SHA-256 de entradas y productos Parquet, coberturas, descartes por etapa, conflictos, comprobaciones documentales y solapamiento con la inspección visual. `skipped_records` cuenta registros omitidos antes de emitir afirmaciones. Los recuentos de cuarentena cuentan afirmaciones y estaciones distintas por motivo. No se deben sumar como si fueran registros de entrada.

## Criterios de atribución

1. **Identidad.** La pertenencia global es obligatoria. Se rechazan miembros no representativos, agrupaciones múltiples sin revisión y entidades con evento de fin `P576`. El caso revisado de Cape Hatteras conserva solo la evidencia del representante. La baja de la torre anterior no se traslada a este. Para luces vinculadas se exige un identificador hidrográfico aceptado sin conflicto ni sustitución flotante a 100 m o menos, o que la luz sea su propia entidad. Quedan fuera los enlaces solo por nombre y posición. También se retienen las colisiones de nombre y estado en la lista USCG, como Cape Spencer.
2. **Descripción hidrográfica.** Una sola frase adjetival con `tower`, vocabulario cerrado y rechazo de negaciones, colores ambiguos, torres múltiples o menciones de sustitución. No se recoge material situado después de `tower`. Se descartan objetos inconsistentes con el tipo de estructura USCG. El uso de NGA queda limitado al original de Marlin con ambas banderas en `N`. Las 4.623 afirmaciones con bandera dudosa de 3.884 estaciones se retienen aunque la frase sea clara. La bandera por sí sola no demuestra una demolición.
3. **NPS.** Se parte de 624 fichas. Se reutilizan los identificadores de estación vinculados a NRHP por nombre y estado, con concordancia de nombre y distancia máxima de 125 m para enlaces espaciales. Se contrasta y amplía mediante una clave de nombre normalizado y estado únicos en NPS y NAVCEN, con tipo `LT HOUSE` y enlace inequívoco. Si las vías discrepan se omite la ficha. Se vuelve al PDF porque el primer campo de construcción en una página a dos columnas puede describir otra estructura. Se exige el bloque `Year Existing Historic Tower Constructed`, luz operativa en la ficha y ausencia de torre posterior señalada. Solo se acepta un material simple de una torre separada. El estilo procede de `Markings/Patterns` de esa torre. El rótulo `Architectural Style` aparece también en la vivienda y se excluye siempre.
4. **USCG Historian.** Se examinan los 850 registros del índice. Se exigen enlace alto por estado y nombre exacto, encabezado único, un solo campo explícito de torre actual o última, luz operativa en el documento y sin desactivación indicada. Se excluyen 216 fichas restringidas o atribuidas por el índice. Entre las restantes se descartan, además, 41 por créditos de página y 119 por créditos de bloque. Hay atribuciones al pie de las páginas de Alaska y California. Tras la [auditoría de atribución más amplia](usdates.md), el filtro de publicación deja fuera las cuatro observaciones restantes. Se conservan en local para revisar incompatibilidades y comprobar la lectura.
5. **Registros nacionales.** Se usan los enlaces aceptados de `global/national_links` para 106 registros noruegos, 136 canadienses y 97 franceses, con distancia máxima de 100 m y similitud mínima de 90 sobre 100. Noruega exige `Støpejernstårn` o `Stein tårn`. Los términos genéricos del soporte quedan fuera. En Francia se comprueba literalmente cada fragmento identificado en [sources.py](../pipeline/fabric/sources.py). Una excepción documentada, `PA17000092`, tiene nombre de catálogo genérico «Phare du Port» y similitud 24. El municipio exacto Saint-Georges-de-Didonne coincide con el nombre global de `wd:Q3378425`, a 23,1 m y con margen de 2.715,6 m al siguiente candidato. La fuente atribuye el orden clásico a la propia torre. Es la única excepción manual al umbral.
6. **Licencias y alcance.** Se conservan las designaciones de dominio público para datos federales de NGA, USCG y campos NPS conforme a los metadatos y documentación local. Las demás evidencias llevan NLOD 2.0, Open Government Licence Canada o Licence Ouverte 2.0 y conservan organismo, enlace y original. No se incorpora OSM, ODbL ni prosa de licencias inciertas. La copia CC0 de Wikidata devuelve valores directos sin calificadores de componente ni episodio. Se separan 1.985 afirmaciones P186 de 1.773 estaciones y 108 afirmaciones P149 de 108 estaciones, sin interpretar sus QID como etiquetas de torre.
7. **Contraste.** Se admite un subtipo junto a su término general. Acero y hierro siguen siendo incompatibles aunque exista una tercera observación genérica de metal. Se retiene el atributo completo ante discrepancias entre valores o incompatibilidades de sistema y material. Un campo compuesto o adosado nunca crea evidencia positiva. Puede motivar revisión si ninguno de sus componentes coincide. El único conflicto observado es Umpqua River, `wd:Q7881779`. NAVCEN `lightListD13_3:225` describe hormigón. Historian `uscg_wb:OR:umpqua_river_light` indica ladrillo estucado en una torre adosada. Ambas afirmaciones quedaron en cuarentena. Hay pocos cruces y las fuentes pueden depender entre sí.

## Control documental y fotográfico

La [hoja de control](../pipeline/fabric/review.csv) fija 41 decisiones inspeccionadas una a una por un agente de IA sobre 31 estaciones. Son casos dirigidos de regresión, con 25 afirmaciones, 11 ausencias y 5 retenciones. Las 41 se reproducen sobre el valor leído. Dos de las 25 afirmaciones pasan después a cuarentena por derechos. No hubo anotación humana independiente ni muestreo representativo. Entre los controles se encuentran los siguientes.

- En `NPS94-284-1`, «Victorian» corresponde a la vivienda de Cape Hatteras. La lista `lightListD05_1:149` identifica la torre de ladrillo y distingue las esquinas de granito.
- En Dofflemyer Point, la página 352 del PDF menciona hormigón en la otra columna. El bloque correcto identifica hormigón armado, compatible con la descripción más general de NAVCEN.
- En Cap Blanc, `PA97500011`, la torre metálica está revestida de hormigón. El material documentado puede no ser visible en una fotografía.
- Se comprobaron los cinco estilos publicados. Cape Hinchinbrook, Mary Island y Point Retreat llevan Art Déco, Huron Harbor Art Moderne y Saint-Georges-de-Didonne orden clásico.

El cruce se ejecuta después de cerrar las decisiones, por `sha1` de [fine_groups.csv](validation/fine_groups.csv) y [fine_review.csv](validation/fine_review.csv), y después por `station_id`. Las 300 fotos corresponden a 300 estaciones. Hay 11 con alguna evidencia publicada, 9 con material y 2 con sistema. En 8 de las 258 fotos con material indeterminado se documenta un material por texto. De las 42 con material visualmente observable, solo una comparte material documentado, `wd:Q5856226`, familia metal en ambas lecturas. **Un par no permite estimar precisión ni validar el VLM.** Los campos visuales nunca se usan para seleccionar, inferir, corregir o descartar una afirmación.
