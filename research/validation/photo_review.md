# Revisión Visual Independiente y Ciega de 500 Fotografías (`photo_review.csv`)

> **Naturaleza de la revisión (aviso explícito):** Esta revisión ha sido realizada por un **agente multimodal de IA** mediante inspección visual directa y ciega de las fotografías, **NO por un anotador humano**. No sustituye una auditoría manual humana independiente para publicación definitiva, aunque sí constituye una etiqueta visual ciega libre de fugas respecto a predicciones del pipeline, textos hidrográficos, nombres de archivo o metadatos.

---

## 1. Alcance y Protocolo de Ceguera

- **Muestra revisada:** Las **500 fotografías** referenciadas por `sha1` en `research/validation/paired.csv`, leídas desde los ficheros originales de hasta 500 px en `data/raw/commons/thumbs/<sha1>.img` (0 ausentes, 0 ilegibles; anchos 200–500 px, mediana 500 px; altos 132–1023 px, mediana 375 px).
- **Aislamiento estricto (ceguera):**
  - De `research/validation/paired.csv` se leyó **exclusivamente la columna `sha1`**. No se consultaron predicciones de modelos, columnas de texto (`structure`), banderas previas (`chromatic`), nombres de faro, títulos, categorías ni metadatos `.meta.json`.
  - No se utilizó ninguna heurística numérica de píxeles (ni saturación, ni histogramas RGB/HSV, ni detectores de escala de grises) para asignar ni corregir etiquetas.
  - Los 500 `sha1` se permutaron de forma determinista (`seed = 20261215`) en índices anónimos `#001`–`#500` antes de generar las hojas de contacto (`_local/photo_blind/index_map.json`), evitando sesgos de orden o agrupación presentes en `paired.csv`. Al exportar `research/validation/photo_review.csv`, las filas se devolvieron al orden exacto de `paired.csv`.
- **Inspección visual efectiva:**
  - Todas las imágenes se transpusieron según EXIF (`ImageOps.exif_transpose`) y se montaron sin recorte (conservando relación de aspecto sobre fondo gris neutro `#767676` en celdas de 450×450 px) en **42 hojas de contacto numeradas** (`_local/photo_blind/sheets/sheet_01.jpg` a `sheet_42.jpg`, 12 imágenes por hoja en rejilla 4×3; 8 en la hoja 42).
  - Se abrieron y examinaron visualmente **las 42 hojas completas una por una** (500/500 fotografías).
  - Adicionalmente, se renderizaron y abrieron a **resolución nativa completa** **162 fotografías individuales** (`_local/photo_blind/singles/img_*.jpg`) en casos con facetas poligonales finas, patrones ambiguos, estructuras compuestas, baja resolución o encuadres límite.
- **Validación automática de esquema:** Al guardar y exportar se verificó programáticamente que las 500 filas coinciden 1 a 1 con los `sha1` de `paired.csv`, que todos los valores pertenecen exactamente a los vocabularios `CORE` de `pipeline/attributes.py` y que ningún registro con `visibly_monochrome = 1` asigna un color distinto de `unknown` en `base`.

---

## 2. Criterios Operativos Aplicados

Se siguieron estrictamente las definiciones de la tarea y el vocabulario exacto `CORE` de `pipeline/attributes.py`:

1. **`exterior_candidate` (`0` / `1`):**
   - `1`: fotografía exterior real (no mapa, dibujo ni grabado), con iluminación diurna natural (no nocturna, crepuscular oscura ni silueta fuertemente a contraluz con iluminación artificial dominante), donde la torre del faro (o la casa-faro cuando la linterna se integra en la vivienda) es claramente visible, no lejana, sin obstrucciones graves (árboles, edificios, vallas, barcos o carteles grandes ocultando una porción sustancial del fuste) ni recortes fuertes (por ejemplo, primeros planos solo de la linterna).
   - Nota de diseño: las fotografías exteriores diurnas nítidas en blanco y negro o sepia históricas se mantuvieron con `exterior_candidate = 1` y `visibly_monochrome = 1` (`n = 26`) porque `visibly_monochrome` es una columna independiente; así el análisis posterior puede evaluar forma/patrón sobre todas las exteriores limpias (`n = 360`) y color exclusivamente sobre `exterior_candidate == 1` y `visibly_monochrome == 0` (`n = 334`).
2. **`visibly_monochrome` (`0` / `1`):**
   - `1` únicamente por observación visual directa de fotografía o ilustración en blanco y negro, escala de grises o monocromo sepia sin separación cromática real de la escena. Siempre fuerza `base = "unknown"`.
