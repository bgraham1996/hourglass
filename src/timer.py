"""The Timer model — one timed session (e.g. a pomodoro), independent of storage.

All timestamps are timezone-aware UTC. Running time is recorded as a list of
`Segment`s (one per start/resume → pause/stop), so pausing is just closing the
open segment, and elapsed time is always derived from the segments rather than
kept as a separately-maintained counter. This maps 1:1 onto the planned
`timers` + `timer_segments` tables (see project/vault/wiki/db-layer.md).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Callable
from uuid import UUID, uuid4


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def normalise_project(code: str | None) -> str | None:
    """A project code as stored: free text with surrounding whitespace trimmed, case kept.
    Blank means no project."""
    if code is None:
        return None
    return code.strip() or None


class TimerKind(StrEnum):
    FOCUS = "focus"              # a work session (a pomodoro)
    SHORT_BREAK = "short_break"  # the break after most pomodoros
    LONG_BREAK = "long_break"    # the longer break after every few pomodoros

    @property
    def is_break(self) -> bool:
        return self is not TimerKind.FOCUS


class TimerState(StrEnum):
    NEW = "new"          # created, never started
    RUNNING = "running"  # an open segment is ticking
    PAUSED = "paused"    # started before, currently not ticking
    DONE = "done"        # stopped for good; no further transitions


@dataclass
class Segment:
    """One continuous stretch of running time. `ended_at` is None while it's open."""

    started_at: dt.datetime
    ended_at: dt.datetime | None = None

    def duration(self, now: dt.datetime) -> dt.timedelta:
        return (self.ended_at or now) - self.started_at


@dataclass
class Timer:
    name: str = "unnamed"
    tags: list[str] = field(default_factory=list)
    planned_duration: dt.timedelta | None = None
    id: UUID = field(default_factory=uuid4)
    state: TimerState = TimerState.NEW
    segments: list[Segment] = field(default_factory=list)
    ended_at: dt.datetime | None = None
    kind: TimerKind = TimerKind.FOCUS
    project: str | None = None  # free-text project code (see normalise_project)
    parent_id: UUID | None = None  # the master timer this one runs inside (None = top-level)
    paused_by: UUID | None = None  # the master or break that paused this timer automatically
    # Injectable clock so tests (and replays) can control time.
    clock: Callable[[], dt.datetime] = field(default=utcnow, repr=False, compare=False)

    # ---------------------------------------------------------------- state

    def start(self) -> None:
        """Start a new timer."""
        self._require(TimerState.NEW, action="start")
        self.segments.append(Segment(self.clock()))
        self.state = TimerState.RUNNING

    def pause(self) -> None:
        self._require(TimerState.RUNNING, action="pause")
        self.segments[-1].ended_at = self.clock()
        self.state = TimerState.PAUSED

    def resume(self) -> None:
        self._require(TimerState.PAUSED, action="resume")
        now = self.clock()
        if self.segments and self.segments[-1].ended_at == now:
            # Resumed the instant it was paused (e.g. a cascade): reopen that segment
            # rather than start a second one at the same moment.
            self.segments[-1].ended_at = None
        else:
            self.segments.append(Segment(now))
        self.state = TimerState.RUNNING

    def stop(self) -> None:
        """Finish the timer (from running or paused). Terminal."""
        self._require(TimerState.RUNNING, TimerState.PAUSED, action="stop")
        now = self.clock()
        if self.state is TimerState.RUNNING:
            self.segments[-1].ended_at = now
        self.ended_at = now
        self.state = TimerState.DONE

    def _require(self, *allowed: TimerState, action: str) -> None:
        if self.state not in allowed:
            raise ValueError(f"cannot {action} a timer that is {self.state}")

    # ------------------------------------------------------------ derived

    @property
    def started_at(self) -> dt.datetime | None:
        return self.segments[0].started_at if self.segments else None

    @property
    def elapsed(self) -> dt.timedelta:
        """Total running time so far (excludes paused time)."""
        now = self.clock()
        return sum((s.duration(now) for s in self.segments), dt.timedelta())

    @property
    def remaining(self) -> dt.timedelta | None:
        """Time left against the plan (never negative), or None if there is no plan."""
        if self.planned_duration is None:
            return None
        return max(self.planned_duration - self.elapsed, dt.timedelta())

    @property
    def overrun(self) -> bool:
        return self.planned_duration is not None and self.elapsed >= self.planned_duration

    # ----------------------------------------------------------- setup

    def load_timer(self, name: str = "unnamed", tags: list[str] | str | None = None,
                   template=None) -> None:
        if template is not None:
            print("Templates not implemented yet")
        if tags is not None:
            self.tags.extend([tags] if isinstance(tags, str) else tags)
        self.name = name
