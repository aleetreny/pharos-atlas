# AGENTS.md — Contexto Maestro y Protocolo para Agentes (`pharos-atlas`)

Este repositorio aloja el ecosistema **PharosAtlas / PharosGlobal / Illuminating the Sea** de **Alejandro Treny**: un proyecto de **Triple Salida** que combina (1) el primer dataset académico global y citable de faros históricos con **cuencas visuales 3D reales en Copernicus DEM**, (2) un paper causal de liga mayor (*«¿Funcionaron realmente los faros?»* mediante VLM/OCR sobre archivos náuticos primarios del s. XIX + Triple-Diferencia Noche/Día + Sombras 3D DEM + Shock Fresnel), y (3) un atlas-enciclopedia web de nivel museo que supere radicalmente a `mapped.earth` sin parecer generado por IA.

---

## 1. Mapa de Lectura Obligatoria para Cualquier Agente

Lee estos documentos en orden antes de proponer arquitectura, descargar datos o escribir código:

1. `README.md` — Visión ejecutiva, arquitectura de Triple Salida y hoja de ruta.
2. `docs/CONTEXTO_Y_VISION.md` — ADN de producto de Alejandro (*web de banderas* + *FireScope 3D*), diferenciación obligatoria frente a `mapped.earth` / `lighthouses.app`, y diseño museístico anti-*AI slop*.
3. `docs/AUDITORIA_COMPETITIVA.md` — Ronda 1 + Ronda 2 completa (`mapped.earth`, `lighthouses.app`, `geodienst`, `ibiblio`, `listoflights`, ARLHS, USLHS) + **kill-test literario completo** incluyendo la oleada de **Tristan Hotham (oct–nov 2026)** y **Muñoz Guerrero (oct 2026)**.
4. `docs/FUENTES_Y_DATOS_VERIFICADOS.md` — Conteos empíricos medidos en vivo (Wikidata `Q39715`, OSM Taginfo, NGA/USCG, LAN/F-LAN/España, Wikimedia Commons ~129k–177k fotos) + las **dos trampas fatales pre-1914** (UKHO arrancó en 1913; Wikidata `P571` confunde torre reconstruida con primer encendido) + inventario de **archivos primarios escaneados del s. XIX** (Board of Trade, USLSS, US Light-House Board, Gallica, Admiralty, BNE).
5. `docs/ARQUITECTURA_ML_CAUSAL_Y_CV.md` — Diseño técnico de los **4 Pilares GPU** (VLM/OCR `olmOCR 2`, motor CUDA de cuencas 3D sobre Copernicus DEM, radar satelital Sentinel-2 de erosión costera, inferencia causal Triple-Diferencia/RDD/Fresnel) + **auditoría honesta de Computer Vision** sobre fotos de Commons vs. parser LLM de NGA `structure`.
6. `docs/PLAN_VALIDACION_72H.md` — Sprint Go/No-Go de 72 horas (<$5) con 4 pruebas decisivas antes de escalar.
7. `research/00_literature_causal_and_cv_audit.md` — Informe íntegro de auditoría científica/literatura con las 22 referencias con DOI verificado y los resultados forenses de `results.json` de Hotham (2026).
8. `research/01_comparative_decision_context.md` — Comparativa maestra frente al proyecto hermano `wreck-atlas` (Naufragios Históricos).

---

## 2. Reglas Operativas y Advertencias Críticas (No Repetir Errores Conocidos)

1. **Estándar Red-Team Anti-Inflación (Inferencia Causal):**
   - **Ashenfelter's Spike verificado:** Hotham (26 oct 2026, `10.5281/zenodo.23674178`) demostró que las menciones de naufragios en un peligro suben un **+36,7 %** en los 5 años *previos* al encendido de un faro (endogeneidad de localización). **JAMÁS** reportar una comparación ingenua antes/después como prueba causal sin controlar pre-tendencias, regresión a la media y tráfico (efecto Peltzman-Jevons).
   - **NO usar UKHO OGL sola para causalidad del s. XIX** (su fichero sistemático arrancó el 1 de enero de 1913 y está sesgado a WWI/WWII y cascos metálicos).
   - **NO confiar ciegamente en Wikidata `P571`** como fecha de primer encendido (`t=0`): registra a menudo la torre reconstruida (ej. Eddystone 1882 vs. 1698; Cape Hatteras 1870 vs. 1803; Fastnet 1904 vs. 1854). Separar siempre `year_first_lit`, `year_tower_built` y `year_fresnel_upgrade`.
   - **NO usar listas de Wikipedia como fuente principal causal** (caída artificial del ~90 % tras 1891 al pasar de páginas mensuales a anuales; además ya fue explotado por Hotham 2026).
