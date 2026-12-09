"""Tests for the Textual TUI (app/tui.py), driven headlessly with Textual's pilot.

Time is a FakeClock shared by the service and the timers, so tests advance time
explicitly and call `refresh_view()` / `sync()` instead of waiting on intervals.
"""

from __future__ import annotations

import asyncio
import datetime as dt

import pytest
from textual.content import Content
from textual.widgets import Digits, ProgressBar, Static


def plain(markup: str) -> str:
    """What a user actually sees for a markup string (tags applied, escapes removed)."""
    return Content.from_markup(str(markup)).plain

from app.db import open_database
from app.repository import TimerRepository
from app.service import TimerService
from app.tui import HourglassApp, NewTimerScreen, countdown_text
from timer import Timer, TimerKind, TimerState

T0 = dt.datetime(2026, 12, 8, 9, 0, tzinfo=dt.UTC)


class FakeClock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> dt.datetime:
        return self.now

    def advance(self, **kw) -> None:
        self.now += dt.timedelta(**kw)


class RecordingApp(HourglassApp):
    """HourglassApp that records bells and notifications instead of emitting them.

    Always pass a recording notifier: the default would post real OS notifications.
    """

    def __init__(self, service: TimerService, notifier=None) -> None:
        self.desktop: list[tuple[str, str]] = []
        super().__init__(service, notifier=notifier or (lambda t, m: self.desktop.append((t, m))))
        self.bells = 0
        self.notes: list[tuple[str, str]] = []

    def bell(self) -> None:
        self.bells += 1

    def notify(self, message, *, severity="information", **kw) -> None:
        self.notes.append((severity, message))


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def svc(clock):
    db = open_database("sqlite://")
    yield TimerService(TimerRepository(db, clock=clock))
    db.close()


def drive(app: HourglassApp, scenario) -> None:
    async def runner() -> None:
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            await scenario(app, pilot)

    asyncio.run(runner())


def digits(app) -> str:
    return app.query_one("#countdown", Digits).value


def status(app) -> str:
    return plain(app.query_one("#status", Static).content)


# ---------------------------------------------------------------- pure helpers

def test_countdown_text(clock):
    assert countdown_text(None) == "--:--"
    t = Timer(planned_duration=dt.timedelta(minutes=25), clock=clock)
    t.start()
    assert countdown_text(t) == "25:00"
    clock.advance(seconds=0.4)
    assert countdown_text(t) == "25:00"  # rounds remaining up, like a real countdown
    clock.advance(minutes=30)
    assert countdown_text(t) == "+05:00"
    open_ended = Timer(clock=clock)
    open_ended.start()
    clock.advance(minutes=3)
    assert countdown_text(open_ended) == "03:00"


# ---------------------------------------------------------------- app flows

def test_idle_screen(svc):
    async def scenario(app, pilot):
        assert digits(app) == "--:--"
        assert "No active timer" in status(app)
        assert not app.query_one("#progress", ProgressBar).display
        await pilot.press("space")
        assert app.notes and app.notes[-1][0] == "warning"

    drive(RecordingApp(svc), scenario)


def test_new_timer_dialog_starts_and_persists(svc):
    async def scenario(app, pilot):
        await pilot.press("n")
        assert isinstance(app.screen, NewTimerScreen)
        app.screen.query_one("#name").value = "write"
        app.screen.query_one("#minutes").value = "50"
        app.screen.query_one("#tags").value = "work, deep"
        await pilot.press("enter")
        await pilot.pause()
        assert not isinstance(app.screen, NewTimerScreen)
        assert digits(app) == "50:00"
        assert "write" in status(app) and "#deep #work" in status(app)  # as stored: sorted
        assert app.query_one("#progress", ProgressBar).display

    drive(RecordingApp(svc), scenario)
    current = svc.current()
    assert current.name == "write" and current.tags == ["deep", "work"]
    assert current.planned_duration == dt.timedelta(minutes=50)


