# Control visual de 38 pasajes con `review & visibility & light`

**Lectura realizada por un agente de IA. No ha habido verificación humana ni se afirma causalidad.** El conjunto `data/processed/research_only/passages/passages.parquet` procede de una recuperación intencional de pasajes (`causal_eligible=False`) y no permite estimar incidencia ni efectos causales de los faros. Este control solo audita si el texto y los atributos de siniestro coinciden con los escaneos originales locales.

## Muestra y procedimiento

- **Entrada:** las **38 filas** con `review=True`, `visibility=True` y `light=True` en `data/processed/research_only/passages/passages.parquet` (SHA-256 `81554644d79d3771e7a17626dc51558457a20cd50aa381308465ac30a9da67f9`), correspondientes a **37 páginas únicas** de **11 volúmenes** (`annualreporto301888unit` p. 283 aporta dos líneas distintas, `L0` y `L2`). Todas proceden de `data/processed/transcripts/passages-03/request.json`.
- **Comprobación visual 1 a 1:** se inspeccionaron visualmente los **37 PNG originales** en `data/processed/transcripts/input/`. En entradas truncadas en salto de página, portadas/años de ejercicio, solapes internos o dígitos dudosos se renderizaron en `_local/passage_review/` **24 páginas adicionales y recortes a 400 ppp** directamente desde los 11 PDF locales (`data/raw/archives/volumes/`). No se modificó ningún código ni dato del repositorio.
- **Criterios estrictos:**
  1. Se separa siempre la hora y visibilidad **del siniestro** (varada/choque) frente a descubrimiento, aviso, rescate, reflotamiento, rotura posterior o fondeo previo.
  2. **Hora de mañana no equivale a noche:** cualquier hora `in the morning` o `A. M.` sin palabra literal de oscuridad/noche para el siniestro se clasifica como `morning_clock_only`, sin imputar crepúsculo ni noche.
  3. **Niebla frente a `clear` confirmado:** el término náutico `clear` (`piloted her all clear`, `keep their boat clear`, `drifted clear`, `worked clear`) no cuenta como tiempo despejado; se marca `event_visibility_verified=0` y `desconocido`.
  4. **Lugar impreso:** solo se registra topónimo o referencia relativa explícita al lugar del siniestro en el escaneo, sin imputar coordenadas ni asumir la columna de estación (`Station and locality`) como lugar de varada cuando la narración no lo indica.

## Recuentos principales (sobre las 38 filas)

| Dimensión | Recuento |
|---|---|
| Claves únicas `(volume, pdf_page, line)` verificadas y legibles (`scan_readable=1`) | **38 / 38** (0 duplicados internos entre las 38 filas) |
| Varada/choque verificado de un solo buque (`single_stranding_verified=1`) | **36 / 38** (`0`: 1 falso positivo sin varada —*Watchful*— y 1 entrada multi-buque con 2 varadas —*Ira H. Owen* y *Escanaba*—) |
| Fecha del siniestro dentro del ejercicio/año del volumen (`date_within_fy=1`) | **37 / 38** (`0`: *Iberian*, 30 oct. 1902, fuera del FY canadiense cerrado el 30 jun. 1902) |
| Hora o estado de luz **del siniestro** verificado (`event_time_verified=1`) | **31 / 38** (`0`: 7 filas — 6 sin hora de varada y 1 sin varada) |
| Visibilidad meteorológica **del siniestro** verificada (`event_visibility_verified=1`) | **33 / 38** (`0`: 5 filas — 3 `clear` náuticos, 1 niebla solo al fondeo previo, 1 sin varada) |
| Ambos verificados (`event_time_verified=1` y `event_visibility_verified=1`) | **28 / 38** (**26** si además `single_stranding_verified=1` y `date_within_fy=1`) |
| Luz explícita (`night_explicit` o `daylight_explicit`) + visibilidad verificada + varada única + dentro de FY | **13 / 38** (3 noche despejada, 7 noche con niebla, 1 día despejado, 2 día con niebla) |
| Lugar impreso (`location_basis`) | `named_feature` **22** · `station_relative_only` **12** · `desconocido` **4** |
| Fidelidad de transcripción (`transcript_issue`) | `ninguno` **20** · `truncado_o_sin_cabecera` **10** · `error_y_truncado` **5** · `error_ocr_o_inferido` **3** |

