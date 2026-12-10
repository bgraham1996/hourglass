"""Parallel timers: masters and children, cascades, breaks, targets and tracked time."""

from __future__ import annotations

import datetime as dt
import io
import shutil
import time
import uuid

import pytest

from app.cli import main
from app.config import Settings
from app.db import MIGRATIONS_DIR, open_database
from app.repository import TimerRepository
from app.service import TimerError, TimerService, tracked_time, tree_order
from libs.db import connect, migrate
from timer import Segment, Timer, TimerKind, TimerState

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
def db():
    database = open_database("sqlite://")
    yield database
    database.close()


@pytest.fixture
def repo(db, clock):
    return TimerRepository(db, clock=clock)


@pytest.fixture
def svc(repo):
    # Pomodoro mode: the break rules tested here stop the current pomodoro. Free-mode
    # breaks are in test_free_mode.py.
    return TimerService(repo, Settings(pomodoro=True))


def state(repo, timer) -> TimerState:
    return repo.get(timer.id).state


@pytest.fixture
def session(svc, clock):
    """A running master 'session' with a running child 'review' started a minute later."""
    master = svc.start("session", minutes=0, project="HG")
    clock.advance(minutes=1)
    child = svc.start("review", minutes=20, parent=master.id)
    clock.advance(minutes=1)
    return master, child


# ---------------------------------------------------------------- repository

def test_parent_and_paused_by_round_trip(repo, clock):
    m = Timer(name="m", clock=clock); m.start(); repo.save(m)
    c = Timer(name="c", parent_id=m.id, paused_by=m.id, clock=clock); repo.save(c)
    loaded = repo.get(c.id)
    assert (loaded.parent_id, loaded.paused_by) == (m.id, m.id)
    assert repo.get(m.id).parent_id is None
    assert [t.id for t in repo.children(m.id)] == [c.id]


def test_deleting_a_master_deletes_its_children(repo, clock):
    m = Timer(name="m", clock=clock); repo.save(m)
    c = Timer(name="c", parent_id=m.id, clock=clock); repo.save(c)
    repo.delete(m.id)
    assert repo.get(c.id) is None


def test_deleting_the_pauser_clears_paused_by(repo, clock):
    brk = Timer(name="b", clock=clock); repo.save(brk)
    t = Timer(name="t", paused_by=brk.id, clock=clock); repo.save(t)
    repo.delete(brk.id)
    assert repo.get(t.id).paused_by is None


def test_migration_keeps_existing_timers_top_level(tmp_path):
    old = tmp_path / "old"
    old.mkdir()
    for f in sorted(MIGRATIONS_DIR.glob("00[123]_*.sql")):
        shutil.copy(f, old / f.name)
    url = f"sqlite:///{tmp_path / 'h.db'}"
    db = connect(url)
    migrate(db, old)
    tid = str(uuid.uuid4())
    db.execute("INSERT INTO timers (id, name, state) VALUES (:id, 'old', 'done')", {"id": tid})
    db.close()
    db = open_database(url)
    try:
        row = db.query("SELECT parent_id, paused_by FROM timers WHERE id = :id", {"id": tid})[0]
        assert row == {"parent_id": None, "paused_by": None}
    finally:
        db.close()


# ---------------------------------------------------------------- starting children

def test_child_starts_inside_master_and_inherits_project(svc, repo, session):
    master, child = session
    assert child.parent_id == master.id and child.project == "HG"
    assert state(repo, master) is RUNNING and state(repo, child) is RUNNING
    other = svc.start("ops thing", parent=master.id, project="ops")
    assert other.project == "ops"  # an explicit project wins


def test_parent_must_be_running_top_level_focus(svc, repo, clock, session):
    master, child = session
    with pytest.raises(TimerError, match="nest one level only"):
        svc.start("deeper", parent=child.id)
    svc.pause(str(master.id))
    with pytest.raises(TimerError, match="paused — resume it"):
        svc.start("x", parent=master.id)
    svc.stop(str(master.id))
    with pytest.raises(TimerError, match="only start inside an active timer"):
        svc.start("x", parent=master.id)


def test_break_cannot_be_a_parent(svc):
    brk = svc.start_break()
    # Starting a focus timer ends the break first, so the break is no longer active.
    with pytest.raises(TimerError, match="only start inside an active timer"):
        svc.start("x", parent=brk.id)


def test_resolve_parent(svc, clock, session):
    master, child = session
    assert svc.resolve_parent().id == master.id  # newest running top-level, not the child
    assert svc.resolve_parent("session").id == master.id
    assert svc.resolve_parent(str(master.id)[:8]).id == master.id
    with pytest.raises(TimerError, match="no active timer with id or name"):
        svc.resolve_parent("nope")
    svc.start("session", minutes=0)
    with pytest.raises(TimerError, match="several active timers match 'session'"):
        svc.resolve_parent("session")


def test_resolve_parent_needs_a_running_timer(svc):
    with pytest.raises(TimerError, match="no running timer to start inside"):
        svc.resolve_parent()


# ---------------------------------------------------------------- cascades

