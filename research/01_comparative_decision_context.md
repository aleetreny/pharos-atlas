# Síntesis Maestra Comparativa: Naufragios vs. Faros (Literatura, Datasets Citables, ML/GPUs, Papers y Web de Museo)

**Informes completos auditados en paralelo (diciembre 2026):**
- **Track B (Faros — en este repo):** [00_literature_causal_and_cv_audit.md](00_literature_causal_and_cv_audit.md)
- **Track A (Naufragios — repo hermano `wreck-atlas`):** `../wreck-atlas/research/00_literature_and_ml_audit.md`

---

## 1. Los 4 Hallazgos Sorpresa (Verificados en Vivo) que Cambian el Tablero

1. **La oleada reciente de Tristan Hotham (oct–nov 2026, Zenodo) tocó ambos temas, pero dejó abierta toda la liga científica:**
   - *Did Lighthouses Work?* (26 oct 2026, `10.5281/zenodo.23674178`): parseó 193.562 entradas de Wikipedia (1750–1913) e hizo *string matching* sobre 179 peligros británicos/irlandeses. Descubrió un **pico pre-tratamiento del +36,7 %** en los 5 años anteriores al encendido (endogeneidad: los faros se ponen justo tras rachas de tragedias) y un efecto *donut DiD* no significativo (**−12,0 %**, IC 95 %: −30,9 % a +12,0 %). No usa registros primarios, ni coordenadas, ni cuencas 3D, ni distingue día/noche/niebla.
   - *Shipwrecks of the World* (31 oct 2026, `10.5281/zenodo.23850289`): 52.124 pecios geolocalizados (61 % en Reino Unido, 45 % solo Escocia), **omitiendo por completo** UKHO OGL (67.391–94.000+), EMODnet Heritage (7.073), NOAA ENC, OXREP (1.818), MaSS, AUCHD, INFOMAR, deduplicación probabilística (`Splink`) y extracción NLP.
   - *Lighthouses of the World* (11 nov 2026, `10.5281/zenodo.24134208`): solo Wikidata (9.770 con coord.; **26 % concentrado en Suecia** por carga masiva), sin NGA, USCG, OSM, lentes Fresnel ni cuencas 3D.
   - *Lectura estratégica:* Ninguno es paper revisado por pares; al contrario, **validan el interés y sirven como *baseline* exacto al que demoler metodológicamente**.

2. **Trampa crítica descubierta en datos pre-1914 para Faros:**
   - El catálogo abierto de **UKHO OGL (94.000+ pecios)** inició su archivo sistemático el **1 de enero de 1913** (está dominado por WWI/WWII y buques metálicos modernos) y **Wikidata `P571`** registra a menudo la **torre reconstruida** en lugar del primer encendido. **No puedes hacer inferencia causal del siglo XIX cruzando simplemente UKHO + Wikidata.**
   - *Solución GPU:* Digitalizar con **olmOCR 2 / Qwen2.5-VL** (~$30–$60 en Modal o £0 en UCL CS) 50.000–100.000 páginas escaneadas de registros oficiales del s. XIX en Dominio Público (*Board of Trade Shipping Casualties*, *US Life-Saving Service*, *US Light-House Board*, *Statistique des naufrages* en Gallica), que además traen **día/noche, niebla y causa** — habilitando una **Triple-Diferencia física** invencible.

3. **Prueba en vivo de que el escaneo masivo de MBES abierto descubre pecios reales HOY (10 nov 2026):**
   - **Dev D. Goyal** (`10.5281/zenodo.24118474`, acceso restringido) barrió solo **778 teselas de NOAA BlueTopo (<8 % del total de 4 m)** y encontró **8 objetos elevados no cartografiados (1,1–5,4 m)**; el **Maryland Historical Trust ya registró 2 oficialmente**.
   - Verificado en vivo en el esquema oficial de AWS S3 (`BlueTopo_Tile_Scheme_20261211_191830.gpkg`): hay **9.326 teselas a 4 m (~479.917 km²)** ocupando apenas **~56–100 GB comprimidos** en Dominio Público, más **261.604 km² de UKHO CHP (0,5–2 m, OGL v3.0)**, **INFOMAR Irlanda (2 m, CC BY 4.0)** y **AusSeabed (AWS, CC BY 4.0)**.
   - Mientras tanto, el SOTA publicado en MBES (*ShipwreckFinder*, sept 2025) entrenó con **solo 60 archivos** (`IoU = 0,494`) y admitió no poder usar Transformers por escasez de etiquetas.

4. **Verdad empírica sobre Computer Vision en >20.000 fotos de Faros (Wikimedia Commons):**
   - Medido en vivo: en OSM (`seamark:landmark:colour_pattern` = **334**) y Wikidata (`P462` color = 25 %, `P186` material = 18 %, `P1419` forma = 2,5 %) esos atributos **sí faltan**. **PERO** en NGA/USCG (`structure`) las libreas y formas básicas de los faros activos **ya existen en texto libre**.
   - Correr **SigLIP 2 + DINOv2 + Qwen2.5-VL** sobre ~150k fotos de Commons es barato (<$10 en Modal, £0 en UCL) y brutal para la **UX museística** (triaje de mejores fotos, faros desactivados, material/arquitectura fina, búsqueda de «faros gemelos»), pero **no sostiene un paper top de ML por sí solo**.

---

## 2. Comparativa Directa Cara a Cara (Naufragios vs. Faros)

