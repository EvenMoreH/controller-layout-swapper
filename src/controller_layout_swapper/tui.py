"""Terminal user interface."""

import curses
import select
import sys
import time
from collections.abc import Callable, Mapping
from contextlib import suppress
from typing import assert_never

from controller_layout_swapper.app import (
    Connected,
    FlipMaster,
    FlipSpeed,
    FlipSwap,
    KeyAction,
    Quit,
    Reload,
    SaveSpeed,
    ScreenModel,
    Session,
    StepDeadzone,
    StepSpeed,
    Waiting,
)
from controller_layout_swapper.controls import Stick
from controller_layout_swapper.profile import StickSpeed

TITLE = "Controller Layout Swapper"
KEYS_HELP = (
    "space: master  1-9: toggle swap  s: speed  w: save speed  r: reload  q: quit",
    "z/x: left speed -/+  c/v: right speed -/+  with Shift: dead zone -/+",
)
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
    "w": SaveSpeed(),
    "r": Reload(),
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
        while (key := window.getch()) != -1:
            action = key_action(key)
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


def key_action(key: int) -> KeyAction | None:
    """Return the action of a curses key code, or ``None`` for keys without one."""
    if ord("1") <= key <= ord("9"):
        return FlipSwap(key - ord("1"))
    if 0 <= key < 0x110000:
        return _LETTER_ACTIONS.get(chr(key))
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
        *swaps,
        f"Speed:   {'ON' if speed.enabled else 'OFF'}  left {left}  right {right}",
        f"Hold L3 + R3 for {model.hold_ms / 1000:.1f} s to switch.",
        *KEYS_HELP,
        model.message,
    ]


def _stick_speed_text(speed: StickSpeed) -> str:
    if speed.deadzone > 0:
        return f"{speed.factor:.2f} (dead zone {speed.deadzone:.2f})"
    return f"{speed.factor:.2f}"
