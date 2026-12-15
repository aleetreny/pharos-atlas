# Lectura visual ciega · `recovery_054`

> **Aviso de naturaleza de la revisión:** Esta revisión visual ciega ha sido realizada **exclusivamente por un agente de IA, sin lector humano**. No equivale a validación humana ni a una evaluación independiente de precisión poblacional del triaje.

## Alcance e integridad del lote

Se revisó el lote **completo** de **256 / 256** candidatas definidas en `data/raw/commons/recovery_054/targets.csv` (SHA-256 `5b1a1626ad3f044ecbe645800f81b9c52b9374e47476aa0097f8f3d91969eed6`; 256 `station_id` y 256 `sha1` únicos, repartidos en 67 países). No hubo truncamiento ni errores terminales de origen: la descarga en serie finalizó con `256 done` en `_local/transfer2/round54.log`, con marcas `fetched_utc` entre `2026-12-15T07:00:55Z` y `2026-12-15T07:09:33Z` y un total de **19.202.814 bytes** (250 JPEG y 6 PNG; modos `RGB`: 238, `L`: 16, `RGBA`: 1, `CMYK`: 1; todas de 500 px de ancho y alto entre 148 y 1.111 px).

Las decisiones se guardan en el orden exacto de `targets.csv` en [recovery_054.csv](recovery_054.csv) (SHA-256 `37ddee097d8a675d5a96b1731e9dc76d600d706fa06e5438eb1bb86c39f8a29e`) con columnas `sha1,thumb_sha256,decision`. Para cada una de las 256 entradas se recalculó `thumb_sha256` sobre los bytes en bruto del archivo `.img` **antes** de orientar por EXIF y se verificó coincidencia exacta con `bytes` y `sha256` en su `.img.meta.json` (256/256 correctas; 0 errores de decodificación).

## Metodología breve y cegamiento

1. **Cegamiento estricto:** No se consultaron votos previos (`gallery.csv`, `dated_alternatives.csv`, `recovery_053.*`), predicciones ni puntuaciones de modelos, tablas externas de estaciones ni el código de triaje (`pipeline/`). No se realizaron descargas de red ni se emplearon sustitutos heurísticos.
2. **Hojas de contacto en orden:** Conforme se completaba la descarga en serie, se generaron en `_local/blind_054/` 16 hojas de contacto numeradas de 4 × 4 (16 imágenes por hoja, caja útil de hasta 276 × 276 px sobre fondo gris neutro con borde de 1 px para distinguir cortes y marcos). Antes de renderizar se aplicó `PIL.ImageOps.exif_transpose` (todas las miniaturas presentaban etiqueta EXIF de orientación `1`).
3. **Inspección a resolución de miniatura:** Tras revisar las 16 hojas, se inspeccionaron individualmente a su resolución nativa de miniatura (500 px de ancho, orientadas por EXIF) **167 / 256** imágenes (65,2 %), incluyendo el **100 % (47 / 47)** de las marcadas como `no_obvious_defect` y todas las candidatas o dudosas. Las 89 restantes se descartaron directamente desde la hoja de contacto por defectos inequívocos (blanco y negro/sepia, planos técnicos o grabados, interiores/placas/cartas/sellos, tomas nocturnas, recortes extremos o faros reducidos a un punto diminuto).
4. **Comprobación de títulos y calibración:** Siguiendo [gallery.md](gallery.md), se revisaron los nombres de archivo de Commons (extraídos únicamente de la URL de cada `.img.meta.json`) para detectar réplicas, maquetas, sellos o errores de sujeto no evidentes a simple vista; esto permitió descartar `#129` (`Manora_lighthouse_model.jpg`, réplica en parque, como `reject_subject`). Por último, se contrastaron en paneles visuales comparativos las admitidas claras, el continuo de escala y los casos frontera de recorte/ocultación/luz/calidad, más un panel final con las 47 admitidas para mantener consistencia interna.
5. **Criterios y precedencia:** Se aplicaron las reglas de [gallery.md](gallery.md) (exterior en color y luz diurna, torre y remate legibles, sin recorte u ocultación graves, calidad y tamaño suficientes). Cuando concurrieron varios defectos se registró una única razón principal siguiendo la precedencia: `reject_subject` > `reject_light` (incluye falta de color B&N/sepia, noche/crepúsculo, atardecer acusado, contraluz o niebla/calima que vela la lectura) > `reject_crop` (corte u ocultación grave de la torre, la base o el remate) > `reject_scale` > `reject_quality` (desenfoque, ruido/baja nitidez, marcas de agua, marcos, reflejos en cristal, inclinación extrema, filtros agresivos u objetos intrusivos en primer plano).

