"""Tests for the SQLite helper in `libs.db` — chiefly transaction semantics."""

from __future__ import annotations

import pytest

from libs.db import Database, SQLiteDatabase


@pytest.fixture
def db(tmp_path):
    database = SQLiteDatabase(tmp_path / "test.db")
    database.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT NOT NULL)")
    yield database
    database.close()


def _count(path) -> int:
    """Count rows through a *separate* connection, so we only see committed data."""
    other = SQLiteDatabase(path)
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


def test_transaction_yields_the_database(db, tmp_path):
    with db.transaction() as tx:
        tx.execute("INSERT INTO t (v) VALUES (?)", ("a",))
    assert _count(tmp_path / "test.db") == 1


def test_failed_commit_rolls_back_and_leaves_no_open_transaction(tmp_path):
    db = SQLiteDatabase(tmp_path / "fk.db")
    db.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY)")
    db.execute(
        "CREATE TABLE child (id INTEGER PRIMARY KEY, "
        "parent_id INTEGER REFERENCES parent(id) DEFERRABLE INITIALLY DEFERRED)"
    )
    with pytest.raises(Exception):
        with db.transaction():
            db.execute("INSERT INTO child (parent_id) VALUES (999)")  # fails only at COMMIT
    assert not db.in_transaction
    assert db.query("SELECT COUNT(*) AS n FROM child")[0]["n"] == 0
    db.close()


def test_in_memory_database_works():
    mem = SQLiteDatabase()
    mem.execute("CREATE TABLE t (v TEXT)")
    with mem.transaction():
        mem.execute("INSERT INTO t VALUES ('x')")
    assert mem.query("SELECT v FROM t")[0]["v"] == "x"
    mem.close()


def test_satisfies_database_protocol():
    with SQLiteDatabase() as db:
        assert isinstance(db, Database)


def test_rows_are_plain_dicts_and_named_params_work(db):
    db.execute("INSERT INTO t (v) VALUES (:v)", {"v": "named"})
    rows = db.query("SELECT id, v FROM t WHERE v = :v", {"v": "named"})
    assert rows == [{"id": 1, "v": "named"}]
    assert type(rows[0]) is dict


def test_execute_returns_rowcount(db):
    db.execute("INSERT INTO t (v) VALUES ('a'), ('b'), ('c')")
    assert db.execute("UPDATE t SET v = 'z' WHERE v != 'a'") == 2


def test_query_supports_returning(db):
    rows = db.query("INSERT INTO t (v) VALUES (:v) RETURNING id, v", {"v": "r"})
    assert rows == [{"id": 1, "v": "r"}]
