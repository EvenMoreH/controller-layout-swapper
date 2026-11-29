"""Screen layout: the cells and styles of the TUI, without curses."""

import itertools
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import assert_never

from controller_layout_swapper.app import (
    BoosterBox,
    Connected,
    ControlPicker,
    DeletePrompt,
    KeysHelp,
    LabelEntry,
    ListEntry,
    NameEntry,
    Overlay,
    ProfileList,
    ScreenModel,
    SwapDeletePrompt,
    SwapEditor,
    SwapListEntry,
    Tone,
    UnsavedPrompt,
    UpdatePrompt,
    Waiting,
    WindowSaveBox,
)
from controller_layout_swapper.controls import Trigger
from controller_layout_swapper.profile import BoosterSettings, SpeedSettings, full_at
from controller_layout_swapper.swaps import control_name, percent

WIDE_MIN_WIDTH = 80
WIDE_MIN_HEIGHT = 22
MIN_WIDTH = 48
MIN_HEIGHT = 22
TITLE = "Controller Layout Swapper"
ELLIPSIS = "…"
TIMES = "\N{MULTIPLICATION SIGN}"
EN_DASH = "\N{EN DASH}"
HEADER_RIGHT_START = 28
HEADER_NAME_MIN = 8
CONTROLS_WIDTH = 32
KEY_TABLE_WIDTH = CONTROLS_WIDTH - 4
SHIFT_SECTION = "with Shift"
SECTION_LEAD = "── "
SWITCH_WIDTH = 18
PROFILE_HEIGHT = 5
SPEED_HEIGHT = 4
BOOSTER_HEIGHT = 3
BOOSTER_RT_COLUMN = 22
BOOSTER_BOX_WIDTH = 40
BOOSTER_VALUE_COLUMN = 4
VALUE_COLUMN = 13
FACTOR_COLUMN = 7
BAR_COLUMN = 13
DEADZONE_COLUMN = 25
BAR_CELLS = 10
SWAP_GAP = 3
DESCRIPTION_COLUMN = 9
LIST_WIDTH = 72
LIST_NAME_COLUMN = 2
LIST_FILE_COLUMN = 26
LIST_TAGS_COLUMN = 50
LIST_COLUMN_CELLS = 22
LIST_FULL_CELLS = 66
NAME_ENTRY_WIDTH = 56
FONT_KEYS = "↑↓"
DEFAULT_KEY = "Tab"
EDITOR_WIDTH = 60
EDITOR_NUMBER_COLUMN = 2
EDITOR_TOGGLE_COLUMN = 4
EDITOR_LABEL_COLUMN = 6
EDITOR_LABEL_CELLS = 24
EDITOR_PAIR_COLUMN = 32
EDITOR_FULL_CELLS = 56
PICKER_WIDTH = 40
PROMPT_MIN_WIDTH = 40
OVERLAY_MARGIN = 8
DEFAULT_MARK = "★ default"
UNSAVED_MARK = "● unsaved"

type Part = tuple[str, Style]

BIG_LETTERS: Mapping[str, tuple[str, str, str]] = {
    "O": ("▄▀▀▄", "█  █", "▀▄▄▀"),
    "N": ("█▄ █", "█▀▄█", "█ ▀█"),
    "F": ("█▀▀▀", "█▀▀ ", "█   "),
}
COMPACT_KEYS = (
    ("space", "switch"),
    ("p", "profiles"),
    ("?", "keys"),
    ("Q", "quit"),
)
EDITOR_KEYS = (
    ("n", "new"),
    ("r", "rename"),
    ("x", "delete"),
    ("←→", "threshold"),
    ("Esc", "close"),
)
PICKER_KEYS = (("Enter", "choose"), ("Esc", "back"))
BOOSTER_KEYS = (("←→", "- +"), ("t", "on/off"), ("Esc", "close"))
LIST_KEYS = (
    ("Enter", "load"),
    ("d", "default"),
    ("n", "new"),
    ("r", "rename"),
    ("x", "delete"),
    ("Esc", "close"),
)


class Style(Enum):
    """How a cell is drawn; tui.py maps each style to curses attributes."""

    NORMAL = "normal"
    STRONG = "strong"
    DIM = "dim"
    TITLE = "title"
    KEY = "key"
    ACCENT = "accent"
    BORDER = "border"
    ON = "on"
    OFF = "off"
    WARN = "warn"
    ERROR = "error"
    SUCCESS = "success"
    SELECTED = "selected"


@dataclass(frozen=True, slots=True)
class Span:
    """Adjacent cells of one style."""

    text: str
    style: Style


type Row = tuple[Span, ...]


def big_text(text: str) -> tuple[str, str, str]:
    """The 3 rows of ``text`` in block letters; ``text`` has the letters O, N and F."""
    letters = [BIG_LETTERS[letter] for letter in text]
    first, second, third = (" ".join(rows[index] for rows in letters) for index in range(3))
    return first, second, third


