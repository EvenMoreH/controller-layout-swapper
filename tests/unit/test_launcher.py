from pathlib import Path

import pytest

from controller_layout_swapper.launcher import (
    LAUNCHER_FILE,
    Added,
    ControlCharacterInPath,
    LauncherFailed,
    LauncherOff,
    NotPresent,
    Removed,
    Unchanged,
    Updated,
    applications_dir,
    desktop_entry,
    ensure_launcher,
    remove_launcher,
)
from controller_layout_swapper.profile_dir import ConfigDir, read_launcher

PYTHON = Path("/home/u/.local/share/uv/tools/controller-layout-swapper/bin/python")

ENTRY = """\
[Desktop Entry]
Type=Application
Name=Controller Layout Swapper
Comment=Swap gamepad inputs through a virtual Xbox 360 pad
Icon=input-gaming
TryExec=/home/u/.local/share/uv/tools/controller-layout-swapper/bin/python
Exec="/home/u/.local/share/uv/tools/controller-layout-swapper/bin/python" -m controller_layout_swapper
Terminal=true
Categories=Game;
"""


def config(tmp_path: Path) -> ConfigDir:
    return ConfigDir(tmp_path / "config")


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def entry_lines(text: str, key: str) -> list[str]:
    return [
        line.removeprefix(f"{key}=") for line in text.splitlines() if line.startswith(f"{key}=")
    ]


class TestApplicationsDir:
    def test_uses_xdg_data_home(self) -> None:
        env = {"XDG_DATA_HOME": "/data", "HOME": "/home/u"}
        assert applications_dir(env) == Path("/data/applications")

    @pytest.mark.parametrize("env", [{"HOME": "/home/u"}, {"XDG_DATA_HOME": "", "HOME": "/home/u"}])
    def test_falls_back_to_home(self, env: dict[str, str]) -> None:
        assert applications_dir(env) == Path("/home/u/.local/share/applications")


class TestDesktopEntry:
    def test_text_for_a_plain_path(self) -> None:
        assert desktop_entry(PYTHON) == ENTRY

    def test_escapes_the_path_in_exec_and_try_exec(self) -> None:
        python = Path('/a b/"q"/$v/`c`/back\\slash/100%/python')
        text = desktop_entry(python)
        assert isinstance(text, str)
        assert entry_lines(text, "Exec") == [
            r'"/a b/\\"q\\"/\\$v/\\`c\\`/back\\\\slash/100%%/python" -m controller_layout_swapper'
        ]
        assert entry_lines(text, "TryExec") == [r'/a b/"q"/$v/`c`/back\\slash/100%/python']

    @pytest.mark.parametrize("character", ["\n", "\r", "\t", "\x7f"])
    def test_a_control_character_cannot_be_written(self, character: str) -> None:
        python = Path(f"/a{character}b/python")
        assert desktop_entry(python) == ControlCharacterInPath(python)


