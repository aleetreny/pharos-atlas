# `usdates` — Auditoría y extracción federal adicional (EE. UU.)

Extracción y verificación individual de nuevas fechas oficiales federales de primer encendido (`first_lit`) y reconversión óptica (`fresnel_conversion`) para faros de Estados Unidos, sin repetir ninguno de los 42 registros previos de `data/processed/reference_040/global/event_claims.parquet`, los 32 hechos proyectados de `research/validation/chronicle_projection.csv` ni pares ya fechados en `data/processed/reference_040/global/stations.parquet` (incluido Cape Hatteras `wd:Q2508238`, 1803/1854). El paquete `release/` no fue modificado.

La lectura documental corresponde a agentes de IA, sin validación humana. Los resultados de este informe se refieren al inventario congelado 0.4.0. La [proyección en 0.5.0](episodes.md) exige además identificación explícita de la óptica, de la sustitución y del emplazamiento. Solo nueve de las 18 reformas ópticas se incorporan al año de reconversión Fresnel. Los demás episodios se reclasifican y se descartan los 26 testimonios antiguos con créditos externos.

## 1. Resumen ejecutivo

| Métrica | Valor |
| --- | ---: |
| Filas totales en `data/processed/usdates/events.parquet` | **78** |
| Filas aceptadas (`accepted=True`, `open_redistribution_ok=True`) | **45** |
| Estaciones únicas en `accepted=True` | **43** |
| — `first_lit` aceptados (27 estaciones nuevas; 3 corrigen `p571`, 4 tenían `p571` vacío) | **27** |
| — `fresnel_conversion` aceptados (18 estaciones nuevas; 0 solape con las 3 del release) | **18** |
| Filas en cuarentena (`accepted=False`) | **33** |
| — Con `third_party_flag=True` y `open_redistribution_ok=False` | **5** |
| Rango temporal aceptado | **1764–1906** |
| Descargas nuevas en `data/raw/usdates/` (tope 350 MB) | **179,59 MiB** (188,31 MB / 188 312 942 B) |
| Pruebas automatizadas (`pipeline/usdates/test_usdates.py`) | **10 / 10 OK** |
| SHA-256 de `events.parquet` | `b41285e1a83d6586407e25142aa02bca7c65335cb594af2aef66fc6f2c4e4e79` |

Nota: dos estaciones recibieron ambos eventos nuevos (`wd:Q7417304` Sandy Hook: 1764 y 1857; `wd:Q79273554` Old Cape Henry: 1792 y 1857), y `wd:Q2105159` Portland Head ya tenía `first_lit=1791` en el release y suma `fresnel_conversion=1855`. En `stations.parquet` (1 090 estaciones `US`; 1 103 con territorios `PR/VI/GU/UM`), la base previa tenía 29 `year_first_lit` y 3 `year_fresnel_upgrade`; estas 45 filas amplían la cobertura federal verificada en +27 `first_lit` y +18 `fresnel_conversion` (pendiente de proyección/revisión de licencias externas del release).

## 2. Desglose por fuente y método de verificación

