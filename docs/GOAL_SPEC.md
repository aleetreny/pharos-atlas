# GOAL_SPEC.md — Especificación Completa de Ejecución Autónoma (Modo Goal · `pharos-atlas`)

Este documento amplía el objetivo `/goal` del hilo principal con el detalle completo de oleadas, auditorías intermedias, presupuestos y criterios de completitud al 100 %.

---

## 1. Lectura Obligatoria Antes de Ejecutar
Lee íntegramente:
- `AGENTS.md` y `README.md`
- `docs/CONTEXTO_Y_VISION.md`
- `docs/AUDITORIA_COMPETITIVA.md`
- `docs/FUENTES_Y_DATOS_VERIFICADOS.md`
- `docs/ARQUITECTURA_ML_CAUSAL_Y_CV.md`
- `docs/PLAN_VALIDACION_72H.md`
- `research/00_literature_causal_and_cv_audit.md`

---

## 2. Reglas Duras e Innegociables
1. **Objetivo 100 % Backend / Datos / Modelos listos para Web:** construir la mayor base de datos abierta de faros históricos del mundo (`PharosGlobal`) + todos los motores físicos (cuencas visuales 3D en Copernicus DEM + Allard), modelos de visión/LLM sobre Wikimedia Commons/NGA, digitalización VLM/OCR y modelos causales antes/después de los faros, y capa satelital de erosión costera — dejando TODO precalculado para que al final lo único pendiente sea diseñar la estética y construir `web/` (mismo estándar que *flags*, *where-the-science-goes*, *arraigo* y *FireScope 3D*).
2. **Prohibiciones estrictas en esta fase:**
   - **CERO frontend / UI / CSS / componentes en `web/`** (solo dejar los datos precalculados y `docs/FRONTEND_DATA_CONTRACT.md`).
   - **CERO redacción de papers ni manuscritos académicos.**
   - **SÍ hacer una revisión extra de literatura y fuentes abiertas** al inicio para verificar novedad, localizar cualquier registro nacional de faros, lentes Fresnel, archivos históricos del s. XIX o técnicas ópticas/econométricas/CV adicionales.
3. **Presupuesto estricto en Modal (`alejandrotreny100`): MÁXIMO $35,00 USD TOTALES.**
   - Mantener `pipeline/MODAL_BUDGET_LEDGER.md` (y `.json`) actualizado ANTES y DESPUÉS de cada job en Modal (job, hardware, coste estimado, coste real, acumulado, saldo restante).
   - **Cortafuegos duro en $32,00 USD:** al llegar a $32,00 acumulados, prohibido lanzar nuevos jobs GPU en Modal; terminar lo restante en CPU local (`/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python`) o CPU económica sin pasar jamás de $35,00.
   - Reparto orientativo eficiente de los $35: ~$2–$4 cuencas visuales 3D CUDA; ~$6–$10 triaje `SigLIP 2` + `DINOv2` + `Qwen2.5-VL` sobre Wikimedia Commons; ~$12–$18 `olmOCR 2` / `Qwen2.5-VL` sobre registros primarios escaneados del s. XIX; resto para erosión costera Sentinel-2 y modelos causales/espaciales. Siempre probar pilotos pequeños (<$1) antes de lanzar batches completos.
4. **Concurrencia máxima de subagentes (via `delegate_task` tras llamar `orchestrator_capabilities`):**
   - **Máximo 2 agentes Antigravity activos simultáneamente:** EXCLUSIVAMENTE `providerInstanceId: "antigravity_antigravity_lex"`, `model: "gemini-4-neon"`, `options: { "thought_level": "xhigh" }` (PROHIBIDO usar `gemini-4-carbon`) para extracción de internet, APIs, catálogos nacionales, archivos históricos digitalizados (Internet Archive/HathiTrust/Gallica/BNE), Wikimedia Commons, limpieza y optimización.
   - **Máximo 1 agente extra de GPT activo simultáneamente de ESTA MISMA CUENTA (`Codex Noa`):** `providerInstanceId: "codex"`, `model: "gpt-6.3-astra"` (`reasoningEffort: "high"` o `"xhigh"`) para kernel CUDA 3D, econometría causal, CV/OCR o auditoría red-team.
