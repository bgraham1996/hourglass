"""hourglass TUI — a live, keyboard-driven view of the active timer (Textual).

    hourglass tui

The TUI is just another front-end on `TimerService`: every key press is one
service call that persists immediately, and the view re-reads the database every
couple of seconds, so CLI commands run in another shell show up here too.
Quitting the TUI does not stop a running timer.
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Callable
from uuid import UUID

from rich.markup import escape
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Center, Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Digits, Footer, Header, Input, Label, ProgressBar, Static

from app.cli import fmt_duration, log_line
from app.service import DEFAULT_MINUTES, LONG_BREAK_EVERY, TimerError, TimerService, pomodoros_since_long_break
from libs.ux import desktop_notify
from timer import Timer, TimerKind, TimerState

Notifier = Callable[[str, str], object]  # (title, message) -> anything

TICK_SECONDS = 0.25  # redraw cadence (cheap: in-memory Timer)
SYNC_SECONDS = 2.0   # DB re-read cadence (picks up changes made by the CLI)
TODAY_ROWS = 6       # most recent timers shown in the today panel


def countdown_text(timer: Timer | None) -> str:
    """What the big digits show: remaining (rounded up), +overrun, or elapsed if open-ended."""
    if timer is None:
        return "--:--"
    if timer.planned_duration is None:
        return fmt_duration(timer.elapsed)
    if timer.overrun:
        return "+" + fmt_duration(timer.elapsed - timer.planned_duration)
    secs = math.ceil(timer.remaining.total_seconds())
    return fmt_duration(dt.timedelta(seconds=secs))


def status_text(timer: Timer | None) -> str:
    if timer is None:
        return "No active timer — press [b]n[/b] to focus or [b]b[/b] for a break"
    bits = [f"[b]{escape(timer.name)}[/b]", str(timer.state)]
    if timer.planned_duration is not None:
        bits.append(f"plan {fmt_duration(timer.planned_duration)}")
    bits.append(f"elapsed {fmt_duration(timer.elapsed)}")
    if timer.tags:
        bits.append(escape("#" + " #".join(timer.tags)))
    return "  ·  ".join(bits)


def cycle_text(timer: Timer | None, done: int, every: int = LONG_BREAK_EVERY) -> str:
    """Where we are in the pomodoro cycle, e.g. `●●◐○  pomodoro 3 of 4`.

    `done` is finished focus timers since the last long break: ● done, ◐ the focus
    timer in progress, ○ still to go. A long break shows the full cycle it rewards.
    """
    kind = timer.kind if timer is not None else None
    if kind is TimerKind.LONG_BREAK:
        return f"{'●' * every}  long break · cycle complete"
    filled = min(done, every)
    current = kind is TimerKind.FOCUS and done < every
    dots = "●" * filled + "◐" * current + "○" * (every - filled - current)
    due = done >= every
    if kind is TimerKind.FOCUS:
        label = f"pomodoro {done + 1}" + (" · long break due" if due else f" of {every}")
    else:
        label = f"{done} of {every} done"
        label += " · long break due" if due else (" · on a short break" if kind else "")
    return f"{dots}  {label}"


def today_text(timers: list[Timer], rows: int = TODAY_ROWS) -> str:
    """The today panel: a summary header, then the most recent `rows` timers."""
    if not timers:
        return "[b]Today[/b]  ·  nothing logged yet"
    total = sum((t.elapsed for t in timers), dt.timedelta())
    noun = "timer" if len(timers) == 1 else "timers"
    header = f"[b]Today[/b]  ·  {len(timers)} {noun}  ·  total [b]{fmt_duration(total)}[/b]"
    breaks = [t for t in timers if t.kind.is_break]
    if breaks:
        header += f"  ·  breaks {fmt_duration(sum((t.elapsed for t in breaks), dt.timedelta()))}"
    lines = [header]
    hidden = len(timers) - rows
    if hidden > 0:
        lines.append(f"[dim]… {hidden} earlier[/dim]")
    lines += [escape(log_line(t)) for t in timers[-rows:]]
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# new-timer dialog
# --------------------------------------------------------------------------- #

NewTimer = tuple[str, float | None, list[str]]


class NewTimerScreen(ModalScreen[NewTimer | None]):
    """Ask for name, planned minutes (0 = open-ended) and comma-separated tags."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, default_minutes: float = DEFAULT_MINUTES) -> None:
        super().__init__()
        self.default_minutes = default_minutes

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label("[b]New timer[/b]")
            yield Input(value="focus", placeholder="what are you working on?", id="name")
            yield Input(value=f"{self.default_minutes:g}", placeholder="minutes (0 = open-ended)",
                        type="number", id="minutes")
            yield Input(placeholder="tags, comma separated", id="tags")
            with Horizontal(id="buttons"):
                yield Button("Start", variant="primary", id="start")
                yield Button("Cancel", id="cancel")

    def on_input_submitted(self, _event: Input.Submitted) -> None:
        self._submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "start":
            self._submit()
        else:
            self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)

    def _submit(self) -> None:
        name = self.query_one("#name", Input).value.strip() or "focus"
        raw_minutes = self.query_one("#minutes", Input).value.strip() or "0"
        try:
            minutes = float(raw_minutes)
            if minutes < 0:
                raise ValueError
        except ValueError:
            self.notify("minutes must be a number ≥ 0", severity="error")
            return
        tags = [t.strip() for t in self.query_one("#tags", Input).value.split(",") if t.strip()]
        self.dismiss((name, minutes or None, tags))


