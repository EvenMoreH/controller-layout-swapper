from collections.abc import Callable, Mapping
from pathlib import Path
from typing import NoReturn

import pytest

from controller_layout_swapper.konsole import (
    FileWindowStore,
    default_font,
    konsole_state_dir,
    open_window,
)
from controller_layout_swapper.profile_dir import ConfigDir, TooManyWindows, read_windows
from controller_layout_swapper.windows import FALLBACK_FONT, Font, WindowPreset, WindowPresets

from .fakes import RecordingNotifier

PYTHON = "/venv/bin/python"
KONSOLE_PATH = "/usr/bin/konsole"
SETTINGS = (
    'default_window = "Desk"\n\n'
    '[windows."Side screen"]\nfont = "Hack"\nfont_size = 13\ncolumns = 93\nrows = 27\n\n'
    "[windows.Desk]\nfont_size = 11\ncolumns = 120\nrows = 40\n"
)
SIDE = WindowPreset("Side screen", "Hack", 13, 93, 27)


class Executed(Exception):
    pass


class FakeExec:
    def __init__(self, notifier: RecordingNotifier, error: OSError | None = None) -> None:
        self.notifier = notifier
        self.error = error
        self.calls: list[tuple[str, list[str], dict[str, str]]] = []
        self.closed_before: list[int] = []

    def __call__(self, file: str, args: list[str], env: Mapping[str, str]) -> NoReturn:
        self.calls.append((file, args, dict(env)))
        self.closed_before.append(self.notifier.closed)
        if self.error is not None:
            raise self.error
        raise Executed


def found(name: str) -> str | None:
    return KONSOLE_PATH if name == "konsole" else None


def missing(name: str) -> str | None:
    return None


def home_env(tmp_path: Path) -> dict[str, str]:
    return {"HOME": str(tmp_path / "home"), "LANG": "pl_PL.UTF-8"}


def directory_of(env: Mapping[str, str]) -> ConfigDir:
    directory = ConfigDir(Path(env["HOME"]) / ".config" / "controller-layout-swapper")
    directory.root.mkdir(parents=True, exist_ok=True)
    return directory


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def tool_tail(name: str, font: str, *options: str) -> list[str]:
    return [
        PYTHON,
        "-m",
        "controller_layout_swapper",
        "--window",
        name,
        "--window-font",
        font,
        *options,
    ]


class TestStateDir:
    def test_under_xdg_state_home(self) -> None:
        assert konsole_state_dir({"XDG_STATE_HOME": "/state", "HOME": "/home/u"}) == Path(
            "/state/controller-layout-swapper/konsole"
        )

    def test_under_home(self) -> None:
        assert konsole_state_dir({"HOME": "/home/u"}) == Path(
            "/home/u/.local/state/controller-layout-swapper/konsole"
        )


class TestDefaultFont:
    def test_the_font_of_the_default_konsole_profile(self, tmp_path: Path) -> None:
        env = home_env(tmp_path)
        home = Path(env["HOME"])
        write(home / ".config" / "konsolerc", "[Desktop Entry]\nDefaultProfile=Side.profile\n")
        write(
            home / ".local" / "share" / "konsole" / "Side.profile",
            "[Appearance]\nColorScheme=Breeze\nFont=Noto Sans Mono,12,-1,5,400,0,0,0,0,0\n",
        )
        write(home / ".config" / "kdeglobals", "[General]\nfixed=Hack,11\n")
        assert default_font(env) == Font("Noto Sans Mono", 12)

    def test_xdg_directories(self, tmp_path: Path) -> None:
        env = {
            "HOME": str(tmp_path / "home"),
            "XDG_CONFIG_HOME": str(tmp_path / "cfg"),
            "XDG_DATA_HOME": str(tmp_path / "data"),
        }
        write(tmp_path / "cfg" / "konsolerc", "[Desktop Entry]\nDefaultProfile=Side.profile\n")
        write(tmp_path / "data" / "konsole" / "Side.profile", "[Appearance]\nFont=Iosevka,14\n")
        assert default_font(env) == Font("Iosevka", 14)

    @pytest.mark.parametrize(
        ("konsolerc", "profile"),
        [
            ("", ""),
            (
                "[Desktop Entry]\nDefaultProfile=Side.profile\n",
                "[Appearance]\nColorScheme=Breeze\n",
            ),
            (
                "[Desktop Entry]\nDefaultProfile=Missing.profile\n",
                "[Appearance]\nFont=Iosevka,14\n",
            ),
            (
                "[Desktop Entry]\nDefaultProfile=../Side.profile\n",
                "[Appearance]\nFont=Iosevka,14\n",
            ),
            ("[Desktop Entry]\nDefaultProfile=Side.profile\n", "[Appearance]\nFont=Iosevka,200\n"),
        ],
    )
    def test_fixed_of_kdeglobals(self, tmp_path: Path, konsolerc: str, profile: str) -> None:
        env = home_env(tmp_path)
        home = Path(env["HOME"])
        write(home / ".config" / "konsolerc", konsolerc)
        write(home / ".local" / "share" / "konsole" / "Side.profile", profile)
        write(home / ".local" / "share" / "Side.profile", "[Appearance]\nFont=Wrong,9\n")
        write(home / ".config" / "kdeglobals", "[General]\nfixed=Hack,11,-1,5,50,0,0,0,0,0\n")
        assert default_font(env) == Font("Hack", 11)

    @pytest.mark.parametrize("kdeglobals", ["", "[General]\nfixed=\n", "[General]\nfixed=Hack,1\n"])
    def test_the_fallback(self, tmp_path: Path, kdeglobals: str) -> None:
        env = home_env(tmp_path)
        write(Path(env["HOME"]) / ".config" / "kdeglobals", kdeglobals)
        assert default_font(env) == FALLBACK_FONT

    def test_a_file_that_is_not_utf8_is_skipped(self, tmp_path: Path) -> None:
        env = home_env(tmp_path)
        path = Path(env["HOME"]) / ".config" / "kdeglobals"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"[General]\nfixed=Ha\xffck,11\n")
        assert default_font(env) == FALLBACK_FONT


