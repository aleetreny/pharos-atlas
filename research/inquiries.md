# Auditoría y Extracción de Investigaciones Formales Marítimas Abiertas (hasta 1913)

**Fecha de ejecución verificada:** 15 de diciembre de 2026 (`06:49:16Z`)
**Alcance estricto:** [pipeline/inquiries/](../pipeline/inquiries/), `data/raw/inquiries/`, `data/processed/inquiries/`, [research/inquiries.md](inquiries.md).
**Restricciones respetadas:** Sin Modal (`$0,00`), sin servicios de pago, sin subagentes, sin commits, sin cambios en `web/`, **cero uso de UKHO, listas de Wikipedia ni OpenStreetMap**, cero duplicación de volúmenes ya descargados en `data/raw/archives/volumes/` (47 volúmenes comprobados, 0 solapes), y respeto estricto de todos los bloqueos HTTP 403/502/503, `robots.txt` y muros anti-bot (Incapsula/Imperva) sin ningún intento de elusión.
**Uso total de disco:** **`41.656.549` bytes (`41,66 MB` decimales)** (`39.825.613 B` en `data/raw/inquiries/` + `1.830.936 B` en `data/processed/inquiries/`, **9,26 %** del tope de `450 MB`).
**Nota de verificación y causalidad:** Todas las extracciones automáticas llevan `verification_status = extracted_ocr_unverified`. La revisión 1 a 1 de la Sección 5 fue realizada por un agente de IA sobre el texto OCR descargado (sin inspección humana de imágenes de escaneo). **No se atribuye causalidad alguna** a ningún recuento; la ausencia de mención de niebla, hora o lugar permanece en `NULL` y no equivale a valor negativo.

---

## 1. Dictamen Ejecutivo (Brecha Hora + Ubicación + Visibilidad)

La extracción determinista sobre **21 volúmenes públicos nuevos** de Internet Archive (todos de dominio público pre-1914 / informes parlamentarios canadienses de 1914) aporta **2.036 filas parseadas brutas**, **2** excluidas por ser posteriores a 1913 (*Saturnia* y *Montfort*, abril de 1914), **2.034** en ventana `≤ 1913` y **1.996 registros canónicos deduplicados** (**38** duplicados internos colapsados; **18** clústeres entre fuentes), de los cuales **1.793** no presentan coincidencia por `(buque normalizado, año ±1)` ni en `data/processed/maritime/casualties_19c_open_non_ukho.parquet` ni en `data/processed/archives/extracted/casualties_extracted.parquet`.

Sin embargo, el **cuello de botella conjunto de hora local del siniestro + ubicación impresa + visibilidad explícita (niebla/despejado) sigue siendo severo**:

