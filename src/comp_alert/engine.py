"""The break logic. No clock, UI or Windows code: everything arrives in tick()."""

from dataclasses import dataclass
from enum import StrEnum

from .config import Timings


class Mode(StrEnum):
    NORMAL = "normal"
    STUDYING = "studying"
    GAMING = "gaming"


class Phase(StrEnum):
    WORKING = "working"  # no break due yet
    DUE = "due"  # waiting for a good moment
    FADING = "fading"  # the screen is darkening
    BREAK = "break"  # dark, counting down


class Action(StrEnum):
    CHIME = "chime"
    NOTIFY = "notify"  # show the small firm reminder


@dataclass(frozen=True)
class Snapshot:
    """What the PC looks like right now."""

    now: float  # seconds on a clock that keeps going during sleep
    idle: float  # seconds since the last mouse or keyboard input
    mode: Mode | None = Mode.NORMAL  # None: can't tell (e.g. the taskbar)
    game_running: bool = False  # a game window exists, even minimised
    game_visible: bool = False  # a game window is open and not minimised


# After touching the PC, the countdown resumes once it's been still this long.
STILL_AFTER = 1.0


class Engine:
    def __init__(self, timings: Timings, now: float) -> None:
        self.timings = timings
        self.mode = Mode.NORMAL
        self.on_ipad = False
        self.game_running = False
        self.break_seconds = 0.0
        self.remaining = 0.0
        self.countdown_paused = False
        self._now = now
        self._mode_since = now
        self._candidate: Mode | None = None
        self._candidate_since = now
        self._adopt_next_mode = True
        self._fade_started = now
        self._ipad_touched = now  # when the PC was last used while on iPad
        self._reset(now)

    # --- What the UI reads -------------------------------------------------

    @property
    def stretch(self) -> float:
        """Continuous screen time since the last real break."""
        return self._now - self._stretch_start

    @property
    def time_left(self) -> float:
        """Seconds until a break is due."""
        due_at = max(self._period_start + self._due_after, self._deferred_until)
        return max(0.0, due_at - self._now)

    @property
    def orange(self) -> float:
        """0.0 is green, 1.0 is fully orange."""
        if self.waiting_for_match:
            return 1.0
        return max(0.0, 1.0 - self.time_left / self.timings.orange_before_due)

    @property
    def overlay_up(self) -> bool:
        return self.phase in (Phase.FADING, Phase.BREAK)

    @property
    def darkness(self) -> float:
        """How far the fade has got, from 0.0 to 1.0."""
        return self.darkness_at(self._now)

    def darkness_at(self, now: float) -> float:
        """The same, between ticks, so the screen can fade smoothly."""
        if self.phase is Phase.BREAK:
            return 1.0
        if self.phase is Phase.FADING:
            elapsed = max(0.0, now - self._fade_started)
            return min(1.0, elapsed / self.timings.fade_duration)
        return 0.0

    @property
    def awaiting_start(self) -> bool:
        """An iPad break only counts down after "Start break" is pressed."""
        return self.phase is Phase.BREAK and self.on_ipad

    @property
    def firm(self) -> bool:
        return self.stretch >= self.timings.firm_reminder

    @property
    def keep_awake(self) -> bool:
        """Stop the PC sleeping while on iPad, but not all night if forgotten."""
        untouched = self._now - self._ipad_touched
        return self.on_ipad and untouched < self.timings.firm_reminder

    @property
    def pending_mode(self) -> Mode | None:
        """The mode it will switch to if the same app stays in front."""
        return self._candidate

    # --- What the user can do ----------------------------------------------

    def snooze(self) -> None:
        self._dismiss()
        self._deferred_until = self._now + self.timings.snooze_length

    def finish_problem(self) -> None:
        self._dismiss()
        self._deferred_until = self._now + self.timings.finish_problem_delay

    def finish_match(self) -> None:
        self._dismiss()
        self.waiting_for_match = True

    def skip(self) -> None:
        """Wait one more full period. This does not count as a break."""
        self._dismiss()
        self._period_start = self._now

    def start_break(self) -> None:
        """Start an iPad break, which turns the toggle off."""
        if not self.overlay_up:
            return
        self.set_on_ipad(False)
        if self.phase is Phase.FADING:
            self._go_dark()

    def set_on_ipad(self, on: bool) -> None:
        """Tray toggle. A future iPad link would call this too."""
        self.on_ipad = on
        self._ipad_touched = self._now
        if on:
            self._change_mode(Mode.STUDYING)
        else:
            self._adopt_next_mode = True

    def set_mode(self, mode: Mode) -> None:
        """The user corrected the mode, so don't wait before switching."""
        if not self.on_ipad:
            self._change_mode(mode)

    # --- The clock ---------------------------------------------------------

    def tick(self, s: Snapshot) -> list[Action]:
        gap = s.now - self._now
        self._now = s.now
        self.game_running = s.game_running
        actions: list[Action] = []

        left_game = self._update_mode(s)
        if self.waiting_for_match and (left_game or not s.game_running):
            self.waiting_for_match = False
            left_game = True

        if self.on_ipad:
            self._ipad_touched = max(self._ipad_touched, s.now - s.idle)
            if gap >= self.timings.ipad_off_after_sleep:
                self.set_on_ipad(False)  # Left on by mistake.

        # A long gap between ticks means the PC was asleep.
        if not self.on_ipad and (
            gap >= self.timings.break_reset
            or (s.idle >= self.timings.break_reset and not self.overlay_up)
        ):
            self._reset(s.now)
            return actions

        if self.overlay_up:
            if self._tick_overlay(s, gap):
                self._reset(s.now)
                return [Action.CHIME]
        if not self.overlay_up:
            self._tick_waiting(s, left_game, actions)
        self._check_firm_reminder(s, actions)
        return actions

    def _tick_overlay(self, s: Snapshot, gap: float) -> bool:
        """Advance the fade or countdown. True when the break is finished."""
        if s.game_visible:
            self._close_overlay()
        elif self.phase is Phase.FADING:
            # Moving the mouse doesn't cancel this. Only a choice or Escape does.
            if self.darkness >= 1.0:
                self._go_dark()
        elif not self.awaiting_start:
            self.countdown_paused = s.idle < STILL_AFTER
            if not self.countdown_paused:
                self.remaining -= gap
            return self.remaining <= 0
        return False

    def _tick_waiting(
        self, s: Snapshot, left_game: bool, actions: list[Action]
    ) -> None:
        if self.time_left > 0 or self.waiting_for_match:
            self.phase = Phase.WORKING
            self._due_since = None
            return
        if self._due_since is None:
            self._due_since = s.now
        self.phase = Phase.DUE

        if s.game_visible or self.mode is Mode.GAMING:
            return
        waited = (
            self.mode is Mode.NORMAL
            and s.now - max(self._due_since, self._mode_since)
            >= self.timings.normal_max_wait
        )
        if left_game or waited or s.idle >= self.timings.pause_length:
            self.phase = Phase.FADING
            self._fade_started = s.now
            long = self.stretch >= self.timings.long_break_after
            self.break_seconds = (
                self.timings.long_break_length if long else self.timings.break_length
            )
            if self.on_ipad:
                actions.append(Action.CHIME)

    def _check_firm_reminder(self, s: Snapshot, actions: list[Action]) -> None:
        if self.stretch < self.timings.firm_reminder * (self._firm_count + 1):
            return
        if self.phase is Phase.FADING:
            return  # A game can still cut the fade short, so it isn't given yet.
        self._mark_firm_given()
        if self.phase is Phase.BREAK and not self.awaiting_start:
            return  # The dark screen is already the reminder.
        if Action.CHIME not in actions:
            actions.append(Action.CHIME)
        in_game = s.game_visible or self.mode is Mode.GAMING
        if not in_game and not self.overlay_up:
            actions.append(Action.NOTIFY)

    def _update_mode(self, s: Snapshot) -> bool:
        """Follow the detected mode. True if the user just left a game."""
        if self.on_ipad:
            return False
        if self._adopt_next_mode and s.mode is not None:
            self._change_mode(s.mode)
            return False

        was_gaming = self.mode is Mode.GAMING
        if was_gaming and not s.game_running and s.mode is not Mode.GAMING:
            self._change_mode(s.mode or Mode.NORMAL)  # The game closed.
            return True

        if s.mode is self.mode:
            self._candidate = None
        elif s.mode is not None and s.mode is not self._candidate:
            self._candidate = s.mode
            self._candidate_since = s.now
        if (
            self._candidate is not None
            and s.now - self._candidate_since >= self.timings.mode_switch_delay
        ):
            self._change_mode(self._candidate)
            return was_gaming
        return False

    def _change_mode(self, mode: Mode) -> None:
        if mode is not self.mode:
            self.mode = mode
            self._mode_since = self._now
        self._candidate = None
        self._adopt_next_mode = False

    def _go_dark(self) -> None:
        self.phase = Phase.BREAK
        self.remaining = self.break_seconds
        self.countdown_paused = False

    def _close_overlay(self) -> None:
        self.phase = Phase.WORKING

    def _dismiss(self) -> None:
        """The user chose to carry on, so they have seen the message."""
        if self.overlay_up:
            self._mark_firm_given()
        self._close_overlay()

    def _mark_firm_given(self) -> None:
        self._firm_count = int(self.stretch // self.timings.firm_reminder)

    def _reset(self, now: float) -> None:
        """A real break happened: start counting from zero."""
        self.phase = Phase.WORKING
        self._stretch_start = now
        self._period_start = now
        self._deferred_until = now
        self._due_since: float | None = None
        self.waiting_for_match = False
        self._firm_count = 0

    @property
    def _due_after(self) -> float:
        return {
            Mode.NORMAL: self.timings.normal_due,
            Mode.STUDYING: self.timings.studying_due,
            Mode.GAMING: self.timings.gaming_due,
        }[self.mode]
