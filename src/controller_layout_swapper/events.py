"""Gamepad events exchanged between the adapters and the engine."""

from dataclasses import dataclass
from typing import Literal

from controller_layout_swapper.controls import Button, DpadAxis, StickAxis, Trigger

type DpadValue = Literal[-1, 0, 1]


@dataclass(frozen=True, slots=True)
class ButtonEvent:
    """A button changed state."""

    button: Button
    pressed: bool


@dataclass(frozen=True, slots=True)
class StickEvent:
    """A stick axis changed value, in the range -32768 to 32767."""

    axis: StickAxis
    value: int


@dataclass(frozen=True, slots=True)
class TriggerEvent:
    """A trigger changed value, in the range 0 to 255."""

    trigger: Trigger
    value: int


@dataclass(frozen=True, slots=True)
class DpadEvent:
    """A D-pad axis changed value."""

    axis: DpadAxis
    value: DpadValue


type PadEvent = ButtonEvent | StickEvent | TriggerEvent | DpadEvent
