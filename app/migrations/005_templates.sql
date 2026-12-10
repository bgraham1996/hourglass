-- 005_templates — timer templates created from hourglass.
--
-- Defaults can also come from [templates.<key>] in the config file; those are
-- never stored here. When a key is in both, this table wins (see app/templates.py).
-- planned_seconds: NULL = open-ended. tags: a JSON list of strings (templates are
-- never queried by tag). kind: 'focus' or 'break'. child: 1 = start inside the
-- running master. quick_key: one character that starts it in the TUI.

CREATE TABLE templates (
  key             TEXT PRIMARY KEY,
  name            TEXT NOT NULL,
  planned_seconds INTEGER CHECK (planned_seconds IS NULL OR planned_seconds > 0),
  tags            TEXT NOT NULL DEFAULT '[]',
  project_code    TEXT REFERENCES projects(code),
  kind            TEXT NOT NULL DEFAULT 'focus' CHECK (kind IN ('focus', 'break')),
  child           INTEGER NOT NULL DEFAULT 0 CHECK (child IN (0, 1)),
  quick_key       TEXT UNIQUE
);
