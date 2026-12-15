# Japón · Del encendido de una torre al primer servicio

Se revisaron **50 fechas de encendido** de la Japan Coast Guard (海上保安庁, JCG). Doce pasan al catálogo de estaciones como primer servicio documentado. Ocho caen entre 1800 y 1913. La revisión visual y documental la realizó un agente de IA, sin cotejo humano. La selección de la guía favorece faros destacados y las fechas recuperadas no acreditan el universo histórico japonés.

## Control documental

Las [38 fichas de la guía, páginas PDF 10 y 11](https://www.kaiho.mlit.go.jp/soshiki/koutsuu/kikaku/kourohyousikipanfu.pdf#page=10) se leyeron visualmente y se cotejaron contra la posición de cada palabra en el PDF. El [lector](../pipeline/japan.py) exige el número a la izquierda del topónimo y el encendido debajo de este. Una fecha de la columna adyacente invalida la comprobación. En 23 casos se verifica también la asociación de nombre y fecha en la [página 6 de otro folleto](https://www.kaiho.mlit.go.jp/soshiki/koutsuu/pamphlet/toudai_pamphlet.pdf#page=6). Es la misma agencia.

Otras doce fichas proceden de [Fukushima](https://www.kaiho.mlit.go.jp/02kanku/fukushima/gyomusyokai.htm), [Wakamatsu](https://www.kaiho.mlit.go.jp/07kanku/wakamatsu/koutsu/kourohyousiki.html), [séptimo distrito](https://www.kaiho.mlit.go.jp/07kanku/koutsu/) y [cuarto distrito](https://www.kaiho.mlit.go.jp/04kanku/contents/introduction/000078.html). Cada [decisión](validation/jcg_lights.csv) tiene una clave y el lector comprueba la [huella de la fuente](validation/jcg_sources.csv). Para verificar una fecha de la guía se necesita también que la JCG identifique ese año como primer encendido. En algunos casos solo la guía aporta el día y el mes. Por ejemplo, [Inubosaki](https://www.kaiho.mlit.go.jp/03kanku/choshi/page_aton/aton_inubosaki.html) documenta el 15 de noviembre de 1874. Para las tres primeras luces de las fichas de distrito basta el registro explícito de la propia JCG.

| Decisión | Fichas | Uso |
|---|---:|---|
| Primer servicio | 12 | Fecha de estación con testimonio |
| Solo encendido | 18 | Fecha de la ficha sin elevarla a primer servicio |
| Calendario anterior a 1873 | 9 | Era y día impresos, sin convertir a ISO |
| Falta identificación única | 6 | Pendientes de enlace |
| Luz tradicional anterior | 2 | Servicio moderno únicamente |
| Torre de madera anterior | 1 | Servicio posterior |
| Código en conflicto | 1 | Retenida para revisión |
| Nombre duplicado | 1 | Recuento provisional sin fecha |

La [Biblioteca Nacional de la Dieta](https://www.ndl.go.jp/koyomi/chapter1/s3.html) documenta la adopción del calendario gregoriano en 1873. Sumar una constante a la era Meiji puede incluso desplazar el año de una fecha del duodécimo mes. Se mantiene la fecha de Nojimasaki en la forma impresa.

El [cuarto distrito](https://www.kaiho.mlit.go.jp/04kanku/contents/introduction/000078.html) describe el fuego atendido de Sugashima y una señal japonesa anterior en Anorisaki. Se retienen las dos fechas de 1873 como encendidos modernos. El mismo registro identifica el 20 de noviembre de 1929 en Irago. Para Shionomisaki el [historial de la JCG](https://www.kaiho.mlit.go.jp/soshiki/koutsuu/W-Ato-N-Day.html) documenta una torre de madera de 1870, anterior al encendido de 1873 de la guía.

## Identidad y trazabilidad

Se comparan las etiquetas japonesas normalizadas mediante NFKC y las variantes 戶/戸, ケ/ヶ y 埼/崎. Se exige una identidad única, posición en Japón y ausencia de conflicto. El año de Wikidata queda fuera de la decisión. De los doce casos, diez permiten comparar P571 y los diez coinciden en el año. La muestra es pequeña y deliberada.

Para 鞍埼灯台 (Kurasaki) los QID Q11663876 y Q137825287 están a unos 33 m y solo el segundo enlaza la luz NGA 112-10868. Comparten recuento provisional. Se preservan las dos identidades sin transferir atributos ni adjudicar la fecha. Se volvió a calcular la proximidad a los partes marítimos con un único representante.

El anexo `separate/history/jcg.parquet` conserva las 50 decisiones, incluidos los documentos que motivaron exclusiones. El núcleo recibe solo los doce testimonios de primer servicio. La huella de evidencia usa número, nombre, fecha impresa y marcador de primer encendido separados por barras verticales. La fuente y la comprobación de antecedentes tienen huellas propias. Ninguna fecha habilita por sí misma una estimación causal.

Fuente y atribución de los hechos transformados por PharosAtlas · [海上保安庁, condiciones de uso](https://www.kaiho.mlit.go.jp/questions/post-1.html). Se conserva el enlace a cada original. Las imágenes y los documentos fuente quedan fuera de la entrega.
