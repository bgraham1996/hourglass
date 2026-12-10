-- 006_timer_log — a read-only view for other tools: one row per timer.
--
-- The stable shape to build on, rather than the internal tables, e.g.
--   SELECT project_code, sum(running_seconds) FROM hourglass.timer_log GROUP BY 1;
-- running_seconds is the timer's own running time (paused time excluded, a running
-- segment counted up to now); it does not apply hourglass's "tracked time" rule
-- (children inside a master, overlaps once).

CREATE VIEW timer_log AS
SELECT
  t.id,
  t.name,
  t.kind,
  t.state,
  t.project_code,
  t.parent_id,
  (SELECT MIN(s.started_at) FROM timer_segments s WHERE s.timer_id = t.id) AS started_at,
  t.ended_at,
  t.planned_seconds,
  (SELECT COALESCE(SUM(EXTRACT(EPOCH FROM COALESCE(s.ended_at, now()) - s.started_at)), 0)::bigint
   FROM timer_segments s WHERE s.timer_id = t.id) AS running_seconds,
  COALESCE((SELECT array_agg(g.name ORDER BY g.name)
            FROM timer_tags tt JOIN tags g ON g.id = tt.tag_id
            WHERE tt.timer_id = t.id), '{}') AS tags
FROM timers t;
