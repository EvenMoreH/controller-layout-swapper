from pathlib import Path

import pytest

from controller_layout_swapper.__main__ import Options, main, parse_args, start_profile
from controller_layout_swapper.app import Loaded, NoProfile
from controller_layout_swapper.profile import DEFAULT_PROFILE_TEXT, Profile, parse_profile
from controller_layout_swapper.profile_dir import ConfigDir, read_default


@pytest.fixture(autouse=True)
def config_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))


def test_parse_args_defaults() -> None:
    assert parse_args([]) == Options(
        profile=None, device=None, name=None, notify=True, list_devices=False
    )


def test_parse_args_reads_every_option() -> None:
    argv = ["--profile", "/p/x.toml", "--device", "/dev/input/event5", "--no-notify"]
    assert parse_args(argv) == Options(
        profile=Path("/p/x.toml"),
        device="/dev/input/event5",
        name=None,
        notify=False,
        list_devices=False,
    )


def test_parse_args_reads_name_and_list_devices() -> None:
    assert parse_args(["--list-devices", "--name", "8BitDo"]) == Options(
        profile=None, device=None, name="8BitDo", notify=True, list_devices=True
    )


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (
            ["--device", "/dev/input/event5", "--name", "pad"],
            "argument --name: not allowed with argument --device",
        ),
        (
            ["--device", "/dev/input/event5", "--list-devices"],
            "--list-devices cannot be used with --device",
        ),
        (["--name", ""], "--name must not be empty"),
    ],
)
def test_parse_args_exits_2_on_conflicting_or_empty_options(
    argv: list[str], message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as raised:
        parse_args(argv)
    assert raised.value.code == 2
    assert message in capsys.readouterr().err


def test_parse_args_exits_2_on_an_unknown_option(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        parse_args(["--colour"])
    assert raised.value.code == 2
    assert "unrecognized arguments: --colour" in capsys.readouterr().err


def test_main_exits_2_and_prints_the_message_for_an_invalid_profile(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "profile.toml"
    path.write_text('name = "P"\nswaps = []\n[chord]\nhold_ms = 50\n', encoding="utf-8")
    assert main(["--profile", str(path), "--no-notify"]) == 2
    assert capsys.readouterr().err == f"{path}: chord.hold_ms: must be 200 to 5000\n"


def test_main_exits_2_for_a_missing_profile_given_on_the_command_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "missing.toml"
    assert main(["--profile", str(path)]) == 2
    assert capsys.readouterr().err == f"{path}: file not found\n"
    assert not path.exists()


def test_list_devices_without_a_match_prints_no_controllers_and_does_not_load_the_profile(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "missing.toml"
    argv = ["--list-devices", "--name", "no-such-pad-7f3c2a", "--profile", str(missing)]
    assert main(argv) == 0
    assert capsys.readouterr() == ("No controllers found\n", "")


PROFILE_A = 'name = "A"\nenabled = false\nswaps = []\n'


def parsed(text: str) -> Profile:
    profile = parse_profile(text)
    assert isinstance(profile, Profile)
    return profile


class TestStartProfile:
    def test_an_empty_directory_gets_the_default_profile_and_starts_in_it(
        self, tmp_path: Path
    ) -> None:
        directory = ConfigDir(tmp_path / "c")
        path = directory.profiles / "one-hand-right.toml"
        assert start_profile(None, directory) == Loaded(path, parsed(DEFAULT_PROFILE_TEXT))
        assert read_default(directory) == path

    def test_the_earlier_profile_file_becomes_the_default_profile(self, tmp_path: Path) -> None:
        directory = ConfigDir(tmp_path / "c")
        directory.root.mkdir()
        (directory.root / "profile.toml").write_text(PROFILE_A, encoding="utf-8")
        path = directory.profiles / "profile.toml"
        assert start_profile(None, directory) == Loaded(path, parsed(PROFILE_A))

    def test_the_default_profile_of_the_settings_is_loaded(self, tmp_path: Path) -> None:
        directory = ConfigDir(tmp_path / "c")
        directory.profiles.mkdir(parents=True)
        (directory.profiles / "a.toml").write_text(PROFILE_A, encoding="utf-8")
        (directory.profiles / "b.toml").write_text('name = "B"\nswaps = []\n', encoding="utf-8")
        directory.settings.write_text('default_profile = "a.toml"\n', encoding="utf-8")
        start = start_profile(None, directory)
        assert start == Loaded(directory.profiles / "a.toml", parsed(PROFILE_A))

    def test_without_a_default_the_tool_starts_without_a_profile(self, tmp_path: Path) -> None:
        directory = ConfigDir(tmp_path / "c")
        directory.profiles.mkdir(parents=True)
        (directory.profiles / "a.toml").write_text(PROFILE_A, encoding="utf-8")
        assert start_profile(None, directory) == NoProfile("Default profile not set")
        assert not directory.settings.exists()

    def test_a_missing_or_broken_default_starts_without_a_profile(self, tmp_path: Path) -> None:
        directory = ConfigDir(tmp_path / "c")
        directory.profiles.mkdir(parents=True)
        broken = directory.profiles / "a.toml"
        broken.write_text("swaps = []\n", encoding="utf-8")
        directory.settings.write_text('default_profile = "gone.toml"\n', encoding="utf-8")
        gone = directory.profiles / "gone.toml"
        assert start_profile(None, directory) == NoProfile(f"{gone}: file not found")
        directory.settings.write_text('default_profile = "a.toml"\n', encoding="utf-8")
        assert start_profile(None, directory) == NoProfile(
            f"{broken}: name: required key is missing"
        )

    @pytest.mark.parametrize("with_profiles", [True, False])
    def test_an_invalid_settings_file_starts_without_a_profile(
        self, tmp_path: Path, *, with_profiles: bool
    ) -> None:
        directory = ConfigDir(tmp_path / "c")
        directory.profiles.mkdir(parents=True)
        if with_profiles:
            (directory.profiles / "a.toml").write_text(PROFILE_A, encoding="utf-8")
        directory.settings.write_text("default_profile = 3\n", encoding="utf-8")
        assert start_profile(None, directory) == NoProfile(
            f"{directory.settings}: default_profile: expected string"
        )

    def test_a_preparation_error_ends_the_start(self, tmp_path: Path) -> None:
        directory = ConfigDir(tmp_path / "c")
        directory.root.write_text("", encoding="utf-8")
        assert start_profile(None, directory) == f"{directory.profiles}: Not a directory"

    def test_a_profile_option_is_loaded_without_preparing_the_directory(
        self, tmp_path: Path
    ) -> None:
        directory = ConfigDir(tmp_path / "c")
        path = tmp_path / "mine.toml"
        path.write_text(PROFILE_A, encoding="utf-8")
        assert start_profile(path, directory) == Loaded(path, parsed(PROFILE_A))
        assert not directory.root.exists()

    def test_a_profile_option_load_error_ends_the_start(self, tmp_path: Path) -> None:
        path = tmp_path / "missing.toml"
        assert start_profile(path, ConfigDir(tmp_path / "c")) == f"{path}: file not found"


def test_main_exits_2_and_prints_the_message_for_a_preparation_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "config" / "controller-layout-swapper"
    root.parent.mkdir()
    root.write_text("", encoding="utf-8")
    assert main(["--no-notify"]) == 2
    assert capsys.readouterr().err == f"{root / 'profiles'}: Not a directory\n"
