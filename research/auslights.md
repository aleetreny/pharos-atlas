# `auslights` — Encendidos y conversiones Fresnel australianos de fuentes oficiales permisivas

Revisión por agente de IA sin validación humana. Este informe conserva el contraste con el corte congelado 0.4.0. La [proyección 0.5.0](episodes.md) trata la reforma de Cape Moreton como cambio catadióptrico y contabiliza una sola vez los dos pares identificados de Cape Leeuwin y Cape du Couedic. Cape St Albans sigue en revisión por falta de identificadores en la ficha histórica.

Auditoría fila a fila, pipeline reproducible offline y tabla verificada de fechas explícitas de primer encendido (`first_lit`) y conversión Fresnel (`fresnel_conversion`) para faros australianos, construida exclusivamente a partir de fuentes oficiales bajo licencia permisiva verificada y cruzada en modo solo lectura contra `data/processed/reference_040/global/stations.parquet` y `membership.parquet`.

> **Aviso de alcance y redistribución:** No se ha modificado ningún archivo fuera de `pipeline/auslights/`, `data/raw/auslights/`, `data/processed/auslights/` y este informe (`research/auslights.md`). La columna `evidence` de `events.parquet` contiene extractos textuales exactos **solo para auditoría local**; las exportaciones abiertas aguas abajo deben apoyarse en `evidence_sha256` sin redistribuir prosa en bloque (en línea con `pipeline/release.py`). Ningún texto de los 3 PDFs con derechos reservados (`F2012L00748`, `F2014L00095`, `F2020L01339`) ha sido incluido en `events.parquet`, `events_audit.csv`, `candidate_passages.json` ni en este informe.

---

## 1. Resumen ejecutivo (cifras reales verificadas)

| Métrica | Valor |
| --- | ---: |
| Corpus descargado (`data/raw/auslights/`) | **249 249 443 B** (237,703 MiB / 249,249 MB dec.; límite `< 450 MB`, tope duro 420 MiB) |
| Cachés reutilizadas en solo lectura | **17** JSON de VIC VHD (`data/raw/chronicles/vic_heritage_au/places/`) + **399** balizas AMSA AtoN (`data/raw/national/au_amsa/aton/page_0000.json`) |
| Documentos indexados totales | **69** (**66** permisivos `CC-BY-4.0`, **3** excluidos con copyright restrictivo) |
| Pasajes candidatos extraídos (solo docs permisivos) | **734** (`data/processed/auslights/candidate_passages.json`) |
| Filas auditadas en `events.parquet` | **96** (36 columnas; **47 390 B**; SHA-256 `6906afabb066114ff1f3f60684b22be8132da5727eb82008f5d2af4d10938399`) |
| Filas `accepted=True` totales | **17** (sobre **15** estaciones únicas) |
| `first_lit` aceptados | **16** filas (**15** estaciones únicas: NSW 4, QLD 4, TAS 4, VIC 3; Gabo Island corroborado por 2 fuentes independientes en 1853) |
| `fresnel_conversion` aceptados | **1** fila (**1** estación única: Cape Moreton 1930, con co-intervenciones señaladas) |
| Filas aisladas/rechazadas (`accepted=False`) | **79** (52 `first_lit` + 27 `fresnel_conversion`) |
| — de las cuales con `episode_verified=True` bloqueadas solo por identidad en `release` | **5** (Goose Island 1846, Sugarloaf Point 1875, Cape St Albans 1908, Cape du Couedic 1909, Middle Island 1859) |
| Cobertura previa en `reference_040/global/stations.parquet` (`country == 'AU'`) | 354 estaciones (119 con `p571`, **0** `year_first_lit`, **0** `year_fresnel_upgrade`, 21 filas `code_conflict=True`; además 37 filas `country` nulo en bbox `-55..-8, 96..170`) |
| Comparación `P571` en las 15 estaciones `first_lit` aceptadas | **12** `match`, **3** `p571_missing` (Montague Island, Smoky Cape, Swan Island), **0** `mismatch` |
| Pruebas automáticas (`pipeline/auslights/test_auslights.py`) | **14 / 14 OK** (0,604 s) |

