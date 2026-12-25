"""Break logic, driven by a fake clock."""

import pytest

from comp_alert.config import DEFAULT_TOML, parse
from comp_alert.engine import Action, Engine, Mode, Phase, Snapshot

SEC, MIN, HOUR = 1, 60, 3600


class Pc:
    """A pretend PC: a clock, an idle timer and a foreground app."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.last_input = self.now
        self.mode: Mode | None = Mode.NORMAL
        self.game_running = False
        self.game_visible = False
        self.engine = Engine(parse(DEFAULT_TOML).timings, self.now)
        self.actions: list[Action] = []

    def tick(self, step: float = 1.0, active: bool = True) -> list[Action]:
        self.now += step
        if active:
            self.last_input = self.now
        new = self.engine.tick(
            Snapshot(
                self.now,
                self.now - self.last_input,
                self.mode,
                self.game_running,
                self.game_visible,
            )
        )
        self.actions += new
        return new

    def work(self, seconds: float) -> None:
        for _ in range(int(seconds)):
            self.tick()

    def rest(self, seconds: float) -> None:
        for _ in range(int(seconds)):
            self.tick(active=False)

    def play(self) -> None:
        self.mode, self.game_running, self.game_visible = Mode.GAMING, True, True

    def quit_game(self) -> None:
        self.mode, self.game_running, self.game_visible = Mode.NORMAL, False, False

    @property
    def phase(self) -> Phase:
        return self.engine.phase


@pytest.fixture
def pc() -> Pc:
    return Pc()


def reach_countdown(pc: Pc, minutes: float = 41) -> None:
    pc.work(minutes * MIN)
    pc.rest(20 + 3)
    assert pc.phase is Phase.BREAK


# --- Screen time -----------------------------------------------------------


def test_due_after_normal_due(pc):
    pc.work(40 * MIN - 1)
    assert pc.phase is Phase.WORKING
    pc.work(1)
    assert pc.phase is Phase.DUE


def test_idle_for_break_reset_counts_as_a_break(pc):
    pc.work(39 * MIN)
    pc.rest(5 * MIN)
    pc.work(39 * MIN)
    assert pc.phase is Phase.WORKING


def test_short_idle_does_not_reset(pc):
    pc.work(30 * MIN)
    pc.rest(4 * MIN)
    pc.work(6 * MIN)
    assert pc.phase is Phase.DUE


def test_sleep_counts_as_a_break_even_though_waking_is_input(pc):
    pc.work(45 * MIN)
    pc.tick(step=30 * MIN)
    assert pc.phase is Phase.WORKING
    assert pc.engine.stretch == 0


def test_icon_turns_orange_gradually(pc):
    pc.work(20 * MIN)
    assert pc.engine.orange == 0
    pc.work(12.5 * MIN)
    assert pc.engine.orange == pytest.approx(0.5, abs=0.01)
    pc.work(8 * MIN)
    assert pc.engine.orange == 1


# --- Waiting for a good moment ---------------------------------------------


def test_nothing_is_shown_or_played_while_waiting(pc):
    pc.work(45 * MIN)
    assert pc.phase is Phase.DUE
    assert pc.engine.darkness == 0
    assert pc.actions == []


def test_natural_pause_starts_the_fade(pc):
    pc.work(41 * MIN)
    pc.rest(19)
    assert pc.phase is Phase.DUE
    pc.rest(2)
    assert pc.phase is Phase.FADING


def test_fade_is_gradual(pc):
    pc.work(41 * MIN)
    pc.rest(20)
    assert pc.engine.darkness == 0
    pc.tick(step=1.5, active=False)
    assert pc.engine.darkness == pytest.approx(0.5)


def test_using_the_mouse_does_not_cancel_a_fade(pc):
    pc.work(41 * MIN)
    pc.rest(20)
    assert pc.phase is Phase.FADING
    pc.work(3)
    assert pc.phase is Phase.BREAK
    assert pc.engine.remaining == 2 * MIN  # It waits until you're still.


def test_choices_still_cancel_a_fade(pc):
    pc.work(41 * MIN)
    pc.rest(20)
    pc.engine.snooze()
    pc.rest(10)
    assert pc.phase is Phase.WORKING


def test_normal_max_wait_fades_anyway_and_keeps_going(pc):
    pc.work(50 * MIN - 1)
    assert pc.phase is Phase.DUE
    pc.work(1)
    assert pc.phase is Phase.FADING
    pc.work(3)
    assert pc.phase is Phase.BREAK


def test_studying_only_darkens_at_a_pause(pc):
    pc.mode = Mode.STUDYING
    pc.work(110 * MIN)
    assert pc.phase is Phase.DUE
    pc.rest(20)
    assert pc.phase is Phase.FADING


def test_max_wait_starts_over_when_studying_ends(pc):
    pc.mode = Mode.STUDYING
    pc.work(80 * MIN)
    pc.mode = Mode.NORMAL
    pc.work(4 * MIN)
    assert pc.engine.mode is Mode.NORMAL
    assert pc.phase is Phase.DUE
    pc.work(8 * MIN)
    assert pc.phase is Phase.DUE
    pc.work(2 * MIN)
    assert pc.engine.overlay_up


# --- The break -------------------------------------------------------------


def test_chimes_as_the_screen_starts_to_darken(pc):
    pc.work(41 * MIN)
    pc.rest(19)
    assert pc.actions == []
    assert pc.tick(active=False) == [Action.CHIME]
    assert pc.phase is Phase.FADING


def test_full_break_ends_silently_and_resets(pc):
    reach_countdown(pc)
    pc.actions.clear()
    pc.rest(2 * MIN + 1)
    assert pc.actions == []
    assert pc.phase is Phase.WORKING
    assert pc.engine.stretch < 5


def test_countdown_only_runs_while_untouched(pc):
    reach_countdown(pc)
    before = pc.engine.remaining
    pc.work(5 * MIN)
    assert pc.engine.remaining == before
    assert pc.engine.countdown_paused
    pc.rest(10)
    assert pc.engine.remaining == pytest.approx(before - 10, abs=1)


def test_two_hours_earns_a_long_break_that_runs_in_full(pc):
    pc.mode = Mode.STUDYING
    pc.work(2 * HOUR)
    pc.actions.clear()
    pc.rest(20 + 61)
    assert pc.engine.break_seconds == 10 * MIN
    pc.rest(9 * MIN)
    assert pc.phase is Phase.BREAK
    pc.rest(MIN)
    assert pc.phase is Phase.WORKING
    assert pc.actions == [Action.CHIME]


# --- Let me finish, skip, Escape -------------------------------------------


def test_snooze_comes_back_after_fifteen_minutes(pc):
    reach_countdown(pc)
    pc.engine.snooze()
    assert pc.engine.darkness == 0
    pc.work(15 * MIN - 1)
    assert pc.phase is Phase.WORKING
    pc.work(1)
    assert pc.phase is Phase.DUE


def test_this_problem_waits_for_the_next_pause_after_the_delay(pc):
    pc.mode = Mode.STUDYING
    reach_countdown(pc, 51)
    pc.engine.finish_problem()
    pc.work(4 * MIN)
    pc.rest(40)
    assert pc.phase is Phase.WORKING
    pc.work(30)
    assert pc.phase is Phase.DUE
    pc.rest(20)
    assert pc.phase is Phase.FADING


def test_this_match_waits_until_the_game_closes(pc):
    pc.play()
    pc.work(61 * MIN)
    pc.mode, pc.game_visible = Mode.NORMAL, False  # minimised
    pc.work(3 * MIN + 1)
    assert pc.phase is Phase.FADING
    pc.engine.finish_match()
    pc.play()
    pc.work(30 * MIN)
    assert pc.phase is Phase.WORKING
    pc.quit_game()
    pc.work(1)
    assert pc.phase is Phase.FADING


def test_skip_waits_a_full_period_but_is_not_a_break(pc):
    reach_countdown(pc)
    pc.engine.skip()
    pc.work(39 * MIN)
    assert pc.phase is Phase.WORKING
    pc.work(1 * MIN)
    assert pc.phase is Phase.DUE
    assert pc.engine.stretch > 80 * MIN


# --- Gaming ----------------------------------------------------------------


def test_never_darkens_in_a_game_even_when_still(pc):
    pc.play()
    pc.work(70 * MIN)
    pc.rest(4 * MIN)
    assert pc.phase is Phase.DUE
    assert pc.actions == []


def test_leaving_a_game_starts_a_fade(pc):
    pc.play()
    pc.work(70 * MIN)
    pc.quit_game()
    pc.work(1)
    assert pc.phase is Phase.FADING


def test_quick_alt_tab_is_not_leaving_the_game(pc):
    pc.play()
    pc.work(70 * MIN)
    pc.mode, pc.game_visible = Mode.NORMAL, False
    pc.work(2 * MIN)
    assert pc.engine.mode is Mode.GAMING
    assert pc.phase is Phase.DUE
    pc.work(1 * MIN + 1)
    assert pc.phase is Phase.FADING


def test_game_on_the_other_monitor_blocks_darkening(pc):
    pc.play()
    pc.work(41 * MIN)
    pc.mode = Mode.NORMAL
    pc.work(30 * MIN)
    pc.rest(60)
    assert pc.engine.mode is Mode.NORMAL
    assert pc.phase is Phase.DUE


def test_new_game_blocks_darkening_before_the_mode_switches(pc):
    pc.work(49 * MIN)
    pc.play()
    pc.work(2 * MIN)
    assert pc.engine.mode is Mode.NORMAL
    assert pc.phase is Phase.DUE


@pytest.mark.parametrize("seconds_after_pause", [21, 60])
def test_a_game_appearing_clears_the_screen_at_once(pc, seconds_after_pause):
    pc.work(41 * MIN)
    pc.rest(seconds_after_pause)
    assert pc.engine.overlay_up
    pc.play()
    pc.tick(active=False)
    assert pc.engine.darkness == 0
    assert not pc.engine.overlay_up


# --- Firm reminder ---------------------------------------------------------


def test_firm_reminder_outside_a_game(pc):
    pc.mode = Mode.STUDYING
    pc.work(2 * HOUR - 1)
    assert pc.actions == []
    pc.work(1)
    assert pc.actions == [Action.CHIME, Action.NOTIFY]
    pc.work(30 * MIN)
    assert len(pc.actions) == 2


def test_firm_reminder_in_a_game_is_only_a_chime(pc):
    pc.play()
    pc.work(2 * HOUR + 1)
    assert pc.actions == [Action.CHIME]


def test_skipping_does_not_dodge_the_firm_reminder(pc):
    reach_countdown(pc)
    pc.engine.skip()
    pc.mode = Mode.STUDYING
    pc.work(80 * MIN)
    assert Action.NOTIFY in pc.actions


# --- Mode switching --------------------------------------------------------


def test_first_mode_is_adopted_at_once(pc):
    pc.mode = Mode.STUDYING
    pc.work(1)
    assert pc.engine.mode is Mode.STUDYING


def test_mode_changes_only_after_the_delay(pc):
    pc.work(1)
    pc.mode = Mode.STUDYING
    pc.work(3 * MIN)
    assert pc.engine.mode is Mode.NORMAL
    pc.work(1)
    assert pc.engine.mode is Mode.STUDYING


def test_going_back_restarts_the_delay(pc):
    pc.work(1)
    for _ in range(3):
        pc.mode = Mode.STUDYING
        pc.work(2 * MIN)
        pc.mode = Mode.NORMAL
        pc.work(5)
    assert pc.engine.mode is Mode.NORMAL


def test_clicking_the_taskbar_does_not_restart_the_delay(pc):
    pc.work(1)
    pc.mode = Mode.STUDYING
    pc.work(2 * MIN)
    pc.mode = None
    pc.work(2)
    pc.mode = Mode.STUDYING
    pc.work(1 * MIN)
    assert pc.engine.mode is Mode.STUDYING


def test_manual_correction_is_immediate(pc):
    pc.work(1)
    pc.engine.set_mode(Mode.STUDYING)
    assert pc.engine.mode is Mode.STUDYING


# --- On iPad ---------------------------------------------------------------


def ipad_break(pc: Pc) -> None:
    pc.work(1)
    pc.engine.set_on_ipad(True)
    pc.rest(50 * MIN)


def test_idle_pc_is_not_a_break_on_ipad(pc):
    ipad_break(pc)
    assert pc.engine.mode is Mode.STUDYING
    assert pc.phase is Phase.FADING
    assert pc.actions == [Action.CHIME]


def test_ipad_countdown_waits_for_start_which_turns_the_toggle_off(pc):
    ipad_break(pc)
    pc.rest(20 * MIN)
    assert pc.engine.awaiting_start
    assert pc.engine.remaining == 2 * MIN
    pc.tick()
    pc.engine.start_break()
    assert not pc.engine.on_ipad
    pc.rest(2 * MIN + 2)
    assert pc.actions == [Action.CHIME]
    assert pc.phase is Phase.WORKING


def test_let_me_finish_keeps_the_ipad_toggle_on(pc):
    ipad_break(pc)
    pc.rest(61)
    pc.engine.finish_problem()
    assert pc.engine.on_ipad
    pc.rest(5 * MIN)
    assert pc.phase is Phase.FADING


def test_start_break_during_the_ipad_fade_goes_dark(pc):
    ipad_break(pc)
    pc.engine.start_break()
    assert pc.phase is Phase.BREAK
    assert not pc.engine.awaiting_start


def test_pc_stays_awake_on_ipad_but_not_forever(pc):
    pc.work(1)
    assert not pc.engine.keep_awake
    pc.engine.set_on_ipad(True)
    assert pc.engine.keep_awake
    pc.rest(2 * HOUR)
    assert not pc.engine.keep_awake


# --- Found in review -------------------------------------------------------


def test_firm_reminder_survives_a_fade_cut_short_by_a_game(pc):
    pc.mode = Mode.STUDYING
    pc.work(2 * HOUR - 21)
    pc.rest(22)
    assert pc.phase is Phase.FADING
    pc.actions.clear()
    pc.play()
    pc.work(1)
    assert pc.actions == [Action.CHIME]


def test_dismissing_a_firm_fade_does_not_nag_straight_away(pc):
    pc.mode = Mode.STUDYING
    pc.work(2 * HOUR - 21)
    pc.rest(22)
    pc.actions.clear()
    pc.engine.snooze()
    pc.work(10)
    assert pc.actions == []


def test_ipad_keeps_the_pc_awake_for_two_hours_from_the_last_touch(pc):
    pc.work(110 * MIN)
    pc.engine.set_on_ipad(True)
    pc.rest(119 * MIN)
    assert pc.engine.keep_awake
    pc.work(1)
    pc.rest(119 * MIN)
    assert pc.engine.keep_awake
    pc.rest(2 * MIN)
    assert not pc.engine.keep_awake


def test_ipad_left_on_overnight_turns_off_and_counts_as_a_break(pc):
    pc.work(1)
    pc.engine.set_on_ipad(True)
    pc.rest(30 * MIN)
    pc.tick(step=8 * HOUR)
    assert not pc.engine.on_ipad
    assert pc.engine.stretch == 0
    assert pc.actions == []


def test_a_short_lid_close_keeps_ipad_on(pc):
    pc.work(1)
    pc.engine.set_on_ipad(True)
    pc.rest(20 * MIN)
    pc.tick(step=20 * MIN)
    assert pc.engine.on_ipad
    assert pc.engine.stretch > 40 * MIN


def test_pending_mode_is_reported_while_waiting_to_switch(pc):
    pc.work(1)
    pc.mode = Mode.STUDYING
    pc.work(10)
    assert (pc.engine.mode, pc.engine.pending_mode) == (Mode.NORMAL, Mode.STUDYING)
