# Auditoría Científica, Empírica y de Machine Learning — Track B: Faros Históricos, Inferencia Causal, Computer Vision, Dataset Mundial Citable y Web de Nivel Museo

**Destinatario:** Alejandro Treny (Estadística / Machine Learning · GPUs en Modal + clúster GPU de Computer Science de UCL)  
**Fecha de auditoría en vivo:** Diciembre de 2026  
**Alcance:** Verificación directa en vivo contra OpenAlex, Zenodo, Crossref, Wikidata SPARQL, OSM Taginfo, Internet Archive, Wikimedia Commons, literatura económica/histórica reciente (hasta noviembre de 2026) y benchmarks de modelos de visión/OCR 2025–2026.

---

## Resumen Ejecutivo (Veredicto Directo sin Humo)

| Eje auditado | Veredicto | Hallazgo crítico verificado en vivo |
|---|---|---|
| **1. Dataset académico global citable (*Scientific Data* / *ESSD*)** | **VERDE — Hueco real y amplio** | **No existe** ningún dataset académico mundial de faros históricos. Solo hay bases nacionales fragmentadas (Inglaterra y Gales 603 registros; Francia 1.139; España histórica) y una nota en Zenodo de nov. 2026 (Hotham) basada únicamente en Wikidata (9.770 registros, con el 26 % concentrado en Suecia). Un dataset armonizado global (~20.000–25.000 faros) con fechas de primer encendido auditadas, catálogo Fresnel, ontología arquitectónica y **cuencas visuales 3D en DEM** es 100 % publicable en *Nature Scientific Data* o *ESSD*. |
| **2. Kill-test de Inferencia Causal: «Naufragios antes/después de un faro»** | **ÁMBAR-VERDE — ¡Ya hubo un primer golpe en oct. 2026, pero deja abierta la jugada de liga mayor!** | **Hallazgo crítico de kill-test:** el 26 de octubre de 2026, **Tristan Hotham** publicó en Zenodo (`10.5281/zenodo.23674178`) *"Did Lighthouses Work? Shipwreck Records before and after First Lighting on the British and Irish Coasts, 1750 to 1913"*. Con un *stacked Poisson event study* sobre 193.562 entradas de Wikipedia (128 faros encendidos), detecta un **pico pre-tratamiento del +36,7 %** en los 5 años previos al encendido (endogeneidad de localización) y un efecto post del **−12,0 % (IC 95 %: −30,9 % a +12,0 %, no significativo)**. Sin embargo, su estudio sufre **5 limitaciones severas** (Wikipedia en vez de registros primarios, *string matching* sin coordenadas ni cuencas 3D, baja potencia, sin denominador de tráfico y sin distinguir día/noche/niebla) que dejan intacto el hueco para un paper de primer nivel (*QJE* / *REStat* / *JEH* / *PNAS*). |
| **3. Disponibilidad real de datos pre-1914** | **TRAMPA DETECTADA — Solucionable con GPUs (VLM/OCR)** | **Trampa fatal verificada:** UKHO OGL (94.000+ pecios) inició su fichero sistemático el **1 de enero de 1913** (sobrerrepresenta WWI/WWII y pecios modernos de acero); NOAA AWOIS/ENC (~20.000) mezcla épocas con fechas incompletas; Wikidata `P571` confunde sistemáticamente la fecha de la **torre reconstruida** con el **primer encendido**. **Solución imbatible:** digitalizar con VLM/OCR en GPUs (Modal / UCL CS) los registros oficiales primarios escaneados del siglo XIX (*Board of Trade Abstracts of Shipping Casualties*, *US Life-Saving Service Annual Reports*, *US Light-House Board*, *Admiralty List of Lights*, *Statistique des naufrages* en Gallica). |
| **4. Computer Vision sobre >20.000 fotos de Wikimedia Commons** | **VIABLE Y BARATO, PERO CON MATIZ HONESTO** | En Wikimedia Commons hay **~129.000–177.000 imágenes** relacionadas con faros (media de 42,8 fotos/faro en las 4.140 categorías `P373` de Wikidata). Con SigLIP 2 + DINOv2 + Qwen2.5-VL en GPUs es totalmente asumible (<$10 en Modal o gratis en UCL). **Verdad incómoda:** los colores/franjas básicos de faros activos **ya existen en texto libre** en la columna `structure` de NGA/USCG (un parser LLM sobre texto gana a CV ahí). Donde CV **sí brilla** es en triaje fotográfico de Commons, faros históricos desactivados, estilo arquitectónico/material fino y búsqueda visual museística (DINOv2). Por sí solo no es un paper top; es un multiplicador de dataset y de UX museística. |
| **5. Dónde las GPUs (Modal + UCL CS) dan un salto descomunal** | **4 pilares de alto impacto** | (1) **VLM/OCR masivo** de archivos náuticos primarios del s. XIX (~$30–$60 por 50k–100k páginas); (2) **Motor CUDA de cuencas visuales 3D globales** sobre Copernicus DEM 30 m + curvatura + refracción + Ley de Allard (<15 min de GPU, <$2); (3) **Atlas satelital global de riesgo de erosión costera y acantilados** (Sentinel-2 / CoastSat + DEM + oleaje ERA5) para faros patrimoniales; (4) **Inferencia causal y bootstrap espacial** masivo sobre paneles celda-marítima × año. |
| **6. Estrategia de Triple Salida** | **ALTAMENTE RECOMENDADA** | Un solo ecosistema de datos e ingeniería alimenta: **(1) Dataset citable (*Scientific Data* / *ESSD*)**, **(2) Paper causal de referencia mundial** con diseño Triple-Diferencia Noche/Día + Sombras 3D DEM + Shock Fresnel, y **(3) Web de nivel museo (*PharosAtlas*)** que aplasta a `mapped.earth` en rigor físico, visual y enciclopédico. |

---

## Bloque 1 · Auditoría de Literatura sobre Datasets Globales de Faros

Se auditaron sistemáticamente **OpenAlex**, **Crossref**, **Zenodo**, **UK Data Service**, *Nature Scientific Data*, *Earth System Science Data (ESSD)*, *Data in Brief*, *Investigaciones de Historia Económica* y los principales catálogos hidrográficos y colaborativos abiertos.

### 1.1 Inventario exhaustivo de datasets existentes (académicos y operativos)