def test_view_keeps_updating_while_dialog_is_open(svc, clock):
    """The ticking view and DB re-sync keep working while the new-timer dialog is up."""
    async def scenario(app, pilot):
        await pilot.press("n")
        assert isinstance(app.screen, NewTimerScreen)
        await pilot.pause(0.6)  # let real tick intervals fire with the modal up
        app.refresh_view()
        app.sync()
        svc.start("from cli", minutes=5)  # another shell starts a timer meanwhile
        app.sync()
        assert digits(app) == "05:00"
        assert isinstance(app.screen, NewTimerScreen)

    drive(RecordingApp(svc), scenario)


def test_dialog_cancel_and_bad_minutes(svc):
    async def scenario(app, pilot):
        await pilot.press("n")
        app.screen.query_one("#minutes").value = "-3"
        await pilot.press("enter")
        assert isinstance(app.screen, NewTimerScreen)  # rejected, still open
        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, NewTimerScreen)

    drive(RecordingApp(svc), scenario)
    assert svc.current() is None


def test_pause_resume_stop_and_alert(svc, clock):
    svc.start("focus", minutes=25)

    async def scenario(app, pilot):
        clock.advance(minutes=10)
        app.refresh_view()
        assert digits(app) == "15:00"

        await pilot.press("space")
        assert svc.current().state is TimerState.PAUSED
        assert app.query_one("#main").has_class("paused")
        clock.advance(minutes=60)  # paused: no change
        app.refresh_view()
        assert digits(app) == "15:00"

        await pilot.press("p")
        assert svc.current().state is TimerState.RUNNING

        clock.advance(minutes=16)
        app.refresh_view()
        app.refresh_view()  # alert must fire only once
        assert digits(app) == "+01:00"
        assert app.query_one("#main").has_class("overrun")
        assert app.bells == 1
        assert any("Time's up" in msg for _, msg in app.notes)
        assert app.desktop == [("hourglass — time's up", "focus (25:00) is done")]

        await pilot.press("s")
        assert digits(app) == "--:--"

    drive(RecordingApp(svc), scenario)
    assert svc.current() is None


def test_new_while_active_runs_both(svc, clock):
    busy = svc.start("busy")
    clock.advance(minutes=1)

    async def scenario(app, pilot):
        await pilot.press("n")
        assert isinstance(app.screen, NewTimerScreen)
        app.screen.query_one("#name").value = "second"
        await pilot.press("enter")
        await pilot.pause()
        assert "second" in status(app)
        assert "+1 more active" in plain(app.query_one("#topstate", Static).content)

    drive(RecordingApp(svc), scenario)
    assert svc.repo.get(busy.id).state is TimerState.RUNNING


def test_sync_picks_up_changes_made_elsewhere(svc, clock):
    async def scenario(app, pilot):
        assert digits(app) == "--:--"
        svc.start("from cli", minutes=5)  # e.g. `uv run -m app start` in another shell
        app.sync()
        assert digits(app) == "05:00"
        svc.stop()
        app.sync()
        assert digits(app) == "--:--"

    drive(RecordingApp(svc), scenario)


def test_failing_notifier_does_not_crash(svc, clock):
    svc.start("x", minutes=1)

    def broken(title, message):
        raise RuntimeError("no notification centre")

    async def scenario(app, pilot):
        clock.advance(minutes=2)
        app.refresh_view()
        assert app.bells == 1 and digits(app) == "+01:00"

    drive(RecordingApp(svc, notifier=broken), scenario)


def test_desktop_notifications_can_be_disabled(svc, clock):
    svc.start("x", minutes=1)
    app = HourglassApp(svc, notifier=None)
    app.bell = lambda: None

    async def scenario(app, pilot):
        clock.advance(minutes=2)
        app.refresh_view()  # must not try to notify
        assert digits(app) == "+01:00"

    drive(app, scenario)


def test_cli_no_notify_flag():
    from app.cli import build_parser

    assert build_parser().parse_args(["tui", "--no-notify"]).no_notify is True
    assert build_parser().parse_args(["tui"]).no_notify is False