---

## 2. Fuentes, verificación de licencias y exclusiones

### 2.1 Fuentes oficiales permisivas ingeridas (`open_redistribution_ok=True`)

Las evidencias de licencia se guardaron en `data/raw/auslights/licenses/` con sus metadatos `.meta.json` y SHA-256:

| Fuente (`source`) | Origen oficial | Docs indexados | Licencia verificada | Evidencia / SHA-256 (prefijo) | Atribución |
| --- | --- | ---: | --- | --- | --- |
| `amsa_hmp_frl` | Federal Register of Legislation (21 HMP legislativos; **18** permisivos) | 18 | `CC-BY-4.0` (aviso embebido en el PDF + FRL) | `frl_copyright.html` (`ca5392205a64e1e2`) + `detect_pdf_license()` en cada PDF | © Commonwealth of Australia / Australian Maritime Safety Authority (AMSA), CC BY 4.0 |
| `qld_qhr` | Queensland Heritage Register (`heritage-register-2025.xml`, 28 262 977 B) | 13 | `CC-BY-4.0` | `qld_qhr_package.json` (`7148b0ed4cc4f5a4`); XML SHA-256 `009b110ae0145df930c4cda1b5d3cc0c83f0150794673dc8691ebe235bfc10ca` | © State of Queensland (Department of Environment, Science and Innovation), CC BY 4.0 |
| `vic_vhd` | Victorian Heritage Database API (`/v1/places`, **solo** autoridades estatutarias `VHR`/`HI`) | 24 | `CC-BY-4.0` | `vic_vhd_package.json` (`7d594c41c5a12eaa`); 17 reutilizados de `chronicles` + 9 descargados nuevos (2 filtrados como no-faro: canteras/dispersión/cabaña aislada) | © State of Victoria (Heritage Council of Victoria), CC BY 4.0 |
| `nsw_npws` | NSW National Parks & Wildlife Service (`nationalparks.nsw.gov.au`, 11 páginas) | 11 | `CC-BY-4.0` | `nsw_npws_copyright.html` (`3fbbbcffac5e13e6`) | © State of New South Wales (NSW DCCEEW / NPWS), CC BY 4.0 |

*Nota sobre `amsa_hmp_frl`:* `www.amsa.gov.au` devolvió HTTP `403` (CloudFront `Request blocked`) y no fue eludido. En su lugar se obtuvieron los mismos planes estatutarios de gestión patrimonial (`LegislativeInstrument`) desde la API pública oficial del Federal Register of Legislation (`api.prod.legislation.gov.au` / `www.legislation.gov.au`, HTTP `200`).

*Nota sobre `qld_qhr`:* La entrada de Pine Islet (`601268`) citada en `601722` no figura en el XML 2025 descargado. Para verificación de coordenadas WGS-84 de `qld_qhr` (que carece de lat/lon en el XML) se reutilizó en solo lectura el caché `data/raw/national/au_amsa/aton/page_0000.json` (`CC-BY-4.0`).

*Nota sobre `vic_vhd`:* Se excluyeron deliberadamente registros municipales o de terceros presentes en la caché de `chronicles` (National Trust, Glenelg Shire —incluido Cape Nelson `112734`—, Queenscliffe Borough, Hobsons Bay City y Victorian War Heritage Inventory), conservando solo registros estatutarios `VHR` e `HI`.

### 2.2 Documentos descargados y excluidos por copyright restrictivo (`open_redistribution_ok=False`)

Tres de los 21 PDFs de HMP recuperados del Federal Register of Legislation contienen cláusulas embebidas restrictivas (*all rights reserved*, prohibida reproducción sin permiso escrito). Se marcan `open_redistribution_ok=False` en `documents_index.json` y `summary.json`, y **0** filas o pasajes suyos entran en `candidate_passages.json` o `events.parquet`:

| `doc_id` | Título | Licencia detectada | SHA-256 (PDF en `data/raw/auslights/`) |
| --- | --- | --- | --- |
| `gbrmpa_hmp_frl:F2012L00748` | Lady Elliot Island Lightstation Heritage Management Plan | © Commonwealth of Australia / GBRMPA (all rights reserved; non-permissive) | `c22d3ef574075656668a86fdf0c00994ab00acc0436519cd027bbc06f09f84df` |
| `gbrmpa_hmp_frl:F2014L00095` | Dent Island Lightstation Heritage Management Plan | © Commonwealth of Australia / GBRMPA (all rights reserved; non-permissive) | `73686a036b99de5acdcd1a6394ac57fe98f94245f64f0913c9ce2827d5194c41` |
| `shft_hmp_frl:F2020L01339` | Macquarie Lightstation Heritage Management Plan 2020 | © Sydney Harbour Federation Trust 2020 (all rights reserved; non-permissive) | `d4123da1ae75a8d1a955ae48e739770b1f8d921a801f75dd5f2cb625a7a4c6ef` |

### 2.3 Otros portales descartados (sin saltar bloqueos ni licencias no permisivas)

- **Licencia no permisiva:** Tasmanian Heritage Register (`onlineregister.heritage.tas.gov.au`, remite a `tas.gov.au/stds/codi.htm`, uso no comercial); WA inHerit (`inherit.dplh.wa.gov.au`, Crown copyright *all rights reserved*).
- **Bloqueos / inaccesibilidad respetados (sin bypass):** HTTP `403` en `www.amsa.gov.au`, `www.environment.gov.au` (AHD), `www.hms.heritage.nsw.gov.au`, `maps.sa.gov.au`, `location.sa.gov.au`, `data.sa.gov.au`, `catalogue.data.wa.gov.au`, `www.ntlis.nt.gov.au` (challenge Cloudflare), `nt.gov.au`, `vhd.heritagecouncil.vic.gov.au/robots.txt`, `collections.museumsvictoria.com.au`, `www.nma.gov.au`; HTTP `202` vacío en `datasets.seed.nsw.gov.au`; HTTP `502`/`503`/`404` en `data.gov.au`, `www.dcceew.gov.au`, `www2.gbrmpa.gov.au`, `mapprod3.environment.nsw.gov.au/.../MapServer/{5,13}` (la capa 6 solo contenía metadatos espaciales sin narrativa histórica) y `web.archive.org/cdx`.

---

## 3. Reglas semánticas y de identidad aplicadas

1. **Bloqueo de hash y cita literal exacta (`build.py`):** Cada fila en `pipeline/auslights/audit_data.py` bloquea el SHA-256 de 64 hex del archivo bruto (`EXPECTED_RAW_SHA256`) y exige que `evidence` exista literalmente (salvo normalización de espacios) en la página indicada (`page_num`) del documento fuente.
2. **Regla estricta de registro propio (*subject-record rule*):** Solo se acepta `accepted=True` cuando la fecha explícita figura en el cuerpo narrativo o tabla cronológica del **propio registro dedicado** al faro. Se rechazan pies de foto aislados y menciones comparativas de otros faros.
   - *Motivación empírica:* En el HMP de Tasman Island (`F2023L01287`), el cuerpo (p. 60) dice que Currie Harbour fue *"Built in 1879"*, mientras el pie de foto de la Figura 19 (p. 61) imprime *"first lit 1879"* (en realidad Currie Harbour se encendió en 1880). Asimismo, `vic_vhd:4943` (Split Point) lista `(1890)` y `(1891)` en el mismo resumen contextual.