| Métrica | Valor verificado | Denominador / Observación |
|---|---:|---|
| Volúmenes nuevos descargados y verificados por SHA-256 | **21 / 21** | 0 solapes con `data/raw/archives/volumes/` (47 vols.) |
| Filas brutas parseadas (todas las ventanas) | **2.036** | 12 volúmenes emiten filas; 1 vacío (NM 1876); 7 CA en espera de OCR tabular |
| Filas aisladas fuera de ventana (`> 1913`) | **2** | *Saturnia* y *Montfort* (abr. 1914), en `excluded_out_of_window.parquet` |
| Filas `≤ 1913` brutas / **canónicas deduplicadas** | **2.034 / 1.996** | 38 colapsadas (`38` redundantes; `18` clústeres Rothery ↔ *Nautical Magazine*) |
| Casos de **Rothery (1882)** con narrativa completa (1876–1880) | **188** | **18** enlazados automáticamente a su n.º oficial del *Board of Trade* vía NM |
| Resúmenes numerados de **The Nautical Magazine** (1877–1892) | **1.845** *(1.807 can.)* | `1.005` *Home*, `672` *Abroad* (incl. AU/NZ/CA/IN/tribunales navales), `130` sin cabecera; `1.494` con n.º oficial BoT |
| Informe formal independiente (`Cd. 6352`, *Titanic*, 1912) | **1** | En `uk_bot_standalone_formal_report` |
| Con **fecha de incidente** ISO / **fecha de investigación** ISO (can.) | **1.422 / 1.687** | Estrictamente separadas (`1.996` can.) |
| Con **ubicación impresa o coordenadas** (can.) | **1.358** | `4` con coordenadas DMS impresas (1 sospechosa de error OCR `82° N`, ver §5.2) |
| Con **visibilidad explícita** (can., sin `clear` náutico ni `fog-horn`) | **124** | `117` niebla/espeso/bruma · `5` `clear` · `1` `no_fog_stated` · `1` `mixed_or_changing` · `3` descartes de equipo de niebla solo |
| Con **régimen de luz léxico explícito** (sin inferir de reloj, can.) | **25** | `20` `night` · `5` `day` · `0` `twilight` · `1.971` `NULL` |
| Con **hora local anclada al impacto** (extractor automático, can.) | **24** *(17 con 24 h)* | `146` filas tenían relojes **solo** no incidentales (`711` marcas horarias excluidas: salida, rescate, marea, rumbo, investigación) |
| **Simultáneas `hora + ubicación + visibilidad` (automático, can.)** | **2** *(1 varada)* | *Titanic* (1912, hielo) y *Swan* (Rothery `#181`, varada); **ver auditoría 1 a 1 en §5.1** |
| **Hora verificada por IA sobre cita OCR (de las 24 con hora)** | **17 / 24** *(70,8 %)* | **7 / 24** falsos positivos detectados y documentados en §5.1 (incluido el extremo inicial `6.30 p.m.` en *Swan* frente a `8.30`) |
| Novedad frente a `maritime` y `archives` locales | **1.793 / 1.996** | `171` coincidencias tentativas en `maritime`, `55` en `archives` (algunas en ambos) |

**Hallazgo estructural clave:** Las fuentes abiertas **de narrativa completa** como el *Digest* de Rothery (1876–1880, 188 casos, 543 menciones `a.m./p.m.`) sí contienen horas exactas, ubicaciones y tiempo atmosférico explícito, pero en prosa del siglo XIX separada en varias frases y con corrupción OCR (`a.ni.`, `npon`, `dock` por `deck`). Por el contrario, *The Nautical Magazine* (1877–1892, 1.845 resúmenes oficiales) aporta una escala mucho mayor de investigaciones oficiales numeradas del *Board of Trade* (incluyendo tribunales marinos coloniales de **Australia y Nueva Zelanda**), ubicaciones (`1.347` en bruto) y niebla/visibilidad (`102`), **pero casi nunca conserva la hora exacta del siniestro** al condensar cada expediente en ~352 caracteres medianos (`0` horas ancladas por el parser estricto).

---

## 2. Auditoría de Acceso a Portales y Licencias

Registrada mecánicamente en [access_audit.json](../data/processed/inquiries/access_audit.json). Todos los bloqueos se respetaron sin elusión:

| Portal / Endpoint | HTTP | Resultado | Acción |
|---|---:|---|---|
| `www.plimsoll.org` (Southampton Plimsoll heredado) | — | `ReadTimeout` en raíz, `/Sources/WreckReports/`, PDFs y `robots.txt` | Omitido |
| `plimsoll.southampton.gov.uk` → `southampton.spydus.co.uk` | `200` | `robots.txt` prohíbe todo rastreo (`User-agent: * / Disallow: /`); rutas PDF heredadas dan `404` | **Respetado, no rastreado** |
| Wayback CDX (`www.plimsoll.org/.../WreckReports/*.pdf`) | `200` | Devuelve `[]` vacío para el patrón consultado | Sin descargas |
| `paperspast.natlib.govt.nz` y `natlib.govt.nz` (AJHR NZ) | `200` | Reto JS anti-bot Imperva/Incapsula (`/_Incapsula_Resource`) | **Respetado, no rastreado** |
| `catalogue.data.govt.nz` (CKAN NZ) | `200` | Intersticial HTML anti-bot (*«Pardon Our Interruption»*) | **Respetado, no rastreado** |
| `repository.library.noaa.gov` (NOAA) | `403` | Acceso denegado HTTP 403 *(AWOIS/MarineCadastre ya está en `maritime/`)* | **Respetado** |
| `data.gov.au` (CKAN Australia) | `503` | Servicio no disponible | Omitido |
| CKAN estatales AU (`NSW`, `VIC`, `QLD`) | `200` | Sin narrativas de investigaciones de siniestros (`VIC VHD` ya ingerido en `maritime/`; `QLD` solo indicadores SoE y certificados de marinos; `NSW` 1 EIS moderno) | Solo catalogado |
| `www.crewlist.org.uk/data/wreckreports` (CLIP) | — | `ReadTimeout` | Omitido |
| `sotonships.org.uk` | `502` | `Bad Gateway` | Omitido |
| `heritage.lrfoundation.org.uk/casualty-returns` (1890–1914) | `200` | Aviso explícito: *«under Lloyd's Register copyright until the year 2000»*; PDFs alcanzables pero excluidos por política de derechos de este corte abierto | **Excluido por derechos** |
| `open.canada.ca` (CKAN Canadá) | `200` | Solo devuelve Nueva Escocia (ya en `maritime/`) o encuestas modernas | Sin nuevas descargas |
| `discovery.nationalarchives.gov.uk` (TNA `MT 15`) | `200` | Solo metadatos archivísticos (sin PDFs abiertos de texto completo) | Solo catalogado |
| **Internet Archive API** (`archive.org`) | `200` | Abierta; 21 volúmenes de dominio público seleccionados sin solape local | **Ingerido** |

### Derechos del corpus descargado (`raw_manifest.json`)
- Los **21 volúmenes** proceden de Internet Archive con `access-restricted-item` ausente y `rights_class = public_domain_pre1914`: 1 volumen de *Rothery & Squarey* (Londres, 1882, `NOT_IN_COPYRIGHT`), 10 volúmenes de *The Nautical Magazine* (Londres, 1876–1892, >134 años; vol. 61 marcado `NOT_IN_COPYRIGHT`), 1 informe parlamentario británico (`Cd. 6352`, 1912, `NOT_IN_COPYRIGHT`), y 9 *Sessional Papers* del Parlamento de Canadá (1909–1915, 2 informes especiales aislados por ser de abril de 1914 y 7 informes anuales del *Dept. of Marine and Fisheries*).

---

## 3. Cobertura por Fuente y Volúmenes en Espera de OCR Tabular

### 3.1 Fuentes con filas extraídas (`data/processed/inquiries/source_summary.csv`)

