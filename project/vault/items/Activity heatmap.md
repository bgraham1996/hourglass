---
FileType: 🚥 Dev Item
Type: Feature
Status: Done
Priority: 🟡
Bucket: ui
Cycle: "2"
DependsOn: "[[Parallel timers]]"
StartDate: 2026-12-10
EndDate: 2026-12-10
tags: [cli, tui, stats]
---
# Summary
A GitHub-style contribution grid with one cell per day, shaded by how much time was tracked, so you can see your patterns over weeks and months at a glance.

```text
        Dec        Jan        Feb
Mon  ░ ▒ ▓ █ ░ ·  ▒ ▓ ▓ █ ...
Wed  ...
Fri  ...
     less ·░▒▓█ more     total 212h · 4.1h/day on active days · streak 9
```

# Outcome (2026-12-10)
- **Data:**
  - `TimerRepository.segments_between()` returns `SegmentRow`s (timer id, parent, kind, project, start, end) from one join.
  - `timer_ids_with_tag()` backs the tag filter.
- **`app/activity.py`** (pure):
  - `daily_totals()` counts focus only. Filters come first; a child counts when its master was filtered out (as `tracked_time` does). Spans are merged and split at **DST-aware local midnights** (`_local_midnight` uses naive `combine` then `astimezone`). A test covers a 25-hour day in London.
  - `level()` with `[activity] thresholds` (default `[1, 3, 5]` hours; must be 3 increasing numbers).
  - `calendar()`, `month_labels()`, `weeks_that_fit()`, `heatmap_lines()` / `legend()` with a glyph-and-style **palette**, `summarise()` (total, active days, average, current streak through today or yesterday, longest streak, best day) and `fmt_hours()`.
- **Palettes:** `░▒▓█` and `█` fill the whole cell, so rows merged into vertical bars. The grid uses squares instead:
  - `SAND`: four hex shades of the hourglass accent
  - `ansi_palette()`: dim plus small/large squares, for the terminal theme and the CLI
  - `PLAIN`: `·░▒▓█`, for piped output
- **Service:** `activity(weeks, project=, tag=)` returns (totals, first, today). `day_by_project(day)` gives the TUI's day breakdown.
- **CLI:** `hourglass activity [--weeks N] [-P CODE] [-t TAG]`, printed through Rich: coloured on a terminal, plain when piped.
- **TUI:** `a` opens `ActivityScreen`. It's a **ModalScreen**: a plain `Screen` leaves the app's bindings active, so `s`/`space` would have acted on timers behind it. Inside it:
  - The column is sized to the grid.
  - A cursor (`h`/`l` move a week, `j`/`k` a day) is drawn in the accent colour, reversed.
  - The day panel shows the time by project, and the summary panel the totals and streaks.
  - `a` is now in `RESERVED_KEYS`, and `l today` left the footer to keep it within 100 columns.
- **Tests:** `ops/tests/test_activity.py` (33) covers midnight and DST splits, children, overlaps and breaks, filters, levels, layout, month labels, streaks, the config, the repository and service, the CLI, and the TUI (including that main-screen keys don't act). The suite is 372. Screenshots were checked in both themes against 5 months of seeded history.

# Change (2026-12-10, later): on the main screen
Ben asked for the heatmap on the main page rather than on a separate one:
- `ActivityScreen` is gone. The heatmap is now an **activity** panel under today's log, rendered by `activity_text()` and refreshed in `sync()`.
- It shows as many weeks as fit the 76-column main column (`activity_weeks()`, about 33).
- `a` now toggles the panel, like `l` does for today, and is kept out of the footer for width.
- **Lost:** the day cursor and the per-day project split. `service.day_by_project()` is kept for a possible return.
- The CLI `hourglass activity` is unchanged.

# Development Plan
- [ ] **Data:**
  - [ ] Add a repository query `segments_between(start, end)` that returns raw segments with `timer_id`, `parent_id`, `kind` and `project_code` in **one query**. `list_between` makes one query per timer, which is too slow for a year of data.
  - [ ] Add a pure `daily_totals(segments, tz, *, project=None, tag=None) -> dict[date, timedelta]` in `app/service.py`:
    - It splits segments at local midnight.
    - It counts **top-level** focus timers only, merged as a union of intervals (the rule in [[cycle-2-plan]]).
    - Breaks are excluded by default.
- [ ] **Levels:** cells have 5 levels, 0 to 4.
  - Default thresholds are fixed hours: 0, below 1h, below 3h, below 5h, and 5h or more.
  - `[activity] thresholds = [1, 3, 5]` in the config changes them.
  - Fixed thresholds are used rather than the user's own maximum, so one huge day doesn't wash out the rest.
- [ ] **Rendering:** add one `heatmap_rows(totals, end, weeks) -> list[str]` (Rich markup) shared by the CLI and the TUI.
  - Weeks are columns and Monday to Sunday are rows. Month labels go across the top.
  - Levels use glyphs and colour, `·░▒▓█`, so the grid still reads in the **terminal theme**, where ANSI can't do shades, and without colour.
- [ ] **CLI:** `hourglass activity [--weeks N] [--project CODE] [--tag TAG]`:
  - The default is 52 weeks, or as many as fit the terminal width.
  - A summary line shows the total, the average per active day, the current streak and the longest streak.
- [ ] **TUI:** `a` opens an activity screen with the grid, the summary and arrow keys to move a cursor across days. The selected day shows its total and top projects.
- [ ] **Tests:**
  - `daily_totals`: midnight splits, nested children not double-counted, overlapping top-level timers, breaks excluded, and a DST change
  - the level thresholds
  - snapshot strings for `heatmap_rows`

# Dependencies
##### Depends on
- [[Parallel timers]] (the counting rule)
- [[Project codes]] (the project filter, optional)
##### Requires
- Nothing new: Rich and Textual are already used

# Links
##### Relevant Docs
- [[cycle-2-plan]]
##### Prerequisite for
-
