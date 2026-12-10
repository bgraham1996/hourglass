"""Contract tests for TimerRepository.

The `db` fixture is parametrised by backend: SQLite always, Postgres when
HOURGLASS_TEST_PG_URL is set (each test in a throwaway schema; see conftest.py).
"""

from __future__ import annotations

import datetime as dt
import uuid

import pytest

from app.db import open_database
from app.repository import TimerRepository, from_db_ts, to_db_ts
from timer import Segment, Timer, TimerState

T0 = dt.datetime(2026, 12, 8, 9, 0, tzinfo=dt.UTC)


class FakeClock:
    def __init__(self, start: dt.datetime = T0) -> None:
        self.now = start

    def __call__(self) -> dt.datetime:
        return self.now

    def advance(self, **kw) -> None:
        self.now += dt.timedelta(**kw)


@pytest.fixture(params=["sqlite", "postgres"])
def db(request):
    """Every contract test runs on both backends; Postgres only with HOURGLASS_TEST_PG_URL."""
    if request.param == "postgres":
        yield request.getfixturevalue("pg_db")
        return
    database = open_database("sqlite://")
    yield database
    database.close()


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def repo(db, clock):
    return TimerRepository(db, clock=clock)


def _count(db, table) -> int:
    return db.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]


# ---------------------------------------------------------------- conversions

def test_timestamp_format_is_fixed_even_with_zero_microseconds():
    assert to_db_ts(T0) == "2026-12-08T09:00:00.000000+00:00"
    assert from_db_ts(to_db_ts(T0)) == T0


def test_non_utc_aware_times_are_normalised():
    plus_two = dt.datetime(2026, 12, 8, 11, 0, tzinfo=dt.timezone(dt.timedelta(hours=2)))
    assert to_db_ts(plus_two) == to_db_ts(T0)


def test_naive_datetime_rejected():
    with pytest.raises(ValueError):
        to_db_ts(dt.datetime(2026, 12, 8, 9, 0))


# ---------------------------------------------------------------- round trips

def test_new_timer_round_trip(repo):
    t = Timer(name="read", planned_duration=dt.timedelta(minutes=25))
    repo.save(t)
    loaded = repo.get(t.id)
    assert loaded == t
    assert loaded.state is TimerState.NEW and loaded.segments == []


def test_running_timer_round_trip_keeps_ticking(repo, clock):
    t = Timer(name="focus", tags=["work"], clock=clock)
    t.start()
    clock.advance(minutes=5)
    repo.save(t)
    loaded = repo.get(t.id)
    assert loaded == t
    assert loaded.segments[-1].ended_at is None
    clock.advance(minutes=5)
    assert loaded.elapsed == dt.timedelta(minutes=10)
    loaded.pause()  # a loaded running timer is fully usable


def test_finished_timer_with_pauses_round_trip(repo, clock):
    t = Timer(name="deep", planned_duration=dt.timedelta(minutes=50), clock=clock)
    t.start(); clock.advance(minutes=20)
    t.pause(); clock.advance(minutes=5)
    t.resume(); clock.advance(minutes=30)
    t.stop()
    repo.save(t)
    loaded = repo.get(t.id)
    assert loaded == t
    assert loaded.elapsed == dt.timedelta(minutes=50)
    assert loaded.ended_at == T0 + dt.timedelta(minutes=55)


def test_get_missing_returns_none(repo):
    assert repo.get(uuid.uuid4()) is None


# ---------------------------------------------------------------- updates

def test_save_again_updates_fields_segments_and_tags(repo, db, clock):
    t = Timer(name="draft", tags=["a", "b"], clock=clock)
    t.start(); clock.advance(minutes=1)
    repo.save(t)

    t.name = "final"
    t.tags = ["b", "c"]
    t.pause(); clock.advance(minutes=1)
    t.resume(); clock.advance(minutes=1)
    t.stop()
    repo.save(t)

    loaded = repo.get(t.id)
    assert loaded.name == "final"
    assert loaded.tags == ["b", "c"]
    assert len(loaded.segments) == 2
    assert loaded.state is TimerState.DONE
    assert _count(db, "timers") == 1
    assert _count(db, "timer_segments") == 2


def test_tags_are_deduplicated_and_shared(repo, db):
    a = Timer(name="a", tags=["work", "work", " focus "])
    b = Timer(name="b", tags=["work"])
    repo.save(a)
    repo.save(b)
    assert repo.get(a.id).tags == ["focus", "work"]
    assert repo.list_tags() == ["focus", "work"]
    assert _count(db, "tags") == 2


