---
type: doc
created: 2026-12-08
tags: [cli, usage]
---

# CLI

*How to use hourglass from the command line.*

Install once with `uv tool install --editable .` from the project directory. After that it runs from anywhere:

```bash
hourglass <command> [options]
```

Inside the project, `uv run hourglass …` or `hourglass …` also work without installing.

## Commands

| Command | What it does |
|---|---|
| `start [NAME] [-T KEY] [-m MIN] [-t TAG]… [-P CODE] [--sub \| --in REF]` | Start a focus timer (`-T`: from a template; the other options override it, and `-t` adds tags). Default name `focus`; open-ended unless `-m` or `focus_minutes` gives a plan (**25 min** in pomodoro mode); `-m 0` = open-ended. `-t` repeats. `-P` sets the project code. `--sub` starts it inside the newest running timer, `--in` inside a named one. Other timers keep running; an active break ends. |
| `break [--short \| --long] [-m MIN]` | Take a break: running timers pause until it ends. Free mode: an untimed `break` (`-m` times it; `--short`/`--long` use those lengths). Pomodoro mode: short (5 min) or long (15 min), picked automatically unless forced, and the current pomodoro is stopped. |
| `status [--id PREFIX \| --name NAME]` | Every active timer (children indented), or one: elapsed, remaining (or how far **OVER**), project, tags, short id. |
| `pause` / `resume` `[--id PREFIX \| --name NAME]` | Pause and resume (default: the newest running / paused timer). A master's children pause and resume with it. Paused time never counts toward elapsed. |
| `stop [--id PREFIX \| --name NAME \| --all]` | Finish a timer (default: the newest running one), with its children. `--all` stops everything. |
| `log [--date YYYY-MM-DD \| --days N] [-P CODE]` | Timers that ran on a local day (default today) or the last N days, with total time (split into focus / breaks when there were breaks). `-P` shows only one project. A `by project` line splits the time when more than one project appears. |
| `tags` | All known tags. |
| `templates [list]` | Every template: key, name, length, project, tags, `child`, quick key, and where it comes from (`db`, `config`, or `db, overrides config`). |
| `templates add KEY [NAME] [-m MIN] [-t TAG]… [-P CODE] [--break] [--child] [--quick-key K]` | Add a database template (or replace one with that key). |
| `templates edit KEY [--name N] [-m MIN] [-t TAG]… [--no-tags] [-P CODE] [--break \| --focus] [--child \| --no-child] [--quick-key K]` | Change only the given fields. Editing a config default stores a database override; `''` clears `-P`/`--quick-key`; `-t` replaces the tags. |
| `templates save KEY [--id PREFIX] [--quick-key K]` | Save a timer's settings as a template: the newest active one (or `--id`), else the last timer today. |
| `templates rm KEY` | Delete a database template (a config default can't be removed here; an overridden one shows again). |
| `templates export [KEY…]` | Print templates as `[templates.*]` TOML, ready for the config file. |
| `activity [--weeks N] [-P CODE] [-t TAG]` | A GitHub-style heatmap: one cell per day (Mon–Sun rows, weeks across, as many as fit up to 52), shaded by tracked focus time — none, <1h, <3h, <5h, 5h+ (`[activity] thresholds`). Then the total, active days, average per active day, current/longest streak and best day. Squares in the terminal's yellow on a terminal; `·░▒▓█` when piped. |
| `projects` | Every project code with its timer count, total running time and last use, most recent first. |
| `config` | The settings in effect (mode, focus/break lengths, long-break cycle, theme) and the config file path. The output is itself a valid config file. |
| `db info` | Backend, URL (password masked) and where it came from (`--db`, `HOURGLASS_DB_URL`, config, default), schema, schema version and pending migrations. |
| `db init` | Set hourglass up: for Postgres, create the `[database] schema` (default `hourglass`) and its tables; refuses a schema that holds other tables. SQLite sets itself up. |
| `db migrate [--dry-run]` | Apply pending migrations now (they also apply on next use); `--dry-run` prints their SQL instead. |
| `db copy --to URL [--to-schema NAME]` | Copy everything into another database (set up first if needed, must hold no hourglass data), e.g. SQLite → Postgres. The source is unchanged. |
| `tui` | Open the live view — see [[docs/tui|TUI]]. Plain `hourglass` with no command does the same on a terminal; when output is piped it prints help instead. |

**Project codes** are one free-text code per timer, separate from tags: tags describe the kind of
work, and the project says what it was for. Surrounding whitespace is trimmed, and the case is kept,
so `HG` and `hg` are different codes. A code is created the first time a timer uses it. Breaks never
get a project.

**Parallel timers.** Several timers can run at once. Two kinds of use are supported:

- **A master with children.** Start a session (`hourglass start "morning session" -m 0`), then smaller
  timers inside it with `--sub` (inside the newest running timer) or `--in NAME|ID`. Nesting is one
  level. A child takes its master's project unless you give one.
  - Stopping the master stops its children.
  - Pausing the master pauses its running children, and resuming it resumes exactly those. A child
    you paused yourself stays paused.
  - A child can't be resumed while its master is paused.
- **Unrelated timers side by side.** Plain `start` never refuses because something else is running.

`pause`, `resume` and `stop` act on the **most recently started** timer the action applies to (the
newest running one for `pause`/`stop`, the newest paused one for `resume`). Pick another with
`--id PREFIX` or `--name NAME`, or use `stop --all`. `status` lists every active timer, children
indented under their master. Commands also report what they did to other timers (`paused   review`).

**Totals count tracked time:** a child's time is part of its master's, so it isn't added again,
and overlapping top-level timers count once. The `by project` line can add up to more than the
total when a child's project differs from its master's.

**Free mode** (the default) is plain time tracking. `start` is open-ended unless `-m` or
`focus_minutes` gives a plan. `break` **pauses everything that's running** and starts an untimed
`break` (`-m` times it). Ending the break, by stopping it or by starting a focus timer, resumes what
it paused. Timers you paused yourself stay paused.

**Pomodoro mode** (`[mode] pomodoro = true`) adds the cycle: focus timers default to 25 minutes, and
breaks are a **short break** (5 min) by default and a **long break** (15 min) after every 4 finished
focus timers (all three [[#Settings|configurable]]) since the last long break (counted per local
day). A master doesn't count as a pomodoro; its children do. `break` **stops the current pomodoro**
(the newest active focus timer that isn't a master) and pauses everything else. So
`start` → `break` → `start` → … works without separate `stop`s, and a session waits out its breaks.

In both modes `break` refuses while on a break.

**Templates** are presets for `start -T KEY`. Database templates are created with `templates
add`/`save` (or in the TUI); `[templates.<key>]` tables in the config file add read-only defaults,
and a database template with the same key wins. A `child` template starts inside the newest
running master when there is one, otherwise top-level. A `break` template starts a break with its
name and length. Quick keys are for the TUI and can't be one of its own keys.

## Example

```text
$ hourglass start "write report" -m 50 -t work -P HG
started  write report [running] · elapsed 00:00 · remaining 50:00 · @HG · #work · id c636d4d1
$ hourglass pause
paused   write report [paused] · elapsed 12:04 · remaining 37:56 · #work · id c636d4d1
$ hourglass resume
$ hourglass stop
$ hourglass log
timers for 2026-12-08
  09:00-10:05     50:00  write report  @HG  #work
  total 50:00 across 1 timer(s)
```

## Settings

`~/.config/hourglass/config.toml` (or `$XDG_CONFIG_HOME/hourglass/`, or `HOURGLASS_CONFIG`), all keys optional:

```toml
[mode]
pomodoro = false      # true: the pomodoro cycle

[timers]
# focus_minutes = 25  # unset: open-ended (25 in pomodoro mode); set it to plan every timer
short_break_minutes = 5
long_break_minutes = 15
long_break_every = 4

[ui]
theme = "hourglass"   # or "terminal": follow the terminal's colours (see [[docs/tui|TUI]])

[activity]
thresholds = [1, 3, 5]   # hours/day: the heatmap's steps (3 increasing numbers)

[database]
# url = "postgresql://user@host/dbname"   # unset: the local SQLite file
schema = "hourglass"                      # Postgres only
```

The values above are the defaults. Unknown keys and invalid values are an error (`hourglass: …`,
exit 1). `-m` still overrides a single timer.

## Where data lives

- Default: `~/.local/share/hourglass/hourglass.db` (or `$XDG_DATA_HOME/hourglass/`).
- Override with `HOURGLASS_DB_URL` or `--db URL`, e.g. `--db sqlite:///scratch.db`.
- Times are stored in UTC and shown in local time.
- **Choosing a database:** `--db URL`, then `HOURGLASS_DB_URL`, then `[database] url`, then the
  SQLite default.
- **Postgres** (install with `uv tool install --editable '.[db]'`): hourglass keeps everything in
  its own schema (`[database] schema`, default `hourglass`). Run `hourglass db init` once: opening
  a Postgres database never creates anything, and `init` refuses a schema that already holds other
  tables. Other tools can read the `timer_log` view (one row per timer). Keep passwords out of the
  URL (`~/.pgpass`, `PGPASSWORD`, `PGSERVICE`); `hourglass config` masks one and warns.

Errors print to stderr as `hourglass: …` with exit code 1.
