# Ciclos de luz y sonido en las listas de Canadá, NGA y USCG

## Control de la compilación

El [lector](../pipeline/signals.py) acepta los dos órdenes de duración y acción, por ejemplo el de [USCG](https://www.navcen.uscg.gov/sites/default/files/pdf/lightLists/LightList_V5_2024.pdf#page=47). Se exige una secuencia íntegra, alternancia de sonido y silencio, cuenta correcta, tiempos positivos y cierre exacto del periodo. Un toque sin pausa explícita deja como silencio el resto del periodo. En un grupo no se imputan pausas. Solo se reduce una repetición si coincide en todos los pasos. El número entre paréntesis junto a la bocina corresponde al número de emisores. No duplica los toques.

En las listas NGA se comprueba la indicación de rumbo en la línea siguiente y se conserva el orden impreso. Un código Morse sin duraciones no permite reproducir la señal. Si consta letra con tiempos, se contrasta el número de elementos. En las letras con puntos y rayas se usa la pausa mayor para comprobar el orden cíclico y se exige que cada raya sea más larga que cada punto. La fase de referencia sigue siendo desconocida. Una segunda cabecera de emisor bloquea la reproducción para evitar mezclar aparatos. No se interpreta el mecanismo de activación como duración.

El control comparó el Parquet de 0.5.5 (`8e1a5c2dabcd7a8a3278c34a6358356ca88393e5e12f73036ede33a59b656d25`) y el de 0.5.6 (`a77b40613f0b338eb91da38b6f300a5a721a4dab7b478292da3669de85301e8e`) por `record_id`. Las 70.021 claves anteriores conservan los campos ajenos al audio. Se añade una fila sin luz con señal sonora, `lightListD11_1:229`. Las 539 reproducciones previas mantienen sus valores íntegros. Se recuperan 218, repartidas entre NGA (112) y USCG (106). Hay 757 ciclos publicados, 89 conflictos y 960 fichas acústicas con tiempos desconocidos. Al limitar a representantes del catálogo, 400 componentes de 380 estaciones tienen audio reproducible. No hay medición de frecuencia acústica, fase absoluta, potencia ni timbre real.

## Segunda lista de observación

Se verificaron las huellas de los 108 documentos de la [Guardia Costera de Canadá](https://www.notmar.gc.ca/publications/list-lights/) que aportan 8.761 registros. El [extractor de fases](../pipeline/canadian_signals.py) separa los 1.363 registros con eclipse y los 86 con bocina y duración. Hay 1.393 registros distintos. Se contrastan las duraciones en milisegundos sin redondear decimales y se rechazan filas interrumpidas, nombres de luces adicionales o características ambiguas. En las bocinas el periodo se obtiene de la suma de las fases impresas. No se cuenta como validación independiente de esa suma.

- 1.344 programas de luz tienen tantas fases como exige el ritmo y su suma coincide con el periodo de la ficha. Incluyen 858 soportes de torre o faro, 389 otras ayudas fijas, 81 enfilaciones y 16 boyas. Se apartan nueve con otra luz, cinco sin separación de letra Morse inequívoca, dos formatos decimales irregulares, dos características ambiguas y una discrepancia aritmética.
- En [Pachena Point](https://www.notmar.gc.ca/publications/list-lights/pac/pac66-en.php) los dos destellos de 370 ms y silencios de 1.250 y 5.500 ms suman 7.490 ms. La ficha da 7.500 ms. El estado es `count_or_period`, sin corrección de los 10 ms.
- Las 86 bocinas tienen secuencia completa. En total, 1.378 registros ofrecen algún programa. La vigencia, las limitaciones temporales y las notas de uso se consultan en el registro original.

## Contraste de ediciones

Se exige código de Almirantazgo único por fuente entre las fichas canadienses y luces NGA del catálogo, enlace concordante de los módulos de registros y vigencia, representante canadiense con posición sin conflicto, ambas distancias inferiores a 75 m y separación del segundo vecino de la estación superior a 100 m. No se selecciona por acuerdo de ritmo. Se enlazan 205 fichas de las 8.761 originales. Hay 161 con tabla de fases y 158 con al menos una secuencia utilizable. Las cifras de comparación usan únicamente pares elegibles y no aumentan el número de estaciones.

| Observación en NGA | Fichas con luz canadiense compilada | Iguales | Inicio rotado | Otra característica | Otro periodo | Otras fases | Sin programa NGA |
|---|---:|---:|---:|---:|---:|---:|---:|
| Duraciones impresas | 128 | 97 | 1 | 17 | 7 | 6 | 0 |
| Anchuras supuestas | 11 | 0 | 0 | 2 | 2 | 7 | 0 |
| Fija o isofase | 4 | 0 | 0 | 4 | 0 | 0 | 0 |
| Conflicto de tiempos | 3 | 0 | 0 | 0 | 0 | 0 | 3 |

A igualdad de característica y periodo con tiempos expresos, coinciden 98 de 104 admitiendo una rotación de ciclo completo por pares de luz y oscuridad. La rotación afecta a Kuhushan Point. No se reordenan los pasos publicados. Con anchuras supuestas no coincide ninguna de las siete comparables. La ficha canadiense permite consultar por separado las fases de [Seacow Head](https://www.notmar.gc.ca/publications/list-lights/atl/atl942-en.php), Nootka y [Holland Rock](https://www.notmar.gc.ca/publications/list-lights/pac/pac587-en.php) pese al conflicto en NGA.

De las 42 bocinas canadienses enlazadas, en 39 NGA ofrece un programa verificable. Las 39 coinciden en orden y duración de todas las fases, incluidas 30 recuperadas en este corte. En Powles Head, Race Rocks y Pulteney Point falta un ciclo NGA comparable. Las listas pueden compartir procedencia. Este contraste no mide el funcionamiento físico. La tabla no modifica los sectores, las cuencas, el ritmo ni la fecha de la versión NGA.

Los [ensayos de bocina](../pipeline/test_fog.py) comprueban casos negativos y vuelven a procesar cada entrada con audio de la entrega. Las [pruebas canadienses](../pipeline/test_canadian_signals.py) comprueban los documentos, claves, sumas y enlaces. Los extractos y controles se regeneran sin llamadas de red con `python -m pipeline.canadian_signals` tras generar señales y proyección.
