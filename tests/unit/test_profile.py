import pytest

from controller_layout_swapper.controls import Button, Trigger
from controller_layout_swapper.profile import (
    DEFAULT_PROFILE_TEXT,
    ActiveOverlap,
    ButtonSwap,
    DuplicateLabel,
    InvalidPair,
    MissingKey,
    OutOfRange,
    Profile,
    ProfileError,
    SelfSwap,
    StickSwap,
    SwapEntry,
    TomlSyntaxError,
    TriggerButtonSwap,
    TriggerSwap,
    TriggerThresholds,
    UnknownControl,
    UnknownKey,
    WrongType,
    parse_profile,
)

FULL = """
name = "Full"
enabled = true

[chord]
hold_ms = 1500

[trigger]
press = 0.6
release = 0.3

[[swaps]]
label = "Sticks"
pair = ["left_stick", "right_stick"]
enabled = true

[[swaps]]
label = "Triggers"
pair = ["rt", "lt"]

[[swaps]]
label = "Bumpers"
pair = ["lb", "rb"]
enabled = false

[[swaps]]
label = "RB / RT"
pair = ["rb", "rt"]
enabled = true

[[swaps]]
label = "LT / X"
pair = ["lt", "x"]
"""


def test_parses_a_full_profile() -> None:
    assert parse_profile(FULL) == Profile(
        name="Full",
        enabled=True,
        hold_ms=1500,
        thresholds=TriggerThresholds(press=0.6, release=0.3),
        swaps=(
            SwapEntry("Sticks", StickSwap(), enabled=True),
            SwapEntry("Triggers", TriggerSwap(), enabled=False),
            SwapEntry("Bumpers", ButtonSwap(Button.LB, Button.RB), enabled=False),
            SwapEntry("RB / RT", TriggerButtonSwap(Trigger.RT, Button.RB), enabled=True),
            SwapEntry("LT / X", TriggerButtonSwap(Trigger.LT, Button.X), enabled=False),
        ),
    )


def test_applies_defaults_for_optional_keys() -> None:
    assert parse_profile('name = "Minimal"\nswaps = []\n') == Profile(
        name="Minimal",
        enabled=False,
        hold_ms=1000,
        thresholds=TriggerThresholds(press=0.5, release=0.4),
        swaps=(),
    )


def test_accepts_integer_thresholds() -> None:
    profile = parse_profile('name = "P"\nswaps = []\n[trigger]\npress = 1\nrelease = 0.5\n')
    assert isinstance(profile, Profile)
    assert profile.thresholds == TriggerThresholds(press=1.0, release=0.5)


def test_default_profile_text_parses_to_the_one_hand_right_profile() -> None:
    assert parse_profile(DEFAULT_PROFILE_TEXT) == Profile(
        name="One-hand (right)",
        enabled=True,
        hold_ms=1000,
        thresholds=TriggerThresholds(press=0.5, release=0.4),
        swaps=(
            SwapEntry("Sticks", StickSwap(), enabled=True),
            SwapEntry("LT / RB", TriggerButtonSwap(Trigger.LT, Button.RB), enabled=True),
            SwapEntry("LB / RT", TriggerButtonSwap(Trigger.RT, Button.LB), enabled=True),
        ),
    )


def test_reports_toml_syntax_errors_with_the_line() -> None:
    error = parse_profile('name = "P"\nswaps = ]\n')
    assert isinstance(error, TomlSyntaxError)
    assert "line 2" in error.message


def swap_text(*items: str) -> str:
    return 'name = "P"\n' + "".join(f"[[swaps]]\n{item}\n" for item in items)


