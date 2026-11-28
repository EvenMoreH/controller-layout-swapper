"""Terminal user interface."""

import curses
import os
import select
import sys
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import suppress
from typing import assert_never

from controller_layout_swapper.app import (
    ChooseSelected,
    CloseOverlay,
    ConfirmDelete,
    ConfirmName,
    ConfirmUpdate,
    ControlPicker,
    DeletePrompt,
    DeleteSelected,
    DeleteText,
    DiscardAndSwitch,
    FlipMaster,
    FlipOnLoad,
    FlipSpeed,
    FlipSwap,
    KeyAction,
    KeysHelp,
    LabelEntry,
    LoadSelected,
    MoveSelection,
    NameEntry,
    NewProfile,
    NewSwap,
    OpenProfiles,
    OpenSwaps,
    Overlay,
    ProfileList,
    Quit,
    Reload,
    RenameSelected,
    RequestUpdate,
    SaveAndSwitch,
    SaveProfile,
    ScreenModel,
    Session,
    SetDefaultSelected,
    ShowKeys,
    StepDeadzone,
    StepSpeed,
    SwapDeletePrompt,
    SwapEditor,
    TypeText,
    UnsavedPrompt,
    UpdatePrompt,
)
from controller_layout_swapper.controls import Stick
from controller_layout_swapper.view import Style, cell_width, render

ESCAPE = "\x1b"
ENTER_KEYS: frozenset[int | str] = frozenset({"\n", "\r", curses.KEY_ENTER})
BACKSPACE_KEYS: frozenset[int | str] = frozenset({"\x7f", "\b", curses.KEY_BACKSPACE})
ESCAPE_DELAY_MS = 25
_LIST_ACTIONS: Mapping[int | str, KeyAction] = {
    curses.KEY_UP: MoveSelection(-1),
    curses.KEY_DOWN: MoveSelection(1),
    **dict.fromkeys(ENTER_KEYS, LoadSelected()),
    "d": SetDefaultSelected(),
    "n": NewProfile(),
    "r": RenameSelected(),
    "x": DeleteSelected(),
    curses.KEY_DC: DeleteSelected(),
    ESCAPE: CloseOverlay(),
    "p": CloseOverlay(),
}
_UNSAVED_ACTIONS: Mapping[int | str, KeyAction] = {
    "w": SaveAndSwitch(),
    "n": DiscardAndSwitch(),
    ESCAPE: CloseOverlay(),
}
_DELETE_ACTIONS: Mapping[int | str, KeyAction] = {
    "y": ConfirmDelete(),
    "n": CloseOverlay(),
    ESCAPE: CloseOverlay(),
}
_UPDATE_ACTIONS: Mapping[int | str, KeyAction] = {
    "y": ConfirmUpdate(),
    "n": CloseOverlay(),
    ESCAPE: CloseOverlay(),
}
_EDITOR_ACTIONS: Mapping[int | str, KeyAction] = {
    curses.KEY_UP: MoveSelection(-1),
    curses.KEY_DOWN: MoveSelection(1),
    "n": NewSwap(),
    "r": RenameSelected(),
    "x": DeleteSelected(),
    curses.KEY_DC: DeleteSelected(),
    ESCAPE: CloseOverlay(),
    "e": CloseOverlay(),
}
_PICKER_ACTIONS: Mapping[int | str, KeyAction] = {
    curses.KEY_UP: MoveSelection(-1),
    curses.KEY_DOWN: MoveSelection(1),
    **dict.fromkeys(ENTER_KEYS, ChooseSelected()),
    ESCAPE: CloseOverlay(),
}
_KEYS_ACTIONS: Mapping[int | str, KeyAction] = {
    ESCAPE: CloseOverlay(),
    "?": CloseOverlay(),
}
_LETTER_ACTIONS: Mapping[str, KeyAction] = {
    " ": FlipMaster(),
    "q": Quit(),
    "s": FlipSpeed(),
    "z": StepSpeed(Stick.LEFT, up=False),
    "x": StepSpeed(Stick.LEFT, up=True),
    "c": StepSpeed(Stick.RIGHT, up=False),
    "v": StepSpeed(Stick.RIGHT, up=True),
    "Z": StepDeadzone(Stick.LEFT, up=False),
    "X": StepDeadzone(Stick.LEFT, up=True),
    "C": StepDeadzone(Stick.RIGHT, up=False),
    "V": StepDeadzone(Stick.RIGHT, up=True),
    "w": SaveProfile(),
    "r": Reload(),
    "o": FlipOnLoad(),
    "p": OpenProfiles(),
    "?": ShowKeys(),
    "U": RequestUpdate(),
    "e": OpenSwaps(),
}
TICK_S = 0.05


