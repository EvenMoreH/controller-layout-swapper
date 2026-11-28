"""Window presets, the Konsole command and state text, the cell size answer (design.md section 14d)."""

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

WINDOWS_KEY = "windows"
DEFAULT_WINDOW_KEY = "default_window"
MAX_WINDOWS = 9
WINDOW_NAME_LIMIT = 40
FONT_SIZES = range(4, 101)
COLUMNS = range(48, 1001)
ROWS = range(20, 1001)
BUILT_IN_NAME = "Default"
BUILT_IN_COLUMNS = 100
BUILT_IN_ROWS = 30
CELL_QUERY = b"\x1b[16t"
KONSOLE = "konsole"
WINDOW_TITLE = "Controller Layout Swapper"
WINDOW_ICON = "input-gaming"
STATE_VARIABLE = "XDG_STATE_HOME"


@dataclass(frozen=True, slots=True)
class Font:
    """A font family and its size in points."""

    family: str
    size: int


FALLBACK_FONT = Font("Hack", 10)
"""The fixed font of KDE Plasma when ``fixed`` in ``kdeglobals`` is unset."""


@dataclass(frozen=True, slots=True)
class WindowPreset:
    """A Konsole window for the tool: font and size in cells."""

    name: str
    font: str | None
    """The font family; ``None``: the family of the default font."""
    font_size: int
    columns: int
    rows: int


@dataclass(frozen=True, slots=True)
class WindowPresets:
    """The presets of the settings file in file order, and ``default_window``."""

    presets: tuple[WindowPreset, ...]
    default: str | None


NO_PRESETS = WindowPresets((), None)


@dataclass(frozen=True, slots=True)
class CellSize:
    """The size of a terminal cell in pixels."""

    height: int
    width: int


def parse_windows(values: Mapping[str, object]) -> WindowPresets | str:
    """The presets of parsed settings values, or the reason of the settings error."""
    windows = values.get(WINDOWS_KEY, {})
    if not isinstance(windows, dict):
        return f"{WINDOWS_KEY}: expected table"
    if len(windows) > MAX_WINDOWS:
        return f"{WINDOWS_KEY}: at most {MAX_WINDOWS}"
    presets: list[WindowPreset] = []
    for name, table in windows.items():
        preset = _parse_preset(str(name), table)
        if isinstance(preset, str):
            return preset
        presets.append(preset)
    default = values.get(DEFAULT_WINDOW_KEY)
    if default is not None and not isinstance(default, str):
        return f"{DEFAULT_WINDOW_KEY}: expected string"
    if default is not None and all(preset.name != default for preset in presets):
        return f'{DEFAULT_WINDOW_KEY}: no window "{default}"'
    return WindowPresets(tuple(presets), default)


def _parse_preset(name: str, table: object) -> WindowPreset | str:
    if not valid_window_name(name):
        return f'{WINDOWS_KEY}: invalid name "{name}"'
    path = f'{WINDOWS_KEY}."{name}"'
    if not isinstance(table, dict):
        return f"{path}: expected table"
    font = table.get("font")
    if font is not None and not (isinstance(font, str) and _valid_family(font)):
        return f"{path}.font: expected font family"
    numbers: list[int] = []
    for key, allowed in (("font_size", FONT_SIZES), ("columns", COLUMNS), ("rows", ROWS)):
        if key not in table:
            return f"{path}.{key}: missing"
        value = table[key]
        if isinstance(value, bool) or not isinstance(value, int) or value not in allowed:
            return f"{path}.{key}: expected integer from {allowed.start} to {allowed.stop - 1}"
        numbers.append(value)
    font_size, columns, rows = numbers
    return WindowPreset(name, font, font_size, columns, rows)


def valid_window_name(name: str) -> bool:
    """Whether ``name`` can name a preset: 1 to 40 characters, no control characters, no space at the ends."""
    return 0 < len(name) <= WINDOW_NAME_LIMIT and name == name.strip() and not _has_control(name)


def _valid_family(family: str) -> bool:
    return bool(family) and "," not in family and not _has_control(family)


def _has_control(text: str) -> bool:
    return any(ord(character) < 0x20 or ord(character) == 0x7F for character in text)


def default_name(presets: WindowPresets) -> str | None:
    """The name of the default preset; ``None`` without presets (the built-in preset)."""
    if presets.default is not None:
        return presets.default
    return presets.presets[0].name if presets.presets else None


def default_preset(presets: WindowPresets, font: Font) -> WindowPreset:
    """The ``default_window`` preset, else the first preset, else the built-in preset."""
    name = default_name(presets)
    preset = None if name is None else find_preset(presets, name)
    if preset is None:
        return WindowPreset(BUILT_IN_NAME, None, font.size, BUILT_IN_COLUMNS, BUILT_IN_ROWS)
    return preset