class TestOpenWindow:
    def run(
        self,
        env: dict[str, str],
        name: str | None = None,
        options: list[str] | None = None,
        python: str = PYTHON,
        error: OSError | None = None,
        which: Callable[[str], str | None] = found,
    ) -> tuple[int | None, FakeExec, RecordingNotifier]:
        notifier = RecordingNotifier()
        execute = FakeExec(notifier, error)
        try:
            status: int | None = open_window(
                name, options or [], directory_of(env), env, python, notifier, which, execute
            )
        except Executed:
            status = None
        return status, execute, notifier

    def test_the_default_preset(self, tmp_path: Path) -> None:
        env = home_env(tmp_path)
        write(directory_of(env).settings, SETTINGS)
        status, execute, notifier = self.run(env)
        state = Path(env["HOME"]) / ".local" / "state" / "controller-layout-swapper" / "konsole"
        assert status is None
        assert notifier.shown == []
        assert execute.closed_before == [1]
        assert execute.calls == [
            (
                KONSOLE_PATH,
                [
                    "konsole",
                    "--separate",
                    "-qwindowtitle",
                    "Controller Layout Swapper",
                    "-qwindowicon",
                    "input-gaming",
                    "-p",
                    "Font=Hack,11",
                    "-p",
                    "TerminalColumns=120",
                    "-p",
                    "TerminalRows=40",
                    "-e",
                    "env",
                    "-u",
                    "XDG_STATE_HOME",
                    *tool_tail("Desk", "Hack,11"),
                ],
                {**env, "XDG_STATE_HOME": str(state)},
            )
        ]
        assert state.is_dir()

    def test_a_named_preset_with_the_options_and_xdg_state_home(self, tmp_path: Path) -> None:
        env = {**home_env(tmp_path), "XDG_STATE_HOME": str(tmp_path / "state")}
        write(directory_of(env).settings, SETTINGS)
        _, execute, _ = self.run(env, "Side screen", ["--name", "8BitDo", "--no-notify"])
        ((_, args, konsole_env),) = execute.calls
        assert args[6:12] == [
            "-p",
            "Font=Hack,13",
            "-p",
            "TerminalColumns=93",
            "-p",
            "TerminalRows=27",
        ]
        assert args[13:] == [
            "env",
            f"XDG_STATE_HOME={tmp_path / 'state'}",
            *tool_tail("Side screen", "Hack,13", "--name", "8BitDo", "--no-notify"),
        ]
        assert konsole_env["XDG_STATE_HOME"] == str(
            tmp_path / "state" / "controller-layout-swapper" / "konsole"
        )

    def test_the_built_in_preset_without_settings(self, tmp_path: Path) -> None:
        env = home_env(tmp_path)
        _, execute, _ = self.run(env, "")
        ((_, args, _),) = execute.calls
        assert args[6:12] == [
            "-p",
            "Font=Hack,10",
            "-p",
            "TerminalColumns=100",
            "-p",
            "TerminalRows=30",
        ]
        assert args[16:] == tool_tail("Default", "Hack,10")

    def test_the_window_size_is_removed_from_the_state_file(self, tmp_path: Path) -> None:
        env = home_env(tmp_path)
        state_file = konsole_state_dir(env) / "konsolestaterc"
        write(state_file, "[MainWindow]\n2 screens: Height=669\n2 screens: Width=963\nState=AAAA\n")
        self.run(env)
        assert state_file.read_text(encoding="utf-8") == "[MainWindow]\nState=AAAA\n"

    def test_a_settings_error_opens_the_built_in_preset(self, tmp_path: Path) -> None:
        env = home_env(tmp_path)
        directory = directory_of(env)
        write(directory.settings, "[windows.A]\nfont_size = 3\n")
        _, execute, notifier = self.run(env, "A")
        assert notifier.shown == [
            f'{directory.settings}: windows."A".font_size: expected integer from 4 to 100'
        ]
        ((_, args, _),) = execute.calls
        assert args[16:] == tool_tail("Default", "Hack,10")

    def test_an_unknown_name_opens_the_default_preset(self, tmp_path: Path) -> None:
        env = home_env(tmp_path)
        write(directory_of(env).settings, SETTINGS)
        _, execute, notifier = self.run(env, "Laptop")
        assert notifier.shown == ["Window preset not found: Laptop"]
        ((_, args, _),) = execute.calls
        assert args[16:] == tool_tail("Desk", "Hack,11")

    def test_without_konsole(self, tmp_path: Path) -> None:
        status, execute, notifier = self.run(home_env(tmp_path), which=missing)
        assert (status, execute.calls, notifier.shown) == (1, [], ["Konsole not found"])

    def test_a_python_path_with_an_equals_sign(self, tmp_path: Path) -> None:
        status, execute, notifier = self.run(home_env(tmp_path), python="/a=b/python")
        assert (status, execute.calls, notifier.shown) == (1, [], ['Python path contains "="'])

    def test_konsole_that_cannot_start(self, tmp_path: Path) -> None:
        status, execute, notifier = self.run(
            home_env(tmp_path), error=PermissionError(13, "Permission denied")
        )
        assert status == 1
        assert len(execute.calls) == 1
        assert notifier.shown == ["Cannot start Konsole: Permission denied"]

    def test_a_state_directory_that_cannot_be_made_still_opens(self, tmp_path: Path) -> None:
        env = home_env(tmp_path)
        write(Path(env["HOME"]) / ".local" / "state", "a file")
        _, execute, notifier = self.run(env)
        assert notifier.shown == [f"{konsole_state_dir(env)}: Not a directory"]
        assert len(execute.calls) == 1


