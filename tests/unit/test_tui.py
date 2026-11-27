import pytest

from controller_layout_swapper.app import (
    Connected,
    FlipMaster,
    FlipSwap,
    KeyAction,
    Quit,
    ScreenModel,
    Waiting,
)
from controller_layout_swapper.tui import key_action, render


@pytest.mark.parametrize(
    ("key", "action"),
    [
        (ord(" "), FlipMaster()),
        (ord("1"), FlipSwap(0)),
        (ord("5"), FlipSwap(4)),
        (ord("9"), FlipSwap(8)),
        (ord("q"), Quit()),
    ],
)
def test_key_action_maps_space_digits_and_q(key: int, action: KeyAction) -> None:
    assert key_action(key) == action


@pytest.mark.parametrize("key", [ord("0"), ord("a"), ord("Q"), -1, 410])
def test_key_action_returns_none_for_other_keys(key: int) -> None:
    assert key_action(key) is None


def test_render_connected_screen() -> None:
    model = ScreenModel(
        device=Connected("8BitDo Ultimate 2C Wireless Controller", "/dev/input/event28"),
        profile_name="One-hand (right)",
        master=True,
        swaps=(("Sticks", True), ("LT / RB", False)),
        hold_ms=1000,
        message="Controller connected: 8BitDo Ultimate 2C Wireless Controller",
    )
    assert render(model) == [
        "Controller Layout Swapper",
        "Device:  8BitDo Ultimate 2C Wireless Controller (/dev/input/event28)",
        "Profile: One-hand (right)  Master: ON",
        "  1 [x] Sticks",
        "  2 [ ] LT / RB",
        "Hold L3 + R3 for 1.0 s to switch.",
        "space: master  1-9: toggle swap  q: quit",
        "Controller connected: 8BitDo Ultimate 2C Wireless Controller",
    ]


def test_render_waiting_screen_without_swaps() -> None:
    model = ScreenModel(
        device=Waiting(),
        profile_name="Empty",
        master=False,
        swaps=(),
        hold_ms=1500,
        message="",
    )
    assert render(model) == [
        "Controller Layout Swapper",
        "Device:  waiting for controller",
        "Profile: Empty  Master: OFF",
        "  (no swaps in profile)",
        "Hold L3 + R3 for 1.5 s to switch.",
        "space: master  1-9: toggle swap  q: quit",
        "",
    ]
