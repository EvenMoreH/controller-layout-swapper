"""Translation between evdev events and pad events."""

from collections.abc import Mapping
from typing import assert_never

from evdev import ecodes

from controller_layout_swapper.controls import (
    DPAD_RANGE,
    STICK_RANGE,
    TRIGGER_RANGE,
    Button,
    DpadAxis,
    StickAxis,
    Trigger,
)
from controller_layout_swapper.events import (
    ButtonEvent,
    DpadEvent,
    DpadValue,
    PadEvent,
    StickEvent,
    TriggerEvent,
)
from controller_layout_swapper.normalize import AxisRange, normalize

type AxisRanges = Mapping[int, AxisRange]
"""Physical value range per evdev ``ABS_*`` code."""

BUTTON_CODES: Mapping[Button, int] = {
    Button.A: ecodes.BTN_A,
    Button.B: ecodes.BTN_B,
    Button.X: ecodes.BTN_X,
    Button.Y: ecodes.BTN_Y,
    Button.LB: ecodes.BTN_TL,
    Button.RB: ecodes.BTN_TR,
    Button.BACK: ecodes.BTN_SELECT,
    Button.START: ecodes.BTN_START,
    Button.GUIDE: ecodes.BTN_MODE,
    Button.L3: ecodes.BTN_THUMBL,
    Button.R3: ecodes.BTN_THUMBR,
}
TRIGGER_CODES: Mapping[Trigger, int] = {
    Trigger.LT: ecodes.ABS_Z,
    Trigger.RT: ecodes.ABS_RZ,
}
STICK_CODES: Mapping[StickAxis, int] = {
    StickAxis.LX: ecodes.ABS_X,
    StickAxis.LY: ecodes.ABS_Y,
    StickAxis.RX: ecodes.ABS_RX,
    StickAxis.RY: ecodes.ABS_RY,
}
DPAD_CODES: Mapping[DpadAxis, int] = {
    DpadAxis.X: ecodes.ABS_HAT0X,
    DpadAxis.Y: ecodes.ABS_HAT0Y,
}
VIRTUAL_RANGES: AxisRanges = {
    **dict.fromkeys(STICK_CODES.values(), STICK_RANGE),
    **dict.fromkeys(TRIGGER_CODES.values(), TRIGGER_RANGE),
    **dict.fromkeys(DPAD_CODES.values(), DPAD_RANGE),
}
"""Value range per ``ABS_*`` code on the virtual pad."""

_BUTTONS_BY_CODE = {code: button for button, code in BUTTON_CODES.items()}
_TRIGGERS_BY_CODE = {code: trigger for trigger, code in TRIGGER_CODES.items()}
_STICKS_BY_CODE = {code: axis for axis, code in STICK_CODES.items()}
_DPAD_BY_CODE = {code: axis for axis, code in DPAD_CODES.items()}


def to_pad_event(event_type: int, code: int, value: int, ranges: AxisRanges) -> PadEvent | None:
    """Translate one evdev event to a pad event, or ``None`` for events the engine does not use.

    Axis values are converted from the range in ``ranges`` to the virtual pad range. An axis with
    no entry in ``ranges`` keeps its value.
    """
    if event_type == ecodes.EV_KEY:
        button = _BUTTONS_BY_CODE.get(code)
        if button is None or value not in (0, 1):
            return None
        return ButtonEvent(button, pressed=value == 1)
    if event_type != ecodes.EV_ABS or code not in VIRTUAL_RANGES:
        return None
    target = VIRTUAL_RANGES[code]
    scaled = normalize(value, ranges.get(code, target), target)
    if (trigger := _TRIGGERS_BY_CODE.get(code)) is not None:
        return TriggerEvent(trigger, scaled)
    if (axis := _STICKS_BY_CODE.get(code)) is not None:
        return StickEvent(axis, scaled)
    return DpadEvent(_DPAD_BY_CODE[code], _dpad_value(scaled))


def to_evdev(event: PadEvent) -> tuple[int, int, int]:
    """Return the evdev ``(type, code, value)`` of a pad event on the virtual pad."""
    match event:
        case ButtonEvent(button=button, pressed=pressed):
            return ecodes.EV_KEY, BUTTON_CODES[button], 1 if pressed else 0
        case TriggerEvent(trigger=trigger, value=value):
            return ecodes.EV_ABS, TRIGGER_CODES[trigger], value
        case StickEvent(axis=axis, value=value):
            return ecodes.EV_ABS, STICK_CODES[axis], value
        case DpadEvent(axis=dpad_axis, value=dpad_value):
            return ecodes.EV_ABS, DPAD_CODES[dpad_axis], dpad_value
        case _:
            assert_never(event)


def _dpad_value(value: int) -> DpadValue:
    if value < 0:
        return -1
    if value > 0:
        return 1
    return 0
