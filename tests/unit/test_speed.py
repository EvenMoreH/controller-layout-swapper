import pytest

from controller_layout_swapper.profile import StickSpeed
from controller_layout_swapper.speed import shape

NEUTRAL = StickSpeed(factor=1.0, deadzone=0.0)
HALF = StickSpeed(factor=0.5, deadzone=0.0)
SKIP = StickSpeed(factor=0.6, deadzone=0.2)


@pytest.mark.parametrize(
    "point",
    [(0, 0), (1, -1), (12345, -6789), (32767, 32767), (-32768, -32768), (-32768, 32767)],
)
def test_factor_1_without_dead_zone_is_the_identity(point: tuple[int, int]) -> None:
    assert shape(*point, NEUTRAL) == point


@pytest.mark.parametrize(
    ("point", "expected"),
    [
        ((30000, 0), (15000, 0)),
        ((-32768, 0), (-16384, 0)),
        ((20000, -10000), (10000, -5000)),
        ((-7000, 12000), (-3500, 6000)),
    ],
)
def test_without_dead_zone_the_factor_scales_linearly(
    point: tuple[int, int], expected: tuple[int, int]
) -> None:
    assert shape(*point, HALF) == expected


@pytest.mark.parametrize(
    ("point", "expected"),
    [
        ((819, 0), (3276, 0)),
        ((0, 819), (0, 3276)),
        ((2000, 0), (6706, 0)),
        ((16384, 0), (12762, 0)),
        ((32767, 0), (19660, 0)),
        ((-32767, 0), (-19660, 0)),
    ],
)
def test_with_dead_zone_the_output_ramps_then_skips_the_dead_zone(
    point: tuple[int, int], expected: tuple[int, int]
) -> None:
    assert shape(*point, SKIP) == expected


def test_with_dead_zone_a_diagonal_keeps_its_direction() -> None:
    assert shape(12000, 16000, SKIP) == (8571, 11428)
    assert shape(32767, 32767, SKIP) == (17943, 17943)


@pytest.mark.parametrize("speed", [NEUTRAL, HALF, SKIP])
def test_the_center_stays_the_center(speed: StickSpeed) -> None:
    assert shape(0, 0, speed) == (0, 0)


@pytest.mark.parametrize(
    ("point", "speed", "expected"),
    [
        ((20000, 0), StickSpeed(2.0, 0.0), (32767, 0)),
        ((-20000, 0), StickSpeed(2.0, 0.0), (-32768, 0)),
        ((20000, 20000), StickSpeed(2.0, 0.0), (32767, 32767)),
        ((32767, 0), StickSpeed(1.5, 0.25), (32767, 0)),
    ],
)
def test_output_beyond_the_axis_range_is_clamped(
    point: tuple[int, int], speed: StickSpeed, expected: tuple[int, int]
) -> None:
    assert shape(*point, speed) == expected