3. **Exclusiones semánticas estrictas (`accepted=False`):** `built` / `constructed` / `completed`, `erected`, `established`, `commissioned`, `officially opened` sin mención explícita de encendido (p. ej., Smoky Cape se encendió el 15 de abril de 1891 y se inauguró el 29 de abril; Goose Island se completó en marzo de 1843 y se encendió el 1 de febrero de 1846), `operational` / `operated from`, *Notices to Mariners* en futuro sin confirmación retrospectiva, luces temporales o privadas previas, reencendidos de torres de reemplazo, fechas de pedido/fabricación de lentes, instalación original de lentes Fresnel, sustituciones Fresnel→Fresnel, Fresnel instalado en una torre nueva de reemplazo (no *retrofit*), ópticas de tipo no especificado y `P571` de Wikidata.
4. **Identidad inequívoca en `reference_040/global/stations.parquet` (`match.py`):** Cada `accepted=True` exige `(station_id, entity_id)` representante real en `stations.parquet` y `membership.parquet` (`representative=True`), `count_default=True`, `code_conflict=False`, `country=='AU'`, distancia de verificación `<= 2 km`, y **cero** duplicados en AU / bbox-`NaN` / `country`-`NaN` por dígitos Admiralty `K`/`Q`, `nga_id` o raíz normalizada de nombre. Los pares divididos se aíslan con `station_id=None`, `entity_id=None` y `candidate_station_ids` poblado.

---

## 4. Eventos aceptados (`accepted=True`)

### 4.1 Primeros encendidos (`first_lit`: 16 filas, 15 estaciones únicas)

| Estación (`station_id` = `entity_id`) | Nombre en release | Estado | Año | Fecha | Fuente (`source_id`, pág.) | Dist. (km) | `p571` (comp.) | Notas clave |
| --- | --- | :---: | :---: | --- | --- | ---: | :---: | --- |
| `nga:111-6652` | Swan Island. | TAS | 1845 | `1845-11-01` | `amsa_hmp_frl` (`F2023L00078`, p. 26) | 0.040 | — (`p571_missing`) | Óptica original Wilkins catadióptrica (no catóptrica). |
| `wd:Q23073587` | Gabo Island Lighthouse | VIC | 1853 | `1853-11-28` | `amsa_hmp_frl` (`F2023L01286`, p. 25) | 0.087 | 1853 (`match`) | *Flinders Light* (torre de madera, 24 lámparas catóptricas, activa ~9 años). |
| `wd:Q23073587` | Gabo Island Lighthouse | VIC | 1853 | `1853-11` | `vic_vhd` (`2022` / VHR H1843, p. 1) | 1.182 | 1853 (`match`) | Corroboración independiente de `F2023L01286` (centroide de isla). |
| `wd:Q5034949` | Cape Moreton Light | QLD | 1857 | `1857-02` | `qld_qhr` (`600257`, p. 1) | 0.009 | 1857 (`match`) | 21 lámparas catóptricas originales; coords vía AMSA `AN342`. |
| `wd:Q1278441` | Wilsons Promontory Lighthouse | VIC | 1859 | `1859-07-15` | `vic_vhd` (`4942` / VHR H1842, p. 1) | 0.120 | 1859 (`match`) | Aparato catóptrico Wilkins 1856 (fabricación). |
| `wd:Q29964146` | Griffiths Island Lighthouse | VIC | 1859 | `1859-08-31` | `vic_vhd` (`2711` / VHR H1659, p. 1) | 0.610 | 1859 (`match`) | Luz portuaria de Port Fairy (Rabbit Island); nota 1 día dif. vs. Middle Island `149742` (`1859-09-01`). |
| `wd:Q5035161` | Cape Wickham Lighthouse | TAS | 1861 | `1861-11-01` | `amsa_hmp_frl` (`F2022L00967`, p. 23) | 0.009 | 1861 (`match`) | Nunca tuvo inauguración oficial; lente catadióptrica 1.er orden original. |
| `wd:Q5002095` | Bustard Head Light | QLD | 1868 | `1868-06-29` | `qld_qhr` (`601260`, p. 1) | 0.038 | 1868 (`match`) | Coords vía AMSA `AN346`. |
| `wd:Q12061985` | Montague Island Light | NSW | 1881 | `1881` | `amsa_hmp_frl` (`F2020L01547`, p. 27) | 0.160 | — (`p571_missing`) | Tabla cronológica; torre terminada oct 1881 (Brewis p. 29 imprime `Established 1880`, rechazado). |
| `wd:Q5299823` | Double Island Point Light | QLD | 1884 | `1884-09-11` | `qld_qhr` (`601722`, p. 1) | 0.208 | 1884 (`match`) | Lente original de 3.er orden; coords vía AMSA `AN363`. |
| `wd:Q28376310` | Table Cape Lighthouse | TAS | 1888 | `1888-08-01` | `amsa_hmp_frl` (`F2022L01613`, p. 25) | 0.011 | 1888 (`match`) | Lente catadióptrica 2.º orden Chance Bros original. |
| `wd:Q4942778` | Booby Island Light | QLD | 1890 | `1890-06-24` | `qld_qhr` (`601724`, p. 1) | 0.033 | 1890 (`match`) | Coords vía AMSA `AN344`. |
| `wd:Q7546135` | Smoky Cape Lighthouse | NSW | 1891 | `1891-04-15` | `amsa_hmp_frl` (`F2022L01334`, p. 24) | 0.008 | — (`p571_missing`) | Inauguración 29 abr 1891 (14 días después). |
| `wd:Q1034294` | Cape Byron Light | NSW | 1901 | `1901-12-01` | `amsa_hmp_frl` (`F2020L01271`, p. 24) | 0.012 | 1901 (`match`) | Lente original Henry-Lepaute 1.er orden; auxiliar 1889 es fecha de fabricación. |
| `wd:Q1798857` | Tasman Island Lighthouse | TAS | 1906 | `1906-04-02` | `amsa_hmp_frl` (`F2023L01287`, p. 27) | 0.337 | 1906 (`match`) | También en tabla p. 30; PDF usa glifo `˚` (U+02DA). |
| `wd:Q5034579` | Cape Baily Light | NSW | 1950 | `1950-12-21` | `amsa_hmp_frl` (`F2024L00357`, p. 26) | 0.166 | 1950 (`match`) | Lente fija original Chance Bros 375 mm. |