### Matriz luz/hora del siniestro × visibilidad (38 filas; entre paréntesis, las 35 con varada única y dentro de FY)

| `event_light_category` | `clear_confirmed` | `fog` | `desconocido` | Total |
|---|---:|---:|---:|---:|
| `night_explicit` | 4 (3) | 7 (7) | 1 (1) | **12 (11)** |
| `daylight_explicit` | 1 (1) | 2 (2) | 0 (0) | **3 (3)** |
| `morning_clock_only` | 1 (1) | 9 (8) | 2 (2) | **12 (11)** |
| `afternoon_evening_clock_only` | 1 (1) | 3 (3) | 0 (0) | **4 (4)** |
| `desconocido` (`event_time_verified=0`) | 0 (0) | 5 (5) | 2 (1) | **7 (6)** |
| **Total** | **7 (6)** | **26 (25)** | **5 (4)** | **38 (35)** |

## Hallazgos críticos del control visual

1. **Contaminación sistemática por hora/luz de rescate, aviso o rotura posterior:**
   - **6 varadas sin hora ni estado de luz propios** (`event_time_verified=0`): *William C. Wickham* (`annualreportope02servgoog` p. 162, solo `at high-water`; 9 p.m. fue el abordaje), *Bawnmore* (`annualreportope05servgoog` p. 84, `midnight` fue la llegada del rescate), *Irrawaddy* (`annualreportope05servgoog` p. 115, `that night` fue el 18 nov., 9 días después), *Assyria* (`india.history.resource.108909` p. 455, `2-10 A.M.` fue el paso por el buque-faro Eastern Channel aguas abajo y `aground for 18 hours` antes de las 8 p.m. contradice esa hora; no se imputa), *Lydia B* (`lifesavingservic01unitrich` p. 61, 7 a.m. fue el descubrimiento y `before noon` el reflotamiento) y *Sandringham* (`lifesavingservic03unitrich` p. 133, 7:30 p.m. fue la llegada del bote).
   - **Varadas diurnas o vespertinas activadas por menciones nocturnas posteriores:** *R. A. Allen* (varó tras el mediodía del 3 jul., se rompió la noche del 6), *Jane A. Falkenburg* (varó a las 3 p.m., rescate hacia medianoche), *J. G. Conner* (3 p.m., reflotada antes de medianoche), *Clydesdale* (5 p.m., reflotada de noche), *Sarah and Ellen* (5 p.m., desguace acabado de noche 3 días después) y *Cuba* (6:45 p.m. el 22 jun., reflotada antes del alba).
   - **Fondeo nocturno frente a varada matinal:** *Artist* (`annualreporto301888unit` p. 264) fondeó de noche con niebla espesa, pero embarrancó **a las 7 a.m.** tras rolar el viento; la visibilidad a las 7 a.m. no está confirmada (`event_visibility_verified=0`).

2. **Hora de mañana (`morning_clock_only`, 12 filas — nunca equiparada a noche):**
   - **4 horas claramente matinales (6–8 a.m.):** *Selkirk* (7 a.m.), *Artist* (7 a.m.), *Resumption* (8 a.m.) y *San Marcus* (6 a.m.).
   - **8 horas de madrugada (12:05–5:00 a.m.) sin palabra literal de noche en el siniestro:** *Simon J. Murphy* (12:05 a.m.), *St. Paul* (1:30 a.m.), *Eva L. Leonard* (2 a.m., despejado), *Haroldine* (3 a.m.), *Cheseborough* (3 a.m.), *Pearl Nelson* (4 a.m.), *Skylark* (4:30 a.m.) e *Ira H. Owen* (5 a.m.). Aunque en varios casos el rescate al alba o una señal Coston sugieren oscuridad previa, se conservan como hora de reloj sin imputar `night_explicit`.