@dataclass(frozen=True, slots=True)
class KeyRow:
    """A row of the key table: a key and what it does."""

    key: str
    description: str


@dataclass(frozen=True, slots=True)
class SectionRow:
    """A row of the key table that starts a section."""

    title: str


type ControlRow = KeyRow | SectionRow


def controls(hold_ms: int) -> tuple[ControlRow, ...]:
    """The key table, with the chord hold time; the keys below the ``with Shift`` row are pressed with Shift."""
    return (
        KeyRow("space", "switch on/off"),
        KeyRow("L3+R3", f"switch, hold {hold_ms / 1000:.1f} s"),
        KeyRow("1-9", "swap on/off"),
        KeyRow("e", "edit swaps"),
        KeyRow("s", "stick speed on/off"),
        KeyRow("z x", "left speed - +"),
        KeyRow("c v", "right speed - +"),
        KeyRow("t", "booster on/off"),
        KeyRow("o", "on at load on/off"),
        KeyRow("w r", "save/reload profile"),
        KeyRow("p", "profiles"),
        SectionRow(SHIFT_SECTION),
        KeyRow("z x", "left dead zone - +"),
        KeyRow("c v", "right dead zone - +"),
        KeyRow("t", "trigger booster"),
        KeyRow("w", "save window"),
        KeyRow("u", "update the tool"),
        KeyRow("q", "quit"),
    )


def cell_width(text: str) -> int:
    """Number of terminal cells ``text`` takes."""
    return sum(width for _, width in _clusters(text))


