"""Screen layout: the cells and styles of the TUI, without curses."""

import itertools
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from typing import assert_never

from controller_layout_swapper.app import (
    Connected,
    DeletePrompt,
    ListEntry,
    NameEntry,
    Overlay,
    ProfileList,
    ScreenModel,
    Tone,
    UnsavedPrompt,
    Waiting,
)
from controller_layout_swapper.profile import SpeedSettings

MIN_WIDTH = 80
MIN_HEIGHT = 20
TITLE = "Controller Layout Swapper"
ELLIPSIS = "…"
TIMES = "\N{MULTIPLICATION SIGN}"
EN_DASH = "\N{EN DASH}"
HEADER_RIGHT_START = 28
HEADER_NAME_MIN = 8
PANEL_HEIGHT = 6
VALUE_COLUMN = 13
FACTOR_COLUMN = 8
BAR_COLUMN = 14
BAR_CELLS = 10
SWAP_COLUMNS = 3
LIST_WIDTH = 72
LIST_NAME_COLUMN = 2
LIST_FILE_COLUMN = 26
LIST_TAGS_COLUMN = 50
LIST_COLUMN_CELLS = 22
NAME_ENTRY_WIDTH = 56
PROMPT_MIN_WIDTH = 40
OVERLAY_MARGIN = 8
DEFAULT_MARK = "★ default"
UNSAVED_MARK = "● unsaved"

type Part = tuple[str, Style]

KEY_LINES: tuple[tuple[tuple[str, str], ...], ...] = (
    (
        ("space", "switch"),
        ("1-9", "swap"),
        ("w", "save"),
        ("r", "reload"),
        ("o", "on at load"),
        ("p", "profiles"),
        ("q", "quit"),
    ),
    (
        ("s", "speed"),
        ("z/x", "left speed -/+"),
        ("c/v", "right speed -/+"),
        ("Z/X C/V", "dead zone -/+"),
    ),
)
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
    BADGE_ON = "badge_on"
    BADGE_OFF = "badge_off"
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


def cell_width(text: str) -> int:
    """Number of terminal cells ``text`` takes."""
    return sum(width for _, width in _clusters(text))


def render(model: ScreenModel, width: int, height: int) -> tuple[Row, ...]:
    """Return ``height`` rows of ``width`` cells for ``model``."""
    canvas = _Canvas(width, height)
    if width < MIN_WIDTH or height < MIN_HEIGHT:
        message = _fit(
            f"Terminal too small: {width} {TIMES} {height}, needs {MIN_WIDTH} {TIMES} {MIN_HEIGHT}",
            width,
        )
        canvas.put(height // 2, (width - cell_width(message)) // 2, message, Style.WARN)
        return canvas.rows()
    _main_screen(canvas, model)
    if model.overlay is not None:
        canvas.dim()
        _overlay(canvas, model.overlay)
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


def _main_screen(canvas: _Canvas, model: ScreenModel) -> None:
    width, height = canvas.width, canvas.height
    half = width // 2
    _header(canvas, model.device)
    _frame(canvas, 1, 0, (half, PANEL_HEIGHT), "Profile")
    _profile_panel(canvas, 2, 2, half - 4, model)
    speed = ("ON", Style.ON) if model.speed.enabled else ("OFF", Style.OFF)
    _frame(canvas, 1, half, (width - half, PANEL_HEIGHT), "Stick speed", speed)
    _speed_panel(canvas, 2, half + 2, model.speed)
    swap_rows = max(1, -(-len(model.swaps) // SWAP_COLUMNS))
    not_applied = ("not applied", Style.DIM) if not model.master and model.swaps else None
    _frame(canvas, 1 + PANEL_HEIGHT, 0, (width, swap_rows + 2), "Swaps", not_applied)
    _swaps_panel(canvas, 2 + PANEL_HEIGHT, 2, width - 4, model.swaps)
    _message(canvas, height - 3, model.message, model.tone)
    for offset, pairs in enumerate(KEY_LINES):
        _keys(canvas, height - 2 + offset, 1, pairs, width - 1)


def _header(canvas: _Canvas, device: Connected | Waiting) -> None:
    canvas.put(0, 1, TITLE, Style.TITLE)
    room = canvas.width - 1 - HEADER_RIGHT_START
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
    col = canvas.width - 1 - sum(cell_width(text) for text, _ in parts)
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
    canvas.put(row + 2, col, "Switch", Style.NORMAL)
    badge = (" ON ", Style.BADGE_ON) if model.master else (" OFF ", Style.BADGE_OFF)
    end = canvas.put(row + 2, col + VALUE_COLUMN, *badge)
    canvas.put(row + 2, end, f"  hold L3+R3 {model.hold_ms / 1000:.1f} s", Style.DIM)
    canvas.put(row + 3, col, "On at load", Style.NORMAL)
    on_load = ("ON", Style.ON) if model.on_load else ("OFF", Style.OFF)
    canvas.put(row + 3, col + VALUE_COLUMN, *on_load)
    if model.unsaved:
        canvas.put(row + 3, col + width - cell_width(UNSAVED_MARK), UNSAVED_MARK, Style.WARN)


def _speed_panel(canvas: _Canvas, row: int, col: int, speed: SpeedSettings) -> None:
    value_style = Style.NORMAL if speed.enabled else Style.DIM
    bar_style = Style.ACCENT if speed.enabled else Style.DIM
    for offset, (label, stick) in enumerate((("Left", speed.left), ("Right", speed.right))):
        line = row + 2 * offset
        canvas.put(line, col, label, Style.NORMAL)
        canvas.put(line, col + FACTOR_COLUMN, f"{stick.factor:.2f}", value_style)
        filled = int(stick.factor * 5 + 0.5)
        end = canvas.put(line, col + BAR_COLUMN, "█" * filled, bar_style)
        canvas.put(line, end, "░" * (BAR_CELLS - filled), Style.DIM)
        canvas.put(line + 1, col + FACTOR_COLUMN, f"dead zone {stick.deadzone:.2f}", Style.DIM)


def _swaps_panel(
    canvas: _Canvas, row: int, col: int, width: int, swaps: tuple[tuple[str, bool], ...]
) -> None:
    if not swaps:
        canvas.put(row, col, "(no swaps in profile)", Style.DIM)
        return
    column_cells = width // SWAP_COLUMNS
    for index, (label, enabled) in enumerate(swaps):
        line = row + index // SWAP_COLUMNS
        start = col + (index % SWAP_COLUMNS) * column_cells
        mark = ("■", Style.ON) if enabled else ("□", Style.DIM)
        label_style = Style.NORMAL if enabled else Style.DIM
        parts: list[Part] = [
            (str(index + 1), Style.KEY),
            (" ", Style.NORMAL),
            mark,
            (" ", Style.NORMAL),
            (_fit(label, column_cells - 5), label_style),
        ]
        for text, style in parts:
            start = canvas.put(line, start, text, style)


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


def _overlay(canvas: _Canvas, overlay: Overlay) -> None:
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
    visible = min(len(entries), canvas.height - 6)
    first = max(0, selected - visible + 1)
    body = max(visible, 1)
    row, col = _box(canvas, (width, body + 4), "Profiles")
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
    _keys(canvas, separator + 1, col, LIST_KEYS, inner)


def _list_entry(
    canvas: _Canvas, row: int, col: int, width: int, entry: ListEntry, *, selected: bool
) -> None:
    def style(base: Style) -> Style:
        return Style.SELECTED if selected else base

    if selected:
        canvas.put(row, col - 1, " " * (width + 2), Style.SELECTED)
        canvas.put(row, col, "▶", Style.SELECTED)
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
