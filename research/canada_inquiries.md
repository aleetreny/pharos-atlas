# Extracción y auditoría de los apéndices del Wreck Commissioner de Canadá (1909–1915, pérdidas ≤ 1913)

> **Alcance y aviso epistémico.** Este documento cubre exclusivamente los **7 volúmenes canadienses** (*Department of Marine and Fisheries*, Sessional Paper No. 21, 1909–1915) que quedaron en `parse_status = pending_column_aware_ocr` (0 filas emitidas) en el corte previo de [inquiries.md](../research/inquiries.md), el cual **no se ha modificado**. **No se formulan pretensiones causales.** Todas las lecturas visuales contra escaneos renderizados (`ai_visually_verified_against_scan`) fueron realizadas por un agente de IA; **no existe aún verificación humana independiente**.

---

## 1. Resumen ejecutivo

| Métrica | Valor verificado |
| --- | ---: |
| Volúmenes IA procesados (alcance exacto) | **7** (1909–1915) |
| Archivos nuevos descargados de Internet Archive | **28** (21 previos reutilizados sin copia) |
| Volumen nuevo descargado (límite: 650,00 MB) | **258,22 MB** (`258.215.626 B`, 39,73 %) |
| Páginas renderizadas a JPEG (`-scale-to 3200`) | **134** (71 rotadas 90° en sentido horario) |
| Rejillas tabulares detectadas (`ok` / total) | **86 / 86** (0 bajas de confianza; 0 *straddles*) |
| **Investigaciones extraídas (1909–1915)** | **266 filas** (conteo de filas extraídas en siete volúmenes, con divergencias frente a los resúmenes) |
| — Sustantivas en ventana `≤ 1913-12-31` | **258** (232 con año asignado antes del control cronológico; 26 con año ambiguo `≤ 1912`) |
| — Aisladas fuera de ventana o referencias cruzadas | **8** (3 `post_1913` + 5 filas `See under...`) |
| — Duplicados internos entre volúmenes marcados | **3** (*Inishowen Head*, *Monitor & Fingal*, *Storm King & Royal City*) |
| — Vinculadas al registro general de siniestros | **68** (7 años ambiguos ene–mar resueltos por cruce único) |
| **Registro general 11 col. (1913–1915, cal. 1911–1913)** | **861 filas** (0 `post_1913`; 1 duplicado literal del impresor) |
| — Filas `clean` (sin banderas de revisión) | **523** (60,7 %) |
| — Filas aisladas en `flagged_needs_review` | **338** (39,3 %) |
| — Con fecha ISO estricta (sin mes *fuzzy*) | **551** (133 meses OCR *fuzzy* aislados en columna aparte) |
| — Con coordenadas impresas / válidas parseadas | **38** / **24** (13 sin hemisferio; 1 con minutos `≥ 60`) |
| — Con mención a faro, buque-faro o enfilación | **14** investigaciones + **11** filas del registro 11 col. |
| **Filas prioritarias con hora / luz / visibilidad** | **14** (+ **2** solo mención de equipo de niebla, separadas) |
| — Varadas con hora impresa + ubicación (+ luz o vis.) | **4** (*Montrose*, *Lurline*, *Mount Temple*, *Kildona*) |
| — Filas con hora/luz/vis. en el registro 11 col. | **0** (el formulario no incluye columna de hora ni tiempo) |

---

## 2. Recuperación legal, licencias y presupuesto

