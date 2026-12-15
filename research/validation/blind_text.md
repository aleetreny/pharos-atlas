# Lectura ciega de descripciones hidrográficas (`blind_text`)

> **Naturaleza de la anotación:** Esta es una **lectura ciega realizada por IA** (agente revisor **Gemini 4 Neon**), **no una lectura humana**. No debe presentarse como anotación humana ni como verdad terreno independiente de sesgos de modelo.

## 1. Protocolo

- **Fecha:** 2026-12-15.
- **Entrada:** `data/processed/research_only/blind_pairs/text/tasks.csv` (500 casos únicos; SHA-256: `bfcd01f9684865d8d5d55263806daff8a02513516a977098cee1d1af8726843a`).
- **Salida:** `research/validation/blind_text.csv` (cabecera `case,base,pattern,shape`, mismo orden exacto de filas que `tasks.csv`, 501 líneas con fin de línea LF, 23.693 bytes, sin repetir las descripciones; SHA-256: `6ea388af35ad31c13cc32821ba5a2ec6f67b9744345a1d159aa17942446c24bc`).
- **Vocabulario:** exclusivamente las constantes `CORE` del inicio de `pipeline/attributes.py` (líneas 9–41), sin consultar el resto del archivo ni ninguna otra muestra, imagen, código, nombre de faro, modelo o etiqueta previa.
- **Método:** lectura directa ciega caso por caso (en 10 lotes de 50 filas guardados temporalmente en `_local/blind_text/`), seguida de una revisión manual completa fila a fila de consistencia y validación automatizada de integridad, vocabulario, orden exacto y recuentos con `/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python`. **Sin heurísticas ni parsers automáticos** para asignar etiquetas. Sin red, sin Modal y sin subagentes.

## 2. Criterios aplicados y casos límite

