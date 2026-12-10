"""hourglass command-line interface (stdlib argparse).

    hourglass start "write report" -m 50 -t work -t writing -P HG
    hourglass start "review PR" --sub          # inside the newest running timer (or --in REF)
    hourglass start -T deep                    # from a template (other options override it)
    hourglass templates [add | edit | save | rm | export]
    hourglass break [--short | --long] [-m MINUTES]
    hourglass status                           # every active timer, children indented
    hourglass pause | resume | stop [--id PREFIX | --name NAME]   # default: the newest one
    hourglass stop --all
    hourglass log [--date YYYY-MM-DD | --days N] [--project CODE]
    hourglass tags
    hourglass projects     # project codes with timer counts and total time
    hourglass activity [--weeks N] [-P CODE] [-t TAG]   # GitHub-style heatmap of tracked time
    hourglass config       # effective settings (break lengths etc.) and the config file path
    hourglass db info | init | migrate [--dry-run] | copy --to URL
                           # which database; set up / upgrade Postgres; move your history
    hourglass tui          # live view (Textual)
    hourglass              # no command: the live view too (help if not on a terminal)

Global `--db URL` overrides `HOURGLASS_DB_URL` / the default database file. The mode (free
or pomodoro), timer lengths and the pomodoro cycle come from the config file (see app/config.py).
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
from app.db import (
    DB_URL_ENV,
    DatabaseSetupError,
    copy_database,
    database_info,
    database_url,
    init_database,
    open_database,
    pending_migrations,
)
from app.repository import TimerRepository
from app.service import TimerError, TimerService, tracked_time, tree_order
from timer import Timer, TimerKind, TimerState, normalise_project, utcnow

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


def describe(timer: Timer, parent: Timer | None = None) -> str:
    parts = [f"{timer.name} [{timer.state}]", f"elapsed {fmt_duration(timer.elapsed)}"]
    if timer.planned_duration is not None:
        if timer.overrun:
            over = timer.elapsed - timer.planned_duration
            parts.append(f"OVER by {fmt_duration(over)} (planned {fmt_duration(timer.planned_duration)})")
        else:
            parts.append(f"remaining {fmt_remaining(timer.remaining)}")
    if timer.project:
        parts.append(f"@{timer.project}")
    if timer.tags:
        parts.append("#" + " #".join(timer.tags))
    if parent is not None:
        parts.append(f"in {parent.name}")
    parts.append(f"id {str(timer.id)[:8]}")
    return " · ".join(parts)


def tree_lines(timers: list[Timer]) -> list[str]:
    """`describe` lines for several timers, each child indented under its master."""
    ids = {t.id for t in timers}
    return [("  └ " if t.parent_id in ids else "") + describe(t) for t in tree_order(timers)]


# --------------------------------------------------------------------------- #
# commands
# --------------------------------------------------------------------------- #

def _report_changes(svc: TimerService, out: TextIO, before: dict) -> None:
    """Print what a command did to the *other* timers: stopped, paused or resumed them."""
    labels = {TimerState.DONE: "stopped", TimerState.PAUSED: "paused", TimerState.RUNNING: "resumed"}
    for timer_id, state in before.items():
        now = svc.repo.get(timer_id)
        if now is not None and now.state is not state:
            print(f"{labels[now.state]:<8} {describe(now)}", file=out)


def _start_reporting(svc: TimerService, out: TextIO, start: Callable[[], Timer]) -> int:
    """Run a start call, also reporting the timers it stopped, paused or resumed
    (ending a break, or the pomodoro and the rest when a break starts)."""
    before = {t.id: t.state for t in svc.active()}
    timer = start()
    _report_changes(svc, out, before)
    parent = svc.repo.get(timer.parent_id) if timer.parent_id is not None else None
    print(f"started  {describe(timer, parent)}", file=out)
    return 0


def cmd_start(svc: TimerService, args: argparse.Namespace, out: TextIO) -> int:
    parent = None
    if args.parent is not None or args.sub:
        parent = svc.resolve_parent(args.parent).id
    kwargs = {"tags": args.tag, "project": args.project, "parent": parent}
    if args.minutes is not None:  # not given: the template's, or the configured focus length
        kwargs["minutes"] = args.minutes
    if args.template:
        return _start_reporting(svc, out, lambda: svc.start_template(
            args.template, name=args.name, **kwargs))
    return _start_reporting(svc, out, lambda: svc.start(args.name or "focus", **kwargs))


def template_line(t, overrides: bool = False) -> str:
    """`deep      deep work  90:00  @HG  #writing  [child] [key d]  (config)`"""
    parts = [t.name, "open-ended" if t.minutes is None
             else fmt_duration(dt.timedelta(minutes=t.minutes))]
    if t.is_break:
        parts.append("break")
    if t.project:
        parts.append(f"@{t.project}")
    if t.tags:
        parts.append("#" + " #".join(t.tags))
    if t.child:
        parts.append("child")
    if t.quick_key:
        parts.append(f"key {t.quick_key}")
    source = "db, overrides config" if overrides else t.source
    return "  ".join(parts) + f"  ({source})"


def cmd_templates(svc: TimerService, args: argparse.Namespace, out: TextIO) -> int:
    action = args.templates_action or "list"
    if action == "list":
        templates = svc.templates()
        if not templates:
            print("no templates yet — add one with `hourglass templates add KEY`", file=out)
            return 0
        defaults = {t.key for t in svc.settings.templates}
        width = max(len(t.key) for t in templates)
        for t in templates:
            line = template_line(t, overrides=t.source == "db" and t.key in defaults)
            print(f"{t.key:<{width}}  {line}", file=out)
        return 0
    if action == "export":
        from app.templates import to_toml

        keys = args.keys or [t.key for t in svc.templates()]
        print("\n\n".join(to_toml(svc.template(k)) for k in keys), file=out)
        return 0
    if action == "rm":
        removed = svc.delete_template(args.key)
        print(f"removed  {removed.key}", file=out)
        return 0
    if action == "save":
        t = svc.template_from_timer(args.key, args.id, quick_key=args.quick_key)
    elif action == "add":
        t = svc.save_template(args.key, name=args.name, minutes=args.minutes, tags=args.tag,
                              project=args.project, kind="break" if args.is_break else "focus",
                              child=args.child, quick_key=args.quick_key)
    else:  # edit: only the options given change
        changes = {k: v for k, v in {
            "name": args.name, "minutes": args.minutes, "project": args.project,
            "quick_key": args.quick_key, "child": args.child,
            "kind": None if args.kind is None else args.kind,
        }.items() if v is not None}
        if args.tag or args.no_tags:
            changes["tags"] = [] if args.no_tags else args.tag
        t = svc.edit_template(args.key, **changes)
    print(f"saved    {t.key}  {template_line(t)}", file=out)
    return 0


def cmd_break(svc: TimerService, args: argparse.Namespace, out: TextIO) -> int:
    return _start_reporting(svc, out, lambda: svc.start_break(args.kind, args.minutes))


def _transition(action: str) -> Callable[[TimerService, argparse.Namespace, TextIO], int]:
    def run(svc: TimerService, args: argparse.Namespace, out: TextIO) -> int:
        label = {"pause": "paused", "resume": "resumed", "stop": "stopped"}[action]
        if getattr(args, "all", False):
            stopped = svc.stop_all()
            if not stopped:
                raise TimerError("no active timer to stop")
            for t in stopped:
                print(f"{label:<8} {describe(t)}", file=out)
            return 0
        before = {t.id: t.state for t in svc.active()}
        timer = getattr(svc, action)(args.id, args.name)
        print(f"{label:<8} {describe(timer)}", file=out)
        before.pop(timer.id, None)
        _report_changes(svc, out, before)  # its children, or what a finished break paused
        return 0

    return run


def cmd_status(svc: TimerService, args: argparse.Namespace, out: TextIO) -> int:
    if args.id or args.name:
        print(describe(svc.current(args.id, args.name)), file=out)
        return 0
    active = svc.active()
    if not active:
        print("no active timer", file=out)
    for line in tree_lines(active):
        print(line, file=out)
    return 0


def log_line(t: Timer, child: bool = False) -> str:
    """One timer as a log row: `09:00-09:25     25:00  name  @project  #tags  [state]`.

    A timer that hasn't ended shows `09:30-now  ` so the columns stay aligned, and a
    child timer's name is marked `└ ` so it reads as part of the master above it.
    """
    project = f"  @{t.project}" if t.project else ""
    tags = ("  #" + " #".join(t.tags)) if t.tags else ""
    state = "" if t.state is TimerState.DONE else f"  [{t.state}]"
    end = fmt_local(t.ended_at) if t.ended_at else "now"
    return (f"{fmt_local(t.started_at)}-{end:<5}  "
            f"{fmt_duration(t.elapsed):>8}  {'└ ' if child else ''}{t.name}{project}{tags}{state}")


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
    last = first + dt.timedelta(days=days - 1)
    label = first.isoformat() if days == 1 else f"{first.isoformat()} → {last.isoformat()}"
    project = normalise_project(args.project)
    if project is not None:
        timers = [t for t in timers if t.project == project]
        label += f" in @{project}"
    if not timers:
        print(f"no timers for {label}", file=out)
        return 0

    print(f"timers for {label}", file=out)
    ids = {t.id for t in timers}
    for t in tree_order(timers):
        print(f"  {log_line(t, child=t.parent_id in ids)}", file=out)
    print(f"  {totals_line(timers)}", file=out)
    if (by_project := projects_line(timers)) is not None:
        print(f"  {by_project}", file=out)
    return 0


def totals_line(timers: list[Timer]) -> str:
    """`total 35:00 across 2 timer(s)`, plus a focus/break split when there were breaks.

    Totals are tracked time (`tracked_time`): children don't add to their master's
    time, and overlapping timers count once.
    """
    total = tracked_time(timers)
    line = f"total {fmt_duration(total)} across {len(timers)} timer(s)"
    breaks = [t for t in timers if t.kind.is_break]
    if breaks:
        focus = tracked_time(t for t in timers if not t.kind.is_break)
        line += f" · focus {fmt_duration(focus)} · breaks {fmt_duration(tracked_time(breaks))}"
    return line


def projects_line(timers: list[Timer]) -> str | None:
    """`by project  @HG 1:10:00 · @ops 25:00 · no project 10:00`, for non-break timers.

    None unless some timer has a project and there's more than one group to compare.
    """
    groups: dict[str | None, list[Timer]] = {}
    for t in timers:
        if not t.kind.is_break:
            groups.setdefault(t.project, []).append(t)
    # Per project, tracked time again: a child counts in its own project when its
    # master is in another one, so the groups can add up to more than the total.
    totals = {code: tracked_time(group) for code, group in groups.items()}
    if len(totals) < 2 or set(totals) == {None}:
        return None
    ranked = sorted(totals.items(), key=lambda kv: (kv[0] is None, -kv[1], kv[0] or ""))
    parts = [f"{'@' + code if code else 'no project'} {fmt_duration(d)}" for code, d in ranked]
    return "by project  " + " · ".join(parts)


def cmd_projects(svc: TimerService, args: argparse.Namespace, out: TextIO) -> int:
    projects = svc.projects()
    if not projects:
        print("no projects yet — start a timer with -P CODE", file=out)
        return 0
    width = max(len(p.code) for p in projects) + 1
    for p in projects:
        last = p.last_used.astimezone().strftime("%Y-%m-%d") if p.last_used else "never"
        noun = "timer" if p.timers == 1 else "timers"
        name = f"  {p.name}" if p.name else ""
        print(f"@{p.code:<{width}} {fmt_duration(p.elapsed):>9}  {p.timers:>3} {noun:<6}  "
              f"last {last}{name}", file=out)
    return 0


def summary_lines(s, label: str) -> list[str]:
    """The lines under the heatmap: totals, streaks and the best day."""
    from app.activity import fmt_hours

    plural = lambda n, w: f"{n} {w}" + ("" if n == 1 else "s")  # noqa: E731
    lines = [f"{fmt_hours(s.total)} tracked {label} · {plural(s.active_days, 'active day')}"
             + (f" · {fmt_hours(s.average)} per active day" if s.active_days else "")]
    if s.active_days:
        lines.append(f"streak {plural(s.current_streak, 'day')} · "
                     f"longest {plural(s.longest_streak, 'day')} · "
                     f"best day {s.best_day:%a %d %b %Y} ({fmt_hours(s.best_total)})")
    return lines


def cmd_activity(svc: TimerService, args: argparse.Namespace, out: TextIO) -> int:
    import shutil

    from rich.console import Console

    from app.activity import PLAIN, ansi_palette, heatmap_lines, legend, summarise, weeks_that_fit

    weeks = args.weeks or weeks_that_fit(shutil.get_terminal_size((100, 24)).columns)
    totals, first, end = svc.activity(weeks, project=args.project, tag=args.tag)
    thresholds = svc.settings.thresholds
    console = Console(file=out, highlight=False, soft_wrap=True)
    # On a terminal: squares shaded with the terminal's own yellow; piped: shade glyphs only.
    palette = ansi_palette("yellow") if console.is_terminal else PLAIN
    scope = "".join([f" @{args.project}" if args.project else "", f" #{args.tag}" if args.tag else ""])
    console.print(f"[b]activity[/b]{scope}  [dim]{first:%d %b %Y} → {end:%d %b %Y}[/dim]")
    for line in heatmap_lines(totals, end, weeks, thresholds, palette=palette):
        console.print(line)
    console.print(legend(palette, thresholds))
    for line in summary_lines(summarise(totals, first, end), f"in {weeks} weeks"):
        console.print(line)
    return 0


def cmd_tags(svc: TimerService, args: argparse.Namespace, out: TextIO) -> int:
    tags = svc.tags()
    print("\n".join(tags) if tags else "no tags yet", file=out)
    return 0


def cmd_config(svc: TimerService | None, args: argparse.Namespace, out: TextIO) -> int:
    path = config_path()
    note = "" if path.exists() else "  (not found — using defaults)"
    print(f"# config file: {path}{note}", file=out)
    text = args.settings.to_toml()
    url = args.settings.url
    if url and _masked(url) != url:
        # Never echo a password; say where it should live instead.
        text = text.replace(url, _masked(url))
        print("# warning: [database] url contains a password (masked below). Prefer ~/.pgpass, "
              "PGPASSWORD or PGSERVICE, which libpq reads for you.", file=out)
    print(text, file=out)
    return 0


def _masked(url: str) -> str:
    from libs.db.postgres import mask_password

    return mask_password(url)


def _url_source(args: argparse.Namespace) -> str:
    import os

    if args.db:
        return "--db"
    if os.environ.get(DB_URL_ENV):
        return DB_URL_ENV
    return "config [database] url" if args.settings.url else "default"


def cmd_db(svc: TimerService | None, args: argparse.Namespace, out: TextIO) -> int:
    """`db info | init | migrate | copy`: open without migrating, then report or act."""
    url = args.db or database_url(settings=args.settings)
    db = open_database(url, migrate_schema=False, settings=args.settings)
    try:
        if args.db_action == "migrate":
            pending = pending_migrations(db)
            if not pending:
                print("nothing to migrate: the schema is up to date", file=out)
                return 0
            if args.dry_run:
                for m in pending:
                    print(f"-- would apply {m.version:03d}_{m.name}", file=out)
                    for statement in m.statements():
                        print(statement + ("" if statement.endswith(";") else ";"), file=out)
                return 0
            from app.db import is_initialised

            if not is_initialised(db):
                raise DatabaseSetupError("hourglass isn't set up here yet — run `hourglass db init`")
            applied = init_database(db)
            print("applied " + ", ".join(f"{m.version:03d}_{m.name}" for m in applied), file=out)
            return 0
        if args.db_action == "copy":
            target = open_database(args.to, migrate_schema=False, settings=args.settings,
                                   schema=args.to_schema)
            try:
                copied = copy_database(db, target)
            finally:
                target.close()
            summary = ", ".join(f"{n} {table}" for table, n in copied.items())
            print(f"copied {summary} to {_masked(args.to)}", file=out)
            return 0
        if args.db_action == "init":
            info = database_info(db)
            applied = init_database(db)
            where = f"schema {info.schema!r}" if info.schema else "the database"
            if not applied:
                print(f"hourglass is already set up in {where} (schema version {info.version})",
                      file=out)
            else:
                names = ", ".join(f"{m.version:03d}_{m.name}" for m in applied)
                verb = "upgraded" if info.initialised else "set up"
                print(f"{verb} hourglass in {where}: applied {names}", file=out)
            return 0
        info = database_info(db)
        print(f"backend   {info.backend}", file=out)
        print(f"url       {_masked(url)}  ({_url_source(args)})", file=out)
        if info.schema is not None:
            from app.db import current_schema

            missing = "" if current_schema(db) else "  (doesn't exist yet: `db init` creates it)"
            print(f"schema    {info.schema}{missing}", file=out)
        if not info.initialised:
            status = "not set up — run `hourglass db init`"
        elif info.pending:
            status = (f"schema version {info.version}, {len(info.pending)} migration(s) pending "
                      "(applied on next use, or `hourglass db init`)")
        else:
            status = f"schema version {info.version}, up to date"
        print(f"status    {status}", file=out)
        return 0
    finally:
        db.close()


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

    p = sub.add_parser("start", help="start a focus timer (ends an active break; others keep running)")
    p.add_argument("name", nargs="?", default=None,
                   help="what you're working on (default: the template's name, or 'focus')")
    p.add_argument("-T", "--template", metavar="KEY",
                   help="start from a template (see `hourglass templates`); other options override it")
    p.add_argument("-m", "--minutes", type=float, default=None,
                   help="planned length (default: focus_minutes from config; unset means "
                        "open-ended, or 25 in pomodoro mode; "
                        "0 = open-ended)")
    p.add_argument("-t", "--tag", action="append", default=[], help="tag (repeatable)")
    p.add_argument("-P", "--project", metavar="CODE",
                   help="project code (free text; created the first time it's used; "
                        "a child inherits its master's)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--in", dest="parent", metavar="REF",
                   help="start inside this running timer (id prefix or name)")
    g.add_argument("--sub", action="store_true",
                   help="start inside the most recently started running timer")
    p.set_defaults(func=cmd_start)

    for action, help_text in (("pause", "pause a timer (default: the newest running one)"),
                              ("resume", "resume a timer (default: the newest paused one)"),
                              ("stop", "finish a timer (default: the newest running one)")):
        p = sub.add_parser(action, help=help_text)
        target = p.add_mutually_exclusive_group()
        target.add_argument("--id", help="pick the timer by id prefix")
        target.add_argument("--name", help="pick the timer by its exact name")
        if action == "stop":
            target.add_argument("--all", action="store_true", help="stop every active timer")
        p.set_defaults(func=_transition(action))

    p = sub.add_parser("break", help="take a break (running timers pause until it ends)",
                       description="Start a break. Running timers pause and resume when the break "
                                   "ends (stop it, or start a timer). Free mode: an untimed break "
                                   "unless -m is given. Pomodoro mode: the current focus timer is "
                                   "stopped and the break is short, or long after every N finished "
                                   "focus timers today (5 / 15 min and N=4 out of the box; see "
                                   "`hourglass config`).")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--short", dest="kind", action="store_const", const=TimerKind.SHORT_BREAK,
                   help="a short break (short_break_minutes)")
    g.add_argument("--long", dest="kind", action="store_const", const=TimerKind.LONG_BREAK,
                   help="a long break (long_break_minutes)")
    p.add_argument("-m", "--minutes", type=float, help="the break length")
    p.set_defaults(func=cmd_break, kind=None)

    p = sub.add_parser("status", help="show the active timers")
    target = p.add_mutually_exclusive_group()
    target.add_argument("--id", help="show one timer, by id prefix")
    target.add_argument("--name", help="show one timer, by its exact name")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("log", help="list timers for a day or range")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--date", help="a single local date, YYYY-MM-DD")
    g.add_argument("--days", type=_positive_days, default=1, help="today and the N-1 days before")
    p.add_argument("-P", "--project", metavar="CODE", help="only timers with this project code")
    p.set_defaults(func=cmd_log)

    sub.add_parser("tags", help="list known tags").set_defaults(func=cmd_tags)
    sub.add_parser("projects", help="list project codes with their timers and total time"
                   ).set_defaults(func=cmd_projects)

    p = sub.add_parser("activity", help="a GitHub-style heatmap of tracked time per day",
                       description="One cell per day, shaded by tracked focus time (thresholds "
                                   "from [activity] in the config file). Children count as part "
                                   "of their master and overlapping timers count once.")
    p.add_argument("--weeks", type=_positive_days, help="how many weeks (default: as many as fit, "
                                                         "up to 52)")
    p.add_argument("-P", "--project", metavar="CODE", help="only this project")
    p.add_argument("-t", "--tag", help="only timers with this tag")
    p.set_defaults(func=cmd_activity)

    p = sub.add_parser("templates", help="list, add, edit, save, remove or export timer templates",
                       description="Templates are presets for `start -T KEY`. They're stored in the "
                                   "database; [templates.<key>] tables in the config file add "
                                   "read-only defaults (a database template with the same key "
                                   "overrides one).")
    p.set_defaults(func=cmd_templates, templates_action=None)
    tsub = p.add_subparsers(dest="templates_action", metavar="<action>")
    tsub.add_parser("list", help="list templates (the default)")

    def template_options(tp: argparse.ArgumentParser, *, editing: bool) -> None:
        tp.add_argument("-m", "--minutes", type=float,
                        help="planned length (0 = open-ended)" + ("" if editing else
                                                                  "; default: open-ended"))
        tp.add_argument("-t", "--tag", action="append", default=[],
                        help="tag (repeatable)" + ("; replaces the tags" if editing else ""))
        tp.add_argument("-P", "--project", metavar="CODE",
                        help="project code" + (" ('' clears it)" if editing else ""))
        tp.add_argument("--quick-key", metavar="K",
                        help="one key that starts it in the TUI" + (" ('' clears it)" if editing else ""))

    tp = tsub.add_parser("add", help="add a template (or replace one with the same key)")
    tp.add_argument("key", help="short name used with `start -T` (letters, digits, - and _)")
    tp.add_argument("name", nargs="?", help="the timer name (default: the key)")
    template_options(tp, editing=False)
    tp.add_argument("--break", dest="is_break", action="store_true", help="a break template")
    tp.add_argument("--child", action="store_true",
                    help="start inside the running master, when there is one")

    tp = tsub.add_parser("edit", help="change some fields of a template (a config default "
                                      "gets a database override)")
    tp.add_argument("key")
    tp.add_argument("--name")
    template_options(tp, editing=True)
    tp.add_argument("--no-tags", action="store_true", help="remove all tags")
    kind = tp.add_mutually_exclusive_group()
    kind.add_argument("--break", dest="kind", action="store_const", const="break")
    kind.add_argument("--focus", dest="kind", action="store_const", const="focus")
    tp.add_argument("--child", action=argparse.BooleanOptionalAction, default=None,
                    help="start inside the running master (--no-child: top-level)")

    tp = tsub.add_parser("save", help="save a timer's settings as a template")
    tp.add_argument("key")
    tp.add_argument("--id", help="which active timer, by id prefix (default: the newest; "
                                 "with none active, the last timer today)")
    tp.add_argument("--quick-key", metavar="K", help="one key that starts it in the TUI")

    tp = tsub.add_parser("rm", help="delete a database template")
    tp.add_argument("key")

    tp = tsub.add_parser("export", help="print templates as [templates.*] TOML for the config file")
    tp.add_argument("keys", nargs="*", metavar="KEY", help="which ones (default: all)")
    sub.add_parser("config", help="show effective settings and the config file path").set_defaults(
        func=cmd_config, needs_db=False)
    p = sub.add_parser("db", help="show which database is in use, or set up a Postgres one",
                       description="`info` shows the backend, URL (password masked), schema and "
                                   "migration status. `init` sets hourglass up in a Postgres "
                                   "database (opening one never creates anything) and refuses a "
                                   "schema that already holds other tables. SQLite needs no init.")
    dsub = p.add_subparsers(dest="db_action", metavar="<action>", required=True)
    dsub.add_parser("info", help="backend, URL, schema and schema version")
    dsub.add_parser("init", help="create (or upgrade) hourglass's schema and tables")
    dp = dsub.add_parser("migrate", help="apply pending migrations (they also apply on next use)")
    dp.add_argument("--dry-run", action="store_true", help="print the SQL instead of running it")
    dp = dsub.add_parser("copy", help="copy everything into another (initialised, empty) database",
                         description="Copy all timers, segments, tags, projects and templates from "
                                     "the current database into another one, e.g. your SQLite "
                                     "history into Postgres. The target is set up if needed "
                                     "(like `db init`) and must hold no hourglass data yet. The "
                                     "source is unchanged.")
    dp.add_argument("--to", required=True, metavar="URL", help="the target database URL")
    dp.add_argument("--to-schema", metavar="NAME",
                    help="Postgres target schema (default: [database] schema, i.e. hourglass)")
    p.set_defaults(func=cmd_db, needs_db=False)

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
    try:
        if not getattr(args, "needs_db", True):
            return args.func(None, args, out)
        db = open_database(args.db, settings=args.settings)
    except (ConfigError, DatabaseSetupError) as exc:
        print(f"hourglass: {exc}", file=err)
        return 1
    except Exception as exc:  # can't connect, missing driver, failed migration, ...
        url = args.db or database_url(settings=args.settings)
        print(f"hourglass: can't use the database at {_masked(url)}: {exc}", file=err)
        return 1
    try:
        svc = TimerService(TimerRepository(db, clock=clock), args.settings)
        return args.func(svc, args, out)
    except TimerError as exc:
        print(f"hourglass: {exc}", file=err)
        return 1
    finally:
        db.close()