- **`robots.txt`:** Consultado y cacheado en [archive_org_robots.txt](../data/raw/canada_inquiries/archive_org_robots.txt) (`HTTP 200`, 238 B, SHA-256 `83e00f46...`). `/download/` está permitido (`Disallow` solo cubre `/control/` y `/report/`). No se eludió ningún `403` ni límite.
- **Sin duplicación en disco:** Los 21 archivos ya presentes en `data/raw/inquiries/volumes/` (`metadata.json`, `_meta_xml.xml`, `_djvu_txt.txt`) se reutilizaron *in situ*. Se verificaron los 47 volúmenes de `data/raw/archives/volumes/` (y sus `transcludes`): **0 solapamientos**. Solo se descargaron `_scandata.xml`, `_page_numbers.json`, `_djvu.xml` y `.pdf` (28 archivos, todos con `SHA-1` idéntico al reportado por IA), registrados en [raw_manifest.json](../data/raw/canada_inquiries/raw_manifest.json).
- **Derechos / licencia:** Ninguno de los 7 ítems de IA incluye los campos explícitos `licenseurl`, `possible-copyright-status` ni `rights` en su `_meta.xml` (`ia_licenseurl_observed = null` en los 7); `access-restricted-item` está ausente. La clasificación local provisional es `public_domain_ca_crown_expired` para documentos parlamentarios de Canadá de 1909–1915 digitalizados por University of Toronto e Internet Archive. Requiere revisión de derechos antes de distribuir. La entrega excluye los originales y las transcripciones extensas. No se incorpora dato alguno de UKHO, Wikipedia ni OSM.

---

## 3. Anatomía de los 7 volúmenes y diagnóstico OCR

En los 7 volúmenes se verificó `pdf_page (base 1) == scandata_leaf + 1` y `1 pt PDF == 1 px de escaneo` (~2300×3700 px en 1909–1914; 2915×4546 px en 1915). `scandata.xml` trae `rotateDegree` vacío en todas las páginas. El OCR nativo de IA (`abbyy-to-hocr 1.1.37`) leyó en vertical las **71 páginas apaisadas** (rotadas 90° antihorario), generando casi exclusivamente fragmentos ilegibles:

- En esas **71 páginas rotadas**, `_djvu.xml` de IA emite `36.608` tokens, de los cuales **`35.142` (96,0 %) tienen `≤ 2` letras** y solo **`844` (2,3 %) tienen `≥ 4` letras** (p. ej., `1913` p. PDF 196 / imp. 188 tiene únicamente **8 tokens** en IA frente a **534** tras nuestro OCR).
- Tras rotar 90° en sentido horario (`PIL.rotate(-90, expand=True)`), corregir la inclinación 2D por proyección horizontal, detectar las líneas verticales con una plantilla rígida de 3 bandas ([geometry.py](../pipeline/canada_inquiries/geometry.py)), borrar in situ las reglas verticales finas y recortar cada columna por separado en RGB natural con 36 px de margen mediano de papel y reescalado 1,5× (1,25× en páginas verticales) para Apple Vision (`VNRecognizeTextRequest`, `.accurate`, `en-US`, `--lang-corr`, [col_ocr.py](../pipeline/canada_inquiries/col_ocr.py)), se obtienen `25.351` tokens con **`13.855` (54,7 %) de `≥ 4` letras** (**×16,4** en palabras legibles) y **0 fusiones entre columnas** por construcción.
- **Uso híbrido de `_djvu.xml`:** En las 12 páginas **verticales** de 3 columnas (1911, 1914, 1915) y en las sentencias de 1909, `_djvu.xml` ofrece prosa en inglés más limpia y sangría francesa consistente en la columna `Remarks`, por lo que `parse_investigations.py` particiona sus `<WORD>` con las coordenadas `rule_x_mid` detectadas en la imagen y conserva Vision por columna para las columnas 0 y 1.

