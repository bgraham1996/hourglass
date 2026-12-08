"""Tests for the Textual TUI (app/tui.py), driven headlessly with Textual's pilot.

Time is a FakeClock shared by the service and the timers, so tests advance time
explicitly and call `refresh_view()` / `sync()` instead of waiting on intervals.
"""

from __future__ import annotations

import asyncio
import datetime as dt

import pytest
from textual.widgets import Digits, ProgressBar, Static

from app.db import open_database
from app.repository import TimerRepository
from app.service import TimerService
from app.tui import HourglassApp, NewTimerScreen, countdown_text
from timer import Timer, TimerState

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
    return str(app.query_one("#status", Static).content)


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
        assert "write" in status(app) and "#work #deep" in status(app)
        assert app.query_one("#progress", ProgressBar).display

    drive(RecordingApp(svc), scenario)
    current = svc.current()
    assert current.name == "write" and current.tags == ["deep", "work"]
    assert current.planned_duration == dt.timedelta(minutes=50)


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


def test_new_refused_while_active(svc):
    svc.start("busy")

    async def scenario(app, pilot):
        await pilot.press("n")
        assert not isinstance(app.screen, NewTimerScreen)
        assert app.notes[-1][0] == "warning"

    drive(RecordingApp(svc), scenario)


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
