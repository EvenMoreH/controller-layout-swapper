from pathlib import Path

import pytest

from controller_layout_swapper.config import ProfileUnreadable
from controller_layout_swapper.profile_dir import (
    ConfigDir,
    SettingsInvalid,
    TooManyWindows,
    config_home,
    read_windows,
    state_home,
    write_window,
)
from controller_layout_swapper.windows import NO_PRESETS, WindowPreset, WindowPresets

SIDE = WindowPreset("Side screen", "Hack", 13, 93, 27)
DESK = WindowPreset("Desk", "Noto Sans Mono", 11, 120, 40)
EXISTING = (
    "# settings\n"
    'default_profile = "a.toml"\n'
    "\n"
    '[windows."Side screen"]\n'
    "font_size = 12  # zoomed\n"
    "columns = 80\n"
    "rows = 24\n"
    'note = "keep"\n'
)


def config(tmp_path: Path) -> ConfigDir:
    directory = ConfigDir(tmp_path / "config")
    directory.root.mkdir(parents=True)
    return directory


def settings_text(directory: ConfigDir) -> str:
    return directory.settings.read_text(encoding="utf-8")


def nine_presets() -> str:
    return "".join(
        f"[windows.W{number}]\nfont_size = 10\ncolumns = 80\nrows = 24\n\n" for number in range(9)
    )


class TestHomes:
    def test_state_home_uses_xdg_state_home(self) -> None:
        assert state_home({"XDG_STATE_HOME": "/state", "HOME": "/home/u"}) == Path("/state")

    @pytest.mark.parametrize(
        "env", [{"HOME": "/home/u"}, {"XDG_STATE_HOME": "", "HOME": "/home/u"}]
    )
    def test_state_home_falls_back_to_home(self, env: dict[str, str]) -> None:
        assert state_home(env) == Path("/home/u/.local/state")

    def test_config_home_uses_xdg_config_home(self) -> None:
        assert config_home({"XDG_CONFIG_HOME": "/cfg", "HOME": "/home/u"}) == Path("/cfg")

    @pytest.mark.parametrize(
        "env", [{"HOME": "/home/u"}, {"XDG_CONFIG_HOME": "", "HOME": "/home/u"}]
    )
    def test_config_home_falls_back_to_home(self, env: dict[str, str]) -> None:
        assert config_home(env) == Path("/home/u/.config")