| `source_id` | IA identifier | Sesión / Informe | Ap. Inv. | Ap. Reg. 11 col. | Págs. rend. (rot.) | Inv. total (`≤1913` / excl. / xref) | Inv. año amb. | Reg. 11 col. (mar / int.) | Clean / Flag | Prioridad |
| --- | --- | --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `ca_marine_1909_p21` | `1909v43i12p21_0579` | 1909 (41.º, 1907–08) | 17 | — | 25 (0) | 22 (22 / 0 / 0) | 14 | 0 | 0 / 0 | 11 |
| `ca_marine_1910_p21` | `1910v44i11p21_0659` | 1910 (42.º, 1908–09) | 16 | — | 3 (0) | 25 (25 / 0 / 0) | 0 | 0 | 0 / 0 | 0 |
| `ca_marine_1911_p21` | `1911v45i13p21_0744` | 1911 (43.º, 1909–10) | 16 | — | 7 (0) | 33 (33 / 0 / 0) | 1 | 0 | 0 / 0 | 0 |
| `ca_marine_1912_p21` | `1912v46i14p21_0847` | 1912 (44.º, 1910–11) | 14 | — | 6 (0) | 42 (42 / 0 / 0) | 3 | 0 | 0 / 0 | 0 |
| `ca_marine_1913_p21` | `1913v47i15p21_0943` | 1913 (45.º, 1911–12) | 12 | **13** | 32 (27) | 56 (56 / 0 / 0) | 8 | 270 (227 / 43) | 141 / 129 | 0 |
| `ca_marine_1914_p21` | `1914v48i16p21_1031` | 1914 (46.º, 1912–13) | 9 | **9** | 31 (22) | 50 (50 / 0 / 0) | 0 | 293 (238 / 55) | 141 / 152 | 2 |
| `ca_marine_1915_p21` | `1915v50i16p21_1119` | 1915 (47.º, 1913–14) | 8 | **8** | 30 (22) | 38 (30 / 3 / 5) | 0 | 298 (218 / 80) | 241 / 57 | 1 |
| **Total** | | | | | **134 (71)** | **266 (258 / 3 / 5)** | **26** | **861 (683 / 178)** | **523 / 338** | **14** |

**Nota sobre cobertura de 1909–1912:** El informe del Deputy Minister de 1912 (p. PDF 51 / imp. 43) confirma que el *Statement of Wrecks and Casualties* general se publicaba en el **Supplement No. 1** (Apéndice 44 en 1912), no en Sessional Paper No. 21. En 1913 figura como **Apéndice 13** (inmediatamente tras el Apéndice 12 del Wreck Commissioner; se incluye etiquetado `appendix_no = "13"`). En 1914 (Ap. 9) y 1915 (Ap. 8) la misma tabla está incrustada en el apéndice del Wreck Commissioner. Otros apéndices ajenos (Sable Island, Life-Saving, Pilotage) quedaron fuera de alcance.

---

## 4. Conciliación con totales impresos (sin forzar cierres)

Las tablas de 11 columnas **no tienen fila de total al pie** (verificado en las páginas finales `1913` p. 222, `1914` p. 217 y `1915` p. 208). Todas las cifras de control proceden de las cartas de remisión y de los resúmenes del Deputy Minister (DM), comprobados visualmente en escaneo. Detalle completo en [reconciliation_totals.csv](../data/processed/canada_inquiries/reconciliation_totals.csv).

### 4.1 Investigaciones (1909–1915)

| Volumen | Unidad comparable | Impreso | Extraído | Delta | Notas verificadas en escaneo |
| --- | --- | ---: | ---: | ---: | --- |
| `1909` | Casos listados (p. 205 / DM p. 32) | 22 | 22 | **0** | 21 en Canadá + 1 en Gran Bretaña (*Mongolian–Hurona*); 19 sentencias íntegras adjuntas (*Basutoland*, *Martha–Eureka* y *Mongolian–Hurona* sin texto). |
| `1910` | Filas de tabla (p. 208) | s/d | 25 | — | Sin total numérico impreso; DM p. 36 indica que no habían llegado las sentencias del ex-comisionado. |
| `1911` | Filas vs. DM p. 45 | 32 | 33 | **+1** | *Glengarry* indica literalmente *«No other inquiry was held»* (solo informe de inspector) → **32** investigaciones efectivas. |
| `1912` | Filas de tabla (pp. 205–206) | s/d | 42 | — | Sin total numérico impreso; carta p. 204 lista además casos pendientes. |
| `1913` | Acciones de encuesta (p. 187) | 76 | 70 | **−6** | Carta: 5 dep. + 45 prel. + 26 form. Tabla (56 filas; 14 son `Prel. and formal` = 2 acciones): **45 prel.** (exacto) + 25 form. + 0 dep. (las 5 departamentales no se tabularon). |
| `1914` | Acciones de encuesta (p. 182) | 58 | 58 | **0** | Carta: 34 form. + 22 prel. + 2 dep. Tabla: 50 filas (1 dep., 27 form., 14 prel., 8 `prel. and formal` → 50 + 8 = **58**). |
| `1915` | Acciones de encuesta (p. 174) | 33 | 33 | **0** | Carta y tabla coinciden exactas: **2 dep. + 7 prel. + 24 form. = 33** (+ 5 referencias `See under...` = 38 filas totales). |

