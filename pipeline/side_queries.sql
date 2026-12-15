-- Serie por punto físico sin imputación entre torres
SELECT e.station_id, e.entity_id, c.site_id, c.sen_m_yr, c.shift_m,
       c.slope_deg, c.hs_p99_m, c.review_count, c.check_position
FROM read_parquet('separate/coast/entity_links.parquet') e
JOIN read_parquet('separate/coast/coast.parquet') c USING (site_id)
WHERE c.series_ok AND c.approach_flag ORDER BY c.site_id;

-- Siniestros cercanos con año de pérdida y distancia, sin asignar tratamientos
SELECT l.station_id, count(DISTINCT l.reference_id) AS losses
FROM read_parquet('separate/maritime/station_losses.parquet') l
JOIN read_parquet('separate/maritime/losses.parquet') r USING (reference_id)
JOIN counted_stations s USING (station_id)
WHERE l.distance_m <= 15 * 1852 AND r.loss_year BETWEEN 1800 AND 1913
GROUP BY l.station_id ORDER BY losses DESC, l.station_id;

-- Perfiles autorizados por el filtro visual, con la licencia de la imagen original
SELECT station_id, anchor_basis, height_anchor_mm, xy_height_units,
       Artist, Credit, Attribution, descriptionurl, LicenseShortName, LicenseUrl, changes
FROM read_parquet('separate/profiles/outlines.parquet')
WHERE review = 'complete' AND status = 'screened' ORDER BY station_id LIMIT 10;

-- Observaciones de varada por episodio dentro de veinte años, sin tratar el año cero
SELECT e.station_id, e.episode, e.episode_year, e.source_id,
       count(*) FILTER (WHERE relative_year < 0) AS earlier,
       count(*) FILTER (WHERE relative_year > 0) AS later
FROM read_parquet('separate/maritime/episode_links.parquet') e
WHERE e.cause_harmonized = 'stranding_or_grounding'
  AND abs(e.relative_year) BETWEEN 1 AND 20
GROUP BY e.station_id, e.episode, e.episode_year, e.source_id ORDER BY e.station_id;

-- Derivado SHOM bajo licencia propia, sin unirlo a las otras pérdidas
SELECT e.station_id, e.episode, e.episode_year, l.license, count(*) AS observations
FROM read_parquet('separate/shom/episode_links.parquet') e
JOIN read_parquet('separate/shom/losses.parquet') l USING (reference_id)
WHERE abs(e.relative_year) BETWEEN 1 AND 20
GROUP BY e.station_id, e.episode, e.episode_year, l.license ORDER BY e.station_id;

-- Cobertura observacional por estación, sin imputar años ausentes
SELECT station_id, count(*) AS sampled_years, sum(reports) AS reports,
       sum(vv_valid) AS visibility_coded, sum(bright_night) AS bright_night_reports
FROM read_parquet('separate/shiplogs/series.parquet')
GROUP BY station_id ORDER BY sampled_years DESC, station_id LIMIT 25;

-- Ventanas con fuentes comunes de pérdidas y años observados a ambos lados
SELECT episode, years, omit_pre, count(*) AS episodes,
       count(*) FILTER (WHERE common_sources > 0) AS paired_losses,
       count(*) FILTER (WHERE joint_year_sources > 0) AS paired_with_log_years,
       count(*) FILTER (WHERE moving_vv_years_pre > 0 AND moving_vv_years_post > 0)
          AS both_moving_with_visibility
FROM read_parquet('separate/maritime/support_windows.parquet')
GROUP BY episode, years, omit_pre ORDER BY episode, years, omit_pre;

-- Primer encendido japonés, con fuente de la fecha y prueba de inicio de servicio
SELECT s.station_id, j.number, j.name_ja, e.exhibition_date,
       j.source_url, j.source_pdf_page, j.review_url, j.license
FROM read_parquet('separate/history/jcg.parquet') j
JOIN counted_stations s ON s.station_id = j.candidate_station_id
JOIN event_claims e ON e.event_id = s.year_first_lit_claim_id
WHERE j.decision = 'first_service' AND e.source = 'jp_jcg'
  AND e.evidence_sha256 = j.evidence_sha256
ORDER BY e.exhibition_date;

