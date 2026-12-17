# Reproducing the local PharosGlobal snapshot

The [data contract](../docs/FRONTEND_DATA_CONTRACT.md) describes the available files and queries. The [final audit](../research/audits/FINAL_COMPLETENESS_AUDIT.md) defines the limits of the evidence. Building the research package does not publish it.

Query the [optional atlas supplement](../research/atlas_extra.md) by `station_id` in `data/processed/atlas_extra/atlas_extra.duckdb`. It includes light programmes, additional viewsheds, alternative photographs and documentary evidence. It has its own manifest and layers, independent of the frozen 0.5.6 snapshot.

## Verify from the repository root

A fresh clone can run the [static chart checks](../web/README.md#verification). Full pipeline verification requires the archived source files, model outputs, references and processed data. These snapshots are excluded from Git and upstream sites can change. Restore the local data first. The commands below use the original workstation environment and start no Modal jobs. Adjust the Python path for your machine.

```sh
export P=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD/_local/opticsdeps:$PWD:$PWD/_local/coastdeps:$PWD/_local/ocrdeps:$PWD/_local/tiles:$PWD/_local/deps"
"$P" -m pipeline.checks
```

The verifier runs test files in separate processes. It checks the inventory, hashes, contract, secondary layers, DuckDB-WASM queries, GDAL access to PMTiles, CPU pilot results against CUDA hashes and per-application charges. It requires a reconciled cost ledger and writes `data/processed/checks.json` and `data/processed/vector_audit.json`. The report flags any skipped local GPU test. To check package integrity alone without the original source cache, run `"$P" -m pipeline.release --verify`.

### Original environment

- Python 3.12, NumPy 2.5.5, pandas 3.1.2, SciPy 1.18.1, scikit-learn 1.10.0, statsmodels 0.15.0, PyArrow 26.0.1, DuckDB 2.0.1 and GeoPandas 1.2.1.
- Splink 5.0.0, sqlglot 30.40.0 and RapidFuzz 3.14.7 in `_local/deps`. Rasterio 1.5.2 and PMTiles 3.8.2 in `_local/opticsdeps`. Pyogrio 0.13.0, Shapely 2.2.0, pyproj 3.8.0, UTide 0.3.1, mapbox-vector-tile 2.3.0 and pyclipper 1.4.0.
- Poppler for PDF inspection and rasterisation, RapidOCR ONNX Runtime 1.4.4, ONNX Runtime 1.32.0, OpenCV 5.1.0 and Pillow 13.0.0. Each task module pins its GPU models.
- Node with `@duckdb/duckdb-wasm@1.33.1-dev57.0` in `_local/wasm`. The engine reports v1.5.4. The verifier resolves modules locally through `NODE_PATH`.

## Rebuild the local package

With all inference outputs and reference readings in `research/validation/` available, these commands rebuild the package without downloading photographs or rerunning CUDA. Visual aggregates depend on the media inventory and [thumbnail review](../research/validation/gallery.md). Hash checks include rejected images. Before changing a primary photograph, verify its detailed assessment, mask where applicable and review. Packaging generates the station identifiers for the reviewed projection.

```sh
"$P" -m pipeline.fabric.build &&
"$P" -m pipeline.encyclopedia index structures details &&
"$P" -m pipeline.visual_regions &&
"$P" -m pipeline.silhouettes &&
"$P" -m pipeline.media_coverage &&
"$P" -m pipeline.projection &&
"$P" -m pipeline.role_holdout &&
"$P" -c 'from pipeline.estonia import audit; audit()' &&
"$P" -m pipeline.release &&
"$P" -m pipeline.contract &&
"$P" -m pipeline.blind_score &&
"$P" -m pipeline.checks
```

The [additional photo review](../research/validation/dated_alternatives.csv) fixes the identifiers, ranks within each QID and hashes for 54 alternatives in 0.5.2. Saved remote outputs are `enc-10`, `detail-11` and `outline-07`. Evaluation compares vetoes recorded before prediction with the frozen triage rules. A photo change requires rebuilding the entire index and nearest-neighbour links. Cached outputs allow this without rerunning models.

The 0.5.3 batches are defined in `recovery_053_targets.csv` and `recovery_054_targets.csv`. To retrieve missing thumbnails, run `"$P" -m pipeline.recovery recovery_053` followed by `"$P" -m pipeline.recovery recovery_054`. Inference outputs are `enc-11/12`, `detail-12/13` and `outline-08/09`. The option `index --extend-gallery recovery_054` was used only to add votes to the gallery. Votes are versioned. Verification reconstructs selection without consulting that batch’s predictions.

<a name="segunda-reserva-emparejada-de-texto-e-imagen"></a>

### Second paired text and image holdout

With release 0.5.5 available, `"$P" -m pipeline.blind_pairs` rebuilds three evaluation batches from the [frozen selection](../research/validation/blind_protocol.md). Checks cover station identity, text templates and pixels across 500 pairs and the tuning images. Reading copies and credits in `data/processed/research_only/blind_pairs/` must stay out of the public package. The completed jobs produced `pilot.json`, `body.json` and `colour.json`. Run `"$P" -m pipeline.blind_score` to reproduce scores and intervals on CPU from these outputs, the agent readings and the local release. This leaves models and the catalogue unchanged.

For independent validation, give each reader a copy of their task directory without linkage or result tables. Use the protocol’s fields and vocabularies. Keep copies local and make credits available separately. Preserve column order in `blind_text.csv` from `text/tasks.csv`, omitting the description, and in `blind_photo.csv` from `photo/tasks.csv`. Put both completed CSVs in a subdirectory of `data/processed/research_only/blind_pairs/readers/`. Pass its absolute path to `--reader-directory`. The evaluator writes to `results/`. Keep the pre-inference colour filter fixed and mark provenance `external_unverified` until checked. Preserve blank forms, AI reports and product data.

Packaging generates `hybrid/daymarks.parquet`. Run `"$P" -m pipeline.pattern_probe` with the release files and original thumbnails to reproduce the subsequent pattern terminology test. The [recorded readings](../research/validation/pattern_photo.csv) and Canadian links are checked against the [reference result](../research/validation/pattern_check.json).

### Independent checks

- **[Australia](../research/coast_au_protocol.md).** After building the coastal layer, run `"$P" -m pipeline.dea_fetch` and `"$P" -m pipeline.dea`. The first records WFS queries. The second verifies hashes, reuses complete caches and pairs observations only on matching calendars. It repeats calculations at aid positions with the original Sentinel-2 windows and the geospatial environment listed above.
- **[Estonia](../research/estonia.md).** Start from consolidated signals and stations. To reproduce from processed inputs, run `"$P" -m pipeline.signals`, `"$P" -m pipeline.components`, `"$P" -m pipeline.physical` and `"$P" -m pipeline.estonia`. The last step retrieves missing official records. Repeat maritime date filtering and window matching with `"$P" -m pipeline.maritime_screen` before packaging.
- **[Transfer across providers](../research/roles.md).** Run `"$P" -m pipeline.transfer`, `"$P" -m pipeline.role_audit --holdout`, `"$P" -m pipeline.role_holdout` and `"$P" -m pipeline.role_osm` in order to keep OSM out of training. This requires the registers and [official holdout](../research/holdout_aids.md). Restore historical test classes in memory without changing national registers. Release checks exclude restricted providers.
- **[Chronology](../research/episodes.md).** Verify the nine files in `data/processed/reference_040/global/` against [reference_040.json](../research/validation/reference_040.json). Keep this frozen input outside Git and separate from `release`. Inputs include CSV decisions, `namo` and `scots` catalogue snapshots, censuses and ENPC scans. Run `"$P" -m pipeline.crownlights.build` for Canada and New Zealand. Run `"$P" -m pipeline.auslights.run_all` and `"$P" -m pipeline.usdates.build` for the other two national reviews. These use cached sources. Run `"$P" -m pipeline.japan` to retrieve missing Japan Coast Guard documents and verify the inventory. Packaging checks [record readings](../research/japan.md) by page coordinates against local copies. Reconciliation includes the [rights review](../research/validation/uscg_claim_rights.csv), the NPS source for Raspberry Island and the [US episode checks](../research/validation/us_episode_review.csv). `projection` reconciles evidence with stations and `episode_support` checks joins during packaging.
- **[Historical ship reports](../research/shiplogs.md).** Run `"$P" -m pipeline.shiplogs` to fetch any missing files from the three GDEX archives, `"$P" -m pipeline.shiptracks` to verify and index the series by year, and `"$P" -m pipeline.shipweather` to aggregate it. Packaging verifies hashes and repeats the join to dated events. `observability` builds station availability windows and compares them with aggregate diagnostics.

**Protect the frozen files.** `release` builds in a temporary directory, checks keys and integrity, runs WebAssembly queries and replaces the previous directory. Immutable source files and release files can share an inode. Write replacements to new files and rename them. Never edit shared bytes in place. Regenerating indexes can change the DuckDB container hash. Rebuild the contract and verify every snapshot. Binary output can vary across GDAL, DuckDB and numerical library versions.

## Stage dependencies

The table lists modules within `pipeline`. Linked reports describe inputs, inventories, commands and exceptions. Repeat checks after changing a source.

| Stage | Inputs and processing order |
| --- | --- |
| Inventory | `sources` with tasks `nga uscg wikidata osm hotham`, then `registry`, `lights`, `signals`, `link` and `classify`. `bulletins` checks availability. [National](../research/national.md), [operational status](../research/vintages.md) and [regional](../research/regional.md) sources have separate manifests. |
| Identity | `nps`, `chronology`, `catalog`, `stations`, `components`, `registers`, [chronicles](../research/chronicles.md), `events`, `physical`, `dimensions` and [materials](../research/fabric.md). `transfer`, `support` and `contextual` are evaluation only. `projection` writes to `reviewed/global` and preserves the baseline inventory. |
| Terrain | [CPU pilot](../research/optics.md), `cuda_check` and `world` generate grids. `world_export` and `atlas_optics` consolidate layers. Process `--potential`, `--additional`, `--hydro` and `--odbl` separately. `tilepack world potential additional hydro odbl` creates scenario tiles. `relief` consolidates remaining thresholds. See [physical limitations](../research/audits/AUDIT_WAVE_2.md). |
| Images | `commons` for P18, `commons --categories 10000 --list-only` for P373. `category_metadata` batches direct titles. `triage` checks attribution and selection. `vision` encodes new thumbnails. `attributes` processes descriptions and photos. `profiles` segments candidates with known heights. Keep evaluation labels separate. See the [protocol](../research/audits/AUDIT_WAVE_3.md). |
| History | [Archives](../research/archives.md), `ocr`, `transcripts`, `spreads`, `passage_ocr`, `incident_context` for anchor and solar-time checks before packaging, [tables](../research/cells.md) and [monthly validation](../research/monthly_corpus.md). `monthly_audit` checks readings and `annual` checks the later compilation. [Casualties](../research/maritime.md), [Ireland](../research/irish_places.md), `maritime_screen`, `irish_screen`, `replicate` and [designs](../research/designs.md). Exclude simulations from the package. |
| Coast | [Sentinel and wave series](../research/coast.md), `escarpments`, `england`, `usgs` and `dea`. English scenarios, US historical transects and satellite series measure different phenomena. |

Run `"$P" -m pipeline.archives.run_all --from-cache` to reproduce primary archive processing from cache. Changes to source files invalidate hash joins and require repeating dependent checks. Keep credentials and original downloads outside Git.

The [Canadian appendices](../research/canada_inquiries.md) require the column OCR cache. Run `"$P" -m pipeline.canada_inquiries.build_all` and, after `maritime_screen`, run `"$P" -m pipeline.canadian_screen`. Check the [five printed discrepancies](../research/validation/canada_dates.csv) against the original pages without adjusting dates to fit.

For the [inquiry index](../research/judgments.md), run `"$P" -m pipeline.inquiries.run_all --from-cache` and `"$P" -m pipeline.case_index` with both generation tests, both selection batches and the original PDF and XML cached. The index reuses existing inference outputs. Intervals and supplementary episodes remain in separate tables.

## Billing and provenance

Remote jobs use their own module as `__main__`, `MODAL_PROFILE=alejandrotreny100`, the isolated Modal 1.6.3 client in `_local/modal` and a fresh job identifier. The [launcher](accelerator.py) checks the reservation and records completion even if computation fails. The [ledger](MODAL_BUDGET_LEDGER.md) includes failed attempts. Keep the full reservation until billing shows the gross cost. With the Modal CLI on PATH, `"$P" -m pipeline.budget` reconciles existing charges without starting inference. Repeating a paid job incurs a new charge. Local verification never resubmits closed jobs.

French publications require the frozen [0.5.5 reference](../research/validation/reference_055.json) in `data/processed/reference_055/global/`. Run `"$P" -m pipeline.fr_optics.build` from local copies or add `--fetch` for missing files. The [review](../research/fr_optics.md) includes a second check of optical system changes. Projection verifies scans and hashes again.

## Final inputs for 0.5.6

The [gallery](../research/validation/gallery.md) uses saved results from `enc-13`, `detail-14` and `outline-10`. Cohort 056 is complete. The supplementary selection records the original candidate population for verification only. Cleanup removed 424 partial downloads. They never entered `commons/thumbs`, model inputs or the package. Repeat checks against the frozen cache without extending the gallery.

Rebuilding `separate/flan` requires the precomputed `data/processed/census_optics/bundle/`, its hashes and local grids under `grids/`. The original command was `"$P" -m pipeline.census_optics --fetch`. With 45 tiles and indexes cached, run `"$P" -m pipeline.census_optics` if needed. Packaging checks the F-LAN edition, dictionary and year alignment. It repeats position checks only for the SHOM branch. See [geometry coverage](../research/census_optics.md).
