"""Swap pairs, control names and labels of the swap editor (design.md section 14)."""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import assert_never

from controller_layout_swapper.controls import Button, Stick, Trigger
from controller_layout_swapper.profile import (
    ButtonSwap,
    StickSwap,
    Swap,
    SwapControl,
    TriggerButtonSwap,
    TriggerSwap,
    make_swap,
    swap_controls,
)

ALL_CONTROLS: tuple[SwapControl, ...] = (*Button, *Trigger, *Stick)
"""Every control that can be swapped, in the order of the control names in design.md section 10."""
LABEL_LIMIT = 40
STICKS_LABEL = "Sticks"
_NAMES: Mapping[SwapControl, str] = {
    Button.A: "A",
    Button.B: "B",
    Button.X: "X",
    Button.Y: "Y",
    Button.LB: "LB",
    Button.RB: "RB",
    Button.BACK: "Back",
    Button.START: "Start",
    Button.GUIDE: "Guide",
    Button.L3: "L3",
    Button.R3: "R3",
    Trigger.LT: "LT",
    Trigger.RT: "RT",
    Stick.LEFT: "Left stick",
    Stick.RIGHT: "Right stick",
}


@dataclass(frozen=True, slots=True)
class LabelEmpty:
    """The label has no characters other than spaces."""


@dataclass(frozen=True, slots=True)
class LabelTaken:
    """Another swap has the label."""

    label: str


type LabelError = LabelEmpty | LabelTaken


def control_name(control: SwapControl) -> str:
    """The name of ``control`` on the screen."""
    return _NAMES[control]


def percent(value: float) -> int:
    """``value`` as a whole percentage: ``round(value * 100)``."""
    return round(value * 100)


def pair_controls(swap: Swap) -> tuple[SwapControl, SwapControl]:
    """The two controls of ``swap``, in the order of ``ALL_CONTROLS``."""
    pair = _controls_of(swap)
    first, second = sorted(pair, key=ALL_CONTROLS.index)
    return first, second


def _controls_of(swap: Swap) -> tuple[SwapControl, SwapControl]:
    match swap:
        case ButtonSwap(first=first, second=second):
            return first, second
        case StickSwap():
            return Stick.LEFT, Stick.RIGHT
        case TriggerSwap():
            return Trigger.LT, Trigger.RT
        case TriggerButtonSwap(trigger=trigger, button=button):
            return button, trigger
        case _:
            assert_never(swap)


def pair_names(swap: Swap) -> tuple[str, str]:
    """The ``pair`` of ``swap`` in a profile file."""
    first, second = pair_controls(swap)
    return str(first), str(second)


def pair_text(swap: Swap) -> str:
    """``<first> ↔ <second>`` with the control names."""
    first, second = pair_controls(swap)
    return f"{control_name(first)} ↔ {control_name(second)}"


def first_controls(swaps: Sequence[Swap]) -> tuple[SwapControl, ...]:
    """The controls that make a pair not yet in ``swaps`` with at least one other control."""
    return tuple(control for control in ALL_CONTROLS if partners(control, swaps))


def partners(first: SwapControl, swaps: Sequence[Swap]) -> tuple[SwapControl, ...]:
    """The controls that make a pair with ``first`` that is not yet in ``swaps``."""
    taken = {swap_controls(swap) for swap in swaps}
    found: list[SwapControl] = []
    for control in ALL_CONTROLS:
        swap = make_swap(first, control)
        if swap is not None and swap_controls(swap) not in taken:
            found.append(control)
    return tuple(found)


def auto_label(swap: Swap, taken: Collection[str]) -> str:
    """``<first> / <second>``, or ``Sticks``; with `` 2``, `` 3`` … when the label is in ``taken``."""
    if isinstance(swap, StickSwap):
        base = STICKS_LABEL
    else:
        first, second = pair_controls(swap)
        base = f"{control_name(first)} / {control_name(second)}"
    label = base
    number = 2
    while label in taken:
        label = f"{base} {number}"
        number += 1
    return label


def check_label(text: str, taken: Collection[str]) -> str | LabelError:
    """The stripped label, or why it cannot be used; ``taken`` are the labels of the other swaps."""
    label = text.strip()
    if not label:
        return LabelEmpty()
    if label in taken:
        return LabelTaken(label)
    return label
