from dataclasses import replace

import pytest

from controller_layout_swapper.controls import Button, Trigger
from controller_layout_swapper.profile import (
    DEFAULT_BOOSTER,
    DEFAULT_PROFILE_TEXT,
    BoosterSettings,
    ButtonSwap,
    MissingKey,
    OutOfRange,
    Profile,
    ProfileError,
    SpeedSettings,
    StickSpeed,
    StickSwap,
    TomlSyntaxError,
    TriggerAsButton,
    TriggerButtonSwap,
    parse_profile,
)
from controller_layout_swapper.profile_edit import (
    ProfileState,
    SwapsDiffer,
    SwapState,
    saved_state,
    with_booster,
    with_speed,
    with_state,
    with_swaps,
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


BOOSTER = BoosterSettings(enabled=True, lt=0.75, rt=0.5)


def boosted(text: str, booster: BoosterSettings = BOOSTER) -> str:
    result = with_booster(text, booster)
    assert isinstance(result, str)
    return result


def test_with_booster_updates_standard_tables_and_keeps_comments_and_order() -> None:
    text = (
        BASE
        + "\n[booster]\nenabled = false   # on start\n"
        + "\n[booster.lt]\nfull_at = 1.0   # share of the travel\n"
        + "\n[booster.rt]\nfull_at = 1.0\n"
        + "\n[chord]\nhold_ms = 800   # last\n"
    )
    assert boosted(text) == (
        BASE
        + "\n[booster]\nenabled = true   # on start\n"
        + "\n[booster.lt]\nfull_at = 0.75   # share of the travel\n"
        + "\n[booster.rt]\nfull_at = 0.5\n"
        + "\n[chord]\nhold_ms = 800   # last\n"
    )


def test_with_booster_updates_the_default_profile_text() -> None:
    expected = (
        DEFAULT_PROFILE_TEXT.replace(
            "enabled = false           # trigger", "enabled = true           # trigger"
        )
        .replace("full_at = 1.0             # full", "full_at = 0.75             # full")
        .replace("[booster.rt]\nfull_at = 1.0\n", "[booster.rt]\nfull_at = 0.5\n")
    )
    assert boosted(DEFAULT_PROFILE_TEXT) == expected
    assert parsed(expected).booster == BOOSTER


def test_with_booster_updates_dotted_keys_and_inline_tables_in_place() -> None:
    text = (
        TOP
        + "booster.enabled = false # a\n"
        + "booster.lt.full_at = 1.0 # b\n"
        + "booster.rt = { full_at = 1.0 } # c\n"
        + SWAPS
    )
    assert boosted(text) == (
        TOP
        + "booster.enabled = true # a\n"
        + "booster.lt.full_at = 0.75 # b\n"
        + "booster.rt = { full_at = 0.5 } # c\n"
        + SWAPS
    )


@pytest.mark.parametrize(
    "booster_text",
    [
        "",
        "\n[booster]\nenabled = false\n",
        "\n[booster.lt]\nfull_at = 0.5\n",
        "\n[booster]\n\n[booster.rt]\n",
    ],
)
def test_with_booster_adds_missing_tables_and_keys(booster_text: str) -> None:
    result = boosted(BASE + booster_text)
    assert result.startswith(BASE)
    assert parsed(result).booster == BOOSTER


def test_with_booster_writes_a_turned_off_toggle() -> None:
    booster = BoosterSettings(enabled=False, lt=0.1, rt=1.0)
    assert parsed(boosted(BASE + "\n[booster]\nenabled = true\n", booster)).booster == booster


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("enabled = true\nswaps = []\n", MissingKey("name")),
        (BASE + "\n[booster.rt]\nfull_at = 2.0\n", OutOfRange("booster.rt.full_at")),
    ],
)
def test_with_booster_returns_the_error_of_an_invalid_profile(
    text: str, error: ProfileError
) -> None:
    assert with_booster(text, BOOSTER) == error