COLOR_PAIRS: Mapping[int, tuple[int, int]] = {
    1: (curses.COLOR_CYAN, -1),
    2: (curses.COLOR_GREEN, -1),
    3: (curses.COLOR_YELLOW, -1),
    4: (curses.COLOR_RED, -1),
    5: (curses.COLOR_BLACK, curses.COLOR_CYAN),
}
"""Color pair number → (foreground, background); -1 is the terminal default."""
_COLOR_ATTRIBUTES: Mapping[Style, tuple[int, int]] = {
    Style.NORMAL: (0, curses.A_NORMAL),
    Style.STRONG: (0, curses.A_BOLD),
    Style.DIM: (0, curses.A_DIM),
    Style.TITLE: (1, curses.A_BOLD),
    Style.KEY: (1, curses.A_BOLD),
    Style.ACCENT: (1, curses.A_NORMAL),
    Style.BORDER: (0, curses.A_DIM),
    Style.ON: (2, curses.A_BOLD),
    Style.OFF: (0, curses.A_DIM),
    Style.WARN: (3, curses.A_NORMAL),
    Style.ERROR: (4, curses.A_BOLD),
    Style.SUCCESS: (2, curses.A_NORMAL),
    Style.SELECTED: (5, curses.A_NORMAL),
}
_PLAIN_ATTRIBUTES: Mapping[Style, tuple[int, int]] = {
    Style.NORMAL: (0, curses.A_NORMAL),
    Style.STRONG: (0, curses.A_BOLD),
    Style.DIM: (0, curses.A_DIM),
    Style.TITLE: (0, curses.A_BOLD),
    Style.KEY: (0, curses.A_BOLD),
    Style.ACCENT: (0, curses.A_NORMAL),
    Style.BORDER: (0, curses.A_DIM),
    Style.ON: (0, curses.A_BOLD),
    Style.OFF: (0, curses.A_DIM),
    Style.WARN: (0, curses.A_BOLD),
    Style.ERROR: (0, curses.A_BOLD),
    Style.SUCCESS: (0, curses.A_BOLD),
    Style.SELECTED: (0, curses.A_REVERSE),
}


def colors_enabled(env: Mapping[str, str], *, has_colors: bool) -> bool:
    """Whether to draw with colors: the terminal has them and ``NO_COLOR`` is unset or empty."""
    return has_colors and not env.get("NO_COLOR")


def style_attributes(*, colors: bool) -> Mapping[Style, tuple[int, int]]:
    """Style → (color pair number, attribute bits)."""
    return _COLOR_ATTRIBUTES if colors else _PLAIN_ATTRIBUTES


def monotonic_ms() -> int:
    """Monotonic clock in milliseconds."""
    return time.monotonic_ns() // 1_000_000


def run(session: Session, clock: Callable[[], int] = monotonic_ms) -> None:
    """Run the curses loop until a quit key is pressed."""
    curses.wrapper(_loop, session, clock)


