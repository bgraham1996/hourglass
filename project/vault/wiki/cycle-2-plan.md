---
type: wiki
subtype: design
created: 2026-12-09
tags: [design, plan, cycle-2]
---

# Cycle 2 plan

*The features that make hourglass more than another pomodoro timer: parallel timers, templates, project codes, an activity heatmap and Postgres. This page covers the decisions they share and the build order. Each feature's own plan is in its dev item.*

Status: **in progress.** [[Project codes]], [[Parallel timers]], [[TUI - multi-timer view]] (2026-12-09) and [[Free mode - pomodoro opt-in]], [[Timer templates]], [[Activity heatmap]], [[Postgres backend]] and [[Postgres - config and existing databases]] (2026-12-10) are done. **Cycle 2 is complete.** All items are `Cycle: "2"` on the [[Dev Items]] board.

## The items

| # | Item | Size | What it gives you |
|---|---|---|---|
| 1 | [[Project codes]] | S | One project code per timer, alongside tags |
| 2 | [[Parallel timers]] | L | A master "session" timer with small child timers running inside it |
| 3 | [[TUI - multi-timer view]] | L | Select, start, pause, resume and stop any of several timers in the TUI |
| 4 | [[Free mode - pomodoro opt-in]] | S | Plain timers by default; the pomodoro cycle only when you switch it on |
| 5 | [[Timer templates]] | M | Named presets (name, length, tags, project) stored in the database, with defaults from the config file, and created from hourglass |
| 6 | [[Activity heatmap]] | M | A GitHub-style grid of tracked time per day |
| 7 | [[Postgres backend]] | M | A `PostgresDatabase` adapter behind the existing `Database` protocol |
| 8 | [[Postgres - config and existing databases]] | M | Pick Postgres in the config file, including a database that already holds other tables |

## Build order and why

```mermaid
flowchart LR
  P[1 Project codes] --> T[5 Templates]
  PT[2 Parallel timers] --> TUI[3 TUI multi-timer]
  PT --> T
  PT --> H[6 Activity heatmap]
  F[4 Free mode] --> T
  PG[7 Postgres backend] --> PGC[8 Postgres config + existing DBs]
  PT -.schema settled.-> PG
  P -.schema settled.-> PG
```

1. **Project codes first.** It's small, it's a schema change, and templates and the heatmap filters both want it.
2. **Parallel timers next.** This is the biggest rule change: "one active timer" goes away. It decides how time is counted, and the TUI, templates and heatmap all depend on that.
3. **TUI multi-timer view.** This is required for the parallel timers to be usable day to day.
4. **Free mode and templates.** Free mode is a quick win and can go earlier if the pomodoro default gets annoying.
5. **Activity heatmap.** It's read-only and builds on the settled counting rule.
6. **Postgres last.** Once the schema has stopped moving, Postgres starts from one consolidated baseline migration instead of replaying 001 to 00N in a second dialect. No Postgres data exists yet, so nothing is lost.

If Postgres integration becomes urgent, it can move ahead. The cost is that every later migration has to be written twice, once per dialect.

## Shared decisions

### Schema changes (SQLite migrations)

| Migration | Item | Change |
|---|---|---|
| `003_projects.sql` | [[Project codes]] | `projects (code PK, name, archived)` table and a nullable `timers.project_code` foreign key |
| `004_timer_parent.sql` | [[Parallel timers]] | Nullable `timers.parent_id` referencing `timers(id)`, plus an index |
| `005_templates.sql` | [[Timer templates]] | A `templates` table (key, name, minutes, tags, project, kind, child, quick key) |

The config file still supplies a few default templates. Those are read at startup and never written to the database (see [[Timer templates]]).

### What "tracked time" means once timers overlap

With parallel timers, adding up every timer double-counts. A 2h session with three 20-minute children is 2h of work, not 3h.

- **Tracked time** is the running time of **top-level** timers, merged as a union of intervals. If two top-level timers overlap, the overlap counts once.
- **Child timers** are detail. They appear in `log` and in per-project or per-tag breakdowns, but they never add to the day's total.
- **Breaks** are counted separately, as they are now (`focus X · breaks Y`).

`log` totals, the TUI's today panel and the [[Activity heatmap]] all use this one rule. It lives in one pure function in `app/service.py`, next to `pomodoros_since_long_break`.

### Which timer a CLI command acts on

Several timers can now be active, so `pause`, `resume`, `stop` and `status` need a target:

- `--id PREFIX` (exists today), or a new `--name NAME` match.
- With neither, the command acts on the **most recently started running timer**. That's usually the child you just started.
- `stop --all` stops everything.
- `status` with no target lists every active timer as a tree.

### Config file growth

`app/config.py` gains three sections: `[mode]` ([[Free mode - pomodoro opt-in]]), `[templates.<key>]` defaults ([[Timer templates]]) and `[database]` ([[Postgres - config and existing databases]]). The parsing stays as strict as it is now: unknown keys are errors.

## Decisions (answered by Ben, 2026-12-09)

1. **Nesting depth:** one level. A master has children, and children have no children of their own.
2. **Parallel top-level timers:** allowed. Unrelated top-level timers can run at the same time, and any overlap counts once in tracked time.
3. **Pausing the master:** pauses its children too. Resuming the master resumes the children it paused.
4. **Project codes:** free text, with whitespace trimmed and no format check. A new code is created automatically the first time it's used, the same way tags are.
5. **Templates:** stored in the **database**, with a few **defaults in the config file**. hourglass can create new templates itself (`hourglass templates add`, "save as template" in the TUI). This replaces the earlier config-only plan and adds migration `005`.
6. **Postgres driver:** psycopg 3 (`psycopg[binary]`).
7. **External project lists:** wanted in the future, not now. It stays out of cycle 2.
