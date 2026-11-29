import pytest

from controller_layout_swapper.controls import Button, DpadAxis, Stick, StickAxis, Trigger
from controller_layout_swapper.engine import Engine, EngineState, MasterChanged, Step
from controller_layout_swapper.events import (
    ButtonEvent,
    DpadEvent,
    PadEvent,
    StickEvent,
    TriggerEvent,
)
from controller_layout_swapper.profile import (
    BoosterSettings,
    ButtonSwap,
    Profile,
    SpeedSettings,
    StickSpeed,
    StickSwap,
    Swap,
    SwapEntry,
    TriggerAsButton,
    TriggerButtonSwap,
    TriggerSwap,
    TriggerThresholds,
)


def entry(swap: Swap, *, enabled: bool = True, label: str = "swap") -> SwapEntry:
    return SwapEntry(label=label, swap=swap, enabled=enabled)


def make_engine(*entries: SwapEntry, master: bool = True, hold_ms: int = 1000) -> Engine:
    profile = Profile(
        name="test",
        enabled=master,
        hold_ms=hold_ms,
        thresholds=TriggerThresholds(press=0.5, release=0.4),
        swaps=entries,
    )
    return Engine(profile)


def press(button: Button) -> ButtonEvent:
    return ButtonEvent(button, pressed=True)


def release(button: Button) -> ButtonEvent:
    return ButtonEvent(button, pressed=False)


def outputs(engine: Engine, *events: PadEvent, now_ms: int = 0) -> tuple[PadEvent, ...]:
    result: list[PadEvent] = []
    for event in events:
        result.extend(engine.handle(event, now_ms).outputs)
    return tuple(result)


class TestRouting:
    def test_master_off_passes_every_event_kind_unchanged(self) -> None:
        engine = make_engine(
            entry(StickSwap()),
            entry(TriggerSwap()),
            entry(ButtonSwap(Button.A, Button.B)),
            master=False,
        )
        events: list[PadEvent] = [
            press(Button.A),
            StickEvent(StickAxis.LX, 1000),
            TriggerEvent(Trigger.LT, 100),
            DpadEvent(DpadAxis.X, -1),
        ]
        for event in events:
            assert engine.handle(event, 0) == Step(outputs=(event,), master_changed=None)

    def test_button_swap_outputs_first_as_second_and_second_as_first(self) -> None:
        engine = make_engine(entry(ButtonSwap(Button.LB, Button.RB)))
        assert outputs(engine, press(Button.LB)) == (press(Button.RB),)
        assert outputs(engine, press(Button.RB)) == (press(Button.LB),)
        assert outputs(engine, release(Button.LB)) == (release(Button.RB),)
        assert outputs(engine, release(Button.RB)) == (release(Button.LB),)

    def test_button_swap_leaves_other_buttons_unchanged(self) -> None:
        engine = make_engine(entry(ButtonSwap(Button.LB, Button.RB)))
        assert outputs(engine, press(Button.A), release(Button.A)) == (
            press(Button.A),
            release(Button.A),
        )

    def test_stick_swap_exchanges_left_and_right_axes(self) -> None:
        engine = make_engine(entry(StickSwap()))
        assert outputs(
            engine,
            StickEvent(StickAxis.LX, 100),
            StickEvent(StickAxis.LY, -200),
            StickEvent(StickAxis.RX, 300),
            StickEvent(StickAxis.RY, -400),
        ) == (
            StickEvent(StickAxis.RX, 100),
            StickEvent(StickAxis.RY, -200),
            StickEvent(StickAxis.LX, 300),
            StickEvent(StickAxis.LY, -400),
        )

    def test_stick_swap_exchanges_stick_clicks(self) -> None:
        engine = make_engine(entry(StickSwap()))
        assert outputs(engine, press(Button.L3), release(Button.L3)) == (
            press(Button.R3),
            release(Button.R3),
        )
        assert outputs(engine, press(Button.R3), release(Button.R3)) == (
            press(Button.L3),
            release(Button.L3),
        )

    def test_turning_on_the_stick_swap_turns_off_an_enabled_swap_using_l3(self) -> None:
        engine = make_engine(
            entry(ButtonSwap(Button.L3, Button.X), enabled=True),
            entry(StickSwap(), enabled=False),
        )
        engine.set_swap(1, True)
        assert engine.state == EngineState(master=True, swaps=(False, True))

    def test_trigger_swap_exchanges_lt_and_rt_values(self) -> None:
        engine = make_engine(entry(TriggerSwap()))
        assert outputs(engine, TriggerEvent(Trigger.LT, 100), TriggerEvent(Trigger.RT, 200)) == (
            TriggerEvent(Trigger.RT, 100),
            TriggerEvent(Trigger.LT, 200),
        )

    def test_disabled_swap_has_no_effect(self) -> None:
        engine = make_engine(entry(ButtonSwap(Button.LB, Button.RB), enabled=False))
        assert outputs(engine, press(Button.LB)) == (press(Button.LB),)


