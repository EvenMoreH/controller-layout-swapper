"""Stick speed curve: output deflection of a game stick from the physical deflection."""

import math

from controller_layout_swapper.controls import STICK_RANGE
from controller_layout_swapper.profile import StickSpeed

RAMP = 0.05
"""Physical deflection over which the output rises from 0 to the dead zone, when a dead zone is set."""


def shape(x: int, y: int, speed: StickSpeed) -> tuple[int, int]:
    """Return the game stick axes for the physical stick axes ``x`` and ``y``.

    The deflection is scaled by ``speed.factor``. With ``speed.deadzone`` above 0, the output
    skips the game's dead zone after the first ``RAMP`` of physical deflection. The direction is
    kept; results are rounded and clamped to the stick range.
    """
    deflection = math.hypot(x, y) / STICK_RANGE.maximum
    if deflection == 0:
        return 0, 0
    if speed.deadzone == 0:
        output = speed.factor * deflection
    elif deflection < RAMP:
        output = speed.deadzone * deflection / RAMP
    else:
        slope = (speed.factor - speed.deadzone) / (1 - RAMP)
        output = speed.deadzone + (deflection - RAMP) * slope
    scale = output / deflection
    return _clamp(round(x * scale)), _clamp(round(y * scale))


def _clamp(value: int) -> int:
    return max(STICK_RANGE.minimum, min(STICK_RANGE.maximum, value))
