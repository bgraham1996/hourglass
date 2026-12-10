-- 005_baseline — hourglass's whole schema for Postgres, matching SQLite's 001–005.
--
-- Postgres starts at version 5 with this one file, because no Postgres data existed
-- before it. From 006 on, each migration has a file in both directories with the
-- same number: app/migrations/ (SQLite) and app/migrations/postgres/.
--
-- Native types, so other systems can query the data directly: UUID ids, TIMESTAMPTZ
-- times, BOOLEAN flags, JSONB tags. The app sends ISO-8601 strings and UUID text,
-- which Postgres casts on the way in. Everything is created unqualified, i.e. in
-- the connection's search_path (hourglass sets it to its own schema).

CREATE TABLE projects (
  code     TEXT PRIMARY KEY,
  name     TEXT,
  archived BOOLEAN NOT NULL DEFAULT false
);

CREATE TABLE timers (
  id              UUID PRIMARY KEY,
  name            TEXT NOT NULL,
  state           TEXT NOT NULL DEFAULT 'new'
                  CHECK (state IN ('new', 'running', 'paused', 'done')),
  planned_seconds INTEGER CHECK (planned_seconds IS NULL OR planned_seconds >= 0),
  ended_at        TIMESTAMPTZ,
  kind            TEXT NOT NULL DEFAULT 'focus'
                  CHECK (kind IN ('focus', 'short_break', 'long_break')),
  project_code    TEXT REFERENCES projects(code),
  parent_id       UUID REFERENCES timers(id) ON DELETE CASCADE,
  paused_by       UUID REFERENCES timers(id) ON DELETE SET NULL
);

CREATE INDEX timers_project_code ON timers (project_code);
CREATE INDEX timers_parent_id ON timers (parent_id);

CREATE TABLE timer_segments (
  timer_id   UUID NOT NULL REFERENCES timers(id) ON DELETE CASCADE,
  started_at TIMESTAMPTZ NOT NULL,
  ended_at   TIMESTAMPTZ,
  PRIMARY KEY (timer_id, started_at),
  CHECK (ended_at IS NULL OR ended_at >= started_at)
);

CREATE INDEX timer_segments_started_at ON timer_segments (started_at);

CREATE TABLE tags (
  id   UUID PRIMARY KEY,
  name TEXT NOT NULL UNIQUE
);

CREATE TABLE timer_tags (
  timer_id UUID NOT NULL REFERENCES timers(id) ON DELETE CASCADE,
  tag_id   UUID NOT NULL REFERENCES tags(id)   ON DELETE CASCADE,
  PRIMARY KEY (timer_id, tag_id)
);

CREATE INDEX timer_tags_tag_id ON timer_tags (tag_id);

CREATE TABLE templates (
  key             TEXT PRIMARY KEY,
  name            TEXT NOT NULL,
  planned_seconds INTEGER CHECK (planned_seconds IS NULL OR planned_seconds > 0),
  tags            JSONB NOT NULL DEFAULT '[]',
  project_code    TEXT REFERENCES projects(code),
  kind            TEXT NOT NULL DEFAULT 'focus' CHECK (kind IN ('focus', 'break')),
  child           BOOLEAN NOT NULL DEFAULT false,
  quick_key       TEXT UNIQUE
);
