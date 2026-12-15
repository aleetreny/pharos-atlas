# Reserva Inédita de Balizamiento (`holdout_aids`)

**Corte auditado:** 2026-12-15 (UTC)
**Propósito:** Reserva oficial abierta e inédita para evaluar transferencia de clasificación **faro vs. boya, baliza y luz menor/enfilación** en países **sin** catálogos operativos ingeridos en `data/raw/{national,regional,vintages}`.
**Artefacto principal:** [`data/processed/holdout_aids/aids.parquet`](../data/processed/holdout_aids/aids.parquet) (**2.738 filas**, SHA-256 `66fad2a149d297161e9b53d473305716f35282a7358d055fc0b256d51692480f`).
**Subconjunto sin cláusula NC explícita:** [`data/processed/holdout_aids/aids_permissive.parquet`](../data/processed/holdout_aids/aids_permissive.parquet) (**2.278 filas**, SHA-256 `ca677ef69b303afe3e63e64452a647c76fe372a5e15e20a892c6af7351fe7714`).
**Espacio total añadido en disco:** **30,05 MB** (`30.046.392` bytes entre `data/raw/holdout_aids/` y `data/processed/holdout_aids/` — límite **650 MB**).

---

## 1. Protocolo de Cegamiento y Fuentes Excluidas

1. **Cero inspección de predicciones o salidas del modelo:** Durante la construcción y auditoría de esta reserva **no** se leyeron `classified.parquet`, `classification*.json`, `data/processed/release/`, `separate/transfer/` ni métricas/predicciones de ningún clasificador, ni se realizó ningún cruce con la release. El test `test_blinding_no_release_or_model_references_in_code` verifica que ningún script de `pipeline/holdout_aids/` referencia esos ficheros.
2. **Cero fuentes prohibidas:** No se usaron NGA/Marlin, USCG, OpenStreetMap, Wikimedia/Wikidata/Wikipedia, ARLHS ni clasificaciones previas del repositorio.
3. **Cero inferencias por altura, alcance o texto libre:** Cada fila se mapea exclusivamente mediante tablas deterministas explícitas sobre la clase/código oficial del proveedor. Ningún umbral de altura focal o alcance nominal interviene en `station_type`.
4. **25 países ya inventariados y excluidos** (verificados en `data/raw/{national,regional,vintages}` y sus `raw_manifest.json`): `AR, AU, BR, CA, CL, CO, DE, EC, ES, FI, FR, GB (UK), GR, IE, IN, JP, KR, MA, NL, NO, SE, TR, TW, US, UY`.
   - *Divulgación sobre Nueva Zelanda (`NZ`):* `data/raw/crownlights/` contiene 8 notas históricas textuales breves (`nz-akaroa.txt`, `nz-brett.html`, etc.) y 5 extractos `ajhr-1909..1917.txt`, pero **no** un catálogo operativo de balizamiento en `national/regional/vintages`. Conviene tenerlo presente si se evalúa aislamiento histórico de esos 8 faros concretos.

---

## 2. Resumen Cuantitativo por Fuente y País

| País | Fuente (`source`) | Autoridad oficial | Licencia (`license_tier`) | ¿Incluye negativos? | Filas | `lighthouse` | `buoy` | `beacon` | `leading_light` | `port_light` | `unknown` |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| **EE** | `ee_nma` | Transpordiamet (Estonian Transport Admin.) | CC-BY-4.0\* (`permissive_attribution`) | Sí | 1.682 | 55 | 1.356 | 157 | 114 | 0 | 0 |
| **IS** | `is_lmi` | Náttúrufræðistofnun Íslands / LMÍ (`IS 50V`) | CC-BY-4.0 (`permissive_attribution`) | **No** (solo positivos) | 108 | 108 | 0 | 0 | 0 | 0 | 0 |
| **LV** | `lv_lja` | VSIA Latvijas Jūras administrācija (`ajd_2026.zip`) | CC-BY-4.0 (`permissive_attribution`) | Sí | 78 | 18 | 32 | 4 | 24 | 0 | 0 |
| **NZ** | `nz_mnz` | Maritime New Zealand (`Lighthouses_view`) | CC-BY-3.0-NZ (`permissive_attribution`) | **No** (solo positivos) | 23 | 23 | 0 | 0 | 0 | 0 | 0 |
| **NZ** | `nz_ecan` | Environment Canterbury (`Harbours/MapServer/0`) | CC-BY-3.0-NZ (`permissive_attribution`) | Sí (solo negativos) | 387 | 0 | 119 | 46 | 0 | 0 | 222 |
| **NZ** | `nz_nrc` | Northland Regional Council (`Navigation_Markers`) | CC-BY-4.0-NC\*\* (`non_commercial_attribution`) | Sí (solo negativos) | 460 | 0 | 138 | 148 | 6 | 0 | 168 |
| **Total** | **6 fuentes (4 países)** | — | **2.278 permisivas + 460 NC** | — | **2.738** | **204** | **1.645** | **355** | **144** | **0** | **390** |