### 4.2 Conversiones Fresnel (`fresnel_conversion`: 1 fila, 1 estación única)

| Estación (`station_id` = `entity_id`) | Estado | Año | Fuente (`source_id`) | Dist. (km) | Óptica previa → nueva | Co-intervenciones / advertencia causal |
| --- | :---: | :---: | --- | ---: | --- | --- |
| `wd:Q5034949` (Cape Moreton Light) | QLD | 1930 | `qld_qhr` (`600257`, p. 1) | 0.009 | 21 lámparas catóptricas (1857; aún catóptricas en Brewis 1911–13) → lente catadióptrica AGA de 4 paneles | `new_chance_bros_lantern;illuminant_acetylene_from_kerosene;sun_valve;prior_tower_heightening_1928;possible_character_change`. *Retrofit* real en la misma torre de piedra de 1857 (`1857 < 1930`), pero **no** es un shock puramente óptico. |

*Nota histórica:* Casi todos los grandes faros costeros australianos de este corpus se inauguraron a partir de mediados/finales del s. XIX directamente con ópticas dióptricas/catadióptricas; de ahí que solo 1 conversión en torre preexistente quede verificada con texto explícito. En **Wilsons Promontory** (`vic_vhd:4942`, 1913) la óptica catóptrica original fue sustituida, pero el texto solo dice *"a new optical apparatus was being fitted"* sin nombrar Fresnel/dióptrica/catadióptrica, por lo que queda **aislado** (`accepted=False`). En **Gabo Island** (`F2023L01286`, 1862) la lente catadióptrica de 1.er orden se instaló en una torre nueva de granito de 47 m que reemplazó la torre de madera de 1853, por lo que también queda **aislado**.

---

## 5. Episodios explícitos verificados aislados por identidad en `release` (5 filas)

Todas estas filas tienen `episode_verified=True`, `is_subject_record=True`, `accepted=False`, `station_id=None`, `entity_id=None`:

| Estación | Estado | Fecha explícita | Fuente (`source_id`, pág.) | `candidate_station_ids` | Motivo (`reason`) y diagnóstico en `stations.parquet` |
| --- | :---: | --- | --- | --- | --- |
| Goose Island | TAS | `1846-02-01` | `amsa_hmp_frl` (`F2023L00060`, p. 24) | `nga:111-6644\|wd:Q15221869` | `release_code_conflict_pending_review` (`K3600`: `nga` `cd=True`, 0.027 km vs. `wd` `cd=False`, 1.308 km). Torre terminada mar 1843. |
| Sugarloaf Point | NSW | `1875-12-01` | `amsa_hmp_frl` (`F2024L00163`, p. 24) | `nga:111-6048\|wd:Q7635018` | `release_code_conflict_pending_review` (`K2776`: `nga` `cd=True`, 0.013 km vs. `wd` `cd=False`, sin coords, `p571=1875`). |
| Cape St Albans | SA | `1908-11-20` | `amsa_hmp_frl` (`F2024L00073`, p. 22) | `nga:111-8208\|wd:Q28211308` | `unmerged_wd_nga_duplicate_in_release` (**no marcado** como conflicto: ambos `cd=True, cc=False`; `nga` `Q2110` 0.008 km vs. `wd` sin código/coords, `p571=1908`). |
| Cape du Couedic | SA | `1909-06-27` | `amsa_hmp_frl` (`F2024L00072`, p. 24) | `nga:111-8148\|wd:Q15207441` | `unmerged_wd_nga_duplicate_in_release;construction_temporary_masthead_light_noted` (**no marcado**: `nga` `Q2010` 0.117 km vs. `wd` `K2010`, `nga_id=111-8148`, sin coords, `p571=1909`). Nota: luz de tope temporal del *Governor Musgrave* durante la obra (p. 23). |
| Middle Island (Warrnambool) | VIC | `1859-09-01` | `vic_vhd` (`149742` / HI, p. 1) | `wd:Q56061936` | `no_matching_station_relocated_to_lady_bay_1871` (sin fila en Middle Island; el complejo se trasladó en 1871 a Lady Bay / Flagstaff Hill, `wd:Q56061936`, a 1.995 km). |

### Hallazgo aguas arriba para `release` (duplicados WD+NGA no detectados)

Además de los pares ya marcados `code_conflict=True` (Goose Island, Sugarloaf Point, Cape Sorell `K3660`, Cape Otway `K2172`, Point Hicks `K2556`), la auditoría detectó **3 duplicados WD+NGA sin fusionar y con `count_default=True, code_conflict=False`** en `stations.parquet` (dos por prefijo Admiralty `K` vs. `Q` con el mismo `nga_id`):

1. **Cape Leeuwin:** `nga:111-8872` (`Q1794`, 0.046 km) vs. `wd:Q1034452` (`K1794`, `nga_id=111-8872`, 0.022 km) — *no modificado; además el HMP `F2022L01056` solo da apertura `1896-12-10`.*
2. **Cape du Couedic:** `nga:111-8148` (`Q2010`, 0.117 km) vs. `wd:Q15207441` (`K2010`, `nga_id=111-8148`, sin coords).
3. **Cape St Albans:** `nga:111-8208` (`Q2110`, `--Cape St. Alban.`, 0.008 km) vs. `wd:Q28211308` (sin código ni coords).

*(También se observaron dos filas co-ubicadas de Green Cape —`wd:Q108923459` 1992 y `wd:Q5602395`— y de Cleveland Point —`wd:Q5132205` 1864 y `wd:Q107296915` 1976— y de Macquarie —`wd:Q1065004` y `wd:Q33729068`—, además de que `wd:Q4874082` Bay Rock sitúa sus coordenadas en el museo de Townsville a ~17,4 km del islote original.)*

---

## 6. Desglose de las 79 filas aisladas/rechazadas

| Fuente | `first_lit` acc / rej | `fresnel_conversion` acc / rej | Total |
| --- | :---: | :---: | ---: |
| `amsa_hmp_frl` | 9 / 20 | 0 / 18 | 47 |
| `qld_qhr` | 4 / 12 | 1 / 5 | 22 |
| `vic_vhd` | 3 / 15 | 0 / 4 | 22 |
| `nsw_npws` | 0 / 5 | 0 / 0 | 5 |
| **Total** | **16 / 52** | **1 / 27** | **96** |