def test_stopping_master_stops_children(svc, repo, session):
    master, child = session
    svc.stop(str(master.id))
    assert state(repo, master) is DONE and state(repo, child) is DONE


def test_stopping_child_leaves_master_running(svc, repo, session):
    master, child = session
    assert svc.stop().id == child.id  # default target: the newest running timer
    assert state(repo, master) is RUNNING


def test_pausing_master_pauses_and_resumes_its_children(svc, repo, clock, session):
    master, child = session
    other = svc.start("other", parent=master.id)
    svc.pause(str(other.id))  # paused by hand
    svc.pause(str(master.id))
    assert state(repo, child) is PAUSED and repo.get(child.id).paused_by == master.id
    assert repo.get(other.id).paused_by is None

    with pytest.raises(TimerError, match="'session' is paused — resume it first"):
        svc.resume(str(child.id))

    clock.advance(minutes=5)
    svc.resume(str(master.id))
    assert state(repo, master) is RUNNING and state(repo, child) is RUNNING
    assert state(repo, other) is PAUSED  # a manual pause is never undone automatically
    assert repo.get(child.id).paused_by is None


def test_default_resume_picks_the_master_not_its_stuck_child(svc, repo, session):
    master, child = session
    svc.pause(str(master.id))
    assert svc.resume().id == master.id


def test_stop_all(svc, repo, session):
    master, child = session
    lone = svc.start("lone")
    stopped = svc.stop_all()
    assert {t.id for t in stopped} == {master.id, child.id, lone.id}
    assert svc.active() == []


# ---------------------------------------------------------------- targets

def test_default_targets(svc, repo, clock):
    a = svc.start("a"); clock.advance(minutes=1)
    b = svc.start("b"); clock.advance(minutes=1)
    assert svc.pause().id == b.id      # newest running
    assert svc.pause().id == a.id      # b is paused now: next newest running
    assert svc.resume().id == b.id     # newest paused
    assert svc.stop().id == b.id


def test_pick_by_name(svc, clock):
    a = svc.start("alpha"); clock.advance(minutes=1)
    svc.start("beta")
    assert svc.pause(name="alpha").id == a.id
    with pytest.raises(TimerError, match="no active timer named 'gamma'"):
        svc.stop(name="gamma")
    svc.start("beta")
    with pytest.raises(TimerError, match="several active timers are named 'beta'"):
        svc.stop(name="beta")


def test_explicit_target_in_wrong_state_is_an_error(svc):
    a = svc.start("a")
    with pytest.raises(TimerError, match="cannot resume"):
        svc.resume(str(a.id))


# ---------------------------------------------------------------- breaks

def test_break_stops_the_pomodoro_and_pauses_the_rest(svc, repo, clock):
    a = svc.start("other work", minutes=0); clock.advance(minutes=1)
    pomodoro = svc.start("pomodoro"); clock.advance(minutes=25)
    brk = svc.start_break()
    assert state(repo, pomodoro) is DONE
    assert state(repo, a) is PAUSED and repo.get(a.id).paused_by == brk.id

    clock.advance(minutes=5)
    svc.stop(str(brk.id))
    assert state(repo, a) is RUNNING and repo.get(a.id).paused_by is None
    assert repo.get(a.id).elapsed == dt.timedelta(minutes=26)  # not the break


def test_break_pauses_a_master_instead_of_stopping_it(svc, repo, clock, session):
    master, child = session
    brk = svc.start_break()
    assert state(repo, child) is DONE       # the pomodoro
    assert state(repo, master) is PAUSED    # the session waits out the break
    clock.advance(minutes=5)
    svc.start("next pomodoro", parent=None)  # starting a focus timer ends the break...
    assert state(repo, brk) is DONE
    assert state(repo, master) is RUNNING   # ...and resumes what it paused


def test_master_with_only_finished_children_is_still_paused_by_breaks(svc, repo, session):
    master, child = session
    svc.stop(str(child.id))
    svc.start_break()
    assert state(repo, master) is PAUSED


def test_break_pauses_children_and_resumes_them(svc, repo, clock, session):
    master, child = session
    second = svc.start("second", parent=master.id)
    clock.advance(minutes=1)
    brk = svc.start_break()            # stops `second` (newest pomodoro)
    assert state(repo, second) is DONE
    assert state(repo, child) is PAUSED and state(repo, master) is PAUSED
    svc.stop(str(brk.id))
    assert state(repo, child) is RUNNING and state(repo, master) is RUNNING


def test_child_waits_for_master_paused_by_hand_during_a_break(svc, repo, clock, session):
    master, child = session
    lone = svc.start("lone"); clock.advance(minutes=1)   # the break stops this one
    brk = svc.start_break()
    svc.resume(str(master.id))   # resume the session by hand during the break...
    svc.pause(str(master.id))    # ...and pause it again by hand
    svc.stop(str(brk.id))
    assert state(repo, master) is PAUSED
    assert state(repo, child) is PAUSED and repo.get(child.id).paused_by == master.id
    svc.resume(str(master.id))
    assert state(repo, child) is RUNNING


