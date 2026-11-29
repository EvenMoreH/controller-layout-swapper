"""Swap pairs, control names and labels of the swap editor (design.md section 14)."""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import assert_never

from controller_layout_swapper.controls import Button, Stick, Trigger
from controller_layout_swapper.profile import (
    DEFAULT_THRESHOLD,
    ButtonSwap,
    PairSwap,
    StickSwap,
    Swap,
    SwapControl,
    TriggerAsButton,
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


@dataclass(frozen=True, slots=True)
class AsButton:
    """The ``As button`` partner of LT and RT: a trigger-as-button entry."""


type Partner = SwapControl | AsButton
AS_BUTTON_NAME = "As button"


def control_name(control: SwapControl) -> str:
    """The name of ``control`` on the screen."""
    return _NAMES[control]


def percent(value: float) -> int:
    """``value`` as a whole percentage: ``round(value * 100)``."""
    return round(value * 100)


def pair_controls(swap: PairSwap) -> tuple[SwapControl, SwapControl]:
    """The two controls of ``swap``, in the order of ``ALL_CONTROLS``."""
    pair = _controls_of(swap)
    first, second = sorted(pair, key=ALL_CONTROLS.index)
    return first, second


def _controls_of(swap: PairSwap) -> tuple[SwapControl, SwapControl]:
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


def pair_names(swap: PairSwap) -> tuple[str, str]:
    """The ``pair`` of ``swap`` in a profile file."""
    first, second = pair_controls(swap)
    return str(first), str(second)


def pair_text(swap: Swap) -> str:
    """``<first> ↔ <second>`` with the control names; ``<trigger> as button, <p>%`` for an entry."""
    if isinstance(swap, TriggerAsButton):
        return f"{control_name(swap.trigger)} as button, {percent(swap.threshold)}%"
    first, second = pair_controls(swap)
    return f"{control_name(first)} ↔ {control_name(second)}"


def first_controls(swaps: Sequence[Swap]) -> tuple[SwapControl, ...]:
    """The controls that make a pair not yet in ``swaps`` with at least one other control."""
    return tuple(control for control in ALL_CONTROLS if partners(control, swaps))


def partners(first: SwapControl, swaps: Sequence[Swap]) -> tuple[Partner, ...]:
    """The controls that make a pair with ``first`` that is not yet in ``swaps``.

    For a trigger without a trigger-as-button entry in ``swaps``, ``AsButton`` comes last.
    """
    taken = {swap_controls(swap) for swap in swaps}
    found: list[Partner] = []
    for control in ALL_CONTROLS:
        swap = make_swap(first, control)
        if swap is not None and swap_controls(swap) not in taken:
            found.append(control)
    as_button = new_swap(first, AsButton())
    if as_button is not None and swap_controls(as_button) not in taken:
        found.append(AsButton())
    return tuple(found)


def partner_name(partner: Partner) -> str:
    """The name of ``partner`` in the partner list."""
    if isinstance(partner, AsButton):
        return AS_BUTTON_NAME
    return control_name(partner)


def new_swap(first: SwapControl, partner: Partner) -> Swap | None:
    """The swap of ``first`` with ``partner``; ``AsButton`` gives an entry with the default threshold."""
    if not isinstance(partner, AsButton):
        return make_swap(first, partner)
    if isinstance(first, Trigger):
        return TriggerAsButton(first, DEFAULT_THRESHOLD)
    return None


def auto_label(swap: Swap, taken: Collection[str]) -> str:
    """``<first> / <second>``, ``Sticks`` or ``<trigger> button``; `` 2``, `` 3`` … when in ``taken``."""
    if isinstance(swap, TriggerAsButton):
        base = f"{control_name(swap.trigger)} button"
    elif isinstance(swap, StickSwap):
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
