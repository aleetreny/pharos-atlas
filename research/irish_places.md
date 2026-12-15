# Geocodificación Conservadora de Lugares de Siniestros Irlandeses (`ie_nms_wiid`, 1800–1913)

**Fecha de ejecución verificada:** 15 de diciembre de 2026  
**Alcance estricto:** [`pipeline/irish_places/`](../pipeline/irish_places/), `data/raw/irish_places/`, `data/processed/irish_places/`, [`research/irish_places.md`](irish_places.md).  
**Restricciones respetadas:** Sin commits, sin subagentes, sin Modal (`$0,00`), sin `web/` ni redacción de manuscritos, sin alterar archivos fuente de solo lectura (`data/processed/maritime/casualties_19c_open_non_ukho.parquet`), **cero uso de OSM, Wikimedia, Wikipedia, Wikidata, UKHO, datos de peajes, 403 ni llamadas individuales a geocodificadores externos**, sin duplicar fuentes y **2,883 MB** de disco nuevo (**0,641 %** del tope de 450 MB).

> **Advertencia metodológica obligatoria (sin elegibilidad causal):** Este módulo produce una capa **estrictamente descriptiva y trazable** de geocodificación conservadora de topónimos documentales de pérdida (*Place of Loss*). **NO afirma ni establece elegibilidad causal** para estimar efectos de faros: el `96,45 %` de los aceptados (`4.566 / 4.734`) utiliza coordenadas ancladas al topónimo de referencia con radios de incertidumbre de `0,35–12,5 km` (incompatibles por sí solos con fronteras subkilométricas de sombra óptica 3D DEM), las expresiones `"off <cabo>"` arrastran un riesgo residual de siniestros mar adentro, y `ie_nms_wiid` carece de columnas sistemáticas de noche/niebla y de denominador de tráfico marítimo (véase *Ashenfelter's Spike* y Peltzman-Jevons en `AGENTS.md`).

---

## 1. Resumen Ejecutivo de Resultados Verificados

| Métrica | Valor verificado en disco |
|---|---:|
| **Universo objetivo (`ie_nms_wiid`, canónico abierto no-UKHO, `1800–1913`, sin coordenadas)** | **10.733** (`6.550` cadenas `location_desc` únicas) |
| **Registros aceptados (`irish_places_accepted.parquet`)** | **4.734** (**44,11 %**) |
| **Registros rechazados (`irish_places_rejected.parquet`)** | **5.999** (**55,89 %**) |
| **↳ Aceptados por nivel de incertidumbre (`≤ 2 km` / `2–5 km` / `5–12,5 km`)** | **573** (`12,1 %`) / **2.565** (`54,2 %`) / **1.596** (`33,7 %`) |
| **↳ Separación topónimo de referencia vs. posición del siniestro** | `3.310` centroide de rasgo · `1.256` referencia + incertidumbre radial · **168** proyección geodésica rumbo+distancia (`position_equals_reference = False`) |
| **↳ Mediana / p75 / p90 / máx. de `uncertainty_radius_m` (aceptados)** | **3.500 m** / **5.700 m** / **6.728 m** / **12.500 m** (tope estricto) |
| **Candidatos de gazetteer auditados (`irish_places_candidates.parquet`)** | **9.593** filas de evidencia trazable |
| **Gazetteer abierto local IE/NI (`irish_gazetteer_ie_ni.parquet`)** | **28.032** entradas (**11.009** elegibles costeras/marítimas; `1.121` filas `wikidata_q39715*` excluidas) |
| **Validación fuera de muestra `1800–1913` costera limpia (DMS eliminado, `n = 61`, `29` acept.)** | Mediana **1,065 km** · p90 **2,993 km** · **`96,6 %` ≤ 5 km** · `0` atípicos >15 km · **`89,7 %` dentro del radio modelado** |
| **Validación fuera de muestra todos los años costera limpia sin DMS (`n = 506`, `177` acept.)** | Mediana **1,671 km** · p90 **3,679 km** · **`93,8 %` ≤ 5 km** · **`97,7 %` ≤ 10 km** · **`88,7 %` dentro del radio modelado** |
| **Ablación de proyección rumbo+distancia (`n = 24` sin DMS / `n = 26` todos)** | Mediana de error cae de **6,789 km** (solo referencia) a **0,952 km** (proyectado; **7,1× más preciso**, `92,3 %` calibrado) |
| **Controles negativos mar adentro (`coarse degree grid`, `n = 264` / fuera de aguas IE, `n = 1.046`)** | **`99,24 %`** (`262/264`) y **`99,33 %`** (`1.039/1.046`) rechazados |
| **Auditoría manual estratificada sin inflar (`n = 120`: `80` acept. + `40` rech.)** | Aceptados: **73/80 (`91,25 %`)** estrictamente correctos, **6/80 (`7,50 %`)** aceptables con matiz, **1/80 (`1,25 %`)** error real (`W07377 Foreland Point`); Rechazados: **33/40 (`82,5 %`)** correctos, **7/40 (`17,5 %`)** sobre-conservadores |
| **Uso total de disco nuevo (`data/raw/irish_places` + `data/processed/irish_places`)** | **2,883 MB** (`3.022.873 B` = **0,641 %** del tope de 450 MB) |

---

## 2. Arquitectura del Gazetteer Abierto Local y Control de Licencias

Para evitar duplicación de descargas y cumplir estrictamente la política de licencias y exclusiones (documentada mecánicamente en [`data/raw/irish_places/source_manifest.json`](../data/raw/irish_places/source_manifest.json)), el gazetteer costero-marítimo [`irish_gazetteer_ie_ni.parquet`](../data/processed/irish_places/irish_gazetteer_ie_ni.parquet) reutiliza exclusivamente insumos locales ya verificados:

1. **Base primaria (`CC-BY-4.0`, GeoNames):** [`data/processed/archives/geocoded/maritime_gazetteer.parquet`](../data/processed/archives/geocoded/maritime_gazetteer.parquet) filtrado estrictamente a `source IN ('geonames', 'geonames_alt')` y `country_code IN ('IE', 'GB')`. Se **excluyeron explícitamente las `1.121` filas `wikidata_q39715*`** para mantener cero dependencia de Wikimedia/Wikidata.
2. **Enriquecimiento de metadatos sin duplicar fuentes (`CC-BY-4.0`, GeoNames):** lectura de solo lectura de los mismos volcados locales `geonames_IE.zip` y `geonames_GB.zip` referenciados en `gazetteer_manifest.json` para incorporar:
   - códigos oficiales de condado `admin2_code` (incluidos códigos heredados de GeoNames `07` Dublín, `16` Limerick, `27` Waterford y distritos `GB.NIR`), más condados adyacentes a `≤ 10 km` para rías y bancos fronterizos (*Waterford Harbour*, *Carlingford Lough*, *Lough Foyle*, *Youghal Bay*, *Arklow Bank*),
   - nombres alternativos históricos en escritura latina (*Kingstown* → *Dún Laoghaire*, *Queenstown* → *Cobh*, *South Bay* → *Rosslare Bay*, *Bear Haven*, *Ballyteige*, *Tacumshin*),
   - códigos marítimos costeros omitidos en el índice previo (`FLTT` como *South Bull*, `DCKY`, rocas/cabos costeros `HLL` a `≤ 2 km` del mar como *The Bull Rock*), **excluyendo al 100 % centroides administrativos (`feature_class == 'A'`) y sedes no marítimas** (hoteles, museos, fincas, estaciones ferroviarias).
3. **Capa secundaria oficial de ayudas a la navegación (`US Public Domain`):** [`data/processed/lights.parquet`](../data/processed/lights.parquet) filtrado a `source == 'nga'` y regiones de Irlanda (`IRELAND*` / `NORTHERN IRELAND*`, *NGA List of Lights Pub. 114*, `577` entradas limpias). Aporta coordenadas precisas para faros/barras ausentes o incompletos en GeoNames (*Baily Lighthouse*, *Poolbeg Lighthouse*, *Drogheda Bar*, *Dundalk Bar*, *Haulbowline*, *Roche's Point*), con guarda explícita para no degradar luces de muelle urbano a faros principales ni confundir buques-faro (*light vessels*) con luces en tierra.
4. **Filtro físico costero con línea de costa oceánica real (`LGPLv3 / Open`):** [`data/raw/coast/gshhg-shp-2.3.7.zip`](../data/raw/coast/gshhg-shp-2.3.7.zip) (`GSHHS_f_L1`, `694` polígonos de la Isla de Irlanda proyectados a *Irish Transverse Mercator* `EPSG:2157`). Separa sistemáticamente homónimos interiores de rasgos marítimos: de `28.032` entradas en la isla, **`17.023` interiores fueron marcadas no elegibles** (evitando p. ej. *Youghal Bay* en Lough Derg/Tipperary a `35,0 km` tierra adentro o *Dungarvan* Kilkenny a `39,6 km` tierra adentro) y **`11.009` son elegibles costeras/marítimas**.

Distribución por licencia en los `4.734` registros aceptados: **`4.638` (`98,0 %`) `CC-BY-4.0 (GeoNames)`** y **`96` (`2,0 %`) `US Public Domain (NGA Pub. 114)`**.

---

## 3. Reglas Anti-Imputación, Separación Referencia vs. Siniestro e Incertidumbre

### 3.1 Reglas estrictas de no imputación
El analizador [`parser.py`](../pipeline/irish_places/parser.py) procesa **exclusivamente `location_desc` (`Place of Loss`)** y jamás extrae topónimos de `vessel_name`, `voyage_from`, `voyage_to` ni de la narrativa `description_snippet`. Rechaza antes o durante la desambiguación:
- **Centroides de condado y homónimos condado/ciudad desnudos (`county_or_county_homonym_only`, `616`):** *Cork*, *Wexford*, *Wexford, near*, *Dublin*, *Dublin, near*, *Waterford*, *Wicklow*, *Donegal Coast*, *Limerick*, *Sligo*, *Kerry*, *Clare*.
- **Rutas, travesías y puertos de origen/destino (`voyage_or_route_not_loss_site`, `605`):** *Wexford and Dublin, between*, *Liverpool to Dublin*, *Cork, en route from Liverpool to*, *Baltimore for Belfast*, *Wicklow to Arklow*.
- **Puertos de refugio o restos a la deriva (`refuge_port_or_at_sea`, `12`):** *Waterford, at sea - put into*, *Kilrush, Co Clare, put into (leaky)*.
- **Mar adentro o distancia excesiva (`offshore_distance_exceeds_limit`, `657`):** desplazamientos con rumbo `> 10 km` (`> 5,4 NM`), anillos sin rumbo `> 6 km`, menciones explícitas `offshore` sin cota costera, y abreviaturas decimonónicas `M`/`m` de millas (`25m SE`, `56m W of`, `170 miles S of Cape Clear`).
- **Mares abiertos y costas nacionales (`coarse_sea_or_national_coast`, `241`):** *South Coast of Ireland, off*, *Coast of Ireland*, *Irish Sea*, *Irish Channel*, *St. George's Channel*.
- **Grandes bahías, rías largas y ríos multi-condado desnudos (`coarse_broad_waterbody_or_river`, `217`):** *Galway Bay*, *Donegal Bay*, *Dingle Bay*, *Bantry Bay*, *Clew Bay*, *Lough Swilly*, *Lough Foyle*, *River Shannon*, *Shannon Estuary* (cuando no especifican un puerto, roca, isla o punta concreta).
- **Ambigüedad multi-sitio (`ambiguous_multiple_candidates`, `355`):** topónimos costeros con ≥ 2 candidatos a `> 3,0 km` sin condado ni ancla padre que los resuelva (*Mizen Head* Cork vs. Wicklow, *Greenore Point* Wexford vs. Louth, *Blackrock* Dublín/Cork/Louth, *Greencastle* Donegal/Down/Antrim, *Hare Island* Galway/Cork, *Kilrush* Clare/Waterford).
- **Alternativas conflictivas (`conflicting_alternative_locations`, `346`):** cláusulas `A or B` (*Kilrush, Tarbert or Scattery*) o cuentas separadas por `/` que divergen `> 5,0 km` (*Downings Bay/Kincasslagh* = `28 km`, *Roches Point / Ballycotton* = `20 km`) o contienen cláusulas no verificables.
- **Incertidumbre explícita de la fuente (`source_uncertainty_marker`, `185`):** `?`, `(?)`, `(probably)`, `(supposed)`.
- **Incompatibilidad de condado/contexto (`county_or_context_mismatch`, `143`):** p. ej. *Dundalk, N Bull* o *Drogheda, S Bull* rechazados en lugar de asignarlos a *North/South Bull* de Dublín.
- **Conflictos físicos de proyección tierra adentro (`projected_position_inland_conflict`, `5`):** desplazamientos rumbo+distancia que caen `> 3,0 km` tierra adentro sobre `GSHHS_f_L1` (p. ej. *Arklow, Co Wicklow, 5 miles N*).

### 3.2 Distinción topónimo de referencia vs. posición del siniestro y modelo de incertidumbre
Cada fila aceptada separa explícitamente `(ref_lat, ref_lon, ref_gazetteer_id, ref_feature_extent_m)` de `(casualty_lat, casualty_lon, casualty_position_basis, position_equals_reference)` y calcula el radio conservador:

$$\text{uncertainty\_radius\_m} = u_{\text{ref}} + u_{\text{rel}} + u_{\text{slash}} \le 12.500\text{ m}$$

- `u_ref`: semidiámetro físico del rasgo de referencia (`350 m` faros/muelles, `750–1.500 m` rocas/cabos/puntas, `2.000–3.500 m` islas/puertos locales, `4.500–11.500 m` bahías compactas y bancos de arena como *Kish Bank* `5.500 m`, *Blackwater Bank* `7.500 m`, *Arklow Bank* `11.500 m`).
- `u_rel`: incertidumbre de la relación espacial (`0 m` sobre el rasgo; `1.000 m` subestructura; `1.500 m` barra/entrada de puerto sin baliza propia; `3.500 m` `near`; `4.500 m` `off`/lado cardinal; `d_max + 0,15·d_mid` para distancia sin rumbo `≤ 6 km`; `hypot(u_radial, d_mid·sin(Δθ))` para proyección geodésica WGS84 rumbo+distancia `≤ 10 km`, propagando ancho de intervalo, ambigüedad milla náutica/terrestre y semiarco de rosa de los vientos ±22,5°/11,25°/5,625°).
- `u_slash`: semidistancia entre cláusulas `/` coincidentes a `≤ 5 km`.

---

## 4. Resultados Completos sobre los `10.733` Registros Sin Coordenadas (`1800–1913`)

### 4.1 Desglose de aceptados (`4.734` = `44,11 %`)

| Dimensión | Categoría | Registros | % sobre aceptados |
|---|---|---:|---:|
| **Nivel de incertidumbre** | `high_precision_lt2km` (`≤ 2.000 m`) | 573 | 12,10 % |
| | `moderate_local_2_5km` (`2.001–5.000 m`) | 2.565 | 54,18 % |
| | `coarse_coastal_5_12km` (`5.001–12.500 m`) | 1.596 | 33,71 % |
| **Base de posición del siniestro** | `reference_feature_centroid` (`position_equals_reference = True`) | 3.310 | 69,92 % |
| | `reference_with_radial_uncertainty` (`position_equals_reference = True`) | 1.256 | 26,53 % |
| | `projected_bearing_distance` (`position_equals_reference = False`) | **168** | **3,55 %** |
| **Relación espacial** | `at_or_on_feature` | 2.728 | 57,63 % |
| | `cardinal_side_or_off` | 609 | 12,86 % |
| | `near_or_vicinity` | 569 | 12,02 % |
| | `subfeature_of_reference` | 401 | 8,47 % |
| | `harbour_entrance_or_bar` | 181 | 3,82 % |
| | `directed_distance_offset` | 168 | 3,55 % |
| | `undirected_distance_offset` | 78 | 1,65 % |
| **Tipo de emparejamiento** | `exact` | 4.060 | 85,76 % |
| | `historical_orthography_map` (*Tusker*, *Ballyteigue*, *N Bull*, *Saltees*, etc.) | 383 | 8,09 % |
| | `subfeature_parent_strip` (*Harbour*, *Pier*, *Beach*, *Fort*, etc.) | 205 | 4,33 % |
| | `harbour_mouth_bar_proxy` / `lighthouse_suffix_norm` / morfológico | 86 | 1,82 % |

Principales condados en los `4.734` aceptados: **Wexford** (`858`), **Cork** (`856`), **Dublin** (`818`), **Waterford** (`377`), **Wicklow** (`359`), **Donegal** (`333`), **Kerry** (`304`), **Louth** (`268`), **Mayo** (`211`), **Galway** (`107`), **Clare** (`91`), **Meath** (`53`), **Sligo** (`49`), **Limerick** (`25`), zonas fronterizas de **Down** (`15`), **Leitrim** (`4`), **Derry** (`4`) y **Antrim** (`2`). Cobertura temporal homogénea de `1800s` (`207/500`, `41,4 %`) a `1910–1913` (`93/223`, `41,7 %`), con pico en `1850s` (`733/1.543`, `47,5 %`).

### 4.2 Desglose completo de rechazados (`5.999` = `55,89 %`)

| `rejection_reason` | Registros | % del universo (`10.733`) | Interpretación |
|---|---:|---:|---|
| `unmatched_in_gazetteer` | 2.234 | 20,81 % | Micro-topónimos locales ausentes de GeoNames/NGA (*Dogger Bank* Wexford, *Hantoon Bar*, *Carne*, *Rinnashark*, *Wicklow/Carlingford Bar*) — **sin forzar ajuste a condado ni bahía amplia** |
| `offshore_distance_exceeds_limit` | 657 | 6,12 % | Desplazamiento `> 10 km` con rumbo, `> 6 km` sin rumbo o `offshore` sin acotar |
| `county_or_county_homonym_only` | 616 | 5,74 % | Condado desnudo u homónimo condado/ciudad (*Cork*, *Wexford, near*, *Dublin, near*) |
| `voyage_or_route_not_loss_site` | 605 | 5,64 % | Travesía *en route*, *between A and B*, *A to B* |
| `ambiguous_multiple_candidates` | 355 | 3,31 % | Múltiples sitios costeros a `> 3,0 km` sin desambiguador |
| `conflicting_alternative_locations` | 346 | 3,22 % | Alternativas `A or B` o `/` con divergencia `> 5 km` o cláusula no verificable |
| `unknown_or_missing_location` | 290 | 2,70 % | *Unknown*, *missing/not heard of*, *Lost at Sea* |
| `coarse_sea_or_national_coast` | 241 | 2,25 % | *South/East/West Coast of Ireland*, *Irish Sea*, *St. George's Channel* |
| `coarse_broad_waterbody_or_river` | 217 | 2,02 % | Grandes bahías/rías (`> 12,5 km`) o ríos largos sin sub-lugar |
| `source_uncertainty_marker` | 185 | 1,72 % | Signos `?`, `(?)`, `(probably)`, `(supposed)` en la propia fuente |
| `county_or_context_mismatch` | 143 | 1,33 % | Conflicto entre rasgo y condado/río declarado (*Dundalk, N Bull*, *Blackrock, Galway*) |
| `non_irish_or_distant_location` | 56 | 0,52 % | Lugares explícitos fuera de Irlanda (Gran Bretaña, ultramar) |
| `inland_feature_rejected` | 20 | 0,19 % | Solo existe homónimo interior descartado por `GSHHS_f_L1` |
| `uncertainty_exceeds_limit` | 17 | 0,16 % | Incertidumbre combinada `> 12.500 m` (p. ej. *Arklow Bank, off* = `16.000 m`) |
| `refuge_port_or_at_sea` | 12 | 0,11 % | Puerto de refugio (*at sea - put into*) |
| `projected_position_inland_conflict` | 5 | 0,05 % | Proyección rumbo+distancia cae `> 3 km` tierra adentro |
| **Total rechazados** | **5.999** | **55,89 %** | **100 % trazables en `irish_places_rejected.parquet`** |

---

## 5. Validación Fuera de Muestra con Casos Reservados con Coordenadas

Se evaluó el geocodificador sobre todos los registros canónicos abiertos no-UKHO de `ie_nms_wiid` **con coordenadas reales** en `data/processed/maritime/casualties_open_non_ukho.parquet` (excluyendo referencias a agregadores de terceros `wrecksite.eu`/`uboat.net` y rejillas gruesas en los grupos costeros limpios). **Protocolo anti-fuga:** las coordenadas verdaderas nunca entran al geocodificador y toda coordenada DMS incrustada en `location_desc` se elimina previamente mediante `strip_embedded_dms()`. Resultados literales de [`heldout_validation_summary.json`](../data/processed/irish_places/heldout_validation_summary.json):

| Grupo de validación fuera de muestra | `n` total | Aceptados | Mediana error (km) | p90 error (km) | ≤ 2 km | ≤ 5 km | ≤ 10 km | Atípicos > 15 km | Dentro de `uncertainty_radius_m` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`1800–1913` costero limpio (sin DMS en texto)** | 37 | 14 (`37,8 %`) | **1,245** | **3,457** | 64,3 % | **92,9 %** | 92,9 % | **0** (`0,0 %`) | **78,6 %** (`11/14`) |
| **`1800–1913` costero limpio (todos, DMS eliminado)** | 61 | 29 (`47,5 %`) | **1,065** | **2,993** | 69,0 % | **96,6 %** | 96,6 % | **0** (`0,0 %`) | **89,7 %** (`26/29`) |
| **Todos los años costero limpio (sin DMS en texto)** | 506 | 177 (`35,0 %`) | **1,671** | **3,679** | 54,2 % | **93,8 %** | **97,7 %** | **2** (`1,13 %`) | **88,7 %** (`157/177`) |
| **Todos los años costero limpio (todos, DMS eliminado)** | 612 | 244 (`39,9 %`) | **1,776** | **6,033** | 53,7 % | **87,3 %** | **94,7 %** | **2** (`0,82 %`) | **89,8 %** (`219/244`) |

### Hallazgos clave de la validación (sin ocultar defectos)
1. **Validación directa de la proyección geodésica rumbo+distancia:** en los `24` registros costeros limpios sin DMS con `projected_bearing_distance` (`26` con DMS eliminado), la mediana de error frente al pecio real cae de **`6,789 km`** usando solo el topónimo de referencia (`ref_lat/lon`) a **`0,952 km`** usando la posición proyectada (`casualty_lat/lon`), con **`91,7 %`–`92,3 %`** dentro del radio modelado.
2. **Calibración honesta por nivel de incertidumbre (todos los años, `n = 244` aceptados):**
   - `high_precision_lt2km` (`n = 14`, `u` medio `1.427 m`): mediana **`0,894 km`**, p90 `2,315 km`, calibración **`64,3 %`** (revela que incluso en puntos pequeños el pecio real suele quedar a `0,5–2 km` del centroide de GeoNames!).
   - `moderate_local_2_5km` (`n = 104`, `u` medio `3.669 m`): mediana **`1,265 km`**, p90 `3,179 km`, calibración **`88,5 %`**.
   - `coarse_coastal_5_12km` (`n = 126`, `u` medio `7.546 m`): mediana **`2,236 km`**, p90 `9,122 km`, calibración **`93,7 %`**.
3. **Los 2 únicos atípicos `> 15 km` (`0,82 %`) en todo el conjunto costero limpio:** `ie_nms_wiid:W09947` (`"Hook Head, 4.5km SSE"`, error `26,56 km`) y `ie_nms_wiid:W11173` (`"Hook Head, S of"`, error `26,19 km`). Ambos comparten en WIID la **misma coordenada fuente** `(52.0314, -7.2851)` (~25 km al OSO de Hook Head, frente a Tramore/Bunmahon), incompatible con su propio texto `"4.5km SSE"` (nuestra proyección cayó en `(52.0855, -6.9068)`, exactamente 4,5 km al SSE de Hook Head). Se mantienen sin depurar en las métricas.
4. **Controles negativos de mar adentro:**
   - Rejilla gruesa de grado entero (`approximate_gt1km`, `n = 264`): **`99,24 %` rechazados (`262/264`)**; los 2 falsos aceptados fueron `"Tory Island, off"` (`W12579`) y `"Tory Island, N Side"` (`W18153`), textos sin cifra de distancia que en el mar abierto de *Lloyd's List* estaban a cientos de km al norte de Tory Island.
   - Registros con coordenada fuera de aguas irlandesas (`n = 1.046`): **`99,33 %` rechazados (`1.039/1.046`)**; de los 7 aceptados, uno (`W11515`, `"Malin Head 10km N of"`) quedó a solo `1,875 km` del pecio real (en el borde norte a `55,47°N`), otro (`W03182`, `"The Great Saltee, Co. Wexford. 5.4km SE"`) presenta un aparente error de signo/longitud en la fuente (`923 km`), y cinco corresponden a `"<cabo>, off"` sin distancia (`W05923`, `W07339`, `W07433`, `W12579`, `W18153`), confirmando empíricamente que **las expresiones `"off"` sin distancia conservan un riesgo residual de dispersión mar adentro**.

---

## 6. Auditoría Manual de Muestra Estratificada (`n = 120`, Sin Inflar Calidad)

Se auditó registro a registro una muestra fija y reproducible (`seed = 20261215`, [`manual_audit_graded.csv`](../data/processed/irish_places/manual_audit_graded.csv) y [`manual_audit_summary.json`](../data/processed/irish_places/manual_audit_summary.json)) de **120 registros** (`80` aceptados en 4 estratos + `40` rechazados en 3 estratos), contrastando `location_desc_raw`, `description_snippet`, coordenadas y candidatos de GeoNames **sin reajustar reglas a posteriori para inflar el resultado**:

| Bloque auditado | `n` | Veredicto estricto | Matiz / sobre-conservador | Error real |
|---|---:|---:|---:|---:|
| **Aceptados — `high_precision_lt2km`** | 20 | **18** (`90,0 %`) | 1 (`W15282 Moyne`) | **1** (`W07377 Foreland Point`) |
| **Aceptados — `moderate_local_2_5km`** | 25 | **23** (`92,0 %`) | 2 (`W00219`, `W15048`) | 0 |
| **Aceptados — `coarse_coastal_5_12km`** | 20 | **20** (`100,0 %`) | 0 | 0 |
| **Aceptados — `projected_bearing_distance`** | 15 | **12** (`80,0 %`) | 3 (`W04445`, `W05502`, `W05646`) | 0 |
| **Subtotal aceptados** | **80** | **73 (`91,25 %` · IC95 % `83,0–95,7 %`)** | **6 (`7,50 %`)** | **1 (`1,25 %` · IC95 % `0,22–6,75 %`)** |
| **Rechazados — política (condado/ruta/mar adentro)** | 15 | **15** (`100,0 %`) | 0 | 0 |
| **Rechazados — ambigüedad / bahía amplia / contexto** | 15 | **10** (`66,7 %`) | 5 (`W01884`, `W05555`, `W06237`, `W13884`, `W17628`) | 0 |
| **Rechazados — no emparejado / conflicto** | 10 | **8** (`80,0 %`) | 2 (`W07452`, `W17896`) | 0 |
| **Subtotal rechazados** | **40** | **33 (`82,50 %`)** | **7 (`17,50 %`)** | **0** |

**Error real detectado y documentado (`1 / 80`):**
- `ie_nms_wiid:W07377` (`"Foreland Point"`, 1826): emparejó *Foreland Point* en Co Down (`54.6538, -5.5423`) porque GeoNames IE denomina *Bloody Foreland* al cabo homónimo de Co Donegal (`~185 km` de error; la numeración WIID `W07xxx` corresponde al sector de Donegal, que deliberadamente no se usó como atajo).

**Falsos rechazos sobre-conservadores relevantes (`7 / 40`):**
- `W01884` (*Dun Laoghaire, new quay* — colisión con el pueblo *New Quay* de Co Clare), `W06237` (*Kilrush* — puerto de Clare bloqueado por un pequeño `LCTY` homónimo en Waterford), `W13884` (*Killybegs* — puerto de Donegal bloqueado por un `PPLL` en Wexford), `W17628` (*Bar of Lough* — el prefijo `bar of ` fue recortado antes de buscar), `W17896` (*Saltees, E. of* — punto abreviativo en `E.`), `W05555` (*Brandon Bay, Fermoyle Sand/Stradbally Strand*) y `W07452` (*Tory Island, some ship's lengths...*). Esta tasa del `17,5 %` refleja explícitamente el compromiso de **priorizar precisión y cero imputación frente a cobertura máxima**.

---

## 7. Limitaciones Honestas y Por Qué NO Implica Elegibilidad Causal

1. **Topónimo de referencia ≠ punto exacto del pecio:** en el `96,45 %` de los aceptados (`4.566 / 4.734`) la coordenada coincide con el rasgo de referencia (`position_equals_reference = True`), con mediana de incertidumbre de `3,5 km` y hasta `11,5–12,5 km` en bancos como *Arklow Bank* o *Blackwater Bank*. Esto es adecuado para cartografía descriptiva de peligrosidad costera y agregación regional, pero **insuficiente por sí solo** para diseños de frontera de sombra óptica 3D DEM donde la visibilidad cambia en cientos de metros.
2. **Riesgo residual en expresiones `"off <cabo>"` sin cifra de distancia (`609` aceptados):** la validación de controles negativos mostró que una pequeña fracción de registros documentales `"off Tory Island"` o `"off Dingle"` en *Lloyd's List* corresponden en realidad a avistamientos o abandonos a decenas de km mar adentro. Cualquier uso analítico estricto debe filtrar por `spatial_relation IN ('at_or_on_feature', 'subfeature_of_reference', 'harbour_entrance_or_bar', 'directed_distance_offset')` y `uncertainty_tier IN ('high_precision_lt2km', 'moderate_local_2_5km')`.
3. **Homónimos de alias histórico asimétrico (`~1,25 %` de error estimado en aceptados):** como demostró `W07377` (*Foreland Point* vs. *Bloody Foreland*), cuando solo una de dos variantes regionales figura en GeoNames sin condado explícito, un topónimo sin prefijo de condado puede desviarse a otra costa.
4. **Sesgo de cobertura hacia rasgos nombrados en GeoNames (`44,1 %` aceptados):** los micro-topónimos locales (*Dogger Bank* Wexford, *Hantoon Bar*, *Carlingford Bar*, *Rinnashark*) quedan rechazados honestamente (`2.234` registros), por lo que el subconjunto aceptado **no es una muestra aleatoria** de todas las varadas costeras de Irlanda.
5. **Ausencia de variables de identificación causal en WIID:** como ya se auditó en `research/maritime.md`, `ie_nms_wiid` carece casi por completo de hora/oscuridad y niebla sistemáticas, carece de denominador de tráfico marítimo y está sujeto al pico pre-encendido (*Ashenfelter's Spike*).

---

## 8. Reproducibilidad, Comandos, Pruebas y Manifiesto de Artefactos

### 8.1 Comandos reproducibles
```bash
# 1. Pipeline completo (gazetteer local + geocodificación conservadora + validación held-out + auditoría manual + manifiesto SHA-256)
PYTHONPATH="$PWD/_local/deps:$PWD" /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.irish_places.run_all

# 2. Suite de pruebas unitarias e integridad de artefactos (11 pruebas: anti-imputación, licencias, paridad record_uid, SHA-256, presupuesto <450 MB)
PYTHONPATH="$PWD/_local/deps:$PWD" /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m unittest discover -s pipeline/irish_places -p "test_*.py" -v
```

### 8.2 Inventario de artefactos producidos (`data/processed/irish_places/artifacts_manifest.json`)
- [`data/raw/irish_places/source_manifest.json`](../data/raw/irish_places/source_manifest.json) (`2,4 KB` — linaje de solo lectura y hashes SHA-256 de todos los insumos locales, cero duplicación).
- [`data/processed/irish_places/irish_gazetteer_ie_ni.parquet`](../data/processed/irish_places/irish_gazetteer_ie_ni.parquet) (`1,17 MB`, `28.032` filas — `11.009` elegibles costeras, `CC-BY-4.0` GeoNames + `US Public Domain` NGA Pub. 114).
- [`data/processed/irish_places/irish_places_geocoded.parquet`](../data/processed/irish_places/irish_places_geocoded.parquet) (`0,59 MB`, `10.733` filas — 1-a-1 por `record_uid` sobre el universo objetivo, sin alterar `casualties_19c_open_non_ukho.parquet`).
- [`data/processed/irish_places/irish_places_accepted.parquet`](../data/processed/irish_places/irish_places_accepted.parquet) (`0,30 MB`, `4.734` filas — salida aceptada con referencia, posición del siniestro e incertidumbre).
- [`data/processed/irish_places/irish_places_rejected.parquet`](../data/processed/irish_places/irish_places_rejected.parquet) (`0,27 MB`, `5.999` filas — salida rechazada con motivo estructurado y trazabilidad).
- [`data/processed/irish_places/irish_places_candidates.parquet`](../data/processed/irish_places/irish_places_candidates.parquet) (`0,22 MB`, `9.593` filas — tabla completa de candidatos evaluados y evidencia).
- [`data/processed/irish_places/heldout_validation_results.parquet`](../data/processed/irish_places/heldout_validation_results.parquet) (`0,20 MB`) y [`heldout_validation_summary.json`](../data/processed/irish_places/heldout_validation_summary.json) (`12,8 KB`).
- [`data/processed/irish_places/manual_audit_sample.csv`](../data/processed/irish_places/manual_audit_sample.csv) (`41,4 KB`), [`manual_audit_graded.csv`](../data/processed/irish_places/manual_audit_graded.csv) (`51,7 KB`) y [`manual_audit_summary.json`](../data/processed/irish_places/manual_audit_summary.json) (`6,3 KB`).
- [`data/processed/irish_places/irish_places_metrics.json`](../data/processed/irish_places/irish_places_metrics.json) (`13,2 KB`) y [`artifacts_manifest.json`](../data/processed/irish_places/artifacts_manifest.json) (`2,6 KB`).
