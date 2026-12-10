---
type: wiki
subtype: architecture
created: 2026-12-08
tags: [architecture, diagrams]
---

# Architecture

*How hourglass works under the hood, as built (2026-12-08): layers, the runtime path of a
command, the data model, and how timers are persisted.*

How this differs from its neighbours: `README.md` is how to install and run it, `CLAUDE.md` is
the quick reference for Claude Code, [[design]] and [[db-layer]] record the design decisions
and plans, and [[docs/cli|CLI]] / [[docs/tui|TUI]] are user guides. This page describes the
code that exists now.

## What it is, in one paragraph

hourglass is a terminal time tracker (with an optional pomodoro mode) with two front-ends, a one-shot **CLI**
(`hourglass start|pause|…`) and a live **Textual TUI** (`hourglass tui`), over a
shared SQLite database. The central design decision is that **the database is the only state**.
No process holds a timer in memory between commands. Every action loads the active timer, applies
one state transition to a plain `Timer` object, and saves it back in a single transaction. That
is why a timer started in one shell can be paused from another, and why the TUI can be quit and
reopened without losing a running timer.

## Layered architecture

```mermaid
flowchart TD
    subgraph FE["front-ends (app/)"]
        MAIN["hourglass script / __main__.py<br/>→ cli.main()"]
        CLI["cli.py<br/>argparse commands"]
        TUI["tui.py<br/>HourglassApp (Textual)"]
    end
    SVC["service.py<br/>TimerService"]
    REPO["repository.py<br/>TimerRepository"]
    CFG["db.py<br/>open_database()"]
    MODEL["src/timer.py<br/>Timer · Segment · TimerState · TimerKind"]
    subgraph LIBS["src/libs (reusable)"]
        DB["libs.db<br/>Database · SQLiteDatabase<br/>connect · migrate"]
        UX["libs.ux<br/>desktop_notify"]
    end
    SQLITE[("SQLite file")]:::ext
    OS["osascript / notify-send"]:::ext

    MAIN --> CLI
    CLI -. "lazy import (tui cmd)" .-> TUI
    TUI -- "fmt_duration, log_line" --> CLI
    CLI --> CFG
    CLI --> SVC
    TUI --> SVC
    TUI --> UX
    SVC --> REPO
    REPO --> DB
    REPO --> MODEL
    SVC --> MODEL
    CFG --> DB
    DB --> SQLITE
    UX --> OS

    classDef ext fill:#eee,stroke:#999,stroke-dasharray:4 3;
```

Dependencies point inward, from the front-ends to the service, then the repository, then the
model and the db library. Each layer has one job:

- **Entry points**: the `hourglass` console script (`[project.scripts]` → `app.cli:main`) and
  `app/__main__.py` (for `uv run -m app`) both just call `cli.main()`. The hatchling wheel installs
  `app/` as-is, and installs `src/timer.py` and `src/libs/` top-level as `timer` and `libs`, so the imports
  resolve with no `sys.path` patching. Under pytest, `src/` comes from `pythonpath`.
- **`app/cli.py`**: parses arguments, opens the database, builds the service, runs one command,
  prints the result and closes the database. It also holds the shared text formatting
  (`fmt_duration`, `fmt_local`, `describe`, `log_line`). It imports Textual only inside the
  `tui` command, so the other commands start fast.
- **`app/tui.py`**: `HourglassApp`, a live view of the same service. It redraws from memory every
  0.25 s, re-reads the database every 2 s, and posts alerts (terminal bell, pop-up message,
  desktop notification) once per timer, for every active timer. A selection (`selected` id, kept
  across re-reads) decides which timer the countdown shows and the keys act on; the timers panel
  is rendered by the pure `timers_text()` / `timer_row()`.
- **`app/service.py`**: `TimerService` holds the use-cases and the product rules: parallel timers
  (masters and one level of children, with stop/pause cascades), breaks that stop the current
  pomodoro and pause the rest, picking a target timer (id prefix, name, or the newest one the
  action applies to), the 25-minute default, and turning invalid transitions into a `TimerError`
  for display. Pure helpers `tracked_time()`, `tree_order()` and `pomodoros_since_long_break()`
  are shared with the CLI and TUI. It runs SQL only through the repository.
