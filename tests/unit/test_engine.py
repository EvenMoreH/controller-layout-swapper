import pytest

from controller_layout_swapper.controls import Button, DpadAxis, StickAxis, Trigger
from controller_layout_swapper.engine import Engine, EngineState, MasterChanged, Step
from controller_layout_swapper.events import (
    ButtonEvent,
    DpadEvent,
    PadEvent,
    StickEvent,
    TriggerEvent,
)
from controller_layout_swapper.profile import (
    ButtonSwap,
    Profile,
    StickSwap,
    Swap,
    SwapEntry,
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