### 4.2 Registro general de siniestros de 11 columnas (1913–1915)

| Volumen y ámbito (año cal.) | Filas imp. DM | Filas ext. | Delta | Vidas DM | Vidas Col 9 OCR | Vidas Col 9 vis. | Vidas dedup Col 8+9 | Pérdida $ DM | Pérdida $ ext. |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `1913` marítimo (1911) | 225 | 227 | +2 | 7 | 0 | 13 | 36 | 461.180,00 | 327.486,00 |
| `1913` interior (1911) | 38 | 43 | +5 | 0 | 0 | 0 | 0 | 333.100,00 | 105.111,00 |
| `1914` marítimo (1912) | 239 | 238 | −1 | 25 | 32 | 41 | 41 | 746.359,34 | 246.839,00 |
| `1914` interior (1912) | 55 | 55 | **0** | 34 | 21 | 28 | 28 | 372.511,00 | 146.872,00 |
| `1915` marítimo (1913) | 214 | 218 | +4 | s/d | 51 | 72 | 72 | 1.396.827,97 | 1.062.960,00 |
| `1915` interior (1913) | 75 | 80 | +5 | s/d | 110 | 110 | 110 | 691.040,00 | 669.810,00 |
| `1915` combinado (1913) | 289 | 298 | +9 | 160 | 161 | 182 | 182 | 2.087.867,99 | 1.732.770,00 |

**Erratas y anomalías reales del impresor original (verificadas en imagen):**
1. **`1913` DM p. 23:** Imprime literalmente `83,366` tons (el OCR de IA leyó `88,366`), `91 were partially wrecked` en aguas interiores (errata por `9`: `17+9+12=38`, mientras la tabla imprime 43 filas) y `no ilves lost`. En el Ap. 13, pp. 191–209 imprimen `December 1, 1911`, p. 210 imprime `December 31, 1912` (siendo informe de abril de 1912), y *Queen City* (12 dic., Alberni Canal) está impresa **dos veces** (pp. 207 y 208; sin ese duplicado, 226 vs. 225). Además *Princess Adelaide* (p. 207) imprime tonelaje `191025` (falta el punto decimal de `1.910,25`; rechazado como `NULL`) y *Pallanza* imprime `Lat. 42·91 N.` (minutos `≥ 60`).
2. **`1914` DM p. 25:** La prosa suma `38` totales + `92` parciales = `130`, pero declara `239` buques marítimos (brecha interna de 109 buques), aunque `$567.570,34 + $178.789 = $746.359,34` cierra exacto. En el Ap. 9, *Silver Leaf* (p. imp. 201, 283 t, vía de agua y bauprés roto) imprime literalmente **`21`** en la columna `Lives Lost` (se preserva y etiqueta como `lives_col9_printer_anomaly_verified`).
3. **`1915` DM pp. 23–24:** `$389.855,65 + $906.972,92 = $1.296.828,57 ≠ $1.396.827,97` impresos (diferencia de `$99.999,40`), y las 298 filas (218 + 80) son filas reales impresas frente a 289 en el resumen DM.
4. **Barrido de tinta en Col 9 (`Lives Lost`):** Apple Vision con `--lang-corr` **omitió 12 de 22 celdas reales** con fallecidos de 1 dígito (54,5 % de omisión, incluidos todos los de 1913) y leyó `14` como `11` en *Morien* (1914). Un barrido exhaustivo de píxeles oscuros sobre las 68 páginas rotadas + inspección visual de los 23 candidatos (`col9_montage.jpg`, descartando 1 mancha de tinta en *James Grey*) recuperó los 22 valores reales. Además, en 1913 *Cambodia* (2), *Iroquois* (18) y *Renwick* (3) imprimen los fallecidos dentro de la Col 8 (*Particulars*); se deduplican respecto a la Col 9 para no contar dos veces *Arkansas* (6), *Bruce* (1) y *Dorothy Louise* (6).
5. **Pérdidas en dólares sin signo `$`:** Las sumas de pérdida son conservadoras e **inferiores** a las de DM porque solo se parsean importes precedidos explícitamente de `$` (bloqueando que `C. 8500` o `Cargo, 8500` inflen el total por OCR `$→8`; 11 filas quedaron marcadas `loss_dollar_sign_missing_suspect`).

