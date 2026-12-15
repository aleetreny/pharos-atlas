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
WHERE l.distance_m <= 15 * 1852 AND r.loss_year BETWEEN 1800 AND 1913
GROUP BY l.station_id ORDER BY losses DESC, l.station_id;

-- Perfiles autorizados por el filtro visual, con la licencia de la imagen original
SELECT station_id, anchor_basis, height_anchor_mm, xy_height_units,
       Artist, Credit, Attribution, descriptionurl, LicenseShortName, LicenseUrl, changes
FROM read_parquet('separate/profiles/outlines.parquet')
WHERE review = 'complete' AND status = 'screened' ORDER BY station_id LIMIT 10;
