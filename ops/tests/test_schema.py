"""Tests for hourglass's own schema (app/migrations) applied via open_database()."""

from __future__ import annotations

import uuid

import pytest

from app.db import MIGRATIONS_DIR, open_database
from libs.db import current_version
from libs.db.migrate import discover


@pytest.fixture
def db():
    database = open_database("sqlite://")
    yield database
    database.close()


def _new_timer(db, **over) -> str:
    row = {"id": str(uuid.uuid4()), "name": "focus", "state": "new", "planned_seconds": 1500}
    row.update(over)
    db.execute(
        "INSERT INTO timers (id, name, state, planned_seconds) "
        "VALUES (:id, :name, :state, :planned_seconds)",
        row,
    )
    return row["id"]


def test_open_database_migrates_to_latest(db):
    assert current_version(db) == discover(MIGRATIONS_DIR)[-1].version
    tables = {r["name"] for r in db.query("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"timers", "timer_segments", "tags", "timer_tags", "schema_version"} <= tables


def test_reopening_file_database_does_not_reapply(tmp_path):
    url = f"sqlite:///{tmp_path / 'h.db'}"
    open_database(url).close()
    db = open_database(url)
    try:
        assert db.query("SELECT COUNT(*) AS n FROM schema_version")[0]["n"] == current_version(db)
    finally:
        db.close()


def test_state_is_constrained(db):
    with pytest.raises(Exception):
        _new_timer(db, state="on")


def test_planned_seconds_non_negative(db):
    with pytest.raises(Exception):
        _new_timer(db, planned_seconds=-1)


def test_segments_require_existing_timer_and_cascade(db):
    with pytest.raises(Exception):
        db.execute(
            "INSERT INTO timer_segments (timer_id, started_at) VALUES ('missing', '2026-01-01')"
        )
    tid = _new_timer(db)
    db.execute(
        "INSERT INTO timer_segments (timer_id, started_at, ended_at) VALUES (:t, :s, :e)",
        {"t": tid, "s": "2026-12-08T09:00:00.000000+00:00", "e": "2026-12-08T09:25:00.000000+00:00"},
    )
    db.execute("DELETE FROM timers WHERE id = :t", {"t": tid})
    assert db.query("SELECT COUNT(*) AS n FROM timer_segments")[0]["n"] == 0


def test_segment_cannot_end_before_it_starts(db):
    tid = _new_timer(db)
    with pytest.raises(Exception):
        db.execute(
            "INSERT INTO timer_segments (timer_id, started_at, ended_at) VALUES (:t, :s, :e)",
            {"t": tid, "s": "2026-12-08T10:00:00.000000+00:00", "e": "2026-12-08T09:00:00.000000+00:00"},
        )


def test_tags_unique_and_links_cascade(db):
    tid = _new_timer(db)
    tag = str(uuid.uuid4())
    db.execute("INSERT INTO tags (id, name) VALUES (:id, 'focus')", {"id": tag})
    with pytest.raises(Exception):
        db.execute("INSERT INTO tags (id, name) VALUES (:id, 'focus')", {"id": str(uuid.uuid4())})
    db.execute("INSERT INTO timer_tags (timer_id, tag_id) VALUES (:t, :g)", {"t": tid, "g": tag})
    db.execute("DELETE FROM tags WHERE id = :g", {"g": tag})
    assert db.query("SELECT COUNT(*) AS n FROM timer_tags")[0]["n"] == 0
