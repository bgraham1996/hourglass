---
type: wiki
subtype: design
created: 2026-12-09
tags: [design, plan, cycle-2]
---

# Cycle 2 plan

*The features that make hourglass more than another pomodoro timer: parallel timers, templates, project codes, an activity heatmap and Postgres. This page covers the decisions they share and the build order. Each feature's own plan is in its dev item.*

Status: **planned, nothing built yet** (2026-12-09). All items are `Cycle: "2"` on the [[Dev Items]] board.

## The items

| # | Item | Size | What it gives you |
|---|---|---|---|
| 1 | [[Project codes]] | S | One project code per timer, alongside tags |
| 2 | [[Parallel timers]] | L | A master "session" timer with small child timers running inside it |
| 3 | [[TUI - multi-timer view]] | L | Select, start, pause, resume and stop any of several timers in the TUI |
| 4 | [[Free mode - pomodoro opt-in]] | S | Plain timers by default; the pomodoro cycle only when you switch it on |
| 5 | [[Timer templates]] | M | Named presets (name, length, tags, project) for quick starts |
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

Templates live in the config file, not the database (see [[Timer templates]]), so they need no migration.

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

`app/config.py` gains three sections: `[mode]` ([[Free mode - pomodoro opt-in]]), `[templates.<key>]` ([[Timer templates]]) and `[database]` ([[Postgres - config and existing databases]]). The parsing stays as strict as it is now: unknown keys are errors.

## Open questions (for Ben)

1. **Nesting depth.** Is one level (a session with child timers) enough, or do you want children of children? The plan assumes one level.
2. **Parallel top-level timers.** Besides a master with children, should two unrelated top-level timers be able to run side by side? The plan allows it and counts the overlap once.
3. **Pausing the master.** When you pause the master, should its children pause too? The plan says yes, and resuming the master resumes the children it paused.
4. **Project code format.** Should codes be free text (`hourglass`, `HG-12`), or validated, for example uppercase with an optional `-NN`? And should a new code be created automatically on first use, as tags are, or must it be registered first?
5. **Templates: config file or database?** The plan uses the config file, which you can edit and keep in dotfiles. Templates in the database would follow you across machines through Postgres.
6. **Postgres driver.** The `db` extra declares `psycopg2-binary`. The plan recommends switching to psycopg 3 (`psycopg[binary]`), which is current and maintained.
7. **External project lists.** In an existing Postgres database, should project codes be checked against a table you already have (for example `public.projects`)? This is noted as a possible follow-up in [[Postgres - config and existing databases]].
