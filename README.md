# hourglass

A time tracker and timer for the terminal, with an optional pomodoro mode: a quick **CLI** for
starting, pausing and stopping timers (several at once if you like), and a live **TUI** with a big countdown, progress bar, today's log and a desktop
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
hourglass start [NAME] [-m MIN] [-t TAG]... [-P CODE] [--sub | --in REF]  # default "focus", open-ended
hourglass break [--short | --long] [-m MINUTES]   # pause what's running until the break ends
hourglass status                                  # every active timer: elapsed, remaining / OVER by
hourglass pause | resume | stop [--id ID | --name NAME]   # stop also takes --all
hourglass log [--date YYYY-MM-DD | --days N] [-P CODE]  # what ran today (or a day / range), with totals
hourglass tags
hourglass projects                                # project codes with their total time
hourglass templates [add|edit|save|rm|export]     # timer presets; start one with start -T KEY
hourglass activity [--weeks N] [-P CODE] [-t TAG] # GitHub-style heatmap of tracked time per day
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

**Two modes.** By default hourglass is a plain time tracker (**free mode**): `start` is open-ended
unless you give `-m` or set `focus_minutes`, and `break` pauses everything that's running until the
break ends (stop it, or start a timer); the break is untimed unless you give `-m`.

Set `[mode] pomodoro = true` for **pomodoro mode**: focus timers are 25 minutes, and `break` stops
the current pomodoro, pauses everything else, and picks a **short break** (5 min), or a **long
break** (15 min) after every 4 finished focus timers since the last long break (counted per local
day). The TUI shows a cycle line (`●●◐○  pomodoro 3 of 4`). `start` → `break` → `start` → … works
without separate `stop`s.

**TUI keys:** `j`/`k` select a timer · `space`/`p` pause/resume · `s` stop · `S` stop all ·
`n` new timer · `c` new child timer inside the selected one · `b` break · `t` templates (enter
starts; `a`/`e`/`d` add, edit, delete) · `T` save the selected timer as a template · a template's
quick key starts it · `a` show/hide the activity heatmap · `l` show/hide today's log (`a` and `l`
are not in the footer) · `q` quit. With several timers active, a timers panel lists them and the keys act on the selected
one. Quitting leaves timers running. When the planned time is up, the terminal bell
rings and a desktop notification appears (macOS via `osascript`: if nothing shows, allow
notifications for *Script Editor* in System Settings → Notifications).

### Activity

`hourglass activity` draws a GitHub-style grid with one cell per day for the
last year (as many weeks as fit), shaded by tracked focus time: none, under 1h, under 3h, under 5h,
5h+ (change the steps with `[activity] thresholds`). Below it come the total, active days, the
average per active day, your current and longest streak, and the best day. `-P CODE` / `-t TAG`
narrow it to one project or tag. The TUI shows the same heatmap as a panel on its main screen
(about the last 8 months, to fit the column), with the totals and streaks under it; `a` hides it.
Children count as part of their master and overlapping timers count once, as everywhere else.

### Templates

Templates are presets for timers you start often: a name, length, tags, project, and whether it's a
break or a child timer. Start one with `hourglass start -T KEY` (other options override it; `-t`
adds tags), from the TUI's `t` picker, or with its **quick key** in the TUI.

```bash
hourglass templates                                   # list them (and where each comes from)
hourglass templates add standup "daily standup" -m 15 -t meeting -P team --quick-key u
hourglass templates add review -m 25 -t code --child  # starts inside the running master
hourglass templates edit standup -m 10                # change some fields
hourglass templates save write                        # the newest timer's settings, as a template
hourglass templates rm standup
hourglass templates export > templates.toml           # as [templates.*] TOML
hourglass start -T standup
```

Templates you create live in the database. A few **defaults** can live in the config file as
`[templates.<key>]` tables (see below). They're read-only from hourglass: `edit` stores a
database copy that overrides the default, and `rm` on that copy brings the default back.

### Settings

The mode, timer lengths, the pomodoro cycle and the TUI colours are read from `~/.config/hourglass/config.toml`
(`$XDG_CONFIG_HOME/hourglass/`, or any path in `HOURGLASS_CONFIG`). Every key is optional:

```toml
[mode]
pomodoro = false          # true: the pomodoro cycle (25-min focus, short/long breaks, cycle line)

[timers]
# focus_minutes = 25      # default `start` / new-timer length; unset = open-ended (25 in pomodoro mode)
short_break_minutes = 5
long_break_minutes = 15
long_break_every = 4      # finished focus timers per long break (pomodoro mode)

[ui]
theme = "hourglass"       # or "terminal" to follow your terminal's colour scheme

[activity]
thresholds = [1, 3, 5]    # hours/day where the heatmap steps up a shade

[templates.deep]          # default templates: any number of these, all keys optional
name = "deep work"        # default: the key
minutes = 90              # omit for open-ended
tags = ["writing"]
project = "HG"
kind = "focus"            # or "break"
child = false             # true: start inside the running master, if there is one
quick_key = "d"           # one key that starts it in the TUI (not one the TUI already uses)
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

### Postgres

hourglass can also keep its data in Postgres (psycopg 3, in the `db` extra):

```bash
uv tool install --editable '.[db]'      # the hourglass command, with the driver
hourglass db info                       # backend, URL (password masked), schema, status
hourglass db init                       # create the hourglass schema and its tables (once)
hourglass --db sqlite:///$HOME/.local/share/hourglass/hourglass.db db copy --to postgresql://ben@host/work
                                        # bring your existing SQLite history across
```

Point hourglass at the database in the config file (or with `HOURGLASS_DB_URL` / `--db`, which win):

```toml
[database]
url = "postgresql://ben@host/work"   # any libpq URL; unset = the local SQLite file
schema = "hourglass"                 # Postgres: hourglass's own schema (the default)
```

Postgres is handled more carefully than SQLite, because it may be a shared database:

- **Opening never creates anything.** Until `hourglass db init` has run, commands stop with a
  message telling you to run it. After that, new migrations apply automatically, as with SQLite.
- **Everything lives in its own schema** (`[database] schema`, default `hourglass`), so
  hourglass's tables (`timers`, `tags`, …) never collide with yours in `public`. `db init` creates
  the schema, and refuses one that already holds tables that aren't hourglass's.
- **Nothing is ever dropped**, and only hourglass's own tables are created or changed.
- **No passwords in URLs if you can avoid it:** libpq's `~/.pgpass`, `PGPASSWORD` or
  `PGSERVICE` work. Any password in a URL is masked in hourglass's output.

- **`db migrate --dry-run`** prints the SQL of pending migrations without running it.
- **`db copy --to URL`** copies everything (timers, segments, tags, projects, templates) into an
  empty database, setting it up first; the source is unchanged. It works in either direction.

The tables use native types (`UUID`, `TIMESTAMPTZ`, `BOOLEAN`, `JSONB`). For other tools there's a
read-only view with one row per timer, `hourglass.timer_log` (id, name, kind, state, project_code,
parent_id, started_at, ended_at, planned_seconds, running_seconds, tags), e.g.
`SELECT project_code, sum(running_seconds) / 3600.0 FROM hourglass.timer_log GROUP BY 1`.

## Develop

```bash
uv run pytest            # the whole suite (ops/tests/); Postgres tests skip without a server
HOURGLASS_TEST_PG_URL=postgresql://… uv run --extra db pytest   # also run them, each in a throwaway schema
uv run ruff check        # lint (rules in pyproject.toml); --fix applies the safe fixes
uv run main.py doctor    # scaffold health check (toolchain, venv, vault)
```

```
app/              hourglass itself: cli.py, tui.py, service.py, repository.py, config.py, db.py,
                  templates.py, activity.py, migrations/ (SQLite; postgres/ for Postgres)
src/timer.py      the Timer model (UTC, pause/resume via segments, parent/child links)
src/libs/         reusable building blocks: db (protocol, SQLite, Postgres, migrations),
                  ux (notifications), logs
ops/tests/        pytest suite
project/vault/    Obsidian vault: docs, engineering wiki, dev-item board
.bootstrap/       project scaffolder (behind main.py); not app code
```

hourglass is packaged with hatchling: `src/timer.py` and `src/libs/` install as the top-level
`timer` and `libs` modules, next to `app/`. In the repo, `uv sync` installs the project in
editable mode, so `uv run hourglass` / `uv run -m app` import them straight from `src/`; pytest
also has `src/` on its `pythonpath`.

## Documentation

All in the Obsidian vault at `project/vault/`:

- [Overview](project/vault/docs/overview.md): what hourglass is and its features
- [CLI guide](project/vault/docs/cli.md) and [TUI guide](project/vault/docs/tui.md)
- [Architecture](project/vault/wiki/architecture.md): how it works under the hood, with diagrams
- [DB layer design](project/vault/wiki/db-layer.md): persistence decisions and the Postgres path
- Dev-item board: `project/vault/Dashboards/Dev Items.md` (open the vault in Obsidian)

## Status

Version 0.1.0. The CLI and TUI are working on SQLite, with break timers, configurable lengths and
project codes, parallel timers, templates, an activity heatmap, an opt-in pomodoro mode and a Postgres backend that can live in an existing database. That
completes cycle 2; see `project/vault/wiki/cycle-2-plan.md`. The plan is in `project/vault/wiki/cycle-2-plan.md`.

## License

MIT. See [LICENSE](LICENSE).