def test_with_booster_returns_out_of_range_for_an_invalid_value() -> None:
    booster = BoosterSettings(enabled=True, lt=0.05, rt=1.0)
    assert with_booster(BASE, booster) == OutOfRange("booster.lt.full_at")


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
TWO_BASE = ("Sticks", "LT / RB")
LT_RB = TriggerButtonSwap(Trigger.LT, Button.RB)
LB_RT = TriggerButtonSwap(Trigger.RT, Button.LB)
STICKS_ON = SwapState("Sticks", StickSwap(), enabled=True, origin=0)
LT_RB_OFF = SwapState("LT / RB", LT_RB, enabled=False, origin=1)
LB_RT_NEW = SwapState("LB / RT", LB_RT, enabled=True, origin=None)
LT_RB_WRITTEN = 'pair = ["lt", "rb"]\nenabled = false\n'
NEW_TABLE = '[[swaps]]\nlabel = "LB / RT"\npair = ["lb", "rt"]\nenabled = true\n'


def swapped(text: str, on_load: bool, base: tuple[str, ...], swaps: tuple[SwapState, ...]) -> str:
    result = with_swaps(text, on_load, base, swaps)
    assert isinstance(result, str)
    return result


def test_with_swaps_updates_master_and_swap_toggles_and_keeps_comments() -> None:
    swaps = (replace(STICKS_ON, enabled=False), replace(LT_RB_OFF, enabled=True))
    assert swapped(TWO_SWAPS, False, TWO_BASE, swaps) == (
        TWO_SWAPS.replace(
            "enabled = true            # master", "enabled = false            # master"
        )
        .replace("enabled = true            # on start", "enabled = false            # on start")
        .replace('pair = ["lt", "rb"]\n', 'pair = ["lt", "rb"]\nenabled = true\n')
    )


def test_with_swaps_adds_a_missing_master_key_before_the_tables() -> None:
    text = 'name = "Two"\n\n[[swaps]]\nlabel = "Sticks"\npair = ["left_stick", "right_stick"]\n'
    result = swapped(text, True, ("Sticks",), (STICKS_ON,))
    profile = parsed(result)
    assert profile.enabled
    assert [entry.enabled for entry in profile.swaps] == [True]
    assert result.startswith('name = "Two"\n')


def test_with_swaps_updates_an_inline_swaps_array() -> None:
    text = (
        'name = "Inline"\n'
        'swaps = [{ label = "A/B", pair = ["a", "b"] }, '
        '{ label = "X/Y", pair = ["x", "y"], enabled = true }]  # swaps\n'
    )
    swaps = (
        SwapState("A/B", ButtonSwap(Button.A, Button.B), enabled=True, origin=0),
        SwapState("X/Y", ButtonSwap(Button.X, Button.Y), enabled=False, origin=1),
    )
    result = swapped(text, False, ("A/B", "X/Y"), swaps)
    assert "]  # swaps\n" in result
    profile = parsed(result)
    assert not profile.enabled
    assert [entry.enabled for entry in profile.swaps] == [True, False]


def test_with_swaps_keeps_a_profile_without_swaps() -> None:
    text = 'name = "None"\nenabled = false # off\nswaps = []\n'
    assert swapped(text, True, (), ()) == 'name = "None"\nenabled = true # off\nswaps = []\n'


def test_with_swaps_renames_a_swap_in_place() -> None:
    swaps = (replace(STICKS_ON, label="Both"), LT_RB_OFF)
    assert swapped(TWO_SWAPS, True, TWO_BASE, swaps) == TWO_SWAPS.replace(
        'label = "Sticks"          # first', 'label = "Both"          # first'
    ).replace('pair = ["lt", "rb"]\n', LT_RB_WRITTEN)


def test_with_swaps_removes_a_deleted_swap_and_keeps_the_others() -> None:
    assert swapped(TWO_SWAPS, True, TWO_BASE, (LT_RB_OFF,)) == (
        'name = "Two"\nenabled = true            # master switch state on start\n\n'
        '[[swaps]]\nlabel = "LT / RB"\n' + LT_RB_WRITTEN
    )


def test_with_swaps_appends_a_table_after_an_empty_line_at_the_end_of_the_file() -> None:
    result = swapped(TWO_SWAPS, True, TWO_BASE, (STICKS_ON, LT_RB_OFF, LB_RT_NEW))
    assert result == TWO_SWAPS.replace('pair = ["lt", "rb"]\n', LT_RB_WRITTEN) + "\n" + NEW_TABLE