def test_masters_do_not_count_as_pomodoros(svc, clock, session):
    master, child = session
    clock.advance(minutes=20)
    svc.stop(str(master.id))      # stops the child too
    assert svc.pomodoros_since_long_break() == 1


# ---------------------------------------------------------------- tracked time

def _timer(clock, start_min, end_min, parent=None, kind=TimerKind.FOCUS) -> Timer:
    t = Timer(name="t", kind=kind, parent_id=parent, clock=clock, state=DONE)
    t.segments = [Segment(T0 + dt.timedelta(minutes=start_min), T0 + dt.timedelta(minutes=end_min))]
    return t


def test_tracked_time_counts_children_once(clock):
    m = _timer(clock, 0, 120)
    kids = [_timer(clock, s, s + 20, parent=m.id) for s in (10, 40, 70)]
    assert tracked_time([m, *kids]) == dt.timedelta(hours=2)
    assert tracked_time(kids) == dt.timedelta(minutes=60)  # no master listed: they count


def test_tracked_time_merges_overlapping_top_level_timers(clock):
    a, b = _timer(clock, 0, 60), _timer(clock, 30, 90)
    c = _timer(clock, 120, 130)
    assert tracked_time([a, b, c]) == dt.timedelta(minutes=100)
    assert tracked_time([]) == dt.timedelta()


def test_tracked_time_open_segment_counts_to_now(clock):
    t = Timer(name="t", clock=clock)
    t.start()
    clock.advance(minutes=7)
    assert tracked_time([t]) == dt.timedelta(minutes=7)


def test_tree_order(clock):
    m = _timer(clock, 0, 60)
    other = _timer(clock, 5, 10)
    c = _timer(clock, 20, 30, parent=m.id)
    orphan = _timer(clock, 40, 50, parent=uuid.uuid4())
    assert tree_order([m, other, c, orphan]) == [m, c, other, orphan]


# ---------------------------------------------------------------- CLI

@pytest.fixture
def run(tmp_path, clock, monkeypatch, isolated_config):
    isolated_config.write_text("[mode]\npomodoro = true\n")
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    url = f"sqlite:///{tmp_path / 'cli.db'}"

    def _run(*argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = main(["--db", url, *argv], clock=clock, out=out, err=err)
        return code, out.getvalue(), err.getvalue()

    yield _run
    monkeypatch.undo()
    time.tzset()


def test_cli_sub_and_in(run, clock):
    run("start", "session", "-m", "0", "-P", "HG"); clock.advance(minutes=1)
    code, out, _ = run("start", "review", "--sub")
    assert code == 0 and "review [running]" in out and "@HG" in out and "in session" in out
    code, out, _ = run("start", "email", "--in", "session")
    assert code == 0 and "in session" in out


def test_cli_in_errors(run):
    code, _, err = run("start", "x", "--sub")
    assert code == 1 and "no running timer to start inside" in err
    with pytest.raises(SystemExit):
        run("start", "x", "--sub", "--in", "y")


def test_cli_status_lists_a_tree(run, clock):
    run("start", "session", "-m", "0"); clock.advance(minutes=1)
    run("start", "review", "--sub"); clock.advance(minutes=1)
    run("start", "lone")
    lines = run("status")[1].splitlines()
    assert lines[0].startswith("session [running]")
    assert lines[1].startswith("  └ review [running]")
    assert lines[2].startswith("lone [running]")
    assert run("status", "--name", "review")[1].startswith("review [running]")


def test_cli_pause_master_reports_children(run, clock):
    run("start", "session", "-m", "0"); clock.advance(minutes=1)
    run("start", "review", "--sub")
    out = run("pause", "--name", "session")[1]
    assert out.startswith("paused   session") and "paused   review" in out
    out = run("resume")[1]  # default: the master (its child can't resume first)
    assert out.startswith("resumed  session") and "resumed  review" in out


def test_cli_break_reports_what_it_stopped_and_paused(run, clock):
    run("start", "session", "-m", "0"); clock.advance(minutes=1)
    run("start", "pomodoro", "--sub"); clock.advance(minutes=25)
    out = run("break")[1]
    assert "stopped  pomodoro" in out and "paused   session" in out and "started  short break" in out
    clock.advance(minutes=5)
    out = run("stop")[1]
    assert out.startswith("stopped  short break") and "resumed  session" in out


def test_cli_stop_all(run):
    run("start", "a"); run("start", "b")
    out = run("stop", "--all")[1]
    assert out.count("stopped") == 2
    code, _, err = run("stop", "--all")
    assert code == 1 and "no active timer to stop" in err


def test_cli_log_indents_children_and_counts_them_once(run, clock):
    run("start", "session", "-m", "0"); clock.advance(minutes=5)
    run("start", "review", "--sub"); clock.advance(minutes=20)
    run("stop", "--name", "review"); clock.advance(minutes=35)
    run("stop")
    out = run("log")[1]
    assert "session" in out and "└ review" in out
    assert "total 1:00:00 across 2 timer(s)" in out