| Criterio | Track A · **Naufragios (*GlobalWrecks / WreckAtlas*)** | Track B · **Faros (*PharosGlobal / PharosAtlas*)** |
|---|---|---|
| **Dataset citable #1 mundial (*Scientific Data* / *ESSD*)** | **10/10** · 0 globales en *Scientific Data* (solo 1 local) y 0 en *ESSD*. **~110k–130k pecios únicos** con `Splink` + LLM sobre **>50k narrativas** (`PASSAGE LIVERPOOL FOR LE HAVRE`, astillero, motor, causa). | **9/10** · 0 globales académicos. **~20k–25k faros** (NGA + USCG + OSM + Wikidata + LAN/F-LAN/USLHS) + **cuencas visuales 3D globales en Copernicus DEM** + erosión costera Sentinel-2. |
| **Innovación científica / ML de primer nivel** | **Tres vías de altísimo nivel:** (1) Dataset NLP/`Splink` (*Scientific Data*); (2) **Proceso puntual global adelgazado (LGCP)** con sesgo de sondeo **GEBCO_2026 TID** (*Comm. Earth & Env.* / *PNAS Nexus* / *JAS*) — **0 precedentes globales**; (3) **`BathyWreck-Bench` + `SeafloorSSL`** (SSL sobre >500k km² de MBES `float32` + FROC `FPs/1000 km²` + hallazgos bajo divulgación responsable) (*RSE* / *ISPRS* / *NeurIPS D&B*). | **Vía causal estrella (*QJE* / *REStat* / *JEH* / *PNAS*):** Digitalizar registros primarios s. XIX con VLM/OCR + **Triple-Diferencia Noche Despejada vs. Día/Niebla** + **Sombras 3D DEM (Spatial RDD)** + **Shock exógeno Fresnel (1852 EE. UU. / 1825 Francia)**. (Complementable con radar satelital de erosión costera.) |
| **Uso real y diferencial de GPUs (Modal + UCL CS)** | **Decisivo:** Preentrenamiento SSL (MAE/DINOv2/ConvNeXt-V2) en 4–8× A100/H100 (UCL) + barrido paralelo en Modal `us-east-1` (junto al S3 de NOAA: ~500k km² en <2 h por ~$20–50) + LLMs 70B en UCL ($0 API) sobre >50k narrativas. | **Muy útil y barato:** VLM/OCR (`olmOCR 2`) sobre 50k–100k páginas s. XIX (~$30–60 Modal / £0 UCL) + kernel CUDA de cuencas 3D para 20k faros (<15 min, <$2) + triaje/VLM de Commons (<$10). |
| **Competencia en la web pública** | **Cancha libre:** `wrecksite.eu` sigue en 2005 con paywall; nadie ha hecho el gran atlas mundial gratuito con rutas NLP, Columna Abisal 1:1 y viñetas multihaz reales. | **`mapped.earth` ya quemó el titular fácil** de «globo oscuro parpadeante» en HN; exige ganar por goleada en enciclopedia, cuencas 3D DEM, niebla Allard, Fresnel 3D, audio y dossier causal. |
| **Riesgo principal** | Falsos positivos en MBES rocoso, *coordinate jitter* (30–500 m → requiere *centroid snapping*) y protocolo legal/ético obligatorio (**UNESCO 2001 / UK PMRA 1986 / US SMCA**: jamás publicar coordenadas de pecios nuevos no cartografiados). | Esfuerzo histórico/archivístico de **geocodificar miles de topónimos marítimos del s. XIX** tras el OCR y auditar fechas de primer encendido frente a torres reconstruidas. |
| **Sinergia UCL / Colaboración** | **Inmediata:** UCL Institute of Archaeology + grupo de arqueología computacional de **Univ. of Southampton** (Fraser Sturt / Cal Pols, a 120 km) para validar candidatos y coautoría. | **Inmediata:** Acceso bibliotecario UCL a *Parliamentary Papers* / *Lloyd's* + grupo de historia económica de **Cambridge** (Bogart/Dunn/Álvarez-Palau, autores de LAN/F-LAN). |

---

## 3. Recomendación Estratégica Honesta

- **Si tu prioridad es maximizar innovación en ML + Estadística Espacial + Computer Vision + descubrir algo físico real + tener cancha libre total en la web:** elige **Track A — Naufragios (*GlobalWrecks / WreckAtlas*)**.
  - Tiene la mejor arquitectura modular: **(1) Dataset `GlobalWrecks` + Web Museo** (meses 1–2, victoria asegurada en *Scientific Data* y en producto), **(2) Proceso puntual global corregido por GEBCO_2026 TID** (meses 2–4, paper puramente estadístico sin tocar TB de rasters), y **(3) `BathyWreck-Bench` + `SeafloorSSL` en MBES abierto** (meses 4–8, el gran golpe de ML/Visión con GPUs UCL/Modal + hallazgos reales en colaboración con arqueólogos).
- **Si te ilusiona más la econometría causal histórica + construir la gran enciclopedia visual «hermana de las Banderas»:** elige **Track B — Faros (*PharosGlobal / PharosAtlas*)**, asumiendo desde el día 1 que el paper causal exige digitalizar archivos primarios del s. XIX con VLM/OCR (no UKHO/Wikipedia) y que el factor «wow» frente a `mapped.earth` son las **cuencas 3D reales en Copernicus DEM + niebla Allard + galería visual + lentes Fresnel + erosión costera**.
