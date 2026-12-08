"""Tests for the SQLite helper in `libs.db` — chiefly transaction semantics."""

from __future__ import annotations

import pytest

from libs.db import SQLite


@pytest.fixture
def db(tmp_path):
    database = SQLite(tmp_path / "test.db")
    database.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT NOT NULL)")
    yield database
    database.close()


def _count(path) -> int:
    """Count rows through a *separate* connection, so we only see committed data."""
    other = SQLite(path)
    try:
        return other.query("SELECT COUNT(*) AS n FROM t")[0]["n"]
    finally:
        other.close()


def test_execute_outside_transaction_is_committed(db, tmp_path):
    db.execute("INSERT INTO t (v) VALUES (?)", ("a",))
    assert _count(tmp_path / "test.db") == 1


def test_transaction_rolls_back_every_statement_on_error(db, tmp_path):
    with pytest.raises(RuntimeError):
        with db.transaction():
            db.execute("INSERT INTO t (v) VALUES (?)", ("a",))
            db.execute("INSERT INTO t (v) VALUES (?)", ("b",))
            raise RuntimeError("boom")
    assert db.query("SELECT COUNT(*) AS n FROM t")[0]["n"] == 0
    assert _count(tmp_path / "test.db") == 0


def test_transaction_not_visible_to_others_until_commit(db, tmp_path):
    with db.transaction():
        db.execute("INSERT INTO t (v) VALUES (?)", ("a",))
        assert _count(tmp_path / "test.db") == 0
    assert _count(tmp_path / "test.db") == 1


def test_nested_transaction_joins_outer(db, tmp_path):
    with pytest.raises(RuntimeError):
        with db.transaction():
            db.execute("INSERT INTO t (v) VALUES (?)", ("outer",))
            with db.transaction():
                db.execute("INSERT INTO t (v) VALUES (?)", ("inner",))
            raise RuntimeError("boom")
    assert _count(tmp_path / "test.db") == 0


def test_transaction_yields_connection_usable_directly(db, tmp_path):
    with db.transaction() as conn:
        conn.execute("INSERT INTO t (v) VALUES (?)", ("a",))
    assert _count(tmp_path / "test.db") == 1


def test_failed_commit_rolls_back_and_leaves_no_open_transaction(tmp_path):
    db = SQLite(tmp_path / "fk.db")
    db.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY)")
    db.execute(
        "CREATE TABLE child (id INTEGER PRIMARY KEY, "
        "parent_id INTEGER REFERENCES parent(id) DEFERRABLE INITIALLY DEFERRED)"
    )
    with pytest.raises(Exception):
        with db.transaction():
            db.execute("INSERT INTO child (parent_id) VALUES (999)")  # fails only at COMMIT
    assert not db._conn.in_transaction
    assert db.query("SELECT COUNT(*) AS n FROM child")[0]["n"] == 0
    db.close()


def test_in_memory_database_works():
    mem = SQLite()
    mem.execute("CREATE TABLE t (v TEXT)")
    with mem.transaction():
        mem.execute("INSERT INTO t VALUES ('x')")
    assert mem.query("SELECT v FROM t")[0]["v"] == "x"
    mem.close()
