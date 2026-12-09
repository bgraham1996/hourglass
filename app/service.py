"""TimerService — the timer use-cases shared by the CLI and (later) the TUI.

Each call loads state from the repository, applies one `Timer` transition, and
saves it back, so separate CLI invocations behave like one long-running app.
Front-ends only translate input/output; rules like "one active timer at a time"
live here.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable

from app.config import Settings
from app.repository import ProjectSummary, TimerRepository
from timer import Timer, TimerKind, TimerState, normalise_project

# Built-in defaults; the effective values come from `TimerService.settings` (app/config.py).
_DEFAULTS = Settings()
DEFAULT_MINUTES = _DEFAULTS.focus_minutes  # a classic pomodoro
SHORT_BREAK_MINUTES = _DEFAULTS.short_break_minutes
LONG_BREAK_MINUTES = _DEFAULTS.long_break_minutes
LONG_BREAK_EVERY = _DEFAULTS.long_break_every  # pomodoros (finished focus timers) per long break

_UNSET = object()  # "use the configured default" for start(minutes=...)

BREAK_NAMES = {TimerKind.SHORT_BREAK: "short break", TimerKind.LONG_BREAK: "long break"}


def pomodoros_since_long_break(timers: Iterable[Timer]) -> int:
    """Finished focus timers after the last long break in `timers` (ordered by start)."""
    count = 0
    for t in reversed(list(timers)):
        if t.kind is TimerKind.LONG_BREAK:
            break
        if t.kind is TimerKind.FOCUS and t.state is TimerState.DONE:
            count += 1
    return count


class TimerError(Exception):
    """A user-facing problem (no active timer, invalid transition, ...)."""


class TimerService:
    def __init__(self, repo: TimerRepository, settings: Settings | None = None) -> None:
        self.repo = repo
        self.settings = settings or Settings()

    def break_minutes(self, kind: TimerKind) -> float:
        s = self.settings
        return s.long_break_minutes if kind is TimerKind.LONG_BREAK else s.short_break_minutes

    # ------------------------------------------------------------- queries

    def current(self, id_prefix: str | None = None) -> Timer | None:
        """The active (running/paused) timer, optionally chosen by id prefix.

        Raises `TimerError` if several are active and no prefix disambiguates.
        """
        active = self.repo.active()
        if id_prefix:
            active = [t for t in active if str(t.id).startswith(id_prefix)]
            if not active:
                raise TimerError(f"no active timer with id starting {id_prefix!r}")
        if len(active) > 1:
            ids = ", ".join(f"{str(t.id)[:8]} ({t.name})" for t in active)
            raise TimerError(f"several active timers — pick one with --id: {ids}")
        return active[0] if active else None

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

    def pomodoros_since_long_break(self) -> int:
        """Finished focus timers today since the most recent long break (or the start of the day)."""
        return pomodoros_since_long_break(self.today())

    def next_break_kind(self) -> TimerKind:
        """Long break after every `settings.long_break_every` pomodoros, short otherwise."""
        due = self.pomodoros_since_long_break() >= self.settings.long_break_every
        return TimerKind.LONG_BREAK if due else TimerKind.SHORT_BREAK

    # ------------------------------------------------------------ commands

    def start(self, name: str = "focus", minutes: float | None = _UNSET,  # type: ignore[assignment]
              tags: Iterable[str] = (), project: str | None = None) -> Timer:
        """Start a new focus timer. `minutes` defaults to `settings.focus_minutes`;
        None or 0 means open-ended (no plan). `project` is a free-text project code
        (trimmed; blank means none), created on first use.

        An active break is ended first ("back to work"); an active focus timer is an error.
        """
        self._end_active(TimerKind.SHORT_BREAK, TimerKind.LONG_BREAK)
        if minutes is _UNSET:
            minutes = self.settings.focus_minutes
        return self._start(TimerKind.FOCUS, name, minutes, tags, project)

    def start_break(self, kind: TimerKind | None = None, minutes: float | None = None) -> Timer:
        """Start a break: short or long (default: `next_break_kind()`), with that kind's
        configured length unless `minutes` is given.

        An active focus timer is stopped first ("time's up, take a break"), so it counts
        toward the long-break cycle; an active break is an error.
        """
        if kind is not None and not kind.is_break:
            raise ValueError(f"not a break kind: {kind}")
        self._end_active(TimerKind.FOCUS)
        kind = kind or self.next_break_kind()
        return self._start(kind, BREAK_NAMES[kind], minutes or self.break_minutes(kind), ())

    def _end_active(self, *kinds: TimerKind) -> None:
        """Stop the single active timer if it's one of `kinds`; refuse if anything else is active."""
        active = self.repo.active()
        if len(active) == 1 and active[0].kind in kinds:
            active[0].stop()
            self.repo.save(active[0])
        elif active:
            t = active[0]
            raise TimerError(
                f"'{t.name}' is already {t.state} ({str(t.id)[:8]}) — stop it first"
            )

    def _start(self, kind: TimerKind, name: str, minutes: float | None, tags: Iterable[str],
               project: str | None = None) -> Timer:
        planned = dt.timedelta(minutes=minutes) if minutes else None
        timer = Timer(name=name, tags=list(tags), planned_duration=planned, kind=kind,
                      project=normalise_project(project), clock=self.repo.clock)
        timer.start()
        self.repo.save(timer)
        return timer

    def pause(self, id_prefix: str | None = None) -> Timer:
        return self._transition("pause", id_prefix)

    def resume(self, id_prefix: str | None = None) -> Timer:
        return self._transition("resume", id_prefix)

    def stop(self, id_prefix: str | None = None) -> Timer:
        return self._transition("stop", id_prefix)

    def _transition(self, action: str, id_prefix: str | None) -> Timer:
        timer = self.current(id_prefix)
        if timer is None:
            raise TimerError(f"no active timer to {action}")
        try:
            getattr(timer, action)()
        except ValueError as exc:  # invalid transition, e.g. pausing a paused timer
            raise TimerError(str(exc)) from exc
        self.repo.save(timer)
        return timer


__all__ = ["pomodoros_since_long_break", "BREAK_NAMES", "DEFAULT_MINUTES", "LONG_BREAK_EVERY", "LONG_BREAK_MINUTES",
           "SHORT_BREAK_MINUTES", "TimerError", "TimerKind", "TimerService", "TimerState"]
