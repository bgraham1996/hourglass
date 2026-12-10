"""The activity heatmap: daily totals, levels, layout, streaks, CLI and TUI."""

from __future__ import annotations

import asyncio
import datetime as dt
import io
import time
import uuid

import pytest
from textual.content import Content
from textual.widgets import Static

from app.activity import (
    GLYPHS,
    PLAIN,
    SAND,
    ansi_palette,
    calendar,
    daily_totals,
    fmt_hours,
    heatmap_lines,
    legend,
    level,
    month_labels,
    summarise,
    weeks_that_fit,
)
from app.cli import main
from app.config import ConfigError, Settings, parse_settings
from app.db import open_database
from app.repository import SegmentRow, TimerRepository
from app.service import TimerService
from app.tui import HourglassApp, activity_text, activity_weeks
from timer import Segment, Timer, TimerKind, TimerState

H = dt.timedelta(hours=1)


def plain(markup: str) -> str:
    return Content.from_markup(markup).plain


@pytest.fixture
def tz(monkeypatch):
    """Set the local time zone for a test (default UTC)."""
    def _set(name: str = "UTC") -> None:
        monkeypatch.setenv("TZ", name)
        time.tzset()

    _set()
    yield _set
    monkeypatch.undo()
    time.tzset()


def utc(*args) -> dt.datetime:
    return dt.datetime(*args, tzinfo=dt.UTC)


def row(start, end, *, kind=TimerKind.FOCUS, project=None, parent=None, tid=None) -> SegmentRow:
    return SegmentRow(tid or uuid.uuid4(), parent, kind, project, start, end)


NOW = utc(2026, 12, 10, 12)


# ---------------------------------------------------------------- daily totals

def test_daily_totals_splits_at_local_midnight(tz):
    totals = daily_totals([row(utc(2026, 12, 8, 22), utc(2026, 12, 9, 2))], NOW)
    assert totals == {dt.date(2026, 12, 8): 2 * H, dt.date(2026, 12, 9): 2 * H}
    tz("America/New_York")  # UTC-5: the same span is all on the 8th
    assert daily_totals([row(utc(2026, 12, 8, 22), utc(2026, 12, 9, 2))], NOW) == {
        dt.date(2026, 12, 8): 4 * H}


def test_daily_totals_across_a_clock_change(tz):
    tz("Europe/London")
    # 25 Oct 2026 is 25 hours long in London (BST ends). All of it is one local day.
    whole_day = row(utc(2026, 10, 24, 23), utc(2026, 10, 25, 23) + H)
    assert daily_totals([whole_day], NOW) == {dt.date(2026, 10, 25): 25 * H}
    # Clocks go forward on 29 Mar: 23:00 GMT on the 28th to 03:00 UTC (04:00 BST) on the 29th.
    spring = row(utc(2026, 3, 28, 23), utc(2026, 3, 29, 3))
    assert daily_totals([spring], NOW) == {dt.date(2026, 3, 28): H, dt.date(2026, 3, 29): 3 * H}


def test_children_overlaps_and_breaks(tz):
    day = dt.date(2026, 12, 8)
    master = uuid.uuid4()
    rows = [
        row(utc(2026, 12, 8, 9), utc(2026, 12, 8, 11), tid=master, project="HG"),
        row(utc(2026, 12, 8, 9, 30), utc(2026, 12, 8, 10), parent=master, project="ops"),
        row(utc(2026, 12, 8, 10, 30), utc(2026, 12, 8, 12)),            # overlaps the master
        row(utc(2026, 12, 8, 12), utc(2026, 12, 8, 13), kind=TimerKind.SHORT_BREAK),
    ]
    assert daily_totals(rows, NOW) == {day: 3 * H}
    assert daily_totals(rows, NOW, project="HG") == {day: 2 * H}
    # the child counts on its own when its master is filtered out
    assert daily_totals(rows, NOW, project="ops") == {day: H / 2}
    assert daily_totals(rows, NOW, timer_ids={rows[2].timer_id}) == {day: 1.5 * H}


def test_open_segment_counts_to_now(tz):
    assert daily_totals([row(utc(2026, 12, 10, 9), None)], NOW) == {dt.date(2026, 12, 10): 3 * H}


@pytest.mark.parametrize("hours, expected", [
    (0, 0), (0.1, 1), (0.99, 1), (1, 2), (2.9, 2), (3, 3), (4.9, 3), (5, 4), (12, 4)])
def test_level(hours, expected):
    assert level(dt.timedelta(hours=hours)) == expected
    assert level(None) == 0


def test_level_with_custom_thresholds():
    assert level(dt.timedelta(hours=1), (0.5, 1, 2)) == 3


# ---------------------------------------------------------------- layout

