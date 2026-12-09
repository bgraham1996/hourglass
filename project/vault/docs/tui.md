---
type: doc
created: 2026-12-08
tags: [tui, usage]
---

# TUI

*The live, keyboard-driven timer view.*

```bash
hourglass                  # bare command opens the live view
hourglass tui              # same; or: tui --no-notify
```

Shows the active timer as a big countdown with its name, plan, elapsed time, `@project` and tags,
plus a progress bar against the plan. Open-ended timers count up instead.

## Look

The view is styled like a terminal dashboard (btop / lazygit): a dark `hourglass` theme
(`THEME` in `app/tui.py`), stacked **timer**, **cycle** and **today** panels with rounded
borders and their titles set into the border, a top bar (a state-coloured `hourglass` badge, the
timer's name, the date and clock), and a footer of accent-coloured key hints.

The timer panel's border, countdown and progress bar follow the timer, and the panel's
bottom-right corner says what it is (`focus · running`, `short break · paused`, `idle`, …):

| State | Colour |
|---|---|
| focus | sand (the accent) |
| break | green |
| paused | blue, dimmed digits |
| overrun | red (amber for an overrunning break) |
| idle | grey |

To use your terminal's own colour scheme instead (like lazygit), set it in the config file:

```toml
[ui]
theme = "terminal"   # default "hourglass"
```

The `terminal` theme (`TERMINAL_THEME`) maps the same roles onto the terminal's 16 ANSI colours,
using its default background and foreground: the accent is yellow, breaks green, paused blue,
overrun red, and borders bright black. Because ANSI colours can't be lightened or blended, the
CSS uses `hg-*` theme variables that both themes define, rather than `$panel-lighten-N`. In
this theme the new-timer dialog hides the view behind it instead of dimming it.

The theme can also be switched for the session from the command palette (`ctrl+p` → themes).

Under the status line, the **cycle line** shows where you are in the pomodoro cycle: `●` a
finished pomodoro, `◐` the one in progress, `○` still to go before the long break. For example,
`●●◐○  pomodoro 3 of 4` or `●●○○  2 of 4 done · on a short break`. It says *long break due* once 4
are done, and *cycle complete* during the long break, after which it starts again at `○○○○`. The
count is per local day.

Below it, the **today** panel lists the timers that ran during the current local day (the 6 most
recent, with "… N earlier" if there are more), and the day's total. The running timer's row and
the total tick live; a running row shows `09:30-now`.

## Keys

| Key | Action |
|---|---|
| `space` / `p` | Pause / resume |
| `s` | Stop the timer |
| `l` | Show / hide the Today panel |
| `b` | Take a break — stops the focus timer and starts a short or long break (see [[docs/cli\|CLI]] for the rule) |
| `n` | New timer — dialog for name, minutes (prefilled with `focus_minutes` from the config; 0 = open-ended), an optional project code and comma-separated tags; `enter` starts, `esc` cancels |
| `q` | Quit — **the timer keeps running** in the database |
| `ctrl+p` | Textual command palette (themes etc.) |

## Behaviour

- When the planned time is up, the terminal bell rings once, an in-app toast and a **desktop
  notification** (with the "Glass" sound) appear, and the countdown turns red and counts the
  overrun (`+02:03`). Paused timers show dimmed, in blue. Each timer alerts once. A focus timer's alert
  suggests `b`; a break's says *Break's over* and suggests `n`.
- Breaks show in green, and the today panel's summary line adds the day's break total.
- Turn the desktop notification off with `hourglass tui --no-notify`.
- **macOS:** notifications are posted via `osascript`, so they're attributed to *Script Editor*.
  If none show up, enable notifications for Script Editor in System Settings → Notifications.
  (Linux uses `notify-send` if installed.) Desktop alerts only fire while the TUI is open.
- The TUI and the [[docs/cli|CLI]] share the same database: it re-reads every ~2 s, so
  `hourglass pause` in another shell shows up here. Every key press is saved immediately.
- **Several active timers:** the view shows the most recently started running timer (else the
  newest paused one), and the top bar says how many others are active (`+2 more active`). Keys act
  on the timer on screen. `n` starts another timer alongside (during a break it ends the break),
  and `b` refuses during a break. Use the CLI's `--sub`/`--in` to start a child timer for now; the
  multi-timer view will add selection and a child key.
- The today panel indents child timers under their master (`└ review`), and its total counts
  tracked time, so children aren't added on top of their master.
