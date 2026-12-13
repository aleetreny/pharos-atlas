# Scouting Competitivo y Estrategia de Producto: 7 Ideas + 3 Wildcards de Webs Ultra-Nicho de Nivel Museo

**Para:** Alejandro Treny  
**Enfoque de producto:** Fusión de los dos polos ya probados en tu portfolio — la obsesión enciclopédica, histórica y visual de *la web de las banderas* + la ingeniería de datos abiertos, rigor científico y capa 3D/forense irreplicable de *FireScope 3D*.  
**Metodología:** Auditoría en vivo de competidores reales, estado actual de las plataformas existentes, verificación de datasets abiertos, volúmenes, APIs, licencias y trampas técnicas/legales (sin suposiciones).

---

## 1. Resumen Ejecutivo y Ranking Definitivo

Antes de bajar al bisturí de cada nicho, esta es la fotografía real tras auditar en vivo las **7 candidatas** y **3 wildcards** que sobrevivieron a nuestro filtro competitivo (descartando otras cuatro por saturación reciente o exceso de solapamiento).

### Matriz Comparativa Global (escala 0–10 por eje · máximo 50)

| Pos. | Idea / Proyecto | Espacio libre / Competencia | Belleza & factor «wow» | Datos abiertos & licencias | Profundidad / *Moat* irreplicable | Tracción / SEO / Viralidad | **Total / 50** | Veredicto |
|---:|---|---:|---:|---:|---:|---:|---:|---|
| **1** | **#1 Archivo Mundial de Faros (*PharosAtlas*)** | 9.0 | 10.0 | 8.5 | 9.5 | 9.5 | **46.5** | **Apuesta #1** |
| **2** | **#7 Canon de 5.000 Años de Eclipses (*UmbraCanon*)** | 8.0 | 9.5 | 10.0 | 9.5 | 9.0 | **46.0** | **Top 2 (Empate técnico)** |
| **3** | **Wildcard A · Diarios de la Era de la Vela 1750–1855 (*LogbookAtlas*)** | 9.5 | 9.5 | 8.5 | 9.0 | 7.5 | **44.0** | **Joya oculta #1** |
| **4** | **Wildcard B · Anillos de la Historia (*DendroAtlas*)** | 9.5 | 8.5 | 9.5 | 9.5 | 7.0 | **44.0** | **Joya oculta #2 (ADN estadístico)** |
| **5** | **#4 Atlas Batimétrico 3D de Naufragios (*WreckAtlas*)** | 8.5 | 9.5 | 7.5 | 8.5 | 9.5 | **43.5** | **Top 3 de las 7 originales** |
| **6** | **Wildcard C · Pueblos Sumergidos y Grandes Presas (*DrownedAtlas*)** | 8.5 | 9.0 | 8.0 | 8.5 | 8.5 | **42.5** | **Puente emocional con FireScope** |
| **7** | **#6 Meteoritos y Cráteres de Impacto (*ImpactAtlas*)** | 7.5 | 8.5 | 7.5 | 8.5 | 8.0 | **40.0** | **Sólida, pero cráteres ya cubiertos** |
| **8** | **#3 Atlas 3D de Volcanes (*VolcanoScope*)** | 5.0 | 8.5 | 9.5 | 8.0 | 7.5 | **38.5** | **Pisa FireScope + Smithsonian E3** |
| **9** | **#5 Archivo Histórico de Metros (1863–2026)** | 5.5 | 8.0 | 7.0 | 7.5 | 8.5 | **36.5** | **Más saturado de lo que parece** |
| **10** | **#2 Fronteras Muertas y Enclaves (*BorderAtlas*)** | 6.0 | 8.0 | 5.0 | 7.0 | 8.5 | **34.5** | **Trampas de licencias y competencia** |

---

## 2. Auditoría en Vivo de las 7 Ideas Candidatas

### Idea 1 · El Archivo Mundial de Faros (*PharosAtlas / Lighthouses of the World*)
**Puntuación: 46.5 / 50 — Apuesta #1**

#### Auditoría competitiva real
El ecosistema actual está partido en trozos anacrónicos; **nadie ha unido enciclopedia, mapa nocturno animado y física óptica en un producto moderno**:
- **`ibiblio.org/lighthouse` (*The Lighthouse Directory*, Russ Rowlett / UNC):** Es la biblia histórica mundial con decenas de miles de faros, notas arquitectónicas y enlaces a fotos, pero sigue siendo HTML estático estilo 1998. No tiene mapa interactivo, ni buscador espacial real, ni simulación lumínica, ni comparadores.
- **`listoflights.org`:** Gran catálogo visual vinculado a los listados oficiales (Admiralty/NGA), pero con interfaz PHP de mediados de los 2000, nula interactividad y cero narrativa histórica/física.
- **`geodienst.github.io/lighthousemap/` (Universidad de Groningen):** Proyecto open-source muy viral en su día que renderiza círculos parpadeantes en Leaflet leyendo etiquetas `seamark:light:sequence` de OpenStreetMap. **Limitaciones críticas:** depende al 100 % de voluntarios de OSM (muy denso en Europa del Norte/Oeste, desértico en medio planeta), carece de fichas históricas, no modela lentes de Fresnel, no calcula horizontes ni relieve 3D, ni cruza naufragios.
- **`mapped.earth` (Aaron Becker, *Lighthouses of the World*):** Visualización de ~76.000 luces NOAA/NGA en 29 regiones costeras, concebida como obra/póster de visualización de datos, no como atlas-enciclopedia explorable.
- **`arlhs.com` (WLOL):** Catálogo de ~15.579 faros en tablas HTML espartanas pensado para radioaficionados.
- **`uslhs.org` (US Lighthouse Society):** Excelente inventario de ~400+ lentes Fresnel clásicas supervivientes en EE. UU., pero limitado a EE. UU. y encerrado en listados estáticos.
- **`luminousseacharts.co.uk`:** Producto físico (cuadros LED de pared), no una web enciclopédica.

**Diagnóstico del vacío:** **Vacío brutal.** Existe una demanda cultural, turística, náutica y arquitectónica gigantesca servida hoy por páginas de hace 25 años y un experimento de puntos en Leaflet.

