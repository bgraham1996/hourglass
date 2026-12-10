# Home

Map of content for **hourglass**'s vault — its project-management and documentation layer.

## Start here

- [[Dashboards]] — the live [[Dev Items]] board (status / backlog / by-area / by-cycle)
- `docs/overview.md` — what this project does (feature-facing)
  - [[docs/cli|CLI]] — command-line usage (`uv run -m app …`)
  - [[docs/tui|TUI]] — live timer view (`uv run -m app tui`)
- `wiki/design.md` — architecture & decisions (engineering-facing)
  - [[architecture]] — how it works under the hood, with diagrams
  - [[db-layer]] — DB layer design (SQLite now, Postgres later)
  - [[cycle-3-plan]] — cycle 3 proposal: edit history, reports and export, project names, TUI help, flow mode, external project codes
  - [[cycle-2-plan]] — the cycle 2 plan: parallel timers, templates, project codes, heatmap, Postgres
- `notes/todo.md` — the live working list

## Registry files

`metadata.json` and `config.json` sit at the vault root so Obsidian can read them and
`project-registry` can discover them.

## Recent work

- 2026-12-10 — The activity heatmap moved onto the TUI's main screen (an **activity** panel; `a` toggles it)
- 2026-12-10 — Cycle 3 proposed: [[cycle-3-plan]] and 7 Backlog dev items (awaiting Ben's picks)
- 2026-12-10 — Status report: [[status-2026-12-10]]
- 2026-12-10 — [[Postgres - config and existing databases]]: `[database]` settings, an `hourglass` schema, `db migrate`/`db copy`, a `timer_log` view. **Cycle 2 complete** ([[cycle-2-plan]])
- 2026-12-10 — [[Postgres backend]]: psycopg 3 adapter, native-typed schema, `hourglass db info|init` with first-contact safety
- 2026-12-10 — [[Activity heatmap]]: `hourglass activity` and the TUI's `a` screen, with streaks and a per-day project split
- 2026-12-10 — [[Timer templates]]: `start -T`, `hourglass templates …`, the TUI picker (`t`), quick keys, config defaults (migration 005)
- 2026-12-10 — [[Free mode - pomodoro opt-in]]: plain time tracking by default; `[mode] pomodoro = true` for the cycle
- 2026-12-09 — [[TUI - multi-timer view]]: a timers panel, `j`/`k` selection, `c` child timer, `S` stop all, alerts for every timer
- 2026-12-09 — [[Parallel timers]]: masters with child timers (`--sub`/`--in`), cascades, breaks that pause the rest, tracked-time totals (migration 004)
- 2026-12-09 — [[Project codes]]: `-P CODE`, `hourglass projects`, `log -P`, a project field in the TUI (migration 003)
- 2026-12-09 — Cycle 2 planned: [[cycle-2-plan]] and 7 dev items ([[Parallel timers]], [[TUI - multi-timer view]], [[Timer templates]], [[Free mode - pomodoro opt-in]], [[Project codes]], [[Activity heatmap]], [[Postgres - config and existing databases]])
- 2026-12-09 — Configurable timer lengths and cycle: `~/.config/hourglass/config.toml`, `hourglass config`
- 2026-12-09 — TUI shows the pomodoro cycle position (`●●◐○  pomodoro 3 of 4`)
- 2026-12-09 — Bare `hourglass` opens the TUI
- 2026-12-09 — [[Break timers]]: `hourglass break` / TUI `b`, short or long by the pomodoro cycle
- 2026-12-09 — Status report: [[status-2026-12-09]]
- 2026-12-08 — Project docs written: README, [[docs/overview|overview]], [[architecture]]
- 2026-12-08 — Textual TUI first pass ([[docs/tui|TUI]])
- 2026-12-08 — CLI wired to the db layer ([[docs/cli|CLI]]); TUI still to do
- 2026-12-08 — DB layer cycle 1 built (SQLite): protocol, migrations + schema, `TimerRepository` ([[db-layer]])
- 2026-12-07 — DB layer design written up ([[db-layer]]); 7 db dev items added to the [[Dev Items]] board
