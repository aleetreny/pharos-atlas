# Arquitectura de Machine Learning, Inferencia Causal, Computer Vision y Uso de GPUs

## 1. Los 4 Pilares Donde las GPUs (Modal + Clúster UCL CS) Crean un *Moat* Irreplicable

### Pilar 1 (ROI Científico #1): VLM/OCR Masivo de Registros Náuticos Primarios del Siglo XIX
- **Objetivo:** Convertir **50.000–100.000 páginas escaneadas** (*Board of Trade*, *US Life-Saving Service*, *US Light-House Board*, *Statistique des naufrages*, *Admiralty List of Lights*) en un panel tabular limpio con hora/oscuridad, niebla, causa, localidad y año exacto de cada lente Fresnel.
- **Stack GPU (2025–2026):** `olmOCR 2` (AllenAI, basado en Qwen2.5-VL-7B), `Qwen2.5-VL-7B/72B` o `DeepSeek-OCR` con `vLLM` en batching sobre páginas a 200–300 DPI.
- **Oráculo automático de verificación de OCR:** Las tablas oficiales del s. XIX imprimen **subtotales por distrito, mes y causa** → cada página/tabla se valida aritméticamente contra los subtotales impresos, re-enrutando automáticamente a un modelo 72B o revisión humana cualquier página que no cuadre.
- **Coste y velocidad verificados:** En Modal (H100 ~$3,95–$4,29/h, L40S ~$1,95–$1,99/h) rinden ~1.600–1.800 páginas/$ → **50k–100k páginas cuestan ~$30–$60** (o **£0 en 24–48 h en 4 GPUs del clúster UCL CS**).
- **Cuello de botella real a planificar:** No es la GPU, sino la **normalización y geocodificación de topónimos marítimos decimonónicos** hacia puntos/segmentos costeros mediante un gazetteer náutico histórico + LLM + auditoría de casos ambiguos.