- **Objetivo de evaluación:** únicamente color principal (`base`), patrón (`pattern`) y forma (`shape`) del cuerpo principal de la torre (o de la estructura soporte principal cuando no existe torre separada). Se usan solo valores exactos de `CORE` y `unknown` en ausencia de dato explícito.
- **Elementos ignorados:** linterna, cúpula, cuarto de linterna, domo, radomo, cubierta/techo, remate superior (*top* sin mención de patrón en el fuste), superestructura, galería/barandilla, balcón, plataforma (incluida de helicóptero), zócalo/base, pilar o muelle de cimentación, pilotes, cajón (*caisson*), *crib* o pedestal cuando sostienen una torre, edificio auxiliar/vivienda/caseta/fuerte cuando existe torre, y todos los *dayboards*/*daymarks* (incluidos códigos USCG como `SG`, `TR`, `NB`, `NR`, `NG`, `NW` y las franjas/marcas pintadas sobre el propio *daymark*).
- **Color (`base`):**
  - Se acepta solo color explícito en `CORE` (incluyendo la grafía `grey` como `gray`). No se infiere color a partir del material (granito, ladrillo, piedra, hormigón, madera, metal, mampostería).
  - Tonos fuera del vocabulario `CORE` (`buff`, `beige`) se anotan como `unknown`.
  - Cuando aparecen dos colores en igualdad o particiones simétricas por mitades/tercios sin color base dominante explícito, `base` se anota como `unknown`.
  - Las entradas descritas únicamente mediante una linterna (o linterna y zócalo) quedan como `unknown` en los tres campos al ignorarse ambos elementos.
- **Patrón (`pattern`):**
  - `CORE` no incluye categoría `solid`; las torres lisas o sin patrón explícito reciben `unknown`.
  - `band`/`bands` sin dirección explícita se codifican como `horizontal bands` (así como la franja horizontal central o particiones en tres tercios horizontales).
  - `stripe`/`stripes` sobre la torre (sin dirección diagonal/espiral ni pertenencia a un *daymark*) se codifican como `vertical stripes` según la convención hidrográfica estándar (NGA/USCG/IALA).
  - `spiral` se codifica como `diagonal or spiral`; `checkered` como `checkerboard`; `diamonds` (en el cuerpo de la torre) como `diamonds`.
  - `other pattern` se reserva a particiones bicolores horizontales del fuste (mitad inferior/superior o porción superior/inferior contrastada) y esquinas contrastadas.
  - Una banda alrededor del zócalo/base se ignora; el simple remate de color en *top* no se fuerza a patrón.
- **Forma (`shape`):**
  - Torre sin forma explícita se anota como `unknown` (también *tower* truncada sin geometría y soportes genéricos como *post*, *mast*, *pylon*, *pile*, *dolphin*, *beacon*, *structure*, *pedestal*, *block* sin adjetivo cuadrado, *pillar* sin adjetivo redondo, *silo*, *tank*, *chapel*, *spire*, *bridge*).
  - `octagonal` (incluyendo erratas evidentes), `pentagonal`, `hexagonal` y `multi-sided` se mapean a `polygonal`; `square` (incluyendo errata evidente), `rectangular` y `four-sided` a `square or rectangular`; `round`, `circular`, `cylindrical`, `column` y `pipe` a `round or cylindrical`; `truncated conical` a `conical`; `skeleton`, `framework` y `tripod` a `skeletal`; `pyramidal`/`truncated pyramidal` a `pyramidal`.
  - `house` se asigna solo cuando la estructura principal sin torre separada es una vivienda, casa, caseta, cobertizo o edificio (*house*, *dwelling*, *hut*, *shed*, *building*). Si coexisten vivienda y torre, se ignora la vivienda y se evalúa la torre.
  - Precedencia en formas compuestas del mismo cuerpo: `skeletal` > `house` (sin torre) > `pyramidal` > `conical` > `polygonal` > `square or rectangular` > `round or cylindrical` > `unknown`. Una torre con dos tramos de forma distinta (inferior cónico, superior cilíndrico) queda como `unknown`. En una entrada con forma compuesta `round pyramidal`, prevalece `pyramidal` sin extrapolar `conical`. Cuando el único soporte descrito con el patrón es un *crib* explícitamente cónico, se conserva `conical`.

## 3. Recuentos

- **Total de casos:** 500
- **Los 3 atributos explícitos (`!= unknown`):** 89 (17,8 %)
- **Al menos 1 atributo explícito:** 456 (91,2 %)
- **Los 3 atributos `unknown`:** 44 (8,8 %)

### `base` (378/500 explícitos · 75,6 %)

| Valor | Casos | % |
|---|---:|---:|
| `white` | 266 | 53,2 % |
| `unknown` | 122 | 24,4 % |
| `red` | 46 | 9,2 % |
| `gray` | 23 | 4,6 % |
| `black` | 21 | 4,2 % |
| `brown` | 9 | 1,8 % |
| `yellow` | 6 | 1,2 % |
| `green` | 5 | 1,0 % |
| `blue` | 1 | 0,2 % |
| `orange` | 1 | 0,2 % |

### `pattern` (142/500 explícitos · 28,4 %)

| Valor | Casos | % |
|---|---:|---:|
| `unknown` | 358 | 71,6 % |
| `horizontal bands` | 103 | 20,6 % |
| `vertical stripes` | 25 | 5,0 % |
| `other pattern` | 7 | 1,4 % |
| `checkerboard` | 4 | 0,8 % |
| `diagonal or spiral` | 2 | 0,4 % |
| `diamonds` | 1 | 0,2 % |

### `shape` (345/500 explícitos · 69,0 %)

| Valor | Casos | % |
|---|---:|---:|
| `unknown` | 155 | 31,0 % |
| `round or cylindrical` | 109 | 21,8 % |
| `square or rectangular` | 54 | 10,8 % |
| `polygonal` | 54 | 10,8 % |
| `conical` | 48 | 9,6 % |
| `skeletal` | 44 | 8,8 % |
| `house` | 25 | 5,0 % |
| `pyramidal` | 11 | 2,2 % |

## 4. Comprobación de integridad

- Cabecera exacta `case,base,pattern,shape`: OK.
- 500 filas de datos (501 líneas físicas LF), sin espacios sobrantes ni saltos de línea internos: OK.
- Orden e identidad exactos de los 500 códigos `case` frente a `tasks.csv`, sin duplicados: OK.
- Todos los valores de `base`, `pattern` y `shape` pertenecen a `CORE` en `pipeline/attributes.py`: OK.
- Ausencia de frases descriptivas en `blind_text.csv`: OK.
