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
| `start [NAME] [-m MIN] [-t TAG]… [-P CODE]` | Start a focus timer. Default name `focus`, default plan **25 min**; `-m 0` = open-ended. `-t` repeats. `-P` sets the project code. Ends an active break. |
| `break [--short \| --long] [-m MIN]` | Take a break: short (5 min) or long (15 min), picked automatically unless forced. Stops an active focus timer. |
| `status` | Show the active timer: elapsed, remaining (or how far **OVER**), tags, short id. |
| `pause` / `resume` | Pause and resume. Paused time never counts toward elapsed. |
| `stop` | Finish the active timer. |
| `log [--date YYYY-MM-DD \| --days N] [-P CODE]` | Timers that ran on a local day (default today) or the last N days, with total time (split into focus / breaks when there were breaks). `-P` shows only one project. A `by project` line splits the time when more than one project appears. |
| `tags` | All known tags. |
| `projects` | Every project code with its timer count, total running time and last use, most recent first. |
| `config` | The settings in effect (focus/break lengths, long-break cycle) and the config file path. The output is itself a valid config file. |
| `tui` | Open the live view — see [[docs/tui|TUI]]. Plain `hourglass` with no command does the same on a terminal; when output is piped it prints help instead. |

**Project codes** are one free-text code per timer, separate from tags: tags describe the kind of
work, and the project says what it was for. Surrounding whitespace is trimmed, and the case is kept,
so `HG` and `hg` are different codes. A code is created the first time a timer uses it. Breaks never
get a project.

Only **one timer can be active** at a time — `start` refuses while a focus timer is running or
paused, and `break` refuses while on a break.

Breaks follow the pomodoro cycle: a **short break** (5 min) by default and a **long break**
(15 min) after every 4 finished focus timers (all three [[#Settings|configurable]]) since the last long break (counted per local day).
`break` stops an active focus timer first, and `start` ends an active break, so
`start` → `break` → `start` → … works without separate `stop`s.
If several are ever active (e.g. old data), `pause`/`resume`/`stop`/`status` take `--id PREFIX`.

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
[timers]
focus_minutes = 25
short_break_minutes = 5
long_break_minutes = 15
long_break_every = 4

[ui]
theme = "hourglass"   # or "terminal": follow the terminal's colours (see [[docs/tui|TUI]])
```

The values above are the defaults. Unknown keys and invalid values are an error (`hourglass: …`,
exit 1). `-m` still overrides a single timer.

## Where data lives

- Default: `~/.local/share/hourglass/hourglass.db` (or `$XDG_DATA_HOME/hourglass/`).
- Override with `HOURGLASS_DB_URL` or `--db URL`, e.g. `--db sqlite:///scratch.db`.
- Times are stored in UTC and shown in local time.

Errors print to stderr as `hourglass: …` with exit code 1.
