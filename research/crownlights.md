# Primer encendido de estaciones de Nueva Zelanda y Canadá

Revisión del 15 de diciembre de 2026. Se aceptaron **42 primeros encendidos de estaciones distintas** entre 1734 y 1941. Las 42 tenían vacío `year_first_lit` en el corte de 15 329 estaciones de SHA-256 `461e1731613a40abb8dff1cdace2aa6afff2c6fafb1cdfbe2ec0720a128f0e83`. Se consultó en lectura la copia fija `data/processed/reference_040/global/`. La proyección 0.5.0 admite 35 de las 42 fechas, con las excepciones y cambios de fuente que documenta [la conciliación](episodes.md). La revisión cubre las fuentes indicadas y queda abierta a otros archivos nacionales.

| País | Candidatos revisados | Primeros encendidos aceptados | Primeros encendidos descartados | Conversiones Fresnel aceptadas / examinadas |
|---|---:|---:|---:|---:|
| Nueva Zelanda | 44 | 30 | 12 | 0 / 2 |
| Canadá | 25 | 12 | 8 | 0 / 5 |
| Total | 69 | 42 | 20 | 0 / 7 |

## Qué se verificó

Se exigió una mención explícita de primera luz, año y emplazamiento identificable en la época. El identificador de la entidad coincide con el representante de la estación en `membership.parquet`. Se descartaron conflictos de código y asignaciones ambiguas. Los 27 descartes conservan los candidatos por separado y ambos identificadores finales nulos. Las notas por fila están en [Nueva Zelanda](../pipeline/crownlights/nz.tsv), [Canadá](../pipeline/crownlights/ca.tsv) y en el campo local `assessment`. Ningún evento se habilita para tratamiento causal.

