"""The Postgres backend: parameter translation, the adapter, setup safety, and the
app's features end to end on Postgres.

Everything that needs a server is skipped unless HOURGLASS_TEST_PG_URL is set
(run with `uv run --extra db pytest`). Each test works in its own throwaway schema.
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.db import (DatabaseSetupError, database_info, init_database, is_initialised,
                    open_database, schema_tables)
from app.repository import TimerRepository
from app.service import TimerService, tracked_time
from libs.db import connect
from libs.db.postgres import mask_password, translate
from timer import TimerKind, TimerState


# ---------------------------------------------------------------- translation (no server)

@pytest.mark.parametrize("sql, expected", [
    ("SELECT * FROM t WHERE a = :a AND b = :b_2", "SELECT * FROM t WHERE a = %(a)s AND b = %(b_2)s"),
    ("SELECT :x::text", "SELECT %(x)s::text"),
    ("SELECT ':not_a_param', \"col:x\" FROM t", "SELECT ':not_a_param', \"col:x\" FROM t"),
    ("SELECT 'it''s :x' -- :y\n, :z", "SELECT 'it''s :x' -- :y\n, %(z)s"),
    ("SELECT /* :a */ :b", "SELECT /* :a */ %(b)s"),
    ("SELECT '50%' AS p, a % 2 FROM t WHERE x = :x", "SELECT '50%%' AS p, a %% 2 FROM t WHERE x = %(x)s"),
    ("SELECT 'a:b' || :c", "SELECT 'a:b' || %(c)s"),
    ("SELECT 1 WHERE a = ':'", "SELECT 1 WHERE a = ':'"),
])
def test_translate_named(sql, expected):
    assert translate(sql) == expected


def test_translate_positional():
    assert translate("SELECT ? , '?' , ?", positional=True) == "SELECT %s , '?' , %s"
    assert translate("SELECT ?") == "SELECT ?"  # only with positional params


def test_mask_password():
    assert mask_password("postgresql://ben:s3cret@host/db") == "postgresql://ben:***@host/db"
    assert mask_password("postgresql://ben@host/db") == "postgresql://ben@host/db"


def test_connect_rejects_a_schema_for_sqlite():
    with pytest.raises(ValueError, match="only applies to Postgres"):
        connect("sqlite://", schema="x")


# ---------------------------------------------------------------- adapter

def test_bad_schema_name_is_rejected(pg_url):
    from libs.db.postgres import PostgresDatabase

    with pytest.raises(ValueError, match="not a valid schema name"):
        PostgresDatabase(pg_url, schema='x"; DROP TABLE y; --')


def test_params_rows_and_percent(pg_db):
    rows = pg_db.query("SELECT :a::int + 1 AS n, '100%' AS p, :b AS b", {"a": 41, "b": "x:y"})
    assert rows == [{"n": 42, "p": "100%", "b": "x:y"}]
    assert pg_db.query("SELECT ?::int AS n", [7]) == [{"n": 7}]
    assert pg_db.query("SELECT '50%' AS p") == [{"p": "50%"}]  # no params: sent as-is


def test_transactions_roll_back_and_nest(pg_db):
    pg_db.execute("CREATE TABLE t (n int)")
    with pytest.raises(RuntimeError):
        with pg_db.transaction():
            pg_db.execute("INSERT INTO t VALUES (1)")
            with pg_db.transaction():          # joins the outer one
                pg_db.execute("INSERT INTO t VALUES (2)")
            raise RuntimeError("boom")
    assert pg_db.query("SELECT count(*) AS c FROM t") == [{"c": 0}]
    assert not pg_db.in_transaction
    with pg_db.transaction():
        pg_db.execute("INSERT INTO t VALUES (3)")
    assert pg_db.execute("UPDATE t SET n = 4") == 1


def test_repr_hides_the_password(pg_db):
    assert "***" not in repr(pg_db) or ":***@" in repr(pg_db)
    assert "schema=" in repr(pg_db)


# ---------------------------------------------------------------- setup safety

def test_open_refuses_until_initialised(pg_url, pg_schema):
    with pytest.raises(DatabaseSetupError, match="run `hourglass db init`"):
        open_database(pg_url, schema=pg_schema)
    db = connect(pg_url, schema=pg_schema)
    assert not is_initialised(db) and schema_tables(db) == []   # opening created nothing
    assert [m.version for m in init_database(db)] == [5, 6]
    info = database_info(db)
    assert (info.backend, info.schema, info.initialised, info.version, info.pending) == (
        "postgres", pg_schema, True, 6, [])
    db.close()
    open_database(pg_url, schema=pg_schema).close()            # now it opens


def test_init_refuses_someone_elses_schema(pg_url, pg_schema):
    db = connect(pg_url, schema=pg_schema)
    db.execute("CREATE TABLE customers (id int)")
    with pytest.raises(DatabaseSetupError, match="already has tables \\(customers\\)"):
        init_database(db)
    assert schema_tables(db) == ["customers"]
    db.close()


def test_init_needs_a_schema_to_use(pg_url):
    """No configured schema and nothing usable on the search_path: refuse, create nothing."""
    db = connect(pg_url)
    db.execute("SET search_path TO hg_test_nowhere_at_all")
    with pytest.raises(DatabaseSetupError, match="no schema to use"):
        init_database(db)
    assert db.query("SELECT to_regnamespace('hg_test_nowhere_at_all') IS NULL AS gone") == [
        {"gone": True}]
    db.close()


def test_init_is_repeatable(pg_db):
    assert init_database(pg_db) == []


def test_native_types(pg_db):
    svc = TimerService(TimerRepository(pg_db))
    svc.start("x", project="HG")
    svc.save_template("t", tags=["a"], child=True)
    types = pg_db.query(
        "SELECT pg_typeof(t.id)::text AS id, pg_typeof(s.started_at)::text AS ts, "
        "pg_typeof(m.child)::text AS child, pg_typeof(m.tags)::text AS tags "
        "FROM timers t JOIN timer_segments s ON s.timer_id = t.id, templates m")
    assert types == [{"id": "uuid", "ts": "timestamp with time zone", "child": "boolean",
                      "tags": "jsonb"}]


# ---------------------------------------------------------------- the app on Postgres

class FakeClock:
    def __init__(self) -> None:
        self.now = dt.datetime(2026, 12, 8, 9, 0, tzinfo=dt.UTC)

    def __call__(self) -> dt.datetime:
        return self.now

    def advance(self, **kw) -> None:
        self.now += dt.timedelta(**kw)


def test_features_end_to_end(pg_db):
    clock = FakeClock()
    svc = TimerService(TimerRepository(pg_db, clock=clock))
    master = svc.start("session", minutes=0, project="HG", tags=["deep"])
    clock.advance(minutes=5)
    child = svc.start("review", minutes=20, parent=master.id)
    clock.advance(minutes=10)
    brk = svc.start_break()
    assert svc.repo.get(master.id).state is TimerState.PAUSED
    clock.advance(minutes=5)
    svc.stop(str(brk.id))
    assert svc.repo.get(child.id).state is TimerState.RUNNING
    clock.advance(minutes=15)
    svc.stop(str(master.id))

    today = svc.log(*svc.day_bounds(dt.date(2026, 12, 8)))
    assert [t.name for t in today] == ["session", "review", "break"]
    assert tracked_time([t for t in today if t.kind is TimerKind.FOCUS]) == dt.timedelta(minutes=30)
    assert svc.repo.get(child.id).project == "HG"
    assert [p.code for p in svc.projects()] == ["HG"] and svc.tags() == ["deep"]

    svc.save_template("rev", minutes=25, tags=["code"], child=True, quick_key="r")
    started = svc.start_template("rev", tags=["extra"])
    assert sorted(started.tags) == ["code", "extra"]
    assert svc.template("rev").minutes == 25

    import time
    totals, first, end = svc.activity(1)
    assert sum(totals.values(), dt.timedelta()) >= dt.timedelta(minutes=30)


# ---------------------------------------------------------------- CLI

def test_cli_db_info_on_sqlite(tmp_path):
    import io

    from app.cli import main

    url = f"sqlite:///{tmp_path / 'h.db'}"
    out = io.StringIO()
    assert main(["--db", url, "db", "info"], out=out, err=io.StringIO()) == 0
    assert "backend   sqlite" in out.getvalue() and "not set up" in out.getvalue()
    out = io.StringIO()
    main(["--db", url, "db", "init"], out=out, err=io.StringIO())
    assert "set up hourglass in the database: applied 001_init" in out.getvalue()
    out = io.StringIO()
    main(["--db", url, "db", "info"], out=out, err=io.StringIO())
    assert "up to date" in out.getvalue()


def test_cli_db_on_postgres(pg_url, pg_schema, isolated_config):
    import io

    from app.cli import main

    isolated_config.write_text(f'[database]\nschema = "{pg_schema}"\n')
    url = pg_url

    def run(*argv):
        out, err = io.StringIO(), io.StringIO()
        code = main(["--db", url, *argv], out=out, err=err)
        return code, out.getvalue(), err.getvalue()

    code, _, err = run("status")
    assert code == 1 and "run `hourglass db init`" in err
    assert f"schema    {pg_schema}" in run("db", "info")[1]
    assert (f"set up hourglass in schema '{pg_schema}': applied 005_baseline, 006_timer_log"
            in run("db", "init")[1])
    assert "already set up" in run("db", "init")[1]
    assert "started  write" in run("start", "write", "-P", "HG")[1]


def test_cli_masks_passwords_in_errors(tmp_path):
    import io

    from app.cli import main

    err = io.StringIO()
    code = main(["--db", "postgresql://ben:s3cret@127.0.0.1:1/nope?connect_timeout=1", "status"],
                out=io.StringIO(), err=err)
    assert code == 1 and "ben:***@" in err.getvalue() and "s3cret" not in err.getvalue()
