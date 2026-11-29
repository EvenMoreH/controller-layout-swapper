import tomllib

import pytest

from controller_layout_swapper.controls import Button, Stick, Trigger
from controller_layout_swapper.profile import (
    DEFAULT_BOOSTER,
    DEFAULT_PROFILE_TEXT,
    DEFAULT_SPEED,
    DEFAULT_THRESHOLD,
    ActiveOverlap,
    BoosterSettings,
    ButtonMode,
    ButtonSwap,
    DuplicateLabel,
    InvalidPair,
    MissingKey,
    MixedSwap,
    OutOfRange,
    Profile,
    ProfileError,
    SelfSwap,
    SpeedSettings,
    StickSpeed,
    StickSwap,
    SwapEntry,
    TomlSyntaxError,
    TriggerAsButton,
    TriggerButtonSwap,
    TriggerSwap,
    TriggerThresholds,
    UnknownControl,
    UnknownKey,
    WrongType,
    full_at,
    parse_profile,
    stick_speed,
    swap_controls,
    valid_full_at,
    valid_stick_speed,
    valid_threshold,
    with_full_at,
    with_stick_speed,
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
    (
        "pair and as_button",
        swap_text('label = "s"\npair = ["a", "b"]\nas_button = "rt"'),
        MixedSwap("swaps[0]"),
    ),
    (
        "threshold with pair",
        swap_text('label = "s"\npair = ["a", "b"]\nthreshold = 0.2'),
        UnknownKey("swaps[0].threshold"),
    ),
    (
        "as_button a button",
        swap_text('label = "s"\nas_button = "rb"'),
        WrongType("swaps[0].as_button", '"lt" or "rt"'),
    ),
    (
        "as_button not string",
        swap_text('label = "s"\nas_button = 1'),
        WrongType("swaps[0].as_button", '"lt" or "rt"'),
    ),
    (
        "threshold not number",
        swap_text('label = "s"\nas_button = "rt"\nthreshold = "low"'),
        WrongType("swaps[0].threshold", "number"),
    ),
    (
        "threshold zero",
        swap_text('label = "s"\nas_button = "rt"\nthreshold = 0.0'),
        OutOfRange("swaps[0].threshold"),
    ),
    (
        "threshold one",
        swap_text(
            'label = "s"\npair = ["a", "b"]', 'label = "t"\nas_button = "lt"\nthreshold = 1.0'
        ),
        OutOfRange("swaps[1].threshold"),
    ),
    (
        "threshold below the minimum",
        swap_text('label = "s"\nas_button = "rt"\nthreshold = 0.04'),
        OutOfRange("swaps[0].threshold"),
    ),
    (
        "unknown key in an as_button swap",
        swap_text('label = "s"\nas_button = "rt"\nfull_at = 0.5'),
        UnknownKey("swaps[0].full_at"),
    ),
    (
        "two enabled entries of one trigger",
        swap_text(
            'label = "s1"\nas_button = "rt"\nenabled = true',
            'label = "s2"\nas_button = "rt"\nthreshold = 0.5\nenabled = true',
        ),
        ActiveOverlap("swaps[1]", other="swaps[0]"),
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


BASE = 'name = "P"\nswaps = []\n'


class TestTriggerAsButton:
    def test_reads_entries_for_lt_and_rt_with_the_default_threshold(self) -> None:
        text = swap_text(
            'label = "RT button"\nas_button = "rt"\nthreshold = 0.25\nenabled = true',
            'label = "LT button"\nas_button = "lt"',
        )
        profile = parse_profile(text)
        assert isinstance(profile, Profile)
        assert profile.swaps == (
            SwapEntry("RT button", TriggerAsButton(Trigger.RT, 0.25), enabled=True),
            SwapEntry("LT button", TriggerAsButton(Trigger.LT, DEFAULT_THRESHOLD), enabled=False),
        )
        assert DEFAULT_THRESHOLD == 0.1

    @pytest.mark.parametrize("threshold", [0.05, 0.95])
    def test_accepts_the_range_limits(self, threshold: float) -> None:
        profile = parse_profile(
            swap_text(f'label = "s"\nas_button = "rt"\nthreshold = {threshold}')
        )
        assert isinstance(profile, Profile)
        assert profile.swaps[0].swap == TriggerAsButton(Trigger.RT, threshold)

    def test_reads_an_inline_table(self) -> None:
        profile = parse_profile('name = "P"\nswaps = [{ label = "s", as_button = "lt" }]')
        assert isinstance(profile, Profile)
        assert profile.swaps[0].swap == TriggerAsButton(Trigger.LT, 0.1)

    @pytest.mark.parametrize("pair", ['["lt", "rt"]', '["lb", "rt"]', '["rt", "rb"]'])
    def test_an_enabled_entry_combines_with_an_enabled_pair_of_its_trigger(self, pair: str) -> None:
        text = swap_text(
            'label = "s1"\nas_button = "rt"\nenabled = true',
            f'label = "s2"\npair = {pair}\nenabled = true',
        )
        assert isinstance(parse_profile(text), Profile)

    def test_enabled_entries_of_both_triggers_parse(self) -> None:
        text = swap_text(
            'label = "s1"\nas_button = "rt"\nenabled = true',
            'label = "s2"\nas_button = "lt"\nenabled = true',
        )
        assert isinstance(parse_profile(text), Profile)

    def test_an_entry_covers_only_the_button_mode_of_its_trigger(self) -> None:
        assert swap_controls(TriggerAsButton(Trigger.RT, 0.1)) == {ButtonMode(Trigger.RT)}
        assert swap_controls(TriggerAsButton(Trigger.LT, 0.5)) == {ButtonMode(Trigger.LT)}


@pytest.mark.parametrize(
    ("value", "valid"), [(0.05, True), (0.95, True), (0.5, True), (0.04, False), (0.96, False)]
)
def test_valid_threshold(value: float, valid: bool) -> None:
    assert valid_threshold(value) is valid


def speed_of(text: str) -> SpeedSettings:
    profile = parse_profile(BASE + text)
    assert isinstance(profile, Profile)
    return profile.speed


class TestSpeedSection:
    def test_reads_the_toggle_and_both_sticks(self) -> None:
        text = """
[speed]
enabled = true

[speed.left_stick]
factor = 1.2
deadzone = 0.0

[speed.right_stick]
factor = 0.6
deadzone = 0.25
"""
        assert speed_of(text) == SpeedSettings(
            enabled=True, left=StickSpeed(1.2, 0.0), right=StickSpeed(0.6, 0.25)
        )

    def test_without_the_section_speed_is_off_and_neutral(self) -> None:
        assert (
            speed_of("")
            == DEFAULT_SPEED
            == SpeedSettings(enabled=False, left=StickSpeed(1.0, 0.0), right=StickSpeed(1.0, 0.0))
        )

    def test_applies_defaults_for_missing_keys(self) -> None:
        assert speed_of("[speed.right_stick]\nfactor = 0.5\n") == SpeedSettings(
            enabled=False, left=StickSpeed(1.0, 0.0), right=StickSpeed(0.5, 0.0)
        )
        assert speed_of("[speed]\nenabled = true\n") == SpeedSettings(
            enabled=True, left=StickSpeed(1.0, 0.0), right=StickSpeed(1.0, 0.0)
        )

    def test_accepts_integer_values_and_the_range_limits(self) -> None:
        text = "[speed.left_stick]\nfactor = 2\ndeadzone = 0\n[speed.right_stick]\nfactor = 0.1\n"
        assert speed_of(text) == SpeedSettings(
            enabled=False, left=StickSpeed(2.0, 0.0), right=StickSpeed(0.1, 0.0)
        )

    def test_accepts_a_dead_zone_larger_than_the_factor(self) -> None:
        assert speed_of("[speed.left_stick]\nfactor = 0.3\ndeadzone = 0.35\n").left == (
            StickSpeed(0.3, 0.35)
        )

    def test_default_profile_text_has_the_speed_section_off(self) -> None:
        assert tomllib.loads(DEFAULT_PROFILE_TEXT)["speed"] == {
            "enabled": False,
            "left_stick": {"factor": 1.0, "deadzone": 0.0},
            "right_stick": {"factor": 1.0, "deadzone": 0.0},
        }


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("speed = 3\n", WrongType("speed", "table")),
        ("[speed]\nenabled = 1\n", WrongType("speed.enabled", "boolean")),
        ("[speed]\nfast = true\n", UnknownKey("speed.fast")),
        ("[speed]\nleft_stick = 1\n", WrongType("speed.left_stick", "table")),
        ("[speed.left_stick]\nspeed = 1\n", UnknownKey("speed.left_stick.speed")),
        ('[speed.left_stick]\nfactor = "x"\n', WrongType("speed.left_stick.factor", "number")),
        ("[speed.left_stick]\nfactor = true\n", WrongType("speed.left_stick.factor", "number")),
        (
            "[speed.right_stick]\ndeadzone = false\n",
            WrongType("speed.right_stick.deadzone", "number"),
        ),
        ("[speed.left_stick]\nfactor = 0.05\n", OutOfRange("speed.left_stick.factor")),
        ("[speed.right_stick]\nfactor = 2.5\n", OutOfRange("speed.right_stick.factor")),
        ("[speed.right_stick]\ndeadzone = -0.1\n", OutOfRange("speed.right_stick.deadzone")),
        ("[speed.right_stick]\ndeadzone = 1.0\n", OutOfRange("speed.right_stick.deadzone")),
        (
            "[speed.left_stick]\nfactor = 1.5\ndeadzone = 1.0\n",
            OutOfRange("speed.left_stick.deadzone"),
        ),
    ],
)
def test_reports_speed_errors_with_their_key_path(text: str, expected: ProfileError) -> None:
    assert parse_profile(BASE + text) == expected


