"""The activity heatmap: tracked time per local day, as a GitHub-style grid.

Everything here is pure (no database, no UI): `daily_totals` turns segment rows into
time per day, `level` shades a day, `calendar` lays out the weeks, `heatmap_lines`
renders Rich markup for both the CLI and the TUI, and `summarise` gives the totals and
streaks under the grid.

Counting follows `tracked_time` (app/service.py): only focus timers, children are
skipped when their master is counted, and overlapping timers count once. A span that
crosses local midnight is split between the two days.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from app.repository import SegmentRow
from timer import TimerKind

# A style per level is a (glyph, style) pair. Squares keep a gap between rows (full-height
# blocks merge into vertical bars); the plain set shades by glyph alone, for piped output.
Palette = tuple[tuple[str, str | None], ...]
PLAIN: Palette = (("·", None), ("░", None), ("▒", None), ("▓", None), ("█", None))
# Four shades of the hourglass theme's sand accent on its near-black background.
SAND: Palette = (("·", "dim"), ("■", "#3B2F1F"), ("■", "#6B4F2A"), ("■", "#A8793F"), ("■", "#E0A458"))


def ansi_palette(colour: str) -> Palette:
    """For 16-colour themes, where shades can't be computed: size and dim do the shading."""
    return (("·", "dim"), ("▪", f"dim {colour}"), ("▪", colour), ("■", f"dim {colour}"), ("■", colour))


GLYPHS = "".join(g for g, _ in PLAIN)  # level 0 (nothing) to 4
DAY_LABELS = ["Mon", "", "Wed", "", "Fri", "", "Sun"]
LABEL_WIDTH = 4  # "Mon "
CELL_WIDTH = 2   # glyph + gap


def fmt_hours(value: dt.timedelta) -> str:
    """`321h 30m`, `3h 07m`, `45m`: totals that can run to hundreds of hours."""
    minutes = int(value.total_seconds() // 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"


def _local_midnight(day: dt.date) -> dt.datetime:
    """Midnight starting `day` in the system's local time zone (DST-aware)."""
    return dt.datetime.combine(day, dt.time()).astimezone()


def daily_totals(rows: Iterable[SegmentRow], now: dt.datetime, *, project: str | None = None,
                 timer_ids: set[UUID] | None = None) -> dict[dt.date, dt.timedelta]:
    """Tracked focus time per local day.

    `project` / `timer_ids` (e.g. the timers with a tag) narrow it down first; a child
    then counts when its master was filtered out, as with `tracked_time`.
    """
    rows = [r for r in rows if r.kind is TimerKind.FOCUS
            and (project is None or r.project == project)
            and (timer_ids is None or r.timer_id in timer_ids)]
    counted = {r.timer_id for r in rows}
    spans = sorted((r.started_at, r.ended_at or now) for r in rows if r.parent_id not in counted)

    merged: list[list[dt.datetime]] = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])

    totals: dict[dt.date, dt.timedelta] = {}
    for start, end in merged:
        while start < end:
            day = start.astimezone().date()
            cut = min(end, _local_midnight(day + dt.timedelta(days=1)))
            totals[day] = totals.get(day, dt.timedelta()) + (cut - start)
            start = cut
    return totals


def level(total: dt.timedelta | None, thresholds: tuple[float, ...] = (1, 3, 5)) -> int:
    """0 for nothing, then 1-4 by `thresholds` (hours): below [0] is 1, … , at or above [2] is 4."""
    if not total or total <= dt.timedelta():
        return 0
    hours = total.total_seconds() / 3600
    return 1 + sum(hours >= t for t in thresholds)


def calendar(end: dt.date, weeks: int) -> list[list[dt.date | None]]:
    """7 rows (Mon..Sun) by `weeks` columns ending with the week holding `end`; days after
    `end` are None."""
    first = end - dt.timedelta(days=end.weekday()) - dt.timedelta(weeks=weeks - 1)
    grid = []
    for weekday in range(7):
        row = []
        for week in range(weeks):
            day = first + dt.timedelta(weeks=week, days=weekday)
            row.append(day if day <= end else None)
        grid.append(row)
    return grid


