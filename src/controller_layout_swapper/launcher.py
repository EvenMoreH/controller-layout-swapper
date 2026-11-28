"""Menu entry: the .desktop file that starts the tool in a terminal (design.md section 14c)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from controller_layout_swapper.config import os_reason, replace_file
from controller_layout_swapper.profile_dir import (
    ConfigDir,
    SettingsInvalid,
    data_home,
    read_launcher,
    read_windows,
    write_launcher,
)

LAUNCHER_FILE = "controller-layout-swapper.desktop"
MODULE = "controller_layout_swapper"
OPEN_WINDOW = "--open-window"
WINDOW_ACTION = "window-{number}"
CONTROL_CHARACTER = "Python path contains a control character"
_EXEC_QUOTED = frozenset('"`$\\')


@dataclass(frozen=True, slots=True)
class ControlCharacterInPath:
    """The Python path holds a control character, which a desktop entry value cannot hold."""

    path: Path


@dataclass(frozen=True, slots=True)
class Added:
    """The menu entry was missing and is written."""

    path: Path


@dataclass(frozen=True, slots=True)
class Updated:
    """The menu entry had other text and is written again."""

    path: Path


@dataclass(frozen=True, slots=True)
class Unchanged:
    """The menu entry has the text already."""

    path: Path


@dataclass(frozen=True, slots=True)
class LauncherOff:
    """``launcher = false`` in the settings file: nothing is written."""


@dataclass(frozen=True, slots=True)
class LauncherFailed:
    """The settings or the menu entry at ``path`` cannot be read or written."""

    path: Path
    reason: str


type LauncherResult = Added | Updated | Unchanged | LauncherOff | LauncherFailed


@dataclass(frozen=True, slots=True)
class Removed:
    """The menu entry was deleted."""

    path: Path


@dataclass(frozen=True, slots=True)
class NotPresent:
    """There was no menu entry to delete."""

    path: Path


type RemoveResult = Removed | NotPresent | LauncherFailed


def applications_dir(env: Mapping[str, str]) -> Path:
    """Return ``$XDG_DATA_HOME/applications`` (``$HOME/.local/share/applications``)."""
    return data_home(env) / "applications"


def desktop_entry(
    python: Path, windows: Sequence[str] | None = None
) -> str | ControlCharacterInPath:
    """Return the text of the menu entry that starts ``python -m controller_layout_swapper``.

    ``windows`` ``None``: the entry runs the tool in the terminal of the desktop. A sequence: the entry runs
    ``--open-window`` (Konsole, design.md section 14d) and has one action per preset name.

    ``Exec`` quotes the path by the Desktop Entry rules: ``"``, `````, ``$`` and ``\\`` get a ``\\`` before
    them, every ``\\`` is then doubled (string escape) and ``%`` becomes ``%%``. ``TryExec`` doubles every
    ``\\``.
    """
    path = str(python)
    if any(ord(character) < 0x20 or ord(character) == 0x7F for character in path):
        return ControlCharacterInPath(python)
    tool = f"{_exec_word(path)} -m {MODULE}"
    command = tool if windows is None else f"{tool} {OPEN_WINDOW}"
    text = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Controller Layout Swapper\n"
        "Comment=Swap gamepad inputs through a virtual Xbox 360 pad\n"
        "Icon=input-gaming\n"
        f"TryExec={_string_value(path)}\n"
        f"Exec={_exec_value(command)}\n"
        f"Terminal={'true' if windows is None else 'false'}\n"
        "Categories=Game;\n"
    )
    if not windows:
        return text
    actions = [WINDOW_ACTION.format(number=number) for number in range(1, len(windows) + 1)]
    text += f"Actions={''.join(f'{action};' for action in actions)}\n"
    for action, name in zip(actions, windows, strict=True):
        text += (
            f"\n[Desktop Action {action}]\n"
            f"Name={_string_value(name)}\n"
            f"Exec={_exec_value(f'{tool} {OPEN_WINDOW} {_exec_word(name)}')}\n"
        )
    return text


def _exec_word(text: str) -> str:
    """``text`` quoted as one ``Exec`` argument, before the string escape."""
    return '"' + "".join(f"\\{c}" if c in _EXEC_QUOTED else c for c in text) + '"'


def _exec_value(command: str) -> str:
    """``command`` as an ``Exec`` value: every ``\\`` doubled, ``%`` as ``%%``."""
    return _string_value(command).replace("%", "%%")


def ensure_launcher(
    directory: ConfigDir, applications: Path, python: Path, *, konsole: bool = False
) -> LauncherResult:
    """Write the menu entry into ``applications`` unless the settings turn it off.

    With ``konsole`` the entry opens window presets (``desktop_entry`` with the preset names).

    The file is written when it is missing or its text differs; missing directories are created.
    """
    enabled = read_launcher(directory)
    if isinstance(enabled, SettingsInvalid):
        return LauncherFailed(enabled.path, enabled.reason)
    if not enabled:
        return LauncherOff()
    windows: tuple[str, ...] | None = None
    if konsole:
        presets = read_windows(directory)
        if isinstance(presets, SettingsInvalid):
            return LauncherFailed(presets.path, presets.reason)
        windows = tuple(preset.name for preset in presets.presets)
    target = applications / LAUNCHER_FILE
    text = desktop_entry(python, windows)
    if isinstance(text, ControlCharacterInPath):
        return LauncherFailed(target, CONTROL_CHARACTER)
    data = text.encode("utf-8")
    try:
        current: bytes | None = target.read_bytes()
    except FileNotFoundError:
        current = None
    except OSError as error:
        return LauncherFailed(target, os_reason(error))
    if current == data:
        return Unchanged(target)
    try:
        applications.mkdir(parents=True, exist_ok=True)
        if current is None:
            with target.open("xb") as file:
                file.write(data)
        else:
            replace_file(target, text)
    except OSError as error:
        return LauncherFailed(target, os_reason(error))
    return Added(target) if current is None else Updated(target)


def remove_launcher(directory: ConfigDir, applications: Path) -> RemoveResult:
    """Set ``launcher = false`` in the settings, then delete the menu entry."""
    failure = write_launcher(directory, enabled=False)
    if failure is not None:
        return LauncherFailed(failure.path, failure.reason)
    target = applications / LAUNCHER_FILE
    try:
        target.unlink()
    except FileNotFoundError:
        return NotPresent(target)
    except OSError as error:
        return LauncherFailed(target, os_reason(error))
    return Removed(target)


def _string_value(text: str) -> str:
    """``text`` as a desktop entry string value: every ``\\`` doubled."""
    return text.replace("\\", "\\\\")