def test_quit_leaves_timer_running(svc):
    svc.start("keep going")

    async def scenario(app, pilot):
        await pilot.press("q")

    drive(RecordingApp(svc), scenario)
    assert svc.current().state is TimerState.RUNNING


# ---------------------------------------------------------------- today panel

@pytest.fixture
def utc_local_time(monkeypatch):
    """Local time = UTC so day boundaries and HH:MM are deterministic."""
    import time

    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def today(app) -> str:
    return plain(app.query_one("#today", Static).content)


def test_today_text_helper(clock):
    from app.tui import today_text

    assert "nothing logged yet" in plain(today_text([]))
    timers = []
    for i in range(8):
        t = Timer(name=f"t{i}", clock=clock)
        t.start(); clock.advance(minutes=10); t.stop()
        timers.append(t)
    text = plain(today_text(timers, rows=6))
    assert "8 timers" in text and "total 1:20:00" in text
    assert "… 2 earlier" in text
    assert "t0" not in text and "t1" not in text and "t7" in text


def test_today_panel_lists_and_totals_today_only(svc, clock, utc_local_time):
    clock.now = T0 - dt.timedelta(days=1)
    svc.start("yesterday"); clock.advance(minutes=25); svc.stop()
    clock.now = T0
    svc.start("first", tags=["work"]); clock.advance(minutes=25); svc.stop()
    clock.advance(minutes=5)
    svc.start("second")

    async def scenario(app, pilot):
        clock.advance(minutes=10)
        app.refresh_view()
        text = today(app)
        assert "2 timers" in text and "total 35:00" in text
        assert "09:00-09:25     25:00  first  #work" in text
        assert "09:30-now       10:00  second  [running]" in text
        assert "yesterday" not in text

        clock.advance(minutes=5)  # running timer ticks in the panel without a DB re-read
        app.refresh_view()
        assert "total 40:00" in today(app)

        await pilot.press("s")  # stopping reloads the panel immediately
        assert "09:30-09:45     15:00  second" in today(app)
        assert "[running]" not in today(app)

    drive(RecordingApp(svc), scenario)


def test_today_panel_updates_after_start_and_toggle_key(svc, clock, utc_local_time):
    async def scenario(app, pilot):
        assert "nothing logged yet" in today(app)
        await pilot.press("n")
        await pilot.press("enter")
        await pilot.pause()
        assert "1 timer " in today(app) and "focus  [running]" in today(app)

        panel = app.query_one("#today", Static)
        await pilot.press("l")
        assert not panel.display
        await pilot.press("l")
        assert panel.display

    drive(RecordingApp(svc), scenario)


def test_markup_in_names_is_shown_literally(svc, clock, utc_local_time):
    svc.start("fix [bold]parser[/bold]", tags=["[x]"])

    async def scenario(app, pilot):
        assert "fix [bold]parser[/bold]" in status(app)
        assert "fix [bold]parser[/bold]" in today(app)
        assert "#[x]" in today(app)

    drive(RecordingApp(svc), scenario)


# ------------------------------------------------------------------ look

def test_mode_text():
    from app.tui import mode_text

    assert mode_text(None) == "idle"
    t = Timer(name="x", planned_duration=dt.timedelta(minutes=1))
    t.start()
    assert mode_text(t) == "focus · running"
    brk = Timer(kind=TimerKind.LONG_BREAK)
    brk.start(); brk.pause()
    assert mode_text(brk) == "long break · paused"


def test_cycle_markup_keeps_the_text():
    from app.tui import cycle_markup, cycle_text

    for kind in (None, TimerKind.FOCUS, TimerKind.SHORT_BREAK, TimerKind.LONG_BREAK):
        text = cycle_text(None if kind is None else Timer(kind=kind), 2)
        assert plain(cycle_markup(text, on_break=bool(kind and kind.is_break))) == text


def test_theme_and_panel_state(svc, clock):
    async def scenario(app, pilot):
        assert app.theme == "hourglass"
        panel = app.query_one("#timer-panel")
        assert panel.border_title == "timer" and panel.border_subtitle == "idle"
        assert app.query_one("#topbar").has_class("idle")
        svc.start("write"); app.sync()
        assert panel.border_subtitle == "focus · running"
        assert not app.query_one("#topbar").has_class("idle")

    drive(RecordingApp(svc), scenario)


