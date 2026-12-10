"""TimerService — the timer use-cases shared by the CLI and the TUI.

Each call loads state from the repository, applies `Timer` transitions, and saves
them back, so separate CLI invocations behave like one long-running app.
Front-ends only translate input/output; the rules live here:

- **Parallel timers.** Any number of timers can be active. A timer can run inside
  a *master* (`parent_id`); nesting is one level, and a master must be a running,
  top-level focus timer when a child starts in it.
- **Cascades.** Stopping a master stops its children. Pausing a master pauses its
  running children (`paused_by` = the master), and resuming it resumes exactly
  those. A child can't be resumed while its master is paused.
- **Modes.** Free mode (the default) is plain time tracking: `start` is open-ended
  unless `focus_minutes` is set, and a break pauses everything that's running.
  Pomodoro mode (`[mode] pomodoro = true`) adds the cycle: 25-minute focus timers,
  and a break stops the current pomodoro (the newest active focus timer that
  isn't a master), picks short or long, and pauses the rest. Either way the
  paused timers get `paused_by` = the break, and ending the break — stopping it,
  or starting a focus timer — resumes them.
- **Targets.** pause/resume/stop act on a timer picked by id prefix, by name, or
  by default the most recently started timer the action applies to.
- **Tracked time** counts top-level timers only, with overlaps counted once
  (`tracked_time`): children break a master's time down, they don't add to it.
- **Templates** come from the database plus the config file's defaults (the
  database wins on a key clash); see app/templates.py.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from uuid import UUID

from app.config import POMODORO_FOCUS_MINUTES, Settings
from app.repository import ProjectSummary, TemplateRepository, TimerRepository
from app.templates import Template, TemplateError, check_quick_keys, make_template, merge
from timer import Timer, TimerKind, TimerState, normalise_project

# Built-in defaults; the effective values come from `TimerService.settings` (app/config.py).
_DEFAULTS = Settings()
DEFAULT_MINUTES = POMODORO_FOCUS_MINUTES  # a classic pomodoro
SHORT_BREAK_MINUTES = _DEFAULTS.short_break_minutes
LONG_BREAK_MINUTES = _DEFAULTS.long_break_minutes
LONG_BREAK_EVERY = _DEFAULTS.long_break_every  # pomodoros (finished focus timers) per long break

_UNSET = object()  # "use the configured default" for start(minutes=...)

BREAK_NAMES = {TimerKind.SHORT_BREAK: "short break", TimerKind.LONG_BREAK: "long break"}
FREE_BREAK_NAME = "break"  # free mode's one kind of break (stored as a short break)

RUNNING, PAUSED = TimerState.RUNNING, TimerState.PAUSED


def pomodoros_since_long_break(timers: Iterable[Timer]) -> int:
    """Finished focus timers after the last long break in `timers` (ordered by start).

    Masters (timers with children in the list) don't count: their children are the
    pomodoros.
    """
    timers = list(timers)
    masters = {t.parent_id for t in timers if t.parent_id is not None}
    count = 0
    for t in reversed(timers):
        if t.kind is TimerKind.LONG_BREAK:
            break
        if t.kind is TimerKind.FOCUS and t.state is TimerState.DONE and t.id not in masters:
            count += 1
    return count


def tree_order(timers: Iterable[Timer]) -> list[Timer]:
    """Each top-level timer followed by its children, keeping the given order otherwise.

    A child whose master isn't in `timers` is treated as top-level.
    """
    timers = list(timers)
    ids = {t.id for t in timers}
    children: dict[UUID, list[Timer]] = {}
    for t in timers:
        if t.parent_id in ids:
            children.setdefault(t.parent_id, []).append(t)
    ordered: list[Timer] = []
    for t in timers:
        if t.parent_id not in ids:
            ordered.append(t)
            ordered.extend(children.get(t.id, []))
    return ordered


def tracked_time(timers: Iterable[Timer]) -> dt.timedelta:
    """Running time of the top-level timers in `timers`, with overlaps counted once.

    Children whose master is in `timers` are skipped (the master's time covers
    them); a child listed without its master counts as top-level.
    """
    timers = list(timers)
    ids = {t.id for t in timers}
    spans = []
    for t in timers:
        if t.parent_id in ids:
            continue
        now = t.clock()
        spans += [(s.started_at, s.ended_at or now) for s in t.segments]
    total = dt.timedelta()
    cur_start = cur_end = None
    for start, end in sorted(spans):
        if cur_end is None or start > cur_end:
            if cur_end is not None:
                total += cur_end - cur_start
            cur_start, cur_end = start, end
        else:
            cur_end = max(cur_end, end)
    if cur_end is not None:
        total += cur_end - cur_start
    return total


def _ids(timers: Iterable[Timer]) -> str:
    return ", ".join(f"{str(t.id)[:8]} ({t.name})" for t in timers)


def _newest(timers: Iterable[Timer]) -> Timer | None:
    """The most recently started timer; on a tie, a child beats its master."""
    return max(timers, key=lambda t: (t.started_at, t.parent_id is not None), default=None)


class TimerError(Exception):
    """A user-facing problem (no active timer, invalid transition, ...)."""


class TimerService:
    def __init__(self, repo: TimerRepository, settings: Settings | None = None) -> None:
        self.repo = repo
        self.settings = settings or Settings()
        self.template_repo = TemplateRepository(repo.db)

    def break_minutes(self, kind: TimerKind) -> float:
        s = self.settings
        return s.long_break_minutes if kind is TimerKind.LONG_BREAK else s.short_break_minutes

    # ------------------------------------------------------------- queries

    def active(self) -> list[Timer]:
        """Every running or paused timer, masters followed by their children."""
        return tree_order(self.repo.active())

    def find(self, id_prefix: str | None = None, name: str | None = None, *,
             action: str | None = None) -> Timer | None:
        """Pick one active timer: by id prefix, else by exact name, else a default.

        The default is the most recently started timer that `action` applies to
        ("pause": running ones; "resume": paused ones whose master isn't paused;
        otherwise running ones first). If none qualifies, the newest active timer
        is returned so the caller reports why the action doesn't apply. None only
        when nothing is active. Ambiguous ids or names raise `TimerError`.
        """
        active = self.repo.active()
        if id_prefix:
            matches = [t for t in active if str(t.id).startswith(id_prefix)]
            if not matches:
                raise TimerError(f"no active timer with id starting {id_prefix!r}")
            if len(matches) > 1:
                raise TimerError(f"several active timers match id {id_prefix!r}: {_ids(matches)}")
            return matches[0]
        if name:
            matches = [t for t in active if t.name == name]
            if not matches:
                raise TimerError(f"no active timer named {name!r}")
            if len(matches) > 1:
                raise TimerError(f"several active timers are named {name!r} — pick one with --id: "
                                 f"{_ids(matches)}")
            return matches[0]

        by_id = {t.id: t for t in active}
        running = [t for t in active if t.state is RUNNING]
        if action == "pause":
            pool = running
        elif action == "resume":
            pool = [t for t in active if t.state is PAUSED and not self._master_paused(t, by_id)]
        else:
            pool = running
        return _newest(pool) or _newest(active)

    def current(self, id_prefix: str | None = None, name: str | None = None) -> Timer | None:
        """The timer to show or act on: see `find` (running timers first)."""
        return self.find(id_prefix, name)

    def resolve_parent(self, ref: str | None = None) -> Timer:
        """The master for a new child timer: by id prefix or name, or by default the
        most recently started running top-level focus timer."""
        masters = [t for t in self.repo.active() if t.parent_id is None and t.kind is TimerKind.FOCUS]
        if ref is None:
            parent = _newest(t for t in masters if t.state is RUNNING)
            if parent is None:
                raise TimerError("no running timer to start inside — start one first")
            return parent
        active = self.repo.active()
        by_id = [t for t in active if str(t.id).startswith(ref)]
        if len(by_id) == 1:
            return by_id[0]
        by_name = [t for t in active if t.name == ref]
        if len(by_name) == 1:
            return by_name[0]
        if len(by_id) > 1 or len(by_name) > 1:
            raise TimerError(f"several active timers match {ref!r} — use an id prefix: "
                             f"{_ids(by_id or by_name)}")
        raise TimerError(f"no active timer with id or name {ref!r}")

    def log(self, start: dt.datetime, end: dt.datetime) -> list[Timer]:
        return self.repo.list_between(start, end)

    def day_bounds(self, first: dt.date | None = None, days: int = 1) -> tuple[dt.datetime, dt.datetime]:
        """[start, end) of `days` local days beginning at `first` (default: today, per the clock)."""
        now_local = self.repo.clock().astimezone()
        first = first or now_local.date()
        tz = now_local.tzinfo
        start = dt.datetime.combine(first, dt.time(), tz)
        return start, dt.datetime.combine(first + dt.timedelta(days=days), dt.time(), tz)

    def today(self) -> list[Timer]:
        """Timers that ran at any point during the current local day."""
        return self.log(*self.day_bounds())

    def tags(self) -> list[str]:
        return self.repo.list_tags()

    def projects(self) -> list[ProjectSummary]:
        return self.repo.list_projects()

    def activity(self, weeks: int, *, project: str | None = None, tag: str | None = None
                 ) -> tuple[dict[dt.date, dt.timedelta], dt.date, dt.date]:
        """Tracked focus time per local day for the heatmap: `weeks` whole weeks (Mon..Sun)
        ending with this one. Returns (totals, first day, today)."""
        from app.activity import _local_midnight, daily_totals  # keep service import-light

        now = self.repo.clock()
        end = now.astimezone().date()
        first = end - dt.timedelta(days=end.weekday()) - dt.timedelta(weeks=weeks - 1)
        rows = self.repo.segments_between(_local_midnight(first),
                                          _local_midnight(end + dt.timedelta(days=1)))
        ids = self.repo.timer_ids_with_tag(tag) if tag else None
        totals = daily_totals(rows, now, project=normalise_project(project), timer_ids=ids)
        return {d: v for d, v in totals.items() if first <= d <= end}, first, end

    def day_by_project(self, day: dt.date) -> list[tuple[str | None, dt.timedelta]]:
        """One day's tracked focus time per project (None = no project), largest first.
        As with `log`'s by-project line, the groups can add up to more than the day."""
        from app.activity import _local_midnight, daily_totals

        rows = [r for r in self.repo.segments_between(
            _local_midnight(day), _local_midnight(day + dt.timedelta(days=1)))
            if r.kind is TimerKind.FOCUS]
        groups: dict[str | None, list] = {}
        for r in rows:
            groups.setdefault(r.project, []).append(r)
        now = self.repo.clock()
        totals = [(p, daily_totals(g, now).get(day, dt.timedelta())) for p, g in groups.items()]
        return sorted(((p, t) for p, t in totals if t), key=lambda pt: (-pt[1], pt[0] or ""))

    def pomodoros_since_long_break(self) -> int:
        """Finished focus timers today since the most recent long break (or the start of the day)."""
        return pomodoros_since_long_break(self.today())

    def next_break_kind(self) -> TimerKind:
        """Long break after every `settings.long_break_every` pomodoros, short otherwise."""
        due = self.pomodoros_since_long_break() >= self.settings.long_break_every
        return TimerKind.LONG_BREAK if due else TimerKind.SHORT_BREAK

    # ------------------------------------------------------------ commands

    def start(self, name: str = "focus", minutes: float | None = _UNSET,  # type: ignore[assignment]
              tags: Iterable[str] = (), project: str | None = None,
              parent: UUID | None = None) -> Timer:
        """Start a focus timer. `minutes` defaults to `settings.default_focus_minutes`
        (open-ended in free mode unless `focus_minutes` is set); None or 0 means
        open-ended (no plan). `project` is a free-text project code (trimmed; blank
        means none), created on first use. `parent` starts it inside that master, which
        must be a running, top-level focus timer; the child inherits its project unless
        one is given.

        Other active timers are left alone. An active break is ended first ("back to
        work"), which resumes whatever the break paused.
        """
        with self.repo.db.transaction():
            self._end_breaks()
            master = self._check_parent(parent) if parent is not None else None
            if minutes is _UNSET:
                minutes = self.settings.default_focus_minutes
            project = normalise_project(project)
            if master is not None and project is None:
                project = master.project
            return self._start(TimerKind.FOCUS, name, minutes, tags, project, master)

    def start_break(self, kind: TimerKind | None = None, minutes: float | None = None,
                    name: str | None = None) -> Timer:
        """Start a break. Everything that's running is paused until the break ends, and
        an active break is an error.

        Free mode: one plain "break", untimed unless `minutes` is given (forcing `kind`
        gives that kind's name and configured length).

        Pomodoro mode: short or long (default: `next_break_kind()`), with that kind's
        configured length unless `minutes` is given. The current pomodoro — the newest
        active focus timer that isn't a master — is stopped first, so it counts toward
        the long-break cycle.
        """
        if kind is not None and not kind.is_break:
            raise ValueError(f"not a break kind: {kind}")
        with self.repo.db.transaction():
            active = self.repo.active()
            if (brk := next((t for t in active if t.kind.is_break), None)) is not None:
                raise TimerError(f"'{brk.name}' is already {brk.state} ({str(brk.id)[:8]}) "
                                 "— stop it first")
            if not self.settings.pomodoro:
                if kind is None:
                    brk = self._start(TimerKind.SHORT_BREAK, name or FREE_BREAK_NAME, minutes, ())
                else:
                    brk = self._start(kind, name or BREAK_NAMES[kind],
                                      minutes or self.break_minutes(kind), ())
            else:
                pomodoro = _newest(t for t in active
                                   if t.kind is TimerKind.FOCUS and not self._is_master(t))
                if pomodoro is not None:
                    self._stop_tree(pomodoro)
                kind = kind or self.next_break_kind()
                brk = self._start(kind, name or BREAK_NAMES[kind],
                                  minutes or self.break_minutes(kind), ())
            for t in self.repo.active():
                if t.state is RUNNING and t.id != brk.id:
                    t.pause()
                    t.paused_by = brk.id
                    self.repo.save(t)
            return brk

    def pause(self, id_prefix: str | None = None, name: str | None = None) -> Timer:
        """Pause a timer; a master's running children pause with it."""
        with self.repo.db.transaction():
            timer = self._target("pause", id_prefix, name)
            self._apply(timer, "pause")
            timer.paused_by = None  # paused by hand: never resumed automatically
            self.repo.save(timer)
            for child in self._active_children(timer):
                if child.state is RUNNING:
                    child.pause()
                    child.paused_by = timer.id
                    self.repo.save(child)
            return timer

    def resume(self, id_prefix: str | None = None, name: str | None = None) -> Timer:
        """Resume a timer, and the children that were paused along with it."""
        with self.repo.db.transaction():
            timer = self._target("resume", id_prefix, name)
            if timer.parent_id is not None and timer.state is PAUSED:
                master = self.repo.get(timer.parent_id)
                if master is not None and master.state is PAUSED:
                    raise TimerError(f"'{master.name}' is paused — resume it first "
                                     "(its children resume with it)")
            self._apply(timer, "resume")
            timer.paused_by = None
            self.repo.save(timer)
            self._release(timer.id)
            return timer

    def stop(self, id_prefix: str | None = None, name: str | None = None) -> Timer:
        """Stop a timer. A master's children stop with it; a break's paused timers resume."""
        with self.repo.db.transaction():
            timer = self._target("stop", id_prefix, name)
            if timer.state not in (RUNNING, PAUSED):
                self._apply(timer, "stop")  # raises the usual "cannot stop" error
            self._stop_tree(timer)
            return timer

    def stop_all(self) -> list[Timer]:
        """Stop every active timer (nothing is resumed). Returns them, masters first."""
        with self.repo.db.transaction():
            stopped = self.active()
            for t in stopped:
                t.stop()
                t.paused_by = None
                self.repo.save(t)
            return stopped

    # ----------------------------------------------------------- templates

    def templates(self) -> list[Template]:
        """Database templates plus config defaults, by key (the database wins), sorted."""
        return merge(self.template_repo.list(), self.settings.templates)

    def template(self, key: str) -> Template:
        found = next((t for t in self.templates() if t.key == key), None)
        if found is None:
            known = ", ".join(t.key for t in self.templates()) or "none yet"
            raise TimerError(f"no template {key!r} (templates: {known})")
        return found

    def save_template(self, key: str, **fields) -> Template:
        """Create or replace a database template. `fields` are `make_template`'s.

        Saving a key that's a config default stores an override of it.
        """
        try:
            template = make_template(key, **fields)
            others = [t for t in self.templates() if t.key != key]
            check_quick_keys([*others, template])
        except TemplateError as exc:
            raise TimerError(str(exc)) from None
        self.template_repo.save(template)
        return template

    def edit_template(self, key: str, **changes) -> Template:
        """Change some fields of a template; editing a config default stores an override."""
        current = self.template(key)
        fields = {f: getattr(current, f) for f in
                  ("name", "minutes", "tags", "project", "kind", "child", "quick_key")}
        fields.update(changes)
        return self.save_template(key, **fields)

    def delete_template(self, key: str) -> Template:
        """Delete a database template. A config default with the same key shows again."""
        stored = self.template_repo.get(key)
        if stored is None:
            if any(t.key == key for t in self.settings.templates):
                raise TimerError(f"template {key!r} is a default from the config file — "
                                 "remove it there")
            raise TimerError(f"no template {key!r}")
        self.template_repo.delete(key)
        return stored

    def template_from_timer(self, key: str, id_prefix: str | None = None,
                            quick_key: str | None = None) -> Template:
        """Save a timer's settings as a template: the active one by id prefix (default: the
        newest), or, with nothing active, the last timer today."""
        timer = self.find(id_prefix) if id_prefix or self.repo.active() else None
        if timer is None:
            today = self.today()
            if not today:
                raise TimerError("no timer to make a template from")
            timer = today[-1]
        minutes = None if timer.planned_duration is None else timer.planned_duration.total_seconds() / 60
        return self.save_template(key, name=timer.name, minutes=minutes, tags=timer.tags,
                                  project=timer.project,
                                  kind="break" if timer.kind.is_break else "focus",
                                  child=timer.parent_id is not None, quick_key=quick_key)

    def start_template(self, key: str, *, name: str | None = None,
                       minutes: float | None = _UNSET,  # type: ignore[assignment]
                       tags: Iterable[str] = (), project: str | None = None,
                       parent: UUID | None = None, top: bool = False) -> Timer:
        """Start a timer from a template. Given arguments win over the template's values;
        extra `tags` are added to the template's.

        A `child` template starts inside the newest running master (or `parent`), or as
        a top-level timer when none is running or `top` is set.
        """
        t = self.template(key)
        if minutes is _UNSET:
            minutes = t.minutes
        if t.is_break:
            return self.start_break(minutes=minutes, name=name or t.name)
        if parent is None and t.child and not top:
            masters = [m for m in self.repo.active() if m.parent_id is None
                       and m.kind is TimerKind.FOCUS and m.state is RUNNING]
            parent = None if not masters else self.resolve_parent().id
        return self.start(name or t.name, minutes, [*t.tags, *tags],
                          project if project is not None else t.project, parent)

    # ------------------------------------------------------------- helpers

    def _target(self, action: str, id_prefix: str | None, name: str | None) -> Timer:
        timer = self.find(id_prefix, name, action=action)
        if timer is None:
            raise TimerError(f"no active timer to {action}")
        return timer

    @staticmethod
    def _apply(timer: Timer, action: str) -> None:
        try:
            getattr(timer, action)()
        except ValueError as exc:  # invalid transition, e.g. pausing a paused timer
            raise TimerError(str(exc)) from exc

    @staticmethod
    def _master_paused(timer: Timer, by_id: dict[UUID, Timer]) -> bool:
        master = by_id.get(timer.parent_id) if timer.parent_id is not None else None
        return master is not None and master.state is PAUSED

    def _is_master(self, timer: Timer) -> bool:
        """A top-level timer that has (or had) children: a session, not a pomodoro."""
        return timer.parent_id is None and bool(self.repo.children(timer.id))

    def _active_children(self, timer: Timer) -> list[Timer]:
        return [c for c in self.repo.children(timer.id) if c.state in (RUNNING, PAUSED)]

    def _check_parent(self, parent_id: UUID) -> Timer:
        master = self.repo.get(parent_id)
        if master is None or master.state not in (RUNNING, PAUSED):
            raise TimerError("can only start inside an active timer")
        if master.parent_id is not None:
            raise TimerError(f"'{master.name}' is itself inside another timer — "
                             "timers nest one level only")
        if master.kind.is_break:
            raise TimerError("can't start a timer inside a break")
        if master.state is not RUNNING:
            raise TimerError(f"'{master.name}' is paused — resume it before starting inside it")
        return master

    def _stop_tree(self, timer: Timer) -> None:
        """Stop `timer` and its active children; if it's a break, resume what it paused."""
        for child in self._active_children(timer):
            child.stop()
            child.paused_by = None
            self.repo.save(child)
        timer.stop()
        timer.paused_by = None
        self.repo.save(timer)
        if timer.kind.is_break:
            self._release(timer.id)

    def _release(self, paused_by: UUID) -> None:
        """Resume the timers `paused_by` paused (masters before children). A child whose
        master is still paused stays paused, now waiting on its master instead."""
        waiting = [t for t in self.active() if t.state is PAUSED and t.paused_by == paused_by]
        for t in waiting:
            master = self.repo.get(t.parent_id) if t.parent_id is not None else None
            if master is not None and master.state is PAUSED:
                t.paused_by = master.id
            else:
                t.resume()
                t.paused_by = None
            self.repo.save(t)

    def _end_breaks(self) -> None:
        for t in self.repo.active():
            if t.kind.is_break:
                self._stop_tree(t)

    def _start(self, kind: TimerKind, name: str, minutes: float | None, tags: Iterable[str],
               project: str | None = None, parent: Timer | None = None) -> Timer:
        planned = dt.timedelta(minutes=minutes) if minutes else None
        timer = Timer(name=name, tags=list(tags), planned_duration=planned, kind=kind,
                      project=normalise_project(project),
                      parent_id=None if parent is None else parent.id, clock=self.repo.clock)
        timer.start()
        self.repo.save(timer)
        return timer
