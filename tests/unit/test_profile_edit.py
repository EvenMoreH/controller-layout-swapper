import pytest

from controller_layout_swapper.profile import (
    DEFAULT_PROFILE_TEXT,
    MissingKey,
    OutOfRange,
    Profile,
    ProfileError,
    SpeedSettings,
    StickSpeed,
    TomlSyntaxError,
    parse_profile,
)
from controller_layout_swapper.profile_edit import (
    ProfileState,
    SwapsDiffer,
    with_speed,
    with_state,
    with_switches,
)

SPEED = SpeedSettings(enabled=True, left=StickSpeed(0.35, 0.3), right=StickSpeed(0.25, 0.35))

TOP = """\
name = "One-hand"   # shown in the TUI
enabled = true
"""
SWAPS = """
# swaps
[[swaps]]
label = "Sticks"
pair = ["left_stick", "right_stick"]
"""
BASE = TOP + SWAPS


def edited(text: str, speed: SpeedSettings = SPEED) -> str:
    result = with_speed(text, speed)
    assert isinstance(result, str)
    return result


def parsed(text: str) -> Profile:
    result = parse_profile(text)
    assert isinstance(result, Profile)
    return result


def test_with_speed_updates_standard_tables_and_keeps_comments_and_order() -> None:
    text = (
        BASE
        + "\n[speed]\nenabled = false   # on start\n"
        + "\n[speed.left_stick]\nfactor = 1.0   # 0.1 to 2.0\ndeadzone = 0.0   # game dead zone\n"
        + "\n[speed.right_stick]\nfactor = 1.0\ndeadzone = 0.0\n"
        + "\n[chord]\nhold_ms = 800   # last\n"
    )
    assert edited(text) == (
        BASE
        + "\n[speed]\nenabled = true   # on start\n"
        + "\n[speed.left_stick]\nfactor = 0.35   # 0.1 to 2.0\ndeadzone = 0.3   # game dead zone\n"
        + "\n[speed.right_stick]\nfactor = 0.25\ndeadzone = 0.35\n"
        + "\n[chord]\nhold_ms = 800   # last\n"
    )


def test_with_speed_updates_the_default_profile_text() -> None:
    expected = (
        DEFAULT_PROFILE_TEXT.replace(
            "enabled = false           # stick", "enabled = true           # stick"
        )
        .replace("factor = 1.0              # 0.1", "factor = 0.35              # 0.1")
        .replace("deadzone = 0.0            # game", "deadzone = 0.3            # game")
        .replace("factor = 1.0\ndeadzone = 0.0\n", "factor = 0.25\ndeadzone = 0.35\n")
    )
    assert edited(DEFAULT_PROFILE_TEXT) == expected
    assert parsed(expected).speed == SPEED


def test_with_speed_updates_dotted_keys_in_place() -> None:
    text = (
        TOP
        + "speed.enabled = false # a\n"
        + "speed.left_stick.factor = 1.0 # b\n"
        + "speed.left_stick.deadzone = 0.0\n"
        + "speed.right_stick = { factor = 1.0, deadzone = 0.0 } # c\n"
        + SWAPS
    )
    assert edited(text) == (
        TOP
        + "speed.enabled = true # a\n"
        + "speed.left_stick.factor = 0.35 # b\n"
        + "speed.left_stick.deadzone = 0.3\n"
        + "speed.right_stick = { factor = 0.25, deadzone = 0.35 } # c\n"
        + SWAPS
    )


def test_with_speed_updates_inline_tables_in_place() -> None:
    text = (
        BASE
        + "\n[speed]\n"
        + "left_stick = { factor = 1.0, deadzone = 0.0 } # left\n"
        + "right_stick = { factor = 1.0 }\n"
    )
    result = edited(text)
    assert result.startswith(
        BASE + "\n[speed]\n" + "left_stick = { factor = 0.35, deadzone = 0.3 } # left\n"
    )
    assert parsed(result).speed == SPEED


@pytest.mark.parametrize(
    "speed_text",
    [
        "",
        "\n[speed]\nenabled = false\n",
        "\n[speed.left_stick]\nfactor = 0.5\n",
        "\n[speed]\n\n[speed.right_stick]\ndeadzone = 0.1\n",
    ],
)
def test_with_speed_adds_missing_tables_and_keys(speed_text: str) -> None:
    result = edited(BASE + speed_text)
    assert result.startswith(BASE)
    assert parsed(result).speed == SPEED


def test_with_speed_writes_a_turned_off_toggle() -> None:
    speed = SpeedSettings(enabled=False, left=StickSpeed(1.0, 0.0), right=StickSpeed(2.0, 0.95))
    text = BASE + "\n[speed]\nenabled = true\n"
    assert parsed(edited(text, speed)).speed == speed