| `source_id` | Tipo | Bruto | Can. | Fecha inc. | Fecha inq. | Hora inc. *(24 h)* | Solo reloj no-inc. | Ubic. / coords | Visib. expl. | Niebla/esp./bruma | Claro/sin niebla | Luz expl. | Simult. T+L+V | Solape `maritime` / `archives` |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `uk_bot_rothery_1882` | Narrativa completa | 188 | 188 | 49 | 88 | **23** *(16)* | 146 | 34 | 21 | 16 | 4 | 5 | **1** | 15 / 8 |
| `uk_bot_titanic_1912` | Informe formal | 1 | 1 | 1 | 1 | **1** *(1)* | 0 | 1 | 1 | 0 | 1 | 1 | **1** | 1 / 0 |
| `nm_1877_v46` | Resumen periódico | 25 | 25 | 21 | 2 | 0 | 0 | 12 | 0 | 0 | 0 | 0 | 0 | 0 / 1 |
| `nm_1878_v47` | Resumen periódico | 257 | 246 | 165 | 226 | 0 | 0 | 192 | 12 | 12 | 0 | 2 | 0 | 13 / 3 |
| `nm_1879_v48` | Resumen periódico | 255 | 244 | 207 | 226 | 0 | 0 | 193 | 10 | 10 | 0 | 1 | 0 | 36 / 9 |
| `nm_1880_v49` | Resumen periódico | 250 | 247 | 174 | 221 | 0 | 0 | 189 | 9 | 9 | 0 | 1 | 0 | 19 / 8 |
| `nm_1882_v51` | Resumen periódico | 297 | 297 | 246 | 273 | 0 | 0 | 211 | 11 | 11 | 0 | 3 | 0 | 23 / 7 |
| `nm_1883_v52` | Resumen periódico | 300 | 300 | 207 | 272 | 0 | 0 | 229 | 13 | 13 | 0 | 1 | 0 | 27 / 8 |
| `nm_1884_v53` | Resumen periódico | 293 | 280 | 225 | 265 | 0 | 0 | 215 | 30 | 30 | 0 | 5 | 0 | 30 / 8 |
| `nm_1890_v59` | Resumen periódico | 103 | 103 | 99 | 93 | 0 | 0 | 74 | 9 | 9 | 0 | 5 | 0 | 4 / 1 |
| `nm_1892_v61` | Resumen periódico | 65 | 65 | 63 | 58 | 0 | 0 | 32 | 8 | 7 | 1 | 3 | 0 | 5 / 3 |

*(Nota: la suma de solapes por fuente supera ligeramente los 171/55 canónicos porque `source_summary.csv` cuenta filas brutas por volumen antes de colapsar los 38 duplicados.)*

### 3.2 Volúmenes descargados que no emiten filas en `≤ 1913` (`volume_parse_status.csv`)
- **1 volumen sin sección estandarizada:** `nm_1876_v45` (`the-nautical-magazine-1876-volume-45`, 0 entradas con `Inquiry held`; el volumen precede al formato mensual estandarizado de 1877).
- **2 informes formales canadienses aislados por fecha `> 1913`:** `ca_dwc_1914_277` (*Saturnia*, Lower Traverse, abr. 1914; día dañado OCR `April 2»`) y `ca_dwc_1914_278` (*Montfort*, Beauport Bank, 28 abr. 1914; cabe señalar que el texto OCR del encabezado incluyó comillas/espacios que dejaron el nombre en `ca_dwc_1914_278` en la tabla de excluidos). Ambos quedan en `excluded_out_of_window.parquet`.
- **7 informes anuales de *Canada Dept. of Marine and Fisheries* (1909–1915, `p21`):** `1909v43i12p21_0579`, `1910v44i11p21_0659`, `1911v45i13p21_0744`, `1912v46i14p21_0847`, `1913v47i15p21_0943`, `1914v48i16p21_1031`, `1915v50i16p21_1119` (todos distintos de los 1901–1903 de `data/raw/archives/`). Sus apéndices del *Wreck Commissioner* están impresos como **tablas apaisadas rotadas** (p. ej. 1913 p. 189) o **tablas multicolumna** donde la columna izquierda (buque) queda desacoplada de la narrativa derecha (`"On June 17, grounded..."`) en el `_djvu.txt`. Para no emparejar buques y siniestros erróneos, se conservan descargados y con SHA-256 bajo `parse_status = pending_column_aware_ocr` y emiten **0 filas**.

---

## 4. Desglose Descriptivo (1.996 Canónicos `≤ 1913`)