### Pilar 2 (ROI Científico + Web WOW #1): Motor CUDA de Cuencas Visuales 3D Globales + Física Óptica Real
- **Objetivo:** Sustituir los círculos planos falsos de `mapped.earth`, `geodienst` y Muñoz Guerrero (2026) por **cuencas visuales 3D reales** para los **~20.000–25.000 faros del planeta**.
- **Física rigurosa:**
  1. **Copernicus DEM GLO-30 (30 m global)** con curvatura terrestre + refracción atmosférica estándar (*k* ≈ 0,13 → radio efectivo *R*_eff ≈ 7.323 km; alcance geográfico *d*_geo ≈ 2,08 × (√*h*_faro + √*h*_puente) millas náuticas con alturas en metros).
  2. **Ray-marching radial en CUDA (CuPy / PyTorch / Triton):** 720–1.440 rayos por faro × ~1.300 pasos de 30 m (hasta ~40 km) → ~1,87 × 10¹⁰ evaluaciones totales = **<15 minutos de GPU (<$2 en Modal)**.
  3. **Sectores IALA + Ley de Allard y Blondel-Rey:** recortar por arcos reales W/R/G y resolver alcance luminoso según transmisividad atmosférica *T* = 0,05^(1/*V*) para 3 escenarios de niebla/visibilidad (y climatología real ERA5/ICOADS).
- **Doble valor:** (a) habilita el cuasi-experimento de **Frontera de Sombra Óptica 3D** del paper causal, y (b) genera los polígonos PMTiles/FlatGeobuf que hacen volar a `PharosAtlas` en WebGL a 60 FPS.

### Pilar 3 (ROI Climático / Prensa / Puente con *FireScope 3D*): Atlas Satelital Global de Erosión Costera en Faros Históricos
- **Idea:** Los faros históricos son **centinelas geodésicos fijos** construidos hace 100–200 años en cabos y acantilados extremos (Rubjerg Knude, Cape Hatteras, Belle Tout, Happisburgh, Tazones). Nadie ha cuantificado globalmente qué fracción está amenazada por retroceso de acantilados y subida del nivel del mar.
- **Stack:** Series temporales **Sentinel-2 (2016–2026)** y **Landsat (1984–2026)** con extracción de línea de costa subpíxel (tipo *CoastSat* / U-Net/SegFormer en GPU) + distancia faro-borde (ESA WorldCover 10 m / ortofotos abiertas) + pendiente Copernicus DEM/LiDAR + oleaje extremo ERA5 + proyecciones IPCC AR6.
- **Salida:** Capa estrella de `PharosGlobal v1.0`, potencial segundo paper (*Communications Earth & Environment* / *npj Heritage Science*) y sección editorial viral *«Faros al Borde del Abismo»*.

### Pilar 4 (ROI Econométrico UCL): Tríada de Identificación Causal en Paneles Costeros Masivos
Para superar a Hotham (oct 2026) y publicar en ***QJE* / *REStat* / *JEH* / *PNAS***, el paper combina **tres estrategias de identificación complementarias** sobre un panel multipaís (Reino Unido + EE. UU. + Francia, 1825–1913):
1. **Estrategia A — Triple-Diferencia Física (Noche Despejada vs. Día / Niebla Densa):** Un faro óptico solo previene varadas de noche y sin niebla cerrada (mientras las señales acústicas de niebla pueden evaluarse por separado). De día o con niebla cerrada el tráfico marítimo, las tormentas y el sesgo administrativo son idénticos → la Triple-Diferencia **cancela el aumento endógeno de tráfico (Peltzman-Jevons), la deriva de cobertura y los shocks meteorológicos**.
2. **Estrategia B — Frontera de Sombra Óptica 3D en DEM (Spatial RDD):** Dentro del radio de 15–20 NM de un mismo faro, comparar la evolución de varadas nocturnas en tramos costeros **en línea de visión 3D** frente a tramos adyacentes **ocluidos topográficamente por un cabo o islote**.
3. **Estrategia C — Shocks Exógenos de Modernización Óptica (Margen Intensivo Fresnel):** Explotar los programas nacionales centralizados de instalación de lentes de Fresnel sobre faros **ya construidos** (*US Light-House Board* 1852–1860 ~300+ faros; *Commission des Phares* Francia 1825–1850; *Plan General* España 1847), donde el salto ×5–×10 en candelas no responde a una racha local de naufragios el año anterior.
- **Cómputo GPU (UCL CS):** Estimación *stacked Poisson PPML* / Callaway-Sant'Anna / Sun-Abraham sobre 8–20 millones de celdas-año-luz + errores estándar espaciales **Conley HAC** + **1.000–5.000 permutaciones de inferencia por aleatorización espacial** aceleradas en PyTorch/JAX/CuPy.

---

## 2. Auditoría Brutalmente Honesta de Computer Vision sobre Wikimedia Commons

### Realidad del corpus y arquitectura óptima híbrida
- **Corpus verificado:** ~129.000–177.000 fotos en Wikimedia Commons (media 42,8 fotos/faro en 4.140 categorías `P373`), con enorme ruido (placas, interiores, retratos, B&N).
- **Regla de oro híbrida (NO desperdiciar CV donde el texto gana):**
  - Para **faros activos en NGA/USCG**: un **parser LLM sobre la columna `structure`** (*"White round tower, black diagonal stripes; 138."*) extrae color, patrón de rayas y forma básica con muchísima mayor fiabilidad que un VLM mirando fotos a contraluz o en blanco y negro.
  - **Pipeline CV en 3 fases (<$10 total en Modal; gratis en UCL CS) donde CV SÍ aporta valor único:**
    1. **Triaje (`SigLIP 2 So400M`):** ~150k imágenes en ~15–25 min (<$1,50) → clasifica cada foto (`exterior_full_tower`, `lantern_closeup`, `interior`, `plaque`, `bw_historic`, `portrait`, `blurry`) para elegir las **1–3 mejores fotos hero exteriores** por faro.
    2. **Embeddings (`DINOv2-Large`):** deduplicación y buscador visual museístico de **«faros arquitectónicamente gemelos»**.
    3. **VLM estructurado (`Qwen2.5-VL-7B/72B` con *guided JSON*, ~30–80 min, ~$3–$6):** extrae lo que **NO está en NGA**: faros históricos desactivados, material constructivo fino (granito entrelazado, ladrillo, hierro fundido, hormigón), estilo arquitectónico, emplazamiento geomorfológico (escollo, acantilado, playa, espigón) y estado de conservación — auditado contra **500 faros etiquetados a mano** (prohibido inferir color desde fotos B&N).
    4. **Siluetas 1:1 opcionales (`Grounded-SAM 2`):** recorte limpio para el comparador arquitectónico de alturas.
- **Veredicto científico sin humo:** CV sobre fotos de faros **NO es un paper top de ML por sí solo**; es una **capa secundaria valiosa dentro de `PharosGlobal v1.0`** (geografía de la difusión de ingeniería imperial y ciencia de *daymark conspicuity*) y un **multiplicador brutal de UX museística** para `PharosAtlas`.