def test_with_speed_returns_the_toml_syntax_error() -> None:
    text = 'name = "x"\nswaps = [\n'
    result = with_speed(text, SPEED)
    assert isinstance(result, TomlSyntaxError)
    assert result == parse_profile(text)


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("enabled = true\nswaps = []\n", MissingKey("name")),
        (BASE + "\n[speed.left_stick]\nfactor = 9.0\n", OutOfRange("speed.left_stick.factor")),
    ],
)
def test_with_speed_returns_the_error_of_an_invalid_profile(text: str, error: ProfileError) -> None:
    assert with_speed(text, SPEED) == error


def test_with_speed_returns_out_of_range_for_an_invalid_speed() -> None:
    speed = SpeedSettings(enabled=True, left=StickSpeed(5.0, 0.0), right=StickSpeed(1.0, 0.0))
    assert with_speed(BASE, speed) == OutOfRange("speed.left_stick.factor")


TWO_SWAPS = """\
name = "Two"
enabled = true            # master switch state on start

[[swaps]]
label = "Sticks"          # first
pair = ["left_stick", "right_stick"]
enabled = true            # on start

[[swaps]]
label = "LT / RB"
pair = ["lt", "rb"]
"""


def switched(text: str, master: bool, swaps: tuple[tuple[str, bool], ...]) -> str:
    result = with_switches(text, master, swaps)
    assert isinstance(result, str)
    return result


def test_with_switches_updates_master_and_swap_toggles_and_keeps_comments() -> None:
    assert switched(TWO_SWAPS, False, (("Sticks", False), ("LT / RB", True))) == (
        TWO_SWAPS.replace(
            "enabled = true            # master", "enabled = false            # master"
        )
        .replace("enabled = true            # on start", "enabled = false            # on start")
        .replace('pair = ["lt", "rb"]\n', 'pair = ["lt", "rb"]\nenabled = true\n')
    )


def test_with_switches_adds_a_missing_master_key_before_the_tables() -> None:
    text = 'name = "Two"\n\n[[swaps]]\nlabel = "Sticks"\npair = ["left_stick", "right_stick"]\n'
    result = switched(text, True, (("Sticks", True),))
    profile = parsed(result)
    assert profile.enabled
    assert [entry.enabled for entry in profile.swaps] == [True]
    assert result.startswith('name = "Two"\n')


def test_with_switches_updates_an_inline_swaps_array() -> None:
    text = (
        'name = "Inline"\n'
        'swaps = [{ label = "A/B", pair = ["a", "b"] }, '
        '{ label = "X/Y", pair = ["x", "y"], enabled = true }]  # swaps\n'
    )
    result = switched(text, False, (("A/B", True), ("X/Y", False)))
    assert "]  # swaps\n" in result
    profile = parsed(result)
    assert not profile.enabled
    assert [entry.enabled for entry in profile.swaps] == [True, False]


def test_with_switches_keeps_a_profile_without_swaps() -> None:
    text = 'name = "None"\nenabled = false # off\nswaps = []\n'
    assert switched(text, True, ()) == 'name = "None"\nenabled = true # off\nswaps = []\n'


@pytest.mark.parametrize(
    "swaps",
    [
        (("Sticks", True),),
        (("Sticks", True), ("LT / RB", False), ("LB / RT", False)),
        (("LT / RB", False), ("Sticks", True)),
        (("Sticks", True), ("LT/RB", False)),
    ],
)
def test_with_switches_returns_swaps_differ_for_other_swaps(
    swaps: tuple[tuple[str, bool], ...],
) -> None:
    assert with_switches(TWO_SWAPS, True, swaps) == SwapsDiffer()


def test_with_switches_returns_the_error_of_an_invalid_profile() -> None:
    assert with_switches("swaps = []\n", True, ()) == MissingKey("name")


def test_with_state_writes_switches_and_speed_into_the_default_profile() -> None:
    swaps = (("Sticks", False), ("LT / RB", True), ("LB / RT", False))
    state = ProfileState(on_load=False, swaps=swaps, speed=SPEED)
    result = with_state(DEFAULT_PROFILE_TEXT, state)
    assert isinstance(result, str)
    profile = parsed(result)
    assert not profile.enabled
    assert tuple((entry.label, entry.enabled) for entry in profile.swaps) == swaps
    assert profile.speed == SPEED
    assert "# master switch state on start\n" in result
    assert "# 0.1 to 2.0\n" in result


def test_with_state_returns_swaps_differ() -> None:
    state = ProfileState(on_load=True, swaps=(), speed=SPEED)
    assert with_state(DEFAULT_PROFILE_TEXT, state) == SwapsDiffer()