---

## 5. Subconjunto prioritario: hora, luz y visibilidad (auditoría visual 1 a 1)

Las **16 filas** (`14` con hora/luz/visibilidad + `2` solo equipo de niebla) se encuentran en [ca_priority_strandings_and_time_light_fog.csv](../data/processed/canada_inquiries/ca_priority_strandings_and_time_light_fog.csv). Todas fueron verificadas por el agente contra el escaneo JPEG (sin verificación humana), separando estrictamente si el atributo procede de la narración del suceso (`event_statement`) o de la deliberación/fallo (`finding_statement`):

| `record_uid` (p. imp.) | Buque(s) | Causa | Fecha ISO / impresa | Hora impresa (rol) | Luz explícita (origen) | Visibilidad (origen; `fog`) | Nota clave |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `1909:inq:002` (209–210) | *C.P.R. SS. Montrose* | **Varada** | `NULL` (`2nd instant`) | **12:18** (`incident_stranding`) | `NULL` | `thick_fog` (`event`; `True`) | Red Island reef; mes no impreso. |
| `1909:inq:003` (210–211) | *S.S. Lurline* | **Varada** | `NULL` (oct. 1907, conf. 25 vs 26) | **17:00** (`arrival_off_port_approx`) | `daylight` (`event`) | `clear` (`finding`; `False`) | Impreso dice *Thu Oct 26* y luego *Oct 25*; día `NULL`. |
| `1909:inq:006` (213–214) | *SS. Mount Temple* | **Varada** | `1907-12-02` | **02:44** (`incident_stranding`) | `night` (`event`) | `snow_squall_and_thick_weather` (`event`; `NULL`) | West Ironbound I.; chubasco de nieve, no usa *fog*. |
| `1909:inq:008` (214–215) | *SS. Kildona* | **Varada** | `1907-12-14` | **08:40** (`incident_stranding`) | `NULL` | `hazy_on_land_prior_to_impact` (`event`; `NULL`) | Brazil Rock; vis. descrita a las 6:30 a.m. (2h10 antes). |
| `1909:inq:004` (212) | *S.S. Montreal* | **Varada** | `NULL` (`3rd instant`) | `NULL` (`8 p.m.` es reflotamiento) | `approaching_darkness_or_dusk` (`finding`) | `NULL` | No codificada como `night`; ene. 1908 es cuota de multa. |
| `1909:inq:001` (208–209) | *SS. Mary* | Hielo | `1907-03-28` (28 o 29) | `NULL` | `night_or_morning_range` (`event`) | `NULL` | Tarte pier, Montreal; hundida por hielo. |
| `1909:inq:015` (219–220) | *Senlac & Rosalind* | Colisión | `NULL` | `NULL` | `NULL` | `dense_fog` (`finding`; `True`) | Enmascarado hipotético *«even had the weather been clear»*. |
| `1909:inq:016` (220–222) | *Prince George & Lowwood* | Colisión | `1907-07-30` | `NULL` (`7:30 a.m.` salida a cubierta) | `NULL` | `fog` (`event`; `True`) | Yarmouth harbour; `10:15 a.m.` es apertura de encuesta. |
| `1909:inq:017` (222–223) | *Imperial & Germaine* | Colisión | `1907-08-23` | **17:00** (`departure_immediately_before`) | `NULL` | `NULL` | *«clear of Victoria pier»* es náutico, no visibilidad. |
| `1909:inq:020` (223–224) | *Norwalk & Jett* | Colisión | `NULL` (audiencias oct/nov) | `NULL` | `night` (`event`) | `clear` (`event`; `False`) | Lightship Lake St. Louis No. 2. |
| `1909:inq:021` (225–226) | *Jessie Hume & Corinne* | Colisión | `NULL` | `NULL` (`5 o'clock` orden de luces) | `night` (`finding`) | `clear` (`finding`; `False`) | Canal Louiseville–Pierreville; en análisis contrafáctico. |
| `1914:inq:001` (183) | *A. W. Perry & A. J. Lutz* | Colisión | `1912-05-16` | `NULL` | `NULL` | `fog_dense` (`finding`; `True`) | Off Little Hope, N.S.; niebla solo en el fallo. |
| `1914:inq:018` (184) | *Earl Grey* | **Varada** | `1912-04-17` | `NULL` | `NULL` | `fog_dense` (`finding`; `True`) | Near River John, N.S.; niebla solo en el fallo. |
| `1915:inq:015` (176) | *Kenora, SS.* | **Varada** | `1913-05-05` | `NULL` | `NULL` | `smoke_obscuring_lights` (`finding`; `False`) | Humo ocultando luces de enfilación; **no** niebla. |
| `1909:inq:011` (215–216) | *S.S. Coban* | Varada | `NULL` | `NULL` | `NULL` | `NULL` (`fog_equipment_only`) | El práctico era *«fog alarm engineer»*; sin niebla impresa. |
| `1914:inq:011` (183) | *Canada & Fishing Boat* | Colisión | `1912-08-09` | `NULL` | `NULL` | `NULL` (`fog_equipment_only`) | *«no lights, fog-signal or look-out»*; sin niebla impresa. |