5. **Trampas críticas ya detectadas (PROHIBIDO repetirlas):**
   - **UKHO OGL arrancó el 1 ene 1913:** no usarla sola para inferencia causal del s. XIX.
   - **Wikidata `P571` confunde torre reconstruida con primer encendido:** separar `year_first_lit`, `year_tower_built` y `year_fresnel_upgrade`.
   - **Ashenfelter's Spike (+36,7 % en los 5 años previos al encendido, Hotham oct 2026):** prohibidas comparaciones ingenuas antes/después sin controles causales serios (Triple-Diferencia Noche/Día+Niebla + Sombras 3D DEM + Shocks Fresnel + donut DiD).
   - **Regla híbrida NGA texto vs. CV:** usar parser LLM sobre NGA/USCG `structure` para *daymarks*/color base de faros activos; usar CV (`SigLIP 2` + `DINOv2` + `Qwen2.5-VL`) para triaje hero de Commons, faros desactivados, material/arquitectura/entorno fino y faros gemelos.
   - **Licencias:** aislar atributos derivados de OSM (ODbL) frente al núcleo Dominio Público/CC0/CC-BY.

---

## 3. Oleadas Recursivas y Auditorías Intermedias Obligatorias

No cerrar el objetivo hasta que TODAS las oleadas completen su auditoría en `research/audits/AUDIT_WAVE_X.md` y pasen sus umbrales (iterando recursivamente si faltan fuentes, cobertura o calidad):

### OLEADA 0 · Revisión Extra de Literatura/Fuentes + Plan de Presupuesto ($35)
- Revisión extra (con apoyo de Antigravity) de literatura económica/óptica/CV/erosión + inventario exhaustivo de TODAS las fuentes abiertas globales y nacionales para no dejarnos ni un dato en internet: NGA Pub. 110–116 (API + respaldo PDFs oficiales), USCG Light List XML Vols. 1–7, OSM (`man_made=lighthouse` + `seamark:*`), Wikidata `Q39715`, ARLHS WLOL, LAN Inglaterra/Gales (603), F-LAN Francia (1.139), España (Puertos del Estado + Esteban-Oliver + BNE Plan 1847), USLHS/NPS EE. UU., Base Mérimée Francia, Northern Lighthouse Board, Commissioners of Irish Lights, Canadá, Australia, Japón, Noruega, Suecia, Alemania, Italia, Grecia, Chile/Argentina y archivos primarios escaneados del s. XIX.
- Entregable: `research/audits/AUDIT_WAVE_0.md` + `pipeline/MODAL_BUDGET_LEDGER.md`.

### OLEADA 1 · `PharosGlobal`: Catálogo Mundial Deduplicado, Parser IALA y Auditoría Cronológica
- Ingerir al 100 % todas las fuentes abiertas de faros y lentes Fresnel con trazabilidad y SHA-256.
- Resolución probabilística (`Splink`) + clasificador limpio **«Faro real / gran luz costera vs. Boya/baliza menor»** (~20.000–25.000 faros canónicos activos + históricos desactivados/destruidos).
- Construir el **Compilador Determinista IALA al Milisegundo** (>98 % de cobertura de `Fl(2+1) WRG 15s`, `Oc`, `Iso`, `Al`, `Mo`, sectores W/R/G y parámetros Web Audio de señales de niebla/RACON).
- Auditar `year_first_lit` vs `year_tower_built` vs `year_fresnel_upgrade` cuantificando explícitamente el error de Wikidata `P571` frente a LAN/F-LAN/USLHS/España.
- **Auditoría 1 (`research/audits/AUDIT_WAVE_1.md`):** cobertura equilibrada mundial (corrigiendo el sesgo del 26 % en Suecia), F1 ≥ 0,92 en separación faro vs. boya, >98 % de parseo IALA y auditoría cronológica.

### OLEADA 2 · Motor GPU de Cuencas Visuales 3D Globales + Física Óptica Real (Allard / Blondel-Rey)
- Implementar kernel CUDA (CuPy / PyTorch en Modal, <$4) de **ray-marching radial 3D sobre Copernicus DEM GLO-30** con curvatura terrestre + refracción atmosférica (*k* ≈ 0,13) + recorte de sectores IALA + alcance luminoso real por **Ley de Allard y Blondel-Rey** bajo 3 escenarios de visibilidad (despejado 20 NM, bruma 5 NM, niebla densa 1 NM) + climatología real de niebla/oleaje.
- Calcular **cuencas visuales 3D reales y zonas de sombra topográfica** para el 100 % de los ~20.000–25.000 faros canónicos.
- **Auditoría 2 (`research/audits/AUDIT_WAVE_2.md`):** validación física contra cartas NGA/OSM reales, validez geométrica de polígonos y empaquetado PMTiles/FlatGeobuf/GeoParquet.