def test_failed_save_leaves_previous_version_intact(repo, clock):
    t = Timer(name="ok", clock=clock)
    t.start(); clock.advance(minutes=1); t.stop()
    repo.save(t)

    t.name = "broken"
    t.segments.append(Segment(T0 + dt.timedelta(hours=2), T0 + dt.timedelta(hours=1)))  # ends before start
    with pytest.raises(Exception):
        repo.save(t)

    loaded = repo.get(t.id)
    assert loaded.name == "ok"
    assert len(loaded.segments) == 1


def test_delete_cascades(repo, db, clock):
    t = Timer(name="gone", tags=["x"], clock=clock)
    t.start()
    repo.save(t)
    assert repo.delete(t.id) is True
    assert repo.get(t.id) is None
    assert _count(db, "timer_segments") == 0
    assert _count(db, "timer_tags") == 0
    assert repo.list_tags() == ["x"]  # the tag itself survives
    assert repo.delete(t.id) is False


# ---------------------------------------------------------------- queries

def _run(repo, clock, name, *, start_offset_min, minutes, pause_then=None):
    """Save a finished timer that started `start_offset_min` after T0 and ran `minutes`."""
    clock.now = T0 + dt.timedelta(minutes=start_offset_min)
    t = Timer(name=name, clock=clock)
    t.start(); clock.advance(minutes=minutes)
    if pause_then is not None:
        t.pause(); clock.advance(minutes=pause_then[0])
        t.resume(); clock.advance(minutes=pause_then[1])
    t.stop()
    repo.save(t)
    return t


def test_list_between_overlap_rules(repo, clock):
    _run(repo, clock, "before", start_offset_min=0, minutes=10)        # 09:00-09:10
    _run(repo, clock, "straddle", start_offset_min=50, minutes=20)     # 09:50-10:10
    _run(repo, clock, "inside", start_offset_min=70, minutes=10)       # 10:10-10:20
    _run(repo, clock, "after", start_offset_min=120, minutes=10)       # 11:00-11:10
    # 08:00-08:30 run, paused 2h, 10:30-10:40 run: paused across 09:15-09:45, running at 10:30+
    _run(repo, clock, "paused-gap", start_offset_min=-60, minutes=30, pause_then=(120, 10))

    # 09:55-10:40 — ordered by each timer's FIRST start (paused-gap 08:00), not first overlap
    window = repo.list_between(T0 + dt.timedelta(minutes=55), T0 + dt.timedelta(minutes=100))
    assert [t.name for t in window] == ["paused-gap", "straddle", "inside"]

    # 09:55-10:30 — paused-gap's second segment starts exactly at `end` (half-open) -> excluded
    window = repo.list_between(T0 + dt.timedelta(minutes=55), T0 + dt.timedelta(minutes=90))
    assert [t.name for t in window] == ["straddle", "inside"]

    quiet = repo.list_between(T0 + dt.timedelta(minutes=15), T0 + dt.timedelta(minutes=45))
    assert quiet == []


def test_list_between_boundaries_are_half_open(repo, clock):
    _run(repo, clock, "a", start_offset_min=0, minutes=10)  # 09:00-09:10
    assert repo.list_between(T0 + dt.timedelta(minutes=10), T0 + dt.timedelta(minutes=20)) == []
    assert [t.name for t in repo.list_between(T0 - dt.timedelta(minutes=5), T0 + dt.timedelta(minutes=1))] == ["a"]
    assert repo.list_between(T0 - dt.timedelta(minutes=5), T0) == []


def test_list_between_includes_still_running(repo, clock):
    t = Timer(name="live", clock=clock)
    t.start()
    repo.save(t)
    found = repo.list_between(T0 + dt.timedelta(hours=5), T0 + dt.timedelta(hours=6))
    assert [x.id for x in found] == [t.id]


def test_active_returns_running_and_paused_only(repo, clock):
    new = Timer(name="new")
    running = Timer(name="running", clock=clock); running.start()
    paused = Timer(name="paused", clock=clock); paused.start(); paused.pause()
    done = Timer(name="done", clock=clock); done.start(); done.stop()
    for t in (new, running, paused, done):
        repo.save(t)
    assert {t.name for t in repo.active()} == {"running", "paused"}