3. **Falsos positivos de siniestro, de `clear` y entrada multi-buque:**
   - **Falso positivo sin varada:** *Watchful* (`annualreportope02servgoog` p. 70, iniciada en p. 69) fondeó a las ~4 p.m. para **evitar** dar en las rocas de Brown's Ledges y salió indemne; el filtro saltó por `total wreck` (hipotético), `worked clear` (maniobra) y `anchored for the night` (después).
   - **Multi-buque en una fila:** `annualreporto301888unit` p. 122 incluye dos varadas (*Ira H. Owen* a las ~5 a.m. con niebla espesa y *Escanaba* al intentar remolcarla, sin hora ni visibilidad propias).
   - **3 falsos positivos de `clear` náutico (sin visibilidad atmosférica):** *William C. Wickham* (`piloted her all clear`), *Pearl Nelson* (`keep their boat clear`) y *Julia* (`having drifted clear`, además fue impacto contra rompeolas antes de asentarse anegada).
   - **Solo 4 filas con `night_explicit` + `clear_confirmed`** (3 dentro de FY): *City of Ellsworth* (p. 90, sin error en visibilidad pero falta `, of Ellsworth`), *Cephas Starrett* (p. 241), *Govino* (p. 556, extracto a mitad de frase de 4 pp. y con hipótesis atmosférica del capitán en la parte superior de p. 556 frente al dictamen de `clear night` del tribunal), más *Iberian* (p. 55, fuera de FY).

4. **Ejercicio fiscal (FY) y duplicado de 1884:**
   - **Fuera de FY:** *Iberian* (`1903v37i8p21_0139` p. 55) varó el **30 de octubre de 1902**, fuera del ejercicio fiscal canadiense cerrado el **30 de junio de 1902** (p. 35), al haberse anexado las investigaciones del otoño de 1902 antes de la remisión de diciembre de 1902 (pp. 3, 41).
   - **Duplicado FY 1884:** las 7 filas de `lifesavingservic10unitrich` (pp. 129, 146, 212, 221, 235, 261, 272) pertenecen a la copia canónica del FY 1884 (1 jul. 1883 – 30 jun. 1884) y todas caen dentro del ejercicio. Se verificó que `annualreportope04servgoog` (escaneo duplicado con pie de imprenta 1885, que repite esas 7 páginas en pp. 131, 148, 214, 223, 237, 263 y 274) tiene **0 filas** en `passages.parquet`; cualquier cruce posterior debe mantenerlo excluido.

5. **Errores OCR, texto inferido/armonizado, truncamientos y desalineación tabular (18 filas con incidencia):**
   - **Texto inferido / alterado (3 filas sin truncamiento + 5 con truncamiento):**
     - `annualreportope02servgoog` p. 237 (*Annie McVickar*): el escaneo imprime **`May 29.—`** en cabecera y la transcripción lo cambió silenciosamente a **`May 28.—`**.
     - `annualreportope05servgoog` p. 93 (*George E. Dale*): L2 contiene solo col. 4, mientras **L1 en `passages.parquet` asignó el buque y estación de la fila siguiente del escaneo** (`Sip. yt. Juniata / Jerrys Point, New Hampshire` en lugar de `Am. sc. George E. Dale / Quoddy Head, Maine`).
     - `annualreportope05servgoog` p. 114 (*Haroldine*): error de dígito confirmado a 400 ppp (`floated at 3 P. M.` leído como `8 P. m.`).
     - `annualreportope05servgoog` p. 144 (*St. Paul*): error de dígito confirmado a 400 ppp (`255 passengers` leído como `256 passengers`).
     - `annualreporto301888unit` p. 90 (*City of Ellsworth*): omite `, of Ellsworth`.
     - `india.history.resource.108909` p. 556 (*Govino*): recorta `The Court recorded that ` y re-capitaliza `The S.S. Govino...`, omitiendo el sitio `on Perim island` (p. 556 arriba) y las pp. 554–555 y 557.
     - `annualreporto301888unit` p. 197 (*Halstead*): truncada y cambia el guion de fin de línea `scut-` por `scut.`.
     - `lifesavingservic10unitrich` p. 272 (*Cheseborough*): normaliza silenciosamente la errata impresa `glady` a `gladly`.
   - **Truncamientos o ausencia de cabecera/columnas (10 filas adicionales):** las otras 3 filas tabulares de FY 1896 (`pp. 84, 115, 184` sin fecha/buque/estación en la línea), entradas iniciadas en página previa (*Watchful* p. 69, *Sarah and Ellen* p. 131), cortadas al final (*Jane A. Falkenburg* p. 171, *Guiding Star* p. 147), fragmentadas en párrafos (*Iberian* p. 55, *Pearl Nelson* p. 185) o carta truncada (*Wells City* p. 174–175).

