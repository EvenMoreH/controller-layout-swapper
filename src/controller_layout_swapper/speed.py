"""Stick speed curve: output deflection of a game stick from the physical deflection."""

import math

from controller_layout_swapper.controls import STICK_RANGE
from controller_layout_swapper.profile import StickSpeed

RAMP = 0.05
"""Physical deflection over which the output rises from 0 to the dead zone, when a dead zone is set."""


def shape(x: int, y: int, speed: StickSpeed) -> tuple[int, int]:
    """Return the game stick axes for the physical stick axes ``x`` and ``y``.

    Without a dead zone the deflection is scaled by ``speed.factor``. With ``speed.deadzone``
    above 0, the output rises to the dead zone over the first ``RAMP`` of physical deflection, and
    the rest of the deflection covers ``speed.factor`` of the range above the dead zone. The
    direction is kept; results are rounded and clamped to the stick range.
    """
    deflection = math.hypot(x, y) / STICK_RANGE.maximum
    if deflection == 0:
        return 0, 0
    if speed.deadzone == 0:
        output = speed.factor * deflection
    elif deflection < RAMP:
        output = speed.deadzone * deflection / RAMP
    else:
        above = speed.factor * (1 - speed.deadzone)
        output = speed.deadzone + (deflection - RAMP) / (1 - RAMP) * above
    scale = output / deflection
    return _clamp(round(x * scale)), _clamp(round(y * scale))


def _clamp(value: int) -> int:
    return max(STICK_RANGE.minimum, min(STICK_RANGE.maximum, value))
