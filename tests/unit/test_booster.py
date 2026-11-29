import pytest

from controller_layout_swapper.booster import boost


@pytest.mark.parametrize("value", [0, 1, 12, 128, 254, 255])
def test_full_at_1_keeps_the_value(value: int) -> None:
    assert boost(value, 1.0) == value


@pytest.mark.parametrize(
    ("value", "expected"),
    [(0, 0), (26, 52), (64, 128), (127, 254), (128, 255), (255, 255)],
)
def test_full_at_half_doubles_the_value_up_to_full(value: int, expected: int) -> None:
    assert boost(value, 0.5) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [(0, 0), (1, 10), (25, 250), (26, 255), (255, 255)],
)
def test_full_at_a_tenth_reaches_full_at_a_tenth_of_the_travel(value: int, expected: int) -> None:
    assert boost(value, 0.1) == expected


def test_the_result_is_rounded() -> None:
    assert boost(10, 0.75) == 13
    assert boost(100, 0.55) == 182