## Conteos

| Decisión | Casos | % | Motivos predominantes observados |
|---|---:|---:|---|
| `no_obvious_defect` | 47 | 18,4 % | Exterior en color y luz diurna (soleada o nublada), torre y remate legibles, sin defecto grave evidente |
| `reject_scale` | 68 | 26,6 % | Faro diminuto, muy lejano o estrecho en panorámicas costeras, aéreas o con primer plano dominante |
| `reject_light` | 44 | 17,2 % | Blanco y negro o sepia (21), noche/crepúsculo/atardecer, contraluz severo/silueta o niebla/calima densa |
| `reject_crop` | 42 | 16,4 % | Primer plano de linterna o base cortada, remate oculto o torre tapada por árboles, edificios, vallas, roca, malla de obra (`#110`) o vehículos |
| `reject_subject` | 40 | 15,6 % | Planos/dibujos técnicos, interiores, sellos, cartas, placas, grabados, paisajes/playas sin faro, toma cenital (`#160`), torre telecom (`#121`) y réplica (`#129`) |
| `reject_quality` | 15 | 5,9 % | Desenfoque/ruido severo, marcas de agua (`#059`), marco blanco (`#118`), alas de avión o reflejos en cristal, inclinación extrema (`#150`), viñeteado/filtro oscuro (`#205`), dedo en esquina (`#155`) u objetos/multitud dominantes en primer plano (`#039`, `#126`, `#251`) |
| **Total** | **256** | **100,0 %** | **47 admitidas (18,4 %) · 209 rechazadas (81,6 %)** |

Por rango en `targets.csv`, las 47 entradas `no_obvious_defect` se reparten en 23/115 (rango 1), 7/63 (rango 2), 9/46 (rango 3), 8/30 (rango 4) y 0/2 (rango 5), y cubren **26** de los 67 países del lote (principales: `US` 9, `CA` 5, `FR` 5, `DE` 2, `DK` 2, `GB` 2, `IE` 2, `NL` 2; otros 18 países con 1).

## Limitaciones

- **Sin lector humano ni validez poblacional:** La clasificación refleja únicamente la inspección visual de un agente de IA sobre una muestra dirigida de recuperación de cobertura. Cualquier promoción final de publicación o estimación formal de precisión requiere revisión humana independiente y no modifica los controles ciegos de atributos ni la calibración.
- **Sin verificación de identidad ni vigencia:** Por cegamiento no se comprobaron los nombres oficiales de cada `station_id` ni la correspondencia geográfica o histórica. Una miniatura admitida puede seguir correspondiendo a una ayuda menor, a otra torre del mismo enclave, a un edificio sustituido o a una réplica no delatada por el título ni por la imagen.
- **Subjetividad en casos frontera y razón única:** Cuando coexisten defectos (por ejemplo, escala pequeña y contraluz, o blanco y negro y recorte), la etiqueta elegida depende de la regla de precedencia. Existen casos límite relevantes entre `no_obvious_defect` y rechazo:
  - *Escala media-amplia:* admitidas `#017`, `#019`, `#023`, `#036`, `#172`, `#237`, `#242` frente a descartadas `#013`, `#070`, `#114`, `#116`, `#174`, `#187`.
  - *Luz nublada, sombra o contraluz moderado:* admitidas `#028`, `#060`, `#108`, `#248`, `#253` frente a descartadas `#088`, `#152`.
  - *Ocultación parcial o recorte en edificios anexos / entorno:* admitidas `#064`, `#069`, `#071`, `#072`, `#140`, `#168`, `#176`, `#193`, `#201`, `#214`, `#235` frente a descartadas `#156`, `#194`, `#203`, `#228`, `#229`, `#251`, y `#155` (punta de dedo en la esquina inferior izquierda, descartada como `reject_quality`).
- **Escala de inspección y espacios de color:** Las valoraciones se realizaron sobre miniaturas de 500 px de ancho, no sobre los originales de Commons. La única imagen `CMYK` (`#025`) se convirtió a `RGB` con Pillow sin perfil ICC adicional; presentó colores naturales coherentes y fue descartada por escala (`reject_scale`). Los archivos temporales y notas de auditoría por índice permanecen únicamente en `_local/blind_054/`.
