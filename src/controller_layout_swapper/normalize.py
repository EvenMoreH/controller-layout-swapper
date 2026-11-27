"""Conversion of physical axis values to virtual pad ranges."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AxisRange:
    """Inclusive value range of an axis. ``maximum`` is greater than ``minimum``."""

    minimum: int
    maximum: int

    def __post_init__(self) -> None:
        if self.maximum <= self.minimum:
            msg = f"maximum must be greater than minimum: {self.minimum} to {self.maximum}"
            raise ValueError(msg)


def normalize(raw: int, source: AxisRange, target: AxisRange) -> int:
    """Map ``raw`` from ``source`` to ``target`` linearly, rounding half up, clamped to ``target``."""
    clamped = min(max(raw, source.minimum), source.maximum)
    numerator = (clamped - source.minimum) * (target.maximum - target.minimum)
    denominator = source.maximum - source.minimum
    return target.minimum + (2 * numerator + denominator) // (2 * denominator)