*\*Nota de licencia Estonia (`ee_nma`):* Todas las distribuciones del API oficial `avaandmed.eesti.ee` (guardado en `data/raw/holdout_aids/ee_nma/avaandmed_meta.json`, actualizado en 2025-06-26 / 2026-11-09) declaran `CC_BY_4.0` (`restricted: false`). Una ficha histórica del catálogo `geoportaal.ee` mencionaba `CC BY-SA 3.0`; se documenta explícitamente en la columna `license` de cada fila para trazabilidad legal.
*\*\*Nota de licencia Northland (`nz_nrc`):* El ítem oficial de ArcGIS Online (`bcae6e82157042738591cf419737d0cd`, guardado en `agol_item.json`) declara literalmente `"Creative Commons Attribution 4.0 New Zealand (CC BY 4.0) non-commercial licence"`. Se incluye en `aids.parquet` etiquetada como `non_commercial_attribution` (apta para evaluación académica no comercial) y se **excluye** de `aids_permissive.parquet`.

### Cortes recomendados para evaluación sin sesgo

- **Estricto marítimo (`is_maritime_aton == True`, n = 1.875):** `lighthouse` 201, `buoy` 1.149, `beacon` 353, `leading_light` 136, `unknown` 36.
- **Estricto marítimo + solo permisivas (`license_tier == 'permissive_attribution' & is_maritime_aton`, n = 1.551):** `lighthouse` 201, `buoy` 1.011, `beacon` 205, `leading_light` 130, `unknown` 4.
- **Con negativos emparejados en el mismo país (`country in {'EE','LV','NZ'} & is_maritime_aton`, n = 1.767):** `lighthouse` 93, `buoy` 1.149, `beacon` 353, `leading_light` 136, `unknown` 36. *(Separar `IS`, que es un registro topográfico solo de positivos.)*
- **Estonia solo mar abierto (excluyendo además las 47 balizas `ServRegion='Siseveed'` marcadas con `Inlandwater='f'`, n = 1.126):** `lighthouse` 52, `buoy` 813, `beacon` 155, `leading_light` 106.
- **Por qué `port_light = 0`:** Ninguna de las 6 fuentes asigna una clase explícita de *luz portuaria/de escollera* distinta de `Tulepaak`, `BCNSPP` o `beacon`. No se promovieron filas con `Harbour`/`Locode` en Estonia ni nombres que contengan *harbour/sadama* para evitar heurísticas propias; la columna `harbour_or_region` conserva ese metadato intacto.

---

## 3. Semántica Soporte vs. Función y Esquema

Cada fila separa de forma estricta:
- **`original_type` / `original_type_code` / `original_subtype`:** etiqueta y código literales de la fuente.
- **`support_type`:** soporte físico estructural (`lighthouse_tower` 96, `viti_unspecified` 108, `lighted_beacon` 250, `beacon` 141, `daymark_beacon` 28, `lattice_beacon` 27, `pile_beacon` 1, `pile_or_post` 46, `buoy` 514, `spar_buoy` 1.131, `sign` 242, `mixed` 57, `unknown` 97).
- **`function_type`:** rol de navegación (`coastal_lighthouse`, `general_light`, `light_support`, `navigation_light_viti`, `leading`, `leading_front`, `leading_rear`, `leading_front_and_rear`, `sector_light`, `daymark`, `lateral_port`, `lateral_starboard`, `lateral_preferred_channel_port`, `cardinal_north/east/south/west`, `isolated_danger`, `safe_water`, `special_purpose`, `special_purpose_odas`, `general_warning_mark`, `speed_or_special_mark`, `regulatory_sign`, `regulatory_zone_marker`, `bylaw:*`).
- **`station_type`:** vocabulario armonizado solicitado (`lighthouse`, `buoy`, `beacon`, `leading_light`, `port_light`, `unknown`).
- **Indicadores booleanos anulables:** `is_lit`, `is_leading_mark`, `is_inland`, `is_maritime_aton`, `source_has_negatives`.