class TestTriggerButtonSwap:
    def test_trigger_presses_the_button_once_at_the_press_threshold(self) -> None:
        engine = make_engine(entry(TriggerButtonSwap(Trigger.RT, Button.RB)))
        assert outputs(engine, TriggerEvent(Trigger.RT, 127)) == ()
        assert outputs(engine, TriggerEvent(Trigger.RT, 128)) == (press(Button.RB),)
        assert outputs(engine, TriggerEvent(Trigger.RT, 255)) == ()

    def test_trigger_emits_nothing_between_the_thresholds(self) -> None:
        engine = make_engine(entry(TriggerButtonSwap(Trigger.RT, Button.RB)))
        outputs(engine, TriggerEvent(Trigger.RT, 200))
        assert outputs(engine, TriggerEvent(Trigger.RT, 110), TriggerEvent(Trigger.RT, 102)) == ()

    def test_trigger_releases_the_button_once_below_the_release_threshold(self) -> None:
        engine = make_engine(entry(TriggerButtonSwap(Trigger.RT, Button.RB)))
        outputs(engine, TriggerEvent(Trigger.RT, 200))
        assert outputs(engine, TriggerEvent(Trigger.RT, 101)) == (release(Button.RB),)
        assert outputs(engine, TriggerEvent(Trigger.RT, 0)) == ()

    def test_button_outputs_full_trigger_on_press_and_zero_on_release(self) -> None:
        engine = make_engine(entry(TriggerButtonSwap(Trigger.RT, Button.RB)))
        assert outputs(engine, press(Button.RB)) == (TriggerEvent(Trigger.RT, 255),)
        assert outputs(engine, release(Button.RB)) == (TriggerEvent(Trigger.RT, 0),)