6. **Solapes:**
   - **0 solapes dentro de las 38 filas** (38 incidentes distintos; `annualreporto301888unit` p. 283 tiene dos buques distintos en L0 y L2).
   - **Solapes estructurales en los mismos volúmenes:** *Wells City* (`lifesavingservic08unitrich` p. 174) es una **carta de agradecimiento** que duplica la entrada de *Services of crews* (p. 117, donde el impresor erró la cabecera poniendo `1892.` por `1893.`), el resumen (p. 68) y la tabla de siniestros (p. 218). Las 3 narrativas de India (*Sacry* #55, *Assyria* #55, *Govino* #334) duplican sus filas tabulares (pp. 28–29, 395–396, 441–442). *Iberian* figura en el resumen de p. 41. La mayoría de las narrativas USLSS tienen fila homóloga en las *Tables of casualties* del mismo volumen (detalladas en `notes` del CSV).

## Limitaciones

- **Sin validación humana:** toda lectura e interpretación ha sido ejecutada por un agente de IA; se requiere auditoría humana antes de cualquier uso científico publicable.
- **Sin geocodificación ni imputación:** no se asignaron coordenadas, alturas solares ni horas faltantes. Las 4 filas con `location_text=desconocido` (3 tabulares de FY 1896 sin lugar explícito en col. 4 y 1 cuasi-varada) y las 12 `station_relative_only` requieren contrastar otras secciones o fuentes primarias antes de ubicarlas espacialmente.
- **Muestra seleccionada, no representativa:** las 38 filas provienen de un cribado léxico intencional y no miden frecuencias reales de niebla, noche o claridad en el corpus ni efectos causales de los faros.

## Integridad y trazabilidad

- `data/processed/research_only/passages/passages.parquet` — SHA-256 `81554644d79d3771e7a17626dc51558457a20cd50aa381308465ac30a9da67f9`
- `research/validation/passage_review.csv` (UTF-8, separador coma, saltos LF, 38 filas, 22 columnas) — SHA-256 `1098fa85f026bd5d85ced9929988991b5407e048e45460073367a60eb529d3a4`

| Volumen | Filas | Páginas PDF inspeccionadas | SHA-256 del PDF local |
|---|---:|---|---|
| `1903v37i8p21_0139` | 1 | 55 *(+1, 3, 35, 41)* | `86714098504a9e22f1fe0d9f5746d609057f271135f8c4a1708e3b8588b35896` |
| `annualreporto301888unit` | 11 | 72, 90, 120, 122, 170, 197, 241, 264, 283, 302 *(+171, 198)* | `a8d0bbe833abfb5800786a22b6e5b2632e2a796fff10f7851b16c0d8ccf1212e` |
| `annualreportope02servgoog` | 4 | 70, 162, 185, 237 *(+69)* | `6449426fe5aec74bb6f1cb8ccf80610d3b2cd1a4f543ac40871f3b7d424de214` |
| `annualreportope05servgoog` | 6 | 84, 93, 114, 115, 144, 184 *(+recortes 400 ppp pp. 114, 144)* | `dd722ca651adff08482cf0b9d63347404098bdd9f38e8d2696b86178fa4ec21c` |
| `india.history.resource.108908` | 1 | 39 *(+5, 28, 29)* | `ac8c05dd24348ad01b509d7e36a65f9b97bf2fe2925b3054ac9454587fc7e98b` |
| `india.history.resource.108909` | 2 | 455, 556 *(+316, 317, 395, 396, 441, 442, 554, 555, 557)* | `d536de68c9c8995c97f1d1676429fac8d6b6348e7bff3f2ba1c4dd089c6d2c5b` |
| `lifesavingservic00unitrich` | 1 | 119 | `fcf1dad368281598d850291a394975fd4f062cf3aa7b7e5d9cc868731d0675df` |
| `lifesavingservic01unitrich` | 2 | 61, 132 *(+131)* | `ad977c0eccd530b4403258a725682de859c2b1d0ce4f0aa9bba4de62e3de29e2` |
| `lifesavingservic03unitrich` | 2 | 117, 133 | `a6cf8234ac6a82ee39f0a4346a780036a1aa5c3b999631496e391e1751c9968e` |
| `lifesavingservic08unitrich` | 1 | 174 *(+117, 175)* | `38b8348a2099d2a212f3dff147fbc52090937ce81f9dca95aa83c515133c73da` |
| `lifesavingservic10unitrich` | 7 | 129, 146, 212, 221, 235, 261, 272 *(+147)* | `5adbf6a8c6f900ce192769834eeb7c71a79a2efc1435d9b50e071be93c03b440` |