# ---------------------------------------------------------------- project codes

def test_new_timer_dialog_sets_project(svc):
    async def scenario(app, pilot):
        await pilot.press("n")
        app.screen.query_one("#name").value = "write"
        app.screen.query_one("#project").value = "  HG "
        app.screen.query_one("#tags").value = "work"
        await pilot.press("enter")
        await pilot.pause()
        assert "@HG" in status(app) and "#work" in status(app)

    drive(RecordingApp(svc), scenario)
    assert svc.current().project == "HG"


def test_new_timer_dialog_blank_project_is_none(svc):
    async def scenario(app, pilot):
        await pilot.press("n")
        await pilot.press("enter")
        await pilot.pause()

    drive(RecordingApp(svc), scenario)
    assert svc.current().project is None


def test_project_is_escaped_in_status(svc):
    svc.start("x", project="[b]HG[/b]")

    async def scenario(app, pilot):
        assert "@[b]HG[/b]" in status(app)

    drive(RecordingApp(svc), scenario)


# ---------------------------------------------------------------- parallel timers

def test_today_panel_indents_children_and_counts_them_once(clock, utc_local_time):
    from app.tui import today_text

    db = open_database("sqlite://")
    svc = TimerService(TimerRepository(db, clock=clock))
    master = svc.start("session", minutes=0); clock.advance(minutes=5)
    svc.start("review", parent=master.id); clock.advance(minutes=20)
    svc.stop(name="review"); clock.advance(minutes=35)
    svc.stop()
    text = plain(today_text(svc.today()))
    db.close()
    assert "2 timers" in text and "total 1:00:00" in text
    lines = text.splitlines()
    assert "session" in lines[1] and "└ review" in lines[2]


def test_view_follows_the_timer_acted_on(svc, clock):
    a = svc.start("a"); clock.advance(minutes=1)
    b = svc.start("b"); clock.advance(minutes=1)

    async def scenario(app, pilot):
        assert "b" in status(app)
        await pilot.press("space")          # pauses b, the one on screen
        assert svc.repo.get(b.id).state is TimerState.PAUSED
        assert svc.repo.get(a.id).state is TimerState.RUNNING
        await pilot.press("s")              # stops b (still on screen)
        assert svc.repo.get(b.id).state is TimerState.DONE
        await pilot.pause()
        assert "a" in status(app)           # the view falls back to the running one

    drive(RecordingApp(svc), scenario)


# ---------------------------------------------------------------- multi-timer view

def timers_panel(app) -> str:
    return plain(app.query_one("#timers", Static).content)


def test_timer_row_helper(clock):
    from app.tui import NAME_WIDTH, timer_row

    t = Timer(name="review [b]PR[/b]", planned_duration=dt.timedelta(minutes=20), project="HG",
              clock=clock)
    t.start(); clock.advance(minutes=10)
    row = plain(timer_row(t, selected=True, child=True))
    assert row.startswith("▌ ▶ └ review [b]PR[/b]")  # markup in names stays literal
    assert "10:00" in row and "━━━━━─────" in row and row.endswith("@HG")
    t.pause()
    assert plain(timer_row(t)).startswith("  ‖ review")
    t.resume(); clock.advance(minutes=15)
    assert "! review" in plain(timer_row(t)) and "+05:00" in plain(timer_row(t))
    long = Timer(name="x" * 40, clock=clock)
    assert "x" * (NAME_WIDTH - 1) + "…" in plain(timer_row(long))


def test_timers_panel_only_shows_with_several_timers(svc, clock):
    async def scenario(app, pilot):
        assert not app.query_one("#timers").display
        svc.start("a"); app.sync()
        assert not app.query_one("#timers").display
        clock.advance(minutes=1)
        svc.start("b"); app.sync()
        assert app.query_one("#timers").display
        lines = timers_panel(app).splitlines()
        # b was started elsewhere (as from the CLI): the cursor stays where it was
        assert len(lines) == 2 and lines[0].startswith("▌ ▶ a")

    drive(RecordingApp(svc), scenario)


