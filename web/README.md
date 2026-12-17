# Pharos Atlas

[World chart](https://aleetreny.github.io/pharos-atlas/) · [Noss Head](https://aleetreny.github.io/pharos-atlas/#light=wd%3AQ17567439) · [Zenodo dataset](https://doi.org/10.5281/zenodo.25259968) · [How to cite](../README.md#how-to-cite) · [Sources and licences](data/credits.txt)

Alejandro Treny’s chart brings together coastal and lake lights, historical lighthouses and major navigational aids. The coastline and lettering draw on an engraving by J. & A. Walker. Positions and operating status may have changed. **Never use the chart for navigation.**

<a name="abrir-una-copia-local"></a>

## Run locally

From the repository root, run `python3 -m http.server 8766 --directory web --bind 127.0.0.1` and open [localhost](http://127.0.0.1:8766/). The viewer uses static files. Modules and data requests require HTTP. Opening the image section loads photographs from Wikimedia Commons and Online List of Lights.

Pan, zoom, search for a name, select a light and share its link. Sound is enabled by default and starts after your first interaction. Musical notes follow the flashes. Fog signals use a separate synthesiser. Where range data exist, compare atmospheric visibility of 20, 5 and 1 nautical miles. The number shows luminous range. The coloured water also accounts for light sectors and terrain.

## Compare towers and lenses

**Towers** shows 9,559 structures at the same scale as a 1.75 m person. Use the bottom strip to jump to a height, the arrow keys to move along the row and Enter to visit a light. On touchscreens, tap once to select a tower and again to open its entry.

**The lens** compares a bare flame, the central rings and a complete Fresnel lens. The ray paths are schematic. All nine lens orders appear below at the same scale as a 1.75 m person. Click a lens or use the arrow keys to see its focal length and height. **View lights** lists associated stations in groups of twelve. Longer lists support searches by name or country. Expand the notes at the foot of the plate for 18 dated lens changes and their sources.

Try [Stiff](https://aleetreny.github.io/pharos-atlas/#light=wd%3AQ1093147) for fog, waves and shoreline observations, or [Point Amour](https://aleetreny.github.io/pharos-atlas/#light=wd%3AQ3378335) to change the light’s elevation and see how terrain casts a shadow. Plates, photographs and supplementary observations load on demand.

## World edition of 15 December 2026

Of the 14,744 georeferenced stations in PharosGlobal 0.5.6, the chart includes 14,612. They span 173 identified countries and territories, with 36 stations unassigned. The selection excludes 132 entries such as aviation lights and ancillary buildings. Two records at the same position can refer to different structures. The chart selects one signal per station, preserves uncertainty flags and makes no guarantee of current operation.

| Chart feature | Stations |
| --- | ---: |
| Playable cycle, including 743 steady lights | 11,084 |
| Tower height | 9,559 |
| Modelled visible water in all three conditions | 7,466 |
| Regional waves | 12,678 |
| Fog reports from a nearby station | 6,129 |
| Satellite waterline distance series | 6,043 |
| Rhythm comparison | 5,994 |
| Visibility by light elevation | 2,596 |
| Lens order linked to the Fresnel plate | 1,720 |
| Chronology or construction details | 734 |
| At least one image | 6,120 |
| Photograph, excluding archive-only entries | 5,856 |
| Commons exterior and context photographs | 4,267 |
| Online List of Lights (OLL) photographs | 2,375 |
| Archival images, including illustrations | 283 |
| Link to another external collection | 969 |
| Outline traced from a photograph | 503 |
| Documented fog signal timing | 328 |
| Documented first lighting | 210 |

The exporter generates [these counts](data/counts.json) from [snapshot 0.5.6](../docs/FRONTEND_DATA_CONTRACT.md) and the [atlas supplement](../research/atlas_extra.md). It uses one record per counting unit, exact station keys and the same light for the signal and geometry. Identity conflicts and uncertain sectors leave fields blank. Estimated durations carry a flag. Tower height and focal plane elevation are separate measurements.

Search accepts a name and country together. It includes 16,578 multilingual variants for 7,541 stations from labels on the same Wikidata identifier. The [additional labels](tools/labels.json) came from the `labels` property of Wikidata’s `wbgetentities` service on 15 December 2026 under CC0. The selection excludes restricted layers and OpenStreetMap. Automated and AI reviews still require human validation. The site excludes the research database and causal estimates.

## Reading a station entry

The [supplementary tables](data/extra/extra.json) cover 14,340 stations. Each section requires its own evidence. A missing section means there was no usable observation.

- **Illustrations.** There are 503 photographic outlines, 7,165 schematic towers with known height, 1,870 unscaled sketches and 1,891 entries showing the measurement alone. Traced outlines retain their original scale anchors. The 1.75 m person shares the tower’s vertical scale where height is known. Schematic widths and lantern details are illustrative. For the remaining 3,183 stations, **The site** shows a compass rose pointing towards the nearest neighbour more than 0.05 nautical miles away.
- **Horizontal bands.** An [AI review](tools/band_review.csv) of 569 thumbnails established approximate band positions for 102 entries. Eight flag discrepancies with the original description. Each decision is tied to the station and photo hash. For 673 other entries the [description parser](tools/daymarks.py) relies on an explicit count or singular wording. Where only colours are known, **The tower** shows a paint detail in 774 entries. The comparison plate draws bands only when the count is known and the marks can be distinguished.
- **Images.** The 4,550 Commons images include 2,514 primary selections. The [photography supplement](../research/photography.md) links to 2,375 OLL photographs. Both sources appear in 805 entries. Each view keeps its credits and historical images appear second. See [Sancti Petri](https://aleetreny.github.io/pharos-atlas/#light=nga%3A113-4060) and [La Farola de Málaga](https://aleetreny.github.io/pharos-atlas/#light=wd%3AQ5669119). Identifications can be wrong and appearances can change. Counts exclude 969 collection links and 6,780 Admiralty code searches. Contribute photographs through Wikimedia Commons.
- **Rhythm.** Of 5,994 comparable cycles, 632 occur once and the rest form 421 groups. The local radius is 25 km, about 13.5 nautical miles. There are 1,880 stations without comparable neighbours. **Told apart** aligns the first flash of the selected light and up to three neighbours on a shared timeline. Playback is illustrative. Matching compares light and dark intervals regardless of starting phase. Worldwide matches appear by distance, first three and then twelve at a time.
- **Fog and waves.** NOAA GSOD land reports cover 2015–2024 from a station within 25 km. The fog section requires at least one positive report. Regional significant wave heights come from NOAA GFS-Wave at 00 UTC in 2022–2025. The grid cell can be up to 40 km away. Local shelter and peaks between observations remain unresolved.
- **Waterline.** Annual distances come from water classification on 10 m Sentinel-2 imagery from 2017 to 2025. Gaps remain visible. The 27 indications of water moving closer need further checks. Tides, resolution and tower position affect interpretation. These distances cannot establish cliff retreat or structural risk. See the [coastal method](../research/coast.md).
- **Terrain.** Where visibility thresholds exist but a light polygon is missing, vary the absolute elevation on land. The observer at sea stays at 5 m. Percentages use 720 radial profiles sampled every 30 m out to 15 nautical miles. The drawing uses 240 bearings and 92 rings. Geometric visibility alone cannot establish whether the light was operating.
- **History.** Construction, first lighting, first census appearance and optical changes have separate dates. A lens reference may describe a historical installation.

## Data formats and rebuilding

Paths below are relative to `web/`.

- `data/lights.json` is the initial index. Fields include `i` (station ID), `n` (name), `x/y` (longitude and latitude), `c` (country if known) and `j` (entry file number). The optional `a` object describes the light. Positive and negative milliseconds represent light and darkness, or peak and background intensity for combined lights.
- `data/details/{j}.json` is keyed by `i`. Where `v` exists, `data/reach/{v-1}.json` stores rings by colour code and visibility. Rings use pairs of integer deltas in units of 1/5000 degree. Areas are calculated before polygon simplification.
- `data/extra/cards/{j}.json` and `data/extra/relief/{j}.json` use the same keys. The plates load `data/extra/towers.json` and `data/extra/lenses.json` separately.
- `data/coast-0.bin`, `data/coast-1.bin` and `data/coast/*.bin` derive from GSHHG 2.3.7. The finest layer uses 10° cells listed in `data/tiles.json`. Shorelines and fills are clipped separately to prevent seams.
- [Commons credits](data/image-credits.json) record licences and modifications per file. The optional `oll` object holds the Admiralty number (`code`), record identifier (`id`) and JPEG name (`file`). `named` indicates a match reviewed by name and position. OLL hosts the image under its [own terms](https://listoflights.org/site/imprint). Keep attribution visible when enlarging images and preserve the [notices](data/credits.txt).

Git contains the optimised outputs. Rebuilding requires local catalogues under `data/processed/{release,atlas_extra,album,album_local,photography,oll}`, weather records in `data/raw/gsod`, the coastline archive and Python with DuckDB, GeoPandas, NumPy, pandas, Pyogrio, PyProj, requests, SciPy and Shapely. Run from the repository root in the project’s scientific environment.

```sh
mkdir -p _local/world
unzip -qn data/raw/coast/gshhg-shp-2.3.7.zip 'GSHHS_shp/*' -d _local/world
python web/tools/coast.py --gshhg _local/world --out web/data
cp web/tools/coast.py web/data/licenses/coast.py.txt
python web/tools/water.py --out _local/world/water.json
python -m pipeline.photography.publish
# Matching uses local OLL indexes and receipts. See research/photography.md for initial acquisition.
python -m pipeline.photography.oll
python web/tools/build_atlas.py --water _local/world/water.json --out web/data
python web/tools/enrich.py
python web/tools/check_atlas.py
python web/tools/check_enrichment.py
```

## Verification

The last two checks use only the Python standard library. They verify keys, cycles, outlines, credit links, all three visibility scenarios, coastline cells, station series, height ordering and lens associations. They run offline.

With Chromium and `playwright-core` installed, `node web/tools/icons.mjs` regenerates the PNG and ICO files from `icons/beacon.svg`. The command `node web/tools/check_sheets.mjs` builds all 14,612 entries, checks fields, references and comparison links, decodes every terrain grid and verifies that opening an entry does not download images.

Run `node web/tools/check_browser.mjs` with `playwright-core`, Chromium and WebKit. Local tests intercept requests without starting a server. To test the deployed chart, run `node web/tools/check_browser.mjs https://aleetreny.github.io/pharos-atlas/`. Tests cover mouse and touch selection, multilingual and country searches, height comparisons, visibility, sound, malformed links and reloading a station. WebKit simulates the phone.

## Rendering and performance

The viewer loads the light index, global coastline, modules and fonts in parallel. Paper and ink render separately. The same engraving stays visible during and after movement. Coastline and water clipping share a padded projection for short pans. Each layer adapts to screen size and pixel density. Lines may look slightly softer on large high-density displays.

The first zoom starts the regional download. Camera flights prefetch destination cells. Up to four detail transfers run concurrently and the cache holds 24 cells, evicting older ones. A worker decodes regional and local geometry with a main-thread fallback. When the browser requests data savings, the viewer skips pointer and zoom-threshold prefetches. Each light keeps its clock and audio follows up to six lights.

Run these benchmarks separately from the repository root at 60 Hz using the browser test dependencies.

```sh
STRICT=1 node web/tools/benchmark.mjs
STRICT=1 ENGINE=webkit PHONE=1 node web/tools/benchmark.mjs
STRICT=1 TARGET=https://aleetreny.github.io/pharos-atlas/ node web/tools/benchmark.mjs
```

Each of six journeys runs with audio enabled and checks camera response. **Every journey** must have at least 95% of `requestAnimationFrame` intervals at or below 20 ms. The JSON reports mean fps, percentiles, delays and the maximum of the next 24 intervals. To compare builds, point `WEB_DIR` at another copy of `web/` and keep `FRAMES`, `WIDTH`, `HEIGHT` and `DPR` fixed. Simulated gestures measure browser cadence. Physical display and speaker latency require device testing.

Measure graphics loading separately with fresh browser contexts.

```sh
STRICT=1 N=5 node web/tools/latency.mjs
STRICT=1 N=5 ENGINE=webkit PHONE=1 node web/tools/latency.mjs
N=3 TARGET=https://aleetreny.github.io/pharos-atlas/ node web/tools/latency.mjs
```

Each JSON line records startup and eight camera changes. `firstMs` measures time to first paint, `fullMs` time to visible detail and `tailMs` the difference. Six `cached` movements use available data. `region` waits for regional coastline and `tile` requires Scottish cell 17-14. Speculative downloads outside the visible frame are excluded. Strict mode requires one frame per cached movement and no second pass at startup. For older builds use `WEB_DIR` without `STRICT`. Local timings include Playwright file delivery. Pages timings also reflect connectivity and CDN caching.

## Deployment

Commit changes on `main`, then run `python web/tools/pages.py` to build and check a static tree with a temporary Git index. After pushing `main`, run `python web/tools/pages.py --push` to publish at the root of `gh-pages` while preserving history. The deployment includes HTML, JavaScript, styles, fonts, icons, public data and `.nojekyll`. Configure Pages to serve that branch root. Check the live chart and a station link after deployment.
