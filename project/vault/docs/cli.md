---
type: doc
created: 2026-12-08
tags: [cli, usage]
---

# CLI

*How to use hourglass from the command line.*

Run from the project directory:

```bash
uv run -m app <command> [options]
```

Tip: `alias hg='uv run --project ~/dev/hourglass -m app'` lets you run it from anywhere.

## Commands

| Command | What it does |
|---|---|
| `start [NAME] [-m MIN] [-t TAG]…` | Start a timer. Default name `focus`, default plan **25 min**; `-m 0` = open-ended. `-t` repeats. |
| `status` | Show the active timer: elapsed, remaining (or how far **OVER**), tags, short id. |
| `pause` / `resume` | Pause and resume. Paused time never counts toward elapsed. |
| `stop` | Finish the active timer. |
| `log [--date YYYY-MM-DD \| --days N]` | Timers that ran on a local day (default today) or the last N days, with total time. |
| `tags` | All known tags. |
| `tui` | Open the live view — see [[docs/tui|TUI]]. |

Only **one timer can be active** at a time — `start` refuses while one is running or paused.
If several are ever active (e.g. old data), `pause`/`resume`/`stop`/`status` take `--id PREFIX`.

## Example

```text
$ uv run -m app start "write report" -m 50 -t work
started  write report [running] · elapsed 00:00 · remaining 50:00 · #work · id c636d4d1
$ uv run -m app pause
paused   write report [paused] · elapsed 12:04 · remaining 37:56 · #work · id c636d4d1
$ uv run -m app resume
$ uv run -m app stop
$ uv run -m app log
timers for 2026-12-08
  09:00-10:05     50:00  write report  #work
  total 50:00 across 1 timer(s)
```

## Where data lives

- Default: `~/.local/share/hourglass/hourglass.db` (or `$XDG_DATA_HOME/hourglass/`).
- Override with `HOURGLASS_DB_URL` or `--db URL`, e.g. `--db sqlite:///scratch.db`.
- Times are stored in UTC and shown in local time.

Errors print to stderr as `hourglass: …` with exit code 1.
