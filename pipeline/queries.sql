-- Recuento provisional sin duplicar estaciones en conflicto
SELECT country, count(*) AS sites, count(year_first_lit) AS dated
FROM counted_stations GROUP BY country ORDER BY sites DESC;

-- Identidad y programa de cada señal de Eddystone, incluyendo la secundaria
SELECT station_id, light_id, is_primary, kind, timing, signature, audio
FROM station_signals WHERE parent_light_id = 'nga:114-132'
ORDER BY is_primary DESC, light_id;

-- Arcos de Eddystone con sus rumbos de publicación y de emisión
SELECT s.station_id, a.light_id, a.published_from, a.published_to,
       a.from_light_deg, a.to_light_deg, a.colour
FROM station_signals s
JOIN (SELECT * FROM sectors UNION ALL BY NAME SELECT * FROM additional_sectors) a
  USING (light_id)
WHERE s.parent_light_id = 'nga:114-132';

-- Archivos de detalle para el escenario de 5 millas y sus sombras
SELECT c.light_id, f.fid_opt, f.shard || '/views.parquet' AS file, f.geodesic_km2
FROM station_lights c JOIN footprints f USING (light_id)
WHERE c.light_id = 'nga:114-132' AND f.visibility_nm IN (0, 5)
ORDER BY f.fid_opt;

-- Procedencia por evento y primer cambio documentado de óptica
SELECT s.station_id, s.name, s.year_first_lit, s.year_tower_built,
       s.year_fresnel_upgrade, e.review_source, e.treatment_eligible
FROM counted_stations s
LEFT JOIN event_claims e ON s.year_fresnel_upgrade_claim_id = e.event_id
WHERE s.year_fresnel_upgrade IS NOT NULL;

-- Vecinos visuales con su referencia fotográfica y atribución
SELECT a.station_id AS origin, b.station_id AS neighbour, n.rank, n.cosine,
       b.embedding_row, b.title, b.descriptionurl, b.Artist, b.Credit,
       b.Attribution, b.LicenseShortName, b.LicenseUrl, b.UsageTerms
FROM heroes a JOIN neighbors n ON a.qid = n.qid
JOIN heroes b ON n.neighbor = b.qid
WHERE a.embedding_row = 0 ORDER BY n.rank;

-- Muestra de referencias con posible actividad en la fecha de sus listas
SELECT station_id, light_id, status_evidence, optical_status
FROM catalog_light_candidates ORDER BY station_id, light_id LIMIT 25;

-- Cobertura conjunta de la misma estación y la misma luz principal
SELECT count(*) AS positioned,
       count(embedding_row) AS with_photo,
       count(example_light_id) AS three_scenarios_and_program,
       count(example_light_id) FILTER (WHERE embedding_row IS NOT NULL) AS also_photo,
       count(example_light_id) FILTER (WHERE embedding_row IS NOT NULL AND dated_first_light) AS also_dated,
       count(listed_example_light_id) FILTER (WHERE embedding_row IS NOT NULL) AS also_listed_constrained
FROM station_assets WHERE count_default AND has_coordinates;

-- Encendidos con precisión diaria documentados en las listas impresas
SELECT e.station_id, s.name, e.exhibition_date, e.source_url, e.census_id,
       e.evidence_sha256, e.treatment_eligible
FROM event_claims e JOIN counted_stations s USING (station_id)
WHERE e.source IN ('fr_enpc','fr_enpc_optics','fr_imprimerie_1861')
  AND e.event_type='first_lit' AND e.exhibition_date IS NOT NULL
ORDER BY e.exhibition_date, e.station_id;

-- Separar motivos del fuste, convenciones de la lista y exclusiones de paneles
SELECT l.source, d.pattern_rule, d.catalog_pattern, d.display_pattern,
       count(*) AS observations, count(*) FILTER (WHERE d.display_pattern <> s.pattern) AS changes
FROM lights l JOIN structures s USING(record_id) JOIN daymarks d USING(record_id)
GROUP BY ALL ORDER BY 1,2,3,4;

-- Ritmos canadienses con concordancia de identidad, separados de la edición NGA
SELECT p.station_id, r.name, p.source_id, p.nga_light_id, p.signature,
       p.audio, p.optical_comparison, p.audio_comparison, r.url, r.license
FROM canadian_programs p JOIN registers r USING (source, source_id, raw_sha256)
WHERE p.station_id IS NOT NULL AND (p.optical_status='published' OR p.audio_status='published')
ORDER BY p.station_id, p.source_id;
