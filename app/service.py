"""TimerService — the timer use-cases shared by the CLI and (later) the TUI.

Each call loads state from the repository, applies one `Timer` transition, and
saves it back, so separate CLI invocations behave like one long-running app.
Front-ends only translate input/output; rules like "one active timer at a time"
live here.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable

from app.repository import TimerRepository
from timer import Timer, TimerState

DEFAULT_MINUTES = 25  # a classic pomodoro


class TimerError(Exception):
    """A user-facing problem (no active timer, invalid transition, ...)."""


class TimerService:
    def __init__(self, repo: TimerRepository) -> None:
        self.repo = repo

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

    # ------------------------------------------------------------ commands

    def start(self, name: str = "focus", minutes: float | None = DEFAULT_MINUTES,
              tags: Iterable[str] = ()) -> Timer:
        """Start a new timer. `minutes` None or 0 means open-ended (no plan)."""
        running = self.repo.active()
        if running:
            t = running[0]
            raise TimerError(
                f"'{t.name}' is already {t.state} ({str(t.id)[:8]}) — stop it first"
            )
        planned = dt.timedelta(minutes=minutes) if minutes else None
        timer = Timer(name=name, tags=list(tags), planned_duration=planned, clock=self.repo.clock)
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


__all__ = ["DEFAULT_MINUTES", "TimerError", "TimerService", "TimerState"]
