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

Shows the selected timer as a big countdown with its name, plan, elapsed time, `@project` and tags,
plus a progress bar against the plan. Open-ended timers count up instead. When more than one timer
is active, a **timers** panel lists them all (children indented under their master), and `j`/`k`
choose which one the countdown shows and the keys act on.

## Look

The view is styled like a terminal dashboard (btop / lazygit): a dark `hourglass` theme
(`THEME` in `app/tui.py`), stacked **timer**, **timers**, **cycle**, **today** and **activity** panels with rounded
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

In **pomodoro mode** only (`[mode] pomodoro = true`), the **cycle** panel shows where you are in the pomodoro cycle: `●` a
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
| `j` / `k` (or `↓` / `↑`) | Move the selection in the timers panel (shown when 2+ timers are active) |
| `space` / `p` | Pause / resume the selected timer. A master's children pause and resume with it |
| `s` | Stop the selected timer (a master stops its children too) |
| `S` | Stop every active timer (not in the footer, to save space) |
| `c` | New **child** timer inside the selected master (or the selected child's master); the dialog says which. A blank project means the master's. Hidden when nothing can hold a child; warns if the master is paused |
| `a` | Show / hide the **activity** heatmap panel (below; not in the footer, to save space) |
| `l` | Show / hide the Today panel (not in the footer, to save space) |
| `t` | **Templates** picker: `enter` starts the highlighted template, `a` adds one, `e` edits it (a config default gets a database override), `d` deletes it (database templates only), `esc` closes |
| `T` | Save the selected timer as a template (a dialog asks for its key; not in the footer) |
| a template's quick key | Starts that template (main screen only; dialogs get the key as typing) |
| `b` | Take a break — running timers pause until it ends. Free mode: an untimed break. Pomodoro mode: stops the current pomodoro and starts a short or long break (see [[docs/cli\|CLI]] for the rules) |
| `n` | New top-level timer, alongside any others — dialog for name, minutes (prefilled with the default plan: `focus_minutes`, or 0 = open-ended in free mode, 25 in pomodoro mode), an optional project code and comma-separated tags; `enter` starts, `esc` cancels. The new timer is selected |
| `q` | Quit — **timers keep running** in the database |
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
- **Several active timers:** the **timers** panel (between the timer and cycle panels) has one
  row per timer: a `▌` cursor on the selected row, a state glyph (`▶` running, `‖` paused, `!`
  overrun, coloured like the timer panel), the name (`└ ` for a child), remaining time (elapsed
  for open-ended, `+mm:ss` when over), a mini progress bar and the `@project`. With one timer or
  none the panel is hidden. The top bar names the selected timer and how many others are active.
- **Selection:** it survives the 2-second re-read. If the selected timer goes away (stopped here
  or from the CLI), the selection moves to the most recently started running timer. Timers started
  elsewhere don't steal it; a timer started here is selected.
- **Alerts fire for every active timer**, not just the selected one. `n` starts another timer
  alongside (during a break it ends the break), and `b` refuses during a break.
- The today panel indents child timers under their master (`└ review`), and its total counts
  tracked time, so children aren't added on top of their master.

## Activity panel

The last panel on the main screen is a GitHub-style heatmap: one cell per day, Mon–Sun down the
side, for as many weeks as fit the column (about 33, roughly 8 months; `hourglass activity` in the
CLI shows up to a year). Each day is shaded by tracked focus time — none, under 1h, under 3h, under
5h, 5h+ (`[activity] thresholds` in the config). The **hourglass** theme uses four shades of its sand
colour; the **terminal** theme, which only has the 16 ANSI colours, shades with dim and small/large
squares.

Under the grid: the legend, then the total, active days and average per active day, then the
current and longest streak and the best day. The panel's corner shows the date range. It refreshes
with the rest of the view every ~2 s, so today's cell fills in as you work. `a` hides or shows it
(handy on a short terminal; the screen scrolls if the panels don't all fit).