class TestFileWindowStore:
    def store(
        self, tmp_path: Path, text: str | None
    ) -> tuple[FileWindowStore, ConfigDir, list[str]]:
        directory = ConfigDir(tmp_path / "config")
        directory.root.mkdir()
        if text is not None:
            directory.settings.write_text(text, encoding="utf-8")
        saved: list[str] = []
        return FileWindowStore(directory, lambda: saved.append("menu")), directory, saved

    def test_is_default(self, tmp_path: Path) -> None:
        store, directory, _ = self.store(tmp_path, None)
        assert store.is_default("Side screen") is True
        directory.settings.write_text(SETTINGS, encoding="utf-8")
        assert store.is_default("Desk") is True
        assert store.is_default("Side screen") is False
        directory.settings.write_text(
            SETTINGS.replace('default_window = "Desk"\n', ""), encoding="utf-8"
        )
        assert store.is_default("Side screen") is True
        directory.settings.write_text("windows = 1\n", encoding="utf-8")
        assert store.is_default("Desk") is True

    def test_save_writes_the_preset_and_then_the_menu_entry(self, tmp_path: Path) -> None:
        store, directory, saved = self.store(tmp_path, None)
        assert store.save(SIDE, default=True) is None
        assert read_windows(directory) == WindowPresets((SIDE,), "Side screen")
        assert saved == ["menu"]

    def test_save_of_a_tenth_preset(self, tmp_path: Path) -> None:
        text = "".join(
            f"[windows.W{n}]\nfont_size = 10\ncolumns = 80\nrows = 24\n" for n in range(9)
        )
        store, _, saved = self.store(tmp_path, text)
        assert store.save(SIDE, default=False) == TooManyWindows()
        assert saved == []

    def test_save_with_invalid_settings(self, tmp_path: Path) -> None:
        store, directory, saved = self.store(tmp_path, "windows = 1\n")
        assert store.save(SIDE, default=False) == f"{directory.settings}: windows: expected table"
        assert saved == []

    def test_save_that_cannot_write(self, tmp_path: Path) -> None:
        store, directory, saved = self.store(tmp_path, None)
        directory.root.chmod(0o500)
        try:
            assert store.save(SIDE, default=False) == f"{directory.settings}: Permission denied"
        finally:
            directory.root.chmod(0o700)
        assert saved == []