3. **`base`** (`unknown`, `white`, `red`, `black`, `green`, `yellow`, `gray`, `brown`, `blue`, `orange`):
   - Color principal del cuerpo de la torre únicamente (ignorando linterna, barandilla, tejado, molduras, ventanas, edificios anexos y paneles *dayboard*).
   - Se asigna `unknown` en todas las imágenes monocromas (`visibly_monochrome = 1`), escenas nocturnas/floodlight/siluetas, torres lejanas/ocultas, torres con reparto aproximadamente equitativo (~50/50) entre dos o más colores (por ejemplo bandas alternas iguales blanco/rojo o blanco/negro, o mitades iguales superior/inferior) y mamposterías naturales o revocos ambiguos entre blanco sucio, gris y marrón/crema.
4. **`pattern`** (`unknown`, `horizontal bands`, `vertical stripes`, `diagonal or spiral`, `checkerboard`, `diamonds`, `other pattern`):
   - Siguiendo `pipeline/attributes.py`, las torres lisas/monocolor, las que solo presentan una parte superior o base de otro color, los sillares o esquinas arquitectónicas sin patrón pintado y los casos dudosos u ocultos usan `unknown`.
   - `horizontal bands` requiere al menos una banda horizontal diferenciada en el cuerpo del fuste o bandas alternas; `vertical stripes` incluye franjas verticales o facetas verticales alternas; `other pattern` recoge patrones deliberados distintos (mural figurativo completo, triángulos/marcas geométricas pintadas sobre el fuste).
5. **`shape`** (`unknown`, `round or cylindrical`, `conical`, `square or rectangular`, `polygonal`, `skeletal`, `pyramidal`, `house`):
   - `round or cylindrical`: sección circular recta o con estrechamiento mínimo; `conical`: sección circular con conicidad clara y marcada de base a cúspide; `polygonal`: sección poligonal con aristas/caras planas visibles (>4 lados, típicamente octogonal); `square or rectangular`: fuste de 4 lados recto o ligeramente ataludado; `pyramidal`: torre maciza de 4 lados con marcado estrechamiento piramidal; `skeletal`: estructura abierta de celosía, pórtico o patas tubulares/hormigón visibles; `house`: vivienda/edificio con linterna integrada directamente en tejado o hastial sin fuste independiente prominente; `unknown`: no observable o dudoso.

---

## 3. Recuento Real (`N = 500`)

### 3.1 Resumen binario (`exterior_candidate` × `visibly_monochrome`)

| `exterior_candidate` | `visibly_monochrome = 0` (color) | `visibly_monochrome = 1` (monocromo) | Total |
|---|---:|---:|---:|
| **`1` (candidata hero exterior diurna)** | **334** | **26** | **360** (72,0 %) |
| **`0` (excluida como hero)** | **137** | **3** | **140** (28,0 %) |
| **Total** | **471** (94,2 %) | **29** (5,8 %) | **500** (100,0 %) |

### 3.2 Motivo principal de exclusión en `exterior_candidate = 0` (`n = 140`)

Desglose aproximado según la causa dominante registrada durante la inspección ciega:

| Motivo principal de exclusión (`exterior_candidate = 0`) | Conteo |
|---|---:|
| Torre lejana o pequeña en paisaje/panorámica amplia (o sujeta a elemento dominante en primer plano) | 48 |
| Obstrucción grave (árboles, edificios, muros, vallas, embarcaciones o cableado) | 46 |
| Sin torre visible / paisaje vacío o punto diminuto ilegible en el horizonte | 17 |
| Baliza menor/poste/panel *dayboard* o cartel de advertencia (`KABEL`) cubriendo el cuerpo | 12 |
| Nocturna o crepuscular/contraluz con iluminación artificial | 7 |
| Recorte fuerte (primer plano de linterna o parte superior únicamente) | 5 |
| Mapa o grabado/ilustración no fotográfica (2 mapas cartográficos + 1 grabado antiguo) | 3 |
| Otros (baliza esquelética diminuta en escollo; torre pequeña relegada en esquina de estación) | 2 |
| **Total `exterior_candidate = 0`** | **140** |

### 3.3 Distribución exacta por atributo `CORE`

#### `base`

| Valor `CORE["base"]` | Todas (`N = 500`) | `exterior_candidate = 1` (`n = 360`) | `exterior_candidate = 1` y color (`n = 334`) |
|---|---:|---:|---:|
| `white` | 276 | 205 | 205 |
| `unknown` | 114 | 61 | 35 |
| `gray` | 39 | 33 | 33 |
| `red` | 31 | 28 | 28 |
| `brown` | 22 | 20 | 20 |
| `black` | 6 | 5 | 5 |
| `yellow` | 5 | 4 | 4 |
| `green` | 4 | 2 | 2 |
| `orange` | 3 | 2 | 2 |
| `blue` | 0 | 0 | 0 |
| **Total** | **500** | **360** | **334** |

