import pytest

from controller_layout_swapper.controls import Button, Stick, Trigger
from controller_layout_swapper.profile import (
    ButtonSwap,
    StickSwap,
    Swap,
    SwapControl,
    TriggerButtonSwap,
    TriggerSwap,
    make_swap,
)
from controller_layout_swapper.swaps import (
    ALL_CONTROLS,
    LabelEmpty,
    LabelTaken,
    auto_label,
    check_label,
    control_name,
    first_controls,
    pair_controls,
    pair_names,
    pair_text,
    partners,
    percent,
)

BUTTONS = tuple(Button)


def test_all_controls_in_the_order_of_the_profile_file() -> None:
    assert [str(control) for control in ALL_CONTROLS] == [
        "a",
        "b",
        "x",
        "y",
        "lb",
        "rb",
        "back",
        "start",
        "guide",
        "l3",
        "r3",
        "lt",
        "rt",
        "left_stick",
        "right_stick",
    ]


def test_control_names() -> None:
    assert [control_name(control) for control in ALL_CONTROLS] == [
        "A",
        "B",
        "X",
        "Y",
        "LB",
        "RB",
        "Back",
        "Start",
        "Guide",
        "L3",
        "R3",
        "LT",
        "RT",
        "Left stick",
        "Right stick",
    ]


@pytest.mark.parametrize(
    ("first", "second", "swap"),
    [
        (Button.A, Button.B, ButtonSwap(Button.A, Button.B)),
        (Button.RB, Button.LB, ButtonSwap(Button.RB, Button.LB)),
        (Button.L3, Button.R3, ButtonSwap(Button.L3, Button.R3)),
        (Trigger.LT, Trigger.RT, TriggerSwap()),
        (Trigger.RT, Trigger.LT, TriggerSwap()),
        (Stick.LEFT, Stick.RIGHT, StickSwap()),
        (Stick.RIGHT, Stick.LEFT, StickSwap()),
        (Trigger.LT, Button.RB, TriggerButtonSwap(Trigger.LT, Button.RB)),
        (Button.LB, Trigger.RT, TriggerButtonSwap(Trigger.RT, Button.LB)),
    ],
)
def test_make_swap_makes_every_kind_of_pair(
    first: SwapControl, second: SwapControl, swap: Swap
) -> None:
    assert make_swap(first, second) == swap


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (Button.A, Button.A),
        (Trigger.LT, Trigger.LT),
        (Stick.LEFT, Stick.LEFT),
        (Stick.LEFT, Button.A),
        (Button.L3, Stick.RIGHT),
        (Stick.RIGHT, Trigger.RT),
        (Trigger.LT, Stick.LEFT),
    ],
)
def test_make_swap_refuses_controls_that_are_no_pair(
    first: SwapControl, second: SwapControl
) -> None:
    assert make_swap(first, second) is None


@pytest.mark.parametrize(
    ("swap", "controls", "names", "text"),
    [
        (ButtonSwap(Button.RB, Button.LB), (Button.LB, Button.RB), ("lb", "rb"), "LB ↔ RB"),
        (
            StickSwap(),
            (Stick.LEFT, Stick.RIGHT),
            ("left_stick", "right_stick"),
            "Left stick ↔ Right stick",
        ),
        (TriggerSwap(), (Trigger.LT, Trigger.RT), ("lt", "rt"), "LT ↔ RT"),
        (
            TriggerButtonSwap(Trigger.RT, Button.LB),
            (Button.LB, Trigger.RT),
            ("lb", "rt"),
            "LB ↔ RT",
        ),
        (
            TriggerButtonSwap(Trigger.LT, Button.GUIDE),
            (Button.GUIDE, Trigger.LT),
            ("guide", "lt"),
            "Guide ↔ LT",
        ),
    ],
)
def test_a_pair_in_the_order_of_all_controls(
    swap: Swap, controls: tuple[SwapControl, SwapControl], names: tuple[str, str], text: str
) -> None:
    assert pair_controls(swap) == controls
    assert pair_names(swap) == names
    assert pair_text(swap) == text


class TestPartners:
    def test_a_button_pairs_with_the_other_buttons_and_the_triggers(self) -> None:
        assert partners(Button.A, []) == (*BUTTONS[1:], Trigger.LT, Trigger.RT)

    def test_a_trigger_pairs_with_the_buttons_and_the_other_trigger(self) -> None:
        assert partners(Trigger.RT, []) == (*BUTTONS, Trigger.LT)

    def test_a_stick_pairs_with_the_other_stick(self) -> None:
        assert partners(Stick.RIGHT, []) == (Stick.LEFT,)

    def test_a_pair_that_exists_is_left_out_in_both_orders(self) -> None:
        swaps: list[Swap] = [
            ButtonSwap(Button.B, Button.A),
            TriggerButtonSwap(Trigger.LT, Button.A),
        ]
        assert partners(Button.A, swaps) == (*BUTTONS[2:], Trigger.RT)
        assert Button.A not in partners(Button.B, swaps)
        assert Button.A not in partners(Trigger.LT, swaps)

    def test_a_swap_that_shares_one_control_does_not_take_the_pair(self) -> None:
        assert partners(Button.L3, [StickSwap()]) == (
            *BUTTONS[:9],
            Button.R3,
            Trigger.LT,
            Trigger.RT,
        )


class TestFirstControls:
    def test_without_swaps_every_control(self) -> None:
        assert first_controls([]) == ALL_CONTROLS

    def test_the_sticks_drop_out_with_the_stick_swap(self) -> None:
        assert first_controls([StickSwap()]) == ALL_CONTROLS[:-2]

    def test_a_control_with_every_pair_taken_drops_out(self) -> None:
        swaps = [make_or_fail(Button.A, other) for other in partners(Button.A, [])]
        assert Button.A not in first_controls(swaps)
        assert Button.B in first_controls(swaps)


def make_or_fail(first: SwapControl, second: SwapControl) -> Swap:
    swap = make_swap(first, second)
    if swap is None:
        pytest.fail(f"{first} and {second} are no pair")
    return swap


class TestLabels:
    @pytest.mark.parametrize(
        ("swap", "label"),
        [
            (ButtonSwap(Button.RB, Button.LB), "LB / RB"),
            (TriggerButtonSwap(Trigger.RT, Button.LB), "LB / RT"),
            (TriggerSwap(), "LT / RT"),
            (StickSwap(), "Sticks"),
        ],
    )
    def test_auto_label_from_the_control_names(self, swap: Swap, label: str) -> None:
        assert auto_label(swap, {"Other"}) == label

    def test_a_taken_label_gets_the_first_free_number(self) -> None:
        assert auto_label(StickSwap(), {"Sticks", "Sticks 2"}) == "Sticks 3"

    def test_check_label_strips_the_text(self) -> None:
        assert check_label("  Jump / Run ", {"Sticks"}) == "Jump / Run"

    @pytest.mark.parametrize("text", ["", "   "])
    def test_check_label_refuses_an_empty_label(self, text: str) -> None:
        assert check_label(text, {"Sticks"}) == LabelEmpty()

    def test_check_label_refuses_the_label_of_another_swap(self) -> None:
        assert check_label(" Sticks", {"Sticks"}) == LabelTaken("Sticks")


@pytest.mark.parametrize(
    ("value", "expected"), [(0.1, 10), (0.55, 55), (0.95, 95), (1.0, 100), (0.07, 7), (0.625, 62)]
)
def test_percent_rounds_to_a_whole_percentage(value: float, expected: int) -> None:
    assert percent(value) == expected