### Detalles y cautelas por fuente

1. **Estonia (`ee_nma`, n = 1.682):**
   - *Coordenadas:* `Latitude`/`Longitude` en el XML `nma.Navimark.v1` están codificadas en **millonésimas de minuto de arco** (`grados × 60.000.000`). Validado en test unitario contra el WFS INSPIRE `TN.WaterTransportNetwork.Beacon` (`TN_001`, Narva-Jõesuu tuletorn, transformado desde `EPSG:3301` a `EPSG:4326`): discrepancia **< 0,001 m** (`59.4681062, 28.0403660`).
   - *Faros con función de enfilación:* Los 55 `Tuletorn` (`Type=10`) comprenden 34 `Tuletorn` puros (31 marítimos + 3 interiores) y **21 `Tuletorn` de enfilación** (`sihi ülemine` 11, `sihi alumine` 9, `sihi alumine/ülemine` 1). Se asignan a `station_type='lighthouse'` porque `Type=10` es legal y estructuralmente un faro, preservando `support_type='lighthouse_tower'`, `function_type='leading_*'` e `is_leading_mark=True` para permitir ambos cortes (55 totales vs. 34 no-enfilación). Los `Tulepaak, sihi *` (`Type=11`, n = 114) se asignan a `station_type='leading_light'` con `support_type='lighted_beacon'`.
   - *`Päevamärk` (`Type=20`, n = 28):* Cuatro registros con `LightChar` no nulo (`Päevamärk` 2, `sihi ülemine` 1, `sihi alumine` 1) conservan `station_type='beacon'` y `is_lit=True` con nota explícita.
   - *Aguas interiores:* `Inlandwater='t'` marca 509 filas (3 `Tuletorn`, 8 `Tulepaak` de enfilación, 2 `Päevamärk`, 496 `tooder`). Adicionalmente, 47 `tooder` fluviales tienen `ServRegion='Siseveed'` con `Inlandwater='f'`; se respeta el booleano oficial en `is_inland` y se conserva `ServRegion` en `harbour_or_region`.
   - *Duplicados exactos de origen:* Dos pares de boyas del puerto de Triigi (`EstNo` `907` y `908`) aparecen duplicados idénticamente en el XML oficial; se conservan ambos con sufijo `#2` (`907#2`, `908#2`) en lugar de eliminarlos silenciosamente.

2. **Letonia (`lv_lja`, n = 78):**
   - *Origen:* Shapefiles S-57 derivados de carta a escala **1:90.000** (`ajd_2026.zip`, reproyectados desde `WGS_84_Mercator_variant_A` a `EPSG:4326`). Al ser escala costera 1:90.000, no incluye balizamiento intraportuario fino.
   - *Fusión maestro/esclavo S-57 (sin doble conteo):* `90000LIGHTS(P).shp` contiene 159 registros: se excluyen **86** `air obstruction light` (aeronáuticas) y **1** `flood light` (proyector blanco fijo sobre pilote `PILPNT` en Liepāja a `0,0 m`). Las **72** luces marítimas restantes coinciden **72/72 (100 %, 0 sin emparejar)** a `< 5 m` con objetos soporte maestros (`LNDMRK`, `BCNSPP`, `BOY*`), por lo que sus atributos lumínicos se adjuntan al soporte maestro en lugar de emitir filas duplicadas.
   - *Faros (`LNDMRK`):* Se filtran estrictamente por atributos S-57 `CATLMK == 'tower'` y `FUNCTN` contiene `'light support'` (**18** faros costeros activos, todos con `is_lit=True`; `Daugavgriva lighthouse` tiene además `CATLIT='leading light'` → `is_leading_mark=True`). Esto excluye automáticamente el mástil `Skiing hil` (`CATLMK='mast'`, `FUNCTN='light support'`, `not visually conspicuous`) y las torres de telecomunicaciones/radar/aerogeneradores. También queda fuera `Slitere Lighthouse` (torre sin `FUNCTN`, inactiva/museo) por no inferir por nombre.
   - *36 filas* contienen identificador del Almirantazgo en `OBJNAM` (extraído en `admiralty_id_raw`). 1 fila (`BCNSPP:LV 0000729365 00001`) carece de nombre en origen.

