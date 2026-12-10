---
type: wiki
subtype: design
created: 2026-12-07
tags: [design, architecture, db]
---

# DB layer

*Design for hourglass persistence: SQLite first, with a clean path to Postgres later.*

Status: **SQLite and Postgres both built.** Cycle 1: `Database` protocol, `connect(url)`, migration runner, schema and `TimerRepository`. Cycle 2 (2026-12-10): `PostgresDatabase` (psycopg 3), per-dialect migrations, `hourglass db init`. Then [[Postgres - config and existing databases]]: `[database] url/schema`, schema creation, `db migrate`, `db copy` and the `timer_log` view. Work is tracked as dev items (see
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
7. ✅ [[Postgres backend]] (cycle 2)
8. ✅ [[Postgres - config and existing databases]] (cycle 2): `[database]` config, a dedicated Postgres schema for existing databases, `hourglass db init`. See [[cycle-2-plan]].

## Postgres (built 2026-12-10)

- **Adapter:** `src/libs/db/postgres.py`, `PostgresDatabase(url, schema=None)` on psycopg 3 with
  `autocommit=True` and `dict_row`. `translate()` turns `:name` into `%(name)s` (and `?` into `%s`),
  skipping string literals, quoted identifiers, comments and `::casts`, and doubles literal `%`.
  `transaction()` matches SQLite's: explicit `BEGIN`/`COMMIT`/`ROLLBACK`, and nested blocks join the
  outer one. `schema=` runs `SET search_path TO "<schema>"` (the name is validated, then quoted).
  `connect(url, schema=)` imports it lazily, so psycopg stays an optional extra (`db`).
- **Types:** Postgres uses native `UUID`, `TIMESTAMPTZ`, `BOOLEAN` and `JSONB`. The repository
  still sends ISO strings and UUID text (Postgres casts them on the way in), and its readers
  (`from_db_ts`, `_uuid`, the tags decoding) accept both SQLite's TEXT and the driver's
  `datetime`/`UUID`/list. Flags are written as Python bools (1/0 in SQLite).
- **Migrations per dialect:** SQLite keeps `app/migrations/00N_*.sql`. Postgres starts at
  `app/migrations/postgres/005_baseline.sql`, the whole schema in one file, numbered so versions
  line up. From 006 on, every migration needs a file in both folders. `app/db.py`
  `migrations_dir(db)` picks the folder by `db.dialect`.
- **Setup safety (`app/db.py`):** `open_database()` never creates anything in Postgres. If
  `schema_version` is missing (`to_regclass`), it raises `DatabaseSetupError` pointing at `db init`.
  `init_database()` refuses a schema that already has tables but no `schema_version`. Migrations
  only add things.
- **Tests:** the repository contract tests are parametrised over `sqlite` and `postgres`.
  `ops/tests/test_postgres.py` covers translation, the adapter, setup safety, native types, the CLI
  and the app's features end to end. Postgres runs only with `HOURGLASS_TEST_PG_URL` (`uv run
  --extra db pytest`). Each test gets its own uniquely named schema (`conftest.py` `pg_schema`),
  dropped afterwards, so only that schema is ever touched.

## Config and existing databases (built 2026-12-10)

- **Choosing:** `--db` > `HOURGLASS_DB_URL` > `[database] url` > the SQLite default
  (`database_url(env, settings)`). Postgres is always opened in `[database] schema` (default
  `hourglass`, a plain identifier); `open_database(url, settings=, schema=)`.
- **`init_database()`** creates the configured schema (`CREATE SCHEMA IF NOT EXISTS`, which needs
  CREATE on the database) and still refuses a schema with foreign tables.
- **`pending_migrations()`** backs `db migrate --dry-run`. **`copy_database(source, target)`**
  copies in dependency order through plain SQL (projects, tags, timers parents-first, segments, tag
  links, templates, then `paused_by`), converting TEXT ↔ native types, in one target transaction;
  the target is initialised first and must be empty.
- **Migration 006** adds a `timer_log` view in both dialects (Postgres `text[]` tags; SQLite a
  JSON list, `julianday` maths rounded to whole seconds).
- **Secrets:** a password in `[database] url` is masked (and warned about) in `hourglass config`,
  as in every error and in `db info`.

