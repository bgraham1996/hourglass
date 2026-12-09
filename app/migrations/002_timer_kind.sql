-- 002_timer_kind — what a timer is for: a focus session or a break.
--
-- Existing rows are all focus sessions. Short vs long is stored (not inferred
-- from the planned length) so "pomodoros since the last long break" is a query.

ALTER TABLE timers ADD COLUMN kind TEXT NOT NULL DEFAULT 'focus'
  CHECK (kind IN ('focus', 'short_break', 'long_break'));
