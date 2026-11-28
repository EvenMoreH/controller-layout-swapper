import curses

import pytest

from controller_layout_swapper.app import (
    CloseOverlay,
    ConfirmDelete,
    ConfirmName,
    ConfirmUpdate,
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
    RequestUpdate,
    SaveAndSwitch,
    SaveProfile,
    SetDefaultSelected,
    ShowKeys,
    StepDeadzone,
    StepSpeed,
    TypeText,
    UnsavedPrompt,
    UpdatePrompt,
)
from controller_layout_swapper.controls import Stick
from controller_layout_swapper.tui import COLOR_PAIRS, colors_enabled, key_action, style_attributes
from controller_layout_swapper.view import Style


@pytest.mark.parametrize(
    ("key", "action"),
    [
        (" ", FlipMaster()),
        ("1", FlipSwap(0)),
        ("5", FlipSwap(4)),
        ("9", FlipSwap(8)),
        ("q", Quit()),
        ("s", FlipSpeed()),
        ("z", StepSpeed(Stick.LEFT, up=False)),
        ("x", StepSpeed(Stick.LEFT, up=True)),
        ("c", StepSpeed(Stick.RIGHT, up=False)),
        ("v", StepSpeed(Stick.RIGHT, up=True)),
        ("Z", StepDeadzone(Stick.LEFT, up=False)),
        ("X", StepDeadzone(Stick.LEFT, up=True)),
        ("C", StepDeadzone(Stick.RIGHT, up=False)),
        ("V", StepDeadzone(Stick.RIGHT, up=True)),
        ("r", Reload()),
        ("w", SaveProfile()),
        ("o", FlipOnLoad()),
        ("p", OpenProfiles()),
        ("?", ShowKeys()),
        ("U", RequestUpdate()),
    ],
)
def test_key_action_maps_main_screen_keys(key: str, action: KeyAction) -> None:
    assert key_action(key, None) == action


@pytest.mark.parametrize(
    "key", ["0", "a", "Q", "n", "m", "W", "u", "\n", "\x1b", curses.KEY_UP, 410]
)
def test_key_action_returns_none_for_other_main_screen_keys(key: int | str) -> None:
    assert key_action(key, None) is None


LIST = ProfileList(entries=(), selected=0)
PROMPT = UnsavedPrompt(profile_name="A", target_name="B")
ENTRY = NameEntry(text="", renaming=None, file="")
DELETE = DeletePrompt(file="b.toml", name="B")
KEYS = KeysHelp()
UPDATE = UpdatePrompt(version="0.2.0 (dbd838a)")


@pytest.mark.parametrize(
    ("overlay", "key", "action"),
    [
        (LIST, curses.KEY_UP, MoveSelection(-1)),
        (LIST, curses.KEY_DOWN, MoveSelection(1)),
        (LIST, "\n", LoadSelected()),
        (LIST, "\r", LoadSelected()),
        (LIST, curses.KEY_ENTER, LoadSelected()),
        (LIST, "d", SetDefaultSelected()),
        (LIST, "n", NewProfile()),
        (LIST, "r", RenameSelected()),
        (LIST, "x", DeleteSelected()),
        (LIST, curses.KEY_DC, DeleteSelected()),
        (LIST, "\x1b", CloseOverlay()),
        (LIST, "p", CloseOverlay()),
        (PROMPT, "w", SaveAndSwitch()),
        (PROMPT, "n", DiscardAndSwitch()),
        (PROMPT, "\x1b", CloseOverlay()),
        (ENTRY, "a", TypeText("a")),
        (ENTRY, "ł", TypeText("ł")),
        (ENTRY, " ", TypeText(" ")),
        (ENTRY, "q", TypeText("q")),
        (ENTRY, curses.KEY_BACKSPACE, DeleteText()),
        (ENTRY, "\x7f", DeleteText()),
        (ENTRY, "\b", DeleteText()),
        (ENTRY, "\n", ConfirmName()),
        (ENTRY, "\x1b", CloseOverlay()),
        (DELETE, "y", ConfirmDelete()),
        (DELETE, "n", CloseOverlay()),
        (DELETE, "\x1b", CloseOverlay()),
        (KEYS, "\x1b", CloseOverlay()),
        (KEYS, "?", CloseOverlay()),
        (UPDATE, "y", ConfirmUpdate()),
        (UPDATE, "n", CloseOverlay()),
        (UPDATE, "\x1b", CloseOverlay()),
    ],
)
def test_key_action_maps_overlay_keys(overlay: Overlay, key: int | str, action: KeyAction) -> None:
    assert key_action(key, overlay) == action


@pytest.mark.parametrize(
    ("overlay", "key"),
    [
        (LIST, " "),
        (LIST, "1"),
        (LIST, "q"),
        (LIST, "w"),
        (PROMPT, "y"),
        (PROMPT, "1"),
        (ENTRY, "\t"),
        (ENTRY, curses.KEY_UP),
        (DELETE, "x"),
        (DELETE, "\n"),
        (KEYS, "q"),
        (KEYS, " "),
        (KEYS, "p"),
        (KEYS, "\n"),
        (UPDATE, "U"),
        (UPDATE, "Y"),
        (UPDATE, "q"),
        (UPDATE, "\n"),
        (UPDATE, " "),
    ],
)
def test_key_action_returns_none_for_other_overlay_keys(overlay: Overlay, key: int | str) -> None:
    assert key_action(key, overlay) is None


@pytest.mark.parametrize(
    ("env", "has_colors", "enabled"),
    [
        ({}, True, True),
        ({"NO_COLOR": ""}, True, True),
        ({"NO_COLOR": "1"}, True, False),
        ({}, False, False),
    ],
)
def test_colors_follow_the_terminal_and_no_color(
    env: dict[str, str], *, has_colors: bool, enabled: bool
) -> None:
    assert colors_enabled(env, has_colors=has_colors) is enabled


def test_color_pairs() -> None:
    assert COLOR_PAIRS == {
        1: (curses.COLOR_CYAN, -1),
        2: (curses.COLOR_GREEN, -1),
        3: (curses.COLOR_YELLOW, -1),
        4: (curses.COLOR_RED, -1),
        5: (curses.COLOR_BLACK, curses.COLOR_CYAN),
    }


BOLD, DIM, REVERSE = curses.A_BOLD, curses.A_DIM, curses.A_REVERSE


def test_style_attributes_with_colors() -> None:
    assert style_attributes(colors=True) == {
        Style.NORMAL: (0, 0),
        Style.STRONG: (0, BOLD),
        Style.DIM: (0, DIM),
        Style.TITLE: (1, BOLD),
        Style.KEY: (1, BOLD),
        Style.ACCENT: (1, 0),
        Style.BORDER: (0, DIM),
        Style.ON: (2, BOLD),
        Style.OFF: (0, DIM),
        Style.WARN: (3, 0),
        Style.ERROR: (4, BOLD),
        Style.SUCCESS: (2, 0),
        Style.SELECTED: (5, 0),
    }


def test_style_attributes_without_colors() -> None:
    assert style_attributes(colors=False) == {
        Style.NORMAL: (0, 0),
        Style.STRONG: (0, BOLD),
        Style.DIM: (0, DIM),
        Style.TITLE: (0, BOLD),
        Style.KEY: (0, BOLD),
        Style.ACCENT: (0, 0),
        Style.BORDER: (0, DIM),
        Style.ON: (0, BOLD),
        Style.OFF: (0, DIM),
        Style.WARN: (0, BOLD),
        Style.ERROR: (0, BOLD),
        Style.SUCCESS: (0, BOLD),
        Style.SELECTED: (0, REVERSE),
    }