class TestReadWindows:
    def test_without_settings(self, tmp_path: Path) -> None:
        assert read_windows(config(tmp_path)) == NO_PRESETS

    def test_presets_and_default(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        directory.settings.write_text(
            'default_window = "Desk"\n\n'
            '[windows."Side screen"]\nfont = "Hack"\nfont_size = 13\ncolumns = 93\nrows = 27\n\n'
            '[windows.Desk]\nfont = "Noto Sans Mono"\nfont_size = 11\ncolumns = 120\nrows = 40\n',
            encoding="utf-8",
        )
        assert read_windows(directory) == WindowPresets((SIDE, DESK), "Desk")

    def test_an_invalid_value(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        directory.settings.write_text(
            "[windows.A]\nfont_size = 13\ncolumns = 93\n", encoding="utf-8"
        )
        assert read_windows(directory) == SettingsInvalid(
            directory.settings, 'windows."A".rows: missing'
        )

    def test_invalid_toml(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        directory.settings.write_text("windows = [\n", encoding="utf-8")
        result = read_windows(directory)
        assert isinstance(result, SettingsInvalid)
        assert result.reason.startswith("invalid TOML: ")


class TestWriteWindow:
    def test_a_new_file_and_its_directory(self, tmp_path: Path) -> None:
        directory = ConfigDir(tmp_path / "home" / "config")
        assert write_window(directory, SIDE, default=True) is None
        assert settings_text(directory) == (
            'default_window = "Side screen"\n'
            "\n"
            '[windows."Side screen"]\n'
            'font = "Hack"\n'
            "font_size = 13\n"
            "columns = 93\n"
            "rows = 27\n"
        )
        assert read_windows(directory) == WindowPresets((SIDE,), "Side screen")

    def test_an_existing_preset_keeps_its_comments_and_other_keys(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        directory.settings.write_text(EXISTING, encoding="utf-8")
        assert write_window(directory, SIDE, default=False) is None
        assert settings_text(directory) == (
            "# settings\n"
            'default_profile = "a.toml"\n'
            "\n"
            '[windows."Side screen"]\n'
            "font_size = 13  # zoomed\n"
            "columns = 93\n"
            "rows = 27\n"
            'note = "keep"\n'
            'font = "Hack"\n'
        )

    def test_a_preset_without_font_has_no_font_key(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        directory.settings.write_text(
            EXISTING.replace("rows = 24", 'rows = 24\nfont = "Hack"'), encoding="utf-8"
        )
        assert (
            write_window(directory, WindowPreset("Side screen", None, 13, 93, 27), default=False)
            is None
        )
        assert 'font = "Hack"' not in settings_text(directory)
        result = read_windows(directory)
        assert isinstance(result, WindowPresets)
        assert result.presets == (WindowPreset("Side screen", None, 13, 93, 27),)

    def test_a_second_preset_follows_the_first(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        directory.settings.write_text(EXISTING, encoding="utf-8")
        assert write_window(directory, DESK, default=True) is None
        assert settings_text(directory) == (
            "# settings\n"
            'default_profile = "a.toml"\n'
            'default_window = "Desk"\n'
            "\n"
            '[windows."Side screen"]\n'
            "font_size = 12  # zoomed\n"
            "columns = 80\n"
            "rows = 24\n"
            'note = "keep"\n'
            "\n"
            "[windows.Desk]\n"
            'font = "Noto Sans Mono"\n'
            "font_size = 11\n"
            "columns = 120\n"
            "rows = 40\n"
        )

    def test_not_default_removes_default_window_of_the_preset(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        directory.settings.write_text(
            'default_window = "Side screen"\n\n' + EXISTING, encoding="utf-8"
        )
        assert write_window(directory, SIDE, default=False) is None
        result = read_windows(directory)
        assert isinstance(result, WindowPresets)
        assert result.default is None

    def test_not_default_keeps_default_window_of_another_preset(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        directory.settings.write_text(
            'default_window = "Side screen"\n\n' + EXISTING, encoding="utf-8"
        )
        assert write_window(directory, DESK, default=False) is None
        result = read_windows(directory)
        assert isinstance(result, WindowPresets)
        assert result.default == "Side screen"
        assert [preset.name for preset in result.presets] == ["Side screen", "Desk"]

    def test_a_tenth_preset_is_refused(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        directory.settings.write_text(nine_presets(), encoding="utf-8")
        assert write_window(directory, DESK, default=False) == TooManyWindows()
        assert settings_text(directory) == nine_presets()

    def test_one_of_nine_presets_is_written(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        directory.settings.write_text(nine_presets(), encoding="utf-8")
        assert (
            write_window(directory, WindowPreset("W3", "Hack", 15, 93, 27), default=False) is None
        )
        result = read_windows(directory)
        assert isinstance(result, WindowPresets)
        assert result.presets[3] == WindowPreset("W3", "Hack", 15, 93, 27)

    def test_invalid_settings_are_not_written(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        directory.settings.write_text("[windows.A]\nfont_size = 3\n", encoding="utf-8")
        assert write_window(directory, SIDE, default=True) == SettingsInvalid(
            directory.settings, 'windows."A".font_size: expected integer from 4 to 100'
        )
        assert settings_text(directory) == "[windows.A]\nfont_size = 3\n"

    def test_a_directory_that_cannot_be_created(self, tmp_path: Path) -> None:
        parent = tmp_path / "read-only"
        parent.mkdir(mode=0o500)
        directory = ConfigDir(parent / "config")
        try:
            assert write_window(directory, SIDE, default=True) == ProfileUnreadable(
                directory.settings, "Permission denied"
            )
        finally:
            parent.chmod(0o700)