def test_calendar_shape():
    end = dt.date(2026, 12, 10)  # a Thursday
    grid = calendar(end, 3)
    assert len(grid) == 7 and all(len(r) == 3 for r in grid)
    assert grid[0][0] == dt.date(2026, 11, 23) and grid[0][0].weekday() == 0
    assert grid[3][2] == end and grid[4][2] is None and grid[6][2] is None


def test_weeks_that_fit():
    assert weeks_that_fit(100) == 48 and weeks_that_fit(400) == 52 and weeks_that_fit(10) == 4


def test_month_labels_sit_over_each_months_first_week():
    grid = calendar(dt.date(2026, 12, 10), 8)  # Mondays from 19 Oct
    labels = month_labels(grid)
    assert labels.startswith("    Oct")
    assert labels.index("Nov") == 4 + 2 * 2   # week of Mon 2 Nov
    assert labels.index("Dec") == 4 + 2 * 7   # Mon 7 Dec (the week of Mon 30 Nov is a Nov week)


def test_heatmap_lines_plain_and_cursor():
    end = dt.date(2026, 12, 10)
    totals = {end: 6 * H, end - dt.timedelta(days=1): 2 * H}
    lines = heatmap_lines(totals, end, 2, cursor=end, cursor_style="b")
    assert len(lines) == 8
    wed, thu, fri = plain(lines[3]), plain(lines[4]), plain(lines[5])
    assert wed == "Wed · ▒" and thu == "    · █" and fri == "Fri ·  "
    assert "[b]█[/]" in lines[4]
    assert plain(legend(PLAIN)).startswith("less · ░ ▒ ▓ █ more")


def test_palettes_have_five_levels():
    for palette in (PLAIN, SAND, ansi_palette("yellow")):
        assert len(palette) == 5
    assert GLYPHS == "·░▒▓█"


def test_fmt_hours():
    assert fmt_hours(dt.timedelta(minutes=45)) == "45m"
    assert fmt_hours(dt.timedelta(hours=321, minutes=30)) == "321h 30m"
    assert fmt_hours(dt.timedelta(hours=3, minutes=7, seconds=59)) == "3h 07m"


# ---------------------------------------------------------------- summary

def test_summarise_streaks():
    first, end = dt.date(2026, 12, 1), dt.date(2026, 12, 10)
    on = [1, 2, 3, 5, 6, 9]  # days of the month with time; the 10th (today) has none yet
    totals = {dt.date(2026, 12, d): d * H for d in on}
    s = summarise(totals, first, end)
    assert (s.active_days, s.longest_streak, s.current_streak) == (6, 3, 1)  # streak runs to yesterday
    assert s.total == 26 * H and s.best_day == dt.date(2026, 12, 9) and s.best_total == 9 * H
    totals[end] = H
    assert summarise(totals, first, end).current_streak == 2
    empty = summarise({}, first, end)
    assert (empty.active_days, empty.average, empty.best_day) == (0, dt.timedelta(), None)


# ---------------------------------------------------------------- config

def test_thresholds_setting():
    assert Settings().thresholds == (1, 3, 5)
    s = parse_settings({"activity": {"thresholds": [0.5, 2, 4]}})
    assert s.thresholds == (0.5, 2, 4)
    import tomllib
    assert parse_settings(tomllib.loads(s.to_toml())) == s


@pytest.mark.parametrize("value", [[1, 2], [3, 2, 1], [0, 1, 2], "1,3,5", [1, True, 3], [1, 1, 2]])
def test_bad_thresholds(value):
    with pytest.raises(ConfigError, match="3 increasing numbers"):
        parse_settings({"activity": {"thresholds": value}})


# ---------------------------------------------------------------- repository and service