@pytest.mark.parametrize(
    ("speed", "valid"),
    [
        (StickSpeed(0.1, 0.0), True),
        (StickSpeed(2.0, 0.99), True),
        (StickSpeed(0.6, 0.59), True),
        (StickSpeed(0.6, 0.6), True),
        (StickSpeed(0.3, 0.9), True),
        (StickSpeed(0.09, 0.0), False),
        (StickSpeed(2.01, 0.0), False),
        (StickSpeed(1.5, 1.0), False),
        (StickSpeed(1.0, -0.01), False),
    ],
)
def test_valid_stick_speed(speed: StickSpeed, valid: bool) -> None:
    assert valid_stick_speed(speed) is valid


def test_stick_speed_and_with_stick_speed_address_one_stick() -> None:
    settings = SpeedSettings(enabled=True, left=StickSpeed(1.0, 0.0), right=StickSpeed(0.6, 0.25))
    assert stick_speed(settings, Stick.LEFT) == StickSpeed(1.0, 0.0)
    assert stick_speed(settings, Stick.RIGHT) == StickSpeed(0.6, 0.25)
    assert with_stick_speed(settings, Stick.RIGHT, StickSpeed(0.7, 0.25)) == SpeedSettings(
        enabled=True, left=StickSpeed(1.0, 0.0), right=StickSpeed(0.7, 0.25)
    )
    assert with_stick_speed(settings, Stick.LEFT, StickSpeed(0.9, 0.0)) == SpeedSettings(
        enabled=True, left=StickSpeed(0.9, 0.0), right=StickSpeed(0.6, 0.25)
    )


