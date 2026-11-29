"""Trigger booster output: the value of a game trigger raised to full at a share of the travel."""

from controller_layout_swapper.controls import TRIGGER_RANGE


def boost(value: int, full_at: float) -> int:
    """Return ``value`` (0 to 255) divided by ``full_at``, rounded and limited to 255."""
    return min(TRIGGER_RANGE.maximum, round(value / full_at))