def render(model: ScreenModel, width: int, height: int) -> tuple[Row, ...]:
    """Return ``height`` rows of ``width`` cells for ``model``."""
    canvas = _Canvas(width, height)
    if width >= WIDE_MIN_WIDTH and height >= WIDE_MIN_HEIGHT:
        _wide_screen(canvas, model)
    elif width >= MIN_WIDTH and height >= MIN_HEIGHT:
        _compact_screen(canvas, model)
    else:
        message = _fit(
            f"Terminal too small: {width} {TIMES} {height}, needs {MIN_WIDTH} {TIMES} {MIN_HEIGHT}",
            width,
        )
        canvas.put(height // 2, (width - cell_width(message)) // 2, message, Style.WARN)
        return canvas.rows()
    if model.overlay is not None:
        canvas.dim()
        _overlay(canvas, model.overlay, model.hold_ms)
    return canvas.rows()


def _clusters(text: str) -> list[tuple[str, int]]:
    """The characters of ``text`` with their cell widths.

    A combining character joins the character before it; a character that is not printable becomes ``?``.
    """
    clusters: list[tuple[str, int]] = []
    for char in text:
        if unicodedata.combining(char):
            if clusters:
                previous, width = clusters[-1]
                clusters[-1] = (previous + char, width)
            continue
        if not char.isprintable():
            clusters.append(("?", 1))
        elif unicodedata.east_asian_width(char) in ("W", "F"):
            clusters.append((char, 2))
        else:
            clusters.append((char, 1))
    return clusters


def _fit(text: str, width: int) -> str:
    """``text`` shortened to ``width`` cells, ending with ``…`` when shortened."""
    if cell_width(text) <= width:
        return text
    if width <= 0:
        return ""
    kept: list[str] = []
    used = 0
    for cluster, cells in _clusters(text):
        if used + cells > width - 1:
            break
        kept.append(cluster)
        used += cells
    return "".join(kept).rstrip() + ELLIPSIS


def _fit_end(text: str, width: int) -> str:
    """``text`` shortened to ``width`` cells, keeping its end after ``…`` when shortened."""
    if cell_width(text) <= width:
        return text
    if width <= 0:
        return ""
    kept: list[str] = []
    used = 0
    for cluster, cells in reversed(_clusters(text)):
        if used + cells > width - 1:
            break
        kept.append(cluster)
        used += cells
    return ELLIPSIS + "".join(reversed(kept))


class _Canvas:
    """A grid of cells; a wide character takes its cell and an empty continuation cell after it."""

    def __init__(self, width: int, height: int) -> None:
        self.width = max(width, 0)
        self.height = max(height, 0)
        self._cells: list[list[tuple[str, Style]]] = [
            [(" ", Style.NORMAL)] * self.width for _ in range(self.height)
        ]

    def put(self, row: int, col: int, text: str, style: Style) -> int:
        """Write ``text`` from ``col``; return the column after it. Cells outside the grid are skipped."""
        for cluster, cells in _clusters(text):
            if 0 <= row < self.height and col >= 0 and col + cells <= self.width:
                line = self._cells[row]
                for offset in range(cells):
                    self._release(line, col + offset)
                line[col] = (cluster, style)
                if cells == 2:
                    line[col + 1] = ("", style)
            col += cells
        return col

    def put_parts(self, row: int, col: int, parts: Sequence[Part], width: int) -> int:
        """Write ``parts`` from ``col`` within ``width`` cells; the part that does not fit is shortened."""
        end = col + width
        for text, style in parts:
            shown = _fit(text, end - col)
            col = self.put(row, col, shown, style)
            if shown != text:
                break
        return col

    def dim(self) -> None:
        """Give every cell the ``DIM`` style."""
        self._cells = [[(text, Style.DIM) for text, _ in line] for line in self._cells]

    def rows(self) -> tuple[Row, ...]:
        return tuple(
            tuple(
                Span("".join(text for text, _ in group), style)
                for style, group in itertools.groupby(line, key=lambda cell: cell[1])
            )
            for line in self._cells
        )

    def _release(self, line: list[tuple[str, Style]], col: int) -> None:
        """Before ``col`` is written: the other half of a wide character there becomes a space."""
        text, _ = line[col]
        if text == "" and col > 0:
            line[col - 1] = (" ", line[col - 1][1])
        elif col + 1 < self.width and line[col + 1][0] == "":
            line[col + 1] = (" ", line[col + 1][1])


def _frame(
    canvas: _Canvas,
    top: int,
    left: int,
    size: tuple[int, int],
    title: str,
    right: Part | None = None,
) -> None:
    """Draw a box of ``size`` (width, height) with a cleared inside."""
    width, height = size
    canvas.put(top, left, "╭" + "─" * (width - 2) + "╮", Style.BORDER)
    canvas.put(top, left + 2, " ", Style.BORDER)
    end = canvas.put(top, left + 3, title, Style.TITLE)
    canvas.put(top, end, " ", Style.BORDER)
    if right is not None:
        _right_title(canvas, top, left + width, right)
    for row in range(top + 1, top + height - 1):
        canvas.put(row, left, "│", Style.BORDER)
        canvas.put(row, left + 1, " " * (width - 2), Style.NORMAL)
        canvas.put(row, left + width - 1, "│", Style.BORDER)
    canvas.put(top + height - 1, left, "╰" + "─" * (width - 2) + "╯", Style.BORDER)


def _right_title(canvas: _Canvas, row: int, end: int, part: Part) -> None:
    """``─ <text> ─<corner>`` at the right end of a border row that ends before column ``end``."""
    text, style = part
    start = end - 3 - cell_width(text)
    canvas.put(row, start - 1, " ", Style.BORDER)
    canvas.put(row, start, text, style)
    canvas.put(row, end - 3, " ", Style.BORDER)


def _wide_screen(canvas: _Canvas, model: ScreenModel) -> None:
    left = canvas.width - CONTROLS_WIDTH
    _header(canvas, model.device, title=True)
    _panels(canvas, model, left, canvas.height - 2)
    table = controls(model.hold_ms)
    _frame(canvas, 1, left, (CONTROLS_WIDTH, len(table) + 2), "Controls")
    _key_table(canvas, 2, left + 2, table)
    _message(canvas, canvas.height - 1, model.message, model.tone)


def _compact_screen(canvas: _Canvas, model: ScreenModel) -> None:
    _header(canvas, model.device, title=False)
    _panels(canvas, model, canvas.width, canvas.height - 3)
    _message(canvas, canvas.height - 2, model.message, model.tone)
    _keys(canvas, canvas.height - 1, 1, COMPACT_KEYS, canvas.width - 1)


def _panels(canvas: _Canvas, model: ScreenModel, width: int, last_row: int) -> None:
    """The Profile and Switch panels, then the Stick speed, Trigger booster and Swaps panels, from row 1.

    The panels are ``width`` cells wide.

    The Swaps panel ends at ``last_row`` or earlier.
    """
    profile_width = width - SWITCH_WIDTH
    _frame(canvas, 1, 0, (profile_width, PROFILE_HEIGHT), "Profile")
    _profile_panel(canvas, 2, 2, profile_width - 4, model)
    _frame(canvas, 1, profile_width, (SWITCH_WIDTH, PROFILE_HEIGHT), "Switch")
    _switch_panel(canvas, 2, profile_width + 2, master=model.master)
    speed_row = 1 + PROFILE_HEIGHT
    speed = ("ON", Style.ON) if model.speed.enabled else ("OFF", Style.OFF)
    _frame(canvas, speed_row, 0, (width, SPEED_HEIGHT), "Stick speed", speed)
    _speed_panel(canvas, speed_row + 1, 2, model.speed)
    booster_row = speed_row + SPEED_HEIGHT
    _frame(
        canvas, booster_row, 0, (width, BOOSTER_HEIGHT), "Trigger booster", _on_off(model.booster)
    )
    for trigger, col in ((Trigger.LT, 2), (Trigger.RT, 2 + BOOSTER_RT_COLUMN)):
        _booster_value(canvas, booster_row + 1, col, model.booster, trigger)
    swaps_row = booster_row + BOOSTER_HEIGHT
    lines = _swap_lines(model.swaps, width - 4, last_row - swaps_row - 1)
    not_applied = ("not applied", Style.DIM) if not model.master and model.swaps else None
    _frame(canvas, swaps_row, 0, (width, max(1, len(lines)) + 2), "Swaps", not_applied)
    if not lines:
        canvas.put(swaps_row + 1, 2, "(no swaps in profile)", Style.DIM)
    for offset, parts in enumerate(lines):
        canvas.put_parts(swaps_row + 1 + offset, 2, parts, width - 4)


def _header(canvas: _Canvas, device: Connected | Waiting, *, title: bool) -> None:
    """Row 0: the title and, right-aligned after it, the pad; without the title, the pad from column 1."""
    if title:
        canvas.put(0, 1, TITLE, Style.TITLE)
    start = HEADER_RIGHT_START if title else 1
    room = canvas.width - 1 - start
    match device:
        case Connected(name=name, path=path):
            name_cells = min(cell_width(name), max(HEADER_NAME_MIN, room - 4 - cell_width(path)))
            shown = _fit(name, name_cells)
            parts: list[Part] = [
                ("●", Style.ON),
                (" ", Style.NORMAL),
                (shown, Style.NORMAL),
                ("  ", Style.NORMAL),
                (_fit_end(path, room - 4 - cell_width(shown)), Style.DIM),
            ]
        case Waiting():
            parts = [("○ waiting for controller", Style.DIM)]
        case _:
            assert_never(device)
    col = canvas.width - 1 - sum(cell_width(text) for text, _ in parts) if title else start
    for text, style in parts:
        col = canvas.put(0, col, text, style)


def _profile_panel(canvas: _Canvas, row: int, col: int, width: int, model: ScreenModel) -> None:
    if model.profile_file is None:
        canvas.put(row, col, "No profile", Style.DIM)
        canvas.put(row + 1, col, "Press p to load a profile", Style.DIM)
    else:
        mark_cells = cell_width(DEFAULT_MARK) + 1 if model.default else 0
        canvas.put(row, col, _fit(model.profile_name, width - mark_cells), Style.STRONG)
        if model.default:
            canvas.put(row, col + width - cell_width(DEFAULT_MARK), DEFAULT_MARK, Style.WARN)
        canvas.put(row + 1, col, _fit(model.profile_file, width), Style.DIM)
    canvas.put(row + 2, col, "On at load", Style.NORMAL)
    on_load = ("ON", Style.ON) if model.on_load else ("OFF", Style.OFF)
    canvas.put(row + 2, col + VALUE_COLUMN, *on_load)
    if model.unsaved:
        canvas.put(row + 2, col + width - cell_width(UNSAVED_MARK), UNSAVED_MARK, Style.WARN)


def _switch_panel(canvas: _Canvas, row: int, col: int, *, master: bool) -> None:
    state, style = ("ON", Style.ON) if master else ("OFF", Style.OFF)
    letters = big_text(state)
    start = col + (SWITCH_WIDTH - 4 - cell_width(letters[0])) // 2
    for offset, text in enumerate(letters):
        canvas.put(row + offset, start, text, style)


def _speed_panel(canvas: _Canvas, row: int, col: int, speed: SpeedSettings) -> None:
    value_style = Style.NORMAL if speed.enabled else Style.DIM
    bar_style = Style.ACCENT if speed.enabled else Style.DIM
    for offset, (label, stick) in enumerate((("Left", speed.left), ("Right", speed.right))):
        line = row + offset
        canvas.put(line, col, label, Style.NORMAL)
        canvas.put(line, col + FACTOR_COLUMN, f"{stick.factor:.2f}", value_style)
        filled = int(stick.factor * 5 + 0.5)
        end = canvas.put(line, col + BAR_COLUMN, "█" * filled, bar_style)
        canvas.put(line, end, "░" * (BAR_CELLS - filled), Style.DIM)
        canvas.put(line, col + DEADZONE_COLUMN, f"dead zone {stick.deadzone:.2f}", Style.DIM)


def _on_off(booster: BoosterSettings) -> Part:
    return ("ON", Style.ON) if booster.enabled else ("OFF", Style.OFF)


def _booster_value(
    canvas: _Canvas,
    row: int,
    col: int,
    booster: BoosterSettings,
    trigger: Trigger,
    style: Style | None = None,
) -> None:
    """``LT  full at <p>%`` from ``col``; ``style`` replaces the styles of the row (the selected box row)."""
    name_style, value_style = (
        (style, style)
        if style is not None
        else (Style.NORMAL, Style.NORMAL if booster.enabled else Style.DIM)
    )
    canvas.put(row, col, control_name(trigger), name_style)
    text = f"full at {percent(full_at(booster, trigger)):>3}%"
    canvas.put(row, col + BOOSTER_VALUE_COLUMN, text, value_style)


def _swap_lines(swaps: tuple[tuple[str, bool], ...], width: int, rows: int) -> list[list[Part]]:
    """The swaps in at most ``rows`` lines of ``width`` cells; ``+<n> more`` ends the last when some do not fit."""
    items = [
        _swap_item(index, label, width, enabled=enabled)
        for index, (label, enabled) in enumerate(swaps)
    ]
    lines: list[list[list[Part]]] = []
    used = 0
    for item in items:
        cells = _parts_cells(item)
        if lines and used + SWAP_GAP + cells <= width:
            lines[-1].append(item)
            used += SWAP_GAP + cells
        else:
            lines.append([item])
            used = cells
    if len(lines) > rows:
        kept = lines[: rows - 1]
        shown = sum(len(line) for line in kept)
        last: list[list[Part]] = []
        used = 0
        for index in range(shown, len(items)):
            cells = _parts_cells(items[index]) + (used + SWAP_GAP if last else 0)
            more = f"+{len(items) - index - 1} more"
            if cells + SWAP_GAP + cell_width(more) > width:
                break
            last.append(items[index])
            used = cells
        hidden = len(items) - shown - len(last)
        lines = [*kept, [*last, [(f"+{hidden} more", Style.DIM)]]]
    return [_joined(line) for line in lines]


def _swap_item(index: int, label: str, width: int, *, enabled: bool) -> list[Part]:
    """``<n> ■ <label>``, the label shortened when the swap is wider than ``width``."""
    number = str(index + 1)
    mark = ("■", Style.ON) if enabled else ("□", Style.DIM)
    label_style = Style.NORMAL if enabled else Style.DIM
    return [
        (number, Style.KEY),
        (" ", Style.NORMAL),
        mark,
        (" ", Style.NORMAL),
        (_fit(label, width - cell_width(number) - 3), label_style),
    ]


def _parts_cells(parts: Sequence[Part]) -> int:
    return sum(cell_width(text) for text, _ in parts)


def _joined(items: Sequence[Sequence[Part]]) -> list[Part]:
    """``items`` in one line, ``SWAP_GAP`` spaces apart."""
    parts: list[Part] = []
    for index, item in enumerate(items):
        if index:
            parts.append((" " * SWAP_GAP, Style.NORMAL))
        parts.extend(item)
    return parts


def _key_table(canvas: _Canvas, row: int, col: int, table: Sequence[ControlRow]) -> None:
    for offset, entry in enumerate(table):
        match entry:
            case KeyRow(key=key, description=description):
                canvas.put(row + offset, col, key, Style.KEY)
                canvas.put(row + offset, col + DESCRIPTION_COLUMN, description, Style.NORMAL)
            case SectionRow(title=title):
                end = canvas.put(row + offset, col, SECTION_LEAD, Style.BORDER)
                end = canvas.put(row + offset, end, title, Style.TITLE)
                fill = KEY_TABLE_WIDTH - (end - col) - 1
                canvas.put(row + offset, end, " " + "─" * fill, Style.BORDER)
            case _:
                assert_never(entry)


def _message(canvas: _Canvas, row: int, message: str, tone: Tone) -> None:
    if not message:
        return
    match tone:
        case Tone.SUCCESS:
            text, style = f"✔ {message}", Style.SUCCESS
        case Tone.ERROR:
            text, style = f"✖ {message}", Style.ERROR
        case Tone.INFO:
            text, style = message, Style.NORMAL
        case _:
            assert_never(tone)
    canvas.put(row, 1, _fit(text, canvas.width - 2), style)


def _overlay(canvas: _Canvas, overlay: Overlay, hold_ms: int) -> None:
    match overlay:
        case ProfileList():
            _profile_list(canvas, overlay)
        case UnsavedPrompt(profile_name=name, target_name=target):
            _prompt(
                canvas,
                "Unsaved changes",
                [
                    [(f"{name} has unsaved changes.", Style.NORMAL)],
                    [("w", Style.KEY), (f"  save, then load {target}", Style.NORMAL)],
                    [("n", Style.KEY), (f"  discard, then load {target}", Style.NORMAL)],
                    [("Esc", Style.KEY), ("  back", Style.NORMAL)],
                ],
            )
        case NameEntry():
            _name_entry(canvas, overlay)
        case DeletePrompt(file=file, name=name):
            _prompt(
                canvas,
                "Move to trash",
                [
                    [(f"{name} ({file})", Style.NORMAL)],
                    [("y", Style.KEY), ("  move to the trash", Style.NORMAL)],
                    [("Esc", Style.KEY), ("  back", Style.NORMAL)],
                ],
            )
        case KeysHelp():
            _keys_box(canvas, controls(hold_ms))
        case UpdatePrompt(version=version):
            _prompt(
                canvas,
                "Update",
                [
                    [(f"Installed: {version}", Style.NORMAL)],
                    [("Closes the tool, installs the latest", Style.NORMAL)],
                    [("version and starts the tool again.", Style.NORMAL)],
                    [("The game loses the pad until then.", Style.NORMAL)],
                    [("y", Style.KEY), ("  update", Style.NORMAL)],
                    [("Esc", Style.KEY), ("  back", Style.NORMAL)],
                ],
            )
        case SwapEditor():
            _swap_editor(canvas, overlay)
        case ControlPicker():
            _control_picker(canvas, overlay)
        case LabelEntry(text=text):
            _label_entry(canvas, text)
        case SwapDeletePrompt(label=label, pair=pair):
            _prompt(
                canvas,
                "Delete swap",
                [
                    [(f"{label} ({pair})", Style.NORMAL)],
                    [("y", Style.KEY), ("  delete", Style.NORMAL)],
                    [("Esc", Style.KEY), ("  back", Style.NORMAL)],
                ],
            )
        case WindowSaveBox():
            _window_save_box(canvas, overlay)
        case BoosterBox():
            _booster_box(canvas, overlay)
        case _:
            assert_never(overlay)


def _box(canvas: _Canvas, size: tuple[int, int], title: str) -> tuple[int, int]:
    """Draw a box of ``size`` in the middle; return the row and column of its content."""
    width, height = size
    top = (canvas.height - height) // 2
    left = (canvas.width - width) // 2
    _frame(canvas, top, left, size, title)
    return top + 1, left + 2


def _prompt(canvas: _Canvas, title: str, lines: Sequence[Sequence[Part]]) -> None:
    longest = max(sum(cell_width(text) for text, _ in line) for line in lines)
    width = min(canvas.width - OVERLAY_MARGIN, max(PROMPT_MIN_WIDTH, longest + 4))
    row, col = _box(canvas, (width, len(lines) + 2), title)
    for offset, line in enumerate(lines):
        canvas.put_parts(row + offset, col, line, width - 4)


def _name_entry(canvas: _Canvas, entry: NameEntry) -> None:
    width = min(canvas.width - OVERLAY_MARGIN, NAME_ENTRY_WIDTH)
    inner = width - 4
    title = "New profile" if entry.renaming is None else f"Rename {entry.renaming}"
    row, col = _box(canvas, (width, 5), title)
    end = canvas.put(row, col, "Name: ", Style.NORMAL)
    end = canvas.put(row, end, _fit_end(entry.text, inner - 7), Style.NORMAL)
    canvas.put(row, end, "█", Style.KEY)
    canvas.put(row + 1, col, _fit(f"File: {entry.file}", inner), Style.DIM)
    action = "create" if entry.renaming is None else "rename"
    _keys(canvas, row + 2, col, (("Enter", action), ("Esc", "back")), inner)


def _label_entry(canvas: _Canvas, text: str) -> None:
    width = min(canvas.width - OVERLAY_MARGIN, NAME_ENTRY_WIDTH)
    inner = width - 4
    row, col = _box(canvas, (width, 4), "Rename swap")
    end = canvas.put(row, col, "Label: ", Style.NORMAL)
    end = canvas.put(row, end, _fit_end(text, inner - 8), Style.NORMAL)
    canvas.put(row, end, "█", Style.KEY)
    _keys(canvas, row + 1, col, (("Enter", "rename"), ("Esc", "back")), inner)


def _window_save_box(canvas: _Canvas, box: WindowSaveBox) -> None:
    width = min(canvas.width - OVERLAY_MARGIN, NAME_ENTRY_WIDTH)
    inner = width - 4
    row, col = _box(canvas, (width, 8), "Save window")
    end = canvas.put(row, col, "Name: ", Style.NORMAL)
    end = canvas.put(row, end, _fit_end(box.name, inner - 7), Style.NORMAL)
    canvas.put(row, end, "█", Style.KEY)
    size = f" {box.font_size}"
    family_room = inner - cell_width("Font: ") - cell_width(size) - 1 - cell_width(FONT_KEYS)
    canvas.put(row + 1, col, f"Font: {_fit(box.family, family_room)}{size}", Style.NORMAL)
    canvas.put(row + 1, col + inner - cell_width(FONT_KEYS), FONT_KEYS, Style.KEY)
    canvas.put(row + 2, col, f"Size: {box.columns} {TIMES} {box.rows}", Style.NORMAL)
    canvas.put(row + 3, col, f"Default: {'yes' if box.default else 'no'}", Style.NORMAL)
    canvas.put(row + 3, col + inner - cell_width(DEFAULT_KEY), DEFAULT_KEY, Style.KEY)
    canvas.put(row + 4, col - 2, "├" + "─" * (width - 2) + "┤", Style.BORDER)
    _keys(canvas, row + 5, col, (("Enter", "save"), ("Esc", "back")), inner)


def _swap_editor(canvas: _Canvas, editor: SwapEditor) -> None:
    width = min(canvas.width - OVERLAY_MARGIN, EDITOR_WIDTH)
    inner = width - 4
    body = max(len(editor.entries), 1)
    if _keys_cells(EDITOR_KEYS) <= inner:
        key_lines: tuple[Sequence[tuple[str, str]], ...] = (EDITOR_KEYS,)
    else:
        key_lines = (EDITOR_KEYS[:3], EDITOR_KEYS[3:])
    row, col = _box(canvas, (width, body + 3 + len(key_lines)), "Swaps")
    if not editor.entries:
        canvas.put(row, col, "(no swaps)", Style.DIM)
    for index, entry in enumerate(editor.entries):
        _swap_editor_row(
            canvas, row + index, col, inner, index, entry, selected=index == editor.selected
        )
    canvas.put(row + body, col - 2, "├" + "─" * (width - 2) + "┤", Style.BORDER)
    for offset, pairs in enumerate(key_lines):
        _keys(canvas, row + body + 1 + offset, col, pairs, inner)


def _swap_editor_row(
    canvas: _Canvas,
    row: int,
    col: int,
    width: int,
    index: int,
    entry: SwapListEntry,
    *,
    selected: bool,
) -> None:
    def style(base: Style) -> Style:
        return Style.SELECTED if selected else base

    if selected:
        canvas.put(row, col - 1, " " * (width + 2), Style.SELECTED)
        canvas.put(row, col, "▶", Style.SELECTED)
    canvas.put(row, col + EDITOR_NUMBER_COLUMN, str(index + 1), style(Style.KEY))
    toggle = ("■", Style.ON) if entry.enabled else ("□", Style.OFF)
    canvas.put(row, col + EDITOR_TOGGLE_COLUMN, toggle[0], style(toggle[1]))
    if width < EDITOR_FULL_CELLS:
        room = width - EDITOR_LABEL_COLUMN
        if entry.threshold is not None:
            threshold = f"{entry.threshold}%"
            room -= cell_width(threshold) + 1
            canvas.put(row, col + width - cell_width(threshold), threshold, style(Style.DIM))
        canvas.put(row, col + EDITOR_LABEL_COLUMN, _fit(entry.label, room), style(Style.NORMAL))
        return
    label = _fit(entry.label, EDITOR_LABEL_CELLS)
    canvas.put(row, col + EDITOR_LABEL_COLUMN, label, style(Style.NORMAL))
    pair = _fit(entry.pair, width - EDITOR_PAIR_COLUMN)
    canvas.put(row, col + EDITOR_PAIR_COLUMN, pair, style(Style.DIM))


def _booster_box(canvas: _Canvas, box: BoosterBox) -> None:
    width = min(canvas.width - OVERLAY_MARGIN, BOOSTER_BOX_WIDTH)
    inner = width - 4
    row, col = _box(canvas, (width, 6), "Trigger booster")
    _right_title(canvas, row - 1, col - 2 + width, _on_off(box.booster))
    for offset, trigger in enumerate(Trigger):
        selected = trigger is box.selected
        if selected:
            canvas.put(row + offset, col - 1, " " * (inner + 2), Style.SELECTED)
            canvas.put(row + offset, col, "▶", Style.SELECTED)
        style = Style.SELECTED if selected else None
        _booster_value(canvas, row + offset, col + 2, box.booster, trigger, style)
    canvas.put(row + 2, col - 2, "├" + "─" * (width - 2) + "┤", Style.BORDER)
    _keys(canvas, row + 3, col, BOOSTER_KEYS, inner)


def _control_picker(canvas: _Canvas, picker: ControlPicker) -> None:
    options, selected = picker.options, picker.selected
    width = min(canvas.width - OVERLAY_MARGIN, PICKER_WIDTH)
    inner = width - 4
    visible = min(len(options), canvas.height - 6)
    first = max(0, selected - visible + 1)
    body = max(visible, 1)
    row, col = _box(canvas, (width, body + 4), _fit(picker.title, width - 6))
    for offset in range(visible):
        index = first + offset
        if index == selected:
            canvas.put(row + offset, col - 1, " " * (inner + 2), Style.SELECTED)
            canvas.put(row + offset, col, "▶", Style.SELECTED)
        name = _fit(options[index], inner - LIST_NAME_COLUMN)
        name_style = Style.SELECTED if index == selected else Style.NORMAL
        canvas.put(row + offset, col + LIST_NAME_COLUMN, name, name_style)
    separator = row + body
    canvas.put(separator, col - 2, "├" + "─" * (width - 2) + "┤", Style.BORDER)
    if visible < len(options):
        shown = f"{first + 1}{EN_DASH}{first + visible} of {len(options)}"
        _right_title(canvas, separator, col - 2 + width, (shown, Style.BORDER))
    _keys(canvas, separator + 1, col, PICKER_KEYS, inner)


def _keys_box(canvas: _Canvas, table: Sequence[ControlRow]) -> None:
    row, col = _box(canvas, (CONTROLS_WIDTH, len(table) + 4), "Keys")
    _key_table(canvas, row, col, table)
    separator = row + len(table)
    canvas.put(separator, col - 2, "├" + "─" * (CONTROLS_WIDTH - 2) + "┤", Style.BORDER)
    _keys(canvas, separator + 1, col, (("Esc", "close"),), KEY_TABLE_WIDTH)


def _keys_cells(pairs: Sequence[tuple[str, str]]) -> int:
    """Cells of ``pairs`` drawn by ``_keys``."""
    return sum(cell_width(key) + 1 + cell_width(text) for key, text in pairs) + 2 * (len(pairs) - 1)


def _keys(
    canvas: _Canvas, row: int, col: int, pairs: Sequence[tuple[str, str]], width: int
) -> None:
    parts: list[Part] = []
    for index, (key, description) in enumerate(pairs):
        if index:
            parts.append(("  ", Style.NORMAL))
        parts.extend([(key, Style.KEY), (f" {description}", Style.NORMAL)])
    canvas.put_parts(row, col, parts, width)


def _profile_list(canvas: _Canvas, overlay: ProfileList) -> None:
    entries, selected = overlay.entries, overlay.selected
    width = min(canvas.width - OVERLAY_MARGIN, LIST_WIDTH)
    inner = width - 4
    if _keys_cells(LIST_KEYS) <= inner:
        key_lines: tuple[Sequence[tuple[str, str]], ...] = (LIST_KEYS,)
    else:
        key_lines = (LIST_KEYS[:3], LIST_KEYS[3:])
    visible = min(len(entries), canvas.height - 5 - len(key_lines))
    first = max(0, selected - visible + 1)
    body = max(visible, 1)
    row, col = _box(canvas, (width, body + 3 + len(key_lines)), "Profiles")
    if not entries:
        canvas.put(row, col, "(no profiles)", Style.DIM)
    for offset in range(visible):
        index = first + offset
        _list_entry(canvas, row + offset, col, inner, entries[index], selected=index == selected)
    separator = row + body
    canvas.put(separator, col - 2, "├" + "─" * (width - 2) + "┤", Style.BORDER)
    if visible < len(entries):
        shown = f"{first + 1}{EN_DASH}{first + visible} of {len(entries)}"
        _right_title(canvas, separator, col - 2 + width, (shown, Style.BORDER))
    for offset, pairs in enumerate(key_lines):
        _keys(canvas, separator + 1 + offset, col, pairs, inner)


def _list_entry(
    canvas: _Canvas, row: int, col: int, width: int, entry: ListEntry, *, selected: bool
) -> None:
    def style(base: Style) -> Style:
        return Style.SELECTED if selected else base

    if selected:
        canvas.put(row, col - 1, " " * (width + 2), Style.SELECTED)
        canvas.put(row, col, "▶", Style.SELECTED)
    if width < LIST_FULL_CELLS:
        _narrow_entry(canvas, row, col, width, entry, style)
        return
    if not entry.loadable:
        canvas.put(
            row,
            col + LIST_NAME_COLUMN,
            _fit(f"! {entry.file}", LIST_COLUMN_CELLS),
            style(Style.ERROR),
        )
        error = _fit(entry.label, width - LIST_FILE_COLUMN)
        canvas.put(row, col + LIST_FILE_COLUMN, error, style(Style.DIM))
        return
    canvas.put(
        row, col + LIST_NAME_COLUMN, _fit(entry.label, LIST_COLUMN_CELLS), style(Style.NORMAL)
    )
    canvas.put(row, col + LIST_FILE_COLUMN, _fit(entry.file, LIST_COLUMN_CELLS), style(Style.DIM))
    end = col + LIST_TAGS_COLUMN
    if entry.active:
        end = canvas.put(row, end, "active", style(Style.ACCENT))
        if entry.default:
            end = canvas.put(row, end, " ", style(Style.NORMAL))
    if entry.default:
        canvas.put(row, end, DEFAULT_MARK, style(Style.WARN))


def _narrow_entry(
    canvas: _Canvas,
    row: int,
    col: int,
    width: int,
    entry: ListEntry,
    style: Callable[[Style], Style],
) -> None:
    """A list entry without the file name column: the name and the marks at the end of the row."""
    if not entry.loadable:
        parts: list[Part] = [
            (f"! {entry.file}", style(Style.ERROR)),
            ("  ", style(Style.NORMAL)),
            (entry.label, style(Style.DIM)),
        ]
        canvas.put_parts(row, col + LIST_NAME_COLUMN, parts, width - LIST_NAME_COLUMN)
        return
    marks: list[Part] = []
    if entry.active:
        marks.append(("active", Style.ACCENT))
    if entry.default:
        marks.extend([(" ", Style.NORMAL)] if marks else [])
        marks.append(("★", Style.WARN))
    marks_cells = sum(cell_width(text) for text, _ in marks)
    room = width - LIST_NAME_COLUMN - marks_cells - (1 if marks else 0)
    canvas.put(row, col + LIST_NAME_COLUMN, _fit(entry.label, room), style(Style.NORMAL))
    end = col + width - marks_cells
    for text, mark_style in marks:
        end = canvas.put(row, end, text, style(mark_style))