-- Matriz de errores por proveedor excluido del ajuste y resultado de admisión vigente
SELECT source, count(*) AS n,
       count(*) FILTER (WHERE crossfit_positive AND admitted) AS admission_tp,
       count(*) FILTER (WHERE NOT crossfit_positive AND admitted) AS admission_fp,
       count(*) FILTER (WHERE crossfit_positive AND NOT admitted) AS admission_fn,
       count(*) FILTER (WHERE crossfit_positive AND role) AS model_tp,
       count(*) FILTER (WHERE NOT crossfit_positive AND role) AS model_fp,
       count(*) FILTER (WHERE crossfit_positive AND NOT role) AS model_fn
FROM read_parquet('separate/transfer/roles.parquet')
WHERE held_out_provider
GROUP BY source ORDER BY source;

-- Fragmentos seleccionados dentro de cada expediente, sin interpretación causal
SELECT s.job, s.pilot, s.field, count(*) AS searched,
       count(*) FILTER (WHERE s.status = 'literal') AS selected_literal,
       count(*) FILTER (WHERE s.status = 'unknown') AS abstentions
FROM read_parquet('separate/judgments/reports.parquet') r
JOIN read_parquet('separate/judgments/spans.parquet') s USING (record_uid)
WHERE NOT r.causal_eligible AND NOT s.causal_eligible
GROUP BY s.job, s.pilot, s.field ORDER BY s.job, s.field;

-- Mantener los extremos del intervalo solar separados de la luz descrita
SELECT scope, light, visibility, solar_60min, solar_90min, count(*) AS strandings
FROM read_parquet('separate/judgments/anchors.parquet')
WHERE NOT position_observed AND historical_exposure IS NULL AND NOT causal_eligible
GROUP BY ALL ORDER BY scope, light, visibility, solar_60min, solar_90min;

-- Las coincidencias documentales no se cuentan como nuevas pérdidas
SELECT a.series, o.difference_days = 0 AS same_day, count(*) AS pairs,
       count(DISTINCT o.reference_id) AS registry_entries,
       count(a.stranding_clock) AS clocks
FROM read_parquet('separate/canada/references.parquet') a
JOIN read_parquet('separate/canada/overlap.parquet') o USING (record_uid)
JOIN read_parquet('separate/maritime/losses.parquet') m USING (reference_id)
WHERE NOT a.duplicate AND NOT a.hearing_precedes_loss AND NOT o.identity_confirmed
  AND NOT a.causal_eligible AND NOT o.causal_eligible AND NOT m.causal_eligible
GROUP BY ALL ORDER BY 1,2;

-- Una posición por radio. No multiplicar la serie al unir puntos de referencia.
SELECT d.radius_m, d.status, count(*) AS positions,
       count(d.review_count) AS scored, count(d.sentinel_sen) AS trends,
       median(abs(d.sentinel_sen - d.landsat_sen)) AS median_error_m_yr
FROM read_parquet('separate/dea/sites.parquet') d
JOIN read_parquet('separate/coast/coast.parquet') c USING(site_id)
WHERE c.country = 'AU' AND c.series_ok
GROUP BY d.radius_m, d.status ORDER BY d.radius_m, d.status;

-- Geometrías condicionales por luz censada, sin multiplicar torres por año
SELECT c.census_id, c.name, c.year, c.optic, c.lamp_m, c.night_km,
       c.grid_id, c.open_km2, c.shadow_km2, c.shared_coordinates
FROM read_parquet('separate/flan/observations.parquet') c
WHERE c.status='computed' AND c.census_id IN ('1863_39','1863_40','1863_131','1863_158')
ORDER BY c.census_id, c.year;

-- Sensibilidad espacial y temporal, derivado CC BY-SA de SHOM
SELECT diagnostic, count(*) AS light_loss_pairs, count(DISTINCT reference_id) AS losses
FROM read_parquet('separate/shom/census_brackets.parquet')
WHERE NOT treatment_eligible GROUP BY diagnostic ORDER BY diagnostic;

-- Imágenes P18 opcionales, sin veto y sin principal estricta
SELECT station_id, qid, sha1, title, thumburl, descriptionurl, Artist,
       Credit, Attribution, LicenseShortName, LicenseUrl, UsageTerms
FROM read_parquet('hybrid/triage.parquet')
WHERE fallback_p18 ORDER BY station_id;
