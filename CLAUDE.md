# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## hourglass

a pomadoro like cli and tui

Python 3.13 managed with [`uv`](https://docs.astral.sh/uv/). Run from inside this directory:

```bash
uv sync             # create/refresh .venv and install deps
uv run main.py      # ongoing project commands (doctor | add-lib | container | setup)
uv run hourglass    # the hourglass CLI itself (start | break | pause | resume | stop | status | log | tags | projects | templates | activity | db | config | tui); also `uv run -m app`
uv run hourglass tui  # the live Textual TUI (app/tui.py)
uv run pytest       # run tests (Postgres ones skip without HOURGLASS_TEST_PG_URL)
uv run ruff check   # lint (rules in pyproject.toml; --fix for safe autofixes; no formatter)
HOURGLASS_TEST_PG_URL=postgresql://… uv run --extra db pytest   # + Postgres, each test in a throwaway schema
```

Packaged with hatchling: the `hourglass` script is `app.cli:main`, and `src/timer.py` and `src/libs/` are
installed top-level as `timer` and `libs`. It's installed globally with `uv tool install --editable .`
(editable, so source edits are live; reinstall after changing deps or scripts). Pytest gets `src/` from
`pythonpath`. The DB is `HOURGLASS_DB_URL` or
`~/.local/share/hourglass/hourglass.db` — point `HOURGLASS_DB_URL` at a scratch file when
experimenting so the real history isn't touched.

Settings (free vs pomodoro mode, focus/break lengths, long-break cycle, TUI theme, heatmap thresholds, templates, database URL/schema) come from `app/config.py`: `[mode]`, `[timers]`, `[ui]`, `[activity]`, `[templates.*]` and `[database]` in
`~/.config/hourglass/config.toml`, or `HOURGLASS_CONFIG`. `ops/tests/conftest.py` points
`HOURGLASS_CONFIG` at a missing file for every test, so the real config never leaks into tests.

## Layout

- `app/` — project code.
- `src/` — `timer.py` and `src/libs/`.
- `src/libs/` — reusable building blocks, imported as `libs.<domain>` (`src/` is on the pytest
  `pythonpath`). Add more with `uv run main.py add-lib <domain>`.
- `ops/tests/` — tests (pytest `testpaths`). Currently covers the `.bootstrap` scaffolder.
- `project/vault/` — the Obsidian project-management vault (dev-item board + docs/wiki/notes).
- `.bootstrap/` — scaffolder machinery kept out of the project's way (the `main.py` command
  surface dispatches into it). Not application code.

Follow the cascading conventions in `~/dev/CLAUDE.md` and `~/CLAUDE.md`.
