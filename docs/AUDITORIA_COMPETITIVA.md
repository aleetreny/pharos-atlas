# Auditoría Competitiva y Kill-Test Literario Completo (Dic 2026)

## 1. Competidores Web (Ronda 1 + Ronda 2 Adversarial)

| Web / Proyecto | Qué hace hoy | Limitaciones críticas que dejan abierto nuestro espacio |
|---|---|---|
| **`mapped.earth/lighthouses`** (Aaron Becker) | Globo 3D nocturno interactivo (~76.000 luces NOAA/NGA/OSM parpadeando con altura focal, color y alcance). Viral en HN (>200 pts) y *PopSci*. | Póster/visualización artística criticada en HN por aspecto *vibe-coded*, erratas, zoom tosco y consumo de GPU. Mezcla boyas con faros, dibuja **círculos planos que atraviesan montañas**, y tiene **cero enciclopedia histórica, cero lentes Fresnel, cero física de niebla, cero audio, cero erosión y cero causalidad**. |
| **`lighthouses.app`** (Show HN >100 pts) | Mapa web moderno e interactivo de la USCG Light List con patrones animados. | **Solo EE. UU.**; sin capa enciclopédica, histórica, física 3D ni científica. |
| **`geodienst.github.io/lighthousemap/`** (Univ. Groningen) | Mapa Leaflet open-source de círculos parpadeantes leyendo `seamark:light:sequence` de OSM. | Muy sesgado a Europa Occidental (depende de voluntarios OSM); solo círculos planos sin fichas ni física. |
| **`ibiblio.org/lighthouse`** (Russ Rowlett / UNC) | La mayor enciclopedia histórica de texto mundial de faros. | HTML estático estilo 1998; sin mapa interactivo, sin simulación óptica, sin datos estructurados descargables. |
| **`listoflights.org`** & **`arlhs.com`** (~15.579) | Directorio de fotos vinculado a Admiralty/NGA y tablas para radioaficionados. | Interfaces PHP/HTML de 2000–2005 sin mapa moderno ni capa analítica. |
| **`uslhs.org`** | Inventario de ~400+ lentes Fresnel supervivientes en EE. UU. | Solo EE. UU. y en tablas/páginas estáticas. |
| **Tristan Hotham — *Lighthouses of the World*** (Zenodo `10.5281/zenodo.24134208`, **11 nov 2026**) | Nota/dataset reciente solo sobre **Wikidata** (9.770 con coord., 6.546 fechados). | Sesgo masivo reconocido por el propio autor: **Suecia representa el 26 % de todo el planeta (2.555 faros)** mientras países costeros enteros tienen 0. Sin NGA, USCG, OSM, Fresnel, CV ni cuencas visuales 3D. |

---

## 2. Kill-Test Literario: ¿Alguien Ha Hecho ya «Naufragios Antes y Después de los Faros»?

### 2.1. Literatura Económica e Histórica Previa (1848–2026) — SIN DiD Causal de Naufragios
- **Debate clásico de bienes públicos:** Mill (1848), Samuelson (1964), **Coase (1974, *JLE*)**, Van Zandt (1993), Taylor (2001, *Historical Journal*), Bertrand (2006, *CJE*), Carnis (2013, *Public Choice*), Candela & Geloso (2019, *EJLE*) y **Theresa Levitt (2020, *Technology and Culture*, `10.1353/tech.2020.0035` — la lente de Fresnel exigió escala de capital y convirtió el faro en bien público moderno)**.
- **Historia económica cuantitativa reciente:**
  - **Lindberg (2013, 2015 *EREH*):** gobernanza y tarifas en Suecia (1650–1890); sin naufragios.
  - **Bogart, Dunn, Álvarez-Palau & Shaw-Taylor (2020 *EHR* `10.1111/ehr.13004`; 2021/2022 *Economic Inquiry* `10.1111/ecin.13060`):** velocidades de navegación costera y eficiencia institucional en Inglaterra/Gales usando LAN; **sin DiD causal de naufragios**.
  - **Callais & Geloso (2023 *EER*) y Geloso (2026 *JCE*):** rentas políticas y asignación de faros en EE. UU. (1789–1860); sin naufragios.
  - **Esteban-Oliver, Álvarez-Palau & Martí-Henneberg (2024, *IHE*):** red marítima histórica de España.
  - **Khon Long Chia (2026, SocArXiv `10.31235/osf.io/9h5mw_v1`):** faros y comercio exterior en puertos chinos (correlacional sobre comercio, no naufragios).
  - **Muñoz Guerrero (17 oct 2026, Zenodo `10.5281/zenodo.23435442`):** optimización MCLP de cobertura plana (20 km) en LAN/F-LAN (sin naufragios ni DEM 3D).