| Dataset / Fuente | Autores / Institución | Año | Ámbito | Volumen real verificado | Fechas históricas | Lentes Fresnel | Cuenca visual 3D DEM | Licencia / Limitación crítica |
|---|---|---|---|---|---|---|---|---|
| **LAN (*England & Wales*)** | O. B. Dunn & E. J. Álvarez-Palau (*Data in Brief* 31, `10.1016/j.dib.2020.105991`) | 2020 | Inglaterra y Gales | **603** registros históricos (1514–1911) | Sí (cortes cronológicos) | Parcial / tecnología | No (solo alcance nominal desde 1831) | Abierto (UK Data Service). Solo Inglaterra y Gales. |
| **F-LAN (*France*)** | A. D. Litvine & O. B. Dunn (*Data in Brief* 35, `10.1016/j.dib.2021.106980`) | 2021 | Francia | **1.139** registros históricos (1775–1929) | Sí (olas 1775–1929) | Parcial / orden | No (alcance nominal) | Abierto (UK Data Service). Solo Francia. |
| **Infraestructuras marítimas de España** | G. Esteban-Oliver, E. J. Álvarez-Palau & J. Martí-Henneberg (*IHE*, `10.33231/j.ihe.2024.05.001`) | 2024 | España | Puertos, faros, canales y ríos (s. XVII–XX) | Sí (apertura/cierre) | Jerarquía técnica | No | Shapefile académico. Solo España. |
| **Global Offshore Lighting (VIIRS)** | C. D. Elvidge et al. (*ESSD* 17: 579–594, `10.5194/essd-17-579-2025`) | 2025 | Global (satélite nocturno) | Píxeles VIIRS DNB globales | No (2012–presente) | No | No | CC BY 4.0. Mapea plataformas petroleras, flotas pesqueras, fondeaderos y llamaradas; **no es un catálogo de faros históricos**. |
| **Lighthouses of the World (Wikidata)** | T. Hotham (Zenodo, `10.5281/zenodo.24134208`) | Nov 2026 | Global (sesgo extremo) | **9.770** con coord. (**6.546** fechados) | Solo Wikidata `P571` | No | No | CC0 / CC BY-SA. **Sesgo masivo reconocido por el propio autor:** Suecia supone el **26 %** (2.555 faros) por carga masiva nacional, mientras países costeros enteros tienen 0 registros. |
| **NGA *List of Lights* (Pub. 110–116)** | National Geospatial-Intelligence Agency (EE. UU.) | Vivo | Global (fuera de EE. UU. cont.) | ~70.000–85.000 ayudas (~80 % boyas/balizas) | **No** | **No** | **No** | Dominio Público. Texto libre en `structure`. Nota operativa: el endpoint REST `msi.nga.mil/api/...` devolvió HTTP 503 durante esta auditoría en vivo (requiere ingestión resiliente con caché/descarga de volúmenes). |
| **USCG *Light List* (Vols. 1–7)** | U.S. Coast Guard (NAVCEN) | Vivo | EE. UU. y territorios | Decenas de miles de ATON (mayoría boyas) | **No** | **No** | **No** | Dominio Público. Solo ayudas activas; requiere cruce con NPS/USLHS para historia. |
| **OpenStreetMap (`man_made=lighthouse`)** | Colaborativo OSM (auditado vía Taginfo API) | Vivo | Global | **15.485** `man_made=lighthouse`; **4.700** `light_major`; **25.312** `light_minor` | Solo **1.078** (`start_date`, 7,0 %) | Casi nulo | No | ODbL (share-alike). Cobertura muy desigual fuera de Europa y Norteamérica; atributos visuales casi vacíos. |
| **Wikidata (`Q39715`)** | Colaborativo (auditado vía SPARQL en vivo) | Vivo | Global | **10.092** total; **9.832** con coord.; **6.640** con `P571` | 65,8 % (con sesgo de torre reconstruida) | **1.666** con `P9597` (*type of lens*) | No | CC0. Excelente grafo de enlaces cruzados: **6.908** ID Admiralty (`P3562`), **5.221** ID NGA (`P3563`), **4.452** ID ARLHS (`P2980`), **664** ID USCG (`P3723`). |
| **Catálogos no académicos** | ARLHS (~15.579), Rowlett/*ibiblio*, USLHS (~467 lentes 1er orden históricas mundiales según Findlay 1900), Puertos del Estado (187 faros), Base Mérimée (Francia) | Varios | Global / Nacional | Dispersos, HTML estático o tablas aisladas | Irregular | USLHS (EE. UU.) y parcial en Europa | No | Fragmentados, sin DOI citable, sin armonización ni geometría óptica 3D. |

### 1.2 Diagnóstico editorial: ¿hay espacio real en *Nature Scientific Data* o *ESSD*?

**Sí, el espacio está completamente abierto y es de altísima calidad editorial**, siempre que el dataset **no sea una simple unión mecánica de CSVs de Wikidata y OSM** (que hoy cualquier *Data Descriptor* rechazaría como trivial y redundante tras la nota en Zenodo de Hotham de noviembre de 2026).

Para entrar de cabeza en ***Nature Scientific Data*** o ***Earth System Science Data (ESSD)***, el dataset (**PharosGlobal v1.0**) debe ofrecer **5 capas originales y técnicamente validadas** que nadie ha construido a escala planetaria:

1. **Resolución de entidades multirregistro y taxonomía limpia «Faro vs. Baliza/Boya»:** Fusionar NGA + USCG + OSM + Wikidata + ARLHS + registros históricos nacionales (LAN, F-LAN, España, USLHS, NLB, CIL, Japón, Australia) para producir el primer catálogo mundial canónico y deduplicado de **~20.000–25.000 faros históricos y grandes luces costeras** (separando claramente faros activos, desactivados y destruidos).
2. **Auditoría temporal «Primer Encendido vs. Torre Actual»:** Distinguir explícitamente `year_first_lit` (año de primera iluminación en el sitio), `year_tower_built` (año de la estructura actual) y `year_fresnel_upgrade` (año de transición a óptica dióptrica/catadióptrica), corrigiendo el sesgo sistemático de Wikidata `P571`.
3. **Polígonos y métricas de Cuenca Visual 3D Global (GPU + Copernicus DEM GLO-30):** Para cada faro, calcular su **cuenca visual 3D real** (relieve costero + curvatura terrestre + refracción atmosférica estándar *k* ≈ 0,13 + arcos sectoriales IALA blanco/rojo/verde + alcance luminoso según Ley de Allard bajo 3 escenarios meteorológicos). **Nadie ha publicado jamás las cuencas visuales 3D globales de los faros del planeta.**
4. **Ontología visual y arquitectónica híbrida (LLM + VLM):** Fusionar el parseo LLM de NGA/USCG `structure` con extracción VLM sobre fotos verificadas de Wikimedia Commons (forma, *daymark*, material, estilo constructivo, emplazamiento geomorfológico), validada contra una muestra manual estratificada de 500 faros con reporte de precisión/recall/F1.
5. **Capa de exposición climática y erosión costera:** Distancia al borde del acantilado/línea de costa, tasa de retroceso histórico (Sentinel-2 / CoastSat), elevación sobre el nivel del mar y exposición a oleaje extremo ERA5 para los faros patrimoniales del planeta.

---

## Bloque 2 · KILL-TEST CRÍTICO de Literatura sobre Inferencia Causal: «Peligrosidad y Naufragios ANTES y DESPUÉS de Construir un Faro»

Este era el punto más delicado del encargo. Se rastreó a fondo en OpenAlex, Crossref, Zenodo, SocArXiv, SSRN, RePEc/IDEAS, *QJE*, *AER*, *JPE*, *REStat*, *EER*, *JCE*, *Economic Inquiry*, *JEH*, *EHR*, *EREH* y *Technology and Culture*.

### 2.1 Genealogía completa de la literatura económica sobre faros (1848–2026)

La literatura se divide en **tres oleadas claramente diferenciadas**:

#### Oleada 1 · El debate clásico de bienes públicos e instituciones (sin econometría causal de naufragios)
- **John Stuart Mill (1848), Henry Sidgwick, A. C. Pigou y Paul Samuelson (1964):** Utilizan el faro como ejemplo canónico de libro de texto de un «bien público puro» (no excluible y no rival) que exige provisión estatal.
- **Ronald H. Coase (1974),** *"The Lighthouse in Economics"*, *Journal of Law and Economics* 17(2): 357–376: Demuestra históricamente que numerosos faros ingleses (ss. XVII–XIX) fueron promovidos y financiados privadamente mediante patentes de la Corona y tasas portuarias (*light dues*) vinculadas a los puertos.
- **Críticas institucionales y contracríticas:** **David E. Van Zandt (1993)** (*J. Legal Studies*), **James Taylor (2001)** (*The Historical Journal*, `10.1017/s0018246x01001832`), **Élodie Bertrand (2006)** (*Cambridge Journal of Economics*, `10.1093/cje/bei068`), **Laurent Carnis (2012/2013)** (*Public Choice*, `10.1007/s11127-012-9951-y`), **Rosolino Candela & Vincent J. Geloso (2019)** (*European Journal of Law and Economics*, `10.1007/s10657-019-09635-4`) y **Theresa Levitt (2020)** (*Technology and Culture*, `10.1353/tech.2020.0035` — argumento clave: la revolución óptica de la **lente de Fresnel** en la Francia de los años 1820 exigió escala de capital y coordinación nacional, convirtiendo a los faros en auténticos bienes públicos modernos).

#### Oleada 2 · Historia económica cuantitativa moderna (2013–2026): eficiencia, tarifas, velocidad, comercio y localización óptima (PERO SIN DiD CAUSAL DE NAUFRAGIOS)
- **Erik Lindberg (Uppsala University):** *"From Private to Public Provision of Public Goods: English Lighthouses..."* (*Journal of Policy History*, 2013) y *"The Swedish lighthouse system 1650–1890: private versus public provision of public goods"* (*European Review of Economic History*, 2015). Analiza gobernanza, contratos y tasas (*fyrpenning*) en Suecia; **no estima efectos causales sobre naufragios**.
- **Dan Bogart, Oliver Buxton Dunn, Eduard J. Álvarez-Palau & Leigh Shaw-Taylor** (proyecto *Lighthouses in Economics Redivivus*, Keynes Fund, Universidad de Cambridge):
  - **Bogart, Dunn, Álvarez-Palau & Shaw-Taylor (2020),** *"Speedier delivery: coastal shipping times and speeds during the Age of Sail"*, *The Economic History Review* (`10.1111/ehr.13004`): Usan miles de tiempos de travesía costera (1835–1844) y la base LAN para demostrar ganancias sustanciales de velocidad y productividad marítima antes del vapor.
  - **Bogart, Dunn, Álvarez-Palau & Shaw-Taylor (2021/2022),** *"Organizations and efficiency in public services: The case of English lighthouses revisited"*, *Economic Inquiry* (`10.1111/ecin.13060`): Estiman eficiencia de costes y eficiencia técnica de faros privados frente a Trinity House y comisiones portuarias locales a inicios del s. XIX; los faros más privados cobraban tarifas más altas y tenían mayores costes operativos. **No estiman un DiD causal sobre naufragios.**
- **Justin T. Callais & Vincent J. Geloso (2023),** *"The political economy of lighthouses in antebellum America"*, *European Economic Review* 154 (`10.1016/j.euroecorev.2023.104425`), y **Vincent J. Geloso (2026),** *"The takeover of public goods provision: Lighthouses in the Early American Republic"*, *Journal of Comparative Economics* (`10.1016/j.jce.2026.02.003`): Demuestran econométricamente que la federalización y asignación de faros en EE. UU. (1789–1860) estuvo fuertemente moldeada por rentas políticas, patronazgo y «aranceles ocultos» proteccionistas frente a buques extranjeros. Variable dependiente: gasto/localización política, **no reducción causal de naufragios**.
- **Guillermo Esteban-Oliver, Eduard J. Álvarez-Palau & Jordi Martí-Henneberg (2024),** *Investigaciones de Historia Económica* (`10.33231/j.ihe.2024.05.001`) y *Ayer* (`10.55509/ayer/1425`): Construyen la base histórica de puertos y faros de España (1860–1910) y analizan el papel del Estado en el despegue marítimo.
- **Khon Long Chia (2026),** *"Lighthouse Construction and China's Foreign Trade in the late 19th Century"*, SocArXiv (`10.31235/osf.io/9h5mw_v1`): Relaciona la construcción de faros por el *Chinese Maritime Customs Service* (Robert Hart) tras las Guerras del Opio con aumentos de volumen comercial en puertos como Shanghái, Chinkiang y Kiukiang. Es un estudio histórico-correlacional sobre comercio, **sin inferencia causal sobre naufragios**.
- **Luis Eduardo Muñoz Guerrero (17 oct. 2026),** *"Greedy Approximation and Exact Optimisation of Historical Lighthouse Coverage in England, Wales and France"*, Zenodo (`10.5281/zenodo.23435442`): Formula la localización histórica de LAN (603 luces, Inglaterra y Gales) y F-LAN (1.139 luces, Francia) como un *Maximum Coverage Location Problem* (MCLP) sobre una banda marina plana de 20 km. Halla que el plan centralizado francés de 1825 cerró ~53–55 % de la brecha hacia la cobertura óptima frente al 38 % inglés. **No usa naufragios ni cuencas visuales 3D en DEM** (solo círculos planos).
- **Otros estudios periféricos (arqueología):** Robinson, Rice & Schörle (2020, *J. Mediterranean Archaeology*) relacionan puertos romanos con pecios antiguos; Kaitlin Grace Decker (2025, tesis de máster, Univ. of West Florida) realiza un análisis GIS exploratorio de formación de sitios arqueológicos cerca de faros estadounidenses.

---

#### Oleada 3 · EL HALLAZGO CRÍTICO DEL KILL-TEST: Tristan Hotham (octubre de 2026)

El **26 de octubre de 2026**, el investigador independiente **Tristan Hotham** publicó exactamente la pregunta central en Zenodo (preprint + código + web interactiva):

- **Referencia exacta:** Hotham, T. (2026). *"Did Lighthouses Work? Shipwreck Records before and after First Lighting on the British and Irish Coasts, 1750 to 1913"*. Zenodo, DOI: `10.5281/zenodo.23674178` (concepto `10.5281/zenodo.23674177`; web: `maps.tristanhotham.com/did-lighthouses-work/`; repo: `github.com/Tristan-Hotham/did-lighthouses-work`). *(Complementado el 27 nov. 2026 con *"Ship collisions and the dark of the moon, 1753–1913"*, DOI: `10.5281/zenodo.24586179`.)*

**Auditoría forense directa de su archivo `results.json` y `coverage_by_year.csv` en Zenodo:**
- **Datos de naufragios:** Parsea las páginas de Wikipedia en inglés (*"List of shipwrecks in..."*) en **193.562 entradas fechadas (1750–1913)** (104.832 en aguas británicas/irlandesas).
- **Muestra de sitios:** **179 peligros costeros** británicos/irlandeses (`128` faros encendidos entre 1776 y 1900, `15` encendidos después, `13` peligros nunca iluminados y `23` excluidos por fecha dudosa).
- **Emparejamiento:** **Búsqueda de texto (*string matching* de topónimos)** en las descripciones de Wikipedia, generando solo **8.936 menciones totales** a lo largo de 164 años. En la ventana simple ±10 años (`w10`), solo **87 de los 128 faros tratados tienen alguna mención** (41 faros tienen 0 menciones), sumando apenas **551 menciones antes** y **450 después** (~3,9 pecios por faro en una década).
- **Modelo econométrico:** *Stacked Poisson event study* con efectos fijos de sitio y año calendario (128 *stacks*, 127 clusters).
- **Hallazgo metodológico CLAVE que Alejandro DEBE asimilar:**
  1. **Endogeneidad de localización (*Ashenfelter's Spike* / regresión a la media):** Las menciones de naufragios en un peligro **se disparan un +36,7 % (IC 95 %: +13,8 % a +64,2 %; coef = +0,313, SE = 0,094)** en los **5 años inmediatamente anteriores** al primer encendido del faro respecto al período t−20 a t−6. *Los faros no se asignan al azar: se construyen justo donde acaba de ocurrir una racha catastrófica de naufragios.*
  2. **Caída ingenua vs. Donut DiD:** Una comparación directa ±20 años arroja un **−20,7 %** (IC 95 %: −37,4 % a +0,4 %), y ±10 años un **−26,3 %**, pero casi toda esa caída es la disipación del pico previo (*regresión a la media*). Cuando Hotham excluye los 5 años previos (*donut DiD* contra t−20..t−6), el efecto post-encendido cae a **−12,0 % (IC 95 %: −30,9 % a +12,0 %; coef = −0,128, SE = 0,123)** — estadísticamente indistinguible de cero.

### 2.2 Por qué Hotham (2026) NO mata la oportunidad, sino que regala el mapa exacto para publicar un paper de liga mayor (*QJE* / *REStat* / *JEH* / *PNAS*)

Hotham (2026) es un *preprint* en Zenodo (no revisado por pares, en una sola región y basado en texto de Wikipedia) con **cinco grietas metodológicas y de datos masivas** que Alejandro puede resolver de raíz con GPUs y rigor econométrico de nivel UCL:

1. **Artefacto catastrófico de cobertura de Wikipedia:** En su propio `coverage_by_year.csv`, las entradas pasan de 200/año (1760s) a 3.844 en 1880 y **se desploman a 368/año entre 1895 y 1913** simplemente porque los editores de Wikipedia pasaron de crear 12 páginas mensuales a 1 página anual en 1891. Además, Wikipedia omite selectivamente embarrancamientos menores y no consigna sistemáticamente hora, visibilidad ni causa.
2. **Cero física espacial y cero coordenadas reales:** El *string matching* textual no sabe si el barco se hundió a 1 km o a 25 km, si estaba **dentro de la cuenca visual 3D del faro** o **oculto tras un cabo/islote en sombra topográfica**, ni cuál era el alcance óptico del faro (una hoguera de carbón de 5 millas náuticas vs. una lente Fresnel de 1er orden de 22 millas).
3. **Subpotencia estadística severa:** Con solo 128 faros tratados (87 activos en ±10 años) y SE = 0,123, su intervalo de confianza de −30,9 % a +12,0 % **no tiene potencia ni siquiera para rechazar una reducción real del 25–30 %**.
4. **Ausencia de denominador de tráfico (Compensación de riesgo / efecto Peltzman-Jevons):** Como probaron Bogart et al. (2020, *EHR*), la iluminación costera aumentó las velocidades y el volumen de navegación costera y nocturna. Si un nuevo faro **duplica el tráfico nocturno** que pasa pegado a un cabo y reduce a la mitad la tasa de naufragio por milla navegada, **el conteo bruto de naufragios (numerador) puede permanecer plano o bajar solo un 12 %** aunque el efecto causal en seguridad sea enorme.
5. **Ausencia del choque tecnológico exógeno (lentes de Fresnel):** Hotham solo analiza «primer encendido» (el evento más contaminado por el pico de desastres previos), ignorando las **olas centralizadas de actualización a lentes de Fresnel** sobre faros ya existentes.

### 2.3 Las 3 estrategias de identificación causal de nivel Top-5 que superan radicalmente el estado del arte

Combinando **registros oficiales primarios digitalizados con VLM/OCR** + **cuencas visuales 3D en DEM**, Alejandro dispone de una tríada de identificación que nadie en la literatura económica ha ejecutado:

1. **Estrategia A · Triple-Diferencia Física: Noche Despejada vs. Día / Niebla Densa (DDD):**
   - Los registros primarios oficiales del siglo XIX (*Board of Trade Abstracts of Shipping Casualties* 1854–1913, *US Life-Saving Service Annual Reports* 1876–1914 y *Statistique des naufrages* de Francia) registran explícitamente **hora/estado de luz (día vs. noche/oscuridad)**, **estado del tiempo (despejado vs. niebla espesa/temporal)** y **tipo de siniestro (varada/encallamiento contra rocas vs. colisión/vía de agua/incendio)**.
   - **Mecanismo físico puro:** Un faro óptico **solo puede prevenir varadas de noche y sin niebla densa** (salvo cuando se instala señal acústica de niebla, que además puede testearse como tratamiento separado). De día (o con niebla cerrada antes de los diafonos), la luz del faro es ópticamente inoperante, pero el **tráfico marítimo, las tormentas locales y el sesgo de reporte** en ese tramo costero son idénticos.
   - Estimando el modelo de Triple-Diferencia (*Antes/Después × Tramo Iluminado/Control × Varada Nocturna Despejada vs. Siniestro Diurno o con Niebla*), **se cancelan simultáneamente**: (a) el aumento endógeno del tráfico marítimo, (b) la deriva de cobertura administrativa y (c) los shocks climáticos locales.
2. **Estrategia B · Frontera de Sombra Óptica 3D en Copernicus DEM (Cuasi-experimento Geométrico / RDD Espacial):**
   - Dentro del radio nominal de 15–20 NM de un faro, los acantilados, promontorios e islotes proyectan **conos reales de sombra 3D** calculados exactamente sobre Copernicus DEM 30 m (con curvatura terrestre y refracción).
   - Comparar la evolución de naufragios nocturnos en sectores costeros adyacentes a idéntica distancia del faro —unos **visibles en línea de visión 3D** y otros **ocluidos topográficamente** (o que cruzan el horizonte geográfico/luminoso tras una ampliación de potencia)— proporciona un grupo de control microespacial dictado puramente por la geomorfología del relieve.
3. **Estrategia C · Shocks Exógenos de Modernización Óptica (Margen Intensivo: Lentes de Fresnel):**
   - En lugar de depender solo del primer encendido (sujeto al pico endógeno de +37 %), explotar los **programas nacionales centralizados de reconversión a lentes de Fresnel** sobre faros **ya construidos**: el *US Lighthouse Board* tras la reforma de 1852 (reconversión masiva de ~300+ faros estadounidenses entre 1852 y 1860), el plan de la *Commission des Phares* de Francia (1825–1850) y el *Plan General de Alumbrado Marítimo* de España (1847). El salto abrupto de intensidad luminosa (×5 a ×10 en candelas efectivas) y alcance (de ~9–11 NM a ~18–22 NM) depende de decisiones técnicas y presupuestarias nacionales, no de una racha de naufragios en un cabo concreto el año anterior.

---

## Bloque 3 · Auditoría Dura de Disponibilidad de Datos (Antes/Después Pre-1914)

Se verificaron en vivo las fuentes abiertas de faros y de naufragios para evitar la trampa habitual de asumir que las bases actuales sirven para un panel causal del siglo XIX.

### 3.1 Lado A · Año exacto de primer encendido y mejoras tecnológicas de faros (ss. XVIII–XX)

| Fuente | Volumen verificado en vivo | Cobertura temporal pre-1914 | Calidad y trampas reales |
|---|---|---|---|
| **Wikidata (`Q39715`)** | **10.092** total · **6.640** `P571` · **1.948** `P729` · **1.666** `P9597` (lente) | **3.543 faros** con fecha 1500–1913 (EE. UU. 807, Suecia 478, Reino Unido 292, Canadá 209, Noruega 141, Italia 138, España 137, Francia 124, Australia 100, Alemania 93, Japón 67) | **TRAMPA CRÍTICA:** `P571` (*inception*) suele registrar el año de la **torre actual reconstruida**, no el primer encendido del sitio (p. ej., Eddystone 1882 vs. 1698; Cape Hatteras 1870 vs. 1803; Fastnet 1904 vs. 1854). Usarlo sin auditoría desplaza t=0 décadas hacia delante y destruye el *event study*. |
| **LAN (Dunn & Álvarez-Palau 2020)** | **603** luces (Inglaterra y Gales) | **1514–1911** (completa, auditada por historiadores) | Oro puro para Reino Unido; incluye alcances desde 1831 y tipo organizativo. |
| **F-LAN (Litvine & Dunn 2021)** | **1.139** luces (Francia) | **1775–1929** (completa, auditada) | Oro puro para Francia; captura el programa Fresnel de 1825. |
| **Esteban-Oliver et al. (2024)** | Red histórica completa de España | **s. XVII – inicios s. XX** | Oro puro para España; captura el Plan de 1847. |
| **NGA *List of Lights* + USCG *Light List*** | >100.000 ATON activas | **0 %** (no contienen fecha de primer encendido) | Imprescindibles para geometría óptica actual y `structure`, pero inútiles por sí solas para cronología histórica. |
| **OSM (`man_made=lighthouse`)** | **15.485** objetos | Solo **1.078** con `start_date` (7,0 %) | Cobertura cronológica demasiado baja para inferencia causal. |

### 3.2 Lado B · Naufragios pre-1914 con año exacto y coordenadas (el gran cuello de botella)

**Conclusión brutalmente honesta:** **Ninguna base hidrográfica moderna abierta sirve por sí sola para inferencia causal del siglo XIX.**

| Base de datos de naufragios | Escala total | Cobertura pre-1914 real | Veredicto para inferencia causal 1800–1913 |
|---|---|---|---|
| **UKHO *Wrecks & Obstructions* (OGL v3.0 / EMODnet)** | **>94.000** pecios globales | **Muy deficiente y sesgada.** El fichero sistemático del UKHO comenzó el **1 de enero de 1913**. Predominan pecios de acero de WWI/WWII y obstrucciones modernas; muchos pecios anteriores a 1900 carecen de `DATE_LOSS` o muestran la fecha del primer levantamiento hidrográfico. | **NO USAR SOLA** para causalidad s. XIX. Excelente para la web moderna/capa batimétrica y para validación cruzada de coordenadas de pecios localizados. |
| **NOAA *Wrecks & Obstructions* (AWOIS + ENC)** | **~20.000** registros (EE. UU.; >10.000 legacy AWOIS) | Parcial; mezcla obstrucciones modernas, arrecifes artificiales y pecios históricos; muchos registros antiguos carecen de año exacto o posición verificada. *(Nota operativa: el servidor ArcGIS REST de NOAA devolvió 502 durante la consulta en vivo.)* | **Insuficiente sola**; útil como capa de geocodificación secundaria en EE. UU. |
| **Patrimonio nacional europeo y australiano:** Historic England (NRHE), Canmore (Escocia), Coflein (Gales), *UnPath'd Waters* (consorcio AHRC UK, 224 GB en Zenodo/ADS), Irish Wreck Inventory, **AUCHD** (Australia, **>8.000** sitios, muy fuerte en s. XIX), **MaSS** (Países Bajos, ~1.600 pecios holandeses en ultramar) | Decenas de miles de fichas documentales + pecios físicos | **Alta en Reino Unido, Irlanda y Australia**, pero dividida entre *pecios físicos* (con coordenadas en fondo marino) y *pérdidas documentales* (solo con descripción textual de lugar: *"off Lizard Point"*). | **Muy útil como fuente complementaria** y para validar geocodificación de costas británicas y australianas. |
| **Wikidata (`Q852190`) / Wikipedia *Lists of Shipwrecks*** | ~193.562 entradas textuales en Wikipedia (1750–1913) | Sesgo editorial severo (caída del 90 % tras 1891 en Wikipedia); sin coordenadas ni atributos de visibilidad/hora. | **Descartable como fuente principal** (ya explotada por Hotham 2026 con las limitaciones vistas). |

### 3.3 LA CLAVE DE LAS GPUs: Archivos primarios escaneados del siglo XIX listos para VLM/OCR masivo

Aquí es donde **Modal + el clúster GPU de UCL CS** convierten un problema bloqueado en una **ventaja competitiva histórica irreplicable**. Existen colecciones completas de registros oficiales del siglo XIX, en **Dominio Público** (o accesibles vía bibliotecas universitarias como UCL), **ya escaneadas como imágenes/PDF pero NUNCA convertidas en bases de datos tabulares limpias y geocodificadas**:

| Archivo primario escaneado (s. XIX) | Período | Dónde está digitalizado (verificado en vivo) | Variables de oro que contiene (ausentes en Wikipedia/UKHO) | Uso exacto en el proyecto |
|---|---|---|---|---|
| **1. *Abstracts of the Returns made to the Board of Trade of Shipping Casualties* + *Wreck Charts* (Reino Unido)** | **1854–1914** (anual) | HathiTrust, Internet Archive, Google Books y *House of Commons Parliamentary Papers* (ProQuest — acceso estándar en bibliotecas como **UCL**). | Fecha exacta, buque, tonelaje, **día vs. noche/oscuridad**, **viento y niebla/visibilidad**, **causa (varada vs. colisión vs. vía de agua)**, lugar exacto, vidas perdidas y mapas anuales de pecios. | **Columna vertebral UK** para el diseño Triple-Diferencia Noche/Día y Niebla. |
| **2. *Annual Report of the Operations of the U.S. Life-Saving Service* (EE. UU.)** | **1876–1914** (39 vols. anuales) | **Dominio Público:** HathiTrust (colección completa indexada vía UPenn Online Books) + Internet Archive (**16+ volúmenes** verificados en vivo). | Tablas estandarizadas: fecha, **estación y localidad exacta**, buque, nacionalidad, **naturaleza y causa del siniestro**, valor de buque/carga y vidas salvadas/perdidas. | **Columna vertebral EE. UU.** para replicación transatlántica independiente. |
| **3. *Annual Report of the U.S. Light-House Board* + *List of Light-Houses...* (EE. UU.)** | **1852–1910** (anual) | **Dominio Público:** HathiTrust (serie completa 1852–1910) + Internet Archive (**14+ volúmenes** verificados en vivo) + Google Books. | Fecha exacta de construcción, **año exacto de instalación/cambio de cada lente Fresnel por orden (1.º a 6.º)**, altura focal, alcance, costes anuales y señales de niebla. | **Tratamiento exacto EE. UU.** (primer encendido + shock exógeno Fresnel 1852–1860). |
| **4. *Statistique des naufrages et autres accidents de mer* (Francia — *Revue maritime* y *Annales du sauvetage maritime*)** | **1860–1914** (anual) | **Dominio Público:** Gallica (BnF) *(nota técnica: la API SRU devolvió 403 a peticiones genéricas; descarga respetuosa vía IIIF/enlaces de colección o acceso investigador BnF)*. | Siniestros detallados en costas francesas por fecha, localidad, tiempo/niebla, causa y pérdidas. Se cruza directo con **F-LAN (1.139 luces francesas)** y con los *États des phares* de Internet Archive (**51 volúmenes** verificados en vivo). | **Tercer país europeo** para panel multipaís (UK + EE. UU. + Francia). |
| **5. *Admiralty List of Lights* (Imperio Británico y Mundial) + *Lloyd's Register / Lloyd's List*** | **1830–1914** | Internet Archive (**8 vols.** Admiralty + **317 ítems** Lloyd's verificados en vivo), HathiTrust, LRF Heritage Centre (1764–2000 gratis online) y British Newspaper Archive / Gale (acceso UCL). | Serie temporal mundial de luces activas, alturas focales, alcances históricos y pérdidas marítimas globales. | Expansión del panel global de faros históricos y validación de *year_first_lit*. |
| **6. *Plan General de Alumbrado Marítimo* (1847, 1858) y *Libros de Faros* (España)** | **1847–1914** | Biblioteca Digital Hispánica (BNE) y Biblioteca Virtual del Patrimonio Bibliográfico (PDFs libres) + base Esteban-Oliver et al. (2024). | Orden Fresnel, altura, alcance y cronología exacta de la red española de faros. | Cobertura ibérica patrimonial y extensión del panel europeo. |

**Economía real del VLM/OCR masivo en GPUs (benchmarks verificados 2025–2026):**
- Modelos de vanguardia open-weights: **olmOCR 2** (basado en Qwen2.5-VL-7B, AllenAI), **Qwen2.5-VL-7B / 72B** y **DeepSeek-OCR**, ejecutados con `vLLM` en batching sobre páginas escaneadas a 200–300 DPI.
- Precios verificados en **Modal** (facturación al segundo): **NVIDIA H100 SXM5 (80 GB) ≈ $3,95–$4,29/h**; **NVIDIA L40S (48 GB) ≈ $1,95–$1,99/h**; **NVIDIA A10G (24 GB) ≈ $0,99/h**.
- Rendimiento empírico en tablas históricas densas: ~1–2 páginas/s en L40S y ~2–3 páginas/s en H100 → **~1.600–1.800 páginas por dólar**.
- **Coste total de crear la mayor base histórica digitalizada de siniestros marítimos y faros del siglo XIX (50.000–100.000 páginas escaneadas):** apenas **$30–$60 en Modal** — o **£0 en el clúster GPU de UCL CS** en menos de 48 horas repartido en 4 GPUs. *(Nota clave: el cuello de botella real no es el cómputo GPU, sino la normalización de topónimos marítimos históricos y la geocodificación hacia coordenadas costeras verificadas mediante un gazetteer náutico + LLM + revisión de casos ambiguos.)*

---

## Bloque 4 · Auditoría Brutalmente Honesta de Computer Vision sobre >20.000 Fotos de Faros (Wikimedia Commons)

### 4.1 Tamaño real del corpus fotográfico (verificado en vivo)
- Búsqueda directa de archivos (`namespace=6`) para `"lighthouse"` en Wikimedia Commons: **129.000+ ficheros**.
- Muestra aleatoria en vivo de 45 categorías de Commons enlazadas desde Wikidata (`P373`): **media = 42,8 archivos/faro, mediana = 18, máximo = 346**. Extrapolado a las **4.140 categorías `P373`** en Wikidata: **~177.000 imágenes** (más **5.585 imágenes principales `P18`**).
- **Realidad del ruido:** Esas ~43 fotos por faro incluyen placas conmemorativas, escaleras interiores, retratos de fareros, dibujos antiguos, mapas, selfies de turistas y niebla cerrada. El primer problema de CV **no es clasificar arquitectura, sino filtrar basura**.

### 4.2 Respuesta honesta a las 3 preguntas exactas de Alejandro

#### (a) ¿Es una locura de difícil o es asumible con GPUs en 2025–2026?
**Es 100 % asumible, rápido y extraordinariamente barato.** No requiere entrenar redes convolucionales desde cero ni anotar manualmente decenas de miles de etiquetas. Con el stack 2025–2026 en GPUs (Modal / UCL CS), el pipeline en 3 etapas se ejecuta en una tarde:

1. **Etapa 1 — Triaje de calidad y embeddings visuales (~150.000 imágenes):**
   - **SigLIP 2 (So400M / NaFlex, Google 2025)** en modo *zero-shot* clasifica cada imagen en `{exterior_full_tower, lantern_closeup, interior_stairs, plaque_or_sign, map_or_diagram, historic_bw_photo, keeper_portrait, obstructed_or_blurry}` y puntúa encuadre y nitidez para elegir las **1–3 mejores fotos exteriores diurnas** por faro.
   - **DINOv2-Large (Meta)** extrae embeddings densos de geometría y textura para deduplicación y búsqueda de «faros arquitectónicamente gemelos».
   - *Cómputo real:* 100–200 img/s en una L40S/H100 → **150.000 imágenes en ~15–25 minutos (<$1,50 en Modal)**.
2. **Etapa 2 — Extracción estructurada JSON con VLM (~20.000–25.000 fotos hero seleccionadas):**
   - **Qwen2.5-VL-7B / 72B** (o **InternVL2.5 / InternVL3**) con salida JSON restringida (`guided decoding` vía vLLM) extrae: forma geométrica de la torre (cilíndrica, cónica, octogonal, cuadrada, esquelética, *caisson/sparkplug*, *screw-pile*, casa-faro), color base, patrón *daymark* (liso, bandas horizontales, franjas verticales, espiral/barber-pole, damero, rombos), material dominante (granito/sillería, ladrillo, hierro fundido, hormigón, madera, acero), estilo de linterna/cúpula, emplazamiento geomorfológico (escollo marino batido por olas, acantilado, playa/barra arenosa, espigón portuario) y estado de conservación (activo cuidado, degradado, ruina).
   - *Cómputo real:* ~5–15 img/s en H100 → **25.000 imágenes en ~30–80 minutos (~$3–$6 en Modal; gratis en UCL CS)**.
3. **Etapa 3 — Segmentación de silueta (opcional para UX 1:1) y validación estadística:**
   - **Grounded-SAM 2** recorta la silueta exacta de la torre para el comparador arquitectónico a escala 1:1.
   - **Validación obligatoria para rigor científico:** Auditar manualmente una muestra estratificada de **500 faros** (por región y época) para reportar matriz de confusión, precisión y F1 por atributo (y calibrar confianza: p. ej., fotos en blanco y negro jamás deben inferir color).

#### (b) ¿Esos datos YA existen estructurados en NGA, OSM, Wikidata o USCG, o realmente faltan/están rotos?

Aquí hay que ser **quirúrgicamente honestos** porque hay **dos mitades opuestas de la verdad**:

1. **En Wikidata y OpenStreetMap: FALTAN CASI POR COMPLETO (verificado en vivo).**
   - En **OSM** (`man_made=lighthouse` = 15.485): `seamark:landmark:colour_pattern` solo aparece **334 veces en todo el planeta**; `seamark:landmark:shape` = **0**; `seamark:landmark:colour` = **1.039** (en todos los tipos de hitos, no solo faros).
   - En **Wikidata** (`Q39715` = 10.092): solo **2.544** (25,2 %) tienen color (`P462`), **1.799** (17,8 %) material (`P186`), **248** (2,5 %) forma (`P1419`) y **108** (1,1 %) estilo arquitectónico (`P149`).
2. **PERO en NGA (*List of Lights*, Columna 7 `structure`) y USCG (*Light List*, `Structure`): los *daymarks* básicos de los faros ACTIVOS SÍ EXISTEN en texto libre semieestructurado.**
   - Ejemplo real verificado de NGA Columna 7: `"White round tower, black diagonal stripes; 138."` (Faro de Contis-les-Bains).
   - **Consecuencia práctica brutal:** Para obtener color, patrón de rayas, forma básica y altura de la torre de los faros **activos** en NGA/USCG, **un parser LLM de texto sobre la columna `structure` es 100 veces más barato, más rápido y más fiable que CV sobre fotos de turistas** (una foto a contraluz, al atardecer o en blanco y negro confunde a cualquier VLM; la descripción oficial hidrográfica no).
   - **Dónde CV sobre fotos SÍ cubre un hueco real que NGA/USCG no tienen:**
     - **Faros históricos desactivados/patrimoniales** (ausentes de NGA/USCG).
     - **Material constructivo fino y escuela arquitectónica** (NGA dice `"White round tower"` sin distinguir si es granito entrelazado tipo Smeaton, ladrillo decimonónico, hierro fundido prefabricado británico/francés u hormigón brutalista).
     - **Entorno geomorfológico real y estado de conservación** (acantilado erosionado vs. roca aislada vs. ruina abandonada).
     - **Auditoría cruzada y curación del museo:** detectar discrepancias entre NGA y la realidad actual, elegir la mejor foto hero de cada faro y calcular similitud visual DINOv2.

#### (c) ¿Tiene utilidad científica real o es principalmente una curiosidad chula de UX?

**Respuesta sin humo:**
- **Como paper independiente de CV/ML:** Clasificar colores y rayas de faros con Qwen2.5-VL **NO es un paper científico fuerte**. Un revisor diría con razón que es aplicar un VLM comercial/abierto a fotos de Commons sin innovación algorítmica ni descubrimiento científico de peso.
- **Como experiencia de usuario (UX de nivel museo):** Es un **multiplicador brutal y viral**. Convierte el atlas en el heredero natural de *la web de las banderas* de Alejandro: explorar el planeta por «libreas marítimas» (rayas espirales tipo Cape Hatteras, bandas rojas y blancas, dameros, torres de granito desnudo), filtrar por forma/material y pulsar «Ver faros gemelos en el mundo» con DINOv2.
- **Como capa científica auxiliar (cuando se cruza con historia, física o teledetección):** Aporta **3 usos científicos legítimos** dentro del dataset de *Scientific Data* y análisis secundarios:
  1. **Geografía de la difusión tecnológica e ingeniería imperial (s. XIX):** Mapear cómo tipologías estandarizadas (torres prefabricadas de hierro fundido de Chance Brothers / Barbier, Bénard & Turenne, torres *wave-swept* de sillería, *screw-pile* en EE. UU.) se difundieron por imperios coloniales y escuelas nacionales de ingeniería.
  2. **Ciencia de señalización visual diurna (*daymark conspicuity*):** Contrastar cuantitativamente el patrón y color pintado de la torre contra el fondo costero (acantilado claro vs. vegetación oscura vs. cielo) para estudiar criterios históricos de contraste visual diurno.
  3. **Base visual de patrimonio amenazado:** Combinada con teledetección satelital (Sentinel-2 / DEM), permite caracterizar tipologías estructurales más vulnerables a oleaje extremo y retroceso de acantilados.

---

## Bloque 5 · Dónde SÍ Aporta un Salto Bestial Tener GPUs (Modal + Clúster UCL CS)

Si el objetivo es que las GPUs generen un **foso científico y de ingeniería (*moat*) que nadie con un portátil pueda replicar**, el cómputo debe concentrarse en estos **4 pilares ordenados por retorno científico/producto**:

### Pilar 1 (ROI Científico #1 — Irreplicable): VLM/OCR Masivo de Archivos Náuticos Primarios del Siglo XIX
- **Qué hace:** Convierte ~50.000–100.000 páginas escaneadas de *Board of Trade Abstracts of Shipping Casualties* (1854–1914), *US Life-Saving Service Annual Reports* (1876–1914), *US Light-House Board Reports* (1852–1910), *Admiralty List of Lights* y *Statistique des naufrages* (Gallica) en tablas estructuradas y verificadas con día/noche, niebla, causa, tonelaje, lugar y año exacto de lentes Fresnel.
- **Stack GPU:** `olmOCR 2` / `Qwen2.5-VL-7B` en vLLM + validación automática de sumas marginales de las tablas históricas (los informes del s. XIX incluyen subtotales por distrito/mes/causa — ¡un **oráculo de verificación automática de OCR** casi perfecto!).
- **Coste y tiempo:** ~$30–$60 en Modal (L40S/H100) o **£0 en 24–48 h en el clúster UCL CS**.
- **Salto cualitativo:** Construye un activo empírico inédito a nivel mundial que resuelve de raíz el problema de UKHO (1913) y de Wikipedia (Hotham 2026).

### Pilar 2 (ROI Científico + Web WOW #1): Motor GPU de Cuencas Visuales 3D Globales + Física Óptica Real
- **Qué hace:** Sustituye los círculos planos falsos de `mapped.earth`, `lighthousemap` y Muñoz Guerrero (2026) por **cuencas visuales 3D reales** para los **~20.000 faros del planeta**.
- **Física rigurosa implementada en GPU:**
  1. **Relieve real 3D:** Copernicus DEM GLO-30 (30 m, abierto a escala global) con corrección por curvatura terrestre y refracción atmosférica estándar (*k* ≈ 0,13 → radio terrestre efectivo *R*_eff = *R*_Tierra / (1 − *k*) ≈ 7.323 km; alcance geográfico *d*_geo ≈ 2,08 × (√*h*_faro + √*h*_puente) millas náuticas con alturas en metros).
  2. **Oclusión topográfica exacta (*ray-marching* radial):** Lanzar 720–1.440 rayos azimutales por faro hasta su alcance máximo (~35–45 km → ~1.200–1.500 pasos de 30 m por rayo) detectando cada cabo, acantilado e islote que proyecta sombra real sobre el mar.
  3. **Recorte sectorial IALA + Alcance Luminoso (Ley de Allard y Blondel-Rey):** Intersecar la cuenca geográfica con los arcos de sectores coloreados (blanco/rojo/verde) y calcular el alcance luminoso resolviendo *E*_t = (*I*_eff · *T*^*d*) / *d*², donde la transmisividad atmosférica *T* = 0,05^(1/*V*) varía con la visibilidad meteorológica *V* (climatología real de niebla/visibilidad de ERA5/ICOADS y deslizador interactivo en la web).
- **Cómputo real en GPU (CuPy / PyTorch CUDA / Triton):** 20.000 faros × 720 rayos × 1.300 pasos ≈ 1,87 × 10¹⁰ evaluaciones de elevación. En una H100/L40S (o una RTX/A100 de UCL), el cálculo entero tarda **<15 minutos de GPU (<$2 en Modal)** (el tiempo real lo marca la lectura secuencial de teselas COG de Copernicus DEM desde S3/R2).
- **Doble valor explosivo:** (a) Alimenta el **cuasi-experimento de Frontera de Sombra 3D** del paper causal, y (b) genera polígonos vectoriales precalculados (PMTiles/FlatGeobuf) que permiten renderizar en WebGL haces de luz recortados contra el relieve real de cualquier costa del mundo a 60 FPS.

### Pilar 3 (ROI Climático / Prensa Global / Puente con *FireScope 3D*): Atlas Satelital de Riesgo de Erosión Costera y Acantilados en Faros Históricos
- **Qué hace:** Los faros históricos son literalmente **centinelas geodésicos fijos** construidos hace 100–200 años al borde de los cabos y acantilados más expuestos del planeta (Rubjerg Knude, Cape Hatteras, Belle Tout, Gay Head, Happisburgh, Orfordness, Montauk Point). Nadie ha cuantificado sistemáticamente **qué porcentaje del patrimonio mundial de faros históricos está amenazado por erosión costera, desplome de acantilados y subida del nivel del mar**.
- **Stack GPU / Teledetección:**
  - Series temporales **Sentinel-2 (2016–2026)** y **Landsat (1984–2026)** con extracción de línea de costa subpíxel (tipo *CoastSat* / segmentación U-Net/SegFormer en GPU) + distancia exacta faro-borde en **ESA WorldCover 10 m** y ortofotos abiertas (IGN España PNOA, NAIP EE. UU., OS UK).
  - Pendiente y altura de acantilado desde **Copernicus DEM 30 m** (y LiDAR nacional abierto donde exista: EA UK, USGS 3DEP, IGN España).
  - Exposición a energía de oleaje extremo (**ERA5**) y proyecciones de subida del nivel del mar (**IPCC AR6**).
- **Impacto:** Puede generar tanto una **capa estrella del dataset (*Scientific Data*)**, como un **segundo artículo de alto impacto climático/patrimonial** (*Communications Earth & Environment*, *npj Heritage Science*, *Global Environmental Change*) y una sección editorial irresistible en la web: **«Faros al Borde del Abismo»**.

### Pilar 4 (ROI Econométrico / Estadístico UCL): Inferencia Causal Pesada y Bootstrapping Espacial en GPU
- **Qué hace:** El panel causal final sobre cuadrículas marítimas costeras (p. ej., 50.000–100.000 celdas costeras × 80–100 años × 2 estados día/noche = 8–20 millones de observaciones) con matrices dispersas de visibilidad 3D cambiantes en el tiempo (por nuevas torres y actualizaciones Fresnel), estimación *stacked Poisson PPML* / Callaway-Sant'Anna / Sun-Abraham, errores estándar espaciales **Conley HAC** a múltiples radios y **pruebas de inferencia por aleatorización espacial (*spatial randomization inference*, 1.000–5.000 permutaciones de fechas y emplazamientos)** se beneficia enormemente de aceleración GPU (PyTorch / JAX / CuPy) en el clúster de UCL CS.

---

## Bloque 6 · Hoja de Ruta de Triple Salida y Pruebas de Validación Rápidas

### 6.1 Comparativa directa: por qué *PharosAtlas* supera en otra liga a `mapped.earth`

| Dimensión | `mapped.earth` (Aaron Becker) | `geodienst/lighthousemap` | **PharosAtlas (Propuesta de Alejandro)** |
|---|---|---|---|
| **Naturaleza del producto** | Póster/visualización artística nocturna | Mapa Leaflet de etiquetas OSM | **Museo interactivo global + laboratorio físico + dossier causal/patrimonial** |
| **Cobertura y curación** | ~76.000 puntos NGA/NOAA sin separar boyas de faros históricos | Solo voluntarios OSM (desértico fuera de Europa Occidental) | **~20.000–25.000 faros canónicos deduplicados** (NGA + USCG + OSM + Wikidata + archivos nacionales) + filtro opcional de boyas |
| **Física óptica y relieve** | Círculos planos sintéticos (ignoran montañas, cabos e islotes) | Círculos planos en Leaflet | **Cuencas visuales 3D reales en Copernicus DEM 30 m** + curvatura + refracción + arcos sectoriales IALA + **deslizador de niebla real (Ley de Allard)** |
| **Audio y sensorialidad** | Sin sonido | Sin sonido | **Sintetizador Web Audio de señales de niebla** (diafono, nautófono, campana, código Morse racon) |
| **Enciclopedia visual y arquitectura** | Metadatos mínimos de carta | Solo secuencia de luz | **Galería «Banderas del Mar»** por librea/rayas/material (LLM + VLM), búsqueda de **faros gemelos con DINOv2**, comparador de siluetas 1:1 y **laboratorio 3D interactivo de lentes de Fresnel** |
| **Historia, naufragios y ciencia** | Ninguna | Ninguna | **Línea temporal forense antes/después** con explicación estadística honesta del sesgo de localización (*Ashenfelter's spike*), cruce con pecios históricos y **radar global de erosión costera Sentinel-2** |
| **Valor académico abierto** | Ninguno | Ninguno | **Dataset DOI en *Scientific Data* / *ESSD* + Paper causal + código reproducible** |

### 6.2 Plan Maestro de Triple Salida (Secuencia de 6–9 meses con hitos publicables tempranos)

1. **Salida 1 (Meses 1–3) · Dataset Citable (*Nature Scientific Data* / *ESSD*): `PharosGlobal v1.0`**
   - Fusión multirregistro (NGA + USCG + OSM + Wikidata + ARLHS + LAN + F-LAN + España + USLHS) → ~20.000–25.000 faros.
   - Parser LLM de `structure` + pipeline CV (SigLIP 2 + DINOv2 + Qwen2.5-VL) sobre Commons + auditoría manual de 500 faros.
   - Motor GPU de **cuencas visuales 3D en Copernicus DEM 30 m** (exportado como GeoParquet + PMTiles + GeoJSON).
   - Métricas de exposición costera y erosión de acantilados (Sentinel-2 + DEM + ERA5).
   - *Beneficio estratégico:* Genera ya una publicación citable sólida en revista Nature Portfolio / Copernicus y deja el backend 100 % listo para la web.

2. **Salida 2 (Meses 2–4, en paralelo) · Web de Nivel Museo: *PharosAtlas***
   - Lanzamiento público (Hacker News, r/dataisbeautiful, prensa cultural/científica, comunidad náutica y de patrimonio) apoyado en los datos y polígonos 3D ya generados en la Salida 1.
   - MVP museístico impecable: globo/mapa nocturno WebGL con haces reales recortados por DEM a 60 FPS, deslizador de niebla Allard, fichas enciclopédicas con fotos curadas por SigLIP 2, explorador visual por *daymarks* + gemelos DINOv2, laboratorio de lentes Fresnel y sección «Faros en Peligro de Erosión».

3. **Salida 3 (Meses 4–9) · Paper Científico Estrella (Economía / Historia Económica / Ciencia General):**
   - *Título de trabajo:* **"Illuminating the Sea: 3D Optical Physics, Primary Casualty Archives, and the Causal Impact of Lighthouses and Fresnel Optics on Maritime Safety (1825–1913)"**.
   - **Revistas objetivo:** *Quarterly Journal of Economics* / *Review of Economics and Statistics* / *Journal of Economic History* / *PNAS* (si se integra fuertemente la física óptica 3D + red multipaís).
   - **Paquete empírico:** Digitalización VLM/OCR en GPU de *Board of Trade Shipping Casualties* (UK, 1854–1913) + *US Life-Saving Service* (1876–1914) + *US Light-House Board* (1852–1910) + *Statistique des naufrages* (Francia, 1860–1913), emparejados con LAN + F-LAN + red histórica EE. UU.
   - **Diseño causal irrebatible:** (i) Triple-Diferencia **Noche Despejada vs. Día/Niebla**, (ii) cuasi-experimento de **Frontera de Sombra Óptica 3D en DEM**, (iii) shock exógeno de **reconversión nacional a lentes de Fresnel** (1852 EE. UU. / 1825 Francia), y (iv) replicación directa y superación transparente de Hotham (2026) mostrando exactamente por qué las listas de Wikipedia y el *string matching* atenuaban el efecto real.

---

### 6.3 Cuatro Pruebas de Validación Rápidas (Sprint Go/No-Go de 72 horas antes de comprometer 6 meses)

Antes de escalar a todo el planeta o a 100.000 páginas escaneadas, ejecutar estos **4 experimentos baratos y decisivos** en 3 días:

1. **Prueba 1 — Piloto VLM/OCR de registros primarios del s. XIX (Día 1 · 4 h · <$2 en Modal o UCL):**
   - Descargar 1 volumen de *Board of Trade Abstracts of Shipping Casualties* (p. ej., 1880), 1 volumen de *US Life-Saving Service Annual Report* (p. ej., 1885, `annualreportope02servgoog` en IA) y 1 volumen de *US Light-House Board* (1855/1860).
   - Procesar 100 páginas tabulares con `olmOCR 2` / `Qwen2.5-VL-7B` y medir: (a) tasa de exactitud de celdas validada contra las sumas marginales impresas del propio informe (umbral Go: **>95 %**), (b) porcentaje exacto de siniestros con **hora/oscuridad + niebla/tiempo + causa + toponimia geocodificable** (umbral Go: **>75 %**).
2. **Prueba 2 — Kernel GPU de Cuenca Visual 3D en Copernicus DEM (Día 1–2 · 4 h · <$1):**
   - Implementar un prototipo en CuPy/PyTorch de *ray-marching* radial 3D con curvatura + refracción sobre **100 faros piloto** (Cornualles + Bretaña + Galicia) usando Copernicus DEM 30 m.
   - Verificar tiempo por faro (<50 ms/faro), coherencia física contra los sectores reales publicados por NGA/OSM, y comprobar cuánta superficie costera dentro de 15 NM cae realmente en **zonas de sombra topográfica 3D** (valida la viabilidad de la Estrategia B).
3. **Prueba 3 — Resolución de entidades y auditoría de «Primer Encendido» (Día 2 · 4 h):**
   - Cruzar NGA + OSM `man_made=lighthouse` + Wikidata `Q39715` + Dunn LAN (603) + Litvine F-LAN (1.139) en el corredor Canal de la Mancha + Atlántico Ibérico.
   - Medir: (a) precisión/recall del clasificador «faro real vs. boya», y (b) **tasa de error de Wikidata `P571` frente al año real de primer encendido** de LAN/F-LAN (esta sola cifra ya es un resultado metodológico publicable).
4. **Prueba 4 — Test A/B de CV vs. Parser LLM de texto NGA (Día 3 · 4 h · <$1):**
   - Tomar 500 faros que tengan tanto foto en Wikimedia Commons como descripción `structure` en NGA/USCG.
   - Comparar los atributos extraídos por (i) LLM sobre texto NGA vs. (ii) SigLIP 2 triage + Qwen2.5-VL sobre foto de Commons frente a 100 etiquetas auditadas a mano.
   - *Resultado esperado:* Confirmar empíricamente la arquitectura óptima híbrida (**LLM sobre texto para librea/forma base en faros activos + VLM sobre fotos para triaje, material fino, estilo arquitectónico, entorno y faros históricos desactivados**).

---

## Bibliografía y Fuentes Primarias Verificadas

1. **Bertrand, É. (2006).** The Coasean analysis of lighthouse financing: myths and realities. *Cambridge Journal of Economics*, 30(3), 389–402. DOI: `10.1093/cje/bei068`.
2. **Bogart, D., Dunn, O. B., Álvarez-Palau, E. J., & Shaw-Taylor, L. (2020).** Speedier delivery: coastal shipping times and speeds during the Age of Sail. *The Economic History Review*, 74(1), 87–115. DOI: `10.1111/ehr.13004`.
3. **Bogart, D., Dunn, O. B., Álvarez-Palau, E. J., & Shaw-Taylor, L. (2021/2022).** Organizations and efficiency in public services: The case of English lighthouses revisited. *Economic Inquiry*, 60(2), 975–994. DOI: `10.1111/ecin.13060`.
4. **Callais, J. T., & Geloso, V. J. (2023).** The political economy of lighthouses in antebellum America. *European Economic Review*, 154, 104425. DOI: `10.1016/j.euroecorev.2023.104425`.
5. **Candela, R. A., & Geloso, V. J. (2019).** Coase and transaction costs reconsidered: the case of the English lighthouse system. *European Journal of Law and Economics*, 48, 331–349. DOI: `10.1007/s10657-019-09635-4`.
6. **Carnis, L. (2013).** The provision of lighthouses services: a political economy perspective. *Public Choice*, 157, 51–56. DOI: `10.1007/s11127-012-9951-y`.
7. **Chia, K. L. (2026).** Lighthouse Construction and China's Foreign Trade in the late 19th Century. *SocArXiv Preprint*. DOI: `10.31235/osf.io/9h5mw_v1`.
8. **Coase, R. H. (1974).** The Lighthouse in Economics. *Journal of Law and Economics*, 17(2), 357–376.
9. **Dunn, O. B., & Álvarez-Palau, E. J. (2020).** Dataset for historical lighthouses and light aids to navigation (LAN). England and Wales, 1514–1911. *Data in Brief*, 31, 105991. DOI: `10.1016/j.dib.2020.105991`.
10. **Elvidge, C. D., Ghosh, T., Chatterjee, N., Zhizhin, M., Sutton, P. C., & Bazilian, M. (2025).** A comprehensive global mapping of offshore lighting. *Earth System Science Data*, 17, 579–594. DOI: `10.5194/essd-17-579-2025`.
11. **Esteban-Oliver, G., Álvarez-Palau, E. J., & Martí-Henneberg, J. (2024).** Infraestructuras para la navegación en la España moderna y liberal: puertos, faros, canales y ríos navegables. *Investigaciones de Historia Económica*. DOI: `10.33231/j.ihe.2024.05.001`.
12. **Gao, F., Lü, W., Zhang, F., & Gan, L. (2025).** Machine-learning-enhanced parallelization of the R3 viewshed algorithm on graphic processing units. *International Journal of Geographical Information Science*. DOI: `10.1080/13658816.2025.2578421`.
13. **Geloso, V. J. (2026).** The takeover of public goods provision: Lighthouses in the Early American Republic. *Journal of Comparative Economics*. DOI: `10.1016/j.jce.2026.02.003`.
14. **Hotham, T. (2026, oct. 26).** Did Lighthouses Work? Shipwreck Records before and after First Lighting on the British and Irish Coasts, 1750 to 1913. *Zenodo Preprint & Dataset*. DOI: `10.5281/zenodo.23674178` (concepto `10.5281/zenodo.23674177`).
15. **Hotham, T. (2026, nov. 11).** Lighthouses of the World: Where They Stand, When They Were Built, the Oldest and the Tallest. *Zenodo Preprint & Dataset*. DOI: `10.5281/zenodo.24134208`.
16. **Hotham, T. (2026, nov. 27).** Ship collisions and the dark of the moon, 1753–1913: a count from the shipwreck lists. *Zenodo Preprint*. DOI: `10.5281/zenodo.24586179`.
17. **Levitt, T. (2020).** When Lighthouses became Public Goods: The Role of Technological Change. *Technology and Culture*, 61(1), 144–172. DOI: `10.1353/tech.2020.0035`.
18. **Lindberg, E. (2015).** The Swedish lighthouse system 1650–1890: private versus public provision of public goods. *European Review of Economic History*, 19(4), 454–468.
19. **Litvine, A. D., & Dunn, O. B. (2021).** Data set for French historical light aids to navigation (F-LAN) covering the period 1775–1929. *Data in Brief*, 35, 106980. DOI: `10.1016/j.dib.2021.106980`.
20. **Muñoz Guerrero, L. E. (2026, oct. 17).** Greedy Approximation and Exact Optimisation of Historical Lighthouse Coverage in England, Wales and France. *Zenodo Preprint*. DOI: `10.5281/zenodo.23435442`.
21. **Taylor, J. (2001).** Private Property, Public Interest, and the Role of the State in Nineteenth-Century Britain: The Case of the Lighthouses. *The Historical Journal*, 44(3), 749–771. DOI: `10.1017/s0018246x01001832`.
22. **Xiao, T., Deng, J., Wen, C., & Gu, Q. (2024).** Parallel algorithm for multi-viewpoint viewshed analysis on the GPU grounded in target cluster segmentation. *International Journal of Digital Earth*, 17(1). DOI: `10.1080/17538947.2024.2308707`.