class TestStateChange:
    def test_state_reports_the_profile_master_and_swap_toggles(self) -> None:
        engine = make_engine(
            entry(StickSwap(), enabled=True),
            entry(TriggerSwap(), enabled=False),
            master=False,
        )
        assert engine.state == EngineState(master=False, swaps=(True, False))

    def test_master_change_releases_pressed_outputs_and_centers_moved_axes(self) -> None:
        engine = make_engine(entry(ButtonSwap(Button.LB, Button.RB)))
        outputs(
            engine,
            press(Button.LB),
            TriggerEvent(Trigger.LT, 100),
            StickEvent(StickAxis.LX, 20000),
            DpadEvent(DpadAxis.X, -1),
        )
        assert engine.set_master(False) == Step(
            outputs=(
                release(Button.RB),
                TriggerEvent(Trigger.LT, 0),
                StickEvent(StickAxis.LX, 0),
                DpadEvent(DpadAxis.X, 0),
            ),
            master_changed=MasterChanged(enabled=False),
        )
        assert engine.state == EngineState(master=False, swaps=(True,))

    def test_setting_master_to_its_current_value_changes_nothing(self) -> None:
        engine = make_engine(entry(StickSwap()))
        outputs(engine, StickEvent(StickAxis.LX, 20000))
        assert engine.set_master(True) == Step(outputs=(), master_changed=None)
        assert outputs(engine, StickEvent(StickAxis.LX, 21000)) == (
            StickEvent(StickAxis.RX, 21000),
        )

    def test_button_held_across_a_change_outputs_nothing_until_pressed_again(self) -> None:
        engine = make_engine(entry(ButtonSwap(Button.LB, Button.RB)))
        outputs(engine, press(Button.LB))
        engine.set_master(False)
        assert outputs(engine, release(Button.LB)) == ()
        assert outputs(engine, press(Button.LB)) == (press(Button.LB),)

    def test_stick_axis_held_across_a_change_is_muted_until_within_rest(self) -> None:
        engine = make_engine(entry(StickSwap()))
        outputs(engine, StickEvent(StickAxis.LX, 20000))
        engine.set_master(False)
        assert outputs(engine, StickEvent(StickAxis.LX, 21000)) == ()
        assert outputs(engine, StickEvent(StickAxis.LX, -6554)) == ()
        assert outputs(engine, StickEvent(StickAxis.LX, 6553)) == (StickEvent(StickAxis.LX, 6553),)
        assert outputs(engine, StickEvent(StickAxis.LX, 10000)) == (
            StickEvent(StickAxis.LX, 10000),
        )

    def test_trigger_held_across_a_change_is_muted_until_at_rest(self) -> None:
        engine = make_engine(entry(TriggerSwap()))
        outputs(engine, TriggerEvent(Trigger.RT, 200))
        engine.set_master(False)
        assert outputs(engine, TriggerEvent(Trigger.RT, 210)) == ()
        assert outputs(engine, TriggerEvent(Trigger.RT, 13)) == ()
        assert outputs(engine, TriggerEvent(Trigger.RT, 12)) == (TriggerEvent(Trigger.RT, 12),)
        assert outputs(engine, TriggerEvent(Trigger.RT, 50)) == (TriggerEvent(Trigger.RT, 50),)

    def test_swap_toggle_change_applies_the_same_transition(self) -> None:
        engine = make_engine(entry(StickSwap(), enabled=False))
        outputs(engine, StickEvent(StickAxis.LX, 20000))
        assert engine.set_swap(0, True) == Step(
            outputs=(StickEvent(StickAxis.LX, 0),), master_changed=None
        )
        assert engine.state == EngineState(master=True, swaps=(True,))
        assert outputs(engine, StickEvent(StickAxis.LX, 21000)) == ()
        assert outputs(engine, StickEvent(StickAxis.LX, 0)) == ()
        assert outputs(engine, StickEvent(StickAxis.LX, 10000)) == (
            StickEvent(StickAxis.RX, 10000),
        )

    def test_swap_toggle_change_with_master_off_emits_nothing(self) -> None:
        engine = make_engine(entry(StickSwap(), enabled=False), master=False)
        outputs(engine, StickEvent(StickAxis.LX, 20000))
        assert engine.set_swap(0, True) == Step(outputs=(), master_changed=None)
        assert engine.state == EngineState(master=False, swaps=(True,))
        assert outputs(engine, StickEvent(StickAxis.LX, 21000)) == (
            StickEvent(StickAxis.LX, 21000),
        )

    def test_turning_on_a_swap_turns_off_enabled_swaps_sharing_a_control(self) -> None:
        engine = make_engine(
            entry(ButtonSwap(Button.LB, Button.RB), enabled=True),
            entry(TriggerButtonSwap(Trigger.RT, Button.RB), enabled=False),
            entry(ButtonSwap(Button.A, Button.B), enabled=True),
        )
        outputs(engine, press(Button.LB))
        assert engine.set_swap(1, True) == Step(outputs=(release(Button.RB),), master_changed=None)
        assert engine.state == EngineState(master=True, swaps=(False, True, True))
        assert outputs(engine, TriggerEvent(Trigger.RT, 255)) == (press(Button.RB),)
        assert outputs(engine, press(Button.A)) == (press(Button.B),)
        assert outputs(engine, release(Button.LB)) == ()
        assert outputs(engine, press(Button.LB)) == (press(Button.LB),)

    @pytest.mark.parametrize("index", [1, -1])
    def test_set_swap_with_an_index_outside_the_profile_raises_index_error(
        self, index: int
    ) -> None:
        engine = make_engine(entry(StickSwap()))
        with pytest.raises(IndexError, match=f"no swap at index {index}"):
            engine.set_swap(index, True)


class TestReleaseAll:
    def test_release_all_outputs_rest_values_only_for_outputs_not_at_rest(self) -> None:
        engine = make_engine()
        outputs(engine, press(Button.A), TriggerEvent(Trigger.RT, 50), StickEvent(StickAxis.LX, 1))
        assert engine.release_all() == (
            release(Button.A),
            TriggerEvent(Trigger.RT, 0),
            StickEvent(StickAxis.LX, 0),
        )
        assert engine.release_all() == ()

    def test_release_all_resets_physical_state_and_mutes(self) -> None:
        engine = make_engine(entry(StickSwap()))
        outputs(engine, StickEvent(StickAxis.LX, 20000))
        engine.set_master(False)
        assert engine.release_all() == ()
        assert outputs(engine, StickEvent(StickAxis.LX, 20000)) == (
            StickEvent(StickAxis.LX, 20000),
        )