2. **Regla Pragmática en Computer Vision vs. Texto NGA:**
   - Para color y rayas (*daymarks*) básicos de **faros activos**, **un parser LLM sobre la columna `structure` de NGA/USCG es 100× más fiable que CV sobre fotos** (fotos a contraluz/B&N engañan a VLMs).
   - Usar CV (`SigLIP 2` + `DINOv2` + `Qwen2.5-VL`) donde **sí aporta valor irreemplazable**: (a) triaje masivo de ~150k fotos ruidosas de Wikimedia Commons para elegir las mejores fotos hero exteriores, (b) faros históricos desactivados ausentes de NGA, (c) material constructivo fino, escuela arquitectónica y estado de conservación, y (d) embeddings DINOv2 para búsqueda museística de «faros gemelos». Validar siempre contra 500 faros etiquetados a mano.
3. **Diferenciación Web Obligatoria Frente a `mapped.earth`:**
   - `mapped.earth/lighthouses` ya quemó en Hacker News el titular fácil de «globo oscuro con puntitos parpadeando». Nuestra web (`PharosAtlas`) debe diferenciarse desde el segundo 1 por: **cuencas visuales 3D reales en Copernicus DEM** (sombras de cabos e islotes), **deslizador físico de niebla (Ley de Allard)**, **audio Web Audio de sirenas de niebla**, **enciclopedia visual «Banderas del Mar» + DINOv2**, **laboratorio 3D de lentes Fresnel** y **radar de erosión costera Sentinel-2**.
4. **Separación Estricta de Capas y Licencias:**
   - `research/` → Auditorías, diseños econométricos y manuscritos.
   - `pipeline/` → ETL NGA/USCG/OSM/Wikidata/LAN/F-LAN, OCR `olmOCR 2`, kernel CUDA de cuencas 3D, CV Commons y panel causal (con hashes SHA-256).
   - `web/` → Atlas estático (PMTiles + FlatGeobuf + WebGL/MapLibre en Cloudflare Pages/R2). **No diseñar ni tocar `web/` durante las fases científicas iniciales** salvo petición explícita.
   - Mantener los atributos derivados de **OSM (ODbL)** claramente trazados/separables respecto al núcleo Dominio Público/CC0/CC-BY (`NGA + USCG + Wikidata + Copernicus DEM`).
5. **Entorno de Cómputo Disponible:**
   - **Local (CPU):** Python 3.12 compartido en `/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python`.
   - **Modal (`alejandrotreny100`):** Ideal para OCR masivo con `olmOCR 2` / `Qwen2.5-VL-7B` (~$30–$60 por 50k–100k páginas), triaje/VLM de Commons (<$10) y kernel CUDA de cuencas 3D (<$2). Registrar siempre coste real.
   - **Clúster GPU de UCL Computer Science:** Ideal para correr el OCR histórico completo, SSL/VLM y el bootstrap/aleatorización espacial masivo a coste `£0`.
   - **Ventaja institucional UCL:** Acceso bibliotecario UCL a *House of Commons Parliamentary Papers* (ProQuest, *Board of Trade Shipping Casualties*), *British Newspaper Archive* / *Lloyd's* y proximidad al grupo de Cambridge (Bogart / Dunn / Álvarez-Palau, autores de LAN y F-LAN).

---

## 3. Estado Actual del Proyecto

- **Fase actual:** Fase 0 completada (Scouting Ronda 1 + Ronda 2 + Kill-test causal completo + Auditoría empírica de Wikidata/OSM/Commons/archivos del s. XIX).
- **Siguiente paso inmediato:** Ejecutar el **Sprint Go/No-Go de 72 horas** descrito en `docs/PLAN_VALIDACION_72H.md` (<$5 en cómputo).