#### `pattern`

| Valor `CORE["pattern"]` | Todas (`N = 500`) | `exterior_candidate = 1` (`n = 360`) | `exterior_candidate = 1` y color (`n = 334`) |
|---|---:|---:|---:|
| `unknown` | 401 | 285 | 260 |
| `horizontal bands` | 83 | 59 | 59 |
| `vertical stripes` | 9 | 9 | 9 |
| `diagonal or spiral` | 3 | 3 | 3 |
| `other pattern` | 3 | 3 | 3 |
| `diamonds` | 1 | 1 | 0 |
| `checkerboard` | 0 | 0 | 0 |
| **Total** | **500** | **360** | **334** |

*(Nota: el único caso de `diamonds` corresponde a una fotografía histórica en blanco y negro con patrón de rombos claramente visible y `base = "unknown"`.)*

#### `shape`

| Valor `CORE["shape"]` | Todas (`N = 500`) | `exterior_candidate = 1` (`n = 360`) | `exterior_candidate = 1` y color (`n = 334`) |
|---|---:|---:|---:|
| `round or cylindrical` | 197 | 149 | 142 |
| `unknown` | 69 | 3 | 2 |
| `square or rectangular` | 62 | 52 | 49 |
| `conical` | 59 | 56 | 52 |
| `polygonal` | 58 | 52 | 47 |
| `skeletal` | 25 | 22 | 20 |
| `pyramidal` | 15 | 14 | 13 |
| `house` | 15 | 12 | 9 |
| **Total** | **500** | **360** | **334** |

---

## 4. Limitaciones y Casos Frontera

1. **Revisión por agente, no humana:** Aunque la inspección fue estrictamente ciega y visual sobre cada fotografía (incluyendo 162 ampliaciones a resolución nativa), la etiqueta procede de un único agente de visión por ordenador y no de doble anotación humana con acuerdo inter-evaluador (Cohen's κ). Pueden existir sesgos sistemáticos compartidos con otros modelos multimodales.
2. **Resolución máxima de 500 px:** Algunas miniaturas de Commons tienen dimensiones reducidas (hasta 200×132 px). A esa escala, las aristas suaves de torres octogonales/poligonales frente a cilíndricas o cónicas pueden resultar difíciles de distinguir en iluminación plana.
3. **Fronteras inherentes al vocabulario `CORE`:**
   - **`round or cylindrical` vs. `conical`:** Muchas torres circulares históricas tienen un ligero estrechamiento estructural; aquí `conical` se reservó a conicidades claramente marcadas, pero la frontera es gradual.
   - **Torres bicolores equitativas y piedra/ladrillo natural:** En bandas alternas 50/50 o mitades de igual altura (ej. mitad inferior blanca, superior negra o marrón), elegir un único `base` sería arbitrario y se codificó `unknown` (35 casos en color `exterior_candidate = 1`). Asimismo, el ladrillo rojizo-marrón y la piedra caliza beige-gris presentan fronteras difusas entre `red`/`brown` y `white`/`gray`/`brown`.
   - **Sobrecarga de `pattern = "unknown"`:** El esquema `CORE["pattern"]` no separa «torre lisa» de «patrón no observable»; ambos comparten la etiqueta `unknown` conforme a `pipeline/attributes.py`.
   - **Estructuras híbridas:** Faros *screw-pile* (vivienda sobre pilotes metálicos), torres con base abierta en pórtico y fuste superior macizo, y torretas integradas en edificios (*house* vs. `square or rectangular` / `skeletal`) admiten interpretaciones alternativas según se priorice la subestructura o el cuerpo principal.
   - **Vista única y múltiples estructuras:** Una sola fotografía puede ocultar franjas en caras no visibles o mostrar dos ayudas distintas en un mismo encuadre (codificadas conservadoramente como `unknown` cuando ambas tienen protagonismo equivalente).
4. **Criterio de `exterior_candidate` en fotos históricas monocromas:** Se mantuvieron como `exterior_candidate = 1` las 26 fotografías exteriores diurnas nítidas en B&N/sepia; si un consumidor exige exclusivamente fotos hero en color para el frontend, debe filtrar conjuntamente `exterior_candidate == 1` y `visibly_monochrome == 0` (`n = 334`).

---

## 5. Artefactos Generados

- Etiquetas ciegas: `research/validation/photo_review.csv` (500 filas + cabecera; columnas `sha1,exterior_candidate,visibly_monochrome,base,pattern,shape`).
- Este informe: `research/validation/photo_review.md`.
- Temporales de inspección (fuera de entregables): `_local/photo_blind/` (42 hojas de contacto, 162 ampliaciones individuales, mapa de índices ciego y scripts auxiliares).