### 2.2. EL HALLAZGO CRÍTICO DEL KILL-TEST: Tristan Hotham (26 oct 2026)
- **Referencia:** Hotham, T. (26 oct 2026), *"Did Lighthouses Work? Shipwreck Records before and after First Lighting on the British and Irish Coasts, 1750 to 1913"*, Zenodo `10.5281/zenodo.23674178` (web: `maps.tristanhotham.com/did-lighthouses-work/`, repo: `github.com/Tristan-Hotham/did-lighthouses-work`).
- **Qué hizo (auditado directamente en su `results.json` y `coverage_by_year.csv`):**
  - Parseó 193.562 entradas de listas de Wikipedia en inglés (1750–1913) e hizo *string matching* textual de **179 peligros británicos/irlandeses** (128 faros encendidos 1776–1900; en ventana ±10 años, 41 faros tienen **0 menciones**, sumando apenas 551 menciones antes y 450 después).
  - Aplicó un *stacked Poisson event study* con efectos fijos de sitio y año.
- **Resultado estadístico clave a interiorizar:**
  - **Pico pre-tratamiento del +36,7 % (IC 95 %: +13,8 % a +64,2 %; SE = 0,094)** en los 5 años previos al primer encendido (*Ashenfelter's spike*: se encienden faros justo donde acaban de ocurrir tragedias).
  - La caída bruta ±20 años (−20,7 %) es casi toda regresión a la media; en su *donut DiD* excluyendo los 5 años previos, el efecto cae a **−12,0 % (IC 95 %: −30,9 % a +12,0 %; SE = 0,123)**, no distinguible de cero.
- **Las 5 grietas masivas de Hotham (2026) que dejan intacto el paper de primer nivel (*QJE / REStat / JEH / PNAS*):**
  1. **Colapso artificial de Wikipedia en 1891:** pasa de 3.844 entradas/año en 1880 a 368/año en 1895–1913 al cambiar de páginas mensuales a anuales; además Wikipedia no registra hora, oscuridad ni niebla.
  2. **Cero física espacial ni coordenadas:** *string matching* no sabe si el barco estaba en línea de visión 3D del faro o en sombra topográfica tras un cabo.
  3. **Subpotencia severa:** con 87 faros activos en ±10 años, su IC no descarta ni siquiera una reducción real del 30 %.
  4. **Efecto Peltzman-Jevons (sin denominador de tráfico):** como probaron Bogart et al. (2020), iluminar costas aumentó el tráfico nocturno; si el tráfico nocturno se duplica y la tasa de siniestro por viaje cae a la mitad, el conteo bruto apenas baja.
  5. **Ignora el shock exógeno de lentes de Fresnel** sobre torres ya existentes.

---

## 3. Comparativa Directa: `PharosAtlas` vs. `mapped.earth`

| Dimensión | `mapped.earth` | `PharosAtlas` (Nuestro objetivo) |
|---|---|---|
| **Catálogo** | ~76k luces NGA/NOAA mezcladas con boyas | **~20k–25k faros canónicos deduplicados** (+ filtro opcional de boyas y faros históricos desactivados) |
| **Física y relieve** | Círculos planos sintéticos | **Cuencas visuales 3D en Copernicus DEM 30 m** + curvatura + refracción + sectores IALA + **deslizador Allard de niebla** |
| **Audio** | Ninguno | **Web Audio** de diafono, nautófono, campana y Morse racon |
| **Enciclopedia visual** | Mínima | **Galería «Banderas del Mar»** (LLM + VLM), búsqueda de **faros gemelos DINOv2**, siluetas 1:1 y **laboratorio 3D Fresnel** |
| **Ciencia y patrimonio** | Ninguna | **Dossier causal riguroso**, dataset DOI en *Scientific Data*/*ESSD* y **radar global de erosión costera Sentinel-2** |
