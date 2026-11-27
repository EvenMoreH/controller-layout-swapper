import pytest

from controller_layout_swapper.normalize import AxisRange, normalize

TRIGGER_1023 = AxisRange(0, 1023)
TRIGGER_255 = AxisRange(0, 255)
STICK = AxisRange(-32768, 32767)


def test_maps_source_minimum_and_maximum_to_target_minimum_and_maximum() -> None:
    assert normalize(0, TRIGGER_1023, TRIGGER_255) == 0
    assert normalize(1023, TRIGGER_1023, TRIGGER_255) == 255
    assert normalize(0, TRIGGER_255, STICK) == -32768
    assert normalize(255, TRIGGER_255, STICK) == 32767


def test_maps_values_between_endpoints_linearly_rounding_half_up() -> None:
    assert normalize(512, TRIGGER_1023, TRIGGER_255) == 128
    assert normalize(4, TRIGGER_1023, TRIGGER_255) == 1
    assert normalize(2, AxisRange(0, 4), AxisRange(0, 1)) == 1
    assert normalize(1, AxisRange(0, 4), AxisRange(0, 1)) == 0


def test_clamps_values_outside_the_source_range() -> None:
    assert normalize(-5, TRIGGER_1023, TRIGGER_255) == 0
    assert normalize(2000, TRIGGER_1023, TRIGGER_255) == 255


def test_returns_the_input_when_ranges_are_equal() -> None:
    for raw in (-32768, -1, 0, 1, 32767):
        assert normalize(raw, STICK, STICK) == raw


@pytest.mark.parametrize(("minimum", "maximum"), [(0, 0), (10, -10)])
def test_axis_range_rejects_maximum_not_greater_than_minimum(minimum: int, maximum: int) -> None:
    with pytest.raises(ValueError, match="maximum must be greater than minimum"):
        AxisRange(minimum, maximum)