#### Auditoría de datos abiertos, volumen y trampas
- **NGA *List of Lights, Radio Aids and Fog Signals* (`msi.nga.mil/api/publications/ngalol`):** Tiene API REST oficial con salida JSON/XML/CSV (además de los 7 volúmenes PDF Pub. 110–116) con **~70.000–85.000 ayudas internacionales**. **Licencia: Dominio Público** (obra federal de EE. UU., 17 U.S.C. § 105).
- **USCG *Light List* (`navcen.uscg.gov`):** Descarga semanal en **XML** de los 7 volúmenes de EE. UU. (decenas de miles de luces). **Licencia: Dominio Público.**
- **OpenStreetMap Seamark (`man_made=lighthouse`, `seamark:light:*`):** Geometría de torres, arcos de sectores coloreados (`sector_start`/`sector_end`), altura y tipología. **Licencia: ODbL** (atribución + compartir derivados de la capa OSM).
- **Wikidata + Wikimedia Commons:** Fotos libres, año de construcción, arquitecto, material, altura de torre, patrimonio. **Licencia: CC0 / CC BY-SA.**
- **UKHO Wrecks & Obstructions (OGL v3.0) + NOAA Wrecks (Dominio Público):** Permite vincular cada faro con los naufragios históricos de su radio de acción.
- **Trampas reales a resolver:**
  1. **Ruido de boyas y balizas menores:** NGA + USCG suman >120.000 luces, pero ~80 % son boyas de canal, espigones de puerto o balizas en postes. Separar y deduplicar los **~15.000–25.000 faros reales y grandes luces costeras** (cruzando NGA/USCG + OSM `man_made=lighthouse` + ARLHS + Wikidata) es un trabajo serio de ingeniería de datos.
  2. **Parsing del estándar IALA:** Las cadenas de características lumínicas son crípticas (`Al Fl(2+1) WRG 15s`, sectores ocultantes, isofase, Morse, sectores direccionales). Requiere un compilador/máquina de estados determinista al milisegundo.
  3. **Lentes de Fresnel:** No existe una única tabla mundial limpia de lentes Fresnel por faro; hay que fusionar USLHS, Wikidata, Base Mérimée (Francia) y archivos nacionales para los ~1.500–3.000 faros históricos más notables.

#### La capa súper profunda irreplicable (*Moat*)
1. **Motor Óptico Global en Tiempo Real (WebGL nocturno):** Un mapa oceánico oscuro donde miles de faros parpadean en fase real al milisegundo con sus **sectores reales de peligro/seguridad en blanco, rojo y verde**, más un **sintetizador de señales acústicas de niebla** (diafono, nautófono, códigos Morse de racon) reproducible al acercarse a un cabo.
2. **Física Real de Alcance y Visibilidad (no círculos falsos):** Calcular simultáneamente el **alcance geográfico** (curvatura terrestre + refracción atmosférica + **cuenca visual 3D sobre Copernicus DEM** para que cabos, islotes y acantilados proyecten sombras reales sobre el mar) y el **alcance luminoso** mediante la **Ley de Allard y Blondel-Rey**, con un control de visibilidad meteorológica (de noche despejada de 20 millas náuticas a galerna con 0,5 millas).
3. **Laboratorio 3D de Óptica Fresnel y Comparador Arquitectónico 1:1:** Sección interactiva de prismas catadióptricos (orden 1 hiperradial hasta orden 6, flotadores de mercurio, candelas efectivas) + comparador de siluetas a escala real (Faro de Alejandría, Torre de Hércules, Cordouan, Eddystone, Fastnet, Ar-Men, Jeddah).
4. **Memoria Marítima y Naufragios:** Para cada faro costero, línea temporal comparando naufragios ocurridos antes y después de su encendido (Costa da Morte, Finisterre, Lizard Point, Cabo Hatteras), convirtiendo cada ficha en un dossier forense descargable al estilo FireScope.

---

### Idea 2 · Atlas de Fronteras Muertas y Enclaves Imposibles (*BorderAtlas*)
**Puntuación: 34.5 / 50 — Descartar el enfoque «macro-fronteras»; solo viable si se reconvierte en micro-enciclopedia de anomalías**

#### Auditoría competitiva real
Aquí hay **dos mercados totalmente distintos** mezclados en una misma idea:
- **Evolución macro de fronteras históricas (imperios/países):** **Mercado saturado.**
  - **`chronas.org`:** Open-source con 5.000 años de fronteras, religiones, culturas y Wikipedia integrada (aunque sufre inestabilidad ocasional y polígonos simplificados).
  - **`geacron.com`:** Atlas vectorial de 3000 a. C. al presente, feo pero muy asentado en educación/SEO.
  - **`runningreality.org`:** Modelo histórico amplísimo (3000 a. C.–hoy) con fronteras, ciudades, carreteras y ejércitos.
  - **`omniatlas.com`:** Cartografía política paso a paso extraordinariamente rigurosa y limpia creada por Rick Westera (limitada a regiones/hitos concretos, pero referente visual).
  - **`openhistoricalmap.org`:** Infraestructura OSM dedicada específicamente a historia.
- **Anomalías fronterizas (enclaves, exclaves, condominios, tierras de nadie, hitos y tratados):** **Vacío estético total.** La gran referencia mundial sigue siendo **`geosite.jankrogh.com` / `exclave.eu`**, una web personal de finales de los 90 en HTML puro con textos, tablas y fotos de campo impecables pero sin mapa vectorial moderno ni visualización comparativa.

