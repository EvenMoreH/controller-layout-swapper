from evdev import InputDevice, ecodes

from controller_layout_swapper.controls import Button, StickAxis, Trigger
from controller_layout_swapper.evdev_codes import BUTTON_CODES, VIRTUAL_RANGES
from controller_layout_swapper.events import ButtonEvent, StickEvent, TriggerEvent
from controller_layout_swapper.virtual_pad import VirtualPad
from tests.devices import read_raw


def test_virtual_pad_reports_the_xbox_360_identity_and_capabilities(
    virtual_pad: VirtualPad,
) -> None:
    device = InputDevice(virtual_pad.path)
    try:
        assert device.name == "Microsoft X-Box 360 pad"
        assert (device.info.bustype, device.info.vendor, device.info.product) == (
            ecodes.BUS_USB,
            0x045E,
            0x028E,
        )
        assert device.info.version == 0x0114
        capabilities = device.capabilities(absinfo=False)
        assert set(capabilities) == {ecodes.EV_SYN, ecodes.EV_KEY, ecodes.EV_ABS}
        assert set(capabilities[ecodes.EV_KEY]) == set(BUTTON_CODES.values())
        assert set(capabilities[ecodes.EV_ABS]) == set(VIRTUAL_RANGES)
        for code, axis_range in VIRTUAL_RANGES.items():
            info = device.absinfo(code)
            assert (info.min, info.max) == (axis_range.minimum, axis_range.maximum)
        stick = device.absinfo(ecodes.ABS_X)
        assert (stick.fuzz, stick.flat) == (16, 128)
    finally:
        device.close()


def test_written_events_arrive_in_order_followed_by_syn_report(virtual_pad: VirtualPad) -> None:
    reader = InputDevice(virtual_pad.path)
    try:
        virtual_pad.write(
            [
                ButtonEvent(Button.A, pressed=True),
                StickEvent(StickAxis.LX, 1000),
                TriggerEvent(Trigger.RT, 200),
            ]
        )
        assert read_raw(reader, 4) == [
            (ecodes.EV_KEY, ecodes.BTN_A, 1),
            (ecodes.EV_ABS, ecodes.ABS_X, 1000),
            (ecodes.EV_ABS, ecodes.ABS_RZ, 200),
            (ecodes.EV_SYN, ecodes.SYN_REPORT, 0),
        ]
    finally:
        reader.close()


def test_an_empty_write_emits_nothing(virtual_pad: VirtualPad) -> None:
    reader = InputDevice(virtual_pad.path)
    try:
        virtual_pad.write([])
        assert read_raw(reader, 1, timeout_s=0.2) == []
    finally:
        reader.close()
