# Pharos Atlas — Global catalogue of 14,612 lighthouses and coastal lights

**Dataset version 1.0.0** · [Zenodo](https://doi.org/10.5281/zenodo.25259968) · [Interactive chart](https://aleetreny.github.io/pharos-atlas/) · [Code and methods](https://github.com/aleetreny/pharos-atlas)

The catalogue describes the 14,612 entries in the 15 December 2026 edition of Pharos Atlas. They include active and historical lighthouses, major lighted aids and inland lights. Of these, 14,576 have a country or territory label across 173 distinct codes and 36 have none. A country label can be approximate. **Never use this dataset for navigation.** Positions, signals and operation may have changed.

## Using the tables

Start with `stations.csv` for tabular work or `stations.geojson` for mapping. These are two representations of the same stations. Join each companion table to the station table by the exact text of `station_id`, retaining unmatched stations. All files use UTF-8. In programs that treat the string `NA` as missing, explicitly preserve it as the country code for Namibia.

| File | Rows | Observation |
| --- | ---: | --- |
| stations.csv | 14,612 | One mapped station, with 9,559 reported tower heights |
| light_signals.csv | 11,267 | One selected light characteristic per covered station, including incomplete timings |
| fog_signals.csv | 416 | One fog signal per covered station, 328 with timed sequences |
| first_light.csv | 210 | A documented first lighting with its reference |
| luminous_range.csv | 7,466 | Three modelled visibility scenarios per covered station |

The [codebook](CODEBOOK.md) defines each field. For example, filter `timing` to `published` and `published_repeated` for 5,131 cycles supported by reported intervals. Another 876 cycles use equal light and dark durations. Fixed lights, assumptions and incomplete sequences have separate flags. Empty fields indicate unavailable or inapplicable information. The archive contains no photographs or audio files.

## Selection and uncertainty

The web selection starts from PharosGlobal 0.5.6 and its supplements. Source records were linked by identifiers, name and location. One representative per provisional count unit is retained. The web exporter removed 132 records from the 14,744 located units, including ancillary buildings and aviation aids. Names were shortened for display. Records were normalised to metric heights and nautical miles. The atlas chooses one example light per station, favouring usable timing and visibility evidence. A local identifier need not track a single physical tower through reconstruction.

Historical lists, national registers and Wikidata differ in date, scope and precision. Coverage is uneven. The 267 stations with unresolved code conflicts are flagged. Excluding these reduces ambiguity but does not eliminate all possible duplicates. Automated and AI-assisted processing can introduce errors. Human review of the full inventory is incomplete. The chart is neither a census of operating lights nor a historical panel. Missing observations cannot establish absence.

## Citation and reuse

Treny Ortega, A. (2026). *Pharos Atlas — Global catalogue of 14,612 lighthouses and coastal lights* (Version 1.0.0) [Data set]. Zenodo. https://doi.org/10.5281/zenodo.25259968

Alejandro Treny Ortega licenses the original selection, arrangement and documentation under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Retain the separate credits and terms in [SOURCES.txt](SOURCES.txt) and the tables. Indicate modifications. Public domain material retains its status. The DOI identifies this dataset edition. The chart and its source code have their own citation.

## Verification

After extraction, run `shasum -a 256 -c SHA256SUMS` or `sha256sum -c SHA256SUMS`. The manifest lists the schema and the chart revision. The repository contains the [exporter and standalone archive verifier](https://github.com/aleetreny/pharos-atlas/tree/main/pipeline/zenodo). Running the exporter requires the frozen local research databases. The data in this archive can be used without those databases or a running copy of the website.