class TestChord:
    def test_l3_alone_and_r3_alone_are_forwarded(self) -> None:
        engine = make_engine()
        assert outputs(engine, press(Button.L3), release(Button.L3)) == (
            press(Button.L3),
            release(Button.L3),
        )
        assert outputs(engine, press(Button.R3), release(Button.R3)) == (
            press(Button.R3),
            release(Button.R3),
        )

    def test_second_chord_button_is_not_forwarded_and_releases_the_first_output(self) -> None:
        engine = make_engine(entry(ButtonSwap(Button.L3, Button.X)))
        assert outputs(engine, press(Button.L3)) == (press(Button.X),)
        assert outputs(engine, press(Button.R3)) == (release(Button.X),)

    def test_chord_held_for_hold_ms_flips_the_master_switch_on_tick(self) -> None:
        engine = make_engine(entry(StickSwap()), hold_ms=1000)
        outputs(engine, StickEvent(StickAxis.LX, 20000), now_ms=0)
        outputs(engine, press(Button.L3), press(Button.R3), now_ms=100)
        assert engine.tick(1099) == Step(outputs=(), master_changed=None)
        assert engine.tick(1100) == Step(
            outputs=(StickEvent(StickAxis.RX, 0),),
            master_changed=MasterChanged(enabled=False),
        )
        assert engine.state.master is False

    def test_chord_held_for_hold_ms_flips_before_the_event_that_arrives_late(self) -> None:
        engine = make_engine(entry(StickSwap()), hold_ms=1000)
        outputs(engine, StickEvent(StickAxis.LX, 20000), now_ms=0)
        outputs(engine, press(Button.L3), press(Button.R3), now_ms=0)
        assert engine.handle(StickEvent(StickAxis.LY, 5000), 1500) == Step(
            outputs=(StickEvent(StickAxis.RX, 0), StickEvent(StickAxis.LY, 5000)),
            master_changed=MasterChanged(enabled=False),
        )

    def test_chord_fires_once_per_arming(self) -> None:
        engine = make_engine(hold_ms=1000)
        outputs(engine, press(Button.L3), press(Button.R3), now_ms=0)
        assert engine.tick(1000).master_changed == MasterChanged(enabled=False)
        assert engine.tick(5000) == Step(outputs=(), master_changed=None)
        assert outputs(engine, release(Button.L3), release(Button.R3), now_ms=5000) == ()
        assert outputs(engine, press(Button.L3), now_ms=5000) == (press(Button.L3),)

    def test_chord_released_early_does_not_flip_and_the_held_button_stays_muted(self) -> None:
        engine = make_engine(hold_ms=1000)
        outputs(engine, press(Button.L3), press(Button.R3), now_ms=0)
        assert outputs(engine, release(Button.R3), now_ms=500) == ()
        assert engine.tick(2000) == Step(outputs=(), master_changed=None)
        assert engine.state.master is True
        assert outputs(engine, release(Button.L3), now_ms=2000) == ()
        assert outputs(engine, press(Button.L3), now_ms=2000) == (press(Button.L3),)

    def test_chord_turns_the_master_switch_on_when_it_is_off(self) -> None:
        engine = make_engine(master=False, hold_ms=1000)
        outputs(engine, press(Button.L3), press(Button.R3), now_ms=0)
        assert engine.tick(1000) == Step(outputs=(), master_changed=MasterChanged(enabled=True))

    def test_chord_reads_physical_buttons_before_swaps(self) -> None:
        engine = make_engine(entry(ButtonSwap(Button.L3, Button.X)), hold_ms=1000)
        assert outputs(engine, press(Button.X), press(Button.R3), now_ms=0) == (
            press(Button.L3),
            press(Button.R3),
        )
        assert engine.tick(5000) == Step(outputs=(), master_changed=None)


NEUTRAL = StickSpeed(1.0, 0.0)
HALF = StickSpeed(0.5, 0.0)
SKIP = StickSpeed(0.6, 0.2)


def speed_profile(
    *entries: SwapEntry,
    left: StickSpeed = NEUTRAL,
    right: StickSpeed = NEUTRAL,
    enabled: bool = True,
    master: bool = True,
) -> Profile:
    return Profile(
        name="speed",
        enabled=master,
        hold_ms=1000,
        thresholds=TriggerThresholds(press=0.5, release=0.4),
        swaps=entries,
        speed=SpeedSettings(enabled=enabled, left=left, right=right),
    )