**Trampas bloqueadas explícitamente:** *Yarmouth* (1909, sondas `4.37` y `4.43` sin meridiano, no se guarda `04:48`), *Cassandra & John Lambert* (1909, cuasi-colisión evitada, no colisión), *Dusk, B.C.* (1913 p. imp. 190, topónimo, no crepúsculo), *McKays Beach* / *Red Island Reefs* / *Baldwins Reefs* (1910, topónimos sin verbo de varada → `cause_harmonized = NULL`).

---

## 6. Corte temporal `≤ 1913`, ambigüedad fiscal y solapamiento

- **Corte estricto en 1915 (FY 1913–14):** Las 3 investigaciones de ene–mar 1914 (*Cobequid* `1914-01-13`, *Vadso* `1914-02-03`, *City of Sydney* `1914-03-17`, todas con encuestas en feb–mar 1914) quedaron aisladas en [ca_inquiries_excluded_post1913_or_ambiguous.parquet](../data/processed/canada_inquiries/ca_inquiries_excluded_post1913_or_ambiguous.parquet) y se comprobó que **ninguna de las 3 aparece** en el registro general de año calendario 1913. En contraste, *Mastodon* (`28 ene.`, encuesta explícita `April 25, 1913`) queda legítimamente en `1913-01-28`. Cinco sucesos de finales de 1913 tuvieron su encuesta en ene–mar 1914 (*Acadian* —errata impresa `January 39`—, *Bridgeport*, *Prince George*, *Point Grey*, *Skookum*) y se conservan porque el corte es sobre la fecha de la pérdida.
- **Ambigüedad ene–mar y arrastres:** Las tablas fiscales mezclan arrastres del año anterior con casos nuevos (ej. *Ocamo & Yarmouth* 6 ene. 1911 en FY 1911–12 vs. *Atlantic* 19 ene. 1912). El criterio de año fiscal requiere el control de fechas descrito abajo. Siete casos se resolvieron por coincidencia única con el registro calendario (o la carta de mayo de 1911) y **26 filas** (14 en 1909, 1 en 1911, 3 en 1912, 8 en 1913) conservan `incident_year = NULL` y `candidate_years` (todas estrictamente `≤ 1912`).
- **Solapamiento solo-lectura con cortes previos (1906–1915, nombre normalizado exacto + año ±1):**
  - `data/processed/inquiries/inquiries_all_pre1914.parquet` (2.034 filas; 1 en 1906–1915): **0** coincidencias.
  - `data/processed/archives/extracted/casualties_extracted.parquet` (10.379 filas; 0 en 1906–1915): **0** coincidencias.
  - `data/processed/maritime/casualties_19c_open_non_ukho.parquet` (18.588 filas; 1.111 en 1906–1915): **36** candidatos en investigaciones y **132** en el registro 11 col. (`ca_ns_shipwrecks`: 153, `ie_nms_wiid`: 12, `au_wa_museum`: 2, `us_mi_mupc`: 1). Ver [overlap_summary.json](../data/processed/canada_inquiries/overlap_summary.json).

