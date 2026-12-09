"""Tests for the Timer model (src/timer.py), driven by a fake clock."""

from __future__ import annotations

import datetime as dt

import pytest

from timer import Timer, TimerState

T0 = dt.datetime(2026, 12, 8, 9, 0, tzinfo=dt.UTC)


class FakeClock:
    def __init__(self, start: dt.datetime = T0) -> None:
        self.now = start

    def __call__(self) -> dt.datetime:
        return self.now

    def advance(self, **kw) -> None:
        self.now += dt.timedelta(**kw)


@pytest.fixture
def clock():
    return FakeClock()


def test_new_timer_defaults():
    t = Timer()
    assert t.state is TimerState.NEW
    assert t.started_at is None
    assert t.elapsed == dt.timedelta()
    assert t.remaining is None


def test_real_clock_is_utc_aware():
    t = Timer()
    t.start()
    assert t.started_at.tzinfo is dt.UTC


def test_elapsed_excludes_paused_time(clock):
    t = Timer(clock=clock)
    t.start()
    clock.advance(minutes=10)
    t.pause()
    clock.advance(minutes=5)   # paused — shouldn't count
    t.resume()
    clock.advance(minutes=3)
    assert t.elapsed == dt.timedelta(minutes=13)
    t.stop()
    clock.advance(hours=1)     # stopped — shouldn't count
    assert t.elapsed == dt.timedelta(minutes=13)
    assert t.ended_at == T0 + dt.timedelta(minutes=18)
    assert t.state is TimerState.DONE
    assert len(t.segments) == 2


def test_stop_while_paused_keeps_segments_closed(clock):
    t = Timer(clock=clock)
    t.start()
    clock.advance(minutes=4)
    t.pause()
    clock.advance(minutes=4)
    t.stop()
    assert t.elapsed == dt.timedelta(minutes=4)
    assert all(s.ended_at is not None for s in t.segments)


def test_remaining_and_overrun(clock):
    t = Timer(planned_duration=dt.timedelta(minutes=25), clock=clock)
    t.start()
    clock.advance(minutes=20)
    assert t.remaining == dt.timedelta(minutes=5)
    assert not t.overrun
    clock.advance(minutes=10)
    assert t.remaining == dt.timedelta()
    assert t.overrun


@pytest.mark.parametrize(
    "setup, action",
    [
        ([], "pause"),
        ([], "resume"),
        ([], "stop"),
        (["start"], "start"),
        (["start"], "resume"),
        (["start", "pause"], "pause"),
        (["start", "stop"], "start"),
        (["start", "stop"], "resume"),
        (["start", "stop"], "stop"),
    ],
)
def test_invalid_transitions_raise(setup, action):
    t = Timer()
    for step in setup:
        getattr(t, step)()
    with pytest.raises(ValueError):
        getattr(t, action)()


def test_load_timer_sets_name_and_flattens_tags():
    t = Timer()
    t.load_timer("deep work", tags=["focus", "writing"])
    t.load_timer("deep work", tags="extra")
    assert t.name == "deep work"
    assert t.tags == ["focus", "writing", "extra"]


def test_ids_are_unique():
    assert Timer().id != Timer().id


def test_resume_at_the_instant_of_pausing_reopens_the_segment():
    now = dt.datetime(2026, 12, 8, 9, 0, tzinfo=dt.UTC)
    t = Timer(clock=lambda: now)
    t.start(); t.pause(); t.resume()
    assert len(t.segments) == 1 and t.segments[0].ended_at is None
