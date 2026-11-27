import curses
from dataclasses import replace

import pytest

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
    SetDefaultSelected,
    StepDeadzone,
    StepSpeed,
    TypeText,
    UnsavedPrompt,
    Waiting,
)
from controller_layout_swapper.controls import Stick
from controller_layout_swapper.profile import DEFAULT_SPEED, SpeedSettings, StickSpeed
from controller_layout_swapper.tui import key_action, render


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
    ],
)
def test_key_action_maps_main_screen_keys(key: str, action: KeyAction) -> None:
    assert key_action(key, None) == action


@pytest.mark.parametrize("key", ["0", "a", "Q", "n", "m", "W", "\n", "\x1b", curses.KEY_UP, 410])
def test_key_action_returns_none_for_other_main_screen_keys(key: int | str) -> None:
    assert key_action(key, None) is None


LIST = ProfileList(entries=(), selected=0)
PROMPT = UnsavedPrompt(profile_name="A", target_name="B")
ENTRY = NameEntry(text="", renaming=None)
DELETE = DeletePrompt(file="b.toml", name="B")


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
    ],
)
def test_key_action_returns_none_for_other_overlay_keys(overlay: Overlay, key: int | str) -> None:
    assert key_action(key, overlay) is None


def test_render_connected_screen() -> None:
    model = ScreenModel(
        device=Connected("8BitDo Ultimate 2C Wireless Controller", "/dev/input/event28"),
        profile_name="One-hand (right)",
        profile_file="one-hand-right.toml",
        master=True,
        on_load=True,
        default=True,
        unsaved=False,
        swaps=(("Sticks", True), ("LT / RB", False)),
        speed=SpeedSettings(enabled=True, left=StickSpeed(1.0, 0.0), right=StickSpeed(0.6, 0.25)),
        hold_ms=1000,
        message="Controller connected: 8BitDo Ultimate 2C Wireless Controller",
        overlay=None,
    )
    assert render(model) == [
        "Controller Layout Swapper",
        "Device:  8BitDo Ultimate 2C Wireless Controller (/dev/input/event28)",
        "Profile: One-hand (right)  Master: ON",
        "File:    one-hand-right.toml (default)  On at load: ON",
        "  1 [x] Sticks",
        "  2 [ ] LT / RB",
        "Speed:   ON  left 1.00  right 0.60 (dead zone 0.25)",
        "Hold L3 + R3 for 1.0 s to switch.",
        "space: master  1-9: toggle swap  s: speed  w: save  r: reload  q: quit",
        "z/x: left speed -/+  c/v: right speed -/+  with Shift: dead zone -/+",
        "p: profiles  o: on at load",
        "Controller connected: 8BitDo Ultimate 2C Wireless Controller",
    ]


def test_render_waiting_screen_without_swaps() -> None:
    model = ScreenModel(
        device=Waiting(),
        profile_name="Empty",
        profile_file="empty.toml",
        master=False,
        on_load=False,
        default=False,
        unsaved=False,
        swaps=(),
        speed=DEFAULT_SPEED,
        hold_ms=1500,
        message="",
        overlay=None,
    )
    assert render(model) == [
        "Controller Layout Swapper",
        "Device:  waiting for controller",
        "Profile: Empty  Master: OFF",
        "File:    empty.toml  On at load: OFF",
        "  (no swaps in profile)",
        "Speed:   OFF  left 1.00  right 1.00",
        "Hold L3 + R3 for 1.5 s to switch.",
        "space: master  1-9: toggle swap  s: speed  w: save  r: reload  q: quit",
        "z/x: left speed -/+  c/v: right speed -/+  with Shift: dead zone -/+",
        "p: profiles  o: on at load",
        "",
    ]


MODEL = ScreenModel(
    device=Waiting(),
    profile_name="A",
    profile_file="a.toml",
    master=True,
    on_load=True,
    default=False,
    unsaved=False,
    swaps=(),
    speed=DEFAULT_SPEED,
    hold_ms=1000,
    message="",
    overlay=None,
)


def test_render_marks_unsaved_changes_and_no_profile() -> None:
    assert (
        render(replace(MODEL, unsaved=True))[3]
        == "File:    a.toml  On at load: ON  * unsaved changes"
    )
    assert render(replace(MODEL, profile_name="No profile", profile_file=None))[2:4] == [
        "Profile: No profile  Master: ON",
        "File:    -",
    ]


def test_render_the_profile_list_below_the_main_screen() -> None:
    entries = (
        ListEntry("b.toml", "B", active=False, default=True, loadable=True),
        ListEntry("broken.toml", "/p/broken.toml: invalid TOML", False, False, False),
        ListEntry("one-hand.toml", "One-hand", active=True, default=False, loadable=True),
    )
    lines = render(replace(MODEL, overlay=ProfileList(entries, selected=1)))
    assert lines[-4:] == [
        "Profiles  Enter: load  d: default  n: new  r: rename  x: delete  Esc: close",
        "    B  [b.toml] (default)",
        "  > ! broken.toml: /p/broken.toml: invalid TOML",
        "    One-hand  [one-hand.toml] (active)",
    ]


def test_render_an_empty_profile_list() -> None:
    lines = render(replace(MODEL, overlay=ProfileList((), 0)))
    assert lines[-2:] == [
        "Profiles  Enter: load  d: default  n: new  r: rename  x: delete  Esc: close",
        "    (no profiles)",
    ]


@pytest.mark.parametrize(
    ("overlay", "line"),
    [
        (
            UnsavedPrompt("A", "B"),
            "A has unsaved changes.  w: save and load B  n: discard and load B  Esc: back",
        ),
        (NameEntry("Snow", None), "New profile name: Snow_   Enter: create  Esc: back"),
        (NameEntry("Bee", "b.toml"), "New name for b.toml: Bee_   Enter: rename  Esc: back"),
        (DeletePrompt("b.toml", "B"), "Move B (b.toml) to the trash?  y: yes  Esc: no"),
    ],
)
def test_render_prompts_and_the_name_entry(overlay: Overlay, line: str) -> None:
    assert render(replace(MODEL, overlay=overlay))[-1] == line