class TestStickSpeed:
    def test_each_game_stick_uses_its_own_values(self) -> None:
        engine = Engine(speed_profile(left=HALF))
        assert outputs(engine, StickEvent(StickAxis.LX, 20000)) == (
            StickEvent(StickAxis.LX, 10000),
        )
        assert outputs(engine, StickEvent(StickAxis.RX, 20000)) == (
            StickEvent(StickAxis.RX, 20000),
        )

    def test_speed_applies_with_the_master_switch_off(self) -> None:
        engine = Engine(speed_profile(right=HALF, master=False))
        assert outputs(engine, StickEvent(StickAxis.RY, -20000)) == (
            StickEvent(StickAxis.RY, -10000),
        )

    def test_with_the_toggle_off_sticks_pass_unchanged(self) -> None:
        engine = Engine(speed_profile(left=HALF, right=SKIP, enabled=False))
        assert outputs(engine, StickEvent(StickAxis.LX, 20000), StickEvent(StickAxis.RY, 819)) == (
            StickEvent(StickAxis.LX, 20000),
            StickEvent(StickAxis.RY, 819),
        )

    def test_speed_belongs_to_the_game_stick_across_a_stick_swap(self) -> None:
        engine = Engine(speed_profile(entry(StickSwap()), right=HALF))
        assert outputs(engine, StickEvent(StickAxis.LX, 20000)) == (
            StickEvent(StickAxis.RX, 10000),
        )
        assert outputs(engine, StickEvent(StickAxis.RX, 20000)) == (
            StickEvent(StickAxis.LX, 20000),
        )

    def test_with_dead_zone_one_axis_event_updates_both_axes(self) -> None:
        engine = Engine(speed_profile(right=SKIP))
        assert outputs(engine, StickEvent(StickAxis.RY, 819)) == (StickEvent(StickAxis.RY, 3276),)
        assert outputs(engine, StickEvent(StickAxis.RX, 32767)) == (
            StickEvent(StickAxis.RX, 22280),
            StickEvent(StickAxis.RY, 557),
        )

    def test_a_muted_axis_counts_as_zero_for_the_other_axis(self) -> None:
        engine = Engine(speed_profile(left=SKIP))
        assert outputs(engine, StickEvent(StickAxis.LY, 20000)) != ()
        assert engine.set_master(False).outputs == (StickEvent(StickAxis.LY, 0),)
        assert outputs(engine, StickEvent(StickAxis.LX, 32767)) == (
            StickEvent(StickAxis.LX, 22282),
        )

    def test_set_speed_enabled_recomputes_sticks_without_a_release(self) -> None:
        engine = Engine(speed_profile(left=HALF, enabled=False))
        outputs(engine, StickEvent(StickAxis.LX, 20000), press(Button.A))
        assert engine.set_speed_enabled(True) == Step(
            outputs=(StickEvent(StickAxis.LX, 10000),), master_changed=None
        )
        assert engine.speed.enabled
        assert engine.set_speed_enabled(True) == Step(outputs=(), master_changed=None)
        assert outputs(engine, release(Button.A)) == (release(Button.A),)
        assert outputs(engine, StickEvent(StickAxis.LX, 30000)) == (
            StickEvent(StickAxis.LX, 15000),
        )
        assert engine.set_speed_enabled(False).outputs == (StickEvent(StickAxis.LX, 30000),)

    def test_set_stick_speed_recomputes_the_game_stick(self) -> None:
        engine = Engine(speed_profile())
        outputs(engine, StickEvent(StickAxis.LX, 20000))
        assert engine.set_stick_speed(Stick.LEFT, HALF).outputs == (
            StickEvent(StickAxis.LX, 10000),
        )
        assert engine.speed == SpeedSettings(enabled=True, left=HALF, right=NEUTRAL)

    def test_set_stick_speed_with_the_toggle_off_only_stores_the_values(self) -> None:
        engine = Engine(speed_profile(enabled=False))
        outputs(engine, StickEvent(StickAxis.RX, 20000))
        assert engine.set_stick_speed(Stick.RIGHT, HALF).outputs == ()
        assert engine.speed.right == HALF

    @pytest.mark.parametrize(
        "speed",
        [StickSpeed(0.05, 0.0), StickSpeed(2.5, 0.0), StickSpeed(0.5, 1.0), StickSpeed(0.5, -0.1)],
    )
    def test_set_stick_speed_rejects_invalid_values(self, speed: StickSpeed) -> None:
        engine = Engine(speed_profile())
        with pytest.raises(ValueError, match="invalid stick speed"):
            engine.set_stick_speed(Stick.LEFT, speed)
        assert engine.speed.left == NEUTRAL


