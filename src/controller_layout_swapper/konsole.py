"""The default font, the Konsole state directory of the tool and ``--open-window`` (design.md section 14d)."""

import os
import shutil
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import NoReturn

from controller_layout_swapper.config import APP_DIR, ProfileUnreadable, os_reason, replace_file
from controller_layout_swapper.launcher import MODULE
from controller_layout_swapper.notify import Notifier
from controller_layout_swapper.profile_dir import (
    ConfigDir,
    SettingsInvalid,
    TooManyWindows,
    config_home,
    data_home,
    describe_settings_error,
    read_windows,
    state_home,
    write_window,
)
from controller_layout_swapper.windows import (
    FALLBACK_FONT,
    KONSOLE,
    NO_PRESETS,
    STATE_VARIABLE,
    Font,
    WindowPreset,
    default_name,
    default_preset,
    find_preset,
    ini_value,
    konsole_command,
    qt_font,
    window_font,
    without_window_size,
)

STATE_FILE = "konsolestaterc"
NO_KONSOLE = "Konsole not found"
EQUALS_IN_PATH = 'Python path contains "="'

type Which = Callable[[str], str | None]
type Exec = Callable[[str, list[str], Mapping[str, str]], NoReturn]


def konsole_state_dir(env: Mapping[str, str]) -> Path:
    """``<state home>/controller-layout-swapper/konsole``: the Konsole state directory of the tool."""
    return state_home(env) / APP_DIR / KONSOLE


def default_font(env: Mapping[str, str]) -> Font:
    """The font of the default Konsole profile, else ``fixed`` of ``kdeglobals``, else Hack 10."""
    config = config_home(env)
    profile = ini_value(_read_text(config / "konsolerc"), "Desktop Entry", "DefaultProfile")
    if profile and Path(profile).name == profile:
        text = _read_text(data_home(env) / KONSOLE / profile)
        font = _font_of(ini_value(text, "Appearance", "Font"))
        if font is not None:
            return font
    font = _font_of(ini_value(_read_text(config / "kdeglobals"), "General", "fixed"))
    return FALLBACK_FONT if font is None else font


def _font_of(value: str | None) -> Font | None:
    return None if value is None else qt_font(value)


def _read_text(path: Path) -> str:
    """The text of ``path``; empty when it cannot be read as UTF-8 text."""
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def open_window(
    name: str | None,
    options: list[str],
    directory: ConfigDir,
    env: Mapping[str, str],
    python: str,
    notifier: Notifier,
    which: Which = shutil.which,
    execvpe: Exec = os.execvpe,
) -> int:
    """Replace the process with Konsole showing the tool in preset ``name`` (``None``: the default).

    Returns the exit status when Konsole does not start; problems are shown with ``notifier``.
    """
    font = default_font(env)
    presets = read_windows(directory)
    if isinstance(presets, SettingsInvalid):
        notifier.show(describe_settings_error(presets))
        preset = default_preset(NO_PRESETS, font)
    else:
        found = find_preset(presets, name) if name else None
        if name and found is None:
            notifier.show(f"Window preset not found: {name}")
        preset = default_preset(presets, font) if found is None else found
    konsole = which(KONSOLE)
    if konsole is None:
        notifier.show(NO_KONSOLE)
        return 1
    if "=" in python:
        notifier.show(EQUALS_IN_PATH)
        return 1
    state = konsole_state_dir(env)
    failure = _forget_window_size(state)
    if failure is not None:
        notifier.show(failure)
    command = konsole_command(
        preset, window_font(preset, font), [python, "-m", MODULE], options, env.get(STATE_VARIABLE)
    )
    notifier.close()
    try:
        execvpe(konsole, command, {**env, STATE_VARIABLE: str(state)})
    except OSError as error:
        notifier.show(f"Cannot start Konsole: {os_reason(error)}")
    return 1


def _forget_window_size(state: Path) -> str | None:
    """Create ``state`` and remove the remembered window size from its state file; the error text."""
    try:
        state.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        return f"{state}: {os_reason(error)}"
    path = state / STATE_FILE
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except UnicodeDecodeError:
        return f"{path}: not UTF-8 text"
    except OSError as error:
        return f"{path}: {os_reason(error)}"
    kept = without_window_size(text)
    if kept == text:
        return None
    try:
        replace_file(path, kept)
    except OSError as error:
        return f"{path}: {os_reason(error)}"
    return None


class FileWindowStore:
    """Window presets in the settings file; ``after_save`` runs after a preset is written."""

    def __init__(self, directory: ConfigDir, after_save: Callable[[], None]) -> None:
        self._directory = directory
        self._after_save = after_save

    def is_default(self, name: str) -> bool:
        """Whether ``name`` is the default preset, there is no preset, or the settings cannot be read."""
        presets = read_windows(self._directory)
        if isinstance(presets, SettingsInvalid):
            return True
        default = default_name(presets)
        return default is None or default == name

    def save(self, preset: WindowPreset, *, default: bool) -> TooManyWindows | str | None:
        """Write ``preset``; the message of a settings or write error."""
        result = write_window(self._directory, preset, default=default)
        match result:
            case None:
                self._after_save()
                return None
            case TooManyWindows():
                return result
            case SettingsInvalid():
                return describe_settings_error(result)
            case ProfileUnreadable(path=path, reason=reason):
                return f"{path}: {reason}"
