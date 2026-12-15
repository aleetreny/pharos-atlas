# Crónicas Históricas de Faros: Primer Encendido, Torres Posteriores, Conversión Fresnel y Concordancia con `PharosGlobal`

## Revisión que sustituye los resultados iniciales

La extracción amplia confundía la fundación de una estación, la construcción de una torre y la primera exhibición de una luz. También incluía menciones de otros lugares. Las cifras de 695 fechas y 52 conversiones del análisis inicial quedan retiradas. Los extractos automáticos se conservan como pistas en `service_proxy_year` y `optic_proxy_year`.

[La revisión](validation/dated_lights.csv) fija la identidad de la crónica, su hash y la entidad. Es una lectura por agente de pasajes seleccionados por su precisión textual y de contexto adicional donde había dudas. No es una muestra aleatoria ni una validación humana independiente. [El filtro](../pipeline/chronicles/semantics.py) falla si cambia la evidencia. Se revisaron 112 registros de encendido para 108 entidades de 747 enlazadas. Las cuatro coincidencias entre crónicas pueden compartir fuente. Se conservaron 19 fechas de instalación óptica, siete originales y doce posteriores. Tres de estas últimas coinciden con torres nuevas y dos con cambios de característica. Las otras siete requieren comprobar tráfico, obras y las fuentes de la variación temporal antes de servir de tratamiento.

