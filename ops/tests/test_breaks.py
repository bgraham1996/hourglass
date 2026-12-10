"""Break timers: the `kind` column, short/long break rules, and the CLI/TUI surfaces."""

from __future__ import annotations

import asyncio
import datetime as dt
import io
import shutil
import time

import pytest
from textual.content import Content
from textual.widgets import Digits, Static

from app.cli import main
from app.config import Settings
from app.db import MIGRATIONS_DIR, open_database
from app.repository import TimerRepository
from app.service import LONG_BREAK_EVERY, TimerError, TimerService
from app.tui import HourglassApp, NewTimerScreen
from libs.db import connect, migrate
from timer import Timer, TimerKind, TimerState

T0 = dt.datetime(2026, 12, 8, 9, 0, tzinfo=dt.UTC)


class FakeClock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> dt.datetime:
        return self.now

    def advance(self, **kw) -> None:
        self.now += dt.timedelta(**kw)


@pytest.fixture(autouse=True)
def utc_local_time(monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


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
    # Everything here is the pomodoro cycle, which is opt-in (free mode is the default).
    return TimerService(repo, Settings(pomodoro=True))


def pomodoro(svc, clock, name="focus") -> None:
    svc.start(name); clock.advance(minutes=25); svc.stop()


# ------------------------------------------------------------------ model / storage

def test_timer_kind_defaults_to_focus():
    assert Timer().kind is TimerKind.FOCUS
    assert not TimerKind.FOCUS.is_break
    assert TimerKind.SHORT_BREAK.is_break and TimerKind.LONG_BREAK.is_break


def test_kind_round_trips(repo, clock):
    t = Timer(name="long break", kind=TimerKind.LONG_BREAK, clock=clock)
    t.start()
    repo.save(t)
    assert repo.get(t.id).kind is TimerKind.LONG_BREAK


def test_kind_is_constrained(repo):
    with pytest.raises(Exception):
        repo.db.execute("INSERT INTO timers (id, name, kind) VALUES ('x', 'x', 'nap')")


def test_migration_marks_existing_timers_as_focus(tmp_path, clock):
    """A database created before 002 keeps its timers, all of kind focus."""
    v1 = tmp_path / "v1"
    v1.mkdir()
    shutil.copy(MIGRATIONS_DIR / "001_init.sql", v1)
    url = f"sqlite:///{tmp_path / 'h.db'}"
    db = connect(url)
    migrate(db, v1)
    with db.transaction():
        db.execute("INSERT INTO timers (id, name, state) VALUES ('old', 'old', 'done')")
    db.close()

    db = open_database(url)
    try:
        assert db.query("SELECT kind FROM timers WHERE id = 'old'")[0]["kind"] == "focus"
    finally:
        db.close()


# ------------------------------------------------------------------ service rules

def test_break_defaults_to_short_and_stops_active_focus(svc, repo, clock):
    focus = svc.start("write")
    clock.advance(minutes=25)
    brk = svc.start_break()
    assert brk.kind is TimerKind.SHORT_BREAK
    assert brk.name == "short break"
    assert brk.planned_duration == dt.timedelta(minutes=5)
    assert repo.get(focus.id).state is TimerState.DONE
    assert svc.current().id == brk.id


def test_break_with_nothing_active(svc):
    assert svc.start_break().state is TimerState.RUNNING


def test_long_break_after_every_fourth_pomodoro(svc, clock):
    kinds = []
    for _ in range(2 * LONG_BREAK_EVERY):
        pomodoro(svc, clock)
        kinds.append(svc.start_break().kind)
        clock.advance(minutes=5)
        svc.stop()
    short, long_ = TimerKind.SHORT_BREAK, TimerKind.LONG_BREAK
    assert kinds == [short, short, short, long_, short, short, short, long_]


def test_break_auto_stopping_focus_counts_toward_the_cycle(svc, clock):
    for _ in range(LONG_BREAK_EVERY - 1):
        pomodoro(svc, clock)
    svc.start("fourth"); clock.advance(minutes=25)  # still running when the break starts
    assert svc.start_break().kind is TimerKind.LONG_BREAK


def test_cycle_resets_each_day(svc, clock):
    for _ in range(LONG_BREAK_EVERY):
        pomodoro(svc, clock)
    clock.advance(days=1)
    assert svc.next_break_kind() is TimerKind.SHORT_BREAK


def test_forced_kind_and_minutes(svc):
    brk = svc.start_break(TimerKind.LONG_BREAK)
    assert (brk.kind, brk.planned_duration) == (TimerKind.LONG_BREAK, dt.timedelta(minutes=15))
    svc.stop()
    brk = svc.start_break(TimerKind.SHORT_BREAK, minutes=7)
    assert brk.planned_duration == dt.timedelta(minutes=7)
    svc.stop()
    with pytest.raises(ValueError):
        svc.start_break(TimerKind.FOCUS)


def test_break_refused_while_on_a_break(svc):
    svc.start_break()
    with pytest.raises(TimerError, match="already running"):
        svc.start_break()


def test_start_ends_an_active_break(svc, repo, clock):
    brk = svc.start_break()
    clock.advance(minutes=5)
    focus = svc.start("back to it")
    assert repo.get(brk.id).state is TimerState.DONE
    assert svc.current().id == focus.id


def test_start_while_focusing_runs_both(svc, repo):
    a = svc.start("a")
    b = svc.start("b")
    assert repo.get(a.id).state is TimerState.RUNNING
    assert repo.get(b.id).state is TimerState.RUNNING


def test_paused_focus_is_stopped_by_break(svc, repo, clock):
    focus = svc.start("a"); clock.advance(minutes=10); svc.pause()
    svc.start_break()
    done = repo.get(focus.id)
    assert done.state is TimerState.DONE and done.elapsed == dt.timedelta(minutes=10)


# ------------------------------------------------------------------ CLI

@pytest.fixture
def run(tmp_path, clock, isolated_config):
    isolated_config.write_text("[mode]\npomodoro = true\n")
    url = f"sqlite:///{tmp_path / 'cli.db'}"

    def _run(*argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = main(["--db", url, *argv], clock=clock, out=out, err=err)
        return code, out.getvalue(), err.getvalue()

    return _run


def test_cli_break_reports_stopped_focus_and_started_break(run, clock):
    run("start", "write")
    clock.advance(minutes=25)
    code, out, _ = run("break")
    assert code == 0
    lines = out.splitlines()
    assert lines[0].startswith("stopped  write [done]")
    assert lines[1].startswith("started  short break [running]") and "remaining 05:00" in lines[1]


def test_cli_break_flags(run):
    out = run("break", "--long")[1]
    assert "long break" in out and "remaining 15:00" in out
    out = run("start", "focus")[1]
    assert out.startswith("stopped  long break")  # starting focus ends the break
    run("stop")
    assert "remaining 02:00" in run("break", "--short", "-m", "2")[1]
    with pytest.raises(SystemExit):  # argparse rejects the combination
        run("break", "--short", "--long")


def test_cli_break_while_on_break_is_an_error(run):
    run("break")
    code, _, err = run("break")
    assert code == 1 and "already running" in err


def test_cli_log_splits_focus_and_breaks(run, clock):
    run("start", "write"); clock.advance(minutes=25)
    run("break"); clock.advance(minutes=5); run("stop")
    out = run("log")[1]
    assert "09:25-09:30     05:00  short break" in out
    assert "total 30:00 across 2 timer(s) · focus 25:00 · breaks 05:00" in out


# ------------------------------------------------------------------ TUI

class RecordingApp(HourglassApp):
    def __init__(self, service: TimerService) -> None:
        self.desktop: list[tuple[str, str]] = []
        super().__init__(service, notifier=lambda t, m: self.desktop.append((t, m)))
        self.bells = 0
        self.notes: list[tuple[str, str]] = []

    def bell(self) -> None:
        self.bells += 1

    def notify(self, message, *, severity="information", **kw) -> None:
        self.notes.append((severity, message))


def drive(app, scenario) -> None:
    async def runner() -> None:
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            await scenario(app, pilot)

    asyncio.run(runner())


def plain(markup) -> str:
    return Content.from_markup(str(markup)).plain


def test_tui_b_takes_a_break_and_alerts_when_it_ends(svc, clock):
    svc.start("write")

    async def scenario(app, pilot):
        clock.advance(minutes=25)
        app.refresh_view()
        assert any("press b for a break" in msg for _, msg in app.notes)

        await pilot.press("b")
        assert svc.current().kind is TimerKind.SHORT_BREAK
        assert app.query_one("#main").has_class("break")
        assert app.query_one("#countdown", Digits).value == "05:00"
        today = plain(app.query_one("#today", Static).content)
        assert "breaks 00:00" in today and "short break  [running]" in today

        clock.advance(minutes=5)
        app.refresh_view()
        assert any("Break's over" in msg for _, msg in app.notes)
        assert app.desktop[-1] == ("hourglass — break's over", "short break (05:00) is done")

        await pilot.press("b")  # already on a break
        assert app.notes[-1][0] == "error"

    drive(RecordingApp(svc), scenario)


def test_tui_new_allowed_during_a_break(svc):
    brk = svc.start_break()

    async def scenario(app, pilot):
        await pilot.press("n")
        assert isinstance(app.screen, NewTimerScreen)
        await pilot.press("enter")
        await pilot.pause()
        assert svc.current().kind is TimerKind.FOCUS
        assert not app.query_one("#main").has_class("break")

    drive(RecordingApp(svc), scenario)
    assert svc.repo.get(brk.id).state is TimerState.DONE


# ------------------------------------------------------------------ cycle position

@pytest.mark.parametrize("kind, done, expected", [
    (None, 0, "○○○○  0 of 4 done"),
    (None, 2, "●●○○  2 of 4 done"),
    (None, 4, "●●●●  4 of 4 done · long break due"),
    (TimerKind.FOCUS, 0, "◐○○○  pomodoro 1 of 4"),
    (TimerKind.FOCUS, 3, "●●●◐  pomodoro 4 of 4"),
    (TimerKind.FOCUS, 4, "●●●●  pomodoro 5 · long break due"),
    (TimerKind.SHORT_BREAK, 2, "●●○○  2 of 4 done · on a short break"),
    (TimerKind.SHORT_BREAK, 4, "●●●●  4 of 4 done · long break due"),
    (TimerKind.LONG_BREAK, 0, "●●●●  long break · cycle complete"),
])
def test_cycle_text(kind, done, expected):
    from app.tui import cycle_text

    timer = None if kind is None else Timer(kind=kind)
    assert cycle_text(timer, done) == expected


def test_tui_cycle_line_follows_the_cycle(svc, clock):
    def cycle(app) -> str:
        return plain(app.query_one("#cycle", Static).content)

    async def scenario(app, pilot):
        assert cycle(app) == "○○○○  0 of 4 done"
        for n in range(1, LONG_BREAK_EVERY + 1):
            await pilot.press("n")
            await pilot.press("enter")
            await pilot.pause()
            assert f"pomodoro {n} of 4" in cycle(app)
            clock.advance(minutes=25)
            await pilot.press("b")  # stops the pomodoro, starts the break
            if n < LONG_BREAK_EVERY:
                assert cycle(app).endswith(f"{n} of 4 done · on a short break")
            clock.advance(minutes=5)
        assert cycle(app) == "●●●●  long break · cycle complete"
        await pilot.press("s")
        assert cycle(app) == "○○○○  0 of 4 done"  # a fresh cycle after the long break

    drive(RecordingApp(svc), scenario)
