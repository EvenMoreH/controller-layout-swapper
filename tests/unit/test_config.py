from pathlib import Path

import pytest

from controller_layout_swapper.config import (
    LoadError,
    ProfileInvalid,
    ProfileNotFound,
    ProfileUnreadable,
    SwapsChanged,
    describe_load_error,
    describe_profile_error,
    describe_save_error,
    load_profile,
    save_state,
)
from controller_layout_swapper.controls import Button
from controller_layout_swapper.profile import (
    DEFAULT_BOOSTER,
    ActiveOverlap,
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
    TomlSyntaxError,
    UnknownControl,
    UnknownKey,
    WrongType,
)
from controller_layout_swapper.profile_edit import ProfileState, SwapState, with_state


class TestLoadProfile:
    def test_returns_the_parsed_profile_of_an_existing_file(self, tmp_path: Path) -> None:
        path = tmp_path / "profile.toml"
        path.write_text('name = "Mine"\nswaps = []\n', encoding="utf-8")
        result = load_profile(path)
        assert isinstance(result, Profile)
        assert result.name == "Mine"

    def test_reports_a_missing_file(self, tmp_path: Path) -> None:
        path = tmp_path / "missing.toml"
        assert load_profile(path) == ProfileNotFound(path)
        assert not path.exists()

    def test_reports_a_path_that_cannot_be_read(self, tmp_path: Path) -> None:
        assert load_profile(tmp_path) == ProfileUnreadable(tmp_path, "Is a directory")

    def test_reports_a_parse_error(self, tmp_path: Path) -> None:
        path = tmp_path / "profile.toml"
        path.write_text("swaps = []\n", encoding="utf-8")
        assert load_profile(path) == ProfileInvalid(path, MissingKey("name"))


SPEED = SpeedSettings(enabled=True, left=StickSpeed(0.35, 0.3), right=StickSpeed(0.25, 0.35))
STATE = ProfileState(on_load=True, base=(), swaps=(), speed=SPEED, booster=DEFAULT_BOOSTER)
PROFILE_TEXT = 'name = "Mine"   # comment\nswaps = []\n\n[speed.left_stick]\nfactor = 1.0 # left\n'


def profile_file(directory: Path, text: str = PROFILE_TEXT) -> Path:
    path = directory / "profile.toml"
    path.write_text(text, encoding="utf-8")
    return path


def edited_text(text: str = PROFILE_TEXT) -> str:
    result = with_state(text, STATE)
    assert isinstance(result, str)
    return result


class TestSaveState:
    def test_writes_the_speed_into_the_file(self, tmp_path: Path) -> None:
        path = profile_file(tmp_path)
        assert save_state(path, STATE) is None
        assert path.read_text(encoding="utf-8") == edited_text()
        assert "# left" in path.read_text(encoding="utf-8")
        assert [entry.name for entry in tmp_path.iterdir()] == ["profile.toml"]

    def test_keeps_the_file_mode(self, tmp_path: Path) -> None:
        path = profile_file(tmp_path)
        path.chmod(0o640)
        assert save_state(path, STATE) is None
        assert path.stat().st_mode & 0o777 == 0o640

    def test_keeps_a_symbolic_link_and_writes_its_target(self, tmp_path: Path) -> None:
        dotfiles = tmp_path / "dotfiles"
        dotfiles.mkdir()
        target = profile_file(dotfiles)
        link = tmp_path / "link.toml"
        link.symlink_to(target)
        assert save_state(link, STATE) is None
        assert link.is_symlink()
        assert target.read_text(encoding="utf-8") == edited_text()
        assert sorted(entry.name for entry in target.parent.iterdir()) == ["profile.toml"]

    def test_reports_a_missing_file(self, tmp_path: Path) -> None:
        path = tmp_path / "missing.toml"
        assert save_state(path, STATE) == ProfileNotFound(path)
        assert not path.exists()

    def test_reports_invalid_content_and_keeps_the_file(self, tmp_path: Path) -> None:
        path = profile_file(tmp_path, "swaps = []\n# note\n")
        assert save_state(path, STATE) == ProfileInvalid(path, MissingKey("name"))
        assert path.read_text(encoding="utf-8") == "swaps = []\n# note\n"

    def test_reports_changed_swaps_and_keeps_the_file(self, tmp_path: Path) -> None:
        text = 'name = "Mine"\n\n[[swaps]]\nlabel = "Bumpers"\npair = ["lb", "rb"]\n'
        path = profile_file(tmp_path, text)
        assert save_state(path, STATE) == SwapsChanged(path)
        assert path.read_text(encoding="utf-8") == text

    def test_writes_master_and_swap_toggles(self, tmp_path: Path) -> None:
        text = 'name = "Mine"\nenabled = true # on\n\n[[swaps]]\nlabel = "Bumpers"\npair = ["lb", "rb"]\n'
        path = profile_file(tmp_path, text)
        bumpers = SwapState("Bumpers", ButtonSwap(Button.LB, Button.RB), enabled=True, origin=0)
        state = ProfileState(
            on_load=False, base=("Bumpers",), swaps=(bumpers,), speed=SPEED, booster=DEFAULT_BOOSTER
        )
        assert save_state(path, state) is None
        profile = load_profile(path)
        assert isinstance(profile, Profile)
        assert not profile.enabled
        assert [entry.enabled for entry in profile.swaps] == [True]
        assert profile.speed == SPEED
        assert "enabled = false # on\n" in path.read_text(encoding="utf-8")

    def test_reports_a_file_that_is_not_utf8(self, tmp_path: Path) -> None:
        path = tmp_path / "profile.toml"
        path.write_bytes(b"name = '\xff'\n")
        assert save_state(path, STATE) == ProfileUnreadable(path, "not UTF-8 text")
        assert path.read_bytes() == b"name = '\xff'\n"

    def test_reports_a_file_that_cannot_be_read(self, tmp_path: Path) -> None:
        path = profile_file(tmp_path)
        path.chmod(0o200)
        assert save_state(path, STATE) == ProfileUnreadable(path, "Permission denied")
        path.chmod(0o600)
        assert path.read_text(encoding="utf-8") == PROFILE_TEXT

    def test_reports_a_directory_that_cannot_be_written(self, tmp_path: Path) -> None:
        directory = tmp_path / "profiles"
        directory.mkdir()
        path = profile_file(directory)
        directory.chmod(0o500)
        try:
            assert save_state(path, STATE) == ProfileUnreadable(path, "Permission denied")
        finally:
            directory.chmod(0o700)
        assert path.read_text(encoding="utf-8") == PROFILE_TEXT
        assert [entry.name for entry in directory.iterdir()] == ["profile.toml"]


