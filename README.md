# hourglass

A pomodoro-style timer for the terminal: a quick **CLI** for starting, pausing and stopping
timers, and a live **TUI** with a big countdown, progress bar, today's log and a desktop
notification when time's up. Timers are saved to a local SQLite database, so they survive
restarts and the CLI and TUI stay in step.

```text
$ hourglass start "write report" -m 50 -t work
started  write report [running] · elapsed 00:00 · remaining 50:00 · #work · id c636d4d1
```

## Install

Requires Python 3.13 and [uv](https://docs.astral.sh/uv/).

```bash
git clone <this repo> hourglass && cd hourglass
uv tool install --editable .   # puts `hourglass` on PATH (~/.local/bin)
```

The install is editable, so changes to the source take effect without reinstalling. Rerun
the command after changing dependencies or `[project.scripts]`. Remove it with
`uv tool uninstall hourglass`. Inside the project, `uv run hourglass …` and `uv run -m app …`
also work.

## Use

```bash
hourglass start [NAME] [-m MIN] [-t TAG]... [-P CODE] [--sub | --in REF]  # default "focus", 25 min
hourglass break [--short | --long] [-m MINUTES]   # 5-min break, or 15 min every 4th pomodoro (configurable)
hourglass status                                  # every active timer: elapsed, remaining / OVER by
hourglass pause | resume | stop [--id ID | --name NAME]   # stop also takes --all
hourglass log [--date YYYY-MM-DD | --days N] [-P CODE]  # what ran today (or a day / range), with totals
hourglass tags
hourglass projects                                # project codes with their total time
hourglass config                                  # settings in effect + config file path
hourglass tui [--no-notify]                       # the live view
hourglass                                         # no command: also the live view
```

Several timers can run at once. Start a master session and smaller timers inside it:

```bash
hourglass start "morning session" -m 0 -P HG
hourglass start "review PR" --sub -m 20     # inside the newest running timer (or --in NAME)
hourglass status                            # every active timer, children indented
hourglass pause --name "morning session"    # its children pause (and later resume) with it
hourglass stop --all
```

`pause`/`resume`/`stop` act on the most recently started timer unless you pass `--id` or `--name`.
Totals don't double-count: a child's time is part of its master's. Paused time never counts toward
elapsed time.

A timer can carry one **project code** (`-P HG`, or the project field in the TUI's new-timer
dialog) alongside its tags. Codes are free text and are created the first time you use them.
`hourglass projects` lists them with their total time, and `log -P CODE` shows one project.

Breaks follow the pomodoro cycle: a **short break** (5 min) by default and a **long break**
(15 min) after every 4 finished focus timers since the last long break (counted per local day).
`break` stops the current pomodoro and pauses everything else (a session waits out the break), and
`start` ends an active break and resumes what it paused, so `start` → `break` → `start` → … works
without separate `stop`s.

**TUI keys:** `j`/`k` select a timer · `space`/`p` pause/resume · `s` stop · `S` stop all ·
`n` new timer · `c` new child timer inside the selected one · `b` break · `l` show/hide today's log ·
`q` quit. With several timers active, a timers panel lists them and the keys act on the selected
one. Quitting leaves timers running. When the planned time is up, the terminal bell
rings and a desktop notification appears (macOS via `osascript`: if nothing shows, allow
notifications for *Script Editor* in System Settings → Notifications).

### Settings

Timer lengths, the pomodoro cycle and the TUI colours are read from `~/.config/hourglass/config.toml`
(`$XDG_CONFIG_HOME/hourglass/`, or any path in `HOURGLASS_CONFIG`). Every key is optional:

```toml
[timers]
focus_minutes = 25        # default `start` / new-timer length
short_break_minutes = 5
long_break_minutes = 15
long_break_every = 4      # finished focus timers per long break

[ui]
theme = "hourglass"       # or "terminal" to follow your terminal's colour scheme
```

`theme = "hourglass"` is the built-in dark palette. `theme = "terminal"` uses your terminal's
own background, foreground and 16 ANSI colours instead (like lazygit), so the TUI matches
whatever colour scheme the terminal has.

`hourglass config` prints the settings in effect and the file it read. Its output is a valid
config file, so `hourglass config > ~/.config/hourglass/config.toml` gives you a starting
point. Unknown keys and bad values are reported as errors rather than silently ignored.
`-m` on `start`/`break` still overrides a single timer.

### Where data lives

- Default: `~/.local/share/hourglass/hourglass.db` (or `$XDG_DATA_HOME/hourglass/`).
- Override with `HOURGLASS_DB_URL` or `--db`, e.g.
  `HOURGLASS_DB_URL=sqlite:///scratch.db hourglass tui`. Use a scratch file while trying
  things out.
- Times are stored in UTC and shown in local time. The schema is created and upgraded
  automatically on first run.

## Develop

```bash
uv run pytest            # the whole suite (ops/tests/)
uv run main.py doctor    # scaffold health check (toolchain, venv, vault)
```

```
app/              hourglass itself: cli.py, tui.py, service.py, repository.py, db.py, migrations/
src/timer.py      the Timer model (UTC, pause/resume via segments)
src/libs/         reusable building blocks: db (protocol, SQLite, migrations), ux (notifications), logs
ops/tests/        pytest suite
project/vault/    Obsidian vault: docs, engineering wiki, dev-item board
.bootstrap/       project scaffolder (behind main.py); not app code
```

`src/` is put on the import path by `app/__main__.py` (and by pytest's `pythonpath`); the
project isn't packaged yet.

## Documentation

All in the Obsidian vault at `project/vault/`:

- [Overview](project/vault/docs/overview.md): what hourglass is and its features
- [CLI guide](project/vault/docs/cli.md) and [TUI guide](project/vault/docs/tui.md)
- [Architecture](project/vault/wiki/architecture.md): how it works under the hood, with diagrams
- [DB layer design](project/vault/wiki/db-layer.md): persistence decisions and the Postgres path
- Dev-item board: `project/vault/Dashboards/Dev Items.md` (open the vault in Obsidian)

## Status

Version 0.1.0. The CLI and TUI are working on SQLite, with break timers, configurable lengths and
project codes. Next up (cycle 2): parallel timers, templates, an opt-in pomodoro mode, an
activity heatmap and a Postgres backend. The plan is in `project/vault/wiki/cycle-2-plan.md`.

## License

MIT. See [LICENSE](LICENSE).