def booster_profile(
    *entries: SwapEntry,
    lt: float = 1.0,
    rt: float = 1.0,
    enabled: bool = True,
    master: bool = True,
) -> Profile:
    return Profile(
        name="booster",
        enabled=master,
        hold_ms=1000,
        thresholds=TriggerThresholds(press=0.5, release=0.4),
        swaps=entries,
        booster=BoosterSettings(enabled=enabled, lt=lt, rt=rt),
    )


class TestTriggerBooster:
    def test_each_game_trigger_uses_its_own_value(self) -> None:
        engine = Engine(booster_profile(rt=0.5))
        assert outputs(engine, TriggerEvent(Trigger.RT, 64)) == (TriggerEvent(Trigger.RT, 128),)
        assert outputs(engine, TriggerEvent(Trigger.LT, 64)) == (TriggerEvent(Trigger.LT, 64),)
        assert outputs(engine, TriggerEvent(Trigger.RT, 200)) == (TriggerEvent(Trigger.RT, 255),)

    def test_with_the_toggle_off_triggers_pass_unchanged(self) -> None:
        engine = Engine(booster_profile(lt=0.5, rt=0.5, enabled=False))
        assert outputs(engine, TriggerEvent(Trigger.RT, 64), TriggerEvent(Trigger.LT, 30)) == (
            TriggerEvent(Trigger.RT, 64),
            TriggerEvent(Trigger.LT, 30),
        )

    def test_the_booster_applies_with_the_master_switch_off(self) -> None:
        engine = Engine(booster_profile(entry(TriggerSwap()), lt=0.5, master=False))
        assert outputs(engine, TriggerEvent(Trigger.LT, 50)) == (TriggerEvent(Trigger.LT, 100),)

    def test_the_value_belongs_to_the_game_trigger_across_a_trigger_swap(self) -> None:
        engine = Engine(booster_profile(entry(TriggerSwap()), rt=0.5))
        assert outputs(engine, TriggerEvent(Trigger.LT, 64)) == (TriggerEvent(Trigger.RT, 128),)
        assert outputs(engine, TriggerEvent(Trigger.RT, 64)) == (TriggerEvent(Trigger.LT, 64),)

    def test_a_button_driving_a_game_trigger_gives_full_and_zero(self) -> None:
        engine = Engine(booster_profile(entry(TriggerButtonSwap(Trigger.RT, Button.LB)), rt=0.9))
        assert outputs(engine, press(Button.LB)) == (TriggerEvent(Trigger.RT, 255),)
        assert outputs(engine, release(Button.LB)) == (TriggerEvent(Trigger.RT, 0),)

    def test_set_booster_enabled_recomputes_triggers_without_a_release(self) -> None:
        engine = Engine(booster_profile(rt=0.5, enabled=False))
        outputs(engine, TriggerEvent(Trigger.RT, 64), press(Button.A))
        assert engine.set_booster_enabled(True) == Step(
            outputs=(TriggerEvent(Trigger.RT, 128),), master_changed=None
        )
        assert engine.booster == BoosterSettings(enabled=True, lt=1.0, rt=0.5)
        assert engine.set_booster_enabled(True) == Step(outputs=(), master_changed=None)
        assert outputs(engine, release(Button.A)) == (release(Button.A),)
        assert outputs(engine, TriggerEvent(Trigger.RT, 30)) == (TriggerEvent(Trigger.RT, 60),)
        assert engine.set_booster_enabled(False).outputs == (TriggerEvent(Trigger.RT, 30),)

    def test_set_full_at_recomputes_the_game_trigger(self) -> None:
        engine = Engine(booster_profile())
        outputs(engine, TriggerEvent(Trigger.LT, 40))
        assert engine.set_full_at(Trigger.LT, 0.5) == Step(
            outputs=(TriggerEvent(Trigger.LT, 80),), master_changed=None
        )
        assert engine.booster == BoosterSettings(enabled=True, lt=0.5, rt=1.0)

    def test_set_full_at_with_the_toggle_off_only_stores_the_value(self) -> None:
        engine = Engine(booster_profile(enabled=False))
        outputs(engine, TriggerEvent(Trigger.RT, 40))
        assert engine.set_full_at(Trigger.RT, 0.5).outputs == ()
        assert engine.booster.rt == 0.5

    def test_a_muted_trigger_stays_zero_when_the_booster_changes(self) -> None:
        engine = Engine(booster_profile(entry(TriggerSwap(), enabled=False)))
        outputs(engine, TriggerEvent(Trigger.RT, 100))
        assert engine.set_swap(0, enabled=True).outputs == (TriggerEvent(Trigger.RT, 0),)
        assert engine.set_full_at(Trigger.LT, 0.5).outputs == ()
        assert engine.set_booster_enabled(False).outputs == ()
        assert outputs(engine, TriggerEvent(Trigger.RT, 5)) == (TriggerEvent(Trigger.LT, 5),)

    @pytest.mark.parametrize("value", [0.05, 1.05, 0.0])
    def test_set_full_at_rejects_values_out_of_range(self, value: float) -> None:
        engine = Engine(booster_profile())
        with pytest.raises(ValueError, match="invalid full_at"):
            engine.set_full_at(Trigger.RT, value)
        assert engine.booster.rt == 1.0

    def test_set_profile_takes_the_booster_of_the_new_profile(self) -> None:
        engine = make_engine()
        engine.set_profile(booster_profile(lt=0.5))
        assert engine.booster == BoosterSettings(enabled=True, lt=0.5, rt=1.0)
        assert outputs(engine, TriggerEvent(Trigger.LT, 50)) == (TriggerEvent(Trigger.LT, 100),)


