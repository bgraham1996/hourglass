-- 006_timer_log — a read-only view for other tools: one row per timer.
--
-- The stable shape to build on, rather than the internal tables. running_seconds
-- is the timer's own running time (paused time excluded, a running segment counted
-- up to now); it does not apply hourglass's "tracked time" rule (children inside a
-- master, overlaps once). tags is a JSON list here (a text[] in Postgres).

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
  (SELECT CAST(ROUND(COALESCE(SUM(
     (julianday(COALESCE(s.ended_at, strftime('%Y-%m-%dT%H:%M:%f+00:00', 'now')))
      - julianday(s.started_at)) * 86400), 0)) AS INTEGER)  -- ROUND: julianday is a float
   FROM timer_segments s WHERE s.timer_id = t.id) AS running_seconds,
  (SELECT json_group_array(name) FROM
     (SELECT g.name FROM timer_tags tt JOIN tags g ON g.id = tt.tag_id
      WHERE tt.timer_id = t.id ORDER BY g.name)) AS tags
FROM timers t;
