-- 004_timer_parent — parallel timers: a master timer with child timers inside it.
--
-- parent_id: the master this timer runs inside (one level only; the app enforces
--   that a parent is itself top-level). Deleting a master deletes its children.
-- paused_by: which timer paused this one automatically: a master that was paused
--   (its children pause with it) or a break (everything running pauses for it).
--   Resuming that master, or ending that break, resumes exactly these timers.
--   NULL when paused by hand, so a manual pause is never undone automatically.
-- Existing timers are top-level with nothing pausing them (both NULL).

ALTER TABLE timers ADD COLUMN parent_id TEXT REFERENCES timers(id) ON DELETE CASCADE;
ALTER TABLE timers ADD COLUMN paused_by TEXT REFERENCES timers(id) ON DELETE SET NULL;

CREATE INDEX timers_parent_id ON timers (parent_id);