- En Portland Head, la torre se terminó en 1790 y el primer encendido registrado fue en 1791. En Ocracoke se usa el emplazamiento del NPS de 1823 y se guarda por separado la referencia a Shell Castle. Se excluyeron las referencias cruzadas a Bird Island en Billingsgate y a Inishmore en Inisheer, así como el buque faro de Kish Bank.
- Las fichas de construcción de Trinity House se contrastaron con [National Transport Trust](https://www.nationaltransporttrust.org.uk/heritage-sites/heritage-detail/eddystone-lighthouse) para Eddystone y [Historic England](https://historicengland.org.uk/listing/the-list/list-entry/1309148) para Hartland Point. En Flamborough se verificó en la narración la mención de diciembre de 1806.
- De 89 comparaciones con P571, 73 coinciden, 7 difieren un año, 6 son anteriores por más de uno y 3 posteriores por más de uno. Dos de estas últimas coinciden con torres posteriores con tolerancia de un año. No se extrapola esta discrepancia al mundo.
- La capa de crónicas abiertas se limita a 42 afirmaciones revisadas de fuentes federales, sin citas literales. El consenso y las evidencias no abiertas están separados. La categoría de conversión sin cointervenciones detectadas no implica exogeneidad.

Reproducir con `python -m pipeline.chronicles.run_all`, `python -m unittest discover -s pipeline/chronicles` y `python -m pipeline.nearby`. Las métricas vigentes están en `data/processed/chronicles/chronicles_metrics.json`.

---

## Registro anterior a la corrección · métricas archivadas

**Fecha de ejecución verificada:** 15 de diciembre de 2026  
**Alcance estricto:** `pipeline/chronicles/`, `data/raw/chronicles/`, `data/processed/chronicles/`, `research/chronicles.md`.  
**No duplicación verificada:** No se ha descargado, re-parseado ni duplicado `data/raw/history/us1994.pdf` (NPS *Inventory of Historic Light Stations*, 1994), `data/raw/history/chls.html` (Cape Hatteras), ninguna página de Cape Hatteras en `nps.gov`, ni ninguna fuente previamente ingerida en `pipeline/national/` / `data/processed/national/`. Sin causalidad, sin Modal, sin publicación y sin commits.

---

## 1. Resumen Ejecutivo de Resultados Medidos

| Métrica | Valor medido |
|---|---:|
| **Fuentes oficiales/abiertas integradas** | **8** |
| **Ficheros raw cacheados con SHA-256 (`raw_manifest.json`)** | **393** |
| **Tamaño total del corpus raw (`data/raw/chronicles/`, metadatos incluidos)** | **48,809 MB** (51.180.367 B; < 5 % del tope de 1 GB) |
| **Crónicas de faros extraídas (`stations_chronicles.parquet`)** | **1.217** |
| **Eventos fechados separados (`chronicle_events.parquet`)** | **5.246** |
| **Entidades únicas de `PharosGlobal.parquet` enlazadas conservadoramente (`entity_chronology_consensus.parquet`)** | **747** |
| **Entidades enlazadas con `year_first_lit` fechado** | **695** (antes en `PharosGlobal.parquet`: **0**) |
| **Entidades enlazadas con torre(s) posterior(es) reconstruida(s) (`has_subsequent_tower`)** | **268** |
| **Entidades enlazadas con instalación Fresnel fechada (`year_fresnel_first_installed`)** | **102** (en todo el corpus: **163**) |
| **Entidades enlazadas con primera reconversión Fresnel post-encendido (`year_fresnel_upgrade`)** | **68** (en todo el corpus: **108**) |
| **Entidades candidatas a reconversión Fresnel pura (`pure_fresnel_conversion_candidate`)** | **52** (en todo el corpus: **79**) |
| **Entidades enlazadas con respaldo `open_redistribution_ok = True`** | **473** |
| **Suite de pruebas (`pipeline/chronicles/test_chronicles.py`)** | **11 / 11 OK** (`0,173 s`) |

---

## 2. Inventario de Fuentes, Acceso, Licencias y Cobertura por Fuente

El acceso respetó `robots.txt`, cabeceras honestas y pausas por servidor sin evadir bloqueos `HTTP 403`: las URL oficiales `history.uscg.mil` y `media.defense.gov` (USCG) y `nlb.org.uk` (Escocia) devolvieron `HTTP 403` directamente y se obtuvieron a través del archivo público oficial de Internet Archive (Wayback Machine). En sitios con restricción sobre redistribución de prosa (`trinity_house`, `nlb_wayback`, `maritime_nz`) o notas de terceros atribuidas en página (`uscg_historian_wayback`), solo se almacenan hechos/fechas estructuradas y fragmentos mínimos literales de evidencia (`<= 240` caracteres) con trazabilidad explícita en `license` y `open_redistribution_ok = False`.

| `source` | Acceso y cobertura | Crónicas | Enlazadas (`entity_id`) | Ambiguas (`NULL`) | Sin enlace | `first_lit` | Torre post. | Fresnel fechado | Conv. Fresnel (`upgrade`) | Conv. pura | Licencia / redistribución |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `uscg_historian_wayback` | USCG Historian's Office (`uscg.mil/history/weblighthouses/LH{ST}.asp`, 32 estados EE. UU. + PR, captura Wayback may/sep 2017) | 850 | 537 (512 high / 25 med) | 97 | 216 | 811 | 407 | 120 | 87 | 60 | Dominio Público federal EE. UU. (17 U.S.C. § 105); `open_redistribution_ok=False` en páginas con nota atribuida a terceros/voluntarios |
| `nlb_wayback` | Northern Lighthouse Board (`nlb.org.uk/lighthouses/*`, Escocia e Isla de Man, 89/89 captura Wayback oct 2026) | 89 | 57 (57 high) | 29 | 3 | 87 | 3 | 4 | 3 | 3 | `© NLB` (vía Wayback; referencia no comercial; solo fechas + cita mínima; `open_redistribution_ok=False`) |
| `trinity_house` | Corporation of Trinity House (`trinityhouse.co.uk`, `robots.txt: Disallow:`, 72/75 páginas; 3 son HTTP 404 en su sitemap) | 72 | 61 (59 high / 2 med) | 0 | 11 | 64 | 5 | 4 | 2 | 2 | Web Trinity House (`/legal-notices`: uso no comercial, sin redistribución de prosa; solo fechas + cita mínima; `open_redistribution_ok=False`) |
| `irish_lights` | Commissioners of Irish Lights (`irishlights.ie/tourism/our-lighthouses/*.aspx`, 64/64 páginas con WGS-84) | 64 | 56 (56 high) | 8 | 0 | 38 | 3 | 13 | 8 | 8 | Información pública CIL (`/terms.aspx` sin cláusula restrictiva; cita mínima; `open_redistribution_ok=True`) |
| `uscg_cg232_gutenberg` | U.S. Coast Guard *Historically Famous Lighthouses* (CG-232, Project Gutenberg `#48617`, excluyendo Cape Hatteras) | 55 | 41 (39 high / 2 med) | 8 | 6 | 24 | 13 | 9 | 1 | 1 | Dominio Público federal EE. UU. (`open_redistribution_ok=True`) |
| `nps_gov` | U.S. National Park Service (`nps.gov` vía `sitemap.xml`, 55 páginas descargadas → 47 fichas individuales válidas; excluye `chls.htm`, Cape Hatteras y páginas multipunto) | 47 | 40 (40 high) | 3 | 4 | 17 | 11 | 11 | 7 | 5 | Dominio Público federal EE. UU. (17 U.S.C. § 105; `open_redistribution_ok=True`) |
| `maritime_nz` | Maritime New Zealand (`maritimenz.govt.nz`, 23/23 faros con WGS-84 y `Date light first lit`) | 23 | 17 (17 high) | 3 | 3 | 23 | 0 | 1 | 0 | 0 | Crown copyright Maritime NZ (`/copyright/`: uso personal/investigación; solo fechas + cita mínima; `open_redistribution_ok=False`) |
| `vic_heritage_au` | Victorian Heritage Database API (`api.heritagecouncil.vic.gov.au/v1/places`, Victoria, Australia, 41 descargados → 17 estaciones con eventos fechados) | 17 | 10 (10 high) | 2 | 5 | 12 | 4 | 1 | 0 | 0 | API pública Heritage Council of Victoria con atribución (`open_redistribution_ok=True`) |
| **Total** | **8 fuentes oficiales/abiertas** | **1.217** | **819 enlaces → 747 entidades** | **150** | **248** | **1.076** | **446** | **163** | **108** | **79** | — |

### Distribución por país ISO-3166-1 alpha-2 en `entity_chronology_consensus.parquet`

| País | Entidades enlazadas | Con `year_first_lit` | Con torre posterior | Con Fresnel fechado | Con `year_fresnel_upgrade` | Candidatos Fresnel puros |
|---|---:|---:|---:|---:|---:|---:|
| `US` | 549 | 521 | 256 | 84 | 57 | 41 |
| `GB` | 115 | 110 | 6 | 6 | 4 | 4 |
| `IE` | 50 | 31 | 3 | 11 | 7 | 7 |
| `NZ` | 17 | 17 | 0 | 1 | 0 | 0 |
| `AU` | 8 | 8 | 3 | 0 | 0 | 0 |
| `GG` (Guernsey / Channel Islands) | 4 | 4 | 0 | 0 | 0 | 0 |
| `IM` (Isla de Man) | 4 | 4 | 0 | 0 | 0 | 0 |
| **Total** | **747** | **695** | **268** | **102** | **68** | **52** |

---

## 3. Separación de Eventos, Conversión Fresnel y Banderas de Co-Intervención

### 3.1. Desglose de los 5.246 eventos separados (`chronicle_events.parquet`)
`first_lit`: **1.170** · `automated`: **979** · `station_established`: **897** · `deactivated`: **670** · `tower_rebuilt_or_replaced`: **545** · `fog_signal_added_or_upgraded`: **200** · `tower_built_original`: **197** · `fuel_or_illuminant_change`: **185** · `destroyed_or_discontinued`: **118** · `fresnel_conversion`: **108** · `fresnel_original`: **55** · `tower_relocated`: **35** · `tower_heightened`: **29** · `characteristic_change`: **23** · `daymark_only`: **20** · `fresnel_upgrade_subsequent`: **15**.

### 3.2. Clasificación óptica Fresnel (`fresnel_install_type` sobre 1.217 crónicas)
- `fresnel_undated`: **583** (mención explícita de óptica Fresnel/dióptrica sin año calendario verificable → `year_fresnel_* = NULL`, cero imputación).
- `none_stated`: **470**.
- `conversion_existing_station`: **81** (conversión post-encendido sin torre nueva simultánea).
- `original_with_first_light`: **40** (faro construido e iluminado originalmente con lente Fresnel → `year_fresnel_upgrade = NULL`).
- `conversion_with_new_tower`: **27** (primera lente Fresnel instalada junto a una torre nueva/reconstruida en ventana `±1` año).
- `fresnel_dated_first_lit_unknown`: **15** (año Fresnel verificado pero `year_first_lit` ausente en esa crónica).
- `subsequent_fresnel_change_first_undated`: **1** (reemplazo Fresnel-a-Fresnel sin fecha de la primera lente).

### 3.3. Banderas de co-intervención en ventana `±1` año de `year_fresnel_upgrade`

| Subconjunto | Total `year_fresnel_upgrade` | `pure_fresnel_conversion_candidate` | `co_new_tower_at_fresnel` | `co_height_change_at_fresnel` | `co_relocation_at_fresnel` | `co_fog_signal_at_fresnel` | `co_fuel_change_at_fresnel` | `co_characteristic_change_at_fresnel` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Todas las crónicas (`1.217`) | 108 | 79 | 26 | 3 | 0 | 5 | 3 | 0 |
| Consenso enlazado (`747` entidades) | 68 | 52 | 16 | 0 | 0 | 3 | 2 | 0 |

Distribución por década de las **68 reconversiones Fresnel enlazadas** en `entity_chronology_consensus.parquet`: **1850s: 37**, 1860s: 7, 1870s: 4, 1880s: 3, 1890s: 6, 1900s: 4, 1910s: 4, 1920s: 2, 1930s: 1.

---

## 4. Concordancia Conservadora con `PharosGlobal.parquet` y Auditoría de Sesgo `P571`

### 4.1. Reglas y resultados de concordancia (`match_status` sobre 1.217 crónicas)
- **Bloqueo geográfico estricto:** Coordenadas WGS-84 cuando la fuente las publica (`irish_lights`, `nlb_wayback`, `maritime_nz`, `vic_heritage_au`, y cabeceras USCG con lat/lon) con radio máximo `1.500 m` (`3.000 m` para `maritime_nz`, cuyas coordenadas están redondeadas al minuto de arco). En crónicas solo nominales, bloqueo estricto por país y *bounding box* estatal/regional (`US_STATE_BBOX`, Gran Bretaña/Irlanda/Victoria) + guardas direccionales (`East/West`, `Front/Rear`, `Old/New`, `Lightvessel/Lighthouse`).
- **Cuarentena conservadora (cero enlaces forzados):**
  - `matched_high`: **790** (`region_exact_name`: 661, `coord_plus_name`: 172 en total incl. resueltos, `coord_exact_close`: 9).
  - `matched_medium`: **29** (`region_fuzzy_unique`, auditados manualmente 29/29 = 100 % verdaderos positivos en variantes ortográficas menores como *Lazeretto → Lazaretto*, *Smith Shoal → Smih Shoal*, *Guard Islands → Guard Island*).
  - **Cuarentenados con `entity_id = NULL` (150):** `ambiguous_multi_qid_same_site`: **58** (múltiples QIDs de Wikidata en el mismo sitio, p. ej. torres sucesivas divididas), `ambiguous_multi_site`: **51** (homónimos en el mismo estado), `ambiguous_same_source_collision`: **26** (inyectividad estricta 1-a-1 por fuente/estado, p. ej. *Sand Point Baraga* vs *Sand Point Escanaba* en MI), `ambiguous_review`: **13**, `ambiguous_multi_non_wd`: **2**.
  - `unmatched`: **248** (principalmente faros históricos desaparecidos o balizas menores del s. XIX ausentes de `PharosGlobal.parquet`).

### 4.2. Auditoría empírica de `Wikidata P571` frente a `year_first_lit` (540 entidades comparables)
- `p571 == year_first_lit` exacto: **403 / 540** (74,63 %).
- **`p571 > year_first_lit + 1` (sesgo de torre reconstruida):** **68 / 540 (12,59 %)**; desplazamiento mediano positivo **+27,0 años** (máximo **+232 años**).
- **`p571_equals_subsequent_tower` (`P571` coincide en `±1` año con una torre posterior documentada):** **43 / 68** casos positivos (p. ej. *Beachy Head* `1670` vs `P571=1902` [+232], *North Foreland* `1499` vs `1691` [+192], *Eddystone* `1698` vs `1882` [+184], *Smith Point* `1802` vs `1897` [+95], *Butler Flats* `1804` vs `1898` [+94], *Point Au Fer Reef* `1827` vs `1916` [+89], *West Chop* `1818` vs `1891` [+73]).
- `p571 < year_first_lit - 1`: **25 / 540 (4,63 %)** — en su mayoría reflejando fecha de inicio de obra o marca diurna en Wikidata frente al primer encendido (p. ej. *Bakers Island* `1791` marca diurna vs `1798` encendido; *Europa Point* `1838` primera piedra vs `1841` encendido; *The Graves* `1903` obra vs `1905` encendido; *Cape Flattery* `1854` obra vs `1857` encendido).

### 4.3. Conflictos multifuente y limitaciones documentadas
- Entidades con `>= 2` fuentes: **55**. Acuerdo en `year_first_lit`: `exact_agree` **17**, `within_1yr` **2**, `conflict_flagged` **9** (p. ej. diferencia entre fecha de establecimiento administrativo en USCG y primera iluminación narrativa en CG-232/NPS; todas las fuentes quedan conservadas en `year_first_lit_sources`).
- Acuerdo en `year_fresnel_first_installed`: `exact_agree` **3**, `conflict_flagged` **2** (*Bodie Island* 1859 2.ª torre en USCG vs 1872 3.ª torre en NPS; *Michigan Island* 1869 en NPS vs 1928 torre esquelética en USCG).
- En `uscg_historian_wayback`, el campo `Station Established` sin mención explícita de día/mes en narrativa se etiqueta transparentemente como `first_lit_basis = "station_established_structured"`, permitiendo a usuarios posteriores filtrar exclusivamente a evidencia explícita de encendido (`explicit_first_lit_field`, `structured_and_narrative_confirmed`, `explicit_first_lit_narrative`, `explicit_first_lit_narrative_over_daymark`).

---

## 5. Artefactos Generados, Hashes SHA-256 y Comandos Reproducibles

### Artefactos en `data/processed/chronicles/`

| Fichero | Tamaño | SHA-256 |
|---|---:|---|
| `stations_chronicles.parquet` | 188.183 B | `3344bbf794282564a363f5a0d18e10c0ef594071b42fe7dabb91ecb09997b6b6` |
| `chronicle_events.parquet` | 222.380 B | `cccdf19cb0f1c0d67ffec94d428de2bb2fc558fc0b12308863d280dce75d7900` |
| `entity_chronology_consensus.parquet` | 92.174 B | `8f8cad5f920ffcd17d750aa0105de416f0b18e55e45558c3b5e9ea65fe0e5387` |
| `raw_manifest.json` | 219.421 B | `9dc22b4342a1962024d9b3f3b5b6c143508ce8b0ae0f7cfb8617228bcecda792` |
| `chronicles_metrics.json` | 6.645 B | `da6046b2c8fd3c1cbec733d6dabe33b933d4dfe4edb899d59c167e9fc6be89c4` |

### Código y pruebas en `pipeline/chronicles/`
- `pipeline/chronicles/__init__.py`
- `pipeline/chronicles/common.py`
- `pipeline/chronicles/fetch.py`
- `pipeline/chronicles/extract.py`
- `pipeline/chronicles/concordance.py`
- `pipeline/chronicles/run_all.py`
- `pipeline/chronicles/test_chronicles.py`

### Comandos reproducibles

```bash
# 1. Descarga reanudable y verificada por SHA-256 (< 1 GB)
PYTHONPATH="$PWD/_local/deps:$PWD" /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.chronicles.fetch --sources all

# 2. Extracción de eventos, conversión Fresnel, co-intervenciones y concordancia con PharosGlobal
PYTHONPATH="$PWD/_local/deps:$PWD" /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.chronicles.run_all

# 3. Suite completa de pruebas unitarias, de esquema, concordancia, licencias y casos dorados
PYTHONPATH="$PWD/_local/deps:$PWD" /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m unittest discover -s pipeline/chronicles -p "test_*.py" -v
```
