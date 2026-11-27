from pathlib import Path

import pytest

from controller_layout_swapper.__main__ import Options, main, parse_args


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
