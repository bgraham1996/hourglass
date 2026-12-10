"""Tests for TimerService (app/service.py) — the use-cases behind the CLI/TUI."""

from __future__ import annotations

import datetime as dt

import pytest

from app.db import open_database
from app.repository import TimerRepository
from app.service import TimerError, TimerService
from timer import TimerState

T0 = dt.datetime(2026, 12, 8, 9, 0, tzinfo=dt.UTC)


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
    return TimerService(repo)


def test_start_persists_a_running_timer(svc, repo):
    t = svc.start("write", tags=["work"])
    assert t.state is TimerState.RUNNING
    assert t.planned_duration is None  # free mode: open-ended unless focus_minutes is set
    assert repo.get(t.id) == t


def test_pomodoro_mode_plans_25_minutes(repo):
    from app.config import Settings

    t = TimerService(repo, Settings(pomodoro=True)).start("write")
    assert t.planned_duration == dt.timedelta(minutes=25)


@pytest.mark.parametrize("minutes", [0, None])
def test_start_open_ended(svc, minutes):
    assert svc.start("open", minutes=minutes).planned_duration is None


def test_several_timers_can_run_at_once(svc, clock):
    a = svc.start("a")
    clock.advance(minutes=1)
    b = svc.start("b")
    assert {t.id for t in svc.active()} == {a.id, b.id}
    assert svc.current().id == b.id  # the most recently started


def test_full_cycle_across_service_calls(svc, repo, clock):
    t = svc.start("cycle")
    clock.advance(minutes=10)
    svc.pause()
    clock.advance(minutes=5)
    svc.resume()
    clock.advance(minutes=5)
    done = svc.stop()
    assert done.id == t.id
    assert done.state is TimerState.DONE
    assert repo.get(t.id).elapsed == dt.timedelta(minutes=15)
    assert svc.current() is None


def test_transitions_without_active_timer(svc):
    for action in (svc.pause, svc.resume, svc.stop):
        with pytest.raises(TimerError, match="no active timer"):
            action()


def test_invalid_transition_is_a_timer_error(svc):
    svc.start("a")
    with pytest.raises(TimerError, match="cannot resume"):
        svc.resume()


def test_start_allowed_again_after_stop(svc):
    svc.start("a")
    svc.stop()
    assert svc.start("b").name == "b"


def test_id_prefix_selection_and_ambiguity(svc, repo, clock):
    a = svc.start("a"); clock.advance(minutes=1)
    b = svc.start("b")
    assert svc.current().id == b.id
    assert svc.current(str(a.id)[:8]).id == a.id
    assert svc.pause(str(b.id)[:8]).state is TimerState.PAUSED
    with pytest.raises(TimerError, match="no active timer with id"):
        svc.current("zzzz")


def test_ambiguous_id_prefix(svc, repo, clock):
    import uuid

    from timer import Timer

    for n in (1, 2):
        t = Timer(name=f"t{n}", id=uuid.UUID(f"abcd000{n}-0000-4000-8000-000000000000"), clock=clock)
        t.start(); repo.save(t)
    with pytest.raises(TimerError, match="several active timers match id 'abcd'"):
        svc.stop("abcd")
    assert svc.stop("abcd0002").name == "t2"


def test_log_and_tags(svc, clock):
    svc.start("a", tags=["x", "y"]); clock.advance(minutes=25); svc.stop()
    clock.advance(hours=3)
    svc.start("b", tags=["y"]); clock.advance(minutes=25); svc.stop()
    names = [t.name for t in svc.log(T0, T0 + dt.timedelta(days=1))]
    assert names == ["a", "b"]
    assert svc.tags() == ["x", "y"]