#### Auditoría de datos abiertos, volumen y trampas (LA MAYOR TRAMPA LEGAL DE LAS 7)
- **CShapes 2.0:** Cubre solo **1886–2019** (nada de Edad Moderna ni Antigüedad) y tiene licencia **CC BY-NC-SA 4.0 (No Comercial)**. Si mañana pones patrocinadores, anuncios o vendes láminas/exportaciones, incumples licencia.
- **`aourednik/historical-basemaps`:** Licencia **GPL-3.0** (copyleft fuerte), apenas ~50 cortes temporales gruesos, bordes muy aproximados y **cero enclaves**.
- **OpenHistoricalMap:** Libre (ODbL/CC0), pero con cobertura muy desigual y enormes lagunas en enclaves históricos.
- **OSM `admin_level=2` + Wikidata:** Excelente precisión para enclaves *vivos* (Baarle-Hertog/Nassau, Llívia, Jungholz, Büsingen, Campione d'Italia, Bir Tawil, Isla de los Faisanes, Valle de Ferganá), pero los enclaves *muertos* (Dahala Khagrabari pre-2015, Couto Misto, Moresnet Neutral, Steinstücken, mosaico del Sacro Imperio) **no existen en un dataset descargable limpio**; requieren digitalización histórica manual uno por uno.

#### La capa súper profunda irreplicable (*Moat*)
Solo tendría moat real si **abandonaras el mapa mundial de imperios** y te centraras al 100 % en **«La Enciclopedia Forense de Fronteras Imposibles»**: zoom a nivel de calle sobre ortofoto/catastro (ver qué mitad de una casa en Baarle es Bélgica y cuál Países Bajos), reconstrucción vectorial de los ~300–500 enclaves/condominios/tratados desaparecidos con el **texto literal de la cláusula del tratado** (Paz de los Pirineos 1659, Congreso de Viena 1815, Acuerdo India–Bangladés 2015) resaltando el tramo exacto que dibujó cada artículo, y una capa de mojones/trifinios históricos. Aun así, su ventaja sería **editorial/artesanal** y de escala finita, mucho más laboriosa de curar a mano y con menor profundidad técnica/física que tus opciones ganadoras.

---

### Idea 3 · Atlas 3D de Todos los Volcanes y 10.000 Años de Erupciones (*VolcanoScope / CalderaAtlas*)
**Puntuación: 38.5 / 50 — Datos impecables, pero mal movimiento estratégico (pisa a FireScope 3D y choca con Smithsonian E3)**

#### Auditoría competitiva real
- **Smithsonian GVP (`volcano.si.edu`) + *Eruptions, Earthquakes & Emissions* (`volcano.si.edu/E3`):** El propio Smithsonian, junto a Axis Maps, ya construyó una app web **en globo 3D Cesium** que anima erupciones del Smithsonian + terremotos USGS + plumas de SO2 satelitales de la NASA (desde 1960), además de fichas científicas muy completas por volcán.
- **`volcanodiscovery.com`:** Monstruo de tráfico SEO mundial para cualquier volcán activo o erupción en curso, con mapas interactivos, boletines sísmicos y cobertura diaria (interfaz sobrecargada de publicidad, pero dificilísima de desbancar en búsquedas de actualidad).
- **USGS Volcano Hazards / Global Volcano Model / WOVOdat:** Dashboards oficiales muy consolidados.

#### Auditoría de datos abiertos, volumen y trampas
Es probablemente **el ecosistema de datos abiertos más limpio junto con Eclipses**:
- **Smithsonian GVP (*Volcanoes of the World*):** ~1.422–1.500 volcanes del Holoceno (+ ~1.200 del Pleistoceno) y >10.000 erupciones documentadas. Descargable en Excel/CSV y vía servicio oficial **WFS GeoServer** (`webservices.volcano.si.edu/geoserver/GVP-VOTW/wfs`), uso abierto con atribución.
- **LaMEVE (VOGRIPA):** Grandes erupciones explosivas (M ≥ 4) con volúmenes de tefra.
- **`eVolv2k` (Sigl & Toohey):** Inyecciones de azufre estratosférico en testigos de hielo (500 a. C.–1900 d. C., CC BY 4.0).
- **USGS Earthquakes API + NASA FIRMS + Copernicus DEM + Sentinel-2:** Todo Dominio Público / abierto.
- **Trampa principal (no técnica, sino de portfolio):** Se parece demasiado a **FireScope 3D** (relieve 3D + Sentinel-2 antes/después + catálogo científico de eventos naturales + fichas forenses). En lugar de abrir una segunda categoría icónica, arriesgarías quedar encasillado en «el de los mapas 3D de desastres».

#### La capa súper profunda irreplicable (*Moat*)
Superar a Smithsonian E3 (que solo arranca en 1960) construyendo los **11.700 años completos del Holoceno** cruzados con `eVolv2k` (impacto climático global de Tambora, Samalas, Laki, Huaynaputina), **comparador volumétrico 3D de calderas y conos de tefra a escala 1:1** (poner la caldera de Santorini, Yellowstone, Teide, Krakatoa y Tajogaite lado a lado) y detección automática de anomalías térmicas SWIR en Sentinel-2. Sólido, pero estratégicamente inferior al Top 3.

---

### Idea 4 · Atlas Batimétrico 3D de Naufragios Históricos (*WreckAtlas*)
**Puntuación: 43.5 / 50 — Top 3 entre las 7 originales (y gigante viral)**

#### Auditoría competitiva real
- **`wrecksite.eu`:** El gigante absoluto en volumen (**~224.850 pecios**, >192.700 posiciones). **Grieta competitiva masiva:** diseño anticuado de los 2000, tablas densas, **paywall («suscripciones Hydro» por región)** para desbloquear capas hidrográficas completas y posiciones detalladas, cero batimetría 3D, cero comparadores visuales de eslora/profundidad y nula narrativa tipo museo.
- **`uboat.net`:** Referencia enciclopédica increíble de submarinos alemanes (~1.100 U-boats, ~765 perdidos en WWII) y mercantes hundidos, pero en HTML clásico sin mapa 3D.
- **`oxrep.classics.ox.ac.uk` (Oxford Roman Economy Project):** Base de datos académica de pecios antiguos del Mediterráneo y Europa hasta 1500 d. C., presentada como tabla web sobria + ZIP descargable.
- **ArcGIS Living Shipwrecks 3D / Sketchfab Maritime Archaeology Trust:** Vitrina espectacular pero solo de unos pocos cientos de pecios concretos con fotogrametría, no un atlas mundial unificado.

**Diagnóstico del vacío:** **Vacío enorme en experiencia, estética y gratuidad.** Existe el deseo masivo del público (Titanic, Bismarck, galeones, WWII, barcos romanos) pero el líder cobra paywall por tablas feas.

#### Auditoría de datos abiertos, volumen y trampas
- **UKHO *Wrecks and Obstructions* (ADMIRALTY Marine Data Portal / EMODnet):** **Gran hallazgo verificado.** Más de **94.000 pecios globales** (cartografiados y no cartografiados) descargables **gratis** bajo **Open Government Licence v3.0 (OGL)** — permite reutilización incluso comercial con atribución. Incluye `NAME`, `NATIONALITY`, `VESSEL_TYPE`, `TONNAGE/DIMENSIONS`, `DATE_LOSS`, `LEAST_DEPTH` y el campo narrativo **`CIRCUMSTANCES_OF_LOSS`**.
- **NOAA *Wrecks and Obstructions* (AWOIS + ENC):** Decenas de miles de registros costeros de EE. UU. en Shapefile/GeoJSON vía NOAA/MarineCadastre (**Dominio Público**).
- **OXREP Ancient Shipwrecks:** ~1.700 pecios antiguos descargables en ZIP (con carga de ánforas/mármol, época y rango de profundidad; nota: coordenadas intencionadamente generalizadas para evitar expolio).
- **GEBCO + EMODnet Bathymetry:** Batimetría global abierta (GEBCO) y europea de mayor resolución (EMODnet).
- **Dos trampas críticas verificadas:**
  1. **La trampa de la resolución batimétrica:** **GEBCO global tiene paso de 15 segundos de arco (~450 m por píxel en el ecuador)**. En el 90 % del océano, un buque de 150 m es un punto sobre una ladera suavizada de medio kilómetro: verás cañones submarinos, dorsales, fosas y taludes continentales en 3D (espectacular a escala macro), pero **no el casco del pecio en el relieve**. Solo EMODnet (~115 m en Europa) y parches dispersos de sonar multihaz NOAA dan más detalle. Nunca vendas «3D del barco en el fondo» salvo donde existan modelos reales.
  2. **Limpieza hidrográfica pesada:** Gran parte de los 94.000 puntos UKHO son obstrucciones menores, pecios «DEAD» (desguazados o desaparecidos) o barcos sin nombre. Hay que construir un pipeline serio de filtrado, deduplicación (UKHO + NOAA + Wikidata) y curación de los ~5.000–15.000 pecios con historia documentada.

#### La capa súper profunda irreplicable (*Moat*)
1. **El mayor archivo abierto y gratuito de pecios (>110.000 registros sin paywall):** Limpio, deduplicado y cruzado con rutas históricas, causas de hundimiento (torpedo, tormenta, arrecife, combate, mina) y bandera.
2. **La Columna Abisal Interactiva (0 m a 6.895 m):** Visualización vertical 1:1 desde aguas someras hasta el *USS Samuel B. Roberts* (el pecio más profundo hallado), mostrando zonas de luz (fótica, crepuscular, batial, abisal, hadal), **presión hidrostática en atmósferas**, límite de buceo recreativo/técnico/ROV y **siluetas a escala exacta 1:1** comparando un barco romano de ánforas, un galeón español, el *Titanic*, el *Bismarck* y el *Yamato*.
3. **Capas Geohistóricas de «Cementerios Marinos»:** Batalla del Atlántico (convoyes y manadas de U-boats), Carrera de Indias, Costa da Morte, Goodwin Sands, Ironbottom Sound, Laguna de Truk, superpuestas al relieve oceánico GEBCO 3D (arrecifes, montes submarinos, corrientes).
4. **Vitrina Fotogramétrica 3D Embebida:** Integrar escaneos 3D abiertos (Maritime Archaeology Trust / NOAA / Sketchfab CC) en los ~150–200 pecios emblemáticos que sí poseen escaneo real.

---

### Idea 5 · El Archivo Histórico de Todos los Metros del Mundo (1863–2026)
**Puntuación: 36.5 / 50 — Nicho apasionante, pero demasiado cubierto por herramientas modernas**

#### Auditoría competitiva real
Al auditar en vivo aparecen **muchos más incumbentes sólidos** de lo que parecía sobre el papel:
- **`citylines.co`:** Plataforma open-source (código MIT, datos ODbL) activa y mantenida que **ya ofrece exactamente un deslizador histórico año a año** de sistemas de metro y ferrocarril urbano del mundo. Su punto débil es una interfaz sobria/crowdsourced y huecos fuera de las ~60 grandes capitales.
- **`metrolinemap.com`:** Mapa interactivo moderno y muy limpio de casi todos los metros pesados del mundo superpuestos a geografía real (OSM), con información de estaciones y transbordos.
- **`thetransportpolitic.com/transitexplorer`:** Mapa global interactivo de líneas existentes, en construcción y propuestas.
- **`cartometro.com`:** Atlas cartográfico de precisión obsesiva (vías, agujas, cocheras, andenes) para grandes redes europeas y mundiales.
- **`urbanrail.net`:** Directorio enciclopédico insuperable de fechas de apertura (aunque HTML de los 90).
- **Proyectos complementarios fuertes:** *Subway Systems at the Same Scale* (Neil Freeman), `railsmaps.com`, `openrailwaymap.org`, `metrodreamin.com`, `transitcosts.com` (NYU).

#### Auditoría de datos abiertos, volumen y trampas
- **Citylines.co (`citylines.co/data`):** Esquema relacional excelente (`cities`, `systems`, `lines`, `sections`, `stations` con años de apertura/cierre) bajo **ODbL** (share-alike). **Trampa:** Al ser colaborativo, muchas ciudades medias y la explosión de ~45 metros chinos (2008–2026) o redes indias tienen fechas de apertura incompletas o geometrías desiguales.
- **OSM + Wikidata:** Muy buenos para la red actual, pero **profundidad real de estaciones** (metros bajo rasante), **estaciones fantasma** y **arquitectura** casi no existen estructurados a escala global; requerirían meses de curación manual.

#### La capa súper profunda irreplicable (*Moat*)
Un **comparador topológico y geográfico 1:1 en vivo** (arrastrar el metro de Tokio encima de Madrid o Nueva York a la misma escala + animación sincronizada 1863–2026 viendo la carrera global de kilómetros), más métricas reales de teoría de grafos (conectividad, centralidad, densidad por millón de habitantes, cobertura caminable a 500 m usando datos de población WorldPop/GHSL) y una sección subterránea en corte vertical de profundidades extremas (Arsenalna en Kiev a -105,5 m, Hongyancun en Chongqing a -116 m). Es bonito y viral en comunidad urbanista, pero **parte desde detrás de `citylines.co` y `metrolinemap.com`** en el corazón mismo de la propuesta.

---

### Idea 6 · El Archivo Global de Meteoritos y Cráteres de Impacto (*ImpactAtlas*)
**Puntuación: 40.0 / 50 — Muy atractiva en la fusión de 4 capas, pero el nicho de cráteres ya tiene reemplazos modernos**

#### Auditoría competitiva real (hallazgo clave en vivo)
- **Cráteres (`passc.net` ha sido relevado):** La vieja *Earth Impact Database* de `passc.net` está en modo legado, **pero ya existen dos sucesores modernos y científicos** liderados por los mayores expertos mundiales (Gordon Osinski, Thomas Kenkmann, Markus Schmieder):
  - **`impact.uwo.ca/map/` (*Impact Earth Database*, Western University):** Mapa interactivo moderno de estructuras de impacto confirmadas y depósitos de impacto (tectitas/esférulas).
  - **`impact-craters.com` (*Terrestrial Impact Craters*):** Base dedicada y actualizada hasta descubrimientos recientes (incluidos Jinlin 2025 en China y Uhackatik 2026 en Canadá).
- **Meteoritos (`lpi.usra.edu/meteor` — *Meteoritical Bulletin Database*):** **Aquí sí hay un abismo de UX.** Más de **70.000–75.000 meteoritos aprobados** (3.646 aprobados solo en 2024 y 1.944 en 2025) atrapados en un formulario web de finales de los 90 sin mapa interactivo moderno ni exploración mineralógica visual.
- **Bólidos satelitales y redes ópticas:** `cneos.jpl.nasa.gov/fireballs` muestra un mapa minimalista rudimentario (~1.000+ eventos desde 1988); la **Global Meteor Network (GMN)** publica **millones de órbitas meteóricas en abierto (CC BY 4.0)** sin una gran web museística para el gran público.
- **`neal.fun/asteroid-launcher`:** Juguete viral fantástico pero 100 % ficticio; cero archivo científico real.

#### Auditoría de datos abiertos, volumen y trampas
- **TRAMPA CRÍTICA #1 (El dataset famoso de NASA/Kaggle está congelado en 2013):** La exportación *Meteorite Landings* de NASA Open Data (~34.500–45.700 filas) lleva más de una década sin actualizarse y pierde >30.000 meteoritos recientes. Hay que extraer periódicamente del **Meteoritical Bulletin Database (LPI)** — que es público y abierto para ciencia/educación, pero **no tiene API REST moderna** y aplica límites de servidor/exportación (requiere extracción respetuosa y cacheada).
- **TRAMPA #2 (Sesgo geográfico extremo):** ~65–70 % de los 75.000 meteoritos son hallazgos concentrados en la **Antártida** y desiertos de **Omán / Noroeste de África (NWA)** (muchos sin coordenadas exactas). Solo ~1.200–1.400 son **caídas presenciadas**, que son las verdaderamente ricas en historia.
- **Cráteres confirmados:** Apenas **~190–210 estructuras confirmadas** en toda la Tierra (y muchas están enterradas bajo sedimentos, como Chicxulub o Chesapeake, por lo que en Sentinel-2 no se ve nada sin anomalías gravimétricas).
- **NASA CNEOS Fireballs (`ssd-api.jpl.nasa.gov/fireball.api`):** API JSON impecable, Dominio Público.
- **Global Meteor Network (GMN):** Millones de registros desde 2018, **CC BY 4.0** (incluso en formato Parquet en Hugging Face y Python API).

#### La capa súper profunda irreplicable (*Moat*)
Convertirse en la única web que traza **el linaje completo del espacio a la roca**: (1) los ~200 cráteres en 3D DEM + Sentinel-2 + **capas de anomalía gravimétrica de Bouguer** para desnudar cráteres enterrados invisibles como Chicxulub; (2) el **árbol genealógico mineralógico e isotópico** de los 75.000 meteoritos (agrupando lunares, marcianos SNC, eucritas/howarditas de Vesta, condritas carbonáceas y sideritos metálicos hasta su cuerpo progenitor); (3) **crónica forense de las ~1.300 caídas observadas** (Ensisheim 1492, L'Aigle 1803, Tunguska 1908, Chelyabinsk 2013) con campos de dispersión (*strewn fields*) y vectores 3D de explosión atmosférica CNEOS; y (4) radiantes orbitales reales de la GMN. Muy buena idea, aunque la existencia de `impact.uwo.ca/map` y el sesgo desierto/Antártida en meteoritos le restan algo de pegada frente al Top 2.

---

### Idea 7 · El Canon Histórico de 5.000 Años de Eclipses Solares (2000 a. C. – 3000 d. C.) (*UmbraCanon*)
**Puntuación: 46.0 / 50 — Top 2 absoluto (y #1 en relación rigor matemático / simplicidad de infraestructura)**

#### Auditoría competitiva real
- **`xjubier.free.fr` (Xavier Jubier):** La leyenda entre cazadores de eclipses por su precisión callejera y correcciones del limbo lunar. **Pero** su estética es Google Maps de 2006, no tiene globo 3D, no permite consultar los 11.898 eclipses para cualquier ciudad ni explorar la genealogía de Saros.
- **`eclipse.gsfc.nasa.gov` / `eclipsewise.com` (Fred Espenak, 1953–2025):** La referencia científica histórica (tras el fallecimiento de Fred Espenak en 2025, `eclipsewise.com` funciona como archivo preservado). Todo tablas HTML estáticas y mapas PNG/GIF antiguos.
- **`timeanddate.com/eclipse`:** El gigante de tráfico SEO para eclipses próximos con animaciones claras y streaming, **pero** lleno de anuncios, acotado en sus fichas locales estándar a una ventana limitada de siglos (~1900–2199), sin globo 3D analítico de 5 milenios, sin simulación de incertidumbre histórica de rotación terrestre (ΔT) y sin perfil topográfico lunar LOLA para perlas de Baily.
- **`eclipses.ign.es` (IGN España):** Muy buen portal oficial, pero limitado exclusivamente al triplete ibérico 2026–2028.
- **`eclipsophile.com` (Jay Anderson) y `eclipse-maps.com` (Michael Zeiler):** Referentes de climatología nubosa y cartografía impresa, no motores interactivos globales de 5.000 años.

**Diagnóstico del vacío:** **Vacío clamoroso en la gama alta.** Entre las páginas académicas de 2005 (`xjubier`, `eclipsewise`) y la web generalista con banners (`timeanddate`), **no existe el gran Canon 3D computacional de 5 milenios**.

#### Auditoría de datos abiertos, volumen y trampas (EL DATASET MÁS LIMPIO Y ELEGANTE)
- **NASA *Five Millennium Canon* — Elementos Besselianos (`eclipse.gsfc.nasa.gov/eclipse_besselian_from_mysqldump2.csv` + repositorios JSON en GitHub):** Los **11.898 eclipses solares** desde -1999 hasta +3000 caben completos en **menos de 3 MB** de coeficientes polinómicos en **Dominio Público**. Todo se calcula en el cliente en tiempo real a 60 FPS sin pagar servidores pesados ni raspar webs.
- **NASA LRO LOLA / Kaguya LALT (Dominio Público):** Modelos altimétricos láser de la Luna para calcular la forma real irregular (poligonal, no elíptica) de la umbra y simular las **perlas de Baily** provocadas por valles y montañas lunares concretos.
- **Modelos de ΔT (Stephenson, Morrison & Hohenkerk 2016):** Fórmulas abiertas y peer-reviewed para modelar el frenado secular de la rotación terrestre y su banda de incertidumbre histórica.
- **Copernicus DEM + ERA5 Cloud Climatology:** Relieve terrestre 3D (clave para horizontes bajos) + probabilidad histórica de cielos despejados.
- **Trampa / matiz estratégico a considerar:**
  1. En búsquedas rápidas de eclipses próximos («hora eclipse Madrid»), competir en SEO puro con `timeanddate` e `ign.es` cuesta esfuerzo; el terreno imbatible es la **búsqueda milenaria + profundidad científica + experiencia 3D + planificación de precisión**.
  2. **Ventana temporal del triplete ibérico:** Incluso más allá del total del 12 de agosto de 2026, el **2 de agosto de 2027** cruza el Estrecho/Cádiz/Ceuta/Melilla y alcanza **6 min 22 s de totalidad en Luxor** (el más largo en tierra firme del siglo XXI), seguido del **anular del 26 de enero de 2028 en España** y el **total del 22 de julio de 2028 en Sídney/Australia**. Esto garantiza 2+ años de picos virales orgánicos sobre una base de 5.000 años que es evergreen para siempre.

#### La capa súper profunda irreplicable (*Moat*)
1. **Motor Computacional Besseliano + Limbo Lunar LOLA en Globo 3D:** No pintas líneas precalculadas; resuelves en el navegador la intersección real del cono de sombra lunar (con montañas lunares reales!) contra el elipsoide WGS84 y el relieve 3D. Al hacer clic en cualquier coordenada, pasas al **Simulador de Cielo y Perlas de Baily** indicando exactamente por qué cráter/valle del borde lunar asoma el último rayo de sol.
2. **Biografía de 5.000 Años de Cualquier Lugar de la Tierra:** Escribes cualquier pueblo o coordenada (Madrid, Babilonia, Roma, Tenochtitlán, tu aldea) y en 50 ms reconstruyes **todos los eclipses totales, anulares e híbridos en 5 milenios**, el tiempo medio entre totalidades en ese punto y un mapa global de «suerte astronómica».
3. **El Deslizador Científico de Incertidumbre ΔT para la Antigüedad (joya para tu perfil estadístico):** En eclipses históricos (Tales 585 a. C., Nínive 763 a. C., Ugarit 1223 a. C., Batalla de Stiklestad 1030 d. C.), permites variar ΔT dentro del intervalo de confianza de Stephenson–Morrison–Hohenkerk (2016) y ver en vivo cómo la franja de sombra se desplaza cientos de kilómetros hacia el este u oeste — explicando visualmente cómo las tablillas cuneiformes permitieron medir cuánto se frena la Tierra.
4. **Catedral Genealógica de Series de Saros:** Árbol orbital interactivo de todas las ~180 series de Saros (~1.300 años de vida cada una, naciendo en un polo y muriendo en el opuesto) mostrando padres, hijos y ciclos Exeligmos (54 años y 33 días).
5. **Modo Cazador con Horizonte 3D Real + Climatología ERA5:** Para eclipses rasantes (como el atardecer de España 2026 o horizontes montañosos en 2027–2028), calcula automáticamente el **perfil de horizonte 3D con Copernicus DEM** para advertir si una sierra tapa el sol justo en la totalidad.

---

## 3. Bonus: 3 *Wildcards* Brutales Verificadas en Vivo

Antes de elegir estas 3, auditamos en vivo y **descartamos 4 wildcards tentadoras** por rigor competitivo:
- *Fortalezas abaluartadas / Star Forts*: **`thestarfortarchive.com`** ya lanzó un atlas global interactivo bastante sólido con miles de fortalezas.
- *Calzadas romanas*: **`itiner-e.org`** se publicó en *Nature Scientific Data* a finales de 2025 mapeando 299.171 km en abierto; entrar justo después sería ir a rebufo.
- *Glaciares en retirada (RGI 7.0 + WGMS)*: Datos espectaculares (275.000 glaciares), pero ya existe `globalglaciercasualtylist.org` (2024–2025) y repite demasiado el formato climático Sentinel-2 de *FireScope 3D*.
- *Sistemas de escritura y alfabetos*: Muy bonito y cercano a *Banderas*, pero **`worldswritingsystems.org`**, **`endangeredalphabets.com`**, **`scriptsource.org`** y **`omniglot.com`** cubren ya gran parte del espectro (solo quedaría libre un árbol filogenético interactivo tipo *OneZoom* para escrituras).

Las **3 wildcards que SÍ pasaron todos los filtros** son auténticas joyas sin dueño moderno:

### Wildcard A · *LogbookAtlas / VelaAtlas*: El Archivo Vivo de los Diarios de Navegación de la Era de la Vela (1750–1855)
**Puntuación: 44.0 / 50 — Espacio libre casi total + poesía visual + herencia hispana y global**

- **Competencia real:** **Desierto absoluto en web moderna.** Solo existen un viejo *ArcGIS StoryMap* de la Library of Congress, las animaciones estáticas de Ben Schmidt (2012) y archivos crudos en Kaggle/DANS. Nadie ha creado el gran museo interactivo de los océanos a vela.
- **Datos abiertos verificados:**
  - **CLIWOC 2.1:** **~287.000 observaciones diarias reales** transcritas de cuadernos de bitácora de buques **españoles (Archivo General de Indias / Carrera de Indias / Galeón de Manila)**, británicos (Royal Navy), holandeses (VOC) y franceses entre 1750 y 1850. Abierto (TSV/GeoPackage/CSV).
  - **ICOADS + OldWeather:** Ampliación masiva de registros marinos pre-industriales (Dominio Público / abierto).
- **El *Moat* irreplicable:**
  1. Reconstruir trayectorias individuales de miles de navíos (*Santísima Trinidad*, *HMS Beagle*, Indiamen holandeses, correos de Indias) sobre un océano donde **las líneas de viento alisios y los Cuarenta Rugientes emergen en WebGL directamente de las anotaciones de los pilotos**.
  2. **Traductor Histórico de Términos Náuticos a Física Beaufort:** El dataset conserva los términos arcaicos originales de cada armada (*«viento bonancible»*, *«galerna»*, *«frescachón»*, *«hard gale»*, *«stijve koelte»*) traducidos a m/s reales.
  3. Cruce con grandes batallas navales (Trafalgar 1805, Cabo San Vicente), avistamientos de icebergs, motines, tormentas extremas y comparador de tiempos de travesía vela vs vapor vs portacontenedores actual.
- **Contrapartida:** Viralidad bestial en cultura, historia, Hacker News y prensa, pero SEO diario más de nicho que Faros o Naufragios.

### Wildcard B · *DendroAtlas / ChronosTree*: El Archivo de los Anillos de la Historia (2.000 Años de Clima, Sequías e Inviernos Volcánicos)
**Puntuación: 44.0 / 50 — La joya intelectual definitiva para el ADN estadístico + histórico**

- **Competencia real:** **Vacío casi total.** El visor web original del *Old World Drought Atlas* (OWDA) entró en **modo legacy**; la base mundial ITRDB es un formulario GIS espartano de NOAA; *PaleoPresto* es un graficador académico básico. Nadie ha unido dendrocronología, testigos de hielo e historia humana en una experiencia de museo.
- **Datos abiertos verificados (100 % limpios y sin trampas):**
  - **NOAA ITRDB (*International Tree-Ring Data Bank*):** **5.000–6.000 cronologías** de anillos de árboles en 6 continentes (**Dominio Público**).
  - **Atlas Continentales de Sequía (OWDA 0–2012 d. C., NADA, MADA, SADA, ANZDA):** Rejillas anuales (0,5°) del índice de sequía PDSI durante dos milenios (**NOAA abierto**).
  - **`eVolv2k` (Sigl & Toohey, Pangaea):** Inyecciones volcánicas de azufre estratosférico medidas en testigos de hielo de Groenlandia y Antártida de **500 a. C. a 1900 d. C.** (**CC BY 4.0**).
- **El *Moat* irreplicable:**
  1. **Deslizador de 2.000 años sincronizado en 3 pistas:** mapa de sequía/humedad continental + espectro de azufre estratosférico en hielo polar + **sección transversal generativa de un tronco de árbol real** cuyos anillos se estrechan en directo cuando pasas por el **Invierno Volcánico de 536 d. C.**, **Samalas 1257**, la **Gran Hambruna de 1315–1317**, la **Megasequía Europea de 1540**, el colapso maya/anasazi o el **Año sin Verano de 1816 (Tambora)**.
  2. **Motor de atribución estadística historia–clima:** Correlacionar anomalías de crecimiento con hambrunas, pestes, revueltas y migraciones documentadas, además de mapear los **árboles milenarios vivos** que fueron testigos físicos de esos siglos.
- **Contrapartida:** Nivel de prestigio brutal (prensa tipo *NYT/Quanta/El País*, historiadores, HN), pero búsqueda orgánica más especializada.

### Wildcard C · *DrownedAtlas / Mundo Sumergido*: Atlas Global de Pueblos Sumergidos, Grandes Presas y Ruinas que Emergen con la Sequía
**Puntuación: 42.5 / 50 — Altísima carga emocional + reutilización inteligente de tu stack satelital**

- **Competencia real:** El único referente visible es **`drownedtowns.com`** (Boise State University), un proyecto académico de historia pública que cataloga apenas **639 pueblos desplazados y 372 presas** (con fuerte sesgo a EE. UU.), sin satélite, sin 3D y sin monitorización de sequías.
- **Datos abiertos verificados:**
  - **Global Dam Watch (GDW v1.0, lanzado en 2024):** **41.145 presas y 35.295 polígonos de embalses** armonizados globalmente bajo **CC BY 4.0**.
  - **Sentinel-2 + JRC Global Surface Water (1984–presente):** Detección automática (NDWI/MNDWI) de retroceso de lámina de agua y emersión real de ruinas en sequía.
  - **Cartografía histórica abierta (IGN España MTN50 Primera Edición 1875–1968, USGS Historical Topos, Swisstopo):** Permite ver las calles, puentes y ermitas originales *antes* de construir la presa.
- **El *Moat* irreplicable:** Modo **«Vaciar el embalse en 3D»** con rayos X sobre el mapa topográfico anterior a la inundación + **radar Sentinel-2 «Emergidos hoy»** que detecta automáticamente cuándo vuelven a asomar joyas como Sant Romà de Sau, Aceredo, Mansilla, Mediano, Curon (Italia), Kalyazin (Rusia) o St. Thomas (Lago Mead).
- **Contrapartida:** El inventario global de *pueblos sumergidos* (frente a presas) exige curación Wikidata/local significativa — aunque arrancando con un foco hiperprofundo en **España + Europa + grandes casos mundiales** sería un bombazo mediático inmediato en cada episodio de sequía.

---

## 4. El Top 3 Final y la Apuesta #1

### El Podio Definitivo

1. **#1 — Archivo Mundial de Faros (*PharosAtlas*) [46.5 / 50]** *(Apuesta principal recomendada)*
2. **#2 — Canon Histórico de 5.000 Años de Eclipses Solares (*UmbraCanon*) [46.0 / 50]** *(Alternativa #1 si priorizas velocidad de arranque y pureza matemática)*
3. **#3 — Empate estratégico:**
   - Entre tus 7 ideas originales: **Atlas Batimétrico 3D de Naufragios (*WreckAtlas*) [43.5 / 50]** (viralidad masiva rompiendo el paywall de `wrecksite.eu` con los 94.000 pecios OGL de UKHO).
   - Si quieres el mayor *blue ocean* cultural/científico absoluto: **Wildcard A (*LogbookAtlas*, 1750–1855) [44.0 / 50]** o **Wildcard B (*DendroAtlas*, 2.000 años de clima e historia) [44.0 / 50]**.

### Por qué gana *El Archivo Mundial de Faros* como Apuesta #1

1. **Es la síntesis exacta de *La web de las banderas* + *FireScope 3D*:** Tiene el encanto universal, coleccionable, histórico y arquitectónico de las banderas (cada faro tiene una identidad visual única — su torre, su lente y su «latido» de luz en la noche), pero encima admite una **capa de física óptica, curvatura terrestre, vistas 3D sobre DEM, síntesis acústica y cruce con naufragios** que ningún clon rápido puede replicar.
2. **El vacío competitivo es total y sin gigantes modernos en el camino:** A diferencia de Eclipses (donde `timeanddate` domina el SEO generalista de eclipses cercanos), Volcanes (`volcanodiscovery` + Smithsonian E3) o Metros (`citylines` + `metrolinemap`), en Faros **la competencia moderna de referencia sencillamente no existe**. Puedes convertirte en el #1 mundial indiscutible del nicho.
3. **Factor «wow» instantáneo en el segundo 1:** Abrir un mapa nocturno del planeta donde toda la costa mundial respira y parpadea a su ritmo real al milisegundo — con arcos rojos, verdes y blancos recortados contra el relieve real de los cabos y un deslizador de niebla — es una de las experiencias más bellas que se pueden construir en un navegador web.
4. **100 % evergreen y con SEO monstruoso:** No depende de una fecha concreta ni de un desastre activo. Cada faro del planeta (desde Finisterre y la Torre de Hércules hasta Fastnet, Peggy's Cove o Cabo de Hornos) es una página indexable con valor permanente para navegantes, viajeros, fotógrafos, arquitectos, historiadores y curiosos.
5. **Amplía tu marca personal:** Tras *Banderas* (cultura/historia) y *FireScope 3D* (ciencia de la Tierra/incendios), *PharosAtlas* abre una categoría icónica propia (patrimonio marítimo + física óptica + cartografía nocturna) sin canibalizar *FireScope*.

*(Nota honesta sobre la única razón para elegir **Eclipses (#2)** por delante de **Faros (#1)**: si quieres minimizar al extremo el esfuerzo de limpieza de datos y construir en semanas una catedral de pura astronomía computacional + estadística ΔT aprovechando la ola 2026–2028 en España/Europa, **UmbraCanon** tiene la mejor ratio impacto / dolor de ingesta de datos de toda la lista.)*

---

## 5. Qué Validar en un Prototipo de 48 Horas antes de Comprometerse al 100 %

### Si eliges la Apuesta #1 (*PharosAtlas — Faros*): 4 pruebas de fuego en 48 h
1. **Prueba de filtrado «Faro real vs Boya» (riesgo #1):** Descarga una zona piloto exigente (**Galicia + Bretaña + Cornualles**) desde la API REST de NGA (`msi.nga.mil/api/publications/ngalol`) + OSM (`man_made=lighthouse` + `seamark:light:*`) + Wikidata. Mide qué porcentaje de faros reales se emparejan automáticamente sin arrastrar boyas portuarias ni perder faros históricos apagados.
2. **Stress-test del parser IALA (riesgo #2):** Ejecuta un parser de secuencias lumínicas sobre 5.000 cadenas reales de NGA y USCG. Comprueba que resuelves limpiamente grupos compuestos (`Fl(2+1)`), alternancias de color (`Al WR`), sectores múltiples y periodos irregulares con >98 % de cobertura.
3. **Benchmark WebGL nocturno + sombras de relieve (riesgo #3):** Renderiza 20.000 luces pulsantes con arcos sectoriales en MapLibre/WebGL a 60 FPS en móvil y comprueba el coste de precalcular polígonos de cuenca visual (viewshed 3D sobre Copernicus DEM) para el alcance geográfico real.
4. **Cruce de datos de alto valor (el *wow* enciclopédico):** Valida en 20 faros piloto (p. ej., Finisterre, Vilán, Torre de Hércules, Cordouan, Eddystone) la fusión automática de: foto libre Wikimedia + datos ópticos NGA + altura/año Wikidata + naufragios UKHO OGL en un radio de 15 millas náuticas.

### Si optas por el #2 (*UmbraCanon — Eclipses*): 3 pruebas de fuego en 48 h
1. **Motor Besseliano en cliente:** Carga los 11.898 registros del CSV oficial de NASA en JS/WASM y valida contra `xjubier.free.fr` que tus instantes de contacto (C1–C4) y duración de totalidad coinciden al segundo en 10 eclipses (de 585 a. C. a 2027 d. C.).
2. **Limbo lunar LOLA + Baily's Beads:** Verifica el tamaño y velocidad de lectura de un perfil compacto de elevación lunar LOLA para renderizar el borde irregular real de la Luna sin sobrepasar unos pocos MB en el cliente.
3. **Test de búsqueda de 5 milenios por ciudad:** Comprueba que consultar los 11.898 eclipses para cualquier coordenada (con pre-filtro espacial por banda de latitud/gamma) responde en <50 ms en el navegador.


---

## 6. Anexo: Segunda Ronda Adversarial (Caza de Webs Modernas 2023–2026 y Recalibración)

En una segunda ronda centrada específicamente en **Hacker News (*Show HN*), Cloudflare Pages, proyectos indie WebGL/MapLibre/Three.js y lanzamientos recientes (2023–2026)**, aparecieron varios competidores modernos que no saltaban en búsquedas clásicas y que **obligan a recalibrar el mapa competitivo con total honestidad**.

### Webs modernas detectadas en Ronda 2

| Idea | Webs modernas cazadas en Ronda 2 | Qué hacen ya bien | Qué hueco real dejan (si queda) |
|---|---|---|---|
| **#1 Faros** | **`mapped.earth/lighthouses`** (Aaron Becker, viral en HN >200 pts y *PopSci*) · **`lighthouses.app`** (Show HN >100 pts, EE. UU.) | `mapped.earth` ya es un globo 3D nocturno interactivo con ~76.000 luces NOAA/NGA/OSM parpadeando con color, ritmo y altura focal. `lighthouses.app` ya anima la USCG Light List. | `mapped.earth` es una pieza visual tipo "vibe-coded" (HN criticó erratas, zoom tosco y consumo de GPU) **sin enciclopedia histórica, sin lentes Fresnel 3D, sin física de niebla ni cuenca visual DEM 3D, sin arquitectura 1:1 y sin naufragios**. El truco fácil de «puntos parpadeando» ya está hecho; solo merece la pena si construyes el museo enciclopédico + física óptica completa. |
| **#4 Naufragios** | **`offshoredataatlas.com`** (*Wreck Explorer*) · **NOAA Photogrammetry / BlueTopo** | `offshoredataatlas.com` renderiza modelos 3D multihaz reales (0,5 m) de **varias decenas de pecios solo de Reino Unido** (usando datos abiertos de UKHO). | **NO existe ningún atlas mundial moderno y gratuito de naufragios.** `wrecksite.eu` sigue con paywall y UI de 2005. Además, hallamos que los escaneos multihaz UKHO y la fotogrametría NOAA son abiertos y se pueden integrar para pecios estrella junto a los 94.000 pecios OGL globales. **Sube a #1 en espacio libre real.** |
| **#7 Eclipses** | **`eclipse-explorer.pages.dev` / `eclipsemapper.com`** · **`eclipsefan.org`** · **`eclipse-2026-simulator.com`** · **`eclipse.aravpanwar.com`** · **NASA Eclipse Explorer** | `eclipse-explorer.pages.dev` es rapidísimo, sin anuncios y calcula en navegador 1900–2100 con elementos Besselianos y vista de cielo. `eclipsefan.org` ya incluye limbo lunar, meteo AROME y **perfil de horizonte 3D** para agosto 2026. | El nicho «app moderna para ver 2026–2028 o 1900–2100» **sí tiene competidores indie muy dignos**. El hueco verdaderamente virgen es el **Canon completo de 5.000 años (-1999 a +3000) + genealogía interactiva de Saros + incertidumbre histórica ΔT en la Antigüedad + perlas de Baily LOLA**. |
| **#5 Metros** | **`metroteca.com`** · **`railsmaps.com`** · **`joshuahhh.com` (*Same Scale*)** | **`metroteca.com`** ya hace exactamente lo que faltaba: **>200 metros comparables lado a lado y superpuestos a escala exacta 1:1**, métricas y minijuegos diarios (sumado a `citylines.co` y `metrolinemap.com`). | **Nicho muy cubierto por webs modernas.** Descartar como océano azul. |
| **#2 Fronteras** | **`timelory.com`** · **`historiqly.com`** · **`histochart.com`** · **`jesusiniesta.es`** · **MapHub Enclaves** | Se suman a `Chronas`, `GeaCron`, `RunningReality`, `Omniatlas` y `OHM`. | **Saturadísimo** en fronteras macro + trampas de licencia (CShapes CC BY-NC-SA / GPL). |
| **#6 Meteoritos** | **`NASA Eyes on Asteroids`** · demos Three.js/Cesium sueltas con el CSV de 2013 | `impact.uwo.ca/map` e `impact-craters.com` cubren bien los ~200 cráteres; *Eyes on Asteroids* cubre asteroides en órbita. | **Sigue libre** sustituir la web de los 90 del *Meteoritical Bulletin* (75.000 meteoritos) y unirlo con bólidos CNEOS + órbitas GMN + cráteres 3D. |
| **#3 Volcanes** | **Smithsonian E3 (Cesium 3D)** · **Esri Mauna Loa 3D** · plantillas WebGL 3D | Ya bien servido entre Smithsonian E3 y `volcanodiscovery.com`. | Sigue pisando a *FireScope 3D* sin suficiente ventaja competitiva. |
| **Wildcard A (Era de la Vela)** | **`maps.tristanhotham.com/ships-before-steam/`** · **`slavevoyages.org`** | *Ships Before Steam* ya es un mapa web interactivo moderno sobre **CLIWOC** (6.500 travesías, 259.000 posiciones, alisios y notas de capitanes). | Ya no es desierto virgen, y su SEO diario es muy bajo (pieza cultural puntual más que enciclopedia recurrente). |
| **Wildcard B (Anillos / Clima 2.000 años)** | **`paleopresto.com`** · **OpenDendro** | `paleopresto.com` ofrece exploración paleoclimática interactiva para ciencia/docencia. | Sigue sin existir la versión museística/histórica para público general, pero su demanda orgánica diaria es mucho menor que Faros/Naufragios/Eclipses. |
| **Wildcard C (Pueblos Sumergidos)** | **`todoembalses.com`** (sección *Pueblos Sumergidos* en España) · **`drownedtowns.com`** (639 pueblos EE. UU.) | En España `todoembalses.com` ya cruza pueblos sumergidos con el nivel actual de cada pantano. | Libre a escala global con Sentinel-2 + mapas históricos, pero exige curación manual enorme de historias locales. |

### Ranking Recalibrado tras la Segunda Ronda

1. **Empate en cabeza real entre dos apuestas sólidas (según qué te apetezca pelear):**
   - **#4 Naufragios Históricos (*WreckAtlas*) — Sube a #1 en «Océano Azul Real»:** Es el único gran tema masivo/evergreen donde **no hay todavía ninguna web moderna global y gratuita** que te haya quemado el factor sorpresa (`wrecksite.eu` sigue en 2005 con paywall y `offshoredataatlas.com` solo cubre unas decenas de pecios británicos).
   - **#1 Faros (*PharosAtlas*) — Sigue en #1 en «ADN Banderas + Física», pero con aviso rojo:** Ya no basta con «mapa oscuro con faros parpadeando» porque `mapped.earth` ya se llevó ese titular en Hacker News. Si vas por Faros, el producto tiene que girar desde el día 1 en torno a **la enciclopedia museística + óptica Fresnel 3D + visibilidad física con relieve DEM y niebla + naufragios**.
2. **#3 — #7 Eclipses (*UmbraCanon*):** Muy viable y limpísimo técnicamente, **solo si te diferencias hacia los 5.000 años + Antigüedad + incertidumbre ΔT + Saros + LOLA**, porque el tramo 1900–2100 y 2026 ya tiene buenas apps indie (`eclipse-explorer.pages.dev`, `eclipsefan.org`).
3. **#4 — #6 Meteoritos y Cráteres (*ImpactAtlas*):** Buen plan B si el núcleo es destruir la UI de los 90 del *Meteoritical Bulletin* (75k meteoritos) + CNEOS + GMN.
4. **Descartadas en firme tras Ronda 2:** **#5 Metros** (`metroteca.com` + `citylines.co` + `metrolinemap.com`), **#2 Fronteras**, **#3 Volcanes** y las **3 Wildcards** (salvo *DendroAtlas* solo si quisieras un proyecto puramente intelectual/científico con poca ambición de SEO masivo).
