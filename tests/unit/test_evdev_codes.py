import pytest
from evdev import ecodes

from controller_layout_swapper.controls import Button, DpadAxis, StickAxis, Trigger
from controller_layout_swapper.evdev_codes import VIRTUAL_RANGES, to_evdev, to_pad_event
from controller_layout_swapper.events import (
    ButtonEvent,
    DpadEvent,
    PadEvent,
    StickEvent,
    TriggerEvent,
)
from controller_layout_swapper.normalize import AxisRange

BUTTONS = [
    (Button.A, ecodes.BTN_A),
    (Button.B, ecodes.BTN_B),
    (Button.X, ecodes.BTN_X),
    (Button.Y, ecodes.BTN_Y),
    (Button.LB, ecodes.BTN_TL),
    (Button.RB, ecodes.BTN_TR),
    (Button.BACK, ecodes.BTN_SELECT),
    (Button.START, ecodes.BTN_START),
    (Button.GUIDE, ecodes.BTN_MODE),
    (Button.L3, ecodes.BTN_THUMBL),
    (Button.R3, ecodes.BTN_THUMBR),
]


@pytest.mark.parametrize(("button", "code"), BUTTONS)
def test_key_events_map_to_button_events(button: Button, code: int) -> None:
    assert to_pad_event(ecodes.EV_KEY, code, 1, VIRTUAL_RANGES) == ButtonEvent(button, pressed=True)
    assert to_pad_event(ecodes.EV_KEY, code, 0, VIRTUAL_RANGES) == ButtonEvent(
        button, pressed=False
    )


def test_key_repeat_returns_none() -> None:
    assert to_pad_event(ecodes.EV_KEY, ecodes.BTN_A, 2, VIRTUAL_RANGES) is None


def test_stick_and_trigger_values_are_normalized_by_the_device_range() -> None:
    ranges = {
        ecodes.ABS_RZ: AxisRange(0, 1023),
        ecodes.ABS_X: AxisRange(0, 255),
    }
    assert to_pad_event(ecodes.EV_ABS, ecodes.ABS_RZ, 1023, ranges) == TriggerEvent(Trigger.RT, 255)
    assert to_pad_event(ecodes.EV_ABS, ecodes.ABS_X, 0, ranges) == StickEvent(StickAxis.LX, -32768)


def test_an_axis_without_a_device_range_passes_unchanged() -> None:
    assert to_pad_event(ecodes.EV_ABS, ecodes.ABS_Z, 77, {}) == TriggerEvent(Trigger.LT, 77)


def test_dpad_values_map_to_minus_one_zero_and_one() -> None:
    ranges = {ecodes.ABS_HAT0Y: AxisRange(-1, 1)}
    assert to_pad_event(ecodes.EV_ABS, ecodes.ABS_HAT0Y, -1, ranges) == DpadEvent(DpadAxis.Y, -1)
    assert to_pad_event(ecodes.EV_ABS, ecodes.ABS_HAT0Y, 0, ranges) == DpadEvent(DpadAxis.Y, 0)
    assert to_pad_event(ecodes.EV_ABS, ecodes.ABS_HAT0Y, 1, ranges) == DpadEvent(DpadAxis.Y, 1)


@pytest.mark.parametrize(
    ("event_type", "code"),
    [
        (ecodes.EV_SYN, ecodes.SYN_REPORT),
        (ecodes.EV_MSC, ecodes.MSC_SCAN),
        (ecodes.EV_KEY, ecodes.KEY_A),
        (ecodes.EV_ABS, ecodes.ABS_MISC),
    ],
)
def test_events_outside_the_pad_layout_return_none(event_type: int, code: int) -> None:
    assert to_pad_event(event_type, code, 1, VIRTUAL_RANGES) is None


ALL_EVENTS: list[tuple[PadEvent, tuple[int, int, int]]] = [
    *((ButtonEvent(button, pressed=True), (ecodes.EV_KEY, code, 1)) for button, code in BUTTONS),
    (ButtonEvent(Button.A, pressed=False), (ecodes.EV_KEY, ecodes.BTN_A, 0)),
    (TriggerEvent(Trigger.LT, 10), (ecodes.EV_ABS, ecodes.ABS_Z, 10)),
    (TriggerEvent(Trigger.RT, 255), (ecodes.EV_ABS, ecodes.ABS_RZ, 255)),
    (StickEvent(StickAxis.LX, -32768), (ecodes.EV_ABS, ecodes.ABS_X, -32768)),
    (StickEvent(StickAxis.LY, 1), (ecodes.EV_ABS, ecodes.ABS_Y, 1)),
    (StickEvent(StickAxis.RX, 32767), (ecodes.EV_ABS, ecodes.ABS_RX, 32767)),
    (StickEvent(StickAxis.RY, -5), (ecodes.EV_ABS, ecodes.ABS_RY, -5)),
    (DpadEvent(DpadAxis.X, -1), (ecodes.EV_ABS, ecodes.ABS_HAT0X, -1)),
    (DpadEvent(DpadAxis.Y, 1), (ecodes.EV_ABS, ecodes.ABS_HAT0Y, 1)),
]


@pytest.mark.parametrize(("event", "raw"), ALL_EVENTS)
def test_to_evdev_returns_the_virtual_pad_code_and_value(
    event: PadEvent, raw: tuple[int, int, int]
) -> None:
    assert to_evdev(event) == raw
    assert to_pad_event(*raw, VIRTUAL_RANGES) == event
