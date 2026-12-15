# USLSS · Segunda lectura visual independiente

Un agente de IA realizó esta lectura a ciegas. No hubo revisión humana. La transcripción conserva las lecturas del agente para un cotejo posterior. El control de cobertura no mide la exactitud de las cifras.

## Muestra y procedimiento

Se usaron los diez volúmenes principales de `sample.csv`, cinco secciones por ejercicio. Se excluyó la copia de 1884 marcada como `duplicate` (`annualreportope04servgoog`). El año es el ejercicio fiscal de la muestra. La página se cuenta desde 1 en el PDF, con independencia del folio impreso.

Tras la lectura de la documentación obligatoria, las únicas entradas para localizar las tablas fueron `sample.csv`, `layout.csv` y `sources.csv` de `pipeline/monthly_corpus/`. Las cifras proceden de las páginas visibles de los PDF locales de `data/raw/archives/volumes/`. Se renderizaron con `pdftoppm` en gris a 480 o 500 ppp, con recortes y ampliaciones para inspección visual y recortes adicionales a 1.500 ppp en casos dudosos. La localización de los recortes se ajustó mirando las imágenes.

El agente leyó cada fila de izquierda a derecha, incluido el total impreso, y registró los valores como cadenas. Python se usó para preparar las imágenes, organizar las lecturas en formato largo, comprobar las claves y obtener las huellas. No se emplearon OCR, capa de texto del PDF, etiquetas previas, resultados procesados, reglas de reconocimiento de cifras ni reconstrucción por sumas. No se realizó ninguna conciliación aritmética ni comparación con otra extracción.

## Convenciones y cobertura

- La clave es `fiscal_year,pdf_page,row,column`. Las columnas numéricas se numeran desde 1 y se excluye el rótulo del mes. Hay nueve columnas hasta 1884 y diez a partir de 1888 en esta muestra.
- Se conservan los doce meses, de `jul` a `jun`, y la fila `total` en cada página. Solo las páginas 99 y 126 de 1876 llevan también una fila `unknown`, inmediatamente antes del total.
- En `value` se omiten las comas de millares y los espacios tipográficos. Se conserva el punto decimal y cada cifra decimal impresa, incluidos los ceros finales. Un punto aislado (`.`) representa el relleno, incluso cuando ocupa una fila entera. No equivale a un cero transcrito.
- Un signo `?` ocupa la celda completa cuando la ampliación no permite una lectura suficientemente clara. Las manchas, los tipos pegados y los bloques borrosos también pueden producir errores en cifras que parecían legibles.

El CSV contiene 6.128 claves únicas en 652 filas impresas de 50 páginas. Se verificó tras releerlo que no hay claves ausentes, sobrantes o repetidas ni valores vacíos. Se registraron 5.012 enteros, 58 cifras con decimales, 1.044 rellenos y 14 celdas ilegibles.

### Celdas pendientes de cotejo

| Ejercicio | Página PDF | Fila y columna |
|---|---|---|
| 1882 | 312 | `jun` (2) |
| 1888 | 401 | `jun` (10) |
| 1888 | 415 | `aug` (9), `total` (10) |
| 1896 | 396 | `aug` (6) |
| 1896 | 404 | `jul` (1), `jul` (8) |
| 1896 | 410 | `sep` (8), `feb` (7) |
| 1896 | 424 | `aug` (10), `nov` (10), `dec` (10), `feb` (10), `apr` (10) |

## Integridad

SHA-256 de `uslss_second.csv` (UTF-8, separador coma, saltos LF) — `4bdff6ff2751f84e24c3a04a62375cded7032dd5b55f153ddee341cfffe1f51a`

Las páginas figuran en el orden de las columnas de la muestra, desde Atlántico y golfo hasta alta mar y aguas extranjeras.

| Ejercicio | Volumen | Páginas PDF | SHA-256 del PDF local |
|---|---|---|---|
| 1876 | `annualreportope07servgoog` | 99, 107, 112, 119, 126 | `b7b591c65671c856877812a288eb22b287d5b8493bafce0d981de4a5117c4dc3` |
| 1879 | `lifesavingservic00unitrich` | 174, 182, 188, 196, 203 | `fcf1dad368281598d850291a394975fd4f062cf3aa7b7e5d9cc868731d0675df` |
| 1880 | `lifesavingservic01unitrich` | 200, 208, 214, 222, 229 | `ad977c0eccd530b4403258a725682de859c2b1d0ce4f0aa9bba4de62e3de29e2` |
| 1881 | `lifesavingservic03unitrich` | 262, 270, 277, 285, 293 | `a6cf8234ac6a82ee39f0a4346a780036a1aa5c3b999631496e391e1751c9968e` |
| 1882 | `annualreportope02servgoog` | 312, 320, 327, 335, 343 | `6449426fe5aec74bb6f1cb8ccf80610d3b2cd1a4f543ac40871f3b7d424de214` |
| 1884 | `lifesavingservic10unitrich` | 351, 358, 364, 370, 376 | `5adbf6a8c6f900ce192769834eeb7c71a79a2efc1435d9b50e071be93c03b440` |
| 1888 | `annualreporto301888unit` | 401, 409, 415, 422, 429 | `a8d0bbe833abfb5800786a22b6e5b2632e2a796fff10f7851b16c0d8ccf1212e` |
| 1893 | `lifesavingservic08unitrich` | 291, 298, 304, 311, 318 | `38b8348a2099d2a212f3dff147fbc52090937ce81f9dca95aa83c515133c73da` |
| 1896 | `annualreportope05servgoog` | 396, 404, 410, 417, 424 | `dd722ca651adff08482cf0b9d63347404098bdd9f38e8d2696b86178fa4ec21c` |
| 1902 | `annualreportofun1902unit` | 363, 368, 373, 379, 385 | `f7f34ce307e5876edfb6e47dd0448b028396f1077b676c9159e0bf4b69f0408c` |

| Índice local | SHA-256 |
|---|---|
| `sample.csv` | `9c341e616493a581f37423b8f6cb301659d7f790dccd579d93835ca60e7c8411` |
| `layout.csv` | `90148e1c470fb54f6bf65896059d85d29e4b6f8aa9fed6280ff4dad2c929c9e4` |
| `sources.csv` | `dfe1aa38eb1b1a6c5f909320b910aa72150ee468b02f8494babbf16fc6fded8e` |