class TestSetProfile:
    def test_keeps_the_master_switch_and_applies_the_new_swaps_and_speed(self) -> None:
        engine = make_engine(entry(ButtonSwap(Button.LB, Button.RB)), master=True)
        assert outputs(engine, press(Button.LB)) == (press(Button.RB),)
        new = speed_profile(left=HALF, master=False)
        assert engine.set_profile(new) == Step(outputs=(release(Button.RB),), master_changed=None)
        assert engine.state == EngineState(master=True, swaps=())
        assert engine.speed == new.speed
        assert outputs(engine, release(Button.LB)) == ()
        assert outputs(engine, press(Button.LB)) == (press(Button.LB),)
        assert outputs(engine, StickEvent(StickAxis.LX, 20000)) == (
            StickEvent(StickAxis.LX, 10000),
        )

    def test_mutes_controls_held_across_the_reload(self) -> None:
        engine = make_engine(master=True)
        outputs(engine, press(Button.A), StickEvent(StickAxis.RX, 20000))
        assert engine.set_profile(speed_profile()).outputs == (
            release(Button.A),
            StickEvent(StickAxis.RX, 0),
        )
        assert outputs(engine, StickEvent(StickAxis.RX, 21000), press(Button.A)) == ()
        assert outputs(engine, StickEvent(StickAxis.RX, 100)) == (StickEvent(StickAxis.RX, 100),)

    def test_new_swap_toggles_come_from_the_new_profile(self) -> None:
        engine = make_engine(entry(ButtonSwap(Button.A, Button.B)), master=False)
        engine.set_swap(0, enabled=False)
        engine.set_profile(
            speed_profile(
                entry(ButtonSwap(Button.X, Button.Y)), entry(TriggerSwap(), enabled=False)
            )
        )
        assert engine.state == EngineState(master=False, swaps=(True, False))


RT_BUTTON = TriggerAsButton(Trigger.RT, 0.1)


def rt(value: int) -> TriggerEvent:
    return TriggerEvent(Trigger.RT, value)


def lt(value: int) -> TriggerEvent:
    return TriggerEvent(Trigger.LT, value)


