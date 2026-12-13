# Fuentes de Datos Abiertos, Conteos en Vivo y Archivos Primarios del Siglo XIX

Todas las cifras de Wikidata, OSM Taginfo, Wikimedia Commons y catálogos académicos han sido medidas directamente en vivo en diciembre de 2026.

---

## 1. Catálogos Modernos y Académicos de Faros (Base para `PharosGlobal v1.0`)

| Fuente | Volumen verificado en vivo | Licencia | Qué aporta | Trampas reales verificadas |
|---|---|---|---|---|
| **NGA *List of Lights* (Pub. 110–116)** | ~70.000–85.000 ayudas internacionales (~80 % boyas/balizas) | **Dominio Público** | Coordenadas, `characteristic` lumínica IALA, altura focal, alcance nominal, notas de niebla/RACON y **`structure` (color, rayas, forma en texto libre)**. | 0 % fechas históricas; el endpoint `msi.nga.mil/api/publications/ngalol` devolvió HTTP 503 en vivo durante la auditoría → implementar ingestión resiliente con caché + respaldo de PDFs oficiales Pub. 110–116. |
| **USCG *Light List* (Vols. 1–7)** | Decenas de miles de ayudas en EE. UU. (XML semanal) | **Dominio Público** | Misma riqueza operativa y `Structure` para costas y Grandes Lagos de EE. UU. | 0 % fechas históricas; mayoría boyas/balizas menores. |
| **Wikidata (`Q39715`)** *(medido en vivo vía SPARQL)* | **10.092** total · **9.832** coord (`P625`) · **5.585** foto (`P18`) · **4.140** cat. Commons (`P373`) · **6.640** año (`P571`) · **7.220** altura focal (`P2923`) · **7.588** luz (`P1030`) · **6.642** alcance (`P2929`) · **1.666** lente (`P9597`) | **CC0** | Grafo de enlace maestro: **6.908** ID Admiralty (`P3562`), **5.221** NGA (`P3563`), **4.452** ARLHS (`P2980`), **664** USCG (`P3723`). Distribución `P571` con coord.: pre-1800 (**144**), 1800–1849 (**515**), 1850–1899 (**1.961**), 1900–1949 (**1.995**), 1950+ (**1.983**); **3.543** pre-1914. | **TRAMPA CRÍTICA:** `P571` confunde sistemáticamente la fecha de la **torre actual reconstruida** con el **primer encendido** (Eddystone 1882 vs. 1698; Cape Hatteras 1870 vs. 1803; Fastnet 1904 vs. 1854). Además, atributos visuales muy escasos: color `P462` = **2.544** (25,2 %), material `P186` = **1.799** (17,8 %), forma `P1419` = **248** (2,5 %), estilo `P149` = **108** (1,1 %). |
| **OpenStreetMap** *(medido en vivo vía Taginfo)* | `man_made=lighthouse` = **15.485** · `light_major` = **4.700** · `light_minor` = **25.312** · `seamark:light:character` = **63.153** · `seamark:light:1:character` (multisector) = **12.186** | **ODbL** (share-alike; aislar capa OSM en licenciamiento) | Ángulos exactos de sectores coloreados W/R/G y huella de torre. | `start_date` solo **1.078** (7,0 %); **`seamark:landmark:colour_pattern` solo 334 en todo el planeta**; `seamark:landmark:shape` = **0**. |
| **LAN (Dunn & Álvarez-Palau 2020, *Data in Brief* 31)** | **603** faros y luces de Inglaterra y Gales (1514–1911) | Abierto (UK Data Service) | Fechas de primer encendido auditadas por historiadores, alcances desde 1831 y gobernanza. | Solo Inglaterra y Gales. |
| **F-LAN (Litvine & Dunn 2021, *Data in Brief* 35)** | **1.139** luces históricas de Francia (1775–1929) | Abierto (UK Data Service) | Fechas auditadas y captura del programa Fresnel de 1825. | Solo Francia. |
| **Esteban-Oliver et al. (2024, *IHE*)** | Red histórica completa de España (s. XVII–XX) | Shapefile académico | Captura el Plan General de Alumbrado Marítimo de 1847. | Solo España. |
| **Wikimedia Commons** *(muestra en vivo)* | **~129.000** ficheros buscando `"lighthouse"` · **~177.000** extrapolando media de 42,8 fotos/faro (mediana 18) en 4.140 categorías `P373` | CC BY / CC BY-SA / PD | Cobertura visual masiva de torres y linternas. | Enorme ruido (placas, escaleras interiores, retratos, selfies, B&N) → exige triaje automático con **SigLIP 2**. |
| **Copernicus DEM GLO-30 + Sentinel-2 + ERA5 + IPCC AR6** | Global (30 m DEM / 10 m óptico) | Abierto (Copernicus / CC BY) | Motor de cuencas visuales 3D reales, climatología de niebla/oleaje y erosión costera. | Ninguna traba legal. |

