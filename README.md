# Pharos Atlas

[**Explore the chart**](https://aleetreny.github.io/pharos-atlas/) · [**Download the dataset**](https://doi.org/10.5281/zenodo.25259968) · [How to cite](#how-to-cite) · [Sources and credits](https://aleetreny.github.io/pharos-atlas/data/credits.txt) · [Run and deploy](web/README.md)

How do you recognise Málaga from the sea at night? Look for three flashes close together and a fourth on its own. [La Farola](https://aleetreny.github.io/pharos-atlas/#light=wd:Q5669119) repeats that sequence every 20 seconds.

Pharos Atlas is an interactive chart of **14,612 lighthouses and coastal lights across 173 countries and territories**, by [Alejandro Treny Ortega](https://orcid.org/0009-0006-5270-0481). Click the chart to enable sound, then move along the coast to hear the rhythms of nearby lights. Compare 9,559 towers at the same scale, explore 6,120 entries with photographs or archival images, and see how fog and headlands shape the water a light can reach.

**Never use this chart for navigation.** It includes historical lights. Positions, characteristics and operating status may have changed.

## Run locally

From the repository root, run the following command and open [localhost](http://127.0.0.1:8766/).

```sh
python3 -m http.server 8766 --directory web --bind 127.0.0.1
```

The [static viewer](web/README.md#run-locally) works from a fresh clone. Photographs load from external collections on demand. Rebuilding the chart requires additional local data.

## Download the data

[Version 1.0.0 ZIP, 1.44 MB](https://zenodo.org/records/25259968/files/pharos-atlas-1.0.0.zip?download=1) · [Data dictionary](pipeline/zenodo/CODEBOOK.md) · [Source terms](pipeline/zenodo/SOURCES.txt)

The catalogue contains the same 14,612 stations as the chart. Choose CSV for tables or GeoJSON for maps. Join the four companion tables on `station_id` to study light signals, fog signals, first lighting dates and modelled luminous range. The [dataset guide](pipeline/zenodo/README.md) explains how to flag estimated timings, approximate country assignments and possible duplicates.

The ZIP includes SHA-256 checksums. Verify it without a local database using `python3 pipeline/zenodo/verify.py pharos-atlas-1.0.0.zip`.

[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) covers the selection, arrangement and documentation of the dataset. Individual source terms still apply. The licence excludes software, photographs and private research files.

<a name="cómo-citar"></a>

## How to cite

**Dataset** · Treny Ortega, A. (2026). *Pharos Atlas — Global catalogue of 14,612 lighthouses and coastal lights* (Version 1.0.0) [Data set]. Zenodo. [https://doi.org/10.5281/zenodo.25259968](https://doi.org/10.5281/zenodo.25259968)

Cite the DOI of the version used in your analysis. For the catalogue as a whole, use the [all-versions DOI](https://doi.org/10.5281/zenodo.25259967). The [dataset citation](pipeline/zenodo/CITATION.cff) is also available in CFF format.

**Interactive chart** · Treny Ortega, A. (2026). *Pharos Atlas: An interactive world atlas of lighthouses and coastal lights* (15 December 2026 edition). [https://aleetreny.github.io/pharos-atlas/](https://aleetreny.github.io/pharos-atlas/)

**Software** · Treny Ortega, A. (2026). *Pharos Atlas: An interactive world atlas of lighthouses and coastal lights* (version 2026-12-15, [revision `5e6c171`](https://github.com/aleetreny/pharos-atlas/tree/5e6c1711dbd63689e9b9ee27241f3bafdc4857ff)) [Software]. GitHub. [https://github.com/aleetreny/pharos-atlas](https://github.com/aleetreny/pharos-atlas)

GitHub generates APA and BibTeX references from [`CITATION.cff`](CITATION.cff) under **Cite this repository**. The date identifies the web edition. Version 0.5.6 identifies the underlying research package.

When reproducing images or reusing third-party data, retain the attribution and licence shown in the station entry and [credits](web/data/credits.txt).

## Research package 0.5.6

The [verification report](research/audits/FINAL_COMPLETENESS_AUDIT.md) records `product_backend_ready=true` for the 15 December 2026 snapshot. The complete package occupies 4,876,825,833 bytes under `data/processed/release/`. GitHub hosts the code, tests, documentation and static chart. The original source files and full research package are stored separately.

To work with the full package, restore the entire directory, including `manifest.json` and `SHA256SUMS`.

1. Follow the [data contract](docs/FRONTEND_DATA_CONTRACT.md) and resolve all paths against the same snapshot. The chart can use precomputed outputs without running the models again.
2. Start with `search.json.gz` and the `stations` layer of `stations.pmtiles`. Join by `station_id`. The research package contains 15,060 provisional counting units, 14,744 with coordinates.
3. Attach `pharos.duckdb` read-only and query `station_assets`. See the [27 verified DuckDB-WASM queries](docs/FRONTEND_DATA_CONTRACT.md#consultas-verificadas).
4. The base package links to 2,627 primary photographs in `hybrid/hero_candidates.parquet`. Another 314 stations have uncurated P18 alternatives in `hybrid/triage.parquet` with `fallback_p18=true`. Display each file’s attribution and licence.

The package includes [211 first lighting dates and 18 Fresnel conversions](research/episodes.md), 518 silhouettes and 757 NGA and USCG sound programmes. The [verification guide](pipeline/README.md) describes local checks that incur no Modal charges.

The Zenodo release covers the public selection above. Human review and [layer-specific rights checks](docs/FRONTEND_DATA_CONTRACT.md#licencias-y-trazabilidad) remain outstanding for the full research package, so its manifest retains `release_ready=false`. ODbL data remain separate. All three causal estimates are null because the evidence is insufficient.

## Research goals and methods

The [original proposal](docs/GOAL_SPEC.md) set three goals. The [final audit](research/audits/FINAL_COMPLETENESS_AUDIT.md) records what each stage achieved.

- **PharosGlobal.** The target was 20,000–25,000 historical lighthouses and major coastal lights, distinguished from more than 90,000 buoys. Sources included NGA, USCG, Wikidata, national registers and the LAN and F-LAN censuses. The catalogue distinguishes `year_first_lit`, `year_tower_built` and `year_fresnel_upgrade`. The visibility model uses Copernicus DEM at 30 m, Earth curvature, refraction, terrain occlusion, IALA sectors and Allard’s law.
- **Historical safety.** The original OCR plan targeted 50,000–100,000 pages of nineteenth-century maritime records. The proposed tests compared clear nights with daylight and fog, examined terrain shadows and studied Fresnel conversions. The [literature audit](research/00_literature_causal_and_cv_audit.md) explains the pre-lighting spike in reported wrecks and the limits of UKHO coverage.
- **Interactive atlas.** The design combined cartography, light rhythms, synthetic fog signals, tower comparisons, Fresnel optics and satellite observations. The [viewer guide](web/README.md) documents the features and coverage of the published edition.

## Repository guide

| Path | Contents |
| --- | --- |
| [AGENTS.md](AGENTS.md) | Contributor instructions and research safeguards |
| [web/](web/) | Static chart, data exporters and browser tests |
| [pipeline/](pipeline/) | Catalogue integration, OCR, CUDA viewsheds, computer vision and econometrics |
| [pipeline/zenodo/](pipeline/zenodo/) | Public dataset, field definitions, provenance and verification |
| [docs/](docs/) | [Project vision](docs/CONTEXTO_Y_VISION.md), [related work](docs/AUDITORIA_COMPETITIVA.md), [sources](docs/FUENTES_Y_DATOS_VERIFICADOS.md) and [model design](docs/ARQUITECTURA_ML_CAUSAL_Y_CV.md) |
| [research/](research/) | [Initial pilots](research/audits/AUDIT_WAVE_0.md), [validation plan](docs/PLAN_VALIDACION_72H.md), [comparison with Wreck Atlas](research/01_comparative_decision_context.md) and [audit reports](research/audits/) |

The original research notes and internal project briefs are primarily in Spanish.