3. **Islandia (`is_lmi`, n = 108):**
   - *Origen:* WFS `IS_50V:mannvirki_punktar` filtrado por el código oficial `fitjuflokkur=201, mannvirki=6510` (*Viti*).
   - *Cautela semántica crítica:* Es un registro topográfico **solo de positivos** (`source_has_negatives=False`, sin boyas ni balizas). Además, en islandés *viti* engloba tanto faros costeros mayores como luces costeras menores, por lo que se registra `support_type='viti_unspecified'` y `function_type='navigation_light_viti'`. **91** filas incluyen código del Almirantazgo (`L4xxx`) en `ath` (extraído en `admiralty_id_raw`).

4. **Nueva Zelanda (`nz_mnz` 23 + `nz_ecan` 387 + `nz_nrc` 460 = 870):**
   - `nz_mnz`: Los 23 faros costeros operados por Maritime NZ (`LightType='Lighthouse'`), todos `is_lit=True`, `source_has_negatives=False`. Incluye material/tipo de torre y óptica en `notes`.
   - `nz_ecan`: 387 marcadores portuarios/costeros de Canterbury (`Buoy` 119 → `buoy`; `Post` 46 → `beacon`; `Shore/bank Sign` 165 y 57 registros compuestos como `Shore/bank Sign,Post` → `unknown` para no adivinar soporte único). Incluye algunos marcadores interiores (p. ej. `danger dam`); `is_inland` se deja nulo al no existir campo oficial de dominio hídrico. `Purpose_of_asset` literal se conserva en `original_subtype` y normalizado con prefijo `bylaw:` (o `lateral_port`) en `function_type`.
   - `nz_nrc`: 461 registros descargados; **1 fila descartada por geometría nula** (`OBJECTID=447`, `REG.602623`, *Parua Bay 5 knot buoy*), quedando **460**. Como varios marcadores comparten `IRISID` (412 `IRISID` únicos frente a 461 `OBJECTID`s), `source_id` usa `OBJECTID:IRISID`. Las 30 filas etiquetadas solo como `mark` (`North/East/South/West cardinal mark`, `Isolated danger mark`, `Special mark`, `Preferred channel to port`) y 2 `Sector light` conservan `support_type='unknown'` y `station_type='unknown'` (con `is_maritime_aton=True`) sin adivinar boya vs. baliza desde texto libre; las 136 señales/carriles (`Ski lane`, `Information sign *`, `Speed sign`) llevan `is_maritime_aton=False`.

---

## 4. Obstáculos Reales y Fuentes Descartadas (`probe_log.json`)

Todos los sondeos se ejecutaron de forma respetuosa (1 petición por endpoint, sin eludir 401/403/CAPTCHA/anti-bot ni licencias restrictivas):