class TestTriggerAsButton:
    def test_full_from_the_threshold_zero_below_half_of_it_and_kept_between(self) -> None:
        engine = make_engine(entry(RT_BUTTON))
        assert outputs(engine, rt(25)) == ()
        assert outputs(engine, rt(26)) == (rt(255),)
        assert outputs(engine, rt(200), rt(20), rt(13)) == ()
        assert outputs(engine, rt(12)) == (rt(0),)
        assert outputs(engine, rt(20)) == ()
        assert outputs(engine, lt(20)) == (lt(20),)

    def test_with_the_trigger_swap_the_physical_lt_is_the_button_of_the_game_rt(self) -> None:
        engine = make_engine(entry(TriggerSwap()), entry(RT_BUTTON))
        assert outputs(engine, lt(30)) == (rt(255),)
        assert outputs(engine, rt(30)) == (lt(30),)
        assert outputs(engine, lt(5)) == (rt(0),)

    def test_a_button_drives_the_game_trigger_and_the_trigger_drives_the_button_by_its_levels(
        self,
    ) -> None:
        engine = make_engine(entry(TriggerButtonSwap(Trigger.RT, Button.RB)), entry(RT_BUTTON))
        assert outputs(engine, press(Button.RB)) == (rt(255),)
        assert outputs(engine, release(Button.RB)) == (rt(0),)
        assert outputs(engine, rt(30)) == ()
        assert outputs(engine, rt(128)) == (press(Button.RB),)
        assert outputs(engine, rt(110)) == ()
        assert outputs(engine, rt(90)) == (release(Button.RB),)

    def test_with_the_master_switch_off_the_trigger_stays_analog(self) -> None:
        engine = make_engine(entry(RT_BUTTON), master=False)
        assert outputs(engine, rt(30), rt(5)) == (rt(30), rt(5))

    def test_turning_the_entry_on_releases_and_mutes_a_held_trigger_until_rest(self) -> None:
        engine = make_engine(entry(RT_BUTTON, enabled=False))
        assert outputs(engine, rt(30)) == (rt(30),)
        assert engine.set_swap(0, True) == Step(outputs=(rt(0),), master_changed=None)
        assert outputs(engine, rt(40)) == ()
        assert outputs(engine, rt(10)) == ()
        assert outputs(engine, rt(30)) == (rt(255),)

    def test_with_the_booster_the_levels_compare_the_value_before_it(self) -> None:
        engine = Engine(booster_profile(entry(TriggerAsButton(Trigger.RT, 0.2)), rt=0.5))
        assert outputs(engine, rt(40)) == ()
        assert outputs(engine, rt(60)) == (rt(255),)
        assert outputs(engine, rt(30)) == ()
        assert outputs(engine, rt(20)) == (rt(0),)

    def test_entries_of_both_triggers_act_together(self) -> None:
        engine = make_engine(entry(RT_BUTTON), entry(TriggerAsButton(Trigger.LT, 0.5)))
        assert outputs(engine, rt(30), lt(30)) == (rt(255),)
        assert outputs(engine, lt(128)) == (lt(255),)


class TestSetThreshold:
    def test_recomputes_the_held_trigger_without_a_release_or_muting(self) -> None:
        engine = make_engine(
            entry(ButtonSwap(Button.A, Button.B)), entry(TriggerAsButton(Trigger.RT, 0.5))
        )
        assert outputs(engine, press(Button.A), rt(30)) == (press(Button.B),)
        assert engine.set_threshold(1, 0.1) == Step(outputs=(rt(255),), master_changed=None)
        assert engine.set_threshold(1, 0.3) == Step(outputs=(rt(0),), master_changed=None)
        assert outputs(engine, release(Button.A)) == (release(Button.B),)
        assert outputs(engine, rt(80)) == (rt(255),)

    def test_the_new_threshold_stays_after_a_state_change(self) -> None:
        engine = make_engine(entry(RT_BUTTON))
        engine.set_threshold(0, 0.3)
        engine.set_master(False)
        engine.set_master(True)
        assert outputs(engine, rt(50)) == ()
        assert outputs(engine, rt(80)) == (rt(255),)

    def test_a_disabled_entry_only_stores_the_threshold(self) -> None:
        engine = make_engine(entry(RT_BUTTON, enabled=False))
        assert outputs(engine, rt(30)) == (rt(30),)
        assert engine.set_threshold(0, 0.5) == Step(outputs=(), master_changed=None)
        engine.set_swap(0, True)
        assert outputs(engine, rt(0), rt(100)) == ()
        assert outputs(engine, rt(128)) == (rt(255),)

    def test_raises_for_a_missing_index(self) -> None:
        engine = make_engine(entry(RT_BUTTON))
        with pytest.raises(IndexError, match="no swap at index 1"):
            engine.set_threshold(1, 0.2)

    def test_raises_for_a_pair_swap(self) -> None:
        engine = make_engine(entry(TriggerSwap()))
        with pytest.raises(ValueError, match="swap 0 is not a trigger-as-button entry"):
            engine.set_threshold(0, 0.2)

    @pytest.mark.parametrize("threshold", [0.04, 0.96, 0.0])
    def test_raises_for_a_threshold_out_of_range(self, threshold: float) -> None:
        engine = make_engine(entry(RT_BUTTON))
        with pytest.raises(ValueError, match="invalid threshold"):
            engine.set_threshold(0, threshold)