---

## 2. Por qué las Bases Modernas de Naufragios NO Sirven Solas para Inferencia Causal del Siglo XIX

- **Trampa #1 — UKHO *Wrecks & Obstructions* (OGL v3.0, >94.000 pecios):** su registro sistemático comenzó el **1 de enero de 1913**. Está fuertemente sesgado a WWI/WWII y cascos metálicos modernos; la cobertura pre-1900 es incompleta y muchos registros muestran la fecha del primer levantamiento hidrográfico en lugar de la pérdida. Útil para la web moderna y validación posicional, **no como panel causal principal del s. XIX**.
- **Trampa #2 — NOAA AWOIS/ENC (~20.000):** mezcla obstrucciones modernas y pecios históricos con lagunas temporales pre-1900 (y el endpoint ArcGIS clásico devolvió 502 en vivo).
- **Trampa #3 — Wikipedia *Lists of Shipwrecks* (193.562 entradas):** sufre una caída artificial del ~90 % tras 1891 al pasar de páginas mensuales a anuales, carece de hora/oscuridad/niebla y ya fue explotada por Hotham (2026).

---

## 3. LA MINA DE ORO DESBLOQUEADA CON GPUs: Archivos Primarios Escaneados del Siglo XIX

Todas estas series oficiales del siglo XIX están ya escaneadas (Dominio Público en HathiTrust / Internet Archive / Gallica / BNE o accesibles vía bibliotecas universitarias como **UCL**), pero **nunca se han convertido en paneles tabulares geocodificados**:

| Archivo primario escaneado | Período | Acceso verificado | Variables clave (ausentes en Wikipedia/UKHO) | Rol en el paper causal |
|---|---|---|---|---|
| **1. *Board of Trade Abstracts of Shipping Casualties* + *Wreck Charts* (Reino Unido)** | **1854–1914** (anual) | HathiTrust, Internet Archive, Google Books y *House of Commons Parliamentary Papers* (ProQuest vía **UCL**) | Fecha exacta, buque, tonelaje, **día vs. noche/oscuridad**, **niebla/viento/visibilidad**, **causa (varada vs. colisión vs. vía de agua)**, lugar exacto y vidas perdidas. | **Columna vertebral UK** para Triple-Diferencia Noche/Día y Niebla. |
| **2. *Annual Report of the U.S. Life-Saving Service* (EE. UU.)** | **1876–1914** (39 vols.) | **Dominio Público:** HathiTrust (completa vía UPenn Online Books) + Internet Archive (**16+ vols.** verificados) | Tablas estandarizadas: fecha, **estación y localidad**, buque, **naturaleza y causa**, valor y vidas salvadas/perdidas. | **Columna vertebral EE. UU.** para replicación transatlántica. |
| **3. *Annual Report of the U.S. Light-House Board* (EE. UU.)** | **1852–1910** (anual) | **Dominio Público:** HathiTrust (completa) + Internet Archive (**14+ vols.** verificados) | Fecha de construcción, **año exacto de instalación/cambio de cada lente Fresnel por orden (1.º–6.º)**, altura focal, alcance y señales de niebla. | **Tratamiento exacto EE. UU.** (primer encendido + shock exógeno Fresnel 1852–1860). |
| **4. *Statistique des naufrages* + *États des phares* (Francia)** | **1860–1914** (anual) | **Dominio Público:** Gallica BnF *(usar IIIF/enlaces directos, la API SRU devuelve 403 a peticiones genéricas)* + **51 vols.** de *États des phares* en Internet Archive | Siniestros costeros con fecha, lugar, tiempo/niebla y causa; cruce directo con **F-LAN (1.139 luces)**. | **Tercer país** para el panel multipaís (UK + EE. UU. + Francia). |
| **5. *Admiralty List of Lights* + *Lloyd's Register / List*** | **1830–1914** | Internet Archive (8 vols. Admiralty + 317 ítems Lloyd's), LRF Heritage Centre (1764–2000 gratis online) y British Newspaper Archive (UCL) | Serie temporal mundial de luces activas, alcances históricos y pérdidas globales. | Validación de `year_first_lit` y expansión global. |
| **6. *Plan General de Alumbrado Marítimo* (1847, 1858) y *Libros de Faros* (España)** | **1847–1914** | Biblioteca Digital Hispánica (BNE) + Esteban-Oliver et al. (2024) | Orden Fresnel, altura, alcance y cronología ibérica. | Extensión ibérica y cobertura museística española. |
