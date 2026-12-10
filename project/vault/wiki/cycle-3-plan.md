---
type: wiki
subtype: design
created: 2026-12-10
tags: [design, plan, cycle-3]
---

# Cycle 3 plan

*A **proposal**, not yet agreed: what to build after cycle 2. It mixes the ideas parked during
cycle 2 with gaps found while building it. Ben picks what goes in; everything here is Backlog until
then.*

Status: **proposed** (2026-12-10). All items are `Cycle: "3"`, `Status: Backlog`, on the
[[Dev Items]] board.

## Where cycle 2 left things

hourglass can start, run, nest, pause, template and chart timers, and store them in SQLite or
Postgres ([[status-2026-12-10]]). It is good at recording time *as it happens*, but weak at
everything after that:
- **You can't fix a mistake.** There's no way to add a timer you forgot to start, correct a start or
  end time, or delete a wrong entry. `TimerRepository.delete()` exists, but nothing exposes it.
- **Time only comes out in two shapes:** `log` (per day) and `activity` (the heatmap). There's no
  weekly or monthly report, and no export to other tools.
- **Small seams were left open:** project names and archiving (the columns exist, but no command
  sets them), keys hidden from the footer, and the template dropdown that was dropped from
  [[Timer templates]].

So the proposed theme is **"trust the record"**: make the history correctable and get it out in
useful shapes, then add the conveniences.

## The items (proposed)

| # | Item | Size | Why |
|---|---|---|---|
| 1 | [[Edit history]] | L | Add, edit, delete and backdate timers. A time tracker you can't correct is one you stop trusting |
| 2 | [[Reports and export]] | M | Weekly and monthly totals by project, tag or day, plus CSV/JSON export |
| 3 | [[Project names and archiving]] | S | `projects rename`/`archive`; show names in reports and the TUI |
| 4 | [[TUI help and discoverability]] | S | A `?` overlay listing every key (including the hidden `S`, `T`, `l` and the template quick keys) |
| 5 | [[Template picker in the new-timer dialog]] | S | The dropdown parked in cycle 2 |
| 6 | [[Flow mode]] | M | Opt-in auto-advance: when a plan is up, start the next timer (focus → break → focus) |
| 7 | [[External project codes]] | M | Postgres: check codes against a projects table you already have (wanted "in the future" in cycle 2) |

## Build order and why

```mermaid
flowchart LR
  E[1 Edit history] --> R[2 Reports and export]
  P[3 Project names] --> R
  H[4 TUI help] --> D[5 Template dropdown]
  E -.stop --at.-> F[6 Flow mode]
  P --> X[7 External project codes]
```

1. **Edit history first.** It's the biggest gap, and the reports are only as good as the data.
2. **Project names, then reports**, so reports can show readable names.
3. **The TUI conveniences** (help, dropdown) are small and independent, good for filling in between.
4. **Flow mode and external project codes last.** They're the least certain, and real use should
   decide them (see the questions below).

## Shared decisions (proposed)

- **Editing works through the service, never raw SQL**, so all the cycle 2 rules hold:
  - segments stay ordered and non-overlapping within a timer
  - children stay inside one level
  - tracked time keeps working
- **Timer references:** commands that take a past timer accept the same `--id PREFIX` as today. They
  also accept a new `--last` (the most recently finished timer), because "fix the one I just
  stopped" is the common case.
- **No migration is expected** for items 1 to 6. Item 3 uses the existing `projects.name` and
  `archived` columns. Item 7 adds only config.
- **Exports use the `timer_log` shape** (migration 006), so the CLI and SQL consumers see the same
  columns.

## Open questions (for Ben)

1. **Scope:** which of the 7 are in? Is there anything you've missed while using it that isn't here?
2. **Deleting:** should `rm` delete for good (after a confirmation), or keep a soft-deleted copy you
   can undo?
3. **Flow mode:** is it OK for it to work only while the TUI is open? Nothing runs in the background
   otherwise. And which transitions do you want: focus → break → focus, or "next template"?
4. **Reports:** what are they for (a weekly review, invoicing per project, feeding another system)?
   That decides between CSV, JSON and a printed table, and whether rounding matters.
5. **External project codes:** which table and column hold your project codes? Should an unknown
   code be refused, or only warned about?