- **`src/libs/db/postgres.py`**: `PostgresDatabase` (psycopg 3), the second `Database` adapter;
  see [[db-layer#Postgres (built 2026-12-10)]]. `app/db.py` holds the Postgres setup rules
  (`init_database`, `DatabaseSetupError`, `database_info`) behind `hourglass db info|init`.
- **`app/repository.py`**: `TimerRepository`. It owns every SQL statement and every conversion
  between a `Timer` and database rows. `TemplateRepository` does the same for `templates`.
- **`app/activity.py`**: the heatmap, all pure: `daily_totals()` (tracked focus time per local
  day from `SegmentRow`s, split at DST-aware local midnights, children skipped when their master
  counts, overlaps merged), `level()`, `calendar()`, `heatmap_lines()` / `legend()` (Rich markup
  with a glyph-and-style palette per level) and `summarise()` (totals, streaks). Its data comes
  from one query, `TimerRepository.segments_between()`.
- **`app/templates.py`**: the `Template` model and the validation, merge and TOML conversion
  shared by config defaults and database templates (no storage). `RESERVED_KEYS` lists the TUI
  keys a quick key can't use.
- **`app/db.py`**: hourglass's database settings. It picks the URL (`--db`, then
  `HOURGLASS_DB_URL`, then `$XDG_DATA_HOME/hourglass/hourglass.db`) and runs the migrations in
  `app/migrations/` when the database is opened.
- **`app/config.py`**: user settings. It loads `[mode]`, `[timers]` and `[ui]` from `~/.config/hourglass/config.toml`
  (or `HOURGLASS_CONFIG`) into a frozen `Settings` (`pomodoro`, focus/short/long minutes,
  `long_break_every`, `theme`). `focus_minutes` is None when unset; `default_focus_minutes` turns
  that into open-ended (free mode) or 25 (pomodoro mode), and `to_toml()` prints it commented out. `SECTIONS` maps each field to its section.
  The TUI maps `theme` to a Textual theme through `THEMES` in `app/tui.py`.
  `cli.main()` loads it once and passes it to `TimerService(repo, settings)`, which the TUI reads
  for the new-timer default and the cycle line. Bad config is a `ConfigError`, which the CLI reports
  as `hourglass: …`.
- **`src/timer.py`**: the domain model. It doesn't depend on storage or a UI. Time comes from an
  injectable `clock`.
- **`src/libs/db`**: a generic database layer: the `Database` protocol, the SQLite adapter,
  `connect(url)` and the forward-only migration runner. Nothing in it is specific to hourglass.
- **`src/libs/ux`**: `desktop_notify`, a notification that doesn't wait for a result (`osascript`
  on macOS, `notify-send` on Linux, otherwise nothing).

Unused so far, or worth knowing about:
- `src/libs/logs` (a logger helper) isn't used yet, and `app/app.py` is an empty file.
- `.bootstrap/` and the root `main.py` are scaffolding tools (`doctor`, `add-lib`, …), not app code.
- The one upward arrow, **`tui → cli`** for formatting helpers, is a known wart. Moving those
  helpers into their own module would leave the CLI and TUI as independent peers.

## Runtime flow: `hourglass pause`

Every CLI command follows the same shape, and the TUI's key actions run steps 5–13 of it.

```mermaid
sequenceDiagram
    autonumber
    actor U as user
    participant M as __main__
    participant C as cli.main
    participant D as db.open_database
    participant S as TimerService
    participant R as TimerRepository
    participant T as Timer
    participant DB as SQLiteDatabase

    U->>M: hourglass pause
    M->>C: main()
    C->>D: open_database(args.db)
    D->>DB: connect(url) + migrate(app/migrations)
    C->>S: TimerService(TimerRepository(db, clock))
    C->>S: pause(id_prefix=None)
    S->>R: active()
    R->>DB: SELECT timers WHERE state IN (running, paused)
    Note over R: _hydrate: + timer_segments (by started_at)<br/>+ tag names → Timer(clock=repo.clock)
    R-->>S: [Timer]
    S->>T: timer.pause()
    Note over T: closes the open Segment at clock()<br/>state RUNNING → PAUSED (else ValueError → TimerError)
    S->>R: save(timer)
    R->>DB: transaction: UPSERT timers,<br/>replace segments + timer_tags
    S-->>C: Timer
    C-->>U: "paused  focus [paused] · elapsed …"
    C->>DB: close()
```

The key step is **13, `save()`**. It writes the whole timer every time: it updates the `timers`
row (`ON CONFLICT (id) DO UPDATE`), then deletes and re-inserts the timer's segments and tag
links, all inside one `db.transaction()`. A save that fails, for example on a CHECK violation,
rolls back completely, so the database never holds half a transition. Rewriting the child rows
is cheap because a timer has only a handful of segments, and it keeps the repository simple: no
change tracking and no partial updates.

