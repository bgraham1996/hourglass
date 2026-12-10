---
type: wiki
subtype: architecture
created: 2026-12-08
updated: 2026-12-10
tags: [architecture, diagrams]
---

# Architecture

*How hourglass works under the hood, as built (2026-12-10, end of cycle 2): the layers, the
runtime path of one command, the data model, and how everything is persisted in SQLite or
Postgres.*

How this differs from its neighbours:
- `README.md` covers installing and running hourglass.
- `CLAUDE.md` is the quick reference for Claude Code.
- [[design]], [[db-layer]] and [[cycle-2-plan]] record the decisions and plans.
- [[docs/cli|CLI]] and [[docs/tui|TUI]] are the user guides.

This page describes the code that exists now.

## What it is, in one paragraph

hourglass is a terminal time tracker with two front-ends over one database: a one-shot **CLI**
(`hourglass start|pause|…`) and a live **Textual TUI** (bare `hourglass`). It can run several
timers at once, nest child timers in a master, apply presets (templates), tag time with projects
and draw an activity heatmap. A pomodoro mode is optional.

The central design decision is that **the database is the only state**:
- No process holds a timer between commands.
- Every action loads the timers it needs, applies `Timer` transitions to plain objects, and saves
  them back inside one transaction.
- So a timer started in one shell can be paused from another, the TUI can be quit and reopened
  without losing anything, and the CLI and TUI never disagree for long (the TUI re-reads every
  2 s).

The second decision is that **time is stored as segments, never as totals**. Every number shown
(elapsed, remaining, tracked, the heatmap) is derived from `timer_segments`.

## Layered architecture

```mermaid
flowchart TD
  subgraph front["front-ends"]
    CLI["app/cli.py<br/>argparse commands"]
    TUI["app/tui.py<br/>HourglassApp + screens"]
  end
  subgraph core["rules"]
    SVC["app/service.py<br/>TimerService, tracked_time"]
    ACT["app/activity.py<br/>heatmap (pure)"]
    TPL["app/templates.py<br/>Template (pure)"]
    CFG["app/config.py<br/>Settings from TOML"]
  end
  subgraph data["persistence"]
    REPO["app/repository.py<br/>Timer/TemplateRepository"]
    APPDB["app/db.py<br/>which DB, setup safety, copy"]
    LIBDB["libs/db<br/>Database protocol, sqlite, postgres, migrate"]
  end
  MODEL["src/timer.py<br/>Timer, Segment"]
  SQLITE[("SQLite file")]:::ext
  PG[("Postgres<br/>own schema")]:::ext
  UX["libs/ux<br/>desktop_notify"]

  CLI --> SVC & CFG & APPDB
  TUI --> SVC & ACT & UX
  TUI -.formatting.-> CLI
  SVC --> REPO & CFG & TPL & ACT
  ACT --> REPO
  CFG --> TPL
  REPO --> LIBDB & MODEL & TPL
  APPDB --> LIBDB
  LIBDB --> SQLITE & PG
  classDef ext fill:#eee,stroke:#999,stroke-dasharray:4 3;
```

Dependencies point inward: front-ends → rules → persistence → model. What each module is for:
- **`app/cli.py`**: parses arguments, loads `Settings`, opens the database and calls one
  `TimerService` method per command. It prints results, including what a command did to *other*
  timers (`paused   review`), by diffing the active timers' states before and after.
  - Heavy imports are lazy: Textual (`tui`), Rich and the heatmap (`activity`), and psycopg (through
    `libs.db.url`).
  - `fmt_duration` and `log_line` also serve the TUI.
- **`app/tui.py`**: `HourglassApp` plus modal screens: `NewTimerScreen`, `TemplatePicker` and
  `TemplateDialog`. It holds a *selection* (a timer id) that survives re-reads, and the keys act on
  that timer.
  - Pure helpers render its panels: `timer_row`/`timers_text`, `today_text`, `cycle_text`,
    `status_text`, and `activity_text` for the heatmap panel (refreshed on each sync).
  - All screens are modal on purpose. A modal screen cuts the app's bindings out of the key
    chain, so `s` can't stop a timer you can't see.
- **`app/service.py`**: every rule.
  - Starting, stopping, pausing and resuming.
  - Parallel timers and their cascades, using `parent_id` and `paused_by`.
  - Breaks in free mode and in pomodoro mode.
  - Picking a target (`find`: id prefix, then name, then the newest timer the action applies to).
  - Templates (merged from the database and config), projects, and `activity()`.
  - Pure helpers: `tracked_time`, `tree_order` and `pomodoros_since_long_break`.