*(Comprobación exacta con `summary.json`: `amsa_hmp_frl` 9 acc / 38 rej; `qld_qhr` 5 acc / 17 rej; `vic_vhd` 3 acc / 19 rej; `nsw_npws` 0 acc / 5 rej.)*

Casos clave de rechazo semántico (ver `data/processed/auslights/events_audit.csv` para el detalle completo de las 96 filas):
- **Instalación original / fabricación / pedido (no conversión):** 13 filas (`original_fresnel_installation_not_conversion`: 8; fabricación/pedido: 5, p. ej. Cape Byron 1889/1901, Montague 1879, Cape Leeuwin 1895, Sugarloaf Point 1874, Split Point 1886).
- **Sustitución Fresnel → Fresnel:** 8 filas (Cape Wickham 1946, Goose Island 1931, Mersey Bluff 1952, Eddystone Point 1961, Gabo Island 1935, Cape du Couedic 1957, Cape St Albans 1915, Sandy Cape 1936 *probably installed*).
- **Fresnel en torre nueva de reemplazo (no *retrofit*):** 1 fila (Gabo Island 1862).
- **Óptica/linterna no especificada o incierta:** 5 filas (Wilsons Promontory 1913, Cleveland Point 1874, Cape Cleveland 1956, Cape Moreton 1967, Cape Otway 1891).
- **Menciones cruzadas / comparativas / pies de foto:** 10 filas (`cross_reference_or_comparative_mention_not_subject_record*`, incluido Currie Harbour 1879 en `F2023L01287` p. 61).
- **Apertura en cuerpo y `lit` solo en pie de foto:** 2 filas (Mersey Bluff 1889 `F2022L01461`; Cape Sorell 1899 `F2023L01231`, también `code_conflict`).
- **Luces temporales / privadas previas o torres de reemplazo:** Goods Island 1882/1887 (luz temporal en cabaña del señalero 1882–1887 + `wd:Q5583593` sin coords), Cleveland Point 1864 (luces privadas previas), Grassy Hill 1882/1886, Little Sea Hill 1886/1895, Gabo Island 1862, Point Lonsdale 1902 (2.ª torre; primera en 1863), New Caloundra 1968.
- **Solo `built` / `completed` / `constructed` / `erected` / `designed` / `opened` / `operational` / `established` / aviso futuro:** Eddystone Point 1889, Cape Leeuwin 1896, Goose Island 1843, Montague Island 1880 (Brewis), Sandy Cape QLD 1870, Cape Capricorn 1875, Cape Cleveland 1879, Woody Island 1867, Old Caloundra 1896, Point Hicks 1890 (aviso futuro + `code_conflict`), Shortlands Bluff 1843, South Channel Pile 1874, West Channel Pile 1881, McCrae 1883, Point Gellibrand 1839, Cape Schanck 1859, Split Point 1891, Cape Otway 1848, Cape Nelson 1884, Lady Bay 1859 y las 5 muestras representativas de `nsw_npws` (las 11 páginas de NPWS carecen de fechas explícitas de encendido).

---

## 7. Artefactos entregados y reproducción

- `pipeline/auslights/`: `common.py`, `fetch.py`, `extract.py`, `match.py`, `audit_data.py`, `build.py`, `run_all.py`, `test_auslights.py`.
- `data/processed/auslights/`: `events.parquet`, `events_audit.csv`, `summary.json`, `documents_index.json`, `candidate_passages.json`, `extracted/`.
- `data/raw/auslights/`: caché bruta verificada con `.meta.json`, `licenses/` y `fetch_summary.json` (237,703 MiB).

```bash
# Reproducción offline (usa cachés existentes; añadir --fetch para revalidar/descargar)
PYTHONPATH=$PWD/_local/deps:$PWD /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.auslights.run_all

# Pruebas de integridad, licencias, identidad y controles negativos
PYTHONPATH=$PWD/_local/deps:$PWD /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m unittest discover -s pipeline/auslights -v
```
