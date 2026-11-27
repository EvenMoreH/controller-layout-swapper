import pytest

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
    StepDeadzone,
    StepSpeed,
    Waiting,
)
from controller_layout_swapper.controls import Stick
from controller_layout_swapper.profile import DEFAULT_SPEED, SpeedSettings, StickSpeed
from controller_layout_swapper.tui import key_action, render


@pytest.mark.parametrize(
    ("key", "action"),
    [
        (ord(" "), FlipMaster()),
        (ord("1"), FlipSwap(0)),
        (ord("5"), FlipSwap(4)),
        (ord("9"), FlipSwap(8)),
        (ord("q"), Quit()),
        (ord("s"), FlipSpeed()),
        (ord("z"), StepSpeed(Stick.LEFT, up=False)),
        (ord("x"), StepSpeed(Stick.LEFT, up=True)),
        (ord("c"), StepSpeed(Stick.RIGHT, up=False)),
        (ord("v"), StepSpeed(Stick.RIGHT, up=True)),
        (ord("Z"), StepDeadzone(Stick.LEFT, up=False)),
        (ord("X"), StepDeadzone(Stick.LEFT, up=True)),
        (ord("C"), StepDeadzone(Stick.RIGHT, up=False)),
        (ord("V"), StepDeadzone(Stick.RIGHT, up=True)),
        (ord("r"), Reload()),
        (ord("w"), SaveSpeed()),
    ],
)
def test_key_action_maps_space_digits_and_letters(key: int, action: KeyAction) -> None:
    assert key_action(key) == action


@pytest.mark.parametrize(
    "key", [ord("0"), ord("a"), ord("Q"), ord("n"), ord("m"), ord("W"), -1, 410]
)
def test_key_action_returns_none_for_other_keys(key: int) -> None:
    assert key_action(key) is None


def test_render_connected_screen() -> None:
    model = ScreenModel(
        device=Connected("8BitDo Ultimate 2C Wireless Controller", "/dev/input/event28"),
        profile_name="One-hand (right)",
        master=True,
        swaps=(("Sticks", True), ("LT / RB", False)),
        speed=SpeedSettings(enabled=True, left=StickSpeed(1.0, 0.0), right=StickSpeed(0.6, 0.25)),
        hold_ms=1000,
        message="Controller connected: 8BitDo Ultimate 2C Wireless Controller",
    )
    assert render(model) == [
        "Controller Layout Swapper",
        "Device:  8BitDo Ultimate 2C Wireless Controller (/dev/input/event28)",
        "Profile: One-hand (right)  Master: ON",
        "  1 [x] Sticks",
        "  2 [ ] LT / RB",
        "Speed:   ON  left 1.00  right 0.60 (dead zone 0.25)",
        "Hold L3 + R3 for 1.0 s to switch.",
        "space: master  1-9: toggle swap  s: speed  w: save speed  r: reload  q: quit",
        "z/x: left speed -/+  c/v: right speed -/+  with Shift: dead zone -/+",
        "Controller connected: 8BitDo Ultimate 2C Wireless Controller",
    ]


def test_render_waiting_screen_without_swaps() -> None:
    model = ScreenModel(
        device=Waiting(),
        profile_name="Empty",
        master=False,
        swaps=(),
        speed=DEFAULT_SPEED,
        hold_ms=1500,
        message="",
    )
    assert render(model) == [
        "Controller Layout Swapper",
        "Device:  waiting for controller",
        "Profile: Empty  Master: OFF",
        "  (no swaps in profile)",
        "Speed:   OFF  left 1.00  right 1.00",
        "Hold L3 + R3 for 1.5 s to switch.",
        "space: master  1-9: toggle swap  s: speed  w: save speed  r: reload  q: quit",
        "z/x: left speed -/+  c/v: right speed -/+  with Shift: dead zone -/+",
        "",
    ]