---

## 7. Auditoría de precisión OCR y límites

En una muestra estratificada de **18 filas** (6 por año: 1913, 1914, 1915) × **7 campos estructurados** = **126 celdas** comparadas contra los escaneos originales ([visual_audit_sample.csv](../data/processed/canada_inquiries/visual_audit_sample.csv), lectura IA sin revisión humana):

- **Precisión exacta global (OCR bruto, 7 campos):** **72,2 %** (91/126).
- **Precisión global (tras auditoría de vidas Col 9 + nombre *fuzzy* ≥ 85):** **77,8 %** (98/126).
- **Por campo:** `vessel_exact` 61,1 % (`fuzzy85` 77,8 %), `official_no` 55,6 %, `date_strict` 55,6 % (`with_fuzzy` 66,7 %; baja porque las fechas con mes *fuzzy* se dejan `NULL` adrede), `tonnage` 77,8 %, `cause` 88,9 %, `loss_usd` 88,9 %, `lives_raw_ocr_col9` 77,8 % → `lives_post_audit` **100,0 %**.

**Límites principales:**
1. La calidad de tinta de 1913–1914 provoca sustituciones de 1 carácter en nombres y números oficiales (p. ej., `116,405`→`116,105`), 22 filas con glifos cirílicos residuales de Apple Vision (`Аид.`, `Лид.`) y 133 meses *fuzzy* dejados en `NULL`; para análisis fino del registro de 11 col. conviene filtrar por `row_quality_tier == "clean"` (523 filas) o revisar [ca_wrecks_register_flagged_review.csv](../data/processed/canada_inquiries/ca_wrecks_register_flagged_review.csv).
2. En 1909–1912 faltan los registros tabulares completos porque residen en *Supplement No. 1* (fuera de los 7 volúmenes).
3. Las investigaciones formales/preliminares sufren fuerte sesgo de selección (siniestros notorios o en aguas canadienses) y **no** permiten por sí solas inferencia causal sobre eficacia de faros.
4. No existe verificación humana de las lecturas visuales ni corrección de las 338 filas *flagged* más allá de la columna `Lives Lost` y los casos puntuales documentados en [visual_audit_data.py](../pipeline/canada_inquiries/visual_audit_data.py).

---

## 8. Reproducibilidad y verificación automatizada

```bash
cd /Users/alejandrotreny/Proyectos/pharos-atlas
PY=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
export PYTHONPATH=$PWD/_local/deps:$PWD

# 1. Descarga cacheada (idempotente; omite los 28 archivos ya verificados)
$PY -m pipeline.canada_inquiries.download

# 2. Renderizado JPEG + OCR de página completa (Apple Vision compilado en _local/canada_inquiries/vision_ocr_bin)
$PY -m pipeline.canada_inquiries.render_and_ocr

# 3. Detección rígida de columnas + OCR por columna (86 páginas tabulares)
$PY -m pipeline.canada_inquiries.col_ocr

# 4. Construcción de tablas, cruces, conciliación y manifiesto SHA-256
$PY -m pipeline.canada_inquiries.build_all

# 5. Pruebas automatizadas de integridad, hashes, corte <= 1913 y guardas anti-conflación
$PY -m unittest discover -s pipeline/canada_inquiries -p "test_*.py" -v
```

