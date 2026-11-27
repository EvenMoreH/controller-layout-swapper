"""Terminal user interface."""

import curses
import select
import sys
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import suppress
from typing import assert_never

from controller_layout_swapper.app import (
    CloseOverlay,
    ConfirmDelete,
    ConfirmName,
    Connected,
    DeletePrompt,
    DeleteSelected,
    DeleteText,
    DiscardAndSwitch,
    FlipMaster,
    FlipOnLoad,
    FlipSpeed,
    FlipSwap,
    KeyAction,
    ListEntry,
    LoadSelected,
    MoveSelection,
    NameEntry,
    NewProfile,
    OpenProfiles,
    Overlay,
    ProfileList,
    Quit,
    Reload,
    RenameSelected,
    SaveAndSwitch,
    SaveProfile,
    ScreenModel,
    Session,
    SetDefaultSelected,
    StepDeadzone,
    StepSpeed,
    TypeText,
    UnsavedPrompt,
    Waiting,
)
from controller_layout_swapper.controls import Stick
from controller_layout_swapper.profile import StickSpeed

TITLE = "Controller Layout Swapper"
KEYS_HELP = (
    "space: master  1-9: toggle swap  s: speed  w: save  r: reload  q: quit",
    "z/x: left speed -/+  c/v: right speed -/+  with Shift: dead zone -/+",
    "p: profiles  o: on at load",
)
LIST_HELP = "Profiles  Enter: load  d: default  n: new  r: rename  x: delete  Esc: close"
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
}
TICK_S = 0.05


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
    window.nodelay(True)
    stdin = sys.stdin.fileno()
    session.on_tick(clock())
    _draw(window, render(session.screen))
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
        _draw(window, render(session.screen))


def _draw(window: curses.window, lines: list[str]) -> None:
    window.erase()
    height, width = window.getmaxyx()
    for row, line in enumerate(lines[:height]):
        # addnstr raises curses.error when the text reaches the last cell of the window.
        with suppress(curses.error):
            window.addnstr(row, 0, line, max(width - 1, 0))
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
        case NameEntry():
            return _name_action(key)
        case DeletePrompt():
            return _DELETE_ACTIONS.get(key)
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


def render(model: ScreenModel) -> list[str]:
    """Return the screen lines for ``model``."""
    match model.device:
        case Connected(name=name, path=path):
            device = f"{name} ({path})"
        case Waiting():
            device = "waiting for controller"
        case _:
            assert_never(model.device)
    swaps = [
        f"  {number} [{'x' if enabled else ' '}] {label}"
        for number, (label, enabled) in enumerate(model.swaps, start=1)
    ] or ["  (no swaps in profile)"]
    speed = model.speed
    left, right = _stick_speed_text(speed.left), _stick_speed_text(speed.right)
    return [
        TITLE,
        f"Device:  {device}",
        f"Profile: {model.profile_name}  Master: {'ON' if model.master else 'OFF'}",
        _file_line(model),
        *swaps,
        f"Speed:   {'ON' if speed.enabled else 'OFF'}  left {left}  right {right}",
        f"Hold L3 + R3 for {model.hold_ms / 1000:.1f} s to switch.",
        *KEYS_HELP,
        model.message,
        *_overlay_lines(model.overlay),
    ]


def _file_line(model: ScreenModel) -> str:
    if model.profile_file is None:
        return "File:    -"
    default = " (default)" if model.default else ""
    unsaved = "  * unsaved changes" if model.unsaved else ""
    on_load = "ON" if model.on_load else "OFF"
    return f"File:    {model.profile_file}{default}  On at load: {on_load}{unsaved}"


def _overlay_lines(overlay: Overlay | None) -> list[str]:
    match overlay:
        case None:
            return []
        case ProfileList(entries=entries, selected=selected):
            lines = [
                _list_line(entry, selected=index == selected) for index, entry in enumerate(entries)
            ]
            return [LIST_HELP, *(lines or ["    (no profiles)"])]
        case UnsavedPrompt(profile_name=name, target_name=target):
            line = (
                f"{name} has unsaved changes.  w: save and load {target}"
                f"  n: discard and load {target}  Esc: back"
            )
            return [line]
        case NameEntry(text=text, renaming=None):
            return [f"New profile name: {text}_   Enter: create  Esc: back"]
        case NameEntry(text=text, renaming=file):
            return [f"New name for {file}: {text}_   Enter: rename  Esc: back"]
        case DeletePrompt(file=file, name=name):
            return [f"Move {name} ({file}) to the trash?  y: yes  Esc: no"]
        case _:
            assert_never(overlay)


def _list_line(entry: ListEntry, *, selected: bool) -> str:
    pointer = "  >" if selected else "   "
    if not entry.loadable:
        return f"{pointer} ! {entry.file}: {entry.label}"
    marks = (" (active)" if entry.active else "") + (" (default)" if entry.default else "")
    return f"{pointer} {entry.label}  [{entry.file}]{marks}"


def _stick_speed_text(speed: StickSpeed) -> str:
    if speed.deadzone > 0:
        return f"{speed.factor:.2f} (dead zone {speed.deadzone:.2f})"
    return f"{speed.factor:.2f}"
