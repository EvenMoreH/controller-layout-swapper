from pathlib import Path

import pytest

from controller_layout_swapper.__main__ import (
    Options,
    main,
    parse_args,
    update_launcher,
    window_options,
)
from controller_layout_swapper.app import OpenedWindow
from controller_layout_swapper.launcher import LAUNCHER_FILE, desktop_entry
from controller_layout_swapper.profile_dir import ConfigDir
from controller_layout_swapper.windows import Font

from .fakes import RecordingNotifier

DEFAULTS = Options(profile=None, device=None, name=None, notify=True, list_devices=False)


@pytest.fixture(autouse=True)
def homes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


class TestParseArgs:
    def test_open_window_without_a_name(self) -> None:
        assert parse_args(["--open-window"]) == Options(
            profile=None, device=None, name=None, notify=True, list_devices=False, open_window=""
        )

    def test_open_window_with_a_name_and_options(self) -> None:
        options = parse_args(["--open-window", "Side screen", "--name", "8BitDo", "--no-notify"])
        assert (options.open_window, options.name, options.notify) == (
            "Side screen",
            "8BitDo",
            False,
        )

    def test_window_and_window_font(self) -> None:
        options = parse_args(["--window", "Side screen", "--window-font", "Noto Sans Mono,13"])
        assert options.window == OpenedWindow("Side screen", Font("Noto Sans Mono", 13))
        assert options.open_window is None

    @pytest.mark.parametrize(
        ("argv", "message"),
        [
            (
                ["--open-window", "--list-devices"],
                "--open-window cannot be used with --list-devices",
            ),
            (
                ["--open-window", "--remove-launcher"],
                "--open-window cannot be used with --remove-launcher",
            ),
            (
                ["--open-window", "A", "--window", "A", "--window-font", "Hack,13"],
                "--open-window cannot be used with --window",
            ),
            (
                ["--open-window", "--window-font", "Hack,13"],
                "--open-window cannot be used with --window-font",
            ),
            (["--window", "A"], "--window and --window-font must be given together"),
            (["--window-font", "Hack,13"], "--window and --window-font must be given together"),
            (
                ["--window", "A", "--window-font", "Hack"],
                "--window-font must be <family>,<size> with a size from 4 to 100",
            ),
            (
                ["--window", "A", "--window-font", "Hack,3"],
                "--window-font must be <family>,<size> with a size from 4 to 100",
            ),
        ],
    )
    def test_errors(
        self, argv: list[str], message: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as raised:
            parse_args(argv)
        assert raised.value.code == 2
        assert message in capsys.readouterr().err

    def test_help_lists_open_window_only(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit):
            parse_args(["--help"])
        out = capsys.readouterr().out
        assert "--open-window [NAME]" in out
        assert "--window " not in out
        assert "--window-font" not in out


def test_window_options_pass_the_tool_options_on() -> None:
    assert window_options(DEFAULTS) == []
    options = Options(
        profile=Path("/p/a.toml"),
        device="/dev/input/event5",
        name=None,
        notify=False,
        list_devices=False,
    )
    assert window_options(options) == [
        "--profile",
        "/p/a.toml",
        "--device",
        "/dev/input/event5",
        "--no-notify",
    ]
    assert window_options(Options(None, None, "8BitDo", notify=True, list_devices=False)) == [
        "--name",
        "8BitDo",
    ]


def test_main_open_window_without_konsole_exits_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    assert main(["--open-window", "--no-notify"]) == 1


def test_update_launcher_with_konsole_writes_the_konsole_entry(tmp_path: Path) -> None:
    directory = ConfigDir(tmp_path / "config" / "controller-layout-swapper")
    env = {"XDG_DATA_HOME": str(tmp_path / "data")}
    update_launcher(directory, env, "/opt/tool/bin/python", RecordingNotifier(), konsole=True)
    entry = tmp_path / "data" / "applications" / LAUNCHER_FILE
    assert entry.read_text(encoding="utf-8") == desktop_entry(Path("/opt/tool/bin/python"), ())