def find_preset(presets: WindowPresets, name: str) -> WindowPreset | None:
    """The preset named ``name``."""
    return next((preset for preset in presets.presets if preset.name == name), None)


def window_font(preset: WindowPreset, default: Font) -> Font:
    """The font of ``preset``: its family, or the family of ``default``, with its size."""
    return Font(preset.font if preset.font is not None else default.family, preset.font_size)


def qt_font(text: str) -> Font | None:
    """The family and the rounded size of Qt font text ``<family>,<size>,…``; ``None`` when unusable."""
    parts = text.split(",")
    if len(parts) < 2 or not _valid_family(parts[0]):
        return None
    try:
        points = float(parts[1])
    except ValueError:
        return None
    if not math.isfinite(points):
        return None
    size = math.floor(points + 0.5)
    return Font(parts[0], size) if size in FONT_SIZES else None


_FONT_TEXT = re.compile(r"([^,]+),([0-9]+)")


def parse_font_text(text: str) -> Font | None:
    """``<family>,<size>`` with a whole size from 4 to 100, as ``font_text`` writes it."""
    match = _FONT_TEXT.fullmatch(text)
    if match is None or not _valid_family(match.group(1)):
        return None
    size = int(match.group(2))
    return Font(match.group(1), size) if size in FONT_SIZES else None


def font_text(font: Font) -> str:
    """``<family>,<size>``."""
    return f"{font.family},{font.size}"


def konsole_command(
    preset: WindowPreset,
    font: Font,
    tool: Sequence[str],
    options: Sequence[str],
    user_state: str | None,
) -> list[str]:
    """The Konsole command that opens ``preset`` with the tool command ``tool`` in it.

    ``user_state`` is the value of ``XDG_STATE_HOME`` of the user, ``None`` when it is unset.
    """
    state = ["-u", STATE_VARIABLE] if user_state is None else [f"{STATE_VARIABLE}={user_state}"]
    return [
        KONSOLE,
        "--separate",
        "-qwindowtitle",
        WINDOW_TITLE,
        "-qwindowicon",
        WINDOW_ICON,
        "-p",
        f"Font={font_text(font)}",
        "-p",
        f"TerminalColumns={preset.columns}",
        "-p",
        f"TerminalRows={preset.rows}",
        "-e",
        "env",
        *state,
        *tool,
        "--window",
        preset.name,
        "--window-font",
        font_text(font),
        *options,
    ]


_MAIN_WINDOW = "MainWindow"
_SIZE_KEY_ENDS = (" Width", " Height", " XPosition", " YPosition")


def without_window_size(text: str) -> str:
    """``konsolestaterc`` text without the window size and place keys of ``[MainWindow]``."""
    kept: list[str] = []
    group: str | None = None
    for line in text.splitlines(keepends=True):
        found = _group(line)
        if found is not None:
            group = found
        elif group == _MAIN_WINDOW and _is_size_key(line.partition("=")[0].strip()):
            continue
        kept.append(line)
    return "".join(kept)


def _is_size_key(key: str) -> bool:
    return key.endswith(_SIZE_KEY_ENDS) or key.startswith("Window-Maximized")


def _group(line: str) -> str | None:
    stripped = line.strip()
    if stripped.startswith("[") and stripped.endswith("]"):
        return stripped[1:-1]
    return None


def ini_value(text: str, group: str, key: str) -> str | None:
    """The value of ``key`` in ``[group]`` of KDE configuration text; the last one when repeated."""
    current: str | None = None
    value: str | None = None
    for line in text.splitlines():
        found = _group(line)
        if found is not None:
            current = found
            continue
        name, separator, rest = line.partition("=")
        if current == group and separator and name.strip() == key:
            value = rest.strip()
    return value


_CELL_ANSWER = re.compile(rb"\x1b\[6;([0-9]+);([0-9]+)t")


def parse_cell_answer(data: bytes) -> tuple[CellSize | None, bytes]:
    """The cell size answer in ``data`` and the other bytes; ``None`` without an answer.

    Every answer is taken out; the last one counts. A size of 0 is no answer.
    """
    answers = list(_CELL_ANSWER.finditer(data))
    if not answers:
        return None, data
    height, width = (int(value) for value in answers[-1].groups())
    cell = CellSize(height, width) if height > 0 and width > 0 else None
    return cell, _CELL_ANSWER.sub(b"", data)


def estimate_font_size(opened: int, start: CellSize | None, now: CellSize | None) -> int:
    """The font size that gives the cell height ``now``, from ``opened`` and its cell height ``start``.

    ``opened * now / start`` rounded half up, within ``FONT_SIZES``; ``opened`` when a size is unknown.
    """
    if start is None or now is None:
        return opened
    estimate = (2 * opened * now.height + start.height) // (2 * start.height)
    return min(max(estimate, FONT_SIZES.start), FONT_SIZES.stop - 1)