- **Causa armonizada (sin rellenos por defecto; `47` permanecen `NULL`):** `stranding_or_grounding` **812** · `loss_or_wreck_unspecified` 387 · `collision` **225** · `abandoned` 177 · `foundered_or_sank` 175 · `damage_or_other_casualty` 85 · `fire_or_explosion` 57 · `null` 47 · `missing` 22 · `capsized` 7 · `ice` 2.
- **Visibilidad explícita (`1.872` permanecen `NULL`):** `fog` 44 · `thick_weather` 32 · `fog_dense` 27 · `mist_or_haze` 14 · `clear` 5 · `mixed_or_changing` 1 · `no_fog_stated` 1. En Rothery, de las `21` filas con visibilidad explícita, `11` provienen de `incident_sentence_pm1` y `10` de `incident_context_window` (otras filas tienen pista solo fuera de ventana en `narrative_visibility_hint`).
- **Menciones a faros / buques-faro / balizas nominales:** **121** registros canónicos (`58` en Rothery).
- **Deduplicación (`dedup_cluster_id`, `is_canonical_in_cluster`, `dedup_reason`):** reglas conservadoras que priorizan `official_inquiry_formal_report > official_inquiry_digest_full_narrative > official_inquiry_summary_periodical`. Se colapsaron **38** filas redundantes y se vincularon **18** casos de Rothery con su n.º oficial del *Board of Trade* publicado en *Nautical Magazine* (p. ej. *Albanian/Nydia* → `166`, *Edinburgh/Severn* → `417`, *Crighton* → `706`, *Cleopas* → `889`).

---

## 5. Auditoría Forense 1 a 1 (Defectos Reales Detectados)

### 5.1 Revisión de las 24 filas canónicas con hora automática (`inquiries_with_incident_time_audit.csv`)
Al inspeccionar las 24 citas textuales verbatim (`time_evidence_quote`) frente a la hora emitida (auditoría de IA sobre OCR, sin lectura humana del escaneo):
- **17 / 24 (70,8 %)** anclan correctamente la hora del impacto, explosión, hundimiento o abandono primario: *Woodham* (`#008`, `midnight`, abandono), *Menam* (`#025`, intervalo `8–9 p.m.`, el parser guardó `9 p.m.`), *Sidonian* (`#029`, `10.20`, meridiano `NULL`), *Damietta* (`#031`, `12.30`, meridiano `NULL`), *Duesbery* (`#044`, `2 a.m.`), *Barcelona* (`#086`, `6.20`, meridiano `NULL`, `vis=fog`), *King Arthur* (`#091`, `9 a.m.`), *Edinburgh & Severn* (`#108`, `12.20 a.m.`), *J. H. Lorentzen* (`#109`, `7 a.m.`, OCR `a.ni.`), *Streonshalk* (`#115`, `7.15`, meridiano `NULL`), *Riversdale* (`#116`, `12.30 a.m.`), *Black Swan* (`#121`, `4 p.m.`), *Eagle* (`#126`, `6.45`, meridiano `NULL`), *Nora* (`#138`, `1 a.m.`), *R. L. Alston* (`#139`, `quarter past 1 o'clock`, meridiano `NULL`), *Crighton* (`#167`, `2.15`, meridiano `NULL`) y *Titanic* (`#001`, `11.40 p.m.`).
- **7 / 24 (29,2 %)** son **falsos positivos o extremos erróneos de intervalo** que no deben usarse sin corrección manual:
  1. `uk_bot_rothery_1882#042` (*Albanian & Nydia*, `12.40 noon`): hora en que el capitán bajó a su camarote.
  2. `uk_bot_rothery_1882#054` (*Chillianwallah*, `9 a.m.`): `"not been pumped out at all after 9 a.m."` (no hora de abandono).
  3. `uk_bot_rothery_1882#095` (*Cleopas*, `9 p.m.`): `"had been below since 9 p.m."`; despertó pasadas las 4 justo antes de varar.
  4. `uk_bot_rothery_1882#106` (*Wycliffe*, `6 p.m.`): cambio de rumbo (`E. At 10 a.m.` fusionado).
  5. `uk_bot_rothery_1882#122` (*Zephyrus*, `8.10 a.m.`): `"boatswain came on dock"` (OCR `dock` por `deck` evitó la guardia).
  6. `uk_bot_rothery_1882#143` (*Tiara*, `midnight`): `"From midnight to 4 a.m. ... struck by a very heavy sea"` (golpe de mar, no varada; `very` evitó la guardia).
  7. `uk_bot_rothery_1882#181` (*Swan*, `about 6.30 p.m.`): capturó el **inicio** de `"from about 6.30 p.m. to 8.30, when she suddenly took the ground"`. La varada real en el texto fue a las **`8.30` [p.m.]**; sin embargo, su cita de visibilidad sí corresponde exactamente al impacto (*«When the vessel took the ground the weather was thick and hazy»*) y su lugar es *Hasborough Sands*.