### OLEADA 3 · Enciclopedia Visual Híbrida (LLM `structure` + CV Wikimedia Commons + Laboratorio Fresnel)
- Parsear con LLM estructurado el 100 % de `structure` de NGA y USCG para los faros activos.
- Ejecutar en Modal (<$10) sobre las fotos de Wikimedia Commons (`P18` + `P373`):
  1. **`SigLIP 2`:** triaje para seleccionar las 1–3 mejores fotos hero exteriores diurnas por faro (descartando placas/interiores/ruido).
  2. **`DINOv2-Large`:** embeddings normalizados + índice KNN precalculado de **«faros arquitectónicamente gemelos»**.
  3. **`Qwen2.5-VL`** (JSON guiado) sobre fotos hero para faros desactivados, material constructivo fino, escuela arquitectónica, emplazamiento geomorfológico y estado de conservación (sin inferir color desde fotos B&N) + tabla física del **laboratorio 3D de lentes Fresnel** y **comparador arquitectónico 1:1**.
- **Auditoría 3 (`research/audits/AUDIT_WAVE_3.md`):** test A/B LLM `structure` vs. VLM sobre muestra auditada ≥200–500 faros (Precisión/Recall/F1 por atributo).

### OLEADA 4 · Inferencia Causal «Peligrosidad Antes y Después de los Faros» (VLM/OCR s. XIX) + Erosión Costera Sentinel-2
- Digitalizar con `olmOCR 2` / `Qwen2.5-VL` en Modal (dentro del saldo restante ≤ $35) el mayor corpus limpio posible de registros primarios del s. XIX en Dominio Público (*US Life-Saving Service* 1876–1914 + *US Light-House Board* 1852–1910 + *Board of Trade* accesibles en abierto + *Statistique des naufrages* / *États des phares* de Francia + España), validando automáticamente las tablas con los subtotales impresos originales (>95 % exactitud).
- Geocodificar siniestros con gazetteer náutico histórico + LLM + auditoría manual de muestra y cruzar con el panel de faros + **cuencas visuales 3D** + **reconversiones Fresnel**.
- Estimar y auditar los modelos causales:
  1. Diagnóstico del *Ashenfelter's spike* (+37 %) + *stacked Poisson / Callaway-Sant'Anna / Sun-Abraham* + *donut DiD*.
  2. **Triple-Diferencia Física (Noche Despejada vs. Día / Niebla Densa)** sobre registros primarios con hora/niebla/causa.
  3. **Frontera de Sombra Óptica 3D en DEM (Spatial RDD)** comparando sectores visibles vs. ocluidos a igual distancia.
  4. **Shock Exógeno de Reconversión a Lentes de Fresnel** sobre torres ya construidas + errores **Conley HAC** + pruebas placebo/aleatorización espacial.
- Construir la **Capa Satelital de Erosión Costera («Faros al Borde del Abismo»):** distancia al borde de acantilado/costa, pendiente DEM, oleaje extremo y tendencias Sentinel-2 / WorldCover para producir el índice de vulnerabilidad patrimonial.
- **Auditoría 4 (`research/audits/AUDIT_WAVE_4.md`):** exactitud OCR frente a subtotales, placebos, pre-tendencias, sensibilidad y calibración del índice de erosión.

### OLEADA 5 · Empaquetado Backend Listo para Web (Sin Frontend) y Auditoría Final
- Consolidar todos los artefactos optimizados para web estática (Cloudflare Pages/R2 + DuckDB-WASM + MapLibre/WebGL):
  - `PharosGlobal` (Parquet/GeoParquet + DuckDB indexada + índice JSON de búsqueda).
  - Polígonos 3D de cuencas visuales + sectores IALA + 3 escenarios Allard (PMTiles/FlatGeobuf).
  - Secuencias lumínicas compiladas al milisegundo + parámetros Web Audio de señales de niebla.
  - Catálogo de fotos hero Wikimedia Commons con atribución + ontología visual «Banderas del Mar» + índice KNN DINOv2 + datos del laboratorio Fresnel + siluetas 1:1.
  - Resultados precalculados del dossier causal (curvas event-study, Triple-Diferencia Noche/Día, mapas de sombras 3D, shock Fresnel) + cruce de naufragios por faro + tabla de erosión costera.
  - `docs/FRONTEND_DATA_CONTRACT.md` (esquemas, rutas, tamaños, hashes SHA-256 y consultas de ejemplo).
  - `research/audits/FINAL_COMPLETENESS_AUDIT.md` (verificación 100 % de objetivos, métricas finales, gasto real total en Modal ≤ $35,00 y `git status` limpio con commits ordenados).
