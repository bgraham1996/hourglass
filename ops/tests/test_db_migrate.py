"""Tests for the generic migration runner (libs.db.migrate)."""

from __future__ import annotations

import pytest

from libs.db import MigrationError, SQLiteDatabase, current_version, migrate, split_statements


@pytest.fixture
def db():
    database = SQLiteDatabase()
    yield database
    database.close()


def _write(directory, name, sql):
    (directory / name).write_text(sql)


def _tables(db) -> set[str]:
    rows = db.query("SELECT name FROM sqlite_master WHERE type = 'table'")
    return {r["name"] for r in rows}


# ---------------------------------------------------------------- splitting

def test_split_basic_and_drops_comment_only_chunks():
    sql = "-- header\nCREATE TABLE a (x INT);\n\n/* block */\nCREATE TABLE b (y INT);\n-- trailing\n"
    stmts = split_statements(sql)
    assert len(stmts) == 2
    assert stmts[0].endswith("CREATE TABLE a (x INT);")
    assert stmts[1].endswith("CREATE TABLE b (y INT);")


def test_split_respects_semicolons_in_strings_and_triggers():
    sql = (
        "INSERT INTO t VALUES ('a;b');\n"
        "CREATE TRIGGER trg AFTER INSERT ON t BEGIN\n"
        "  UPDATE t SET v = 'x;y';\n"
        "END;\n"
    )
    stmts = split_statements(sql)
    assert len(stmts) == 2
    assert "'a;b'" in stmts[0]
    assert stmts[1].startswith("CREATE TRIGGER") and stmts[1].endswith("END;")


def test_split_rejects_unterminated_statement():
    with pytest.raises(MigrationError):
        split_statements("CREATE TABLE a (x INT)")


# ---------------------------------------------------------------- running

def test_fresh_database_is_version_zero(db):
    assert current_version(db) == 0


def test_applies_in_version_order_and_records(db, tmp_path):
    _write(tmp_path, "002_second.sql", "ALTER TABLE a ADD COLUMN y INT;")
    _write(tmp_path, "001_first.sql", "CREATE TABLE a (x INT);")
    _write(tmp_path, "README.md", "not a migration")
    applied = migrate(db, tmp_path)
    assert [m.version for m in applied] == [1, 2]
    assert current_version(db) == 2
    rows = db.query("SELECT version, name FROM schema_version ORDER BY version")
    assert rows == [{"version": 1, "name": "first"}, {"version": 2, "name": "second"}]
    db.execute("INSERT INTO a (x, y) VALUES (1, 2)")


def test_rerun_is_a_noop(db, tmp_path):
    _write(tmp_path, "001_first.sql", "CREATE TABLE a (x INT);")
    assert len(migrate(db, tmp_path)) == 1
    assert migrate(db, tmp_path) == []


def test_only_new_migrations_apply(db, tmp_path):
    _write(tmp_path, "001_first.sql", "CREATE TABLE a (x INT);")
    migrate(db, tmp_path)
    _write(tmp_path, "002_second.sql", "CREATE TABLE b (y INT);")
    assert [m.version for m in migrate(db, tmp_path)] == [2]
    assert {"a", "b"} <= _tables(db)


def test_failed_migration_rolls_back_only_itself(db, tmp_path):
    _write(tmp_path, "001_ok.sql", "CREATE TABLE a (x INT);")
    _write(tmp_path, "002_bad.sql", "CREATE TABLE b (y INT);\nINSERT INTO nope VALUES (1);")
    with pytest.raises(MigrationError, match=r"002_bad\.sql"):
        migrate(db, tmp_path)
    assert current_version(db) == 1
    assert "a" in _tables(db)
    assert "b" not in _tables(db)  # first statement of the bad migration rolled back too
    assert not db.in_transaction


def test_duplicate_versions_rejected(db, tmp_path):
    _write(tmp_path, "001_a.sql", "CREATE TABLE a (x INT);")
    _write(tmp_path, "1_b.sql", "CREATE TABLE b (x INT);")
    with pytest.raises(MigrationError, match="duplicate"):
        migrate(db, tmp_path)
    assert current_version(db) == 0


def test_database_ahead_of_files_is_rejected(db, tmp_path):
    _write(tmp_path, "001_a.sql", "CREATE TABLE a (x INT);")
    _write(tmp_path, "002_b.sql", "CREATE TABLE b (x INT);")
    migrate(db, tmp_path)
    (tmp_path / "002_b.sql").unlink()
    with pytest.raises(MigrationError, match="older build"):
        migrate(db, tmp_path)