PROFILE_ERROR_MESSAGES: list[tuple[ProfileError, str]] = [
    (
        TomlSyntaxError("Invalid value (at line 2, column 9)"),
        "invalid TOML: Invalid value (at line 2, column 9)",
    ),
    (MissingKey("swaps[0].label"), "swaps[0].label: required key is missing"),
    (UnknownKey("colour"), "colour: unknown key"),
    (WrongType("chord.hold_ms", "integer"), "chord.hold_ms: expected integer"),
    (
        UnknownControl("swaps[1].pair[0]", "dpad_up"),
        (
            "swaps[1].pair[0]: unknown control 'dpad_up'; controls: a, b, x, y, lb, rb, back,"
            " start, guide, l3, r3, lt, rt, left_stick, right_stick"
        ),
    ),
    (
        InvalidPair("swaps[0].pair"),
        "swaps[0].pair: a pair is two buttons, two triggers, the two sticks, or a trigger and a button",
    ),
    (SelfSwap("swaps[0].pair"), "swaps[0].pair: both controls are the same"),
    (
        DuplicateLabel("swaps[2].label", "LT / RB"),
        "swaps[2].label: label 'LT / RB' is used by another swap",
    ),
    (OutOfRange("chord.hold_ms"), "chord.hold_ms: must be 200 to 5000"),
    (OutOfRange("trigger.press"), "trigger.press: must be greater than 0 and at most 1"),
    (OutOfRange("trigger.release"), "trigger.release: must be greater than 0 and less than press"),
    (OutOfRange("swaps"), "swaps: at most 9 swaps"),
    (OutOfRange("speed.left_stick.factor"), "speed.left_stick.factor: must be 0.1 to 2"),
    (OutOfRange("speed.right_stick.factor"), "speed.right_stick.factor: must be 0.1 to 2"),
    (OutOfRange("booster.lt.full_at"), "booster.lt.full_at: must be 0.1 to 1"),
    (OutOfRange("booster.rt.full_at"), "booster.rt.full_at: must be 0.1 to 1"),
    (OutOfRange("swaps[0].threshold"), "swaps[0].threshold: must be 0.05 to 0.95"),
    (OutOfRange("swaps[8].threshold"), "swaps[8].threshold: must be 0.05 to 0.95"),
    (MixedSwap("swaps[2]"), "swaps[2]: a swap has either pair or as_button"),
    (
        WrongType("swaps[0].as_button", '"lt" or "rt"'),
        'swaps[0].as_button: expected "lt" or "rt"',
    ),
    (
        OutOfRange("speed.left_stick.deadzone"),
        "speed.left_stick.deadzone: must be at least 0 and less than 1",
    ),
    (
        OutOfRange("speed.right_stick.deadzone"),
        "speed.right_stick.deadzone: must be at least 0 and less than 1",
    ),
    (
        ActiveOverlap("swaps[2]", other="swaps[0]"),
        "swaps[2]: shares a control with enabled swap swaps[0]; only one of them can be enabled",
    ),
]


@pytest.mark.parametrize(("error", "message"), PROFILE_ERROR_MESSAGES)
def test_describe_profile_error(error: ProfileError, message: str) -> None:
    assert describe_profile_error(error) == message


LOAD_ERROR_MESSAGES: list[tuple[LoadError, str]] = [
    (ProfileNotFound(Path("/p/x.toml")), "/p/x.toml: file not found"),
    (ProfileUnreadable(Path("/p/x.toml"), "Permission denied"), "/p/x.toml: Permission denied"),
    (
        ProfileInvalid(Path("/p/x.toml"), UnknownKey("colour")),
        "/p/x.toml: colour: unknown key",
    ),
]


@pytest.mark.parametrize(("error", "message"), LOAD_ERROR_MESSAGES)
def test_describe_load_error(error: LoadError, message: str) -> None:
    assert describe_load_error(error) == message


@pytest.mark.parametrize(("error", "message"), LOAD_ERROR_MESSAGES)
def test_describe_save_error_describes_load_errors(error: LoadError, message: str) -> None:
    assert describe_save_error(error) == message


def test_describe_save_error_describes_changed_swaps() -> None:
    assert (
        describe_save_error(SwapsChanged(Path("/p/profile.toml")))
        == "/p/profile.toml: swaps differ from the loaded profile"
    )
