# Pharos Atlas 1.0.0 field guide

All CSVs have a header, commas between fields and double quotes for escaping. Decimal separator is a point. Empty fields mean missing or inapplicable. Binary flags are 1 for yes and 0 for no. Read identifiers, codes, source references and arrays as text. A nautical mile (NM) equals 1,852 metres. Times are in milliseconds (ms).

## stations.csv and stations.geojson

GeoJSON uses WGS84 point coordinates in longitude, latitude order. Each feature has the station key as its id and the same fields as the CSV in properties. Missing values are null.

| Field | Meaning |
| --- | --- |
| station_id | Unique text key in this edition. Source prefix and identifier separated by a colon. Also the join key in each companion table. |
| name | Short chart label. Labels can repeat or use a list number when a name is unknown. |
| country_code | Two-letter country or territory label. NA means Namibia. Blank for 36 records. |
| country_basis | source for a catalogue label, nearest_0.25deg for the closest Natural Earth polygon within 0.25 degrees, list_region for a country inferred from the list heading, unknown otherwise. These are approximate geographic labels without jurisdictional meaning. |
| latitude, longitude | Station position in decimal degrees rounded to five places. Coordinate precision varies. |
| station_source, station_terms | Origin of the representative station and its source terms. The part of station_id after the prefix is the original record identifier. |
| members | Number of catalogue objects grouped in the station. Does not count lamps. |
| code_conflict | Unresolved identifier conflict affecting the count representative. Avoid assigning the record's history to other towers. |
| primary_light_held | The primary observation was withheld for identity, type, optical or status concerns. A separately supported national characteristic may remain. |
| tower_height_m | Height of the structure in metres. Precision follows the chart and does not measure accuracy. |
| tower_basis | P2048 for Wikidata height, NGA_structure_ft for a height converted from feet in a list description, national_height for an official register. For stations with a traced profile the underlying anchor measurement takes precedence. |
| tower_source, tower_reference, tower_terms | Origin, source key and terms of the height measurement. The original images and traced profiles are excluded. |
| focal_height_m, focal_source | Height of the light above the source's water reference and its origin. May include elevation of the site. Vertical datums vary. |
| range_nm, range_source | Reported range in NM and its source. Definitions can vary among authorities. This is distinct from the atmospheric scenarios. |
| list_source, list_reference | NGA or USCG and the selected list number, when used. Preserve as text. |
| chart_url | Link to the station in the interactive atlas. |

## light_signals.csv

A row describes the example light selected for a station. It can lack a reproducible cycle. No row means no selected characteristic. Colour codes describe the light rather than the paint. Multiple colours do not by themselves establish alternation or sector bearings.

| Field | Meaning |
| --- | --- |
| source, source_url, source_terms | Origin, link where available and source terms. For nga and uscg use the list reference on the station row. |
| characteristic | F fixed, FL flashing, LFL long flashing, ISO isophase, OC occulting, Q quick, VQ very quick, UQ ultra quick, IVQ interrupted very quick, MO Morse, DIR directional, AL alternating, FFL and FLFL combined steady and flashing levels. |
| groups | JSON array of group sizes in chart order. |
| colours | W white, R red, G green, Y yellow, B blue, O orange. |
| morse | Morse character if specified. |
| long_flash | Additional long-flash flag in a grouped quick sequence. LFL is encoded separately in characteristic. |
| steady_background | Lower steady level between brighter peaks. |
| timing | How the sequence was obtained, as defined below. |
| period_ms | Duration of a full cycle when available, including inferred periods. A fixed light needs no period. |
| steps_ms | Signed JSON array of consecutive intervals. Positive means lit or peak, negative means dark or the lower steady level. Alternating colours can have consecutive positive intervals without darkness. Absolute values sum to period_ms. A cycle has no known absolute start time. |

| Timing | Rows | Interpretation |
| --- | ---: | --- |
| published | 5,057 | Reported intervals agree with the cycle. |
| published_repeated | 74 | A repeated pattern in the input was reduced to the reported cycle. |
| equal_halves | 876 | Equal light and dark intervals from an isophase characteristic. |
| constant | 743 | Steady light without timed intervals. |
| assumed_widths | 3,978 | The chart estimates interval durations. |
| assumed_period | 356 | The chart estimates the period. |
| timing_conflict | 128 | Inconsistent intervals. No sequence released. |
| insufficient | 55 | Too little detail for a sequence. |

## fog_signals.csv

The fields source and emitter identify the list provider and the reported equipment type. Link to list_reference in stations.csv. For 328 timed signals, period_ms is one cycle, blasts counts its sound bursts and steps_ms is a JSON array of alternating sound and silence durations, starting with sound. Unlike light intervals, all these values are positive. Empty timing fields describe equipment only. No audio recordings are included.

## first_light.csv

The fields year_first_lit and date_first_lit give a documented first exhibition year and, where established, an ISO calendar date. Neither field reports construction, later replacement, or optical conversion. No Wikidata inception dates are substituted. The fields source, source_url, source_terms and attribution identify the evidence, its terms and any separately recorded credit. Some legacy links point to archived copies. Historical names and site continuity require care.

## luminous_range.csv

The fields clear_nm, haze_nm and fog_nm report the modelled luminous range in NM at meteorological visibility of 20, 5 and 1 NM respectively. The chart derives these scenarios using Allard's law and takes the maximum across available colours. The release includes the subset with all three mapped scenarios. These scalar distances do not encode sectors, terrain shadows, the geographic horizon or observed weather. They must not be interpreted as a safe approach distance.