def _loop(window: curses.window, session: Session, clock: Callable[[], int]) -> None:
    # curs_set raises curses.error on terminals that cannot hide the cursor.
    with suppress(curses.error):
        curses.curs_set(0)
    curses.set_escdelay(ESCAPE_DELAY_MS)
    attributes = _start_colors()
    window.nodelay(True)
    stdin = sys.stdin.fileno()
    session.on_tick(clock())
    _draw(window, session.screen, attributes)
    while not session.quit_requested:
        pad = session.fileno()
        watched = [stdin] if pad is None else [stdin, pad]
        readable, _, _ = select.select(watched, [], [], TICK_S)
        now_ms = clock()
        if pad is not None and pad in readable:
            session.on_readable(now_ms)
        for key in _pending_keys(window):
            action = key_action(key, session.screen.overlay)
            if action is not None:
                session.on_key(action, now_ms)
        session.on_tick(now_ms)
        _draw(window, session.screen, attributes)


def _start_colors() -> Mapping[Style, int]:
    """Set up the color pairs when colors are on; return the curses attribute of each style."""
    has_colors = curses.has_colors()
    background = curses.COLOR_BLACK
    if has_colors:
        # curses.wrapper starts colors; use_default_colors makes pair 0 the terminal's own colors.
        # It raises curses.error on terminals without default colors.
        with suppress(curses.error):
            curses.use_default_colors()
            background = -1
    colors = colors_enabled(os.environ, has_colors=has_colors)
    if colors:
        for number, (foreground, back) in COLOR_PAIRS.items():
            curses.init_pair(number, foreground, background if back == -1 else back)
    return {
        style: curses.color_pair(pair) | bits
        for style, (pair, bits) in style_attributes(colors=colors).items()
    }


def _draw(window: curses.window, model: ScreenModel, attributes: Mapping[Style, int]) -> None:
    """Draw the screen at the current window size."""
    height, width = window.getmaxyx()
    window.erase()
    for row, spans in enumerate(render(model, width, height)):
        col = 0
        for span in spans:
            # addstr raises curses.error when the text reaches the last cell of the window.
            with suppress(curses.error):
                window.addstr(row, col, span.text, attributes[span.style])
            col += cell_width(span.text)
    window.refresh()


def _pending_keys(window: curses.window) -> Iterator[int | str]:
    """The keys waiting in the input queue."""
    while True:
        # get_wch raises curses.error when no key is waiting (nodelay mode).
        try:
            yield window.get_wch()
        except curses.error:
            return


def key_action(key: int | str, overlay: Overlay | None) -> KeyAction | None:
    """Return the action of a ``get_wch`` key for the open overlay, or ``None`` for keys without one."""
    match overlay:
        case None:
            return _main_action(key)
        case ProfileList():
            return _LIST_ACTIONS.get(key)
        case UnsavedPrompt():
            return _UNSAVED_ACTIONS.get(key)
        case NameEntry() | LabelEntry():
            return _name_action(key)
        case DeletePrompt() | SwapDeletePrompt():
            return _DELETE_ACTIONS.get(key)
        case KeysHelp():
            return _KEYS_ACTIONS.get(key)
        case UpdatePrompt():
            return _UPDATE_ACTIONS.get(key)
        case SwapEditor():
            return _EDITOR_ACTIONS.get(key)
        case ControlPicker():
            return _PICKER_ACTIONS.get(key)
        case _:
            assert_never(overlay)


def _main_action(key: int | str) -> KeyAction | None:
    if not isinstance(key, str):
        return None
    if "1" <= key <= "9" and len(key) == 1:
        return FlipSwap(int(key) - 1)
    return _LETTER_ACTIONS.get(key)


def _name_action(key: int | str) -> KeyAction | None:
    if key in ENTER_KEYS:
        return ConfirmName()
    if key in BACKSPACE_KEYS:
        return DeleteText()
    if key == ESCAPE:
        return CloseOverlay()
    if isinstance(key, str) and key.isprintable():
        return TypeText(key)
    return None
