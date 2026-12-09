-- 003_projects — a project code per timer, alongside tags.
--
-- Codes are free text (trimmed by the app) and are the key itself, so they read
-- naturally in SQL and in other systems that join on them. A code is created the
-- first time a timer uses it. `name` is an optional display name; `archived`
-- (0/1) hides a project from listings later without touching its timers.
-- Existing timers get no project (NULL).

CREATE TABLE projects (
  code     TEXT PRIMARY KEY,
  name     TEXT,
  archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1))
);

ALTER TABLE timers ADD COLUMN project_code TEXT REFERENCES projects(code);

CREATE INDEX timers_project_code ON timers (project_code);