- **`app/activity.py`** and **`app/templates.py`**: pure logic with no I/O, so they're easy to
  test.
  - `activity.py` has `daily_totals` (DST-aware midnight splits), levels, calendar layout,
    palettes and streaks.
  - `templates.py` has `make_template` (the one validation path), `merge` (database wins) and the
    TOML round trip.
- **`app/config.py`**: reads `~/.config/hourglass/config.toml` (or `HOURGLASS_CONFIG`) strictly
  into a frozen `Settings`: `[mode]`, `[timers]`, `[ui]`, `[activity]`, `[database]` and
  `[templates.<key>]`. Unknown keys are errors. `to_toml()` prints a valid config file, with unset
  values commented out.
- **`app/repository.py`**: all of the app's SQL, and every Timer/Template ↔ row conversion.
  - Its readers accept both SQLite's TEXT and Postgres's native values (`datetime`, `UUID`, JSONB
    lists).
  - `segments_between()` is the single query behind the heatmap.
- **`app/db.py`**: which database to use and how to open it safely.
  - URL precedence is `--db` > `HOURGLASS_DB_URL` > `[database] url` > the SQLite file. Postgres
    always goes in its own schema.
  - It holds the setup rules (`init_database`, `DatabaseSetupError`), `pending_migrations`,
    `database_info` and `copy_database`.
- **`libs/db`**: generic and knows nothing about timers.
  - `Database` protocol: `execute`, `query`, `transaction`, `close`.
  - `SQLiteDatabase` (stdlib) and `PostgresDatabase` (psycopg 3, optional `db` extra), behind
    `connect(url, schema=)`.
  - The `migrate` runner.
- **`src/timer.py`**: the domain model, with no storage or UI. Time comes from an injectable
  `clock`.

Empty seams: `src/libs/tests/` and `src/libs/utils/` hold only READMEs.

## Runtime flow — `hourglass pause --name session`

Pausing a master that has a running child shows the shape every command shares: settings, open
(and migrate), pick a target, apply transitions, save in one transaction, report.

```mermaid
sequenceDiagram
    autonumber
    actor U as user
    participant C as cli.main
    participant D as app.db
    participant S as TimerService
    participant R as TimerRepository
    participant T as Timer
    participant DB as Database

    U->>C: hourglass pause --name session
    C->>C: load_settings() → Settings
    C->>D: open_database(None, settings)
    D->>DB: connect(url, schema) — --db > env > [database] url > SQLite
    Note over D,DB: Postgres: refuse if not `db init`-ed<br/>then migrate(app/migrations[/postgres])
    C->>S: active() — snapshot states, to report side effects later
    C->>S: pause(id_prefix=None, name="session")
    S->>DB: BEGIN (transaction; nested saves join it)
    S->>R: active() → find(): match by name
    R->>DB: SELECT timers … ORDER BY first start (+ segments, tags)
    S->>T: master.pause(); paused_by = None (a manual pause)
    S->>R: save(master)
    S->>R: children(master.id) — the running ones
    S->>T: child.pause(); child.paused_by = master.id
    S->>R: save(child)
    S->>DB: COMMIT
    S-->>C: master
    C->>R: get() each previously active timer → state changed?
    C-->>U: paused   session … / paused   review …
```

The key steps are **7 to 15, all in one transaction**:
- `save()` upserts the `timers` row, then deletes and re-inserts that timer's segments and tag
  links.
- The child's `paused_by = master.id` is what lets `resume` later wake exactly the timers the
  master paused. A child you paused yourself has `paused_by = NULL` and stays paused.
- If anything fails, such as a CHECK constraint or a foreign key, the whole cascade rolls back, so
  the database never holds a half-paused session.

Breaks work the same way: a break pauses every running timer with `paused_by = <break id>`, and
ending the break releases them. In pomodoro mode, `start_break` first stops the current pomodoro,
which is the newest focus timer that isn't a master.

### The TUI loop

```mermaid
sequenceDiagram
    autonumber
    participant K as keys
    participant A as HourglassApp
    participant S as TimerService
    loop every 0.25 s (TICK_SECONDS)
        A->>A: refresh_view(): big countdown for the selected timer,<br/>timers panel, cycle, today (elapsed from the clock, no DB)
        A->>A: _maybe_alert(t) for every active timer — once per timer
    end
    loop every 2 s (SYNC_SECONDS)
        A->>S: active(), current(), today(), templates(), activity(weeks)
        Note over A,S: picks up CLI changes; keeps the selection<br/>unless that timer is gone
    end
    K->>A: j/k move · space/s act on the selection · c child · t picker · a/l toggle panels
    A->>S: pause/resume/stop(id) · start(parent=…) · start_template(key)
    A->>A: _after_action(timer): select it, then sync()
```

Two details from building it:
- Widget references are taken once in `on_mount`. `query_one` searches the active screen, so
  querying from the tick while a dialog was open raised `NoMatches`.