| Fuente (`source`) | Aceptadas | Cuarentena | Licencia / estatus |
| --- | ---: | ---: | --- |
| `us_lhb_annual_report` (GPO FY 1855, 1857, 1858, 1891, 1893–94, 1896–97, 1901) | 24 | 15 | Dominio público federal (17 U.S.C. § 105; pre-1929) |
| `nps_gov` (páginas `nps.gov` cacheadas y nuevas) | 10 | 5 | Dominio público federal (17 U.S.C. § 105; salvo `cabr` en cuarentena) |
| `uscg_cg232_gutenberg` (USCG CG-232, 1953, PG #48617) | 6 | 6 | Dominio público federal (17 U.S.C. § 105) |
| `uscg_historian_wayback` (`LH*.html` cacheados) | 4 | 5 | Dominio público federal solo en páginas/bloques `<hr>` sin crédito de terceros |
| `nps_hsr_ia` (*Three Sisters Lighthouses HSR*, NPS 1986, `micro_IA41152638_0525`) | 1 | 0 | Dominio público federal (personal NPS, U.S. Depository 326) |
| `us_comm_lighthouses_ia` (FY 1915–22, `bub_gb_B2dYAAAAYAAJ`, solo OCR) | 0 | 1 | Dominio público federal (no descargado el PDF; cita prospectiva + duplicado) |
| `uscg_ak_1990_reprint_quarantined` (`lighthousesother00unit`) | 0 | 1 | Reimpresión USCG de texto de 1974 del *State of Alaska Division of Parks* «con permiso» |

Por método de verificación en las 45 aceptadas: **24** por inspección visual directa de escaneos PDF GPO (`pdf_scan_visual`, con `printed_page`, `pdf_page` y `raw_sha256` del PDF real), **14** por coincidencia textual literal contra HTML normalizado (`html`) y **7** contra texto plano normalizado (`txt`).

### Accesos bloqueados respetados (sin evasión)
- `loc.gov` (HABS/HAER JSON API): **HTTP 403**, respetado y registrado en `data/raw/usdates/fetch_manifest.json`.
- `fraser.stlouisfed.org` (Treasury 1855): **HTTP 502**, omitido y registrado.

### Fuentes cacheadas descartadas por semántica o derechos
- `data/raw/history/us1994.pdf`: solo campos tabulares (`Year Station Established`, `Year Existing Historic Tower Constructed`, `Original Optic`), sin narrativa explícita de encendido o reconversión.
- `lighthousesother00unit` (IA): el prefacio indica publicación original de 1974 por *Alaska Division of Parks* reimpresa con permiso por USCG; volumen completo en cuarentena (`Sentinel Island` figura como fila representativa).
- `cabr_learn_historyculture_the_lighthouses_of_cabrillo_national_monument.html` (NPS): contiene agradecimiento editorial por información suministrada por dos autoras externas; en cuarentena.
- Las otras 12 páginas `nps.gov` citadas fueron auditadas y no contienen créditos textuales de terceros.

## 3. Hallazgo crítico de derechos en `uscg_historian_wayback` (no se tocó el release)

El script `pipeline/usdates/audit_uscg_rights.py` auditó las **32** páginas `LH*.html` cacheadas en `data/raw/chronicles/uscg_historian_wayback/` (934 bloques separados por `<hr>`, 472 con crédito de terceros):
- **8 páginas con aviso global de terceros** (excluidas por completo): `LHCT`, `LHMA`, `LHME`, `LHNH`, `LHRI` (cabecera de Jeremy D'Entremont); `LHAK`, `LHAL`, `LHCA` (pie de Anne Puppa / CCUSLHS).
- **16 páginas mixtas** con créditos por entrada (`Researched and written by` / `drafted by` / `&nbsp;`, que el extractor previo `pipeline/chronicles/extract.py` no detectaba): `LHDE`, `LHFL`, `LHGA`, `LHHI`, `LHIL`, `LHIN`, `LHLA`, `LHMD`, `LHMI`, `LHMN`, `LHMS`, `LHNC`, `LHNJ`, `LHNY`, `LHVA`, `LHWI`.
- **8 páginas sin créditos textuales de terceros**: `LHOH`, `LHOR`, `LHPA`, `LHPR` (solo cortesías fotográficas), `LHSC`, `LHTX`, `LHVT`, `LHWA`.

En las **30** filas `uscg_historian_wayback` del `event_claims.parquet` vigente (todas marcadas `open_redistribution_ok=True` en el release): **26** presentan crédito de terceros (**22** a nivel de entrada y **4** en página global), y solo **4** (`Sombrero Key`, `American Shoal`, `Fenwick Island`, `Georgetown`) carecen de crédito en su bloque. De los **22** hechos proyectados a `chronicle_projection.csv` provenientes de USCG Historian, **18** quedan afectados (15 `explicit_first_exhibition` por entrada, 2 `explicit_first_exhibition` por página global y 1 `explicit_optic_replacement` por entrada: `Whitefish Point` 1857).

## 4. Criterios de aceptación, notas de co-intervención y cuarentena

- **Cero aceptación** de `Year established`, `Year Built`, `Original Lens`, `Year Current Tower(s) First Lit`, `fresnel_original`, lentes *steamer's* (`Greenbury Point`, `Concord Point`), linternas de poste en estaciones de niebla previas (`Point Montara`, donde el escaneo PDF p. 195 además corrigió el día OCR `20` → **26 nov 1900**), ni rangos fiscales sin año calendario exacto (`FY 1855` p. 294: `Portsmouth` fue el **29 dic 1854** y `Portland Head` el **3 ene 1855**).
- **Tabla de aceite del Distrito 10 (`FY 1855` p. 395)**: en cuarentena (mezcla balizas y luces principales sin orden óptico; p. 394 muestra que varios aún necesitaban lentes).
- **Correcciones a `p571` de Wikidata en `first_lit` aceptados (3)**: `Absecon` (`1857` vs `1856`), `Fort Point TX` (`1882` vs `1881`), `Heceta Head` (`1894` vs `1892`); además 4 no tenían `p571`.
- **Co-intervenciones y torres predecesoras**: todas las filas `accepted=True` documentan co-intervenciones en `co_intervention_note` (p. ej. linterna nueva en `Lazaretto Point`, `Sandy Hook`, `Three Sisters`; renovación en `Tybee`; campana/revestimiento en `Portland Head`; torre predecesora en tierra en `Smith Point` y 1.ª torre en `Bodie Island`, ambas con `year_station_established` ya en `stations.parquet`). `Thomas Point` (1855) se dejó en cuarentena porque `wd:Q7793202` corresponde a la torre offshore de 1875 y carece de `year_station_established=1825`.
- **Principales motivos de las 33 filas en cuarentena**:
  - Derechos / terceros (`open_redistribution_ok=False`): **5** (reimpresión Alaska 1974, NPS `cabr`, `LHME`, `LHCA`, `LHVA`).
  - `station_id` duplicados sin fusionar o torres gemelas divididas: **8** (`Shinnecock/Great West Bay`, `Point Isabel`, `Navesink` 0 m, `Cape Elizabeth`, `Assateague`, `Rock of Ages`, `Cape Spencer`, `Cape St. Elias`; además `Greenbury Point` duplica ID y es *steamer's lens*).
  - Reemplazo de torre / reubicación / buque-faro previo: **7** (`Cape Henry` 1881, `New Point Loma` 1891, `Cape Romain` 1858, `Table Bluff` 1892, `Conneaut` 1897, `Charleston` 1962, `Savannah` 1964).
  - Conflictos de fecha u orden óptico: **5** (`Newport News Middle Ground` 1891 vs `est=1871` SHPO, `Bald Head` 1796 vs `est=1789`, `Morris Island` 1.º orden CG-232 vs 2.º orden LHB 1858 + cambio de característica, `Long Island Head` 1794 vs 1819, `Thomas Point` torre en tierra vs shoal).
  - Óptica no Fresnel / linterna de poste / año fiscal ambiguo / fecha en blanco / tabla de aceite / redacción `established`: **8** (`Greenbury Point`, `Concord Point`, `Point Montara`, `Little River`, `Whaleback`, `Bogue Bank`, `Forty Mile Point`, tabla Distrito 10).

## 5. Lista completa de 45 eventos aceptados

### `first_lit` (27)

| `station_id` | Estación | Est. | Año | Fecha textual | Fuente | Verif. |
| --- | --- | :---: | ---: | --- | --- | --- |
| `wd:Q7417304` | Sandy Hook Light | NJ | 1764 | June 11, 1764 | `uscg_cg232_gutenberg` | `txt` |
| `wd:Q79273554` | Old Cape Henry Lighthouse | VA | 1792 | 1792 | `uscg_cg232_gutenberg` | `txt` |
| `wd:Q4712967` | Alcatraz Island Light | CA | 1854 | June 1, 1854 | `nps_gov` | `html` |
| `wd:Q7260174` | Pungoteague Creek Light | VA | 1854 | November 1, 1854 | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q5250673` | Deepwater Shoals Light | VA | 1855 | February 6, 1855 | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q5471860` | Fort Point Light, San Francisco | CA | 1855 | February 1, 1855 | `nps_gov` | `html` |
| `wd:Q6276887` | Jordan Point Light | VA | 1855 | February 7, 1855 | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q7208260` | Point of Shoals Light | VA | 1855 | February 6, 1855 | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q7354450` | Rock Harbor Light | MI | 1855 | 1855 | `nps_gov` | `html` |
| `wd:Q7995387` | White Shoal Light (James River) | VA | 1855 | February 6, 1855 | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q4669685` | Absecon Light | NJ | 1857 | January 15, 1857 | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q4818964` | Au Sable Light | MI | 1874 | August 19, 1874 | `nps_gov` | `html` |
| `wd:Q6083855` | Isle Royale Light | MI | 1875 | 1875 | `nps_gov` | `html` |
| `wd:Q5476370` | Fowey Rocks Light | FL | 1878 | summer 1878 | `nps_gov` | `html` |
| `wd:Q5471862` | Fort Point Light (Galveston) | TX | 1882 | 1882 | `uscg_historian_wayback` | `html` |
| `wd:Q5584112` | Goose Rocks Light | ME | 1890 | December 31, 1890 | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q15222063` | Great Duck Island Light | ME | 1890 | December 31, 1890 | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q6695163` | Lubec Channel Light | ME | 1890 | December 31, 1890 | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q7084412` | Old Mackinac Point Light | MI | 1892 | October 25, 1892 | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q7489849` | Sharkfin Shoal Light | MD | 1892 | August 1, 1892 | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q7588222` | St. George Reef Light | CA | 1892 | October 20, 1892 | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q5696191` | Heceta Head Light | OR | 1894 | March 30, 1894 | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q4905043` | Big Bay Point Light | MI | 1896 | October 20, 1896 | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q4954459` | Braddock Point Light | NY | 1896 | August 17, 1896 | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q7439903` | Sea Girt Light | NJ | 1896 | December 10, 1896 | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q7207940` | Point Arguello Light | CA | 1901 | February 22, 1901 | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q12061785` | Mile Rocks Light | CA | 1906 | 1906 | `nps_gov` | `html` |

### `fresnel_conversion` (18)

| `station_id` | Estación | Est. | Año | Fecha textual | Orden | Fuente | Verif. |
| --- | --- | :---: | ---: | --- | --- | --- | --- |
| `wd:Q4286384` | Bodie Island Light | NC | 1854 | 1854 | 4th | `nps_gov` | `html` |
| `wd:Q2105290` | Portsmouth Harbor Light | NH | 1854 | December 29, 1854 | 4th | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q7420934` | Sapelo Island Light | GA | 1854 | 1854 | 4th | `uscg_historian_wayback` | `html` |
| `wd:Q5178935` | Cove Point Light | MD | 1855 | June 21, 1855 | 5th | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q5464053` | Fog Point Light | MD | 1855 | August 18, 1855 | 5th | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q6505839` | Lazaretto Point Light | MD | 1855 | June 14, 1855 | 4th | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q7195628` | Piney Point Light | MD | 1855 | June 5, 1855 | 5th | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q2105159` | Portland Head Light | ME | 1855 | January 3, 1855 | 4th | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q7545272` | Smith Point Light | VA | 1855 | August 7, 1855 | 4th | `us_lhb_annual_report` | `pdf_scan_visual` |
| `wd:Q4876463` | Bear Island Light | ME | 1856 | 1856 | 5th | `nps_gov` | `html` |
| `wd:Q5034856` | Cape Henlopen Light | DE | 1856 | 1856 | 1st | `uscg_cg232_gutenberg` | `txt` |
| `wd:Q5599792` | Great Point Light | MA | 1857 | 1857 | Fresnel | `uscg_cg232_gutenberg` | `txt` |
| `wd:Q79273554` | Old Cape Henry Lighthouse | VA | 1857 | 1857 | dioptric Fresnel | `uscg_cg232_gutenberg` | `txt` |
| `wd:Q16896471` | Pass Christian Light | MS | 1857 | 1857 | 4th | `uscg_historian_wayback` | `html` |
| `wd:Q7417304` | Sandy Hook Light | NJ | 1857 | 1857 | 3rd | `nps_gov` | `html` |
| `wd:Q7859692` | Tybee Island Lighthouse | GA | 1857 | 1857 | 2nd | `uscg_cg232_gutenberg` | `txt` |
| `wd:Q6755249` | Marblehead Light | OH | 1858 | 1858 | 4th | `uscg_historian_wayback` | `html` |
| `wd:Q7797819` | Three Sisters of Nauset | MA | 1858 | October 1858 | 6th | `nps_hsr_ia` | `txt` |

## 6. Reproducción

```bash
P=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
PYTHONPATH="$PWD/_local/deps:$PWD" "$P" -m pipeline.usdates.build
PYTHONPATH="$PWD/_local/deps:$PWD" "$P" -m unittest discover -s pipeline/usdates -p "test_*.py" -v
PYTHONPATH="$PWD/_local/deps:$PWD" "$P" -m pipeline.usdates.audit_uscg_rights
```

Salidas generadas:
- `data/processed/usdates/events.parquet` (tabla principal con citas `evidence` locales y hashes SHA-256)
- `data/processed/usdates/summary.json` (conteos exactos y auditoría completa de las 32 páginas USCG y 30 filas legacy)
- `data/processed/usdates/manifest.json` (SHA-256 y bytes de salidas y de todos los ficheros crudos referenciados)
