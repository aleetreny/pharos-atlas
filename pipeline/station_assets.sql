-- Keep the light-level intersection inside the group. Multiple signals cannot
-- supply different pieces of a purportedly reproducible single signal.
WITH visible AS (
    SELECT light_id, count(DISTINCT visibility_nm) = 3 AS all_scenarios
    FROM footprints
    WHERE kind = 'visible' AND visibility_nm IN (1,5,20)
    GROUP BY light_id
), light AS (
    SELECT l.station_id, l.light_id,
        l.timing IN ('published','published_repeated','constant','equal_halves',
                     'assumed_widths','assumed_period') AS playable,
        l.timing IN ('published','published_repeated','constant','equal_halves') AS constrained,
        v.light_id IS NOT NULL AS has_area,
        coalesce(v.all_scenarios,false) AS all_scenarios,
        a.light_id IS NOT NULL AS listed
    FROM station_lights l LEFT JOIN visible v USING (light_id)
    LEFT JOIN catalog_light_candidates a USING (light_id)
), by_station AS (
    SELECT station_id, count(*) AS main_lights,
        countif(playable)::BIGINT AS playable_lights,
        countif(has_area)::BIGINT AS mapped_lights,
        min(light_id) FILTER (WHERE all_scenarios AND playable) AS example_light_id,
        min(light_id) FILTER (WHERE all_scenarios AND constrained AND listed) AS listed_example_light_id
    FROM light GROUP BY station_id
)
SELECT s.station_id, s.count_default, s.has_coordinates,
       s.year_first_lit IS NOT NULL AS dated_first_light,
       s.year_tower_built IS NOT NULL AS dated_tower,
       s.year_fresnel_upgrade IS NOT NULL AS dated_fresnel,
       coalesce(b.main_lights,0) AS main_lights,
       coalesce(b.playable_lights,0) AS playable_lights,
       coalesce(b.mapped_lights,0) AS mapped_lights,
       b.example_light_id,b.listed_example_light_id,h.embedding_row,
       h.category_only,coalesce(d.has_adjudication,false) AS has_visual_agreement
FROM stations s LEFT JOIN by_station b USING (station_id)
LEFT JOIN heroes h USING (station_id)
LEFT JOIN details d ON h.qid=d.qid AND h.sha1=d.sha1
ORDER BY s.station_id
