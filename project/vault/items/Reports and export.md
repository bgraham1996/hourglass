---
FileType: 🚥 Dev Item
Type: Feature
Status: Backlog
Priority: 🟡
Bucket: core
Cycle: "3"
DependsOn: "[[Edit history]]"
StartDate: 
EndDate: 
tags: [cli, stats]
---
# Summary
Get tracked time out in useful shapes: weekly or monthly totals grouped by project, tag or day, and a machine-readable export for spreadsheets, invoicing or other systems.

# Development Plan
- [ ] **Report:** `hourglass report [--week | --month | --from DATE --to DATE] [--by project|tag|day] [-P CODE] [-t TAG]`
  - A table of tracked time per group, using the same rule as `log` and `activity` (children once, overlaps once).
  - The table also shows the share of the total and the number of timers.
  - `--by day` gives one row per day.
- [ ] **Export:** `hourglass export [range] --format csv|json`
  - One row per timer, using the `timer_log` shape: id, name, kind, state, project, parent, started_at, ended_at, planned and running seconds, tags.
  - The output goes to stdout.
  - Optional `--tracked` adds each timer's share of tracked time, so the rows sum to the report's totals.
- [ ] **Week boundaries:** weeks start on Monday by default; `[report] week_starts = "sunday"` changes that.
- [ ] **Rounding:** `--round 15` rounds each group to the nearest N minutes (for billing). The default is no rounding.
- [ ] **TUI (optional):** in the activity screen, `w` toggles a "this week by project" panel.
- [ ] **Tests:**
  - groupings
  - range edges (local midnight, DST)
  - CSV escaping
  - JSON round trip
  - totals that agree with `log`

# Open questions
- What are reports for? That decides the formats, whether rounding is needed, and whether to show project names or codes.

# Dependencies
##### Depends on
- [[Edit history]] (correct data first)
- [[Project names and archiving]] (readable names)
##### Requires
- Nothing new (`csv` and `json` are in the stdlib)

# Links
##### Relevant Docs
- [[cycle-3-plan]]
##### Prerequisite for
-