def test_with_swaps_appends_a_table_that_ends_with_an_empty_line_before_the_next_table() -> None:
    text = BASE + "\n[speed]\nenabled = true\n"
    result = swapped(text, True, ("Sticks",), (STICKS_ON, LB_RT_NEW))
    assert result == (BASE + "enabled = true\n" + "\n" + NEW_TABLE + "\n[speed]\nenabled = true\n")


def test_with_swaps_appends_an_inline_table_to_an_empty_inline_array() -> None:
    result = swapped('name = "I"\nenabled = true\nswaps = []  # none\n', True, (), (LB_RT_NEW,))
    assert result == (
        'name = "I"\nenabled = true\nswaps = [{label = "LB / RT", pair = ["lb", "rt"], enabled = true}]  # none\n'
    )


def test_with_swaps_appends_an_inline_table_after_the_other_inline_tables() -> None:
    text = 'name = "I"\nenabled = true\nswaps = [{ label = "A/B", pair = ["a", "b"] }]  # swaps\n'
    kept = SwapState("A/B", ButtonSwap(Button.A, Button.B), enabled=False, origin=0)
    result = swapped(text, True, ("A/B",), (kept, LB_RT_NEW))
    assert result.startswith(
        'name = "I"\nenabled = true\nswaps = [{ label = "A/B", pair = ["a", "b"]'
    )
    assert result.endswith("}]  # swaps\n")
    profile = parsed(result)
    assert [(entry.label, entry.swap, entry.enabled) for entry in profile.swaps] == [
        ("A/B", ButtonSwap(Button.A, Button.B), False),
        ("LB / RT", LB_RT, True),
    ]


AS_BUTTON = """\
name = "Race"
enabled = true

[[swaps]]
label = "RT button"
as_button = "rt"
threshold = 0.1           # low
enabled = true

[[swaps]]
label = "LT button"
as_button = "lt"
"""
AS_BUTTON_BASE = ("RT button", "LT button")
RT_ON = SwapState("RT button", TriggerAsButton(Trigger.RT, 0.1), enabled=True, origin=0)
LT_OFF = SwapState("LT button", TriggerAsButton(Trigger.LT, 0.1), enabled=False, origin=1)


def test_with_swaps_writes_the_threshold_of_a_kept_entry_and_keeps_its_comment() -> None:
    swaps = (replace(RT_ON, swap=TriggerAsButton(Trigger.RT, 0.25)), LT_OFF)
    assert swapped(AS_BUTTON, True, AS_BUTTON_BASE, swaps) == AS_BUTTON.replace(
        "threshold = 0.1           # low", "threshold = 0.25           # low"
    ).replace('as_button = "lt"\n', 'as_button = "lt"\nenabled = false\n')


def test_with_swaps_adds_the_threshold_of_a_kept_entry_only_when_it_changed() -> None:
    unchanged = swapped(AS_BUTTON, True, AS_BUTTON_BASE, (RT_ON, LT_OFF))
    assert "threshold" not in unchanged.split('label = "LT button"')[1]
    changed = (RT_ON, replace(LT_OFF, swap=TriggerAsButton(Trigger.LT, 0.5)))
    profile = parsed(swapped(AS_BUTTON, True, AS_BUTTON_BASE, changed))
    assert [entry.swap for entry in profile.swaps] == [
        TriggerAsButton(Trigger.RT, 0.1),
        TriggerAsButton(Trigger.LT, 0.5),
    ]


def test_with_swaps_appends_an_entry_as_a_table() -> None:
    added = SwapState("RT button", TriggerAsButton(Trigger.RT, 0.1), enabled=True, origin=None)
    result = swapped(TWO_SWAPS, True, TWO_BASE, (STICKS_ON, LT_RB_OFF, added))
    assert result == (
        TWO_SWAPS.replace('pair = ["lt", "rb"]\n', LT_RB_WRITTEN)
        + '\n[[swaps]]\nlabel = "RT button"\nas_button = "rt"\nthreshold = 0.1\nenabled = true\n'
    )


