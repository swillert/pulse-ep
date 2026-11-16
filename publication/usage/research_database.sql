-- Counts reported in the article for the group's research database.
-- Read-only; returns aggregates only.
WITH f AS (
    SELECT m.id, m.study_id, md5(m.vertices::text) AS geometry,
           (m.study_name ILIKE '%synth%' OR m.map_name ILIKE '%synth%') AS synthetic
    FROM epmaps m
), pts AS (
    SELECT map_id, count(*) AS n FROM ep_map_points GROUP BY map_id
)
SELECT f.synthetic,
       count(DISTINCT f.study_id) AS studies,
       count(*)                   AS maps,
       count(DISTINCT f.geometry) AS distinct_geometries,
       coalesce(sum(pts.n), 0)    AS map_points
FROM f LEFT JOIN pts ON pts.map_id = f.id
GROUP BY f.synthetic ORDER BY 1;

SELECT now()::date AS query_date,
       current_setting('server_version') AS server_version,
       (SELECT count(*) FROM users) AS user_accounts,
       pg_database_size(current_database()) AS database_bytes,
       (SELECT sum(pg_total_relation_size(c.oid)) FROM pg_class c
         WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'r') AS relations_bytes;