### 5.2 Otros defectos detectados en la revisión
1. **Cita de visibilidad del *Titanic* (`uk_bot_titanic_1912#001`):** el campo `visibility_evidence_quote` capturó un radiograma previo (*«clear, fine weather since leaving. Greek steamer Athenai reports...»*) en lugar del pasaje de `11.40 p.m.` del informe `Cd. 6352`.
2. **Coordenada OCR sospechosa (`nm_1884_v53#0211`, *Demerara*):** el texto impreso OCR dice `lat. 82° 22' N., long 16° 11' W.` (probable error de dígito `3 → 8` por `32° 22' N.`, entorno de Madeira). Se conserva literal sin imputar; revisar el escaneo antes de proyectar espacialmente.
3. **Extremo inferior de `incident_year` (`1830`):** una entrada de *Nautical Magazine* sin fecha de siniestro o con fecha truncada conserva un año anterior (`1830`, probable año de referencia/construcción); la cobertura de la serie es `1876–1912`.
4. **Falsos negativos conocidos de regex/OCR en Rothery:** p. ej. *J. H. Lorentzen* (`#109`) contiene `"the weather at the time being clear at sea"` (omitido por `at the time` intercalado), *Nora* (`#138`) dice `"struck npon the Banjaard Bank"` (`npon` por `upon`), *Barcelona* (`#086`) y *Dinorah* (`#001`, `"1 a.ni. ... entered a fog"`) tienen los atributos en frases adyacentes o con OCR degradado. Esto confirma que para rescatar los ~188 juicios completos de Rothery con alta cobertura (`>75 %`), el siguiente paso rentable es lectura VLM/LLM estructurada por caso (o revisión sobre el `_djvu.txt` + escaneos PDF) y **no** seguir apilando heurísticas de regex.

---

## 6. Reproducibilidad, Artefactos y Pruebas

### 6.1 Comandos
```bash
# Reejecutar desde caché local (sin red; regenera parquet, csv, json y SHA-256)
/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.inquiries.run_all --from-cache

# Suite de pruebas unitarias e integridad (12/12 OK)
/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m unittest discover -s pipeline/inquiries -p "test_*.py" -v
```

### 6.2 Artefactos procesados (`data/processed/inquiries/artifacts_manifest.json`)
- `inquiries_all_pre1914.parquet` (`786.197 B`, `2.034` filas, SHA-256 `f1cc166e9644cbc9ebd3f1b66a549226f72ab058fadc44b5dee742c5251992e8`)
- `inquiries_canonical_pre1914.parquet` (`772.885 B`, `1.996` filas, SHA-256 `2767cbef55a23271e05107a531f554b1d028a9666957f12c8af8c528b049fa6a`)
- `inquiries_rothery_1876_1880.parquet` (`137.395 B`, `188` filas, SHA-256 `82f168191d4aa63dd4b95ac53eccecd7ae10effa73dd87063fddc0310d039684`)
- `inquiries_simultaneous_time_loc_vis.parquet` (`59.238 B`, `2` filas, SHA-256 `01d9c5e6676ae38d04ee2296ca134ec427922258496ebda71d8440b3441d68c7`) y `.csv` (`6.513 B`)
- `inquiries_with_incident_time_audit.csv` (`12.822 B`, `24` filas con citas verbatim para revisión)
- `excluded_out_of_window.parquet` (`41.064 B`, `2` filas de 1914)
- `source_summary.csv` (`1.813 B`), `volume_parse_status.csv` (`4.461 B`), `inquiries_summary.json` (`1.983 B`), `access_audit.json` (`6.565 B`), `artifacts_manifest.json` y `data/raw/inquiries/raw_manifest.json`.