def weeks_that_fit(width: int, most: int = 52) -> int:
    return max(4, min(most, (width - LABEL_WIDTH) // CELL_WIDTH))


def month_labels(grid: list[list[dt.date | None]]) -> str:
    """The header: a month's name over the first week that starts in it."""
    # A couple of spare columns so the newest month's name fits over the last week.
    line = [" "] * (LABEL_WIDTH + CELL_WIDTH * len(grid[0]) + 2)
    last_month, last_end = None, -1
    for week, monday in enumerate(grid[0]):
        if monday is None:
            continue
        if monday.month != last_month:
            col = LABEL_WIDTH + CELL_WIDTH * week
            name = monday.strftime("%b")
            if col > last_end and col + len(name) <= len(line):
                line[col:col + len(name)] = name
                last_end = col + len(name)
            last_month = monday.month
    return "".join(line).rstrip()


def _cell(palette: Palette, lvl: int, extra: str = "") -> str:
    glyph, style = palette[lvl]
    style = f"{style or ''} {extra}".strip()
    return f"[{style}]{glyph}[/]" if style else glyph


def heatmap_lines(totals: dict[dt.date, dt.timedelta], end: dt.date, weeks: int,
                  thresholds: tuple[float, ...] = (1, 3, 5), *, palette: Palette = PLAIN,
                  cursor: dt.date | None = None, cursor_style: str = "reverse") -> list[str]:
    """The grid as Rich markup lines: month header, then Mon..Sun rows.

    `palette` gives each level's glyph and style. The `cursor` day is drawn with
    `cursor_style` instead (its glyph still shows the level).
    """
    grid = calendar(end, weeks)
    lines = [f"[dim]{month_labels(grid)}[/dim]"]
    for weekday, row in enumerate(grid):
        cells = []
        for day in row:
            if day is None:
                cells.append(" ")
                continue
            lvl = level(totals.get(day), thresholds)
            if day == cursor:
                cells.append(f"[{cursor_style}]{palette[lvl][0]}[/]")
            else:
                cells.append(_cell(palette, lvl))
        lines.append(f"[dim]{DAY_LABELS[weekday]:<{LABEL_WIDTH}}[/dim]" + " ".join(cells))
    return lines


def legend(palette: Palette = PLAIN, thresholds: tuple[float, ...] = (1, 3, 5)) -> str:
    """`less · ▪ ▪ ■ ■ more   0 · <1h · <3h · <5h · 5h+`"""
    cells = " ".join(_cell(palette, i) for i in range(5))
    a, b, c = (f"{t:g}h" for t in thresholds)
    return (f"[dim]less[/dim] {cells} [dim]more[/dim]   "
            + "  ".join(f"{_cell(palette, i)} [dim]{label}[/dim]"
                        for i, label in enumerate(["none", f"<{a}", f"<{b}", f"<{c}", f"{c}+"])))


@dataclass(frozen=True)
class Summary:
    total: dt.timedelta
    active_days: int
    average: dt.timedelta       # per active day
    current_streak: int         # days with time up to today (or yesterday, if today is empty so far)
    longest_streak: int
    best_day: dt.date | None
    best_total: dt.timedelta


def summarise(totals: dict[dt.date, dt.timedelta], first: dt.date, end: dt.date) -> Summary:
    """Totals and streaks over the days `first`..`end` (inclusive)."""
    days = [first + dt.timedelta(days=i) for i in range((end - first).days + 1)]
    active = [d for d in days if totals.get(d, dt.timedelta()) > dt.timedelta()]
    total = sum((totals[d] for d in active), dt.timedelta())
    longest = run = 0
    for d in days:
        run = run + 1 if d in active else 0
        longest = max(longest, run)
    current = 0
    day = end if end in active else end - dt.timedelta(days=1)
    while day >= first and day in active:
        current += 1
        day -= dt.timedelta(days=1)
    best = max(active, key=lambda d: totals[d]) if active else None
    return Summary(total=total, active_days=len(active),
                   average=total / len(active) if active else dt.timedelta(),
                   current_streak=current, longest_streak=longest,
                   best_day=best, best_total=totals[best] if best else dt.timedelta())