| País | Recurso sondado | Estado real | Motivo de exclusión |
|---|---|---|---|
| **NZ** | `LINZ Data Service` WFS (`data.linz.govt.nz`) | HTTP 401 | Requiere clave API registrada (y los ENC NZ exigen registro IHO S-63). |
| **NZ** | `catalogue.data.govt.nz` CKAN | Intersticial anti-bot | Devolvió HTML *"Pardon Our Interruption"*; detenido al instante. |
| **NZ** | Bay of Plenty RC (`MaritimeNavigationalAidAccela`, 919 filas) | **CC BY-ND** | Licencia explícita *Sin Derivadas* (solo forma no adaptada); excluido del parquet normalizado. Metadato guardado en `audit_meta/` como evidencia. |
| **NZ** | Bay of Plenty RC (`gis.boprc.govt.nz/.../MapServer/35`, CC BY 3.0 NZ) | Timeout | Agotó tiempo (10–12 s) en dos sondeos. |
| **NZ** | ECan `Navigation_Safety/MapServer/2` (129 filas) | Omitido | Esquema más pobre (solo `NAME`) y solapado con `Harbours/MapServer/0`. |
| **NZ** | Gisborne DC (`navigations_new`, 7 filas) | Omitido | Sin tipo explícito ni licencia CC abierta. |
| **NZ** | Otros consejos regionales (`nrc`/`wrc`/`mdc` directos; `AT`/`ORC`/`GWRC` AGOL) | 502 / Timeout / Sin capa | Servidores directos inalcanzables o solo publican áreas de fondeo/amarres, no inventario puntual de AtoN. |
| **DK** | DMA (`kort.dma.dk`, `map.dma.dk`), GST, `dataforsyningen.dk`, `opendata.dk`, `soefartsstyrelsen.dk` | Timeout / 502 / 401 / 404 | 0 capas de AtoN entre los 83 ítems AGOL de `msdi_gst.dk`/`sofart.dk`. *Dansk Fyrliste* se distribuye como documento/PDF y los ENC de GST son S-57 no abiertos en bloque. |
| **PT** | Instituto Hidrográfico (`dados.gov.pt`, `geoportal.hidrografico.pt`), AMN, `azpt_admin` (Açores) | Sin capa / 502 TLS / 499 / 404 | Los 55 datasets CC-BY del IH en `dados.gov.pt` son batimetría, costa, TSS, SAR, radar HFR, orcas y avisos locales (0 *Lista de Luzes*). `geoportal.hidrografico.pt` falla por certificado TLS (`geomil-gmt.hidrografico.pt`). `azpt_admin/Navigation_Aids` exige token (ArcGIS 499). La *Lista de Luzes Vol. I* se ofrece como publicación digital en Loja do Navegante, no como vector abierto masivo. |
| **LV** | `notice.lja.lv/lights_marks.php` | Omitido (sin licencia) | Tabla web pública (HTTP 200) sin licencia abierta explícita; se ingirió solo `ajd_2026.zip` (`CC-BY-4.0`). |
| **LT** | `data.gov.lt`, `get.data.gov.lt`, `geoportal.lt` CSW | HTTP 500 / 404 | Portal nacional caído (500) y CSW 404. |
| **PL** | SIPAM WFS (`ogc.sipam.gov.pl`) y ATOM (`sipam.gov.pl`), `gis.umgdy.gov.pl` | Timeout / 502 DNS | Ambos endpoints de SIPAM agotaron 15 s; `gis.umgdy.gov.pl` sin resolución DNS. |
| **BE** | `gis.afdelingkust.be` WFS, `mercator.vlaanderen.be` WFS, `data.gov.be` | Sin capa / 404 | 11 capas en Afdeling Kust (solo límites marítimos/costa) y 372 en Mercator (0 boyas/luces). |
| **HR** | `rosp.plovput.hr`, `data.gov.hr`, `geoadriatic.hhi.hr`, `hhi_01` AGOL | reCAPTCHA / 0 / 404 | `rosp.plovput.hr` carga script de Google reCAPTCHA y carece de licencia abierta; descartado sin intentar extracción. |
| **SI / RO / CY** | Portales CKAN nacionales | 0 / 0 / 404 | Sin datasets de balizamiento. |
| **Pacífico** | `pacificdata.org` CKAN | HTTP 403 Cloudflare | Desafío anti-bot; omitido. |

---

## 5. Reproducción, Procedencia y Pruebas

```bash
/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.holdout_aids.fetch
/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.holdout_aids.normalize
/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m unittest discover -s pipeline/holdout_aids -p 'test_*.py' -v
```

- **Pruebas unitarias y de invariantes** ([`pipeline/holdout_aids/test_holdout_aids.py`](../pipeline/holdout_aids/test_holdout_aids.py)): **12/12 OK** (0,062 s). Comprueban conversión de micro-minutos de Estonia contra WFS INSPIRE `TN_001`, separación soporte/función, marcas ambiguas `unknown`, esquema y no-nulidad, unicidad `(source, source_id)`, ausencia de países excluidos y tokens prohibidos, bounding boxes WGS84, SHA-256 de cada fichero bruto del manifiesto y por fila, subconjunto permisivo sin `BY-ND`, exclusiones S-57 de Letonia, límite de disco ≤ 650 MB y cegamiento de código.
- **Manifiesto completo de ficheros brutos y SHA-256:** [`data/processed/holdout_aids/raw_manifest.json`](../data/processed/holdout_aids/raw_manifest.json) (13 ficheros, 5,04 MB en manifiesto; 29,75 MB incluyendo shapefiles extraídos de `ajd_2026.zip`).