# --------------------------------------------------------------------------- #
# main app
# --------------------------------------------------------------------------- #

class HourglassApp(App[None]):
    TITLE = "hourglass"

    CSS = """
    Screen { align: center middle; }
    #main { width: 100%; height: auto; }
    #main Center { height: auto; }
    #countdown { width: auto; margin: 1 2; }
    #status { width: auto; content-align: center middle; margin: 0 2; }
    #cycle { width: auto; margin: 1 2 0 2; color: $text-muted; }
    #progress { width: 50; margin: 1 2; }
    #today { width: auto; min-width: 50; margin: 1 2 0 2; padding: 0 1; border-top: solid $panel-lighten-2; }
    .paused #countdown { color: $warning; text-style: dim; }
    .overrun #countdown { color: $error; }
    .idle #countdown { color: $text-muted; }
    .break #countdown { color: $success; }
    .break.overrun #countdown { color: $warning; }
    NewTimerScreen { align: center middle; }
    #dialog { width: 50; height: auto; padding: 1 2; border: thick $primary; background: $surface; }
    #dialog Input { margin: 1 0 0 0; }
    #buttons { height: auto; margin-top: 1; align-horizontal: right; }
    #buttons Button { margin-left: 1; }
    """

    BINDINGS = [
        Binding("space", "toggle", "Pause/Resume"),
        Binding("p", "toggle", "Pause/Resume", show=False),
        Binding("s", "stop", "Stop"),
        Binding("n", "new", "New"),
        Binding("b", "take_break", "Break"),
        Binding("l", "toggle_today", "Today"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, service: TimerService, *, notifier: Notifier | None = desktop_notify) -> None:
        super().__init__()
        self.service = service
        self.notifier = notifier  # desktop notification on time-up; None disables
        self.timer: Timer | None = None
        self.today: list[Timer] = []
        self._alerted: set[UUID] = set()

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="main"):
            with Center():
                yield Digits("--:--", id="countdown")
            with Center():
                yield Static("", id="status")
            with Center():
                yield Static("", id="cycle")
            with Center():
                yield ProgressBar(id="progress", show_eta=False)
            with Center():
                yield Static("", id="today")
        yield Footer()

    def on_mount(self) -> None:
        # Grab the main screen's widgets once. `self.query_one` searches the *active*
        # screen, so querying from the tick while the new-timer dialog is open would
        # raise NoMatches.
        self._main = self.query_one("#main", Vertical)
        self._countdown = self.query_one("#countdown", Digits)
        self._status = self.query_one("#status", Static)
        self._cycle = self.query_one("#cycle", Static)
        self._progress = self.query_one("#progress", ProgressBar)
        self._today = self.query_one("#today", Static)
        self.sync()
        self.set_interval(TICK_SECONDS, self.refresh_view)
        self.set_interval(SYNC_SECONDS, self.sync)

    # ------------------------------------------------------------- view

    def sync(self) -> None:
        """Re-read the active timer and today's timers from the database."""
        try:
            self.timer = self.service.current()
        except TimerError as exc:
            self.timer = None
            self.notify(str(exc), severity="error")
        self.today = self.service.today()
        self.refresh_view()

    def _after_action(self, timer: Timer | None) -> None:
        """Show the new active timer and reload today's list (it just changed)."""
        self.timer = timer
        self.today = self.service.today()
        self.refresh_view()

    def refresh_view(self) -> None:
        timer = self.timer
        main = self._main
        self._countdown.update(countdown_text(timer))
        self._status.update(status_text(timer))
        self._cycle.update(cycle_text(timer, pomodoros_since_long_break(self.today),
                                      self.service.settings.long_break_every))

        bar = self._progress
        planned = timer.planned_duration if timer else None
        bar.display = planned is not None
        if planned is not None:
            total = planned.total_seconds()
            bar.update(total=total, progress=min(timer.elapsed.total_seconds(), total))

        self._today.update(today_text(self.today))

        main.set_class(timer is None, "idle")
        main.set_class(timer is not None and timer.state is TimerState.PAUSED, "paused")
        main.set_class(timer is not None and timer.overrun, "overrun")
        main.set_class(timer is not None and timer.kind.is_break, "break")
        self.sub_title = "" if timer is None else f"{timer.name} — {timer.state}"
        self._maybe_alert(timer)

    def _maybe_alert(self, timer: Timer | None) -> None:
        """Alert once per timer when its planned time is up: bell, toast, desktop notification."""
        if timer is None or not timer.overrun or timer.id in self._alerted:
            return
        self._alerted.add(timer.id)
        self.bell()
        if timer.kind.is_break:
            toast = "Break's over — press n to start focusing"
            title = "hourglass — break's over"
        else:
            toast = f"Time's up for '{escape(timer.name)}' — press b for a break, s to stop"
            title = "hourglass — time's up"
        self.notify(toast, title="hourglass", timeout=15)
        if self.notifier is not None:
            planned = fmt_duration(timer.planned_duration)
            try:
                self.notifier(title, f"{timer.name} ({planned}) is done")
            except Exception:  # never let a notification failure take down the TUI
                pass

    # ---------------------------------------------------------- actions

    def _run(self, call, *args) -> Timer | None:
        try:
            return call(*args)
        except TimerError as exc:
            self.notify(str(exc), severity="error")
            return None

    def action_toggle(self) -> None:
        if self.timer is None:
            self.notify("no active timer — press n to start one", severity="warning")
            return
        call = self.service.resume if self.timer.state is TimerState.PAUSED else self.service.pause
        if (timer := self._run(call)) is not None:
            self._after_action(timer)

    def action_stop(self) -> None:
        if (timer := self._run(self.service.stop)) is not None:
            self.notify(f"Stopped '{escape(timer.name)}' after {fmt_duration(timer.elapsed)}")
            self._after_action(None)

    def action_new(self) -> None:
        # An active break is fine: starting a focus timer ends it.
        if self.timer is not None and not self.timer.kind.is_break:
            self.notify(f"'{escape(self.timer.name)}' is still {self.timer.state} — stop it first",
                        severity="warning")
            return
        self.push_screen(NewTimerScreen(self.service.settings.focus_minutes), self._start_from_dialog)

    def action_take_break(self) -> None:
        """Stop the active focus timer (if any) and start the next break (short or long)."""
        if (timer := self._run(self.service.start_break)) is not None:
            self.notify(f"{escape(timer.name).capitalize()} — {fmt_duration(timer.planned_duration)}")
            self._after_action(timer)

    def action_toggle_today(self) -> None:
        self._today.display = not self._today.display

    def _start_from_dialog(self, result: NewTimer | None) -> None:
        if result is None:
            return
        name, minutes, tags = result
        if (timer := self._run(self.service.start, name, minutes, tags)) is not None:
            self._after_action(timer)


def run(service: TimerService, *, desktop_notifications: bool = True) -> None:
    HourglassApp(service, notifier=desktop_notify if desktop_notifications else None).run()
