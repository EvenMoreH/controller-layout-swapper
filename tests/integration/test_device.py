import errno
import os

import pytest
from evdev import InputDevice, UInput, ecodes

from controller_layout_swapper.controls import Button, DpadAxis, StickAxis, Trigger
from controller_layout_swapper.device import Disconnected, PhysicalPad, find_pad, find_pads
from controller_layout_swapper.events import ButtonEvent, DpadEvent, StickEvent, TriggerEvent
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
    assert source_path(source_pad) not in [pad.path for pad in find_pads()]


def test_find_pads_reports_name_and_ids_of_each_candidate() -> None:
    for pad in find_pads():
        device = InputDevice(pad.path)
        try:
            assert (pad.name, pad.vendor, pad.product) == (
                device.name,
                device.info.vendor,
                device.info.product,
            )
        finally:
            device.close()


def test_find_pad_returns_the_first_candidate_or_none() -> None:
    candidates = find_pads()
    assert find_pad() == (candidates[0].path if candidates else None)


def test_state_reports_held_buttons_released_buttons_and_axis_values(source_pad: UInput) -> None:
    source_pad.write(ecodes.EV_KEY, ecodes.BTN_A, 1)
    source_pad.write(ecodes.EV_KEY, ecodes.BTN_THUMBR, 1)
    source_pad.write(ecodes.EV_ABS, ecodes.ABS_X, -20000)
    source_pad.write(ecodes.EV_ABS, ecodes.ABS_RZ, 1023)
    source_pad.write(ecodes.EV_ABS, ecodes.ABS_HAT0Y, 1)
    source_pad.syn()
    pad = PhysicalPad.open(source_path(source_pad))
    try:
        assert pad.state() == (
            ButtonEvent(Button.A, pressed=True),
            ButtonEvent(Button.B, pressed=False),
            ButtonEvent(Button.X, pressed=False),
            ButtonEvent(Button.Y, pressed=False),
            ButtonEvent(Button.LB, pressed=False),
            ButtonEvent(Button.RB, pressed=False),
            ButtonEvent(Button.BACK, pressed=False),
            ButtonEvent(Button.START, pressed=False),
            ButtonEvent(Button.GUIDE, pressed=False),
            ButtonEvent(Button.L3, pressed=False),
            ButtonEvent(Button.R3, pressed=True),
            StickEvent(StickAxis.LX, -20000),
            StickEvent(StickAxis.LY, 0),
            StickEvent(StickAxis.RX, 0),
            StickEvent(StickAxis.RY, 0),
            TriggerEvent(Trigger.LT, 0),
            TriggerEvent(Trigger.RT, 255),
            DpadEvent(DpadAxis.X, 0),
            DpadEvent(DpadAxis.Y, 1),
        )
    finally:
        pad.close()


def test_read_after_a_kernel_buffer_overflow_reports_the_current_state(source_pad: UInput) -> None:
    pad = PhysicalPad.open(source_path(source_pad))
    try:
        source_pad.write(ecodes.EV_KEY, ecodes.BTN_A, 1)
        source_pad.syn()
        for index in range(5000):
            source_pad.write(ecodes.EV_ABS, ecodes.ABS_X, 10000 if index % 2 else -10000)
            source_pad.syn()
        source_pad.write(ecodes.EV_ABS, ecodes.ABS_X, 12345)
        source_pad.syn()
        events = read_pad(pad, 100_000, timeout_s=0.5)
        assert not isinstance(events, Disconnected)
        assert ButtonEvent(Button.A, pressed=True) in events
        left_x = [e for e in events if isinstance(e, StickEvent) and e.axis is StickAxis.LX]
        assert left_x[-1] == StickEvent(StickAxis.LX, 12345)
    finally:
        pad.close()
