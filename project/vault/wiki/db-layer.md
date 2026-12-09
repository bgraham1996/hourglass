---
type: wiki
subtype: design
created: 2026-12-07
tags: [design, architecture, db]
---

# DB layer

*Design for hourglass persistence: SQLite first, with a clean path to Postgres later.*

Status: **cycle 1 complete (SQLite)** — `Database` protocol, `connect(url)`, migration runner, initial schema and `TimerRepository` are built. Postgres backend (cycle 2) remains. Work is tracked as dev items (see
[[#Work items]]).

## Goals

- Persist timers (sessions), their tags, and their timing data.
- Ship on **SQLite** (zero-config, stdlib-only, one local file).
- Keep a **Postgres** backend possible without touching app/TUI code.
- Stay stdlib-only by default; `psycopg2-binary` is already declared under the `db` extra.

## Architecture

Three layers, each depending only on the one to its right:

```
app / TUI ──> TimerRepository ──> Database (Protocol) ──> SQLiteDatabase | PostgresDatabase
             (knows Timer,          (execute / query /      (driver details: connection,
              owns the SQL)          transaction)            placeholders, row shape)
```

```mermaid
flowchart LR
  TUI[app / TUI] --> Repo[TimerRepository]
  Repo --> Proto[[Database Protocol]]
  Proto -.implements.- SQ[SQLiteDatabase]
  Proto -.implements.- PG[PostgresDatabase]
  URL[connect url] --> SQ
  URL --> PG
```

### 1. `libs/db` — driver adapters behind a Protocol

- A `typing.Protocol` with `execute(sql, params)`, `query(sql, params) -> list[dict]`, and a
  `transaction()` context manager.
- `SQLiteDatabase` now (evolved from the seed `sqlite.py`); `PostgresDatabase` later.
- **Paramstyle is the main driver difference:** `sqlite3` uses `?` / `:name`, `psycopg2` uses
  `%s` / `%(name)s`. Decision: write all SQL with **named `:name` params**; the Postgres adapter
  translates.
- Adapters return **plain `dict`s**, never `sqlite3.Row` / driver-specific rows.
- `execute()` returns the affected row count; anything that returns rows (incl. `RETURNING`)
  goes through `query()`.
- `transaction()` **yields the `Database` itself**, not a driver connection, so code inside a
  transaction stays backend-neutral. Nested blocks join the outer transaction.

Implemented (2026-12-08): `src/libs/db/base.py` (Protocol), `sqlite.py` (`SQLiteDatabase`),
`url.py` (`connect`, `sqlite_path`).

### 2. Backend selection by URL

- `connect(url)` factory: `sqlite:///path/to.db` → SQLite, `postgresql://user@host/db` →
  Postgres. SQLite URLs follow the SQLAlchemy convention: `sqlite:///relative.db`,
  `sqlite:////absolute.db`, `~` expanded, `sqlite://` = in-memory. Parent dirs are created.
- URL from env `HOURGLASS_DB_URL`, defaulting to `$XDG_DATA_HOME/hourglass/hourglass.db`
  (i.e. `~/.local/share/hourglass/hourglass.db`). This project-specific bit lives in
  `app/db.py` (`open_database()`), keeping `libs/db` generic.
- Tests use `sqlite:///:memory:`.

### 3. `TimerRepository` — app-level persistence

- Methods along the lines of `save(timer)`, `get(id)`, `list_between(start, end)`, tag helpers.
- Accepts a `Database`; **never imports a driver**. Swapping backends = one new adapter class.
- Implemented (2026-12-08) in `app/repository.py`: `save`, `get`, `delete`, `list_between`
  (half-open `[start, end)`, ordered by first start), `active`, `list_tags`. `save` replaces a
  timer's segments and tag links inside one transaction. Tags are treated as a set (deduped,
  loaded back sorted by name).
- Owns conversion between `Timer` objects and rows (UUID ↔ `TEXT`, `datetime` ↔ ISO-8601).

## Portability rules

Stick to the SQL subset both engines share (`TEXT`, `INTEGER`, `ON CONFLICT … DO UPDATE`,
`RETURNING` — SQLite ≥ 3.35). Known differences and decisions:

| Concern | SQLite | Postgres | Decision |
|---|---|---|---|
| UUID | `TEXT` | `UUID` | `TEXT` in both; convert in repository |
| Timestamps | no native type | `TIMESTAMPTZ` | ISO-8601 **UTC** `TEXT` (or per-dialect schema files) |
| Auto IDs | `AUTOINCREMENT` | `GENERATED … AS IDENTITY` | Avoid — app generates UUIDs |
| Schema version | `PRAGMA user_version` | — | `schema_version` table (works on both) |

## Schema (initial)

Implemented as `app/migrations/001_init.sql` (2026-12-08) — that file is the source of truth; the
sketch below is the original design. Additions in the real file: `CHECK` on `state` and
`planned_seconds >= 0`, `CHECK (ended_at >= started_at)` on segments, `timers.ended_at`, and
indexes on `timer_segments(started_at)` and `timer_tags(tag_id)`.

**Timestamp format:** UTC TEXT, always `isoformat(timespec="microseconds")`
(`YYYY-MM-DDTHH:MM:SS.ffffff+00:00`), so string order = time order.

```sql
CREATE TABLE timers (
  id              TEXT PRIMARY KEY,      -- uuid4
  name            TEXT NOT NULL,
  state           TEXT NOT NULL,         -- new | on | paused | done ...
  planned_seconds INTEGER,
  started_at      TEXT,                  -- ISO-8601 UTC
  ended_at        TEXT
);
CREATE TABLE tags (
  id   TEXT PRIMARY KEY,
  name TEXT NOT NULL UNIQUE
);
CREATE TABLE timer_tags (
  timer_id TEXT REFERENCES timers(id) ON DELETE CASCADE,
  tag_id   TEXT REFERENCES tags(id)   ON DELETE CASCADE,
  PRIMARY KEY (timer_id, tag_id)
);
```

```sql
CREATE TABLE timer_segments (
  timer_id   TEXT NOT NULL REFERENCES timers(id) ON DELETE CASCADE,
  started_at TEXT NOT NULL,              -- ISO-8601 UTC
  ended_at   TEXT,                       -- NULL while the segment is open
  PRIMARY KEY (timer_id, started_at)
);
```

**Decided (2026-12-08) — pause/resume is supported.** The `Timer` model stores running time as
segments, so `timer_segments` is part of the initial schema; elapsed = sum of segments. `timers`
should carry `ended_at` (set on stop) — `started_at` is the first segment's start and can be
derived. States: `new → running ⇄ paused → done`.

Not stored: `seconds` / `minutes` / `hours` (derived from timestamps).

## Migrations

- Numbered files in `app/migrations/`: `001_init.sql`, `002_….sql` (project-specific schema
  lives with the app; the runner is generic in `src/libs/db/migrate.py`).
- Runner: read `schema_version`, apply missing files in order, each inside a transaction
  together with its `schema_version` row; reject duplicate versions and a DB that is ahead of
  the files (older build). Forward-only — no down-migrations. No Alembic.
- Statements are split with `sqlite3.complete_statement` (handles `;` inside strings and
  trigger bodies), because drivers run one statement per call.
- `open_database()` migrates automatically on open.

## Prerequisites found in the code (2026-12-07) — all resolved 2026-12-08

- ✅ **Import path:** `libs/` was moved to `src/libs/` (uncommitted) but `pyproject.toml` still has
  `pythonpath = ["."]` → imports would be `src.libs.db`. Settle the location first.
- ✅ **Transaction bug:** seed `SQLite.execute()` commits after every statement, so calling it inside
  `with db.transaction():` commits mid-transaction and the rollback is ineffective. Fixed by opening
  connections with `autocommit=True` and issuing explicit `BEGIN`/`COMMIT`/`ROLLBACK` in
  `transaction()`; `execute()` never commits itself.
- ✅ **`Timer` model** (`src/timer.py`): uses naive `datetime.now()` — switch to
  `datetime.now(dt.UTC)` before anything is persisted; drop derived `seconds/minutes/hours`;
  `timer_name` duplicates `name`.

## Testing

- Repository tests run against `:memory:` SQLite.
- Write them as **contract tests parametrised over backends**; Postgres runs only when a
  Postgres URL env var is set (the LAN Postgres box is a ready target), otherwise skipped.

## Alternatives considered

- **SQLAlchemy Core** — solves paramstyle/type portability for free, but adds a dependency and
  breaks the stdlib-only default. Kept as the escape hatch if hand-rolled portability becomes a
  burden. Hand-rolled chosen for now (simpler, and it's a learning project).

## Work items

Build order:

1. ✅ [[Settle libs location and import path]]
2. ✅ [[Fix auto-commit in SQLite execute]]
3. ✅ [[Timer model - UTC timestamps and derived fields]]
4. ✅ [[DB protocol and connect-by-URL]]
5. ✅ [[Schema and migration runner]]
6. ✅ [[TimerRepository]]
7. [[Postgres backend]] (cycle 2)
8. [[Postgres - config and existing databases]] (cycle 2): `[database]` config, a dedicated Postgres schema for existing databases, `hourglass db init`. See [[cycle-2-plan]].
