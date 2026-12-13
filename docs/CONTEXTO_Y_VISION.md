# Contexto, ADN de Producto y Visión Editorial (`pharos-atlas`)

## 1. Por qué Faros Clava el ADN de Alejandro (*Banderas* + *FireScope 3D*)

1. **Herencia de *la web de las banderas*:** Cada faro del mundo tiene una identidad visual, arquitectónica, cromática y rítmica única (su torre, su *daymark* pintado, su lente de Fresnel y su «latido» lumínico en la noche). A diferencia de los naufragios (donde hay 60k–70k puntos anónimos), en Faros **casi cada una de las ~20.000 fichas tiene datos técnicos completos, foto real y física calculable**, ofreciendo un archivo 100 % evergreen y coleccionable.
2. **Herencia de *FireScope 3D*:** Permite meter debajo una capa de ingeniería física y científica imposible de imitar con un fin de semana de *vibe-coding*: cuencas visuales 3D reales en Copernicus DEM, refracción atmosférica, Ley de Allard, teledetección Sentinel-2 de erosión de acantilados, digitalización VLM/OCR de archivos primarios del siglo XIX e inferencia causal rigurosa.

---

## 2. Lección Crítica de la Ronda 2: Cómo Aplastar a `mapped.earth`

En nuestra auditoría adversarial descubrimos que **`mapped.earth/lighthouses`** (Aaron Becker) ya existe como globo 3D nocturno interactivo con ~76.000 luces parpadeantes y ya se hizo viral en Hacker News (>200 puntos) y *Popular Science* (junto a **`lighthouses.app`** para EE. UU., >100 puntos en *Show HN*).

**Consecuencia de producto innegociable:**
- Si lanzamos «un mapa negro donde parpadean los faros», Hacker News responderá al instante *"esto ya lo hace mapped.earth"*.
- **Nuestra ventaja injusta:** En HN criticaron a `mapped.earth` por parecer *vibe-coded*, erratas en topónimos, zoom tosco, alto consumo de GPU y **cero profundidad histórica, física ni enciclopédica** (son círculos planos que atraviesan montañas como si la Tierra fuera lisa).
- **`PharosAtlas` gana en otra liga porque combina 6 capas que ningún sitio en el mundo une:**
  1. **Cuencas visuales 3D reales (Copernicus DEM 30 m):** los haces y sectores W/R/G se recortan de verdad contra cabos, acantilados e islotes, y se contraen dinámicamente con un **deslizador físico de niebla (Ley de Allard y Blondel-Rey)**.
  2. **Catálogo limpio de faros históricos (~20k–25k):** separa los faros reales de las ~90.000 boyas portuarias (con filtro opcional de boyas) y conserva faros históricos desactivados/destruidos.
  3. **Galería Visual «Banderas del Mar» + Faros Gemelos (DINOv2):** explorar por librea (*daymark* en espiral, bandas horizontales, damero), forma de torre, material (granito, hierro fundido, ladrillo, hormigón) y arquitectura gemela a escala global, usando fotos exteriores curadas por SigLIP 2 (sin ruido de placas ni selfies).
  4. **Laboratorio 3D de Óptica Fresnel + Comparador Arquitectónico 1:1:** prismas catadióptricos de orden 1 hiperradial a orden 6, flotadores de mercurio, candelas efectivas + siluetas a escala real (Alejandría, Torre de Hércules, Cordouan, Eddystone, Fastnet, Ar-Men, Jeddah).
  5. **Sintetizador Acústico Web Audio:** reproducir la señal real de niebla (diafono, nautófono, campana, código Morse racon) de cada cabo.
  6. **Dossier Causal + Radar «Faros al Borde del Abismo»:** narrativa forense rigurosa del efecto de la luz sobre naufragios (explicando honestamente el sesgo de localización) + monitor satelital Sentinel-2 de retroceso de acantilados y amenaza climática en faros patrimoniales (Rubjerg Knude, Cape Hatteras, Belle Tout, Happisburgh, Tazones).

---

## 3. Estética Editorial Anti-*AI Slop*

- **Inspiración:** Cartografía del Almirantazgo británico + manuales técnicos del *Service des Phares et Balises* (siglo XIX) + diagramas de *The Pudding* / *NYT Graphics*.
- **Cero estética genérica de IA:** nada de neones arbitrarios ni chatbots; la única luz en la pantalla oscura es la **luz físicamente real de los faros y sus sectores blancos, rojos y verdes**, acompañada de fichas editoriales en papel marfil/tinta oscura con planos, citas verificadas, descarga BibTeX/DOI y 0 GPUs en producción (todo precalculado en PMTiles/FlatGeobuf/Parquet).
