"""Free mode (the default) vs pomodoro mode: settings, start/break rules, CLI and TUI."""

from __future__ import annotations

import asyncio
import datetime as dt
import io
import tomllib

import pytest
from textual.widgets import Static

from app.cli import main
from app.config import ConfigError, Settings, parse_settings
from app.db import open_database
from app.repository import TimerRepository
from app.service import TimerError, TimerService
from app.tui import HourglassApp, NewTimerScreen
from timer import TimerKind, TimerState

T0 = dt.datetime(2026, 12, 8, 9, 0, tzinfo=dt.UTC)
RUNNING, PAUSED, DONE = TimerState.RUNNING, TimerState.PAUSED, TimerState.DONE


class FakeClock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> dt.datetime:
        return self.now

    def advance(self, **kw) -> None:
        self.now += dt.timedelta(**kw)


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def repo(clock):
    db = open_database("sqlite://")
    yield TimerRepository(db, clock=clock)
    db.close()


@pytest.fixture
def svc(repo):
    return TimerService(repo)  # default settings: free mode


def state(repo, timer) -> TimerState:
    return repo.get(timer.id).state


# ---------------------------------------------------------------- settings

def test_free_mode_is_the_default():
    s = Settings()
    assert s.pomodoro is False and s.focus_minutes is None
    assert s.default_focus_minutes is None


@pytest.mark.parametrize("settings, expected", [
    (Settings(), None),
    (Settings(pomodoro=True), 25),
    (Settings(focus_minutes=40), 40),
    (Settings(focus_minutes=40, pomodoro=True), 40),
])
def test_default_focus_minutes(settings, expected):
    assert settings.default_focus_minutes == expected


def test_mode_parses_and_round_trips():
    s = parse_settings({"mode": {"pomodoro": True}})
    assert s == Settings(pomodoro=True)
    for settings in (Settings(), Settings(pomodoro=True), Settings(focus_minutes=40)):
        assert parse_settings(tomllib.loads(settings.to_toml())) == settings


def test_unset_focus_minutes_is_printed_commented_out():
    text = Settings().to_toml()
    assert "[mode]\npomodoro = false" in text
    assert "# focus_minutes = 25" in text and "\nfocus_minutes" not in text
    assert "\nfocus_minutes = 40" in Settings(focus_minutes=40).to_toml()


@pytest.mark.parametrize("value", [1, "true", "yes", 0])
def test_pomodoro_must_be_a_bool(value):
    with pytest.raises(ConfigError, match=r"mode\.pomodoro must be true or false"):
        parse_settings({"mode": {"pomodoro": value}})


def test_unknown_mode_key():
    with pytest.raises(ConfigError, match=r"unknown key\(s\) \['flow'\] in \[mode\]"):
        parse_settings({"mode": {"flow": True}})


# ---------------------------------------------------------------- service

def test_start_is_open_ended_unless_focus_minutes_is_set(repo):
    assert TimerService(repo).start("a").planned_duration is None
    t = TimerService(repo, Settings(focus_minutes=40)).start("b")
    assert t.planned_duration == dt.timedelta(minutes=40)


def test_break_is_untimed_and_pauses_instead_of_stopping(svc, repo, clock):
    a = svc.start("writing"); clock.advance(minutes=30)
    brk = svc.start_break()
    assert (brk.name, brk.kind, brk.planned_duration) == ("break", TimerKind.SHORT_BREAK, None)
    assert state(repo, a) is PAUSED and repo.get(a.id).paused_by == brk.id

    clock.advance(minutes=10)
    svc.stop(str(brk.id))
    assert state(repo, a) is RUNNING
    assert repo.get(a.id).elapsed == dt.timedelta(minutes=30)  # the break doesn't count


def test_break_pauses_every_running_timer(svc, repo, clock):
    master = svc.start("session"); clock.advance(minutes=1)
    child = svc.start("review", parent=master.id); clock.advance(minutes=1)
    lone = svc.start("lone"); clock.advance(minutes=1)
    svc.pause(str(lone.id))            # paused by hand: stays paused after the break
    brk = svc.start_break()
    assert {state(repo, t) for t in (master, child, lone)} == {PAUSED}
    clock.advance(minutes=5)
    svc.start("next")                  # starting a timer ends the break...
    assert state(repo, brk) is DONE
    assert state(repo, master) is RUNNING and state(repo, child) is RUNNING
    assert state(repo, lone) is PAUSED  # ...but a manual pause is left alone


def test_break_length_and_forced_kinds(svc):
    assert svc.start_break(minutes=7).planned_duration == dt.timedelta(minutes=7)
    svc.stop()
    brk = svc.start_break(TimerKind.LONG_BREAK)
    assert (brk.name, brk.planned_duration) == ("long break", dt.timedelta(minutes=15))


def test_break_still_refused_during_a_break(svc):
    svc.start_break()
    with pytest.raises(TimerError, match="already running"):
        svc.start_break()


def test_break_with_nothing_running(svc):
    assert svc.start_break().state is RUNNING


# ---------------------------------------------------------------- CLI

@pytest.fixture
def run(tmp_path, clock):
    url = f"sqlite:///{tmp_path / 'cli.db'}"

    def _run(*argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = main(["--db", url, *argv], clock=clock, out=out, err=err)
        return code, out.getvalue(), err.getvalue()

    return _run


def test_cli_free_mode(run, clock):
    out = run("start", "write")[1]
    assert "write [running]" in out and "remaining" not in out
    clock.advance(minutes=20)
    out = run("break")[1]
    assert "paused   write" in out and "started  break [running]" in out
    clock.advance(minutes=5)
    out = run("stop")[1]
    assert out.startswith("stopped  break") and "resumed  write" in out


def test_cli_config_shows_mode(run, isolated_config):
    out = run("config")[1]
    assert "[mode]\npomodoro = false" in out and "# focus_minutes = 25" in out
    isolated_config.write_text("[mode]\npomodoro = true\n")
    assert "pomodoro = true" in run("config")[1]
    assert "remaining 25:00" in run("start", "write")[1]


# ---------------------------------------------------------------- TUI

class RecordingApp(HourglassApp):
    def __init__(self, service: TimerService) -> None:
        super().__init__(service, notifier=lambda t, m: None)
        self.notes: list[tuple[str, str]] = []

    def bell(self) -> None:
        pass

    def notify(self, message, *, severity="information", **kw) -> None:
        self.notes.append((severity, message))


def drive(app, scenario) -> None:
    async def runner() -> None:
        async with app.run_test(size=(100, 34)) as pilot:
            await pilot.pause()
            await scenario(app, pilot)

    asyncio.run(runner())


def test_tui_free_mode_hides_the_cycle_and_takes_untimed_breaks(svc, repo):
    a = svc.start("write")

    async def scenario(app, pilot):
        assert not app.query_one("#cycle", Static).display
        await pilot.press("b")
        assert app.notes[-1] == ("information", "Break — untimed")
        assert repo.get(a.id).state is PAUSED
        await pilot.press("n")
        assert isinstance(app.screen, NewTimerScreen)
        assert app.screen.query_one("#minutes").value == "0"  # open-ended by default

    drive(RecordingApp(svc), scenario)


def test_tui_pomodoro_mode_shows_the_cycle(repo):
    svc = TimerService(repo, Settings(pomodoro=True))

    async def scenario(app, pilot):
        assert app.query_one("#cycle", Static).display
        await pilot.press("n")
        assert app.screen.query_one("#minutes").value == "25"

    drive(RecordingApp(svc), scenario)
