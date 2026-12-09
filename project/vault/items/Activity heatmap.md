---
FileType: 🚥 Dev Item
Type: Feature
Status: Planned
Priority: 🟡
Bucket: ui
Cycle: "2"
DependsOn: "[[Parallel timers]]"
StartDate: 
EndDate: 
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
