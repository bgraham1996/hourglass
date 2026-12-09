"""hourglass command-line interface (stdlib argparse).

    hourglass start "write report" -m 50 -t work -t writing
    hourglass break [--short | --long] [-m MINUTES]
    hourglass status
    hourglass pause | resume | stop
    hourglass log [--date YYYY-MM-DD | --days N]
    hourglass tags
    hourglass config       # effective settings (break lengths etc.) and the config file path
    hourglass tui          # live view (Textual)
    hourglass              # no command: the live view too (help if not on a terminal)

Global `--db URL` overrides `HOURGLASS_DB_URL` / the default database file. Timer lengths
and the pomodoro cycle come from the config file (see app/config.py).
Times are stored in UTC and shown in local time.
"""

from __future__ import annotations

import argparse
import datetime as dt
import math
import sys
from collections.abc import Callable
from typing import TextIO

from app.config import ConfigError, config_path, load_settings
from app.db import open_database
from app.repository import TimerRepository
from app.service import TimerError, TimerService
from timer import Timer, TimerKind, TimerState, utcnow


# --------------------------------------------------------------------------- #
# formatting
# --------------------------------------------------------------------------- #

def fmt_duration(value: dt.timedelta) -> str:
    total = int(value.total_seconds())
    hours, rest = divmod(total, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"


def fmt_remaining(value: dt.timedelta) -> str:
    """Remaining time rounded *up* to the second, like a countdown (25:00 right after start)."""
    return fmt_duration(dt.timedelta(seconds=math.ceil(value.total_seconds())))


def fmt_local(value: dt.datetime | None) -> str:
    return "-" if value is None else value.astimezone().strftime("%H:%M")


def describe(timer: Timer) -> str:
    parts = [f"{timer.name} [{timer.state}]", f"elapsed {fmt_duration(timer.elapsed)}"]
    if timer.planned_duration is not None:
        if timer.overrun:
            over = timer.elapsed - timer.planned_duration
            parts.append(f"OVER by {fmt_duration(over)} (planned {fmt_duration(timer.planned_duration)})")
        else:
            parts.append(f"remaining {fmt_remaining(timer.remaining)}")
    if timer.tags:
        parts.append("#" + " #".join(timer.tags))
    parts.append(f"id {str(timer.id)[:8]}")
    return " · ".join(parts)


# --------------------------------------------------------------------------- #
# commands
# --------------------------------------------------------------------------- #

def _start_reporting(svc: TimerService, out: TextIO, start: Callable[[], Timer]) -> int:
    """Run a start call, also reporting the timer it auto-stopped (a break, or the focus before a break)."""
    before = svc.current()
    timer = start()
    if before is not None:
        stopped = svc.repo.get(before.id)
        if stopped is not None and stopped.state is TimerState.DONE:
            print(f"stopped  {describe(stopped)}", file=out)
    print(f"started  {describe(timer)}", file=out)
    return 0


def cmd_start(svc: TimerService, args: argparse.Namespace, out: TextIO) -> int:
    if args.minutes is None:  # not given: the configured focus length
        return _start_reporting(svc, out, lambda: svc.start(args.name, tags=args.tag))
    return _start_reporting(svc, out, lambda: svc.start(args.name, args.minutes, args.tag))


def cmd_break(svc: TimerService, args: argparse.Namespace, out: TextIO) -> int:
    return _start_reporting(svc, out, lambda: svc.start_break(args.kind, args.minutes))


def _transition(action: str) -> Callable[[TimerService, argparse.Namespace, TextIO], int]:
    def run(svc: TimerService, args: argparse.Namespace, out: TextIO) -> int:
        timer = getattr(svc, action)(args.id)
        label = {"pause": "paused", "resume": "resumed", "stop": "stopped"}[action]
        print(f"{label:<8} {describe(timer)}", file=out)
        return 0

    return run


def cmd_status(svc: TimerService, args: argparse.Namespace, out: TextIO) -> int:
    timer = svc.current(args.id)
    print(describe(timer) if timer else "no active timer", file=out)
    return 0


def log_line(t: Timer) -> str:
    """One timer as a log row: `09:00-09:25     25:00  name  #tags  [state]`.

    A timer that hasn't ended shows `09:30-now  ` so the columns stay aligned.
    """
    tags = ("  #" + " #".join(t.tags)) if t.tags else ""
    state = "" if t.state is TimerState.DONE else f"  [{t.state}]"
    end = fmt_local(t.ended_at) if t.ended_at else "now"
    return (f"{fmt_local(t.started_at)}-{end:<5}  "
            f"{fmt_duration(t.elapsed):>8}  {t.name}{tags}{state}")


def cmd_log(svc: TimerService, args: argparse.Namespace, out: TextIO) -> int:
    if args.date:
        try:
            first = dt.date.fromisoformat(args.date)
        except ValueError:
            raise TimerError(f"--date must be YYYY-MM-DD, got {args.date!r}") from None
        days = 1
    else:
        days = args.days
        first = svc.repo.clock().astimezone().date() - dt.timedelta(days=days - 1)
    start, end = svc.day_bounds(first, days)  # days are local days

    timers = svc.log(start, end)
    label = first.isoformat() if days == 1 else f"{first.isoformat()} → {(first + dt.timedelta(days=days - 1)).isoformat()}"
    if not timers:
        print(f"no timers for {label}", file=out)
        return 0

    print(f"timers for {label}", file=out)
    for t in timers:
        print(f"  {log_line(t)}", file=out)
    print(f"  {totals_line(timers)}", file=out)
    return 0


def totals_line(timers: list[Timer]) -> str:
    """`total 35:00 across 2 timer(s)`, plus a focus/break split when there were breaks."""
    total = sum((t.elapsed for t in timers), dt.timedelta())
    line = f"total {fmt_duration(total)} across {len(timers)} timer(s)"
    breaks = [t for t in timers if t.kind.is_break]
    if breaks:
        rest = sum((t.elapsed for t in breaks), dt.timedelta())
        line += f" · focus {fmt_duration(total - rest)} · breaks {fmt_duration(rest)}"
    return line


def cmd_tags(svc: TimerService, args: argparse.Namespace, out: TextIO) -> int:
    tags = svc.tags()
    print("\n".join(tags) if tags else "no tags yet", file=out)
    return 0


def cmd_config(svc: TimerService | None, args: argparse.Namespace, out: TextIO) -> int:
    path = config_path()
    note = "" if path.exists() else "  (not found — using defaults)"
    print(f"# config file: {path}{note}", file=out)
    print(args.settings.to_toml(), file=out)
    return 0


def cmd_tui(svc: TimerService, args: argparse.Namespace, out: TextIO) -> int:
    from app.tui import run  # lazy: keep plain CLI commands from importing Textual

    run(svc, desktop_notifications=not args.no_notify)
    return 0


# --------------------------------------------------------------------------- #
# parser / entry point
# --------------------------------------------------------------------------- #

def _positive_days(value: str) -> int:
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("--days must be at least 1")
    return n


def _isatty(stream: TextIO) -> bool:
    try:
        return stream.isatty()
    except (AttributeError, ValueError):  # no isatty, or a closed stream
        return False


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hourglass", description="A pomodoro-style timer. "
                                     "Run with no command to open the live view (same as `tui`).")
    parser.add_argument("--db", metavar="URL", help="database URL (overrides HOURGLASS_DB_URL)")
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    p = sub.add_parser("start", help="start a focus timer (ends an active break)")
    p.add_argument("name", nargs="?", default="focus", help="what you're working on")
    p.add_argument("-m", "--minutes", type=float, default=None,
                   help="planned length (default: focus_minutes from config, 25 out of the box; "
                        "0 = open-ended)")
    p.add_argument("-t", "--tag", action="append", default=[], help="tag (repeatable)")
    p.set_defaults(func=cmd_start)

    for action, help_text in (("pause", "pause the active timer"),
                              ("resume", "resume the paused timer"),
                              ("stop", "finish the active timer")):
        p = sub.add_parser(action, help=help_text)
        p.add_argument("--id", help="id prefix, if several timers are active")
        p.set_defaults(func=_transition(action))

    p = sub.add_parser("break", help="take a break (stops the active focus timer)",
                       description="Start a break: short by default, long after every N finished "
                                   "focus timers today (5 / 15 min and N=4 out of the box; see "
                                   "`hourglass config`). An active focus timer is stopped first.")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--short", dest="kind", action="store_const", const=TimerKind.SHORT_BREAK,
                   help="force a short break")
    g.add_argument("--long", dest="kind", action="store_const", const=TimerKind.LONG_BREAK,
                   help="force a long break")
    p.add_argument("-m", "--minutes", type=float, help="override the break length")
    p.set_defaults(func=cmd_break, kind=None)

    p = sub.add_parser("status", help="show the active timer")
    p.add_argument("--id", help="id prefix, if several timers are active")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("log", help="list timers for a day or range")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--date", help="a single local date, YYYY-MM-DD")
    g.add_argument("--days", type=_positive_days, default=1, help="today and the N-1 days before")
    p.set_defaults(func=cmd_log)

    sub.add_parser("tags", help="list known tags").set_defaults(func=cmd_tags)
    sub.add_parser("config", help="show effective settings and the config file path").set_defaults(
        func=cmd_config, needs_db=False)
    p = sub.add_parser("tui", help="open the live timer view")
    p.add_argument("--no-notify", action="store_true",
                   help="no desktop notification when a timer's plan is up")
    p.set_defaults(func=cmd_tui)
    return parser


def main(argv: list[str] | None = None, *, clock: Callable[[], dt.datetime] = utcnow,
         out: TextIO | None = None, err: TextIO | None = None) -> int:
    out = out or sys.stdout
    err = err or sys.stderr
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        # Bare `hourglass` opens the live view, but only on a real terminal: piped or
        # captured output (scripts, tests) gets the help text instead of a TUI.
        if not (_isatty(out) and sys.stdin.isatty()):
            parser.print_help(out)
            return 0
        args = parser.parse_args([*(["--db", args.db] if args.db else []), "tui"])

    try:
        args.settings = load_settings()
    except ConfigError as exc:
        print(f"hourglass: {exc}", file=err)
        return 1
    if not getattr(args, "needs_db", True):
        return args.func(None, args, out)

    db = open_database(args.db)
    try:
        svc = TimerService(TimerRepository(db, clock=clock), args.settings)
        return args.func(svc, args, out)
    except TimerError as exc:
        print(f"hourglass: {exc}", file=err)
        return 1
    finally:
        db.close()
