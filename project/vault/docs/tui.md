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

Below it, the **Today** panel lists the timers that ran during the current local day (the 6 most
recent, with "… N earlier" if there are more), and the day's total. The running timer's row and
the total tick live; a running row shows `09:30-now`.

## Keys

| Key | Action |
|---|---|
| `space` / `p` | Pause / resume |
| `s` | Stop the timer |
| `l` | Show / hide the Today panel |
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