class FakeClock:
    def __init__(self, now: dt.datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> dt.datetime:
        return self.now


@pytest.fixture
def svc(tz):
    db = open_database("sqlite://")
    yield TimerService(TimerRepository(db, clock=FakeClock()))
    db.close()


def done(repo, start, hours, **kw) -> Timer:
    t = Timer(state=TimerState.DONE, segments=[Segment(start, start + hours * H)],
              ended_at=start + hours * H, clock=repo.clock, **kw)
    repo.save(t)
    return t


def test_segments_between_and_tags(svc):
    repo = svc.repo
    a = done(repo, utc(2026, 12, 8, 9), 2, name="a", project="HG", tags=["deep"])
    done(repo, utc(2026, 11, 1, 9), 1, name="old")
    rows = repo.segments_between(utc(2026, 12, 1), utc(2026, 12, 11))
    assert [(r.timer_id, r.project, r.kind) for r in rows] == [(a.id, "HG", TimerKind.FOCUS)]
    assert repo.timer_ids_with_tag("deep") == {a.id} and repo.timer_ids_with_tag("none") == set()


def test_service_activity_window_and_filters(svc):
    repo = svc.repo
    done(repo, utc(2026, 12, 8, 9), 2, name="a", project="HG", tags=["deep"])
    done(repo, utc(2026, 12, 9, 9), 1, name="b", project="ops")
    done(repo, utc(2026, 11, 1, 9), 5, name="before the window")
    totals, first, end = svc.activity(2)
    assert (first, end) == (dt.date(2026, 11, 30), dt.date(2026, 12, 10))
    assert totals == {dt.date(2026, 12, 8): 2 * H, dt.date(2026, 12, 9): H}
    assert svc.activity(2, project="ops")[0] == {dt.date(2026, 12, 9): H}
    assert svc.activity(2, tag="deep")[0] == {dt.date(2026, 12, 8): 2 * H}


def test_day_by_project(svc):
    repo = svc.repo
    m = done(repo, utc(2026, 12, 8, 9), 3, name="session", project="HG")
    done(repo, utc(2026, 12, 8, 10), 1, name="child", project="ops", parent_id=m.id)
    done(repo, utc(2026, 12, 8, 14), 0.5, name="loose")
    done(repo, utc(2026, 12, 8, 15), 1, name="break", kind=TimerKind.SHORT_BREAK)
    assert svc.day_by_project(dt.date(2026, 12, 8)) == [("HG", 3 * H), ("ops", H), (None, H / 2)]


# ---------------------------------------------------------------- CLI

def test_cli_activity(tmp_path, tz):
    url = f"sqlite:///{tmp_path / 'a.db'}"
    clock = FakeClock()

    def run(*argv):
        out = io.StringIO()
        code = main(["--db", url, *argv], clock=clock, out=out, err=io.StringIO())
        return code, out.getvalue()

    code, out = run("activity", "--weeks", "4")
    assert code == 0 and "0m tracked in 4 weeks · 0 active days" in out
    db = open_database(url)
    done(TimerRepository(db, clock=clock), utc(2026, 12, 8, 9), 6, name="a", project="HG")
    db.close()
    out = run("activity", "--weeks", "4")[1]
    lines = out.splitlines()
    assert lines[0] == "activity  16 Nov 2026 → 10 Dec 2026"
    assert lines[3] == "    · · · █"                       # Tue 8 Dec, 6h: the top level
    assert "6h 00m tracked in 4 weeks · 1 active day · 6h 00m per active day" in out
    assert "best day Tue 08 Dec 2026 (6h 00m)" in out
    assert "activity @ops" in run("activity", "--weeks", "4", "-P", "ops")[1]


# ---------------------------------------------------------------- TUI

def test_activity_weeks_fit_the_panel():
    assert activity_weeks(72) == 33          # the main column: 76 minus border and padding
    assert activity_weeks(400) == 52 and activity_weeks(10) == 4


def test_activity_text_helper():
    end = dt.date(2026, 12, 10)
    totals = {end - dt.timedelta(days=1): 2 * H, end - dt.timedelta(days=2): 6 * H}
    text = plain(activity_text(totals, dt.date(2026, 11, 16), end, 4, (1, 3, 5), PLAIN))
    lines = text.splitlines()
    assert len(lines) == 8 + 2 + 2                 # months + 7 days, gap + legend, 2 summary lines
    assert lines[8] == "" and lines[9].startswith("less · ░ ▒ ▓ █ more")
    assert lines[10].startswith("8h 00m in 4 weeks") and "2 active days" in lines[10]
    assert lines[11].startswith("streak 2 days") and "best 08 Dec (6h 00m)" in lines[11]
    empty = plain(activity_text({}, dt.date(2026, 11, 16), end, 4, (1, 3, 5), PLAIN))
    assert empty.splitlines()[-1].startswith("0m in 4 weeks")


def test_tui_activity_panel_on_the_main_screen(svc):
    repo = svc.repo
    done(repo, utc(2026, 12, 8, 9), 6, name="a", project="HG")
    running = svc.start("still going")

    async def scenario(app, pilot):
        panel = app.query_one("#activity", Static)
        assert panel.display and app.screen is app.screen_stack[0]   # no separate page
        text = plain(panel.content)
        assert "Mon" in text and "█" not in text                     # squares, not shade blocks
        assert "6h 00m in 33 weeks" in text and "1 active day" in text
        assert panel.border_subtitle.endswith("10 Dec 2026")
        await pilot.press("a")                                       # hide it…
        assert not panel.display
        await pilot.press("a")                                       # …and back
        assert panel.display
        await pilot.press("space")                                   # timer keys still work
        assert repo.get(running.id).state is TimerState.PAUSED

    async def runner():
        app = HourglassApp(svc, notifier=None)
        async with app.run_test(size=(110, 50)) as pilot:
            await pilot.pause()
            app.sync()                                               # layout known: real width
            await scenario(app, pilot)

    asyncio.run(runner())
