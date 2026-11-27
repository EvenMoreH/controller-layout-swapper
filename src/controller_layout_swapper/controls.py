"""Gamepad controls, virtual pad ranges and rest limits."""

from enum import Enum, StrEnum, auto

from controller_layout_swapper.normalize import AxisRange


class Button(StrEnum):
    """Digital buttons of an Xbox 360 layout. Values are the names used in profile files."""

    A = "a"
    B = "b"
    X = "x"
    Y = "y"
    LB = "lb"
    RB = "rb"
    BACK = "back"
    START = "start"
    GUIDE = "guide"
    L3 = "l3"
    R3 = "r3"


class Trigger(StrEnum):
    """Analog triggers. Values are the names used in profile files."""

    LT = "lt"
    RT = "rt"


class Stick(StrEnum):
    """Analog sticks. Values are the names used in profile files."""

    LEFT = "left_stick"
    RIGHT = "right_stick"


class StickAxis(Enum):
    """Stick axes: left X/Y and right X/Y."""

    LX = auto()
    LY = auto()
    RX = auto()
    RY = auto()


class DpadAxis(Enum):
    """D-pad axes."""

    X = auto()
    Y = auto()


STICK_RANGE = AxisRange(-32768, 32767)
TRIGGER_RANGE = AxisRange(0, 255)
DPAD_RANGE = AxisRange(-1, 1)

STICK_REST_LIMIT = 6553
"""A stick axis is at rest when the absolute value is at most this (20 % of 32767)."""

TRIGGER_REST_LIMIT = 12
"""A trigger is at rest when the value is at most this (5 % of 255)."""