- Don't name an attribute `_timers` on a Textual `App`: Textual uses that name internally for its
  interval timers.

## Data model

```mermaid
classDiagram
    class Timer {
        +str name
        +list~str~ tags
        +Optional~timedelta~ planned_duration
        +UUID id
        +TimerState state
        +list~Segment~ segments
        +Optional~datetime~ ended_at
        +TimerKind kind
        +Optional~str~ project
        +Optional~UUID~ parent_id
        +Optional~UUID~ paused_by
        +Callable clock
        +start() pause() resume() stop()
        +started_at() elapsed() remaining() overrun()
    }
    class Segment {
        +datetime started_at
        +Optional~datetime~ ended_at
        +duration(now) timedelta
    }
    class TimerState {
        <<enumeration>>
        NEW
        RUNNING
        PAUSED
        DONE
    }
    class TimerKind {
        <<enumeration>>
        FOCUS
        SHORT_BREAK
        LONG_BREAK
    }
    class Template {
        +str key
        +str name
        +Optional~float~ minutes
        +tuple~str~ tags
        +Optional~str~ project
        +str kind
        +bool child
        +Optional~str~ quick_key
        +str source
    }
    class Settings {
        +Optional~float~ focus_minutes
        +bool pomodoro
        +str theme
        +tuple thresholds
        +Optional~str~ url
        +str schema
        +tuple~Template~ templates
    }
    Timer "1" *-- "0..*" Segment : segments
    Timer --> TimerState
    Timer --> TimerKind
    Timer "0..1" o-- "0..*" Timer : parent_id (one level)
    Settings "1" o-- "0..*" Template : config defaults
```

`Settings` also has `short_break_minutes`, `long_break_minutes` and `long_break_every`; the
diagram leaves them out.

**Why segments:** running time is a list of continuous stretches, and `elapsed` is always their
sum. An open segment counts up to `clock()`.
- Pausing closes the current segment; resuming opens a new one. If you resume at the same instant
  you paused, as a cascade can, the zero-length segment is reopened instead, so no two segments
  share a start.
- The injectable `clock` lets tests advance time explicitly.

**Two kinds of total.**
- `Timer.elapsed` is one timer's own running time.
- **Tracked time** (`tracked_time()` in the service, and the same rule in
  `activity.daily_totals()` and `repository.list_projects()`) counts only top-level timers. A
  child whose master is in the same set is skipped, and overlapping intervals are merged. Without
  this, a 2-hour session with three 20-minute children would add up to 3 hours.

**States:** `NEW →start→ RUNNING ⇄ PAUSED → stop → DONE`. DONE is final, and any other
transition raises `ValueError`, which the service turns into a `TimerError`. Breaks are ordinary
timers with a break `kind`. Free mode uses `SHORT_BREAK` for its single kind of break.

## Persistence

```mermaid
erDiagram
    projects ||--o{ timers : "project_code"
    projects ||--o{ templates : "project_code"
    timers ||--o{ timer_segments : "ON DELETE CASCADE"
    timers ||--o{ timer_tags : "ON DELETE CASCADE"
    tags ||--o{ timer_tags : "ON DELETE CASCADE"
    timers |o--o{ timers : "parent_id CASCADE / paused_by SET NULL"
    projects {
        TEXT code PK "free text, trimmed"
        TEXT name "nullable"
        BOOL archived "0/1 in SQLite"
    }
    timers {
        UUID id PK "TEXT in SQLite"
        TEXT name
        TEXT state "new|running|paused|done"
        INTEGER planned_seconds "NULL = open-ended"
        TSTZ ended_at "TEXT UTC in SQLite"
        TEXT kind "focus|short_break|long_break"
        TEXT project_code FK "nullable"
        UUID parent_id FK "nullable, one level"
        UUID paused_by FK "nullable"
    }
    timer_segments {
        UUID timer_id PK,FK
        TSTZ started_at PK "indexed"
        TSTZ ended_at "NULL while running"
    }
    tags {
        UUID id PK
        TEXT name "UNIQUE"
    }
    timer_tags {
        UUID timer_id PK,FK
        UUID tag_id PK,FK
    }
    templates {
        TEXT key PK
        TEXT name
        INTEGER planned_seconds "NULL = open-ended"
        JSON tags "TEXT in SQLite, JSONB in Postgres"
        TEXT project_code FK
        TEXT kind "focus|break"
        BOOL child
        TEXT quick_key "UNIQUE"
    }
```

Two more objects sit beside these:
- `schema_version`, kept by the migration runner.
- The read-only **`timer_log` view** (migration 006): one row per timer with `started_at`,
  `running_seconds` and the tags. Other systems are meant to build on this view, not on the
  internal tables.