def test_selection_moves_and_the_view_follows(svc, clock):
    master = svc.start("session", minutes=0); clock.advance(minutes=1)
    svc.start("review", parent=master.id); clock.advance(minutes=1)
    svc.start("lone")

    async def scenario(app, pilot):
        assert "lone" in status(app)
        await pilot.press("k")
        assert "review" in status(app)
        await pilot.press("up", "up", "up")   # clamps at the top
        assert "session" in status(app)
        lines = timers_panel(app).splitlines()
        assert lines[0].startswith("▌") and "└ review" in lines[1]
        await pilot.press("j", "down")
        assert "lone" in status(app)
        app.sync()                             # a re-read keeps the selection
        assert "lone" in status(app)

    drive(RecordingApp(svc), scenario)


def test_keys_act_on_the_selected_timer(svc, clock):
    master = svc.start("session", minutes=0); clock.advance(minutes=1)
    child = svc.start("review", parent=master.id); clock.advance(minutes=1)

    async def scenario(app, pilot):
        await pilot.press("k", "space")        # pause the master: its child pauses too
        assert svc.repo.get(master.id).state is TimerState.PAUSED
        assert svc.repo.get(child.id).state is TimerState.PAUSED
        await pilot.press("space")             # and both resume
        assert svc.repo.get(child.id).state is TimerState.RUNNING
        await pilot.press("j", "s")            # stop the child only
        assert svc.repo.get(child.id).state is TimerState.DONE
        assert svc.repo.get(master.id).state is TimerState.RUNNING
        assert "session" in status(app)        # selection falls back to what's left

    drive(RecordingApp(svc), scenario)


def test_child_key_starts_inside_the_selected_master(svc, clock):
    master = svc.start("session", minutes=0, project="HG"); clock.advance(minutes=1)
    svc.start("review", parent=master.id); clock.advance(minutes=1)

    async def scenario(app, pilot):
        await pilot.press("c")                 # the selected child's master is used
        assert isinstance(app.screen, NewTimerScreen)
        assert "inside session" in plain(app.screen.query_one("#inside").content)
        app.screen.query_one("#name").value = "email"
        await pilot.press("enter")
        await pilot.pause()
        assert "email" in status(app)          # the new child is selected

    drive(RecordingApp(svc), scenario)
    email = next(t for t in svc.active() if t.name == "email")
    assert email.parent_id == master.id and email.project == "HG"


def test_child_key_needs_a_running_master(svc, clock):
    async def scenario(app, pilot):
        assert app.check_action("new_child", ()) is False  # nothing selected: hidden
        master = svc.start("session"); svc.pause(); app.sync()
        assert app.check_action("new_child", ()) is True
        await pilot.press("c")
        assert not isinstance(app.screen, NewTimerScreen)
        assert app.notes[-1] == ("warning", "'session' is paused — resume it first")
        svc.stop(); svc.start_break(); app.sync()
        assert app.check_action("new_child", ()) is False  # a break can't hold children

    drive(RecordingApp(svc), scenario)


def test_stop_all_key(svc, clock):
    svc.start("a"); clock.advance(minutes=1); svc.start("b")

    async def scenario(app, pilot):
        assert app.check_action("stop_all", ()) is True
        await pilot.press("S")
        assert app.notes[-1] == ("information", "Stopped 2 timers")
        assert "No active timer" in status(app)

    drive(RecordingApp(svc), scenario)
    assert svc.active() == []


def test_timers_off_screen_still_alert(svc, clock):
    short = svc.start("short", minutes=1); clock.advance(seconds=10)
    svc.start("long", minutes=60)

    async def scenario(app, pilot):
        assert "long" in status(app)
        clock.advance(minutes=1)
        app.refresh_view()
        assert app.bells == 1 and app.desktop and "short" in app.desktop[-1][1]

    drive(RecordingApp(svc), scenario)
