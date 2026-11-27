import errno
import os

import pytest
from evdev import InputDevice, UInput, ecodes

from controller_layout_swapper.controls import Button, Trigger
from controller_layout_swapper.device import Disconnected, PhysicalPad, find_pad, find_pads
from controller_layout_swapper.events import ButtonEvent, TriggerEvent
from tests.devices import read_pad


def source_path(source_pad: UInput) -> str:
    return os.fsdecode(source_pad.device.path)


def test_open_grabs_the_device(source_pad: UInput) -> None:
    pad = PhysicalPad.open(source_path(source_pad))
    other = InputDevice(source_path(source_pad))
    try:
        with pytest.raises(OSError, match="busy") as raised:
            other.grab()
        assert raised.value.errno == errno.EBUSY
    finally:
        other.close()
        pad.close()


def test_read_returns_pad_events_normalized_by_the_device_range(source_pad: UInput) -> None:
    pad = PhysicalPad.open(source_path(source_pad))
    try:
        assert pad.name == "controller-layout-swapper test source pad"
        assert pad.path == source_path(source_pad)
        source_pad.write(ecodes.EV_KEY, ecodes.BTN_A, 1)
        source_pad.write(ecodes.EV_ABS, ecodes.ABS_RZ, 200)
        source_pad.syn()
        assert read_pad(pad, 2) == [
            ButtonEvent(Button.A, pressed=True),
            TriggerEvent(Trigger.RT, 50),
        ]
    finally:
        pad.close()


def test_read_returns_disconnected_after_the_device_is_removed(source_pad: UInput) -> None:
    pad = PhysicalPad.open(source_path(source_pad))
    try:
        source_pad.close()
        assert read_pad(pad, 1) == Disconnected()
    finally:
        pad.close()


def test_find_pads_does_not_list_a_uinput_pad(source_pad: UInput) -> None:
    assert source_path(source_pad) not in find_pads()


def test_find_pad_returns_the_first_candidate_or_none() -> None:
    candidates = find_pads()
    assert find_pad() == (candidates[0] if candidates else None)