**Round trip:** `save()` writes UUIDs as text and timestamps as one fixed-width ISO-8601 UTC
string. SQLite stores them as TEXT; Postgres casts them on the way in. `_hydrate()` rebuilds the
`Timer` from the row, its segments (ordered by start) and its tag names (sorted).

**Rules that matter:**
- **One timestamp format:** `isoformat(timespec="microseconds")`, always UTC. In SQLite, string
  order is then time order, which `list_between` and `segments_between` depend on. `to_db_ts`
  refuses naive datetimes.
- **Two dialects, one version line:**
  - SQLite runs `app/migrations/001…006`.
  - Postgres starts from `app/migrations/postgres/005_baseline.sql`, which holds the whole schema
    with native `UUID`/`TIMESTAMPTZ`/`BOOLEAN`/`JSONB` types, then runs `006`.
  - From 006 on, every migration has a file in both folders with the same number.
  - Migrations only move forward, and each runs in its own transaction together with its
    `schema_version` row.
- **Postgres is never assumed to be yours:**
  - Opening it doesn't create anything.
  - `db init` creates the `[database] schema` (default `hourglass`), and refuses a schema that
    holds tables but no `schema_version`.
  - The adapter pins `search_path` to that schema, so `public` is never touched.
- **Transactions:** both adapters run in autocommit and issue explicit `BEGIN`/`COMMIT`/
  `ROLLBACK`. Nested blocks join the outer one, which is how a service cascade and its repository
  saves become one unit.

## Entry surface

| Command | Notes |
|---|---|
| `start [NAME] [-T KEY] [-m MIN] [-t TAG]… [-P CODE] [--sub \| --in REF]` | open-ended by default (25 min in pomodoro mode); `-T` uses a template; `--sub`/`--in` start a child |
| `break [--short \| --long] [-m MIN]` | pauses what's running until the break ends; in pomodoro mode it also stops the current pomodoro |
| `pause` / `resume` / `stop` `[--id \| --name]`, `stop --all` | default target: the newest timer the action applies to |
| `status [--id \| --name]` | every active timer as a tree, or one |
| `log [--date \| --days] [-P CODE]` | local-day windows; tracked totals, plus a by-project line |
| `tags`, `projects` | lists; projects show tracked time |
| `templates [list\|add\|edit\|save\|rm\|export]` | database templates over the config defaults |
| `activity [--weeks] [-P] [-t]` | the heatmap |
| `config` | the settings in effect, as TOML (passwords masked) |
| `db info\|init\|migrate [--dry-run]\|copy --to URL` | database status, Postgres setup, moving a history |
| `tui` (or no command on a terminal) | the live view |

`cli.main(argv, clock=, out=, err=)` takes its clock and output streams as parameters, which is
how the tests drive whole commands. Errors are printed as `hourglass: …` with exit code 1, and a
database URL always has its password masked.

## Easily confused

| | CLI | TUI |
|---|---|---|
| Lifetime | one command, then exits | runs until `q` |
| Reads the DB | once per command | every 2 s, plus after each action |
| Which timer | `--id`/`--name`, or the newest the action applies to | the selected one (`j`/`k`) |
| Time-up alert | none (`OVER by …` in `status`) | bell, toast, desktop notification, once per timer |

| | `Timer.elapsed` | tracked time |
|---|---|---|
| Counts | one timer's own segments | top-level timers only, overlaps merged |
| Used by | countdowns, `running_seconds` in `timer_log` | `log`/today totals, `projects`, the heatmap |

| | `libs/db` | `app/db.py` + `app/repository.py` |
|---|---|---|
| Knows about timers? | no | yes |
| Contents | protocol, SQLite + Postgres adapters, URLs, migration runner | URL/schema choice, setup safety, copy, all timer SQL |

## Tests

`uv run pytest` runs `ops/tests/`, 22 files and about 400 tests:
- **Unit tests per layer:** model, adapters, URL parsing, migrations, schema, repository,
  service, config, templates, activity and notifier.
- **CLI tests:** whole commands against a temporary database file.
- **TUI tests:** headless, with Textual's `run_test` pilot and a fake clock.
- **Postgres tests:** they run only with `HOURGLASS_TEST_PG_URL` (`uv run --extra db pytest`).
  - The repository contract tests are parametrised over both backends.
  - Each Postgres test gets its own throwaway schema (`conftest.py`), dropped afterwards.

Tests never read the real config or data folder (`conftest.py` points `HOURGLASS_CONFIG` at a
missing file), and they never post real notifications.

`uv run ruff check` lints the code; the rules are in `pyproject.toml`.

*Drift warning: these diagrams describe the code as of 2026-12-10, the end of cycle 2. Update
them when a layer, the schema or the main command path changes.*
