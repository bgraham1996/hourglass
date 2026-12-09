"""End-to-end tests for the CLI (app/cli.py): separate `main()` calls share one DB file,
just like separate shell invocations."""

from __future__ import annotations

import datetime as dt
import io
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app.cli import fmt_duration, main

T0 = dt.datetime(2026, 12, 8, 9, 0, tzinfo=dt.UTC)
ROOT = Path(__file__).resolve().parents[2]


class FakeClock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> dt.datetime:
        return self.now

    def advance(self, **kw) -> None:
        self.now += dt.timedelta(**kw)


@pytest.fixture(autouse=True)
def utc_local_time(monkeypatch):
    """Make 'local time' UTC so day boundaries and HH:MM output are deterministic."""
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def run(tmp_path, clock):
    url = f"sqlite:///{tmp_path / 'cli.db'}"

    def _run(*argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = main(["--db", url, *argv], clock=clock, out=out, err=err)
        return code, out.getvalue(), err.getvalue()

    return _run


def test_fmt_duration():
    assert fmt_duration(dt.timedelta(seconds=65)) == "01:05"
    assert fmt_duration(dt.timedelta(hours=1, minutes=2, seconds=3)) == "1:02:03"


def test_no_command_prints_help_when_not_a_terminal(run):
    code, out, _ = run()
    assert code == 0 and "start" in out


class TTYOut(io.StringIO):
    def isatty(self) -> bool:
        return True


@pytest.mark.parametrize("db_flag", [False, True])
def test_no_command_opens_tui_on_a_terminal(tmp_path, clock, monkeypatch, db_flag):
    import app.tui

    calls = []
    monkeypatch.setattr(app.tui, "run", lambda svc, **kw: calls.append((svc, kw)))
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    url = f"sqlite:///{tmp_path / 'bare.db'}"
    if not db_flag:
        monkeypatch.setenv("HOURGLASS_DB_URL", url)
    argv = ["--db", url] if db_flag else []
    assert main(argv, clock=clock, out=TTYOut(), err=io.StringIO()) == 0
    assert len(calls) == 1 and calls[0][1] == {"desktop_notifications": True}
    assert (tmp_path / "bare.db").exists()  # the --db / env database was the one opened


def test_status_with_nothing_running(run):
    assert run("status")[:2] == (0, "no active timer\n")


def test_start_status_pause_resume_stop(run, clock):
    code, out, _ = run("start", "write report", "-m", "30", "-t", "work")
    assert code == 0
    assert out.startswith("started  write report [running]")
    assert "remaining 30:00" in out and "#work" in out

    clock.advance(minutes=10)
    assert "elapsed 10:00 · remaining 20:00" in run("status")[1]

    assert run("pause")[1].startswith("paused   write report [paused]")
    clock.advance(minutes=30)  # paused time doesn't count
    assert "elapsed 10:00" in run("status")[1]

    assert run("resume")[1].startswith("resumed  write report [running]")
    clock.advance(minutes=25)
    assert "OVER by 05:00" in run("status")[1]

    code, out, _ = run("stop")
    assert code == 0 and out.startswith("stopped  write report [done]")
    assert run("status")[1] == "no active timer\n"


def test_errors_go_to_stderr_with_exit_1(run):
    code, out, err = run("pause")
    assert code == 1 and out == "" and "no active timer to pause" in err

    run("start", "a")
    code, _, err = run("start", "b")
    assert code == 1 and "already running" in err


def test_open_ended_timer(run, clock):
    run("start", "explore", "-m", "0")
    clock.advance(minutes=90)
    out = run("status")[1]
    assert "elapsed 1:30:00" in out and "remaining" not in out


def test_log_for_today_and_specific_date(run, clock):
    run("start", "first", "-t", "work"); clock.advance(minutes=25); run("stop")
    clock.advance(minutes=5)
    run("start", "second"); clock.advance(minutes=10)  # still running

    code, out, _ = run("log")
    assert code == 0
    assert "timers for 2026-12-08" in out
    assert "09:00-09:25     25:00  first  #work" in out
    assert "09:30-now       10:00  second  [running]" in out
    assert "total 35:00 across 2 timer(s)" in out

    assert run("log", "--date", "2026-12-07")[1] == "no timers for 2026-12-07\n"
    assert "first" in run("log", "--date", "2026-12-08")[1]


def test_log_days_range(run, clock):
    run("start", "yesterday"); clock.advance(minutes=25); run("stop")
    clock.advance(days=1)
    run("start", "today"); clock.advance(minutes=25); run("stop")
    out = run("log", "--days", "2")[1]
    assert "2026-12-08 → 2026-12-09" in out
    assert "yesterday" in out and "today" in out
    assert "yesterday" not in run("log")[1]


def test_bad_date_is_a_clean_error(run):
    code, _, err = run("log", "--date", "08/12/2026")
    assert code == 1 and "YYYY-MM-DD" in err


def test_tags_command(run, clock):
    assert run("tags")[1] == "no tags yet\n"
    run("start", "a", "-t", "b", "-t", "a"); run("stop")
    assert run("tags")[1] == "a\nb\n"


def test_module_entry_point_runs_outside_pytest(tmp_path):
    """`python -m app` must work without pytest's pythonpath (src/ added by __main__)."""
    env = {"HOURGLASS_DB_URL": f"sqlite:///{tmp_path / 'm.db'}", "PATH": "", "HOME": str(tmp_path)}
    result = subprocess.run(
        [sys.executable, "-m", "app", "status"],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "no active timer\n"


def test_remaining_rounds_up_like_a_countdown(run, clock):
    run("start", "x", "-m", "50")
    clock.advance(seconds=0.4)
    assert "remaining 50:00" in run("status")[1]
    clock.advance(seconds=1)
    assert "remaining 49:59" in run("status")[1]


# ---------------------------------------------------------------- project codes

def test_start_with_project_shows_it(run):
    code, out, _ = run("start", "write", "-P", "HG", "-t", "work")
    assert code == 0
    assert "@HG · #work" in out
    assert "@HG" in run("status")[1]


def test_log_shows_and_filters_by_project(run, clock):
    run("start", "write", "-P", "HG"); clock.advance(minutes=30); run("stop")
    run("start", "deploy", "-P", "ops"); clock.advance(minutes=10); run("stop")
    run("start", "email"); clock.advance(minutes=5); run("stop")

    out = run("log")[1]
    assert "write  @HG" in out and "deploy  @ops" in out
    assert "by project  @HG 30:00 · @ops 10:00 · no project 05:00" in out

    out = run("log", "--project", "HG")[1]
    assert "timers for 2026-12-08 in @HG" in out
    assert "write" in out and "deploy" not in out and "email" not in out
    assert "by project" not in out  # one group: nothing to compare

    assert "no timers for 2026-12-08 in @nope" in run("log", "-P", "nope")[1]


def test_log_without_projects_has_no_breakdown(run, clock):
    run("start", "write"); clock.advance(minutes=5); run("stop")
    assert "by project" not in run("log")[1]


def test_projects_command(run, clock):
    assert "no projects yet" in run("projects")[1]
    run("start", "write", "-P", "HG"); clock.advance(minutes=30); run("stop")
    run("start", "more", "-P", "HG"); clock.advance(minutes=10); run("stop")
    run("start", "deploy", "-P", "client work"); clock.advance(minutes=5); run("stop")
    lines = run("projects")[1].splitlines()
    assert lines[0].startswith("@client work") and "05:00" in lines[0] and "1 timer " in lines[0]
    assert lines[1].startswith("@HG") and "40:00" in lines[1] and "2 timers" in lines[1]
    assert "last 2026-12-08" in lines[1]
