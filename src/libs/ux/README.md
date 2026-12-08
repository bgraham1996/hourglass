# ux

User-facing / interaction building blocks (CLI, TUI, `rich` rendering).

- `notify.py` — `desktop_notify(title, message)`: fire-and-forget OS notification (macOS
  `osascript`, Linux `notify-send`, otherwise a no-op returning False). Stdlib only.

Add to a project with `uv run main.py add-lib ux`.