- En **30** casos se contrastaron nombre, posición y contexto. Las 12 posiciones canadienses distan como máximo 146,3 m de la referencia moderna de la guardia costera. Las otras 18 distan como máximo 1469,4 m de las coordenadas al minuto de Maritime NZ. El cotejo actual identifica estaciones sin reconstruir la posición histórica de cada torre.
- En **10** casos se usaron el nombre inequívoco y la documentación histórica. Por ejemplo, Akaroa Head y Portland Island se enlazan al emplazamiento original aunque sus torres se trasladaran. Para East Cape faltaba una correspondencia con East Island en 1900. En French Pass se identificó Channel Point y se excluyó el arrecife.
- En **2** casos la posición de la ficha era incompatible. Raratoka en Foveaux Strait identifica Centre Island pese a una discrepancia de 689 km. En Cape Foulwind la discrepancia es de 37 km. El [informe de 1877](https://paperspast.natlib.govt.nz/parliamentary/AJHR1877-I.2.2.3.33/1) y cuatro tablas respaldan 1876. Se descartaron 1874 en la narración moderna y 1926 para la nueva torre.

Se examinaron las 23 fichas locales de Maritime NZ y las tablas de 1909, 1914, [1915](https://paperspast.natlib.govt.nz/imageserver-parliamentary/AJHR1915-I.2.3.2.17.pdf#page=32) y 1917 del Marine Department. Las reediciones comparten información. El texto indexado de 1914 duplica East Cape y Kaipara con años ajenos. Solo se usaron coincidencias exactas de estación normalizada y año, sin trasladar fechas entre filas. La descarga del PDF de Papers Past devolvió 403. Para **10** aceptados la referencia principal es un extracto indexado. En esos casos `raw_sha256` identifica el extracto guardado y `raw_scope=indexed_excerpt`. Los otros 32 conservan la respuesta completa.

En Canadá se contrastaron las versiones inglesa y francesa del registro federal para 80, 11739 y 14574. East Ironbound se construyó en 1870 y encendió en 1871. En [Louisbourg](https://parks.canada.ca/lhn-nhs/ns/louisbourg/decouvrir-discover/phare-lighthouse) se conservó 1734 y se descartó 1924. Se cotejaron visualmente las páginas digitalizadas de Bush, Babaian y el debate sobre Île Verte. El informe de 1874 sobre Sand Point quedó fuera del recuento por ambigüedad geográfica.

**Ópticas.** Se excluyeron dos lentes originales, dos cambios sin identificación suficiente de la óptica y tres casos ligados a torres nuevas. En [Fort Amherst](https://publications.gc.ca/collections/collection_2018/mstc-cstm/NM33-1-2006-eng.pdf#page=85) consta el cambio de sistema catóptrico a dióptrico en 1852. El registro federal 14452 sitúa una torre nueva ese año. Queda sin demostrar una conversión Fresnel sobre la torre anterior.

## Reutilización

`open_redistribution_ok` rige exclusivamente el hecho estructurado aislado. [NZGOAL, apartado 176](https://data.govt.nz/assets/Uploads/nzgoal-version-1-appendix-3.pdf#page=3) y la [guía canadiense](https://ised-isde.canada.ca/site/ised/en/about-copyright) distinguen el hecho de su expresión. Se mantienen la procedencia y las condiciones por fila.

- **24 hechos aislados** proceden de textos con restricciones de copia. Son 19 de [Maritime NZ](https://maritimenz.govt.nz/about-us/contact-us/copyright-statement/) y cinco de [Parks Canada](https://parks.canada.ca/termes-terms), [Terranova y Labrador](https://www.releases.gov.nl.ca/releases/2006/tcr/0519n06.htm), [Senado](https://sencanada.ca/en/committees/about/permission/) y [Cámara de los Comunes](https://www.ourcommons.ca/Content/House/391/debates/129/han129-e.pdf#page=94). Sus textos permanecen locales.
- **12** proceden de obras históricas de la Corona con derechos expirados en el país de origen. Son diez de los informes neozelandeses anteriores a 1944 según [Te Papa](https://www.tepapa.govt.nz/assets/76067/1687925901-copyright_in_museums.pdf#page=8) y [Papers Past](https://paperspast.natlib.govt.nz/help/copyright), y dos del texto de [Bush de 1975](https://publications.gc.ca/collections/collection_2018/pc/R61-2-1-9-eng.pdf#page=45) conforme al [artículo 12 canadiense](https://laws-lois.justice.gc.ca/eng/acts/C-42/section-12.html). Esta clasificación no abarca imágenes ni digitalizaciones.
- **5** proceden de [Federal Heritage Designations de Parks Canada](https://open.canada.ca/data/en/dataset/49d5ba7d-d860-40d9-9183-892979e4acbe). Contains information licensed under the [Open Government Licence – Canada](https://open.canada.ca/en/open-government-licence-canada/) (v2.0).
- **1** procede de [Cape Brett](https://www.doc.govt.nz/parks-and-recreation/places-to-go/northland/places/cape-brett-and-whangamumu-area/heritage-sites/cape-brett-lighthouse/). Source: Department of Conservation (NZ). Fecha reducida al año según [CC BY 4.0](https://www.doc.govt.nz/footer-links/copyright/).

Las coordenadas de contraste quedan en la auditoría local. Contains information published by the Canadian Coast Guard and Department of Fisheries and Oceans licensed under the [Canadian Coast Guard Open Information Licence](https://www.canada.ca/en/canadian-coast-guard/corporate/publications/open-information-licence.html). Los originales se ofrecen gratuitamente en [CCG](https://www.canada.ca/en/canadian-coast-guard.html) y [NOTMAR](https://www.notmar.gc.ca/).

## Reproducción local

[El inventario](../pipeline/crownlights/sources.json) registra 24 archivos adicionales por 108 022 821 bytes. Se requieren las cachés de Maritime NZ, Parks Canada y CCG, el catálogo, PyArrow y Poppler. Desde la raíz se ejecutan estas órdenes sin red.

```sh
export PYTHONPATH="$PWD/_local/deps:$PWD" PYTHONDONTWRITEBYTECODE=1
py=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
"$py" -m pipeline.crownlights.build
"$py" -m unittest -v pipeline.crownlights.test_crownlights
```

Las ocho pruebas cubren reconstrucción, integridad de fuentes, representantes, fechas conflictivas, posiciones, torres, ópticas y exclusión de extractos. Las salidas locales viven en `data/processed/crownlights/`. Usar **solo `facts.parquet`** con sus atribuciones para redistribución. `events.parquet` contiene evidencia local y su SHA-256 sobre texto UTF-8 normalizado. `audit.json` contiene recuentos y huellas de entradas y salidas.