def booster_of(text: str) -> BoosterSettings:
    profile = parse_profile(BASE + text)
    assert isinstance(profile, Profile)
    return profile.booster


class TestBoosterSection:
    def test_reads_the_toggle_and_both_triggers(self) -> None:
        text = "[booster]\nenabled = true\n\n[booster.lt]\nfull_at = 0.8\n\n[booster.rt]\nfull_at = 0.5\n"
        assert booster_of(text) == BoosterSettings(enabled=True, lt=0.8, rt=0.5)

    def test_reads_dotted_keys_and_inline_tables(self) -> None:
        assert booster_of("booster.rt.full_at = 0.4\n") == BoosterSettings(False, lt=1.0, rt=0.4)
        assert booster_of("booster = { enabled = true, lt = { full_at = 0.3 } }\n") == (
            BoosterSettings(True, lt=0.3, rt=1.0)
        )

    def test_without_the_section_the_booster_is_off_with_full_at_1(self) -> None:
        assert booster_of("") == DEFAULT_BOOSTER == BoosterSettings(False, lt=1.0, rt=1.0)

    def test_applies_defaults_for_missing_keys(self) -> None:
        assert booster_of("[booster]\nenabled = true\n") == BoosterSettings(True, lt=1.0, rt=1.0)
        assert booster_of("[booster.lt]\n") == DEFAULT_BOOSTER

    def test_accepts_integer_values_and_the_range_limits(self) -> None:
        text = "[booster.lt]\nfull_at = 1\n[booster.rt]\nfull_at = 0.1\n"
        assert booster_of(text) == BoosterSettings(False, lt=1.0, rt=0.1)

    def test_default_profile_text_has_the_booster_section_off(self) -> None:
        assert tomllib.loads(DEFAULT_PROFILE_TEXT)["booster"] == {
            "enabled": False,
            "lt": {"full_at": 1.0},
            "rt": {"full_at": 1.0},
        }
        profile = parse_profile(DEFAULT_PROFILE_TEXT)
        assert isinstance(profile, Profile)
        assert profile.booster == DEFAULT_BOOSTER


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("booster = 3\n", WrongType("booster", "table")),
        ("[booster]\nenabled = 1\n", WrongType("booster.enabled", "boolean")),
        ("[booster]\nfast = true\n", UnknownKey("booster.fast")),
        ("[booster]\nlt = 0.5\n", WrongType("booster.lt", "table")),
        ("[booster.lt]\nfactor = 0.5\n", UnknownKey("booster.lt.factor")),
        ('[booster.rt]\nfull_at = "x"\n', WrongType("booster.rt.full_at", "number")),
        ("[booster.rt]\nfull_at = true\n", WrongType("booster.rt.full_at", "number")),
        ("[booster.lt]\nfull_at = 0.05\n", OutOfRange("booster.lt.full_at")),
        ("[booster.rt]\nfull_at = 1.05\n", OutOfRange("booster.rt.full_at")),
        ("[booster.rt]\nfull_at = 0\n", OutOfRange("booster.rt.full_at")),
    ],
)
def test_reports_booster_errors_with_their_key_path(text: str, expected: ProfileError) -> None:
    assert parse_profile(BASE + text) == expected


@pytest.mark.parametrize(
    ("value", "valid"),
    [(0.1, True), (0.5, True), (1.0, True), (0.09, False), (1.01, False), (0.0, False)],
)
def test_valid_full_at(value: float, valid: bool) -> None:
    assert valid_full_at(value) is valid


def test_full_at_and_with_full_at_address_one_trigger() -> None:
    settings = BoosterSettings(enabled=True, lt=1.0, rt=0.5)
    assert full_at(settings, Trigger.LT) == 1.0
    assert full_at(settings, Trigger.RT) == 0.5
    assert with_full_at(settings, Trigger.RT, 0.55) == BoosterSettings(True, lt=1.0, rt=0.55)
    assert with_full_at(settings, Trigger.LT, 0.9) == BoosterSettings(True, lt=0.9, rt=0.5)
