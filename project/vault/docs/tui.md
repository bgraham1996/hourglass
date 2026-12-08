---
type: doc
created: 2026-12-08
tags: [tui, usage]
---

# TUI

*The live, keyboard-driven timer view.*

```bash
uv run -m app tui              # or: tui --no-notify
```

Shows the active timer as a big countdown with its name, state, plan, elapsed time and tags,
plus a progress bar against the plan. Open-ended timers count up instead.

## Keys

| Key | Action |
|---|---|
| `space` / `p` | Pause / resume |
| `s` | Stop the timer |
| `n` | New timer — dialog for name, minutes (0 = open-ended) and comma-separated tags; `enter` starts, `esc` cancels |
| `q` | Quit — **the timer keeps running** in the database |
| `ctrl+p` | Textual command palette (themes etc.) |

## Behaviour

- When the planned time is up, the terminal bell rings once, an in-app toast and a **desktop
  notification** (with the "Glass" sound) appear, and the countdown turns red and counts the
  overrun (`+02:03`). Paused timers show dimmed. Each timer alerts once.
- Turn the desktop notification off with `uv run -m app tui --no-notify`.
- **macOS:** notifications are posted via `osascript`, so they're attributed to *Script Editor*.
  If none show up, enable notifications for Script Editor in System Settings → Notifications.
  (Linux uses `notify-send` if installed.) Desktop alerts only fire while the TUI is open.
- The TUI and the [[docs/cli|CLI]] share the same database: it re-reads every ~2 s, so
  `uv run -m app pause` in another shell shows up here. Every key press is saved immediately.
- Only one timer can be active; `n` refuses while one is running or paused.