def test_with_swaps_appends_an_entry_as_an_inline_table() -> None:
    added = SwapState("LT button", TriggerAsButton(Trigger.LT, 0.35), enabled=False, origin=None)
    result = swapped('name = "I"\nenabled = true\nswaps = []\n', True, (), (added,))
    assert result == (
        'name = "I"\nenabled = true\n'
        'swaps = [{label = "LT button", as_button = "lt", threshold = 0.35, enabled = false}]\n'
    )


def test_with_swaps_writes_an_empty_array_when_every_table_is_deleted() -> None:
    result = swapped(TWO_SWAPS, True, TWO_BASE, ())
    assert result.startswith("swaps = []\n")
    assert "enabled = true            # master switch state on start\n" in result
    assert parsed(result) == replace(parsed(TWO_SWAPS), swaps=())


def test_with_swaps_keeps_the_tables_when_every_swap_is_replaced() -> None:
    result = swapped(TWO_SWAPS, True, TWO_BASE, (LB_RT_NEW,))
    assert result == (
        'name = "Two"\nenabled = true            # master switch state on start\n\n' + NEW_TABLE
    )


@pytest.mark.parametrize(
    "base",
    [
        ("Sticks",),
        ("Sticks", "LT / RB", "LB / RT"),
        ("LT / RB", "Sticks"),
        ("Sticks", "LT/RB"),
    ],
)
def test_with_swaps_returns_swaps_differ_when_the_file_has_other_swaps(
    base: tuple[str, ...],
) -> None:
    assert with_swaps(TWO_SWAPS, True, base, ()) == SwapsDiffer()


@pytest.mark.parametrize(
    "swaps",
    [
        (LT_RB_OFF, STICKS_ON),
        (STICKS_ON, STICKS_ON),
        (LB_RT_NEW, STICKS_ON),
        (replace(STICKS_ON, origin=2),),
        (replace(STICKS_ON, origin=-1),),
    ],
)
def test_with_swaps_refuses_origins_out_of_order(swaps: tuple[SwapState, ...]) -> None:
    with pytest.raises(ValueError, match="origins"):
        with_swaps(TWO_SWAPS, True, TWO_BASE, swaps)


def test_with_swaps_returns_the_error_of_an_invalid_profile() -> None:
    assert with_swaps("swaps = []\n", True, (), ()) == MissingKey("name")


def test_saved_state_has_the_booster_of_the_file() -> None:
    profile = parsed(BASE + "\n[booster]\nenabled = true\n\n[booster.rt]\nfull_at = 0.5\n")
    assert saved_state(profile).booster == BoosterSettings(enabled=True, lt=1.0, rt=0.5)


def test_saved_state_has_the_swaps_of_the_file_in_order() -> None:
    profile = parsed(TWO_SWAPS)
    assert saved_state(profile) == ProfileState(
        on_load=True,
        base=TWO_BASE,
        swaps=(STICKS_ON, LT_RB_OFF),
        speed=profile.speed,
        booster=profile.booster,
    )


def test_with_state_writes_switches_and_speed_into_the_default_profile() -> None:
    saved = saved_state(parsed(DEFAULT_PROFILE_TEXT))
    toggles = (False, True, False)
    swaps = tuple(
        replace(swap, enabled=enabled) for swap, enabled in zip(saved.swaps, toggles, strict=True)
    )
    state = replace(saved, on_load=False, swaps=swaps, speed=SPEED, booster=BOOSTER)
    result = with_state(DEFAULT_PROFILE_TEXT, state)
    assert isinstance(result, str)
    profile = parsed(result)
    assert not profile.enabled
    assert tuple(entry.enabled for entry in profile.swaps) == toggles
    assert profile.speed == SPEED
    assert profile.booster == BOOSTER
    assert "# trigger booster toggle state on start\n" in result
    assert "# master switch state on start\n" in result
    assert "# 0.1 to 2.0\n" in result


def test_with_state_returns_swaps_differ() -> None:
    state = ProfileState(on_load=True, base=(), swaps=(), speed=SPEED, booster=DEFAULT_BOOSTER)
    assert with_state(DEFAULT_PROFILE_TEXT, state) == SwapsDiffer()