### The TUI loop

```mermaid
sequenceDiagram
    autonumber
    participant K as keys
    participant A as HourglassApp
    participant S as TimerService
    loop every 0.25 s (TICK_SECONDS)
        A->>A: refresh_view() from in-memory Timer + today list<br/>(elapsed comes from the clock, no DB)
        A->>A: _maybe_alert(): overrun & not yet alerted → bell + toast + desktop_notify
    end
    loop every 2 s (SYNC_SECONDS)
        A->>S: current(), today()
        Note over A,S: picks up changes made by the CLI in another shell
    end
    K->>A: space / s / n (+ dialog)
    A->>S: pause|resume / stop / start
    A->>S: today()  (_after_action)
```

The TUI looks up its widgets once in `on_mount` and keeps the references. Looking them up by
name on every tick (`query_one`) failed intermittently while the app was shutting down.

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
        +start()
        +pause()
        +resume()
        +stop()
        +started_at() datetime
        +elapsed() timedelta
        +remaining() timedelta
        +overrun() bool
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
        +is_break() bool
    }
    Timer "1" *-- "0..*" Segment : segments
    Timer --> TimerState
    Timer --> TimerKind
    Timer "0..1" o-- "0..*" Timer : parent_id
```

**Parallel timers.** Any number of timers can be active. `parent_id` puts a timer inside a
*master*; nesting is one level, and a master must be a running, top-level focus timer when a child
starts in it. `paused_by` records which timer paused this one automatically (a master that was
paused, or a break), so resuming that master or ending that break resumes exactly those timers. A
manual pause clears it, so it is never undone automatically. `tracked_time()` counts only top-level
timers (children whose master is in the list are skipped) and merges overlapping intervals; it
drives every total.

**Breaks** are ordinary timers with a break `kind`. In **free mode** (the default),
`start_break()` starts an untimed `break` (stored as a short break) and pauses every running timer
with `paused_by` set to it. In **pomodoro mode** the rules live in `TimerService` too:
`start_break()` stops the current pomodoro (the newest active focus timer that isn't a master),
picks `next_break_kind()`, and pauses everything else that's running with `paused_by` set to the
break. That is a long break once `pomodoros_since_long_break()` (finished focus timers today since
the last long break, masters excluded) reaches `LONG_BREAK_EVERY` (4), and a short break otherwise.
`start()` ends an active break, and stopping a break resumes what it paused.

`started_at`, `elapsed`, `remaining` and `overrun` are derived properties, not stored fields.

State transitions: `NEW →start→ RUNNING ⇄ (pause/resume) PAUSED`, then `stop → DONE` from either
RUNNING or PAUSED. DONE is final. Any other transition raises `ValueError`.

**Why segments:** running time is stored as a list of continuous stretches, and `elapsed` is
always the **sum of the segments** (an open segment counts up to `clock()`). Nothing ever stores
a running total. Pausing just closes the current segment, paused time can't leak into
`elapsed`, and the elapsed time a loaded timer reports is correct whenever it's asked. The
injectable `clock` is what lets the tests advance time explicitly.

## Persistence

```mermaid
erDiagram
    timers ||--o{ timer_segments : "ON DELETE CASCADE"
    timers |o--o{ timers : "parent_id (one level)"
    timers ||--o{ timer_tags : "ON DELETE CASCADE"
    tags ||--o{ timer_tags : "ON DELETE CASCADE"
    projects ||--o{ timers : "project_code"
    projects ||--o{ templates : "project_code"
    timers {
        TEXT id PK "uuid4"
        TEXT name
        TEXT kind "CHECK focus|short_break|long_break (002)"
        TEXT state "CHECK new|running|paused|done"
        INTEGER planned_seconds "nullable, >= 0"
        TEXT ended_at "nullable, UTC"
        TEXT project_code FK "nullable, indexed (003)"
        TEXT parent_id FK "nullable, indexed, ON DELETE CASCADE (004)"
        TEXT paused_by FK "nullable, ON DELETE SET NULL (004)"
    }
    projects {
        TEXT code PK "free text, trimmed"
        TEXT name "nullable display name"
        INTEGER archived "0 or 1"
    }
    templates {
        TEXT key PK
        TEXT name
        INTEGER planned_seconds "NULL = open-ended (005)"
        TEXT tags "JSON list"
        TEXT project_code FK
        TEXT kind "focus|break"
        INTEGER child "0 or 1"
        TEXT quick_key "UNIQUE"
    }
    timer_segments {
        TEXT timer_id PK,FK
        TEXT started_at PK "UTC, indexed"
        TEXT ended_at "NULL while running; >= started_at"
    }
    tags {
        TEXT id PK "uuid4"
        TEXT name "UNIQUE"
    }
    timer_tags {
        TEXT timer_id PK,FK
        TEXT tag_id PK,FK "indexed"
    }
    schema_version {
        INTEGER version PK
        TEXT name
        TEXT applied_at
    }
```

How a timer goes in and comes back:
- **Saving:** `Timer` → `save()` writes UUIDs as TEXT, times as fixed-format UTC text, and the
  planned duration as whole seconds.
- **Loading:** `_hydrate()` rebuilds the `Timer` from a `timers` row plus its segments (ordered
  by `started_at`) and its tag names (sorted).

Rules that matter:
- **One timestamp format:** `isoformat(timespec="microseconds")` on an aware UTC datetime
  (`2026-12-08T09:00:00.000000+00:00`). With one fixed width, string comparison in SQL is time
  comparison. `list_between` depends on this, and `to_db_ts` refuses naive datetimes.
- **`timers` has no `started_at`.** It's derived from the first segment.
- **Tags are a set.** Duplicates are dropped, names trimmed, and they load back sorted by name.
- **One project per timer.** The code is free text: `normalise_project()` trims it, keeps its
  case, and treats blank as none. `save()` creates the `projects` row on first use, inside the
  same transaction. `list_projects()` returns each code's timer count, total running time and
  last use in one query, summing the durations in Python because timestamps are TEXT.
- **`list_between(start, end)`** uses a half-open window: a timer matches if any of its segments
  overlaps `[start, end)`. Results are ordered by each timer's *first* start.
- **Migrations** are numbered SQL files applied by `libs.db.migrate`. Each runs in its own
  transaction together with its `schema_version` row, there are no down-migrations, and a
  database that is ahead of the files (an older build of the app) is refused.
- **Transactions:** SQLite connections use `autocommit=True`, and `transaction()` issues
  explicit `BEGIN`/`COMMIT`/`ROLLBACK`. Nested blocks join the outer transaction.

## Entry surface

| Command | Notes |
|---|---|
| `start [NAME] [-m MIN] [-t TAG]… [-P CODE] [--sub \| --in REF]` | default `focus`, open-ended (25 min in pomodoro mode); `-m 0` = open-ended; `--sub`/`--in` start a child |
| `pause` / `resume` / `stop` `[--id PREFIX \| --name NAME]` | default target: the newest timer the action applies to; `stop --all` |
| `status [--id PREFIX \| --name NAME]` | every active timer as a tree, or `describe()` of one |
| `log [--date YYYY-MM-DD \| --days N]` | local-day windows via `TimerService.day_bounds()` |
| `tags` | all tag names |
| `tui [--no-notify]` | the Textual app; keys `space`/`p`, `s`, `n`, `l`, `q` |
| global `--db URL` | overrides `HOURGLASS_DB_URL` and the default file |

`cli.main(argv, clock=, out=, err=)` takes its clock and output streams as parameters, which is
how `ops/tests/test_cli.py` runs the commands end to end.

## Easily confused

| | CLI | TUI |
|---|---|---|
| Lifetime | one command, then exits | runs until `q` |
| Reads the DB | once per command | every 2 s plus after each action |
| Time-up alert | none (shown as `OVER by …` in `status`) | bell, pop-up, desktop notification, once per timer |
| Quitting | n/a | leaves the timer running |

| | `libs/db` | `app/db.py` + `app/repository.py` |
|---|---|---|
| Knows about timers? | no | yes |
| Contents | protocol, SQLite adapter, URL parsing, migration runner | URL/default path, migrations dir, all timer SQL |
| Reusable elsewhere | yes (`add-lib db` lineage) | no |

## Tests

`uv run pytest` runs `ops/tests/`:
- unit tests per layer: model, db adapter, URL parsing, migrations, schema, repository, service
  and notifier
- CLI tests end to end against a temporary database file
- TUI tests run headless with Textual's `run_test` pilot

Tests never touch the real data folder, and they never post real notifications.

*Drift warning: these diagrams describe the code as of 2026-12-08. Update them when a layer, the
schema or the main command path changes.*
