# Pharos Atlas

[**Abrir la carta mundial**](https://aleetreny.github.io/pharos-atlas/) · [**Datos en Zenodo**](https://doi.org/10.5281/zenodo.25259968) · [Cómo citar](#cómo-citar) · [Fuentes y créditos](https://aleetreny.github.io/pharos-atlas/data/credits.txt) · [Uso y despliegue](web/README.md)

Un atlas interactivo de **14.612 faros y luces costeras en 173 países y territorios**, por [Alejandro Treny Ortega](https://orcid.org/0009-0006-5270-0481). Escucha los ritmos de las luces, compara 9.559 torres a escala y descubre cómo la niebla y el relieve cambian el alcance de cada señal. Hay 6.120 fichas con imágenes, incluidas fotografías y vistas de archivo.

La carta es histórica y **no sirve para navegar**. GitHub Pages aloja la selección del visor. Los archivos originales y el paquete científico permanecen fuera del sitio público.

## Descargar los datos

[Descargar la versión 1.0.0 en ZIP, 1,44 MB](https://zenodo.org/records/25259968/files/pharos-atlas-1.0.0.zip?download=1) · [Diccionario de campos](pipeline/zenodo/CODEBOOK.md) · [Procedencia y términos](pipeline/zenodo/SOURCES.txt)

El catálogo reúne las mismas 14.612 estaciones de la carta, en CSV para tablas y GeoJSON para mapas. Se puede unir por `station_id` con cuatro tablas de señales luminosas, señales de niebla, primeros encendidos y alcance luminoso modelado. La [guía de uso](pipeline/zenodo/README.md) explica cómo separar ritmos estimados, países aproximados y posibles duplicados. El ZIP incluye las sumas SHA-256. Para verificarlo sin bases de datos locales, ejecuta `python3 pipeline/zenodo/verify.py pharos-atlas-1.0.0.zip`.

La selección, organización y documentación del dataset se ofrecen bajo [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Las condiciones de las fuentes se mantienen. Esta licencia no se extiende al código, a las fotografías ni a los archivos privados de investigación.

## Cómo citar

**Dataset en Zenodo** · Treny Ortega, A. (2026). *Pharos Atlas — Global catalogue of 14,612 lighthouses and coastal lights* (Version 1.0.0) [Data set]. Zenodo. [https://doi.org/10.5281/zenodo.25259968](https://doi.org/10.5281/zenodo.25259968)

Para reproducir un análisis, cita el DOI de la versión utilizada. Para referirte al catálogo en general, usa el [DOI de todas las versiones](https://doi.org/10.5281/zenodo.25259967). La referencia del dataset también está en [formato CFF](pipeline/zenodo/CITATION.cff).

**Carta interactiva** · Treny Ortega, A. (2026). *Pharos Atlas: An interactive world atlas of lighthouses and coastal lights* (edición del 15 de diciembre de 2026). [https://aleetreny.github.io/pharos-atlas/](https://aleetreny.github.io/pharos-atlas/)

**Código en GitHub** · Treny Ortega, A. (2026). *Pharos Atlas: An interactive world atlas of lighthouses and coastal lights* (versión 2026-12-15, [revisión `5e6c171`](https://github.com/aleetreny/pharos-atlas/tree/5e6c1711dbd63689e9b9ee27241f3bafdc4857ff)) [Software]. GitHub. [https://github.com/aleetreny/pharos-atlas](https://github.com/aleetreny/pharos-atlas)

GitHub ofrece las referencias en APA y BibTeX en **Cite this repository** a partir de [`CITATION.cff`](CITATION.cff). La fecha identifica la edición web. El número 0.5.6 corresponde a la base científica.

Si reproduces una fotografía o reutilizas datos de otra fuente, conserva también la atribución y la licencia indicadas en la ficha y en los [créditos](web/data/credits.txt).

## Backend 0.5.6

Para contribuir, consulta primero [`AGENTS.md`](AGENTS.md). El visor se puede ejecutar desde un clon de GitHub con los [archivos estáticos](web/README.md#abrir-una-copia-local). Para regenerarlos se necesitan también los [datos locales y complementos](web/README.md).

**`product_backend_ready=true`** · Corte local del 15 de diciembre de 2026. La [entrega verificada](research/audits/FINAL_COMPLETENESS_AUDIT.md) ocupa **4.876.825.833 bytes** en `data/processed/release/`. GitHub contiene el código, las pruebas y la documentación. Para trabajar desde otro clon hace falta una copia íntegra de ese directorio local, con `manifest.json` y `SHA256SUMS`.

1. Abrir el [contrato de datos](docs/FRONTEND_DATA_CONTRACT.md) y resolver todas las rutas desde esa misma versión. La integración en `web/` puede consumir directamente los archivos ya calculados, sin volver a ejecutar modelos.
2. Empezar por `search.json.gz` y la capa `stations` de `stations.pmtiles`. Usar `station_id` para relacionar los datos. Hay 15.060 unidades de recuento provisionales, 14.744 con posición.
3. Para la ficha, adjuntar `pharos.duckdb` en solo lectura y consultar `station_assets`. Hay [27 consultas verificadas en DuckDB-WASM](docs/FRONTEND_DATA_CONTRACT.md#consultas-verificadas).
4. Usar las 2.627 fotos principales de `hybrid/hero_candidates.parquet`. Para otras 314 estaciones hay referencias P18 opcionales sin curar en `hybrid/triage.parquet`, filtrando por `fallback_p18=true`. Mostrar la atribución y la licencia de cada archivo. El paquete contiene enlaces a las fotos.

**Uso histórico.** La publicación en Zenodo cubre la selección descrita arriba. Para la distribución del paquete científico completo quedan pendientes la revisión humana y los [derechos por capa](docs/FRONTEND_DATA_CONTRACT.md#licencias-y-trazabilidad). El manifiesto local conserva `release_ready=false`. Los datos ODbL se mantienen separados y las tres estimaciones causales son nulas por insuficiencia de evidencia.

El corte incluye [211 primeros encendidos y 18 reconversiones Fresnel](research/episodes.md), 518 siluetas y 757 programas acústicos NGA y USCG. El [protocolo de verificación](pipeline/README.md) reproduce las comprobaciones locales sin gasto en Modal.

## Objetivos originales del proyecto

Las metas de esta sección describen la propuesta inicial. Los resultados medidos y los límites de cada oleada están en la [auditoría de cierre](research/audits/FINAL_COMPLETENESS_AUDIT.md).

1. **Dataset Mundial Citable (`PharosGlobal v1.0` · *Nature Scientific Data* / *ESSD*):**
   - Primer catálogo mundial canónico y deduplicado de **~20.000–25.000 faros históricos y grandes luces costeras** (separados de >90.000 boyas), fusionando NGA + USCG + OSM + Wikidata (incluidos 1.666 tipos de lente `P9597`) + ARLHS + archivos nacionales auditados (LAN Inglaterra/Gales 603, F-LAN Francia 1.139, España, USLHS).
   - Auditoría cronológica separando `year_first_lit`, `year_tower_built` y `year_fresnel_upgrade`.
   - **Primera capa mundial de Cuencas Visuales 3D reales** calculadas en GPU sobre **Copernicus DEM 30 m** (curvatura + refracción *k* ≈ 0,13 + oclusión topográfica + sectores IALA + Ley de Allard).
   - Ontología visual/arquitectónica híbrida (parser LLM de NGA `structure` + triaje/VLM sobre Wikimedia Commons) + **Atlas satelital de riesgo de erosión costera Sentinel-2**.
2. **Paper Causal de Liga Mayor (*«Illuminating the Sea»* · *QJE* / *REStat* / *JEH* / *PNAS*):**
   - Evaluar los sesgos señalados en el *preprint* de Hotham (oct 2026, Wikipedia/*string matching*, sin potencia y contaminado por el pico endógeno del +36,7 %) y la trampa de UKHO (1913) mediante **VLM/OCR masivo en GPU (`olmOCR 2`)** sobre **50.000–100.000 páginas de registros oficiales primarios del s. XIX** (*Board of Trade*, *US Life-Saving Service*, *US Light-House Board*, *Statistique des naufrages* en Gallica).
   - **Tríada de identificación causal:** (a) **Triple-Diferencia Física Noche Despejada vs. Día/Niebla**, (b) **Frontera de Sombra Óptica 3D en Copernicus DEM (Spatial RDD)**, y (c) **Shocks Exógenos de Reconversión Nacional a Lentes de Fresnel** (EE. UU. 1852–1860, Francia 1825, España 1847).
3. **Web de Nivel Museo (*PharosAtlas*):**
   - La heredera espiritual de *la web de las banderas* cruzada con la física 3D de *FireScope 3D*, muy por encima de los círculos planos de `mapped.earth`: haces recortados por el relieve 3D real a 60 FPS, deslizador de niebla (Ley de Allard), audio Web Audio de señales de niebla, galería visual *«Banderas del Mar»* + búsqueda de faros gemelos DINOv2, laboratorio 3D de lentes Fresnel y radar *«Faros al Borde del Abismo»*.

---

## Estructura del Repositorio

```text
pharos-atlas/
├── AGENTS.md                              # Protocolo científico, trampas críticas y guía para agentes
├── README.md                              # Este archivo
├── CITATION.cff                           # Autor y referencia de la edición web
├── docs/
│   ├── CONTEXTO_Y_VISION.md               # ADN del proyecto, posicionamiento vs mapped.earth y UX museo
│   ├── AUDITORIA_COMPETITIVA.md           # Ronda 1 + Ronda 2 + Kill-test completo (Hotham oct/nov 2026)
│   ├── FUENTES_Y_DATOS_VERIFICADOS.md     # Conteos en vivo Wikidata/OSM/Commons + archivos primarios s. XIX
│   ├── ARQUITECTURA_ML_CAUSAL_Y_CV.md     # 4 pilares GPU (OCR, CUDA 3D, erosión, causalidad) + auditoría CV
│   ├── FRONTEND_DATA_CONTRACT.md         # Entrada, licencias, consultas y esquemas de 0.5.6
│   ├── GOAL_SPEC.md                      # Objetivos de la fase de backend
│   └── PLAN_VALIDACION_72H.md             # Sprint Go/No-Go de 72 horas (<$5) con 4 pruebas decisivas
├── research/
│   ├── 00_literature_causal_and_cv_audit.md  # Informe completo (22 referencias con DOI verificado)
│   ├── audits/                            # Dictámenes y comprobantes de verificación
│   └── 01_comparative_decision_context.md    # Comparativa maestra frente a wreck-atlas
├── pipeline/                              # Scripts de ingestión, OCR, CUDA viewshed, CV y econometría
├── data/processed/release/                # Paquete local 0.5.6 excluido de Git
└── web/                                   # Carta mundial interactiva y generadores de datos estáticos
```

---

## Validación

El [plan original](docs/PLAN_VALIDACION_72H.md) fija los cuatro pilotos. La [auditoría inicial](research/audits/AUDIT_WAVE_0.md) resume los resultados de cada prueba.