ERROR_CASES: list[tuple[str, str, ProfileError]] = [
    ("missing name", "swaps = []", MissingKey("name")),
    ("missing swaps", 'name = "P"', MissingKey("swaps")),
    ("unknown top key", 'name = "P"\nswaps = []\ncolour = 1', UnknownKey("colour")),
    ("name not string", "name = 1\nswaps = []", WrongType("name", "string")),
    ("enabled not bool", 'name = "P"\nenabled = 1\nswaps = []', WrongType("enabled", "boolean")),
    ("chord not table", 'name = "P"\nchord = 1\nswaps = []', WrongType("chord", "table")),
    (
        "unknown chord key",
        'name = "P"\nswaps = []\n[chord]\nhold = 1',
        UnknownKey("chord.hold"),
    ),
    (
        "hold_ms not int",
        'name = "P"\nswaps = []\n[chord]\nhold_ms = 1.5',
        WrongType("chord.hold_ms", "integer"),
    ),
    (
        "hold_ms bool",
        'name = "P"\nswaps = []\n[chord]\nhold_ms = true',
        WrongType("chord.hold_ms", "integer"),
    ),
    (
        "hold_ms low",
        'name = "P"\nswaps = []\n[chord]\nhold_ms = 199',
        OutOfRange("chord.hold_ms"),
    ),
    (
        "hold_ms high",
        'name = "P"\nswaps = []\n[chord]\nhold_ms = 5001',
        OutOfRange("chord.hold_ms"),
    ),
    ("trigger not table", 'name = "P"\ntrigger = 1\nswaps = []', WrongType("trigger", "table")),
    (
        "unknown trigger key",
        'name = "P"\nswaps = []\n[trigger]\nlevel = 1',
        UnknownKey("trigger.level"),
    ),
    (
        "press not number",
        'name = "P"\nswaps = []\n[trigger]\npress = "half"',
        WrongType("trigger.press", "number"),
    ),
    (
        "release bool",
        'name = "P"\nswaps = []\n[trigger]\nrelease = false',
        WrongType("trigger.release", "number"),
    ),
    (
        "press above 1",
        'name = "P"\nswaps = []\n[trigger]\npress = 1.5',
        OutOfRange("trigger.press"),
    ),
    (
        "press zero",
        'name = "P"\nswaps = []\n[trigger]\npress = 0\nrelease = 0',
        OutOfRange("trigger.press"),
    ),
    (
        "release not below press",
        'name = "P"\nswaps = []\n[trigger]\npress = 0.5\nrelease = 0.5',
        OutOfRange("trigger.release"),
    ),
    (
        "release zero",
        'name = "P"\nswaps = []\n[trigger]\nrelease = 0',
        OutOfRange("trigger.release"),
    ),
    ("swaps not array", 'name = "P"\nswaps = 1', WrongType("swaps", "array of tables")),
    ("swap not table", 'name = "P"\nswaps = [1]', WrongType("swaps[0]", "table")),
    (
        "too many swaps",
        swap_text(*(f'label = "s{i}"\npair = ["a", "b"]' for i in range(10))),
        OutOfRange("swaps"),
    ),
    ("missing label", swap_text('pair = ["a", "b"]'), MissingKey("swaps[0].label")),
    (
        "label not string",
        swap_text('label = 1\npair = ["a", "b"]'),
        WrongType("swaps[0].label", "string"),
    ),
    ("missing pair", swap_text('label = "s"'), MissingKey("swaps[0].pair")),
    ("pair not array", swap_text('label = "s"\npair = "a"'), WrongType("swaps[0].pair", "array")),
    ("pair one item", swap_text('label = "s"\npair = ["a"]'), InvalidPair("swaps[0].pair")),
    (
        "pair three items",
        swap_text('label = "s"\npair = ["a", "b", "x"]'),
        InvalidPair("swaps[0].pair"),
    ),
    (
        "pair item not string",
        swap_text('label = "s"\npair = ["a", 2]'),
        WrongType("swaps[0].pair[1]", "string"),
    ),
    (
        "unknown control",
        swap_text('label = "s"\npair = ["a", "dpad_up"]'),
        UnknownControl("swaps[0].pair[1]", "dpad_up"),
    ),
    ("self swap", swap_text('label = "s"\npair = ["a", "a"]'), SelfSwap("swaps[0].pair")),
    (
        "stick with button",
        swap_text('label = "s"\npair = ["left_stick", "a"]'),
        InvalidPair("swaps[0].pair"),
    ),
    (
        "stick with trigger",
        swap_text('label = "s"\npair = ["lt", "right_stick"]'),
        InvalidPair("swaps[0].pair"),
    ),
    (
        "swap enabled not bool",
        swap_text('label = "s"\npair = ["a", "b"]\nenabled = "yes"'),
        WrongType("swaps[0].enabled", "boolean"),
    ),
    (
        "unknown swap key",
        swap_text('label = "s"\npair = ["a", "b"]\nkind = "button"'),
        UnknownKey("swaps[0].kind"),
    ),
    (
        "duplicate label",
        swap_text('label = "s"\npair = ["a", "b"]', 'label = "s"\npair = ["x", "y"]'),
        DuplicateLabel("swaps[1].label", "s"),
    ),
    (
        "enabled stick swap and enabled swap with r3",
        swap_text(
            'label = "s1"\npair = ["left_stick", "right_stick"]\nenabled = true',
            'label = "s2"\npair = ["r3", "a"]\nenabled = true',
        ),
        ActiveOverlap("swaps[1]", other="swaps[0]"),
    ),
    (
        "enabled swaps share a control",
        swap_text(
            'label = "s1"\npair = ["lb", "rb"]\nenabled = true',
            'label = "s2"\npair = ["a", "b"]\nenabled = true',
            'label = "s3"\npair = ["rt", "rb"]\nenabled = true',
        ),
        ActiveOverlap("swaps[2]", other="swaps[0]"),
    ),
]


def test_disabled_swaps_may_share_a_control() -> None:
    text = swap_text(
        'label = "s1"\npair = ["lb", "rb"]\nenabled = true',
        'label = "s2"\npair = ["rt", "rb"]',
    )
    assert isinstance(parse_profile(text), Profile)


@pytest.mark.parametrize(
    ("text", "expected"),
    [(text, expected) for _, text, expected in ERROR_CASES],
    ids=[case_id for case_id, _, _ in ERROR_CASES],
)
def test_reports_the_error_and_its_key_path(text: str, expected: ProfileError) -> None:
    assert parse_profile(text) == expected
