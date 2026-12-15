# PharosAtlas · PharosGlobal · Illuminating the Sea

**El archivo histórico, óptico y causal definitivo de los faros del mundo: dataset global citable con cuencas visuales 3D en DEM, inferencia causal sobre registros primarios del siglo XIX digitalizados con VLM/OCR, y atlas-museo nocturno con física real.**

> Si eres un agente entrando a este repositorio, **empieza por [`AGENTS.md`](AGENTS.md)**.

---

## Estado del backend · 15 de diciembre de 2026

El backend 0.5.6 está listo para integración local y se encuentra en `data/processed/release/` en el equipo de trabajo. Conserva 15.060 unidades de recuento provisionales, 14.744 de ellas con posición. Reúne [211 primeros encendidos y 18 reconversiones Fresnel](research/episodes.md). El [cruce de partes históricos con pérdidas](research/shiplogs.md) mide la cobertura observada de 1800 a 1913. El [ensayo con nuevos registros](research/roles.md) mide la selección en otros cuatro países. El [contraste australiano](research/audits/AUDIT_WAVE_4.md#contraste-con-landsat-en-australia) compara Sentinel-2 y Landsat en los mismos años para 64 posiciones costeras. Hay 2.627 fotos principales, 518 siluetas y 757 programas acústicos NGA y USCG. La validación científica y la revisión humana siguen abiertas. No se publican estimaciones de eficacia ni pronósticos de daños. Las metas de la sección siguiente describen el proyecto previsto.

- [Balance de entrega, límites y costes](research/audits/FINAL_COMPLETENESS_AUDIT.md)
- [Contrato de datos, consultas e inventario](docs/FRONTEND_DATA_CONTRACT.md)
- [Reproducción y comprobaciones locales](pipeline/README.md)

## Visión de Triple Salida

1. **Dataset Mundial Citable (`PharosGlobal v1.0` · *Nature Scientific Data* / *ESSD*):**
   - Primer catálogo mundial canónico y deduplicado de **~20.000–25.000 faros históricos y grandes luces costeras** (separados de >90.000 boyas), fusionando NGA + USCG + OSM + Wikidata (incluidos 1.666 tipos de lente `P9597`) + ARLHS + archivos nacionales auditados (LAN Inglaterra/Gales 603, F-LAN Francia 1.139, España, USLHS).
   - Auditoría cronológica separando `year_first_lit`, `year_tower_built` y `year_fresnel_upgrade`.
   - **Primera capa mundial de Cuencas Visuales 3D reales** calculadas en GPU sobre **Copernicus DEM 30 m** (curvatura + refracción *k* ≈ 0,13 + oclusión topográfica + sectores IALA + Ley de Allard).
   - Ontología visual/arquitectónica híbrida (parser LLM de NGA `structure` + triaje/VLM sobre Wikimedia Commons) + **Atlas satelital de riesgo de erosión costera Sentinel-2**.
2. **Paper Causal de Liga Mayor (*«Illuminating the Sea»* · *QJE* / *REStat* / *JEH* / *PNAS*):**
   - Supera de raíz el *preprint* de Hotham (oct 2026, Wikipedia/*string matching*, sin potencia y contaminado por el pico endógeno del +36,7 %) y la trampa de UKHO (1913) mediante **VLM/OCR masivo en GPU (`olmOCR 2`)** sobre **50.000–100.000 páginas de registros oficiales primarios del s. XIX** (*Board of Trade*, *US Life-Saving Service*, *US Light-House Board*, *Statistique des naufrages* en Gallica).
   - **Tríada de identificación causal:** (a) **Triple-Diferencia Física Noche Despejada vs. Día/Niebla**, (b) **Frontera de Sombra Óptica 3D en Copernicus DEM (Spatial RDD)**, y (c) **Shocks Exógenos de Reconversión Nacional a Lentes de Fresnel** (EE. UU. 1852–1860, Francia 1825, España 1847).
3. **Web de Nivel Museo (*PharosAtlas*):**
   - La heredera espiritual de *la web de las banderas* cruzada con la física 3D de *FireScope 3D*, muy por encima de los círculos planos de `mapped.earth`: haces recortados por el relieve 3D real a 60 FPS, deslizador de niebla (Ley de Allard), audio Web Audio de señales de niebla, galería visual *«Banderas del Mar»* + búsqueda de faros gemelos DINOv2, laboratorio 3D de lentes Fresnel y radar *«Faros al Borde del Abismo»*.

---

## Estructura del Repositorio

```text
pharos-atlas/
├── AGENTS.md                              # Protocolo científico, trampas críticas y guía para agentes
├── README.md                              # Este archivo
├── docs/
│   ├── CONTEXTO_Y_VISION.md               # ADN del proyecto, posicionamiento vs mapped.earth y UX museo
│   ├── AUDITORIA_COMPETITIVA.md           # Ronda 1 + Ronda 2 + Kill-test completo (Hotham oct/nov 2026)
│   ├── FUENTES_Y_DATOS_VERIFICADOS.md     # Conteos en vivo Wikidata/OSM/Commons + archivos primarios s. XIX
│   ├── ARQUITECTURA_ML_CAUSAL_Y_CV.md     # 4 pilares GPU (OCR, CUDA 3D, erosión, causalidad) + auditoría CV
│   └── PLAN_VALIDACION_72H.md             # Sprint Go/No-Go de 72 horas (<$5) con 4 pruebas decisivas
├── research/
│   ├── 00_literature_causal_and_cv_audit.md  # Informe completo (22 referencias con DOI verificado)
│   └── 01_comparative_decision_context.md    # Comparativa maestra frente a wreck-atlas
├── pipeline/                              # Scripts de ingestión, OCR, CUDA viewshed, CV y econometría
└── web/                                   # Atlas nocturno interactivo WebGL/MapLibre (fase posterior)
```

---

## Validación

El [plan original](docs/PLAN_VALIDACION_72H.md) fija los cuatro pilotos. La [auditoría inicial](research/audits/AUDIT_WAVE_0.md) resume los resultados de cada prueba.
