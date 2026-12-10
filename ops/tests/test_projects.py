"""Project codes: the model helper, migration 003, the repository and the service."""

from __future__ import annotations

import datetime as dt
import shutil
import uuid

import pytest

from app.db import MIGRATIONS_DIR, open_database
from app.repository import TimerRepository
from app.service import TimerService
from libs.db import connect, current_version, migrate
from timer import Timer, normalise_project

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
def db():
    database = open_database("sqlite://")
    yield database
    database.close()


@pytest.fixture
def repo(db, clock):
    return TimerRepository(db, clock=clock)


@pytest.fixture
def svc(repo):
    return TimerService(repo)


# ---------------------------------------------------------------- model

@pytest.mark.parametrize("raw, expected", [
    ("HG", "HG"),
    ("  client work ", "client work"),   # free text: inner spaces and case are kept
    ("hg", "hg"),
    ("", None),
    ("   ", None),
    (None, None),
])
def test_normalise_project(raw, expected):
    assert normalise_project(raw) == expected


def test_timer_has_no_project_by_default():
    assert Timer().project is None


# ---------------------------------------------------------------- schema

def test_migration_gives_existing_timers_no_project(tmp_path):
    """A database made before 003 upgrades cleanly; its timers get project NULL."""
    old = tmp_path / "old_migrations"
    old.mkdir()
    for f in sorted(MIGRATIONS_DIR.glob("00[12]_*.sql")):
        shutil.copy(f, old / f.name)
    url = f"sqlite:///{tmp_path / 'h.db'}"
    db = connect(url)
    migrate(db, old)
    tid = str(uuid.uuid4())
    db.execute("INSERT INTO timers (id, name, state) VALUES (:id, 'old', 'done')", {"id": tid})
    db.close()

    db = open_database(url)  # applies 003+
    try:
        assert current_version(db) >= 3
        assert db.query("SELECT project_code FROM timers WHERE id = :id", {"id": tid}) == [
            {"project_code": None}]
        assert db.query("SELECT COUNT(*) AS n FROM projects")[0]["n"] == 0
    finally:
        db.close()


def test_project_code_must_exist(db):
    with pytest.raises(Exception):
        db.execute("INSERT INTO timers (id, name, state, project_code) "
                   "VALUES (:id, 'x', 'new', 'nope')", {"id": str(uuid.uuid4())})


def test_archived_is_a_flag(db):
    with pytest.raises(Exception):
        db.execute("INSERT INTO projects (code, archived) VALUES ('HG', 2)")


# ---------------------------------------------------------------- repository

def test_project_round_trip_and_created_once(repo, db, clock):
    a = Timer(name="a", project="HG", clock=clock)
    b = Timer(name="b", project="HG", clock=clock)
    repo.save(a)
    repo.save(b)
    assert repo.get(a.id).project == "HG"
    assert db.query("SELECT code FROM projects") == [{"code": "HG"}]


def test_project_is_trimmed_and_blank_means_none(repo, clock):
    a = Timer(name="a", project="  HG ", clock=clock)
    b = Timer(name="b", project="  ", clock=clock)
    repo.save(a)
    repo.save(b)
    assert repo.get(a.id).project == "HG"
    assert repo.get(b.id).project is None


def test_project_codes_are_case_sensitive(repo, db, clock):
    repo.save(Timer(name="a", project="HG", clock=clock))
    repo.save(Timer(name="b", project="hg", clock=clock))
    assert sorted(r["code"] for r in db.query("SELECT code FROM projects")) == ["HG", "hg"]


def test_changing_a_timers_project_keeps_the_old_code(repo, db, clock):
    t = Timer(name="a", project="HG", clock=clock)
    repo.save(t)
    t.project = None
    repo.save(t)
    assert repo.get(t.id).project is None
    assert db.query("SELECT code FROM projects") == [{"code": "HG"}]


def test_list_projects_totals_and_order(repo, clock):
    assert repo.list_projects() == []

    old = Timer(name="old", project="OPS", clock=clock)
    old.start(); clock.advance(minutes=10); old.stop()
    repo.save(old)

    clock.advance(hours=1)
    first = Timer(name="first", project="HG", clock=clock)
    first.start(); clock.advance(minutes=20); first.pause()
    clock.advance(minutes=30)  # paused time doesn't count
    first.resume(); clock.advance(minutes=5); first.stop()
    repo.save(first)

    running = Timer(name="running", project="HG", clock=clock)
    running.start()
    repo.save(running)
    clock.advance(minutes=15)  # an open segment counts up to now

    repo.save(Timer(name="never started", project="IDEA", clock=clock))

    hg, ops, idea = repo.list_projects()
    assert (hg.code, hg.timers, hg.elapsed) == ("HG", 2, dt.timedelta(minutes=40))
    assert hg.last_used == running.started_at
    assert (ops.code, ops.timers, ops.elapsed) == ("OPS", 1, dt.timedelta(minutes=10))
    assert (idea.code, idea.timers, idea.elapsed, idea.last_used) == ("IDEA", 1, dt.timedelta(), None)


# ---------------------------------------------------------------- service

def test_start_with_project(svc):
    t = svc.start("write", project=" HG ")
    assert t.project == "HG"
    assert svc.current().project == "HG"
    assert [p.code for p in svc.projects()] == ["HG"]


def test_breaks_have_no_project(svc):
    svc.start("write", project="HG")
    assert svc.start_break().project is None


def test_list_projects_counts_children_and_overlaps_once(repo, clock):
    """`projects` uses tracked time: a same-project child is part of its master's time."""
    master = Timer(name="session", project="HG", clock=clock)
    master.start(); repo.save(master)
    clock.advance(minutes=10)
    child = Timer(name="review", project="HG", parent_id=master.id, clock=clock)
    child.start(); repo.save(child)
    other = Timer(name="ops bit", project="ops", parent_id=master.id, clock=clock)
    other.start(); repo.save(other)
    side = Timer(name="parallel", project="HG", clock=clock)   # unrelated, overlapping
    side.start(); repo.save(side)
    clock.advance(minutes=20)
    for t in (child, other, side, master):
        t.stop(); repo.save(t)
    by_code = {p.code: p for p in repo.list_projects()}
    assert by_code["HG"].elapsed == dt.timedelta(minutes=30) and by_code["HG"].timers == 3
    assert by_code["ops"].elapsed == dt.timedelta(minutes=20)  # its master is another project's