class TestEnsureLauncher:
    def test_adds_a_missing_entry_and_creates_the_directories(self, tmp_path: Path) -> None:
        applications = tmp_path / "data" / "applications"
        result = ensure_launcher(config(tmp_path), applications, PYTHON)
        assert result == Added(applications / LAUNCHER_FILE)
        assert (applications / LAUNCHER_FILE).read_text(encoding="utf-8") == ENTRY

    def test_rewrites_an_entry_with_other_text(self, tmp_path: Path) -> None:
        target = write(tmp_path / "applications" / LAUNCHER_FILE, "[Desktop Entry]\nExec=old\n")
        result = ensure_launcher(config(tmp_path), target.parent, PYTHON)
        assert result == Updated(target)
        assert target.read_text(encoding="utf-8") == ENTRY

    def test_keeps_an_entry_with_the_same_text(self, tmp_path: Path) -> None:
        target = write(tmp_path / "applications" / LAUNCHER_FILE, ENTRY)
        target.parent.chmod(0o500)
        try:
            result = ensure_launcher(config(tmp_path), target.parent, PYTHON)
        finally:
            target.parent.chmod(0o700)
        assert result == Unchanged(target)
        assert target.read_text(encoding="utf-8") == ENTRY

    @pytest.mark.parametrize("settings", ["", "launcher = true\n"])
    def test_is_on_without_the_key_or_with_true(self, tmp_path: Path, settings: str) -> None:
        directory = config(tmp_path)
        write(directory.settings, settings)
        result = ensure_launcher(directory, tmp_path / "applications", PYTHON)
        assert result == Added(tmp_path / "applications" / LAUNCHER_FILE)

    def test_writes_nothing_when_turned_off(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        write(directory.settings, "launcher = false\n")
        applications = tmp_path / "applications"
        assert ensure_launcher(directory, applications, PYTHON) == LauncherOff()
        assert not applications.exists()

    def test_reports_invalid_settings_and_writes_nothing(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        write(directory.settings, 'launcher = "yes"\n')
        applications = tmp_path / "applications"
        result = ensure_launcher(directory, applications, PYTHON)
        assert result == LauncherFailed(directory.settings, "launcher: expected boolean")
        assert not applications.exists()

    def test_reports_a_control_character_and_writes_nothing(self, tmp_path: Path) -> None:
        applications = tmp_path / "applications"
        result = ensure_launcher(config(tmp_path), applications, Path("/a\nb/python"))
        assert result == LauncherFailed(
            applications / LAUNCHER_FILE, "Python path contains a control character"
        )
        assert not applications.exists()

    def test_reports_a_write_error(self, tmp_path: Path) -> None:
        blocker = write(tmp_path / "blocker", "")
        applications = blocker / "applications"
        result = ensure_launcher(config(tmp_path), applications, PYTHON)
        assert result == LauncherFailed(applications / LAUNCHER_FILE, "Not a directory")


class TestRemoveLauncher:
    def test_removes_the_entry_and_turns_it_off(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        write(directory.settings, '# settings\ndefault_profile = "a.toml"\n')
        target = write(tmp_path / "applications" / LAUNCHER_FILE, ENTRY)
        assert remove_launcher(directory, target.parent) == Removed(target)
        assert not target.exists()
        assert directory.settings.read_text(encoding="utf-8") == (
            '# settings\ndefault_profile = "a.toml"\nlauncher = false\n'
        )

    def test_a_missing_entry_is_not_present_and_turned_off(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        applications = tmp_path / "applications"
        assert remove_launcher(directory, applications) == NotPresent(applications / LAUNCHER_FILE)
        assert read_launcher(directory) is False

    def test_reports_invalid_settings_and_keeps_the_entry(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        write(directory.settings, "launcher = [\n")
        target = write(tmp_path / "applications" / LAUNCHER_FILE, ENTRY)
        result = remove_launcher(directory, target.parent)
        assert isinstance(result, LauncherFailed)
        assert result.path == directory.settings
        assert result.reason.startswith("invalid TOML: ")
        assert target.exists()

    def test_reports_an_entry_that_cannot_be_removed(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        target = write(tmp_path / "applications" / LAUNCHER_FILE, ENTRY)
        target.parent.chmod(0o500)
        try:
            result = remove_launcher(directory, target.parent)
        finally:
            target.parent.chmod(0o700)
        assert result == LauncherFailed(target, "Permission denied")
        assert target.exists()


KONSOLE_ENTRY = """\
[Desktop Entry]
Type=Application
Name=Controller Layout Swapper
Comment=Swap gamepad inputs through a virtual Xbox 360 pad
Icon=input-gaming
TryExec=/home/u/.local/share/uv/tools/controller-layout-swapper/bin/python
Exec="/home/u/.local/share/uv/tools/controller-layout-swapper/bin/python" -m controller_layout_swapper --open-window
Terminal=false
Categories=Game;
"""
PRESETS = (
    'default_window = "Desk"\n\n'
    '[windows."Side screen"]\nfont_size = 13\ncolumns = 93\nrows = 27\n\n'
    "[windows.Desk]\nfont_size = 11\ncolumns = 120\nrows = 40\n"
)


class TestKonsoleEntry:
    def test_without_presets(self) -> None:
        assert desktop_entry(PYTHON, ()) == KONSOLE_ENTRY

    def test_one_action_per_preset(self) -> None:
        assert desktop_entry(PYTHON, ("Side screen", "Desk")) == (
            KONSOLE_ENTRY
            + "Actions=window-1;window-2;\n"
            + "\n"
            + "[Desktop Action window-1]\n"
            + "Name=Side screen\n"
            + f'Exec="{PYTHON}" -m controller_layout_swapper --open-window "Side screen"\n'
            + "\n"
            + "[Desktop Action window-2]\n"
            + "Name=Desk\n"
            + f'Exec="{PYTHON}" -m controller_layout_swapper --open-window "Desk"\n'
        )

    def test_names_are_quoted_in_exec_and_name(self) -> None:
        text = desktop_entry(Path("/opt/py"), ('A "$`\\ 50%',))
        assert isinstance(text, str)
        assert entry_lines(text, "Name")[1:] == ['A "$`\\\\ 50%']
        assert entry_lines(text, "Exec")[1:] == [
            '"/opt/py" -m controller_layout_swapper --open-window "A \\\\"\\\\$\\\\`\\\\\\\\ 50%%"'
        ]

    def test_a_control_character_in_the_path(self) -> None:
        assert desktop_entry(Path("/a\nb/python"), ("Desk",)) == ControlCharacterInPath(
            Path("/a\nb/python")
        )


class TestEnsureLauncherWithKonsole:
    def test_adds_the_konsole_entry_with_the_presets(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        write(directory.settings, PRESETS)
        applications = tmp_path / "data" / "applications"
        result = ensure_launcher(directory, applications, PYTHON, konsole=True)
        target = applications / LAUNCHER_FILE
        assert result == Added(target)
        assert target.read_text(encoding="utf-8") == desktop_entry(PYTHON, ("Side screen", "Desk"))

    def test_rewrites_the_terminal_entry(self, tmp_path: Path) -> None:
        applications = tmp_path / "applications"
        target = write(applications / LAUNCHER_FILE, ENTRY)
        assert ensure_launcher(config(tmp_path), applications, PYTHON, konsole=True) == Updated(
            target
        )
        assert target.read_text(encoding="utf-8") == KONSOLE_ENTRY

    def test_a_windows_error_writes_nothing(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        write(directory.settings, "windows = 1\n")
        applications = tmp_path / "applications"
        assert ensure_launcher(directory, applications, PYTHON, konsole=True) == LauncherFailed(
            directory.settings, "windows: expected table"
        )
        assert not applications.exists()

    def test_turned_off_writes_nothing(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        write(directory.settings, "launcher = false\nwindows = 1\n")
        applications = tmp_path / "applications"
        assert ensure_launcher(directory, applications, PYTHON, konsole=True) == LauncherOff()
        assert not applications.exists()