### Inventario de artefactos principales (`data/processed/canada_inquiries/`)

Hashes SHA-256 completos y conteos exactos de los 18 artefactos en [artifacts_manifest.json](../data/processed/canada_inquiries/artifacts_manifest.json):

| Archivo | Filas | Bytes | SHA-256 (16 hex) |
| --- | ---: | ---: | --- |
| `ca_inquiries_all.parquet` / `.csv` | 266 | 167.446 / 350.087 | `91d30aba33ef1698` / `2ee8df5ea30ba990` |
| `ca_inquiries_le1913.parquet` | 258 | 165.459 | `49cd3e9e954c0b5b` |
| `ca_inquiries_excluded_post1913_or_ambiguous.parquet` / `.csv` | 8 | 48.505 / 9.478 | `ffd83969395e9816` / `8f43aaddb783b6dd` |
| `ca_priority_strandings_and_time_light_fog.parquet` / `.csv` | 16 | 31.729 / 13.734 | `81c691fa1244fca4` / `c8b06402502912bd` |
| `ca_wrecks_register_all.parquet` | 861 | 298.062 | `227502c0a4a7a124` |
| `ca_wrecks_register_clean.parquet` | 523 | 205.421 | `8b31d9f51b958960` |
| `ca_wrecks_register_flagged_review.csv` | 338 | 370.950 | `e39e34f1a7d28812` |
| `ca_wrecks_with_coords_or_lights.csv` | 49 | 59.277 | `ffcbe903b5dba500` |
| `ca_inquiries_with_lights.csv` | 14 | 56.479 | `82326ffe32d65fe4` |
| `reconciliation_totals.csv` | 17 | 7.633 | `ad05fa0c54538037` |
| `volume_summary.csv` | 7 | 1.870 | `914a2a12d5c8c3f9` |
| `page_inventory.csv` | 134 | 22.023 | `a2421591c89de25a` |
| `visual_audit_sample.csv` | 18 | 5.938 | `7ed561d757270de1` |
| `overlap_summary.json` | — | 3.683 | `d62b85da281f4a73` |
| `summary.json` | — | 28.606 | `277e72d55bc3ffb3` |

## Contraste posterior en la entrega

El [filtro documental](../pipeline/canadian_screen.py) detectó cuatro investigaciones de 1914 con fechas de audiencia anteriores al suceso según la asignación por ejercicio fiscal. Se retiran año y días de ambas fechas en las entradas 028, 037, 039 y 046, sin adivinar un año anterior. De las 258 filas quedan 228 con año y 218 con día único. Se excluye el día concreto de *Mary* porque el original da el 28 o el 29.

Las 68 asociaciones entre investigaciones y partes remiten a 66 filas del registro. Entre 46 pares comparables hay 41 fechas coincidentes y [cinco discrepancias de un día](validation/canada_dates.csv). Una segunda lectura por IA cotejó los diez campos de día y mes en nueve páginas PDF distintas. Se consultaron los escaneos originales, se rotaron las tablas apaisadas y se ampliaron las columnas de fecha y buque. La lectura fue dirigida por las discrepancias detectadas y no fue ciega. El conflicto ya está en los documentos enlazados. No acredita que la asociación sea correcta. En particular, el *Kenora* figura en una varada y en una colisión. Solo se comparó la colisión con el *Fairmount*. En *St. Laurent* hay también discrepancia en el número impreso. Se conservan ambos días sin conciliarlos.

En la comparación con Nueva Escocia se exige un nombre normalizado de al menos cuatro letras coincidente y fechas a lo sumo a 31 días, sin duplicados conocidos. Surgen 97 pares candidatos, 86 el mismo día (18 expedientes y 68 partes) y 77 de esos 86 con igual causa conocida. En *Mount Temple* coincide el día pero el lugar del registro es un centroide con 2 km de incertidumbre. En *Kildona* el día de Nueva Escocia precede en 14 días al del relato. No se transfiere ningún atributo al panel.
